"""설정과 비밀값은 이름만 남기고 분명한 값을 지움(결정 132, 이슈 #540). 조사 기록에 적기 바로 앞에서 부른다(steps.submit).

names_only 부터 whole 까지는 웹의 것(service/backend/src/fogmap_web/redact.py)과 한 글자도 다르지 않아야 한다. 두 곳은 따로 배포되어 서로 부르지 못하므로
tests/test_secrets.py 가 같은지 본다. 고칠 때는 두 곳을 함께 고친다. 지우는 꼴과 못 지우는 꼴은 웹의 data-model §5-1 에 있다.
지나치게 지우면 후보의 이름과 까닭을 읽을 수 없게 된다. 그래서 값이 길고 뒤섞였을 때만(_mixed) 지운다. 짧거나 낱말로 된 비밀번호는 남을 수 있다.
"""
import re
from urllib.parse import unquote

GONE = "(값 지움)"
READ = 10_000  # 값을 찾아 읽는 길이. 적어 두는 칸은 가장 긴 것이 1,000자다

CUT = "값지움"  # 주소에서 지운 자리. 이것이 있는 주소는 찾은 그 쪽이 아니므로 열지 않는다(whole)
_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----(?:.*?-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|[\x00-\x7f]*(?<=\S))", re.S)
_LOGIN = re.compile(r"(?<!\w)(\w{1,20}://)([^\s/@:?#]*:[^\s/@]+|[^\s/@:?#]{10,})(?=@)")
# 이름 없이도 머리로 알 수 있는 열쇠. 앞은 꼴이 정해진 것, 뒤는 낱말에도 붙는 머리라 나머지가 뒤섞였는지 더 본다(sk-learn, glpat-rotation)
_KNOWN_KEY = re.compile(r"(?<![A-Za-z0-9])(?:(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])|AIza[-\w]{30,}|fgm_(?:agent|ci|device)_[-\w]{20,}|eyJ[-\w]{8,}\.[-\w]{8,}\.[-\w]*)", re.A)
_MAYBE_KEY = re.compile(r"(?<![A-Za-z0-9])(?:(?:gh[pousr]|github_pat)_|(?:glpat|xox[abprs])-|(?:sk|pk|rk|hf)[-_])([-\w]{12,})", re.A)
_BEARER = re.compile(r"\b(Bearer)\s+([-\w.~+/]{6,}=*)", re.I | re.A)
_FLAG = re.compile(r"(?<![\w-])(--[\w-]+)[ \t]+([!-~]+)", re.A)

# 이름과 그 뒤의 = 나 :. 이름이 JSON 의 따옴표나 글의 ` 안에 있어도, 사이에 자료형이 있어도(password: str = "값") 본다
_NAMED = re.compile(r"""(?<![\w.-])((?:(?:api|access|secret|private|비밀|인증)[ ])?[\w.-]+)([\\"'`\])*]{0,4})[ \t]*"""
                    r"""(?::[ \t]*[\w.\[\]]{1,30}[ \t]*=(?=[ \t]*[^\s=])|=>|:=|={1,3}|:)[ \t]*""", re.I)
# 값: 이미 지운 것, 따옴표 안(닫히지 않았으면 줄 끝까지), 목록, 빈칸이나 우리말 앞까지
_VALUE = re.compile(rf"""{re.escape(GONE)}|(?P<q>\\?["'`])(?P<in>(?:(?!(?P=q))(?:\\.|[^\n]))*)(?:(?P=q)|(?=\n)|\Z)|\[[^\]\n]*\]"""
                    r"""|(?P<bare>(?:(?:Bearer|Basic|Digest|Token|ApiKey)[ \t]+)?[!-z|~][!-~]*)""", re.I)
_NEXT = re.compile(r"&[\w.-]+=")      # 주소에서 다음 칸이 시작하는 곳
_ASKED = re.compile(r"([?&;#])([^=&;#?]+)=([^&;#]+)")
# 누가 보아도 열쇠인 이름. 후보의 이름과 주소에서는 이것만 본다
_CLEAR = re.compile(r"passw(?:or)?d(?!less)|passphrase|pwd|secret(?!ar)|credential|비밀번호|^authorization$|(?:api|access|private)[ _-]?key"
                    r"|(?:access|auth|refresh|bearer|api|bot)[_-]?token(?!s|i[sz])", re.I)
# 긴 글에서는 이것도 본다. 값도 뒤섞여야 지우므로 흔한 낱말이어도 된다
_LIKELY = re.compile(r"(?i:token(?!i[sz])|(?:^|[_-])pass$|(?:암호|토큰|패스워드|시크릿|(?:api|비밀|인증)[ _-]?키)$|^key$)|[a-z]Pass$|[_-]key$|[a-z0-9]Key$|_KEY$")
_DATA_KEY = re.compile(r"(?:primary|foreign|public|unique|sort|partition|cache|item|group|index|row|map|join|shard|composite|candidate|object|type)[_-]?key$", re.I)
_ABOUT = re.compile(r"(?i:[_-](?:id|name|path|file|url|uri|dir|arn|model|type|algorithm|hasher))$|[a-z](?:Id|Name|Path|File|Url|Uri|Dir|Arn|Model|Type|Algorithm|Hasher)$")  # 값이 아니라 값에 대한 것

