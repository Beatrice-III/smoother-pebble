"""规则引擎：把一首曲子整理成便于核对的样子（Work），逐条规则去查。

同一条规则既查我们写的 Song，也能查 music21 读进来的大师作品（见 tests/corpus.py），这样才能证明规则不冤枉人。

写一条规则：
    @rule("parallel_perfect", "平行五八度", "classical counterpoint chinese", "必须",
          "任意两声部先后两拍同为纯五度或纯八度，且两声部都移动、同向", fix="让一声部反向或保持", source="Aldwell & Schachter 第 5 章",
          bad=dict(key="C", a="1 2", b="4, 5,"), good=dict(key="C", a="1 2", b="1, 7,,"))
    def _(w):
        for x, y in w.pairs():                     # 每两条线
            for (a0, b0), (a1, b1) in w.moves(x, y):     # 相继的两个同时发声点
                if …: yield Hit(a1.beat, (x, y), "五度接五度")
"""
from __future__ import annotations
import bisect, copy, difflib, math
from ..meter import Meter
from ..theory import quarter_name
from dataclasses import dataclass, field
from functools import cached_property

IDIOMS = ("classical counterpoint romantic modal chinese jazz blues pop electronic hiphop film minimal ambient atonal raga maqam gamelan african latin japanese").split()
LEVELS = ("必须", "应当", "建议")
RULES: dict = {}


@dataclass
class Hit:
    beat: float | None              # 全曲拍位；None = 整曲
    lines: tuple = ()               # 涉及的线（Line 或名字）
    msg: str = ""


@dataclass
class Rule:
    id: str; name: str; idioms: tuple; level: str; doc: str; fn: object
    fix: str = ""; source: str = ""; exceptions: str = ""; bad: object = None; good: object = None; area: str = ""; ear: str = ""


HEARD = dict.fromkeys(('harmony', 'melody', 'form', 'counterpoint', 'jazzpop', 'modern', 'design'), '起音') | {'world': '停住'}      # 这几个领域讲的是听到什么，按实响的音高查；乐器与手（orchestration）、写法（writing、written）按写下的查


def rule(id, name, idioms, level, doc, *, fix="", source="", exceptions="", bad=None, good=None, ear=None):
    """ear：看哪一份音，见 ear()。不写时按领域定"""
    ids = tuple(IDIOMS) if idioms.strip() == "*" else tuple(idioms.split())
    for i in ids:
        if i not in IDIOMS: raise ValueError(f"规则 {id}：没有语汇“{i}”")
    if level not in LEVELS: raise ValueError(f"规则 {id}：级别只有 {LEVELS}")
    if id in RULES: raise ValueError(f"规则 {id} 重名")

    def deco(fn):
        area = fn.__module__.rsplit('.', 1)[-1]; RULES[id] = Rule(id, name, ids, level, doc, fn, fix, source, exceptions, bad, good, area, HEARD.get(area, '') if ear is None else ear)
        return fn
    return deco


CLAIMS: dict = {}
AUDIO_RULES: dict = {}


def audio_rule(id, name, idioms, level, doc, *, fix="", source="", exceptions="", bad=None, good=None):
    """音频规则：fn(au)，au 有 .mix (n,2)、.sr、.stems {轨: (n,2)}、.work（谱面 Work）、.t0。
    bad/good 为返回 au 的无参函数（用合成信号造例子）；yield Hit(拍位或 None, (轨名,), 说明)"""
    ids = tuple(IDIOMS) if idioms.strip() == "*" else tuple(idioms.split())

    def deco(fn):
        if id in AUDIO_RULES or id in RULES: raise ValueError(f"规则 {id} 重名")
        AUDIO_RULES[id] = Rule(id, name, ids, level, doc, fn, fix, source, exceptions, bad, good, fn.__module__.rsplit('.', 1)[-1]); return fn
    return deco


@dataclass
class Claim:
    kind: str; doc: str; params: dict; fn: object; bad: object = None; good: object = None; area: str = ""; ear: str = "起音"

    def bind(s, a, k):
        """位置参数 + 关键字 → dict，缺的用默认；拼错、缺必填、取值不对都报错"""
        from ..grid import YueError
        names = list(s.params); out = {}
        if len(a) > len(names): raise YueError(f"主张 {s.kind} 只收 {names}")
        for n, v in list(zip(names, a)) + list(k.items()):
            if n not in s.params:
                m = difflib.get_close_matches(n, names, 1)
                raise YueError(f"主张 {s.kind} 没有参数“{n}”" + (f"，是不是 {m[0]}" if m else f"；可用 {names}"))
            ch = s.params[n][1]
            if callable(ch): ch(v)                               # 写错就由它抛 YueError
            elif isinstance(ch, (tuple, list)) and v not in ch: raise YueError(f"主张 {s.kind} 的 {n}={v!r}，只能是 {'、'.join(map(str, ch))}")
            out[n] = v
        for n, (d, _, _) in s.params.items():
            if n not in out:
                if d is REQ: raise YueError(f"主张 {s.kind} 缺参数 {n}：{s.params[n][2]}")
                out[n] = d
        return out


