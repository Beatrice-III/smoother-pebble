"""GM 采样没有、或通常很假的打击乐器：合成配方。

    from yue.perc import PERC
    synth(PERC["taiko"])                    直接用
    synth(PERC["tabla_na"], tune=2)         整体升两个半音（鼓都是固定频率，不跟音符音高）
    synth(PERC["log_drum_bass"])            跟音高走的版本，写低音线用

PERC 的键 = patterns.DRUMS 各鼓件的 synth 名字，值 = 与 synth.PRESETS 同格式的完整补丁。
每件都由“腔体/皮（低）＋ 槌或手的接触声（高、极短）＋ 该乐器独有的特征”三类层拼成；力度越大越亮。
电平校准放在 cal 字段，gain 留给使用者：0.7 力度、最响 100 ms 窗约 -18 LUFS。
命令行：python -m yue.perc --test | --doc | --calibrate（改过配方后重写校准表）
"""
import copy
import math
import sys

import numpy as np

from .ir import SR, Note, curve
from .synth import GAIN, PRESETS, loudness, synth

PERC = {}
_R = (36, 84)


# ───────────────────────── 配方零件 ─────────────────────────
def _e(d, a=0.0, h=0.0, curve=5.0):
    """打击式音量包络：一触发就走完，不理会音长"""
    return {"a": a, "h": h, "d": d, "s": 0, "curve": curve, "gate": False}


def _pd(depth, d, curve=4.0):
    """音高从 depth 半音处滑到标称音高：正=下滑，负=上扬"""
    return {"to": "pitch", "depth": depth, "d": d, "curve": curve, "gate": False}


def _lp(fc, vel=4.0, res=0.05):
    """低通；vel=力度 0→1 打开的八度数"""
    return {"type": "lp12", "cutoff": fc, "res": res, "vel": vel}


def _bp(fc, res=0.2):
    return {"type": "bp", "cutoff": fc, "res": res}


def _hp(fc):
    return {"type": "hp", "cutoff": fc, "res": 0.05}


def _sn(hz, d, level=0, *pitch, a=.0008, h=0.0, curve=4.0, **k):
    """正弦腔体"""
    return {"osc": "sine", "hz": hz, "level": level, "modenv": list(pitch), "env": _e(d, a, h, curve), **k}


def _md(hz, ratios, decays, amps, t60, level=0, *pitch, hard=.5, spread=.25, a=0.0, **k):
    """一组模态；音量包络只负责在尾部收干净"""
    return {"osc": "modal", "hz": hz, "ratios": list(ratios), "decays": list(decays), "amps": list(amps), "decay": t60, "level": level,
            "hard": hard, "spread": spread, "modenv": list(pitch), "env": _e(.6 * t60, a, .6 * t60, 2.5), **k}


def _nz(level, d, *flt, a=0.0, h=0.0, curve=5.0, spread=.2, **k):
    """噪声：槌、手、沙带、皮声"""
    return {"osc": "noise", "level": level, "env": _e(d, a, h, curve), "filter": list(flt), "spread": spread, **k}


_SKIN = ([1, 1.594, 2.136, 2.296, 2.653, 2.918, 3.5], [1, .7, .55, .5, .42, .36, .28], [1, .6, .45, .3, .3, .22, .15])
_WOOD = ([1, 1.47, 2.09, 2.56, 3.9], [1, .8, .5, .4, .25], [1, .6, .4, .3, .2])


def _skin(hz, t60, level=0, *pitch, **k):
    return _md(hz, *_SKIN, t60, level, *pitch, **k)


def _wood(hz, t60, level=0, *pitch, **k):
    return _md(hz, *_WOOD, t60, level, *pitch, **k)


def _dense(n, top, seed, tilt=-.3, fall=-.4):
    """密集的金属模态：n 个，频率比 1..top"""
    r = np.random.default_rng(seed)
    f = np.sort(top ** r.random(n))
    f[0] = 1.0
    return [np.round(v, 5).tolist() for v in (f, f ** fall * r.uniform(.6, 1.3, n), f ** tilt * r.uniform(.35, 1.0, n))]


def _p(name, doc, *layers, cat="鼓", **kw):
    PERC[name] = {"cat": cat, "doc": doc, "layers": list(layers), "range": _R, "vel_db": 18.0, **kw}


# ───────────────────────── 日本太鼓 ─────────────────────────
_p("taiko", "中太鼓：低沉有皮声，带木槌的硬头",
   _sn(82, .75, 0, _pd(5, .05), _pd(1.6, .3), drive=3), _skin(88, .6, -7, _pd(1.6, .3), hard=.5),
   _nz(-9, .07, _lp(900), spread=.15), _nz(-15, .012, _bp(2400), _lp(6500), spread=.1), _wood(760, .06, -17))
_p("taiko_large", "大太鼓：更低更长，先是皮的一拍，再是胸腔里的余震",
   _sn(50, 1.7, 0, _pd(6, .06), _pd(1.5, .5), drive=5, curve=3.5), _skin(56, 1.1, -7, _pd(1.5, .5), hard=.5),
   _nz(-8, .13, _lp(520), spread=.3), _nz(-16, .018, _bp(1500), _lp(4500), spread=.1), _wood(520, .07, -19))
_p("shime_daiko", "缔太鼓：绷得极紧，高而干，带一点金属似的脆",
   _md(395, [1, 1.62, 2.2, 2.75, 3.4, 4.6], [1, .8, .7, .6, .45, .35], [1, .8, .7, .5, .4, .3], .2, 0, _pd(2, .02), hard=.6),
   _nz(-7, .02, _bp(3200), _lp(9000)), _nz(-14, .09, _bp(1100, .3)), master_drive=3)
_p("taiko_rim", "太鼓边击：木槌打鼓框，硬木声下面带着桶腔",
   _wood(880, .1, 0, hard=.6), _wood(265, .12, -9), _nz(-10, .008, _bp(3500), _lp(9000)), master_drive=3)

# ───────────────────────── 印度 ─────────────────────────
_p("tabla_na", "塔布拉 Na：敲鼓边，近谐波 1:2:3:4:5，二三次泛音唱出来",
   _md(294, [1, 2.0, 3.01, 4.02, 5.04, 6.1], [.4, 1, .95, .65, .5, .3], [.22, .9, 1, .5, .4, .2], .95, 0, _pd(.5, .03), hard=.5),
   _nz(-11, .009, _bp(3800), _lp(9000), spread=.05), _wood(1250, .025, -14), master_drive=2)
