"""自己衰减的长音（钢琴、竖琴、吉他、音条、钟）：放头几秒真的，剩下的循环着照它自己的快慢接着落，直到听不见。

原始录音不是太长（罗兹一个低音二十多秒），就是还没落完就剪断了（钢琴低音停在 -25 dB）。拿头几秒，末尾找一段首尾接得上的，把这一段的衰减垫平存进包里，奏的时候再把衰减加回来（pack.py 的 dk、t0）。
"""
import hashlib
import time
from pathlib import Path

import numpy as np

from packlib import _smooth, begin, db, denoise, envelope, harm, kshort, loop, once, prompt, quiet, read, rms, rolloff, true_up

_ME = hashlib.sha1(Path(__file__).read_text('utf-8').split('def partials')[0].encode()).hexdigest()      # 做单份录音的那半截改过就重做


def between(y, sr, sec=.5, N=8192):
    """底噪的谱：文件末尾 sec 秒里，分音与分音之间那层地板（每六分之一个八度上下取较低的三成）→ 每个声道一条功率谱（N 点窗）"""
    z = y[-max(int(sec * sr), N + N // 2):]; w = np.sqrt(np.hanning(N + 1)[:-1]); f = np.arange(N // 2 + 1); out = []
    for c in z.T:
        P = np.stack([np.abs(np.fft.rfft(c[i:i + N] * w)) ** 2 for i in range(0, len(c) - N + 1, N // 4)]).mean(0) if len(c) >= N else np.abs(np.fft.rfft(np.pad(c, (0, N - len(c))) * w)) ** 2
        at = np.unique(np.geomspace(4, len(f) - 1, 120).astype(int)); v = [np.percentile(P[max(0, int(a - max(10, a * .06))):int(a + max(10, a * .06)) + 1], 30) for a in at]; out.append(np.interp(f, at, v))
    return np.array(out)


def gate(y, sr, nz, floor=.18, over=2.2):
    """按底噪的谱逐频点压，信号高出地板的地方不动。N 用 2048：一敲一拨的头不糊"""
    N, H = 2048, 512; w = np.sqrt(np.hanning(N + 1)[:-1]).astype(np.float32); out = np.zeros((len(y) + 2 * N, y.shape[1]), np.float32); k = (nz.shape[1] - 1) // (N // 2)
    for c in range(y.shape[1]):
        z = nz[c][::k] / k; x = np.pad(y[:, c], N); n = (len(x) - N) // H + 1; X = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, N)[::H][:n] * w, axis=1).astype(np.complex64); P = np.abs(X) ** 2
        P = (P + np.roll(P, 1, 0) + np.roll(P, -1, 0)) / 3; G = np.maximum(floor, 1 - over * z / np.maximum(P, 1e-20)); G = (np.roll(G, 1, 1) + 2 * G + np.roll(G, -1, 1)) / 4; r = np.fft.irfft(X * G, axis=1).astype(np.float32) * w
        for i in range(n):
            if i * H < len(out) - N: out[i * H:i * H + N, c] += r[i]
    return out[N:N + len(y)] / 2


def _cos(n): return (.5 - .5 * np.cos(np.pi * np.arange(n) / max(1, n)))[:, None].astype(np.float32)


def usable(v, w=.01):
    """v：每 w 秒一格的音量。文件末尾自己淡出的那一截不算 → 能用到第几格"""
    n = len(v); pk = int(v.argmax()); a, b = pk + int(.35 * (n - pk)), pk + int(.75 * (n - pk))
    if b - a < 12: return n
    k = np.polyfit(np.arange(a, b), v[a:b], 1); d = v - np.polyval(k, np.arange(n)); q = np.flatnonzero(d[b:] < -4); q = [i for i in q if (d[b + i:] < -3).all()]; return b + int(q[0]) - 3 if q else n


def tallest(y, sr, m, wide=.9):
    """音高 m 上下 wide 个半音里最高的谱峰 → 音高。音条和钟：别的分音不成整数倍，看波形周期会被带偏。只看头一秒：拇指琴邻近的铁片跟着响，越往后越抢"""
    x = y[:int(1.1 * sr)]; N = 1 << 19; X = sum(np.abs(np.fft.rfft(c * np.hanning(len(c)), N)) ** 2 for c in x.T); a, b = (int(440 * 2 ** ((m + d - 69) / 12) * N / sr) for d in (-wide, wide)); return float(69 + 12 * np.log2((a + int(np.argmax(X[a:b]))) * sr / N / 440))


def comb(y, sr, m, wide=.9, H=8):
    """旁边的弦也在响，看波形周期会认错：在 m 上下找一个音高，让它的前 H 个整数倍上谱最高"""
    x = y[:int(1.1 * sr)]; N = 1 << 18; X = np.sqrt(sum(np.abs(np.fft.rfft(c * np.hanning(len(c)), N)) for c in x.T)); f = 440 * 2 ** ((m + np.arange(-wide, wide, .01) - 69) / 12); return float(69 + 12 * np.log2(f[int(np.argmax(sum(np.interp(h * f * (1 + 1e-4 * h * h), np.arange(len(X)) * sr / N, X) * h ** -.5 for h in range(1, H + 1) if h * f[-1] < .45 * sr)))] / 440))


def rung(y, sr, *, hp, near=None, most=4., H=6, sec=.4, clean=True, drop=62, root=None, cut=0., faded=0., turn=1.):
    """拨、弹、敲：放 most 秒真的；那时还没落下 drop dB 就在末尾做一个循环，照它自己的快慢接着落。
    H=1：泛音不成整数倍的（音条、钟），只按基音定音高。root(y, sr) → 音高：基音听得见却不在谱里的（管钟）自己量。S 与响度量最响的 sec 秒。cut：文件末尾这么多秒不用；faded：再往前这么多秒是剪辑的人做的淡出，能拿来循环（反正要垫平），但不能照它量衰减。turn：循环和接头长几倍（低音密、几根弦互相打拍的要长）"""
    y = rolloff(y[:len(y) - int(cut * sr)] if cut else y, sr, hp)
    if clean:
        ref = float(db(rms(y, sr)).max()); q = quiet(y, sr, ref - 30)      # 真正静下来的地方：比最响处低 54 dB 以上；没有就看分音之间的地板
        y = denoise(y, sr, q) if q is not None and len(q) > 4096 else gate(y, sr, between(y, sr))
    v = db(rms(y, sr)); ref = float(v.max()); a, fade = begin(y, sr, ref, .04, .012); y, fade = prompt(y[a:].copy(), sr, fade, False)
    v = db(rms(y, sr, .01, 5)); pk = int(v.argmax()); end = usable(v); low = np.flatnonzero(v[pk:end] > ref - drop); n = pk + int(low[-1]) + 2 if len(low) else end; T = int(min(most, end * .01, len(y) / sr) * 100); y[:fade] *= _cos(fade); ls = le = X = 0; rho, dk, t0 = 1., 0., 0
    ring = n >= T - 2 and T > 60; nat = int((len(y) / sr - faded) * 100) if faded else 10 ** 6
    if faded: end = len(v); T, ring = min(T, end - 1), ring or T > nat - 2
    if ring:                                                               # 还响着：做循环
        want = float(np.clip(.2 * T / 100, .2, 1.)) * turn; least = max(.12, .5 * want); xf = float(np.clip(.12 * want / turn, .04, .12)) * turn; first = T / 100 - want - .25
        if first < .15: first, want = .15, T / 100 - .4
        if T > nat: T = min(T, nat + 65); first = max(.15, min(first, nat / 100 - .3)); want = T / 100 - first - .25; least = max(.12, .5 * want)
        hi = min(end, int(max(T + 300, 1.5 * T)), max(nat, pk + 45)); lo = max(pk + 5, min(int(first * 100) - 20, hi - 100)); q = np.arange(lo, hi); q = q[v[lo:hi] > ref - drop - 6]; k = np.polyfit(q, v[q], 1)[0] * 100; dk = float(np.clip(-k, 1.5, 16 if faded else 60))
        s = _smooth(v, 12); g = np.interp(np.arange(len(y)) / sr, (np.arange(len(s)) + .5) * .01, -s); G = y * (10 ** ((g + s[T - 1]) / 20))[:, None].astype(np.float32)      # 整条垫平了再找接头
        _, ls, le, rho, X = max((loop(G[:int((T * .01 - d) * sr)], sr, 0, max(.12, first - d), xf, want, least) for d in np.arange(6) * .045 * min(1., want)), key=lambda r: r[3])      # 几根分音互不成整数倍，头尾要多试几处才凑得上
        if rho < .6 and v[T - 1] < ref - 35: ring, ls, le, X, rho, dk = False, 0, 0, 0, 1., 0.; fl = np.median(v[max(0, end - 40):end]); n = pk + int(np.argmax(v[pk:] < fl + 6))      # 头尾怎么都不像：那里已经只剩底噪，不循环，落到底噪附近就收
        else: t0 = ls - X; h = g - g[t0]; h[:t0] = 0; y = (y * (10 ** (h / 20))[:, None].astype(np.float32))[:le]
    if not ring: y = y[:int(n * .01 * sr)]; t = min(int(.25 * sr), len(y) // 4); y[len(y) - t:] *= _cos(t)[::-1]
    p = int(pk * .01 * sr)
    if root is not None: m = root(y, sr)
    else:
        z = y[p:t0 or len(y)]; m = true_up(y[:t0 or len(y)], sr, comb(z, sr, near), 'ring') if H > 1 else tallest(z, sr, near)
        if abs(m - near) > .85: raise SystemExit(f"音高不对：量出 {m:.2f}，按表应是 {near}")
    b = y[:p + int(max(.3, sec - .1) * sr)]; return dict(y=y, sr=sr, m=m, q=0., ls=ls, le=le, xf=X, rho=rho, sp=int(min(p + .03 * sr, ls or len(y) - 1)), wob=None, S=envelope(b, sr, m), H=harm(b, sr, m), pow=kshort(y[:t0 or len(y)], sr, sec), snr=None, dk=dk, t0=t0)


def tone(P, f, src, near, layer, tag='', ch=None, pre=None, **k):
    """一份录音做好放进包 → 样本号。ch 只取一个声道；pre(y, sr) 做之前先动一下"""
    def go():
        y, sr = read(f, ch); y = pre(y, sr) if pre else y; return rung(y, sr, near=near, **k)
    r = once(go, 'rung', _ME, src, near, ch, pre and pre.__name__, sorted((a, b if not callable(b) else b.__name__) for a, b in k.items())); i = P.add(r, layer, src, tag)
    if r['dk']: P.S[i].update(dk=round(r['dk'], 2), t0=int(r['t0'])); print(f"{'':<62}　第 {r['t0'] / r['sr']:.1f} 秒起循环 {(r['le'] - r['ls']) / r['sr']:.2f} 秒，每秒落 {r['dk']:.1f} dB")
    return i


def partials(P, art, near=3.5, far=9., tilt=.11, K=24):
    """分音图：每个音高、每层力度，前 K 根分音各该多强。拨点、槌点让某几根特别弱，音条和钟的分音稀稀拉拉，谱包络一抹平就不是它了，所以按第几根各记各的。先做 field"""
    A = P.arts[art]; S = [P.of(i) for i in A['ids']]; W = __import__('yue.pack', fromlist=['_weight'])._weight; M = np.array([s['m'] for s in S]); V = np.array([s['v'] for s in S]); ms = np.array(A['map']['m']); nl = len(A['layers']); H = np.full((len(S), K), -75.)
    for r, s in zip(H, S): h = np.asarray(s['p'], float); g = 440 * 2 ** ((s['m'] - 69) / 12) * np.arange(1, len(h) + 1); h = h - 10 * np.log10(np.sum(10 ** ((h + W(g)) / 10))); r[:min(K, len(h))] = np.maximum(h[:K], h.max() - 70)
    k = lambda s: np.exp(-.5 * ((M[None] - ms[:, None]) / s) ** 2); av = lambda w: w @ H / np.maximum(w.sum(1), 1e-9)[:, None]; mean = np.mean([av(k(near) * (V == v)) for v in range(nl)], 0); wide = np.array([av(k(far) * (V == v)) for v in range(nl)]); own = np.array([av(k(near) * (V == v)) for v in range(nl)]); B = .5 * (mean + wide - wide.mean(0)) + .5 * own
    D = np.diff(B, axis=0); L = np.array(A['layers'], float); D = np.maximum(D, 40 * np.log10(L[1:] / L[:-1])[:, None, None] * tilt * np.clip(np.log2(np.arange(1, K + 1) / 2), 0, 5)) if nl > 1 else D; c = np.concatenate([np.zeros((1, *B.shape[1:])), np.cumsum(D, 0)]); A['map']['p'] = (B.mean(0) + c - c.mean(0)).round(1).tolist()


def save(P):
    """写包。Windows 上别的进程正开着旧包时换不了：先写到缓存目录，再等到有空当的那一刻换上"""
    import packlib
    from yue.env import cache_dir
    out = packlib.OUT; side = cache_dir() / 'new'; packlib.OUT = side
    try: P.write()
    finally: packlib.OUT = out
    for _ in range(3000):
        try: return (side / f'{P.name}.pack').replace(out / f'{P.name}.pack')
        except PermissionError: time.sleep(.3)
    raise SystemExit("包一直被别的进程开着，换不上去")
