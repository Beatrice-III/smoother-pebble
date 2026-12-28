"""爵士、布鲁斯与流行：和弦-音阶与避免音、排列与延伸音、行走低音、伴奏法、属和弦去向、布鲁斯进行、流行层次。
判断“能不能停在这个音上”一律问 chordscale.chord_scale。"""
import bisect, re
from .core import rule, claim, claimed, REQ, Hit
from .melody import told, said
from ..chordscale import chord_scale, quality, is_minor, MINOR3

JZ = "jazz blues"
PC = "C C# D Eb E F F# G Ab A Bb B".split()
E = 1e-6


# ───────── 公用：把一首曲子整理成“每个和弦里谁在响什么” ─────────
class _Seg:
    """一段不变的和声：a..b 拍，c 和弦，cs 和弦-音阶，notes [(音, 起, 止)]（与本段重叠的部分）"""
    __slots__ = "i a b c cs key prev next notes".split()


class _View:
    def __init__(s, w):
        s.w, s.segs = w, []
        for a, b, c in w.chords:
            if c is None or c.root_pc is None: continue
            p = s.segs[-1] if s.segs else None
            if p and abs(p.b - a) < 1e-4 and p.c.pcs() == c.pcs() and p.c.bass() == c.bass() and p.c.root_pc == c.root_pc: p.b = b; continue
            g = _Seg(); g.i, g.a, g.b, g.c, g.key, g.notes, g.prev, g.next, g.cs = len(s.segs), a, b, c, w.key_at(a), [], p, None, None
            if p: p.next = g
            s.segs.append(g)
        for g in s.segs: g.cs = chord_scale(g.c, g.key, g.next.c if g.next else None)
        st = [g.a for g in s.segs]
        for l in w.lines:
            if l.drums or l.role in ("fx", "texture", "perc"): continue             # 噪声、环境声、效果声的“音高”不参加和声
            for n in l.notes:
                i = max(0, bisect.bisect_right(st, n.beat + E) - 1)
                while i < len(s.segs) and s.segs[i].a < n.end - E:
                    g = s.segs[i]; a, b = max(n.beat, g.a), min(n.end, g.b)
                    if b - a > E: g.notes.append((n, a, b))
                    i += 1
        s.stk = {}
        by = {}
        for l in w.lines:
            if not l.drums and l.role not in ("fx", "texture", "perc"): by.setdefault(l.of or l.name, []).append(l)
        s.tracks = by
        s.acc = {k for k, ls in by.items() if ls[0].role in ("chords", "pad", "arp") or sum(not l.aux for l in ls) > 1 or ls[0].poly}      # 主奏偶尔的双音拆成附属声部，仍是主奏

    def stacks(s, k):
        """和声轨 k 每个起音时刻的整块排列：[(拍, 止, [音 低→高])]"""
        if k not in s.stk:
            ns = sorted((n for l in s.tracks[k] for n in l.notes), key=lambda n: n.beat); out = []
            ts = sorted({round(n.beat, 5) for n in ns}); j = 0; live = []
            for i, t in enumerate(ts):
                live = [n for n in live if n.end > t + 1e-4]
                while j < len(ns) and ns[j].beat <= t + 1e-4: live.append(ns[j]); j += 1
                e = min([n.end for n in live] + ([ts[i + 1]] if i + 1 < len(ts) else []))
                out.append((t, e, sorted(live, key=lambda n: n.midi)))
            s.stk[k] = out
        return s.stk[k]


def V(w):
    v = getattr(w, "_jazzpop", None)
    if v is None: v = w._jazzpop = _View(w)
    return v


def _in(w, l): return w.scope is None or l.idiom in w.scope
def _acc(w, *roles):
    v = V(w)
    return [k for k in v.tracks if k in v.acc and _in(w, v.tracks[k][0]) and (not roles or v.tracks[k][0].role in roles)]
