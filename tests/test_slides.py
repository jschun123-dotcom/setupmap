"""조사 결과 슬라이드의 계약(이슈 #448): 화면의 모든 글이 어디서 왔는지 따라갈 수 있고, 지어낸 숫자가 없다.

reader 가 만든 HTML 을 처음 보는 것처럼 다시 읽어, 글마다 붙은 출처를 조사 기록, 세는 코드의 값, 셋업의 파일, 낱말 사전과 견준다."""
import ast
import json
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest
from test_alike import events as small
from test_steps import GOOD, submit
from test_toolbox import EXAMPLE, PACK, PURPOSE, box, record, walk

from fogmap import bundle, mask, slides, terms, view
from fogmap.count import count_events, with_cells
from fogmap.record import ALL_SLOTS, load, slots_of

REAL = Path(__file__).parent / "fixtures" / "cli414_workout.jsonl"
# 틀에 쓸 수 있는 글 전부: 제목, 칸 이름, 안내 문구. 조사에 대한 사실을 말하는 문장은 여기에 넣지 않고 FACTS 에 따지는 법과 함께 적는다
LABELS = {
    "만들려는 것", "이미 있는 비슷한 프로젝트와 다른 점", "자리마다 고른 것 한눈에", "고른 것과 이유", "비워 둔 자리와 까닭", "버린 대안과 까닭", "본 범위와 안개 지도",
    "셋업을 받아 돌리는 법", "근거: 슬라이드에 쓴 조사 기록의 줄", "이어짐", "(줄임)", "번", "의", ",", "원문", "본 곳", "쓸모를 가른 기준",
    "이름", "의도와 겹치는 정도", "무엇이 다른가", "버린 것", "대신 고른 것", "까닭", "자리를 적지 않은 것",
    "새로 만들기 전에 먼저 볼 것. 조사가 연 페이지에 적힌 것만 옮김. 다른 점은 AI 초안", "자리는 이 일을 만드는 데 필요한 것의 종류. 칠한 칸은 고른 것이 있는 자리",
    "이름을 누르면 조사가 읽은 페이지", "찾아봤지만 고를 것이 없었거나, 이 일에 필요 없다고 본 자리", "쓸모는 있지만 이번에는 고르지 않은 것",
    "안개 지도는 어디까지 보고 어디를 못 봤는지 보이는 그림. 다 봤다는 뜻이 아님", "셋업은 고른 것을 바로 쓸 수 있게 묶은 폴더",
    "처음 나온 말 풀이. 조사 기록이 아니라 낱말 사전의 글", "작은 번호는 조사 기록(record.jsonl)의 줄 번호. 번호를 누르면 여기로 옴",
    "모은 후보", "거르기를 지나 볼 것", "열어서 읽은 것", "쓸모 있다고 본 것", "고른 것", "가져다 쓸 것", "돌릴 곳과 짜임", "알고 시작할 것", "원문을 읽음", "나왔지만 읽은 원문 없음", "못 본 곳", "등", "다른 목록에만 있어 안 봄",
    "볼 것 가운데 읽은 비율", ", 다른 목록에만 있던 것까지 넣으면", "읽지 못한 까닭", "견준 목록", "개 가운데 우리 후보에도 있던 것", "이름만 알고 보지 않은 곳",
    "깔 이름", "조사한 AI에게 셋업까지 만들어 달라고 하면 까는 법과 함께 생김", "셋업 폴더를 열고 안내 글(GUIDE.md) 읽기", "키 받기", "그 폴더에서 깔기",
    "맥과 리눅스에서는 .venv/bin/python 으로 바꿔 침", "컨테이너 띄우기", "둘째 줄의 판이 첫 줄과 다르면 깔지 않고 GUIDE.md 를 봄", "맥과 리눅스의 첫 줄", "docker compose up -d", "깔지 않고 컨테이너로 한 번에(도커가 있을 때. 아직 지어 보지 않음)", "이 PC에 깔았으면 함께 쓰는 컨테이너 띄우기", "첫 작업 예제 돌려 보기", "돌려 볼 예제가 없는 까닭", "직접 열거나 받을 것",
}


