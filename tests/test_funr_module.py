from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import funr_module as helper


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(helper.os, 'geteuid', return_value=1000))
        self.enterContext(patch.object(helper.os, 'uname')).return_value.release = '7.test'
        self.enterContext(patch.object(Path, 'is_dir', return_value=True))
        self.dmi = self.enterContext(patch.object(Path, 'read_text', side_effect=helper.DMI.values()))
        self.magic = self.enterContext(patch.object(helper, 'vermagic', return_value='7.test SMP'))
        self.run = self.enterContext(patch.object(subprocess, 'run'))

    def test_check_only_builds(self):
        helper.prepare()
        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.args[0][0], '/usr/bin/make')

    def test_wrong_dmi(self):
        self.dmi.side_effect = ['other']
        with self.assertRaises(RuntimeError):
            helper.prepare(load=True)
        self.run.assert_not_called()

    def test_wrong_flags(self):
        self.magic.side_effect = ['7.test SMP', '7.test SMP preempt']
        with self.assertRaises(RuntimeError):
            helper.prepare(load=True)
        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.args[0][0], '/usr/bin/make')

    def test_load_only_fresh_build(self):
        helper.prepare(load=True)
        build, load = self.run.call_args_list
        directory = Path(build.args[0][3].removeprefix('M='))
        self.assertEqual(load.args[0], ['/usr/bin/pkexec', '/usr/bin/insmod',
                                        directory / 'tm2121-funr.ko'])
        self.assertFalse(directory.exists())
