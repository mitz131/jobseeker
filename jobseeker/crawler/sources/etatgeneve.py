"""État de Genève (the cantonal administration): ge.ch's job offers.

  GET {base_url}/offres-emploi-etat-geneve/liste-offres
      -> every offer on one page: article cards with a link to .../liste-offres/<id>, the
         department and office, and chips for the rate and the salary class
  GET the job's page
      -> the ad as HTML, next to a schema.org JobPosting (JSON-LD) that gives the
         publication date, the closing date and the workplace address. The JSON-LD's own
         text drops the ad's lists, so the ad is read from the page block that holds it.
"""

import json
import re
from collections.abc import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..html_text import html_to_text
from .base import JobDetail, JobRef

LIST_PATH = "/offres-emploi-etat-geneve/liste-offres"
JOB_RE = re.compile(r"/offres-emploi-etat-geneve/liste-offres/(\d+)/?$")
POSTCODE_PLACE_RE = re.compile(r"(\d{4}\s+[^\d,]+?)\s*(?:\d{1,2})?\s*(?:,\s*(?:Suisse|Switzerland|CH))?\s*$")   # "... 1211 Genève 2" -> "1211 Genève"; no \b: the data can glue a PO box number in front ("CP 25551211 Genève 2")


def _text(el) -> str:
    return " ".join(el.get_text(" ").replace("​", "").split()) if el else ""


def workplace(address) -> str:
    """The JSON-LD address, e.g. "DST – Service juridique Rue des Gares 16 CP 2555 1211 Genève 2",
    as "1211 Genève": postcode and locality, which the places resolver understands."""
    if isinstance(address, dict):
        address = " ".join(str(address.get(k) or "") for k in ("postalCode", "addressLocality"))
    m = POSTCODE_PLACE_RE.search(" ".join(str(address or "").replace("​", " ").split()))
    return m[1].strip() if m else ""


class EtatGeneveSource:
    def __init__(self, client, base_url: str = "https://www.ge.ch", **_):
        self.client = client
        self.base_url = base_url.rstrip("/")

    def list_jobs(self) -> Iterator[JobRef]:
        url = self.base_url + LIST_PATH
        soup = BeautifulSoup(self.client.get_text(url), "html.parser")
        cards = [c for c in soup.find_all("article") if c.find("a", href=JOB_RE)]
        if not cards:   # an empty list looks the same as a changed page: say so
            raise RuntimeError(f"No jobs on {url}; page layout may have changed")
        seen = set()
        for card in cards:
            link = card.find("a", href=JOB_RE)
            job_id = JOB_RE.search(link["href"])[1]
            if job_id in seen:
                continue
            seen.add(job_id)
            units = [t for t in (_text(p) for p in card.find_all("p")) if t]
            chips = [_text(c) for c in card.select(".chips-outlined, .chips")]
            yield JobRef(job_id=job_id, title=_text(link), url=urljoin(url, link["href"]),
                         extra={"department": units[0] if units else None,
                                "office": units[1] if len(units) > 1 else None,
                                "rate": chips[0] if chips else None,
                                "salary_class": chips[1] if len(chips) > 1 else None})

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        soup = BeautifulSoup(self.client.get_text(ref.url), "html.parser")
        script = soup.find("script", type="application/ld+json")
        posting = json.loads(script.get_text(), strict=False) if script else {}   # the site leaves raw newlines in strings
        if not isinstance(posting, dict) or posting.get("@type") != "JobPosting":
            raise RuntimeError(f"No JobPosting on {ref.url}; page layout may have changed")
        block = script.parent
        script.decompose()
        html = block.decode_contents(formatter="html5").strip()
        if not html_to_text(html):
            raise RuntimeError(f"No job description on {ref.url}; page layout may have changed")
        place = workplace((posting.get("jobLocation") or {}).get("address"))
        return JobDetail(
            description_html=html, description=html_to_text(html),
            raw={"url": ref.url, **ref.extra, "employment_type": posting.get("employmentType"),
                 "valid_through": posting.get("validThrough"), "start": posting.get("jobStartDate")},
            title=" ".join((posting.get("title") or "").split()) or None,
            location=place or None,
            posted_on=(posting.get("datePosted") or "")[:10] or None,
        )
