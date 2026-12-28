"""和声识别：每一刻是什么和弦、什么功能，四六和弦属哪一类，外音叫什么，乐句停在哪种终止。规则、主张和别的领域都从这里问。

    spans(w)            → [H]     全曲的和弦跨度（写了和弦用写的；没写的从纵剖面归约，拿不准的 sure=False）
    at(w, 拍)           → H|None
    sixfour(h)          → 'cadential' 'passing' 'pedal' 'arpeggiated' | None（四类都不是）；h 不是四六和弦时返回 ''
    nct(n)              → 'chord' 'passing' 'neighbor' 'suspension' 'retardation' 'appoggiatura' 'escape' 'anticipation' 'group' 'cambiata' 'pedal' 'delayed' | None（没有名目）| '?'（不知道和弦）
    cadence_at(w, 拍)   → Cad|None  拍落在终止和弦里的任一时刻（乐句终点是开区间，请减一点）
    cadences(w, a, b)   → [Cad]   在 [a, b) 里每一处构成终止进行的到达点（是不是乐句真停在那里，由乐句边界说了算）
    closing(w, a, b)    → Cad|None  [a, b) 拍这一句收在哪种终止（末小节里引向下句的短和弦不算）
    heard(w)            → [H]     判终止用的和弦：没写和弦的任何语汇都按实际的音归约
    tertian(音)         → bool      恰好叠成三度和弦（可省五音）；misfits(w, 拍) → [音] 任何和弦里都讲不通的音
"""
from __future__ import annotations
import bisect, re
from dataclasses import dataclass, field

ROM = r"[b#n]*(?:VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)"
QUAL = {(4, 7): 'maj', (3, 7): 'min', (3, 6): 'dim', (4, 8): 'aug', (4, 7, 10): 'dom7', (4, 10): 'dom7', (4, 6, 10): 'dom7', (4, 8, 10): 'dom7', (4, 7, 11): 'maj7', (4, 11): 'maj7', (3, 7, 10): 'min7',
        (3, 10): 'min7', (3, 6, 10): 'hdim7', (3, 6, 9): 'dim7', (3, 7, 11): 'mmaj7', (4, 8, 11): 'maj7', (4,): 'maj', (3,): 'min'}
SHARP = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')
FLAT = ('C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B')


@dataclass(eq=False)
class H:
    """一个和弦跨度。tones: {几度: 音级 0–11}；pos: 低音是和弦的几度（0 = 不是和弦音，多半是持续音）；aim: 它作为属功能指向的主音音级；applied: 副属/副导"""
    beat: float; end: float; root: int; bass: int; tones: dict; key: object; name: str
    kind: str = ''; applied: bool = False; aim: int | None = None; sure: bool = True; declared: bool = True; w: object = None; i: int = 0; ch: object = None; late: bool = False; ls: list | None = None

    def __post_init__(s):
        s.pcs = set(s.tones.values()); s.third, s.fifth, s.seventh = s.tones.get(3), s.tones.get(5), s.tones.get(7)
        s.q = s.kind or QUAL.get(tuple((s.tones[d] - s.root) % 12 for d in (3, 5, 7) if d in s.tones), 'other')
        s.pos = next((d for d, p in s.tones.items() if p == s.bass), 0)

    @property
    def dur(s): return s.end - s.beat
    @property
    def lt(s): return (s.aim - 1) % 12 if s.aim is not None and (s.aim - 1) % 12 in s.pcs else None      # 导音（在它所指的调里）
    @property
    def deg(s): return (s.root - tonic(s.key)) % 12                 # 根音在当前调主音上方几个半音
    @property
    def minor(s): return s.key.scale.minorish
    def _to(s, k):
        ls = s.ls; j = s.i + k
        if not 0 <= j < len(ls): return None
        o = ls[j]
        return o if abs((o.beat - s.end) if k > 0 else (s.beat - o.end)) < 1e-3 else None                # 中间有空白（N.C.、休止）就不算相接
    @property
    def next(s): return s._to(1)
    @property
    def prev(s): return s._to(-1)
    @property
    def fn(s):
        """'T' 'S' 'D'；副属等带 '/'；说不清为 ''"""
        if s.applied: return 'D/'
        if s.kind == 'aug6' or s.kind == 'N': return 'S'
        if s.aim is not None: return 'D' if s.aim == tonic(s.key) else 'D/'
        return {0: 'T', 9: 'T', 8: 'T', 5: 'S', 2: 'S', 7: 'D', 11: 'D', 3: 'T', 4: 'T', 1: 'S'}.get(s.deg, '')
    def __repr__(s): return f"{s.name}@{s.beat:g}"


def tonic(key): return int(round(key.tonic_pc)) % 12


def same(a, b): return a is not None and b is not None and a.root == b.root


NATS = (0, 2, 4, 5, 7, 9, 11)


def _put(letter, pc):
    d = (pc - NATS[letter % 7] + 6) % 12 - 6
    return 'CDEFGAB'[letter % 7] + ('#' * d if d > 0 else 'b' * -d)


def nn(n):
    """音 → 音名（按它的拼写）"""
    m = round(n.midi)
    if n.dia is None: return f"{SHARP[m % 12]}{m // 12 - 1}"
    return f"{_put(n.dia, m % 12)}{n.dia // 7}"


def pcname(pc, h=None):
    """音级 → 音名：是和弦 h 的音就按和弦拼写，否则按 h 所在的调拼写"""
    pc %= 12
    if h is not None and h.ch is not None:
        L = getattr(h.ch, 'root_dia', None)
        if L is None and h.ch.symbol[:1] in tuple('CDEFGAB'): L = 'CDEFGAB'.index(h.ch.symbol[0])
        d = next((d for d, p in h.tones.items() if p == pc), None)
        if L is not None and d is not None: return _put(L + d - 1, pc)
    if h is not None:
        try: return re.match(r"[A-G][#bx]*", h.key.spell(60 + pc))[0]
        except Exception: pass
    return SHARP[pc]


