"""Song → 音频。

信号流（每一级的电平都是定好的，所以阈值写多少就是多少）：
  音源 → 低切（随该轨最低音走）→ 归到工作电平（写 mf 时约 -18 dBFS RMS）→ 轨道效果 → 宽度、声像
  → 角色响度（“这件乐器写 mf 时”的目标，谱面写得轻就真的轻）→ gain → 送量/编组 → 总线 → 母带（idiom 决定）→ 成品
"""
import hashlib, os, re, subprocess, time, zlib
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
import numpy as np
import soundfile as sf
from . import idioms, measure
from .ir import SR, Note, TempoMap
from .grid import YueError
from .instruments import pedalboard
from .song import Auto, near
from .env import cache_dir, ffmpeg, trim_cache

WORK = -15.0          # 工作电平：双声道 -15 LUFS ≈ 每声道 RMS -18 dBFS（0 VU 的惯例），效果的默认阈值按它定
MF = .62              # mf 的力度值（song.LEVELS）
PRE = .01             # 文件头留白，免得第一个音头被切


# ───────────────────────── E.xxx ─────────────────────────
class FxCall:
    def __init__(self, name, p): self.name, self.p = name, p
    def __repr__(self): return f"{self.name}({', '.join(f'{k}={v!r}' for k, v in self.p.items())})"


def _check_auto(name, k, v, spec):
    """at("…") 写的自动化：参数要能走曲线，每个数值要在范围内"""
    if not (spec.curve and spec.kind in ('num', 'time', 'rate')): raise YueError(f"{name}.{k} 不能随时间变，只收单个值")
    for w in v.text.split():
        try: x = float(w.rsplit('=', 1)[1])
        except (IndexError, ValueError): continue            # 位置写法由 Auto 自己核对
        if not spec.lo <= x <= spec.hi: raise YueError(f"{name}.{k} 的 {w} 越界，合法范围 {spec.lo}..{spec.hi} {spec.unit}")


class _FxNS:
    """E.reverb(decay=1.8, mix=.2)：名字、参数名、取值范围当场核对"""
    def __getattr__(self, name):
        if name.startswith('__'): raise AttributeError(name)
        from .fx import FX, resolve
        if name not in FX: near(name, FX, '效果')
        def mk(*a, **p):
            if a: raise YueError(f"E.{name} 的参数要写名字，如 E.{name}({next(iter(FX[name].params))}=…)")
            for k, v in p.items():
                if k not in FX[name].params: near(k, FX[name].params, f'{name} 参数')
                if isinstance(v, Auto): _check_auto(name, k, v, FX[name].params[k])
            resolve(name, {k: v for k, v in p.items() if not isinstance(v, Auto)})
            return FxCall(name, p)
        return mk


E = _FxNS()


class Ctx:
    def __init__(s, rng, bpm, beats, side, log): s.rng, s.bpm, s.beats, s.side, s.log = rng, bpm, beats, side, log


# ───────────────────────── 自带音源 ─────────────────────────
class Clip:
    """外部音频当音源：每个音触发一次（人声录音、采样、环境声）。keep_pitch=False 时按音高变速（root 是原速对应的音）"""
    family = 'synth'; range = (0, 127); trigger = True
    def __init__(self, path, gain=0.0, start=0.0, keep_pitch=True, root=60):
        if isinstance(path, np.ndarray): self.path, x, sr = hashlib.sha1(path.tobytes()).hexdigest(), np.asarray(path, np.float32), SR
        else:
            if not Path(path).is_file(): raise YueError(f"Clip 找不到音频文件 {path}")
            st = Path(path).stat(); self.path = f"{path}|{st.st_size}|{st.st_mtime_ns}"; x, sr = sf.read(str(path), dtype='float32', always_2d=True)
        if not -60 <= gain <= 40: raise YueError(f"Clip 的 gain={gain} 超出 -60..40 dB")
        x = measure.load(x, sr)
        if not 0 <= start * SR < len(x): raise YueError(f"Clip 的 start={start} 秒不在素材内（长 {len(x) / SR:.2f} 秒）")
        self.start, self.gain = start, gain; self.x = x[int(start * SR):] * np.float32(10 ** (gain / 20)); self.keep, self.root = keep_pitch, root; self._memo = {}

    def render(self, n, sr, rng):
        x = self.x
        if not self.keep:                                    # 变速：先低通再抽取（多相重采样），升调不会折回混叠
            k = round(float(n.pitch[0, 1]) - self.root, 3)
            if k not in self._memo:
                from scipy.signal import firwin, resample_poly
                f = Fraction(2 ** (-k / 12)).limit_denominator(300); m = max(f.numerator, f.denominator); h = firwin(64 * m + 1, .92 / m, window=('kaiser', 9)).astype(np.float32)
                self._memo[k] = resample_poly(x, f.numerator, f.denominator, axis=0, window=h).astype(np.float32)
            x = self._memo[k]
        m = min(len(x), int((n.dur + .02) * sr)); y = x[:m].copy(); k = min(m, int(.02 * sr)); y[m - k:] *= np.linspace(1, 0, k)[:, None]
        k = min(m, 96)
        if m and np.abs(y[0]).max() > .003: y[:k] *= np.linspace(0, 1, k)[:, None]     # 从波形中间切进来的素材补 2 毫秒淡入
        return (y * (n.vel / .7)).astype(np.float32)


