"""게이트 보고에 답의 수가 없던 판의 드리프트 기준을 그 모델 파일로 잰다 (이슈 #635). 다시 가르치지 않는다.

    PYTHONPATH=judge python scripts/drift_base.py <그 모델의 model.json 과 card.json 이 든 폴더> <자료 판 폴더> <임베딩 폴더>     # judge/requirements-train.txt 가 있는 곳에서

그 모델이 배운 pairs.jsonl 인지 card 의 sha256 으로 확인하고, 가르친 줄마다 이 모델이 내는 답을 서비스의 경계로 센다.
줄마다 학습 때와 똑같이 자기 묶음과 뒤에 나온 연구의 기록을 가린다(자기가 쓴 기록이 보이면 답이 부풀려짐).
시험 묶음(devset.jsonl)은 열지 않는다. 나온 한 줄을 drift_base.json 에 옮긴다.
moved: 기록에 든 목적 글의 벡터(그 모델을 만든 기계의 것)로 바꿔 세어도 답이 얼마나 같은가. 기준에는 넣지 않고 근거로만 본다.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import evaluate
import numpy as np
import train
from app import model
from app.encoder import E5Small


def confidences(predictor, rows, folds, encoder):
    """가르친 줄마다 이 모델의 확신. 기록은 모델 파일에 든 그대로 쓴다."""
    v = train.taught_values(rows, predictor.record, folds, encoder, predictor.features)
    z = predictor.scores((model.columns(predictor.features, v) - predictor.mu) / predictor.sd)
    return (1 / (1 + np.exp(-np.clip(z, -30, 30)))).tolist()


def pairs_of(raw, card):
    if hashlib.sha256(raw).hexdigest() != card["pairs_sha"]:
        raise SystemExit("이 모델이 배운 학습 쌍이 아님")
    return [json.loads(x) for x in raw.decode("utf-8").splitlines()]


def folds_of(pairs, record):
    """모델 파일의 연구마다 묶음. 차례가 어긋나면 엉뚱한 연구를 가리므로 쓴 것과 달까지 맞춰 본다."""
    kept = train.recorded(pairs)
    if [(frozenset(p[3]), p[2]) for p in kept] != list(zip(record.used, record.months)):
        raise SystemExit("모델 파일의 기록과 학습 쌍의 연구가 다름")
    return [p[1] for p in kept]


def main(folder, data, encoder_dir):
    encoder = train.Once(E5Small(encoder_dir, workers=min(4, os.cpu_count() or 1)))
    predictor, card = model.load(folder, encoder)
    pairs = pairs_of((Path(data) / "pairs.jsonl").read_bytes(), card)
    folds, rows = folds_of(pairs, predictor.record), [r for r, _ in train.learned(pairs)]
    here = confidences(predictor, rows, folds, encoder)
    counts = evaluate.answers([here])
    encoder.kept.update(zip((p[0] for p in train.recorded(pairs)), predictor.record.vectors))
    there = confidences(predictor, rows, folds, encoder)
    print(json.dumps({"moved": {"answers": evaluate.answers([there]), "max": round(float(np.abs(np.subtract(here, there)).max()), 4)}}), file=sys.stderr)
    print(json.dumps({"model_version": card["model_version"], "data_hash": card["data_hash"], **counts}))


if __name__ == "__main__":
    main(*sys.argv[1:])