def _declared(w):
    out = []
    for a, b, c in w.chords:
        if b - a < 1e-6 or c is None or c.root_pc is None: continue
        kind = getattr(c, 'kind', '') or ''
        if kind in ('set', 'nc') or abs(c.root_pc - round(c.root_pc)) > .01 or not c.tones: continue
        key = getattr(c, 'key', None) or w.key_at(a); root = int(round(c.root_pc)) % 12
        tones = {int(d): int(round(root + x)) % 12 for d, x in c.tones}
        bass = root if c.bass_pc is None else int(round(c.bass_pc)) % 12
        rom = c.roman or ''; seg = rom.split('/'); T = tonic(key); r = (root - T) % 12
        isrom = bool(re.match(ROM, seg[0])); sec = [p for p in seg[1:] if re.match(ROM, p)] if isrom else []
        if kind == 'aug6': tones = {1: root, 3: tones[3], **({5: tones[5]} if 5 in tones else {}), **({4: tones[4]} if 4 in tones else {}), 6: (root + 10) % 12}
        elif rom.startswith('N') and r == 1: kind = 'N'
        h = H(a, b, root, bass, tones, key, rom if isrom or kind else (c.symbol or rom), kind, bool(sec), None, True, True, w, 0, c)
        h.aim = _aim(h, seg[0] if isrom else '', T, r, bool(sec)); out.append(h)
        if not sec and h.aim is not None and h.aim != T: h.applied = True
    m = []
    for h in out:                                             # 同一和弦、同一低音接着写，算一个
        if m and abs(m[-1].end - h.beat) < 1e-6 and m[-1].root == h.root and m[-1].tones == h.tones and m[-1].bass == h.bass and m[-1].aim == h.aim and tonic(m[-1].key) == tonic(h.key): m[-1].end = h.end
        else: m.append(h)
    return m


def _aim(h, head, T, r, sec):
    if h.kind in ('aug6', 'N'): return None
    q = h.q; third = (h.third - h.root) % 12 if h.third is not None else None
    num = re.sub(r"^[b#n]*", '', head)
    if sec:
        if re.match(r"V(?![I])", num) and third == 4: return (h.root + 5) % 12
        if num.startswith('vii') or q in ('dim', 'dim7', 'hdim7') and not num.startswith('ii'): return (h.root + 1) % 12
        return None
    if q in ('dim', 'hdim7') and r == 2 and not num.startswith('vii'): return None      # iio、iiø7
    if q in ('dim', 'dim7', 'hdim7'): return (h.root + 1) % 12
    if third == 4 and r == 7: return T
    if q == 'dom7' and r in (0, 2, 4, 9, 11, 3, 8, 10): return (h.root + 5) % 12
    return None


# ───── 没写和弦的作品：从纵剖面归约 ─────
TPL = [(q, iv) for iv, q in ((( 0, 4, 7), 'maj'), ((0, 3, 7), 'min'), ((0, 3, 6), 'dim'), ((0, 4, 8), 'aug'), ((0, 4, 7, 10), 'dom7'), ((0, 4, 10), 'dom7'), ((0, 3, 7, 10), 'min7'), ((0, 4, 7, 11), 'maj7'),
                            ((0, 3, 6, 10), 'hdim7'), ((0, 3, 6, 9), 'dim7'))]
DEG = {0: 1, 3: 3, 4: 3, 6: 5, 7: 5, 8: 5, 9: 7, 10: 7, 11: 7}
STEP3 = {0: 0, 3: 2, 4: 2, 6: 4, 7: 4, 8: 4, 9: 6, 10: 6, 11: 6}


def lowest(ns):
    """此刻的低音：低音声部在响就是它（次中音偶尔越到下面不算），否则取最低的音"""
    return min([n for n in ns if n.line.role == 'bass'] or ns, key=lambda n: n.midi, default=None)


def _label(ns, thin=False):
    """同响的音 → (根音, 类型, 低音) 或 None；有拼写时必须是叠三度的拼写（Ab C Eb F# 不会被当成 Ab7）。
    thin：二、三部的写法，只有两个音名也认：低音上的三度、五度当原位，六度当第一转位"""
    let = {}
    for n in ns:
        pc = round(n.midi) % 12
        if n.dia is not None and let.setdefault(pc, n.dia % 7) != n.dia % 7: return None
    pcs = {round(n.midi) % 12 for n in ns}
    if len(pcs) == 2 and len(ns) >= 4:                                        # 四声部省了五音（或三音）：重复的那个是根音
        for root in pcs:
            x = next(p for p in pcs if p != root); d = (x - root) % 12
            if d in (3, 4, 7) and (x not in let or (let[x] - let[root]) % 7 == STEP3[d]) and sum(round(n.midi) % 12 == root for n in ns) >= 2: return root, {3: 'min', 4: 'maj', 7: 'open'}[d], round(lowest(ns).midi) % 12, (0, d)
    if thin and len(pcs) == 2 and len(ns) >= 2:
        lo = round(lowest(ns).midi) % 12; x = next(p for p in pcs if p != lo); d = (x - lo) % 12; g = None if lo not in let or x not in let else (let[x] - let[lo]) % 7
        if d in (3, 4, 7) and g in (None, STEP3[d]): return lo, {3: 'min', 4: 'maj', 7: 'open'}[d], lo, (0, d)
        if d in (8, 9) and g in (None, 5): return x, 'maj' if d == 8 else 'min', lo, (0, 12 - d)
    if not 3 <= len(pcs) <= 4: return None
    for root in pcs:
        iv = tuple(sorted((p - root) % 12 for p in pcs))
        for q, t in TPL:
            if iv == t and all(p not in let or root not in let or (let[p] - let[root]) % 7 == STEP3[(p - root) % 12] for p in pcs):
                return root, q, round(lowest(ns).midi) % 12, iv
    return None


