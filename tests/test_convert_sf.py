"""공상과학 변환 계약.

작은 지어낸 원자료로 옮기는 규칙을 본다. 실제 원자료 숫자 대조는 FOGMAP_SF_DIR에 원자료 폴더를 주면 돈다
(원자료는 위키백과 글이라 저장소에 없음).
"""

import json
import os

import pytest

from fogmap.check import check_events
from fogmap.convert_sf import convert
from fogmap.count import count_events

AI = "Category:Films about artificial intelligence"


def write(d, name, data):
    with open(os.path.join(d, name), "w", encoding="utf-8") as f:
        if isinstance(data, str):
            f.write(data)
        else:
            json.dump(data, f, ensure_ascii=False)


@pytest.fixture
def sf(tmp_path):
    d = str(tmp_path)
    write(d, "enum2.json", [
        ["en", "Robo Film", [AI]],                                   # 통과
        ["ko", "로봇 영화", ["분류:인공지능을 소재로 한 영화"]],          # 같은 Q1 → 한영 겹침
        ["en", "Mind Film", ["Category:Fiction about mind control"]],  # 주제 밖 → 되살림
        ["en", "List of AI films", [AI]],                            # 목록(제목)
        ["en", "Hero", [AI]],                                        # 인물(설명)
        ["en", "Ann Lee", [AI]],                                     # 작품 아님
    ])
    write(d, "desc.json", {"en|Robo Film": ["2001 film", "Q1"], "ko|로봇 영화": ["영화", "Q1"],
                           "en|Mind Film": ["1999 film", "Q3"], "en|List of AI films": ["", ""],
                           "en|Hero": ["fictional character", "Q5"], "en|Ann Lee": ["American scientist", "Q6"]})
    write(d, "core.json", [["en", "Robo Film", "2001 film"]])
    write(d, "wikidata.json", {"Q3": {"t": "Mind Film", "c": "film", "a": "Mind Film", "s": []},
                               "Q9": {"t": "New Show", "c": "television series", "a": "New Show", "s": []}})
    write(d, "resc.json", [["en", "Mind Film", "1999 film"], ["en", "New Show", "위키데이터 television series"]])
    write(d, "plots3.json", {k: {"d": "", "i": "", "p": ""} for k in ["en|Robo Film", "en|Mind Film", "en|New Show"]})
    write(d, "skip.json", {"en|New Show": "글 없음"})
    write(d, "read_index.json", ["en|Robo Film", "en|Mind Film"])
    write(d, "tags_1.txt", "0 C\n1 0\n")
    write(d, "openlib.json", {"/works/OL1W": {"title": "Robo Film", "edition_count": 3},
                              "/works/OL2W": {"title": "Other Book", "edition_count": 1}})
    return d


def rows(events):
    return [(n, ev, None) for n, ev in enumerate(events, 1)]


def test_converted_record_passes_check(sf):
    assert check_events(rows(convert(sf))) == []


def test_converted_numbers(sf):
    c = count_events(rows(convert(sf)))
    f = c["flow"]
    assert f["candidates"] == 6
    assert f["stages"][1]["pass"] == 1
    assert f["stages"][1]["drop_reasons"] == {"한영 겹침": 1, "주제 밖 분류": 1, "목록·게임·인물(제목)": 1,
                                             "목록·게임·인물(설명)": 1, "작품 아님": 1}
    assert (f["rescued_from_drop"], f["rescued_new"]) == (1, 1)
    assert f["stages"][2] == {"reached": 3, "pass": 2, "drop": 1, "drop_reasons": {"글 없음": 1}}
    assert (f["read"], f["useful"]) == (2, 1)
    w = c["three"]["overlap"]["Wikidata"]
    assert (w["entries"], w["found"]) == (2, 1)                     # Mind Film만 첫 목록에
    assert w["subsets"]["영어 글 있는 영상"] == {"entries": 2, "found": 1, "rate": 0.5}
    assert c["three"]["overlap"]["Open Library"]["subsets"] == {"1판 이상": {"entries": 2, "found": 1, "rate": 0.5}}
    # New Show는 Wikidata에 없다고 나왔지만 되살려 번호를 받음 → 알지만 안 본 것 아님. Other Book은 알지만 안 본 것
    assert c["three"]["seen"]["known_unseen"] == {"Open Library": 1}
    assert c["three"]["unexplored"]["count"] == 3


