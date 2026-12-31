"""쓰던 AI 안에서 부르는 도구의 계약(이슈 #295): 의도부터 지도와 셋업까지, 서버 없이도 끝까지, 고르지 않으면 아무것도 나가지 않음."""
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import saved_by_second
from test_steps import CLOSED, GOOD, SITE, collect

from fogmap import bundle, tools_server
from fogmap.check import check_file
from fogmap.record import load
from fogmap.toolbox import Toolbox, ToolError

PURPOSE = "비밀스러운 저녁 요리 고르기"
ROOT = Path(__file__).resolve().parents[1]


class Web:
    """바깥. 받은 요청을 모으고 정한 답을 준다."""

    def __init__(self, server=(0, None), registry=200):
        self.seen, self.server, self.registry = [], server, registry

    def __call__(self, method, url, body=None, token=None):
        self.seen.append((method, url, body, token))
        if "/api/v1/" in url:
            return self.server(body) if callable(self.server) else self.server
        return self.registry, {}

    @property
    def to_server(self):
        return [s for s in self.seen if "/api/v1/" in s[1]]


def fits(lines, python, seconds):
    """늘 함께 풀리는 uv."""
    return 0, "\n".join(x.replace("<=", "==") for x in lines), ""


def box(tmp_path, web=None, token="t0k", uv=fits):
    return Toolbox(env={"CLAUDE_PROJECT_DIR": str(tmp_path), "FOGMAP_AGENT_TOKEN": token, "FOGMAP_SERVER": "https://s.test"}, web=web or Web(), by="ai:시험", uv=uv,
                   pdf=lambda *a: "시험이라 만들지 않음")


def walk(b, until=None):
    """시험 조사를 그 단계 앞까지."""
    b.start(PURPOSE, "r")
    for name, batch in GOOD:
        if name == until:
            return b
        b.add(batch)
    return b


def record(tmp_path):
    return tmp_path / "fogmap-runs/r/record.jsonl"


PACK = {"item": 1, "package": {"registry": "pypi", "name": "recipe-tool", "version": "1.2.0"}, "use": "재료로 요리를 찾음"}
CODE = """import json
import recipe_tool

found = recipe_tool.pick(["달걀", "밥"], {"볶음밥": ["달걀", "밥"], "김밥": ["김", "밥"]})
print(json.dumps({"right": int(found == "볶음밥")}))
"""
EXAMPLE = {"title": "재료 둘로 요리 하나 고르기", "explain": "연습 요리 둘에서 재료가 모두 있는 것을 고른다.", "code": CODE,
           "expect": [{"key": "right", "min": 1, "max": 1}]}


