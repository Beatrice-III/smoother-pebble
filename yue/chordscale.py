"""和弦-音阶：每个和弦在这个调、这个去向里能加哪些延伸音、哪些音不能停留，以及对应的音阶名。

chord_scale("G7", "C", "Cm")  → 弗里几亚属：可加 b9 #9 b13，避开 11（长停会撞三音）
命令行：python -m yue.chordscale "ii7 V7 | Imaj7" C
规矩（Nettles & Graf；Berklee）：和弦音上方半音的音是避免音；属和弦例外（b9、b13 正是它的色彩）；
小七和弦去往上方四度的属七之前，13 提前唱出了属和弦的三音，也避开。避免音可以经过，不可以停留。
"""
from __future__ import annotations
import re, sys
from dataclasses import dataclass, field

LET, NAT = "CDEFGAB", (0, 2, 4, 5, 7, 9, 11)
STEPS = dict(major=(0, 2, 4, 5, 7, 9, 11), dorian=(0, 2, 3, 5, 7, 9, 10), phrygian=(0, 1, 3, 5, 7, 8, 10), lydian=(0, 2, 4, 6, 7, 9, 11),
             mixolydian=(0, 2, 4, 5, 7, 9, 10), minor=(0, 2, 3, 5, 7, 8, 10), locrian=(0, 1, 3, 5, 6, 8, 10), locrian_nat2=(0, 2, 3, 5, 6, 8, 10),
             lydian_dominant=(0, 2, 4, 6, 7, 9, 10), phrygian_dominant=(0, 1, 4, 5, 7, 8, 10), mixolydian_b6=(0, 2, 4, 5, 7, 8, 10), altered=(0, 1, 3, 4, 6, 8, 10),
             diminished_hw=(0, 1, 3, 4, 6, 7, 9, 10), diminished_wh=(0, 2, 3, 5, 6, 8, 9, 11), whole_tone=(0, 2, 4, 6, 8, 10), melodic_minor=(0, 2, 3, 5, 7, 9, 11),
             lydian_augmented=(0, 2, 4, 6, 8, 9, 11), dorian_b2=(0, 1, 3, 5, 7, 9, 10))
ZH = dict(major="伊奥尼亚", dorian="多利亚", phrygian="弗里几亚", lydian="利底亚", mixolydian="混合利底亚", minor="爱奥利亚", locrian="洛克里亚", locrian_nat2="洛克里亚还原二",
          lydian_dominant="利底亚属", phrygian_dominant="混合利底亚 b9 b13（弗里几亚属）", mixolydian_b6="混合利底亚 b13", altered="变化音阶", diminished_hw="半全八声", diminished_wh="全半八声",
          whole_tone="全音音阶", melodic_minor="旋律小调", lydian_augmented="利底亚增", dorian_b2="多利亚 b2")
LABEL = {1: "b9", 2: "9", 3: "#9", 4: "3", 5: "11", 6: "#11", 7: "5", 8: "b13", 9: "13", 10: "b7", 11: "7", 0: "1"}
DEG = {"1": 0, "3": 2, "5": 4, "b7": 6, "7": 6, "9": 1, "b9": 1, "#9": 1, "11": 3, "#11": 3, "13": 5, "b13": 5, "b3": 2}


@dataclass
class ChordScale:
    chord: object
    name: str                       # 音阶名，可直接给 Key.with_scale
    zh: str
    steps: tuple                    # 相对根音的半音
    tones: tuple                    # 和弦音（相对根音，0..11）
    avail: tuple                    # 可用延伸音 ((记号, 半音), …)
    extra: tuple                    # 换一个常用音阶时也可用的延伸音
    avoid: tuple                    # 避免音 ((记号, 半音, 为什么), …)
    role: str = ""                  # 在调里的作用：主、ii、V/ii、三全音代理……
    others: tuple = ()              # 别的可选音阶

    def status(self, pc):
        """某音级（0..11）在这个和弦上：和弦音 | 可用 | 避免 | 外音"""
        r = round(pc - self.chord.root_pc) % 12
        if r in self.tones: return "和弦音"
        if any(r == s for _, s in self.avail + self.extra): return "可用"
        return "避免" if any(r == a[1] for a in self.avoid) else "外音"

    def ok(self, pc): return self.status(pc) in ("和弦音", "可用")

    def spell(self, label, semis):
        m = re.match(r"([A-G])", self.chord.symbol or "")
        pc = (round(self.chord.root_pc) + semis) % 12
        if not m: return ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")[pc]
        l = (LET.index(m[1]) + DEG.get(label, 0)) % 7; a = (pc - NAT[l] + 6) % 12 - 6
        return LET[l] + ("#" * a if a > 0 else "b" * -a) if abs(a) < 3 else ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")[pc]

    def __str__(self):
        f = lambda xs: " ".join(f"{x[0]}({self.spell(x[0], x[1])})" for x in xs) or "无"
        return (f"{self.chord.symbol}　{self.role}　{self.zh}　可加 {f(self.avail)}" + (f"　换音阶还可加 {f(self.extra)}" if self.extra else "")
                + f"　避开 {'；'.join(f'{l}({self.spell(l, s)})：{w}' for l, s, w in self.avoid) or '无'}")


