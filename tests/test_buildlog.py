"""셋업 구성 과정 기록과 기술부채 지표 계약(이슈 #117 할 일 2·4).

예시(모두 지어낸 것): 조사 기록 examples/bundle/record.jsonl, 묶음 정의 examples/bundle/definition.json,
구성 과정 기록 examples/buildlog/build.jsonl. 아래 값은 규칙에서 손으로 계산했다.
- 고른 구성 둘: A 관측 자료 받는 스크립트(고름 seq 18, 항목 1), B 자료 검색 MCP 서버(seq 19, 항목 2).
  고름 면제 둘(출처 기록 스킬, 예시 분야 부품)은 분모에 넣지 않음 → 분모 2
- A: 고른 이유(seq 18 reason) 있음, 대안 항목 4(조사 기록 seq 9 거르기 drop, '2019년 뒤로 판 없음'),
  판 고정 1.4.2(사건 2 pinned, 정의의 이미지 태그와 같음), 검사 통과(사건 7 passed, A의 마지막 바꿈 사건 4보다 뒤) → 넷 다
- B: 고른 이유(seq 19) 있음, 대안 없음, 판 고정 0.9.0(사건 3), 마지막 검사 사건 8 failed → 대안·검사 통과 빠짐
- 지표 1 / 2 = 50.0%(고른 구성 기준). 전체 구성 기준은 고름 면제 둘을 넣어 1 / 4 = 25.0%. 실패 사건 5는 사건 6이 고침 → 고치지 않은 실패 없음
- 항목 3(그림 그리는 앱)은 쓸모없음 판정(seq 17)이지만 reason이 없어 대안이 될 수 없음
"""

import copy
import json
from pathlib import Path

import pytest

from fogmap.buildlog import check_log, debt, debt_text, main, smoke_from_up
from fogmap.record import load

ROOT = Path(__file__).resolve().parent.parent / "examples"
LOG, DEFN = ROOT / "buildlog" / "build.jsonl", ROOT / "bundle" / "definition.json"
RECORD, FAKE = ROOT / "bundle" / "record.jsonl", ROOT / "bundle" / "repo"
A, B = "관측 자료 받는 스크립트", "자료 검색 MCP 서버"
SKILL = "출처 기록 스킬"


@pytest.fixture
def events():
    return [ev for _, ev, _ in load(str(LOG))]


@pytest.fixture
def defn():
    return json.loads(DEFN.read_text(encoding="utf-8"))


def rows_of(events):
    return [(n, ev, None) for n, ev in enumerate(events, 1)]


def renumber(events):
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    return events


def check(events, defn=None):
    d = defn if defn is not None else json.loads(DEFN.read_text(encoding="utf-8"))
    return check_log(rows_of(events), d, [load(str(RECORD))], repo=FAKE)[0]


def one(problems, why):
    assert len(problems) == 1 and why in problems[0], problems


def ev(step, result, **kw):
    return {"seq": 0, "setup": "예시 관측 자료 묶음", "setup_version": 1, "step": step, "result": result,
            "by": "human:tester", "at": "2026-12-16", **kw}


def frm(seq=18, item=1, run="example-bundle"):
    return {"run": run, "seq": seq, "item": item}


def args(*extra):
    return [str(LOG), str(DEFN), str(RECORD), "--repo", str(FAKE), *extra]


# ---------------------------------------------------------------- 예시

def test_example_passes(events):
    assert check(events) == []
    assert main(["check", *args()]) == 0


def test_example_debt(events, defn, capsys):
    d = debt(events, defn, [load(str(RECORD))])
    assert (d["full"], d["total"], d["ratio"]) == (1, 2, 0.5)
    assert (d["all_total"], d["all_ratio"]) == (4, 0.25)
    by = {r["component"]: r for r in d["components"]}
    assert by[A]["missing"] == [] and by[A]["version"] == "1.4.2"
    assert by[A]["alternatives"] == [{"item": 4, "why_not": "2019년 뒤로 판 없음"}]
    assert by[A]["reason"] == "공식 기관 자료를 바로 받음"
    assert by[B]["missing"] == ["alternatives", "smoke"] and by[B]["smoke"] == "failed"
    assert d["exempt"] == [SKILL, "예시 분야 부품"] and d["unfixed"] == []
    assert main(["debt", *args()]) == 0
    out = capsys.readouterr().out
    assert "1 / 2 (50.0%)" in out and "빠진 것 대안, 검사 통과" in out
    assert "고른 구성 기준(고름 면제 빼고) 1 / 2 (50.0%)" in out
    assert "전체 구성 기준(고름 면제 포함) 1 / 4 (25.0%)" in out


