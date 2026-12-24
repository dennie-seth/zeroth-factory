import json
from pathlib import Path
import unittest

from examples.lantern.play import Game, parse

STARTER = Path(__file__).resolve().parents[1] / "examples/lantern/starter.json"


class LanternTests(unittest.TestCase):
    def test_locked_starter(self):
        game = Game(parse(STARTER.read_bytes()))
        for _ in range(9):
            game.step("Right")
        self.assertEqual(game.pos, (6, 2))
        game.step("r")
        self.assertEqual(game.pos, (1, 2))

    def test_invalid_data(self):
        starter = json.loads(STARTER.read_bytes())
        for patch in [
            {"script": "ignored"}, {"events": [[1, 1, "absent"]]},
            {"events": [[1, 1, "a"], [1, 1, "a"]]}, {"events": [[0, 0]]},
            {"markers": [[True, 1]]}, {"walls": [[9, 0]]}, {"walls": [[0, -1]]},
            {"finished": 1}, {"markers": "none"}, {"walls": [[1, 1, "a"]]},
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                parse(json.dumps({"initial": "a", "rooms": {"a": starter["rooms"]["a"] | patch}}))
        for raw in [
            b'{"initial":"a","initial":"a","rooms":{}}',
            b" " * 4097, b"null", b"[]", b"bad",
            json.dumps(starter | {"program": "no"}), json.dumps(starter | {"initial": "b"}),
            json.dumps({"initial": "a", "rooms": dict.fromkeys("abcdefg", starter["rooms"]["a"])}),
            STARTER.read_bytes().replace(b'"finished":false', b'"finished":true,"finished":false'),
        ]:
            with self.subTest(raw=str(raw)[:80]), self.assertRaises(ValueError):
                parse(raw)

class ReplayTests(unittest.TestCase):
    def test_no_untrusted_execution(self):
        import tempfile
        import zipfile
        from hashlib import sha256
        from examples.lantern.replay import replay

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "demo.zip"
            engine = STARTER.with_name("play.py").read_bytes()
            for change in ("starter", "code", "large", "extra"):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("README.txt", "")
                    z.writestr("LICENSE", "")
                    z.writestr("play.py", b"raise RuntimeError" if change == "code" else engine)
                    z.writestr("rules.json", b" " * 65537 if change == "large" else STARTER.read_bytes())
                    if change == "extra":
                        z.writestr("../extra", "")
                with self.assertRaisesRegex(ValueError, "digest"):
                    replay(path, "0"*64)
                pin = sha256(path.read_bytes()).hexdigest()
                if change == "starter":
                    self.assertFalse(replay(path, pin)["ok"])
                else:
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        replay(path, pin)
