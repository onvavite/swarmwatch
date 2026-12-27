"""Unit tests for scripts/synthetic_check.py (mocked fetch, no network)."""

import importlib.util
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "synthetic_check.py"
spec = importlib.util.spec_from_file_location("synthetic_check", SCRIPT)
synthetic_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(synthetic_check)


def scripted_fetch(outcomes):
    """Return a fetch_fn replaying outcomes: (status, location) or an exception."""
    calls = []

    def fetch(url):
        calls.append(url)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    return fetch, calls


class CheckTest(unittest.TestCase):
    def run_check(self, outcomes, expect=302):
        fetch, calls = scripted_fetch(outcomes)
        sleeps = []
        lines = []
        ok = synthetic_check.check(
            "gateway", "https://example.invalid/", expect,
            fetch_fn=fetch, sleep_fn=sleeps.append, out=lines.append,
        )
        return ok, calls, sleeps, lines

    def test_pass_first_attempt(self):
        ok, calls, sleeps, lines = self.run_check([(302, "/login")])
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1)
        self.assertEqual(sleeps, [])
        self.assertIn("[PASS]", lines[-1])

    def test_cooldown_then_pass(self):
        ok, calls, sleeps, lines = self.run_check(
            [(409, ""), (409, ""), (302, "/login?next=/")]
        )
        self.assertTrue(ok)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [1, 3])
        self.assertIn("409 (cooldown)", lines[0])
        self.assertIn("[PASS]", lines[-1])

    def test_cooldown_never_passes(self):
        ok, calls, sleeps, lines = self.run_check([(409, "")] * 3)
        self.assertFalse(ok)
        self.assertEqual(len(calls), 3)
        self.assertIn("409 (cooldown)", lines[-1])
        self.assertIn("[FAIL]", lines[-1])

    def test_5xx_then_pass(self):
        ok, calls, sleeps, lines = self.run_check([(502, ""), (302, "/login")])
        self.assertTrue(ok)
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps, [1])

    def test_network_errors_fail_cleanly_without_traceback(self):
        ok, calls, sleeps, lines = self.run_check(
            [ConnectionResetError("reset by peer")] * 3
        )
        self.assertFalse(ok)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [1, 3])
        self.assertIn("network error", lines[-1])
        self.assertIn("[FAIL]", lines[-1])

    def test_network_error_then_pass(self):
        ok, calls, sleeps, lines = self.run_check(
            [TimeoutError("timed out"), (302, "/login")]
        )
        self.assertTrue(ok)
        self.assertEqual(len(calls), 2)

    def test_200_without_login_redirect_fails_without_retry(self):
        # The dashboard regression: HTTP 200, no Location. The assertion
        # must stay strict and must not be retried away.
        ok, calls, sleeps, lines = self.run_check([(200, "")])
        self.assertFalse(ok)
        self.assertEqual(len(calls), 1)
        self.assertEqual(sleeps, [])
        self.assertIn("[FAIL]", lines[-1])

    def test_redirect_elsewhere_fails_without_retry(self):
        ok, calls, sleeps, lines = self.run_check([(302, "/home")])
        self.assertFalse(ok)
        self.assertEqual(len(calls), 1)

    def test_dashboard_200_with_marker_passes(self):
        fetch, calls = scripted_fetch([(200, "", "<title>Hermes</title>")])
        lines = []
        ok = synthetic_check.check(
            "dashboard", "https://example.invalid/", 200,
            marker="<title>Hermes</title>",
            fetch_fn=fetch, sleep_fn=lambda s: None, out=lines.append,
        )
        self.assertTrue(ok)
        self.assertIn("[PASS]", lines[-1])

    def test_dashboard_bare_200_without_marker_fails(self):
        fetch, calls = scripted_fetch([(200, "", "<title>Other</title>")])
        lines = []
        ok = synthetic_check.check(
            "dashboard", "https://example.invalid/", 200,
            marker="<title>Hermes</title>",
            fetch_fn=fetch, sleep_fn=lambda s: None, out=lines.append,
        )
        self.assertFalse(ok)
        self.assertEqual(len(calls), 1)
        self.assertIn("[FAIL]", lines[-1])

    def test_expect_200_mode_unchanged(self):
        ok, calls, sleeps, lines = self.run_check([(302, "/login")], expect=200)
        self.assertFalse(ok)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