def test_found_lines_name_the_candidate(sf):
    """겹쳤다고 적은 대조 줄(found)마다 어느 후보인지(item). 기대 번호를 줄마다 적어 봄(이슈 #19, 검토 1/2 지적 5).
    후보 번호: 1 Robo Film, 3 Mind Film, 5 Hero, 7 The Robo-Film(맞춘 제목이 1과 같음, 주제 밖으로 버림)"""
    enum2 = json.load(open(os.path.join(sf, "enum2.json"), encoding="utf-8"))
    write(sf, "enum2.json", enum2 + [["en", "The Robo-Film", ["Category:Fiction about mind control"]]])
    desc = json.load(open(os.path.join(sf, "desc.json"), encoding="utf-8"))
    write(sf, "desc.json", {**desc, "en|The Robo-Film": ["2003 film", "Q7"]})
    write(sf, "openlib.json", {
        "/works/OL1W": {"title": "Robo Film", "edition_count": 3},           # 그대로 → 1
        "/works/OL3W": {"title": "the robo  film", "edition_count": 1},      # 관사·공백·대소문자 → 1
        "/works/OL4W": {"title": "Robo Film (novel)", "edition_count": 1},   # 괄호 → 1
        "/works/OL5W": {"title": "Hero", "edition_count": 1},                # → 5
        "/works/OL6W": {"title": "Superhero", "edition_count": 1},           # 글자 일부만 같음 → 없음
        "/works/OL2W": {"title": "Other Book", "edition_count": 1},          # → 없음
    })
    events = convert(sf)
    assert check_events(rows(events)) == []
    names = {ev["item"]: ev["name"] for ev in events if ev["step"] == "collect"}
    assert (names[1], names[3], names[5], names[7]) == ("en|Robo Film", "en|Mind Film", "en|Hero", "en|The Robo-Film")
    got = {ev["entry_id"]: ev.get("item") for ev in events
           if ev["step"] == "crosscheck" and ev["list"] == "Open Library"}
    assert got == {"/works/OL1W": 1, "/works/OL3W": 1, "/works/OL4W": 1, "/works/OL5W": 5,
                   "/works/OL6W": None, "/works/OL2W": None}
    res = {ev["entry_id"]: ev["result"] for ev in events if ev["step"] == "crosscheck"}
    assert [res[k] for k in ("/works/OL1W", "/works/OL6W", "/works/OL2W")] == ["found", "missing", "missing"]
    wd = {ev["entry_id"]: ev.get("item") for ev in events if ev["step"] == "crosscheck" and ev["list"] == "Wikidata"}
    assert wd == {"Q3": 3, "Q9": None}                      # Mind Film만 첫 목록에. New Show는 없음


def test_new_item_gets_next_number(sf):
    ev = [e for e in convert(sf) if e["step"] == "rescue" and "name" in e]
    assert [(e["item"], e["name"]) for e in ev] == [(7, "en|New Show")]


def test_missing_tag_line_is_caught(sf):
    write(sf, "tags_1.txt", "0 C\n")                  # 번호 1의 표시가 빠짐
    problems = check_events(rows(convert(sf)))
    assert [p.code for p in problems] == ["E_UNREAD"]


def test_rule_mismatch_stops(sf):
    write(sf, "core.json", [["en", "Robo Film", "2001 film"], ["en", "Hero", "fictional character"]])
    with pytest.raises(ValueError):
        convert(sf)


