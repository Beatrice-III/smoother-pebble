"""曲式：乐句与终止、乐段与乐句体、各种曲式、动机贯穿、高潮、结尾。

主张（声称什么就核对什么）
  s.claim("plan", "A", "a4:HC a'4:PAC")      一段的句表。句 = 字母 + 小节数 [+扩充小节] [:终止[@调]] [^]
      同字母 = 同一开头，加 ' = 变化重复，换字母 = 新材料；末尾 ^ = 叠接（本句末小节就是下句首小节，只算一次）
      终止 PAC IAC HC DC EC PC open none；也可写 1–7 表示旋律落在第几级（民歌、五声、调式里的“落音”）
  s.claim("shape", "*", "sonata P=A TR=tr S=B DEV=dev top=dev:7 end=PAC")      全曲一行
      第一个词是曲式名（TYPES）；功能=位置（段名、A#2、A:1-8，逗号并列）；段名本身就是功能名时可省；
      top= 旋律最高处；end= PAC IAC HC PC open loop fade cold 或 @调（停在哪个调）
"""
from __future__ import annotations
import bisect, difflib, math, re
from dataclasses import dataclass, field
from statistics import median
from types import SimpleNamespace as _NS
from .. import harmony_id as hid
from ..grid import YueError
from .core import CLAIMS, Hit, REQ, claim, rule, thread, NAMES
from .melody import said

CL, CLR, CLC = 'classical', 'classical romantic', 'classical counterpoint romantic'
STRONG = dict(PAC=5, IAC=4, PC=3, HC=2, V7=2, EC=1, DC=1, none=0)
CADS = dict(PAC='完满终止（原位 V–I，旋律落 1）', IAC='不完满终止（V–I，旋律落 3、5 或有转位）', HC='半终止（停在原位 V）', DC='阻碍终止（V 后不到 I）',
            EC='躲避终止（V 后目标落空，句子重来）', PC='变格终止（IV–I）', open='不收束', none='不作终止')
TYPES = dict(one='一部曲式', binary='二部', rounded='再现二部', ternary='三部', ternary5='三五部 ABABA', abc='无再现三部', compound='复三部', rondo='回旋', sonata='奏鸣',
             sonatina='小奏鸣（无展开部）', sonatarondo='回旋奏鸣', variations='变奏（骨架固定）', freevariations='自由变奏', ground='固定低音', chaconne='恰空（和声固定）',
             ritornello='利都奈罗', arch='拱形', strophic='分节歌', through='通作', aaba='AABA', blues12='十二小节布鲁斯', qczh='起承转合', song='主副歌', loop='循环', free='自由')
FUNCS = dict(P='主部', TR='连接部', S='副部', C='结束部', DEV='展开部', RT='回头连接', R='叠部', E='插部', T='主题', VAR='变奏', A='A 段', B='B 段', D='D 段', TRIO='三声中部',
             CODA='尾声', CODETTA='收束段', INTRO='引子', OUTRO='尾奏', INTERLUDE='间奏', THEME='主题', VERSE='主歌', PRE='预副歌', CHORUS='副歌', POST='后副歌', BRIDGE='桥',
             SOLO='独奏', BREAK='休整', BUILD='铺垫', DROP='落下', CLIMAX='高潮')
ALIAS = dict(PRECHORUS='PRE', POSTCHORUS='POST', HOOK='CHORUS', DEVELOPMENT='DEV', EPISODE='E', VARIATION='VAR', BREAKDOWN='BREAK', CLOSING='CODETTA', ENDING='OUTRO', TAIL='CODA')
FRAME = {'INTRO', 'OUTRO', 'CODA', 'CODETTA', 'INTERLUDE'}
SIM = .65           # 相似度过此算“同一材料”。校准（两小节一比）：欧美民歌真复现 94% 过线、异曲误认 2%；汉族民歌 92% / 4%；提琴舞曲 100% / 4%；弦乐四重奏 93% / 11%


# ───────── 取材 ─────────
def memo(w): return w.__dict__.setdefault('_form', {})
def T(w, i): return w.bars[i] if i < len(w.bars) else max(w.end, w.bars[-1])
def nb(w): return len(w.bars)
def tonic(w, i): return int(round(w.keys[max(0, min(i, nb(w) - 1))].tonic_pc)) % 12
def minor(w, i=0): return bool(w.keys[max(0, min(i, nb(w) - 1))].scale.minorish)
def at_bar(w, i): return f"第 {i + 1} 小节"
def pcn(pc): return NAMES[int(round(pc)) % 12]


