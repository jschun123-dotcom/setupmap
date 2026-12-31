"""옆 지도판(plugin-map, 이슈 #415)이 엔진과 같은 수를 세는지. 판의 그리기와 누르기는 `claude plugin test plugin-map` 이 본다.

셈을 견주는 시험은 node 23.6 이상이 있어야 돌고, 없으면 건너뛴다. FOGMAP_NEED_NODE=1 이면 건너뛰지 않고 실패한다.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_steps import GOOD

from fogmap.count import count_events
from fogmap.record import ALL_SLOTS, FOURTEEN_SLOTS, SLOT_NO, SLOTS, TWELVE_SLOTS, asked_slots, closed_slots
from fogmap.steps import submit
from fogmap.toolbox import NAME_RE
from fogmap.view import ROWS, _in_slot, _Story

HOOKS = Path(__file__).resolve().parents[1] / "plugin-map/hooks"
# 지도 계산(map.ts)은 다른 것을 부르지 않아 node 만으로 돈다
CHART = ("const m = await import(process.argv[1]); let t = ''; for await (const c of process.stdin) t += c;"
         "const all = m.parse(t); const out = m.chart(all, all.length, false);"
         "console.log(JSON.stringify({ ...out, unseen: m.unseen(out), keys: Object.keys(m.NAMES), count: m.count(out), shown: m.stagesOf(out).flatMap(s => s.slots.map(x => x[0])) }))")


def node_can_read_ts():
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    major, minor = map(int, re.match(r"v(\d+)\.(\d+)", version).groups())
    return (major, minor) >= (23, 6)               # 이때부터 깃발 없이 .ts 를 읽음


def need_node():
    if node_can_read_ts():
        return
    why = "node 23.6 이상이 없음"
    if os.environ.get("FOGMAP_NEED_NODE") == "1":
        pytest.fail(f"FOGMAP_NEED_NODE=1 인데 {why}")
    pytest.skip(why)


def chart(events):
    text = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events)
    ran = subprocess.run([shutil.which("node"), "--input-type=module", "-e", CHART, (HOOKS / "map.ts").as_uri()],
                         input=text, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


def test_run_name_rule_is_the_same():
    line = re.search(r"const RUN = /(.+)/ //", (HOOKS / "register.tsx").read_text(encoding="utf-8"))
    assert line.group(1) == NAME_RE.pattern


@pytest.mark.parametrize("version", [None, "v22.11.0"])
@pytest.mark.parametrize("need, outcome", [("1", pytest.fail.Exception), ("", pytest.skip.Exception)])
def test_missing_or_old_node_fails_only_when_required(monkeypatch, version, need, outcome):
    monkeypatch.setattr(shutil, "which", lambda _: version and "node")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=version))
    monkeypatch.setenv("FOGMAP_NEED_NODE", need)
    with pytest.raises(outcome):
        need_node()


def test_map_counts_like_the_engine():
    """단계마다 끊어 가며 견준다. 조사가 도는 동안에도 수가 어긋나면 안 되기 때문."""
    need_node()
    events = []
    for phase, batch in GOOD:
        events, _ = submit(events, batch, "r", "ai:시험")
        count = count_events([(n, e, None) for n, e in enumerate(events, 1)], require_clean=False)
        got = chart(events)
        assert set(got["keys"]) == set(ALL_SLOTS) and set(got["slots"]) == set(got["shown"]) == set(SLOTS), phase
        assert got["read"] == count["flow"]["read"], phase
        assert got["picked"] == count["picks"]["count"], phase
        assert {k: s["closed"] for k, s in got["slots"].items() if s["closed"]} == closed_slots(events), phase
    assert (got["read"], got["picked"], got["isDone"], got["unseen"], got["now"]) == (2, 1, True, 0, None)


SCOPE = {"step": "scope", "result": "planned"}


@pytest.mark.parametrize("events, want", [
    ([], SLOTS),                                                                                    # 아직 범위안이 없음
    ([{**SCOPE, "slot_set": 18}], SLOTS), ([{**SCOPE, "slot_set": 14}], FOURTEEN_SLOTS),
    ([{**SCOPE, "slot_set": 14}, {"step": "collect", "item": 1, "slot": "settings"}], FOURTEEN_SLOTS),
    ([{**SCOPE, "slot_set": 12}, {"step": "collect", "item": 1, "slot": "process"}], TWELVE_SLOTS),
    ([{**SCOPE, "slot_set": 12}, {"step": "collect", "item": 1, "slot": "architecture"}], TWELVE_SLOTS),   # 적힌 묶음이 먼저
    ([SCOPE], TWELVE_SLOTS),                                                                        # 묶음을 적기 전에 시작한 기록
    ([SCOPE, {"step": "collect", "item": 1, "slot": "data"}], TWELVE_SLOTS),
    ([SCOPE, {"step": "collect", "item": 1, "slot": "architecture"}], FOURTEEN_SLOTS),
    ([SCOPE, {"step": "collect", "item": 1, "slot": "kept_at"}], SLOTS), ([SCOPE, {"step": "stop", "closed": {"outside": "필요 없음: 없음"}}], SLOTS),
    ([SCOPE, {"step": "stop", "closed": {"standard": "필요 없음: 없음"}}], FOURTEEN_SLOTS),
])
def test_map_shows_the_slots_of_that_record(events, want):
    """자리가 열둘이던 때의 기록은 그때의 자리로, 열넷이던 때의 것은 열넷으로, 새 기록은 열여덟으로. 어느 묶음인지는 엔진과 같은 규칙"""
    need_node()
    got = chart(events)
    assert set(got["slots"]) == set(got["shown"]) == set(want) == set(asked_slots(events)) and got["count"] == len(want)


def test_an_old_record_keeps_what_was_read_and_picked_in_its_old_slot():
    need_node()
    got = chart([SCOPE, {"step": "collect", "item": 1, "name": "칸반", "slot": "process"}, {"step": "read", "item": 1, "result": "read"},
                 {"step": "pick", "item": 1, "result": "picked", "slot": "process", "reason": "첫째: 혼자 씀"}])
    assert got["slots"]["process"] == {"found": 1, "read": 1, "picks": [{"item": 1, "name": "칸반", "why": "첫째: 혼자 씀"}], "others": [], "closed": ""}
    assert (got["nowhere"], got["unseen"]) == (0, len(TWELVE_SLOTS) - 1)


def test_what_was_read_but_not_picked_has_the_same_reason_as_the_page():
    """고른 것이 먼저, 그다음 읽은 것. 차례와 까닭이 결과 문서의 칸을 눌렀을 때와 같다. 읽지 않은 것은 옆의 판에만 없다."""
    need_node()
    events = [SCOPE]
    for n in range(1, 13):                       # 열둘째까지 두어 글자 차례(1, 10, 2)가 아니라 번호 차례인지도 봄
        events += [{"step": "collect", "item": n, "name": f"후보{n}", "slot": "data", "source": f"https://a.example/{n}"}]
        events += [{"step": "read", "item": n, "result": "read", "source": f"https://a.example/{n}"}] if n != 5 else []
        events += [{"step": "judge", "item": n, "result": "쓸모 있음", "useful": True, "reason": f"판단{n}"}] if n not in (5, 6) else []
    events += [{"step": "pick", "item": n, "result": result, "slot": "data", "reason": why} for n, result, why in (
        (11, "picked", "첫째: 바로 씀"), (3, "picked", "둘째: 함께 씀"), (4, "picked", "셋째"), (4, "unpicked", "3번 대신 쓰지 않음"))]
    got = chart(events)["slots"]["data"]
    mine = [(one["name"], one["why"], on) for key, on in (("picks", True), ("others", False)) for one in got[key]]
    story = _Story(events)
    page = [(re.search(r"후보\d+", name)[0], re.sub(r"<[^>]+>", "", why).strip(), on == " class=on") for on, name, why in re.findall(
        r'<li( class=on)?><div class="name">(.*?)</div><p>(.*?)<(?:/p|a )', _in_slot(story, "data", range(1, 13), ""), re.S)]
    assert mine == [one for one in page if one[0] != "후보5"] and len(page) == 12
    assert mine[:2] == [("후보3", "둘째: 함께 씀", True), ("후보11", "첫째: 바로 씀", True)]
    assert ("후보4", "3번 대신 쓰지 않음", False) in mine and ("후보6", "읽음", False) in mine and ("후보7", "판단7", False) in mine


def test_stages_are_the_same_as_the_web():
    """자리마다의 단계는 웹과 같다. 자리를 더할 때 한쪽만 바뀌지 않게"""
    root = HOOKS.parents[1]
    web = (root / "service/backend/src/fogmap_web/modules/m03_scope/draft.py").read_text(encoding="utf-8")
    stage_of = dict(re.findall(r'(\d+): "(\w+)"', re.search(r"STAGE_OF.*?=\s*\{(.*?)\}", web, re.S)[1]))
    order = re.findall(r'"(\w+)"', re.search(r"^STAGES.*?=\s*\((.*?)\)", web, re.S | re.M)[1])
    rows = re.findall(r"land: '#\w+', slots: (\[\[.*?\]\])", (HOOKS / "map.ts").read_text(encoding="utf-8"))
    mine = {key: order[i] for i, row in enumerate(rows) for key in re.findall(r"\['(\w+)'", row)}
    assert mine == {key: stage_of[str(SLOT_NO[key])] for key in ALL_SLOTS}


def test_the_side_board_has_the_same_rows_as_the_page():
    """터미널 옆의 판과 결과 문서의 판은 같은 자리에 같은 칸을 둔다."""
    text = re.search(r"export const ROWS.*?= \[\n(.*?)^\]", (HOOKS / "map.ts").read_text(encoding="utf-8"), re.S | re.M)[1]
    assert tuple((name, tuple(re.findall(r"'(\w+)'", keys))) for name, keys in re.findall(r"\['([^']+)', \[(.*?)\]\]", text)) == ROWS
