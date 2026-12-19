from __future__ import annotations

import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from installer.build_launcher import build
from installer.local_icon import SIZES, valid_icon

ROOT = Path(__file__).resolve().parents[1]


def icon_resource_counts(tool: Path, executable: Path) -> tuple[int, int]:
    output = subprocess.run([str(tool), '--coff-resources', str(executable)],
                            capture_output=True, text=True, check=True).stdout
    icon_start = output.index('Type: ICON (ID 3)')
    group_start = output.index('Type: GROUP_ICON (ID 14)', icon_start)
    group_end = output.find('\n  Type: ', group_start + 1)
    icon_block = output[icon_start:group_start]
    group_block = output[group_start:group_end if group_end >= 0 else None]
    return (len(re.findall(r'Name: \(ID ', icon_block)),
            len(re.findall(r'Name: \(ID ', group_block)))


class IconPipelineTests(unittest.TestCase):
    def test_without_local_icon_installs_updated_fallback(self):
        fallback = ROOT / 'bundle/bin/xrabbids-game-launcher.exe'
        tool = ROOT / 'bundle/llvm/bin/llvm-readobj.exe'
        setup = ROOT / 'XRabbids-0.1.0-Setup.exe'
        with tempfile.TemporaryDirectory() as tmp:
            install = Path(tmp)
            launcher = install / 'XRabbids.exe'
            self.assertEqual(build(ROOT, install, launcher, fallback)['icon'], 'project-fallback')
            self.assertEqual(icon_resource_counts(tool, launcher), (len(SIZES), 1))
            def icon_data(exe):
                output = subprocess.check_output([str(tool), '--coff-resources', str(exe)], text=True)
                return re.findall(r'\b[0-9A-F]{5}: (.*?)\s*\|', output.split('Type: GROUP_ICON')[0])
            expected = icon_data(setup)
            self.assertTrue(expected)
            self.assertEqual(icon_data(launcher), expected)

    def test_setup_icon_has_canonical_small_to_large_frames(self):
        icon = ROOT / 'assets' / 'xrabbids-setup.ico'
        self.assertTrue(valid_icon(icon))
        data = icon.read_bytes()
        _, kind, count = struct.unpack_from('<HHH', data)
        self.assertEqual((kind, count), (1, len(SIZES)))
        rows = [struct.unpack_from('<BBBBHHII', data, 6 + 16 * i) for i in range(count)]
        sizes = tuple(256 if row[0] == 0 else row[0] for row in rows)
        self.assertEqual(sizes, SIZES)
        for frame_size, row in zip(sizes, rows):
            size, offset = row[6], row[7]
            if frame_size == 256:
                self.assertEqual(data[offset:offset + 8], b'\x89PNG\r\n\x1a\n')
            else:
                self.assertEqual(struct.unpack_from('<IiiHH', data, offset),
                                 (40, frame_size, frame_size * 2, 1, 32))
            self.assertGreater(size, 8)
        tool = ROOT / 'bundle' / 'llvm' / 'bin' / 'llvm-readobj.exe'
        setup = ROOT / 'XRabbids-0.1.0-Setup.exe'
        self.assertEqual(icon_resource_counts(tool, setup), (len(SIZES), 1))

    def test_installed_launcher_embeds_local_multisize_icon(self):
        tool = ROOT / 'bundle' / 'llvm' / 'bin' / 'llvm-readobj.exe'
        fallback = ROOT / 'assets' / 'xrabbids-game.ico'
        local_icon = ROOT / 'assets' / 'xrabbids-setup.ico'
        self.assertTrue(tool.is_file())
        with tempfile.TemporaryDirectory(prefix='xr-icon-pipeline-') as temp:
            root = Path(temp)
            install = root / 'install'
            (install / 'user-assets').mkdir(parents=True)
            shutil.copy2(local_icon, install / 'user-assets' / 'game-icon.ico')
            executable = root / 'XRabbids.exe'
            result = build(ROOT, install, executable, fallback)
            self.assertEqual(result['icon'], 'control-nca')
            self.assertEqual(icon_resource_counts(tool, executable), (len(SIZES), 1))


if __name__ == '__main__':
    unittest.main()
