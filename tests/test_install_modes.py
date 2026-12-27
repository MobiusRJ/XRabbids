import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
from installer.guilogic import Form
from installer.gui import App, game_source_filetypes, game_source_keys_visible, game_source_picker_kind
from installer.recomplauncher import setup_command

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from make_release_xr import clean_files, required_crt


class InstallModes(unittest.TestCase):
    def test_recomplauncher_manifest_has_moria_ids_and_independent_dlc_inputs(self):
        manifest = json.loads((ROOT/'recomplauncher.json').read_text(encoding='utf-8'))
        inputs = {item['id']: item for item in manifest['inputs']}
        for section in ('prepare', 'start'):
            programs = manifest[section]['program']
            self.assertIn('XRabbids-RecompLauncher.cmd', programs)
            self.assertNotIn('XRabbids-RecompLauncher.sh', programs)
        self.assertEqual(inputs['game']['check']['ids'], ['010067300059A000'])
        self.assertEqual(inputs['update']['check']['ids'], ['010067300059A800'])
        for index in range(1,5):
            item=inputs[f'dlc{index}']
            self.assertTrue(item['optional'])
            self.assertEqual({form['type'] for form in item['formats']}, {'file','folder'})
            self.assertEqual(next(form for form in item['formats'] if form['type']=='file')['requires'], ['keys'])
            self.assertIn(f'--dlc{index}={{input:dlc{index}}}', manifest['prepare']['args'])

    def test_recomplauncher_manifest_exposes_opt_in_upscaler_downloads(self):
        manifest = json.loads((ROOT/'recomplauncher.json').read_text(encoding='utf-8'))
        options = {item['id']: item for item in manifest['prepare']['options']}
        self.assertEqual(options['dlss']['args'], ['--dlss'])
        self.assertEqual(options['fsr']['args'], ['--fsr'])
        for name in ('dlss', 'fsr'):
            self.assertEqual(options[name]['os'], ['windows'])
            self.assertFalse(options[name]['default'])
            self.assertIn('license', options[name])

    def test_selected_upscaler_options_reach_setup_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            form_command = Form(dest=str(root/'game'), dlss=True, fsr=True).command(sys.executable)
            self.assertIn('--dlss', form_command)
            self.assertIn('--fsr', form_command)
            args = SimpleNamespace(base=None, update=None, keys=None, firmware=None, lang=None,
                                   dlss=True, fsr=True, dlc1=None, dlc2=None, dlc3=None, dlc4=None)
            command = setup_command(args, root, root/'game')
            self.assertIn('--dlss', command)
            self.assertIn('--fsr', command)
            args.dlss = False
            args.fsr = False
            command = setup_command(args, root, root/'game')
            self.assertNotIn('--dlss', command)
            self.assertNotIn('--fsr', command)

    def test_recomplauncher_forwards_each_selected_dlc_to_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);paths=[root/f'dlc{i}.nsp' for i in range(1,5)]
            args=SimpleNamespace(base=None,update=None,keys=None,firmware=None,lang=None,dlss=False,fsr=False,
                                 dlc1=str(paths[0]),dlc2=None,dlc3=str(paths[2]),dlc4=str(paths[3]))
            command=setup_command(args,root,root/'game')
            for index in (1,3,4):
                self.assertIn(f'--dlc{index}',command)
                self.assertIn(str(paths[index-1]),command)
            self.assertNotIn('--dlc2',command)

    def test_independent_dlc_folders_use_selected_slots_and_preserve_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'user-selected-dlc';(source/'Streaming').mkdir(parents=True)
            (source/'Streaming'/'content.sdf').write_bytes(b'dlc-three')
            dest=root/'install';(dest/'dlc/1').mkdir(parents=True)
            (dest/'dlc/1'/'keep.sdf').write_bytes(b'keep-existing-dlc')
            from installer.game_import import import_extracted_dlc_inputs
            class Reporter:
                def log(self, line): pass
            result=import_extracted_dlc_inputs({3:source},dest,Reporter())
            self.assertEqual([item['index'] for item in result],[3])
            self.assertEqual((dest/'dlc/3/Streaming/content.sdf').read_bytes(),b'dlc-three')
            self.assertEqual((dest/'dlc/1/keep.sdf').read_bytes(),b'keep-existing-dlc')

    def test_dlc_nsp_title_id_must_match_selected_slot(self):
        from installer import game_import
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);package=root/'dlc.nsp';package.write_bytes(b'fixture')
            keys=root/'keys';keys.write_bytes(b'fixture')
            record={'content_type':5,'title_id':f"{int(game_import.BASE_ID,16)+0x1002:016X}"}
            class Reporter:
                def log(self, line): pass
            with patch.object(game_import,'load_keys',return_value={'header_key':b'test'}), \
                 patch.object(game_import,'container_entries',return_value=('nsp',[])), \
                 patch.object(game_import,'nca_inventory',return_value=[(record,b'header')]):
                with self.assertRaisesRegex(ValueError,'does not match its NSP title ID'):
                    game_import.import_dlcs([package],keys,root/'install',root/'work',Reporter(),[1])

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

    def test_xr_check_only_reports_missing_game_inputs_for_empty_destination(self):
        from installer.runner import InstallError
        from installer.xr_steps import Check
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            options = SimpleNamespace(base=None, update=None, keys=None, dlc_dir=None,
                                      dlc1=None, dlc2=None, dlc3=None, dlc4=None,
                                      recomplauncher=False)
            ctx = SimpleNamespace(dest=root/'install', temp=root/'temp', options=options,
                                  reporter=SimpleNamespace())
            with self.assertRaises(InstallError) as failure:
                Check().run(ctx)
            self.assertEqual(failure.exception.id, 'check.inputs_needed')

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

    @unittest.skipUnless(os.name == 'nt', 'Checks the Windows MinGW bundle. The Linux builder audits ELF CRT objects.')
    def test_windows_bundle_keeps_only_the_required_llvm_crt_objects(self):
        files = clean_files('bundle')
        names = {p.name for p in files if required_crt(p)}
        self.assertEqual(names, {
            'CRT_fp10.o','CRT_fp8.o','CRT_glob.o','CRT_noglob.o','binmode.o','crt1.o','crt1u.o','crt2.o','crt2u.o',
            'crtbegin.o','crtend.o','dllcrt1.o','dllcrt2.o','gcrt0.o','gcrt1.o','gcrt2.o','txtmode.o',
        })
        self.assertFalse(any(p.suffix.lower() == '.o' and not required_crt(p) for p in files))


if __name__ == '__main__':
    unittest.main()
