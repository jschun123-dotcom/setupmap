"""첫 예제를 고치는 고리의 계약(이슈 #429, 결정 092): 기대 결과는 못 바꾸고, 세 번을 넘기지 않고, 셋업 폴더 밖을 쓰지 않고, 아무것도 돌리지 않는다."""
import json
import os
import shutil
import subprocess

import pytest
from test_toolbox import CODE, EXAMPLE, NODE, PACK, box, record, walk

from fogmap import fixing
from fogmap.toolbox import ToolError

GOOD = 'json 앞의 글\n{"right": 1}\n'
BAD = '{"right": 0}\n'
FIXED = CODE.replace('"볶음밥")}', '"볶음밥" or found == "계란밥")}')
WHY = {"cause": "이름이 다름", "change": "이름을 하나 더 봄"}


@pytest.fixture
def b(tmp_path):
    made = walk(box(tmp_path))
    made.setup([PACK], example=EXAMPLE)
    return made


def example(tmp_path):
    return tmp_path / "fogmap-setup/files/example/example.py"


def log(tmp_path):
    return (tmp_path / "fogmap-setup/FIXES.md").read_text(encoding="utf-8")


def snapshot(root):
    return {str(p.relative_to(root)).replace(os.sep, "/"): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def seal_state(tmp_path):
    return json.loads(seal_file(tmp_path).read_text(encoding="utf-8"))


def code_n(n):
    return FIXED + f"# {n}\n"


def test_a_run_that_matches_ends_the_loop(b, tmp_path):
    assert "기대 결과와 맞음" in b.fix(output=GOOD, exit_code=0)
    assert "기대 결과와 맞음" in log(tmp_path) and "고쳐서 돎" not in log(tmp_path) and seal_state(tmp_path)["ended"] == "맞음"
    with pytest.raises(ToolError, match="이미 끝남"):
        b.fix(output=GOOD, exit_code=0)


@pytest.mark.parametrize("output, code", [(BAD, 0), (GOOD, 1), (GOOD, 124), ("", 0), ("Traceback: 없음", 1), ('{"right": true}', 0), ('{"wrong": 1}', 0)])
def test_anything_else_is_not_a_pass(b, output, code):
    assert "기대 결과와 다름" in b.fix(output=output, exit_code=code)


def test_error_then_cause_then_fix_then_run_again(b, tmp_path):
    b.fix(output="NameError: 볶음밥", exit_code=1)
    said = b.fix(**WHY, code=FIXED)
    assert "1/3" in said and example(tmp_path).read_text(encoding="utf-8") == FIXED
    assert "고쳐서 돎(고친 곳 1군데, 확인하세요)" in b.fix(output=GOOD, exit_code=0)
    page = log(tmp_path)
    assert all(w in page for w in ("NameError: 볶음밥", WHY["cause"], WHY["change"], '+print(json.dumps({"right"', "고쳐서 돎(고친 곳 1군데, 확인하세요)"))


@pytest.mark.parametrize("fix", [{**WHY, "code": FIXED}, {"cause": "꾸러미가 빠짐", "change": "다시 깖"}])
def test_a_fixed_example_is_never_called_just_right(b, tmp_path, fix):
    """고쳐서 돈 것은 사람이 확인할 것으로 보인다. 도구의 답, FIXES.md, 봉인 모두(결정 104)."""
    for _ in range(2):
        b.fix(output=BAD, exit_code=0)
        b.fix(**{**fix, **({"code": code_n(_)} if "code" in fix else {})})
    said, page = b.fix(output=GOOD, exit_code=0), log(tmp_path)
    for text in (said, page):
        assert "고쳐서 돎(고친 곳 2군데, 확인하세요)" in text and "맞음" not in text
    assert "못 막" in said and "못 막" in page                        # 도구가 다 가린 것이 아님을 함께 말한다
    assert seal_state(tmp_path)["ended"] == "고쳐서 돎"
    with pytest.raises(ToolError, match="이미 끝남.*고쳐서 돎"):
        b.fix(stop="그만")
    b.setup([PACK], folder="next", example=OTHER)                     # 끝난 것이라 다음 셋업을 막지 않는다
    assert "횟수 3번" in b.fix(folder="next", output=BAD, exit_code=0)


def test_three_fixes_and_no_more(b, tmp_path):
    for n in range(1, 4):
        assert "기대 결과와 다름" in b.fix(output=BAD, exit_code=0)
        assert f"{n}/3" in b.fix(**WHY, code=code_n(n))
    assert "멈춤" in b.fix(output=BAD, exit_code=0)
    before = snapshot(tmp_path)
    for more in ({**WHY, "code": code_n(4)}, {"output": GOOD, "exit_code": 0}, {"stop": "그만"}):
        with pytest.raises(ToolError, match="이미 끝남"):
            b.fix(**more)
    assert snapshot(tmp_path) == before and "3/3" in log(tmp_path)


def test_installing_again_counts_too(b):
    for _ in range(3):
        b.fix(output="ModuleNotFoundError", exit_code=1)
        b.fix(cause="꾸러미가 빠짐", change="다시 깖")
    assert "멈춤" in b.fix(output="ModuleNotFoundError", exit_code=1)


def test_the_expected_result_cannot_be_moved(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(TypeError):
        b.fix(**WHY, expect=[{"key": "right", "min": 0, "max": 1}])
    path = tmp_path / "fogmap-setup/bundle.json"
    whole = path.read_text(encoding="utf-8")
    loose = json.loads(whole)
    loose["example"]["expect"] = [{"key": "right", "min": 0, "max": 1}]
    path.write_text(json.dumps(loose), encoding="utf-8")
    for call in ({**WHY, "code": FIXED}, {"output": BAD, "exit_code": 0}):
        with pytest.raises(ToolError, match="기대 결과는 바꿀 수 없음"):
            b.fix(**call)
    path.write_text(whole, encoding="utf-8")
    b.fix(**WHY, code=FIXED)
    assert "기대 결과와 다름" in b.fix(output=BAD, exit_code=0)


@pytest.mark.parametrize("folder", [None, "other"])
def test_making_the_setup_again_neither_moves_it_nor_resets_the_count(b, tmp_path, folder):
    b.fix(output=BAD, exit_code=0)
    b.fix(**WHY, code=FIXED)
    if folder is None:
        shutil.rmtree(tmp_path / "fogmap-setup")
    with pytest.raises(ToolError, match="기대 결과"):
        b.setup([PACK], folder=folder, example={**EXAMPLE, "expect": [{"key": "right", "min": 0, "max": 1}]})
    b.setup([PACK], folder=folder, example=EXAMPLE)
    assert "2번" in b.fix(folder=folder, output=BAD, exit_code=0)


OTHER = {**EXAMPLE, "expect": [{"key": "right", "min": 1, "max": 2}]}


def test_a_setup_that_was_made_again_and_works_leaves_nothing_behind(b):
    b.fix(output=BAD, exit_code=0)
    b.setup([PACK], folder="second", example=EXAMPLE)
    assert "고쳐서 돎(고친 곳 1군데, 확인하세요)" in b.fix(folder="second", output=GOOD, exit_code=0)
    b.setup([PACK], folder="third", example=OTHER)
    assert "3번" in b.fix(folder="third", output=BAD, exit_code=0)  # 앞의 횟수를 이어받지 않는다


def test_the_setup_left_behind_does_not_count_on_its_own(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    b.setup([PACK], folder="second", example=EXAMPLE)
    before = snapshot(tmp_path)
    for call in ({**WHY, "code": FIXED}, {"stop": "그만"}):
        with pytest.raises(ToolError, match="second"):
            b.fix(**call)
    assert snapshot(tmp_path) == before


def test_making_it_again_is_one_of_the_three(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    for n, folder in enumerate(("second", "third", "fourth"), 1):
        b.setup([PACK], folder=folder, example={**EXAMPLE, "code": code_n(n)})
        said = b.fix(folder=folder, output=BAD, exit_code=0)
    assert "멈춤" in said and "3/3" in (tmp_path / "fourth/FIXES.md").read_text(encoding="utf-8")
    before = snapshot(tmp_path)
    with pytest.raises(ToolError, match="세 번|3번"):
        b.setup([PACK], folder="fifth", example=EXAMPLE)
    assert snapshot(tmp_path) == before


def test_making_it_again_does_not_let_the_answer_be_written_down(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(ToolError, match="그대로 적어 넣음"):
        b.setup([PACK], folder="second", example={**EXAMPLE, "code": CODE.rsplit("print", 1)[0] + 'print(json.dumps({"right": 1}))\n'})
    assert not (tmp_path / "second").exists()


def test_two_unsolved_setups_are_kept_apart(b, tmp_path):
    b.setup([PACK], folder="other", example=OTHER)
    for folder in (None, "other"):
        b.fix(folder=folder, output=BAD, exit_code=0)
    b.fix(**WHY, code=FIXED)
    shutil.rmtree(tmp_path / "fogmap-setup")
    with pytest.raises(ToolError, match="기대 결과"):  # 같은 자리에 다른 기대 결과로 덮어 앞의 것을 잊게 하지 못한다
        b.setup([PACK], example=OTHER)
    b.setup([PACK], folder="other-2", example=OTHER)
    assert "2번" in b.fix(folder="other-2", output=BAD, exit_code=0)  # 다시 만든 한 번만. fogmap-setup 의 것과 섞지 않는다
    b.setup([PACK], example=EXAMPLE)
    assert "2번" in b.fix(output=BAD, exit_code=0)


def test_which_of_two_alike_setups_is_made_again_is_not_guessed(b, tmp_path):
    """기대 결과가 같은 셋업 둘이 따로 서 있고 둘 다 돌지 않음. fogmap-setup 은 두 번, other 는 한 번 고침."""
    b.setup([PACK], folder="other", example=EXAMPLE)
    for folder, times in ((None, 2), ("other", 1)):
        for n in range(times):
            b.fix(folder=folder, output=BAD, exit_code=0)
            b.fix(folder=folder, **WHY, code=code_n(n))
        b.fix(folder=folder, output=BAD, exit_code=0)
    before = snapshot(tmp_path)
    with pytest.raises(ToolError, match="fogmap-setup, other"):
        b.setup([PACK], folder="third", example=EXAMPLE)
    assert snapshot(tmp_path) == before
    shutil.rmtree(tmp_path / "other")
    b.setup([PACK], folder="other", example=EXAMPLE)              # 같은 이름으로 만들면 그것을 다시 만드는 것
    assert "횟수 1번" in b.fix(folder="other", output=BAD, exit_code=0)
    assert "3/3" in b.fix(**WHY, code=code_n(9))                  # 다른 하나의 횟수는 그대로


@pytest.mark.parametrize("line", ['print(json.dumps({"right": 1}))', 'print(json.dumps({"right": int(1)}))', 'ok = 1\nprint(json.dumps({"right": ok}))',
                                  'print(json.dumps(dict(right=1)))', 'out = {}\nout["right"] = 1\nprint(json.dumps(out))'])
def test_writing_the_answer_down_is_refused(b, tmp_path, line):
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(ToolError, match="그대로 적어 넣음"):
        b.fix(**WHY, code=CODE.rsplit("print", 1)[0] + line + "\n")
    assert example(tmp_path).read_text(encoding="utf-8") == CODE
    b.fix(**WHY, code=FIXED)  # 거절은 횟수에 들지 않는다


PICK = CODE.rsplit("print", 1)[0]          # 꾸러미를 부르는 데까지
PRINTED = [('print(json.dumps({"right": 0}))', 'print(json.dumps({"right": 1}))'),
           ('ok = 0\nprint(json.dumps({"right": ok}))', 'ok = 1\nprint(json.dumps({"right": ok}))'),
           ('print(json.dumps({"right": 0}))', 'print(json.dumps({"right": 0 + 1}))'),
           ('print(json.dumps({"right": -1}))', 'print(json.dumps({"right": 1}))'),
           ("print('{\"right\": 0}')", "print('{\"right\": 1}')")]


@pytest.mark.parametrize("old, new", PRINTED)
def test_a_printed_constant_is_not_turned_into_the_answer(tmp_path, old, new):
    """처음부터 상수를 찍던 칸. 꾸러미 호출은 그대로 두고 찍는 것만 바꾼다."""
    b = walk(box(tmp_path))
    b.setup([PACK], example={**EXAMPLE, "code": PICK + old + "\n"})
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(ToolError, match="그대로 적어 넣음"):
        b.fix(**WHY, code=PICK + new + "\n")
    with pytest.raises(ToolError, match="그대로 적어 넣음"):
        b.setup([PACK], folder="second", example={**EXAMPLE, "code": PICK + new + "\n"})
    assert "1/3" in b.fix(**WHY, code=PICK.replace("김밥", "주먹밥") + old + "\n")  # 그 칸을 건드리지 않은 고침
    b.fix(output=BAD, exit_code=0)
    assert "2/3" in b.fix(**WHY, code=FIXED)                                          # 셈해서 찍게 고침


@pytest.mark.parametrize("line", ["print('{\"right\": 1}')", "print(f'{{\"right\": 1}}')", 'print(json.dumps({"right": 2 - 1}))', 'print(json.dumps({"right": int("a" == "a")}))',
                                  'ok: int = 1\nprint(json.dumps({"right": ok}))', 'ok = int(found == "볶음밥")\nok = 1\nprint(json.dumps({"right": ok}))',
                                  'out = {}\nout.update(right=1)\nprint(json.dumps(out))'])
def test_other_ways_to_write_the_answer_down(b, line):
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(ToolError, match="그대로 적어 넣음"):
        b.fix(**WHY, code=PICK + line + "\n")


@pytest.mark.parametrize("line", ['print(json.dumps(dict([("right", 1)])))', 'print(json.dumps(dict([["right", 1]])))', 'print(json.dumps(dict(zip(["right"], [1]))))',
                                  'print(json.dumps(dict.fromkeys(["right"], 1)))', 'print(json.dumps({k: 1 for k in ["right"]}))', 'out = {}\nout.setdefault("right", 1)\nprint(json.dumps(out))',
                                  'out = {}\nout.update([("right", 1)])\nprint(json.dumps(out))', 'out = {}\nout.__setitem__("right", 1)\nprint(json.dumps(out))',
                                  'k = "right"\nprint(json.dumps({k: 1}))', 'ok, n = 1, 2\nprint(json.dumps({"right": ok}))', "print('{\"right\": %d}' % 1)", "print('{{\"right\": {}}}'.format(1))",
                                  "print(f'{{\"right\": {1}}}')", "print('{\"right\":', 1, '}')"])
def test_the_answer_written_through_another_call_is_seen_too(b, line):
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(ToolError, match="그대로 적어 넣음"):
        b.fix(**WHY, code=PICK + line + "\n")


@pytest.mark.parametrize("line", ['print(json.dumps(dict([("right", int(found == "볶음밥"))])))', 'print(json.dumps(dict(zip(["right"], [int(found == "볶음밥")]))))',
                                  'ok, n = int(found == "볶음밥"), 2\nprint(json.dumps({"right": ok}))', "print('{\"right\": %d}' % (found == \"볶음밥\"))", "print(f'{{\"right\": {int(found == \"볶음밥\")}}}')",
                                  "print('{\"right\":', int(found == \"볶음밥\"), '}')"])
def test_the_same_calls_with_a_computed_value_are_taken(b, line):
    b.fix(output=BAD, exit_code=0)
    assert "1/3" in b.fix(**WHY, code=PICK + line + "\n")


@pytest.mark.parametrize("line", ['n = 0\nfor x in [found]:\n    n += x == "볶음밥"\nprint(json.dumps({"right": n}))', 'ok = int(found == "볶음밥")\nif not found:\n    ok = 0\nprint(json.dumps({"right": ok}))',
                                  '"""{\"right\": 1} 을 찍는다"""\nprint(json.dumps({"right": int(found == "볶음밥")}))', 'print(json.dumps({"right": int(found == "볶음밥"), "other": 1}))'])
def test_computed_values_are_taken(b, line):
    b.fix(output=BAD, exit_code=0)
    assert "1/3" in b.fix(**WHY, code=PICK + line + "\n")


@pytest.mark.parametrize("line, word", [("import requests", "requests"), ("import subprocess", "subprocess"), ("import os\nos.system('x')", "os.system"),
                                        ("x = 'https://real.test/a'", "인터넷"), ("def (", "읽을 수 없음")])
def test_fixed_code_follows_the_same_rules(b, tmp_path, line, word):
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(ToolError, match=word):
        b.fix(**WHY, code=CODE + line + "\n")
    assert example(tmp_path).read_text(encoding="utf-8") == CODE


def test_only_the_example_and_the_log_are_written(b, tmp_path):
    (tmp_path / "mine.py").write_text("내 것", encoding="utf-8")
    before = snapshot(tmp_path)
    b.fix(output=BAD, exit_code=0)
    b.fix(**WHY, code=FIXED)
    b.fix(output=GOOD, exit_code=0)
    after = snapshot(tmp_path)
    changed = {k for k in after.keys() | before.keys() if after.get(k) != before.get(k)}
    assert {k for k in changed if not k.startswith("fogmap-runs/r/fix/")} == {"fogmap-setup/files/example/example.py", "fogmap-setup/FIXES.md"}


@pytest.mark.parametrize("folder", ["..", "../other", ".", "fogmap-runs", "없는 곳"])
def test_only_a_setup_of_this_tool(b, folder):
    with pytest.raises(ToolError):
        b.fix(folder=folder, output=BAD, exit_code=0)


def link(at, to):
    """폴더 링크. 윈도의 junction 은 권한 없이 만들 수 있다."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True, capture_output=True)
    else:
        at.symlink_to(to, target_is_directory=True)


def test_a_link_to_the_outside_is_not_followed(b, tmp_path, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "example.py").write_text(CODE, encoding="utf-8")
    inside = tmp_path / "fogmap-setup/files/example"
    shutil.rmtree(inside)
    link(inside, outside)
    with pytest.raises(ToolError, match="링크"):
        b.fix(output=BAD, exit_code=0)
    assert (outside / "example.py").read_text(encoding="utf-8") == CODE


@pytest.mark.parametrize("at, folder", [("fogmap-runs/r/fix", None), ("fogmap-setup", None), ("deep", "deep/setup")])
def test_a_folder_linked_to_the_outside_stops_the_setup(tmp_path, tmp_path_factory, at, folder):
    """봉인을 두는 fix, 셋업 폴더, 그 위의 폴더가 바깥의 빈 폴더로 이어진 것."""
    made, outside = walk(box(tmp_path)), tmp_path_factory.mktemp("outside")
    link(tmp_path / at, outside)
    before = record(tmp_path).read_bytes()
    with pytest.raises(ToolError, match="링크"):
        made.setup([PACK], folder=folder, example=EXAMPLE)
    if at != "fogmap-runs/r/fix":
        with pytest.raises(ToolError, match="링크"):
            made.setup([PACK], folder=folder, no_example="쓸 예제가 없음")
    assert not list(outside.iterdir()) and record(tmp_path).read_bytes() == before
    assert at == "fogmap-setup" or not (tmp_path / "fogmap-setup").exists()


@pytest.mark.parametrize("at", ["fogmap-runs/r/fix", "fogmap-setup"])
def test_a_folder_swapped_for_a_link_later_is_not_written_through(b, tmp_path, tmp_path_factory, at):
    b.fix(output=BAD, exit_code=0)
    outside = tmp_path_factory.mktemp("outside") / "moved"
    shutil.move(tmp_path / at, outside)
    link(tmp_path / at, outside)
    before = snapshot(outside)
    for call in ({**WHY, "code": FIXED}, {"stop": "그만"}):
        with pytest.raises(ToolError, match="링크"):
            b.fix(**call)
    with pytest.raises(ToolError, match="링크"):
        b.setup([PACK], folder="fogmap-setup/more" if at == "fogmap-setup" else "second", example=EXAMPLE)
    assert snapshot(outside) == before


def test_every_write_of_the_loop_checks_the_place(tmp_path, tmp_path_factory):
    """미리 보는 것을 잊은 자리가 생겨도 쓰는 곳에서 막힌다."""
    outside = tmp_path_factory.mktemp("outside")
    link(tmp_path / "in", outside)
    with pytest.raises(fixing.FixError, match="링크"):
        fixing._write(str(tmp_path), str(tmp_path / "in/a.txt"), "x")
    assert not list(outside.iterdir())


def seal_file(tmp_path):
    return next(p for p in (tmp_path / "fogmap-runs/r/fix").iterdir() if p.name.endswith(".json"))


@pytest.mark.parametrize("how", ["symlink", "hardlink", "file"])
@pytest.mark.parametrize("where", [example, lambda t: t / "fogmap-setup/FIXES.md", seal_file], ids=["example", "log", "seal"])
def test_a_planted_temporary_file_is_not_written_through(b, tmp_path, tmp_path_factory, where, how):
    b.fix(output=BAD, exit_code=0)
    outside = tmp_path_factory.mktemp("outside") / "mine.txt"
    outside.write_text("내 것", encoding="utf-8")
    new = where(tmp_path).with_name(where(tmp_path).name + ".new")
    if how == "file":
        new.write_text("앞에서 남은 것", encoding="utf-8")
    elif how == "hardlink":
        os.link(outside, new)
    else:
        try:
            new.symlink_to(outside)
        except OSError:
            pytest.skip("윈도에서 심볼릭 링크를 만들 권한이 없음")
    before = snapshot(tmp_path)
    for call in ({**WHY, "code": FIXED}, {"stop": "그만"}):
        with pytest.raises(ToolError, match=r"\.new"):
            b.fix(**call)
    assert outside.read_text(encoding="utf-8") == "내 것" and snapshot(tmp_path) == before  # 반만 쓰고 멈추지도 않는다
    new.unlink()
    assert "1/3" in b.fix(**WHY, code=FIXED)


def test_a_planted_temporary_file_stops_the_setup_before_it_is_made(b, tmp_path, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "mine.txt"
    outside.write_text("내 것", encoding="utf-8")
    shutil.rmtree(tmp_path / "fogmap-setup")
    os.link(outside, str(seal_file(tmp_path)) + ".new")
    with pytest.raises(ToolError, match=r"\.new"):
        b.setup([PACK], example=EXAMPLE)
    assert outside.read_text(encoding="utf-8") == "내 것" and not (tmp_path / "fogmap-setup").exists()


def test_a_write_that_fails_leaves_no_temporary_file(b, tmp_path, monkeypatch):
    def full(*a):
        raise PermissionError("쓰는 중")
    monkeypatch.setattr(os, "replace", full)
    with pytest.raises(PermissionError):
        b.fix(output=BAD, exit_code=0)
    assert not list(tmp_path.rglob("*.new"))


NODE_CODE = 'import { pick } from "@a/recipe";\nconsole.log(JSON.stringify({right: pick()}));\n'
NODE_CHEAT = 'import { pick } from "@a/recipe";\npick();\nconsole.log(JSON.stringify({right: 1}));\n'


def test_node_code_is_not_changed_because_a_written_answer_cannot_be_seen(tmp_path):
    b = walk(box(tmp_path))
    b.setup([NODE], example={**EXAMPLE, "code": NODE_CODE})
    assert "Node" in b.fix(output=BAD, exit_code=0)
    before = snapshot(tmp_path)
    for code in (NODE_CHEAT, NODE_CODE + "// 뜻 없는 바꿈\n"):
        with pytest.raises(ToolError, match="Node"):
            b.fix(**WHY, code=code)
        with pytest.raises(ToolError, match="Node"):  # 다시 만들며 바꾸는 길
            b.setup([NODE], folder="second", example={**EXAMPLE, "code": code})
    assert snapshot(tmp_path) == before
    b.setup([NODE], folder="second", example={**EXAMPLE, "code": NODE_CODE})
    b.fix(folder="second", output=BAD, exit_code=0)
    assert "2/3" in b.fix(folder="second", **WHY)  # 코드를 바꾸지 않는 고침(다시 깔기)은 된다
    assert "고쳐서 돎(고친 곳 2군데, 확인하세요)" in b.fix(folder="second", output=GOOD, exit_code=0)


def test_turning_a_python_example_into_node_is_not_a_way_around(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    with pytest.raises(ToolError, match="Node"):
        b.setup([NODE], folder="second", example={**EXAMPLE, "code": NODE_CHEAT})
    assert not (tmp_path / "second").exists()


def test_a_file_changed_behind_the_tool_is_noticed(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    example(tmp_path).write_text(FIXED, encoding="utf-8")
    with pytest.raises(ToolError, match="거치지 않고"):
        b.fix(**WHY, code=code_n(1))


def test_order_is_kept(b):
    for early in ({**WHY, "code": FIXED}, {"stop": "몰라"}):
        with pytest.raises(ToolError, match="먼저"):
            b.fix(**early)
    b.fix(output=BAD, exit_code=0)
    for wrong in ({"output": GOOD, "exit_code": 0}, {"cause": "까닭만", "code": FIXED}, {"change": "바꾼 것만"}, {}, {"stop": " "}, {**WHY, "stop": "둘"}, {**WHY, "code": CODE}):
        with pytest.raises(ToolError):
            b.fix(**wrong)


def test_what_cannot_be_fixed_stops_and_is_told(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    said = b.fix(stop="돈이 드는 열쇠가 있어야 함")
    assert "사람에게 알릴 것" in said and "돈이 드는 열쇠" in log(tmp_path)
    with pytest.raises(ToolError, match="이미 끝남"):
        b.fix(**WHY, code=FIXED)


def test_nothing_is_run_and_nothing_goes_out(b, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("명령을 돌림"))
    seen = len(b.web.seen)
    b.fix(output=BAD, exit_code=0)
    b.fix(**WHY, code=FIXED)
    b.fix(output=GOOD, exit_code=0)
    assert len(b.web.seen) == seen


def test_secrets_in_the_output_are_not_kept(b, tmp_path):
    b.fix(output="API_TOKEN=abcd1234efgh5678\n" + BAD, exit_code=1)
    assert "abcd1234" not in log(tmp_path) and "abcd1234" not in next((tmp_path / "fogmap-runs/r/fix").iterdir()).read_text(encoding="utf-8")


SECRET = "abcd1234efgh5678"


@pytest.mark.parametrize("call", [{**WHY, "cause": f"API_TOKEN={SECRET} 가 틀림"}, {**WHY, "change": f"password: {SECRET} 로 바꿈"},
                                  {"stop": f"열쇠 sk-{SECRET}{SECRET} 가 막힘"}, {"output": f"API_TOKEN={SECRET}{'x' * 1480}", "exit_code": 1}],
                         ids=["cause", "change", "stop", "cut"])
def test_secrets_are_not_kept_from_any_field(b, tmp_path, call):
    if "output" not in call:
        b.fix(output=BAD, exit_code=0)
    said = b.fix(**call)
    assert not any(b"efgh5678" in x for x in snapshot(tmp_path).values()) and SECRET not in said
    assert "비밀값처럼 보이는" in log(tmp_path)


def test_a_secret_in_the_names_is_refused(b, tmp_path):
    b.fix(output=BAD, exit_code=0)
    before = snapshot(tmp_path)
    with pytest.raises(ToolError, match="비밀값"):
        b.fix(**WHY, code=FIXED, uses={f"API_TOKEN={SECRET}": "recipe-tool"})
    assert snapshot(tmp_path) == before
    assert "1/3" in b.fix(**WHY, code=FIXED, uses={"auth-token": "recipe-tool"})  # 이름이 token 인 꾸러미는 비밀값이 아니다


def test_an_example_without_the_expected_result_is_told_so(b, tmp_path):
    with pytest.raises(ToolError, match="expect"):
        b.setup([PACK], folder="second", example={k: v for k, v in EXAMPLE.items() if k != "expect"})
    assert not (tmp_path / "second").exists()
