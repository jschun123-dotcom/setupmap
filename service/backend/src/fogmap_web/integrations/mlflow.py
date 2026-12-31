"""MLflow 의 현행 판 별칭 옮기기 (research R-14). 학습 기록은 CI 가 남기고, 여기서는 별칭만 다룬다."""
import httpx

from .. import settings

MODEL = "fogmap-judge"
ALIAS = "champion"
PATH = "/api/2.0/mlflow/registered-models/alias"


class RegistryDown(RuntimeError):
    pass


class Registry:
    def __init__(self, uri: str | None = None, transport: httpx.BaseTransport | None = None):
        self._uri, self._transport = uri if uri is not None else settings.load().mlflow_uri, transport

    def set_champion(self, version: str | None) -> None:
        """None 이면 별칭을 지운다. 이미 없어도 된다."""
        if not self._uri:
            raise RegistryDown("MLflow 주소가 없음")
        body = {"name": MODEL, "alias": ALIAS}
        try:
            with httpx.Client(base_url=self._uri, transport=self._transport, timeout=20) as http:
                # scripts/judge_ci.py 의 set_alias 와 같은 요청(3.19.0 에서 확인한 모양)
                r = http.request("DELETE", PATH, json=body) if version is None else \
                    http.post(PATH, json={**body, "version": version})
        except httpx.HTTPError as e:
            raise RegistryDown(type(e).__name__) from None
        gone = version is None and any(c in r.text for c in ("RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"))
        if r.status_code != 200 and not gone:
            raise RegistryDown(f"응답 {r.status_code}")
