"""量声音：响度、真峰、频段、咔嗒、相关、可听度。渲染、音频规则、总览图共用这一把尺子。"""
from bisect import bisect_left
from functools import cached_property
import numpy as np
from scipy import fft as sfft
from scipy.ndimage import maximum_filter1d
from scipy.signal import resample_poly
from .grid import YueError
from .ir import SR

db = lambda e: 10 * np.log10(np.maximum(e, 1e-12))
BANDS = [("超低", 20, 60), ("低", 60, 250), ("中低", 250, 500), ("中", 500, 2000), ("中高", 2000, 6000), ("高", 6000, 20000)]
THIRD = 20 * 2 ** (np.arange(0, 31) / 3)      # 20 Hz–20 kHz 三分之一倍频程的分界
HOP = 4096                                    # 可听度的帧长：85 毫秒
LOST = -6                                     # 主角在自己最突出的频段里比其余之和低这么多 dB，就算听不清


def load(x, sr=SR):
    """路径或数组 → (n, 2) float32，48 kHz"""
    if not isinstance(x, np.ndarray):
        import soundfile as sf
        x, sr = sf.read(str(x), dtype="float32", always_2d=True)
    x = np.asarray(x, np.float32)
    if x.ndim == 1: x = x[:, None]
    if x.shape[0] < x.shape[1]: raise YueError(f"音频形状要是 (样点数, 声道数)，收到 {x.shape}")
    x = np.repeat(x, 2, 1) if x.shape[1] == 1 else x[:, :2]
    if sr != SR:
        g = np.gcd(int(sr), SR); x = np.stack([resample_poly(x[:, c], SR // g, sr // g) for c in (0, 1)], 1).astype(np.float32)
    return np.ascontiguousarray(x)


def energy(x):
    """K 计权均方，每 0.1 秒一个值（两声道相加）"""
    from .fx import _NO, _kcoef, _kenergy
    x = np.ascontiguousarray(x, dtype=np.float32)
    if len(x) < SR // 2: x = np.pad(x, ((0, SR // 2 - len(x)), (0, 0)))
    return _kenergy(x, *_NO, _kcoef(SR), SR // 10)


def gated(e):
    """0.1 秒能量 → 综合响度 LUFS（BS.1770：0.4 秒窗，绝对门 -70，相对门 -10 LU）"""
    w = min(4, len(e)); m = np.convolve(e, np.ones(w) / w, "valid"); L = lambda z: -0.691 + db(z)
    m = m[L(m) > -70]
    if not len(m): return -120.0
    return float(L(np.mean(m[L(m) > L(m.mean()) - 10])))


def loudness(x):
    """{I 综合, LRA 响度范围, M 瞬时(0.4 秒)曲线, S 短时(3 秒)曲线, e 每 0.1 秒能量}"""
    e = energy(x); mv = lambda w: np.convolve(e, np.ones(w) / w, "valid"); L = lambda z: -0.691 + db(z)
    s = mv(min(30, len(e))); g = s[L(s) > -70]
    s2 = L(g[L(g) > L(g.mean()) - 20]) if len(g) else np.zeros(1)
    return dict(I=gated(e), LRA=float(np.subtract(*np.percentile(s2, [95, 10]))), M=L(mv(min(4, len(e)))), S=L(s), e=e)


def lufs(x): return gated(energy(x))


def true_peak(x):
    from .fx import true_peak as tp
    return tp(x)


def bandpow(x, edges, nfft=4096, hop=2048):
    """单声道 → (帧, 频段) 功率；第 i 帧中心 = i*hop"""
    x = np.pad(np.asarray(x, np.float32), (nfft // 2, nfft)); n = (len(x) - nfft) // hop; w = np.hanning(nfft).astype(np.float32)
    k = np.clip(np.searchsorted(np.arange(nfft // 2 + 1) * SR / nfft, edges), 0, nfft // 2 + 1)
    fr = np.lib.stride_tricks.sliding_window_view(x, nfft)[::hop][:n]; out = np.zeros((n, len(edges) - 1), np.float32)
    for i in range(0, n, 128):
        Z = sfft.rfft(fr[i:i + 128] * w, axis=1)[:, :k[-1]]
        out[i:i + 128] = np.add.reduceat(Z.real ** 2 + Z.imag ** 2, k[:-1], axis=1) * (np.diff(k) > 0)
    return out / (nfft * float((w ** 2).sum()))


def thirds(x): return bandpow(x[:, 0], THIRD, hop=HOP) + bandpow(x[:, 1], THIRD, hop=HOP)


def shares(x):
    """六个频段各占总能量多少 dB"""
    e = [b[1] for b in BANDS] + [20000]; P = (bandpow(x[:, 0], e) + bandpow(x[:, 1], e)).astype(np.float64).sum(0)
    return dict(zip([b[0] for b in BANDS], db(P / max(P.sum(), 1e-12)).tolist()))


def corr(x):
    """左右相关系数；几乎无声时算 1"""
    l, r = x[:, 0].astype(np.float64), x[:, 1].astype(np.float64); a, b = np.dot(l, l), np.dot(r, r)
    return 1.0 if a + b < 1e-7 * max(len(x), 1) else float(np.dot(l, r) / max(np.sqrt(a * b), 1e-12)) if min(a, b) > 1e-9 * (a + b) else 0.0


def corr_frames(x, sec=.4):
    """每 0.4 秒一个相关系数；低于最响窗 50 dB 的窗给 1"""
    h = int(sec * SR); n = len(x) // h; y = x[:n * h].reshape(n, h, 2).astype(np.float64)
    ll, rr, lr = (y[..., 0] ** 2).sum(1), (y[..., 1] ** 2).sum(1), (y[..., 0] * y[..., 1]).sum(1)
    e = ll + rr; ok = (e > e.max() * 1e-5) & (np.minimum(ll, rr) > 1e-6 * e) if n else np.zeros(0, bool)
    return np.where(ok, lr / np.sqrt(np.maximum(ll * rr, 1e-30)), 1.0)


def mono_loss(x):
    """合成单声道后响度掉多少 LU（左右各自独立约 3，相同为 0）"""
    a = lufs(x); m = (x[:, :1] + x[:, 1:]) / 2
    return 0.0 if a < -70 else max(0.0, a - lufs(np.repeat(m, 2, 1)))


def find_clicks(x, loop=False):
    """孤立的样点级跳变，返回秒。判据：二阶差分远大于前后 25 毫秒内的任何其他二阶差分。loop=True 时把首尾接起来再查接缝。"""
    if loop:
        h = min(SR // 4, len(x) // 2); q = find_clicks(np.concatenate([x[-h:], x[:h]]))
        return np.unique(np.r_[find_clicks(x), [0.0] if len(q) and np.any(np.abs(q - h / SR) < .003) else []])
    out = []; n, ctx, skip, win = len(x), 2400, 24, 1200
    for c in (0, 1):
        for a in range(0, n, SR * 10):
            s = x[max(0, a - ctx):a + SR * 10 + ctx, c].astype(np.float64)
            if len(s) < 100: continue
            d = np.abs(np.convolve(s, [1, -2, 1], "same")); d[[0, -1]] = 0; cand = np.flatnonzero(d > 0.01)
            if not len(cand): continue
            mx = maximum_filter1d(d, win, mode="constant"); off = skip + win // 2
            before = np.r_[np.zeros(off), mx[:-off]][cand]; after = np.r_[mx[off:], np.zeros(off)][cand]
            hit = cand[d[cand] > 8 * np.maximum(before, after) + 0.004]; t0 = max(0, a - ctx)
            hit = hit[(hit + t0 >= a) & (hit + t0 < a + SR * 10) & (hit + t0 > 48) & (hit + t0 < n - 48)]
            out += list((hit + t0) / SR)
    out = np.unique(np.round(out, 3))
    return out[np.r_[True, np.diff(out) > 0.005]] if len(out) else out


def audibility(bands):
    """{轨: 三分之一倍频程能量 (帧, 30)} → {轨: (信掩比中位数 dB, 逐帧信掩比, 有声帧)}。
    取该轨主要频段里最突出的一个，和其余各轨之和比；掩蔽向高频扩散多（每格 -5 dB）、向低频少（-10 dB）。"""
    n = max(len(p) for p in bands.values()); P = {k: np.pad(p, ((0, n - len(p)), (0, 0))) for k, p in bands.items()}; tot = sum(P.values()); out = {}
    for k, p in P.items():
        o = np.maximum(tot - p, 0); m = o.copy(); m[:, 1:] += o[:, :-1] * 10 ** -0.5; m[:, :-1] += o[:, 1:] * 10 ** -1.0
        lv = p.sum(1); act = (lv > 1e-7) & (lv > lv.max() * 10 ** -3.5)
        if not act.any(): out[k] = (-np.inf, np.full(n, -np.inf), act); continue
        s = np.where(p > lv[:, None] * 0.08, db(p) - db(m), -120).max(1); out[k] = (float(np.median(s[act])), s, act)
    return out


def over_rest(bands, lead):
    """lead 几轨合起来，比其余各轨之和高多少 → (逐帧信掩比 dB, 有声帧)；没有主角、或没有别人时 None"""
    lead = [k for k in lead if k in bands]
    if not lead or len(lead) == len(bands): return None
    n = max(map(len, bands.values())); B = {k: p for k, p in bands.items() if k not in lead}; B[''] = sum(np.pad(bands[k], ((0, n - len(bands[k])), (0, 0))) for k in lead); return audibility(B)[''][1:]


def lowest(x):
    """这段声音能量的下边界 Hz：以下只剩 1% 的能量"""
    P = (bandpow(x[:, 0], np.r_[10, THIRD], 8192, 8192) + bandpow(x[:, 1], np.r_[10, THIRD], 8192, 8192)).sum(0); c = np.cumsum(P) / max(P.sum(), 1e-20)
    return float(np.r_[10, THIRD][int(np.searchsorted(c, .01))])


class Au:
    """一次渲染的结果，音频规则读它：mix (n,2)、sr、t0（文件开头对应的曲中秒数）、work（谱面）、song、
    info（render 返回的各轨与全曲数字，见 render.render）、stat（只含有声轨）、G（全曲）、idiom、spec（语汇表那一行）、want=(目标 LUFS, 真峰上限)"""
    sr = SR

    def __init__(s, mix, info=None, song=None, work=None, idiom=None, want=None, sections=None):
        from . import idioms
        s.mix, s.info, s.song, s.work = np.ascontiguousarray(mix, dtype=np.float32), dict(info or {}), song, work
        s.G = s.info.get('_', {}); s.t0 = s.G.get('t0', 0.0); s.loop = bool(s.G.get('loop')); s.idiom = idiom or s.G.get('idiom') or getattr(song, 'idiom', None) or 'pop'
        s.spec = idioms.get(s.idiom); s.want = tuple(want or s.G.get('master', {}).get('want') or idioms.target(s.idiom)[:2])
        s.stat = {k: v for k, v in s.info.items() if k != '_' and v.get('bands') is not None}; s._sec = sections

    @cached_property
    def L(s): return loudness(s.mix)
    @cached_property
    def tp(s): return true_peak(np.concatenate([s.mix[-480:], s.mix, s.mix[:480]]) if s.loop else s.mix)
    @cached_property
    def hear(s): return audibility({k: v['bands'] for k, v in s.stat.items()}) if s.stat else {}
    @cached_property
    def sections(s):
        """[(段名, 起秒, 止秒)]，按文件里的时间"""
        if s._sec is not None or s.song is None: return s._sec or []
        return [(x.label, s.song.tm(s.song.barb[x.start]) - s.t0, s.song.tm(s.song.barb[x.start + x.bars]) - s.t0) for x in s.song.secs]

    @cached_property
    def _clock(s): b = np.arange(0, s.song.barb[-1] + .5, .5); return np.array([s.song.tm(x) for x in b]), b
    def beat(s, sec):
        """文件里的秒 → 拍位"""
        return None if s.song is None else float(np.interp(sec + s.t0, *s._clock))
    def onset(s, track, beat):
        """这一轨写在 beat 拍的音，真正响在文件里的第几秒（摇摆、拖后、人性化都算进去）；没有演奏记录就照谱面"""
        on = s.info.get(track, {}).get('on') or (); i = bisect_left(on, (beat - .01,))
        return (on[i][1] if i < len(on) and on[i][0] < beat + .01 else s.song.tm(beat) if s.song else beat) - s.t0
    def role(s, *r): return [k for k, v in s.stat.items() if v['role'] in r]
