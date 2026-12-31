"""우리말 풀이의 규칙: 무엇을 어떻게 풀지와, 받은 답을 써도 되는지 (M08). DB 와 언어 모델을 모른다.

작은 모델은 없는 숫자를 넣거나 이름을 소리 나는 대로 바꾸곤 한다. 의심스러우면 버린다. 버리면 원문만 보이므로 잃는 것이 적다.
뜻이 틀린 번역은 여기서 알 수 없다. 그래서 화면에 저절로 만든 풀이라고 적고, 원래 이름을 늘 위에 크게 둔다.
"""
import re
from typing import Literal

Way = Literal["translate", "describe"]
LONGEST = {"translate": 120, "describe": 60}
LONG_NAME = 5  # 낱말이 이만큼이면 고유명사가 아니라 뜻이 있는 제목으로 본다 [추론]
PAPERS = re.compile(r"https?://([\w.-]+\.)?(openalex\.org|arxiv\.org|doi\.org|europepmc\.org|epo\.org)/", re.I)
HANGUL = re.compile(r"[가-힣]")
OTHER_SCRIPT = re.compile(r"[぀-ヿ一-鿿Ѐ-ӿ]")  # 작은 모델이 섞어 쓰는 일본어, 한자, 러시아 글자
WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
USED = re.compile(r"(비슷한|이번에 본) 공개 프로젝트 \d+곳 가운데 \d+곳이 씀.*")  # 우리가 붙인 근거. 무엇인지는 말해 주지 않는다
CAMEL = re.compile(r"[a-z][A-Z]|[A-Za-z]\d|[A-Z]{2,}[a-z]")  # DeepMoon, YOLOv8, NASAdem: 만든 사람이 지은 이름


def way(name: str, line: str, url: str) -> Way | None:
    """뜻을 옮길지(논문, 긴 이름), 무엇인지 한마디로 적을지(도구, 자료). 풀 것이 없거나 지어내야 하면 None."""
    if HANGUL.search(name) or not re.search(r"[A-Za-z]{2}", name) or not url.startswith(("http://", "https://")):
        return None  # 이미 우리말, 글자가 아닌 이름, 사람이 적어 넣어 바깥 근거가 없는 이름
    if PAPERS.match(url) or len(name.split()) >= LONG_NAME:
        return "translate"
    return "describe" if about(name, line) else None  # 이름만 보고 무엇인지 적게 하면 지어낸다


def about(name: str, line: str) -> str:
    """찾을 때 받은 한 줄에서 이름을 뺀 설명. 이름뿐이면 빈 글."""
    head, dash, rest = line.partition(" - ")
    said = USED.sub("", rest if dash and name.lower() in head.lower() else line)
    return "" if len(WORD.findall(said)) + len(HANGUL.findall(said)) < 3 or said.strip().lower() == name.lower() else said.strip()[:200]


def fault(how: Way, name: str, line: str, said: str) -> str | None:
    """받은 답을 쓰지 못하는 까닭. 써도 되면 None."""
    source = name if how == "translate" else f"{name} {about(name, line)}"
    if not HANGUL.search(said):
        return "우리말이 아님"
    if len(said) > LONGEST[how]:
        return "너무 김"
    if OTHER_SCRIPT.search(said):
        return "다른 나라 글자가 섞임"
    if set(_numbers(said)) - set(_numbers(source)):
        return "원문에 없는 숫자"
    known = {w.lower() for w in WORD.findall(source)}
    if any(w.lower() not in known and f"{w.lower()}s" not in known for w in WORD.findall(said)):
        return "원문에 없는 이름"
    coined = _coined(name)
    if how == "translate" and {c.lower() for c in coined} - {w.lower() for w in WORD.findall(said)}:
        return "고유명사가 사라짐"
    if any(_sounds_like(c, w) for c in ([name] if len(name.split()) == 1 else coined) for w in re.findall(r"[가-힣]+", said)):
        return "이름을 소리 나는 대로 적음"
    return None


def _numbers(text: str) -> list[str]:
    return [n.replace(",", "") for n in NUMBER.findall(text)]


def _coined(name: str) -> list[str]:
    """번역하면 안 되는 것이 분명한 낱말. 온통 대문자인 제목에서는 가릴 수 없고, CNNs 는 줄임말의 여럿이라 뺀다."""
    return [] if name.isupper() else [w for w in WORD.findall(name) if CAMEL.search(w) and not w.removesuffix("s").isupper()]


# 소리 나는 대로 적었는지는 닿소리의 차례로 본다. Astropy 와 아스트로파이는 둘 다 s-t-l-p
_LATIN = {**dict.fromkeys("bpfv", "p"), **dict.fromkeys("ckqg", "k"), **dict.fromkeys("dt", "t"), **dict.fromkeys("lr", "l"), "j": "j", "z": "j",
          "m": "m", "n": "n", "s": "s", "x": "ks"}
_FIRST = ("k", "k", "n", "t", "t", "l", "m", "p", "p", "s", "s", "", "j", "j", "j", "k", "t", "p", "")
_LAST = ("", "k", "k", "k", "n", "n", "n", "t", "l", "l", "l", "l", "l", "l", "l", "l", "m", "p", "p", "t", "t", "n", "t", "t", "k", "t", "p", "t")


def _sounds_like(name: str, word: str) -> bool:
    ours = _once("".join(_LATIN.get(c, "") for c in name.lower()))
    said = _once("".join(_FIRST[n // 588] + _LAST[n % 28] for n in (ord(c) - 0xAC00 for c in word)))
    return len(ours) >= 3 and said.startswith(ours)


def _once(sounds: str) -> str:
    return re.sub(r"(.)\1+", r"\1", sounds)