def _inferred(w, thin=False):
    ls = [l for l in w.lines if not l.drums]; notes = sorted((n for l in ls for n in l.notes), key=lambda n: n.beat)
    pts = sorted({round(n.beat, 6) for n in notes}); ons = [n.beat for n in notes]; lab, k, act = {}, 0, []
    for t in pts:
        while k < len(notes) and notes[k].beat <= t + 1e-6: act.append(notes[k]); k += 1
        act = [n for n in act if n.end > t + 1e-6]; lab[t] = (_label(act, thin), len(act), sum(abs(n.beat - t) < 1e-6 for n in act))
    out = []
    for i, b0 in enumerate(w.bars):
        beats = [b0 + x for x in w.meters[i].beats] + [w.bars[i + 1] if i + 1 < len(w.bars) else w.end]
        for a, b in zip(beats, beats[1:]):
            if b <= a + 1e-6: continue
            j = bisect.bisect_left(pts, a - 1e-6); inn = []
            while j < len(pts) and pts[j] < b - 1e-6: inn.append(pts[j]); j += 1
            head = lab.get(inn[0]) if inn and abs(inn[0] - a) < 1e-6 else None
            hit = next(((t, lab[t]) for t in inn if lab[t][0]), None)
            if not inn and out and (z := bisect.bisect_right(pts, a + 1e-6)) and lab[pts[z - 1]][1] and any(n.beat <= a + 1e-6 < n.end - 1e-6 for n in notes[max(0, bisect.bisect_right(ons, a + 1e-6) - 24):bisect.bisect_right(ons, a + 1e-6)]):
                out[-1] = (out[-1][0], b, *out[-1][2:]); continue                                                       # 这一拍没有人起音、前面的和弦还响着：接着算它
            if hit is None: out.append((a, b, None, False, False)); continue
            (root, q, bass, iv), voices, _ = hit[1]
            clash = any(lab[t][0] and lab[t][0][0] != root and lab[t][2] >= 2 for t in inn)                    # 半拍上两声部同时换了和弦
            sure = head is not None and head[0] is not None and voices >= (2 if thin else 3) and not clash
            out.append((a, b, (root, q, bass, iv), sure, not sure and not clash and voices >= 3 and head is not None))      # late：拍头有延留，解决以后才成和弦
    m = []
    for a, b, l, sure, late in out:
        if l is None: l, sure = (0, 'none', 0, (0,)), False
        if m and m[-1][2] == l and m[-1][3] == sure: m[-1][1] = b
        else: m.append([a, b, l, sure, late])
    res = []
    for a, b, (root, q, bass, iv), sure, late in m:
        key = w.key_at(a); tones = {DEG[x]: (root + x) % 12 for x in iv}
        h = H(a, b, root, bass, tones, key, SHARP[root] + {'maj': '', 'min': 'm', 'none': '?', 'open': '5'}.get(q, q), 'none' if q == 'none' else '', False, None, sure, False, w, late=late)
        if q == 'dom7': h.aim = (root + 5) % 12
        elif q in ('dim', 'hdim7', 'dim7'): h.aim = (root + 1) % 12
        res.append(h)
    for x, y in zip(res, res[1:]):                                                                          # 真去了那儿才算属功能；大三和弦要在停顿处才认作属
        if x.q in ('dim', 'hdim7') and y.root != x.aim: x.aim = None
        if x.q == 'maj' and x.sure and y.sure and y.root == (x.root + 5) % 12 and any(y.beat - 1e-6 <= f < y.end - 1e-6 for f in getattr(w, 'fermatas', ())): x.aim = y.root
        x.applied = x.aim is not None and x.aim != tonic(x.key)
    return res


def spans(w):
    if getattr(w, '_hspans', None) is None:
        w._hspans = _declared(w) if w.chords else _inferred(w) if w.idiom in ('classical', 'romantic') else []   # 文艺复兴复调、民歌不按功能和声硬套
        for i, h in enumerate(w._hspans): h.i, h.w, h.ls = i, w, w._hspans
        w._hb = [h.beat for h in w._hspans]
    return w._hspans


def thin(w):
    """没写和弦的二、三部：声部少，和弦常缺音，判终止要宽一些"""
    ls = [l for l in w.lines if not l.drums and l.notes and not l.aux]; return not w.chords and 2 <= len(ls) <= 3 and not any(l.poly for l in ls)


def heard(w):
    """判终止用的和弦：写了的、能归约的照旧；二、三部和别的语汇没写和弦时，按实际响着的音归约一遍（只用来看停在哪里，不拿去挑声部的错）"""
    if spans(w) and not thin(w): return w._hspans
    if getattr(w, '_heard', None) is None:
        w._heard = _inferred(w, thin(w)) if len([l for l in w.lines if not l.drums and l.notes]) > 1 or any(l.poly for l in w.lines) else []
        for i, h in enumerate(w._heard): h.i, h.w, h.ls = i, w, w._heard
    return w._heard


def at(w, beat):
    ls = spans(w); i = bisect.bisect_right(w._hb, beat + 1e-6) - 1
    return ls[i] if i >= 0 and ls[i].end > beat + 1e-6 else None


# ───── 声部 ─────
VOICED = ('lead', 'voice', 'counter', 'bass')


def parts(w):
    """独立的旋律线（低到高不排序）：不含伴奏织体，全程八度叠置的并成一条"""
    c = getattr(w, '_parts', None)
    if c is None: c = w._parts = {}
    k = frozenset(w.scope or ())
    if k not in c:
        ls = [l for l in w.mono() if l.role in VOICED]; keep = []; at_ = {}
        for l in ls:
            at_[l] = d = {round(n.beat, 4): n.midi for n in l.notes}
            for o in keep:
                e = at_[o]; com = [b for b in d if b in e]
                if len(com) >= max(4, .8 * max(len(d), len(e))) and len({d[b] - e[b] for b in com}) == 1 and (d[com[0]] - e[com[0]]) % 12 == 0: break
            else: keep.append(l)
        c[k] = keep
    return c[k]


