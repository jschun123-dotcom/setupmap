"""사람이 답한 후보를 판정 모델의 학습 짝에 더한다 (FR-019·099, 결정 067). 자료 판을 가진 쪽에서 돌린다. 표준 라이브러리만 쓴다.

    python scripts/training_answers.py --pack <자료 폴더>/<hash8> --pairs <바탕 pairs.jsonl> --out <incoming 아래 새 파일>

- 웹에 제외 목록(--pack 의 exclude_ids.json)을 보내고, 겹치지 않고 주인이 동의한 답만 받는다
- 나온 파일을 `python -m fogmap.judge_pack build --pairs` 에 넣어 새 자료 판을 만든다. 거기서 겹침을 한 번 더 본다
- 목적 글이 들어 있어 커밋하지 않는 incoming/ 아래에만 쓴다. 화면에는 수만 찍는다
- 토큰은 FOGMAP_CI_TOKEN(scripts/pipeline_api.py). 끝 코드: 0 더함 · 1 더할 답 없음(파일을 만들지 않음) · 2 못 함
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline_api import Api, ApiError  # noqa: E402

ADDED, NOTHING, FAILED = 0, 1, 2


class Held(Exception):
    pass


def excluded(pack: Path) -> list[str]:
    """제외 목록의 모든 주소. 준비 안 된 출처가 있으면 멈춘다."""
    sources = json.loads((pack / "exclude_ids.json").read_text(encoding="utf-8"))["sources"]
    missing = sorted(name for name, e in sources.items() if e["status"] == "missing")
    if missing:
        raise Held("제외 목록 준비 안 됨: " + ", ".join(missing))
    ids = sorted({i for e in sources.values() for i in e["ids"]})
    if not ids:
        raise Held("제외 목록이 비었음")
    return ids


def pair(answer: dict) -> dict:
    """judge_pack 이 읽는 학습 짝. repo 자리에는 조사 건 번호를 넣어 같은 구상의 답끼리 묶는다."""
    case = f"fogmap-case/{answer['case_id']}"
    return {"repo": case, "group": case, "purpose": answer["purpose"], "candidate": answer["candidate"],
            "label": answer["label"], "src": "human_answer", "sure": 1}


def merge(base: str, answers: list[dict]) -> tuple[str, int]:
    """바탕 글 뒤에 새 짝을 잇는다. 바탕에 이미 든 우리 답은 새것으로 바꾼다(마음을 바꾼 답과 거둔 동의)."""
    kept = [x for x in base.splitlines() if x.strip() and json.loads(x).get("src") != "human_answer"]
    fresh = [json.dumps(pair(a), ensure_ascii=False, sort_keys=True) for a in answers]
    return "".join(x + "\n" for x in [*kept, *fresh]), len(fresh)


def run(argv: list[str], api=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in ("--pack", "--pairs", "--out"):
        ap.add_argument(name, required=True, type=Path)
    a = ap.parse_args(argv)
    try:
        if "incoming" not in [p.name for p in a.out.resolve().parents]:
            raise Held("출력은 incoming/ 아래만(구상 글이 들어 있어 커밋하지 않음)")
        if a.out.exists():
            raise Held("출력 파일이 이미 있음. 새 이름으로")
        ids, base = excluded(a.pack), a.pairs.read_text(encoding="utf-8")
        got = (api or Api()).call("POST", "/ops/pipeline/training-answers", {"excluded": ids}, retries=2)
        text, count = merge(base, got["answers"])
    except (Held, ApiError) as e:
        print(f"못 함: {e}", file=sys.stderr)
        return FAILED
    except (OSError, ValueError, KeyError, TypeError) as e:  # 글에 경로나 자료가 섞일 수 있어 종류만
        print(f"못 함: {type(e).__name__}", file=sys.stderr)
        return FAILED
    print(f"더한 답 {count}, 평가·시험 자료라 뺀 답 {got['excluded']}, 동의가 없어 뺀 답 {got['without_consent']}")
    if not count:
        return NOTHING
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text, encoding="utf-8", newline="\n")
    return ADDED


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(run(sys.argv[1:]))
