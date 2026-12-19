from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
class BetaPromptFreeze(unittest.TestCase):
 def test_menu_hides_custom_glyph_selector(self):
  s=(ROOT/"source/totk-pc-recomp-0.5.1/runtime/ui/menu.cpp").read_text(encoding="utf-8")
  self.assertNotIn('opt_choice_list("TOTK_PROMPTS"',s)
  self.assertNotIn("prompts_note(",s)
  self.assertIn('opt_choice_list("TOTK_PAD_LAYOUT"',s)
 def test_runtime_ignores_legacy_prompt_choice(self):
  s=(ROOT/"source/totk-pc-recomp-0.5.1/runtime/romfs.c").read_text(encoding="utf-8")
  self.assertIn("experimental overlays disabled; using original Nintendo symbols",s)
  self.assertIn("int pick = PROMPTS_NINTENDO;",s)
 def test_prepare_does_not_generate_prompt_packages(self):
  s=(ROOT/"installer/xr_steps.py").read_text(encoding="utf-8")
  self.assertNotIn("prepare_snowdrop_prompts.py",s)
  self.assertNotIn("astcenc-avx2.exe",s)
if __name__=="__main__": unittest.main()