def outer(w):
    """(旋律线, 低音线)；没有就 None"""
    ps = parts(w)
    if len(ps) < 2: return (ps + [None])[0], None
    m = lambda l: sum(n.midi * n.dur for n in l.notes) / max(sum(n.dur for n in l.notes), 1e-9)
    bs = [l for l in ps if l.role == 'bass']; b = min(bs or ps, key=m); rest = [l for l in ps if l is not b]
    mel = w.melody
    return (mel if mel in rest else max(rest, key=m)), b


def during(line, a, b):
    """[a, b) 内响着的音（含从前面延过来的）"""
    i = bisect.bisect_right(line._b, a + 1e-6) - 1
    if i < 0 or line.notes[i].end <= a + 1e-6: i += 1
    out = []
    while i < len(line.notes) and line.notes[i].beat < b - 1e-6: out.append(line.notes[i]); i += 1
    return out


def sounding(w, a, b, start=False):
    """全曲有音高的线在 [a, b) 里的音；start=True 只取 a 这一刻响着的"""
    ix = getattr(w, '_snd', None)
    if ix is None:
        ns = sorted((n for l in w.lines if not l.drums for n in l.notes), key=lambda n: n.beat)
        ix = w._snd = (ns, [n.beat for n in ns], max((n.dur for n in ns), default=0))
    ns, bs, mx = ix; i = bisect.bisect_left(bs, a - mx - 1e-6); out = []
    hi = a + 1e-4 if start else b - 1e-6
    while i < len(ns) and bs[i] < hi:
        if ns[i].end > a + 1e-6: out.append(ns[i])
        i += 1
    return out


def last_tone(line, h):
    """这条线离开和弦 h 之前的最后一个和弦音"""
    ns = [n for n in during(line, h.beat, h.end) if round(n.midi) % 12 in h.pcs]
    return ns[-1] if ns else None


def _ph(n): return n.phrase[0] if isinstance(n.phrase, tuple) else n.phrase      # 谱面里 || 分出的乐句序号


def after(n, h, extra=0.0):
    """n 之后到 h 结束为止同一条线上的音；中间断开（≥1 拍休止、换乐句）就停"""
    out, p = [], n
    while (q := p.next) is not None and q.beat < h.end + extra - 1e-6:
        if q.beat - p.end > 1 - 1e-6 or _ph(q) != _ph(p) or boundary(n.w, p.end - 1e-3, q.beat + 1e-3): break
        out.append(q); p = q
    return out


def boundaries(w):
    """乐句边界的时刻：段落起点、延长记号的音之后、主旋律休止 ≥1 拍或换乐句处、两端"""
    if getattr(w, '_bnd', None) is None:
        t = {0.0, w.end} | {s[1] for s in w.sections} | {s[2] for s in w.sections}; m = w.melody
        if m is not None:
            for f in getattr(w, 'fermatas', ()):
                if (n := m.at(f)): t.add(n.end)
            for a, b in zip(m.notes, m.notes[1:]):
                if b.beat - a.end > 1 - 1e-6: t.add(b.beat)
                elif _ph(a) != _ph(b): t.add(b.beat)
        w._bnd = sorted(t)
    return w._bnd


def boundary(w, a, b):
    """[a, b] 里有没有乐句边界"""
    bs = boundaries(w); i = bisect.bisect_left(bs, a - 1e-3)
    return i < len(bs) and bs[i] <= b + 1e-3


# ───── 进行 ─────
def leave(h, pc):
    """离开 h 之后，第一个不再含 pc 的和弦；中间的和弦（属功能延长、共同音保持）一并返回：(目标, [途经])"""
    way, y = [], h.next
    while y is not None and y.sure and pc in y.pcs: way.append(y); y = y.next
    return y, way


def tail(y):
    """y 起连着同根音的和弦，最后一个"""
    while y.next is not None and y.next.root == y.root: y = y.next
    return y


def _scaledeg(h): return {0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 3, 7: 4, 8: 5, 9: 5, 10: 6, 11: 6}[h.deg]


def in_sequence(a, b):
    """a→b 是模进的一环：前面或后面隔一两个和弦有同样的根音级差，或处在五度圈连环里"""
    ls = a.ls; st = lambda x, y: (_scaledeg(y) - _scaledeg(x)) % 7
    seq = []
    for h in ls[max(0, a.i - 6):a.i + 8]:
        if not seq or seq[-1].root != h.root: seq.append(h)
    ia = next((i for i, h in enumerate(seq) if same(h, a)and h.beat <= a.beat + 1e-6 and h.end >= a.beat - 1e-6 or h is a), None)
    if ia is None or ia + 1 >= len(seq): return False
    d = [st(x, y) for x, y in zip(seq, seq[1:])]
    if d[ia] == 3 and (d[max(0, ia - 1):ia + 2].count(3) >= 3 or d[ia:ia + 3].count(3) >= 3 or d[max(0, ia - 2):ia + 1].count(3) >= 3): return True
    for p in (2, 3):                                           # 周期 2、3 的级差型重复一次
        for s0 in range(ia - 2 * p + 1, ia + 1):
            if s0 >= 0 and s0 + 2 * p <= len(d) and d[s0:s0 + p] == d[s0 + p:s0 + 2 * p] and sum(d[s0:s0 + p]) % 7: return True
    return False


