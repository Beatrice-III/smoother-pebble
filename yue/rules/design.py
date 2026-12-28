"""安排：作曲的人常写在注释里的打算，写成主张就能核对。没有声明就一概不查：这些都是选择，不是规矩。

withhold 留到这里才给　entries 动机几次进来的间隔与变形　meet 两条线汇到一个音　partners 两支旋律叠唱而各自听得清　bars 拍号与小节头的次序
（留空的一格 gap 在 rhythm，空弦 open_strings 在 orchestration，两条线同时互为倒影用 mirror）
"""
from __future__ import annotations
import re
from .core import CLAIMS, REQ, Hit, claim
from .melody import phrases
from .modern import attacks, nn, units
from ..grid import P, YueError, note_num

E = 1e-4
LATE = .07                        # 整轨 late、几毫秒的先后不算没对齐
WHO = ("", None, '哪些轨，空格隔开；空 = 全部有音高的轨')


def token(t):
    """"D4" 这个音高、"D" 这个音名（不论八度）、"#4" 本调的这一级 → 判断一个音是不是它"""
    if re.fullmatch(r"[A-G](?:qs|qb|#|b)*-?\d", t): return lambda n, m=note_num(t): abs(n.midi - m) < .3
    if re.fullmatch(r"[A-G](?:qs|qb|#|b)*", t): return lambda n, m=note_num(t + '4'): abs((n.midi - m + 6) % 12 - 6) < .3
    m = re.fullmatch(r"([#b]*)([1-9])", t)
    if not m: raise YueError(f"“{t}”认不出；写音高 D4、音名 Eb，或本调的级数 5、#4")
    acc = m[1].count('#') - m[1].count('b')

    def deg(n):
        try: return abs((n.midi - n.key.note(int(m[2]), acc)[0] + 6) % 12 - 6) < .3
        except YueError: return False                                      # 当时的调里没有这一级
    return deg


def _tokens(x):
    if str(x).strip() not in CLOSE:
        for t in str(x).split(): token(t)


CLOSE = ('PAC', 'IAC', 'HC')


def _closes(w, a, b, what):
    """各句句末（按 plan 的分句）在主调上的终止 what：→ (这里以前给过的句, 这里给的句)"""
    from .form import T, cad, goal, home, phrases as said
    ps = said(w)
    if not ps: raise YueError(f"主张 withhold {what}：终止按句末算，先用 s.claim(\"plan\", …) 把各段的分句写出来")
    hit = [(T(w, p.b - 1), p) for p in ps if goal(w, p) == home(w) and cad(w, p).kind == what]
    return [(t, p) for t, p in hit if t < a - E], [p for t, p in hit if a - E <= t < b - E]


def earliest(w, kind, p, a):
    """A 上的主张也套到 A'：只在最早的那一处核对"""
    s = [w.song.barb[x[0]] for k, wh, aa, kk in w.song.claims if k == kind and CLAIMS[kind].bind(aa, kk) == p for v in wh.split() for x in w.song._bars_where(v) if x[2] >= 1 or v == '*']
    return not s or a <= min(s) + E


def steps(gs, ts, least):
    """一轨的起音组里，依次对上 ts 的地方 → [音]。同音重复算一个；中间空了一拍以上就不算接着"""
    g = []
    for _, ns in gs:
        ns = [n for n in ns if n.dur >= least - E]
        if ns and not (g and {round(n.midi, 1) for n in ns} == {round(n.midi, 1) for n in g[-1]}): g.append(ns)
        elif ns: g[-1] = ns
    out = []
    for i in range(len(g) - len(ts) + 1):
        c = [next((n for n in q if t(n)), None) for q, t in zip(g[i:], ts)]
        if all(c) and all(y.beat - x.end <= 1 + E for x, y in zip(c, c[1:])): out.append(c[-1])
    return out


def _two(a, b, what):
    """先 A 后 B 两段，声称 what 到 B 才给"""
    return {"form": f"A:{a.count('|') + 1} B:1", "v@A": a, "v@B": b, "claims": [("withhold", "B", what)]}