class Facts:
    """상태를 말하는 문장이 참인지 기록에서 따로 따진다. 구현의 셈을 빌리지 않는다."""

    def __init__(self, events, counts, setup):
        self.rows, self.counts, self.setup = {e["seq"]: e for e in events}, counts, setup
        self.pick = {e["item"]: e for e in events if e["step"] == "pick"}
        self.judge = {e["item"]: e for e in events if e["step"] == "judge"}
        self.read = {e["item"] for e in events if e["step"] == "read" and e["result"] == "read"}
        self.named = {e["item"] for e in events if e.get("name")}
        self.differs = {e["item"] for e in events if e["step"] == "read" and "다른 점:" in e.get("note", "")}
        self.closed = {k for e in events for k in e.get("closed") or {}}
        slot = {}
        for e in events:
            if "item" in e and (e.get("slot") or e["step"] in ("collect", "rescue")):
                slot[e["item"]] = e.get("slot") or slot.get(e["item"])
        self.slot, self.alike = slot, {i for i, k in slot.items() if k == "service"}

    def picked(self, slot=None):
        return [i for i, e in self.pick.items() if e["result"] == "picked" and slot in (None, e.get("slot"))]

    def of(self, slot):
        return {i for i, k in self.slot.items() if k == slot}

    def useless(self):
        return [i for i, e in self.judge.items() if not e["useful"] and i not in self.pick]

    def instead(self, i):
        return [n for n in map(int, re.findall(r"(\d+)번", self.pick[i]["reason"])) if n in self.picked() and n != i]


# 상태를 말하는 문장 → 언제 참인가. a 는 그 말이 가리키는 항목 번호, 줄, 자리
FACTS = {
    "이름이 적혀 있지 않은 항목": lambda f, a: int(a) not in f.named,
    "사람이 한 말": lambda f, a: f.rows[int(a)]["result"] == "asked" and f.rows[int(a)]["by"].startswith("human:"),
    "다른 AI가 맡기며 한 말": lambda f, a: f.rows[int(a)]["result"] == "asked" and not f.rows[int(a)]["by"].startswith("human:"),
    "사람의 확인 없이 진행한 까닭": lambda f, a: f.rows[int(a)]["result"] == "scope-unconfirmed",
    "쓸모 있음으로 봄": lambda f, a: f.judge[int(a)]["useful"] is True,
    "쓸모 없음으로 봄": lambda f, a: f.judge[int(a)]["useful"] is False,
    "읽었으나 판정한 까닭이 없음": lambda f, a: int(a) in f.read and not f.judge.get(int(a), {}).get("reason"),
    "이번에 고름": lambda f, a: int(a) in f.picked(),
    "고르지 않은 까닭": lambda f, a: f.pick[int(a)]["result"] == "unpicked",
    "다른 점은 아직 적지 않음": lambda f, a: int(a) in f.alike and int(a) not in f.differs,
    "찾았지만 읽지 않은 것": lambda f, a: bool(f.alike - f.read),
    "찾았지만 하나도 읽지 못함. 무엇이 같고 다른지는 확인 못 함": lambda f, a: bool(f.alike) and not f.alike & f.read,
    "하나도 찾지 못함. 없다는 뜻은 아님": lambda f, a: not f.alike,
    "이 조사는 비슷한 프로젝트를 따로 적지 않음. 있는지는 확인 못 함": lambda f, a: not f.alike and "service" not in f.closed,
    "고른 것 없음": lambda f, a: not f.picked(a),
    "읽은 원문 없음": lambda f, a: bool(f.of(a)) and not f.of(a) & f.read,
    "못 본 곳": lambda f, a: not f.of(a),
    "그 밖에 더 있음": lambda f, a: len(f.picked(a)) > 3 if a else len(f.useless()) > 12,
    "적혀 있지 않음": lambda f, a: not f.instead(int(a)),
    "읽어 보니 쓸모가 없던 것": lambda f, a: bool(f.useless()),
    "쓸모 있다고 보고도 고르지 않은 것은 없음": lambda f, a: all(e["result"] == "picked" for e in f.pick.values()),
    "견줄 목록 없음. 얼마나 놓쳤는지 알 수 없음": lambda f, a: not any(e["step"] == "crosscheck" for e in f.rows.values()),
    "셋업 폴더는 아직 없음": lambda f, a: not f.setup,
    "공식 등록소에서 확인한 이름": lambda f, a: any(e["step"] == "target" for e in f.rows.values()),
}
KINDS = ("data-from", "data-num", "data-key", "data-setup", "data-term", "data-state", "data-fixed")
VOID = {"meta", "br", "link", "img"}


