"""对位规则：声部之间的进行与协和、不协和的处理、旋律音程；主张 canon invertible imitation fugue ground。
语汇 counterpoint 里又分两档：没写和弦的按严格对位查（分类习作、帕莱斯特里那一路）；写了 s.chords 或声明了 fugue 的是十八世纪调性对位，
与 classical 一样只查平行、隐伏、交叉、无处可去的撞音等，不查严格体的不协和与跳进限制。"""
import functools
from .core import CLAIMS, REQ, Hit, claim, claimed, played, rule, thread
from .voices import LEAD, Vo, _plucked as _plk, gen, kind, view
from ..harmony_id import at

G1 = dict(key="C", a="5 4 5 6 | 1' 7 1' -", t="1 2 3 4 | 3 2 1 -")
ALDW = "Aldwell & Schachter《Harmony and Voice Leading》第 5–6 章"; FUX = "Fux《Gradus ad Parnassum》一类"; JEP = "Jeppesen《Counterpoint》"
KEN = "Kennan《Counterpoint》"; STE = "Stevens 对位讲义 6.1–6.2"


def _strict(w):
    """严格对位（分类习作、十六世纪声乐）还是十八世纪的调性对位：写了和弦或声明了赋格就是后者"""
    return w.idiom == 'counterpoint' and not w.chords and not any(c[0] == 'fugue' for c in (getattr(w.song, 'claims', None) or ()))


def strict(fn):
    @functools.wraps(fn)
    def f(w): return fn(w) if _strict(w) else ()
    return f


def _mv(a, b): return f"{a.name}→{b.name}"


def _live(V, t):
    """此刻在响的独立声部数"""
    return sum(1 for v in V.real if v.at(t))


def _chg(V, x, y, gap=0.0, over=False):
    """两声部都换了音的相继状态 (a0,a1,b0,b1,t,同向?)"""
    for (a0, b0), (a1, b1), t in V.moves(x, y, gap, over):
        if a0 is a1 or b0 is b1 or a0.m == a1.m or b0.m == b1.m: continue
        yield a0, a1, b0, b1, t, (a1.m - a0.m) * (b1.m - b0.m) > 0


def _same_chord(V, t0, t1):
    """两个时刻是同一个和弦（写了和弦就看和弦，没写就看音级集合是否互相包含）"""
    c, d = V.w.chord_at(t0), V.w.chord_at(t1)
    if c is not None and d is not None: return c is d or c.pcs() == d.pcs()
    p = lambda t: {round(n.m) % 12 for v in V.vs if (n := v.at(t))}
    a, b = p(t0), p(t1); return len(a | b) <= 3 and (a <= b or b <= a)


def _static(V, t0, t):
    """从 t0 到 t 之前一直是 t 处的那个和弦（只是换位、分解）"""
    return _same_chord(V, t0, t) and _same_chord(V, t - 1e-3, t)


def _member(V, t, *ns):
    """这些音都是写明的那个和弦里的音（没写和弦就不论）"""
    c = V.w.chord_at(t); return c is None or all(any(abs((n.m - p + 6) % 12 - 6) < .5 for p in c.pcs()) for n in ns)


def _run8(V, x, y, t, least=3):
    """t 处是不是一段成片的八度重复（连续 least + 1 个以上同起同落的八度）"""
    c = V.__dict__.setdefault('_r8', {}); k = (id(x), id(y), least)
    if k not in c:
        seg, cur = [], []
        for (a0, b0), (a1, b1), u in V.moves(x, y):
            if a0.m == a1.m and b0.m == b1.m: continue                         # 同音反复不算走了一步
            ok = kind(b0, a0) == kind(b1, a1) == '8' and abs(a1.b - b1.b) < 1e-3
            if ok: cur.append(u)
            else:
                if len(cur) >= least: seg += cur
                cur = []
        c[k] = set(seg + (cur if len(cur) >= least else []))
    return t in c[k]


def _band(x, y):
    """两条线里有真乐器，不是两部人声（或没写乐器的四部和声）"""
    return (x.line.inst or y.line.inst) is not None and not (_vocal(x) and _vocal(y))


def _now(V, t):
    """这一刻手里按着、弓上拉着的全部音高（踏板留的不算）"""
    return [n.midi for l in V.w.lines if not l.drums and l.role not in ('fx', 'texture', 'pad') and (V.w.scope is None or l.idiom in V.w.scope) for n in l.sounding(t) if n.off > t + 1e-3]


def _frame(V, t, a, b):
    """a、b 是不是这一刻最高和最低的两个音"""
    now = _now(V, t) or [a.m, b.m]
    return a.m >= max(now) - .01 and b.m <= min(now) + .01 or b.m >= max(now) - .01 and a.m <= min(now) + .01


def _outer(V):
    """该当外声部看的几对：旋律角色对低音角色，外加不看轨怎么分、按实际最高最低串出来的外框"""
    tops = [v for v in V.each if v.line.role in ('lead', 'voice', 'melody')]; lows = [v for v in V.each if v.line.role == 'bass']
    return [(x, y) for x in tops for y in lows] + ([V.frame()] if V.frame() else [])


def _apart(V, *ns):
    """外框里的这几个音，至少有一个来自和弦轨、伴奏轨：两条单声部线之间的，成对查的时候已经查过"""
    own = V.__dict__.setdefault('_own', {id(v.line) for v in V.all if v.line.role in LEAD}); return any(id(n.src.line) not in own for n in ns)


def _alone(V, t, a, b):
    """只剩一轨在响：是它自己，或自己的八度加厚"""
    return a.src is b.src or bool(a.src.line.of) and a.src.line.of == b.src.line.of and len({round(m) % 12 for m in _now(V, t)}) < 2


def _veiled(V, x, y):
    """外声部前后两次同是五度或八度、同向，中间只有一部垫了一个十六分以内的音 [(a0,a1,b0,b1,t,垫的音)]"""
    ts = sorted({round(n.b, 6) for v in (x, y) for n in v.ns}); st = [(t, x.at(t), y.at(t)) for t in ts]
    for (t0, a0, b0), (tm, am, bm), (t, a1, b1) in zip(st, st[1:], st[2:]):
        if None in (a0, b0, am, bm, a1, b1) or t - tm > .25 + 1e-6 or (a0 is am) == (b0 is bm) or a1.b != b1.b or a1.m == a0.m or b1.m == b0.m or (a1.m - a0.m) * (b1.m - b0.m) < 0: continue
        k = kind(b0, a0)
        if k not in ('5', '8') or kind(b1, a1) != k or kind(bm, am) == k or V.w.strength(tm) < 3 or min(V.w.strength(t0), V.w.strength(t)) > 2: continue
        if any(q.b - p.e > 1e-3 for p, q in ((a0, am), (b0, bm), (am, a1), (bm, b1)) if p is not q) or not _frame(V, t0, a0, b0) or not _frame(V, t, a1, b1): continue
        yield a0, a1, b0, b1, t, am if am is not a0 else bm


def _beat(w, t):
    """一拍多长（复拍子为附点）"""
    m = w.meter_at(t); return m.groups[0] * m.unit


def _tutti(V, t0, m0, t1, m1):
    """同样的三条以上的线前后两刻都叠在同一音级上，或别的声部都停着、只剩两条八度：齐奏、加厚"""
    def f(t, m):
        ns = [n for v in V.vs if (n := v.at(t))]; u = {n.v for n in ns if round(n.m - m) % 12 == 0}
        return u, len(u) == len(ns) < len(V.real), 3 if len(ns) > 4 or not all(_vocal(n.v) for n in ns) else 4
    (a, x, p), (b, y, q) = f(t0, m0), f(t1, m1)
    return len(a & b) >= max(p, q) or x and y


def _light(w, n):
    """拍内弱位上不长于半拍的短音；同音反复里的一下（不论第几下）不算，那是一个长音敲出来的"""
    return w.strength(n.b) >= 3 and n.dur <= _beat(w, n.b) / 2 + 1e-6 and not any(m is not None and m.m == n.m for m in (n.p, n.n))


def _parallels(w):
    """全部说不过去的平行五八度 [(拍, 上, 下, 说明, 档)]。
    重：两部都是人声（或没写乐器、走法像人声），或落在最高与最低两部上；内：器乐内声部；短：前一音是弱位短音，却两部一起级进、一起落在拍上"""
    V = view(w); out = V.__dict__.get('_par')
    if out is not None: return out
    out = V._par = []; hard = _strict(w)
    edge = V.frame()
    for x, y in V.pairs(V.each) + ([edge] if edge and not hard else []):
        sung = _vocal(x) and _vocal(y); pad8 = not sung and min(len(x.ns), len(y.ns)) > 40 and V.sync(x, y) > .125                          # 这两件乐器一成多的时间叠着八度：配器上是一块，海顿、贝多芬的四重奏里这样的内声部常有平行
        far = y is not None and edge is not None and x is edge[0]
        if not hard: out += [(t, x, y, f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)}：两个外声部连续两个{'纯五度' if kind(b1, a1) == '5' else '八度（同度）'}，中间只垫了一个 {m.name}，掩不住", '短') for a0, a1, b0, b1, t, m in _veiled(V, x, y)
                             if not (far and (not _apart(V, a0, a1, b0, b1) or _alone(V, max(a0.b, b0.b), a0, b0) or _alone(V, t, a1, b1))) and (sung or w.idiom == 'counterpoint' or kind(b1, a1) == '8' and max(abs(a1.m - a0.m), abs(b1.m - b0.m)) <= 2) and not (pad8 or x.line.of and x.line.of == y.line.of)
                             and not (_static(V, max(a0.b, b0.b), t) and _member(V, t, a0, a1, b0, b1)) and not (kind(b1, a1) == '8' and _tutti(V, max(a0.b, b0.b), a0.m, t, a1.m))]
        for a0, a1, b0, b1, t, same in _chg(V, x, y, 1.0, over=not sung):
            k = kind(b1, a1)
            if not same or k not in ('5', '8') or kind(b0, a0) != k or k == '8' and x.line.of and x.line.of == y.line.of or far and (not _apart(V, a0, a1, b0, b1) or _alone(V, max(a0.b, b0.b), a0, b0) or _alone(V, t, a1, b1)): continue
            t0 = max(a0.b, b0.b); rest = max(z.b - p.e for z, p in ((a1, a0), (b1, b0)) if not _plk(p)) > 1e-3 if not (_plk(a0) and _plk(b0)) else False
            if rest and (hard or abs(a1.b - b1.b) > 1e-3 or _same_chord(V, t0, t) or k == '8' and not sung or not sung and any(_light(w, n) for n in (a0, a1, b0, b1))): continue          # 隔着短休止：和弦换了才算；器乐八度多是一记一记的齐奏
            now, was = ([n.m for v in V.each if (n := v.at(u))] for u in (t, t0)); short = any(_light(w, n) for n in (a0, a1, b0, b1))
            outer = _frame(V, t, a1, b1) and _frame(V, t0, a0, b0)
            if (V.cut(a0, a1) or V.cut(b0, b1)) and not sung and not (outer and max(abs(a1.m - a0.m), abs(b1.m - b0.m)) <= 2): continue          # 句界：人声换气算断开；乐器没有休止就没断，只看外声部一起级进的
            if hard:
                if len(now) > 4 and (short or not {a1.m, b1.m} & {min(now), max(now)}): continue
            else:
                if len(now) > 4 and not outer: continue          # 五部以上多是器乐加厚，只查框架
                if k == '5' and short or any(_light(w, n) and (n.dur <= .25 or not _vocal(n.v)) for n in (a0, a1, b0, b1)):
                    if k == '5' and not rest and (sung or w.idiom == 'counterpoint') and a0.b == b0.b and a1.b == b1.b and max(abs(a1.m - a0.m), abs(b1.m - b0.m)) <= 2:
                        out.append((t, x, y, f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)}：音虽短，两部却同起同落、一起级进，是连续两个纯五度", '短')); continue
                    if not rest and not any(_light(w, n) for n in (a1, b1)) and a1.b == b1.b and w.strength(t) <= 2 and max(abs(a1.m - a0.m), abs(b1.m - b0.m)) <= 2 and (sung or outer and k == '8') and not _same_chord(V, t0, t) \
                       and not (k == '8' and (_run8(V, x, y, t, 3 if sung else 2) or _tutti(V, t0, a0.m, t, a1.m))): out.append((t, x, y, f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)}：前面的音虽短，两部却一起级进、一起落到拍上，还是连续两个{'纯五度' if k == '5' else '八度（同度）'}", '短'))
                    continue
                if min(abs(a1.m - a0.m), abs(b1.m - b0.m)) > 2 and _static(V, t0, t) and _member(V, t, a1, b1) and (k == '5' or len(V.real) > 4 or min(a1.dur, b1.dur) < 1): continue
                if k == '8' and (_run8(V, x, y, t, 3 if sung else 2) and not (len(V.real) <= 4 and sung) or _tutti(V, t0, a0.m, t, a1.m)): continue
            if not sung and not outer and not hard and (pad8 or min(n.dur for n in (a0, a1, b0, b1)) < .25 or any(v.line.aux and not any(u.at(u_) for u in V.each if u is not v and u.line.of == v.line.of and u.line.name != v.line.name for u_ in (t0,)) for v in (x, y))): continue
            out.append((t, x, y, f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)}：连续两个{'纯五度' if k == '5' else '八度（同度）'}{'，中间的短休止遮不住' if rest else ''}，两部同向，听起来并成一部", '重' if sung or outer or hard else '内'))
    return out


@rule("parallel_perfect", "平行五八度", "classical counterpoint", "必须",
      "两个独立声部相继两次同为纯五度或同为同度/八度，且两部都动、方向相同；中间隔一个不到一拍的休止也算",
      exceptions="整条或成片的八度加倍；乐句之间（乐器没有休止、外声部又一起级进过去的不算断开）；先现音等弱位短外音偶然造成的五度（classical）；减五度不算纯五度；五声部以上器乐部分加倍人声；器乐内声部的归 parallel_inner",
      fix="让一个声部反向或留在共同音上，或改成三、六度", source=f"{FUX}；{ALDW}",
      bad=[dict(key="C", a="5 6 7 1' | 2' 1' 1' -", t="1 2 3 4 | 5 4 1 -"), dict(key="C", a="1' 2' 3' -", t="3 4 5 -", b="1 2 5, -"), dict(key="C", a="5 [6 .] 7 1'", t="1 [2 .] 3 4")],
      good=[G1, dict(key="C", a="3 2 1 -", t="1 5, 1 -", b="1, 7,, 1, -")])
def _(w):
    for t, x, y, msg, c in _parallels(w):
        if c == '重': yield Hit(t, (x.line, y.line), msg)


@rule("parallel_inner", "器乐内声部的平行五八度", "classical counterpoint", "应当",
      "三、四件乐器的织体里，不是最高加最低的那两部，相继两次同为纯五度或八度、同向进行",
      exceptions="连着三个以上的八度是加厚；和弦没换时的换位、分解；弱位短音；隔着休止的齐奏八度；五声部以上不查",
      fix="让其中一部留在共同音上、反向，或改走三、六度；真要加厚就整句都加厚", source=f"{ALDW}",
      bad=dict(key="C", s=played("1' - 2' - | 1' - - -", 'violin', at="C5"), a=played("5 - 6 - | 5 - - -", 'violin', role='counter', at="C4"), t=played("1 - 2 - | 1 - - -", 'viola', role='counter', at="C4"), b=played("1 - 4, - | 1 - - -", 'cello', role='bass', at="C3")),
      good=dict(key="C", s=played("1' - 1' - | 7 - - -", 'violin', at="C5"), a=played("5 - 4 - | 4 - - -", 'violin', role='counter', at="C4"), t=played("3 - 6, - | 5, - - -", 'viola', role='counter', at="C4"), b=played("1 - 4, - | 5, - - -", 'cello', role='bass', at="C3")))
def _(w):
    for t, x, y, msg, c in _parallels(w):
        if c == '内': yield Hit(t, (x.line, y.line), msg)


