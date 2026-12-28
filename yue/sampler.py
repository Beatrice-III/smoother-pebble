"""SF2/SF3 采样器：逐音独立的音高/强弱/明暗曲线、真连奏、微分音。

    from yue.sampler import sf
    vln = sf("violin")                       # GM 英文名、别名、音色库自己的名字、或程序号 0..127
    kit = sf("std_kit")                      # 鼓组（bank 128），音高用 DRUM_KEYS["kick"] 等
    pad = sf("strings", font="别的音色库.sf2", attack=0.4, width=1.2)

命令行：python -m yue.sampler --test | --doc | --list [音色库路径]
"""
import difflib
import io
import mmap
import re
import struct
import sys
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np
from numba import njit

from . import calibrate
from .env import cache_dir
from .grid import YueError
from .instruments import BY_GM, INSTR, Instr, InstrError, _norm, instr
from .ir import SR, Note, curve

FONTS = {
    "gu": Path(__file__).resolve().parent / "assets" / "GeneralUser-GS.sf2",
}

# ───────────────────────── 名字 ─────────────────────────
# 乐器名、音域、族都来自 instruments.py；这里只剩鼓组
GM = [(x.name, x.range, x.best, x.family) for _, x in sorted(BY_GM.items())]
ALIASES = {a: x.gm for x in INSTR.values() if x.real and not x.bank for a in x.aliases}
KITS = {"std_kit": 0, "standard_kit": 0, "drums": 0, "drum_kit": 0, "kit": 0, "room_kit": 8, "power_kit": 16, "rock_kit": 16,
        "electronic_kit": 24, "808_kit": 25, "tr808": 25, "tr_808_kit": 25, "dance_kit": 26, "jazz_kit": 32, "brush_kit": 40,
        "orchestra_kit": 48, "orchestral_kit": 48}
DRUM_KEYS = {"kick2": 35, "kick": 36, "sidestick": 37, "rim": 37, "snare": 38, "clap": 39, "snare2": 40, "floor_tom": 41,
             "hihat": 42, "hihat_closed": 42, "floor_tom2": 43, "hihat_pedal": 44, "low_tom": 45, "hihat_open": 46, "mid_tom2": 47,
             "mid_tom": 48, "crash": 49, "high_tom": 50, "ride": 51, "china": 52, "ride_bell": 53, "tambourine": 54, "splash": 55,
             "cowbell": 56, "crash2": 57, "vibraslap": 58, "ride2": 59, "bongo_high": 60, "bongo_low": 61, "conga_mute": 62,
             "conga_high": 63, "conga_low": 64, "timbale_high": 65, "timbale_low": 66, "agogo_high": 67, "agogo_low": 68,
             "cabasa": 69, "maracas": 70, "whistle_short": 71, "whistle_long": 72, "guiro_short": 73, "guiro_long": 74,
             "claves": 75, "woodblock_high": 76, "woodblock_low": 77, "cuica_mute": 78, "cuica_open": 79, "triangle_mute": 80,
             "triangle_open": 81, "shaker": 82}

# 每族的连奏默认值：交叉淡化秒数
_SHIFT = {(0, 31): -24}          # 吉他泛音的采样比键号高两个八度响；写的是实际发声的音，所以取低两个八度的键
_ALONE = {(0, 60)}               # 音色库的圆号是四支叠成的一组，几份录音互相打拍；写一支就只用最响的那一支
_FROM = {(0, 43): 31}            # 低音提琴 F#1 以下那份采样各分音对不到一个音高上，用上面一份移下来
_FLAT = np.zeros(2, np.float32)
_LEGATO = {"bowed": .07, "voice": .08, "choir": .08, "winds": .04, "brass": .045, "bellows": .035, "synth": .05, "organ": .02, "keys": .02,
           "harpsichord": .02, "plucked": .025, "bass": .02, "mallet": .015, "timpani": .015, "drums": .01}

# 独奏的弓弦、管、人声：音高怎么动只听演奏层的。采样里录进去的揉弦先抹平，慢吞吞的起音先跳过（慢起弦乐、震音弦乐本来就要慢）
_SOLO, _PROMPT, _SLOW = ("bowed", "winds", "brass", "voice"), ("bowed", "winds", "brass", "voice", "choir", "bellows"), {44, 49}

# 没有校准表的音色库才用得到：多层/带固定音的音色，两种测音高的办法都会被骗，不做音准校正（实测校正后反而更偏）
_NOFIX = {75, 76, 82, 83, 98, 109}
_DECAY = {"plucked", "keys", "harpsichord", "bass", "mallet", "timpani"}      # 自然衰减类：tie = 击勾弦，更暗、再多跳 80 ms

# 力度→明暗的个体系数：各音色自带的力度层深浅不一，按“pp 到 ff 高频多出几 dB”量过后补齐（见 tests/test_sound.py）；没列的是 1
_V2B = {(0, 4): 0.3, (0, 7): 2.5, (0, 13): 0, (0, 14): 2.5, (0, 15): 2.4, (0, 20): 1.8, (0, 23): 1.7, (0, 24): 1.6, (0, 27): 1.3, (0, 28): 2.5, (0, 29): 2.4, (0, 30): 2.5,
        (0, 31): 2.5, (0, 32): 1.4, (0, 35): 2.5, (0, 39): 0, (0, 40): 2, (0, 43): 1.4, (0, 44): 1.6, (0, 45): 1.9, (0, 46): 1.9, (0, 48): 2.1, (0, 49): 1.5,
        (0, 55): 1.4, (0, 56): 2.5, (0, 57): 2.5, (0, 58): 2.5, (0, 61): 2.5, (0, 64): 1.4, (0, 68): 1.3, (0, 70): 2.5, (0, 88): 2.5, (0, 92): 2.5, (0, 93): 0.1,
        (0, 97): 1.5, (0, 102): 1.4, (0, 104): 1.9, (0, 107): 2.5, (0, 110): 2.2, (0, 112): 2.5, (0, 114): 2.4, (0, 117): 2.5, (0, 119): 2.5, (0, 120): 2.5,
        (0, 121): 2.5, (0, 123): 2.5, (0, 124): 2.5}
_REL = {(0, 4): .3}                                     # 松键后落 60 dB 的秒数：罗兹的止音器没有那么利落

# 采样缺了弦体的拨弦乐器：另垫一层算出来的弦（拨弦模型），采样留着出音头。(这个音以下全垫, 这个音以上不垫, 采样让几 dB, 音色层)。
# 量过：三味线采样往低处移调，基频比最强的分音低 44 dB，0.4 秒掉 22 dB；日本筝低音区基频低 24 dB；西塔尔当坦布拉，1.4 秒就掉了 22 dB，而真琴的弦要连绵不断
_ks = lambda decay, damp, pos, pick, rel, *peaks: [{"osc": "pluck", "decay": decay, "damp": damp, "pos": pos, "pick": pick, "filter": [{"type": "peak", "cutoff": f, "res": .2, "gain": g} for f, g in peaks], "env": {"a": .0008, "r": rel}}]
_BODY = {106: (60, 74, -5, _ks(2.4, .34, .19, .6, .12, (190, 4))), 107: (57, 71, -4, _ks(5.5, .26, .17, .6, .5, (160, 3))), "tanpura": (72, 84, -5, _ks(17, .12, .28, .55, 1.2, (900, 3)))}

# 参数：默认, 下限, 上限, 单位, 说明（None = 用音色库原值）
PARAMS = {
    "gain": (0.0, -60, 24, "dB", "整体音量"),
    "tune": (0.0, -1200, 1200, "cents", "整体微调"),
    "bright": (0.0, -1, 1, "", "整体明暗，与音符的 bright 曲线相加"),
    "attack": (None, 0, 10, "s", "起音时间（只能让采样自带的起音更慢）"),
    "start": (0.0, 0, 2, "s", "从采样内部这么靠后处开始放：削掉慢起音/拨弦噪声"),
    "decay": (None, .005, 120, "s", "从峰值下落 60 dB 所需时间"),
    "sustain": (None, 0, 1, "", "保持段电平（线性，1=不衰减）"),
    "release": (None, .005, 30, "s", "松开后下落 60 dB 所需时间"),
    "cutoff": (None, 40, 20000, "Hz", "二阶低通截止"),
    "resonance": (None, 0, 30, "dB", "低通共振"),
    "vel_to_gain": (1.0, 0, 2, "", "力度→响度的程度，0=力度不影响响度"),
    "vel_to_bright": (1.0, 0, 3, "", "力度→明暗的程度，vel=0.7 为中性"),
    "lfo": (1.0, 0, 3, "", "音色自带颤音/震音的深度倍数；乐句自己写颤音时设 0"),
    "width": (1.0, 0, 2, "", "立体声宽度，0=单声道"),
    "legato": (None, .003, .5, "s", "连奏（tie）交叉淡化长度"),
    "glide": (None, 0, 1, "s", "连奏时从前一音滑到本音的时间，默认为 legato 的 0.6"),
    "intonation": (1.0, 0, 1, "", "照校准表修正采样音准的程度，0=音色库原样"),
    "even": (1.0, 0, 1, "", "照校准表把各音区、各力度的响度找平的程度，0=音色库原样"),
    "still": (None, 0, 1, "", "抹平采样里录进去的揉弦：独奏的弓弦、管、人声默认 1（揉不揉、揉多深由演奏法说了算），0=保留录音里的"),
    "humanize": (1.0, 0, 3, "", "同音反复时的微小差异（起点/失谐/明暗/响度）"),
}


def _near(name, pool, n=5):
    pool = list(dict.fromkeys(pool))
    m = difflib.get_close_matches(name, pool, n, .5)
    return m or sorted(pool, key=lambda s: -difflib.SequenceMatcher(None, name, s).ratio())[:n]


