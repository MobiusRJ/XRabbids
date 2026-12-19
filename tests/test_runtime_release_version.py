import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT/'source'/'totk-pc-recomp-0.5.1'/'tools'
sys.path.insert(0, str(TOOLS))
import build_game


class RuntimeReleaseVersion(unittest.TestCase):
    def test_generated_menu_version_uses_release_version(self):
        generated = build_game.module_glue(
            [], [], {}, {'exefs': Path('exefs'), 'romfs': Path('romfs'), 'profile': Path('profile')},
            'kingdom_battle', port_version_value=(ROOT/'VERSION').read_text(encoding='utf-8-sig').strip())
        version = (ROOT/'VERSION').read_text(encoding='utf-8-sig').strip()
        self.assertIn(f'const char rt_port_version[] = "{version}";', generated)
        self.assertNotIn('const char rt_port_version[] = "0.1.0-alpha.3";', generated)


if __name__ == '__main__':
    unittest.main()
