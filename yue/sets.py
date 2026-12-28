"""音级集合与音列的工具：集合类名（Forte 编号）、包含、补集、Z 伙伴、对称、共同音；音列的 48 式、组合性、派生、不变片段；有限移位；分音。

from yue.sets import *
  forte([0,1,4,6]) → "4-Z15"      set_class("4-Z15") → (0,1,4,6)      z_partner("4-Z15") → "4-Z29"
音级 0=C … 10=t 11=e。原型按 Rahn/Straus；Forte 原书只有 5-20 6-Z29 6-31 7-18 7-20 8-26 六类写法不同，两种写法都认。
"""
import itertools, math, re
from .grid import YueError
from .theory import Row, interval_vector, prime_form, scale

_T = {   # 每个基数按 Forte 编号次序排列的原型；用 prime_form 穷举 4095 个集合核对过，一个不漏
    3: "012 013 014 015 016 024 025 026 027 036 037 048",
    4: "0123 0124 0134 0125 0126 0127 0145 0156 0167 0235 0135 0236 0136 0237 0146 0157 0347 0147 0148 0158 0246 0247 0257 0248 0268 0358 0258 0369 0137",
    5: "01234 01235 01245 01236 01237 01256 01267 02346 01246 01346 02347 01356 01248 01257 01268 01347 01348 01457 01367 01568 01458 01478 02357 01357 02358 02458 01358 02368 01368 01468 01369 01469 02468 02469 02479 01247 03458 01258",
    6: "012345 012346 012356 012456 012367 012567 012678 023457 012357 013457 012457 012467 013467 013458 012458 014568 012478 012578 013478 014589 023468 012468 023568 013468 013568 013578 013469 013569 023679 013679 014579 024579 023579 013579 02468t 012347 012348 012378 023458 012358 012368 012369 012568 012569 023469 012469 012479 012579 013479 014679",
    7: "0123456 0123457 0123458 0123467 0123567 0123478 0123678 0234568 0123468 0123469 0134568 0123479 0124568 0123578 0124678 0123569 0124569 0145679 0123679 0125679 0124589 0125689 0234579 0123579 0234679 0134579 0124579 0135679 0124679 0124689 0134679 0134689 012468t 013468t 013568t 0123568 0134578 0124578",
    8: "01234567 01234568 01234569 01234578 01234678 01235678 01234589 01234789 01236789 02345679 01234579 01345679 01234679 01245679 01234689 01235789 01345689 01235689 01245689 01245789 0123468t 0123568t 0123578t 0124568t 0124678t 0134578t 0124578t 0134679t 01235679",
    9: "012345678 012345679 012345689 012345789 012346789 01234568t 01234578t 01234678t 01235678t 01234679t 01235679t 01245689t"}
_H = "0123456789te"
show = lambda s: "(" + "".join(_H[int(x) % 12] for x in s) + ")"
CLASSES, NAMES = {}, {}
for _c, _s in _T.items():
    _fs = [tuple(_H.index(x) for x in w) for w in _s.split()]
    for _i, _f in enumerate(_fs, 1):
        _z = sum(interval_vector(g) == interval_vector(_f) for g in _fs) > 1
        _n = f"{_c}-{'Z' if _z else ''}{_i}"; CLASSES[_n] = _f; NAMES[_f] = _n


def set_class(x):
    """集合类的任何写法 → 原型：[0,1,4,6]、"0146"、"(0,1,4,6)"、"{0,1,4,6}"、"4-Z15"、"4-15"、"014t" """
    if not isinstance(x, str): v = [int(y) for y in x]
    else:
        t = x.strip().strip("()[]{}").strip(); m = re.fullmatch(r"(\d+)\s*-\s*[Zz]?\s*(\d+)", t)
        if m:
            f = CLASSES.get(f"{m[1]}-{m[2]}") or CLASSES.get(f"{m[1]}-Z{m[2]}")
            if not f: raise YueError(f"没有编号 {x} 的集合类；{m[1]} 音的有 {sum(k.startswith(m[1] + '-') for k in CLASSES)} 类")
            return f
        ws = re.split(r"[,\s]+", t) if re.search(r"[,\s]", t) else list(t)
        try: v = [{"t": 10, "a": 10, "e": 11, "b": 11}[w.lower()] if w.lower() in ("t", "a", "e", "b") else int(w) for w in ws]
        except (ValueError, KeyError): raise YueError(f"集合“{x}”认不出，写成 0146、0,1,4,6 或 4-Z15") from None
    if not v: raise YueError("集合是空的")
    return tuple(prime_form(v))


def forte(x):
    """→ Forte 编号；一两个音或十音以上直接写原型"""
    f = set_class(x); return NAMES.get(f, show(f))


def z_partner(x):
    f = set_class(x); v = interval_vector(f)
    return next((n for n, g in CLASSES.items() if len(g) == len(f) and g != f and interval_vector(g) == v), None)


def complement(pcs): return [x for x in range(12) if x not in {int(p) % 12 for p in pcs}]
def multiply(pcs, k): return [int(p) * k % 12 for p in pcs]                       # M5：半音列 ↔ 四度圈；M7 = M5 后倒影


def contains(big, small):
    """集合类包含：small 的某个移位或倒影完全落在 big 里"""
    b, s = set(set_class(big)), set_class(small)
    return any({(k + i * x) % 12 for x in s} <= b for k in range(12) for i in (1, -1))


