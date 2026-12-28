"""二十世纪以来的写法与律制：十二音、集合、有限移位、平行和声、音簇、复调性、相位与加法过程、频谱、镜像、等分律与纯律。

声明了才查写法（主张）；没声明的只查律制上必错的事。集合与音列的运算在 yue/sets.py。
主张里的 lines：""=各轨分别看；"a b"=只看这两轨、各自看；"a+b"=两轨合在一起当一个整体看。
"""
from __future__ import annotations
import bisect, math, re
from collections import Counter
from .core import CLAIMS, Hit, NAMES, REQ, claim, claimed, rule
from .. import sets as S
from ..grid import YueError, note_num
from ..theory import Key

LINES = ("", None, '哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看')
PITCHY = {"slide_in", "zhu", "scoop", "fall", "doit", "bend", "prebend", "release_bend", "meend", "vib", "shake", "kan", "yin", "nao", "cry", "trill", "glide", "chan", "hua"}


# ───────── 共用 ─────────
def units(w, lines="", drums=False):
    tr = {}
    for l in w.lines:
        if l.notes: tr.setdefault(l.of or l.name, []).append(l)
    if not str(lines).strip(): return [(k, v) for k, v in tr.items() if drums or not v[0].drums]
    out = []
    for u in str(lines).split():
        ls = []
        for x in u.split("+"):
            c = tr.get(x) or [l for l in w.lines if l.name == x and l.notes]
            if not c: raise YueError(f"主张里写的轨“{x}”没有音或不存在；有：{'、'.join(tr)}")
            ls += c
        out.append((u, ls))
    return out


def notes(ls, a, b): return sorted((n for l in ls for n in l.notes if a - 1e-6 <= n.beat < b - 1e-6), key=lambda n: (n.beat, n.midi))


def attacks(ls, a, b, tol=.02):
    """同时起音的音归一组：[(拍, [音])]"""
    out = []
    for n in notes(ls, a, b):
        if out and n.beat - out[-1][0] < tol: out[-1][1].append(n)
        else: out.append((n.beat, [n]))
    return out


def sonorities(ls, a, b):
    """每次起音那一刻正在响的全部音，从低到高"""
    out, on = [], []
    for t, g in attacks(ls, a, b):
        on = [n for n in on if n.end > t + .02] + g; out.append((t, sorted(on, key=lambda n: n.midi)))
    return out


def peaks(ls, a, b, k=2):
    """攒满了的纵响：一层层加进来的只看加完那一刻，少于 k 个不同音高的不看"""
    s = sonorities(ls, a, b)
    return [(t, g) for i, (t, g) in enumerate(s) if len({round(n.midi, 2) for n in g}) >= k and not (i + 1 < len(s) and {id(n) for n in g} < {id(n) for n in s[i + 1][1]})]


def harm(w, lines, a, b, k):
    """和声类主张看谁：各轨里自己就有 k 个音以上纵响的；一条都没有就把全部轨合起来"""
    us = units(w, lines)
    if str(lines).strip(): return us
    c = [u for u in us if peaks(u[1], a, b, k)]
    return c or [("全部", [l for _, v in us for l in v])]


def nm(m):
    """音高 → 音名，带音分"""
    c = round((m - round(m)) * 100); r = round(m); return f"{NAMES[r % 12]}{r // 12 - 1}" + (f"{c:+d}c" if c else "")
