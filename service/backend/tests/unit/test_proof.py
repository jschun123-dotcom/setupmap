"""숫자 증명 계산(FR-039, research R-17). 기대값은 손 계산이다(fixtures/known_bundle/README.md)."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from fogmap_web.modules.m07_proof.estimate import Estimate, count_proof, estimate_missing, name_only_places

KNOWN = Path(__file__).parents[1] / "fixtures" / "known_bundle"
EXPECTED = json.loads((KNOWN / "expected.json").read_text(encoding="utf-8"))
CASES = [(name, want) for name, wants in EXPECTED.items() for want in wants]


def load(name):
    data = json.loads((KNOWN / name).read_text(encoding="utf-8"))
    for key, column in (("candidates", "created_at"), ("events", "occurred_at"), ("bundles", "created_at")):
        for row in data[key]:
            row[column] = datetime.fromisoformat(row[column])
    return data


def count(data, version_no):
    bundle = next(b for b in data["bundles"] if b["version_no"] == version_no)
    proof = count_proof(
        data["candidates"], data["events"], data["other_tool_results"], bundle["included_slots"], bundle["created_at"]
    )
    est = proof.estimate
    return {
        "version_no": version_no,
        "seen": proof.seen,
        "overlap": proof.overlap,
        "outside": proof.outside,
        "route_a": proof.route_a,
        "route_b": proof.route_b,
        "common_found": proof.common_found,
        "status": est.status,
        "value": est.value,
        "low": est.low,
        "high": est.high,
        "name_only": len(name_only_places(bundle["scope_items"])),
    }


@pytest.mark.parametrize(("name", "want"), CASES, ids=[f"{n}-{w['version_no']}" for n, w in CASES])
def test_known_bundle(name, want):
    assert count(load(name), want["version_no"]) == want


def test_same_item_key_counts_once():
    """같은 것이 다른 후보 번호로 또 들어와도 숫자는 그대로."""
    data = load("records.json")
    a = data["candidates"][0]
    data["candidates"].append({**a, "candidate_id": 99})
    data["events"] += [{**e, "candidate_id": 99} for e in data["events"] if e["candidate_id"] == a["candidate_id"]]
    assert count(data, 1) == EXPECTED["records.json"][0]


def test_open_after_bundle_is_not_counted():
    """묶음을 만든 뒤에 연 것은 그 묶음의 본 수에 들지 않는다."""
    data = load("records.json")
    c = next(x for x in data["candidates"] if x["item_key"] == "c")
    late = data["bundles"][1]["created_at"]
    data["events"].append({"candidate_id": c["candidate_id"], "event_kind": "open", "occurred_at": late})
    assert count(data, 1) == EXPECTED["records.json"][0]


@pytest.mark.parametrize(
    ("a", "b", "m", "want"),
    [
        # 딱 0.5: (4-3)(5-3)/4
        (4, 5, 3, Estimate("estimated", 1, 0, 3)),
        # 딱 2.5도 올림: 5*1/2. 분산 7*3*5/(4*3)=8.75, 폭 5.798 → -3.298~8.298
        (6, 2, 1, Estimate("estimated", 3, 0, 9)),
        # 아래끝이 0보다 큼: 50*50/51=49.02. 분산 101*101*2500/(2601*52)=188.56, 폭 26.91 → 22.11~75.93
        (100, 100, 50, Estimate("estimated", 49, 22, 76)),
        # 두 경로가 똑같음: 남은 것 0
        (3, 3, 3, Estimate("estimated", 0, 0, 0)),
        # 함께 찾은 것이 0이면 추정 불가
        (4, 5, 0, Estimate("not_estimable")),
        (4, 0, 0, Estimate("not_estimable")),
        (0, 0, 0, Estimate("not_estimable")),
    ],
)
def test_estimate_missing(a, b, m, want):
    assert estimate_missing(a, b, m) == want


@pytest.mark.parametrize(("a", "b", "m"), [(2, 5, 3), (5, 2, 3), (2, 2, -1)])
def test_estimate_rejects_impossible_counts(a, b, m):
    with pytest.raises(ValueError):
        estimate_missing(a, b, m)
