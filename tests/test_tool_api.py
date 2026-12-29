import asyncio
import json
import re
import sqlite3
from contextlib import closing
from importlib.resources import files

import pytest

pytest.importorskip("fastapi", reason="needs `uv sync --extra tool`")

from fastapi.testclient import TestClient

from esa_audit.tool.__main__ import main, parse
from esa_audit.tool.app import MAX_BODY, create_app
from esa_audit.tool.session import Session
from esa_audit.tool.sources import demo_source

ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def client(tmp_path):
    session = Session(demo_source(), tmp_path / "api.sqlite")
    with TestClient(create_app(session), base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        yield client
    session.close()


def test_answer_and_silence_through_the_api(client):
    assert client.get("/api/state").json()["alerts"] == []
    client.post("/api/advance", json={})
    client.post("/api/alerts/0/answer", json={"label": "normal"})
    state = client.post("/api/advance", json={}).json()
    assert [alert["held_back"] for alert in state["alerts"]] == [False, True]

    detail = client.get("/api/alerts/1").json()
    assert detail["comparison"]["id"] == 0
    state = client.post("/api/alerts/1/answer", json={"label": "anomaly"}).json()
    assert state["alerts"][1]["answer"] == "anomaly"
    assert client.post("/api/restart", json={}).json()["alerts"] == []


def test_the_future_is_not_exposed(client):
    client.post("/api/advance", json={})
    assert client.get("/api/alerts/1").status_code == 404
    answer = client.post("/api/alerts/1/answer", json={"label": "normal"})
    assert answer.status_code == 404
    assert "not arrived" in answer.json()["detail"]


def test_only_this_computer_can_open_the_tool(tmp_path, monkeypatch):
    asked = []

    def create_server(address):
        asked.append(address)
        raise OSError  # Nothing is opened.

    monkeypatch.setattr("socket.create_server", create_server)
    assert main(["--demo", "--db", str(tmp_path / "x.sqlite"), "--port", "8123"]) == 1
    assert asked == [("127.0.0.1", 8123)]


def test_unknown_labels_are_refused(client):
    client.post("/api/advance", json={})
    assert client.post("/api/alerts/0/answer", json={"label": "maybe"}).status_code == 422


def test_other_websites_cannot_answer_for_the_operator(client):
    # A page on another site can send a form without asking, but not JSON.
    for path in ("/api/advance", "/api/restart", "/api/alerts/0/answer"):
        reply = client.post(
            path, content='{"label": "normal"}', headers={"Content-Type": "text/plain"}
        )
        assert reply.status_code == 415
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/api/state").json()["alerts"] == []


def test_only_the_page_served_on_this_host_and_port_can_write(client):
    before = client.post("/api/advance", json={}).json()
    del client.headers["origin"]
    for headers in (
        {},
        {"Origin": "null"},
        {"Origin": "https://evil.example"},
        {"Origin": "http://localhost:8000"},
        {"Origin": "http://127.0.0.1:8001"},
        {"Origin": "https://127.0.0.1:8000"},
        {"Origin": ORIGIN, "Sec-Fetch-Site": "same-site"},
    ):
        for path in ("/api/alerts/0/answer", "/api/advance", "/api/restart"):
            assert client.post(path, json={"label": "normal"}, headers=headers).status_code == 403
            assert client.get("/api/state").json() == before

    url = "http://localhost:8010"
    headers = {"Origin": url, "Sec-Fetch-Site": "same-origin"}
    assert client.post(url + "/api/advance", json={}, headers=headers).status_code == 200


def test_an_edit_while_running_blocks_the_next_decision(client, tmp_path):
    client.post("/api/advance", json={})
    client.post("/api/alerts/0/answer", json={"label": "anomaly"})
    with closing(sqlite3.connect(tmp_path / "api.sqlite")) as db:
        db.execute("UPDATE answers SET label = 'normal'")
        db.commit()
        reply = client.post("/api/advance", json={})
        assert reply.status_code == 409
        assert "Broken chain" in reply.json()["detail"]
        assert db.execute("SELECT count(*) FROM decisions").fetchone() == (1,)


def test_altered_answers_are_not_shown(client, tmp_path):
    client.post("/api/advance", json={})
    client.post("/api/alerts/0/answer", json={"label": "anomaly"})
    with closing(sqlite3.connect(tmp_path / "api.sqlite")) as db, db:
        db.execute("UPDATE answers SET label = 'normal'")
    for path in ("/api/state", "/api/alerts/0"):
        reply = client.get(path)
        assert reply.status_code == 409
        assert "Broken chain" in reply.json()["detail"]


def test_unknown_fields_are_refused(client):
    before = client.post("/api/advance", json={}).json()
    for path in ("/api/alerts/0/answer", "/api/advance", "/api/restart"):
        assert client.post(path, json={"label": "normal", "x": 1}).status_code == 422
    assert client.post("/api/advance", json={"label": "normal"}).status_code == 422
    assert client.get("/api/state").json() == before


def in_pieces(body):
    """Send the body without Content-Length, in chunks smaller than the limit."""
    for start in range(0, len(body), 100):
        yield body[start : start + 100]


@pytest.mark.parametrize("send", [bytes, in_pieces])
def test_large_bodies_are_refused(client, send):
    before = client.post("/api/advance", json={}).json()
    kind = {"Content-Type": "application/json"}
    padding = b" " * MAX_BODY
    for path, body in (
        ("/api/alerts/0/answer", b'{"label": "normal"}'),
        ("/api/advance", b"{}"),
        ("/api/restart", b"{}"),
    ):
        reply = client.post(path, content=send(body + padding), headers=kind)
        assert reply.status_code == 413
        assert client.get("/api/state").json() == before

    fits = b'{"label": "normal"}'.ljust(MAX_BODY)
    reply = client.post("/api/alerts/0/answer", content=send(fits), headers=kind)
    assert reply.status_code == 200


def test_a_large_body_is_not_read_to_the_end(client):
    sent = []

    def endless():
        while len(sent) < 100:
            sent.append(MAX_BODY)
            yield b" " * MAX_BODY

    async def receive():
        return {"type": "http.request", "body": next(chunks), "more_body": True}

    async def send(message):
        replies.append(message)

    chunks, replies = endless(), []
    headers = {"host": "127.0.0.1:8000", "origin": ORIGIN, "content-type": "application/json"}
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/advance",
        "query_string": b"",
        "headers": [(name.encode(), value.encode()) for name, value in headers.items()],
    }
    asyncio.run(client.app(scope, receive, send))
    assert replies[0]["status"] == 413
    assert len(sent) <= 3


