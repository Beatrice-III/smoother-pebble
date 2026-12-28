"""生成指令：用规则长出网格谱。全部带种子，返回 P，可继续变形。"""
import numpy as np
from .grid import P, YueError


def _join(cells, per):
    return P(' | '.join(' '.join(cells[i:i + per]) for i in range(0, len(cells), per)))


def walk(bars=4, per=8, lo=1, hi=8, start=5, leap=.2, rest=.15, seed=1, end=1):
    """随机游走旋律：多级进、少跳进，跳后反向回填，落在 end"""
    r = np.random.default_rng(seed); n, last, out = start, 0, []
    for i in range(bars * per):
        if i % per and r.random() < rest: out.append('-' if r.random() < .6 else '.'); continue
        if abs(last) > 2: step = -int(np.sign(last))
        elif r.random() < leap: step = int(r.choice([-4, -3, 3, 4]))
        else: step = int(r.choice([-1, 1, -1, 1, -2, 2]))
        if not lo <= n + step <= hi: step = -step
        n = int(np.clip(n + step, lo, hi)); last = step; out.append(str(n))
    k = max(i for i, c in enumerate(out) if c not in '-.'); out[k] = str(end); out[k + 1:] = ['-'] * (len(out) - k - 1)
    return _join(out, per)


def markov(source, bars=4, order=1, seed=1):
    """学一条旋律的（级数, 时值）接续规律，写出同风格的新句"""
    p = P(source) if isinstance(source, str) else source
    ev = [(int(e.tok.n + 7 * e.tok.oct), e.d) for e in p.query(0) if e.tok.kind != 'tie']
    T = {}
    for i in range(len(ev)): T.setdefault(tuple(ev[(i + j) % len(ev)] for j in range(order)), []).append(ev[(i + order) % len(ev)])
    r = np.random.default_rng(seed); st = tuple(ev[:order]); t, seq = 0, []
    while t < bars:
        x = T[st][r.integers(len(T[st]))]; seq.append((t, min(x[1], bars - t), x[0])); t += x[1]; st = (*st[1:], x)
    return events(seq, bars)


def lsys(axiom, rules, n, table, per=8, bars=None):
    """L 系统：展开 n 代，再按 table 把符号换成网格记号。例 lsys("A",{"A":"AB","B":"A"},5,{"A":"1","B":"[3 5]"})"""
    s = axiom
    for _ in range(n): s = ''.join(rules.get(c, c) for c in s)
    cells = [table[c] for c in s if c in table]; k = bars * per if bars else -(-len(cells) // per) * per
    return _join((cells * (k // max(len(cells), 1) + 1))[:k], per)


def ca(rule=90, bars=4, per=16, hit='x', seed=None):
    """一维元胞自动机：每一代是一小节的打点"""
    r = np.random.default_rng(seed) if seed is not None else None
    c = r.integers(0, 2, per) if r is not None else np.eye(1, per, per // 2, dtype=int)[0]; out = []
    for _ in range(bars):
        out += [hit if x else '.' for x in c]; c = np.array([(rule >> (4 * c[i - 1] + 2 * c[i] + c[(i + 1) % per])) & 1 for i in range(per)])
    return _join(out, per)


def scan(data, lo=1, hi=8, per=8):
    """把任意数列映射成音高轮廓（数据声音化）"""
    a = np.asarray(data, float); d = np.round(lo + (a - a.min()) / (np.ptp(a) or 1) * (hi - lo)).astype(int)
    cells = [str(x) for x in d]; cells += ['-'] * (-len(cells) % per)
    return _join(cells, per)


def row(tones, form='P0', rhythm=None):
    """十二音列。form："P0" "I10" "R3" "RI7"，编号按固定音级（P0 从 C 起，C=0），与 yue.sets、主张 row 同一套。
    必须配 key="C chromatic"；rhythm 至少要有 12 个起音"""
    from .sets import row_form
    p = _join([str(int(x) % 12 + 1) for x in row_form(tones, form)], 12); p.needs = 'chromatic'
    if rhythm is not None: p = p.rhythm(rhythm); p.needs = 'chromatic'
    return p


def search(make, score, n=200):
    """生成 n 个候选 make(seed)，按 score(P) 取最高的一个"""
    return max((make(i) for i in range(n)), key=score)


def events(seq, bars):
    """[(起小节, 占小节, 级数或记号)] → P；网格写不出的自由时值用它。声音照写的时刻走，谱面就近取格（差不过 .07 拍），一个音也不丢"""
    from fractions import Fraction as F
    from .grid import Ev, NOTE, Tok, _Parser
    def q(it, L=4):
        return [Ev(F(t).limit_denominator(960), F(d).limit_denominator(960), _Parser(str(n)).note(), loose=True) for t, d, n in seq]
    return P(_q=q, bars=bars)
