"""자료 판의 칸마다 누락률과 목적 글의 길이를 재고 앞 판과 견줌(#522, 결정 121). 재서 적기만 하고 합격과 탈락은 정하지 않음.

    python -m fogmap.judge_shape 지금_판_폴더 --before 앞_판_폴더                              # 다시 세어 화면에만
    python -m fogmap.judge_shape 지금_판_폴더 --before 앞_판_폴더 --service service/judge          # MANIFEST.json 의 shape 칸에 적음
    python -m fogmap.judge_shape 지금_판_폴더 --before 앞_판_폴더 --service service/judge --check  # 적힌 값과 같은지만. 다르면 끝 코드 1

- 적는 곳은 service/judge/MANIFEST.json 의 shape 칸. 자료 판 폴더의 MANIFEST.json(= pack 칸)은 고치지 않음
- 학습 짝(pairs.jsonl)만 읽음. 시험 묶음(devset.jsonl)은 봉인이라 열지 않음
- 누락: 칸이 없음, null, 빈 글(빈칸만 있는 글도), 빈 목록. 0 과 false 는 값이 있는 것
- 글 길이: 연구마다 한 번만 셈(같은 글이 여러 줄에 되풀이됨). 단위는 글자 수(줄바꿈도 한 글자)
- change: 지금 판의 값에서 앞 판의 값을 뺀 것. 한쪽 판에만 있는 칸은 없는 쪽을 누락률 1 로 봄
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

from fogmap import judge_pack as jp

# 학습 짝의 줄마다 있어야 할 칸. 칸이 통째로 사라져도 누락률 1 로 드러나게 이름을 적어 둠
COLUMNS = ("about", "candidate", "domain", "fold", "group", "kind", "label", "label4", "month", "paper", "purpose", "repo", "sure")
FLAGS = {"only_record"}  # 해당하는 줄에만 붙는 표시라 없는 것이 누락이 아님


def is_missing(value):
    return value is None or value == [] or isinstance(value, str) and not value.strip()


def lengths(rows):
    """연구마다 목적 글 하나의 글자 수 → 사분위, 중앙값, 가장 긴 것. 글이 하나도 없으면 모두 None"""
    n = sorted(len(t) for t in {r.get("paper"): r["purpose"] for r in rows if not is_missing(r.get("purpose"))}.values())
    if not n:
        return dict.fromkeys(("q1", "median", "q3", "max"))
    q1, median, q3 = statistics.quantiles(n, n=4, method="inclusive") if len(n) > 1 else n * 3
    return {"q1": q1, "median": median, "q3": q3, "max": n[-1]}


def measure(rows):
    """학습 짝의 줄들 → {줄 수, 연구 수, 칸마다 누락 수와 누락률, 목적 글 길이}"""
    if not rows:
        raise jp.PackError("학습 짝이 비었음")
    names = sorted({*COLUMNS, *(k for r in rows for k in r)} - FLAGS)
    count = {k: sum(is_missing(r.get(k)) for r in rows) for k in names}
    return {"rows": len(rows), "studies": len({r.get("paper") for r in rows}),
            "missing": {k: {"count": n, "rate": round(n / len(rows), 4)} for k, n in count.items()}, "purpose_chars": lengths(rows)}


def of_pack(folder):
    """자료 판 폴더 하나를 잼. 학습 짝의 해시가 그 판의 기록과 다르면 멈춤"""
    folder = Path(folder)
    man, raw = json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8")), (folder / "pairs.jsonl").read_bytes()
    if man["files"]["pairs.jsonl"]["sha256"] != jp._sha(raw) or folder.resolve().name != man["data_hash"][:8]:
        raise jp.PackError(f"{folder.name} 의 학습 짝이나 폴더 이름이 그 판의 MANIFEST 와 다름")
    return {"data_version": man["data_hash"][:8], **measure([json.loads(x) for x in raw.decode("utf-8").splitlines()])}


def compare(now, before):
    """돌려줌: MANIFEST.json 의 shape 칸"""
    if now["data_version"] == before["data_version"]:
        raise jp.PackError("지금 판과 앞 판이 같음")

    def rate(side, k):
        return side["missing"].get(k, {"rate": 1.0})["rate"]

    a, b = now["purpose_chars"], before["purpose_chars"]
    return {"now": now, "before": before, "change": {
        "missing_rate": {k: round(rate(now, k) - rate(before, k), 4) for k in sorted({*now["missing"], *before["missing"]})},
        "purpose_chars": {k: None if a[k] is None or b[k] is None else a[k] - b[k] for k in a}}}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_shape", description=__doc__.split("\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--before", type=Path, required=True)
    ap.add_argument("--service", type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check and not a.service:
        ap.error("--check 는 --service 와 함께")
    try:
        shape = compare(of_pack(a.folder), of_pack(a.before))
        print(json.dumps(shape, ensure_ascii=False, indent=1))
        if a.service:
            path = a.service / "MANIFEST.json"
            man = json.loads(path.read_text(encoding="utf-8"))
            if man["pack"]["data_hash"][:8] != shape["now"]["data_version"]:
                raise jp.PackError("service 의 MANIFEST.json 이 다른 자료 판의 것임")
            if a.check:
                same = man.get("shape") == shape
                print("적힌 값과 같음" if same else "적힌 값과 다름", file=sys.stderr)
                return 0 if same else 1
            path.write_text(json.dumps({**man, "shape": shape}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    except (jp.PackError, OSError, ValueError, KeyError) as e:
        print(f"멈춤: {e if isinstance(e, jp.PackError) else type(e).__name__}", file=sys.stderr)
        return jp.HELD
    return 0


if __name__ == "__main__":
    sys.exit(main())
