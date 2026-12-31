"""수집 예절 (FR-025·026): 금지 경로 요청 0, 최소 간격 위반 0, 못 간 곳은 이유와 함께."""
import httpx
import pytest
from web import Web

from fogmap_web.integrations.sources import Blocked, Stopped, content, github, huggingface, openalex, page, polite


@pytest.fixture
def web():
    return Web()


def refused(fetcher, url):
    with pytest.raises(Blocked) as e:
        fetcher.get(url)
    return e.value.kind, e.value.reason


def test_disallowed_paths_are_never_asked(web):
    web.robots["a.example.org"] = "User-agent: *\nDisallow: /private\nAllow: /private/open\nDisallow: /*.pdf$\nDisallow: /*?q="
    f = web.fetcher()
    for path in ("/private/x", "/a/b.pdf", "/find?q=1"):
        assert refused(f, "https://a.example.org" + path)[0] == "blocked_robots"
    assert web.urls() == []
    for path in ("/private/open", "/a/b.pdf.html", "/find?p=1", "/"):
        assert f.get("https://a.example.org" + path).status == 200


A = "https://a.example.org"
AROUND = ["/public/../private", "/public/%2e%2e/private", "/public/%2E./private/x", "/public/..%2fprivate", "/public/%252e%252e/private",
          "/public\\..\\private", "/%70rivate", "/%2570rivate", "/%25252570rivate", "/public/%2525252e%2525252e/private", "/%" + "25" * 9 + "70rivate", "//private", "/.//private", "/public/%2e%2e//private?a=1"]


@pytest.mark.parametrize("path", AROUND)
def test_a_disallowed_path_written_another_way_is_never_asked(web, path):
    """이슈 #477. 바로 물어도, 옮겨져 와도."""
    web.robots["a.example.org"] = "User-agent: *\nDisallow: /private"
    web.pages["https://b.example.org/x"] = httpx.Response(302, headers={"location": A + path})
    f = web.fetcher()
    assert refused(f, A + path)[0] == "blocked_robots" and web.urls() == []
    assert refused(f, "https://b.example.org/x")[0] == "blocked_robots" and web.urls() == ["https://b.example.org/x"]


@pytest.mark.parametrize("path", ["/%" + "25" * 10 + "70rivate", "/%" + "25" * 5000 + "70rivate"])
def test_a_path_wrapped_too_many_times_is_not_opened(web, path):
    """푸는 횟수의 위를 넘으면 어디를 여는지 모르므로, 막은 규칙이 없어도 묻지 않는다(PR #478 검토 2)."""
    web.pages["https://b.example.org/x"] = httpx.Response(302, headers={"location": A + path})
    f = web.fetcher()
    assert refused(f, A + path)[1] == "열 수 없는 주소" and web.urls() == []
    assert refused(f, "https://b.example.org/x")[1] == "열 수 없는 주소" and web.urls() == ["https://b.example.org/x"]


def test_a_rule_wrapped_too_many_times_does_not_stop_the_others(web):
    web.robots["a.example.org"] = "User-agent: *\nDisallow: /%" + "25" * 20 + "70\nDisallow: /private"
    f = web.fetcher()
    assert f.get(A + "/open").status == 200 and refused(f, A + "/private")[0] == "blocked_robots"


@pytest.mark.parametrize("path, sent", [
    ("/private/../public", "/public"), ("/public/%2e%2e/open", "/public/%2e%2e/open"), ("/a//b", "/a//b"), ("/public/private", "/public/private"),
    ("/open?next=/../private", "/open?next=/../private"), ("/%6Fpen", "/%6Fpen"), ("/공개", "/%EA%B3%B5%EA%B0%9C")])
def test_a_path_that_leads_elsewhere_is_still_opened(web, path, sent):
    web.robots["a.example.org"] = "User-agent: *\nDisallow: /private"
    assert web.fetcher().get(A + path).status == 200 and web.urls() == [A + sent]