class Reader(HTMLParser):
    """body 의 글마다 (글, 가장 가까운 출처 표시, 그 이름표). 출처가 없으면 None."""

    def __init__(self, page):
        super().__init__()
        self.stack, self.found, self.tags = [], [], []
        self.feed(page.split("<body>")[1].split("</body>")[0])

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in VOID:
            self.stack.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        assert self.stack.pop()[0] == tag

    def handle_data(self, text):
        if text.strip():
            at = next((a for _, a in reversed(self.stack) if any(k in a for k in KINDS) or a.get("class") == "src"), None)
            self.found.append((" ".join(text.split()), at))


def wrong(page, events, counts, setup=""):
    """출처와 다른 글들. 비면 통과."""
    counts = with_cells(counts, events)
    rows, out, facts = {e["seq"]: e for e in events}, [], Facts(events, counts, setup)

    def at(path):
        got = counts
        for key in json.loads(path):
            got = got[key]
        return got
    for text, a in Reader(page).found:
        try:
            if a is None:
                ok = False
            elif a.get("class") == "src":
                ok = a["href"] == f"#l{text}" and int(text) in rows
            elif "data-from" in a:
                ok = text in " ".join(slides.value(rows[int(a["data-from"])], a["data-field"]).split())
            elif "data-num" in a:
                ok = text == view._fmt(at(a["data-num"]), a["data-kind"])
            elif "data-key" in a:
                ok = text == json.loads(a["data-key"])[-1] and at(a["data-key"]) is not None
            elif "data-setup" in a:
                ok = text in " ".join(setup.split())
            elif "data-term" in a:
                ok = text in (a["data-term"], *(terms.said(a["data-term"], k) for k in terms.LENGTHS)) and not re.search(r"\d", text)
            elif "data-state" in a:
                ok = FACTS[text](facts, a.get("data-at"))
            else:
                ok = text in LABELS or text in ALL_SLOTS.values()
        except (KeyError, IndexError, TypeError, ValueError):
            ok = False
        if not ok:
            out.append((text, a))
    return out


def real():
    rows = load(REAL)
    return [e for _, e, _ in rows], count_events(rows)


def texts(page, mark):
    return [t for t, a in Reader(page.split('<section class="basis">')[0]).found if a and mark in a]


@pytest.mark.parametrize("level", list(terms.LENGTHS))
def test_every_word_can_be_followed_to_where_it_came_from(level):
    events, counts = real()
    page = slides.build(events, counts, level)
    assert wrong(page, events, counts) == []
    seen = {k for _, a in Reader(page).found for k in KINDS if k in a}
    assert seen >= {"data-from", "data-num", "data-key", "data-term", "data-state", "data-fixed"}      # 볼 것이 있어서 통과한 것


@pytest.mark.parametrize("was, now", [
    (">80.8%<", ">90.8%<"), ("거리·속도가 튀면", "거리·속도가 자주 튀면"), ("</h2>", "</h2>덧붙인 말"),
    ("data-fixed>이름<", "data-fixed>이름 3개<"), ("</h2>", "</h2><p data-fixed>가장 널리 쓰이는 방법임</p>"),
    ("</h2>", "</h2><p data-state>고른 것 없음</p>"), ('data-state data-at="26">쓸모 있음으로', 'data-state data-at="28">쓸모 있음으로'), ('data-from="137"', 'data-from="138"'), ("위치와 시각을 차례로", "위치를 빠짐없이")])
def test_the_reader_catches_what_was_made_up(was, now):
    events, counts = real()
    page = slides.build(events, counts)
    assert was in page and wrong(page, events, counts) == [] and wrong(page.replace(was, now, 1), events, counts)


def test_no_other_words_are_written_into_the_slides():
    """어떤 기록에서도 나오지 않은 갈래의 글까지: 장을 만드는 코드에 적힌 우리말은 허용 목록이나 따지는 문장에 있어야 한다."""
    deck = next(n for n in ast.parse(Path(slides.__file__).read_text(encoding="utf-8")).body if isinstance(n, ast.ClassDef) and n.name == "Deck")
    skip = {id(n.body[0].value) for n in ast.walk(deck) if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and isinstance(n.body[0], ast.Expr)}
    skip |= {id(x) for n in ast.walk(deck) if isinstance(n, ast.Raise) for x in ast.walk(n)}
    said = {n.value for n in ast.walk(deck) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and re.search("[가-힣]", n.value)}
    assert said - LABELS - set(FACTS) - {"첫째"} == set()      # '첫째'는 차례를 세울 때 까닭의 첫머리를 보는 말
    said |= set(view.DARK.values())                   # 켜지지 않은 칸의 말은 map.html 과 같은 것을 쓴다
    assert set(FACTS) <= said and not any(re.search(r"\d", t) for t in LABELS | set(FACTS))


