"""Exercise the real runner and publication code with synthetic artifacts only."""
import json
import os
import struct
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from installer import ini, state, transaction, xr_steps
from installer.runner import Context, run_steps


class Reporter:
    def elapsed(self): return 0
    def emit(self, *a, **kw): pass
    def step(self, *a, **kw): pass
    def log(self, *a, **kw): pass
    def progress(self, *a, **kw): pass
    def error(self, *a, **kw): pass


class SyntheticCompile(xr_steps.Compile):
    def key(self, ctx): return 'synthetic-compile-v2'
    def current(self, ctx, record):
        exe=ctx.dest/'app/XRabbids.exe'; index=ctx.dest/'app/romfs-index.bin'
        return exe.is_file() and index.is_file() and xr_steps.digest(exe)==record.get('sha256') and xr_steps.digest(index)==record.get('index_sha256')
    def run(self, ctx):
        build=xr_steps.app(ctx); build.mkdir(parents=True, exist_ok=True)
        exe=build/'XRabbids.exe'; index=build/'romfs-index.bin'
        exe.write_bytes(b'new synthetic executable')
        index.write_bytes(b'new synthetic index')
        transaction.replace_files(ctx.dest, [(exe, Path('app/XRabbids.exe')), (index, Path('app/romfs-index.bin'))])
        return {'sha256': xr_steps.digest(exe), 'index_sha256': xr_steps.digest(index)}


class SyntheticPrepare(xr_steps.Prepare):
    def key(self, ctx):
        ctx.shader_key = 'synthetic-shader-contract'
        ctx.shader_devices = [{'vendor': 1, 'device': 2, 'pipeline_uuid': '03'*16}]
        return 'synthetic-prepare-v3-' + ctx.keys['compile']


