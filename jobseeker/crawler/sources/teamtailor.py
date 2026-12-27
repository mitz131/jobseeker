"""Teamtailor career sites (EVAM: emploi.evam.ch).

  GET {base_url}/jobs.rss
      -> every published job, each with the whole ad (HTML), its publication date, link
         ({base_url}/jobs/<id>-<slug>), department and locations (tt:location: name,
         address, zip, city, country)

The feed already holds the ad, so there is no detail request.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from email.utils import parsedate_to_datetime

from ..html_text import html_to_text
from .base import JobDetail, JobRef

TT = "{https://teamtailor.com/locations}"
JOB_ID_RE = re.compile(r"/jobs/(\d+)")


def _text(el, tag: str) -> str:
    return " ".join((el.findtext(tag) or "").split())


def _day(rfc822: str) -> str:
    try:
        return parsedate_to_datetime(rfc822).date().isoformat()
    except (TypeError, ValueError):
        return ""


class TeamtailorSource:
    def __init__(self, client, base_url: str, **_):
        self.client = client
        self.base_url = base_url.rstrip("/")
        self._ads: dict[str, str] = {}

    def list_jobs(self) -> Iterator[JobRef]:
        url = f"{self.base_url}/jobs.rss"
        root = ET.fromstring(self.client.get_text(url))
        channel = root.find("channel")
        if channel is None:
            raise RuntimeError(f"No RSS channel in {url}")
        self._ads = {}
        for item in channel.findall("item"):
            link = _text(item, "link")
            m = JOB_ID_RE.search(link)
            if not m:
                raise RuntimeError(f"Job link without an id in {url}: {link!r}")
            job_id = m[1]
            places = [", ".join(p for p in (_text(loc, f"{TT}city"), _text(loc, f"{TT}country")) if p)
                      for loc in item.iter(f"{TT}location")]
            self._ads[job_id] = item.findtext("description") or ""
            yield JobRef(job_id=job_id, title=_text(item, "title"), location=" / ".join(p for p in places if p),
                         url=link, posted_on=_day(item.findtext("pubDate")),
                         extra={"department": _text(item, f"{TT}department") or None,
                                "remote": _text(item, "remoteStatus") or None})

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        html = self._ads[ref.job_id]   # the feed already has the ad
        if not html_to_text(html):
            raise RuntimeError(f"Empty ad in the feed for {ref.url}")
        return JobDetail(description_html=html, description=html_to_text(html), raw={"url": ref.url, **ref.extra})
