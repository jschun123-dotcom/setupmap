"""공개하면 안 되는 글 가리기와 잔존 검사(이슈 #80·#84에서 만든 것을 #98에서 함께 쓰게 옮김).

쓰는 곳: eval/tools/steps_from_transcript.py(대화 기록 줄이기), fogmap.convert(다른 도구 기록 변환), 사람에게 내보이는 글의 주소(fogmap.slides, alike, toolbox).
- public_url(주소), public_urls(글): 내보일 주소에서 로그인 정보와, 열쇠나 이메일로 보이는 칸을 (가림)으로 바꾸지 않고 통째로 뺌(이슈 #448). 나머지 칸은 그대로라
  눌러 볼 수 있음. mask 보다 넓게 봄(key=, X-Amz-Signature=, 한 번 더 싸인 주소). 열쇠가 든 경로의 마디는 통째로 (가림)이 되고, 그런 주소는 링크로 쓰지 않음
- mask(글): 사용자 폴더 이름과 이메일을 (가림)으로. 웹 주소 안에서는 로그인 정보(사용자:비밀번호@), 이메일(%40 포함),
  계정·비밀값 칸(SECRET_KEYS)의 값을 가림. 주소의 경로에 든 /home/·/Users/는 사람 폴더가 아니라 그대로 둠
- urls_in(글): 글에 적힌 주소들(겹침 없이)
- leftovers(글들): 시스템 안내 꼬리표, 가리지 않은 사용자 폴더 경로, 이메일, 주소 안의 계정 정보(여러 번 %로 바꿔 적은 것까지
  풀어 봄)가 남았으면 그 설명 목록(비면 통과)
  설명에는 종류와 위치만 적고 걸린 글은 넣지 않음(로그에 비밀값이 드러나지 않게)
- strings(값): 목록·사전 안의 모든 글
"""
import re
from urllib.parse import unquote

from .names_only import BOT, HOOK, _mixed as mixed, split_tail

URL = re.compile(r"https?://\S+")                        # 빈칸까지. 한글 등 ASCII 밖 글자도 주소의 일부(검토 3/3)
URL_STOP = re.compile(r"[<>\"'`\\「」『』（）【】《》〈〉]")      # 주소 안에 올 수 없는 글자: 여기서 끊음
URL_TAIL = ".,;:!?。、，．！？；："                           # 끝에 붙은 문장부호는 주소가 아님
PAIRS = {")": "(", "]": "["}                               # 짝 없는 닫는 괄호는 주소가 아님(…/Foo_(bar)는 그대로)
# 폴더 이름(한글 포함). 같은 줄에서 다음 / \ 가 나오면 빈칸이 든 이름도 거기까지 통째로(Hong Gil Dong, 검토 3/3),
# 뒤에 구분자가 없으면 빈칸 앞 한 토막. (가림)은 이미 가린 것
NAME = r"(?!\(가림\))(?:[^/\\\s\"'`<>()][^/\\\n\"'`<>()]*?(?=[/\\])|[^/\\\s\"'`<>()]+)"
USER_DIR = re.compile(r"(/Users/(?!Shared\b)|/home/|[A-Za-z]:[\\/]Users[\\/]|-Users-|-home-)" + NAME)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# 주소 안: 로그인 정보, 계정·비밀값 칸, 이메일. 가린 글은 빈칸 없는 (가림)이라 주소가 끊기지 않음
SECRET_KEYS = (r"(?:e-?mail|mail|login|username|user_?id|account|password|passwd|pwd|secret|client_secret|auth|token|[a-z]+_token|"
               r"api_?key|session|session_?id|sid|signature|sig)")
