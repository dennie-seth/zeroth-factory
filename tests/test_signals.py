"""Provider mapping checks on synthetic records. No provider output from a real account is stored here."""
import unittest

from zeroth import signals

AT = 1_800_000_000


def event(status="allowed", window="five_hour", reset=AT + 100, ms=AT * 1000 + 5, **kw):
    return {"type": "rate_limit_event", "receivedAtMs": ms,
            "rate_limit_info": {"status": status, "rateLimitType": window, "resetsAt": reset, **kw}}


class ResetTests(unittest.TestCase):
    def test_reset_must_fit_the_reported_window(self):
        for index, (window, minutes) in enumerate((("five_hour", 300), ("seven_day", 10080))):
            for delta, expected in ((0, "unknown"), (minutes * 60, "available"), (minutes * 60 + 1, "unknown")):
                with self.subTest(window=window, delta=delta):
                    reset = AT + delta
                    line = {"rate_limits": {window: {"used_percentage": 5, "resets_at": reset}}}
                    row = {"usedPercent": 5, "windowDurationMins": minutes, "resetsAt": reset}
                    limits = {"ordinaryUsageAllowed": True, "rateLimits": {"primary": row}}
                    for reading in (signals.claude_event(event(window=window, reset=reset)),
                                    signals.claude_statusline(line, AT)[index],
                                    signals.codex_limits(limits, AT)[index]):
                        self.assertEqual(reading["status"], expected)
                        self.assertEqual(reading["reset_at"], reset if expected == "available" else None)

    def test_overage_blocks_even_with_impossible_reset(self):
        reading = signals.claude_event(event(isUsingOverage=True, reset=AT + 86400))
        self.assertEqual(reading["status"], "exhausted")
        self.assertIsNone(reading["reset_at"])


class ClaudeTests(unittest.TestCase):
    def test_events(self):
        got = lambda **kw: signals.claude_event(event(**kw))  # noqa: E731
        self.assertEqual(got(), {"window": "five_hour", "status": "available", "observed_at": AT, "reset_at": AT + 100})
        self.assertEqual(got(status="allowed_warning")["status"], "low")
        self.assertEqual(got(status="rejected")["status"], "exhausted")
        self.assertEqual(got(status="new-status")["status"], "unknown")
        self.assertEqual(got(reset=AT)["status"], "unknown")
        self.assertEqual(got(status="rejected", reset=AT)["reset_at"], None)
        # Overage telemetry on a healthy request is not a refusal. Using overage is.
        self.assertEqual(got(overageStatus="rejected", isUsingOverage=False)["status"], "available")
        self.assertEqual(got(isUsingOverage=True)["status"], "exhausted")
        self.assertEqual(got(isUsingOverage="yes")["status"], "unknown")
        for bad in (None, {}, event(window="other"), event(ms=None), event(ms=True), {**event(), "type": "assistant"},
                    {**event(), "rate_limit_info": []}):
            self.assertIsNone(signals.claude_event(bad))

    def test_malformed_event_cannot_confirm_capacity(self):
        for value in (0, 0.0, 1, "false", [], {}):
            with self.subTest(value=value):
                self.assertEqual(signals.claude_event(event(isUsingOverage=value))["status"], "unknown")
                self.assertEqual(signals.claude_event(event(status=value))["status"], "unknown")
        self.assertEqual(signals.claude_event(event(isUsingOverage=None))["status"], "available")

    def test_status_line(self):
        def got(five, seven=None):
            rows = signals.claude_statusline({"rate_limits": {"five_hour": five, "seven_day": seven}}, AT)
            return [r["status"] for r in rows]
        row = lambda p, r=AT + 9: {"used_percentage": p, "resets_at": r}  # noqa: E731
        self.assertEqual(got(row(79.9), row(80)), ["available", "low"])
        self.assertEqual(got(row(100), None), ["exhausted", "unknown"])
        self.assertEqual(got(row(5, AT), row(None)), ["unknown", "unknown"])
        self.assertEqual(got(row(True), row(float("nan"))), ["unknown", "unknown"])
        self.assertEqual([r["status"] for r in signals.claude_statusline({}, AT)], ["unknown"] * 2)

    def test_login_must_be_the_expected_subscription(self):
        good = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max",
                "email": "someone@example.invalid"}
        got = lambda **kw: signals.claude_auth({**good, **kw}, AT)  # noqa: E731
        self.assertEqual(got(), {"status": "ok", "observed_at": AT, "expires_at": None})
        for change in ({"authMethod": "api_key"}, {"authMethod": "oauth_token"}, {"apiProvider": "bedrock"},
                       {"subscriptionType": "pro"}, {"subscriptionType": None}):
            self.assertEqual(got(**change)["status"], "refused")
        self.assertEqual(got(loggedIn=False)["status"], "expired")
        self.assertEqual(got(loggedIn="true")["status"], "unknown")
        self.assertEqual(got(loginExpiresAt="2027-01-15T08:00:10.000Z"),
                         {"status": "ok", "observed_at": AT, "expires_at": AT + 10})
        self.assertEqual(got(loginExpiresAt="2027-01-15T08:00:00.000Z")["status"], "expired")
        for bad in ("soon", 5, "2027-01-15T08:00:10"):
            self.assertEqual(got(loginExpiresAt=bad)["status"], "unknown")


