"""效果器注册表与母带。

用法：
    apply("reverb", x, sr, {"type": "hall", "decay": 2.4}, ctx)      单个效果
    run_chain(x, sr, [("eq", {...}), ("comp", {...})], ctx)          效果链
    master(x, sr, lufs=-14, tp=-1, chain="pop") -> (audio, 报告)

写参数的规矩：
- 标“曲线”的参数可写标量或 at("A=.. A.end=..")；也收 [[秒, 值], ...]，秒是全曲绝对时间。
- 时间类：数字=毫秒；"1/8"=八分音符（按当时的速度换算，变速时跟着走），"1/8d"=附点，"1/8t"=三连音，"0.5b"=拍数，"120ms"、"0.3s"。
- 速率类：数字=Hz；写成 "1/4" 之类则一个周期等于该时值，并跟随速度变化。
- 轨道、总线、母带前的效果，进来时都已归到工作电平（约 -18 dBFS RMS），阈值按这个写。
- freeze.at、tape_stop.at/resume 可以写曲中位置，如 "A:4.3"。
- 有 mix 的效果 mix=0 时逐样本等于原声。延迟和混响用等功率混合，其余线性混合。
"""
import re
import sys
import difflib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from types import SimpleNamespace

import numba as nb
import numpy as np
import scipy.fft as sfft
import scipy.signal as sig

from .grid import YueError
from .ir import SR, curve, sample_curve

K = 32                      # 控制率：每 32 样本一个控制点，点间线性插值，所以曲线没有拉链噪声
_jit = nb.njit(cache=True, fastmath=True, nogil=True)
SQ2 = np.sqrt(0.5)


# ───────────────────────── 注册表 ─────────────────────────
@dataclass
class P:
    default: object
    lo: object = None
    hi: object = None
    unit: str = ""
    doc: str = ""
    kind: str = "num"       # num / time / rate / enum / bool / str
    choices: tuple = ()
    curve: bool = True


@dataclass
class FxSpec:
    fn: object
    params: dict
    doc: str


class FxError(YueError):
    pass


FX: dict = {}


def T(d, lo, hi, doc, curve=True):
    return P(d, lo, hi, "ms/时值", doc, "time", (), curve)


def R(d, lo, hi, doc):
    return P(d, lo, hi, "Hz/时值", doc, "rate")


def E(d, choices, doc):
    return P(d, None, None, "", doc, "enum", tuple(choices), False)


def B(d, doc):
    return P(d, None, None, "", doc, "bool", (True, False), False)


def S(d, doc):
    return P(d, None, None, "", doc, "str", (), False)


def N(d, lo, hi, unit, doc):
    """只收标量的数值参数"""
    return P(d, lo, hi, unit, doc, "num", (), False)


MIX = P(1.0, 0, 1, "", "干湿比，0=原声，1=全湿")


def fx(name, doc, **params):
    def deco(f):
        def fn(x, sr, p=None, ctx=None):
            ctx = _fix_ctx(ctx)
            p = resolve(name, p or {}, ctx)
            x = _stereo(x)
            if len(x) == 0 or ("mix" in p and np.isscalar(p["mix"]) and p["mix"] == 0):
                return x.copy()
            return np.ascontiguousarray(f(x, sr, SimpleNamespace(**p), ctx), dtype=np.float32)
        FX[name] = FxSpec(fn, params, doc)
        return f
    return deco


def _near(k, names):
    m = difflib.get_close_matches(str(k), [str(n) for n in names], 1, 0.4)
    return f"；最接近的是 {m[0]!r}" if m else ""


def _fix_ctx(ctx):
    g = lambda k, d: d if getattr(ctx, k, None) is None else getattr(ctx, k)
    return SimpleNamespace(rng=g("rng", None) or np.random.default_rng(0), bpm=float(g("bpm", 120.0)),
                           beats=np.asarray(g("beats", np.zeros(0)), dtype=np.float64), side=g("side", {}), log=g("log", []))


def _log(ctx, name, x, gr, mix=1.0):
    """记下动态处理器实际压了多少 dB（只统计有声处；门看全程，因为它本来就在安静处动作）"""
    a = np.abs(np.asarray(gr)[::16]); on = np.abs(x[::16]).max(1)[:len(a)] > 1e-3; q = x[::16][:len(a)][on[:len(a)]]
    v = a if name == "gate" else a[:len(on)][on]; pc = lambda f: round(float(np.percentile(v, f)), 2) if len(v) else 0.0
    ctx.log.append(dict(name=name, gr99=pc(99), gr50=pc(50), mix=float(np.max(mix)) if np.ndim(mix) == 0 else 1.0,
                        rms=round(float(20 * np.log10(np.sqrt(np.mean(q ** 2)) + 1e-9)), 1) if len(q) else -120.0))


def resolve(name, p, ctx=None):
    """补齐默认值并检查；出错时说清错在哪、合法值、最接近的名字。ctx=None（写谱时）只核对时值写法，换算后的范围到渲染时按当时速度再查。"""
    if name not in FX:
        raise FxError(f"没有效果 {name!r}{_near(name, FX)}。可用：{', '.join(FX)}")
    spec = FX[name].params
    for k in p:
        if k not in spec:
            raise FxError(f"{name} 没有参数 {k!r}{_near(k, spec)}。可用：{', '.join(spec)}")
    return {k: _check(name, k, p[k], s, ctx) if k in p else s.default for k, s in spec.items()}


def _check(name, k, v, s, ctx):
    at = f"{name}.{k}"
    if s.kind == "enum":
        if v not in s.choices:
            raise FxError(f"{at}={v!r} 无效{_near(v, s.choices)}。可选：{', '.join(map(str, s.choices))}")
        return v
    if s.kind == "bool":
        if not isinstance(v, (bool, np.bool_, int)):
            raise FxError(f"{at}={v!r} 无效，要写 true 或 false")
        return bool(v)
    if s.kind == "str":
        if not isinstance(v, str):
            raise FxError(f"{at}={v!r} 无效，要写字符串：{s.doc}")
        return v
    if isinstance(v, str) and k in ("at", "resume") and ctx is None:
        return v                                            # 曲中位置，render 换成秒
    if isinstance(v, str) and s.kind in ("time", "rate"):
        if ctx is None and _note_beats(v, at)[0] == "b":
            return v
        ms = _ms(v, ctx or _fix_ctx(None), at)
        val = ms if s.kind == "time" else 1000.0 / max(ms, 1e-9)
        if not s.lo <= val <= s.hi:
            raise FxError(f"{at}={v!r} 换算成 {val:.4g} {s.unit[:2]}，超出 {s.lo}..{s.hi}")
        return v
    if s.kind in ("time", "rate") and isinstance(v, (list, tuple)) and any(isinstance(q[-1], str) for q in v if isinstance(q, (list, tuple))):
        c = lambda q: q if not isinstance(q, str) else _ms(q, ctx or _fix_ctx(None), at) if s.kind == "time" else 1000 / _ms(q, ctx or _fix_ctx(None), at)
        v = [[a, c(b)] for a, b in v]
    try:
        a = np.array([[0.0, float(v)]]) if np.isscalar(v) else curve(v)
    except (TypeError, ValueError) as e:
        hint = "数字、时值（如 \"1/8\"、\"1/8d\"）" if s.kind != "num" else "数字"
        raise FxError(f"{at}={v!r} 无效，要写{hint}" + ("或曲线 [[秒,值],...]" if s.curve else "") + f"（{e}）") from None
    if len(a) == 0 or not np.all(np.isfinite(a)):
        raise FxError(f"{at} 的曲线为空或含 NaN/inf")
    if len(a) > 1 and not s.curve:
        raise FxError(f"{at} 只收单个数值，不能走曲线；能走曲线的参数：" +
                      ", ".join(q for q, z in FX[name].params.items() if z.kind in ("num", "time", "rate") and z.curve))
    if np.any(np.diff(a[:, 0]) < 0):
        raise FxError(f"{at} 的曲线时间要从小到大排列")
    bad = (a[:, 1] < s.lo) | (a[:, 1] > s.hi)
    if bad.any():
        raise FxError(f"{at}={a[bad][0, 1]:g} 超出范围，合法范围 {s.lo}..{s.hi} {s.unit}")
    return float(a[0, 1]) if len(a) == 1 else a


# ───────────────────────── 时间、拍、曲线 ─────────────────────────
def _note_beats(v, at="时值"):
    """时值字符串 → ('b', 拍) 或 ('ms', 毫秒)"""
    s = v.strip().lower()
    if m := re.fullmatch(r"(\d+)/(\d+)([dt.]?)", s):
        if int(m[2]):
            return "b", 4 * int(m[1]) / int(m[2]) * {"": 1, "d": 1.5, ".": 1.5, "t": 2 / 3}[m[3]]
    if m := re.fullmatch(r"([\d.]+)\s*(b|ms|s)", s):
        try:
            return ("b", float(m[1])) if m[2] == "b" else ("ms", float(m[1]) * (1000 if m[2] == "s" else 1))
        except ValueError:
            pass
    raise FxError(f"{at}={v!r} 看不懂。写法：\"1/8\"、\"1/8d\"(附点)、\"1/8t\"(三连音)、\"0.5b\"(拍)、\"120ms\"、\"0.3s\"，或直接写毫秒数")


def _ms(v, ctx, at="时值"):
    if not isinstance(v, str):
        return v
    u, q = _note_beats(v, at)
    return q if u == "ms" else q * 60000 / ctx.bpm


def _span(v, ctx, t, at="时值"):
    """时值在时刻 t（秒，可为数组）实际有多少毫秒：往回数这么多拍，变速时回声仍落在拍上"""
    if not isinstance(v, str):
        return v
    u, q = _note_beats(v, at)
    if u == "ms" or len(ctx.beats) < 2:
        return _ms(v, ctx, at)
    t = np.asarray(t, dtype=np.float64)
    return (t - _b2t(ctx, _t2b(ctx, t) - q)) * 1000


def _t2b(ctx, t):
    b = ctx.beats
    if len(b) < 2:
        return np.asarray(t) * ctx.bpm / 60
    t = np.asarray(t, dtype=np.float64)
    r = np.interp(t, b, np.arange(len(b)))
    r = np.where(t > b[-1], len(b) - 1 + (t - b[-1]) / (b[-1] - b[-2]), r)
    return np.where(t < b[0], (t - b[0]) / (b[1] - b[0]), r)


def _b2t(ctx, q):
    b = ctx.beats
    q = np.asarray(q, dtype=np.float64)
    if len(b) < 2:
        return q * 60 / ctx.bpm
    r = np.interp(q, np.arange(len(b)), b)
    r = np.where(q > len(b) - 1, b[-1] + (q - len(b) + 1) * (b[-1] - b[-2]), r)
    return np.where(q < 0, b[0] + q * (b[1] - b[0]), r)


def _grid(v, ctx, dur, offset=0.0):
    """每隔 v（时值或毫秒）的时间点，覆盖 [0, dur]"""
    if isinstance(v, str) and _note_beats(v)[0] == "b":
        q = _note_beats(v)[1]
        end = float(_t2b(ctx, dur))
        first = np.floor(float(_t2b(ctx, 0.0)) / q)
        return _b2t(ctx, np.arange(first, np.ceil(end / q) + 1) * q + offset)
    step = float(_ms(v, ctx)) / 1000
    return np.arange(0, dur + step, step) + offset * 60 / ctx.bpm


