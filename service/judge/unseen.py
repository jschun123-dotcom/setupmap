"""처음 보는 분야 검사(결정 154). 도메인을 하나씩 통째로 빼고 배워 그 도메인의 문제를 풀게 함. 후보 판과 현행 판을 같은 문제로. 합격은 evaluate.py 가 정함.

    python unseen.py --data <자료 폴더>/<hash8> --encoder <폴더> --out <unseen.json> \\
        [--champion <현행 판의 judge 폴더> --champion-encoder <폴더> --champion-data <현행 판이 배운 자료>]

- 뺀다는 것: 그 도메인의 논문도, 거기서 저장소로 이어진 논문도(이어진 것까지) 가르치는 줄과 '쓴 기록' 모두에 없음. 처음 보는 분야에는 비슷한 연구의 기록도 없기 때문.
  이슈 #576 의 도메인째 빼기는 기록에는 남겨 두었음
- 문제는 게이트가 정한 도메인(gate.yaml 의 domains)에서만 냄. 웹에서 더한 줄(other)은 한 분야가 아니라 문제를 내지 않고, 가르치는 줄에는 그대로 남음
- 문제는 학습 짝에서만 만듦(check.py 의 questions). 시험 묶음(devset.jsonl)은 읽지 않음
- 현행 판은 그 판의 코드(train.py, app/, model_config.yaml)와 임베딩으로 따로 띄운 파이썬에서 풂. 라이브러리는 지금 이미지의 것
- 글은 한 번만 벡터로 바꾸고 분류기만 도메인 수만큼 다시 가르침
- 나오는 것: 문제마다의 도메인, 종류, 그룹 번호와 두 판의 recall@3. 글과 후보 이름은 없음
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def cores():
    """이 프로그램이 쓸 수 있는 코어의 수. 기계의 코어를 세면(os.cpu_count) 코어를 묶어 두어도(Makefile 의 CORES) 일꾼이 그만큼 떠서 서버의 부하가 오름"""
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1


def read_pairs(folder):
    return [json.loads(x) for x in (Path(folder) / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]


def left_after(pairs, whole, domain):
    """그 도메인의 논문과, 거기서 저장소나 그룹으로 이어진 논문의 줄을 모두 뺀 것. 이어진 것의 이어진 것까지.
    한 논문이 저장소 여럿을 쓰므로 겹친 줄만 빼면 그 논문의 다른 줄이 남아 샘. whole: 문제를 낸 자료.
    그룹 번호는 자료 판마다 새로 붙으므로 한 판 안에서만 잇고, 두 판 사이는 논문과 저장소로만 이음(번호가 우연히 겹친 상관없는 논문을 빼지 않게)"""
    papers, at = {}, {}  # 논문 → 그 논문의 모든 끈, 끈 → 그것을 가진 논문들
    for pack, rows in (("whole", whole), ("pairs", pairs)):
        for r in rows:
            papers.setdefault(r["paper"].lower(), set()).update([("repo", r["repo"].lower()), (pack, r["group"].lower())])
    for paper, own in papers.items():
        for t in own:
            at.setdefault(t, set()).add(paper)
    gone = {r["paper"].lower() for r in (*whole, *pairs) if r["domain"] == domain}
    look = list(gone)
    while look:
        new = {p for t in papers[look.pop()] for p in at[t]} - gone
        gone |= new
        look += new
    return [r for r in pairs if r["paper"].lower() not in gone]


def gate_domains():
    """게이트가 보는 도메인. evaluate.py 와 서버(judge_gate.py)는 이것과 똑같은 묶음만 받고, 하나라도 많거나 적으면 못 잰 것으로 봄"""
    import yaml
    return yaml.safe_load((HERE / "gate.yaml").read_text(encoding="utf-8"))["rules"]["domains"]


def ask(pairs, domains):
    """{도메인: [(줄 20개, 타깃 20개)]}. '기록에 없음'은 다른 도메인의 먼저 나온 연구만 보고 정함(뺀 도메인은 묶음 0, 나머지는 1)"""
    import check
    import train
    out = {}
    for d in sorted(domains):
        mine = [r for r in pairs if r["domain"] == d]
        rest = left_after(pairs, pairs, d)
        inside = [{**r, "fold": 0} for r in mine]
        got = train.learned(inside)
        out[d] = check.questions([r for r, _ in got], [t for _, t in got], inside + [{**r, "fold": 1} for r in rest])
    if not all(out.values()):
        raise SystemExit("문제를 하나도 내지 못한 도메인이 있음")
    return out


def solve(pairs, whole, asked, encoder, cfg):
    """{도메인: 문제마다의 recall@3}. pairs: 이 판이 배우는 자료, whole: 문제를 낸 자료, encoder: train.Once"""
    import numpy as np
    import train
    from app import model
    out, f = {}, cfg["features"]
    for d, qs in asked.items():
        rest = left_after(pairs, whole, d)
        got = train.learned(rest)
        rows, y = [r for r, _ in got], np.array([t for _, t in got])
        record, folds = train.make_record(rest, encoder, f)
        params, mu, sd, _ = train.fit_table(train.taught_values(rows, record, folds, encoder, f), y, cfg, train.asks_of(rows))
        flat = [{**r, "fold": -1} for q, _ in qs for r in q]  # -1: 어느 묶음도 가리지 않음. 먼저 나온 연구만 보는 것은 그대로
        x = (model.columns(f, train.taught_values(flat, record, folds, encoder, f)) - mu) / sd
        s, at, out[d] = model.SCORES[cfg["learner"]](x, params), 0, []
        for q, t in qs:
            order = sorted(range(len(q)), key=lambda i: (-s[at + i], i))[:3]
            out[d].append(sum(t[i] for i in order) / min(3, sum(t)))
            at += len(q)
    return out


def encoder_of(folder):
    """그 판의 임베딩. 두 판이 다르면 저마다의 app/encoder.py 가 답함"""
    from app.encoder import E5Small
    return E5Small(folder, workers=cores())


def solve_main(a):
    """따로 띄운 파이썬: 앞에 놓인 judge 폴더(지금 판이나 현행 판)의 코드로 풂"""
    sys.path[:] = [a.judge, *(p for p in sys.path if Path(p or ".").resolve() != HERE)]
    import train
    train.with_openmp()
    t0, given = time.perf_counter(), json.loads(Path(a.questions).read_text(encoding="utf-8"))
    enc = train.Once(encoder_of(a.encoder))
    got = solve(read_pairs(a.data), read_pairs(a.whole), given, enc, train.read_config(Path(a.judge) / "model_config.yaml"))
    Path(a.to).write_text(json.dumps({"recall": got, "encoder": enc.ident, "seconds": round(time.perf_counter() - t0, 1)}), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--encoder", default="/encoder")
    ap.add_argument("--out")
    ap.add_argument("--champion")
    ap.add_argument("--champion-encoder")
    ap.add_argument("--champion-data")
    for x in ("--judge", "--questions", "--whole", "--to"):  # 스스로 다시 부를 때만
        ap.add_argument(x, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.judge:
        return solve_main(a)
    pairs, sides = read_pairs(a.data), {"candidate": (HERE, a.encoder, a.data)}
    if a.champion:
        sides["champion"] = a.champion, a.champion_encoder, a.champion_data or a.data
    asked = ask(pairs, gate_domains())
    out = {"domain": [d for d, qs in asked.items() for _ in qs], "kind": [q[0]["kind"] for qs in asked.values() for q, _ in qs],
           "group": [q[0]["group"] for qs in asked.values() for q, _ in qs]}
    with tempfile.TemporaryDirectory() as tmp:  # 후보 이름이 든 문제는 여기에만
        (Path(tmp) / "q.json").write_text(json.dumps(asked), encoding="utf-8")
        for side, (judge, encoder, data) in sides.items():
            to = Path(tmp) / f"{side}.json"
            subprocess.run([sys.executable, str(HERE / "unseen.py"), "--judge", str(judge), "--encoder", str(encoder), "--data", str(data), "--whole", str(a.data),
                            "--questions", str(Path(tmp) / "q.json"), "--to", str(to)], check=True)
            got = json.loads(to.read_text(encoding="utf-8"))
            out[side] = {**got, "recall": [x for d in asked for x in got["recall"][d]]}
            print(f"처음 보는 분야, {'후보' if side == 'candidate' else '현행 판'}: 문제 {len(out['domain'])}개, {got['seconds']}초", flush=True)
    Path(a.out).write_text(json.dumps(out), encoding="utf-8")
    return None


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