def test_the_slides_the_issue_asked_for_are_all_there():
    events, counts = real()
    page = slides.build(events, counts)
    titles = list(dict.fromkeys(re.findall(r"<h2 data-fixed>(.*?)</h2>", page)))
    assert titles[:-1] == ["만들려는 것", "이미 있는 비슷한 프로젝트와 다른 점", "자리마다 고른 것 한눈에", "고른 것과 이유", "비워 둔 자리와 까닭", "버린 대안과 까닭",
                           "본 범위와 안개 지도", "셋업을 받아 돌리는 법"]
    assert not any(re.search(r"[—–-]|[다요]$", t) for t in titles)
    names = {e["item"]: e["name"] for e in events if e["step"] in ("collect", "rescue")}
    for e in events:
        if e["step"] == "pick":                      # 고른 것도 버린 것도 이름과 까닭의 줄이 빠지지 않는다
            assert re.search(rf'data-field="item">{e["item"]}</span><span data-fixed>번<', page)      # 까닭의 'N번 대신'이 무엇인지 찾을 수 있다
            assert names[e["item"]] in texts(page, "data-from") and f'href="#l{e["seq"]}"' in page
    facts, cells = Facts(events, counts, ""), re.findall(r'<div class="cell is-(\w+)"><h4 data-fixed>(.*?)</h4>', page)
    keys = {name: k for k, name in slots_of(events).items()}
    assert {keys[name] for _, name in cells} == set(keys.values()) and len(cells) == len(keys)      # 자리마다 한 칸
    assert all(lit == ("clear" if facts.of(keys[name]) & facts.read else "thin" if facts.of(keys[name]) else "unseen") for lit, name in cells)
    assert not re.search(r"<(script|img|link|iframe)|url\(|@import", page)


def test_a_term_is_explained_once_where_it_first_appears_and_only_the_length_changes():
    events, counts = real()
    pages = {k: slides.build(events, counts, k) for k in ("expert", "service", "light")}
    dts = {k: re.findall(r"<dt [^>]*>(.*?)</dt>", p) for k, p in pages.items()}
    assert dts["expert"] == dts["service"] == dts["light"] and len(set(dts["light"])) == len(dts["light"]) > 5
    first = pages["light"].split("<section")[1]
    assert "GPX" in dts["light"][0] and "<dt" in first and "조사 기록이 아니라 낱말 사전의 글" in first
    size = [sum(map(len, re.findall(r"<dd [^>]*>(.*?)</dd>", pages[k]))) for k in ("expert", "service", "light")]
    assert size == sorted(size) and len(set(size)) == 3
    bare = {re.sub(r"<dd .*?</dd>", "", p) for p in pages.values()}
    assert len(bare) == 1


def test_terms_are_not_seen_inside_other_words():
    assert terms.found("gpxpy 와 스타일, DRAG") == [] and terms.found("GPX 를 바깥 API로, 지도 타일") == ["GPX", "API", "지도 타일"]
    for key in terms.TERMS:
        assert not re.search(r"\d", " ".join(terms.TERMS[key][1:]) + key)


@pytest.mark.parametrize("text", [
    "화면을 타일 배치로 나눔", "이미지를 타일로 잘라 처리", "배경 타일", "부산항 컨테이너 물동량", "컨테이너 하나", "유전자 라이브러리", "화합물 라이브러리 스크리닝", "원료의약품 API 순도",
    "평활근 세포", "표면 평활도", "히스토그램 평활화", "색 재현율", "평가 프레임워크", "정비사 라이선스", "RAG 유전자", "영상 임베딩 코드", "수익률 벤치마크 지수", "MCP 관절", "나사 미세 조정"])
def test_a_word_with_more_than_one_meaning_is_left_alone(text):
    assert terms.found(text) == []


@pytest.mark.parametrize("text, key", [
    ("지도 타일을 받음", "지도 타일"), ("도커 컨테이너", "컨테이너"), ("파이썬 라이브러리", "라이브러리"), ("REST API", "API"), ("지수 평활", "평활"), ("정밀도와 재현율", "재현율"),
    ("칼만·입자 필터", "칼만 필터"), ("MCP 서버", "MCP"), ("문장 임베딩", "임베딩"), ("RAG 챗봇", "RAG"), ("MIT 라이선스", "라이선스"), ("웹 프레임워크", "프레임워크")])
