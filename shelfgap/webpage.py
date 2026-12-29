"""Reads a web page that a list is on, for someone who gave its address.

Shelfgap runs inside home networks, so an address must never lead to a device there: every host is looked up first, only
public addresses are used, and the connection goes to exactly the address that was checked. Each redirect is checked
again. Sites can say no, through robots.txt or by refusing, and that is taken for an answer.
"""
import gzip
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import zlib
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

from . import __version__

AGENT = f"Shelfgap/{__version__} (personal Plex manager)"
MOST, WAIT, HOPS = 6 * 1024 * 1024, 25, 5
PASTE = "Open the page yourself, copy the list and paste it here."


class Refused(ValueError):
    """The page can't be read this way, but a person may still be able to open and copy it."""


def public(ip):
    ip = ipaddress.ip_address(ip.split("%")[0])
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo or (0, None))[1]
        if ip in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(ip) & 0xffffffff)
        if inner:
            return public(str(inner))
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def lookup(host, port):
    try:
        found = list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except (OSError, UnicodeError):
        raise Refused(f"There is no website called {host}.")
    if not found or not all(public(ip) for ip in found):
        raise ValueError(f"{host} is on a private network. Shelfgap only reads pages from the public internet.")
    return found


def split(url):
    """The parts of an address that is allowed to be read."""
    try:
        u = urlsplit(url.strip())
        host, port = (u.hostname or "").rstrip("."), u.port
        host = host if ":" in host else host.encode("idna").decode()
    except (ValueError, UnicodeError):
        raise ValueError("That isn't a web address.")
    if u.scheme not in ("http", "https") or not host or u.username is not None or port not in (None, 80, 443):
        raise ValueError("Only ordinary web addresses work, starting with https://.")
    path = quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._") + ("?" + quote(u.query, safe="/%:@!$&'()*+,;=~-._?") if u.query else "")
    return u.scheme, host, port or (443 if u.scheme == "https" else 80), path


def _get(url, until, most):
    """One request, without following anything. Returns (status, headers, body)."""
    scheme, host, port, path = split(url)
    error = None
    for ip in lookup(host, port)[:3]:
        left = until - time.monotonic()
        if left <= 0:
            break
        conn = http.client.HTTPConnection(host, port, timeout=min(left, 10))
        stop, held = None, []
        try:
            sock = socket.create_connection((ip, port), timeout=min(left, 10))
            held = [sock]
            # A site that sends one byte now and then would never run into the timeout of a single read.
            stop = threading.Timer(max(until - time.monotonic(), .1), lambda: _close(held[0]))
            stop.daemon = True
            stop.start()
            if scheme == "https":
                held[0] = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            conn.sock = held[0]  # already connected, so nothing looks the name up a second time
            name = f"[{host}]" if ":" in host else host
            conn.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
            for k, v in (("Host", name if port in (80, 443) else f"{name}:{port}"), ("User-Agent", AGENT), ("Accept", "text/html,text/plain;q=0.9"),
                         ("Accept-Language", "en,*;q=0.5"), ("Accept-Encoding", "gzip"), ("Connection", "close")):
                conn.putheader(k, v)
            conn.endheaders()
            r = conn.getresponse()
            body = b"" if r.status in (301, 302, 303, 307, 308) else r.read(most + 1)
            if len(body) > most:
                raise Refused("That page is too big to read. " + PASTE)
            if time.monotonic() > until:
                break
            if "gzip" in (r.getheader("Content-Encoding") or ""):
                body = _unzip(body, most)
            return r.status, r.headers, body
        except (OSError, http.client.HTTPException, AttributeError) as e:  # AttributeError: closed by the timer
            error = e
        finally:
            if stop:
                stop.cancel()
            conn.close()
            if held:
                held[0].close()
    if isinstance(error, ssl.SSLCertVerificationError):
        raise Refused(f"The security certificate of {host} isn't valid. " + PASTE)
    if error is None or isinstance(error, TimeoutError) or time.monotonic() > until - 1:
        raise Refused(f"{host} took too long to answer. Try again, or paste the list.")
    raise Refused(f"Shelfgap can't reach {host}. " + PASTE)