def sixfour(h):
    if h.pos != 5 or 7 in h.tones or h.fifth is None or h.q not in ('maj', 'min'): return ''        # 减三和弦的“四六”低音是 4，下行到 3，算属功能
    y, p = h.next, h.prev; w = h.w
    while y is not None and same(y, h) and y.bass == h.bass: y = y.next
    z = y                                                      # 终止四六：同一低音上接大三和弦或属七，中间可插重属
    while z is not None and z.bass != h.bass and (z.aim == h.bass and min((z.bass - h.bass) % 12, (h.bass - z.bass) % 12) <= 2 or z.kind == 'aug6'): z = z.next
    cad = z is not None and z.root == h.bass and (z.third is None or (z.third - z.root) % 12 == 4)
    if cad and h.declared and h.deg == 0: return 'cadential'
    if p is not None and y is not None and p.bass == h.bass == y.bass and p.root == y.root: return 'pedal'                  # I–IV64–I、V–I64–V
    if cad and not (h.declared and h.deg in (5, 2) and y is not None and y.deg == 0): return 'cadential'
    if (p is not None and same(p, h) and p.bass != h.bass) or (y is not None and same(y, h) and y.bass != h.bass): return 'arpeggiated'
    if p is not None and y is not None:
        if p.bass == h.bass == y.bass: return 'pedal'
        a, b = (h.bass - p.bass + 6) % 12 - 6, (y.bass - h.bass + 6) % 12 - 6
        if 0 < abs(a) <= 2 and 0 < abs(b) <= 2: return 'passing'       # 含低音往返的一种
        if a == 0 and abs(b) <= 2 or b == 0 and abs(a) <= 2: return 'pedal'  # 一边保持、一边级进
    if p is None and y is not None and y.bass == h.bass or y is None and p is not None and p.bass == h.bass: return 'pedal'
    return None


# ───── 外音 ─────
def _step(a, b):
    """a→b 是级进吗：+1 上行、-1 下行、0 不是（同音也算 0）；增二度按拼写算级进"""
    d = b.midi - a.midi
    if a.dia is not None and b.dia is not None and abs(b.dia - a.dia) == 1 and abs(d) <= 3: return 1 if d > 0 else -1 if d < 0 else (1 if b.dia > a.dia else -1)
    return 0 if d == 0 or abs(d) > 2 else 1 if d > 0 else -1


def _dia(a, b):
    """a→b 换了音名的级进（C–C# 不算）：外音离开时要这样才算解决"""
    return _step(a, b) if a.dia is None or b.dia is None or a.dia != b.dia and abs(b.midi - a.midi) <= 2 else 0


def _rub(n, h):
    """与正在响的和弦音同名、差半音（G# 压着 G）：跳进来的不能当倚音讲"""
    return n.dia is not None and any(x.dia is not None and (x.dia - n.dia) % 7 == 0 and round(x.midi - n.midi) % 12 and round(x.midi) % 12 in h.pcs for x in sounding(n.w, n.beat, n.beat, True) if x is not n)


def nct(n):
    """给一个音贴名字。连着反复的同音当一个音看；进入或离开处的休止当作没有邻音"""
    w = n.w; h = at(w, n.beat)
    if h is None or not h.sure: return '?'
    pc = round(n.midi) % 12
    if pc in h.pcs or pc == h.bass: return 'chord'
    p, q = n, n
    while p.prev is not None and p.prev.midi == p.midi and p.beat - p.prev.end < 1 and at(w, p.prev.beat) is h: p = p.prev
    while q.next is not None and q.next.midi == q.midi and q.next.beat - q.end < 1 and at(w, q.next.beat) is h: q = q.next
    a = p.prev if p.prev is not None and p.beat - p.prev.end < 1 - 1e-6 else None
    b = q.next if q.next is not None and q.next.beat - q.end < 1 - 1e-6 else None
    si = _step(a, n) if a is not None else 0; so = _step(n, b) if b is not None else 0
    ch = lambda x: x is not None and (g := at(w, x.beat)) is not None and round(x.midi) % 12 in g.pcs
    if a is not None and a.midi == n.midi:
        if so < 0: return 'suspension'
        if so > 0: return 'retardation'
        c = b.next if b is not None else None
        return 'delayed' if c is not None and _step(n, c) else 'pedal' if b is not None and b.midi == n.midi else None
    if si and so and (_dia(n, b) or _dia(a, n) and n.dia is not None): return 'passing' if si == so else 'neighbor' if _dia(n, b) else None
    so = _dia(n, b) if b is not None else 0; onset = n.beat <= h.beat + 1e-3 and w.strength(n.beat) <= 2          # 与和弦同时、落在拍上：只能是倚音一类，逸音和先现音要在弱处
    c = b.next if b is not None else None; z = a.prev if a is not None else None
    if b is not None:                                          # 先现：下一和弦的音，自己又短
        g = at(w, b.beat)
        if g is not None and g is not h and pc in g.pcs and not onset and (b.midi == n.midi or n.dur <= 1): return 'anticipation'
    if h.next is not None and pc in h.next.pcs and q.end >= h.end - 1e-3 and not onset and n.dur <= max(1, .34 * h.dur): return 'anticipation'
    if si and b is not None and c is not None:
        if _step(b, c) == si and _step(b, c) != 0 and (b.midi - n.midi) * si < 0 and abs(b.midi - n.midi) <= 5 and _step(a, b) == -si and c.midi == a.midi: return 'group'
        if (b.midi - n.midi) * si < 0 and abs(b.midi - n.midi) <= 5 and _step(b, c) == si: return 'group'
        if (b.midi - n.midi) * si > 0 and abs(b.midi - n.midi) <= 5 and _step(b, c) == -si: return 'cambiata'
    if so and not si:
        if z is not None and _step(z, a) and abs(n.midi - a.midi) <= 5 and _step(n, b) and b.midi == z.midi: return 'group'
        return 'appoggiatura'
    if si and not onset: return 'escape'
    if b is not None and c is not None and _step(n, c) and c.beat - n.beat <= 2 + 1e-6 and (ch(b) or _step(b, c) == -_step(n, c)) and not _rub(n, h): return 'delayed'      # 先绕和弦音，或两边夹住再解决
    return None


