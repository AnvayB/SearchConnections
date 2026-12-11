"""
Offline tests for the maintenance scripts: job scanner, company-link verifier,
profile checker helpers and the data repair rules.
Run with: make test-scripts   (or: python3 tests/test_scripts.py -v)

Playwright is replaced by a stub, so nothing here opens a browser or logs in.
"""

import csv
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import playwright.sync_api  # noqa: F401
except ImportError:
    stub = types.ModuleType("playwright.sync_api")
    stub.TimeoutError = type("TimeoutError", (Exception,), {})
    stub.sync_playwright = None
    sys.modules["playwright"] = types.ModuleType("playwright")
    sys.modules["playwright.sync_api"] = stub

import fix_company_data as fix  # noqa: E402
import scan_company_jobs as scan  # noqa: E402
import test_edge_cases as live  # noqa: E402
import verify_company_linkedin_links as links  # noqa: E402
import verify_linkedin_employment as vle  # noqa: E402


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write_list(self, name, rows):
        path = self.dir / name
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["First Name", "Last Name", "URL", "Company"])
            writer.writeheader()
            writer.writerows(dict(zip(writer.fieldnames, row)) for row in rows)
        return path


class JobScanner(TempDirTest):
    def test_titles_are_sorted_into_role_buckets(self):
        for title, bucket in [
            ("Software Engineer II", "SWE"), ("Data Analyst", "Data_Analyst"),
            ("Data Engineer", "Data_Engineer"), ("Machine Learning Engineer", "Data_Scientist_ML"),
            ("Account Executive", None), ("  ", None),
        ]:
            self.assertEqual(scan.classify_title(title), bucket, title)

    def test_senior_titles_are_filtered_and_the_list_is_capped(self):
        titles = ["Senior Engineer", "Engineer A", "Staff Engineer", "Engineer B", "Engineer C"]
        self.assertEqual(scan.filter_non_senior_titles(titles, max_count=2), (["Engineer A", "Engineer B"], 2))

    def test_company_page_urls(self):
        self.assertEqual(scan.company_jobs_url("Intel Corporation"), "https://www.linkedin.com/company/intel/jobs/")
        self.assertEqual(scan.company_to_slug("Foo Bar (FB) & Co"), "foo-bar-co")

    def test_connection_counts_count_each_person_once(self):
        a = self.write_list("a.csv", [("Ann", "A", "https://x/in/ann", "Acme"), ("Bo", "B", "", "Acme")])
        b = self.write_list("b.csv", [("Ann", "A", "https://x/in/ann/", "Acme"), ("Cy", "C", "https://x/in/cy", "")])
        self.assertEqual(scan.collect_connection_counts([a, b]), {"Acme": 2})

    def test_resume_skips_scanned_companies_unless_forced(self):
        items = [("A", 1), ("B", 1), ("C", 1)]
        done = {"A": {"Last_Scanned": "2026-01-01"}}
        self.assertEqual(scan.prepare_scan_queue(items, done, True, 1, False), [("B", 1)])
        self.assertEqual(scan.prepare_scan_queue(items, done, True, None, True), items)

    def test_results_round_trip(self):
        path = self.dir / "out" / "jobs.csv"
        scan.write_results(path, [{"Company": "Acme", "SWE": "2", "extra": "dropped"}])
        self.assertEqual(scan.load_existing_results(path)["Acme"]["SWE"], "2")


class LinkVerifier(TempDirTest):
    def test_only_real_company_pages_are_accepted(self):
        f = links.linkedin_company_url_from_href
        self.assertEqual(f("/company/kla/?x=1"), "https://www.linkedin.com/company/kla/")
        self.assertEqual(f("https://in.linkedin.com/company/acme/about"), "https://www.linkedin.com/company/acme/")
        for bad in ["", "https://www.linkedin.com/in/ann", "/company/search"]:
            self.assertIsNone(f(bad), bad)

    def test_profiles_are_grouped_by_company_without_repeats(self):
        a = self.write_list("a.csv", [("Ann", "A", "https://x/in/ann", "Acme"), ("Bo", "B", "", "Acme")])
        b = self.write_list("b.csv", [("Ann", "A", "https://x/in/ann/", "Acme")])
        self.assertEqual(links.build_company_profiles([a, b]), {"Acme": ["https://x/in/ann"]})

    def test_queue_modes(self):
        items = [("Done", 1), ("Empty", 1), ("New", 1)]
        existing = {"Done": {"LinkedIn_URL": "https://x"}, "Empty": {"LinkedIn_URL": ""}}
        names = lambda **kw: [c for c, _ in links.prepare_verify_queue(
            items, existing, kw.get("resume", False), None, kw.get("force", False), kw.get("retry_empty", False))]
        self.assertEqual(names(), ["New"])
        self.assertEqual(names(resume=True), ["Empty", "New"])
        self.assertEqual(names(retry_empty=True), ["Empty"])
        self.assertEqual(names(force=True), ["Done", "Empty", "New"])


class ProfileChecker(TempDirTest):
    def test_experience_url(self):
        self.assertEqual(vle.profile_experience_url(" https://x/in/ann/?utm=1 "), "https://x/in/ann/details/experience/")

    def test_env_file(self):
        env = self.dir / ".env"
        env.write_text('# note\nexport LINKEDIN_EMAIL="a b"\nLINKEDIN_PASSWORD=p=q\nbroken\n', encoding="utf-8")
        self.assertEqual(vle.load_env_file(env), {"LINKEDIN_EMAIL": "a b", "LINKEDIN_PASSWORD": "p=q"})
        self.assertEqual(vle.load_env_file(self.dir / "missing"), {})


class DataRepair(unittest.TestCase):
    def action(self, scraped, original):
        return fix.classify({"Company": scraped, "Position": "x"}, {"Company": original} if original else None)[0]

    def test_classification(self):
        self.assertEqual(self.action("Experience", "Acme"), "RESTORED")
        self.assertEqual(self.action("Facebook", "Meta"), "ALIAS_RESTORED")
        self.assertEqual(self.action("Initech", "Acme"), "KEPT")
        self.assertEqual(self.action("Initech Platform", "Acme"), "KEPT_CHECK")
        self.assertEqual(self.action("Initech", None), "NO_ORIGINAL")


class LiveCheck(TempDirTest):
    """The live-LinkedIn check itself is not run here, only its setup."""

    def test_default_input_exists_and_holds_the_edge_cases(self):
        argv, sys.argv = sys.argv, ["test_edge_cases.py"]
        try:
            source = ROOT / live.parse_args().input
        finally:
            sys.argv = argv
        self.assertTrue(source.exists(), f"default --input {source} does not exist")
        self.assertEqual(live.build_test_csv(source, self.dir / "cases.csv"), len(live.EDGE_CASES))


if __name__ == "__main__":
    unittest.main()
