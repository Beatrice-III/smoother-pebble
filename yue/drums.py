"""真录音的鼓与打击：kit("std" | "jazz" | "brush" | "room" | "power") 的鼓组，和各鼓组共用的手鼓、铃、镲、木头。

    from yue.kit import kit
    kit("jazz")["ride"]             # <录音鼓件 …>；kit("std", font="gu") 仍用旧音色库
    python -m yue.drums             # 每套鼓组的每一件用的是什么；--level 重量各件的响度，写 assets/packs/drums.json

一件（Lane）由几份料叠成（parts，如叮叮镲 = 鼓槌点的那一声 + 镲面的沙声），每份料是录音包里的一件（piece）。要奏多响，就在这一件的全部录音里挑原来就差不多响的几份，
轮着用，近来用过的不用；再用一条滤波把它的谱往“打这么响该有的样子”靠一半以上，所以听不出力度分层。最后全组放进同一间屋子：各件站在各自的位置，早期反射按位置算，余响共用。
"""
import hashlib
import json
import sys
from collections import OrderedDict
from functools import lru_cache

import numpy as np

from . import pack
from .grid import YueError
from .ir import SR, Note, curve
from .pack import GRID, _weight
from .sampler import _BANDS, _B, _add, _check, _loud, _sinc, _voice, _ZERO, PAD, PARAMS

LV = np.arange(-40, 1, 4)                 # 音色表的格子：比最响的一下低几 dB
W = _weight(GRID)

# ───────────────────────── 哪一件用哪份料 ─────────────────────────
# parts：[(料, 加几 dB)]；st 移几个半音；pan −1 左 … 1 右；eq 照鼓槌补谱的程度；alt：{记号: 换成的料}；lead：起音慢的（沙筒、铃鼓）提前放，让响的那一下落在拍上；how：sweep 扫、swell 滚到顶；ring：另加的衰减，几秒落 60 dB；tame：把每一下最尖的头削圆几 dB；bend：敲下以后音高怎么走；say：不是真的这一件时的一句话（验收单照登）
_S = lambda *parts, pan=0., st=0., eq=0., lv=-20., **k: dict(parts=parts, pan=pan, st=st, eq=eq, lv=lv, **k)
_STD = dict(
    kick=_S(('kick', 0), ('kickbuzz', -23), eq=1, lv=-19.5, tame=3.5), kick2=_S(('kick', 0), st=-1.5, eq=.5, lv=-19.5, tame=3.5), rim=_S(('rim', 0), pan=.06, lv=-24.5), snare=_S(('snare', 0), eq=1, pan=.06, lv=-18.7, tame=3.5), snare2=_S(('edge', 0), eq=1, pan=.06, lv=-20.5, tame=2.),
    hat=_S(('hat', 0), eq=1, pan=.32, lv=-31, ring=.7, alt=dict(mute='tight', dead='tight')), openhat=_S(('open', 0), eq=1, pan=.32, lv=-24.5, short='half', alt=dict(mute='half')), pedalhat=_S(('foot', 0), eq=1, pan=.32, lv=-35),
    ride=_S(('ping', 0), ('ride', -7), eq=1, pan=-.38, lv=-30.5, ring=7.), ridebell=_S(('bell', 0), ('ride', -15), eq=1, pan=-.38, lv=-25.5), ride2=_S(('ping', 0), ('ride', -4), st=1.6, eq=.6, pan=-.5, lv=-31, ring=6.),
    crash=_S(('crash', 0), eq=1, pan=.42, lv=-20, roll='cymroll'), crash2=_S(('crash', 0), st=-2.4, eq=.8, pan=-.45, lv=-20.5, roll='cymroll'), splash=_S(('splash', 0), eq=1, pan=.12, lv=-23), china=_S(('china', 0), eq=.8, pan=-.55, lv=-21.5),
    tom1=_S(('tom1', 0), ('tom1.tip', 0), tame=3., eq=1, pan=.34, lv=-19), tom2=_S(('tom2', 0), ('tom2.tip', 0), tame=3., eq=1, pan=.12, lv=-18.7), tom3=_S(('tom3', 0), ('tom3.tip', 0), tame=3., eq=1, pan=-.14, lv=-18.7), floor=_S(('floor', 0), ('floor.tip', 0), tame=3., eq=1, pan=-.4, lv=-19),
    brush_tap=_S(('snare', 0), pan=.06, lv=-26), brush_sweep=_S(('stir', 0), pan=.06, lv=-26, how='sweep'))
