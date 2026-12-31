"""학습 데이터 그 자체를 화면에 보일 표로 만듦(이슈 #636, 결정 156). 줄마다 피처의 값까지. 판정에는 쓰지 않음.

    python table.py --data <자료 폴더>/<hash8> --encoder <폴더> --out <폴더>

- 피처의 값은 가르칠 때와 같은 셈(train.py 의 make_record, taught_values): 줄마다 자기 묶음을 뺀, 먼저 나온 연구만 본 값. 일부러 비우기(blank) 전의 값
- 줄마다 점수도 매김: 묶음 하나씩을 빼고 같은 설정으로 가르친 모델이 그 묶음의 줄을 봄. 이때 가르치는 줄의 피처에서도 그 묶음의 쓴 기록을 뺌. 배운 모델로 매기면 라벨을 외워, 라벨이 의심스러운 줄이 드러나지 않음
- 나오는 것: meta.json(피처 이름, 줄과 연구의 수), studies.jsonl(연구마다 목적 글. 증강한 줄이면 저장소 이름 뒤에 표시), rows.jsonl(줄마다 쓴 것, 라벨, 피처의 값). 차례는 자료 판의 줄 차례
- 시험 묶음(devset.jsonl)은 읽지 않음
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIGITS = 4
HIGH, LOW, SHORT = 0.8, 0.3, 100  # 의심 줄: 라벨 0인데 점수가 이만큼 높음, 라벨 1인데 이만큼 낮음, 목적 글이 이보다 짧음(글자). 자료 판 1의 분포로 정함(이슈 #636)


def role_of(r):
    """이 줄을 무엇에 쓰나: taught(가르침) · record(너무 흔해 쓴 기록으로만 셈) · left(조건에 맞는 대안이라 가르치지 않음). train.py 의 learned 와 같은 가름"""
    import train
    return "record" if r.get("only_record") else "taught" if train.learned([r]) else "left"


def scores(pairs, values, cfg, without):
    """줄마다 그 줄의 묶음을 배우지 않은 모델의 확신도. 가르칠 수 없으면(줄이 너무 적음) None.
    without(줄들, 묶음): 그 묶음의 쓴 기록까지 뺀 피처의 값. values 는 자기 묶음만 뺀 것이라, 그것으로 가르치면 매길 묶음의 답이 피처로 샘"""
    import numpy as np
    import train
    from app import model
    fold, y = np.array([r["fold"] for r in pairs]), np.array([r["label"] for r in pairs])
    taught, out = np.array([role_of(r) == "taught" for r in pairs]), np.zeros(len(pairs))
    try:
        for f in sorted(set(fold.tolist())):
            mine, held = taught & (fold != f), fold == f
            rows = [pairs[i] for i in np.flatnonzero(mine)]
            params, mu, sd, _ = train.fit_table(without(rows, f), y[mine], cfg, train.asks_of(rows))
            s = model.SCORES[cfg["learner"]]((model.columns(cfg["features"], values[held]) - mu) / sd, params)
            out[held] = 1 / (1 + np.exp(-np.clip(s, -30, 30)))
    except (train.TrainError, ValueError) as e:
        print(f"줄마다의 점수를 매기지 못함: {type(e).__name__}", flush=True)
        return [None] * len(pairs)
    return [round(float(x), DIGITS) for x in out]


def doubts_of(pairs, given):
    """줄마다 의심할 까닭들. high0 점수는 높은데 0 · low1 점수는 낮은데 1 · split 목적 글과 쓴 것이 같은데 라벨이 갈림 · short 목적 글이 아주 짧음"""
    flat = lambda t: " ".join(t.lower().split())  # noqa: E731
    keys, labels = [(flat(r["purpose"]), r["kind"], flat(r["candidate"])) for r in pairs], {}
    for k, r in zip(keys, pairs, strict=True):
        labels.setdefault(k, set()).add(r["label"])
    out = []
    for k, r, s in zip(keys, pairs, given, strict=True):
        taught = s is not None and role_of(r) == "taught"
        out.append([name for name, hit in (("high0", taught and r["label"] == 0 and s >= HIGH), ("low1", taught and r["label"] == 1 and s <= LOW),
                                           ("split", len(labels[k]) > 1), ("short", len(r["purpose"]) < SHORT)) if hit])
    return out


def table(pairs, encoder, cfg):
    """(연구들, 줄들)"""
    import train
    features = cfg["features"]
    record, folds = train.make_record(pairs, encoder, features)
    values = train.taught_values(pairs, record, folds, encoder, features)
    given = scores(pairs, values, cfg, lambda rows, fold: train.taught_values(rows, record, folds, encoder, features, fold))
    doubts = doubts_of(pairs, given)
    at, studies, rows = {}, [], []
    for r, v, s, d in zip(pairs, values, given, doubts, strict=True):
        if r["paper"] not in at:
            at[r["paper"]] = len(studies) + 1
            studies.append({"no": at[r["paper"]], "purpose": r["purpose"], "domain": r["domain"], "month": r["month"] or "", "repo": r["repo"] + (f"#{r['augment']}" if r.get("augment") else ""), "fold": r["fold"]})
        rows.append({"no": len(rows) + 1, "study": at[r["paper"]], "item": r["candidate"], "kind": r["kind"], "label": r["label"], "role": role_of(r),
                     "values": [None if math.isnan(x) else round(float(x), DIGITS) for x in v], "score": s, "doubts": d})
    return studies, rows


def main(argv=None, encoder=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for x in ("--data", "--out"):
        ap.add_argument(x, required=True)
    ap.add_argument("--encoder", default="/encoder")
    a = ap.parse_args(argv)
    import train
    if encoder is None:
        train.with_openmp()
        from app.encoder import E5Small
        from unseen import cores
        encoder = E5Small(a.encoder, workers=cores())
    cfg = train.read_config(HERE / "model_config.yaml")
    features = cfg["features"]
    pairs = [json.loads(x) for x in (Path(a.data) / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]
    studies, rows = table(pairs, train.Once(encoder), cfg)
    out = Path(a.out)
    for name, lines in (("studies", studies), ("rows", rows)):
        (out / f"{name}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps({"features": list(features), "studies": len(studies), "rows": len(rows)}), encoding="utf-8")
    print(f"학습 데이터의 표: 연구 {len(studies)}개, 줄 {len(rows)}개, 피처 {len(features)}개", flush=True)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
