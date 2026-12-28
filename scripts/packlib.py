"""做录音包的工具箱：读原始录音 → 量根音 → 拉平音高 → 去底噪 → 找接得上的循环 → 量谱包络 → 压缩写包。每一步都量，不信文件名。

配方写在 scripts/packs_*.py，一条命令重做：python -I scripts/make_packs.py [包名 …]（原始录音在环境变量 YUE_SOURCES 指的文件夹，默认是仓库里的 sources/音源；一套录音一个子文件夹，名字与网址末段相同，网址和提交号见 yue/assets/声音来源.md）
包的格式见 yue/pack.py 开头。原始录音是外来数据，只当数据读。
"""
import hashlib
import io
import json
import math
import os
import pickle
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np                                                    # noqa: E402
import soundfile as sf                                                # noqa: E402
from numba import njit                                                # noqa: E402
from scipy.fft import next_fast_len                                   # noqa: E402
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt, sosfiltfilt    # noqa: E402

from yue.ir import SR                                                 # noqa: E402
from yue.pack import GRID, MAGIC                                      # noqa: E402
from yue.sampler import _K, _track_pitch                              # noqa: E402

SRC = Path(os.environ.get('YUE_SOURCES') or ROOT / 'sources' / '音源')
OUT = ROOT / 'yue' / 'assets' / 'packs'
LEVEL = .35                       # Vorbis 压缩级（0 最好）。量过：每声道 60–140 kbps，误差最坏的时刻也在掩蔽阈附近，中位低 16 dB 以上
db = lambda x: 20 * np.log10(np.maximum(x, 1e-9))


# ───────── 量 ─────────
def f0_of(y, sr, lo=26., hi=4500., w=.12, n=9):
    """YIN：→ (MIDI 音高, 不周期的程度 0..1)。取几处的中位数；不看文件名"""
    y = np.asarray(y, np.float64); W, tm = int(w * sr), int(sr / lo) + 2; res = []
    if len(y) < W + tm + 1: y = np.pad(y, (0, W + tm + 1 - len(y)))
    for s in np.linspace(0, len(y) - W - tm, n).astype(int):
        u, v = y[s:s + W], y[s:s + W + tm]; c = fftconvolve(v, u[::-1], 'valid'); e = np.concatenate([[0], np.cumsum(v * v)]); e = e[W:] - e[:-W]; m = min(len(c), len(e))
        d = e[0] + e[:m] - 2 * c[:m]; d[0] = 0; q = np.ones(m); q[1:] = d[1:] * np.arange(1, m) / np.maximum(np.cumsum(d)[1:], 1e-20)
        a = max(2, int(sr / hi)); k = np.flatnonzero(q[a:] < max(.12, q[a:].min() + .03)); i = a + int(k[0])
        while i + 1 < m - 1 and q[i + 1] < q[i]: i += 1
        den = q[i - 1] - 2 * q[i] + q[i + 1] if i + 1 < m else 0; res.append((sr / (i + (.5 * (q[i - 1] - q[i + 1]) / den if den > 0 else 0)), q[i]))
    r = np.array(res); r = r[r[:, 1] <= np.median(r[:, 1]) + .05]; return 69 + 12 * np.log2(np.median(r[:, 0]) / 440), float(np.median(r[:, 1]))


def refine(y, sr, m, H=6):
    """已知大致音高，用分音相位量准到 1 音分以内（弦的高次分音偏高，看重低的）。→ 修正后的 MIDI 音高"""
    for _ in range(3):
        f = 440 * 2 ** ((m - 69) / 12); w = int(round(4 * sr / f)); k = len(y) // w
        if k < 4: return m
        q = np.asarray(y[:k * w], float).reshape(k, w) * np.hanning(w); num = den = 0.
        for h in range(1, H + 1):
            if h * f > .4 * sr: break
            z = (q * np.exp(-2j * np.pi * h * f / sr * np.arange(w))).mean(1) * np.exp(-2j * np.pi * h * f / sr * w * np.arange(k)); r = np.sum(np.conj(z[:-1]) * z[1:]); e = abs(r) / h
            num += e * 12 * np.log2(max(.9, 1 + np.angle(r) / (2 * np.pi * w / sr) / (h * f))); den += e
        m += num / max(den, 1e-20)
    return m