_UUID = re.compile(r"(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-f])", re.I)
_WORDS = re.compile(r"(?i:pbkdf2|hmac|x?chacha20|poly1305|argon2(?:id|[id])?|bcrypt|scrypt|sha\d{1,3}|aes\d{0,3}|rsa\d{0,4}|ed25519|x25519|base64|oauth2?)|[A-Z][a-z]{2,}|[a-z]{3,}")


def _mixed(text: str) -> bool:
    """길고 뒤섞인 글자인가. 낱말을 이은 이름(OAuth2Proxy, endpoints-documentation), 암호 방식의 이름, 판 번호(llama-3)는 아니다."""
    if _UUID.search(text[:200]):
        return True
    for part in re.split(r"[^A-Za-z0-9]+", text[:200]):
        turns = len(re.findall(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[a-z])", part))
        steps = len(re.findall(r"(?<=\d)(?=[A-Za-z])|(?<=[A-Za-z])(?=\d)", part))
        if (steps and (len(part) >= 16 or len(part) >= 10 and steps >= 2) or len(part) >= 20 and turns * 10 >= len(part) * 3) \
                and len(_WORDS.sub("", part)) >= 8:
            return True
    return False


def _is_key(name: str, clear: bool) -> bool:
    if _ABOUT.search(name) or _DATA_KEY.search(name):
        return False
    return bool(_CLEAR.search(name) or not clear and _LIKELY.search(name))


def _value_at(text: str, at: int) -> tuple[int, str] | None:
    """(값이 끝나는 곳, 따옴표를 뗀 값). 따옴표가 없으면 뒤에 붙은 닫는 기호는 값이 아니다."""
    m = _VALUE.match(text, at)
    if m is None or m["bare"] is None:
        return m and (m.end(), m["in"] if m["q"] else m[0])
    more = _NEXT.search(m[0], 1)
    bare = m[0][:more.start()] if more else m[0]
    bare = bare.rstrip("\"'`),;.]}>") or bare
    return at + len(bare), bare


def _named_values(text: str, clear: bool) -> str:
    out, done, at = [], 0, 0
    while m := _NAMED.search(text, at):
        at = m.end(2) + 1  # 값이 아니면 바로 뒤부터 다시 본다. 'env: DB_PASSWORD=값' 의 둘째 이름을 지나치지 않게
        value = _value_at(text, m.end())
        if value and _is_key(m[1], clear) and (value[1] == GONE or _mixed(value[1])):
            out += [text[done:m.end(2)], GONE]
            done = at = value[0]
    return "".join(out) + text[done:]


def _login(text: str, mark: str) -> str:
    """주소 속 로그인. 쌍점이 있으면 비밀번호이고, 없으면 뒤섞였을 때만 열쇠다(git@ 은 아니다)."""
    return _LOGIN.sub(lambda m: m[1] + mark if ":" in m[2] or _mixed(m[2]) else m[0], text)


def _bare_keys(text: str, mark: str) -> str:
    return _MAYBE_KEY.sub(lambda m: mark if _mixed(m[1]) else m[0], _KNOWN_KEY.sub(mark, text))


def names_only(text: str | None, clear: bool = False) -> str | None:
    """이름은 두고 분명한 값만 지운 글. 두 번 걸어도 같다. clear: 후보의 이름처럼 누가 보아도 열쇠인 이름 뒤의 값만."""
    if not text:
        return text
    text = _PEM.sub(lambda m: GONE if _mixed(m[0].partition("KEY")[2]) else m[0], text[:READ])
    text = _named_values(_bare_keys(_login(text, GONE), GONE), clear)
    text = _BEARER.sub(lambda m: f"{m[1]} {GONE}" if _mixed(m[2]) else m[0], text)
    return _FLAG.sub(lambda m: m[1] + GONE if _is_key(m[1], clear) and _mixed(m[2]) else m[0], text)


def bare_url(url: str | None) -> str | None:
    """로그인과 분명한 열쇠의 값을 CUT 으로 바꾼 주소. 길(저장소와 꾸러미의 이름)과 분명하지 않은 칸(?key=a1b2c3)은 그대로 둔다."""
    if not url:
        return url
    url = _login(url, CUT)
    at = min((n for n in (url.find("?"), url.find("#")) if n >= 0), default=len(url))
    return url[:at] + _ASKED.sub(lambda m: f"{m[1]}{m[2]}={_asked(m[2], m[3])}", url[at:])


def _asked(name: str, value: str) -> str:
    plain = unquote(value)
    return CUT if plain != CUT and _is_key(unquote(name), True) and _mixed(plain) else _bare_keys(value, CUT)


def whole(url: str) -> bool:
    """지운 것이 없는 주소인가. 아니면 열었을 때 찾은 쪽이 아닌 다른 쪽이 나온다."""
    return CUT not in url


# ---------- 여기부터는 기록의 것 ----------

URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S+")
IN_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"'`]+")
# 빈칸 없이 이은 주소 둘 사이. = 와 / 뒤의 것은 주소 속의 주소다
NEXT_URL = re.compile(r"([,;·|+]+(?=[A-Za-z][A-Za-z0-9+.-]*://)|(?<=[^=/,;·|+])(?=https?://))")
# 주소의 끝에 바로 붙은 글("…?key=x,다음 줄", "…?token=x);"). 뒤에 다른 칸이 있으면 나누지 않는다. 이미 값을 지운 주소(CUT)에서도 뗀다. 길에는 우리말이 있어도 된다
JOSA = r"(?:에서(?:는|도|만)?|에(?:는|도)?|의|으로|로|[을를은는이가와과도])"
TAIL = re.compile(rf"((?:[^\s?#]*[?#])?(?:[\x21-\x7e]|{CUT})+?)([)\]}}.,;:!?]+(?:[^\x00-\x7f][^\s=@]*)?|{JOSA})")
# 경로가 곧 열쇠인 주소: 받는 고리(웹훅), 봇의 토큰. 앞부분만 두고 뒤의 마디를 모두 가린다. mask 도 이것을 쓴다
HOOK = re.compile(r"(?i)^(https?://(?:hooks\.slack(?:-gov)?\.com/(?:services|workflows|triggers)|(?:\w+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks)/)[^?#]+")
BOT = re.compile(r"(?i)^bot\d+:[\w-]{10,}")