def _but(d, **k): return {**d, **{n: {**d[n], **v} for n, v in k.items()}}
_JAZZ = _but(_STD, kick=dict(parts=(('kick', 0), ('kickbuzz', -19)), eq=0., st=2., tame=2., lv=-21.5), kick2=dict(st=.5, eq=0., lv=-21.5), snare=dict(tame=2., eq=.3, lv=-19.7), snare2=dict(eq=.2), hat=dict(eq=.4), openhat=dict(eq=.4), pedalhat=dict(eq=0., lv=-31), ride=dict(parts=(('ping', 0), ('ride', -5)), eq=.6, lv=-28),
             crash=dict(eq=.5, lv=-21.5), **{n: dict(st=1.5, eq=.7) for n in ('tom1', 'tom2', 'tom3', 'floor')})
_BRUSH = _but(_STD, kick=dict(parts=(('kick', 0), ('kickbuzz', -19)), eq=0., st=1., tame=1., lv=-22.5), kick2=dict(eq=0., lv=-22.5), snare=dict(tame=0., eq=0., lv=-22), snare2=dict(eq=0., lv=-23), hat=dict(eq=0., lv=-31), openhat=dict(eq=0., lv=-26), pedalhat=dict(eq=0., lv=-31), ride=dict(parts=(('ride', 0),), eq=0., lv=-29), ridebell=dict(lv=-28),
              ride2=dict(parts=(('ride', 0),), eq=0., lv=-30), crash=dict(eq=0., lv=-23), crash2=dict(eq=0., lv=-23.5), splash=dict(eq=0., lv=-25.5), china=dict(eq=0., lv=-24), brush_tap=dict(lv=-25.5), brush_sweep=dict(lv=-24),
              **{n: dict(parts=((n, 0),), eq=.25, tame=0., lv=-21) for n in ('tom1', 'tom2', 'tom3', 'floor')})
_POWER = _but(_STD, kick=dict(parts=(('kick', 0),), st=-1.5, tame=6.), snare=dict(st=-1.5, tame=6.), **{n: dict(st=-2., tame=5.) for n in ('tom1', 'tom2', 'tom3', 'floor')})
_TABLA = '没有塔布拉的录音，是用真的手敲声去激励按塔布拉分音调好的共鸣，低鼓用框鼓的录音加上推皮的滑音，不是真的塔布拉'
HAND = dict(
    clap=_S(('clap', 0), lv=-23.5), cowbell=_S(('bell_mid', 0), st=3., pan=.25, lv=-26, alt=dict(mute='bell.mute')), mambo_bell=_S(('bell_lo', 0), pan=.2, lv=-26, alt=dict(mute='bell.mute')), cha_bell=_S(('bell_hi', 0), st=3., pan=.3, lv=-28, alt=dict(mute='bell.mute')),
    tambourine=_S(('tambourine', 0), pan=.2, lv=-24, lead=True, roll='tambourine.roll'), triangle=_S(('triangle', 0), pan=-.5, lv=-27, roll='triangle.roll', alt=dict(mute='triangle.mute', dead='triangle.dead')), triangle_mute=_S(('triangle.mute', 0), pan=-.5, lv=-30, alt=dict(mute='triangle.dead', dead='triangle.dead')),
    shaker=_S(('shaker', 0), pan=.4, lv=-27, lead=True, swap=True), maracas=_S(('maracas', 0), pan=-.42, lv=-29, lead=True, swap=True), cabasa=_S(('cabasa', 0), pan=-.4, lv=-28, lead=True, alt=dict(mute='cabasa.hit', dead='cabasa.hit')),
    clave=_S(('clave', 0), pan=.25, lv=-25), woodblock_hi=_S(('wood', 0), st=4., pan=.4, lv=-28.5), woodblock_lo=_S(('wood', 0), st=-1., pan=.4, lv=-28), agogo_hi=_S(('agogo_hi', 0), pan=-.35, lv=-28), agogo_lo=_S(('agogo_lo', 0), pan=-.35, lv=-26.5),
    conga_hi=_S(('quinto', 0), pan=-.3, lv=-21), conga_lo=_S(('conga', 0), pan=-.22, lv=-21), conga_mute=_S(('quinto', 0), ('conga.bass', -9), pan=-.3, lv=-26.5, ring=.17), conga_slap=_S(('conga.slap', 0), pan=-.3, lv=-24.5),
    bongo_hi=_S(('bongo_hi', 0), pan=.38, lv=-25, alt=dict(mute='bongo_hi.mute')), bongo_lo=_S(('bongo_lo', 0), pan=.32, lv=-24, alt=dict(mute='bongo_lo.mute')),
    darbuka_dum=_S(('dum', 0), lv=-23), darbuka_tek=_S(('tek', 0), lv=-25.5), darbuka_ka=_S(('ka', 0), lv=-27, alt=dict(mute='soft')),
    framedrum=_S(('frame_lo', 0), lv=-23.5, alt=dict(mute='frame_lo.mute')), framedrum_hi=_S(('frame_hi', 0), lv=-25, alt=dict(mute='frame_hi.mute')), cajon=_S(('cajon', 0), lv=-22.5), cajon_slap=_S(('cajon.slap', 0), lv=-24.5),
    pengling=_S(('zill', 0), pan=-.2, lv=-26),
    tabla_na=_S(('tabla.na', 0), lv=-26, say=_TABLA), tabla_tin=_S(('tabla.tin', 0), lv=-26, say=_TABLA), tabla_te=_S(('bongo_hi.mute', 0), st=2., ring=.09, lv=-29, say=_TABLA),
    baya_ge=_S(('frame_lo', 0), bend=((0, 0), (.05, 0), (.17, 3.), (.32, 4.6), (.6, 4.)), lv=-24.5, say=_TABLA), baya_ke=_S(('frame_lo.mute', 0), st=4., ring=.12, lv=-29.5, say=_TABLA),
    slitdrum=_S(('slit_lo', 0), pan=-.15, lv=-25), slitdrum_hi=_S(('slit_hi', 0), pan=.15, lv=-26), grancassa=_S(('grancassa', 0), lv=-22), tamtam=_S(('gong', 0), pan=-.15, lv=-22), suscymbal=_S(('swell', 0), pan=.15, lv=-22, how='swell', roll='cymroll'))
