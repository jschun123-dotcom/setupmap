"""분야마다 미리 확인해 둔 볼 곳 (M03, FR-015, 결정 010·016·039·069). 처음 쓰는 사람도 좋은 출발점을 얻게 한다.

목록은 엔진에만 있다: 범용과 우주는 fogmap/places.py, 교통·자연어 처리·의료 영상·생명과학·무역은 fogmap/places_fields.py.
쓰던 AI 안의 도구와 웹이 같은 것을 본다. 고칠 때는 그 파일을 고친다.
종류에 따라 찾는 자리(20~23)의 곳만 여기에 있다. 쓰던 AI 안의 도구에는 아직 없는 자리다(결정 138). 그쪽에 생기면 함께 옮긴다.
목록이 든 엔진 판이 이미지에 하나도 없으면 비어 있다. 조사는 이 목록 없이도 된다.
"""
import logging

from ...db import Db
from ...integrations import engine_home
from . import slots

log = logging.getLogger(__name__)
READY = 2  # 자리 하나를 더할 때 넣는 볼 곳의 수
# 2026-12-27 에 조사와 같은 예절(polite.Fetcher)로 열리는 것을 확인함. 꼴은 엔진의 GENERAL 과 같다. 종류를 고쳐 자리를 더할 때는 앞의 둘을 넣는다(service.follow_kinds)
FOR_KINDS = (
    (20, "VS Code 확장 API", "https://code.visualstudio.com/api", "편집기에 붙는 부품이 할 수 있는 일과 맞는 판", "편집기에 끼우는 것을 만드는 일"),
    (20, "크롬 확장 프로그램 안내", "https://developer.chrome.com/docs/extensions", "브라우저에 붙는 부품이 할 수 있는 일과 맞는 판", "브라우저에 끼우는 것을 만드는 일"),
    (20, "IntelliJ 플러그인 안내", "https://plugins.jetbrains.com/docs/intellij/welcome.html", "개발 도구에 붙는 부품과 맞는 판", "개발 도구에 끼우는 것을 만드는 일"),
    (20, "Open VSX", "https://open-vsx.org/", "이미 있는 편집기 부품과 그것이 붙는 편집기", "비슷한 부품이 어디에 붙는지 볼 때"),
    (21, "MCP 서버를 붙이는 법", "https://modelcontextprotocol.io/docs/develop/connect-local-servers", "설정 파일에 적는 열쇠의 이름과 켜는 차례", "AI 도구에 끼우는 것을 만드는 일"),
    (21, "파이썬 진입점 규격", "https://packaging.python.org/en/latest/specifications/entry-points/", "깔면 명령이나 플러그인으로 잡히게 적는 법", "파이썬으로 명령이나 플러그인을 만드는 일"),
    (21, "VS Code 확장 선언 파일", "https://code.visualstudio.com/api/references/extension-manifest", "선언 파일에 적는 열쇠의 이름", "편집기에 끼우는 것을 만드는 일"),
    (21, "npm package.json", "https://docs.npmjs.com/cli/v11/configuring-npm/package-json", "깔면 명령으로 잡히게 적는 칸", "자바스크립트로 명령이나 부품을 만드는 일"),
    (22, "MCP 규격", "https://modelcontextprotocol.io/specification/latest", "AI 도구와 말을 주고받는 통로와 약속", "AI 도구에 끼우는 것을 만드는 일"),
    (22, "JSON-RPC 2.0 규격", "https://www.jsonrpc.org/specification", "물음과 답을 주고받는 간단한 약속", "두 프로그램이 서로 부르는 일"),
    (22, "언어 서버 규약", "https://microsoft.github.io/language-server-protocol/", "편집기와 도구가 말을 주고받는 약속", "편집기에 코드 도움을 주는 일"),
    (22, "MDN 웹소켓 안내", "https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API", "이어 둔 채 주고받는 통로", "끊지 않고 소식을 주고받는 일"),
    (23, "명령줄 도구 지침", "https://clig.dev/", "명령, 하위 명령, 선택지, 도움말을 정하는 법", "사람이 치는 명령을 만드는 일"),
    (23, "POSIX 명령 약속", "https://pubs.opengroup.org/onlinepubs/9799919799/basedefs/V1_chap12.html", "선택지와 인자를 적는 표준 약속", "여러 운영체제에서 쓰는 명령을 만드는 일"),
    (23, "파이썬 argparse", "https://docs.python.org/3/library/argparse.html", "하위 명령과 선택지를 읽는 법", "파이썬으로 명령을 만드는 일"),
)