_p("tabla_tin", "塔布拉 Tin：轻触鼓面，基音和二次泛音为主，长而圆",
   _md(294, [1, 2.0, 3.01, 4.02, 5.04], [1, .9, .55, .35, .25], [.75, 1, .3, .12, .05], 1.5, 0, _pd(.4, .04), hard=.45),
   _nz(-19, .012, _bp(2200), _lp(5000), spread=.05))
_p("tabla_te", "塔布拉 Te：手指压住鼓面，闷而干，没有音高",
   _md(410, [1, 1.7, 2.45, 3.6], [1, .8, .6, .4], [1, .8, .6, .35], .06, 0),
   _nz(-4, .022, _bp(1500, .1), _lp(5000), spread=.1), _nz(-10, .006, _hp(2500), _lp(9000), spread=.05), master_drive=4)
_GE = {"to": "pitch", "depth": 6, "a": .24, "acurve": -1.5, "d": .7, "s": .75, "gate": False}
_p("baya_ge", "巴亚 Ge：手掌根推鼓面，低音往上滑六个半音",
   _sn(84, .8, 0, _GE, a=.002, h=.12, curve=3, drive=4), _md(84, [1, 2.03, 3.05, 4.1], [1, .7, .5, .3], [.6, 1, .5, .25], .6, -8, _GE),
   _nz(-12, .035, _lp(800, 5), spread=.1), _nz(-15, .008, _bp(2200), _lp(4500, 6), spread=.05))
_p("baya_ke", "巴亚 Ke：整手平拍，短促的闷响",
   _skin(172, .07, 0, _pd(3, .02)), _nz(-3, .03, _bp(750, .1), _lp(3200), spread=.1), _nz(-13, .008, _bp(2600), _lp(7000), spread=.05), master_drive=4)
_p("dhol_low", "多尔鼓低面（dagga）：弯棍打的浑厚低音，略下滑",
   _sn(74, .5, 0, _pd(9, .035), _pd(2.5, .22), drive=6), _skin(80, .4, -6, _pd(2.5, .22)),
   _nz(-10, .05, _bp(420, .1), _lp(1800)), _nz(-9, .012, _bp(2500), _lp(4500, 6), spread=.1), master_drive=3)
_p("dhol_high", "多尔鼓高面（tilli）：细竹条抽打，尖而脆",
   _md(345, [1, 1.62, 2.25, 3.1, 4.3, 5.8], [1, .8, .7, .6, .5, .4], [.8, .9, 1, .8, .6, .4], .13, 0, _pd(1.5, .02), hard=.65),
   _nz(-5, .018, _bp(4600, .15), _lp(12000)), _nz(-14, .06, _hp(1800), _lp(8000)), master_drive=4)

# ───────────────────────── 中东与西非 ─────────────────────────
_p("darbuka_dum", "达布卡 Dum：手指打鼓心，高脚杯腔的圆低音",
   _sn(104, .5, 0, _pd(4, .025), _pd(1, .15), curve=4), _md(104, [1, 2.35, 3.4, 4.7], [1, .45, .3, .2], [.6, 1, .5, .3], .4, -10),
   _nz(-15, .025, _bp(900), _lp(3000), spread=.1))
_p("darbuka_tek", "达布卡 Tek：指尖弹鼓沿，亮、响、有金属边的泛音",
   _md(430, [1, 1.93, 2.7, 3.62, 4.75, 6.3, 8.2], [.5, 1, 1, .9, .8, .6, .5], [.25, .7, 1, .9, .7, .5, .35], .22, 0, hard=.62),
   _nz(-6, .012, _hp(4200), _lp(13000)), master_drive=3)
_p("darbuka_ka", "达布卡 Ka：弱手弹鼓沿，比 Tek 短、暗、轻",
   _md(392, [1, 1.9, 2.65, 3.5, 4.5], [.6, 1, .9, .7, .5], [.5, 1, .8, .45, .25], .11, 0, hard=.42),
   _nz(-10, .012, _bp(2400, .1), _lp(5200)), master_drive=2)
_p("djembe_bass", "金贝低音：掌心打鼓心，低而有弹性",
   _sn(70, .6, 0, _pd(5, .03), _pd(1, .2)), _skin(150, .16, -13), _nz(-13, .035, _bp(520, .1), _lp(2200), spread=.1))
_p("djembe_tone", "金贝中音：并拢手指打鼓沿，圆而有音高",
   _md(335, [1, 1.55, 2.1, 2.85, 3.6], [1, .55, .5, .35, .3], [1, .4, .35, .2, .12], .32, 0, _pd(1, .02), hard=.48),
   _nz(-14, .015, _bp(1600), _lp(5000), spread=.1))
_p("djembe_slap", "金贝拍击：手指甩在鼓沿上，尖锐开裂的高音",
   _md(480, [1, 1.78, 2.42, 3.15, 4.2, 5.6], [.5, 1, .9, .8, .6, .5], [.3, 1, .9, .7, .6, .4], .16, 0, hard=.62),
   _nz(-3, .028, _bp(3000, .1), _lp(11000)), master_drive=4)
_p("dundun", "顿顿鼓：木棍打牛皮，低而长，声音直",
   _sn(88, .8, 0, _pd(3, .04), drive=3), _skin(92, .65, -6, hard=.5), _nz(-13, .016, _bp(1700), _lp(5500), spread=.1), _wood(620, .05, -17))

# ───────────────────────── 拉丁、巴西、手打 ─────────────────────────
_p("conga_slap", "康加拍击：手指抓打鼓沿，短、硬、开裂",
   _md(310, [1, 1.9, 2.75, 3.7, 4.9], [.7, 1, .9, .7, .5], [.5, 1, .9, .6, .4], .11, 0, hard=.58),
   _nz(-4, .02, _bp(2100, .15), _lp(8500)), master_drive=4)
