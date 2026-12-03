"""Live datasets: link conversion, SSRF protection, JSON flattening, the read-only SQL check and the endpoints."""

import base64
import csv
import io
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import settings
from app.security.rbac import permissions_for
from app.services import live_data
from app.services.live_data import LiveDataError

PUBLIC = "https://93.184.216.34"  # IP literals: no DNS lookups in tests


def _rows(data: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode("utf-8"))))


# ----------------------------------------------------------------------------- links
@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://docs.google.com/spreadsheets/d/AbC_123-x/edit#gid=0", "https://docs.google.com/spreadsheets/d/AbC_123-x/export?format=xlsx"),
        ("https://docs.google.com/spreadsheets/d/e/2PACX-1v/pubhtml", "https://docs.google.com/spreadsheets/d/e/2PACX-1v/pub?output=xlsx"),
        ("https://docs.google.com/spreadsheets/d/e/2PACX-1v/pub?gid=5&single=true&output=csv", "https://docs.google.com/spreadsheets/d/e/2PACX-1v/pub?gid=5&single=true&output=csv"),
        ("https://www.dropbox.com/s/abc/sales.csv?dl=0", "https://www.dropbox.com/s/abc/sales.csv?dl=1"),
        ("https://contoso.sharepoint.com/:x:/g/abc", "https://contoso.sharepoint.com/:x:/g/abc?download=1"),
        ("https://github.com/o/r/blob/main/data/x.csv", "https://raw.githubusercontent.com/o/r/main/data/x.csv"),
        ("https://example.com/x.csv", "https://example.com/x.csv"),
    ],
)
def test_share_links_become_download_links(url, expected):
    assert live_data.normalize_link(url) == expected


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1/x", "http://10.1.2.3/x", "http://192.168.0.10/x", "http://169.254.169.254/latest/meta-data",
     "http://[::1]/x", "http://100.64.0.1/x", "http://[::ffff:127.0.0.1]/x", "ftp://93.184.216.34/x", "file:///etc/passwd",
     "https://user:pw@93.184.216.34/x"],
)
def test_private_and_odd_urls_are_refused(url, monkeypatch):
    monkeypatch.setattr(settings, "live_allow_private_urls", False)
    with pytest.raises(LiveDataError):
        live_data.check_url(url)


def test_private_urls_can_be_allowed_by_the_admin(monkeypatch):
    monkeypatch.setattr(settings, "live_allow_private_urls", True)
    live_data.check_url("http://10.1.2.3/report.csv")
    with pytest.raises(LiveDataError):
        live_data.check_url("ftp://10.1.2.3/x")  # the scheme rule still applies


def test_fetch_checks_every_redirect_hop(monkeypatch):
    monkeypatch.setattr(settings, "live_allow_private_urls", False)

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})

    with pytest.raises(LiveDataError, match="private or internal"):
        live_data.fetch(PUBLIC + "/data.csv", transport=httpx.MockTransport(handler))


def test_fetch_drops_custom_headers_on_cross_host_redirect(monkeypatch):
    monkeypatch.setattr(settings, "live_allow_private_urls", False)
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen[req.url.host] = req.headers.get("X-API-Key")
        if req.url.host == "93.184.216.34":
            return httpx.Response(302, headers={"Location": "https://151.101.1.69/file.csv"})
        return httpx.Response(200, content=b"a,b\n1,2\n", headers={"content-type": "text/csv"})

    body, ctype = live_data.fetch(PUBLIC + "/api", {"X-API-Key": "secret"}, transport=httpx.MockTransport(handler))
    assert body == b"a,b\n1,2\n" and ctype == "text/csv"
    assert seen == {"93.184.216.34": "secret", "151.101.1.69": None}


def test_fetch_enforces_the_size_cap_while_streaming(monkeypatch):
    monkeypatch.setattr(settings, "live_max_mb", 1)

    def handler(req):
        return httpx.Response(200, content=b"x" * (1024 * 1024 + 10))

    with pytest.raises(LiveDataError, match="1 MB"):
        live_data.fetch(PUBLIC + "/big.csv", transport=httpx.MockTransport(handler))