class Fn:
    """逃生口：任意函数当音源。f(freq数组, t数组, note, rng) → 单声道或 (n,2)"""
    family = 'synth'; range = (0, 127)
    def __init__(self, f, tail=.2, **p): self.f, self.tail, self.p = f, tail, p
    def render(self, n, sr, rng):
        t = np.arange(int((n.dur + self.tail) * sr)) / sr
        hz = 440 * 2 ** ((np.interp(t, n.pitch[:, 0], n.pitch[:, 1]) - 69) / 12)
        y = np.asarray(self.f(hz, t, n, rng), dtype=np.float32)
        if y.shape[:1] != t.shape: raise YueError(f"Fn 的函数要返回 {len(t)} 个样点（或 ({len(t)}, 2)），收到 {y.shape}")
        rel = np.clip(1 - (t - n.dur) / max(self.tail, 1e-3), 0, 1); y = y * n.vel * (rel if y.ndim == 1 else rel[:, None])
        return np.stack([y, y], 1).astype(np.float32) if y.ndim == 1 else y.astype(np.float32)


# ───────────────────────── 自动化 ─────────────────────────
def ramp(c, sec=.005):
    """同一时刻写两个值 = 突变：在前 5 毫秒里滑过去，到点时已是新值；不会有样点级跳变"""
    c = np.array(c, float)
    for i in range(len(c) - 2, -1, -1):
        if c[i, 1] != c[i + 1, 1] and c[i + 1, 0] - c[i, 0] < sec: c[i, 0] = c[i + 1, 0] - sec
        else: c[i, 0] = min(c[i, 0], c[i + 1, 0])
    return c


def _points(song, v):
    """Auto → [[秒, 值]…]，同一时刻的两个值保持书写的先后"""
    pts = [(song.tm(b), float(x)) for w in v.text.split() for a, x in [w.rsplit('=', 1)] for b in song.pos(a)]
    return np.array(sorted(pts, key=lambda q: q[0]))


def _res(song, v, off):
    if isinstance(v, Auto): c = ramp(_points(song, v))
    elif isinstance(v, (list, tuple, np.ndarray)) and len(v) and np.ndim(v[0]) == 1 and not any(isinstance(q[1], str) for q in v): c = ramp(v)
    else: return v
    c[:, 0] -= off; return c


def _gain(song, v, off, n):
    """dB（标量或自动化）→ 线性增益"""
    v = _res(song, v, off)
    if isinstance(v, np.ndarray): v = np.interp(np.arange(n) / SR, v[:, 0], v[:, 1])[:, None]
    return np.asarray(10 ** (v / 20), np.float32)


# ───────────────────────── 演奏 ─────────────────────────
class _NO: choke = None


def _canon(k):
    from .patterns import drum
    try: return drum(k)
    except Exception: return k


def _rng(song, *k): return np.random.default_rng(zlib.crc32('/'.join(map(str, (song.seed, *k))).encode()))
def _idiom(song, tr=None): return (tr is not None and getattr(tr, 'idiom', None)) or getattr(song, 'idiom', None)


def performed(song, tr, who=0):
    """→ (谱面音, 演奏后的音)。who：群奏里第几个人，各人的松紧、揉弦各不相同"""
    from .perform import perform
    from .patterns import DRUMS
    sn = tr.snotes(); num = [replace(n, p={**n.p, '#': (i,), 'bar': n.beat - n.bar_beat}) for i, n in enumerate(sn)]; free = [n for n in num if 'free' in n.p]
    late = lambda n: replace(n, beat=n.beat + n.p['late'] / 60000 * song.tm.bpm(n.beat)) if n.p.get('late') else n      # 谱面拍位不含拖后，演奏时才加
    human = next(h for h in (tr.human, song.human, idioms.get(_idiom(song, tr))['human']) if h is not None)
    kw = dict(human=human, rng=_rng(song, tr.name, 'perform', *([who] if who else [])), glide=getattr(tr.source, 'patch', {}).get('glide'))
    fam = 'drums' if isinstance(tr.source, dict) else tr.family
    if (g := ensemble(tr)) is not None: kw['inst'] = g.instr
    if isinstance(tr.source, dict):                    # 鼓组：告诉演奏层哪一件的哪个记号有真录音
        from . import drums; from .instruments import generic
        a = drums.arts({_canon(k): tr.source[k] for k in dict.fromkeys(n.p.get('drum') for n in sn) if k in tr.source}); kw['inst'] = replace(generic('drums'), arts=a) if a else None
    out = perform([late(n) for n in num if 'free' not in n.p], song.tm, fam, sections=song.pulse(tr), pins=song.pins(tr), **kw)
    if free:                                         # 按秒循环的：另用一条每秒一拍的时间线演奏，不跟速度曲线
        sec = [replace(n, beat=n.p['free'][0] + n.p.get('late', 0) / 1000, beats=n.p['free'][1], p={k: v if k != 'line' else tuple((song.tm(b), x) for b, x in v) for k, v in n.p.items() if k != 'bar'}) for n in free]
        out = sorted(out + perform(sec, TempoMap([(0.0, 60.0)]), fam, **kw), key=lambda n: n.t)
    if not isinstance(tr.source, dict):
        if song.a4 != 440 and not getattr(tr.source, 'trigger', False):      # 标准音高只动发声，不动谱面；外来音频不跟着变速
            for n in out: n.pitch = np.column_stack([n.pitch[:, 0], n.pitch[:, 1] + 12 * np.log2(song.a4 / 440)])
        return sn, out
    for lane in dict.fromkeys(n.p.get('drum') for n in sn):
        if lane not in tr.source: near(lane, DRUMS, f'{tr.name} 鼓件')
    group = lambda n: DRUMS.get(_canon(n.p['drum']), _NO).choke; h = {}
    for n in out:
        if group(n): h.setdefault(group(n), []).append((sn[n.src[0]].beat, n))
    for ns in h.values():                                # 开镲被谱上下一次闭镲掐断。先后按谱面算：同一刻写着的两下，人性化谁先谁后都掐不着对方
        for i, (b, a) in enumerate(ns):
            if (nx := next((y for c, y in ns[i + 1:] if c > b + 1e-6), None)) is not None: a.p = {**a.p, 'choke': max(nx.t - a.t, .01)}
    return sn, out


