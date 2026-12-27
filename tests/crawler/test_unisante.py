import json
import unittest

from jobseeker.crawler.sources.unisante import UnisanteSource

BASE = "https://health.example.test"
JOB = BASE + "/offre/1452-gestionnaire-fictif"


def card(href, title, rate, contract):
    return (f'<div class="offres-item"><div class="box-job"><div class="box-job__header">'
            f'<a class="box-job__header_link" href="{href}" title="{title}">{title}</a></div>'
            f'<div class="box-job__taux">{rate}</div><div class="box-job__contract">{contract}</div>'
            f'<div class="box-color__link"><a href="{href}" title="{title}"><span></span></a></div></div></div>')


LIST = ("<html><body><a href='/offres'>Nos offres</a>" + card(JOB, "Gestionnaire fictif", "80%", "Contrat durée indéterminée")
        + card(BASE + "/offre/medecin-fictif", "Médecin fictif", "", "Contrat durée déterminée") + "</body></html>")
POSTING = {"@context": "https://schema.org", "@type": "JobPosting", "datePosted": "2026-12-22", "title": "Gestionnaire fictif",
           "employmentType": "PART_TIME", "jobLocation": {"@type": "Place", "address": {
               "@type": "PostalAddress", "addressLocality": "Lausanne", "postalCode": "1010", "addressCountry": "Suisse"}}}
PAGE = (f'<html><head><script type="application/ld+json">{json.dumps(POSTING)}</script></head><body><nav>Menu</nav>'
        f'<main><div class="container"><div class="row"><div class="col-12 col-md-10"><h1>Gestionnaire fictif</h1>'
        f'<ul><li>Facturer</li></ul></div><div class="col-md-4">Postuler</div></div></div></main></body></html>')


class FakeClient:
    def __init__(self, pages):
        self.pages = pages

    def get_text(self, url):
        return self.pages[url]


class UnisanteTests(unittest.TestCase):
    def test_listing_and_detail(self):
        src = UnisanteSource(FakeClient({BASE + "/offres": LIST, JOB: PAGE}), base_url=BASE + "/")
        refs = list(src.list_jobs())
        self.assertEqual([(r.job_id, r.title, r.url) for r in refs], [
            ("1452-gestionnaire-fictif", "Gestionnaire fictif", JOB),
            ("medecin-fictif", "Médecin fictif", BASE + "/offre/medecin-fictif")])
        self.assertEqual(refs[0].extra, {"rate": "80%", "contract": "Contrat durée indéterminée"})
        self.assertEqual(refs[1].extra["rate"], None)
        d = src.fetch_detail(refs[0])
        self.assertIn("- Facturer", d.description)
        self.assertNotIn("Postuler", d.description)
        self.assertNotIn("Menu", d.description)
        self.assertEqual((d.location, d.posted_on), ("1010 Lausanne", "2026-12-22"))

    def test_changed_layouts_are_errors(self):
        with self.assertRaises(RuntimeError):
            list(UnisanteSource(FakeClient({BASE + "/offres": "<html></html>"}), base_url=BASE).list_jobs())
        src = UnisanteSource(FakeClient({BASE + "/offres": LIST, JOB: "<html><main></main></html>"}), base_url=BASE)
        with self.assertRaises(RuntimeError):
            src.fetch_detail(next(src.list_jobs()))