def rms(y, sr, sec=.005, smooth=3):
    """每 sec 秒一格的音量（两声道能量相加）"""
    w = int(sec * sr); n = len(y) // w; e = np.sqrt((y[:n * w].reshape(n, w, -1) ** 2).mean(1).sum(-1)) + 1e-9
    return np.convolve(np.pad(e, smooth // 2, 'edge'), np.ones(smooth) / smooth, 'valid')


def kpow(y, sr):
    """听感加权后的平均能量（每声道相加）。44.1k 与 48k 的系数差不到 0.2 dB，同一个包里只作相对比较"""
    return float((sosfilt(_K, y, axis=0) ** 2).mean(0).sum())


def envelope(y, sr, m):
    """谱包络：GRID 各频率附近平均一根分音有多强（dB）。基频以下照基频的算"""
    f0 = 440 * 2 ** ((m - 69) / 12); n = min(len(y), int(3 * sr)); N = 1 << int(np.ceil(np.log2(max(n, sr // 2)))); y = y[:n]
    P = sum(np.abs(np.fft.rfft(c * np.hanning(len(c)), N)) ** 2 for c in y.T); f = np.fft.rfftfreq(N, 1 / sr); C = np.concatenate([[0], np.cumsum(P)]); out = []
    for g in np.maximum(GRID, f0):
        g = min(g, .46 * sr); w = max(g * .24, .75 * f0); a, b = np.searchsorted(f, (max(g - w, .55 * f0), min(g + w, .5 * sr))); out.append(10 * np.log10((C[b] - C[a]) / max(1., (f[min(b, len(f) - 1)] - f[a]) / f0) + 1e-20))
    return np.array(out)


def harm(y, sr, m, H=64):
    """每根分音实际有多强（dB，第 h 根管它上下半个基频）→ 最多 H 根。奏的时候拿它算滤波前后的响度，比包络准"""
    f0 = 440 * 2 ** ((m - 69) / 12); n = min(len(y), int(3 * sr)); N = 1 << int(np.ceil(np.log2(max(n, sr // 2)))); P = sum(np.abs(np.fft.rfft(c[:n] * np.hanning(n), N)) ** 2 for c in y.T); C = np.concatenate([[0], np.cumsum(P)])
    k = np.arange(1, H + 2); k = k[(k + .5) * f0 < min(18000, .48 * sr)]; e = np.clip(((np.append(k, k[-1] + 1) - .5) * f0 / sr * N).astype(int), 0, len(P)); return 10 * np.log10(np.diff(C[e]) + 1e-20)


# ───────── 改 ─────────
def _table(half, beta):
    x = np.arange(2 * half)[None] - half + 1 - np.arange(513)[:, None] / 512; t = np.sinc(x) * np.i0(beta * np.sqrt(np.clip(1 - (x / half) ** 2, 0, 1))) / np.i0(beta); return t / t.sum(1, keepdims=True)


@njit(cache=True)
def _warp(y, pos, tab):
    """按 pos（要取的位置，单位样本）做加窗 sinc 插值"""
    out = np.zeros((len(pos), y.shape[1]), np.float32); n = len(y); half = tab.shape[1] // 2
    for i in range(len(pos)):
        j = int(np.floor(pos[i])); fr = (pos[i] - j) * 512; p = int(fr); fr -= p
        for k in range(2 * half):
            q = j - half + 1 + k
            if 0 <= q < n:
                c = tab[p, k] + fr * (tab[p + 1, k] - tab[p, k])
                for ch in range(y.shape[1]): out[i, ch] += c * y[q, ch]
    return out


def flatten(y, sr, m, keep=3.5):
    """把独奏录音里的音高起伏拉平到平均音高 m：揉弦和慢慢的漂都去掉，只留下手上那点自然的细微不匀（95% 的时候两边不超过 keep 音分；揉过的录音减半）。
    → (拉平的声音, 去掉了多少：每 10 毫秒一格的半音数)"""
    tot, lim = None, keep / 100; dec = max(q for q in range(1, max(2, min(sr // 4000, int(sr * .42 / (9 * 440 * 2 ** ((m - 69) / 12)))) + 1)) if sr % q == 0)      # 低音只看前八根分音，先降采样，快十倍
    for i in (0, 1):
        x = (y.mean(1) if not _anti(y) else y[:, 0]) * np.float32(32767 / max(1e-9, np.abs(y).max())); hop, c = _track_pitch((resample_poly(x, 1, dec) if dec > 1 else x).astype(np.float32), sr // dec, 440 * 2 ** ((m - 69) / 12), 0, 0); hop = hop * dec
        if not c.any(): break
        k = np.interp(np.arange(0, (len(c) - 1) * hop / sr, .002), np.arange(len(c)) * hop / sr, c); fast = k - _smooth(k, 60); w = np.percentile(np.abs(fast), 95)
        if i == 0 and w > .08: lim /= 2
        cut = k - fast * min(1., lim / max(w, 1e-6)); p = np.interp(np.arange(len(y)) / sr, np.arange(len(cut)) * .002, cut); pos = np.concatenate([[0], np.cumsum(2 ** (-p / 12))[:-1]]); pos = pos[pos < len(y) - 1]
        w = np.interp(np.arange(0, len(pos) / sr, .01), np.arange(len(pos)) / sr, p[np.minimum(pos.astype(int), len(p) - 1)]); tot = w if tot is None else tot[:min(len(w), len(tot))] + w[:min(len(w), len(tot))]
        y = _warp(np.ascontiguousarray(y, np.float32), pos, _table(16, 8.))
    return y, tot


def _smooth(x, n):
    if n < 1: return x
    w = np.hanning(2 * n + 3)[1:-1]; w /= w.sum(); return np.convolve(np.pad(x, n, 'reflect' if len(x) > n else 'edge'), w, 'valid')


def steady(y, sr, m, amount=.8, slow=.7, single=12):
    """揉弦不只是音高在动：每根分音走过琴身的高低起伏，明暗跟着闪，房间的余响还拖着上一刻的音高。前 single 根分音一根根拆开，把 2.5–12 Hz 的强弱起伏和 12 Hz 以下的相位起伏都压到几乎没有，
    往上按三分之一倍频程只压强弱。更快的沙沙声是弓的，不动。
    slow：再慢的此消彼长（原来的音高慢慢漂，低分音穿过房间的驻波，能差十几 dB）压掉多少。amount=0 就只管慢的（没揉过的录音）。头 0.2 秒是起弓，逐渐才管"""
    f0 = 440 * 2 ** ((m - 69) / 12); e = [f0 * (h + .5) for h in range(1, single + 1) if f0 * (h + .5) < .42 * sr]; one = len(e)
    while e[-1] * 1.3 < min(.42 * sr, 13000): e.append(e[-1] * 1.3)
    N = next_fast_len(len(y) + int(.2 * sr)); f = np.fft.fftfreq(N, 1 / sr); pos = f > 0; out = np.zeros_like(y); d = int(.005 * sr); t = np.arange(len(y)); tt = np.arange(0, len(y), d)
    mid = lambda v: _smooth(v, 3) - _smooth(v, 40)                      # 中间那一段快慢：约 2.5–12 Hz
    for c in range(y.shape[1]):
        X = np.fft.fft(np.pad(y[:, c], (int(.1 * sr), N - len(y) - int(.1 * sr)))); prev = np.zeros(N); Z, ph, w = [], [], []
        for k, g in enumerate([*e, None]):
            lp = np.where(pos, 1. if g is None else .5 - .5 * np.cos(np.pi * np.clip((g * 1.06 - f) / (g * .12), 0, 1)), 0); z = np.fft.ifft(X * 2 * (lp - prev))[int(.1 * sr):][:len(y)]; prev = lp
            v = np.convolve(np.abs(z), np.ones(d) / d, 'same')[tt]; L = np.log(v + v.max() * 3e-3); lo = _smooth(L, 40); q = np.exp(-np.interp(t, tt + d / 2, (np.clip(mid(L), -1.2, 1.2) * amount + np.clip(lo - np.median(lo), -1.7, 1.7) * slow) * np.clip((tt / sr - .05) / .15, 0, 1))).astype(np.float32)
            if k < one: r = np.add.reduceat(z * np.exp(-2j * np.pi * (k + 1) * f0 / sr * t), tt); Z.append((z * q).astype(np.complex64)); ph.append(np.unwrap(np.angle(r))); w.append(np.abs(r))
            else: out[:, c] += (z.real * q).astype(np.float32)
        h = np.arange(1, one + 1); W = np.array(w); fit = np.array([np.polyfit(tt, x, 1, w=u) for x, u in zip(ph, w)]); W = W.mean(1); s = (W * h * fit[:, 0]).sum() / (W * h * h).sum()      # 弓弦的各根分音严格成整数倍：全体按同一个基频走，各自的零头去掉
        for k, z in enumerate(Z):
            if amount:
                z = z * np.exp(-.9j * np.interp(t, tt + d / 2, _smooth(ph[k] - (s * h[k] * tt + fit[k, 1]), 3))); car = np.exp(1j * (2 * np.pi * h[k] * f0 / sr + s * h[k]) * t); r = np.add.reduceat(z * np.conj(car), tt) / np.diff(np.append(tt, len(y)))
                core = _smooth(r, 10); core = (np.interp(t, tt + d / 2, core.real) + 1j * np.interp(t, tt + d / 2, core.imag)) * car; rest = z - core; n = 10 * np.log10((np.abs(rest) ** 2).mean() / (np.abs(core) ** 2).mean() + 1e-12); z = core + rest * min(1., 10 ** ((-20 - n) / 20))      # 余响拖着的旧音高在分音两旁糊成一片：超过分音本身 -20 dB 的压下去，低于的（弓的沙沙声）留着
            out[:, c] += z.real.astype(np.float32)
    return out


def level(y, sr, sec=.35, most=8., amount=.92, soft=0., tongued=False):
    """慢慢的强弱起伏（整弓的渐强渐弱）拉平：强弱由演奏层写。soft：从音的中途切进来的，头 0.12 秒从低 soft dB 处走上来，像弓刚咬住弦。
    tongued：吹奏的吐音。起音本身多快、冲不冲都照录音（不然“还没响起来”会被当成渐强去补，凭空鼓出三五 dB 的一下）"""
    v = db(rms(y, sr, .01, 5)); n = int(sec / .01 / 2)
    if tongued: a = int(np.argmax(v > np.median(v[len(v) // 3:]) - 1)); v[:a] = v[a]
    s = _smooth(v, n); t = (np.arange(len(s)) + .5) * .01; g = np.clip((np.median(s[len(s) // 3:]) - s) * amount, -most, most) - soft * np.clip(1 - t / .12, 0, 1); return y * (10 ** (np.interp(np.arange(len(y)) / sr, t, g) / 20))[:, None].astype(np.float32)


def hush(y, sr, m, target=-30., floor=.25):
    """独奏的长音拉平以后，分音都站在固定的频率上：分音与分音之间全是底噪和弓噪。总量超过 target dB（比分音）的往下压到 target，最多压 12 dB；本来就干净的不动。
    几份录音底噪高低不一，轮着用时忽沙忽净，靠它拉齐。头 0.2 秒是起弓，不动"""
    f0 = 440 * 2 ** ((m - 69) / 12); N, H = 8192, 2048; w = np.sqrt(np.hanning(N + 1)[:-1]).astype(np.float32); f = np.fft.rfftfreq(N, 1 / sr); d = np.abs(f / f0 - np.round(f / f0)) * f0; bw = np.minimum(10 + .004 * f, .2 * f0); keep = np.where(f < .5 * f0, 0, np.clip(2 - d / bw, 0, 1)); out = y.copy()
    on, off = (d < .12 * f0) & (f > .5 * f0), (d > .3 * f0) & (f > 60) & (f < 14000)
    for c in range(y.shape[1]):
        x = np.pad(y[:, c], N, 'reflect' if len(y) > N else 'constant'); n = (len(x) - N) // H + 1; X = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, N)[::H][:n] * w, axis=1); P = (np.abs(X) ** 2).mean(0); r = 10 * np.log10(P[off].sum() / max(P[on].sum(), 1e-20) + 1e-12); g = float(np.clip(10 ** ((target - r) / 20), floor, 1))
        if g > .95: continue
        z = np.zeros(len(x), np.float32); q = np.fft.irfft(X * (g + (1 - g) * keep), axis=1).astype(np.float32) * w
        for i in range(n): z[i * H:i * H + N] += q[i]
        z = z[N:N + len(y)] / 2; t = np.clip((np.arange(len(y)) / sr - .1) / .15, 0, 1).astype(np.float32); out[:, c] = y[:, c] * (1 - t) + z * t
    return out


def quiet(y, sr, ref):
    """文件里最安静的四分之一秒（录音间的底噪）；没有真正静的地方 → None"""
    w = int(.25 * sr); h = w // 4; e = [(float((y[i:i + w] ** 2).mean()), i) for i in range(0, len(y) - w, h) if np.abs(y[i:i + w]).max() > 1e-5]
    if not e: return None
    p, i = min(e); return y[i:i + w] if 10 * np.log10(p * y.shape[1] + 1e-20) < ref - 24 else None


def denoise(y, sr, noise, floor=.2, over=2.):
    """按底噪的谱逐频点压：信号高出底噪的地方不动"""
    if noise is None: return y
    N, H = 2048, 512; w = np.sqrt(np.hanning(N + 1)[:-1]).astype(np.float32); out = np.zeros((len(y) + 2 * N, y.shape[1]), np.float32)
    for c in range(y.shape[1]):
        nz = np.stack([np.abs(np.fft.rfft(noise[i:i + N, c] * w)) ** 2 for i in range(0, max(1, len(noise) - N), H)]).mean(0); nz = np.convolve(np.pad(nz, 4, 'edge'), np.ones(9) / 9, 'valid')
        x = np.pad(y[:, c], N); n = (len(x) - N) // H + 1; X = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, N)[::H][:n] * w, axis=1).astype(np.complex64); P = np.abs(X) ** 2
        P = (P + np.roll(P, 1, 0) + np.roll(P, -1, 0)) / 3; G = np.maximum(floor, 1 - over * nz / np.maximum(P, 1e-20)); G = (np.roll(G, 1, 1) + 2 * G + np.roll(G, -1, 1)) / 4
        r = np.fft.irfft(X * G, axis=1).astype(np.float32) * w
        for i in range(n):
            if i * H < len(out) - N: out[i * H:i * H + N, c] += r[i]
    return out[N:N + len(y)] / 2


def rolloff(y, sr, hz): return sosfiltfilt(butter(2, hz, 'high', fs=sr, output='sos'), y, axis=0).astype(np.float32)


def begin(y, sr, ref, rise=.045, fade=.018):
    """在哪里开始放：起音快的从头放；起音慢的，从离响满 6 dB 之前 rise 秒处放，fade 秒淡入。→ (起点, 淡入长度) 样本"""
    v = db(rms(y, sr, .0025)); w = int(.0025 * sr); on = v > ref - 9; stay = np.convolve(on, np.ones(12), 'full')[11:][:len(v)] > 10; a = int(np.argmax((v > ref - 6) & stay)); q = np.flatnonzero(v[:a + 1] < ref - 30); on = int(q[-1]) if len(q) else 0
    return (max(0, on * w - int(.002 * sr)), int(.002 * sr)) if (a - on) * .0025 <= rise + .02 else (max(0, a * w - int(rise * sr)), int(fade * sr))


def prompt(y, sr, fade, held=True, most=.05):
    """最后把一次关：处理完以后，还是要 most 秒以上才响到 6 dB 以内的，再往后切"""
    v = db(rms(y, sr, .0025)); ref = np.percentile(v[:int(1.9 / .0025)], 85) if held else v.max(); a = int(np.argmax(v > ref - 5.5) * .0025 * sr); k = a - int(most * sr)
    return (y[k:].copy(), max(fade, int(.015 * sr))) if k > 0 else (y, fade)


def loop(y, sr, m, first, xf, want=2.6, least=1.0):
    """在稳定的一段里找头尾接得上的循环。first：循环最早从哪秒开始。→ (到循环尾为止的声音, 循环头, 循环尾, 接缝相似度, 交叉淡化多长)。淡化在解压以后才做（pack.sample），压缩的误差碍不着接缝"""
    X = int(xf * sr); le = min(len(y) - 1, int((first + want + .25) * sr)); lo = max(int(first * sr), X); hi = min(lo + int(.45 * sr), le - int(least * sr))
    if hi <= lo: hi = lo + 1
    a = y[le - X:le].astype(np.float64); s = y[lo - X:hi].astype(np.float64); num = sum(fftconvolve(s[:, c], a[::-1, c], 'valid') for c in range(y.shape[1])); e = np.concatenate([[0], np.cumsum((s ** 2).sum(1))]); e = e[X:] - e[:-X]
    r = num / np.sqrt(np.maximum(e[:len(num)] * (a ** 2).sum(), 1e-20)); k = int(np.argmax(r - 1.5 * np.abs(np.log(np.maximum(e[:len(num)], 1e-20) / (a ** 2).sum())) / 8)); ls = lo + k; rho = float(max(0, r[k]))
    return y[:le].copy(), ls, le, rho, X


# ───────── 两类音 ─────────
def held(y, sr, *, solo, hp, want=2.6, xf=None, near=None, keep=3.5, first=.35, clean=True, vib=False, lift=8., soft=5., tongued=False):
    """能一直拉（吹）下去的音。solo：一个人（拉平音高）；一群人只校平均音高。vib：录的时候揉了弦，把揉弦的痕迹去掉。near：预期音高（只用来报错：差过一个半音就停）。tongued：吹奏的，起音照录音留着（见 level）"""
    v = db(rms(y, sr)); ref = float(np.percentile(v, 70)); noise = quiet(y, sr, ref) if clean else None; y = denoise(rolloff(y, sr, hp), sr, noise); v = db(rms(y, sr)); ref = float(np.percentile(v, 70))
    a, fade = begin(y, sr, ref); q = np.flatnonzero(v > ref - 9); end = min(len(y), int((q[-1] + 1) * .005 * sr) - int(.05 * sr)); y = y[a:min(end, a + int((first + want + 1.2) * sr))].copy()
    core = y[int(min(.3, .2 * len(y) / sr) * sr):]; m, q = f0_of(core.mean(1) if y.shape[1] > 1 and not _anti(core) else core[:, 0], sr)
    if near is not None and abs(m - near) > .8:                         # 某一根分音特别强时 YIN 会认成那根分音：预期的周期上确实更像自己，才算数
        z = core.mean(1) if not _anti(core) else core[:, 0]; a, qa = near_f0(z[:2 * sr], sr, near, False); b, qb = near_f0(z[:2 * sr], sr, m, False)
        if qa < qb - .005 and (qa < .15 or qa < qb - .05): print(f"  （YIN 认成 {m:.2f}：那根分音太强；{a:.2f} 处更像，{1 - qa:.3f} 比 {1 - qb:.3f}）"); m, q = a, qa
        elif abs(abs(m - near) - 12) < .5 and qb < qa - .3: print(f"  （文件名错了八度：写的是 {near}，实测 {m:.2f}，照实测的用）"); q = qb
        else: raise SystemExit(f"音高不对：量出 {m:.2f}（像 {1 - qb:.3f}），按表应是 {near}（像 {1 - qa:.3f}）")
    wob = None
    if solo:
        y, wob = flatten(y, sr, m, keep)
        y = steady(y, sr, m, .8 if vib or wob is not None and np.std(_smooth(wob, 3) - _smooth(wob, 16)) > .04 else 0.)      # 揉过的，或者虽没说、实测音高在 3–9 Hz 里摆的
    m = refine((y[int(.25 * sr):].mean(1) if not _anti(y) else y[int(.25 * sr):, 0]), sr, m)
    y, fade = prompt(level(y, sr, most=lift, soft=soft if fade > .01 * sr and not tongued else 0., tongued=tongued), sr, fade); y[:fade] *= (.5 - .5 * np.cos(np.pi * np.arange(fade) / fade))[:, None].astype(np.float32)
    m = true_up(y, sr, m, 'held'); y = hush(y, sr, m) if solo else y; y, ls, le, rho, X = loop(y, sr, m, first if len(y) > (first + 1.3) * sr else .25, xf or (float(np.clip(.07 * len(y) / sr, .12, .3)) if solo else .35), want); st = y[ls:le]
    return dict(y=y, sr=sr, m=m, q=q, ls=ls, le=le, xf=X, rho=rho, sp=int(min(.12 * sr, ls)), wob=wob, S=envelope(st, sr, m), H=harm(st, sr, m), pow=kshort(y[:int(1.2 * sr)], sr, .4), snr=None if noise is None else 10 * np.log10(kpow(st, sr) / max(kpow(noise, sr), 1e-20)))


def bite(r, y, sr, hp, stay=.06, xf=.05):
    """长弓的录音把起音剪掉了的（bigcat 大提琴）：从同一个音、同一层力度的断弓录音 y 里取真的起弓，前 stay 秒用它，再用 xf 秒对着相位接到长弓上"""
    m = r['m']; y = rolloff(y, sr, hp); v = db(rms(y, sr)); a, fade = begin(y, sr, float(v.max()), .045, .008); y = y[a:a + int(.6 * sr)]; core = y[int(.08 * sr):]; q, _ = near_f0(core[:, 0], sr, m, False); q = refine(core[:, 0], sr, q)
    y = _warp(np.ascontiguousarray(y, np.float32), np.arange(0, len(y) - 40, 2 ** ((m - q) / 12)), _table(16, 8.)); X, F = int(stay * sr), int(xf * sr); s = r['y']; per = int(2.2 * sr / (440 * 2 ** ((m - 69) / 12)))
    s = s.copy(); h = int(.004 * sr); o = y[X:X + F, 0].astype(float); c = np.array([np.dot(s[k:k + F, 0], o) / np.sqrt((s[k:k + F, 0].astype(float) ** 2).sum() + 1e-12) for k in range(h, h + per)]); k = h + int(np.argmax(c)); w = s[k:k + F]
    g = np.sqrt((w ** 2).mean() / ((y[X:X + F] ** 2).mean() + 1e-12)); rho = float(np.clip(c.max() / np.sqrt((o ** 2).sum() + 1e-12), 0, 1)); y = y * np.float32(g); y[:fade] *= (.5 - .5 * np.cos(np.pi * np.arange(fade) / fade))[:, None].astype(np.float32)
    th = np.pi / 2 * (np.arange(F) + .5) / F; n = 1 / np.sqrt(1 + rho * np.sin(2 * th)); mid = y[X:X + F] * (np.cos(th) * n)[:, None] + w * (np.sin(th) * n)[:, None]; r['y'] = np.concatenate([y[:X], mid.astype(np.float32), s[k + F:]])
    n = len(r['y']); r['y'], q = prompt(r['y'], sr, 0); k += n - len(r['y'])
    if q: r['y'][:q] *= (.5 - .5 * np.cos(np.pi * np.arange(q) / q))[:, None].astype(np.float32)
    r['ls'] += X - k; r['le'] += X - k; r['sp'] = min(int(.16 * sr), r['ls']); r['bite'] = rho; return r


def struck(y, sr, *, hp, most=2.5, near=None, clean=True, drop=52, H=6, sec=.1):
    """拨、弹、跳、顿：一下就完的音。放到自己安静下来为止，尾巴淡出。S 与响度量最响的 sec 秒（短弓 0.1，拨弹 0.4）"""
    v = db(rms(y, sr)); ref = float(v.max()); noise = quiet(y, sr, ref) if clean else None; y = denoise(rolloff(y, sr, hp), sr, noise); v = db(rms(y, sr)); ref = float(v.max())
    a, fade = begin(y, sr, ref, .04, .012); y, fade = prompt(y[a:a + int(most * sr)].copy(), sr, fade, False); v = db(rms(y, sr)); pk = int(np.argmax(v)); q = np.flatnonzero(v[pk:] > ref - drop); n = min(len(y), int((pk + q[-1] + 2) * .005 * sr)); y = y[:n]
    t = int(.35 * n); y[n - t:] *= (.5 + .5 * np.cos(np.pi * np.arange(t) / t))[:, None].astype(np.float32); y[:fade] *= (.5 - .5 * np.cos(np.pi * np.arange(fade) / fade))[:, None].astype(np.float32)
    p = int(pk * .005 * sr); s = y[p + int(.02 * sr):p + int(.02 * sr) + int(.5 * sr)]; s = s[:max(int(.09 * sr), int((np.flatnonzero(v[pk:] > ref - 25)[-1]) * .005 * sr))]; mono = s.mean(1) if not _anti(s) else s[:, 0]
    if near is not None: m, q0 = near_f0(mono, sr, near)
    else: m, q0 = f0_of(mono, sr, w=min(.12, len(s) / sr * .5), n=3)
    m = refine(mono, sr, m, H); m = true_up(y, sr, m, 'ring') if H > 1 else m; b = y[:p + int(.3 * sr)]
    return dict(y=y, sr=sr, m=m, q=q0, ls=0, le=0, xf=0, rho=1., sp=int(p + .03 * sr), wob=None, S=envelope(b, sr, m), H=harm(b, sr, m), pow=kshort(y, sr, sec), snr=None if noise is None else ref - 10 * np.log10((noise ** 2).mean(0).sum() + 1e-20))


def near_f0(y, sr, m, strict=True):
    """短音不够长，YIN 会认错八度：在预期音高上下 1.2 个半音里找自相关最大的周期；同时核对低一个八度、高一个八度没有更像 → (音高, 不像的程度)"""
    y = np.asarray(y, float); n = len(y); r = np.fft.irfft(np.abs(np.fft.rfft(y, 2 * n)) ** 2)[:n] / np.maximum(1 - np.arange(n) / n, .2); r /= r[0]
    def best(c): a, b = (int(sr / (440 * 2 ** ((c + d - 69) / 12))) for d in (1.2, -1.2)); a = max(a, 2); b = min(b + 2, n - 2); i = a + int(np.argmax(r[a:b])); d = r[i - 1] - 2 * r[i] + r[i + 1]; return i + (.5 * (r[i - 1] - r[i + 1]) / d if d < 0 else 0), float(r[i])
    p, v = best(m)
    if strict:                                                         # 文件名低报一个八度时，单数分音是空的
        P = harm(y[:, None], sr, 69 + 12 * np.log2(sr / p / 440))[:10]; o, e = (10 * np.log10(np.sum(10 ** (P[k::2] / 10))) for k in (0, 1))
        if o < e - 32: raise SystemExit(f"八度可疑：{m} 处单数分音比双数的低 {e - o:.0f} dB，多半是高八度")
    return 69 + 12 * np.log2(sr / p / 440), 1 - v


def kshort(y, sr, sec=.1):
    """最响的 sec 秒（听感加权）"""
    p = (sosfilt(_K, y, axis=0) ** 2).sum(1); w = int(sec * sr); c = np.concatenate([[0], np.cumsum(p)]); return float((c[w:] - c[:-w]).max() / w) if len(p) > w else float(p.sum() / w)


def true_up(y, sr, m, kind):
    """拿校准用的那两把尺子（calibrate.off_pitch：分音相位、自相关或频谱尖峰，两把说得一样才算数）再校一次根音，窗也开在同样的地方"""
    from yue.calibrate import body, off_pitch
    x = resample_poly(y[:, 0] if _anti(y) else y.mean(1), SR // math.gcd(SR, sr), sr // math.gcd(SR, sr)).astype(float); x = body(x[:int(1.2 * SR), None])
    for _ in (0, 1):
        r = _warp(np.ascontiguousarray(x[:, None], np.float32), np.arange(0, len(x) - 40, 2 ** ((round(m) - m) / 12)), _table(16, 8.))[:, 0].astype(float); c = off_pitch(r, round(m), 'bowed' if kind == 'held' else 'plucked')
        if c is None: break
        m += c / 100
    return m


def _anti(y): return y.shape[1] > 1 and np.corrcoef(y[:, 0], y[:, 1])[0, 1] < 0


def read(path, ch=None):
    """ch：None 全部声道；0 / 1 只取一个（两支话筒隔得远、相位相反的录音不能相加）"""
    y, sr = sf.read(str(path), dtype='float32', always_2d=True); return (y if ch is None else y[:, ch:ch + 1]), sr


# ───────── 压缩与写包 ─────────
@njit(cache=True)
def _crc(b):
    c = np.uint32(0)
    for x in b:
        c = np.uint32(c ^ (np.uint32(x) << np.uint32(24)))
        for _ in range(8): c = np.uint32((c << np.uint32(1)) ^ np.uint32(0x04c11db7)) if c & np.uint32(0x80000000) else np.uint32(c << np.uint32(1))
    return c


def vorbis(y, sr, level_=LEVEL):
    """→ (头, 身)。流编号固定成 1 重算校验，同样的声音压出来逐字节相同；几百个短音的头都一样，包里只存一份"""
    b = io.BytesIO()
    with sf.SoundFile(b, 'w', samplerate=sr, channels=y.shape[1], format='OGG', subtype='VORBIS', compression_level=level_) as h:
        for i in range(0, len(y), 8192): h.write(y[i:i + 8192])
    d, p, pages = b.getvalue(), 0, []
    while p < len(d):
        n = d[p + 26]; size = 27 + n + sum(d[p + 27:p + 27 + n]); g = bytearray(d[p:p + size]); g[14:18] = struct.pack('<I', 1); g[22:26] = b'\0\0\0\0'; g[22:26] = struct.pack('<I', int(_crc(np.frombuffer(bytes(g), np.uint8)))); pages.append(bytes(g)); p += size
    k = next(i for i, g in enumerate(pages) if struct.unpack('<Q', g[6:14])[0] not in (0, 2 ** 64 - 1)); return b''.join(pages[:k]), b''.join(pages[k:])


def seal(r):
    """归到同一峰值、压缩，声音本身丢掉，只留压好的字节和量出来的数"""
    pk = float(np.abs(r['y']).max()); y = r['y'] * (.89 / pk); h, b = vorbis(y, r['sr']); w = b'' if r['wob'] is None else np.clip(r['wob'] * 1000, -32767, 32767).round().astype('<i2').tobytes()
    return {**{k: v for k, v in r.items() if k != 'y'}, 'head': h, 'body': b, 'wob8': w, 'n': len(y), 'ch': y.shape[1], 'L': 10 * np.log10(r['pow'] * (.89 / pk) ** 2 + 1e-20)}


_CODE = os.environ.get('YUE_PACK_CODE') or hashlib.sha1(Path(__file__).read_bytes()).hexdigest()


def once(f, *what):
    """做好的一份录音存起来（缓存目录 packs/，随时可删）：中途内存不够断了，接着做就行；packlib.py 改过、参数变过就重做"""
    from yue.env import cache_dir
    p = cache_dir() / 'packs' / (hashlib.sha1(repr((_CODE, what)).encode()).hexdigest()[:20] + '.pkl')
    if p.exists(): return pickle.loads(p.read_bytes())
    r = seal(f()); p.parent.mkdir(parents=True, exist_ok=True); t = p.with_suffix(f'.{os.getpid()}'); t.write_bytes(pickle.dumps(r)); t.replace(p); return r


class Pack:
    """攒一件乐器的包。add 一个个加录音，art 说明每种奏法怎么放，write 写成一个文件"""

    def __init__(self, name, **meta): self.name, self.meta, self.S, self.arts, self.blob, self.heads, self.log, self.full = name, meta, [], {}, [], [], [], {}

    def add(self, r, layer, src, tag=''):
        """r：held / struck 的结果；layer：力度层序号；→ 样本号"""
        r = r if 'body' in r else seal(r); b = r['body']
        if r['head'] not in self.heads: self.heads.append(r['head'])
        self.S.append(dict(src=src, h=self.heads.index(r['head']), b=self._put(b), w=self._put(r['wob8']), n=r['n'], ch=r['ch'], sr=r['sr'], m=round(float(r['m']), 4), ls=int(r['ls']), le=int(r['le']), xf=int(r['xf']), rho=round(float(r['rho']), 3), sp=int(r['sp']), g=round(-r['L'], 2), v=layer, s=(r['S'] - r['S'].max()).round(1).tolist(), p=np.maximum(r['H'] - r['H'].max(), -90).round().astype(int).tolist(), t=tag))
        self.log.append(f"{src:<62}{r['m']:7.2f} q{r['q']:.2f} {r['n'] / r['sr']:5.2f}s 接缝 {r['rho']:.2f} 信噪 {'—' if r['snr'] is None else format(r['snr'], '.0f')} 揉 {0 if r['wob'] is None else 100 * np.std(r['wob']):.0f}c {len(b) / 1024:.0f}K"); print(self.log[-1] + (f" 起弓接缝 {r['bite']:.2f}" if 'bite' in r else ''), flush=True); return len(self.S) - 1

    def _put(self, b): o = sum(map(len, self.blob)) if not self.blob else self._end; self.blob.append(b); self._end = o + len(b); return [o, len(b)]

    def borrow(self, other, src, layer, lo=None, hi=None, c=None):
        """用别的包里已经有的录音（不重复存）：other 包名，src 那边记的原始文件名；lo/hi 只在这个音区用；c 当成是录在哪个音上的（写得比实际低，就是特意拿高处的录音降下来用）"""
        from yue.pack import load
        q = next(x for x in load(other).S if x['src'] == src); self.S.append({'at': [other, src], 'v': layer, **({} if lo is None else {'lo': lo, 'hi': hi}), **({} if c is None else {'c': c})}); self.full[len(self.S) - 1] = {**q, 'v': layer, 's': q['s'].tolist(), 'p': q['p'].tolist()}; return len(self.S) - 1

    def of(self, i): return self.full.get(i, self.S[i])

    def art(self, name, ids, kind, layers, **k):
        """一种奏法：ids 样本号；kind：held 拉住、ring 自己衰减、short 短弓；layers：各力度层居中的力度；k：rel 松开后落 60 dB 的秒数、ring 至少响多久、vb 层与层之外再随力度变亮多少（只有一层的给 1 以上）、body 琴身起伏 dB。
        某一处缺了某层力度，就让相邻的那层顶上（同一份录音多挂一个层号）"""
        ids = list(ids); M = np.array([self.of(i)['m'] for i in ids]); V = np.array([self.of(i)['v'] for i in ids])
        for v in range(len(layers)):
            for r in np.unique(M.round()):
                if (np.abs(M[V == v] - r) < 2.6).any(): continue
                for i in [i for i, m, w in zip(ids, M, V) if abs(m - r) < .6 and abs(w - v) == min(abs(u - v) for n, u in zip(M, V) if abs(n - r) < .6)]:
                    self.S.append({**self.S[i], 'v': v}); ids.append(len(self.S) - 1)
                    if i in self.full: self.full[ids[-1]] = {**self.full[i], 'v': v}
        self.arts[name] = dict(ids=ids, kind=kind, layers=list(layers), **k)

    def field(self, art, tone=None, near=4., far=9., tilt=.11):
        """这种奏法的音色地图：每个音高、每层力度，谱包络应该是什么样。由全部录音沿音高平滑出来，放的时候把每份录音往图上靠一靠 → 换录音、换力度层都听不出接缝。
        tone=(包, 奏法)：照别的包的录音来定（独奏中提琴用中提琴组的谱）"""
        A = self.arts[art]; ids = A['ids'] if tone is None else tone[0].arts[tone[1]]['ids']; S = [self.of(i) for i in range(len(self.S))] if tone is None else tone[0].S; nl = max(S[i]['v'] for i in ids) + 1
        M = np.array([S[i]['m'] for i in ids]); V = np.array([S[i]['v'] for i in ids]); E = np.array([S[i]['s'] for i in ids]); E = E - np.array([loud_of(e, m) for e, m in zip(E, M)])[:, None]
        ms = np.unique(np.round(M)); k = lambda s: np.exp(-.5 * ((M[None] - ms[:, None]) / s) ** 2); base = np.zeros((nl, len(ms), len(GRID)))
        cen = np.stack([(k(near) * (V == v)) @ E / np.maximum((k(near) * (V == v)).sum(1), 1e-9)[:, None] for v in range(nl)]); mean = cen.mean(0)
        for v in range(nl): w = k(far) * (V == v); base[v] = mean + w @ E / np.maximum(w.sum(1), 1e-9)[:, None] - sum((k(far) * (V == u)) @ E / np.maximum((k(far) * (V == u)).sum(1), 1e-9)[:, None] for u in range(nl)) / nl
        for j, m in enumerate(ms):                                     # 越响越亮：轻的那层底噪和弓噪多，直接比会量反。响 1 dB，两倍基频以上每高一个八度至少多亮 tilt dB
            D = np.diff(base[:, j], axis=0); L = np.array(A['layers'] if tone is None else tone[0].arts[tone[1]]['layers']); D = np.maximum(D, 40 * np.log10(L[1:] / L[:-1])[:, None] * tilt * np.clip(np.log2(GRID / (880 * 2 ** ((m - 69) / 12))), 0, 5)); c = np.concatenate([np.zeros((1, len(GRID))), np.cumsum(D, 0)]); base[:, j] = base[:, j].mean(0) + c - c.mean(0)
        A['map'] = dict(m=ms.tolist(), v=(A if tone is None else tone[0].arts[tone[1]])['layers'], e=base.round(1).tolist())

    def write(self):
        OUT.mkdir(parents=True, exist_ok=True); meta = dict(name=self.name, **self.meta, arts=self.arts, samples=self.S, heads=[len(h) for h in self.heads])
        j = zlib.compress(json.dumps(meta, ensure_ascii=False, separators=(',', ':'), default=float).encode(), 9); p = OUT / f'{self.name}.pack'; t = p.with_suffix('.tmp')
        t.write_bytes(MAGIC + struct.pack('<I', len(j)) + j + b''.join(self.heads) + b''.join(self.blob)); t.replace(p); print(f"→ {p}　{p.stat().st_size / 2 ** 20:.2f} MB，{len(self.log)} 个录音，{sum(s['n'] / s['sr'] for s in self.S if 'n' in s):.0f} 秒")


def loud_of(e, m):
    """包络 e（dB）对应的响度（听感加权，按分音能量加）"""
    from yue.pack import loudness
    return loudness(np.asarray(e), m)
