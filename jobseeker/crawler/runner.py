"""Daily run: list jobs per company, diff against the DB, fetch details for new ones."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from ..db import JobStore, now
from .sources import build_source
from .sources.base import JobRef

log = logging.getLogger(__name__)


def _matches_any(text: str, words: list[str]) -> bool:
    """Whole-word, case-insensitive, allowing plural/feminine endings (-e, -s, -es):
    "apprenti" matches "Apprenties ou apprentis", "intern" matches "Interns",
    but "intern" does not match "Internal"."""
    return any(re.search(rf"\b{re.escape(w)}(?:e|s|es)?\b", text, re.I) for w in words)


# Phrases that only look like an excluded word: "médecine interne" (internal medicine, a
# specialty) is not an internship. They are ignored when checking title_exclude.
NOT_EXCLUDED_RE = re.compile(r"\bm[ée]decine\s+interne\b", re.I)


def passes_filter(ref: JobRef, flt: dict) -> bool:
    """Client-side filter applied on top of the site's own search."""
    if flt.get("title_include") and not _matches_any(ref.title, flt["title_include"]):
        return False
    if flt.get("title_exclude") and _matches_any(NOT_EXCLUDED_RE.sub(" ", ref.title), flt["title_exclude"]):
        return False
    if flt.get("location_include") and not _matches_any(ref.location, flt["location_include"]):
        return False
    return True


@dataclass
class CompanyResult:
    company: str
    listed: int = 0
    new: int = 0
    error: str | None = None


def run_company(store: JobStore, client, company: dict, max_new: int) -> CompanyResult:
    name = company["name"]
    result = CompanyResult(name)
    run_id = store.start_run(name)
    client.last_redirect = None
    try:
        source = build_source(client, company)
        refs = [r for r in source.list_jobs() if passes_filter(r, company.get("filter", {}))]
        result.listed = len(refs)

        ts = now()
        known = store.known_ids(name)
        store.mark_seen(name, [r.job_id for r in refs if r.job_id in known], ts)
        new_refs = [r for r in refs if r.job_id not in known]
        if len(new_refs) > max_new:
            log.warning("%s: %d new jobs, fetching first %d (rest on next run)",
                        name, len(new_refs), max_new)
            new_refs = new_refs[:max_new]

        for ref in new_refs:
            try:
                detail = source.fetch_detail(ref)
            except Exception as e:  # one bad posting shouldn't sink the run
                log.warning("%s: failed to fetch %s: %s", name, ref.job_id, e)
                continue
            store.add_job(name, ref, detail, ts)
            result.new += 1
            log.info("%s: NEW %s | %s", name, ref.title, ref.location)
    except Exception as e:
        log.exception("%s: run failed", name)
        result.error = str(e)
        # A site that sends us elsewhere (maintenance, outage, login) makes the source
        # report a missing list or block: say where the last request actually ended
        if client.last_redirect and "redirect" not in result.error:
            result.error += f" (last request: {client.last_redirect})"
    store.finish_run(run_id, result.listed, result.new, result.error)
    return result


def interleave_by_platform(companies: list[dict]) -> list[dict]:
    """Companies reordered so that each platform is spread evenly over the run and never
    comes twice in a row unless unavoidable. A platform with n of the N companies would
    ideally have its i-th at position (i + 0.5) * N / n; each step takes the platform whose
    next company is most overdue, other than the one just used (ties: first in config).
    Workday rate-limits across its customers' sites, so its companies back to back (as
    config order had them) ended in HTTP 429s. Config order is kept within a platform."""
    groups: dict[str, list[dict]] = {}
    for company in companies:
        groups.setdefault(company["type"], []).append(company)
    total, sizes, taken = len(companies), {t: len(g) for t, g in groups.items()}, dict.fromkeys(groups, 0)
    order, last = [], None
    while len(order) < total:
        left = [t for t in groups if taken[t] < sizes[t]]
        candidates = [t for t in left if t != last] or left
        last = min(candidates, key=lambda t: (taken[t] + 0.5) * total / sizes[t])  # min keeps the first on ties
        order.append(groups[last][taken[last]])
        taken[last] += 1
    return order


def run_all(store: JobStore, client, companies: list[dict], max_new: int,
            progress: Callable[[int, int, dict], None] | None = None) -> list[CompanyResult]:
    """The batch: every company in turn, platforms interleaved; one company failing
    doesn't stop the others. `progress(i, n, company)` is called before each company
    (i counts from 1)."""
    order, results = interleave_by_platform(companies), []
    for i, company in enumerate(order, 1):
        if progress:
            progress(i, len(order), company)
        results.append(run_company(store, client, company, max_new))
    return results
