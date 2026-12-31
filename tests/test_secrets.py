"""설정과 비밀값은 이름만(결정 132, 이슈 #540): 값이 기록에 적히기 전에 지워져 지도, 정리 글, 셋업, 올리는 것 어디에도 없다. 규칙은 웹의 것과 같다.

여기의 값은 모두 지어낸 것이고, 비밀값 검사에 걸리지 않게 이어 붙여 만든다.
"""
import ast
import importlib.util
import json
from pathlib import Path

import pytest
from test_steps import GOOD, OK, SCOPE, collect, submit, upto
from test_toolbox import EXAMPLE, PACK, PURPOSE, Web, box, walk

from fogmap import mask, names_only, slides, steps, view
from fogmap.check import check_events
from fogmap.names_only import CUT, GONE, cleaned

REDACT = Path(__file__).resolve().parents[1] / "service/backend/src/fogmap_web/redact.py"
VALUE, OTHER = "q7Rk2Zp9" + "Xw4Lm8Tn", "Hv3Bc6Yd" + "1Fg5Js0K"
SAID = f"켜기 전에 DB_PASSWORD={VALUE} 와 `api_key: {OTHER}` 를 정함"
LEFT = f"켜기 전에 DB_PASSWORD{GONE} 와 `api_key{GONE}` 를 정함"
KEYED = f"https://h.example.org/v1?api_key={VALUE}&city=seoul"


def rules(path):
    out = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.Assign, ast.FunctionDef)):
            out[node.name if isinstance(node, ast.FunctionDef) else node.targets[0].id] = ast.dump(node)
    return out


def test_the_rules_are_the_same_as_the_web():
    """두 곳은 따로 배포되어 서로 부르지 못한다. 한쪽만 고치면 떨어진다."""
    web, mine = rules(REDACT), rules(Path(names_only.__file__))
    ours = set(mine) - {"URL", "IN_TEXT", "TAIL", "JOSA", "NEXT_URL", "HOOK", "BOT", "split_tail", "_one_url", "_long", "cleaned", "marks"}
    assert {"names_only", "bare_url", "whole", "_mixed", "_CLEAR", "_LIKELY", "GONE", "CUT"} < ours
    assert {k: mine[k] for k in ours} == {k: web.get(k) for k in ours}
    spec = importlib.util.spec_from_file_location("web_redact", REDACT)
    there = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(there)
    for text in (SAID, KEYED, f"Bearer {VALUE}", "password: bcrypt 로 저장", "token_limit=128000", "OPENAI_API_KEY 가 필요함", ""):
        assert there.names_only(text) == names_only.names_only(text) and there.bare_url(text) == names_only.bare_url(text)


def test_values_go_names_and_plain_words_stay():
    assert cleaned({"reason": SAID, "from": [SAID], "source": KEYED, "item": 3}) == {
        "reason": LEFT, "from": [LEFT], "source": f"https://h.example.org/v1?api_key={CUT}&city=seoul", "item": 3}
    assert cleaned({"name": f"token: {VALUE}"}) == {"name": f"token: {VALUE}"} and cleaned({"name": f"api_key: {VALUE}"}) == {"name": f"api_key{GONE}"}      # 후보의 이름은 분명한 것만
    for text in ("password: bcrypt 로 저장", "token_limit=128000", "OPENAI_API_KEY 와 DB_PASSWORD 가 필요함", "https://a.example.org/docs?key=introduction", "https://a.example.org/x?code=005930"):
        assert cleaned(text) == text == cleaned(cleaned(text))


def test_an_address_in_a_text_stays_one_address():
    """값을 지운 뒤에도 주소가 끊기지 않아야, 짧아서 남은 열쇠를 지도의 가림이 뺀다."""
    said = cleaned(f"본 곳 https://app:{VALUE}@h.example.org/L?v=1&token=t0k9 끝")
    assert said == f"본 곳 https://{CUT}@h.example.org/L?v=1&token=t0k9 끝" and mask.public_urls(said) == "본 곳 https://h.example.org/L?v=1 끝"


GO = "https://e.org/raw/go.mod?access_token="


