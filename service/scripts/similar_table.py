"""비슷한 공개 프로젝트의 속을 보기 전후에 후보가 어떻게 달라지는지 표로 보인다. 인터넷과 DB, 언어 모델에 닿지 않는다.

    cd service && uv run --frozen python scripts/similar_table.py backend/tests/fixtures/sources/similar_three.json

기록은 주제마다 검색 답(저장소의 이름과 한 줄)과, 고른 저장소에서 꺼낸 이름과 적힌 파일이다. 만든 법은 그 폴더의 README.
전: 같은 저장소들에서 0.1.17 까지의 규칙(첫 폴더의 도구 목록 파일만, 꾸러미만)으로 나오는 것. 후: 지금 규칙.
"""
import json
import sys

from fogmap_web.integrations.sources import Found, depfiles, github, huggingface
from fogmap_web.modules.m08_shelf import common_tools, inside_use, project_use
from fogmap_web.worker import similar, wording

SLOTS = {1: "진행 방법론", 14: "일하는 방식", 2: "알고리즘·모델·연구 방법", 4: "데이터", 5: "라이브러리", 6: "사전학습 모델", 8: "인프라"}


def chosen(want: str, t: dict) -> list[dict]:
    """similar.find 를 적어 둔 답으로 돌려 고른 저장소들."""
    def answer(site):
        return lambda _, q, n: [Found(name, url, line, github.SITE) for name, url, line in t["answers"].get(f"{site} {q}", [])]
    kept = github.search, huggingface.paper_repos
    github.search, huggingface.paper_repos = answer(github.SITE), answer(huggingface.SITE)
    try:
        return [e for e in similar.find(None, 10, want, t["queries"], t["about"], 0) if e["kind"] == "collect"]
    finally:
        github.search, huggingface.paper_repos = kept


def compare(want: str, t: dict) -> tuple[list[str], list[tuple[int, str, str]]]:
    """(전의 후보, [(자리, 후의 후보, 근거)])."""
    core = wording.core([(q, False) for q in t["queries"]])
    near = {e["url"]: wording.closeness(f"{e['name']} {e['line']}", core, want) for e in chosen(want, t)}
    seen = {url: t["inside"][url] for url in near if t["inside"].get(url)}
    every = {url: kept for url, tools in seen.items() if (kept := project_use.packages(tools))}
    old = {url: kept for url, tools in every.items() if (kept := {k: f for k, f in tools.items() if f in depfiles.LISTS})}

    def packages(lists: dict) -> list[tuple[str, int]]:
        return [(name, len(at)) for name, at in common_tools.ranked(lists, near, want) if name not in t["pypi_missing"]]

    after = [(5, name, f"{len(every)}곳 가운데 {n}곳") for name, n in packages(every)]
    after += [(e["slot_id"], e["name"], e["line"].partition("비슷한 공개 프로젝트 ")[2].partition("이 씀")[0]) for e in inside_use.ranked(seen, near)]
    return [name for name, _ in packages(old)], sorted(after, key=lambda x: x[0])


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        got = json.load(f)
    for want, t in got.items():
        before, after = compare(want, t)
        print(f"\n### {want}\n전 {len(before)}개: {', '.join(before) or '없음'}\n후 {len(after)}개, 새로 나온 것 {sum(n not in before for _, n, _ in after)}개\n")
        print("| 자리 | 후보 | 근거 | 새로 |\n|---|---|---|---|")
        for slot, name, why in after:
            print(f"| {SLOTS[slot]} | {name} | {why} | {'' if name in before else '새로'} |")
