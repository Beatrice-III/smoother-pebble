"""录音包的保证，逐条量波形：每份录音都准、都响得及时；换录音、换力度层听不出接缝；循环没有咔嗒；反复同音不重样；该换录音的记号真的换了。
python tests/test_packs.py [乐器名 …]"""
import sys, warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
import numpy as np
from yue import *
from yue import calibrate as C, render as R
from yue.instruments import INSTR
from yue.ir import SR, Note, curve
from yue.pack import packs
from yue.sampler import _loud

CENTS, ONSET, LOUD, SEAM, CLICK = 8, 80, 3.5, (8.0, 5.5), 1.6        # 音分；毫秒；同层各份录音响度差 dB；换录音、换力度层的地方各分音强弱差多少 dB（旧音色库换录音处最多差 8.5）；循环接缝处的谱变化比平常最大的那 5% 大几倍


def one(s, i, m, v, sec): return s._render(Note(0, sec, curve(float(m)), v), SR, (0, 0, 0, 0), {'take': int(i)})


def env(x, m):
    """每根分音有多强（两声道能量相加，dB，去掉总响度），到 10 kHz 为止"""
    f0 = 440 * 2 ** ((m - 69) / 12); N = 1 << 17; P = (np.abs(np.fft.rfft(x * np.hanning(len(x))[:, None], N, axis=0)) ** 2).sum(1); c = np.concatenate([[0], np.cumsum(P)]); k = np.arange(1, int(10000 / f0 + 1.5)); e = c[((k + .4) * f0 / SR * N).astype(int)] - c[((k - .4) * f0 / SR * N).astype(int)]
    return np.maximum(10 * np.log10(e / P.sum() + 1e-20), -60)


def gap(p, q): n = min(len(p), len(q)); p, q = p[:n], q[:n]; return float(np.median(np.abs(p - q)[np.maximum(p, q) > -45]))


def loop_click(x, q, m, sec):
    """循环接缝处 10 毫秒之间的谱变化，比平常最大的那 5% 大几倍"""
    H = 480; r = 2 ** ((q['m'] - m) / 12) / q['sr']; W = np.hanning(2048); n = (len(x) - 2048) // H; Z = np.abs(np.fft.rfft(np.stack([x[j * H:j * H + 2048] * W for j in range(n)]), axis=1)); D = 20 * np.log10(Z[2:] + Z.max() * 1e-4) - 20 * np.log10(Z[:-2] + Z.max() * 1e-4)
    fl = np.sqrt((D ** 2).mean(1)); end = int(sec * SR / H) - 6; at = [int((q['le'] + (q['le'] - q['ls']) * t) * r * SR / H) - 2 for t in range(4)]; near = [fl[a - 3:a + 4].max() for a in at if a + 4 < end]
    return max(near) / np.percentile(fl[20:end], 95) if near else 0.


def recordings(s, tag):
    """这种奏法的每一份录音，在自己的音上奏一遍"""
    bad, P, held = [], s._pack, s.kind == 'held'; sec = 6.0 if held else 1.2
    def ringing(q, m, v, i): t = (2 * q['le'] - q['ls']) / q['sr'] * 2 ** ((q['m'] - m) / 12) + .4; return loop_click(one(s, i, m, v, t).sum(1).astype(float), q, m, t)      # 自己衰减的长音：循环也不许有咔嗒
    def f(i):
        q = P.S[i]; m, v = round(q.get('c', q['m'])), float(s._A['layers'][q['v']])
        if not s.range[0] - 3 <= m <= s.range[1] + 3: return None
        y = one(s, i, m, v, sec); x = y.sum(1).astype(float); on = C.rise(y, held)
        c = C.off_pitch(C.body(y), m, C.ruler(s, s.family)); return q, m, v, on, (_loud(y) if s.kind != 'short' else C.short(y)) - 40 * np.log10(v / .7), c, loop_click(x, q, m, sec) if held else ringing(q, m, v, i) if q.get('dk') else 0.
    with ThreadPoolExecutor(4) as ex: rows = [r for r in ex.map(f, (i for i in sorted(set(map(int, s._ids))) if not s._trim.get(str(i), (0, 0, 0, 0))[3])) if r]
    L = np.array([r[4] for r in rows]); lay = np.array([r[2] for r in rows]); L = L - np.array([np.median(L[lay == v]) for v in lay])      # 和同一力度层的别份比；层与层之间差多少归力度那几条管
    for (q, m, v, on, _, c, k), d in zip(rows, L):
        n = f"{tag} {q['src'].split('/')[-1]}"
        if c is not None and abs(c) > CENTS: bad.append(f"{n}：音高偏 {c:+.0f} 音分")
        if on > ONSET: bad.append(f"{n}：{on} 毫秒后才响到离稳定音量 6 dB 以内")
        if abs(d) > LOUD: bad.append(f"{n}：比同一力度层的别份录音响 {d:+.1f} dB")
        if k > CLICK: bad.append(f"{n}：循环接缝处谱变化是平常的 {k:.1f} 倍")
    c = [abs(r[5]) for r in rows if r[5] is not None]; return bad, dict(份=len(rows), 音分=round(max(c, default=0), 1), 起音=max(r[3] for r in rows), 响度差=round(float(np.abs(L).max()), 1), 接缝=round(max(r[6] for r in rows), 2))