@pytest.mark.parametrize("rule, path, ok", [
    # RFC 9309 의 그림 4, 6
    ("Disallow: /foo/bar/ツ", "/foo/bar/%E3%83%84", False), ("Disallow: /foo/bar/%E3%83%84", "/foo/bar/%e3%83%84", False),
    ("Disallow: /foo/bar/%62%61%7A", "/foo/bar/baz", False), ("Disallow: /f-%2A.html", "/f-*.html", False), ("Disallow: /f-%2A.html", "/f-x.html", True),
    ("Disallow: /foo-%24", "/foo-$", False),
    # 규칙이 퍼센트로 적혀 있어도 허용한 곳은 그대로 열린다
    ("Disallow: /\nAllow: /a%2Fb", "/a%2Fb", True), ("Disallow: /\nAllow: /x?u=https%3A", "/x?u=https%3A%2F", True), ("Disallow: /\nAllow: /$", "/", True),
    # 폴더의 끝 빗금, 물음표를 퍼센트로 적은 것, UTF-8 이 아닌 글자
    ("Disallow: /private/", "/private//", False), ("Disallow: /private/", "/x/%2e%2e/private/%2e", False), ("Disallow: /private/", "/private", True),
    ("Disallow: /*?q=", "/a%3Fq=1", True), ("Disallow: /*?q=", "/a?%71=1", False),
    ("Disallow: /%B0%A1", "/%b0%a1", False), ("Disallow: /%B0%A1", "/%C7%D1", True), ("Disallow: /%B0%A1", "//%b0%a1", False),
    # 겹친 빗금을 적은 규칙은 적힌 그대로도 견주고, 받는 쪽이 점 구간을 풀지 않는 때도 본다
    ("Disallow: /*//", "/a//b", False), ("Disallow: /*//", "/a/b", True), ("Disallow: /비밀//", "/%EB%B9%84%EB%B0%80//x", False),
    ("Disallow: /private", "//private/%2e%2e/public", False),
    # 길이는 풀어 적은 글로 잰다. 같으면 허용
    ("Disallow: /비밀\nAllow: /%EB%B9%84", "/%EB%B9%84%EB%B0%80", False), ("Disallow: /%EB%B9%84\nAllow: /비밀", "/%EB%B9%84%EB%B0%80", True),
    ("Disallow: /private\nAllow: /%70rivate", "/private", True), ("Disallow: /%70rivate\nAllow: /private", "/private", True),
    ("Disallow: /f?qa\nAllow: /f?%71", "/f?qa", False), ("Disallow: /*ate$\nAllow: /%70%72%69", "/private", False)])
def test_rules_and_paths_are_compared_in_one_spelling(rule, path, ok):
    assert polite.Rules(f"User-agent: *\n{rule}").allows(path) is ok


def test_the_longer_rule_wins_by_what_it_means_not_by_how_it_is_written(web):
    """퍼센트로 길게 적은 짧은 허용이 더 긴 금지를 이기지 않는다(PR #478 검토 1)."""
    web.robots["a.example.org"] = "User-agent: *\nDisallow: /private\nAllow: /%70%72%69"
    web.pages["https://b.example.org/x"] = httpx.Response(302, headers={"location": A + "/private"})
    f = web.fetcher()
    assert refused(f, A + "/private")[0] == "blocked_robots" and web.urls() == []
    assert refused(f, "https://b.example.org/x")[0] == "blocked_robots" and web.urls() == ["https://b.example.org/x"]
    assert f.get(A + "/prize").status == 200