@pytest.mark.parametrize("text, left", [
    (f"쓴 것: Go (본 곳: {GO}{VALUE}); 라이선스: MIT (본 곳: https://e.org/LICENSE)", f"쓴 것: Go (본 곳: {GO}{CUT}); 라이선스: MIT (본 곳: https://e.org/LICENSE)"),
    (f"https://e.org/a?api_key={VALUE},다음 줄", f"https://e.org/a?api_key={CUT},다음 줄"), (f"({GO}{VALUE})에 적힘", f"({GO}{CUT})에 적힘"),
    (f"{GO}{VALUE},다음", f"{GO}{CUT},다음"), (f"{GO}{VALUE}에서 봄", f"{GO}{CUT}에서 봄"), (f"{GO}{VALUE}).", f"{GO}{CUT})."),                                      # 글이 주소로 시작해 빈칸 없이 끝나도
    *[(f"앞 {GO}{VALUE}{x}https://e.org/b?api_key={OTHER} 뒤", f"앞 {GO}{CUT}{x}https://e.org/b?api_key={CUT} 뒤") for x in (",", ";", "·", "|", "+", "와", "")],      # 빈칸 없이 이은 둘
    # 길이나 질의에 우리말이 있는 주소(독립 검토 2의 지적 4)
    *[(f"쓴 것: Go (본 곳: https://e.org/{at}access_token={VALUE}); 라이선스: MIT", f"쓴 것: Go (본 곳: https://e.org/{at}access_token={CUT}); 라이선스: MIT") for at in ("문서/go.mod?", "a?q=한글&", "문서?q=한글&")],
    (f"https://e.org/문서?access_token={VALUE}에서 봄", f"https://e.org/문서?access_token={CUT}에서 봄"), (f"(https://e.org/문서?access_token={VALUE}),다음", f"(https://e.org/문서?access_token={CUT}),다음"),
    (f"https://e.org/문서?access_token={VALUE}와https://e.org/나?api_key={OTHER})", f"https://e.org/문서?access_token={CUT}와https://e.org/나?api_key={CUT})"),
    (f"https://e.org/a?access_token={VALUE}&q=한글)", f"https://e.org/a?access_token={CUT}&q=한글)")])
def test_the_words_right_after_an_erased_value_stay(text, left):
    """독립 검토 1의 지적 1. 뒤의 글과 닫는 괄호가 사라지면 본 곳을 못 읽고, 기록에 남아 되살리지 못한다."""
    assert cleaned(text) == left == cleaned(left)
    assert mask.public_urls(left).count(")") == left.count(")")      # 지도의 가림도 뒤의 괄호를 지우지 않는다


@pytest.mark.parametrize("url", [f"https://e.org/a?q=x{x}https://b.org{at}&access_token={{}}" for x in ("+", ",", ";", "|", "=") for at in ("", "/c", "/c;v=1", "/c=1?v=1")]
                         + ["https://web.archive.org/web/1/https://e.org/x?access_token={}", "https://e.org/?url=https://b.org/x&access_token={}", "https://e.org/a?q=x+https://b.org/?v=1&access_token={}",
                            "https://e.org/a?q=x+https://b.org#access_token={}", "https://e.org/a?q=가+https://b.org/나;access_token={}"])
def test_a_key_after_an_address_inside_an_address_goes(url):
    """다음 주소에서 나누다가, 앞 주소의 열쇠 칸이 물음표 없는 뒤쪽으로 떨어져 남으면 안 된다."""
    for text in (url, f"앞 {url} 뒤", f"(본 곳: {url})"):
        assert cleaned(text.format(VALUE)) == text.format(CUT) == cleaned(text.format(CUT))


def test_an_address_that_is_the_value_of_a_key_goes_whole():
    """= 뒤의 주소는 다음 주소가 아니라 그 칸의 값이다. 나누면 열쇠의 이름과 떨어져 남는다."""
    assert cleaned(f"https://e.org/a?api_key=https://b.org/{VALUE}") == f"https://e.org/a?api_key={CUT}"


def test_a_note_with_an_erased_address_is_read_and_not_asked_again(tmp_path):
    from fogmap import alike
    note = cleaned(f"쓴 것: Go (본 곳: {GO}{VALUE}); 라이선스: MIT (본 곳: https://e.org/LICENSE)")
    assert alike.seen(note) == {"쓴 것": ("Go", (GO + CUT,)), "라이선스": ("MIT", ("https://e.org/LICENSE",))}
    note = cleaned(f"쓴 것: Go (본 곳: https://e.org/문서/go.mod?access_token={VALUE}); 라이선스: MIT")
    assert alike.seen(note) == {"쓴 것": ("Go", (f"https://e.org/문서/go.mod?access_token={CUT}",)), "라이선스": ("MIT", ())}


