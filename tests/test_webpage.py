import gzip
import http.server
import socket
import threading
import time

import pytest

from shelfgap import importer, webpage
from shelfgap.app import create_app

H = {"X-Shelfgap": "1"}
FILMS = [("Amber Harbor", 1972), ("Silent Orchard", 1994), ("Lost River", 1988), ("Copper Moon", 2001), ("Paper Lanterns", 1966), ("The Tin Garden", 1954)]
ITEMS = "".join(f"<li><div><h3><a href='/m/{y}'>{t}</a><span>({y})</span></h3></div><p>A story about people in a town.</p></li>" for t, y in FILMS)
LIST = f"""<!doctype html><html><head><title>Top films | Example</title><script>var a = "<li>No</li>"</script></head><body>
<nav><ul><li>Home</li><li>Movies</li></ul></nav><h1>The 6 Best Movies of All Time</h1><p>By Someone, chosen by our readers.</p>
<ol>{ITEMS}</ol><a href="/list?page=2">2</a><a href="/list?page=3">3</a><footer>All rights reserved</footer></body></html>"""


class Site(http.server.BaseHTTPRequestHandler):
    robots, seen = "", []

    def do_GET(self):
        self.seen.append((self.path, self.headers["User-Agent"], self.headers["Host"]))
        code, head, body = 200, {"Content-Type": "text/html; charset=utf-8"}, LIST
        if self.path == "/robots.txt":
            body = Site.robots
        elif self.path == "/moved":
            code, head["Location"] = 302, "/list"
        elif self.path == "/inside":
            code, head["Location"] = 302, "http://192.168.1.1/admin"
        elif self.path == "/loop":
            code, head["Location"] = 302, "/loop"
        elif self.path == "/no":
            code = 403
        elif self.path == "/gone":
            code = 404
        elif self.path == "/picture":
            head["Content-Type"] = "image/png"
        elif self.path == "/big":
            body = "x" * 5000
        elif self.path == "/bomb":
            head["Content-Encoding"], body = "gzip", gzip.compress(b"x" * 5_000_000)
        elif self.path == "/packed":
            head["Content-Encoding"], body = "gzip", gzip.compress(LIST.encode())
        elif self.path == "/empty":
            body = "<html><body><div id=app></div><script src=/a.js></script></body></html>"
        self.send_response(code)
        for k, v in head.items():
            self.send_header(k, v)
        self.end_headers()
        if self.path == "/slow":
            for _ in range(40):
                try:
                    self.wfile.write(b"x")
                    self.wfile.flush()
                except OSError:
                    return
                time.sleep(.1)
            return
        self.wfile.write(body if isinstance(body, bytes) else body.encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def site(monkeypatch):
    """A website on this machine, which pretends that films.example is a public address."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    look, connect, asked = webpage.lookup, socket.create_connection, []
    monkeypatch.setattr(webpage, "lookup", lambda host, port: ["93.184.215.14"] if host == "films.example" else look(host, port))

    def to(address, **k):
        asked.append(address)
        return connect(server.server_address if address[0] == "93.184.215.14" else address, **k)
    monkeypatch.setattr(webpage.socket, "create_connection", to)
    Site.robots, Site.seen = "", []
    server.asked = asked
    yield server
    server.shutdown()


@pytest.mark.parametrize("ip,ok", [
    ("93.184.215.14", True), ("2606:4700::6810:84e5", True), ("192.168.1.5", False), ("10.0.0.1", False), ("172.17.0.1", False), ("127.0.0.1", False),
    ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("224.0.0.1", False), ("::1", False), ("fe80::1%eth0", False), ("fd00::1", False),
    ("::ffff:192.168.1.5", False), ("64:ff9b::c0a8:105", False), ("2002:c0a8:0105::1", False), ("255.255.255.255", False)])
def test_which_addresses_are_public(ip, ok):
    assert webpage.public(ip) == ok


@pytest.mark.parametrize("url", ["http://localhost/x", "http://127.0.0.1/", "http://2130706433/", "http://0x7f.1/x", "http://[::1]/", "https://192.168.1.77/a", "http://192.168.1.1:80/",
                                 "http://93.184.215.14:32400/", "ftp://films.example/x", "file:///etc/passwd", "http://user:pw@films.example/", "http://", "gopher://a.b/c"])
def test_addresses_that_are_never_read(url):
    with pytest.raises(ValueError):
        webpage.fetch(url)


def test_one_private_address_is_enough_to_refuse(monkeypatch):
    monkeypatch.setattr(webpage.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.215.14", 80)), (2, 1, 6, "", ("192.168.1.5", 80))])
    with pytest.raises(ValueError, match="private network"):
        webpage.fetch("http://mixed.example/")


def test_reading_a_page(site):
    link, name, entries, extra = (lambda r: (r[4]["link"], r[1], r[2], r[4]))(importer.page("http://films.example/moved", []))
    assert [(e["title"], e["year"], e["rank"]) for e in entries] == [(t, y, n) for n, (t, y) in enumerate(FILMS, 1)]
    assert (link, name, extra["next"]) == ("http://films.example/list", "The 6 Best Movies of All Time", "http://films.example/list?page=2")
    assert Site.seen[0][0] == "/robots.txt" and all(a.startswith("Shelfgap/") and h == "films.example" for _, a, h in Site.seen)
    assert {a[0] for a in site.asked} == {"93.184.215.14"}  # connects to what was checked, not to the name
    assert len(importer.page("http://films.example/packed", [])[2]) == 6


@pytest.mark.parametrize("path,says", [("inside", "private network"), ("loop", "somewhere else"), ("no", "doesn't let programs"), ("gone", "no page"),
                                       ("picture", "isn't a web page"), ("big", "too big"), ("bomb", "too big"), ("slow", "too long")])
def test_pages_that_cant_be_read(site, monkeypatch, path, says):
    monkeypatch.setattr(webpage, "MOST", 4000)
    monkeypatch.setattr(webpage, "WAIT", 1.5)
    start = time.monotonic()
    with pytest.raises(ValueError, match=says):
        webpage.fetch("http://films.example/" + path)
    assert time.monotonic() - start < 4 and not any(a[0].startswith("192.") for a in site.asked)


def test_robots(site):
    Site.robots = "User-agent: *\nDisallow: /li\n\nUser-agent: Other\nUser-agent: Shelfgap\nDisallow: /\nAllow: /list$"
    assert webpage.fetch("http://films.example/list")[0].endswith("/list")
    with pytest.raises(webpage.Refused, match="doesn't let programs"):
        webpage.fetch("http://films.example/list?page=2")
    assert not any("page=2" in s[0] for s in Site.seen)
    assert webpage.allowed("User-agent: *\nDisallow:", "/x") and not webpage.allowed("User-agent: *\nDisallow: /*/lists/", "/a/lists/b")


def test_page_text():
    page = webpage.Page("<ol reversed><li>1. One</li></ol><ol start=5><li><div></div><b>Heat</b><span>1995</span><li>Alien</ol><table><tr><td>1<td>Jaws</table><p hidden>a&amp;b<br>c</p><ul><li>x</ul>")
    assert page.text().split("\n") == ["1. One", "5. Heat 1995", "6. Alien", "1\tJaws", "a&b", "c", "x"]


def test_titles_only_in_posters_or_in_the_data():
    posters = "<html><body>" + "".join(f"<img src=a alt='{t} ({y})'>" for t, y in FILMS) + "</body></html>"
    data = """<script type="application/ld+json">{"@graph":[{"@type":"ItemList","itemListElement":[%s]}]}</script><p>Loading</p>""" % ",".join(
        '{"@type":"ListItem","position":%d,"item":{"@type":"Movie","name":"%s","datePublished":"%d-01-01","url":"https://films.example/title/tt00000%02d/"}}' % (n, t, y, n) for n, (t, y) in enumerate(FILMS, 1))
    old = webpage.fetch
    try:
        for html in (posters, data):
            webpage.fetch = lambda url: (url, html, True)
            assert [(e["title"], e["year"]) for e in importer.page("https://films.example/", [])[2]] == FILMS
        assert importer.page("https://films.example/", [])[2][1]["rank"] == 2
    finally:
        webpage.fetch = old


def test_import_from_an_address(site, tmp_path):
    c = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()
    r = c.post("/api/import", json={"text": "films.example/list"}, headers=H)
    assert r.status_code == 400  # https is assumed, and this site has none
    r = c.post("/api/import", json={"text": "http://films.example/list"}, headers=H).json
    assert (len(r["entries"]), r["ranked"], r["link"], r["source"]) == (6, True, "http://films.example/list", None)
    assert "browser" in c.post("/api/import", json={"text": "http://films.example/empty"}, headers=H).json["error"]
    assert "private" in c.post("/api/import", json={"text": "http://localhost/x"}, headers=H).json["error"]