def test_debt_json(capsys):
    assert main(["debt", *args("--json")]) == 0
    d = json.loads(capsys.readouterr().out)
    assert (d["full"], d["total"], d["all_total"], d["all_ratio"]) == (1, 2, 4, 0.25)
    assert set(d["basis"]) == {"ratio", "all_ratio"}


# ---------------------------------------------------------------- 공통 칸

def test_empty_log_is_rejected():
    one(check([]), "사건이 없음")


def test_seq_gap_is_rejected(events):
    events[3]["seq"] = 9
    one(check(events), "seq가 4이어야 함")


def test_setup_version_must_match_definition(events, defn):
    events[0]["setup_version"] = 2
    one(check(events), "셋업 판 고정")
    defn["version"] = 2                     # 정의가 새 판이 되면 옛 판 기록은 모두 안 맞음
    assert len(check(renumber(events), defn)) == len(events) - 1


@pytest.mark.parametrize("step,field", [("choose", "alternatives"), ("version", "origin"), ("version", "reason"),
                                        ("fit", "with"), ("fail", "problem"), ("fix", "fixes"),
                                        ("smoke", "where"), ("smoke", "line")])
def test_required_field(events, step, field):
    e = next(x for x in events if x["step"] == step)
    del e[field]
    one(check(events), f"{field} 칸이 없음")


def test_unknown_step_and_field(events):
    events[0]["step"] = "deploy"
    one(check(events), "모르는 단계 deploy")
    events[0]["step"] = "choose"
    events[0]["extra"] = 1
    one(check(events), "모르는 칸 extra")


def test_bad_result_by_at(events):
    events[0]["result"] = "picked"
    one(check(events), "choose의 결과는 compared")
    events[0]["result"] = "compared"
    events[0]["by"] = "tester"
    one(check(events), "by가")
    events[0]["by"] = "human:tester"
    events[0]["at"] = "2026-02-30"
    one(check(events), "at이 날짜")


def test_secret_and_control_chars(events):
    events[3]["change"] = "토큰 넣음 ghp_" + "a" * 30
    one(check(events), "비밀값 모양")
    events[3]["change"] = "두 줄\n글"
    one(check(events), "제어 글자")


def test_unknown_component(events):
    events[0]["component"] = "없는 구성"
    one(check(events), "묶음 정의에 없음")


def test_bundle_definition_problem_is_rejected(events, defn):
    defn["components"][0]["pick"]["seq"] = 15        # 판정 사건: 고름이 아님(묶음 검사 G7)
    problems = check(events, defn)
    assert problems and all(p.startswith("묶음 정의:") for p in problems), problems


# ---------------------------------------------------------------- 조사 기록과 잇기(from)

def test_from_required_for_picked_component(events):
    del events[1]["from"]
    one(check(events), "from이 없음")


@pytest.mark.parametrize("f,why", [
    (frm(seq=99), "seq 99 사건이 없음"),
    (frm(seq=19, item=1), "고른 항목 1이 아님"),          # 사건 19는 항목 2의 고름
    (frm(item=2), "고른 항목 1이 아님"),
    (frm(run="other"), "고름 조사"),
    ({"run": "example-bundle", "seq": 18}, "꼴이어야 함"),
])
def test_from_must_point_to_component_item(events, f, why):
    events[0]["from"] = f
    one(check(events), why)


BAD_REFS = [[18], {"seq": 18}, "18", 0, -1, True, 1.5, None]


@pytest.mark.parametrize("bad", BAD_REFS)
def test_from_seq_must_be_positive_int(events, bad):
    events[0]["from"] = frm(seq=bad)
    one(check(events), "from.seq는 조사 기록 사건 번호(양의 정수)")


@pytest.mark.parametrize("bad", BAD_REFS)
def test_fixes_must_be_positive_int(events, bad):
    events[5]["fixes"] = bad
    one(check(events), "fixes는 앞선 실패 사건 번호(양의 정수)")


