"""저장소·자료·모델을 찾는 검색어 다듬기 (FR-019). 언어 모델은 부르지 않는다.

GitHub 와 Hugging Face 의 검색은 낱말을 모두 담은 것만 찾는다. 그래서 길면 0건이 된다(2026-12-22 잰 것: 'impact crater identification
software for lunar surface images' 0건, 'lunar crater detection' 175건). 논문 목록은 긴 말도 찾아 주므로 줄이지 않는다.

    words = short("NASA Lunar Reconnaissance Orbiter (LRO) impact crater mapping techniques", ["lunar", "crater"])
    text(words)      'Lunar crater impact'     중요한 것부터 셋까지
    shrink(words)    낱말 하나를 뺀 것. 하나만 남았으면 빈 목록
"""
import re
from collections import Counter

MOST = 3
WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#-]*")
KOREAN = re.compile(r"[가-힣]{2,}")
HANGUL = re.compile(r"[가-힣ㄱ-ㅎ]")
NAMED = re.compile(r"((?:[A-Z][\w-]*\s+){2,7})\(([A-Z]{2,7})\)")  # Lunar Reconnaissance Orbiter (LRO)

# 어느 저장소에나 붙는 말과 잇는 말. 찾는 데 도움이 되지 않으면서 결과를 0건으로 만든다
WEAK = frozenset("""a an and as at by for from in into of on or per the to via with without using use used based how what which that this its
tool toolkit software program application app open source opensource free library package module framework platform system solution project code
repository repo github huggingface pypi python api dataset database corpus technique method methodology approach algorithm implementation
technology resource tutorial example guide best top latest new modern recent current existing available popular eg etc ie e g i""".split())
ORGS = frozenset("""nasa esa jaxa isro noaa usgs nist jpl kari kasi google microsoft meta facebook openai anthropic ibm amazon aws apple nvidia intel
kaggle deepmind samsung naver kakao university institute agency""".split())
# 뜻은 있으나 무엇을 만드는지는 말해 주지 않는 말. 더 뚜렷한 낱말이 있을 때 먼저 뺀다
MILD = frozenset("""ai ml machine deep learning neural network model data image imagery picture photo surface detection detect detector identification
recognition classification segmentation analysis analytic processing mapping map visualization visual tracking monitoring prediction estimation
automated automatic automation efficiency efficient real-time realtime notification alert accuracy performance statistical fundamental pattern
detecting identifying finding change metric benchmark criteria evaluation time management collaborative service web online mobile science scientific research space general guideline ethics""".split())

# 구상에 흔해 무엇을 만드는지는 말해 주지 않는 우리말
MILD_KOREAN = frozenset("서비스 프로그램 자료 데이터 사진 이미지 영상 분석 탐지 감지 비교 자동 관리 기록 알림 알리기 만들기 찾기 보기 새로 하는 있는 위한 통해".split())


def stem(word: str) -> str:
    """여러 개를 뜻하는 꼬리만 뗀다. crater 와 craters 를 같게 본다."""
    low = word.lower()
    if len(low) > 4 and low.endswith("ies"):
        return low[:-3] + "y"
    return low[:-1] if len(low) > 3 and low.endswith("s") and not low.endswith(("ss", "us", "is")) else low


def purpose_words(said: list[str]) -> list[str]:
    """목적을 나타내는 낱말. 어느 일에나 붙는 말은 목적을 가리지 못하므로 뺀다."""
    found = [stem(w) for text in said for w in WORD.findall(text)]
    return [w for w in dict.fromkeys(found) if w not in WEAK | ORGS | MILD and len(w) > 1][:4]


def short(query: str, purpose: list[str] = ()) -> list[str]:
    """영어 낱말 셋까지, 중요한 것부터. 뚜렷한 낱말이 하나도 없으면(한국어만, 뜻이 약한 말만) 빈 목록."""
    named = {stem(w) for m in NAMED.finditer(query) for w in (m[1].split()[-len(m[2]):])
             if [x[0] for x in m[1].split()[-len(m[2]):]] == list(m[2])}
    words = {stem(w): w for w in reversed(WORD.findall(re.sub(r"\([^)]*\)", " ", query)))}
    kept = [k for k in reversed(words) if len(k) > 1 and k not in WEAK | ORGS and (k not in named or k in purpose)]
    if all(k in MILD for k in kept):
        return []
    kept.sort(key=lambda k: (k not in purpose, k in MILD))
    return [words[k] for k in kept[:MOST]]


def shrink(words: list[str]) -> list[str]:
    """가장 덜 중요한 것을 뺀다. 하나만 남길 때는 긴 쪽. 짧은 낱말은 다른 뜻으로도 많이 쓰인다."""
    if len(words) == 2:
        clear = [w for w in words if stem(w) not in MILD] or words
        return [max(clear, key=len)]
    return words[:-1] if len(words) > 1 else []


def about(query: str, purpose: list[str]) -> bool:
    """목적의 낱말이 든 검색어인가. 목적을 모르거나 영어가 아니면 가리지 않는다."""
    said = {stem(w) for w in WORD.findall(query)}
    return not purpose or not said or bool(said & set(purpose))


