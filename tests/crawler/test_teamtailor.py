import unittest

from jobseeker.crawler.sources.teamtailor import TeamtailorSource

BASE = "https://jobs.example.test"
FEED = f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Fictive</title>
<item><title>Responsable fictif (100%) - CDI</title>
<description>&lt;p&gt;Mission fictive&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Piloter&lt;/li&gt;&lt;/ul&gt;</description>
<pubDate>Fri, 11 Dec 2026 14:09:37 +0100</pubDate><link>{BASE}/jobs/8873409-responsable-fictif</link>
<remoteStatus>hybrid</remoteStatus><guid>f93f96b1-0000-0000-0000-000000000000</guid>
<tt:locations><tt:location><tt:name>Siège</tt:name><tt:zip>1007</tt:zip><tt:city>Lausanne</tt:city><tt:country>Switzerland</tt:country></tt:location>
<tt:location><tt:city>Gland</tt:city><tt:country>Switzerland</tt:country></tt:location></tt:locations>
<tt:department>Informatique</tt:department></item>
<item><title>Éducateur fictif</title><description>&lt;p&gt;Texte&lt;/p&gt;</description>
<pubDate>Mon, 15 Dec 2025 15:30:37 +0100</pubDate><link>{BASE}/jobs/6931372-educateur-fictif</link>
<tt:locations/></item>
</channel></rss>'''


class FakeClient:
    def __init__(self, pages):
        self.pages = pages

    def get_text(self, url):
        return self.pages[url]


class TeamtailorTests(unittest.TestCase):
    def test_feed_gives_jobs_and_their_ads(self):
        src = TeamtailorSource(FakeClient({BASE + "/jobs.rss": FEED}), base_url=BASE + "/")
        refs = list(src.list_jobs())
        self.assertEqual([(r.job_id, r.title, r.location, r.posted_on) for r in refs], [
            ("8873409", "Responsable fictif (100%) - CDI", "Lausanne, Switzerland / Gland, Switzerland", "2026-12-11"),
            ("6931372", "Éducateur fictif", "", "2025-12-15")])
        self.assertEqual(refs[0].extra, {"department": "Informatique", "remote": "hybrid"})
        d = src.fetch_detail(refs[0])
        self.assertIn("- Piloter", d.description)
        self.assertEqual(d.raw["url"], BASE + "/jobs/8873409-responsable-fictif")

    def test_not_a_feed_is_an_error(self):
        with self.assertRaises(Exception):
            list(TeamtailorSource(FakeClient({BASE + "/jobs.rss": "<html><body>Maintenance</body></html>"}),
                                  base_url=BASE).list_jobs())