class Integration(unittest.TestCase):
    def test_legacy_runner_performance_block_returns_to_runtime_defaults(self):
        legacy = ('[display]\noutput_res = 3840x2160\n[input]\nprompts = playstation\n'
                  '[performance]\ntex_memo = 0\npush_skip = 0\ndesc_template = 0\n'
                  'tex_alias = 0\nsplit_draws = 32\n[frame rate]\nfps_limit = display\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'totk.ini'
            path.write_text(legacy, encoding='utf-8')
            ini.write(tmp, 'pt-BR')
            result = path.read_text(encoding='utf-8')
            self.assertIn('output_res = 3840x2160', result)
            self.assertIn('prompts = playstation', result)
            self.assertIn('fps_limit = display', result)
            self.assertIn('lang = pt-BR', result)
            for key in ('tex_memo', 'push_skip', 'desc_template', 'tex_alias', 'split_draws'):
                self.assertNotRegex(result, rf'(?im)^\s*{key}\s*=')

            edited = legacy.replace('split_draws = 32', 'split_draws = 48')
            path.write_text(edited, encoding='utf-8')
            ini.write(tmp, 'pt-BR')
            result = path.read_text(encoding='utf-8')
            self.assertIn('split_draws = 48', result)
            self.assertIn('tex_memo = 0', result)

            xr_result = ini.xr_game_ini(legacy)
            self.assertIn('output_res = 3840x2160', xr_result)
            self.assertIn('prompts = playstation', xr_result)
            for key, value in ini.XR_GAME_PERFORMANCE_DEFAULTS.items():
                self.assertIn(f'{key} = {value}', xr_result)
            self.assertIn('split_draws = 48', ini.xr_game_ini(edited))
            self.assertIn('tex_memo = 0', ini.xr_game_ini(edited))

    def test_real_compile_plan_fingerprints_installer_scripts(self):
        class CompilePlanOnly(xr_steps.Compile):
            def current(self, ctx, record):
                return True

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            layout = types.SimpleNamespace(release='0.1.0-beta.2')
            old = state.empty(layout.release)
            old['steps']['compile'] = {'key': 'previous-build'}
            ctx = Context(layout, dest, dest/'work', Reporter(), None, state=old)
            ctx.steps = [xr_steps.Extract(), xr_steps.Lift(), CompilePlanOnly()]
            ctx.plan()
            self.assertTrue(ctx.will_run('compile'))
            self.assertEqual(len(ctx.keys['compile']), 64)

    def test_update_failure_resume_and_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); release=base/'release'; dest=base/'installation'
            for folder in ('bundle/python','bundle/shader-tool','bundle/dotnet','bundle/licenses','bundle/bin','reference-tools'):
                (release/folder).mkdir(parents=True,exist_ok=True)
            (release/'bundle/shader-tool/totk_xlate.id').write_text('synthetic')
            (release/'bundle/python/python.exe').write_bytes(b'python')
            (release/'bundle/bin/SDL3.dll').write_bytes(b'dll')
            (release/'bundle/bin/xrabbids-game-launcher.exe').write_bytes(b'launcher')
            (release/'bundle/bin/astcenc-avx2.exe').write_bytes(b'astcenc fixture')
            (release/'run_game.py').write_text('synthetic launcher')
            (release/'installer').mkdir()
            (release/'installer/__init__.py').write_text('synthetic installer package')
            (release/'installer/ini.py').write_text('synthetic ini helper')
            src=release/'source'; up=src/'totk-pc-recomp-0.5.1'
            licenses=['LICENSE','tools/vendor/ryujinx/LICENSE.txt','tools/xlate/LICENSE',
                      'runtime/third_party/imgui/LICENSE.txt','runtime/third_party/FidelityFX/LICENSE.txt',
                      'runtime/ui/fonts/LICENSE-Roboto.txt','tools/vendor/ryujinx/src/Spv.Generator/LICENSE']
            for name in licenses:
                p=up/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('license')
            for name in ('TOTK-0.5.2-LICENSE.txt','NXNative-LICENSE.txt'):(release/name).write_text('license')
            for name,value in {'app/XRabbids.exe':b'old executable','app/romfs-index.bin':b'old index',
                               'profile/save':b'save',
                               'app/totk.ini':b'[display]\noutput_res = 3840x2160\n[input]\nprompts = playstation\n',
                               'mods/test/romfs/file':b'mod',
                               'dlc/content':b'dlc','cache/pipeline-cache.bin':b'old pipeline'}.items():
                p=dest/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value)
            (dest/'work').mkdir(); (dest/'romfs-cache').mkdir()
            old=state.empty('alpha.1');state.save(dest,old)
            seeds=types.SimpleNamespace(write_seeds=lambda *args,**kwargs:{'programs':1,'variants':1})
            def pack(path, **kwargs):
                (path/'shader-cache.pack').write_bytes(b'prepared pack');return 1,1,0,13
            packer=types.SimpleNamespace(pack=pack)
            prepare_calls = []
            def fake_run(ctx, step, command, cwd=None, env=None):
                command=[str(part) for part in command]
                if any(part.endswith('prepare_xrabbids_prompts.py') for part in command):
                    work=Path(command[command.index('--work')+1]);work.mkdir(parents=True,exist_ok=True)
                    names=('romfs-patches-xbox','romfs-patches-xbox-label',
                           'romfs-patches-playstation','romfs-patches-playstation-xbox')
                    summary={name:{'files':2,'fallback_assets':[],
                                   'repacked_button_group':{'entries':39,'packed_bytes':180,'range_bytes':200,
                                                            'slack_bytes':20}}
                             for name in names}
                    (work/'prepare-result.json').write_text(json.dumps(summary),encoding='utf-8')
                    return
                prepare_calls.append(step)
                cache=Path(env['TOTK_PIPELINE_CACHE']).parent
                (cache/'shader-prepared.bin').write_bytes(b'p'*24)
                (cache/'pipeline-cache.bin').write_bytes(struct.pack('<IIII16s',32,1,1,2,b'\x03'*16)+b'v'*32)
            def context():return Context(types.SimpleNamespace(release='alpha.2'),dest,dest/'work',Reporter(),types.SimpleNamespace(base=None,update=None),state=state.load(dest))
            real_replace=os.replace;failed=[False]
            def interrupted(source,target):
                if str(source).endswith('XRabbids.exe.xr-new') and not failed[0]:
                    failed[0]=True;raise OSError('simulated failure while publishing')
                return real_replace(source,target)
            patches=(patch.object(xr_steps,'ROOT',release),patch.object(xr_steps,'SRC',src),
                     patch.object(xr_steps,'run',fake_run),
                     patch.dict('sys.modules',{'prepare_shaders':seeds,'pack_shader_cache':packer,
                                               'prepare_xrabbids_prompts':types.SimpleNamespace()}))
            with patches[0],patches[1],patches[2],patches[3]:
                with patch.object(transaction.os,'replace',interrupted):
                    self.assertEqual(run_steps([SyntheticCompile(),SyntheticPrepare()],context()),'failed')
                self.assertTrue(failed[0]);self.assertEqual((dest/'app/XRabbids.exe').read_bytes(),b'old executable')
                self.assertEqual((dest/'cache/pipeline-cache.bin').read_bytes(),b'old pipeline')
                self.assertEqual(run_steps([SyntheticCompile(),SyntheticPrepare()],context()),'ok')
                self.assertEqual((dest/'app/XRabbids.exe').read_bytes(),b'new synthetic executable')
                self.assertEqual((dest/'installer/__init__.py').read_text(),'synthetic installer package')
                self.assertEqual((dest/'installer/ini.py').read_text(),'synthetic ini helper')
                for name,value in {'profile/save':b'save','mods/test/romfs/file':b'mod','dlc/content':b'dlc'}.items():
                    self.assertEqual((dest/name).read_bytes(),value)
                updated_ini=(dest/'app/totk.ini').read_text(encoding='utf-8')
                self.assertIn('output_res = 3840x2160',updated_ini)
                self.assertIn('prompts = playstation',updated_ini)
                for key,value in ini.XR_GAME_PERFORMANCE_DEFAULTS.items():
                    self.assertIn(f'{key} = {value}',updated_ini)
                # An absent managed DLL must cause Prepare to run, even on the same release.
                (dest/'app/SDL3.dll').unlink()
                previous_calls = len(prepare_calls)
                before = (dest/'cache/pipeline-cache.bin').stat().st_mtime_ns
                self.assertEqual(run_steps([SyntheticCompile(),SyntheticPrepare()],context()),'ok')
                self.assertEqual((dest/'app/SDL3.dll').read_bytes(),b'dll')
                self.assertEqual(len(prepare_calls), previous_calls)
                self.assertEqual((dest/'cache/pipeline-cache.bin').stat().st_mtime_ns,before)
                current = context()
                self.assertEqual(run_steps([SyntheticCompile(),SyntheticPrepare()],current),'ok')
                self.assertFalse(current.will_run('compile'))
                self.assertFalse(current.will_run('prepare'))
                class RuntimeUpdate(SyntheticCompile):
                    def key(self, ctx): return 'synthetic-compile-v3'
                self.assertEqual(run_steps([RuntimeUpdate(),SyntheticPrepare()],context()),'ok')
                self.assertEqual(len(prepare_calls), previous_calls)
                self.assertEqual((dest/'cache/pipeline-cache.bin').stat().st_mtime_ns,before)
                (dest/'app/totk.ini').unlink()
                self.assertEqual(run_steps([RuntimeUpdate(),SyntheticPrepare()],context()),'ok')
                self.assertEqual((dest/'app/totk.ini').read_text(encoding='utf-8'),ini.XR_GAME_DEFAULT_INI)


if __name__=='__main__': unittest.main()
