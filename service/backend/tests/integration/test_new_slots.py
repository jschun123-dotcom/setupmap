"""나눈 자리와 새 자리를 실제로 조사하는가 (결정 096, 이슈 #439). 인터넷과 언어 모델은 가짜다."""
import httpx
import pytest
from research_kit import FULL, every_row, one, rows, run

from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.integrations.sources import Found
from fogmap_web.modules.m08_shelf import inside_use
from fogmap_web.modules.m03_scope import slots
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.redact import CUT, GONE, bare_url, names_only, whole
from fogmap_web.worker import placing, research_loop


def only(client, db, slot):
    """그 자리의 볼 곳 하나만 남기고 승인한 조사 건."""
    n = client.post("/cases", FULL).json()["case_id"]
    first = one(db, "SELECT MIN(item_no) FROM scope_item WHERE slot_id = %s", slot)
    items = client.get(f"/cases/{n}/scope").json()["items"]
    client.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] == first} for i in items]})
    assert client.post(f"/cases/{n}/scope/approve").status_code == 200
    return n


@pytest.mark.parametrize("slot, name", [(13, "아키텍처"), (14, "일하는 방식"), (15, "표준과 파일 형식"),
                                        (16, "도는 바탕"), (17, "바깥 서비스"), (18, "설정과 비밀값의 이름"), (19, "남겨 둘 곳")])
def test_candidates_land_in_the_new_slot(me, web, db, slot, name):
    n = only(me, db, slot)
    run(research_loop)
    assert {r["slot_id"] for r in rows(db, "SELECT DISTINCT slot_id FROM candidate WHERE case_id = %s", n)} == {slot}
    assert {i["slot"] for i in me.get(f"/cases/{n}/shelf").json()["items"]} == {name}


@pytest.mark.parametrize("line, slot, home", [
    ("Reference architecture for telemetry", 13, 13), ("OpenAPI schema of the service", 13, 13), ("A small python library to draw craters", 13, 5),
    ("A game about the moon", 13, 10), ("File format specification for telemetry", 15, 15), ("A python library for telemetry", 15, 5),
    ("Runs on Linux and ARM boards", 16, 16), ("Webhook connector for chat", 17, 17), ("Typed environment settings loader", 18, 18),
    ("Where to put cache and log directories", 19, 19), ("A python library for telemetry", 18, 5), ("A game about the moon", 19, 10),
    ("An extension for your editor", 20, 20), ("How to register it in the manifest", 21, 21), ("Messages over stdio or http", 22, 22),
    ("Subcommands and flags made easy", 23, 23), ("A python library for telemetry", 20, 5), ("A game about the moon", 23, 10)])
def test_a_repository_stays_only_if_it_speaks_of_the_slot(line, slot, home):
    found = Found("some/thing", "https://github.com/some/thing", line, "github.com")
    assert placing.slot_for(slot, found, {5, 10, 13, 15, 16, 17, 18, 19, 20, 21, 22, 23}) == home


def test_api_and_db_seen_in_similar_projects_go_to_the_architecture_slot():
    """소스에서 꺼낸 아키텍처의 사실(PR #441의 이름표). 두 곳 이상이 쓴 약속과 DB 만 후보이고 구성 요소와 표는 아니다."""
    facts = {"arch:db:PostgreSQL": "compose.yml", "arch:part:web": "compose.yml", "arch:table:users": "db/a.sql", "arch:route:GET /items": "a.py"}
    seen = {f"https://github.com/{o}/x": dict(facts) for o in "ab"}
    seen["https://github.com/a/x"]["arch:api:OpenAPI"] = "openapi.yaml"
    assert [(e["slot_id"], e["name"]) for e in inside_use.ranked(seen, dict.fromkeys(seen, 1))] == [(13, "PostgreSQL")]


@pytest.mark.parametrize("kind, slot, name", [("plugin", 20, "붙는 프로그램"), ("plugin", 21, "끼워 넣는 법"), ("plugin", 22, "주고받는 방식"), ("cli", 23, "명령과 선택지")])
def test_a_slot_of_the_kind_is_searched_and_keeps_only_names(me, web, db, monkeypatch, kind, slot, name):
    """종류의 자리도 다른 자리처럼 찾고(결정 138), 설정의 값은 이름만 남긴다. 뜻은 묻는 글에만 있다."""
    judge, given = REPLIES["judge_candidates"], []
    monkeypatch.setitem(REPLIES, "judge_candidates", lambda data: given.append(repr(data)) or {"candidates": [
        c | {"reason": f'설정에 "API_KEY": "{VALUE}" 를 적음'} for c in judge(data)["candidates"]]})
    monkeypatch.setitem(FULL, "project_types", [kind])
    n = only(me, db, slot)
    run(research_loop)
    assert {r["slot_id"] for r in rows(db, "SELECT DISTINCT slot_id FROM candidate WHERE case_id = %s", n)} == {slot}
    assert {i["slot"] for i in me.get(f"/cases/{n}/shelf").json()["items"]} == {name} and any(slots.MEANS[slot] in g for g in given)
    assert f'"API_KEY"{GONE}' in repr(every_row(db)) and VALUE not in repr(every_row(db))


