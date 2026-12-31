"""로그인 없이 둘러보기: 시연 자료를 보기만 한다.

쿠키에는 끝나는 시각과 서명만 있다. 계정도 DB 줄도 만들지 않아, 로그인 전에 눌러도 쌓이는 것이 없다.
막는 자리는 셋이다. 화면은 단추를 잠글 뿐이고 여기에 기대지 않는다.
    guard      SCREENS 에 든 읽기만 통과(나머지는 모두 403). 주소의 조사·셋업·조직 번호가 시연 것이 아니면 404
    own_case   다른 번호(후보·개념·체험)로 와도 그 조사 건이 시연 것인지 본다
    조작       목록을 내는 조작은 only_examples 로 시연 자료만 남긴다
"""
import hashlib
import hmac
import re
import secrets
import time

from .. import settings
from ..db import Db

COOKIE = "__Host-fogmap_tour"
LIFETIME_S = 3600  # 근거 자료 없는 시작값 [추론]. 끝나면 다시 누르면 된다
USER, ORG = 900000001, 900000001  # 시연 자료의 주인과 조직(db/seed/0004_demo.sql·0006_demo_rest.sql)
ONLY_LOOK = "둘러보기에서는 볼 수만 있습니다. 로그인하면 할 수 있습니다"

# 둘러보기에 여는 읽기 전부. 계약의 x-tour 와 같아야 한다(tests/contract/test_tour.py).
# 계정·토큰·승인·알림·감사 기록·설정값·사용량과 내려받기는 넣지 않는다
SCREENS = (
    "/me", "/env-card", "/gates/{gate_id}",
    "/cases", "/cases/{case_id}", "/cases/{case_id}/scope", "/cases/{case_id}/questions", "/cases/{case_id}/known",
    "/cases/{case_id}/shelf", "/cases/{case_id}/flow", "/cases/{case_id}/proof", "/cases/{case_id}/split", "/candidates/{candidate_id}/trace",
    "/cases/{case_id}/concepts", "/concepts/{concept_id}", "/cases/{case_id}/method-template", "/cases/{case_id}/methods",
    "/setups/{setup_id}", "/trials/{trial_id}", "/orgs/{org_id}/overlay", "/ops/versions", "/ops/releases",
)
_OPEN = [re.compile(re.sub(r"\{(\w+)\}", lambda m: f"(?P<{m[1]}>" + (r"G[1-9])" if m[1] == "gate_id" else r"[0-9]{1,18})"), p)) for p in SCREENS]


def is_example(number: int | None) -> bool:
    """시연 자료의 번호. 새로 만든 조사·셋업·조직·판은 1 부터라 여기에 들지 않는다(db/seed/0009_demo_numbers.sql)."""
    return number is not None and 900000000 < number < 910000000


def allows(method: str, path: str) -> dict[str, str] | None:
    """열린 읽기면 주소의 번호들, 아니면 None. path 는 /api/v1 을 뗀 것."""
    if method != "GET":
        return None
    return next((m.groupdict() for p in _OPEN if (m := p.fullmatch(path))), None)


def _on() -> bool:
    return settings.load().tour.lower() not in ("off", "0", "false", "no")


def is_open(db: Db) -> bool:
    """설정이 켜져 있고 시연 자료가 들어 있는가."""
    return _on() and db.scalar("SELECT COUNT(*) FROM research_case WHERE owner_user_id = %s AND case_id > 900000000", USER) > 0


def _sign(text: str) -> str:
    key = settings.load().session_secret
    # 로그인 세션의 해시와 같은 비밀값을 쓰므로 앞말로 가른다
    return hmac.new(key.encode(), f"tour:{text}".encode(), hashlib.sha256).hexdigest()


def issue() -> str:
    text = f"{int(time.time()) + LIFETIME_S}.{secrets.token_hex(8)}"
    return f"{text}.{_sign(text)}"


def valid(raw: str | None) -> bool:
    if not raw or not _on() or not settings.load().session_secret:
        return False
    text, _, sign = raw.rpartition(".")
    until = text.partition(".")[0]
    return hmac.compare_digest(_sign(text).encode(), sign.encode()) and until.isdecimal() and int(until) > time.time()


def org_is_clean(db: Db) -> bool:
    """시연 조직에 진짜 계정이나 조사가 섞이면 그 조직은 둘러보기에서 닫는다."""
    people = db.all("SELECT user_id AS n FROM org_member WHERE org_id = %s", ORG)
    cases = db.all("SELECT case_id AS n FROM research_case WHERE org_id = %s", ORG)
    return bool(people) and all(is_example(r["n"]) for r in [*people, *cases])


def me(db: Db) -> dict:
    orgs = db.all("SELECT m.org_id, o.org_name, m.member_role FROM org_member m JOIN organization o ON o.org_id = m.org_id "
                  "WHERE m.user_id = %s AND m.org_id = %s", USER, ORG) if org_is_clean(db) else []
    # 운영 화면도 보여 주려고 운영자로 적는다. 할 수 있는 일은 SCREENS 가 정한다
    return {"user_id": USER, "display_name": "둘러보기", "user_role": "operator", "orgs": orgs, "tour": True}


def only_examples(rows: list[dict], key: str) -> list[dict]:
    return [r for r in rows if is_example(r[key])]


def versions(found: dict) -> dict:
    """운영 화면의 판 목록에서 시연 판만. 배포 상태와 진짜 판의 알림은 뺀다."""
    key = "engine_version_id"
    return {"current": {k: v if v and is_example(v[key]) else None for k, v in found["current"].items()},
            "versions": only_examples(found["versions"], key), "deploying": None,
            "notifications": only_examples(found["notifications"], key)}
