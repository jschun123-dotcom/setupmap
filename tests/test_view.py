"""화면 계약: 화면의 숫자는 모두 세는 코드(fogmap.count)의 값이고, 손으로 적은 숫자가 없고, 인터넷 없이 열린다.

작은 지어낸 기록은 conftest. 공상과학 원자료 대조는 FOGMAP_SF_DIR이 있을 때만 돈다.
"""

import copy
import json
import os
import re
from html.parser import HTMLParser

import pytest

from conftest import rows_of
from fogmap.__main__ import main as fogmap_main
from fogmap.count import RecordError, count_events, with_cells
from fogmap.view import lineage, render
from fogmap.view import main as view_main


class Page(HTMLParser):
    """data-num 칸(경로·글), 그 밖에 보이는 글, 바깥 자원 참조, 계보 JSON을 모은다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.nums, self.free_text, self.refs, self.lineage = [], [], [], None
        self.links = []
        self.stack = []          # (태그, 숫자 칸인가, 기록 글 칸인가, 글 모으지 않음)
        self._num = None
        self._json = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for k in ("src", "href"):
            if tag == "a" and str(a.get(k, "")).startswith(("https://", "http://")):
                self.links.append(a)                  # 사람이 누를 때만 여는 링크. 화면이 불러오는 것이 아님
            elif k in a and a[k] not in ("#",):
                self.refs.append((tag, k, a[k]))
        if tag == "link":
            self.refs.append((tag, "link", a.get("href")))
        hidden = tag in ("script", "style", "title")
        self.stack.append((tag, "data-num" in a, "data-label" in a, hidden))
        if "data-num" in a:
            self._num = [json.loads(a["data-num"]), a.get("data-kind"), ""]
        if tag == "script" and a.get("id") == "lineage":
            self._json = True
            self.lineage = ""

    def handle_endtag(self, tag):
        while self.stack:
            t, isnum, _, _ = self.stack.pop()
            if isnum and self._num:
                self.nums.append(tuple(self._num[:2]) + (self._num[2],))
                self._num = None
            if t == tag:
                break
        if tag == "script":
            self._json = False

    def handle_data(self, data):
        if self._json:
            self.lineage += data
            return
        if self._num is not None:
            self._num[2] += data
            return
        if any(lab or hid for _, _, lab, hid in self.stack):
            return
        self.free_text.append(data)


def parse(page):
    p = Page()
    p.feed(page)
    return p


def resolve(root, path):
    v = root
    for k in path:
        v = v[k] if k in v else v[str(k)]      # JSON으로 다녀온 값은 열쇠가 글
    return v


def shown(v, kind):
    """화면 표시 규칙(화면 코드와 따로 적음): 정수는 세 자리마다 쉼표, 비율은 백분율 소수 한 자리, 값 없음은 -."""
    if v is None:
        return "-"
    if kind == "pct":
        whole = round(v * 1000)                     # 0.657 → 657 → "65.7%"
        return f"{whole // 10}.{whole % 10}%"
    assert kind == "int" and isinstance(v, int), (v, kind)
    digits, groups = str(v), []
    while len(digits) > 3:
        digits, groups = digits[:-3], [digits[-3:]] + groups
    return ",".join([digits] + groups)


def numbers_of(page):
    return {json.dumps(path, ensure_ascii=False): text for path, _, text in parse(page).nums}


def assert_numbers_match(page, c):
    """화면의 숫자 칸마다 count 결과(c)에서 그 값을 찾아 표시 규칙으로 만든 글과 같은지."""
    p = parse(page)
    assert p.nums, "숫자 칸이 하나도 없음"
    for path, kind, text in p.nums:
        assert text == shown(resolve(c, path), kind), (path, text)
    return p


def test_display_rule():
    assert (shown(0.657, "pct"), shown(0.6, "pct"), shown(0.0, "pct"), shown(1.0, "pct")) == ("65.7%", "60.0%", "0.0%", "100.0%")
    assert (shown(5136, "int"), shown(1234567, "int"), shown(7, "int"), shown(None, "pct")) == ("5,136", "1,234,567", "7", "-")


def test_numbers_come_from_count(events):
    c = count_events(rows_of(events))
    p = assert_numbers_match(render(events), c)
    paths = {json.dumps(x[0], ensure_ascii=False) for x in p.nums}
    # 이슈 #22의 화면 항목이 모두 숫자 칸으로 들어 있음
    for need in (["flow", "candidates"], ["flow", "stages", 1, "drop_reasons", "주제 밖"], ["flow", "stages", 2, "pass"],
                 ["three", "seen", "rate"], ["three", "seen", "known_unseen", "W"], ["three", "overlap", "W", "subsets", "책", "found"],
                 ["three", "unexplored", "count"], ["pass_rate_by_source", "B", "rate"],
                 ["three", "seen", "with_known_unseen", "rate"], ["three", "seen", "with_known_unseen", "denom"]):
        assert json.dumps(need, ensure_ascii=False) in paths, need


def test_head_numbers_on_screen(events):
    # 작은 기록에서 규칙으로 센 값: 가안 3 / 4 = 75.0%, 나안 3 / (4 + 알지만 안 본 것 1) = 60.0%
    n = numbers_of(render(events))
    seen = ["three", "seen"]
    wide = seen + ["with_known_unseen"]
    assert n[json.dumps(seen + ["rate"])] == "75.0%"
    assert n[json.dumps(wide + ["rate"])] == "60.0%"
    assert (n[json.dumps(wide + ["known_unseen"])], n[json.dumps(wide + ["denom"])]) == ("1", "5")


def test_no_handwritten_numbers(events):
    # 숫자 칸·기록 글 칸 밖에 보이는 글에 숫자가 없어야 함(화면 쪽에서 적은 숫자가 없음)
    text = "".join(parse(render(events)).free_text)
    assert not re.search(r"[0-9]", text), re.findall(r".{0,20}[0-9].{0,20}", text)


def test_opens_offline(events):
    page = render(events)
    p = parse(page)
    assert p.refs == [], p.refs                           # 불러오는 바깥 자원 없음(src·href·link)
    assert "@import" not in page and "url(" not in page   # 글꼴·그림을 CSS로 부르지 않음


def test_only_web_addresses_become_links(events):
    for e in events:
        e["source"] = "javascript:alert(1)"
    page = parse(render(events))
    assert page.links == page.refs == []
    for e in events:
        e["source"] = 'https://x.test/"onclick="alert(1)'
    links = parse(render(events)).links
    assert links and all("onclick" not in a and a["rel"] == "noopener noreferrer" for a in links)


def lineage_of(page, item):
    d = json.loads(parse(page).lineage)
    it = next(x for x in d["items"] if x[0] == item)
    return it, [(d["E"][k][0], d["S"][d["E"][k][2]], d["S"][d["E"][k][3]]) for k in it[2]]


def test_lineage_in_order(events):
    page = render(events)
    it, evs = lineage_of(page, 5)
    # e: W에서 맞춰 본 줄(없음) → 되살림 → 2단계 통과 → 맡김 → 읽음 → 판정 0 → 판정 B
    assert it[1] == "e"
    assert [(s, r) for _, s, r in evs] == [("crosscheck", "missing"), ("rescue", "rescued"), ("filter", "pass"),
                                          ("assign", "assigned"), ("read", "read"), ("judge", "0"), ("judge", "B")]
    seqs = [q for q, _, _ in evs]
    assert seqs == sorted(seqs)
    _, evs4 = lineage_of(page, 4)
    assert [(s, r) for _, s, r in evs4] == [("collect", "candidate"), ("filter", "drop"), ("sample", "right-drop")]


def test_lineage_keeps_who_why_source_date(events):
    page = render(events)
    d = json.loads(parse(page).lineage)
    it = next(x for x in d["items"] if x[0] == 3)
    drop = next(d["E"][k] for k in it[2] if d["S"][d["E"][k][3]] == "drop")
    seq, at, _, _, by, src, why, extra = drop
    assert (d["S"][at], d["S"][by], d["S"][src], d["S"][why], extra) == ("2026-12-15", "rule:test", "https://example.org/list", "주제 밖", {"stage": 1})


def test_record_text_cannot_break_page(events):
    events[1]["name"] = "</script><script>alert(1)</script>"
    page = render(events)
    assert "<script>alert(1)" not in page
    it, _ = lineage_of(page, 1)
    assert it[1] == "</script><script>alert(1)</script>"


def test_dirty_record_is_refused(events):
    events[3].pop("reason", None)
    events[5]["result"] = "drop"                          # 이유 없는 버림
    with pytest.raises(RecordError):
        render(events)


SF = os.environ.get("FOGMAP_SF_DIR")


@pytest.mark.skipif(not SF, reason="FOGMAP_SF_DIR(공상과학 원자료 폴더)가 없음")
def test_sf_screen_matches_count_command(tmp_path, capsys):
    from fogmap.convert_sf import convert
    from fogmap.record import dump
    rec, out = tmp_path / "sf.jsonl", tmp_path / "sf.html"
    dump(convert(SF), str(rec))
    assert view_main([str(rec), str(out)]) == 0
    capsys.readouterr()
    assert fogmap_main(["count", "--json", str(rec)]) == 0
    c = json.loads(capsys.readouterr().out)              # python -m fogmap count 의 값
    page = out.read_text(encoding="utf-8")
    assert_numbers_match(page, c)
    s = c["three"]["seen"]
    assert (s["read"], s["in_scope"], s["rate"]) == (2807, 4271, 0.657)          # 공상과학 65.7%
    w = s["with_known_unseen"]
    assert (w["denom"], w["rate"]) == (4271 + 617 + 248, 0.547)                # 알지만 안 본 것까지 54.7%
    n = numbers_of(page)
    assert (n[json.dumps(["three", "seen", "rate"])], n[json.dumps(["three", "seen", "with_known_unseen", "rate"])]) == ("65.7%", "54.7%")
    assert n[json.dumps(["three", "seen", "with_known_unseen", "denom"])] == "5,136"


NODE_STUB = r"""
const fs = require('fs');
const page = fs.readFileSync(process.argv[1], 'utf8');
const data = page.split('<script type="application/json" id="lineage">')[1].split('</script>')[0];
const js = page.split('<script>')[1].split('</script>')[0];
function mk(id) {
  return {id, textContent: '', className: '', dataset: {}, children: [], value: '',
          append(...xs) { this.children.push(...xs); }, replaceChildren() { this.children = []; },
          addEventListener() {}, scrollIntoView() {}};
}
const els = {lineage: Object.assign(mk('lineage'), {textContent: data}), q: mk('q'), hits: mk('hits'), ev: mk('ev'), itemtitle: mk('itemtitle')};
const doc = {getElementById: id => els[id], createElement: tag => mk(tag), createTextNode: t => ({textContent: t}), addEventListener() {}};
const ui = new Function('document', js + '\nreturn {search, show};')(doc);
if (process.argv[3]) {
  ui.show(process.argv[3]);
  const all = x => [x, ...(x.children || []).flatMap(all)];
  const got = els.ev.children.flatMap(all);
  process.stdout.write(JSON.stringify([got.map(x => x.textContent).join(' '), got.filter(x => x.href).map(x => x.href)]));
  process.exit(0);
}
els.q.value = process.argv[2];
ui.search();
process.stdout.write(JSON.stringify(els.hits.children.map(a => a.dataset.item === undefined ? null : String(a.dataset.item))));
"""


def run_lineage(page, tmp_path, item):
    """항목을 눌렀을 때 화면의 코드가 그리는 계보: (보이는 글, 링크의 주소들)."""
    return run_search(page, tmp_path, "", str(item))


def run_search(page, tmp_path, text, *item):
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node가 없어 화면 검색을 돌려 보지 못함")
    f = tmp_path / "page.html"
    f.write_text(page, encoding="utf-8")
    out = subprocess.run([node, "-e", NODE_STUB, str(f), text, *item], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def test_search_by_number_finds_that_item_first(tmp_path):
    # 번호 300인 항목 앞에 이름에 "300"이 든 항목이 299개 있어도 번호 300이 맨 앞에 나와야 함(같은 항목 두 번은 아래 작은 기록에서 봄)
    from conftest import _events
    head = _events()[0]
    rows = [head] + [{"seq": i + 1, "run": "t", "step": "collect", "result": "candidate", "by": "rule:test",
                      "source": "s", "at": "2026-12-15", "item": i, "name": f"작품 300-{i}" if i < 300 else "끝 항목 300",
                      "from": ["A"]} for i in range(1, 301)]
    got = run_search(render(rows), tmp_path, "300")
    assert got[0] == "300"
    assert got.count("300") == 1


def test_search_number_and_name_show_item_once(tmp_path):
    # 번호 2인 항목의 이름에도 "2"가 있으면: 번호로 맨 앞에 한 번, 그 뒤 이름에 "2"가 든 다른 항목
    from conftest import _events
    names = {1: "작품 2", 2: "작품 2 둘", 3: "셋"}
    rows = [_events()[0]] + [{"seq": i + 1, "run": "t", "step": "collect", "result": "candidate", "by": "rule:test",
                              "source": "s", "at": "2026-12-15", "item": i, "name": n, "from": ["A"]} for i, n in names.items()]
    assert run_search(render(rows), tmp_path, "2") == ["2", "1"]


def run_both(tmp_path, rows, capsys):
    """기록 파일을 실제 두 명령(화면, python -m fogmap count --json)에 넣고 (화면 글, count 값)."""
    from fogmap.record import dump
    rec, out = tmp_path / "r.jsonl", tmp_path / "r.html"
    dump(rows, str(rec))
    assert view_main([str(rec), str(out)]) == 0
    capsys.readouterr()
    assert fogmap_main(["count", "--json", str(rec)]) == 0
    c = json.loads(capsys.readouterr().out)
    page = out.read_text(encoding="utf-8")
    assert_numbers_match(page, c)
    return page, c


def visible(page):
    return "".join(parse(page).free_text)


def test_empty_record_screen(tmp_path, capsys):
    page, c = run_both(tmp_path, [], capsys)
    n = numbers_of(page)
    # 분모 0: 두 안 모두 비율 없음(-), 겹침은 기록 없음, 범위안도 없음
    assert n[json.dumps(["three", "seen", "rate"])] == "-"
    assert n[json.dumps(["three", "seen", "with_known_unseen", "rate"])] == "-"
    assert n[json.dumps(["three", "seen", "with_known_unseen", "denom"])] == "0"
    assert c["three"]["overlap"] == {}
    assert "맞춰 본 기록 없음" in visible(page) and "범위안 기록 없음" in visible(page)
    assert "통과율이 절반 미만인 출처 없음" in visible(page)
    assert not re.search(r"[0-9]", visible(page))


def test_record_without_verify_lists_screen(events, tmp_path, capsys):
    # 맞춰 보기와 그 줄에서 새로 들어온 항목 5를 빼고, 범위안의 검증 목록도 비움
    rows = [ev for ev in events if ev["step"] != "crosscheck" and ev.get("item") != 5]
    rows[0]["plan"]["verify_lists"] = []
    for i, ev in enumerate(rows, 1):
        ev["seq"] = i
    page, c = run_both(tmp_path, rows, capsys)
    n = numbers_of(page)
    # 범위 안 1, 2, 3 중 읽음 1, 3 → 2/3. 알지만 안 본 것 0이라 나안도 2/3
    assert n[json.dumps(["three", "seen", "rate"])] == "66.7%"
    assert n[json.dumps(["three", "seen", "with_known_unseen", "rate"])] == "66.7%"
    assert n[json.dumps(["three", "seen", "with_known_unseen", "known_unseen"])] == "0"
    assert c["three"]["overlap"] == {} and "맞춰 본 기록 없음" in visible(page)
    assert "검증 목록:" not in visible(page)
    assert not re.search(r"[0-9]", visible(page))


def test_every_step_and_fixed_result_has_a_label():
    """계보 화면의 단계·결과 이름표가 기록 형식의 단계와 정해진 결과 값을 모두 덮음(이슈 #27에서 더한 값 포함)."""
    from fogmap.record import STEP_RULES
    from fogmap.view import RESULT_NAMES, STEP_NAMES
    assert set(STEP_RULES) <= set(STEP_NAMES)
    fixed = {r for allowed, _ in STEP_RULES.values() if allowed for r in allowed} | {"scope-unconfirmed"}
    assert fixed <= set(RESULT_NAMES)


# --- 이슈 #59 검토 1/2 지적 3: 사람이 고른 기록은 있던 말 그대로, AI가 고른 것의 말을 더함

def _pick(events, item, by, reason="바로 씀"):
    base = {"run": "t", "source": "https://example.org/list", "at": "2026-12-15"}
    events.append({**base, "seq": len(events) + 1, "step": "pick", "result": "picked", "item": item, "by": by, "reason": reason})


def _pick_heads(page):
    """계보 화면이 고름 사건 머리에 붙일 이름: 고른 이(by 앞머리)별 이름표가 있으면 그것, 없으면 단계 이름표."""
    d = json.loads(parse(page).lineage)
    out = []
    for e in d["E"]:
        if d["S"][e[2]] == "pick":
            who = d["S"][e[4]].split(":")[0]
            out.append(d["picks"].get(who) or d["steps"]["pick"])
    return out


def test_human_picks_keep_old_words(events):
    _pick(events, 1, "human:tester")
    page = render(events)
    assert_numbers_match(page, count_events(rows_of(events)))
    assert "사람이 고른 것" in visible(page) and "AI가" not in visible(page)
    assert _pick_heads(page) == ["사람이 고름"]


def test_ai_picks_add_ai_words(events):
    _pick(events, 1, "ai:opus-5.5")
    _pick(events, 3, "ai:opus-5.5")
    page = render(events)
    assert_numbers_match(page, count_events(rows_of(events)))
    assert "AI가 고른 것" in visible(page) and "사람이 고른 것" not in visible(page)
    assert _pick_heads(page) == ["AI가 고름", "AI가 고름"]


def test_mixed_picks_mark_each_item(events):
    _pick(events, 1, "human:tester")
    _pick(events, 3, "ai:opus-5.5")
    page = render(events)
    text = visible(page)
    assert "(사람이 고름)" in text and "(AI가 고름)" in text
    assert _pick_heads(page) == ["사람이 고름", "AI가 고름"]


@pytest.mark.parametrize("plan, found, said", [
    ({"sources": ["Europe PMC 특허"]}, None, ("없다는 뜻이 아님", "2012년까지")), ({"sources": ["웹"], "unexplored": ["국내 특허"]}, None, ("없다는 뜻이 아님",)),
    ({"sources": ["Europe PMC 특허"]}, "https://europepmc.org/article/PAT/US1", ()), ({"sources": ["웹"]}, None, ())])
def test_no_patents_found_is_not_told_as_no_patents(plan, found, said):
    from fogmap.view import patent_note
    note = patent_note([{"step": "scope", "plan": plan}, {"step": "collect", "item": 1, "source": found or "https://x.test/"}])
    assert all(w in note for w in said) and bool(note) == bool(said) and ("2012" in note) == ("2012년까지" in said)


LOGIN = "https://kim:hunter2@git.example.org/a/b?tab=readme&token=s3cretvalue99"
LEFT = "https://git.example.org/a/b?tab=readme (주소 일부 가림)"


def everywhere(events, text):
    """기록에서 사람이나 AI가 글을 적을 수 있는 칸마다 text 를 덧붙인다. 사건을 잇는 이름(볼 곳, 견줄 목록)은 모든 곳에서 똑같이."""
    next(e for e in events if e["step"] == "human")["result"] = "asked"         # 부탁한 말은 맨 위에 보임
    events.append({**copy.deepcopy(events[0]), "seq": len(events) + 1, "reason": "바꿈"})      # 범위안을 바꾼 까닭
    for e in events:
        for k in ("reason", "quote", "name", "entry", "list", "worker", "target", "value"):
            if k in e:
                e[k] = f"{e[k]} {text}"
        if e["step"] == "collect":
            e["query"], e["from"] = f"찾은 말 {text}", [f"{x} {text}" for x in e["from"]]
        if e["step"] in ("read", "scope", "judge"):
            e["note"] = f"본 곳: {text}"
        if e["step"] == "stop":
            e["closed"] = {"service": f"못 찾음: {text}"}
        if "plan" in e:
            e["plan"] = {k: [f"{x} {text}" for x in v] if isinstance(v, list) else f"{v} {text}" if isinstance(v, str) else v for k, v in e["plan"].items()}
        e["source"] = text


def test_no_logins_or_keys_reach_the_map_from_any_field(events):
    everywhere(events, LOGIN)
    before, c = json.dumps(events), count_events(rows_of(events))
    kept = json.dumps(c, ensure_ascii=False)
    page = render(events, c)
    for text in (page, json.dumps(lineage(events), ensure_ascii=False)):      # 계보는 다른 화면(fogmap.tree)도 따로 부른다
        assert "hunter2" not in text and "s3cretvalue99" not in text and LEFT in text
    assert parse(page).links == []
    assert json.dumps(events) == before and json.dumps(c, ensure_ascii=False) == kept      # 받은 기록과 도구의 답에 쓰는 숫자는 그대로


def test_addresses_from_the_setup_are_masked_on_the_map(events):
    events.append({"seq": len(events) + 1, "run": "t", "step": "pick", "result": "picked", "item": 1, "slot": "data", "by": "human:tester", "source": "대화", "reason": "씀", "at": "2026-12-15"})
    key = "https://keys.example.org/get?key=k3yvalue77"
    made = {"components": [{"name": "a", "keys": [{"name": "A_KEY", "url": key, "note": f"여기서 받음 {key}"}, {"name": "B_KEY", "url": "https://keys.example.org/free"}],
                            "source": {"url": "https://files.example.org/x?X-Amz-Signature=k3yvalue77"}}], "no_example": f"열쇠가 있어야 함 {key}"}
    page = render(events, setup={"folder": "fogmap-setup", "bundle": made})
    assert "k3yvalue77" not in page and "여기서 받음 https://keys.example.org/get (주소 일부 가림)" in page
    assert "https://keys.example.org/free" in {a["href"] for a in parse(page).links} and not any("get" in a["href"] or "files" in a["href"] for a in parse(page).links)


CUTS = [LOGIN, "https://files.example.org/ghp_" + "a1B2" * 9 + "/x.csv", "https://files.example.org/(가림)/x.csv", "https://a.example.org/p?session=ab12&page=2",
        "https://a.example.org/cb?code=" + "x7" * 12, "https://a.example.org/p?user=kim@mail.example.org"]
WHOLE = ["https://example.org/list?page=2&q=a%20b#top", "https://finance.example.org/item/main?code=005930", "https://a.example.org/p?tab=1&user=kim&page=2#x"]


@pytest.mark.parametrize("url", CUTS)
def test_an_address_with_a_part_taken_out_is_words_not_a_link(events, tmp_path, url):
    """빠진 칸이 있는 주소를 누르면 다른 쪽이 열릴 수 있다. 위의 목록과, 화면의 코드가 그리는 계보 둘 다."""
    for e in events:
        e["source"] = url
    page = render(events)
    assert parse(page).links == [] and "(주소 일부 가림)" in "".join(parse(page).free_text)
    said, links = run_lineage(page, tmp_path, 1)
    assert links == [] and "(주소 일부 가림)" in said


@pytest.mark.parametrize("url", WHOLE)
def test_a_whole_address_stays_a_link(events, tmp_path, url):
    for e in events:
        e["source"] = url
    page = render(events)
    assert {a["href"] for a in parse(page).links} == {url} and "주소 일부 가림" not in "".join(parse(page).free_text)
    said, links = run_lineage(page, tmp_path, 1)
    assert set(links) == {url} and "주소 일부 가림" not in said


# --- 켜지는 칸의 판(이슈 #593)

def _slotted(events):
    """1 은 데이터로 읽고 고름, 2 는 데이터로 모았지만 거름, 4 는 도구로 모았지만 읽지 않음, 3 은 방법으로 읽고 고르지 않음. 5 는 자리 없이 읽음. 평가지표는 비었고 데이터 밖은 끝맺지 않음."""
    for e in events:
        if e["step"] == "collect":
            e["slot"] = {1: "data", 2: "data", 3: "method", 4: "tool"}[e["item"]]
    _pick(events, 1, "ai:opus-5.5", "첫째: <바로> 씀")
    events[-1]["slot"] = "data"
    return events


def _cells(page):
    return {k: (cls, re.sub(r"<[^>]+>", " ", body).split()) for cls, k, body in re.findall(r'<button type="button" class="cell is-(\w+)" data-slot="(\w+)"[^>]*>(.*?)</button>', page)}


def test_a_cell_lights_up_only_when_something_was_read(events):
    page = render(_slotted(events))
    assert_numbers_match(page, with_cells(count_events(rows_of(events)), events))
    assert _cells(page) == {"data": ("clear", "데이터 원문 1 · 고른 것 1 a".split()), "method": ("clear", "알고리즘·모델 원문 1 · 고른 것 없음".split()),
                            "tool": ("thin", "라이브러리 읽은 원문 없음".split()), "metric": ("unseen", "평가지표·기준선 못 본 곳".split())}      # 색과 함께 말로도 갈린다
    n = numbers_of(page)
    assert (n['["cells", "lit"]'], n['["cells", "count"]'], n['["cells", "no_slot"]']) == ("2", "4", "1")


def test_a_cell_opens_to_its_candidates_and_why(events):
    page = render(_slotted(events))
    panels = dict(re.findall(r'<section class="cell-panel" id="slot-(\w+)"[^>]* hidden>(.*?)</section>', page, re.S))
    assert set(panels) == set(_cells(page)) == set(re.findall(r'aria-controls="slot-(\w+)"', page))
    said = re.sub(r"<[^>]+>", " ", panels["data"])
    assert said.index("1번") < said.index("첫째: &lt;바로&gt; 씀") < said.index("2번") < said.index("글 없음") and "3번" not in said
    assert "주제 밖" in panels["tool"] and "나온 후보 없음" in panels["metric"]


def test_a_slot_ended_without_reading_says_its_word_and_stays_dark(events):
    _slotted(events)
    events.append({**events[-2], "seq": len(events) + 1, "step": "stop", "result": "stopped", "reason": "끝", "closed": {"metric": "필요 없음: 재지 않음", "tool": "못 찾음: 막힘"}})
    events[-1] = {k: v for k, v in events[-1].items() if k not in ("item", "slot")}
    cells = _cells(render(events))
    assert cells["metric"] == ("unseen", "평가지표·기준선 필요 없음".split()) and cells["tool"] == ("thin", "라이브러리 못 찾음".split())


def test_a_record_without_slots_has_no_board(events):
    assert 'class="cell ' not in render(events) and "어디까지 봤나" not in render(events)


def test_every_slot_has_one_place_on_the_board():
    from fogmap.record import ALL_SLOTS, SLOTS
    from fogmap.view import ROWS
    placed = [k for _, keys in ROWS for k in keys]
    assert sorted(placed) == sorted(ALL_SLOTS) and [sum(k in SLOTS for k in keys) for _, keys in ROWS] == [6, 6, 6]


def test_print_is_black_on_white():
    from fogmap.view import CSS
    printed = CSS.split("@media print{")[1]
    assert all(x in printed for x in ("--fog:#fff", "--paper:#fff", "--ink:#000", "--lit:#fff", "--on-lit:#000", "--mark:#fff", "--on-mark:#000"))