def _kt(n, sr):
    return np.arange((n + K - 1) // K + 1) * (K / sr)


def _k(v, n, sr):
    """控制率取样：标量或曲线 → (块数+1,)"""
    m = (n + K - 1) // K + 1
    return np.full(m, float(v)) if np.isscalar(v) else sample_curve(v, np.arange(m) * (K / sr))


def _kms(v, n, sr, ctx):
    if isinstance(v, str):
        d = np.asarray(_span(v, ctx, _kt(n, sr)), dtype=np.float64)
        return np.full(len(_kt(n, sr)), float(d)) if d.ndim == 0 else d
    return _k(v, n, sr)


def _tc(v, n, sr, ctx):
    """时间常数（毫秒）→ 一阶平滑系数"""
    return np.exp(-1.0 / np.maximum(_kms(v, n, sr, ctx) * 1e-3 * sr, 0.3))


def _db(a):
    return 10.0 ** (np.asarray(a) / 20)


def _phase(rate, n, sr, ctx):
    """低频振荡相位（周数），控制率"""
    if isinstance(rate, str) and _note_beats(rate)[0] == "b":
        return _t2b(ctx, _kt(n, sr)) / _note_beats(rate)[1]
    if isinstance(rate, str):
        rate = 1000.0 / _ms(rate, ctx)
    r = _k(rate, n, sr)
    return np.concatenate([[0.0], np.cumsum((r[1:] + r[:-1]) * 0.5)]) * K / sr


SHAPES = ("sine", "tri", "square", "saw", "ramp")


def _lfo(shape, ph):
    """-1..1"""
    f = ph % 1.0
    if shape == "sine":
        return np.sin(2 * np.pi * ph)
    if shape == "tri":
        return 1 - 4 * np.abs((f + 0.25) % 1.0 - 0.5)
    if shape == "square":
        return np.tanh(6 * np.sin(2 * np.pi * ph)) / np.tanh(6)
    s = 2 * f - 1 if shape == "ramp" else 1 - 2 * f
    return s


# ───────────────────────── 内核 ─────────────────────────
@_jit
def _amp(x, gl, gr):
    """控制率增益（左右各一条）"""
    n = len(x)
    y = np.empty_like(x)
    for b in range((n + K - 1) // K):
        l, r = gl[b], gr[b]
        dl, dr = (gl[b + 1] - l) / K, (gr[b + 1] - r) / K
        for j in range(min(K, n - b * K)):
            i = b * K + j
            y[i, 0] = x[i, 0] * (l + dl * j)
            y[i, 1] = x[i, 1] * (r + dr * j)
    return y


@_jit
def _svf(x, y, g, k, m0, m1, m2):
    """梯形积分状态变量滤波器（Simper），系数随时间线性变化也稳定"""
    n, C = x.shape
    s1, s2 = np.zeros(C), np.zeros(C)
    for b in range((n + K - 1) // K):
        G, Q, A, D, F = g[b], k[b], m0[b], m1[b], m2[b]
        dG, dQ = (g[b + 1] - G) / K, (k[b + 1] - Q) / K
        dA, dD, dF = (m0[b + 1] - A) / K, (m1[b + 1] - D) / K, (m2[b + 1] - F) / K
        for i in range(b * K, min(n, b * K + K)):
            a1 = 1.0 / (1.0 + G * (G + Q))
            a2 = G * a1
            a3 = G * a2
            for c in range(C):
                v0 = x[i, c] + 1e-18
                v3 = v0 - s2[c]
                v1 = a1 * s1[c] + a2 * v3
                v2 = s2[c] + a2 * s1[c] + a3 * v3
                s1[c] = 2 * v1 - s1[c]
                s2[c] = 2 * v2 - s2[c]
                y[i, c] = A * v0 + D * v1 + F * v2
            G += dG; Q += dQ; A += dA; D += dD; F += dF
    return y


def _filt(x, sr, kind, f, q=SQ2, gain=0.0, own=False):
    """kind: lp hp bp notch ap bell low high；f、q、gain 是控制率数组或标量；own=True 就地改写 x 省内存"""
    m = (len(x) + K - 1) // K + 1
    f, q, gain = (np.broadcast_to(np.asarray(v, dtype=np.float64), (m,)) for v in (f, q, gain))
    g = np.tan(np.pi * np.clip(f, 5, sr * 0.49) / sr)
    k = 1 / q
    A = 10 ** (gain / 40)
    o, z = np.ones(m), np.zeros(m)
    if kind == "lp": M = z, z, o
    elif kind == "hp": M = o, -k, -o
    elif kind == "bp": M = z, k, z
    elif kind == "notch": M = o, -k, z
    elif kind == "ap": M = o, -2 * k, z
    elif kind == "bell": k = k / A; M = o, k * (A * A - 1), z
    elif kind == "low": g = g / np.sqrt(A); M = o, k * (A - 1), A * A - 1
    else: g = g * np.sqrt(A); M = A * A, k * (1 - A) * A, 1 - A * A
    x = np.ascontiguousarray(x, dtype=np.float32)
    return _svf(x, x if own else np.empty_like(x), *(np.array(v, dtype=np.float64) for v in (g, k) + M))


@_jit
def _mix2(x, w, a, c):
    y = np.empty_like(x)
    for i in range(len(x)):
        b = i // K
        u = (i % K) / K
        p, q = a[b] + (a[b + 1] - a[b]) * u, c[b] + (c[b + 1] - c[b]) * u
        y[i, 0] = p * x[i, 0] + q * w[i, 0]
        y[i, 1] = p * x[i, 1] + q * w[i, 1]
    return y


@_jit
def _peak1(x):
    y = np.empty(len(x), np.float32)
    for i in range(len(x)):
        y[i] = max(abs(x[i, 0]), abs(x[i, 1]))
    return y


@_jit
def _follow(d, att, rel):
    """峰值包络跟随"""
    y = np.empty_like(d)
    e = 0.0
    for i in range(len(d)):
        b = i // K
        v = d[i]
        c = att[b] if v > e else rel[b]
        e = v + (e - v) * c + 1e-20
        y[i] = e
    return y


@_jit
def _comp_gr(d, thr, ratio, knee, att, rel, up_thr, up_ratio, rms):
    """对数域增益计算 → 平滑后的增益（dB）。up_ratio>1 时低于 up_thr 的部分向上压。"""
    n = len(d)
    out = np.empty(n, np.float32)
    g = 0.0
    ms = 0.0
    for i in range(n):
        b = i // K
        v = d[i]
        if rms > 0:
            ms = v * v + (ms - v * v) * rms
            lv = 10 * np.log10(ms + 1e-12)
        else:
            lv = 20 * np.log10(v + 1e-6)
        o = lv - thr[b]
        w = knee[b]
        s = 1 / ratio[b] - 1
        if 2 * o <= -w:
            t = 0.0
        elif 2 * o < w:
            t = s * (o + w / 2) ** 2 / (2 * w)
        else:
            t = s * o
        if up_ratio > 1 and lv < up_thr[b]:
            u = min((up_thr[b] - lv) * (1 - 1 / up_ratio), 18.0)
            t += u * min(1.0, max(0.0, (lv + 72) / 18))
        c = att[b] if t < g else rel[b]
        g = t + (g - t) * c
        out[i] = g
    return out


@_jit
def _gate_gr(d, thr, ratio, rng, att, hold, rel, hyst):
    """向下扩展/噪声门；ratio 很大即为门"""
    n = len(d)
    out = np.empty(n, np.float32)
    e = 0.0
    g = -rng[0]
    h = 0
    op = False
    for i in range(n):
        b = i // K
        v = d[i]
        e = v if v > e else v + (e - v) * 0.9992
        lv = 20 * np.log10(e + 1e-7)
        if lv > thr[b] or (op and lv > thr[b] - hyst):
            op = True; h = hold; t = 0.0
        elif h > 0:
            h -= 1; t = 0.0
        else:
            op = False
            t = max(-rng[b], (lv - thr[b]) * (ratio[b] - 1))
        c = att[b] if t > g else rel[b]
        g = t + (g - t) * c
        out[i] = g
    return out


@_jit
def _apply_db(x, g, add):
    """逐样本 dB 增益 + 控制率补偿 dB"""
    y = np.empty_like(x)
    c = np.log(10.0) / 20
    for i in range(len(x)):
        b = i // K
        a = np.exp(c * (g[i] + add[b] + (add[b + 1] - add[b]) * (i % K) / K))
        y[i, 0] = x[i, 0] * a
        y[i, 1] = x[i, 1] * a
    return y


@_jit
def _add_db(y, x, g, add):
    """y += x 乘逐样本 dB 增益"""
    c = np.log(10.0) / 20
    for i in range(len(x)):
        b = i // K
        a = np.exp(c * (g[i] + add[b] + (add[b + 1] - add[b]) * (i % K) / K))
        y[i, 0] += x[i, 0] * a
        y[i, 1] += x[i, 1] * a


@_jit
def _herm(buf, mask, p, c):
    i = int(np.floor(p))
    f = p - i
    a, b_, d, e = buf[(i - 1) & mask, c], buf[i & mask, c], buf[(i + 1) & mask, c], buf[(i + 2) & mask, c]
    c1 = 0.5 * (d - a)
    c2 = a - 2.5 * b_ + 2 * d - 0.5 * e
    c3 = 0.5 * (e - a) + 1.5 * (b_ - d)
    return ((c3 * f + c2) * f + c1) * f + b_


@_jit
def _vdelay(x, dl, dr, fb):
    """可变延迟线（样本数，控制率），三次插值，可反馈；只出湿声"""
    n = len(x)
    size = 1
    while size < max(dl.max(), dr.max()) + K + 8:
        size *= 2
    mask = size - 1
    buf = np.zeros((size, 2))
    y = np.empty_like(x)
    for i in range(n):
        b = i // K
        u = (i % K) / K
        f = fb[b]
        # 先占位再读，允许 1 样本以上的任意延迟
        buf[i & mask, 0] = x[i, 0]
        buf[i & mask, 1] = x[i, 1]
        for c in range(2):
            d = dl if c == 0 else dr
            dd = max(d[b] + (d[b + 1] - d[b]) * u, 2.0)
            v = _herm(buf, mask, i - dd, c)
            y[i, c] = v
            if f != 0:
                w = f * v
                buf[i & mask, c] += w / np.sqrt(1 + 0.1 * w * w)
    return y


@_jit
def _echo(x, n, dly, fb, hpc, lpc, ping):
    """回声：读出后过一阶高低切再反馈；ping=True 时左右交替"""
    size = 1
    while size < dly.max() + K + 8:
        size *= 2
    mask = size - 1
    buf = np.zeros((size, 2))
    y = np.zeros((n, 2), np.float32)
    lp, hp = np.zeros(2), np.zeros(2)
    w = np.zeros(2)
    for i in range(n):
        b = i // K
        d = max(dly[b] + (dly[b + 1] - dly[b]) * (i % K) / K, 2.0)
        for c in range(2):
            v = _herm(buf, mask, i - d, c)
            lp[c] += lpc[b] * (v - lp[c]) + 1e-20
            hp[c] += hpc[b] * (lp[c] - hp[c])
            w[c] = lp[c] - hp[c]
            y[i, c] = w[c]
        a0 = x[i, 0] if i < len(x) else 0.0
        a1 = x[i, 1] if i < len(x) else 0.0
        f0, f1 = fb[b] * w[0], fb[b] * w[1]
        f0 /= np.sqrt(1 + 0.05 * f0 * f0)
        f1 /= np.sqrt(1 + 0.05 * f1 * f1)
        if ping:
            buf[i & mask, 0] = 0.5 * (a0 + a1) * 1.414 + f1
            buf[i & mask, 1] = f0
        else:
            buf[i & mask, 0] = a0 + f0
            buf[i & mask, 1] = a1 + f1
    return y


@_jit
def _phaser(x, al, ar, fb, stages):
    n = len(x)
    y = np.empty_like(x)
    z = np.zeros((2, stages))
    last = np.zeros(2)
    for i in range(n):
        b = i // K
        u = (i % K) / K
        for c in range(2):
            q = al if c == 0 else ar
            a = q[b] + (q[b + 1] - q[b]) * u
            v = x[i, c] + fb[b] * last[c] + 1e-18
            for s in range(stages):
                w = a * v + z[c, s]
                z[c, s] = v - a * w
                v = w
            last[c] = v
            y[i, c] = v
    return y


_H4 = (sig.firwin(96, 0.25, window=("kaiser", 6.0)) * 4).astype(np.float32)   # 4 倍过采样，20 kHz 内平直


@_jit
def _shape1(u, kind, bias):
    if kind == 0:                       # soft / tape：有理 tanh
        if u > 4.97: return 1.0
        if u < -4.97: return -1.0
        q = u * u
        return u * (135135 + q * (17325 + q * (378 + q))) / (135135 + q * (62370 + q * (3150 + q * 28)))
    if kind == 1:                       # tube：正半周先压，偶次谐波
        u = u + bias
        return u / (1 + abs(u)) if u > 0 else u / np.sqrt(1 + u * u)
    if kind == 2:
        return min(1.0, max(-1.0, u))
    if kind == 3:
        return np.sin(u * 1.5707963)    # fold
    a = abs(u)                          # 削峰：0.75 以下完全线性
    return u if a < 0.75 else np.sign(u) * (0.75 + 0.25 * np.tanh((a - 0.75) * 4))


@_jit
def _shaper(x, drive, kind, bias, h):
    """4 倍过采样波形整形，延迟已补偿"""
    n, C = x.shape
    U = 4
    L = len(h)
    tp = L // U
    y = np.empty_like(x)
    hp = np.empty((U, tp), np.float32)
    for p in range(U):
        for j in range(tp):
            hp[p, j] = h[(tp - 1 - j) * U + p]
    dc = _shape1(0.0, kind, bias)
    BL = 4096
    for c in range(C):
        xx = np.zeros(BL + tp, np.float32)
        uu = np.zeros(U * BL + L, np.float32)
        lat = (L - 1) // U              # 两次滤波合计 (L-1)/U 样本
        pos = 0
        while pos < n + lat:
            m = min(BL, n + lat - pos)
            xx[:tp - 1] = xx[BL:BL + tp - 1]
            uu[:L - 1] = uu[U * BL:U * BL + L - 1]
            for i in range(BL):
                xx[tp - 1 + i] = x[pos + i, c] if pos + i < n else 0.0
            for i in range(BL):
                q0 = min(max(pos + i - lat // 2, 0), n - 1)
                b = q0 // K
                d = drive[b] + (drive[b + 1] - drive[b]) * (q0 % K) / K
                for p in range(U):
                    s = np.float32(0)
                    for j in range(tp):
                        s += xx[i + j] * hp[p, j]
                    uu[L - 1 + i * U + p] = _shape1(s * d, kind, bias) - dc
            for i in range(m):
                o = pos + i - lat
                if o >= 0:
                    s = np.float32(0)
                    q = i * U + 3       # 两次线性相位合计延迟 L-1 = 4*lat+3 个高速样本
                    for j in range(L):
                        s += uu[q + j] * h[j]
                    y[o, c] = s / U
            pos += BL
    return y


@_jit
def _crush(x, step, q):
    y = np.empty_like(x)
    ph = 1.0
    h0 = h1 = 0.0
    for i in range(len(x)):
        b = i // K
        ph += step[b]
        if ph >= 1:
            ph -= np.floor(ph)
            h0, h1 = x[i, 0], x[i, 1]
        y[i, 0] = np.round(h0 * q[b]) / q[b]
        y[i, 1] = np.round(h1 * q[b]) / q[b]
    return y


@_jit
def _read(x, pos):
    """按位置（样本，可小数）三次插值读取，越界为 0"""
    n = len(x)
    y = np.zeros((len(pos), 2), np.float32)
    for i in range(len(pos)):
        p = pos[i]
        j = int(np.floor(p))
        if j < 1 or j > n - 3:
            if 0 <= j < n:
                y[i, 0], y[i, 1] = x[j, 0], x[j, 1]
            continue
        f = p - j
        for c in range(2):
            a, b_, d, e = x[j - 1, c], x[j, c], x[j + 1, c], x[j + 2, c]
            y[i, c] = (((0.5 * (e - a) + 1.5 * (b_ - d)) * f + (a - 2.5 * b_ + 2 * d - 0.5 * e)) * f + 0.5 * (d - a)) * f + b_
    return y


@_jit
def _grains(x, n, start, src, size, rate, gl, gr):
    y = np.zeros((n, 2), np.float32)
    N = len(x)
    for g in range(len(start)):
        L = int(size[g])
        for i in range(L):
            o = int(start[g]) + i
            if o < 0 or o >= n:
                continue
            p = src[g] + i * rate[g]
            j = int(np.floor(p))
            if j < 0 or j >= N - 1:
                continue
            f = p - j
            w = 0.5 - 0.5 * np.cos(2 * np.pi * (i + 0.5) / L)
            y[o, 0] += w * gl[g] * (x[j, 0] * (1 - f) + x[j + 1, 0] * f)
            y[o, 1] += w * gr[g] * (x[j, 1] * (1 - f) + x[j + 1, 1] * f)
    return y


@_jit
def _tp_env(x, h, floor):
    """每个样本附近 4 倍过采样后的最大绝对值（真峰值包络）；两侧都低于 floor 的地方不插值"""
    n = len(x)
    U = 4
    tp = len(h) // U
    y = np.zeros(n, np.float32)
    half = tp // 2
    hp = np.empty((U, tp), np.float32)
    for p in range(U):
        for j in range(tp):
            hp[p, j] = h[(tp - 1 - j) * U + p]
    t = np.zeros(tp, np.float32)
    for i in range(n):
        m = max(abs(x[i, 0]), abs(x[i, 1]))
        lo = i - half + 1
        for c in range(2):
            if abs(x[i, c]) < floor and (i + 1 >= n or abs(x[i + 1, c]) < floor):
                continue
            for j in range(tp):
                k = lo + j
                t[j] = x[k, c] if 0 <= k < n else 0.0
            for p in range(U):
                s = np.float32(0)
                for j in range(tp):
                    s += t[j] * hp[p, j]
                m = max(m, abs(s))
        y[i] = max(y[i], m)
        if i + 1 < n:
            y[i + 1] = max(y[i + 1], m)
    return y


@_jit
def _lim_gain(pk, g0, ceil, la, rel):
    """前瞻限幅增益：滑动最小 → 指数恢复 → 三角平滑（保证到峰值时已压到位）"""
    n = len(pk)
    W = la + 1
    r = np.empty(n + la, np.float32)
    dq = np.empty(W + 1, np.int64)
    h = t = 0
    g = 1.0
    req = np.empty(n + la, np.float32)
    for i in range(n + la):
        req[i] = 1.0
        if i < n:
            v = pk[i] * (g0[i // K] + (g0[i // K + 1] - g0[i // K]) * (i % K) / K)
            if v > ceil:
                req[i] = ceil / v
        while t > h and req[dq[(t - 1) % (W + 1)]] >= req[i]:
            t -= 1
        dq[t % (W + 1)] = i; t += 1
        if dq[h % (W + 1)] <= i - W:
            h += 1
        m = req[dq[h % (W + 1)]]
        g = m if m < g else m + (g - m) * rel
        r[i] = g
    out = np.empty(n, np.float32)
    a = la // 2 + 1
    b = la - a + 2
    tmp = np.empty(n + la, np.float32)
    s = float(a)
    for i in range(n + la):
        s += r[i] - (r[i - a] if i >= a else 1.0)
        tmp[i] = s / a
    s = float(b)
    for i in range(n + la):
        s += tmp[i] - (tmp[i - b] if i >= b else 1.0)
        if i >= la:
            out[i - la] = min(s / b, req[i - la])
    return out


@_jit
def _band_env(m, c, gm, gc, k, att, rel, out):
    """声码器单频段：m 调制、c 载波（均为单声道/双声道），两级带通"""
    n = len(m)
    z = np.zeros((3, 4))
    e = 0.0
    for i in range(n):
        o0 = o1 = o2 = 0.0
        for q in range(3):
            g = gm if q == 0 else gc
            a1 = 1 / (1 + g * (g + k)); a2 = g * a1; a3 = g * a2
            v = (m[i] if q == 0 else c[i, q - 1]) + 1e-18
            for s in range(2):
                v3 = v - z[q, 2 * s + 1]
                v1 = a1 * z[q, 2 * s] + a2 * v3
                v2 = z[q, 2 * s + 1] + a2 * z[q, 2 * s] + a3 * v3
                z[q, 2 * s] = 2 * v1 - z[q, 2 * s]
                z[q, 2 * s + 1] = 2 * v2 - z[q, 2 * s + 1]
                v = v1 * k
            if q == 0: o0 = v
            elif q == 1: o1 = v
            else: o2 = v
        r = abs(o0)
        e = r + (e - r) * (att if r > e else rel)
        out[i, 0] += o1 * e
        out[i, 1] += o2 * e


# ───────────────────────── 公用 ─────────────────────────
def _stereo(x):
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    if x.ndim != 2 or x.shape[1] != 2:
        raise FxError(f"音频形状要是 (n, 2)，收到 {x.shape}")
    return np.ascontiguousarray(x)


def _mix(x, wet, mix, sr, power=False):
    """干湿混合；wet 可比 x 长（余音）"""
    n = max(len(x), len(wet))
    if np.isscalar(mix) and mix == 1 and len(wet) == n:
        return wet
    if len(x) < n: x = np.concatenate([x, np.zeros((n - len(x), 2), np.float32)])
    if len(wet) < n: wet = np.concatenate([wet, np.zeros((n - len(wet), 2), np.float32)])
    m = _k(mix, n, sr)
    d, w = (np.cos(m * np.pi / 2), np.sin(m * np.pi / 2)) if power else (1 - m, m)
    return _mix2(x, np.ascontiguousarray(wet, dtype=np.float32), d, w)


def _side(ctx, name, n, who):
    if name not in ctx.side:
        raise FxError(f"{who}.side={name!r} 不存在{_near(name, ctx.side)}。可用轨：{', '.join(ctx.side) or '（无）'}")
    s = _stereo(ctx.side[name])
    return s[:n] if len(s) >= n else np.concatenate([s, np.zeros((n - len(s), 2), np.float32)])


def _fftconv(x, h):
    """分块 FFT 卷积，(n,2)*(m,2) → (n+m-1,2)"""
    n, m = len(x), len(h)
    N = sfft.next_fast_len(max(2 * m, 16384), real=True)
    if n + m < N:
        N = sfft.next_fast_len(n + m, real=True)
    B = N - m + 1
    H = sfft.rfft(h.astype(np.float32), N, axis=0)
    y = np.zeros((n + m - 1, 2), np.float32)
    for i in range(0, n, B):
        o = sfft.irfft(sfft.rfft(x[i:i + B], N, axis=0, workers=2) * H, N, axis=0, workers=2)
        e = min(N, len(y) - i)
        y[i:i + e] += o[:e]
    return y


def _ms_scale(x, w):
    """按控制率 w 缩放 side"""
    m = 0.5 * (x[:, 0] + x[:, 1])
    s = _amp(np.repeat(0.5 * (x[:, :1] - x[:, 1:]), 2, 1), w, w)[:, 0]
    return np.stack([m + s, m - s], 1)


# ───────────────────────── 电平与声像 ─────────────────────────
@fx("gain", "音量", db=P(0.0, -96, 36, "dB", "增益"))
def _gain(x, sr, p, ctx):
    g = _db(_k(p.db, len(x), sr))
    return _amp(x, g, g)


def pan_law(p, x):
    """声像矩阵（左进左出、右进左出、左进右出、右进右出），p 为 -1..1 的数组。
    偏到一侧时把另一侧的内容并过来，不丢东西；再按这段素材左右的相关程度归一，整体响度不随声像变。"""
    a = (np.asarray(p, np.float64) + 1) * np.pi / 4
    l, r = np.minimum(np.cos(a) * np.sqrt(2), 1), np.minimum(np.sin(a) * np.sqrt(2), 1)
    fl, fr = np.sqrt(1 - r * r), np.sqrt(1 - l * l)
    q = x[::7].astype(np.float64)
    LL, RR, LR = (q[:, 0] ** 2).sum(), (q[:, 1] ** 2).sum(), (q[:, 0] * q[:, 1]).sum()
    out = (l * l + fr * fr) * LL + (fl * fl + r * r) * RR + 2 * (l * fl + fr * r) * LR
    g = np.sqrt((LL + RR + 1e-20) / np.maximum(out, (LL + RR) * 0.05 + 1e-20))
    return l * g, fl * g, fr * g, r * g


def pan_apply(x, p, sr):
    """p：标量或 [[秒, 值]…]"""
    if np.isscalar(p) and p == 0:
        return x
    l, fl, fr, r = pan_law(_k(p, len(x), sr), x)
    return _amp(x, l, r) + _amp(np.ascontiguousarray(x[:, ::-1]), fl, fr)


@fx("pan", "声像：等响度，偏到一侧时另一侧的内容并过来，不丢东西（与轨道的 pan 同一条律）",
    pos=P(0.0, -1, 1, "", "-1=最左，1=最右"))
def _pan(x, sr, p, ctx):
    return pan_apply(x, p.pos, sr)


@fx("width", "立体声宽度（M/S）", width=P(1.0, 0, 2, "", "0=单声道，1=原样，2=侧信号加倍"))
def _width(x, sr, p, ctx):
    return _ms_scale(x, _k(p.width, len(x), sr))


@fx("mono_below", "低频合并为单声道，高于分频点不变", freq=P(120.0, 30, 500, "Hz", "分频点，24 dB/oct"))
def _mono_below(x, sr, p, ctx):
    f = _k(p.freq, len(x), sr)
    m = _filt((x[:, :1] + x[:, 1:]) * np.float32(0.5), sr, "ap", f, own=True)
    s = (x[:, :1] - x[:, 1:]) * np.float32(0.5)
    s = _filt(_filt(s, sr, "hp", f, own=True), sr, "hp", f, own=True)
    return np.concatenate([m + s, m - s], 1)


@fx("haas", "哈斯加宽：一侧延迟几毫秒", time=P(12.0, 0.1, 40, "ms", "延迟"),
    side=E("right", ("left", "right"), "延迟哪一侧"), mix=P(1.0, 0, 1, "", "被延迟一侧的干湿比"))
def _haas(x, sr, p, ctx):
    d = _k(p.time, len(x), sr) * sr / 1000
    w = _vdelay(x, d, d, np.zeros_like(d))
    y = x.copy()
    c = 0 if p.side == "left" else 1
    y[:, c] = _mix(x, w, p.mix, sr)[:, c]
    return y


# ───────────────────────── 均衡与滤波 ─────────────────────────
def _bells():
    d = {}
    for i, f in enumerate((120.0, 400.0, 2000.0, 6000.0), 1):
        d[f"f{i}"] = P(f, 20, 20000, "Hz", f"钟形 {i} 频率")
        d[f"g{i}"] = P(0.0, -24, 24, "dB", f"钟形 {i} 增益")
        d[f"q{i}"] = P(1.0, 0.1, 18, "", f"钟形 {i} 带宽 Q，越大越窄")
    return d


@fx("eq", "参数均衡：低切、低架、钟形×4、高架、高切",
    lowcut=P(0.0, 0, 2000, "Hz", "低切频率，0=关"),
    lowcut_slope=E(24, (12, 24, 48), "低切斜率 dB/oct"),
    low_f=P(100.0, 20, 1000, "Hz", "低架频率"), low_g=P(0.0, -24, 24, "dB", "低架增益"),
    **_bells(),
    high_f=P(8000.0, 1000, 20000, "Hz", "高架频率"), high_g=P(0.0, -24, 24, "dB", "高架增益"),
    highcut=P(0.0, 0, 22000, "Hz", "高切频率，0=关"),
    highcut_slope=E(12, (12, 24, 48), "高切斜率 dB/oct"))
def _eq(x, sr, p, ctx):
    n = len(x)
    c = lambda v: _k(v, n, sr)
    for kind, f, sl, off in (("hp", p.lowcut, p.lowcut_slope, 10.0), ("lp", p.highcut, p.highcut_slope, sr * 0.48)):
        if np.any(c(f) > 0):
            fc = np.where(c(f) > 0, c(f), off)
            o = sl // 6
            for i in range(o // 2):
                x = _filt(x, sr, kind, fc, 1 / (2 * np.cos(np.pi * (2 * i + 1) / (2 * o))))
    bands = [("low", p.low_f, p.low_g, SQ2), ("high", p.high_f, p.high_g, SQ2)]
    bands += [("bell", getattr(p, f"f{i}"), getattr(p, f"g{i}"), getattr(p, f"q{i}")) for i in range(1, 5)]
    for kind, f, g, q in bands:
        if np.any(c(g) != 0):
            x = _filt(x, sr, kind, c(f), c(q), c(g))
    return x


@fx("filter", "共振滤波器，可扫频、跟随包络（自动哇音）、跟随低频振荡",
    type=E("lp", ("lp", "hp", "bp", "notch"), "低通/高通/带通/陷波"),
    cutoff=P(1000.0, 20, 20000, "Hz", "截止频率"),
    res=P(0.2, 0, 1, "", "共振，0=平直，1=接近自激"),
    slope=E(24, (12, 24), "斜率 dB/oct"),
    drive=P(0.0, 0, 36, "dB", "进滤波前的饱和"),
    env=P(0.0, -6, 6, "八度", "包络跟随量：响的时候截止频率移多少八度"),
    env_attack=T(5.0, 0.1, 500, "包络起"), env_release=T(120.0, 1, 5000, "包络落"),
    lfo_rate=R("1/4", 0.01, 40, "振荡速率"), lfo_depth=P(0.0, 0, 5, "八度", "振荡幅度（±）"),
    mix=MIX)
def _filter(x, sr, p, ctx):
    n = len(x)
    f = _k(p.cutoff, n, sr)
    if np.any(_k(p.env, n, sr)):
        e = _follow(_peak1(x), _tc(p.env_attack, n, sr, ctx), _tc(p.env_release, n, sr, ctx))
        e = np.append(_norm(e)[::K], 0)
        f = f * 2 ** (_k(p.env, n, sr) * e)
    if np.any(_k(p.lfo_depth, n, sr)):
        f = f * 2 ** (_k(p.lfo_depth, n, sr) * _lfo("sine", _phase(p.lfo_rate, n, sr, ctx)))
    f = np.clip(f, 20, min(20000, sr * 0.45))
    y = x
    if np.any(_k(p.drive, n, sr)):
        y = _saturate(x, sr, "soft", _k(p.drive, n, sr))
    q = SQ2 * 24.0 ** _k(p.res, n, sr)
    if p.type == "bp":
        q = q * 1.4
    if p.slope == 24:
        y = _filt(y, sr, p.type, f, 0.54 if p.type in ("lp", "hp") else q * 0.6)
        q = q * 1.3 / 0.98 if p.type in ("lp", "hp") else q
    y = _filt(y, sr, p.type, f, q)
    # 共振高时整体略收，避免尖峰顶破
    c = 1 / (1 + 0.6 * _k(p.res, n, sr) ** 2)
    return _mix(x, _amp(y, c, c), p.mix, sr)


# ───────────────────────── 动态 ─────────────────────────
_SIDE = S("", "侧链轨名，空=用自己")


def _norm(e):
    """包络按有声段的典型峰值归一到 0..1，稀疏的侧链也不会失准"""
    a = e[::K]
    a = a[a > a.max() * 0.05]
    return np.minimum(e / (np.percentile(a, 75) + 1e-6 if len(a) else 1.0), 1)


def _detector(x, sr, side, ctx, who, hp=0.0):
    d = _side(ctx, side, len(x), who) if side else x
    return _peak1(_filt(d, sr, "hp", hp) if hp > 0 else d)


@fx("comp", "压缩器（立体声联动，对数域软拐点）",
    threshold=P(-18.0, -60, 0, "dBFS", "阈值"), ratio=P(3.0, 1, 100, ":1", "压缩比"),
    attack=T(10.0, 0.05, 500, "起压"), release=T(120.0, 1, 5000, "恢复"),
    knee=P(6.0, 0, 36, "dB", "拐点宽度"), makeup=P(0.0, -24, 36, "dB", "补偿增益"),
    detector=E("rms", ("peak", "rms"), "peak=抓瞬态，rms=按响度走"),
    sc_lowcut=N(0.0, 0, 1000, "Hz", "检测信号低切，防止低频带着整体抽吸，0=关"),
    side=_SIDE, mix=P(1.0, 0, 1, "", "干湿比，小于 1 即并联压缩"))
def _comp(x, sr, p, ctx):
    n = len(x)
    d = _detector(x, sr, p.side, ctx, "comp", p.sc_lowcut)
    g = _comp_gr(d, _k(p.threshold, n, sr), _k(p.ratio, n, sr), _k(p.knee, n, sr) + 1e-6, _tc(p.attack, n, sr, ctx),
                 _tc(p.release, n, sr, ctx), np.zeros(1), 1.0, np.exp(-1 / (0.005 * sr)) if p.detector == "rms" else 0.0)
    _log(ctx, "comp", x, g, p.mix)
    return _mix(x, _apply_db(x, g, _k(p.makeup, n, sr)), p.mix, sr)


@fx("duck", "闪避/泵感：按拍点或按侧链把音量压下去再放回来",
    depth=P(9.0, 0, 60, "dB", "压低多少"),
    side=S("", "侧链轨名；空=按拍点触发"),
    every=T("1/4", 20, 20000, "按拍点时的触发间隔", False),
    offset=N(0.0, -16, 16, "拍", "触发点偏移，0.5=反拍"),
    attack=T(8.0, 0.1, 200, "压下用时（提前开始，拍点到时已压到底）"),
    hold=T(30.0, 0, 2000, "压住时间（仅按拍点）", False), release=T("1/4t", 5, 5000, "放回用时"),
    shape=P(1.0, 0.25, 4, "", "放回曲线，<1 先快后慢，>1 先慢后快"),
    below=N(0.0, 0, 2000, "Hz", "只压这个频率以下（分频侧链），0=全频"))
def _duck(x, sr, p, ctx):
    n = len(x)
    if p.below > 0:
        c = _k(p.below, n, sr)
        lo, rest = (_filt(_filt(x, sr, t, c), sr, t, c, own=True) for t in ("lp", "hp"))
        return _duck(lo, sr, SimpleNamespace(**{**vars(p), "below": 0.0}), ctx) + rest
    dep = _k(p.depth, n, sr)
    if p.side:
        e = _follow(_detector(x, sr, p.side, ctx, "duck"), _tc(p.attack, n, sr, ctx), _tc(p.release, n, sr, ctx))
        g = _norm(e)
        g = -dep * np.append(g[::K], g[-1])
        _log(ctx, "duck", x, np.repeat(g, K)[:n])
        g = _db(g)
        return _amp(x, g, g)
    t = _kt(n, sr)
    at, rel, hold = _kms(p.attack, n, sr, ctx) / 1e3, _kms(p.release, n, sr, ctx) / 1e3, _ms(p.hold, ctx) / 1e3
    trig = _grid(p.every, ctx, n / sr + 1, p.offset)
    i = np.searchsorted(trig, t, "right")
    since = np.where(i > 0, t - trig[np.maximum(i - 1, 0)], 1e9)
    until = np.where(i < len(trig), trig[np.minimum(i, len(trig) - 1)] - t, 1e9)
    u = np.clip((since - hold) / rel, 0, 1) ** _k(p.shape, n, sr)
    env = np.maximum(0.5 + 0.5 * np.cos(np.pi * u), np.clip(1 - until / at, 0, 1))
    g = _db(-dep * env)
    return _amp(x, g, g)


def _mbparams():
    d = {}
    for b, zh, th in (("low", "低", -24.0), ("mid", "中", -24.0), ("high", "高", -28.0)):
        d[f"{b}_thr"] = P(th, -60, 0, "dBFS", f"{zh}频阈值")
        d[f"{b}_ratio"] = P(2.5, 1, 100, ":1", f"{zh}频压缩比")
        d[f"{b}_gain"] = P(0.0, -24, 24, "dB", f"{zh}频输出增益")
    return d


@fx("multiband", "三段压缩；up>0 时同时向上压（OTT 式密实）",
    split_low=P(160.0, 40, 1000, "Hz", "低/中分频点"), split_high=P(3000.0, 1000, 12000, "Hz", "中/高分频点"),
    **_mbparams(), attack=T(15.0, 0.1, 500, "起压"), release=T(120.0, 1, 5000, "恢复"),
    up=N(0.0, 0, 1, "", "向上压缩量：把低于阈值 12 dB 以下的细节抬起来"), mix=MIX)
def _multiband(x, sr, p, ctx):
    n = len(x)
    f1, f2 = _k(p.split_low, n, sr), _k(p.split_high, n, sr)
    at, rl = _tc(p.attack, n, sr, ctx), _tc(p.release, n, sr, ctx)
    y = np.zeros_like(x)

    def band(b, z, sp):                 # 低频动作慢、高频动作快；逐段累加，省内存
        th = _k(getattr(p, b + "_thr"), n, sr)
        g = _comp_gr(_peak1(z), th, _k(getattr(p, b + "_ratio"), n, sr), np.full_like(th, 6.0), at ** (1 / sp), rl ** (1 / sp),
                     th - 12, 1 + 3 * p.up, np.exp(-1 / (0.004 * sr)))
        _add_db(y, z, g, _k(getattr(p, b + "_gain"), n, sr))
    band("low", _filt(_filt(_filt(x, sr, "lp", f1), sr, "lp", f1, own=True), sr, "ap", f2, own=True), 1.6)
    z = _filt(_filt(x, sr, "hp", f1), sr, "hp", f1, own=True)
    band("mid", _filt(_filt(z, sr, "lp", f2), sr, "lp", f2, own=True), 1.0)
    band("high", _filt(_filt(z, sr, "hp", f2, own=True), sr, "hp", f2, own=True), 0.6)
    return _mix(x, y, p.mix, sr)


@fx("gate", "噪声门",
    threshold=P(-45.0, -96, 0, "dBFS", "开门电平"), range=P(60.0, 0, 96, "dB", "关门时压低多少"),
    attack=T(1.0, 0.05, 200, "开门用时"), hold=T(40.0, 0, 2000, "保持", False), release=T(120.0, 1, 5000, "关门用时"),
    hysteresis=N(4.0, 0, 24, "dB", "关门阈值比开门低多少，防抖"), side=_SIDE)
def _gate(x, sr, p, ctx):
    n = len(x)
    g = _gate_gr(_detector(x, sr, p.side, ctx, "gate"), _k(p.threshold, n, sr), np.full(len(_kt(n, sr)), 1e3), _k(p.range, n, sr),
                 _tc(p.attack, n, sr, ctx), int(_ms(p.hold, ctx) * sr / 1000), _tc(p.release, n, sr, ctx), p.hysteresis)
    _log(ctx, "gate", x, g)
    return _apply_db(x, g, np.zeros(len(_kt(n, sr))))


@fx("expander", "向下扩展：让安静处更安静，动态更大",
    threshold=P(-40.0, -96, 0, "dBFS", "低于它才扩展"), ratio=P(2.0, 1, 20, ":1", "扩展比"),
    range=P(24.0, 0, 96, "dB", "最多压低多少"),
    attack=T(3.0, 0.05, 200, "恢复到原音量的用时"), release=T(150.0, 1, 5000, "压低的用时"), side=_SIDE)
def _expander(x, sr, p, ctx):
    n = len(x)
    g = _gate_gr(_detector(x, sr, p.side, ctx, "expander"), _k(p.threshold, n, sr), _k(p.ratio, n, sr), _k(p.range, n, sr),
                 _tc(p.attack, n, sr, ctx), 0, _tc(p.release, n, sr, ctx), 0.0)
    _log(ctx, "expander", x, g)
    return _apply_db(x, g, np.zeros(len(_kt(n, sr))))


@fx("transient", "瞬态塑形，与音量大小无关",
    attack=P(0.0, -18, 18, "dB", "起音增强/削弱"), sustain=P(0.0, -18, 18, "dB", "延音增强/削弱"))
def _transient(x, sr, p, ctx):
    n = len(x)
    d = _peak1(x)
    f = lambda a, r: 20 * np.log10(_follow(d, _tc(a, n, sr, ctx), _tc(r, n, sr, ctx)) + 1e-5)
    fast = f(0.5, 60.0)
    a = np.clip((fast - f(25.0, 60.0)) / 9, 0, 1)
    s = np.clip((f(0.5, 600.0) - fast) / 12, 0, 1)
    g = np.repeat(_k(p.attack, n, sr), K)[:n] * a + np.repeat(_k(p.sustain, n, sr), K)[:n] * s
    c = _tc(1.0, n, sr, ctx)[0]
    g = sig.lfilter([1 - c], [1, -c], g).astype(np.float32)
    h = min(int(0.0015 * sr), n - 1)    # 增益提前 1.5 ms 到位，第一下也管得住
    g = np.append(g[h:], np.full(h, g[-1], np.float32))
    return _apply_db(x, g, np.zeros(len(_kt(n, sr))))


@fx("deess", "去齿音：齿音出现时动态压低高架，平时完全不动",
    freq=P(6000.0, 2000, 12000, "Hz", "齿音起始频率"), threshold=P(-30.0, -60, 0, "dBFS", "齿音频段阈值"),
    range=P(8.0, 0, 24, "dB", "最多压低多少"))
def _deess(x, sr, p, ctx):
    n = len(x)
    f = _k(p.freq, n, sr)
    d = _peak1(_filt(_filt(x, sr, "hp", f), sr, "hp", f, own=True))
    o = np.full(len(f), 1.0)
    g = _comp_gr(d, _k(p.threshold, n, sr), o * 6, o * 6, _tc(1.0, n, sr, ctx), _tc(50.0, n, sr, ctx), o, 1.0, np.exp(-1 / (0.002 * sr)))
    _log(ctx, "deess", x, g)
    g = np.append(g[::K], g[-1])
    r = _k(p.range, n, sr) + 1e-6
    return _filt(x, sr, "high", f * 0.8, SQ2, -r * np.tanh(-g / r))


@_jit
def _lim_apply(x, g, g0):
    y = np.empty_like(x)
    for i in range(len(x)):
        a = g[i] * (g0[i // K] + (g0[i // K + 1] - g0[i // K]) * (i % K) / K)
        y[i, 0] = x[i, 0] * a
        y[i, 1] = x[i, 1] * a
    return y


@fx("limiter", "真峰值前瞻限幅器",
    gain=P(0.0, -24, 36, "dB", "推入增益"), ceiling=N(-1.0, -24, 0, "dBTP", "真峰值上限"),
    release=N(80.0, 5, 2000, "ms", "恢复时间"), lookahead=N(4.0, 1, 20, "ms", "前瞻"))
def _limiter(x, sr, p, ctx):
    g0 = _db(_k(p.gain, len(x), sr))
    g = _lim_gain(_tp_env(x, _H4, float(_db(p.ceiling) / g0.max() * 0.3)), g0, float(_db(p.ceiling - 0.2)), int(p.lookahead * sr / 1000), np.exp(-1 / (p.release * 1e-3 * sr)))
    _log(ctx, "limiter", x * np.float32(g0.max()), 20 * np.log10(np.maximum(g, 1e-6)))
    return _lim_apply(x, g, g0)


# ───────────────────────── 失真与音色 ─────────────────────────
SAT = {"soft": 0, "tape": 0, "tube": 1, "hard": 2, "fold": 3}


@_jit
def _sumsq(x):
    s = 0.0
    for i in range(len(x)):
        s += x[i, 0] * x[i, 0] + x[i, 1] * x[i, 1]
    return s


def _rms(x):
    return float(np.sqrt(_sumsq(np.ascontiguousarray(x, dtype=np.float32)) / (2 * len(x)) + 1e-15))


def _saturate(x, sr, kind, drive_db):
    """drive_db 控制率；输出按均方根对齐到输入，所以加驱动不会变响"""
    y = x
    if kind == "tape":                  # 预加重：高频先饱和，回放时还原
        y = _filt(y, sr, "high", 4000.0, SQ2, 5.0)
    y = _shaper(y, _db(drive_db) * (1.0 if kind != "tape" else 0.9), SAT[kind], 0.35, _H4)
    if kind == "tape":
        y = _filt(y, sr, "high", 4000.0, SQ2, -5.0)
        y = _filt(_filt(y, sr, "bell", 75.0, 1.0, 1.2), sr, "lp", 18000.0, 0.6, own=True)
    if kind in ("tube", "fold"):
        y = _filt(y, sr, "hp", 12.0)
    r = _rms(x) / _rms(y)
    return y * np.float32(r)


@fx("sat", "饱和/失真，4 倍过采样，自动对齐音量",
    type=E("tape", tuple(SAT), "tape=磁带，tube=电子管(偶次谐波)，soft=柔和，hard=硬削波，fold=波形折叠"),
    drive=P(6.0, -12, 48, "dB", "驱动量"), tone=P(0.0, -12, 12, "dB", "失真后 3.5 kHz 高架，负=更暗"),
    output=P(0.0, -24, 24, "dB", "输出增益"), mix=MIX)
def _sat(x, sr, p, ctx):
    n = len(x)
    y = _saturate(x, sr, p.type, _k(p.drive, n, sr))
    if np.any(_k(p.tone, n, sr)):
        y = _filt(y, sr, "high", 3500.0, SQ2, _k(p.tone, n, sr))
    g = _db(_k(p.output, n, sr))
    return _mix(x, _amp(y, g, g), p.mix, sr)


@fx("exciter", "激励器：只给高频加谐波，增加亮度和存在感",
    freq=P(3500.0, 1000, 12000, "Hz", "从哪里开始激励"), drive=P(12.0, 0, 36, "dB", "谐波量"),
    amount=P(0.2, 0, 1, "", "叠加量，0=原声"))
def _exciter(x, sr, p, ctx):
    n = len(x)
    f = _k(p.freq, n, sr)
    h = _filt(x, sr, "hp", f)
    h = _filt(_saturate(h, sr, "tube", _k(p.drive, n, sr) + 6), sr, "hp", f)
    a = _k(p.amount, n, sr)
    return x + _amp(h, a, a)


@fx("bitcrush", "降位深、降采样率", bits=P(8.0, 1, 16, "bit", "位深"),
    rate=P(12000.0, 200, 48000, "Hz", "采样率"), mix=MIX)
def _bitcrush(x, sr, p, ctx):
    n = len(x)
    return _mix(x, _crush(x, np.minimum(_k(p.rate, n, sr) / sr, 1), 2.0 ** (_k(p.bits, n, sr) - 1)), p.mix, sr)


@fx("ring", "环形调制", freq=P(440.0, 0.1, 10000, "Hz", "载波频率"), mix=MIX)
def _ring(x, sr, p, ctx):
    n = len(x)
    ph = np.interp(np.arange(n), np.arange(0, len(_kt(n, sr))) * K, _phase(p.freq, n, sr, ctx))
    return _mix(x, x * np.sin(2 * np.pi * ph)[:, None].astype(np.float32), p.mix, sr)


@fx("lofi", "低保真：抖晃、底噪、炒豆声、窄带宽、轻微磁带饱和",
    wow=P(0.35, 0, 1, "", "慢速音高漂移，1≈±35 音分"), flutter=P(0.25, 0, 1, "", "快速抖动，1≈±12 音分"),
    noise=P(-58.0, -96, -20, "dBFS", "嘶声电平，-96=无"), crackle=P(0.2, 0, 1, "", "黑胶炒豆声"),
    lowcut=P(90.0, 20, 1000, "Hz", "带宽下限"), highcut=P(7000.0, 1000, 20000, "Hz", "带宽上限"),
    drive=P(4.0, 0, 24, "dB", "磁带饱和"), mix=MIX)
def _lofi(x, sr, p, ctx):
    n = len(x)
    t = _kt(n, sr)
    m = len(t)
    r0 = ctx.rng.uniform(0, 1, 4)
    slow = np.interp(t, np.arange(0, t[-1] + 2, 0.7), ctx.rng.uniform(-1, 1, len(np.arange(0, t[-1] + 2, 0.7))))
    # 延迟量的导数=音高偏移：±c 音分 ⇒ 幅度 = (2^(c/1200)-1)·sr/(2πf)
    amp = lambda c, f: (2 ** (c / 1200) - 1) * sr / (2 * np.pi * f)
    d = _k(p.wow, n, sr) * (amp(24, .55) * np.sin(2 * np.pi * (.55 * t + r0[0])) + amp(10, .21) * slow)
    d = d + _k(p.flutter, n, sr) * (amp(8, 6.3) * np.sin(2 * np.pi * (6.3 * t + r0[1])) + amp(4, 10.7) * np.sin(2 * np.pi * (10.7 * t + r0[2])))
    base = int(np.ceil(np.abs(d).max())) + 4
    y = _vdelay(np.concatenate([x, np.zeros((base, 2), np.float32)]), np.append(d, [d[-1]] * (base // K + 2)) + base,
                np.append(d, [d[-1]] * (base // K + 2)) + base, np.zeros(m + base // K + 2))[base:]
    y = _saturate(y, sr, "tape", _k(p.drive, n, sr))
    a = np.where(_k(p.noise, n, sr) <= -95.9, 0, _db(_k(p.noise, n, sr)))
    if a.any():
        h = _filt(ctx.rng.standard_normal((n, 2), dtype=np.float32), sr, "high", 2500.0, SQ2, -6.0)
        y = y + _amp(h, a, a)
    c = _k(p.crackle, n, sr)
    if c.any():
        z = np.zeros((n, 2), np.float32)
        cnt = ctx.rng.poisson(14 * n / sr)
        i = ctx.rng.integers(0, n, cnt)
        z[i] = (ctx.rng.exponential(0.09, (cnt, 1)) * ctx.rng.choice([-1, 1], (cnt, 1)) * ctx.rng.uniform(.5, 1, (cnt, 2)))
        y = y + _amp(_filt(z, sr, "bp", 2600.0, 0.5), c, c)
    y = _filt(_filt(y, sr, "hp", _k(p.lowcut, n, sr)), sr, "lp", _k(p.highcut, n, sr), own=True)
    return _mix(x, y, p.mix, sr)


# ───────────────────────── 调制 ─────────────────────────
@fx("tremolo", "音量颤动", rate=R("1/8", 0.01, 100, "速率"), depth=P(0.6, 0, 1, "", "深度，1=颤到无声"),
    shape=E("sine", SHAPES, "波形"))
def _tremolo(x, sr, p, ctx):
    n = len(x)
    g = 1 - _k(p.depth, n, sr) * (0.5 - 0.5 * _lfo(p.shape, _phase(p.rate, n, sr, ctx) + (0.25 if p.shape in ("sine", "tri") else 0)))
    return _amp(x, g, g)


@fx("autopan", "自动声像", rate=R("1/2", 0.01, 40, "速率"), depth=P(0.7, 0, 1, "", "左右摆幅"), shape=E("sine", SHAPES, "波形"))
def _autopan(x, sr, p, ctx):
    n = len(x)
    a = (_k(p.depth, n, sr) * _lfo(p.shape, _phase(p.rate, n, sr, ctx)) + 1) * np.pi / 4
    return _amp(x, np.cos(a) * np.sqrt(2), np.sin(a) * np.sqrt(2))


def _moddel(x, sr, dl, dr, fb=0.0):
    """延迟量单位毫秒，控制率"""
    return _vdelay(x, dl * sr / 1000, dr * sr / 1000, np.broadcast_to(np.float64(fb), dl.shape).copy() if np.isscalar(fb) else fb)


@fx("vibrato", "音高颤动（无固定延迟）", rate=R(5.5, 0.05, 20, "速率"), depth=P(20.0, 0, 200, "音分", "单侧幅度"), mix=MIX)
def _vibrato(x, sr, p, ctx):
    n = len(x)
    ph = _phase(p.rate, n, sr, ctx)
    hz = np.maximum(np.gradient(ph) * sr / K, 0.05)
    d = -(2 ** (_k(p.depth, n, sr) / 1200) - 1) / (2 * np.pi * hz) * sr * np.cos(2 * np.pi * ph)
    b = int(np.abs(d).max()) + 4
    d = np.append(d, [d[-1]] * (b // K + 2)) + b
    y = _vdelay(np.concatenate([x, np.zeros((b, 2), np.float32)]), d, d, np.zeros_like(d))[b:]
    return _mix(x, y, p.mix, sr)


@fx("chorus", "合唱：多个声部各自漂移，左右铺开",
    rate=R(0.6, 0.01, 10, "速率"), depth=P(2.5, 0, 12, "ms", "延迟摆幅"), delay=P(14.0, 3, 50, "ms", "基础延迟"),
    voices=N(4, 1, 8, "个", "声部数"), width=P(1.0, 0, 1, "", "声部左右铺开"), mix=P(0.5, 0, 1, "", "干湿比"))
def _chorus(x, sr, p, ctx):
    n = len(x)
    ph, dep, base, w = _phase(p.rate, n, sr, ctx), _k(p.depth, n, sr), _k(p.delay, n, sr), _k(p.width, n, sr)
    V = int(p.voices)
    y = np.zeros_like(x)
    for v in range(V):
        u = v / V
        r = 1 + 0.17 * (v % 3 - 1)      # 声部速率错开，不会同步成一个大颤音
        d = np.maximum(base * (1 + 0.22 * (u - 0.5)) + dep * 0.5 * (np.sin(2 * np.pi * (ph * r + u)) + 0.35 * np.sin(2 * np.pi * (ph * r * 2.7 + u * 3))), 0.2)
        d2 = np.maximum(d + dep * 0.25 * np.sin(2 * np.pi * (ph * r + u + 0.25)), 0.2)
        pan = (2 * (v + 0.5) / V - 1 if V > 1 else 0.0) * w
        a = (pan + 1) * np.pi / 4
        y += _amp(_moddel(x, sr, d, d2), np.cos(a) * np.sqrt(2), np.sin(a) * np.sqrt(2))
    y *= np.float32(1 / np.sqrt(V))
    return _mix(x, _filt(y, sr, "hp", 90.0), p.mix, sr, True)


@fx("flanger", "镶边", rate=R(0.25, 0.01, 10, "速率"), depth=P(3.0, 0, 10, "ms", "扫动范围"), delay=P(0.6, 0.1, 10, "ms", "最短延迟"),
    feedback=P(0.5, -0.95, 0.95, "", "反馈，负值音色更空"), stereo=N(0.25, 0, 0.5, "周", "左右相位差"), mix=P(0.5, 0, 1, "", "干湿比，0.5 最深"))
def _flanger(x, sr, p, ctx):
    n = len(x)
    ph, dep, b = _phase(p.rate, n, sr, ctx), _k(p.depth, n, sr), _k(p.delay, n, sr)
    f = lambda o: b + dep * (0.5 - 0.5 * np.cos(2 * np.pi * (ph + o)))
    return _mix(x, _moddel(x, sr, f(0), f(p.stereo), _k(p.feedback, n, sr)), p.mix, sr)


@fx("phaser", "移相", rate=R(0.4, 0.01, 10, "速率"), center=P(900.0, 100, 8000, "Hz", "扫动中心"),
    depth=P(1.5, 0, 4, "八度", "扫动幅度（±）"), stages=E(6, (2, 4, 6, 8, 12), "全通级数，越多凹陷越多"),
    feedback=P(0.4, 0, 0.95, "", "反馈"), stereo=N(0.15, 0, 0.5, "周", "左右相位差"), mix=P(0.5, 0, 1, "", "干湿比，0.5 最深"))
def _phaser_fx(x, sr, p, ctx):
    n = len(x)
    ph, c, dep = _phase(p.rate, n, sr, ctx), _k(p.center, n, sr), _k(p.depth, n, sr)

    def a(o):
        t = np.tan(np.pi * np.clip(c * 2 ** (dep * np.sin(2 * np.pi * (ph + o))), 30, sr * 0.45) / sr)
        return -(1 - t) / (1 + t)
    fb = _k(p.feedback, n, sr)
    return _mix(x, _phaser(x, a(0), a(p.stereo), fb, int(p.stages)), p.mix, sr)


# ───────────────────────── 延迟与空间 ─────────────────────────
@fx("delay", "延迟/回声；time 走曲线时有磁带式变调",
    time=T("1/8d", 1, 5000, "回声间隔"), feedback=P(0.35, 0, 0.98, "", "反馈，决定回声次数"),
    lowcut=P(180.0, 10, 2000, "Hz", "回声低切，每次反馈都过一遍"), highcut=P(6000.0, 500, 20000, "Hz", "回声高切，同上"),
    pingpong=B(False, "左右交替，第一声在左"), duck=P(0.0, 0, 24, "dB", "原声响时压低回声，间隙里再浮出来"),
    width=P(1.0, 0, 2, "", "回声宽度"), mix=P(0.25, 0, 1, "", "干湿比；挂在发送轨上用 1"))
def _delay(x, sr, p, ctx):
    n = len(x)
    fb = p.feedback
    mx = float(np.max(_k(fb, n, sr)))
    longest = float(np.max(_kms(p.time, n, sr, ctx))) / 1000
    reps = 1 + (np.log(1e-3) / np.log(mx) if mx > 0.01 else 0)
    N_ = n + int(min(longest * reps + 0.05, 20) * sr)
    f1 = lambda v: 1 - np.exp(-2 * np.pi * _k(v, N_, sr) / sr)
    w = _echo(x, N_, _kms(p.time, N_, sr, ctx) * sr / 1000, _k(fb, N_, sr), f1(p.lowcut), f1(p.highcut), p.pingpong)
    if np.any(_k(p.duck, n, sr)):
        e = _follow(_peak1(x), _tc(5.0, n, sr, ctx), _tc(250.0, n, sr, ctx))
        e = _norm(e)[::K]
        m = len(_kt(N_, sr))
        g = _db(-_k(p.duck, N_, sr) * np.concatenate([e, e[-1] * np.exp(-np.arange(m - len(e)) * K / sr / 0.15)]))
        w = _amp(w, g, g)
    if np.any(_k(p.width, n, sr) != 1):
        w = _ms_scale(w, _k(p.width, N_, sr))
    return _mix(x, w, p.mix, sr, True)


# 早期反射窗 ms、反射数、早期/尾音能量比、尾音建立 ms、尾音起点 ms、低频衰减倍数、高频额外变暗、初始高切
ROOMS = {
    "room":      dict(er=28, taps=26, erl=0.9, build=4, start=4, bass=1.0, hf=1.0, top=13000),
    "chamber":   dict(er=22, taps=30, erl=0.5, build=9, start=3, bass=1.05, hf=0.95, top=12000),
    "hall":      dict(er=75, taps=34, erl=0.35, build=38, start=14, bass=1.2, hf=0.9, top=10000),
    "cathedral": dict(er=140, taps=30, erl=0.12, build=110, start=30, bass=1.25, hf=0.75, top=7500),
    "plate":     dict(er=0, taps=0, erl=0.0, build=1.5, start=0, bass=0.85, hf=1.15, top=16000),
    "shimmer":   dict(er=60, taps=24, erl=0.1, build=90, start=10, bass=1.0, hf=1.0, top=11000),
    "spring":    dict(er=0, taps=0, erl=0.0, build=0, start=0, bass=1.0, hf=1.0, top=6000),
}


@lru_cache(maxsize=6)
def reverb_ir(type="hall", sr=SR, decay=2.0, damp=0.4, size=1.0, seed=7):
    """合成脉冲响应 (m,2)，单位能量。尾音是逐频段按各自 RT60 衰减的高斯噪声：密度拉满，没有梳状共振。"""
    c = ROOMS[type]
    rng = np.random.default_rng(seed)
    m = int(sr * (decay * 1.15 * max(c["bass"], 1) + (c["build"] * 4 + c["er"]) * size / 1000 + 0.05))
    N_ = sfft.next_fast_len(m, real=True)
    f = np.maximum(sfft.rfftfreq(N_, 1 / sr), 1.0)
    t = np.arange(m) / sr
    cs = 62.5 * 2.0 ** np.arange(9)
    rt = [decay * (c["bass"] ** min(1, np.log2(500 / q) / 2) if q < 500 else
                   max(0.12, (1 - 0.78 * damp) * c["hf"]) ** (np.log2(q / 1000) / 3) if q > 1000 else 1.0) for q in cs]
    rt = np.minimum(rt, decay * 1.3)
    lf = np.clip(np.log2(f / cs[0]), 0, 8)
    if type == "spring":
        # 弹簧：低频先到、越接近 4.2 kHz 越迟的色散回声串，两根簧长度不同
        ir = np.zeros((m, 2))
        for ch in range(2):
            for d0, a0 in ((0.033 * size, 1.0), (0.041 * size, 0.8)):
                d0 *= 1 + 0.035 * ch
                spec = np.zeros(len(f), complex)
                tau = d0 * (0.55 + 0.45 / np.sqrt(np.maximum(1 - (np.minimum(f, 4150) / 4200) ** 2, 0.02)))
                ph = 2 * np.pi * np.cumsum(tau) * (f[2] - f[1])
                jit = np.interp(lf, np.arange(0, 8.01, 0.25), rng.uniform(-1, 1, 33))
                mag = 1 / (1 + (f / 4300) ** 16) / (1 + (90 / f) ** 4)
                k = 0
                while (2 * k + 1) * d0 < decay * 1.1 and k < 200:
                    spec += a0 * (-1) ** k * 10 ** (-3 * (2 * k + 1) * d0 / decay) * mag * np.exp(-1j * ((2 * k + 1) * ph + k * 0.6 * jit))
                    k += 1
                ir[:, ch] += sfft.irfft(spec, N_)[:m]
        n_ = sfft.irfft(sfft.rfft(rng.standard_normal((N_, 2)), axis=0) * (1 / (1 + (f / 3500) ** 4))[:, None], N_, axis=0)[:m]
        e = np.exp(-6.91 * t / decay) * (1 - np.exp(-t / 0.05))
        n_ *= e[:, None]
        ir = ir / np.sqrt(np.sum(ir ** 2, 0)) + 0.45 * n_ / np.sqrt(np.sum(n_ ** 2, 0))
    else:
        Z = sfft.rfft(rng.standard_normal((N_, 2)), axis=0)
        mid, sd = Z.sum(1) * 0.5, (Z[:, 0] - Z[:, 1]) * 0.5
        sd = sd * (f / (f + 180)) * 1.15        # 低频左右相关，高频完全散开
        Z = np.stack([mid + sd, mid - sd], 1) * (1 / np.sqrt(1 + (f / c["top"]) ** 4))[:, None]
        ir = np.zeros((m, 2))
        for i, r in enumerate(rt):
            w = np.clip(1 - np.abs(lf - i), 0, 1)
            w = np.sin(w * np.pi / 2) ** 2
            ir += sfft.irfft(Z * w[:, None], N_, axis=0)[:m] * np.exp(-6.9078 * t / r)[:, None]
        s = c["start"] * size / 1000
        ir *= np.where(t > s, (1 - np.exp(-np.maximum(t - s, 0) / (c["build"] * size / 1000 / 2.3))) ** 2, 0)[:, None]
        ir /= np.sqrt(np.sum(ir ** 2) / 2)
        if c["taps"]:
            # 早期反射：密度随时间平方增长，每次反射带约 2 ms 扩散，不会听成一串咔哒
            er = np.zeros((m, 2))
            for ch in range(2):
                q = (np.arange(c["taps"]) + rng.uniform(0.1, 0.9, c["taps"])) / c["taps"]
                tt = (0.06 + 0.94 * np.sqrt(q)) * c["er"] * size / 1000
                a = np.exp(-6.9078 * tt / decay) / (1 + tt * 60) * rng.choice([1, 1, 1, -1], c["taps"])
                np.add.at(er[:, ch], np.minimum((tt * sr).astype(int), m - 1), a)
            L = int(0.007 * sr)
            b = rng.standard_normal((L, 2)) * np.exp(-np.arange(L) / (0.0018 * sr))[:, None]
            b[0] += 4
            er = sig.fftconvolve(er, b, axes=0)[:m]
            er = _filt(er.astype(np.float32), sr, "lp", 9000.0, 0.6)
            ir += er * np.sqrt(c["erl"] / (np.sum(er ** 2) / 2 + 1e-12))
    e = min(int(0.05 * sr), m)
    ir[-e:] *= np.linspace(1, 0, e)[:, None] ** 2
    ir = (ir / np.sqrt(np.sum(ir ** 2) / 2)).astype(np.float32)
    ir.flags.writeable = False          # 有缓存，防止被改
    return ir


def _reverb_wet(x, sr, p, ctx):
    ir = reverb_ir(p.type, sr, p.decay, p.damp, p.size)
    a = np.float32(0.2)
    inp = x * (1 - a) + x[:, ::-1] * a      # 保留声源左右位置，同时让两侧都有尾音
    pre = int(_ms(p.predelay, ctx) * sr / 1000)
    w = _fftconv(inp, ir)
    if p.type == "shimmer" and p.shimmer > 0:
        layer = w
        for k in range(2):
            up = _filt(_shift(layer, sr, 1.0, 12.0, False, split=False), sr, "lp", 7000.0)
            layer = _fftconv(up, ir)[:len(w)]
            w = w[:max(len(w), len(layer))]
            w[:len(layer)] += layer * np.float32(p.shimmer * 0.8 ** (k + 1))
    n = len(w)
    if p.mod > 0:                           # 尾音极慢漂移，左右不同步
        t = _kt(n, sr)
        d = lambda q: 1.0 + 0.45 * p.mod * (np.sin(2 * np.pi * (0.43 * t + q)) + 0.6 * np.sin(2 * np.pi * (0.71 * t + 2.3 * q)))
        w = _moddel(w, sr, d(0.0), d(0.31))
    w = _filt(_filt(w, sr, "hp", _k(p.lowcut, n, sr)), sr, "lp", _k(p.highcut, n, sr), 0.6, own=True)
    if np.any(_k(p.width, n, sr) != 1):
        w = _ms_scale(w, _k(p.width, n, sr))
    return np.concatenate([np.zeros((pre, 2), np.float32), w]) if pre else w


_REVERB = dict(
    type=E("hall", tuple(ROOMS), "room=房间，chamber=回声室，hall=音乐厅，cathedral=教堂，plate=板式(明亮即刻)，spring=弹簧，shimmer=尾音叠高八度"),
    decay=N(2.0, 0.1, 20, "s", "混响时间 RT60（中频）"), damp=N(0.4, 0, 1, "", "高频衰减得多快，0=明亮，1=很暗"),
    size=N(1.0, 0.3, 2.5, "", "空间大小：早期反射间距与尾音建立速度"), predelay=T(25.0, 0, 500, "预延迟；20–40 ms 让主角站在混响前面", False),
    lowcut=P(180.0, 10, 2000, "Hz", "湿声低切，防浑"), highcut=P(9000.0, 500, 20000, "Hz", "湿声高切"),
    width=P(1.0, 0, 2, "", "湿声宽度"), mod=N(0.3, 0, 1, "", "尾音漂移，增加流动感"),
    shimmer=N(0.5, 0, 1, "", "高八度层的量（仅 type=shimmer）"))


@fx("reverb", "混响", **_REVERB, mix=P(0.2, 0, 1, "", "干湿比；挂在发送轨上用 1"))
def _reverb(x, sr, p, ctx):
    return _mix(x, _reverb_wet(x, sr, p, ctx), p.mix, sr, True)


@fx("reverse_reverb", "反向混响：尾音倒着涌向每个音头", **_REVERB, mix=P(0.4, 0, 1, "", "干湿比"))
def _reverse_reverb(x, sr, p, ctx):
    w = _reverb_wet(np.ascontiguousarray(x[::-1]), sr, p, ctx)
    return _mix(x, np.ascontiguousarray(w[:len(w)][::-1][-len(x):]), p.mix, sr, True)


@fx("convolve", "用外部脉冲响应文件卷积（空间、箱体、音色染色）", ir=S("", "脉冲响应 wav 路径"),
    predelay=T(0.0, 0, 500, "预延迟", False), length=N(0.0, 0, 30, "s", "截短到多长，0=不截"),
    lowcut=P(20.0, 10, 2000, "Hz", "湿声低切"), highcut=P(20000.0, 500, 22000, "Hz", "湿声高切"), mix=P(0.3, 0, 1, "", "干湿比"))
def _convolve(x, sr, p, ctx):
    import os
    import soundfile as sf
    if not os.path.isfile(p.ir):
        raise FxError(f"convolve.ir={p.ir!r} 找不到文件；要写存在的 wav 路径")
    h, hs = sf.read(p.ir, dtype="float32", always_2d=True)
    h = _stereo(h[:, 0] if h.shape[1] == 1 else h[:, :2])
    if hs != sr:
        g = np.gcd(hs, sr)
        h = sig.resample_poly(h, sr // g, hs // g, axis=0).astype(np.float32)
    if p.length:
        h = h[:int(p.length * sr)] * np.linspace(1, 0, min(len(h), int(p.length * sr)))[:, None] ** 0.5
    w = _fftconv(x, (h / np.sqrt(np.sum(h ** 2) / 2 + 1e-12)).astype(np.float32))
    n = len(w)
    w = _filt(_filt(w, sr, "hp", _k(p.lowcut, n, sr)), sr, "lp", _k(p.highcut, n, sr), own=True)
    pre = int(_ms(p.predelay, ctx) * sr / 1000)
    return _mix(x, np.concatenate([np.zeros((pre, 2), np.float32), w]), p.mix, sr, True)


# ───────────────────────── 时间与切片 ─────────────────────────
@fx("freeze", "频谱冻结：抓住某一刻的音色无限延长",
    at=N(0.0, 0, 36000, "s", "冻结哪一刻，秒数或曲中位置如 \"A:2\""), dur=N(4.0, 0.1, 600, "s", "延长多久"),
    fade=T(200.0, 5, 10000, "淡入淡出", False), size=E(8192, (2048, 4096, 8192, 16384), "分析窗，越大越平滑"),
    mix=P(1.0, 0, 1, "", "冻结段内的干湿比"))
def _freeze(x, sr, p, ctx):
    W, H = int(p.size), int(p.size) // 4
    i = int(p.at * sr)
    seg = np.zeros((W, 2), np.float32)
    s = x[max(0, i - W // 4):max(0, i - W // 4) + W]
    if len(s) < 256:
        raise FxError(f"freeze.at={p.at:g} 秒处没有声音，音频只有 {len(x) / sr:.2f} 秒")
    seg[:len(s)] = s
    win = np.hanning(W)[:, None]
    M = np.abs(sfft.rfft(seg * win, axis=0))
    L = int(p.dur * sr)
    y = np.zeros((L + 2 * W, 2), np.float32)
    for o in range(0, L + W, H):
        ph = ctx.rng.uniform(0, 2 * np.pi, (len(M), 1)) + np.array([[0, 1.0]]) * ctx.rng.uniform(-.6, .6, (len(M), 1))
        y[o:o + W] += sfft.irfft(M * np.exp(1j * ph), W, axis=0) * win
    y = y[W:W + L]
    y *= np.float32(_rms(s) / _rms(y))
    f = min(int(_ms(p.fade, ctx) * sr / 1000), L // 2)
    env = np.ones(L)
    env[:f] = np.sin(np.linspace(0, np.pi / 2, f)); env[-f:] = np.cos(np.linspace(0, np.pi / 2, f))
    n = max(len(x), i + L)
    m = np.zeros(n)
    m[i:i + L] = env * np.interp(np.arange(L) / sr + p.at, *curve(p.mix).T)
    out = np.zeros((n, 2), np.float32)
    out[:len(x)] = x
    out *= np.sqrt(1 - np.minimum(m, 1) ** 2)[:, None].astype(np.float32)
    out[i:i + L] += y * m[i:i + L, None].astype(np.float32)
    return out


@fx("granular", "颗粒化：把声音打碎成云雾",
    grain=P(90.0, 5, 1000, "ms", "颗粒长度"), density=P(4.0, 0.5, 32, "层", "平均同时有几个颗粒"),
    jitter=P(80.0, 0, 5000, "ms", "取样位置随机偏移"), pitch=P(0.0, -36, 36, "半音", "移调"),
    pitch_spread=P(0.0, 0, 12, "半音", "移调随机范围"), spread=P(0.7, 0, 1, "", "左右散开"),
    reverse=N(0.0, 0, 1, "", "倒放颗粒的比例"), mix=MIX)
def _granular(x, sr, p, ctx):
    n = len(x)
    at = lambda v, t: sample_curve(v, t) if not np.isscalar(v) else np.full(len(t), v)
    t = [0.0]
    g0, d0 = curve(p.grain), curve(p.density)
    while t[-1] < n / sr:
        t.append(t[-1] + np.interp(t[-1], *g0.T) / 1000 / np.interp(t[-1], *d0.T))
    t = np.array(t)
    G = len(t)
    r = ctx.rng
    size = np.maximum(at(p.grain, t) * sr / 1000, 16)
    start = (t + r.uniform(-.3, .3, G) * at(p.grain, t) / 1000 / at(p.density, t)) * sr - size / 2
    rate = 2 ** ((at(p.pitch, t) + r.uniform(-1, 1, G) * at(p.pitch_spread, t)) / 12)
    src = start + size / 2 + r.uniform(-1, 1, G) * at(p.jitter, t) * sr / 1000
    rev = r.uniform(0, 1, G) < p.reverse
    src = np.where(rev, src + size * rate / 2, src - size * rate / 2)
    a = (r.uniform(-1, 1, G) * at(p.spread, t) + 1) * np.pi / 4
    k = 1 / np.sqrt(np.maximum(at(p.density, t), 1) * 0.375)
    y = _grains(x, n, start, src, size, np.where(rev, -rate, rate), np.cos(a) * np.sqrt(2) * k, np.sin(a) * np.sqrt(2) * k)
    return _mix(x, y, p.mix, sr)


def _fade_edges(y, f):
    f = min(f, len(y) // 2)
    if f > 0:
        r = np.linspace(0, 1, f, dtype=np.float32)[:, None]
        y[:f] *= r
        y[-f:] *= r[::-1]
    return y


@fx("stutter", "口吃：每个周期里取一小片连续重复",
    slice=T("1/16", 5, 4000, "切片长度", False), every=T("1/1", 20, 60000, "多久来一次", False),
    start=N(3.0, 0, 64, "拍", "周期内第几拍开始重复"), repeats=N(4, 1, 64, "次", "重复次数"),
    decay=N(0.0, 0, 24, "dB", "每次重复减弱多少"), pitch=N(0.0, -12, 12, "半音", "每次重复移调多少"), mix=MIX)
def _stutter(x, sr, p, ctx):
    n = len(x)
    y = x.copy()
    for t0 in _grid(p.every, ctx, n / sr, p.start):
        q0 = float(_t2b(ctx, t0))
        u, q = _note_beats(p.slice) if isinstance(p.slice, str) else ("ms", p.slice)
        a = int(round(t0 * sr))
        if a < 0 or a >= n:
            continue
        for r in range(int(p.repeats)):
            s = int(round((float(_b2t(ctx, q0 + r * q)) if u == "b" else t0 + r * q / 1000) * sr))
            e = min(n, int(round((float(_b2t(ctx, q0 + (r + 1) * q)) if u == "b" else t0 + (r + 1) * q / 1000) * sr)))
            if e <= s:
                break
            pos = a + np.arange(e - s) * 2.0 ** (r * p.pitch / 12)
            pos[pos > a + (e - s)] = -9
            y[s:e] = _fade_edges(_read(x, pos), int(0.002 * sr)) * np.float32(_db(-p.decay * r))
    return _mix(x, y, p.mix, sr)


@fx("trancegate", "节奏门：按字符串节奏型开关",
    pattern=S("x.x.x.xx", "x=开，.或-=关，1-9=电平(9 最响)，_=延续上一格不重新起"), step=T("1/16", 5, 4000, "一格多长", False),
    attack=P(2.0, 0.1, 200, "ms", "开的用时"), release=P(25.0, 0.1, 1000, "ms", "关的用时"),
    length=N(0.9, 0.05, 1, "", "每格开多久"), depth=P(1.0, 0, 1, "", "关时压掉多少，1=无声"), swing=N(0.0, 0, 0.5, "", "偶数格推迟"))
def _trancegate(x, sr, p, ctx):
    pat = p.pattern.replace(" ", "").replace("|", "").lower()
    bad = sorted(set(pat) - set("x.-_123456789"))
    if bad or not pat:
        raise FxError(f"trancegate.pattern={p.pattern!r} 含无效字符 {''.join(bad)!r}；只能用 x . - _ 和 1-9，空格与 | 可作分隔")
    n = len(x)
    lv = [1.0 if c == "x" else int(c) / 9 if c.isdigit() else -1.0 if c == "_" else 0.0 for c in pat]
    g = _grid(p.step, ctx, n / sr + 1)
    tgt = np.zeros(len(_kt(n, sr)))
    prev = 0.0
    for i in range(len(g) - 1):
        d = g[i + 1] - g[i]
        a = g[i] + (d * p.swing if i % 2 else 0)
        b = g[i + 1] + (d * p.swing if i % 2 == 0 else 0)
        v = lv[i % len(lv)]
        tie = v < 0
        v = prev if tie else v
        prev = v
        nxt = lv[(i + 1) % len(lv)] < 0
        s0, s1 = int(a * sr / K + 0.5), int((b if nxt else a + (b - a) * p.length) * sr / K + 0.5)
        tgt[max(s0, 0):max(s1, 0)] = v
    e = _follow(np.repeat(tgt.astype(np.float32), K)[:n], _tc(_scale(p.attack, 0.35), n, sr, ctx), _tc(_scale(p.release, 0.35), n, sr, ctx))
    e = np.append(e[::K], e[-1])
    a = 1 - _k(p.depth, n, sr) * (1 - e)
    return _amp(x, a, a)


def _scale(v, k):
    return v * k if np.isscalar(v) else np.column_stack([v[:, 0], v[:, 1] * k])


@fx("tape_stop", "磁带停转/起转：音高和速度一起掉到零或从零拉起",
    at=N(0.0, 0, 36000, "s", "开始时刻，秒数或曲中位置如 \"A:4.3\""), dur=T("1/2", 20, 20000, "停转用时", False),
    mode=E("stop", ("stop", "start"), "stop=停转，start=起转（在 at+dur 处恢复正常）"),
    shape=N(1.0, 0.3, 4, "", "减速曲线，>1 先慢后快"), resume=N(0.0, 0, 36000, "s", "停转后从哪一刻接回原声（秒数或位置），0=不接回"))
def _tape_stop(x, sr, p, ctx):
    n = len(x)
    a = int(p.at * sr)
    L = min(int(float(_span(p.dur, ctx, p.at + (0.0 if p.mode == "start" else 1e-3))) * sr / 1000), n - a)
    if L <= 16:
        raise FxError(f"tape_stop.at={p.at:g} 秒太靠后，音频只有 {n / sr:.2f} 秒")
    u = np.arange(L) / L
    y = x.copy()
    if p.mode == "stop":
        sp = 1 - u ** p.shape
        y[a:a + L] = _read(x, a + np.cumsum(sp) - sp[0]) * (np.minimum(1, sp * 12)[:, None]).astype(np.float32)
        e = int(p.resume * sr) if p.resume else n
        if p.resume and e < a + L:
            raise FxError(f"tape_stop.resume={p.resume:g} 早于停转结束 {(a + L) / sr:.2f} 秒")
        y[a + L:e] = 0
        if e < n:
            f = min(int(0.003 * sr), n - e)
            y[e:e + f] *= np.linspace(0, 1, f, dtype=np.float32)[:, None]
    else:
        sp = 1 - (1 - u) ** p.shape
        c = np.cumsum(sp)
        y[a:a + L] = _read(x, a + L + c - c[-1]) * np.minimum(1, sp * 12)[:, None].astype(np.float32)
        y[:a] = 0
    return y


@fx("reverse", "倒放", every=T(0.0, 0, 60000, "每隔多长倒放一段，0=整段", False), mix=MIX)
def _reverse(x, sr, p, ctx):
    if p.every == 0:
        return _mix(x, np.ascontiguousarray(x[::-1]), p.mix, sr)
    g = np.unique(np.clip(np.round(_grid(p.every, ctx, len(x) / sr) * sr).astype(int), 0, len(x)))
    y = x.copy()
    for a, b in zip(g[:-1], g[1:]):
        y[a:b] = _fade_edges(x[a:b][::-1].copy(), int(0.003 * sr))
    return _mix(x, y, p.mix, sr)


# ── 变速与移调：打击成分和持续成分分开处理（中值滤波分离；持续部分用锁相声码器，打击部分用短窗叠加）
_PV, _PH = 4096, 1024


@_jit
def _median(a, w):
    """沿最后一维的滑动中值（窗 w，奇数）"""
    y = np.empty_like(a)
    h, buf = w // 2, np.empty(w, a.dtype)
    for r in range(a.shape[0]):
        n = a.shape[1]
        for i in range(n):
            k = 0
            for j in range(max(0, i - h), min(n, i + h + 1)):       # 插入排序：窗小，够快
                v, q = a[r, j], k
                while q > 0 and buf[q - 1] > v:
                    buf[q] = buf[q - 1]; q -= 1
                buf[q] = v; k += 1
            y[r, i] = buf[k // 2]
    return y


def _percussive(x):
    """x 里的打击成分；持续成分 = x - 它"""
    W, H = 1024, 256
    win = np.hanning(W + 1)[:W].astype(np.float32)
    z = np.concatenate([np.zeros((W, 2), np.float32), x, np.zeros((2 * W, 2), np.float32)])
    fr = np.lib.stride_tricks.sliding_window_view(z, W, axis=0)[::H]
    y = np.zeros_like(z)
    B, G = 1024, 8
    for a in range(0, len(fr), B):                                  # 分块，前后多看 G 帧给中值用
        i0, i1 = max(0, a - G), min(len(fr), a + B + G)
        S = sfft.rfft(fr[i0:i1] * win, axis=2)
        M = np.abs(S).sum(1)
        keep = _median(M, 17) > _median(np.ascontiguousarray(M.T), 17).T
        S *= keep[:, None]
        f = sfft.irfft(S, W, axis=2).astype(np.float32) * win / 1.5
        for k in range(a, min(a + B, len(fr))):
            y[k * H:k * H + W] += f[k - i0].T
    return y[W:W + len(x)]


@_jit
def _lock(X, Xb, Yp, top):
    """相位锁定：每个谱峰带着周围的频点一起转，保住波形和左右关系。X、Xb：本帧与早一跳的帧 (帧, 2, 频点)；Yp：上一输出帧"""
    F, _, B = X.shape
    mag, pk = np.empty(B), np.empty(B, np.int64)
    for f in range(F):
        for b in range(B):
            mag[b] = X[f, 0, b].real ** 2 + X[f, 0, b].imag ** 2 + X[f, 1, b].real ** 2 + X[f, 1, b].imag ** 2
        n = 0
        for b in range(2, B - 2):
            m = mag[b]
            if m > mag[b - 1] and m >= mag[b + 1] and m > mag[b - 2] and m >= mag[b + 2]:
                pk[n] = b; n += 1
        if n == 0:
            pk[0] = 0; n = 1
        lo = 0
        for q in range(n):
            p = pk[q]
            hi = B if q == n - 1 else (p + pk[q + 1]) // 2 + 1
            c = 0 if abs(X[f, 0, p]) >= abs(X[f, 1, p]) else 1
            z = Yp[c, p] * np.conj(Xb[f, c, p])
            m = abs(z)
            z = z / m if m > 1e-9 else 1.0 + 0j
            for b in range(lo, hi):
                g = z if b < top[f] else 0j
                X[f, 0, b] *= g; X[f, 1, b] *= g
            lo = hi
        Yp[:] = X[f]


def _pv(x, pos, ratio, formant):
    """锁相声码器：输出第 i 个样本对应 x 的 pos[i] 处；之后会按 ratio 倍速读取，所以先去掉读取时会混叠的频率"""
    W, H = _PV, _PH
    win = np.hanning(W + 1)[:W].astype(np.float32)
    z = np.concatenate([np.zeros((W + H, 2), np.float32), x, np.zeros((W + H, 2), np.float32)])
    o = np.arange(0, len(pos) + W, H)
    c = np.round(np.interp(o, np.arange(len(pos)), pos)).astype(int) + H + W // 2      # 帧起点（z 的下标）
    r = np.interp(o, np.arange(len(pos)), ratio)
    c = np.clip(c, H, len(z) - W)
    top = np.minimum(W // 2 + 1, (W / 2 * .97 / np.maximum(r, 1)).astype(int) + 1)
    y = np.zeros((len(o) * H + W, 2), np.float32)
    Yp, fq = np.zeros((2, W // 2 + 1), np.complex128), np.arange(W // 2 + 1)
    for a in range(0, len(o), 64):
        s = c[a:a + 64]
        get = lambda d: sfft.rfft(np.stack([z[i - d:i - d + W] for i in s]).transpose(0, 2, 1) * win, axis=2).astype(np.complex128)
        X = get(0)
        g = None
        if formant and np.any(np.abs(r[a:a + 64] - 1) > 1e-4):      # 谱包络（倒谱平滑）留在原处
            cep = sfft.irfft(np.log(np.abs(X).sum(1) + 1e-6), W, axis=1)
            cep[:, 60:W - 59] = 0
            env = sfft.rfft(cep, axis=1).real
            g = np.exp(np.clip(np.stack([np.interp(fq * q, fq, e) - e for q, e in zip(r[a:a + 64], env)]), -1.4, 1.4))
            E2 = (np.abs(X) ** 2).sum(1)
            g *= np.sqrt(E2.sum(1) / ((E2 * g * g).sum(1) + 1e-20))[:, None]      # 每帧能量不变
        _lock(X, get(H), Yp, top[a:a + 64])
        if g is not None: X = X * g[:, None]
        f = sfft.irfft(X, W, axis=2).astype(np.float32) * win / 1.5
        for k in range(len(s)):
            y[(a + k) * H:(a + k) * H + W] += f[k].T
    return y[W // 2:W // 2 + len(pos)]


@_jit
def _ola(x, pos, W):
    """短窗叠加：起音原样搬到新位置"""
    H, n, m = W // 2, len(x), len(pos)
    y = np.zeros((m, 2), np.float32)
    for k in range(-1, m // H + 2):
        i = min(max(k * H, 0), m - 1)
        s = int(np.round(pos[i])) + (k * H - i)
        for j in range(-H, H):
            a, b = s + j, k * H + j
            if 0 <= a < n and 0 <= b < m:
                w = 0.5 + 0.5 * np.cos(np.pi * j / H)
                y[b, 0] += x[a, 0] * w; y[b, 1] += x[a, 1] * w
    return y


def _shift(x, sr, speed, semis, formant, split=True):
    """变速、移调；speed 与 semis 是标量或沿 x 时间的曲线。输出长度 = ∫dt/speed"""
    n = len(x)
    c = lambda v: np.full(n, float(v)) if np.isscalar(v) else sample_curve(v, np.arange(n) / sr)
    sp, se = c(speed), c(semis)
    t = np.concatenate([[0], np.cumsum(1 / sp)])
    m = int(round(t[-1]))
    src = np.interp(np.arange(m), t, np.arange(n + 1))              # 输出样本 → 原样本
    r = 2 ** (np.interp(src, np.arange(n), se) / 12)
    v = np.concatenate([[0], np.cumsum(r)[:-1]])                    # 先拉长 r 倍，再按 r 倍速读回来
    g = np.arange(int(v[-1]) + 4)
    pos, ratio = np.interp(g, v, src), np.interp(g, v, r)
    hit = _percussive(x) if split else None
    y = _read(_pv(x if hit is None else x - hit, pos, ratio, formant), v)
    if hit is not None:
        if formant: y += _ola(hit, src, 256)                        # 保持共振峰时，没有音高的打击声不用移
        else:
            h = _ola(hit, pos, 256)
            if r.max() > 1: h = _filt(_filt(h, sr, "lp", sr * .45 / r.max(), 0.54), sr, "lp", sr * .45 / r.max(), 1.31, own=True)
            y += _read(h, v)
    return y


@fx("pitchshift", "移调，时长不变", semis=P(0.0, -36, 36, "半音", "移多少，可带小数"),
    formant=B(True, "保持共振峰，人声移调不变尖"), mix=MIX)
def _pitchshift(x, sr, p, ctx):
    if np.isscalar(p.semis) and p.semis == 0:
        return x
    y = _shift(x, sr, 1.0, p.semis, p.formant)
    return _mix(x, y, p.mix, sr)


@fx("timestretch", "变速不变调；输出长度会变", speed=P(1.0, 0.1, 8, "倍", "播放速度，2=快一倍"))
def _timestretch(x, sr, p, ctx):
    return x if np.isscalar(p.speed) and p.speed == 1 else _shift(x, sr, p.speed, 0.0, True)


@fx("vocoder", "声码器：本轨做调制（人声、鼓），side 轨做载波（合成器）",
    side=S("", "载波轨名（必填），泛音越丰富越清楚"), bands=N(24, 4, 48, "段", "频段数，越多咬字越清楚"),
    low=N(90.0, 40, 1000, "Hz", "最低频段"), high=N(9000.0, 2000, 16000, "Hz", "最高频段"),
    attack=N(3.0, 0.1, 100, "ms", "包络起"), release=N(25.0, 1, 1000, "ms", "包络落"),
    formant=N(0.0, -12, 12, "半音", "共振峰移动"), hiss=P(0.25, 0, 1, "", "保留原声高频齿音"), mix=MIX)
def _vocoder(x, sr, p, ctx):
    if not p.side:
        raise FxError(f"vocoder 要写 side=载波轨名。可用轨：{', '.join(ctx.side) or '（无）'}")
    n = len(x)
    c = _side(ctx, p.side, n, "vocoder")
    m = x.mean(1)
    B_ = int(p.bands)
    f = np.geomspace(p.low, p.high, B_)
    Q = 1.1 / (2 ** (np.log2(p.high / p.low) / (B_ - 1) / 2) - 2 ** (-np.log2(p.high / p.low) / (B_ - 1) / 2))
    at, rl = np.exp(-1 / (p.attack * 1e-3 * sr)), np.exp(-1 / (p.release * 1e-3 * sr))
    sh = 2 ** (p.formant / 12)
    outs = [np.zeros((n, 2), np.float32) for _ in range(4)]

    def work(w):
        for i in range(w, B_, 4):
            _band_env(m, c, np.tan(np.pi * f[i] / sr), np.tan(np.pi * min(f[i] * sh, sr * .45) / sr), 1 / Q, at, rl, outs[w])
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(work, range(4)))
    y = outs[0] + outs[1] + outs[2] + outs[3]
    y *= np.float32(_rms(x) / _rms(y))
    h = _k(p.hiss, n, sr)
    return _mix(x, y + _amp(_filt(_filt(x, sr, "hp", 6000.0), sr, "hp", 6000.0, own=True), h, h), p.mix, sr)


# ───────────────────────── 尾巴有多长 ─────────────────────────
def tail_of(name, p, ctx=None):
    """一个效果在声源停下后还会响多少秒（衰减 70 dB 为止）"""
    c = _fix_ctx(ctx); g = lambda k: p.get(k, FX[name].params[k].default)
    top = lambda v: float(np.max(curve(v)[:, 1])) if not isinstance(v, str) else float(np.max(_span(v, c, c.beats if len(c.beats) > 1 else 0.0)))
    if "mix" in FX[name].params and np.isscalar(g("mix")) and g("mix") == 0:
        return 0.0
    if name in ("reverb", "reverse_reverb"):
        return top(g("decay")) * 1.3 * 7 / 6 + top(g("predelay")) / 1000 + 0.2 * g("size")
    if name == "delay":
        f = min(top(g("feedback")), 0.98)
        return min(top(g("time")) / 1000 * (1 + (np.log(10 ** -3.5) / np.log(f) if f > 0.01 else 0)), 30.0)
    if name == "convolve":
        return (g("length") or 6.0) + top(g("predelay")) / 1000
    return 0.0


# ───────────────────────── 响度与母带 ─────────────────────────
def _kcoef(sr):
    """BS.1770 K 计权两级双二阶：b0 b1 b2 a1 a2"""
    f0, G, Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = np.tan(np.pi * f0 / sr); V = 10 ** (G / 20); Vb = V ** 0.4996667741545416
    a0 = 1 + k / Q + k * k
    s1 = [(V + Vb * k / Q + k * k) / a0, 2 * (k * k - V) / a0, (V - Vb * k / Q + k * k) / a0, 2 * (k * k - 1) / a0, (1 - k / Q + k * k) / a0]
    f0, Q = 38.13547087602444, 0.5003270373238773
    k = np.tan(np.pi * f0 / sr); a0 = 1 + k / Q + k * k
    return np.array([s1, [1, -2, 1, 2 * (k * k - 1) / a0, (1 - k / Q + k * k) / a0]])


@_jit
def _kenergy(x, g, g0, co, h):
    """K 计权后每 h 样本的均方（两声道相加）；g、g0 为限幅增益，长度 0 表示不加"""
    n = len(x)
    m = max(1, n // h)
    e = np.zeros(m)
    z = np.zeros((2, 2, 2))
    for i in range(min(n, m * h)):
        a = 1.0 if len(g) == 0 else g[i] * (g0[i // K] + (g0[i // K + 1] - g0[i // K]) * (i % K) / K)
        for c in range(2):
            v = x[i, c] * a + 1e-18
            for q in range(2):
                y = co[q, 0] * v + z[c, q, 0]
                z[c, q, 0] = co[q, 1] * v - co[q, 3] * y + z[c, q, 1]
                z[c, q, 1] = co[q, 2] * v - co[q, 4] * y
                v = y
            e[i // h] += v * v
    return e / min(h, n)


_NO = np.zeros(0, np.float32), np.zeros(0)


def _blocks(x, sr, win=0.4, g=_NO):
    """滑动窗口 K 计权均方，步长 0.1 秒"""
    e = _kenergy(x, g[0], g[1], _kcoef(sr), int(0.1 * sr))
    w = min(int(round(win * 10)), len(e))
    return np.convolve(e, np.ones(w) / w, "valid") + 1e-15


def _gated(b):
    L = lambda e: -0.691 + 10 * np.log10(e)
    b = b[L(b) > -70]
    if not len(b):
        return -70.0
    return float(L(np.mean(b[L(b) > L(np.mean(b)) - 10])))


def lufs(x, sr=SR):
    """综合响度 LUFS"""
    return _gated(_blocks(_stereo(x), sr))


def true_peak(x):
    """真峰值 dBTP（4 倍过采样）"""
    x = _stereo(x)
    return float(20 * np.log10(_tp_env(x, _H4, float(np.abs(x).max()) * 0.3).max() + 1e-9))


def lra(x, sr=SR):
    """响度范围 LU"""
    b = -0.691 + 10 * np.log10(_blocks(_stereo(x), sr, 3.0))
    b = b[b > -70]
    b = b[b > 10 * np.log10(np.mean(10 ** (b / 10))) - 20] if len(b) else b
    return float(np.percentile(b, 95) - np.percentile(b, 10)) if len(b) > 1 else 0.0


_OCT = 31.25 * 2.0 ** np.arange(10)
# 各倍频程目标电平（dB，相对）：31 63 125 250 500 1k 2k 4k 8k 16k
_T = {"neutral": [-9, -1, 0, -2, -4, -6, -8, -11, -15, -22], "modern": [-6, 1, 0, -3.5, -5.5, -7, -8.5, -11, -14, -20],
      "bass": [-3, 3, 0, -4.5, -7, -8.5, -10, -12, -14.5, -20], "warm": [-11, -2, 0, -1, -3, -6, -10, -14.5, -20, -30],
      "classical": [-14, -5, -1, 0, -1.5, -4, -8, -13, -20, -30]}


def _M(doc, plr, target, match, glue, ratio, mb, sat, width=1.0, gr=6.0, mono=100.0, clip=0.0):
    return dict(doc=doc, plr=plr, target=target, match=match, glue=glue, ratio=ratio, mb=mb, sat=sat, width=width, gr=gr, mono=mono, clip=clip)


# glue=总线压缩目标压缩量 dB；mb=多段压缩混合比；gr=限幅器在 99.5 分位上最多压多少 dB；clip=限幅前最多削掉多少 dB 瞬态尖峰
MASTER = {
    "transparent": _M("只做安全处理与限幅，不改音色", 9, "neutral", 0.0, 0.0, 1.0, 0.0, None, gr=5, mono=60),
    "pop":         _M("清晰、密实、低频收紧", 8, "modern", 0.45, 1.8, 2.0, 0.35, ("tape", -3.0), clip=2.5),
    "rock":        _M("中频有劲，总线压缩明显", 8, "modern", 0.35, 2.2, 2.5, 0.3, ("tube", -2.0), clip=3.0),
    "edm":         _M("低频大，响度高", 6.5, "bass", 0.45, 1.5, 2.0, 0.5, ("soft", 0.0), 1.06, 7.5, 130, 3.5),
    "hiphop":      _M("超低频厚，人声靠前", 7.5, "bass", 0.4, 1.6, 2.0, 0.35, ("tape", 0.0), 1.0, 7, 120, 3.0),
    "lofi":        _M("暗、软、暖", 9, "warm", 0.5, 2.5, 2.5, 0.2, ("tape", 3.0), 0.95, 5, clip=2.0),
    "ambient":     _M("保留动态与空气感", 11, "neutral", 0.25, 0.8, 1.5, 0.0, ("tape", -8.0), 1.08, 3, 80),
    "jazz":        _M("自然、温暖，动态大", 11, "warm", 0.2, 0.8, 1.5, 0.0, ("tape", -6.0), 1.0, 3, 70),
    "orchestral":  _M("动态优先，几乎不压", 13, "classical", 0.15, 0.0, 1.0, 0.0, None, 1.0, 2.5, 60),
}


def _octaves(x, sr):
    """倍频程平均电平 dB（只统计有声段）"""
    f, P_ = sig.welch(x.mean(1) if x.ndim == 2 else x, sr, nperseg=8192)
    return np.array([10 * np.log10(np.sum(P_[(f >= c / SQ2 / 2) & (f < c * np.sqrt(2))]) + 1e-15) for c in _OCT])


def master(x, sr=SR, lufs=-14.0, tp=None, chain="pop"):
    """母带：清理 → 频谱平衡 → 多段/总线压缩 → 饱和 → 限幅到目标响度。
    响度受两条底线约束：PLR 不低于风格下限、限幅压缩量不超过风格上限；够不着时宁可低一点并在报告里说明。"""
    if chain not in MASTER:
        raise FxError(f"母带链 {chain!r} 不存在{_near(chain, MASTER)}。可选：{', '.join(MASTER)}")
    if not -40 <= lufs <= -5:
        raise FxError(f"lufs={lufs} 超出范围 -40..-5；流媒体常用 -14，俱乐部 -8")
    if tp is None:
        tp = -2.0 if lufs > -14 else -1.0                   # Spotify：响于 -14 LUFS 的母带真峰低于 -2，免得有损编码后过载
    if not -9 <= tp <= 0:
        raise FxError(f"tp={tp} 超出范围 -9..0 dBTP；流媒体常用 -1")
    c = MASTER[chain]
    x = _stereo(x)
    if not np.all(np.isfinite(x)):
        raise FxError("输入含 NaN/inf，先查哪一轨出了问题")
    n = len(x)
    L0 = globals()["lufs"](x, sr)
    if L0 <= -69:
        return x.copy(), dict(chain=chain, lufs=L0, note="输入几乎无声，未处理")
    rep = dict(chain=chain, in_lufs=round(L0, 2), in_tp=round(true_peak(x), 2))
    y = x * np.float32(_db(-20 - L0))                       # 统一到 -20 LUFS 再处理，阈值才有意义
    y = apply("eq", y, sr, {"lowcut": 22.0 if chain != "orchestral" else 18.0, "lowcut_slope": 12})
    y = apply("mono_below", y, sr, {"freq": c["mono"]})
    if c["match"]:
        o = _octaves(y, sr)
        t = np.array(_T[c["target"]], float)
        d = t - o
        use = o > o.max() - 40                              # 没内容的频段不去硬提
        d = np.where(use, d - np.median(d[use]), 0) * c["match"]
        d = np.clip(np.convolve(np.pad(d, 1, "edge"), [.2, .6, .2], "valid"), -3.0, 2.0)
        d[0] = min(d[0], 0.0)                               # 31 Hz 只减不加，提它只会吃掉余量
        rep["eq_db"] = {int(f): round(float(v), 1) for f, v in zip(_OCT, d)}
        N_ = 8192
        f = np.fft.rfftfreq(N_, 1 / sr)
        g = np.interp(np.log2(np.maximum(f, 10)), np.log2(_OCT), d)
        h = np.roll(np.fft.irfft(_db(g), N_), N_ // 2) * np.hanning(N_)
        y = _fftconv(y, np.repeat(h[:, None], 2, 1))[N_ // 2:N_ // 2 + n]
    if c["mb"]:
        o = {b: 20 * np.log10(_rms(z) + 1e-9) for b, z in (("low", _filt(y, sr, "lp", 160.0)), ("mid", _filt(y, sr, "bp", 700.0, 0.35)), ("high", _filt(y, sr, "hp", 3500.0)))}
        y = apply("multiband", y, sr, {**{f"{b}_thr": float(np.clip(v + 3, -59, 0)) for b, v in o.items()}, **{f"{b}_ratio": 1 + r * c["mb"] for b, r in (("low", 2.0), ("mid", 1.2), ("high", 1.2))},
                                       "attack": 20.0, "release": 150.0})
    if c["glue"]:
        lv = 10 * np.log10(np.percentile(_blocks(y, sr), 90) / 2)
        # 由目标压缩量反推阈值：GR = over*(1-1/ratio)
        th = float(np.clip(lv - c["glue"] / (1 - 1 / c["ratio"]), -59, 0))
        y = apply("comp", y, sr, {"threshold": th, "ratio": c["ratio"], "attack": 30.0, "release": 180.0, "knee": 8.0, "sc_lowcut": 90.0})
    if c["sat"]:
        pk = float(np.percentile(_peak1(y)[::7], 99.5)) + 1e-6
        y = y * np.float32(0.5 / pk)                        # 常见峰值处才碰到弯曲段
        y = apply("sat", y, sr, {"type": c["sat"][0], "drive": c["sat"][1]})
    if c["width"] != 1:
        y = apply("width", y, sr, {"width": c["width"]})
        y = apply("mono_below", y, sr, {"freq": c["mono"]})
    if c["clip"]:                                           # 只碰最尖的 0.3% 样本，听感上几乎没有代价，换来限幅器少干活
        q = _peak1(y)
        th = max(float(np.percentile(q[::5], 99.7)), float(q.max() * _db(-c["clip"])))
        y = _shaper(y / np.float32(th), np.ones(n // K + 2), 4, 0.0, _H4) * np.float32(th)
    # ── 限幅：峰值包络只算一次，对推入增益做割线迭代
    pk = _tp_env(y, _H4, float(np.abs(y).max()) * 0.05)
    want = min(lufs, tp - c["plr"])
    ceil, la, rel = float(_db(tp - 0.3)), int(0.004 * sr), np.exp(-1 / (0.09 * sr))
    o = np.ones((n + K - 1) // K + 1)

    def trial(db):
        g = _lim_gain(pk, o * _db(db), ceil, la, rel)
        return g, _gated(_blocks(y, sr, 0.4, (g, o * _db(db)))), float(-20 * np.log10(np.percentile(g[::16], 0.5)))
    db = want - _gated(_blocks(y, sr))
    lo, hi, why = -60.0, None, "响度达标"
    for _ in range(9):
        g, L, red = trial(db)
        if red > c["gr"]:                                   # 压过头：退
            hi, why = db, f"再推限幅会超过 {c['gr']} dB，停在这里"
            db = db - max(0.25, (red - c["gr"]) * 0.8) if lo < db - 6 else (lo + db) / 2
            continue
        lo = max(lo, db)
        if abs(L - want) < 0.05 or (hi is not None and hi - db < 0.15):
            break
        step = want - L
        db = db + step * 1.15 if hi is None else min(db + step * 1.15, (db + hi) / 2)
    out = _lim_apply(y, g, o * _db(db))
    t1 = true_peak(out)
    if t1 > tp:
        out *= np.float32(_db(tp - t1))
    L1, t1 = globals()["lufs"](out, sr), true_peak(out)
    note = why if hi is not None else "响度达标" if want == lufs else f"为保住 PLR ≥ {c['plr']} dB，目标从 {lufs} 降到 {want:.1f} LUFS"
    if L1 < lufs - .5: note = f"目标 {lufs:g} LUFS 达不到，这首最多到 {L1:.1f}，差 {lufs - L1:.1f} dB：{note}"
    rep.update(lufs=round(L1, 2), tp=round(t1, 2), plr=round(t1 - L1, 2), lra=round(lra(out, sr), 2), target=lufs,
               limiter_gr_db=round(red, 2), push_db=round(float(db), 2), note=note)
    return out, rep


# ───────────────────────── 对外 ─────────────────────────
def apply(name, x, sr=SR, params=None, ctx=None):
    if name not in FX:
        resolve(name, {})
    return FX[name].fn(x, sr, params or {}, ctx)


def run_chain(x, sr, chain, ctx=None):
    """chain: [(名字, {参数}), ...]"""
    for i, (name, p) in enumerate(chain):
        try:
            x = apply(name, x, sr, p, ctx)
        except FxError as e:
            raise FxError(f"效果链第 {i + 1} 个：{e}") from None
    return x


def doc():
    out = ["# 效果器参数表", "", __doc__.split("写参数的规矩：")[1].strip(), ""]
    for name, s in FX.items():
        out += [f"## {name}", s.doc, "", "| 参数 | 默认 | 范围 | 单位 | 曲线 | 说明 |", "|---|---|---|---|---|---|"]
        for k, p in s.params.items():
            r = " / ".join(map(str, p.choices)) if p.choices else "文字" if p.kind == "str" else f"{p.lo:g}..{p.hi:g}"
            out.append(f"| {k} | {p.default if p.default != '' else '（空）'} | {r} | {p.unit} | {'是' if p.kind in ('num', 'time', 'rate') and p.curve else ''} | {p.doc} |")
        out.append("")
    out += ["## 母带链（由 idiom 决定，s.master(chain=…) 可改）", "", "| 链 | 最低 PLR | 说明 |", "|---|---|---|"]
    out += [f"| {k} | {v['plr']} dB | {v['doc']} |" for k, v in MASTER.items()]
    return "\n".join(out)


# ───────────────────────── 自测 ─────────────────────────
def _test():
    import time
    sr, res, T0 = SR, [], time.time()
    rng = np.random.default_rng(1)
    n = sr * 4
    t = np.arange(n) / sr
    beats = np.arange(0, 20) * 0.5
    saw = sum(np.sin(2 * np.pi * 110 * k * t) / k for k in range(1, 40)) * 0.25
    ctx = SimpleNamespace(rng=np.random.default_rng(3), bpm=120.0, beats=beats, side={"kick": np.zeros((n, 2), np.float32), "pad": np.repeat(saw[:, None], 2, 1).astype(np.float32)})
    ctx.side["kick"][::sr // 2] = 1
    env = np.exp(-((t % 0.5) / 0.12))
    x = np.stack([saw * env, np.roll(saw, 50) * env], 1).astype(np.float32) + 0.01 * rng.standard_normal((n, 2)).astype(np.float32)
    sine = lambda f, a=0.5: np.repeat((a * np.sin(2 * np.pi * f * t))[:, None], 2, 1).astype(np.float32)
    level = lambda y, f: 20 * np.log10(np.abs(np.mean(y[sr:3 * sr, 0] * np.exp(-2j * np.pi * f * t[sr:3 * sr]))) * 2 + 1e-9)
    imp = np.zeros((sr // 2, 2), np.float32); imp[0] = 1

    def ok(name, cond, val):
        res.append(bool(cond))
        print(("通过 " if cond else "失败 ") + name + "：" + str(val), flush=True)
    A = lambda name, x_, **p: apply(name, x_, sr, p, ctx)

    # 1 旁通、有限、可重复、默认不爆
    extra = {"vocoder": {"side": "pad"}, "freeze": {"at": 1.0, "dur": 1.0}, "tape_stop": {"at": 2.0}}
    bad, worst = [], 0.0
    import os, tempfile
    import soundfile as sf
    ir = os.path.join(tempfile.mkdtemp(), "ir.wav"); sf.write(ir, reverb_ir("room", sr, 0.3), sr)
    extra["convolve"] = {"ir": ir}
    speed = {}
    for name, s in FX.items():
        e = extra.get(name, {})
        c1 = SimpleNamespace(**{**vars(ctx), "rng": np.random.default_rng(5)}); c2 = SimpleNamespace(**{**vars(ctx), "rng": np.random.default_rng(5)})
        y = apply(name, x, sr, e, c1); a = time.perf_counter(); y2 = apply(name, x, sr, e, c2); speed[name] = time.perf_counter() - a
        if not np.all(np.isfinite(y)) or np.abs(y).max() > 4 or not np.array_equal(y, y2) or y.dtype != np.float32 or y.shape[1] != 2:
            bad.append((name, float(np.abs(y).max()), np.array_equal(y, y2)))
        if "mix" in s.params:
            for m0 in (0, [[0, 0.0], [1, 0.0]]):
                if m0 != 0 and not s.params["mix"].curve: continue
                z = apply(name, x, sr, {**e, "mix": m0}, ctx)
                worst = max(worst, float(np.abs(z[:n] - x).max()) if name != "freeze" or m0 == 0 else 0)
    os.remove(ir)
    ok("全部效果有限、可重复、形状对", not bad, bad or f"{len(FX)} 个")
    ok("mix=0 旁通最大误差", worst < 1e-6, worst)

    # 2 频率与动态方向
    ok("eq 钟形 1k +6dB", abs(level(A("eq", sine(1000), f2=1000.0, g2=6.0), 1000) - level(sine(1000), 1000) - 6) < 0.1, round(level(A("eq", sine(1000), f2=1000.0, g2=6.0), 1000) - level(sine(1000), 1000), 3))
    v = level(A("eq", sine(50), lowcut=100.0, lowcut_slope=24), 50) - level(sine(50), 50)
    ok("eq 低切 24dB/oct 一倍频程处", abs(v + 24.1) < 1, round(v, 2))
    v = level(A("filter", sine(4000), cutoff=1000.0, slope=24, res=0.0), 4000) - level(sine(4000), 4000)
    ok("filter lp24 两倍频程", abs(v + 48.5) < 3, round(v, 2))
    v = [level(A("filter", sine(1000), cutoff=1000.0, res=r_), 1000) for r_ in (0.0, 0.5, 0.9)]
    ok("filter 共振递增", v[0] < v[1] < v[2], np.round(v, 1))
    v = level(A("comp", sine(300, 0.5), threshold=-20.0, ratio=4.0, detector="peak", knee=0.0, attack=0.1, release=500.0), 300)
    ok("comp 静态曲线（-6 dB 进，应 -16.5）", abs(v + 16.5) < 0.4, round(v, 2))
    q = np.concatenate([sine(300, 0.001)[:n // 2], sine(300, 0.5)[:n // 2]])
    ok("gate 关门压低", 20 * np.log10(_rms(A("gate", q)[sr // 2:sr]) / _rms(q[sr // 2:sr])) < -50, "ok")
    d = A("duck", sine(500), depth=12.0)
    e = _peak1(d); on, off = e[sr:sr + 400].max() / 0.5, e[int(1.42 * sr):int(1.46 * sr)].max() / 0.5
    ok("duck 拍点处 -12dB、拍尾恢复", abs(20 * np.log10(on) + 12) < 0.5 and off > 0.97, (round(20 * np.log10(on), 2), round(float(off), 3)))
    hit = lambda y: 20 * np.log10(np.mean([_rms(y[i:i + 480]) for i in range(0, n, sr // 2)]) / np.mean([_rms(y[i + 9600:i + 14400]) for i in range(0, n, sr // 2)]))
    v = [hit(A("transient", x, attack=a_)) for a_ in (-9.0, 0.0, 9.0)] + [hit(A("transient", x, sustain=9.0))]
    ok("transient 起音/延音比（攻-9、原、攻+9、延+9，dB）", v[0] < v[1] - 4 and v[2] > v[1] + 4 and v[3] < v[1] - 2, np.round(v, 1))
    v = [20 * np.log10(_rms(A("deess", sine(8000, 0.3))) / _rms(sine(8000, 0.3))), 20 * np.log10(_rms(A("deess", sine(1000, 0.3))) / _rms(sine(1000, 0.3)))]
    ok("deess 只压齿音", v[0] < -4 and abs(v[1]) < 0.3, np.round(v, 2))
    y = A("mono_below", np.stack([sine(50)[:, 0], -sine(50)[:, 0]], 1), freq=150.0)
    ok("mono_below 反相低频被合并", _rms(y) < 0.03 * 0.35, round(_rms(y), 5))

    # 3 失真：混叠
    y = A("sat", sine(5000, 0.8), type="hard", drive=12.0)[sr:2 * sr, 0]
    sp = np.abs(np.fft.rfft(y * np.hanning(sr))); fr = np.arange(len(sp))
    har = np.zeros(len(sp), bool)
    for k_ in (5000, 10000, 15000, 20000): har[k_ - 5:k_ + 6] = True
    v = 20 * np.log10(sp[~har & (fr < 20000)].max() / sp.max())
    ok("sat 混叠（相对基频 dB）", v < -45, round(v, 1))
    v = [level(A("sat", sine(1000), type="soft", drive=d_), 3000) for d_ in (0.0, 12.0)]
    ok("sat 驱动越大谐波越多", v[1] > v[0] + 6, np.round(v, 1))
    y = A("sat", sine(1000), type="soft", drive=-12.0)
    ok("sat 延迟补偿（与原声对齐误差）", np.abs(y - sine(1000))[sr:2 * sr].max() < 0.02, float(np.abs(y - sine(1000))[sr:2 * sr].max()))

    # 4 曲线无拉链噪声：扫动时 高频残留
    def zip_db(y):
        s_ = np.abs(np.fft.rfft(y[sr:3 * sr, 0] * np.blackman(2 * sr)))
        return 20 * np.log10(s_[2 * 3000:].max() / s_.max())
    c_ = lambda a, b: [[0, a], [1, a], [3, b], [4, b]]
    v = {"gain": zip_db(A("gain", sine(200), db=c_(-20, 0))), "filter": zip_db(A("filter", sine(200), cutoff=c_(150, 4000), res=0.6)),
         "pan": zip_db(A("pan", sine(200), pos=c_(-0.8, 0.8))), "eq": zip_db(A("eq", sine(200), f2=c_(100, 800), g2=12.0)),
         "delay": zip_db(A("delay", sine(200), time=c_(100, 200), mix=1.0, highcut=20000.0)), "chorus": zip_db(A("chorus", sine(200), depth=c_(1, 5)))}
    ok("曲线拉链噪声（3 kHz 以上 dB）", max(v.values()) < -75, {k_: round(float(q_), 1) for k_, q_ in v.items()})

    # 5 延迟时间
    y = A("delay", imp, time="1/8d", mix=1.0, feedback=0.5, highcut=20000.0)
    i1 = int(np.argmax(np.abs(y[:, 0]))); i2 = i1 + 9000 + int(np.argmax(np.abs(y[i1 + 9000:i1 + 27000, 0])))
    ok("delay 附点八分 = 375 ms", abs(i1 - 18000) <= 2 and abs(i2 - 36000) <= 4, (i1 / sr * 1e3, i2 / sr * 1e3))
    y = A("delay", imp, time=250.0, mix=1.0, pingpong=True)
    ok("pingpong 左右交替", np.abs(y[11000:13000, 0]).max() > 5 * np.abs(y[11000:13000, 1]).max() and np.abs(y[23000:25000, 1]).max() > 5 * np.abs(y[23000:25000, 0]).max(), "ok")

    # 6 混响 RT60（500–1k 倍频程 T30）与密度
    for ty in ROOMS:
        errs = []
        for dc in (0.6, 2.0, 5.0):
            h = apply("reverb", imp, sr, {"type": ty, "decay": dc, "mix": 1.0, "shimmer": 0.0, "predelay": 0.0}, ctx)
            z = _filt(_filt(h, sr, "bp", 700.0, 1.0), sr, "bp", 700.0, 1.0, own=True)
            ed = np.cumsum((z.astype(np.float64) ** 2).sum(1)[::-1])[::-1]; ed = 10 * np.log10(ed / ed[0] + 1e-12)
            a_, b_ = np.argmax(ed < -5), np.argmax(ed < -35)
            errs.append((b_ - a_) / sr * 2 / dc - 1)
        # 尾音峰度：高斯噪声=3，稀疏/金属的尾音明显更高；谱平坦：窄峰越突出越金属
        z = h[int(.5 * sr):int(1.5 * sr), 0]; z = z / np.sqrt(sig.fftconvolve(z ** 2, np.ones(2400) / 2400, "same") + 1e-12)
        ok(f"混响 {ty} RT60 误差", max(np.abs(errs)) < 0.15, f"{np.round(np.array(errs) * 100, 1)} %，尾音峰度 {np.mean(z ** 4):.2f}")
    v = [level(A("vibrato", sine(440), depth=1e-3), 440) - level(sine(440), 440)]
    ok("vibrato 不改音量", abs(v[0]) < 0.1, round(v[0], 3))
    y = A("vibrato", sine(440), rate=5.0, depth=50.0)[:, 0]
    ph = np.unwrap(np.angle(sig.hilbert(y))); hz = (ph[sr + 480:2 * sr] - ph[sr:2 * sr - 480]) / 480 * sr / 2 / np.pi
    ok("vibrato 幅度 50 音分", abs(1200 * np.log2(hz.max() / 440) - 50) < 3, round(1200 * np.log2(hz.max() / 440), 1))
    y = A("pitchshift", sine(440), semis=7.0)[sr:3 * sr, 0]
    f0 = np.argmax(np.abs(np.fft.rfft(y * np.hanning(len(y))))) / 2
    ok("pitchshift +7", abs(1200 * np.log2(f0 / (440 * 2 ** (7 / 12)))) < 5, f0)
    m = sr * 12
    ck = np.zeros((m, 2), np.float32); on = np.arange(sr // 2, m - sr, sr // 2)
    for o in on: ck[o:o + 2000] = (rng.standard_normal(2000) * np.exp(-np.arange(2000) / 400) * 0.5)[:, None]
    def off(y, sp=1.0):
        e_ = _peak1(y); return max(abs(int(np.argmax(e_[int(o / sp) - 2000:int(o / sp) + 3000] > 0.08)) - 2000) for o in on) / sr * 1000
    v = {str(q_): round(off(A("pitchshift", ck, semis=q_)), 1) for q_ in (-12.0, 3.0, 7.0)} | {"变速1.25": round(off(A("timestretch", ck, speed=1.25), 1.25), 1)}
    ok("移调/变速 起音时间最大偏差 ms（12 秒内）", max(v.values()) < 6, v)
    ok("timestretch 时长", abs(len(A("timestretch", x, speed=1.25)) - n / 1.25) < 2, len(A("timestretch", x, speed=1.25)))
    y = _peak1(A("trancegate", sine(1000), pattern="x...", step="1/16"))
    ok("trancegate 节奏", y[sr:sr + 4000].max() > 0.45 and y[sr + 12000:sr + 23000].max() < 0.01, "ok")

    # 7 限幅与母带
    hot = x * 6 + sine(11987, 0.9)
    y = A("limiter", hot, gain=6.0, ceiling=-1.0)
    from_ = 20 * np.log10(np.abs(sig.resample_poly(y.astype(np.float64), 8, 1, axis=0, window=("kaiser", 9))).max())
    ok("limiter 真峰值（独立 8 倍过采样）≤ -1", from_ <= -1.0 + 0.02, round(from_, 3))
    v = [lufs(np.concatenate([sine(997, a_), sine(997, a_ * b_)]), sr) for a_, b_ in ((0.1, 1.0), (0.1, 0.01))]
    ok("lufs 标准信号（997 Hz 双声道 -20 dBFS → -20；后半低 40 dB 的部分被门限排除）", abs(v[0] + 20) < 0.05 and abs(v[1] + 20) < 0.25, np.round(v, 3))
    mx = np.concatenate([x * 0.5, x, x * 0.8])
    for st in MASTER:
        y, rep = master(mx, sr, -14, -1, st)
        tp8 = 20 * np.log10(np.abs(sig.resample_poly(y.astype(np.float64), 8, 1, axis=0, window=("kaiser", 9))).max())
        ok(f"master {st}", tp8 <= -0.97 and rep["lufs"] <= -13.8 and (rep["lufs"] > -14.3 or rep["note"] != "响度达标"), {k_: rep[k_] for k_ in ("lufs", "tp", "plr", "limiter_gr_db", "note")} | {"tp8": round(tp8, 2)})
    y, rep = master(mx, sr, -7, -1, "edm")
    print("     edm -7:", {k_: rep[k_] for k_ in ("lufs", "plr", "limiter_gr_db", "note")})

    # 8 报错
    msgs = []
    for a_, p in (("revreb", {}), ("reverb", {"decy": 1}), ("reverb", {"decay": 99}), ("reverb", {"decay": [[0, 1], [1, 2]]}), ("delay", {"time": "1/8x"}), ("comp", {"side": "kik"}), ("reverb", {"type": "hal"})):
        try: apply(a_, x[:100], sr, p, ctx); msgs.append(None)
        except FxError as e: msgs.append(str(e))
    ok("错误信息", all(msgs), ""); print("     " + "\n     ".join(map(str, msgs)))
    tot = {k_: round(v_ / 4 * 180, 2) for k_, v_ in sorted(speed.items(), key=lambda q_: -q_[1])}
    print("三分钟一轨折算用时（秒）:", tot)
    print(f"{sum(res)}/{len(res)} 通过，用时 {time.time() - T0:.1f} 秒")
    return all(res)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--doc" in sys.argv:
        print(doc())
    elif "--test" in sys.argv:
        sys.exit(0 if _test() else 1)
    else:
        print("用法：python -m yue.fx --doc | --test")
