import json
import unittest

from jobseeker.crawler.sources.etatgeneve import LIST_PATH, EtatGeneveSource, workplace

BASE = "https://canton.example.test"
JOB = LIST_PATH + "/2420"


def card(n, title, department, office, rate, salary_class):
    """A list card shaped like the site's, with made-up content."""
    return (f'<article><div class="text-title-medium"><a href="{LIST_PATH}/{n}" rel="bookmark"> {title} </a></div>'
            f'<div><a href="/organisation/x"><p>{department}</p></a><p>{office}</p></div>'
            f'<div><span class="chips-outlined">{rate}</span><a class="chips" href="/document/y"><span>{salary_class}</span></a></div>'
            f'</article>')


LIST = ('<html><body><article><a href="/actualites/1">Actualité</a></article>'
        + card(2420, "Gestionnaire fictif à 100%", "Département fictif", "", "100%", "classe 14")
        + card(2421, "Juriste fictif", "Pouvoir fictif", "Tribunal fictif", "80%", "classe 20") + "</body></html>")
POSTING = {"@context": "https://schema.org/", "@type": "JobPosting", "title": "Gestionnaire fictif à 100%",
           "description": "texte sans listes", "datePosted": "2026-12-07", "validThrough": "2026-12-18",
           "jobStartDate": "2027-01-01", "employmentType": "CDI",
           "jobLocation": {"@type": "Place", "address": "​Service fictif Rue Fictive 16 CP 25551211 Genève 2​"}}
PAGE = (f'<html><body><nav>Menu</nav><div class="auto-rows-min"><script type="application/ld+json">{json.dumps(POSTING)}'
        f'</script><div><h2>Votre mission</h2><p>Mission fictive</p><ul><li>Rédiger</li><li>Analyser</li></ul></div></div>'
        f'<aside>Postuler</aside></body></html>')


class FakeClient:
    def __init__(self, pages):
        self.pages = pages

    def get_text(self, url):
        return self.pages[url]


class EtatGeneveTests(unittest.TestCase):
    def test_workplace(self):
        self.assertEqual(workplace("Service X Rue Fictive 16 CP 25551211 Genève 2"), "1211 Genève")
        self.assertEqual(workplace("Route Fictive 88 1213 Onex"), "1213 Onex")
        self.assertEqual(workplace({"postalCode": "1227", "addressLocality": "Carouge GE"}), "1227 Carouge GE")
        self.assertEqual(workplace("Rue Fictive 15 1204 Genève, Suisse"), "1204 Genève")
        self.assertEqual(workplace(""), "")

    def test_listing(self):
        refs = list(EtatGeneveSource(FakeClient({BASE + LIST_PATH: LIST}), base_url=BASE + "/").list_jobs())
        self.assertEqual([(r.job_id, r.title, r.url) for r in refs], [
            ("2420", "Gestionnaire fictif à 100%", BASE + JOB), ("2421", "Juriste fictif", BASE + LIST_PATH + "/2421")])
        self.assertEqual(refs[1].extra, {"department": "Pouvoir fictif", "office": "Tribunal fictif",
                                         "rate": "80%", "salary_class": "classe 20"})
        self.assertEqual(refs[0].extra["office"], None)

    def test_detail_has_the_whole_ad_and_the_posting_facts(self):
        src = EtatGeneveSource(FakeClient({BASE + LIST_PATH: LIST, BASE + JOB: PAGE}), base_url=BASE)
        d = src.fetch_detail(next(src.list_jobs()))
        self.assertIn("- Rédiger\n- Analyser", d.description)   # the lists the JSON-LD text drops
        self.assertNotIn("texte sans listes", d.description)
        self.assertNotIn("Menu", d.description)
        self.assertEqual((d.location, d.posted_on), ("1211 Genève", "2026-12-07"))
        self.assertEqual(d.raw["valid_through"], "2026-12-18")
        self.assertEqual(d.raw["salary_class"], "classe 14")

    def test_raw_control_characters_in_the_json_ld(self):
        page = PAGE.replace('texte sans listes', 'texte\nsur deux lignes')   # a raw newline inside a JSON string
        src = EtatGeneveSource(FakeClient({BASE + LIST_PATH: LIST, BASE + JOB: page}), base_url=BASE)
        self.assertEqual(src.fetch_detail(next(src.list_jobs())).posted_on, "2026-12-07")

    def test_changed_layouts_are_errors(self):
        with self.assertRaises(RuntimeError):
            list(EtatGeneveSource(FakeClient({BASE + LIST_PATH: "<html></html>"}), base_url=BASE).list_jobs())
        src = EtatGeneveSource(FakeClient({BASE + LIST_PATH: LIST, BASE + JOB: "<html><p>Maintenance</p></html>"}),
                               base_url=BASE)
        with self.assertRaises(RuntimeError):
            src.fetch_detail(next(src.list_jobs()))
