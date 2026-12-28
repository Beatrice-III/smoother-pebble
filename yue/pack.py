"""录音包：一件乐器一个文件（assets/packs/<名>.pack），里面是真录音。用到才读，逐个样本解压，内存里只留最近用到的。

    from yue.sampler import sf
    sf("violin")              # 有录音包就用录音包，没有的用旧音色库；font="gu" 强制用旧的
    from yue.pack import packs; packs()          # 现在有哪些包、各管哪些乐器

文件：8 字节 "YUEPACK1" + 4 字节长度 + zlib 压过的 JSON + 各 Vorbis 流的公用头 + 各样本。JSON：
  instr    {乐器名: 奏法或 {arts, standin, …}}：这个包给哪些乐器发声（见 dressed）
  arts     {奏法: ids 样本号, kind held|ring|short, layers 各力度层居中的力度, rel 松开后落 60 dB 的秒数（可以随音高变：[[音高, 秒], …]）, ring 至少响几秒, map 音色地图, pull 各根分音往图上靠的程度，默认 1, borrow 只有一份录音的音，反复时最远借隔几个半音的（默认 4.2；写了它，平常只用最近的那份）, reach 高分音最多补几 dB，默认 10（铜管一层比一层亮得多，要更多）, tame 音头最尖的几毫秒压圆到比这一音的响度高几 dB 为止（贴着弦录的、线路直录的才要：手指打弦那一下比音本身高二十 dB，整首歌的音量就让它卡住了）, width 立体声的录音左右各站多开，默认 1（一组小提琴的两支话筒几乎不相干，不收一点，合成单声道要掉 3 dB）}
  samples  src 原始文件, m 实测根音, ls/le 循环, xf rho 接缝淡化多长、两头多像, sp 稳定处, skip 开头跳过几秒（起音太慢的、借来移低的）, g 归到同一响度要加几 dB, v 力度层, s 谱包络, p 各分音强弱, h b 压缩流的位置, w 拉平时去掉的音高起伏, dk t0 自己衰减的长音：从 t0 起循环，每秒再落 dk dB
做包的脚本在 scripts/（make_packs.py、packlib.py），从原始录音一条命令重做。命令行：python -m yue.pack 列出全部包。
"""
import hashlib
import io
import json
import mmap
import struct
import threading
import zlib
from collections import OrderedDict
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import calibrate
from .grid import YueError
from .ir import SR, curve
from .sampler import _BANDS, _B, _CAL, _LEGATO, _SOLO, _ZERO, _add, _check, _loud, _sinc, _voice, PAD, PARAMS, SFSource

DIR = Path(__file__).resolve().parent / 'assets' / 'packs'
MAGIC = b'YUEPACK1'
GRID = np.geomspace(40, 18000, 40)                # 谱包络的频率点，每倍频程四个半


def _weight(f):
    """听感加权（BS.1770 的高架与低切），dB"""
    f = np.asarray(f, float); z = np.exp(-2j * np.pi * f / 48000); a = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z * z) / (1 - 1.69065929318241 * z + .73248077421585 * z * z)
    b = (1 - 2 * z + z * z) / (1 - 1.99004745483398 * z + .99007225036621 * z * z); return 20 * np.log10(np.abs(a * b) + 1e-9)


def loudness(e, m):
    """谱包络 e（GRID 上每根分音的 dB）在音高 m 上有多响：全部分音加权相加"""
    f = 440 * 2 ** ((m - 69) / 12) * np.arange(1, 65); f = f[f < 18000]; return float(10 * np.log10(np.sum(10 ** ((np.interp(np.log(f), np.log(GRID), e) + _weight(f)) / 10)) + 1e-20))