def overlap(title: str, asked: Counter, want: str) -> tuple[int, int]:
    """제목이 목적과 겹치는 정도. asked: 이 조사가 찾은 검색어의 낱말과 나온 횟수. 여러 검색어에 거듭 나온 낱말일수록 목적에 가깝다."""
    said = {stem(w) for w in WORD.findall(title)}
    strong = sum(asked[w] for w in said if w not in MILD) + sum(k in title for k in set(KOREAN.findall(want)))
    return strong, sum(w in asked for w in said)


def asked_words(queries: list[str]) -> Counter:
    return Counter(k for q in queries for k in {stem(w) for w in WORD.findall(q)} if len(k) > 1 and k not in WEAK | ORGS)


# 하는 일을 나타내는 말. 같은 일을 하는 서비스인지 볼 때만 쓴다. 줄 하나가 한 가지 일이다
TASKS = tuple((frozenset(en.split()), tuple(ko.split())) for en, ko in (
    ("detect detection detecting detector identify identification identifying recognition recognize finder", "탐지 감지 찾아내 찾기 찾는 인식 식별"),
    ("compare comparison comparing change changes diff difference differencing", "비교 견주 견줘 달라진 바뀐 변화 새로"),
    ("classify classification classifier labeling sorting", "분류 가르"), ("segment segmentation", "분할"),
    ("predict prediction predicting forecast forecasting estimate estimation", "예측 예보 추정"),
    ("track tracking tracker monitor monitoring", "추적 관찰 지켜보"), ("recommend recommendation recommender", "추천"),
    ("remind reminder reminders notify notification alert alerts schedule scheduling scheduler", "알림 알려 알리 일정"),
    ("map mapping mapper", "지도"), ("count counting counter measure measurement measuring", "세기 세는 측정 재기 재는"),
    ("translate translation translator", "번역"), ("summarize summary summarization", "요약"), ("generate generation generator", "생성"),
    ("search searching retrieval", "검색"), ("log logging record recording recorder diary journal", "기록")))


def tasks(text: str) -> set[int]:
    """글에 나온 하는 일들(TASKS 의 번호)."""
    said = {w for part in WORD.findall(text) for w in re.split(r"[-_]", part.lower())}
    said |= {w.lower() for w in re.findall(r"[A-Z]?[a-z]+", text)}  # LunarCraterDetection
    return {n for n, (en, ko) in enumerate(TASKS) if said & en or any(k in text for k in ko)}


# 무엇을 찾는지를 바꾸지 않는 말. 지표(metric)나 개념(fundamental)처럼 자리를 가르는 말은 넣지 않는다
FILLER = frozenset("data image imagery picture photo surface automated automatic automation efficient efficiency science scientific research space".split())
LEARNING = frozenset("ai ml machine deep learning neural network".split())


def gist(query: str) -> frozenset[str]:
    """물음의 알맹이. 하는 일의 다른 표현은 "=번호" 하나로, 학습을 뜻하는 말은 "=ai" 하나로 모은다."""
    kept = set()
    for word in (w.lower() for w in WORD.findall(query)):
        root = stem(word)
        task = next((n for n, (en, _) in enumerate(TASKS) if word in en or root in en), None)
        if root in LEARNING:
            kept.add("=ai")
        elif task is not None:
            kept.add(f"={task}")
        elif len(root) > 1 and root not in WEAK | ORGS | FILLER:
            kept.add(root)
    return frozenset(kept)


def core(asked: list[tuple[str, bool]]) -> set[str]:
    """그 조사가 찾는 것을 나타내는 낱말. asked: (검색어, 다른 이름으로 찾은 것인가).
    서로 다른 검색어 둘 이상에 나온 뚜렷한 낱말과, 다른 분야가 부르는 이름의 낱말이다. 하나뿐이면 나온 것을 모두 쓴다."""
    counts = asked_words([q for q, _ in asked])
    clear = {w for w in counts if w not in MILD}
    often = {w for w in clear if counts[w] > 1}
    return often | {w for w in asked_words([q for q, other in asked if other]) if w in clear} if often else clear


def closeness(text: str, words: set[str], want: str) -> int:
    """이름과 한 줄에 목적의 낱말이 몇이나 있나."""
    said = {stem(w) for part in WORD.findall(text) for w in re.split(r"[-_]", part)} | {stem(w) for w in WORD.findall(text)}
    joined = "".join(re.findall(r"[a-z0-9]+", text.lower()))
    return sum(w in said or len(w) > 3 and w in joined for w in words) + sum(k in text for k in _korean(want))


def _korean(want: str) -> set[str]:
    """구상의 뚜렷한 우리말. 조사가 붙은 말("화분에")은 떼고 본다."""
    found = {w for w in KOREAN.findall(want) if not any(w.startswith(m) for m in MILD_KOREAN)}
    return {w[:-1] if len(w) > 2 and w[-1] in "에을를이가은는의와과로도" else w for w in found}