@pytest.mark.parametrize("token", ["t0k", ""])
def test_from_idea_to_map_and_setup_with_the_server_down(tmp_path, token):
    web = Web()
    b = walk(box(tmp_path, web, token), "read")
    order = b.order()
    assert re.search(r"1\. \d번", order)  # 서버가 없어도 차례는 나온다
    for name, batch in GOOD[6:]:
        b.add(batch)
    said = b.map()
    page, found = (tmp_path / "fogmap-runs/r" / f for f in ("map.html", "found.md"))
    assert str(page) in said and page.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    text = found.read_text(encoding="utf-8")
    assert "첫째: 바로 씀" in text and "1번 대신 쓰지 않음" in text and "못 찾음: 요리 점수로 찾았으나 없음. 직접 써 봄" in text
    b.setup([PACK], example=EXAMPLE)
    guide = (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")
    assert "docker compose up -d" not in guide  # 고른 것 가운데 띄울 컨테이너가 없는데 띄우라고 하지 않는다. 라이브러리의 이미지를 짓는 길(--build)은 따로
    assert "pip install -r requirements.txt" in guide and "`recipe-tool==1.2.0`" in guide and "첫째: 바로 씀" in guide
    rows = load(record(tmp_path))
    defn = json.loads((tmp_path / "fogmap-setup/bundle.json").read_text(encoding="utf-8"))
    assert defn["run"] == "r" and check_file(saved_by_second(record(tmp_path))) == [] and rows[-1][1]["step"] == "target"
    assert web.to_server == []


def test_order_shows_first_and_sends_only_what_was_shown(tmp_path):
    web = Web(lambda body: (200, {"order": [{"index": i} for i in reversed(range(len(body["candidates"])))]}))
    b = walk(box(tmp_path, web), "read")
    shown = b.order()
    code = re.search(r"approved 에 (\w{8})", shown)[1]
    assert web.to_server == [] and "저녁 요리 고르기" in shown and "https://s.test/api/v1/agent/rank" in shown and "a, b, d" in shown
    for wrong in ({"approved": "00000000", "answer": "네"}, {"approved": code}, {"approved": code, "answer": " "},
                  {"approved": code, "answer": "네", "purpose": "보여 주지 않은 글"}):
        b.order(**wrong)
    assert web.to_server == []
    said = b.order(approved=code, answer="네 보내세요")
    [(method, url, body, token)] = web.to_server
    assert (method, token) == ("POST", "t0k") and body == {"purpose": "저녁 요리 고르기", "candidates": [{"name": n} for n in "abd"]}
    assert re.findall(r"(\d)번 ", said) == ["4", "2", "1"]
    told, ordered = (e for _, e, _ in load(record(tmp_path))[-2:])
    assert (told["result"], told["quote"]) == ("send-purpose", "네 보내세요") and "a" not in body["purpose"]
    assert (ordered["step"], ordered["result"]) == ("order", "judge-model")


def test_kinds_come_from_the_slots_and_are_shown_before_sending(tmp_path):
    """자리를 적은 후보만 종류가 실리고, 적지 않은 것은 비움. 보내기 전 글에도 종류가 보임"""
    web = Web(lambda body: (200, {"order": [{"index": i} for i in range(len(body["candidates"]))]}))
    b = box(tmp_path, web)
    b.start(PURPOSE, "r")
    slots = {"자료": "data", "꾸러미": "tool", "모델": "model", "스킬": "skill", "서버": "infra", "방법": "method", "지표": "metric", "진행": "practice"}
    b.add(GOOD[0][1] + GOOD[1][1] + [{**collect(n), "slot": s} for n, s in slots.items()] + [collect("모름", "웹 검색")])
    b.add([{"step": "filter", "result": "pass", "item": i} for i in range(1, 10)])
    b.add([{"step": "crosscheck", "result": "missing", "list": "요리 자료 모음", "entry": "x", "entry_id": "x", "source": SITE}])
    shown = b.order()
    assert "자료(데이터), 꾸러미(도구), 모델(사전학습 모델), 스킬(도구), 서버(도구), 방법(방법), 지표(방법), 진행(방법), 모름\n" in shown
    b.order(approved=re.search(r"approved 에 (\w{8})", shown)[1], answer="네")
    kinds = ["dataset", "package", "model", "package", "package", "method", "method", "method"]
    assert web.to_server[0][2]["candidates"] == [{"name": n, "kind": k} for n, k in zip(slots, kinds)] + [{"name": "모름"}]


def test_kinds_of_a_record_from_the_twelve_slot_days(tmp_path):
    """자리가 열둘이던 때 시작한 기록을 이어 할 때도 종류가 실림. 그때의 자리(process)도 종류가 있음"""
    b = box(tmp_path, Web((0, None)))
    b.start(PURPOSE, "r")
    b.add(GOOD[0][1] + GOOD[1][1])  # 묶음은 첫 범위안에 적힌다
    path = record(tmp_path)
    was, n = re.subn(r'"slot_set": ?18', '"slot_set": 12', path.read_text(encoding="utf-8"))
    assert n == 1
    path.write_text(was, encoding="utf-8")
    b.add([{**collect(n), "slot": s} for n, s in {"자료": "data", "진행": "process"}.items()] + [collect("모름", "웹 검색")])
    b.add([{"step": "filter", "result": "pass", "item": i} for i in (1, 2, 3)])
    b.add([{"step": "crosscheck", "result": "missing", "list": "요리 자료 모음", "entry": "x", "entry_id": "x", "source": SITE}])
    assert "자료(데이터), 진행(방법), 모름\n" in b.order()


def test_three_lines_reach_the_server_but_are_shown_as_one(tmp_path):
    """판정 모델은 세 줄일 때만 바라는 결과를 따로 읽음(judge/app/model.py lines_of). 한 줄로 합치면 피처 둘이 빔"""
    web = Web(lambda body: (200, {"order": [{"index": i} for i in range(len(body["candidates"]))]}))
    b = walk(box(tmp_path, web), "read")
    said = "  집에 재료가   많음\n\n저녁 요리를 고르고 싶음\r\n요리 이름 하나  "
    shown = b.order(purpose=said)
    assert "목적 글: 집에 재료가 많음 저녁 요리를 고르고 싶음 요리 이름 하나\n" in shown
    b.order(purpose=said, approved=re.search(r"approved 에 (\w{8})", shown)[1], answer="네")
    assert web.to_server[0][2]["purpose"] == "집에 재료가 많음\n저녁 요리를 고르고 싶음\n요리 이름 하나"


@pytest.mark.parametrize("answer", [(0, None), (503, None), (200, {"order": [{"index": 0}]}), (200, {}), (200, None), (200, {"order": [{"index": 0}] * 3})])
def test_a_bad_answer_from_the_server_falls_back(tmp_path, answer):
    b = walk(box(tmp_path, Web(answer)), "read")
    code = re.search(r"approved 에 (\w{8})", b.order())[1]
    said = b.order(approved=code, answer="네")
    assert "낱말이 겹치는" in said and sorted(re.findall(r"(\d)번 ", said)) == ["1", "2", "4"]
    b.add(GOOD[6][1])  # 이어서 읽을 수 있다


def test_without_server_order_takes_turns_between_places(tmp_path):
    b = box(tmp_path, token="")
    b.start(PURPOSE, "r")
    b.add(GOOD[0][1] + GOOD[1][1] + [collect(n) for n in ("a1", "a2", "a3")] + [collect("b1", "웹 검색")])
    b.add([{"step": "filter", "result": "pass", "item": i} for i in (1, 2, 3, 4)])
    b.add([{"step": "crosscheck", "result": "missing", "list": "요리 자료 모음", "entry": "x", "entry_id": "x", "source": SITE}])
    assert re.findall(r"(\d)번 ", b.order()) == ["1", "4", "2", "3"]


@pytest.mark.parametrize("make", ["map", "share", "setup"])
def test_nothing_comes_out_of_unfinished_research(tmp_path, make):
    b = walk(box(tmp_path), "stop")
    with pytest.raises(ToolError, match="멈춘 까닭"):
        getattr(b, make)(*([[PACK]] if make == "setup" else []))
    assert not (tmp_path / "fogmap-setup").exists() and not (tmp_path / "fogmap-runs/r/map.html").exists()


@pytest.mark.parametrize("part, word", [
    ({**PACK, "item": 2}, "고른 항목이 아님"), ({"item": 1, "package": {"registry": "pypi", "name": "x"}}, "정확한 판"),
    ({"item": 1, "package": {"registry": "pypi", "name": "x", "version": ">=1"}}, "만들지 않음"), ({**PACK, "secret": "x"}, "모르는 칸"),
    ({"item": 1, "run": {"service": "web", "image": "nginx:1.30"}}, "origin_url"),
    ({"item": 1, "run": {"service": "web", "image": "nginx:1.30", "origin_url": "https://hub.docker.com/_/httpd"}}, "공식 저장소 주소가 아니"),
    ({"item": 1, "run": {"service": "web", "image": "nginx:1.30", "command": ["sh", "-c", "x"], "origin_url": "https://hub.docker.com/_/nginx"}}, "셸")])
def test_setup_refuses_and_leaves_no_trace(tmp_path, part, word):
    b = walk(box(tmp_path))
    before = record(tmp_path).read_bytes()
    with pytest.raises(ToolError, match=word):
        b.setup([part], no_example="시험")
    assert not (tmp_path / "fogmap-setup").exists() and record(tmp_path).read_bytes() == before


def test_the_map_a_user_opens_has_no_words_of_our_own_drafts(tmp_path):
    walk(box(tmp_path)).map()
    page = record(tmp_path).with_name("map.html").read_text(encoding="utf-8")
    assert "<h1>안개지도</h1>" in page and not re.search("시안|가안|나안|사람이 정할 것", page)


def order_of(page, *words):
    at = [page.index(w) for w in words]
    return at == sorted(at)


def test_the_map_answers_a_newcomer_first_and_the_numbers_come_last(tmp_path):
    b = walk(box(tmp_path))
    b.map()
    file = record(tmp_path).with_name("map.html")
    page = file.read_text(encoding="utf-8")
    heads = ["무엇을 부탁했나", "어디까지 봤나", "고른 것과 까닭", "바로 할 일", "본 곳과 못 본 곳", "버린 것과 까닭", "숫자로 확인하기", "얼마나 봤나", "걸러진 흐름",
             "세 숫자와", "통과율이 낮은 출처", "표본·사람 개입·멈춤", "항목의 계보"]
    assert re.findall(r"<h2[^>]*>(.*?)</h2>", page) == [next(h for h in re.findall(r"<h2[^>]*>(.*?)</h2>", page) if h.startswith(w)) for w in heads]
    assert PURPOSE in page and "전체 판단: 재료를 넣으면" in page and "식당 예약 도구" in page and "가입해야 볼 수 있음" in page
    # 1번 대신 쓰지 않은 것은 고른 1번 아래에 있고, 버린 것에 한 번 더 나오지 않는다
    assert order_of(page, "첫째: 바로 씀", "이것 대신 쓰지 않은 것", "재료가 글 속에 있음", "바로 할 일") and page.split("<script")[0].count("재료가 글 속에 있음") == 1
    assert "셋업을 아직 만들지 않음" in page
    b.setup([{**PACK, "keys": [{"name": "RECIPE_KEY", "url": "https://r.example.org/join"}]}], example=EXAMPLE)
    for page in (file.read_text(encoding="utf-8"), (b.map(), file.read_text(encoding="utf-8"))[1]):  # 다시 만들어도 남는다
        assert order_of(page, "바로 할 일", "fogmap-setup", "RECIPE_KEY", "pip install -r requirements.txt", "python files/example/example.py", "본 곳과 못 본 곳")


def test_a_map_does_not_show_the_setup_of_another_run(tmp_path):
    b = walk(box(tmp_path))
    b.setup([PACK], example=EXAMPLE)
    made = tmp_path / "fogmap-setup/bundle.json"
    made.write_text(made.read_text(encoding="utf-8").replace('"run": "r"', '"run": "다른 것"'), encoding="utf-8")
    b.map()
    assert "example.py" not in record(tmp_path).with_name("map.html").read_text(encoding="utf-8")


def test_setup_carries_the_example_and_does_not_run_it(tmp_path):
    said = walk(box(tmp_path)).setup([PACK], example=EXAMPLE)
    out = tmp_path / "fogmap-setup"
    guide = (out / "GUIDE.md").read_text(encoding="utf-8")
    assert (out / "files/example/example.py").read_text(encoding="utf-8") == CODE and "돌리지 않았다" in said
    assert order_of(guide, "## 까는 법", "## 처음 해 볼 것", EXAMPLE["title"], ".venv\\Scripts\\python files/example/example.py", "| `right` | 1 ~ 1 |")
    assert "아직 돌려 보지 않음" in guide
    made = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
    assert made["format"] == 10 and made["example"]["packages"] == ["recipe-tool"] and made["example"]["seconds"] == 60


def test_packages_need_an_example_or_a_reason(tmp_path):
    b = walk(box(tmp_path))
    with pytest.raises(ToolError, match="no_example"):
        b.setup([PACK])
    assert not (tmp_path / "fogmap-setup").exists()
    b.setup([PACK], no_example="키가 있어야만 도는 꾸러미뿐임")
    assert "키가 있어야만 도는" in (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("line, word", [
    ("import requests", "requests"), ("import urllib.request", "urllib.request"), ("from urllib import request", "urllib.request"), ("import socket", "socket"),
    ("import os; os.environ['A']", "os.environ"), ("from os import getenv", "os.getenv"), ("input()", "input"), ("import subprocess", "subprocess"),
    ("x = 'https://data.test/a.csv'", "인터넷 주소"), ("__import__('socket')", "__import__"), ("def (", "읽을 수 없음"), ("from . import x", "알 수 없는 이름")])
def test_example_stays_inside_the_setup(tmp_path, line, word):
    b = walk(box(tmp_path))
    with pytest.raises(ToolError, match=re.escape(word)):
        b.setup([PACK], example={**EXAMPLE, "code": f"{CODE}{line}\n"})
    assert not (tmp_path / "fogmap-setup").exists()


def test_example_may_use_the_standard_library_and_what_comes_along(tmp_path):
    class Pypi(Web):
        def __call__(self, *a, **k):
            return 200, {"info": {"requires_dist": ["numpy>=2", "Pillow; python_version > '3'", "torch; extra == 'gpu'"]}}
    code = CODE + "import math, os.path, urllib.parse\nimport numpy as np\nfrom PIL import Image\n\"https://real.test\"\nx = 'https://example.org/a'\n"
    b = walk(box(tmp_path, Pypi()))
    with pytest.raises(ToolError, match="PIL"):  # 이름이 다르면 무엇인지 적어야 한다
        b.setup([PACK], example={**EXAMPLE, "code": code})
    with pytest.raises(ToolError, match="torch"):  # 골라서 까는 것은 함께 깔리지 않는다
        b.setup([PACK], example={**EXAMPLE, "code": CODE + "import torch\n", "uses": {"torch": "torch"}})
    b.setup([PACK], example={**EXAMPLE, "code": code, "uses": {"PIL": "pillow"}})
    assert json.loads((tmp_path / "fogmap-setup/bundle.json").read_text(encoding="utf-8"))["example"]["uses"] == {"PIL": "pillow", "numpy": "numpy"}


@pytest.mark.parametrize("change, word", [({"code": "print('{}')"}, "부르지 않음"), ({"expect": []}, "expect"), ({"title": " "}, "title"), ({"secret": 1}, "모르는 칸"),
                                          ({"code": ""}, "code"), ({"expect": [{"key": "a", "min": 2, "max": 1}]}, "min"), ({"uses": {"a": "없는것"}}, "없는것")])
def test_a_weak_example_is_refused(tmp_path, change, word):
    with pytest.raises(ToolError, match=word):
        walk(box(tmp_path)).setup([PACK], example={**EXAMPLE, **change})


NODE = {"item": 1, "package": {"registry": "npm", "name": "@a/recipe", "version": "1.2.0"}}


def test_node_example(tmp_path):
    code = 'import fs from "node:fs";\nimport { pick } from "@a/recipe/core";\nconsole.log(JSON.stringify({right: pick()}));\n'
    b = walk(box(tmp_path))
    for bad in ('fetch("x");', 'import http from "node:http";', "process.env.KEY;", 'const x = require("axios");'):
        with pytest.raises(ToolError):
            b.setup([NODE], example={**EXAMPLE, "code": code + bad})
    b.setup([NODE], example={**EXAMPLE, "code": code})
    guide = (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")
    assert "node files/example/example.mjs" in guide and "```\nnpm install\n```" in guide
    image = (tmp_path / "fogmap-setup/Dockerfile").read_text(encoding="utf-8")      # npm 이 없는 것으로 시험해 잠금 파일은 없다(test_npm_setup.py)
    assert "COPY --chown=node files/example ./files/example\n" in image and image.endswith('CMD ["node", "files/example/example.mjs"]\n')


def test_keys_reach_the_env_file_and_the_guide_without_values(tmp_path):
    key = {"name": "RECIPE_KEY", "url": "https://r.example.org/join", "note": "가입하면 나옴"}
    b = walk(box(tmp_path))
    for bad in ({**key, "value": "abc"}, {**key, "name": "recipe key"}, {"name": "A"}, {**key, "url": "가입 페이지"}):
        with pytest.raises(ToolError, match="키"):
            b.setup([{"item": 1, "form": "app", "keys": [bad]}])
    b.setup([{"item": 1, "form": "app", "keys": [key]}])
    out = tmp_path / "fogmap-setup"
    assert (out / ".env.example").read_text(encoding="utf-8").endswith("# 받는 곳: https://r.example.org/join\nRECIPE_KEY=\n")
    guide = (out / "GUIDE.md").read_text(encoding="utf-8")
    assert guide.count("- `RECIPE_KEY`") == 1 and "[받는 곳](<https://r.example.org/join>)" in guide and "확인하지 않은 것: " not in guide


@pytest.mark.parametrize("keys, word", [({}, "확인하지 않은 것: a"), ({"keys": []}, "키 없이 쓰는 것")])
def test_no_key_and_not_checked_are_told_apart(tmp_path, keys, word):
    walk(box(tmp_path)).setup([{"item": 1, "form": "app", **keys}])
    assert word in (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")


def test_shared_address_is_told_while_picking_not_at_the_end(tmp_path):
    b = walk(box(tmp_path), "read")
    # 1번을 2번과 같은 쪽에서 읽고, 모을 때의 주소도 다른 항목이 쓴다
    b.add([{"step": "collect", "name": "a의 짝", "from": ["웹 검색"], "source": SITE + "a", "from_memory": False}, {"step": "filter", "result": "drop", "item": 5, "reason": "같은 것"},
           {"step": "sample", "result": "right-drop", "item": 5, "source": SITE + "a"}])
    b.add([{"step": "read", "result": "read", "item": i, "source": SITE + "b"} for i in (1, 2)] + [GOOD[6][1][2]])
    b.add(GOOD[7][1])
    said = b.add(GOOD[8][1])
    assert "같은 주소만" in said and "1." in said.split("같은 주소만")[1]
    said = b.add({"step": "read", "result": "read", "item": 1, "source": SITE + "own"})
    assert "같은 주소만" not in said
    b.add(GOOD[9][1])
    b.setup([PACK], example=EXAMPLE)  # 다시 멈출 필요 없이 바로 된다


def test_a_pick_without_the_original_words_is_marked_not_blocked(tmp_path):
    b = walk(box(tmp_path), "pick")
    assert "원문 확인 안 함" in b.add(GOOD[8][1])
    b.add(GOOD[9][1])
    b.map()
    home = record(tmp_path).parent
    for f in ("map.html", "found.md"):
        assert "원문 확인 안 함" in (home / f).read_text(encoding="utf-8")
    b.add([{**GOOD[8][1][0], "quote": "Pick recipes by <b>ingredient</b>."}, GOOD[9][1][0]])
    b.map()
    page, found = ((home / f).read_text(encoding="utf-8").split('<script type="application/json"')[0] for f in ("map.html", "found.md"))
    assert "Pick recipes by &lt;b&gt;ingredient&lt;/b&gt;." in page and "Pick recipes by <b>" in found
    assert "원문 확인 안 함" not in page + found


def test_page_words_are_not_shown_as_the_persons(tmp_path):
    b = walk(box(tmp_path), "pick")
    b.add([{**GOOD[8][1][0], "quote": "a line from the page"}, GOOD[8][1][1]])
    b.add(GOOD[9][1])
    assert "a line from the page" not in b.share()


def test_without_token_words_shared_with_the_purpose_come_first(tmp_path):
    b = box(tmp_path, token="")
    b.start(PURPOSE, "r")
    b.add(GOOD[0][1] + GOOD[1][1] + [collect("날씨"), collect("지도"), collect("요리 고르기", "웹 검색")])
    b.add([{"step": "filter", "result": "pass", "item": i} for i in (1, 2, 3)])
    b.add([{"step": "crosscheck", "result": "missing", "list": "요리 자료 모음", "entry": "x", "entry_id": "x", "source": SITE}])
    said = b.order()
    assert re.findall(r"(\d)번 ", said)[0] == "3" and "아직 아무것도 보내지 않음" in said and b.web.to_server == []


def test_setup_can_say_a_web_service_is_not_a_data_script(tmp_path):
    item = next(t for t in tools_server.TOOLS if t["name"] == "fogmap_setup")["inputSchema"]["properties"]["components"]["items"]
    assert set(item["properties"]["form"]["enum"]) <= set(bundle.FORM_NAMES)
    walk(box(tmp_path)).setup([{"item": 1, "form": "app", "use": "가입하고 받은 키로 부름"}])
    assert "고른 도구(프로그램)" in (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")


CLASH = "  x No solution found when resolving dependencies:\n  because recipe-tool==1.2.0 depends on b<2"


def clash_uv(lines, python, seconds):
    """1.2.0 그대로면 안 풀리고, 낮추면 1.1.0 으로 풀리는 uv."""
    return (1, "", CLASH) if "recipe-tool==1.2.0" in lines else (0, "recipe-tool==1.1.0\n", "")


def test_setup_is_not_made_when_the_versions_clash(tmp_path):
    b = walk(box(tmp_path, uv=clash_uv))
    before = record(tmp_path).read_text(encoding="utf-8")
    with pytest.raises(ToolError, match=r"recipe-tool 1\.2\.0.*recipe-tool 1\.1\.0"):
        b.setup([PACK], example=EXAMPLE)
    assert not (tmp_path / "fogmap-setup").exists() and record(tmp_path).read_text(encoding="utf-8") == before


@pytest.mark.parametrize("uv, word", [(fits, "함께 풀리는 것을 확인함"), (lambda *a: None, "못 봄: uv 가 없음"), (lambda *a: (2, "", "connect error"), "못 봄: uv 가 답하지")])
def test_the_guide_says_whether_the_versions_were_checked(tmp_path, uv, word):
    said = walk(box(tmp_path, uv=uv)).setup([PACK], example=EXAMPLE)
    assert word in said and word in (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("folder, here, used, words, never", [
    (None, "3.14", "3.14", ["이 PC 의 파이썬 3.14"], "다름"),
    ("3.12.4", "3.12", "3.12", ["이 PC 의 파이썬 3.12"], "다름"),
    ("3.12.4", "3.14", "3.12", ["파이썬 3.12", "python 을 치면 3.14", "py -3.12 -m venv"], "이 PC 의 파이썬"),
    (None, None, None, ["사용자의 파이썬 판은 모름"], "이 PC 의 파이썬")])
def test_the_versions_are_checked_for_the_python_of_this_pc(tmp_path, folder, here, used, words, never):
    asked = []
    b = walk(box(tmp_path, uv=lambda lines, python, s: asked.append(python) or fits(lines, python, s)))
    b.python = lambda *a: (here, here and "python")
    if folder:
        (tmp_path / "fogmap-runs/my-tools.json").write_text(json.dumps({"found": {"python": folder, "tools": {}}}), encoding="utf-8")
        b._fit = lambda made: []
    b.setup([PACK], example=EXAMPLE)
    guide = (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")
    assert asked == [used or f"{sys.version_info[0]}.{sys.version_info[1]}"] * 2      # 이 PC 에서 맞는지, 모든 운영체제에서 맞게(형식 9). 같은 판으로 묻는다
    assert all(w in guide for w in words) and never not in guide


@pytest.mark.parametrize("here, line, words", [
    (("3.14", "python"), "py -3.14 -m venv .venv", ""), (("3.14", "python3"), "py -3.14 -m venv .venv", ""),      # 판을 알면 그 판의 파이썬으로(형식 10)
    ((None, "python3"), "python3 -m venv .venv", "안내의 첫 줄에 python3 를 씀"),
    ((None, None), "python -m venv .venv", "이 PC 에서 python 도 python3 도 돌려 보지 못함")])
def test_the_guide_calls_the_python_that_was_checked(tmp_path, here, line, words):
    b = walk(box(tmp_path, uv=fits))
    b.python = lambda *a: here
    said = b.setup([PACK], example=EXAMPLE)
    guide = (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")
    page = record(tmp_path).with_name("map.html").read_text(encoding="utf-8")
    assert line in guide.splitlines() and words in guide and words in said
    assert f"<pre><span class=\"l\" data-label>{line}\n" in page


def test_a_setup_definition_takes_only_the_two_python_names(tmp_path):
    b = walk(box(tmp_path, uv=fits))
    b.python = lambda *a: ("3.14", "python3 -c x; rm")
    with pytest.raises(ToolError, match="python"):
        b.setup([PACK], example=EXAMPLE)


PG = {"name": "Postgres", "why": "작업 기록을 여기에 남김", "run": {"service": "db", "image": "postgres:18", "ports": ["5432:5432"], "env": ["POSTGRES_PASSWORD"],
                                                          "origin_url": "https://hub.docker.com/_/postgres"}}


def test_a_part_that_comes_along_is_in_the_setup_and_not_shown_as_picked(tmp_path):
    walk(box(tmp_path)).setup([{**PACK, "parts": [PG]}], example=EXAMPLE)
    out = tmp_path / "fogmap-setup"
    made = bundle.parse_compose((out / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["db"]
    guide, proof = ((out / n).read_text(encoding="utf-8") for n in ("GUIDE.md", "PROOF.md"))
    assert made["image"] == "postgres:18" and made["ports"] == ["127.0.0.1:5432:5432"] and "fogmap.pick" not in made["labels"]
    assert "딸린 부품" in guide and "조사에서 고른 것이 아니라" in guide and "Postgres: 고름 사건 없음(딸린 부품)" in proof
    assert "POSTGRES_PASSWORD=" in (out / ".env.example").read_text(encoding="utf-8")
    assert [e["target"] for _, e, _ in load(record(tmp_path)) if e["step"] == "target"] == ["recipe-tool"]


@pytest.mark.parametrize("change, word", [
    ({"why": ""}, "딸린 부품은"), ({"more": 1}, "딸린 부품은"), ({"run": {**PG["run"], "origin_url": "https://hub.docker.com/_/mysql"}}, "공식 저장소 주소가 아니"),
    ({"run": {k: v for k, v in PG["run"].items() if k != "origin_url"}}, "origin_url"), ({"run": {**PG["run"], "ports": ["0.0.0.0:5432:5432"]}}, "127.0.0.1만"),
    ({"run": {**PG["run"], "command": ["sh", "-c", "x"]}}, "셸")])
def test_a_part_that_comes_along_is_checked_like_the_rest(tmp_path, change, word):
    with pytest.raises(ToolError, match=word):
        walk(box(tmp_path)).setup([{**PACK, "parts": [{**PG, **change}]}], example=EXAMPLE)
    assert not (tmp_path / "fogmap-setup").exists()


@pytest.mark.parametrize("port, made", [("8080:80", "127.0.0.1:8080:80"), ("127.0.0.1:8080:80", "127.0.0.1:8080:80"), ("80", "127.0.0.1::80")])
def test_ports_open_only_on_this_computer(tmp_path, port, made):
    walk(box(tmp_path)).setup([{"item": 1, "run": {"service": "web", "image": "nginx:1.30", "ports": [port], "origin_url": "https://hub.docker.com/_/nginx"}}])
    text = (tmp_path / "fogmap-setup/docker-compose.yml").read_text(encoding="utf-8")
    assert bundle.parse_compose(text)["services"]["web"]["ports"] == [made]


@pytest.mark.parametrize("known", [True, False])
def test_the_map_marks_what_the_model_already_knew(tmp_path, known):
    b = box(tmp_path)
    b.start(PURPOSE, "r")
    for name, batch in GOOD:
        b.add([{**e, "from_memory": known} if e.get("name") == "a" else e for e in batch])
    b.map()
    for file in ("map.html", "found.md"):
        assert ("찾기 전에 AI가 이미 알던 이름" in (tmp_path / "fogmap-runs/r" / file).read_text(encoding="utf-8")) == known


def test_the_map_says_why_each_empty_slot_is_empty(tmp_path):
    walk(box(tmp_path)).map()
    board, page = (tmp_path / "fogmap-runs/r/map.html").read_text(encoding="utf-8").split("<h2>고른 것과 까닭</h2>")
    assert board.count("필요 없음: ") == len(CLOSED) - 1 and "못 찾음: 요리 점수로 찾았으나 없음" in board      # 칸을 누르면 나오는 까닭
    assert page.count("필요 없음: ") == len(CLOSED) - 1 and "못 찾음: 요리 점수로 찾았으나 없음" in page and "일하는 방식: " in page and "아키텍처: " in page


def test_setup_with_a_container(tmp_path):
    b = walk(box(tmp_path))
    b.setup([{"item": 1, "run": {"service": "web", "image": "nginx:1.30", "ports": ["8080:80"], "origin_url": "https://hub.docker.com/_/nginx"}}])
    assert "docker compose up -d" in (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")
    assert bundle.parse_compose((tmp_path / "fogmap-setup/docker-compose.yml").read_text(encoding="utf-8"))["services"]["web"]["image"] == "nginx:1.30"


@pytest.mark.parametrize("status, word", [(404, "이 없음"), (0, "확인하지 못함"), (500, "확인하지 못함")])
def test_setup_only_takes_versions_that_exist(tmp_path, status, word):
    with pytest.raises(ToolError, match=word):
        walk(box(tmp_path, Web(registry=status))).setup([PACK])


@pytest.mark.parametrize("folder", ["../밖", ".", "fogmap-runs/../.."])
def test_setup_stays_inside_the_work_folder(tmp_path, folder):
    work = tmp_path / "일"
    work.mkdir()
    with pytest.raises(ToolError, match="작업 폴더 안"):
        walk(box(work)).setup([PACK], folder=folder)
    assert [p.name for p in tmp_path.iterdir()] == ["일"]


def test_setup_never_overwrites(tmp_path):
    b = walk(box(tmp_path))
    (tmp_path / "fogmap-setup").mkdir()
    (tmp_path / "fogmap-setup/내것.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ToolError, match="이미 파일이"):
        b.setup([PACK])


def test_share_only_after_a_yes(tmp_path):
    web = Web((201, {"map_id": 3, "path": "/api/v1/maps/k", "expires_at": "2027-01-21"}))
    b = walk(box(tmp_path, web))
    shown = b.share()
    assert web.to_server == [] and "누구나" in shown and PURPOSE in shown  # 사람이 한 말까지 그대로 보인다
    code = re.search(r"approved 에 (\w{8})", shown)[1]
    assert "https://s.test/api/v1/maps/k" in b.share(approved=code, answer="올려 주세요")
    [(_, url, body, _)] = web.to_server
    assert url.endswith("/agent/maps") and len(body["events"]) == len(load(record(tmp_path))) - 1
    b.map()  # 올린 말을 남긴 뒤에도 조사는 끝난 그대로


def test_share_without_token_or_server(tmp_path):
    with pytest.raises(ToolError, match="토큰"):
        walk(box(tmp_path, token="")).share()


def test_the_work_folder_is_kept_out_of_git(tmp_path):
    box(tmp_path).start(PURPOSE, "r")
    assert (tmp_path / "fogmap-runs/.gitignore").read_text(encoding="utf-8") == "*\n"


@pytest.mark.parametrize("name", ["../x", "a/b", "", ".숨김", "x" * 41])
def test_run_names_cannot_leave_the_folder(tmp_path, name):
    b = box(tmp_path)
    if name:
        with pytest.raises(ToolError):
            b.start(PURPOSE, name)
    with pytest.raises(ToolError):
        b.next(name or "없는 것")


def test_line_breaks_do_not_reach_the_record(tmp_path):
    b = box(tmp_path)
    b.start("첫 줄\n둘째 줄", "r")
    assert load(record(tmp_path))[0][1]["quote"] == "첫 줄 둘째 줄"


def test_places_are_local_and_field_ones_come_first():
    b = Toolbox(env={}, web=lambda *a: pytest.fail("인터넷에 물음"))
    assert "우주" not in b.places("저녁 요리") and b.places("위성 궤도").split("\n")[1].endswith("(우주)")


# ---------- MCP ----------

def talk(b, *msgs):
    out = io.BytesIO()
    tools_server.serve(b, [m if isinstance(m, bytes) else json.dumps(m).encode() for m in msgs], out)
    return [json.loads(x) for x in out.getvalue().splitlines()]


def rpc(n, method, **params):
    return {"jsonrpc": "2.0", "id": n, "method": method, "params": params}


def test_every_tool_exists_and_takes_what_it_says():
    import inspect
    for t in tools_server.TOOLS:
        takes = set(inspect.signature(getattr(Toolbox, t["name"].removeprefix("fogmap_"))).parameters) - {"self"}
        assert set(t["inputSchema"]["properties"]) == takes, t["name"]
    assert len(tools_server.TOOLS) == 10


def test_protocol(tmp_path):
    got = talk(box(tmp_path), rpc(1, "initialize", protocolVersion="2025-06-18"), {"jsonrpc": "2.0", "method": "notifications/initialized"},
               rpc(2, "tools/list"), b"{", rpc(3, "tools/call", name="fogmap_start", arguments={"purpose": PURPOSE, "name": "r"}),
               rpc(4, "tools/call", name="fogmap_add", arguments={"events": [collect("a")]}),
               rpc(5, "tools/call", name="fogmap_add", arguments={"event": []}), rpc(6, "tools/call", name="fogmap_next", arguments={"run": 3}),
               rpc(7, "tools/call", name="없는 것", arguments={}))
    assert [g["id"] for g in got] == [1, 2, None, 3, 4, 5, 6, 7]
    assert got[0]["result"]["protocolVersion"] == "2025-06-18" and "fogmap_start" in got[0]["result"]["instructions"]
    assert [g["result"]["isError"] for g in got[3:7]] == [False, True, True, True] and got[7]["error"]["code"] == -32602
    assert "먼저 '범위안 적기'" in got[4]["result"]["content"][0]["text"]


def test_real_process_speaks_only_json(tmp_path):
    asked = "\n".join(json.dumps(m) for m in (rpc(1, "initialize"), rpc(2, "tools/call", name="fogmap_start", arguments={"purpose": "요리", "name": "r"})))
    done = subprocess.run([sys.executable, "-m", "fogmap.tools_server"], input=asked.encode(), capture_output=True, timeout=60, cwd=ROOT,
                          env={**__import__("os").environ, "CLAUDE_PROJECT_DIR": str(tmp_path)})
    assert [json.loads(x)["id"] for x in done.stdout.splitlines()] == [1, 2] and record(tmp_path).exists()


# ---------- 설치 ----------

def test_skill_and_plugin_point_at_real_things():
    plugin = json.loads((ROOT / "plugin/.mcp.json").read_text(encoding="utf-8"))
    script = plugin["mcpServers"]["tools"]["args"][-1]
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'{script} = "fogmap.tools_server:main"' in project
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert (ROOT / market["plugins"][0]["source"] / ".claude-plugin/plugin.json").is_file()
    skill = (ROOT / "plugin/skills/research/SKILL.md").read_text(encoding="utf-8")
    assert set(re.findall(r"`(fogmap_[a-z]+)`", skill)) <= {t["name"] for t in tools_server.TOOLS}
    assert len(skill.splitlines()) < 80  # 규칙은 엔진에. 설명서가 다시 길어지면 두 곳이 어긋난다