def seams(s, tag):
    """相邻两个半音之间换了录音的地方，各分音跳得比不换录音的地方多多少；同一个音换力度层的地方跳多少"""
    lo, hi = s.range; sec = (2.4 if s.art == 'trem' else .9) if s.kind == 'held' else .35; a, b = (int(x * SR) for x in ((.3, sec) if s.kind == 'held' else (0, .35)));      # 震音一弓一弓地跳，要多听几弓再平均
    play = lambda i, m, v: env(one(s, i, m, v, sec)[a:b], m); dk, ds, dl, bad = [], [], [], []
    who = [s._who(m, 79)[0] for m in range(lo, hi + 1)]; E = [play(i, m, .62) for m, i in enumerate(who, lo)]
    for m, x, y, p, q in zip(range(lo, hi), who, who[1:], E, E[1:]): (dk if x != y else ds).append((gap(p, q), m))
    for m in range(lo + 2, hi, 5):
        for v in np.exp((s._L[1:] + s._L[:-1]) / 2): p, q = (play(s._who(m, max(1, round(u * 127)))[0], m, float(u)) for u in (v - .008, v + .008)); dl.append((gap(p, q), m))
    best = lambda d: [v for v, m in d if s.best[0] <= m <= s.best[1]] or [0.]; same = float(np.median(best(ds)))
    bad += [f"{tag} {m} 号键：相邻半音换录音，各分音跳 {v:.1f} dB（不换录音的地方中位 {same:.1f}）" for v, m in dk if v > SEAM[0] and s.best[0] <= m <= s.best[1]] + [f"{tag} {m} 号键：换力度层，各分音跳 {v:.1f} dB" for v, m in dl if v > SEAM[1] and s.best[0] <= m <= s.best[1]]
    return bad, dict(不换=round(same, 1), 换音=f"{np.median(best(dk)):.1f}/{max(best(dk)):.1f}", 换层=round(max(best(dl)), 1))


