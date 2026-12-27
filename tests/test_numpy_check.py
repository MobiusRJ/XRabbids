import subprocess
import sys
import unittest
from unittest import mock

from installer import xr_steps


class NumpyCheck(unittest.TestCase):
    def result(self, code, stderr=''):
        done = subprocess.CompletedProcess([], code, stdout='', stderr=stderr)
        return mock.patch.object(xr_steps.subprocess, 'run', return_value=done)

    def test_a_numpy_that_loads_passes(self):
        with self.result(0):
            xr_steps.check_numpy()

    def test_proton_10_is_named_with_the_reason(self):
        stderr = 'fsync: up and running.\nwine: Call from 0 to unimplemented function ucrtbase.dll.crealf, aborting\n'
        with self.result(3, stderr), self.assertRaises(RuntimeError) as failed:
            xr_steps.check_numpy()
        self.assertIn('Proton 11', str(failed.exception))
        self.assertIn('ucrtbase.dll.crealf', str(failed.exception))

    def test_a_silent_end_still_fails(self):
        with self.result(5), self.assertRaises(RuntimeError) as failed:
            xr_steps.check_numpy()
        self.assertIn('code 5', str(failed.exception))

    def test_the_child_really_runs(self):
        with mock.patch.object(xr_steps.subprocess, 'run', wraps=subprocess.run) as run:
            try:
                xr_steps.check_numpy(sys.executable)
            except RuntimeError as error:
                self.assertIn('numpy', str(error))
        run.assert_called_once()


if __name__ == '__main__':
    unittest.main()
