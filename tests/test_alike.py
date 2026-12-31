"""맨 위의 두 칸 '이미 있는 비슷한 프로젝트'와 '무엇이 다른가'(이슈 #436, 결정 095): 읽은 것만 옮기고, 못 본 것은 못 봤다고 적는다."""
import io
import json
import re
from pathlib import Path

import pytest
from test_steps import CLOSED, GOOD, SITE, submit
from test_toolbox import EXAMPLE, PACK, PURPOSE, box, record, walk

from fogmap import alike, steps, tools_server
from fogmap.bundle import check_folder
from fogmap.record import load

NOTE = "본 곳: 첫 화면. 쓴 것: Go, SQLite; 라이선스: MIT; 마지막으로 고친 때: 2026-12-01; 다른 점: 달마다 견주는 그래프가 없음"


def found(note=NOTE, rescue_slot="service"):
    """시험 조사에 비슷한 프로젝트를 넣은 것: 1번은 고른 자료, 2번은 읽고 고르지 않은 서비스, 4번은 목록에서 되살려 읽지 않은 서비스."""
    out = []
    for _, batch in GOOD:
        for e in json.loads(json.dumps(batch)):
            if e["step"] == "collect" and e["name"] == "b":
                e["slot"] = "service"
            if e["step"] == "rescue" and rescue_slot:
                e["slot"] = rescue_slot
            if e["step"] == "read" and e["item"] == 2 and note:
                e["note"] = note
            out.append(e)
    return out


def events(*args, **more):
    return submit([], found(*args, **more), "r", "ai:시험")[0]


def section(text):
    return text[text.index(alike.HEAD):].split("\n## ")[0], text[text.index(alike.DIFFERENT):].split("\n## ")[0]


def test_what_was_written_while_reading_is_shown():
    top, different = section("\n".join(alike.lines(events())))
    assert top.splitlines()[4:9] == ["- **b** <https://r.example.org/b>", "  - 의도와 겹치는 정도: 쓸모 있음으로 판정. 검색이 됨", "  - 쓴 것: Go, SQLite",
                                     "  - 라이선스: MIT", "  - 마지막으로 고친 때: 2026-12-01"]
    assert "읽지 않은 것: d <https://r.example.org/> (가입해야 볼 수 있음)" in top and "**a**" not in top
    assert "- **b**: 달마다 견주는 그래프가 없음 (AI 초안)" in different and "사람이 적는 줄" in different


def test_what_was_not_written_is_said_to_be_unknown():
    top, different = section("\n".join(alike.lines(events(note=None))))
    assert [x.split(": ")[1] for x in top.splitlines() if x.startswith("  - ")][1:] == ["확인 못 함"] * 3
    assert "- **b**: 따로 적지 않음. 고르지 않은 까닭: 1번 대신 쓰지 않음. 재료가 글 속에 있음 (AI 초안)" in different


def test_a_page_that_gave_no_text_tells_nothing():
    """열었으나 글을 못 읽은 곳에 적은 것은 옮기지 않는다."""
    made = [e for e in found() if not (e["step"] in ("judge", "pick") and e["item"] == 2)]
    next(e for e in made if e["step"] == "read" and e["item"] == 2)["result"] = "no-text"
    text = "\n".join(alike.lines(submit([], made, "r", "ai:시험")[0]))
    assert "SQLite" not in text and "b <https://r.example.org/b> (열었으나 글을 읽지 못함)" in text and "초안을 쓰지 않았습니다" in text


def test_none_found_says_so_and_why():
    text = "\n".join(alike.lines(submit([], [e for _, batch in GOOD for e in batch], "r", "ai:시험")[0]))
    top, different = section(text)
    assert f"하나도 찾지 못했습니다. 없다는 뜻은 아닙니다. 조사가 적은 까닭: {CLOSED['service']}" in top and "초안을 쓰지 않았습니다" in different


def test_a_record_that_never_had_the_place_does_not_say_none():
    old = [{"step": "scope", "seq": 1}, {"step": "collect", "item": 1, "name": "a", "slot": "tool", "source": SITE}]
    assert "따로 적지 않았습니다. 있는지는 확인 못 함" in "\n".join(alike.lines(old))