USERINFO = re.compile(r"(?i)(https?://)(?!\(가림\)@)[^/?#@\s]+@")
SECRET = re.compile(r"(?i)([?&#;]" + SECRET_KEYS + r"=)(?!\(가림\))[^&#;\s]+")
URL_EMAIL = re.compile(r"[A-Za-z0-9._+-]+(?:@|%40)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# 토큰으로 정해진 꼴. fogmap.bundle 의 비밀값 검사도 이것을 씀
_NB = r"(?<![A-Za-z0-9])"
TOKENS = [
    ("GitHub 토큰", re.compile(_NB + r"(?:(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("안개지도 토큰", re.compile(_NB + r"fgm_(?:agent|ci|device)_[A-Za-z0-9_-]{20,}")),
    ("API 키(sk-)", re.compile(_NB + r"sk-[A-Za-z0-9_-]{20,}")),
    ("AWS 키", re.compile(_NB + r"AKIA[0-9A-Z]{16}(?![A-Za-z0-9])")),
    ("Google API 키", re.compile(_NB + r"AIza[0-9A-Za-z_-]{35}")),
    ("Slack 토큰", re.compile(_NB + r"xox[abprs]-[A-Za-z0-9-]{10,}")),
    ("개인 키", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
JWT = re.compile(_NB + r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*)?")
GIT_AT = re.compile(r"(?<![A-Za-z0-9._%+-])git@[A-Za-z0-9.-]+(?=[:/])")      # 깃 주소의 앞(git, @, 사이트, 쌍점). 사람의 이메일이 아님
LOGIN = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^\s/?#\"'<>]*@")      # 어떤 주소든 // 와 @ 사이. 비밀번호에 @ 가 있어도 마지막 @ 까지
SHOWN_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"'`]+")
KEY_LONG = re.compile(r"token|secret|passw|pwd|signature|credential|api-?key|access-?key|session|auth(?!or(?!i[sz]))|jwt|bearer")
KEY_WORDS = {"key", "keys", "sig", "sid", "pass", "pw", "code", "pin", "otp", "login", "user", "username", "userid", "account", "email", "mail", "nonce", "ticket"}
# 비밀번호에 / 가 든 로그인. 쌍점 뒤가 숫자뿐이거나 자리만 잡은 말(${PORT}, $PORT, {port}, %PORT%, your_port, 포트)이면 포트로 본다(https://ex.org:8080/@kim)
PORT = r"(?:\d+|\$?\{[^}/\s]*\}|\$[A-Z_][A-Z0-9_]*|(?i:(?=[^\s/?#@\"'<>]*/)(?:[^\s/?#@\"'<>]*[^a-z0-9가-힣\s/?#@\"'<>])?(?:port|포트)(?![a-z0-9가-힣])[^\s/?#@\"'<>]*))/"
SLASH_LOGIN = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^\s/?#:@\[\"'<>]+:(?!" + PORT + r")[^\s?#@\"'<>]*/[^\s?#@\"'<>]*@(?=[A-Za-z0-9])")
# // 없이 적은 로그인(이름:비밀번호, @, 사이트). mailto: 와 npm: 뒤의 것은 아니다
BARE_LOGIN = re.compile(r"(?i)(?<![\w/:.@%+=&?-])(?!(?:mailto|sips?|xmpp|acct|e-?mail|npm|git):)[a-z][\w.+-]*:[^\s/@:\"'<>]+@(?=[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?![a-z0-9]))")
NAMED_BY = re.compile(r"(?i)^(?:(?:access|api|auth|secret)[_-]?)?(?:token|key|secret)s?$")      # /token/<값>/. 다음 마디가 길고 뒤섞였을 때만
STRAY = re.compile(r"[?&]([\w.%-]+=[^\s&#\"'<>`]*)")
STRAY_AT = re.compile(rf"({SHOWN_URL.pattern})([\"'`<>](?:(?![A-Za-z][A-Za-z0-9+.-]*://)\S)*)")      # 주소가 따옴표나 꺾쇠에서 끊긴 뒤, 빈칸이나 다음 주소 앞까지
TAGS = re.compile(r"system-reminder|local-command-(?:caveat|stdout|stderr)|agent-message|command-(?:name|message|args)>"
                  r"|user-prompt-submit-hook|claudeMd|userEmail")


def _outside_urls(text):
    """글을 (주소 밖 토막, 그 뒤의 주소) 차례로 나눔. 주소 경로의 /home/·/Users/는 사람 폴더가 아니라 가리거나 잡지 않음."""
    pos = 0
    for m in URL.finditer(text):
        yield text[pos:m.start()], m.group(0)
        pos = m.end()
    yield text[pos:], ""


def mask_url(url):
    return URL_EMAIL.sub("(가림)", SECRET.sub(r"\1(가림)", USERINFO.sub(r"\1(가림)@", url)))


def mask(text):
    return "".join(EMAIL.sub("(가림: 이메일)", USER_DIR.sub(r"\1(가림)", part)) + mask_url(url) for part, url in _outside_urls(text))


def _opened(text):
    while (more := unquote(text)) != text:
        text = more
    return text


def has_token(text):
    """토큰으로 정해진 꼴이 들어 있나. %로 바꿔 적은 것은 더 풀리지 않을 때까지 풀어서 봄."""
    text = _opened(text)
    return any(rx.search(text) for _, rx in [*TOKENS, ("", JWT)])


def _is_key(field, path=False):
    """물음표나 # 뒤의 칸(이름=값)이나 경로의 한 마디(path)가 열쇠나 이메일로 보이는가. %로 바꿔 적은 것은 풀어서 보고, 값에 또 싸인 주소도 봄.
    경로의 마디는 @ 를 그대로 적는 주소(꾸러미@판, @사용자)가 많아 이메일을 %로 바꿔 적었을 때만 봄."""
    whole = _opened(field)
    names = [x.partition("=")[0] for x in re.split(r"[?&#;]", whole) if "=" in x]
    words = [re.split(r"[^a-z0-9]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", n).lower()) for n in names]
    return (any(KEY_LONG.search("-".join(w)) or KEY_WORDS & set(w) for w in words) or bool(LOGIN.search(whole))
            or (not path or "%" in field) and bool(EMAIL.search(GIT_AT.sub("", whole))) or has_token(whole))


def _path(head):
    """경로에서 열쇠가 든 마디를 가린 것."""
    out, before = [], ""
    for x in HOOK.sub(r"\1(가림)", head).split("/"):
        hide = _is_key(x, path=True) or BOT.match(_opened(x)) or NAMED_BY.match(before) and mixed(_opened(x))
        out.append("(가림)" if hide else x)
        before = x
    return "/".join(out)


def no_login(text):
    return BARE_LOGIN.sub("(가림)@", LOGIN.sub(r"\1", SLASH_LOGIN.sub(r"\1", text)))


def public_url(url):
    head, *rest = re.split(r"(?=[?&#;])", no_login(str(url)))
    out, lost = _path(head), ""
    for part in rest:
        if part[0] in "?#":
            lost = ""
        if _is_key(part[1:]):
            lost = lost or (part[0] if part[0] in "?#" else "")
        else:
            out, lost = out + (lost or part[0]) + part[1:], ""
    return out


def no_stray(text, mark=""):
    """따옴표나 꺾쇠에서 끊긴 주소의 뒤쪽에 남은 열쇠 칸(…?q='b'&token=…)을 뺀다. mark: 뺀 곳의 뒤에 적을 말."""
    def one(m):
        rest = STRAY.sub(lambda x: "" if _is_key(x[1]) else x[0], m[2])
        return m[1] + rest + (mark if rest != m[2] else "")
    return STRAY_AT.sub(one, text)


def public_urls(text):
    def one(m):
        url, tail = split_tail(m[0])
        return public_url(url) + tail
    return no_stray(SHOWN_URL.sub(one, no_login(str(text))))


def _url_leftovers(url):
    """주소에 남은 계정 정보. %로 바꿔 적은 글은 더 풀리지 않을 때까지 풀어서도 봄(가리지 못한 꼴이면 여기서 걸려 멈춤)."""
    seen = []
    while url not in seen:
        seen.append(url)
        url = unquote(url)
    return sorted({what for u in seen for what, pat in (("로그인 정보", USERINFO), ("계정·비밀값 칸", SECRET), ("이메일", URL_EMAIL))
                   if pat.search(u)})


def urls_in(text):
    """글에 적힌 주소들(나온 차례, 겹침 없이). 괄호·꺾쇠·따옴표로 감싼 것과 끝 문장부호를 떼어 냄."""
    out = []
    for m in URL.finditer(text or ""):
        u = URL_STOP.split(m.group(0), 1)[0]
        while u and (u[-1] in URL_TAIL or (u[-1] in PAIRS and u.count(PAIRS[u[-1]]) < u.count(u[-1]))):
            u = u[:-1]
        if u not in out:
            out.append(u)
    return out


def leftovers(values):
    """남긴 글들에서 공개하면 안 되는 것이 남았는지. 걸린 것마다 "종류 (몇 번째 글, 몇 번째 글자)"(비면 통과). 걸린 글은 넣지 않음."""
    out = []
    for n, v in enumerate(values, 1):
        pos = 0
        for m in TAGS.finditer(v):
            out.append(f"시스템 안내 꼬리표 ({n}번째 글, {m.start() + 1}번째 글자)")
        for part, url in _outside_urls(v):
            out += [f"주소 안 계정 정보: {x} ({n}번째 글, {pos + len(part) + 1}번째 글자에서 시작하는 주소)" for x in _url_leftovers(url)]
            for what, pat in (("사용자 폴더 경로", USER_DIR), ("이메일", EMAIL)):
                for m in pat.finditer(part):
                    out.append(f"{what} ({n}번째 글, {pos + m.start() + 1}번째 글자)")
            pos += len(part) + len(url)
    return out


def strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)
