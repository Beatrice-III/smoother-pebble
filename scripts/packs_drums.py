"""鼓与打击的配方。原始录音：karoryfer.swirly-drums（Karoryfer Lecolds，CC0，全套用塑料鼓刷打的，底鼓用踏板）、VCSL（Versilian Studios，CC0）、VSCO-2-CE 的定音鼓（CC0）。

没有音高的件和有音高的乐器不是一回事：不拉平音高、不找根音；每份录音照原来的响度排成一排（每件 4–15 级力度 × 1–4 份），奏的时候按要多响去挑最近的几份轮着用（yue/drums.py）。
包里的 arts 是一件件“鼓件”，每份录音记着：nat 原来有多响（比这一件最响的低几 dB）、on 响起来要几毫秒、s 三分之一倍频程的谱。tone：打多响、谱该是什么样；eq：换成鼓槌的那几套，照旧音色库里鼓槌打的录音补的差。
"""
import re
from pathlib import Path

import numpy as np

import packlib as L
from packlib import SRC, Pack, db, kshort, once, rms, rolloff

SW, VC = SRC / 'karoryfer.swirly-drums' / 'Samples', SRC / 'VCSL'
IDIO, MEMB = VC / 'Idiophones' / 'Struck Idiophones', VC / 'Membranophones' / 'Struck Membranophones'
SWIRLY, VCSL = 'Swirly Drums（Karoryfer Lecolds），CC0', 'Versilian Community Sample Library（Versilian Studios），CC0'
REV = 1                                                                # 改了 hit / spec 就加一：缓存作废
LV = np.arange(-40, 1, 4)                                              # tone 的格子：比最响的低几 dB
G = L.GRID


def spec(y, sr, sec=.5):
    """三分之一倍频程的谱（dB），总响度归零"""
    from yue.pack import _weight
    y = y[:int(sec * sr)]; N = 1 << 16; P = sum(np.abs(np.fft.rfft(c, N)) ** 2 for c in y.T); f = np.fft.rfftfreq(N, 1 / sr); C = np.concatenate([[0], np.cumsum(P)]); a, b = (np.searchsorted(f, np.minimum(G * k, sr / 2)) for k in (2 ** (-1 / 6), 2 ** (1 / 6)))
    e = 10 * np.log10((C[b] - C[a]) + 1e-12 * P.sum() + 1e-20); return e - 10 * np.log10((10 ** ((e + _weight(G)) / 10)).sum())


def read(f, mix=None):
    """f：路径，或几支话筒 [(路径, 倍数)] 相加；mix：'mid' 两声道相加，0/1 只取一支，None 原样"""
    y = None
    for p, g in f if isinstance(f, list) else [(f, 1.)]:
        x, sr = L.read(p); x = x * np.float32(g); n = len(x) if y is None else max(len(x), len(y)); x = np.pad(x, ((0, n - len(x)), (0, 0))); y = x if y is None else np.pad(y, ((0, n - len(y)), (0, 0))) + x
    if mix == 'mid': y = y.mean(1, keepdims=True)
    elif mix is not None: y = y[:, mix:mix + 1]
    return y, sr


def hit(y, sr, hp=30, most=2., drop=55, clean=False, at=0., stretch=0.):
    """敲一下：从响起来的地方开始，到自己安静下来为止。at：从第几秒找起（一个文件里有好几下）"""
    y = y[int(at * sr):]; y = rolloff(y, sr, hp)
    if clean: y = L.denoise(y, sr, L.quiet(y, sr, float(db(rms(y, sr)).max())), .06, 3.)
    v = db(rms(y, sr, .0025, 1)); a = max(0, int(np.argmax(v > v.max() - 34)) * int(.0025 * sr) - int(.002 * sr)); y = y[a:a + int(most * sr)].copy(); v = db(rms(y, sr, .005)); pk = int(np.argmax(v)); q = np.flatnonzero(v[pk:] > v[pk] - drop); y = y[:int((pk + q[-1] + 2) * .005 * sr)]
    n = len(y); t = max(int(.3 * n), int(.02 * sr)); y[-t:] *= (.5 + .5 * np.cos(np.pi * np.arange(t) / t))[:, None].astype(np.float32); f = int(.0015 * sr); y[:f] *= np.linspace(0, 1, f, dtype=np.float32)[:, None]
    return pack(y, sr, on=float(np.argmax(v > v.max() - 7) * 5))