def test_rescued_without_a_place_is_named_apart():
    assert "비슷한 프로젝트인지 적혀 있지 않은 것: d" in "\n".join(alike.lines(events(rescue_slot=None)))


def test_a_raw_file_is_shown_as_its_repository():
    made = [{**e, "source": "https://raw.githubusercontent.com/demo/app/main/README.md"} if e["step"] == "read" and e["item"] == 2 else e for e in found()]
    assert "- **b** <https://github.com/demo/app>" in alike.lines(submit([], made, "r", "ai:시험")[0])


def test_a_name_cannot_forge_a_heading():
    made = found(note=NOTE)
    text = "\n".join(alike.lines([{**e, "name": "b\n## 가짜"} if e.get("name") == "b" else e for e in submit([], made, "r", "ai:시험")[0]]))
    assert [x for x in text.splitlines() if x.startswith("## ")] == [alike.HEAD, alike.DIFFERENT]


def test_the_tool_shows_them_first_in_every_text(tmp_path):
    b = box(tmp_path)
    b.start(PURPOSE, "r")
    b.add(found())
    said = b.map()
    file = (tmp_path / "fogmap-runs/r/found.md").read_text(encoding="utf-8")
    assert said.startswith(alike.HEAD) and next(x for x in file.splitlines() if x.startswith("## ")) == alike.HEAD
    made = b.setup([PACK], example=EXAMPLE)
    assert made.startswith(alike.HEAD) and made.index(alike.HEAD) < made.index(alike.DIFFERENT) < made.index("\n셋업: ")
    for text in (said, made):
        top, different = section(text)
        assert "- **b** <https://r.example.org/b>" in top and "  - 쓴 것: Go, SQLite" in top and "- **b**: 달마다 견주는 그래프가 없음 (AI 초안)" in different
    guide = (tmp_path / "fogmap-setup/GUIDE.md").read_text(encoding="utf-8")
    assert [x for x in guide.splitlines() if x.startswith("## ")][:2] == [alike.HEAD, alike.DIFFERENT]


@pytest.mark.parametrize("fmt, shown", [(4, False), (5, True), (6, True), (7, True)])
def test_a_setup_made_before_stays_as_it_is(tmp_path, fmt, shown):
    """형식 4 로 만든 옛 묶음은 다시 만들어도 두 칸이 없고 폴더 검사를 통과한다. 형식 5 부터는 두 칸이 있고, 지우면 검사가 잡는다. 슬라이드는 형식 6 부터, AI가 저절로 읽는 파일은 형식 7 부터."""
    from fogmap.bundle import build
    b = walk(box(tmp_path))
    b.setup([PACK], no_example="시험")
    made = json.loads((tmp_path / "fogmap-setup/bundle.json").read_text(encoding="utf-8"))
    defn = {"format": fmt, "bundle": "x", "version": 1, "project": "p", "run": "r", "no_example": "시험",
            "components": [{k: v for k, v in c.items() if k != "component_no"} for c in made["components"]]}
    rows, out = load(record(tmp_path)), tmp_path / "out"
    build(defn, rows, str(out))
    guide = (out / "GUIDE.md").read_text(encoding="utf-8")
    assert (out / "slides.html").exists() is (fmt >= 6) and {(out / n).exists() for n in ("AGENTS.md", "CLAUDE.md")} == {fmt == 7}
    assert (alike.HEAD in guide) is shown and check_folder(str(out), defn, rows)[0] == []
    if shown:
        (out / "GUIDE.md").write_text(guide.replace(alike.HEAD, "## 다른 제목"), encoding="utf-8", newline="\n")
        assert any("GUIDE.md" in p for p in check_folder(str(out), defn, rows)[0])