def behaviour(x):
    """反复同音不重样；同种子逐样本相同；弱到强又响又亮；记号切过去；几个人就用合奏录音"""
    bad = []; s = sf(x.name); m = float((s.best[0] + s.best[1]) // 2); ns = [Note(i * .25, .22, curve(m), .6) for i in range(8)]; a, b = (s.render_track(ns, SR, np.random.default_rng(3)) for _ in (0, 1))
    if not np.array_equal(a, b): bad.append(f"{x.name}：同一个种子两次不一样")
    w = int(.2 * SR); q = [a[int(i * .25 * SR) + 480:][:w] for i in range(8)]
    if any(np.allclose(u, v, atol=1e-5) for u, v in zip(q, q[1:])): bad.append(f"{x.name}：反复同音有两下一模一样")
    ys = [s.render(Note(0, 1., curve(m), v, p={'humanize': 0})) for v in (.16, .26, .38, .5, .62, .75, .87, 1.)]; L = [_loud(y) for y in ys]; B = [(lambda P, f: 10 * np.log10(P[f > 4.5 * 440 * 2 ** ((m - 69) / 12)].sum() / P[f < 4.5 * 440 * 2 ** ((m - 69) / 12)].sum()))(np.abs(np.fft.rfft(y[:SR].sum(1))) ** 2, np.fft.rfftfreq(len(y[:SR]), 1 / SR)) for y in ys]
    B = np.maximum(B, -40)                                       # 软槌敲的音条几乎只有基音，低于 -40 dB 的是底噪，不比；从头到尾都在底噪里的（摩擦玻璃杯）是纯音，没有明暗可比
    if min(np.diff(L)) < 1: bad.append(f"{x.name}：力度逐级响度 {np.round(L, 1)}")
    if B.max() > -40 and (B[6] - B[1] < 2 or min(np.diff(B)) < -1): bad.append(f"{x.name}：力度逐级、第五分音以上比以下 {np.round(B, 1)}（pp 到 ff 应多 2 dB 以上，中间不倒退）")
    each, dip = [0.], 0.
    if s.kind == 'held' and s.family != 'mallet':      # 连着拉过去：每个音一样响，接缝不凹不鼓，滑过去的那一下也不跑音色
        q = [Note(i * .6, .6, curve([[0, m + a], [.08, m + b]]) if i else curve(m), .62, tie=i > 0, p={'glide': .04}) for i, (a, b) in enumerate(zip((0, 0, 2, 4, 5, 7, 5), (0, 2, 4, 5, 7, 5, 0)))]; z = (s.render_track(q, SR, np.random.default_rng(1)) ** 2).sum(1)
        lv = lambda a, b: 10 * np.log10(z[int(a * SR):int(b * SR)].mean() + 1e-12); each = [lv(i * .6 + .15, i * .6 + .55) for i in range(7)]; dip = min(min(lv(i * .6 + d, i * .6 + d + .03) for d in np.arange(-.02, .12, .01)) - min(each[i - 1], each[i]) for i in range(1, 7))
        if np.ptp(each) > 3.5: bad.append(f"{x.name}：连奏里各音响度差 {np.ptp(each):.1f} dB")
        if dip < -6: bad.append(f"{x.name}：连奏接缝处凹下去 {dip:.1f} dB")
    for a_ in x_arts(x):
        if R.swap(s, a_, {}) is s and s._spec['arts'][a_] != s.art: bad.append(f"{x.name}：{{{a_}}} 没有切到专门的录音")
    if not hasattr(sf(x.name, font='gu'), '_font'): bad.append(f"{x.name}：font=\"gu\" 没有用旧音色库")
    if g := s._spec.get('many'):
        t = Song('t', idiom='classical', form='A:1', tempo=60); k = t.track('a', sf(x.name), at='C4', players=5)
        if g in packs() and R.ensemble(k).instr.name != g: bad.append(f"{x.name}：五个人一起奏，没有用合奏录音")
    return bad, dict(**({'连奏起伏': round(float(np.ptp(each)), 1), '接缝凹': round(float(dip), 1)} if any(each) else {}), 变亮=round(float(B[6] - B[1]), 1))


def x_arts(x): return packs()[x.name][1].get('arts', {})


def run(names=()):
    bad = []; done = set()
    for x in INSTR.values():
        if x.name not in packs() or names and x.name not in names: continue
        s = sf(x.name); b, info = behaviour(x); bad += b; print(x.name, info, flush=True)
        for q in {s.art: s, **{u.art: u for a in x_arts(x) if (u := s.using(a)) is not None}}.values():
            if (q.name, q.art) in done: continue
            done.add((q.name, q.art)); tag = f"{x.name}/{q.art}"; b1, i1 = recordings(q, tag); b2, i2 = seams(q, tag); bad += b1 + b2; print(f"  {q.art}", {**i1, **i2}, flush=True)
            if q._table is None: bad.append(f"{tag}：没有修正表，跑 python -m yue.calibrate {q.name}")
    print('\n'.join(bad) or '全部通过'); print(f"{len(bad)} 处不对"); return len(bad)


def test_packs(): assert run() == 0, "看上面打印的各行"


if __name__ == '__main__': sys.exit(run(sys.argv[1:]) > 0)