@rule("parallel_short", "弱位短音带出的平行五八度", "classical counterpoint", "应当",
      "短音遮不住的连续五八度，三种：前一个音是弱位短音，两部却一起级进、一起落在拍上；两个外声部前后两次五度或八度，中间只有一部垫了一个十六分音符；复调里两部同起同落、一起级进的连续纯五度，再短也算",
      exceptions="器乐合奏只查最高与最低两部的八度；和弦没换；成片加厚；落点错开的；只有一部动出来的先现、经过音",
      fix="把前一个短音换成三音、六度，或让一部先到、反向", source=f"{ALDW}；{KEN}",
      bad=[dict(key="C minor", idiom="classical", a=("5 - 4 [2 5] | 6 - 5 -", dict(role="voice", at="C5")), t=("1 - 4, [[2 7,,] [6,, 5,,]] | 6,, - 1, -", dict(role="voice", at="C3"))),
           dict(key="C minor", idiom="counterpoint", chords="iv V | i", s="Eb5 - D5 [- C5] | C5 - - -", t="Ab3 - D3 [[- B2] C3] | Eb3 - - -"), dict(key="C minor", idiom="counterpoint", chords="iv V | bVII", s="Eb5 - D5 [- [C5 Eb5]] | F5 - - -", b="C3 - G2 [- F2] | Bb2 - - -"),
           dict(key="C minor", idiom="counterpoint", chords="iv | i", s="C5 - [Bb4 Ab4 G4 F4] G4 | G4 - - -", a="F4 - [Eb4 Db4 Eb4 D4] C4 | C4 - - -", b="Ab3 - F3 - | Eb3 - - -")],
      good=dict(key="C minor", idiom="classical", a=("5 - 4 [2 4] | 3 - 5 -", dict(role="voice", at="C5")), t=("1 - 4, [[2 7,,] [6,, 5,,]] | 6,, - 5,, -", dict(role="voice", at="C3"))))
def _(w):
    for t, x, y, msg, c in _parallels(w):
        if c == '短': yield Hit(t, (x.line, y.line), msg)


@rule("outer_octaves", "旋律与低音连续八度", "romantic", "应当",
      "最高的一条与最低的一条一起级进、落在强拍，前后两刻都差整八度，上方前一音又是当时的和弦音：外框在这里空成一条线。不看轨怎么分：旋律在和弦轨顶上、低音在分解音型底下，一样查",
      exceptions="连着四次以上的八度，或整句加倍；前一音是十六分、装饰音、先现音；和弦没换；中间有休止或延长号（只是换句、没有停，照样算）；全曲或乐句最后的 V–I；伴奏音型里的偶合",
      fix="旋律或低音改走反向，或把前一个旋律音换成和弦的三音、五音", source=f"{ALDW}；Spōsobin《和声学教程》",
      bad=[dict(key="C minor", chords="i | N6 | V | i", s="G5 - - - | F5 | G5 - - - | Eb5", a="Eb4 - - - | Db4 | B3 | C4", b="C3 - - - | F2 | G2 | C3"),
           dict(key="C minor", chords="i | N6 | V | i", s="G5 - - - | F5 - - - || G5 - - - | Eb5", a="Eb4 - - - | Db4 | B3 | C4", b="C3 - - - | F2 - - - || G2 - - - | C3"),
           dict(key="C minor", chords="i | N6 | V | i", s="(Eb4 G4 G5) - - - | (Db4 Ab4 F5) - - - | (B3 D4 G5) - - G4 | (C4 Eb5) - - -", b=("[C3 G3 Eb4 G3] [C3 G3 Eb4 G3] | [F2 Db3 Ab3 Db3] [F2 Db3 Ab3 Db3] | [G2 D3 B3 D3] [G2 D3 B3 D3] | C3 - - -", dict(role="arp")))],
      good=dict(key="C minor", chords="i | N6 | V | i", s="G5 - - - | F5 | D5 | C5", a="Eb4 - - - | Db4 | B3 | C4", b="C3 - - - | F2 | G2 | C3"))
def _(w):
    V = view(w); tops = [v for v in V.each if v.line.role in ('lead', 'voice', 'melody')]; seen = set()
    for x, y in _outer(V):
            for a0, a1, b0, b1, t, same in _chg(V, x, y, over=True):
                if not same or kind(b0, a0) != '8' or kind(b1, a1) != '8' or a1.b != b1.b or w.strength(t) > 1 or max(abs(a1.m - a0.m), abs(b1.m - b0.m)) > 2 or a0.dur < .5 - 1e-6 or t in seen or _alone(V, max(a0.b, b0.b), a0, b0) or _alone(V, t, a1, b1): continue
                now = [n.m for v in V.vs if (n := v.at(t))] + [a1.m, b1.m]
                if a1.m < max(now) - .5 and any(v.line.role in ('lead', 'voice', 'melody') and (n := v.at(t)) and n.m > a1.m and round(n.m - a1.m) % 12 for v in V.vs) or b1.m > min(now): continue
                if not _member(V, max(a0.b, b0.b), a0) or _same_chord(V, max(a0.b, b0.b), t) or _run8(V, x, y, t) or any(v is not x and v is not y and v in tops and V.sync(v, y) > .8 for v in V.each): continue
                if a1.n is None and b1.n is None: continue
                seen.add(t); yield Hit(t, (a1.src.line, b1.src.line), f"{x.name} {_mv(a0, a1)} 与低音 {_mv(b0, b1)}：外声部连续两个八度，都是级进、落在强拍")


@rule("bass_fifths", "低音与独立声部的平行五度", "romantic", "建议",
      "换和弦时低音和一条独立的中间声部同向级进，前后都是纯五度（V–vi、V–bVI 最容易出）", exceptions="跳进的；伴奏音型；德国增六进 V；五度叠置的织体；弱位",
      fix="让中间声部反向，或在 vi 上重复三音", source=ALDW,
      bad=dict(key="C", chords="V | vi", s="B4 | C5", a=("D4 | E4", dict(role='counter')), b="G2 | A2"), good=dict(key="C", chords="V | vi", s="B4 | C5", a=("D4 | C4", dict(role='counter')), b="G2 | A2"))
def _(w):
    V = view(w)
    for x in V.each:
        for y in V.each:
            if x.line.role not in ('counter', 'voice') or y.line.role != 'bass': continue
            for a0, a1, b0, b1, t, same in _chg(V, x, y):
                if not same or kind(b0, a0) != '5' or kind(b1, a1) != '5' or w.strength(t) > 1 or max(abs(a1.m - a0.m), abs(b1.m - b0.m)) > 2 or min(a0.dur, b0.dur) < .5 - 1e-6: continue
                h = at(w, max(a0.b, b0.b)); y1 = at(w, t)
                if h is None or not h.declared or y1 is None or h.root == y1.root or h.kind == 'aug6' or not _member(V, max(a0.b, b0.b), a0, b0): continue
                yield Hit(t, (x.line, y.line), f"{h.name}→{y1.name}：{x.name} {_mv(a0, a1)} 与低音 {_mv(b0, b1)} 是平行五度")


@rule("antiparallel_perfect", "反行连续五八度", "classical counterpoint", "应当",
      "声部不多时（严格对位三部以内，其余四部以内），两声部反向进行，前后音程同为纯五度或同为八度（如 5→12、8→15）",
      exceptions="全曲或乐句最后的 V–I 八度；一部只是翻八度；同一和弦里的分解；五声部以上常见，不查",
      fix="把其中一个音换成三音或六度", source=f"{FUX}；{ALDW}",
      bad=dict(key="C", a="5 - 2' - | 1' - - -", t="1 - 5, - | 1 - - -"), good=dict(key="C", a="5 - 7 - | 1' - - -", t="1 - 5, - | 1 - - -"))
def _(w):
    V = view(w)
    for x, y in V.pairs():
        for a0, a1, b0, b1, t, same in _chg(V, x, y):
            k = kind(b1, a1)
            if same or k not in ('5', '8') or kind(b0, a0) != k or _same_chord(V, max(a0.b, b0.b), t) and w.chords or _live(V, t) > (3 if _strict(w) else 4): continue
            if _band(x, y) and (not _frame(V, t, a1, b1) or min(n.dur for n in (a0, a1, b0, b1)) < _beat(w, t) - 1e-6 or any(n.e < t - 1e-3 for n in (a0, b0))): continue
            if k == '8' and (_run8(V, x, y, t) or a1.n is None or b1.n is None or a1.b in V.ferm or b1.b in V.ferm or (a1.m - a0.m) % 12 == 0): continue
            yield Hit(t, (x.line, y.line), f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)}：反向接连两个{'纯五度' if k == '5' else '八度'}")


@rule("hidden_perfect_outer", "外声部隐伏五八度", "classical counterpoint", "应当",
      "最高与最低声部同向进行到纯五度或八度，而上声部是跳进",
      exceptions="上声部级进；同一和弦换位；乐句之间；圆号五度；内声部不查",
      fix="上声部改成级进，或两部反向", source=f"{ALDW}；{STE}",
      bad=dict(key="C", a="3 1' 7 1'", t="1 4 2 1"), good=[G1, dict(key="C", a="3 2 1 -", t="1 5, 1 -")])
def _(w):
    V = view(w)
    for x, y in V.pairs():
        if x.mean < y.mean: x, y = y, x
        for a0, a1, b0, b1, t, same in _chg(V, x, y):
            k = kind(b1, a1)
            if _strict(w) and _live(V, t) > 2: continue
            if not same or k not in ('5', '8') or kind(b0, a0) == k or abs(a1.m - a0.m) <= 2: continue
            if a1.b != b1.b or a1.m < b1.m or abs(a1.m - a0.m) == 12: continue
            if _band(x, y) and (min(n.dur for n in (a0, a1, b0, b1)) < _beat(w, t) - 1e-6 or w.strength(t) > 1 or abs(b1.m - b0.m) <= 2 or w.chord_at(t) is None): continue          # 器乐旋律分解着跳，只查两部都是长音、一起跳到强拍的
            now = [n.m for v in V.real if (n := v.at(t))]
            if a1.m < max(now) or b1.m > min(now) or _same_chord(V, max(a0.b, b0.b), t): continue
            if k == '8' and V.sync(x, y) > .5: continue                          # 一半以上时间隔着八度才是加倍；四部圣咏的外声部平均就有三成
            yield Hit(t, (x.line, y.line), f"{x.name} {_mv(a0, a1)} 跳进、与 {y.name} {_mv(b0, b1)} 同向落到{'纯五度' if k == '5' else '八度'}，空洞的完全协和被突出")


@rule("hidden_perfect_dense", "三部以上，外声部在强拍跳进隐伏五八度", "counterpoint", "建议",
      "三个以上声部在响时，最高声部跳进、与最低声部同向，在强拍上落到纯五度或八度。内声部能替它遮一些，所以只提醒",
      exceptions="上声部级进；弱拍；同一和弦里换位", fix="让上声部级进到这个音，或让低音反向走", source=f"{ALDW}；巴赫众赞歌里外声部这样进强拍很少见",
      bad=dict(key="C", chords="I | V | I", a="3 - 5 - | 2 - 5 - | 1' - - -", m="1 - - - | 7, - - - | 5 - - -", t="1 - - - | 5, - 7, - | 1 - - -"), good=dict(key="C", chords="I | V | I", a="3 - 5 - | 2 - 7, - | 1 - - -", m="1 - - - | 7, - 5, - | 5, - - -", t="1 - - - | 5, - - - | 1, - - -"))
def _(w):
    V = view(w)
    for x, y in V.pairs():
        if x.mean < y.mean: x, y = y, x
        for a0, a1, b0, b1, t, same in _chg(V, x, y):
            k = kind(b1, a1)
            if not same or k not in ('5', '8') or kind(b0, a0) == k or not 2 < abs(a1.m - a0.m) < 12 or a1.b != b1.b or w.strength(t) > 1 or _live(V, t) < 3: continue
            now = [n.m for v in V.real if (n := v.at(t))]
            if a1.m < max(now) or b1.m > min(now) or a1.m < b1.m or _same_chord(V, max(a0.b, b0.b), t): continue
            yield Hit(t, (x.line, y.line), f"{x.name} {_mv(a0, a1)} 跳进、与 {y.name} {_mv(b0, b1)} 同向落到{'纯五度' if k == '5' else '八度'}")


@rule("reentry_dissonant", "声部休止之后从不协和音进来", "counterpoint", "建议",
      "一个声部休止一拍以上再进来，第一个音落在拍子上、占半拍以上，对当时的最低音却是二度或七度：没有前音可以解释它，听起来像进错了",
      exceptions="低音声部自己重新进来；与和弦记号相合的七音；倚音写法的下行级进，两拍以内就解决", fix="换成对低音的三、六、五、八度进来，或让它带着一个弱起级进到这个音", source="Fux：声部重新进入要从协和音开始；帕莱斯特里那的写法",
      bad=dict(key="C", a="5 3 . . | 7 1' 7 -", t="1 - - - | 1 - - -"), good=dict(key="C", a="5 3 . . | 5 1' 7 -", t="1 - - - | 1 - 5, -"))
def _(w):
    V = view(w)
    for v in V.real:
        for a, b in zip(v.ns, v.ns[1:]):
            if b.b - a.e < 1 - 1e-6 or b.dur < .5 - 1e-6 or not w.on_beat(b.b): continue
            lo = V.bass(b.b)
            if lo is None or lo.v is v or round(b.m - lo.m) % 12 not in (1, 2, 10, 11): continue
            c = w.chord_at(b.b); q = b.n
            if c is not None and c.root_pc is not None and round(b.m - c.root_pc) % 12 in {round(x) % 12 for _, x in c.tones}: continue
            if q is not None and 0 < b.m - q.m <= 2.1 and q.b - b.b <= 2 + 1e-6: continue
            yield Hit(b.b, (v.line,), f"{v.name} 休止之后从 {b.name} 进来，对低音 {lo.name} 是不协和音")


@rule("fugue_thin", "声明的赋格，几部很少一起响", "counterpoint classical", "建议",
      "声明了三部以上的赋格，呈示部之后全部声部一起响着的时间不到三分之一：大部分时候是二部，结束前显不出份量", exceptions="插句里撤掉一两部；声明的低谷",
      fix="在中段的主题进入下面补上对题，或让休止的声部早一点回来", source="《平均律》三部赋格在呈示部以后大半时间三部齐响",
      bad=dict(key="C", form="A:12", s=". . . . | . . . . | 1' 3' 2' 1' | 7 - 1' . | . . . . | . . . . | 3' - 2' - | 1' - - . | . . . . | . . . . | 5' - 4' - | 3' - - -", a=". . . . | 5 7 6 5 | 5 - - - | 5 - . . | 1' 7 6 5 | 4 5 6 5 | . . . . | . . . . | 1' 7 6 5 | 4 5 6 5 | 1' - 7 - | 1' - - -", t="1 3 2 1 | 7, - 1 - | 1 - - - | 1 - . . | 3 2 1 2 | 2 3 4 3 | 1 2 3 4 | 5 4 3 2 | 3 2 1 2 | 2 3 4 3 | 1 - 5, - | 1 - - -", claims=[("fugue", "*", "t a s", 1, dict(final=False))]),
      good=dict(key="C", form="A:12", s=". . . . | . . . . | 1' 3' 2' 1' | 7 - 1' . | 3' - 2' - | 1' - 7 - | 3' - 2' - | 1' - - - | 3' - 2' - | 1' - 7 - | 5' - 4' - | 3' - - -", a=". . . . | 5 7 6 5 | 5 - - - | 5 - . . | 1' 7 6 5 | 4 5 6 5 | 5 - 5 - | 5 - - - | 1' 7 6 5 | 4 5 6 5 | 1' - 7 - | 1' - - -", t="1 3 2 1 | 7, - 1 - | 1 - - - | 1 - . . | 3 2 1 2 | 2 3 4 3 | 1 2 3 4 | 5 4 3 2 | 3 2 1 2 | 2 3 4 3 | 1 - 5, - | 1 - - -", claims=[("fugue", "*", "t a s", 1, dict(final=False))]))
def _(w):
    from .core import CLAIMS
    for k, wh, a, kw in getattr(w.song, 'claims', ()) if w.song is not None else ():
        if k != 'fugue': continue
        vs = str(CLAIMS[k].bind(a, kw)['voices']).split()
        if len(vs) < 3: continue
        V = view(w); mine = [v for v in V.real if (v.line.of or v.line.name) in vs or v.name in vs]
        if len(mine) < 3: continue
        t0 = max(v.ns[0].b for v in mine) + float(CLAIMS[k].bind(a, kw)['subject']) * w.meters[0].bar; q = [t0 + i / 2 + .01 for i in range(int((w.end - t0) * 2))]
        n = sum(sum(v.at(t) is not None for v in V.real) >= len(vs) for t in q)
        if len(q) >= 32 and n < len(q) / 3: yield Hit(None, tuple(v.line for v in mine), f"呈示部以后 {len(q) / 2:g} 拍里，{len(vs)} 部齐响的只有 {n / 2:g} 拍")


@rule("afterbeat_perfect", "隔拍连续五八度", "counterpoint", "应当",
      "二部写作里一部走长音、另一部在中间插了音，长音相继两个起点上仍是同向的纯五度或八度",
      exceptions="中间那部跳开四度以上再回来；延留（6–5、5–6 链）；两次相距超过一小节",
      fix="中间改成四度以上的反向跳进，或换掉一个强拍音程", source=f"Fux 二类；Open Music Theory 四类 “after-beat”；{ALDW}",
      bad=dict(key="C", a="5 - 6 - | 6 - 5 - | 5 - 3 -", t="1 - - - | 2 - - - | 1 - - -"), good=dict(key="C", a="5 - 1 - | 6 - 4 - | 3 - - -", t="1 - - - | 2 - - - | 1 - - -"))