# ───── 没写和弦时：这个音讲得通吗 ─────
AUG6 = [((0, 0), (4, 2), (10, 5)), ((0, 0), (4, 2), (7, 4), (10, 5)), ((0, 0), (4, 2), (6, 3), (10, 5))]          # 增六：(半音, 字母)
STACK = [tuple((x, STEP3[x]) for x in iv) for _, iv in TPL] + [((0, 0), (3, 2), (7, 4), (11, 6)), ((0, 0), (4, 2), (8, 4), (11, 6)), ((0, 0), (4, 2), (8, 4), (10, 6)), ((0, 0), (4, 2), (7, 4), (10, 6), (13 % 12, 1)), ((0, 0), (4, 2), (7, 4), (10, 6), (2, 1))] + AUG6


def _fit(n, r, S):
    """音 n 是不是以 r 为根的和弦 S 里的音（音高与拼写都对）"""
    d = (round(n.midi) - round(r.midi)) % 12; g = None if n.dia is None or r.dia is None else (n.dia - r.dia) % 7
    return any(d == x and g in (None, l) for x, l in S)


def tertian(ns):
    """这些音恰好叠成一个三度和弦"""
    return any(all(_fit(n, r, S) for n in ns) and _whole(ns, r, S) for r in ns for S in STACK)


def _whole(inn, r, S):
    """这些和弦音够不够撑起 S：有三音，或有根音加五音；九音要有七音撑着；增六要三音、增六度俱全，两个变化音各走半音"""
    iv = {(round(n.midi) - round(r.midi)) % 12 for n in inn}
    if len(S) == 5 and 10 not in iv or len(iv) > 1 and not (iv & {3, 4} or iv == {0, 7}): return False
    if S not in AUG6: return True
    return {4, 10} <= iv and all(n.next is None or n.next.midi - n.midi in ((0, -1) if (round(n.midi) - round(r.midi)) % 12 == 0 else (0, 1, -1)) for n in inn if (round(n.midi) - round(r.midi)) % 12 in (0, 10))


def _off(n, t):
    """在拍上的 n 若是外音，它解决到哪个音：级进离开（延留向下，或半音向上），或绕一两个音再级进 → (解决音, 是否延留)；没有去处 → None"""
    q = n
    while q.next is not None and q.next.midi == q.midi and q.next.beat - q.end < 1e-3: q = q.next
    held = n.beat < t - .05 or n.prev is not None and n.prev.midi == n.midi and n.beat - n.prev.end < 1e-3
    m, k, end = q.next, 0, q.end
    if q.end - t > 3: return None
    low = lowest(sounding(n.w, t, t, True)) is n                                           # 低音定和声：低音上的外音要直接解决，不能绕
    while m is not None and k < (1 if low else 3) and m.beat - end < (1 - 1e-6 if k == 0 else 1e-3) and (k == 0 or m.beat - q.end <= (1 if held else .5) + 1e-6):
        d = _dia(n, m)
        if d and (not held or d < 0 or m.midi - n.midi <= 1.01 or k == 0 and _ninth(n, t)): return m, held
        end, m, k = m.end, m.next, k + 1
    return None


def _ninth(n, t):
    """9–10：低音上方的二度、九度可以向上走（延迟音）"""
    lo = lowest(sounding(n.w, t, t, True)); return lo is not None and round(n.midi - lo.midi) % 12 == 2


def misfits(w, t, trace=None):
    """t 这一刻的音里，任何说得通的和弦都解释不了的那几个；讲得通就返回 []。
    说得通 = 有一个三度和弦（或增六）容得下其中至少两个音级，其余的（至多两个音级）都是外音：延留照规矩解决；新起的倚音、经过音解决到这个和弦的音上；或是三拍以上的持续音"""
    ns = [n for l in w.mono() if (n := l.at(t + .05)) and n.beat <= t + .05]                     # 三连音录谱的零头不算
    if len({round(n.midi) % 12 for n in ns}) < 3 or tertian(ns): return []
    off = {n: _off(n, t) for n in ns}; best = None; lo = lowest(ns)
    for S in STACK[:2]:                                        # 整个属和弦当倚音压在主音上，各部一起级进解决
        up = [n for n in ns if not _fit(n, lo, S)]
        if len({round(n.midi) % 12 for n in up}) >= 3 and tertian(up) and all(off[n] and _fit(off[n][0], lo, S) for n in up): return []
    for r in ns:
        for S in STACK:
            out = [n for n in ns if not _fit(n, r, S)]; inn = [n for n in ns if n not in out]
            if len({round(n.midi) % 12 for n in inn}) < 2 or len({round(n.midi) % 12 for n in out}) > 2: continue
            iv = {(round(n.midi) - round(r.midi)) % 12 for n in inn}
            if iv & {3, 4}:
                if not _whole(inn, r, S): continue
            elif {0, 7} <= iv and iv <= {0, 7, 10} and (len({round(n.midi) % 12 for n in out}) < 2 or all(n.beat >= t - .05 and n.prev is not None and _dia(n.prev, n) and off[n] and off[n][0] is n.next for n in out)) and any(abs(x.beat - t) > .05 and _fit(x, r, S) and (round(x.midi) - round(r.midi)) % 12 in (3, 4) for x in sounding(w, t - 1, t + .95)): pass      # 和弦没换，三音刚唱过或马上就到
            else:                                              # 三音还没到：要由唯一的那个外音（4–3 之类）解决出来，解决前拍上不再换和弦
                to = next((off[n] for n in out if off[n] and _fit(off[n][0], r, S) and (round(off[n][0].midi) - round(r.midi)) % 12 in (3, 4)), None)
                if to is None or len({round(n.midi) % 12 for n in out if not (off[n] and off[n][1] and off[n][0].midi < n.midi)}) > 1 or not ({0, 7} <= iv or 0 in iv and to[1]) or not _whole(inn + [to[0]], r, S): continue
                if any(t + .05 < x.beat < to[0].beat - .05 and w.strength(x.beat) <= 2 for l in w.mono() if l is not to[0].line for x in during(l, t, to[0].beat)): continue
            if any(l == 6 and x == 11 for x, l in S) and any((round(n.midi) - round(r.midi)) % 12 == 11 and off[n] and off[n][0].midi > n.midi for n in inn): continue      # 大七度向上走的是导音，不是七和弦的七音
            still = lambda m: m.beat - t <= 1 + 1e-6 or not any(t + .05 < x.beat < m.beat - .05 and w.strength(x.beat) <= 2 and tertian([y for l in w.mono() if (y := l.at(x.beat))]) for l in w.mono() if l is not m.line for x in during(l, t, m.beat))
            bad = [n for n in out if not (n.dur >= 3 or off[n] and (off[n][1] or _fit(off[n][0], r, S)) and still(off[n][0]))]        # 解决之前和弦已经换成别的，就不算在这里解决
            if not bad:
                if trace is not None: trace.append((r, S, out))
                return []
            k = (len(bad), len(out), len(S))
            if best is None or k < best[0]: best = (k, bad)
    return best[1] if best else [n for n in ns if not off[n]][:1]


