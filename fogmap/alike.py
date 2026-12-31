"""맨 위의 두 칸 '이미 있는 비슷한 프로젝트'와 '무엇이 다른가'(결정 095, 이슈 #436). 조사 기록에서만 뽑는다.

    lines(events)            글의 줄들. found.md, 셋업의 GUIDE.md, 도구가 돌려주는 글이 함께 쓴다
    fields(events)           같은 것을 칸으로 나눈 자료. 도구가 돌려주는 답(JSON)에 들어간다
    lines(events, md, edit)  md: 특수 글자를 가리는 함수, edit: 고치는 법 한 줄

- 비슷한 프로젝트는 자리가 service(비슷한 서비스·선례)로 적힌 항목이다. 모으기와 되살리기의 slot, 고르기의 slot 을 본다.
- 쓴 것, 라이선스, 마지막으로 고친 때, 다른 점은 읽기(read) 사건의 note 에 이름표로 적혀 있을 때만 옮긴다. 없으면 '확인 못 함'이다.
  조사 지시(steps.PHASES 의 읽기)가 이 꼴로 적으라고 한다(이슈 #484). 그 앞의 기록에는 보통 없다.
      "note": "쓴 것: Go, SQLite (본 곳: https://…/go.mod); 라이선스: MIT (본 곳: https://…/LICENSE); 마지막으로 고친 때: 2026-12-01 (본 곳: https://…/releases); 다른 점: 월별 비교 그래프가 없음"
- 값마다 그 값을 본 쪽의 주소를 따로 든다(결정 129). 주소를 적지 않은 값은 그 값을 적은 읽기의 source 로 본다.
  본 곳이 둘이면 둘 다 떼어 함께 든다. 주소를 따로 적은 값은, 뒤에 주소 없이 다시 적은 말이 덮지 못한다(이슈 #544).
  프로젝트의 주소와 다르면 lines 의 글에서 값 옆에 보인다. fields 의 칸과 값은 그대로다(도구가 돌려주는 답의 계약).
"""

import re

from .mask import public_url, public_urls, urls_in
from .names_only import JOSA
from .record import closed_slots, slots_of

SLOT = "service"
DRAFT, UNKNOWN = "AI 초안", "확인 못 함"
HEAD, DIFFERENT = "## 이미 있는 비슷한 프로젝트", f"## 무엇이 다른가 ({DRAFT})"
USED, LICENSE, CHANGED, DIFFERS = LABELS = ("쓴 것", "라이선스", "마지막으로 고친 때", "다른 점")
EDIT = "이 글에서 바로 고치고, 고친 줄의 표시는 지웁니다."
_RAW = re.compile(r"^https://raw\.githubusercontent\.com/([^/]+/[^/]+)/.*$")
_PAGE = re.compile(r"\s*\(본 곳: *(https?://[^\s<>]*?)\)(?=[\s,;.]|$)")      # 지시가 알려 준 꼴. 주소 안의 괄호도 읽는다
_OPEN = re.compile(r"\s*[(（]\s*본 곳\s*[:：]")      # 조금 다른 꼴(꺾쇠, 마크다운 링크, 전각 괄호, 주소 뒤의 글). 짝이 맞는 괄호까지 읽는다
# 빈칸 없이 이은 주소 둘의 사이. 주소 속의 주소(web.archive.org/…/https://…, ?url=https://…)는 한 주소다
_JOINED = re.compile(r"(?:\)[^\s\w]*\(|[,;·ㆍ・•|、，；]+|[&+]|(?<=[\w)\]]))(?=https?://)")
# 주소에 붙은 조사. 바로 앞이 영문, 숫자, 닫는 괄호일 때만 뗀다(…/LICENSE에서). 우리말 뒤의 것은 주소의 말일 수 있다(…/wiki/한국의_역사)
# 한 글자 조사는 뒤에 글이나 다음 주소가 이어질 때만 뗀다. 끝에 있으면 주소의 글자일 수 있다(…/wiki/3도)
_STUCK = re.compile(rf"(?:(?<=[A-Za-z0-9)\]])(?![가-힣][,.;]*\s*$){JOSA}|(?<=/)에서)(?:[(（]\S*)?(?=[,.;]*(?:\s|$))")
_UNSURE = re.compile(rf"https?://\S*(?:에서[가-힣]*[,.;]*(?:\s|$)|[가-힣/=_-]{JOSA}\s+[가-힣]"      # 어디까지가 주소인지 가를 수 없는 것
                     # 조사가 아닌 글이 붙고 뒤에 글이 이어지는 것(…/LICENSE이고 확인, …/LICENSE,첫 줄, …/go.mod(3줄) 확인). 문장부호 뒤가 다음 주소면 앞은 주소로 끝난 것이다(…/C언어, https://…)
                     r"|[A-Za-z0-9)\],;·][가-힣]+(?: +(?!\W+https?://)\S|[,.;]+ +(?!\W*https?://)\S)|[A-Za-z0-9]\([^\s()]*[가-힣][^\s()]*\)[,.;]*\s+\S)")