@pytest.mark.parametrize("url, left", [
    (f"https://hooks.slack.com/services/T0A/B0C/{VALUE}", f"https://hooks.slack.com/services/{CUT}"),
    (f"https://discord.com/api/webhooks/123/{VALUE}", f"https://discord.com/api/webhooks/{CUT}"),
    (f"https://api.telegram.org/bot123456:{VALUE}/getMe", f"https://api.telegram.org/{CUT}/getMe"),
    ("https://hooks.slack.com/", "https://hooks.slack.com/"), ("https://api.telegram.org/bots/list", "https://api.telegram.org/bots/list")])
def test_an_address_that_is_itself_a_key_is_not_written(url, left):
    """독립 검토 1의 낮음: 꼴이 정해진 셋은 지도만이 아니라 기록과 올리는 본문에서도 지운다."""
    assert cleaned({"source": url, "reason": f"앞 {url}, 뒤"}) == {"source": left, "reason": f"앞 {left}, 뒤"} == cleaned({"source": left, "reason": f"앞 {left}, 뒤"})


@pytest.mark.parametrize("before", [0, names_only.READ - 30, names_only.READ, names_only.READ * 2 + 5])
def test_a_long_text_is_kept_to_the_end_and_cleaned_to_the_end(before):
    text = "가나 " * (before // 3) + SAID + " 끝"
    assert cleaned(text) == "가나 " * (before // 3) + LEFT + " 끝"


def test_what_the_ai_writes_is_cleaned_before_it_is_written(tmp_path):
    tools = box(tmp_path)
    tools.start(PURPOSE, "r")
    tools.add([SCOPE, OK], "r")
    told = tools.add([{**collect("a"), "note": SAID, "slot": "settings"}], "r")
    text = (tmp_path / "fogmap-runs/r/record.jsonl").read_text(encoding="utf-8")
    assert LEFT in text and VALUE not in text + told and OTHER not in text + told
    assert "알림: 비밀값으로 보이는 글을 지우고 이름만 적음(4번 collect)" in told
    assert "비밀값으로 보이는" not in tools.add([{**collect("b", "웹 검색"), "note": f"DB_PASSWORD{GONE} 를 정함"}], "r")      # 이미 지운 글을 옮겨 적은 것


def leaky(e):
    """AI 와 사람이 글을 적을 수 있는 칸마다 값을 넣은 사건."""
    e = {k: f"{v} {SAID}" if k in ("reason", "note", "quote", "query", "entry") else v for k, v in e.items()}
    if str(e.get("source", "")).startswith("http"):
        e["source"] = f"{e['source']}?item={e.get('item', 0)}&api_key={VALUE}"
    if "plan" in e:
        e["plan"] = {**e["plan"], "purpose": e["plan"]["purpose"] + " " + SAID, "stop_rule": SAID, "unexplored": [SAID]}
    if "closed" in e:
        e["closed"] = {k: f"{v} {SAID}" for k, v in e["closed"].items()}
    return e


def test_no_value_is_left_after_a_whole_research(tmp_path):
    """모든 칸에 값을 적어도 조사, 지도, 정리 글, 슬라이드, 셋업, 도구의 답, 서버로 보내는 것 어디에도 없고, 조사는 끝까지 간다."""
    web = Web((201, {"path": "/m/a", "map_id": 1, "expires_at": "2027-01-01"}))
    tools = box(tmp_path, web, token="t")
    said = tools.start(f"{PURPOSE} {SAID}", "r")
    for _, batch in GOOD:
        said += tools.add([leaky(e) for e in batch], "r")
    said += tools.map() + tools.setup([PACK], example=EXAMPLE)
    shown = tools.share()
    said += shown + tools.share(approved=shown.split("approved 에 ")[1][:8], answer=f"네 {SAID}")
    files = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file()}
    assert {"record.jsonl", "map.html", "found.md", "slides.html", "GUIDE.md", "bundle.json", "proof.json"} <= set(files)
    sent = json.dumps([x[1:3] for x in web.seen], ensure_ascii=False)
    assert "events" in sent and GONE in files["record.jsonl"] and CUT in files["record.jsonl"]
    for name, text in {**files, "답": said, "보낸 것": sent}.items():
        assert VALUE not in text and OTHER not in text, name


def test_a_record_written_before_is_cleaned_on_the_way_out(tmp_path):
    """독립 검토 1의 지적 3: 0.7.7 까지의 기록에는 값이 그대로 있다. 만드는 것과 보내는 것에는 없고, 기록 파일은 한 글자도 고치지 않는다."""
    web = Web((201, {"path": "/m/a", "map_id": 1, "expires_at": "2027-01-01"}))
    tools = box(tmp_path, web, token="t")
    walk(tools)
    path = tmp_path / "fogmap-runs/r/record.jsonl"
    old = "".join(json.dumps(leaky(json.loads(x)), ensure_ascii=False) + "\n" for x in path.read_text(encoding="utf-8").splitlines())
    path.write_text(old, encoding="utf-8", newline="\n")
    assert VALUE in old and OTHER in old
    said = tools.map()
    assert path.read_text(encoding="utf-8") == old
    shown = tools.share()
    said += shown + tools.share(approved=shown.split("approved 에 ")[1][:8], answer="네")
    said += tools.setup([PACK], example=EXAMPLE)
    files = {str(p.relative_to(tmp_path)): p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file() and p != path}
    assert {"map.html", "found.md", "slides.html", "GUIDE.md", "proof.json"} <= {name.replace("\\", "/").split("/")[-1] for name in files}
    sent = json.dumps([x[1:3] for x in web.seen], ensure_ascii=False)
    assert GONE in sent and path.read_text(encoding="utf-8").startswith(old)
    for name, text in {**files, "답": said, "보낸 것": sent}.items():
        assert VALUE not in text and OTHER not in text, name


def test_the_programs_that_read_the_file_themselves_clean_it_too(tmp_path):
    """python -m fogmap.view 와 fogmap.slides 는 도구를 거치지 않고 기록 파일을 연다. 거른 까닭은 세는 숫자의 이름으로도 나온다."""
    record, out = tmp_path / "record.jsonl", tmp_path / "out.html"
    record.write_text("".join(json.dumps(leaky(e), ensure_ascii=False) + "\n" for e in upto("없는 단계")), encoding="utf-8", newline="\n")
    for program in (view, slides):
        assert program.main([str(record), str(out)]) == 0
        text = out.read_text(encoding="utf-8")
        assert VALUE not in text and OTHER not in text and "값 지움" in text


def test_the_order_is_asked_without_the_values_of_an_old_record(tmp_path):
    web = Web((200, {"order": []}))
    tools = walk(box(tmp_path, web, token="t"), "read")
    path = tmp_path / "fogmap-runs/r/record.jsonl"
    path.write_text("".join(json.dumps(leaky(json.loads(x)), ensure_ascii=False) + "\n" for x in path.read_text(encoding="utf-8").splitlines()), encoding="utf-8", newline="\n")
    for more in ({}, {"purpose": f"저녁 고르기 {SAID}"}):
        shown = tools.order(**more)
        tools.order(**more, approved=shown.split("approved 에 ")[1][:8], answer="네")
        sent = json.dumps([x[2] for x in web.to_server], ensure_ascii=False)
        assert "candidates" in sent and VALUE not in sent + shown and OTHER not in sent + shown


def test_an_address_whose_value_was_taken_out_is_not_a_link():
    """값을 지운 주소를 누르면 본 쪽이 아닌 다른 쪽이 나온다."""
    url = f"https://h.example.org/v1?x={CUT}&city=seoul"
    assert view.shown_url(url)[1] and slides.web(url) == "" and "주소 일부 가림" in view.shown(f"앞 {url} 뒤")
    assert view.shown_url("https://h.example.org/v1?city=seoul") == ("https://h.example.org/v1?city=seoul", False)


def test_the_check_of_the_setup_passes_the_erased_place_only():
    from fogmap.bundle import _secret_hits
    assert _secret_hits(f"https://h.example.org/v1?api_key={CUT}&city=seoul") == []
    assert _secret_hits(f"https://h.example.org/v1?api_key={CUT}&token={VALUE}") != [] and _secret_hits(f"https://h.example.org/v1?api_key={VALUE}") != []


def test_a_record_without_values_is_written_as_it_was_given():
    events = upto("없는 단계")
    given = [e for _, batch in GOOD for e in batch]
    assert [{k: made[k] for k in e if k != "plan"} for made, e in zip(events, given)] == [{k: v for k, v in e.items() if k != "plan"} for e in given]
    assert steps.values_erased(given, events) == "" and check_events([(n, e, None) for n, e in enumerate(submit([], given, "r", "ai:시험")[0], 1)]) == []