def test_bad_fail_seq_is_rejected_not_crash(events):
    events[4]["seq"] = [5]
    problems = check(events)
    assert any("seq가 5이어야 함" in p for p in problems), problems


@pytest.mark.parametrize("field,i", [("from", 0), ("fixes", 5)])
def test_bad_ref_exit_code(tmp_path, events, capsys, field, i):
    if field == "from":
        events[i]["from"] = frm(seq=[18])
    else:
        events[i]["fixes"] = [5]
    p = tmp_path / "log.jsonl"
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
    assert main(["check", str(p), str(DEFN), str(RECORD), "--repo", str(FAKE)]) == 1
    assert "양의 정수" in capsys.readouterr().out


@pytest.mark.parametrize("bad", [["choose"], {"step": "choose"}, 1, None])
def test_bad_step_type_exit_code(tmp_path, events, capsys, bad):
    events[0]["step"] = bad
    p = tmp_path / "log.jsonl"
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
    assert main(["check", str(p), str(DEFN), str(RECORD), "--repo", str(FAKE)]) == 1
    assert "거부: 사건 1: 모르는 단계" in capsys.readouterr().out


def test_exempt_component_has_no_from(events):
    events.append(ev("fit", "changed", component=SKILL, **{"with": [A]}, change="파일 위치 맞춤", reason="같은 폴더",
                     **{"from": frm()}))
    one(check(renumber(events)), "고름 면제 구성은 조사 기록 항목이 없어")
    del events[-1]["from"]
    assert check(events) == []


# ---------------------------------------------------------------- 대안(choose)

@pytest.mark.parametrize("alts,why", [
    ([2], "지금 고른 항목"),
    ([1], "이 구성의 고른 항목"),
    ([3], "고르지 않은 까닭"),            # 쓸모없음 판정이지만 reason 없음
    ([9], "조사 기록에 없는 항목"),
    ([4, 4], "두 번"),
    ([], "목록(하나 이상)"),
    (["4"], "목록(하나 이상)"),
])
def test_alternatives(events, alts, why):
    events[0]["alternatives"] = alts
    one(check(events), why)


def test_alternative_reason_comes_from_record(events, defn):
    rows = load(str(RECORD))
    rows = copy.deepcopy(rows)
    for _, e, _ in rows:
        if e.get("seq") == 17:
            e["reason"] = "그림만 그리고 자료를 못 받음"      # 쓸모없음 판정에 까닭을 더하면 대안이 됨
    events[0]["alternatives"] = [3, 4]
    assert check_log(rows_of(events), defn, [rows], repo=FAKE)[0] == []
    d = debt(events, defn, [rows])
    assert [a["why_not"] for a in d["components"][0]["alternatives"]] == ["그림만 그리고 자료를 못 받음",
                                                                          "2019년 뒤로 판 없음"]


# ---------------------------------------------------------------- 판(version)

@pytest.mark.parametrize("v", ["latest", "^1.4.2", "~1.4", "1.x", ">=1.4", "1.4.*", ""])
def test_pinned_needs_exact_version(events, defn, v):
    defn["components"][0]["run"]["image"] = "ghcr.io/example/obs-fetch:1.4.2"
    events[1]["version"] = v
    problems = check(events, defn)
    assert any("정확한 판이 아님" in p or "비어 있지 않은 글" in p for p in problems), problems


MOVING = ["stable", "main", "rolling", "latest", "master", "edge", "nightly", "lts", "1", "1.4", "3-alpine"]
DIGEST = "sha256:" + "ab" * 32


def with_image(defn, events, tag):
    sep = "@" if tag.startswith("sha256:") else ":"
    defn["components"][0]["run"]["image"] = f"ghcr.io/example/obs-fetch{sep}{tag}"
    events[1]["version"] = tag


@pytest.mark.parametrize("tag", MOVING)
def test_moving_tag_is_not_pinned(events, defn, tag):
    """정의와 기록이 같은 태그여도 움직이는 태그는 판 고정(pinned)으로 받지 않음."""
    with_image(defn, events, tag)
    one(check(events, defn), "움직이는 태그는 unpinned")


