import json
import tempfile
import tomllib
import unittest
from pathlib import Path

from agents.job_radar import __main__ as cli
from agents.job_radar import digest, scoring, sources
from agents.job_radar.models import Job

CONFIG_PATH = Path(__file__).parents[1] / "agents" / "job_radar" / "config.toml"
CFG = tomllib.loads(CONFIG_PATH.read_text())

STRONG = (
    "Azure Terraform AKS Kubernetes Azure DevOps API Management Logic Apps "
    "Service Bus. Zero Trust Key Vault Entra."
)


def make_job(**kw):
    base = dict(source="t", title="Azure Solutions Architect", company="Acme",
                location="Berlin", url="https://x/1", description=STRONG, country="DE")
    base.update(kw)
    return Job(**base)


def run(**kw):
    return scoring.evaluate(make_job(**kw), CFG)


class ScoringTests(unittest.TestCase):
    def test_sponsorship_signal_goes_to_sponsor_section(self):
        job = run(description=STRONG + " We offer visa sponsorship and a relocation package.")
        self.assertEqual(job.section, "sponsor")
        self.assertEqual(job.sponsorship, "yes")
        self.assertIn("SPONSOR", job.flags)

    def test_europe_without_signal_needs_high_score(self):
        weak = run(title="Cloud Architect", description="azure")
        self.assertEqual(weak.section, "")
        strong = run()
        self.assertEqual(strong.section, "eu_unclear")
        self.assertIn("CHECK-SPONSORSHIP", strong.flags)

    def test_no_sponsorship_rejected_in_all_visa_regions(self):
        for country in ("DE", "US", "AU", "GB"):
            job = run(country=country, description=STRONG + " We do not sponsor visas.")
            self.assertEqual(job.section, "", country)
            self.assertIn("states no sponsorship", job.reasons)

    def test_mixed_signals_stay_unknown(self):
        job = run(country="US",
                  description=STRONG + " Visa sponsorship available. Must have the right to work in the US.")
        self.assertEqual(job.sponsorship, "unknown")
        self.assertIn("mixed sponsorship signals", job.reasons)
        self.assertEqual(job.section, "us_au")

    def test_citizenship_and_clearance_rejected(self):
        job = run(country="US", description=STRONG + " Active security clearance required.")
        self.assertEqual(job.section, "")

    def test_title_and_content_filters(self):
        self.assertEqual(run(title="Junior Azure Architect").section, "")
        self.assertEqual(run(title="Azure DevOps Engineer").section, "")
        self.assertEqual(run(description="Terraform AKS Kubernetes only").section, "")

    def test_remote_regions(self):
        worldwide = run(country="REMOTE", location="Worldwide")
        self.assertEqual(worldwide.section, "remote")
        usa_only = run(country="REMOTE", location="USA Only")
        self.assertEqual(usa_only.region, "US")
        self.assertEqual(usa_only.section, "us_au")
        brazil = run(country="REMOTE", location="Brazil")
        self.assertEqual(brazil.section, "")

    def test_contract_flag(self):
        job = run(country="US", description=STRONG + " 6 month contract, B2B possible.")
        self.assertTrue(job.contract)
        self.assertIn("CONTRACT", job.flags)

    def test_select_dedupes_skips_seen_and_caps(self):
        cfg = {**CFG, "scoring": {**CFG["scoring"], "max_per_section": 2}}
        jobs = [make_job(url="https://x/a", country="US"),
                make_job(url="https://x/a", country="US"),   # duplicate
                make_job(url="https://x/b", country="US"),
                make_job(url="https://x/c", country="US"),
                make_job(url="https://x/seen", country="US")]
        sections = scoring.select_jobs(jobs, cfg, seen={"https://x/seen"})
        urls = [j.url for j in sections["us_au"]]
        self.assertEqual(len(urls), 2)
        self.assertNotIn("https://x/seen", urls)


