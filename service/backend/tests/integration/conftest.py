import httpx
import pytest
from research_kit import COMPARE
from web import Web

from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.integrations.sources import asked
from fogmap_web.modules.m11_scan import service as scan
from fogmap_web.worker import claim, research_loop


@pytest.fixture
def web(monkeypatch):
    fake = Web()
    monkeypatch.setattr(research_loop, "fetcher", fake.fetcher())
    monkeypatch.setattr(asked, "fetcher", fake.fetcher())
    monkeypatch.setattr(scan, "transport", httpx.MockTransport(fake.registry))
    monkeypatch.setattr(claim, "_later", {})
    monkeypatch.setitem(REPLIES, "compare_list", lambda _: COMPARE)
    return fake


@pytest.fixture
def me(people, call, web, db):
    """요청 간격이 정해진 서비스의 일반 사용자."""
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '1000' WHERE setting_key = 'crawl.min_interval_ms'")
    return call(people.user)
