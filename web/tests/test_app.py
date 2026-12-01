"""Web app tests. Test IDs (TC-n) match the Sprint 8 report.

Run from the project root:  python -m pytest web/tests -v
(or from web/:  python -m unittest discover -s tests -v)
"""
import re
import sys
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WEB))

import app as webapp  # noqa: E402

client = webapp.app.test_client()


def page(**params):
    return client.get("/", query_string=params).get_data(as_text=True)


class SecurityTests(unittest.TestCase):
    """US-1 (Sprint 3) regression tests, still required."""

    def test_security_headers_on_every_response(self):
        for url in ["/", "/api/lifespan", "/api/genes?q=acs", "/static/css/main.css", "/does-not-exist"]:
            r = client.get(url)
            with self.subTest(url=url):
                self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
                self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(r.headers["X-Frame-Options"], "DENY")
                self.assertEqual(r.headers["Referrer-Policy"], "no-referrer")

    def test_zap_headers(self):
        """Headers added after the OWASP ZAP baseline scan (alerts 10063, 90004, 10049)."""
        r = client.get("/", query_string={"genes": "daf-2", "show": 1})
        self.assertIn("camera=()", r.headers["Permissions-Policy"])
        self.assertEqual(r.headers["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertEqual(r.headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(r.headers["Cross-Origin-Embedder-Policy"], "require-corp")
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertNotEqual(client.get("/static/css/main.css").headers.get("Cache-Control"), "no-store")

    def test_path_traversal_is_blocked(self):
        for url in ["/static/../app.py", "/static/..%2fapp.py", "/static/%2e%2e/app.py",
                    "/static/..%5capp.py", "/static/....//app.py"]:
            r = client.get(url)
            with self.subTest(url=url):
                self.assertEqual(r.status_code, 404)
                self.assertNotIn(b"import", r.data)

    def test_large_request_is_rejected(self):
        r = client.post("/", data={"genes": "x" * (2 * 1024 * 1024)})
        self.assertEqual(r.status_code, 413)

    def test_error_page_has_no_traceback(self):
        r = client.get("/nothing-here")
        self.assertEqual((r.status_code, r.data), (404, b"Page not found."))

    def test_no_inline_styles_or_scripts(self):
        html = page(genes="daf-2", show=1)
        self.assertNotIn("style=", html)
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", html))

    def test_scripts_do_not_use_innerhtml(self):
        for name in ["main.js", "lifespan.js"]:
            js = (WEB / "static" / "scripts" / name).read_text(encoding="utf-8")
            with self.subTest(script=name):
                self.assertNotIn("innerHTML", js)

    def test_forms_use_get(self):
        """Semgrep finding (no CSRF token): the read-only forms use GET, so no state-changing POST form exists."""
        html = page()
        self.assertEqual(len(re.findall(r'<form method="get"', html)), 2)
        self.assertNotIn('method="post"', html)


class ModelResultsTests(unittest.TestCase):
    """US-9: show the rebuilt model's results."""

    def test_tc1_mutant_shows_fit_and_changed_reactions(self):
        html = page(genes="daf-2", show=1)
        self.assertIn("Fit to the chemistry map", html)
        self.assertIn("Better than random", html)          # daf-2: p = 0.025
        self.assertIn("Reactions with a verified change", html)
        self.assertIn("69</span>", html)                    # 23 up + 46 down
        self.assertIn("Biggest verified changes", html)
        self.assertEqual(html.count("<tr>") - 1, 12)        # header row + 12 reactions

    def test_tc2_mutant_not_better_than_random_says_so(self):
        html = page(genes="rsks-1", show=1)
        self.assertIn("Not clearly better than random", html)  # rsks-1: p = 0.52

    def test_tc3_wild_type_is_baseline(self):
        html = page(genes="wild type", show=1)
        self.assertIn("This is the normal worm", html)
        self.assertNotIn("Biggest verified changes", html)

    def test_tc4_no_old_lifespan_predictions(self):
        html = page(genes="daf-2", show=1)
        self.assertNotIn("model estimate", html)
        self.assertNotIn("Median lifespan", html)
        self.assertIn("does not predict lifespan", html)

    def test_tc5_numbers_match_results_files(self):
        s = webapp.summary.loc["daf-2 rsks-1"]
        html = page(genes=["daf-2", "rsks-1"], show=1)
        self.assertIn(f"{s.best_total_miss:.1f}", html)
        self.assertIn(f"p = {s.p_miss_lower_than_random:.3f}", html)


class PublishedLifespanTests(unittest.TestCase):
    """US-3 (reworked): published lifespans shown as measurements."""

    def test_tc6_api_returns_published_values(self):
        d = client.get("/api/lifespan").get_json()
        got = {g["genotype"]: g["pct"] for g in d["genotypes"]}
        self.assertEqual(got, {"wild type": 0.0, "rsks-1": 20.0, "daf-2": 169.0,
                               "daf-2 rsks-1": 454.0, "daf-16; daf-2 rsks-1": None})

    def test_tc7_tile_and_chart_labelled_as_measurement(self):
        html = page(genes=["daf-2", "rsks-1"], show=1)
        self.assertIn("Mean lifespan (lab measurement)", html)
        self.assertIn("5.5<small>", html)
        self.assertIn("measured, not predicted", html)
        self.assertIn("lifespan.js", html)

    def test_tc8_missing_number_is_not_invented(self):
        html = page(genes=["daf-16", "daf-2", "rsks-1"], show=1)
        self.assertIn("No number printed", html)


class GeneSearchTests(unittest.TestCase):
    """US-5: gene search."""

    def test_tc9_partial_name_lists_matches(self):
        html = page(q="acs")
        self.assertIn("match “acs”", html)
        self.assertIn("acs-2", html)
        d = client.get("/api/genes", query_string={"q": "ACS"}).get_json()  # case-insensitive
        self.assertGreater(d["total"], 1)
        self.assertTrue(all("acs" in h["name"].lower() or "acs" in h["id"].lower() for h in d["hits"]))

    def test_tc10_no_match_says_so(self):
        html = page(q="zzzz")
        self.assertIn("No measured gene matches “zzzz”", html)

    def test_tc11_bad_input_rejected_and_not_echoed(self):
        payload = "<script>alert(1)</script>"
        html = page(q=payload)
        self.assertIn(webapp.ERROR_SEARCH, html)
        self.assertNotIn(payload, html)
        self.assertEqual(client.get("/api/genes", query_string={"q": payload}).status_code, 400)

    def test_tc12_length_boundary(self):
        self.assertNotIn(webapp.ERROR_SEARCH, page(q="a" * 40))   # 40 allowed
        self.assertIn(webapp.ERROR_SEARCH, page(q="a" * 41))      # 41 rejected
        self.assertIn(webapp.ERROR_SEARCH, page(q=""))            # empty rejected

    def test_tc13_results_capped(self):
        d = client.get("/api/genes", query_string={"q": "a"}).get_json()
        self.assertGreater(d["total"], webapp.MAX_SEARCH_RESULTS)
        self.assertEqual(len(d["hits"]), webapp.MAX_SEARCH_RESULTS)


class InputErrorTests(unittest.TestCase):
    """Worm choice errors (from Sprint 2/3), now on the GET form."""

    def test_tc14_empty_choice(self):
        self.assertIn(webapp.ERROR_NOTHING, page(show=1))

    def test_tc15_wild_type_with_gene(self):
        self.assertIn("can&#39;t be combined", page(genes=["wild type", "daf-2"], show=1))

    def test_tc16_unknown_gene_rejected_and_not_echoed(self):
        payload = "<script>alert(1)</script>"
        html = page(genes=payload, show=1)
        self.assertIn("isn&#39;t in the dataset", html)
        self.assertNotIn(payload, html)


if __name__ == "__main__":
    unittest.main()
