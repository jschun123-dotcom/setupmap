"""셋업 폴더를 열면 쓰던 AI가 저절로 읽는 파일 (M10, 이슈 #581, 결정 147). 글과 연결 설정의 꼴은 쓰던 AI 쪽의 셋업과 같은 함수(엔진의 agent_files)가 정한다.

셋업은 남에게 건네기 쉬운 묶음이라 구상은 넣지 않는다(결정 087의 문서와 같은 약속).
웹의 조사는 고른 것이 MCP 서버인지, 무엇으로 띄우는지를 남기지 않아 연결 설정을 만들지 않는다. 이름으로 짐작하지 않는다.
"""
from ...integrations import engine_home
from .example import FILE, Example

AT = {"pypi": "==", "npm": "@"}
SHOW = "docker compose run --rm python python /opt/fogmap/install.py show"
RUN = {"pypi": "python", "npm": "node"}


def files(setup: dict, parts: list[dict], first: Example | None, screen: bool, reasons: str) -> dict[str, str]:
    """parts: 안내 글에 넣는 부품들, screen: 도커로 켜는 화면이 있나. 이미지의 엔진이 이 파일을 모르는 판뿐이면 빈 것."""
    engine = engine_home.newest("agent_files")
    if engine is None:
        return {}
    rows = []
    for p in parts:
        package = p["package"] if p["package"] and p["package"]["registry"] in AT else None
        rows.append({"place": p["slot_name"], "name": p["cand_name"], "use": None,
                     "version": package and f"{package['name']}{AT[package['registry']]}{package['version']}"})
    commands = (["docker compose up"] if screen else []) + (["python fetch.py"] if any((p.get("fetch") or {}).get("ok") for p in parts) else [])
    if first:
        expect = ", ".join(f"`{e.key}` {e.min:g} ~ {e.max:g}" for e in first.expect)
        check = {"command": f"docker compose run --rm python {RUN[first.registry]} {FILE[first.registry]}", "expect": f"첫 작업 예제. 마지막 줄의 결과가 이 범위면 맞음: {expect}."}
    elif screen:
        check = {"command": SHOW, "expect": "위의 고른 것이 판까지 보이면 맞음."}
    else:
        check = {"why": "저절로 깔 꾸러미가 없음"}
    return engine.build(f"안개지도 셋업 {setup['version_no']}판", [], rows, commands, check, reasons=reasons, guide="README.md")


def lines(made: dict[str, str]) -> list[str]:
    """안내 글에 넣는 절."""
    return engine_home.newest("agent_files").guide_lines(purpose=False) if made else []