_p("conga_high", "康加高开音：圆润有音高", _skin(228, .42, 0, _pd(1.2, .03), hard=.38), _nz(-16, .014, _bp(1300), _lp(4500), spread=.1))
_p("conga_low", "康加低开音", _skin(163, .55, 0, _pd(1.2, .03), hard=.38), _nz(-16, .016, _bp(1100), _lp(4000), spread=.1))
_p("conga_mute", "康加闷音：手压着鼓面", _skin(235, .08, 0), _nz(-9, .018, _bp(900, .1), _lp(3500), spread=.1), master_drive=2)
_p("bongo_high", "高邦戈：小而尖", _skin(425, .2, 0, _pd(1.5, .015), hard=.5), _nz(-11, .01, _bp(2800), _lp(8000), spread=.1), master_drive=2)
_p("bongo_low", "低邦戈", _skin(298, .26, 0, _pd(1.5, .015), hard=.48), _nz(-12, .012, _bp(2200), _lp(7000), spread=.1), master_drive=2)
_TIMB = ([1, 1.59, 2.14, 2.65, 3.5, 5.1, 7.3], [1, .9, .8, .7, .6, .5, .45], [1, .7, .6, .5, .4, .35, .25])
_p("timbale_high", "高廷巴：金属壳单面鼓，棍打，响亮带壳声",
   _md(330, *_TIMB, .45, 0, _pd(1.5, .02), hard=.58), _nz(-10, .01, _bp(4200), _lp(11000), spread=.1), master_drive=2)
_p("timbale_low", "低廷巴", _md(235, *_TIMB, .55, 0, _pd(1.5, .02), hard=.55), _nz(-11, .012, _bp(3600), _lp(10000), spread=.1), master_drive=2)
_p("timbale_shell", "廷巴鼓壳（cascara）：棍打金属壳，干而亮的“嗒”",
   _md(1180, [1, 1.53, 2.21, 2.9, 3.8, 5.2], [1, .9, .7, .6, .5, .4], [.8, 1, .8, .6, .5, .3], .13, 0, hard=.5),
   _nz(-10, .006, _hp(4000), _lp(12000), spread=.05), master_drive=3)
_p("tamborim", "坦博林：塑料条抽小鼓，又高又爆",
   _md(690, [1, 1.6, 2.15, 2.7, 3.6], [1, .8, .7, .5, .4], [1, .7, .6, .4, .3], .1, 0, _pd(2, .012), hard=.6),
   _nz(-5, .014, _bp(4200, .1), _lp(11000)), master_drive=4)
_p("tambora", "坦波拉鼓：梅伦格的双面鼓，棍打皮，中低而硬",
   _sn(122, .3, -1, _pd(4, .03)), _skin(130, .3, -3), _nz(-9, .018, _bp(1500, .1), _lp(5500)), master_drive=3)
_p("tambora_rim", "坦波拉鼓边：棍打木框", _wood(790, .08, 0, hard=.55), _skin(150, .1, -15), _nz(-12, .006, _bp(3800), _lp(9500), spread=.05), master_drive=3)
_p("cajon_bass", "箱鼓低音：手掌打面板中下部，木箱的一团低音",
   _sn(76, .28, 0, _pd(6, .025), _pd(1, .12)), _wood(168, .1, -10), _nz(-11, .04, _bp(380, .1), _lp(1600)), _nz(-19, .05, _hp(2500), _lp(7000), spread=.3))
_p("cajon_slap", "箱鼓拍击：板角的脆响，后面跟着响弦沙沙声",
   _wood(395, .08, 0, hard=.55), _nz(-3, .025, _bp(1900, .1), _lp(8000)), _nz(-7, .13, _hp(2600), _lp(9500), a=.002, spread=.35), master_drive=4)
_p("surdo", "苏尔多：桑巴的心跳，软槌大鼓，长低音", _sn(63, 1.0, 0, _pd(3, .05), drive=3, curve=3.5), _skin(66, .7, -9, hard=.4), _nz(-14, .04, _lp(600)))
_p("surdo_mute", "苏尔多闷音：手按着鼓面", _sn(66, .15, 0, _pd(3, .03), drive=3), _skin(70, .12, -6, hard=.4), _nz(-10, .03, _lp(800)))
_p("agogo_high", "高阿哥哥铃", _md(1010, [1, 1.51, 2.62, 3.95, 5.4], [1, .8, .6, .4, .3], [1, .6, .7, .4, .25], .4, 0, hard=.5), _nz(-17, .005, _hp(4000), _lp(11000)))
_p("mambo_bell", "曼波铃：廷巴架上的大牛铃，鼓棒打口沿，低而长", _md(498, [1, 1.48, 2.11, 2.97, 4.2, 5.7], [1, .9, .6, .45, .3, .2], [1, .85, .5, .45, .3, .2], .55, 0, hard=.6), _nz(-15, .006, _hp(2500), _lp(9000)))
_p("cha_bell", "恰恰铃：小牛铃，高而短", _md(845, [1, 1.5, 2.2, 3.1, 4.4], [1, .8, .5, .4, .25], [1, .8, .45, .4, .25], .26, 0, hard=.6), _nz(-15, .005, _hp(3500), _lp(11000)))
_p("agogo_low", "低阿哥哥铃", _md(672, [1, 1.51, 2.62, 3.95, 5.4], [1, .8, .6, .4, .3], [1, .6, .7, .4, .25], .48, 0, hard=.5), _nz(-17, .005, _hp(3500), _lp(10000)))
_p("cabasa", "卡巴萨：钢珠链擦过，短促颗粒感",
   _nz(-5, .022, _bp(7600, .2), _hp(4500), _lp(12000, 3), a=.005, curve=3, spread=.3), _nz(0, .05, _bp(8600, .2), _hp(4500), _lp(12000, 3), a=.008, curve=3, at=.022, spread=.3), master_drive=2)
_p("maracas", "沙锤：比沙筒更短更硬", _nz(0, .04, _bp(6200, .25), _hp(3000), _lp(11000, 3), a=.006, curve=3, drive=8))
_BUZZ = {"to": "amp", "rate": 42, "depth": 1.0, "shape": "saw", "phase": 0.0}
_p("guiro_short", "短刮瓜：竹条快刮", _nz(0, .08, _bp(3100, .4), _hp(1200), a=.01, h=.03, curve=2, lfo={**_BUZZ, "rate": 58}), _md(1500, *_WOOD, .04, -14))
_p("guiro_long", "长刮瓜：一格一格的刮齿声，先慢后快",
   _nz(0, .16, _bp(2700, .4), _hp(1100), a=.05, h=.2, curve=2, lfo={**_BUZZ, "rate": [[0, 30], [.4, 58]]}, modenv={"to": "cutoff", "depth": .7, "a": .35, "s": 1, "gate": False}))