@claim("withhold", "留到这里才给：某个音，或某一步进行，在这个位置之前一次也没有出现过，到了这里才第一次出现", what=(REQ, _tokens, '音高 "D6"（只算这个八度）、音名 "Db"（哪个八度都算）、本调级数 "1"；写 PAC（IAC、HC）是主调上的这种终止，按 plan 的句末算；写几个就是接连的进行，如 "4 3"'), lines=WHO,
       least=(.25, None, "短于几个四分音符的不算，默认十六分音符以下的装饰不算"),
       bad=[dict(key="C", chords="I | IV | V7 | I", form="A:8", v="3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - - .", claims=[("plan", "A", "a4:PAC a'4:PAC"), ("withhold", "A:5-8", "PAC")]), _two("1 2 3 5 | 4 3 2 1", "4 3 1 -", "4 3"), _two("1 2 3 5 | 4 3 2 1", "6 5 1 -", "7"), _two("1' 2 3 5", "1' - - -", "C5")],
       good=[dict(key="C", chords="I | IV | I | V | I | IV | V7 | I", v="3 5 3 1 | 4 6 4 - | 3 5 4 3 | 2 - - . | 3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - - .", claims=[("plan", "A", "a4:HC a'4:PAC"), ("withhold", "A:5-8", "PAC")]), _two("1 2 3 5 | 4 5 2 1", "4 3 1 -", "4 3"), _two("5 6 5 3", "2 - 1 -", "1"), _two("1 2 3 5", "1' - - -", "C5")], ear="停住")
def _(w, a, b, p):
    if not earliest(w, "withhold", p, a): return
    if p["what"].strip() in CLOSE:
        old, new = _closes(w, a, b, p["what"].strip())
        if not new: yield Hit(a, (), f"说主调的 {p['what']} 在这里第一次给出，这里的句末却没有")
        for t, q in old: yield Hit(t, (), f"句 {q} 在这里已经停在主调的 {p['what']} 上")
        return
    ts = [token(t) for t in p["what"].split()]; hit = {}
    for u, ls in units(w, p["lines"]):
        for n in steps(attacks(ls, 0, b), ts, p["least"]): hit.setdefault(n.beat >= a - E, []).append((n.beat, u, n))
    what = '→'.join(p["what"].split())
    if not hit.get(True): yield Hit(a, (), f"说在这里第一次给出 {what}，这里却没有")
    for t, u, n in sorted(hit.get(False, []), key=lambda x: x[0]): yield Hit(t, (u,), f"{u} 在这里已经给过 {what}（{nn(n)}，{n.dur:.3g} 拍）")


H = P("1 2 3 5", name="h")


def form_of(tag):
    ks = [z for z, k in (("倒影", "倒影"), ("逆行", "逆行")) if k in tag]; m = re.search(r"时值×([\d./]+)", tag)
    if m: f = m[1].split('/'); k = float(f[0]) / float(f[1] if len(f) > 1 else 1); ks += ["扩大"] if k > 1 else ["缩小"] if k < 1 else []
    return '+'.join(ks) or "原形"


@claim("entries", "起了名字的动机在这一段里几次进来：相隔几拍、用什么形态。只认 P(…, name=…) 和它的变形，适合越挤越近的对答、倒影与扩大的进入；赋格的紧接要查手写或守调改过的主题、是不是只在加厚，用 stretto", name=(REQ, None, '动机的名字，即 P("…", name="…") 里写的'), gaps=("", None, '相邻两次进来相隔几个四分音符，如 "8 4 2 1"；空 = 不核对'),
       forms=("", None, '依次是什么形态，如 "原形 倒影 扩大"；可写 原形 倒影 逆行 扩大 缩小，合用写 倒影+扩大；移高移低都算原形'),
       bad=[dict(form="A:3", v=H + ". . . . | . . . .", c=(P(". . . .") + H + ". . . .", dict(at="C4")), claims=[("entries", "A", "h", "2")]), dict(form="A:2", v=H + H, claims=[("entries", "A", "h", "4", "原形 倒影")]), dict(form="A:2", v="1 2 3 5 | 1 2 3 5", claims=[("entries", "A", "h", "4")])],
       good=[dict(form="A:4", v=H + H.inv() + H.aug(2), claims=[("entries", "A", "h", "4 4", "原形 倒影 扩大")]), dict(form="A:2", v=H + H.up(1), claims=[("entries", "A", "h", "4")])])
