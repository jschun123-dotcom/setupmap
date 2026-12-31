"""설정 값은 모두 환경 변수에서 온다. 이름을 여기 한 곳에만 둔다.

없어도 앱은 뜬다. 값이 꼭 필요한 기능이 쓰는 자리에서 비었는지 보고 거절한다.
비밀값은 repr 에 나오지 않는다(로그에 설정을 찍어도 새지 않게).
"""
import os
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    # 이미지를 지을 때 넣는 값
    version: str = "dev"
    commit: str = "unknown"
    # 수업 MariaDB
    db_host: str = ""
    db_port: int = 3306
    db_user: str = ""
    db_password: str = field(default="", repr=False)
    db_name: str = ""
    # 개발 PC 에서 MariaDB 없이 띄울 때의 SQLite 파일. db_host 가 있으면 쓰지 않는다
    db_sqlite: str = ""
    # 로그인
    session_secret: str = field(default="", repr=False)
    # 로그인 없이 시연 자료를 둘러보는 길. "off" 면 단추도 길도 없다(auth/tour.py)
    tour: str = "on"
    # 판정 모델
    judge_url: str = ""
    judge_token: str = field(default="", repr=False)
    mlflow_uri: str = ""
    k8s_namespace: str = ""
    # 언어 모델. 제공자의 처음 값은 가짜 응답(research R-11)
    llm_provider: str = "fake"
    llm_model: str = ""
    llm_api_key: str = field(default="", repr=False)
    llm_base_url: str = ""  # ollama 만 씀
    ollama_key: str = field(default="", repr=False)  # 수업 Ollama 의 접속 키. Claude 키(llm_api_key)와 섞지 않는다
    # GitHub 를 한 시간 60번이 아니라 5,000번까지 보게 하는 열쇠(공개 저장소 읽기만). 비우면 열쇠 없이 묻는다(Q57)
    github_token: str = field(default="", repr=False)
    # OpenAlex 를 하루 0.1달러(같은 IP 가 나눠 씀)가 아니라 1달러까지 보게 하는 열쇠. 비우면 열쇠 없이 묻는다(결정 077)
    openalex_key: str = field(default="", repr=False)
    # 유럽 특허청 OPS 의 열쇠. 둘 다 있을 때만 모든 분야의 특허를 찾는다(Q55)
    epo_key: str = field(default="", repr=False)
    epo_secret: str = field(default="", repr=False)
    # 단계마다 다른 제공자·모델. 비우면 모두 위의 하나. 적는 법은 integrations/llm/__init__.py
    llm_tasks: str = ""
    # 한 번에 묻지 않고 나눠 묻기. 비우면 제공자의 처음 값(ollama 는 나눠, claude 는 한 번에), "on"·"off" 로 바꾼다
    llm_split: str = ""
    llm_parallel: int = 1  # 함께 보내는 수. 수업 서버는 여럿이 써서 하나씩, 많아도 넷
    # ollama 가 읽을 길이(토큰). 길수록 메모리를 많이 쓴다. 이미 올라온 모델이면 그 길이를 따른다(integrations/llm/ollama.py)
    llm_num_ctx: int = 8192
    # 범위안을 나눠 물을 때 이 초가 지나면 새로 묻지 않는다. 서비스 앞의 프록시가 100초에 끊어서 그 안쪽으로 둔다
    llm_scope_seconds: int = 45
    # 비교 목록을 더 물어볼 다른 모델. "제공자:모델" 을 쉼표로. 비우면 조사를 한 AI 에게만 묻는다(integrations/llm/others.py)
    llm_compare: str = ""
    # 체험 파드에서 언어 모델이 쓴 첫 작업 예제를 돌릴지. "on" 일 때만 돌리고 처음 값은 끔.
    # 체험 파드의 네트워크가 막힌 것을 확인한 뒤에만 켠다. 꺼져 있으면 설치 확인까지만 한다
    trial_example: str = ""
    # 체험이 만든 화면을 우리 웹을 거쳐 여는 길. "on" 일 때만 열고 처음 값은 끔. api 와 worker 에 같은 값을 준다.
    # 방에서 deploy/README.md 의 확인을 마친 뒤에만 켠다(결정 075)
    trial_view: str = ""
    # 비슷한 공개 프로젝트를 소스 안까지 읽을지(이슈 #432). "on" 일 때만 읽고 처음 값은 끔(적힌 것만 읽음).
    # 조사 엔진의 앞뒤를 견줘 나빠지지 않는 것을 확인한 뒤에만 켠다
    read_source: str = ""
    # 평가 때만 넣는 막는 주소 목록(이슈 #467, integrations/sources/shut.py). 정답이라 비밀값처럼 다룬다. api 와 worker 에 같은 값을 준다
    block_urls: str = field(default="", repr=False)
    # 판정 모델의 다시 학습을 부르는 GitLab(결정 151). 열쇠는 worker 에만 준다. 셋이 다 있어야 부른다
    gitlab_url: str = ""
    gitlab_project: str = ""  # 프로젝트 번호(숫자)
    gitlab_trigger_token: str = field(default="", repr=False)
    # 작업자가 30초마다 불러 가용률을 재는 우리 웹의 공개 주소(이슈 #662). 비우면 아무 데도 부르지 않는다. worker 에만 준다
    public_url: str = ""
    # worker 가 살아 있음을 적는 파일. api 와 나누는 볼륨에 둔다. 비면 적지 않는다
    worker_beat_path: str = ""


def load(env: Mapping[str, str] | None = None) -> Settings:
    """FOGMAP_<이름> 을 읽는다. 없거나 빈 값이면 기본값.

    앞뒤 공백은 지운다. 비밀값(repr=False)은 공백도 값의 일부일 수 있어 받은 그대로 둔다.
    """
    env = os.environ if env is None else env
    values: dict[str, str | int] = {}
    for name, spec in Settings.__dataclass_fields__.items():
        raw = env.get(f"FOGMAP_{name.upper()}", "")
        if spec.repr:
            raw = raw.strip()
        if raw:
            values[name] = int(raw) if isinstance(spec.default, int) else raw
    return Settings(**values)


def build_info() -> dict[str, str]:
    """건강 응답. 준비 확인과 배포 확인이 이 모양을 본다(contracts/ui-routes.md)."""
    s = load()
    return {"status": "ok", "version": s.version, "commit": s.commit}
