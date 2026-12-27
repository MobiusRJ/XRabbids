import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "reference-tools"))

import prepare_xrabbids_prompts as prompts
from prompt_typography_masks import prompt_typography_mask


def bbox(mask, width, height):
    points = [(i % width, i // width) for i, value in enumerate(mask) if value]
    if not points:
        raise AssertionError("label mask is empty")
    return (
        min(x for x, _ in points), min(y for _, y in points),
        max(x for x, _ in points), max(y for _, y in points),
    )


class ShoulderTriggerTypographyTests(unittest.TestCase):
    def test_reference_masks_have_antialiased_labels_for_both_platforms(self):
        for text in ("LB", "RB", "LT", "RT", "L1", "R1", "L2", "R2"):
            with self.subTest(text=text):
                width, height, mask = prompt_typography_mask(text)
                self.assertGreater(width, 60)
                self.assertGreater(height, 40)
                self.assertEqual(len(mask), width * height)
                self.assertTrue(any(0 < value < 255 for value in mask))

    def test_vertical_fit_is_applied_only_to_bumpers_and_triggers(self):
        fitted = (1.0, 1.35)
        for name in (
            "ui-button_l.dds", "ui-button_r.dds", "ui-button_zl.dds", "ui-button_zr.dds",
            "ui-button_l-disabled.dds", "ui-button_r-disabled.dds",
            "ui-button_zl-disabled.dds", "ui-button_zr-disabled.dds",
        ):
            with self.subTest(name=name):
                self.assertEqual(prompts.shoulder_trigger_label_scales(name), fitted)
        for name in ("ui-button_a.dds", "ui-button_b.dds", "ui-button_plusbutton.dds"):
            with self.subTest(name=name):
                self.assertEqual(prompts.shoulder_trigger_label_scales(name), (1.0, 1.0))

    def test_label_resize_is_centered_and_keeps_the_reference_width(self):
        for text in ("LB", "RB", "LT", "RT", "L1", "R1", "L2", "R2"):
            with self.subTest(text=text):
                source_w, source_h, _ = prompt_typography_mask(text)
                fitted = bbox(prompts.fitted_prompt_typography_mask(128, 128, text), 128, 128)
                fitted_w = fitted[2] - fitted[0] + 1
                fitted_h = fitted[3] - fitted[1] + 1
                self.assertEqual(fitted_w, source_w)
                self.assertEqual(fitted_h, round(source_h * 1.35))
                self.assertLessEqual(abs((fitted[0] + fitted[2]) - 127), 1)
                self.assertLessEqual(abs((fitted[1] + fitted[3]) - 127), 1)

    def test_existing_white_contour_is_not_selected_or_changed(self):
        width = height = 128
        background = (0, 177, 235, 255)
        white = (255, 255, 255, 255)
        rows = [bytearray(bytes(background) * width) for _ in range(height)]
        for y in range(16, 112):
            rows[y][16 * 4:20 * 4] = bytes(white) * 4
            rows[y][108 * 4:112 * 4] = bytes(white) * 4
        for x in range(16, 112):
            rows[16][x * 4:x * 4 + 4] = bytes(white)
            rows[108][x * 4:x * 4 + 4] = bytes(white)
        for y in range(42, 82):
            rows[y][48 * 4:56 * 4] = bytes(white) * 8
        rows[74][48 * 4:80 * 4] = bytes(white) * 32
        source = prompts.png_write(width, height, rows)

        bg, old_glyph = prompts.original_prompt_glyph_pixels(rows, width, height)
        self.assertEqual(bg, background)
        self.assertTrue(old_glyph)
        self.assertTrue(all(16 < x < 112 and 16 < y < 108 for x, y, _ in old_glyph))

        result = prompts.png_read(
            prompts.paint_icon(
                source, "LB", use_prompt_typography=True,
                preserve_prompt_outline=True,
            )
        )[2]
        for y in range(16, 112):
            for x in range(16, 20):
                self.assertEqual(result[y][x * 4:x * 4 + 4], bytes(white))
            for x in range(108, 112):
                self.assertEqual(result[y][x * 4:x * 4 + 4], bytes(white))
        for x in range(16, 112):
            self.assertEqual(result[16][x * 4:x * 4 + 4], bytes(white))
            self.assertEqual(result[108][x * 4:x * 4 + 4], bytes(white))


if __name__ == "__main__":
    unittest.main()