@strict
def _(w):
    V = view(w); bar = lambda t: w.meter_at(t).bar
    for p in V.pairs() if len(V.real) == 2 else ():
        for x, y in (p, p[::-1]):                    # y 是走长音的一部
            for b0 in y.ns:
                b1 = b0.n
                if b1 is None or b1.m == b0.m or V.cut(b0, b1): continue
                a0, a1 = x.at(b0.b), x.at(b1.b)
                if not a0 or not a1 or a0.b != b0.b or a1.b != b1.b or a0.n is a1 or a0 is a1: continue
                if not bar(b0.b) / 2 <= b0.dur + 1e-6 <= bar(b0.b) + 1e-5 or (a1.m - a0.m) * (b1.m - b0.m) <= 0: continue
                k = kind(b1, a1)
                if k not in ('5', '8') or kind(b0, a0) != k: continue
                mid, n = [], a0.n
                while n is not None and n is not a1: mid.append(n); n = n.n
                if n is None or any(abs(m.m - a0.m) >= 5 for m in mid): continue
                yield Hit(b1.b, (x.line, y.line), f"{x.name} 的 {a0.name}…{a1.name} 与 {y.name} 的 {_mv(b0, b1)}：中间的{'、'.join(m.name for m in mid[:3])}掩不住前后两个{'纯五度' if k == '5' else '八度'}")


@rule("unequal_fifths", "减五度接纯五度", "classical counterpoint", "应当",
      "低音与某声部由减五度同向走到纯五度：减五度没有向内解决，又落进完全协和",
      exceptions="纯五度接减五度；两个上声部之间；低音与别的声部走平行十度的上行 I–V43–I6",
      fix="减五度两音向内收到三度", source=ALDW,
      bad=dict(key="C", a="3 4 5 -", t="1 7, 1 -"), good=dict(key="C", a="5 4 3 -", t="1 7, 1 -"))
def _(w):
    V = view(w)
    for x, y in V.pairs():
        if x.mean < y.mean: x, y = y, x
        for a0, a1, b0, b1, t, same in _chg(V, x, y):
            if not same or kind(b0, a0) != 'd5' or kind(b1, a1) != '5' or a0.m < b0.m: continue
            lo = V.bass(t); lo0 = V.bass(max(a0.b, b0.b))
            if lo is not b1 or lo0 is not b0: continue
            if any(_light(w, n) for n in (a0, a1, b0, b1)): continue
            tenth = any(v is not x and v is not y and (c0 := v.at(max(a0.b, b0.b))) and (c1 := v.at(t)) and gen(b0, c0)[0] % 7 == 2 == gen(b1, c1)[0] % 7 for v in V.real)
            if tenth and a1.m > a0.m: continue
            yield Hit(t, (x.line, y.line), f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)}：减五度同向走进纯五度")


DISS = {1, 2, 10, 11}


def _strong(w, t):
    """严格对位里只能放协和音或延留的位置：小节头；二分音符为拍时另加次强拍"""
    m = w.meter_at(t); return w.strength(t) <= (1 if m.den == 2 and m.num >= 4 else 0)


def _step(a, b): return a is not None and b is not None and abs(b.d - a.d) == 1 and abs(b.m - a.m) <= 2.5


def _dis(V, x, y, bass):
    """两音是否不协和；四度、三全音只对最低音算"""
    s = round(abs(x.m - y.m)) % 12; g = abs(x.d - y.d) % 7
    if s in DISS or g in (1, 6): return True
    return (s in (5, 6) or g in (3, 4) and s not in (5, 7)) and (x is bass or y is bass) and not (s == 7 and g == 4)


def _figure(w, n):
    """新起的音 n 作为不协和时的来历：经过 邻音 换音 先现 …；没有则 None"""
    p, q = n.p, n.n; beat = _tactus(w, n.b); on = _strong(w, n.b)
    if on and not (n.dur <= beat / 2 + 1e-6 and p is not None and p.d - n.d == 1 and _step(n, q) and q.d < n.d): return None
    if n.dur > beat + 1e-6 and not on: return None
    if _step(p, n) and _step(n, q): return '经过' if (n.d - p.d) == (q.d - n.d) else '邻音'
    if p is not None and q is not None:
        r = q.n
        if n.d - p.d == -1 and q.d - n.d == -2 and r is not None and r.d > q.d: return '换音'                # cambiata（第四音多半级进，十五世纪起也有跳回的）
        if p.d - n.d == 1 and q.m == n.m and n.dur <= beat / 2 + 1e-6: return '先现'
        if abs(n.d - p.d) == 1 and q.d - n.d == -2 * (n.d - p.d) and r is not None and r.d == p.d: return '双邻音'
        if p.p is not None and n.d - p.d == -2 * (p.d - p.p.d) and abs(p.d - p.p.d) == 1 and q.d == p.p.d: return '双邻音'
    return None


def _tactus(w, t):
    m = w.meter_at(t); return 4 / m.den * (m.groups[0] if m.den >= 8 else 1) * (2 if m.den == 4 else 1)


def _resolve(n, within):
    """延留音 n 之后的解决音：下二度；中间可插装饰音，解决须在 within 拍内到。→ (解决音, 是否向下)"""
    q, t = n.n, n.e; k = 0
    while q is not None and q.b <= t + within + 1e-6 and k < 5:
        if q.d == n.d - 1: return q
        q = q.n; k += 1
    return None


def _clashes(V):
    """每处新出现的不协和 (拍, 上音, 下音, 低音)"""
    c = V.__dict__.get('_cl')
    if c is None:
        c = []
        for k, t in enumerate(V.T):
            ns = [n for v, n in zip(V.vs, V.S[k]) if n and v in V.ra]
            if len(ns) < 2: continue
            lo = min(ns, key=lambda n: n.m)
            for i, x in enumerate(ns):
                for y in ns[i + 1:]:
                    if (abs(x.b - t) < 1e-6 or abs(y.b - t) < 1e-6) and _dis(V, x, y, lo): c.append((t, x, y, lo) if x.m >= y.m else (t, y, x, lo))
        V._cl = c
    return c


def _why(V, w, t, x, y):
    """这处不协和的来历；说不出来历返回 None"""
    tac = _tactus(w, t)
    for n, o in ((x, y), (y, x)):
        f = _figure(w, n)
        if f and not (f == '换音' and o.n is not None and o.n.b < n.e - 1e-6): return f                      # 换音跳开时对面要按住不动
        r = _resolve(n, tac)
        if r is None or r.b <= t: continue
        q = o.v.at(r.b)
        if q is not None and round(abs(r.m - q.m)) % 12 in DISS and not _figure(w, q) and not (q.p is o and _step(o, q)): continue          # 到了“解决音”仍与对面成二度七度，没有解决
        if abs(n.b - t) > 1e-6: return '延留'
        if n.p is not None and n.p.m == n.m and not (r.dur < tac / 2 - 1e-6 and (r.n is None or r.n.m == n.m or r is not n.n and r.dur < n.dur - 1e-6)): return '延留'      # 换字重唱一遍的延留：解决音要站得住，不是跑动里擦过
        lo = V.bass(t)
        if round(n.m - lo.m) % 12 == 5 and n is not lo and not _strong(w, t) and n.p is not None and n.dur >= tac - 1e-6 and lo.b < t: return '协和四度'   # 弱拍进来的四度，留到强拍成延留
    if round(x.m - y.m) % 12 == 6 and not _strong(w, t) and any(n.n is not None and abs(n.n.m - n.m) == 1 and _step(n, n.n) for n in (x, y)): return '三全音'       # 弱位的减五、增四，有一音半音解决
    return None


def _open(V, w):
    """说不出来历的不协和，每处一条：(拍, 上, 下, 低音, 类) 类 = fourth | held | strong | weak"""
    c = V.__dict__.get('_op')
    if c is None:
        c = V._op = []
        for t, x, y, lo in _clashes(V):
            if _why(V, w, t, x, y) is not None: continue
            s = round(x.m - y.m) % 12; held = min(x.b, y.b) < t - 1e-6; on = _strong(w, t)
            c.append((t, x, y, lo, 'held' if held and on else 'fourth' if s == 5 else 'strong' if on else 'weak'))
    return c


NAME = {1: '小二度', 2: '大二度', 5: '纯四度', 6: '三全音', 10: '小七度', 11: '大七度'}
def _nm(x, y): return NAME.get(round(abs(x.m - y.m)) % 12, '增减音程')
def _hit(t, x, y, tail): return Hit(t, (x.v.line, y.v.line), f"{x.v.name} {x.name} 对 {y.v.name} {y.name} 成{_nm(x, y)}，{tail}")


STR = "严格对位只有协和音与延留可以落在强拍；"
@rule("dissonance_strong", "强拍不协和又不是延留", "counterpoint", "必须",
      "小节头（二分音符为拍时另加次强拍）上两声部同时起音成二度、七度或三全音",
      exceptions="从前一拍留过来（含换字重唱）并级进下行的延留；两个上声部之间的四度、三全音",
      fix="把不协和音移到弱拍当经过音，或从前一拍延续过来作延留；十八世纪写法请写上 s.chords，或用 idiom='classical'", source=f"Fux 二、三类；{JEP}",
      bad=dict(key="C", a="5 - 3 - | 4 - 3 - | 3 - - -", t="1 - - - | 5, - - - | 1 - - -"), good=dict(key="C", a="1' - 6 - | 5 - 4 - | 3 - - -", t="1 - - - | 1 - - - | 1 - - -"))
@strict
def _(w):
    V = view(w)
    for t, x, y, lo, c in _open(V, w):
        if c == 'strong': yield _hit(t, x, y, "在强拍上同时撞出来，没有预备")


@rule("dissonance_weak", "弱拍不协和没有级进进出", "counterpoint", "必须",
      "弱拍上新起的不协和音（二、七度，对最低音的三全音）不是经过音、邻音、换音（cambiata）、双邻音或先现音",
      exceptions="换音：级进下行进入、跳下三度、再回升；双邻音：上邻—下邻—本音；先现：级进下行到下一拍的同音；对面那个音自己是经过音或延留",
      fix="进来和离开都改成级进，或换成协和音", source=f"Fux 二、三类；{JEP}；Open Music Theory 三类",
      bad=dict(key="C", a="5 7 5 -", t="1 - - -"), good=[dict(key="C", a="5 4 3 -", t="1 - - -"), dict(key="C", a="1' 7 5 6 | 7 - 1' -", t="1 - - - | 5, - 1 -"), dict(key="C", a="3 4 2 3 | 3 - - -", t="1 - - - | 1 - - -")])
@strict
def _(w):
    V = view(w)
    for t, x, y, lo, c in _open(V, w):
        if c == 'weak':
            n = x if abs(x.b - t) < 1e-6 else y
            yield _hit(t, x, y, f"而 {n.name} 前接 {n.p.name if n.p else '休止'}、后接 {n.n.name if n.n else '休止'}，不是级进经过或邻音")


@rule("fourth_above_bass", "对最低音的四度当协和用", "counterpoint", "必须",
      "某声部与最低声部成纯四度，而不是经过、邻音、延留或“协和四度”",
      exceptions="上声部之间的四度；弱拍进来、留到强拍再级进下行的协和四度；平行六和弦里的上方四度",
      fix="低音改成三音或根音，或让上面那个音级进经过", source=f"{JEP}；Stevens 对位讲义 6.2",
      bad=dict(key="C", a="1' - 3' - | 1' - - -", t="5 - 5 - | 1 - - -"), good=[dict(key="C", a="1' - 7 - | 1' - - -", t="3 - 5, - | 1 - - -"), dict(key="C", s="1 - 7, - | 1 - - -", a="5 - 5 - | 5 - - -", t="3 - 2 - | 1 - - -")])
@strict
def _(w):
    V = view(w)
    for t, x, y, lo, c in _open(V, w):
        if c == 'fourth': yield _hit(t, x, y, "对最低音的四度是不协和，要当经过音或延留处理")


@rule("suspension_resolution", "延留没有级进向下解决", "counterpoint", "必须",
      "从前一拍留到强拍的音与新起的音成不协和，之后没有在一拍内级进下行",
      exceptions="中间插协和音、下邻音或先现音的装饰解决；解决时低音同时换音",
      fix="下一个音改为级进向下", source=f"Fux 四类；{JEP}",
      bad=dict(key="C", a=". . 1' - | - - 3' - | 1' - - -", t="1 - - - | 2 - - - | 1 - - -"), good=dict(key="C", a=". . 1' - | - - 7 - | 1' - - -", t="1 - - - | 2 - - - | 1 - - -"))
@strict
def _(w):
    V = view(w)
    for t, x, y, lo, c in _open(V, w):
        if c == 'held':
            n = x if x.b < y.b else y
            yield _hit(t, x, y, f"{n.name} 是延留来的，应级进下行，现在接到 {n.n.name if n.n else '休止'}")


def _susp(V, w):
    """全部延留 (拍, 延留音, 对方, 解决音)"""
    c = V.__dict__.get('_su')
    if c is None:
        _open(V, w); c = V._su = []
        for t, x, y, lo in _clashes(V):
            for n, o in ((x, y), (y, x)):
                held = abs(n.b - t) > 1e-6; re = not held and n.p is not None and n.p.m == n.m
                if (held or re) and abs(o.b - t) < 1e-6 and not _figure(w, o) and w.strength(t) <= 2:
                    r = _resolve(n, _tactus(w, t))
                    if r is not None and r.b > t: c.append((t, n if held else n.p, o, r)); break
    return c


@rule("suspension_prep", "延留没有协和的预备", "counterpoint", "必须",
      "延留音最初进来的那一刻，与别的声部就已是没有来历的不协和",
      exceptions="协和四度；链式延留里前一个解决音当下一个的预备",
      fix="把预备处改成协和音程", source=f"Fux 四类；{KEN}",
      bad=dict(key="C", a=". . 4 - | - - 3 - | 3 - - -", t="5, - - - | 1 - - - | 1 - - -"), good=dict(key="C", a=". . 1' - | - - 7 - | 1' - - -", t="1 - - - | 2 - - - | 1 - - -"))
@strict
def _(w):
    V = view(w); bad = {}
    for t, x, y, lo in _clashes(V):
        for n, o in ((x, y), (y, x)):
            if abs(n.b - t) < 1e-6: bad.setdefault(id(n), (t, n, o))
    for t, n, o, r in _susp(V, w):
        h = bad.get(id(n))
        if h and _why(V, w, h[0], *((h[1], h[2]) if h[1].m >= h[2].m else (h[2], h[1]))) not in ('协和四度', '延留', '三全音', '经过'):
            yield Hit(t, (n.v.line, o.v.line), f"{n.v.name} 的延留 {n.name} 在 {h[1]!r} 进来时已与 {h[2].v.name} 的 {h[2].name} 成{_nm(n, h[2])}，预备必须协和")


@rule("suspension_doubled", "解决音已在别处响着", "counterpoint", "应当",
      "三部以内，延留还没解决，另一上声部已在同一高度唱着它的解决音，不协和的张力被抢走",
      exceptions="9–8：解决音在低音；解决音隔着八度；短经过",
      fix="那个声部换到别的和弦音", source=KEN,
      bad=dict(key="C", s="1 - 1 - | - - 7, - | 1 - - -", a="5 - - - | 7 - - - | 5 - - -", t="1 - - - | 5, - - - | 1 - - -"), good=dict(key="C", s="1 - 1 - | - - 7, - | 1 - - -", a="5 - - - | 5 - - - | 3 - - -", t="1 - - - | 5, - - - | 1 - - -"))
@strict
def _(w):
    V = view(w); seen = set()
    for t, n, o, r in _susp(V, w):
        if id(n) in seen or _live(V, t) > 3: continue
        lo = V.bass(t)
        for v in V.real:
            m = v.at(t)
            if m is None or m is lo or v is n.v or m.m != r.m or m.dur < _tactus(w, t) / 2 or m.e < r.b: continue
            seen.add(id(n)); yield Hit(t, (n.v.line, v.line), f"{n.v.name} 的 {n.name} 正要解决到 {r.name}，{v.name} 却已唱着 {m.name}"); break


@rule("suspension_meter", "延留落在比解决更弱的位置", "counterpoint", "应当",
      "延留的不协和时刻比它的解决点还弱，推力反了", exceptions="链式延留；三拍子第二拍；比拍更细的层次按该层强弱算",
      fix="整体移半小节，让不协和落在强拍", source=KEN,
      bad=dict(key="C", a="1' - 7 - | 1' - - -", t="6, 2 - - | 1 - - -"), good=dict(key="C", a=". . 1' - | - - 7 - | 1' - - -", t="1 - - - | 2 - - - | 1 - - -"))
@strict
def _(w):
    V = view(w)
    for t, n, o, r in _susp(V, w):
        if w.meter_at(t).num % 3 and w.strength(t) >= w.strength(r.b) + 1 and w.bar_of(t) == w.bar_of(r.b): yield Hit(t, (n.v.line, o.v.line), f"{n.v.name} 的 {n.name} 在弱处成不协和，却在更强的位置解决到 {r.name}")


