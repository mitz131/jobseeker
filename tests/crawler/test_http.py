"""HttpClient against a real local server: decoding, and the size and time limits."""

import gzip
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from jobseeker.crawler.http import HttpClient

MB = 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    hits = {}   # requests per path

    def do_GET(self):
        route = {
            "/text": lambda: self.reply("Genève".encode(), "text/html"),            # no charset: UTF-8
            "/latin1": lambda: self.reply("Genève".encode("latin-1"), "text/html; charset=ISO-8859-1"),
            "/json": lambda: self.reply(json.dumps({"city": "Zürich"}).encode(), "application/json"),
            "/big": lambda: self.reply(b"x" * (3 * MB), "text/html"),
            # 3 MB of zeros, about 3 KB on the wire: only the unpacked size counts
            "/bomb": lambda: self.reply(gzip.compress(b"0" * (3 * MB)), "text/html", gzip=True),
            "/slow": self.trickle,
            "/missing": lambda: self.reply(b"no such job", "text/plain", status=404),
            "/challenge": lambda: self.reply(b"<html>Just a moment</html>", "text/html", status=429,
                                             headers={"Cf-Mitigated": "challenge"}),
            "/flaky": self.flaky,
            # what an API answered during a provider outage: a redirect to an HTML notice
            "/api": lambda: self.reply(b"", "text/html", status=302, headers={"Location": "/outage"}),
            "/outage": lambda: self.reply(b"<html><head><title>Unplanned\n Outage &amp; more</title></head></html>",
                                          "text/html; charset=windows-1252"),
            "/notjson": lambda: self.reply(b"Service unavailable", "text/plain"),
        }[self.path]
        Handler.hits[self.path] = Handler.hits.get(self.path, 0) + 1
        route()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.reply(json.dumps({"got": body, "ua": self.headers["User-Agent"]}).encode(), "application/json")

    def flaky(self):   # busy on the first try, fine on the second
        if Handler.hits["/flaky"] == 1:
            self.reply(b"busy", "text/plain", status=503, headers={"Retry-After": "1"})
        else:
            self.reply(b"ok", "text/plain")

    def reply(self, body, content_type, status=200, gzip=False, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def trickle(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "1000")
        self.end_headers()
        try:
            for _ in range(1000):   # one byte every 0.1 s: never silent long enough for `timeout`
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(0.1)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


@pytest.fixture
def client(monkeypatch):
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(var, raising=False)   # the test server is local
    return HttpClient(delay=0, retries=0, max_bytes=2 * MB, max_seconds=1)


def test_text_and_json(server, client):
    assert client.get_text(f"{server}/text") == "Genève"
    assert client.get_text(f"{server}/latin1") == "Genève"
    assert client.get_json(f"{server}/json") == {"city": "Zürich"}


def test_too_big(server, client):
    with pytest.raises(RuntimeError, match="over 2 MB"):
        client.get_text(f"{server}/big")


def test_gzip_bomb_counts_the_unpacked_size(server, client):
    with pytest.raises(RuntimeError, match="over 2 MB"):
        client.get_text(f"{server}/bomb")


def test_trickling_server_hits_the_total_time_limit(server, client):
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="took over 1 s"):
        client.get_text(f"{server}/slow")
    assert time.monotonic() - started < 5


def test_http_error_quotes_the_body(server, client):
    with pytest.raises(RuntimeError, match="HTTP 404 .*no such job"):
        client.get_text(f"{server}/missing")


def test_post_json_identifies_itself(server, client):
    answer = client.post_json(f"{server}/post", {"limit": 1})
    assert answer["got"] == {"limit": 1}
    assert answer["ua"].startswith("jobseeker/")


@pytest.fixture
def retrying(client, monkeypatch):
    waits = []
    monkeypatch.setattr("jobseeker.crawler.http.time.sleep", waits.append)
    client.retries, client.waits = 2, waits
    Handler.hits.clear()
    return client


def test_transient_status_is_retried_with_backoff(server, retrying):
    assert retrying.get_text(f"{server}/flaky") == "ok"
    assert Handler.hits["/flaky"] == 2
    assert retrying.waits == [4]   # backoff, longer than the Retry-After of 1 s


def test_cloudflare_challenge_is_not_retried(server, retrying):
    with pytest.raises(RuntimeError, match="HTTP 429 .*Just a moment"):
        retrying.get_text(f"{server}/challenge")
    assert Handler.hits["/challenge"] == 1 and retrying.waits == []


def test_offers_http2():
    # Cloudflare challenges clients that only speak HTTP/1.1 (Workday sites)
    assert HttpClient().session._transport._pool._http2


def test_html_instead_of_json_says_what_came(server):
    with pytest.raises(RuntimeError) as e:
        HttpClient(delay=0).get_json(f"{server}/api")
    assert str(e.value).startswith(f'Expected JSON from {server}/api, got text/html after a redirect to '
                                   f'{server}/outage; page title: "Unplanned Outage & more" (')


def test_text_instead_of_json_quotes_the_start(server):
    with pytest.raises(RuntimeError, match=r"got text/plain; body starts: 'Service unavailable'"):
        HttpClient(delay=0).get_json(f"{server}/notjson")


def test_a_redirect_is_remembered_until_the_next_request(server):
    client = HttpClient(delay=0)
    client.get_text(f"{server}/api")
    assert client.last_redirect == f'{server}/api was redirected to {server}/outage; page title: "Unplanned Outage & more"'
    client.get_text(f"{server}/text")
    assert client.last_redirect is None