def _key(obj):
    def d(o):
        if isinstance(o, Auto): return o.text
        if isinstance(o, np.ndarray): return o.tobytes()
        if isinstance(o, dict): return sorted((str(k), d(v)) for k, v in o.items())
        if isinstance(o, (list, tuple)): return [d(v) for v in o]
        if isinstance(o, Note): return (round(o.t, 6), round(o.dur, 6), d(o.pitch), o.vel, d(o.gain), d(o.bright), o.tie, d(o.p))
        if isinstance(o, FxCall): return (o.name, d(o.p))
        if callable(o) and hasattr(o, '__code__'): return o.__code__.co_code.hex() + str(o.__code__.co_consts) + repr([d(c.cell_contents) for c in o.__closure__ or ()])
        if hasattr(o, '__dict__'): return (type(o).__name__, d({k: v for k, v in o.__dict__.items() if not k.startswith('_') and not isinstance(v, np.ndarray)}))
        return repr(o)
    return hashlib.sha1(repr(d(obj)).encode()).hexdigest()[:16]


@lru_cache(None)
def _code():
    """发声代码的指纹：升级工具后旧缓存自动作废"""
    d = Path(__file__).parent; return hashlib.sha1(b''.join((d / f).read_bytes() for f in ('assets/calib.json', *(f'{m}.py' for m in ('sampler', 'calibrate', 'synth', 'perc', 'kit', 'render', 'measure', 'instruments', 'ir', 'pack', 'drums', 'fx'))))).hexdigest()


def _save(fp, x):
    """先写临时文件再改名：别的进程不会读到半截"""
    tmp = fp.with_name(f'{fp.stem}.{os.getpid()}.tmp.npy'); np.save(tmp, x)
    try: tmp.replace(fp)
    except OSError: tmp.unlink(missing_ok=True)


# ───────────────────────── 干声 ─────────────────────────
OWN = {'line', 'wrote', 'own', '#', 'lyric', 'drum', 'choke', 'dia', 'motif', 'pickup', 'bar', 'cents', 'late', 'free', 'stops', 'hand'}      # 引擎自己用的键，不传给音源


def swap(src, art, memo):
    """演奏法有对应的真实采样时换过去（拨奏、弦乐群震音、弱音小号、闷音吉他、slap），表在 instruments.SWAP"""
    from .instruments import swap_gm
    if not art or not hasattr(src, 'prog') or src.drum: return src
    if (own := getattr(src, 'using', lambda a: None)(art)) is not None: return own
    g = swap_gm(src.instr, art)
    if g is None: return src
    if g not in memo:
        from .sampler import sf
        memo[g] = sf(g, font='gu')
    return memo[g]


def _bare(x, t=None, p=None):
    return Note(x.t if t is None else t, x.dur, x.pitch, x.vel, x.gain, x.bright, x.tie, {k: v for k, v in (x.p if p is None else p).items() if k not in OWN})


RANK = {32.: -5, 16.: -3, 8.: 0, 16 / 3: -9, 4.: -4, 8 / 3: -9, 2.: -7, 1.6: -11, 4 / 3: -11, 1.: -12}      # 各列管子比 8 尺轻多少 dB（经验值）


def pull(notes):
    """管风琴音栓：每拉一个音栓多一列管子，按尺数移高低；最高处超出音管就低八度响（真琴的混合音栓也这样折回）"""
    by = {}
    for x in notes:
        for ft in x.p.get('stops') or (8.,):
            d = 12 * np.log2(8 / ft); d -= 12 * max(0, int(np.ceil((x.pitch[0, 1] + d - 115) / 12))); c = x.pitch.copy(); c[:, 1] += d
            g = np.array([[0.0, 0.0]]) if x.gain is None else np.atleast_2d(np.array(x.gain, float)).copy()
            if g.shape == (1, 1): g = np.array([[0.0, float(g[0, 0])]])
            g[:, 1] += RANK[ft]; y = Note(x.t, x.dur, c, x.vel, g, x.bright, x.tie, x.p)
            if getattr(x, 'art', None): y.art = x.art
            by.setdefault(ft, []).append(y)
    return by


def one_keyboard(song, perf):
    """一个人的一架琴拆成几轨时：同一个键只有一根（组）弦。两轨同刻要它，只响一次；后来的再弹它，先前那声就此止住"""
    for trs in song.people().values():
        trs = [t for t in trs if t.family in ('keys', 'harpsichord', 'organ') and t.name in perf and not pedalboard(t.name, t.family, t.role)]
        if len(trs) < 2 or len({t.instr.name for t in trs}) > 1: continue
        by, gone = {}, set()
        for t in trs:
            for x in perf[t.name]: by.setdefault(round(float(x.pitch[0, 1])), []).append(x)
        for ns in by.values():
            ns.sort(key=lambda x: x.t); a = ns[0]
            for b in ns[1:]:
                if b.t - a.t < .03:                      # 同刻：留响的那一声，长度取长的
                    k, d = (a, b) if a.vel >= b.vel else (b, a); k.dur = max(k.t + k.dur, d.t + d.dur) - k.t; gone.add(id(d)); a = k; continue
                if a.t + a.dur > b.t: a.dur = b.t - a.t
                a = b
        for t in trs: perf[t.name] = [x for x in perf[t.name] if id(x) not in gone]
    return perf


def seats(song, roles):
    """同一位奏者的几条轨 → {轨: (声像和房间照哪个角色, 响度照哪个角色)}：人坐在一处，都照其中最靠前的角色。
    响度只有同一架键盘才归到一起（两只手同写 mf 就一样重）；换了乐器、换了拨法的，各按各的角色"""
    out = {}
    for trs in song.people().values():
        top = lambda ts: max((t.role for t in ts), key=roles.get); same = lambda t: [x for x in trs if x.family in ('keys', 'harpsichord', 'organ') and x.family == t.family] or [t]
        for t in trs: out[t.name] = (top(trs), top(same(t)))
    return out