def pcn(ps): return " ".join(NAMES[int(p) % 12] for p in ps)
def pc(n): return int(math.floor(n.midi + .5)) % 12
def nn(n):
    """一个音的名字：知道拼写就照拼写（B–D# 不写成 B–Eb）"""
    if n.dia is None: return nm(n.midi)
    r = math.floor(n.midi + .5); a = r - 12 - 12 * (n.dia // 7) - (0, 2, 4, 5, 7, 9, 11)[n.dia % 7]; c = round((n.midi - r) * 100)
    return "CDEFGAB"[n.dia % 7] + ("#" * a or "b" * -a) + str(n.dia // 7) + (f"{c:+d}c" if c else "") if abs(a) < 3 else nm(n.midi)
def names(g): return " ".join(nn(n) for n in g)
def pitch_of(x):
    """"C2"、"C2+14c"、36、"65.4Hz"、"D4/Eb4"（两音正中）→ 半音数"""
    if isinstance(x, (int, float)): return float(x)
    t = str(x).strip(); m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[Hh][Zz]", t)
    if m: return 69 + 12 * math.log2(float(m[1]) / 440)
    if "/" in t: a, b = t.split("/"); return (pitch_of(a) + pitch_of(b)) / 2
    m = re.fullmatch(r"([A-Ga-g][#b]*-?\d)([+-]\d+(?:\.\d+)?c)?", t)
    if m: return note_num(m[1]) + float((m[2] or "0c")[:-1]) / 100
    try: return float(t)
    except ValueError: raise YueError(f"音高“{x}”写成 C2、C2+14c、36 或 65.4Hz") from None


def hz(m): return 440 * 2 ** ((m - 69) / 12)
def still(n): return not n.slur and not any(m[0] in PITCHY for m in n.marks)
def gap(d): return abs(d - 12 * round(d / 12))
nothing = lambda what: Hit(None, (), f"这一段里没有{what}，主张无从谈起")


# ───────── 十二音与集合 ─────────
def _walk(gs, i0, X, split, free, k0=0):
    """从第 i0 组起照 X 的次序走 → (走到第几号, 停在第几组, 走完没有)"""
    size = split or len(X); seg = [X[i:i + size] for i in range(0, len(X), size)]
    seen = set(X[:k0]); ptr = [max(0, min(size, k0 - i * size)) for i in range(len(seg))]; hist = [set(X[max(0, k0 - 2):k0])]
    g = i0
    while g < len(gs) and len(seen) < len(X):
        p = gs[g]; new = p - seen; old = p & seen
        if old and not (free or split) and not old <= set().union(*hist[-2:]): return len(seen), g, False
        if new - set(X): return len(seen), g, False
        for j, q in enumerate(seg):
            t = new & set(q)
            if t != set(q[ptr[j]:ptr[j] + len(t)]): return len(seen), g, False
        for j, q in enumerate(seg): ptr[j] += len(new & set(q))
        seen |= new
        if not hist or hist[-1] != p: hist.append(p)
        g += 1
    return len(seen), g, len(seen) == len(X)


def statements(gs, forms, split=0, free=False):
    """把起音组切成一次次音列陈述。forms：[[(名, 音级表)…]…]，每次陈述可用的形式（循环）→ [(名, 音级表, 起组, 止组, 走到几号, 停因)]"""
    g, out, prev = 0, [], []
    while g < len(gs):
        best = None
        for name, X in forms[len(out) % len(forms)]:
            for k in range(0, min(6, len(X) - 1) + 1):
                if k and (not prev or prev[-k:] != X[:k]): continue
                n, h, ok = _walk(gs, g, X, split, free, k)
                key = (ok, h == len(gs), h, -k)
                if best is None or key > best[0]: best = (key, name, X, n, h, ok)
        _, name, X, n, h, ok = best
        if not ok and prev and gs[g] <= set(prev[-3:]) and h < len(gs): g += 1; continue       # 陈述完了又重复末尾几个音
        out.append((name, X, g, h, n, None if ok else "断" if h >= len(gs) else "错"))
        if not ok: break
        prev = X; g = h
    return out


@claim("row", "十二音（或任意长度的）音列：每个声部的音级次序必须是所列音列的 P/I/R/RI 某一移位，一次走完再接下一次。"
       "同音紧接重复、颤音、两音摆动不算违例；同时起音的几个音不分先后，但次序号要相连；前一次的末几音可兼作下一次的头几音",
       row=(REQ, None, '音列本身："0 1 6 7 t e 5 4 3 2 9 8"（0=C）或 "E F G Db …"'), form=("", None, '用到的形式，按陈述次序："P4 I10"；空 = 48 式里任一'), lines=LINES,
       split=(0, (0, 2, 3, 4, 6), "把音列切成几音一段、各段可以同时进行（分割）；0 = 不切"), repeat=(False, (False, True), "一次陈述内可以回头反复已出现的音（固定音型）"),
       cut=(False, (False, True), "末尾故意断在半路"), combo=(0, (0, 3, 4, 6), "几条线同位的几音一段合起来凑满十二音（6 = 六音组合性，两条线）"), derived=(0, (0, 2, 3, 4, 6), "音列本身由几音的同一集合类派生"),
       bad=[dict(key="C chromatic", a="[1 2 7] [8 11 12] [6 4 5] [3 10 9]", claims=[("row", "A", "0 1 6 7 t e 5 4 3 2 9 8")]),
            dict(key="C", a="[1 2 6] [7 5, 4] [3 2 1] [5 6 7]", claims=[("row", "A", "0 1 6 7 t e 5 4 3 2 9 8")]),
            dict(key="C chromatic", a="1 2 7 8 | 1 2 7 8", claims=[("row", "A", "0 1 6 7 t e 5 4 3 2 9 8")]),
            dict(key="C chromatic", a="[1 2 3] [4 5 6] [7 8 9] [10 11 12]", b="[4 5 6] [7 8 9] [10 11 12] [1 2 3]", claims=[("row", "A", "0 1 2 3 4 5 6 7 8 9 t e", dict(combo=6))]),
            dict(key="C chromatic", a="[12 11 3] [4 8 7] [9 1 6] [5 2 10]", claims=[("row", "A", "e t 2 3 7 6 8 0 5 4 1 9", dict(derived=3))])],
       good=[dict(key="C chromatic", a="[1 1 2] [7 8 11] [12 6 5] [4 3 [10 9]]", claims=[("row", "A", "0 1 6 7 t e 5 4 3 2 9 8")]),
             dict(key="C chromatic", a="E5 [F5 G5] [Db5 Gb5] [Eb5 Ab5] | [D5 B4] [C5 A4] Bb4 . | Bb4 [A4 G4] [Db5 Ab4] [B4 F#4] | [C5 Eb5] [D5 F5] E5 .", claims=[("row", "A", "E F G Db Gb Eb Ab D B C A Bb", "P4 I10")]),       # 勋伯格 op.25 的列
             dict(key="C chromatic", a="(E4 F4 G4 Db4) - (Gb4 Eb4 Ab4 D4) - | (B3 C4 A3 Bb3) - - -", claims=[("row", "A", "E F G Db Gb Eb Ab D B C A Bb")]),
             dict(key="C chromatic", a="E5 F5 G5 Db5", b="[Gb3 Eb3] Ab3 [D3 B2] [C3 [A2 Bb2]]", claims=[("row", "A", "E F G Db Gb Eb Ab D B C A Bb", dict(lines="a+b", split=4))]),
             dict(key="C chromatic", a="[1 2 3] [4 5 6] [7 8 9] [10 11 12]", b="[7 8 9] [10 11 12] [1 2 3] [4 5 6]", claims=[("row", "A", "0 1 2 3 4 5 6 7 8 9 t e", dict(combo=6))]),
             dict(key="C chromatic", a="B4 Bb4 D5 Eb5 | G4 F#4 G#4 E4 | F4 C5 C#5 A4", claims=[("row", "A", "e t 2 3 7 6 8 4 5 0 1 9", dict(derived=3))])])                                 # 韦伯恩 op.24 的列
def _(w, a, b, p):
    X = S.series(p["row"]); sp = p["split"]
    if p["derived"]:
        k = p["derived"]; cs = [S.forte(x) for x in S.segments(X, k)]
        if len(X) % k or len(set(cs)) > 1: yield Hit(a, (), f"不是派生音列：每 {k} 音一段依次是 {'、'.join(cs)}，要同一类才算")
    if p["form"]: forms = [[(f.upper(), S.row_form(X, f))] for f in str(p["form"]).split()]
    else: forms = [list(S.row_forms(X).items())]
    got = []
    for name, ls in units(w, p["lines"]):
        ns = notes(ls, a, b)
        if not ns: continue
        off = next((n for n in ns if abs(n.midi - round(n.midi)) > .3), None)
        if off: yield Hit(off.beat, (name,), f"{nn(off)} 是微分音，不属于十二音列"); continue
        gs = attacks(ls, a, b); st = statements([{pc(n) for n in g} for _, g in gs], forms, sp, p["repeat"]); got.append((name, st))
        k = w.key_at(ns[0].beat).scale; miss = set(X) - {pc(n) for n in ns}
        tip = f"。{name} 里始终没有 {pcn(sorted(miss))}：音列要写在半音阶里（key=\"C chromatic\"）或写绝对音名，现在的调是 {w.key_at(ns[0].beat).name}" if miss and len(k.steps) < 12 else ""
        for i, (f, Y, g0, g1, n, why) in enumerate(st, 1):
            if why == "错": yield Hit(gs[g1][0], (name,), f"第 {i} 次陈述最接近 {f}，第 {n + 1} 号音应是 {pcn(Y[n:n + 1])}，写的是 {names(gs[g1][1])}（{f} = {pcn(Y)}）{tip}")
            elif why == "断" and not p["cut"]: yield Hit(gs[g0][0], (name,), f"第 {i} 次陈述（{f}）只走到第 {n} 号音就没了，还缺 {pcn(Y[n:])}；补齐，或声明 cut=True{tip}")
    if not got: yield nothing("音")
    if p["combo"] and got:
        k = p["combo"]; need = 12 // k
        if len(got) != need: yield Hit(a, (), f"{k} 音一段的组合性要 {need} 条线，这里有 {len(got)} 条"); return
        segs = [[Y[i:i + k] for _, Y, *_, why in st if why is None for i in range(0, len(Y), k)] for _, st in got]
        for j, t in enumerate(zip(*segs)):
            u = set().union(*map(set, t))
            if len(u) < 12: yield Hit(a, tuple(n for n, _ in got), f"第 {j + 1} 段合起来只有 {len(u)} 个音级，缺 {pcn(sorted(set(range(12)) - u))}；与 P{X[0]} 能组合的形式：{' '.join(S.combinatorial(X)) or '无'}")


@claim("setclass", "这里的音属于某个集合类。of：all=这一段全部音合起来；chord=每个纵响；line=每条线由它的片段连成；mix=和弦与旋律都由它构成",
       set=(REQ, None, '"0146"、"4-Z15" 或音级表'), of=("all", ("all", "chord", "line", "mix"), "看哪一维"), rel=("=", ("=", "sub", "super"), "= 正好是；sub 是它的子集；super 包含它"),
       lines=LINES, min=(0.0, None, "至少多大比例符合；默认 all/chord 要全部，line/mix 要六成的音"),
       bad=[dict(key="C chromatic", a="(1 2 5 8) - - -", claims=[("setclass", "A", "0146")]), dict(key="C chromatic", a="[1 3 5] [6 8 10] [12 1' 3'] .", claims=[("setclass", "A", "014", "line")])],
       good=[dict(key="C chromatic", a="(1 2 5 7) - - -", claims=[("setclass", "A", "4-Z15")]), dict(key="C chromatic", a="[1 2 5] [4 5 8] [6 9 10] [12 8 9]", claims=[("setclass", "A", "014", "line")]),
             dict(key="C chromatic", a="(1 2 7) (3 8 9) (6 7 12) (5 11 12)", claims=[("setclass", "A", "016", "chord")])])
def _(w, a, b, p):
    X = S.set_class(p["set"]); k = len(X); nmX = f"{S.show(X)}（{S.forte(X)}）"; seen = False
    test = {"=": lambda q: S.set_class(q) == X, "sub": lambda q: S.contains(X, q), "super": lambda q: S.contains(q, X)}[p["rel"]]
    say = lambda q: f"{pcn(sorted(q))} 是 {S.show(S.set_class(q))}（{S.forte(q)}）"
    us = units(w, p["lines"]); lim = p["min"] or (1.0 if p["of"] in ("all", "chord") else .6)
    if p["of"] == "all":
        ns = [n for _, ls in us for n in notes(ls, a, b)]
        if not ns: yield nothing("音"); return
        q = {pc(n) for n in ns}
        if not test(q): yield Hit(a, (), f"声称 {nmX}，实际 {say(q)}")
        return
    if p["of"] == "chord":
        for u, ls in harm(w, p["lines"], a, b, 3):
            c = [(t, {pc(n) for n in g}) for t, g in peaks(ls, a, b, 3)]; seen |= bool(c); bad = [(t, q) for t, q in c if not test(q)]
            if c and 1 - len(bad) / len(c) < lim: yield from (Hit(t, (u,), f"声称 {nmX}，这个和弦 {say(q)}") for t, q in bad[:6])
        if not seen: yield nothing("三音以上的和弦")
        return
    for u, ls in us:
        ok, tot, cnt = set(), set(), Counter()
        for l in ls:
            z = notes([l], a, b); ns = [n for i, n in enumerate(z) if not i or n.midi != z[i - 1].midi]; tot |= {id(n) for n in ns}
            for i in range(len(ns) - k + 1):
                q = {pc(n) for n in ns[i:i + k]}
                if len(q) == k:
                    cnt[S.set_class(q)] += 1
                    if test(q): ok |= {id(n) for n in ns[i:i + k]}
        if p["of"] == "mix":
            for t, g in peaks(ls, a, b, 3):
                if test({pc(n) for n in g}): ok |= {id(n) for n in g}
        if len(tot) >= k:
            seen = True
            if len(ok & tot) / len(tot) < lim: yield Hit(a, (u,), f"声称材料出自 {nmX}，只有 {len(ok & tot)}/{len(tot)} 个音落在它的片段里；这条线里最多的是 " + "、".join(f"{S.show(c)}×{n}" for c, n in cnt.most_common(3)))
    if not seen: yield nothing(f"够 {k} 个音的线")


@claim("mlt", "有限移位调式：音全在梅西安第 1–7 调式（1=全音阶，2=八声音阶）或增音阶等的某一个移位里；弱位短时值的级进外音不算",
       mode=(REQ, None, "1–7，或 whole_tone、octatonic、augmented…"), on=("", None, "移位：起始音名，如 D；空 = 自动认"), lines=LINES,
       bad=[dict(key="C messiaen2", a="(1 3 5) - (2 4 6) - | (3 5 7) - D4 -", claims=[("mlt", "A", 2)]), dict(key="C", a="1 2 3 -", claims=[("mlt", "A", 1)])],
       good=[dict(key="C messiaen2", a="(1 3 5) - (2 4 6) - | (3 5 7) - - -", claims=[("mlt", "A", 2)]), dict(key="C messiaen3", a="1 2 3 4 | 5 6 7 8", claims=[("mlt", "A", 3, "C")]),
             dict(key="C whole_tone", a="(1 3 5) (2 4 6) (3 5 1') -", b="Bb3 - - -", claims=[("mlt", "A", 1)])])
def _(w, a, b, p):
    m = S.mlt(p["mode"]); T = S.transpositions(m); ns = [n for _, ls in units(w, p["lines"]) for n in notes(ls, a, b)]
    if not ns: yield nothing("音"); return
    sets = [{(x + t) % 12 for x in m} for t in range(T)]; t0 = pitch_of(p["on"] + "4") % 12 % T if p["on"] else max(range(T), key=lambda t: sum(n.dur for n in ns if pc(n) in sets[t] and abs(n.midi - round(n.midi)) < .3))
    s = sets[int(t0)]; used = {pc(n) for n in ns}
    def passing(n):
        q = [x for x in (n.prev, n.next) if x is not None]
        return not n.line.poly and n.dur < .5 and n.strength > 1 and len(q) == 2 and all(abs(x.midi - n.midi) <= 2 for x in q)
    for n in ns:
        if (pc(n) not in s or abs(n.midi - round(n.midi)) > .3) and not passing(n): yield Hit(n.beat, (n.line,), f"{nn(n)} 不在这个移位（{pcn(sorted(s))}）里")
    need = math.ceil(.6 * len(s))
    if len(used & s) < need: yield Hit(a, (), f"只用到 {pcn(sorted(used & s))}，太少，分不出是不是这个调式；至少用到 {need} 个音级")


@claim("nonretrograde", "非逆行节奏：每条线的时值序列（含休止）正着读、倒着读一样", lines=LINES,
       bad=dict(key="C", meter="21/16", a="[1@3 2@2 3@3 4@5 5@3 4@3 1@2]", claims=[("nonretrograde", "A")]),
       good=[dict(key="C", meter="21/16", a="[1@3 2@2 3@3 4@5 5@3 4@2 1@3]", claims=[("nonretrograde", "A")]), dict(key="C", a="[1 . 2 -] [- . 3 .] .", meter="3/4", claims=[("nonretrograde", "A")])])
def _(w, a, b, p):
    seen = False
    for u, ls in units(w, p["lines"]):
        q = []; end = None
        for t, g in attacks(ls, a, b):
            if end is not None and t - end > 1e-3: q.append((t, -(t - end)))
            end = max(n.end for n in g); q.append((t, end - t))
        if len(q) < 3: continue
        seen = True
        for i in range(len(q) // 2):
            x, y = q[i][1], q[-1 - i][1]
            if abs(x - y) > 2e-3:
                yield Hit(q[-1 - i][0], (u,), f"倒数第 {i + 1} 个时值 {abs(y):.4g} 拍{'（休止）' if y < 0 else ''}，与正数第 {i + 1} 个 {abs(x):.4g} 拍{'（休止）' if x < 0 else ''} 不等；全列 {' '.join(f'{v:.3g}' for _, v in q)}"); break
    if not seen: yield nothing("三个以上的时值")


@claim("serial", "整体序列：同一个音级（或同一个音高）每次出现都用同样的时值、力度、奏法", by=("pc", ("pc", "pitch"), "映射的键：音级，或具体音高（《时值与力度的模式》那种）"),
       of=("dur vel", None, '序列化了哪几项："dur vel art" 任选'), lines=LINES,
       bad=dict(key="C chromatic", a="1{v .3}@1 2{v .5}@2 4{v .7}@3 1{v .8}@1 2{v .5}@2 4{v .7}@3", meter="12/8", claims=[("serial", "A")]),
       good=dict(key="C chromatic", a="1{v .3}@1 2{v .5}@2 4{v .7}@3 1{v .3}@1 2{v .5}@2 4{v .7}@3", meter="12/8", claims=[("serial", "A")]))
def _(w, a, b, p):
    what = str(p["of"]).split(); F = dict(dur=("时值", lambda n: round(n.dur, 3), .016), vel=("力度", lambda n: round(n.vel, 3), .03), art=("奏法", lambda n: " ".join(sorted(m[0] for m in n.marks)) or "平", None))
    if not what or set(what) - set(F): raise YueError(f"serial 的 of 只能由 dur vel art 组成，收到“{p['of']}”")
    for u, ls in units(w, p["lines"]):
        ns = notes(ls, a, b)
        for k in what:
            zh, f, tol = F[k]; m, bad = {}, None
            for n in ns:
                key = pc(n) if p["by"] == "pc" else round(n.midi, 2); v = f(n); o = m.setdefault(key, v)
                if (o != v if tol is None else abs(o - v) > tol): yield Hit(n.beat, (u,), f"{nn(n)} 的{zh}先是 {o}，这里是 {v}"); bad = 1; break
            if ns and not bad and len(set(m.values())) < 3: yield Hit(a, (u,), f"{zh}总共只有 {len(set(m.values()))} 种取值，谈不上序列")


@claim("cycle", "音程循环：这条线相邻两音（或和弦根音）始终相隔同一个音程级", n=(REQ, (1, 2, 3, 4, 5, 6), "音程级：1 半音 2 全音 3 小三 4 大三 5 四五度 6 三全音"), of=("line", ("line", "root"), "看旋律音还是和弦根音"), lines=LINES,
       bad=dict(key="C chromatic", a="1 5 9 12", claims=[("cycle", "A", 4)]), good=[dict(key="C chromatic", a="1 5 9 1'", claims=[("cycle", "A", 4)]), dict(chords="C Eb F# A", a="C5 G4 C#5 C#5", claims=[("cycle", "A", 3, "root")])])
def _(w, a, b, p):
    if p["of"] == "root": seqs = [("和弦根音", [(t, c.root_pc % 12, c.symbol) for t, e, c in w.chords if a - 1e-6 <= t < b - 1e-6 and c.root_pc is not None])]
    else: seqs = [(u, [(n.beat, n.midi, nn(n)) for l in ls for n in notes([l], a, b)]) for u, ls in units(w, p["lines"])]
    seen = False
    for u, q in seqs:
        q = [x for i, x in enumerate(q) if not i or x[1] != q[i - 1][1]]; seen |= len(q) > 2
        for x, y in zip(q, q[1:]):
            d = round(y[1] - x[1]) % 12; d = min(d, 12 - d)
            if d != p["n"]: yield Hit(y[0], (u,), f"{x[2]}→{y[2]} 是音程级 {d}，循环在这里断了"); break
    if not seen: yield nothing("三个以上不同的音")


@claim("acentric", "没有中心音：没有哪个音级在时值上独大", lines=LINES,
       bad=dict(key="C chromatic", a="1 - 2 1 | 7 1 - - | 1 - 4 1 | 6 1 - - | [1 2 1 4] 1 1 5 | [3 1] [2 1] 1 -", claims=[("acentric", "*")]),
       good=dict(key="C chromatic", a="[1 2 7 8] [11 12 6 5] [4 3 10 9] [2 7 8 11] | [12 6 5 4] [3 10 9 1] [7 8] [1 2]", claims=[("acentric", "*")]))
def _(w, a, b, p):
    c = Counter(); k = 0
    for _, ls in units(w, p["lines"]):
        for n in notes(ls, a, b): c[pc(n)] += n.dur; k += 1
    if k < 24: yield Hit(a, (), f"只有 {k} 个音，看不出有没有中心；至少 24 个"); return
    (x, d), (_, e) = (c.most_common(2) + [(0, 0)])[:2]
    if d > .2 * sum(c.values()) and d >= 1.8 * e: yield Hit(a, (), f"{NAMES[x]} 占了总时值的 {d / sum(c.values()):.0%}，是第二名的 {d / max(e, 1e-6):.1f} 倍，听起来就是中心音")


# ───────── 和声写法 ─────────
def _idx(key, m):
    """音在本调音阶里是第几个（跨八度连续编号）；不在音阶里返回 None"""
    sc = key.scale; o, r = divmod(m - 60 - key.tonic_pc + .4, sc.period); r -= .4
    i, d = min(enumerate(abs(r - s) for s in sc.steps), key=lambda x: x[1])
    return int(o) * len(sc.steps) + i if d < .4 else None


@claim("planing", "平行和声：和弦整块平移。exact=各声部移动同样的半音；diatonic=各声部沿音阶移动同样的级数；mixed=同向移动、各声部相差不过两个半音，个别声部可以不动",
       how=(REQ, ("exact", "diatonic", "mixed"), "哪一种平行"), lines=LINES,
       bad=[dict(key="C", a="(1 3 5) (2 4 6) (3 6 1') (4 6 1')", claims=[("planing", "A", "diatonic")]), dict(key="C", a="(1 3 5) (2 4 6) (3 5 7) -", claims=[("planing", "A", "exact")])],
       good=[dict(key="C", a="(1 3 5) (2 4 6) (3 5 7) (2 4 6)", claims=[("planing", "A", "diatonic")]), dict(key="C chromatic", a="(1 5 8 11) (3 7 10 1') (5 9 12 3') -", claims=[("planing", "A", "exact")]),
             dict(key="C whole_tone", a="(1 3 5) (2 4 6) (3 5 1') -", claims=[("planing", "A", "diatonic")]), dict(key="C", a="1' 2' 3' -", b="6 7 1' -", c="4 5 6 -", claims=[("planing", "A", "diatonic", dict(lines="a+b+c"))])])
def _(w, a, b, p):
    seen = False
    for u, ls in harm(w, p["lines"], a, b, 2):
        gs = [(t, sorted(g, key=lambda n: n.midi)) for t, g in attacks(ls, a, b)]
        for (t0, x), (t, y) in zip(gs, gs[1:]):
            if len(x) < 2 and len(y) < 2: continue
            if len(x) != len(y): yield Hit(t, (u,), f"和弦从 {len(x)} 个音变成 {len(y)} 个音：{names(x)} → {names(y)}；平行和声的声部数不变，旋律另放一轨"); continue
            d = [round(n.midi - m.midi, 2) for m, n in zip(x, y)]
            if not any(d): continue
            seen = True
            if p["how"] == "exact": ok = max(d) - min(d) <= .05
            elif p["how"] == "mixed": ok = (min(d) >= 0 or max(d) <= 0) and max(d) - min(d) <= 2.05 or 0 in d and (min(d) >= 0 or max(d) <= 0)
            else:
                k0, k1 = w.key_at(t0), w.key_at(t); i, j = [_idx(k0, n.midi) for n in x], [_idx(k1, n.midi) for n in y]
                out = [nn(n) for n, v in zip(x + y, i + j) if v is None]
                if out: yield Hit(t, (u,), f"{'、'.join(out)} 不在调内；沿音阶平行只用音阶里的音"); continue
                d = [q - r for q, r in zip(j, i)]; ok = k0.scale != k1.scale or k0.tonic_pc != k1.tonic_pc or len(set(d)) == 1
            if not ok: yield Hit(t, (u,), f"{names(x)} → {names(y)}：从低到高各移 {'、'.join(f'{v:+g}' for v in d)}{'级' if p['how'] == 'diatonic' else ' 半音'}，不平行")
    if not seen: yield nothing("会动的和弦")


DIA = [{(k + x) % 12 for x in (0, 2, 4, 5, 7, 9, 11)} for k in range(12)]
PEN = [{(k + x) % 12 for x in (0, 2, 4, 7, 9)} for k in range(12)]


@claim("cluster", "音簇：纵响里相邻的音一个挨一个，中间没有缝。any=相邻不超过全音；chromatic=全是半音；diatonic=同一自然音阶里相邻；pentatonic=黑键一类五声里相邻；quarter=四分音",
       how=("any", ("any", "chromatic", "diatonic", "pentatonic", "quarter"), "哪一种簇"), n=(3, None, "至少几个音"), by=("", ("", "fingers", "palm", "forearm"), "键盘怎么按：手指每手至多 5 键、手掌约一个八度、前臂约两个八度"), lines=LINES,
       bad=[dict(key="C", a="(3 5 7) - - -", claims=[("cluster", "A")]), dict(key="C", a="(1 2 3 4) - - -", claims=[("cluster", "A", "chromatic")]), dict(key="C chromatic", a="(1 2 3 4 5 6 7 8 9 10 11 12) - - -", claims=[("cluster", "A", "chromatic", dict(by="fingers"))])],
       good=[dict(key="C chromatic", a="(1 2 3 4 5) - - -", claims=[("cluster", "A", "chromatic")]), dict(key="C", a="(1 2 3 4 5) - - -", claims=[("cluster", "A", "diatonic")]), dict(key="Gb gong", a="(1 2 3 5 6) - - -", claims=[("cluster", "A", "pentatonic")]),
             dict(key="C chromatic", v1="1 - - -", v2=". 5 - -", v3=". . (2 3 4) -", claims=[("cluster", "A", "chromatic", dict(lines="v1+v2+v3"))])])
def _(w, a, b, p):
    seen = False; lim = dict(any=2, chromatic=1, diatonic=2, pentatonic=3, quarter=.5)[p["how"]]
    for u, ls in harm(w, p["lines"], a, b, p["n"]):
        for t, g in peaks(ls, a, b, p["n"]):
            seen = True; ms = sorted({round(n.midi, 2) for n in g}); q = {pc(n) for n in g}
            hole = next(((x, y) for x, y in zip(ms, ms[1:]) if y - x > lim + .05), None)
            if hole: yield Hit(t, (u,), f"{names(g)}：{nm(hole[0])} 与 {nm(hole[1])} 之间差 {hole[1] - hole[0]:g} 个半音，有缝")
            elif p["how"] in ("diatonic", "pentatonic") and not any(q <= s for s in (DIA if p["how"] == "diatonic" else PEN)): yield Hit(t, (u,), f"{names(g)} 不出自同一个{'自然' if p['how'] == 'diatonic' else '五声'}音阶")
            span = ms[-1] - ms[0]
            if p["by"] == "fingers" and len(ms) > 10: yield Hit(t, (u,), f"{len(ms)} 个键，十指按不下；声明 by=\"palm\" 或 \"forearm\"")
            if p["by"] == "palm" and span > 25: yield Hit(t, (u,), f"跨 {span:g} 半音，两只手掌盖不住（各约一个八度）")
            if p["by"] == "forearm" and span > 50: yield Hit(t, (u,), f"跨 {span:g} 半音，两条前臂盖不住（各约两个八度）")
    if not seen: yield nothing(f"{p['n']} 个音以上的纵响")


@claim("quartal", "四度（或五度）叠置：纵响按四度叠起来。转位（四度变二度、五度）和 So What（三个四度加顶上一个大三度）都算；能听成三度叠置的不算",
       how=("quartal", ("quartal", "quintal"), "四度叠还是五度叠"), lines=LINES,
       bad=[dict(key="D dorian", a="(1 3 5 7) - - -", claims=[("quartal", "A")]), dict(key="C", a="(1 5 2') (1 4 7) - -", claims=[("quartal", "A", "quintal")])],
       good=[dict(key="D dorian", a="(1 4 7 3') (2 5 1' 4') - -", claims=[("quartal", "A")]), dict(key="D dorian", a="(2, 5, 1 4 6) - (1, 4, 7, 3 5) -", claims=[("quartal", "A")]),       # So What
             dict(key="C", a="(1 2 5) (1 4 5) - -", claims=[("quartal", "A")]), dict(key="C", a="(1 5 2' 6') - - -", claims=[("quartal", "A", "quintal")])])
def _(w, a, b, p):
    seen = False
    for u, ls in harm(w, p["lines"], a, b, 3):
        for t, g in peaks(ls, a, b, 3):
            ms = sorted({round(n.midi) for n in g}); q = sorted({m % 12 for m in ms})
            if len(q) < 3: continue
            seen = True; d = [y - x for x, y in zip(ms, ms[1:])]
            if p["how"] == "quintal": ok = sum(x % 12 in (6, 7, 8) for x in d) * 2 > len(d) and any(x % 12 == 7 for x in d)
            else:
                four = sum(x % 12 in (5, 6) for x in d); chain = [(q0 * 5) % 12 for q0 in q]           # 乘 5 把四度变成半音：连成一串就是纯四度叠
                pack = min((max((c - s) % 12 for c in chain)) for s in chain) == len(chain) - 1
                ok = four * 2 > len(d) and any(x % 12 == 5 for x in d) or pack and all(x % 12 in (0, 2, 5, 7, 10) for x in d)
            if not ok: yield Hit(t, (u,), f"{names(g)}：相邻音程 {' '.join(map(str, d))} 半音，不是{'四' if p['how'] == 'quartal' else '五'}度叠置" + ("，听起来是三度叠的和弦" if sum(x in (3, 4) for x in d) * 2 >= len(d) else ""))
    if not seen: yield nothing("三个音级以上的纵响")


SEVEN = [{(k + x) % 12 for x in s} for k in range(12) for s in ((0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 11), (0, 2, 3, 5, 7, 9, 11), (0, 2, 4, 5, 7, 8, 11))]


@claim("polytonal", "复调性：两层以上同时各在各的调里，合起来不能归成一个调", keys=(REQ, None, '哪轨在什么调："rh=C major; lh=F# major"'),
       bad=[dict(key="C chromatic", a="1 3 5 8 | 5 3 1 -", b="(8 12 3') - (1 5 8) - | (8 12 3') - (8 12 3') -", claims=[("polytonal", "A", "a=C major; b=G major")]), dict(key="C chromatic", a="1 3 5 8", b="(8 12 3') - - -", claims=[("polytonal", "A", "a=C major; b=F# major")])],
       good=[dict(key="C chromatic", a="1 3 5 8 | 5 3 1 -", b="(7 11 2') - (12 4' 7') - | (2 6 9) - (7 11 2') -", claims=[("polytonal", "A", "a=C major; b=F# major")]),
             dict(key="C chromatic", a="[1 5 8 1'] [8 5 8 5] 1 .", b="[7, 11, 2 7] [2 11, 2 11,] 7, .", claims=[("polytonal", "A", dict(keys="a=C major; b=F# major"))])])       # 彼得鲁什卡和弦
def _(w, a, b, p):
    kv = p["keys"] if isinstance(p["keys"], dict) else dict(x.split("=", 1) for x in str(p["keys"]).split(";") if "=" in x)
    if len(kv) < 2: raise YueError('polytonal 至少写两层：keys="rh=C major; lh=F# major"')
    L = []
    for name, k in kv.items():
        u, ls = units(w, name.strip())[0]; k = Key.parse(k.strip()); L.append((u, k, {round(x) % 12 for x in k.pcs()}, notes(ls, a, b)))
    for u, k, s, ns in L:
        if not ns: yield nothing(f"轨 {u} 的音"); return
        tot = sum(n.dur for n in ns); out = [n for n in ns if pc(n) not in s]
        if sum(n.dur for n in out) > .1 * tot: yield Hit(out[0].beat, (u,), f"声称 {k.name}，调外音占 {sum(n.dur for n in out) / tot:.0%}（{pcn(sorted({pc(n) for n in out}))}）")
        other = set.intersection(*[t for v, _, t, _ in L if v != u]); own = sum(n.dur for n in ns if pc(n) not in other)
        if own < .1 * tot: yield Hit(a, (u,), f"几乎没有碰到 {k.name} 有而别的层没有的音（{pcn(sorted(s - other))}），听不出是另一个调")
    al = [n for *_, ns in L for n in ns]; tot = sum(n.dur for n in al)
    m, d = max(((s, sum(n.dur for n in al if pc(n) in s)) for s in SEVEN), key=lambda x: x[1])
    if d >= .92 * tot: yield Hit(a, tuple(u for u, *_ in L), f"两层合起来 {d / tot:.0%} 都落在同一个七声音阶（{pcn(sorted(m))}）里，听成一个调；换远一点的调，或让两层都唱出各自的特征音")
    if not any(x.beat < y.end - 1e-6 and y.beat < x.end - 1e-6 for x in L[0][3] for y in L[1][3]): yield Hit(a, (), "两层没有同时响过")


@claim("mirror", "镜像和声：每个纵响以轴为镜面上下对称。real=半音对称（八度也对应）；pc=只看音级；tonal=沿音阶的级数对称。给 lag 时改查两条线：b 比 a 晚 lag 拍、逐音倒影",
       axis=("", None, '轴："D4"、"D4/Eb4"（两音正中）；空 = 各和弦以自己的中心为轴；写了 lag 时必填'), how=("real", ("real", "pc", "tonal"), "哪种对称"), lag=(0.0, None, "镜像卡农晚几拍（四分音符）"), lines=LINES,
       bad=[dict(key="C chromatic", a="(1 5 8 12) - (3 7 9 12) -", claims=[("mirror", "A")]), dict(key="C chromatic", a="A4 C5 B4 -", b="A4 F#4 G#4 -", claims=[("mirror", "A", "A4", dict(lines="a+b"))])],
       good=[dict(key="C chromatic", a="(1 5 8 12) - (3 6 7 10) -", claims=[("mirror", "A")]), dict(key="C chromatic", a="A4 C5 B4 -", b="A4 F#4 G4 -", claims=[("mirror", "A", "A4", dict(lines="a+b"))]),
             dict(key="C chromatic", a="A5 C6 B5 -", b="A4 F#4 G4{harmonic 2} -", c="A3 - - -", claims=[("mirror", "A", "Bb4", dict(lines="b c", lag=0))][:0] + [("mirror", "A", "A5", dict(lines="a+c"))][:0] + [("mirror", "A", "F5", dict(lines="p+q"))], p=". . B5 -", q=". . B3{harmonic 2} -"),
             dict(key="C", v1="1 2 3 5", v2="1 7, 6, 4,", claims=[("mirror", "A", "C4", "tonal", dict(lines="v1+v2"))]), dict(key="C chromatic", a="B4 . C5 .", b=". G4 . F#4", claims=[("mirror", "A", "A4", dict(lines="a b", lag=1))])])
def _(w, a, b, p):
    ax = pitch_of(p["axis"]) if str(p["axis"]).strip() else None; us = units(w, p["lines"])
    if p["lag"]:
        if len(us) != 2 or ax is None: raise YueError('带 lag 的 mirror 要给轴和两条线：lines="a b"')
        x, y = notes(us[0][1], a, b), notes(us[1][1], a, b); at = {}
        for n in y: at.setdefault(round(n.beat, 2), []).append(n.midi)
        for n in x:
            t = round(n.beat + p["lag"], 2)
            if t < b - 1e-6 and not any(abs(m - (2 * ax - n.midi)) < .05 for m in at.get(t, ())): yield Hit(t, (us[1][0],), f"{nn(n)} 关于 {nm(ax)} 的镜像是 {nm(2 * ax - n.midi)}，这里写的是 {' '.join(map(nm, at.get(t, []))) or '空的'}")
        if not x or not y: yield nothing("两条线的音")
        return
    seen = False
    for u, ls in harm(w, p["lines"], a, b, 3 if ax is None else 2):
        for t, g in peaks(ls, a, b, 3 if ax is None else 1):
            seen = True
            if p["how"] == "tonal":
                k = w.key_at(t); v = [_idx(k, n.midi) for n in g]; c = _idx(k, ax) if ax is not None else None
                if None in v or (ax is not None and c is None): yield Hit(t, (u,), f"{names(g)} 里有调外音，没法按音阶级数对称"); continue
                s = 2 * c if c is not None else min(v) + max(v); want = [k._at(s - i) for i in v if s - i not in v]
            elif p["how"] == "pc":
                v = {pc(n) for n in g}; cs = [round(2 * ax)] if ax is not None else range(12); want = min(([(c - i) % 12 for i in v if (c - i) % 12 not in v] for c in cs), key=len)
            else:
                v = [n.midi for n in g]; s = 2 * ax if ax is not None else min(v) + max(v); want = [s - i for i in v if not any(abs(s - i - j) < .05 for j in v)]
            if want: yield Hit(t, (u,), f"{names(g)} 不对称，缺对应的 {pcn(want) if p['how'] == 'pc' else ' '.join(map(nm, want))}")
    if not seen: yield nothing("可以比较的纵响")


@claim("pandiatonic", "泛自然音：只用一个自然音阶的音，自由叠置，没有属—主的功能终止", lines=LINES,
       bad=[dict(key="C", a="(1 2 5) (4 5 7) (#4 6 1') (2 3 7)", claims=[("pandiatonic", "A")]), dict(key="C", a="7 - 1' -", c="4 - 3 -", b="5, - 1, -", claims=[("pandiatonic", "A")])],
       good=dict(key="C", a="(1 2 5) (4 5 7) (3 6 1') (2 3 7)", claims=[("pandiatonic", "A")]))
def _(w, a, b, p):
    us = units(w, p["lines"]); ns = [n for _, ls in us for n in notes(ls, a, b)]
    if not ns: yield nothing("音"); return
    out = [n for n in ns if not any(abs((n.midi - q + 6) % 12 - 6) < .4 for q in w.key_at(n.beat).pcs())]
    if len(out) > .03 * len(ns): yield Hit(out[0].beat, (out[0].line,), f"{len(out)} 个调外音（{pcn(sorted({pc(n) for n in out}))}），占 {len(out) / len(ns):.0%}")
    s = sonorities([l for _, ls in us for l in ls], a, b)
    for (t0, x), (t, y) in zip(s, s[1:]):
        k = round(w.key_at(t).tonic_pc); d = lambda n: (pc(n) - k) % 12
        if d(x[0]) != 7 or d(y[0]) != 0 or not {d(n) for n in y} <= {0, 3, 4, 7}: continue
        go = lambda i, js: any(d(m) == i and any(n.line is m.line and d(n) in js and 0 < abs(n.midi - m.midi) <= 2 for n in y) for m in x)
        if go(11, (0,)) and go(5, (3, 4)): yield Hit(t, (), f"{names(x)} → {names(y)}：低音 5→1，导音与四级都解决了，成了功能终止")


# ───────── 过程 ─────────
def _cells(ns, T, a): return {(round((n.beat - a) % T, 2) % round(T, 2), round(n.midi, 1)) for n in ns}


def _period(ns, b):
    """一串音的循环长度（拍）；至少出现两遍才算"""
    k = {(round(n.beat, 2), round(n.midi, 1)) for n in ns}; f = ns[0]
    for m in ns[1:]:
        T = m.beat - f.beat
        if round(m.midi, 1) != round(f.midi, 1) or T < .2 or f.beat + 2 * T > b + .05: continue
        ok = lambda x: any((round(x + e, 2), y) in k for e in (0, .01, -.01))
        if all(any((round(n.beat + T + e, 2), round(n.midi, 1)) in k for e in (0, .01, -.01)) for n in ns if n.beat + T < b - .02) and \
           all(any((round(n.beat - T + e, 2), round(n.midi, 1)) in k for e in (0, .01, -.01)) for n in ns if n.beat - T >= f.beat - .01): return T


@claim("phase", "相位过程：follower 奏与 leader 相同的循环型，相对位置每次错开同样的一小步（或用略短的循环连续漂移）；中间的加速过渡可以有",
       leader=(REQ, None, "不动的那一轨"), follower=(REQ, None, "移位的那一轨"), step=(0.0, None, "每次错开几个四分音符；0 = 只要每次相等"), cell=(0.0, None, "循环型长几个四分音符；0 = 自动认"),
       bad=[dict(key="E dorian", meter="12/16", a="1 2 5 6 7 2 1 6 5 2 7 6 | % | % | %", b="1 2 5 6 7 2 1 6 5 2 7 6 | 6 1 2 5 6 7 2 1 6 5 2 7 | 5 2 7 6 1 2 5 6 7 2 1 6 | %", claims=[("phase", "A", "a", "b")]),
            dict(key="E dorian", meter="12/16", a="1 2 5 6 7 2 1 6 5 2 7 6 | % | %", b="1 2 5 6 7 2 1 6 5 2 7 6 | 6 1 2 5 6 7 2 1 6 5 2 7 | 7 5 1 2 5 6 7 2 1 6 5 2", claims=[("phase", "A", "a", "b")]),
            dict(key="E dorian", meter="12/16", a="1 2 5 6 7 2 1 6 5 2 7 6 | %", b="1 2 5 6 7 2 1 6 5 2 7 6 | %", claims=[("phase", "A", "a", "b")])],
       good=[dict(key="E dorian", meter="12/16", a="1 2 5 6 7 2 1 6 5 2 7 6 | % | %", b="1 2 5 6 7 2 1 6 5 2 7 6 | 6 1 2 5 6 7 2 1 6 5 2 7 | 7 6 1 2 5 6 7 2 1 6 5 2", claims=[("phase", "A", "a", "b")]),
             dict(meter="12/8", a={"clap": "xxx.xx.x.xx. | % | %"}, b={"clap": "xxx.xx.x.xx. | xx.xx.x.xx.x | x.xx.x.xx.xx"}, claims=[("phase", "A", "a", "b", dict(step=.5))])])       # 赖希《拍手音乐》
def _(w, a, b, p):
    (_, x), (_, y) = units(w, str(p["leader"]), True)[0], units(w, str(p["follower"]), True)[0]; x, y = notes(x, a, b), notes(y, a, b)
    if len(x) < 3 or len(y) < 3: yield nothing("两轨的循环型"); return
    T = p["cell"] or _period(x, b)
    if not T: yield Hit(a, (p["leader"],), "这一轨没有重复的循环型，相位无从比较；确认它不变，或写明 cell="); return
    L = _cells([n for n in x if n.beat < x[0].beat + T - .02], T, a); c = 0 if y[0].line.drums else round(sum(n.midi for n in y) / len(y) - sum(m for _, m in L) / len(L)); c = c if abs(c) % 12 == 0 else 0
    runs = []; k = 0; off = 0
    while a + (k + 1) * T <= b + .02:
        t = a + k * T; k += 1; f = [n for n in y if t - .01 <= n.beat < t + T - .01]
        if not f: continue
        F = {((u if u < T - .015 else 0.0), m - c) for u, m in _cells(f, T, a)}; u0, m0 = min(F); os = set()
        for u, m in L:
            if abs(m - m0) > .05: continue
            o = round((u0 - u) % T, 2) % round(T, 2); G = {((u + o) % T, m) for u, m in L}
            if len(G) == len(F) and all(any(abs(m - q) < .05 and min(abs(u - v), T - abs(u - v)) < .03 for v, q in F) for u, m in G): os.add(o)
        if not os: off += 1; runs.append((t, None))
        elif not runs or runs[-1][1] != os: runs.append((t, os))
    good = [(t, os) for t, os in runs if os]; pm = [round(n.midi - c, 1) for n in y]; lm = [round(n.midi, 1) for n in x if n.beat < x[0].beat + T - .02]
    turn = next((i for i in range(len(lm)) if all(m == lm[(i + j) % len(lm)] for j, m in enumerate(pm))), None)       # 音序始终按同一个循环走，只是快慢不同
    if off and turn is None: yield Hit(next(t for t, os in runs if not os), (p["follower"],), f"这里的音型不是 {p['leader']} 那个型（{len(lm)} 音、长 {T:g} 拍）的移位"); return
    if off and len(good) < 2:
        T2 = _period(y, b)
        if T2 and abs(T2 - T) > 1e-3: return                                                                          # 连续漂移：循环长度不同
        yield Hit(a, (p["follower"],), "看不出在漂移：两轨循环一样长，也没有停在别的相位上"); return
    if len(good) < 2: yield Hit(a, (p["follower"],), f"相对位置始终是 {min(good[0][1]):g} 拍，没有移动过，这是卡农或齐奏，不是相位过程" if good else "没有完整的循环可以比较"); return
    if T and any(all(any(abs((o0 + i * (o1 - o0) - o + T / 2) % T - T / 2) < .03 for o in os) for i, (_, os) in enumerate(good)) and (not p["step"] or min(abs((s * p["step"] - (o1 - o0) + T / 2) % T - T / 2) for s in (1, -1)) < .03) for o0 in good[0][1] for o1 in good[1][1]): return
    yield Hit(good[-1][0], (p["follower"],), f"各次的相对位置依次是 {'、'.join(f'{min(os):g}' for _, os in good)} 拍（循环长 {T:g}），每步不相等" + (f"，也不是声明的 {p['step']:g} 拍" if p["step"] else ""))


def _sub(x, y):
    """y 抽掉连着的一块（开头、结尾或中间一处）就是 x"""
    p = next((i for i, (m, n) in enumerate(zip(x, y)) if m != n), len(x)); return x[p:] == y[p + len(y) - len(x):] or any(x[:i] == y[:i] and x[i:] == y[i + len(y) - len(x):] for i in range(p))


@claim("process", "极简的加减过程。additive=每遍比上一遍多几个音（可先原样重复几遍）；subtractive=每遍少几个；arch=先加后减；buildup=循环长度不变，逐遍用音填休止；reduction=反过来；augment=同一串音每遍按同样的差或同样的比变长（或变短）",
       how=(REQ, ("additive", "subtractive", "arch", "buildup", "reduction", "augment"), "哪种过程"), by=(0, None, "每遍加减几个音；0 = 不限"), cycle=(0.0, None, "buildup/reduction 的循环长几个四分音符；0 = 一小节"), lines=LINES,
       bad=[dict(key="A minor", meter="2+2+2+2+2+2+2/8", a="1 2 1 2 3 1 2 3 4 5 1 3 2 4", claims=[("process", "A", "additive")]), dict(key="A minor", a="1 . 3 . | 1 2 3 . | . 2 3 5", claims=[("process", "A", "buildup")]), dict(key="C", a="1 3 5 1'", claims=[("process", "A", "additive")])],
       good=[dict(key="A minor", meter="2+2+2+2+2+2+2/8", a="1 2 1 2 3 1 2 3 4 1 2 3 4 5", claims=[("process", "A", "additive", 1)]), dict(key="A minor", a="1 . . . | 1 . 3 . | 1 2 3 . | 1 2 3 5", claims=[("process", "A", "buildup", 1)]),
             dict(key="A minor", meter="2+2+2+2+2+2+2+2/8", a="1 1 2 1 2 3 1 2 3 1 2 1 2 1 1 .", claims=[("process", "A", "arch")]), dict(key="C", meter="12/8", a="1 2 1@2 2@2 1@3 2@3", claims=[("process", "A", "augment")])])
def _(w, a, b, p):
    seen = False; kind = p["how"]
    for u, ls in units(w, p["lines"], bool(str(p["lines"]).strip())):
        gs = attacks(ls, a, b)
        if len(gs) < 3: continue
        seen = True; q = [tuple(sorted(round(n.midi, 1) for n in g)) for _, g in gs]
        if kind in ("buildup", "reduction"):
            T = p["cycle"] or w.meter_at(a).bar; cs = []
            for k in range(int((b - a) / T + 1e-6)):
                c = {(round(t - a - k * T, 2), m) for (t, _), m in zip(gs, q) if a + k * T - .01 <= t < a + (k + 1) * T - .01}
                if c and (not cs or cs[-1][1] != c): cs.append((a + k * T, c))
            for (_, x), (t, y) in zip(cs, cs[1:]):
                s, l = (x, y) if kind == "buildup" else (y, x)
                if not s < l: yield Hit(t, (u,), f"这一遍{'丢掉了' if kind == 'buildup' else '新添了'}上一遍{'有' if kind == 'buildup' else '没有'}的音，不是逐遍{'填满' if kind == 'buildup' else '抽空'}"); break
                if p["by"] and len(l) - len(s) != p["by"]: yield Hit(t, (u,), f"这一遍变了 {len(l) - len(s)} 个音，声明的是每遍 {p['by']} 个"); break
            else:
                if len(cs) < 3: yield Hit(a, (u,), f"只有 {len(cs)} 种状态，至少变两次才成过程")
            continue
        if kind == "augment":
            k = next((k for k in range(1, len(q) // 2 + 1) if len(q) % k == 0 and all(q[i] == q[i % k] for i in range(len(q)))), None)
            if not k or len(q) // k < 3: yield Hit(a, (u,), "找不到至少奏三遍的同一串音"); continue
            on = [gs[i][0] for i in range(0, len(q), k)] + [max(n.end for _, g in gs for n in g)]; ln = [y - x for x, y in zip(on, on[1:])]
            d = [y - x for x, y in zip(ln, ln[1:])]; r = [y / x for x, y in zip(ln, ln[1:])]
            if min(abs(x) for x in d) < .02 or (max(d) - min(d) > .03 and max(r) - min(r) > .02): yield Hit(on[1], (u,), f"各遍长 {'、'.join(f'{x:.3g}' for x in ln)} 拍，既不是等差也不是等比")
            continue
        k = next((k for k in range(1, len(q) // 2 + 1) if all(x == y for x, y in zip(q, q[k:]))), 0)
        if k:
            T = w.meter_at(a).bar; per = [sum(a + i * T - .01 <= t < a + (i + 1) * T - .01 for t, _ in gs) for i in range(int((b - a) / T + 1e-6))]
            tip = f"；音高虽然只有这一套，每小节的起音数却在变（{' '.join(map(str, per[:8]))}…），这是用音填休止或抽空，改用 {'buildup' if kind != 'subtractive' else 'reduction'}" if len(set(per)) > 2 else ""
            yield Hit(a, (u,), f"同一个 {k} 音的型从头到尾原样循环，次序和音数都没有加减{tip}"); continue
        dirs = dict(additive=(1,), subtractive=(-1,), arch=(1, -1))[kind]; N = len(q); far = [0]; bad = set(); steps = lambda L: [p["by"]] if p["by"] else range(1, max(2, L // 2) + 1)
        def go(n):
            """从头 n 个音当第一遍起，能不能一遍接一遍走到底。状态：走到哪、上一遍多长、在加还是在减、各方向变过几次"""
            todo = [(n, n, 0, (0,) * len(dirs))]
            while todo:
                st = todo.pop()
                if st in bad: continue
                bad.add(st); i, L, ph, ch = st; far[0] = max(far[0], i)
                if i == N:
                    if ph == len(dirs) - 1 and min(ch) >= 1 and sum(ch) >= 2: return True
                    continue
                pr = q[i - L:i]
                if q[i:i + L] == pr: todo.append((i + L, L, ph, ch))
                for f in range(ph, len(dirs)):
                    if f > ph and not ch[ph]: break
                    for c in steps(L):
                        M = L + dirs[f] * c; s = q[i:i + M]
                        if M >= 1 and len(s) == M and (_sub(pr, s) if dirs[f] > 0 else _sub(s, pr)): todo.append((i + M, M, f, tuple(min(2, v + (j == f)) for j, v in enumerate(ch))))
        if not any(go(n) for n in range(1, min(33, N // 2 + 2))):
            i = min(far[0], N - 1); yield Hit(gs[i][0], (u,), f"从 {names(gs[i][1])} 起接不上：每一遍应当是上一遍{'加' if kind == 'additive' else '减' if kind == 'subtractive' else '加（后来减）'}{p['by'] or '几'}个音、其余音的次序不变，而且至少变两次")
    if not seen: yield nothing("三个以上的音")


@claim("micropoly", "微复调：许多声部挤在一起、各走各的，听不出单条线，只听到一团在动的声音", lines=LINES,
       bad=dict(key="C chromatic", v1="1 2 3 2", v2="2 3 4 3", v3="3 4 5 4", v4="4 5 6 5", v5="5 6 7 6", v6="6 7 8 7", claims=[("micropoly", "A", dict(lines="v1+v2+v3+v4+v5+v6"))]),
       good=dict(key="C chromatic", v1="[. 2 3 4 5]@4", v2="[. 3 4 5 4 3]@4", v3="[. 4 5 6 5 4 3]@4", v4="[. 5 4 3 2 3 4 5]@4", v5="[. 1 2 3 4 5 4 3 2]@4", v6="[. 2 3 4 3 2 1 2 3 4]@4", claims=[("micropoly", "A", dict(lines="v1+v2+v3+v4+v5+v6"))]))
def _(w, a, b, p):
    ls = [l for l in dict.fromkeys(l for _, v in units(w, p["lines"]) for l in v) if notes([l], a, b)]
    if len(ls) < 5: yield Hit(a, (), f"只有 {len(ls)} 个声部，太少，听得清每一条；至少五六个，八个以上才稳"); return
    v = [[n.beat for n in notes([l], a, b)] for l in ls]; e = .03 * w.tempo / 60; tot = sum(map(len, v))
    near = lambda o, t: bisect.bisect_left(o, t - e) < bisect.bisect_right(o, t + e)
    s = sum(sum(near(o, t) for j, o in enumerate(v) if j != i) >= (len(v) - 1) / 2 for i, x in enumerate(v) for t in x)
    if s > .3 * tot: yield Hit(a, (), f"{s / tot:.0%} 的起音有一半以上的声部同时起，听成和弦；各声部用不同的连音（4、5、6、7 等分）")
    st = [x for l in ls for x in zip(notes([l], a, b), notes([l], a, b)[1:])]; j = [x for x in st if abs(x[1].midi - x[0].midi) > 4]
    if len(j) > .15 * max(1, len(st)): yield Hit(j[0][1].beat, (j[0][1].line,), f"{len(j) / len(st):.0%} 是大于大三度的跳进，单条线会冒出来；只走小二度到小三度")


# ───────── 频谱与拍频 ─────────
@claim("spectrum", "频谱和声：每个音都落在同一个基音的分音上。harmonic=f0·n^s；sub=f0/n（下泛音）；fm=|f0±k·m|（调频、环调的边频）",
       f0=(REQ, None, '基音（fm 时为载波）："C2"、"C2+14c" 或 "65.4Hz"'), how=("harmonic", ("harmonic", "sub", "fm"), "哪种频谱"), stretch=(1.0, None, "s：1 为谐波，>1 拉伸"), m=("", None, "fm 的调制频率：音名或 Hz"),
       tol=(0.0, None, "容差（音分）；0 = 合成器 6、原声乐器 26（四分音记谱的误差）；只要平均律近似写 50"), top=(40, None, "最高用到第几分音"), lines=LINES,
       bad=[dict(key="C", v1="1 - - -", v2="(3 5 b7) - - -", claims=[("spectrum", "A", "C4", dict(tol=26))]), dict(key="C", a="(1 b7{-31c} 5) - - -", claims=[("spectrum", "A", "C4", dict(tol=26))])],
       good=[dict(key="C", bass=("1 - - -", dict(at="C2")), v2="(3{-14c} 5{+2c} b7{-31c}) - - -", v3=("(2{+4c} 3{-14c} #4{-49c} 5{+2c}) - - -", dict(at="C5")), claims=[("spectrum", "A", "C2")]),
             dict(key="C", a="(1 3 5 b7 2') - - -", claims=[("spectrum", "A", "C2", dict(tol=50))]), dict(key="C", a="(1 1, 4,,{-2c} 1,, b6,,,{+14c}) - - -", claims=[("spectrum", "A", "C4", "sub")])], ear="音准")
def _(w, a, b, p):
    f0 = pitch_of(p["f0"]); used = set(); c = hz(f0)
    if p["how"] == "fm":
        if not str(p["m"]).strip(): raise YueError("spectrum 的 fm 要给调制频率 m")
        m = hz(pitch_of(p["m"])); side = {k: abs(c + k * m) for k in range(-12, 13) if abs(c + k * m) > 15}
    for u, ls in units(w, p["lines"]):
        for n in notes(ls, a, b):
            d = n.midi - f0; tol = p["tol"] or (6 if n.line.family == "synth" else 26)
            if p["how"] == "fm": k, f = min(side.items(), key=lambda x: abs(math.log2(x[1] / hz(n.midi)))); want = 69 + 12 * math.log2(f / 440); lab = f"载波{k:+d}倍调制频率"
            else:
                r = 2 ** ((d if p["how"] == "harmonic" else -d) / 12 / p["stretch"]); k = max(1, round(r)); want = f0 + S.partial(k, p["stretch"]) * (1 if p["how"] == "harmonic" else -1); lab = f"第 {k} {'分音' if p['how'] == 'harmonic' else '下分音'}"
                if k > p["top"]: yield Hit(n.beat, (u,), f"{nn(n)} 已高到{lab}，这么密的地方任何音都能凑上，声明没有意义；要用就写 top="); return
            used.add(k); e = (n.midi - want) * 100
            if abs(e) > tol + .5:
                odd = next((f"；像是第 {round(r * 2 ** j)} 分音被移低了 {j} 个八度，放回原位才融合" for j in (1, 2, 3) if p["how"] == "harmonic" and round(r * 2 ** j) % 2 and abs(1200 * math.log2(r * 2 ** j / round(r * 2 ** j))) < 20), "")
                yield Hit(n.beat, (u,), f"{nn(n)} 离{lab}（{nm(want)}）差 {e:+.0f} 音分{odd}")
    if len(used) < 3: yield Hit(a, (), f"只用到 {len(used)} 个分音，撑不起一个频谱；至少 3 个")


@claim("beating", "两轨同名的音故意差一点点，拍频是所说的赫兹数（甘美兰成对调音、有意的拍）", hz=(REQ, None, "每秒拍几次"), a=(REQ, None, "一轨"), b=(REQ, None, "另一轨"), tol=(.6, None, "容差（赫兹）"),
       bad=dict(key="C", a=("1 - 1'' -", dict(at="C3")), b=("1{+30c} - 1''{+30c} -", dict(at="C3")), claims=[("beating", "A", 6, "a", "b")]),
       good=dict(key="C", a=("1 - 1'' -", dict(at="C3")), b=("1{+78c} - 1''{+20c} -", dict(at="C3")), claims=[("beating", "A", 6, "a", "b")]), ear="音准")
def _(w, a, b, p):
    x, y = units(w, str(p["a"]))[0][1], units(w, str(p["b"]))[0][1]; seen = False
    for n in notes(x, a, b):
        for m in notes(y, a, b):
            if abs(n.midi - m.midi) < .95 and min(n.end, m.end) - max(n.beat, m.beat) > .02:
                seen = True; f = abs(hz(n.midi) - hz(m.midi))
                if abs(f - p["hz"]) > p["tol"]: yield Hit(max(n.beat, m.beat), (p["a"], p["b"]), f"{nn(n)} 与 {nn(m)} 每秒拍 {f:.1f} 次，声称 {p['hz']:g}；这个音区要差 {1200 * math.log2(1 + p['hz'] / min(hz(n.midi), hz(m.midi))):.0f} 音分"); return
    if not seen: yield nothing("两轨同时响的同名音")


# ───────── 不用声明就查：律制 ─────────
def tun(w):
    """(哪一类, 原文)："" 十二平均；edo 等分；just 纯律；table 其他律表（写在 tuning 里，或写成 key="C cents:0,76,…" 这样十二个音的调）"""
    k = next((k for k in w.keys if len(k.scale.steps) == 12 and not evenly(k.scale)), None)
    if k is not None: return "table", k.name
    t = str(getattr(w.song, "tuning", None) or "").strip().lower() if w.song is not None else ""
    if t in ("", "12tet", "12edo", "equal", "et", "tet", "平均律", "十二平均律", "stretched", "stretch", "railsback"): return "", t
    return ("edo" if re.match(r"\d+\s*(edo|tet|平均)", t) else "just" if re.match(r"just|ji\b|纯律", t) else "table"), t


def evenly(sc):
    """音阶是不是等分的"""
    st = list(sc.steps) + [sc.period]; d = [b - a for a, b in zip(st, st[1:])]; return max(d) - min(d) < .001


def pitched(w): return [l for l in w.lines if not l.drums and l.notes and (w.scope is None or l.idiom in w.scope)]
def whole(ls): return all(abs(n.midi - round(n.midi)) < 1e-4 for l in ls for n in l.notes)


def together(ls, beats=1.0):
    """同时响满 beats 拍的两个音：(开始拍, 低, 高)"""
    on = []
    for t, g in attacks(ls, -1e9, 1e9, 1e-4):
        on = [n for n in on if n.end > t + beats - 1e-6]
        for i, n in enumerate(g):
            for m in on + g[:i]:
                if min(n.end, m.end) - t >= beats - 1e-6: yield (t, m, n) if m.midi <= n.midi else (t, n, m)
        on += g


def plain(w, n):
    """这个音的音高完全由律制给出，没有手写音分"""
    k = n.key
    if len(k.scale.steps) == 12 and not evenly(k.scale): return k.contains(n.midi, .004)
    try: return abs(w.song.tune(math.floor(n.midi + .5), n.dia, n.beat) - n.midi) < .004
    except Exception: return False


def bare(n): return re.match(r"[A-G][#b]*", nn(n))[0]
def thirds(m, n):
    """(名义半音 mod 12, 实际半音 mod 12, 拼写差几个字母)"""
    return (math.floor(n.midi + .5) - math.floor(m.midi + .5)) % 12, (n.midi - m.midi) % 12, None if m.dia is None or n.dia is None else (n.dia - m.dia) % 7


JI = "C cents:0,111.731,203.91,315.641,386.314,498.045,590.224,701.955,813.686,884.359,1017.596,1088.269"
MT = 'C cents:0,76.049,193.157,310.265,386.314,503.422,579.471,696.578,772.627,889.735,1006.843,1082.892'


@rule("same_pitch_two_tunings", "同一个音同时响着两种音准", " ".join(i for i in "classical counterpoint romantic modal chinese jazz blues pop electronic hiphop film minimal ambient atonal raga maqam african latin japanese".split()), "必须",
      "两轨同时响一拍以上，名义上同音或八度，实际差 8–45 音分，两边都没有滑音、揉音", fix="让两轨用同一套律：和弦与旋律都交给 tuning 或都写进 key；要的就是拍频，写 s.claim(\"beating\", …)",
      source="Sethares《Tuning, Timbre, Spectrum, Scale》第 2 章", exceptions="钢琴的拉伸调律（tuning=\"stretched\"）八度本来就宽；整条线恒差同一音分的失谐加倍；同一轨同一和弦里写的两个音；声明过 beating；蓝调、爵士的蓝音；甘美兰成对调音",
      bad=[dict(key="C", a="3{-14c} - - -", c="3' - - -"), dict(key="C", a="1 3{-14c} 5 3{-14c}", c="1 3 5 3")],
      good=[dict(key="C", tuning="stretched", a=("1 - 3 -", dict(at="C2")), c="1' - 3' -"), dict(key="C", a="3 - - -", c="3' - - -"), dict(key="C", a="1{+8.5c} 3{+8.5c} 5{+8.5c} 1{+8.5c}", c="1 3 5 1"), dict(key="C", a="3{-14c} - 5{+2c} -", c="1 - 1 -"),
            dict(key="C", a=("1 - - -", dict(at="C3")), b=("1{+45c} - - -", dict(at="C3")), claims=[("beating", "A", 3.4, "a", "b")])], ear="音准")
def _(w):
    ls = pitched(w)
    if whole(ls): return
    skip = {frozenset((str(p["a"]), str(p["b"]))) for k, _, a, kw in (w.song.claims if w.song else []) if k == "beating" for p in [CLAIMS[k].bind(a, kw)]}; pair = {}
    for t, x, y in together(ls):
        g = (y.midi - x.midi + 6) % 12 - 6
        if abs(g) >= .45 or not (still(x) and still(y)): continue
        u, v = x.line.of or x.line.name, y.line.of or y.line.name
        if u == v and abs(x.beat - y.beat) < .02: continue
        s = 1 if u <= v else -1; pair.setdefault((min(u, v), max(u, v)), []).append((t, x, y, g * s))
    for (u, v), q in pair.items():
        off = [z for z in q if abs(z[3]) > .08]
        if not off or frozenset((u, v)) in skip: continue
        if tun(w)[1] in ("stretched", "stretch", "railsback") and not any(n.cents for z in off for n in z[1:3]): continue            # 拉伸调律本来就把八度调宽，越远差得越多
        if len(q) >= 3 and len({pc(z[1]) for z in q}) >= 3 and max(z[3] for z in q) - min(z[3] for z in q) < .02: continue
        for t, x, y, _ in off[:3]:
            if {x.line.idiom, y.line.idiom} & {"blues", "jazz"} and max(abs(n.midi - round(n.midi)) for n in (x, y)) >= .15: continue
            old = min((x, y), key=lambda n: n.beat); k = tun(w)[0]
            why = f"；{nn(old)} 是从上一个和弦延续过来的，纯律换和弦后同名音高低不同：换和弦处重新起音，或改用固定律表" if k == "just" and old.beat < t - 1e-6 else ""
            yield Hit(t, (u, v), f"{nn(x)}（{x.line.name}）与 {nn(y)}（{y.line.name}）同名而差 {abs((y.midi - x.midi + 6) % 12 - 6) * 100:.0f} 音分，每秒拍 {abs(hz(y.midi) - hz(x.midi) * 2 ** round((y.midi - x.midi) / 12)):.1f} 次{why}")


@rule("ji_wolf_fifth", "漏出狼五度", "*", "必须", "用纯律或不等律时，同时响一拍以上的纯五度（或纯四度）比 3:2（4:3）差 12 音分以上",
      fix="纯律里给这一处写上和弦（s.chords），两端就都从根音起算；十二键的不等律把起点移到本曲主音（meantone12@key），或少用远关系和弦", source="en.wikipedia Quarter-comma meantone、Five-limit tuning",
      exceptions="等分律本身的五度（5、7、10、16 平均）；经过的短音；手写音分的音；有意拿狼音当色彩（写 allow）",
      bad=[dict(key=JI, a="(3 10) - - -"), dict(key=MT, a="9 - - -", c="4' - - -")], good=[dict(key=JI, a="(1 8) - (6 1') -"), dict(key=JI, a="[3 10 3 10] 8 - -"), dict(key="C", a="(2 6{-22c}) - - -")], ear="音准")
def _(w):
    if tun(w)[0] not in ("just", "table"): return
    out = Counter()
    for t, x, y in together(pitched(w)):
        n, r, _ = thirds(x, y); d = r - 7.01955 if n == 7 else r - 4.98045 if n == 5 else 0
        if abs(d) > .12 and plain(w, x) and plain(w, y):
            k = (pc(x), pc(y)); out[k] += 1
            if out[k] <= 2: yield Hit(t, (x.line, y.line), f"{bare(x)}–{bare(y)} 当{'五' if n == 7 else '四'}度用，实际 {r * 100:.0f} 音分，比纯的{'宽' if d > 0 else '窄'} {abs(d) * 100:.0f}（{tun(w)[1][:24]}）")


@rule("tempered_third_harsh", "不等律里踩到了刺耳的三度", "*", "应当", "用中庸律等不等律时，同时响一拍以上的大三度宽于 415 音分", fix="移到三个升号到两个降号之间的调，把起点改成 meantone12@key，或换 vallotti、werckmeister",
      source="en.wikipedia Quarter-comma meantone；实测 B–D# 427 音分", exceptions="有意的刺耳和弦（写 allow）；经过和弦；等分律、纯律另有约定",
      bad=dict(key=MT, a="(12 4' 7') - - -"), good=[dict(key=MT, a="(3 7 10) - - -"), dict(key="C cents:0,90.2,203.9,294.1,407.8,498,611.7,702,792.2,905.9,996.1,1109.8", a="(1 5 8) - - -")], ear="音准")
def _(w):
    if tun(w)[0] != "table": return
    out = Counter()
    for t, x, y in together(pitched(w)):
        n, r, g = thirds(x, y)
        if n == 4 and r > 4.15 and plain(w, x) and plain(w, y):
            k = (pc(x), pc(y)); out[k] += 1
            if out[k] <= 2: yield Hit(t, (x.line, y.line), f"{bare(x)}–{bare(y)} 当大三度用，实际 {r * 100:.0f} 音分，比纯的宽 {(r - 3.8631) * 100:.0f}")


@rule("off_scale_grid", "等分律、非八度音阶里有音不在格点上", "*", "必须", "调是 19edo、Bohlen–Pierce 这类自带格点的音阶，音却不在格点上：Song(tuning=…) 另指了一套律与调相冲，手写的音分正好把音推回十二平均律，或在没有八度的音阶里写了绝对音名",
      fix="删掉 tuning，让全曲跟着调自带的律走；或把调写成十二音的，只留 tuning", source="en.wikipedia 19 equal temperament：C# 与 Db 是两个音，都不等于 100 音分", exceptions="手写音分的音（不落在十二平均律上的）",
      bad=[dict(key="C 19edo", tuning="12tet", a="1 7 E4 1"), dict(key="C bohlen_pierce", a="1 7 G4 1"), dict(key="C 19edo", a="1 7 12 1{+100c}")], good=[dict(key="C 19edo", a="1 7 E4 1"), dict(key="C bohlen_pierce", a="1 7 8 1"), dict(key="C 19edo", tuning="19edo", a="1 7 E4 1"), dict(key="C 19edo", a="(1 7 12) - 4 1"), dict(key="C bohlen_pierce", a="(1 7 11) - 4 1"), dict(key="C 24edo", a="1 2 3 E4"), dict(key="D rast", a="1 2 3 F#4")], ear="音准")
def _(w):
    for l in pitched(w):
        c = 0; tr = w.song.tracks.get(l.of) if w.song is not None else None; base = getattr(tr, "_tonic", None) or (lambda k: 60 + k.tonic_pc)
        for n in l.notes:
            k = n.key; sc = k.scale; st = sc.steps
            if not (abs(sc.period - 12) > .01 or len(st) > 12 and evenly(sc)): continue
            def on(m): r = (m - base(k)) % sc.period; return any(min(abs(r - s), sc.period - abs(r - s)) < .03 for s in st)
            if on(n.midi): continue
            tet = abs(n.midi - round(n.midi)) < .001; acc = on(n.midi + 1) or on(n.midi - 1)
            own = w.song is not None and w.song._tune is not None and not n.cents          # Song(tuning=…) 盖过了调自带的律
            if (tet or acc or own) and c < 3:
                r = (n.midi - base(k)) % sc.period; i = min(range(len(st)), key=lambda i: abs(st[i] - r)); c += 1
                yield Hit(n.beat, (l,), f"{nn(n)} 不在 {k.name} 的格点上，最近的是第 {i + 1} 步（差 {(r - st[i]) * 100:+.0f} 音分）" + ("；Song 的 tuning 与这个调自带的律相冲，二选一" if own else ""))


@rule("nonoctave_doubling", "没有八度的音阶里做了八度加倍", "atonal electronic ambient film", "应当", "音阶的周期不是八度（Bohlen–Pierce、Carlos），却有两音同时相差正好一个或两个八度", fix="加倍用这个音阶自己的周期（BP 是 3:1，写 1'）",
      source="huygens-fokker.org/bpsite/scales.html", exceptions="把 2:1 当外来色彩（写 allow）", bad=[dict(key="C bohlen_pierce", idiom="atonal", a="1 - - -", c="1{+1200c} - - -"), dict(key="C bohlen_pierce", tuning="12tet", idiom="atonal", a="1 - - -", c="C5 - - -")], good=dict(key="C bohlen_pierce", idiom="atonal", a="(1 1') - - -"), ear="音准")
def _(w):
    if all(abs(k.scale.period - 12) < .01 for k in w.keys): return
    for t, x, y in together(pitched(w), .25):
        if abs(x.key.scale.period - 12) > .01 and abs((y.midi - x.midi) - 12 * round((y.midi - x.midi) / 12)) < .01 and y.midi - x.midi > 1: yield Hit(t, (x.line, y.line), f"{nn(x)} 与 {nn(y)} 是 2:1，这个音阶里没有八度"); return


class _Src:
    """例子用的哑音源：只带乐器身份"""
    trigger = False
    def __init__(s, name):
        from ..instruments import instr
        s.instr = instr(name); s.name, s.family, s.range = name, s.instr.family, (0, 127)


@rule("microtone_fixed_instrument", "定音乐器写了奏不出的微分音", "*", "应当", "钢琴、钟琴一类音高固定的原声乐器，同一个键在曲中出现两种音高（差 8 音分以上）；整件按固定音级表重调的不算",
      fix="交给弦乐、长号、人声或合成器；或把整件乐器重调：同一音级全曲用同一个偏移", source="Kostka & Santa 第 11 章", exceptions="整件重调；分成两架相差四分音的钢琴（写成两轨）；合成器、电键盘",
      bad=dict(key="C", a=("3{-50c} 3 3{-50c} 3", dict(source=_Src("piano")))), good=[dict(key="C", a=("3{-14c} 5 3{-14c} 1", dict(source=_Src("piano")))), dict(key="C", a=("3{-50c} 3 3{-50c} 3", dict(source=_Src("violin")))), dict(key="C", a="3{-50c} 3 3{-50c} 3")])
def _(w):
    tr = {}
    for l in pitched(w):
        i = l.inst
        if i is not None and getattr(i, "bend", 1) == 0 and l.family in ("keys", "mallet", "bell", "percussion", "plucked") and not re.search("electric|synth|organ_drawbar|clav", i.name): tr.setdefault(l.of or l.name, []).append(l)
    for u, ls in tr.items():
        if whole(ls): continue
        got, c = {}, 0
        for n in notes(ls, -1e9, 1e9):
            k = math.floor(n.midi + .5); o = got.setdefault(k, n.midi)
            if abs(o - n.midi) > .08 and c < 3: c += 1; yield Hit(n.beat, (u,), f"{u}（{ls[0].inst.zh}）的同一个键 {nm(k)} 前面是 {nm(o)}，这里要 {nn(n)}：一个键只有一个音高")


@rule("microtone_unstable", "同一个微分音级每次都不一样", "maqam raga modal", "应当", "同一条线同一个调里，同一级、同一方向进入的长音（半拍以上、无滑音揉音）音分差超过 20", fix="把偏差写进 key（\"D rast\"、\"C cents:0,…\"），不要逐音写 {±c}",
      source="Racy《Making Music in the Arab World》；docs/research/pitch.md", exceptions="上行与下行取值不同（已分开比）；中途换 jins 而写了换调", bad=dict(key="D", idiom="maqam", a="1 3{-50c} 5 3{-50c} | 1 3{-20c} 1 ."), good=[dict(key="D rast", idiom="maqam", a="1 3 5 3 | 1 3 1 ."), dict(key="D", idiom="maqam", a="1 3{-50c} 5 3{-80c} | 1 3{-50c} 1 .")])
def _(w):
    for l in pitched(w):
        if l.poly or whole([l]): continue
        got = {}
        for n in l.notes:
            if n.dur < .5 or not still(n): continue
            up = n.prev is None or n.prev.midi < n.midi; k = (n.key.name, pc(n) if n.dia is None else n.dia % 7, round(n.midi - .001) if n.dia is None else math.floor(n.midi + .6) % 12, up); o = got.setdefault(k, n)
            d = abs((n.midi - o.midi + 6) % 12 - 6)
            if .2 < d < .45: yield Hit(n.beat, (l,), f"{nn(n)} 与前面的 {nn(o)} 是同一级，差 {d * 100:.0f} 音分，像走音而不像律制"); break


# ───────── 不用声明就查：写法 ─────────
@rule("row_flat_shape", "音列只排了音，没有节奏和轮廓", "atonal", "应当", "一条线连着两轮都把十二音各奏一次，时值全相等、力度不变、挤在一个八度里，同时别的声部也没有不同的节奏", fix="先写节奏、力度和轮廓，再把次序音填进去；用 ' , 把跳进分到不同音区",
      source="Straus 第 6 章；docs/research/pitch.md 第五节", exceptions="键盘触技曲式的等分跑动（写 allow）；节奏由别的声部承担", bad=dict(key="C chromatic", a="[1 2 7] [8 11 12] [6 5 4] [3 10 9] | [1 2 7] [8 11 12] [6 5 4] [3 10 9]"),
      good=[dict(key="C chromatic", a="[1 - 2'] 7, [8 11'] - | 12, [6' 5 -] [4 3'] [10, 9] | [1 - 2'] 7, [8 11'] - | 12, [6' 5 -] [4 3'] [10, 9]"), dict(key="C chromatic", a="[1 2 7] [8 11 12] [6 5 4] [3 10 9] | [1 2 7] [8 11 12] [6 5 4] [3 10 9]", b=". [. 5!] - 1 | [. 3 2] - . 9")])
def _(w):
    ls = [l for l in pitched(w) if not l.poly]
    for l in ls:
        ns, i = l.notes, 0
        while i + 24 <= len(ns):
            g = ns[i:i + 24]
            if len({pc(n) for n in g[:12]}) == 12 == len({pc(n) for n in g[12:]}) and max(n.midi for n in g) - min(n.midi for n in g) <= 11 and max(n.dur for n in g) - min(n.dur for n in g) < .01 and max(n.vel for n in g) - min(n.vel for n in g) < .05 \
               and max(b.beat - a.beat for a, b in zip(g, g[1:])) - min(b.beat - a.beat for a, b in zip(g, g[1:])) < .01:
                on = {round(n.beat, 2) for n in g}; other = [n for m in ls if m is not l for n in m.notes if g[0].beat - .01 <= n.beat < g[-1].end]
                if not other or {round(n.beat, 2) for n in other} >= on: yield Hit(g[0].beat, (l,), "二十四个音时值相同、力度相同、都在一个八度里：听到的是音阶练习，不是乐句"); break
            i += 1


@rule("row_octave_tutti", "许多件乐器，其实只有两个音级", "atonal", "建议", "声明了音列的段落里，连着一小节以上全体同时起音，平均每刻五个音以上，不同的音级却不超过两个：八度叠得太厚，两条列听成两条粗线",
      fix="把一部分八度换成列里别的音（和弦化、分割），或让两条列的节奏错开", exceptions="只为一下强调、不到一小节的；同一条列的齐奏", source="勋伯格《用十二音作曲》：避免八度加倍",
      bad=dict(key="C chromatic", a="1 2 7 8 | 11 12 6 5", b=("1 2 7 8 | 11 12 6 5", dict(at="C3")), c=("1 2 7 8 | 11 12 6 5", dict(at="C2")), d1=("12 11 6 5 | 2 1 7 8", dict(at="C5")), e=("12 11 6 5 | 2 1 7 8", dict(at="C3")), claims=[("row", "A", "0 1 6 7 t e 5 4 3 2 9 8", dict(cut=True))]),
      good=dict(key="C chromatic", a="1 2 7 8 | 11 12 6 5", b=("4 3 10 9 | 12 11 5 6", dict(at="C3")), c=("7 8 1 2 | 5 6 12 11", dict(at="C2")), d1=("12 11 6 5 | 2 1 7 8", dict(at="C5")), e=("10 9 4 3 | 8 7 1 2", dict(at="C3")), claims=[("row", "A", "0 1 6 7 t e 5 4 3 2 9 8", dict(cut=True))]))
def _(w):
    if w.song is None: return
    ls = pitched(w)
    for _, _, *x, _, _ in claimed(w, "row"):
        run = 0
        for i in range(x[0], x[1]):
            a, b = w.song.barb[i], w.song.barb[i + 1]; act = [l for l in ls if notes([l], a, b)]; gs = attacks(act, a, b); lens = [len(g) for _, g in gs]
            thick = len(act) >= 4 and len(gs) >= 3 and all(n == len(act) for n in lens) and sum(lens) / len(gs) >= 5 and all(len({pc(n) for n in g}) <= 2 for _, g in gs) and any(len({pc(n) for n in g}) == 2 for _, g in gs)
            run = run + 1 if thick else 0
            if run == 1 and (i + 1 >= x[1] or b - a >= 3.9): yield Hit(a, tuple(l.name for l in act), f"{len(act)} 条线同时起音，每一刻只有两个音级，其余都是八度加倍"); break


@rule("atonal_dominant_cadence", "无调的段落用了属到主的收束", "atonal", "应当", "句末低音上四度或下五度，前一个纵响含导音并由同一声部上行半音到主音，末纵响是低音上的大、小三和弦", fix="低音改走三全音或半音，或让导音走别处",
      source="Kostka & Santa 第 9 章", exceptions="声明了 polytonal 的曲子（各层在自己的调里收束）；引用、回忆调性（写 allow）；末和弦另有两个以上撞半音的异音", bad=dict(key="C chromatic", a="(8, 12, 3 6) - (8, 1 5) .", b=("8, - 1 .", dict(at="C3"))),
      good=[dict(key="C chromatic", a="(8, 12, 3 6) - (2 3 9) .", b=("8, - 2 .", dict(at="C3"))), dict(key="C chromatic", a="(1 7 12) - (2 8 9) .", b=("8, - 1 .", dict(at="C3")))])
def _(w):
    if w.song is not None and any(k == "polytonal" for k, *_ in w.song.claims): return
    s = sonorities(pitched(w), -1e9, 1e9)
    for i, (t, y) in enumerate(s):
        end = max(n.end for n in y)
        if i + 1 < len(s) and s[i + 1][0] - end < .5: continue
        c = pc(y[0]); q = {(pc(n) - c) % 12 for n in y}
        if len({3, 4} & q) != 1 or 7 not in q | {7} or len(q - {0, 3, 4, 7}) >= 2: continue
        x = next((g for _, g in reversed(s[:i]) if pc(g[0]) != c), None)
        if x is None or (pc(x[0]) - c) % 12 != 7: continue
        if any((pc(m) - c) % 12 == 11 and any(0 < n.midi - m.midi < 1.5 and pc(n) == c and (n.line is m.line or (n.line.of and n.line.of == m.line.of)) for n in y) for m in x): yield Hit(t, (), f"{names(x)} → {names(y)}：{NAMES[pc(x[0])]}→{NAMES[c]} 加导音解决，听成 {NAMES[c]} 调的完全终止")


@rule("minimal_no_process", "只有反复没有过程", "minimal electronic ambient", "应当", "一分钟以上，所有轨照同一个一至四小节的型原样反复，音、节奏、力度、音色参数都不变", fix="每 4–8 遍只改一处：加一音、换重音、移一格、开滤波、加减一轨",
      source="Kostka & Santa 第 15 章；Reich《Music as a Gradual Process》", exceptions="持续音音乐（每小节起音不到两下）；循环曲 loop=True；有自动化在走；本来就求静止（写 allow）",
      bad=dict(key="E dorian", meter="12/16", tempo=108, idiom="minimal", form="A:40", a="1 2 5 6 7 2 1 6 5 2 7 6"), good=[dict(key="E dorian", meter="12/16", tempo=108, idiom="minimal", form="A:40", a="<1 3> 2 5 6 <7 4 6> 2 1 6 5 <2 3 4 5 1> 7 6"), dict(key="C", tempo=60, idiom="ambient", form="A:24", a="1 - - -"), dict(key="C", tempo=120, idiom="electronic", form="A:16", a="1 3 5 3")])
def _(w):
    if w.song is None or w.song.loop or _moving(w.song): return
    bars = [[] for _ in w.bars]
    for l in w.lines:
        for n in l.notes: b = w.bar_of(n.beat); bars[b].append((l.name, round(n.beat - w.bars[b], 2), round(n.dur, 2), round(n.midi, 2), round(n.vel, 1), str(n.marks)))
    bars = [tuple(sorted(x)) for x in bars]; sec = w.song.tm; ends = list(w.bars[1:]) + [w.end]; worst = None
    for p in (1, 2, 4):
        i = 0
        while i + p < len(bars):
            j = i + p
            while j < len(bars) and bars[j] == bars[j - p]: j += 1
            if j - i > 2 * p and sum(map(len, bars[i:j])) >= 2 * (j - i):
                d = sec(ends[j - 1]) - sec(w.bars[i])
                if d > 60 and (worst is None or d > worst[0] + 1): worst = (d, i, p)
            i = max(i + 1, j - p + 1)
    if worst: yield Hit(w.bars[worst[1]], (), f"从这里起 {worst[0]:.0f} 秒里，同一个 {worst[2]} 小节的型一成不变地反复，没有任何一样东西在变")


def _moving(song):
    """有没有随位置变化的参数（自动化）"""
    from ..song import Auto
    def has(x): return isinstance(x, Auto) or isinstance(x, dict) and any(map(has, x.values())) or isinstance(x, (list, tuple)) and any(map(has, x))
    fx = [f for t in song.tracks.values() for f in t.fx] + [f for c in song.buses.values() for f in c[0]] + list(song.master_opts.get("fx") or [])
    return any(has(vars(f)) for f in fx if hasattr(f, "__dict__")) or any(has([t.gain, t.pan, t.width, t.send] + [p["p"] for p, *_ in t.owned()]) for t in song.tracks.values())


@rule("chance_dropped_structure", "随机记号把结构音抽掉了", "*", "应当", "写了 ? 概率的音正好是某段第一拍的低音，而这一次没有响", fix="结构音写死，? 只留给反拍的点缀和幽灵音", source="Kostka & Santa 第 14 章", exceptions="整曲就是偶然音乐（写 allow）",
      bad=dict(key="C", bass="1?.99 5, 1 5,"), good=[dict(key="C", bass="1 - [. 5,?.99] -"), dict(key="C", bass=". 1 5, 1")])
def _(w):
    if w.song is None: return
    for t in w.song.tracks.values():
        if t.role != "bass" or t.drums: continue
        on = {round(n.beat, 3) for l in w.lines if l.of == t.name for n in l.notes}
        for s in w.song.secs:
            o = t._owner(s, 0); b = w.song.barb[s.start]
            if not o or not o["body"] or round(b, 3) in on: continue
            e = [e for p in o["body"].values() for e in p.query(0, w.song.met[s.start].bar) if e.t == 0 and e.tok.kind != 'tie']
            if e and all(x.prob < 1 for x in e): yield Hit(b, (t.name,), f"{s.label} 段第一拍的低音写了 ?，这次正好没响，段落没有落脚点")


@rule("mlt_same_set", "换了主音，音却一个没换", "atonal film jazz minimal ambient", "建议", "相邻两处调都是有限移位音阶而音级集合完全相同", fix="要换色就移到真正不同的移位：全音阶移 1，八声移 1 或 2，调式三移 1–3", source="Messiaen《我的音乐语言的技巧》；en.wikipedia Mode of limited transposition",
      exceptions="只想换中心音、有意留住音集", bad=dict(key="C diminished_hw", idiom="atonal", form="A:2", a="1 2 3 4 | 5 6 7 8", keys={"A:2": "Eb diminished_hw"}), good=dict(key="C diminished_hw", idiom="atonal", form="A:2", a="1 2 3 4 | 5 6 7 8", keys={"A:2": "Db diminished_hw"}))
def _(w):
    for i, (j, k) in enumerate(zip(w.keys, w.keys[1:]), 1):
        if j.tonic_pc == k.tonic_pc: continue
        x, y = {round(v) % 12 for v in j.pcs()}, {round(v) % 12 for v in k.pcs()}
        if x == y and S.transpositions(x) < 12: yield Hit(w.bars[i], (), f"{j.name} 换到 {k.name}，用的还是同样 {len(x)} 个音（{pcn(sorted(x))}）；这种音阶只有 {S.transpositions(x)} 个移位")
