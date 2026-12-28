"""音色库校准：把每件乐器在每个采样、每个力度层上的音准和响度都量一遍，写成修正表 assets/calib.json，sf() 自动照它修。

    python -m yue.calibrate            重量一遍并写表（几分钟；换了音色库、改了采样器或乐器音域之后跑）
    python -m yue.calibrate violin …   只重量这几个录音包（assets/packs/<名>.pack → 同名 .json）；做了新包就跑一次
    python -m yue.calibrate --check    照 sf() 平常的样子把全部乐器奏一遍，列出还超差的；退出码 0 = 都在允许范围内。后面可写乐器名

表里只记拐点：音区和力度层的每条边界两侧各量一个点，中间每隔五个半音补一个，直线插不准的地方再补，用时按直线插值，所以边界上不会糊。
响度的目标只有一条：同一件乐器，高低音区之间平缓（一个八度最多差 3 dB，保留它天生的走向），写重一档就响一档（跨度取它自己各力度层的平均走势，拉成一条直线）。
"""
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from .ir import SR, Note, curve

FILE = Path(__file__).resolve().parent / 'assets' / 'calib.json'
V0 = .62                         # mf：各音区的基准力度
VLO, VHI = 13, 124               # 谱上用得到的力度：pppp 到 fff
STEP, SLOPE = 5, .25             # 采样太宽时每隔几个半音补一个点；允许的天生走向，dB/半音
STRUCK = ('keys', 'harpsichord', 'plucked', 'bass', 'timpani', 'mallet', 'drums')
SURE = 12.0                      # 两把尺子差出这么多音分，就当它没有确定的音高，不动


def presets(F):
    """要量的 → {(bank, prog): (最低音, 最高音, 族)}：乐器表里用到的全部有音高的音色（含替身占用的音区）；音效和鼓组不量"""
    from .instruments import INSTR
    out = {}
    for x in INSTR.values():
        if x.gm < 0 or x.gm >= 120 or (x.bank, x.gm) not in F.presets: continue
        a, b, f = out.get((x.bank, x.gm), (127, 0, None)); out[x.bank, x.gm] = (min(a, x.lo), max(b, x.hi), x.family if x.real else f or x.family)
    return dict(sorted(out.items()))


def knots(F, k, lo, hi):
    """→ (音高拐点, 力度拐点)：每条采样边界两侧各一个"""
    from .sampler import _SHIFT
    d = _SHIFT.get(k, 0); R = [(r[0] - d, r[1] - d, *r[2:4]) for r in F.regions(*k)]
    def cut(a, b, edges, step=None):
        s = {a, b} | {x for e in edges for x in (e - 1, e) if a <= x <= b}
        for x, y in zip(sorted(s), sorted(s)[1:]):
            if step and y - x > step: s |= {round(v) for v in np.linspace(x, y, int(np.ceil((y - x) / step)) + 1)}
        return sorted(s)
    ks = cut(lo, hi, {r[0] for r in R} | {r[1] + 1 for r in R}, STEP)
    vs = cut(VLO, VHI, {r[2] for r in R} | {r[3] + 1 for r in R}, 20)
    return ks, vs


# ───────── 尺子 ─────────
def partials(y, f0, H=6, sr=SR):
    """各分音实际落在哪：[(音分, 能量)]。看相位平均转多快，揉弦来回抵消，不受影响"""
    w = int(round(3 * sr / f0)); m = len(y) // w; out = []
    if m < 6: return out
    y = y[:m * w] - y.mean(); q = y.reshape(m, w) * np.hanning(w)
    for h in range(1, H + 1):
        if f0 * h > .42 * sr: break
        z = (q * np.exp(-2j * np.pi * f0 * h / sr * np.arange(w))).mean(1) * np.exp(-2j * np.pi * f0 * h / sr * w * np.arange(m))
        r = np.sum(np.conj(z[:-1]) * z[1:]); out.append((1200 * np.log2(1 + np.angle(r) / (2 * np.pi * w / sr) / (f0 * h)), float(np.sum(np.abs(z) ** 2)) + 1e-20))
    return out


