"""볼 곳 추가의 바뀐 범위안 (M03, FR-050·051). 앞 범위안의 항목은 그대로 두고 더한 줄만 붙인 새 판을 만든다."""
from pydantic import BaseModel

from ...db import Db, now
from ...integrations import llm
from . import service
from . import slots as slot_list
from .draft import STAGE_OF, Draft, clean_link

INSTRUCTION = """사용자가 조사에 더 넣고 싶은 곳을 targets 에 적었다. 하나마다 어느 자리(slots)의 것인지 정하고 한 줄씩 적는다.
- n 은 targets 의 차례(0부터), slot_id 는 slots 가운데 하나.
- site_name 은 그곳의 이름, look_for 는 거기서 볼 내용, reason 은 더하는 까닭, plain_note 는 모르는 사람을 위한 쉬운 말 풀이.
- link_url 은 targets 에 주소가 있거나 확실히 아는 때만 적고, 모르면 빈 글로 둔다. 새로운 곳을 지어내지 않는다."""


class Place(BaseModel):
    n: int
    slot_id: int
    site_name: str
    link_url: str
    look_for: str
    reason: str
    plain_note: str


class Reply(BaseModel):
    places: list[Place]


def places(targets: list[str], slots: list[dict], inputs: dict[str, str]) -> list[dict]:
    """더할 항목들. DB 트랜잭션 밖에서 부른다. 적어 준 것마다 꼭 하나씩 나온다."""
    asked = {"targets": targets, "slots": [{**s, "slot_name": slot_list.told(s["slot_id"], s["slot_name"])} for s in slots], "inputs": inputs}
    said = {p.n: p for p in llm.provider().ask("extra_places", INSTRUCTION, asked, Reply).data.places}
    known, made = {s["slot_id"] for s in slots}, []
    for n, target in enumerate(targets):
        p = said.get(n)
        # "라이브러리·도구: …" 처럼 자리 이름으로 시작하면 그 자리다(셋업의 [이 자리를 더 찾아보기])
        said_slot = next((s["slot_id"] for s in slots if target.startswith(f"{s['slot_name']}:")), None)
        slot_id = said_slot or (p.slot_id if p and p.slot_id in known else 10)  # 비슷한 서비스·선례
        link = clean_link(target) or (clean_link(p.link_url) if p else None)
        made.append({"slot_id": slot_id, "flow_stage": STAGE_OF.get(slot_id, "method"), "included": True,
                     "site_name": ((p and p.site_name.strip()) or target)[:300], "link_url": link,
                     "look_for": ((p and p.look_for.strip()) or target)[:1000],
                     "reason": ((p and p.reason.strip()) or "사용자가 더함")[:1000],
                     "plain_note": ((p and p.plain_note.strip()) or None) and p.plain_note.strip()[:1000],
                     "is_guess": link is None})
    return made


def propose(db: Db, base: dict, added: list[dict], user_id: int) -> dict:
    """바뀐 범위안의 초안. 앞 판은 확인할 때까지 고정된 채다."""
    draft = Draft(service.aliases(base), base["stop_criterion"],
                  service.last_revision(db, base["scope_id"])["confidence"], "", service.items(db, base["scope_id"]) + added)
    service.start(db, base["case_id"], draft, base=base, edited_by=user_id)
    return service.current(db, base["case_id"])


def cancel(db: Db, scope: dict, user_id: int) -> None:
    """초안을 지우지 않고 취소로 적는다. 뷰가 빼고 보아 앞의 고정 판이 다시 지금 판이 된다."""
    db.insert("scope_cancel", scope_id=scope["scope_id"], cancelled_by=user_id, cancelled_at=now())