def _(w, a, b, p):
    es = sorted({(round(n.beat, 2), l.of or l.name, n.motif[2]) for l in w.lines for n in l.notes if a - E <= n.beat < b - E and n.motif and n.motif[0] == p["name"] and n.motif[1] == 0})
    if len(es) < 2:
        have = sorted({n.motif[0] for l in w.lines for n in l.notes if n.motif}); yield Hit(a, (), f"动机“{p['name']}”在这里只进来 {len(es)} 次，谈不上间隔" + (f"；谱里起了名字的动机：{'、'.join(have)}" if have else '；先用 P("…", name="…") 给动机起名，再用它的变形写谱')); return
    got = [y[0] - x[0] for x, y in zip(es, es[1:])]; want = [float(x) for x in str(p["gaps"]).split()]; say = ' '.join(f'{x:g}' for x in got)
    if want and len(want) != len(got): yield Hit(a, (), f"说好 {len(want) + 1} 次进来，实际 {len(es)} 次，间隔依次是 {say} 拍")
    for i, (x, y) in enumerate(zip(want, got)):
        if abs(x - y) > LATE: yield Hit(es[i + 1][0], (es[i + 1][1],), f"第 {i + 2} 次进来（{es[i + 1][1]}）离上一次 {y:g} 拍，说好是 {x:g} 拍；实际依次是 {say}"); break
    fs = p["forms"].split(); act = [form_of(e[2]) for e in es]; key = lambda x: sorted(x.split('+'))
    for t in {e[0] for e in es if len(fs) == len(es)}:                     # 同一刻进来的几个没有先后，按形态对
        i = [k for k, e in enumerate(es) if abs(e[0] - t) < LATE]; g = sorted(((act[k], es[k]) for k in i), key=lambda x: key(x[0])); h = sorted((fs[k] for k in i), key=key)
        for k, (x, e), y in zip(i, g, h): act[k], es[k], fs[k] = x, e, y
    if fs and len(fs) != len(act): yield Hit(a, (), f"说了 {len(fs)} 个形态，实际进来 {len(act)} 次：{' '.join(act)}")
    for i, (x, y) in enumerate(zip(fs, act)):
        if set(x.split('+')) != set(y.split('+')): yield Hit(es[i][0], (es[i][1],), f"第 {i + 1} 次进来（{es[i][1]}）是{y}，说好是{x}"); break


def pair(w, p):
    """"a+b" → 两条单声部线"""
    names = [x for x in re.split(r"[+\s]+", p["lines"]) if x]
    if len(names) != 2: raise YueError(f"lines 要写两条线，如 \"vn+vc\"，收到“{p['lines']}”")
    out = [ls for _, ls in units(w, ' '.join(names))]
    return names, [max(ls, key=lambda l: len(l.notes)) for ls in out]


@claim("meet", "两条线从不同的音走到同一个音上：在这一段里有一刻同时唱着同一个音高", lines=(REQ, None, '两条轨名，如 "va+vc"'), how=("unison", ("unison", "octave"), "unison 同一个音高；octave 隔着八度也算"),
       bad=[dict(v="3 2 1 -", c=("6, 7, 5, -", {}), claims=[("meet", "A", "v+c")]), dict(v="1 2 3 -", c=("1 2 3 -", {}), claims=[("meet", "A", "v+c")])], good=dict(v="3 2 1 -", c=("6, 7, 1 -", {}), claims=[("meet", "A", "v+c")]), ear="停住")
def _(w, a, b, p):
    names, (x, y) = pair(w, p); near = None
    for t in sorted({round(n.beat, 4) for l in (x, y) for n in l.notes if a - E <= n.beat < b - E}):
        m, n = x.at(t), y.at(t)
        if not m or not n: continue
        d = abs(m.midi - n.midi); d = abs((d + 6) % 12 - 6) if p["how"] == "octave" else d
        if near is None or d < near[0]: near = (d, t, m, n)
        q, r = (m.prev or m), (n.prev or n)
        if d < .3 and abs(q.midi - r.midi) > .3 and (q is not m or r is not n): return
    if near is None: yield Hit(a, tuple(names), "这一段里两条线没有同时响过"); return
    d, t, m, n = near
    yield Hit(t, tuple(names), f"{'、'.join(names)} 一直是同一个音，不是汇到一起" if d < .3 else f"两条线没有汇到一个音上，最近的一刻是 {nn(m)} 对 {nn(n)}")