_p("clave", "响棒：两根硬木，一个干净的高音", _md(2480, [1, 2.7, 4.1], [1, .4, .25], [1, .25, .1], .11, 0, hard=.45), _nz(-20, .003, _hp(3000), _lp(10000)), master_drive=2)
_p("woodblock_high", "高木块", _wood(1080, .09, 0, hard=.45), _nz(-16, .004, _bp(3800), _lp(9000)), master_drive=2)
_p("woodblock_low", "低木块", _wood(770, .11, 0, hard=.45), _nz(-16, .005, _bp(3000), _lp(8000)), master_drive=2)
_p("castanets", "响板：两片硬木连着碰两下",
   _wood(1350, .035, 0, hard=.55), _wood(1420, .045, -2, hard=.55, at=.017), _nz(-10, .004, _bp(4500), _lp(11000)), _nz(-12, .004, _bp(4500), _lp(11000), at=.017), master_drive=3)
_p("cuica", "奎卡：湿布擦竹竿，先上滑再下滑的呜咽声",
   {"osc": "saw", "hz": 330, "filter": [_bp(900, .4), _lp(3500)], "env": _e(.14, .02, .12, 3), "modenv": {"to": "pitch", "depth": 8, "a": .11, "acurve": 0, "d": .18, "gate": False}},
   _nz(-14, .15, _bp(1500, .3), a=.02, h=.08))
_p("vibraslap", "颤击器：木匣里钢钉抖动，嗒嗒嗒渐弱",
   _nz(0, .85, _bp(2650, .5), _hp(1200), curve=3, lfo={"to": "amp", "rate": 23, "depth": 1.0, "shape": "saw", "phase": 0.0}), _wood(900, .06, -8), master_drive=2)
_p("whistle", "桑巴哨：两个频率打架，滚珠抖动；音长=吹多久",
   {"osc": "sine", "hz": 2360, "ratios": [1, 1.043], "spread": .1, "lfo": [{"to": "amp", "rate": 34, "depth": .6}, {"to": "pitch", "rate": 34, "depth": .5}], "env": {"a": .012, "r": .05}},
   _nz(-12, 0, _bp(3300, .2), _lp(3800, 6)) | {"env": {"a": .01, "r": .05}})

# ───────────────────────── 电子：圆木鼓与电影 ─────────────────────────
def _log(**hz):
    return [{"osc": "fm", **hz, "ops": [{"ratio": 1, "a": .001, "d": .5, "s": 0, "gate": False, "index": 1}, {"ratio": 1, "index": 2.6, "to": 0, "d": .13, "s": 0, "gate": False, "vel": 1.0, "key": 0},
                                        {"ratio": 3.5, "index": 1.3, "to": 0, "d": .03, "s": 0, "gate": False, "vel": 1.0, "key": 0}],
             "modenv": [_pd(12, .035), _pd(5, .3, 2.5)], "drive": 5, "env": _e(.42, .0008, .05, 3.5)},
            _wood(310, .05, -13), _nz(-22, .006, _bp(1800), _lp(5000), spread=0)]


_p("log_drum", "圆木鼓（amapiano）：敲木头的头，后面一截下滑的短低音；音高固定在 G1", *_log(hz=49), master_drive=3)
_p("log_drum_bass", "圆木鼓低音：同 log_drum，但跟音符音高走，写 amapiano 低音线用（31–48）", *_log(), master_drive=3)
PERC["log_drum_bass"]["range"] = (28, 52)
_p("impact", "电影撞击：低频爆点＋大鼓皮＋碎屑＋金属余响",
   _sn(36, 2.2, 0, _pd(24, .07), _pd(5, .6), drive=10, h=.05, curve=3.5), _skin(62, .9, -7, _pd(3, .3)), _nz(-7, 1.8, _lp(1100, 4), curve=6, spread=.9),
   _nz(-10, .03, _bp(2600, .1), _lp(9000)), _md(190, *_dense(70, 30, 31), 3.2, -13, a=.04, spread=.9, filter=_lp(5000, 4)), master_drive=3)
_p("metal_hit", "金属撞击（铁砧）：硬、亮、不成音高的几条泛音",
   _md(870, [1, 1.47, 2.09, 2.56, 3.39, 4.08, 5.33, 6.6, 8.1], [1, .9, .8, .9, .6, .6, .45, .35, .3], [.5, .8, 1, .9, .8, .7, .5, .4, .3], 1.3, 0, hard=.5, spread=.4),
   _md(215, [1, 1.71, 2.6], [1, .7, .5], [1, .7, .5], .12, -9), _nz(-8, .01, _hp(3000), _lp(13000)), master_drive=3)
_p("noise_tick", "噪声点：极短的高频沙点", _nz(0, .035, _hp(4500), _lp(13000), spread=.1, drive=12))
_p("snap", "响指：两下紧挨的脆响＋一点房间",
   _nz(-5, .006, _bp(2300, .4), spread=.05), _nz(0, .018, _bp(1950, .5), _lp(8000), at=.009, spread=.1), _md(1700, [1, 1.62, 2.4], [1, .8, .6], [1, .6, .4], .04, -8, at=.009),
   _nz(-15, .11, _bp(1800, .2), at=.014, spread=.8), master_drive=4)
_p("brush_sweep", "鼓刷扫：柔起柔收的沙沙声", _nz(0, .17, _bp(3600, .08), _hp(900), _lp(8500), a=.09, curve=2.5, spread=.4, color="pink"))
_p("brush_tap", "鼓刷点：钢丝散开落在鼓面上",
   _nz(0, .05, _hp(1500), _lp(9000), a=.002, spread=.3), _nz(-8, .13, _bp(3200, .1), _lp(8000), a=.004, spread=.4), _skin(188, .12, -8, hard=.35), master_drive=2)

# ───────────────────────── 中国锣鼓 ─────────────────────────
_LUO = [1, 1.51, 2.04, 2.63, 3.17, 3.86, 4.62, 5.48, 6.7, 8.1]
_p("daluo", "京剧大锣：一声“仓”，音高往下滑，亮度先涨后落",
   _md(292, _LUO, [1, .9, .85, .8, .7, .6, .55, .5, .4, .35], [1, .8, .8, .5, .4, .25, .2, .12, .08, .05], 1.7, 0, _pd(3.2, .5, 3), hard=.36),
   _md(900, *_dense(50, 9, 11, -.2), 1.3, 2, _pd(2.4, .5, 3), a=.075, spread=.6, filter=_lp(5600, 4)),
   _nz(-19, .02, _bp(700, .1), _lp(2500), spread=.1), master_drive=3)
