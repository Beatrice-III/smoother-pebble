"""声音：渲染之后量得出来的毛病（@audio_rule），和写在谱里就能看出来的混音写法问题（@rule）。

阈值按语汇走，都在 yue/idioms.py；尺子都在 yue/measure.py。引擎已经保证、不再写成规则的事见 knowledge/sound.json 的“保证”各条。
"""
import re
import numpy as np
from .core import audio_rule, ear, rule, Hit
from .. import measure as M
from ..ir import SR
from ..instruments import instr

DB = lambda e: float(M.db(e))


# ───────────────────────── 造例子 ─────────────────────────
def _t(sec): return np.arange(int(sec * SR)) / SR
def _tone(sec=4.0, f=(110, 220, 330, 440, 660, 880, 1320, 2640), a=.05, w=.15):
    """温和的和声加一点左右不同的尾声，头尾各有淡变"""
    t = _t(sec); g = np.random.default_rng(1); s = sum(np.sin(2 * np.pi * q * t + i) / (i + 1) ** .5 for i, q in enumerate(f)) * a * (1 + .5 * np.exp(-(t % .5) * 12))
    y = np.stack([s, s], 1) + g.standard_normal((len(t), 2)) * a * .02 * w; k = SR // 50; y[:k] *= np.linspace(0, 1, k)[:, None]; y[-k:] *= np.linspace(1, 0, k)[:, None]
    return y.astype(np.float32)


def _au(x, want=None, idiom='pop', secs=None, stat=None, **G): return M.Au(x, {**{k: {**dict(notes=9, role='lead', fx=[], lufs=-20.0, bands=None), **v} for k, v in (stat or {}).items()}, '_': G}, idiom=idiom, want=want, sections=secs)
def _at(x, lufs): return x * np.float32(10 ** ((lufs - M.lufs(x)) / 20))
def _set(x, i, v): x = x.copy(); x[i] = v; return x
def _trk(role, x, **k): return dict(role=role, bands=M.thirds(x), corr=M.corr(x), mono_loss=M.mono_loss(x), lufs=M.lufs(x), **k)


def _notes(au, name):
    """这一轨的谱面音"""
    return [n for l in (au.work.lines if au.work else []) if l.of == name for n in l.notes]


def _doubles(au, name):
    """别的轨是不是在同一刻奏着同样的音名（有意叠音）"""
    ls = [l for l in (ear(au.work).lines if au.work else []) if not l.drums]; pcs = lambda mine: {(round(n.beat, 2), round(n.midi) % 12) for l in ls if (l.of == name) == mine for n in l.notes}
    a, b = pcs(True), pcs(False)
    return bool(a) and len(a & b) > .8 * len(a)


# ───────────────────────── 文件本身 ─────────────────────────
@audio_rule("broken_audio", "没有声音或含无效样点", "*", "必须", "成品里不能有 NaN/Inf；峰值不能低于 -80 dBFS", fix="查音源名、增益、滤波共振和反馈量",
            source="数字音频基础", bad=lambda: _au(_tone() * 0), good=lambda: _au(_tone()))
def _(au):
    if not np.isfinite(au.mix).all(): yield Hit(au.beat(int(np.argmax(~np.isfinite(au.mix).all(1))) / SR), (), "出现 NaN/Inf")
    elif not len(au.mix) or np.abs(au.mix).max() < 1e-4: yield Hit(None, (), "整首没有声音")


@audio_rule("silent_track", "写了音却没有声音的轨", "*", "必须", "谱上有音的轨，渲染后响度低于 -90 LUFS", fix="查音源名、音域、滤波截止和增益",
            source="交付常规", bad=lambda: _au(_tone(), stat=dict(lead=dict(lufs=-120.0))), good=lambda: _au(_tone(), stat=dict(lead=dict(lufs=-22.0))))
def _(au):
    for k, v in au.info.items():
        if k != '_' and v.get('notes') and v.get('lufs', 0) < -90: yield Hit(None, (k,), f"{k} 有 {v['notes']} 个音，但没有声音")


@audio_rule("note_unheard", "该响的地方是静的", "*", "必须", "某一刻谱上有音起奏，成品从它真正响起的一刻（算上摇摆、拖后）起 0.15 秒却低于 -65 dBFS", fix="查该处的滤波截止、门限、静音自动化",
            source="交付常规", bad=lambda: _silent(True), good=lambda: _silent(False))
def _(au):
    if au.work is None: return
    h = SR // 20; n = len(au.mix) // h; q = np.sqrt((au.mix[:n * h].reshape(n, -1) ** 2).mean(1)) < 10 ** (-65 / 20)
    seen = set()
    for l in au.work.lines:
        for x in l.notes:
            if x.dur < .05 or x.vel < .12: continue
            i = int(au.onset(l.of or l.name, x.beat) * 20) + 1; b = round(x.beat, 2)
            if b not in seen and i + 3 <= n and q[i:i + 3].all(): seen.add(b); yield Hit(x.beat, (l,), f"{l.name} 在这里有音，但成品是静的")


def _silent(cut):
    from types import SimpleNamespace as S
    from .core import N, Line
    x = _tone()
    if cut: x[2 * SR:3 * SR] = 0
    return M.Au(x, {}, work=S(lines=[Line('a', [N(b, b + 1, 60) for b in range(4)])]), idiom='pop', sections=[])


@audio_rule("true_peak_over", "真峰超过上限", "*", "必须", "4 倍过采样量得的真峰超过交付上限（容差 0.3 dB），或超过 0 dBTP", fix="s.master(tp=-1)，母带之后不要再加任何增益",
            source="EBU R 128-2023 第 m 条；ITU-R BS.1770", bad=lambda: _au(_tone() * 8, (-14, -1)), good=lambda: _au(_at(_tone(), -16), (-14, -1)))
def _(au):
    if au.tp > min(au.want[1] + .3, 0): yield Hit(None, (), f"真峰 {au.tp:+.2f} dBTP，上限 {au.want[1]:g}")


@audio_rule("sample_clipping", "平顶削波", "*", "必须", "任一声道连续 4 个以上样点贴在峰值，峰值大于 0.9，平均每 10 秒多于一处", fix="过载的那条轨先降；去掉母带后的增益",
            source="Apple Digital Masters 技术简报", bad=lambda: _au(np.clip(_tone() * 9, -.95, .95)), good=lambda: _au(_tone() * 3))
def _(au):
    ts = []
    for c in (0, 1):
        a = np.abs(au.mix[:, c]); pk = a.max()
        if pk < .9: continue
        e = np.flatnonzero(np.diff(np.r_[0, (a > pk * .9995).astype(np.int8), 0])); ln = e[1::2] - e[::2]; ts += list(e[::2][ln >= 4] / SR)
    if len(ts) > max(1, len(au.mix) / SR / 10): yield Hit(au.beat(min(ts)), (), f"{len(ts)} 处平顶，第一处在 {min(ts):.1f} 秒")


@audio_rule("dc_offset", "直流偏移", "*", "应当", "任一声道平均值的绝对值大于 0.002（-54 dBFS）", fix="不对称失真之后加 E.eq(lowcut=20)",
            source="数字音频基础；吃余量，剪接处会响", bad=lambda: _au(_tone() + .01), good=lambda: _au(_tone()))
def _(au):
    d = float(np.abs(au.mix.mean(0)).max())
    if d > .002: yield Hit(None, (), f"平均值 {d:.4f}")


