"""공상과학 조사 원자료(incoming/sf-survey)를 조사 기록 형식으로 옮긴다(시험 자료용).

원자료는 읽기만 한다. 옮긴 기록은 위키백과 글이 들어 있어 커밋하지 않는 곳(incoming/ 아래)에 둔다.

옮기는 법(원자료 파일 → 사건)
- enum2.json(5,423)        → collect. 번호는 파일 순서대로 1부터, from = 위키백과 분류
- desc.json + 1단계 규칙    → filter stage 1. 규칙은 그때 프로그램(sf_fetch.py 3번)의 CORE·WORK·NOT를 옮겨 적음.
                              통과 집합이 core.json과 다르면 멈춤(옮긴 규칙이 틀렸다는 뜻)
- wikidata.json            → crosscheck(Wikidata). 그때 est.py처럼 영어 글 이름이 첫 목록(영어)에 있으면 found.
                              조건(subsets): 영상, 영어 글 있는 영상, 영상 아님(est.py의 film 구분)
- resc.json(1,895)         → rescue. 1단계에서 버린 1,868 + Wikidata에서 새로 27(새 번호, 어느 Wikidata 줄인지 남김)
- plots3.json, skip.json   → filter stage 2. skip.json에 있으면 버림(그 이유), read_index.json에 있으면 통과
- read_index.json          → assign. 472개씩 하위 에이전트 1~6에게(그때 split.py와 같은 나눔)
- tags_1~6.txt             → read + judge. 줄이 있으면 읽음, 글자 0이 아니면 쓸모 있음.
                              모양·글자(A~F, 0)·맡은 번호 범위·겹침이 틀리면 파일과 줄을 밝히고 멈춤
- openlib.json             → crosscheck(Open Library). 제목을 그때 est.py 방식으로 맞춤. 겹친 줄에는 같은 제목의 첫 영어 후보 번호(item).
                              조건(subsets): 판 수 50·20·10·5·1 이상(범위 설정 방법 2차 3-3 나 표)
재현 못 한 숫자: 최종 지도의 읽음 2,844 / 알아낸 4,884(58%)와 "알지만 읽지 않은 책 576"은 책 보충(books.json)의
읽기 37개가 어느 항목인지 조사 문서에서도 미확인이라 옮기지 않았다. 범위안 사건의 not_reproduced에 적어 둔다.
사건 날짜는 인계 4절의 조사 날짜(2026-12-15)이고 시각은 남아 있지 않다.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from urllib.parse import quote

from .record import Builder, dump

AT = "2026-12-15"
PER_READER = 472
LETTERS = ("A", "B", "C", "D", "E", "F", "0")   # BRIEF.md의 표시

# sf_enum.py의 씨앗 분류(일부러 고른 분류) 50개
SEEDS = ['Category:Films about artificial intelligence', 'Category:Television series about artificial intelligence', 'Category:Novels about artificial intelligence', 'Category:Artificial intelligence in fiction', 'Category:Short stories about artificial intelligence', 'Category:Anime and manga about artificial intelligence', 'Category:Films about robots', 'Category:Robot films', 'Category:Television shows about robots', 'Category:Television series about robots', 'Category:Novels about robots', 'Category:Robots in literature', 'Category:Robots in anime and manga', 'Category:Anime and manga about robots', 'Category:Androids in fiction', 'Category:Films about androids', 'Category:Android (robot) films', 'Category:Films about precognition', 'Category:Precognition in fiction', 'Category:Fiction about precognition', 'Category:Films about memory erasure and alteration', 'Category:Fiction about memory erasure and alteration', 'Category:Novels about memory', 'Category:Mass surveillance in fiction', 'Category:Films about surveillance', 'Category:Fiction about mind control', 'Category:Films about computing', 'Category:Novels about computing', 'Category:Cyberpunk novels', 'Category:Cyberpunk films', 'Category:Cyberpunk anime and manga', 'Category:Cyberpunk television series', 'Category:Fiction about consciousness transfer', 'Category:Films about consciousness transfer', 'Category:Works about artificial intelligence', 'Category:Books about artificial intelligence', 'Category:Comics about artificial intelligence',
         '분류:인공지능을 소재로 한 작품', '분류:인공지능을 소재로 한 영화', '분류:인공지능을 소재로 한 소설', '분류:인공지능을 소재로 한 텔레비전 프로그램', '분류:로봇을 소재로 한 작품', '분류:로봇을 소재로 한 영화', '분류:로봇 영화', '분류:대한민국의 SF 영화', '분류:대한민국의 SF 드라마', '분류:대한민국의 SF 텔레비전 드라마', '분류:대한민국의 SF 소설', '분류:대한민국의 과학 소설', '분류:안드로이드를 소재로 한 작품']
# est.py의 영상 구분
FILM = re.compile(r"film|television|series|miniseries")
# 범위 설정 방법 2차 3-3 나 표의 판 수 기준
EDITION_STEPS = (50, 20, 10, 5, 1)
# 공상과학_아이디어 문서 '안 본 곳'의 "몇 개인지도 모르는 곳"(게임은 일부러 뺌)
UNEXPLORED = ["웹소설·웹툰 전용 작품", "영어·한국어 위키백과에 없는 작품", "다른 언어로만 알려진 작품"]

# sf_fetch.py 3번의 규칙을 그대로 옮김
CORE = re.compile(r'Films about artificial|Television series about artificial|Novels about artificial|Novels about robots|Robots in literature|Films about androids|precognition|memory erasure|consciousness transfer|Comics about artificial|surveillance|artificial intelligence|인공지능|대한민국')
WORK = re.compile(r'film|novel|series|anime|manga|television|TV|story|stories|play|comic|book|webtoon|miniseries|영화|드라마|소설|만화|애니|시리즈|작품|단편|방송', re.I)
NOT = re.compile(r'video game|character|franchise|album|song|episode|toy|soundtrack|company|list article|superhero$|villain|비디오 게임|등장인물|게임|목록|캐릭터|음악', re.I)
TITLE_NOT = re.compile(r'^(List of|Lists)|목록$|video game|\(character\)|franchise')


def _load(src, name):
    with open(os.path.join(src, name), encoding="utf-8") as f:
        return json.load(f)


def _cat_url(lang, cat):
    return f"https://{lang}.wikipedia.org/wiki/{quote(cat.replace(' ', '_'))}"


def _norm_title(s):
    # est.py의 제목 맞추기와 같음
    s = re.sub(r"[^a-z0-9 ]", "", re.sub(r"\(.*?\)", "", s.lower())).strip()
    return re.sub(r"^(the|a|an)(?=.)", "", s).replace(" ", "")


def stage1(cats, title, de, qid, seen_qid):
    """그때 프로그램의 1단계 거르기. (결과, 이유)"""
    if not any(CORE.search(x) for x in cats):
        return "drop", "주제 밖 분류"
    if TITLE_NOT.search(title):
        return "drop", "목록·게임·인물(제목)"
    if NOT.search(de):
        return "drop", "목록·게임·인물(설명)"
    if de and not WORK.search(de):
        return "drop", "작품 아님"
    if qid and qid in seen_qid:
        return "drop", "한영 겹침"
    seen_qid.add(qid)
    return "pass", None


def convert(src, run="sf-survey-2026-12-15"):
    enum2 = _load(src, "enum2.json")
    desc = _load(src, "desc.json")
    core = {(l, t) for l, t, _ in _load(src, "core.json")}
    wikidata = _load(src, "wikidata.json")
    resc = _load(src, "resc.json")
    plots = _load(src, "plots3.json")
    skip = _load(src, "skip.json")
    read_index = _load(src, "read_index.json")
    openlib = _load(src, "openlib.json")

    b = Builder(run)
    b.add("scope", "written", "human:원자료에서 옮김", "incoming/sf-survey", AT,
          plan={"purpose": "넓게 조사해봐(공상과학 작품에서 AI 서비스 생각 찾기)",
                "sources": ["위키백과 분류(영어·한국어, 씨앗 50개 + 검색으로 더한 분류)"],
                "verify_lists": ["Wikidata", "Open Library"],
                "stop_rule": "기록 없음(공상과학 조사 때 멈춤 기준을 먼저 적지 않음)",
                "unexplored": UNEXPLORED,
                "excluded_on_purpose": ["게임"],
                "scope_stage": 1,
                "seed_sources": SEEDS,
                "not_reproduced": "최종 지도 읽음 2,844 / 알아낸 4,884(58%), 알지만 읽지 않은 책 576. "
                                  "책 보충 읽기 37개의 대응이 미확인이라 이 기록에서 다시 세지 못함"},
          note="공상과학 조사에는 범위안을 먼저 적은 기록이 없음. 원자료에서 다시 적은 것")

    ids = {}
    for n, (lang, title, cats) in enumerate(enum2, 1):
        ids[(lang, title)] = n
        b.add("collect", "candidate", "rule:sf_enum.py", _cat_url(lang, cats[0]) if cats else "위키백과 분류", AT,
              item=n, name=f"{lang}|{title}", **{"from": cats})

    seen_qid, passed = set(), set()
    for lang, title, cats in enum2:
        de, qid = desc.get(f"{lang}|{title}", ["", ""])
        res, why = stage1(cats, title, de, qid, seen_qid)
        if res == "pass":
            passed.add((lang, title))
        b.add("filter", res, "rule:sf_fetch.py", "incoming/sf-survey/desc.json", AT,
              item=ids[(lang, title)], stage=1, **({"reason": why} if why else {}))
    if passed != core:
        raise ValueError(f"옮긴 1단계 규칙의 통과 {len(passed)}개가 core.json {len(core)}개와 다름")

    qid_of = {}
    for qid, v in wikidata.items():
        hit = ids.get(("en", v["a"])) if v["a"] else None
        film = bool(FILM.search(v["c"]))
        subsets = (["영상"] + (["영어 글 있는 영상"] if v["a"] else [])) if film else ["영상 아님"]
        if v["a"]:
            qid_of.setdefault(v["a"], qid)
        b.add("crosscheck", "found" if hit else "missing", "rule:est.py",
              f"https://www.wikidata.org/wiki/{qid}", AT, list="Wikidata", entry=v["a"] or v["t"], entry_id=qid,
              subsets=subsets, **({"item": hit} if hit else {}))

    next_id = len(enum2) + 1
    for lang, title, de in resc:
        key = (lang, title)
        if key in ids:
            b.add("rescue", "rescued", "rule:resc.py", "incoming/sf-survey/wikidata.json", AT, item=ids[key],
                  reason="Wikidata 대조에서 빠진 작품(Real Humans)을 보고, 주제 밖 분류로 버렸지만 설명이 작품인 항목을 되살림")
        else:
            ids[key] = next_id
            b.add("rescue", "rescued", "rule:resc.py", "incoming/sf-survey/wikidata.json", AT, item=next_id,
                  name=f"{lang}|{title}", reason=f"Wikidata에만 있던 작품({de})",
                  list="Wikidata", entry_id=qid_of[title])
            next_id += 1

    order = {k: i for i, k in enumerate(read_index)}
    for k in plots:
        lang, title = k.split("|", 1)
        item = ids[(lang, title)]
        if k in skip:
            b.add("filter", "drop", "rule:split.py", "incoming/sf-survey/plots3.json", AT, item=item, stage=2,
                  reason=skip[k])
        elif k in order:
            b.add("filter", "pass", "rule:split.py", "incoming/sf-survey/plots3.json", AT, item=item, stage=2)
        else:
            raise ValueError(f"줄거리를 받았는데 읽음 목록에도 뺀 목록에도 없음: {k}")

    tags = {}
    for m in range(1, -(-len(read_index) // PER_READER) + 1):
        path = os.path.join(src, f"tags_{m}.txt")
        if not os.path.exists(path):
            continue
        lo, hi = (m - 1) * PER_READER, min(len(read_index), m * PER_READER)
        with open(path, encoding="utf-8") as f:
            for no, line in enumerate(f, 1):
                if not line.strip():
                    continue
                where = f"tags_{m}.txt {no}줄"
                parts = line.split()
                if len(parts) != 2 or not parts[0].isdigit():
                    raise ValueError(f"{where}: '번호 글자' 모양이 아님: {line.strip()!r}")
                i, letter = int(parts[0]), parts[1]
                if letter not in LETTERS:
                    raise ValueError(f"{where}: 판정 글자는 {'·'.join(LETTERS)} 중 하나: {letter!r}")
                if not lo <= i < hi:
                    raise ValueError(f"{where}: 번호 {i}는 이 파일이 맡은 {lo}~{hi - 1} 밖")
                if i in tags:
                    raise ValueError(f"{where}: 번호 {i}가 겹침")
                tags[i] = (letter, m)

    for i, k in enumerate(read_index):
        lang, title = k.split("|", 1)
        b.add("assign", "assigned", "rule:split.py", "incoming/sf-survey/read_index.json", AT,
              item=ids[(lang, title)], worker=f"하위 에이전트 {i // PER_READER + 1}", order=i)
    for i, k in enumerate(read_index):
        if i not in tags:
            continue
        lang, title = k.split("|", 1)
        letter, m = tags[i]
        by = f"ai:sonnet(하위 에이전트 {m})"
        b.add("read", "read", by, f"incoming/sf-survey/tags_{m}.txt", AT, item=ids[(lang, title)])
        b.add("judge", letter, by, f"incoming/sf-survey/tags_{m}.txt", AT, item=ids[(lang, title)],
              useful=letter != "0", scale="A~F 쓸모 있음, 0 해당 없음(BRIEF.md)")

    en_item = {}                     # 맞춘 제목 -> 처음 나온 영어 후보 번호(겹친 줄에 어느 후보인지 남김)
    for l, t, _ in enum2:
        if l == "en":
            en_item.setdefault(_norm_title(t), ids[(l, t)])
    for key, v in openlib.items():
        hit = en_item.get(_norm_title(v["title"]))
        b.add("crosscheck", "found" if hit else "missing", "rule:est.py",
              f"https://openlibrary.org{key}", AT, list="Open Library", entry=v["title"], entry_id=key,
              editions=v.get("edition_count", 0),
              subsets=[f"{k}판 이상" for k in EDITION_STEPS if v.get("edition_count", 0) >= k],
              **({"item": hit} if hit else {}))
    return b.events


def main(argv=None):
    ap = argparse.ArgumentParser(description="공상과학 원자료를 조사 기록(JSON Lines)으로 옮김")
    ap.add_argument("src", help="incoming/sf-survey 폴더(읽기만)")
    ap.add_argument("out", help="옮긴 기록 파일(.jsonl, incoming/ 아래 권장, 커밋 안 함)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if not os.path.isdir(a.src):
        print(f"원자료 폴더를 열 수 없음: {a.src}. 경로를 확인하세요", file=sys.stderr)
        return 2
    try:
        events = convert(a.src)
    except OSError as e:
        print(f"원자료 파일을 열 수 없음: {e.filename} ({e.strerror})", file=sys.stderr)
        return 2
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    dump(events, a.out)
    print(f"사건 {len(events):,}개 → {a.out}", dict(Counter(e['step'] for e in events)))


if __name__ == "__main__":
    sys.exit(main())