class CodexTests(unittest.TestCase):
    def limits(self, allowed=True, five=10, seven=20, **snap):
        row = lambda p, m: {"usedPercent": p, "windowDurationMins": m, "resetsAt": AT + 50}  # noqa: E731
        return [r["status"] for r in signals.codex_limits({"ordinaryUsageAllowed": allowed, "rateLimits": {
            "primary": row(seven, 10080), "secondary": row(five, 300), **snap}}, AT)]

    def test_limits(self):
        self.assertEqual(self.limits(), ["available", "available"])
        self.assertEqual(self.limits(five=85, seven=100), ["low", "exhausted"])
        self.assertEqual(self.limits(allowed=None), ["unknown", "unknown"])  # low percentages do not prove recovery
        self.assertEqual(self.limits(allowed=False, five=100), ["exhausted", "unknown"])
        self.assertEqual(self.limits(rateLimitReachedType="x"), ["unknown", "unknown"])
        self.assertEqual(self.limits(spendControlReached=True), ["unknown", "unknown"])
        self.assertEqual(self.limits(primary=None), ["available", "unknown"])
        twice = {"usedPercent": 1, "windowDurationMins": 300, "resetsAt": AT + 50}
        self.assertEqual(self.limits(primary=twice), ["unknown", "unknown"])
        self.assertEqual([r["status"] for r in signals.codex_limits(None, AT)], ["unknown"] * 2)

    def test_spending_flags_and_window_lengths_require_exact_types(self):
        self.assertEqual(self.limits(spendControlReached=False), ["available", "available"])
        for value in (0, 1, "true", "false", None, [], {}):
            with self.subTest(value=value):
                self.assertEqual(self.limits(spendControlReached=value), ["unknown", "unknown"])
                self.assertEqual(self.limits(five=100, spendControlReached=value), ["exhausted", "unknown"])
        for duration in (10080.0, "10080", [], {}):
            row = {"usedPercent": 5, "windowDurationMins": duration, "resetsAt": AT + 50}
            self.assertEqual(self.limits(primary=row), ["available", "unknown"])

    def test_login(self):
        got = lambda a: signals.codex_auth({"account": a}, AT)["status"]  # noqa: E731
        self.assertEqual(got({"type": "chatgpt", "planType": "pro", "email": None}), "ok")
        self.assertEqual([got({"type": "apiKey"}), got({"type": "chatgpt", "planType": "free"}), got(None)],
                         ["refused", "refused", "expired"])
        self.assertEqual(signals.codex_auth({}, AT)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
