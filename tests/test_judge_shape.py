"""자료 판의 누락률과 목적 글 길이(#522). 모두 지어낸 것. 기대값은 손으로 셈"""
import json

import pytest

from fogmap import judge_pack as jp
from fogmap import judge_shape as js


def row(paper="p1", **more):
    return {**dict.fromkeys(js.COLUMNS, "값"), "paper": paper, "label": 0, "fold": 0, "sure": 0, **more}


def put_pack(parent, rows):
    raw = jp.rows_bytes(rows)
    sha = jp._sha(raw)
    d = parent / sha[:8]
    d.mkdir()
    (d / "pairs.jsonl").write_bytes(raw)
    (d / "MANIFEST.json").write_text(json.dumps({"data_hash": sha, "files": {"pairs.jsonl": {"sha256": sha}}}))
    return d  # devset.jsonl 이 없음: 시험 묶음을 열지 않아도 재어져야 함


def test_what_counts_as_missing():
    rows = [row(about=""), row(about="  \n"), row(about=None), row(about=[]), row(about=0), row(about=False), row(about="설명"), row()]
    del rows[7]["about"]
    assert js.measure(rows)["missing"]["about"] == {"count": 5, "rate": 0.625}
    assert js.measure(rows)["missing"]["label"] == {"count": 0, "rate": 0.0}  # 0 은 값이 있는 것


def test_a_column_that_is_gone_is_all_missing():
    rows = [{k: v for k, v in row().items() if k != "month"}] * 2
    got = js.measure(rows)["missing"]
    assert set(got) == set(js.COLUMNS) and got["month"] == {"count": 2, "rate": 1.0}


def test_flag_is_not_a_column_but_a_new_column_is():
    got = js.measure([row(only_record=True, extra="x"), row()])["missing"]
    assert "only_record" not in got and got["extra"] == {"count": 1, "rate": 0.5}


def test_length_is_counted_once_per_study():
    rows = [row(f"p{n}", purpose="가" * n) for n in (1, 2, 3, 4, 10)] + [row("p10", purpose="가" * 10)] * 7
    assert js.measure(rows)["purpose_chars"] == {"q1": 2, "median": 3, "q3": 4, "max": 10} and js.measure(rows)["studies"] == 5
    assert js.lengths([row(purpose="가\n나")]) == {"q1": 3, "median": 3, "q3": 3, "max": 3}
    assert js.lengths([row(purpose="")]) == {"q1": None, "median": None, "q3": None, "max": None}


def test_change_is_now_minus_before():
    now, before = js.measure([row(purpose="가" * 5, about=""), row()]), js.measure([row(purpose="가" * 3, gone=1)])
    got = js.compare({"data_version": "b", **now}, {"data_version": "a", **before})["change"]
    assert got["missing_rate"]["about"] == 0.5 and got["missing_rate"]["gone"] == 1.0 and got["missing_rate"]["repo"] == 0


def test_length_change():
    now, before = ({"data_version": v, **js.measure([row(purpose="가" * n)])} for v, n in (("b", 5), ("a", 3)))
    assert js.compare(now, before)["change"]["purpose_chars"] == {"q1": 2, "median": 2, "q3": 2, "max": 2}
    with pytest.raises(jp.PackError):
        js.compare(now, now)


@pytest.mark.parametrize("now, before", [("", "가"), ("가", ""), ("", "")])
def test_no_length_change_when_every_purpose_is_missing(now, before):
    got = js.compare(*({"data_version": v, **js.measure([row(purpose=t)] * 2)} for v, t in (("b", now), ("a", before))))
    assert got["change"]["purpose_chars"] == {"q1": None, "median": None, "q3": None, "max": None}
    assert got["change"]["missing_rate"]["purpose"] == (not now) - (not before)


def test_command_writes_only_its_own_part_and_checks_it(tmp_path):
    now, before = put_pack(tmp_path, [row(about="")]), put_pack(tmp_path, [row()])
    old = {"seed": 0, "test_hash": "t", "pack": json.loads((now / "MANIFEST.json").read_text())}
    path = tmp_path / "MANIFEST.json"
    path.write_text(json.dumps(old))
    asked = [str(now), "--before", str(before), "--service", str(tmp_path)]
    assert js.main([*asked, "--check"]) == 1 and json.loads(path.read_text()) == old
    assert js.main(asked) == 0 and js.main([*asked, "--check"]) == 0
    got = json.loads(path.read_text(encoding="utf-8"))
    assert {k: v for k, v in got.items() if k != "shape"} == old and got["shape"]["change"]["missing_rate"]["about"] == 1.0


def test_stops_on_a_broken_pack_or_another_version(tmp_path):
    now, before = put_pack(tmp_path, [row(about="")]), put_pack(tmp_path, [row()])
    path = tmp_path / "MANIFEST.json"
    path.write_text(json.dumps({"pack": {"data_hash": before.name}}))
    assert js.main([str(now), "--before", str(before), "--service", str(tmp_path)]) == 2  # 다른 판의 기록에 적지 않음
    assert "shape" not in json.loads(path.read_text())
    (before / "pairs.jsonl").write_text("{}\n")
    assert js.main([str(now), "--before", str(before)]) == 2