def test_a_clear_form_is_explained(text, key):
    assert key in terms.found(text)


def test_a_long_reason_is_cut_between_sentences_and_says_so():
    assert slides.brief("하나다. 둘이다. 셋이다.", 9) == ("하나다. 둘이다.", True)
    assert slides.brief("3번 대신 쓰지 않음. 무엇이 갈랐는지. 더 긴 말", 5) == ("3번 대신 쓰지 않음. 무엇이 갈랐는지.", True)
    assert slides.brief("판 1.6.2 를 씀", 3) == ("판 1.6.2 를 씀", False)
    made = [{**e, "reason": "첫째: 바로 씀. " + "긴 까닭. " * 60} if e["step"] == "pick" and e["result"] == "picked" else e for e in small()]
    page = slides.build(made)
    assert "(줄임)" in page and wrong(page, made, count_events([(n, e, None) for n, e in enumerate(made, 1)])) == []


def test_a_name_cannot_forge_a_slide():
    made = [{**e, "name": '<b data-fixed>"b"</b><script>1</script>'} if e.get("name") == "b" else e for e in small()]
    page = slides.build(made)
    assert "<script" not in page and wrong(page, made, count_events([(n, e, None) for n, e in enumerate(made, 1)])) == []


@pytest.mark.parametrize("n, pages", [(1, 1), (5, 1), (6, 2), (11, 3)])
def test_rows_are_shared_evenly_between_pages(n, pages):
    deck = slides.Deck([], {})
    deck.pages("고른 것과 이유", ["<li></li>"] * n, 5, str)
    sizes = [s.count("<li>") for s in deck.slides]
    assert len(sizes) == pages and sum(sizes) == n and max(sizes) - min(sizes) <= 1


def test_the_tools_make_the_files_and_say_where(tmp_path):
    b = walk(box(tmp_path))
    home, seen = tmp_path / "fogmap-runs/r", []
    b.pdf = lambda page, out: seen.append((Path(page).name, Path(out).name))
    said = b.map()
    assert f"슬라이드: {home / 'slides.html'}" in said and f"슬라이드 PDF: {home / 'slides.pdf'}" in said and seen == [("slides.html", "slides.pdf")]
    assert "셋업 폴더는 아직 없음" in (home / "slides.html").read_text(encoding="utf-8")
    b.pdf = lambda *a: "이 PC 에서 크롬 계열 브라우저를 찾지 못함"
    said = b.setup([PACK], example=EXAMPLE)
    assert "슬라이드 PDF: 만들지 않음. 이 PC 에서 크롬 계열 브라우저를 찾지 못함" in said and slides.by_hand("slides.html") in said

    rows, folder = load(record(tmp_path)), tmp_path / "fogmap-setup"
    events, counts = [e for _, e, _ in rows], count_events(rows)
    made = (folder / "bundle.json").read_text(encoding="utf-8")
    setup = (folder / "GUIDE.md").read_text(encoding="utf-8") + made
    mine, given = (p.read_text(encoding="utf-8") for p in (home / "slides.html", folder / "slides.html"))
    for page in (mine, given):
        assert wrong(page, events, counts, setup) == [] and "pip install -r requirements.txt" in " ".join(texts(page, "data-setup"))
    # 셋업은 남에게 건네는 것이라 사람이 한 말과 목적이 없다
    plan = next(e for e in events if e["step"] == "scope")["plan"]["purpose"]
    assert PURPOSE in mine and plan in mine and PURPOSE not in given and plan not in given
    defn = {k: v for k, v in json.loads(made).items() if k in ("format", "bundle", "version", "project", "run", "example", "resolved", "python")}
    assert defn["format"] == 10 and bundle.FILES and "slides.html" not in bundle.FILES


def test_no_browser_leaves_no_old_pdf(tmp_path):
    page, out = tmp_path / "slides.html", tmp_path / "slides.pdf"
    page.write_text("<p>1</p>", encoding="utf-8")
    out.write_bytes(b"%PDF-old")
    assert "찾지 못함" in slides.print_pdf(page, out, []) and not out.exists()
    assert "만들지 못함" in slides.print_pdf(page, out, [str(tmp_path / "없는 것"), sys.executable]) and not out.exists()


