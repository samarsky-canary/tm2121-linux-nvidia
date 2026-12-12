"""Offline tests only. Never invoke main(), real tracefs, systemd or FUNR."""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("observe", Path(__file__).with_name("observe.py"))
obs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(obs)


class ObserverTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.session = self.root / "current"
        self.instance = self.root / "instances/tm2121_fake"
        self.instance.parent.mkdir()
        self.enterContext(patch.object(obs, "TRACE", self.root))
        self.enterContext(patch.object(obs, "check_platform"))
        self.enterContext(patch.object(obs, "sample", side_effect=self.point))
        self.enterContext(patch.object(obs.time, "sleep"))
        self.enterContext(patch("builtins.print"))
        self.mode = "0x01"

    def point(self, stage, boot):
        return dict(stnm=self.mode, ac="1", mite="0x01", stage=stage, boot_id=boot)

    def fake_instance(self):
        self.instance.mkdir()
        self.session.mkdir()
        (self.instance / "tracing_on").write_text("1")
        (self.instance / "trace_clock").write_text("[boot]")
        (self.instance / "trace").write_text("tm21_read: control")
        (self.root / "kprobe_profile").write_text("tm21_read 1 0\nother 1 0\n")
        stats = self.instance / "per_cpu/cpu0"
        stats.mkdir(parents=True)
        (stats / "stats").write_text("overrun: 0")
        for name in obs.PROBES:
            path = self.instance / "events" / self.instance.name / name
            path.mkdir(parents=True)
            (path / "enable").write_text("1")
            if name in obs.FILTERS:
                (path / "filter").write_text(obs.FILTERS[name])

    def test_existing_instance_untouched(self):
        self.instance.mkdir()
        with self.assertRaises(FileExistsError):
            obs.begin(self.instance, self.session, "fake")
        self.assertTrue(self.instance.is_dir())
        self.assertFalse((self.root / "kprobe_events").exists())

    def test_registration_failure(self):
        with patch.object(obs, "probe", side_effect=[None, OSError("probe"), None]) as calls, \
                patch.object(obs, "cleanup") as cleanup, self.assertRaises(OSError):
            obs.begin(self.instance, self.session, "fake")
        self.assertEqual(calls.call_count, 2)
        cleanup.assert_called_once_with(self.instance, ["tm21_req"])

    def test_ready_and_end(self):
        self.fake_instance()
        obs.record(self.instance, self.session, "ready", "fake")
        self.assertTrue((self.session / "settling.json").exists())
        self.assertEqual(obs.read(self.instance / "tracing_on"), "1")
        self.mode = "0x03"
        obs.record(self.instance, self.session, "end", "fake")
        self.assertEqual(obs.read(self.instance / "tracing_on"), "0")
        self.assertEqual(json.loads(obs.read(self.session / "end.json"))["stnm"], "0x03")
        self.assertEqual(json.loads(obs.read(self.session / "end.stats"))["hits"], ["tm21_read 1 0"])

    def test_reject_turbo(self):
        self.fake_instance()
        self.mode = "0x03"
        with self.assertRaises(RuntimeError):
            obs.record(self.instance, self.session, "ready", "fake")
        self.assertFalse((self.session / "ready.json").exists())

    def test_no_read_control(self):
        self.fake_instance()
        (self.instance / "trace").write_text("")
        with self.assertRaises(RuntimeError):
            obs.record(self.instance, self.session, "begin", "fake")


if __name__ == "__main__":
    unittest.main(verbosity=2)
