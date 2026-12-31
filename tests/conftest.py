"""테스트용 작은 지어낸 기록. 숫자는 아래 규칙에서 손으로 계산해 각 테스트에 적었다.

항목 1 a: 분류 A에서 모음 → 1단계 통과 → 2단계 통과 → 읽음 → 판정 A(쓸모)
항목 2 b: 분류 A → 1단계 통과 → 2단계 버림(글 없음)
항목 3 c: 분류 B → 1단계 버림(주제 밖) → 되살림 → 2단계 통과 → 읽음 → 판정 0
항목 4 d: 분류 B → 1단계 버림(주제 밖) → 버린 쪽 표본에서 맞게 버림
항목 5 e: 검증 목록 W에만 있어 새로 되살림 → 2단계 통과 → 읽음 → 판정 0 뒤 B(마지막이 B, 쓸모)
검증 목록 W: e 없음(영상), a 있음(영상), x 없음(책). e는 되살려 번호 5를 받음, x는 알지만 안 본 것.
일부러 고른 씨앗 출처는 A. 이름만 아는 곳: 웹툰, 팟캐스트. 사람 개입 1번.
"""

import copy
import os

import pytest

AT = "2026-12-15"
SECOND = 10**9      # ns


def saved_by_second(path):
    """파일을 저장한 때를 초로 올림하고 그 길을 돌려준다. 방금 적은 기록을 check_file 로 볼 때 쓴다.
    파일의 저장 시각은 시계보다 몇 ms 늦게 갈 수 있어, 초가 바뀐 바로 뒤에 적으면 기록의 시각(초까지)이 저장한 때보다 앞선 것처럼 보인다(이슈 #598).
    올림은 1초보다 작아서, 저장한 때보다 1초 넘게 앞선 시각은 그대로 걸린다."""
    ns = -(-os.stat(path).st_mtime_ns // SECOND) * SECOND
    os.utime(path, ns=(ns, ns))
    return path


def _events():
    rows = []

    def add(step, result, by="rule:test", source="https://example.org/list", **kw):
        rows.append({"seq": len(rows) + 1, "run": "t", "step": step, "result": result,
                     "by": by, "source": source, "at": AT, **kw})

    add("scope", "written", by="human:tester", plan={
        "purpose": "시험 목적", "sources": ["분류 A", "분류 B"], "verify_lists": ["W"],
        "stop_rule": "새 것이 안 나오면", "unexplored": ["웹툰", "팟캐스트"], "scope_stage": 1,
        "seed_sources": ["A"]})
    for i, (name, cat) in enumerate([("a", "A"), ("b", "A"), ("c", "B"), ("d", "B")], 1):
        add("collect", "candidate", item=i, name=name, **{"from": [cat]})
    add("filter", "pass", item=1, stage=1)
    add("filter", "pass", item=2, stage=1)
    add("filter", "drop", item=3, stage=1, reason="주제 밖")
    add("filter", "drop", item=4, stage=1, reason="주제 밖")
    add("sample", "right-drop", by="human:tester", item=4)
    add("crosscheck", "missing", list="W", entry="e", entry_id="W1", subsets=["영상"])
    add("crosscheck", "found", list="W", entry="a", entry_id="W2", item=1, subsets=["영상"])
    add("crosscheck", "missing", list="W", entry="x", entry_id="W3", subsets=["책"])
    add("rescue", "rescued", item=3, reason="W와 대조해 잘못 버린 것")
    add("rescue", "rescued", item=5, name="e", list="W", entry_id="W1", reason="W에만 있음")
    add("filter", "pass", item=1, stage=2)
    add("filter", "drop", item=2, stage=2, reason="글 없음")
    add("filter", "pass", item=3, stage=2)
    add("filter", "pass", item=5, stage=2)
    for i in (1, 3, 5):
        add("assign", "assigned", item=i, worker="r1")
    for i in (1, 3, 5):
        add("read", "read", by="ai:model-x(1)", item=i)
    add("judge", "A", by="ai:model-x(1)", item=1, useful=True)
    add("judge", "0", by="ai:model-x(1)", item=3, useful=False)
    add("judge", "0", by="ai:model-x(1)", item=5, useful=False)
    add("judge", "B", by="human:tester", item=5, useful=True)
    add("human", "also-this", by="human:tester", quote="이것도 있잖아")
    add("stop", "stopped", by="rule:test", reason="새 것이 안 나옴")
    return rows


@pytest.fixture
def events():
    return copy.deepcopy(_events())


def rows_of(events):
    """check_events가 받는 (줄 번호, 사건, 오류) 모양으로."""
    return [(n, ev, None) for n, ev in enumerate(events, 1)]


def renumber(events):
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    return events


# 공개본에 없는 평가 자료(eval/)나 조사 문서(docs/research/)를 읽는 시험. 기대값은 고치지 않고 건너뛴다
NEEDS_PRIVATE = {
    "test_autonomy.py::test_kept_runs_asked_once_without_confirmation",
    "test_compare.py::test_answer_candidates_are_apart_from_dropped",
    "test_compare.py::test_citation_chase_is_not_a_query",
    "test_compare.py::test_command_writes_page_json_and_records",
    "test_compare.py::test_committed_specs",
    "test_compare.py::test_convert_does_not_write_into_input_folder",
    "test_compare.py::test_kept_table",
    "test_compare.py::test_outputs_never_overwrite_inputs_or_each_other",
    "test_compare.py::test_page_holds_flow_and_tree_of_every_tool",
    "test_compare.py::test_page_numbers_come_from_json",
    "test_compare.py::test_same_record_file_name_is_refused",
    "test_convert.py::test_real_catalog_is_attached_to_pages_opened_first",
    "test_convert.py::test_real_galaxy_answer_split",
    "test_convert.py::test_real_recursive_runs",
    "test_convert.py::test_real_runs_keep_counts",
    "test_convert.py::test_real_skill_runs",
    "test_convert.py::test_real_unopened_sources_without_log",
    "test_convert.py::test_unknown_open_is_refused_by_db",
    "test_convert.py::test_written_file_passes_check",
    "test_field_types.py::test_every_field_in_examples_is_in_the_table",
    "test_graded.py::test_criteria_doc_and_cell_help_same_words",
    "test_graded.py::test_prompts_show_where_to_look_for_alive_and_fits",
    "test_history.py::test_skill_tells_the_same_commands_and_codes",
    "test_labels.py::test_real_runs_keep_split",
    "test_measures_licenses.py::test_rules_copied_from_a_secondary_source_are_not_shown_as_confirmed",
    "test_measures_licenses.py::test_the_documents_say_the_same_counts",
    "test_missed.py::test_real_runs",
    "test_not_picked.py::test_kept_third_version_runs_follow_rule",
    "test_one_way_in.py::test_only_one_text_tells_an_ai_how_to_research",
    "test_places_trade.py::test_the_list_follows_the_document",
    "test_relations.py::test_skill_examples_follow_found_rule",
    "test_relations.py::test_skill_has_no_word_of_evaluation_tasks[eval/old_skill/SKILL.md]",
    "test_scoreboard.py::test_asks_come_from_record_of_run",
    "test_scoreboard.py::test_command",
    "test_scoreboard.py::test_gate_028_on_kept_scores",
    "test_scoreboard.py::test_kept_document_is_current",
    "test_scoreboard.py::test_kept_scores_equal_document",
    "test_scoreboard.py::test_process_is_what_compare_and_kept_say",
    "test_scoreboard.py::test_tokens_of_kept_runs",
    "test_scoreboard.py::test_totals_equal_document",
    "test_style_guide.py::test_counts_match_record",
    "test_style_guide.py::test_data_and_borrow_table_are_current",
}


def pytest_collection_modifyitems(items):
    skip = pytest.mark.skip(reason="공개본에 없는 평가 자료나 조사 문서를 읽는 시험")
    for item in items:
        name = f"{item.path.name}::{item.name}"
        if name in NEEDS_PRIVATE or name.split("[")[0] in NEEDS_PRIVATE:
            item.add_marker(skip)
