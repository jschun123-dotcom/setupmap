"""사람이 단추를 눌러 지금 열어 달라고 한 주소를 여는 자리 (점검 26·30번). 조사와 같은 예절(polite.Fetcher)을 지킨다."""
from ...db import read
from . import Fetcher

fetcher = Fetcher()  # 곳마다의 마지막 요청 시각을 기억하므로 하나를 계속 쓴다


def ready() -> Fetcher:
    """운영자가 정한 요청 간격을 부를 때마다 다시 읽는다. 정하지 않았으면 열지 않는다."""
    with read() as db:
        value = db.scalar("SELECT setting_value FROM service_setting WHERE setting_key = 'crawl.min_interval_ms'")
    fetcher.min_interval = float(value) / 1000 if value else None
    return fetcher
