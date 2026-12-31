"""구상 원문이 남지 않게 글을 바꾸는 규칙 (data-model §5, FR-009). DB 를 모르고 글만 다룬다.

원문과 겹치는지는 넉넉하게 본다: 두 글자 이상 낱말이 어느 방향으로든 하나라도 포함되면 겹친 것이다("텃밭"과 "텃밭을").
그래서 원문과 상관없는 공개 페이지의 주소가 도메인만 남기도 한다. 새는 것보다 덜 정확한 쪽을 고른 것이다.
"""
import re
import unicodedata
from collections.abc import Iterable
from urllib.parse import unquote, urlsplit

MARK = "[익명화됨]"
GONE = "(값 지움)"
READ = 10_000  # 값을 찾아 읽는 길이. 적어 두는 칸은 가장 긴 것이 1,000자다

# --- 설정과 비밀값은 이름만 (결정 132, FR-015). 지우는 꼴과 못 지우는 꼴은 data-model §5-1 ---
# 지나치게 지우면 후보가 사라지거나 이유를 읽을 수 없게 되어 놓치는 것보다 나쁘다. 그래서 값이 길고 뒤섞였을 때만(_mixed) 지운다.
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


_BETWEEN = re.compile(r"[\W_]+")
_DOMAIN = re.compile(r"(?!-)[a-z0-9-]+(\.[a-z0-9-]+)+", re.I)


def decoded(text: str) -> str:
    """여러 번 겹친 URL 인코딩까지 더 풀리지 않을 때까지 푼다."""
    while (opened := unquote(text)) != text:
        text = opened
    return text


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


def words(text: str) -> set[str]:
    return {w for w in _BETWEEN.split(unicodedata.normalize("NFC", text).casefold()) if len(w) >= 2}


class Originals:
    """한 조사 건의 원문. 바꾸기 전에 모아 둔다."""

    def __init__(self, texts: Iterable[str | None]):
        self._words = {w for t in texts if t and t != MARK for w in words(t)}

    def inside(self, text: str) -> bool:
        return any(a in b or b in a for a in words(decoded(text)) for b in self._words)

    def name(self, text: str | None, row_id: int | None = None) -> str | None:
        """이름·제목. 원문이 들어 있을 때만 지우고, 도메인 꼴은 둔다. row_id: 서로 같아지면 안 되는 칸에 붙일 번호."""
        if not text or _DOMAIN.fullmatch(text) or not self.inside(text):
            return text
        return MARK if row_id is None else f"{MARK}{row_id}"

    def url(self, text: str | None, search: bool = False) -> str | None:
        """검색 주소와 경로에 원문이 든 주소는 scheme://host/ 까지만. 나머지는 ? 와 # 뒤만 지운다."""
        if not text:
            return text
        try:
            parts = urlsplit(text)
            host = parts.hostname
            port = f":{parts.port}" if parts.port else ""
        except ValueError:
            return MARK
        if not parts.scheme or not host:
            return MARK
        root = f"{parts.scheme}://{host}{port}"
        return f"{root}/" if search or self.inside(parts.path) else root + parts.path


def erase(text: str | None) -> str | None:
    """까닭을 가리지 않고 통째로 지우는 칸. 비어 있던 칸은 빈 채로 둔다(CHECK 가 NULL 을 막는 칸이 있어 NULL 로 바꾸지 않음)."""
    return MARK if text else text
