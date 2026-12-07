import unittest

from jobseeker.crawler.sources.villegeneve import LIST_PATH, VilleGeneveSource

BASE = "https://city.example.test"
JOB = "/administration-municipale/offres-emploi/developpeur-fictif-100"
LIST = f'''<html><body><a href="{LIST_PATH}/conditions-engagement">Conditions</a>
<table id="table_tri_job_offers"><tr><th>Poste</th><th>Service</th><th>Délai</th></tr>
<tr><td><a href="{JOB}">Développeur  fictif à 100%</a></td><td>Service fictif</td><td data-order="2027-01-16">16.01.2027</td></tr>
</table></body></html>'''
PAGE = '''<html><body><nav>Menu</nav><article class="job-offers full"><h1>Développeur fictif</h1><div class="content">
<p>Mission fictive</p><ul><li>Développer</li></ul></div></article></body></html>'''


class FakeClient:
    def __init__(self, pages):
        self.pages = pages

    def get_text(self, url):
        return self.pages[url]


class VilleGeneveTests(unittest.TestCase):
    def test_listing_and_detail(self):
        src = VilleGeneveSource(FakeClient({BASE + LIST_PATH: LIST, BASE + JOB: PAGE}), base_url=BASE + "/")
        refs = list(src.list_jobs())
        self.assertEqual([(r.job_id, r.title, r.location, r.url, r.extra) for r in refs], [
            ("developpeur-fictif-100", "Développeur fictif à 100%", "", BASE + JOB,
             {"service": "Service fictif", "closing_date": "2027-01-16"})])
        d = src.fetch_detail(refs[0])
        self.assertIn("- Développer", d.description)
        self.assertNotIn("Menu", d.description)

    def test_empty_table_is_not_an_error_but_a_changed_layout_is(self):
        empty = '<table id="table_tri_job_offers"><tr><th>Poste</th></tr></table>'
        self.assertEqual(list(VilleGeneveSource(FakeClient({BASE + LIST_PATH: empty}), base_url=BASE).list_jobs()), [])
        with self.assertRaises(RuntimeError):
            list(VilleGeneveSource(FakeClient({BASE + LIST_PATH: "<html></html>"}), base_url=BASE).list_jobs())
        src = VilleGeneveSource(FakeClient({BASE + LIST_PATH: LIST, BASE + JOB: "<html></html>"}), base_url=BASE)
        with self.assertRaises(RuntimeError):
            src.fetch_detail(next(src.list_jobs()))
