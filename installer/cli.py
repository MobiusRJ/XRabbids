"""XRabbids CLI using the TOTK runner and resumable state."""
import argparse,signal,sys,time
from pathlib import Path
from . import layout,state
from .events import Reporter
from .runner import Context,run_steps
from .xr_steps import all_steps
from .transaction import recover
from .install_lock import installation_lock

def cancel(*_):raise KeyboardInterrupt

def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument('--base',type=Path);ap.add_argument('--update',type=Path);ap.add_argument('--keys',type=Path);ap.add_argument('--dlc-dir',type=Path)
    for index in range(1,5):ap.add_argument(f'--dlc{index}',type=Path,help=argparse.SUPPRESS)
    ap.add_argument('--lang');ap.add_argument('--dlss',action='store_true');ap.add_argument('--fsr',action='store_true');ap.add_argument('--dest',type=Path,required=True);ap.add_argument('--mode',choices=('install','update','repair'),help=argparse.SUPPRESS);ap.add_argument('--root',type=Path);ap.add_argument('--temp',type=Path);ap.add_argument('--verify',action='store_true');ap.add_argument('--recomplauncher',action='store_true',help=argparse.SUPPRESS);a=ap.parse_args(argv)
    for name in ('SIGBREAK','SIGTERM'):
        if hasattr(signal,name):signal.signal(getattr(signal,name),cancel)
    l=layout.find(a.root);dest=a.dest.resolve()
    for original in [p.resolve() for p in (a.base,a.update,a.keys,a.dlc_dir,l.root) if p]:
        if dest==original or dest in original.parents or (original in dest.parents and not (a.recomplauncher and original==l.root and dest.parent==l.root and dest.name=='game')):
            Reporter().error('internal',{'detail':'O destino deve ficar separado do setup e dos arquivos originais.'})
            return 1
    temp=(a.temp or dest/'work').resolve();rep=Reporter(log_path=temp/'logs'/time.strftime('install-%Y%m%d-%H%M%S.log')); t=time.monotonic()
    result='failed'
    try:
        with installation_lock(dest):
            recover(dest)
            old=state.discover(dest)
            ctx=Context(l,dest,temp,rep,a,state=old,verify=a.verify or a.mode=='repair')
            steps=all_steps()
            rep.emit('start',release=l.release,mode=ctx.mode,dev=False,dest=str(dest),log=str(rep.log_path),steps=[s.id for s in steps])
            result=run_steps(steps,ctx)
    except state.StateError as e:
        rep.error(e.id,{'path':str(e.path)})
    except (OSError,ValueError,RuntimeError) as e:
        rep.error('internal',{'detail':str(e)})
    finally:
        rep.emit('end',result=result,seconds=round(time.monotonic()-t,1))
        rep.close()
    return {'ok':0,'failed':1,'cancelled':3}[result]
if __name__=='__main__':sys.exit(main())