REQ = object()


def claim(kind, doc, /, bad=None, good=None, ear="起音", **params):
    """登记一种主张。params: 名=(默认值或 REQ, 可选值元组、核对函数或 None, 说明)。ear：看哪一份音，见 ear()；主张说的是听到什么，默认按实响的音高
    函数 fn(w, a, b, p) 核对 [a, b) 拍内是否属实，不属实就 yield Hit(拍, 线, 差在哪)"""
    if kind in CLAIMS: raise ValueError(f"主张 {kind} 重名")

    def deco(fn):
        CLAIMS[kind] = Claim(kind, doc, params, fn, bad, good, fn.__module__.rsplit('.', 1)[-1], ear); return fn
    return deco


class N:
    """一个音。dia = 自然音级序号（C0=0，每个字母 +1），和 midi 一起才分得清增二度与小三度；不知道拼写时为 None"""
    __slots__ = "line i beat end _off midi dia vel lyric marks slur glide phrase motif cents w orn".split()

    def __init__(s, beat, end, midi, dia=None, vel=.6, lyric=None, marks=(), slur=False, phrase=None, glide=False, motif=(), cents=0.0):
        s.beat, s.end, s.midi, s.dia, s.vel, s.lyric, s.marks, s.slur, s.phrase, s.glide, s.motif, s.cents = beat, end, midi, dia, vel, lyric, tuple(marks), slur, phrase, glide, motif, cents
        s.line = s.w = None; s.i = 0; s.orn = False; s._off = None

    @property
    def dur(s): return s.end - s.beat
    @property
    def off(s):
        """写下的放手处；end 在踏板轨里是踏板留到的地方"""
        return s.end if s._off is None else min(s._off, s.end)
    @property
    def pc(s): return s.midi % 12
    @property
    def prev(s): return s.line.notes[s.i - 1] if s.i else None
    @property
    def next(s): return s.line.notes[s.i + 1] if s.i + 1 < len(s.line.notes) else None
    @property
    def strength(s): return s.w.strength(s.beat)
    @property
    def chord(s): return s.w.chord_at(s.beat)
    @property
    def key(s): return s.w.key_at(s.beat)
    @property
    def degree(s):
        """(级数 1–7, 升降半音)；相对当前主音的自然大调/小调字母级"""
        return s.w.degree(s)
    def __repr__(s): return f"{quarter_name(s.midi) or NAMES[round(s.midi) % 12] + str(int(round(s.midi)) // 12 - 1)}@{s.beat:g}"


