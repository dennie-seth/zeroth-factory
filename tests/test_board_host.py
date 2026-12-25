"""Board adapter checks against a disposable loopback server. The real board is never contacted."""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from zeroth import board_host
from zeroth.orchestrate import Store


def row(n, status="done", **kw):
    return {"id": f"T-{n:04}", "status": status, "priority": "P1", "agent": "infra", "depends_on": [],
            "requires_approval": False, **kw}


class Fixture:
    def __init__(self):
        self.now, self.rows, self.active = 1000, [row(1)], False
        self.poller = {"enabled": True, "running": True, "activeRun": False, "intervalMs": 1800000,
                       "lastTickAt": "1970-01-01T00:15:00Z", "nextTickAt": "1970-01-01T00:45:00Z"}

    def clock(self):
        return self.now

    def get(self, name):
        return {"health": {"status": "ok", "activeRuns": self.active}, "rows": self.rows, "poller": self.poller}[name]

    def run(self, on):
        self.active = self.poller["activeRun"] = on

    def report(self, **kw):
        return board_host.report(board_host.sample(self.clock, self.get), self.now, 10**6, **kw)


class ReportTests(unittest.TestCase):
    def test_lane(self):
        f = Fixture()
        self.assertEqual((f.report()["lane"], f.report()["attention"]), ("idle", ["empty-queue"]))
        f.rows = [row(1, "in-progress")]
        self.assertEqual(f.report()["lane"], "unknown")  # card and runner disagree
        f.run(True)
        self.assertEqual(f.report()["lane"], "active")

    def test_eligible_ready_card_reserves_the_lane_while_the_launcher_is_on(self):
        f = Fixture()
        f.rows = [row(1, "ready")]
        self.assertEqual(f.report()["lane"], "active")
        f.poller["enabled"] = False
        self.assertEqual(f.report()["lane"], "idle")
        f.poller["enabled"] = True
        f.rows = [row(1, "ready", requires_approval=True)]
        self.assertEqual(f.report()["lane"], "idle")

    def test_leads_exclude_decisions_and_unmet_dependencies(self):
        f = Fixture()
        f.rows = [row(1, "backlog"), row(2, "backlog", agent="dispatch"), row(3, "backlog", requires_approval=True),
                  row(4, "backlog", depends_on=["T-0001"]), row(5, "backlog", priority="P0")]
        self.assertEqual(f.report()["vet"], ["T-0005", "T-0001"])

    def test_slow_or_broken_snapshots_are_refused(self):
        f = Fixture()
        times = iter([1000, 1031])
        with self.assertRaises(ValueError):
            board_host.sample(lambda: next(times), f.get)
        f.rows = [{"id": "T-0001"}]
        with self.assertRaises(KeyError):
            board_host.sample(f.clock, f.get)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.f = Fixture()
        self.s = Store.create(Path(self.tmp.name) / "o", store="t", owner="o", now=1000, ends_at=10**6)
        self.s.configure(1000, "o", "claude", windows=["five_hour"], auth_age=9999, quota_age=9999)

    def tearDown(self):
        self.s.close()
        self.tmp.cleanup()

    def poll(self, now, get=None):
        self.f.now = now
        return board_host.poll(self.s, self.f.clock, "claude", 10**6, get=get or self.f.get)

    def tick(self):
        return self.s.pulse(self.f.clock, {}, lambda i: True)

    def test_a_finished_board_run_makes_a_tick_due(self):
        self.f.rows = [row(1, "in-progress")]
        self.f.run(True)
        self.poll(1000)
        self.tick()
        self.assertIsNone(self.s.due(1010))
        self.f.rows = [row(1, "review")]
        self.f.run(False)
        self.poll(1010)
        self.assertEqual(self.s.due(1010), "completion")

    def test_invalid_card_status_never_means_idle(self):
        self.assertEqual(self.poll(1000)["lane"], "idle")
        for t, status in enumerate((None, [], {}, False, 0, "", "  "), 1001):
            self.f.rows = [row(1, status)]
            result = self.poll(t)
            self.assertEqual(result["lane"], "unknown")
            self.assertEqual(result["attention"], ["board-unavailable"])

    def test_failure_replaces_the_last_good_state(self):
        self.poll(1000)

        def broken(name):
            raise ConnectionRefusedError
        self.assertEqual(self.poll(1001, broken)["lane"], "unknown")
        self.tick()
        notes = {n["kind"]: n["data"] for n in self.s.notices()}
        self.assertEqual(notes["external-attention"], {"reason": "board-unavailable"})


class LoopbackTests(unittest.TestCase):
    def test_only_fixed_gets_reach_the_server(self):
        f, seen = Fixture(), []
        f.rows = [{**row(1), "body": "private"}]

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                seen.append((self.command, self.path))
                name = {v: k for k, v in board_host.PATHS.items()}[self.path]
                data = json.dumps(f.get(name)).encode()
                self.send_response(302 if self.server.moved else 200)
                self.send_header("Location", "http://192.0.2.1/")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.moved = False
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
            thread.start()
            try:
                get = lambda name: board_host.fetch(name, server.server_port)  # noqa: E731
                shot = board_host.sample(f.clock, get)
                self.assertNotIn("body", shot["rows"][0])
                self.assertEqual(sorted(seen), sorted(("GET", p) for p in board_host.PATHS.values()))
                server.moved = True
                with self.assertRaises(ValueError):
                    get("health")
                with self.assertRaises(ValueError):
                    get("/api/tasks/T-0001/run")
            finally:
                server.shutdown()
                thread.join(10)


if __name__ == "__main__":
    unittest.main()