# 줄마다 같은 뜻의 규칙을 달리 적은 것. 첫 것이 표준의 적는 법이다
SAME_RULES = [
    ("/pri", "/%70%72%69", "/p%72i"), ("/private", "/%70rivate"), ("/private/open", "/private/%6f%70%65%6E"), ("/pri*", "/%70ri*"), ("/*ate$", "/*%61t%65$"),
    ("/%EB%B9%84", "/비", "/%eb%b9%84"), ("/%EB%B9%84%EB%B0%80", "/비밀", "/비%eb%b0%80"), ("/%EB%B9%84*x$", "/비*%78$"),
    ("/f%2A", "/f%2a", "/%66%2A"), ("/f%24a", "/f$a", "/%66%24%61"), ("/f*", "/%66*"),
    ("/f?q=", "/%66?%71="), ("/f?q=%EB%B9%84", "/f?q=비", "/f?%71=%eb%b9%84"), ("/*?", "/*?"), ("/", "/"), ("", "")]
SAME_PATHS = ["/private", "/%70rivate", "/private/open", "/prize", "/pri", "/%EB%B9%84", "/%eb%b9%84%EB%B0%80", "/%EB%B9%84%EB%B0%80/x", "/f*", "/f%2A", "/f$a", "/f%24a",
              "/f", "/f?q=1", "/f?%71=%eb%b9%84", "//private", "/x/%2e%2e/private", "/"]


def test_how_a_rule_is_written_never_changes_which_rule_wins():
    def answers(allow, disallow):
        rules = polite.Rules(f"User-agent: *\nDisallow: {disallow}\nAllow: {allow}")
        return [rules.allows(path) for path in SAME_PATHS]
    for allows in SAME_RULES:
        for disallows in SAME_RULES:
            want = answers(allows[0], disallows[0])
            for allow in allows:
                for disallow in disallows:
                    assert answers(allow, disallow) == want, (allow, disallow)


@pytest.mark.parametrize("text, ok", [
    ("User-agent: setup-research\nDisallow: /\n\nUser-agent: *\nAllow: /", False),
    ("User-agent: other\nDisallow: /", True), ("User-agent: a\nUser-agent: *\nDisallow: /", False),
    ("", True), ("User-agent: *\nDisallow:", True)])
def test_which_group_counts(text, ok):
    assert polite.Rules(text).allows("/x") is ok


@pytest.mark.parametrize("robots, ok", [(404, True), (403, True), (500, False), (503, False)])
def test_missing_robots(web, robots, ok):
    web.robots["a.example.org"] = robots
    f = web.fetcher()
    if ok:
        assert f.get("https://a.example.org/x").status == 200
    else:
        assert refused(f, "https://a.example.org/x")[0] == "blocked_robots" and web.urls() == []


@pytest.mark.parametrize("setting, delay, gap", [(2.0, None, 2.0), (None, "3", 3.0), (2.0, "5", 5.0), (4.0, "1", 4.0)])
def test_requests_keep_the_longer_interval(web, setting, delay, gap):
    web.robots["a.example.org"] = f"User-agent: *\nCrawl-delay: {delay}" if delay else 404
    f = web.fetcher(setting)
    for n in range(4):
        f.get(f"https://a.example.org/{n}")
        f.get(f"https://b.example.org/{n}") if setting else None
    times = [t for u, t in web.asked if "//a.example.org" in u]  # robots.txt 를 받은 것도 요청이다
    assert len(times) == 5 and all(b - a >= gap for a, b in zip(times, times[1:]))


def test_unknown_interval_means_do_not_open(web):
    assert refused(web.fetcher(None), "https://a.example.org/x") == ("blocked_rate", polite.NO_INTERVAL)
    assert web.urls() == []


def test_too_long_interval_and_stop_signal(web):
    web.robots["slow.example.org"] = "User-agent: *\nCrawl-delay: 600"
    assert "600초" in refused(web.fetcher(), "https://slow.example.org/x")[1]
    f = web.fetcher()
    web.clock.set()
    with pytest.raises(Stopped):
        f.get("https://a.example.org/x")