def _check(params):
    for k, v in params.items():
        if k not in PARAMS:
            raise YueError(f"采样器没有参数 {k!r}；最接近：{', '.join(_near(k, PARAMS, 3))}。全部参数：{', '.join(PARAMS)}")
        d, lo, hi, unit, doc = PARAMS[k]
        if v is None and d is None:
            continue
        if not isinstance(v, (int, float, np.number)) or not lo <= v <= hi:
            raise YueError(f"采样器参数 {k}={v!r} 不合法：应是 {lo}..{hi} {unit} 之间的数（{doc}）")


# ───────────────────────── SF2/SF3 解析 ─────────────────────────
_GEN0 = {8: 13500, 21: -12000, 23: -12000, 25: -12000, 26: -12000, 27: -12000, 28: -12000, 30: -12000, 33: -12000, 34: -12000,
         35: -12000, 36: -12000, 38: -12000, 46: -1, 47: -1, 56: 100, 58: -1}
_INST_ONLY = {0, 1, 2, 3, 4, 12, 45, 46, 47, 50, 54, 57, 58}   # 只在乐器层有效
_VEL2ATT = ((0x0502, 48, 0), 960)
_T = dict(
    phdr=[("name", "S20"), ("prog", "<u2"), ("bank", "<u2"), ("bag", "<u2"), ("x", "<u4", 3)],
    bag=[("gen", "<u2"), ("mod", "<u2")],
    mod=[("src", "<u2"), ("dst", "<u2"), ("amt", "<i2"), ("asrc", "<u2"), ("tr", "<u2")],
    gen=[("op", "<u2"), ("v", "<i2")],
    inst=[("name", "S20"), ("bag", "<u2")],
    shdr=[("name", "S20"), ("start", "<u4"), ("end", "<u4"), ("ls", "<u4"), ("le", "<u4"), ("rate", "<u4"), ("root", "u1"),
          ("corr", "i1"), ("link", "<u2"), ("type", "<u2")])


def _name(b):
    return b.split(b"\0")[0].decode("latin1").strip()


def _concave(x):
    return 1.0 if x >= 1 else min(1.0, -40 * np.log10(max(1e-9, 1 - x)) / 96)


def _mod_src(src, key, vel):
    """调制源 → 数值。CC 取静止时的值（调制轮 0，音量/表情满，70-79 居中）。"""
    if src == 0:
        return 1.0
    i = src & 127
    if src & 128:
        x = {7: 127, 11: 127, 10: 64, 8: 64}.get(i, 64 if 70 <= i <= 79 else 0) / 127
    else:
        x = {2: vel / 127, 3: key / 127, 14: .5}.get(i, 0.0)
    neg, bip, typ = src >> 8 & 1, src >> 9 & 1, src >> 10

    def shape(u):
        return u if typ == 0 else _concave(u) if typ == 1 else 1 - _concave(1 - u) if typ == 2 else float(u >= .5)
    if neg:
        x = 1 - x
    if not bip:
        return shape(x)
    x = 2 * x - 1
    return np.sign(x) * shape(abs(x))