class Pack:
    CACHE_MB = 96
    _smp, _lock = OrderedDict(), threading.Lock()            # 全部包共用一份缓存

    def __init__(self, path):
        self.path = Path(path)
        with open(path, 'rb') as f: self.mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        if self.mm[:8] != MAGIC: raise YueError(f"{path} 不是录音包")
        n = struct.unpack('<I', self.mm[8:12])[0]; raw = self.mm[12:12 + n]; self.meta = json.loads(zlib.decompress(raw)); self.rev = hashlib.sha1(raw + str(len(self.mm)).encode()).hexdigest()[:12]
        p = 12 + n; self.heads = []
        for k in self.meta['heads']: self.heads.append(self.mm[p:p + k]); p += k
        self.base, self.name, self.S, self.arts = p, self.meta['name'], self.meta['samples'], self.meta['arts']
        lent = set()
        for i, s in enumerate(self.S):
            if 'at' in s:                                    # 借别的包里的录音：只记包名和原始文件名
                q = load(s['at'][0])
                if q is None: raise YueError(f"{self.path.name} 要用 {s['at'][0]}.pack 里的录音，找不到那个包")
                n = next((j for j, x in enumerate(q.S) if x['src'] == s['at'][1]), None)
                if n is None: raise YueError(f"{self.path.name} 借的 {s['at'][1]} 已经不在 {s['at'][0]}.pack 里：重做一遍 {self.path.stem}（scripts/make_packs.py）")
                self.S[i] = {**q.S[n], **s, 'no': n}; lent.add(q.rev)
            else: s['s'], s['p'] = np.array(s['s'], np.float32), np.array(s['p'], np.float32)
        self.rev += ''.join(sorted(lent))
        for a in self.arts.values():
            if a.get('map'): a['map'] = {k: None if v is None else np.array(v, np.float32) for k, v in a['map'].items()}

    def sample(self, i):
        """→ ([每个声道一条，两端各补 PAD 个点、循环接好], 循环头, 循环尾)"""
        s = self.S[i]
        if 'at' in s: return load(s['at'][0]).sample(s['no'])
        k = (self.rev, i)
        with self._lock:
            if k in self._smp: self._smp.move_to_end(k); return self._smp[k]
            import soundfile
            o, n = s['b']; d, _ = soundfile.read(io.BytesIO(self.heads[s['h']] + self.mm[self.base + o:self.base + o + n]), dtype='int16', always_2d=True); z = np.zeros(PAD, np.int16); ls, le, X = s['ls'], s['le'], s.get('xf', 0)
            if le and X:                                     # 循环尾交叉淡化到循环头之前的那一段：越像的两段，中间压得越多，不鼓不凹
                t = np.pi / 2 * (np.arange(X) + .5) / X; g = 1 / np.sqrt(1 + s['rho'] * np.sin(2 * t)); d = d[:le].copy(); d[le - X:] = np.clip(np.rint(d[le - X:] * (np.cos(t) * g)[:, None] + d[ls - X:ls] * (np.sin(t) * g)[:, None]), -32768, 32767).astype(np.int16)
            v = ([np.concatenate([z, c[:le], np.resize(c[ls:le], 2 * PAD)]) if le else np.concatenate([z, c, z]) for c in d.T], ls, le); self._smp[k] = v
            while sum(c.nbytes for x in self._smp.values() for c in x[0]) > self.CACHE_MB * 2 ** 20 and len(self._smp) > 1: self._smp.popitem(last=False)
            return v

    def wobble(self, i):
        """做包时拉平掉的音高起伏 → (每格几个样本, 半音数)；没有的给一格 0"""
        s = self.S[i]
        if 'at' in s: return load(s['at'][0]).wobble(s['no'])
        o, n = s['w']
        return (s['sr'] // 100, np.frombuffer(self.mm, '<i2', n // 2, self.base + o).astype(np.float32) / 1000) if n > 4 else (0, np.zeros(2, np.float32))


# ───────────────────────── 哪些乐器有包 ─────────────────────────
@lru_cache(None)
def load(name):
    p = DIR / f'{name}.pack'
    return Pack(p) if p.exists() else None


@lru_cache(None)
def packs():
    """→ {乐器名: (包名, 说明)}。说明：arts {演奏法: 包里的奏法}、main 平常用哪种、standin 替身的一句话、section 一组人用哪件乐器名 …"""
    out = {}
    for p in sorted(DIR.glob('*.pack')):
        for k, v in load(p.stem).meta['instr'].items(): out[k] = (p.stem, v)
    return out


def dressed(x):
    """乐器表里的一行 → 用录音包时的样子：是不是真的、哪些奏法有专门录音。没有包的原样返回"""
    if x is None or (n := x.name.split('_in_')[0]) not in packs(): return x
    v = packs()[n][1]; return replace(x, real=not v.get('standin'), arts=tuple(v.get('arts', ())), said=v.get('standin', ''), flaw=v.get('flaw', ''), vib=tuple(v.get('vib', ())), recorded=True, **v.get('over', {}))


# ───────────────────────────── 音色地图 ─────────────────────────────
def _at(m, p, v, k='e'):
    """地图上音高 p、力度 v 处的谱包络（k='p'：前二十几根分音各自的强弱）。力度超出最外两层时顺势外推一点（最多半层）"""
    E, ms, vs = m[k], m['m'], m['v']
    j = int(np.clip(np.searchsorted(ms, p), 1, max(1, len(ms) - 1))); u = float(np.clip((p - ms[j - 1]) / (ms[j] - ms[j - 1]), 0, 1)) if len(ms) > 1 else 0.; row = lambda i: E[i][j - 1] * (1 - u) + E[i][min(j, len(ms) - 1)] * u
    if len(E) == 1: return row(0)
    x = np.log(max(v, .02)); L = np.log(vs); i = int(np.clip(np.searchsorted(L, x), 1, len(L) - 1)); w = float(np.clip((x - L[i - 1]) / (L[i] - L[i - 1]), -.5, 1.5)); return row(i - 1) * (1 - w) + row(i) * w


def _along(x, p):
    """随音高变的数：一个数，或 [[音高, 数], …] 之间插值"""
    return float(x) if np.isscalar(x) else float(np.interp(p, [a for a, _ in x], [b for _, b in x]))


_N = 16384


@lru_cache(None)
def _body(name, db):
    """琴身：一条固定不动的、细密起伏的频率响应。手指一揉，每根分音在它的坡上来回走，明暗跟着闪——真琴的揉弦就是这样活起来的。db：起伏的标准差。
    起伏的疏密（约 30 音分）是照原录音里每根分音跟着揉弦闪多少定的"""
    r = np.random.default_rng(zlib.crc32(name.encode())); f = np.fft.rfftfreq(_N, 1 / SR); o = np.arange(0, 7, 1 / 96); w = np.array([.25, .75, 1, .75, .25]); x = np.convolve(r.normal(size=len(o) + 8), w / np.sqrt((w ** 2).sum()), 'same')[4:-4]
    return np.interp(np.log2(np.maximum(f, 1) / 180), o, x) * db * np.clip((f - 180) / 200, 0, 1) * np.clip((9500 - f) / 2500, 0, 1)


def _goal(m, p, v, g):
    """地图上这个音高、这个力度，g 这些分音各该多强（dB，响度归零）。有分音图的（拨、弹、敲：每根分音各有各的脾气，音条、钟的分音还稀稀拉拉），前二十几根照分音图"""
    T = _at(m, p, v); t = np.interp(np.log(g), np.log(GRID), T - loudness(T, p))
    if m.get('p') is not None: q = _at(m, p, v, 'p')[:len(g)]; t[:len(q)] = q
    return t


def bright(e): return 10 * np.log10((10 ** (e[4:] / 10)).sum() / (10 ** (e[:4] / 10)).sum())      # 第五根分音以上比以下响多少


def _minphase(L, taps):
    """幅度响应（dB，rfft 的格子）→ 最小相位的 FIR：没有提前量，不糊音头"""
    N = 2 * (len(L) - 1); c = np.fft.irfft(L * (np.log(10) / 20), N); c[1:N // 2] *= 2; c[N // 2 + 1:] = 0; h = np.fft.irfft(np.exp(np.fft.rfft(c)), N)[:taps]; k = taps // 4; h[-k:] *= .5 + .5 * np.cos(np.pi * np.arange(k) / k); return h.astype(np.float32)


# ───────────────────────────── 音源 ─────────────────────────────
_NIL = (0., 0., 0., 0)          # 每份录音的余数：音分、dB、亮暗 dB、1 = 校不准，弃用
_ON = np.array([0., .0005, 0., 1e6, 0., .4])


class PackSource(SFSource):
    """录音包里的一种奏法。写法、参数、连奏都和 SFSource 一样；换奏法用 using()，一组人用 many()"""

    def __init__(self, pack, spec, params, x, art=None):
        self._given, main = params, spec.get('main', 'sus'); params = {**(spec.get('params', {}) if art in (None, main) else {}), **params}      # 乐器自带的参数（慢起弦乐的慢起音）只管它平常的奏法
        _check(params); self._pack, self._spec, self.params, self.instr, self.drum = pack, spec, params, x, False
        self.art = art or main; A = self._A = pack.arts[self.art]; self.path, self.name, self.bank, self.prog, self.kind = pack.path.name, pack.name, x.bank, x.gm, A['kind']
        self.range, self.best = x.range, x.best; self.family = 'plucked' if self.kind == 'ring' and x.family == 'bowed' else x.family
        self._ids = np.array(A['ids']); S = [pack.S[i] for i in self._ids]; self._m, self._v = np.array([s.get('c', s['m']) for s in S]), np.array([s['v'] for s in S]); self._lo, self._hi = (np.array([s.get(k, d) for s in S]) for k, d in (('lo', -99), ('hi', 199)))
        self._solo = self.kind == 'held' and x.family in _SOLO and not x.section; self._L = np.log(np.array(A['layers'], float)); self._cands, self._firs, self._arts = {}, OrderedDict(), {}
        self._table, self._trim = calibrate.packed(pack.name, self.art), calibrate.taken(pack.name, self.art); g = load(packs()[spec['many']][0]) if spec.get('many') in packs() else None
        self.rev = pack.rev + calibrate.mark(pack.name) + (g.rev + calibrate.mark(g.name) if g else ''); self._tame, self._cal = A.get('tame'), 1.; self._cal = self._level(); self._body, self._vg, self.heads = None, 1.0, spec.get('heads', 1)

    def __repr__(self): return f"<sf {self.instr.name}（{self.instr.zh}）录音包={self.name} 奏法={self.art} 音域={self.range} 最佳={self.best}>"

    def using(self, art):
        """这个演奏法有专门的录音 → 那种奏法的音源；没有 → None"""
        a = self._spec.get('arts', {}).get(art)
        if a is None: return None
        if a not in self._arts: self._arts[a] = self if a == self.art else PackSource(self._pack, self._spec, self._given, self.instr, a)
        return self._arts[a]

    def many(self):
        """几个人一起奏时用的合奏录音；没有 → None"""
        k = self._spec.get('many')
        if k not in packs(): return None
        if 'many' not in self._arts: from .sampler import sf; self._arts['many'] = sf(k, **self._given)
        return self._arts['many']

    # —— 挑哪一份录音 ——
    def _who(self, key, vel):
        """这个音能用的几份录音，近的在前：力度最合的一层里，离这个音最近的一处；不足两份就把旁边一处（不超过四个半音）也算上，反复同音时轮着用"""
        l = int(np.argmin(np.abs(self._L - np.log(max(vel, 1) / 127)))); k = (key, l)
        if k not in self._cands:
            ok = (self._v == l) & (self._lo <= key) & (key <= self._hi); good = np.array([not self._trim.get(str(int(i)), _NIL)[3] for i in self._ids]); ok = ok & good if (ok & good).any() else ok
            if not ok.any(): ok = self._v == l
            d = np.where(ok, np.abs(self._m - key), 1e3); near = d.min(); one = np.flatnonzero(d <= near + .6)
            if len(one) < 2: rest = np.where(d > near + .6, d, 1e3); one = np.concatenate([one, np.flatnonzero((rest <= rest.min() + .6) & (rest <= self._A.get('borrow', 4.2)))])
            self._cands[k] = [int(self._ids[i]) for i in one]
        return self._cands[k]

    def _alternate(self, links, notes, jit, rng):
        """每个音用哪份录音：同一个音高不连着用同一份；连着拉过来的音接着用同一弓的那份。次序由种子定"""
        last, bow = {}, None
        for i, n in enumerate(notes):
            k = self._key(n); c = self._who(k, max(1, round(n.vel * 127))); u, w = rng.random(2); h = n.p.get('humanize', self.params.get('humanize', 1.0)); q = [x for x in c[:1] if 'borrow' in self._A and len(c) == 2 and x != last.get(k)] or [x for x in c if x != last.get(k)] or c; same = [x for x in q if n.tie and self._pack.S[x].get('t') == bow]
            t = (same or q)[int(u * len(same or q))] if h else c[0]; last[k], bow = t, self._pack.S[t].get('t'); links[i].update(take=t, late=float(w) if h else 0.)

    def _jitter(self, rng, h, again=False):
        a = np.clip(rng.standard_normal(4), -2, 2) * h; return a[0] * (.012 if again else .008), a[1] * ((.12 if 'borrow' in self._A else .07) if again else .04), a[2] * (.4 if again else .25), abs(a[3]) * .0006

    def render(self, note, sr=SR, rng=None):
        rng = rng if rng is not None else np.random.default_rng(0); h = note.p.get('humanize', self.params.get('humanize', 1.0)); j = self._jitter(rng, h); lk = [{}]; self._alternate(lk, [note], [j], rng); return self._render(note, sr, j, lk[0])

    render_track = SFSource._track
    _twin = lambda self, key, vel: None

    # —— 奏一个音 ——
    def _render(self, note, sr, jit, link=None):
        lk = link or {}; P = {k: v[0] for k, v in PARAMS.items()}; P.update(self.params)
        if note.p: _check(note.p); P.update(note.p)
        if not 0 <= note.vel <= 1: raise YueError(f"vel={note.vel} 应在 0..1（t={note.t:.3f}s）")
        A, key, vel = self._A, self._key(note), max(1, int(round(note.vel * 127))); i = lk['take'] if 'take' in lk else self._who(key, vel)[0]; s = self._pack.S[i]; chans, ls, le = self._pack.sample(i); rate = s['sr']
        pc = curve(note.pitch); dur, cut, cutlen = max(note.dur, .002, A.get('ring', 0)), lk.get('cut', 1e9), lk.get('cutlen', .01); tie = lk.get('tie', note.tie)
        if cut < 1e8 and 'glide_to' in lk: dur = max(note.dur, cut + cutlen)
        pt, pv = pc[:, 0], pc[:, 1] - key + P['tune'] / 100 + jit[0] - self._trim.get(str(i), _NIL)[0] / 100; gl = lk.get('glide', 0)
        if gl > 0 and 'glide_from' in lk: g = np.linspace(0, gl, 9); pt, pv = _add(pt, pv, g, (lk['glide_from'] - pc[0, 1]) * (.5 + .5 * np.cos(np.pi * g / gl)))
        if 'glide_to' in lk and lk['glide_out'] > 0: g = np.linspace(0, lk['glide_out'], 9); pt, pv = _add(pt, pv, g + cut, (lk['glide_to'] - np.interp(cut, pc[:, 0], pc[:, 1])) * (.5 - .5 * np.cos(np.pi * g / lk['glide_out'])))
        if self._table: pv = pv - P['intonation'] * calibrate.look(self._table, 'cents', key, vel) / 100
        gc, bc = (curve(x) if x is not None else _ZERO for x in (note.gain, note.bright)); rel = _along(A.get('rel', .3), key) if P['release'] is None else P['release']
        if P['release'] is None and dur + rel < 60: b = float(np.interp(dur, bc[:, 0], bc[:, 1])); bc = np.vstack([bc[bc[:, 0] < dur - .01], [[max(dur - .005, 0), b], [dur + .6 * rel, b - .45]]])      # 弓一离弦，高频先没
        ve = _ON.copy(); ve[5] = rel / .6
        if s.get('skip'): ve[1] = .012                    # 移低的录音起音跟着变慢：从起音中途切进来，淡入
        if P['attack'] is not None: ve[1] = max(P['attack'], .0005)
        if P['decay'] is not None: ve[3], ve[4] = P['decay'] / .6, -100.
        if P['sustain'] is not None: ve[4] = 20 * np.log10(max(1e-5, P['sustain'])); ve[3] = 1. if P['decay'] is None else ve[3]
        ratio = rate / sr * 2 ** ((key - s['m']) / 12); pos, fin = (P['start'] + jit[3] + s.get('skip', 0.)) * rate, lk.get('fin', .02 if tie else 0.); mode = 1 if le else 0
        if tie: free = max(0., (le - s['sp']) / rate - .4) / 3; pos = max(pos, s['sp'] + (.08 * rate if self.kind == 'ring' else lk.get('late', 0) * min(free, .5) * rate if le else 0)) + lk.get('shift', 0) * ratio * 2 ** (pv[0] / 12)      # 连过来的音从稳定处接，每次接在不同的地方
        if s.get('dk') and P['decay'] is None: ve[2], ve[3], ve[4] = max(0., (s['t0'] - pos) / (ratio * sr)), 100 / (s['dk'] * 2 ** ((key - s['m']) / 12)), -100.      # 录音放完以后接着循环，照它自己末尾的快慢继续衰减下去
        still = 1. if P['still'] is None else P['still']; hop, wb = self._pack.wobble(i) if still < 1 else (0, np.zeros(2, np.float32))
        b0 = P['bright'] + jit[1] + P['vel_to_bright'] * A.get('vb', 0.) * .45 * (note.vel - .7) - (.35 if tie and self.kind == 'ring' else 0); f0 = 440 * 2 ** ((key - 69) / 12); pivot = min(5000., max(600., 2.5 * f0)); fc, q = P['cutoff'] or 20000., (P['resonance'] or 0.) - 3.01
        amp = self._cal * 10 ** ((P['gain'] + self._even(note) + jit[2] + s['g'] + self._trim.get(str(i), _NIL)[1] + 40 * np.log10(vel / 127) * P['vel_to_gain'] * self.instr.touch) / 20); tail = min(dur + ve[5] * .87, cut + cutlen); lo = ratio * 2 ** (min(0., pv.min()) / 12)
        if s.get('dk'): tail = min(tail, ve[1] + ve[2] + .87 * ve[3])
        if not le: tail = min(tail, (len(chans[0]) - 2 * PAD - pos) / lo / sr)
        n = min(int(max(0, tail) * sr) + 2 * _B, lk.get('probe', 1 << 40)); tab = _sinc(min(len(_BANDS) - 1, int(np.searchsorted(_BANDS, ratio * 2 ** (max(0., pv.max()) / 12) * .97)))); out = np.zeros((n, 2), np.float32); m = 0; zero = np.zeros(8)
        for c, d in enumerate(chans):
            pan = 0. if len(chans) == 1 else (2 * c - 1) * min(1., P['width'] * A.get('width', 1.)); a = (pan + 1) * np.pi / 4
            m = max(m, _voice(out, amp * np.cos(a), amp * np.sin(a), d, d, ls, le, mode, float(max(0, pos)), float(ratio), tab, float(sr), float(dur), float(ve[1]) if tie else 0., ve, np.array([0., 0, 0, 1, 0, 1]), zero[:2], zero, pt, pv, gc[:, 0], gc[:, 1], bc[:, 0], bc[:, 1], float(b0),
                               pivot, float(fc), float(q), float(fin), float(cut), float(cutlen), wb * np.float32(still - 1), float(hop)))
        y = self._shape(out[:m], i, key, note.vel, key - s['m'], len(chans) == 1)
        if self._tame: c = np.float32(10 ** ((self._tame - 20 + P['gain'] + jit[2] + 40 * np.log10(vel / 88.9) * P['vel_to_gain'] * self.instr.touch) / 20)); y = y / (1 + (y / c) ** 6) ** np.float32(1 / 6)
        return y

    def _shape(self, y, i, p, v, up, mono):
        """往音色地图上靠：这份录音的谱包络（移调后）和图上该有的差多少，用一个平缓的滤波补上，响度不变"""
        M, db = self._A.get('map'), self._A.get('body', 0.)
        if M is None and not db or not len(y): return y
        q, up = round(24 * np.log2(max(v, .02))), round(up, 2); v = 2 ** (q / 24); k = (i, p, q, up)      # 先取整再算：同一格里谁先来都算出同一个滤波，结果不看先后
        if k not in self._firs:
            f = np.fft.rfftfreq(_N if db else _N // 2, 1 / SR); L = _body(self.name, db) if db else np.zeros(len(f)); h = self._pack.S[i]['p']; g = 440 * 2 ** ((p - 69) / 12) * np.arange(1, len(h) + 1); a = 10 ** ((h + _weight(g)) / 10)
            if M is not None:                # 往上的分音按包络补；前十几根分音各有各的强弱，一根根往图上靠八九成（剩下的是这份录音自己的样子）
                own = np.interp(np.log(GRID) - up * np.log(2) / 12, np.log(GRID), self._pack.S[i]['s']); T = _at(M, p, v); T = T - loudness(T, p); lg = np.log(GRID); d = np.clip(T - own + loudness(own, p), -(R := self._A.get('reach', 10)), R); n = min(len(g), 20)
                t = _goal(M, p, v, g); c = np.clip(t[:n] - h[:n] + 10 * np.log10(a.sum()), -15 if M.get('p') is None else -30, 15); w = np.interp(np.arange(1, n + 1), [12, 21], [.8 + .12 * np.clip((g[0] - 400) / 600, 0, 1), 0]) * self._A.get('pull', 1); c = c * np.clip((np.maximum(h[:n], t[:n] - t.max()) + 62) / 14, 0, 1) if M.get('p') is not None else c; L = L + np.where(f < g[n - 1], np.interp(f, g[:n], np.interp(np.log(g[:n]), lg, d) * (1 - w) + c * w), np.interp(np.log(np.maximum(f, 20)), lg, d))
                if len(g) > 6:               # 亮暗的大势锁在图上：第五根分音以上比以下响多少，照图来。重一级就亮一级，不会因为换了录音倒过来
                    L = L + np.clip(bright(t) - bright(h + np.interp(g, f, L)) + self._trim.get(str(i), _NIL)[2], -9, 9) * np.clip((f / g[0] - 4) / 1.5, 0, 1)
            L = L - 10 * np.log10((a @ 10 ** (np.interp(g, f, L) / 10)) / a.sum())      # 滤波前后一样响：按这份录音每根分音的实际强弱算
            self._firs[k] = _minphase(L, (len(L) - 1))
            while len(self._firs) > 200: self._firs.popitem(last=False)
        from scipy.signal import oaconvolve
        h = self._firs[k][:, None]; return np.repeat(oaconvolve(y[:, :1], h, axes=0)[:len(y)], 2, 1).astype(np.float32) if mono else oaconvolve(y, h, axes=0)[:len(y)].astype(np.float32)

    def _aim(self, p, v):
        """图上这个音高、这个力度该有多亮；没有图、分音太少的 → None"""
        g = 440 * 2 ** ((p - 69) / 12) * np.arange(1, 65); g = g[g < 18000]; M = self._A.get('map'); return None if M is None or len(g) < 7 else float(bright(_goal(M, p, v, g)))

    def _level(self):
        """最佳音区中部、力度 0.7 时响 -20 LUFS（与旧音色库同一条规矩，推子起点一样）。短弓按最响的 0.1 秒算：短音不因为短就垫得比长音还猛"""
        k = (self.rev, self.art, self.instr.name, len(self._trim))
        if k not in _CAL:
            from .ir import Note
            was, self._cal, self._tame = (self._cal, self._tame), 1., None      # 从没有调过的样子量起：压圆音头要先知道该多响
            a = [self._render(Note(0, 1.2, curve(float(q))), SR, (0, 0, 0, 0)) for q in (int(np.mean(self.best)) - 7, int(np.mean(self.best)) + 5)]; self._cal, self._tame = was
            v = np.mean([(calibrate.short if self.kind == 'short' else _loud)(x) for x in a]); _CAL[k] = float(10 ** ((-20 - v) / 20))
        return _CAL[k]


# 电吉他的音箱：清音录音整条送进去，几根弦一起失真，才有真的和弦里那种互相搅动。(前级先推多少 dB、什么曲线, 后级再推多少 dB, 箱体高切, 力度十倍响多少 dB, 力度的跨度留几成送进音箱)
AMPS = dict(drive=(32, 'tube', 0, 5200., 40, .5), dist=(38, 'tube', 14, 4600., 40, .8))


class Amped(PackSource):
    """清音电吉他接音箱：按键轻重先收窄（重一级主要是更脏、更亮），过了音箱再按力度把响度摆回来"""

    def __init__(self, pack, spec, params, x, art=None):
        super().__init__(pack, spec, params, x, art); self._amp = AMPS[spec['amp']]; self._after = calibrate.packed(pack.name, 'amp:' + x.name); self._out = 0.; k = (self.rev, 'amp', x.name)
        if k not in _CAL: from .ir import Note; _CAL[k] = -20 - float(np.mean([_loud(self.render(Note(0, 1.2, curve(float(q)), .7, p=dict(humanize=0)))) for q in (int(np.mean(self.best)) - 7, int(np.mean(self.best)) + 5)]))
        self._out = _CAL[k]

    def using(self, art):
        a = self._spec.get('arts', {}).get(art)
        if a is not None and a not in self._arts: self._arts[a] = Amped(self._pack, self._spec, self._given, self.instr, a)
        return None if a is None else self._arts[a]

    def _drive(self, y, sr):
        """前级削波 → 音箱：低切、中频推一把、再削、箱体把四五千赫以上收掉"""
        from .fx import SAT, SQ2, _db, _filt, _H4, _k, _shaper
        a, kind, b, top, *_ = self._amp; f = lambda x, *k: _filt(x, sr, *k); x = np.ascontiguousarray(y, np.float32); push = lambda x, g, kind: _shaper(np.ascontiguousarray(x), _db(_k(float(g), len(x), sr)), SAT[kind], .35, _H4); x = f(f(x, 'hp', 95., SQ2), 'bell', 760., .6, 5.); x = f(push(x, a, kind), 'hp', 25.)
        if b: x = f(push(f(x, 'bell', 500., .7, -4.), b, 'soft'), 'hp', 25.)
        for q in (.54, 1.31): x = f(f(x, 'lp', top, q), 'hp', 78., q)
        return f(f(f(x, 'bell', 115., 1., 2.5), 'bell', 420., .8, -3.), 'bell', 2700., 1.1, 4.5)

    def _back(self, note):
        """这个音过了音箱以后该补几 dB"""
        k = note.p.get('even', self.params.get('even', 1.)); return self._out + (calibrate.look(self._after, 'db', self._key(note), max(1, round(note.vel * 127))) if self._after and k else 0.) + (self.params.get('gain', 0.) + note.p.get('gain', 0.))

    def _soft(self, n): return replace(n, p={**n.p, 'gain': 0., 'vel_to_gain': self._amp[5] * n.p.get('vel_to_gain', self.params.get('vel_to_gain', 1.))})

    def render(self, note, sr=SR, rng=None): return (self._drive(super().render(self._soft(note), sr, rng), sr) * 10 ** (self._back(note) / 20)).astype(np.float32)

    def render_track(self, notes, sr=SR, rng=None):
        if not notes: return np.zeros((0, 2), np.float32)
        y = self._drive(self._track([self._soft(n) for n in notes], sr, rng), sr); ns = sorted(notes, key=lambda n: n.t); t, g = [0.], []
        for n in ns:                                     # 每个音的音头前 4 毫秒里，音量拨到这个音该有的位置；同时起的几个音听最重的
            b = self._back(n)
            if g and n.t - t[-1] < .03: g[-1] = b if n.vel >= was else g[-1]; was = max(was, n.vel); continue
            if g: t += [max(t[-1], n.t - .004), max(t[-1], n.t)]; g += [g[-1], b]
            else: g.append(b); t[0] = n.t
            was = n.vel
        return (y * 10 ** (np.interp(np.arange(len(y)) / sr, t, g) / 20)[:, None]).astype(np.float32)


def source(x, params):
    """乐器 x 的录音包音源；没有包 → None"""
    n = x.name.split('_in_')[0]
    if n not in packs(): return None
    p, spec = packs()[n]; return (Amped if spec.get('amp') else PackSource)(load(p), spec, params, dressed(x))


def _list():
    for p in sorted(DIR.glob('*.pack')):
        k = load(p.stem); print(f"{p.stem:<16}{p.stat().st_size / 2 ** 20:6.2f} MB　{'、'.join(k.meta['instr'])}　" + '；'.join(f"{a} {len(v['ids'])} 份 × {len(v['layers'])} 层" for a, v in k.arts.items()) + f"　{k.meta.get('credit', '')}")


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8'); _list()
