"""HTTP client (httpx2, HTTP/2) with retries, cookies and polite pacing.

HTTP/2: Cloudflare in front of some career sites (Workday) answers clients that only
offer HTTP/1.1 with a bot challenge (HTTP 429, Cf-Mitigated: challenge), whatever the
User-Agent; the same request over HTTP/2 goes through. Sites without HTTP/2 get HTTP/1.1.

Responses are read in pieces, up to a size and a time limit: a broken or hostile site
(a huge dump, a gzip bomb, a server that trickles one byte at a time) fails that
request instead of filling the memory or stalling the crawl.
"""

import html
import json
import re
import time

import httpx2

# Says what this is, rather than posing as a browser
USER_AGENT = "jobseeker/1.0 (personal job search; one run per day)"
RETRY_STATUSES = (429, 500, 502, 503, 504)
BACKOFF = 2                    # seconds; waits 4, 8, 16, ... between attempts
MAX_RETRY_AFTER = 60           # seconds; a longer Retry-After is cut to this
MAX_BYTES = 20 * 1024 * 1024   # per response, after decompression; job pages are < 1 MB
MAX_SECONDS = 120              # per response, in total (`timeout` is per read: silence only)


def _is_challenge(resp: httpx2.Response) -> bool:
    """A Cloudflare bot challenge: asking again only adds blocked requests."""
    return resp.headers.get("Cf-Mitigated", "").lower() == "challenge"


TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title>", re.I | re.S)


def page_title(body: bytes) -> str:
    """The HTML page's <title>, whitespace collapsed; "" if there is none."""
    m = TITLE_RE.search(body[:65536])
    return " ".join(html.unescape(m[1].decode("utf-8", "replace")).split())[:200] if m else ""


def _parse_json(resp: httpx2.Response, body: bytes, url: str):
    """The body as JSON; if it isn't, say what came instead (content type, redirect,
    the page's own title or first characters): an outage page, a login form and a bot
    challenge all look alike to the JSON parser."""
    try:
        return json.loads(body)
    except ValueError as e:
        got = resp.headers.get("Content-Type", "no content type").split(";")[0].strip()
        where = f" after a redirect to {resp.url}" if str(resp.url) != url else ""
        if title := page_title(body):
            what = f'page title: "{title}"'
        else:
            what = f'body starts: {" ".join(body[:200].decode("utf-8", "replace").split())!r}'
        raise RuntimeError(f"Expected JSON from {url}, got {got}{where}; {what} ({e})") from None


def _retry_after(resp: httpx2.Response) -> float:
    value = resp.headers.get("Retry-After", "").strip()
    return min(float(value), MAX_RETRY_AFTER) if value.isdigit() else 0


class HttpClient:
    def __init__(self, delay: float = 0.5, timeout: float = 30, retries: int = 3,
                 max_bytes: int = MAX_BYTES, max_seconds: float = MAX_SECONDS):
        self.delay = delay
        self.retries = retries
        self.max_bytes = max_bytes
        self.max_seconds = max_seconds
        self._last_request = 0.0
        # Set when the latest request ended somewhere else than asked (a maintenance or
        # outage page, a login...): the run's error message quotes it
        self.last_redirect: str | None = None
        # The client keeps cookies across requests: some sites tie their API to a session.
        # The proxy comes from HTTP(S)_PROXY, as before.
        self.session = httpx2.Client(
            http2=True, timeout=timeout, follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})

    def _request(self, method: str, url: str, **kwargs) -> tuple[httpx2.Response, bytes]:
        """The response (status, headers) and its body, decompressed. Connection errors
        and transient statuses are retried with backoff, POST included: the search
        endpoints we post to don't change anything."""
        self.last_redirect = None
        for attempt in range(self.retries + 1):
            last = attempt == self.retries
            try:
                resp, body = self._attempt(method, url, **kwargs)
            except httpx2.TransportError as e:
                if last:
                    raise RuntimeError(f"Request failed for {url}: {e!r}") from e
                time.sleep(BACKOFF * 2 ** (attempt + 1))
                continue
            except httpx2.HTTPError as e:
                raise RuntimeError(f"Request failed for {url}: {e!r}") from e
            if resp.status_code in RETRY_STATUSES and not last and not _is_challenge(resp):
                time.sleep(max(BACKOFF * 2 ** (attempt + 1), _retry_after(resp)))
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code} for {url}: {body[:300].decode('utf-8', 'replace')}")
            if str(resp.url) != url:
                title = page_title(body)
                self.last_redirect = f"{url} was redirected to {resp.url}" + (f'; page title: "{title}"' if title else "")
            return resp, body
        raise AssertionError("unreachable")

    def _attempt(self, method: str, url: str, **kwargs) -> tuple[httpx2.Response, bytes]:
        wait = self.delay - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = started = time.monotonic()
        with self.session.stream(method, url, **kwargs) as resp:
            return resp, self._read_body(resp, url, started)

    def _read_body(self, resp: httpx2.Response, url: str, started: float) -> bytes:
        body = bytearray()
        # decompressed, as it arrives: the limits are checked while a slow or endless
        # response is still coming in
        for chunk in resp.iter_bytes():   # no chunk_size: it would wait for full chunks
            body += chunk
            if len(body) > self.max_bytes:
                raise RuntimeError(f"Response from {url} is over {self.max_bytes // (1024 * 1024)} MB; gave up")
            if time.monotonic() - started > self.max_seconds:
                raise RuntimeError(f"Response from {url} took over {self.max_seconds:g} s; gave up")
        return bytes(body)

    def get_text(self, url: str) -> str:
        resp, body = self._request("GET", url)
        # Without a charset in Content-Type, assume UTF-8 (not the HTTP default
        # ISO-8859-1): these sites serve UTF-8
        try:
            return body.decode(resp.charset_encoding or "utf-8", errors="replace")
        except LookupError:   # a charset Python doesn't know
            return body.decode("utf-8", errors="replace")

    def get_bytes(self, url: str) -> bytes:
        """The body as is (a PDF ad, say)."""
        return self._request("GET", url)[1]

    def get_json(self, url: str, headers: dict | None = None):
        resp, body = self._request("GET", url, headers={"Accept": "application/json", **(headers or {})})
        return _parse_json(resp, body, url)

    def post_json(self, url: str, payload: dict, headers: dict | None = None):
        resp, body = self._request("POST", url, json=payload,
                                   headers={"Accept": "application/json", **(headers or {})})
        return _parse_json(resp, body, url)