@pytest.mark.parametrize("tag", MOVING)
def test_moving_tag_unpinned_is_debt(events, defn, tag):
    with_image(defn, events, tag)
    events[1].update(result="unpinned", reason="판 태그 없이 움직이는 태그만 있음")
    assert check(events, defn) == []
    a = debt(events, defn, [load(str(RECORD))])["components"][0]
    assert a["missing"] == ["pinned"] and not a["has"]["pinned"]


@pytest.mark.parametrize("tag", [DIGEST, "1.4.2", "v1.4.2", "1.4.2-alpine", "2024.12.16"])
def test_exact_tag_or_digest_is_pinned(events, defn, tag):
    with_image(defn, events, tag)
    assert check(events, defn) == []
    a = debt(events, defn, [load(str(RECORD))])["components"][0]
    assert a["has"]["pinned"] and a["version"] == tag


def test_version_must_match_definition(events):
    events[1]["version"] = "1.4.3"
    one(check(events), "묶음 정의(ghcr.io/example/obs-fetch 1.4.2)와 다름")
    events[1]["version"] = "1.4.2"
    events[1]["target"] = "ghcr.io/evil/obs-fetch"
    one(check(events), "와 다름")


def a_version(v, **kw):
    return ev("version", "pinned", component=A, target="ghcr.io/example/obs-fetch", version=v,
              origin={"url": "https://ghcr.io/v2/example/obs-fetch/tags/list", "seen": "2026-12-16"},
              reason="그때 가장 최근 판", **{"from": frm(20, 1)}, **kw)


def test_failed_version_history_is_kept(events, defn):
    """1.4.1로 해 보고 실패 → 고침 → 1.4.2. 앞선 판은 이력이라 정의와 견주지 않고, 마지막 판만 견줌."""
    events[1:1] = [a_version("1.4.1"),
                   ev("fail", "failed", component=A, problem="1.4.1은 자료 형식이 바뀌어 읽지 못함", **{"from": frm()}),
                   ev("fix", "fixed", component=A, fixes=3, change="판을 1.4.2로 올림", reason="형식을 고친 판",
                      **{"from": frm()})]
    renumber(events)
    events[8]["fixes"] = 8                  # 원래 실패 사건 5가 세 칸 밀림
    assert check(events) == []
    d = debt(events, defn, [load(str(RECORD))])
    assert d["components"][0]["version"] == "1.4.2" and d["components"][0]["missing"] == []
    assert d["unfixed"] == []


def test_last_version_must_match_definition(events):
    """마지막 판이 정의와 다르면 거부(앞선 판이 정의와 같아도)."""
    events.insert(2, a_version("1.4.1"))
    events[6]["fixes"] = 6                  # 원래 실패 사건 5가 한 칸 밀림
    one(check(renumber(events)), "마지막 판 target·version(ghcr.io/example/obs-fetch 1.4.1)")


def test_version_origin_shape(events):
    events[1]["origin"] = {"url": "ftp://x", "seen": "2026-12-16"}
    one(check(events), "origin.url")


def test_unpinned_counts_as_debt(events, defn):
    defn["components"][0]["run"]["image"] = "ghcr.io/example/obs-fetch:latest"
    events[1].update(result="unpinned", version="latest", reason="판 태그가 없어 latest만 있음")
    assert check(events, defn) == []
    d = debt(events, defn, [load(str(RECORD))])
    assert d["components"][0]["missing"] == ["pinned"] and d["full"] == 0


# ---------------------------------------------------------------- 맞춤·실패·고침

def test_fit_with(events):
    events[3]["with"] = [A]
    one(check(events), "with는")
    events[3]["with"] = ["없는 구성"]
    one(check(events), "with는")


@pytest.mark.parametrize("fixes,why", [(4, "앞선 실패"), (99, "앞선 실패")])
def test_fix_must_point_to_earlier_fail(events, fixes, why):
    events[5]["fixes"] = fixes
    one(check(events), why)


def test_fix_other_component_fail(events):
    events[5]["component"] = A
    events[5]["from"] = frm()
    one(check(events), "같은 구성(관측 자료 받는 스크립트)의 앞선 실패")


def test_fail_fixed_once(events):
    events.insert(6, copy.deepcopy(events[5]))
    one(check(renumber(events)), "이미 고침")


