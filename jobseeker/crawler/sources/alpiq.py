"""Alpiq's own job pages (TYPO3, fed from SAP SuccessFactors).

  GET {base_url}/career/open-jobs/jobs/job-page-N/f1-%2A/f2-%2A/search
      -> all countries, 4 jobs per page: li.job-item with data-job-id, a.title and, in
         .contract, "Lausanne, CH | Olten, CH - 100%"; a page past the end repeats the last
  GET {base_url}/career/open-jobs/your-application/<id>
      -> the ad, in the job detail frame's text block

The site's own country filter is an opaque code in the URL, so the country is checked here.
"""

import re
from collections.abc import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..html_text import html_to_text
from .base import JobDetail, JobRef

MAX_PAGES = 40
RATE_RE = re.compile(r"\s+-\s+[\d\s–-]+%.*$")   # " - 100%", " - 80-100%"


def locations(contract: str, country: str) -> list[str]:
    """"Prague, CZ | Olten, CH - 100%" -> ["Olten, CH"]: the places in `country`."""
    places = [p.strip() for p in RATE_RE.sub("", contract).split("|")]
    return [p for p in places if p.split(",")[-1].strip() == country]


class AlpiqSource:
    def __init__(self, client, base_url: str = "https://www.alpiq.com", country: str = "CH", **_):
        self.client = client
        self.base_url = base_url.rstrip("/")
        self.country = country

    def list_jobs(self) -> Iterator[JobRef]:
        seen = set()
        for page in range(1, MAX_PAGES + 1):
            url = f"{self.base_url}/career/open-jobs/jobs/job-page-{page}/f1-%2A/f2-%2A/search"
            soup = BeautifulSoup(self.client.get_text(url), "html.parser")
            if not soup.select_one(".frame-type-successfactors_jobcollection"):
                raise RuntimeError(f"No job list on {url}; page layout may have changed")
            new = [i for i in soup.select("li.job-item[data-job-id]") if i["data-job-id"] not in seen]
            if not new:
                return
            for item in new:
                seen.add(item["data-job-id"])
                link, contract = item.select_one("a.title[href]"), item.select_one(".contract span")
                if not link or not contract:
                    raise RuntimeError(f"Job without a title or place on {url}; page layout may have changed")
                places = locations(" ".join(contract.get_text(" ").split()), self.country)
                if places:
                    yield JobRef(job_id=item["data-job-id"], title=" ".join(link.get_text(" ").split()),
                                 location=" / ".join(places), url=urljoin(url, link["href"]),
                                 extra={"requisition": item.get("data-job-altid")})
        raise RuntimeError(f"{self.base_url}: more than {MAX_PAGES} pages of results")

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        block = BeautifulSoup(self.client.get_text(ref.url), "html.parser").select_one(
            ".frame-type-successfactors_jobdetail .rte-text-wrapper")
        html = block.decode_contents(formatter="html5").strip() if block else ""
        if not html_to_text(html):
            raise RuntimeError(f"No job description on {ref.url}; page layout may have changed")
        return JobDetail(description_html=html, description=html_to_text(html), raw={"url": ref.url, **ref.extra})
