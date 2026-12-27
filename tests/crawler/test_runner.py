import unittest
from unittest import mock

from jobseeker.crawler.runner import interleave_by_platform, passes_filter, run_all, run_company
from jobseeker.crawler.sources.base import JobRef
from jobseeker.db import JobStore

from .workday_fakes import WORKDAY, FakeWorkdayClient


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.store = JobStore(":memory:")

    def test_paginates_and_only_fetches_new_jobs(self):
        client = FakeWorkdayClient(45)
        r1 = run_company(self.store, client, WORKDAY, max_new=1000)
        self.assertEqual((r1.listed, r1.new), (45, 45))

        client.paths.append("/job/Zurich/Engineer-new_JR999")
        client.detail_calls.clear()
        r2 = run_company(self.store, client, WORKDAY, max_new=1000)
        self.assertEqual((r2.listed, r2.new), (46, 1))
        self.assertEqual(len(client.detail_calls), 1)

    def test_max_new_defers_rest_to_next_run(self):
        client = FakeWorkdayClient(10)
        self.assertEqual(run_company(self.store, client, WORKDAY, max_new=4).new, 4)
        self.assertEqual(run_company(self.store, client, WORKDAY, max_new=100).new, 6)

    def test_client_side_filter(self):
        client = FakeWorkdayClient(3)
        cfg = WORKDAY | {"filter": {"title_exclude": ["engineer 1"]}}
        self.assertEqual(run_company(self.store, client, cfg, max_new=100).new, 2)

    def test_title_filter_matches_whole_words(self):
        flt = {"title_exclude": ["intern", "internship"]}
        self.assertFalse(passes_filter(JobRef("1", "R&D Intern - Packaging"), flt))
        self.assertFalse(passes_filter(JobRef("2", "Summer Internship 2027"), flt))
        self.assertTrue(passes_filter(JobRef("3", "Internal Communications Manager"), flt))

    def test_title_filter_matches_plural_and_feminine_forms(self):
        flt = {"title_exclude": ["stagiaire", "apprenti"]}
        self.assertFalse(passes_filter(JobRef("1", "Stagiaires maturantes ou maturants"), flt))
        self.assertFalse(passes_filter(JobRef("2", "Apprenties ou apprentis de commerce"), flt))
        self.assertFalse(passes_filter(JobRef("3", "Apprenti-e Technologue"), flt))
        self.assertTrue(passes_filter(JobRef("4", "Apprentissage manager"), flt))

    def test_internal_medicine_is_not_an_internship(self):
        flt = {"title_exclude": ["intern", "stagiaire"]}
        self.assertTrue(passes_filter(JobRef("1", "Médecin assistant·e - Policlinique de Médecine interne générale"), flt))
        self.assertTrue(passes_filter(JobRef("2", "Chef de clinique en MEDECINE INTERNE"), flt))
        self.assertFalse(passes_filter(JobRef("3", "Médecins internes en psychiatrie"), flt))
        self.assertFalse(passes_filter(JobRef("4", "Stagiaire en médecine interne"), flt))   # still excluded by its other word

    def test_listing_failure_is_recorded(self):
        class Broken:
            def post_json(self, *a):
                raise RuntimeError("HTTP 503")
        r = run_company(self.store, Broken(), WORKDAY, max_new=10)
        self.assertIn("503", r.error)

    def test_failure_after_a_redirect_says_where_the_request_ended(self):
        class Maintenance:   # what a site closed for maintenance answers
            last_redirect = None

            def get_text(self, url):
                self.last_redirect = f'{url} was redirected to https://bank.example.test/maintenance/; page title: "Maintenance"'
                return "<html><title>Maintenance</title><p>Site fermé</p></html>"
        r = run_company(self.store, Maintenance(), {"name": "bank", "type": "bcvs", "base_url": "https://bank.example.test"},
                        max_new=10)
        self.assertRegex(r.error, r'^No jobs on https://bank\.example\.test/\S+; page layout may have changed '
                                  r'\(last request: \S+ was redirected to https://bank\.example\.test/maintenance/; '
                                  r'page title: "Maintenance"\)$')


class InterleaveTests(unittest.TestCase):
    def test_same_platform_is_spread_out(self):
        companies = [{"name": n, "type": t} for n, t in [
            ("a1", "workday"), ("a2", "workday"), ("a3", "workday"),
            ("b1", "oracle"), ("c1", "phenom"), ("b2", "oracle")]]
        order = [c["name"] for c in interleave_by_platform(companies)]
        self.assertEqual(order, ["a1", "b1", "a2", "c1", "b2", "a3"])

    def test_no_platform_back_to_back_when_avoidable(self):
        # 8 of 29 on one platform, as in config.toml today
        companies = [{"name": f"w{i}", "type": "workday"} for i in range(8)] + \
                    [{"name": f"o{i}", "type": f"t{i % 9}"} for i in range(21)]
        types = [c["type"] for c in interleave_by_platform(companies)]
        self.assertFalse(any(a == b == "workday" for a, b in zip(types, types[1:])))

    def test_keeps_every_company_once(self):
        companies = [{"name": str(i), "type": "workday" if i % 3 else "other"} for i in range(10)]
        self.assertCountEqual(interleave_by_platform(companies), companies)

    def test_run_all_reports_each_company_before_crawling_it(self):
        companies = [{"name": "a", "type": "workday"}, {"name": "b", "type": "workday"}, {"name": "c", "type": "oracle"}]
        events = []
        with mock.patch("jobseeker.crawler.runner.run_company",
                        side_effect=lambda store, client, company, max_new: events.append(("crawl", company["name"]))):
            run_all(None, None, companies, 10,
                    progress=lambda i, n, company: events.append(("report", i, n, company["name"])))
        order = [c["name"] for c in interleave_by_platform(companies)]
        self.assertEqual(events, [e for i, name in enumerate(order, 1)
                                  for e in (("report", i, 3, name), ("crawl", name))])