KITS = dict(std=_STD, room=_STD, jazz=_JAZZ, brush=_BRUSH, power=_POWER)
FAR = ('orchestra',)                      # 旧音色库的鼓组，但手持打击、大鼓、锣换成真录音
FEW = 8                                   # 录音不足这么多份的件：每一下再随机挪一点击点（谱上 ±1.5 dB 的起伏）
_ROOM = dict(std=(.30, -15.), jazz=(.42, -13.), brush=(.36, -14.), room=(.75, -7.5), power=(.95, -7.), orchestra=(.5, -16.))      # 余响落 60 dB 几秒，比直达声低几 dB


# ───────────────────────── 屋子 ─────────────────────────
@lru_cache(64)
def room(kind, pan, far=0.):
    """一件鼓在屋里的反射（不含直达声）→ (n, 2)，能量 1。7×5.6×3 米，鼓在一头，一对话筒在两米外；墙吃高频。前 45 毫秒按镜像声源逐条算，往后是两声道不相关的余响，全组共用"""
    rt = _ROOM[kind][0]; big = 1 + .5 * (rt > .6); Lx, Ly, Lz = 7 * big, 5.6 * big, 3 * big; n = int((rt * 1.15 + .02) * SR); h = np.zeros((n, 2)); src = np.array([Lx / 2 + 1.5 * pan + .17, 1.6 + far, .9]); mics = [np.array([Lx / 2 + s * .12, 3.7, 1.5]) for s in (-1, 1)]; c = 343.; R = .80 if big > 1 else .74
    d0 = min(np.linalg.norm(src - m) for m in mics); q = [(i, j, k, a, b, e) for i in range(-3, 4) for j in range(-3, 4) for k in range(-3, 4) for a in (0, 1) for b in (0, 1) for e in (0, 1)]; ord_ = {}
    for i, j, k, a, b, e in q:
        o = abs(i - a) + abs(i) + abs(j - b) + abs(j) + abs(k - e) + abs(k)
        if not 0 < o < 7: continue
        p = np.array([2 * i * Lx + (1 - 2 * a) * src[0], 2 * j * Ly + (1 - 2 * b) * src[1], 2 * k * Lz + (1 - 2 * e) * src[2]])
        for ch, m in enumerate(mics):
            v = p - m; d = np.linalg.norm(v); t = (d - d0) / c * SR; g = R ** o * d0 / d * (.75 + .25 * (1 if ch else -1) * v[0] / d)
            if t < min(n - 2, .09 * SR): u = ord_.setdefault(min(o, 4), np.zeros((n, 2))); u[int(t), ch] += g * (1 - t % 1); u[int(t) + 1, ch] += g * (t % 1)
    f = np.fft.rfftfreq(2 * n, 1 / SR); e = np.zeros((n, 2))
    for o, u in ord_.items(): e += np.fft.irfft(np.fft.rfft(u, 2 * n, axis=0) / np.sqrt(1 + (f / (9000 / o)) ** 2)[:, None] * (f * f / (f * f + 180 ** 2))[:, None], axis=0)[:n]
    z = np.random.default_rng(1959).standard_normal((2 * n, 2)); Z = np.fft.rfft(z, axis=0); t = np.arange(n) / SR; tail = np.zeros((n, 2)); cut = [150, 300, 700, 2000, 5600, 16000]
    for a, b, k in zip(cut, cut[1:], (1.15, 1.05, 1., .8, .5)): tail += np.fft.irfft(Z * ((f >= a) & (f < b))[:, None], axis=0)[:n] * 10 ** (-3 * t / (rt * k))[:, None]
    on = np.clip((t - .012) / .035, 0, 1)[:, None]; h = e * 10 ** (-1.5 * t / rt)[:, None] / np.sqrt((e ** 2).sum()) + .8 * tail * on / np.sqrt(((tail * on) ** 2).sum()); w = int(.1 * n); h[-w:] *= np.linspace(1, 0, w)[:, None]; return (h / np.sqrt((h ** 2).sum()) * np.sqrt(2)).astype(np.float32)


