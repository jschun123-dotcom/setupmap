"""리드미 계약: 리드미 명령이 쓰는 예시 기록(examples/record.jsonl)이 검사를 통과하고 count·view가 돈다."""

from pathlib import Path

from fogmap.__main__ import main as fogmap_main
from fogmap.check import check_file
from fogmap.view import main as view_main

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "record.jsonl"


def test_example_passes_check():
    assert check_file(str(EXAMPLE)) == []
    assert fogmap_main(["check", str(EXAMPLE)]) == 0


def test_example_count_and_view(tmp_path):
    assert fogmap_main(["count", str(EXAMPLE)]) == 0
    assert fogmap_main(["count", str(EXAMPLE), "--json"]) == 0
    out = tmp_path / "화면.html"
    assert view_main([str(EXAMPLE), str(out)]) == 0
    assert out.read_text(encoding="utf-8").lstrip().lower().startswith("<!doctype html")


def test_example_has_pick_events():
    """예시 기록에 고름·빼기 사건이 있고, 지금 고른 것은 마지막 결정으로 셈(이슈 #59)."""
    from fogmap.count import count_file
    from fogmap.record import load
    picks = [ev for _, ev, _ in load(str(EXAMPLE)) if ev and ev["step"] == "pick"]
    assert {ev["result"] for ev in picks} == {"picked", "unpicked"}
    assert all(ev.get("slot") for ev in picks if ev["result"] == "picked")
    c = count_file(str(EXAMPLE))
    assert [p["item"] for p in c["picks"]["items"]] == [1, 5]          # 3은 골랐다가 뺌
    assert c["pick_slots"]["by_slot"] == {"data": 1, "method": 1, "tool": 0, "metric": 0}
