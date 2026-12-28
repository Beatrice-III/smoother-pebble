"""声部视图：把 Work 的线整理成能两两比较的独立声部（同音高连音并成一个长音，加倍线并成一条）。对位、和声两个领域共用。"""
from __future__ import annotations
import bisect
from types import SimpleNamespace
from .core import NAMES

LEAD = ("lead", "voice", "melody", "counter", "bass")          # 有独立身份的角色；chords/pad/arp 是伴奏织体
_SEMI = (0, 2, 4, 5, 7, 9, 11)


def spell(n):
    """自然音级序号；谱面没带拼写时按当时的调拼"""
    if n.dia is not None: return n.dia
    s = n.key.spell(round(n.midi)); i = 1
    while i < len(s) and not (s[i].isdigit() or s[i] == '-'): i += 1
    return "CDEFGAB".index(s[0]) + 7 * int(s[i:])


class Nt:
    """b 起 e 止 m 音高 d 自然音级序号 p/n 前后紧接的音（中间有休止则为 None）"""
    __slots__ = "b e m d p n v src".split()
    def __init__(s, src, v): s.b, s.e, s.m, s.d, s.v, s.src, s.p, s.n = src.beat, src.end, src.midi, spell(src), v, src, None, None
    @property
    def dur(s): return s.e - s.b
    @property
    def name(s):
        a = round(s.m - 12 - _SEMI[s.d % 7] - 12 * (s.d // 7))
        return "CDEFGAB"[s.d % 7] + ('#' * a if a > 0 else 'b' * -a) + str(s.d // 7) if abs(a) < 3 else f"{NAMES[round(s.m) % 12]}{round(s.m) // 12 - 1}"
    def __repr__(s): return f"{s.name}@{s.b:g}"


class Vo:
    def __init__(s, line):
        s.line, s.name, ns = line, line.name, []
        for x in line.notes:
            if ns and abs(ns[-1].e - x.beat) < 1e-3 and ns[-1].src.slur and abs(ns[-1].m - x.midi) < .01: ns[-1].e = x.end; ns[-1].src = _Tie(ns[-1].src, x); continue
            ns.append(Nt(x, s))
        for a, b in zip(ns, ns[1:]):
            if b.b - a.e < 1e-3: a.n, b.p = b, a
        s.ns = ns; s._b = [n.b for n in ns]; s.mean = sum(n.m * n.dur for n in ns) / max(sum(n.dur for n in ns), 1e-9)

    def at(s, t):
        i = bisect.bisect_right(s._b, t + 1e-6) - 1
        return s.ns[i] if i >= 0 and s.ns[i].e > t + 1e-6 else None
    def __repr__(s): return s.name


class _Tie:
    """连音的后续：保留首音的身份，slur 取末音的"""
    def __init__(s, a, b): s.__dict__.update(slur=b.slur, midi=a.midi, beat=a.beat, end=b.end, dia=a.dia, line=a.line, lyric=a.lyric, marks=a.marks, phrase=b.phrase)


def gen(a, b):
    """b 比 a 高几个自然音级、几个半音"""
    return b.d - a.d, b.m - a.m


class Edge(Vo):
    """外框的一条边：音来自各轨，次序、起止由 View.frame 定"""
    def __init__(s, name, role, ns):
        s.name = name; s.line = SimpleNamespace(name=name, role=role, family='', inst=object(), aux=False, of='', poly=False, notes=[x for _, _, x in ns]); s.ns = []
        for b, e, x in ns: n = Nt(x, s); n.b, n.e = b, e; s.ns.append(n)
        for a, b in zip(s.ns, s.ns[1:]):
            if b.b - a.e < 1e-3: a.n, b.p = b, a
        s._b = [n.b for n in s.ns]; s.mean = sum(n.m * n.dur for n in s.ns) / max(sum(n.dur for n in s.ns), 1e-9)


def kind(lo, hi):
    """'8' 同度八度  '5' 纯五  'd5' 减五  其余 None"""
    g, s = hi.d - lo.d, round(hi.m - lo.m)
    if s < 0: g, s = -g, -s
    if s % 12 == 0 and g % 7 == 0: return '8'
    if g % 7 == 4: return '5' if s % 12 == 7 else 'd5' if s % 12 == 6 else None
    return None


def sync(x, y):
    """两条线同响时间里差 0 或整八度的比例、同响占较短一条的比例"""
    tot = same = 0.0; i = 0
    for n in x.ns:
        while i and y.ns[i - 1].e > n.b: i -= 1
        while i < len(y.ns) and y.ns[i].e <= n.b: i += 1
        j = i
        while j < len(y.ns) and y.ns[j].b < n.e:
            d = min(n.e, y.ns[j].e) - max(n.b, y.ns[j].b); tot += d
            if round(n.m - y.ns[j].m) % 12 == 0: same += d
            j += 1
    return same / tot if tot else 0, tot / max(min(sum(n.dur for n in x.ns), sum(n.dur for n in y.ns)), 1e-9)


def _plucked(n): return any(m and m[0] == 'pizz' for m in n.src.marks)
def _next(n): i = n.v.ns.index(n) + 1; return n.v.ns[i] if i < len(n.v.ns) else None


class View:
    def __init__(s, w):
        s.w = w; vs = [Vo(l) for l in w.mono(aux=True) if l.role not in ('fx', 'texture', 'perc', 'drums') and 'timpani' not in l.name.lower() and getattr(l.inst, 'name', '') != 'timpani']
        keep = []
        for v in vs:                                            # 加倍线并掉：同响时八成以上差整八度
            if not any(len(v.ns) > 3 < len(k.ns) and (r := sync(v, k))[0] >= .8 and r[1] >= .5 for k in keep): keep.append(v)
        s.all, s.vs = vs, keep
        s.each = [v for v in keep if v.line.role in LEAD and sum(abs(n.m - round(n.m)) > .3 for n in v.ns) <= .2 * len(v.ns)]     # 有独立身份的声部；四分音、非十二律的线不按协和音程查
        s.real = [v for v in s.each if not v.line.aux]; s.rs = set(s.real); s.ra = set(s.each)                                    # each 连双音里拆出的附属声部；real 只算完整的声部
        s.T = sorted({round(n.b, 6) for v in keep for n in v.ns})
        s.S = [[v.at(t) for v in keep] for t in s.T]
        s.idx = {id(v): i for i, v in enumerate(keep)}
        s.ferm = set(getattr(w, 'fermatas', ()))

    def frame(s):
        """外框 (最高一条, 最低一条)：把全部有音高的轨合起来，每次起音时最高、最低的那个音各串成一条。轨怎么分、和弦轨拆不拆得开都不影响它。
        按写下的时值算；低音不收同一个和弦里往上分解的音，托到下一个低音为止"""
        if '_fr' in s.__dict__: return s._fr
        w = s.w; ls = [l for l in w.lines if not l.drums and l.notes and l.role not in ('fx', 'texture', 'pad') and 'timpani' not in (l.name.lower(), getattr(l.inst, 'name', '')) and (w.scope is None or l.idiom in w.scope)]
        ns = sorted((n for l in ls for n in l.notes), key=lambda n: n.beat); s._fr = None
        if len(ns) < 4: return None
        on, i, hi, lo = [], 0, [], []
        for t in sorted({round(n.beat, 6) for n in ns}):
            on = [n for n in on if n.off > t + 1e-3]
            while i < len(ns) and ns[i].beat <= t + 1e-6: on.append(ns[i]); i += 1
            for out, x in ((hi, max(on, key=lambda n: n.midi)), (lo, min(on, key=lambda n: n.midi))):
                if out and out[-1][1] is x: continue
                if out is lo and lo and x.beat < t - 1e-3: continue                                 # 低音放开以后露出来的上方音，不是新低音
                if out is lo and lo and x.midi > lo[-1][1].midi + 2 and w.bar_of(t) == w.bar_of(lo[-1][0]) and w.chord_at(t) is w.chord_at(lo[-1][0]): continue
                out.append((t, x))
        far = lambda t: w.meter_at(t).bar + 1e-3
        def edge(name, role, v, hold):
            nx = [t for t, _ in v[1:]] + [w.end]
            return Edge(name, role, [(t, u if hold and u - t <= far(t) else min(u, max(n.off, t + 1e-3)), n) for (t, n), u in zip(v, nx)])
        s._fr = edge('最高声部', 'lead', hi, False), edge('最低声部', 'bass', lo, True); return s._fr

    def pairs(s, vs=None):
        vs = vs if vs is not None else s.real
        return [(a, b) for i, a in enumerate(vs) for b in vs[i + 1:]]

    def sync(s, x, y):
        """两声部同响时间里差整八度的比例"""
        c = s.__dict__.setdefault('_sy', {}); k = (id(x), id(y))
        if k not in c: c[k] = c[k[::-1]] = sync(x, y)[0]
        return c[k]

    def bass(s, t, k=None):
        c = [n for n in (s.S[k] if k is not None else [v.at(t) for v in s.vs]) if n]
        return min(c, key=lambda n: n.m) if c else None

    def cut(s, a, b):
        """a、b 之间是不是句界：延长号，或两音乐句号不同"""
        if a.b in s.ferm: return True
        p, q = a.src.phrase, b.src.phrase
        return bool(p and q and p[0] != q[0])

    def moves(s, x, y, gap=0.0, over=False):
        """两声部相继的同响状态 [((a0,b0),(a1,b1),t)]，中间有休止或句界就断开；拨奏低音拍间的空当不算休止。gap：乐句里不超过这么多拍的休止也算相继（休止遮不住平行）。over：不换气的句界也算相继"""
        key = (id(x), id(y), gap, over); c = s.__dict__.setdefault('_mv', {})
        if key in c: return c[key]
        out, prev = [], None
        for t in sorted({round(n.b, 6) for v in (x, y) for n in v.ns}):
            a, b = x.at(t), y.at(t); cur = (a, b) if a and b else None
            if prev and not cur and (gap or a or b) and all(z is not None or (_plucked(p) and t - p.e < 1 - 1e-3 or t - p.e < gap - 1e-3) for z, p in zip((a, b), prev)): continue
            if prev and cur and all(z is p or z.p is p or (_plucked(p) and z.b - p.e < 1 + 1e-3 or z.b - p.e < gap + 1e-3) and _next(p) is z for z, p in zip(cur, prev)) and (gap or a.b - prev[0].e < 1e-3 or b.b - prev[1].e < 1e-3) and not any((s.cut(p, z) if not over else p.b in s.ferm) and z is not p and not (_plucked(p) and z.b - p.e > 1e-3) for z, p in zip(cur, prev)): out.append((prev, cur, t))
            prev = cur
        c[key] = out; return out


def view(w):
    k = frozenset(w.scope or ()); c = w.__dict__.setdefault('_views', {})
    if k not in c: c[k] = View(w)
    return c[k]