def subclasses(x, n):
    """x 的 n 音子集各属哪类、各有几个"""
    out = {}
    for c in itertools.combinations(set_class(x), n): k = forte(c); out[k] = out.get(k, 0) + 1
    return out


def symmetry(pcs):
    """(使集合不变的移位数, 使集合不变的倒影数)；不同的移位/倒影形式共 24 / 两数之和 个"""
    s = {int(p) % 12 for p in pcs}
    return sum({(x + n) % 12 for x in s} == s for n in range(12)), sum({(n - x) % 12 for x in s} == s for n in range(12))


def transpositions(pcs):
    """这个音阶/集合有几个不同的移位；少于 12 就是有限移位"""
    return 12 // symmetry(pcs)[0]


def common_tones(pcs, op):
    """op="T3" 或 "T5I"：变换后与原集合共有几个音级"""
    m = re.fullmatch(r"[Tt](\d+)([Ii]?)", op)
    if not m: raise YueError(f"变换“{op}”写成 T3 或 T5I")
    s, n = {int(p) % 12 for p in pcs}, int(m[1])
    return len(s & {(n - x if m[2] else x + n) % 12 for x in s})


# —— 音列 ——
def series(x):
    """音列的任何写法 → 音级表："0 1 6 7 t e 5 4 3 2 9 8"、"E F G Db …"、[0,1,…]；不要求正好 12 个"""
    if isinstance(x, Row): return list(x.row)
    if not isinstance(x, str): v = [int(y) % 12 for y in x]
    else:
        ws = re.split(r"[,\s\-–|]+", x.strip()) if re.search(r"[,\s]", x.strip()) else list(x.strip()); v = []
        for w in ws:
            m = re.fullmatch(r"([A-G])([#b]*)", w)
            if m: v.append((dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)[m[1]] + m[2].count("#") - m[2].count("b")) % 12)
            elif w in ("t", "e") or w.isdigit() and int(w) < 12: v.append({"t": 10, "e": 11}.get(w) if w in "te" else int(w))
            else: raise YueError(f"音列里的“{w}”认不出；写 0–11（10=t、11=e）或音名")
    if len(v) < 3: raise YueError("音列至少 3 个音")
    if len(set(v)) != len(v): raise YueError(f"音列里 {show(sorted({p for p in v if v.count(p) > 1}))} 出现了不止一次")
    return v


def row_forms(r):
    """→ {名: 音级表}，只留互不相同的形式。Pn、In 从音级 n 开始，Rn、RIn 在音级 n 结束"""
    r = series(r); out = {}
    for kind in ("P", "R", "I", "RI"):
        for n in range(12):
            f = [(n + (x - r[0]) * (-1 if "I" in kind else 1)) % 12 for x in r]
            if "R" in kind: f = f[::-1]
            if f not in out.values(): out[f"{kind}{n}"] = f
    return out


def row_form(r, name):
    m = re.fullmatch(r"(RI|P|I|R)(\d{1,2})", str(name).strip().upper())
    if not m or int(m[2]) > 11: raise YueError(f"音列形式“{name}”写成 P0–P11、I0–I11、R0–R11、RI0–RI11")
    r = series(r); f = [(int(m[2]) + (x - r[0]) * (-1 if "I" in m[1] else 1)) % 12 for x in r]
    return f[::-1] if "R" in m[1] else f


def combinatorial(r):
    """与 P（原列本身）六音组合的形式：两列同位的前、后六音各凑满十二音"""
    r = series(r); return [n for n, f in row_forms(r).items() if len(r) == 12 and not set(f[:6]) & set(r[:6])]


def segments(r, n): r = series(r); return [r[i:i + n] for i in range(0, len(r), n)]
def derived(r, n):
    """能否看成由一个 n 音集合派生：各段同类则给出类名，否则 None"""
    c = {forte(x) for x in segments(r, n)}; return c.pop() if len(c) == 1 and 12 % n == 0 else None


def invariants(r, n):
    """与 P 共有 n 音片段（作为集合）的形式：{形式: [片段]}"""
    r = series(r); mine = {frozenset(r[i:i + n]) for i in range(len(r) - n + 1)}; out = {}
    for k, f in row_forms(r).items():
        s = [show(sorted(x)) for x in {frozenset(f[i:i + n]) for i in range(len(f) - n + 1)} & mine]
        if s and f != r: out[k] = sorted(s)
    return out


# —— 有限移位调式 ——
MLT = {"1": "whole_tone", "2": "diminished_hw", "3": "messiaen3", "4": "messiaen4", "5": "messiaen5", "6": "messiaen6", "7": "messiaen7"}


def mlt(name):
    """梅西安 1–7，或任何音阶名 → 音级集（从 0 起）；不是有限移位的报错"""
    s = scale(MLT.get(str(name), str(name))); v = sorted({round(x) % 12 for x in s.steps})
    if any(abs(x - round(x)) > .01 for x in s.steps) or transpositions(v) == 12: raise YueError(f"“{name}”有 12 个不同的移位，不是有限移位调式")
    return v


# —— 分音 ——
def partial(n, stretch=1.0):
    """第 n 分音比基音高多少半音（stretch>1 为拉伸的非谐频谱）"""
    return 12 * stretch * math.log2(n)
def partial_cents(n):
    """第 n 分音离最近的平均律半音差多少音分：5 → -14，7 → -31，11 → -49，13 → +41"""
    x = partial(n); return round((x - round(x)) * 100, 1)