def air(kind, pan, m):
    """站在 pan 处的一件（单声道 m）在屋里激起的反射，不含直达声"""
    from scipy.signal import oaconvolve
    return oaconvolve(m[:, None], room(kind, round(float(pan) * 5) / 5), axes=0).astype(np.float32) * np.float32(10 ** (_ROOM[kind][1] / 20) * .7071)


def place(kind, pan, m):
    """一件的声音摆进屋里：直达声按位置分左右（本来是立体声的，两边各乘），反射另加"""
    a = (np.clip(pan, -1, 1) + 1) * np.pi / 4; g = np.array([np.cos(a), np.sin(a)], np.float32); y = air(kind, pan, m if m.ndim == 1 else m.sum(1) * np.float32(.7071)); y[:len(m)] += m[:, None] * g if m.ndim == 1 else m * g * np.float32(1.414); return y


# ───────────────────────── 料 ─────────────────────────
class Piece:
    """录音包里的一件：全部录音按原来有多响排开"""
    @staticmethod
    @lru_cache(None)
    def of(name):
        for p in ('drums', 'cymbals', 'percussion'):
            if (q := pack.load(p)) and name in q.arts: return Piece(q, name)
        return None

    def __init__(self, p, name):
        A = p.arts[name]; self.pack, self.name, self.kind = p, name, A['kind']; self.ids = A['ids']; S = [p.S[i] for i in self.ids]; self.nat, self.tone = np.array([s['nat'] for s in S]), np.array(A['tone'], np.float32); self.eq = np.array(p.meta.get('eq', {}).get(name, np.zeros(len(GRID))), np.float32)
        self.cut = A['cut']; self.tag = [s.get('t', '') for s in S]; self._fir = OrderedDict(); self.few = len(set(self.ids)) < FEW; self.pull = .85 if self.few or name.startswith('tabla') else .75 if name.startswith(('tom', 'floor')) else .5      # 录音多的件，各份的脾气留一半：全拉平了，连着打反而像同一下

    def choose(self, L, rng, used=(), tag=None, h=1.):
        """要这么响（比最响的低几 dB）的一下 → 第几份录音。原来就差不多响的几份里，近来没用过的，抽一份"""
        ok = np.array([tag is None or t == tag or not t for t in self.tag]); d = np.where(ok, np.abs(self.nat - np.clip(L, self.nat.min(), self.nat.max())), 1e3); o = np.argsort(d, kind='stable')[:int(ok.sum())]
        if not h: return int(o[0])
        near = [int(i) for i in o if d[i] <= d[o[0]] + 2.5]; near = near if len(near) >= 4 else [int(i) for j, i in enumerate(o[:4]) if d[i] <= (14 if j < 2 and self.name != 'gong' else 7 if self.name != 'gong' else 3)] or [int(o[0])]; k = min(3, len(near) - 1); fresh = [i for i in near if i not in list(used)[len(used) - k:]] or near; return fresh[int(rng.random() * len(fresh))]

    def shape(self, i, L, eq, wig, st=0., ring=0.):
        """第 i 份录音要打成 L 这么响、补 eq 成鼓槌的谱、整件移了 st 个半音 → (最小相位滤波, 滤过以后最响的 0.3 秒离 0 dB 还差多少)：每份录音余韵长短不同，光看头一下会忽大忽小"""
        L = float(np.clip(round(L / 1.5) * 1.5, -40, 0)); k = (i, L, eq, wig, st, ring)
        if k not in self._fir:
            q = self.pack.S[self.ids[i]]; s = shifted(np.array(q['s'], float), st + q.get('st', 0.)); T = shifted(np.array([np.interp(L, LV, c) for c in self.tone.T]), st); a = 10 ** ((s + W) / 10); T = T - 10 * np.log10((10 ** ((T + W) / 10)).sum()); s = s - 10 * np.log10(a.sum()); c = np.clip((T - s) * self.pull, -12, 12) * np.clip((s - s.max() + 60) / 15, 0, 1) + eq * shifted(self.eq, st)      # 录音里几乎没有的频段不硬提
            up = np.clip(np.log2(GRID / self.cut) * 2, 0, 1); ratio = lambda e: 10 * np.log10(((10 ** ((e + W) / 10)) * up).sum() / ((10 ** ((e + W) / 10)) * (1 - up)).sum()); c = c + up * np.clip(ratio(T + eq * shifted(self.eq, st)) - ratio(s + c), -8, 8) * (1. if self.pull > .6 else .8)      # 亮暗的大势锁在表上：重一级就亮一级，不因为换了录音倒过来
            if wig: c = c + _wiggle(wig)
            c = c - 10 * np.log10((10 ** ((s + c + W) / 10)).sum()); f = np.fft.rfftfreq(8192, 1 / SR); r = q['sr']; a = q['ls'] if q['le'] else max(0, q['sp'] - int(.2 * r)); y = np.stack([z[PAD + a:PAD + a + int(.6 * r)] for z in self.pack.sample(self.ids[i])[0]], 1) / 32768.
            N = 1 << int(np.ceil(np.log2(len(y) + r // 4))); u = np.fft.rfftfreq(N, 1 / r) * 2 ** ((st + q.get('st', 0.)) / 12); y = np.fft.irfft(np.fft.rfft(y, N, axis=0) * 10 ** (np.interp(np.log(np.maximum(u, 20)), np.log(GRID), c + W) / 20)[:, None], axis=0); y = y * np.exp(-6.9 * np.arange(N) / r / ring)[:, None] if ring else y; e = np.concatenate([[0], np.cumsum((y ** 2).sum(1))]); w = int(.3 * r); g = -10 * np.log10((e[w:] - e[:-w]).max() / w + 1e-12)
            self._fir[k] = pack._minphase(np.interp(np.log(np.maximum(f, 20)), np.log(GRID), c), 4097), float(g)
            while len(self._fir) > 160: self._fir.popitem(last=False)
        self._fir.move_to_end(k); return self._fir[k]


def shifted(e, st):
    """谱（GRID 的格子）整个移高 st 个半音"""
    return e if not st else np.interp(np.log(GRID) - st * np.log(2) / 12, np.log(GRID), e)


@lru_cache(None)
def _wiggle(k):
    r = np.random.default_rng(700 + k); x = r.normal(size=len(GRID) + 8); w = np.array([.3, .8, 1, .8, .3]); return np.convolve(x, w / np.sqrt((w ** 2).sum()), 'same')[4:-4] * 1.5


# ───────────────────────── 一件鼓 ─────────────────────────
class Lane:
    """一套鼓组里的一件。render 奏一下；track 奏一串：轮着用录音、开镲被掐、扫圈一圈接一圈"""
    drum = True

    def __init__(self, kit, name, db=0.):
        d = (KITS.get(kit) or {}).get(name) or HAND[name]; self.kit, self.name, self.db, self.spec = kit if kit in _ROOM else 'std', name, db, d; self.rev = revision(); self._lv = _levels().get(self.kit, {}).get(name, {})
        self.cut = Piece.of(d['parts'][0][0]).cut * 2 ** (d['st'] / 12)            # 亮暗的分界
        self.arts = tuple(d.get('alt', ())) + (('roll',) if d.get('roll') else ())

    def __repr__(self): return f"<录音鼓件 {self.kit}/{self.name}：{'＋'.join(p for p, _ in self.spec['parts'])}>"

    def render(self, note, sr=SR, rng=None):
        return self.track([note], sr, rng if rng is not None else np.random.default_rng(0), cut=True)[0]

    def track(self, notes, sr, rng, cut=False):
        """→ (声音, 比第一个音的时刻早几个样本)。notes 的 t 从 0 起；cut：不许提前"""
        d = self.spec; used, turn, last, out = {}, 'Up', None, []; notes = sorted(notes, key=lambda n: n.t); t0 = min(n.t for n in notes)
        for j, n in enumerate(notes):
            P = {k: v[0] for k, v in PARAMS.items()}; _check(n.p); P.update(n.p)
            if not 0 <= n.vel <= 1: raise YueError(f"vel={n.vel} 应在 0..1（t={n.t:.3f}s）")
            h, art, stop = P['humanize'], getattr(n, 'art', None), getattr(n, 'choke', None); z = np.clip(rng.standard_normal(3), -2, 2) * h; vel = max(n.vel, 1 / 127); L = 40 * np.log10(vel); base = L * P['vel_to_gain'] + P['gain'] + z[1] * .35 + self.db
            turn = turn if last is None or not d.get('swap') else 'Down' if n.t - last.t > .4 or n.vel > last.vel * 1.15 else 'Up' if turn == 'Down' else 'Down'
            if d.get('swap') and last is None: turn = 'Down'
            nx = notes[j + 1].t - n.t if j + 1 < len(notes) else 1e9; key = ''
            if art in d.get('alt', {}): parts, key = ((d['alt'][art], 0.),), art
            elif art == 'roll' and d.get('roll'): parts, key = ((d['roll'], 0.),), 'roll'
            elif d.get('short') and stop is not None and stop <= .3: parts, key = ((d['short'], 0.),), 'short'
            elif d.get('how') == 'swell' and n.dur < .45: parts, key = (('mallet', 0.),), 'hit'
            else: parts = d['parts']
            lv = self._lv.get(key, self._lv.get('', 0.)); lead = 0
            late = 0
            if d.get('how') == 'swell' and not key and (gone := n.dur - max(q['sp'] / q['sr'] for q in (Piece.of('swell').pack.S[k] for k in Piece.of('swell').ids))) > .3:      # 比最长的一条渐强还长：前面用轻轻的滚奏垫着，接上去
                p = Piece.of('cymroll'); late = int(gone * SR); m = Note(n.t, gone + .5, n.pitch, n.vel, curve([[0, -34], [gone, -25]]), n.bright); y = self._one(p, p.choose(-30, rng, (), None, h), m, P, base + lv, -30, d['st'] + z[0] * .035, 0, 'roll', 0., .3, 0.); out.append((int(round((n.t - t0) * SR)), y))
            for name, plus in parts:
                p = Piece.of(name); w = int(rng.integers(1, 7)) if p.few and h else 0; how = 'roll' if key == 'roll' else d.get('how') if not key else None
                if how == 'swell': i, pos, fade = self._swell(p, n.dur - late / SR); fade = .6 if late else fade
                elif how in ('sweep', 'roll'): i = p.choose(-1e3 if how == 'sweep' and n.dur > .9 else L, rng, used.get(name, ()), None, h); s = p.pack.S[p.ids[i]]; pos, fade = (rng.random() if h else 0.) * max(0, s['le'] - s['ls'] - .3 * s['sr']), None
                else: i, pos, fade = p.choose(L, rng, used.get(name, ()), turn if d.get('swap') else None, h), 0., None
                used.setdefault(name, []).append(i); y = self._one(p, i, n, P, base + lv + plus + p.pack.S[p.ids[i]].get('off', 0.) * (p.kind == 'tip'), L if P['vel_to_bright'] else -4., d['st'] + z[0] * (.06 if p.few else .035), w, how, pos, fade, z[2])
                if d.get('lead'): lead = int(max(0., min(60., p.pack.S[p.ids[i]]['on'] - 8)) / 1000 * SR)
                if d.get('ring') and not how: y = y * np.exp(-6.9 * np.arange(len(y)) / SR / d['ring']).astype(np.float32).reshape(-1, *[1] * (y.ndim - 1))
                if art in ('mute', 'dead') and not key: y = y * np.exp(-6.9 * np.arange(len(y)) / SR / (.22 if art == 'mute' else .09)).astype(np.float32).reshape(-1, *[1] * (y.ndim - 1))      # 没有专门录的：拿手或布捂着，响一下就没
                c = min(stop if stop is not None else 1e9, nx + .02 if how == 'sweep' else 1e9)
                if c * SR < len(y): a = int(c * SR); t = np.arange(len(y) - a) / SR; y = y[:a + int(.13 * SR)].copy(); y[a:] *= (10 ** (-3 * t / (.09 if how != 'sweep' else .12)))[:len(y) - a].astype(np.float32).reshape(-1, *[1] * (y.ndim - 1))      # 镲片合拢：九十毫秒里落 60 dB，不是一刀切
                if lead and cut: y = y[lead:].copy(); k = min(len(y), 384); y[:k] *= np.linspace(0, 1, k, dtype=np.float32).reshape(-1, *[1] * (y.ndim - 1))
                if d.get('tame') and len(y): c = np.abs(y).max() * 10 ** (-d['tame'] / 20) + 1e-9; y = y / (1 + np.abs(y / c) ** 4) ** .25      # 最尖的几毫秒压圆，别处不动
                out.append((int(round((n.t - t0) * SR)) + late - (0 if cut else lead), y))
            last = n
        a = min(0, min(s for s, _ in out)); wide = any(y.ndim > 1 for _, y in out); m = np.zeros((max(s + len(y) for s, y in out) - a,) + ((2,) if wide else ()), np.float32)
        for s, y in out: m[s - a:s - a + len(y)] += y if y.ndim > 1 or not wide else np.repeat(y[:, None], 2, 1) * .7071
        return place(self.kit, d['pan'], m), -a

    def _swell(self, p, dur):
        """滚到顶要 dur 秒：挑刚好够长的一条渐强，从中间切进去，顶落在音的末尾"""
        T = [p.pack.S[i]['sp'] / p.pack.S[i]['sr'] for i in p.ids]; i = next((int(k) for k in np.argsort(T) if T[k] >= dur * .97), int(np.argmax(T))); return i, max(0., T[i] - dur) * p.pack.S[p.ids[i]]['sr'], min(.35, .25 * dur)

    def _one(self, p, i, n, P, db, L, st, wig, how, pos, fade, z):
        s = p.pack.S[p.ids[i]]; chans, ls, le = p.pack.sample(p.ids[i]); rate = s['sr']; pc = curve(n.pitch); pt, pv = pc[:, 0], pc[:, 1] - pc[0, 1] + P['tune'] / 100 + st + s.get('st', 0.); ratio = rate / SR; loop = bool(le); pt, pv = _add(pt, pv, *np.array(self.spec['bend'], float).T) if self.spec.get('bend') else (pt, pv); gc, bc = (curve(x) if x is not None else _ZERO for x in (n.gain, n.bright))
        dur = n.dur if how in ('sweep', 'roll') else 1e3; ve = np.array([0., .0005, 0., 1e6, 0., .4])
        if how == 'sweep':                                  # 一圈：轻轻带起来、到头再放掉，下一圈接上
            q = max(dur, .12); ve[5] = .5; fade = min(.1, .03 + .12 * q); g = np.array([0, .3, .65, 1.]) * q; gc = np.array([[t, np.interp(t, gc[:, 0], gc[:, 1]) + a] for t, a in zip(g, (0, 0, -2.5, -5))])
        if how == 'roll': ve[5], fade = (1.6 if self.name == 'triangle' else .35), .012
        if P['attack'] is not None: ve[1] = max(P['attack'], .0005)
        if P['decay'] is not None: ve[3], ve[4] = P['decay'] / .6, -100.
        if P['sustain'] is not None: ve[4] = 20 * np.log10(max(1e-5, P['sustain'])); ve[3] = 1. if P['decay'] is None else ve[3]
        if P['release'] is not None and how: ve[5] = P['release'] / .6
        pos = pos + P['start'] * rate; lo = ratio * 2 ** (min(0., pv.min()) / 12); N = int((min(dur + ve[5] * .87, 1e2) if loop else (len(chans[0]) - 2 * PAD - pos) / lo / SR) * SR) + 2 * _B; tab = _sinc(min(len(_BANDS) - 1, int(np.searchsorted(_BANDS, ratio * 2 ** (max(0., pv.max()) / 12) * .97))))
        h, g = p.shape(i, L, self.spec['eq'], wig, self.spec['st'], 0. if how else self.spec.get('ring', 0.)); amp = 10 ** ((db + g) / 20); zero, res = np.zeros(8), []
        for d in chans:
            out = np.zeros((max(N, 64), 2), np.float32); m = _voice(out, amp, 0., d, d, ls, le, int(loop), float(max(0, pos)), float(ratio), tab, float(SR), float(dur), 0., ve, np.array([0., 0, 0, 1, 0, 1]), zero[:2], zero, pt, pv, gc[:, 0], gc[:, 1], bc[:, 0], bc[:, 1], float(P['bright']), 1500., float(P['cutoff'] or 20000.), float((P['resonance'] or 0.) - 3.01), float(fade or 0.), 1e9, .01, np.zeros(2, np.float32), 0.)
            res.append(out[:m, 0])
        from scipy.signal import oaconvolve
        y = res[0] if len(res) == 1 else np.stack(res, 1) * np.float32(.7071); return (oaconvolve(y, h) if y.ndim == 1 else oaconvolve(y, h[:, None], axes=0))[:len(y)].astype(np.float32)


# ───────────────────────── 给鼓组用 ─────────────────────────
def ready(): return all(pack.load(p) is not None for p in ('drums', 'cymbals', 'percussion'))


def has(kit, name, hand=True):
    """这套鼓组的这一件有没有真录音"""
    return ready() and (name in KITS.get(kit, {}) or hand and name in HAND)


@lru_cache(None)
def revision(): return ''.join(pack.load(p).rev for p in ('drums', 'cymbals', 'percussion') if pack.load(p)) + hashlib.sha1(json.dumps(_levels(), sort_keys=True).encode()).hexdigest()[:8]


@lru_cache(None)
def _levels():
    f = pack.DIR / 'drums.json'; return json.loads(f.read_text('utf-8'))['levels'] if f.exists() else {}


def arts(kit):
    """有专门录音的记号，写成 "鼓件:记号"，交给演奏层：这些不再叠近似"""
    return tuple(f"{n}:{a}" for n in kit if isinstance(kit[n], Lane) for a in kit[n].arts)


def flaw(kit, used):
    """用到的件里，录音本身的短处 → 一句话；没有 → 空"""
    ks = [k for k in used if isinstance(kit.get(k), Lane)]; stick = [k for k in ks if kit[k].kit != 'brush' and k in _STD and kit[k].spec['eq'] and not k.startswith(('kick', 'pedalhat'))]
    return '这套鼓录的时候是用塑料鼓刷打的，鼓槌那股硬劲是照鼓槌录音的谱补上去的；换成鼓刷那套鼓组就是录音原样' if stick else ''


def level():
    """每套鼓组每一件、每种换料的记号，力度 0.7 奏几下，对到表里写的响度，写 drums.json"""
    f = pack.DIR / 'drums.json'; f.unlink(missing_ok=True); _levels.cache_clear(); revision.cache_clear(); out = {}
    for k in (*KITS, *FAR):
        for n in {**KITS.get(k, {}), **HAND}:
            x = Lane(k, n); want = x.spec['lv']; r = {}
            for key, art, kw in [('', None, {}), *((a, a, {}) for a in x.arts), *([('short', None, dict(choke=.2))] if x.spec.get('short') else []), *([('hit', None, dict(dur=.2))] if x.spec.get('how') == 'swell' else [])]:
                v = []
                for seed in range(3): q = Note(0, kw.get('dur', 1.6 if key == 'roll' or x.spec.get('how') else .4), curve(60.), .7); q.art = art; q.__dict__.update({a: b for a, b in kw.items() if a == 'choke'}); v.append(_loud(x.render(q, SR, np.random.default_rng(seed))))
                r[key] = round(want + {'roll': 2, 'mute': -3, 'dead': -4}.get(key, 0) - float(np.mean(v)), 2)
            out.setdefault(k, {})[n] = r
    f.write_text('{"about": "python -m yue.drums --level 量出来的，不要手改：各件要加几 dB 才响到 yue/drums.py 里写的 lv",\n"levels": {\n' + ',\n'.join(json.dumps(k) + ': {\n' + ',\n'.join(f'  {json.dumps(n)}: {json.dumps(r)}' for n, r in v.items()) + '}' for k, v in out.items()) + '}}\n', encoding='utf-8', newline='\n'); _levels.cache_clear(); revision.cache_clear()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if '--level' in sys.argv: level(); print(f"写好 {pack.DIR / 'drums.json'}")
    else:
        for k in KITS: print(f"{k}：" + '　'.join(f"{n}={'＋'.join(p for p, _ in d['parts'])}" for n, d in KITS[k].items()))
        print('共用：' + '　'.join(f"{n}={'＋'.join(p for p, _ in d['parts'])}{' ' + '/'.join(d['alt']) if d.get('alt') else ''}" for n, d in HAND.items()))