class SourceTests(unittest.TestCase):
    def test_clean_strips_html(self):
        self.assertEqual(sources.clean("<p>Azure&nbsp;&amp; <b>AKS</b></p>"), "Azure & AKS")

    def test_parse_arbeitnow(self):
        payload = {"data": [{"title": "Azure Architect", "company_name": "Foo", "location": "Berlin",
                             "url": "https://a/1", "description": "<p>Azure</p>", "remote": True,
                             "job_types": ["contract"], "tags": ["azure"], "created_at": 1}]}
        job = sources.parse_arbeitnow(payload)[0]
        self.assertEqual((job.country, job.description, job.remote), ("EU", "Azure", True))

    def test_parse_adzuna(self):
        payload = {"results": [{"title": "Cloud Architect", "company": {"display_name": "Bar"},
                                "location": {"display_name": "Sydney"}, "redirect_url": "https://a/2",
                                "description": "Azure", "contract_type": "contract",
                                "contract_time": "full_time", "created": "2026-12-01"}]}
        job = sources.parse_adzuna(payload, "au")[0]
        self.assertEqual((job.country, job.company, job.job_type), ("AU", "Bar", "contract full_time"))
        self.assertEqual(sources.parse_adzuna(payload, "gb")[0].country, "GB")
        self.assertEqual(sources.parse_adzuna(payload, "pl")[0].country, "PL")

    def test_parse_remotive(self):
        payload = {"jobs": [{"title": "Azure Lead", "company_name": "Baz",
                             "candidate_required_location": "Worldwide", "url": "https://a/3",
                             "description": "<b>Azure</b>", "job_type": "contract"}]}
        job = sources.parse_remotive(payload)[0]
        self.assertEqual((job.country, job.remote, job.description), ("REMOTE", True, "Azure"))

    def test_fetch_functions_use_injected_get_and_survive_errors(self):
        calls = []

        def fake_get(url, params=None):
            calls.append(url)
            if "/gb/" in url:
                raise RuntimeError("boom")
            return {"results": [], "data": [], "jobs": []}

        sources.fetch_arbeitnow(pages=2, get=fake_get)
        sources.fetch_adzuna("id", "key", ["us", "gb"], ["azure architect"], get=fake_get)
        sources.fetch_remotive(["azure"], get=fake_get)
        self.assertEqual(len([c for c in calls if "arbeitnow" in c]), 2)
        self.assertEqual(len([c for c in calls if "adzuna" in c]), 2)

    def test_collect_skips_adzuna_without_keys(self):
        calls = []

        def fake_get(url, params=None):
            calls.append(url)
            return {"results": [], "data": [], "jobs": []}

        cli.collect(CFG, {}, get=fake_get)
        self.assertFalse(any("adzuna" in c for c in calls))
        self.assertTrue(any("arbeitnow" in c for c in calls))


class DigestAndStateTests(unittest.TestCase):
    def test_digest_escapes_html_and_lists_sections(self):
        job = make_job(title="<script>alert(1)</script> Azure Architect", country="US")
        scoring.evaluate(job, CFG)
        job.section = "us_au"
        text, html_body = digest.build_digest({"us_au": [job]}, "2026-12-13")
        self.assertNotIn("<script>", html_body)
        self.assertIn("USA / AUSTRALIA", text)
        self.assertIn("USA / Australia", html_body)

    def test_empty_digest(self):
        text, html_body = digest.build_digest({}, "2026-12-13")
        self.assertIn("Nothing new today", text)
        self.assertIn("Nothing new today", html_body)

    def test_seen_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "seen.json"
            self.assertEqual(cli.load_seen(path), set())
            cli.save_seen(path, {"b", "a"})
            self.assertEqual(json.loads(path.read_text()), ["a", "b"])
            self.assertEqual(cli.load_seen(path), {"a", "b"})


if __name__ == "__main__":
    unittest.main()
