"""주소 가림의 남은 틈(이슈 #544의 ④, ⑤, ⑥). PR #545 의 독립 검토가 적은 입력을 그대로 넣는다. 값은 지어낸 것이다."""
import json

import pytest
from test_toolbox import EXAMPLE, PACK, PURPOSE, box
from test_steps import GOOD

from fogmap import mask, view

KEY = "q7Rk2Zp9" + "Xw4Lm8Tn"
CUT = view.CUT


@pytest.mark.parametrize("url, shown", [
    (f"https://api.ex.org/bot123456:{KEY}/sendMessage", "https://api.ex.org/(가림)/sendMessage"),                # 경로 속 비밀
    (f"https://hooks.slack.com/services/T0A/B0C/{KEY}", "https://hooks.slack.com/services/(가림)"),
    (f"https://discord.com/api/webhooks/123/{KEY}", "https://discord.com/api/webhooks/(가림)"),
    (f"https://ex.org/token/{KEY}/file", "https://ex.org/token/(가림)/file"),
    ("https://kim:ab/cd@ex.org/x?v=1", "https://ex.org/x?v=1"),                                               # 비밀번호에 /
    ("https://ex.org/a?pw=abc&v=1", "https://ex.org/a?v=1"),
    ("https://ex.org:8080/@kim/post", "https://ex.org:8080/@kim/post"),                                       # 비밀이 아닌 닮은 꼴
    ("https://github.com/a/b/tree/main/tokens/readme", "https://github.com/a/b/tree/main/tokens/readme"),
    *[(same, same) for same in ("http://localhost:${PORT}/@fs/app", "http://localhost:${PORT:-5173}/@fs/app", "http://localhost:$PORT/@fs/app", "https://registry:PORT/@scope/pkg",      # 자리만 잡은 포트
                                "https://registry:port/@scope/pkg", "http://localhost:{port}/@fs/app", "http://localhost:$APP_PORT/@fs/app",
                                *[f"http://localhost:{x}/@fs/app" for x in ("{{PORT}}", "%PORT%", "$(PORT)", "your_port", "PORT_NUMBER", "포트", "{{app-port}}", "%APP_PORT%", "[포트]", "Port")])],      # 독립 검토 2의 지적 5
    *[(f"https://kim:{x}/cd@ex.org/x", "https://ex.org/x") for x in ("airport9", "Portal7", "서포트", "p0rt")],      # 낱말이 아니면 포트가 아니다
    ("https://kim:Support9/cd@ex.org/x", "https://ex.org/x"), ("https://kim:$ecret/cd@ex.org/x", "https://ex.org/x"),      # 포트의 이름이 아닌 비밀번호
    ("https://ex.org/bots:list/x", "https://ex.org/bots:list/x"), ("https://hooks.slack.com/", "https://hooks.slack.com/")])
def test_the_shapes_the_review_found_are_hidden(url, shown):
    assert mask.public_url(url) == shown == mask.public_url(shown) and mask.public_urls(f"앞 {url} 뒤") == f"앞 {shown} 뒤"
    assert view.shown(f"앞 {url} 뒤") == f"앞 {shown}{'' if url == shown else ' ' + CUT} 뒤"


@pytest.mark.parametrize("text, shown", [
    ("앞 https://ex.org/a?q='b'&token=t0k9 뒤", "앞 https://ex.org/a?q='b' 뒤"), ("<https://ex.org/a?x=1>&token=t0k9 뒤", "<https://ex.org/a?x=1> 뒤"),      # 따옴표나 꺾쇠 뒤의 칸
    ("DB 는 kim:t0k9@db.ex.org 에", "DB 는 (가림)@db.ex.org 에"),                                               # // 가 없는 꼴
    *[(same, same) for same in ("mailto:kim@ex.org", "npm:react@18.2.0", "git@github.com:demo/app.git", "ai:모델(판)@시험", "three@0.187.0", '"https://ex.org/a?x=1","https://ex.org/b?y=2"')]])
def test_the_shapes_in_a_text(text, shown):
    assert mask.public_urls(text) == shown == mask.public_urls(shown)
    assert "t0k9" not in view.shown(text) and (text != shown or view.shown(text) == text)


@pytest.mark.parametrize("text, shown", [
    ("https://ex.org/a?key=x,다음 줄", "https://ex.org/a,다음 줄"), ("(본 곳: https://ex.org/a?token=x); 라이선스: MIT", "(본 곳: https://ex.org/a); 라이선스: MIT"),
    ("https://ex.org/a?v=1&key=x). 끝", "https://ex.org/a?v=1). 끝"), ("https://ex.org/a?v=1,다음", "https://ex.org/a?v=1,다음"),
    # 어디까지가 값인지 모르면 남기지 않는다
    ("https://ex.org/a?pw=비밀,번호 끝", "https://ex.org/a 끝"), ("https://ex.org/a?q=가,나&token=x 끝", "https://ex.org/a?q=가,나 끝"), ("https://ex.org/a?key=x,y&v=1", "https://ex.org/a?v=1")])
def test_the_words_right_after_a_hidden_field_stay(text, shown):
    assert mask.public_urls(text) == shown == mask.public_urls(shown)


def test_the_map_keeps_the_words_and_the_plain_code():
    assert view.shown("https://ex.org/a?key=x,다음 줄") == f"https://ex.org/a {CUT},다음 줄"
    assert view.shown("https://ex.org/a?code=005930,다음") == "https://ex.org/a?code=005930,다음"
    assert view.shown('{"a":"https://ex.org/a?code=1","b":"https://ex.org/?code=2"}') == '{"a":"https://ex.org/a?code=1","b":"https://ex.org/?code=2"}'


SPILL = " https://files.ex.org/get?v=1&key=k9k&sig=s1g9&X-Amz-Signature=am9z"
SECRETS = ("k9k", "s1g9", "am9z")


def test_the_setup_files_carry_no_key_of_an_address(tmp_path):
    """GUIDE.md, bundle.json, proof.json 까지. 고른 까닭, 읽은 주소, 키 받는 곳과 메모에 적힌 것."""
    tools = box(tmp_path)
    tools.start(PURPOSE, "r")
    for _, batch in GOOD:
        tools.add([{**e, **({"reason": e["reason"] + SPILL} if e["step"] in ("judge", "pick") else {}),
                    **({"source": e["source"] + "?v=1&key=k9k"} if e["step"] == "read" else {})} for e in batch])
    part = {**PACK, "use": "읽기" + SPILL, "keys": [{"name": "DEMO_API_KEY", "url": "https://ex.org/get?v=2&key=k9k", "note": "가입" + SPILL}]}
    said = tools.setup([part], example=EXAMPLE)
    made = {p.name: p.read_text(encoding="utf-8") for p in (tmp_path / "fogmap-setup").rglob("*") if p.is_file()}
    assert {"GUIDE.md", "bundle.json", "proof.json", ".env.example"} <= set(made) and "https://ex.org/get?v=2" in made["GUIDE.md"]
    assert [(name, x) for name, text in {**made, "답": said}.items() for x in SECRETS if x in text] == []
    assert json.loads(made["bundle.json"])["components"][0]["keys"][0]["url"] == "https://ex.org/get?v=2"


def test_what_runs_is_not_changed():
    from fogmap.bundle import _public
    run = {"image": "demo:1", "command": ["--db", "postgres://${USER}:${PASS}@db/x?key=1"], "origin": {"url": "https://ex.org/i?key=k9k", "seen": "2026-12-26"}}
    assert _public({"run": run}) == {"run": {**run, "origin": {"url": "https://ex.org/i", "seen": "2026-12-26"}}}
