"""GitLab 의 파이프라인을 부르는 연결부 (이슈 #582 단계 2, 결정 151). worker 만 쓴다.

열쇠(트리거 토큰)는 요청의 본문으로만 보낸다. 주소, 로그, 오류 글, repr 어디에도 넣지 않고 GitLab 이 돌려준 글도 옮기지 않는다.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

from .. import settings

REF = "main"
WHY = {400: "GitLab이 받지 않았습니다(400). 부르는 규칙이나 변수의 권한을 확인해야 합니다.",
       401: "열쇠가 맞지 않습니다(401). 열쇠를 다시 등록해야 합니다.", 403: "열쇠의 권한이 모자랍니다(403).",
       404: "열쇠가 맞지 않습니다(404). 열쇠를 다시 등록해야 합니다."}


class TriggerError(Exception):
    """화면에 보여도 되는 까닭."""


class _Stay(urllib.request.HTTPRedirectHandler):
    """옮겨 간 주소로 열쇠를 보내지 않는다."""

    def redirect_request(self, *_):
        return None


def ready() -> bool:
    s = settings.load()
    return bool(s.gitlab_url and s.gitlab_project.strip().isdigit() and s.gitlab_trigger_token.strip())


def start(variables: dict[str, str]) -> tuple[int, str | None]:
    """파이프라인 하나를 부른다. 돌려줌: (번호, 화면 주소)."""
    s = settings.load()
    if not ready():
        raise TriggerError("열쇠가 등록되지 않았습니다.")
    base = s.gitlab_url.rstrip("/")
    form = {"token": s.gitlab_trigger_token.strip(), "ref": REF, **{f"variables[{k}]": v for k, v in variables.items()}}
    req = urllib.request.Request(f"{base}/api/v4/projects/{s.gitlab_project.strip()}/trigger/pipeline",
                                 urllib.parse.urlencode(form).encode(), {"User-Agent": "fogmap-web/1.0"}, method="POST")
    try:
        with urllib.request.build_opener(_Stay).open(req, timeout=20) as r:
            got = json.loads(r.read(1_000_000))
        number, url = got["id"], got.get("web_url")
        if type(number) is not int:
            raise ValueError
    except urllib.error.HTTPError as e:
        raise TriggerError(WHY.get(e.code, f"GitLab이 {e.code}로 답했습니다.")) from None
    except OSError as e:
        raise TriggerError(f"GitLab에 닿지 못했습니다({type(e).__name__}).") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise TriggerError("GitLab의 답을 읽지 못했습니다.") from None
    return number, url if isinstance(url, str) and url.startswith(base + "/") and len(url) <= 300 else None