def dry(song, tr, notes, off, n, src=None, who=0):
    return pipes(song, tr, notes, off, n) if any(x.p.get('stops') for x in notes) else _dry(song, tr, notes, off, n, src, who)


def pipes(song, tr, notes, off, n):
    """按音栓一列列地发声。采样本身是“16 尺加 8 尺加 4 尺”的合奏音栓，低八度和本音一样响，逐音切掉键音以下的，才是干净的一列"""
    from scipy.signal import butter, sosfilt
    buf = np.zeros((n, 2), np.float32); rng = np.random.default_rng(zlib.crc32(f"{song.seed}/{tr.name}".encode())); sos = {}
    for ns in pull(notes).values():
        for x in ns:
            k = round(float(x.pitch[0, 1])); f = .72 * 440 * 2 ** ((k - 69) / 12)
            if k not in sos: sos[k] = butter(8, max(12.0, f), 'high', fs=SR, output='sos')
            y = _bare(x); y.tie = False; y = sosfilt(sos[k], tr.source.render(y, SR, rng), axis=0).astype(np.float32); i = int(round((x.t - off) * SR))
            if i < 0: y = y[-i:]; i = 0
            m = min(len(y), n - i)
            if m > 0: buf[i:i + m] += y[:m]
    return buf


def rolls(notes, real):
    """滚奏写成一击一击的，音源有真的滚奏录音时（real(音) 说有没有）：同一个谱面音拆出来的一串并成一个长音，各击的轻重变成这个长音的强弱走向"""
    out, by = [], {}
    for x in notes:
        if getattr(x, 'art', None) == 'roll' and x.src and real(x): by.setdefault((x.src, x.p.get('drum')), []).append(x)
        else: out.append(x)
    for xs in by.values():
        a, z = xs[0], xs[-1]; t = np.array([x.t - a.t for x in xs]); v = np.array([x.vel for x in xs]); v = np.convolve(np.pad(v, 2, 'edge'), [.125, .25, .25, .25, .125], 'valid'); top = float(v.max()); d = 40 * np.log10(v / top)
        y = replace(a, dur=z.t + z.dur - a.t, vel=top, tie=False, pitch=np.column_stack([t, [x.pitch[0, 1] for x in xs]]), gain=np.column_stack([t, d + [0. if x.gain is None else float(np.atleast_2d(x.gain)[0, 1]) for x in xs]]), bright=np.column_stack([t, np.clip(d * .02, -.5, 0)])); y.art = 'roll'; out.append(y)
    return sorted(out, key=lambda x: x.t) if by else notes


def _dry(song, tr, notes, off, n, src=None, who=0):
    src = src or tr.source
    notes = rolls(notes, (lambda x: 'roll' in getattr(src[x.p['drum']], 'arts', ())) if isinstance(src, dict) else (lambda x: 'roll' in getattr(getattr(src, 'instr', None), 'arts', ())))
    ins = getattr(tr, 'instr', None)
    if hasattr(src, 'prog') and ins is not None and (ins.family in ('winds', 'brass', 'voice', 'choir') or ins.name == 'vibraphone'):
        # 采样自带的颤音关掉，由演奏层按乐器来写：该揉的揉，单簧管、圆号这类不揉，颤音琴的马达写 tremolo 才转。簧风琴、口琴的轻微起伏来自风箱，演奏层不写，留着
        for x in notes: x.p = {'lfo': 0, **x.p}
    buf = np.zeros((n, 2), np.float32); rng = np.random.default_rng(zlib.crc32(f"{song.seed}/{tr.name}{f'/{who}' if who else ''}".encode()))      # 群奏里各人挑各的录音
    def put(y, t):
        i = int(round((t - off) * SR))
        if i < 0: y = y[-i:]; i = 0
        m = min(len(y), n - i)
        if m > 0: buf[i:i + m] += y[:m]
    memo = {}
    if not isinstance(src, dict) and hasattr(src, 'render_track'):
        by = {}                                              # 换了采样的音单独成一组，其余照样整条连着奏（连奏不断）
        for x in notes: s = swap(src, getattr(x, 'art', None), memo); by.setdefault(id(s), (s, []))[1].append(x)
        for s, ns in by.values(): y = s.render_track([_bare(x, x.t - off) for x in ns], SR, rng); m = min(len(y), n); buf[:m] += y[:m]
        return buf
    lanes = {}
    for x in notes:
        s = src[x.p['drum']] if isinstance(src, dict) else src
        if hasattr(s, 'track'): lanes.setdefault(x.p['drum'], (s, []))[1].append(x); continue      # 真录音的鼓：一件一串，轮着用录音
        y = s.render(_bare(x), SR, rng)
        if 'choke' in x.p:
            m = int(x.p['choke'] * SR)
            if m < len(y): y = y[:m + 480].copy(); k = min(480, len(y)); y[-k:] *= np.linspace(1, 0, k)[:, None]
        put(y, x.t)
    for k, (s, ns) in lanes.items():
        q = [_bare(x, x.t - off) for x in ns]
        for a, x in zip(q, ns): a.art, a.choke = getattr(x, 'art', None), x.p.get('choke')
        y, lead = s.track(q, SR, np.random.default_rng(zlib.crc32(f"{song.seed}/{tr.name}{f'/{who}' if who else ''}/{k}".encode()))); put(y, min(x.t for x in ns) - lead / SR)
    return buf


def ensemble(tr):
    """几个人奏的轨，这件乐器又有合奏录音 → 那份录音的音源；不然 None"""
    f = getattr(tr.source, 'many', None); return f() if f and tr.players[0] > 1 else None


