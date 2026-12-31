"""내 도구(환경 카드)를 기존 저장소에서 읽어 채우기 (M10, 점검 26번, 의도 4절). 채울 값만 돌려주고 저장은 사람이 한다."""
from ...api.errors import Conflict, Invalid
from ...integrations.sources import Blocked, asked, depfiles


def suggest(url: str | None, picked: list[tuple[str, str]]) -> dict:
    """깃허브 공개 저장소 주소나, 사람이 고른 의존성 파일들에서. 파일의 글은 남기지 않는다."""
    files = [(name.replace("\\", "/").rpartition("/")[2], text) for name, text in picked]
    if url:
        try:
            found = depfiles.fetch(asked.ready(), url.strip().split("?")[0].split("#")[0])
        except Blocked as e:
            raise Conflict(f"저장소를 열지 못했습니다: {e.reason}. 프로젝트 폴더를 골라 주세요.") from None
        if found is None:
            raise Invalid({"body.url": "not_a_repository"}, "깃허브 공개 저장소의 첫 화면 주소만 읽을 수 있습니다. 그 밖에는 프로젝트 폴더를 골라 주세요.")
        files = list(found.items())
    used = depfiles.parse(files)
    return {"language": _line(used.languages, 100), "framework": _line(used.frameworks, 200),
            "dependencies": _line(used.packages, 2000), "read": used.read, "broken": used.broken}


def _line(names: list[str], limit: int) -> str | None:
    """칸에 들어가는 만큼만. 이름 가운데를 자르지 않는다."""
    out = ""
    for name in names:
        longer = f"{out}, {name}" if out else name
        if len(longer) > limit:
            break
        out = longer
    return out or None
