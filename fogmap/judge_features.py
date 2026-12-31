"""판정 모델의 더하는 피처: 이름으로 켜고 끄는 자리와, 새는 답을 막는 검사(결정 076). 임베딩 특징 옆에 칸으로 붙음.

새 피처 넣는 법
    @feature("이름")
    def 이름(ask, history):          # ask: 목적·후보·종류·분야·달(누구의 것인지와 정답은 없음)
        others = history.others(ask)  # 볼 수 있는 다른 프로젝트들. 쓴 기록은 꼭 이것으로만 봄
        return 숫자 또는 None          # None 은 '기록 없음'

- 피처 하나가 두 칸: 값(기록 없음이면 0), '기록 없음' 표시(1 이면 없음). 0 과 '모름'이 섞이지 않게 함
- others 는 자신과 같은 논문·같은 목적을 빼고, earlier_only 면 먼저 나온 프로젝트만 줌(달이 같거나 모르면 뺌)
- table 은 값을 내기 전에 check_leaks 를 먼저 돌림. 자신의 기록이나 나중 프로젝트를 바꿨을 때 값이 달라지면 멈춤
"""
import math
import random
import re
from collections import namedtuple

from fogmap import judge_compare as jc
from fogmap import judge_hard as jh
from fogmap import judge_pack as jp

Ask = namedtuple("Ask", "purpose candidate kind domain month chosen", defaults=((),))  # chosen: 사용자가 이미 고른 같은 종류의 이름 열쇠들
Project = namedtuple("Project", "group purpose domain month used")  # used: {(종류, 이름 열쇠)}
FEATURES = {}
CHECKED = 60  # 검사에 쓰는 줄 수(피처마다)
VECTORS = {}  # 목적 글 → 길이 1 벡터. 재는 쪽이 채움
PUBLIC = {}   # (종류, 이름 열쇠) → 공개 목록의 한 줄 설명. 재는 쪽이 채움


class LeakError(Exception):
    pass


def feature(name):
    def add(fn):
        if name in FEATURES:
            raise ValueError(f"이미 있는 피처: {name}")
        FEATURES[name] = fn
        return fn
    return add


def names_of(text):
    """'a,b' → ['a', 'b']. 빈 글이면 모두 끔. 모르는 이름이면 멈춤"""
    names = [n.strip() for n in (text or "").split(",") if n.strip()]
    bad = [n for n in names if n not in FEATURES]
    if bad or len(set(names)) != len(names):
        raise ValueError(f"모르거나 두 번 적은 피처: {bad or names} (있는 것: {sorted(FEATURES)})")
    return names


def group_of(purpose):
    """같은 논문·같은 목적은 한 프로젝트로 봄"""
    return jp.paper_title(purpose) or purpose


class History:
    """누가 무엇을 썼나. 학습 줄의 정답(label 1)만으로 만듦"""

    def __init__(self, projects, earlier_only=True):
        self.projects, self.earlier_only, self.cache = tuple(projects), earlier_only, {}

    @classmethod
    def of(cls, lines, earlier_only=True):
        """lines: {purpose, candidate, label, kind, domain, month}"""
        by = {}
        for r in lines:
            if r["label"] == 1:
                g = group_of(r["purpose"])
                p = by.setdefault(g, Project(g, r["purpose"], r["domain"], r.get("month"), set()))
                p.used.add((r["kind"], jc.cand_name(r["candidate"])))
        return cls([by[g] for g in sorted(by)], earlier_only)

    def others(self, ask):
        own = group_of(ask.purpose)
        got = (p for p in self.projects if p.group != own and p.purpose != ask.purpose)
        if not self.earlier_only:
            return list(got)
        return [p for p in got if ask.month and p.month and p.month < ask.month]

    def replaced(self, group, new):
        """group 을 빼고 new(프로젝트들)를 더한 기록"""
        return History([p for p in self.projects if p.group != group] + list(new), self.earlier_only)


def ask_of(row):
    return Ask(row["purpose"], row["candidate"], row["kind"], row["domain"], row.get("month"), tuple(row.get("chosen") or ()))


