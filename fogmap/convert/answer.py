"""답(found.md)의 표 읽기. 이름·종류·이유 칸이 있는 표의 줄만 답에 실린 것으로 본다(다른 표와 본문 글은 보지 않음)."""

import re

from ..mask import urls_in

KIND_SLOTS = (("데이터", "data"), ("방법", "method"), ("모델", "method"), ("도구", "tool"), ("평가", "metric"))
PLAIN_KINDS = {"데이터", "방법", "모델", "방법·모델", "도구", "평가지표"}
CELL = re.compile(r"(?<!\\)\|")
RULE = re.compile(r"^\|?[\s:|-]*-[\s:|-]*\|?$")
# 이유 칸 머리가 고르지 않은 까닭을 적는 칸이라고 분명히 말하나
EXCLUDED = re.compile(r"후보로만|미선정|미채택|탈락|기각|버린|안 고른|고르지 않은|후보에 (?:머물|그[쳤친])|제외(?!하지|되지)")
# 고른 까닭도 함께 담는 칸(선정 또는 제외 이유, 제외 여부 …): 그 줄이 어느 쪽인지 머리만으로는 모름
EITHER = re.compile(r"선정|선택|채택|고른|여부|또는")
PLACEHOLDER = re.compile(r"(?i)[\s\-–—―.·…?？/]*|없음|해당 ?없음|이유 ?없음|미정|미상|모름|n/?a|none|tbd")     # 이유가 아니라 빈 자리 표시
CHOSEN_AMONG = re.compile(r"후보 ?(중|가운데|에서).*(고른|선정|선택)")
LINK = re.compile(r"\[([^\]]+)\]\((?:[^()]|\([^()]*\))*\)")


def cells(line):
    return [c.strip().replace("\\|", "|") for c in CELL.split(line.strip().strip("|"))]


def plain(text):
    """링크는 글만, 굵게·코드 표시는 뗌."""
    return re.sub(r"\*\*|`", "", LINK.sub(r"\1", text)).strip()


def decision_of(reason_head, reason, section):
    """답의 표 한 줄이 고른 것인가: "picked", "excluded"(고르지 않은 까닭이 글로 있음), "unclear"(답에 분명하지 않음)."""
    if EXCLUDED.search(reason_head):
        return "excluded" if reason and not EITHER.search(EXCLUDED.sub("", reason_head)) else "unclear"
    if EXCLUDED.search(section) or ("후보" in reason_head and not CHOSEN_AMONG.search(reason_head)):
        return "unclear"
    return "picked"


def reason_text(text):
    """이유로 셀 글. '-', '없음' 같은 자리표시자는 빈 글로."""
    return "" if PLACEHOLDER.fullmatch(text.strip()) else text.strip()


def slot_of(kind):
    for word, slot in KIND_SLOTS:
        if kind.startswith(word):
            return slot
    return None


def read_answer(text):
    """[{"name", "kind", "plain_kind", "slot", "urls", "reason", "decision"}] (답에 나온 차례)."""
    lines, out, i, section = text.splitlines(), [], 0, ""
    while i + 1 < len(lines):
        if not (lines[i].lstrip().startswith("|") and RULE.match(lines[i + 1].strip())):
            section = lines[i] if lines[i].startswith("#") else section
            i += 1
            continue
        head = cells(lines[i])
        col = {}
        for n, h in enumerate(head):
            for key, word in (("name", "이름"), ("kind", "종류"), ("url", "출처"), ("reason", "이유")):
                if word in h:
                    col.setdefault(key, n)
        i += 2
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            row = cells(lines[i])
            i += 1
            if len(col) < 4 or len(row) < len(head):
                continue
            kind, reason = plain(row[col["kind"]]), reason_text(plain(row[col["reason"]]))
            out.append({"name": plain(row[col["name"]]), "kind": kind, "plain_kind": kind in PLAIN_KINDS, "slot": slot_of(kind),
                        "urls": urls_in(row[col["url"]]), "reason": reason,
                        "decision": decision_of(head[col["reason"]], reason, section)})
    return out
