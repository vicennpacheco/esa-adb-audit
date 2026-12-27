import re
import sqlite3
from contextlib import closing
from importlib.resources import files

import pytest

pytest.importorskip("fastapi", reason="needs `uv sync --extra tool`")

from fastapi.testclient import TestClient

from esa_audit.tool.__main__ import main, parse
from esa_audit.tool.app import create_app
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


def test_the_page_loads_nothing_from_outside(client):
    page = client.get("/")
    assert page.headers["content-security-policy"].startswith("default-src 'self'")
    assert client.get("/docs").status_code == 404  # FastAPI's page loads scripts from a CDN.
    static = files("esa_audit.tool") / "static"
    for name in ("index.html", "style.css", "app.js"):
        text = (static / name).read_text(encoding="utf-8")
        assert not re.search(
            r"""(src=|@import|url\(|<link[^>]*href=|fetch\()\s*["']?https?:""", text
        )
        assert "innerHTML" not in text  # Text from the data must never become markup.


def test_command_line(capsys):
    assert parse(["--demo"]).demo
    with pytest.raises(SystemExit):
        parse([])
    assert main(["--data", "nowhere", "--end", "2008-01-01", "--port", "0"]) == 1
    assert "2007-01-01" in capsys.readouterr().err
