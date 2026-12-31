"""판이 함께 풀리는지 보는 검사의 계약(이슈 #295): 분명히 안 풀릴 때만 안 풀린다고 하고, 못 본 것은 못 봤다고 한다. 인터넷에 묻지 않는다."""
import subprocess

import pytest

from fogmap import resolve
from fogmap.resolve import together

NO = "  x No solution found when resolving dependencies:"
PINS = [("a", "3.0"), ("Big_Tool", "2.0"), ("c", "1.0")]


def fake(lines, python, seconds):
    """a 3.0 과 big-tool 2.0 만 부딪치고, big-tool 은 1.5 로 낮추면 된다. a 는 낮춰도 안 된다."""
    if "Big_Tool==2.0" in lines and any(x.startswith("a") for x in lines):
        return 1, "", NO
    return 0, "a==3.0\nbig-tool==1.5\nc==1.0\n", ""


def test_names_the_two_that_clash_and_the_version_that_fits():
    got = together(PINS, "3.12", fake)
    assert (got.state, got.clash, got.lower) == ("clash", [("a", "3.0"), ("Big_Tool", "2.0")], [("Big_Tool", "1.5")])
    assert "a 3.0, Big_Tool 2.0" in got.told and "Big_Tool 1.5" in got.told and "c 1.0" not in got.told


def test_fits_and_counts_what_comes_along():
    got = together([("a", "3.0"), ("c", "1.0")], None, fake)
    assert got.state == "ok" and "3개" in got.told and "깔아 보지는 않음" in got.told


@pytest.mark.parametrize("answer", [None, (2, "", "error sending request"), (124, "", "시간 넘음"), (1, "", NO + " because building source distributions is disabled")])
def test_what_was_not_seen_is_not_called_a_clash(answer):
    got = together(PINS, "3.12", lambda *a: answer)
    assert got.state == "unseen" and "못 봄" in got.told and got.clash == []


BUILD = NO + " because building source distributions is disabled"


@pytest.mark.parametrize("why, uv, pins", [
    ("uv 가 없음", lambda *a: None, PINS), ("시간 넘음", lambda *a: (124, "", "시간 넘음"), PINS),
    ("uv 가 답하지 못함", lambda *a: (2, "", "error sending request"), PINS), ("짓지 않고는", lambda *a: (1, "", BUILD), PINS),
    ("설치 파일이 없는", lambda *a: (1, "", BUILD + "\nWheels are required for `a`"), PINS), ("꼴이 다름", None, [("-r", "1.0")])])
def test_every_unseen_answer_says_what_it_was_looking_for(monkeypatch, why, uv, pins):
    monkeypatch.setattr(resolve.platform, "system", lambda: "Darwin")
    known, unknown = together(pins, "3.12", uv, mine=True), together(pins, None, uv)
    assert known.state == unknown.state == "unseen" and why in known.told and why in unknown.told
    assert "이 PC 의 파이썬 3.12, 맥 기준" in known.told
    assert ", 맥 기준" in unknown.told and "사용자의 파이썬 판은 모름" in unknown.told and "이 PC" not in unknown.told


def test_out_of_time_before_asking_also_says_the_basis():
    ticks = iter([0, 1000])
    got = together(PINS, "3.12", lambda *a: pytest.fail("uv 를 부름"), clock=lambda: next(ticks))
    assert got.state == "unseen" and "시간 넘음" in got.told and "파이썬 3.12" in got.told


NO_WHEEL = NO + """
  Because sep==1.4.1 has no usable wheels and you require sep==1.4.1, we can conclude that your requirements are unsatisfiable.

hint: Wheels are required for `sep` because building from source is disabled for all packages (i.e., with `--no-build`)"""


def only_old(lines, python, seconds):
    """sep 은 3.14 용 설치 파일이 없다. 글은 uv 0.13.7 이 실제로 낸 것."""
    return (1, "", NO_WHEEL) if python == "3.14" else (0, "sep==1.4.1\nnumpy==2.4.0\n", "")


def test_the_same_packages_differ_between_pythons():
    old, new = (together([("sep", "1.4.1")], v, only_old, mine=True) for v in ("3.12", "3.14"))
    assert old.state == "ok" and "이 PC 의 파이썬 3.12" in old.told
    assert new.state == "unseen" and new.clash == [] and "이 PC 의 파이썬 3.14" in new.told
    assert "설치 파일이 없는 꾸러미: sep." in new.told and "py -3.13 -m venv .venv" in new.told


def test_no_python_is_recommended_when_none_was_seen_to_work():
    got = together([("sep", "1.4.1")], "3.14", lambda *a: (1, "", NO_WHEEL))
    assert got.state == "unseen" and "sep" in got.told and "찾지 못함" in got.told and "venv" not in got.told


@pytest.mark.parametrize("uv", [only_old, fake, lambda *a: (1, "", NO)])
def test_says_this_pc_only_when_its_python_was_given(uv):
    assert "이 PC" in together(PINS, "3.12", uv, mine=True).told
    assert "이 PC" not in together(PINS, "3.12", uv).told
    asked = []
    said = together(PINS, None, lambda lines, python, s: asked.append(python) or uv(lines, python, s), mine=True).told
    assert "이 PC" not in said and "사용자의 파이썬 판은 모름" in said and f"파이썬 {asked[0]}," in said


def test_nothing_to_look_at_and_strange_names_do_not_reach_uv():
    def never(*a):
        pytest.fail("uv 를 부름")
    assert together([], None, never).state == "ok"
    assert together([("--index-url=http://x", "1")], None, never).state == together([("a", "1\n-r x")], None, never).state == "unseen"


def test_stops_asking_when_time_is_up():
    now = iter(range(0, 10_000, 50))
    asked = []
    got = together(PINS, None, lambda lines, *a: asked.append(lines) or (1, "", NO), clock=lambda: next(now))
    assert got.state == "clash" and len(asked) == 1


def test_only_looks_never_installs_and_never_runs_a_planted_uv(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: ran.append((cmd, kw)) or subprocess.CompletedProcess(cmd, 0, "a==1\n", ""))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("UV_INDEX_URL", "https://other.test")
    for where in (None, "uv.exe", str(tmp_path / "uv.exe")):
        monkeypatch.setattr(resolve.shutil, "which", lambda _, w=where: w)
        assert resolve.run_uv(["a==1"], None, 5) is None and ran == []
    monkeypatch.setattr(resolve.shutil, "which", lambda _: str(tmp_path.parent / "bin" / "uv"))
    resolve.run_uv(["a==1"], "3.12", 5)
    [(cmd, kw)] = ran
    assert cmd[1:3] == ["pip", "compile"] and {"--no-build", "--no-config", "--no-python-downloads"} <= set(cmd) and "UV_INDEX_URL" not in kw["env"]
    assert kw["cwd"] != str(tmp_path) and kw["input"] == "a==1\n"