def test_the_command_says_how_to_print_by_hand_when_it_cannot(tmp_path, capsys):
    out, pdf = tmp_path / "s.html", tmp_path / "s.pdf"
    assert slides.main([str(REAL), str(out), "--pdf", str(pdf), "--browser", str(tmp_path / "없는 것")]) == 1
    err = capsys.readouterr().err
    assert "PDF 는 만들지 못함" in err and "s.html" in err and "'PDF로 저장'" in err and out.exists() and not pdf.exists()


def test_the_command(tmp_path, capsys):
    out = tmp_path / "s.html"
    assert slides.main([str(REAL), str(out), "--level", "expert"]) == 0 and "위치 기록 파일 형식" in out.read_text(encoding="utf-8")
    assert slides.main([str(REAL), str(REAL)]) == 2 and "만들지 못함" in capsys.readouterr().err      # 기록을 덮어쓰지 않는다
    (tmp_path / "bundle.json").write_text('{"run": "다른 조사"}', encoding="utf-8")
    assert slides.main([str(REAL), str(out), "--setup", str(tmp_path)]) == 2


def test_a_record_with_nothing_similar_still_makes_a_deck():
    events = submit([], [e for _, batch in GOOD for e in batch], "r", "ai:시험")[0]
    page = slides.build(events)
    assert "하나도 찾지 못함. 없다는 뜻은 아님" in page and wrong(page, events, count_events([(n, e, None) for n, e in enumerate(events, 1)])) == []


# ---------- 비밀값 ----------

def test_a_git_address_in_a_text_is_left_alone():
    said = "git clone git@github.com:demo/app.git, 화면은 https://github.com/demo/app"
    assert mask.public_urls(said) == said


