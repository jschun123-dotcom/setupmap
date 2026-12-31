"""사람의 추가 지시 파일(이슈 #81, 결정 021): 볼 곳 더하기·검색어 더하기·이 항목 다시 보기·이 볼 곳 빼기.

    python -m fogmap.directive events 지시.json --run 다음조사이름 --seq 2      지시 사건(JSON Lines)을 찍음
    python -m fogmap.directive plan   지시.json 범위안.json                    지시를 받은 범위안(plan)을 찍음

지시 파일(JSON, 사람이 적음)
    {"by": "human:이름", "at": "2026-12-16T11:00",
     "directives": [
       {"kind": "add-source",  "value": "NASA 이미지 API 문서", "reason": "사진 원천이 빠짐"},
       {"kind": "add-query",   "value": "space image API license"},
       {"kind": "recheck",     "value": "dalmeong-C4#12", "reason": "약관을 다시 봐 주세요"},
       {"kind": "drop-source", "value": "개인 블로그 검색"}]}
- kind는 KINDS 넷 가운데 하나, value는 비어 있지 않은 글, reason은 있으면 글. by는 human:으로 시작(사람이 더함), at은 날짜·시각.
  note(파일 전체 설명)는 있어도 되고 기록에는 옮기지 않음.

다음 조사의 기록에 남기는 법(스킬 2단계)
1. 범위안(scope)을 적기 바로 앞에, 지시마다 directive 사건 하나(events 명령). result = kind, value, by = 파일의 by,
   source = 지시 파일 경로, at = 파일의 at, reason이 있으면 reason
2. 바로 다음 범위안은 지시를 받는다(plan 명령): add-source → plan.sources에 value,
   drop-source → plan.sources에서 빼고 plan.excluded_on_purpose에 value, add-query → plan.queries에, recheck → plan.recheck에
3. 기록 검사가 본다: 지시의 by가 human:인가(E_DIRECTIVE_BY), 바로 다음 범위안이 받았나(E_DIRECTIVE_NOT_TAKEN, record.directive_taken)
"""

import argparse
import json
import sys

from .check import is_text, valid_date
from .record import BY_RE
from .record import directive_taken as taken  # noqa: F401  기록 검사와 같은 규칙

KINDS = {"add-source": "볼 곳 더하기", "add-query": "검색어 더하기", "recheck": "이 항목 다시 보기", "drop-source": "이 볼 곳 빼기"}


class DirectiveError(Exception):
    pass


def load_file(path):
    """지시 파일을 읽고 모양을 본다. 틀리면 DirectiveError(무엇이 틀렸나 한 줄)."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise DirectiveError(f"지시 파일을 읽지 못함: {path} ({e})") from e
    if not isinstance(d, dict):
        raise DirectiveError("지시 파일은 객체여야 함")
    by, at, items = d.get("by"), d.get("at"), d.get("directives")
    if not (isinstance(by, str) and by.startswith("human:") and BY_RE.match(by)):   # 기록 검사와 같은 꼴(공백 이름 안 됨)
        raise DirectiveError(f"by는 human:누구 여야 함(사람이 적은 지시): {by!r}")
    if not valid_date(at):
        raise DirectiveError(f"at은 날짜 또는 날짜와 시각이어야 함: {at!r}")
    if not isinstance(items, list) or not items:
        raise DirectiveError("directives는 지시가 하나 이상 든 목록이어야 함")
    for n, x in enumerate(items, 1):
        if not isinstance(x, dict) or not isinstance(x.get("kind"), str) or x["kind"] not in KINDS:
            raise DirectiveError(f"{n}번째 지시의 kind는 {', '.join(KINDS)} 가운데 하나: {x!r}")
        if not is_text(x.get("value")):
            raise DirectiveError(f"{n}번째 지시에 value(무엇을)가 없음")
        if "reason" in x and not is_text(x["reason"]):
            raise DirectiveError(f"{n}번째 지시의 reason은 비어 있지 않은 글")
        extra = set(x) - {"kind", "value", "reason"}
        if extra:
            raise DirectiveError(f"{n}번째 지시에 모르는 칸: {', '.join(sorted(extra))}")
    # 같은 파일에서 같은 볼 곳을 더하고 빼라는 어긋난 지시는 거부(검토 1/2 지적 2)
    add = {x["value"] for x in items if x["kind"] == "add-source"}
    drop = {x["value"] for x in items if x["kind"] == "drop-source"}
    both = sorted(add & drop)
    if both:
        raise DirectiveError(f"같은 볼 곳을 더하고 빼라는 지시가 함께 있음: {', '.join(both)}")
    return d


def to_events(d, run, start_seq, source):
    """지시 파일 내용 → directive 사건 목록(seq는 start_seq부터)."""
    out = []
    for n, x in enumerate(d["directives"]):
        ev = {"seq": start_seq + n, "run": run, "step": "directive", "result": x["kind"], "value": x["value"],
              "by": d["by"], "source": source, "at": d["at"]}
        if "reason" in x:
            ev["reason"] = x["reason"]
        out.append(ev)
    return out


def apply_to_plan(plan, d):
    """지시를 받은 새 범위안(원래 plan은 그대로 두고 사본을 돌려줌)."""
    p = json.loads(json.dumps(plan))
    for x in d["directives"]:
        k, v = x["kind"], x["value"]
        if k == "add-source":
            p.setdefault("sources", [])
            if v not in p["sources"]:
                p["sources"].append(v)
            if v in p.get("excluded_on_purpose", []):      # 앞에서 일부러 뺀 볼 곳을 다시 더함
                p["excluded_on_purpose"] = [x for x in p["excluded_on_purpose"] if x != v]
        elif k == "drop-source":
            p["sources"] = [s for s in p.get("sources", []) if s != v]
            p.setdefault("excluded_on_purpose", [])
            if v not in p["excluded_on_purpose"]:
                p["excluded_on_purpose"].append(v)
        else:
            key = "queries" if k == "add-query" else "recheck"
            p.setdefault(key, [])
            if v not in p[key]:
                p[key].append(v)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.directive", description="사람의 추가 지시 파일 → 기록 사건·범위안")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("events", help="지시 사건(JSON Lines)")
    p.add_argument("file")
    p.add_argument("--run", required=True)
    p.add_argument("--seq", type=int, required=True, help="첫 지시 사건의 번호")
    p = sub.add_parser("plan", help="지시를 받은 범위안(plan JSON)")
    p.add_argument("file")
    p.add_argument("plan", help="받기 전 범위안(plan 객체) JSON 파일")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        d = load_file(a.file)
        if a.cmd == "events":
            for ev in to_events(d, a.run, a.seq, a.file):
                print(json.dumps(ev, ensure_ascii=False))
        else:
            with open(a.plan, encoding="utf-8") as f:
                print(json.dumps(apply_to_plan(json.load(f), d), ensure_ascii=False, indent=1))
    except (DirectiveError, OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
