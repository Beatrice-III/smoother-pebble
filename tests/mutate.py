"""故意改错：往巴赫圣咏里塞一处真正的错误，看规则抓不抓得住（开发用，需 music21 的语料）。
python tests/mutate.py [每种几处] [-v] [seed=数] [错误名…]   抓到 = 改动处前后两拍内，出现了原谱没有的“必须/应当”命中。
“真正的错”由这里自己判定，不借用规则的判断：改完的纵向不能恰好又是一个说得通的和弦，改的音也不能恰好成了级进的外音。
没写和弦的一栏用 105 首四声部圣咏；写了和弦的一栏用带专家分析的那组；两栏都要 ≥95%。"""
import collections, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
from corpus import load, to_raw, from_raw, dress
from yue.rules.core import load_all, run
from yue import harmony_id as H

TERT = [(0, 4, 7), (0, 3, 7), (0, 3, 6), (0, 4, 8), (0, 4, 7, 10), (0, 3, 7, 10), (0, 4, 7, 11), (0, 3, 6, 10), (0, 3, 6, 9), (0, 4, 10), (0, 4, 11), (0, 3, 10), (0, 3, 9), (0, 4), (0, 3), (0, 7), (0,)]
ST3 = {0: 0, 3: 2, 4: 2, 6: 4, 7: 4, 8: 4, 9: 6, 10: 6, 11: 6}


def hits(w): return {(r.id, round(h.beat, 2) if h.beat is not None else None, h.msg) for r, hs in run(w, levels=('必须', '应当')) for h in hs}
def tertian(ps):
    """[(midi, dia)] 恰好是叠三度的和弦（含省五音、空五度）"""
    let = {}
    for m, d in ps:
        if let.setdefault(m % 12, d % 7) != d % 7: return False
    if len(set(let.values())) < len(let): return False
    return any(tuple(sorted((p - r) % 12 for p in let)) in TERT and all((let[p] - let[r]) % 7 == ST3.get((p - r) % 12, 9) for p in let) for r in let)


def tone(w, li, t, repl=None):
    """t 时各声部的 (midi, dia)，第 li 部换成 repl"""
    return [(repl if i == li and repl else (n.midi, n.dia)) for i, l in enumerate(w.lines) if (n := l.at(t))]


def stepwise(a, b): return a is not None and b is not None and abs(a[1] - b[1]) == 1 and abs(a[0] - b[0]) <= 2
def md(n): return (n.midi, n.dia) if n is not None else None
def cutoff(w, a, b): return any(a - 1e-6 <= f < b - 1e-6 for f in w.fermatas)
def strong(w): return [(i, n) for i, l in enumerate(w.lines) for n in l.notes if w.strength(n.beat) <= 1 and n.dur >= 1 and len(tone(w, 0, n.beat)) == 4 and tertian(tone(w, i, n.beat)) and n.prev and n.next and not cutoff(w, n.prev.beat, n.beat)]


def free(w, n, new):
    """换成 new 之后不级进离开、也不是先绕一两个音再级进（那就是合法的倚音、延留），前后也不是同音"""
    a, b = md(n.prev), n.next; c = b and b.next; e = c and c.next
    return not (stepwise(new, md(b)) or new[0] in (b.midi, a and a[0]) or any(x is not None and stepwise(new, md(x)) for x in (c, e)) or n.dur >= 3)


def another(w, i, t, new):
    """别的声部里有个音级进离开，去掉它，剩下的（连同改过的音）恰好又是和弦：那它就可能是倚音，改过的音反倒是和弦音，不算真错"""
    ns = [(j, l.at(t)) for j, l in enumerate(w.lines) if l.at(t)]
    def leaves(n):
        m = n.next
        while m is not None and m.midi == n.midi: m = m.next
        return m is not None and (stepwise(md(n), md(m)) or m.next is not None and m.next.beat - n.beat <= 1 and stepwise(md(n), md(m.next)))
    P = {n.midi % 12 for j, n in ns if j != i}; both = lambda n: leaves(n) and n.prev is not None and (n.beat < t or n.prev.midi == n.midi or stepwise(md(n.prev), md(n)))
    for ps, fn in [({p}, leaves) for p in P] + [({p, q}, both) for p in P for q in P if p < q]:            # 两个一起的要都是级进或留音进来、级进离开
        if all(fn(n) for j, n in ns if j != i and n.midi % 12 in ps):
            rest = [new if j == i else md(n) for j, n in ns if j == i or n.midi % 12 not in ps]
            if len({m % 12 for m, _ in rest}) > 1 and (tertian(rest) or any({(m - q) % 12 for m, _ in rest} in ({0, 10}, {0, 7, 10}) for q, _ in rest)): return True      # 也可能是省了三音的七和弦
    return False