def _close(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _unzip(body, most):
    try:
        out = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(body, most + 1)
    except (zlib.error, gzip.BadGzipFile):
        raise Refused("That page can't be read. " + PASTE)
    if len(out) > most:
        raise Refused("That page is too big to read. " + PASTE)
    return out


def allowed(robots, path):
    """What a site's robots.txt says about reading this page: the rules for Shelfgap, or else those for everyone."""
    groups, names, rules = {}, [], None
    for line in robots.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if rules is None or rules:  # a new group starts after rules
                names, rules = [], []
            names.append(value.lower())
            for n in names[-1:]:
                groups.setdefault(n, [])
        elif key in ("allow", "disallow") and names:
            rules.append(1)
            for n in names:
                if value:
                    groups[n].append((key == "allow", value))
    best = (-1, True)
    for allow, rule in groups.get("shelfgap", groups.get("*", [])):
        end = rule.endswith("$")
        pattern = ".*".join(re.escape(p) for p in re.split(r"\*+", rule.rstrip("$")[:500]))
        if re.match(pattern + ("$" if end else ""), path):
            best = max(best, (len(rule), allow))
    return best[1]


def fetch(url):
    """The text of a page, following redirects. Returns (address, html or text, is it html)."""
    until, asked = time.monotonic() + WAIT, set()
    for _ in range(HOPS + 1):
        scheme, host, port, path = split(url)
        no = Refused(f"{host} doesn't let programs like Shelfgap read this page. " + PASTE)
        if (scheme, host, port) not in asked:
            asked.add((scheme, host, port))
            status, _, robots = _get(f"{scheme}://{f'[{host}]' if ':' in host else host}:{port}/robots.txt", until, 1024 * 1024)
            rules = robots.decode("utf-8", "replace") if status == 200 else ""
        if not allowed(rules, path):
            raise no
        status, headers, body = _get(url, until, MOST)
        if status in (301, 302, 303, 307, 308) and headers.get("Location"):
            url = urljoin(url, headers["Location"])
            continue
        if status in (401, 402, 403, 405, 406, 429, 451, 503) or status == 202 or headers.get("cf-mitigated"):
            raise no
        if status in (404, 410):
            raise Refused(f"{host} has no page at that address.")
        if status != 200:
            raise Refused(f"{host} answered with an error ({status}). " + PASTE)
        kind = headers.get_content_type()
        if kind not in ("text/html", "application/xhtml+xml", "text/plain", "text/csv"):
            raise Refused("That address isn't a web page. " + PASTE)
        return url, _decode(body, headers.get_content_charset()), "html" in kind
    raise Refused("That address keeps sending Shelfgap somewhere else. " + PASTE)


def _decode(body, charset):
    named = re.search(rb"""<meta[^>]+charset=["']?([\w-]+)""", body[:4096], re.I)
    for name in (charset, named and named[1].decode("ascii"), "utf-8"):
        try:
            return body.decode(name)
        except (LookupError, UnicodeDecodeError, TypeError):
            pass
    return body.decode("cp1252", "replace")


BLOCK = set("address article aside blockquote body dd details div dl dt fieldset figcaption figure form h1 h2 h3 h4 h5 h6 header hr li main ol p pre section summary table tbody thead tr ul br".split())
SKIP = set("script style noscript template svg nav footer select textarea iframe button".split())


class Page(HTMLParser):
    """Writes a page out as the text you'd get by copying it, with the numbers that a browser shows in ordered lists."""

    def __init__(self, html, alt=False):
        super().__init__(convert_charrefs=True)
        self.out, self.alt, self.skip, self.lists, self.mark = [], alt, [], [], ""
        self.data, self.script, self.links, self.link = [], None, [], None
        self.h1, self.in_h1, self.title, self.in_title, self.og, self.next = "", False, "", False, "", ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, a):
        a = dict(a)
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.append(tag)
        if tag == "script" and "ld+json" in (a.get("type") or ""):
            self.script = []
        if tag == "a":
            rel = (a.get("rel") or "").lower().split()
            self.link = [a.get("href") or "", "", a.get("aria-label") or a.get("title") or ""]
            self.links.append(self.link)
            if "next" in rel:
                self.next = self.next or a.get("href") or ""
        elif tag == "link" and "next" in (a.get("rel") or "").lower().split():
            self.next = a.get("href") or ""
        elif tag == "meta" and a.get("property") == "og:title":
            self.og = a.get("content") or ""
        elif tag == "title" and not self.title and not self.skip:
            self.in_title = True
        if self.skip:
            return
        if tag in SKIP:
            self.skip.append(tag)
            return
        if tag == "h1" and not self.h1:
            self.in_h1 = True
        if tag in BLOCK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append("\t")
        elif tag == "span":
            self.out.append("\0")
        elif tag == "img" and self.alt and a.get("alt"):
            self.out.append("\n" + a["alt"] + "\n")
        if tag in ("ol", "ul"):
            step = -1 if "reversed" in a else 1
            start = a.get("start") or ""
            self.lists.append([tag == "ol", int(start) if re.fullmatch(r"-?\d{1,6}", start) else 1 if step > 0 else None, step, len(self.out)])
        elif tag == "li" and self.lists and self.lists[-1][0] and self.lists[-1][1] is not None:
            last = self.lists[-1]
            if re.fullmatch(r"\d{1,6}", a.get("value") or ""):
                last[1] = int(a["value"])
            self.mark = f"{last[1]}. "
            last[1] += last[2]

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self.data.append("".join(self.script))
            self.script = None
        if tag == "a":
            self.link = None
        if tag == "title":
            self.in_title = False
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag == "h1":
            self.in_h1 = False
        if tag in ("ol", "ul") and self.lists:
            self.lists.pop()
        if tag == "li":
            self.mark = ""
        if tag in BLOCK:
            self.out.append("\n")
        elif tag == "span":
            self.out.append("\0")

    def handle_data(self, text):
        if self.script is not None:
            self.script.append(text)
        if self.link is not None:
            self.link[1] += text
        if self.in_title:
            self.title += text
            return
        if self.skip:
            return
        if self.in_h1:
            self.h1 += text
        text = re.sub(r"\s+", " ", text)
        if self.mark and text.strip():
            # Some pages write the number themselves as well.
            text, self.mark = (text if re.match(r"\s*#?\d+\s*[.):]", text) else self.mark + text.lstrip()), ""
        self.out.append(text)

    def text(self):
        text = "".join(self.out)
        text = re.sub(r"(?<=[^\W\d_])\0+(?=\d)|(?<=[\d)])\0+(?=[^\W\d_])", " ", text).replace("\0", "")  # Heat<span>1995</span>
        return "\n".join(x for x in (re.sub(r" *\t *", "\t", re.sub(r" +", " ", line)).strip() for line in text.split("\n")) if x)

    def names(self):
        """What the page may be called, best guess first."""
        clean = lambda s: re.sub(r"\s+", " ", unescape(s)).strip()
        title = re.split(r"\s+[|–—·-]\s+", clean(self.title))[0]
        return [x[:200] for x in (clean(self.h1), clean(self.og), title) if x]

    def after(self, url):
        """The address of the next page, if the list goes on there."""
        found = self.next
        here = urlsplit(url)
        if not found:
            now = re.search(r"(?:page[=/_-]?|[?&]p=)(\d+)", here.path + "?" + here.query, re.I)
            follow = str(int(now[1]) + 1 if now else 2)
            for href, text, label in self.links:
                text, label = re.sub(r"[\W_]+", " ", text).strip().lower(), re.sub(r"[\W_]+", " ", label).strip().lower()
                there = re.search(r"(?:page[=/_-]?|[?&]p=)(\d+)\b", href, re.I)
                if {text, label} & {"next", "next page", "older", "older posts"} or there and there[1] == follow and text in (follow, "page " + follow):
                    found = href
                    break
        if not found or found.startswith(("#", "javascript:")):
            return ""
        there = urlsplit(urljoin(url, found))
        same = there.hostname == here.hostname and there.scheme in ("http", "https")
        return there._replace(fragment="").geturl() if same and there[:4] != here[:4] else ""

    def known(self):
        """Titles that the page describes for search engines, in the shared schema.org form."""
        best = []

        def walk(x, deep=0):
            nonlocal best
            if deep > 12:
                return
            if isinstance(x, list):
                for y in x:
                    walk(y, deep + 1)
            elif isinstance(x, dict):
                if "ItemList" in _list(x.get("@type")):
                    got = [e for e in map(_film, _list(x.get("itemListElement"))) if e]
                    best = got if len(got) > len(best) else best
                for y in x.values():
                    walk(y, deep + 1)
        for text in self.data:
            try:
                walk(json.loads(text))
            except (ValueError, RecursionError):
                pass
        return best


def _list(x):
    return x if isinstance(x, list) else [] if x is None else [x]


def _film(x):
    if not isinstance(x, dict):
        return None
    f = x.get("item") if isinstance(x.get("item"), dict) else x
    kind = {"Movie": "movie", "TVSeries": "show", "TVMiniSeries": "show"}
    kind = next((kind[t] for t in _list(f.get("@type")) if isinstance(t, str) and t in kind), None)
    if not kind or not isinstance(f.get("name"), str):
        return None
    year = re.match(r"(?:18|19|20)\d\d", str(f.get("datePublished") or f.get("dateCreated") or f.get("startDate") or ""))
    imdb = re.search(r"\btt\d{7,}\b", " ".join(str(f.get(k) or "") for k in ("url", "sameAs", "@id")))
    place = str(x.get("position") or "")
    return {"title": unescape(f["name"]).strip()[:300], "year": int(year[0]) if year else None, "imdb": imdb and imdb[0], "tmdb": None, "kind": kind,
            "original": "", "rank": int(place) if place.isdigit() and int(place) < 100000 else None, "line": None}