VALUE = "".join(["zq", "7" * 3, "wv", "8" * 5])  # 지어낸 값
OTHER = "".join(["kx", "4" * 4, "jt", "5" * 4])
PEM = f"-----BEGIN PRIVATE KEY-----\n{VALUE}\n{OTHER}\n-----END PRIVATE KEY-----"
# (읽은 글의 꼴, 남는 글). 독립 검토 1과 2(PR #543)가 적은 것 가운데 지우기로 한 꼴
SHAPES = [
    (f'"WEATHER_API_KEY": "{VALUE}"', f'"WEATHER_API_KEY"{GONE}'), (f"password: {VALUE}", f"password{GONE}"), (f"API key: {VALUE}", f"API key{GONE}"),
    (f"APP_KEY=base64:{VALUE}=", f"APP_KEY{GONE}"), (f"Authorization: Bearer {VALUE}", f"Authorization{GONE}"), (f"ENCRYPTION_KEY={VALUE}", f"ENCRYPTION_KEY{GONE}"),
    (f"https://a.example.org/v1?key={VALUE}&city=seoul", f"https://a.example.org/v1?key{GONE}&city=seoul"), (PEM, GONE), (PEM[:42], GONE),
    (f"DB_PASSWORD=ab,{VALUE}", f"DB_PASSWORD{GONE}"), (f"WEATHER_API_KEY={VALUE}", f"WEATHER_API_KEY{GONE}"),
    (f'export api_key = "{VALUE} x"', f"export api_key{GONE}"), (f"SLACK_TOKEN: {VALUE}", f"SLACK_TOKEN{GONE}"), (f"postgres://app:{VALUE}@db/x", f"postgres://{GONE}@db/x"),
    (f"ghp_{VALUE}{VALUE}", GONE), (f"sk-proj-{VALUE}{VALUE}", GONE), (f'curl -H "Authorization: Bearer {VALUE}"', f'curl -H "Authorization{GONE}"'),
    (f'\\"token\\": \\"{VALUE}\\"', f'\\"token\\"{GONE}'), (f"env: DB_PASSWORD={VALUE}", f"env: DB_PASSWORD{GONE}"), (f'password: str = "{VALUE}"', f"password{GONE}"),
    (f"os.environ['API_KEY'] = '{VALUE}'", f"os.environ['API_KEY']{GONE}"), (f"(`API_KEY={VALUE}`)", f"(`API_KEY{GONE}`)"),
    (f"run --api-key {VALUE}", f"run --api-key{GONE}"), (f"비밀번호: {VALUE}", f"비밀번호{GONE}"), (f"API_KEYS=[{VALUE}, {OTHER}]", f"API_KEYS{GONE}"),
    (f"DB_PASS={VALUE}", f"DB_PASS{GONE}"), (f"MYSQL_ROOT_PASS: {VALUE}", f"MYSQL_ROOT_PASS{GONE}"), (f"https://{VALUE}@github.com/a/b", f"https://{GONE}@github.com/a/b"),
    (f"암호: {VALUE}", f"암호{GONE}"), (f"토큰: {VALUE}", f"토큰{GONE}"), (f"API 키: {VALUE}", f"API 키{GONE}"), (f"accessToken: {VALUE}", f"accessToken{GONE}")]


@pytest.mark.parametrize("said, left", SHAPES)
def test_values_go_and_names_stay(said, left):
    text = f"켜기 전에 {said} 를 정함"
    assert names_only(text) == f"켜기 전에 {left} 를 정함"
    assert names_only(names_only(text)) == names_only(text)


def test_a_value_cut_in_the_middle_or_followed_by_a_particle_goes_too():
    assert names_only(f'SECRET_KEY="{VALUE} 뒤가 잘린 값') == f"SECRET_KEY{GONE}"
    assert names_only(f"암호: {VALUE}를 씀") == f"암호{GONE}를 씀"


HOST = "https://h.example.org"