def sites(w):
    """四声部齐全、直接相继的两拍 [(t0, t1)]"""
    ts = [t for t, d, _ in w.slices() if len(d) == 4 and w.on_beat(t)]
    return [(a, b) for a, b in zip(ts, ts[1:]) if 0 < b - a <= 2 and not cutoff(w, a, b)]


def pc(ns): return {round(n.midi) % 12 for n in ns}


def parallel(size):
    def f(w):
        for t0, t1 in sites(w):
            A, B = [l.at(t0) for l in w.lines], [l.at(t1) for l in w.lines]
            if pc(A) == pc(B): continue
            for i in range(4):
                for j in range(4):
                    if i == j: continue
                    a0, b0, a1, b1 = A[i], A[j], B[i], B[j]; hi, lo = (a0, b0) if a0.midi >= b0.midi else (b0, a0)
                    if (hi.midi - lo.midi) % 12 != size or (hi.dia - lo.dia) % 7 != (4 if size else 0) or a0.next is not a1 or b0.next is not b1 or not a1.beat == b1.beat == t1: continue
                    if not 0 < abs(a1.midi - a0.midi) <= 4 or min(x.dur for x in (a0, b0, a1, b1)) < 1: continue
                    new = (b0.midi + a1.midi - a0.midi, b0.dia + a1.dia - a0.dia)
                    if new != md(b1): yield t1, {(j, b1.i): new}
    return f


