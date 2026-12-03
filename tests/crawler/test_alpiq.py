import unittest

from jobseeker.crawler.sources.alpiq import AlpiqSource, locations

BASE = "https://energy.example.test"
LIST = BASE + "/career/open-jobs/jobs/job-page-{}/f1-%2A/f2-%2A/search"


def item(n, title, contract):
    """A list entry shaped like the site's, with made-up content."""
    return (f'<li class="job-item" data-job-id="{n}" data-job-altid="R-{n}"><div class="info">'
            f'<a class="title" href="/career/open-jobs/your-application/{n}"> {title} </a>'
            f'<div class="contract"><span>{contract}</span><span>Full time</span></div></div></li>')


def page(*items):
    return f'<div class="frame-type-successfactors_jobcollection"><ul>{"".join(items)}</ul></div>'


class FakeClient:
    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def get_text(self, url):
        self.urls.append(url)
        return self.pages[url]


class AlpiqTests(unittest.TestCase):
    def test_locations(self):
        self.assertEqual(locations("Lausanne, CH | Olten, CH - 100%", "CH"), ["Lausanne, CH", "Olten, CH"])
        self.assertEqual(locations("Prague, CZ | Olten, CH - 80-100%", "CH"), ["Olten, CH"])
        self.assertEqual(locations("Milano, IT - 100%", "CH"), [])

    def test_listing_keeps_swiss_jobs_and_stops_when_a_page_repeats(self):
        last = page(item(3, "Analyste fictif", "Lausanne, CH | Olten, CH - 100%"))
        client = FakeClient({LIST.format(1): page(item(1, "Trader fictif", "Olten, CH - 100%"),
                                                  item(2, "Ingegnere fittizio", "Milano, IT - 100%")),
                             LIST.format(2): last, LIST.format(3): last})
        refs = list(AlpiqSource(client, base_url=BASE + "/").list_jobs())
        self.assertEqual(client.urls, [LIST.format(1), LIST.format(2), LIST.format(3)])
        self.assertEqual([(r.job_id, r.title, r.location, r.url) for r in refs], [
            ("1", "Trader fictif", "Olten, CH", BASE + "/career/open-jobs/your-application/1"),
            ("3", "Analyste fictif", "Lausanne, CH / Olten, CH", BASE + "/career/open-jobs/your-application/3")])

    def test_no_jobs_is_not_an_error_but_a_changed_layout_is(self):
        self.assertEqual(list(AlpiqSource(FakeClient({LIST.format(1): page()}), base_url=BASE).list_jobs()), [])
        with self.assertRaises(RuntimeError):
            list(AlpiqSource(FakeClient({LIST.format(1): "<html>Maintenance</html>"}), base_url=BASE).list_jobs())

    def test_detail(self):
        url = BASE + "/career/open-jobs/your-application/1"
        ad = ('<div class="frame-type-successfactors_jobdetail"><div class="rte-text-wrapper"><p>Mission fictive</p>'
              '<ul><li>Rigueur</li></ul></div></div><div class="rte-text-wrapper">Autre bloc</div>')
        client = FakeClient({LIST.format(1): page(item(1, "Trader fictif", "Olten, CH - 100%")), url: ad})
        src = AlpiqSource(client, base_url=BASE)
        ref = next(src.list_jobs())
        d = src.fetch_detail(ref)
        self.assertIn("- Rigueur", d.description)
        self.assertNotIn("Autre bloc", d.description)
        self.assertEqual(d.raw["requisition"], "R-1")
        client.pages[url] = "<html>Gone</html>"
        with self.assertRaises(RuntimeError):
            src.fetch_detail(ref)
