import pytest

from shelfgap.app import create_app
from shelfgap.store import Store

H = {"X-Shelfgap": "1"}


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    return lambda password=None: create_app(str(tmp_path), "http://localhost:1", "", password, 0)


def post(client, url, code=200, **data):
    r = client.post(url, json=data, headers=H)
    assert r.status_code == code, r.get_data(as_text=True)
    return r.get_json()


def test_fresh_install_asks_for_a_password(make):
    app = make()
    a, b = app.test_client(), app.test_client()
    for url in ("/", "/thumb/1"):
        assert a.get(url).headers["Location"] == "/login"
    for url in ("/api/status", "/api/library", "/api/drives", "/api/signin"):
        assert a.get(url).status_code == 401
    post(a, "/api/signin", 401)
    assert b"Choose a password" in a.get("/login").data and a.get("/static/login.js").status_code == 200
    assert "8 characters" in post(a, "/api/password", 400, password="short")["error"]
    post(a, "/api/password", password="long enough")
    assert a.get("/").status_code == 200 and a.get("/api/status").get_json()["password"] == "set"
    # Nobody else gets in, or can take over by choosing a password again.
    assert b.get("/").status_code == 302 and b"Choose" not in b.get("/login").data
    post(b, "/api/password", 401, password="mine now please")
    post(b, "/api/login", 400, password="wrong")
    post(b, "/api/login", password="long enough")
    # A new password needs the current one, and signs others out.
    post(a, "/api/password", 400, password="another one", current="nope")
    post(a, "/api/password", password="another one", current="long enough")
    assert a.get("/api/status").status_code == 200 and b.get("/api/status").status_code == 401
    # It is kept over a restart, as a hash. So is the sign-in.
    cookie = a.get_cookie("shelfgap").value
    c = make().test_client()
    c.set_cookie("shelfgap", cookie)
    assert c.get("/api/status").status_code == 200
    post(c, "/api/logout")
    assert c.get("/api/status").status_code == 401


def test_going_without(make):
    client = make().test_client()
    assert client.post("/api/password", json={"password": ""}).status_code == 403  # another website can't choose
    post(client, "/api/password", password="")
    assert make().test_client().get("/").status_code == 200


def test_older_install_is_not_locked_out(make, tmp_path):
    Store(str(tmp_path)).set("token", "x")
    client = make().test_client()
    assert client.get("/").status_code == 200 and client.get("/api/status").get_json()["password"] == "open"
    post(client, "/api/password", password="long enough")
    assert make().test_client().get("/").status_code == 302


def test_settings_file_wins_and_guessing_stops(make):
    post(make().test_client(), "/api/password", password="forgotten one")
    client = make("from the file").test_client()
    for _ in range(10):
        post(client, "/api/login", 400, password="wrong")
    assert "Too many" in post(client, "/api/login", 400, password="from the file")["error"]
    client = make("from the file").test_client()
    post(client, "/api/login", password="from the file")
    assert "settings file" in post(client, "/api/password", 400, password="something else")["error"]


def test_a_page_from_before_an_update(tmp_path):
    c = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()
    now = c.get("/api/status").headers["X-Shelfgap-Version"]
    assert f'data-version="{now}"' in c.get("/").get_data(as_text=True)
    send = lambda page: c.post("/api/import", json={"text": "Amber Harbor (1972)"}, headers={"X-Shelfgap": page} if page else {})  # noqa: E731
    assert [send(p).status_code for p in (now, "1", "12345", None)] == [200, 200, 409, 403]
    assert "Reload" in send("12345").get_json()["error"]