_p("xiaoluo", "京剧小锣：一声“台”，音高往上扬",
   _md(815, _LUO[:8], [1, .85, .8, .7, .55, .5, .4, .35], [1, .6, .7, .5, .4, .3, .2, .15], .85, 0, _pd(-3.2, .2, 2.5), hard=.42),
   _md(2300, *_dense(44, 5, 12, -.3), .6, -5, _pd(-2.2, .2, 2.5), a=.03, spread=.5, filter=_lp(7000, 3)),
   _nz(-20, .008, _bp(2500), _lp(6500), spread=.1), master_drive=2)
_p("naobo", "铙钹：两片对击，“才”，嘶而不散",
   _md(480, *_dense(90, 24, 13, .05, -.25), 1.1, 0, hard=.55, spread=.5, filter=[_hp(500), _lp(11000)]),
   _nz(-6, .3, _hp(3800), _lp(12500), a=.002, spread=.5), _nz(-9, .012, _bp(2500, .1), spread=.2), master_drive=3)
_p("bangu", "板鼓（单皮鼓）：鼓心极小，“嗒”，干、硬、高",
   _md(640, [1, 1.52, 2.17, 2.9, 3.8], [1, .9, .7, .5, .4], [1, .9, .8, .5, .35], .075, 0, _pd(2.5, .01), hard=.55),
   _nz(-6, .009, _bp(2700, .15), _lp(9000), spread=.05), master_drive=4)
_p("tanban", "檀板：三片硬木合拢，“扎”，两次贴得很近的碰撞",
   _wood(1120, .05, 0, hard=.55), _wood(1210, .055, -1, hard=.55, at=.006), _nz(-6, .007, _bp(3300, .1), _lp(9500), spread=.05), _nz(-8, .008, _bp(3000, .1), _lp(9500), at=.006), master_drive=4)
_p("bangzi", "梆子：两根枣木相击，高、亮、有一点长音",
   _md(1650, [1, 1.38, 2.62, 4.3], [1, .7, .45, .25], [1, .55, .4, .2], .14, 0, hard=.5), _nz(-14, .004, _hp(3500), _lp(11000), spread=.05), master_drive=3)
_p("muyu", "木鱼：空腔两个共振峰，低的长、高的短",
   _md(510, [1, 2.16], [1, .6], [1, .75], .15, 0, _pd(.8, .02), hard=.45), _nz(-8, .025, _bp(510, .7), _lp(3000), spread=0), _nz(-11, .015, _bp(1100, .7), _lp(4000), spread=0), master_drive=2)
_p("tanggu", "堂鼓：中等大小，“咚”，皮声清楚",
   _sn(158, .5, -1, _pd(4, .03), _pd(1, .2)), _skin(165, .45, -3, _pd(1, .2)), _nz(-12, .02, _bp(1300, .1), _lp(4500)), _wood(690, .04, -17), master_drive=2)
_p("tanggu_rim", "堂鼓边击：木槌打鼓帮，木声带一点皮",
   _wood(960, .075, 0, hard=.55), _skin(210, .12, -11), _nz(-9, .008, _bp(3200), _lp(8500), spread=.05), master_drive=3)
_p("dagu", "中国大鼓：低而宽，皮声厚，余音一秒",
   _sn(62, 1.1, 0, _pd(6, .05), _pd(1.5, .35), drive=4), _skin(68, .85, -5, _pd(1.5, .35), hard=.5), _nz(-9, .08, _lp(700), spread=.25),
   _nz(-15, .014, _bp(1900), _lp(5500), spread=.1), _wood(600, .05, -19), master_drive=2)
_p("pengling", "碰铃：一对小铃差 6 Hz，清亮的拍音拖很久",
   _md(2510, [1, 2516 / 2510, 2.74, 2.7445, 5.2], [1, 1, .5, .5, .25], [1, .9, .3, .27, .1], 3.2, 0, hard=.42, spread=.15), _nz(-26, .003, _hp(5000), _lp(13000), spread=.05))
_p("tamtam", "低音大锣：先是一团低音，半秒后高频涌上来，再慢慢沉下去",
   _md(66, [1, 1.38, 1.83, 2.31, 2.9, 3.6, 4.4], [1, .95, .9, .8, .7, .6, .5], [1, .9, .8, .8, .6, .5, .4], 8, 0, _pd(.5, 1.5), hard=.45, spread=.4),
   _md(280, *_dense(60, 6, 21, -.2), 5.5, -2, a=.16, spread=.8, filter=_lp(2600, 3)),
   _md(1300, *_dense(80, 8, 22, -.15), 3.2, -3, a=.55, spread=.95, filter=_lp(6000, 5)),
   _nz(-14, .09, _lp(350), spread=.2))

# ───────────────────────── 爪哇甘美兰锣圈 ─────────────────────────
def _gong(hz, t60, beat, top=.3):
    """有乳突的铜锣：基音很强，两个相差 beat Hz 的基音造出 ombak（浪），泛音少而快灭"""
    return [_md(hz, [1, 1 + beat / hz, 2.0, 2.0 + beat / hz, 2.99, 4.1], [1, .95, .5, .45, .3, .2], [1, .8, top, top * .7, top * .4, top * .2], t60, 0, hard=.35, spread=.15),
            _nz(-20, .03, _bp(min(6 * hz, 2400), .1), _lp(min(12 * hz, 5000)), spread=.1)]


_p("gong_ageng", "大锣 gong ageng：深而慢的浪，一圈只响一次", *_gong(52, 9, 2.2, .45))
_p("kempul", "挂锣 kempul：比大锣高一截，短一些", *_gong(147, 3.2, 1.6))
_p("kenong", "坐锣 kenong：架在绳上，清楚、圆、有延音", *_gong(392, 2.4, 1.2, .35))
_p("kethuk", "闷小锣 kethuk：“嘟”，一碰就收", *_gong(277, .22, 0, .5), master_drive=2)
_p("kempyang", "高小锣 kempyang：轻、亮、短", *_gong(932, .7, 2.5, .3))

# ───────────────────────── 管弦与通用 GM 件的合成版 ─────────────────────────
_p("gran_cassa", "管弦大鼓：软槌，几乎没有起头，低频慢慢铺开",
   _sn(43, 2.3, 0, _pd(2, .1), a=.006, curve=3.5, drive=3), _skin(47, 1.4, -6, a=.004, hard=.35), _nz(-10, .16, _lp(260), a=.004, spread=.4), _nz(-20, .02, _bp(900), _lp(2500)))