def split_tail(url):
    """(주소, 바로 뒤에 붙은 글). 주소에 붙어 보이는 글이 열쇠 칸과 함께 사라지지 않게 먼저 뗀다."""
    m = TAIL.fullmatch(url)
    end = len(m[1] if m else url.rstrip(")]}.,;:!?"))      # 질의에 우리말이 있어 못 가르면 끝의 닫는 기호만
    return url[:end], url[end:]


def _one_url(text):
    """붙어 있는 주소(이은 것이면 하나씩)의 값을 지우고, 사이의 글과 뒤에 붙은 글은 그대로 다시 붙인다."""
    out = NEXT_URL.split(text)
    for n in range(0, len(out), 2):
        url, tail = split_tail(out[n])
        at = min((i for i in (url.find("?"), url.find("#")) if i >= 0), default=len(url))
        path = "/".join(CUT if BOT.match(unquote(x)) else x for x in HOOK.sub(rf"\g<1>{CUT}", url[:at]).split("/"))
        if n and "=" in path:      # 앞 주소의 칸이 뒤쪽에 물음표 없이 남은 것(…?q=x,https://…&token=…)
            path = bare_url("?" + path)[1:]
        out[n] = bare_url(path + url[at:]) + tail
    return "".join(out)


def _long(text, clear):
    """글 속의 주소부터 본다. names_only 가 주소에 넣는 (값 지움)은 빈칸이 있어 주소를 둘로 끊고, 뒤에 남은 칸을 지도의 가림이 못 알아본다.
    names_only 는 앞의 READ 자만 돌려주므로, 더 긴 글은 빈칸에서 나눠 끝까지 본다."""
    text, out = IN_TEXT.sub(lambda m: _one_url(m[0]), text), []
    while len(text) > READ:
        at = text.rfind(" ", 1, READ) if " " in text[1:READ] else READ
        out.append(names_only(text[:at], clear))
        text = text[at:]
    return "".join([*out, names_only(text, clear)])


def cleaned(value, key=""):
    """기록에 적을 값(글, 목록, 사전)에서 비밀값을 지운 것. 주소 하나뿐인 글은 나머지 주소를 살리고, 후보의 이름은 누가 보아도 열쇠인 이름 뒤의 값만 지운다."""
    if isinstance(value, dict):
        return {k: cleaned(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [cleaned(v, key) for v in value]
    if not isinstance(value, str) or not value:
        return value
    return _one_url(value) if URL.fullmatch(value) else _long(value, key == "name")


def marks(value):
    """값을 지운 자리의 수. 넣기 앞뒤를 견줘 AI 에게 알릴 때 쓴다."""
    if isinstance(value, (dict, list)):
        return sum(map(marks, value.values() if isinstance(value, dict) else value))
    return value.count(GONE) + value.count(CUT) if isinstance(value, str) else 0
