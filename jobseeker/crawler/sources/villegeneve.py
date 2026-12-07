"""Ville de Genève (the city; the canton is the `etatgeneve` source): geneve.ch's job offers.

  GET {base_url}/autorites-administration/administration-municipale/travailler-ville-geneve/offres-emploi
      -> every offer on one page, as a table: post (link to
         /administration-municipale/offres-emploi/<slug>), service, closing date
  GET the job's page
      -> the ad in article.job-offers .content

Some of the city's offers are published only on a job board; those are not on this page.
All posts are in the city of Geneva: the job has no place of its own (the employer's
default place applies).
"""

import re
from collections.abc import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..html_text import html_to_text
from .base import JobDetail, JobRef

LIST_PATH = "/autorites-administration/administration-municipale/travailler-ville-geneve/offres-emploi"
JOB_RE = re.compile(r"^/administration-municipale/offres-emploi/([a-z0-9-]+)/?$")


def _text(el) -> str:
    return " ".join(el.get_text(" ").split()) if el else ""


class VilleGeneveSource:
    def __init__(self, client, base_url: str = "https://www.geneve.ch", **_):
        self.client = client
        self.base_url = base_url.rstrip("/")

    def list_jobs(self) -> Iterator[JobRef]:
        url = self.base_url + LIST_PATH
        soup = BeautifulSoup(self.client.get_text(url), "html.parser")
        table = soup.find("table", id=re.compile("job_offers")) or soup.find("table")
        if not table:   # the table is there even without offers
            raise RuntimeError(f"No job table on {url}; page layout may have changed")
        seen = set()
        for row in table.find_all("tr"):
            link = row.find("a", href=JOB_RE)
            if not link or (slug := JOB_RE.search(link["href"])[1]) in seen:
                continue
            seen.add(slug)
            cells = row.find_all("td")
            closing = cells[2].get("data-order") if len(cells) > 2 else None
            yield JobRef(job_id=slug, title=_text(link), url=urljoin(url, link["href"]),
                         extra={"service": _text(cells[1]) if len(cells) > 1 else None, "closing_date": closing})

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        block = BeautifulSoup(self.client.get_text(ref.url), "html.parser").select_one("article.job-offers .content")
        html = block.decode_contents(formatter="html5").strip() if block else ""
        if not html_to_text(html):
            raise RuntimeError(f"No job description on {ref.url}; page layout may have changed")
        return JobDetail(description_html=html, description=html_to_text(html), raw={"url": ref.url, **ref.extra})