_SW = {"a": .97, "acurve": -3, "d": 0, "s": 1, "r": 2.4, "rel": True, "curve": 4}
_swc = [{"to": "cutoff", "depth": 1.6, "a": 1, "acurve": -1, "s": 1, "r": 1.6, "rel": True}]
_p("sus_cymbal_roll", "悬挂镲滚奏：音长=渐强时长，越滚越亮，松开后自然散 2.4 秒",
   _nz(0, 0, _bp(3000, .05), _hp(700), _lp(11000, 3), spread=.9, modenv=_swc, lfo={"to": "amp", "rate": 15, "depth": .35, "shape": "drift"}) | {"env": _SW},
   {"osc": "square", "hz": 317, "ratios": [1, 1.34, 1.71, 2.13, 2.62, 3.17, 3.74, 4.41, 5.2, 6.13, 7.3, 8.6], "spread": .9, "level": -5, "filter": [_bp(3400, .05), _hp(900), _lp(11000, 3)],
    "modenv": _swc, "lfo": {"to": "amp", "rate": 12, "depth": .4, "shape": "drift"}, "env": _SW})
_p("hat_pedal", "脚踩镲：合上的一声“嚓”", {"osc": "square", "hz": 395, "ratios": [1, 1.483, 1.8, 2.546, 2.63, 3.897], "spread": .3, "filter": [_bp(8200, .1), _hp(5000), _lp(12000, 3)], "env": _e(.07, .003)},
   _nz(-5, .05, _bp(6000, .1), _hp(3500), a=.004))
_p("ride_bell", "镲帽：清楚的铃音", _md(980, [1, 1.52, 2.31, 3.07, 4.2, 5.6], [1, .8, .7, .5, .4, .3], [1, .8, .8, .5, .4, .3], 2.0, 0, hard=.45, spread=.4),
   _md(500, *_dense(60, 20, 41), 2.4, -8, spread=.6, filter=_hp(600)), _nz(-20, .008, _hp(5000), _lp(13000)))
_p("splash", "水镲：小而快散", _md(620, *_dense(90, 20, 42, .1), 1.0, 0, hard=.6, spread=.7, filter=_hp(700)), _nz(-3, .4, _hp(5000), _lp(14000), a=.002, spread=.7), master_drive=2)
_p("china", "中国镲：粗糙、发破、收得快", _md(300, *_dense(110, 34, 43, .1), 1.7, 0, hard=.6, spread=.7, drive=9, filter=_hp(400)), _nz(-4, .7, _bp(4200, .05), _hp(2000), a=.002, spread=.7), master_drive=4)
_p("tambourine", "铃鼓：皮一声，小镲片哗啦散开",
   _md(3900, *_dense(44, 3.4, 44, 0), .28, 0, a=.002, spread=.5), _nz(-2, .15, _hp(6000), _lp(14000), a=.003, lfo={"to": "amp", "rate": 45, "depth": .4, "shape": "sh"}), _skin(300, .06, -12), master_drive=2)
_p("jingle_bell", "雪橇铃：一把小铃先后响", _md(3100, *_dense(42, 3.6, 45, -.1), .5, 0, a=.004, spread=.6, lfo={"to": "amp", "rate": 24, "depth": .25, "shape": "sh"}),
   _md(3300, *_dense(42, 3.4, 46, -.1), .45, -3, a=.004, at=.028, spread=.6), _nz(-14, .1, _hp(7000), _lp(14000)))
_TRI = ([1, 2.41, 3.83, 5.2, 6.9], [1, .9, .8, .6, .45], [.55, 1, .8, .6, .35])
_p("triangle", "三角铁：开音，长而闪", _md(1510, *_TRI, 3.0, 0, hard=.45, spread=.3), _md(1514, *_TRI, 2.6, -7, hard=.45, spread=.5), _nz(-24, .003, _hp(6000), _lp(14000)))
_p("triangle_mute", "三角铁闷音：手握住", _md(1510, *_TRI, .13, 0, hard=.45, spread=.2), _nz(-18, .003, _hp(6000), _lp(14000)), master_drive=2)
_p("bell_tree", "风铃树：一串小铃从高到低扫下来",
   *[_md(6200 * 2 ** (-k / 9), [1, 2.72], [1, .4], [1, .2], .9, -3 - (k % 3), at=round(.055 * k + .012 * (k % 2), 3), pan=round(-.7 + 1.4 * k / 15, 2), hard=.45) for k in range(16)])
for _n, _hz, _t, _z in (("tom_high", 147, .4, "高嗵"), ("tom_mid", 118, .5, "中嗵"), ("tom_low", 92, .6, "低嗵"), ("tom_floor", 73, .8, "落地嗵")):
    _p(_n, f"{_z}：双面鼓皮，棍头清楚，略下滑", _sn(_hz, _t, 0, _pd(6, .03), _pd(1.5, .2), drive=2), _skin(_hz * 1.03, _t * .8, -7, _pd(1.5, .2)), _nz(-14, .02, _bp(2300, .05), _lp(6500)))


def _borrow(name, src, doc=None):
    """直接沿用 synth 里已有的预设（连同它的校准）"""
    PERC[name] = {**copy.deepcopy(PRESETS[src]), "cal": GAIN.get(src, 0.0)}
    if doc:
        PERC[name]["doc"] = doc


for _n in ("kick_808", "kick_909", "snare_808", "snare_909"):
    _borrow(_n, _n)
_BORROWED = {"kick_808", "kick_909", "snare_808", "snare_909", "kick", "kick_acoustic", "snare", "snare_electric"}
_borrow("kick", "kick_acoustic_ish")
_borrow("kick_acoustic", "kick_acoustic_ish")
_borrow("snare", "snare_acoustic")
_borrow("snare_electric", "snare_909", "电子军鼓：同 snare_909")