@pytest.mark.parametrize("said, left", [
    # 이름에 @ 나 비밀번호에 / 가 든 로그인
    (f"DATABASE_PASSWORD=https://me@ex.org:{VALUE}@h.example.org/db", f"DATABASE_PASSWORD{GONE}"),
    (f"DATABASE_PASSWORD=https://app:{VALUE}/x9@h.example.org/db", f"DATABASE_PASSWORD{GONE}"),
    (f"run --api-key https://me@ex.org:{VALUE}@h.example.org/db", f"run --api-key{GONE}"),
    # 주소에 붙은 값, 주소처럼 꾸민 값
    *[(f"API key: {HOST}{mark}{VALUE}", f"API key{GONE}") for mark in ",|;("],
    (f'password: "{HOST} {VALUE}"', f"password{GONE}"), (f"password: http://{VALUE}", f"password{GONE}"), (f"run --api-key http://{VALUE}", f"run --api-key{GONE}"),
    # 보통의 로그인과 주소의 열쇠 칸
    (f"API key: https://app:{VALUE}@h.example.org/keys 에서 받음", f"API key: https://{GONE}@h.example.org/keys 에서 받음"),
    (f"API key: https://{VALUE}@h.example.org/keys", f"API key: https://{GONE}@h.example.org/keys"),
    (f"API key: {HOST}/keys?api_key={VALUE}&page=2", f"API key{GONE}&page=2")])
def test_a_value_inside_an_address_after_a_key_name_goes(said, left):
    """열쇠 이름 뒤의 주소도 값으로 본다. 주소라고 남기면 그 속의 비밀번호가 남는다(결정 134)."""
    assert names_only(said) == left == names_only(said, clear=True) == names_only(left)


# 후보의 이름이 될 만한 것. 지우면 서로 같아지거나 무엇인지 모르게 된다
TITLES = ["Authorization: RBAC guide", "Authorization: ABAC guide", "Secrets: Vault", "Secrets: Doppler", "Password: bcrypt", "Password: Argon2id"]
# 값이 아닌 것, 그리고 값인지 분명하지 않아 남기는 것(data-model §5-1 의 못 지우는 꼴)
STAYS = [*TITLES, "password: bcrypt 로 저장", "Authorization: OAuth2 기반", "Secrets: Vault 와 SOPS", "token_limit=128000", "num_token=128,000", "token_f1=0.873",
         "Authorization: OAuth2Proxy", "Secrets: PKCS12KeyStore", "Secrets: K8sSecretStoreV1Beta1", "Password: PBKDF2WithHmacSHA256", "Secrets: k8s-external-secrets", "secret_name=prod-db-credentials-v2", "glpat-rotation-helper-kr",
         "-----BEGIN PRIVATE KEY----- 로 시작하는 파일", "ssh://git@github.com/a/b", "primary_key=" + VALUE,
         "OPENAI_API_KEY 와 DB_PASSWORD 가 필요함", "API_KEY: required", "tokenizer: bert4base", "tokenizer=bert4base", "토큰 상한 300000개", "", None,
         "max_tokens=4096 으로 둠", "MAX_TOKENS: 300000", "max_token=4096", "use_token=true", "primary_key=item_no", "token: 글을 나눈 조각", "key: value",
         "password: 8 characters or more", "huggingface/hf-endpoints-documentation", "sk-learn-tutorials-kr", "pk-management-system",
         "hf-transformers-v4-quickstart", "https://a.example.org/docs?key=introduction", "Bearer authentication 을 씀",
         f"curl -u admin:{VALUE}", f"https://a.example.org/x?sig={VALUE}", f"npm_{VALUE}", "accessToken: correcthorse", "password: correcthorse", "DB_PASSWORD=12345"]


@pytest.mark.parametrize("said", STAYS)
def test_what_is_not_clearly_a_value_stays(said):
    assert names_only(said) == said == names_only(said, clear=True)


@pytest.mark.parametrize("name", ["token", "key", "SLACK_TOKEN", "DB_PASS", "암호"])
def test_a_title_loses_a_value_only_after_a_clear_name(name):
    assert names_only(f"{name}: {VALUE}", clear=True) == f"{name}: {VALUE}"
    assert names_only(f"api_key: {VALUE}", clear=True) == f"api_key{GONE}"


