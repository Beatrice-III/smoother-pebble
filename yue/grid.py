"""网格记谱：一行字 → 按比例落在小节里的事件。小节天然不会多拍少拍，格数不合拍号会报错。

小节用 | 分开（|| 同时表示乐句结束），一小节里的各格均分这一小节：
  .  休止      -  延续上一格（可跨小节、跨 + 的接缝、跨段）    %  整小节照抄上一小节
  [a b]  把一格再均分      (a c)  同时发声      <a b>  每循环一遍换一个
音：1..7 当前调的级数（1=主音）  #4 b7 临时升降  1' 5, 高/低八度
    h1 h3 h5 h7 h9 当前和弦的几度音，h0 和弦的低音   v1 v2 v3 本轨排列里从低到高第几个声音
    >h1 >x 下一个和弦的音、整个排列   F#4 绝对音高（中立音 Bqb3、Fqs4）   x 触发（鼓=打一下，和弦轨=整个和弦）  X 重音  o 幽灵音
后缀：@n 占 n 格   *n 本格内重复 n 次   (k,n) 欧几里得   ?0.3 三成概率不响
    ! 重音   ~ 连到下一音   / 滑到下一音   {名字 参数; 名字 参数} 演奏法
    {breath} 这个音之后换一口气，下一音起是新的一句（小节中间也能写；|| 只能在小节线上）
"""
from dataclasses import dataclass, field, replace
from fractions import Fraction as F
from bisect import bisect_right
import re

BREATH = {'breath', '换气', '气口', '呼吸'}


class YueError(ValueError):
    """写谱有误。引擎里所有报错都属于这一类"""


@dataclass
class Tok:
    kind: str                 # deg 级数 | h 几度音 | v 排列音 | abs 绝对 | x 触发 | chord | tie 开头的延续，等着接前面的音
    n: float = 0
    acc: float = 0.0          # 半音升降
    oct: int = 0
    nxt: bool = False         # 取下一个和弦
    vel: str = ''             # '' | 'X' | 'o'
    text: str = ''
    ops: tuple = ()           # 落到具体调上才算的变形：('up',n) ('by',几度步数,半音) ('inv',轴（级数、音名或 Tok）,是否半音精确) ('ans',…)


@dataclass
class Ev:
    t: F                      # 小节为单位
    d: F
    tok: Tok
    marks: list = field(default_factory=list)
    slur: bool = False
    glide: bool = False
    prob: float = 1.0
    phrase: int = 0
    stack: int = 0
    motif: tuple = ()         # (动机名, 第几个音, 经过的变形)
    voice: int = 0            # 叠起来的第几条（[P1, P2]、&）
    loose: bool = False       # 自由时值（gen.events）：起止不在格子上，声音照写的走，谱面就近取格


NOTE = re.compile(r"(?P<nx>>?)(?P<acc>[#b]*)(?P<core>[hv]-?\d+|[A-G](?:qs|qb|#|b)*-?\d|\d{1,2}|[xXo])(?P<oct>['’,]*)")
PC = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
IVL = {1: 0, 2: 2, 3: 4, 4: 5, 5: 7, 6: 9, 7: 11, 8: 12}


def note_num(name):
    """音名 → MIDI。qb、qs = 降、升四分之一音（Bqb3 = 58.5）"""
    m = re.fullmatch(r"([A-Ga-g])((?:qs|qb|#|b)*)(-?\d)", str(name))
    if not m: raise YueError(f"音名“{name}”认不出，要写成 C4、F#3、Bb2、Eqb4（降四分之一音）这样")
    a = re.findall(r"qs|qb|#|b", m[2]); v = 12 * (int(m[3]) + 1) + PC[m[1].upper()] + sum({'#': 1, 'b': -1, 'qs': .5, 'qb': -.5}[x] for x in a)
    return int(v) if v == int(v) else v


