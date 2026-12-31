"""모델이 아는 것을 '잘 알려진 것 / 확인 필요'로 나누는 규칙 (M03, 결정 063). 표는 docs/research/확인_필요_나누는_기준.md.

모델의 자신감은 보지 않는다. 모델이 붙인 kind·depends_on·unsure 는 '확인 필요'로 올리는 데만 쓰고, 내리는 데는 쓰지 않는다.
"""
import re
from typing import Literal

Kind = Literal["concept", "method", "tool", "data", "model", "service", "paper", "rule"]
Depends = Literal["version", "price", "terms", "support", "figure"]

SETUP_SLOTS = {4, 5, 6, 7, 8}  # 데이터·라이브러리·사전학습 모델·스킬·인프라: 고르면 셋업에 들어간다
SERVICE_SLOT, TERMS_SLOT = 10, 11

# 규칙 → 화면에 보이는 까닭. 위에서부터 보고 처음 걸린 것을 적는다
WHY = {
    "version": "버전은 자주 바뀜",
    "price": "가격과 무료 한도는 자주 바뀜",
    "terms": "약관·라이선스·법은 원문을 봐야 함",
    "support": "지원이 끝났거나 문을 닫았을 수 있음",
    "setup_tool": "셋업에 들어갈 수 있는 도구와 자료는 열어 본 쪽이 있어야 함",
    "niche": "이 분야만의 자료라 모델이 잘 모를 수 있음",
    "late": "틀려도 늦게 드러나는 것(논문, 숫자, 안전, 되돌릴 수 없는 일)",
    "unsure": "모델도 확실하지 않다고 함",
}
KNOWN_WHY = "널리 알려진 개념이고 확인 필요 규칙에 걸리지 않음"

_VERSION = re.compile(r"버전|최신|호환|\bv\d|\d+\.\d+|\bversion\b", re.I)
_PRICE = re.compile(r"가격|요금|무료|유료|비용|결제|구독|할당량|사용 한도|\d\s*(?:원|달러)|[$₩€]|\bpric|\bfree\b", re.I)
_TERMS = re.compile(r"약관|라이선스|라이센스|저작권|법률|법령|규제|허가|개인정보|licen[sc]e|copyright", re.I)
_SUPPORT = re.compile(r"지원 종료|지원이 끝|서비스 종료|단종|유지보수|deprecated|end of life|\bEOL\b", re.I)
_LATE = re.compile(r"의료|진단|치료|약물|감전|화재|안전|세금|투자|논문|et al", re.I)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")


def rule_of(name: str, note: str, *, slot_id: int, domain: bool, kind: Kind, depends_on: list[str] = (),
            unsure: bool = False, irreversible: bool = False) -> str | None:
    """걸린 규칙. None 이면 잘 알려진 것."""
    text = f"{name} {note}"
    hit = {
        "version": "version" in depends_on or _VERSION.search(text),
        "price": "price" in depends_on or _PRICE.search(text),
        "terms": "terms" in depends_on or kind == "rule" or slot_id == TERMS_SLOT or _TERMS.search(text),
        "support": "support" in depends_on or kind == "service" or slot_id == SERVICE_SLOT or _SUPPORT.search(text),
        "setup_tool": kind in ("tool", "data", "model") or slot_id in SETUP_SLOTS,
        "niche": domain,
        # 이름 속 숫자(F1 점수)는 흔해서 설명의 숫자와 연도만 본다
        "late": irreversible or "figure" in depends_on or kind == "paper" or _LATE.search(text) or _YEAR.search(name)
                or re.search(r"\d", note),
        "unsure": unsure,
    }
    return next((code for code in WHY if hit[code]), None)