SF_DIR = os.environ.get("FOGMAP_SF_DIR")


@pytest.mark.skipif(not SF_DIR, reason="FOGMAP_SF_DIR(공상과학 원자료 폴더)가 없음")
def test_real_sf_numbers_match_research_doc():
    # 기대값: docs/research/범위설정방법_2차_2026-12-15.md 3-1절
    c = count_events(rows(convert(SF_DIR)))
    f = c["flow"]
    assert f["candidates"] == 5423
    assert f["stages"][1]["pass"] == 2376
    assert f["stages"][1]["drop_reasons"] == {"주제 밖 분류": 2608, "한영 겹침": 251, "목록·게임·인물(설명)": 78,
                                             "작품 아님": 60, "목록·게임·인물(제목)": 50}
    assert (f["rescued_from_drop"], f["rescued_new"]) == (1868, 27)
    assert f["stages"][2]["reached"] == 4271
    assert f["stages"][2]["drop_reasons"] == {"주제 낱말 없음": 1363, "글 없음": 101}
    assert f["read"] == 2807
    assert f["useful"] == 456
    assert f["judge_values"] == {"0": 2351, "E": 163, "D": 140, "B": 49, "C": 45, "A": 37, "F": 22}
    t = c["three"]
    # ① 분모는 거르기 1단계 통과 + 되살림. 최종 지도 2,844 / 4,884는 재현 못 한 숫자로 남김
    assert (t["seen"]["read"], t["seen"]["in_scope"]) == (2807, 4271)
    assert "2,844" in c["not_reproduced"] and "4,884" in c["not_reproduced"]
    assert t["seen"]["known_unseen"] == {"Open Library": 617, "Wikidata": 248}
    # ② 원래 조사의 조건별 겹침(범위 설정 방법 2차 3-3, 공상과학_아이디어 '얼마나 놓쳤나')
    w = t["overlap"]["Wikidata"]["subsets"]
    assert (w["영어 글 있는 영상"]["found"], w["영어 글 있는 영상"]["entries"]) == (92, 97)
    assert (w["영상"]["found"], w["영상"]["entries"]) == (92, 113)
    ol = t["overlap"]["Open Library"]["subsets"]
    assert {k: (v["found"], v["entries"]) for k, v in ol.items()} == {
        "50판 이상": (7, 15), "20판 이상": (14, 33), "10판 이상": (34, 97), "5판 이상": (50, 222), "1판 이상": (100, 716)}
    # ③ 조사 문서의 "몇 개인지도 모르는 곳" 그대로
    assert t["unexplored"]["names"] == ["웹소설·웹툰 전용 작품", "영어·한국어 위키백과에 없는 작품", "다른 언어로만 알려진 작품"]
    # 지적 10: 통과율 50% 미만은 모든 출처 13개, 그중 씨앗 분류 7개(범위 설정 방법 2차 3-2 나)
    lows = [k for k, v in c["pass_rate_by_source"].items() if v["rate"] < 0.5]
    assert (len(lows), sum(c["pass_rate_by_source"][k]["seed"] for k in lows)) == (13, 7)


# --- 검토 1/2 지적 6: 잘못된 판정 줄은 조용히 넘기지 않고 멈춤

@pytest.mark.parametrize("tags, words", [
    ("0 X\n1 0\n", ["tags_1.txt 1줄", "판정 글자"]),
    ("0 A\n0 0\n1 0\n", ["tags_1.txt 2줄", "겹침"]),
    ("0 C\n9 0\n", ["tags_1.txt 2줄", "밖"]),
    ("0 C\nfoo\n", ["tags_1.txt 2줄", "모양"]),
])
def test_bad_tag_lines_stop(sf, tags, words):
    write(sf, "tags_1.txt", tags)
    with pytest.raises(ValueError) as e:
        convert(sf)
    assert all(w in str(e.value) for w in words)