def test_unfixed_fail_is_listed(events, defn):
    del events[5]
    renumber(events)
    assert check(events) == []
    d = debt(events, defn, [load(str(RECORD))])
    assert d["unfixed"] == [{"seq": 5, "component": B, "problem": "기본 포트 8080이 다른 서비스와 겹쳐 뜨지 않음"}]
    assert "고치지 않은 실패: 사건 5" in debt_text(d)


# ---------------------------------------------------------------- 띄워 보기 검사(smoke)

def test_smoke_shape(events):
    events[6]["components"] = ["없는 구성"]
    one(check(events), "묶음 정의에 없음")
    events[6]["components"] = []
    one(check(events), "components는")
    events[6]["components"] = [A]
    events[6]["from"] = frm()
    one(check(events), "smoke는 from을 쓰지 않음")


def test_smoke_before_change_is_stale(events, defn):
    events.append(ev("fit", "changed", component=A, **{"with": [B]}, change="폴더를 /data/obs로", reason="정리",
                     **{"from": frm()}))
    renumber(events)
    assert check(events) == []
    d = debt(events, defn, [load(str(RECORD))])
    a = d["components"][0]
    assert a["missing"] == ["smoke"] and a["smoke_stale"] and d["full"] == 0
    assert "다시 검사 필요" in debt_text(d)


def test_fit_partner_change_makes_smoke_stale(events, defn):
    # B를 A에 맞춰 바꾸면(with에 A) A의 앞선 검사 통과(사건 7)는 다시 검사하기 전까지 인정하지 않음
    events.append(ev("fit", "changed", component=B, **{"with": [A]}, change="A가 넣는 폴더를 읽게 함", reason="맞춤",
                     **{"from": frm(19, 2)}))
    renumber(events)
    assert check(events) == []
    d = debt(events, defn, [load(str(RECORD))])
    a = d["components"][0]
    assert a["missing"] == ["smoke"] and a["smoke_stale"] and d["full"] == 0


def test_fail_after_passed_smoke_is_not_passed(events, defn):
    # A의 검사 통과(사건 7) 뒤에 A가 실패하면 검사 통과로 세지 않음. 실패 뒤 다시 통과해야 인정
    events.append(ev("fail", "failed", component=A, problem="자료 받기가 시간 초과", **{"from": frm()}))
    renumber(events)
    assert check(events) == []
    d = debt(events, defn, [load(str(RECORD))])
    a = d["components"][0]
    assert a["missing"] == ["smoke"] and a["smoke_stale"] and (d["full"], d["ratio"]) == (0, 0.0)
    events.append(ev("smoke", "passed", components=[A], where="gitlab-runner", line="묶음 띄우기 통과"))
    renumber(events)
    assert check(events) == []
    d = debt(events, defn, [load(str(RECORD))])
    assert d["components"][0]["missing"] == [] and d["full"] == 1


def test_smoke_from_up_result(events, defn):
    up = {"status": "passed", "line": "묶음 띄우기 통과 (12초)", "steps": []}
    events.append(smoke_from_up(up, [B], "gitlab-runner", "rule:fogmap.up", "2026-12-17", "예시 관측 자료 묶음", 1,
                                len(events) + 1))
    events[0]["component"] = B
    events[0]["from"] = frm(19, 2)
    events[0]["alternatives"] = [4]
    assert check(events) == []
    d = debt(events, defn, [load(str(RECORD))])
    assert d["components"][1]["missing"] == [] and d["components"][0]["missing"] == ["alternatives"]


# ---------------------------------------------------------------- 명령

def test_problems_give_no_metric(tmp_path, events, capsys):
    events[0]["alternatives"] = [2]
    p = tmp_path / "log.jsonl"
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
    assert main(["debt", str(p), str(DEFN), str(RECORD), "--repo", str(FAKE)]) == 1
    out = capsys.readouterr().out
    assert "지표를 내지 않음" in out and "%" not in out


def test_missing_file(tmp_path):
    assert main(["check", str(tmp_path / "none.jsonl"), str(DEFN), str(RECORD)]) == 2


def test_broken_line(tmp_path):
    p = tmp_path / "log.jsonl"
    p.write_text(LOG.read_text(encoding="utf-8") + "{깨짐\n", encoding="utf-8")
    assert main(["check", str(p), str(DEFN), str(RECORD), "--repo", str(FAKE)]) == 1
