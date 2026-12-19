"""Read-only inventory of a fixed list of media/control markers in extracted NSOs.

Uses the existing MIT NSO reader. Prints only marker counts and selected SDK
symbol names; never writes a decoded image, game data, or user save.
"""
import argparse
import re
import sys
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'source/totk-pc-recomp-0.5.1/recomp'))
from nso import Nso

ap=argparse.ArgumentParser()
ap.add_argument('--exefs',required=True,type=Path)
args=ap.parse_args()
main=Nso(args.exefs/'main')
markers=('ASSETTYPE_BINK','IntroBinkVideo','Bink Snd','Engine_Game_BINK_Enter',
         'Engine_Game_BINK_Exit','myButtonIconsOrbis','myButtonIconsDurango',
         'Client:Input:IsPSGamepad')
for marker in markers:
    count=len(re.findall(re.escape(marker.encode('ascii')),main.image))
    print(f'{marker}: {count}')
for name,info,section,value,size in main.syms:
    if not section and 'nn5audio' in name and any(x in name for x in
       ('OpenDefaultAudioOut','AppendAudioOutBuffer','GetReleasedAudioOutBuffer')):
        print('SDK import:',name)