@rule("suspension_two_part", "二部延留解决到空洞音程", "counterpoint", "应当",
      "二部写作里用了 2–1、下声部 7–8 或 4–5：不协和解决到完全协和",
      exceptions="三部以上由第三个声部补足；9–8（慎用）",
      fix="上声部用 7–6、4–3，下声部用 2–3", source=f"Fux 四类；{JEP}",
      bad=dict(key="C", a=". . 2 - | - - 1 - | 2 - - -", t="7, - - - | 1 - - - | 7, - - -"), good=dict(key="C", a="3 - - - | 2 - - - | 3 - - -", t=". . 1 - | - - 7, - | 1 - - -"))
@strict
def _(w):
    V = view(w)
    if len(V.real) != 2: return
    for t, n, o, r in _susp(V, w):
        q = o.v.at(r.b)
        if q is not o: continue
        d = abs(o.m - r.m); up = n.m > o.m
        if up and d == 0 or not up and kind(*sorted((o, r), key=lambda z: z.m)): yield Hit(t, (n.v.line, o.v.line), f"{n.v.name} {n.name}→{r.name} 对 {o.v.name} {o.name}：解决到{'同度' if d == 0 else '八度' if d % 12 == 0 else '五度'}，二部里太空")


@rule("suspension_chain", "延留链掩不住的平行", "counterpoint", "必须",
      "同一对声部接连两个延留都解决到八度（9–8 链），或都解决到五度而对方同向：去掉延留就是平行五八度",
      exceptions="7–6、4–3、2–3 链；5–6 与 6–5 链",
      fix="改用 7–6 或 4–3 链", source=f"{KEN}；Open Music Theory",
      bad=dict(key="C", a="5 - 3' - | - - 2' - | - - 1' - | 1' - - -", t="1 - - - | 2 - - - | 1 - - - | 1 - - -"), good=dict(key="C", a="1' - 1' - | - - 7 - | - - 6 - | - - 5 -", t="4 - 3 - | 2 - - - | 1 - - - | 7, - - -"))
@strict
def _(w):
    V = view(w); last = {}
    for t, n, o, r in _susp(V, w):
        q = o.v.at(r.b); k = q and kind(*sorted((q, r), key=lambda z: z.m)); key = (n.v, o.v); p = last.get(key)
        if k in ('5', '8') and p and p[0] == k and p[2].e == q.b and t - p[3] <= w.meter_at(t).bar + 1e-6 and (r.m - p[1].m) * (q.m - p[2].m) > 0:
            yield Hit(t, (n.v.line, o.v.line), f"{n.v.name} 接连解决到 {p[1].name}、{r.name}，与 {o.v.name} 的 {p[2].name}、{q.name} 都是{'八度' if k == '8' else '五度'}：去掉延留就是平行")
        last[key] = (k, r, q, t) if q else None


def _letters7(ns):
    """这些音能否叠成一个三度堆（三和弦、七和弦）→ 根音字母，否则 None"""
    L = {n.d % 7 for n in ns}
    return next((r for r in L if all((x - r) % 7 in (0, 2, 4, 6) for x in L)), None)


def _blind(x, y):
    """没写和弦、又是乐器：七和弦的分解、一记一记的和弦里，撞着的两个音多半都是和弦音，单看音分不清，不判"""
    return (x.v.line.inst or y.v.line.inst) is not None and not (_vocal(x.v) and _vocal(y.v))


@rule("dissonance_nowhere", "撞音没有去处", "classical counterpoint", "必须",
      "两声部在同一刻起音撞成二度或七度，两个音都是跳进来又跳走，也不是下行解决的七和弦七音",
      exceptions="经过、邻音、延留、倚音、先现、换音（总有一头是级进或同音）；同一个七和弦里的分解；短于四分之一拍的装饰",
      fix="让其中一个音级进离开（最好向下），或换成和弦音", source=f"{ALDW}；{KEN}",
      bad=dict(key="C", a="1' 4 1' -", t="1 5 3 -", b="1, 5,, 1, -"), good=[dict(key="C", a="1' 4 3 -", t="1 5, 1 -"), dict(key="C", a="1' 7 5 4 | 3 - - -", t="3 5 - 5 | 1 - - -")])
def _(w):
    V = view(w)
    for t, x, y, lo in _clashes(V):
        if round(x.m - y.m) % 12 not in DISS or min(x.dur, y.dur) < _beat(w, t) / 2 or abs(x.b - y.b) > 1e-6 or x.v.line.aux or y.v.line.aux: continue          # 双音里拆出来的那一半前后不成线
        near = lambda n: any(q is not None and abs(q.d - n.d) <= 1 and abs(q.m - n.m) <= 2.5 for q in (n.p, n.n)) or n.n is not None and n.n.n is not None and n.n.n.d == n.d - 1
        if near(x) or near(y): continue
        ch = w.chord_at(t)
        if ch is not None and {round(x.m) % 12, round(y.m) % 12} <= {round(q) % 12 for q in ch.pcs()}: continue          # 都是和弦音，去向归和声规则
        if ch is None and _blind(x, y): continue
        ns = [n for v in V.vs if (n := v.at(t))]; r = _letters7(ns)
        if r is not None and _same_chord(V, t, max(x.e, y.e) if max(x.e, y.e) < w.end else t): continue
        yield _hit(t, x, y, f"{x.name}（{x.p.name if x.p else '休止'}→ →{x.n.name if x.n else '休止'}）与 {y.name}（{y.p.name if y.p else '休止'}→ →{y.n.name if y.n else '休止'}）都没有级进的来路或去处")


@rule("semitone_clash", "同一刻起音的小二度", "classical counterpoint", "应当",
      "两声部同时起音，恰好相距一个半音（不是大七度、小九度），各不短于半拍，外音又没有预备：即使随后级进走开，也听成拉错",
      exceptions="从前一音留住或同音重击、随后下行的延留；大七和弦里的两个音；颤音、波音等装饰；短于半拍；一人奏的双音",
      fix="把外音移开一个八度，或让它先响、后解决，或让和弦音晚半拍进来", source=f"{ALDW}；{KEN}",
      bad=dict(key="C", chords="I | V7 | I", s="1' - - - | 7 - 2' 7 | 1' - - -", a="3 - - - | 4 - 1 2 | 3 - - -", t="1 - - - | 5, - 7, 7, | 1 - - -", b="1, - - - | 5,, - - - | 1, - - -"),
      good=[dict(key="C", chords="I | V7 | I", s="1' - - - | 7 - 2' 7 | 1' - - -", a="3 - - - | 4 - 1 2 | 3 - - -", t="1 - - - | 5, - 5, 7, | 1 - - -", b="1, - - - | 5,, - - - | 1, - - -"), dict(key="C", chords="Imaj7 | IVmaj7", s="1' - - - | 1' - - -", a="7 - - - | 6 - - -", b="1, - - - | 4,, - - -")])
def _(w):
    V = view(w)
    if _strict(w): return
    for t, x, y, lo in _clashes(V):
        if round(abs(x.m - y.m)) != 1 or abs(x.b - y.b) > 1e-6 or min(x.dur, y.dur) < _beat(w, t) / 2 - 1e-6 or x.v.line.of and x.v.line.of == y.v.line.of: continue
        if any(n.src.orn or any(m and m[0] in ('trill', 'turn_up', 'turn_down', 'mordent_up', 'mordent_down', 'grace', 'appoggiatura') for m in n.src.marks) for n in (x, y)): continue
        h = w.chord_at(t); ps = {round(q) % 12 for q in h.pcs()} if h is not None else None
        if any(n.p is not None and n.p.m == n.m for n in (x, y) if ps is None or round(n.m) % 12 not in ps): continue              # 外音自己有预备
        if ps is not None and {round(x.m) % 12, round(y.m) % 12} <= ps or ps is None and (_blind(x, y) or _letters7([n for v in V.vs if (n := v.at(t))]) is not None): continue
        yield _hit(t, x, y, "同一刻敲出来，没有预备")


@rule("parallel_dissonance", "二部平行七度、二度", "classical counterpoint", "应当",
      "只有两部在响，两部同时换音、同一方向，前后都是二度、七度或九度：前一个不协和没有解决，就换成了另一个",
      exceptions="三部以上；短于半拍的装饰", fix="让一部先解决到三度、六度，另一部再动；或改成反向", source=f"{FUX}；{KEN}",
      bad=dict(key="C", a="1' - 1' 7 | 1' - - -", t="1 - 2 1 | 1 - - -"), good=dict(key="C", a="1' - 1' 7 | 1' - - -", t="1 - 2 2 | 1 - - -"))
def _(w):
    V = view(w)
    for x, y in V.pairs():
        for a0, a1, b0, b1, t, same in _chg(V, x, y):
            if not same or a1.b != b1.b or not all(abs(p.d - q.d) % 7 in (1, 6) and round(abs(p.m - q.m)) % 12 in DISS for p, q in ((a0, b0), (a1, b1))): continue
            if min(n.dur for n in (a0, a1, b0, b1)) < _beat(w, t) / 2 - 1e-6 or any(sum(len(l.sounding(u)) for l in w.lines if not l.drums) != 2 for u in (max(a0.b, b0.b), t)): continue
            yield Hit(t, (x.line, y.line), f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)}：{_nm(a0, b0)}没有解决，又同向走成{_nm(a1, b1)}")


QUAL = {(1, 3): '增二度', (3, 6): '增四度', (4, 6): '减五度', (4, 8): '增五度', (3, 4): '减四度', (5, 7): '减六度', (5, 10): '增六度', (6, 9): '减七度', (6, 10): '小七度', (6, 11): '大七度', (2, 2): '减三度', (2, 5): '增三度', (0, 1): '增同度', (1, 0): '减二度', (7, 11): '减八度', (7, 13): '增八度'}
def _leap(a, b): return abs(b.d - a.d), abs(round(b.m - a.m))
def _vocal(v):
    """人声，或没写明乐器而音域、走法都像人声的声部"""
    l = v.line
    if l.role == 'voice' or l.family in ('voice', 'choir') or any(n.lyric for n in l.notes): return True
    return l.inst is None and l.family in ('', None) and max(n.m for n in v.ns) - min(n.m for n in v.ns) <= 19 and min(n.dur for n in v.ns) >= .25


@rule("melodic_leap_strict", "严格对位的禁用跳进", "counterpoint", "必须",
      "同一声部相邻两音是增减音程、下行六度、七度，或超过八度",
      exceptions="上行小六度、纯八度；上行大六度另见 major_sixth_leap；乐句之间、长音收句之后或中间有休止",
      fix="拆成两步，或移一个八度到句界", source=f"{JEP}；Fux 一类；Stevens 对位讲义 6.1",
      bad=dict(key="C", a="5 4 7 1'", t="1 - 5, 1"), good=dict(key="C", a="5 4 6 5", t="1 - 4, 1"))
@strict
def _(w):
    V = view(w)
    for v in V.real:
        for a in v.ns:
            b = a.n
            if b is None or V.cut(a, b) or a.m == b.m: continue
            g, s = _leap(a, b)
            if g in (5, 9) and s in (8, 9, 15, 16) and a.dur >= 2 * _tactus(w, a.b): continue          # 长音收住一句，下一句另起
            if (g, s) == (0, 1) or g <= 1 and s <= 2 or (g, s) in ((2, 3), (2, 4), (3, 5), (4, 7), (7, 12)) or g == 5 and s in (8, 9) and b.m > a.m: continue
            q = QUAL.get((g, s)) or ('小六度' if (g, s) == (5, 8) else '大六度' if (g, s) == (5, 9) else f'{g + 1} 度' if s > 12 else '增减音程')
            yield Hit(b.b, (v.line,), f"{v.name} {_mv(a, b)} 是{'上行' if b.m > a.m else '下行'}{q}，这一语汇不用")


@rule("major_sixth_leap", "上行大六度", "counterpoint", "应当",
      "同一声部上行跳大六度", exceptions="长音收住一句、下一句另起", fix="改成小六度、八度，或拆成五度加级进", source=f"{JEP}；Fux 一类（帕莱斯特里那六十个乐章里只有四处）",
      bad=dict(key="C", a="5, 3 2 1", t="1, - 5,, 1,"), good=dict(key="C", a="5, 1 2 1", t="1, - 5,, 1,"))
@strict
def _(w):
    V = view(w)
    for v in V.real:
        for a in v.ns:
            b = a.n
            if b is not None and not V.cut(a, b) and b.m > a.m and _leap(a, b) == (5, 9) and a.dur < 2 * _tactus(w, a.b): yield Hit(b.b, (v.line,), f"{v.name} {_mv(a, b)} 上行大六度，严格体只许上行小六度")


@rule("melodic_aug", "旋律增音程", "classical", "应当",
      "人声声部相邻两音是增二、增四、增五度，或七度、超过八度的跳进；器乐声部只查一拍以上的长音跳大七度",
      exceptions="减五、减四、减七度跳进后反向解决；同一和弦内分解；器乐跳大七度再半音走到八度；器乐声部的其他音程与低音；乐句之间",
      fix="增二度改走旋律小调（上行 #6 #7，下行 7 6）；增四度改成反向的减五度", source=f"{ALDW}；{KEN}",
      bad=[dict(key="C minor", a=("5 6 #7 1'", dict(role="voice")), t="1 - 5, 1"), dict(key="A minor", chords="i | VI | V | i", s="C5 | C5 | B4 | A4", a="E4 | A4 | E4 | E4", t="E3 | F3 | G#3 | A3", b="A2 | F2 | E2 | A2")], good=[dict(key="C minor", a=("5 #6 #7 1'", dict(role="voice")), t="1 - 5, 1"), dict(key="C minor", a="5 6 #7 1'", t="1 - 5, 1")])
def _(w):
    V = view(w)
    for v in V.real:
        four = len(V.real) >= 4 and v.line.inst is None and max(n.m for n in v.ns) - min(n.m for n in v.ns) <= 19 and min(n.dur for n in v.ns) >= .5       # 没写乐器的四部和声按人声写法查
        if v.line.role == 'bass': continue
        if not (_vocal(v) or four):
            for a in v.ns:
                b = a.n
                if b is None or V.cut(a, b) or _leap(a, b) != (6, 11) or min(a.dur, b.dur) < 1 or w.strength(b.b) > 2 or _same_chord(V, a.b, b.b) and _member(V, b.b, a, b) or b.n is not None and abs(b.n.m - a.m) == 12: continue          # 跳到导音、接着半音上到八度，是倚音写法
                yield Hit(b.b, (v.line,), f"{v.name} {_mv(a, b)} 跳大七度，像是差半音没够到八度")
            continue
        for a in v.ns:
            b = a.n
            if b is None or V.cut(a, b): continue
            g, s = _leap(a, b)
            if (g, s) in ((1, 3), (3, 6), (4, 8), (6, 10), (6, 11)) or s > 12:
                if (g, s) != (1, 3) and _same_chord(V, a.b, b.b): continue
                if b.n is not None and abs(b.n.d - b.d) == 1 and (g, s) == (6, 10) and (b.n.m - b.m) * (b.m - a.m) < 0: continue
                yield Hit(b.b, (v.line,), f"{v.name} {_mv(a, b)} 是{QUAL.get((g, s), '超过八度的跳进')}，难唱准也难听成一条线")


def _runs(v, V):
    """同向进行的极大段 [音…]（同音反复不断开）"""
    out, cur, d = [], [v.ns[0]], 0
    for a, b in zip(v.ns, v.ns[1:]):
        e = (b.m > a.m) - (b.m < a.m)
        if a.n is not b or V.cut(a, b): out.append(cur); cur, d = [b], 0
        elif e == 0 or d in (0, e): cur.append(b); d = d or e
        else: out.append(cur); cur, d = [a, b], e
    return out + [cur]


@rule("tritone_outline", "一段线条勾出增四度", "counterpoint", "应当",
      "从一个拐点到下一个拐点恰好是增四度，听的人会把两头连起来",
      exceptions="两头是减五度且随后向内级进；末音是导音并接着上行（没有拐弯）；拐点是短音",
      fix="把拐点再推进一级，或早一级折返", source=f"{JEP}；Stevens 对位讲义 6.1",
      bad=dict(key="C", a="1' - 4 - | 5 6 7 - | 5 - 6 -", t="1 - - - | 1 - 5, - | 1 - 4, -"), good=dict(key="C", a="1' - 4 - | 5 6 7 1' | 7 - 1' -", t="1 - - - | 1 - 5, 1 | 5, - 1 -"))
@strict
def _(w):
    V = view(w)
    for v in V.real:
        for r in _runs(v, V):
            if len(r) < 3 or _leap(r[0], r[-1]) != (3, 6) or min(r[0].dur, r[-1].dur) < _tactus(w, r[0].b) / 2: continue
            yield Hit(r[0].b, (v.line,), f"{v.name} 从 {r[0].name} 一路走到 {r[-1].name} 折返，两头是增四度")


