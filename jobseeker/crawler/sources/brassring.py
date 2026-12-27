"""IBM Kenexa BrassRing career sites (ADM: partner 25416, international site 5429).

  GET  https://sjobs.brassring.com/TGnewUI/Search/Home/Home?partnerid=P&siteid=S
       -> the search page; its hidden inputs carry the session values the search needs
          (__RequestVerificationToken, sent back as the RFT header, and CookieValue)
  POST https://sjobs.brassring.com/TgNewUI/Search/Ajax/MatchedJobs
       -> one page of jobs (JSON, 50 a page) with a server-side facet filter (the
          country). Each job is a list of "Questions": reqid, jobtitle, lastupdated and
          the site's own form fields: which formtext holds the city, the country and the
          whole ad differs per site, so they are configured.

The search answer already holds the ad, so there is no detail request.
"""

import html
from collections.abc import Iterator
from datetime import datetime

from bs4 import BeautifulSoup

from ..html_text import html_to_text
from .base import JobDetail, JobRef

BASE = "https://sjobs.brassring.com"


def _day(value: str) -> str:
    try:   # "21-Dec-2026"
        return datetime.strptime(value.strip(), "%d-%b-%Y").date().isoformat()
    except ValueError:
        return ""


def _clean(value) -> str:
    return " ".join(html.unescape(str(value or "")).split())


class BrassRingSource:
    def __init__(self, client, partner_id: str, site_id: str, facet: str, facet_value: str,
                 city_field: str, country_field: str, description_field: str, **_):
        self.client = client
        self.partner_id, self.site_id = str(partner_id), str(site_id)
        self.facet, self.facet_value = facet, facet_value
        self.city_field, self.country_field, self.description_field = city_field, country_field, description_field
        self._ads: dict[str, str] = {}

    def _session(self) -> dict:
        page = f"{BASE}/TGnewUI/Search/Home/Home?partnerid={self.partner_id}&siteid={self.site_id}"
        soup = BeautifulSoup(self.client.get_text(page), "html.parser")
        values = {}
        for name in ("__RequestVerificationToken", "CookieValue"):
            field = soup.find("input", id=name) or soup.find("input", attrs={"name": name})
            if not field or not field.get("value"):
                raise RuntimeError(f"No {name} on {page}; page layout may have changed")
            values[name] = field["value"]
        return values

    def list_jobs(self) -> Iterator[JobRef]:
        session = self._session()
        facet = {"Name": self.facet, "Options": [{"OptionName": self.facet_value, "OptionValue": self.facet_value,
                                                   "Selected": True}]}
        self._ads = {}
        page, seen = 1, 0
        while True:
            body = {"partnerId": self.partner_id, "siteId": self.site_id, "keyword": "", "location": "",
                    "keywordCustomSolrFields": "JobTitle", "locationCustomSolrFields": "", "linkId": "",
                    "Latitude": 0, "Longitude": 0, "facetfilterfields": {"Facet": [facet]},
                    "powersearchoptions": {"PowerSearchOption": []}, "SortType": "LastUpdated",
                    "pageNumber": page, "encryptedSessionValue": session["CookieValue"]}
            data = self.client.post_json(f"{BASE}/TgNewUI/Search/Ajax/MatchedJobs", body,
                                         headers={"RFT": session["__RequestVerificationToken"]})
            jobs = (data.get("Jobs") or {}).get("Job") or []
            total = data.get("JobsCount") or 0
            for job in jobs:
                q = {item.get("QuestionName"): item.get("Value") for item in job.get("Questions") or []}
                job_id = str(q.get("reqid") or "")
                if not job_id:
                    raise RuntimeError(f"BrassRing job without a reqid: {str(job)[:200]}")
                self._ads[job_id] = str(q.get(self.description_field) or "")
                place = ", ".join(p for p in (_clean(q.get(self.city_field)), _clean(q.get(self.country_field))) if p)
                yield JobRef(job_id=job_id, title=_clean(q.get("jobtitle")), location=place,
                             url=job.get("Link") or (f"{BASE}/TGnewUI/Search/home/HomeWithPreLoad?partnerid="
                                                     f"{self.partner_id}&siteid={self.site_id}&PageType=JobDetails&jobid={job_id}"),
                             posted_on=_day(str(q.get("lastupdated") or "")),
                             extra={"department": _clean(q.get("department")) or None})
            seen += len(jobs)
            if not jobs or seen >= total:
                break
            page += 1

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        ad = self._ads[ref.job_id]   # the search answer already has the ad
        if not html_to_text(ad):
            raise RuntimeError(f"No ad text in the search answer for {ref.url}")
        return JobDetail(description_html=ad, description=html_to_text(ad), raw={"url": ref.url, **ref.extra})
