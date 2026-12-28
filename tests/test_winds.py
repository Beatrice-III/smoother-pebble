"""管乐录音包的保证（准、齐、换层换音不跳，见 test_packs.py；这里查管乐自己的事）：不揉就真的不揉；揉起来强弱、明暗、音高一起动，深浅照真人的录音；弱音器切到各自的录音，短吐也不例外；
铜管越响越亮；分音之间有真的气息和噪声、又不脏；替身说得清楚。python tests/test_winds.py [乐器名 …]"""
import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
import numpy as np
from scipy.signal import butter, sosfiltfilt
from yue import *
from yue import render as R
from yue.instruments import INSTR
from yue.ir import SR, Note, curve
from yue.pack import dressed, packs
from yue.sampler import _track_pitch

REAL = 'flute piccolo oboe clarinet bassoon french_horn trumpet muted_trumpet trombone tuba soprano_sax alto_sax tenor_sax baritone_sax recorder harmonica'.split()
ALIKE = 'english_horn alto_flute bass_flute bass_clarinet eb_clarinet contrabassoon flugelhorn cornet bass_trombone euphonium xindi bansuri xiao dizi bangdi ryuteki suling hulusi'.split()
BP = butter(2, [3, 9], 'band', fs=100, output='sos')


def sway(x, m):
    """3–9 Hz 的摆动 → (音高单侧几音分, 响度单侧几 dB)"""
    y = x.sum(1).astype(float); w = SR // 100; L = 20 * np.log10(np.sqrt((y[:len(y) // w * w].reshape(-1, w) ** 2).mean(1)) + 1e-9); f0 = 440 * 2 ** ((m - 69) / 12)
    hop, t = _track_pitch((y * 32767 / np.abs(y).max()).astype(np.float32), SR, f0, 0, 0); t = np.interp(np.arange(0, len(y) / SR, .01), np.arange(len(t)) * hop / SR, t) * 100; return tuple(float(np.std(sosfiltfilt(BP, u)[20:-20]) * 2 ** .5) for u in (t, L))


def partials(x, m, k=24):
    """→ (前 k 根分音各多强 dB, 分音之间的噪声比分音 dB)"""
    y = x.sum(1); N = 1 << 18; P = np.abs(np.fft.rfft(y * np.blackman(len(y)), N)) ** 2; f0 = 440 * 2 ** ((m - 69) / 12); f = np.fft.rfftfreq(N, 1 / SR); h = f / f0; d = np.abs(h - np.round(h)); w = max(.15, 25 / f0); on = (d < w) & (h > .5); off = (d > .3) & (f > 60) & (f < 14000)
    return np.array([10 * np.log10(P[(h > j - w) & (h < j + w)].sum() + 1e-20) for j in range(1, k + 1) if j * f0 < 16000]), 10 * np.log10(P[off].sum() / .4 / P[on].sum())


def phrase(name, text, at, level='mf', **k):
    s = Song('t', idiom='classical', key='C', form='A:4', tempo=60, level=level); t = s.track('a', sf(name, **k), 'lead', at=at, dry=True).play('A', text); return R.dry(s, t, R.performed(s, t)[1], 0, int(6 * SR)), R.performed(s, t)[1]


def one(n):
    bad = []; x = INSTR[n]; d = dressed(x); s = sf(n)
    if n not in packs(): return [f"{n}：没有录音包"], {}
    if (n in REAL) == bool(d.standin): bad.append(f"{n}：是不是替身说得不对（{d.standin!r}）")
    m = int((x.best_lo + x.best_hi) // 2); m -= (m - 60) % 12 if (m - 60) % 12 < 6 else (m - 60) % 12 - 12; at = f'C{m // 12 - 1}'; seg = lambda a: a[int(1. * SR):int(3.6 * SR)]
    (a, _), (b, _) = (phrase(n, f'1{q} - - - | . . . . | . . . . | . . . .', at) for q in ('{vib}', '{novib}')) if x.vibrato else ((None, None), phrase(n, '1 - - - | . . . . | . . . . | . . . .', at))
    p0, l0 = sway(seg(b), m); info = dict(直音=f'{p0:.1f}c {l0:.1f}dB'); H, nz = partials(seg(b), m); info['噪声'] = round(nz)
    if p0 > 2.5 or l0 > 1.5: bad.append(f"{n}：写了不揉，还有 {p0:.1f} 音分、{l0:.1f} dB 的摆动")
    if x.vibrato:
        w = d.vib; p1, l1 = sway(seg(a), m); info['揉'] = f'{p1:.0f}c {l1:.1f}dB'
        if not .6 * 1.5 * w[1] < p1 < 1.5 * 1.5 * w[1]: bad.append(f"{n}：{{vib}} 音高摆 {p1:.0f} 音分，照真人的 1.5 倍该是 {1.5 * w[1]:.0f} 上下")
        if not .5 * 1.5 * w[2] < l1 < 1.7 * 1.5 * w[2] + .5: bad.append(f"{n}：{{vib}} 响度摆 {l1:.1f} dB，该是 {1.5 * w[2]:.1f} 上下")
    if not -55 < nz < -20: bad.append(f"{n}：分音之间的噪声 {nz:.0f} dB（真录音该在 -20 到 -55：再低就是死循环的电子声，再高就脏）")
    if x.family == 'brass':
        q = [partials(s.render(Note(0, 1.6, curve(float(m)), v, p={'humanize': 0}))[int(.3 * SR):], m)[0] for v in (.26, .62, .87)]; c = [float((10 ** (h / 10) * np.arange(1, len(h) + 1)).sum() / (10 ** (h / 10)).sum()) for h in q]; info['重心'] = np.round(c, 2).tolist()
        if not c[0] < c[1] < c[2] or c[2] < 1.15 * c[0]: bad.append(f"{n}：pp、mf、ff 的频谱重心（第几根分音）{np.round(c, 2)}，该一级比一级高")
    return bad, info


def mutes():
    """弱音器各用各的录音；短吐加了弱音器，不会跑回不加弱音器的短吐录音"""
    bad = []
    for n, q, want in (('trumpet', '{mute}', 'straight'), ('trumpet', '{mute harmon}', 'harmon'), ('trumpet', '{stacc}{mute}', 'straight'), ('trumpet', '{stacc}', 'stac'), ('trumpet', '{mute cup}', 'sus'), ('muted_trumpet', '', 'straight'), ('muted_trumpet', '{mute harmon}', 'harmon'), ('french_horn', '{mute}', 'mute'), ('french_horn', '{mute stopped}', 'sus'), ('flute', '{stacc}', 'stac'), ('oboe', '', 'sus')):
        y, ns = phrase(n, f'1{q} 1{q} - - | . . . . | . . . . | . . . .', 'C5' if n != 'french_horn' else 'C4'); s = sf(n); src = R.swap(s, getattr(ns[0], 'art', None), {})
        if src.art != want: bad.append(f"{n} {q}：用的是 {src.art} 的录音，该用 {want}")
        if not np.abs(y).max() > 1e-3: bad.append(f"{n} {q}：没有声音")
    return bad


def run(names=()):
    bad = [] if names else mutes()
    for n in names or REAL + ALIKE: b, i = one(n); bad += b; print(n, i, flush=True)
    print('\n'.join(bad) or '全部通过'); print(f"{len(bad)} 处不对"); return len(bad)


def test_winds(): assert run() == 0, "看上面打印的各行"


if __name__ == '__main__': sys.exit(run(sys.argv[1:]) > 0)