def nm(n):
    """音名带八度，拼写照谱"""
    if n.dia is None: return f"{pcn(n.midi)}{int(round(n.midi)) // 12 - 1}"
    a = round(n.midi) - (12 * (n.dia // 7 + 1) + (0, 2, 4, 5, 7, 9, 11)[n.dia % 7])
    return 'CDEFGAB'[n.dia % 7] + ('#' * a if a > 0 else 'b' * -a) + str(n.dia // 7)


DEG = ['1', 'b2', '2', 'b3', '3', '4', '#4', '5', 'b6', '6', 'b7', '7']
def deg(pc, t): return DEG[int(round(pc - t)) % 12]


def top(l):
    """一条线的旋律音；和弦轨取每个起音点的最高音"""
    if not l.poly: return l.notes
    if not hasattr(l, '_top'):
        d = {}
        for n in l.notes:
            k = round(n.beat, 4)
            if k not in d or n.midi > d[k].midi: d[k] = n
        l._top = [d[k] for k in sorted(d)]
    return l._top


def inside(l, lo, hi):
    ns = top(l)
    if not hasattr(l, '_tb'): l._tb = [n.beat for n in ns]
    return ns[bisect.bisect_left(l._tb, lo - 1e-6):bisect.bisect_left(l._tb, hi - 1e-6)]


def cover(l, lo, hi):
    """这条线在 [lo,hi) 拍里响着多少拍：前面延进来的算，双音只算一次"""
    out = 0.0; e = lo
    for n in l.notes:
        if n.beat >= hi - 1e-6: break
        x, y = max(n.beat, e), min(n.end, hi)
        if y > x + 1e-6: out += y - x; e = y
    return out


def _named(w, name):
    """轨名 → 当旋律看的那条线；有双音的轨取上面一条"""
    ls = [l for l in w.lines if name in (l.name, l.of) and not l.drums and l.notes]
    return max(ls, key=lambda l: (not l.aux, sum(n.midi for n in l.notes) / len(l.notes))) if ls else thread(w, name)


class only:
    """主张写了 line=：这期间只把这几条线当旋律（几条轮流唱的用 + 连起来）"""
    def __init__(s, w, line):
        s.w, s.line = w, str(line or '')
        if s.line: s.ls = [_named(w, x) for x in s.line.split('+')]
    def __enter__(s):
        s.was = s.w.__dict__.get('_only')
        if s.line: s.w.__dict__['_only'] = (s.line, s.ls)
    def __exit__(s, *_):
        s.w.__dict__.pop('_only', None)
        if s.was: s.w.__dict__['_only'] = s.was


def lead(w, a, b):
    """[a,b) 小节里唱主句的那条线。旋律角色只要还响着（哪怕只是前面延过来的长音），就不拿伴奏、对位当旋律"""
    o = w.__dict__.get('_only', ('', None)); c = memo(w).setdefault('lead', {}); k = (a, b, o[0])
    if k not in c:
        lo, hi = T(w, a), T(w, b); best = None
        for want in ([None] if o[1] else [('voice', 'lead', 'melody'), None]):
            ls = o[1] or [l for l in w.lines if not l.drums and (l.role in want if want else l.role not in ('bass', 'pad', 'fx', 'texture'))]
            best = [(d, -i, l) for i, l in enumerate(ls) if (d := cover(l, lo, hi)) > 1e-6]
            if best: break
        c[k] = max(best, key=lambda x: x[:2])[2] if best else None
    return c[k]


def mel(w, a, b, l=None):
    l = l or lead(w, a, b)
    return inside(l, T(w, a), T(w, b)) if l else []


def feat(w, l, a, n):
    """{小节内拍位: 音高}，拍位取到十六分附近"""
    c = memo(w).setdefault('feat', {}); k = (id(l), a, n)
    if k not in c:
        lo = T(w, a); c[k] = {round((x.beat - lo) * 6) / 6 if abs((x.beat - lo) * 4 % 1) > .1 else round((x.beat - lo) * 4) / 4: x.midi for x in inside(l, lo, T(w, a + n))} if l else {}
    return c[k]


def alike(x, y, flip=False):
    """两组 {拍位: 音高} 有多像（0–1，移调、移级不影响）：节奏重合与走向一致各半；节奏改写但音高顺序照旧的另认"""
    if not x or not y: return 0.0
    A, B = set(x), set(y); rh = len(A & B) / len(A | B); q = sorted(A & B)
    if len(q) < 2 or len(q) < 3 and rh < .99: r = .5 * rh
    else:
        sg = lambda v: (v > .1) - (v < -.1); mv = [(x[j] - x[i], (y[j] - y[i]) * (-1 if flip else 1)) for i, j in zip(q, q[1:])]
        mv = [d for d in mv if abs(d[0]) > .1 or abs(d[1]) > .1]                    # 同音反复不算走向
        ct = sum(sg(u) == sg(v) and abs(u - v) <= 2.01 for u, v in mv) / len(mv) if mv else 1
        r = .5 * rh + .5 * ct if ct >= .4 or len(mv) < 3 else .5 * min(rh, .9)      # 只有节奏一样、走向不同，不算同一材料
    if min(len(x), len(y)) >= 5 and not flip:                 # 换了节奏的同一串音
        p, s = ([round(v - z[k0]) for v in z.values()] for z in (x, y) for k0 in [min(z)])
        e = difflib.SequenceMatcher(None, p, s, False).ratio()
        if e >= .8: r = max(r, e * .9)
    return r


def sim(w, a, b, n, la=None, lb=None): return alike(feat(w, la or lead(w, a, a + n), a, n), feat(w, lb or lead(w, b, b + n), b, n))


def sim_any(w, a, b, n):
    """主题可能换到别的声部再现：各轨两两取最大"""
    s = sim(w, a, b, n)
    if s >= SIM: return s
    src = lead(w, a, a + n); return max([s] + [sim(w, a, b, n, src, l) for l in w.lines if not l.drums])


def same(w, a, b, n):
    """逐音相同（可整体移调），且低音与伴奏也相同"""
    la, lb = lead(w, a, a + n), lead(w, b, b + n); x, y = feat(w, la, a, n), feat(w, lb, b, n)
    if not x or list(x) != list(y) or len({round(q - p) for p, q in zip(x.values(), y.values())}) != 1: return False
    return all(feat(w, l, a, n) == feat(w, l, b, n) for l in w.lines if l is not la and l is not lb)


def dens(w, a, b): return len(mel(w, a, b)) / max((T(w, b) - T(w, a)), 1e-6)
def height(w, a, b): m = mel(w, a, b); return sum(n.midi * n.dur for n in m) / sum(n.dur for n in m) if m else 0


# ───────── 和声与终止 ─────────
@dataclass
class H:
    a: float; b: float; root: int; bass: int; iv: frozenset; name: str
    def __str__(s): return s.name


SHAPES = [(0, 4, 7), (0, 3, 7), (0, 4, 7, 10), (0, 3, 6), (0, 3, 6, 9), (0, 3, 6, 10), (0, 3, 7, 10), (0, 4, 7, 11), (0, 4), (0, 3), (0, 7), (0,)]


def harm(w):
    """和弦序列（相同的并成一个）；有低音轨时以实际低音为准。没写和弦的对位曲从各声部推出"""
    c = memo(w)
    if 'harm' in c: return c['harm']
    out = []
    if w.chords:
        bl = [l for l in w.lines if l.role == 'bass' and not l.drums and l.notes]
        for a, b, ch in w.chords:
            if ch is None or ch.root_pc is None: continue
            root = int(round(ch.root_pc)) % 12; bass = int(round(ch.bass())) % 12
            ns = [n for l in bl for n in l.notes[max(0, bisect.bisect_right(l._b, a + 1e-6) - 1):bisect.bisect_left(l._b, b - 1e-6)] if n.end > a + 1e-6]
            if ns:
                hd = [n for n in ns if n.beat <= a + max(.5, (b - a) / 2) - 1e-6] or ns[:1]
                bass = bass if any(round(n.midi) % 12 == bass for n in hd) else root if any(round(n.midi) % 12 == root for n in hd) else round(min(hd, key=lambda n: n.midi).midi) % 12
            out.append(H(a, b, root, bass, frozenset(int(round(i)) % 12 for i in ch.intervals), ch.symbol or ch.roman or pcn(root)))
    else:
        ls = [l for l in w.lines if not l.drums and l.notes]
        if len(ls) >= 2:
            cnt = 0
            for i in range(nb(w)):
                for bt in w.meters[i].beats:
                    t = T(w, i) + bt; e = t + (w.meters[i].bar / max(len(w.meters[i].beats), 1)); ns = []
                    for l in ls:
                        if l.poly: ns += [n for n in l.notes[max(0, bisect.bisect_right(l._b, t + 1e-6) - 8):bisect.bisect_right(l._b, t + 1e-6)] if n.end > t + 1e-6]
                        elif (n := l.at(t)): ns.append(n)
                    if not ns: continue
                    pcs = {round(n.midi) % 12 for n in ns}; lo = min(ns, key=lambda n: n.midi); bp = round(lo.midi) % 12
                    if out and len(ns) < cnt and pcs <= {(out[-1].root + x) % 12 for x in out[-1].iv}: out[-1].b = e; continue      # 有的声部先停，和弦没有变
                    cnt = len(ns)
                    fit = [(len(sh) - len(pcs), r != bp, k, r, sh) for k, sh in enumerate(SHAPES) for r in pcs if pcs <= {(r + x) % 12 for x in sh} and (len(sh) < 3 or (r + sh[1]) % 12 in pcs)]
                    if fit: _, _, _, r, sh = min(fit); out.append(H(t, e, r, bp, frozenset(sh), pcn(r) + {(0, 3, 7): 'm', (0, 3): 'm', (0, 4, 7, 10): '7', (0, 3, 6): 'dim'}.get(sh, '')))
    m = []
    for h in out:
        if m and (m[-1].root, m[-1].bass, m[-1].iv) == (h.root, h.bass, h.iv) and h.a - m[-1].b < 1e-3: m[-1] = H(m[-1].a, h.b, *[getattr(h, k) for k in ('root', 'bass', 'iv', 'name')])
        else: m.append(h)
    c['harm'] = m; c['harm_a'] = [h.a for h in m]; return m


def chs(w, a, b):
    """[a,b) 小节里的和弦"""
    h = harm(w); lo, hi = T(w, a), T(w, b); A = memo(w)['harm_a']
    return [x for x in h[max(0, bisect.bisect_right(A, lo + 1e-6) - 1):bisect.bisect_left(A, hi - 1e-6)] if x.b > lo + 1e-6]


BY_LAST = ('chinese', 'modal', 'japanese', 'raga', 'maqam')          # 句末音就是落音的语汇


@dataclass
class Cad:
    kind: str = 'none'; also: tuple = (); L: H = None; P: H = None; note: object = None; beat: float = 0.0
    def __str__(s):
        if s.L is None: return "这里没有和弦可判"
        k = {'none': '不成终止', 'V7': '停在属七或转位的属上', 'open': '不收束'}.get(s.kind, s.kind)
        return f"{k}：{(str(s.P) + '→') if s.P else ''}{s.L}" + (f"，旋律落 {nm(s.note)}" if s.note else "")


def landing(w, a, b, beat):
    """收束和弦上旋律真正停住的那个音：其时段内最长的，倚音、留音、下句弱起因此不算；一串等长的音看头两个（到达音，或倚音与它的解决）"""
    hi = T(w, b); l = (None if '_only' in w.__dict__ else hid.singing(w, beat, hi)) or lead(w, a, b)                       # 几条旋律同时在唱，看最高的那条落在哪
    if not l: return []
    ns = [n for n in inside(l, T(w, a), hi) if n.end > beat + 1e-6]
    if not ns: ns = inside(l, T(w, a), hi)[-1:]
    if not ns: return []
    d = lambda n: min(n.end, hi) - max(n.beat, beat); m = max(map(d, ns)); x = [n for n in ns if d(n) >= m - 1e-3]; return x[:2] if len(x) > 2 else x


def rests(w, a, b, beat):
    """句子落在哪个音上，可以有不止一个答案：中国与民歌以句末音定落音，末小节里更长的那个音也算"""
    x = landing(w, a, b, beat)
    if w.idiom in BY_LAST and x and (z := inside(x[0].line, beat, T(w, b))) and z[-1] not in x: x = x + [z[-1]]
    return x


def judge(w, L, P, notes, t):
    """→ (终止名, 也说得通的名)。和弦一侧的判法以 harmony_id.cadence_at 为准；这里只补它不看的两样：旋律真正停住的音、低音轨实际奏的音。
    没写和弦的曲子与它不认的和弦（挂四的属等）走下面的一般判法。loose：流行、爵士等语汇里属和弦带七音、挂四、三全音代理都算属"""
    loose = w.idiom not in ('classical', 'counterpoint'); d = [round(n.midi - t) % 12 for n in notes]
    r = (L.root - t) % 12; pr = (P.root - t) % 12 if P else None
    c = hid.cadence_at(w, L.a + 1e-3, _NS(tonic_pc=t, scale=_NS(minorish=bool(P and 3 in P.iv)))) if w.chords else None
    if c is not None and P is not None:
        root = P.bass == P.root and c.pre.pos == 1; home_ = L.bass == L.root and c.goal.pos == 1
        if c.kind in ('PAC', 'IAC'): return ('PAC', ()) if root and home_ and (c.pre.root - t) % 12 in (7, 1) and 0 in (d or [c.top]) else ('IAC', () if L.bass == L.root else ('EC', 'DC'))
        if c.kind == 'EC': return 'EC', ('IAC', 'DC')
        if c.kind in ('HC', 'PHC'): return ('HC' if home_ and (loose or c.strict) else 'V7'), ('open',)
        if c.kind == 'DC': return ('DC', ('EC', 'open')) if root else ('none', ('DC', 'EC', 'open'))
        if c.kind == 'PC': return 'PC', ()
        if c.kind == 'MC': return 'none', ('PC', 'IAC') if loose and pr == 7 else ('PC',) if w.idiom != 'classical' else ()
    dom = P and (pr == 7 and (4 in P.iv or loose and (5 in P.iv or 2 in P.iv) and 3 not in P.iv) or pr == 11 and 6 in P.iv or loose and pr == 1 and {4, 10} <= P.iv)
    if r == 0 and (L.iv & {3, 4} or len(L.iv) <= 2 or loose):
        if dom:
            full = pr in (7, 1) and P.bass == P.root and L.bass == L.root
            clv = w.idiom == 'counterpoint' and L.bass == L.root and d and d[-1] == 0          # 二声部 6–8、3–1 会合
            if full and 0 in d or clv: return 'PAC', ()
            return 'IAC', () if L.bass == L.root else ('EC', 'DC')
        if P and pr == 5: return 'PC', ()
        return 'none', ('PC', 'IAC') if loose and pr == 7 else ('PC',) if P and pr in (2, 8, 10) and w.idiom != 'classical' else ()     # 小属、bVII、ii 进主：调式与流行里也算收
    if r == 7 and (4 in L.iv or loose and 3 not in L.iv or len(L.iv) <= 2):
        ok = L.bass == L.root and (loose or 10 not in L.iv); return ('HC' if ok else 'V7'), ('open',)
    if r == 7 and loose and L.bass == L.root: return 'none', ('open', 'HC')                    # 小属上的停顿
    if dom and P.bass == P.root: return 'DC', ('EC', 'open')
    return 'none', ('open',)


def cadence(w, a, b, t=None, elide=False):
    """[a,b) 小节末尾的终止。末小节里若另有引向下句的短和弦，以小节头上的为准"""
    k = ('cad', a, b, t, elide, w.__dict__.get('_only', ('',))[0]); c = memo(w)
    if k in c: return c[k]
    hs = chs(w, a, b); t = tonic(w, b - 1) if t is None else t; best = Cad()
    if hs:
        last = T(w, b - 1); cand = [len(hs) - 1]
        i = next((i for i, h in enumerate(hs) if h.a <= last + 1e-6 < h.b), None)
        if elide: cand = [i] if i is not None else cand
        elif i is not None and i not in cand and b < nb(w): cand.append(i)          # 全曲最后一小节没有“下句”，停在哪儿就是哪儿
        res = []
        for i in cand:
            while i and hs[i - 1].root == hs[i].root and hs[i - 1].bass == hs[i].bass: i -= 1          # V – V7、I – Iadd6 算同一次到达
            L = hs[i]; P = hs[i - 1] if i else None
            if P and P.root == L.root: P = next((h for h in reversed(hs[:i]) if h.root != L.root), P)
            nt = [n for n in [lead(w, a, b).at(last)] if n] if elide and lead(w, a, b) and not lead(w, a, b).poly else landing(w, a, b, L.a)
            kd, al = judge(w, L, P, nt, t); res.append(Cad(kd, al, L, P, nt[-1] if nt else None, L.a))
        best = max(res, key=lambda x: STRONG.get(x.kind, 0)) if len(res) > 1 and STRONG.get(res[0].kind, 0) < 2 else res[0]
        best.also = tuple(best.also) + tuple(x.kind for x in res if x is not best and x.kind != 'none')
    elif len(w.lines) and (nt := landing(w, a, b, T(w, b - 1))): best = Cad(note=nt[-1])
    c[k] = best; return best


# ───────── 句表 plan ─────────
PH = re.compile(r"([a-z])('*)(\d+)(?:\+(\d+))?(?::([A-Za-z]+|[1-7])(?:@([^\s^]+))?)?(\^?)")


@dataclass
class Phrase:
    let: str; pr: int; n: int; ext: int; cad: str | None; to: str | None; el: bool; a: int = 0; b: int = 0; ra: int = 0; rb: int = 0
    src: str = ''; last: bool = False; first: bool = False; line: str = ''
    def __str__(s): return s.src


def parse_plan(text):
    """→ ([Phrase], [错])"""
    out, err = [], []
    for x in str(text).split():
        m = PH.fullmatch(x)
        if not m: err.append(f"“{x}”认不出，一句写成 a4:HC、a'4+2:PAC@V、b4:none^ 这样"); continue
        c = m[5]
        if c and not c.isdigit():
            k = next((k for k in CADS if k.lower() == c.lower()), None)
            if not k: err.append(f"“{x}”的终止只有 {' '.join(CADS)} 或落音 1–7"); continue
            c = k
        out.append(Phrase(m[1], len(m[2]), int(m[3]), int(m[4] or 0), c, m[6], bool(m[7]), src=x))
    return out, err


def chk_plan(v):
    """s.claim 当场核对句表的写法"""
    ps, err = parse_plan(v)
    if err or not ps: raise YueError("主张 plan：" + ('；'.join(err) if err else "句表是空的，写成 a4:HC a'4:PAC"))
    for p in ps:
        if p.to and not re.fullmatch(r"[b#]*(?:VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)|[A-Ga-g][#b]*m?", p.to): raise YueError(f"主张 plan：{p} 的调“{p.to}”认不出，写级数（V、vi、bIII）或音名（G）")


def chk_shape(v):
    """s.claim 当场核对曲式写法里不依赖段名的部分：曲式名、功能名、end"""
    ws = str(v).split()
    if not ws: raise YueError("主张 shape 是空的，写成 ternary A=a B=b end=PAC")
    if '=' in ws[0] or ws[0] not in TYPES:
        m = difflib.get_close_matches(ws[0], TYPES, 1, .4)
        raise YueError(f"主张 shape：第一个词要是曲式名，没有“{ws[0]}”" + (f"，是不是 {m[0]}" if m and '=' not in ws[0] else f"；可用 {' '.join(TYPES)}"))
    for x in ws[1:]:
        k, eq, z = x.partition('=')
        if eq and not z: raise YueError(f"主张 shape：“{x}”等号后面是空的")
        if not eq or k == 'top': continue
        if k == 'end':
            if z.upper() not in ('PAC', 'IAC', 'HC', 'PC') and z not in ('open', 'loop', 'fade', 'cold') and not re.fullmatch(r"@[b#]*[A-Za-z]+[#b]?|[1-7]", z): raise YueError(f"主张 shape：end={z} 认不出，只有 PAC IAC HC PC open loop fade cold、@调，或末音落在第几级 1–7")
        elif not func(k):
            m = difflib.get_close_matches(k.upper(), [*FUNCS, *ALIAS], 1, .5); raise YueError(f"主张 shape：没有叫“{k}”的功能" + (f"，是不是 {m[0]}" if m else f"；可用 {' '.join(FUNCS)}"))


class Tx(str):
    """主张的原文，带着它指明的线"""
    line = ''


def _tx(kind, a, k): p = CLAIMS[kind].bind(a, k); t = Tx(p['text']); t.line = p.get('line') or ''; return t


def claims_of(w, kind): return [(wh, _tx(kind, a, k)) for kd, wh, a, k in (w.song.claims if w.song is not None and hasattr(w.song, 'claims') else []) if kd == kind]


def spans(w, kind):
    """{(起小节, 止小节): 原文}：带 ' 的段继承原段的，自己写了的优先"""
    out, rk = {}, {}
    for wh, tx in claims_of(w, kind):
        for wd in wh.split():
            for a, b, r, _ in ([(0, nb(w), 0, None)] if wd == '*' else w.song._bars_where(wd)):
                if r >= rk.get((a, b), -1): out[a, b], rk[a, b] = tx, r
    return out


def place(ps, a, b):
    i = a
    for k, p in enumerate(ps):
        p.a = i; p.b = i + p.n + p.ext; p.ra, p.rb = a, b; i = p.b - p.el; p.first, p.last = k == 0, k == len(ps) - 1
    return i


def phrases(w):
    """所有声明过的乐句，按先后"""
    c = memo(w)
    if 'phr' not in c:
        out = []
        for (a, b), tx in sorted(spans(w, 'plan').items()):
            ps, _ = parse_plan(tx); place(ps, a, b)
            for p in ps: p.line = tx.line
            out += [p for p in ps if p.b <= nb(w)]
        c['phr'] = out
    return c['phr']


def goal(w, p):
    """句子终止所在的主音"""
    if not p.to: return tonic(w, p.b - 1)
    from ..theory import parse_chord
    try: return int(round(parse_chord(p.to, w.keys[p.ra]).root_pc)) % 12
    except Exception: return None


def cad(w, p):
    g = goal(w, p)
    with only(w, p.line): return cadence(w, p.a, p.b, g, p.el)


def pairs(w):
    """相邻的 a…a' 两句"""
    p = phrases(w); return [(x, y) for x, y in zip(p, p[1:]) if x.ra == y.ra and x.let == y.let and not x.pr and y.pr and min(x.n, y.n) >= 3 and x.cad and y.cad]


def sentences(w):
    """x x' y（y 至少两倍长）= 乐句体"""
    p = phrases(w); return [(x, y, z) for x, y, z in zip(p, p[1:], p[2:]) if x.ra == z.ra and x.let == y.let and x.n == y.n and z.let != x.let and z.n >= 2 * x.n]


# ───────── 曲式 shape ─────────
@dataclass
class Part:
    fn: str; a: int; b: int; name: str; ret: bool = False
    @property
    def bars(s): return s.b - s.a


@dataclass
class Shape:
    type: str = ''; parts: list = field(default_factory=list); top: str = ''; end: str = ''; err: list = field(default_factory=list); text: str = ''
    def of(s, *f, ret=None): return [p for p in s.parts if p.fn in f and (ret is None or p.ret == ret)]
    def body(s): return [p for p in s.parts if p.fn not in FRAME]


def func(x):
    x = x.rstrip("'").rstrip('0123456789_'); u = x.upper(); u = ALIAS.get(u, u)
    return u if u in FUNCS and (len(x) > 2 or x == u) else ''


def shape(w):
    c = memo(w)
    if 'shape' in c: return c['shape']
    tx = next((t for _, t in claims_of(w, 'shape')), ''); s = Shape(text=tx); used = {}
    for i, x in enumerate(tx.split()):
        k, eq, v = x.partition('=')
        if i == 0:
            if eq: s.err.append(f"第一个词要是曲式名（{' '.join(TYPES)}），收到“{x}”")
            elif x not in TYPES: m = difflib.get_close_matches(x, TYPES, 1, .4); s.err.append(f"没有叫“{x}”的曲式" + (f"，是不是 {m[0]}" if m else f"；可用 {' '.join(TYPES)}"))
            else: s.type = x
            if not eq: continue
        if k == 'top': s.top = v; continue
        if k == 'end': s.end = v; continue
        f = func(k); labs = [q.label for q in w.song.secs]
        if not eq and (k in labs or f and any(func(q) == f for q in labs)):                          # 只写段名：按名字认功能，认不出就是普通段
            if k not in labs or not f: continue
        if not f: s.err.append(f"没有叫“{k}”的功能，可用 {' '.join(FUNCS)}"); continue
        for pos in (v or k).split(','):
            try: hit = w.song._bars_where(pos)
            except Exception as e: s.err.append(f"“{x}”：{e}"); continue
            for a, b, r, sec in hit:
                if r > 0 and r >= used.get((a, b), (0,))[0]: used[a, b] = (r, Part(f, a, b, pos if ':' in pos else sec.label, "'" in k or "'" in sec.label))
    parts = [p for _, p in used.values()]
    for lab, lo, hi, _ in w.sections:
        a, b = w.bar_of(lo), w.bar_of(hi - 1e-3) + 1
        if not any(p.a < b and a < p.b for p in parts): parts.append(Part(func(lab), a, b, lab, "'" in lab))
    s.parts = sorted(parts, key=lambda p: p.a); seen = {}
    for i, p in enumerate(s.parts):                          # 隔着别的功能再出现 = 再现
        if p.fn in seen and any(q.fn not in (p.fn, *FRAME) for q in s.parts[seen[p.fn] + 1:i]): p.ret = True
        seen[p.fn] = i
    d = [i for i, p in enumerate(s.parts) if p.fn == 'DEV']
    if d and s.type in ('sonata', 'sonatarondo'):
        for i, p in enumerate(s.parts): p.ret = i > d[-1] and p.fn != 'DEV'
    c['shape'] = s; return s


def home(w):
    """全曲主调的主音：引子不算"""
    b = shape(w).body(); return tonic(w, b[0].a if b else 0)


def rel(w, i): return (tonic(w, i) - home(w)) % 12
def lastroot(w, a, b): c = chs(w, a, b); return c[-1] if c else None
def after(w, h):
    """和弦根音相对主调的度数"""
    return (h.root - home(w)) % 12


def contrast(w, x, y):
    """两段有几处不同：调、旋律、疏密、音区、和声"""
    n = min(x.bars, y.bars, 4); k = tonic(w, x.a) != tonic(w, y.a) or minor(w, x.a) != minor(w, y.a)
    k += min(sim(w, x.a, y.a, n), sim(w, x.a, y.a, min(2, n))) < .55; k += abs(math.log2((dens(w, x.a, x.b) + .05) / (dens(w, y.a, y.b) + .05))) >= .45
    k += abs(height(w, x.a, x.b) - height(w, y.a, y.b)) >= 4
    seq = lambda p: [(h.root - tonic(w, p.a)) % 12 for h in chs(w, p.a, p.a + n)]; k += seq(x) != seq(y)
    act = lambda p: {l.name for l in w.lines if inside(l, T(w, p.a), T(w, p.b))}; k += len(act(x) ^ act(y)) >= 2; return k


# ───────── 主张 ─────────
PER = "3 5 3 1 | 4 6 4 - | 3 5 4 3 | 2 - - . | 3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - - ."; CHP = "I | IV | I | V | I | IV | V7 | I"
T4 = "3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - - ."; C4 = "I | IV | V7 | I"; S4 = "5 - 3 - | 6 - 4 - | [4 3] 2 7, 2 | 1 - - ."
BM = "5 4 [3 2] 7, | 3 - 1 - | 2 #4 6 #4 | 5 - - ."; CBM = "V | I | V/V | V"; HALF = "3 5 3 1 | 4 6 4 - | 3 5 4 3 | 2 - - ."; CHALF = "I | IV | I | V"
SEN = "1 3 5 3 | 1 - 3 . | 2 4 5 4 | 2 - 4 . | [3 4] 5 [4 5] 6 | [2 3] 4 [3 4] 5 | 4 3 2 7, | 1 - - ."; CSEN = "I | I | V7 | V7 | I IV | V7 I | ii V7 | I"
TR = "[1 2] [3 1] 3 6 | [2 3] [4 2] 4 6 | [6 5] [#4 3] 2 #4 | 5 - . ."; CTR = "vi | ii | V/V | V"
DV = "[3 5] [3 1] 3 6 | [4 6] [4 2] 2 4 | [6 5] [6 4] 1 4 | 2 - 5 ."; CDV = "vi | ii | IV | V"
ex = lambda ch, le, *cl, **k: dict(chords=ch, lead=le, claims=[(c[0], 'A' if c[0] == 'plan' else '*', c[1]) for c in cl], **k)
bars = lambda *x: ' | '.join(x)
TUNES = [   # 公认的曲调，都不许冤枉：欢乐颂、小星星、绿袖子、铃儿响叮当、友谊地久天长、莫扎特 K.331 主题
    dict(key='D', chords="I | V | I | V | I | V | I | V I | V | V I | V I | V | I | V | I | V I", lead="3 3 4 5 | 5 4 3 2 | 1 1 2 3 | 3@3 2 2@4 | 3 3 4 5 | 5 4 3 2 | 1 1 2 3 | 2@3 1 1@4 | 2 2 3 1 | 2 [3 4] 3 1 | 2 [3 4] 3 2 | 1 2 5, - | 3 3 4 5 | 5 4 3 2 | 1 1 2 3 | 2@3 1 1@4", claims=[('plan', 'A', "a4:HC a'4:PAC b4:HC a'4:PAC"), ('shape', '*', "rounded A=A:1-8 B=A:9-12 A'=A:13-16 end=PAC")]),
    dict(chords="I | IV I | IV I | V I | I IV | I V | I IV | I V | I | IV I | IV I | V I", lead="1 1 5 5 | 6 6 5 - | 4 4 3 3 | 2 2 1 - | 5 5 4 4 | 3 3 2 - | 5 5 4 4 | 3 3 2 - | 1 1 5 5 | 6 6 5 - | 4 4 3 3 | 2 2 1 -", claims=[('plan', 'A', "a2 b2:PAC c2:HC c2:HC a2 b2:PAC"), ('shape', '*', "rounded A=A:1-4 B=A:5-8 A'=A:9-12 end=PAC")]),
    dict(key='A minor', meter='6/8', chords="i | bVII | i | V | i | bVII | i V | i", lead="3@2 4 5@1.5 6@0.5 5 | 4@2 2 7,@1.5 1@0.5 2 | 3@2 1 1@1.5 #7,@0.5 1 | 2@2 #7, 5,@2 1 | 3@2 4 5@1.5 6@0.5 5 | 4@2 2 7,@1.5 1@0.5 2 | 3@1.5 2@0.5 1 #7,@1.5 #6,@0.5 #7, | 1@3 1@2 .", claims=[('plan', 'A', "a4:HC a'4:PAC")]),
    dict(key='G', chords="I | I | I | I | IV | I | V/V | V | I | I | I | I | IV | I | V7 | I", lead="3 3 3 - | 3 3 3 - | 3 5 1@1.5 2@0.5 | 3 - - - | 4 4 4@1.5 4@0.5 | 4 3 3 [3 3] | 3 2 2 3 | 2 - 5 - | 3 3 3 - | 3 3 3 - | 3 5 1@1.5 2@0.5 | 3 - - - | 4 4 4@1.5 4@0.5 | 4 3 3 [3 3] | 5 5 4 2 | 1 - - .", claims=[('plan', 'A', "a8:HC a'8:PAC"), ('shape', '*', 'one A end=PAC')]),
    dict(key='F', chords="I | V | I | IV | I | V | IV V | I", lead="1@3 1 1@2 3@2 | 2@3 1 2@2 3@2 | 1@3 1 3@2 5@2 | 6@6 6@2 | 5@3 3 3@2 1@2 | 2@3 1 2@2 3@2 | 1@3 6, 6,@2 5,@2 | 1@6 .@2", claims=[('plan', 'A', "a4:open b4:PAC")]),
    dict(key='A', meter='6/8', chords="I | V7/3 | vi V | I V | I | V7/3 | vi ii/3 | V I", lead="3@3 4@1 3@2 5@4 5@2 | 2@3 3@1 2@2 4@4 4@2 | 1@4 1@2 2@4 2@2 | 3@4 5@1 4@1 3@2 2@4 | 3@3 4@1 3@2 5@4 5@2 | 2@3 3@1 2@2 4@4 4@2 | 1@4 2@2 3@4 4@2 | 3@4 2@2 1@6", claims=[('plan', 'A', "a4:HC a'4:PAC")])]


@claim('plan', "句表：a4:HC a'4:PAC。核对句长之和、每句的终止或落音、同字母的开头是否真的相同",
       text=(REQ, chk_plan, "句 = 字母+小节数[+扩充][:终止[@调]][^叠接]，如 a4:HC a'4+2:PAC"),
       line=('', None, "旋律看哪条线：轨名；几条轮流唱的用 + 连起来，如 oud+qanun。空 = 旋律角色里这时唱得最多的那条"),
       bad=[ex("I | IV | I | V | I | IV | V7 | vi", PER, ('plan', "a4:HC a'4:PAC")), ex(CHP, PER, ('plan', "a4:HC a'5:PAC")), ex(CHP, PER, ('plan', "a4:IAC a'4:PAC")),
            ex("I | IV | I | V7 | I | IV | V7 | I", PER, ('plan', "a4:HC a'4:PAC")), ex(CHP, PER, ('plan', "a4:5 a'4:1"), idiom='chinese'),
            ex("I | IV | I | V | V | I | V7 | I", bars(HALF, "[7, 2] [5 4] [2 4] 7,", "1 . [1 3] 5", "2 4 2 7, | 1 - - ."), ('plan', "a4:HC a'4:PAC"))],
       good=[ex(CHP, PER, ('plan', "a4:HC a'4:PAC")), dict(key='D 羽', idiom='chinese', s="5 [- 1'] - [7 1'] | 3' - [1' 7] 5", claims=[('plan', 'A', 'a2:5')]), ex(CSEN, SEN, ('plan', "a2 a'2 b4:PAC")), ex(CHP, PER, ('plan', "a4:2 a'4:1"), idiom='chinese'),
             ex("I | IV | I | V | I | IV | V/V | V", bars(HALF, "3 5 3 1 | 4 6 4 - | 6 #4 2 #4 | 5 - - ."), ('plan', "a4:HC a'4:PAC@V")),
             ex("I | IV | V7 | I | IV | V7 | I", bars("3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 3 5 3 | 4 6 4 - | 2 4 2 7, | 1 - - ."), ('plan', "a4:PAC^ b4:PAC")), *TUNES], ear="停住")
def _(w, lo, hi, p):
    a, b = w.bar_of(lo), w.bar_of(hi - 1e-3) + 1
    if spans(w, 'plan').get((a, b), p['text']) != p['text']: return             # 带 ' 的段另有自己的句表
    with only(w, p['line']): yield from list(_plan(w, lo, a, b, p))


def _plan(w, lo, a, b, p):
    ps, err = parse_plan(p['text'])
    for e in err: yield Hit(lo, (), e)
    if err or not ps: return
    end = place(ps, a, b)
    if ps[-1].el and b < nb(w): end += 1                                        # 末句叠接到下一段：那一小节归下一段
    if end != b: yield Hit(lo, (), f"句长加起来是 {end - a} 小节，这一段有 {b - a} 小节" + ("（^ 叠接的小节只算一次）" if any(q.el for q in ps) else '')); return
    for q in ps:
        if q.b > nb(w): continue
        if q.to and goal(w, q) is None: yield Hit(lo, (), f"{q} 的调“{q.to}”认不出，写级数（V、vi、bIII）或音名（G）"); continue
        g = goal(w, q); c = cad(w, q); bt = T(w, q.b - 1); ln = tuple(x for x in [lead(w, q.a, q.b)] if x)
        if q.cad and q.cad.isdigit():
            nt = rests(w, q.a, q.b, T(w, q.b - 1)); want = w.keys[q.b - 1].pitch(int(q.cad)) if not q.to else None
            tn = next((n for n in nt if want is not None and abs((n.midi - want + 6) % 12 - 6) < .6), None)
            if nt and tn is None: yield Hit(nt[-1].beat, ln, f"句 {q} 声明落在 {q.cad}，实际停在 {nm(nt[-1])}（{deg(nt[-1].midi, g)}）")
        elif q.cad == 'open':
            if c.kind in ('PAC', 'IAC') and 'open' not in c.also: yield Hit(bt, ln, f"句 {q} 声明不收束，实际是 {c}")
        elif q.cad and q.cad != 'none' and q.cad != c.kind and q.cad not in c.also:
            tip = {'HC': '半终止要停在原位三和弦 V，七音留到下一句前再加' if c.kind == 'V7' else '末和弦改成原位 V', 'PAC': '低音走 5→1，旋律落 1', 'IAC': '原位或转位的 V 进到 I',
                   'DC': '原位 V 之后接 vi、bVI 等', 'EC': '原位 V 之后接 I/3 或让目标落空', 'PC': 'IV 进到 I'}[q.cad]
            yield Hit(bt, ln, f"句 {q}（{at_bar(w, q.a)}起）声明 {q.cad}，实得 {c}。{tip}；本意如此就改声明")
    for i, q in enumerate(ps):
        for r in ps[:i]:
            n = min(2, q.n, r.n)
            if q.let == r.let:
                if (s := sim_any(w, r.a, q.a, n)) < (.55 if q.n <= 2 else SIM): yield Hit(T(w, q.a), (), f"{q} 与 {r} 同字母，但开头 {n} 小节并不相像（相似 {s:.2f}）：搬回 {r} 的开头，或换一个字母")
                break
            if q.n == r.n and q.n >= 2 and same(w, r.a, q.a, q.n): yield Hit(T(w, q.a), (), f"{q} 声称是新材料，实际与 {r} 逐音相同：写成 {r.let}{q.n}"); break


def _order(s):
    """曲式名对各部分次序、次数的要求 → [错]"""
    b = [p for p in s.body() if p.fn]; k = []
    for p in b:
        if not k or k[-1] != p.fn: k.append(p.fn)
    j = ' '.join(k); t = s.type; n = lambda f: k.count(f); E = []
    un = [p.name for p in s.body() if not p.fn]
    need = lambda ok, m: None if ok else E.append(m + (f"；没有标功能的段：{'、'.join(dict.fromkeys(un))}" if un else ''))
    if t == 'one': need(len({p.name.rstrip("'") for p in s.body()}) <= 1, "一部曲式只有一个部分")
    elif t == 'binary': need(j == 'A B', f"二部曲式要 A、B 两部分，A 不再回来（回来就是 rounded 或 ternary），现在是 {j or '空'}")
    elif t in ('rounded', 'ternary'): need(j == 'A B A', f"{TYPES[t]}要 A B A，现在是 {j or '空'}")
    elif t == 'ternary5': need(j == 'A B A B A', f"三五部要 A B A B A，现在是 {j or '空'}")
    elif t == 'abc': need(len(k) == 3 and len(set(k)) == 3, f"无再现三部要三个不同的部分，现在是 {j or '空'}")
    elif t == 'compound': need(re.fullmatch('A (TRIO|B|E) A', j), f"复三部要 A TRIO A，现在是 {j or '空'}")
    elif t == 'rondo':
        need(n('R') >= 3, f"回旋曲式的叠部 R 至少三次，现在 {n('R')} 次（ABA 只是三部曲式）"); need(k[:1] == ['R'] and n('E') >= 2, "回旋曲式从叠部开始，叠部之间夹插部 E")
    elif t == 'sonatarondo': need(re.fullmatch('R (TR )?S (C )?(RT )?R (DEV|E) (RT )?(R (TR )?)?S( C)?( RT)?( R)?', j) and (n('R') >= 3 or s.of('CODA')), f"回旋奏鸣要 R S R DEV R S R，现在是 {j or '空'}")
    elif t == 'sonata':
        i = [p for p in b if p.fn == 'DEV']; need(i, "奏鸣曲式要有展开部 DEV（没有就是 sonatina）")
        need(any(p.fn == 'P' and not p.ret for p in b) and any(p.fn == 'S' and not p.ret for p in b), "呈示部要有主部 P 和副部 S")
        need(not i or any(p.fn == 'S' and p.ret for p in b), "展开之后没有再现副部 S")
    elif t == 'sonatina': need(re.fullmatch('(P (TR )?S (C )?(RT )?){2}', j + ' ') and not n('DEV'), f"小奏鸣要 P S P S、没有展开部，现在是 {j or '空'}")
    elif t in ('variations', 'freevariations'): need(k[:1] and k[0] in ('T', 'THEME', 'A') and len(s.of('VAR')) >= 2, "变奏曲式要一个主题 T 和至少两个变奏 VAR")
    elif t == 'ritornello': need(n('R') >= 3 and n('E') >= 2, "利都奈罗曲式要 R 至少三次、中间夹插部 E")
    elif t == 'arch':
        x = [p.name.rstrip("'") for p in s.body()]; need(len(x) >= 5 and x == x[::-1], f"拱形要不少于五段且前后对称，现在是 {' '.join(x)}")
    elif t == 'aaba':
        x = [('A' if p.fn == 'A' else 'B' if p.fn in ('B', 'BRIDGE') else p.fn) for p in b]; L = [p.bars for p in b[:4]]
        need(x[:4] == list('AABA'), f"AABA 的次序不对，现在是 {' '.join(x)}"); need(x[:4] != list('AABA') or len(set(L[:3])) == 1 and 0 <= L[3] - L[0] <= 4, f"AABA 四段应等长（只有最后一个 A 可带几小节尾巴），现在是 {L}")
    elif t == 'song': need(len(s.of('CHORUS')) >= 2 and s.of('VERSE'), "主副歌结构要有主歌 verse 和至少两次副歌 chorus")
    return E


def pillars(w, a, b):
    """十二小节布鲁斯的三根柱子"""
    if (b - a) % 12: yield Hit(T(w, a), (), f"十二小节布鲁斯的段长要是 12 的倍数，现在 {b - a} 小节"); return
    for g in range(a, b, 12):
        t = tonic(w, g)
        for i, ok, want in ((1, (0, 4, 9), 'I（波普可用 iii、vi）'), (5, (5,), 'IV'), (9, (7, 2, 8, 1), 'V、ii、bVI 或 bII')):
            c = chs(w, g + i - 1, g + i)
            if c and (c[0].root - t) % 12 not in ok: yield Hit(T(w, g + i - 1), (), f"这一轮第 {i} 小节是 {c[0]}（{deg(c[0].root, t)} 级），应为 {want}")


def _cycles(w, s):
    """一轮一轮的从第几小节起、到第几小节止：主题（T）那里起，引子、尾声不算圈"""
    t = s.of('T', 'THEME', 'A') if s else []; return t[0].a if t else max((p.b for p in s.of('INTRO')), default=0) if s else 0, min((p.a for p in s.of('CODA', 'CODETTA', 'OUTRO')), default=nb(w)) if s else nb(w)


def ground(w, s=None):
    """固定低音：低音轨最先重复的周期，之后每一遍都要一样（可整体移调；最后一遍的末小节可改）"""
    lo, hi = _cycles(w, s)
    ls = [l for l in w.lines if l.role == 'bass' and not l.drums and l.notes]
    if not ls: yield Hit(None, (), "声明固定低音，却没有低音轨（role=\"bass\"）"); return
    l = ls[0]; st = max(lo, w.bar_of(l.notes[0].beat)); N_ = hi; iv = lambda x: [round(v - next(iter(x.values()))) for v in x.values()] if x else []
    f = lambda i, k: feat(w, l, st + i, k); K = [k for k in (1, 2, 3, 4, 5, 6, 8, 12, 16) if st + 2 * k <= N_ and len(f(0, k)) > 1]
    n = next((k for k in K if f(0, k) == f(k, k)), None) or next((k for k in K if len(f(0, k)) > 3 and iv(f(0, k)) == iv(f(k, k))), None)
    if not n: yield Hit(l.notes[0].beat, (l,), "低音没有出现重复的周期"); return
    x = feat(w, l, st, n); r = 0
    for i in range(st + n, N_ - n + 1, n):
        y = feat(w, l, i, n)
        if iv(y) == iv(x) or i + 2 * n > N_ and len(set(iv(x)[:-2]) - set(iv(y))) == 0: r += 1; continue
        j = next((j for j in range(n) if iv(feat(w, l, st, n))[:1] and list(feat(w, l, st + j, 1).values()) != list(feat(w, l, i + j, 1).values())), 0)
        yield Hit(T(w, i + j), (l,), f"固定低音每 {n} 小节一轮，这一轮的第 {j + 1} 小节变了：应为 {' '.join(pcn(v) for v in feat(w, l, st + j, 1).values())}，写成 {' '.join(pcn(v) for v in feat(w, l, i + j, 1).values())}")


SH = lambda ch, le, form, sh, **k: dict(chords=ch, lead=le, form=form, claims=[('shape', '*', sh)], **k)


@claim('shape', "全曲曲式：曲式名 + 功能=位置 + top= + end=。核对各部分的次序与次数、骨架、最高点、结尾方式",
       text=(REQ, chk_shape, "如 ternary A=a B=b top=b:3 end=PAC；end=1 是末音落在主音（第 1 级）"),
       line=('', None, "旋律看哪条线：轨名；几条轮流唱的用 + 连起来，如 oud+qanun。空 = 旋律角色里这时唱得最多的那条"),
       bad=[SH(bars(C4, C4, C4), bars(T4, S4, T4), 'X:12', "rondo R=X:1-4 E=X:5-8 R'=X:9-12"), SH(CHP, PER, 'A:8', "one A top=A:4"), SH("I | IV | I | V | I | IV | V7 | vi", PER, 'A:8', "one A end=PAC"),
            SH("I | V", "3 5 3 1 | 2 - - .", 'A:2 B:2 C:2 A:2 B:2', "arch"), SH(bars(C4, C4, "I | V7 | I"), bars(T4, S4, "3 5 3 1 | 2 4 2 7, | 1 - - ."), 'X:11', "variations T=X:1-4 VAR=X:5-8,X:9-11"),
            dict(chords=bars(*["I7 | IV7 | I7 | I7 | I7 | IV7 | I7 | I7 | V7 | IV7 | I7 | V7"]), lead="1 - - .", form='A:12', idiom='blues', claims=[('shape', '*', 'blues12 A')]),
            dict(key='C minor', chords="i | bVII | bVI | V", lead="1 - 3 - | 2 - 4 - | 1 - 3 - | 2 - - .", bass="1' - - - | 7 - - - | 6 - - - | 5 - - - | 1' - - - | 7 - - - | 6 - - - | 5 - - - | 1' - - - | 7 - - - | 4 - - - | 5 - - - | 1' - - - | 7 - - - | 6 - - - | 5 - - -", form='a:16', claims=[('shape', '*', 'ground')]),
            dict(key='C minor', chords="i | i | i | bVII | bVI | V | i | iv | v | V", lead="1 - 3 - | 2 - 1 - | 3 - 5 - | 4 - 2 - | 1 - 3 - | 2 - - . | 5 - 3 - | 4 - 2 - | 5 - 7 - | 2 - - .", form='X:10', claims=[('shape', '*', 'chaconne INTRO=X:1-2 T=X:3-6 VAR=X:7-10')]),
            dict(key='C gong', idiom='chinese', chords="I | vi | I | V | I | vi | V | I", lead="3 [3 5] 6 5 | 6 - - . | 3 [3 5] 6 1' | 2' - - . | 3 [3 5] 6 5 | 6 - - . | 5 [3 5] 3 2 | 3 - - .", claims=[('plan', 'A', "a2 a'2 c2 b2"), ('shape', '*', 'qczh A')])],
       good=[SH(bars(C4, CBM, C4), bars(T4, BM, T4), 'X:12', "ternary A=X:1-4 B=X:5-8 A'=X:9-12 end=PAC"), SH(CHP, PER, 'A:8', "one A top=A:6 end=PAC"), SH("I | V", "3 5 3 1 | 2 - - .", 'A:2 B:2 C:2 B:2 A:2', "arch"),
             dict(chords="I7 | IV7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | I7 | V7", lead="1 - - .", form='A:12', idiom='blues', claims=[('shape', '*', 'blues12 A')]),
             dict(key='C minor', chords="i | bVII | bVI | V", lead="1 - 3 - | 2 - 4 - | 1 - 3 - | 2 - - .", bass="1' - - - | 7 - - - | 6 - - - | 5 - - -", form='a:12', claims=[('shape', '*', 'ground')]),
             dict(key='C minor', chords="iv | V | i | bVII | bVI | V | i | bVII | bVI | V | iv | i", lead="1 - 3 - | 2 - 7, - | 3 - 5 - | 4 - 2 - | 1 - 3 - | 2 - - . | 5 - 3 - | 4 - 2 - | 3 - 1 - | 2 - - . | 4 - 3 - | 1 - - .", form='X:12', claims=[('shape', '*', 'chaconne INTRO=X:1-2 T=X:3-6 VAR=X:7-10 CODA=X:11-12')]),
             SH(bars(C4, C4, C4), bars(T4, S4, "[3 4] [5 4] [3 2] 1 | [4 5] 6 [4 3] 4 | [2 3] 4 [2 1] 7, | 1 - - ."), 'X:12', "variations T=X:1-4 VAR=X:5-8,X:9-12"),
             dict(key='C gong', idiom='chinese', chords="I | vi | I | V | IV | vi | V | I", lead="3 [3 5] 6 5 | 6 - - . | 3 [3 5] 6 1' | 2' - - . | 1' - [6 1'] 2' | 6 - - . | 5 [3 5] 3 2 | 1 - - .", claims=[('plan', 'A', "a2 a'2 c2 b2"), ('shape', '*', 'qczh A')])], ear="停住")
def _(w, lo, hi, p):
    with only(w, p['line']): yield from list(_shape(w, lo, hi, p))


def _shape(w, lo, hi, p):
    s = shape(w)
    if s.text != p['text']: yield Hit(None, (), f"全曲只能有一条 shape，已经写了“{s.text}”"); return
    for e in s.err: yield Hit(None, (), e)
    if s.err: return
    for e in _order(s): yield Hit(None, (), e)
    if s.type == 'variations' and (t := s.of('T', 'THEME', 'A')):
        t0 = t[0]; c0 = cadence(w, t0.a, t0.b)
        for v in s.of('VAR'):
            if v.bars % t0.bars: yield Hit(T(w, v.a), (), f"变奏 {v.name} 有 {v.bars} 小节，主题是 {t0.bars} 小节：骨架固定的变奏要等长（或声明 freevariations）")
            elif (c := cadence(w, v.b - t0.bars, v.b)).kind != c0.kind and not {c.kind, c0.kind} <= {'PAC', 'IAC'}: yield Hit(T(w, v.b - 1), (), f"主题以 {c0} 收，变奏 {v.name} 却是 {c}")
    if s.type == 'ground': yield from ground(w, s)
    if s.type == 'chaconne':
        a, z = _cycles(w, s); r = lambda i, k: [h.root for h in chs(w, i, i + k)]
        if not any(a + 2 * k <= z and r(a, k) == r(a + k, k) for k in (1, 2, 3, 4, 5, 6, 8)): yield Hit(T(w, a), (), "恰空要有反复的和弦骨架，现在头两轮就不一样")
    if s.type == 'blues12' and w.chords:
        for q in s.body(): yield from pillars(w, q.a, q.b)
    if s.type == 'strophic':
        b = s.body()
        for q in b[1:]:
            if sim_any(w, b[0].a, q.a, min(2, b[0].bars, q.bars)) < SIM: yield Hit(T(w, q.a), (), f"分节歌每节同一旋律，{q.name} 与 {b[0].name} 的开头不同")
    if s.type == 'qczh':
        q = phrases(w)
        if len(q) < 4 or len(q) % 4: yield Hit(None, (), "起承转合要用 plan 写出四句，如 a2 a'2 c2 b2")
        else:
            for a, _b, c, d in zip(*[iter(q)] * 4):
                if (x := sim(w, a.a, c.a, min(2, a.n, c.n))) > .8: yield Hit(T(w, c.a), (), f"第三句没有“转”：开头与第一句几乎一样（相似 {x:.2f}），换起音、节奏或和弦起点")
                nt = landing(w, d.a, d.b, T(w, d.b - 1)); t = tonic(w, d.b - 1)
                if nt and all(round(n.midi - t) % 12 for n in nt): yield Hit(nt[-1].beat, (nt[-1].line,), f"第四句没有“合”：停在 {nm(nt[-1])}（{deg(nt[-1].midi, t)}），应落主音 {pcn(t)}")
    if s.top:
        try: a, b, _, _ = w.song._bars_where(s.top)[0]
        except Exception as e: yield Hit(None, (), f"top={s.top}：{e}"); return
        b = max(b, a + 2) if ':' in s.top and '-' not in s.top else b; who = [lead(w, i, i + 1) for i in range(nb(w))]; sung = lambda l: l.role in ('voice', 'lead', 'melody') or '_only' in w.__dict__
        ld = [n for l in dict.fromkeys(l for l in who if l and sung(l)) for n in top(l)] + [n for i, l in enumerate(who) if l and not sung(l) for n in inside(l, T(w, i), T(w, i + 1))]      # 旋律整小节歇着时，才看那一小节里接过去的那条
        if ld:
            m = max(n.midi for n in ld); hx = [n for n in ld if T(w, a) - 1e-6 <= n.beat < T(w, min(b, nb(w)))]; f = min((n for n in ld if n.midi >= m - .01), key=lambda n: n.beat)
            if not hx or max(n.midi for n in hx) < m - .01: yield Hit(T(w, a), (f.line,), f"说好最高点在 {s.top}，这里最高只到 {nm(max(hx, key=lambda n: n.midi)) if hx else '没有音'}，全曲最高是 {nm(f)}（{at_bar(w, w.bar_of(f.beat))}）")
    if s.end:
        e = s.end.upper() if s.end.upper() in ('PAC', 'IAC', 'HC', 'PC') else s.end
        if e in ('PAC', 'IAC', 'HC', 'PC'):
            c = cadence(w, max(0, nb(w) - 8), nb(w))
            if c.L is not None and c.kind != e and e not in c.also: yield Hit(T(w, nb(w) - 1), (), f"声明以 {e} 结束，实得 {c}")
        elif e.startswith('@'):
            from ..theory import parse_chord
            try: g = int(round(parse_chord(e[1:], w.keys[0]).root_pc)) % 12
            except Exception: yield Hit(None, (), f"end={e} 的调认不出，写 @III、@V 或 @D"); return
            L = lastroot(w, nb(w) - 1, nb(w))
            if tonic(w, nb(w) - 1) != g: yield Hit(T(w, nb(w) - 1), (), f"声明停在 {pcn(g)} 调，末小节的调却是 {w.keys[-1].name}")
            elif L and L.root != g and w.idiom in CLC.split(): yield Hit(T(w, nb(w) - 1), (), f"声明停在 {pcn(g)} 调，最后的和弦却是 {L}")
        elif e == 'loop':
            if w.song is not None and not getattr(w.song, 'loop', False): yield Hit(None, (), "声明 end=loop，但 Song 没有写 loop=True，导出不会接成循环")
        elif e == 'cold':
            n = [n for l in w.lines for n in l.notes if n.end >= w.end - w.meters[-1].bar]; x = max((n.dur for n in n), default=0)
            if x > 2: yield Hit(T(w, nb(w) - 1), (), f"声明骤停，末尾却有 {x:g} 拍的长音")
        elif e.isdigit():
            nt = rests(w, max(0, nb(w) - 2), nb(w), T(w, nb(w) - 1)); t = w.keys[-1].pitch(int(e))
            if not any(abs((n.midi - t + 6) % 12 - 6) < .6 for n in nt): yield Hit(T(w, nb(w) - 1), tuple(n.line for n in nt[-1:]), f"声明末音落在第 {e} 级（{pcn(t)}），实际停在 {nm(nt[-1]) if nt else '休止'}")
        elif e not in ('open', 'fade'): yield Hit(None, (), f"end={s.end} 认不出，只有 PAC IAC HC PC open loop fade cold、@调 或 1–7")


# ───────── 规则：乐句与乐段 ─────────
OMT, CAP, HD = 'openmusictheory.github.io/', 'Caplin《Classical Form》', 'Hepokoski & Darcy《Elements of Sonata Theory》'
P_ = lambda ch, le, pl, *sh, **k: ex(ch, le, ('plan', pl), *[('shape', x) for x in sh], **k)
GP = P_(CHP, PER, "a4:HC a'4:PAC"); GS = P_(CSEN, SEN, "a2 a'2 b4:PAC")
CORE = ('THEME', 'P', 'S', 'R', 'T', 'A')


@rule('theme_no_cadence', '主题从头到尾没有终止', CLR, '必须', '声明为主题的段落里，没有一个小节末算得出终止', source=CAP + ' 第 3 章；Goetschius《Lessons in Music Form》第 5 章',
      fix='先定第 4、8 小节停在哪个和弦（V 或 V–I），再从终止往前填', exceptions='引子、连接、展开；浪漫派有意回避终止的长线，用 allow 说明；停在属七也算到达',
      bad=ex("I | iii | vi | iii | IV | vi | ii | iii", "1 3 5 3 | 5 3 7, 3 | 6 3 1 3 | 7, 3 5 3 | 4 6 4 1 | 3 6 3 1 | 4 2 6 4 | 5 3 7 5", ('shape', 'one THEME=A')), good=ex(CHP, PER, ('shape', 'one THEME=A')))
def _(w):
    s = shape(w)
    if s.type in ('', 'loop', 'free', 'song', 'ground', 'chaconne', 'through') or not harm(w): return
    for p in s.of(*CORE):
        if not p.ret and p.bars >= 4 and not any(cadence(w, max(p.a, b - 4), b).kind != 'none' or any(cadence(w, max(p.a, b - 4), b, h.root).kind in ('PAC', 'IAC') for h in chs(w, b - 1, b)) for b in range(p.a + 2, p.b + 1)):
            yield Hit(T(w, p.a), (), f"{p.name}（{p.bars} 小节，{FUNCS[p.fn]}）没有一处终止：和弦是 {' '.join(str(h) for h in chs(w, p.a, p.b)[:10])}，从没有 V 停住或 V–I")


@rule('period_cad_order', '乐段前句终止强于后句', CLR, '必须', "一段正好以 a… a'… 两句结束，前句的终止却比后句强（PAC>IAC>PC>HC>DC）", source=OMT + 'period.html；AP CED（前句未定、后句收束）',
      fix="前句停 V（旋律 2 或 7），后句停 I（旋律 1）", exceptions="转到新调的后句按新调算；连接、展开、中段、引子不查；两句同强是“变化重复”，合法",
      bad=P_("I | IV | V7 | I | I | IV | I | V", bars(T4, HALF), "a4:PAC a'4:HC"), good=[GP, P_("I | IV | V7 | I | I | IV | V7 | I", bars(T4, "3 [5 4] 3 1 | 4 6 [5 4] 2 | 2 4 2 7, | 1 - - ."), "a4:PAC a'4:PAC")])
def _(w):
    for x, y in closing_pairs(w):
        c, d = cad(w, x), cad(w, y)
        if STRONG[c.kind] > STRONG[d.kind] and STRONG[d.kind]: yield Hit(T(w, y.b - 1), (), f"前句 {x} 以 {c} 收得比后句 {y}（{d}）更实，一问一答倒过来了")


def closing_pairs(w):
    """正好结束一段的 a a'；中段、连接、展开、引子一类本来就要悬着，不算"""
    s = shape(w); loose = [(p.a, p.b) for p in s.parts if p.fn in ('B', 'E', 'TR', 'RT', 'DEV', 'INTRO', 'BRIDGE', 'TRIO', 'D', 'INTERLUDE')]
    return [(x, y) for x, y in pairs(w) if y.last and not y.el and y.cad != 'none' and not any(a <= y.a < b for a, b in loose)]


@rule('period_consequent_pac', '后句没有完满终止', CL, '应当', "一段以 a a' 两句结束、前句较弱，后句却没有完满终止", source=OMT + 'period.html：后句总以 PAC 结束',
      fix='旋律末音落 1，低音 5–1', exceptions="后句写了扩充（a'4+2）把终止推后的看扩充末；连接、中段、引子不查",
      bad=P_("I | IV | I | V | I | IV | V7 | I", bars(HALF, "3 5 3 1 | 4 6 4 - | 2 4 2 4 | 3 - - ."), "a4:HC a'4:IAC"), good=GP)
def _(w):
    for x, y in closing_pairs(w):
        c, d = cad(w, x), cad(w, y)
        if d.kind != 'PAC' and STRONG[c.kind] <= STRONG[d.kind] and d.L: yield Hit(T(w, y.b - 1), (), f"后句 {y} 只得到 {d}，一问没有答实")


@rule('period_is_repetition', '两句完全一样，只是重复', CLR, '应当', "声明 a a' 的两句所有声部逐音相同、终止也相同", source="Goetschius《Lessons in Music Form》：后句是回答而非重复",
      fix="只改后句末 1–2 小节，使终止更强；就是要原样重复，写成 a a", exceptions="写成 a a 的原样重复",
      bad=P_(bars(C4, C4), bars(T4, T4), "a4:PAC a'4:PAC"), good=[GP, P_(bars(C4, C4), bars(T4, T4), "a4:PAC a4:PAC")])
def _(w):
    for x, y in pairs(w):
        if x.n == y.n and not x.ext and not y.ext and same(w, x.a, y.a, x.n) and cad(w, x).kind == cad(w, y).kind: yield Hit(T(w, y.a), (), f"{y} 与 {x} 逐音相同，没有回答")


@rule('sentence_open_end', '乐句体没有收在终止上', CLR, '必须', '乐句体（x x′ y，y 是两倍长）的末尾不是 PAC、IAC、HC', source=OMT + 'sentence.html：以 PAC、IAC 或 HC 结束',
      fix='末两小节写 ii6–V7–I，或停在 V', exceptions='末句声明 none、open、DC、EC（与连接部融合、躲避后重来）或叠接的不查；停在属七算到达',
      bad=P_("I | I | V7 | V7 | I IV | V7 I | ii IV | vi", SEN.replace("4 3 2 7, | 1 - - .", "4 2 4 6 | 6 - - ."), "a2 a'2 b4"), good=GS)
def _(w):
    for x, y, z in sentences(w):
        c = cad(w, z)
        if z.cad in ('none', 'open', 'DC', 'EC') or z.el or c.L is None or c.kind in ('PAC', 'IAC', 'HC', 'V7'): continue
        yield Hit(T(w, z.b - 1), (), f"乐句体 {x} {y} {z} 的末尾 {c}，话没说完")


@rule('sentence_early_cadence', '呈示部分提前终止', CL, '应当', '乐句体的前半（两次基本乐思）末尾已是完满终止', source=CAP + ' 第 3 章：呈示乐句只延长主和弦，不作终止',
      fix='把第 4 小节的低音换成转位，或停在 V7，把终止留给末尾', exceptions='旋律停在 3、5 或低音有转位的 V–I 只是延长主和弦，不算',
      bad=P_("I | I | V7 | I | I IV | V7 I | ii V7 | I", SEN.replace("2 4 5 4 | 2 - 4 .", "2 4 5 4 | 1 - - ."), "a2 a'2 b4:PAC"), good=GS)
def _(w):
    for x, y, z in sentences(w):
        c = cadence(w, x.a, y.b)
        if c.kind == 'PAC' and y.cad != 'PAC': yield Hit(T(w, y.b - 1), (), f"{x} {y} 之后就已经 {c}，后面 {z} 的推进没有了理由")


@rule('sentence_no_drive', '续展部没有推进', CLR, '应当', '乐句体后半相对前半：和弦不更密、起音不更密、单元没有截短重复、也没有模进', source=OMT + 'sentence.html（续展五特征，有一项即可）',
      fix='把基本乐思截半连做两次移级，或每小节改成两个和弦', exceptions='五项特征有一项即可；终止前一小节起停下来不算稀疏',
      bad=P_("I | V7 | I | V7 | I | IV | V7 | I", "1 3 5 3 | 2 - 4 . | 3 5 8 5 | 4 - 2 . | 5 - 3 - | 4 - 6 1' | 5 4 2 - | 1 - - .", "a2 a'2 b4:PAC"), good=GS)
def _(w):
    for x, y, z in sentences(w):
        e = max(z.b - 1, z.a + 1); h = lambda a, b: max(len(chs(w, a, b)) / (b - a), max(len(chs(w, i, i + 1)) for i in range(a, b)) / 1.5)
        if h(z.a, z.b) >= 1.25 * h(x.a, y.b) or dens(w, z.a, e) >= 1.2 * dens(w, x.a, y.b) or max(dens(w, i, i + 1) for i in range(z.a, z.b)) >= 1.4 * max(dens(w, i, i + 1) for i in range(x.a, y.b)): continue
        if any(sim(w, i, i + 1, 1) >= .75 for i in range(z.a, z.b - 1)) and x.n > 1: continue
        ld = lead(w, z.a, z.b); half = False
        for i in range(z.a, z.b):                                       # 半小节单元连用
            f = feat(w, ld, i, 1); m = w.meters[i].bar / 2; u, v = {k: q for k, q in f.items() if k < m}, {round(k - m, 4): q for k, q in f.items() if k >= m}
            half |= len(u) >= 2 and alike(u, v) >= .75
        if not half: yield Hit(T(w, z.a), (), f"{z} 没有推进：和弦、起音都不比 {x} {y} 密，也没有把乐思截短连用")


@rule('cad_weak_beat', '终止和弦落在弱拍', CLC, '应当', '声明 PAC、IAC、HC 的句末，目标和弦的起拍不是小节头或次强拍', source=CAP + '；Goetschius 第 5 章（终止落在强拍）',
      fix='把 V 提前或拉长，使目标和弦落到强拍', exceptions='三拍子落第 2 拍的阴性终止（波洛奈兹、萨拉班德、玛祖卡）；终止四六占强拍、属随后；低音已在强拍到位的倚音式终止；二拍子每拍都算',
      bad=P_("I | IV | I | V | I | IV | V7 | V7@3 I", bars(HALF, "3 5 3 1 | 4 6 4 - | 2 4 2 7, | 2 4 7, 1"), "a4:HC a'4:PAC"), good=[GP, P_("I | IV | I | I64@2 V@2 | I | IV | V7 | I", PER, "a4:HC a'4:PAC")])
def _(w):
    for p in phrases(w):
        if p.cad not in ('PAC', 'IAC', 'HC'): continue
        c = cad(w, p)
        if c.L is None or c.kind != p.cad: continue
        m = w.meter_at(c.beat)
        if w.strength(c.beat) <= 1 or len(m.beats) <= 2 and w.strength(c.beat) <= 2: continue
        if len(m.beats) == 3 and w.strength(c.beat) == 2: continue
        yield Hit(c.beat, (), f"{p} 的目标和弦 {c.L} 落在第 {w.pos(c.beat) / m.count[1] + 1:.3g} 拍，前一个强拍上还是 {c.P}，听不出到了")


@rule('cad_all_closed', '句句都完满收在主调', CLR + ' film', '应当', '连续四句以上都在主调作完满终止', source='Schoenberg《Fundamentals of Musical Composition》；Goetschius',
      fix='至少隔一句换成 HC、IAC、DC 或转调终止，把最强的留给段末', exceptions='原样反复的句子、分节歌、尾声与收束段里的连续终止',
      bad=P_(bars(C4, C4, C4, C4), bars(T4, S4, "[1 2] 3 5 3 | 6 4 [2 4] 6 | 5 4 [3 2] 7, | 1 - - .", "5 [4 3] 5 1' | 6 - [5 4] 6 | 4 [3 2] 7, 2 | 1 - - ."), "a4:PAC b4:PAC c4:PAC d4:PAC"),
      good=P_(bars(CHP, CHP), bars(PER, PER), "a4:HC a'4:PAC a4:HC a'4:PAC"))
def _(w):
    s = shape(w); off = [(p.a, p.b) for p in s.of('CODA', 'CODETTA')]; run, seen = [], []
    if s.type in ('strophic', 'ground', 'variations', 'chaconne'): return
    for p in phrases(w) + [None]:
        if p and any(a <= p.a < b for a, b in off): continue
        if p and cad(w, p).kind == 'PAC' and goal(w, p) == home(w):
            if not any(q.n == p.n and sim(w, q.a, p.a, p.n) > .97 for q in run): run.append(p)
            continue
        if len(run) >= 4: yield Hit(T(w, run[0].a), (), f"从{at_bar(w, run[0].a)}起连续 {len(run)} 句（{' '.join(map(str, run))}）都完满收在 {pcn(home(w))}，每句都像结尾")
        if p: run = []


def breaths(w):
    """[(起拍, 止拍, 名)] 唱奏的句子：有 plan 用 plan，外来乐谱用延长记号"""
    if phrases(w): return [(T(w, p.a), T(w, p.b), str(p)) for p in phrases(w) if not p.el and p.cad and p.cad not in ('none', 'EC')]
    f = getattr(w, 'fermatas', []); m = w.melody
    if not f or not m: return []
    e = [n.end for t in f if (n := m.at(t))]; return [(a, b, '句') for a, b in zip([0.0] + e, e)]


@rule('phrase_no_breath', '句尾既不拉长也不留空', CLR + ' counterpoint modal chinese pop film japanese latin', '应当', '不叠接的乐句，末小节里最长的音不到一拍、也不比句中常见的音长，后面又没有半拍以上的空', source='Goetschius《Lessons in Music Form》第 5 章；Lerdahl & Jackendoff（组界在长音与休止处）',
      fix='末音拉到句中常见时值的两倍以上，或后面空半拍，或在句末那个音上写 {breath}', exceptions='写了 ^ 叠接、none、EC 的句子；末小节里下一句的弱起不算本句；圣咏式等时值进行（末音一整拍即可，巴赫众赞歌多如此）；无穷动用 allow 说明',
      bad=P_(CHP, "[3 5] 3 [3 1] 3 | [4 6] 4 [6 4] 6 | [3 5] [4 3] [4 3] [1 3] | [2 4] [2 7,] [2 4] [5 4] | [3 5] 3 [3 1] 3 | [4 6] 4 [6 4] 6 | [2 4] 2 7, 2 | 1 - - .", "a4:HC a'4:PAC"),
      good=[GP, P_(CHP, bars("3 5 3 1 | 4 6 4 6 | 3 5 4 3 | 2 - - [4 5]", "3 5 3 1 | 4 6 4 6 | 2 4 2 7, | 1 - - ."), "a4:HC a'4:PAC")])
def _(w):
    for lo, hi, name in breaths(w):
        a, b = w.bar_of(lo), w.bar_of(hi - 1e-3) + 1; l = lead(w, a, b); m = inside(l, lo, hi) if l else []
        if len(m) < 5: continue
        M = w.meters[b - 1]; beat = M.bar / max(len(M.beats), 1); med = median(n.dur for n in m); tail = [n for n in m if n.end > hi - max(M.bar, 2) + 1e-6] or m[-1:]        # 从前一小节拖进来的末音也算
        before = m[len(m) - len(tail) - 1] if len(tail) < len(m) else None                             # 末小节只有下一句的弱起：看弱起之前空了多少
        gap = max([(q.beat if q else hi) - n.end for n, q in zip(([before] if before else []) + tail, tail + [None])]); L = max(n.dur for n in tail)
        if any(k and k[0] == 'breath' for n in tail for k in n.marks): continue                       # 写明了气口
        if L >= min(beat, 1) - 1e-6 or L > med * 1.2 + 1e-6 or gap >= .5 - 1e-6: continue
        yield Hit(m[-1].beat, (l,), f"{name}（{at_bar(w, a)}起）的末小节没有停顿：最长的音只有 {L:g} 拍，和句中一样，直接撞进下一句")


@rule('pause_tail_short', '大停顿之前的最后一个音太短', CLC + ' film jazz', '建议', '延长号落在全体休止上：停顿里听的人悬着的是休止前最高声部的末音，它却不到半拍，一闪就没了', source='Schmalfeldt、Rothstein 论停顿；Gould《Behind Bars》延长号',
      fix='把末音写长到半拍以上，或把延长号移到这个音上；要听者悬着的是前一个音，就删掉后面那个短的', exceptions='写了断奏、重音的突停；全体一起敲的短和弦；全曲的末尾',
      bad=dict(key="C", chords="I | V7 | I", form="A:3", holds={"A:2.3": 1.0}, v="1' 5 3 5 | 5 [- [7 4]] . . | 3 - - -", b="1 - 3 - | 5 - . . | 1 - - -"), good=[dict(key="C", chords="I | V7 | I", form="A:3", holds={"A:2.3": 1.0}, v="1' 5 3 5 | 5 7 . . | 3 - - -", b="1 - 3 - | 5 - . . | 1 - - -"),
            dict(key="C", chords="I | V7 | I", form="A:3", holds={"A:2.3": 1.0}, v="1' 5 3 5 | 5 [. 7{stacc}] . . | 3 - - -", b="1 - 3 - | 5 [. 5,] . . | 1 - - -")])
def _(w):
    if w.song is None: return
    ls = [l for l in w.lines if not l.drums and l.notes and l.role not in ('fx', 'texture', 'perc')]
    for h, _ in w.song.tm.holds:
        if any(l.sounding(h) for l in ls) or any(h <= e < h + w.meter_at(h).bar and not any(h < n.beat < e for l in ls for n in l.notes) for e in (w.end,)): continue
        last = [n for l in ls if (i := bisect.bisect_left(l._b, h - 1e-6)) for n in [l.notes[i - 1]] if h - n.end < 1 - 1e-6]
        if not last: continue
        stop = max(n.end for n in last); last = [n for n in last if n.end > stop - 1e-3]; n = max(last, key=lambda n: n.midi)
        if n.dur >= .5 * min(w.meter_at(h).bar / max(len(w.meter_at(h).beats), 1), 1) - 1e-6 or any(m and m[0] in ('stacc', 'staccatissimo', 'marcato', 'accent', 'sfz') for m in n.marks) or sum(abs(o.beat - n.beat) < 1e-3 for o in last) >= 3: continue
        yield Hit(n.beat, (n.line,), f"全体停住之前，{n.line} 的末音 {nm(n)} 只有 {n.dur:g} 拍" + (f"；前面的 {nm(n.prev)} 也没有留住" if n.prev is not None and n.prev.dur < .5 and n.beat - n.prev.end < 1e-3 else ''))


@rule('cadence_dynamics_split', '收句的地方旋律在减、伴奏在加', CLR + ' film', '建议', 'plan 声明的完满或不完满终止上，旋律的力度往下走，却有两个以上别的声部越过这个和弦继续往上加', source='主调织体的力度平衡；Adler', fix='让伴奏在末和弦之前到顶，再和旋律一起收；有意把下一句推出来，就把渐强写到下一句的第一拍',
      exceptions='旋律自己也在加；加在末和弦起拍之前就结束；叠接 ^ 的句子',
      bad=dict(key="C", chords="I | IV | V7 | I", v=("3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - 1 -", dict(play=dict(dyn="f | f | f>mf | mf>p"))), a=("3 - 3 - | 4 - 4 - | 4 - 4 - | 3 - 3 3", dict(role="counter", at="C4", play=dict(dyn="p | p | p<mp | mp<f"))), b=("1 - 1 - | 4 - 4 - | 5 - 5 - | 1 - 1 1", dict(play=dict(dyn="p | p | p<mp | mp<f"))), claims=[("plan", "A", "a4:PAC")]),
      good=dict(key="C", chords="I | IV | V7 | I", v=("3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - 1 -", dict(play=dict(dyn="f | f | f>mf | mf>p"))), a=("3 - 3 - | 4 - 4 - | 4 - 4 - | 3 - 3 3", dict(role="counter", at="C4", play=dict(dyn="p | p | p<mp | mp>p"))), b=("1 - 1 - | 4 - 4 - | 5 - 5 - | 1 - 1 1", dict(play=dict(dyn="p | p | p<mp | mp>p"))), claims=[("plan", "A", "a4:PAC")]))
def _(w):
    for p in phrases(w):
        if p.el or p.cad not in ('PAC', 'IAC'): continue
        g = T(w, p.b - 1); hi = T(w, p.b); lo = max(T(w, p.a), g - 2 * w.meter_at(max(g - .1, 0)).bar); mel = lead(w, p.b - 1, p.b)
        def lean(l):
            """从前两小节到末和弦里，这条线的力度走了多少；到末和弦时已经不再往同一方向走的算 0"""
            a, b = inside(l, lo, g), inside(l, g, hi)
            if not a or not b: return 0.0
            d, z = b[-1].vel - a[0].vel, b[-1].vel - a[-1].vel; return d if d * z > 0 and abs(z) > .004 else 0.0
        if mel is None or lean(mel) > -.05: continue
        up = [l for l in w.lines if l is not mel and not l.drums and not l.aux and l.of != mel.of and lean(l) >= .025]
        if len({l.of for l in up}) >= 2: yield Hit(g, (mel, *up[:3]), f"{p} 收住的小节里，{mel} 从 {inside(mel, lo, g)[-1].vel:.2f} 减到 {inside(mel, g, hi)[-1].vel:.2f}，{'、'.join(dict.fromkeys(l.of or l.name for l in up))} 却还在加")


def _marks(w):
    """|| 落在哪里：[(线, 前一音, 后一音)]"""
    ph = lambda n: n.phrase[0] if isinstance(n.phrase, tuple) else n.phrase
    return [(l, a, b) for l in w.mono('lead', 'voice', 'melody', 'counter') for a, b in zip(l.notes, l.notes[1:]) if ph(a) is not None and ph(b) is not None and ph(a) != ph(b) and not (a.slur or a.glide or a.beat + 1e-6 < w.bars[w.bar_of(b.beat)] < a.end - 1e-6)]      # 连线、滑音接过去的，前一段的音延过小节线再接着唱的，都是一口气


def _written(w, l, beat):
    """这处换句是谱里写的 ||，不是两次 play 或两遍循环的接缝"""
    tr = w.song.tracks.get(l.of) if w.song is not None else None
    if tr is None: return False
    i = w.bar_of(beat)
    if abs(beat - w.bars[i]) > 1e-6 or not i: return True
    sec = next(s for s in w.song.secs if s.start <= i < s.start + s.bars); j = i - sec.start; o = tr._owner(sec, j)
    if o is None or j == 0 or tr._owner(sec, j - 1) is not o: return False
    n = o['body'][''].bars if '' in (o['body'] or {}) else 0
    return isinstance(n, str) or not n or (j - o['a']) % n != 0


@rule('mark_off_plan', '断句的地方和说好的分句对不上', '*', '建议', '旋律里的 || 既不在 plan 声明的句界上，也不在一句的正中：句表说这里没断，谱上却断了', source='谱面与声明一致',
      fix='把 || 移到句界，或改 plan 的句长', exceptions='一句里按两小节、四小节再分的气口；离句界不到一拍的弱起',
      bad=P_(CHP, "3 5 3 1 | 4 6 4 - | 3 5 4 3 || 2 - - . | 3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - - .", "a4:HC a'4:PAC"), good=P_(CHP, "3 5 3 1 | 4 6 4 - | 3 5 4 3 | 2 - - . || 3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - - .", "a4:HC a'4:PAC"))
def _(w):
    ps = phrases(w); seen = set()
    for l, a, b in _marks(w):
        t = b.beat; p = next((p for p in ps if T(w, p.a) - 1e-6 <= t < T(w, p.b) - 1e-6), None)
        if p is None or l.role not in ('lead', 'voice', 'melody') or round(t, 3) in seen or t - a.end > 1e-3 or not _written(w, l, t): continue          # 有休止的地方，断句看得见，不必再说
        ok = {T(w, p.a), T(w, p.b)} | {T(w, p.a + p.n * k // m) for m in (2, 3, 4) for k in range(1, m) if p.n * k % m == 0 and (p.n // m) % 2 == 0 or p.n * k == 2 * m * 1}
        if any(-1.01 * w.meter_at(t).bar / max(w.meter_at(t).num, 1) * 2 <= t - x <= 1 for x in ok) or any(a.end - 1e-6 <= x <= t + 1e-6 for x in ok): continue
        seen.add(round(t, 3)); yield Hit(t, (l,), f"{l} 在这里换了句（|| 或两条 P 的接缝），句 {p}（{at_bar(w, p.a)}起 {p.b - p.a} 小节）在这里没有断")


@rule('elision_gap', '声明叠接却断开了', CLC + ' film pop jazz', '应当', '带 ^ 的句，叠接那一小节的第 1 拍没有任何旋律声部起音', source='Rothstein《Phrase Rhythm in Tonal Music》；' + CAP,
      fix='前句的末音就是后句的首音，同一拍开始新句', exceptions='新句由任一声部（包括低音）在这一拍起头即可',
      bad=P_("I | IV | V7 | I | IV | V7 | I", "3 5 3 1 | 4 6 4 - | 2 4 2 7, | [. 1] 3 5 3 | 4 6 4 - | 2 4 2 7, | 1 - - .", "a4^ b4:PAC"), good=P_("I | IV | V7 | I | IV | V7 | I", "3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 3 5 3 | 4 6 4 - | 2 4 2 7, | 1 - - .", "a4:PAC^ b4:PAC"))
def _(w):
    for p in phrases(w):
        t = T(w, p.b - 1)
        if p.el and not any(abs(n.beat - t) < .13 for l in w.lines if not l.drums and l.role not in ('pad', 'chords', 'fx') for n in inside(l, t - .1, t + .2)): yield Hit(t, (), f"{p} 说好与下句叠接，但{at_bar(w, p.b - 1)}第 1 拍没有声部起音")


@rule('shangxia_ju', '上句落主音，下句反而悬着', 'chinese', '应当', '两句或四句一段的最后一对上下句：上句停在主音，下句没有', source='李重光《音乐理论基础》；杨儒怀《音乐的分析与创作》（上下句落音呼应）',
      fix='上句落商、徵等，下句落主音', exceptions='联曲体接下一曲牌、循环性山歌的末句故意不收（下句写 :open）；末段另起新调的看新调主音',
      bad=dict(key='C gong', meter='2/4', lead="[3 5] [6 5] | 3 5 | [3 2] [1 2] | 1 - | [3 5] [6 5] | 3 5 | [6 5] [3 5] | 2 -", loop=True, claims=[('plan', 'A', "a4 a'4")]), good=dict(key='C gong', meter='2/4', lead="[3 5] [6 5] | 3 5 | [6 5] [3 5] | 2 - | [3 5] [6 5] | 3 5 | [3 2] [1 2] | 1 -", claims=[('plan', 'A', "a4 a'4")]))
def _(w):
    p = phrases(w)
    for x, y in zip(p, p[1:]):
        if not y.last or x.ra != y.ra or y.cad == 'open': continue
        a, b = (rests(w, q.a, q.b, T(w, q.b - 1)) for q in (x, y)); t = tonic(w, y.b - 1)
        if a and b and all(round(n.midi - tonic(w, x.b - 1)) % 12 == 0 for n in a) and all(round(n.midi - t) % 12 for n in b) and not said(w, b[-1], 'mode_final'): yield Hit(b[-1].beat, (b[-1].line,), f"上句停在主音 {nm(a[-1])}，下句却停在 {nm(b[-1])}（{deg(b[-1].midi, t)}），问答倒置")


@rule('extension_after_close', '声明扩充，但原定位置已经收束', CLR, '建议', "句 n+k 在第 n 小节末已是完满终止，后 k 小节又不是对结尾的重复", source=OMT + 'internalExpansions.html；externalExpansions.html',
      fix='第 n 小节用 DC、IAC 或 V–I/3 躲开，把 PAC 留到 n+k；或把后 k 小节另列一句作补充', exceptions='重复终止（把最后 k 小节再说一遍）',
      bad=P_("I | IV | V7 | I | V7 | I", bars(T4, "5 - 7, - | [. 1] 3 1 ."), "a4+2:PAC"), good=P_("I | IV | V7 | vi | V7 | I", bars("3 5 3 1 | 4 6 4 - | 2 4 2 7, | 1 - - .", "2 4 2 7, | 1 - - ."), "a4+2:PAC"))
def _(w):
    for p in phrases(w):
        if p.ext and p.n > p.ext and cadence(w, p.a, p.a + p.n, goal(w, p)).kind == 'PAC' and sim(w, p.a + p.n - p.ext, p.a + p.n, p.ext) < .5: yield Hit(T(w, p.a + p.n - 1), (), f"{p} 在第 {p.n} 小节就收实了，后面 {p.ext} 小节是终止后的补充，不是扩充")


# ───────── 规则：各种曲式 ─────────
CLOSED = ('one', 'binary', 'rounded', 'ternary', 'ternary5', 'abc', 'compound', 'rondo', 'sonata', 'sonatina', 'sonatarondo', 'variations', 'arch', 'ritornello', 'strophic', 'ground', 'chaconne')
TERN = ('rounded', 'ternary', 'ternary5', 'compound')
X = lambda ch, le, sh, keys=None, key='C major', **k: dict(key=key, chords=bars(*ch), lead=bars(*le), form=f'X:{4 * len(le)}', claims=[('shape', '*', sh)], **({'keys': keys} if keys else {}), **k)
ABA = "ternary A=X:1-4 B=X:5-8 A'=X:9-12"; GT = X((C4, CBM, C4), (T4, BM, T4), ABA)
SO = "sonata P=X:1-4 TR=X:5-8 S=X:9-12 DEV=X:13-16 P'=X:17-20 TR'=X:21-24 S'=X:25-28"
SK = {'X:9-12': 'G major'}
def son(keys=SK, sh=SO, key='C major', **k):
    c = dict(P=C4, TR=CTR, S=C4, D=CDV, P2=C4, T2=CTR, S2=C4); l = dict(P=T4, TR=TR, S=S4, D=DV, P2=T4, T2=TR, S2=S4)
    for a, (x, y) in k.items(): c[a], l[a] = x, y
    return X(tuple(c.values()), tuple(l.values()), sh, keys, key)
GSO = son()


def whole(w):
    """是一首完整的曲子（写了曲式、句法、brief，或够长），不是片段"""
    return bool(shape(w).type or phrases(w) or w.brief or nb(w) >= 16)


@rule('home_ending', '全曲没有回到主调', CLC, '必须', '最后的和弦不是主调的主和弦（同主音大小调互通）', source=OMT + 'smallBinary.html；AP CED（乐曲以主调终止结束）',
      fix='末两小节写主调 V7–I；有意停在别处就在 shape 里写 end=HC、end=open 或 end=@III', exceptions='声明 end=open、HC、loop、fade 或 @调；循环曲；写成套曲中段或前奏（loop、free 曲式）；调式作品结束在本调主音',
      bad=[X((C4, "V | I | V/V | V"), (T4, BM), "binary A=X:1-4 B=X:5-8"), P_("I | IV | I | V | I | IV | I | V", bars(HALF, HALF), "a4:HC a4:HC")], good=[X((C4, "V | I | V7 | I"), (T4, "5 4 [3 2] 7, | 3 - 1 - | 2 4 2 7, | 1 - - ."), "binary A=X:1-4 B=X:5-8"), ex("I | IV | I | V", HALF, ('shape', 'free A end=HC'))])
def _(w):
    s = shape(w); e = s.end
    if w.song is None: return                                      # 外来乐谱的主调是统计猜的（巴赫 120 首里猜错或本是调式的有 16 首），只核对写明了调的
    if e in ('open', 'loop', 'fade', 'HC') or e.startswith('@') or e in tuple('234567') or s.type in ('loop', 'free') or w.song.loop or not whole(w): return
    L = lastroot(w, max(0, nb(w) - 2), nb(w)); h = home(w)
    if L and L.root != h: yield Hit(L.a, (), f"全曲主调是 {pcn(h)}，最后停在 {L}：没有回家")


@rule('final_weak', '全曲结尾收得不实', CL, '应当', '最后一个终止不是主调的完满终止（原位 V–I、旋律落 1），其后也没有变格补充', source='AP CED；' + OMT + 'cadenceTypes.html', fix='低音 5–1，旋律落 1，I 落在强拍',
      exceptions='声明了 end= 的以声明为准；末尾四小节或尾声里已有完满终止、其后是主和弦延长或变格补充的；没写和弦的外来乐谱不查',
      bad=[P_("I | IV | I | V | I | IV | V7 | I", bars(HALF, "3 5 3 1 | 4 6 4 - | 2 4 2 4 | 3 - - ."), "a4:HC a'4:IAC"), ex(bars(CHP, "I | IV | I | V | I | IV | V/3 | I"), bars(PER, PER))], good=[GP, ex(bars(CHP, CHP), bars(PER, PER)), P_(bars(C4, "IV | I"), bars(T4, "1 - 6, - | 1 - - ."), "a4:PAC b2:PC")])
def _(w):
    s = shape(w)
    if s.end or s.type in ('loop', 'free') or w.song is None or w.song.loop or not whole(w): return
    n = nb(w); h = home(w); c = cadence(w, max(0, n - 8), n, h)
    if c.L is None or c.L.root != h: return                       # 归 home_ending
    z = min([p.a for p in s.of('CODA', 'CODETTA', 'OUTRO') if p.b == n] + [n - 4])
    if c.kind != 'PAC' and not any(cadence(w, max(0, i - 4), i, h).kind == 'PAC' for i in range(max(2, z), n)): yield Hit(c.beat, (), f"全曲以 {c} 结束，不够实；有意如此就在 shape 写 end={c.kind if c.kind in CADS else 'open'}")


@rule('binary_first_end', '二部曲式前半停在不该停的地方', 'classical counterpoint', '应当', '第一部分末和弦：大调应在 I 或 V，小调应在 i、V、v、III', source=OMT + 'smallBinary.html；Goetschius 第 9 章',
      fix='前半最后两小节走 V/V–V，或小调走 bVII–bIII', exceptions='斯卡拉第、海顿有停在 iii、vi 的，用 allow 说明',
      bad=X(("I | IV | V/ii | ii", "V | I | V7 | I"), ("3 5 3 1 | 4 6 4 - | 3 #1 6 5 | 4 - 2 .", "5 4 [3 2] 7, | 3 - 1 - | 2 4 2 7, | 1 - - ."), "binary A=X:1-4 B=X:5-8"), good=X(("I | IV | V/V | V", "V | I | V7 | I"), ("3 5 3 1 | 4 6 4 - | 6 #4 2 #4 | 5 - - .", "5 4 [3 2] 7, | 3 - 1 - | 2 4 2 7, | 1 - - ."), "binary A=X:1-4 B=X:5-8"))
def _(w):
    s = shape(w); a = s.of('A', ret=False)
    if s.type not in ('binary', 'rounded') or not a: return
    L = lastroot(w, a[-1].b - 1, a[-1].b)
    if L and after(w, L) not in ((0, 7, 3) if minor(w, a[0].a) else (0, 7)): yield Hit(L.a, (), f"第一部分停在 {L}（主调 {pcn(home(w))} 的 {deg(L.root, home(w))} 级），应停在 {'i、V、v 或 III' if minor(w, a[0].a) else 'I 或 V'}")


@rule('return_wrong_key', '再现没有回到主调', CLC, '必须', '三部、再现二部、复三部里回来的 A，其调主音不是主调', source=OMT + 'smallTernary.html', fix="s.key(\"A'\", 主调)", exceptions='下属调再现、浪漫派假再现，用 allow 说明；同主音大小调互换不算错',
      bad=X((C4, CBM, C4), (T4, BM, T4), ABA, {'X:9-12': 'G major'}), good=GT)
def _(w):
    s = shape(w)
    if s.type in TERN:
        for p in s.of('A', ret=True):
            if rel(w, p.a) and tonic(w, p.b - 1) != home(w): yield Hit(T(w, p.a), (), f"再现 {p.name} 在 {w.keys[p.a].name}，主调是 {pcn(home(w))}：主题回来了，调没有回来")


@rule('return_not_closed', '再现照抄了前面不收束的结尾', CL, '必须', '最后一次回来的 A 末尾不是主调完满终止，其后也没有尾声补上', source=OMT + 'smallTernary.html：再现若照抄会停在别处则必须改写，以 I:PAC 结束',
      fix="只改 A' 最后两小节：V7 | I，旋律落 1", exceptions='后面有 CODA 且尾声里有主调完满终止；声明了 end=',
      bad=X(("I | IV | V/V | V", CBM, "I | IV | V/V | V"), ("3 5 3 1 | 4 6 4 - | 6 #4 2 #4 | 5 - - .", BM, "3 5 3 1 | 4 6 4 - | 6 #4 2 #4 | 5 - - ."), ABA), good=X(("I | IV | V/V | V", CBM, C4), ("3 5 3 1 | 4 6 4 - | 6 #4 2 #4 | 5 - - .", BM, T4), ABA))
def _(w):
    s = shape(w); a = s.of('A', ret=True)
    if s.type not in TERN or not a or s.end or not harm(w): return
    p = a[-1]; h = home(w)
    if any(cadence(w, max(p.a, i - 4), i, h).kind == 'PAC' for i in range(max(p.a + 2, p.b - 3), p.b + 1)) or any(cadence(w, max(q.a, i - 4), i, h).kind == 'PAC' for q in s.of('CODA', 'CODETTA') for i in range(q.a + 1, q.b + 1)): return
    yield Hit(T(w, p.b - 1), (), f"再现 {p.name} 末尾 {cadence(w, p.a, p.b, h)}，全曲没有合上")


@rule('middle_no_dominant', '中段没有准备好回来', CL, '应当', '小三部、再现二部的中段末和弦不是主调的属和弦', source=OMT + 'smallTernary.html：中段末尾为属和声', fix='中段末小节落到主调的 V（或 viio），旋律停 2、5、7',
      exceptions='属和弦已经在前两小节到过、末小节就是它的解决；复三部与各自独立收束的大三部（中段在自己的调里作 PAC）；巴洛克返始咏叹调停在 iii、vi，用 allow 说明',
      bad=X((C4, "vi | ii | IV | vi", C4), (T4, "[3 5] [3 1] 3 6 | [4 6] [4 2] 2 4 | 6 - 4 - | 3 - 1 .", T4), ABA), good=[GT, X((C4, C4, C4), (T4, S4, T4), ABA, {'X:5-8': 'F major'})])
def _(w):
    s = shape(w)
    if s.type not in ('rounded', 'ternary', 'ternary5'): return
    for x, y in zip(s.parts, s.parts[1:]):
        if x.fn == 'B' and y.fn == 'A':
            L = lastroot(w, x.b - 1, x.b); c = chs(w, x.a, x.b); i = next((i for i, h in enumerate(c) if h is L or h.a == getattr(L, 'a', None)), 0)
            while i and c[i].root == c[i - 1].root: i -= 1
            if L and after(w, L) == 0 and i and after(w, c[i - 1]) in (7, 11) and w.bar_of(c[i - 1].b - 1e-3) >= x.b - 3: continue                 # 属已经到过，末一小节是它的解决，再现就从这里接
            if L and after(w, L) not in (7, 11) and not (rel(w, x.b - 1) and cadence(w, x.a, x.b).kind == 'PAC'): yield Hit(L.a, (), f"中段 {x.name} 停在 {L}，没有把人送回 {pcn(home(w))} 调：末小节应到它的属和弦 {pcn(home(w) + 7)}")


@rule('middle_no_contrast', '中段或插部和主部没有区别', CLR + ' film', '应当', '六项里不足两项不同：调与调式、前四小节旋律、疏密、音区、和弦级数、用了哪些声部', source='Schoenberg《Fundamentals of Musical Composition》；Goetschius 第 10 章',
      fix='先换和声起点和节奏型，仍不够再换调', exceptions='中段从主和弦以外起、停在属上的（展开性中段）可以照用 A 的动机；二部曲式后半与单主题写法不查',
      bad=X((C4, CHALF, C4), (T4, HALF, T4), ABA), good=[GT, X((C4, CTR, C4), (T4, "1' - 3 - | 6 - 4 - | 6 - #4 - | 5 - - .", T4), ABA)])
def _(w):
    s = shape(w); a = s.of('A', 'R', ret=False)
    if s.type not in TERN + ('rondo', 'arch', 'abc') or not a: return
    for y in s.of('B', 'E', 'TRIO', 'D', ret=False):
        h = chs(w, y.a, y.b)
        if h and after(w, h[0]) and after(w, h[-1]) in (7, 11): continue                 # 离开主和弦、停在属上：和声本身就是对比，动机可以照用
        if (k := contrast(w, a[0], y)) < 2: yield Hit(T(w, y.a), (), f"{y.name} 和 {a[0].name} 六项里只有 {k} 项不同，听不出离开过")


@rule('return_unrecognizable', '再现认不出原主题', CLC + ' film pop jazz blues modal chinese', '应当', "回来的段（带 ' 或 shape 里的再现）前两小节在任何声部都找不到原主题的样子", source=OMT + 'smallTernary.html；Schoenberg《Fundamentals》', fix='前两小节保留原节奏与轮廓，花样留到后面',
      exceptions='主题换到别的声部、移调、加花（保住强拍骨架）都认；只有伴奏没有旋律的段不查；故意换掉开头的“换头”用 allow 说明',
      bad=X((C4, CBM, C4), (T4, BM, "[. 6] [4 2] [. 7] 5 | 1 . [2 1] 4 | [2 4] 5 [7, 2] 2 | 1 - - ."), ABA), good=[GT, X((C4, CBM, C4), (T4, BM, "3 5 [3 2] 1 | 4 6 [4 5] 6 | 2 4 2 7, | 1 - - ."), ABA)])
def _(w):
    s = shape(w); first = {}
    for p in s.parts:
        k = (p.fn, p.name.split('#')[0].rstrip("'") if ':' not in p.name else '')
        if p.fn in ('', 'VAR', 'DEV', 'SOLO', 'TR', *FRAME) and not p.name.endswith("'") or p.fn == 'E' and ':' in p.name: continue
        if k not in first: first[k] = p; continue
        if not p.ret: continue
        q = first[k]; n = min(2, p.bars, q.bars); src = lead(w, q.a, q.b)
        if len(mel(w, q.a, q.a + n)) < 3 or not mel(w, p.a, p.b): continue
        z = max(sim_any(w, q.a, p.a, n), skeleton(w, q.a, p.a, n))
        if z < .5: yield Hit(T(w, p.a), (src,) if src else (), f"{p.name} 的开头认不出是 {q.name}（相似 {z:.2f}）：保留原来的节奏或轮廓")


def skeleton(w, a, b, n):
    """只比每拍上响着的音：加花变奏认得出原形"""
    x, y = lead(w, a, a + n), lead(w, b, b + n)
    if not x or not y or x.poly or y.poly: return 0.0
    p = [(i.midi, j.midi) for k in range(n) if b + k < nb(w) for t in w.meters[a + k].beats if (i := x.at(T(w, a + k) + t)) and (j := y.at(T(w, b + k) + t))]; m = sum(len(w.meters[a + k].beats) for k in range(n))
    if len(p) < 3: return 0.0
    d = median(j - i for i, j in p); return sum(abs(j - i - d) < 1.6 for i, j in p) / m


RO = "rondo R=X:1-4 E=X:5-8 R'=X:9-12 E2=X:13-16 R''=X:17-20"; RK = {'X:5-8': 'G major', 'X:13-16': 'A minor'}
GR = X((C4, C4, C4, "i | iv | V7 | i", C4), (T4, S4, T4, "[1 2] 3 [2 1] 5, | [4 5] 6 [5 4] 1 | [2 4] #7, 2 #7, | 1 - - .", T4), RO, RK)


@rule('rondo_refrain_key', '叠部不在主调', CLR, '必须', '回旋、回旋奏鸣里叠部 R 的某次出现不在主调', source=OMT + 'rondo.html：叠部总在主调', fix='给每个 R 段写回主调',
      exceptions='主题在各调出现的巴洛克写法声明 ritornello；C.P.E. 巴赫、贝多芬的假叠部用 allow 说明；叠部同时是主调与同主音小调不算错',
      bad=dict(GR, keys=RK | {'X:9-12': 'F major'}), good=GR)
def _(w):
    s = shape(w)
    if s.type in ('rondo', 'sonatarondo'):
        for p in s.of('R'):
            if rel(w, p.a): yield Hit(T(w, p.a), (), f"叠部 {p.name} 在 {w.keys[p.a].name}，应在主调 {pcn(home(w))}")


@rule('rondo_same_episode', '两个插部是同一段', CLR, '应当', '回旋曲式相邻两个插部旋律相似 >0.85 且同调', source=OMT + 'rondo.html', fix='第二插部换调式、换织体', exceptions='ABABA 声明 ternary5；回旋奏鸣的 B 再现',
      bad=X((C4,) * 5, (T4, S4, T4, S4, T4), RO, {'X:5-8': 'G major', 'X:13-16': 'G major'}), good=GR)
def _(w):
    s = shape(w); e = s.of('E')
    if s.type == 'rondo':
        for x, y in zip(e, e[1:]):
            if tonic(w, x.a) == tonic(w, y.a) and sim(w, x.a, y.a, min(4, x.bars, y.bars)) > .85: yield Hit(T(w, y.a), (), f"插部 {y.name} 与 {x.name} 是同一段同一调")


@rule('rondo_end', '回旋曲停在插部上', CLR, '应当', '最后一部分不是叠部或尾声', source='Goetschius 第 13–15 章', fix='补最后一次叠部或尾声', exceptions='末次叠部并入尾声的标 CODA',
      bad=X((C4,) * 6, (T4, S4, T4, S4, T4, S4), RO + " E3=X:21-24", RK), good=GR)
def _(w):
    s = shape(w)
    if s.type in ('rondo', 'sonatarondo') and s.parts and s.parts[-1].fn not in ('R', 'CODA', 'CODETTA', 'OUTRO'): yield Hit(T(w, s.parts[-1].a), (), f"最后一部分是 {s.parts[-1].name}，叠部没有回来")


@rule('sonata_S_key', '呈示部副部没有离开主调', CLR, '应当', '副部末尾的调：大调应为 V，小调应为 III 或 v；浪漫派只查是否还在主调', source=OMT + 'SonataTheory-exposition.html；' + HD, fix='s.key("S", 属调)；小调写关系大调',
      exceptions='三度关系的副部（贝多芬 op.53、op.31/1，舒伯特）用 allow 说明；三调呈示部以末尾的调为准；小奏鸣同样适用', bad=son(keys=None), good=GSO)
def _(w):
    s = shape(w); e = s.of('S', ret=False)
    if s.type not in ('sonata', 'sonatina', 'sonatarondo') or not e: return
    if s.type == 'sonatina': e = e[:1]
    p = e[-1]; d = rel(w, p.b - 1); mi = minor(w, s.body()[0].a)
    if d == 0 or w.idiom == 'classical' and d not in ((3, 7) if mi else (7,)): yield Hit(T(w, p.a), (), f"副部 {p.name} 末尾在 {w.keys[p.b - 1].name}，" + ("没有离开主调" if d == 0 else f"离主调 {pcn(home(w))} 是 {deg(d, 0)} 级") + f"；应到 {'III 或 v' if mi else 'V'}（{pcn(home(w) + (3 if mi else 7))}）")


@rule('sonata_S_recap', '再现部副部没有回主调', CLR, '必须', '展开之后（或小奏鸣、回旋奏鸣最后一次）的副部，末尾不在主调', source=OMT + 'sonataRecap.html；' + HD, fix="s.key(\"S'\", 主调)，要显式写出来：带 ' 的段会连转调一起继承",
      exceptions='大小调互换不算错；副部先在别的调开始、末尾归位也对；由尾声归位的（舒伯特《未完成》）用 allow 说明', bad=son(keys=SK | {'X:25-28': 'G major'}), good=GSO)
def _(w):
    s = shape(w); r = s.of('S', ret=True) if s.type == 'sonata' else s.of('S')[1:] if s.type in ('sonatina', 'sonatarondo') else []
    if r and rel(w, r[-1].b - 1): yield Hit(T(w, r[-1].b - 1), (), f"再现副部 {r[-1].name} 停在 {w.keys[r[-1].b - 1].name}，呈示部的离开没有得到解决，应回 {pcn(home(w))}")


@rule('sonata_P_recap', '主部没有在主调再现', CL, '应当', "再现的主部 P' 开头不在主调", source=OMT + 'sonataRecap.html', fix="先用属准备把主调请回来，再放 P'", exceptions='下属调再现（莫扎特 K.545）、从连接或副部起再现、假再现，用 allow 说明', bad=son(keys=SK | {'X:17-20': 'A major'}), good=GSO)
def _(w):
    s = shape(w)
    if s.type in ('sonata', 'sonatina'):
        for p in s.of('P', ret=True)[-1:]:
            if rel(w, p.a): yield Hit(T(w, p.a), (), f"主部再现在 {w.keys[p.a].name}，不是主调 {pcn(home(w))}")


@rule('sonata_MC', '连接部没有走到能打开副部的地方', CL, '应当', '呈示部连接部的末和弦：大调应为 V 或 V/V，小调应为 V、III、bVII 或 V/V', source=OMT + 'sonataStructuralPointsOfArrival.html；' + HD, fix='连接末两小节让低音 #4–5 推到 V 或 V/V，停一拍',
      exceptions='副部在三度关系调时，停在那个调的属也对；没有中间休止的连续呈示部不标 TR', bad=son(TR=("vi | ii | IV | I", "[1 2] [3 1] 3 6 | [2 3] [4 2] 4 6 | 6 4 1 4 | 3 - 1 .")), good=GSO)
def _(w):
    s = shape(w); t = s.of('TR', ret=False)
    if s.type not in ('sonata', 'sonatina') or not t: return
    if s.type == 'sonatina': t = t[:1]
    p = t[-1]; L = lastroot(w, p.b - 1, p.b); nx = next((q for q in s.of('S') if q.a >= p.b), None)
    if L and after(w, L) not in ((7, 10, 2, 3) if minor(w, s.body()[0].a) else (7, 2)) and not (nx and (L.root - tonic(w, nx.a)) % 12 == 7): yield Hit(L.a, (), f"连接部 {p.name} 停在 {L}，打不开副部：应停在 {pcn(home(w) + 7)} 或 {pcn(home(w) + 2)}（大三和弦）")


@rule('sonata_EEC', '副部没有在新调收束', CLR, '应当', '呈示部副部（连同结束部）里找不到该调的完满终止', source=OMT + 'SonataTheory-exposition.html（EEC）；' + HD, fix='副部末写新调 V7–I，旋律落 1', exceptions='故意落空的呈示部、副部溶入展开，用 allow 说明',
      bad=son(S=(CHALF, "5 - 3 - | 6 - 4 - | 5 3 1 3 | 2 - - .")), good=GSO)
def _(w):
    s = shape(w); e = s.of('S', 'C', ret=False)
    if s.type not in ('sonata', 'sonatina') or not e or not harm(w): return
    if s.type == 'sonatina': e = e[:1]
    a, b = e[0].a, e[-1].b
    if not any(cadence(w, max(a, i - 4), i).kind == 'PAC' for i in range(a + 2, b + 1)): yield Hit(T(w, b - 1), (), f"副部 {e[0].name} 从头到尾没有 {w.keys[b - 1].name} 的完满终止，末尾 {cadence(w, a, b)}")


@rule('sonata_dev_static', '展开部没有离开主调', CLR, '应当', '展开部只有主调，和弦也只有 I、IV、V', source=OMT + 'sonataDevelopment.html', fix='至少经过 vi、ii、iii 或 iv、v 中的两处，配合模进与碎裂', exceptions='没有展开部的写 sonatina',
      bad=son(D=(CHALF, HALF)), good=GSO)
def _(w):
    s = shape(w); d = s.of('DEV')
    if s.type in ('sonata', 'sonatarondo') and d and harm(w):
        a, b = d[0].a, d[-1].b
        if all(rel(w, i) == 0 for i in range(a, b)) and {after(w, h) for h in chs(w, a, b)} <= {0, 5, 7}: yield Hit(T(w, a), (), f"展开部 {d[0].name} 一直在 {pcn(home(w))} 调，只用了 {' '.join(dict.fromkeys(str(h) for h in chs(w, a, b)))}")


@rule('sonata_retransition', '再现之前没有属准备', CL, '应当', '主部再现之前的末和弦不是主调的属（V 或 viio）', source=OMT + 'sonataDevelopment.html（retransition）', fix='展开末 2–8 小节站在 V 上，低音持续 5', exceptions='海顿停在 vi 的属再直接进主调、再现在别的调，用 allow 说明；再现不从主部开始的不查',
      bad=son(D=("vi | ii | IV | vi", "[3 5] [3 1] 3 6 | [4 6] [4 2] 2 4 | [6 5] [6 4] 1 4 | 3 - 1 .")), good=GSO)
def _(w):
    s = shape(w)
    for x, y in zip(s.parts, s.parts[1:]):
        if s.type == 'sonata' and x.fn in ('DEV', 'RT') and y.fn == 'P':
            L = lastroot(w, x.b - 1, x.b)
            if L and (L.root - tonic(w, y.a)) % 12 not in (7, 11): yield Hit(L.a, (), f"{x.name} 停在 {L} 就回主部，没有先站到 {pcn(tonic(w, y.a) + 7)} 上")


@rule('sonata_TR_adjust', '再现的连接部照抄，又把人带去属调', CL, '必须', '呈示部连接停在 V/V（或 V 调里），再现部连接的末和弦仍然一样', source=OMT + 'sonataRecap.html（crux）；' + HD, fix="TR' 里插一步下属方向（IV），其后移低五度，停在主调的 V",
      exceptions='呈示部本来就停在 V（I:HC）时可以照抄；再现省略连接部',
      bad=son(TR=("vi | ii | V/V | V/V", "[1 2] [3 1] 3 6 | [2 3] [4 2] 4 6 | [6 5] [#4 3] 2 #4 | 2 - - ."), T2=("vi | ii | V/V | V/V", "[1 2] [3 1] 3 6 | [2 3] [4 2] 4 6 | [6 5] [#4 3] 2 #4 | 2 - - .")), good=[GSO, son(TR=("vi | ii | V/V | V/V", "[1 2] [3 1] 3 6 | [2 3] [4 2] 4 6 | [6 5] [#4 3] 2 #4 | 2 - - ."))])
def _(w):
    s = shape(w); t = s.of('TR')
    if s.type not in ('sonata', 'sonatina') or len(t) < 2 or s.type == 'sonata' and not t[-1].ret: return
    e, r = lastroot(w, t[0].b - 1, t[0].b), lastroot(w, t[-1].b - 1, t[-1].b)
    if e and r and after(w, r) == after(w, e) == 2: yield Hit(r.a, (), f"再现连接 {t[-1].name} 又停在 {r}（V 的属），副部会被带到 {pcn(home(w) + 7)} 调；应停在 {pcn(home(w) + 7)}")


@rule('sonata_dev_foreign', '展开部没有展开呈示部的东西', CLR, '应当', '展开部没有一小节与呈示部任何一小节相像（移调、倒影、换声部都算）', source=OMT + 'sonataDevelopment.html', fix='取主部或连接部头一小节作模型，模进两次再碎裂', exceptions='插入全新主题的展开部，另有一处呈示部动机即可',
      bad=son(D=(CDV, "1' [- 7] - [- 6] | [- 4] - [- 2] 4 | . [6 . 4] . [1 . 2] | 2 - . .")), good=GSO)
def _(w):
    s = shape(w); d = s.of('DEV'); e = s.of('P', 'TR', 'S', 'C', 'R', ret=False)
    if s.type not in ('sonata', 'sonatarondo') or not d or not e: return
    A = [feat(w, l, i, 1) for x in e for i in range(x.a, x.b) for l in {lead(w, i, i + 1)} if l]; ls = [l for l in w.lines if not l.drums]
    for q in d:
        for i in range(q.a, q.b):
            for l in ls:
                f = feat(w, l, i, 1)
                if len(f) >= 2 and any(len(x) >= 2 and max(alike(x, f), alike(x, f, True)) >= SIM for x in A): return
    if mel(w, d[0].a, d[-1].b): yield Hit(T(w, d[0].a), (), f"展开部 {d[0].name} 与呈示部没有一小节相像，成了另一首曲子")


@rule('codetta_leaves_home', '收束段又跑到别的调', CLR, '应当', '功能为 CODETTA 或 C（结束部）的段里，超过三分之一的时间在离开本调的和弦上', source=OMT + 'externalExpansions.html', fix='只重复终止式，或在主持续音上作变格', exceptions='低音停在主音上的借用和弦；V7/IV、iv、bVI、bVII 一类常见色彩占得少；自成展开的终段标 CODA',
      bad=X((C4, "bVI | bIII | bVII | I"), (T4, "1 - b3 - | 5 - b3 - | 4 - 2 - | 1 - - ."), "free A=X:1-4 CODETTA=X:5-8"), good=X((C4, "I | V7 | I | I"), (T4, "3 - 1 - | 2 - 7, - | 1 - - - | 1 - - ."), "free A=X:1-4 CODETTA=X:5-8"))
def _(w):
    s = shape(w)
    for p in s.of('CODETTA') + (s.of('C') if s.type == 'sonata' else []):
        t = tonic(w, p.b - 1); hs = chs(w, p.a, p.b); far = [h for h in hs if (h.root - t) % 12 not in ((0, 2, 5, 7, 11) if not minor(w, p.b - 1) else (0, 2, 3, 5, 7, 8, 10, 11)) and h.bass != t]
        if hs and sum(h.b - h.a for h in far) > .34 * (T(w, p.b) - T(w, p.a)): yield Hit(far[0].a, (), f"收束段 {p.name} 里 {' '.join(str(h) for h in far)} 离开了 {pcn(t)} 调，刚收好的又打开了")


@rule('variation_none', '变奏没有变', CLC + ' film modal', '应当', '相邻的主题与变奏，所有声部的音高节奏都相同', source='Goetschius；Schoenberg《Fundamentals》', fix='换音型密度、织体、调式、音区里的一项', exceptions='末尾原样重现主题（隔着别的变奏）；只换配器的固定旋律变奏：换了声部就算变',
      bad=X((C4, C4, C4), (T4, T4, S4), "variations T=X:1-4 VAR=X:5-8,X:9-12"), good=X((C4, C4, C4), (T4, S4, T4), "variations T=X:1-4 VAR=X:5-8,X:9-12"))
def _(w):
    s = shape(w); t = s.of('T', 'VAR')
    if s.type in ('variations', 'freevariations'):
        for x, y in zip(t, t[1:]):
            if x.bars == y.bars and all(feat(w, l, x.a, x.bars) == feat(w, l, y.a, y.bars) for l in w.lines): yield Hit(T(w, y.a), (), f"变奏 {y.name} 与 {x.name} 的每个声部都一样")


@rule('through_no_thread', '通作各段之间没有共同材料', CLR + ' film', '应当', 'shape 为 through 时，某一段没有一小节与第一段相像（任何声部，伴奏音型也算）', source='Schoenberg《Fundamentals》；舒伯特《魔王》以三连音伴奏贯通', fix='每段至少让主题头一小节或伴奏音型出现一次', exceptions='拼贴、场景式配乐声明 free',
      bad=X(("I | V | vi | iii", "IV | I | V | I"), ("3 5 3 1 | 2 - - . | 3 5 3 1 | 2 - - .", "[. 1'] 6 . . | [. 7] 5 . . | [. 5] . [3 . 1] . | [. 5] . . ."), "through A=X:1-4 B=X:5-8"), good=X(("I | V | vi | iii", "IV | I | V | I"), ("3 5 3 1 | 2 - - . | 3 5 3 1 | 2 - - .", "1' 3' 1' 6 | 7 - - . | 5 3 2 4 | 1 - - ."), "through A=X:1-4 B=X:5-8"))
def _(w):
    s = shape(w); b = s.body()
    if s.type != 'through' or len(b) < 2: return
    A = [f for l in w.lines if not l.drums for i in range(b[0].a, b[0].b) if len(f := feat(w, l, i, 1)) >= 2]
    for p in b[1:]:
        if A and not any(len(f := feat(w, l, i, 1)) >= 2 and any(max(alike(x, f), alike(x, f, True)) >= SIM for x in A) for l in w.lines if not l.drums for i in range(p.a, p.b)): yield Hit(T(w, p.a), (), f"{p.name} 与开头那一段没有一处相像，像换了一首")


# ───────── 规则：歌曲、爵士、舞曲 ─────────
PV = "[1 1] 2 [1 2] 3 | [2 2] 1 7, . | [1 1] 6, [1 1] 3 | [1 1] 6, 1 ."; PC_ = "5 - 6 5 | 5 [4 3] 2 . | 6 - 5 3 | 4 - 1' ."; PL = "I | V | vi | IV"; PB = "6 - - 4 | 5 - - 3 | 4 - - 2 | 5 - - ."
POP = lambda le, sh, *ch, **k: X(ch or (PL,) * len(le), le, sh, idiom='pop', **k)
GV = POP((PV, PC_, PB, PC_), "song VERSE=X:1-4 CHORUS=X:5-8 BRIDGE=X:9-12 CHORUS'=X:13-16", PL, PL, "IV | iii | ii | V", PL)


def vol(w, a, b): m = [n.vel for l in w.lines for n in inside(l, T(w, a), T(w, b))]; return sum(m) / len(m) if m else 0
def layers(w, a, b): return len({l.of or l.name for l in w.lines if inside(l, T(w, a), T(w, b))})


@rule('chorus_no_lift', '副歌没有比主歌抬起来', 'pop latin', '应当', '副歌对主歌六项里不足三项成立：平均音高高 2 半音以上、最高音更高、疏密差 1.3 倍以上、旋律不同、力度更强、声部更多', source=OMT + 'popRockForm-functions（副歌音区更高、织体更厚）',
      fix='副歌起音抬到主歌最高音之上，放长音，加层', exceptions='故意收窄的降层副歌、drop 前的铺垫式副歌、说唱 hook，用 allow 说明；没有旋律的段不查',
      bad=POP((PV, "[1 1] 2 [1 2] 3 | [2 2] 1 7, . | [1 1] 6, [1 3] 1 | [1 1] 6, 1 ."), "free VERSE=X:1-4 CHORUS=X:5-8"), good=GV)
def _(w):
    s = shape(w); a, c = s.of('VERSE'), s.of('CHORUS')
    if not a or not c or not mel(w, a[0].a, a[0].b) or not mel(w, c[0].a, c[0].b): return
    x, y = a[0], c[0]; hi = lambda p: max(n.midi for n in mel(w, p.a, p.b)); k = []
    if height(w, y.a, y.b) - height(w, x.a, x.b) >= 2: k.append('音区')
    if hi(y) > hi(x): k.append('最高音')
    if abs(math.log2((dens(w, y.a, y.b) + .05) / (dens(w, x.a, x.b) + .05))) >= .38: k.append('疏密')
    if sim(w, x.a, y.a, min(2, x.bars, y.bars)) < SIM: k.append('旋律')
    if vol(w, y.a, y.b) - vol(w, x.a, x.b) >= .06: k.append('力度')
    if layers(w, y.a, y.b) > layers(w, x.a, x.b): k.append('声部')
    if len(k) < 3: yield Hit(T(w, y.a), (), f"副歌 {y.name} 对主歌 {x.name} 六项里只有 {len(k)} 项抬起来（{'、'.join(k) or '无'}），还缺：{'、'.join(z for z in ('音区', '最高音', '疏密', '旋律', '力度', '声部') if z not in k)}")


@rule('chorus_changes', '每次副歌旋律都不一样', 'pop latin', '应当', '后面的副歌前四小节与第一次相似不足 0.6', source=OMT + 'popRockForm-functions（副歌词曲不变）', fix="副歌只写一份，用同名段或 C' 继承；即兴加花写到另一轨", exceptions='移调、换声部、加花保住骨架都认；故意换成新高潮的标 CLIMAX',
      bad=POP((PV, PC_, PV, "[3 2] 1 . 5, | 7, - [2 5] . | 1 [. 3] 6 . | [6 4] 1 - ."), "song VERSE=X:1-4,X:9-12 CHORUS=X:5-8,X:13-16"), good=GV)
def _(w):
    c = shape(w).of('CHORUS')
    for y in c[1:]:
        n = min(c[0].bars, y.bars, 4)
        if mel(w, c[0].a, c[0].b) and mel(w, y.a, y.b) and (z := max(sim_any(w, c[0].a, y.a, n), skeleton(w, c[0].a, y.a, n))) < SIM: yield Hit(T(w, y.a), (), f"副歌 {y.name} 与第一次副歌只有 {z:.2f} 相似，听众等的那句没有来")


@rule('bridge_not_new', '桥段没有新东西', 'pop jazz latin', '应当', '桥与某个主歌、副歌或 A 段相比，六项（调、旋律、疏密、音区、和弦级数、声部）里不足两项不同', source=OMT + 'popRockForm-functions（桥：对比、强调非主和弦、常停在属）', fix='换和弦起点（IV、vi、ii）并换节奏型，末小节停 V',
      exceptions='四和弦循环贯穿全曲的歌靠旋律、疏密、音区、配器区分，仍要凑足两项；器乐独奏标 SOLO', bad=POP((PV, PC_, PC_, PC_), "song VERSE=X:1-4 CHORUS=X:5-8 BRIDGE=X:9-12 CHORUS'=X:13-16"), good=GV)
def _(w):
    s = shape(w)
    for x in s.of('BRIDGE') + (s.of('B') if s.type == 'aaba' else []):
        for y in {(p.fn): p for p in reversed(s.of('VERSE', 'CHORUS', 'A'))}.values():
            if (k := contrast(w, y, x)) < 2: yield Hit(T(w, x.a), (), f"桥 {x.name} 与 {y.name} 六项里只有 {k} 项不同"); break


@rule('bridge_dangling', '桥段之后没有回到主段', 'pop jazz latin', '应当', '桥之后两段内没有主歌、副歌、A 段、独奏或新高潮', source=OMT + 'popRockForm-functions：桥要由主段接续才完成', fix='桥后接副歌或末段 A', exceptions='末端新高潮标 CLIMAX',
      bad=POP((PV, PC_, PB, "1 - - . | . . . . | 1 - - . | . . . ."), "free VERSE=X:1-4 CHORUS=X:5-8 BRIDGE=X:9-12 OUTRO=X:13-16"), good=GV)
def _(w):
    p = shape(w).parts
    for i, x in enumerate(p):
        if x.fn == 'BRIDGE' and not any(y.fn in ('CHORUS', 'VERSE', 'A', 'SOLO', 'PRE', 'CLIMAX', 'DROP', 'POST', '') for y in p[i + 1:i + 4]): yield Hit(T(w, x.a), (), f"桥 {x.name} 之后直接是 {p[i + 1].name if i + 1 < len(p) else '曲终'}，没有回到主段")


@rule('prechorus_closed', '预副歌先把话说完了', 'pop latin', '应当', '预副歌末尾停在主和弦、旋律也落在主音上', source=OMT + 'popRockForm-functions；Summach, The Structure, Function, and Genesis of the Prechorus', fix='末小节停在 V、IV 或 ii，旋律不落 1', exceptions='单和弦歌曲；副歌从 IV 起、I 兼作它的属时旋律不要落 1',
      bad=POP((PV, "[4 4] 6 [5 5] 7 | 1' - - . | [4 4] 6 [5 5] 7 | 1' - - .", PC_), "free VERSE=X:1-4 PRE=X:5-8 CHORUS=X:9-12", PL, "IV V | I | IV V | I", PL), good=POP((PV, "[4 4] 6 4 6 | 5 - 7 . | [4 4] 6 4 6 | 5 - 7 .", PC_), "free VERSE=X:1-4 PRE=X:5-8 CHORUS=X:9-12", PL, "IV | V | IV | V", PL))
def _(w):
    for p in shape(w).of('PRE'):
        L = lastroot(w, p.b - 1, p.b); t = tonic(w, p.b - 1); n = landing(w, p.a, p.b, T(w, p.b - 1))
        if L and L.root == t and n and round(n[-1].midi - t) % 12 == 0 and len({h.root for h in chs(w, p.a, p.b)}) > 1: yield Hit(L.a, (n[-1].line,), f"预副歌 {p.name} 末尾停在 {L}、旋律落 {nm(n[-1])}，副歌还没来就收了")


@rule('dance_grid', '舞曲段落不在 8 小节格上', 'electronic', '应当', '有四拍一底鼓的舞曲里，段长不是 4 的倍数，或 8 小节以上的段不从 8 的倍数小节起', source='舞曲以 8、16、32 小节为段，便于 DJ 对拍（Butler《Unlocking the Groove》）', fix='把引子与铺垫补成 8、16、32',
      exceptions='没有四踩底鼓的家听电子、碎拍不查；落下前插入的 1–2 小节断口（名字含 gap、break、fill 或标 BREAK）', bad=dict(form='intro:6 D:8', d={'kick': 'x...x...x...x... | x...x...x...x...'}, lead="1 1 5 3 | 2 2 5 ."), good=dict(form='intro:8 D:8', d={'kick': 'x...x...x...x... | x...x...x...x...'}, lead="1 1 5 3 | 2 2 5 ."))
def _(w):
    k = [l for l in w.lines if l.drums and re.search('kick|bd|bass_?drum', l.name.lower())]
    if not k or len(w.sections) < 2: return
    foot = sum(1 for l in k for i in range(nb(w)) if len(w.meters[i].beats) == 4 and set(w.meters[i].beats) <= {round(n.beat - T(w, i), 2) for n in inside(l, T(w, i), T(w, i + 1))})
    if foot < .3 * nb(w): return
    off = 0
    for lab, lo, hi, _ in w.sections:
        a, b = w.bar_of(lo), w.bar_of(hi - 1e-3) + 1; f = func(lab)
        if b - a <= 2 and (f == 'BREAK' or re.search('gap|fill|cut|断', lab.lower())): off += b - a; continue
        if (b - a) % 4: yield Hit(lo, (), f"段 {lab} 有 {b - a} 小节，舞曲按 4、8、16 小节数拍，DJ 与舞者会错开"); off += (b - a) % 4
        elif b - a >= 8 and (a - off) % 8: yield Hit(lo, (), f"段 {lab} 从{at_bar(w, a)}起，不在 8 小节的格线上"); off = a % 8


@rule('drop_no_gap', '落下之前没有让开', 'electronic hiphop', '应当', '落下（DROP）前一小节与落下第一小节相比：力度、声部数、低音三项都没有让开', source='Butler《Unlocking the Groove》；Solberg, "Waiting for the Bass to Drop"', fix='前一小节抽掉底鼓与低音，留半小节到一小节的空', exceptions='不分铺垫与落下的极简连续推进不要标 DROP',
      bad=dict(form='bu:4 D:4', chords="I | V", lead="1 1 1 1 | 2 2 2 2", bass="1 1 1 1 | 5, 5, 5, 5,", idiom='electronic', claims=[('shape', '*', 'free bu D=D BUILD=bu DROP=D')]), good=dict(form='X:8', chords="I | V", lead="1 1 1 1 | 2 2 2 2 | 1 1 1 1 | 2 2 . . | 1 1 5 3 | 2 2 5 . | 1 1 5 3 | 2 2 5 .", bass="1 1 1 1 | 5, 5, 5, 5, | 1 1 1 1 | . . . . | 1 1 1 1 | 5, 5, 5, 5, | 1 1 1 1 | 5, 5, 5, 5,", idiom='electronic', claims=[('shape', '*', 'free BUILD=X:1-4 DROP=X:5-8')]))
def _(w):
    s = shape(w); low = lambda l: l.role == 'bass' or l.drums and re.search('kick|bd|808', l.name.lower())
    for p in s.of('DROP'):
        if not p.a or any(q.fn == 'DROP' and q.b == p.a for q in s.parts): continue
        h = T(w, p.a) - w.meters[p.a - 1].bar / 2; e = T(w, p.a); act = lambda a, b: {l.of or l.name for l in w.lines if inside(l, a, b)}
        bs = lambda a, b: any(inside(l, a, b) for l in w.lines if low(l)); f = e + w.meters[p.a].bar / 2
        if vol(w, p.a, p.a + 1) - vol(w, p.a - 1, p.a) >= .05 or len(act(h, e)) < len(act(e, f)) or bs(e, f) and not bs(h, e): continue
        yield Hit(h, (), f"{p.name} 之前半小节仍有 {len(act(h, e))} 个声部、低音也没停，落下时没有落差")


# ───────── 规则：贯穿、高潮、段落、结尾 ─────────
WIDE = 'classical counterpoint romantic modal chinese blues pop jazz film latin japanese'


@rule('motif_lost', '开头的动机再没出现过', WIDE, '应当', '十二小节以上的旋律，头四小节里没有一小节在后面以相像的样子（移调、倒影、扩缩一倍、换声部都算）再出现两次', source='Schoenberg《Fundamentals of Musical Composition》；AP CED（动机的重复、移位、倒影）', fix='每句开头用回同一动机，结尾再换',
      exceptions='引子不算开头；通作另由 through_no_thread 查；自由散板、即兴段声明 free', bad=dict(chords=bars(CHP, C4), lead="3 5 3 1 | . [4 6] - 1 | [5 4] [3 1] . 3 | 2 - . [2 1] | . . 5 [3 1] | 6 - [4 1] . | [2 [4 3 2]] 7, - [2 3] | . 3 - 1 | [1 . 2] - 6, . | [. 5] - [[7 6] 5] 4 | . . [7, 2 4] - | 1 [5 . 3 .] . ."), good=dict(chords=CHP, lead=PER))
def _(w):
    s = shape(w); N_ = nb(w); st = next((p.a for p in s.parts if p.fn not in ('INTRO',)), 0) if s.parts else 0
    if N_ - st < 12 or s.type in ('through', 'free', 'loop', 'ground'): return
    fs = [(i, l, f) for i in range(st, N_) for l in {lead(w, i, i + 1)} if l and len(f := feat(w, l, i, 1)) >= 2]
    if len(fs) < 8: return
    al = [(i, f) for i, l, f in fs] + [(i, f) for l in w.lines if not l.drums and l.role != 'pad' for i in range(st, N_) if l is not lead(w, i, i + 1) and len(f := feat(w, l, i, 1)) >= 3]; best = 0
    for i, l, f in [x for x in fs if x[0] < fs[0][0] + 4]:
        hit = set(); bar = w.meters[i].bar; two = {**f}; two = {k * 2: v for k, v in f.items() if k * 2 < bar}; half = {k / 2: v for k, v in f.items()}
        for j, g in al:
            if j == i or j in hit: continue
            if max(alike(f, g), alike(f, g, True)) >= SIM or len(two) >= 3 and alike(two, g) >= .8 or len(half) >= 3 and alike(half, {k: v for k, v in g.items() if k < bar / 2}) >= .8: hit.add(j)
            if len(hit) >= 2: return
        best = max(best, len(hit))
    l = fs[0][1]; yield Hit(T(w, fs[0][0]), (l,), f"头四小节的乐思在后面 {N_ - st - 4} 小节里最多只再出现 {best} 次，听众没有东西可认")


@rule('sequence_too_long', '同一句机械移位四次以上', 'classical romantic modal film pop', '应当', '同一小节（三个音以上）按同一方向、同样的级数连续移位，含原型出现四次以上；半小节的单元六次以上', source='Schoenberg《Fundamentals》；Prout《Musical Form》（模进以三次为限）', fix='第三次改尾，或截半加密',
      exceptions='五度圈模进（低音逐次走四、五度）；对位语汇的插段；极简、电子不查；音阶式练习曲用 allow 说明', bad=dict(chords="I | ii | iii | IV | V | I", lead="1 2 3 1 | 2 3 4 2 | 3 4 5 3 | 4 5 6 4 | 5 4 2 7, | 1 - - ."), good=dict(chords="I | ii | iii | IV | V | I", lead="1 2 3 1 | 2 3 4 2 | 3 4 5 1' | 6 5 4 1 | 5 4 2 7, | 1 - - ."))
def _(w):
    for l in {lead(w, i, min(i + 4, nb(w))) for i in range(0, nb(w), 4)} - {None}:
        done = -1.0
        for div in (1, 2):
            U = []
            for i in range(nb(w)):
                L = w.meters[i].bar / div
                if div == 2 and len(w.meters[i].beats) % 2: continue
                for k in range(div): lo = T(w, i) + k * L; m = inside(l, lo, lo + L); U.append((lo, tuple(round(n.beat - lo, 2) for n in m), [n.dia if n.dia is not None else round(n.midi * 7 / 12) for n in m], [n.midi for n in m]))
            i = 0
            while i < len(U) - 3:
                k = 1; st = None
                while i + k < len(U):
                    a, b = U[i + k - 1], U[i + k]
                    if len(a[1]) < 3 or a[1] != b[1] or len(set(a[2])) < 2: break
                    d = {y - x for x, y in zip(a[2], b[2])}
                    if len(d) != 1 or 0 in d or st is not None and d != st: break
                    st = d; k += 1
                if k >= (4 if div == 1 else 6) and U[i][0] > done and not fifths(w, U[i][0], U[i + k - 1][0]):
                    yield Hit(U[i + 3][0], (l,), f"从 {nm(inside(l, U[i][0], U[i][0] + 1e-3 + .5)[0])} 起，同一个{'小节' if div == 1 else '半小节'}音型原样{'上' if max(st) > 0 else '下'}移了 {k - 1} 次（共 {k} 遍），后面每一遍都猜得到"); done = U[i + k - 1][0]
                i += max(k - 1, 1)


def fifths(w, a, b):
    """这一带和弦根音是否一路走四、五度"""
    h = [x.root for x in chs(w, w.bar_of(a), w.bar_of(b) + 1)]; d = [(y - x) % 12 for x, y in zip(h, h[1:])]
    return len(d) >= 3 and sum(x in (5, 7, 6) for x in d) >= .75 * len(d)


@rule('climax_many', '最高音到处都是', CLR + ' film', '应当', '旋律最高音出现在五个以上内容不同的小节里，且占这些小节的四成以上', source='Schoenberg《Fundamentals》（旋律的顶点）；Toch《The Shaping Forces in Music》', fix='留一两处最高音给高潮，其余降二三度',
      exceptions='音域不超过八度的旋律、内容相同的小节只算一次、分节歌与固定低音', bad=dict(chords=CHP, lead="3 5 1' 1 | 4 1' 4 - | 3 1' 5 3 | 2 - 1' . | 3 5 [1' 5] 1 | 4 1' 4 6 | 2 4 2 5, | 1' - - ."), good=dict(chords=CHP, lead=PER.replace("3 5 3 1 | 4 6 4 - | 2 4 2 7,", "3 5 3 1 | 4 1' 6 4 | 2 4 2 7,")))
def _(w):
    if nb(w) < 8 or shape(w).type in ('strophic', 'ground', 'chaconne', 'loop'): return
    l = lead(w, 0, nb(w))
    if not l: return
    m = top(l); hi, lo = max(n.midi for n in m), min(n.midi for n in m)
    if hi - lo <= 12: return
    u = {}
    for i in range(nb(w)):
        f = feat(w, l, i, 1)
        if f: u.setdefault(tuple(f.items()), (i, max(f.values())))
    b = sorted(i for i, h in u.values() if h >= hi - .01)
    if len(b) >= 5 and len(b) > .4 * len(u): yield Hit(T(w, b[0]), (l,), f"最高音 {nm(max(m, key=lambda n: n.midi))} 在 {len(b)} 个不同的小节里都出现（{'、'.join(str(i + 1) for i in b[:8])}…），没有一处是顶点")


@rule('key_jump', '远关系调之间硬接', CLR, '应当', '相邻两段主音相差一、二或六个半音，前段末和弦既不是新调的 I、V、viio，也不是两调共有的和弦', source='Goetschius；Schoenberg《Structural Functions of Harmony》', fix='末小节放新调的 V7，或插一个连接段',
      exceptions='新段从属和弦开始（自带准备）；变奏、联奏、各自收束的舞曲之间（variations、free、compound）', bad=dict(form='A:4 B:4', chords=C4, lead=T4, keys={'B': 'F# major'}), good=[dict(form='A:4 B:4', chords=C4, lead=T4, keys={'B': 'G major'}), dict(form='A:4 B:4', chords="I | IV | V7 | V/ii", lead=T4, keys={'B': 'D major'})])
def _(w):
    if shape(w).type in ('variations', 'freevariations', 'free', 'compound'): return
    for (la, l0, h0, _), (lb, l1, h1, _) in zip(w.sections, w.sections[1:]):
        a, b = w.bar_of(h0 - 1e-3), w.bar_of(l1); x, y = tonic(w, a), tonic(w, b)
        if min((x - y) % 12, (y - x) % 12) not in (1, 2, 6): continue
        L, F = lastroot(w, a, a + 1), (chs(w, b, b + 1) or [None])[0]
        if not L or F and (F.root - y) % 12 in (7, 11): continue
        pcs = {(L.root + i) % 12 for i in L.iv}; ks = {int(round(p)) % 12 for p in w.keys[b].pcs()}
        if (L.root - y) % 12 in (0, 7, 11) or pcs <= ks: continue
        yield Hit(l1, (), f"{la} 停在 {L}，{lb} 立刻是 {w.keys[b].name}：两边没有共有的和弦，也没有新调的属 {pcn(y + 7)} 作引")


@rule('prime_inherits_key', "带 ' 的段悄悄继承了转调", CLC, '必须', "奏鸣类曲式里的 X'，或没有声明曲式时的最后一段 X'，没有自己的 s.key 而 X 不在主调：调跟着继承过来，曲子回不了家", source='本工具的继承规则（docs/language.md）', fix="为 X' 显式写调；真要留在新调，也写一行 s.key(\"X'\", 调) 表明知情",
      exceptions="写了 s.key 的；回旋、三五部、拱形、分节歌里 B' 本来就和 B 同调", bad=dict(form="A:4 B:4 B':4", chords=C4, lead=T4, keys={'B': 'G major'}), good=dict(form="A:4 B:4 B':4", chords=C4, lead=T4, keys={'B': 'G major', "B'": 'C major'}))
def _(w):
    ty = shape(w).type
    if w.song is None or ty not in ('', 'sonata', 'sonatina', 'sonatarondo'): return
    said = {x.split(':')[0].split('#')[0] for wh, _ in getattr(w.song, '_key', []) for x in str(wh).split()}
    for lab, lo, hi, _ in w.sections if ty else w.sections[-1:]:
        b = lab.rstrip("'")
        if lab != b and lab not in said and b in said and rel(w, w.bar_of(lo)): yield Hit(lo, (), f"{lab} 从 {b} 继承了 {w.key_at(lo).name}，不在主调 {pcn(home(w))}。写 s.key(\"{lab}\", …) 说明是回主调还是留在这里")


@rule('section_empty', '某一段一个音也没有', '*', '必须', '段内没有任何声部发声', source='常识', fix="检查段名（撇号要用直的 '）和 play 的位置", exceptions='两小节以内的静默段；前面的长音延过来的不算空',
      bad=dict(form='A:3 B:5', lead=". | . | . | 1 2 3 4 | 1 - - ."), good=dict(form='A:4 B:5', lead=". | . | . | 1 2 3 4 | 1 - - ."))
def _(w):
    for lab, lo, hi, _ in w.sections:
        a, b = w.bar_of(lo), w.bar_of(hi - 1e-3) + 1
        if (b - a > 2 or b == nb(w)) and not any(n.beat < hi - 1e-6 and n.end > lo + 1e-6 for l in w.lines for n in l.notes): yield Hit(lo, (), f"段 {lab}（{b - a} 小节）没有任何声音" + ("；段名里是弯撇号，会被当成新段" if re.search("[’‘`´′]", lab) else ''))


@rule('plan_missing', '没有声明句法', CLR, '建议', '八小节以上的曲子没有写任何 plan', source='D10：声称什么就核对什么', fix="每段写一行 s.claim(\"plan\", \"A\", \"a4:HC a'4:PAC\")，终止与句式才有得核对", exceptions='自由、循环、通作曲式',
      bad=dict(chords=CHP, lead=PER), good=GP)
def _(w):
    if w.song is not None and nb(w) >= 8 and not phrases(w) and shape(w).type not in ('free', 'loop', 'through'): yield Hit(None, (), "没有一段写了 plan，句子怎么分、停在哪里没人核对")