def quality(c):
    """和弦性质：maj maj7 dom sus7 sus min min7 min6 minmaj hdim dim7 dim aug power；认不出（音集、N.C.）为 None"""
    if c is None or c.root_pc is None or getattr(c, "kind", "") == "set" or not c.tones: return None
    t = {}
    for d, s in c.tones: t.setdefault(d, s)
    S = {round(s) % 12 for _, s in c.tones}; third, fifth, sev = t.get(3), t.get(5), t.get(7)
    if third is None:
        if 4 in t or 2 in t or 11 in t: return "sus7" if sev == 10 else "sus"
        return "power" if sev is None and 6 not in t else "dom" if sev == 10 else "maj7" if sev == 11 else "maj"
    if round(third) == 4:
        if 10 in S and (sev is not None or c.kind == "aug6"): return "dom"
        if sev == 11: return "augmaj" if fifth == 8 else "maj7"
        return "aug" if fifth == 8 else "maj"
    if fifth == 6: return {10: "hdim", 9: "dim7", 11: "dim7"}.get(sev, "dim")
    return {10: "min7", 11: "minmaj"}.get(sev, "min6" if 6 in t else "min")


MINOR3 = {"min", "min7", "min6", "minmaj", "hdim", "dim", "dim7"}


def _key(key):
    from .theory import Key
    return Key.parse(key) if isinstance(key, str) else key


def is_minor(key):
    """小调类；布鲁斯音阶虽含小三度，和声上按大调算（I7 IV7 V7）"""
    return key.scale.minorish and "blues" not in key.scale.name


def _mode(key, root, S):
    """和弦音全在本调音阶里时，本调从这个根音起的七声调式名"""
    st = key.scale.parent or key.scale.steps
    if len(st) != 7: return None
    ps = {round(key.tonic_pc + x) % 12 for x in st}
    if not {(root + x) % 12 for x in S} <= ps: return None
    rot = tuple(sorted((p - root) % 12 for p in ps))
    return next((n for n, x in STEPS.items() if x == rot), None)


def role_of(chord, key, next=None):
    """→ (作用, 目标是否小和弦)。作用：主 / ii / V / V/ii / 三全音代理 / 借用 …"""
    q = quality(chord)
    if q is None: return "", False
    rel = round(chord.root_pc - key.tonic_pc) % 12; mn = is_minor(key)
    nq = quality(next); mv = round(next.root_pc - chord.root_pc) % 12 if nq else None
    if q in ("dom", "sus7"):
        if mv == 5 or (mv == 0 and nq == "dom"): tm = nq in MINOR3 if mv == 5 else mn and rel == 7
        else: tm = (rel == 7 and mn) or (not mn and rel in (4, 9, 11)) or (mn and rel in (0, 2))
        if rel == 7: return "属", tm
        if mv == 11 or (rel == 1 and mv != 5): return "三全音代理", tm
        if rel == 0 and mv != 5: return "主（布鲁斯）", False
        if rel == 5 and mv != 5: return "下属（布鲁斯）", False
        if rel == 10 and mv != 5: return "后门属", False
        to = {2: "V", 9: "ii", 4: "vi", 11: "iii", 0: "IV", 10: "bIII", 3: "bVI", 5: "bVII"}.get(rel)
        return (f"V/{to}" if to else "离调属") if mv in (5, None) or to and not mn else "色彩属", tm
    names = {0: "主", 2: "ii", 4: "iii", 5: "iv" if q in MINOR3 else "IV", 7: "v" if q in MINOR3 else "V", 9: "vi", 11: "vii"}
    nm = names.get(rel, {1: "bII", 3: "bIII", 6: "#iv", 8: "bVI", 10: "bVII"}.get(rel, ""))
    return nm, False


