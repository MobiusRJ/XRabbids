"""Antialiased shoulder/trigger labels sampled from the user's visual reference."""
from __future__ import annotations

from base64 import b85decode
from functools import lru_cache
import struct
import zlib

_LABELS = ("LB", "L1", "RB", "R1", "LT", "L2", "RT", "R2")
_DATA_B85 = (
    "c-rlpTWl3o6o%)trE)8T1`!YtT8k74iV{OaVwH-@#c->DH=>Y$Bt#*Spg@o)7!_0yB*ucM@IX-$Q9}zFZHOX1Ac_S{zzfQ~Ttq-h"
    "r6aA<vu4iTv)7FWb=DKvv(MMlp0oGNzyE(R)a&V8KPy>HJZr&e^)++Gv`J$Jbj=LRn&c;|wH*eh!K$e&8Iz?2tE)d=&((wZ{@ED`"
    "J(%yWOen(qnVPWb97UMFm<M}kR9)ROaq&I~JII4IOv_vZX?Zf3=dB0BgQc*+VE92PtTPxMFNJji!y~1zfnd0&6jquXtxA`{(q@Cv"
    "MZE9Xh@!e0SUh(J7(CflZ#mT#>n-"
    "%^2lV!{4c+y2+P#moRNS`xBa<|@ZGUy9=H~bo54LnceZ5+`D?oc#xSaA!;a1yBxHi4{a66a6(sw4u%cU?6to7pwDQq~n&|V6=9bD"
    ")kh20A-^pV1rfD7G(u<R4yLY54c^(h$tIWTM8JE@fy0qZbjFI-P=I9G7rRM_@y_4WPH(9|Lh%u-"
    "uCJy>;bJy`Aio*L};5uO&T_T5gN5^Ue10_5f%0joKEVEg)4CKM#U!*}AvSVLV^{ABV4Ey+5pt}Y)m=cB`cx7L}=X*#|1$JAeu&gp"
    "FYE5@8l#o51Z_BTS#(eio2uDtNiG6|=}=!-I4#sL*`VouD7IWZ^Z{5Lrf!iL0&cyRSLS6!@g$&1Gt2K!+-yP~HR#+-"
    "i_r#Pfl{;nq;pFH-qoOCS%3D%h{&-G7e7)jyUGr5u6P)e<Ddx(uCL!Im^HJD6Q)lO(M8EcKua5Ag-t}^3k=XV!s_mR-"
    "7IVuKJ_UJF+tO_L~Ds2TAJ*s6$HG`7Bv6eBl+;W=}8B|ljaC0rAY693R)C?=|PAk=ns}=ApQpvz-aws`ENXy7t3O3br6+^30(Z=9"
    "+S!8T|{@I1vyrUXUdqHY&8ERodYILR4FC*oKSEzPQYocI$1?$+HD>MwSaGjo_V1%XCGPxmUsJUWe?B;@kYYQir)xs50q-"
    "2oY1aD+}n<^P)xm93rzLsGIZ#ie$YZ+&2Y~KKhftCx@QFR9`Bdr7sFVQm8a%#X+XM2gU27mO*&~3-"
    "#8f*}n_a}JnZfk_%jJCjEel@u8B4L*b8*Tw;{&}!nwZTKf##``g0PZ}`qoFAVToBq5Y%Hf*dt4(fbc*pFxb&>YHRM9j-"
    "tZk{bB($1dCLdj+A|b`Za7`^(wsVk;H6o12(e4^?hrzkW>O(Ut{4~=xN=}f+$sQr!j=X^h+3B87bR$!)}LL>ay>w+kYyjrE=Qczl"
    "7Kb=%LdxStHwL5Q~}yVD;H=LtX!Z~tg?VnLX`$Yh*a_E{=$SRFjbt2fF@xo0UAZA>{m7jQt5}XOdFUYL}@^T2xYC5C;`e_%Ms#}x"
    "jEQ{CwI45gZZQ>K&#+n@7Ol6$p+elCf_Wzh)h1vA~0#TCqi7(d^v=$6adYlQUWvzN(s;?CPhG#kQ4z;BGL^Uf=YOfo`tNd-Kl~Pe"
    "Pj)ZSuu;w>T+G6jwk288NAYhoPYth^#$1WgqRhxVphzGSurbSsk2atQzXleNFT<mn8jh;;q~&UmC>>Ljkgx|?via!t45zkCaxK`W"
    "W%0@!;Zsc^9mExmDq9Ox?={nZdNM_=CW<Jzv00#1WfaY4`Xd(6^#FJrV6J1EKLF9-"
    "$KS5`lRILlJb*5Oa%?|^^E*~zJvGu5a4vhV`^6S0V6FpK+L09%=uM0p&^hX@>d}-n{P-"
    "NyBoal3mhh4FefsOLw}0iOL4I_f#8S$^FI8<`Iw623t!`7GEOl5gN4)@3eJ<W*_gDilCOK)V`HWPe>0Db834|1pZ2(zeqfDPWN<N"
    "eol3rFcWaM{84r%s_vbPji@c}6OAh5TpBOWsk-smW`QX{S4BqZ?n9r~6wu1Rv+cF=6^M3-"
    "<%d?nI)BWLne0c`*p}hF4HON80Oa%w?=f*K5LfT7U=5IwzrO|jTnD}cikB7<L1cOH%JRYVqyt!>`;YDJslBdl97%-"
    "atSW2}*J=qqx4q>~+nEx4O6e(uNbBm&rhCGKLI&7%J4CW2Bm@smv#ssNDJ!Ud^sK{){9`cyc@k5c@WJw?jU8jf;BL8#^kwc`P*tw"
    "&Kbf!CvNN2hOiK6#esl{~163I+NGLg(ggcE5@Ts{%WBt;bYCx7;oB9|EzROB(Evx+RHBd*B&-"
    "6Io=?9XV~C16J67LiO+bdk1>aOp+jdPfBqse1?}!${tj5HUtF6Om-"
    "3@AK|3Bc18aGcp`GXQYwAw5A#*&Y>;XC}G;NjUtEB5^oeSEeS`N6Kf7R%9!SyqtG!nMja8%VGK8pV#^`h@6i4nru&X!)VZ7QXpWt"
    "`_l{=Wxm)jO9-h1Nj%Mb$8}DeYp1bdkX79P%?pQuwMAseD@U!Y&uJdQpx@-"
    "&3qI20^Ag1GvVhUm!?kMgcrr(ZY6Jpx!2!0`|+m2uyqMGfn4kEVK&S@nQTkV{lBC*rXX)Y2Q?VK(nvCqzFHxk?IoW3Ki%g${;lJq"
    "LViKJ*%j3r6XsT6M#p;2ijrBk0$-AacxrQ4QKx|HKzMrcx=k!jVVOh?nEMM>7CTZhs-"
    "PPYc7S!izkDc~8kr+{bFof4i&b4qw7y(!`uw5Et>(3x)DU(M*6Cj"
)


@lru_cache(maxsize=1)
def _all_masks():
    data = zlib.decompress(b85decode(_DATA_B85))
    result = {}
    offset = 0
    for label in _LABELS:
        width, height = struct.unpack_from("<HH", data, offset)
        offset += 4
        length = width * height
        mask = data[offset:offset + length]
        offset += length
        if len(mask) != length:
            raise ValueError(f"truncated typography mask: {label}")
        result[label] = (width, height, mask)
    if offset != len(data):
        raise ValueError("unexpected typography mask payload bytes")
    return result


def prompt_typography_mask(label: str):
    try:
        return _all_masks()[label.upper()]
    except KeyError as exc:
        raise ValueError(f"unsupported shoulder/trigger label {label!r}") from exc