@pytest.mark.parametrize("url, left", [
    (f"https://a.example.org/v1?api_key={VALUE}&city=seoul", f"https://a.example.org/v1?api_key={CUT}&city=seoul"),
    (f"https://a.example.org/?city=seoul&access_token={VALUE}#top", f"https://a.example.org/?city=seoul&access_token={CUT}#top"),
    (f"https://a.example.org/#access_token={VALUE}", f"https://a.example.org/#access_token={CUT}"),
    (f"https://a.example.org/?x=ghp_{VALUE}{VALUE}", f"https://a.example.org/?x={CUT}"),
    (f"https://app:{VALUE}@a.example.org/x", f"https://{CUT}@a.example.org/x"), (f"https://{VALUE}@github.com/a/b", f"https://{CUT}@github.com/a/b")])
def test_an_address_loses_only_the_value_and_is_not_whole(url, left):
    assert bare_url(url) == left == bare_url(left)
    assert whole(url) and not whole(left)


@pytest.mark.parametrize("url", [
    "https://board.example.org/view?table=notice&key=a1b2c3", "https://a.example.org/?articleKey=A20240101", "https://a.example.org/?token_id=1234567",
    f"https://a.example.org/v1?key={VALUE}", "https://a.example.org/?access_token=correcthorse", "https://a.example.org/?secret=season-2-episode-3",
    "https://github.com/huggingface/hf-endpoints-documentation", f"https://github.com/some/sk-{VALUE}{VALUE}", "https://a.example.org/?q=plant+watering&page=2",
    "https://a.example.org/@name?at=1:2@3", None])
def test_an_address_that_only_looks_like_a_key_stays(url):
    assert bare_url(url) == url


def _found_on_the_web(web, *urls):
    web.results = [{"url": u, "title": f"Plant watering {n}"} for n, u in enumerate(urls)]
    for u in urls:
        web.pages[u] = httpx.Response(200, headers={"content-type": "text/html"}, text="<title>Plant watering</title><p>plant watering secrets</p>")


def test_the_page_that_was_found_is_opened_or_none_at_all(me, web, db):
    """열쇠처럼 보일 뿐인 주소는 그대로 연다. 값을 지운 주소는 다른 쪽이 나오므로 열지도 판정하지도 않는다."""
    plain, keyed = "https://board.example.org/view?table=notice&key=a1b2c3", f"https://feed.example.org/view?api_key={VALUE}&table=notice"
    _found_on_the_web(web, plain, keyed)
    n = only(me, db, 18)
    run(research_loop)
    assert plain in web.urls() and not [u for u in web.urls() if "feed.example.org" in u]
    page = {r["page_url"]: r["candidate_id"] for r in rows(db, "SELECT page_url, candidate_id FROM research_event WHERE case_id = %s AND event_kind = 'collect'", n)}
    cut = f"https://feed.example.org/view?api_key={CUT}&table=notice"
    after = {u: [r["event_kind"] for r in rows(db, "SELECT event_kind FROM research_event WHERE candidate_id = %s AND event_kind <> 'collect' ORDER BY event_id", page[u])]
             for u in (plain, cut)}
    assert after[plain][0] == "open" and after[cut] == ["discard"]
    assert one(db, "SELECT reason FROM research_event WHERE candidate_id = %s AND event_kind = 'discard'", page[cut]) == "읽지 않음 - 열 주소를 모름"
    assert VALUE not in repr(every_row(db))


def test_no_value_is_left_after_a_whole_research(me, web, db, monkeypatch):
    """읽은 글을 모델이 이유, 검색어, 아는 것에 옮겨 적어도, 조사가 끝난 뒤 분명한 값은 어느 표와 응답에도 없고, 값이 아닌 글은 그대로다."""
    judge, ask, known = REPLIES["judge_candidates"], REPLIES["search_queries"], REPLIES["known_draft"]
    given, shapes = [], SHAPES + [(s, s) for s in STAYS if s and VALUE not in s]

    def told(data):
        said = judge(data)
        for c in said["candidates"]:
            shape = shapes[len(given) % len(shapes)]
            given.append(shape)
            c["reason"] = f"켜기 전에 {shape[0]} 를 정함"
        return said
    monkeypatch.setitem(REPLIES, "judge_candidates", told)
    monkeypatch.setitem(REPLIES, "search_queries", lambda data: ask(data) | ({"queries": [f"API_KEY={VALUE} plant"]} if "slot" not in data else {}))
    monkeypatch.setitem(REPLIES, "known_draft", lambda data: {"items": [i | {"note": f"password: {VALUE}"} for i in known(data)["items"]]})
    while (start := len(given)) < len(shapes):  # 한 조사의 후보가 꼴보다 적어 나눠 돌린다
        n = only(me, db, 18)
        run(research_loop)
        used = given[start:]
        assert used
        kept = {r["reason"] for r in rows(db, "SELECT reason FROM research_event WHERE case_id = %s AND event_kind IN ('select','not_select')", n)}
        assert kept == {f"켜기 전에 {left} 를 정함" for _, left in used}
        shown = "".join(me.get(f"/cases/{n}{part}").text for part in ("", "/scope", "/shelf"))
        assert VALUE not in shown and OTHER not in shown
    kept = repr(every_row(db))
    assert GONE in kept and VALUE not in kept and OTHER not in kept


