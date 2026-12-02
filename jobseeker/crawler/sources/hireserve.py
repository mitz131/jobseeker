"""Hireserve career sites, e.g. CHUV's recrutement.chuv.ch.

  GET {base_url}/utf8/ic_job_feeds.feed_engine?p_web_site_id=<site>&p_published_to=WWW
      &p_language=DEFAULT&p_direct=Y&p_format=MOBILE
      -> the JSON feed the site's own job list is built from, all jobs at once:
         {"total": N, "jobs": [{id, title, weblink, status, display_in_list,
          publication.internet {live, publish_date, closing_date},
          classifications {class_<n>: {name, values [{class_val}]}}, recruiter, ...}]}
         The place is a classification ("Lieu" on CHUV's site), named by `location_field`.
  GET the job's weblink
      -> HTML page, the ad in div.job_description (Latin-1, as its Content-Type says)

The career site is the employer's own, for its Swiss jobs: no country filter.
The feed also names each job's recruiter (name, email, phone): not stored.
"""

from collections.abc import Iterator
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from ..html_text import html_to_text
from .base import JobDetail, JobRef

# Classifications kept with the job, by their name on the site
FACTS = {"Département": "department", "Type de contrat": "contract", "Catégorie professionnelle": "category",
         "Taux d'activité": "rate", "Code emploi": "job_code"}


def classification(job: dict, name: str) -> str:
    """The values of the classification called `name`, e.g. "Lieu" -> "Lausanne"."""
    for c in (job.get("classifications") or {}).values():
        if (c.get("name") or "").strip() == name:
            return " / ".join(v["class_val"].strip() for v in c.get("values") or [] if v.get("class_val", "").strip())
    return ""


class HireserveSource:
    def __init__(self, client, base_url: str, site_id: int, location_field: str = "Lieu", **_):
        self.client = client
        self.base_url = base_url.rstrip("/")   # e.g. https://recrutement.chuv.ch
        self.site_id = site_id
        self.location_field = location_field

    def list_jobs(self) -> Iterator[JobRef]:
        query = urlencode({"p_web_site_id": self.site_id, "p_published_to": "WWW", "p_language": "DEFAULT",
                           "p_direct": "Y", "p_format": "MOBILE"})
        url = f"{self.base_url}/utf8/ic_job_feeds.feed_engine?{query}"
        data = self.client.get_json(url)
        if not isinstance(data, dict) or "jobs" not in data:
            raise RuntimeError(f"No jobs in the feed {url}; its layout may have changed")
        seen = set()
        for job in data["jobs"]:
            web = (job.get("publication") or {}).get("internet") or {}
            job_id = str(job.get("id") or "")
            if (not job_id or job_id in seen or job.get("status") != "open" or job.get("display_in_list") != "Y"
                    or web.get("live") != "Y" or not job.get("weblink")):
                continue
            seen.add(job_id)
            yield JobRef(
                job_id=job_id,
                title=" ".join((job.get("title") or "").split()),
                location=classification(job, self.location_field),
                url=job["weblink"],
                posted_on=(web.get("publish_date") or "")[:10],
                extra={"refno": job.get("refno"), "closing_date": (web.get("closing_date") or "")[:10] or None,
                       **{key: classification(job, name) or None for name, key in FACTS.items()}},
            )

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        block = BeautifulSoup(self.client.get_text(ref.url), "html.parser").select_one("div.job_description")
        html = block.decode_contents(formatter="html5").strip() if block else ""
        if not html_to_text(html):
            raise RuntimeError(f"No job description on {ref.url}; page layout may have changed")
        return JobDetail(description_html=html, description=html_to_text(html), raw={"url": ref.url, **ref.extra})
