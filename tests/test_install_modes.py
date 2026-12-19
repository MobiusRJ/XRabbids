import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from installer.guilogic import Form
from installer.gui import App, game_source_filetypes, game_source_keys_visible, game_source_picker_kind

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from make_release_xr import clean_files, required_crt


class InstallModes(unittest.TestCase):
    def test_existing_destination_uses_local_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'xrabbids-install.json').write_text(json.dumps({'format': 1, 'release': '0.1.0-alpha.1', 'steps': {}}))
            form = Form(dest=str(root))
            self.assertEqual(form.problems(), [])
            self.assertNotIn('--mode', form.command('python'))

    def test_legacy_destination_without_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'installation.json').write_text(json.dumps({'version': '0.1.0-alpha.1', 'game_version': '1.9.589692'}))
            self.assertEqual(Form(dest=tmp).problems(), [])

    def test_alpha4_state_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'installation.json').write_text(json.dumps({'version': '0.1.0-alpha.4', 'game_version': '1.9.589692'}))
            from installer import state
            migrated = state.discover(root)
            self.assertEqual(migrated['release'], '0.1.0-alpha.4')

    def test_new_install_requires_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            problems = Form(dest=tmp).problems()
            self.assertIn('ui.need_base', problems)
            self.assertIn('ui.need_update', problems)

    def test_nsp_keys_and_optional_dlc_are_forwarded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root/'base.nsp'; base.touch()
            update = root/'update.nsp'; update.touch()
            keys = root/'prod.keys'; keys.touch()
            dlcs = root/'DLC'; dlcs.mkdir()
            dest = root/'install'
            form = Form(base=str(base), update=str(update), keys=str(keys), dlc=str(dlcs),
                        lang='pt-BR', dest=str(dest))
            self.assertEqual(form.problems(), [])
            command = form.command('python')
            self.assertIn('--base', command)
            self.assertIn(str(base), command)
            self.assertIn('--update', command)
            self.assertIn(str(update), command)
            self.assertIn('--keys', command)
            self.assertIn(str(keys), command)
            self.assertIn('--dlc-dir', command)
            self.assertIn(str(dlcs), command)

    def test_folder_import_accepts_extracted_dlcs_without_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exefs = root/'ExeFS'; exefs.mkdir()
            romfs = root/'RomFS'; romfs.mkdir()
            dlcs = root/'DLCs'; (dlcs/'1'/'Streaming').mkdir(parents=True)
            (dlcs/'1'/'Streaming'/'content.sdf').write_bytes(b'dlc-one')
            (dlcs/'010067300059B002'/'Streaming').mkdir(parents=True)
            (dlcs/'010067300059B002'/'Streaming'/'content.sdf').write_bytes(b'dlc-two')
            dest = root/'install'; dest.mkdir()
            (dest/'dlc/4').mkdir(parents=True)
            (dest/'dlc/4/preserved.sdf').write_bytes(b'keep-existing-dlc')
            (dest/'dlc/.xrabbids-dlc.json').write_text(json.dumps(
                {'format':1,'game_title_id':'010067300059A000','dlcs':{'4':{'index':4,'source_type':'prior'}}}))
            form = Form(base=str(exefs), update=str(romfs), source_mode='folders', dlc=str(dlcs),
                        lang='pt-BR', dest=str(dest))
            self.assertNotIn('ui.need_keys', form.problems())
            from installer.game_import import import_extracted_dlcs
            class Reporter:
                def __init__(self): self.lines=[]
                def log(self, line): self.lines.append(line)
            reporter = Reporter()
            results = import_extracted_dlcs(dlcs, dest, reporter)
            self.assertEqual([r['index'] for r in results], [1,2])
            self.assertEqual((dest/'dlc/1/Streaming/content.sdf').read_bytes(), b'dlc-one')
            self.assertEqual((dest/'dlc/2/Streaming/content.sdf').read_bytes(), b'dlc-two')
            self.assertEqual((dest/'dlc/4/preserved.sdf').read_bytes(), b'keep-existing-dlc')
            manifest = json.loads((dest/'dlc/.xrabbids-dlc.json').read_text())
            self.assertEqual(manifest['dlcs']['2']['source_type'], 'extracted-folder')
            self.assertEqual(manifest['dlcs']['4']['source_type'], 'prior')
            self.assertEqual(import_extracted_dlcs(dlcs, dest, reporter), [])

    def test_exefs_romfs_folders_are_forwarded_without_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exefs = root/'ExeFS'; exefs.mkdir()
            romfs = root/'RomFS'; romfs.mkdir()
            dest = root/'install'
            form = Form(base=str(exefs), update=str(romfs), lang='pt-BR', dest=str(dest))
            self.assertEqual(form.problems(), [])
            command = form.command('python')
            self.assertIn('--base', command)
            self.assertIn(str(exefs), command)
            self.assertIn('--update', command)
            self.assertIn(str(romfs), command)
            self.assertNotIn('--keys', command)

    def test_source_picker_matches_supported_file_inputs(self):
        labels = {'ui.update': 'Update NSP or RomFS folder', 'ui.type_game': 'Game files',
                  'ui.type_all': 'All files'}
        translate = labels.__getitem__
        self.assertEqual(game_source_filetypes('base', translate),
                         [('Game files', '*.nsp *.xci'), ('All files', '*.*')])
        self.assertEqual(game_source_filetypes('update', translate),
                         [('Update NSP or RomFS folder', '*.nsp'), ('All files', '*.*')])

    def test_explicit_source_mode_selects_file_or_folder_dialog(self):
        self.assertEqual(game_source_picker_kind('nsp'), 'file')
        self.assertEqual(game_source_picker_kind('folders'), 'directory')
        self.assertTrue(game_source_keys_visible('nsp'))
        self.assertFalse(game_source_keys_visible('folders'))
        from installer.guilogic import Catalog
        pt = Catalog('pt-BR')
        self.assertEqual(pt('ui.source_method'), 'Método de instalação')
        self.assertEqual(pt('ui.source_folders'), 'Pastas ExeFS/RomFS')

    def test_switching_source_modes_keeps_each_pair_separate(self):
        class Var:
            def __init__(self, value=''):
                self.value = value
            def get(self):
                return self.value
            def set(self, value):
                self.value = value
        app = SimpleNamespace(
            source_mode=Var('folders'), _last_source_mode='nsp',
            source_values={'nsp': ('base.nsp','update.nsp'), 'folders': ('ExeFS','RomFS')},
            vars={'base':Var('old-base.nsp'),'update':Var('old-update.nsp')},
            programmatic=False, apply_source_mode=lambda:None)
        App.change_source_mode(app)
        self.assertEqual((app.vars['base'].get(),app.vars['update'].get()),('ExeFS','RomFS'))
        app.source_mode.set('nsp')
        App.change_source_mode(app)
        self.assertEqual((app.vars['base'].get(),app.vars['update'].get()),('old-base.nsp','old-update.nsp'))

    def test_bundle_keeps_only_the_required_llvm_crt_objects(self):
        files = clean_files('bundle')
        names = {p.name for p in files if required_crt(p)}
        self.assertEqual(names, {
            'CRT_fp10.o','CRT_fp8.o','CRT_glob.o','CRT_noglob.o','binmode.o','crt1.o','crt1u.o','crt2.o','crt2u.o',
            'crtbegin.o','crtend.o','dllcrt1.o','dllcrt2.o','gcrt0.o','gcrt1.o','gcrt2.o','txtmode.o',
        })
        self.assertFalse(any(p.suffix.lower() == '.o' and not required_crt(p) for p in files))


if __name__ == '__main__':
    unittest.main()