def crowd(song, tr, notes, off, n):
    """群奏：有一组人的录音就用它；没有的，同一份谱由几个人各奏一遍，音准、起音、位置各不相同"""
    k, cents, ms = tr.players; k = max(k, getattr(tr.source, 'heads', 1))      # 没有合奏录音的一组（低音提琴组）：拿独奏的录音，几个人各奏各的
    if k <= 1 or (g := ensemble(tr)) is not None: return dry(song, tr, notes, off, n, None if k <= 1 else g)
    out = np.zeros((n, 2), np.float32); r = _rng(song, tr.name, 'crowd')
    a, b = min(x.t for x in notes) - .02, max(x.t for x in notes) + .02
    for i in range(int(k)):
        d, w = r.normal(0, cents) / 100, r.normal(0, ms / 2) / 1000; ns = []
        for x in (notes if i == 0 else [x for x in performed(song, tr, i)[1] if a <= x.t <= b]):      # 每人单独奏一遍，不是同一遍的复制
            j = d + r.normal(0, cents / 3) / 100; c = x.pitch.copy(); c[:, 1] += j
            y = Note(max(off, x.t + (0 if x.tie else w + r.normal(0, ms / 2) / 1000)), x.dur, c, float(np.clip(x.vel * (1 + r.normal(0, .06)), .02, 1)), x.gain, x.bright, x.tie, x.p)
            if getattr(x, 'art', None): y.art = x.art
            ns.append(y)
        p = (i / (k - 1) * 2 - 1) * .7; y = dry(song, tr, ns, off, n, who=i)
        out += y * np.array([min(1, 1 - p), min(1, 1 + p)], np.float32) / np.float32(np.sqrt(k))
    return out


def dynamics(tr, notes, off, n):
    """每 0.1 秒：此刻写的力度比同一件乐器奏 mf 时强多少（能量比）。
    每件乐器先试奏几个力度量出自己的力度曲线，再按谱面查表；这样归一的基准是“乐器的 mf”，不是“这一轨的平均”。"""
    vs, cal = np.array([.05, .16, .28, .42, MF, .8, 1.0]), {}
    def curve_(src, p, k):
        if k not in cal:
            r = np.random.default_rng(0)
            e = [measure.energy(src.render(Note(0.0, .5, np.array([[0.0, p]]), float(v)), SR, r)).sum() for v in vs]; cal[k] = measure.db(e)
        return cal[k]
    B = n // (SR // 10) + 1; num, den = np.zeros(B), np.zeros(B)
    for x in notes:
        lane = x.p.get('drum') if isinstance(tr.source, dict) else None
        p = float(x.pitch[0, 1]) if lane or getattr(tr.source, 'trigger', False) else float(np.clip(12 * round(x.pitch[0, 1] / 12), *getattr(tr.source, 'range', None) or (0, 127)))
        L = curve_(tr.source[lane] if lane else tr.source, p, (lane, p)); a = max(int((x.t - off) * 10), 0); b = max(a + 1, int(np.ceil((x.t - off + x.dur) * 10)))
        up = 0 if getattr(x, 'ramp', None) is None else np.interp((np.arange(a, b) + .5) / 10 - (x.t - off), x.ramp[:, 0], x.ramp[:, 1])      # 按住的音自己在渐强渐弱
        num[a:min(b, B)] += (10 ** ((np.interp(x.vel, vs, L) + up) / 10) * np.ones(b - a))[:max(B - a, 0)]; den[a:b] += 10 ** (L[4] / 10)
    q = np.where(den > 1e-9, num / np.maximum(den, 1e-9), np.nan); i = np.flatnonzero(np.isfinite(q))
    return q[i[np.clip(np.searchsorted(i, np.arange(B), 'right') - 1, 0, len(i) - 1)]] if len(i) else np.ones(B)       # 余音沿用前一个音的力度


# ───────────────────────── 效果 ─────────────────────────
def _ctx(song, off, side, rng, log): return Ctx(rng, song.tm.bpm(0), np.array([song.tm(b) - off for b in np.arange(0, song.barb[-1] + 1)]), side, log)


def run_fx(song, x, chain, off, side, rng, log=None):
    from .fx import FX
    ctx = _ctx(song, off, side, rng, [] if log is None else log)
    sec = lambda k, v: song.tm(song.pos(v)[0]) - off if k in ('at', 'resume') and isinstance(v, str) else v - off if k in ('at', 'resume') and v else _res(song, v, off)
    for f in chain:
        p = {k: sec(k, v) for k, v in f.p.items()}
        if 'at' in p and not 0 <= p['at'] < len(x) / SR - .1: continue        # 只渲一段时，段外的磁带停转、冻结不做
        x = np.asarray(FX[f.name].fn(x, SR, p, ctx), np.float32)
    return x


def staged(song, x, chain, off, side, rng, log=None):
    """总线与母带前的效果：先归到工作电平再处理，出来还原，阈值与轨道上的同一种写法"""
    L = measure.lufs(x) if chain else -120.0; g = np.float32(10 ** ((WORK - L) / 20)) if L > -90 else np.float32(1)
    return run_fx(song, x * g, chain, off, side, rng, log) / g


def _fit(x, n): return x[:n] if len(x) >= n else np.pad(x, ((0, n - len(x)), (0, 0)))


def tail_sec(song, trs, buses):
    """声源停下后要留多久：轨道效果 + 总线效果的衰减时间，直到 -70 dB"""
    from .fx import tail_of
    c = _ctx(song, 0.0, {}, None, []); T = lambda ch: sum(tail_of(f.name, {k: _res(song, v, 0.0) for k, v in f.p.items()}, c) for f in ch)
    return min(4.0 + max([T(t.fx) for t in trs] + [0.0]) + max([T(ch) for ch, _ in buses.values()] + [0.0]), 60.0)