# 电平校准（python -m yue.perc --calibrate 生成）
CAL = {
    "taiko": -16.2, "taiko_large": -16.0, "shime_daiko": -9.7, "taiko_rim": -8.2, "tabla_na": -15.2, "tabla_tin":
    -15.3, "tabla_te": -6.5, "baya_ge": -17.9, "baya_ke": -6.6, "dhol_low": -16.3, "dhol_high": -8.2, "darbuka_dum":
    -13.4, "darbuka_tek": -12.6, "darbuka_ka": -7.6, "djembe_bass": -12.7, "djembe_tone": -10.3, "djembe_slap":
    -10.7, "dundun": -16.7, "conga_slap": -8.0, "conga_high": -11.8, "conga_low": -11.9, "conga_mute": -7.2,
    "bongo_high": -9.6, "bongo_low": -10.6, "timbale_high": -13.3, "timbale_low": -13.7, "timbale_shell": -10.4,
    "tamborim": -8.1, "tambora": -14.8, "tambora_rim": -6.8, "cajon_bass": -10.8, "cajon_slap": -7.3, "surdo":
    -15.5, "surdo_mute": -10.6, "agogo_high": -12.5, "agogo_low": -12.5, "mambo_bell": -12.5, "cha_bell": -12.5, "cabasa": -3.7, "maracas": -5.5,
    "guiro_short": -3.3, "guiro_long": -7.0, "clave": -11.7, "woodblock_high": -7.7, "woodblock_low": -7.8,
    "castanets": -7.2, "cuica": -8.9, "vibraslap": -5.8, "whistle": -22.0, "log_drum": -15.0, "log_drum_bass":
    -16.3, "impact": -16.3, "metal_hit": -18.8, "noise_tick": -6.5, "snap": -2.9, "brush_sweep": -5.1, "brush_tap":
    -7.3, "daluo": -18.4, "xiaoluo": -17.0, "naobo": -17.9, "bangu": -6.9, "tanban": -8.2, "bangzi": -11.4, "muyu":
    -9.0, "tanggu": -16.2, "tanggu_rim": -7.1, "dagu": -16.5, "pengling": -19.7, "tamtam": -17.3, "gong_ageng":
    -15.8, "kempul": -18.4, "kenong": -18.8, "kethuk": -12.8, "kempyang": -16.6, "gran_cassa": -14.7,
    "sus_cymbal_roll": -13.4, "hat_pedal": -2.9, "ride_bell": -18.1, "splash": -17.2, "china": -21.0, "tambourine":
    -14.4, "jingle_bell": -16.4, "triangle": -20.7, "triangle_mute": -11.1, "bell_tree": -18.4, "tom_high": -14.6,
    "tom_mid": -15.4, "tom_low": -15.7, "tom_floor": -15.9}
for _k, _v in CAL.items():
    if _k in PERC:
        PERC[_k]["cal"] = _v