class Font:
    """一个音色库。样本按需读取，内存里只留最近用到的 CACHE_MB。"""
    CACHE_MB = 96

    def __init__(self, path):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"找不到音色库 {path}；不写 font 就用自带的 GeneralUser GS，也可以写 font=某个 .sf2/.sf3 的路径")
        self.path, self._lock, self._smp = path, threading.Lock(), OrderedDict()
        with open(path, "rb") as f:
            self.mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        m = self.mm
        if m[:4] != b"RIFF" or m[8:12] != b"sfbk":
            raise YueError(f"{path} 不是 SF2/SF3 文件")
        ch, p = {}, 12
        while p + 8 <= len(m):
            n = struct.unpack("<I", m[p + 4:p + 8])[0]
            if m[p:p + 4] == b"LIST":
                q = p + 12
                while q + 8 <= p + 8 + n:
                    k = struct.unpack("<I", m[q + 4:q + 8])[0]
                    ch[m[q:q + 4].decode()] = (q + 8, k)
                    q += 8 + k + (k & 1)
            p += 8 + n + (n & 1)

        def tab(c, t):
            o, k = ch[c]
            dt = np.dtype(_T[t])
            return np.frombuffer(m[o:o + k // dt.itemsize * dt.itemsize], dt)
        self.smpl = ch["smpl"][0]
        self.shdr = tab("shdr", "shdr")
        self._p = (tab("pbag", "bag"), tab("pgen", "gen"), tab("pmod", "mod"))
        self._i = (tab("ibag", "bag"), tab("igen", "gen"), tab("imod", "mod"))
        ph, self._inst = tab("phdr", "phdr"), tab("inst", "inst")
        self.presets = {}
        for a, b in zip(ph[:-1], ph[1:]):
            self.presets.setdefault((int(a["bank"]), int(a["prog"])), (_name(a["name"]), int(a["bag"]), int(b["bag"])))
        self._regions, self._dev, self._wob = {}, {}, {}

    def wobble(self, i, root, G):
        """采样 i 每 2 毫秒的实际音高比标称高多少半音：→ (每格几个样本, 曲线)；跟踪不了的给一格 0"""
        k = (i, root)
        if k not in self._wob:
            h = self.shdr[i]; _, raw, ls, le, _ = self.sample(i, G); d = raw[PAD:PAD + le] if le else raw[PAD:len(raw) - PAD]
            self._wob[k] = _track_pitch(d, int(h["rate"]), 440 * 2**((root - int(h["corr"]) / 100 - 69) / 12), ls, le)
        return self._wob[k]

    def dev(self, i, root, G):
        """采样 i 在根音 root 下的固有音准偏差（cents）"""
        k = (i, root)
        if k not in self._dev:
            h = self.shdr[i]
            _, raw, ls, le, spos = self.sample(i, G)
            f0 = 440 * 2**((root - int(h["corr"]) / 100 - 69) / 12)
            self._dev[k] = _sample_dev(raw[PAD:len(raw) - PAD], int(h["rate"]), f0, ls, le, spos)
        return self._dev[k]

    @staticmethod
    def _zones(tabs, b0, b1, last):
        """→ [(gens, mods)]，全局区已并入各局部区；last=结尾生成器（41 乐器 / 53 采样）"""
        bag, gen, mod = tabs
        glob, out = ({}, {}), []
        for b in range(b0, b1):
            g = {}
            for r in gen[bag["gen"][b]:bag["gen"][b + 1]]:
                g[int(r["op"])] = int(r["v"])
            md = {(int(r["src"]), int(r["dst"]), int(r["asrc"])): int(r["amt"]) for r in mod[bag["mod"][b]:bag["mod"][b + 1]]}
            if last not in g:
                if b == b0:
                    glob = (g, md)
                continue
            out.append(({**glob[0], **g}, {**glob[1], **md}))
        return out

    def regions(self, bank, prog):
        """展平成 [(klo,khi,vlo,vhi,gens,inst_mods,preset_mods)]"""
        if (bank, prog) not in self._regions:
            def rng(g, op):
                v = g.get(op)
                return (0, 127) if v is None else (v & 127, v >> 8 & 127)
            res = []
            _, b0, b1 = self.presets[bank, prog]
            for pg, pm in self._zones(self._p, b0, b1, 41):
                i = pg[41]
                for ig, im in self._zones(self._i, int(self._inst["bag"][i]), int(self._inst["bag"][i + 1]), 53):
                    if self.shdr["type"][ig[53]] & 0x8000:
                        continue
                    (a, b), (c, d) = rng(pg, 43), rng(ig, 43)
                    (e, f), (g, h) = rng(pg, 44), rng(ig, 44)
                    k0, k1, v0, v1 = max(a, c), min(b, d), max(e, g), min(f, h)
                    if k0 > k1 or v0 > v1:
                        continue
                    G = dict(_GEN0)
                    G.update({k: v for k, v in ig.items() if k not in (43, 44)})
                    for k, v in pg.items():
                        if k not in (41, 43, 44) and k not in _INST_ONLY:
                            G[k] = G.get(k, 0) + v
                    res.append((k0, k1, v0, v1, G, {_VEL2ATT[0]: _VEL2ATT[1], **im}, pm))
            self._regions[bank, prog] = res
        return self._regions[bank, prog]

    def _pcm(self, i):
        h = self.shdr[i]
        a, b = int(h["start"]), int(h["end"])
        if not h["type"] & 0x10:
            return np.frombuffer(self.mm, "<i2", b - a, self.smpl + 2 * a)
        f = cache_dir() / f"{self.path.stem}-{self.path.stat().st_size}" / f"{i}.npy"
        if f.exists():
            return np.load(f)
        import soundfile
        d, _ = soundfile.read(io.BytesIO(self.mm[self.smpl + a:self.smpl + b]), dtype="int16")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{i}.{threading.get_ident()}.tmp.npy")
        np.save(tmp, d)
        try:
            tmp.replace(f)
        except OSError:          # 另一个进程刚写好同一个文件
            tmp.unlink(missing_ok=True)
        return d

    def sample(self, i, G):
        """→ (循环展开的数据, 原始数据, ls, le, sustain_pos)；数据两端各补 PAD 个点"""
        h = self.shdr[i]
        base = 0 if h["type"] & 0x10 else int(h["start"])
        ls = int(h["ls"]) - base + G.get(2, 0) + 32768 * G.get(45, 0)
        le = int(h["le"]) - base + G.get(3, 0) + 32768 * G.get(50, 0)
        end = G.get(1, 0) + 32768 * G.get(12, 0)
        key = (i, ls, le, end, G.get(54, 0) & 3 == 1)
        with self._lock:
            if key in self._smp:
                self._smp.move_to_end(key)
                return self._smp[key]
            d = self._pcm(i)
            if end < 0:
                d = d[:end]
            looped, z = 0 <= ls < le - 1 and le <= len(d), np.zeros(PAD, np.int16)
            ext = np.concatenate([z, d[:le], np.resize(d[ls:le], 2 * PAD)]) if looped else None
            raw = ext if looped and G.get(54, 0) & 3 == 1 else np.concatenate([z, d, z])
            if not looped:
                ls, le, ext = 0, 0, raw
            v = (ext, raw, ls, le, _sustain_pos(d, int(h["rate"]), ls, le))
            self._smp[key] = v
            while sum(x[0].nbytes + (x[1].nbytes if x[1] is not x[0] else 0) for x in self._smp.values()) > self.CACHE_MB * 2**20 and len(self._smp) > 1:
                self._smp.popitem(last=False)
            return v


def _sustain_pos(d, rate, ls, le):
    """起音瞬态结束、进入稳态的位置（样本数）：连奏从这里接"""
    w = max(1, rate // 100)
    n = min(len(d), int(1.5 * rate)) // w
    if n < 4:
        return 0
    r = np.sqrt((d[:n * w].astype(np.float32).reshape(n, w)**2).mean(1))
    r = np.convolve(r, np.ones(3) / 3, "same")
    ref = np.median(r[n // 3:]) if le else r.max()
    p = (int(np.argmax(r >= .85 * ref)) + 2) * w
    return min(p, max(ls, w)) if le and ls < rate // 4 else min(p, len(d) // 2)


def _head(d, rate, le):
    """起音爬到离稳定音量 4 dB 以内的位置（样本数）"""
    w = max(1, rate // 200); n = min(len(d), int(1.5 * rate)) // w
    if n < 8: return 0
    r = np.convolve(np.sqrt((d[:n * w].astype(np.float32).reshape(n, w)**2).mean(1)), np.ones(3) / 3, "same")
    return int(np.argmax(r >= .63 * np.percentile(r, 85))) * w


def _track_pitch(d, rate, f0, ls, le):
    """→ (每格样本数, 每格比 f0 高多少半音)。各分音解调后看相位转速，按能量合起来：先只用低分音跟个大概，再跟着这条线解调，用全部分音量准。
    循环的采样把循环接上再量，接缝处也准"""
    hop = max(1, rate // 500); T = min(max(3 / f0, .02), 16 / f0); W = int(T * rate) // 2 * 2; none = hop, np.zeros(2, np.float32)
    d = d[:int(8 * rate)] if not le else d; n = (len(d) + W // 2) // hop; w = np.hanning(W).astype(np.float32)
    if n < 12: return none
    y = np.concatenate([np.zeros(W // 2, np.float32), d.astype(np.float32), np.resize(d[ls:le], 2 * W).astype(np.float32) if le else np.zeros(2 * W, np.float32)])
    c = np.zeros(n - 1)
    for wide in (1.1, 9):
        ph = 2 * np.pi * f0 / rate * np.cumsum(2 ** (np.interp(np.arange(len(y)) - W // 2, (np.arange(n - 1) + .5) * hop, c) / 12)); num = den = 0.0
        for h in range(1, 9):
            if f0 * h > .42 * rate or h > 1 and .06 * f0 * h * T > wide: break
            z = np.lib.stride_tricks.sliding_window_view((y * np.exp(-1j * h * ph)).astype(np.complex64), W)[:n * hop:hop] @ w; q = z[1:] * np.conj(z[:-1])
            e = np.abs(q) * h; num, den = num + 12 * np.log2(np.maximum(1 + np.angle(q) / (2 * np.pi * hop / rate) / (f0 * h), .5)) * e, den + e
        ok = den > 1e-4 * den.max()
        if den.max() <= 0 or ok.sum() < 12: return none
        c = np.interp(np.arange(n - 1), np.flatnonzero(ok), (c + num / np.maximum(den, 1e-20))[ok]); c = np.convolve(np.pad(c, 2, "edge"), np.ones(5) / 5, "valid")
        if np.abs(np.median(c)) > .6 or np.std(c[ok]) > .6: return none      # 标称音高附近没有一条稳定的线：一群人、噪声，不动它
        c = np.clip(c, -1, 1)
    if le:                                       # 接缝处相位的一跳：绕回循环头以后的那半边，提前摊在循环尾上
        m = min(W // hop // 2 + 2, le // hop); i, j = le // hop, ls // hop; e = c[i:i + m] - c[j:j + m][:len(c[i:i + m])] if j + m < len(c) else np.zeros(0)
        if len(e): c[i - m:i] += e.sum() / m
    c = np.interp(np.arange(len(d) // hop + 2), np.arange(n - 1) + .5, c); return hop, c.astype(np.float32)


def _acf_dev(y, rate, f0):
    """自相关测音高偏差（cents），逐帧按能量平均"""
    k = min(8, max(1, round(.012 * f0)))
    c = k * rate / f0
    lag = np.arange(int(c * 2**(-1 / 20)) - 1, int(c * 2**(1 / 20)) + 3)
    w, num, den = int(.05 * rate), 0.0, 0.0
    for s in range(0, len(y) - w - lag[-1], w):
        u = y[s:s + w]
        v = np.lib.stride_tricks.sliding_window_view(y[s + lag[0]:s + lag[-1] + w], w)
        r = v @ u / np.sqrt(np.einsum("ij,ij->i", v, v) * (u @ u) + 1e-9)
        i = int(np.argmax(r))
        if 0 < i < len(r) - 1 and r[i] > .5:
            p = lag[i] + (r[i - 1] - r[i + 1]) / (2 * (r[i - 1] - 2 * r[i] + r[i + 1]))
            num, den = num + 1200 * np.log2(c / p) * float(u @ u), den + float(u @ u)
    return num / den if den else np.nan


def _sample_dev(d, rate, f0, ls, le, spos, nh=4):
    """→ (采样实际平均音高与标称 f0 的偏差 cents, 谐波能量)。
    两种独立测法（谐波解调看相位转速、自相关）相差 5 cents 以内才采信，否则返回 0 偏差"""
    y = d[spos:spos + int(1.5 * rate)].astype(np.float32)
    if le and le - spos < rate:
        y = np.concatenate([d[min(spos, le):le].astype(np.float32), np.resize(d[ls:le], rate).astype(np.float32)])
    w = int(round(3 * rate / f0))
    m = len(y) // w
    if m < 6:
        return 0.0, 0.0
    y = y[:m * w] - y.mean()
    num = den = 0.0
    for h in range(1, nh + 1):
        if f0 * h > .45 * rate:
            break
        z = (y.reshape(m, w) * np.exp(-2j * np.pi * f0 * h / rate * np.arange(w)).astype(np.complex64)).mean(1)
        z = z * np.exp(-2j * np.pi * f0 * h / rate * w * np.arange(m))
        z = z[1:] + z[:-1]
        r = np.sum(np.conj(z[:-1]) * z[1:])
        c = 1200 * np.log2(1 + np.angle(r) / (2 * np.pi * w / rate) / (f0 * h))
        e = float(np.sum(np.abs(z)**2)) / 4
        num, den = num + c * e, den + e
    if not den or 2 * den / m < .15 * float(np.mean(y**2)) or abs(num / den) > 60:
        return 0.0, 0.0                  # 标称音高附近没有明确谐波：不动它
    a = _acf_dev(y, rate, f0)
    return ((num / den + a) / 2, den / m) if abs(num / den - a) < 5 else (0.0, den / m)


# ───────────────────────── 插值表 ─────────────────────────
PAD = 160
_NPH = 256
_BANDS = np.array([1, 1.19, 1.41, 1.68, 2, 2.38, 2.83, 3.36, 4, 5.66, 8.])


@lru_cache(None)
def _sinc(band):
    """加窗 sinc 多相表；升高 r 倍时截止降到 1/r，抽头相应加长 → 不混叠"""
    r = _BANDS[band]
    T = int(np.ceil(8 * r)) * 2
    x = np.arange(T)[None, :] - (T // 2 - 1) - np.arange(_NPH + 1)[:, None] / _NPH
    w = np.i0(7.0 * np.sqrt(np.clip(1 - (x / (T / 2))**2, 0, 1))) / np.i0(7.0)
    fc = (.96 if r == 1 else .93) / r
    h = fc * np.sinc(fc * x) * w
    return (h / h.sum(1, keepdims=True)).astype(np.float32)


# ───────────────────────── 发声内核 ─────────────────────────
_B = 16      # 控制信号每 16 个样本算一次，块内线性插值


@njit(cache=True, nogil=True)
def _cv(ct, cv, t):
    n = len(ct)
    if t <= ct[0]:
        return cv[0]
    if t >= ct[n - 1]:
        return cv[n - 1]
    lo, hi = 0, n - 1
    while hi - lo > 1:
        m = (lo + hi) >> 1
        if ct[m] <= t:
            lo = m
        else:
            hi = m
    return cv[lo] + (cv[hi] - cv[lo]) * (t - ct[lo]) / max(1e-12, ct[hi] - ct[lo])


@njit(cache=True, nogil=True)
def _env_db(t, e):
    """音量包络 dB（≤0）。e = delay, attack, hold, decay(到-100dB), sustain_dB, release(到-100dB)"""
    t -= e[0]
    if t <= 0:
        return -120.0
    if t < e[1]:
        return 20 * np.log10(max(1e-6, t / e[1]))
    t -= e[1] + e[2]
    if t <= 0:
        return 0.0
    return max(e[4], -100.0 * t / e[3])


@njit(cache=True, nogil=True)
def _env_mod(t, e):
    """调制包络 0..1；e[4]=保持电平"""
    t -= e[0]
    if t <= 0:
        return 0.0
    if t < e[1]:
        x = t / e[1]
        return min(1.0, 1 + 40 * np.log10(max(1e-6, x)) / 96)
    t -= e[1] + e[2]
    if t <= 0:
        return 1.0
    return max(e[4], 1.0 - t / e[3])


@njit(cache=True, nogil=True)
def _tri(t, delay, f):
    t -= delay
    if t <= 0:
        return 0.0
    x = (t * f + .25) % 1.0
    return 4 * x - 1 if x < .5 else 3 - 4 * x


@njit(cache=True, nogil=True, fastmath=True)
def _voice(out, gl, gr, dat, raw, ls, le, mode, pos, ratio, tab, sr, dur, age, ve, me, mm, lf, ptt, ptv, gt, gv, bt, bv, b0, pivot,
           fc, q, fin, cut, cutlen, wb, hop):
    """一个采样区 → 加到 out。返回写到的样本数。
    ve/me 音量/调制包络；mm = 调制包络→音高(半音), →截止(八度)；
    lf = [mod delay, freq, →音高, →截止, →音量dB, vib delay, freq, →音高]
    wb 每 hop 个样本一格的采样自身音高起伏（半音），反着加回去；fin 连奏淡入秒数；cut/cutlen 在 cut 秒处用 cutlen 秒淡出（被下一音接走或扼住）"""
    N, T = len(out), tab.shape[1]
    half = T // 2 - 1
    L, end = le - ls, len(raw) - 2 * PAD
    loop = mode != 0 and L > 0
    rel_db = _env_db(dur + age, ve)
    rel_m = _env_mod(dur + age, me)
    filt = fc < 18000 or mm[1] != 0 or lf[3] != 0
    s1 = s2 = z1 = z2 = 0.0
    k = 10**(-q / 20)
    qg = min(1.0, 10**(-(q + 3.01) / 40)) if q > -3 else 1.0
    g1 = np.tan(np.pi * min(pivot, sr * .4) / sr)
    g2 = np.tan(np.pi * min(pivot * 3.5, sr * .4) / sr)
    g1, g2 = g1 / (1 + g1), g2 / (1 + g2)
    a0 = inc0 = G0 = 0.0
    a1 = a2 = a3 = 0.0
    released = False
    n = 0
    for blk in range(N // _B + 1):
        t = blk * _B / sr
        # —— 控制信号 ——
        ml = _tri(t + age, lf[0], lf[1])
        if t <= dur:
            env = _env_db(t + age, ve)
            menv = _env_mod(t + age, me)
        else:
            env = rel_db - 100 * (t - dur) / ve[5]
            menv = max(0.0, rel_m - (t - dur) / me[5])
            if env < -86:
                env = -200.0
        st = _cv(ptt, ptv, t) + ml * lf[2] + menv * mm[0]
        if lf[7] != 0:
            st += _tri(t + age, lf[5], lf[6]) * lf[7]
        if hop > 0:
            u = pos / hop
            j0 = min(int(u), len(wb) - 2)
            st -= wb[j0] + (wb[j0 + 1] - wb[j0]) * min(1.0, u - j0)
        inc = ratio * 2.0**(st / 12)
        amp = 0.0 if env <= -119 else 10**((env + _cv(gt, gv, t) + ml * lf[4]) / 20)
        if fin > 0 and t < fin:
            amp *= np.sin(np.pi / 2 * t / fin)
        if t > cut:
            amp *= np.cos(np.pi / 2 * min(1.0, (t - cut) / cutlen))
            if t >= cut + cutlen:
                amp = 0.0
        b = min(1.0, max(-1.0, _cv(bt, bv, t) + b0))
        G = 10**((9.0 if b > 0 else 13.0) * b / 20)       # 每级 +9 / -13 dB，两级
        if blk == 0:
            a0, inc0, G0 = 0.0, inc, G
        else:
            # —— 上一块到这一块 ——
            da, di, dG = (amp - a0) / _B, (inc - inc0) / _B, (G - G0) / _B
            if filt:
                f = min(.45 * sr, max(20.0, fc * 2.0**(menv * mm[1] + ml * lf[3])))
                g = np.tan(np.pi * f / sr)
                a1 = 1 / (1 + g * (g + k))
                a2 = g * a1
                a3 = g * a2
            if loop and mode == 3 and t > dur and not released:
                released = True
                if pos >= le - PAD // 2 and pos - L >= 0:
                    pos -= L
            src = raw if (not loop or released) else dat
            for j in range(_B):
                if n >= N:
                    return n
                if loop and not released:
                    while pos >= le + PAD // 2:
                        pos -= L
                elif pos >= end:
                    return n
                ip = int(pos)
                fr = (pos - ip) * _NPH
                ph = int(fr)
                fr = np.float32(fr - ph)
                o = ip - half + PAD
                acc = np.float32(0)
                for m in range(T):
                    c = tab[ph, m]
                    acc += (c + fr * (tab[ph + 1, m] - c)) * np.float32(src[o + m])
                x = acc / 32768.0
                if filt:
                    v3 = x * qg - s2
                    v1 = a1 * s1 + a2 * v3
                    v2 = s2 + a2 * s1 + a3 * v3
                    s1, s2 = 2 * v1 - s1, 2 * v2 - s2
                    x = v2
                gg = G0 + dG * j
                v = (x - z1) * g1
                lp = v + z1
                z1 = lp + v
                x = lp + gg * (x - lp)
                v = (x - z2) * g2
                lp = v + z2
                z2 = lp + v
                x = (lp + gg * (x - lp)) * (a0 + da * j)
                out[n, 0] += x * gl
                out[n, 1] += x * gr
                pos += inc0 + di * j
                n += 1
            a0, inc0, G0 = amp, inc, G
            if amp == 0.0 and (t > dur or t > cut):
                return n
    return n


# ───────────────────────── 音源 ─────────────────────────
_tc = lambda v: 2.0**(max(-16000, min(8000, v)) / 1200)
_POOL = ThreadPoolExecutor(8, thread_name_prefix="yue-sf")
_ZERO = curve(0.0)


class SFSource:
    """一个音色。render 渲染单音；render_track 渲染整条声部（连奏、鼓的互斥扼音需要它）。"""

    def __init__(self, font, bank, prog, drum, params, inst=None):
        _check(params)
        self.instr = inst
        self._font, self.bank, self.prog, self.drum, self.params = font, bank, prog, drum, params
        self.path = str(font.path)
        self.name = font.presets[bank, prog][0]
        self._regions = font.regions(bank, prog)
        if drum:
            ks = [k for r in self._regions for k in (r[0], r[1])]
            self.instr = Instr(_norm(self.name), self.name, (), "drums", min(ks), max(ks), 35, 59, prog, bank, poly=0, sustain=False)
        elif inst is None:                       # 音色库里没进乐器表的预设：音域照同程序号的乐器，只当大概
            self.instr = replace(BY_GM[prog], name=_norm(self.name), zh=self.name, aliases=(), bank=bank, approx=True, note="")
        self.range, self.best, self.family = self.instr.range, self.instr.best, self.instr.family
        self._fix = not drum and prog not in _NOFIX and self.family in ("bowed", "winds", "brass", "bellows", "voice", "choir", "synth")
        self._vb = 1.0 if drum else _V2B.get((bank, prog), 1.0)
        self._vg = .3 if self.family == "harpsichord" else 1.0      # 羽管键琴下键轻重不改音量，只能换音栓，全部音栓也不过几 dB
        self._table, self._solo = None if drum else calibrate.table(font, bank, prog), self.family in _SOLO and not self.instr.section and not (not bank and BY_GM[prog].family == "choir")      # 独唱借的是合唱采样，那是一群人，抹不平
        self._twins, self._cal = {}, 1.0
        self._cal = _calibrate(self)
        self._body = None if drum or bank or params.get("cutoff") else _BODY.get(self.instr.name) or _BODY.get(prog)

    def __repr__(self):
        return f"<sf {self.instr.name}（{self.instr.zh}）采样={self.name!r} 音域={self.range} 最佳={self.best}>"

    # —— 单音 ——
    def _jitter(self, rng, h, again=False):
        """同一采样反复触发时的微小差异：(失谐半音, 明暗, dB, 起点秒)。鼓和同音连弹（again）差得多一些，不然是机关枪"""
        a = np.clip(rng.standard_normal(4), -2, 2) * h
        if self.drum: return a[0] * .15, a[1] * .22, a[2] * .5, abs(a[3]) * .0001
        return (a[0] * .014, a[1] * .11, a[2] * .45, abs(a[3]) * .0016) if again else (a[0] * .008, a[1] * .04, a[2] * .25, abs(a[3]) * .0008)

    def _twin(self, key, vel):
        """同音连弹时轮换用的另一份采样：邻近音区的采样移到这个音高。→ (取样键, 补偿 dB)；差得太远就不用，返回 None"""
        a = self._pick(key, vel); ids = {r[4][53] for r in a}; k = (key, frozenset(ids))
        if k not in self._twins:
            self._twins[k] = None
            for d in (1, -1, 2, -2, 3, -3, 4, -4):
                if not 0 <= key + d <= 127 or ids & {r[4][53] for r in self._pick(key + d, vel)}: continue
                n = Note(0, .4, curve(float(key)), vel / 127); x, y = (self._render(n, SR, (0, 0, 0, 0), {"zone": z})[:int(.4 * SR)].sum(1) for z in (key, key + d))
                f = np.fft.rfftfreq(2 ** 15, 1 / SR); e = np.geomspace(max(40, 340 * 2 ** ((key - 69) / 12)), 11000, 25)
                X, Y = (10 * np.log10([(np.abs(np.fft.rfft(q, 2 ** 15)) ** 2)[(f >= u) & (f < v)].sum() + 1e-9 for u, v in zip(e, e[1:])]) for q in (x, y))
                w = np.maximum(X, Y) > max(X.max(), Y.max()) - 36; g = 10 * np.log10((x @ x + 1e-12) / (y @ y + 1e-12))
                if abs(g) < 4 and np.std((X - Y)[w]) < 3: self._twins[k] = (key + d, float(g)); break
        return self._twins[k]

    def _alternate(self, links, notes, jit, rng):
        """录音包在这里挑每个音用哪份录音（pack.PackSource）；旧音色库一个音只有一份"""

    def _pick(self, key, vel):
        if not self.drum: key = max(0, key + _SHIFT.get((self.bank, self.prog), 0), _FROM.get((self.bank, self.prog), 0))
        hit = [r for r in self._regions if r[0] <= key <= r[1] and r[2] <= vel <= r[3]]
        if hit:
            return [min(hit, key=lambda r: r[4].get(48, 0))] if (self.bank, self.prog) in _ALONE and not self.drum else hit
        rs = [r for r in self._regions if r[0] <= key <= r[1]]
        if not rs:
            if self.drum:
                ks = sorted({k for r in self._regions for k in range(r[0], r[1] + 1)})
                raise YueError(f"鼓组 {self.name!r} 的 {key} 号键没有声音；有声音的键：{ks[0]}..{ks[-1]}（缺 "
                                 f"{[k for k in range(ks[0], ks[-1]) if k not in ks]}）。常用名见 DRUM_KEYS")
            d = min(max(r[0] - key, key - r[1]) for r in self._regions)
            rs = [r for r in self._regions if max(r[0] - key, key - r[1]) == d]
        d = min(max(r[2] - vel, vel - r[3], 0) for r in rs)
        return [r for r in rs if max(r[2] - vel, vel - r[3], 0) == d]

    def _key(self, note):
        c = curve(note.pitch)
        if self.drum or len(c) == 1:
            p = c[0, 1]
        else:
            p = np.median(np.interp(np.linspace(0, max(note.dur, .01), 33), c[:, 0], c[:, 1]))
        if not -12 <= p <= 140:
            raise YueError(f"音高 {p:.2f} 超出 MIDI 0..127（{self.name}，t={note.t:.3f}s）；{self.name} 合理音域 {self.range}")
        return int(min(127, max(0, np.floor(p + .5))))

    def _render(self, note, sr, jit, link=None):
        """link: 连奏/扼音上下文 {tie, fin, glide_from, glide, age, cut, cutlen, glide_to}"""
        lk = link or {}
        P = {k: v[0] for k, v in PARAMS.items()}
        P.update(self.params)
        if note.p:
            _check(note.p)
            P.update(note.p)
        if not 0 <= note.vel <= 1:
            raise YueError(f"vel={note.vel} 应在 0..1（t={note.t:.3f}s）")
        key, vel = self._key(note), max(1, int(round(note.vel * 127)))
        pc = curve(note.pitch)
        dur, cut, cutlen = max(note.dur, .002), lk.get("cut", 1e9), lk.get("cutlen", .01)
        if cut < 1e8 and "glide_to" in lk:
            dur = max(dur, cut + cutlen)
        pt, pv = pc[:, 0], pc[:, 1] - key + P["tune"] / 100 + jit[0]
        gl = lk.get("glide", 0)
        if gl > 0:                       # 连奏：前音往后音滑，后音从前音滑来，两者走同一条轨迹
            if "glide_from" in lk:
                g = np.linspace(0, gl, 9)
                off = (lk["glide_from"] - pc[0, 1]) * (.5 + .5 * np.cos(np.pi * g / gl))
                pt, pv = _add(pt, pv, g, off)
        if "glide_to" in lk and lk["glide_out"] > 0:
            g = np.linspace(0, lk["glide_out"], 9)
            off = (lk["glide_to"] - np.interp(cut, pc[:, 0], pc[:, 1])) * (.5 - .5 * np.cos(np.pi * g / lk["glide_out"]))
            pt, pv = _add(pt, pv, g + cut, off)
        gc = curve(note.gain) if note.gain is not None else _ZERO
        bc = curve(note.bright) if note.bright is not None else _ZERO
        b0 = P["bright"] + jit[1] + P["vel_to_bright"] * self._vb * .45 * (note.vel - .7)
        f0 = 440 * 2**((key - 69) / 12)
        pivot = 1500. if self.drum else min(5000., max(600., 2.5 * f0))
        tie = lk.get("tie", note.tie)
        if tie and self.family in _DECAY:
            b0 -= .35
        fin = lk.get("fin", .02 if tie else 0.)
        top = 2**(max(0., pv.max()) / 12)
        voices, total, tun = [], 0, []
        still = (1.0 if self._solo else 0.0) if P["still"] is None else P["still"]
        prompt = not tie and self.family in _PROMPT and self.prog not in _SLOW and P["attack"] is None
        fine = P["intonation"] * calibrate.look(self._table, "cents", lk.get("zone", key), vel) / 100 if self._table else None
        for r in self._pick(lk.get("zone", key), vel):
            G = dict(r[4])
            add = {}
            for mods in r[5:7]:
                for (s, d, a), amt in mods.items():
                    v = amt * _mod_src(s, key, vel) * _mod_src(a, key, vel)
                    if s == 0x0502 and d == 48:
                        v = max(0., v) * P["vel_to_gain"] * self._vg
                    add[d] = add.get(d, 0) + v
            att = .04 * G.get(48, 0) + .1 * add.pop(48, 0)          # 库内衰减按 EMU 惯例 ×0.4
            for d, v in add.items():
                G[d] = G.get(d, 0) + v
            g = G.get
            i = G[53]
            h = self._font.shdr[i]
            dat, raw, ls, le, spos = self._font.sample(i, G)
            root = g(58, -1)
            root = h["root"] if root < 0 else root
            root = 60 if root > 127 else int(root)
            st0 = (key + (0 if self.drum else _SHIFT.get((self.bank, self.prog), 0)) - root) * g(56) / 100 + g(51, 0) + (g(52, 0) * (1 - still) + int(h["corr"])) / 100      # 抹平时，几层之间故意错开的几音分也去掉：一件乐器自己跟自己不打拍
            hop, wb = self._font.wobble(i, root, G) if still and not self.drum else (0, _FLAT)
            if fine is None and self._fix and P["intonation"] and G.get(56) == 100:
                e, w = self._font.dev(i, root, G) if not wb.any() else (0.0, 1.0)
                tun.append((10**(-att / 10) * w, (100 * g(51, 0) + g(52, 0) + e + 50) % 100 - 50))
            ratio = h["rate"] / sr * 2**(st0 / 12)
            kn = 60 - key
            hold, dec = _tc(g(35) + kn * g(39, 0)), _tc(g(36) + kn * g(40, 0))
            sus = -min(100., max(0., g(37, 0) / 10))
            ve = np.array([_tc(g(33)), _tc(g(34)), hold, max(dec, .005), sus, max(_tc(g(38)), .012)])
            if P["attack"] is not None:
                ve[1] = max(P["attack"], .0005)
            if P["decay"] is not None:
                ve[3] = P["decay"] / .6
            if P["sustain"] is not None:
                ve[4] = 20 * np.log10(max(1e-5, P["sustain"]))
            if P["release"] is not None:
                ve[5] = P["release"] / .6
            elif (self.bank, self.prog) in _REL:
                ve[5] = _REL[self.bank, self.prog] / .6
            age = lk.get("age", ve[0] + ve[1] + ve[2]) if tie else 0.
            if tie:
                age = max(age, ve[0] + ve[1])
            me = np.array([_tc(g(25)), _tc(g(26)), _tc(g(27) + kn * g(31, 0)), max(_tc(g(28) + kn * g(32, 0)), .001),
                           1 - min(1000, max(0, g(29, 0))) / 1000, max(_tc(g(30)), .001)])
            lf = np.array([_tc(g(21)), 8.176 * 2**(g(22, 0) / 1200), g(5, 0) / 100, g(10, 0) / 1200, g(13, 0) / 10,
                           _tc(g(23)), 8.176 * 2**(g(24, 0) / 1200), g(6, 0) / 100])
            lf[[2, 3, 4, 7]] *= P["lfo"]
            mm = np.array([g(7, 0) / 100, g(11, 0) / 1200])
            fc = min(20000., 8.176 * 2**(min(13500, max(1500, g(8))) / 1200)) if P["cutoff"] is None else P["cutoff"]
            q = (min(960, max(0, g(9, 0))) / 10 if P["resonance"] is None else P["resonance"]) - 3.01
            pos = g(0, 0) + 32768 * g(4, 0) + (P["start"] + jit[3]) * h["rate"]
            if tie:
                pos = max(pos, spos + (.08 * h["rate"] if self.family in _DECAY else 0))
                pos += lk.get("shift", 0) * ratio * 2**(pv[0] / 12)
            elif prompt:                         # 起音慢的录音从快要响满的地方放起，用 20 毫秒淡入接上：写在拍上的音就在拍上响
                a, w = _head(raw[PAD:len(raw) - PAD], int(h["rate"]), le), .02 * sr * ratio      # w：成品里 20 毫秒合采样里多少个样本
                if a > 1.5 * w: pos, fin = pos + a - w, .02
                ve[1] = min(ve[1], .05)
            mode = g(54, 0) & 3
            mode = mode if mode in (1, 3) and le else 0
            pan = min(1., max(-1., g(17, 0) / 500 * P["width"] * ((self.bank, self.prog) not in _ALONE)))
            amp = self._cal * 10**((P["gain"] + self._even(note) + jit[2] + lk.get("trim", 0) - att) / 20)
            tail = min(dur + ve[5] * .87, cut + cutlen)
            pmax = ratio * top * 2**((abs(lf[2]) + abs(lf[7]) + max(0, mm[0])) / 12)
            if mode == 0:
                pmin = ratio * 2**((min(0., pv.min()) - abs(lf[2]) - abs(lf[7]) + min(0, mm[0])) / 12)
                tail = min(tail, (len(raw) - 2 * PAD - pos) / pmin / sr)
            n = min(int(max(0, tail) * sr) + 2 * _B, lk.get("probe", 1 << 40))
            total = max(total, n)
            band = min(len(_BANDS) - 1, int(np.searchsorted(_BANDS, pmax * .97)))
            a = (pan + 1) * np.pi / 4
            voices.append((n, (amp * np.cos(a), amp * np.sin(a), dat, raw, ls, le, mode, float(max(0, pos)), float(ratio), _sinc(band),
                               float(sr), dur, float(age), ve, me, mm, lf, pt, pv, gc[:, 0], gc[:, 1], bc[:, 0], bc[:, 1], float(b0),
                               pivot, float(fc), float(q), float(fin), float(cut), float(cutlen), wb * np.float32(still), float(hop))))
        if fine is not None: pv -= fine
        elif sum(w for w, _ in tun) > 0:       # 各层合起来的音高中心拉回准确值，层与层之间有意的失谐保留
            pv -= P["intonation"] * sum(w * e for w, e in tun) / sum(w for w, _ in tun) / 100
        out = np.zeros((total, 2), np.float32)
        m = 0
        for n, a in voices:
            m = max(m, _voice(out[:n], *a))
        return out[:m]

    def _even(self, note):
        """这个音按校准表该补几 dB"""
        k = note.p.get("even", self.params.get("even", 1.0)); return k * calibrate.look(self._table, "db", self._key(note), max(1, int(round(note.vel * 127)))) if self._table and k else 0.0

    def _split(self, note):
        """→ (采样奏的, 弦体奏的或 None)：越低越靠弦体"""
        lo, hi, cut, _ = self._body; w = float(np.clip((hi - curve(note.pitch)[0, 1]) / (hi - lo), 0, 1))
        def part(db, p):
            g = curve(0.0 if note.gain is None else note.gain).copy(); g[:, 1] += db; m = replace(note, gain=g, p=p)
            return m
        return part(cut * w, note.p), part(20 * np.log10(w) + self._even(note), {}) if w > .03 else None

    def _string(self):
        """弦体的音源；第一次用时配平：在全垫的那一头，和原来的采样一样响"""
        from .synth import synth
        s = synth([dict(L) for L in self._body[3]]); k = ("弦体", id(self._font), self.prog, self._body[0])
        if k not in _CAL:
            n = Note(0, 1.2, curve(float(self._body[0] - 5))); r = np.random.default_rng(0)
            _CAL[k] = _loud(self._render(n, SR, (0, 0, 0, 0))) - self.params.get("gain", 0.0) - _loud(s.render(n, SR, r))
        s.patch["gain"] += _CAL[k] + self.params.get("gain", 0.0); return s

    def render(self, note, sr=SR, rng=None):
        rng = rng if rng is not None else np.random.default_rng(0)
        if self._body:
            a, b = self._split(note); x = self._render(a, sr, self._jitter(rng, note.p.get("humanize", self.params.get("humanize", 1.0))))
            return x if b is None else _mix(x, self._string().render(b, sr, rng))
        return self._render(note, sr, self._jitter(rng, note.p.get("humanize", self.params.get("humanize", 1.0))))

    # —— 整条声部 ——
    def render_track(self, notes, sr=SR, rng=None):
        if self._body and notes:
            ab = [self._split(n) for n in notes]; low = [b for _, b in ab if b is not None]; x = self._track([a for a, _ in ab], sr, rng)
            return _mix(x, self._string().render_track(low, sr, np.random.default_rng(len(notes)))) if low else x
        return self._track(notes, sr, rng)

    def _track(self, notes, sr=SR, rng=None):
        rng = rng if rng is not None else np.random.default_rng(0)
        notes = sorted(notes, key=lambda n: (n.t, curve(n.pitch)[0, 1]))
        if not notes:
            return np.zeros((0, 2), np.float32)
        jit, links, last = [], [{} for _ in notes], {}
        for i, n in enumerate(notes):
            h = n.p.get("humanize", self.params.get("humanize", 1.0)); k = self._key(n); t, c = last.get(k, (-9, 0)); c = c + 1 if n.t - t < 1.2 and not n.tie else 0; last[k] = (n.t, c)
            jit.append(self._jitter(rng, h, c > 0))
            if c % 2 and h and self.family in _DECAY and (z := self._twin(k, max(1, int(round(n.vel * 127))))): links[i].update(zone=z[0], trim=z[1])
        self._alternate(links, notes, jit, rng); get = lambda n, k: n.p.get(k, self.params.get(k))
        if self.drum:
            seen = {}
            for i, n in enumerate(notes):        # 互斥组：闭镲掐掉开镲
                for x in {r[4].get(57, 0) for r in self._pick(self._key(n), max(1, round(n.vel * 127)))} - {0}:
                    j = seen.get(x)
                    if j is not None and n.t > notes[j].t + .02:           # 20 毫秒以内是同一下，先后只是人性化
                        links[j].update(cut=n.t - notes[j].t, cutlen=.012)
                    seen[x] = i
        age = [0.0] * len(notes)
        for i, n in enumerate(notes):
            if not n.tie:
                continue
            p0 = curve(n.pitch)[0, 1]
            best = None                          # 前音：还没被接走、在 0.12 s 内结束或仍在响、音高最近
            for j in range(i - 1, max(-1, i - 64), -1):
                m = notes[j]
                if m.t < n.t - .005 and m.t + m.dur > n.t - .12 and "glide_to" not in links[j]:
                    e = curve(m.pitch)
                    e = np.interp(n.t - m.t, e[:, 0], e[:, 1])
                    c = (abs(m.t + m.dur - n.t) > .12, abs(e - p0))
                    if best is None or c < best[0]:
                        best = (c, j, e)
            if best is None:
                links[i].update(tie=False, fin=0.)   # 前面没有音可接：正常起音
                continue
            _, j, e = best
            m = notes[j]
            xf = get(n, "legato") or _LEGATO[self.family]
            xf = min(xf, .6 * n.dur, .8 * (n.t - m.t))
            gl = get(n, "glide")
            gl = min(xf * .6 if gl is None else gl, .8 * n.dur)
            age[i] = age[j] + n.t - m.t
            links[j].update(cut=n.t - m.t, cutlen=xf, glide_to=p0, glide_out=gl)
            links[i].update(tie=True, at=n.t - m.t, fin=xf, glide_from=e, glide=gl, age=age[i])
            links[j]["next"], links[i]["prev"] = i, j

        def chain(i):
            """一串连奏按先后渲染：每个新音先对齐前音的相位再交叉淡化 → 不咔嗒、不凹陷"""
            res = []
            while i is not None:
                lk = links[i]
                if "prev" in lk:
                    old, c = res[-1][1], int(round(lk["at"] * sr))
                    per = sr / (440 * 2**((lk["glide_from"] - 69) / 12))
                    W = int(max(3 * per, .008 * sr))
                    o = old[c:c + W].sum(1)
                    rho = 0.0
                    if len(o) == W:
                        a = self._render(notes[i], sr, jit[i], {**lk, "fin": 0., "probe": W + int(per) + 17}).sum(1)
                        a = a[16:]                       # 去掉内核开头的 16 点淡入
                        if len(a) > W:
                            v = np.lib.stride_tricks.sliding_window_view(a, W)
                            r = v @ o / np.sqrt(np.einsum("ij,ij->i", v, v) * (o @ o) + 1e-12)
                            k = int(np.argmax(r))
                            rho, lk["shift"] = float(max(0, r[k])), (k + 16)
                    new = self._render(notes[i], sr, jit[i], lk)
                    th = np.pi / 2 * np.arange(int(lk["fin"] * sr)) / (lk["fin"] * sr)
                    g = (1 / np.sqrt(1 + rho * np.sin(2 * th))).astype(np.float32)[:, None]
                    m = max(0, min(len(g), len(old) - c))      # 前音可能早已自然衰减完
                    old[c:c + m] *= g[:m]
                    m = min(len(g), len(new))
                    new[:m] *= g[:m]
                else:
                    new = self._render(notes[i], sr, jit[i], lk)
                res.append((i, new))
                i = lk.get("next")
            return res

        out = np.zeros((int((max(n.t + n.dur for n in notes) + 2) * sr), 2), np.float32)
        last = 0
        heads = [i for i in range(len(notes)) if "prev" not in links[i]]
        for c in range(0, len(heads), 32):
            for res in _POOL.map(chain, heads[c:c + 32]):
                for i, a in res:
                    s = int(round(notes[i].t * sr))
                    a, s = a[max(0, -s):], max(0, s)      # 只渲一段时，头一个音可能比段头早几毫秒
                    e = s + len(a)
                    if e > len(out):
                        out = np.concatenate([out, np.zeros((e - len(out) + sr * 4, 2), np.float32)])
                    out[s:e] += a
                    last = max(last, e)
        return out[:last]


def _mix(a, b):
    if len(a) < len(b): a, b = b, a
    a = a.copy(); a[:len(b)] += b; return a


def _add(t1, v1, t2, v2):
    """两条曲线相加"""
    t = np.union1d(t1, t2)
    return t, np.interp(t, t1, v1) + np.interp(t, t2, v2)


_K = np.array([[1.53512485958697, -2.69169618940638, 1.19839281085285, 1, -1.69065929318241, .73248077421585],
               [1, -2, 1, 1, -1.99004745483398, .99007225036621]])
_CAL = {}


def _loud(x):
    """BS.1770 加权后最响的 0.4 s（dB）"""
    from scipy.signal import sosfilt
    y = sosfilt(_K, x, axis=0)**2
    w = int(.4 * SR)
    c = np.concatenate([[0], np.cumsum(y.sum(1))])
    e = (c[w:] - c[:-w]).max() / w if len(c) > w else c[-1] / w
    return -.691 + 10 * np.log10(max(e, 1e-12))


def _calibrate(s, target=-20.0):
    """响度校准：各乐器在最佳音区中部、vel=0.7 时最响 0.4 s 都是 -20 LUFS（木鱼这类极短的声音
    以峰值 -6 dBFS 为限），混音时推子从同一起点开始"""
    k = (id(s._font), s.bank, s.prog, s.best)
    if k not in _CAL:
        ks = (36, 38) if s.drum else (int(np.mean(s.best)) - 7, int(np.mean(s.best)) + 5)
        old, s.params = s.params, {}
        try:
            a = [s._render(Note(0, 1.2, curve(k_)), SR, (0, 0, 0, 0)) for k_ in ks]
            v, pk = np.mean([_loud(x) for x in a]), max(float(np.abs(x).max()) for x in a)
        except ValueError:
            v, pk = target, 1.0
        s.params = old
        _CAL[k] = min(float(10**((target - v) / 20)), .5 / max(pk, 1e-9)) if v > -90 else 1.0
    return _CAL[k]


# ───────────────────────── 查找 ─────────────────────────
@lru_cache(None)
def load_font(font="gu"):
    if font in FONTS:
        return Font(FONTS[font])
    if str(font).lower().endswith((".sf2", ".sf3")):
        return Font(font)
    raise YueError(f"没有音色库 {font!r}；可用：{', '.join(FONTS)}，或一个 .sf2/.sf3 路径")


def list_presets(font="gu"):
    """→ [(bank, program, 名字)]，bank 128 是鼓组"""
    return sorted((b, p, v[0]) for (b, p), v in load_font(font).presets.items())


def _find(F, name, drum):
    """名字 → (bank, program, Instr 或 None)。先认乐器表，再认鼓组，最后认音色库自己的预设名"""
    q = _norm(name)
    kits = {_norm(k): (128, p, None) for k, p in KITS.items() if (128, p) in F.presets}
    if q in kits: return kits[q]
    if not drum:
        try: x = instr(name); return x.bank, x.gm, x
        except InstrError as e: why = e
        if "几种意思" in str(why) or "不分调" in str(why): raise why
    own = {}
    for (b, p), v in sorted(F.presets.items()): own.setdefault(_norm(v[0]), (b, p, None))
    if q in own: return own[q]
    hit = {k: v for k, v in own.items() if q and set(q.split("_")) <= set(k.split("_"))}
    if len(hit) == 1: return next(iter(hit.values()))
    if hit: raise YueError(f"音色 {name!r} 不唯一：{'、'.join(sorted(hit)[:10])}")
    if drum: raise YueError(f"没有叫 {name!r} 的鼓组；最接近：{'、'.join(_near(q, {**kits, **own}, 6))}")
    raise YueError(f"{why}{'' if '最接近' in str(why) else '。音色库里名字相近的预设：' + '、'.join(_near(q, own, 4))}")


def sf(name_or_program, bank=0, font=None, drum=False, **params):
    """取一个音色。名字见 instruments.py（中英文、别名都认，如 sf("erhu")、sf("G调梆笛")），也可以是 Instr、音色库里的预设名、程序号。
    有录音包（pack.py）的乐器自动用真录音，没有的用旧音色库；font="gu" 强制用旧的。
    .instr 是这件乐器的资料；params 见 PARAMS，也可写进 Note.p 逐音覆盖"""
    old, font = font, font or "gu"; F = load_font(font); x = None
    if isinstance(name_or_program, (int, np.integer)):
        b, p = (128 if drum else bank), int(name_or_program)
        if not drum and not bank: x = BY_GM.get(p)
    else:
        b, p, x = _find(F, name_or_program, drum)
        if bank and x is not None: b = bank
    if old is None and x is not None and not drum:
        from .pack import source
        if (s := source(x, params)) is not None: return s
    if (b, p) not in F.presets and x is not None and (0, p) in F.presets: b = 0
    if (b, p) not in F.presets:
        have = sorted(k[1] for k in F.presets if k[0] == b)
        banks = sorted({k[0] for k in F.presets if k[1] == p})
        raise YueError(f"音色库 {font!r} 没有 bank={b} program={p}；" + (f"该 bank 有 program {have}；" if have else "")
                       + f"program {p} 存在于 bank {banks}。用 list_presets({font!r}) 查看全部")
    return SFSource(F, b, p, b == 128, params, x)


# ───────────────────────── 文档与自测 ─────────────────────────
def _doc():
    print("## 采样器参数（sf(...) 或 Note.p）\n\n| 参数 | 默认 | 范围 | 单位 | 说明 |\n|---|---|---|---|---|")
    for k, (d, lo, hi, u, t) in PARAMS.items():
        print(f"| {k} | {'原值' if d is None else d} | {lo}..{hi} | {u} | {t} |")
    print("\n乐器表：python -m yue.instruments")
    print("\n鼓组：" + " ".join(f"{k}({p})" for k, p in KITS.items()))
    print("\n鼓键 DRUM_KEYS：" + " ".join(f"{k}={v}" for k, v in DRUM_KEYS.items()))
    print("\n族的默认连奏淡化秒数：" + " ".join(f"{k}={v}" for k, v in _LEGATO.items()))


def _sine_font(path, f=440.0, rate=44100, loop=True):
    """造一个只有正弦波的 SF2，用来把采样器自身误差和音色库误差分开"""
    n = int(rate * 1.0)
    per = rate / f
    k = round(.5 * rate / per)
    ls = 1000
    le = ls + int(round(k * per))
    f = k * rate / (le - ls)                      # 让循环严格整周期
    pcm = (np.sin(2 * np.pi * f * np.arange(n) / rate) * 16000).astype("<i2").tobytes() + bytes(92)
    corr = 6900 + 1200 * np.log2(f / 440)

    def ck(i, b):
        return i + struct.pack("<I", len(b)) + b + b"\0" * (len(b) & 1)
    arr = lambda t, rows: np.array(rows, np.dtype(_T[t])).tobytes()
    lst = lambda i, *c: ck(b"LIST", i + b"".join(c))
    gens = [(33, -12000), (34, -7973), (36, 0), (37, 60), (38, -1200), (54, int(loop)), (53, 0)]    # 起音 10 ms，衰减 1 s 到 -6 dB
    pd = lst(b"pdta", ck(b"phdr", arr("phdr", [(b"Sine", 0, 0, 0, (0, 0, 0)), (b"EOP", 0, 0, 1, (0, 0, 0))])),
             ck(b"pbag", arr("bag", [(0, 0), (1, 0)])), ck(b"pmod", bytes(10)), ck(b"pgen", arr("gen", [(41, 0), (0, 0)])),
             ck(b"inst", arr("inst", [(b"Sine", 0), (b"EOI", 1)])), ck(b"ibag", arr("bag", [(0, 0), (len(gens), 0)])),
             ck(b"imod", bytes(10)), ck(b"igen", arr("gen", gens + [(0, 0)])),
             ck(b"shdr", arr("shdr", [(b"sine", 0, n, ls, le, rate, int(corr // 100), -int(round(corr % 100)), 0, 1), (b"EOS",) + (0,) * 9])))
    body = b"sfbk" + lst(b"INFO", ck(b"ifil", bytes([2, 0, 1, 0]))) + lst(b"sdta", ck(b"smpl", pcm)) + pd
    Path(path).write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def _test():
    import tempfile
    import time
    bad = []

    def ok(name, cond, val):
        print(("通过  " if cond else "失败  ") + f"{name}：{val}")
        if not cond:
            bad.append(name)
    rng = lambda: np.random.default_rng(7)
    db = lambda v: 20 * np.log10(np.maximum(np.abs(v), 1e-9))
    rms = lambda x, a, b: float(np.sqrt(np.mean(x[int(a * SR):int(b * SR)]**2)))

    def inst_freq(x):
        """解析信号瞬时频率，5 ms 平滑"""
        from scipy.signal import hilbert
        p = np.unwrap(np.angle(hilbert(x)))
        return (p[240:] - p[:-240]) * SR / (2 * np.pi * 240)          # 第 i 点对应 i+120
    tmp = Path(tempfile.mkdtemp())
    _sine_font(tmp / "sine.sf2")
    s = sf(0, font=str(tmp / "sine.sf2"), humanize=0, vel_to_bright=0)
    # 1 音高：各音区 + 微分音
    err = []
    for p in (30, 45.5, 57.37, 69, 80.25, 93.9, 105):
        x = s.render(Note(0, 1.2, curve(float(p))), SR, rng()).sum(1)
        f = 440 * 2**((p - 69) / 12)
        X = np.abs(np.fft.rfft(x[4800:52800] * np.hanning(48000), 2**21))
        err.append(1200 * np.log2(np.argmax(X) * SR / 2**21 / f))
    ok("正弦音高最大误差 cents", max(map(abs, err)) < 1, round(max(map(abs, err)), 3))
    # 2 滑音 + 颤音跟随
    t = np.arange(0, 1.5, .002)
    pc = np.stack([t, 60 + 7 * np.clip((t - .3) / .4, 0, 1) + .4 * np.sin(2 * np.pi * 5.5 * t) * (t > .8)], 1)
    x = s.render(Note(0, 1.5, pc), SR, rng()).sum(1)
    f = inst_freq(x)[int(.1 * SR):int(1.4 * SR)]
    want = np.interp((np.arange(len(f)) + 120) / SR + .1, pc[:, 0], pc[:, 1])
    e = np.abs(100 * (69 + 12 * np.log2(f / 440) - want))
    ok("滑音/颤音跟随误差 cents（95%）", np.percentile(e, 95) < 3, round(float(np.percentile(e, 95)), 2))
    # 3 包络（10 ms 起音、1 s 降 100 dB 到 -6 dB、松开 0.5 s 降 100 dB）
    x = s.render(Note(0, 1.0, curve(69.)), SR, rng()).sum(1)
    pk, d = rms(x, .008, .02), db(rms(x, .5, .9)) - db(rms(x, .009, .016))
    r = db(rms(x, 1.1, 1.11)) - db(rms(x, 1.2, 1.21))
    ok("保持段 dB（应 -6±0.7）", abs(d + 6) < .7, round(float(d), 2))
    ok("释放 dB/0.1s（应 20±0.5）", abs(r - 20) < .5, round(float(r), 2))
    s2 = sf(0, font=str(tmp / "sine.sf2"), humanize=0, attack=.3, sustain=1.0, release=.6)
    x = s2.render(Note(0, 1.0, curve(69.)), SR, rng()).sum(1)
    a = db(rms(x, .145, .155)) - db(rms(x, .6, .9))
    r = db(rms(x, 1.1, 1.11)) - db(rms(x, 1.4, 1.41))
    ok("attack=0.3 时 0.15 s 处 dB（应 -6）", abs(a + 6) < .3, round(float(a), 2))
    ok("release=0.6 时 0.3 s 下落 dB（应 30）", abs(r - 30) < .5, round(float(r), 2))
    # 4 增益曲线
    x = s2.render(Note(0, 1., curve(69.), gain=curve([[0.5, 0], [.7, -12]])), SR, rng()).sum(1)
    g = db(rms(x, .8, .9)) - db(rms(x, .4, .5))
    ok("gain 曲线 -12 dB", abs(g + 12) < .2, round(float(g), 2))
    # 5 混叠：升 3 个八度，看非谐波能量
    saw = np.round(12000 * (2 * ((np.arange(44100) * 441 / 44100) % 1) - 1))
    st = sf(0, font=str(tmp / "sine.sf2"), humanize=0)
    fnt = st._font
    k0 = next(iter(fnt._smp))
    old = fnt._smp[k0]
    from scipy.signal import firwin, fftconvolve
    d = fftconvolve(saw, firwin(255, .9), "same").astype(np.int16)[10000:]
    z = np.zeros(PAD, np.int16)
    e = np.concatenate([z, d[:20000], np.resize(d[:20000], 2 * PAD)])
    fnt._smp[k0] = (e, e, 0, 20000, 100)
    x = st.render(Note(0, 1.2, curve(105.)), SR, rng()).sum(1)
    fnt._smp[k0] = old
    X = np.abs(np.fft.rfft(x[4800:4800 + 48000] * np.blackman(48000)))**2
    f1 = np.argmax(X[1000:6000]) + 1000
    hm = np.zeros(len(X), bool)
    for h in range(1, 12):
        c = round(h * f1)
        hm[max(0, c - 25):c + 25] = True
    al = 10 * np.log10(X[200:20000][~hm[200:20000]].sum() / X[200:20000].sum())
    ok("锯齿升 3 个八度的混叠 dB", al < -50, round(float(al), 1))
    fnt.mm = None
    # 6 真实乐器音准（YIN 类自相关，独立于校正所用窗）
    for fn in ("gu",):
        r = []
        for n in ("violin", "cello", "flute", "oboe", "clarinet", "trumpet", "french_horn", "strings"):
            q = sf(n, font=fn, humanize=0, lfo=0)
            for p in np.linspace(q.best[0], q.best[1], 3).round():
                x = q.render(Note(0, 1.6, curve(p)), SR, rng()).mean(1).astype(np.float64)[int(.3 * SR):int(1.5 * SR)]
                r.append(_acf_dev(x, SR, 440 * 2**((p - 69) / 12)))
        r = np.abs(r)
        ok(f"{fn} 八种持续音乐器音准 中位/最大 cents", np.median(r) < 3, f"{np.median(r):.2f} / {r.max():.1f}")
    # 7 明暗、力度
    q = sf("violin", humanize=0)
    cen = lambda x: float((lambda X: (X * np.arange(len(X))).sum() / X.sum())(np.abs(np.fft.rfft(x[12000:60000].mean(1)))**2))
    c = [cen(q.render(Note(0, 1.4, curve(67.), .7, bright=curve(b)), SR, rng())) for b in (-1., -.5, 0., .5, 1.)]
    ok("bright -1..1 的频谱重心 Hz 单调", all(np.diff(c) > 0), [round(v) for v in c])
    q = sf("piano", humanize=0)
    v = [q.render(Note(0, 1., curve(60.), v), SR, rng()) for v in (.2, .4, .6, .8, 1.)]
    l = [round(float(db(rms(x, 0, .5))), 1) for x in v]
    ok("piano 力度 .2..1 的响度 dB 单调", all(np.diff(l) > 0), l)
    # 8 连奏
    from scipy.signal import butter, sosfilt
    sos = butter(4, 6000, "high", fs=SR, output="sos")
    for n in ("violin", "flute", "cello", "trumpet", "saw_lead"):
        q = sf(n, humanize=0, lfo=0)
        b = q.best[0] + 7
        res = []
        for tie in (False, True):
            ns = [Note(i * .6, .6, curve(float(b + k)), .7, tie=tie and i > 0) for i, k in enumerate((0, 2, 4, 5, 7))]
            x = q.render_track(ns, SR, rng()).mean(1)
            h = np.abs(sosfilt(sos, x))
            dip = np.mean([min(db(rms(x, i * .6 + d, i * .6 + d + .03)) for d in np.arange(-.02, .12, .01))
                           - db(rms(x, i * .6 - .2, i * .6 - .05)) for i in range(1, 5)])
            clk = max(db(h[int((i * .6 - .01) * SR):int((i * .6 + .1) * SR)].max())
                      - db(h[int((i * .6 - .25) * SR):int((i * .6 + .4) * SR)].max()) for i in range(1, 5))
            res.append((dip, clk))
        ok(f"{n} 连奏：接缝凹陷 dB（断奏 {res[0][0]:.1f}）", res[1][0] > -4.5, f"{res[1][0]:.1f}，接缝高频不高出邻域 {res[1][1]:.1f}")
    # 9 可重复、轮换差异、鼓互斥、报错
    q = sf("piano")
    n5 = [Note(i * .2, .2, curve(60.)) for i in range(4)]
    a, b = q.render_track(n5, SR, rng()), q.render_track(n5, SR, rng())
    ok("同种子逐样本相同", np.array_equal(a, b), len(a))
    g = rng()
    a, b = q.render(n5[0], SR, g), q.render(n5[0], SR, g)
    m = min(len(a), len(b))
    ok("同音两次触发有差异", not np.allclose(a[:m], b[:m]), f"差值 {db(rms(a[:m] - b[:m], 0, .2)) - db(rms(a, 0, .2)):.1f} dB")
    k = sf("std_kit")
    o, cl = DRUM_KEYS["hihat_open"], DRUM_KEYS["hihat_closed"]
    x = k.render_track([Note(0, .1, curve(float(o)))], SR, rng())
    y = k.render_track([Note(0, .1, curve(float(o))), Note(.15, .1, curve(float(cl)), .01)], SR, rng())
    ok("闭镲掐掉开镲 dB", db(rms(y, .2, .3)) - db(rms(x, .2, .3)) < -20, round(float(db(rms(y, .2, .3)) - db(rms(x, .2, .3))), 1))
    for f in (lambda: sf("violni"), lambda: sf("piano", atack=1), lambda: sf("piano", attack=99), lambda: sf("tenor"), lambda: sf("yangqing"), lambda: sf("theremin")):
        try:
            f()
            ok("报错", False, "没有报错")
        except ValueError as e:
            print("报错  " + str(e)[:150])
    x = sf("woodblock").render_track([Note(i * .8, .8, curve(60. + i), tie=i > 0) for i in range(4)], SR, rng())
    ok("前音已衰减完再连奏不出错", np.isfinite(x).all() and len(x) > 2.4 * SR, len(x))
    q = sf("二胡", font="gu"); ok("二胡：自己的音域，标明替身", q.range == (62, 93) and q.instr.name == "erhu" and not q.instr.real and q.prog == 110, q.instr.standin)
    ok("梆笛分调、定音鼓、曼陀林", sf("G调梆笛").range == (74, 100) and sf("timpani").family == "timpani" and sf("mandolin").bank == 16, repr(sf("mandolin")))
    # 10 速度
    q = sf("strings")
    g = rng()
    ns = [Note(i * .3, .6, curve(float(g.integers(50, 80))), .7) for i in range(600)]
    t0 = time.time()
    x = q.render_track(ns, SR, g)
    ok("600 音弦乐群渲染秒数", time.time() - t0 < 6, f"{time.time() - t0:.2f}（音频 {len(x) / SR:.0f} s）")
    print(f"\n{'全部通过' if not bad else '未通过：' + '、'.join(bad)}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] == ["--test"]:
        _test()
    elif a[:1] == ["--list"]:
        for row in list_presets(a[1] if len(a) > 1 else "gu"):
            print(*row, sep="\t")
    else:
        _doc()