def test_the_boxes_of_the_real_cli_run():
    """CLI 시험(이슈 #414)의 실제 기록. 이름표를 적으라는 지시가 없던 때라 세 칸은 비고, 기록에 있는 이름과 판정과 까닭만 나온다."""
    rows = [e for _, e, _ in load(Path(__file__).parent / "fixtures" / "cli414_workout.jsonl")]
    top, different = section("\n".join(alike.lines(rows)))
    names = [e["name"] for e in rows if e["step"] == "collect" and e.get("slot") == "service"]
    assert sorted(re.findall(r"^- \*\*(.+?)\*\*", top, re.M)) == sorted(names) and len(names) == 6 and {"workout-tracker", "FitTrackee"} < set(names)
    assert top.count("확인 못 함") == 6 * 3 and "적혀 있지 않은 것: Endurain" in top
    for e in rows:
        if e["step"] == "judge" and e["item"] in {r["item"] for r in rows if r.get("slot") == "service"}:
            assert e["reason"] in top
    assert "- **FitTrackee**: 따로 적지 않음. 고르지 않은 까닭: 26번 대신 쓰지 않음." in different and "- **workout-tracker**: 아직 적지 않음" in different


# ---------- 도구가 돌려주는 답의 칸 (결정 113) ----------

def told(b, name, **args):
    out = io.BytesIO()
    tools_server.serve(b, [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}).encode()], out)
    return json.loads(out.getvalue())["result"]


def test_the_answer_carries_the_fields_and_the_text_is_as_before(tmp_path):
    b = box(tmp_path)
    b.start(PURPOSE, "r")
    first = told(b, "fogmap_add", events=found())
    assert set(first) == {"content", "isError"}                     # 다른 도구의 답은 그대로
    for got in (told(b, "fogmap_map"), told(b, "fogmap_setup", components=[PACK], example=EXAMPLE)):
        text, made = got["content"][0]["text"], got["structuredContent"]
        assert not got["isError"] and len(got["content"]) == 1 and text.startswith(alike.HEAD) and set(made) == {"text", "similar", "different"}
        assert made["text"] == text                                  # 칸이 있으면 글을 버리는 AI 도구에서도 경로와 다음 할 일이 남는다
        assert made["similar"]["projects"] == [{"name": "b", "url": "https://r.example.org/b", "picked": False, "overlap": "쓸모 있음으로 판정. 검색이 됨", "used": "Go, SQLite",
                                                "license": "MIT", "changed": "2026-12-01"}]
        assert made["similar"]["unread"] == [{"name": "d", "url": "https://r.example.org/", "why": "가입해야 볼 수 있음"}]
        assert made["different"]["projects"] == [{"name": "b", "text": "달마다 견주는 그래프가 없음", "draft": True}]
    refused = told(b, "fogmap_setup", components=[])
    assert refused["isError"] and set(refused) == {"content", "isError"}


def real():
    return [e for _, e, _ in load(Path(__file__).parent / "fixtures" / "cli414_workout.jsonl")]


NONE = [e for _, batch in GOOD for e in batch]
OLD = [{"step": "scope", "seq": 1}, {"step": "collect", "item": 1, "name": "a", "slot": "tool", "source": SITE}]


@pytest.mark.parametrize("made, state", [(events, "found"), (lambda: events(note=None), "found"), (lambda: events(rescue_slot=None), "found"), (real, "found"),
                                         (lambda: submit([], NONE, "r", "ai:시험")[0], "none"), (lambda: OLD, "skipped")])
def test_every_field_is_in_the_text_and_the_text_has_no_more(made, state):
    """글을 다시 읽어 칸과 견준다."""
    made = made()
    got, (top, different) = alike.fields(made), section("\n".join(alike.lines(made)))
    similar = got["similar"]
    assert similar["state"] == state and similar["said"] in top and got["different"]["said"] in different
    rows = re.findall(r"^- \*\*(.+?)\*\* <(.+?)>( \(이번에 고름\))?\n  - 의도와 겹치는 정도: (.+)\n  - 쓴 것: (.+)\n  - 라이선스: (.+)\n  - 마지막으로 고친 때: (.+)$", top, re.M)
    assert [(n, u, bool(p), o, w, x, c) for n, u, p, o, w, x, c in rows] == [tuple(p[k] for k in ("name", "url", "picked", "overlap", "used", "license", "changed"))
                                                                             for p in similar["projects"]]
    assert [f"{p['name']} <{p['url']}> ({p['why']})" in top for p in similar["unread"]] == [True] * (("읽지 않은 것: " in top) and len(similar["unread"]) or 0)
    assert ("비슷한 프로젝트인지 적혀 있지 않은 것: " + ", ".join(similar["unlabelled"]) in top) is bool(similar["unlabelled"])
    said = [x for x in different.splitlines() if x.startswith("- **") and "사람이 적는 줄" not in x]
    assert said == [f"- **{p['name']}**: {p['text']}" + (" (AI 초안)" if p["draft"] else "") for p in got["different"]["projects"]]