def tuned(y, m, family):
    """第二把尺子，办法不同：能持续的看波形每隔一个周期像不像自己，一敲一拨就衰减的在频谱上找前三个分音里最强的尖峰（泛音不成整数倍的只找基音）"""
    from .sampler import _acf_dev
    f0 = 440 * 2 ** ((m - 69) / 12)
    if family not in STRUCK: return float(_acf_dev(y.astype(np.float32), SR, f0))
    X = np.abs(np.fft.rfft(y[:SR] * np.hanning(min(len(y), SR)), 2 ** 19)); top = (0.0, 0.0)
    for h in (1,) if family in ('timpani', 'mallet') else (1, 2, 3):
        a, b = (int(h * f0 * 2 ** (c / 1200) * 2 ** 19 / SR) for c in (-60, 60)); i = a + int(np.argmax(X[a:b + 1])); top = max(top, (float(X[i]) / h, 1200 * np.log2(i * SR / 2 ** 19 / f0 / h)))
    return float(top[1])


def off_pitch(y, m, family):
    """这个声音比十二平均律的 m 高几音分：两把尺子取中。两把说得不一样、或本来就是没有定音的鼓 → None"""
    if family == 'crowd': return centre(y, m)
    ps = partials(y, 440 * 2 ** ((m - 69) / 12))
    if not ps or family == 'drums': return None
    c, e = np.array(ps).T; e = e / e.max()
    if family in ('timpani', 'mallet'): c = float(c[0]) if e[0] > .02 else 99.0      # 泛音不成整数倍：听的是基音
    else: w = e / np.arange(1, len(e) + 1); i = np.argsort(c); c = float(c[i[np.searchsorted(np.cumsum(w[i]), w.sum() / 2)]])      # 弦的高次分音偏高，看重低的几个
    b = tuned(y, m, family); return (c + b) / 2 if abs(c - b) < SURE and abs(c) < 60 else None


def centre(y, m):
    """一群人拨一下、跳一下：各人差十几音分，音又短，找最尖的峰会在几个人之间跳来跳去。听到的高低是这一团的重心：前四根分音上下 70 音分里按能量取平均 → 音分；这一团不成音高 → None"""
    N = 1 << 18; P = np.abs(np.fft.rfft(y[:SR] * np.hanning(min(len(y), SR)), N)) ** 2; f = np.arange(len(P)) * SR / N; num = den = 0.
    for h in range(1, 5):
        f0 = 440 * 2 ** ((m - 69) / 12) * h; k = (f > f0 * 2 ** (-70 / 1200)) & (f < f0 * 2 ** (70 / 1200)); wide = P[(f > f0 * 2 ** (-2 / 12)) & (f < f0 * 2 ** (2 / 12))].sum()
        if k.sum() > 3 and P[k].sum() > .6 * wide: c = 1200 * np.log2(f[k] / f0); num += (P[k] * c).sum() / h; den += P[k].sum() / h
    return float(num / den) if den else None


def ruler(s, family):
    """量这个音源的音高用哪把尺子"""
    k = getattr(s, 'kind', 'held'); return 'crowd' if k != 'held' and s.instr.section and getattr(s, 'heads', 1) == 1 else 'plucked' if k == 'ring' and family not in ('mallet', 'timpani') else family


def play(s, m, v, sec=1.2, **p):
    """原样奏一个音（不带人性化）→ (n, 2)"""
    return s.render(Note(0, sec, curve(float(m)), float(v), p={'humanize': 0, 'lfo': 0, **p}))


