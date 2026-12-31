"""맨 위의 두 칸 '이미 있는 비슷한 프로젝트'와 '무엇이 다른가' (M10, 결정 095). 셋업의 안내 글과 설계 파일의 반영지침이 같은 줄을 쓴다.

m08_shelf/alike.of_case 의 답만 글로 옮긴다. 다른 점은 언어 모델이 새로 쓴 말이 아니라, 읽은 파일과 이번에 고른 것을 견준 줄이다.
"""
import datetime
from collections.abc import Callable

from ..m08_shelf.load_rules import OLD_DAYS
from .handoff_text import DRAFT

HEAD, DIFFERENT = "## 이미 있는 비슷한 프로젝트", f"## 무엇이 다른가 ({DRAFT})"
UNKNOWN = "확인 못 함"
MOST = 8  # 한 줄에 늘어놓는 이름의 수
FEW = 4  # 다른 점 한 줄에 드는 이름의 수
NOTHING = {
    "none": "공개 저장소를 {searches}번 찾아보았으나 의도와 맞는 것을 하나도 찾지 못했습니다. 없다는 뜻은 아닙니다.",
    "refused": "찾아보았으나 사이트의 답을 받지 못했습니다. 비슷한 것이 있는지는 확인 못 함.",
    "skipped": "이 조사는 비슷한 프로젝트를 찾는 단계를 거치지 않았습니다. 있는지는 확인 못 함.",
    "erased": "보관 기한이 지나 지웠습니다."}


def lines(got: dict, escape: Callable[[str], str]) -> list[str]:
    def md(name: str) -> str:
        return escape(" ".join(name.split()))  # 남이 지은 이름의 줄바꿈이 제목이나 칸을 흉내 내지 못하게

    if got["state"] != "found":
        said = NOTHING[got["state"]].format(**got)
        if got["state"] == "none" and got["refused"]:
            said += f" 그 가운데 {got['refused']}번은 사이트의 답을 받지 못했습니다."
        return [HEAD, "", said, "", DIFFERENT, "", "견줄 프로젝트가 없어 초안을 쓰지 않았습니다.", ""]
    unread, projects = got["unread"], got["projects"]
    left = f"찾았지만 파일을 읽지 못한 {unread}곳은 수만 적습니다."
    if not projects:
        return [HEAD, "", f"{unread}곳을 찾았으나 파일을 하나도 읽지 못해 이름 없이 수만 적습니다. 무엇을 쓰는지는 확인 못 함.", "",
                DIFFERENT, "", "읽은 프로젝트가 없어 초안을 쓰지 않았습니다.", ""]
    out = [HEAD, "", f"새로 만들기 전에 먼저 볼 것 {len(projects)}곳입니다. 검색 낱말이 많이 겹친 차례이고, 같은 일을 하는지는 열어서 확인해야 합니다."
           + (f" {left}" if unread else ""), ""]
    for p in projects:
        hit = f"검색 낱말 {p['asked']}개 가운데 {p['hit']}개가 이름과 소개 글에 있음" if p["asked"] else UNKNOWN
        out += [f"- **{md(p['name'])}** <{p['url']}>{' (이번에 고름)' if p['picked'] else ''}",
                f"  - 의도와 겹치는 정도: {hit}",
                f"  - 쓴 것: {_names(p['used'], MOST, md) if p['used'] else '읽은 파일에서 알아본 것 없음'}",
                f"  - 라이선스: {_license(p['license'], md)}",
                f"  - 마지막으로 고친 때: {_pushed(p)}"]
    out += ["", DIFFERENT, "", "프로젝트마다 읽은 파일과 이번에 고른 것을 프로그램이 견준 초안입니다. 파일에 보이지 않는다고 쓰지 않는다는 뜻은 아닙니다. "
            f"이 글에서 바로 고치고, 고친 줄의 '({DRAFT})'은 지웁니다.", ""]
    out += [f"- **{md(p['name'])}**: {_different(p, md)} ({DRAFT})" for p in projects]
    return [*out, "- **내가 만들 것만의 점**: 아직 적지 않음. 위를 보고 사람이 적는 줄", ""]


def _names(names: list[str], most: int, md) -> str:
    return ", ".join(md(n) for n in names[:most]) + (f" 외 {len(names) - most}개" if len(names) > most else "")


def _license(said: str | None, md) -> str:
    if said is None:
        return UNKNOWN
    return f"{md(said)} (GitHub 이 알아본 이름)" if said else "GitHub 이 알아본 것 없음. 쓰기 전에 저장소에서 확인"


def _pushed(p: dict) -> str:
    kept = ". 보관 처리되어 더 고치지 않음" if p["archived"] else ""
    if p["pushed"] is None:
        return UNKNOWN + kept
    age = datetime.date.fromisoformat(p["seen_at"]) - datetime.date.fromisoformat(p["pushed"])
    return f"{p['pushed']} ({p['seen_at']}에 봄)" + (kept or (". 2년 넘게 고친 것 없음" if age.days > OLD_DAYS else ""))


def _different(p: dict, md) -> str:
    said = []
    if p["lacking"]:
        said.append(f"이번에 고른 {_names(p['lacking'], FEW, md)}: 읽은 파일에 보이지 않음")
    if p["shared"]:
        said.append(f"둘 다 쓰는 것: {_names(p['shared'], FEW, md)}")
    if p["extra"]:
        said.append(f"그쪽에만 보이는 것: {_names(p['extra'], FEW, md)}")
    return ". ".join(said) or "읽은 파일만으로는 견줄 것이 없음"