def test_a_field_carries_no_key_of_an_address():
    made = [{**e, "source": "https://u:pw9@h.example/b?v=1&token=t0k9", "note": NOTE + " https://h.example/?key=k9k"} if e["step"] == "read" and e["item"] == 2 else e for e in events()]
    said = json.dumps(alike.fields(made))
    assert "https://h.example/b?v=1" in said and not [x for x in ("pw9", "t0k9", "k9k") if x in said]


KEYS = ("pw9", "t0k9", "k9k", "s1g9", "alice", "bob", "ghp_" + "a1" * 15)
LEAKY = f"https://u:pw9@h.example/b?v=1&token=t0k9&X-Amz-Signature=s1g9&contact=alice@example.com&cc=bob%40example.com https://h.example/?key=k9k https://h.example/%67hp_{'a1' * 15}/x"


@pytest.mark.parametrize("step, key", [("collect", "source"), ("rescue", "source"), ("rescue", "name"), ("skip", "reason"), ("judge", "reason"), ("read", "note")])
def test_no_place_of_the_fields_carries_a_key(step, key):
    """어느 사건의 어느 글에 열쇠나 이메일이 든 주소가 적혀 있어도 칸과 글에 나오지 않는다."""
    made = [{**e, key: (LEAKY.split()[0] if key == "source" else NOTE + " " + LEAKY)} if e["step"] == step and e.get("item") in (2, 4) else e for e in events()]
    assert made != events()
    for said in (json.dumps(alike.fields(made), ensure_ascii=False), "\n".join(alike.lines(made))):
        assert "h.example" in said or (step, key) == ("collect", "source")        # 2번은 읽은 주소가, 4번은 되살린 주소가 보인다
        assert not [x for x in KEYS if x in said]


def test_a_place_that_is_not_in_the_record_is_nowhere():
    """칸은 기록에서만 나와, 기록에 없으면 이름도 주소도 수도 없다. 평가에서 막은 곳이 기록에 오르지 않는 것은 막는 목록이 있는 웹 쪽 시험이 본다
    (service/backend/tests/integration/test_shut.py 의 test_a_shut_project_is_in_neither_the_text_nor_the_fields_of_the_tool)."""
    kept = [e for e in events() if e.get("item") != 2]
    got = alike.fields(kept)
    assert got["similar"]["state"] == "unread" and got["similar"]["projects"] == got["different"]["projects"] == []
    assert [p["name"] for p in got["similar"]["unread"]] == ["d"] and "r.example.org/b" not in json.dumps(got) and "0개" not in got["similar"]["said"]


def test_only_what_the_ai_wrote_is_called_a_draft():
    """읽고도 다른 점을 적지 않은 곳(실제 기록)에는 초안 표시가 붙지 않는다."""
    drafts = {p["name"]: (p["text"], p["draft"]) for p in alike.fields(real())["different"]["projects"]}
    assert drafts["workout-tracker"] == ("아직 적지 않음", False) and drafts["FitTrackee"][1] is True


def told_at(phase):
    """그 단계에서 조사하는 AI 가 받는 글."""
    made = []
    for name, batch in GOOD:
        if name == phase:
            return steps.guide(made)
        made, _ = submit(made, batch, "r", "ai:시험")


def test_the_form_the_researcher_is_given_is_the_form_we_read():
    """지시가 알려 준 꼴의 점(…)만 채우면 네 칸이 모두 나온다(이슈 #484). 이름표가 어긋나면 적어도 '확인 못 함'이 된다."""
    form = next(x["note"] for line in told_at("read").splitlines() if line.startswith("{") and "note" in (x := json.loads(line)))
    note = re.sub("…", lambda _, n=iter("가1나2다3라"): next(n), form)
    assert alike.seen(note) == dict(zip(alike.LABELS, [("가", ("https://1",)), ("나", ("https://2",)), ("다", ("https://3",)), ("라", ())])) and form in told_at("read").split("넣을 꼴:")[0]
    row = alike.fields(events(note=note))
    assert [row["similar"]["projects"][0][k] for k in ("used", "license", "changed")] == list("가나다") and row["different"]["projects"][0]["text"] == "라"