def precheck(song):
    """混音写法的核对（不出声）：效果对象、声像增益范围、总线与侧链的名字、曲线里的位置。写错当场报错"""
    idioms.get(_idiom(song))
    def num(v, lo, hi, what, unit):
        if isinstance(v, Auto): _points(song, v)
        for x in ([float(w.rsplit('=', 1)[1]) for w in v.text.split()] if isinstance(v, Auto) else [v]):
            if not isinstance(x, (int, float, np.number)) or not lo <= x <= hi: raise YueError(f"{what}={x!r} 越界，合法范围 {lo}..{hi} {unit}")
    chains = [(t.name, t.fx) for t in song.tracks.values()] + [(b, c) for b, (c, _) in song.buses.items()] + [('master', song.master_opts.get('fx') or [])]
    for who, ch in chains:
        for f in ch:
            if not isinstance(f, FxCall): raise YueError(f"{who} 的 fx 里要放 E.xxx(…)，收到 {f!r}")
            for k in ('at', 'resume'):
                if isinstance(f.p.get(k), str): song.pos(f.p[k])
            sd = f.p.get('side')
            if sd and f.name != 'haas' and sd not in song.tracks: near(sd, song.tracks, f'侧链轨道（{who} 的 {f.name}）')
    for b, (_, g) in song.buses.items(): num(g, -60, 24, f'总线 {b} 的 gain', 'dB')
    for t in song.tracks.values():
        num(t.gain, -60, 24, f'{t.name} 的 gain', 'dB'); num(t.width, 0, 2, f'{t.name} 的 width', '')
        if t.pan is not None: num(t.pan, -1, 1, f'{t.name} 的 pan', '（-1 最左，1 最右）')
        if t.out and t.out not in song.buses: near(t.out, song.buses, '总线')
        for b, v in (t.send or {}).items():
            if b != 'room' and b not in song.buses: near(b, [*song.buses, 'room'], '总线')
            num(v, -90, 12, f'{t.name} 送 {b} 的量', 'dB')


def target(song):
    o = song.master_opts; b = getattr(song, 'brief', None) or {}
    return idioms.target(_idiom(song), b.get('use') if isinstance(b, dict) else None, o.get('lufs'), o.get('tp'))


def finish(song, mix, off=0.0, side=None):
    """母带。循环曲先把前后各接上一段自己再过处理，取中间一遍，压缩与滤波的状态首尾一致"""
    from .fx import master
    o = song.master_opts; L, tp, why = target(song); n = len(mix); k = 0
    if song.loop: k = min(max(n, 3 * SR), 12 * SR); mix = np.take(mix, np.arange(-k, n + k + 480), axis=0, mode='wrap')
    log = []
    if o.get('fx'): mix = _fit(staged(song, mix, o['fx'], off - k / SR, side or {}, np.random.default_rng(song.seed), log), len(mix))
    y, rep = master(mix, SR, lufs=L, tp=tp, chain=o.get('chain') or idioms.get(_idiom(song))['chain'])
    if k:
        w = np.linspace(0, 1, 480, dtype=np.float32)[:, None]; head = y[k + n:k + n + 480] * (1 - w) + y[k:k + 480] * w      # 10 毫秒接上，消掉两遍之间的细微差
        y = y[k:k + n].copy(); y[:480] = head
        rep.update(lufs=round(measure.lufs(y), 2), tp=round(measure.true_peak(np.concatenate([y[-960:], y, y[:960]])), 2))
    return y, {**rep, 'want': [L, tp], 'why': why, 'fx': log}


def _gated(ch):
    """混响后面接了门：门限混响一收就切，是鼓声本身，不算湿声"""
    ns = [f.name for f in ch]; return 'gate' in ns and 'reverb' in ns[:len(ns) - ns[::-1].index('gate')]


