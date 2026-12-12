"""Offline check of the installed TuneD loader and ACPI plugin. No daemon or sysfs."""
import configparser
import logging
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tuned import consts
from tuned.plugins.plugin_acpi import ACPIPlugin
from tuned.profiles import Factory, Loader, Locator, Merger


VENDOR = "/usr/lib/tuned/profiles"
OVERLAY = str(Path(__file__).resolve().parent / "profiles")
EXPECTED = {"balanced": "balanced", "balanced-battery": "balanced",
            "powersave": "low-power", "throughput-performance": "performance"}


class StaticVariables:
    # Do not evaluate any TuneD functions from local configuration.
    def expand(self, value):
        return value

    def add_from_cfg(self, values):
        pass


def load(name, overlay):
    dirs = [VENDOR, OVERLAY] if overlay else [VENDOR]
    return Loader(Locator(dirs), Factory(), Merger(), {}, StaticVariables()).load([name])


def configuration(profile):
    return (profile.options, profile.variables, [
        (name, {key: getattr(unit, key) for key in unit.__slots__})
        for name, unit in profile.units.items()
    ])


def simulate(options, rollback, original="balanced"):
    # No real commands, storage, paths, scripts, devices or profile switching.
    memory = {}
    storage = SimpleNamespace(set=memory.__setitem__, get=memory.get, unset=memory.pop)
    factory = SimpleNamespace(create=lambda name: storage)
    io = Mock(spec=["read_file", "write_to_file"])
    io.read_file.side_effect = {"mock/profile": original,
                                "mock/choices": "low-power balanced balanced-performance performance"}.__getitem__
    with patch("tuned.plugins.base.commands", return_value=io), \
            patch.object(ACPIPlugin, "_platform_profile_path", staticmethod(lambda: "mock/profile")), \
            patch.object(ACPIPlugin, "_platform_profile_choices_path", staticmethod(lambda: "mock/choices")), \
            patch("tuned.plugins.plugin_acpi.os.path.isfile", return_value=True):
        plugin = ACPIPlugin(None, factory, None, None, None, None, {}, StaticVariables())
        instance = SimpleNamespace(name="acpi", active=True, has_static_tuning=True,
                                   has_dynamic_tuning=False, assigned_devices=set(),
                                   processed_devices=set(), script_pre=None, script_post=None,
                                   options=plugin._get_effective_options(options))
        plugin.instance_apply_tuning(instance)
        applied = io.write_to_file.call_count
        plugin.instance_unapply_tuning(instance, rollback)
        return applied, [call.args for call in io.write_to_file.call_args_list], io.read_file.call_count


class TuneDTest(unittest.TestCase):
    def test_ppd_coverage(self):
        config = configparser.ConfigParser()
        config.read("/etc/tuned/ppd.conf")
        self.assertEqual(set(config["profiles"].values()) | set(config["battery"].values()),
                         set(EXPECTED))

    def test_only_profile_removed(self):
        for name in EXPECTED:
            with self.subTest(profile=name):
                normal, isolated = load(name, False), load(name, True)
                self.assertIn("platform_profile", normal.units["acpi"].options)
                del normal.units["acpi"].options["platform_profile"]
                self.assertEqual(configuration(normal), configuration(isolated))

    def test_apply_and_unapply(self):
        for name, target in EXPECTED.items():
            for rollback in (consts.ROLLBACK_SOFT, consts.ROLLBACK_FULL):
                with self.subTest(profile=name, rollback=rollback):
                    normal = load(name, False).units["acpi"].options
                    isolated = load(name, True).units["acpi"].options
                    self.assertEqual(simulate(normal, rollback),
                                     (1, [("mock/profile", target), ("mock/profile", "balanced")], 3))
                    self.assertEqual(simulate(isolated, rollback), (0, [], 0))

    def test_rollback_uses_original_get(self):
        normal = load("balanced", False).units["acpi"].options
        self.assertEqual(simulate(normal, consts.ROLLBACK_SOFT, "low-power")[1],
                         [("mock/profile", "balanced"), ("mock/profile", "low-power")])


if __name__ == "__main__":
    logging.disable(logging.INFO)
    unittest.main(verbosity=2)