# ───── 终止 ─────
NAMES = dict(PAC='完满正格终止', IAC='不完满正格终止', HC='半终止', PHC='弗里几亚半终止', DC='阻碍终止', PC='变格终止', EC='回避终止', MC='调式终止')


@dataclass
class Cad:
    """kind 见 NAMES；goal/pre: H；top: 旋律落音在主音上方几个半音（没有旋律为 None）；strict: 半终止是否站得稳：原位的 V，古典还要不带七音，浪漫派与爵士流行 V7、V7sus4 都算；why: 不够更高一级的原因"""
    kind: str; goal: H; pre: H; tonic: int; top: int | None = None; strict: bool = True; why: str = ''
    @property
    def beat(s): return s.goal.beat
    @property
    def name(s): return NAMES[s.kind]


def singing(w, a, b, line=None):
    """[a, b) 里正在唱旋律的那条线：旋律声部（lead、voice）里这时位置最高、又唱了四分之一以上时间的；line 指定时就是它；没有返回 None"""
    d = lambda n: min(n.end, b) - max(n.beat, a); c = []
    for l in w.lines:
        if l.drums or l.aux or not (line in (l.name, l.of) if line else l.role in ('lead', 'voice', 'melody')): continue
        ns = [n for n in during(l, a, b) if d(n) > 0]; t = sum(map(d, ns))
        if l.poly: ns = [max((m for m in ns if abs(m.beat - n.beat) < 1e-3), key=lambda m: m.midi) for n in ns]
        if t >= .25 * (b - a) - 1e-6: c.append((sum(n.midi * d(n) for n in ns) / t, l))
    return max(c, key=lambda x: x[0])[1] if c else None


def _top(w, h, T=None, line=None):
    """旋律在这个和弦里真正停住的音。看这时正在唱的旋律声部里最高的那条（singing）；和弦音里最长的那个算停住（同一和弦里解决掉的延留、倚音，引向下句的弱起都不算），
    一样长的看头两个，有主音 T 就算落在主音上，否则取先到的；整个和弦里一直悬着外音，就是没落下来；没有旋律时取最高音"""
    d = lambda n: min(n.end, h.end) - max(n.beat, h.beat); m = singing(w, h.beat, h.end, line) or w.melody; ns = during(m, h.beat, h.end) if m is not None else []
    if m is not None and m.poly: ns = [n for n in ns if not any(abs(o.beat - n.beat) < 1e-3 and o.midi > n.midi for o in ns)]
    ns = [n for n in ns if round(n.midi) % 12 in h.pcs] or ns[:1]; m = max(map(d, ns), default=0); ns = [n for n in ns if d(n) >= m - 1e-3][:2]
    n = next((n for n in ns if T is not None and round(n.midi - T) % 12 == 0), ns[0] if ns else None)
    if n is None: s = sounding(w, h.beat, h.end); n = max(s, key=lambda n: n.midi) if s else None
    return n


def _identify(w, y, T, minor, line=None):
    """以 T 为主音，停在 y 上算什么终止"""
    s = y.prev
    while s is not None and same(s, y) and s.pos != 5: s = s.prev
    if s is None or not (y.sure and s.sure) or y.third is None and (w.idiom in ('classical', 'counterpoint', 'romantic') or (y.root - T) % 12 != 7): return None
    r, p = (y.root - T) % 12, (s.root - T) % 12; maj = y.third is None or (y.third - y.root) % 12 == 4
    loose = w.idiom not in ('classical', 'counterpoint', 'romantic'); siv = {(x - s.root) % 12 for x in s.pcs}
    dom = s.aim == T or p == 7 and (4 in siv or loose and siv & {2, 5} and 3 not in siv) or loose and p == 1 and {4, 10} <= siv      # 流行、爵士：挂四的属、三全音代理也算
    n = _top(w, y, T, line); top = None if n is None else round(n.midi - T) % 12
    if r == 0 and y.pos != 5 and (7 not in y.tones or loose or y.q == 'maj7'):
        if dom:
            if s.pos == 7 and y.pos == 3: return Cad('EC', y, s, T, top, why='V 的七音在低音，只能落到 I 的第一转位')
            if p in (7, 1) and s.pos == 1 and y.pos == 1 and top == 0: return Cad('PAC', y, s, T, top)
            return Cad('IAC', y, s, T, top, why='属和弦是 viio 或转位' if p not in (7, 1) or s.pos != 1 else '主和弦不是原位' if y.pos != 1 else f"旋律停在 {nn(n) if n else '？'}" + (f"（{n.line}）" if n else '') + "，不是主音")
        if p == 5 or p == 2 and s.pos == 3: return Cad('PC', y, s, T, top)
        if p in (7, 10): return Cad('MC', y, s, T, top, why='属和弦没有导音')
        return None
    if r == 7 and maj:
        k = 'PHC' if minor and p == 5 and s.pos == 3 and y.pos == 1 else 'HC'
        ok = y.pos == 1 and (7 not in y.tones or w.idiom not in ('classical', 'counterpoint'))                                        # 浪漫派、爵士、流行：停在 V7、V7sus4 上照样是半终止
        return Cad(k, y, s, T, top, ok, '' if ok else '停在属七或转位的属上，不是稳定的半终止')
    if dom and (r in (8, 9) or r == 5 and y.pos == 3): return Cad('DC', y, s, T, top)
    return None