def pack(y, sr, ls=0, le=0, xf=0, rho=1., on=0., sp=0): return dict(y=y.astype(np.float32), sr=sr, m=60., q=0., ls=ls, le=le, xf=xf, rho=rho, sp=sp, wob=None, S=spec(y, sr), H=np.zeros(1), pow=kshort(y, sr, .1), snr=None, on=on)


def bed(y, sr, a, b, hp=60, clean=False, xf=.35):
    """一直滚着、扫着的声音：取 a 到 b 秒，慢的起伏拉平，头尾接成循环"""
    y = rolloff(y[int(a * sr):int(b * sr)], sr, hp); y = L.level(y, sr, .8, 9., .85); y, ls, le, rho, X = L.loop(y, sr, 60, xf + .02, xf, b - a - xf - .6, .5); r = pack(y, sr, ls, le, X, rho); r['S'] = spec(y[ls:le], sr, 9); return r


def swell(y, sr, hp=40, most=5., clean=False):
    """越滚越响、到顶以后自己散：记下顶在哪（sp，样本）"""
    y = rolloff(y, sr, hp); v = db(rms(y, sr, .05)); k = int((np.argmax(v) + .5) * .05 * sr); y = y[:k + int(most * sr)].copy(); t = int(.45 * most * sr); y[-t:] *= (.5 + .5 * np.cos(np.pi * np.arange(t) / t))[:, None].astype(np.float32); r = pack(y, sr, sp=k); r['S'] = spec(y[max(0, k - sr // 2):], sr, 1.); return r


def ring(r, hz):
    """hz 上下两个半音里最强的共振实际在哪"""
    if hz is None: return r
    y, sr = r['y'], r['sr']; z = y[int(.01 * sr):int(.4 * sr)].sum(1); N = 1 << 18; X = np.abs(np.fft.rfft(z * np.hanning(len(z)), N)); a, b = (int(hz * 2 ** (s / 12) * N / sr) for s in (-2, 2)); r['hz'] = (a + int(X[a:b].argmax())) * sr / N; return r


class Drums(Pack):
    """一件件鼓放进包里"""

    def piece(self, name, takes, how=hit, mix='mid', cut=None, ref=None, hz=None, st=0., tidy=0., **k):
        """takes：[(原始文件或几支话筒, 标记)]；cut：比最响的低这么多 dB 的不要；ref：另一套录音按自己的最响处对齐后再低几 dB。同一个 name 可以分几次加（几套录音）。hz：主共振该落在哪，每份各自挪过去（木块两块差一个四分之一音）；st：整套移几个半音；tidy：谱离这一件的样子最远的几成不要（鼓刷有时扫在鼓边上，主音没出来）"""
        rs = []
        for f, tag in takes:
            src = rel(f); rs.append((once(lambda: ring(how(*read(f, mix), **k), hz), 'drum', REV, how.__name__, src, mix, hz, k), src, tag))
        top = 10 * np.log10(max(r['pow'] for r, _, _ in rs)); ids = []
        if tidy:
            from yue.pack import _weight
            E = np.array([r['S'] for r, _, _ in rs]); N = np.array([10 * np.log10(r['pow']) for r, _, _ in rs]); w = np.exp(-.5 * ((N[:, None] - N[None]) / 4) ** 2); T = w @ E / w.sum(1, keepdims=True); W = 10 ** ((np.maximum(E, T) + _weight(G)) / 20); d = (np.abs(E - T) * W).sum(1) / W.sum(1); keep = d <= np.quantile(d, 1 - tidy); rs = [r for r, k_ in zip(rs, keep) if k_]
        for r, src, tag in rs:
            nat = 10 * np.log10(r['pow']) - top
            if cut is not None and nat < -cut: continue
            i = self.add(r, 0, src, tag); self.S[i].update(nat=round(float(nat + (ref or 0)), 1), on=r['on'], **({'st': round(st + (0 if hz is None else 12 * float(np.log2(hz / r['hz']))), 3)} if st or hz else {})); self.S[i].pop('m'); ids.append(i)
        A = self.arts.setdefault(name, dict(ids=[], kind=how.__name__, layers=[])); A['ids'] += ids; A['layers'] = sorted({round(self.S[i]['nat'] / 3) * 3 for i in A['ids']}); self.tone(name); return ids

    def tone(self, name, width=3.5, tilt=.09):
        """打多响、谱该是什么样：按响度平滑过去；越响越亮（分界 cut 在重心的一倍半，不过 3 kHz：分界以上比以下，响 1 dB 至少多 0.12 dB，再每高一个八度多 tilt dB），录音没录到的轻重顺着推"""
        from yue.drums import shifted
        from yue.pack import _weight
        A = self.arts[name]; S = [self.S[i] for i in A['ids']]; N = np.array([s['nat'] for s in S]); E = np.array([shifted(np.array(s['s'], float), s.get('st', 0.)) for s in S]); E = E - 10 * np.log10((10 ** ((E + _weight(G)) / 10)).sum(1))[:, None]
        w = np.exp(-.5 * ((np.clip(LV, N.min(), N.max())[:, None] - N[None]) / width) ** 2) + 1e-9; T = w @ E / w.sum(1, keepdims=True); w = 10 ** ((T.mean(0) + _weight(G)) / 10); A['cut'] = cut = round(float(np.clip(1.5 * 2 ** ((w * np.log2(G)).sum() / w.sum()), 160, 3000))); low = np.diff(10 * np.log10((10 ** ((T + _weight(G)) / 10))[:, G < cut].sum(1) + 1e-9))[:, None]; D = np.where(G < cut, np.diff(T, axis=0), np.maximum(np.diff(T, axis=0), low + np.diff(LV)[:, None] * (.12 + tilt * np.clip(np.log2(G / cut), 0, 4))))
        k = len(LV) - 1 - int(np.argmin(np.abs(LV[::-1] - np.median(N)))); T = T[k] + np.concatenate([-np.cumsum(D[:k][::-1], 0)[::-1], np.zeros((1, len(G))), np.cumsum(D[k:], 0)]); T = T - 10 * np.log10((10 ** ((T + _weight(G)) / 10)).sum(1))[:, None]; A['tone'] = T.round(1).tolist()

    def write(self):
        self.meta.setdefault('instr', {}); save(super())


def save(P):
    """写成文件。Windows 上别的进程正开着旧包时换不了名，等它用完"""
    import time
    for i in range(280):
        try: return P.write()
        except PermissionError: time.sleep(2)
    raise SystemExit("包一直被别的进程开着，写不进去")


def rel(f): return '+'.join(Path(p).relative_to(SRC).as_posix() for p, _ in f) if isinstance(f, list) else Path(f).relative_to(SRC).as_posix()


def sw(folder, stem, vl, rr=(1, 2, 3, 4), mics=None):
    """swirly 的一件：vl 力度层，rr 轮替；mics [(后缀, 倍数)]"""
    d = SW / folder; out = []
    for v in vl:
        for r in rr:
            f = [(d / f'{stem}_vl{v}_rr{r}_{m}.wav', g) for m, g in mics] if mics else d / f'{stem}_vl{v}_rr{r}.wav'
            if all(Path(p).exists() for p in ([p for p, _ in f] if mics else [f])): out.append((f, ''))
    return out


def vc(d, pat, tag=None): r = re.compile(pat); return [(f, tag or '') for f in sorted(d.glob('*.wav')) if r.fullmatch(f.stem)]


# ───────── 照旧音色库里鼓槌打的录音，把鼓刷的谱补成鼓槌的 ─────────
def stick(P, key, piece, amount=.75, most=12., tip=None, hz=None):
    """→ 要补的 dB（G 的格子）。旧音色库标准鼓组 key 号键在三级力度上的谱，减去这一件在同样力度上的谱；tip：槌尖那一声另外加，这里就不补；hz：这面鼓的主音（两边的鼓调得不一样高，先对齐主音再比）"""
    from yue.drums import shifted
    from yue.ir import SR, Note, curve
    from yue.sampler import sf
    s = sf('std_kit', drum=True); d = []
    for v in (.55, .75, .95):
        y = s.render(Note(0, 2., curve(float(key)), v), SR, np.random.default_rng(0)).sum(1, keepdims=True)
        st = 0.
        if hz: X = np.abs(np.fft.rfft(y[2400:26400, 0] * np.hanning(24000), 1 << 18)); a, b = (int(q * (1 << 18) / SR) for q in (45, 260)); st = 12 * float(np.log2(hz / ((a + int(X[a:b].argmax())) * SR / (1 << 18))))
        if tip: y = lowside(y, SR, tip)
        d.append(shifted(spec(y, SR), st) - np.array([np.interp(40 * np.log10(v), LV, c) for c in np.array(P.arts[piece]['tone']).T]))
    d = np.clip(np.mean(d, 0), -30, 30); k = np.exp(-.5 * ((np.arange(-6, 7)) / 1.6) ** 2); d = np.convolve(np.pad(d, 6, 'edge'), k / k.sum(), 'valid'); return np.clip(d * amount, -most, most).round(1).tolist()


def lowside(y, sr, hz):
    from scipy.signal import butter, sosfiltfilt
    return sosfiltfilt(butter(2, hz, 'low', fs=sr, output='sos'), y, axis=0)


def tips(P, name, key, hz=650, sec=.035):
    """鼓槌碰鼓皮的那一声：旧音色库里鼓槌打的嗵鼓，头 35 毫秒、650 Hz 以上。响度记成“整个鼓响 0 dB 时它响几 dB”"""
    from scipy.signal import butter, sosfiltfilt
    from yue.ir import SR, Note, curve
    from yue.sampler import sf
    s = sf('std_kit', drum=True); ids = []
    for v in (.36, .5, .66, .76, .86, .97):
        y = s.render(Note(0, 2., curve(float(key)), v, p={'humanize': 0}), SR, np.random.default_rng(0)).sum(1, keepdims=True); full = 10 * np.log10(kshort(y, SR, .3)); z = sosfiltfilt(butter(4, hz, 'high', fs=SR, output='sos'), np.pad(y, ((480, 0), (0, 0))), axis=0)[480:480 + int(sec * SR)].astype(np.float32); t = int(.7 * len(z)); z[-t:] *= (.5 + .5 * np.cos(np.pi * np.arange(t) / t))[:, None]
        r = pack(z, SR); x = 10 * np.log10(kshort(z, SR, .3)) - full; i = P.add(r, 0, f'GeneralUser-GS/std_kit/{key}/{v}'); P.S[i].update(nat=round(40 * np.log10(v), 1), on=0., off=round(float(x), 1)); P.S[i].pop('m'); ids.append(i)
    P.arts[name] = dict(ids=ids, kind='tip', layers=list(range(6))); P.tone(name)


_TABLA = dict(na=((1, 2.0, 3.01, 4.02, 5.04, 6.1), (.4, 1, .95, .65, .5, .3), (.22, .9, 1, .5, .4, .2), .55), tin=((1, 2.0, 3.01, 4.02, 5.04), (1, .9, .55, .35, .25), (.75, 1, .3, .12, .05), .22))      # 分音是主音的几倍、各自几秒落 60 dB、多强；手碰皮那一声占多少


def tuned(y, sr, tone, hz=294., loose=1.35):
    """塔布拉没有录音：拿真的手敲（邦戈捂着打、达布卡 Tek）头 30 毫秒，去激励一组按塔布拉分音调好的共鸣。哪根分音吃到多少劲由那一下真的敲击决定，所以每一下都不同"""
    q, t60, amp, hand = _TABLA[tone]; z = hit(y, sr, hp=250, most=.5)['y'].astype(float)[:, 0]; a = z[:int(.03 * sr)].copy(); a[-int(.012 * sr):] *= np.linspace(1, 0, int(.012 * sr)); n = int(1.3 * max(t60) * sr); t = np.arange(n) / sr; X = np.abs(np.fft.rfft(a, 1 << 16)); f = np.fft.rfftfreq(1 << 16, 1 / sr); out = np.zeros(n + len(a) - 1); near = [X[(f > hz * r * .9) & (f < hz * r * 1.1)].mean() for r in q]; mid = np.exp(np.mean(np.log(near)))
    from scipy.signal import fftconvolve
    for r, d, g, x in zip(q, t60, amp, near):
        m = fftconvolve(a, np.sin(2 * np.pi * hz * r * t) * np.exp(-6.9 * t / d)); out += m / (np.sqrt((m[:int(.1 * sr)] ** 2).mean()) + 1e-12) * g * float(np.clip(x / mid, 1 / loose, loose))
    out *= np.sqrt((a ** 2).mean()) / (np.sqrt((out[:int(.03 * sr)] ** 2).mean()) + 1e-12); out[:len(a)] += a * hand * 1.4; return hit(out[:, None].astype(np.float32), sr, hp=120, most=1.4)


def old(P, name, key, most=1.):
    """旧音色库里真录过、别处没有的件（鼓边、康加拍击）：每个力度层取一下，收进包里，和别的件一样轮着用、一样进屋子"""
    from yue.ir import SR, Note, curve
    from yue.sampler import sf
    s = sf('std_kit', drum=True); R = [r for r in s._regions if r[0] <= key <= r[1]]; e = sorted({r[2] for r in R} | {r[3] + 1 for r in R}); ids = []; top = None
    for a, b in list(zip(e, e[1:]))[::-1]:
        v = min(1., np.sqrt(max(a, 30) * (b - 1)) / 127) if len(e) > 2 else .8; r = hit(s.render(Note(0, 2., curve(float(key)), v, p={'humanize': 0}), SR, np.random.default_rng(0)).sum(1, keepdims=True).astype(np.float32), SR, most=most); i = P.add(r, 0, f'GeneralUser-GS/std_kit/{key}/{v:.2f}'); P.S[i].update(nat=round(40 * np.log10(v), 1), on=r['on']); P.S[i].pop('m'); ids.append(i)
    P.arts[name] = dict(ids=ids, kind='old', layers=list(range(len(ids)))); P.tone(name)


# ───────── 三个包 ─────────
def drums():
    P = Drums('drums', credit=SWIRLY + '；嗵鼓的槌尖声、鼓边取自 GeneralUser GS'); top_btm = [('top', 1.), ('btm', .9)]
    P.piece('kick', sw('marching_kick', 'marching_kick', range(4, 23), mics=[('beater', 1.), ('reso', .8)]), hp=26, most=.8, cut=26)
    P.piece('kickbuzz', sw('kick_buzz', 'buzz_kick_with_snare_buzz', (3, 5, 6, 7, 8, 9, 10)), hp=90, most=.5)
    P.piece('snare', sw('snare_main', 'snare_hit', range(2, 13), mics=top_btm), hp=70, most=1.1)
    P.piece('edge', sw('snare_edge', 'snare_edge', range(3, 11), mics=top_btm), hp=70, most=1.4)
    P.piece('dig', sw('snare_dig', 'snare_dig', range(2, 11), mics=top_btm), hp=70, most=.7)
    for n, a, z, e in (('stir', (1, 2, 3), .6, 5.6),): P.piece(n, [([(SW / 'snare_stir' / f'stir_dl{d}_rr{r}.wav', .6), (SW / 'snare_stir' / f'stir_dl{d}_skin_rr{r}.wav', 1.)], f'{d}') for d in a for r in (1, 2, 3, 4)], bed, a=z, b=e, hp=180)
    for n, f in (('tom1', 'tom_mhi'), ('tom2', 'tom_xmed'), ('tom3', 'tom_mlow'), ('floor', 'tom_floor')): P.piece(n, sw(f, f, range(2, 13)), hp=40, most=1.6, cut=26, tidy=.35)
    for n, k in (('tom1', 50), ('tom2', 47), ('tom3', 45), ('floor', 41)): tips(P, n + '.tip', k)
    old(P, 'rim', 37, .5)
    P.meta['eq'] = dict(kick=stick(P, 36, 'kick', .6, 8), snare=stick(P, 38, 'snare', .5, 7), edge=stick(P, 40, 'edge', .5, 7), **{n: stick(P, k, n, 1., 24, 650, f) for n, k, f in (('tom1', 50, 151), ('tom2', 47, 120), ('tom3', 45, 96), ('floor', 41, 67))}); P.write()


def cymbals():
    P = Drums('cymbals', credit=SWIRLY + '；镲帽、鼓槌打的那一声、悬挂镲、锣 ' + VCSL); C, two = IDIO / 'Suspended Cymbal 1', (1, 2, 3)
    P.piece('hat', sw('hat_closed', 'hh_closed', range(3, 13)), hp=150, most=.7)
    P.piece('tight', sw('hat_tight', 'hh_tight', range(5, 16), two), hp=150, most=.6)
    P.piece('half', sw('hat_half', 'hh_half', range(3, 10), two), hp=150, most=2.6)
    P.piece('open', sw('hat_open', 'hh_open', (4, 6, 8, 10, 12, 13, 14), two), hp=150, most=3.)
    P.piece('foot', sw('hat_foot', 'hh_foot', range(1, 10), two), hp=120, most=.6)
    P.piece('splashfoot', sw('hat_footsplash', 'hh_footsplash', (2, 4, 6, 7), two), hp=150, most=1.8)
    P.piece('ride', sw('ride', 'ride', (2, 4, 6, 8, 10, 11, 12, 13, 14, 15), two), hp=180, most=4.)
    P.piece('ping', vc(C, r'susCymb1_hit_stick_.*'), mix=0, hp=200, most=5., clean=True)
    P.piece('bell', vc(C, r'susCymb1_hit_bell_.*'), mix=0, hp=200, most=4., clean=True)
    P.piece('crash', sw('crash', 'crash', (3, 5, 7, 8, 9, 10, 11, 12), two), hp=150, most=4.)
    P.piece('splash', sw('splash', 'splash', (3, 5, 7, 9, 10, 11, 12), two), hp=200, most=2.4)
    P.piece('china', sw('china', 'china', (4, 6, 8, 10, 11, 12), two), hp=150, most=4.)
    P.piece('mallet', vc(C, r'susCymb1_hit_(pp1|mp1|f1|fff1)'), mix=None, hp=40, most=8., clean=True)
    P.piece('swell', vc(C, r'susCymb1_cresc_.*'), swell, mix=None, most=6.)
    P.piece('cymroll', [(C / f'susCymb1_roll_{n}_nloop.wav', '') for n in ('mp1', 'f1', 'ff2')], bed, mix=None, a=2., b=9., hp=40)
    P.piece('gong', vc(IDIO / 'Gong 1', r'gong_(p|mf|f|fff)'), mix=None, hp=30, most=13., clean=True)
    P.meta['eq'] = dict(hat=stick(P, 42, 'hat', .6, 9), half=stick(P, 46, 'half', .5, 7), open=stick(P, 46, 'open', .5, 7), foot=stick(P, 44, 'foot', .4, 6), ride=stick(P, 51, 'ride', .3, 5), ping=stick(P, 51, 'ping', .5, 7), bell=stick(P, 53, 'bell', .4, 6), crash=stick(P, 49, 'crash', .6, 8), splash=stick(P, 55, 'splash', .5, 7), china=stick(P, 52, 'china', .5, 7)); P.write()


def percussion():
    P = Drums('percussion', credit=VCSL + '；康加拍击取自 GeneralUser GS'); I, M = IDIO, MEMB; old(P, 'conga.slap', 62, .5)
    for n, f in (('conga', r'Conga_HitN_.*'), ('conga.bass', r'Conga_HitFM_.*'), ('quinto', r'Quinto_HitN_.*')): P.piece(n, vc(M / 'Conga', f), hp=45, most=1.2)
    for n, f in (('bongo_hi', r'BongoH_Hit1_.*'), ('bongo_hi.mute', r'BongoH_HitMuted1_.*'), ('bongo_lo', r'BongoL_Hit1_.*'), ('bongo_lo.mute', r'BongoL_HitMuted2_.*')): P.piece(n, vc(M / 'Bongos', f), mix=0, hp=110, most=.8)
    for n, k in (('dum', 1), ('tek', 2), ('ka', 3), ('soft', 4)): P.piece(n, vc(M / 'Darbuka', rf'Darbuka_{k}_hit_.*'), mix='mid' if k == 1 else 0, hp=60, most=1.1)
    for n, f in (('frame_hi', r'HDrumS_Hit_.*'), ('frame_lo.mute', r'HDrumL_HitMuted_.*'), ('frame_hi.mute', r'HDrumS_HitMuted_.*')): P.piece(n, vc(M / 'Frame Drum', f), mix=0, hp=40, most=2.2)
    P.piece('frame_lo', vc(M / 'Frame Drum', r'HDrumL_Hit_.*'), mix=0, hz=84, hp=40, most=2.2)
    A = vc(M / 'Bongos', r'BongoH_HitMuted1_.*'), vc(M / 'Darbuka', r'Darbuka_2_hit_.*')
    for n in ('na', 'tin'):
        for a, r in zip(A, (0, -1.)): P.piece('tabla.' + n, a, tuned, mix=0, ref=r, tone=n, loose=1.35)
    P.piece('grancassa', vc(M / 'Bass Drum 1', r'BDrumNew_hit_.*'), hp=24, most=3.5, drop=60)
    P.piece('cajon', vc(I / 'Cajon', r'Cajon_hit3_.*'), hp=35, most=.9); P.piece('cajon', vc(I / 'Cajon', r'Cajon_hit2_.*'), ref=-2., hp=35, most=.9); P.piece('cajon.slap', vc(I / 'Cajon', r'Cajon_hit1_.*'), hp=60, most=.8)
    P.piece('clap', vc(I / 'Claps', r'Clap_rr\d'), mix=None, hp=200, most=.6); P.piece('clave', vc(I / 'Claves', r'Claves2_Hit_.*'), mix=0, hp=500, most=.7)
    P.piece('clave', vc(I / 'Claves', r'Claves1_Hit_.*'), st=2.8, mix=0, hp=500, most=.7)
    P.piece('wood', vc(I / 'Woodblock', r'wood_click_.*'), hz=1378, mix=0, hp=300, most=.6); W = I / 'Cowbells'
    P.piece('bell_hi', vc(W, r'Cowbell1_Normal_.*'), mix=0, hp=250, most=.9); P.piece('bell_mid', vc(W, r'Cowbell1_Hit_.*'), mix=0, hp=250, most=.9); P.piece('bell_lo', vc(W, r'Cowbell2_Normal_.*'), mix=0, hp=200, most=.9); P.piece('bell_lo', vc(W, r'Cowbell2_Double_.*'), ref=-1., mix=0, hp=200, most=.9); P.piece('bell.mute', vc(W, r'Cowbell1_Muted_.*'), mix=0, hp=250, most=.7)
    A = I / 'Agogo Bells'; P.piece('agogo_hi', vc(A, r'Agogo_High_.*'), mix=0, hp=400, most=1.); P.piece('agogo_lo', vc(A, r'Agogo_Low_.*'), mix=0, hp=300, most=1.8); P.piece('agogo_mid', vc(A / 'Legacy', r'agogoBell2_.*'), mix=0, hp=300, most=1.1, clean=True)
    P.piece('cabasa', vc(I / 'Cabasa', r'Cabasa1_Rub_.*'), mix=0, hp=700, most=.6); P.piece('cabasa.hit', vc(I / 'Cabasa', r'Cabasa1_Hit_.*'), mix=0, hp=700, most=.5)
    S = I / 'Shaker, Small'; H = [(f, t) for t in ('Down', 'Up') for f, _ in vc(S, rf'Mid_Shaker(HighFaster|LowFaster)_{t}_.*')]; P.piece('shaker', H, mix=0, hp=900, most=.3); P.piece('shaker.roll', [(S / f'Mid_Shaker_Roll_Fast_rr{r}.wav', '') for r in (2,)], bed, mix=0, a=.9, b=2.9, hp=900, xf=.14)
    B = I / 'Shaker, Large'; P.piece('maracas', [(f, 'Down') for f, _ in vc(B, r'LShaker_(Hit|Shake1D)_.*')] + [(f, 'Up') for f, _ in vc(B, r'LShaker_Shake1U_.*')], mix=0, hp=700, most=.6)
    T = I / 'Tambourine 1'; P.piece('tambourine', vc(T, r'Tamb1_Hit_.*'), mix=0, hp=600, most=.9); P.piece('tambourine', vc(T, r'Tamb1_Shake_.*'), ref=-9., mix=0, hp=600, most=.8); P.piece('tambourine.roll', [(T / f'Tamb1_Roll_v{v}_rr1_Mid.wav', '') for v in (2, 3)], bed, mix=0, a=.3, b=6.3, hp=600)
    T = I / 'Triangles'; P.piece('triangle', vc(T, r'Triangle3_Hit_.*'), mix=0, hp=700, most=6.); P.piece('triangle.mute', vc(T, r'Triangle3_HitM_.*'), mix=0, hp=700, most=.8); P.piece('triangle.dead', vc(T, r'Triangle3_HitFM_.*'), mix=0, hp=700, most=.5); P.piece('triangle.roll', vc(T, r'Triangle3_Roll_.*'), bed, mix=0, a=1., b=7.5, hp=700)
    P.piece('zill', vc(I / 'Finger Cymbals', r'Fing_Cymb'), hp=1200, most=3.5, clean=True)
    P.piece('slit_hi', vc(I / 'Slit Drum', r'LogDrumHi_.*'), hp=70, most=1.2); P.piece('slit_lo', vc(I / 'Slit Drum', r'LogDrumLo_.*'), hp=70, most=1.); P.write()


_DRUM = {1: 41.47, 2: 46.8, 3: 49.5, 4: 52.4, 5: 54.6}               # 五面定音鼓各自定在哪个音（实测，主音是 (1,1) 那个模；它上面的 1.5、2 倍往往更响，别认错）


def rolling(y, sr, near, a=.6, b=9., hp=50):
    """定音鼓滚奏：从头几下真的滚起，中间接成循环。主音照频谱在 near 附近最高的峰定"""
    from packring import tallest
    y = rolloff(y, sr, hp); v = db(rms(y, sr)); s = max(0, int(np.argmax(v > np.percentile(v, 70) - 12) * .005 * sr) - int(.004 * sr)); y = L.level(y[s:s + int(b * sr)].copy(), sr, .6, 10., .85); f = int(.003 * sr); y[:f] *= np.linspace(0, 1, f, dtype=np.float32)[:, None]
    m = np.median([tallest(y[int(t * sr):], sr, near, 1.) for t in (.5, 1.5, 3., 4.5, 6.)]); y, ls, le, rho, X = L.loop(y, sr, m, 1.6, .5, b - 2.4, 4.); st = y[ls:le]; return dict(y=y, sr=sr, m=float(m), q=0., ls=ls, le=le, xf=X, rho=rho, sp=int(.3 * sr), wob=None, S=L.envelope(st, sr, m), H=L.harm(st, sr, m), pow=kshort(y[:int(2 * sr)], sr, .4), snr=None)


def timpani():
    """VSCO 2 的五面鼓。软槌敲，三级力度各两份；滚奏两级。只取左边那支话筒：第四面两支相位相反，不能相加"""
    from packring import tone
    from packs_keys import shape
    P = Pack('timpani', credit='VSCO 2 Community Edition（Versilian Studios），CC0', instr=dict(timpani=dict(main='sus', arts=dict(roll='roll'), flaw='五面鼓录在 F2 到 F#3 之间，E2 以下、G3 以上是移过去的'))); D = SRC / 'VSCO-2-CE' / 'Percussion' / 'Timpani'; ids, rolls = [], []
    for f in sorted(D.glob('*.wav')):
        d, v = re.fullmatch(r'Timpani(\d)_Hit_v(\d)_rr\d_Sum', f.stem).groups()
        if (d, v) == ('5', '1'): continue                              # 太轻，底噪盖过了主音
        ids.append(tone(P, f, rel(f), _DRUM[int(d)], {'1': 0, '3': 1, '4': 2}[v], ch=0, hp=45, H=1, most=5.))
    for f in sorted((D / 'Rolls').glob('*.wav')):
        d, v = re.fullmatch(r'Timpani(\d)_Roll_v(\d)_rr1_Sum', f.stem).groups()
        if (d, v) == ('5', '3'): continue                              # 主音散成几个峰，定不准
        near = _DRUM[int(d)] + .3; rolls.append(P.add(once(lambda: rolling(*L.read(f, 0), near), 'rolling', REV, rel(f)), 0 if v == '3' else 1, rel(f)))
    P.art('sus', ids, 'ring', (.32, .62, .9), rel=1.1, ring=.6, vb=.35); P.art('roll', rolls, 'held', (.5, .85), rel=1.1, vb=.4); shape(P, 'sus', 'roll'); save(P)


PACKS = dict(drums=drums, cymbals=cymbals, percussion=percussion, timpani=timpani)
