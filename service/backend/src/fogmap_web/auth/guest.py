"""공개 체험 계정이 바꿀 수 있는 것 (결정 073). 읽기는 보통 사용자와 같고, 바꾸기는 여기 적은 것만 열린다.

막힌 것: 셋업 체험, 에이전트 토큰, 조직 서가, 지도 링크(토큰이 있어야 만든다), 학습 동의, 환경 카드. 새 조작을 만들면 처음에는 막혀 있다.
계약의 x-guest: false 와 같아야 한다(tests/contract/test_guest.py).
"""
import re

REFUSED = "체험 계정에서는 할 수 없습니다. 여럿이 함께 쓰는 계정이라 막아 두었습니다"
WRITES = (
    ("POST", "/auth/logout"), ("POST", "/cases"), ("POST", "/project-types/guess"), ("PUT", "/cases/{case_id}/inputs/{field}"),
    ("PUT", "/cases/{case_id}/level"), ("PUT", "/cases/{case_id}/project-types"), ("POST", "/cases/{case_id}/clarify/{question_id}"), ("PATCH", "/cases/{case_id}/scope"), ("POST", "/cases/{case_id}/scope/approve"),
    ("POST", "/cases/{case_id}/extra-scope"), ("POST", "/cases/{case_id}/extra-scope/approve"), ("POST", "/cases/{case_id}/extra-scope/cancel"),
    ("POST", "/cases/{case_id}/known/check"), ("POST", "/candidates/{candidate_id}/fetch-more"), ("POST", "/unseen/{event_id}/recrawl-request"),
    ("POST", "/cases/{case_id}/questions/{candidate_id}"), ("POST", "/cases/{case_id}/samples/{candidate_id}"),
    ("PUT", "/cases/{case_id}/selection"), ("POST", "/cases/{case_id}/selection/confirm"), ("PUT", "/cases/{case_id}/methods"),
    ("POST", "/concepts/{concept_id}/attempts"), ("PUT", "/concepts/{concept_id}/level"),
    ("POST", "/cases/{case_id}/setups"), ("PATCH", "/setups/{setup_id}"), ("POST", "/setups/{setup_id}/download"),
    ("POST", "/setups/{setup_id}/proposals/{proposal_id}/accept"),
)
_OPEN = [(m, re.compile(re.sub(r"\{\w+\}", "[^/]+", p))) for m, p in WRITES]


def allows(method: str, path: str) -> bool:
    """path 는 /api/v1 을 뗀 것."""
    return method in ("GET", "HEAD", "OPTIONS") or any(m == method and p.fullmatch(path) for m, p in _OPEN)