def hidden8(w):
    """外声部同向跳进到八度"""
    S, B = w.lines[0], w.lines[3]
    for t0, t1 in sites(w):
        a0, b0, a1, b1 = S.at(t0), B.at(t0), S.at(t1), B.at(t1)
        if a0.next is not a1 or b0.next is not b1 or not a1.beat == b1.beat == t1 or abs(b1.midi - b0.midi) < 3 or min(a0.dur, a1.dur, b0.dur, b1.dur) < 1 or pc([l.at(t0) for l in w.lines]) >= pc([l.at(t1) for l in w.lines[1:]]): continue
        for o in (12, 24, 36):
            new = (b1.midi + o, b1.dia + o // 12 * 7); d = new[0] - a0.midi
            if d * (b1.midi - b0.midi) > 0 and 3 <= abs(d) <= 9 and new[0] > w.lines[1].at(t1).midi and (a0.midi - b0.midi) % 12 and w.lines[1].at(t0).midi < a0.midi: yield t1, {(0, a1.i): new}


def wrong_accidental(w):
    """强拍上某声部突然升或降半音，纵向不成和弦，也没有级进的去处"""
    for i, n in strong(w):
        for d in (1, -1):
            new = (n.midi + d, n.dia)
            if not tertian(tone(w, i, n.beat, new)) and free(w, n, new) and not another(w, i, n.beat, new): yield n.beat, {(i, n.i): new}


def wrong_step(w):
    """强拍上某声部错到邻音，之后又跳走"""
    for i, n in strong(w):
        for d in (1, -1):
            g = n.dia + d; m = min((x for x in range(int(n.midi) - 3, int(n.midi) + 4) if (x - (0, 2, 4, 5, 7, 9, 11)[g % 7]) % 12 in (0, 1, 11) and w.key_at(n.beat).contains(x)), key=lambda x: abs((x - (0, 2, 4, 5, 7, 9, 11)[g % 7] + 6) % 12 - 6), default=None)
            if m is None or not 0 < (m - n.midi) * d <= 2 or not free(w, n, (m, g)) or tertian(tone(w, i, n.beat, (m, g))) or another(w, i, n.beat, (m, g)): continue
            yield n.beat, {(i, n.i): (m, g)}


def crossing(w):
    """内声部有一个音整整高出一个八度，盖过上方声部"""
    for i in (1, 2):
        for n in w.lines[i].notes:
            u = w.lines[i - 1].at(n.beat)
            if n.dur >= 1 and u and n.midi + 12 > u.midi and w.strength(n.beat) <= 1 and n.prev and n.next: yield n.beat, {(i, n.i): (n.midi + 12, n.dia + 7)}


def aug_second(w):
    for i, l in enumerate(w.lines[:3]):
        for a, b in l.steps():
            if abs(b.midi - a.midi) == 2 and abs(b.dia - a.dia) == 1 and w.on_beat(b.beat) and not cutoff(w, a.beat, b.beat): yield b.beat, {(i, b.i): (b.midi + (1 if b.midi > a.midi else -1), b.dia)}


def big_leap(w):
    """歌唱声部突然跳大七度"""
    for i, l in enumerate(w.lines[:3]):
        for a, b in l.steps():
            if b.dur >= 1 and not cutoff(w, a.beat, b.beat): yield b.beat, {(i, b.i): (a.midi + 11, a.dia + 6)}


def spans(w): w.scope = {'classical'}; h = H.spans(w); w.scope = None; return h
def inner(w, h): return [(i, n) for i in (1, 2) if (n := w.lines[i].at(h.beat)) and n.beat == h.beat]


def doubled_lt(w):
    """属和弦里原来唱根音的内声部改唱导音"""
    for h in spans(w):
        y = h.next
        if h.lt is None or h.deg == 0 or y is None or y.root != h.aim or h.q == 'dim' or not tertian(tone(w, 0, h.beat)): continue
        for i, n in inner(w, h):
            if n.dur >= 1 and round(n.midi) % 12 == h.root and any(round(x.midi) % 12 == h.lt and x.dur >= 1 for l in w.lines if (x := l.at(h.beat)) and x is not n):
                d = (h.lt - h.root) % 12; yield h.beat, {(i, n.i): (n.midi + d, n.dia + 2)}


def resolved(w, want):
    """属七、属和弦进到原位主和弦的那些声部：(声部, 倾向音, 解决音, 目标和弦)"""
    for h in spans(w):
        y = h.next
        if h.lt is None or h.deg == 0 or y is None or y.root != h.aim or y.pos != 1 or y.fifth is None or cutoff(w, h.beat, y.beat): continue
        for i, l in enumerate(w.lines):
            m = l.at(y.beat); n = m and m.prev
            if n is None or m.beat != y.beat or m.dur < 1 or n.end < m.beat or n.beat < h.beat or not tertian(tone(w, 0, n.beat)): continue
            if round(n.midi) % 12 == getattr(h, want): yield i, n, m, y


def lt_leap(w):
    """外声部的导音不上行，跳到主和弦五音"""
    for i, n, m, y in resolved(w, 'lt'):
        if m.midi == n.midi + 1 and n.dur >= 1 and i == 0 and not (m.next and m.next.midi == m.midi): yield m.beat, {(i, m.i): (m.midi - (5 if (y.fifth - y.root) % 12 == 7 else 6), m.dia - 3)}


def seventh_up(w):
    """属七的七音上行到主和弦五音"""
    for i, n, m, y in resolved(w, 'seventh'):
        if m.midi - n.midi in (-1, -2) and n.dur >= 1 and i < 3: yield m.beat, {(i, m.i): (n.midi + (y.fifth - round(n.midi)) % 12, n.dia + 1)}


def sixfour(w):
    """原位三和弦的低音换成五音，低音跳进跳出，后面也不是同低音的属"""
    B = w.lines[3]
    for h in spans(w):
        n = B.at(h.beat)
        if h.pos != 1 or 7 in h.tones or h.q not in ('maj', 'min') or h.dur < 1 or n is None or n.beat != h.beat or n.dur < 1 or not (n.prev and n.next) or h.prev is None or h.next is None or not tertian(tone(w, 0, h.beat)): continue
        if cutoff(w, h.prev.beat, h.next.end) or H.same(h.prev, h) or H.same(h.next, h) or {len(tone(w, 0, t)) for t in (h.prev.beat, h.next.beat)} != {4}: continue
        if n.end < h.end - 1e-6 or pc([x for l in w.lines[:3] if (x := l.at(h.beat))]) | {h.fifth} != h.pcs: continue
        new = (n.midi - 5, n.dia - 3) if n.midi >= 45 else (n.midi + 7, n.dia + 4); p5 = new[0] % 12
        if any(pc([x for l in w.lines[:3] if (x := l.at(u.beat))]) <= h.pcs for u in (n.prev, n.next)): continue      # 前后还是同一个和弦，算分解
        if any(min((p5 - x) % 12, (x - p5) % 12) <= 2 for x in (h.prev.bass, h.next.bass, n.prev.midi % 12, n.next.midi % 12)) or h.next.root == p5: continue
        yield h.beat, {(3, n.i): new}


def no_third(w):
    """唯一的三音改成根音或五音，只剩空五度"""
    for h in spans(w):
        if h.third is None or 7 in h.tones or h.q not in ('maj', 'min') or h.pos != 1 or h.i in (0, len(spans(w)) - 1) or h.dur < 1: continue
        ns = [(i, n) for i, l in enumerate(w.lines) for n in H.during(l, h.beat, h.end)]; th = [(i, n) for i, n in ns if round(n.midi) % 12 == h.third]
        if len(th) != 1 or not {round(n.midi) % 12 for _, n in ns} == h.pcs or len(ns) != 4: continue
        i, n = th[0]; yield n.beat, {(i, n.i): (n.midi - (h.third - h.root) % 12, n.dia - 2)}


def sus_up(w):
    """延留不向下解决，反而上行"""
    for i, l in enumerate(w.lines[:3]):
        for n in l.notes:
            m = n.next; p = n.prev
            for t in w.bars and sorted({x.beat for o in w.lines if o is not l for x in o.notes if n.beat < x.beat < n.end} | ({n.beat} if p and p.midi == n.midi and p.end >= n.beat - 1e-6 else set())):
                if m is None or m.beat > n.end + 1e-6 or not 1 <= n.midi - m.midi <= 2 or n.end - t > 2 or not w.on_beat(t) or cutoff(w, n.beat, m.beat): continue
                ns = tone(w, 0, t); rest = [x for j, x in enumerate(ns) if j != i]
                if len(ns) < 4 or tertian(ns) or not tertian(rest) or n.end - t < .5: continue
                lo = min(ns)[0]
                if (n.midi - lo) % 12 not in (5, 10, 11): continue
                up = (n.midi + 2, n.dia + 1); z = m.next                      # 上行全音；半音上行（7–8）和 9–10 叫延迟音，合法
                x, late = z, False
                while x is not None and x.beat <= m.beat + 1.01: late |= stepwise(md(n), md(x)) and x.midi < n.midi; x = x.next      # 绕一下再下行，是装饰解决
                if late or any(tertian(tone(w, 0, u.beat)) for o in w.lines for u in o.notes if t < u.beat < m.beat): continue            # 离开前和弦已经换得容下它
                yield t, {(i, m.i): up}


def cross(w):
    """前一和弦里别的声部刚唱过本位音，这一声部接着唱它的变化音"""
    for t0, t1 in sites(w):
        A, B = [l.at(t0) for l in w.lines], [l.at(t1) for l in w.lines]
        for i, n in enumerate(B):
            if n.beat != t1 or n.dur < 1 or n.prev is None or any((x.dia - n.dia) % 7 == 0 for x in (A[i], n.prev)): continue
            for j, o in enumerate(A):
                if j == i or (o.dia - n.dia) % 7 or round(o.midi - n.midi) % 12 or o.dur < 1 or B[j].beat != t1 or B[j].dia == o.dia or sum((x.dia - n.dia) % 7 == 0 for x in B) > 1: continue
                for d in (1, -1):
                    if tertian(tone(w, i, t1, (n.midi + d, n.dia))): yield t1, {(i, n.i): (n.midi + d, n.dia)}


def last_wrong(w):
    """最后一个和弦里有一个声部停在非和弦音上"""
    t = max(min(l.notes[-1].beat for l in w.lines), max(l.notes[-1].beat for l in w.lines)); k = w.key_at(t)
    for i, l in enumerate(w.lines[:3]):
        n = l.notes[-1]
        for d in (1, 2, -1, -2):
            new = (n.midi + d, n.dia + (1 if d > 0 else -1))
            if k.contains(new[0]) and not tertian(tone(w, i, t, new)): yield t, {(i, n.i): new}


KINDS = {'平行五度': parallel(7), '平行八度': parallel(0), '外声部两跳隐伏八度': hidden8, '强拍变错半音': wrong_accidental, '强拍错到邻音再跳走': wrong_step, '声部交叉': crossing, '增二度': aug_second, '大七度跳进': big_leap,
         '重复导音': doubled_lt, '导音跳走': lt_leap, '七音上行': seventh_up, '四六和弦乱用': sixfour, '缺三音': no_third, '延留向上解决': sus_up, '对斜': cross, '终止和弦错音': last_wrong}


def change(raw, ch):
    ls = [(a, b, c, list(d)) for a, b, c, d in raw['lines']]
    for (i, k), (m, d) in ch.items(): x = ls[i][3][k]; ls[i][3][k] = (x[0], x[1], m, d, x[4])
    return raw | {'lines': ls}


def show(w, t, r=2.5):
    for l in w.lines: print(f"      {l.name:<5}" + ' '.join(f"{H.nn(n)}@{n.beat - t:g}" for n in H.during(l, t - r, t + r)))
    w.scope = {'classical'}; print('      和弦 ' + ' '.join(f"{h.name}{'' if h.sure else '?'}/{h.pos}@{h.beat - t:g}" for h in H.spans(w) if h.end > t - r and h.beat < t + r)); w.scope = None


def main(n=20, verbose=False, only=(), seed=7):
    load_all(); low = []
    for name in ('bach', 'analysed'):
        ws = [w for w in load(name) if len(w.lines) == 4 and not any(l.poly for l in w.lines)]; base = {}
        print(f"── {'没写和弦' if name == 'bach' else '写了和弦'}：{len(ws)} 首四声部圣咏")
        for kind, f in KINDS.items():
            if only and kind not in only: continue
            r = random.Random(seed); pool = [(k, t, c) for k, w in enumerate(ws) for t, c in f(w)]; pick = r.sample(pool, min(n, len(pool))); ok = 0; by = collections.Counter(); miss = []
            for k, t, c in pick:
                w = ws[k]
                if k not in base: base[k] = hits(w)
                v = dress(from_raw(change(to_raw(w), c), 'classical'), name); new = {h for h in hits(v) - base[k] if h[1] is None or abs(h[1] - t) <= 2.01}
                if new: ok += 1; by.update({h[0] for h in new})
                else: miss.append((v, t, c))
            rate = ok / max(len(pick), 1); low += [f'{name}:{kind}'] if rate < .95 else []
            print(f"{'  ' if rate >= .95 else '✗ '}{kind}：{ok}/{len(pick)}（可选 {len(pool)} 处）　" + '、'.join(f'{a}×{b}' for a, b in by.most_common(5)))
            for v, t, c in miss[:8 if verbose else 0]: print(f'    漏 {v.title} {v.where(t)} 第 {next(iter(c))[0] + 1} 部'); show(v, t)
    print('不足 95%：' + ('、'.join(low) or '没有')); return not low


if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if x != '-v']; sd = int(next((x[5:] for x in a if x.startswith('seed=')), 7)); a = [x for x in a if not x.startswith('seed=')]; k = int(a.pop(0)) if a and a[0].isdigit() else 20
    sys.exit(0 if main(k, '-v' in sys.argv, set(a), sd) else 1)