def _meter(m):
    """(分子, 分母, 原文) → Meter；外来乐谱没写分组的混合拍按 2…2+3 猜"""
    num, den, t = m
    try: return Meter.parse(t)
    except Exception: return Meter.parse('+'.join(['2'] * ((num - 3) // 2) + ['3']) + f'/{den}') if num % 2 else Meter.parse('+'.join(['2'] * (num // 2)) + f'/{den}')


NAMES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
LET = dict(C=0, D=1, E=2, F=3, G=4, A=5, B=6)


@dataclass
class Line:
    """一条单声部线。poly=True 表示来自和弦轨、拆不成稳定声部（怎么拆见 separate）"""
    name: str
    notes: list
    role: str = "lead"
    idiom: str = "classical"
    inst: object = None                 # instruments.Instr（音域、空弦、换气…），合成音色为 None
    family: str = ""
    of: str = ""                        # 来自哪一轨
    poly: bool = False
    drums: bool = False
    aux: bool = False                   # 偶尔的双音里拆出来的另一声部：只参加声部之间与纵向的核对，不算一条独立的旋律
    w: object = None

    def __post_init__(s):
        s.notes.sort(key=lambda n: (n.beat, n.midi))
        for i, n in enumerate(s.notes): n.line, n.i = s, i
        s._b = [n.beat for n in s.notes]

    def at(s, beat):
        """此刻正在响的音（没有则 None）"""
        i = bisect.bisect_right(s._b, beat + 1e-6) - 1
        return s.notes[i] if i >= 0 and s.notes[i].end > beat + 1e-6 else None

    def sounding(s, beat):
        """此刻在响的全部音（和弦轨不止一个）"""
        i = bisect.bisect_right(s._b, beat + 1e-6); return [n for n in s.notes[max(0, i - (24 if s.poly else 1)):i] if n.end > beat + 1e-6]

    def steps(s, gap=0.0):
        """相邻两音（中间休止不超过 gap 拍）"""
        return [(a, b) for a, b in zip(s.notes, s.notes[1:]) if b.beat - a.end <= gap + 1e-6]

    def __hash__(s): return id(s)
    def __eq__(s, o): return s is o
    def __repr__(s): return s.name


def interval(a, b):
    """(几度, 半音)：b 相对 a，向上为正；同度 = (1,0)。拼写未知时几度为 None"""
    st = b.midi - a.midi
    if a.dia is None or b.dia is None: return None, st
    g = b.dia - a.dia
    return (g + 1 if g >= 0 else g - 1), st


PERFECT = {0, 7}
CONS = {0, 3, 4, 7, 8, 9}            # 对低音的协和；纯四度另论


class Work:
    def __init__(s, lines, bars, meters, keys, chords=(), sections=(), cadences=(), title="", idiom="classical", tempo=100.0, end=None, brief=None, song=None):
        """bars: 每小节起拍（四分音符），meters: 每小节 Meter，keys: 每小节 Key，chords: [(起, 止, Chord)]，
        sections: [(名, 起拍, 止拍, 说明 dict)]，cadences: [(拍, 类型)]"""
        s.lines, s.bars, s.meters, s.keys, s.chords = lines, list(bars), [m if isinstance(m, Meter) else _meter(m) for m in meters], list(keys), list(chords)
        s.sections, s.cadences, s.title, s.idiom, s.tempo, s.brief, s.song = list(sections), list(cadences), title, idiom, tempo, brief or {}, song
        s.end = end if end is not None else max([n.end for l in lines for n in l.notes] + [0.0])
        s._cb = [c[0] for c in s.chords]
        for l in lines:
            l.w = s
            for n in l.notes: n.w = s
        s.fermatas = []                      # 延长号所在的拍位
        s.scope = None                       # 当前规则适用的语汇

    # —— 取线 ——
    def mono(s, *roles, drums=False, aux=False):
        """单声部线（可限角色），只含当前规则适用语汇的线；aux=True 连双音里拆出来的附属声部一起给"""
        return [l for l in s.lines if not l.poly and (aux or not l.aux) and l.drums == drums and l.notes and (not roles or l.role in roles) and (s.scope is None or l.idiom in s.scope)]

    def pairs(s, *roles):
        ls = s.mono(*roles)
        return [(a, b) for i, a in enumerate(ls) for b in ls[i + 1:]]

    @cached_property
    def melody(s):
        """主旋律线：lead/voice/melody 里唱得最多的（同一轨拆成上下两声部时取上面那条）；没有就取最高声部"""
        c = [l for l in s.lines if l.role in ("lead", "voice", "melody") and not l.poly and not l.aux and not l.drums and l.notes]
        if c:
            m = max(c, key=lambda l: sum(n.dur for n in l.notes)); return max((l for l in c if l is m or l.of and l.of == m.of), key=lambda l: sum(n.midi for n in l.notes) / len(l.notes))
        c = [l for l in s.lines if not l.poly and not l.aux and not l.drums and l.notes]
        return max(c, key=lambda l: sum(n.midi * n.dur for n in l.notes) / sum(n.dur for n in l.notes)) if c else None

    def bass_at(s, beat):
        """此刻最低的音（跨所有有音高的线）"""
        c = [n for l in s.lines if not l.drums for n in l.sounding(beat)]
        return min(c, key=lambda n: n.midi) if c else None

    # —— 时间 ——
    def bar_of(s, beat): return max(0, min(bisect.bisect_right(s.bars, beat + 1e-6) - 1, len(s.bars) - 1))
    def pos(s, beat): return beat - s.bars[s.bar_of(beat)]

    def meter_at(s, beat): return s.meters[s.bar_of(beat)]

    def strength(s, beat):
        """0 小节头  1 次强拍  2 其他拍  3 拍内主要划分  4 更细  5 连音内部（见 meter.py）"""
        return s.meter_at(beat).strength(s.pos(beat))

    def on_beat(s, beat): return s.strength(beat) <= 2
    def key_at(s, beat): return s.song.key_at(beat) if s.song is not None else s.keys[s.bar_of(beat)]

    def chord_at(s, beat):
        i = bisect.bisect_right(s._cb, beat + 1e-6) - 1
        return s.chords[i][2] if i >= 0 and s.chords[i][1] > beat + 1e-6 else None

    def section_at(s, beat): return next((x for x in s.sections if x[1] - 1e-6 <= beat < x[2] - 1e-6), None)

    def degree(s, n):
        k = s.key_at(n.beat)
        t = int(round(k.tonic_pc)); d = (n.midi - t) % 12
        if n.dia is not None and k.tonic and k.tonic[0] in LET:
            g = (n.dia - LET[k.tonic[0]]) % 7
            ref = (0, 2, 4, 5, 7, 9, 11)[g] if not k.scale.minorish else (0, 2, 3, 5, 7, 8, 10)[g]
            a = (d - ref + 6) % 12 - 6
            return g + 1, a
        ref = (0, 2, 4, 5, 7, 9, 11) if not k.scale.minorish else (0, 2, 3, 5, 7, 8, 10)
        g = min(range(7), key=lambda i: min((d - ref[i]) % 12, (ref[i] - d) % 12))
        return g + 1, (d - ref[g] + 6) % 12 - 6

    # —— 纵向 ——
    def slices(s, lines=None):
        """每个起音时刻的纵剖面：[(拍, {线: 音}, 此刻新起音的线集合)]"""
        ls = lines if lines is not None else s.mono()
        out = []
        for t in sorted({round(n.beat, 6) for l in ls for n in l.notes}):
            d = {l: n for l in ls if (n := l.at(t))}
            out.append((t, d, {l for l, n in d.items() if abs(n.beat - t) < 1e-6}))
        return out

    def moves(s, x, y, beats_only=False):
        """两条线相继的同时发声点 [((a0,b0),(a1,b1))]；中间断开（有休止）就不算相继"""
        ts = sorted({round(n.beat, 6) for l in (x, y) for n in l.notes})
        if beats_only: ts = [t for t in ts if s.on_beat(t)]
        out, prev = [], None
        for t in ts:
            a, b = x.at(t), y.at(t)
            cur = (a, b) if a and b else None
            if prev and cur and (a is not prev[0] or b is not prev[1]): out.append((prev, cur))
            prev = cur
        return out

    def where(s, beat):
        if beat is None: return "全曲"
        if s.song is not None: return s.song.where(beat).strip()
        return f"第 {s.bar_of(beat)+1} 小节第 {s.pos(beat)/s.meter_at(beat).count[1]+1:.3g} 拍"


ORNAMENT = set("trill finger_tremolo mordent_up mordent_down turn_up turn_down grace appoggiatura zengyin flam drag roll tremolo rip".split())


def _solo(ns):
    """一串不重叠的音：踏板、余音造成的重叠，谱面上算到下一音为止"""
    for a, b in zip(ns, ns[1:]):
        if a.end > b.beat: a.end = b.beat
    return ns


def _main(gs, low):
    """每个起音点挑一个音，连成最顺的一条线：跳得少；差不多时取外侧（低音线取最低，其余取最高）→ [序号]"""
    side = lambda g, j: 1.5 * (j if low else len(g) - 1 - j); cost = [side(gs[0], j) for j in range(len(gs[0]))]; back = []
    for g, h in zip(gs, gs[1:]):
        r = [min((cost[i] + min(abs(h[j].midi - g[i].midi), 12), i) for i in range(len(g))) for j in range(len(h))]
        back.append([i for _, i in r]); cost = [c + side(h, j) for j, (c, _) in enumerate(r)]
    j = min(range(len(cost)), key=cost.__getitem__); out = [j]
    for b in reversed(back): j = b[j]; out.append(j)
    return out[::-1]


def separate(name, ns, ring=False, **kw):
    """一轨的音 → [Line]。没有双音：一条。每次起音的个数都一样：逐层拆成几条。旋律角色里
    · 双音不到一半：一条完整的主线，名字就是轨名；双音的另一半放进附属声部（aux）
    · 双音过半，或有音压着后面的起音，而且最多同响两个：拆成上下两声部
    和弦轨和更密的写法：poly，不当声部查。ring：有踏板、余音，重叠不算两个声部"""
    ns = sorted(ns, key=lambda n: (n.beat, n.midi)); g = {}
    for n in ns: g.setdefault(round(n.beat, 4), []).append(n)
    gs = list(g.values()); sizes = {len(x) for x in gs}; solo = kw.get('role') in ('lead', 'voice', 'melody', 'counter', 'bass')
    laps = sum(b[0].beat < max(n.end for n in a) - .1 for a, b in zip(gs, gs[1:])) if solo and not ring else 0; many = sum(len(x) > 1 for x in gs)
    lap = laps + many > .2 * len(gs) and laps > 1                                       # 不止一处有音压着后面的起音：真有两个声部；零星一处按谱面收短
    if sizes <= {1} and not lap: return [Line(name, _solo(ns), **kw)]
    if len(sizes) == 1 and not lap: return [Line(f"{name}#{i + 1}", _solo([x[i] for x in gs]), **kw) for i in range(len(gs[0]))]
    if not solo: return [Line(name, ns, poly=True, **kw)]
    if not lap and many < len(gs) / 2:
        pick = _main(gs, kw.get('role') == 'bass'); main = [x[j] for x, j in zip(gs, pick)]
        for x, m in zip(gs, main): m.lyric = m.lyric or next((n.lyric for n in x if n.lyric), None)
        rest = [r for x, j in zip(gs, pick) if (r := x[:j] + x[j + 1:])]
        return [Line(name, _solo(main), **kw)] + [Line(f"{name}#{i + 2}", _solo([x[i] for x in rest if len(x) > i]), aux=True, **kw) for i in range(max(map(len, rest)))]
    up, dn = [], []; on = lambda z, t: bool(z) and not ring and z[-1].end > t + .1
    for x in gs:
        t = x[0].beat; a, b = on(up, t), on(dn, t)
        if len(x) > 2 or a and b or len(x) == 2 and (a or b): return [Line(name, ns, poly=True, **kw)]
        if len(x) == 2: dn.append(x[0]); up.append(x[1])
        elif a or b: (dn if a else up).append(x[0])
        else: (up if not dn or up and abs(x[0].midi - up[-1].midi) <= abs(x[0].midi - dn[-1].midi) else dn).append(x[0])
    if not dn or not up: return [Line(name, _solo(up or dn), **kw)]
    thin = not lap and min(len(up), len(dn)) < .5 * len(gs)                           # 只有一半不到的地方是两声部：少的那条算附属
    return [Line(f"{name}#1", _solo(dn), aux=thin and len(dn) < len(up), **kw), Line(f"{name}#2", _solo(up), aux=thin and len(up) <= len(dn), **kw)]


def thread(w, name, a=None, b=None):
    """主张里写的轨名 → 一条单声部线。拆不成单线的轨，只要 [a, b) 拍里没有双音，就取这几小节（之外的地方留最高音）；有双音就报错，说清在哪一小节"""
    from ..grid import YueError
    ls = [l for l in w.lines if not l.drums and l.notes]; hit = [l for l in ls if l.name == name and not l.poly] or [l for l in ls if l.of == name or l.name == name]
    if len(hit) == 1 and not hit[0].poly: return hit[0]
    if not hit:
        have = list(dict.fromkeys(l.of or l.name for l in ls)); m = difflib.get_close_matches(name, have, 1)
        raise YueError(f"主张里的轨“{name}”不存在" + (f"，是不是 {m[0]}" if m else '') + f"；有 {'、'.join(have)}")
    lo, hi = (0.0 if a is None else a), (w.end if b is None else b); k = (name, round(lo, 3), round(hi, 3)); c = w.__dict__.setdefault('_threads', {})
    if k not in c:
        g = {}
        for n in sorted((n for l in hit for n in l.notes), key=lambda n: (n.beat, n.midi)): g.setdefault(round(n.beat, 4), []).append(n)
        gs = list(g.values()); inside = [x for x in gs if lo - 1e-6 <= x[0].beat < hi - 1e-6]
        bad = next((x for x, y in zip(inside, inside[1:] + [None]) if len(x) > 1 or y is not None and x[0].end > y[0].beat + .1), None)
        if bad:
            names = [l.name for l in hit if not l.poly and not l.aux]
            raise YueError(f"主张里的轨“{name}”在 {w.where(bad[0].beat)}有双音，这一段不能当一条单声部线来核对：" + (f"改写成其中一条：{'、'.join(names)}；或" if len(names) > 1 else '') + "把另一个声部拆成单独一轨，或把主张的位置缩到没有双音的小节")
        l = Line(name, _solo([copy.copy(x[-1]) for x in gs]), role=hit[0].role, idiom=hit[0].idiom, inst=hit[0].inst, family=hit[0].family, of=name, w=w); c[k] = l
    return c[k]


def _stays(n, sec):
    """一个音响起来停在哪些音高 → [(从这个音的几成处起, 比写下的高几个半音)]，第一项是起音听到的。sec = 这个音多少秒。
    泛音响第几分音；没有八尺的音栓移八度；预推、弯音停住 0.12 秒以上的地方各算一个音高，很快就弯到位的，起音就算到位的那个；一路滑过去、一碰就回的不算；滑入、滑出、揉不算"""
    from ..perform import art_name, bind
    up, stay = 0.0, [(0.0, 0.0)]; feet = n.p.get('stops')
    if feet and 8 not in feet: up = 12 * math.log2(8 / max(feet))
    for m in n.marks or ():
        k = art_name(m[0])
        if k not in ('harmonic', 'bend', 'prebend', 'release_bend'): continue
        a = bind(*m)[1]
        if k == 'harmonic': up += 12 * math.log2(a['partial'])
        elif k == 'prebend': stay = [(0.0, a['semi'])]
        elif k == 'release_bend': stay = [(0.0, a['semi'])] * (a['at'] * sec >= .12) + [(a['at'] if a['at'] * sec >= .12 else 0.0, 0.0)]
        elif len(p := a['pts'] or [2.0]) == 1: stay = [(0.0, p[0])]
        else:
            t, v = [0.0, *p[::2], 1.0], [p[1], *p[1::2], p[-1]]; flat = []
            for x, y, u, w in zip(t, t[1:], v, v[1:]):
                if abs(u - w) < .04 and y > x:
                    if flat and flat[-1][1] >= x - 1e-6 and abs(flat[-1][2] - w) < .04: flat[-1][1] = y
                    else: flat.append([x, y, w])
            stay = [(x, u) for x, y, u in flat if (y - x) * sec >= .12]
            if not stay or stay[0][0] * sec >= .25 and abs(stay[0][1] - v[0]) > .04: stay.insert(0, (0.0, v[0]))      # 慢慢离开的，起音那个音高也听得见
    up = round(up) if abs(up - round(up)) < .05 else up
    return [(x if i else 0.0, up + u) for i, (x, u) in enumerate(stay)]


def ear(w, how='起音'):
    """同一首曲子的几份音：'' 谱上写的（按哪根弦、哪个键）；'起音' 每个音起音时实际响的音高；'停住' 弯音停在几个地方就拆成几个音。
    这三份比音程都照谱面的半音，不带律制（werckmeister、meantone…）挪的那几音分；要听音准的规则看 '音准'：起音那一份加上律制。
    写的就是响的（绝大多数曲子）几份是同一份"""
    w = w.__dict__.get('_raw', w); how = how if how in w.__dict__.get('_moved', ()) else '起音' if how and '起音' in w.__dict__.get('_moved', ()) else ''
    if not how: return w
    c = w.__dict__.setdefault('_ears', {})
    if how not in c: c[how] = from_song(w.song, how); c[how]._raw = w
    return c[how]


def from_song(song, how=''):
    """Song → Work（谱面，不含演奏的微小偏移）。how：见 ear()"""
    from ..grid import YueError
    song.build(); lines = []; moved = set()
    idi = song.idiom
    for tr in song.tracks.values():
        sn = tr.snotes(); d = isinstance(tr.source, dict)
        kw = dict(role=tr.role, idiom=tr.idiom or idi, inst=tr.instr, family=tr.family, of=tr.name, drums=d)
        def mk(n):
            if 'plain' in n.p: moved.add('音准')
            x = N(n.beat, n.beat + n.beats, float(n.midi if how == '音准' else n.p.get('plain', n.midi)), n.dia, n.vel, n.p.get('lyric'), n.marks, n.slur, n.phrase, n.glide, n.p.get('motif', ()), n.p.get('cents', 0.0)); x._off = n.beat + n.p['wrote'] if 'wrote' in n.p else None; return x
        oct_ = 0
        if not d and tr.instr is None and not getattr(tr.source, 'trigger', False):      # 合成器的层自带升降八度；全是噪声的没有音高，不参加音高类的核对
            from ..engrave import _timbre
            _, oct_, _, _, kw['drums'] = _timbre(tr.source, tr.role)
        def sound(n):                                        # → 这个音在 how 那一份里的样子，一个或几个
            s = [(x, oct_ + u) for x, u in (_stays(n, song.tm(n.beat + n.beats) - song.tm(n.beat)) if n.marks or n.p.get('stops') else ((0.0, 0.0),))]
            if s != [(0.0, 0.0)]: moved.update({'起音', '停住'} if s[0][1] else {'停住'})
            if not how or s == [(0.0, 0.0)]: return [mk(n)]
            s = s if how == '停住' else s[:1]; out = []
            for (x, u), (y, _) in zip(s, [*s[1:], (1.0, 0)]):
                q = mk(n); q.midi += u; out.append(q)
                if q.dia is not None and abs(u) >= .7: q.dia = q.dia + round(7 * u / 12) if min(abs(u - 12 * k) for k in range(-4, 5)) < .05 or any(m[0] == 'harmonic' for m in n.marks) else n.key.dia_of(q.midi) if n.key is not None else None
                if len(s) > 1: q.beat, q.end = n.beat + x * n.beats, n.beat + y * n.beats; q._off = min(q.end, q._off) if q._off is not None else None
                if len(out) > 1: q.lyric, q.motif = None, ()
                if y < 1: q.slur = q.glide = True
            return out
        if d:
            for lane in dict.fromkeys(n.p.get('drum') for n in sn):
                lines.append(Line(f"{tr.name}.{lane}", [mk(n) for n in sn if n.p.get('drum') == lane], **kw))
            continue
        lines += separate(tr.name, [x for n in sn for x in sound(n)], ring=bool(tr.pedal) or any(m and m[0] == 'let_ring' for n in sn for m in n.marks or ()), **kw)
    B = song.barb
    secs = [(x.label, B[x.start], B[x.start + x.bars], {}) for x in song.secs]
    w = Work(lines, B[:-1], song.met, song.keys, [(a, b, c) for a, b, c, _ in song.ch if c is not None], secs,
             [], song.title, idi, song.tm.bpm(0), B[-1], getattr(song, 'brief', None), song)
    w.fermatas = sorted({b for wh, _ in song._holds for b in song.pos(wh)})
    w.flags = list(song.flags) + [f for t in song.tracks.values() for f in t.flags]
    if not how: w._moved = moved
    return w


def check(w, r):
    """一条规则在这首曲子上的命中；给它看它该看的那一份音"""
    v = ear(w, r.ear); v.scope = set(r.idioms)
    try: return list(r.fn(v) or ())
    finally: v.scope = None


def run(w, only=None, levels=LEVELS):
    """→ [(Rule, [Hit])]，只列有命中的；规则自身出错也如实列出"""
    present = {l.idiom for l in w.lines} | {w.idiom}; out = []
    for r in list(RULES.values()):
        if (only and r.id not in only) or r.level not in levels or not present & set(r.idioms): continue
        if hits := check(w, r): out.append((r, hits))
    return out


ONCE = {'modulation'}               # 带 ' 的段不沿用原段的这几种主张：再现部恰恰不该再转调。A' 也要查就写上 A'


def claimed(w, *kinds):
    """这几种主张（不写 = 全部）各管到哪里 → [(种类, 位置词, 起小节, 止小节, 位置参数, 关键字参数)]。
    A' 沿用 A 的；A' 另写了同类主张，A 的就不再套到它头上"""
    out = []; C = w.song.claims if w.song is not None else []
    for kind, where, a, k in C:
        if kinds and kind not in kinds: continue
        for wd in where.split():
            if wd == '*': out.append((kind, wd, 0, w.song.nbars, a, k)); continue
            for b0, b1, r, _ in w.song._bars_where(wd):
                if r == 1 and (kind in ONCE or any(k2 == kind and w2 != where and any(x[0] == b0 and x[2] > 1 for v in w2.split() for x in w.song._bars_where(v)) for k2, w2, _, _ in C)): continue
                out.append((kind, wd, b0, b1, a, k))
    return out


def run_claims(w):
    """→ [(主张原文, 位置, [Hit])]，每条主张都列（空列表 = 属实）"""
    out = []
    for kind, wd, i, j, a, k in claimed(w):
        lo, hi = (0.0, w.end) if wd == '*' else (w.song.barb[i], w.song.barb[j])
        out.append((f"{kind} {' '.join(map(str, a))} {' '.join(f'{x}={y}' for x, y in k.items())}".strip(), wd, list(CLAIMS[kind].fn(ear(w, CLAIMS[kind].ear), lo, hi, CLAIMS[kind].bind(a, k)) or ())))
    return out


def played(grid, name, **k):
    """例子里的一条线，指明乐器（不出声）"""
    from ..instruments import instr
    from ..render import Fn
    f = Fn(lambda hz, t, n, r: hz * 0); f.instr = instr(name); f.family = f.instr.family
    return grid, dict(source=f, **k)


def snippet(spec, idiom=None):
    """规则的好例/坏例 → Work。spec: dict(key, meter, chords, tempo, idiom, form, 其余每项 = 声部: 网格谱 或 (网格谱, 轨道参数 dict))"""
    from ..song import Song
    from ..render import Fn
    d = dict(spec); bars = 0
    from ..grid import pat
    opt = {k: d.pop(k) for k in ('key', 'meter', 'chords', 'tempo', 'form', 'idiom', 'claims', 'brief', 'keys', 'title', 'level', 'loop', 'feel', 'meters', 'tempos', 'holds', 'tuning', 'levels', '_dead') if k in d}
    parts = {k: (v if isinstance(v, tuple) else (v, {})) for k, v in d.items()}
    for v, _ in parts.values():
        for p in (v.values() if isinstance(v, dict) else [v]): bars = max(bars, int(-(-pat(p).bars // 1)))
    s = Song(opt.get('title', '例'), idiom=opt.get('idiom') or idiom or 'classical', key=opt.get('key', 'C'), tempo=opt.get('tempo', 100), meter=opt.get('meter', '4/4'), form=opt.get('form') or f"A:{max(bars,1)}", human=0, tuning=opt.get('tuning'))
    if opt.get('brief'): s.brief = opt['brief']
    if opt.get('level'): s.level(s.secs[0].label, opt['level'])
    for w_, k in (opt.get('levels') or {}).items(): s.level(w_, k)
    if opt.get('loop'): s.loop = True
    for w_, k in (opt['feel'].items() if isinstance(opt.get('feel'), dict) else [('*', opt['feel'])] if opt.get('feel') else []): s.feel(w_, k)
    for w_, k in (opt.get('keys') or {}).items(): s.key(w_, k)
    for w_, k in (opt.get('meters') or {}).items(): s.meter(w_, k)
    for w_, k in (opt.get('tempos') or {}).items(): s.tempo(w_, k)
    for w_, k in (opt.get('holds') or {}).items(): s.hold(w_, k)
    lab = s.secs[0].label if len(s.secs) == 1 else '*'
    if opt.get('chords'): s.chords(lab, opt['chords'])
    octave = dict(sop='C5', s='C5', a='C4', alto='C4', t='C4', ten='C3', b='C3', bass='C2', lead='C5')
    for full, (v, k) in parts.items():
        name, _, sec = full.partition('@')                 # "s@B" 只写在 B 段
        if name in s.tracks: s.tracks[name].play(sec or lab, v, **dict(k).get('play', {})); continue
        k = dict(k); how = k.pop('play', {}); src = k.pop('source', None) or Fn(lambda hz, t, n, r: hz * 0)
        if isinstance(v, dict):
            from ..kit import kit
            src = kit('std')
        t = s.track(name, src, k.pop('role', 'drums' if isinstance(v, dict) else 'bass' if name in ('b', 'bass') else 'lead'), at=k.pop('at', octave.get(name, 'C4')), **k)
        t.play(sec or lab, v, **how)
        if opt.get('_dead'): t.play(lab, v)
    for cl in opt.get('claims') or []: s.claim(cl[0], cl[1], *[x for x in cl[2:] if not isinstance(x, dict)], **next((x for x in cl[2:] if isinstance(x, dict)), {}))
    return from_song(s)


def load_all():
    """载入全部规则文件"""
    import importlib, pkgutil
    from . import __path__ as p
    for m in pkgutil.iter_modules(p):
        if m.name not in ('core', '__main__'): importlib.import_module(f'{__package__}.{m.name}')
    return RULES


def selftest(ids=None):
    """每条规则：坏例必须触发，好例必须不触发"""
    from ..say import check as say
    load_all(); bad = []
    for r in list(RULES.values()):
        if ids and r.id not in ids and r.area not in ids: continue
        for kind, ex in (('坏例', r.bad), ('好例', r.good)):
            if ex is None: bad.append((r.id, f'缺{kind}')); continue
            for e in (ex if isinstance(ex, list) else [ex]):
                try:
                    n = len(check(snippet(e, r.idioms[0]), r))
                except Exception as x: bad.append((r.id, f'{kind}跑不了：{type(x).__name__} {str(x)[:200]}')); continue
                if (n > 0) != (kind == '坏例'): bad.append((r.id, f'{kind}触发了 {n} 处'))
    for c in list(CLAIMS.values()):
        if ids and c.kind not in ids and c.area not in ids: continue
        bad += [(c.kind, '验收单里的话：' + x[:200]) for x in say(c.kind)]
        for kind, ex in (('坏例', c.bad), ('好例', c.good)):
            if ex is None: bad.append((c.kind, f'缺{kind}')); continue
            for e in (ex if isinstance(ex, list) else [ex]):
                try: n = sum(len(h) for _, _, h in run_claims(snippet(e)))
                except Exception as x: bad.append((c.kind, f'{kind}跑不了：{type(x).__name__} {str(x)[:200]}')); continue
                if (n > 0) != (kind == '坏例'): bad.append((c.kind, f'{kind}触发了 {n} 处'))
    for r in list(AUDIO_RULES.values()):
        if ids and r.id not in ids and r.area not in ids: continue
        for kind, ex in (('坏例', r.bad), ('好例', r.good)):
            if ex is None: bad.append((r.id, f'缺{kind}')); continue
            for e in (ex if isinstance(ex, list) else [ex]):
                try: n = len(list(r.fn(e()) or ()))
                except Exception as x: bad.append((r.id, f'{kind}跑不了：{type(x).__name__} {str(x)[:200]}')); continue
                if (n > 0) != (kind == '坏例'): bad.append((r.id, f'{kind}触发了 {n} 处'))
    return len(RULES) + len(CLAIMS) + len(AUDIO_RULES), bad
