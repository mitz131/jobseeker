"""Caisse cantonale vaudoise de compensation AVS (CCVD, Vevey): caisseavsvaud.ch.

  GET {base_url}/fr/Portrait/Travailler-chez-nous/Travailler-a-la-CCVD.html
      -> the open posts as a list under the heading "Nous sommes en ce moment à la
         recherche ...": each a link to a PDF (.../Offres-demploi/<name>.pdf)
  GET the PDF
      -> the ad (a one-page PDF with a text layer), read with pypdf

The file name is the job id: the path before it is a content hash, which changes when
the same ad is uploaded again. All posts are in Vevey (the default place applies).
"""

import io
import re
from collections.abc import Iterator
from datetime import datetime
from html import escape
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup
from pypdf import PdfReader

from ..html_text import html_to_text
from .base import JobDetail, JobRef

LIST_PATH = "/fr/Portrait/Travailler-chez-nous/Travailler-a-la-CCVD.html"
PDF_RE = re.compile(r"/Offres-demploi/([^/]+)\.pdf$", re.I)
HEADING_RE = re.compile(r"recherche", re.I)
CLOSING_RE = re.compile(r"Délai de postulation\s*:\s*([^\n]+)")


def pdf_date(value) -> str:
    """pypdf's creation date (a datetime, or None) as YYYY-MM-DD."""
    return value.date().isoformat() if isinstance(value, datetime) else ""


class CCVDSource:
    def __init__(self, client, base_url: str = "https://www.caisseavsvaud.ch", **_):
        self.client = client
        self.base_url = base_url.rstrip("/")

    def list_jobs(self) -> Iterator[JobRef]:
        url = self.base_url + LIST_PATH
        soup = BeautifulSoup(self.client.get_text(url), "html.parser")
        heading = next((h for h in soup.find_all(["h2", "h3", "h4"]) if HEADING_RE.search(h.get_text())), None)
        if heading is None:   # the heading stays when there are no posts: no heading means the page changed
            raise RuntimeError(f"No list of open posts on {url}; page layout may have changed")
        block = heading.find_parent(class_="part") or heading.parent
        seen = set()
        for link in block.find_all("a", href=PDF_RE):
            name = unquote(PDF_RE.search(link["href"])[1])
            if name in seen:
                continue
            seen.add(name)
            yield JobRef(job_id=name, title=" ".join(link.get_text(" ").split()), url=urljoin(url, link["href"]))

    def fetch_detail(self, ref: JobRef) -> JobDetail:
        data = self.client.get_bytes(ref.url)
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        lines = [" ".join(line.split()) for line in text.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            raise RuntimeError(f"No text in the PDF {ref.url} (a scanned ad?)")
        html = "<p>" + "<br>".join(escape(line) for line in lines) + "</p>"
        closing = CLOSING_RE.search("\n".join(lines))
        return JobDetail(
            description_html=html, description=html_to_text(html),
            raw={"url": ref.url, "closing_date": closing[1].strip() if closing else None},
            posted_on=pdf_date(reader.metadata.creation_date if reader.metadata else None) or None,
        )