@rule("leap_recovery_strict", "大跳后不回头", "counterpoint", "应当",
      "跳进六度以上之后又往同一方向走（跳前也没有反向铺垫）",
      exceptions="跳前刚从反方向过来；跳到句末；同一和弦内五度加四度合成八度",
      fix="跳后反向级进", source=f"{JEP}；Fux 一类",
      bad=dict(key="C", a="3 1' 2' 1' | 7 - 1' -", t="1 - - - | 5, - 1 -"), good=dict(key="C", a="3 1' 7 6 | 7 - 1' -", t="1 - - - | 5, - 1 -"))
@strict
def _(w):
    V = view(w)
    for v in V.real:
        for a in v.ns:
            b = a.n
            if b is None or b.n is None or V.cut(a, b) or V.cut(b, b.n): continue
            j = b.m - a.m
            if abs(j) < 8 or (b.n.m - b.m) * j <= 0 or a.p is not None and (a.m - a.p.m) * j < 0: continue
            if abs(b.n.m - a.m) == 12: continue
            yield Hit(b.b, (v.line,), f"{v.name} {_mv(a, b)} 大跳后继续{'上' if j > 0 else '下'}到 {b.n.name}，应当反向级进收回来")


@rule("leaps_same_way", "同向连跳", "counterpoint", "应当",
      "同一方向接连三次跳进，或两次跳进合起来超过八度",
      exceptions="两跳合成三和弦、六度、七度（低音的四度加四度）或八度", fix="第二跳之后折返，或中间插级进", source=f"{JEP}；Stevens 对位讲义 6.1",
      bad=dict(key="C", a="1 5 2' 1'", t="1 - 5, 1"), good=dict(key="C", a="1 3 5 4", t="1 - - 2"))
@strict
def _(w):
    V = view(w)
    for v in V.real:
        for a in v.ns:
            b = a.n; c = b and b.n
            if c is None or V.cut(a, b) or V.cut(b, c): continue
            i, j = b.m - a.m, c.m - b.m
            if i * j <= 0 or min(abs(i), abs(j)) < 3 or min(abs(b.d - a.d), abs(c.d - b.d)) < 2: continue
            g = abs(c.d - a.d); d = c.n; k = d is not None and not V.cut(c, d) and (d.m - c.m) * j > 0 and abs(d.d - c.d) >= 2
            if g > 7 or k: yield Hit(b.b, (v.line,), f"{v.name} {a.name}→{b.name}→{c.name}{'→' + d.name if k else ''} 同向连跳，合起来是{g + 1}度")


@rule("quarter_leap_up_strong", "短音从强位向上跳", "counterpoint", "建议",
      "半拍长的音列里，落在拍头的音向上跳进到下一个短音（高音应当在拍头）",
      exceptions="Fux 一派不禁；两音不同句", fix="改成下跳，或把上跳移到弱位", source=f"{JEP}（高音律）",
      bad=dict(key="C", a="1 3 2 3 | 4 5 4 3", t="1 - - - | 2 - 1 -"), good=dict(key="C", a="3 1 2 3 | 4 5 4 3", t="1 - - - | 2 - 1 -"))
@strict
def _(w):
    V = view(w)
    for v in V.real:
        for a in v.ns:
            b = a.n; h = _tactus(w, a.b) / 2
            if b is None or abs(a.dur - h) > 1e-6 or b.dur > h + 1e-6 or b.d - a.d < 2: continue
            if abs(w.pos(a.b) / (2 * h) - round(w.pos(a.b) / (2 * h))) < 1e-6: yield Hit(a.b, (v.line,), f"{v.name} {_mv(a, b)}：拍头的短音向上跳")


@rule("chromatic_step_strict", "变音紧接本位音", "counterpoint", "必须",
      "同一声部相邻两音同名而升降不同（如 C–C#）", exceptions="乐句之间；十七世纪以后的半音主题属 classical",
      fix="两音之间隔一个别的音级，或只用其中一个", source=f"{JEP}；Stevens 对位讲义 6.2",
      bad=dict(key="D dorian", a="5 7 #7 1'", t="1 - 2 1"), good=dict(key="D dorian", a="5 6 #7 1'", t="1 - 2 1"))
@strict
def _(w):
    V = view(w)
    for v in V.real:
        for a in v.ns:
            if a.n is not None and a.n.d == a.d and a.n.m != a.m and not V.cut(a, a.n): yield Hit(a.n.b, (v.line,), f"{v.name} {_mv(a, a.n)}：同一音级直接变半音")


@rule("ficta_cadence", "调式终止缺导音", "counterpoint", "必须",
      "二部写作的最后终止里，一部由上二度下行、另一部由下方大二度上行到终音，下方那个音没有升成导音",
      exceptions="弗里几亚（上二度已是半音）；单声圣咏",
      fix="把倒数第二个音升半音（如多利亚写 #7）", source=f"{JEP}；Stevens 对位讲义 6.2 第 11 条",
      bad=dict(key="D dorian", a="1' - 7 - | 1' - - -", t="1 - 2 - | 1 - - -"), good=[dict(key="D dorian", a="1' - #7 - | 1' - - -", t="1 - 2 - | 1 - - -"), dict(key="E phrygian", a="1' - 7 - | 1' - - -", t="1 - 2 - | 1 - - -")])
@strict
def _(w):
    V = view(w)
    if len(V.real) != 2: return                    # 声部多时导音可能在别处，或收束本不靠导音
    last = max(v.ns[-1].e for v in V.real); end = [v.ns[-1] for v in V.real if v.ns[-1].e >= last - 1e-6]
    up = [n for n in end if n.p is not None and n.d - n.p.d == 1 and n.m - n.p.m == 2]
    dn = [n for n in end if n.p is not None and n.d - n.p.d == -1 and n.p.m - n.m == 2]
    for a in up:
        for b in dn:
            if (a.d - b.d) % 7 == 0 and abs(a.b - b.b) < 1e-6: yield Hit(a.b, (a.v.line, b.v.line), f"{a.v.name} {_mv(a.p, a)} 与 {b.v.name} {_mv(b.p, b)} 收束：{a.p.name} 要升半音成导音"); return


def _adj(V):
    """按平均音高从高到低相邻的声部对"""
    vs = sorted(V.real, key=lambda v: -v.mean); return list(zip(vs, vs[1:]))


@rule("voice_crossing", "声部交叉", "classical counterpoint", "应当",
      "相邻两声部里较高的一部长时间唱到较低一部的下面（一次超过两拍），听的人会跟错线",
      exceptions="两部音区本来重合（平均音高相差不到四度）；两拍以内、级进进出的交叉；乐器之间整小节以上的换位（大提琴在上面唱、中提琴在下面托），同一种乐器互相穿插，内声部之间；五声部以上；模仿进入",
      fix="两声部在这几个音上互换，或移开八度", source=f"{ALDW}；{STE}",
      bad=dict(key="C", a="3 4 2 1 | 3' 2' 1' -", t="1 6 5 3 | 1, 7,, 1, -"), good=G1)
def _(w):
    V = view(w)
    if len(V.real) > 4: return
    for x, y in _adj(V):
        for p, q, up in ((x, y, False), (y, x, True)) if len(V.real) >= 3 and not _strict(w) and x.mean > y.mean and _vocal(x) and _vocal(y) else ():       # 人声：单独一个音跳过另一部又跳回来
            for n in p.ns:
                m = q.at(n.b)
                if m is None or n.dur < _beat(w, n.b) - 1e-6 or w.strength(n.b) > 2 or (n.m - m.m if up else m.m - n.m) < 1: continue
                far = lambda z: z is not None and ((n.m - z.m) if up else (z.m - n.m)) >= 7
                if far(n.p) and (n.n is None or far(n.n)) or n.p is None and far(n.n) or far(n.n) and V.cut(n.p, n): yield Hit(n.b, (p.line, q.line), f"{p.name} 的 {n.name} 突然跳到 {q.name} 的 {m.name} {'上' if up else '下'}面，又跳回来")
        if x.mean - y.mean < 5: continue
        a = None
        for (_, _), (n, m), t in V.moves(x, y) + [((0, 0), (None, None), None)]:
            if n is not None and n.m < m.m and (a is None or t <= e + 1e-3): a = a or (t, n, m); e = min(n.e, m.e); continue
            if a and e - a[0] > 2 * _beat(w, a[0]) + 1e-6 and not (_band(x, y) and (e - a[0] > w.meter_at(a[0]).bar - 1e-3 or getattr(x.line.inst, 'name', 0) == getattr(y.line.inst, 'name', 1) or x.line is not w.melody and y.line.role != 'bass')): yield Hit(a[0], (x.line, y.line), f"{x.name} 的 {a[1].name} 落到 {y.name} 的 {a[2].name} 下面，持续 {e - a[0]:g} 拍")
            a = None


@rule("voice_overlap", "声部超越", "counterpoint", "应当",
      "二部写作里，低声部跳到高声部刚才那个音之上（或高声部跳到低声部刚才的音之下），线条混成一条",
      exceptions="三部以上；级进；乐句之间", fix="两部反向，或改用级进", source=f"{ALDW}；{STE}",
      bad=dict(key="C", a="3 1' 7 1'", t="1 5 5 1"), good=G1)
@strict
def _(w):
    V = view(w)
    if len(V.real) != 2: return
    x, y = sorted(V.real, key=lambda v: -v.mean)
    if x.mean - y.mean < 5: return
    for a0, a1, b0, b1, t, same in _chg(V, x, y):
        if a0.m <= b0.m: continue
        if b1.m > a0.m and b1.m - b0.m > 2: yield Hit(t, (y.line, x.line), f"{y.name} {_mv(b0, b1)} 越过了 {x.name} 刚唱的 {a0.name}")
        elif a1.m < b0.m and a0.m - a1.m > 2: yield Hit(t, (x.line, y.line), f"{x.name} {_mv(a0, a1)} 掉到 {y.name} 刚唱的 {b0.name} 之下")


@rule("voice_spacing", "上声部间距过大", "classical counterpoint", "应当",
      "三、四部写作里，除最低声部外相邻两声部相距超过八度（严格对位放宽到十度），持续两拍以上；二部（下面那部不是低音时）相距超过两个八度",
      exceptions="低音与它上面一部不限；另有和弦、铺底轨填着中间；带器乐独奏、键盘织体；乐句末尾散开",
      fix="把其中一部移八度", source=f"{ALDW}；{STE}",
      bad=dict(key="C", s="1' 7 1' -", a="1 2 1 -", t="1 7, 1 -", b="1, 5,, 1, -"), good=dict(key="C", s="1 7, 1 -", a="5 5 5 -", t="3 2 3 -", b="1, 5,, 1, -"))
def _(w):
    V = view(w); n = len(V.real)
    if n not in (2, 3, 4) or any(not l.drums and l.role not in LEAD for l in w.lines): return          # 有和弦、铺底填着中间就不查
    ps = _adj(V)
    for x, y in ([p for p in ps if p[1].line.role != 'bass'] if n == 2 else ps[:-1]):               # 二部里下面那条是低音时，两条只是外框
        if not all(_vocal(v) or v.line.inst is None for v in (x, y)): continue
        a = None
        for (_, _), (p, q), t in V.moves(x, y) + [((0, 0), (None, None), None)]:
            if p is not None and p.m - q.m > (24 if n == 2 else 16 if _strict(w) else 12): a = a or (t, p, q); e = min(p.e, q.e); continue
            if a and e - a[0] > 2 * _beat(w, a[0]) + 1e-6: yield Hit(a[0], (x.line, y.line), f"{x.name} {a[1].name} 与 {y.name} {a[2].name} 相距 {a[1].m - a[2].m:g} 半音，中间空了一大块")
            a = None


@rule("all_same_direction", "全部声部同向跳", "classical counterpoint", "应当",
      "三部以上，所有声部同时换音且全朝一个方向，其中三部以上是跳进：声部独立性在这一刻消失",
      exceptions="同一和弦换位；乐句之间；平行六和弦（全是级进）；正格终止里全体下行（巴赫常见：导音下行三度）", fix="让低音或某个上声部反向", source=ALDW,
      bad=dict(key="C", s="1 4 3 -", a="5 1' 1' -", t="3 6 5 -", b="1, 4, 1, -"), good=[dict(key="C", s="1 1 7, -", a="5 6 5 -", t="3 4 2 -", b="1, 4,, 5,, -"), dict(key="C", s="1' 2' 3' 4'", a="5 6 7 1'", b="3 4 5 6")])
def _(w):
    V = view(w); prev = None
    for t, S in zip(V.T, V.S):
        ns = [n for v, n in zip(V.vs, S) if v in V.rs]
        if len(V.real) >= 3 and all(n is not None and abs(n.b - t) < 1e-6 and n.p is not None for n in ns) and not (any(n.v.line.inst is not None and not _vocal(n.v) for n in ns) and (w.chord_at(t) is None or min(min(n.dur, n.p.dur) for n in ns) < _beat(w, t) - 1e-6)):
            d = [n.m - n.p.m for n in ns]
            if (min(d) > 0 or max(d) < 0) and sum(abs(x) > 2 for x in d) >= 3 and not any(V.cut(n.p, n) for n in ns) and not _same_chord(V, max(n.p.b for n in ns), t):
                yield Hit(t, tuple(n.v.line for n in ns), f"{len(ns)} 个声部一起{'上' if d[0] > 0 else '下'}行：" + "，".join(_mv(n.p, n) for n in ns))


@rule("both_leap_similar", "两声部同向齐跳", "counterpoint", "应当",
      "二部写作里两部朝同一方向一起跳进，且不止一次", exceptions="同一和弦内换位；全曲只有一次", fix="一部改成级进或反向", source=STE,
      bad=dict(key="C", a="3 6 5 2' | 1' - 7 1'", t="1 4 3 5 | 6 - 5 1"), good=G1)
@strict
def _(w):
    V = view(w)
    if len(V.real) != 2: return
    x, y = V.real; hs = []
    for a0, a1, b0, b1, t, same in _chg(V, x, y):
        if same and min(abs(a1.m - a0.m), abs(b1.m - b0.m)) >= 3 and a1.b == b1.b and not _same_chord(V, max(a0.b, b0.b), t): hs.append(Hit(t, (x.line, y.line), f"{x.name} {_mv(a0, a1)} 与 {y.name} {_mv(b0, b1)} 一起跳"))
    if len(hs) > 1: yield from hs


@rule("same_imperfect_run", "三度或六度连得太长", "counterpoint", "应当",
      "二部写作里同一种三度（或六度）平行连续五个以上，第二声部成了影子",
      exceptions="有意的平行三六度二重唱、fauxbourdon（声明）；三部以上", fix="第三个之后换成反向进行", source=STE,
      bad=dict(key="C", a="3 4 5 6 | 7 6 5 -", t="1 2 3 4 | 5 4 3 -"), good=G1)
@strict
def _(w):
    V = view(w)
    if len(V.real) != 2: return
    x, y = sorted(V.real, key=lambda v: -v.mean); run, st = 1, None
    for (a0, b0), (a1, b1), t in V.moves(x, y) + [((x.ns[0], x.ns[0]), (x.ns[0], x.ns[0]), None)]:
        g0, g1 = (a0.d - b0.d) % 7, (a1.d - b1.d) % 7
        if t is not None and g0 == g1 and g1 in (2, 5) and a0 is not a1 and b0 is not b1 and (a1.m - a0.m) * (b1.m - b0.m) > 0: run += 1; st = st if st is not None else max(a0.b, b0.b); continue
        if run >= 5: yield Hit(st, (x.line, y.line), f"{x.name} 与 {y.name} 连续 {run} 个平行{'三' if g0 == 2 else '六'}度")
        run, st = 1, None


@rule("successive_perfects", "完全协和接连不断", "counterpoint", "应当",
      "二部写作里接连三个以上不同的纯五、纯八度或同度", exceptions="开头与终止；有意的空五度古风", fix="中间插三、六度", source=FUX,
      bad=dict(key="C", a="3 5 5 1' | 7 5 3 -", t="1 1 5, 1 | 5, 5, 1 -"), good=G1)
@strict
def _(w):
    V = view(w)
    if len(V.real) != 2: return
    x, y = sorted(V.real, key=lambda v: -v.mean); run = []
    for t in V.T:
        p, q = x.at(t), y.at(t)
        if p is None or q is None or kind(q, p) not in ('5', '8'): run = []; continue
        if abs(p.b - t) < 1e-6 and abs(q.b - t) < 1e-6: run.append((p, q))
        if len(run) == 3 and max(p.e, q.e) < w.end - 1e-6: yield Hit(run[0][0].b, (x.line, y.line), "接连三个完全协和：" + "、".join(f"{p.name}/{q.name}" for p, q in run))


