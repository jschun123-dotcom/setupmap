"""Codex CLI 실행 기록(found.md.log)의 `web search:` 줄 → 조사 기록.

줄의 뜻(openai/codex codex-rs/core/src/web_search.rs의 web_search_action_detail):
- `web search: `(빈 줄)       호출 시작
- `web search: 검색어`         검색. 검색어를 여럿 한 번에 내면 첫 것 뒤에 ` ...`만 붙고 나머지는 남지 않음
- `web search: https://…`      쪽 열기(성공·실패는 남지 않음)
- `web search: '글' in 주소`   쪽 안 찾기. 주소 없이 `'글'`만 남기도 함
끝까지 빈 줄뿐인 호출은 무엇이었는지 모른다 → not_reproduced에 수만 적음. 시각도 없어 날짜만.
"""

import re

from . import Out, answer_of, purpose_of, read_text, run_info, tool_name

LINE = re.compile(r"^web search: ?(.*)$", re.M)
FIND = re.compile(r"^'(.*)' in (https?://\S+)$")
FIND_ONLY = re.compile(r"^'.*'$")
OPEN = re.compile(r"^https?://\S+$")


def count(log):
    """원본에서 셈: 주소가 든 줄(열기·쪽 안 찾기)의 서로 다른 주소와, 주소도 따옴표 글도 아닌 줄."""
    full = [x.strip() for x in LINE.findall(log) if x.strip()]
    urls = {x[x.index("http"):] for x in full if re.match(r"https?://\S+$|'.*' in https?://", x)}
    return {"searches": sum(1 for x in full if not re.match(r"https?://\S+$|'", x)), "opened": len(urls)}


def convert(folder, run, tool=None, at=None):
    log, info = read_text(folder, "found.md.log"), run_info(folder)
    version = re.search(r"OpenAI Codex v(\S+)", log)
    out = Out(run, tool or tool_name(info, f"Codex CLI {version.group(1)}" if version else "Codex CLI"), at or info.get("date"),
              purpose_of(folder), answer_of(folder))
    calls = [x.strip() for x in LINE.findall(log)]
    full = [x for x in calls if x]
    several, lost_find, pages = 0, [], []
    for x in full:
        find = FIND.match(x)
        if OPEN.match(x):
            pages.append((x, None, "open-unknown", "성공·실패는 기록에 없음"))
            continue
        if find:
            pages.append((find.group(2), None, "open-unknown", f"쪽 안 찾기: {find.group(1)}"))
            continue
        out.open_all(pages)
        pages = []
        if FIND_ONLY.match(x):
            lost_find.append(x)
        else:
            many = x.endswith(" ...")
            several += many
            out.search(x[:-4] if many else x, note="검색어 여럿을 한 번에 낸 검색. 첫 검색어만 기록에 남음" if many else None)
    out.open_all(pages)
    unseen = 2 * len([x for x in calls if not x]) - len(calls)        # 시작 줄 수 - 내용이 남은 줄 수
    if unseen > 0:
        out.missing.append(f"내용이 남지 않은 웹 호출 {unseen}번")
    if several:
        out.missing.append(f"첫 검색어만 남은 검색 {several}번")
    if lost_find:
        out.missing.append(f"어느 쪽인지 남지 않은 쪽 안 찾기 {len(lost_find)}번({', '.join(lost_find)})")
    out.missing.append("검색 결과 목록 기록 없음(검색마다 무엇이 나왔는지 모름)")
    out.put_answer()
    return out.finish(count(log))
