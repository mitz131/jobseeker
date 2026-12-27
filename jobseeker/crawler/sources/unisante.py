"""Unisanté (Lausanne): its own job site emploi.unisante.ch.

  GET {base_url}/offres
      -> every offer on one page: cards (div.offres-item) linking to {base_url}/offre/<slug>,
         with the rate and the contract type
  GET the job's page
      -> the ad in main, next to a schema.org JobPosting (JSON-LD) with the publication
         date and the workplace (addressLocality)
"""

import json
import re
from collections.abc import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..html_text import html_to_text
from .base import JobDetail, JobRef

JOB_RE = re.compile(r"/offre/([a-z0-9-]+)/?$")


def _text(el) -> str:
    return " ".join(el.get_text(" ").split()) if el else ""


class UnisanteSource:
    def __init__(self, client, base_url: str = "https://emploi.unisante.ch", **_):
        self.client = client
        self.base_url = base_url.rstrip("/")

    def list_jobs(self) -> Iterator[JobRef]:
        url = f"{self.base_url}/offres"
        soup = BeautifulSoup(self.client.get_text(url), "html.parser")
        cards = [c for c in soup.select("div.offres-item") if c.find("a", href=JOB_RE)]
        if not cards:   # there is always at least a standing pool offer: none means the page changed
            raise RuntimeError(f"No jobs on {url}; page layout may have changed")
        seen = set()
        for card in cards:
            link = card.find("a", href=JOB_RE)
            slug = JOB_RE.search(link["href"])[1]
            if slug in seen:
                continue
            seen.add(slug)
            yield JobRef(job_id=slug, title=link.get("title") or _text(link), url=urljoin(url, link["href"]),
                         extra={"rate": _text(card.select_one(".box-job__taux")) or None,
                                "contract": _text(card.select_one(".box-job__contract")) or None})

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        soup = BeautifulSoup(self.client.get_text(ref.url), "html.parser")
        posting = {}
        for script in soup.find_all("script", type="application/ld+json"):
            data = json.loads(script.get_text(), strict=False)
            if isinstance(data, dict) and data.get("@type") == "JobPosting":
                posting = data
        block = soup.select_one("main div.col-md-10")
        html = block.decode_contents(formatter="html5").strip() if block else ""
        if not html_to_text(html):
            raise RuntimeError(f"No job description on {ref.url}; page layout may have changed")
        address = ((posting.get("jobLocation") or {}).get("address") or {}) if isinstance(posting.get("jobLocation"), dict) else {}
        return JobDetail(
            description_html=html, description=html_to_text(html),
            raw={"url": ref.url, **ref.extra, "employment_type": posting.get("employmentType")},
            location=" ".join(str(address.get(k) or "") for k in ("postalCode", "addressLocality")).strip() or None,
            posted_on=(posting.get("datePosted") or "")[:10] or None,
        )