def _tendency(w, t):
    """t 处是 N6–V、iv/3–增六或增六–V 这类变化和弦的标准进行：两个变化音各有去向，不算对斜"""
    h, y = at(w, t - 1e-3), at(w, t)
    if h is None or y is None or h is y: return False
    return h.kind in ('N', 'aug6') or y.kind == 'aug6' or h.sure and h.q == 'maj' and h.pos == 3 and (y.root - h.root) % 12 == 6 and y.q in ('maj', 'dom7')


@rule("cross_relation", "对斜", "classical counterpoint", "应当",
      "同一音级的本位与变化形在相邻两个和声里由不同声部唱出（如高声部 E、低声部接 Eb），且没有哪一部自己走这个半音",
      exceptions="其中一个是弱位短外音；乐句之间；N6–V、iv/3–增六等变化和弦的标准进行；中间隔开一拍以上",
      fix="让原来唱本位音的那个声部唱变化音", source=f"{ALDW}；{KEN}",
      bad=dict(key="C", s="3 - 1 -", t="1 - b3 -"), good=[dict(key="C", s="3 - b3 -", t="1 - 1 -"), dict(key="C minor", chords="N6 | V", s="Db5 | B4", a="F4 | D4", t="Ab3 | G3", b="F2 | G2")])
def _(w):
    V = view(w)
    for i, t in enumerate(V.T):
        if not i: continue
        new = [n for v, n in zip(V.vs, V.S[i]) if n and v in V.rs and abs(n.b - t) < 1e-6 and n.p is not None]
        old = [n for v, n in zip(V.vs, V.S[i - 1]) if n and v in V.rs]
        for n in new:
            for o in old:
                if o.v is n.v or (o.d - n.d) % 7 or abs(o.e - t) > 1e-6 or not round(o.m - n.m) % 12 or w.chord_at(t) is None and _band(o.v, n.v): continue
                if any(c is not None and (c.d - n.d) % 7 == 0 and round(c.m - n.m) % 12 for c in (n.p, n.v.at(o.b))): continue       # 本声部自己走了半音
                if o.n is not None and (o.n.d - o.d) == 0 or min(o.dur, n.dur) < _beat(w, t) - 1e-6 or w.strength(t) > 2: continue
                if V.cut(n.p, n) or o.n is not None and V.cut(o, o.n) or _tendency(w, t): continue
                yield Hit(t, (o.v.line, n.v.line), f"{o.v.name} 刚唱 {o.name}，{n.v.name} 接着唱 {n.name}")


def _whole(V, v): return all(abs(n.b - V.w.bars[V.w.bar_of(n.b)]) < 1e-6 and abs(n.dur - V.w.meter_at(n.b).bar) < 1e-6 for n in v.ns[:-1])


def _cantus(V):
    """分类习作：有一条全是等长长音（一小节一个）的定旋律时返回它，否则 None"""
    if not 2 <= len(V.real) <= 4: return None
    for v in V.real:
        if len(v.ns) >= 5 and _whole(V, v): return v
    return None


CF = "1 - - - | 2 - - - | 3 - - - | 2 - - - | 1 - - -"
@rule("species_open", "习作开头不是完全协和", "counterpoint", "应当",
      "有定旋律的习作，第一个同响处不是同度、八度或五度；对位在下方时五度也不行", exceptions="十八世纪风格可用三度；自由写作不查",
      fix="开头改成 1、5 或 8", source=FUX, bad=dict(key="C", a="3 - - - | 4 - - - | 5 - - - | 7 - - - | 1' - - -", t=CF), good=dict(key="C", a="5 - - - | 4 - - - | 5 - - - | 7 - - - | 1' - - -", t=CF))
@strict
def _(w):
    V = view(w); c = _cantus(V)
    if c is None or len(V.real) != 2: return
    x = next(v for v in V.real if v is not c); a = x.ns[0]; b = c.at(a.b)
    if b is None: return
    k = kind(*sorted((a, b), key=lambda n: n.m))
    if k is None or k == '5' and a.m < b.m and not _whole(V, x): yield Hit(a.b, (x.line, c.line), f"{x.name} 以 {a.name} 对定旋律 {b.name} 开头，应为{'同度、八度' if a.m < b.m else '同度、五度或八度'}")


@rule("species_close", "习作结尾不是 6–8 或 3–1", "counterpoint", "必须",
      "有定旋律的二部习作，最后没有由 2→1 与 7→1（升成导音）反向收到同度或八度", exceptions="弗里几亚的 b2→1 与 7→1；三四部低音可走 5→1；自由写作不查",
      fix="倒数第二处写成 2 与导音 7", source=f"{FUX}；{STE}", bad=dict(key="C", a="5 - - - | 4 - - - | 5 - - - | 4 - - - | 5 - - -", t=CF), good=dict(key="C", a="5 - - - | 4 - - - | 5 - - - | 7 - - - | 1' - - -", t=CF))
@strict
def _(w):
    V = view(w); c = _cantus(V)
    if c is None or len(V.real) != 2: return
    a, b = (v.ns[-1] for v in V.real)
    if kind(*sorted((a, b), key=lambda n: n.m)) == '8' and a.p and b.p:
        d = sorted((n.d - n.p.d, round(n.m - n.p.m)) for n in (a, b))
        if [x[0] for x in d] == [-1, 1] and (d[1][1] == 1) != (d[0][1] == -1): return
    yield Hit(max(a.b, b.b), (a.v.line, b.v.line), f"最后是 {a.p and a.p.name}→{a.name} 对 {b.p and b.p.name}→{b.name}，不是导音上行对上二度下行")


@rule("species_unison", "习作中间出现同度", "counterpoint", "应当",
      "有定旋律的二部习作，除首尾外小节头两部同高", exceptions="弱拍；首尾；三部以上", fix="换成三、六、八度", source=f"{FUX}；{STE}",
      bad=dict(key="C", a="5 - - - | 2 - - - | 5 - - - | 7 - - - | 1' - - -", t=CF), good=dict(key="C", a="5 - - - | 4 - - - | 5 - - - | 7 - - - | 1' - - -", t=CF))
@strict
def _(w):
    V = view(w); c = _cantus(V)
    if c is None or len(V.real) != 2: return
    x = next(v for v in V.real if v is not c)
    for b in c.ns[1:-1]:
        a = x.at(b.b)
        if a is not None and a.m == b.m: yield Hit(b.b, (x.line, c.line), f"{x.name} 与定旋律在小节头同在 {a.name}，两部合成一个音")


@rule("species_repeat", "习作里同音重复", "counterpoint", "应当",
      "有定旋律的习作，对位声部同一个音重新唱一遍（一对一里 Fux 自己也用两次，三次起算多；同一个音连唱三遍不行）", exceptions="连成延留；五类的先现音；歌词同音", fix="改成邻音，或用 ~ 连成延留", source=f"{STE}；Puget Sound MT21C",
      bad=dict(key="C", a="5 - 3 - | 4 - 4 - | 5 - 3 - | 4 - 7 - | 1' - - -", t=CF), good=dict(key="C", a="5 - 3 - | 4 - 6 - | 5 - 3 - | 4 - 7 - | 1' - - -", t=CF))
@strict
def _(w):
    V = view(w); c = _cantus(V)
    if c is None: return
    for v in V.real:
        if v is c and not all(_whole(V, u) for u in V.real): continue          # 一对一时分不出哪条是定旋律，都看
        hs = [a for a in v.ns if a.n is not None and a.n.m == a.m and a.n.dur > _tactus(w, a.b) / 2 - 1e-6]
        one = all(n.dur >= w.meter_at(n.b).bar - 1e-6 for n in v.ns)
        if len(hs) > (2 if one else 0) or any(a.n in hs for a in hs):
            for a in hs: yield Hit(a.n.b, (v.line,), f"{v.name} 的 {a.name} 又唱一遍")


@rule("species_climax", "习作最高点重复", "counterpoint", "建议",
      "有定旋律的习作，对位线的最高音出现两次以上且不相邻", exceptions="长于十六小节的可每段各有一个", fix="把次要那次降二度", source=STE,
      bad=dict(key="C", a="5 - - - | 1' - - - | 5 - - - | 7 - - - | 1' - - - | 7 - - - | 1' - - -", t="1 - - - | 3 - - - | 1 - - - | 5 - - - | 6 - - - | 2 - - - | 1 - - -"), good=dict(key="C", a="5 - - - | 4 - - - | 5 - - - | 7 - - - | 1' - - -", t=CF))
@strict
def _(w):
    V = view(w); c = _cantus(V)
    if c is None: return
    for v in V.real:
        if v is c and not all(_whole(V, u) for u in V.real) or len(w.bars) > 16: continue
        top = max(n.m for n in v.ns); at = [n for n in v.ns if n.m == top and not (n.p is not None and n.p.m == top)]
        if len(at) > 1: yield Hit(at[1].b, (v.line,), f"{v.name} 的最高音 {at[0].name} 出现 {len(at)} 次")


@rule("lockstep", "两部总是同起同落", "counterpoint", "建议",
      "自由二部写作里，连续四小节以上起音九成相同且六成以上同向", exceptions="一对一习作；圣咏式织体；二重唱平行三六度", fix="一部走长音时另一部动", source=KEN,
      bad=dict(key="C", a="5 [4 3] 4 5 | 6 [5 4] 5 3 | 4 [3 2] 3 4 | 5 [4 3] 2 1", t="3 [2 1] 2 3 | 4 [3 2] 3 1 | 2 [1 7,] 1 2 | 3 [2 1] 7, 1"), good=dict(key="C", a="1' - 7 [6 5] | 6 - 7 1' | 2' - 1' 7 | 1' - - -", t="1 [2 3] 5 - | 4 [3 4] 5 - | 7, [1 2] 3 5 | 1 - - -"))
@strict
def _(w):
    V = view(w)
    if len(V.real) != 2 or len({round(n.dur, 3) for v in V.real for n in v.ns}) < 2: return
    x, y = V.real; B = w.bars + [w.end]
    for i in range(0, len(w.bars) - 3, 4):
        a, b = B[i], B[i + 4]; p = {round(n.b, 3) for n in x.ns if a <= n.b < b}; q = {round(n.b, 3) for n in y.ns if a <= n.b < b}
        if len(p | q) < 12 or len(p & q) < .9 * len(p | q): continue
        mv = [s for *_, t, s in _chg(V, x, y) if a <= t < b]
        if mv and sum(mv) >= .6 * len(mv): yield Hit(a, (x.line, y.line), f"{x.name} 与 {y.name} 四小节里 {len(p & q)}/{len(p | q)} 个起音相同，{sum(mv)}/{len(mv)} 次同向"); return


# ———————————————————————————————— 主张 ————————————————————————————————

def _part(w, name, a=None, b=None):
    """轨名 → 声部。整轨别处有双音不要紧，[a, b) 拍里是单音就行；认不出、这里有双音都报错说明"""
    V = view(w); hit = [v for v in V.all if v.name == name] or [v for v in V.all if v.line.of == name]
    if len(hit) == 1: return hit[0]
    l = thread(w, name, a, b); return next((v for v in V.all if v.line is l), None) or Vo(l)