# ───────────────────────── 校准与自测 ─────────────────────────
def _hit(name, vel=.7, seed=0, patch=None):
    dur = 2.0 if name in ("sus_cymbal_roll",) else .4
    lo, hi = PERC[name]["range"]
    return synth(patch or PERC[name]).render(Note(0.0, dur, curve(float((lo + hi) // 2)), vel), SR, np.random.default_rng(seed))


def _calibrate():
    import textwrap
    g = {}
    for k in PERC:
        if k in _BORROWED:
            continue
        p = {**PERC[k], "cal": 0.0}
        L = np.mean([loudness(_hit(k, seed=s, patch=p)) for s in range(3)])
        pk = max(20 * math.log10(np.abs(_hit(k, v, s, p)).max()) for v in (.7, 1.0) for s in range(3))
        g[k] = round(float(max(min(-18 - L, -.6 - pk), -20.5 - L)), 1)      # 力度 1.0 也不削顶；极短的声音最多低 2.5 LU
    body = textwrap.fill(", ".join(f'"{k}": {v}' for k, v in g.items()), 116, break_long_words=False, initial_indent="    ", subsequent_indent="    ")
    src = open(__file__, encoding="utf-8").read()
    i = src.index("\nCAL = {") + 1
    j = src.index("}", i) + 1
    open(__file__, "w", encoding="utf-8", newline="\n").write(src[:i] + "CAL = {\n" + body + "}" + src[j:])
    print("已写回 CAL，共", len(g), "件")


def _spec(x, t0, t1):
    s = x[int(t0 * SR):int(t1 * SR)].mean(1).astype(float)
    n = 1 << 17
    return np.fft.rfftfreq(n, 1 / SR), np.abs(np.fft.rfft(s * np.hanning(len(s)), n))


def _cent(x, t0=0.0, t1=.15, pw=2):
    """频谱重心，Hz；pw=2 按能量，pw=1 按幅度（低音鼓的槌头声能量很小，要按幅度才看得出）"""
    f, S = _spec(x, t0, min(t1, len(x) / SR))
    return float((f * S ** pw).sum() / (S ** pw).sum())


def _peak(x, t0, t1, lo, hi):
    f, S = _spec(x, t0, t1)
    m = (f >= lo) & (f <= hi)
    return float(f[m][np.argmax(S[m])])


def _test():
    import time
    from .patterns import DRUMS
    t0, bad = time.time(), []

    def ck(name, msg, ok):
        if not ok:
            bad.append(name)
        print(f"  {'通过' if ok else '失败'}  {name}：{msg}")
    need = {d.synth for d in DRUMS.values() if not d.exact}
    alls = {d.synth for d in DRUMS.values()}
    ck("覆盖", f"exact=False 共 {len(need)} 个，缺 {sorted(need - set(PERC))}；全部鼓件缺 {sorted(alls - set(PERC) - set(PRESETS))}", need <= set(PERC))
    Ls, pk1, rise, dark = {}, {}, {}, []
    nan, same, var = [], [], {}
    for k in PERC:
        a, b, soft, hard = _hit(k), _hit(k), _hit(k, .3), _hit(k, 1.0)
        if not all(np.isfinite(y).all() for y in (a, soft, hard)):
            nan.append(k)
        if not np.array_equal(a, b):
            same.append(k)
        Ls[k] = loudness(a)
        var[k] = np.ptp([Ls[k], loudness(_hit(k, seed=1)), loudness(_hit(k, seed=2))])
        pk1[k] = 20 * math.log10(max(np.abs(a).max(), np.abs(hard).max()))
        w = (1.2, 2.2) if k == "sus_cymbal_roll" else (0, .3)
        pad = np.zeros((0 if k == "sus_cymbal_roll" else int(.15 * SR), 2))     # 前面垫静音，让窗的中心落在击点上，否则槌头声被窗压没
        c0, c1 = (_cent(np.concatenate([pad, y]), *w, pw=1) for y in (soft, hard))
        rise[k] = c1 / c0
        if not c1 > c0 * 1.03:
            dark.append(f"{k} {c0:.0f}→{c1:.0f}")
    v = np.array(list(Ls.values()))
    out = [f"{k} {x:.1f}" for k, x in Ls.items() if abs(x + 18) > 3]
    ck("无 NaN/Inf", nan or f"{len(PERC)} 件", not nan)
    ck("两次渲染逐样本相同", same or f"{len(PERC)} 件", not same)
    ck("电平", f"{v.min():.1f} … {v.max():.1f} LUFS，平均 {v.mean():.1f}，超出 -18±3 的 {out}", not out)
    own = {k: x for k, x in pk1.items() if k not in _BORROWED}
    m = max(var, key=var.get)
    ck("连打响度起伏", f"最大 {m} {var[m]:.1f} LU", var[m] < 3)
    m = max(own, key=own.get)
    ck("不削顶（力度 0.7 与 1.0）", f"自写配方最高 {m} {own[m]:.1f} dBFS，过 0 的 {[k for k, x in own.items() if x >= 0]}；沿用预设最高 {max(pk1[k] for k in _BORROWED):.1f} dBFS", own[m] < 0)
    ck("力度越大越亮（0.3→1.0 频谱重心）", f"中位数 ×{np.median(list(rise.values())):.2f}，涨幅不到 3% 的 {dark}", not [d for d in dark if d.split()[0] not in _BORROWED])

    print("乐器特征")
    x = _hit("daluo")
    p0, p1 = _peak(x, 0, .08, 250, 400), _peak(x, .6, .9, 250, 400)
    ck("大锣下滑", f"{p0:.0f}→{p1:.0f} Hz（{12 * math.log2(p1 / p0):+.1f} 半音）", p1 < p0 * .93)
    x = _hit("xiaoluo")
    p0, p1 = _peak(x, 0, .05, 600, 1000), _peak(x, .3, .5, 600, 1000)
    ck("小锣上扬", f"{p0:.0f}→{p1:.0f} Hz（{12 * math.log2(p1 / p0):+.1f} 半音）", p1 > p0 * 1.07)
    for k, ws in (("daluo", ((0, .03), (.06, .16), (.9, 1.2))), ("tamtam", ((0, .1), (.5, .9), (4, 5)))):
        c = [_cent(_hit(k), *w) for w in ws]
        ck(f"{k} 先变亮再变暗", " → ".join(f"{q:.0f}" for q in c) + " Hz", c[1] > c[0] * 1.15 and c[2] < c[1])
    x = _hit("tabla_na")
    r = [_peak(x, .02, .3, 294 * n * .94, 294 * n * 1.06) / 294 for n in (1, 2, 3, 4, 5)]
    ck("tabla na 近谐波", ":".join(f"{q:.2f}" for q in r), all(abs(q / n - 1) < .015 for n, q in enumerate(r, 1)))
    x = _hit("baya_ge")
    p0, p1 = _peak(x, 0, .08, 60, 160), _peak(x, .2, .35, 60, 160)
    ck("baya ge 上滑", f"{p0:.0f}→{p1:.0f} Hz", p1 > p0 * 1.2)
    x = _hit("log_drum")
    p0, p1 = _peak(x, .02, .1, 35, 130), _peak(x, .25, .45, 35, 130)
    ck("log drum 下滑且短", f"{p0:.0f}→{p1:.0f} Hz，长 {len(x) / SR:.2f} s", p1 < p0 * .93 and len(x) / SR < .7)
    x = synth(PERC["log_drum_bass"]).render(Note(0.0, .4, curve(36.0), .7), SR, np.random.default_rng(0))
    p1 = _peak(x, .3, .45, 40, 100)
    ck("log_drum_bass 跟音高", f"C2 实测 {p1:.1f} Hz（应为 65.4）", abs(p1 / 65.41 - 1) < .03)
    c = [_cent(_hit(k)) for k in ("darbuka_dum", "darbuka_ka", "darbuka_tek")]
    ck("darbuka dum/ka/tek 重心", " / ".join(f"{q:.0f}" for q in c) + " Hz", c[0] * 3 < c[1] and c[1] * 1.3 < c[2])
    c = [_cent(_hit(k)) for k in ("djembe_bass", "djembe_tone", "djembe_slap")]
    ck("djembe bass/tone/slap 重心", " / ".join(f"{q:.0f}" for q in c) + " Hz", c[0] * 2 < c[1] and c[1] * 1.5 < c[2])
    x = _hit("muyu")
    p0, p1 = _peak(x, 0, .1, 300, 750), _peak(x, 0, .1, 850, 1500)
    f, S = _spec(x, 0, .1)
    dip = np.median(S[(f > 650) & (f < 900)]) / min(S[np.searchsorted(f, p0)], S[np.searchsorted(f, p1)])
    ck("木鱼两个共振峰", f"{p0:.0f} 与 {p1:.0f} Hz，中间谷低 {-20 * math.log10(dip):.0f} dB", dip < .5)
    from scipy.signal import butter, sosfiltfilt
    x = _hit("pengling").mean(1).astype(float)
    e = np.abs(sosfiltfilt(butter(4, (2300, 2700), "band", fs=SR, output="sos"), x))
    e = sosfiltfilt(butter(2, 30, fs=SR, output="sos"), e)[int(.1 * SR):int(1.6 * SR)]
    e = e * np.exp(np.arange(len(e)) / SR * 6.9 / 3.2)
    E = np.abs(np.fft.rfft((e - e.mean()) * np.hanning(len(e)), 1 << 19))
    fb = np.fft.rfftfreq(1 << 19, 1 / SR)
    m = (fb > 2) & (fb < 20)
    ck("碰铃拍音", f"{fb[m][np.argmax(E[m])]:.1f} Hz（应为 6）", abs(fb[m][np.argmax(E[m])] - 6) < .7)
    q = {k: _peak(_hit(k), .05, .35, 30, 400) for k in ("taiko_large", "dagu", "taiko", "tanggu", "shime_daiko")}
    ck("鼓的大小顺序", "，".join(f"{k} {z:.0f}" for k, z in q.items()) + " Hz", list(q.values()) == sorted(q.values()))
    print(f"{'全部通过' if not bad else '失败：' + '、'.join(bad)}；{len(PERC)} 件；用时 {time.time() - t0:.1f} 秒")
    return not bad


def _doc():
    print("# 打击乐器合成配方\n\n名|说明\n-|-")
    for k, p in PERC.items():
        print(f"{k}|{p['doc']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--calibrate" in sys.argv:
        _calibrate()
    elif "--doc" in sys.argv:
        _doc()
    else:
        sys.exit(0 if _test() else 1)