def pickable() -> frozenset[str]:
    """그곳 자체가 고를 자료나 도구인 주소."""
    found = [engine_home.newest(name) for name in ("places", "places_fields")]
    return frozenset().union(*(listed.PICKABLE for listed in found if listed))


def general(slot_ids: set[int] | None = None) -> list[dict]:
    """어느 프로젝트에나 볼 만한 곳. 나눠 물을 때 자리마다 먼저 깔아 둔다. slot_ids 를 비우면 모든 자리."""
    places = engine_home.newest("places")
    return _rows((*(places.GENERAL if places else ()), *FOR_KINDS), slot_ids)


def for_kind_slot(slot_id: int) -> list[dict]:
    """초안을 다시 만들지 않고 종류의 자리 하나를 더할 때 넣는 볼 곳."""
    return _rows(FOR_KINDS, {slot_id})[:READY]


def _rows(places: tuple, slot_ids: set[int] | None) -> list[dict]:
    """fits: 어떤 목적에 맞는 곳인지. 이 칸이 생기기 전의 엔진 판에는 없다.
    목록의 자리 번호는 엔진 판의 것이라 이 조사가 쓰는 자리로 옮겨 읽는다."""
    rows = [{"slot_id": n if slot_ids is None else slots.home(n, slot_ids), "site_name": name, "link_url": url, "look_for": look,
             "fits": fits[0] if fits else ""} for n, name, url, look, *fits in places]
    return [r for r in rows if slot_ids is None or r["slot_id"] in slot_ids]


def layers_for(db: Db, case_id: int) -> frozenset[str]:
    """그 조사가 속한 분야의 셋업 층 이름(layers/domains). 분야를 가리는 말은 볼 곳 목록의 것을 함께 쓴다."""
    said = {r["field"]: r["value"] for r in db.all("SELECT field, value FROM case_input WHERE case_id = %s", case_id)}
    return frozenset({"space"}) if is_space(said) else frozenset()


def is_space(inputs: dict[str, str]) -> bool:
    """우주 이야기인가. matching 은 다른 분야의 볼 곳도 돌려주므로 이것으로 가른다."""
    return bool(_space(_said(inputs)))


def _said(inputs: dict[str, str]) -> str:
    return " ".join(v for k, v in inputs.items() if k != "cannot")


def matching(inputs: dict[str, str], slot_ids: set[int] | None = None) -> list[dict]:
    """구상에 그 분야 말이 있으면 자리마다의 볼 곳, 목적에 맞는 것부터. 아니면 빈 목록. 두 분야에 걸치면 둘 다.
    작은 모델은 이 차례로 보고 고르고, 모델이 고르지 못한 자리는 앞의 것으로 메운다(draft_split.py)."""
    said, fields = _said(inputs), engine_home.newest("places_fields")  # 이 파일이 생기기 전의 엔진 판만 있으면 우주만
    return _space(said, slot_ids) + (_rows(tuple(p for p, _ in fields.matching(said)), slot_ids) if fields else [])


def _space(said: str, slot_ids: set[int] | None = None) -> list[dict]:
    listed = engine_home.newest("places")
    if listed is None:
        log.warning("미리 확인해 둔 볼 곳 없이 조사함: 목록이 든 엔진 판이 이미지에 없음(deploy/web/engines.txt)")
        return []
    if hasattr(listed, "about_space"):
        ours = listed.about_space(said)
    else:  # 이 함수가 생기기 전의 엔진 판만 이미지에 있을 때
        ours = any(w in said.lower() for w in listed.SPACE_WORDS)
    if not ours:
        return []
    # by_fit 이 생기기 전의 엔진 판만 이미지에 있으면 적어 둔 차례 그대로
    return _rows(listed.by_fit(said, listed.SPACE) if hasattr(listed, "by_fit") else listed.SPACE, slot_ids)