def test_an_unfilled_form_is_not_an_answer():
    made = events(note=steps.ALIKE_NOTE.replace("라이선스: …", "라이선스: MIT"))
    row = alike.fields(made)["similar"]["projects"][0]
    assert (row["used"], row["license"], row["changed"]) == (alike.UNKNOWN, "MIT", alike.UNKNOWN)
    assert "  - 라이선스: MIT" in alike.lines(made)      # 점이 남은 주소는 적지 않은 것이라 보이지 않는다


# ---------- 값마다 본 쪽의 주소 (결정 129) ----------

HOME, FILE, HUB = "https://github.com/demo/app", "https://github.com/demo/app/blob/main/LICENSE", "https://hub.docker.com/r/demo/app/tags"


def reads(*pairs):
    """2번을 (연 주소, note)마다 한 번씩 읽은 조사."""
    out = []
    for e in found(note=None):
        out += [{**e, "source": at, "note": note} for at, note in pairs] if e["step"] == "read" and e["item"] == 2 else [e]
    return submit([], out, "r", "ai:시험")[0]


def shown(made):
    """사람이 보는 값의 줄 셋."""
    return [x[4:] for x in alike.lines(made) if x.startswith("  - ") and x[4:].split(":")[0] in alike.LABELS]


def test_each_value_is_shown_with_the_page_it_was_seen_on():
    made = reads((HOME, f"쓴 것: Go (본 곳: {HOME}); 라이선스: MIT (본 곳: {FILE}); 마지막으로 고친 때: 2026-12-01 (본 곳: {HUB}); 다른 점: 없음"))
    assert shown(made) == ["쓴 것: Go", f"라이선스: MIT <{FILE}>", f"마지막으로 고친 때: 2026-12-01 <{HUB}>"]      # 프로젝트의 주소와 같으면 되풀이하지 않는다


def test_the_fields_of_the_answer_stay_as_they_were():
    """주소를 적어도 도구가 돌려주는 답의 칸 이름과 값은 적지 않은 때와 같다(결정 113의 계약)."""
    plain = "쓴 것: Go; 라이선스: MIT; 마지막으로 고친 때: 2026-12-01; 다른 점: 없음"
    with_pages = f"쓴 것: Go (본 곳: {HOME}); 라이선스: MIT (본 곳: {FILE}); 마지막으로 고친 때: 2026-12-01 (본 곳: {HUB}); 다른 점: 없음"
    assert alike.fields(reads((HOME, plain))) == alike.fields(reads((HOME, with_pages)))


@pytest.mark.parametrize("again, license, changed", [
    (f"마지막으로 고친 때: 2026-12-09 (본 곳: {HUB})", FILE, HUB),                  # 새로 본 칸만 다시 적음
    ("라이선스: MIT; 마지막으로 고친 때: 2026-12-09", FILE, HUB),                   # 같은 값을 주소 없이 옮겨 적음
    (f"라이선스: MIT (본 곳: {HOME}); 마지막으로 고친 때: 2026-12-09", HOME, HUB),  # 주소를 새로 적었으면 새 주소
])
def test_reading_again_does_not_move_the_other_values(again, license, changed):
    made = reads((HOME, f"라이선스: MIT (본 곳: {FILE}); 다른 점: 없음"), (HUB, again))
    assert shown(made)[1:] == [f"라이선스: MIT <{license}>", "마지막으로 고친 때: 2026-12-09"] and changed == alike.fields(made)["similar"]["projects"][0]["url"]


def test_a_value_without_a_page_keeps_the_page_it_was_read_on():
    """주소를 적지 않은 앞의 꼴도 다시 읽은 쪽의 주소로 넘어가지 않는다."""
    assert shown(reads((HOME, "쓴 것: Go; 라이선스: MIT"), (HUB, "쓴 것: Go; 마지막으로 고친 때: 2026-12-01")))[:2] == [f"쓴 것: Go <{HOME}>", f"라이선스: MIT <{HOME}>"]