def test_told_to_slow_down_is_obeyed(web):
    web.pages["https://a.example.org/x"] = httpx.Response(429)
    f = web.fetcher()
    assert refused(f, "https://a.example.org/x") == ("blocked_rate", "요청 속도 제한에 걸림")
    before = len(web.asked)
    assert refused(f, "https://a.example.org/y")[1] == "요청 속도 제한에 걸림" and len(web.asked) == before


def test_redirect_obeys_the_next_site_too(web):
    web.pages["https://a.example.org/x"] = httpx.Response(302, headers={"location": "https://b.example.org/no"})
    web.robots["b.example.org"] = "User-agent: *\nDisallow: /no"
    assert refused(web.fetcher(), "https://a.example.org/x")[0] == "blocked_robots"
    assert web.urls() == ["https://a.example.org/x"]


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "[::1]", "192.168.0.3", "0.0.0.0"])
def test_inside_addresses_are_not_opened(host):
    f = polite.Fetcher(httpx.MockTransport(lambda r: pytest.fail("요청이 나감")))
    f.min_interval = 0
    assert refused(f, f"http://{host}/")


@pytest.mark.parametrize("url", ["ftp://a.example.org/x", "https://me:pw@a.example.org/", "file:///etc/passwd", "https:///x"])
def test_odd_addresses(web, url):
    assert refused(web.fetcher(), url) and web.asked == []


def test_api_sources(web):
    f = web.fetcher()
    papers, repos = openalex.search(f, "watering", 5), github.search(f, "plant", 5)
    assert [(p.name, p.url, p.line) for p in papers][0] == (
        "Watering Plants On Time", "https://openalex.org/W1", "Watering Plants On Time - 2024 article")
    assert len(papers) == 2  # 주소가 이상한 것은 버림
    assert repos[2].line == "demo/plant-leaf-look" and repos[0].url == "https://github.com/demo/plant-calendar"
    assert openalex.read(f, "https://openalex.org/W1").startswith("Watering")
    # 저장소를 여는 것은 README 를 받는 것이다. 검색이 알려 준 한 줄이 그 저장소의 것이면 그대로 쓴다
    assert github.read(f, "https://github.com/demo/rain-check") == "demo/rain-check - Plant calendar"
    assert github.read(f, "https://github.com/demo/rain-check", "demo/rain-check - 비 확인") == "demo/rain-check - 비 확인"
    assert github.read(f, "https://github.com/demo/rain-check", "other/rain-check - 남의 것") == "demo/rain-check - Plant calendar"
    assert openalex.read(f, repos[0].url) is None and github.read(f, "https://github.com/demo/x/issues/1") is None


def test_page_gives_title_and_matching_links_only(web):
    title, found = page.links(web.fetcher(), "https://a.example.org/", "화분에 물", 5)
    assert title == "화분 모음 - 화분 이야기를 모은 곳"
    assert [(x.name, x.url) for x in found] == [("화분 물 주기 표", "https://a.example.org/pots/1"),
                                                ("다른 화분 글", "https://other.example.org/a")]
    assert "비밀 본문" not in title + "".join(x.line for x in found)


# --- 판정할 때 읽는 실제 내용 ---------------------------------------------------

def test_content_of_each_source(web):
    f = web.fetcher()
    assert content.read(f, "https://openalex.org/W1", 500) == (
        "초록", "We schedule watering from soil readings; the schedule saves water.")
    what, text = content.read(f, "https://github.com/demo/plant-calendar", 500)
    assert what == "README" and "Reminds you when each plant needs water, using the weather of the day." in text
    assert not any(x in text for x in ("img.example.org", "숨은 말", "secret-command", "http"))
    web.pages["https://a.example.org/x"] = httpx.Response(200, html="<title>제목</title><nav>차림표</nav><script>var x</script>"
                                                                    f"<p>{'본문 글이다. ' * 10}</p><footer>바닥글</footer>")
    what, text = content.read(f, "https://a.example.org/x", 500)
    assert what == "본문" and text.startswith("본문 글이다.") and not any(x in text for x in ("제목", "차림표", "var x", "바닥글"))