def interval_of(x):
    """"P5" "-m3" "A4" "M9" → (音级步数, 半音)；数字 = 半音（不带拼写）"""
    if isinstance(x, (int, float)): return None, float(x)
    m = re.fullmatch(r"([+-]?)([PMmAd])(\d+)", str(x))
    if not m: raise YueError(f"音程“{x}”认不出，写成 P5、m3、-M2、A4，或直接给半音数")
    n = int(m[3]); base = IVL[(n - 1) % 7 + 1] + 12 * ((n - 1) // 7); perf = (n - 1) % 7 + 1 in (1, 4, 5)
    if (m[2] == 'P') != perf and m[2] in 'PMm': raise YueError(f"没有“{x}”这种音程：一、四、五、八度用 P，二、三、六、七度用 M/m")
    st = base + {'P': 0, 'M': 0, 'm': -1, 'A': 1, 'd': -1 if perf else -2}[m[2]]; s = -1 if m[1] == '-' else 1
    return s * (n - 1), float(s * st)


def euclid(k, n, rot=0):
    """k 个点尽量均匀铺在 n 格里，第一格有点；rot 左移几格"""
    if not 0 < k <= n: raise YueError(f"欧几里得 ({k},{n}) 要求 0 < k ≤ n")
    a, b = [[1]] * k, [[0]] * (n - k)                    # Bjorklund；与 Toussaint 2005 的表逐条核对过
    while b:
        m = min(len(a), len(b)); a, b = [x + y for x, y in zip(a, b)], a[m:] + b[m:]
        if len(b) < 2: break
    out = [bool(x) for g in a + b for x in g]
    return out[rot % n:] + out[:rot % n]


def parse_marks(s):
    out = []
    for part in str(s).split(';'):
        w = part.split()
        if not w: continue
        m = re.fullmatch(r"([+-]\d+(?:\.\d+)?)c", w[0])
        if m: out.append(('cents', [float(m[1])])); continue
        args = []
        for a in w[1:]:
            try: args.append(float(a))
            except ValueError: args.append(a)
        out.append((w[0], args))
    return out


class _Parser:
    def __init__(self, text, chord=False):
        self.s, self.i, self.chord = text, 0, chord

    def err(self, msg):
        a = max(0, self.i - 12)
        raise YueError(f"{msg}\n    位置：…{self.s[a:self.i]}⟪{self.s[self.i:self.i+12]}⟫")

    def ws(self):
        while self.i < len(self.s) and self.s[self.i].isspace(): self.i += 1

    def steps(self, end):
        """返回 [(权重, 节点)]"""
        out = []
        while True:
            self.ws()
            if self.i >= len(self.s):
                if end: self.err(f"缺少“{end}”")
                return out
            c = self.s[self.i]
            if end and c == end: self.i += 1; return out
            if c in ')]}': self.err(f"多出一个“{c}”")
            new = self.step()
            if out and out[-1][1][0] == 'rest' and new[0][1][0] == 'hold': self.err("休止后面不能写延续“-”；继续休止写“.”")
            out += new

    def step(self):
        c = self.s[self.i]
        if c in '.-':
            self.i += 1; w = self.weight()
            return [(w, ('rest' if c == '.' else 'hold',))]
        if c == '~' and (self.i + 1 >= len(self.s) or self.s[self.i + 1].isspace()): self.err("休止写“.”，延续写“-”；“~”是贴在音后面的连音记号")
        if c == '[':
            self.i += 1; node = ('group', self.steps(']'))
            if not node[1]: self.err("空的 [ ]")
        elif c == '<':
            self.i += 1; node = ('alt', self.steps('>'))
            if len(node[1]) < 2: self.err("< > 里至少两项，每循环一遍换下一项")
        elif c == '(':
            self.i += 1; node = ('stack', self.steps(')'))
        elif self.chord:
            m = re.compile(r"[^\s\[\]|@*<>]+").match(self.s, self.i)
            if not m: self.err("这里应当是和弦名")
            self.i = m.end(); node = ('note', Tok('chord', text=m[0]))
        else: node = ('note', self.note())
        node, w, tail = self.suffix(node)
        return [(w, node)] + tail

    def note(self):
        m = NOTE.match(self.s, self.i)
        if not m: self.err("认不出的写法。音写 1–7、h1、v1、C4 或 x；休止写 .；延续写 -")
        core = m['core']
        if core == '0': self.err("0 不是音级。休止写“.”；主音下方一级写“7,”")
        if core[0] == 'v' and int(core[1:]) < 1: self.err("排列音从 v1（最低）数起")
        if core[0] == 'h' and not (core[1:].lstrip('-').isdigit() and 0 <= int(core[1:]) <= 13): self.err("和弦的几度音写 h1 h3 h5 h7 h9 h11 h13，h0 是和弦低音，h8 是高八度根音")
        self.i = m.end()
        acc = m['acc'].count('#') - m['acc'].count('b')
        octv = m['oct'].count("'") + m['oct'].count('’') - m['oct'].count(',')
        if self.i < len(self.s) and self.s[self.i].isalnum(): self.err("两个音之间要有空格（同时发声写 (1 3 5)）")
        if m['nx'] and core[0] not in 'hvx': self.err("“>”取下一个和弦，后面跟 h、v 或 x，如 >h1、>x")
        if core[0] in 'hv': return Tok(core[0], int(core[1:]), acc, octv, bool(m['nx']))
        if core in 'xXo': return Tok('x', 0, 0, octv, bool(m['nx']), {'X': 'X', 'o': 'o'}.get(core, ''))
        if core[0] in PC: return Tok('abs', note_num(core), acc, octv, text=core)
        return Tok('deg', int(core), acc, octv)

    def weight(self):
        m = re.compile(r"@(\d+(?:\.\d+)?|\.\d+)").match(self.s, self.i)
        if not m: return F(1)
        self.i = m.end(); w = F(m[1])
        if w <= 0: self.err("@ 后面的格数要大于 0")
        return w

    def suffix(self, node):
        marks, slur, glide, prob, w, tail = [], False, False, 1.0, F(1), []
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == '!': marks.append(('accent', [])); self.i += 1
            elif c == '~': slur = True; self.i += 1
            elif c == '/': glide = True; self.i += 1
            elif c == '{':
                j = self.s.find('}', self.i)
                if j < 0: self.err("缺少“}”")
                marks += parse_marks(self.s[self.i + 1:j]); self.i = j + 1
            elif c == '@':
                if not re.match(r"@\.?\d", self.s[self.i:]): self.err("@ 后面要跟格数")
                w = self.weight()
            elif c == '*':
                m = re.compile(r"\*(\d+)").match(self.s, self.i)
                if not m or int(m[1]) < 1: self.err("* 后面要跟次数，如 x*4")
                self.i = m.end(); node = ('group', [(F(1), node)] * int(m[1]))
            elif c == '?':
                m = re.compile(r"\?(0?\.\d+)?").match(self.s, self.i); self.i = m.end()
                prob = 1 - float(m[1] or .5)
            elif c == '(':
                m = re.compile(r"\((\d+),\s*(\d+)(?:,\s*(\d+))?\)").match(self.s, self.i)
                if not m: self.err("欧几里得节奏写成 x(3,8) 或 x(3,8,2)；两个音同时发声中间要空格")
                self.i = m.end()
                node = ('group', [(F(1), node if h else ('rest',)) for h in euclid(int(m[1]), int(m[2]), int(m[3] or 0))])
            elif c == '-':
                while self.i < len(self.s) and self.s[self.i] == '-': tail.append((F(1), ('hold',))); self.i += 1
                break
            elif c.isspace() or c in ')]>|': break
            else: self.err("这个后缀认不出")
        if (slur or glide) and node[0] in ('note', 'stack') and any(m[0] in BREATH for m in marks): self.err("~、/ 要连到下一音，{breath} 要断开换气，同一个音上只能写一个")
        if marks or slur or glide or prob < 1: node = ('mod', node, marks, slur, glide, prob)
        return node, w, tail


def _emit(steps, t, d, it, ph, out, last):
    tot = sum((w for w, _ in steps), F(0))
    if not tot: return last
    for w, node in steps:
        dd = d * w / tot
        last = _node(node, t, dd, it, ph, out, last); t += dd
    return last


def _node(node, t, d, it, ph, out, last):
    k = node[0]
    if k == 'rest': return []
    if k == 'hold':
        if last is None: e = Ev(t, d, Tok('tie'), phrase=ph); out.append(e); return [e]      # 整条以“-”开头：留给接缝去接
        if last == (): raise YueError("( ) 里的声部不能以“-”开头；要一个声部延续、另一个动，写成两条 [P1, P2]")
        if not last: raise YueError(f"第 {int(t) + 1} 小节有个“-”前面是休止，没有音可延续；继续休止写“.”")
        for e in last: e.d += d
        return last
    if k == 'note':
        e = Ev(t, d, replace(node[1]), phrase=ph); out.append(e); return [e]
    if k == 'group': return _emit(node[1], t, d, it, ph, out, last)
    if k == 'alt': return _node(node[1][it % len(node[1])][1], t, d, it, ph, out, last)
    if k == 'stack':
        new = []
        for i, (_, n) in enumerate(node[1]):
            a = len(out); new += _node(n, t, d, it, ph, out, ())
            for e in out[a:]: e.stack = i
        return new
    if k == 'mod':
        a = len(out); last = _node(node[1], t, d, it, ph, out, last)
        end = max((e.t for e in out[a:]), default=t) if node[1][0] == 'group' else None   # 贴在 [ ] 后的连/滑只管组内
        tail = max((e.t for e in out[a:]), default=t); keep = [m for m in node[2] if m[0] not in BREATH]                  # 气口在一组的末尾，不是每个音后面
        for e in out[a:]:
            e.marks = e.marks + (node[2] if e.t == tail else keep); e.prob *= node[5]
            if e.t != end: e.slur |= node[3]; e.glide |= node[4]
        return last


GRID = re.compile(r"[xXo.\-\s]+")


def parse(text, chord=False):
    """→ (每小节的 (步骤, 乐句号) 列表, 每小节格数)"""
    bars, counts, ph = [], [], 0
    if '||' in text and chord: text = text.replace('||', '|')
    pieces = re.split(r"(\|\|?)", text.strip().strip('|'))
    for i in range(0, len(pieces), 2):
        raw = pieces[i].strip()
        if not raw: raise YueError(f"第 {len(bars)+1} 小节是空的；休止一小节写“.”。原文：{text[:60]}")
        if raw == '%':
            if not bars: raise YueError("第一小节不能写 %（没有上一小节可抄）")
            bars.append((bars[-1][0], ph)); counts.append(counts[-1])
        else:
            if not chord and GRID.fullmatch(raw): raw = ' '.join(raw.replace(' ', ''))
            st = _Parser(raw, chord).steps(None)
            bars.append((st, ph)); counts.append(sum((w for w, _ in st), F(0)))
        if i + 1 < len(pieces) and pieces[i + 1] == '||': ph += 1
    return bars, counts


def _has_alt(st): return any(n[0] == 'alt' or (n[0] in ('group', 'stack') and _has_alt(n[1])) or (n[0] == 'mod' and _has_alt([(1, n[1])])) for _, n in st)


def dur_bars(x, L):
    """时值 → 小节数。数字 = 小节；"1/8" "1/4." = 八分音符、附点四分 """
    if isinstance(x, str):
        m = re.fullmatch(r"(\d+)/(\d+)(\.?)", x.strip())
        if not m: raise YueError(f"时值“{x}”写成 \"1/8\"、\"1/4.\"；按小节算就给数字")
        return F(int(m[1]), int(m[2])) * 4 * (F(3, 2) if m[3] else 1) / F(L).limit_denominator(64)
    return F(x).limit_denominator(192)


def join(a, b, seam, src=''):
    """把 b 接在 a 后面。b 以“-”开头时，接到 a 里正好响到接缝的音上；接不上就报错。叠了几条的各接各的"""
    ties = [e for e in b if e.tok.kind == 'tie' and e.t == seam]
    if not ties: return a + b
    end = [e for e in a if e.t + e.d == seam]; many = len({e.voice for e in b}) > 1
    for x in ties:
        hit = [e for e in end if e.voice == x.voice] if many and len({e.voice for e in a}) > 1 else end
        if not hit: raise YueError(f"“{src[:40]}”以“-”开头，但前一条在接缝处是休止，没有音可延续；要休止写“.”（如 [. 6]）")
        for e in hit: e.d = max(e.d, x.t + x.d - e.t); e.slur |= x.slur; e.glide |= x.glide
    return a + [e for e in b if not any(e is x for x in ties)]


def _breathes(e): return any(m[0] in BREATH for m in e.marks)


def _int(x, what):
    if x != int(x): raise YueError(f"{what} 只收整数，收到 {x}；移半音用 .by(半音数或 \"m3\")")
    return int(x)


class P:
    """乐思：可以拼接、叠加、变形。query(第几遍, 小节长) → 事件，时间单位是小节。
    P("…", name="hook")：起名之后，它和它的一切变形都记着出处，验收单会统计动机怎么发展。"""
    meter = feel = voicing = None          # comp() 之类带来的约束
    needs = None                           # 要求的调（十二音列要半音阶）

    def __init__(self, text=None, name=None, *, _q=None, bars=None, counts=None, src=''):
        if text is not None:
            pb, self.counts = parse(text); self.bars = len(pb); self.src = text; self.alts = any(_has_alt(st) for st, _ in pb)

            def q(it, L=4):
                out, last = [], None
                for i, (st, ph) in enumerate(pb):
                    try: last = _emit(st, F(i), F(1), it, ph, out, last)
                    except YueError as e: raise YueError(f"{e}。原文：{text[:60]}") from None
                if cuts := sorted({e.t + e.d for e in out if _breathes(e)}):      # 气口之后是新的一句
                    for e in out: e.phrase += bisect_right(cuts, e.t)
                if name:
                    for i, e in enumerate(e for e in out if e.tok.kind != 'tie'): e.motif = (name, i, '')
                return out
            self.query = q
        else: self.query, self.bars, self.counts, self.src, self.alts = _q, bars, counts, src, False
        self.name = name

    def _new(self, q, bars=None, counts='same'):
        p = P(_q=q, bars=self.bars if bars is None else bars, counts=self.counts if counts == 'same' else counts, src=self.src)
        for k in ('meter', 'feel', 'voicing', 'needs', 'alts', 'name'): setattr(p, k, getattr(self, k))
        return p

    def _map(self, fn, bars=None, counts='same', tag=''):
        def q(it, L=4):
            es = [replace(e, tok=replace(e.tok), marks=list(e.marks)) for e in self.query(it, L)]
            for e in es:
                if e.motif and tag: e.motif = (*e.motif[:2], (e.motif[2] + ' ' + tag).strip())
            return fn(es, L)
        return self._new(q, bars, counts)

    # —— 拼接 / 叠加 ——
    def _cells(self):
        """每小节写了几格，用来核对拍号；说不清的那几小节是 None"""
        n = self.bars if not isinstance(self.bars, str) and self.bars == int(self.bars) else 0
        return list(self.counts) if self.counts and len(self.counts) == n else [None] * int(n)

    def _then(self, o, new):
        """接上 o；new = 另起一句（写了 {breath} 的地方总要断）"""
        o = pat(o); n = self.bars

        def q(it, L=4):
            a = self.query(it, L); k = max((e.phrase for e in a), default=-1) + 1
            if a and not new: k -= not any(_breathes(e) and e.t + e.d > max(x.t for x in a) for e in a)
            b = o.query(it, L); k -= min((e.phrase for e in b), default=0)
            return join(a, [replace(e, t=e.t + n, phrase=e.phrase + k) for e in b], n, o.src)
        p = self._new(q, n + o.bars, self._cells() + o._cells() or None); p.alts = self.alts or o.alts; return p

    def __add__(self, o): return self._then(o, True)          # 像 ||：另起一句
    def __or__(self, o): return self._then(o, False)          # 像 |：仍是同一句
    def __radd__(self, o): return pat(o) + self
    def __ror__(self, o): return pat(o) | self
    def __rand__(self, o): return pat(o) & self

    def __mul__(self, n):
        """重复 n 遍；里面的 < > 逐遍轮换"""
        n = _int(n, '重复次数'); b = self.bars

        def q(it, L=4):
            out, k = [], 0
            for j in range(n):
                es = self.query(it * n + j, L); new = [replace(e, t=e.t + j * b, phrase=e.phrase + k) for e in es]
                out = join(out, new, j * b, self.src) if j else new
                k += max((e.phrase for e in es), default=0) + 1
            return out
        return self._new(q, b * n, self.counts * n if self.counts else None)

    def __and__(self, o):
        o = pat(o); n = max(self.bars, o.bars)

        def tile(p, it, L): return [replace(e, t=e.t + j * p.bars) for j in range(int(-(-n // p.bars))) for e in p.query(it, L) if e.t + j * p.bars < n]
        def q(it, L=4):
            a = tile(self, it, L); k = max((e.voice for e in a), default=-1) + 1
            return a + [replace(e, voice=e.voice + k) for e in tile(o, it, L)]
        return self._new(q, n, None)

    # —— 音高变形 ——
    def _op(self, op, tag):
        def f(es, L):
            for e in es:
                if e.tok.kind in ('x', 'tie'): continue
                if e.tok.kind != 'deg' and op[0] in ('up', 'inv', 'ans') and not (op[0] == 'up' and e.tok.kind == 'v'):
                    raise YueError(f".{ {'up': 'up', 'inv': 'inv', 'ans': 'answer'}[op[0]]} 只对级数有意义；{'绝对音高' if e.tok.kind == 'abs' else '和弦音 ' + e.tok.kind}用 .by(\"音程\") 或 .oct")
                if e.tok.kind == 'v': e.tok.n += op[1]
                else: e.tok.ops = e.tok.ops + (op,)
            return es
        return self._map(f, tag=tag)

    def up(self, n):
        """沿本调的音阶移 n 级（模进、平行三度）；五声里 3 上一级就是 5。v 音则移 n 个排列音"""
        n = _int(n, '.up'); return self._op(('up', n), f'移{n:+d}级') if n else self

    def by(self, interval):
        """精确移一个音程："P5" "-m3"（拼写正确、性质不变），或半音数（可带小数）"""
        k, st = interval_of(interval); return self._op(('by', k, st), f'移{interval}')

    def oct(self, n):
        n = _int(n, '.oct')

        def f(es, L):
            for e in es: e.tok.oct += n
            return es
        return self._map(f, tag=f'八度{n:+d}' if n else '')

    def inv(self, axis=None, exact=False):
        """倒影，默认以第一个音为轴。沿音阶对称（轴写级数）；exact=True 按半音精确对称，绝对音名也行（轴写级数或音名，如 "A4"）"""
        if isinstance(axis, str): axis = int(axis) if axis.isdigit() else Tok('abs', note_num(axis), text=axis)
        elif axis is not None: axis = _int(axis, '.inv 的轴')

        def f(es, L):
            ax = axis if axis is not None else next((replace(e.tok) for e in es if e.tok.kind in ('deg', 'abs')), None)
            for e in es:
                if e.tok.kind in ('x', 'tie'): continue
                if e.tok.kind not in ('deg', 'abs'): raise YueError(".inv 只对级数和音名有意义，和弦音（h、v）没有倒影")
                if not exact and (e.tok.kind == 'abs' or isinstance(ax, Tok) and ax.kind == 'abs'): raise YueError("绝对音名没有音阶可沿，倒影要按半音精确算：.inv(轴, exact=True)")
                e.tok.ops = e.tok.ops + (('inv', ax, exact),)
            return es
        return self._map(f, tag='倒影')

    def answer(self, kind='real', head=0):
        """赋格答句。real：整体精确上五度；tonal：前 head 个音里 5 答 1、1 答 5，其余上五度"""
        if kind not in ('real', 'tonal'): raise YueError("answer 只有 real（真答）和 tonal（守调）")
        if kind == 'tonal' and head < 1: raise YueError("守调答句要给 head=主题头有几个音")

        def f(es, L):
            for i, e in enumerate(e for e in es if e.tok.kind != 'tie'):
                if e.tok.kind == 'x': continue
                if e.tok.kind != 'deg' and (kind == 'tonal' or e.tok.kind != 'abs'): raise YueError(f".answer(\"{kind}\") 要用级数写的主题" + ("；绝对音名只能真答" if e.tok.kind == 'abs' else ''))
                e.tok.ops = e.tok.ops + (('ans', kind == 'tonal' and i < head) if e.tok.kind == 'deg' else ('by', 4, 7.0),)
            return es
        return self._map(f, tag='守调答' if kind == 'tonal' else '真答')

    # —— 时间变形 ——
    def rev(self):
        """逆行"""
        n = self.bars

        def f(es, L):
            if any(e.tok.kind == 'tie' for e in es): raise YueError("以“-”开头的谱倒过来没有意义；先和前一条相加再 .rev()")
            for e in es: e.t = n - e.t - e.d; e.slur = e.glide = False
            return sorted(es, key=lambda e: (e.t, e.stack))
        return self._map(f, counts=self.counts[::-1] if self.counts else None, tag='逆行')

    def aug(self, k=2):
        """时值放大 k 倍（k<1 为缩小）"""
        k = F(k).limit_denominator(64); nb = self.bars * k
        if k <= 0: raise YueError(".aug 的倍数要大于 0")
        if nb.denominator != 1: raise YueError(f"{self.bars} 小节乘 {k} 不是整小节，先用 * 重复凑整")

        def f(es, L):
            for e in es: e.t *= k; e.d *= k
            return es
        c = self._cells(); return self._map(f, bars=int(nb), counts=[c[int(j / k)] for j in range(int(nb))] if c else None, tag=f'时值×{k}')      # 格数照原来那一小节核对

    def span(self, x):
        """整条占 x 小节再循环（x 可为 3/4、15/16，或 "3/8" 这样的时值）：复节拍、相位音乐"""
        def q(it, L=4):
            k = dur_bars(x, L) / self.bars; es = self.query(it, L)
            for e in es: e.t *= k; e.d *= k
            return es
        p = self._new(q, x if isinstance(x, str) else F(x).limit_denominator(192), None); return p

    def shift(self, x):
        """整体错后 x（小节数或 "1/8"），循环绕回：错位、相位"""
        n = self.bars

        def f(es, L):
            d = dur_bars(x, L)
            for e in es: e.t = (e.t + d) % n
            return sorted(es, key=lambda e: (e.t, e.stack))
        return self._map(f)

    def delay(self, x):
        """前面空出 x 小节再开始，不绕回：卡农的后一声部"""
        x = _int(x, '.delay')
        return P(' | '.join(['.'] * x)) + self if x else self

    def cut(self, a, b):
        """取第 a 到第 b 小节（1 起，含两端）；1.5 表示从第 1 小节正中开始。开头落在按着的音中间，等于以“-”开头"""
        a, b = F(a).limit_denominator(64) - 1, F(b).limit_denominator(64)
        if not 0 <= a < b <= self.bars: raise YueError(f".cut({float(a)+1:g}, {float(b):g}) 超出了 {self.bars} 小节")
        n = int(-(-(b - a) // 1))

        def f(es, L):
            held = {(e.voice, e.t + e.d): e for e in es if e.t < a < e.t + e.d}      # 从按着的音中间切开：剩下的半截是“-”，要有前一个音可接，接不上就报错
            es = [replace(e, tok=Tok('tie'), t=a, d=e.t + e.d - a, motif=(), stack=0) for e in held.values()] + [e for e in es if a <= e.t < b]
            for e in es: e.d = min(e.d, b - e.t); e.t -= a
            return es
        return self._map(f, bars=n, counts=self._cells()[int(a):int(a) + n] if a.denominator == 1 else None, tag='截取')

    # —— 组合 ——
    def rhythm(self, o):
        """用另一条的节奏，保留自己的音高顺序"""
        o = pat(o)

        def q(it, L=4):
            mine, r = [e for e in self.query(it, L) if e.tok.kind != 'tie'], o.query(it, L)
            if r and r[0].tok.kind == 'tie': raise YueError("节奏不能以“-”开头；前面空着写“.”")
            if not mine: return []
            if self.needs and len(r) < len(mine): raise YueError(f"节奏只有 {len(r)} 个起音，装不下 {len(mine)} 个音")
            return [replace(e, tok=replace(mine[i % len(mine)].tok), marks=e.marks + mine[i % len(mine)].marks, motif=mine[i % len(mine)].motif) for i, e in enumerate(r)]
        return self._new(q, o.bars, o.counts)

    def every(self, n, f, at=0):
        """每循环 n 遍，有一遍（at=0 第一遍，at=n-1 最后一遍）改用 f(自己)"""
        if not 0 <= at < n: raise YueError(f"every({n}, at={at})：at 要在 0..{n-1}")
        o = pat(f(self)); p = self._new(lambda it, L=4: o.query(it, L) if it % n == at else self.query(it, L)); p.alts = True; return p

    def off(self, x, f=lambda p: p):
        """叠上一份错后 x、经 f 变形的自己，循环绕回：织体回声（写卡农用 .delay 放在另一轨）"""
        return self & pat(f(self)).shift(x)

    def mask(self, m):
        """只留下 m（如 "x.xx"）打点处起音的音"""
        m = pat(m)

        def q(it, L=4):
            on = [(e.t % m.bars, e.t % m.bars + e.d) for e in m.query(it, L) if e.tok.kind != 'tie']
            return [e for e in self.query(it, L) if any(a <= e.t % m.bars < b for a, b in on)]
        return self._new(q)

    def mark(self, m):
        """给每个音加演奏法，如 .mark("stacc") 或 .mark("trill 2")"""
        ms = parse_marks(m)
        if any(x[0] in BREATH for x in ms): raise YueError("换气写在要停的那一个音上：5{breath}，不能用 .mark 加给每个音")

        def f(es, L):
            for e in es: e.marks += ms
            return es
        return self._map(f)

    def slur(self):
        """整条连奏（休止处自然断开）"""
        def f(es, L):
            for a, b in zip(es, es[1:]): a.slur = a.t + a.d == b.t and not _breathes(a)
            return es
        return self._map(f)

    def fn(self, f, bars=None):
        """逃生口：f(事件列表) → 事件列表"""
        return self._map(lambda es, L: f(es), bars=bars, counts=None, tag='自定')


def pat(x):
    if isinstance(x, P): return x
    if isinstance(x, str): return P(x)
    if isinstance(x, (list, tuple)):
        out = pat(x[0])
        for y in x[1:]: out = out & y
        return out
    raise YueError(f"这里要一行网格谱或 P 对象，收到 {type(x).__name__}")
