import unittest

from jobseeker.crawler.sources.hireserve import HireserveSource, classification

BASE = "https://jobs.example.test"
FEED = BASE + "/utf8/ic_job_feeds.feed_engine?p_web_site_id=77&p_published_to=WWW&p_language=DEFAULT&p_direct=Y&p_format=MOBILE"


def job(jid, title, place, live="Y", status="open", listed="Y"):
    """A feed entry shaped like Hireserve's, with made-up content."""
    def cls(name, *values):
        return {"name": name, "values": [{"class_val": v} for v in values]}
    return {"id": jid, "title": title, "status": status, "display_in_list": listed, "refno": f"R-{jid}",
            "weblink": f"{BASE}/vacancy/poste-fictif-{jid}.html",
            "publication": {"internet": {"live": live, "publish_date": "2026-11-20 00:00:00",
                                         "closing_date": "2027-01-31 00:00:00"}},
            "recruiter": {"full_name": "Personne Fictive", "email": "rh@example.test"},
            "classifications": {"class_1": cls("Département", "Dpt fictif "), "class_2": cls("Type de contrat", "CDI"),
                                "class_3": cls("Lieu", *place), "class_4": cls("Emploi type")}}


class FakeClient:
    def __init__(self, pages):
        self.pages = pages

    def get_json(self, url):
        return self.pages[url]

    def get_text(self, url):
        return self.pages[url]


class HireserveTests(unittest.TestCase):
    def test_classification(self):
        j = job(1, "x", ["Lausanne", "Prilly (site de Cery)"])
        self.assertEqual(classification(j, "Lieu"), "Lausanne / Prilly (site de Cery)")
        self.assertEqual(classification(j, "Emploi type"), "")
        self.assertEqual(classification(j, "Absent"), "")

    def test_listing_keeps_open_published_jobs(self):
        feed = {"total": 4, "jobs": [job(11, "Infirmier-ère  fictif-ve", ["Lausanne"]),
                                     job(12, "Poste interne", ["Lausanne"], live="N"),
                                     job(13, "Poste fermé", ["Lausanne"], status="closed"),
                                     job(11, "Infirmier-ère fictif-ve", ["Lausanne"])]}
        refs = list(HireserveSource(FakeClient({FEED: feed}), base_url=BASE + "/", site_id=77).list_jobs())
        self.assertEqual([(r.job_id, r.title, r.location, r.posted_on, r.url) for r in refs], [
            ("11", "Infirmier-ère fictif-ve", "Lausanne", "2026-11-20", BASE + "/vacancy/poste-fictif-11.html")])
        self.assertEqual(refs[0].extra["department"], "Dpt fictif")
        self.assertEqual(refs[0].extra["contract"], "CDI")
        self.assertEqual(refs[0].extra["closing_date"], "2027-01-31")
        self.assertNotIn("rh@example.test", str(refs[0].extra))   # the recruiter's contact is not kept

    def test_changed_feed_is_an_error(self):
        with self.assertRaises(RuntimeError):
            list(HireserveSource(FakeClient({FEED: {"error": "maintenance"}}), base_url=BASE, site_id=77).list_jobs())

    def test_detail_has_the_ad(self):
        url = BASE + "/vacancy/poste-fictif-11.html"
        page = ('<html><body><div class="menu">Menu</div><div class="job_detail"><div class="job_description">'
                '<h1>Poste fictif</h1><p>Le service fictif recherche</p><ul><li>Rigueur</li></ul></div></div></body></html>')
        client = FakeClient({FEED: {"total": 1, "jobs": [job(11, "Poste fictif", ["Lausanne"])]}, url: page})
        src = HireserveSource(client, base_url=BASE, site_id=77)
        d = src.fetch_detail(next(src.list_jobs()))
        self.assertIn("Le service fictif recherche", d.description)
        self.assertIn("- Rigueur", d.description)
        self.assertNotIn("Menu", d.description)
        self.assertEqual(d.raw["refno"], "R-11")

    def test_detail_without_the_ad_is_an_error(self):
        url = BASE + "/vacancy/poste-fictif-11.html"
        client = FakeClient({FEED: {"total": 1, "jobs": [job(11, "Poste fictif", ["Lausanne"])]}, url: "<html>Maintenance</html>"})
        src = HireserveSource(client, base_url=BASE, site_id=77)
        with self.assertRaises(RuntimeError):
            src.fetch_detail(next(src.list_jobs()))