def test_the_page_loads_nothing_from_outside(client):
    page = client.get("/")
    assert page.headers["content-security-policy"].startswith("default-src 'self'")
    assert client.get("/docs").status_code == 404  # FastAPI's page loads scripts from a CDN.
    static = files("esa_audit.tool") / "static"
    for entry in static.iterdir():
        if entry.name.endswith((".html", ".css", ".js", ".json")):
            text = entry.read_text(encoding="utf-8")
            assert not re.search(
                r"""(src=|@import|url\(|<link[^>]*href=|fetch\()\s*["']?https?:""", text
            )
            assert "innerHTML" not in text  # Text from the data must never become markup.


def test_skip_link_target_keeps_a_visible_focus_indicator():
    style = (files("esa_audit.tool") / "static" / "style.css").read_text(encoding="utf-8")
    assert not re.search(r"main:focus\s*\{[^}]*outline\s*:\s*(none|0)\b", style, re.DOTALL)


def test_no_script_message_is_available_in_both_languages():
    html = (files("esa_audit.tool") / "static" / "index.html").read_text(encoding="utf-8")
    message = re.search(r"<noscript>(.*?)</noscript>", html, re.DOTALL).group(1)
    assert re.search(r'<p lang="en">.+</p>', message)
    assert re.search(r'<p lang="es">.+</p>', message)


