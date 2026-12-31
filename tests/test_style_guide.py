"""스타일 가이드 화면(이슈 #129, 2판 #133): 바깥 인터넷 없이 열리는지, 사람용 화면에 내부 번호가 없는지,
화면 안 이음이 끊기지 않는지, 만든 자료가 지금 원본과 같은지, 고른 수가 기록과 같은지."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
from urllib.parse import unquote

import pytest

HERE = os.path.join(os.path.dirname(__file__), "..", "docs", "design", "현행", "스타일가이드")
RECORD = os.path.join(os.path.dirname(__file__), "..", "eval", "runs", "iss", "fogmap-v3", "record.jsonl")
spec = importlib.util.spec_from_file_location("style_build", os.path.join(HERE, "만들기.py"))
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)

PAGES = ["시작.html", "스타일가이드.html", "화면1_구상과범위.html", "화면2_조사과정.html", "화면3_개념카드.html", "화면4_셋업.html",
         "화면5_새판승격.html", "화면6_조직서가.html"]


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def data():
    text = read("조사기록_우주정거장.js")
    return json.loads(text[text.index("{"): text.rindex("}") + 1])


def test_data_and_borrow_table_are_current():
    assert sb.build_data() == read("조사기록_우주정거장.js"), "만들기.py를 다시 돌려야 함"
    page = read("스타일가이드.html")
    assert sb.with_borrow_table(page, read("빌린것과_바꾼것.md")) == page, "만들기.py를 다시 돌려야 함"


@pytest.mark.parametrize("name", PAGES + ["fogmap.css", "조사기록_우주정거장.js"])
def test_opens_without_internet(name):
    text = read(name)
    # 불러오는 것(글꼴·그림·스크립트·스타일)은 모두 이 폴더 안. 바깥으로 가는 것은 사람이 누르는 <a> 고리뿐
    assert not re.search(r'<(script|link|img|iframe|source)\b[^>]*\b(src|href)\s*=\s*["\']?(https?:)?//', text, re.I)
    assert not re.search(r"@import|url\(\s*['\"]?(https?:)?//|fetch\(", text, re.I)


# 사람용 화면에 나오면 안 되는 내부 번호: 관문(G6), 화면(S2), 공통 부품(C4), 인계물(H3), 조사 번호(R-0412),
# 유스케이스·업무 규칙·IPO 번호, 설계 문서 번호(SD_02, UC8), 이슈 번호(#129)
INTERNAL = re.compile(r"\b(G\d{1,2}|S[0-8]|C[1-8]|H[1-7]|U[1-9]|R-\d{3,}|UC-?\S+|BR-\S+|IPO|SD_\d+)\b|(?<!&)#\d{2,4}(?![0-9A-Fa-f\w])")


@pytest.mark.parametrize("name", PAGES + ["조사기록_우주정거장.js"])
def test_no_internal_codes_for_people(name):
    text = re.sub(r"<style>.*?</style>", "", read(name), flags=re.S)
    assert not INTERNAL.findall(text)


@pytest.mark.parametrize("name", PAGES)
def test_local_links_resolve(name):
    text = read(name)
    assert 'href="fogmap.css"' in text
    for href in re.findall(r'(?:href|src)="([^"#]+)', text):
        if re.match(r"(https?:|mailto:)", href) or "${" in href:  # ${...}는 스크립트가 자료로 채우는 자리
            continue
        assert os.path.exists(os.path.join(HERE, unquote(href))), f"{name}: {href} 없음"
    for page in PAGES[1:]:
        assert f'href="{page}"' in text, f"{name}: 머리 띠에 {page} 고리 없음"


def test_counts_match_record():
    with open(RECORD, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    picked = {r["item"] for r in rows if r["step"] == "pick" and r["result"] == "picked"}
    unpicked = {r["item"] for r in rows if r["step"] == "pick" and r["result"] == "unpicked"}
    useless = {r["item"] for r in rows if r["step"] == "judge" and r.get("useful") is False}
    items = data()["items"]
    assert {int(k) for k, v in items.items() if v["status"] == "chosen"} == picked
    assert {int(k) for k, v in items.items() if v["status"] == "readnot"} == (unpicked | useless) - picked
    # 고르거나 읽고 안 고른 것은 모두 읽은 쪽이 있어야 확인 배지가 붙음
    for k, v in items.items():
        if v["status"] in ("chosen", "readnot"):
            assert v["pageUrl"], k
        # 서랍이 고리로 거는 주소는 http(s)만
        for key in ("pageUrl", "foundUrl", "recheckUrl"):
            assert v[key] is None or re.match(r"https?://", v[key]), (k, key)


def test_every_shelf_item_has_data():
    d = data()
    on_shelves = [k for sh in d["shelves"] for k in sh["items"]]
    assert sorted(map(int, d["items"])) == sorted(on_shelves)
    assert sum(d["lanes"].values()) == len(d["items"])


@pytest.mark.parametrize("name", PAGES[2:])
def test_no_forced_pick(name):
    # 확인 안 된 후보를 강행해 고르는 단추는 두지 않는다(2판 고칠 것 3)
    assert not re.search(r"그래도 고르기|강행", re.sub(r"<style>.*?</style>", "", read(name), flags=re.S))


# ---------- 새 판 승격 관문(2판 검토 1/2 지적 1~3): 관문 넘음은 손으로 적지 않고 rows 값에서 계산 ----------
# 규칙(의도 3절 자율 승격 조건): 정답률이 지금 판보다 떨어지지 않음, 확인 요청 수가 지금 판보다 적음(같으면 못 넘음),
# 사람이 도운 경우와 견준 정답률이 0%p 이상, 묻지 않은 실수가 기준 이하. 값이나 기준이 없으면 '확인 못 함'이고
# 재지 못한 관문이 하나라도 있으면 승격 보류(결정 033, 운영자도 올리지 못하고 잴 수 있게 되면 재서 정함), 못 넘은 관문이 있으면 멈춤.
def promote_page():
    text = read("화면5_새판승격.html")
    cards = json.loads(re.search(r'<script type="application/json" id="cards">(.*?)</script>', text, re.S).group(1))
    code = re.search(r"// 관문 계산 시작(.*?)// 관문 계산 끝", text, re.S).group(1)
    return text, cards, code


def ref_judge(card, miss_max):
    num = lambda v: None if v in (None, "") else float(str(v).replace("+", "").replace("%p", "").replace("%", ""))
    gates = {}
    for g in ("acc", "ask", "human", "miss"):
        rows = [r for r in card["rows"] if r[4] == g]
        res = []
        for _, a, b, _dir, _g in rows:
            na, nb = num(a), num(b)
            if nb is None:
                res.append(None)
            elif g == "human":
                res.append(nb >= 0)
            elif g == "miss":
                res.append(None if miss_max is None else nb <= miss_max)
            elif na is None:
                res.append(None)
            else:
                res.append(nb >= na if g == "acc" else nb < na)
        gates[g] = None if not res else False if False in res else None if None in res else True
    vals = list(gates.values())
    reasons = (["unknown"] if None in vals else []) + (["irreversible"] if card.get("irreversible") else [])
    state = "fail" if False in vals else "hold" if reasons else "auto"
    return {"gates": gates, "state": state, "reasons": reasons}


def run_page_judge(code, cases):
    node = shutil.which("node")
    if not node:
        pytest.skip("node가 없어 화면의 관문 계산을 돌릴 수 없음")
    js = code + "\nconst cases = " + json.dumps(cases, ensure_ascii=False) + ";\n" \
        "process.stdout.write(JSON.stringify(cases.map(([c, m]) => judge(c, m))));\n"
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def card(ask=("3", "2"), human="+1%p", miss="1", acc=("62%", "64%"), irreversible=False):
    return {"irreversible": irreversible, "rows": [
        ["범용 정답률", acc[0], acc[1], 1, "acc"], ["확인 요청 수(덜 묻기)", ask[0], ask[1], -1, "ask"],
        ["사람이 도운 경우와 견준 정답률", "-4%p", human, 1, "human"], ["물어야 했는데 묻지 않은 실수", "1", miss, 0, "miss"]]}


def test_promote_gates_not_written_by_hand():
    text, cards, _ = promote_page()
    assert all("gates" not in c for c in cards["cards"].values())
    listing = re.search(r'<table class="plain" id="list">(.*?)</table>', text, re.S).group(1)
    assert "넘음" not in listing and "올라감" not in listing, "목록의 관문·상태 칸은 계산으로 채움"


@pytest.mark.parametrize("case, gate, want, state", [
    (card(ask=("3", "3")), "ask", False, "fail"),            # 지적 1: 확인 요청 수가 같으면 덜 물음 못 넘음
    (card(ask=("3", "4")), "ask", False, "fail"),
    (card(miss=None), "miss", None, "hold"),                 # 지적 2: 값이 없으면 확인 못 함, 스스로 안 올라감
    (card(human="-1%p"), "human", False, "fail"),            # 지적 3: 사람 도움보다 낮으면 못 넘음
    (card(human="0%p"), "human", True, "auto"),
    (card(acc=("62%", "61%")), "acc", False, "fail"),
    (card(irreversible=True), "ask", True, "hold"),
    (card(), "ask", True, "auto"),
])
def test_promote_gate_rules(case, gate, want, state):
    _, _, code = promote_page()
    got = run_page_judge(code, [[case, 1]])[0]
    assert got == ref_judge(case, 1)
    assert got["gates"][gate] is want and got["state"] == state


def test_promote_unknown_threshold_never_auto():
    _, _, code = promote_page()
    got = run_page_judge(code, [[card(), None]])[0]
    assert got["gates"]["miss"] is None and got["state"] != "auto"


def test_promote_page_cards_follow_rules():
    _, data, code = promote_page()
    cases = [[data["cards"][k], data["missMax"]] for k in data["order"]]
    got = run_page_judge(code, cases)
    assert got == [ref_judge(c, m) for c, m in cases]
    for g in got:
        if None in g["gates"].values() or False in g["gates"].values():
            assert g["state"] != "auto"


# ---------- 2판 검토 2/2 지적 1·2: 못 넘은 판은 운영자도 못 올림, 못 넘은 관문은 실제 값과 함께 ----------
# 결정 033: 재지 못한 관문이 든 판도 운영자가 올리지 못함(승격 보류). 직접 올리기는 관문을 모두 넘고 되돌릴 수 없는 일만 든 판
def run_page_expr(code, cases, expr):
    node = shutil.which("node")
    if not node:
        pytest.skip("node가 없어 화면의 관문 계산을 돌릴 수 없음")
    js = code + "\nconst cases = " + json.dumps(cases, ensure_ascii=False) + ";\n" \
        "process.stdout.write(JSON.stringify(cases.map(([c, m]) => " + expr + ")));\n"
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


@pytest.mark.parametrize("case, want", [
    (card(human="-6%p"), ["사람이 도운 경우보다 정답률이 낮음(-6%p)"]),
    (card(ask=("3", "3")), ["덜 묻지 않음(확인 요청 수 3→3)"]),
    (card(acc=("62%", "61%")), ["범용 정답률이 떨어짐(62%→61%)"]),
    (card(miss="2"), ["묻지 않은 실수가 기준을 넘음(2, 기준 1)"]),
    (card(), []),
])
def test_promote_fail_notes_carry_values(case, want):
    _, _, code = promote_page()
    assert run_page_expr(code, [[case, 1]], "failNotes(c, m)")[0] == want


def test_promote_failed_card_cannot_be_approved():
    text, data, code = promote_page()
    cases = [[card(ask=("3", "3")), 1], [card(human="-6%p"), None], [card(acc=("62%", "61%"), irreversible=True), None],
             [card(miss=None), 1], [card(miss=None, irreversible=True), 1], [card(irreversible=True), 1], [card(), 1]]
    cases += [[data["cards"][k], data["missMax"]] for k in data["order"]]
    got = run_page_expr(code, cases, "canApprove(judge(c, m))")
    for (c, m), ok in zip(cases, got):
        want = ref_judge(c, m)
        assert ok == (want["state"] == "hold" and "unknown" not in want["reasons"]), \
            "못 넘은 관문·재지 못한 관문이 든 판, 스스로 올라간 판은 직접 올리기 없음"
    # 화면이 이 규칙을 쓰는지: 직접 올리기 단추는 canApprove로만 그리고, 누를 때도 다시 막음
    assert text.count('data-do="approve"') == 1
    assert re.search(r"\$\{canApprove\(j\) \? '<button[^']*data-do=\"approve\"", text)
    assert re.search(r"approve' && !canApprove\(judge\(c, DATA\.missMax\)\)\) return", text)


# ---------- 독립 검토 1/2 지적 4: 목록 상태 판정도 결정 033대로 ----------
# 못 넘은 관문 → 승격 멈춤, 재지 못한 관문 → 승격 보류(되돌릴 수 없는 일이 함께 들어도), 관문을 다 넘고 되돌릴 수 없는 일만 →
# 운영자 결정 기다림, 관문을 다 넘고 되돌릴 수 없는 일도 없으면 → 올라감. 기대값은 ref_judge(규칙)에서 계산
def ref_list_state(want):
    if want["state"] == "fail":
        return "stop"
    if "unknown" in want["reasons"]:
        return "held"
    return "wait" if want["state"] == "hold" else "live"


LIST_LABEL = {"stop": "승격 멈춤", "held": "승격 보류", "wait": "운영자 결정 기다림", "live": "올라감"}


def test_promote_list_state_follows_decision_033():
    text, data, code = promote_page()
    cases = [[card(ask=("3", "3")), 1], [card(ask=("3", "3"), irreversible=True), 1], [card(human="-6%p"), None],
             [card(miss=None), 1], [card(miss=None, irreversible=True), 1], [card(), None], [card(irreversible=True), None],
             [card(irreversible=True), 1], [card(), 1]]
    cases += [[data["cards"][k], data["missMax"]] for k in data["order"]]
    got = run_page_expr(code, cases, "[listState(judge(c, m)), LIST_STATE[listState(judge(c, m))]]")
    for (c, m), (state, (cls, label)) in zip(cases, got):
        want = ref_list_state(ref_judge(c, m))
        assert state == want, "재지 못한 관문이 든 판은 승격 보류, 운영자 결정 기다림이 아님(결정 033)"
        assert label == LIST_LABEL[want]
    # 보류와 멈춤은 다른 모양(독립 검토 1/2 지적 2)
    states = run_page_expr(code, [[card(), 1]], "LIST_STATE")[0]
    assert states["held"][0] != "paused" and states["held"][0] != states["stop"][0]
    # 화면 목록이 이 함수로 그리는지: 상태 글자를 손으로 적은 줄이 없음
    render = re.search(r"function renderList\(\)(.*?)\n}", text, re.S).group(1)
    assert "listState(j)" in render and "LIST_STATE[ls]" in render
    assert not any(f">{label}<" in render for label in LIST_LABEL.values())
