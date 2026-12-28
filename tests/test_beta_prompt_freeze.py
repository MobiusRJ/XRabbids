from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PromptOverlayReleaseContract(unittest.TestCase):
    def test_menu_exposes_visual_style_and_physical_layout_independently(self):
        menu = (ROOT / 'source/totk-pc-recomp-0.5.1/runtime/ui/menu.cpp').read_text(encoding='utf-8')
        self.assertIn('opt_choice_list("TOTK_PROMPTS"', menu)
        self.assertIn('opt_choice_list("TOTK_PAD_LAYOUT"', menu)

    def test_runtime_selects_prompt_style_and_layout_separately(self):
        runtime = (ROOT / 'source/totk-pc-recomp-0.5.1/runtime/romfs.c').read_text(encoding='utf-8')
        self.assertIn('input_prompts_pick(cfg_get("TOTK_PROMPTS"), layout)', runtime)
        self.assertIn('input_prompts_folder(pick, layout)', runtime)

    def test_installer_generates_local_prompt_packages(self):
        setup = (ROOT / 'installer/xr_steps.py').read_text(encoding='utf-8')
        self.assertIn('prepare_xrabbids_prompts.py', setup)
        self.assertIn('astcenc-avx2.exe', setup)
        self.assertIn('len(prompt_summary)!=4', setup)


if __name__ == '__main__':
    unittest.main()