def _in(v, a, b): return [n for n in v.ns if a - 1e-6 <= n.b < b - 1e-6]
def _dn(d): return "CDEFGAB"[int(d) % 7] + str(int(d) // 7)


@claim("canon", "卡农：后声部隔 lag 小节逐音跟着先声部，音高按 up 级移位（可倒影、逆行、增值、减值）",
       bad=[dict(key="C", s="1 - 2 3 | 3 - 4 5 | 5 - - -", a=". | 1 - 2 1 | 3 - 4 5", claims=[("canon", "*", "s", "a", 1)]),
            dict(key="C", s="1 2 3 1 | 3 4 5 -", a="3 4 5 - | 1 2 3 1", claims=[("canon", "*", "s", "a", 1)])],
       good=[dict(key="C", s="1 - 2 3 | 3 - 4 5 | 5 - - -", a=". | 1 - 2 3 | 3 - 4 5", claims=[("canon", "*", "s", "a", 1)]),
             dict(key="C", s="1 2 3 5 | 4 3 2 - | 1 - - -", a=". | 5 4 3 1 | 2 3 4 -", claims=[("canon", "*", "s", "a", 1, dict(form="inv"))]),
             dict(key="C", s="1 - 1 - | 1 - 2 3 | 3 - 4 5 | 5 - - -", a="3 - 2 - | 3 - . . | 1 - 2 3 | 3 - 4 5", claims=[("canon", "A:2-4", "s", "a", 1)]), dict(key="C", s="3 5 4 -", a="3 1 2 -", claims=[("canon", "*", "s", "a", 0, dict(form="inv"))])],
       leader=(REQ, None, "先声部轨名"), follower=(REQ, None, "后声部轨名；几个就用空格隔开，每个再晚一个 lag"), lag=(REQ, None, "滞后几小节，可写 .5；0 = 同时开始（镜像，配 form=inv）"),
       up=(None, None, "后声部高几级：4 上五度，3 上四度，-3 下四度；不写 = 同度或八度"), form=("same", ("same", "inv", "rev", "revinv", "aug", "dim"), "same 原形 inv 倒影 rev 逆行 revinv 逆行倒影 aug 增值一倍 dim 减值一半"),
       exact=(False, (True, False), "True 时连半音也要一样（真卡农）"), free=(0, None, "末尾自由收束的小节数"))
def _(w, a, b, p):
    L = _part(w, p['leader'], a, b); src = _in(L, a, b); bar = w.meter_at(a).bar; stop = b - p['free'] * bar; k = dict(aug=2, dim=.5).get(p['form'], 1)
    flip = p['form'] in ('inv', 'revinv'); back = p['form'] in ('rev', 'revinv')
    few = 3 if not p['lag'] and flip else 4                                                    # 同时开始的镜像，三个音就听得出来
    if len(src) < few: yield Hit(a, (L.line,), f"{L.name} 在这一段只有 {len(src)} 个音，够不成卡农"); return
    for i, name in enumerate(str(p['follower']).split(), 1):
        F = _part(w, name, a, b); t0 = a + p['lag'] * bar * i; fol = _in(F, a, b)
        early = [n for n in fol if n.b < t0 - 1e-6]; was = max((n.e for n in F.ns if n.b < a - 1e-6), default=None)
        if early and (was is not None and a - was < bar + 1e-6 or early[0].b < a + 1e-6 < t0 and len(early) == 1 and a > 1e-6) and early[-1].e <= t0 + 1e-6 and len(early) <= max(2, len([n for n in src if n.b < a + p['lag'] * bar * i - 1e-6])): early = []          # 曲子中间：先把上一句的末尾唱完再进来
        if early and not (w.song is not None and getattr(w.song, 'loop', False)): yield Hit(early[0].b, (F.line,), f"{F.name} 应在第 {p['lag'] * i:g} 小节后才进来，{early[0]!r} 却已在响（.off/.shift 会把尾巴绕回开头，改用 .delay(n)，它在前面补休止）"); continue
        want = sorted(((t0 + (b - n.e if back else (n.b - a) * k), n.dur * k, n) for n in src), key=lambda x: x[0]); want = [x for x in want if x[0] < stop - 1e-6]
        fol = [n for n in fol if t0 - 1e-6 <= n.b < stop - 1e-6]
        if len(want) < few or not fol: yield Hit(t0, (L.line, F.line), f"{F.name} 只跟得到 {len(want) if fol else 0} 个音，够不成卡农：加长这一段或减小 lag"); continue
        s0, f0 = want[0][2], F.at(want[0][0])
        if f0 is None: yield Hit(want[0][0], (F.line,), f"{F.name} 该进来时是休止"); continue
        u = f0.d + s0.d if flip else f0.d - s0.d; um = f0.m + s0.m if flip else f0.m - s0.m
        if not flip and (p['up'] is None and u % 7 or p['up'] is not None and u != p['up']): yield Hit(f0.b, (F.line,), f"{F.name} 以 {f0.name} 进来，比 {L.name} 的 {s0.name} 高 {u} 级，声明的是 {'同度或八度' if p['up'] is None else p['up']}"); continue
        n_bad = 0; onset = {round(n.b, 4): n for n in fol}
        for j, (t, d, n) in enumerate(want):
            f = onset.pop(round(t, 4), None); exp = u - n.d if flip else u + n.d
            if f is None: msg = f"{F.name} 这里该起 {_dn(exp)}（跟 {n!r}），没有起音"
            elif f.d != exp or p['exact'] and abs((um - n.m if flip else um + n.m) - f.m) > .01: msg = f"{F.name} 是 {f.name}，照 {n!r} 应为 {_dn(exp)}{'（半音也要相同）' if f.d == exp else ''}"
            elif abs(f.dur - d) > 1e-3 and j < len(want) - 1 and f.e < stop - 1e-6: msg = f"{F.name} 的 {f.name} 时值 {f.dur:g} 拍，应为 {d:g} 拍"
            else: continue
            n_bad += 1; yield Hit(t, (L.line, F.line), msg)
            if n_bad >= 3: break
        if n_bad == 0 and onset: x = min(onset.values(), key=lambda n: n.b); yield Hit(x.b, (F.line,), f"{F.name} 多出 {x.name}，先声部对应处没有这个起音")


@rule("canon_forestalled", "卡农的答句被别的声部抢先说了", "classical counterpoint romantic atonal film minimal", "建议", "声明了卡农，后声部进来之前的一个间隔之内，别的轨已经在同样的音高上按同样的次序奏过它开头的三个音：答句进来时听不出是新的一句",
      fix="让那一轨等答句进来以后再加倍，或换个八度，或换成别的音型", source="Kennan；Gauldin：答句的进入要听得清", exceptions="那一轨自己是声明过的卡农声部；和答句同时起音的加倍；只反复一个音的固定音型",
      bad=dict(key="C", form="A:4", s="1' - 2' 3' | 3' - 4' 5' | 5' - - - | 5' - - -", a=". | 1 - 2 3 | 3 - 4 5 | 5 - - -", p=(". [1 2] 3 - | . . . . | . . . . | . . . .", dict(role="counter", at="C4")), claims=[("canon", "A", "s", "a", 1)]),
      good=dict(key="C", form="A:4", s="1' - 2' 3' | 3' - 4' 5' | 5' - - - | 5' - - -", a=". | 1 - 2 3 | 3 - 4 5 | 5 - - -", p=(". . . . | 1 - 2 3 | 3 - 4 5 | . . . .", dict(role="counter", at="C4")), claims=[("canon", "A", "s", "a", 1)]))
def _(w):
    for _, _, b0, b1, args, kw in claimed(w, 'canon'):
        p = CLAIMS['canon'].bind(args, kw); own = {str(p['leader']), *str(p['follower']).split()}
        a, b = w.song.barb[b0], w.song.barb[b1]; lag = p['lag'] * w.meter_at(a).bar
        for i, name in enumerate(str(p['follower']).split(), 1):
            t0 = a + lag * i; head = [n for n in _in(_part(w, name, a, b), a, b) if n.b >= t0 - 1e-6][:3]
            if lag <= 0 or len(head) < 3 or len({n.m for n in head}) < 2: continue
            for l in w.lines:
                if l.drums or (l.of or l.name) in own or l.name in own: continue
                ns = [n for n in l.notes if t0 - lag - 1e-6 <= n.beat < head[0].b - .05]
                j = next((j for j in range(len(ns)) if len(q := l.notes[ns[j].i:ns[j].i + 3]) == 3 and all(abs(x.midi - y.m) < .3 for x, y in zip(q, head))), None)
                if j is not None: yield Hit(ns[j].beat, (l, head[0].v.line), f"{l} 在这里就奏了 {' '.join(n.name for n in head)}，{name} 要到 {w.where(head[0].b)}才以同样的音高进来：答句被提前说破"); break


def _treated(w, t, x, y):
    """换位后成不协和的一处：经过、邻音或下行解决的延留就算处理过"""
    for n in (x, y):
        if abs(n.b - t) < 1e-6:
            if w.strength(t) >= 2 and _step(n.p, n) and _step(n, n.n): return True
            if w.strength(t) >= 3 and n.n is not None and (_step(n, n.n) or _step(n.p, n)): return True
        elif _resolve(n, _tactus(w, t)) is not None: return True
    return False


@claim("invertible", "可逆对位：这几条线上下换位后仍然成立。at=8 五度变四度；at=10 平行三、六度变平行八、五度；at=12 六度变七度",
       bad=[dict(key="C", a="5 - 3 - | 5 - - -", t="1 - 1 - | 1 - - -", claims=[("invertible", "*", "a t")]), dict(key="C", a="3 4 5 -", t="1 2 3 -", claims=[("invertible", "*", "a t", 10)]), dict(key="C", a="1' - 7 - | 1' - - -", t="3 - 2 - | 1 - - -", claims=[("invertible", "*", "a t", 12)])],
       good=[dict(key="C", a="1' - 7 - | 1' - - -", t="3 - 2 - | 1 - - -", claims=[("invertible", "*", "a t")]), dict(key="C", a="3 5 3 -", t="1 7, 1 -", claims=[("invertible", "*", "a t", 10)]), dict(key="C", a="5 - 3 - | 5 - - -", t="1 - 1 - | 1 - - -", claims=[("invertible", "*", "a t", 12)])],
       voices=(REQ, None, "两到四条线的轨名，空格隔开；三条以上两两都查"), at=(8, (8, 10, 12, 15), "换位音程：8 八度 15 两个八度 10 十度 12 十二度"))
def _(w, a, b, p):
    V = view(w); vs = [_part(w, n, a, b) for n in str(p['voices']).split()]; lim = p['at'] - 1
    if len(vs) < 2: yield Hit(a, (), "可逆对位至少要两条线"); return
    for x, y in V.pairs(vs):
        ns = _in(x, a, b), _in(y, a, b)
        if not ns[0] or not ns[1]: yield Hit(a, (x.line, y.line), f"{(x if not ns[0] else y).name} 在这一段没有音"); continue
        if sum(n.m for n in ns[0]) / len(ns[0]) < sum(n.m for n in ns[1]) / len(ns[1]): x, y = y, x
        last = None; far = False
        for t in sorted({round(n.b, 6) for v in (x, y) for n in _in(v, a, b)}):
            p1, q1 = x.at(t), y.at(t)
            if p1 is None or q1 is None: last = None; continue
            g = p1.d - q1.d; who = (x.line, y.line)
            if (g < 0 or g > lim) and not far: far = True; yield Hit(t, who, f"{x.name} {p1.name} 与 {y.name} {q1.name} " + ("已经交叉" if g < 0 else f"相距 {g + 1} 度，超过 {p['at']} 度") + "，换位后上下关系不成立" + ("；可改写 at=15" if p['at'] == 8 and 0 <= g <= 14 else ""))
            if p['at'] in (8, 15) and g % 7 == 4 and round(p1.m - q1.m) % 12 != 6 and not _treated(w, t, p1, q1): yield Hit(t, who, f"{p1.name}/{q1.name} 是五度，换位后变成对低音的四度；换成三、六、八度，或让它级进经过")
            if p['at'] == 12 and g % 7 == 5 and not _treated(w, t, p1, q1): yield Hit(t, who, f"{p1.name}/{q1.name} 是六度，十二度换位后变七度；换成三、五、八、十度，或让它级进经过")
            if last and p1 is not last[0] and q1 is not last[1] and (p1.m - last[0].m) * (q1.m - last[1].m) > 0 and last[2] % 7 == g % 7:
                if p['at'] == 10 and g % 7 in (2, 5): yield Hit(t, who, f"平行{'三' if g % 7 == 2 else '六'}度，十度换位后成平行{'八' if g % 7 == 2 else '五'}度；只能反向或斜向")
                if p['at'] in (8, 15) and g % 7 == 3: yield Hit(t, who, "平行四度，换位后成平行五度")
            last = (p1, q1, g)


def _head_at(v, i, head, tol):
    """v 从第 i 个音起是否与 head 同节奏、同轮廓：→ 不合的音程数（节奏不合返回 None）"""
    ns = v.ns[i:i + len(head)]
    if len(ns) < len(head): return None
    if any(abs((n.b - ns[0].b) - (h.b - head[0].b)) > 1e-3 for n, h in zip(ns, head)): return None
    df = [abs((ns[j + 1].d - ns[j].d) - (head[j + 1].d - head[j].d)) for j in range(len(head) - 1)]
    return None if any(x > tol for x in df) else sum(x > 0 for x in df)


@claim("imitation", "模仿：各声部先后以同一个开头进来（节奏相同、轮廓相同；允许守调改动一两处）",
       bad=dict(key="C", s="[1 2 3 4] [2 3 1 2] 5 1' | 1' 7 1' -", a="1 - - - | 5 - 5, -", claims=[("imitation", "*", "s a")]),
       good=dict(key="C", s="[1 2 3 4] [2 3 1 2] 5 1' | 1' 7 1' - | 1 - - -", a=". | [1 2 3 4] [2 3 1 2] 5 - | 1 - - -", claims=[("imitation", "*", "s a")]),
       voices=(REQ, None, "按进入先后写轨名，空格隔开"), notes=(5, None, "至少前几个音相同"), within=(4, None, "相邻两次进入最多隔几小节"))
def _(w, a, b, p):
    vs = [_part(w, n, a, b) for n in str(p['voices']).split()]
    if len(vs) < 2: yield Hit(a, (), "模仿至少要两个声部"); return
    head = _in(vs[0], a, b)[:p['notes']]; t = head[0].b if head else a
    if len(head) < p['notes']: yield Hit(a, (vs[0].line,), f"{vs[0].name} 在这一段不足 {p['notes']} 个音"); return
    for v in vs[1:]:
        ok = [n.b for i, n in enumerate(v.ns) if t + 1e-6 < n.b < b and (d := _head_at(v, i, head, 1)) is not None and d <= 2]
        if not ok: yield Hit(t, (vs[0].line, v.line), f"{v.name} 没有接过 {vs[0].name} 的开头（{' '.join(n.name for n in head)}）：这一段里找不到节奏和轮廓相同的 {p['notes']} 个音"); continue
        if ok[0] - t > p['within'] * w.meter_at(t).bar + 1e-6: yield Hit(ok[0], (v.line,), f"{v.name} 隔了 {(ok[0] - t) / w.meter_at(t).bar:g} 小节才模仿，超过 {p['within']}")
        t = ok[0]


def _entry(subj, ent, key):
    """一次进入与主题逐音对比 → (型, [(序号, 说明)])。型 S 主题  A 答句（上五度，可在两处换成上四度）  B 下属答句"""
    bad, zone = [], []
    for j, (s, e) in enumerate(zip(subj, ent)):
        r = (e.d - s.d) % 7; zone.append(r)
        if j and abs((e.b - ent[-1].b) - (s.b - subj[-1].b)) > 1e-3: bad.append((j, f"{e.name} 的起拍和主题对应处不同"))
    if all(r == 0 for r in zone): t = 'S'
    elif all(r == 3 for r in zone): t = 'B'
    else: t = 'A'
    ok = {'S': (0,), 'B': (3,), 'A': (3, 4)}[t]
    for j, r in enumerate(zone):
        if r not in ok: bad.append((j, f"{ent[j].name} 对主题的 {subj[j].name}：答句只能是上五度的 {_dn(subj[j].d + 4)[:-1]} 或守调改成上四度的 {_dn(subj[j].d + 3)[:-1]}"))
    if t == 'A' and sum(p != q for p, q in zip(zone, zone[1:])) > 2: bad.append((0, "答句在上五度与上四度之间来回换了两次以上，听不出是同一个主题"))
    for j, r in enumerate(zone):
        q = {0: 0, 3: 5, 4: 7}.get(r)
        if q is not None and (df := round(ent[j].m - subj[j].m - q + 6) % 12 - 6):
            lead = round(subj[j].m - key.tonic_pc) % 12 == 11
            if lead and r == 4: bad.append((j, f"{ent[j].name} 对主题的导音 {subj[j].name}：答句在属调里也要用导音，应{'升' if df < 0 else '降'}半音（.up(4) 只在本调里移，真答句用 .semi(7)）"))
    return t, bad, zone


@claim("fugue", "赋格呈示部：各声部依次以主题、答句进入，答句是主题的正当变形；曲子够长时后三分之一要有主调上的主题",
       bad=[dict(key="C minor", s=". | 5 2' 7 5 | 4 3 2 -", a="1 5 3 1 | 4 3 2 - | 3 - 5 -", claims=[("fugue", "*", "a s", 1)]),
            dict(key="C minor", s=". | 5 4 5 #6 | 5 4 3 -", a="1 #7, 1 2 | 3 2 1 - | 3 - 5 -", claims=[("fugue", "*", "a s", 1)]),
            dict(key="C", s=". | 1 2 3 1 | 5 4 3 2", a="1 2 3 1 | 3 4 5 3 | 3 2 1 -", claims=[("fugue", "*", "a s", 1)])],
       good=[dict(key="C minor", s=". | 5 1' 7 5 | 4 3 2 -", a="1 5 3 1 | 4 3 2 - | 3 - 5 -", claims=[("fugue", "*", "a s", 1)]),
             dict(key="C minor", s=". | 5 #4 5 #6 | 5 4 3 -", a="1 #7, 1 2 | 3 2 1 - | 3 - 5 -", claims=[("fugue", "*", "a s", 1)])],
       voices=(REQ, None, "按进入先后写轨名，空格隔开"), subject=(REQ, None, "主题长几小节，可带小数；从第一个声部的首音算起"),
       answer=("auto", ("auto", "real", "tonal", "subdominant"), "real/tonal/subdominant 指明答句种类；auto 按惯例查"), final=(True, (True, False), "是否要求后三分之一有主调进入"))
def _(w, a, b, p):
    vs = [_part(w, n, a, b) for n in str(p['voices']).split()]; key = w.key_at(a)
    if len(vs) < 2: yield Hit(a, (), "赋格至少两个声部"); return
    first = _in(vs[0], a, b)
    if not first: yield Hit(a, (vs[0].line,), f"{vs[0].name} 在这一段没有音"); return
    t0 = first[0].b; L = p['subject'] * w.meter_at(t0).bar; subj = _in(vs[0], t0, t0 + L)
    if len(subj) < 4: yield Hit(t0, (vs[0].line,), f"主题只有 {len(subj)} 个音，太短，立不起来"); return
    deg = lambda n: (n.d - subj_t) % 7 + 1; subj_t = "CDEFGAB".index(key.tonic[0])
    acc = lambda n: round(n.m - key.tonic_pc) % 12
    types, prev, end = ['S'], (vs[0], t0), t0 + L
    for v in vs[1:]:
        ns = _in(v, a, b)
        if not ns: yield Hit(a, (v.line,), f"{v.name} 在呈示部没有进来"); continue
        t = ns[0].b; ent = ns[:len(subj)]
        if t <= prev[1] + 1e-6: yield Hit(t, (prev[0].line, v.line), f"{v.name} 没有晚于 {prev[0].name} 进来；voices 要按进入先后写")
        if len(ent) < len(subj): yield Hit(t, (v.line,), f"{v.name} 进来只有 {len(ent)} 个音，主题有 {len(subj)} 个"); continue
        ty, bad, zone = _entry(subj, ent, key)
        for j, msg in bad[:3]: yield Hit(ent[j].b, (v.line,), f"{v.name} 第 {j + 1} 个音 {msg}")
        if not bad:
            dom = next((j for j in range(min(4, len(subj))) if deg(subj[j]) == 5 and (j == 0 or deg(subj[j - 1]) == 1 or w.strength(subj[j].b) <= 1)), None)     # 开头显著的属音
            if ty == 'A' and p['answer'] == 'auto' and dom is not None and zone[dom] == 4: yield Hit(ent[dom].b, (v.line,), f"主题开头的 5 级 {subj[dom].name} 被照搬成 {ent[dom].name}：惯例是以 1 级应 5 级（守调答句），保住主调；有意用真答句就写 answer='real'")
            if p['answer'] == 'real' and ty == 'A' and not all(z == 4 for z in zone) or p['answer'] == 'tonal' and (ty != 'A' or all(z == 4 for z in zone)) and ty != 'S' or p['answer'] == 'subdominant' and ty == 'A': yield Hit(t, (v.line,), f"声明的是 {p['answer']} 答句，实际是{dict(S='主题原调', A='真答句' if all(z == 4 for z in zone) else '守调答句', B='下属答句')[ty]}")
            if ty != 'S' and deg(subj[-1]) == 5 and any(acc(n) == 6 for n in subj[:-1]) and deg(ent[-1]) != 1: yield Hit(ent[-1].b, (v.line,), f"主题转到了属调，答句应当转回主调，末音要落在 1 级，现在是 {ent[-1].name}：从某个停顿处起改取上四度移位")
        types.append(ty); mid = [n for n in _in(prev[0], t, t + L)]
        if not mid and prev[0].at(t) is None: yield Hit(t, (prev[0].line,), f"{v.name} 进来时 {prev[0].name} 停了：呈示部要越叠越厚，前一声部应接着唱对题")
        prev = (v, t); end = t + L
    s = ''.join('S' if x == 'S' else 'A' for x in types)
    if any(x == y for x, y in zip(s, s[1:])) and s[:4] != 'SAAS': yield Hit(t0, tuple(v.line for v in vs), f"进入次序是 {'、'.join('主题' if c == 'S' else '答句' for c in s)}，主题与答句应当交替（只有 主–答–答–主 是常见例外）")
    if not p['final'] or b - end < 2 * L: return
    head = subj[:max(4, int(len(subj) * .6))]; minor = key.scale.minorish; found = []
    for v in view(w).all:
        for i, n in enumerate(v.ns):
            if end - 1e-6 <= n.b < b and _head_at(v, i, head, 0) == 0: found.append((n.b, v, round(n.m - subj[0].m) % 12))
    for t, v, k in sorted(found, key=lambda x: x[0]):
        if any(u is not v and abs(s - t) < L - 1e-6 for s, u, _ in found): continue                  # 紧接里各部接连从 1、5、2 起唱是同一个和声里的五度链，不是转了调
        if k not in ((0, 7, 5, 3, 8, 10) if minor else (0, 7, 5, 9, 2, 4)): yield Hit(t, (v.line,), f"{v.name} 的中段进入落在离主音 {k} 个半音的调上，超出近关系调")
    slow = any(_scaled(v, i, head) for v in view(w).all for i, n in enumerate(v.ns) if n.b >= b - (b - a) / 3)
    if not slow and not any(t >= b - (b - a) / 3 and k == 0 for t, v, k in found): yield Hit(b - (b - a) / 3, tuple(v.line for v in vs), "后三分之一没有主调上的主题进入，曲子收不回来")


def _scaled(v, i, head):
    """主调上的增值、减值或倒影进入"""
    ns = v.ns[i:i + len(head)]
    if len(ns) < len(head) or (ns[0].d - head[0].d) % 7: return False
    for k in (2, .5, 1):
        if all(abs((n.b - ns[0].b) - k * (h.b - head[0].b)) < 1e-3 for n, h in zip(ns, head)):
            df = [(n.d - ns[0].d, h.d - head[0].d) for n, h in zip(ns, head)]
            if all(x == y for x, y in df) or all(x == -y for x, y in df): return True
    return False


def _entry_at(v, i, head, k=1, sgn=1):
    """v 从第 i 个音起是不是主题的一次进入：起音比例 k，方向 sgn（-1 倒影）；每一步方向都要对，守调改动不超过两处、每处一级 → 改动处数，不是则 None"""
    ns = v.ns[i:i + len(head)]
    if len(ns) < len(head) or any(abs((n.b - ns[0].b) - k * (h.b - head[0].b)) > 1e-3 for n, h in zip(ns, head)): return None
    d = [((q.d - p.d), sgn * (y.d - x.d)) for p, q, x, y in zip(ns, ns[1:], head, head[1:])]
    if any(abs(a - b) > 1 or (a > 0) - (a < 0) != (b > 0) - (b < 0) for a, b in d): return None
    n = sum(a != b for a, b in d); return n if n <= 2 else None


FORMS = dict(same=(1, 1), inv=(1, -1), aug=(2, 1), dim=(.5, 1), auginv=(2, -1), diminv=(.5, -1))


def _thick(V, x, y, t, end, least=6):
    """从 t 起这两部是不是同时起音、同向、一直隔着同样的三度或六度 → 连着几个起音（不足 least 返回 0）"""
    n = 0; g0 = None
    for u in sorted({q.b for v in (x, y) for q in v.ns if t - 1e-6 <= q.b < end - 1e-6}):
        p, q = x.at(u), y.at(u)
        if p is None or q is None or abs(p.b - q.b) > 1e-6: break
        g = abs(p.d - q.d) % 7
        if g not in (2, 5) or g0 not in (None, g): break
        g0 = g; n += 1
    return n if n >= least else 0


def _subject(w):
    """fugue 主张里的主题 → (声部, [音], 几拍)"""
    for k, wh, a, kw in (w.song.claims if w.song is not None else ()):
        if k != 'fugue': continue
        from .core import CLAIMS
        p = CLAIMS['fugue'].bind(a, kw); r = (0, w.song.nbars) if wh == '*' else w.song._bars_where(wh.split()[0])[0]; b0 = w.song.barb[r[0]]; v = _part(w, str(p['voices']).split()[0], b0, w.song.barb[r[1]])
        ns = [n for n in v.ns if n.b >= b0 - 1e-6]
        if ns: L = p['subject'] * w.meter_at(ns[0].b).bar; return v, [n for n in ns if n.b < ns[0].b + L - 1e-6], L
    return None


def chk_voices(t):
    from ..grid import YueError
    for x in str(t).split():
        if ':' in x and x.split(':')[1] not in FORMS: raise YueError(f"主张 stretto：“{x}”的形式只有 {' '.join(FORMS)}")


@claim("stretto", "赋格的紧接：主题还没唱完，另一部已经进来；倒影、增值、减值的进入也在这里核对。按实际的音认（手写的、守调改过的都认），节奏和每一步的方向都要对；跟着另一部平行三、六度走的只是加厚，不算独立进入。只想核对起了名字的动机隔几拍进来，用 entries",
       bad=[dict(key="C minor", s=". . 5 1' | 7 5 4 -", a="1 5 3 1 | 2 - 1 -", claims=[("stretto", "*", "a s", dict(subject="a@A:1", gap=4))]),
            dict(key="C", s="3 4 5 3 | 4 5 6 - | 5 - - -", a="1 2 3 1 | 2 3 4 - | 3 - - -", claims=[("stretto", "*", "a s", dict(subject="a@A:1-2"))]),
            dict(key="C", s=". . 5 6 | 3 5 4 -", a="1 2 5 3 | 4 - 3 -", claims=[("stretto", "*", "a s:inv", dict(subject="a@A:1"))])],
       good=[dict(key="C minor", s=". . 5 1' | 7 5 4 -", a="1 5 3 1 | 2 - 1 -", claims=[("stretto", "*", "a s", dict(subject="a@A:1", gap=2))]),
             dict(key="C", s=". . 5 4 | 1 3 4 -", a="1 2 5 3 | 4 - 3 -", claims=[("stretto", "*", "a s:inv", dict(subject="a@A:1"))]),
             dict(key="C", s=". 1' - 2' | - 5' - 3'", a="1 2 5 3 | 4 - 3 -", claims=[("stretto", "*", "a s:aug", dict(subject="a@A:1"))])],
       voices=(REQ, chk_voices, "按进入先后写轨名，后面可加形式：alto soprano:inv tenor:aug（same 原形 inv 倒影 aug 增值 dim 减值 auginv diminv）"),
       subject=(None, None, "主题在哪：轨名@位置，如 alto@A:1-2；不写就用 fugue 主张里的主题"), notes=(None, None, "核对主题的前几个音；不写就是全部，紧接里常只留主题头"),
       gap=(None, None, "相邻两次进入隔几拍；各次不同就写成 \"4 2 1\""), overlap=(True, (True, False), "False = 不要求叠上，只核对进入的形式"))
def _(w, a, b, p):
    from ..grid import YueError
    if p['subject']:
        v0, _, wh = str(p['subject']).partition('@')
        if not wh: raise YueError(f"主张 stretto：subject 写成 轨名@位置，如 alto@A:1-2，收到“{p['subject']}”")
        i, j = w.song._bars_where(wh)[0][:2]; src = _part(w, v0, w.song.barb[i], w.song.barb[j]); head = _in(src, w.song.barb[i], w.song.barb[j])
        while head and head[-1].n is None and len(head) > 40: head.pop()
        L = w.song.barb[j] - (head[0].b if head else 0)
    else:
        s = _subject(w)
        if s is None: raise YueError("主张 stretto：没有 fugue 主张可取主题，请写 subject=\"轨名@位置\"")
        src, head, L = s
    if p['notes']:
        if len(head) > p['notes']: L = head[p['notes']].b - head[0].b
        head = head[:p['notes']]
    if len(head) < 3: yield Hit(a, (src.line,), f"主题只有 {len(head)} 个音，认不出进入"); return
    V = view(w); t = None; last = None; gaps = [float(x) for x in str(p['gap']).split()] if p['gap'] is not None else []; vs = str(p['voices']).split()
    for k, x in enumerate(vs):
        name, _, form = x.partition(':'); v = _part(w, name, a, b); r, sg = FORMS[form or 'same']
        at_ = [n.b for i, n in enumerate(v.ns) if a - 1e-6 <= n.b < b - 1e-6 and (t is None or n.b >= t - 1e-6) and _entry_at(v, i, head, r, sg) is not None]
        nm_ = dict(same='', inv='的倒影', aug='的增值', dim='的减值', auginv='的增值倒影', diminv='的减值倒影')[form or 'same']
        if not at_: yield Hit(t if t is not None else a, (v.line,), f"{v.name} 在这里没有主题{nm_}进入：找不到节奏和每一步方向都对得上的 {len(head)} 个音（主题 {' '.join(n.name for n in head[:8])}）"); return
        u = at_[0]
        if last is not None:
            g = gaps[min(k - 1, len(gaps) - 1)] if gaps else None
            if g is not None and abs(u - t - g) > 1e-3: yield Hit(u, (v.line,), f"{v.name} 隔 {u - t:g} 拍进来，说好隔 {g:g} 拍")
            if p['overlap'] and u - t >= L * last[1] - 1e-6: yield Hit(u, (last[0].line, v.line), f"{v.name} 进来时 {last[0].name} 的主题已经唱完（主题 {L * last[1]:g} 拍，隔了 {u - t:g} 拍），只是先后进入，不是紧接")
            if (n := _thick(V, last[0], v, u, u + L * max(r, last[1]))) or u - t < 1e-6 and (n := _thick(V, last[0], v, u, u + L, 3)): yield Hit(u, (last[0].line, v.line), f"{v.name} 从进来起连着 {n} 个音都和 {last[0].name} 同时、平行{'三' if abs(last[0].at(u).d - v.at(u).d) % 7 == 2 else '六'}度：这是把一条线加厚，不是独立的进入")
        t, last = u, (v, r)


@rule("stretto_thickened", "紧接只是加厚", "classical counterpoint", "建议",
      "声明了赋格的曲子里，两个声部相隔不到一个主题先后唱出主题头，但从后一个进来起六个以上的音全部同时起、隔着同样的三度或六度：听到的是一条线加厚，不是两条线相咬",
      fix="改变进入的间隔（错开半拍、一拍），让两部的长短错开；有意加厚就别把它算作一次进入", source=KEN, exceptions="全曲最后两小节",
      bad=dict(key="C", idiom="classical", s=". . [5 4] [5 6] | [7 6] [5 4] 5 - | . . [3 4] [5 6] | [5 4] [3 2] 1 - | 1 - - - | 1 - - -", a="[1 7,] [1 2] [3 2] [3 4] | [5 4] [3 2] 3 - | . . . . | . . . . | 1 - - - | 1 - - -", claims=[("fugue", "A:1", "a s", .5, dict(final=False))]),
      good=dict(key="C", idiom="classical", s=". . . [5 4] | [5 6] [7 6] [5 4] 5 | 1 - - - | 1 - - - | 1 - - - | 1 - - -", a="[1 7,] [1 2] [3 2] 1 | 1 - 2 - | 1 - - - | 1 - - - | 1 - - - | 1 - - -", claims=[("fugue", "A:1-2", "a s", .75, dict(final=False))]))
def _(w):
    s = _subject(w) if w.song is not None else None
    if s is None or len(s[1]) < 4: return
    V = view(w); src, subj, L = s; head = subj[:max(4, int(len(subj) * .6))]
    ent = sorted(((n.b, v) for v in V.real for i, n in enumerate(v.ns) if _entry_at(v, i, head) is not None), key=lambda x: x[0]); stop = w.bars[max(0, len(w.bars) - 2)]
    for i, (t, x) in enumerate(ent):
        for u, y in ent[i + 1:]:
            if y is x or u - t >= L - 1e-6 or u >= stop: continue
            n = _thick(V, x, y, u, u + 2 * L)
            if n: yield Hit(u, (x.line, y.line), f"{y.name} 隔 {u - t:g} 拍接 {x.name}，进来以后连着 {n} 个音平行同节奏")


@claim("ground", "固定低音：同一条低音（或同一串和弦）每 bars 小节原样再来一遍，上面的声部变奏。一轮写成一段的，把连着的几段一起写进位置，如 \"A B C\"：几段合起来数轮数，都和第一段比",
       bad=[dict(key="C minor", meter="3/4", s="1 - - | 2 - - | 1 - - | #7, - - | 5 - - | 5 - - | 1' - - | #7 - -", b="1' - - | 7 - - | 6 - - | 5 - - | 1' - - | 7 - - | 4 - - | 5 - -", claims=[("ground", "*", "b", 4)]),
            dict(key="C minor", meter="3/4", form="A:4 B:4", s="1 - - | 2 - - | 1 - - | #7, - -", **{"b@A": "1' - - | 7 - - | 6 - - | 5 - -", "b@B": "1' - - | 7 - - | 4 - - | 5 - -"}, claims=[("ground", "A B", "b", 4)]),
            dict(key="C minor", meter="3/4", form="A:4 R:4 B:4", s="1 - - | 2 - - | 1 - - | #7, - -", b="1' - - | 7 - - | 6 - - | 5 - -", claims=[("ground", "A B", "b", 4)])],
       good=[dict(key="C minor", meter="3/4", s="1 - - | 2 - - | 1 - - | #7, - - | 5 - - | 5 - - | 1' - - | #7 - -", b="1' - - | 7 - - | 6 - - | 5 - - | 1' - - | 7 - - | 6 - - | 5 - -", claims=[("ground", "*", "b", 4)]),
             dict(key="C minor", meter="3/4", s="1 - - | 2 - - | 1 - - | #7, - - | 5 - - | 5 - - | 1' - - | #7 - -", b="1' - - | 7 - - | 6 - - | 5 - - | [1' 2'] 1' - | 7 - 1' | 6 - - | 5 - -", claims=[("ground", "*", "b", 4)]),
             dict(key="C minor", meter="3/4", form="A:4 B:4 C:4", s="1 - - | 2 - - | 1 - - | #7, - -", b="1' - - | 7 - - | 6 - - | 5 - -", claims=[("ground", "A B C", "b", 4)])],
       track=(REQ, None, "低音所在的轨名"), bars=(REQ, None, "一轮几小节"), by=("notes", ("notes", "chords"), "notes 帕萨卡里亚：低音旋律不变；chords 恰空：只有和弦循环不变"))
def _(w, a, b, p):
    v = _part(w, p['track'], a, b); i0 = w.bar_of(a); B = w.bars + [w.end]; n = p['bars']; i1 = next((i for i in range(i0, len(B)) if B[i] >= b - 1e-6), len(B) - 1)
    turns = lambda i0, i1: [(B[i], B[i + n]) for i in range(i0, i1 - n + 1, n)]
    rounds = turns(i0, i1); no, last = 2, rounds[-1:]
    if len(rounds) == 1:                                       # 一轮写成一段：和说着同一件事、首尾相接的几段合起来数，都和其中第一轮比（第一轮自己和下一轮比）
        segs = [(x, y) for _, _, x, y, q, k in claimed(w, 'ground') if CLAIMS['ground'].bind(q, k) == p]; run = [(i0, i1)]
        while s := next((s for s in segs if s[1] == run[0][0] or s[0] == run[-1][1]), None): run = sorted([*run, s])
        every = [r for s in run for r in turns(*s)]; k = every.index(rounds[0]) or 1; rounds, no, last = [every[0], *every[k:k + 1]], k + 1, every[-1:]
    if len(rounds) < 2: yield Hit(a, (v.line,), f"这一段只装得下 {len(rounds)} 轮，固定低音至少要两轮；一轮写成一段的，把连着的几段都写进这条主张的位置"); return
    if p['by'] == 'chords':
        seq = lambda x, y: [(c[0] - x, c[2].symbol) for c in w.chords if x - 1e-6 <= c[0] < y - 1e-6]
        base = seq(*rounds[0])
        if not base: yield Hit(a, (v.line,), "第一轮没有写和弦"); return
        for k, r in enumerate(rounds[1:], no):
            cur = seq(*r)
            if cur != base and not ([r] == last and cur[:-1] == base[:len(cur) - 1]): d = next((z for z in cur if z not in base), (0, '少了和弦')); yield Hit(r[0] + d[0], (v.line,), f"第 {k} 轮的和弦与第一轮不同（{d[1]}）")
        return
    base = [(x.b - rounds[0][0], x) for x in _in(v, *rounds[0])]
    if len(base) < 3: yield Hit(a, (v.line,), f"第一轮只有 {len(base)} 个音"); return
    for k, (x, y) in enumerate(rounds[1:], no):
        def miss(u):
            f = u.at(x + base[0][0]); sh = f.d - base[0][1].d if f is not None else 0; sm = f.m - base[0][1].m if f is not None else 0
            return [(x + o, q, z) for j, (o, q) in enumerate(base) for z in [u.at(x + o)] if (z is None or (z.d - q.d - sh) % 7 or abs((z.m - q.m - sm + 6) % 12 - 6) > 1) and not ([(x, y)] == last and j == len(base) - 1)]
        m = miss(v)
        if m and any(not miss(u) for u in view(w).all if u is not v): continue                   # 这一轮主题移到了别的声部
        if m: t, q, z = m[0]; yield Hit(t, (v.line,), f"第 {k} 轮这里应当是 {q.name}，现在是 {z.name if z else '休止'}：固定低音要逐轮复现（可加花、可移调、可移到上声部）")
