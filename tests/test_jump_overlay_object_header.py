from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'source'))
import jump_overlay


def elf64_rel_x86_64_header():
    header = bytearray(20)
    header[:6] = b'\x7fELF\x02\x01'
    header[16:18] = b'\x01\x00'  # ET_REL
    header[18:20] = b'\x3e\x00'  # EM_X86_64
    return bytes(header)


class JumpOverlayObjectHeader(unittest.TestCase):
    def test_accepts_elf64_little_endian_relocatable_x86_64(self):
        self.assertTrue(jump_overlay.native_object_header_valid(elf64_rel_x86_64_header(), windows=False))

    def test_rejects_short_elf_header(self):
        self.assertFalse(jump_overlay.native_object_header_valid(elf64_rel_x86_64_header()[:8], windows=False))

    def test_rejects_wrong_elf_class_endian_type_or_machine(self):
        valid = elf64_rel_x86_64_header()
        for offset, value in ((4, 1), (5, 2), (16, 2), (18, 0x3f)):
            header = bytearray(valid)
            header[offset:offset + (2 if offset >= 16 else 1)] = value.to_bytes(2 if offset >= 16 else 1, 'little')
            with self.subTest(offset=offset, value=value):
                self.assertFalse(jump_overlay.native_object_header_valid(bytes(header), windows=False))

    def test_preserves_windows_coff_and_bigobj_headers(self):
        self.assertTrue(jump_overlay.native_object_header_valid(b'\x64\x86\x00\x00\x00\x00\x00\x00', windows=True))
        self.assertTrue(jump_overlay.native_object_header_valid(b'\x00\x00\xff\xff\x00\x00\x64\x86', windows=True))
        self.assertFalse(jump_overlay.native_object_header_valid(b'\x7fELF\x02\x01\x00\x00', windows=True))


if __name__ == '__main__':
    unittest.main()