def chord_scale(chord, key="C", next=None) -> ChordScale | None:
    """和弦（记号或 Chord）+ 调 + 下一个和弦 → ChordScale；五度和弦、音集、N.C. 返回 None"""
    from .theory import parse_chord
    key = _key(key)
    c = parse_chord(chord, key) if isinstance(chord, str) else chord
    nx = parse_chord(next, key) if isinstance(next, str) else next
    q = quality(c)
    if q in (None, "power"): return None
    S = {round(s) % 12 for _, s in c.tones}; root = round(c.root_pc) % 12; rel = round(root - key.tonic_pc) % 12
    role, tomin = role_of(c, key, nx); nq = quality(nx); mv = round(nx.root_pc - c.root_pc) % 12 if nq else None
    extra, others = (), ()
    if q == "dom":
        b9, s9, n9, s11, b13, n13, p5 = (x in S for x in (1, 3, 2, 6, 8, 9, 7))
        if (b9 or s9) and (b13 or s11) and not (n13 or p5): n = "altered"
        elif (b9 or s9) and n13 or b9 and s11: n = "diminished_hw"
        elif s9 and rel == 0: n = "mixolydian"
        elif b9 and b13: n = "phrygian_dominant"
        elif b9: n, others = ("phrygian_dominant", ("altered", "diminished_hw")) if tomin else ("diminished_hw", ("phrygian_dominant", "altered"))
        elif s9: n, others = ("altered", ("phrygian_dominant",)) if tomin else ("diminished_hw", ("altered",))
        elif b13 and not p5: n, others = "whole_tone", ("altered",)
        elif s11: n = "lydian_dominant"
        elif b13: n = "mixolydian_b6"
        elif role in ("三全音代理", "后门属", "色彩属") or c.kind == "aug6": n = "lydian_dominant"
        elif role.startswith("下属"): n, others = "mixolydian", ("lydian_dominant",)
        elif tomin and not (n9 or n13): n, others = ("mixolydian_b6", ("altered", "phrygian_dominant")) if rel == 9 and not is_minor(key) else ("phrygian_dominant", ("altered",))
        else: n, others = "mixolydian", ("lydian_dominant", "altered", "diminished_hw") if mv in (5, None) else ("lydian_dominant",)
    elif q == "sus7": n, others = ("dorian_b2", ("phrygian",)) if 1 in S else ("mixolydian", ())
    elif q == "sus": n = _mode(key, root, S) or "mixolydian"
    elif q in ("maj", "maj7"):
        n = "lydian" if 6 in S else _mode(key, root, S) or "lydian"
        if n not in ("major", "lydian", "mixolydian"): n = "lydian"
        others = ("lydian",) if n == "major" else ()
    elif q in ("aug", "augmaj"): n = "whole_tone" if q == "aug" else "lydian_augmented"
    elif q == "minmaj": n = "melodic_minor"
    elif q == "min6": n, others = "melodic_minor" if rel == 0 else "dorian", ("dorian",)
    elif q in ("min", "min7"):
        n = _mode(key, root, S) or "dorian"
        if n not in ("dorian", "phrygian", "minor"): n = "dorian"
        if 9 in S: n = "dorian"
        others = ("dorian",) if rel == 0 and n == "minor" else ()
    elif q == "hdim": n, others = "locrian", ("locrian_nat2",)
    else: n = "diminished_wh" if q == "dim7" else "locrian"
    st = STEPS[n]
    dom = q == "dom"
    core = set(S)
    def bad(r):
        if r in core: return None
        if dom:
            if r == 5: return "停住会撞大三音"
            if r == 11: return "停住会撞小七音"
            if r == 7: return None
            return None
        if q in ("sus7", "sus") and r in (3, 4) and 5 in core: return "弹出三音就不再是挂留"
        low = min((x for x in core if (r - x) % 12 == 1), default=None)
        if low is not None: return f"在{dict([(0, '根音'), (3, '三音'), (4, '三音'), (7, '五音'), (6, '五音'), (10, '七音'), (11, '七音'), (2, '九音'), (9, '六音'), (5, '四音')]).get(low, '和弦音')}上方半音"
        if q == "min7" and r == 9 and mv == 5 and nq in ("dom", "sus7") and rel != 0: return "是下一个属和弦的三音，提前泄底"
        return None
    label = lambda r: "13" if r == 9 else LABEL[r]
    skip = {0, 3, 4, 7, 10, 11} if not dom else {0, 4, 7, 10, 11}
    if q in ("sus7", "sus"): skip = {0, 7, 10, 11}
    if q == "dim7": skip = {0, 3, 6, 9}
    if q in ("hdim", "dim"): skip = {0, 3, 6, 10, 4, 7, 11}
    if q in ("aug", "augmaj"): skip = {0, 4, 8, 10 if q == "augmaj" else 7, 11, 7}
    av, no = [], []
    for r in st:
        if r in core: continue
        w = bad(r)
        if w: no.append((label(r), r, w))
        elif r not in skip: av.append((label(r), r))
        elif q == "dim7" and r == 11: av.append(("7", 11))
        elif r in (10, 11) and c.degree(7) is None and (q in ("maj", "min", "aug", "dim", "sus") or q == "min6" and r == 11 and rel == 0): av.append(("b7" if r == 10 else "7", r))      # 写成三和弦时，这一级本来的七音可用
    got = {s for _, s in av} | core; ex = []
    if role == "三全音代理": others = others if S & {1, 3, 8} else ()
    more = [r for o in others for r in STEPS[o]] + ([2] if q == "hdim" else []) + ([1, 3, 6, 8, 2, 9] if dom and mv in (5, None) else [6, 2, 9] if dom else []) + ([9] if q == "min" else [])
    ban = ({2} if S & {1, 3} else {1, 3} if 2 in S else set()) | ({9} if 8 in S else {8} if 9 in S else set()) if dom else set()     # 同一个属和弦不混用两种九音、十三音
    for r in more:
        if r in got or r in ban or r in skip or bad(r) or any(r == e[1] for e in ex): continue
        ex.append((label(r), r))
    if n in ("major", "mixolydian") and q in ("maj", "maj7") and 5 not in core and not any(a[1] == 5 for a in no): no.append(("11", 5, "停住会撞大三音"))
    if dom and 5 not in core and not any(a[1] == 5 for a in no): no.append(("11", 5, "停住会撞大三音"))
    return ChordScale(c, n, ZH[n], st, tuple(sorted(core)), tuple(av), tuple(ex), tuple(no), role, others)