def render(song, out=None, sections=None, tracks=None, stems=False, master=True, quiet=False):
    """→ (音频, info)。sections="A:1-2" 只渲一段；tracks 只渲几条；stems=True 另写各轨与各总线（32 位浮点，相加 = 母带前混音）；master=False 不过母带。
    info[轨] = 音数、响度、低切、处理器动作量、相关、三分之一倍频程能量…；info['_'] = 全曲"""
    from .fx import _filt, _ms_scale, pan_apply
    song.build(); precheck(song); T0 = time.time(); spec = idioms.get(_idiom(song)); quiet_ = lambda *a: None if quiet else print(*a, flush=True)
    trs = [t for k, t in song.tracks.items() if not tracks or k in tracks]
    for k in tracks or []:
        if k not in song.tracks: near(k, song.tracks, '轨道')
    buses = {'room': ([E.reverb(**spec['room'], mix=1.0)], 0.0), **song.buses}
    need = {f.p['side'] for t in trs for f in t.fx if f.name != 'haas' and f.p.get('side')} | {f.p['side'] for c, _ in [*song.buses.values(), (song.master_opts.get('fx') or [], 0)] for f in c if f.name != 'haas' and f.p.get('side')}
    keyed = [t for k, t in song.tracks.items() if k in need]              # 侧链用的轨：没点名要渲的也先做出干声来，只当触发，不进混音
    raw = {t.name: performed(song, t) for t in dict.fromkeys([*keyed, *trs])}; perf = one_keyboard(song, {k: v[1] for k, v in raw.items()}); end = song.tm(song.barb[-1])
    onset = {k: sorted((sn[x.src[0]].beat, x.t) for x in v if x.src) for k, (sn, v) in raw.items()}; seat = seats(song, spec['roles'])      # 谱上的拍位 → 真的响在第几秒
    if sections:
        sp = [x for w in sections.split() for x in song._bars_where(w) if x[2] >= 2] or [x for w in sections.split() for x in song._bars_where(w)]
        a, b = song.tm(song.barb[min(s[0] for s in sp)]), song.tm(song.barb[max(s[1] for s in sp)]); t0, t1 = a - PRE, b + 1.5
        perf = {k: [x for x in v if a - .03 <= x.t < b - .03] for k, v in perf.items()}
    else:
        a = min([x.t for v in perf.values() for x in v] + [0.0]); t0, t1 = min(-PRE, a - .003), end + tail_sec(song, trs, buses)      # 人性化可能让头一个音早几毫秒，前面留出地方
    n = int((t1 - t0) * SR); cache = cache_dir(); info, side, stem = {}, {}, {}
    mix = np.zeros((n, 2), np.float32); bsum = {k: None for k in buses}
    def write(name, x):
        if stems is True and out:
            sp = Path(out).with_suffix(''); sp.mkdir(parents=True, exist_ok=True); sf.write(sp / f'{name}.wav', x, SR, 'FLOAT'); stem[name] = str(sp / f'{name}.wav')
    def dry_(tr):
        """一条轨的干声，归到写 mf 时的工作电平 → (声音, 写 mf 时原来多响, 谱面平均力度比 mf 高多少 dB)；没有声音 None"""
        notes = perf[tr.name]
        if not notes: return None
        k = _key([_code(), notes, tr.source, t0, n, song.seed, tr.players, [getattr(x, 'art', None) for x in notes]]); fp = cache / f'{k}.npy'
        try: x = np.load(fp); fp.touch()
        except (OSError, ValueError, EOFError): x = crowd(song, tr, notes, t0, n); _save(fp, x)
        if not np.isfinite(x).all(): raise YueError(f"{tr.name} 的音源输出了非法数值")
        e = measure.energy(x); L0 = measure.gated(e)
        if L0 < -90: return None
        dyn = dynamics(tr, notes, t0, n); Lmf = measure.gated(e / _pad1(dyn, len(e))); return x * np.float32(10 ** ((WORK - Lmf) / 20)), Lmf, L0 - Lmf
    for t in keyed: got = dry_(t); side[t.name] = np.zeros((n, 2), np.float32) if got is None else got[0]      # 这一段里它不响，就没有触发
    for tr in trs:
        ts = time.time(); notes = perf[tr.name]; role = tr.role; got = dry_(tr)
        if got is None: info[tr.name] = dict(notes=len(notes), role=role, **({'lufs': -120.0} if notes else {})); continue
        x, Lmf, d = got; at, level = seat.get(tr.name, (role, role)); hp0, (_, pan0, snd) = idioms.ROLES[role][0], idioms.ROLES[at]; low = measure.lowest(x)
        if not isinstance(tr.source, dict): low = min(low, 440 * 2 ** ((min(float(x_.pitch[:, 1].min()) for x_ in notes) - 69) / 12))
        hp = 0.0 if tr.dry else min(hp0, .7 * low)
        if hp > 20: x = _filt(x, SR, 'hp', hp)
        log = []; x = _fit(run_fx(song, x, tr.fx, t0, side, _rng(song, tr.name, 'fx'), log), n)
        if tr.width != 1: x = _ms_scale(x, _curve(song, tr.width, t0, n))
        pan = _res(song, pan0 if tr.pan is None else tr.pan, t0); x = pan_apply(np.ascontiguousarray(x), pan, SR)
        L = measure.lufs(x)
        g = (Lmf - WORK) if tr.dry else idioms.LEAD + spec['roles'][level] + d - L if L > -90 else 0.0
        x = (x * np.float32(10 ** (g / 20)) * _gain(song, tr.gain, t0, n)).astype(np.float32)
        if tr.out: bsum[tr.out] = x.copy() if bsum[tr.out] is None else bsum[tr.out] + x
        else: mix += x
        sends = dict(tr.send or {}) if tr.send is not None or snd is None or tr.dry else {'room': snd + spec['wet']}
        for b, v in sends.items():
            y = x * _gain(song, v, t0, n); bsum[b] = y if bsum[b] is None else bsum[b] + y
        info[tr.name] = dict(notes=len(notes), role=role, on=onset[tr.name], lufs=round(measure.lufs(x), 1), written=round(d, 1), hp=round(hp), fx=log, corr=round(measure.corr(x), 3), mono_loss=round(measure.mono_loss(x), 2),
                             peak=round(float(np.abs(x).max()), 4), bands=measure.thirds(x), env=_env(x), low=_low(x) if isinstance(tr.source, dict) or role in ('bass', 'drums', 'perc') else None, pan=pan if np.isscalar(pan) else float(np.median(pan[:, 1])), sec=round(time.time() - ts, 1))
        write(tr.name, x); quiet_(f"  {tr.name:<10}{len(notes):>5} 音  {time.time() - ts:5.1f}s")

    grouped = {t.out for t in trs if t.out}; dry_sum, wet, bl = mix.copy(), np.zeros((n, 2), np.float32), {}
    for b, x in bsum.items():
        if x is None: continue
        ch, g = buses[b]; log = []
        y = _fit(staged(song, x.astype(np.float32), ch, t0, side, np.random.default_rng(zlib.crc32(b.encode())), log), n) * _gain(song, g, t0, n); mix += y
        if b in grouped or _gated(ch): dry_sum += y
        else: wet += y
        bl[b] = dict(fx=log, lufs=round(measure.lufs(y), 1), grouped=b in grouped, low=round(measure.shares(y)['超低'], 1)); write('bus_' + b, y)
    w = measure.thirds(wet).sum(0) if len(wet) else np.zeros(30)
    G = dict(t0=t0, idiom=_idiom(song), loop=bool(song.loop and not sections), part=bool(sections or tracks), buses=bl, stems=stem, dry_lufs=round(measure.lufs(dry_sum), 1), wet_lufs=round(measure.lufs(wet), 1),
             wet_low=round(float(measure.db(w[:10].sum()) - measure.db(w.sum())), 1), pre_peak=round(float(np.abs(mix).max()), 3)); del dry_sum, wet, bsum
    if G['loop']:                                   # 无缝循环：弱起与提前量叠回结尾，余音叠回开头
        h, m = int(round(-t0 * SR)), int(round(end * SR)); y = np.zeros((m, 2), np.float32)
        for i in range(-h, len(mix) - h, m): a, b = max(i, -h), min(i + m, len(mix) - h); y[a - i:b - i] += mix[a + h:b + h]
        mix = y; G['t0'] = 0.0
    if master and np.abs(mix).max() > 1e-6: mix, G['master'] = finish(song, mix, G['t0'], side)
    if sections:
        k = int(.05 * SR); mix[-k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None]; mix[:48] *= np.linspace(0, 1, 48, dtype=np.float32)[:, None]
    elif not G['loop']: mix, G['end_db'] = _trim(mix)
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True); write_wav(out, mix, song)
    trim_cache(); G.update(sec=round(time.time() - T0, 1), dur=round(len(mix) / SR, 2)); info['_'] = G
    return mix, info


