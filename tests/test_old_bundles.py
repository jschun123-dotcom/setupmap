"""앞 판이 만든 묶음은 지금의 코드로 다시 지어도 글자까지 같다(PR #591, #599). 셋업을 가진 사람의 폴더 검사가 새 판에서 떨어지지 않게.

fixtures/setup_0.8.0 은 도구 0.8.0(커밋 b9173cfb)이 지은 셋업(형식 6)과 그 기록, 아래의 해시는 같은 판이 examples/bundle3 의 정의를 형식만 바꿔 지은 것이다.
떨어지면 봉인한 것을 새로 짓지 말고, 달라진 것을 새 형식의 묶음에서만 나오게 한다.
"""
import copy
import hashlib
import json
from pathlib import Path

import pytest

from fogmap.bundle import check_folder, make_files
from fogmap.record import load

HERE = Path(__file__).resolve().parent
OLD, EX, AT = HERE / "fixtures/setup_0.8.0", HERE.parent / "examples/bundle3", "2026-12-28T09:00:00+00:00"


def test_a_setup_made_by_the_last_version_still_passes_its_check():
    defn, rows = json.loads((OLD / "definition.json").read_text(encoding="utf-8")), load(OLD / "record.jsonl")
    assert defn["format"] == 6 and any(e.get("slot") for _, e, _ in rows)      # 슬라이드가 있고, 자리를 적은 기록
    assert check_folder(str(OLD / "out"), defn, rows, "record.jsonl")[0] == []


@pytest.mark.parametrize("fmt, sealed", [
    (2, "048f7d790a24ddb10be37c4840e8e08800a0a93474907418b1518fd6630bfcbf"),
    (3, "5f123104d134f267086240b5e8f38398f689f259a0f682dde280f07b4b91dec2"),
    (4, "08031004ef5c3768b3433697a4368749cab2716f171736de8e624bcdc5e62917"),
    (5, "44ca0028f568749ae0e4399ad62d5508aa7076f943d69c20ac0a9f0bee6e71c8"),
    (6, "6197fdf944483b5662cf17a87c1b1d9b8dc080040944b1cd451a8c396db98333")])
def test_every_old_format_is_built_as_it_was(fmt, sealed):
    defn = copy.deepcopy(json.loads((EX / "definition.json").read_text(encoding="utf-8")))
    defn["format"] = fmt
    defn["components"] = [c for c in defn["components"] if "repo_path" not in c]      # 이 저장소의 글을 담는 구성은 그 글이 바뀌면 달라진다
    if fmt < 3:
        del defn["example"]
    files, _ = make_files(defn, load(EX / "record.jsonl"), "record.jsonl", at=AT, base=str(EX))
    assert hashlib.sha256(json.dumps(files, ensure_ascii=False, sort_keys=True).encode()).hexdigest() == sealed