def analyse(text, key="C"):
    """一串和弦逐个给出和弦-音阶"""
    from .theory import parse_chord
    k = _key(key); cs = [parse_chord(t, k) for t in text.replace("|", " ").split() if t not in "-.%"]
    return [chord_scale(c, k, cs[i + 1] if i + 1 < len(cs) else None) or f"{c.symbol}　不带三音或不是三度叠置，没有对应音阶" for i, c in enumerate(cs)]


def _test():
    def f(ch, key, nx=None):
        x = chord_scale(ch, key, nx); return x.name, {a for a, _ in x.avail}, {a[0] for a in x.avoid}, {a for a, _ in x.extra}
    T = [("Imaj7", "C", "vi7", "major", {"9", "13"}, {"11"}), ("ii7", "C", "V7", "dorian", {"9", "11"}, {"13"}), ("ii7", "C", "Imaj7", "dorian", {"9", "11", "13"}, set()),
         ("iii7", "C", "VI7", "phrygian", {"11"}, {"b9", "b13"}), ("IVmaj7", "C", "V7", "lydian", {"9", "#11", "13"}, set()), ("V7", "C", "Imaj7", "mixolydian", {"9", "13"}, {"11"}),
         ("vi7", "C", "ii7", "minor", {"9", "11"}, {"b13"}), ("viiø7", "C", "III7", "locrian", {"11", "b13"}, {"b9"}), ("III7", "C", "vi7", "phrygian_dominant", {"b9", "b13"}, {"11"}),
         ("VI7", "C", "ii7", "mixolydian_b6", {"9", "b13"}, {"11"}), ("II7", "C", "V7", "mixolydian", {"9", "13"}, {"11"}), ("III7", "C", "VI7", "mixolydian", {"9", "13"}, {"11"}),
         ("bII7", "C", "Imaj7", "lydian_dominant", {"9", "#11", "13"}, {"11"}), ("bVII7", "C", "Imaj7", "lydian_dominant", {"9", "#11", "13"}, {"11"}),
         ("V7", "C minor", "i", "phrygian_dominant", {"b9", "b13"}, {"11"}), ("V7alt", "C minor", "i", "altered", {"#11"}, {"11"}), ("V13b9", "C", "Imaj7", "diminished_hw", {"#9", "#11"}, {"11"}),
         ("V7sus4", "C", "V7", "mixolydian", {"9", "13"}, {"3"}), ("#ivo7", "C", "I/5", "diminished_wh", {"9", "11", "b13", "7"}, set()), ("i7", "D dorian", "IV7", "dorian", {"9", "11", "13"}, set()),
         ("iadd6", "C minor", None, "melodic_minor", {"9", "11", "7"}, set()), ("vi", "C", "ii7", "minor", {"9", "11", "b7"}, {"b13"}), ("I", "C", "IV", "major", {"9", "13", "7"}, {"11"}), ("V", "C", "I", "mixolydian", {"9", "13", "b7"}, {"11"}), ("bVImaj7", "C", "bVII7", "lydian", {"9", "#11", "13"}, set()), ("I7", "C blues", "IV7", "mixolydian", {"9", "13"}, {"11"})]
    bad = []
    for ch, k, nx, n, av, no in T:
        g = f(ch, k, nx)
        if (g[0], g[1], g[2]) != (n, av, no): bad.append((ch, k, nx, "应为", n, av, no, "得到", g[:3]))
    return len(T), bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        n, bad = _test(); [print("✗", *b) for b in bad]; print(f"{n} 例，{len(bad)} 处不对"); sys.exit(bool(bad))
    for x in analyse(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "C"): print(x)