def test_recommend_mode_through_the_api(tmp_path):
    session = Session(demo_source(), tmp_path / "rec.sqlite", recommend=True)
    try:
        with TestClient(create_app(session), base_url=ORIGIN, headers={"Origin": ORIGIN}) as api:
            assert api.get("/api/state").json()["recommend"] is True
            api.post("/api/advance", json={})
            api.post("/api/alerts/0/answer", json={"label": "normal"})
            state = api.post("/api/advance", json={}).json()
            assert [a["held_back"] for a in state["alerts"]] == [False, False]
            assert [a["would_hold"] for a in state["alerts"]] == [False, True]
            detail = api.get("/api/alerts/1").json()
            assert detail["comparison"]["id"] == 0
            assert detail["comparison"]["label_then"] == "normal"
    finally:
        session.close()


def test_translations_have_identical_keys_and_placeholders(client):
    reply = client.get("/static/texts.json")
    assert reply.status_code == 200
    assert reply.headers["content-security-policy"].startswith("default-src 'self'")

    static = files("esa_audit.tool") / "static"
    texts = json.loads((static / "texts.json").read_text(encoding="utf-8"))
    assert set(texts) == {"en", "es"}
    en, es = texts["en"], texts["es"]
    assert set(en) == set(es)
    assert len(en) > 0
    js = (static / "app.js").read_text(encoding="utf-8")
    error_keys = {
        400: "err_bad_host",
        403: "err_origin",
        404: "err_not_arrived",
        409: "err_broken_chain",
        413: "err_too_large",
        415: "err_json_required",
        422: "err_invalid_request",
    }
    for status, key in error_keys.items():
        assert key in en
        assert f'{status}: "{key}"' in js
    for key in en:
        assert isinstance(en[key], str) and en[key].strip(), f"Empty en[{key!r}]"
        assert isinstance(es[key], str) and es[key].strip(), f"Empty es[{key!r}]"
        assert set(re.findall(r"\{(\w+)\}", en[key])) == set(re.findall(r"\{(\w+)\}", es[key])), (
            f"Mismatched placeholders for {key!r}"
        )

    # Showing past cases did not meet its rules (docs/resultados/precedentes.md): say so.
    for key in ("mode_recommend", "welcome_rec_s4", "help_p1_recommend"):
        assert "experimental" in en[key].lower(), f"en[{key!r}] must say it is experimental"
        assert "experimental" in es[key].lower(), f"es[{key!r}] must say it is experimental"

    html = (static / "index.html").read_text(encoding="utf-8")
    used = set(re.findall(r'data-i18n(?:-aria)?="([a-z0-9_]+)"', html))
    used |= set(re.findall(r"""\b(?:t|tNodes|say)\(\s*["']([a-z0-9_]+)["']""", js))
    missing = used - set(en)
    assert not missing, f"Missing translation keys: {sorted(missing)}"


def test_command_line(capsys):
    assert parse(["--demo"]).demo
    assert parse(["--demo"]).recommend is False
    assert parse(["--demo", "--recommend"]).recommend is True
    with pytest.raises(SystemExit):
        parse([])
    assert main(["--data", "nowhere", "--end", "2008-01-01", "--port", "0"]) == 1
    assert "2007-01-01" in capsys.readouterr().err


@pytest.mark.parametrize("body", ['{"x": 1e400}', '{"x": NaN}', '{"x": "\\ud800"}', '{"x": 1}'])
def test_odd_values_get_a_plain_refusal(client, body):
    reply = client.post("/api/advance", content=body, headers={"Content-Type": "application/json"})
    assert (reply.status_code, reply.json()) == (422, {"detail": "Invalid request."})
    assert client.get("/api/state").json()["alerts"] == []