def body(x):
    """量音高用的一段：避开起音瞬态，取 1 秒以内"""
    y = x.mean(1).astype(float); w = 480; e = np.sqrt((y[:len(y) // w * w].reshape(-1, w) ** 2).mean(1)); a = int(np.argmax(e > .5 * e.max())) * w
    return y[min(a + 2400, len(y) // 3):int(1.15 * SR)]


def measure(F, k, lo, hi, family):
    """一个音色 → dict(k=音高拐点, v=力度拐点, cents=[力度][音高], db=[力度][音高])"""
    from .sampler import SFSource
    from .instruments import INSTR
    x = next(i for i in INSTR.values() if (i.bank, i.gm) == k and i.family == family); s = SFSource(F, *k, False, {'intonation': 0, 'even': 0}, x); return fit(s, *knots(F, k, lo, hi), lo, hi, family, lambda m, v: tuple(r[4][53] for r in s._pick(m, v)))


def fit(s, ks, vs, lo, hi, family, who, loud=None, law=None):
    """把一个音源（关掉修正）量成表。who(键, 力度)：这个音用的是哪几份采样；loud：拿什么量响度，不写就是最响的 0.4 秒；law：力度大十倍响多少 dB，不写就照它天生的"""
    from .sampler import _loud
    loud = loud or _loud
    def key(m): y = play(s, m, V0); c = off_pitch(body(y), m, family); return loud(y), 0.0 if c is None else c
    with ThreadPoolExecutor(6) as ex: g = np.arange(lo, hi + 1); fine = np.array(list(ex.map(key, g))) / (1, 5)      # mf 逐键量一遍：直线插不准（差过 1 dB 或 5 音分）的地方多记几个点
    while (d := np.abs([np.interp(g, ks, f[np.array(ks) - lo]) - f for f in fine.T]).max(0)).max() > 1: ks = sorted({*ks, int(g[d.argmax()])})
    L = np.zeros((len(vs), len(ks))); C = np.zeros_like(L); lv = np.log10(np.array(vs) / 127 / V0)
    def one(ij):
        v, m = vs[ij[0]], ks[ij[1]]; y = play(s, m, v / 127); L[ij] = loud(y); c = off_pitch(body(y), m, family); C[ij] = np.nan if c is None else c
    with ThreadPoolExecutor(6) as ex: list(ex.map(one, np.ndindex(L.shape)))
    same = {}                                                # 用同几份采样奏的键，偏差是同一个：取中位数，一两次量歪了不碍事；散得太开的说明几层的比重在变，照各键自己的
    for i, j in np.ndindex(L.shape): same.setdefault(who(ks[j], vs[i]), []).append((i, j))
    for ij in same.values():
        x = np.array([C[p] for p in ij]); ok = np.isfinite(x)
        if ok.mean() < .5: C[tuple(np.transpose(ij))] = np.nan
        elif np.subtract(*np.percentile(x[ok], [90, 10])) < 6: C[tuple(np.transpose(ij))] = np.median(x[ok])
    use = lv > np.log10(.2 / V0); law = law or float(np.clip(np.polyfit(lv[use], np.median(L, 1)[use], 1)[0], 26 * s._vg, 44 * s._vg)); L -= law * lv[:, None]      # 它天生的力度跨度：一条直线，各层都拉到这条线上
    mid = int(np.argmin(np.abs(np.array(vs) - V0 * 127))); flat = np.interp(g, ks, L[mid])      # 天生的走向：mf 那一层，抹平再限坡
    w = np.exp(-.5 * (np.arange(-15, 16) / 5) ** 2); T = np.convolve(np.pad(flat, 15, 'edge'), w / w.sum(), 'valid'); c = int(np.clip(np.mean(s.best), lo, hi)) - lo; U = T.copy()
    for i in range(c + 1, len(T)): U[i] = U[i - 1] + np.clip(T[i] - T[i - 1], -SLOPE, SLOPE)
    for i in range(c - 1, -1, -1): U[i] = U[i + 1] + np.clip(T[i] - T[i + 1], -SLOPE, SLOPE)
    return dict(k=ks, v=vs, cents=C, db=np.interp(ks, g, U) - L, law=law)


def thin(r, cents=1.0, db=.4):
    """去掉两边一插值就能得出来的行和列"""
    r = {k: list(v) if k in 'kv' else np.asarray(v, float) for k, v in r.items()}
    for ax, axis in ((1, 'k'), (0, 'v')):
        i, was = 1, 0
        while i < len(r[axis]) - 1:
            a, b = r[axis][was], r[axis][i + 1]; good = True
            for name, tol in (('cents', cents), ('db', db)):
                M = np.moveaxis(r[name], ax, 0)
                for j in range(was + 1, i + 1): good &= bool(np.all(np.abs(M[was] + (M[i + 1] - M[was]) * (r[axis][j] - a) / (b - a) - M[j]) <= tol))
            if good and i - was < 12: i += 1; continue
            r = _drop(r, axis, ax, range(was + 1, i)); was += 1; i = was + 1
        r = _drop(r, axis, ax, range(was + 1, len(r[axis]) - 1))
    return r


def _drop(r, axis, ax, ids):
    ids = set(ids); keep = [i for i in range(len(r[axis])) if i not in ids]
    return {**{k: np.take(v, keep, ax) if k in ('cents', 'db') else v for k, v in r.items()}, axis: [r[axis][i] for i in keep]}


def write(only=None):
    from .sampler import load_font
    F = load_font(); old = json.loads(FILE.read_text('utf-8')) if only and FILE.exists() else {}; out = dict(old.get('presets', {}))
    for k, (lo, hi, fam) in presets(F).items():
        if only and k not in only: continue
        r = measure(F, k, lo, hi, fam); print(f"{k[0]}:{k[1]:<4}{F.presets[k][0]:<22}{len(r['k'])}×{len(r['v'])}　音分 {np.nanmin(r['cents'], initial=0):.0f}..{np.nanmax(r['cents'], initial=0):.0f}　响度 {r['db'].min():.1f}..{r['db'].max():.1f}　pp 到 ff {r.pop('law') * np.log10(.87 / .26):.0f} dB", flush=True)
        out[f"{k[0]}:{k[1]}"] = row(r)
    FILE.write_text('{"about": "python -m yue.calibrate 量出来的，不要手改",\n"size": ' + str(F.path.stat().st_size) + ',\n"presets": {\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(v, separators=(",", ":"))}' for k, v in out.items()) + '}}\n', encoding='utf-8', newline='\n')


def row(r):
    """量完的表抽稀、取整成能写进 JSON 的样子"""
    r = {k: v for k, v in r.items() if k != 'law'}; r = thin({**r, 'cents': np.where(np.isnan(r['cents']), 0, r['cents'])}); return dict(k=r['k'], v=r['v'], cents=r['cents'].round().astype(int).tolist(), db=r['db'].round(1).tolist())


def pack_users(name):
    """用这个录音包的乐器"""
    from .instruments import INSTR
    from .pack import load, packs
    return [INSTR[k] for k in load(name).meta['instr'] if k in INSTR and packs()[k][0] == name]


def trims(s, family):
    """每一份录音在自己的音上奏一遍，还差几音分、几 dB、亮暗差几 dB → {样本号: [音分, dB, 亮暗, 弃用]}。轮着用的几份录音，靠它响得一样、准得一样、亮得一样。
    校两遍，第三遍验收：还偏 7 音分以上的（音本身就飘）、75 毫秒还没响起来的，同一处另有好的就弃用"""
    from .sampler import _loud
    from .pack import bright
    s._trim, s._table, S = {}, None, s._pack.S; ids = list(map(int, dict.fromkeys(s._ids))); where = lambda i: (round(S[i].get('c', S[i]['m'])), S[i]['v'])
    for turn in range(3):
        rows, late = {}, {}; s._firs.clear()
        def f(i):
            m, v = where(i); v = float(s._A['layers'][v]); y = s._render(Note(0, 1.2, curve(float(m)), v, p={'vel_to_bright': 0} if turn < 2 else {}), SR, (0, 0, 0, 0), {'take': i}); aim = s._aim(m, v); w = y[int(.3 * SR):int(1.1 * SR)] if s.kind == 'held' else y[:int(.4 * SR)]
            c = off_pitch(body(y), m, ruler(s, family)); f0 = 440 * 2 ** ((m - 69) / 12); P = np.concatenate([[0], np.cumsum((np.abs(np.fft.rfft(w * np.hanning(len(w))[:, None], 1 << 17, axis=0)) ** 2).sum(1))]); k = np.arange(1, 65); k = k[(k + .5) * f0 < 18000]; at = lambda x: P[(x * f0 / SR * (1 << 17)).astype(int)]
            rows[i] = c or 0., (_loud(y) if s.kind != 'short' else short(y)) - 40 * np.log10(v), 0. if aim is None else aim - float(bright(10 * np.log10(at(k + .5) - at(k - .5) + 1e-20))); late[i] = rise(y, s.kind == 'held')
        with ThreadPoolExecutor(6) as ex: list(ex.map(f, ids))
        if turn < 2: mid = np.median([r[1] for r in rows.values()]); old = s._trim; s._trim = {str(i): [round(o[0] + c, 1), round(float(np.clip(o[1] + mid - l, -12, 12)), 1), round(float(np.clip(o[2] + h, -6, 6)), 1), 0] for i in ids for c, l, h in [rows[i][:3]] for o in [old.get(str(i), (0, 0, 0))]}
    mid = np.median([r[1] for r in rows.values()]); why = {i: '、'.join(w for ok, w in ((abs(rows[i][0]) > 7, f'音高校不准，还偏 {rows[i][0]:+.0f} 音分'), (late[i] > 75, f'起音慢，{late[i]:.0f} 毫秒'), (abs(rows[i][1] - mid) > 3, f'响度校不平，还差 {rows[i][1] - mid:+.1f} dB')) if ok) for i in ids}; bad = {i for i in ids if why[i]}
    for i in bad:
        if any(where(j) == where(i) and j not in bad for j in ids): s._trim[str(i)][3] = 1; print(f"  弃用 {S[i]['src']}（{why[i]}）")
    s._firs.clear(); s._cands.clear(); return s._trim


def rise(y, held=True):
    """多少毫秒后响到离稳定音量（短音：最响处）6 dB 以内"""
    x = y.sum(1); w = 240; e = np.sqrt((x[:len(x) // w * w].reshape(-1, w) ** 2).mean(1)); return int(np.argmax(e > .5 * (np.percentile(e[:380], 85) if held else e.max()))) * 5


def short(y):
    """最响的 0.1 秒有多响：短弓、短吐用"""
    from .sampler import _loud
    j = int(np.argmax(np.convolve((y ** 2).sum(1), np.ones(4800), 'valid'))) if len(y) > 4800 else 0; return _loud(np.tile(y[j:j + 4800], (4, 1)))


def write_pack(name):
    """量一个录音包的每种奏法，写成同名 .json。录音做包时已经各自校过音高和响度，这里收的是余数：移调、滤波、换录音之后还差多少"""
    from .pack import Amped, PackSource, load, packs
    P = load(name); xs = pack_users(name); out, takes = {}, {}
    for a, A in P.arts.items():
        x = next(x for x in xs if a in {packs()[x.name][1].get('main', 'sus'), *packs()[x.name][1].get('arts', {}).values()}); s = PackSource(P, {**packs()[x.name][1], 'params': {}}, {'intonation': 0, 'even': 0}, x, a); lo, hi = min(x.lo for x in xs), max(x.hi for x in xs)
        takes[a] = s._trim = trims(s, x.family); s._cal = s._level()
        m = np.unique(s._m.round(2)); ks = sorted({lo, hi, *(int(np.clip(k, lo, hi)) for u, v in zip(m, m[1:]) if v - u > .6 for k in (np.floor((u + v) / 2), np.floor((u + v) / 2) + 1))}); e = np.exp((s._L[1:] + s._L[:-1]) / 2) * 127; vs = sorted({VLO, 48, 79, VHI, *((33, 95, 110) if s.kind == 'ring' else ()), *(int(k) + i for k in e for i in (0, 1))})
        r = fit(s, ks, vs, lo, hi, ruler(s, x.family), lambda m, v: s._who(m, v)[0], short if s.kind == 'short' else None); print(f"{name} {a:<8}{len(ks)}×{len(vs)}　音分 {np.nanmin(r['cents'], initial=0):.0f}..{np.nanmax(r['cents'], initial=0):.0f}　响度 {r['db'].min():.1f}..{r['db'].max():.1f}　pp 到 ff {r['law'] * np.log10(.87 / .26):.0f} dB", flush=True); r['cents'] = np.zeros_like(r['cents']); out[a] = row(r)      # 根音逐份校过了，移调是准的：别的键上量出来的零头是尺子的误差，不拿来修
    for x in xs:                                         # 接了音箱的（过载、失真）：过完音箱再量一遍响度
        if not packs()[x.name][1].get('amp'): continue
        _packed.cache_clear(); s = Amped(P, packs()[x.name][1], {'intonation': 0}, x); s._after = None; s._out = 0.; s._trim, s._table = takes[s.art], {q: np.array(v, float) for q, v in out[s.art].items()}; s._cal = s._level(); law = s._amp[4]
        r = fit(s, sorted({x.lo, x.hi, *range(x.lo, x.hi, 5)}), [VLO, 20, 33, 48, 63, 79, 95, 110, VHI], x.lo, x.hi, 'plucked', lambda m, v: s._who(m, v)[0], law=law); print(f"{name} 接音箱 {x.name}　响度 {r['db'].min():.1f}..{r['db'].max():.1f}　pp 到 ff {law * np.log10(.87 / .26):.0f} dB", flush=True); r['cents'] = np.zeros_like(r['cents']); out['amp:' + x.name] = row(r)
    P.path.with_suffix('.json').write_text('{"about": "python -m yue.calibrate ' + name + ' 量出来的，不要手改",\n"rev": "' + P.rev + '",\n"takes": ' + json.dumps(takes, separators=(',', ':')) + ',\n"arts": {\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(v, separators=(",", ":"))}' for k, v in out.items()) + '}}\n', encoding='utf-8', newline='\n'); _packed.cache_clear()


# ───────── 复查 ─────────
def check(names=(), keys=5, levels=None, quiet=False, arts=False):
    """全部乐器（含替身），每隔 keys 个半音、九级力度（levels 可只挑几级），照 sf() 平常的样子奏一遍。→ [(乐器, 键号, 毛病)]：
    音高偏 8 音分以上；同一力度下相隔 keys 个半音响度差 3 dB 以上；重一级却没有更响（触键轻重本来就不起作用的琴除外）。arts：录音包里的各种奏法也各查一遍"""
    from .instruments import INSTR
    from .sampler import _loud, load_font, sf
    from .song import LEVELS
    lv = sorted(LEVELS[k] for k in levels or LEVELS); F = load_font(); bad = []; T = {k: v[2] for k, v in presets(F).items()}
    for x in INSTR.values():
        if (x.bank, x.gm) not in T or names and x.name not in names: continue
        s0 = sf(x.name); more = {q.art: q for a in s0.instr.arts if (q := s0.using(a)) is not None} if arts and s0.instr.recorded else {}
        for tag, s in {'': s0, **{f' {k}': q for k, q in more.items() if q is not s0}}.items():
            ms = list(range(x.lo, x.hi + 1, keys)); L = np.zeros((len(ms), len(lv))); fam = ruler(s, x.family); name = x.name + tag
            def one(ij):
                m, v = ms[ij[0]], lv[ij[1]]; y = play(s, m, v); L[ij] = (short if getattr(s, 'kind', '') == 'short' else _loud)(y)
                if v in (LEVELS['pp'], V0, LEVELS['ff']) and (c := off_pitch(body(y), m, fam)) is not None and abs(c) > 8: bad.append((name, m, f"力度 {v:g} 音高偏 {c:+.0f} 音分"))
            with ThreadPoolExecutor(6) as ex: list(ex.map(one, np.ndindex(L.shape)))
            for i, j in zip(*np.nonzero((np.diff(L, axis=1) < .5) & x.touch)): bad.append((name, ms[i], f"力度 {lv[j]:g} → {lv[j + 1]:g} 响度只变了 {L[i, j + 1] - L[i, j]:+.1f} dB"))
            for i, j in zip(*np.nonzero(np.abs(np.diff(L, axis=0)) > 3)): bad.append((name, ms[i], f"力度 {lv[j]:g}：到 {ms[i + 1]} 号键响度差 {L[i + 1, j] - L[i, j]:+.1f} dB"))
            if not quiet: print(f"{name:<22}{sum(b[0] == name for b in bad)} 处", *[f"\n    {b[1]} {b[2]}" for b in bad if b[0] == name][:6], flush=True)
    return bad


# ───────── 用 ─────────
@lru_cache(1)
def _table():
    try: d = json.loads(FILE.read_text('utf-8'))
    except OSError: return 0, {}
    return d['size'], {k: {q: np.array(v[q], float) for q in v} for k, v in d['presets'].items()}


def table(F, bank, prog):
    """这个音色的修正表；换了别的音色库、没量过的 → None"""
    size, t = _table()
    return t.get(f'{bank}:{prog}') if t and F.path.stat().st_size == size else None


@lru_cache(None)
def _packed(name):
    from .pack import DIR
    try: t = (DIR / f'{name}.json').read_text('utf-8'); return json.loads(t), hashlib.sha1(t.encode()).hexdigest()[:8]
    except OSError: return None, ''


def packed(name, art):
    """录音包里一种奏法的修正表；没量过、包又重做过了 → None"""
    from .pack import load
    d = _packed(name)[0]; return {q: np.array(v, float) for q, v in d['arts'][art].items()} if d and d['rev'] == load(name).rev and art in d['arts'] else None


def taken(name, art):
    """每份录音各自的余数 {样本号: (音分, dB)}"""
    from .pack import load
    d = _packed(name)[0]; return d.get('takes', {}).get(art, {}) if d and d['rev'] == load(name).rev else {}


def mark(name): return _packed(name)[1]


def look(t, what, key, vel):
    """查表：key 是采样的键号，vel 0..127 → 音分（实际偏了多少）或 dB（该补多少）"""
    a = t[what]; row = [np.interp(key, t['k'], r) for r in a] if len(a) < 3 else None
    if row is None: i = int(np.clip(np.searchsorted(t['v'], vel), 1, len(a) - 1)); row = [np.interp(key, t['k'], a[i - 1]), np.interp(key, t['k'], a[i])]; x = t['v'][i - 1:i + 1]
    else: x = t['v']
    return float(np.interp(vel, x, row))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8'); a = sys.argv[1:]
    if a[:1] == ['--check']: b = check(a[1:], arts=True); print(f"超差 {len(b)} 处"); sys.exit(bool(b))
    for x in (w for w in a if ':' not in w): write_pack(x)
    if not a or any(':' in w for w in a): write({tuple(map(int, x.split(':'))) for x in a if ':' in x} or None)