_AROUND = re.compile(r"\]\(|\)[^\s\w]*\[|[<>\"`]")      # 주소를 감싼 것(마크다운 링크, 꺾쇠, 따옴표)
_SAID = re.compile(rf"(?:^|(?<=[\s;.]))({'|'.join(LABELS)}):")


def one_line(text):
    return " ".join(str(text).split())


def screen(url):
    """파일을 바로 연 주소(raw)는 그 저장소의 화면 주소로. 사람이 눌러 볼 것이고 남에게도 가므로 로그인 정보와 열쇠는 뺀다."""
    return _RAW.sub(r"https://github.com/\1", public_url(url))


def _closing(text, at):
    """text[at] 앞에서 열린 괄호가 닫히는 자리의 바로 뒤. 닫히지 않으면 None."""
    deep = 1
    for i in range(at, len(text)):
        deep += (text[i] in "(（") - (text[i] in ")）")
        if not deep:
            return i + 1
    return None


def _apart(inside, find=str.split):
    """본 곳의 괄호 안에서 읽은 주소들. 이은 것은 나누고 붙은 조사는 뗀다. 하나라도 끝을 가를 수 없거나 괄호의 짝이 맞지 않으면 None(없는 쪽을 여는 링크를 만들지 않는다)."""
    inside = _STUCK.sub("", _JOINED.sub(lambda m: "\n" if m[0] else " ", inside))      # 줄바꿈: 문장부호로 나뉜 자리
    pages = [u for u in find(inside) if "…" not in u]
    return None if _UNSURE.search(inside) or any(u.count("(") != u.count(")") for u in pages) else pages


def _pages(text):
    """(본 곳을 모두 뗀 글, 그 주소들). 주소를 읽지 못한 본 곳은 글에 그대로 둔다."""
    pages = []

    def strict(m):
        if (found := _apart(m[1])) is None:
            return m[0]
        pages.extend(found)
        return ""
    text, at = _PAGE.sub(strict, text), 0
    while m := _OPEN.search(text, at):
        end = _closing(text, m.end())
        found = _apart(_AROUND.sub(" ", text[m.end():end - 1]), urls_in) if end else None
        at = m.start() if found else m.end()
        if found:
            pages += found
            text = text[:m.start()] + text[end:]
    return text, tuple(dict.fromkeys(pages))


def seen(note):
    """note 에 이름표를 붙여 적은 것 {이름표: (글, 그것을 본 쪽의 주소들)}. 꼴의 점(…)을 그대로 둔 것은 적지 않은 것으로 본다."""
    parts, out = _SAID.split(str(note or "")), {}
    for label, text in zip(parts[1::2], parts[2::2]):
        text = one_line(text)
        text, pages = _pages(text) if label != DIFFERS else (text, ())      # 다른 점은 견준 말이라 주소를 떼지 않고 적힌 그대로 둔다
        if (text := text.rstrip("; ")) and text.strip("…."):
            out[label] = (text, pages)
    return out


def said(note):
    """seen 에서 글만 {이름표: 글}."""
    return {label: text for label, (text, _) in seen(note).items()}


