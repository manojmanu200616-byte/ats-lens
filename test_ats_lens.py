"""Verification tests for ATS Lens engine, Auth, Unstop discovery, and Flask API."""

import io
import tempfile
import unittest
from pathlib import Path

import app as app_module
from ats_engine import analyze_resume
from auth_db import AuthStore


class TestAtsLens(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        app_module.auth_store = AuthStore(Path(self.tmpdir.name) / "test.db")
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_strong_vs_risk_resume_scoring_and_improvement(self):
        strong = analyze_resume(app_module.SAMPLES[0]["resume"], app_module.SAMPLES[0]["jd"], app_module.SAMPLES[0]["job_title"])
        risk = analyze_resume(app_module.SAMPLES[2]["resume"], app_module.SAMPLES[2]["jd"], app_module.SAMPLES[2]["job_title"])

        self.assertGreater(strong["overall_score"], 75.0)
        self.assertLess(risk["overall_score"], 55.0)
        self.assertEqual(len(strong["engines"]), 5)
        self.assertGreater(len(risk["keywords"]["hard_missing"]), 2)
        self.assertTrue(risk["parser_simulation"]["buzzwords_found"])
        self.assertGreater(risk["parser_simulation"]["weak_phrase_hits"], 0)
        self.assertIn("jobscan", strong["reverse_engineering_trace"]["equations"])
        self.assertTrue(strong["reverse_engineering_trace"]["bm25_top_terms"])

        # Improvement potential & rewrites
        imp = risk["improvement_potential"]
        self.assertGreater(imp["projected_ceiling"], risk["overall_score"])
        self.assertGreater(imp["total_gain_pts"], 20.0)
        self.assertTrue(imp["lift_ladder"])
        self.assertTrue(imp["bullet_rewrites"])
        self.assertTrue(imp["bullet_rewrites"][0]["after"])

    def test_api_endpoints(self):
        r_root = self.client.get("/")
        self.assertEqual(r_root.status_code, 200)
        self.assertIn(b"ATS Lens", r_root.data)

        r_samples = self.client.get("/api/samples")
        self.assertEqual(r_samples.status_code, 200)
        self.assertEqual(len(r_samples.get_json()["samples"]), 3)

        r_engines = self.client.get("/api/engines")
        self.assertEqual(r_engines.status_code, 200)
        self.assertEqual(len(r_engines.get_json()["engines"]), 5)

        r_analyze = self.client.post("/api/analyze", json={
            "resume_text": app_module.SAMPLES[1]["resume"],
            "jd_text": app_module.SAMPLES[1]["jd"],
            "job_title": app_module.SAMPLES[1]["job_title"],
        })
        self.assertEqual(r_analyze.status_code, 200)
        payload = r_analyze.get_json()
        self.assertIn("overall_score", payload)
        self.assertIn("improvement_potential", payload)
        self.assertIn("recommendations", payload)

    def test_unstop_jobs_and_market_skills(self):
        res = self.client.post("/api/unstop-jobs", json={
            "resume_text": app_module.SAMPLES[0]["resume"],
            "role_query": "Full Stack",
            "opportunity_type": "jobs",
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn(data["feed_mode"], ("live_unstop", "market_benchmark"))
        self.assertTrue(data["jobs"])
        self.assertTrue(data["resume_skills"])
        self.assertIsInstance(data["market_skills_needed"], list)
        self.assertIn("fit_pct", data["jobs"][0])
        self.assertIn("jd_text", data["jobs"][0])

    def test_auth_signup_signin_history_and_signout(self):
        me0 = self.client.get("/api/auth/me").get_json()
        self.assertFalse(me0["authenticated"])

        su = self.client.post("/api/auth/signup", json={
            "name": "Alex Chen",
            "email": "alex@example.com",
            "password": "securepass123",
            "role_focus": "Full-Stack AI",
        })
        self.assertEqual(su.status_code, 200)
        self.assertTrue(su.get_json()["ok"])

        self.client.post("/api/analyze", json={
            "resume_text": app_module.SAMPLES[0]["resume"],
            "jd_text": app_module.SAMPLES[0]["jd"],
            "job_title": app_module.SAMPLES[0]["job_title"],
        })

        me1 = self.client.get("/api/auth/me").get_json()
        self.assertTrue(me1["authenticated"])
        self.assertEqual(me1["user"]["name"], "Alex Chen")
        self.assertEqual(len(me1["history"]), 1)

        so = self.client.post("/api/auth/signout")
        self.assertEqual(so.status_code, 200)
        self.assertFalse(self.client.get("/api/auth/me").get_json()["authenticated"])

        bad = self.client.post("/api/auth/signin", json={"email": "alex@example.com", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)

        si = self.client.post("/api/auth/signin", json={"email": "alex@example.com", "password": "securepass123"})
        self.assertEqual(si.status_code, 200)
        self.assertEqual(len(si.get_json()["history"]), 1)

    def test_url_probe_rejects_localhost_and_bad_schemes(self):
        r1 = self.client.post("/api/inspect-url", json={"url": "http://127.0.0.1:5050"})
        self.assertEqual(r1.status_code, 400)
        self.assertFalse(r1.get_json()["ok"])

        r2 = self.client.post("/api/inspect-url", json={"url": "file:///etc/passwd"})
        self.assertEqual(r2.status_code, 400)
        self.assertFalse(r2.get_json()["ok"])

    def test_extract_file_txt(self):
        data = {"file": (io.BytesIO(b"Jane Doe\nEXPERIENCE\n- Built Python APIs"), "resume.txt")}
        res = self.client.post("/api/extract-file", data=data, content_type="multipart/form-data")
        self.assertEqual(res.status_code, 200)
        self.assertIn("Built Python APIs", res.get_json()["text"])

    def test_mock_interview_designation_resume_flow(self):
        des_res = self.client.get("/api/interview/designations")
        self.assertEqual(des_res.status_code, 200)
        self.assertIn("Backend Systems Engineer", des_res.get_json()["designations"])

        start_res = self.client.post("/api/interview/start", json={
            "resume_text": app_module.SAMPLES[1]["resume"],
            "designation": "Backend Systems Engineer",
            "duration_minutes": 15,
        })
        self.assertEqual(start_res.status_code, 200)
        plan = start_res.get_json()
        self.assertEqual(plan["duration_minutes"], 15)
        self.assertEqual(plan["duration_seconds"], 900)
        self.assertIn("15-minute", plan["questions"][0]["prompt"])

        untimed_res = self.client.post("/api/interview/start", json={
            "resume_text": app_module.SAMPLES[1]["resume"],
            "designation": "Backend Systems Engineer",
            "duration_minutes": 0,
        })
        self.assertEqual(untimed_res.status_code, 200)
        self.assertEqual(untimed_res.get_json()["duration_seconds"], 0)
        self.assertIn("untimed", untimed_res.get_json()["questions"][0]["prompt"])
        self.assertEqual(plan["designation"], "Backend Systems Engineer")
        self.assertGreaterEqual(len(plan["questions"]), 5)
        self.assertIn("overall_score", plan["ats_snapshot"])
        # Verify resume-specific deep-dive references content from resume #1
        self.assertTrue(any("kafka" in q["prompt"].lower() or "streamline" in q["prompt"].lower() or "postgresql" in q["prompt"].lower() or "go" in q["prompt"].lower() for q in plan["questions"]))

        q1 = plan["questions"][0]
        ans_res = self.client.post("/api/interview/answer", json={
            "session_id": plan["session_id"],
            "question_id": q1["id"],
            "answer_text": "I engineered Go and gRPC services on Kafka processing 18k requests per second, reducing p99 latency by 47% and saving $140k annually.",
            "elapsed_sec": 42,
        })
        self.assertEqual(ans_res.status_code, 200)
        ev = ans_res.get_json()
        self.assertGreater(ev["score"], 70.0)
        self.assertTrue(ev["has_metrics"])
        self.assertTrue(ev["ai_reaction"])

        fin_res = self.client.post("/api/interview/finish", json={
            "session_id": plan["session_id"],
            "total_elapsed_sec": 180,
        })
        self.assertEqual(fin_res.status_code, 200)
        summary = fin_res.get_json()
        self.assertEqual(summary["answered_count"], 1)
        self.assertIn("combined_readiness", summary)
        self.assertIn("improvement_plan", summary)
        self.assertIn("dimensions", summary)


if __name__ == "__main__":
    unittest.main()