def test_a_raw_file_named_for_a_value_is_shown_as_it_is():
    raw = "https://raw.githubusercontent.com/demo/app/main/go.mod"
    assert shown(reads((raw, f"쓴 것: Go (본 곳: {raw}); 라이선스: MIT")))[:2] == [f"쓴 것: Go <{raw}>", "라이선스: MIT"]
    assert shown(reads((raw, "쓴 것: Go"), (HUB, "마지막으로 고친 때: 2026-12-01")))[0] == f"쓴 것: Go <{raw}>"      # 앞에 읽은 파일도 그 파일로


@pytest.mark.parametrize("text, value, page", [
    (f"MIT (본 곳: {FILE}).", "MIT.", FILE), (f"2026-12-01(1.2) (본 곳: {HUB}), 2026-12-25에 봄", "2026-12-01(1.2), 2026-12-25에 봄", HUB),
    ("Go (본 곳: https://e.example/wiki/Go_(언어))", "Go", "https://e.example/wiki/Go_(언어)"), ("MIT (본 곳: README)", "MIT (본 곳: README)", None), ("MIT", "MIT", None),
    # 독립 검토가 적은 조금 다른 꼴(이슈 #544)
    (f"MIT (본 곳: {FILE} LICENSE 파일)", "MIT", FILE), (f"MIT (본 곳: <{FILE}>)", "MIT", FILE), (f"MIT (본 곳: [LICENSE]({FILE}))", "MIT", FILE),
    (f"MIT （본 곳： {FILE}）", "MIT", FILE), (f"MIT (본 곳: {FILE})에 적힘", "MIT에 적힘", FILE), (f"MIT (본 곳: {FILE})/Apache-2.0", "MIT/Apache-2.0", FILE),
    ("MIT (본 곳: <https://e.example/wiki/MIT_(라이선스)>)", "MIT", "https://e.example/wiki/MIT_(라이선스)"), ("MIT (본 곳: https://…)", "MIT", None), (f"MIT (본 곳: {FILE}", f"MIT (본 곳: {FILE}", None)])
def test_how_the_page_is_taken_out_of_the_note(text, value, page):
    assert alike.seen(f"라이선스: {text}; 다른 점: x")["라이선스"] == (value, (page,) if page else ())


A, B = "https://e.org/go.mod", "https://e.org/package.json"


