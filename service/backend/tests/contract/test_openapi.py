"""계약과 구현을 견준다 (contracts/openapi.yaml). 응답 모양은 시험마다 apikit.Caller 가 본다."""
import re

import apikit


def test_no_operation_outside_the_contract():
    assert apikit.implemented() - set(apikit.operations()) == set()


def test_list_what_is_missing(capsys):
    missing = sorted(set(apikit.operations()) - apikit.implemented(), key=lambda x: x[1])
    with capsys.disabled():
        print(f"\n아직 없는 조작 {len(missing)}/{len(apikit.operations())}: "
              + ", ".join(f"{m.upper()} {p}" for m, p in missing))


def test_every_admin_change_names_its_record():
    """역할이 필요하고 값을 바꾸는 조작에는 x-audit 가 있다(SC-011)."""
    bare = [(m, p) for (m, p), op in apikit.operations().items()
            if m != "get" and op["x-auth"]["role"] in ("operator", "org_admin") and "x-audit" not in op]
    assert bare == []


def test_kit_catches_a_wrong_answer():
    schema = {"$ref": "#/components/schemas/GateBlock"}
    good = {"gate_id": "G1", "message": "m", "release_subject": "s", "next_actions": []}
    assert apikit.problems(schema, good) == []
    assert apikit.problems(schema, {**good, "gate_id": "G10"})
    assert re.search("message", apikit.problems(schema, {k: v for k, v in good.items() if k != "message"})[0])