@audio_rule("file_head_cut", "音头被切", "*", "必须", "非循环曲的第一个样点绝对值大于 0.003（-50 dBFS）", fix="文件头留 10 毫秒以上的静音或淡入",
            source="剪辑常规", bad=lambda: _au(_tone()[SR // 3 + 50:]), good=lambda: _au(_tone()))
def _(au):
    v = float(np.abs(au.mix[0]).max())
    if not au.loop and v > .003: yield Hit(0.0, (), f"第一个样点就有 {v:.3f}")


@audio_rule("tail_truncated", "余音被截断", "*", "必须", "开始淡出的那 0.1 秒，只比全曲最响的 0.1 秒低不到 50 dB", fix="缩短末段混响，或末小节后加一小节空拍让它响完",
            source="Katz《Mastering Audio》；人能听出 -60 dB 左右的突然消失", bad=lambda: _au(_tone(), end_db=-24.0), good=lambda: _au(_tone(), end_db=-63.0))
def _(au):
    d = au.G.get('end_db')
    if d is not None and not au.loop and not au.G.get('part') and d > -50: yield Hit(None, (), f"淡出开始时只比最响处低 {-d:.0f} dB，听得出被掐掉")


@audio_rule("head_gap", "开头空太久", "*", "建议", "第一个高于 -60 dBFS 的声音晚于 1.5 秒", fix="去掉开头的空小节，或让铺底先进来", source="发行惯例 0.5 秒内有声",
            exceptions="画面要求的前置静音", bad=lambda: _au(np.concatenate([np.zeros((2 * SR, 2), np.float32), _tone()])), good=lambda: _au(_tone()))
def _(au):
    i = int(np.argmax(np.abs(au.mix).max(1) > 1e-3)) / SR
    if i > 1.5 and not au.loop: yield Hit(0.0, (), f"前 {i:.1f} 秒没有声音")


@audio_rule("click", "咔嗒声", "*", "应当", "孤立的样点级跳变：二阶差分远大于前后 25 毫秒内的任何其他变化，且那一刻没有鼓",
            fix="给该处的音 3–5 毫秒起音或释音；切进来的采样加淡入", source="任何跳变在频谱上都是宽带脉冲", exceptions="用了 bitcrush、lofi、stutter、trancegate 的轨有意如此",
            bad=lambda: _au(np.concatenate([_tone(f=(220,))[:SR], -_tone(f=(330,))[SR // 2 + 77:]])), good=lambda: _au(_tone()))
def _(au):
    if au.song and any(f.name in ('bitcrush', 'lofi', 'stutter', 'trancegate') for t in au.song.tracks.values() for f in t.fx): return
    hit = [n.beat for l in (au.work.lines if au.work else []) if l.drums or l.family in ('drums', 'mallet', 'perc') for n in l.notes]
    dr = np.array(sorted(au.song.tm(b) - au.t0 for b in hit)) if au.song and hit else np.zeros(0)
    for t in M.find_clicks(au.mix)[:50]:
        if not len(dr) or np.abs(dr - t).min() > .03: yield Hit(au.beat(t), (), f"{t:.2f} 秒有一下样点级的跳变")


@audio_rule("loop_seam", "循环接缝有跳变", "*", "必须", "循环曲首尾相接处的跳变，大于接缝前后 0.2 秒里常见步长（99 分位）的 3 倍且大于 0.003", fix="让引擎处理循环：Song(loop=True)，不要自己剪",
            source="实测：母带后不处理会跳 0.25", bad=lambda: _au(_loop(2.0, 220.3), loop=True), good=lambda: _au(_loop(2.0, 220.0), loop=True))
def _(au):
    if not au.loop: return
    x = au.mix; h = SR // 5; y = np.abs(np.diff(np.concatenate([x[-h:], x[:h]]), axis=0)); j = float(np.abs(x[0] - x[-1]).max()); c = float(np.percentile(y, 99))
    if j > 3 * c and j > .003: yield Hit(0.0, (), f"接缝跳 {j:.3f}，平时每步 {c:.3f}")


def _loop(sec, f): s = np.sin(2 * np.pi * f * _t(sec)) * .3; return np.stack([s, s], 1).astype(np.float32)


@audio_rule("loop_level", "循环首尾接不上", "*", "建议", "循环曲最后 1 秒和最前 1 秒的响度差大于 6 LU", fix="末小节写回接的过门，或让铺底跨过接缝",
            source="游戏音频通行做法", exceptions="开头是重音镲或鼓", bad=lambda: _au(np.concatenate([_loop(2, 220), _loop(2, 220) * .1]), loop=True), good=lambda: _au(_loop(2, 220), loop=True))
def _(au):
    if au.loop and len(au.L['e']) >= 30:
        e = au.L['e']; d = DB(e[:10].mean()) - DB(e[-10:].mean())
        if abs(d) > 6: yield Hit(0.0, (), f"开头比结尾{'响' if d > 0 else '轻'} {abs(d):.0f} LU，循环时会顿一下")


# ───────────────────────── 响度与动态 ─────────────────────────
def _guard(au): return au.G.get('master', {}).get('note', '响度达标') != '响度达标'


@audio_rule("loudness_off", "没到目标响度", "*", "应当", "综合响度与目标（谱上写的、用途或语汇定的）相差大于 1 LU", fix="s.master(lufs=…) 改目标，或先给最尖的轨加 2–4 dB 压缩",
            source="ITU-R BS.1770；EBU R 128 容差 ±1 LU", exceptions="短于 3 秒；母带为保住动态主动停下（另列为建议）",
            bad=lambda: _au(_at(_tone(), -20), (-14, -1)), good=lambda: _au(_at(_tone(), -14.3), (-14, -1)))
def _(au):
    if len(au.mix) >= 3 * SR and not au.G.get('part') and not _guard(au) and abs(au.L['I'] - au.want[0]) > 1: yield Hit(None, (), f"{au.L['I']:.1f} LUFS，目标 {au.want[0]:g}")


@audio_rule("loudness_guarded", "为保住动态没推到目标响度", "*", "建议", "母带发现再推就会压扁，停在低一点的响度", fix="想更响：先削峰最尖的轨（鼓、拨弦），或接受现在的响度",
            source="归一化播放下更响没有好处（Spotify 官方页）", bad=lambda: _au(_tone(), master=dict(note='再推限幅会超过 6 dB，停在这里', want=[-9, -2])), good=lambda: _au(_at(_tone(), -14), (-14, -1)))
def _(au):
    if _guard(au) and au.L['I'] < au.want[0] - 1:
        top = sorted(((v['peak'], k) for k, v in au.stat.items() if v.get('peak')), reverse=True)[:3]      # 峰值最高的几条轨占着余量
        yield Hit(None, (), (n if '达不到' in (n := au.G['master']['note']) else f"{au.L['I']:.1f} LUFS，目标 {au.want[0]:g}：{n}") + (f"。峰值最高的是 {'、'.join(f'{k}（{20 * np.log10(p):.0f} dBFS）' for p, k in top)}，要更响先从它们下手" if top else ''))


@audio_rule("overlimited", "最响处被压扁", "*", "应当", "最响 3 秒里真峰与短时响度之差（PSR）低于该语汇的下限，且限幅器确实压了 2 dB 以上", fix="s.master(lufs 降 2–3)，或先在鼓和贝斯轨上各自削峰",
            source="PSR ≥ 8 dB（Katz；MeterPlugs Dynameter 的说明）", exceptions="电子、嘻哈放到 6；风琴、长音垫这类峰值本来就低的不算",
            bad=lambda: _au(np.tanh(_tone() * 20) * .8, master=dict(limiter_gr_db=6.0)), good=lambda: _au(_tone(), master=dict(limiter_gr_db=1.0)))
def _(au):
    if au.G.get('master', {}).get('limiter_gr_db', 0) < 2 or len(au.L['S']) < 2: return
    i = int(np.argmax(au.L['S'])); w = au.mix[i * SR // 10:i * SR // 10 + 3 * SR]; p = M.true_peak(w) - float(au.L['S'][i])
    if p < au.spec['psr'] - .3: yield Hit(au.beat(i / 10), (), f"最响的 3 秒 PSR 只有 {p:.1f} dB（下限 {au.spec['psr']:g}）" + (f"。{au.G['master']['note']}" if _guard(au) else ''))


def _sec_lufs(au):
    e = au.L['e']; return [(n, a, DB(e[int(a * 10):int(b * 10)].mean()) - .69) for n, a, b in au.sections if int(b * 10) - int(a * 10) >= 10 and int(a * 10) < len(e)]


@audio_rule("sections_flat", "各段一样响", "pop film", "应当", "有三种以上段落，最响段与最轻段相差不到 1 LU", fix="把主歌或前奏减一两条轨、压暗，别去推高潮", source="段落短时响度通常差 2–4 LU",
            exceptions="循环曲", bad=lambda: _au(_tone(9), secs=[('A', 0, 3), ('B', 3, 6), ('C', 6, 9)]), good=lambda: _au(np.concatenate([_tone(3) * .5, _tone(3), _tone(3) * .7]), secs=[('A', 0, 3), ('B', 3, 6), ('C', 6, 9)]))
def _(au):
    v = _sec_lufs(au)
    if not au.loop and not au.G.get('part') and len({n.rstrip("'") for n, _, _ in v}) >= 3 and np.ptp([x[2] for x in v]) < 1:
        yield Hit(None, (), "各段 " + ' '.join(f"{n} {x:.1f}" for n, _, x in v[:8]) + " LUFS，听起来一个样")


@audio_rule("section_too_quiet", "弱段手机上听不见", "pop electronic hiphop latin classical romantic modal chinese jazz film raga maqam minimal japanese", "建议", "某一段比最响段低 15 LU 以上（古典、浪漫、影视、拉格等本来起伏大的语汇放宽到 18）", fix="这一段的力度提一级，或给独自撑场的轨 gain 加 3–6；level、dyn、una_corda 叠在一起时先去掉一层；余音短的拨弦慢段可加轻压缩", source="段落短时响度通常差 2–4 LU，拆空处 4–8 LU；LRA 超过 14 时外放会丢掉弱段",
            exceptions="有意的极静（听的人戴耳机）", bad=lambda: _au(np.concatenate([_tone(3) * .1, _tone(3)]), secs=[('intro', 0, 3), ('A', 3, 6)]), good=lambda: _au(np.concatenate([_tone(3) * .5, _tone(3)]), secs=[('intro', 0, 3), ('A', 3, 6)]))
def _(au):
    v = _sec_lufs(au); top = max([x for _, _, x in v] or [0])
    for n, a, x in v:
        if x < top - (15 if au.idiom in ('pop', 'electronic', 'hiphop', 'latin') else 18): yield Hit(au.beat(a + .05), (), f"{n} {x:.0f} LUFS，最响段 {top:.0f}")


_HI, _LO = re.compile(r"副歌|chorus|高潮|drop|climax|hook|refrain", re.I), re.compile(r"主歌|verse|break|bridge|桥|前奏|intro", re.I)


@audio_rule("chorus_softer", "副歌反而更轻", "pop electronic film", "应当", "标为副歌、drop、高潮的段，比紧挨着的前一段主歌轻 0.5 LU 以上", fix="主歌降 2–3 dB 或减轨；副歌叠八度、加铺底",
            source="段落对比靠响度、宽度、亮度、低频一起变", exceptions="有意的反高潮（写 allow）",
            bad=lambda: _au(np.concatenate([_tone(3), _tone(3) * .6]), secs=[('verse', 0, 3), ('chorus', 3, 6)]), good=lambda: _au(np.concatenate([_tone(3) * .7, _tone(3)]), secs=[('verse', 0, 3), ('chorus', 3, 6)]))
def _(au):
    v = _sec_lufs(au)
    for (n0, _, x), (n1, a, y) in zip(v, v[1:]):
        if _LO.search(n0) and _HI.search(n1) and y < x - .5: yield Hit(au.beat(a + .05), (), f"{n1} {y:.1f}，前一段 {n0} {x:.1f} LUFS")


# ───────────────────────── 独奏、余音、收尾 ─────────────────────────
def _spans(w):
    """逐四分之一拍看有几条有音高的轨在响 → [(起, 止, 轨集合, 平均力度)]；轨集合相同的并成一段。
    只剩一条轨、而那是衰减乐器先前弹下的余音，不算它在独奏：这一格当作没有人奏"""
    from ..perform import RESTRIKE
    out = []; ls = {}; was, since = None, 0.0
    for l in w.lines:
        if not l.drums and l.role not in ('fx', 'texture'): ls.setdefault(l.of or l.name, []).append(l)
    end = max((n.end for v in ls.values() for l in v for n in l.notes), default=0.0)
    for i in range(int(end * 4)):
        t = i / 4 + .02; now = {k: ns for k, v in ls.items() if (ns := [n for l in v if (n := l.at(t))])}
        if set(now) != was: was, since = set(now), i / 4
        if len(now) == 1 and all(n.beat < since - .02 and not getattr(n.line.inst, 'sustain', True) and not {m[0] for m in n.marks} & RESTRIKE for ns in now.values() for n in ns): now = {}
        on = {k: max(n.vel for n in ns) for k, ns in now.items()}
        out.append((i / 4, i / 4 + .25, frozenset(on), sum(on.values()) / len(on) if on else 0.0))
    return out


def _tail_ex(ring):
    """钢琴右手的末一个音按着，别的声部先停：ring=True 只剩余音，False 停下之后又弹了一句"""
    from types import SimpleNamespace as S
    from .core import N, Line
    x = _tone(16.0); x[8 * SR:] *= np.float32(.15); p = instr('piano'); ln = lambda k, ns: Line(k, ns, of=k, inst=p); hold = lambda v, m: [N(t, t + 1, m, None, v) for t in range(8)]
    return M.Au(x, {}, work=S(lines=[ln('sop', [*hold(.62, 72)[:7], N(7, 16, 72, None, .62)] if ring else hold(.62, 72) + [N(t, t + 1, 72 + t % 3, None, .62) for t in range(8, 16)]), *(ln(k, hold(.38, m)) for k, m in (('alto', 65), ('ten', 57), ('bass', 48)))]), idiom='romantic', sections=[])


def _solo_ex(db):
    from types import SimpleNamespace as S
    from .core import N, Line
    x = _tone(16.0); x[:8 * SR] *= np.float32(10 ** (db / 20)); ln = lambda k, a, b, v: Line(k, [N(t, t + 1, 60 + i, None, v) for i, t in enumerate(range(a, b))], of=k)
    return M.Au(x, {}, work=S(lines=[ln('bari', 0, 8, .62), *(ln(k, 8, 16, .38) for k in ('alto', 'tenor', 'sop'))]), idiom='jazz', sections=[])


@audio_rule("solo_under_chords", "独奏比旁边的弱奏和弦还轻", "classical counterpoint romantic modal chinese jazz blues pop film latin raga african japanese", "应当", "一条轨单独奏的一句，与紧挨着的三轨以上合奏相比：谱面力度高出一级以上，成品响度反而低 3 LU 以上；高出半级而低 5 LU 以上也算（只量有音在响的时候）",
            fix="给独奏的几小节加 gain=at(\"A=4 B=0\")，或把合奏各轨的 gain 降 2–4；谱面力度不用动", source="几件乐器叠起来的能量会相加，单独一件要自己撑住", exceptions="谱面本来就写独奏更轻；写了 {echo} 的回声、远处的声音；别的声部停下后只剩钢琴、拨弦先前弹下的余音",
            bad=[lambda: _solo_ex(-8), lambda: _tail_ex(False)], good=[lambda: _solo_ex(0), lambda: _tail_ex(True)])
def _(au):
    if au.work is None: return
    tm = au.song.tm if au.song else lambda b: b; e = au.L['e']; runs = []
    for a, b, on, v in _spans(au.work):
        k = 'solo' if len(on) == 1 else 'all' if len(on) >= 3 else '' if on else None
        if k is None: continue                           # 休止不断句，也不算响度
        if runs and runs[-1][0] == k and a - runs[-1][1][-1][1] <= 2: runs[-1][1].append((a, b, v, on))
        else: runs.append((k, [(a, b, v, on)]))
    def lv(cells):
        q = [e[i:j + 1].mean() for a, b, _, _ in cells if (i := max(0, int((tm(a) - au.t0) * 10))) < len(e) for j in [int((tm(b) - au.t0) * 10)]]
        return DB(np.mean(q)) if q else -120.0
    for x, y in zip(runs, runs[1:]):
        if {x[0], y[0]} != {'solo', 'all'} or min(len(x[1]), len(y[1])) < 12 or y[1][0][0] - x[1][-1][1] > 2: continue
        cx, cy = x[1][-64:], y[1][:64]; s, t = (cx, cy) if x[0] == 'solo' else (cy, cx); vs, vt = (sum(c[2] for c in q) / len(q) for q in (s, t)); who = next(iter(s[0][3]))
        if vs < vt + .05 or any(m[0] == 'echo' for l in au.work.lines if (l.of or l.name) == who for n in l.notes for m in n.marks): continue
        d = lv(s) - lv(t)
        if d < (-3 if vs >= vt + .1 else -5): yield Hit(s[0][0], (who,), f"{who} 独奏这一句谱上更强（力度 {vs:.2f} 对 {vt:.2f}），成品却比旁边的合奏低 {-d:.0f} dB")


def _meend_ex(fall):
    from types import SimpleNamespace as S
    from .core import N, Line
    t = np.arange(200) / 50; env = (1e-2 * 10 ** (-fall * t / 10)).astype(np.float32)
    return M.Au(_tone(), dict(sitar=dict(notes=1, role='lead', fx=[], lufs=-20.0, bands=M.thirds(_tone()), env=env)), work=S(lines=[Line('sitar', [N(0, 4, 61, marks=[('bend', [0, 0, .5, 1, 1, 1])])], of='sitar', inst=instr('sitar'))]), idiom='raga', sections=[])


@audio_rule("meend_arrival", "滑到目标音时已经听不见", "raga chinese jazz blues pop film japanese maqam", "应当", "弹拨、击弦的一个音弯到另一级（净移 0.8 半音以上，到位后停住）：到位后 0.2 秒的响度比起音低 15 dB 以上",
            fix="早点滑（把弯音的第二个时间点提前到 0.2–0.3），或缩短这个音、在目标音上再拨一次", source="拨弦的余音衰减；西塔尔的 meend 靠左手趁余音还在时拉过去", exceptions="弓弦、管乐、人声；推上又放回原音的；有意消失的弱奏句尾",
            bad=lambda: _meend_ex(12), good=lambda: _meend_ex(4))
def _(au):
    tm = au.song.tm if au.song else lambda b: b
    for l in (au.work.lines if au.work else []):
        env = (au.stat.get(l.of) or {}).get('env')
        if env is None or l.inst is None or getattr(l.inst, 'sustain', True) or l.drums: continue
        for n in l.notes:
            p = next((list(a) for m, a in n.marks if m == 'bend' and len(a) >= 4 and all(isinstance(q, (int, float)) for q in a)), None)
            if not p: continue
            ts, vs = p[::2], p[1::2]
            if abs(vs[-1] - vs[0]) < .8 or len(vs) < len(ts) or n.next and n.next.beat < n.end - .1: continue
            k = next(t for t, v in zip(ts, vs) if abs(v - vs[-1]) < .1); a, b = tm(n.beat) - au.t0, tm(n.end) - au.t0; at_ = a + (b - a) * k
            if k > .97: continue
            i, j = int(a * 50), int(at_ * 50)
            if i < 0 or j + 2 >= len(env): continue
            d = DB(env[j:j + 10].mean()) - DB(env[i:i + 5].max())
            if d < -15: yield Hit(n.beat, (l.of,), f"{l.of} 从 {n!r} 滑 {vs[-1] - vs[0]:+g} 个半音，{at_ - a:.1f} 秒后到位时比起音低 {-d:.0f} dB")


def _last_tick(hz):
    from types import SimpleNamespace as S
    from .core import N, Line
    t = _t(4.0); y = np.sin(2 * np.pi * hz * t) * .05 * np.exp(-((t - 1) % 3) * 1.2) * (t >= 1); y[:int(.5 * SR)] += .1 * np.sin(2 * np.pi * 233.08 * t[:int(.5 * SR)])
    return M.Au(np.stack([y, y], 1).astype(np.float32), dict(tick=dict(notes=1, role='perc', fx=[], lufs=-20.0, bands=M.thirds(_tone()), env=np.zeros(200, np.float32))), work=S(lines=[Line('tick.muyu', [N(1, 1.1, 60)], role='perc', of='tick', drums=True)]), idiom='electronic', sections=[]), {10, 2, 5}


@audio_rule("last_hit_pitch", "最后一声木头留下一个跑调的音", "pop electronic hiphop minimal ambient film latin jazz", "建议", "全曲最后一击是没有音高的打击音，别的声音都停了，它的回声、混响却还响 0.8 秒以上，而且集中在一个频率上，离当时的和弦音、调内音都超过 35 音分",
            fix="这一下少送回声，或把它的频率调到和弦音上（synth 的 hz、鼓件的调音），或让最后一声是有音高的乐器", source="单独留下的余音会被当成旋律音来听", exceptions="有别的声音同时在响；atonal、gamelan；有意留一个异音的写 allow",
            bad=lambda: _with_pcs(*_last_tick(1151.0)), good=lambda: _with_pcs(*_last_tick(1174.66)))
def _(au):
    if au.work is None or au.loop or au.G.get('part'): return
    tm = au.song.tm if au.song else lambda b: b; ns = sorted(((n.beat, l, n) for l in au.work.lines for n in l.notes), key=lambda x: x[0])
    if not ns: return
    b, l, n = ns[-1]; tr = au.song.tracks.get(l.of) if au.song else None; t = tm(b) - au.t0
    if not (l.drums or getattr(tr, 'unpitched', False)) or any(tm(x[2].end) - au.t0 > t + .3 for x in ns if x[1].of != l.of): return
    x = au.mix[int((t + .3) * SR):int((t + 1.1) * SR)].mean(1)
    if len(x) < .8 * SR or np.sqrt((x[-SR // 5:] ** 2).mean()) < 10 ** (-45 / 20): return
    for k, v in au.stat.items():                         # 别的轨还有余音就不算
        if k != l.of and v.get('env') is not None and (q := v['env'][int((t + .3) * 50):int((t + 1.1) * 50)]).size and q.mean() > (x ** 2).mean() / 10: return
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)), 2 ** 18)); f = np.fft.rfftfreq(2 ** 18, 1 / SR); X[f < 60] = 0; hz = float(f[int(X.argmax())]); rest = X[(f < hz / 1.06) | (f > hz * 1.06)].max()
    if 20 * np.log10(X.max() / max(rest, 1e-12)) < 8: return
    m = 69 + 12 * np.log2(hz / (au.song.a4 if au.song else 440)); pcs = getattr(au, 'pcs', None)
    if pcs is None:
        k = au.work.key_at(b); c = au.work.chord_at(b); pcs = {float(k.tonic_pc + s) % 12 for s in k.scale.steps} | ({float(q) % 12 for q in c.pcs()} if c else set())
    d = min(((m - q + 6) % 12 - 6 for q in pcs), key=abs)
    if abs(d) > .35: yield Hit(b, (l.of,), f"最后一声 {l.name} 的余音停在 {hz:.0f} Hz，比最近的调内音{'高' if d > 0 else '低'} {abs(d) * 100:.0f} 音分，单独听是一个跑调的音")


def _with_pcs(au, pcs): au.pcs = pcs; return au


# ───────────────────────── 听得清 ─────────────────────────
def _pair(lead_db, other='chords'):
    a, b = _tone(f=(440, 880, 1320), a=.05 * 10 ** (lead_db / 20)), _tone(f=(440, 660, 880, 1100, 1320, 1760))
    return _au(a + b, stat=dict(mel=_trk('lead', a), keys=_trk(other, b)))


@audio_rule("lead_masked", "旋律被盖住", "*", "必须", "主角在自己最突出的频段里，比其余各轨之和还低 6 dB 以上的时间超过一半", fix="伴奏让 2–4 dB 或移开八度，再考虑抬旋律",
            source="同时掩蔽，低频向高频扩散更多", exceptions="复调、简约、氛围、无调性等声部平等的语汇不查；几条主角轨合起来算", bad=lambda: _pair(-24), good=lambda: _pair(3))
def _(au):
    lead = au.role('lead', 'voice')
    if not au.spec['mask'] or not (r := M.over_rest({k: v['bands'] for k, v in au.stat.items()}, lead)): return
    s, act = r; bad = act & (s < M.LOST)
    if act.any() and bad.sum() > .5 * act.sum(): yield Hit(au.beat(float(np.flatnonzero(bad)[0]) * M.HOP / SR), tuple(lead), f"{'、'.join(lead)} 有 {bad.sum() / act.sum():.0%} 的时间听不清（中位低 {-np.median(s[act]):.0f} dB）")


@audio_rule("track_inaudible", "写了却听不见的轨", "*", "应当", "伴奏轨在自己最突出的频段里比其余低 18 dB 以上的时间超过一半", fix="删掉它，或移到空着的音区", source="每条轨都要有在场的理由",
            exceptions="texture、fx；与别的轨同音叠奏（叠音加厚）", bad=lambda: _pair2(-40), good=lambda: _pair2(-6))
def _(au):
    if len(au.stat) < 2: return
    for k, (med, s, act) in au.hear.items():
        if au.stat[k]['role'] in ('lead', 'voice', 'texture', 'fx') or not act.any(): continue
        r = (act & (s < -18)).sum() / act.sum()
        if r > .5 and not _doubles(au, k): yield Hit(None, (k,), f"{k} 有 {r:.0%} 的时间被完全盖住（中位低 {-med:.0f} dB）")


def _pair2(d):
    a, b = _tone(f=(440, 880, 1320)), _tone(f=(440, 660, 880), a=.05 * 10 ** (d / 20)); return _au(a + b, stat=dict(mel=_trk('lead', a), pad=_trk('pad', b)))


@audio_rule("bass_small_speaker", "小音箱上听不到贝斯", "pop electronic hiphop latin blues", "应当", "贝斯轨 160 Hz 以上的能量比整轨低 25 dB 以上，音多于 8 个，也没有别的轨在叠它",
            fix="贝斯加 E.sat(drive=8)，或叠一层低通锯齿，补出 2–5 次谐波", source="缺失基频：耳朵靠谐波认出音高（Roads 心理声学部分）", exceptions="俱乐部专用的纯 sub",
            bad=lambda: _au(_tone(f=(45,)), stat=dict(b=_trk('bass', _tone(f=(45,), w=0), notes=16))), good=lambda: _au(_tone(f=(45, 90, 180, 270)), stat=dict(b=_trk('bass', _tone(f=(45, 90, 180, 270)), notes=16))))
def _(au):
    for k in au.role('bass'):
        p = au.stat[k]['bands'].sum(0); r = DB(p[9:].sum()) - DB(p.sum())
        if au.stat[k]['notes'] > 8 and r < -25 and not _doubles(au, k): yield Hit(None, (k,), f"{k} 在 160 Hz 以上比整轨低 {-r:.0f} dB，手机上等于没有贝斯")


def _kb_ex(slip):
    """底鼓每拍一下同一个样子；低音长音：slip 是每拍相位错开几分之一圈"""
    fs = SR // 100; t = np.arange(16 * fs // 2) / fs; k = t % .5; kick = np.sin(2 * np.pi * 48 * k) * np.exp(-k * 7) * .2; bass = np.sin(2 * np.pi * (48 + 2 * slip) * t) * .12
    trk = lambda r, y: dict(notes=16, role=r, fx=[], lufs=-20.0, bands=M.thirds(_tone()), low=y.astype(np.float32))
    return M.Au(_tone(), {'kick': trk('drums', kick), 'bass': trk('bass', bass), '_': dict(beats=[i / 2 for i in range(17)])}, idiom='electronic', sections=[])


@audio_rule("kick_bass_phase", "底鼓和低音忽强忽弱地抵消", "electronic hiphop pop", "应当", "20–120 Hz 里，底鼓加低音的实际能量与两轨各自能量之和相比，连续 8 拍以上忽多忽少，起伏超过 2 dB；而底鼓自己每拍一样：两者频率差得很近，相位一拍拍错开，低频就一下重一下轻",
            fix="低音让开底鼓的那一下（E.duck(side=\"底鼓轨\", below=150)，或把低音写在反拍），或把底鼓的音高调成低音的根音、每拍和底鼓同刻重新起音", source="同频叠加的相长相消；分轨实测", exceptions="低音比底鼓低 10 dB 以上；低音跟着底鼓一起重新起音，相位关系不变的（808）",
            bad=lambda: _kb_ex(.33), good=lambda: _kb_ex(0))
def _(au):
    S = au.song; B = [(b, S.tm(b) - au.t0) for b in range(int(S.barb[-1]) + 1)] if S else [(None, t) for t in au.G.get('beats', [])]; fs = au.sr / 100; en = lambda y, i, j: float((y[i:j] ** 2).sum()) + 1e-12
    bar = (lambda b: (b - S.barb[S._bar(b)], S.met[S._bar(b)].bar)) if S else (lambda b: (0, 1))
    for k, v in au.stat.items():
        if v.get('low') is None or v['role'] not in ('drums', 'perc') or au.work is not None and not any(l.of == k and re.search('kick|cajon', l.name) for l in au.work.lines): continue
        for q, u in au.stat.items():
            if u.get('low') is None or u['role'] != 'bass': continue
            a, b = v['low'], u['low']; run, best = [], None; top = max((en(a, int(t * fs), int(s * fs)) for (_, t), (_, s) in zip(B, B[1:]) if t >= 0), default=0)
            for (x, t), (_, s) in [*zip(B, B[1:]), ((None, -1), (None, -1))]:
                i, j = int(t * fs), int(s * fs); ok = 0 <= i < j <= min(len(a), len(b)) and (ka := en(a, i, j)) > top / 10 and en(b, i, j) > ka / 10
                if ok: run.append((x, DB(en(a[i:j] + b[i:j], 0, j - i) / (ka + en(b, i, j))), DB(ka))); continue
                if len(run) >= 8:
                    pos = {}
                    for x_, _, e in run: pos.setdefault(bar(x_)[0] if x_ is not None else 0, []).append(e)
                    d = np.ptp([r[1] for r in run])
                    if d > 2 and all(np.ptp(e) < .5 for e in pos.values()) and (best is None or d > best[0]): best = (d, run[0][0], len(run))
                run = []
            if best: yield Hit(best[1], (k, q), f"{k} 与 {q} 从这里起 {best[2]} 拍，低频叠起来的能量逐拍起伏 {best[0]:.1f} dB（底鼓自己每拍都一样）")


@audio_rule("harsh", "2.5–5 kHz 刺耳", "pop electronic hiphop jazz film latin blues", "建议", "响处（离最响 15 dB 以内）有十分之一以上的时间，2.5–5 kHz 比 500–2000 Hz 还强 1 dB 以上", fix="最亮的那条轨 E.eq(f3=3500, g3=-3)；锯齿低通到 6–8 kHz",
            source="等响曲线（ISO 226）在 2–5 kHz 最敏感", exceptions="只有鼓镲的段落；唢呐、板胡等本色尖亮的乐器", bad=lambda: _au(_tone(f=(3000, 3500, 4000, 700, 4500)), stat=dict(a=dict(bands=np.ones((3, 30))), b=dict(bands=np.ones((3, 30))))), good=lambda: _au(_tone(), stat=dict(a=dict(bands=np.ones((3, 30))), b=dict(bands=np.ones((3, 30))))))
def _(au):
    if len([k for k, v in au.stat.items() if v['role'] not in ('drums', 'perc', 'fx')]) < 2: return
    P = M.bandpow(au.mix.mean(1), [500, 2000, 2500, 5000], hop=4096); t = P.sum(1); on = t > np.percentile(t, 95) * .03; d = M.db(P[on, 2]) - M.db(P[on, 0])
    if len(d) and np.percentile(d, 90) > 1: yield Hit(None, (), f"最亮的十分之一时间里高出 {np.percentile(d, 90):.0f} dB")


@audio_rule("lowmid_pile", "200–500 Hz 堆成一团", "pop electronic hiphop film jazz blues latin", "建议", "四条以上的轨都有三分之一多的能量在 200–500 Hz，且成品该段比 500–2000 Hz 高 4 dB 以上", fix="先删一条，再把一条移高八度，最后才 E.eq(f2=300, g2=-3)",
            source="mix 常识；临界频带内叠得越多越糊", exceptions="低音弦乐、男声合唱等有意的暗厚", bad=lambda: _pile(4), good=lambda: _pile(2))
def _(au):
    k = [t for t, v in au.stat.items() if v['role'] not in ('fx', 'texture') and v['bands'][:, 10:14].sum() > .35 * v['bands'].sum()]
    if len(k) < 4: return
    P = M.bandpow(au.mix.mean(1), [250, 500, 2000]).sum(0); d = DB(P[0]) - DB(P[1])
    if d > 4: yield Hit(None, tuple(k), f"{'、'.join(k)} 都挤在 200–500 Hz，成品这一段高出 {d:.0f} dB")


def _pile(n): x = _tone(f=(260, 300, 350, 400)); return _au(x if n > 3 else _tone(), stat={f't{i}': _trk('chords', x) for i in range(n)})


# ───────────────────────── 立体声 ─────────────────────────
def _anti(a, b): x = _tone(6, w=1).copy(); x[int(a * SR):int(b * SR), 1] *= -1; return x


@audio_rule("phase_global", "左右反相", "*", "必须", "全曲左右相关为负，或合成单声道后响度掉 4 LU 以上（左右各自独立只掉 3）", fix="减小 width，去掉 E.haas，查哪一轨一侧反相",
            source="相关系数 r 的定义：单声道能量 = (1+r)/2", exceptions="只给耳机听的双耳作品（写 allow，另交单声道版）", bad=lambda: _au(_anti(0, 6)), good=lambda: _au(_tone()))
def _(au):
    r, l = M.corr(au.mix), M.mono_loss(au.mix)
    if r < 0 or l > 4: yield Hit(None, (), f"左右相关 {r:+.2f}，合成单声道后掉 {l:.1f} LU")


@audio_rule("phase_local", "有一段左右反相", "*", "应当", "0.4 秒窗的左右相关连续 1 秒以上低于 -0.2；或某条轨自身低于 -0.3", fix="这一段或这一轨 width 降到 1 以下；要宽就 players=2", source="实测：中间两小节反相，全曲平均看不出来",
            exceptions="氛围语汇；fx、texture 轨", bad=lambda: _au(_anti(2, 4)), good=lambda: _au(_tone(6)))
def _(au):
    if au.spec['wide']: return
    q = np.r_[0, (M.corr_frames(au.mix) < -.2).astype(int), 0]; e = np.flatnonzero(np.diff(q))
    for a, b in zip(e[::2], e[1::2]):
        if b - a >= 3: yield Hit(au.beat(a * .4), (), f"{a * .4:.1f}–{b * .4:.1f} 秒左右反相，手机外放会变薄")
    for k, v in au.stat.items():
        if v['role'] not in ('fx', 'texture') and v.get('corr', 1) < -.3: yield Hit(None, (k,), f"{k} 自己左右反相（相关 {v['corr']:+.2f}）")


@audio_rule("mono_lead", "主角合成单声道后变轻", "*", "应当", "lead、voice、bass 轨合成单声道后响度掉 3.5 LU 以上", fix="主角不用 E.haas，width ≤ 1.2；宽度交给混响", source="左右各自独立时掉 3 LU，再多就是互相抵消",
            bad=lambda: _au(_tone(), stat=dict(v=_trk('voice', _anti(0, 6)))), good=lambda: _au(_tone(), stat=dict(v=_trk('voice', _tone()))))
def _(au):
    for k in au.role('lead', 'voice', 'bass'):
        if au.stat[k].get('mono_loss', 0) > 3.5: yield Hit(None, (k,), f"{k} 在单声道里掉 {au.stat[k]['mono_loss']:.1f} LU")


@audio_rule("low_wide", "低频不在中间", "*", "应当", "120 Hz 以下侧信号比中信号高出该语汇的上限，且低频占全曲 2% 以上", fix="E.mono_below(freq=120)；贝斯和底鼓 pan=0", source="黑胶切割与大功率系统要求低频同相（Katz 附录）",
            exceptions="管弦乐里低音提琴偏一侧是座次，上限放到 0 dB", bad=lambda: _au(_wide(-1)), good=lambda: _au(_wide(1)))
def _(au):
    l, r = au.mix[:, 0], au.mix[:, 1]; m, s = (M.bandpow(q, [20, 120, 20000]).sum(0) for q in ((l + r) / 2, (l - r) / 2)); d = DB(s[0]) - DB(m[0])
    if d > au.spec['lows'] and m[0] + s[0] > .02 * (m.sum() + s.sum()): yield Hit(None, (), f"120 Hz 以下侧/中 {d:+.0f} dB（上限 {au.spec['lows']:g}）")


def _wide(q): a, b = _tone(f=(60, 80), a=.1), _tone(); return a * np.array([1, q], np.float32) + b


@audio_rule("lr_imbalance", "左右不平衡", "*", "应当", "全曲左右能量差大于 4 dB", fix="把偏的轨往中间收，或对侧配一条音区、密度相近的", source="全部声像的平均应在中间附近",
            exceptions="只有一条轨时不查（采样鼓组自带摆位）", bad=lambda: _au(_tone() * np.array([1, .5], np.float32)), good=lambda: _au(_tone()))
def _(au):
    d = DB((au.mix[:, 0] ** 2).mean()) - DB((au.mix[:, 1] ** 2).mean())
    if abs(d) > 4 and len(au.stat) != 1: yield Hit(None, (), f"{'左' if d > 0 else '右'}边响 {abs(d):.1f} dB")


# ───────────────────────── 空间与处理器 ─────────────────────────
@audio_rule("too_wet", "混响太多", "*", "应当", "全部混响、回声返回的响度与干声之差超过该语汇的上限（流行 -9 LU，古典 -5，影视 -3，氛围 +3）", fix="送量各降 4–6 dB，或给返回加 E.duck", source="湿声比干声低 9 dB 时听众已判为过湿（De Man 等综述）",
            exceptions="有意的远景（写 allow）；混响后面接了 E.gate 的门限混响是鼓声本身，不算湿声", bad=lambda: _au(_tone(), dry_lufs=-18.0, wet_lufs=-20.0), good=lambda: _au(_tone(), dry_lufs=-18.0, wet_lufs=-34.0))
def _(au):
    d, w = au.G.get('dry_lufs'), au.G.get('wet_lufs')
    if d is not None and w is not None and d > -90 and w - d > au.spec['wet_max']: yield Hit(None, (), f"湿声比干声只低 {d - w:.0f} LU（上限 {-au.spec['wet_max']:g}）")


@audio_rule("wet_low", "低频进了混响", "pop electronic hiphop jazz blues latin", "建议", "湿声里 200 Hz 以下占到 -10 dB 以上，且湿声比干声低不到 20 LU", fix="E.reverb(lowcut=250)；贝斯和底鼓不送混响", source="混响返回高通惯例 200–600 Hz",
            exceptions="管风琴、低频冲击的长尾", bad=lambda: _au(_tone(), dry_lufs=-18.0, wet_lufs=-30.0, wet_low=-4.0), good=lambda: _au(_tone(), dry_lufs=-18.0, wet_lufs=-30.0, wet_low=-18.0))
def _(au):
    G = au.G
    if G.get('wet_low', -99) > -10 and G['dry_lufs'] - G['wet_lufs'] < 20: yield Hit(None, (), f"湿声里 200 Hz 以下占 {G['wet_low']:.0f} dB")


def _procs(au):
    for k, v in au.info.items():
        if k != '_': yield from ((k, f) for f in v.get('fx') or [])
    for b, v in (au.G.get('buses') or {}).items(): yield from ((f"总线 {b}", f) for f in v['fx'])
    yield from (("母带前", f) for f in au.G.get('master', {}).get('fx') or [])


_CN = dict(comp='压缩器', gate='噪声门', expander='扩展器', deess='去齿音', duck='闪避')
_c = lambda **k: dict(name='comp', gr99=4.0, gr50=2.0, mix=1.0, rms=-18.0) | k


@audio_rule("processor_inactive", "处理器根本没动作", "*", "必须", "压缩、去齿音、扩展、门、闪避的动作量 99 分位不到 0.5 dB", fix="按报告里的电平改阈值，或删掉它", source="实测：阈值写在信号之上时，输出与输入逐样本相同",
            exceptions="limiter 可以只作保护", bad=lambda: _au(_tone(), stat=dict(a=dict(fx=[_c(gr99=.1)]))), good=lambda: _au(_tone(), stat=dict(a=dict(fx=[_c()]))))
def _(au):
    for k, f in _procs(au):
        if f['name'] in _CN and f['gr99'] < .5: yield Hit(None, (k,), f"{k} 的{_CN[f['name']]} E.{f['name']} 等于没加；这里有声处约 {f['rms']:g} dBFS RMS")


@audio_rule("overcompressed", "单轨压死", "*", "应当", "压缩器在有声处有一半以上时间压掉 10 dB 以上，且不是并联（mix ≥ 0.5）", fix="ratio 降到 2–3，阈值升 6 dB；要密实用 mix=0.4 并联", source="Izhaki《Mixing Audio》压缩器一章",
            exceptions="有意挤压的房间话筒、OTT 声（写 allow）", bad=lambda: _au(_tone(), stat=dict(a=dict(fx=[_c(gr99=18.0, gr50=14.0)]))), good=lambda: _au(_tone(), stat=dict(a=dict(fx=[_c()]))))
def _(au):
    for k, f in _procs(au):
        if f['name'] == 'comp' and f['gr50'] > 10 and f['mix'] >= .5: yield Hit(None, (k,), f"{k} 一半以上的时间被压 {f['gr50']:.0f} dB")


# ───────────────────────── 谱面上就看得出来的 ─────────────────────────
def _E(name, **k):
    from ..render import FxCall
    return FxCall(name, k)


def _fx(w, *names, roles=None):
    """(轨, 效果, 取参数的函数)；参数是自动化时取最大值"""
    from ..fx import FX
    if w.song is None: return
    for t in w.song.tracks.values():
        if roles and t.role not in roles: continue
        for f in t.fx:
            if f.name in names:
                def g(k, f=f):
                    v = f.p.get(k, FX[f.name].params[k].default)
                    return max(v.values) if hasattr(v, 'values') and not isinstance(v, dict) else v
                yield t, f, g


def _ms(w, v):
    from types import SimpleNamespace as S
    from ..fx import _ms as ms
    return float(ms(v, S(bpm=w.tempo)))


class _As:
    """例子用：只报乐器名、不出声的音源"""
    def __init__(s, name): s.instr = instr(name); s.family, s.range = s.instr.family, s.instr.range


BARS = {'glockenspiel', 'tubular_bells', 'church_bells', 'vibraphone', 'celesta', 'xylophone', 'marimba', 'music_box', 'crotales'}


@rule("fixed_pitch_bars", "音条乐器跟不上律制", "classical romantic counterpoint modal pop jazz film", "应当", "钟琴、管钟、颤音琴、钢片琴的音条出厂就按平均律定死，曲子用了别的律制或标准音高，它会与别人差着音分",
      fix="这一层换成弦、管、拨弦，或让它单独响、不与别人齐奏", exceptions="自己造的或另调过律的琴（请破格说明）；偏差在 8 音分以内", source="音条的音高只能靠锉削改变",
      bad=dict(tuning='just', key='C', chords='I | IV', bells=('3 6 3 6 | 6 4 6 4', dict(source=_As('glockenspiel'), at='C6')), bass='1 - - - | 4 - - -'),
      good=dict(tuning='just', key='C', chords='I | IV', harp=('3 6 3 6 | 6 4 6 4', dict(source=_As('harp'), at='C5')), bass='1 - - - | 4 - - -'), ear="音准")
def _(w):
    k = 12 * np.log2(getattr(w.song, 'a4', 440) / 440) if w.song is not None else 0
    for l in w.lines:
        if l.inst is None or l.inst.name not in BARS or w.scope and l.idiom not in w.scope: continue
        bad = [(n, 100 * (n.midi + k - round(n.midi + k))) for n in l.notes if abs(n.midi + k - round(n.midi + k)) > .08]
        if bad: yield Hit(bad[0][0].beat, (l.name,), f"{l.inst.zh} 有 {len(bad)} 个音要偏 {max((abs(c) for _, c in bad)):.0f} 音分，音条调不了")


@rule("bass_off_center", "贝斯摆到一边", "pop electronic hiphop jazz blues latin", "应当", "role=bass 的轨固定声像偏离中间超过 0.3", fix="pan=0；要宽只宽 200 Hz 以上", source="低频定位弱而占余量多，居中最省；<200 Hz 居中是配平惯例",
      exceptions="复刻六十年代的硬分声道（写 allow）", bad=dict(b=("1 - 5 -", dict(role='bass', pan=.6))), good=dict(b=("1 - 5 -", dict(role='bass', pan=0))))
def _(w):
    for t in w.song.tracks.values() if w.song else ():
        if t.role == 'bass' and isinstance(t.pan, (int, float)) and abs(t.pan) > .3: yield Hit(None, (t.name,), f"{t.name} 的 pan={t.pan:g}")


@rule("haas_core", "给主角或低音用哈斯加宽", "*", "应当", "lead、voice、bass、drums 轨上有 E.haas 且 mix > 0.5", fix="players=2 换两次演奏，或只给次要声部加", source="合成单声道时在 1/(2τ) 处抵消：8 毫秒 → 62.5 Hz，正落在贝斯上",
      bad=dict(a=("1 2 3 5", dict(fx=[_E('haas', time=8.0)]))), good=dict(a=("1 2 3 5", dict(role='counter', fx=[_E('haas', time=15.0)]))))
def _(w):
    for t, f, g in _fx(w, 'haas', roles=('lead', 'voice', 'bass', 'drums')):
        if g('mix') > .5: yield Hit(None, (t.name,), f"{t.name} 延迟 {g('time'):g} 毫秒，单声道里 {500 / g('time'):.0f} Hz 一带会被抵消")


@rule("duck_stuck", "侧链放不回来", "electronic pop hiphop", "应当", "按拍触发的 E.duck：压住加放回的时间超过触发间隔，且深度大于 6 dB", fix="release 取触发间隔的 0.7 倍以内", source="音量还没回来又被压下去，等于整轨变轻",
      bad=dict(a=("1 - - -", dict(role='pad', fx=[_E('duck', depth=12.0, every='1/4', release='1/2')]))), good=dict(a=("1 - - -", dict(role='pad', fx=[_E('duck', depth=12.0)]))))
def _(w):
    for t, f, g in _fx(w, 'duck'):
        if g('side') or g('depth') <= 6 or isinstance(g('release'), list): continue
        e, r = _ms(w, g('every')), _ms(w, g('release')) + _ms(w, g('hold'))
        if r > e * 1.02: yield Hit(None, (t.name,), f"{t.name} 每 {e:.0f} 毫秒压一次，放回却要 {r:.0f} 毫秒")


@rule("fast_comp_low", "起放太快把低频压出失真", "*", "应当", "bass 轨压缩器的起压和恢复都短于最低音的一个周期", fix="attack ≥ 10、release ≥ 60 毫秒", source="增益在一个波形周期之内来回变，就是波形失真（Izhaki 压缩器一章）",
      exceptions="有意要失真就用 E.sat", bad=dict(b=("1 - 5, -", dict(role='bass', at='C2', fx=[_E('comp', attack=1.0, release=8.0)]))), good=dict(b=("1 - 5, -", dict(role='bass', at='C2', fx=[_E('comp', attack=15.0, release=120.0)]))), ear="起音")
def _(w):
    for t, f, g in _fx(w, 'comp', roles=('bass',)):
        lo = min((n.midi for l in w.lines if l.of == t.name for n in l.notes), default=None)
        if lo is None or isinstance(g('attack'), list) or isinstance(g('release'), list): continue
        T = 1000 / (440 * 2 ** ((lo - 69) / 12))
        if max(_ms(w, g('attack')), _ms(w, g('release'))) < T: yield Hit(None, (t.name,), f"{t.name} 最低音一个周期 {T:.0f} 毫秒，起压 {_ms(w, g('attack')):g}、恢复 {_ms(w, g('release')):g} 毫秒都比它短")


@rule("dist_thirds", "重失真上弹三和弦", "pop blues electronic", "应当", "E.sat 的 drive ≥ 18 dB（非并联）的轨，低于 C4 处同时响三个以上音级且含三度", fix="voicing=\"power\"，三度交给另一条干净的轨", source="互调失真：三度的差音不在和弦内，听成一团",
      exceptions="有意要糊的噪音墙（写 allow）", bad=dict(chords='C', g=("(1, 3, 5,) - (4, 6, 1) -", dict(role='chords', at='C4', fx=[_E('sat', drive=24.0)]))), good=dict(chords='C', g=("(1, 5, 1) - (4, 1 4) -", dict(role='chords', at='C4', fx=[_E('sat', drive=24.0)]))), ear="起音")
def _(w):
    for t, f, g in _fx(w, 'sat'):
        if g('drive') < 18 or g('mix') < .5: continue
        at = {}
        for l in w.lines:
            if l.of == t.name and not l.drums:
                for n in l.notes: at.setdefault(round(n.beat, 4), []).append(n)
        for b, ns in sorted(at.items()):
            m = sorted(n.midi for n in ns); pcs = {round(x) % 12 for x in m}
            if len(pcs) >= 3 and m[0] < 60 and any(round(y - x) in (3, 4) for x in m for y in m if y > x): yield Hit(b, (t.name,), f"{t.name} 在重失真里弹了含三度的和弦"); break


@rule("delay_off_grid", "回声不合拍", "pop electronic hiphop film", "建议", "E.delay 的间隔写成大于 130 的毫秒数，反馈 > 0.25、mix > 0.15，和最近的时值差 4% 以上", fix="写成 \"1/8d\" 这类时值", source="回声一多，不合拍就像走错了步",
      exceptions="130 毫秒以下的短回声；dub、氛围的自由回声", bad=dict(tempo=120, a=("1 2 3 5", dict(fx=[_E('delay', time=410.0, feedback=.5, mix=.4)]))), good=dict(tempo=120, a=("1 2 3 5", dict(fx=[_E('delay', time='1/8d', feedback=.5, mix=.4)]))))
def _(w):
    for t, f, g in _fx(w, 'delay'):
        v = g('time')
        if not isinstance(v, (int, float)) or v <= 130 or g('feedback') <= .25 or g('mix') <= .15: continue
        q = 60000 / w.tempo; near = min((q * k for b in (.125, .25, .5, 1, 2) for k in (b, b * 1.5, b * 2 / 3)), key=lambda z: abs(z - v))
        if abs(v / near - 1) > .04: yield Hit(None, (t.name,), f"{t.name} 的回声 {v:g} 毫秒，最近的时值是 {near:.0f} 毫秒")


@rule("reverb_smear", "混响把换和弦糊在一起", "pop jazz classical counterpoint hiphop latin blues", "建议", "主要乐器自带 mix ≥ 0.35 的混响，衰减时间超过和弦长度的两倍，相邻和弦又有半音冲突", fix="decay 缩到不超过一个和弦的长度，或换 room、plate",
      source="前一个和弦的余音还在，与新和弦的音相差半音", exceptions="氛围、长音踏板；结尾", bad=dict(tempo=120, chords='C | Db | C | Db', a=("1 - - - | b2 - - - | 1 - - - | b2 - - -", dict(fx=[_E('reverb', decay=6.0, mix=.5)]))),
      good=dict(tempo=120, chords='C | F | C | F', a=("1 - - - | 1 - - - | 1 - - - | 1 - - -", dict(fx=[_E('reverb', decay=1.5, mix=.3)]))))
def _(w):
    ch = [(b - a, c) for a, b, c in w.chords]
    clash = sum(any((x - y) % 12 in (1, 11) for x in c0.pcs() for y in c1.pcs() if not {round(x) % 12} & {round(z) % 12 for z in c1.pcs()} and not {round(y) % 12} & {round(z) % 12 for z in c0.pcs()}) for (_, c0), (_, c1) in zip(ch, ch[1:]))
    if len(ch) < 2 or clash < .5 * (len(ch) - 1): return
    sec = float(np.median([d for d, _ in ch])) * 60 / w.tempo
    for t, f, g in _fx(w, 'reverb'):
        if t.role not in ('fx', 'texture', 'pad') and g('mix') >= .35 and g('decay') > 2 * sec: yield Hit(None, (t.name,), f"{t.name} 的混响 {g('decay'):g} 秒，每个和弦只有 {sec:.1f} 秒")