@claim("partners", "两支旋律叠唱，各自都听得清：起音不能总撞在一起，每句开头的两个音不和对方挤在同一处", lines=(REQ, None, '两条轨名，如 "tpt+tb"'), most=(.7, None, "两条线同时起音最多占音少的那条的几成"),
       bad=dict(v="1 2 3 5 | 6 5 3 2", c=("3 4 5 7 | 1' 7 5 4", {}), claims=[("partners", "A", "v+c")]), good=dict(v=". . 1' [7 6] | 5 - . . | . . 6 [5 4] | 3 - . .", c=("1 3 . . | . [2 3] 4 2 | 1 6, . . | . [7, 1] 2 1", dict(at="C3")), claims=[("partners", "A", "v+c")]))
def _(w, a, b, p):
    names, (x, y) = pair(w, p); inside = lambda l: [n for n in l.notes if a - E <= n.beat < b - E]; X, Y = inside(x), inside(y)
    if min(len(X), len(Y)) < 4: yield Hit(a, tuple(names), "两条线都要有四个音以上，才谈得上叠唱"); return
    hits = lambda n, l: next((m for m in l if abs(m.beat - n.beat) < LATE), None); same = sum(hits(n, Y) is not None for n in X) / min(len(X), len(Y))
    if same > p["most"]: yield Hit(a, tuple(names), f"两条线有 {same:.0%} 的起音是同时的，听成一条加厚的线"); return
    for l, me, o in ((x, X, Y), (y, Y, X)):
        for ph in phrases(l):
            h = [n for n in ph[:2] if a - E <= n.beat < b - E]; c = [hits(n, o) for n in h]
            if len(h) == 2 and all(c) and all(abs(n.midi - m.midi) < 6.9 for n, m in zip(h, c)): yield Hit(h[0].beat, tuple(names), f"{l.name} 这一句开头的 {nn(h[0])} {nn(h[1])} 和对方的 {nn(c[0])} {nn(c[1])} 同时起、挤在五度以内，听不出是新的一句")


@claim("bars", "小节的安排正是说好的样子：拍号依次是这些，或每小节头上依次是这些音", meters=("", None, '依次的拍号，如 "5/4 4/4 3/4 2/4 1/4"'), heads=("", _tokens, '每小节第 1 拍上的音，如 "D C# C B"；写法同 withhold，一小节一个'), line=("", None, "哪一轨；空 = 主旋律"),
       bad=[dict(v="1 2 3 5 | 1 2 3 5", claims=[("bars", "A", "4/4 3/4")]), dict(v="1 2 3 5 | 7, 2 3 5", claims=[("bars", "A", dict(heads="C D"))])], good=[dict(v="1 2 3 5 | 1 2 3 5", claims=[("bars", "A", "4/4 4/4")]), dict(v="1 2 3 5 | 7, 2 3 5", claims=[("bars", "A", dict(heads="C B"))])])
def _(w, a, b, p):
    i0, i1 = w.bar_of(a), w.bar_of(b - .01) + 1; ms, hs = p["meters"].split(), p["heads"].split()
    if not ms and not hs: raise YueError("主张 bars 至少写 meters 或 heads 之一")
    for x, what in ((ms, "拍号"), (hs, "小节头的音")):
        if x and len(x) != i1 - i0: yield Hit(a, (), f"这里是 {i1 - i0} 小节，{what}写了 {len(x)} 个")
    for i, m in enumerate(ms[:i1 - i0]):
        if w.meters[i0 + i].text != m: yield Hit(w.bars[i0 + i], (), f"说好是 {m}，谱里是 {w.meters[i0 + i].text}"); break
    if not hs: return
    l = max(units(w, p["line"])[0][1], key=lambda l: len(l.notes)) if p["line"] else w.melody
    for i, h in enumerate(hs[:i1 - i0]):
        t = w.bars[i0 + i]; n = next((n for n in l.notes if abs(n.beat - t) < LATE), None)
        if n is None or not token(h)(n): yield Hit(t, (l,), f"说好 {l.name} 这小节头上是 {h}，" + (f"实际是 {nn(n)}" if n else "实际没有起音"))
