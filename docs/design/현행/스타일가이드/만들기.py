"""스타일 가이드 화면에 들어가는 자료를 만든다. 두 가지를 한다.

1. 조사 과정 화면 자료
   입력: 우주정거장 조사 기록(eval/runs/iss/fogmap-v3/record.jsonl)과
         시안을 만들 때 쓴 쉬운 설명(docs/design/보관/옛_시안/mockups/plain_iss.json)
   출력: 조사기록_우주정거장.js (화면이 <script src>로 읽는 자료 한 덩이)
2. 스타일가이드.html의 "빌린 것과 바꾼 것" 표를 빌린것과_바꾼것.md 첫 표로 다시 채움
   (<!--빌린표--> 와 <!--/빌린표--> 사이)

저장소 뿌리에서: python docs/design/현행/스타일가이드/만들기.py
"""
import html
import re
import json
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from fogmap.count import count_file  # noqa: E402  본 범위 숫자 셋은 기록을 세는 도구의 결과를 그대로 씀
RECORD = ROOT / "eval/runs/iss/fogmap-v3/record.jsonl"
PLAIN = ROOT / "docs/design/보관/옛_시안/mockups/plain_iss.json"
OUT = Path(__file__).with_name("조사기록_우주정거장.js")

# 찾은 길 이름: 시안용 쉬운 이름(plain_iss.json lanes) 대신 원래 출처가 보이는 이름. 옛 시안(mockups)은 그대로 두려고
# plain_iss.json은 고치지 않고 이 화면에서만 바꿔 부름(이슈 #144). 기록의 원래 값 → 화면 이름
LANE_NAMES = {
    # 기록이 쓴 부품은 docs/research/분야부품_우주_2026-12-15.md(이슈 #18 초안, #29에서 궤도 쪽 보완)의 영문 사본
    "분야 부품 space-domain-pack.md 궤도 갈래(V18~V29)": "우주 도메인 부품 초안의 궤도 갈래(CelesTrak·Space-Track 등)",
    "자리별 웹 검색(데이터·방법·도구·평가)": "웹 검색",
    "awesome-space(GitHub) 목록의 위성·궤도 관련 줄": "orbitalindex/awesome-space 목록",
}


def lane_name(plain, raw):
    return LANE_NAMES.get(raw) or plain["lanes"].get(raw, raw)


HERE = Path(__file__).parent

# 처음에 뺀 묶음(이름과 소개만 보고 뺌). 나머지 묶음은 "읽지 않음"(미룸)
OUT_GROUPS = {"하려는 일과 다름", "가입이나 열쇠가 필요함", "다른 것을 다시 소개한 글", "내 서버나 설치가 필요함"}


def site_of(url):
    if not url or not url.startswith("http"):
        return None
    return urlparse(url).netloc


def first_url(text):
    if not text:
        return None
    i = text.find("http")
    if i < 0:
        return None
    return text[i:].rstrip(")").split()[0]


