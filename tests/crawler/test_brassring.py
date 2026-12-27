import unittest

from jobseeker.crawler.sources.brassring import BASE, BrassRingSource

HOME = f"{BASE}/TGnewUI/Search/Home/Home?partnerid=1&siteid=2"
SEARCH = f"{BASE}/TgNewUI/Search/Ajax/MatchedJobs"
PAGE = ('<html><body><input type="hidden" name="__RequestVerificationToken" value="tok"/>'
        '<input type="hidden" id="CookieValue" value="session"/></body></html>')


def job(req, title, city, updated):
    return {"Link": f"{BASE}/job/{req}", "Questions": [
        {"QuestionName": "reqid", "Value": req}, {"QuestionName": "jobtitle", "Value": title},
        {"QuestionName": "lastupdated", "Value": updated}, {"QuestionName": "department", "Value": "Fictive"},
        {"QuestionName": "formtext8", "Value": city + "        "}, {"QuestionName": "formtext10", "Value": "Switzerland"},
        {"QuestionName": "formtext3", "Value": f"<p>Ad {req}</p><ul><li>Plan</li></ul>"}]}


class FakeClient:
    def __init__(self, pages):
        self.pages, self.posts = pages, []

    def get_text(self, url):
        return PAGE if url == HOME else self.pages[url]

    def post_json(self, url, payload, headers=None):
        assert url == SEARCH and headers == {"RFT": "tok"} and payload["encryptedSessionValue"] == "session"
        self.posts.append(payload)
        return self.pages[payload["pageNumber"]]


def source(pages):
    return BrassRingSource(FakeClient(pages), partner_id=1, site_id=2, facet="formtext10", facet_value="SW",
                           city_field="formtext8", country_field="formtext10", description_field="formtext3")


class BrassRingTests(unittest.TestCase):
    def test_pages_through_the_filtered_search(self):
        src = source({1: {"JobsCount": 3, "Jobs": {"Job": [job("11", "Manager &amp; Lead", "Rolle", "21-Dec-2026"),
                                                             job("12", "Analyst", "Rolle", "30-Nov-2026")]}},
                      2: {"JobsCount": 3, "Jobs": {"Job": [job("13", "Controller", "Genève", "bad date")]}}})
        refs = list(src.list_jobs())
        self.assertEqual([(r.job_id, r.title, r.location, r.posted_on) for r in refs], [
            ("11", "Manager & Lead", "Rolle, Switzerland", "2026-12-21"), ("12", "Analyst", "Rolle, Switzerland", "2026-11-30"),
            ("13", "Controller", "Genève, Switzerland", "")])
        posts = src.client.posts
        self.assertEqual([p["pageNumber"] for p in posts], [1, 2])
        self.assertEqual(posts[0]["facetfilterfields"]["Facet"][0]["Options"][0]["OptionValue"], "SW")
        d = src.fetch_detail(refs[0])
        self.assertIn("- Plan", d.description)
        self.assertEqual(d.raw, {"url": f"{BASE}/job/11", "department": "Fictive"})

    def test_no_jobs_and_a_changed_page(self):
        self.assertEqual(list(source({1: {"JobsCount": 0, "Jobs": {"Job": []}}}).list_jobs()), [])
        src = source({})
        src.client.get_text = lambda url: "<html></html>"
        with self.assertRaises(RuntimeError):
            list(src.list_jobs())