def _isacc(n): return (n.line.of or n.line.name) in V(n.line.w).acc
def _lead(w): return [l for l in w.mono("lead", "voice", "counter") if (l.of or l.name) not in V(w).acc]
def _rel(n, c): return round(n.midi - c.root_pc) % 12
def _held(w, d): return d > 1 - 1e-4 and d * 60 / w.tempo > .55                    # 停住：≥1 拍且将近半秒以上（快速爵士的四分音符是经过）
def _nm(n):
    if n.dia is not None:
        l = n.dia % 7; a = round(n.midi) - (12 * (n.dia // 7 + 1) + (0, 2, 4, 5, 7, 9, 11)[l])
        if abs(a) < 3: return "CDEFGAB"[l] + ("#" * a if a > 0 else "b" * -a) + str(n.dia // 7)
    return f"{PC[round(n.midi) % 12]}{round(n.midi) // 12 - 1}"
def _nt(c, s):
    """根音上方 s 半音的音名，按和弦几度拼写（E 和弦的三音写 G# 不写 Ab）"""
    s = round(s) % 12; pc = round(c.root_pc + s) % 12; L = (c.symbol or "")[:1]
    d = next((d for d, x in c.tones if d and round(x) % 12 == s), None) or {0: 1, 1: 2, 2: 2, 3: 3, 4: 3, 5: 4, 6: 5, 7: 5, 8: 6, 9: 6, 10: 7, 11: 7}[s]
    if L not in "CDEFGAB" or not L: return PC[pc]
    l = ("CDEFGAB".index(L) + d - 1) % 7; a = (pc - (0, 2, 4, 5, 7, 9, 11)[l] + 6) % 12 - 6
    return "CDEFGAB"[l] + ("#" * a if a > 0 else "b" * -a) if abs(a) < 2 else PC[pc]
def _track(n): return n.line.of or n.line.name
def _cluster(w, k):
    t = w.song.tracks.get(k) if w.song is not None else None
    return getattr(t, "voicing", None) == "cluster"


def _bare(c): return (c.symbol or "").split("/")[0]


def _succ(n):
    """同一条线上接着的音；和弦轨里取下一次起音中离它最近的那个"""
    if not n.line.poly: return n.next
    ns = n.line.notes; i = n.i
    while i < len(ns) and ns[i].beat <= n.beat + E: i += 1
    t = [m for m in ns[i:i + 12] if m.beat <= ns[i].beat + E] if i < len(ns) else []
    return min(t, key=lambda m: abs(m.midi - n.midi), default=None)


def _stepout(n, g, lim=2.01):
    """倚音式的解决：下一音级进（≤2 半音）到说得过去的音，而且在本和弦内就解决，或只占了本和弦 ≤2 拍"""
    m = _succ(n)
    if m is None or m.beat - n.end > .51 or not 0 < abs(m.midi - n.midi) <= lim: return False
    if m.beat > g.b - E and min(n.end, g.b) - max(n.beat, g.a) > 2.01: return False
    g = _segat(n.line.w, m.beat)
    return g is None or g.cs is None or g.cs.ok(m.midi) or round(m.midi - g.c.root_pc) % 12 in g.cs.tones


def _passing(n):
    """一拍以内、同方向级进进又级进出的经过音"""
    p, m = n.prev, _succ(n)
    return not n.line.poly and n.dur <= 1.01 and p is not None and m is not None and n.beat - p.end < .02 and m.beat - n.end < .02 and 0 < abs(n.midi - p.midi) <= 2.01 and 0 < abs(m.midi - n.midi) <= 2.01 and (n.midi > p.midi) == (m.midi > n.midi)


NCT = ("nct_strong_leap", "nct_unclassified")                # harmony 的外音归类已经点到的音，这里不再重复


def _inside(n, g, lim=2.01):
    """在同一个和弦里就级进解决掉了"""
    m = _succ(n)
    if m is None or m.beat - n.end > .51 or m.beat > g.b - E or not 0 < abs(m.midi - n.midi) <= lim: return False
    mates = [x for x, *_ in g.notes if x is not n and _track(x) == _track(n) and abs(x.beat - n.beat) < .02]
    return not _isacc(n) or len(mates) < 2 or sum(x.end > m.beat + E for x in mates) >= 2                     # 整块重新奏过，不算一个声部在解决


def _stab(n, g, a):
    """伴奏块里的一员，块里其余的音都是这个和弦的：那么短促的一下也算弹错，不是经过和弦"""
    ns = [m for m, x, y in g.notes if m is not n and _track(m) == _track(n) and abs(m.beat - n.beat) < .02]
    return _isacc(n) and n.dur > .2 and len(ns) >= 2 and g.cs is not None and all(g.cs.ok(m.midi) for m in ns)


def _lingers(n):
    """低音守着上一个音进到新和弦：后面还守着，或随即级进走开，才算踏板或延迟，否则是踩错"""
    p, q = n.prev, n.next
    return p is not None and p.midi == n.midi and n.beat - p.end < .02 and q is not None and abs(q.midi - n.midi) <= 2.01


def _segat(w, beat):
    v = V(w); i = bisect.bisect_right([g.a for g in v.segs], beat + E) - 1 if len(v.segs) < 9 else _bis(v, beat)
    return v.segs[i] if i >= 0 and v.segs[i].b > beat + E else None


def _bis(v, beat):
    st = getattr(v, "_st", None)
    if st is None: st = v._st = [g.a for g in v.segs]
    return bisect.bisect_right(st, beat + E) - 1


def _pedal(n, g):
    """踏板：同一轨在前后和弦里都守着这个音高。挂四到了同根的和弦上还按着的那个四度，是没有解决的挂留，不是踏板"""
    k = _track(n)
    if g.prev is not None and quality(g.prev.c) in ("sus", "sus7") and round(g.prev.c.root_pc - g.c.root_pc) % 12 == 0 and _rel(n, g.c) == 5: return False
    return g.prev is not None and g.next is not None and all(any(_track(m) == k and m.midi == n.midi for m, *_ in s.notes) for s in (g.prev, g.next))


def _riff(n):
    """同一个短句（前一音→本音，时值相近）在全曲原样出现 ≥3 次：riff 守住不变、和弦在下面换，是布鲁斯与流行的常规写法"""
    l = n.line; c = getattr(l, "_riffs", None); k = lambda x: (x.prev.midi if x.i else None, x.midi, round(x.dur * 2))
    if c is None:
        c = l._riffs = {}
        for x in l.notes: c[k(x)] = c.get(k(x), 0) + 1
    return c[k(n)] >= 3


def _blue(n, key):
    """布鲁斯音：相对主音的 b3 b5 b7"""
    return round(n.midi - key.tonic_pc) % 12 in (3, 6, 10)


def _blue3(n, g):
    """大和弦上的小三度算不算布鲁斯音：蓝调、爵士里算；流行、嘻哈里大调的 b3、b7 算；别的语汇是写错了"""
    i = n.line.w.idiom; return i in ("blues", "jazz") or i in ("pop", "hiphop") and not is_minor(g.key) and _blue(n, g.key)


def _pent(n, key):
    """主调五声（大调 1 2 3 5 6，小调 1 b3 4 5 b7）"""
    return round(n.midi - key.tonic_pc) % 12 in ((0, 3, 5, 7, 10) if is_minor(key) else (0, 2, 4, 7, 9))


def _hard(w, g, k):
    """和声轨 k 在这段和弦里各个停住的整块排列"""
    return [(t, e, ns) for t, e, ns in V(w).stacks(k) if g.a - E <= t < g.b - E and _held(w, min(max(n.end for n in ns), g.b) - t)]


# ───────── 停在哪个音上 ─────────
@rule("avoid_note_held", "避免音停住不走", "jazz pop hiphop electronic film latin", "应当",
      "非低音声部在一个和弦里停 ≥1 拍的音，正好在某个和弦音上方半音（大三和弦上的 4、iii7 上的 b9 与 b13、vi7 上的 b13、属和弦上的 11），而且这个和弦音真的在响，之后又不级进解决",
      fix="移到相邻和弦音，或缩成半拍以内的经过音，或把和弦改成 sus4 / 加 #11", source="Nettles & Graf, The Chord Scale Theory；en.wikipedia.org/wiki/Avoid_note",
      exceptions="一拍以内同向级进穿过的经过音；属和弦的 b9、b13；布鲁斯的 I7、IV7；同一短句原样反复 ≥3 次的 riff；流行旋律守着主调五声、和弦在下面循环（≤2 拍，或同样处理 ≥3 次）；踏板（前后和弦都守着同一音）；弗里几亚调的 b2；被撞的和弦音没人奏",
      bad=[dict(key="C", chords="Imaj7", lead="4 - - -"), dict(key="G", idiom="pop", chords="V7sus4@2 V7@2 | I", pad=("(1 2 5) - - - | (1 3 5) - - -", dict(role="pad", at="G3")), pno=(". . (D4 F#4 C5) - | (D4 G4 B4) - - -", dict(role="chords"))), dict(key="C", chords="iii7 | vi7", lead="4 - - - | 1' - - -", pno=("(3 5 7 2') - - - | (1 3 5) - - -", dict(role="chords", at="C3")))],
      good=[dict(key="C", chords="Imaj7", lead="[4 3] - - -"), dict(key="C", tempo=90, chords="I | V", lead="1 2 3 4 | 5 - - -", bass="1 - 5 - | 5 - - -"), dict(key="C", tempo=160, chords="ii7 | V7 | Imaj7 | Imaj7", lead="[4 6] [1' 3'] 2' 1' | [7 1'] [7 6] [5 4] 2 | 3 - - 5 | 7 - - -", bass="2 4 6 b6 | 5 4 2 b2 | 1 3 5 6 | 5 3 2 1"),
            dict(key="C", idiom="pop", chords="V7sus4 | I", lead="1' - - - | 1' - - -", pno=("(5, 1 4) - - - | (1 3 5) - - -", dict(role="chords", at="C3"))),
            dict(key="C", tempo=100, chords="I7 | IV7 | ii7 | V7", lead="[. 5] [6 5] 1' - | [. 5] [6 5] 1' - | [. 5] [6 5] 1' - | [. 5] [6 5] 1' -", bass="1 - 5 - | 4 - 1' - | 2 - 6 - | 5 - 2 -")])
def _(w):
    v = V(w); hits = []; pent = {}
    for g in v.segs:
        if g.cs is None or not g.cs.avoid or w.idiom in ("blues", "jazz") and quality(g.c) == "dom" and round(g.c.root_pc - g.key.tonic_pc) % 12 in (0, 5): continue      # 布鲁斯的 I7、IV7
        for n, a, b in g.notes:
            if n.line.role == "bass" or not _in(w, n.line) or not _held(w, b - a) or g.cs.status(n.midi) != "避免": continue
            r = _rel(n, g.c); why = next(x[2] for x in g.cs.avoid if x[1] == r)
            if "提前泄底" in why or "挂留" in why: continue                     # 各有专门的规则
            below = (r - 1) % 12; oth = [m for m, x, y in g.notes if m is not n and min(y, b) - max(x, a) > .49]
            if oth and not any(_rel(m, g.c) == below for m in oth): continue
            if _passing(n) or r == 5 and _isacc(n) and any(_track(m) == _track(n) and _rel(m, g.c) == 4 for m in oth): continue      # 经过音；三音与十一同在一块排列里归 natural11_with_third
            if _stepout(n, g) or not _isacc(n) and _riff(n) or _pedal(n, g) and (_isacc(n) or w.idiom != "jazz"): continue
            if n.end > g.b + E and b - a <= 1.01 and g.next is not None and g.next.cs is not None and g.next.cs.ok(n.midi): continue       # 切分先现
            if round(n.midi - g.key.tonic_pc) % 12 == 1 and ("phrygian" in g.key.scale.name or g.key.scale.name in ("spanish_8", "locrian")): continue      # 弗里几亚的 b2 是特征音
            if not _isacc(n) and _pent(n, g.key) and w.idiom in ("pop", "hiphop", "electronic"):
                if b - a <= 2.01: continue
                pent.setdefault(round(n.midi) % 12, []).append(1)
            hits.append((g, n, a, below, why))
    for g, n, a, below, why in hits:
        if not _isacc(n) and len(pent.get(round(n.midi) % 12, [])) >= 3 or said(w, n, *NCT): continue
        yield Hit(a, (n.line,), f"{_nm(n)} 在 {g.c.symbol} 上停了 {min(n.end, g.b) - a:g} 拍，压在和弦音 {_nt(g.c, below)} 上方半音，两音互相抵消")


@rule("melody_not_available", "旋律音不在和弦也不在它的可用延伸里", "jazz blues hiphop electronic latin", "应当",
      "旋律音停住 ≥1 拍，既不是和弦音，也不是这个和弦（按它在调里的作用和去向）的可用延伸音或避免音，之后也不级进解决。换过和弦（重配和声）以后最常见。爵士以外的语汇只查调外的音",
      fix="换一个含这个旋律音的替代和弦，或让旋律改到和弦音；可用音查 python -m yue.chordscale \"和弦\" 调", source="Berklee OHARM-412 Reharmonization；Nettles & Graf",
      exceptions="和弦写成三和弦时，这一级本来的七音；一拍以内同向级进的经过音；布鲁斯音 b3 b5 b7；级进解决的倚音；反复 ≥3 次的 riff；大小三度、大小七度搞错由 wrong_third / wrong_seventh 报",
      bad=dict(key="C", chords="bIIImaj7", lead="7 - - -"), good=[dict(key="C", chords="IIImaj7", lead="7 - - -"), dict(key="C", chords="vi | IV", lead="5 - - - | 3 - - -"), dict(key="C", chords="bII7 | Imaj7", lead="5 - - - | 3 - - -"), dict(key="C", chords="ii7 | V7b9 | Imaj7", lead="3 - - - | b6 - - - | 5 - - -")])
def _(w):
    v = V(w); L = set(_lead(w))
    for g in v.segs:
        if g.cs is None: continue
        q = quality(g.c)
        for n, a, b in g.notes:
            if n.line not in L or not _held(w, b - a) or g.cs.status(n.midi) not in (("外音",) if w.idiom == "jazz" else ("外音", "避免")) or _blue(n, g.key) or _stepout(n, g) or _passing(n) or _riff(n): continue
            r = _rel(n, g.c)
            if w.idiom != "jazz" and (n.key.contains(n.midi) and not (w.idiom == "blues" and q == "dom" and r == 11) or n.next is not None and n.next.beat - n.end < .51 and abs(n.next.midi - n.midi) <= 2.01): continue
            if r in (3, 4) and w.idiom != "blues" or r == 11 and w.idiom != "blues" and q in ("dom", "min7") or r == 10 and q == "maj7": continue
            if n.end > g.b + E and b - a <= 1.01: continue
            yield Hit(a, (n.line,), f"旋律 {_nm(n)} 停在 {g.c.symbol}（{g.cs.zh}）上，它既不是和弦音也不是可用延伸；可用的是 {'、'.join(g.cs.spell(l, s) for l, s in g.cs.avail + g.cs.extra) or '和弦音'}")


@rule("wrong_third", "和弦说大三度，声部奏小三度（或相反）", "jazz blues pop hiphop electronic film ambient", "必须",
      "和弦有三音，某声部停住 ≥1 拍的（伴奏整块里的，再短也算）却是同根的另一种三度，也没有级进解决到三音。借用和弦（iv、bVI）处忘了改升降最常见",
      fix="按和弦改这个音的升降（C 大调 iv 上唱 b6，不唱 6），或改和弦性质", source="Aldwell & Schachter 借用和弦章；Mulholland & Hojnacki",
      exceptions="大三和弦、属和弦上的旋律 b3 是布鲁斯音：蓝调、爵士里合法，流行、嘻哈里大调的 b3、b7 合法，别的语汇不放行；#9 和弦；半音经过；延到下一和弦才成立的先现音",
      bad=[dict(key="C", chords="iv", lead="6 - - -"), dict(key="C minor", idiom="electronic", chords="V | i", lead="5 - - - | 1 - - -", cp=("7 [- 5,] - - | 1 - - -", dict(role="counter"))), dict(key="C", idiom="pop", chords="Imaj7 | IV", lead="5 - - - | 4 - - -", pno=("(1 b3 5) - - - | (4 6 1') - - -", dict(role="chords", at="C3")))],
      good=[dict(key="C", chords="iv", lead="b6 - - -"), dict(key="C", chords="I7", lead="b3 - 1 -"), dict(key="C", idiom="pop", chords="I | IV", lead="b3 - 1 - | 4 - - -"), dict(key="C", chords="V7#9", lead="b7 - - -", pno=("(5, 7, 4 b7) - - -", dict(role="chords", at="C3")))])
def _(w):
    for g in V(w).segs:
        t = g.c.degree(3); S = {round(s) % 12 for _, s in g.c.tones}
        if t is None or round(t) not in (3, 4) or {3, 4} <= S: continue
        o = 7 - round(t)
        for n, a, b in g.notes:
            if not _in(w, n.line) or _rel(n, g.c) != o or not (_held(w, b - a) or _stab(n, g, a)): continue
            if w.idiom == "blues" and (o == 3 or not _isacc(n)): continue                      # 布鲁斯里大和弦上的 b3 是本色，只查小和弦上弹出大三度
            if o == 3 and (not _isacc(n) and _blue3(n, g) or quality(g.c) == "dom" and w.idiom == "jazz" and any(_rel(m, g.c) == 4 and min(y, b) - max(x, a) > .24 for m, x, y in g.notes)): continue      # 旋律的蓝调三度；属和弦上的 #9
            m = n.next
            if _isacc(n):
                if _inside(n, g, 1.01) or b - a <= 1.01 and _inside(n, g): continue
            elif m is not None and m.beat - n.end < .51 and (abs(m.midi - n.midi) == 1 or b - a <= 1.01 and abs(m.midi - n.midi) == 2): continue
            if n.end > g.b + E and b - a <= 1.01 or said(w, n, *NCT): continue
            yield Hit(a, (n.line,), f"{g.c.symbol} 的三音是 {_nt(g.c, t)}，这里却停着 {_nm(n)}（{'大' if o == 4 else '小'}三度），大小三和弦打架")


@rule("third_clash", "大三度和小三度同时响", "pop hiphop electronic film ambient", "应当",
      "和弦的三音正响着，另一个声部同时奏同根的另一种三度，叠了半拍以上（停住一拍以上的由 wrong_third 说）：两个音差半音，听着像弹错", fix="按和弦改这个音的升降，或让出三音，或缩成十六分的经过音", source="Aldwell & Schachter 对斜",
      exceptions="流行、嘻哈里大调旋律的 b3、b7；#9 和弦；随即半音走到三音的倚音；两头都是半音的经过音；只占半拍、半音引进下一个音的（低音换和弦前的半音导入）", ear="停住",
      bad=dict(key="C", idiom="film", chords="V7 | I", lead="2' - - - | 1' - - -", mid=("[b7 - - 5] 5 - - | 5 - - -", dict(role="counter", at="C4")), pno=("(5, 7, 4) - - - | (1 3 5) - - -", dict(role="chords", at="C3"))),
      good=[dict(key="C", idiom="film", chords="V7 | I", lead="2' - - - | 1' - - -", mid=("[b7 7] 5 - - | 5 - - -", dict(role="counter", at="C4")), pno=("(5, 7, 4) - - - | (1 3 5) - - -", dict(role="chords", at="C3"))),
            dict(key="C", idiom="hiphop", chords="v7 | IV", bass="5, - 5 [. 7,] | 1 - - -", pno=("(5, b7, 4) - - - | (4 6 1') - - -", dict(role="chords", at="C3"))),
            dict(key="C", idiom="pop", chords="I7 | IV", lead="[b3 - - 1] 1 - - | 4 - - -", pno=("(1 3 b7) - - - | (4 6 1') - - -", dict(role="chords", at="C3")))])
def _(w):
    for g in V(w).segs:
        t = g.c.degree(3); S = {round(s) % 12 for _, s in g.c.tones}
        if t is None or round(t) not in (3, 4) or {3, 4} <= S: continue
        o = 7 - round(t)
        for n, a, b in g.notes:
            if not _in(w, n.line) or _rel(n, g.c) != o or o == 3 and not _isacc(n) and _blue3(n, g): continue
            d, m = max(((min(y, b) - max(x, a), m) for m, x, y in g.notes if _rel(m, g.c) == round(t)), key=lambda q: q[0], default=(0, None)); s = _succ(n)
            if d < .5 - E or s is not None and s.beat - n.end < .02 and abs(s.midi - n.midi) == 1 and (d < .51 or _rel(s, g.c) == round(t) or _passing(n) and abs(n.midi - n.prev.midi) == 1): continue
            if (n.line.of or n.line.name, round(a, 3)) in told(w, "wrong_third", "subtonic_over_dominant") or said(w, n, *NCT): continue
            yield Hit(a, (n.line,), f"{g.c.symbol} 的三音 {_nm(m)} 正响着，{_nm(n)} 和它同时响了 {d:g} 拍，大小三度撞在一起")


@rule("wrong_seventh", "大七与小七混用", "jazz blues pop film hiphop electronic", "应当",
      "属七、小七和弦上某声部停住大七音 ≥1 拍（伴奏整块里的，再短也算），或大七和弦上停住小七音，又不级进解决", fix="把这个音改成和弦写的那种七音，或改和弦记号", source="Berklee Online OHARM-212",
      exceptions="bebop 音阶的弱拍经过；布鲁斯；当拍换和弦的半音下行线",
      bad=[dict(key="C", chords="I7", lead="7 - - -"), dict(key="C", chords="Imaj7", lead="b7 - - -")], good=[dict(key="C", chords="I7", lead="b7 - - -"), dict(key="C", chords="I7", lead="[1' 7] [b7 6] 5 -")])
def _(w):
    for g in V(w).segs:
        q = quality(g.c); o = 11 if q in ("dom", "min7") else 10 if q in ("maj7", "augmaj") else None
        if o is None: continue
        for n, a, b in g.notes:
            if not _in(w, n.line) or _rel(n, g.c) != o or w.idiom == "blues" and not _isacc(n) or not (_held(w, b - a) or _stab(n, g, a)) or (_inside(n, g) if _isacc(n) else _stepout(n, g)) or n.end > g.b + E and b - a <= 1.01 or said(w, n, *NCT): continue
            yield Hit(a, (n.line,), f"{g.c.symbol} 的七音是 {_nt(g.c, 21 - o)}，这里停着 {_nm(n)}（{'大' if o == 11 else '小'}七度）")


@rule("root_over_maj7", "旋律停在主音，伴奏却有大七音", "jazz pop", "应当",
      "大七和弦上，旋律停在根音 ≥1 拍，伴奏里的大七音在它下方小二度或小九度", fix="这个和弦改成 Iadd6 或 I69（把 7 换成 6）", source="Pease & Pullig, Modern Jazz Voicings",
      exceptions="大七音离旋律两个八度以上；旋律音级进走开",
      bad=dict(key="C", chords="Imaj7", lead="1' - - -", pno=("(3 5 7) - - -", dict(role="chords", at="C4"))), good=dict(key="C", chords="Iadd6", lead="1' - - -", pno=("(3 5 6) - - -", dict(role="chords", at="C4"))))
def _(w): yield from _root7(w)


@rule("root_over_maj7_film", "旋律停在主音，铺底里却有大七音", "film", "建议",
      "同 root_over_maj7：大七和弦上旋律停在根音一拍以上，大七音正在它下方小二度或小九度", fix="大七音改六音，或移到旋律上方；要这层刺痛就留着", source="Pease & Pullig, Modern Jazz Voicings", exceptions="配乐里有意的刺耳；大七音离旋律两个八度以上；旋律音级进走开",
      bad=dict(key="C", chords="Imaj7", lead="1' - - -", pno=("(3 5 7) - - -", dict(role="chords", at="C4"))), good=dict(key="C", chords="Iadd6", lead="1' - - -", pno=("(3 5 6) - - -", dict(role="chords", at="C4"))))
def _(w): yield from _root7(w)


def _root7(w):
    L = set(_lead(w))
    for g in V(w).segs:
        if quality(g.c) not in ("maj7", "augmaj"): continue
        for n, a, b in g.notes:
            if n.line not in L or _rel(n, g.c) != 0 or not _held(w, b - a) or _stepout(n, g): continue
            m = next((m for m, x, y in g.notes if _isacc(m) and _rel(m, g.c) == 11 and round(n.midi - m.midi) in (1, 13) and _held(w, min(y, b) - max(x, a))), None)
            if m is not None: yield Hit(a, (n.line, m.line), f"旋律停在根音 {_nm(n)}，伴奏的大七音 {_nm(m)} 就在下方{'小二度' if n.midi - m.midi < 2 else '小九度'}，互相打架；{g.c.symbol} 改 {PC[round(g.c.root_pc) % 12]}6")


@rule("chromatic_unresolved", "变化音跳开没有去处", "jazz pop", "应当",
      "旋律里既非和弦音、又非可用延伸、又不在调内的音（≥半拍），后面跳开超过全音，再下一音也没有回到它的上下邻音", fix="跳开前补一个半音或全音的解决；或做成包抄：上邻、下邻、目标", source="Levine, The Jazz Theory Book",
      exceptions="布鲁斯音 b3 b5 b7；包抄；变化属和弦里的变化音；和弦-音阶内的音",
      bad=dict(key="C", chords="Imaj7", lead="3 #1 5 -"), good=[dict(key="C", chords="Imaj7", lead="3 #1 2 -"), dict(key="C", chords="Imaj7", lead="5 [4 #2] 3 -"), dict(key="C", chords="V7alt | Imaj7", lead="b6 b2 b7 5 | 3 - - -")])
def _(w):
    for l in _lead(w):
        for n in l.notes:
            if n.dur < .49 or n.key.contains(n.midi) or _blue(n, n.key): continue
            g = _segat(w, n.beat); m = n.next
            if g is None or g.cs is None or g.cs.ok(n.midi) or m is None or m.beat - n.end > 1 or abs(m.midi - n.midi) <= 2: continue
            k = m.next
            if k is not None and abs(k.midi - n.midi) <= 2 or g.next is not None and n.beat >= g.b - 1.01 and g.next.cs is not None and g.next.cs.status(n.midi) == "和弦音" or said(w, n, *NCT): continue
            yield Hit(n.beat, (l,), f"{_nm(n)} 不在调里也不属 {g.c.symbol}，却跳到 {_nm(m)}，没有级进交代")


@rule("bebop_alignment", "八分走句的正拍落不到和弦音", "jazz", "建议",
      "连续 ≥8 个级进八分音符，落在正拍上的音里和弦音不到一半，和声听不出来", fix="插一个半音经过音（bebop 音阶：属和弦加大七，大和弦加 #5），让和弦音回到正拍", source="Levine 第 8 章；David Baker, How to Play Bebop",
      exceptions="调式即兴；明确的包抄", bad=dict(key="C", chords="V7", lead="[6 5] [6 7] [1' 2'] [3' 4']"), good=dict(key="C", chords="V7", lead="[5' #4'] [4' 3'] [2' 1'] [7 6]"))
def _(w):
    for l in _lead(w):
        run = []
        for n in l.notes + [None]:
            if n is not None and abs(n.dur - .5) < .02 and (not run or n.beat - run[-1].end < .02 and 0 < abs(n.midi - run[-1].midi) <= 2): run.append(n); continue
            if len(run) >= 8:
                on = [x for x in run if w.on_beat(x.beat) and (g := _segat(w, x.beat)) and g.cs]
                k = [x for x in on if _segat(w, x.beat).cs.status(x.midi) == "和弦音"]
                if len(on) >= 4 and len(k) < len(on) / 2: yield Hit(run[0].beat, (l,), f"{len(run)} 个八分的走句，正拍上 {len(on)} 个音里只有 {len(k)} 个和弦音（{' '.join(_nm(x) for x in on)}）")
            run = [n] if n is not None and abs(n.dur - .5) < .02 else []


# ───────── 排列与延伸音 ─────────
def _pairs(w, k, g):
    """和声轨 k 的一段和弦里，同时停住的音两两配对（低, 高, 拍）"""
    seen = set()
    for t, e, ns in _hard(w, g, k):
        for i, x in enumerate(ns):
            for y in ns[i + 1:]:
                key = (round(x.midi), round(y.midi))
                if key not in seen and _held(w, min(x.end, y.end, g.b) - max(x.beat, y.beat, g.a)): seen.add(key); yield x, y, t


@rule("m9_between_voices", "排列里夹着小九度", "jazz pop film", "应当",
      "非属和弦的伴奏排列里，有两个停住的音相隔小九度（13 半音）", fix="把上方那个音降八度变成大七度，或换成不冲突的延伸音", source="Pease & Pullig, Modern Jazz Voicings",
      exceptions="属和弦根音上的 b9；音簇排列；踏板；流行与影视里小和弦加九音的 9–b3；三音与自然十一的冲突另有规则",
      bad=dict(key="C", chords="Imaj7", pno=("(7, 3 5 1') - - -", dict(role="chords", at="C4"))), good=[dict(key="C", chords="Imaj7", pno=("(1 3 5 7) - - -", dict(role="chords", at="C4"))), dict(key="C", chords="V7b9", pno=("(5, 4 7 b6') - - -", dict(role="chords", at="C3")))])
def _(w):
    for k in _acc(w):
        if _cluster(w, k): continue
        for g in V(w).segs:
            if quality(g.c) in ("dom", "sus7", "dim7", None, "power"): continue
            for x, y, t in _pairs(w, k, g):
                if round(y.midi - x.midi) != 13 or _rel(x, g.c) == 4 and _rel(y, g.c) == 5 or w.idiom != "jazz" and _rel(y, g.c) == 3 or _pedal(x, g) or _pedal(y, g): continue
                yield Hit(t, (k,), f"{g.c.symbol} 的排列里 {_nm(x)}–{_nm(y)} 是小九度，最刺耳的间隔；{_nm(y)} 降八度就成了大七度")


@rule("natural11_with_third", "大三音与自然十一同响", "jazz pop", "应当",
      "大三和弦或属和弦（没写 sus、11、add4）的伴奏里，自然十一停在大三音上方小二度或小九度超过 1 拍，也没有 4→3 解决", fix="十一音升成 #11，或把和弦写成 sus4，或去掉三音", source="Levine；Rawlins 评 The Jazz Theory Book（MTO 6.1）",
      exceptions="三音在上、四度在下成大七度的现代 sus 排列；符号写明 add4/add11；4→3 延留；1 拍以内的辅助和弦 IV/I",
      bad=dict(key="C", chords="V7", pno=("(5, 7, 4 1') - - -", dict(role="chords", at="C3"))), good=[dict(key="C", chords="V7", pno=("(5, 7, 4 6) - - -", dict(role="chords", at="C3"))), dict(key="C", chords="V7sus4", pno=("(5, 4 6 1') - - -", dict(role="chords", at="C3")))])
def _(w):
    for k in _acc(w):
        if _cluster(w, k): continue
        for g in V(w).segs:
            S = {round(s) % 12 for _, s in g.c.tones}
            if 4 not in S or 5 in S: continue
            for x, y, t in _pairs(w, k, g):
                if _rel(x, g.c) == 4 and _rel(y, g.c) == 5 and round(y.midi - x.midi) in (1, 13):
                    if min(y.end, g.b) - y.beat <= 1.01 or y.next is not None and round(y.next.midi - y.midi) in (-1, -2): continue
                    yield Hit(t, (k,), f"{g.c.symbol} 里三音 {_nm(x)} 和十一音 {_nm(y)} 同时停着，差{'小二度' if y.midi - x.midi < 2 else '小九度'}")


@rule("sus_with_third", "挂留和弦里有人奏三音", "jazz pop", "应当",
      "sus4 类和弦的时段里，某声部停住大三音 ≥1 拍，不是由四音级进解决过来的", fix="删掉三音；要解决就写成两个和弦 V7sus4 V7", source="Levine, The Jazz Theory Book 第 3 章",
      exceptions="4→3 解决；三音放在四音上方大七度的现代排列",
      bad=dict(key="C", chords="V7sus4", lead="7 - - -"), good=[dict(key="C", chords="V7sus4 V7", lead="1' - 7 -"), dict(key="C", chords="V9sus4", lead="6 - - -")])
def _(w):
    for g in V(w).segs:
        S = {round(s) % 12 for _, s in g.c.tones}
        if quality(g.c) not in ("sus", "sus7") or 5 not in S or 4 in S: continue
        for n, a, b in g.notes:
            if not _in(w, n.line) or _rel(n, g.c) != 4 or not _held(w, b - a): continue
            if n.prev is not None and round(n.prev.midi - n.midi) == 1 and n.beat > g.a + E or n.end > g.b + E and b - a <= 1.01: continue
            if any(_rel(m, g.c) == 5 and round(n.midi - m.midi) == 11 for m, x, y in g.notes) or _stepout(n, g, 1.01) and b - a <= 2: continue
            yield Hit(a, (n.line,), f"{g.c.symbol} 是挂留和弦，{_nm(n)} 却是它的三音，与四音 {_nt(g.c, 5)} 差半音")


@rule("sharp9_below_third", "#9 排在大三音下面", "jazz blues pop", "应当",
      "属和弦的伴奏排列里，#9 停在大三音下方小二度，上面又没有另一个 #9", fix="#9 升八度，放到三音上方大七度：根 3 b7 #9", source="Levine, The Jazz Piano Book",
      exceptions="布鲁斯里 b3 碾向 3 的短装饰（不足 1 拍）；旋律声部；音簇",
      bad=dict(key="C", chords="V7#9", pno=("(b7, 7, 4 5) - - -", dict(role="chords", at="C4"))),
      good=dict(key="C", chords="V7#9", pno=("(5, 7, 4 b7) - - -", dict(role="chords", at="C3"))))
def _(w):
    for k in _acc(w):
        if _cluster(w, k): continue
        for g in V(w).segs:
            if quality(g.c) != "dom": continue
            for x, y, t in _pairs(w, k, g):
                if _rel(x, g.c) == 3 and round(y.midi - x.midi) == 1 and not any(_rel(m, g.c) == 3 and m.midi > y.midi for m, *_ in g.notes if _track(m) == k):
                    yield Hit(t, (k,), f"{g.c.symbol} 的 #9（{_nm(x)}）压在三音 {_nm(y)} 正下方半音，听成弹错；移高八度")


@rule("b9_vs_9", "同一个属和弦里 b9 与 9 同时响", "jazz blues pop hiphop electronic film latin", "必须",
      "属和弦里根音上方小九度与大九度两种音同时停住 ≥1 拍", fix="全体声部统一用一种九音，记号写清是 9 还是 b9", source="Nettles & Graf；Mulholland & Hojnacki",
      exceptions="9 半音滑向 b9 的旋律进行；行走低音的经过音；不足 1 拍的装饰",
      bad=dict(key="C", chords="V7b9", pno=("(5, 7, 4 b6) - - -", dict(role="chords", at="C3")), lead="6 - - -"), good=dict(key="C", chords="V7b9", pno=("(5, 7, 4 b6) - - -", dict(role="chords", at="C3")), lead="b6 - 5 -"))
def _(w):
    for g in V(w).segs:
        if quality(g.c) != "dom": continue
        f = [x for x in g.notes if _rel(x[0], g.c) == 1 and x[0].line.role != "bass" and _in(w, x[0].line)]
        n9 = [x for x in g.notes if _rel(x[0], g.c) == 2 and x[0].line.role != "bass" and _in(w, x[0].line)] if f else []
        for x in n9:
            y = next((y for y in f if _held(w, min(x[2], y[2]) - max(x[1], y[1]))), None)
            if y is None or x[0].next is not None and x[0].next.midi == x[0].midi - 1: continue
            yield Hit(max(x[1], y[1]), (x[0].line, y[0].line), f"{g.c.symbol} 上同时响着 9（{_nm(x[0])}）和 b9（{_nm(y[0])}）"); break


@rule("altered5_with_natural5", "变化五音的和弦里又弹纯五", "jazz film pop", "应当",
      "和弦的五音是 b5 或 #5（半减、减、增、alt、7#5、7b5），某声部却停住纯五 ≥1 拍（低音线 ≥2 拍）", fix="改弹 b5 / #5；若五音本来该留着，把记号写成 b13 或 #11", source="Mulholland & Hojnacki, The Berklee Book of Jazz Harmony",
      exceptions="b13、#11 记号（纯五可留）；行走低音的经过",
      bad=[dict(key="C", chords="V7alt", bass="5 - 2' -"), dict(key="C minor", chords="iiø7", lead="#6 - - -")], good=[dict(key="C", chords="V7alt", bass="5 - 7 -"), dict(key="C", chords="V7b13", bass="5 - 2' -")])
def _(w):
    for g in V(w).segs:
        S = {round(s) % 12 for _, s in g.c.tones}; f = g.c.degree(5); q = quality(g.c)
        if 7 in S or q in (None, "power", "sus", "sus7") or f is None and not (q == "dom" and "alt" in g.c.symbol): continue
        for n, a, b in g.notes:
            if not _in(w, n.line) or _rel(n, g.c) != 7 or not _held(w, b - a) or n.line.role == "bass" and b - a < 1.99 or _stepout(n, g) or said(w, n, *NCT): continue
            yield Hit(a, (n.line,), f"{g.c.symbol} 的五音是变化的，这里却停着纯五 {_nm(n)}")


@rule("b13_beside_5", "b13 紧贴着纯五", "jazz film", "应当",
      "属和弦伴奏排列里，b13 停在纯五上方小二度或小九度", fix="去掉纯五，让 b13 代替它", source="Nettles & Graf；Pease & Pullig",
      exceptions="低音轨里的五音；音簇", bad=dict(key="C", chords="V7b13", pno=("(7, 2 b3 4) - - -", dict(role="chords", at="C4"))), good=dict(key="C", chords="V7b13", pno=("(7, b3 4 6) - - -", dict(role="chords", at="C4"))))
def _(w):
    for k in _acc(w):
        if _cluster(w, k): continue
        for g in V(w).segs:
            if quality(g.c) != "dom": continue
            for x, y, t in _pairs(w, k, g):
                if _rel(x, g.c) == 7 and round(y.midi - x.midi) in (1, 13): yield Hit(t, (k,), f"{g.c.symbol} 的 b13（{_nm(y)}）紧贴纯五 {_nm(x)}")


@rule("top_m2", "块状和声顶上两声只差半音", "jazz", "应当",
      "三声以上同起的伴奏块，最高两音相差小二度且停住，而这一轨就是当时的最高声部", fix="顶下那个音换成下一个和弦音或延伸音（Cmaj7 顶音是 C 时用 A 代 B）", source="Pease & Pullig, Modern Jazz Voicings",
      exceptions="音簇排列；另有旋律在上方", bad=dict(key="C", chords="Imaj7", pno=("(3 5 7 1') - - -", dict(role="chords", at="C4"))), good=dict(key="C", chords="Imaj7", pno=("(3 5 6 1') - - -", dict(role="chords", at="C4"))))
def _(w):
    lead = _lead(w)
    for k in _acc(w):
        if _cluster(w, k): continue
        seen = set()
        for t, e, ns in V(w).stacks(k):
            if len(ns) < 3 or round(ns[-1].midi - ns[-2].midi) != 1 or not _held(w, min(ns[-1].end, ns[-2].end) - t) or ns[-1].beat < t - E: continue
            if any((m := l.at(t)) and m.midi >= ns[-1].midi for l in lead): continue
            g = _segat(w, t); key = (g.i if g else t, ns[-1].midi)
            if key in seen: continue
            seen.add(key); yield Hit(t, (k,), f"顶上两声 {_nm(ns[-2])}–{_nm(ns[-1])} 只差半音，最高音听不清")


@rule("ii_thirteenth", "V 前面的小七和弦里放了 13", "jazz", "建议",
      "小七和弦接上方四度的属和弦，伴奏里停着小七和弦的大六度，也就是属和弦的三音，V 还没来就泄了底", fix="用 9、11 代替 13", source="Berklee 可用延伸表；en.wikipedia.org/wiki/Avoid_note",
      exceptions="多利亚 vamp；旋律音；真正的 m6 和弦", bad=dict(key="C", chords="ii7 V7", pno=("(4 6 7 1') - (4 5 7 2') -", dict(role="chords", at="C3"))), good=dict(key="C", chords="ii7 V7", pno=("(4 6 1' 3') - (4 6 7 2') -", dict(role="chords", at="C3"))))
def _(w):
    for g in V(w).segs:
        if g.cs is None or not any("提前泄底" in a[2] for a in g.cs.avoid) or g.key.scale.name == "dorian": continue
        for n, a, b in g.notes:
            if _in(w, n.line) and _isacc(n) and _rel(n, g.c) == 9 and _held(w, b - a): yield Hit(a, (n.line,), f"{g.c.symbol} 里的 {_nm(n)} 是下一个 {g.next.c.symbol} 的三音"); break


def _explicit(c):
    """记号里明写出来的延伸音 [(记号, 半音)]：变化音逐个算，自然延伸只算最高一个；alt 另算"""
    s = _bare(c); alt = "alt" in s; out = []
    nat = [(d, x) for d, x in c.tones if d in (9, 11, 13) and round(x) == {9: 14, 11: 17, 13: 21}[d]]
    for d, x in c.tones:
        if d in (9, 11, 13) and round(x) != {9: 14, 11: 17, 13: 21}[d]: out.append((("b" if round(x) < {9: 14, 11: 17, 13: 21}[d] else "#") + str(d), round(x) % 12))
    if nat and not alt:
        d, x = max(nat); out.append((str(d), round(x) % 12))
    return alt, out


@rule("named_tension_missing", "记号写了延伸音却没人奏", "jazz pop", "应当",
      "和弦记号里写明的延伸音（9 b9 #9 11 #11 13 b13），在整个和弦时段里没有任何声部奏到", fix="换用能装下它的排列，或把记号里的延伸音删掉；alt 至少要有一个变化音", source="Berklee OHARM-212（记号写什么就听到什么）",
      exceptions="没有和声轨；不足 1 拍的和弦", bad=dict(key="C", chords="IVmaj7#11", bass="4 - - -", pno=("(6, 1 3 5) - - -", dict(role="chords", at="C4"))), good=dict(key="C", chords="IVmaj7#11", bass="4 - - -", pno=("(6, 7, 3 5) - - -", dict(role="chords", at="C4"))))
def _(w):
    ac = set(_acc(w))
    if not ac: return
    for g in V(w).segs:
        if g.b - g.a < .99 or not any(_track(n) in ac for n, *_ in g.notes): continue
        alt, ex = _explicit(g.c); have = {_rel(n, g.c) for n, *_ in g.notes}
        miss = [] if not ex else ([("alt", 0)] if not have & {x for _, x in ex} | (have & {6}) else []) if alt else [(l, x) for l, x in ex if x not in have]
        if miss: yield Hit(g.a, tuple(ac & {_track(n) for n, *_ in g.notes}), f"{g.c.symbol} 写了 " + "、".join(f"{l}（{_nt(g.c, x)}）" if l != "alt" else "alt，却一个变化音（b9 #9 #11 b13）都没有" for l, x in miss) + ("" if miss[0][0] == "alt" else "，却没有任何声部奏它"))


@rule("defining_tone_missing", "七和弦里没有三音或七音", "jazz", "应当",
      "七和弦（≥2 拍）里已有伴奏在奏，但全体声部都没有三音，或都没有七音，听不出是大七、属七还是小七", fix="至少一条轨奏 3 和 7（shell 或 rootless 排列）", source="Berklee OHARM-212 guide tones",
      exceptions="单线条段落；强力和弦；挂留和弦", bad=dict(key="C", chords="IVmaj7", bass="4 - - -", pno=("(4 1') - - -", dict(role="chords", at="C3"))), good=dict(key="C", chords="IVmaj7", bass="4 - - -", pno=("(6 3') - - -", dict(role="chords", at="C3"))))
def _(w):
    ac = set(_acc(w))
    for g in V(w).segs:
        t, s = g.c.degree(3), g.c.degree(7)
        if t is None or s is None or g.b - g.a < 1.99 or quality(g.c) in ("dim7", "dim") or not any(_track(n) in ac for n, *_ in g.notes): continue
        have = {_rel(n, g.c) for n, *_ in g.notes}; miss = [(nm, x) for nm, x in (("三音", t), ("七音", s)) if round(x) % 12 not in have]
        if miss: yield Hit(g.a, tuple(ac), f"{g.c.symbol} 整段没人奏" + "、".join(f"{nm} {_nt(g.c, x)}" for nm, x in miss) + "，和弦性质听不出来")


def _alone(w): return not _acc(w) and not any(l.drums for l in w.lines)


@rule("horns_thin_symbol", "没有和声乐器时，几条线合起来听不出这个和弦", "jazz", "建议",
      "没有和声轨的编制（萨克斯四重奏等），三个以上声部在响：属七类和弦满一小节却始终没有三音或七音；或记号里写明的变化音（b9 #9 #11 b13）没有任何声部奏", fix="让一条内声部走三音–七音的导向线；用不着的变化音从记号里删掉",
      exceptions="根七、根三交替的两音壳（在场的三音或七音，和前后和弦的三音或七音在同一条线上级进相连）；两个以下声部；挂留和弦", source="Berklee OHARM-212 guide tones；Bud Powell 式两音壳",
      bad=[dict(key="C", chords="V7 | Imaj7", a="5 - - -", b="2 - - - | 3 - - -", c=("5, - - - | 1 - - -", dict(at="C3")), d1=("2 - - - | 5 - - -", dict(at="C3"))), dict(key="C", chords="V7b9 | Imaj7", a="5 4 - - | 5 - - -", b="7, - - - | 1 - - -", c=("5, - - - | 1 - - -", dict(at="C3")))],
      good=[dict(key="C", chords="ii7 | V7 | Imaj7", a="5 - 6 - | 5 - - - | 3 - - -", b="1 - - - | 7, - - - | 7, - - -", c=("2 - - - | 5, - - - | 1 - - -", dict(at="C3")))])
def _(w):
    if not _alone(w): return
    for g in V(w).segs:
        ls = {n.line for n, *_ in g.notes}
        if len(ls) < 3 or g.b - g.a < 1.99: continue
        have = {_rel(n, g.c) for n, *_ in g.notes}; t, s = g.c.degree(3), g.c.degree(7); bar = w.meter_at(g.a).bar
        guide = lambda q: {round(q.c.root_pc + x) % 12 for d in (3, 7) if (x := q.c.degree(d)) is not None}

        def shell():
            for n, a, b in g.notes:
                if round(n.midi) % 12 not in guide(g): continue
                for q, m in ((g.prev, n.prev), (g.next, n.next)):
                    if q is not None and m is not None and abs(m.midi - n.midi) <= 2.01 and round(m.midi) % 12 in guide(q): return True
        if t is not None and s is not None and round(t) == 4 and round(s) == 10 and g.b - g.a >= bar - E:
            miss = [(k, x) for k, x in (("三音", t), ("七音", s)) if round(x) % 12 not in have]
            if miss and not shell(): yield Hit(g.a, tuple(ls), f"{g.c.symbol} 满一小节，{len(ls)} 条线合起来没有" + "、".join(f"{k} {_nt(g.c, x)}" for k, x in miss) + "，听不出是属七"); continue
        alt, ex = _explicit(g.c); un = [(k, x) for k, x in ex if k[0] in "b#" and x not in have]
        if un and not alt: yield Hit(g.a, tuple(ls), f"{g.c.symbol} 记了 " + "、".join(f"{k}（{_nt(g.c, x)}）" for k, x in un) + "，没有一条线奏它")


@rule("horns_hollow", "四支管只剩两个音级", "jazz", "应当", "没有和声乐器的编制，四条线一起响着，连续两拍以上合起来却只有两个不同的音级，而和弦有三个以上的音：和声在这里掏空了",
      fix="让一条内声部落到缺的三音、七音或五音上，另一条别再重复旋律音", source="Berklee OHARM-212：四声部先给齐导向音，再加倍", exceptions="全体同一个音（齐奏）；段落最后一小节收在主和弦上；和弦记号本身只有两个音",
      bad=dict(key="C", form="A:2", chords="ii7 | V7", a="4 - 6 - | 7 - - -", b="6, - 4 - | 4 - - -", c=("4 - 6, - | 2 - - -", dict(at="C3")), d1=("2 - 4 - | 5, - - -", dict(at="C3"))), good=dict(key="C", form="A:2", chords="ii7 | V7", a="4 - 6 - | 7 - - -", b="6, - 1 - | 4 - - -", c=("1 - 4 - | 2 - - -", dict(at="C3")), d1=("2 - 2 - | 5, - - -", dict(at="C3"))))
def _(w):
    if not _alone(w): return
    ls = [l for l in w.mono() if l.role not in ("fx", "texture")]
    if len({l.of or l.name for l in ls}) < 4: return
    ends = {w.bar_of(x[2] - .01) for x in w.sections}; run = None; ts = sorted({round(t, 4) for l in ls for n in l.notes for t in (n.beat, n.end)})
    for a, b in zip(ts, ts[1:]):
        on = [n for l in ls if (n := l.at(a + 1e-4))]; pcs = {round(n.midi) % 12 for n in on}; c = w.chord_at(a + 1e-4)
        ok = len({n.line for n in on}) >= 4 and len(pcs) == 2 and c is not None and len(c.tones) >= 3 and not (w.bar_of(a) in ends and c.root_pc is not None and round(c.root_pc - w.key_at(a).tonic_pc) % 12 == 0)
        if ok: run = (run[0], b, run[2] | pcs) if run and abs(run[1] - a) < 1e-3 else (a, b, pcs)
        if run and (not ok or b == ts[-1]):
            if run[1] - run[0] >= 2 - E and len(run[2]) == 2: c = w.chord_at(run[0] + 1e-4); yield Hit(run[0], tuple(ls), f"{c.symbol} 这里四条线响了 {run[1] - run[0]:g} 拍，合起来只有 {'、'.join(sorted({re.sub(r'-?[0-9]+$', '', _nm(n)) for l in ls if (n := l.at(run[0] + 1e-4))}))} 两个音级")
            run = None


@rule("all_stop_often", "全体一起停得太多", "jazz", "建议", "没有鼓、和声轨、拨奏低音撑着的编制，全体同时静音 0.8 拍以上（且 0.7 秒以上）的地方，不在段尾也不在声明的句尾，全曲满三处",
      fix="留一两条线把长音按过去，或让低音走一步接上；真要停的只留最要紧的一处", exceptions="写了 hold 或 plan 里声明的句尾；自由速度的段落", source="无节奏组合奏的写法惯例：节拍要有人接着",
      bad=dict(key="C", form="A:8", chords="Imaj7", tempo=66, a="3 - 5 . | 6 - 5 . | 3 - 2 . | 1 - - - | 3 - 5 . | 3 - 2 . | 1 - - - | 1 - - .", b="1 - 3 . | 4 - 3 . | 1 - 7, . | 1 - - - | 1 - 3 . | 1 - 7, . | 1 - - - | 1 - - ."),
      good=dict(key="C", form="A:8", chords="Imaj7", tempo=66, a="3 - 5 . | 6 - 5 . | 3 - 2 . | 1 - - - | 3 - 5 . | 3 - 2 . | 1 - - - | 1 - - .", b="1 - 3 - | 4 - 3 - | 1 - 7, - | 1 - - - | 1 - 3 - | 1 - 7, - | 1 - - - | 1 - - ."))
def _(w):
    if not _alone(w) or w.song is None or any(l.role == "bass" and l.family in ("bass", "plucked") for l in w.lines): return
    from .form import parse_plan
    ends = {round(x[2], 2) for x in w.sections} | {round(w.end, 2)}; held = {w.bar_of(q) for h, _ in w.song._holds for q in w.song.pos(h)}
    for _, _, i, _, a, kw in claimed(w, 'plan'):
        try: ps = parse_plan(str(a[0] if a else kw.get('text', '')))[0]
        except Exception: continue
        for q in ps: i = min(i + q.n + q.ext, len(w.bars)); ends.add(round(w.song.barb[i], 2))
    ns = sorted((n.beat, n.end) for l in w.lines for n in l.notes); out, e = [], ns[0][1] if ns else 0
    for a, b in ns:
        if a - e >= .8 - E and w.song.tm(a) - w.song.tm(e) >= .7 and w.bar_of(e) not in held and not any(e - E <= x <= a + E for x in ends): out.append(e)
        e = max(e, b)
    if len(out) >= 3: yield Hit(out[0], (), f"全体一起停了 {len(out)} 处（{'、'.join(w.where(x) for x in out[:6])}），没有节奏组，一停就断一次气")


@rule("head_never_varied", "同一段主题四遍一个样", "jazz", "建议", "慢速爵士（四分音符 90 以下）里，同一个字母的段落出现四次以上，开头四小节的旋律音级与起音位置次次分毫不差：标准曲的惯例是每回都改述一点",
      fix="至少有一遍改述：提前或推后几个音、换掉句尾、用装饰音填长音", exceptions="有意守住不变的固定旋律；和声、配器、调逐次变化时，不改也可以", source="爵士民谣的演奏惯例（melodic paraphrase）",
      bad=dict(key="C", tempo=66, form="A:4 A:4 A:4 A:4", chords="Imaj7", v="3 - 5 6 | 5 - 3 2 | 1 2 3 5 | 2 - - ."), good={"key": "C", "tempo": 66, "form": "A:4 A:4 A:4 A:4", "chords": "Imaj7", "v@A": "3 - 5 6 | 5 - 3 2 | 1 2 3 5 | 2 - - .", "v@A#3": ". 3 [5 6] 6 | 5 - 3 2 | 1 2 3 5 | 2 - - ."})
def _(w):
    if w.song is None or w.tempo > 90: return
    by = {}
    for s in w.song.secs: by.setdefault(s.label.rstrip("'"), []).append(s)
    for lab, ss in by.items():
        if len(ss) < 4 or min(s.bars for s in ss) < 4: continue

        def tune(s):
            a, b = w.song.barb[s.start], w.song.barb[s.start + 4]; c = [[(round(n.beat - a, 2), round(n.pc)) for n in l.notes if a - E <= n.beat < b - E] for l in w.mono("lead", "voice", "counter")]
            return [tuple(x) for x in c if len(x) >= 6]
        ts = [tune(s) for s in ss]; same = next((x for x in ts[0] if all(x in t for t in ts[1:])), None)
        if same: yield Hit(w.song.barb[ss[-1].start], (), f"{lab} 的开头四小节出现 {len(ss)} 次，{len(same)} 个音的音级和位置一次也没变")


@rule("rootless_without_bass", "无根音排列下面没有低音", "jazz pop", "应当",
      "伴奏奏着带三音的和弦，却没有任何声部奏根音或指定低音，连续 ≥2 小节", fix="加低音轨奏根音，或换 shell 排列（根 3 7）", source="Levine, The Jazz Piano Book",
      exceptions="独奏引子里一两个漂浮和弦；踏板音已在低音", bad=dict(key="C", chords="ii7 | V7", pno=("(4 6 1' 3') - - - | (4 6 7 3') - - -", dict(role="chords", at="C3"))),
      good=dict(key="C", chords="ii7 | V7", pno=("(4 6 1' 3') - - - | (4 6 7 3') - - -", dict(role="chords", at="C3")), bass="2 - - - | 5 - - -"))
def _(w):
    ac = set(_acc(w)); run = []
    for g in V(w).segs + [None]:
        bare = False
        if g is not None and g.c.degree(3) is not None:
            have = {_rel(n, g.c) for n, *_ in g.notes}; acc = {_rel(n, g.c) for n, *_ in g.notes if _track(n) in ac}
            low = [n for n, *_ in g.notes if n.line.role == "bass"]
            bare = len(acc) >= 3 and round(g.c.degree(3)) % 12 in acc and 0 not in have and round(g.c.bass() - g.c.root_pc) % 12 not in have and not low
        if bare: run.append(g); continue
        if run and run[-1].b - run[0].a >= 2 * w.meter_at(run[0].a).bar - E and not any(abs(b - x.a) < .01 for _, b in told(w, "bass_symbol_mismatch") for x in run): yield Hit(run[0].a, tuple(ac), f"{'、'.join(x.c.symbol for x in run[:4])} 连着没有一个声部奏根音，听成别的和弦（{run[0].c.symbol} 会听成 {_nt(run[0].c, run[0].c.degree(3))} 上的和弦）")
        run = []


@rule("guide_tone_break", "七音没有级进走", "jazz", "建议",
      "伴奏轨里五度下行的七和弦连接（ii–V、V–I），前一和弦的七音没有保持，也没有级进到后一和弦；全轨过半如此", fix="用 rootless 或 shell 排列按最近距离连接，ii 的七音下行半音成 V 的三音", source="Berklee OHARM-212 第 3 课",
      exceptions="换音区的段落起点；常数结构平移；单音伴奏", bad=dict(key="C", chords="ii7 V7", pno=("(2 4 6 1') - (5, 2, 4, 5) -", dict(role="chords", at="C3"))), good=dict(key="C", chords="ii7 V7", pno=("(4 6 1' 3') - (4 6 7 2') -", dict(role="chords", at="C3"))))
def _(w):
    for k in _acc(w, "chords"):
        st = V(w).stacks(k); tot, brk = 0, []
        for g in V(w).segs:
            if g.next is None or g.c.degree(7) is None or g.next.c.degree(3) is None or round(g.next.c.root_pc - g.c.root_pc) % 12 != 5: continue
            A = [s for s in st if g.a - E <= s[0] < g.b - E and len(s[2]) >= 3]; B = [s for s in st if g.next.a - E <= s[0] < g.next.b - E and len(s[2]) >= 3]
            if not A or not B: continue
            p = [n.midi for n in A[-1][2] if _rel(n, g.c) == round(g.c.degree(7)) % 12]
            if not p: continue
            tot += 1
            if not any(-2.1 < m.midi - x < 1.1 for x in p for m in B[0][2]): brk.append((g, p[0]))
        if brk and len(brk) > tot / 2: yield Hit(brk[0][0].next.a, (k,), f"{tot} 处五度下行里有 {len(brk)} 处七音没有接住：{brk[0][0].c.symbol} 的 {PC[round(brk[0][1]) % 12]} 到 {brk[0][0].next.c.symbol} 时既没保持也没下行")


@rule("root_position_planing", "伴奏全是原位整块平移", "jazz", "应当",
      "四声以上的和声轨连续 ≥3 次换和弦，每次最低音都是根音、全部声部同向移动且步幅相差 ≤1 半音，和弦性质又不相同", fix="改用 rootless 或 shell 排列，让共同音留住、其余就近移动", source="Pease & Pullig, Modern Jazz Voicings",
      exceptions="常数结构（同一种和弦平移）；强力和弦与三声壳排列；声明的平行和声", bad=dict(key="C", chords="ii7 | iii7 | IVmaj7 | V7", pno=("(2 4 6 1') - - - | (3 5 7 2') - - - | (4 6 1' 3') - - - | (5 7 2' 4') - - -", dict(role="chords", at="C3"))),
      good=dict(key="C", chords="ii7 | iii7 | IVmaj7 | V7", pno=("(4 6 1' 3') - - - | (5 7 2' 4') - - - | (3 6 1' 5') - - - | (4 6 7 3') - - -", dict(role="chords", at="C3"))))
def _(w):
    for k in _acc(w):
        st = V(w).stacks(k); run = []
        def bad(x, y):
            (gx, a), (gy, b) = x, y
            if gy.i != gx.i + 1 or len(a) != len(b) or len(a) < 4 or _rel(a[0], gx.c) or _rel(b[0], gy.c): return False
            d = [q.midi - p.midi for p, q in zip(a, b)]
            return (all(z > 0 for z in d) or all(z < 0 for z in d)) and max(d) - min(d) <= 1.01
        firsts = []
        for g in V(w).segs:
            s = next((s for s in st if g.a - E <= s[0] < g.b - E), None)
            if s: firsts.append((g, s[2]))
        for i, x in enumerate(firsts + [None]):
            if x is not None and (not run or bad(run[-1], x)): run.append(x); continue
            if len(run) >= 4 and len({quality(g.c) for g, _ in run}) > 1: yield Hit(run[0][0].a, (k,), f"{' '.join(g.c.symbol for g, _ in run[:6])} 全是原位整块平移，没有声部连接")
            run = [x] if x is not None else []


# ───────── 行走低音 ─────────
def _walk(w):
    """行走低音的小节：[(线, 小节号, [每拍起音的音])]，每拍都有起音才算"""
    out = []
    for l in w.mono("bass"):
        at = {round(n.beat, 3): n for n in l.notes}
        for i, a in enumerate(w.bars):
            m = w.meters[i]
            if m.den != 4 or m.num not in (3, 4): continue
            ns = [at.get(round(a + b, 3)) for b in m.beats]
            if all(ns) and sum(1 for n in l.notes[max(0, ns[0].i):ns[-1].i + 1]) <= m.num + 2: out.append((l, i, ns))
    return out


@rule("walk_root_on_change", "行走低音换和弦时没踩到和弦", "jazz", "应当",
      "行走低音里，新和弦的第一拍既不是根音、三音、五音，也不是级进经过的七音；或全曲换和弦处踩根音的不到一半", fix="新和弦首拍踩根音，经过音放到第二、四拍", source="Rufus Reid, The Evolving Bassist；Berklee",
      exceptions="踏板与延迟（守着上一个音，随后级进走开）；半音线前一拍已踩根音；级进穿过的七音", bad=dict(key="C", chords="ii7 | V7", bass="1' 4 2 6 | 4 2 6 b2"),
      good=[dict(key="C", tempo=160, chords="ii7 | V7 | Imaj7 | Imaj7", bass="2 4 6 b6 | 5 4 2 b2 | 1 3 5 6 | 7 6 5 3"), dict(key="F", tempo=140, chords="I7 | IV7 | I7 | I7 | IV7 | #ivo7 | I7 | VI7 | ii7 | V7 | I7 VI7 | ii7 V7",
                 bass="1 3 5 3 | 4 6 1' 7 | 1' 6 5 3 | 1 b3 3 b5 | 4 6 1' 6 | #4 6 1' #2' | 5 3 1 b7, | 6, 7, #1 3 | 2 4 6 b6 | 5 4 2 7, | 1 3 6 #1 | 2 b6 5 7,")])
def _(w):
    ws = _walk(w)
    if not ws: return
    hit, tot, root = [], 0, 0
    for l, i, ns in ws:
        for g in V(w).segs[max(0, _bis(V(w), ns[0].beat)):]:
            if g.a > ns[-1].beat + E: break
            n = next((n for n in ns if abs(n.beat - g.a) < .01), None)
            if n is None or g.b - g.a < 1.99: continue
            r = _rel(n, g.c); tri = {0, round(g.c.bass() - g.c.root_pc) % 12} | {round(s) % 12 for d, s in g.c.tones if d in (3, 4, 5)}; tot += 1; root += r in (0, round(g.c.bass() - g.c.root_pc) % 12)
            p, q = n.prev, n.next
            if r in tri or p is not None and (_lingers(n) or _rel(p, g.c) == 0 and abs(p.midi - n.midi) <= 2.01): continue
            if r in {round(s) % 12 for _, s in g.c.tones} and p is not None and q is not None and 0 < abs(p.midi - n.midi) <= 2 and 0 < abs(q.midi - n.midi) <= 2: continue
            hit.append(Hit(g.a, (l,), f"换到 {g.c.symbol} 的第一拍踩在 {_nm(n)}，不是它的根三五音，听的人找不到新和弦"))
    yield from hit
    if tot >= 6 and root < tot / 2: yield Hit(ws[0][2][0].beat, (ws[0][0],), f"{tot} 次换和弦只有 {root} 次踩根音，和声轮廓靠不住")


@rule("walk_gap", "行走低音断了一拍", "jazz blues", "应当",
      "前后小节都是每拍一音地走，中间这一小节却有一整拍以上没有低音在响，而伴奏或鼓照常在走：地板漏了一块", fix="补上那一拍：根音、五音或通向下一根音的半音；想松一口气就写成二拍子的长音 1 - 5 -", source="Ron Carter, Building Jazz Bass Lines；Berklee",
      exceptions="整个节奏组一起停（stop time）；段落或乐句（||）交界；长音跨过去的不算断", bad=dict(key="C", tempo=140, chords="Imaj7 | vi7 | ii7 | V7", bass="1 3 5 b6 | 6 . 1' b3' | 2' 1' 6 b6 | 5 4 2 7,"),
      good=[dict(key="C", tempo=140, chords="Imaj7 | vi7 | ii7 | V7", bass="1 3 5 b6 | 6 - 1' b3' | 2' 1' 6 b6 | 5 4 2 7,"),
            dict(key="C", tempo=140, chords="Imaj7 | vi7 | ii7 | V7", bass="1 3 5 b6 | 6 . . . | 2' 1' 6 b6 | 5 4 2 7,", pno=("(3 5 7) - - - | (1 3 5) . . . | (1 4 6) - - - | (7, 4 6) - - -", dict(role="chords", at="C3")))])
def _(w):
    wk = {(l, i) for l, i, _ in _walk(w)}
    band = [l for l in w.lines if (l.drums or l.role in ("chords", "pad", "arp")) and l.notes]
    for l in dict.fromkeys(l for l, _ in wk):
        for i in range(1, len(w.bars) - 1):
            if (l, i) in wk or (l, i - 1) not in wk or (l, i + 1) not in wk or any(abs(s[1] - w.bars[j]) < E for s in w.sections for j in (i, i + 1)): continue
            hole = [t for b in w.meters[i].beats if l.at(t := w.bars[i] + b) is None and not any(t - E <= n.beat < t + .99 for n in l.notes)]
            a, z = next((n for n in reversed(l.notes) if n.beat < w.bars[i + 1] - E), None), next((n for n in l.notes if n.beat >= w.bars[i + 1] - E), None)
            if a is not None and z is not None and a.phrase and z.phrase and a.phrase[0] != z.phrase[0]: continue
            if len(hole) > 1 and band and not any(any(n.beat < t + .99 and n.end > t + E for n in b.notes) for b in band for t in hole): continue
            if hole: yield Hit(hole[0], (l,), f"前后都在走，这里却空了 {len(hole)} 拍")


@rule("walk_approach", "行走低音末拍没有靠向下一个根音", "jazz", "建议",
      "换和弦前的末拍到下一小节首音，既不是半音、全音，也不是四五度；全曲 ≥3 处换和弦里超过一半如此", fix="末拍换成下一根音的上方或下方半音，或它的五音", source="Levine；Ray Brown, Bass Method",
      exceptions="同一和弦的内部；1-3-5-3、boogie 之类固定音型", bad=dict(key="C", tempo=140, chords="Imaj7 | vi7 | IVmaj7 | ii7", bass="1 3 5 1 | 6 1' 3' 6 | 4 6 1' 4 | 2 - 2 -"), good=dict(key="C", tempo=140, chords="Imaj7 | vi7 | IVmaj7 | ii7", bass="1 3 5 b6 | 6 5 3 b5 | 4 6 1' b3 | 2 - 2 -"))
def _(w):
    tot, bad, ws = 0, [], _walk(w)
    for l, i, ns in ws:
        n = ns[-1]; m = n.next
        if m is None or i + 1 >= len(w.bars) or abs(m.beat - w.bars[i + 1]) > .01: continue
        g, h = _segat(w, n.beat), _segat(w, m.beat)
        if g is None or h is None or g is h: continue
        nb = [w_[2] for w_ in ws if w_[1] == i + 1 and w_[0] is l]
        if nb and [x.midi - ns[0].midi for x in ns] == [x.midi - nb[0][0].midi for x in nb[0]] or len({x.midi for x in ns}) <= 3 and ns[-1].midi == ns[1].midi: continue     # boogie、1-3-5-3 之类固定音型
        tot += 1
        if round(abs(m.midi - n.midi)) % 12 not in (1, 2, 5, 7, 10, 11, 0): bad.append((n, m, l))
    if tot >= 3 and len(bad) > tot / 2: yield Hit(bad[0][0].beat, (bad[0][2],), f"{tot} 次换和弦里 {len(bad)} 次末拍没有导向，如 {_nm(bad[0][0])}→{_nm(bad[0][1])}")


@rule("walk_repeat", "行走低音原地踏步", "jazz", "建议",
      "行走段里相邻两拍同音高的超过四分之一", fix="换用八度、五音，或从另一侧的半音趋近", source="Rufus Reid, The Evolving Bassist",
      exceptions="踏板（整小节一个音）；早期摇摆两拍一音的走法", bad=dict(key="C", tempo=140, chords="V7 | Imaj7", bass="5 7 7 7 | 1' - 1' -"), good=dict(key="C", tempo=140, chords="V7 | Imaj7", bass="5 6 7 b2' | 1' - 1' -"))
def _(w):
    ws = [(l, ns) for l, i, ns in _walk(w) if len({n.midi for n in ns}) > 1]
    if not ws or all(ns[0].midi == ns[1].midi and ns[-2].midi == ns[-1].midi for _, ns in ws): return
    p = [(a, b, l) for l, ns in ws for a, b in zip(ns, ns[1:])]; s = [x for x in p if x[0].midi == x[1].midi]
    if len(s) > len(p) / 4: yield Hit(s[0][0].beat, (s[0][2],), f"{len(p)} 步里有 {len(s)} 步原地不动（{_nm(s[0][0])}）")


@rule("walk_leap", "行走低音老在大跳", "jazz", "建议",
      "行走段里大于大六度又不是八度的跳进超过 15%，或有超过八度的跳", fix="用级进、小跳或八度替换来补", source="Ray Brown, Bass Method",
      exceptions="正好八度的替换", bad=dict(key="C", tempo=140, chords="Imaj7", bass="1 7 3 5'"), good=dict(key="C", tempo=140, chords="Imaj7", bass="1 3 5 6"))
def _(w):
    p = [(a, a.next, l) for l, i, ns in _walk(w) for a in ns if a.next is not None and a.next.beat - a.end < .51]
    big = [x for x in p if (d := abs(x[1].midi - x[0].midi)) > 9 and d != 12]; far = [x for x in big if abs(x[1].midi - x[0].midi) > 12]
    if far or big and len(big) > .15 * len(p): b = (far or big)[0]; yield Hit(b[0].beat, (b[2],), f"{_nm(b[0])}→{_nm(b[1])} 跳了 {abs(b[1].midi - b[0].midi):g} 半音；全线这样的大跳 {len(big)}/{len(p)}")


@rule("bass_wrong_note", "和弦头上低音踩错音", "jazz blues pop hiphop electronic latin film", "应当",
      "换和弦（≥2 拍）的第一下，低音声部既不是和弦音也不是记号写的低音：半拍以上的调外音、避免音，或停住 ≥1 拍的延伸音（那就成了另一个斜线和弦）", fix="第一下写 h0（和弦记号里的低音），趋近音挪到前一拍的末尾；真要这个低音就把和弦写成 X/这个音", source="Rufus Reid, The Evolving Bassist；Mulholland & Hojnacki",
      exceptions="踏板、固定低音型（前后和弦守着同一个音，或同一句反复 ≥3 次）；行走低音里级进穿过的延伸音；从前一个和弦延过来的切分", bad=[dict(key="C", chords="Imaj7 | IVmaj7", bass="1 - 5 - | #4 - 1' -"), dict(key="C", idiom="pop", chords="I | IV", bass="[1 1] [1 1] [1 1] [1 1] | [#4 4] [4 4] [4 4] [4 4]")],
      good=[dict(key="C", chords="Imaj7 | IVmaj7", bass="1 - 5 b5 | 4 - 1' -"), dict(key="C", idiom="pop", chords="I | IV | V | I", bass="1 - 1 - | 1 - 1 - | 1 - 1 - | 1 - 1 -")])
def _(w):
    v = V(w); wk = {(l, i) for l, i, _ in _walk(w)}
    for g in v.segs:
        if g.b - g.a < 1.99 or g.cs is None and quality(g.c) != "power": continue
        for n, a, b in g.notes:
            head = abs(n.beat - g.a) < .02                                       # 换和弦的第一下；同一和弦里后面各小节的头也看，只追究调外音、避免音
            if n.line.role != "bass" or not _in(w, n.line) or not head and abs(w.pos(n.beat)) > .02 or n.dur < .49 or any(m.midi < n.midi for l in w.lines if l.role == "bass" and not l.drums and (m := l.at(n.beat))): continue
            s = g.cs.status(n.midi) if g.cs is not None else {0: "和弦音", 7: "和弦音", 1: "外音", 6: "外音", 8: "外音", 11: "外音"}.get(_rel(n, g.c), "可用"); p, q = n.prev, n.next
            if s == "可用" and _rel(n, g.c) == 11: s = "避免"                       # 大七音放在低音，不写斜线就是错
            if not head and (s == "可用" or p is not None and q is not None and 0 < abs(n.midi - p.midi) <= 2 and 0 < abs(q.midi - n.midi) <= 2 and (n.midi > p.midi) == (q.midi > n.midi)): continue
            if s == "和弦音" or round(n.midi - g.c.bass()) % 12 == 0 or _pedal(n, g) or _riff(n) or _lingers(n): continue
            if s == "可用" and (n.line, w.bar_of(a)) in wk: continue
            if (n.line.of or n.line.name, round(n.beat, 3)) in told(w, *NCT, "walk_root_on_change", "wrong_third", "wrong_seventh") or any(abs(t - g.a) < .02 for _, t in told(w, "bass_symbol_mismatch")): continue
            yield Hit(n.beat, (n.line,), f"{'换到 ' if head else ''}{g.c.symbol}，{'低音第一下' if head else '小节头的低音'}却是 {_nm(n)}（{'延伸音' if s == '可用' else s}），该踩 {PC[round(g.c.bass()) % 12]}")


@rule("bass_seventh_at_change", "低音在和弦头上弹成了七音", "jazz blues hiphop electronic latin", "应当",
      "不是行走低音，和弦一开始低音就停在七音上 ≥1 拍，而记号没写 X/7，和弦被听成第三转位或别的和弦", fix="和弦头上奏根音或五音；真要七音在低音就写 V7/7", source="Mulholland & Hojnacki",
      exceptions="行走低音；经过；踏板", bad=dict(key="C", chords="IVmaj7 | I7", bass="4 - 1' - | b7 - 5 -"), good=dict(key="C", chords="IVmaj7 | I7", bass="4 - 1' - | 1 - 5 -"))
def _(w):
    wk = {(l, i) for l, i, _ in _walk(w)}
    for g in V(w).segs:
        s = g.c.degree(7)
        if s is None or round(g.c.bass() - g.c.root_pc) % 12 == round(s) % 12: continue
        for n, a, b in g.notes:
            if n.line.role != "bass" or not _in(w, n.line) or abs(n.beat - g.a) > .02 or not _held(w, b - a) or _rel(n, g.c) != round(s) % 12 or (n.line, w.bar_of(a)) in wk: continue
            if n.prev is not None and n.prev.midi == n.midi or w.bass_at(g.a) is not n and not (_isacc(n)): continue
            yield Hit(a, (n.line,), f"{g.c.symbol} 开头低音踩在七音 {_nm(n)}，听成 {g.c.symbol}/{PC[round(n.midi) % 12]}")


# ───────── 伴奏法 ─────────
@rule("comp_every_beat", "伴奏每拍都打", "jazz", "建议",
      "爵士伴奏轨连续 ≥4 小节在每一拍上都起音且没有别的起音，像进行曲", fix="改 Charleston（1 和 2 拍后半）、反拍或留空：comp(\"charleston\")", source="Levine, The Jazz Piano Book",
      exceptions="Freddie Green 式吉他四拍；慢歌（<76）的四分脉冲；stride", bad=dict(key="C", tempo=140, chords="ii7 | V7 | Imaj7 | Imaj7", pno=("(4 6 1' 3') (4 6 1' 3') (4 6 1' 3') (4 6 1' 3') | (4 6 7 3') (4 6 7 3') (4 6 7 3') (4 6 7 3') | (3 5 7 2') (3 5 7 2') (3 5 7 2') (3 5 7 2') | (3 5 7 2') (3 5 7 2') (3 5 7 2') (3 5 7 2')", dict(role="chords", at="C3"))),
      good=dict(key="C", tempo=140, chords="ii7 | V7 | Imaj7 | Imaj7", pno=("(4 6 1' 3') [. (4 6 1' 3')] . . | . . (4 6 7 3') . | (3 5 7 2') [. (3 5 7 2')] . . | . . . .", dict(role="chords", at="C3"))))
def _(w):
    if w.tempo < 76: return
    for k in _acc(w, "chords"):
        l = V(w).tracks[k][0]
        if l.family in ("plucked", "guitar") or re.search("guitar|吉他|banjo", f"{k} {getattr(l.inst, 'name', '')}", re.I): continue
        on = {round(t, 3) for t, _, ns in V(w).stacks(k) if any(abs(n.beat - t) < 1e-3 for n in ns)}; run = 0
        for i, a in enumerate(w.bars + [None] if isinstance(w.bars, list) else list(w.bars) + [None]):
            ok = a is not None and w.meters[i].num == 4 and {t for t in on if a - E <= t < a + w.meters[i].bar - .01} == {round(a + b, 3) for b in w.meters[i].beats}
            if ok: run += 1; continue
            if run >= 4: yield Hit(w.bars[i - run], (k,), f"连续 {run} 小节每拍一下，没有切分和空隙")
            run = 0


@rule("comp_above_melody", "伴奏盖在旋律上面", "jazz pop hiphop", "应当",
      "和弦轨的最高音高过旋律的时间占旋律时值一半以上", fix="把和弦轨的上限 hi 降到旋律最低音以下，或整体低八度", source="Pease & Pullig；流行编曲通则",
      exceptions="旋律在低音乐器或男低音区（中位音低于 C4）；分解和弦与铺底轨；旋律休止处的答句", bad=dict(key="C", chords="Imaj7", lead=("3 - 5 -", dict(at="C4")), pno=("(5 7 2' 4') - - -", dict(role="chords", at="C4"))),
      good=dict(key="C", chords="Imaj7", lead="3 - 5 -", pno=("(3 5 7 2') - - -", dict(role="chords", at="C3"))))
def _(w):
    m = w.melody
    if m is None or m not in _lead(w) or sorted(n.midi for n in m.notes)[len(m.notes) // 2] < 60: return
    for k in _acc(w, "chords"):
        st = V(w).stacks(k); ts = [s[0] for s in st]; tot = cov = 0; first = None
        for n in m.notes:
            i = max(0, bisect.bisect_right(ts, n.beat + E) - 1); tot += n.dur
            while i < len(st) and st[i][0] < n.end - E:
                t, e, ns = st[i]; o = min(e, n.end) - max(t, n.beat)
                if o > 0 and ns[-1].midi > n.midi + .5: cov += o; first = first or (n, ns[-1])
                i += 1
        if tot and cov / tot > .5: yield Hit(first[0].beat, (k, m), f"旋律 {cov / tot:.0%} 的时间被和弦轨压在下面，如旋律 {_nm(first[0])}、和弦顶音 {_nm(first[1])}")


@rule("comp_low_clash", "和弦轨和低音轨挤在同一区", "jazz pop", "应当",
      "低音轨在响时，和弦轨 C3 以下还有 ≥2 个与低音不同的音，且离低音不到八度", fix="和弦轨提到 C3 以上（at=\"C3\"），用 rootless 或 shell", source="Pease & Pullig 低音程下限；流行编曲通则",
      exceptions="同音加倍低音；独奏钢琴左手自己担当低音", bad=dict(key="C", chords="ii7", bass="2 - - -", pno=("(2 4 6 1') - - -", dict(role="chords", at="C2"))), good=dict(key="C", chords="ii7", bass="2 - - -", pno=("(4 6 1' 3') - - -", dict(role="chords", at="C3"))))
def _(w):
    B = [l for l in w.mono("bass")]
    if not B: return
    for k in _acc(w):
        if V(w).tracks[k][0].role == "bass": continue
        last = -1; brief = []
        for t, e, ns in V(w).stacks(k):
            b = next((n for l in B if (n := l.at(t))), None)
            if b is None: continue
            low = [n for n in ns if n.midi < 48 and 0 < abs(n.midi - b.midi) < 12]
            g = _segat(w, t); i = g.i if g else 0
            if len(low) < 2 or i == last: continue
            last = i; h = Hit(t, (k, b.line), f"和弦轨的 {'、'.join(_nm(n) for n in low)} 和低音 {_nm(b)} 挤在一起，低频糊成一团")
            if _held(w, ns[0].end - t): yield h
            else: brief.append(h)
        if len(brief) >= 3: yield from brief                                     # 短促的和弦一两处无妨，处处如此就是音区放错了


# ───────── 属和弦去向与进行 ─────────
@rule("dominant_unresolved", "调外属七没有去处", "jazz", "应当",
      "根音不在 I、II、IV、V、bVII、bII、bVI 上的属七和弦，后一和弦既不在下五度或下半音，也不是阻碍（上行半音、全音）或目标的 ii，也不是另一个属七", fix="接下五度的和弦（B7→Em），或把它改成 m7 / maj7", source="Berklee OHARM-212 第 2–5 课",
      exceptions="布鲁斯的 I7 IV7 V7；延伸属连锁；后面另起一组 ii–V；常数结构；后门 bVII7", bad=dict(key="C", chords="Imaj7 | VII7 | IVmaj7 | V7", bass="1 - - - | 7 - - - | 4 - - - | 5 - - -"),
      good=dict(key="C", chords="Imaj7 | VII7 | iii7 | VI7 | ii7 | V7 | Imaj7 | Imaj7", bass="1 - - - | 7 - - - | 3 - - - | 6 - - - | 2 - - - | 5 - - - | 1 - - - | 1 - - -"))
def _(w):
    for g in V(w).segs:
        if quality(g.c) != "dom" or g.next is None or quality(g.next.c) in ("dom", "sus7", None): continue
        rel = round(g.c.root_pc - g.key.tonic_pc) % 12; mv = round(g.next.c.root_pc - g.c.root_pc) % 12
        if rel in (0, 2, 5, 7, 10, 1, 8) or mv in (0, 5, 11, 1, 2, 7): continue
        z = g.next.next
        if quality(g.next.c) in ("min7", "hdim") and z is not None and quality(z.c) in ("dom", "sus7") and round(z.c.root_pc - g.next.c.root_pc) % 12 == 5: continue      # 另起一组 ii–V
        yield Hit(g.next.a, (), f"{g.c.symbol} 指向 {_nt(g.c, 5)}，却接了 {g.next.c.symbol}，张力悬空")


@rule("subv_tensions", "三全音代理和弦配了变化九、十三音", "jazz", "建议",
      "向下半音解决的代理属七记号里带 b9、#9 或 b13，抵消了它与原属和弦共用的平顺", fix="代理属七配 9、#11、13（利底亚属）", source="Nettles & Graf, The Chord Scale Theory",
      exceptions="旋律要求", bad=dict(key="C", chords="ii7 | bII7b9 | Imaj7", bass="2 - - - | b2 - - - | 1 - - -"), good=dict(key="C", chords="ii7 | bII7#11 | Imaj7", bass="2 - - - | b2 - - - | 1 - - -"))
def _(w):
    for g in V(w).segs:
        if g.cs is None or g.cs.role != "三全音代理" or g.next is None or round(g.next.c.root_pc - g.c.root_pc) % 12 != 11: continue
        x = [l for l, s in _explicit(g.c)[1] if l in ("b9", "#9", "b13")]
        if x: yield Hit(g.a, (), f"{g.c.symbol} 是 {g.next.c.symbol} 的三全音代理，却写了 {'、'.join(x)}")


@rule("minor_ii_v", "去小主和弦的 V 用了大调色彩", "jazz", "建议",
      "属和弦下五度解决到小和弦，记号里却是自然 9 或 13，提前露出大三度、大六度", fix="改 iiø7 V7b9（或 V7alt）", source="Berklee OHARM-212 第 6 课；Levine",
      exceptions="多利亚；旋律小调色彩；V/ii 的自然 9", bad=dict(key="C minor", chords="ii9 | V13 | iadd6", bass="2 - - - | 5 - - - | 1 - - -"), good=dict(key="C minor", chords="iiø7 | V7b9 | iadd6", bass="2 - - - | 5 - - - | 1 - - -"))
def _(w):
    for g in V(w).segs:
        if quality(g.c) != "dom" or g.next is None or quality(g.next.c) not in ("min", "min7", "min6", "minmaj") or round(g.next.c.root_pc - g.c.root_pc) % 12 != 5 or g.key.scale.name == "dorian": continue
        if round(g.next.c.root_pc - g.key.tonic_pc) % 12 in (2, 5): continue
        x = [l for l, s in _explicit(g.c)[1] if l in ("9", "13")]
        if x: yield Hit(g.a, (), f"{g.c.symbol}→{g.next.c.symbol} 去小和弦，却带自然 {'、'.join(x)}")


@rule("coltrane_dominants", "三度圈里的属和弦配错", "jazz", "应当",
      "大七和弦按大三度循环移动（≥3 个）时，每个大七前的属七应在它上方纯五度（或上方半音）", fix="属七根音取目标上方五度：→E 用 B7，→Ab 用 Eb7", source="UNISA Jazz Theory Grade 8；Coltrane, Giant Steps",
      exceptions="省略属和弦直接平移", bad=dict(key="C", chords="Imaj7 bIII7 | bVImaj7 VI7 | IIImaj7", bass="1 - b3 - | b6 - 6 - | 3 - - -"), good=dict(key="C", chords="Imaj7 bIII7 | bVImaj7 VII7 | IIImaj7", bass="1 - b3 - | b6 - 7 - | 3 - - -"))
def _(w):
    S = V(w).segs; q = [quality(g.c) for g in S]; mj = ("maj7", "maj")
    for i in range(len(S) - 4):
        if not (q[i] in mj and q[i + 1] == "dom" and q[i + 2] in mj and q[i + 3] == "dom" and q[i + 4] in mj): continue
        a, b, c = (round(S[i + j].c.root_pc) for j in (0, 2, 4))
        if (b - a) % 12 not in (4, 8) or (c - b) % 12 != (b - a) % 12: continue
        for j in (1, 3):
            t = round(S[i + j + 1].c.root_pc)
            if (round(S[i + j].c.root_pc) - t) % 12 not in (7, 1): yield Hit(S[i + j].a, (), f"{S[i + j].c.symbol} 不是 {S[i + j + 1].c.symbol} 的属和弦，应为 {PC[(t + 7) % 12]}7（或代理 {PC[(t + 1) % 12]}7）")


@rule("line_cliche_broken", "半音下行线中途跳回根音", "pop jazz film", "建议",
      "同一根音上低音已连续两步半音下行，第四个和弦却跳回根音，而它本来含有下一个半音", fix="写成 i imaj7/7 i7/7 iadd6/6，让低音走到底", source="Berklee OHARM-412 第 8 课",
      exceptions="线条转给了别的声部；线条到此结束", bad=dict(key="A minor", chords="i imaj7/7 | i7/7 iadd6", bass="1 - #7, - | 7, - 1 -"), good=dict(key="A minor", chords="i imaj7/7 | i7/7 iadd6/6", bass="1 - #7, - | 7, - #6, -"))
def _(w):
    S = [g for g in V(w).segs]
    for a, b, c, d in zip(S, S[1:], S[2:], S[3:]):
        r = [round(x.c.root_pc) % 12 for x in (a, b, c, d)]; p = [round(x.c.bass()) % 12 for x in (a, b, c, d)]
        if len(set(r)) > 1 or (p[1] - p[0]) % 12 != 11 or (p[2] - p[1]) % 12 != 11 or p[3] != p[0]: continue
        nx = (p[2] - 1) % 12
        if nx in {round(x) % 12 for x in d.c.pcs()}: yield Hit(d.a, (), f"低音 {PC[p[0]]}–{PC[p[1]]}–{PC[p[2]]} 之后应到 {PC[nx]}（写 {d.c.symbol}/{PC[nx]}），现在跳回 {PC[p[3]]}")


@rule("seventh_bass_unresolved", "七音在低音却不下行", "jazz pop film", "应当",
      "和弦以七音作低音（X/7），下一个不同根音的和弦低音既不下行半音或全音，也不保持", fix="接 I/3 或别的低音在下方邻音的和弦：V7/7→I/3", source="Aldwell & Schachter 第三转位；Mulholland & Hojnacki",
      exceptions="布鲁斯 riff；踏板；同一根音上的下行线", bad=dict(key="C", chords="V7/7 | I", bass="4 - - - | 1 - - -"), good=dict(key="C", chords="V7/7 | I/3", bass="4 - - - | 3 - - -"))
def _(w):
    for g in V(w).segs:
        iv = round(g.c.bass() - g.c.root_pc) % 12; n = g.next
        if iv not in (10, 11) or g.c.degree(3) is None or n is None or round(n.c.root_pc - g.c.root_pc) % 12 == 0: continue
        if g.prev is not None and round(g.prev.c.bass() - g.c.bass()) % 12 == 0: continue
        if round(n.c.bass() - g.c.bass()) % 12 not in (0, 10, 11): yield Hit(n.a, (), f"{g.c.symbol} 的低音 {_nt(g.c, iv)} 是七音，应下行到 {_nt(g.c, iv - 1)} 或 {_nt(g.c, iv - 2)}，却去了 {n.c.symbol} 的 {PC[round(n.c.bass()) % 12]}")


# ───────── 布鲁斯 ─────────
BL = "I7 | IV7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | I7 | V7"
_low = lambda deg: " | ".join(f"{d} - - -" for d in deg.split())
BLB = _low("1 4 1 1 4 4 1 1 5 4 1 5")


def _barroots(w, a, b):
    """[a,b) 里每小节开头的 (相对主音, 性质, 和弦)"""
    out = []
    for i, x in enumerate(w.bars):
        if a - E <= x < b - E:
            g = _segat(w, x); out.append((round(g.c.root_pc - g.key.tonic_pc) % 12, quality(g.c), g.c, x) if g else (None, None, None, x))
    return out


@rule("blues_bar5", "十二小节布鲁斯第 5 小节不到 IV", "blues", "应当",
      "以主和弦开头、长 12 小节倍数的布鲁斯段落，每个循环第 5 小节必须到 IV（或 iv、#ivo）", fix="第 5–6 小节放 IV7", source="UNISA Jazz Theory Grade 6；Open Music Theory 2e 7.8",
      exceptions="八小节、十六小节布鲁斯；一个和弦到底的 boogie", bad=dict(key="C", chords="I7 | IV7 | I7 | I7 | V7 | V7 | I7 | I7 | V7 | IV7 | I7 | V7", bass=_low("1 4 1 1 5 5 1 1 5 4 1 5")), good=dict(key="C", chords=BL, bass=BLB))
def _(w):
    for nm, a, b, _ in w.sections:
        r = _barroots(w, a, b)
        if not r or len(r) % 12 or r[0][0] != 0 or len({x[0] for x in r}) < 2: continue
        for k in range(0, len(r), 12):
            if r[k][0] == 0 and r[k + 4][0] not in (5, 6, None): yield Hit(r[k + 4][3], (), f"第 {k + 5} 小节是 {r[k + 4][2].symbol}，布鲁斯到这里该换 IV（{PC[round(w.key_at(a).tonic_pc + 5) % 12]}7）")


@rule("blues_numerals", "小调键写大布鲁斯，III VI VII 掉成降级", "blues jazz", "必须",
      "调名写的是小调类音阶（C minor、C minor pentatonic），主和弦却始终是大的 I7，这时不带记号的大写 III、VI、VII 被取成 bIII、bVI、bVII", fix="调写成 key=\"C\" 或 \"C blues\"（I7 VI7 ii7 V7 才对），真要降级就明写 bVI7", source="本工具级数约定（设计 D3）；UNISA Grade 6 爵士布鲁斯",
      exceptions="小调布鲁斯（出现过主和弦 i）；已写 bVI7", bad=dict(key="C minor pentatonic", chords="I7 | VI7 | ii7 | V7", bass="1 - - - | 1 - - - | 1 - - - | 5 - - -"), good=[dict(key="C", chords="I7 | VI7 | ii7 | V7", bass="1 - - - | 6 - - - | 2 - - - | 5 - - -"), dict(key="C minor", chords="i | VI | I7 | iv", bass="1 - - - | 6 - - - | 1 - - - | 4 - - -"), dict(key="C blues", chords="I7 | VI7 | ii7 | V7", bass="1 - - - | 4 - - - | 1 - - - | 1 - - -")])
def _(w):
    S = V(w).segs
    T = [quality(g.c) for g in S if g.key.scale.minorish and round(g.c.root_pc - g.key.tonic_pc) % 12 == 0]
    if not T or any(q not in ("dom", "maj", "maj7") for q in T): return
    for g in S:
        if g.key.scale.minorish and (m := re.match(r"(VII|VI|III)(?![A-Za-z]*/)", g.c.roman or "")) and round(g.c.root_pc - g.key.tonic_pc) % 12 in (3, 8, 10):
            yield Hit(g.a, (), f"调写成 {g.key.name}，{g.c.roman} 变成了 {g.c.symbol}（降级），在大的 I7 布鲁斯里多半要的是 {PC[round(g.c.root_pc + 1) % 12]} 上的和弦")


@rule("turnaround_loop", "循环末尾没有把人拉回头", "jazz blues", "建议",
      "同一段紧接着再来一遍，前一遍的最后两小节却一直停在主和弦", fix="末两小节放转回：I7 VI7 | ii7 V7，或末小节 V7", source="Berklee OHARM-412 第 3 课",
      exceptions="全曲结尾；调式 vamp；一个和弦到底", bad=dict(key="C", form="A:4 A:4", chords="I7 | V7 | I7 | I7", bass="1 - - - | 5 - - - | 1 - - - | 1 - - -"), good=dict(key="C", form="A:4 A:4", chords="I7 | IV7 | I7 VI7 | ii7 V7", bass="1 - - - | 4 - - - | 1 - 6 - | 2 - 5 -"))
def _(w):
    for x, y in zip(w.sections, w.sections[1:]):
        if x[0] != y[0]: continue
        g = [g for g in V(w).segs if g.b > x[1] + E and g.a < x[2] - E]
        if len(g) < 2: continue
        l = [s for s in g if s.b > x[2] - 2 * w.meter_at(x[2] - .1).bar + E]
        if l and all(round(s.c.root_pc - s.key.tonic_pc) % 12 == 0 for s in l): yield Hit(l[0].a, (), f"{x[0]} 要再来一遍，最后两小节却停在 {l[0].c.symbol} 不动")


# ───────── 流行 ─────────
@rule("power_chord_fifth", "五度和弦没弹五音", "pop electronic film", "应当",
      "记号是 X5，和声轨有两声以上同响，整段却只有根音的八度，没有五音", fix="用 voicing=\"power\" 的 x，或写 (h1 h5 h8)", source="Open Music Theory 2e 7；摇滚吉他通则",
      exceptions="只有低音轨在奏；奏的是有别的音的 riff", bad=dict(key="E minor", chords="i5", gtr=("(1 1') (1 1') (1 1') (1 1')", dict(role="chords", at="E2"))), good=dict(key="E minor", chords="i5", gtr=("(1 5 1') (1 5 1') (1 5 1') (1 5 1')", dict(role="chords", at="E2"))))
def _(w):
    ac = set(_acc(w))
    for g in V(w).segs:
        if quality(g.c) != "power": continue
        ns = [x for x in g.notes if _track(x[0]) in ac]
        if any(_rel(n, g.c) == 7 for n, *_ in g.notes) or any(_rel(n, g.c) for n, *_ in ns) or not any(min(b, d) - max(a, c) > .1 for i, (_, a, b) in enumerate(ns) for _, c, d in ns[i + 1:]): continue
        yield Hit(g.a, tuple({_track(n) for n, *_ in ns}), f"{g.c.symbol} 是强力和弦，没有人奏五音 {_nt(g.c, 7)}")


@rule("distorted_third", "失真低把位弹三和弦", "pop electronic film", "应当",
      "失真音色的和声轨在 G3 以下同时奏根音、三音、五音，互调失真把和弦搅浑", fix="吉他用 power（根五八），三音交给键盘或另一把清音吉他", source="Everett, The Foundations of Rock；摇滚制作通则",
      exceptions="高把位；清音", bad=dict(key="E minor", chords="i", distortion_guitar=("(1 3 5) - - -", dict(role="chords", at="E2"))), good=dict(key="E minor", chords="i", distortion_guitar=("(1 5 1') - - -", dict(role="chords", at="E2"))))
def _(w):
    for k in _acc(w):
        i = V(w).tracks[k][0].inst
        if not (re.search("distort|overdriv|失真|过载", f"{k} {getattr(i, 'name', '')}", re.I) or getattr(i, "prog", None) in (29, 30)): continue
        for g in V(w).segs:
            t = g.c.degree(3)
            if t is None: continue
            for b, e, ns in V(w).stacks(k):
                if not g.a - E <= b < g.b - E: continue
                x = next((n for n in ns if _rel(n, g.c) == round(t) % 12 and n.midi < 55), None)
                if x is not None and {0, 7} <= {_rel(n, g.c) for n in ns}: yield Hit(b, (k,), f"失真音色在低把位奏完整三和弦，三音 {_nm(x)} 会糊"); break


@rule("dorian_flat6", "多利亚里混进 b6 或属七", "modal jazz pop electronic", "应当",
      "调写 dorian，含 b6 级或升七级的和弦却占到四分之一以上的时间，听成自然小调或和声小调", fix="用 IV7、ii7、i6，保住大六度；要小调就把调写成 minor", source="Open Music Theory 2e 7.12 Modal Schemas",
      exceptions="偶尔借一次；整块平移到别的调（So What 的升半音 B 段）", bad=dict(key="D dorian", chords="i7 | iv7 | bVImaj7 | V7", bass="1 - - - | 4 - - - | 1 - - - | 5 - - -"), good=dict(key="D dorian", chords="i7 | IV7 | i7 | ii7", bass="1 - - - | 4 - - - | 1 - - - | 2 - - -"))
def _(w):
    S = [g for g in V(w).segs if g.key.scale.name == "dorian"]; tot = sum(g.b - g.a for g in S)
    rel = lambda g: {round(p - g.key.tonic_pc) % 12 for p in g.c.pcs()}
    bad = [g for g in S if rel(g) & {8, 11} and rel(g) <= {0, 2, 3, 5, 7, 8, 10, 11}]
    if bad and sum(g.b - g.a for g in bad) >= tot / 4: yield Hit(bad[0].a, (), f"{'、'.join(dict.fromkeys(g.c.symbol for g in bad))} 带着 b6 或升七级，占了 {sum(g.b - g.a for g in bad) / tot:.0%}，多利亚的大六度特征没了")


@rule("mode_pull_v7", "调式曲收在 V7–I 上", "modal jazz pop electronic film", "应当",
      "调写 dorian、mixolydian、lydian、phrygian，全曲最后却用带导音的 V(7) 进主和弦，听成大小调", fix="混合利底亚用 bVII→I，多利亚用 IV→i，弗里几亚用 bII→i，利底亚用 II→I", source="Open Music Theory 2e 7.12",
      exceptions="有意在结尾转大调；用 v 或 V7sus4", bad=dict(key="C mixolydian", chords="I | bVII | IV | V7 | I", bass="1 - - - | 7 - - - | 4 - - - | 5 - - - | 1 - - -"), good=dict(key="C mixolydian", chords="I | bVII | IV | bVII | I", bass="1 - - - | 7 - - - | 4 - - - | 7 - - - | 1 - - -"))
def _(w):
    S = V(w).segs
    if len(S) < 2: return
    a, b = S[-2:]
    if b.key.scale.name in ("dorian", "mixolydian", "lydian", "phrygian") and quality(a.c) in ("dom", "maj") and round(a.c.root_pc - b.key.tonic_pc) % 12 == 7 and round(b.c.root_pc - b.key.tonic_pc) % 12 == 0:
        yield Hit(a.a, (), f"{b.key.name} 用 {a.c.symbol}–{b.c.symbol} 收束，导音 {_nt(a.c, 4)} 把调式拉回大小调")


# ───────── 主张 ─────────
FORMS = {"12": 12, "jazz": 12, "minor": 12, "bird": 12, "8": 8, "16": 16}
B12J = "I7 | IV7 | I7 | v7 I7 | IV7 | #ivo7 | I7 | iii7 VI7 | ii7 | V7 | I7 VI7 | ii7 V7"
B12M = "i7 | iv7 | i7 | i7 | iv7 | iv7 | i7 | i7 | bVI7 | V7 | i7 | V7"
BIRD = "Imaj7 | viiø7 III7 | vi7 II7 | v7 I7 | IV7 | iv7 bVII7 | iii7 VI7 | biii7 bVI7 | ii7 | V7 | Imaj7 VI7 | ii7 V7"
B8 = "I7 | V7 | IV7 | IV7 | I7 | V7 | I7 | V7"
B16 = "I7 | I7 | I7 | I7 | I7 | I7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | I7 | V7"


@claim("blues", "这一段是布鲁斯：小节数与第 1、5、9 小节等处的支柱和弦对得上所选曲型",
       type=("12", tuple(FORMS), "12 基本型｜jazz 爵士型（9–10 小节 ii–V）｜minor 小调型｜bird 波普型｜8 八小节｜16 十六小节"),
       bad=[dict(key="C", idiom="blues", chords="I7 | IV7 | I7 | I7 | V7 | V7 | I7 | I7 | V7 | IV7 | I7 | V7", bass=BLB, claims=[("blues", "*", "12")]), dict(key="C", idiom="jazz", chords=BL, bass=BLB, claims=[("blues", "*", "jazz")])],
       good=[dict(key="C", idiom="blues", chords=c, bass=(_low("1 " * n) if t != "minor" else _low("1 " * n)), claims=[("blues", "*", t)]) for t, c, n in (("12", BL, 12), ("jazz", B12J, 12), ("bird", BIRD, 12), ("8", B8, 8), ("16", B16, 16))]
       + [dict(key="C minor", idiom="blues", chords=B12M, bass=_low("1 " * 12), claims=[("blues", "*", "minor")])])
def _(w, a, b, p):
    t = p["type"]; n = FORMS[t]; r = _barroots(w, a, b)
    if len(r) % n or not r: yield Hit(a, (), f"声明 {t} 型布鲁斯，这一段却有 {len(r)} 小节，不是 {n} 的倍数"); return
    nm = lambda x: x[2].symbol if x[2] else "没有和弦"
    want = {"12": {1: (0,), 5: (5, 6), 9: (7, 2), 11: (0, 4)}, "jazz": {1: (0,), 5: (5, 6), 9: (2, 9), 10: (7, 1, 5), 11: (0, 4)}, "minor": {1: (0,), 5: (5,), 9: (8, 2, 7, 5), 10: (7, 5, 1), 11: (0,)},
            "bird": {1: (0,), 2: (11,), 3: (9,), 5: (5,), 9: (2,), 10: (7, 1), 11: (0, 4)}, "8": {1: (0,), 7: (0,)}, "16": {1: (0,), 15: (0,)}}[t]
    say = {0: "I", 1: "bII", 2: "ii", 4: "iii", 5: "IV", 6: "#ivo", 7: "V", 8: "bVI", 9: "VI", 11: "viiø"}
    for k in range(0, len(r), n):
        c = r[k:k + n]
        for i, ok in want.items():
            if c[i - 1][0] not in ok: yield Hit(c[i - 1][3], (), f"第 {k + i} 小节是 {nm(c[i - 1])}，{t} 型布鲁斯这里该是 {' 或 '.join(say[x] for x in ok)}")
        if t == "minor" and c[0][1] not in ("min", "min7", "min6", "minmaj"): yield Hit(c[0][3], (), f"小调布鲁斯的主和弦该是小和弦，这里是 {nm(c[0])}")
        if t in ("8", "16"):
            for d, z in ((5, "IV"), (7, "V")):
                if not any(round(g.c.root_pc - g.key.tonic_pc) % 12 == d for g in V(w).segs if g.b > c[0][3] + E and g.a < (r[k + n][3] if k + n < len(r) else b) - E): yield Hit(c[0][3], (), f"{t} 小节布鲁斯里没有 {z} 级和弦")


def _parse(w, a, b, text):
    """原进行（写法同 chords）→ [(起, 止, Chord)]，不够长就循环"""
    from ..theory import parse_chord
    from ..grid import YueError
    rows = [x.split() for x in text.split("|") if x.strip()]; bars = [i for i, x in enumerate(w.bars) if a - E <= x < b - E]; out = []
    if not rows: raise YueError("主张 reharm 的 original 是空的，写成原来的和弦，如 \"I vi | ii7 V7\"")
    for j, i in enumerate(bars):
        row, at = rows[j % len(rows)], w.bars[i]; ws = [float(c.split("@")[1]) if "@" in c else 1 for c in row]; u = w.meters[i].bar / sum(ws)
        for c, x in zip(row, ws):
            if c.split("@")[0] in ("-", "%"):
                if out: out[-1][1] = at + x * u
            else: out.append([at, at + x * u, parse_chord(c.split("@")[0], w.keys[i])])
            at += x * u
    return out


@claim("reharm", "这一段是在原进行上重配的和声：和弦确有改动，旋律每个停住的音在新和弦里都站得住，落点仍回到原来的和弦",
       original=(REQ, None, "原来的和弦进行，写法同 s.chords，如 \"Imaj7 | vi7 | ii7 | V7\""), end=("same", ("same", "free"), "最后一个和弦：same 根音与原来一致｜free 有意改了落点"),
       bad=[dict(key="C", idiom="jazz", chords="Imaj7 | bIIImaj7 | ii7 | Imaj7", lead="3 - - - | 7 - - - | 1' - - - | 5 - - -", claims=[("reharm", "*", "Imaj7 | V7 | V7 | Imaj7")]),
            dict(key="C", idiom="jazz", chords="ii7 | V7 | Imaj7", lead="4 - - - | 2 - - - | 3 - - -", claims=[("reharm", "*", "ii7 | V7 | Imaj7")])],
       good=dict(key="C", idiom="jazz", chords="ii7 | bII7 | Imaj7", lead="4 - - - | 4 - - - | 3 - - -", claims=[("reharm", "*", "IV | V7 | I")]))
def _(w, a, b, p):
    old = _parse(w, a, b, p["original"]); new = [g for g in V(w).segs if g.b > a + E and g.a < b - E]; m = w.melody
    if not new: yield Hit(a, (), "这一段没有和弦"); return
    at = lambda t: next((c for x, y, c in old if x - E <= t < y - E), None)
    same = lambda x, y: x is not None and round(x.root_pc) % 12 == round(y.root_pc) % 12 and quality(x) == quality(y) and round(x.bass()) % 12 == round(y.bass()) % 12
    if len(old) == len([1 for g in w.chords if g[2] is not None and a - E <= g[0] < b - E]) and all(same(at(max(g.a, a)), g.c) for g in new): yield Hit(a, (), "和弦和原来的完全一样，没有重配")
    if p["end"] == "same" and old and round(old[-1][2].root_pc) % 12 != round(new[-1].c.root_pc) % 12: yield Hit(new[-1].a, (), f"落点从 {old[-1][2].symbol} 变成 {new[-1].c.symbol}，段落功能改了；有意如此就写 end=\"free\"")
    if m is None: yield Hit(a, (), "没有旋律轨，重配和声无从核对"); return
    for g in new:
        for n, x, y in g.notes:
            if n.line is not m or x < a - E or x >= b - E or g.cs is None or not (_held(w, y - x) or abs(n.beat - g.a) < .02 and y - x >= .99) or g.cs.ok(n.midi) or _stepout(n, g): continue
            yield Hit(x, (m,), f"旋律 {_nm(n)} 在新和弦 {g.c.symbol} 上是{g.cs.status(n.midi)}，站不住；{g.c.symbol} 能容的延伸：{' '.join(g.cs.spell(l, s) for l, s in g.cs.avail + g.cs.extra) or '无'}")


# 每条规则再配一段标准进行当好例（全套考核：python -m yue.jazzstd）
from ..jazzstd import STD                                                       # noqa: E402
from .core import RULES                                                         # noqa: E402
for _i, _r in enumerate(r for r in RULES.values() if r.area == "jazzpop"):
    _fit = [v for v in STD.values() if v["idiom"] in _r.idioms]
    if _fit: _r.good = (_r.good if isinstance(_r.good, list) else [_r.good]) + [_fit[_i % len(_fit)]]