def build_data():
    """조사 기록과 쉬운 설명으로 화면 자료 파일의 글 전체를 만든다."""
    rows = [json.loads(l) for l in RECORD.read_text(encoding="utf-8").splitlines() if l.strip()]
    plain = json.loads(PLAIN.read_text(encoding="utf-8"))

    collect, read, pick, judge, rescued, recheck = {}, {}, {}, {}, set(), {}
    for r in rows:
        s, it = r["step"], r.get("item")
        if s == "collect":
            collect[it] = r
        elif s == "read" and r.get("result") == "read":
            read[it] = r
        elif s == "pick":
            pick[it] = r
        elif s == "judge":
            judge[it] = r
        elif s == "rescue":
            rescued.add(it)
        elif s == "sample":
            recheck[it] = (r["result"], first_url(r.get("source")))  # 버린 쪽 다시 보기: right-drop / wrong-drop / open-failed

    items = {}
    for key, p in plain["items"].items():
        i = int(key)
        c = collect.get(i, {})
        lane_raw = (c.get("from") or [None])[0]
        if i in rescued:
            lane_raw = "awesome-space(GitHub) 목록의 위성·궤도 관련 줄"
        if pick.get(i, {}).get("result") == "picked":
            status = "chosen"
        elif i in pick or (i in judge and not judge[i].get("useful", True)):
            status = "readnot"
        elif p.get("group") in OUT_GROUPS:
            status = "out"
        else:
            status = "unread"
        found_url = first_url(c.get("source"))
        page_url = first_url(read[i]["source"]) if i in read else None
        items[key] = {
            "name": p["name"], "desc": p["desc"], "why": p["why"], "group": p.get("group"),
            "status": status,
            "lane": lane_name(plain, lane_raw),
            "query": c.get("query"),
            "queryPlain": plain["queries"].get(c.get("query")) if c.get("query") else None,
            "site": site_of(page_url or found_url),
            "foundUrl": found_url,
            "pageUrl": page_url,
            "rescued": i in rescued,
            "recheck": recheck.get(i, (None,))[0],
            "recheckUrl": recheck[i][1] if i in recheck and recheck[i][0] != "open-failed" else None,
        }

    lanes = Counter(v["lane"] for v in items.values())
    status = Counter(v["status"] for v in items.values())
    three = count_file(str(RECORD))["three"]
    (ov_name, ov), = three["overlap"].items()
    data = {
        "title": plain["title"], "ask": plain["ask"], "shelves": plain["shelves"], "items": items,
        "lanes": dict(lanes), "status": dict(status),
        "sample": dict(Counter(v[0] for v in recheck.values())),
        "wrongDropNames": [items[str(i)]["name"] for i, v in sorted(recheck.items()) if v[0] == "wrong-drop"],
        "three": {
            "read": three["seen"]["read"], "inScope": three["seen"]["in_scope"],
            "knownUnseen": three["seen"]["with_known_unseen"]["known_unseen"],
            "denomWithUnseen": three["seen"]["with_known_unseen"]["denom"],
            "overlapList": lane_name(plain, ov_name), "overlapEntries": ov["entries"], "overlapFound": ov["found"],
            "unexplored": three["unexplored"]["names"],
        },
    }
    return ("// 만들기.py가 만듦. 손으로 고치지 않음\n"
            "// 출처: 평가 실행 기록 eval/runs/iss/fogmap-v3/record.jsonl(우주정거장 과제, 다듬기용)의 사본.\n"
            "// 조사·스킬을 고치는 세션은 이 파일과 이 폴더를 열지 않는다(skills/fogmap-research/SKILL.md 준비 절).\n"
            "window.FOGMAP = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n")


def md_table_to_html(md_text):
    """마크다운 문서의 첫 표를 HTML 표로 바꾼다. 칸 안의 **굵게**만 살린다."""
    lines = [l for l in md_text.splitlines()]
    start = next(i for i, l in enumerate(lines) if l.startswith("|"))
    rows = []
    for l in lines[start:]:
        if not l.startswith("|"):
            break
        rows.append([c.strip() for c in l.strip().strip("|").split("|")])
    head, body = rows[0], rows[2:]
    cell = lambda c: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(c))
    out = ["<table class=\"plain\">", "<tr>" + "".join(f"<th>{cell(h)}</th>" for h in head) + "</tr>"]
    out += ["<tr>" + "".join(f"<td>{cell(c)}</td>" for c in r) + "</tr>" for r in body]
    out.append("</table>")
    return "\n".join(out)


def with_borrow_table(page, md_text):
    """스타일 가이드 글에서 <!--빌린표-->와 <!--/빌린표--> 사이를 md의 첫 표로 바꾼 글을 돌려준다."""
    table = md_table_to_html(md_text)
    new, n = re.subn(r"<!--빌린표-->.*?<!--/빌린표-->",
                     lambda m: "<!--빌린표-->\n" + table + "\n<!--/빌린표-->", page, count=1, flags=re.S)
    assert n == 1, "스타일가이드.html에 빌린표 표시가 없음"
    return new


def main():
    OUT.write_text(build_data(), encoding="utf-8")
    guide = HERE / "스타일가이드.html"
    md = (HERE / "빌린것과_바꾼것.md").read_text(encoding="utf-8")
    guide.write_text(with_borrow_table(guide.read_text(encoding="utf-8"), md), encoding="utf-8")
    print("만듦:", OUT.name, guide.name)


if __name__ == "__main__":
    main()
