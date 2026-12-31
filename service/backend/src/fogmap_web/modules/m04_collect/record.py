"""후보를 적는 유일한 자리 (M04, FR-029·031)."""
import hashlib
import re
from typing import Literal
from urllib.parse import unquote

from ...db import Db, now
from ...integrations.sources import shut
from ...redact import bare_url, names_only

Origin = Literal["search", "model_memory", "other_tool", "reopen"]
_REPO = re.compile(r"https?://(?:www\.)?(?:github\.com|gitlab\.com)/[^/\s]+/([^/?#\s]+)", re.I)
_PACKAGE = re.compile(r"https?://(?:www\.)?(?:pypi\.org/project|npmjs\.com/package)/((?:@[^/\s]+/)?[^/?#\s]+)", re.I)

_HUB = re.compile(r"https?://huggingface\.co/(?:datasets/)?[^/\s]+/([^/?#\s]+)", re.I)


def _own_page(url: str | None) -> re.Match | None:
    return _REPO.match(url or "") or _PACKAGE.match(url or "") or _HUB.match(url or "")


def shown_name(name: str, url: str | None) -> str:
    """적어 둘 이름. 저장소와 꾸러미의 주소에 그대로 있는 이름은 값처럼 보여도 이름이다. 그 밖은 분명한 값만 지운다."""
    return name if _own_page(url) and name.strip().lower() in unquote(url).lower() else names_only(name, clear=True)


def item_key(name: str, url: str | None = None) -> str:
    """같은 것인지 견주는 열쇠. 저장소·꾸러미·모델·자료는 주소의 이름, 그 밖은 이름. 기호와 대소문자는 보지 않는다."""
    m = _own_page(url)
    text = m[1].removesuffix(".git") if m else names_only(name, clear=True)  # 열쇠에도 비밀값이 남지 않게(결정 132)
    key = " ".join(re.sub(r"[\W_]+", " ", text.lower()).split()) or text.strip().lower()
    if not m and url and text != name:  # 값만 다르던 이름은 지우면 같아진다. 다른 쪽이면 다른 후보로 남게 주소를 섞는다
        return f"{key[:283]} {hashlib.sha256((bare_url(url) or '').encode()).hexdigest()[:16]}"
    return key[:300]


def is_shut(name: str, url: str | None = None) -> bool:
    """언어 모델이 기억으로 댄 것이 평가에서 막은 곳인가. 주소가 있으면 주소로, 없으면 막은 저장소나 꾸러미와 이름이 같은지로."""
    return shut.shut(url) if url else item_key(name) in {item_key("", f"https://{e}") for e, _ in shut.entries()} - {""}


def add(db: Db, case_id: int, scope_id: int, slot_id: int, name: str, key: str, *, origin: Origin = "search",
        generality: str = "general", url: str | None = None) -> tuple[int, bool]:
    """(후보 번호, 새로 만들었나). 같은 조사 건에 같은 열쇠가 있으면 그 후보."""
    found = db.scalar("SELECT candidate_id FROM candidate WHERE case_id = %s AND item_key = %s ORDER BY candidate_id "
                      "LIMIT 1", case_id, key)
    if found is not None:
        return found, False
    candidate_id = db.next_id("candidate")
    db.insert("candidate", candidate_id=candidate_id, case_id=case_id, slot_id=slot_id, first_scope_id=scope_id,
              cand_name=shown_name(name, url)[:300], origin=origin, generality=generality, item_key=key, created_at=now())
    return candidate_id, True