def _taken(db, n, pairs):
    """이름과 주소로 후보를 넣은 뒤의 {이름: 열쇠들}."""
    case, scope = {"case_id": n, "engine_version_id": 1}, one(db, "SELECT MAX(scope_id) FROM scope_plan WHERE case_id = %s", n)
    find = {"kind": "collect", "slot_id": 18, "site": "x", "generality": "general", "line": "한 줄"}
    with db.tx() as t:
        ingest.take(t, case, scope, [{**find, "name": name, "url": url} for name, url in pairs])
    got = {}
    for r in rows(db, "SELECT cand_name, item_key FROM candidate WHERE case_id = %s", n):
        got.setdefault(r["cand_name"], set()).add(r["item_key"])
    return got


def test_names_from_an_address_stay_and_keys_hold_no_value(me, web, db):
    """주소에서 온 저장소의 이름은 값처럼 보여도 그대로다. 그 밖의 이름은 견주는 열쇠에도 값이 없다."""
    real = ["huggingface/hf-endpoints-documentation", "some/sk-learn-tutorials-kr", "some/pk-management-system", f"some/sk-{VALUE}{VALUE}"]
    got = _taken(db, only(me, db, 18), [(name, f"https://github.com/{name}") for name in real] + [(f"DB_PASSWORD={VALUE} 설정하기", "https://a.example.org/set")])
    assert set(real) <= set(got) and got[real[0]] == {"hf endpoints documentation"}
    [key] = got[f"DB_PASSWORD{GONE} 설정하기"]
    unsure = f"key: {VALUE}"                             # 열쇠인지 분명하지 않은 이름은 후보의 이름과 열쇠에서 그대로다
    assert _taken(db, only(me, db, 18), [(unsure, "https://a.example.org/key")])[unsure] == {f"key {VALUE}"}
    assert key.startswith("db password 값 지움 설정하기 ") and VALUE not in key


def test_different_candidates_never_become_one(me, web, db):
    n = only(me, db, 18)
    got = _taken(db, n, [(name, f"https://t{i}.example.org/x") for i, name in enumerate(TITLES)])
    assert set(got) == set(TITLES)                       # 여섯을 넣으면 여섯이 제 이름으로 남는다
    long = "가" * 290
    for word in ("API key", long + " API key"):          # 정말 값이 든 이름은 지우면 글자가 같아진다. 긴 이름은 열쇠가 잘린다
        before = one(db, "SELECT COUNT(*) FROM candidate WHERE case_id = %s", n)
        same = [(f"{word}: {VALUE}{i}", f"https://{'l' * (word != 'API key')}k{i}.example.org/x") for i in range(6)]
        _taken(db, n, same + same)                       # 같은 것을 두 번 찾으면 하나다
        assert one(db, "SELECT COUNT(*) FROM candidate WHERE case_id = %s", n) == before + 6
    assert VALUE not in repr(every_row(db))
    assert all(len(r["item_key"]) <= 300 for r in rows(db, "SELECT item_key FROM candidate WHERE case_id = %s", n))


def test_the_model_is_told_what_a_new_slot_means(me, web, db, monkeypatch):
    """이름만으로는 알기 어려운 자리라 범위안, 검색어, 판정에서 뜻을 함께 준다. 기록에는 이름만 남는다."""
    given = {}
    for kind in ("scope_draft", "search_queries", "judge_candidates"):
        monkeypatch.setitem(REPLIES, kind, lambda data, real=REPLIES[kind], kind=kind: given.setdefault(kind, []).append(repr(data)) or real(data))
    n = only(me, db, 19)
    run(research_loop)
    assert all(any("남겨 둘 곳(만든 것이 설정, 로그, 임시 파일을 두는 폴더)" in g for g in given[kind]) for kind in given) and len(given) == 3
    assert {r["field_label"] for r in rows(db, "SELECT DISTINCT field_label FROM research_event WHERE case_id = %s AND event_kind = 'search'", n)} >= {"남겨 둘 곳"}