def items(events):
    """(비슷한 프로젝트 {번호: 칸들}, 자리를 적지 않고 되살린 것의 이름들)."""
    found, bare, slot = {}, {}, {}
    for e in events:
        step, i = e.get("step"), e.get("item")
        if step in ("collect", "rescue") and e.get("name"):
            row = found.setdefault(i, {"name": e["name"], "url": e.get("source"), "read": False, "facts": {}, "pages": {}, "why": None, "judge": None, "pick": None})
            slot[i] = e.get("slot") or slot.get(i)
            if step == "rescue" and not e.get("slot"):
                bare[i] = row["name"]
        elif i not in found:
            continue
        elif step == "read":
            if e.get("result") == "read":
                found[i].update(read=True, url=e.get("source"))
                facts, pages = found[i]["facts"], found[i]["pages"]
                for label, (text, own) in seen(e.get("note")).items():
                    if not own and _kept(facts, pages, label, text):
                        continue
                    pages[label] = (own or (e.get("source"),), bool(own))
                    facts[label] = text
            else:
                found[i]["why"] = "열었으나 글을 읽지 못함"
        elif step == "skip" or step == "filter" and e.get("result") == "drop":
            found[i]["why"] = e.get("reason")
        elif step == "judge":
            found[i]["judge"] = e
        elif step == "pick":
            found[i]["pick"] = e
            slot[i] = e.get("slot") or slot.get(i)
    return {i: row for i, row in found.items() if slot.get(i) == SLOT}, [name for i, name in bare.items() if not slot.get(i)]


def _kept(facts, pages, label, text):
    """주소 없이 다시 적은 것이 앞의 값과 주소를 덮지 않는 때: 같은 값이거나, 앞의 값에 주소를 따로 적어 두었을 때. 못 봤다는 말은 지킬 값이 아니다."""
    return label != DIFFERS and label in facts and (facts[label] == text or pages[label][1] and not facts[label].startswith(UNKNOWN))


def pages_of(row, label):
    """그 값을 본 쪽으로 사람에게 보이는 주소들. 값에 따로 적은 주소가 없고 읽은 쪽도 하나면 프로젝트의 주소와 같다."""
    urls, own = row["pages"].get(label, ((row["url"],), False))
    return list(dict.fromkeys(public_url(u) if own or u != row["url"] else screen(u) for u in urls))


def page_of(row, label):
    """그 가운데 첫 주소."""
    return pages_of(row, label)[0]


def unread_pages(events, added):
    """방금 넣은 읽기에서 AI 가 고쳐 적을 것의 줄들. 비면 없음. 말없이 두면 값과 본 곳이 어긋난 채 남는다."""
    out, new = [], {id(e) for e in added}
    mine = {i for i, r in items(events)[0].items()}
    before = {}
    for e in events:
        if e.get("step") != "read" or e.get("result") != "read" or e.get("item") not in mine:
            continue
        facts, pages = before.setdefault(e["item"], ({}, {}))
        for label, (text, own) in seen(e.get("note")).items():
            kept = not own and _kept(facts, pages, label, text)
            if id(e) in new and label != DIFFERS and _OPEN.search(text):
                out.append(f"{e['item']}번의 {label}에 적은 본 곳에서 주소를 읽지 못함. (본 곳: https://…) 꼴로 다시 적기")
            elif id(e) in new and kept and facts[label] != text:
                out.append(f"{e['item']}번의 {label}: 앞에 적은 값과 주소를 그대로 둠({facts[label]}). 바꾸려면 새 값에도 본 곳을 적기")
            if not kept:
                facts[label], pages[label] = text, (own, bool(own))
    return out


def in_order(found):
    """읽은 것들, 보이는 차례로."""
    return [r for _, r in sorted(((i, r) for i, r in found.items() if r["read"]), key=lambda x: (_rank(x[1]), x[0]))]


