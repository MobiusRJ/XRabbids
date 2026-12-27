from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "reference-tools"))
import prepare_xrabbids_prompts as prompts


class PromptOverlayContract(unittest.TestCase):
    def test_moria_has_independent_visual_selector_and_layout(self):
        menu = (ROOT / "source/totk-pc-recomp-0.5.1/runtime/ui/menu.cpp").read_text(encoding="utf-8")
        runtime = (ROOT / "source/totk-pc-recomp-0.5.1/runtime/romfs.c").read_text(encoding="utf-8")
        self.assertIn('opt_choice_list("TOTK_PROMPTS"', menu)
        self.assertIn('opt_choice_list("TOTK_PAD_LAYOUT"', menu)
        self.assertIn("input_prompts_pick(cfg_get(\"TOTK_PROMPTS\"), layout)", runtime)
        self.assertIn("input_prompts_folder(pick, layout)", runtime)

    def test_runtime_validates_packages_and_preserves_modded_sdf(self):
        runtime = (ROOT / "source/totk-pc-recomp-0.5.1/runtime/romfs.c").read_text(encoding="utf-8")
        self.assertIn("overlay_load(folder, 1, 100000)", runtime)
        self.assertIn("xrabbids-sdf-mod", runtime)
        self.assertIn("active SDF mod contents differ", runtime)
        self.assertIn("using the original symbols", runtime)

    def test_prepare_generates_four_local_sdf_variants(self):
        setup = (ROOT / "installer/xr_steps.py").read_text(encoding="utf-8")
        generator = (ROOT / "reference-tools/prepare_xrabbids_prompts.py").read_text(encoding="utf-8")
        self.assertIn("prepare_xrabbids_prompts.py", setup)
        self.assertIn("astcenc-avx2.exe", setup)
        self.assertIn("len(prompt_summary)!=4", setup)
        self.assertIn("c.reporter.log('Prompts %s", setup)
        self.assertNotIn("rep.log('Prompts %s", setup)
        self.assertIn("repack_button_group", generator)
        self.assertIn("fallback_assets", generator)
        shader_block = setup[setup.index("shader_scripts="):setup.index("shader_runtime=")]
        self.assertIn("prepare_xrabbids_prompts.py", shader_block)
        self.assertIn("tracked_files(shaders,shader_scripts)", setup)

    def test_one_resized_translation_sdf_is_used_as_the_authoritative_source(self):
        with tempfile.TemporaryDirectory() as temp:
            translated = Path(temp) / "translated.sdftoc"
            translated.write_bytes(b"translated-table-with-extra-record")
            self.assertEqual(
                prompts.merge_mod_sdf(b"original-table", [("PT-BR", translated)]),
                b"translated-table-with-extra-record",
            )

    def test_different_resized_sdf_mods_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            first, second = Path(temp) / "first.sdf", Path(temp) / "second.sdf"
            first.write_bytes(b"first-resized-table")
            second.write_bytes(b"other-resized-table")
            with self.assertRaisesRegex(ValueError, "refusing an unsafe merge"):
                prompts.merge_mod_sdf(b"original-table", [("first", first), ("second", second)])


if __name__ == "__main__":
    unittest.main()