def test_fetch_explains_http_errors():
    with pytest.raises(LiveDataError, match="Anyone with the link|refused access"):
        live_data.fetch(PUBLIC + "/x", transport=httpx.MockTransport(lambda r: httpx.Response(403)))


def test_sniff_recognises_formats_and_explains_web_pages():
    assert live_data.sniff(b"PK\x03\x04....[Content_Types].xml", "") == "xlsx"
    assert live_data.sniff(b"\xef\xbb\xbfname,amount\nA,1\n", "text/plain") == "csv"
    assert live_data.sniff(b'  [{"a": 1}]', "application/octet-stream") == "json"
    with pytest.raises(LiveDataError, match="web page"):
        live_data.sniff(b"<!DOCTYPE html><html><body>Sign in</body></html>", "text/html; charset=utf-8")
    with pytest.raises(LiveDataError, match=r"\.xls"):
        live_data.sniff(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "")
    with pytest.raises(LiveDataError):
        live_data.sniff(b"   ", "")


# ----------------------------------------------------------------------------- JSON
def test_records_are_found_automatically_or_by_path():
    doc = {"meta": {"page": 1}, "data": {"items": [{"id": 1}, {"id": 2}]}}
    assert live_data.find_records(doc) == [{"id": 1}, {"id": 2}]
    assert live_data.find_records(doc, "data.items") == [{"id": 1}, {"id": 2}]
    assert live_data.find_records({"value": [{"a": 1}], "other": [{"b": 2}]}) == [{"a": 1}]
    assert live_data.find_records({"a": 1}) == [{"a": 1}]
    with pytest.raises(LiveDataError, match="wasn't found"):
        live_data.find_records(doc, "data.nope")


def test_nested_json_becomes_flat_columns(monkeypatch):
    monkeypatch.setattr(settings, "live_max_rows", 2)
    body = json.dumps({"results": [
        {"id": 1, "customer": {"name": "Acme", "address": {"city": "Pune"}}, "tags": ["a", "b"], "paid": True, "total": 12.5},
        {"id": 2, "customer": {"name": "Initech"}, "lines": [{"sku": "X"}], "note": None},
        {"id": 3},
    ]}).encode()
    p = live_data.json_payload(body, None, "api.example.com")
    rows = _rows(p.data)
    assert rows[0] == ["id", "customer.name", "customer.address.city", "tags", "paid", "total", "lines", "note"]
    assert rows[1] == ["1", "Acme", "Pune", "a, b", "true", "12.5", "", ""]
    assert rows[2][6] == '[{"sku": "X"}]'
    assert p.ext == "csv" and p.rows == 2 and p.truncated is True and p.source == "api.example.com"


def test_csv_output_names_blank_and_repeated_columns():
    data, n, more = live_data.rows_to_csv(["a", "", "A", None], [[1, 2, 3, 4]], 10)
    assert _rows(data)[0] == ["a", "column_2", "A_2", "column_4"] and n == 1 and not more


# ----------------------------------------------------------------------------- SQL
@pytest.mark.parametrize(
    "q",
    [
        "SELECT * FROM sales",
        "  select region, sum(total) from sales group by region;",
        "WITH t AS (SELECT 1 AS x) SELECT * FROM t",
        "(SELECT 1) UNION (SELECT 2)",
        "SELECT 'please delete; drop table x' AS note -- update later\nFROM t",
        "SELECT /* insert here */ id FROM t WHERE name = 'O''Brien'",
        "SELECT $$ drop table $$ AS s",
        "SELECT replace(name, 'a', 'b'), created_at::date FROM t ORDER BY 1 FETCH FIRST 10 ROWS ONLY",
        'SELECT "update", [delete] FROM t',
    ],
)
def test_read_only_queries_pass(q):
    assert live_data.check_select_only(q).lower().lstrip(" (").startswith(("select", "with"))