def _env(x):
    """每 20 毫秒的均方，音频规则看包络用"""
    h = SR // 50; k = len(x) // h; return (x[:k * h].reshape(k, -1) ** 2).mean(1).astype(np.float32)


def _low(x):
    """20–120 Hz 的单声道波形，降到每秒 480 点：看底鼓和低音叠起来有没有抵消"""
    from scipy.signal import resample_poly, butter, sosfiltfilt
    y = resample_poly(x.mean(1), 1, 100).astype(np.float64); return sosfiltfilt(butter(4, [20, 120], 'band', fs=SR / 100, output='sos'), y).astype(np.float32) if len(y) > 60 else np.zeros(len(y), np.float32)


def _pad1(a, n): return a[:n] if len(a) >= n else np.r_[a, np.full(n - len(a), a[-1])]


def _curve(song, v, off, n):
    from .fx import _k
    return _k(_res(song, v, off), n, SR)


def _trim(x):
    """裁到余音低于 -70 dBFS（且比最响处低 60 dB）之后 0.3 秒；→ (音频, 开始淡出的那 0.1 秒比全曲最响 0.1 秒低多少 dB)：声音自己停下的（没有混响的短音）这时已经没声了，被剪断的还响着"""
    h = SR // 10; n = len(x) // h; e = measure.db((x[:n * h].reshape(n, -1) ** 2).mean(1)); on = np.flatnonzero(e > min(-73, e.max() - 60))
    m = min(len(x), ((on[-1] + 1) * h if len(on) else 0) + int(.3 * SR)); y = x[:max(m, h)].copy(); k = min(len(y), int(.25 * SR))
    j = min((len(y) - k) // h, n - 1); d = float(e[j] - e.max()); y[-k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None] ** 2
    return y, round(d, 1)


# ───────────────────────── 交付 ─────────────────────────
def write_wav(path, x, song=None):
    with sf.SoundFile(str(path), 'w', SR, 2, 'PCM_24') as f:
        if song is not None:
            f.title = str(song.title); f.software = 'yue'; f.date = time.strftime('%Y')
            f.comment = f"{song.key0 if hasattr(song, 'key0') else ''} {song.tm.bpm(0):g} BPM".strip()
        f.write(x)


def deliver(song, mix, base, kbps=256):
    """写成品。普通曲：WAV + MP3；循环曲：WAV + OGG（MP3 的编码填充会让首尾接不上，不给）。
    有损文件解码回来重量真峰，过了 0 dBTP 就整体降一点重写。→ dict(files, coded_tp, trim_db)"""
    base = Path(base); base.parent.mkdir(parents=True, exist_ok=True); wav = base.with_suffix('.wav'); cut = 0.0
    lossy = base.with_suffix('.ogg' if song.loop else '.mp3'); enc = ['-c:a', 'libvorbis', '-q:a', '7'] if song.loop else ['-c:a', 'libmp3lame', '-b:a', f'{kbps}k']
    tag = ['-metadata', f'title={song.title}', '-metadata', f'date={time.strftime("%Y")}', '-metadata', f'TBPM={song.tm.bpm(0):.0f}']
    for _ in range(4):
        y = mix * np.float32(10 ** (-cut / 20)); write_wav(wav, y, song)
        subprocess.run([ffmpeg(), '-v', 'error', '-y', '-i', str(wav), *enc, *tag, str(lossy)], check=True)
        raw = subprocess.run([ffmpeg(), '-v', 'error', '-i', str(lossy), '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], check=True, capture_output=True).stdout
        tp = measure.true_peak(np.frombuffer(raw, np.float32).reshape(-1, 2))
        if tp <= -.1: break
        cut += tp + .4
    return dict(files=[str(wav), str(lossy)], coded_tp=round(tp, 2), trim_db=round(cut, 2)), y


def meta(song, t0=0.0):
    song.build(); tm = song.tm
    return dict(title=song.title, bars=[tm(b) - t0 for b in song.barb[:-1]], end=tm(song.barb[-1]) - t0, beats=[tm(b) - t0 for b in np.arange(0, song.barb[-1])],
                sections=[(s.label, tm(song.barb[s.start]) - t0, tm(song.barb[s.start + s.bars]) - t0) for s in song.secs],
                chords=[(tm(a) - t0, tm(b) - t0, sorted({round(float(x) % 12, 2) for x in c.pcs()}), float(c.root_pc)) for a, b, c, _ in song.ch if c is not None],
                key=song.keys[0], bpm=song.tm.bpm(0), meter=song.met[0], idiom=_idiom(song), style=_idiom(song))


def audio_view(song, mix, info, work=None):
    """渲染结果 → 音频规则要看的样子（measure.Au）"""
    return measure.Au(mix, info, song, work)


def score(song):
    """演奏后的各轨：总览图用"""
    out = []
    for tr in song.tracks.values():
        sn, notes = performed(song, tr); d = isinstance(tr.source, dict)
        out.append(dict(name=tr.name, role=tr.role, notes=notes, snotes=sn, drums=d, range=None if d else getattr(tr.source, 'range', None), family=tr.family))
    return out
