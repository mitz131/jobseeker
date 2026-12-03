"""Banque Cantonale du Valais: the bank's own website (TYPO3).

  GET {base_url}/la-bcvs/carriere/ressources-humaines/offres-demploi
      -> all jobs on one page: links to .../offres-demploi/job/<slug>-<id>, each with the
         title (h4) and the place and rate (ul.location-taux)
  GET the job's page
      -> the ad in div.news-job, the publication date in meta article:published_time
"""

import re
from collections.abc import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..html_text import html_to_text
from .base import JobDetail, JobRef

LIST_PATH = "/la-bcvs/carriere/ressources-humaines/offres-demploi"
JOB_RE = re.compile(r"/offres-demploi/job/[^/?#]*?(\d+)/?$")


class BCVsSource:
    def __init__(self, client, base_url: str = "https://www.bcvs.ch", **_):
        self.client = client
        self.base_url = base_url.rstrip("/")

    def list_jobs(self) -> Iterator[JobRef]:
        url = self.base_url + LIST_PATH
        links = BeautifulSoup(self.client.get_text(url), "html.parser").find_all("a", href=JOB_RE)
        if not links:   # an empty list looks the same as a changed page: say so
            raise RuntimeError(f"No jobs on {url}; page layout may have changed")
        seen = set()
        for a in links:
            job_id, title = JOB_RE.search(a["href"])[1], a.find("h4")
            if job_id in seen or not title:
                continue
            seen.add(job_id)
            facts = [" ".join(li.get_text(" ").split()) for li in a.select("ul.location-taux li")]
            yield JobRef(job_id=job_id, title=" ".join(title.get_text(" ").split()),
                         location=facts[0] if facts else "", url=urljoin(url, a["href"]),
                         extra={"rate": facts[1] if len(facts) > 1 else None})

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        soup = BeautifulSoup(self.client.get_text(ref.url), "html.parser")
        block = soup.select_one("div.news-job")
        html = block.decode_contents(formatter="html5").strip() if block else ""
        if not html_to_text(html):
            raise RuntimeError(f"No job description on {ref.url}; page layout may have changed")
        published = soup.find("meta", property="article:published_time")
        return JobDetail(description_html=html, description=html_to_text(html), raw={"url": ref.url, **ref.extra},
                         posted_on=(published.get("content") or "")[:10] or None if published else None)
