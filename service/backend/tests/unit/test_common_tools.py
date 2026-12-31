"""여럿이 함께 쓰는 꾸러미 고르기 (결정 074의 6, 결정 072 끝의 남은 문제)."""
import pytest

from fogmap_web.modules.m08_shelf import common_tools

HOME = "https://github.com/demo/"


def pick(repos, purpose=""):
    """repos: {이름: (목적과 맞는 정도, 적은 꾸러미들)}"""
    lists = {HOME + n: {f"pypi:{p}": "requirements.txt" for p in packages.split()} for n, (_, packages) in repos.items()}
    return [name for name, _ in common_tools.ranked(lists, {HOME + n: near for n, (near, _) in repos.items()}, purpose)]


SKELETON = "fastapi uvicorn httpx alembic sqlalchemy email-validator"


@pytest.mark.parametrize("purpose, want", [
    ("태양 폭발 예보 모델", []), ("태양 폭발 인사이트 모음", []), ("코드 저장소에서 태양 폭발 찾기", []),
    ("태양 폭발 예보 대시보드", ["fastapi", "httpx", "uvicorn"]), ("solar flare Dashboard", ["fastapi", "httpx", "uvicorn"]),
    ("기록을 저장하고 견주는 도구", []),  # 웹이나 화면을 말하지 않으면 DB 뼈대도 없다
    ("회원이 로그인하는 태양 폭발 웹", SKELETON.split())])
def test_web_and_store_skeletons_come_only_when_asked_and_last(purpose, want):
    got = pick({"a": (3, f"scikit-learn numpy {SKELETON}"), "b": (3, f"scikit-learn numpy {SKELETON}")}, purpose)
    assert got[:2] == ["scikit-learn", "numpy"] and set(got[2:]) == set(want)


def test_what_the_layers_lack_comes_first():
    """numpy 는 셋이 쓰지만 범용 층에, astropy 는 우주 층에 이미 있다."""
    assert pick({"a": (2, "numpy astropy sunpy"), "b": (2, "numpy astropy sunpy"), "c": (2, "numpy")}) == ["sunpy", "numpy", "astropy"]


def test_projects_nearer_to_the_purpose_weigh_more():
    repos = {"near": (4, "good-kit"), "half": (2, "good-kit fair-kit"), "also": (2, "fair-kit far-kit"), "far": (1, "far-kit"), "off": (0, "off-kit"), "off2": (0, "off-kit")}
    assert pick(repos) == ["good-kit", "fair-kit"]  # 1.5, 1.0. far-kit 은 0.75, off-kit 은 목적과 상관없는 곳만


def test_one_project_is_never_enough():
    assert pick({"a": (5, "only-here numpy"), "b": (5, "numpy")}) == ["numpy"]


def test_a_tie_is_not_cut_by_the_alphabet():
    """앞선 판은 같은 수면 이름 차례로 여덟을 잘라 alembic 이 들고 scikit-learn 이 빠졌다(태양 폭발 조사)."""
    many = " ".join(f"a{n}-kit" for n in range(common_tools.MOST))
    got = pick({"a": (3, f"{many} z-kit"), "b": (1, many), "c": (3, "z-kit")})
    assert got[0] == "z-kit" and len(got) == common_tools.MOST
