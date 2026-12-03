import unittest

from jobseeker.crawler.sources.bcvs import LIST_PATH, BCVsSource

BASE = "https://bank.example.test"
JOB = LIST_PATH + "/job/expert-fictif-12"
LIST = f'''<a href="{LIST_PATH}">Offres</a>
<a href="{JOB}" title="Expert fictif"><div class="news-title"><h4> Expert  fictif </h4>
<ul class="location-taux"><li><i class="icon"></i> Sion </li><li><i class="icon"></i> 80-100% </li></ul></div></a>
<a href="{JOB}">Voir l'offre</a>'''
PAGE = '''<html><head><meta property="article:published_time" content="2026-10-02T11:19:42+02:00"></head><body>
<nav>Menu</nav><div class="news-job"><p>Mission fictive</p><ul><li>Rigueur</li></ul></div></body></html>'''


class FakeClient:
    def __init__(self, pages):
        self.pages = pages

    def get_text(self, url):
        return self.pages[url]


class BCVsTests(unittest.TestCase):
    def test_listing_and_detail(self):
        src = BCVsSource(FakeClient({BASE + LIST_PATH: LIST, BASE + JOB: PAGE}), base_url=BASE + "/")
        refs = list(src.list_jobs())
        self.assertEqual([(r.job_id, r.title, r.location, r.url, r.extra) for r in refs],
                         [("12", "Expert fictif", "Sion", BASE + JOB, {"rate": "80-100%"})])
        d = src.fetch_detail(refs[0])
        self.assertIn("- Rigueur", d.description)
        self.assertNotIn("Menu", d.description)
        self.assertEqual(d.posted_on, "2026-10-02")

    def test_changed_layouts_are_errors(self):
        src = BCVsSource(FakeClient({BASE + LIST_PATH: "<html></html>"}), base_url=BASE)
        with self.assertRaises(RuntimeError):
            list(src.list_jobs())
        src = BCVsSource(FakeClient({BASE + LIST_PATH: LIST, BASE + JOB: "<html></html>"}), base_url=BASE)
        with self.assertRaises(RuntimeError):
            src.fetch_detail(next(src.list_jobs()))