@pytest.mark.parametrize("inside, pages", [
    *[(f"{A}{x}{B}", (A, B)) for x in (",", ";", "·", "|", "、", ", ", " · ")], (f"{A}{B}", (A, B)), (f"{A},{B},{HUB}", (A, B, HUB)), (f"<{A}>,<{B}>", (A, B)), (f"[a]({A}),[b]({B})", (A, B)), (f"{A})·({B}", (A, B)), (f"{HOME}/에서 확인", (f"{HOME}/",)),
    # 주소에 붙은 조사
    ("https://e.org/LICENSE에서 확인", ("https://e.org/LICENSE",)), ("https://e.org/LICENSE의 첫 줄", ("https://e.org/LICENSE",)), ("https://e.org/LICENSE에서", ("https://e.org/LICENSE",)),
    ("https://e.org/LICENSE에 적힘", ("https://e.org/LICENSE",)), (f"{A}와 {B}에서", (A, B)), (f"{A}와{B}", (A, B)), ("https://e.org/wiki/Go_(언어)에서 봄", ("https://e.org/wiki/Go_(언어)",)),
    ("https://e.org/LICENSE에서(첫 줄)", ("https://e.org/LICENSE",)),
    # 한 주소인 것
    *[(u, (u,)) for u in ("https://web.archive.org/web/2024/https://e.org/x", "https://e.org/go?url=https://e.org/x", "https://ko.wikipedia.org/wiki/C언어", "https://ko.wikipedia.org/wiki/전자_지도",
                          "https://ko.wikipedia.org/wiki/한국의_역사", "https://e.org/a,b;c", "https://e.org/O'Reilly",
                          "https://e.org/wiki/3도", "https://e.org/wiki/C의", "https://e.org/wiki/Go_(언어)", "https://e.org/wiki/Go(언어)")],      # 뒤에 글이 없으면 마지막 글자를 조사로 보지 않는다(독립 검토 2의 지적 3)
    ("https://e.org/wiki/3도 ", ("https://e.org/wiki/3도",)), ("<https://e.org/wiki/3도>", ("https://e.org/wiki/3도",)), (f"{A},https://e.org/wiki/3도", (A, "https://e.org/wiki/3도")),
    ("https://e.org/LICENSE의 첫 줄", ("https://e.org/LICENSE",)), (f"https://e.org/LICENSE와 {B}", ("https://e.org/LICENSE", B)), ("https://e.org/LICENSE에는", ("https://e.org/LICENSE",)),
    # 괄호로 끝나는 주소 뒤의 다른 주소나 글(독립 검토 2의 지적 1)
    *[(f"https://en.wikipedia.org/wiki/Go_(language){x}{A}", ("https://en.wikipedia.org/wiki/Go_(language)", A)) for x in (", ", "; ", " ", ",", " · ")],
    ("https://e.org/wiki/Go_(언어), 첫 문단", ("https://e.org/wiki/Go_(언어)",)), ("https://e.org/wiki/Go_(언어) 첫 문단", ("https://e.org/wiki/Go_(언어)",)), (f"{A}, https://e.org/wiki/Go_(언어)", (A, "https://e.org/wiki/Go_(언어)")),
    # 우리말로 끝나는 주소와 다음 주소
    *[(f"https://ko.wikipedia.org/wiki/C언어{x}{A}", ("https://ko.wikipedia.org/wiki/C언어", A)) for x in (", ", ",", " · ", "; ")]])
def test_joined_pages_are_parted_and_the_words_on_a_page_are_not_the_page(inside, pages):
    """독립 검토 1의 지적 2: 누르면 없는 쪽이 열리던 꼴."""
    assert alike.seen(f"라이선스: MIT (본 곳: {inside}); 다른 점: x")["라이선스"] == ("MIT", pages)


@pytest.mark.parametrize("inside", ["https://e.org/가이드에서 확인", "https://e.org/가이드에서", "https://e.org/가이드의 첫 줄", "https://e.org/의 첫 화면", "https://e.org/LICENSE에서확인", f"{FILE}, https://e.org/가이드에서",
                                    # 조사가 아닌 글이 붙은 것(독립 검토 2의 지적 2)
                                    "https://e.org/LICENSE(첫 줄)", "https://e.org/LICENSE,첫 줄", "https://e.org/LICENSE·첫 줄", "https://e.org/LICENSE이고 확인", "https://e.org/LICENSE이고, 확인", "https://e.org/LICENSE및 README",
                                    f"https://e.org/LICENSE및 {A}", f"https://e.org/LICENSE및{A}", "https://e.org/wiki/Go_(언어)및 README", f"{A}(3줄), {B}", f"{A}(3줄) 확인", f"{B}, https://e.org/LICENSE(첫 줄)"])
def test_a_page_whose_end_is_not_clear_is_said_not_to_be_read(inside):
    """주소의 우리말과 조사를 가를 수 없으면 지어내지 않고, 값에 그대로 두고 알린다."""
    note = f"라이선스: MIT (본 곳: {inside})"
    assert alike.seen(note)["라이선스"] == (f"MIT (본 곳: {inside})", ())
    made = reads((HOME, note))
    assert alike.unread_pages(made, made) == ["2번의 라이선스에 적은 본 곳에서 주소를 읽지 못함. (본 곳: https://…) 꼴로 다시 적기"]


def test_two_pages_of_one_value_are_both_taken_out_and_both_shown():
    """첫 주소만 떼면 둘째가 값에 남고, 둘째에서 본 것도 첫째에서 본 것처럼 보인다."""
    made = reads((HOME, f"쓴 것: Go, Vue (본 곳: {FILE}), Redis (본 곳: {HUB}); 라이선스: MIT (본 곳: {FILE}, {HUB})"))
    assert shown(made)[:2] == [f"쓴 것: Go, Vue, Redis <{FILE}> <{HUB}>", f"라이선스: MIT <{FILE}> <{HUB}>"]
    row = alike.fields(made)["similar"]["projects"][0]
    assert (row["used"], row["license"]) == ("Go, Vue, Redis", "MIT")


