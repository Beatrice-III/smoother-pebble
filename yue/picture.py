"""一张总览图：上=各轨音符，中=响度曲线，下=频谱。给自己复查用：看得出哪段空、哪段挤、哪段平、余音有没有完。"""
import os
import numpy as np
from . import measure as M
from .ir import SR, sample_curve
from .render import meta, score

HUES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, SUB, GRID = "#191919", "#666666", "#e4e4e4"
_name = lambda p: ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'][p % 12] + str(p // 12 - 1)


def _notes(ax, tracks, bars):
    from matplotlib.collections import LineCollection
    from matplotlib.lines import Line2D
    pit, dr, h = [T for T in tracks if not T['drums']], [T for T in tracks if T['drums']], []; ps = [float(n.pitch[0, 1]) for T in pit for n in T['notes']]
    lo, hi = min(ps or [48]) - 2, max(ps or [72]) + 2
    for i, T in enumerate(pit):
        seg, lw = [], []
        for n in T['notes']:
            q = np.linspace(0, n.dur, 12) if len(n.pitch) > 1 else np.array([0, n.dur]); seg.append(np.c_[n.t + q, sample_curve(n.pitch, q)]); lw.append(1.5 + 4 * n.vel)
        k, ls = (1.0 if i < 8 else .4), ('-' if i < 16 else (0, (1.5, 1)))                # 8 色用完后靠粗细、再靠虚线区分
        ax.add_collection(LineCollection(seg, colors=HUES[i % 8], linewidths=np.array(lw) * k, linestyles=ls, alpha=.85, zorder=4 if T['role'] in ('lead', 'voice') else 3, capstyle='butt'))
        h.append(Line2D([], [], color=HUES[i % 8], lw=5 * k, ls=ls, label=T['name']))
    if dr:
        lanes = sorted({int(round(n.pitch[0, 1])) for T in dr for n in T['notes']}); st = max((hi - lo) * .25 / len(lanes), .6)
        a = np.array([(n.t, lo - st * (len(lanes) - lanes.index(int(round(n.pitch[0, 1])))), n.vel) for T in dr for n in T['notes']])
        ax.scatter(a[:, 0], a[:, 1], s=4 + 26 * a[:, 2] ** 2, marker='|', color='#555555', linewidths=1.3, zorder=3); h.append(Line2D([], [], color='#555555', marker='|', ls='', label='鼓（底部，低→高）')); lo -= st * (len(lanes) + 1)
    ax.set_ylim(lo, hi); c = [p for p in range(0, 128, 12) if lo <= p <= hi]; ax.set_yticks(c, [_name(p) for p in c]); ax.grid(axis='y', color=GRID, lw=.8); ax.set_ylabel('音高')
    for b in bars[::max(1, len(bars) // 64)]: ax.axvline(b, color=GRID, lw=.5, zorder=0)
    ax.legend(handles=h, loc='lower center', bbox_to_anchor=(.5, 1.05), ncols=min(len(h), 10), frameon=False, fontsize=11)


def _loud(ax, au, end):
    L = au.L; m, s = np.maximum(L['M'], -60), np.maximum(L['S'], -60); top = max(-5, float(m.max()) + 2)
    ax.fill_between(.2 + np.arange(len(m)) * .1, -60, m, color='#cce3fd', lw=0, zorder=2); ax.plot(1.5 + np.arange(len(s)) * .1, s, color='#1b64be', lw=2, zorder=3)
    ax.set_ylim(top - 36, top); ax.set_ylabel('响度 LUFS'); ax.grid(axis='y', color=GRID, lw=.8)
    ax.set_title(f"综合 {L['I']:.1f} LUFS（目标 {au.want[0]:g}）　LRA {L['LRA']:.1f} LU　真峰 {au.tp:+.1f} dBTP　　深线=3 秒短时，浅色=0.4 秒瞬时，底部数字=各段平均", fontsize=11, color=SUB, loc='left')
    for nm, a, b in au.sections:
        e = L['e'][max(int(a * 10), 0):int(b * 10)]
        if len(e): ax.text(min((a + b) / 2, end), top - 34, f"{M.db(e.mean()) - .69:.1f}", ha='center', fontsize=11, color=INK, zorder=5)


def _spec(ax, x):
    ed = np.geomspace(30, 18000, 141); hop = max(1024, len(x) // 1500); P = M.bandpow(x.mean(1), ed, 8192, hop); wid = np.diff(np.searchsorted(np.arange(4097) * SR / 8192, ed)); full = np.flatnonzero(wid)
    i = full[np.abs(np.arange(len(wid))[:, None] - full).argmin(1)]                       # 低频处有的格不含频点，取最近的有值格
    d = M.db(P[:, i] / wid[i]) + 4.5 * np.log2(ed[i] / 1000); mx = np.percentile(d, 99.8)      # 每倍频程补 4.5 dB，便于看高频
    ax.imshow((np.clip((d.T - mx + 65) / 65, 0, 1) * 255).astype(np.uint8), cmap='magma', vmin=0, vmax=255, origin='lower', aspect='auto', interpolation='nearest', zorder=0, extent=(0, len(P) * hop / SR, np.log2(ed[0]), np.log2(ed[-1])))
    f = [50, 100, 200, 500, 1000, 2000, 5000, 10000]; ax.set_yticks(np.log2(f), [f"{v // 1000}k" if v >= 1000 else str(v) for v in f]); ax.set_ylabel('频率 Hz')


def picture(song, au, path):
    """song + audio_view 的结果 → PNG（宽 1600），返回路径"""
    import matplotlib
    from matplotlib.figure import Figure
    m = meta(song, au.t0); T = [t for t in score(song) if t['notes']]; bars = np.array(m['bars']); end = len(au.mix) / SR
    for t in T:
        for n in t['notes']: n.t -= au.t0
    with matplotlib.rc_context({'font.sans-serif': ['Microsoft YaHei', 'PingFang SC', 'Noto Sans CJK SC', 'SimHei', 'DejaVu Sans'], 'font.family': 'sans-serif', 'axes.unicode_minus': False, 'font.size': 11, 'axes.edgecolor': GRID,
                                'text.color': INK, 'axes.labelcolor': SUB, 'xtick.color': SUB, 'ytick.color': SUB}):
        fig = Figure(figsize=(16, 10.6), dpi=100, facecolor='white', layout='constrained'); axs = fig.subplots(3, 1, sharex=True, height_ratios=[3.2, 1.2, 2.2])
        for ax in axs:
            ax.spines[['top', 'right']].set_visible(False)
            for _, a, _b in au.sections: ax.axvline(a, color='#9a9a9a', lw=1, zorder=1)
        for nm, a, _b in au.sections: axs[0].annotate(nm, (a, 1), xycoords=('data', 'axes fraction'), xytext=(3, 4), textcoords='offset points', fontsize=12, color=INK, annotation_clip=False)
        _notes(axs[0], T, bars); _loud(axs[1], au, end); _spec(axs[2], au.mix)
        tk = bars[::max(1, int(np.ceil(len(bars) / 96)) * 4 if len(bars) > 24 else 1)]; axs[-1].set_xlim(0, end); axs[-1].set_xticks(tk, [f"{int(np.searchsorted(bars, t + 1e-6))}\n{t:.0f}s" for t in tk]); axs[-1].set_xlabel('小节 / 秒')
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True); fig.savefig(path)
    return str(path)