def _cad(w, y, key=None, line=None):
    if y is None or not y.sure: return None
    if key is not None or y.declared:
        k = key or y.key
        c = _identify(w, y, tonic(k), k.scale.minorish, line)
        if c is None and key is None and y.prev is not None and tonic(y.prev.key) != tonic(k): c = _identify(w, y, tonic(y.prev.key), y.prev.key.scale.minorish, line)
        return c
    s = y.prev                                                 # 归约来的和弦只有全曲的调：正格看进行本身，其余在近关系调里找
    if s is not None and s.sure and y.root == (s.root + 5) % 12 and s.third is not None and (s.third - s.root) % 12 == 4 and y.q in ('maj', 'min') and (s.q == 'dom7' or s.aim == y.root): return _identify(w, y, y.root, y.q == 'min', line)
    t = tonic(y.key); mi = y.key.scale.minorish
    for T, m in [(t, mi), ((t + 3) % 12, False) if mi else ((t + 9) % 12, True), ((t + 7) % 12, mi), ((t + 5) % 12, mi), ((t + 2) % 12, True), ((t + 4) % 12, True), ((t + 10) % 12, False), ((t + 8) % 12, False)]:
        if (c := _identify(w, y, T, m, line)) and (c.kind != 'IAC' or c.pre.aim == T): return c
    return None


def _clausula(w, beat, key=None):
    """没写和弦的二、三部对位：两部由 6–8（或 3–1）级进会合到同一音级，或低音 5–1、上面由导音或二级走到主音，算完满终止"""
    ls = [l for l in w.mono() if l.role in VOICED]; ns = [n for l in ls if (n := l.at(beat)) and n.prev is not None and n.beat - n.prev.end < 1e-3]
    for a in ns:
        for b in ns:
            if a.line is not b.line and abs(a.beat - b.beat) < 1e-6 and round(a.midi - b.midi) % 12 == 0 and (_dia(a.prev, a) > 0 and _dia(b.prev, b) < 0 and (a.midi - a.prev.midi == 1 or b.prev.midi - b.midi == 1)
               or a.midi >= b.midi and b.midi - b.prev.midi in (5, -7) and a.midi - a.prev.midi in (1, -2) and abs(a.dia - a.prev.dia if None not in (a.dia, a.prev.dia) else 1) == 1):
                T = round(a.midi) % 12
                if key is not None and T != tonic(key): continue
                k = key or w.key_at(beat); g = H(a.beat, max(a.end, b.end), T, T, {1: T}, k, SHARP[T], 'clausula', declared=False, w=w); p = H(max(a.prev.beat, b.prev.beat), a.beat, (T + 7) % 12, round(min(a.prev.midi, b.prev.midi)) % 12, {5: (T + 2) % 12, 3: (T + 11) % 12}, k, '6–8', 'clausula', declared=False, w=w)
                n = _top(w, g, T); top = 0 if n is None else round(n.midi - T) % 12; return Cad('PAC' if top == 0 else 'IAC', g, p, T, top, why='' if top == 0 else f"旋律停在 {nn(n)}（{n.line}），不是主音")
    return None


def cadence_at(w, beat, key=None):
    """拍 beat 处的和弦作为乐句的停顿点，构成哪种终止。key 不给就用当处的调。全工具只有这一处判终止"""
    if spans(w) and not thin(w): return _cad(w, at(w, beat), key)
    return _clausula(w, beat, key) or _cad(w, next((h for h in heard(w) if h.beat <= beat + 1e-6 < h.end), None), key)


def closing(w, a, b, key=None, elide=False):
    """[a, b) 拍这一句收在哪种终止。看最后一个和弦；末小节小节头上的和弦若更像终止（其后只是引向下句的短和弦），以它为准。elide：下一句从末小节起，只看小节头"""
    last = w.bars[w.bar_of(b - 1e-3)]; head = cadence_at(w, max(a, last), key)
    if elide: return head
    end = cadence_at(w, b - 1e-3, key); rank = lambda c: 0 if c is None else dict(PAC=4, IAC=3, HC=3, PHC=3, PC=2, DC=2, MC=2, EC=1)[c.kind] - (not c.strict)
    if end is None and spans(w):                              # 没有终止进行也要说得出停在哪
        y = at(w, b - 1e-3); y = y and next((h for h in reversed(spans(w)) if h.end <= b + 1e-3 and h.beat >= last - 1e-3 and h.sure), None)
        end = _cad(w, y, key) if y is not None and y.beat >= a - 1e-6 else None
    return head if rank(head) >= 2 > rank(end) else end or head


def cadences(w, a, b, key=None, line=None):
    out = [c for h in heard(w) if a - 1e-6 <= h.beat < b - 1e-6 and (c := _cad(w, h, key, line))]
    if not spans(w) or thin(w):                                # 没写和弦：两部会合的也算
        ts = sorted({n.beat for l in w.mono() if l.role in VOICED for n in l.notes if a - 1e-6 <= n.beat < b - 1e-6}); have = {round(c.beat, 3) for c in out if c.kind in ('PAC', 'IAC')}
        cl = [c for t in ts if round(t, 3) not in have and (c := _clausula(w, t, key))]; out = sorted([c for c in out if round(c.beat, 3) not in {round(x.beat, 3) for x in cl}] + cl, key=lambda c: c.beat)
    return out