def tampered(ask, history):
    """값이 달라지면 안 되는 기록들: (무엇을 바꿨나, 바꾼 기록)"""
    own, key = group_of(ask.purpose), (ask.kind, jc.cand_name(ask.candidate))
    me = Project(own, ask.purpose, ask.domain, ask.month, set())
    yield "자신의 기록을 지움", history.replaced(own, [])
    yield "자신이 이 후보를 썼다고 바꿈", history.replaced(own, [me._replace(used={key})])
    yield "자신이 다른 것만 썼다고 바꿈", history.replaced(own, [me._replace(used={(ask.kind, "다른 것")})])
    if history.earlier_only:
        for month in (ask.month or "9999-12", "9999-12", None):  # 같은 달, 나중, 모름
            late = Project("나중 프로젝트", ask.purpose + " 나중", ask.domain, month, {key})
            if ask.purpose in VECTORS:  # 목적이 똑같이 닮은 것으로 둠: 가까운 곳만 보는 피처도 걸리게
                VECTORS[late.purpose] = VECTORS[ask.purpose]
            for domain in (ask.domain, "다른 분야"):
                yield "먼저 나오지 않은 프로젝트를 더함", history.replaced(late.group, [late._replace(domain=domain)])


def check_leaks(names, rows, history, seed=0):
    """켠 피처마다 줄을 뽑아, 보면 안 되는 기록을 바꿔도 값이 그대로인지 봄. 달라지면 LeakError"""
    rows = sorted(rows, key=lambda r: (r["purpose"], r["candidate"]))
    # 학습 줄이면 정답인 줄을 꼭 넣음: 자신의 기록을 보는 피처는 거기서 드러남
    mine = [r for r in rows if r.get("label") == 1]
    rng = random.Random(seed)
    some = rng.sample(mine, min(CHECKED // 2, len(mine))) + rng.sample(rows, min(CHECKED // 2, len(rows)))
    for r in some if names else ():
        ask = ask_of(r)
        values = [FEATURES[name](ask, history) for name in names]
        for what, other in tampered(ask, history):  # 바꾼 기록 하나를 모든 피처가 함께 씀(가까운 차례를 한 번만 셈)
            for name, value in zip(names, values):
                if FEATURES[name](ask, other) != value:
                    raise LeakError(f"피처 {name}: {what} → 값이 달라짐(답이 샘)")


def table(names, rows, history, testing, blank=0.0, seed=0):
    """줄마다 [값, 기록 없음, 값, 기록 없음, …]. names 가 비면 빈 줄들.
    testing: 재는 줄이면 True. 이때 재는 프로젝트가 기록에 있기만 해도 멈춤
    blank: 가르칠 때 이 비율만큼 일부러 '기록 없음'으로 비움(처음 보는 후보에 버티게). 재는 줄에는 쓸 수 없음"""
    if n := sum(jc.cand_name(r["candidate"]) in (r.get("chosen") or ()) for r in rows):
        raise LeakError(f"이미 고른 것에 묻는 후보가 들어 있음 {n}줄")
    if testing:
        if blank:
            raise ValueError("재는 줄은 비우지 않음")
        asked = {group_of(r["purpose"]) for r in rows}
        if n := sum(p.group in asked for p in history.projects):
            raise LeakError(f"재는 프로젝트 {n}곳이 기록에 있음")
    check_leaks(names, rows, history, seed)
    rng, out = random.Random(seed), []
    for r in rows:
        line = []
        for name in names:
            v = FEATURES[name](ask_of(r), history)
            if blank and rng.random() < blank:
                v = None
            line += [0.0, 1.0] if v is None else [float(v), 0.0]
        out.append(line)
    return out


# ---------- 피처 ----------

@feature("overlap")
def overlap(ask, history):
    """후보 이름의 낱말이 목적 글에 든 비율(#279 에서 이미 재 봄, 신경망에는 뚜렷한 도움 없음)"""
    w = jh.words(jc.cand_name(ask.candidate))
    return len(w & jh.words(ask.purpose)) / max(len(w), 1)


def users_of(ask, history):
    """같은 분야에서 같은 종류를 하나라도 쓴, 볼 수 있는 다른 프로젝트들(목적이 가까운 차례). 같은 물음이면 한 번만 셈"""
    key = (ask.purpose, ask.kind, ask.domain, ask.month)
    if key not in history.cache:
        got = [p for p in history.others(ask) if p.domain == ask.domain and any(k == ask.kind for k, _ in p.used)]
        if VECTORS and ask.purpose in VECTORS:
            me = VECTORS[ask.purpose]
            near = {p.group: float(me @ VECTORS[p.purpose]) if p.purpose in VECTORS else -1.0 for p in got}
            got.sort(key=lambda p: (-near[p.group], p.group))
        history.cache[key] = got
    return history.cache[key]


def near(k, by_rank):
    """목적이 가장 비슷한 k곳이 이 후보를 쓴 비율. 볼 수 있는 어느 곳도 쓴 적이 없으면 기록 없음"""
    def share(ask, history):
        want, seen = (ask.kind, jc.cand_name(ask.candidate)), users_of(ask, history)
        if not any(want in p.used for p in seen):
            return None
        w = [1 / (i + 1) if by_rank else 1.0 for i in range(min(k, len(seen)))]
        return sum(x for x, p in zip(w, seen) if want in p.used) / sum(w)
    return share


for _k in (5, 10, 20):
    for _r in (False, True):
        feature(f"near{_k}{'r' if _r else ''}")(near(_k, _r))


@feature("together")
def together(ask, history):
    """이미 고른 것마다, 그것을 쓴 곳 가운데 이 후보도 쓴 비율. 그 평균"""
    want, seen = (ask.kind, jc.cand_name(ask.candidate)), users_of(ask, history)
    if not any(want in p.used for p in seen):
        return None
    got = []
    for c in ask.chosen:
        users = [p for p in seen if (ask.kind, c) in p.used]
        if users:
            got.append(sum(want in p.used for p in users) / len(users))
    return sum(got) / len(got) if got else None


def wrote(ask, history):
    """이 후보를 쓴, 볼 수 있는 연구들(목적이 가까운 차례)"""
    want = (ask.kind, jc.cand_name(ask.candidate))
    return [p for p in users_of(ask, history) if want in p.used]


@feature("popular")
def popular(ask, history):
    """앞선 연구 몇 곳이 썼나(로그). 쓴 곳이 없으면 기록 없음"""
    n = len(wrote(ask, history))
    return math.log1p(n) if n else None


def month_number(month):
    return int(month[:4]) * 12 + int(month[5:7])


@feature("recent")
def recent(ask, history):
    """가장 최근에 쓴 앞선 연구와의 거리(달, 로그)에 마이너스. 클수록 요즘. 때를 모르면 기록 없음"""
    when = [p.month for p in wrote(ask, history) if p.month]
    return -math.log1p(max(month_number(ask.month) - month_number(max(when)), 0)) if when and ask.month else None


@feature("best")
def best(ask, history):
    """이 후보를 쓴 앞선 연구 가운데 목적이 가장 닮은 하나와의 닮은 정도"""
    near_first = [p for p in wrote(ask, history) if p.purpose in VECTORS]
    return float(VECTORS[ask.purpose] @ VECTORS[near_first[0].purpose]) if near_first and ask.purpose in VECTORS else None


@feature("elsewhere")
def elsewhere(ask, history):
    """다른 분야의 앞선 연구가 이 후보를 쓴 적이 있으면 1, 가진 기록에 없으면 0. 볼 수 있는 다른 분야 연구가 없으면 기록 없음"""
    key = ("다른 분야", group_of(ask.purpose), ask.purpose, ask.domain, ask.month)
    if key not in history.cache:
        seen = [p for p in history.others(ask) if p.domain != ask.domain]
        history.cache[key] = frozenset(u for p in seen for u in p.used) if seen else None
    used = history.cache[key]
    return None if used is None else float((ask.kind, jc.cand_name(ask.candidate)) in used)


def about(kind, key):
    """공개 목록의 한 줄 설명. 끝에 붙은 목록 이름은 뗌. 없으면 빈 글"""
    return re.sub(r"\s*\b(pypi|npm)$", "", PUBLIC.get((kind, key), "")).strip()


@feature("desc")
def desc(ask, history):
    """목적 글과 후보 설명 글의 닮은 정도. 설명이 없으면 기록 없음"""
    text = about(ask.kind, jc.cand_name(ask.candidate))
    return float(VECTORS[ask.purpose] @ VECTORS[text]) if text in VECTORS and ask.purpose in VECTORS else None


def is_kind(kind):
    return lambda ask, history: float(ask.kind == kind)


for _kind in jh.KINDS:
    feature(f"kind_{_kind}")(is_kind(_kind))


# 정리된 칸: 칸 이름 → {값: (목적 글의 우리말 낱말, 후보 이름과 설명의 영문 낱말)}
FIELDS = {
    "task": {
        "나누기": ("분류|종류를|종류로|종류별|나누고|나누어|가려내|구별", r"classif|recognition|identif|categor"),
        "찾기": ("찾아내|찾고|찾아|골라내", r"detect|retriev|search|locali[sz]|recogni[sz]"),
        "표시": ("모양대로|표시하고|표시를|칠하|테두리|경계", r"segment|mask|footprint|delineat"),
        "예측": ("예측|추정|알아내고|재고|어림", r"predict|forecast|regress|estimat|inference|posterior|bayesian"),
        "만들기": ("만들어 내|그려 내|만들고", r"generat|synthes|diffusion|gan\b|adversarial|rendering|simulat"),
        "되살리기": ("되살|지우|잡음|채우|또렷|메우", r"denois|super-resolution|reconstruct|inpaint|deconvol|imputation|restor|removal"),
        "묶기": ("비슷한 것끼리|묶고|묶어|간추", r"cluster|dimension|embedding|representation|unsupervised|compress"),
        "보기": ("화면|눈으로|눌러|웹", r"visuali|plot|dashboard|interactive|chart|browser|widget|\bui\b"),
    },
    "data": {
        "사진": ("사진|영상|그림|카메라", r"image|vision|visual|video|pixel|photo|object detection|segment"),
        "시간 기록": ("밝기 변화|밝기 기록|시간에 따|기록을|신호|파형|주기", r"time[- ]series|temporal|sequence|signal|waveform|recurrent|light curve|audio"),
        "스펙트럼": ("스펙트럼|색깔별 빛|빛을 잘게", r"spectr"),
        "글": ("글로|글을|언어 모델|대화|낱말|말로", r"language|text|token|\bnlp\b|question|word"),
        "입체": ("입체|자세를|높이|거리를 재", r"\b3d\b|pose|depth|point cloud|mesh|stereo|geometry"),
        "이어진 자료": ("이어진|관계를|그물", r"graph|network analysis|node"),
        "확률": ("가능성|불확실|확률", r"bayes|probabil|sampling|mcmc|monte carlo|posterior|uncertainty|density"),
        "하늘 자료": ("별|은하|망원경|천체", r"astro|telescope|galax|cosmolog|stellar|celestial|fits\b|sky"),
    },
    "lang": {
        "웹": ("웹|브라우저|화면을", r"npm|javascript|react|browser|css|html"),
        "파이썬": ("파이썬", r"python|pypi"),
    },
}
SIDES = {f: {v: (re.compile(a), re.compile(b, re.I)) for v, (a, b) in vs.items()} for f, vs in FIELDS.items()}


def field_of(name):
    """목적 글에서 뽑은 값과 후보에서 뽑은 값이 하나라도 겹치면 1, 안 겹치면 0, 한쪽이라도 못 뽑으면 기록 없음"""
    def fit(ask, history):
        about = f"{ask.candidate} {PUBLIC.get((ask.kind, jc.cand_name(ask.candidate)), '')}"
        mine = {v for v, (a, _) in SIDES[name].items() if a.search(ask.purpose)}
        its = {v for v, (_, b) in SIDES[name].items() if b.search(about)}
        return float(bool(mine & its)) if mine and its else None
    return fit


for _f in FIELDS:
    feature(f"fit_{_f}")(field_of(_f))