@pytest.mark.parametrize(
    "q",
    [
        "DELETE FROM sales",
        "SELECT 1; DROP TABLE sales",
        "SELECT * INTO backup FROM sales",
        "WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d",
        "SELECT * FROM t FOR UPDATE",
        "EXEC sp_who",
        "SELECT pg_sleep(30)",
        "SELECT set_config('default_transaction_read_only', 'off', false)",
        "SELECT 1 UPDATE t SET a = 1",  # T-SQL batches need no ';'
        "SHOW TABLES",
        "SELECT 'unterminated",
        "SELECT 1 /* open",
        "",
    ],
)
def test_writes_and_tricks_are_refused(q):
    with pytest.raises(LiveDataError):
        live_data.check_select_only(q)


def test_dialect_specific_quoting():
    with pytest.raises(LiveDataError, match="executable comments"):
        live_data.check_select_only("SELECT 1 /*!50000 , (DELETE FROM t) */", "mysql")
    # MySQL backslash escapes keep the literal open; PostgreSQL's standard strings end at the second quote
    assert live_data.check_select_only(r"SELECT 'it\'s; fine' AS s", "mysql")
    with pytest.raises(LiveDataError):
        live_data.check_select_only(r"SELECT 'a\'; DELETE FROM t; --'", "postgresql")


def test_sql_connections_never_expose_urls(monkeypatch):
    monkeypatch.setattr(settings, "live_sql_connections", {"sales": "postgresql+psycopg://u:secret@db/sales", "old": "oracle://u:p@h/x"})
    out = live_data.sql_connections()
    assert out == [
        {"name": "old", "dialect": "oracle", "label": "oracle", "supported": False},
        {"name": "sales", "dialect": "postgresql", "label": "PostgreSQL", "supported": True},
    ]
    assert "secret" not in json.dumps(out)
    with pytest.raises(LiveDataError, match="no SQL connection"):
        live_data.run_sql("missing", "SELECT 1")
    with pytest.raises(LiveDataError, match="support"):
        live_data.run_sql("old", "SELECT 1")


def test_only_analysts_and_admins_may_query_sql():
    assert "data:query" not in permissions_for(["viewer"])
    assert "data:query" in permissions_for(["analyst"]) and "data:query" in permissions_for(["admin"])


# ----------------------------------------------------------------------------- endpoints
@pytest.fixture
def client(monkeypatch):
    from app.api import live

    monkeypatch.setattr(settings, "auth_enabled", False)
    monkeypatch.setattr(live, "check_rate", lambda *a, **k: None)
    monkeypatch.setattr(live, "_audit", lambda *a, **k: None)
    app = FastAPI()
    app.include_router(live.router)
    return TestClient(app)


def test_api_endpoint_returns_parsed_rows(client, monkeypatch):
    monkeypatch.setattr(live_data, "fetch", lambda url, headers=None: (b'{"data": [{"a": 1}, {"a": 2}]}', "application/json"))
    r = client.post("/api/live/api", json={"url": PUBLIC + "/v1/orders", "header_name": "Authorization", "header_value": "Bearer x"})
    assert r.status_code == 200
    body = r.json()
    assert body["ext"] == "csv" and body["rows"] == 2 and body["truncated"] is False
    assert _rows(base64.b64decode(body["data_b64"])) == [["a"], ["1"], ["2"]]


def test_link_endpoint_reports_problems_as_422(client, monkeypatch):
    monkeypatch.setattr(live_data, "fetch", lambda url, headers=None: (b"<html>Sign in</html>", "text/html"))
    r = client.post("/api/live/link", json={"url": "https://docs.google.com/spreadsheets/d/abc/edit"})
    assert r.status_code == 422 and "web page" in r.json()["detail"]


def test_bad_header_names_are_refused(client):
    r = client.post("/api/live/api", json={"url": PUBLIC + "/x", "header_name": "Host", "header_value": "evil"})
    assert r.status_code == 422 and "header name" in r.json()["detail"]
