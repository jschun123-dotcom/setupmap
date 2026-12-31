"""시험용 MariaDB 연결과 서비스 연결의 설정이 같은지. 다르면 시험이 운영과 다른 것을 본다."""
import pymysql

import dbkit
from fogmap_web import settings
from fogmap_web.db import connection


def test_test_connection_uses_the_service_options(monkeypatch):
    seen = []

    class Stop(Exception):
        pass

    def connect(**options):
        seen.append(options)
        raise Stop

    monkeypatch.setattr(pymysql, "connect", connect)
    for key in dbkit.DB_KEYS:
        monkeypatch.setenv(key, "3306" if key.endswith("PORT") else "x")
    kit = object.__new__(dbkit.MariaDBBackend)
    kit.pymysql = pymysql
    for make in (kit.fresh_conn, connection.mariadb(settings.load())._connect):
        try:
            make()
        except Stop:
            pass
    test, service = seen
    shared = ("host", "port", "user", "password", "database", "charset", "autocommit", "client_flag")
    assert {k: test.get(k) for k in shared} == {k: service.get(k) for k in shared}
    assert service["client_flag"] & pymysql.constants.CLIENT.FOUND_ROWS