HIDDEN = ["pw-9f3", "tok-7c1", "sig-5e2", "key-4b8", "ghp_" + "Ab1" * 10, "kim@home.example", "/Users/kimsecret", "asg-2d6", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJraW0ifQ.c2lnbmF0dXJl", "hp_" + "Cd2" * 10]
ENCODED = "https://files.example/get/%67" + HIDDEN[9]      # 경로에 %로 바꿔 적은 토큰
LEAKY = "https://kim:pw-9f3@files.example/a/b?v=3&access_token=tok-7c1&X-Amz-Signature=sig-5e2&key=key-4b8#part"
SPILL = f" 본 곳 {LEAKY} 와 {HIDDEN[4]}, {HIDDEN[8]}, {HIDDEN[5]}, {HIDDEN[6]}/work, password=asg-2d6, {ENCODED}/x, %2567{HIDDEN[9]} 끝"


@pytest.mark.parametrize("url, shown", [
    (LEAKY, "https://files.example/a/b?v=3#part"),
    ("https://u:p@ss@h.example/", "https://h.example/"),                         # 비밀번호 안의 @
    ("https://h.example/?token=a&q=길", "https://h.example/?q=길"),
    ("https://h.example/?X-Amz-Credential=a&X-Goog-Signature=b&AWSAccessKeyId=c&accessToken=d&sig=e", "https://h.example/"),
    ("https://h.example/?api%5Fkey=a&n=2", "https://h.example/?n=2"),              # 칸 이름을 바꿔 적음
    ("https://h.example/?next=https%253A%252F%252Fu%253Ap%2540k.example", "https://h.example/"),      # 두 번 바꿔 적은 주소 안의 로그인 정보
    ("https://h.example/a;jsessionid=a?q=2", "https://h.example/a?q=2"),
    ("https://h.example/#access_token=a&x=1", "https://h.example/#x=1"),
    ("https://h.example/?ghp_" + "a" * 30, "https://h.example/"),
    (ENCODED + "/x?v=3", "https://files.example/get/(가림)/x?v=3"),                 # 경로에 한 번, 두 번, 글자마다 바꿔 적은 토큰
    (ENCODED.replace("%", "%2525"), "https://files.example/get/(가림)"),
    ("https://h.example/" + "".join(f"%{ord(c):02X}" for c in HIDDEN[4]), "https://h.example/(가림)"),
    ("https://h.example/go/https%3A%2F%2Fu%3Ap%40k.example%2F", "https://h.example/go/(가림)"),
    ("https://h.example/%ED%95%9C%EA%B8%80/three@0.187.0", "https://h.example/%ED%95%9C%EA%B8%80/three@0.187.0"),
    ("https://h.example/?author=kim&keyword=gpx&v=3#install", "https://h.example/?author=kim&keyword=gpx&v=3#install"),      # 열쇠가 아닌 것은 그대로
    ("https://medium.example/@kim/post", "https://medium.example/@kim/post"),
    ("https://h.example/?contact=alice@example.com", "https://h.example/"),         # 이메일은 적은 꼴과 상관없이 그 칸만 뺌
    ("https://h.example/?contact=alice%40example.com", "https://h.example/"),
    ("https://h.example/?contact=alice%2540example.com&q=2", "https://h.example/?q=2"),
    ("https://h.example/a?q=2&to=Kim%20%3Calice@example.com%3E&v=3#alice@example.com", "https://h.example/a?q=2&v=3"),
    ("https://h.example/?repo=git@github.com:demo/app.git&v=3", "https://h.example/?repo=git@github.com:demo/app.git&v=3"),      # 이메일이 아닌 @
    ("https://h.example/?repo=git@github.com:demo/app.git,alice@example.com", "https://h.example/"),
    ("https://h.example/?deps=three@0.187.0,@scope/kit@2.1.0&by=@kim", "https://h.example/?deps=three@0.187.0,@scope/kit@2.1.0&by=@kim"),
    ("https://cdn.example/gh/demo/app@release.branch/x.js?v=3", "https://cdn.example/gh/demo/app@release.branch/x.js?v=3"),
    ("https://h.example/git@github.com:demo/app.git", "https://h.example/git@github.com:demo/app.git")])
def test_an_address_is_shown_without_what_opens_it(url, shown):
    assert mask.public_url(url) == shown == mask.public_url(shown) and mask.public_urls(f"앞 <{url}> 뒤") == f"앞 <{shown}> 뒤"


def spilled(events):
    """기록의 글 칸마다 비밀값이 든 글을 붙이고, 본 주소를 비밀값이 든 주소로 바꾼 것."""
    def add(e):
        e = {k: v + SPILL if k in ("name", "reason", "quote", "note", "list", "target") else v for k, v in e.items()}
        if str(e["source"]).startswith("http"):
            e["source"] = LEAKY
        if "plan" in e:
            e["plan"] = {k: v + SPILL if isinstance(v, str) else [x + SPILL for x in v] if k == "unexplored" else v for k, v in e["plan"].items()}
        if "closed" in e:
            e["closed"] = {k: v + SPILL for k, v in e["closed"].items()}
        return e
    return [add(e) for e in events]


def test_no_secret_in_the_record_reaches_the_slides():
    events = spilled(real()[0])
    counts = count_events([(n, e, None) for n, e in enumerate(events, 1)], True)
    assert all(any(h in str(e) for e in events) for h in HIDDEN)
    for private in (False, True):
        page = slides.build(events, counts, private=private, setup={"no_example": "까닭" + SPILL, "components": []})
        assert [h for h in HIDDEN if h in page] == [] and "kim:" not in page
        assert 'href="https://files.example/a/b?v=3#part"' in page and wrong(page, slides.clean(events), slides.clean(counts), "까닭" + slides.clean(SPILL)) == []
        assert bundle._secret_hits(page) == []      # 셋업의 비밀값 검사가 슬라이드 때문에 셋업을 막지 않는다
    made = [{**e, "source": ENCODED} if str(e["source"]).startswith("http") else e for e in real()[0]]
    page = slides.build(made)
    assert HIDDEN[9] not in page and "data-fixed>본 곳<" not in page and 'target="_blank"' not in page
    assert slides.clean(real()[0]) == real()[0]     # 비밀값이 없는 기록은 한 글자도 바뀌지 않는다


def test_an_address_with_a_token_in_its_path_is_not_a_link():
    assert slides.web(f"https://h.example/{HIDDEN[4]}/x") == "" and slides.web(ENCODED) == "" and slides.web("대화") == "" and slides.web(None) == ""


@pytest.mark.parametrize("leaky", [LEAKY, "https://files.example/a/b/%67" + HIDDEN[9]])
def test_no_secret_reaches_the_given_setup_or_the_summary(tmp_path, leaky):
    b = box(tmp_path)
    b.start(PURPOSE, "r")
    for _, batch in GOOD:                            # 셋업에 넣는 1번이 아닌 것의 주소와 까닭
        b.add([{**e, **({"source": leaky.replace("/a/b", f"/{e['item']}")} if e["step"] == "read" else {}),
                **({"reason": e["reason"] + " " + leaky} if e["step"] in ("judge", "pick") else {})} if e.get("item") not in (None, 1) else e for e in batch])
    said = b.map() + b.setup([PACK], example=EXAMPLE)
    made = [p for p in (tmp_path / "fogmap-setup").rglob("*") if p.is_file()]
    assert any(h in record(tmp_path).read_text(encoding="utf-8") for h in HIDDEN)
    assert leaky.split("/a/b")[1] in record(tmp_path).read_text(encoding="utf-8") and "slides.html" in {p.name for p in made}
    for text in (said, *(p.read_text(encoding="utf-8") for p in (*made, tmp_path / "fogmap-runs/r/found.md", tmp_path / "fogmap-runs/r/slides.html"))):
        assert [h for h in HIDDEN if h in text] == []


# ---------- PDF 의 근거 ----------

def test_the_basis_is_printed_too():
    page = slides.build(*real())
    printed = re.search(r"@media print\{(.*?\})\}", page, re.S)[1]
    assert "display:none" not in printed and ".basis{page:basis" in printed and "@page basis" in page
    assert set(re.findall(r'class="src" href="#(l\d+)"', page)) <= set(re.findall(r'<li id="(l\d+)"', page))


@pytest.mark.skipif(not os.environ.get("FOGMAP_TEST_BROWSER"), reason="FOGMAP_TEST_BROWSER 에 크롬 계열 브라우저의 실행 파일을 적으면 PDF 를 만들어 본다")
def test_in_the_pdf_every_number_leads_to_its_basis(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    events, _ = real()
    events = [{**e, "source": LEAKY if e["item"] % 2 else ENCODED, "note": SPILL} if e["step"] == "read" else {**e, "reason": e["reason"] + SPILL} if e["step"] == "pick" else e for e in events]
    page, out = tmp_path / "s.html", tmp_path / "s.pdf"
    page.write_text(slides.build(events), encoding="utf-8")
    assert slides.print_pdf(page, out, [os.environ["FOGMAP_TEST_BROWSER"]]) is None
    pdf = pypdf.PdfReader(out)
    cited = set(re.findall(r'class="src" href="#l(\d+)"', page.read_text(encoding="utf-8")))
    text = [" ".join(p.extract_text().split()) for p in pdf.pages]
    first = next(n for n, t in enumerate(text) if t.startswith("근거: 슬라이드에 쓴"))
    led, web = set(), []
    for n, p in enumerate(pdf.pages):
        for a in (x.get_object() for x in p.get("/Annots") or []):
            if "/A" in a and "/URI" in a["/A"]:
                web.append(a["/A"]["/URI"])
            else:
                name = a.get("/Dest") or a["/A"]["/D"]
                at = pdf.named_destinations[name] if isinstance(name, str) else None
                to = pdf.get_destination_page_number(at)
                seq = str(name).lstrip("/l")
                assert n < first <= to and re.search(rf"(^| ){seq} ", text[to])      # 번호가 가리키는 쪽에 그 줄이 있다
                led.add(seq)
    assert led == cited and all(text)
    raw = out.read_bytes().decode("latin-1") + " ".join(text) + " ".join(web)
    assert web and [h for h in HIDDEN if h in raw] == [] and "https://files.example/a/b?v=3#part" in web


def test_a_cell_nobody_looked_at_says_so_and_no_slots_means_no_board():
    """끝맺지 않은 빈 칸은 '못 본 곳', 나왔지만 읽지 않은 칸은 '읽은 원문 없음'. 자리를 적지 않은 기록에는 판이 없다."""
    events, _ = real()
    events = [{k: v for k, v in e.items() if k != "closed" and (k, v) != ("slot", "infra")} for e in events if e["step"] != "read" or e["result"] != "read" or e["item"] % 2]
    counts = count_events([(n, e, None) for n, e in enumerate(events, 1)], False)
    page = slides.build(events, counts)
    assert wrong(page, events, counts) == [] and re.search(r'is-unseen"><h4 data-fixed>[^<]*</h4><p><span data-state data-at="\w+">못 본 곳<', page) and ">읽은 원문 없음</span>" in page
    bare = [{k: v for k, v in e.items() if k != "slot"} for e in events]
    page = slides.build(bare, count_events([(n, e, None) for n, e in enumerate(bare, 1)], False))
    assert 'class="cell ' not in page and "<h2 data-fixed>본 범위와 안개 지도</h2></header>" in page