def test_content_is_optional(web):
    """읽지 못하면 까닭이 무엇이든 한 줄로 판정한다."""
    f, nothing = web.fetcher(), (content.LINE_ONLY, "")
    web.robots["no.example.org"] = "User-agent: *\nDisallow: /"
    web.pages |= {"https://a.example.org/pdf": httpx.Response(200, text="%PDF-1.7 " + "x" * 200),
                  "https://a.example.org/short": httpx.Response(200, html="<p>짧음</p>"),
                  "https://raw.githubusercontent.com/demo/none/HEAD/README.md": httpx.Response(404)}
    for url in ("https://no.example.org/x", "https://a.example.org/pdf", "https://a.example.org/short",
                "https://github.com/demo/none", None):
        assert content.read(f, url, 500) == nothing
    asked = len(web.asked)
    assert content.read(f, "https://b.example.org/x", 0) == nothing and len(web.asked) == asked


@pytest.mark.parametrize("text, tokens", [("word " * 1000, 100), ("한글 글자 " * 1000, 100), ("x" * 5000, 100)])
def test_cut_keeps_under_the_share(text, tokens):
    assert tokens * 0.9 < content.cost(content.cut(text, tokens)) <= tokens
    assert content.cut("짧은 글", tokens) == "짧은 글"


def test_opening_always_asks_and_only_content_reuses(web):
    f, url = web.fetcher(), "https://a.example.org/x"
    page.read(f, url)
    page.content(f, url)
    assert web.urls() == [url]  # 방금 연 것을 판정하려고 다시 묻지 않음
    page.read(f, url)
    assert web.urls() == [url] * 2
    web.clock.now += polite.KEEP_SECONDS + 1
    page.content(f, url)
    assert web.urls() == [url] * 3
    for n in range(polite.KEEP_PAGES + 5):
        page.read(f, f"{url}/{n}")
    assert len(f._kept) == polite.KEEP_PAGES


# --- 자료 모음과 모델 모음 -------------------------------------------------------

def test_hub_shelves(web):
    f = web.fetcher()
    data, models = huggingface.DATASETS.search(f, "pot", 5), huggingface.MODELS.search(f, "leaf", 5)
    # 신청해야 받는 것과 이름이 이상한 것은 빠진다
    assert [(d.name, d.url, d.line) for d in data] == [
        ("pot-moisture", "https://huggingface.co/datasets/demo/pot-moisture", "demo/pot-moisture - Pot Moisture for plant watering")]
    assert [(m.name, m.url, m.line) for m in models] == [
        ("plant-leaf-model", "https://huggingface.co/demo/plant-leaf-model", "demo/plant-leaf-model - image-classification, mit")]
    assert huggingface.read(f, data[0].url) == "demo/pot-moisture - 화분 자료"
    assert content.read(f, data[0].url, 500) == ("README", "# Card Soil moisture readings of forty pots over one year.")
    assert "https://huggingface.co/datasets/demo/pot-moisture/raw/main/README.md" in web.urls()


@pytest.mark.parametrize("url", ["https://huggingface.co/datasets", "https://huggingface.co/docs/hub", "https://huggingface.co/spaces/a/b",
                                 "https://huggingface.co/datasets/demo", "https://huggingface.co/demo/x/tree/main", "https://github.com/demo/x"])
def test_hub_leaves_other_pages_alone(web, url):
    assert huggingface.read(web.fetcher(), url) is None and web.asked == []


def test_hub_strange_answer_is_blocked(web):
    web.pages["https://huggingface.co/api/datasets/demo/x?expand%5B%5D=gated&expand%5B%5D=description"] = httpx.Response(200, text="<html>")
    with pytest.raises(Blocked):
        huggingface.read(web.fetcher(), "https://huggingface.co/datasets/demo/x")