@pytest.mark.parametrize("again, license", [("MIT license", f"MIT <{FILE}>"), ("Apache-2.0", f"MIT <{FILE}>"), (f"Apache-2.0 (본 곳: {HOME})", f"Apache-2.0 <{HOME}>")])
def test_other_words_without_a_page_do_not_move_the_page(again, license):
    """주소를 적어 둔 값을 말만 바꿔 주소 없이 다시 적어도, 본 곳이 그때 읽은 쪽으로 바뀌지 않는다."""
    assert shown(reads((HOME, f"라이선스: MIT (본 곳: {FILE})"), (HUB, f"라이선스: {again}")))[1] == f"라이선스: {license}"


@pytest.mark.parametrize("unknown", ["확인 못 함", "확인 못 함(저장소에 없음)"])
def test_not_known_with_a_page_does_not_stop_a_value_found_later(unknown):
    """독립 검토 1의 낮음: 못 봤다는 말은 지킬 값이 아니다. 본 값은 주소 없이 다시 적은 '확인 못 함'이 지우지 못한다."""
    later = reads((HOME, f"라이선스: {unknown} (본 곳: {FILE})"), (HUB, "라이선스: MIT"))
    assert shown(later)[1] == "라이선스: MIT" and alike.fields(later)["similar"]["projects"][0]["license"] == "MIT" and alike.unread_pages(later, later) == []
    assert shown(reads((HOME, f"라이선스: MIT (본 곳: {FILE})"), (HUB, f"라이선스: {unknown}")))[1] == f"라이선스: MIT <{FILE}>"


def test_the_tool_says_what_it_could_not_read(tmp_path):
    b = box(tmp_path)
    b.start(PURPOSE, "r")
    before = [e for e in found(note=None) if e["step"] not in ("read", "skip", "judge", "pick", "stop")]
    b.add(before)

    def read(note, at=HOME):
        return b.add([{"step": "read", "result": "read", "item": 2, "source": at, "note": note}])
    assert "알림: 2번의 라이선스에 적은 본 곳에서 주소를 읽지 못함" in read("라이선스: MIT (본 곳: README)")
    assert "알림" not in read(f"라이선스: MIT (본 곳: {FILE}); 다른 점: 없음")
    assert "알림: 2번의 라이선스: 앞에 적은 값과 주소를 그대로 둠(MIT)" in read("라이선스: MIT license", HUB)
    assert "알림" not in read("라이선스: MIT", HUB) and "알림" not in read(f"라이선스: ISC (본 곳: {HOME})")


def test_a_page_beside_a_value_carries_no_key():
    said = "\n".join(alike.lines(reads((HOME, "라이선스: MIT (본 곳: https://u:pw9@h.example/L?v=1&token=t0k9)"))))
    assert "MIT <https://h.example/L?v=1>" in said and "pw9" not in said and "t0k9" not in said


def test_a_page_inside_the_difference_does_not_break_the_slides():
    from fogmap.slides import build
    made = reads((HOME, f"라이선스: MIT (본 곳: {FILE}); 다른 점: 그래프가 없음 (본 곳: {HOME}), 지도도 없음"))
    assert "지도도 없음" in build(made)


def test_a_rescued_one_is_shown_the_way_the_guide_says():
    """되살릴 때 자리를 적으라는 예 그대로 넣으면 맨 위 칸에 들어간다."""
    form = next(x for line in told_at("crosscheck").splitlines() if line.startswith("{") and (x := json.loads(line))["step"] == "rescue")
    assert form["slot"] == alike.SLOT and "slot 에 어느 자리" in told_at("crosscheck")
    assert alike.fields(events(rescue_slot=form["slot"]))["similar"]["unlabelled"] == []


def test_the_end_says_to_tell_these_first():
    done, _ = submit([], [e for _, batch in GOOD for e in batch], "r", "ai:시험")
    assert "비슷한 프로젝트와 무엇이 다른지부터" in steps.guide(done)