def fields(events):
    """두 칸을 프로그램이 읽는 자료로(결정 113). lines 의 글도 여기서 나오므로 둘이 어긋나지 않는다. 못 받은 값은 '확인 못 함'.

    similar    state: found · unread(찾았지만 하나도 못 읽음) · none(못 찾음) · skipped(따로 적지 않은 조사), said: 그 형편 한 줄,
               projects: 읽은 것마다 {name, url, picked, overlap, used, license, changed}, unread: [{name, url, why}], unlabelled: 비슷한 것인지 적혀 있지 않은 이름들
    different  said: 초안이 어떤 것인지 한 줄, projects: [{name, text, draft}]. draft 가 참이면 AI 초안
    """
    def plain(text):
        return public_urls(one_line(text))

    found, bare = items(events)
    read = in_order(found)
    left = [r for r in found.values() if not r["read"]]
    if read:
        state, said = "found", f"새로 만들기 전에 먼저 볼 것 {len(read)}개입니다. 조사가 연 페이지에 적힌 것만 옮겼습니다."
    elif found:
        state, said = "unread", "찾았지만 하나도 읽지 못했습니다. 무엇이 같고 다른지는 확인 못 함."
    else:
        state, said = _none(events)
    return {
        "similar": {
            "state": state, "said": plain(said),
            "projects": [{"name": plain(r["name"]), "url": screen(r["url"]), "picked": _picked(r), "overlap": plain(_fit(r)),
                          "used": plain(r["facts"].get(USED, UNKNOWN)), "license": plain(r["facts"].get(LICENSE, UNKNOWN)),
                          "changed": plain(r["facts"].get(CHANGED, UNKNOWN))} for r in read],
            "unread": [{"name": plain(r["name"]), "url": screen(r["url"]), "why": plain(r["why"] or "까닭이 적혀 있지 않음")} for r in left],
            "unlabelled": [plain(n) for n in bare]},
        "different": {
            "said": "조사한 AI가 읽은 것과 의도를 견준 초안입니다. 틀릴 수 있습니다." if read else "읽은 프로젝트가 없어 초안을 쓰지 않았습니다.",
            "projects": [{"name": plain(r["name"]), "text": plain(text), "draft": draft} for r in read for text, draft in [_differs(r)]]}}


def lines(events, md=one_line, edit=EDIT):
    got = fields(events)
    top, different = got["similar"], got["different"]
    out = [HEAD, "", md(top["said"])]
    if top["projects"]:
        out.append("")
        for p, r in zip(top["projects"], in_order(items(events)[0])):
            at = {label: "".join(f" <{u}>" for u in pages_of(r, label)) for label in r["pages"] if pages_of(r, label) != [p["url"]]}      # 프로젝트의 주소와 다를 때만
            out += [f"- **{md(p['name'])}** <{p['url']}>{' (이번에 고름)' if p['picked'] else ''}", f"  - 의도와 겹치는 정도: {md(p['overlap'])}",
                    *(f"  - {k}: {md(p[key])}{at.get(k, '')}" for k, key in ((USED, "used"), (LICENSE, "license"), (CHANGED, "changed")))]
    if top["unread"]:
        out += ["", "읽지 않은 것: " + "; ".join(f"{md(p['name'])} <{p['url']}> ({md(p['why'])})" for p in top["unread"])]
    if top["unlabelled"]:
        out += ["", f"견줄 목록에서 되살렸으나 비슷한 프로젝트인지 적혀 있지 않은 것: {', '.join(md(n) for n in top['unlabelled'])}"]
    out += ["", DIFFERENT, ""]
    if not different["projects"]:
        return [*out, different["said"], ""]
    out += [f"{different['said']} {edit}", ""]
    out += [f"- **{md(p['name'])}**: {md(p['text'])}{f' ({DRAFT})' if p['draft'] else ''}" for p in different["projects"]]
    return [*out, "- **내가 만들 것만의 점**: 아직 적지 않음. 위를 보고 사람이 적는 줄", ""]


def _picked(r):
    return bool(r["pick"]) and r["pick"].get("result") == "picked"


def _rank(r):
    return 0 if _picked(r) else 1 if r["judge"] and r["judge"].get("useful") else 2


def _fit(r):
    if not r["judge"]:
        return "읽었으나 판정하지 않음"
    return f"{'쓸모 있음' if r['judge'].get('useful') else '쓸모 없음'}으로 판정. {r['judge'].get('reason') or '까닭이 적혀 있지 않음'}"


def _differs(r):
    """(글, AI 초안인가)."""
    if DIFFERS in r["facts"]:
        return r["facts"][DIFFERS], True
    why = None if _picked(r) else r["pick"] or (r["judge"] if r["judge"] and not r["judge"].get("useful") else None)
    if why and why.get("reason"):
        return f"따로 적지 않음. 고르지 않은 까닭: {why['reason']}", True
    return "아직 적지 않음", False


def _none(events):
    if SLOT not in slots_of(events):
        return "skipped", "이 조사는 비슷한 프로젝트를 따로 적지 않았습니다. 있는지는 확인 못 함."
    why = closed_slots(events).get(SLOT)
    return "none", "하나도 찾지 못했습니다. 없다는 뜻은 아닙니다." + (f" 조사가 적은 까닭: {why}" if why else "")
