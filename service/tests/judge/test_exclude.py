"""학습 전 자료 판 검사(R-20, FR-099·110): 끝 코드 0 통과 · 1 겹침 · 2 준비 안 됨·불일치"""
import json

import judgekit as kit
import prepare_exclude as pe
import pytest


def run(tmp_path, **kw):
    folder, dev_sha = kit.write_pack(tmp_path, **kw)
    return pe.check(folder, dev_sha)


def rows_with(**change):
    rows = kit.train_rows()
    rows[7] = {**rows[7], **change}
    return rows


def test_clean_pack_passes(tmp_path):
    r = run(tmp_path)
    assert (r.code, r.leak_overlap, r.reasons) == (0, 0, [])


@pytest.mark.parametrize("name", ["final_test", "hand_labels", "eval_repos", "human_eval"])
def test_any_missing_source_holds(tmp_path, name):
    r = run(tmp_path, src=kit.sources(**{name: kit.source()}))
    assert (r.code, r.leak_overlap) == (2, None) and name in r.reasons[0]


@pytest.mark.parametrize("entry", [
    {"eval_repos": kit.source(status="confirmed_empty", confirmed_by="시험")},   # 빈 목록일 수 없는 출처
    {"human_eval": kit.source(status="confirmed_empty")},                       # 확인한 사람이 없음
    {"final_test": kit.source(status="ready")},                                 # 있다면서 비었음
    {"hand_labels": kit.source(["fake-hand/a"], unresolved=1)},                 # 주소를 못 찾은 줄이 남음
])
def test_not_really_ready_holds(tmp_path, entry):
    assert run(tmp_path, src=kit.sources(**entry)).code == 2


@pytest.mark.parametrize("change", [
    {"repo": "Fake-Final/A"},                                        # 저장소끼리(대소문자 무시)
    {"candidate": "도구 https://github.com/fake-eval/a.git"},         # 후보 주소 속 저장소
    {"candidate": "도구 github.com/fake-eval/a"},                     # 스킴 없는 주소
    {"candidate": "자료 (http://www.site.example/eval/page)."},       # 저장소가 아닌 주소와 그 아래
    {"repo": "fake-dev/r3"},                                         # 비교 묶음 저장소
    {"candidate": "https://github.com/fake-dev/r3"},
    {"candidate": "도구(github.com/fake-eval/a)입니다"},              # 괄호와 한글이 바로 붙은 주소
    {"candidate": "자료 site.example/eval/page를 씀"},                # 스킴 없는 저장소 아닌 주소
    {"candidate": "https://site.example/eval?x=1"},                   # 물음표·# 뒤가 달라도 같은 주소
    {"candidate": "https://site.example/eval/#part"},
    {"candidate": "https://github.com/fake-eval/a?tab=readme#use"},
    {"purpose": "https://github.com/fake-eval/a 를 따라 만든다"},     # 목적 문장 속 주소
    {"purpose": "github.com/fake-dev/r3 를 따라 만든다"},
    {"purpose": "구름의 관찰 0"},                                       # 비교 묶음과 같은 목적 문장
])
def test_one_overlap_fails(tmp_path, change):
    r = run(tmp_path, rows=rows_with(**change))
    assert (r.code, r.leak_overlap) == (1, 1)
    assert "fake-" not in " ".join(r.reasons)  # 저장소 이름을 옮기지 않음


@pytest.mark.parametrize("listed", ["https://other.example/doc?v=2", "https://other.example/doc/#top"])
def test_query_in_excluded_address_is_dropped(tmp_path, listed):
    src = kit.sources(final_test=kit.source([listed]))
    r = run(tmp_path, src=src, rows=rows_with(candidate="자료 https://other.example/doc"))
    assert (r.code, r.leak_overlap) == (1, 1)


def test_same_paper_with_other_wording_fails(tmp_path):
    dev = kit.devset()
    dev[0]["purpose"] = "구름을 본다. 논문 「Seeing Clouds: A Study」"
    r = run(tmp_path, dev=dev, rows=rows_with(purpose="다른 말. 논문 「seeing clouds  a study」"))
    assert (r.code, r.leak_overlap) == (1, 1)


def test_devset_inside_other_list_fails(tmp_path):
    assert run(tmp_path, src=kit.sources(final_test=kit.source(["fake-dev/r0"]))).code == 1


def test_overlap_wins_over_missing(tmp_path):
    r = run(tmp_path, rows=rows_with(repo="fake-eval/a"), src=kit.sources(human_eval=kit.source()))
    assert r.code == 1


def test_similar_address_is_not_overlap(tmp_path):
    assert run(tmp_path, rows=rows_with(candidate="https://site.example/evaluation?x=/eval https://github.com/fake-eval/ab")).code == 0


def test_empty_pack_holds(tmp_path):
    assert run(tmp_path, rows=[]).code == 2


def test_count_must_match_manifest(tmp_path):
    def more(man):
        man["files"]["exclude_ids.json"]["sources"]["eval_repos"]["count"] = 67
    assert run(tmp_path, manifest=more).code == 2


def test_changed_file_or_devset_holds(tmp_path):
    folder, dev_sha = kit.write_pack(tmp_path)
    assert pe.check(folder, "0" * 64).code == 2
    with open(folder / "pairs.jsonl", "a") as f:
        f.write(json.dumps(kit.train_rows()[0]) + "\n")
    assert pe.check(folder, dev_sha).code == 2
    assert pe.check(tmp_path / "none", dev_sha).code == 2


def test_command_exit_codes(tmp_path):
    folder, dev_sha = kit.write_pack(tmp_path / "a")
    gate = kit.write_gate(tmp_path / "gate.yaml", dev_sha)
    assert pe.main([str(folder), "--gate", str(gate)]) == 0
    assert pe.main([str(folder), "--gate", str(tmp_path / "none.yaml")]) == 2


def test_same_paper_is_found_by_its_number_when_the_purpose_has_no_title():
    """새 목적 글에는 논문 제목이 없음. 비교 묶음과 같은 논문이면 paper 번호로 걸려야 함"""
    dev = [{"repo": "fake-dev/x", "paper": "ffffffff", "month": "2024-01", "purpose": "논문 「Fake Clouds, Real Rain」의 결과를 다시 내고 싶다"}]
    row = {"repo": "paper/1", "purpose": "구름을 보고 비를 알고 싶다", "candidate": "도구", "paper": pe.paper_id("fake clouds real rain")}
    assert sum(pe.leaks([row], dev, kit.sources()).values()) == 1
    assert not pe.leaks([dict(row, paper="00000000")], dev, kit.sources())
