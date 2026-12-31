"""사용 난이도의 규칙 (M08, 결정 078의 5). 글과 숫자만 보고 정한다. 언어 모델도 DB 도 부르지 않는다.

적힌 것만 안다고 하고 나머지는 None('모름')이다. 모른다고 뒤로 미루지 않는다. 숫자는 시작값 [추론].
"""
import re

BIG_MB = 400  # layers/fit.py 의 체험 한도와 같음
OLD_DAYS = 730  # 새 판이나 바뀐 것이 이만큼 없으면 관리가 멈춘 것으로 본다

# 이것이 딸려 오면 그래픽카드가 필요한지 아닌지를 부품만으로 말할 수 없다
_GPU_PARTS = re.compile(r"torch|tensorflow|jax|jaxlib|cupy|nvidia|cuda|onnxruntime-gpu|paddlepaddle|mxnet|triton|bitsandbytes|xformers|pyopencl")
_GPU = re.compile(r"\bgpus?\b|\bcuda\b|\bvram\b|그래픽\s?카드", re.I)
_GPU_NEEDED = re.compile(r"\b(?:requires?|needs?|must have)\s+(?:\S+\s+){0,4}?(?:gpus?|cuda)\b|\b(?:gpu|cuda)\s+(?:is\s+)?(?:required|mandatory)\b|그래픽\s?카드(?:가|는)?\s*(?:꼭\s*)?필요(?!\s*(?:없|하지))", re.I)
_GPU_FREE = re.compile(r"\b(?:no|without(?:\s+an?)?|not\s+(?:require|need)s?(?:\s+an?)?)\s+(?:gpu|cuda)\b|\b(?:gpu|cuda)\s+(?:is\s+)?(?:not\s+(?:required|needed|necessary)|optional)\b|그래픽\s?카드(?:가|는)?\s*(?:없어도|필요\s*(?:없|하지))", re.I)
_KEY = r"(?:api[\s_-]?keys?|access tokens?|accounts?|subscriptions?|credentials?|paid plan|licen[cs]e key)"
_ACCESS = re.compile(rf"\b{_KEY}\b|\bsign[\s-]?up\b|\bregist(?:er|ration)\b|\bpaid\b|\bpricing\b|가입|유료|결제|인증\s?키", re.I)
_ACCESS_NEEDED = re.compile(rf"\b(?:requires?|needs?|must have)\s+(?:\S+\s+){{0,3}}?{_KEY}\b|\b{_KEY}\s+(?:is|are)\s+(?:required|needed)\b|\b(?:need|have|must)\s+(?:to\s+)?(?:sign up|register|create an account)\b", re.I)
_ACCESS_FREE = re.compile(rf"\b(?:no|without(?:\s+an?)?|not\s+(?:require|need)s?(?:\s+an?)?)\s+(?:\S+\s+)?{_KEY}\b|\b{_KEY}\s+(?:is|are)\s+(?:not\s+(?:required|needed)|optional)\b", re.I)
# 이런 말이 같은 문장에 있으면 늘 필요하다는 뜻이 아니다
_SOMETIMES = re.compile(r"\bif\b|\boptional|\brecommend|\bwhen\b|\bonly\b|\bsome\b|\bfaster\b|\bfor training\b|\bto (?:train|build|run tests)\b|\bcontribut|경우|권장", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*[-*#|])")
_NOT_FOR_SALE = re.compile(r"\bNC\b|non-?commercial|research[- ]only", re.I)


def _said(text: str, needed: re.Pattern, free: re.Pattern, about: re.Pattern) -> str | None:
    """needed · none(필요 없다고 적힘) · 'silent'(말이 없음) · None(말은 있는데 알 수 없음)."""
    yes = no = False
    for sentence in _SENTENCE.split(text):
        if free.search(sentence):
            no = True
        elif needed.search(sentence) and not _SOMETIMES.search(sentence):
            yes = True
    if yes != no:
        return "needed" if yes else "none"
    return None if yes or about.search(text) else "silent"


def gpu(text: str, parts: set[str] | None) -> str | None:
    """설명서에 적힌 것만. 아무 말이 없으면, 딸린 부품을 다 셌고 그래픽카드를 쓰는 부품이 하나도 없을 때만 필요 없음이다."""
    said = _said(text, _GPU_NEEDED, _GPU_FREE, _GPU) if text.strip() else None
    if said == "silent":
        return "none" if parts and not any(_GPU_PARTS.match(p) for p in parts) else None
    return said


def access(text: str) -> str | None:
    """가입, 열쇠, 돈. 읽은 설명서에 그런 말이 하나도 없으면 필요 없음으로 본다."""
    said = _said(text, _ACCESS_NEEDED, _ACCESS_FREE, _ACCESS) if text.strip() else None
    return "none" if said == "silent" else said


_WEIGHTS = ((".safetensors",), (".bin",), (".pt", ".pth", ".ckpt"), (".onnx",), (".gguf",), (".h5",), (".msgpack",))


def model_mb(files: list[tuple[str, int]]) -> int | None:
    """모델 하나를 받는 크기. 같은 무게를 여러 꼴로 올려 두므로 그 가운데 한 꼴만 센다. files: (이름, 바이트)."""
    kinds = [sum(size for name, size in files if name.lower().endswith(ends)) for ends in _WEIGHTS]
    weight = next((k for k in kinds if k), 0)
    rest = sum(size for name, size in files if not name.lower().endswith(sum(_WEIGHTS, ())))
    return max(1, round((weight + rest) / 1e6)) if weight + rest else None


SIZE, GPU, ACCESS, UPKEEP, LICENSE = "size", "gpu", "access", "upkeep", "license"
WORDS = {SIZE: ("설치가 크고", "설치가 큼"), GPU: ("그래픽카드가 꼭 필요하고", "그래픽카드가 꼭 필요함"),
         ACCESS: ("가입이나 돈이 필요하고", "가입이나 돈이 필요함"), UPKEEP: ("관리가 멈춘 것으로 보이고", "관리가 멈춘 것으로 보임"),
         LICENSE: ("라이선스에 비상업 조건이 있고", "라이선스에 비상업 조건이 있음")}
DOWNLOAD = ("내려받을 것이 크고", "내려받을 것이 큼")
_LOOK = {"light": (SIZE, GPU, ACCESS), "service": (UPKEEP, LICENSE), "expert": ()}
_NAME = {"light": "'체험·발표용'과", "service": "'실제 서비스용'과"}
# '쓸 수 없는 것' 칸에 적은 말 → 보는 것. 어느 수준에서나 본다
_CANNOT = ((ACCESS, re.compile(r"돈|유료|결제|비용|가입|계정|구독|열쇠|키\b")), (GPU, re.compile(r"그래픽|gpu", re.I)),
           (SIZE, re.compile(r"설치|용량|무거운|큰\s?(?:것|파일|도구|모델)")))


def _heavy(load: dict) -> set[str]:
    return {k for k, hit in ((SIZE, (load["size_mb"] or 0) > BIG_MB), (GPU, load["gpu"] == "needed"), (ACCESS, load["access_need"] == "needed"),
                             (UPKEEP, load["upkeep"] == "stopped"), (LICENSE, bool(_NOT_FOR_SALE.search(load["license_name"] or "")))) if hit}


def over(level: str, load: dict, cannot: str = "") -> list[str]:
    """이 수준이나 '쓸 수 없는 것'에 걸린 것들."""
    seen = {*_LOOK[level], *(k for k, said in _CANNOT if said.search(cannot))}
    return [k for k in WORDS if k in seen & _heavy(load)]


def against(level: str, load: dict, cannot: str = "") -> str | None:
    """뒤로 미루는 까닭 한 줄. 걸린 것이 없으면 None."""
    hits = over(level, load, cannot)
    if not hits:
        return None
    words = {**WORDS, **({SIZE: DOWNLOAD} if load["part_count"] is None else {})}
    name = _NAME[level] if set(hits) & set(_LOOK[level]) else "'쓸 수 없는 것'과"
    return f"{name} 안 맞음: " + " ".join([*(words[k][0] for k in hits[:-1]), words[hits[-1]][1]])
