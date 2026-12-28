"""可演奏性求解器：弦乐双音、品弦按法、钢琴分手、竖琴踏板、长号把位、定音鼓分配。

只回答“一个人做不做得到、怎么做”，不下好坏的判断；规则在 rules/orchestration.py。
音高一律实音 MIDI（C4=60）；时间一律秒。跨度用毫米算：离琴枕越远品距越小，同样的半音数在高把位更容易。
"""
from functools import lru_cache
from itertools import combinations

# 名字含：(有效弦长 mm, 舒适跨度 mm, 极限跨度 mm)
SCALE = {'violin': (328, 88, 120), 'fiddle': (328, 88, 120), 'viola': (375, 92, 122), 'cello': (690, 165, 210), 'contrabass': (1060, 165, 250),
         'guitar': (650, 135, 165), 'bass': (865, 175, 225), 'banjo': (670, 135, 165), 'ukulele': (380, 110, 140), 'mandolin': (350, 95, 125),
         'sitar': (880, 100, 120), 'pipa': (700, 140, 170), 'ruan': (620, 135, 165), 'liuqin': (380, 100, 130), 'sanxian': (800, 150, 185), 'shamisen': (630, 135, 165), 'oud': (600, 130, 160)}


def scale_of(name, tuning=()):
    """乐器名 → (弦长, 舒适, 极限)；认不出时按最低弦的音高估"""
    n = str(name).lower()
    for k in ('contrabass', 'double_bass'):
        if k in n: return SCALE['contrabass']
    for k, v in SCALE.items():
        if k in n: return v
    lo = min(tuning) if tuning else 40
    return SCALE['violin'] if lo >= 53 else SCALE['viola'] if lo >= 46 else SCALE['cello'] if lo >= 34 and len(tuning) == 4 else SCALE['guitar']


def place(fret, length):
    """第 fret 个半音离琴枕多少毫米"""
    return length * (1 - 2 ** (-fret / 12))


def _spread(frets, length):
    f = [x for x in frets if x > 0]
    return place(max(f), length) - place(min(f), length) if len(f) > 1 else 0.0


def _fingers(sol):
    """sol: {弦号: 品}。最少要几个手指：同一品且中间没有更低品或空弦挡着的，可用一指横按"""
    n, used = 0, {s: f for s, f in sol.items() if f > 0}
    for f in sorted(set(used.values())):
        ss = sorted(s for s, x in used.items() if x == f); n += 1
        for a, b in zip(ss, ss[1:]):
            if any(sol.get(s, 99) < f for s in range(a + 1, b)): n += 1
    return n


@lru_cache(65536)
def stops(pitches, tuning, length, limit, adjacent=False, fingers=4, top=24):
    """同时按这些音：返回跨度最小的按法 (跨度 mm, ((弦号, 品), …))，做不到返回 None。
    adjacent=True：弓弦乐，所用的弦必须相邻（弓一次只能压住相邻的弦）"""
    ps = sorted(pitches, reverse=True); best = None

    def go(i, sol):
        nonlocal best
        if i == len(ps):
            if adjacent and sol and max(sol) - min(sol) != len(sol) - 1: return
            d = _spread(sol.values(), length)
            if d > limit or _fingers(sol) > fingers: return
            if best is None or d < best[0]: best = (d, tuple(sorted(sol.items())))
            return
        for s, t in enumerate(tuning):
            f = ps[i] - t
            if s in sol or f < -.1 or f > top: continue
            sol[s] = round(f)
            if _spread(sol.values(), length) <= limit: go(i + 1, sol)
            del sol[s]
    go(0, {})
    return best


def stretch(pitches, tuning, length, adjacent=False, fingers=4, top=24):
    """不设上限时最小的跨度 mm（弦数、指数就不够则 None）——用来说清“差多少”"""
    r = stops(tuple(pitches), tuple(tuning), length, 1e9, adjacent, fingers, top)
    return r[0] if r else None


def harmonic_ok(pitch, tuning, partials=range(2, 9), tol=.5):
    """pitch（发出的音）是不是某根空弦的自然泛音 → (弦号, 第几分音) 或 None"""
    from math import log2
    for s, t in enumerate(tuning):
        for k in partials:
            if abs(t + 12 * log2(k) - pitch) < tol: return s, k
    return None


# —— 单音线：弦、把位、来不来得及 ——
SHIFT = .06, 1600                      # 换把：起步约 0.06 秒，之后每秒约 1.6 米（经验值，偏宽）


def travel(notes, tuning, length, span, top=24, beam=40):
    """notes: [(秒, 音高)]，一个音一个音奏。逐音选弦选品，求最省力的走法。
    返回每两音之间 (手来不及跑的毫米, 中间跨过几根弦, 手移动的毫米)。空弦不用手；同一个手位张得到（span 以内）不算换把"""
    st = [(0.0, None, None, None, ())]                 # 代价, 弦, 左手按在哪（毫米）, 上次按弦的秒, 历史
    for t, p in notes:
        opt = [(s, round(p - o)) for s, o in enumerate(tuning) if -.6 < p - o <= top + .5]
        if not opt: st = [(st[0][0], None, None, None, st[0][4] + ((0.0, 0, 0.0),))]; continue
        nx = {}
        for c, s0, h, th, hist in st:
            for s, f in opt:
                x = place(f, length) if f > 0 else None; far = late = 0.0
                if x is not None and h is not None:
                    far = max(0.0, abs(x - h) - span); late = max(0.0, far - max(0.0, t - th - SHIFT[0]) * SHIFT[1])
                skip = 0 if s0 is None else max(0, abs(s - s0) - 1)
                k = c + late * 3 + far * .2 + skip * 60 + (2 if s0 not in (None, s) else 0) + abs(f) * .01
                key = (s, f, None if x is not None else round(h or 0)); v = (k, s, x if x is not None else h, t if x is not None else th, hist + ((late, skip, far),))
                if key not in nx or k < nx[key][0]: nx[key] = v
        st = sorted(nx.values(), key=lambda v: v[0])[:beam]
    return list(st[0][4][1:])


# —— 键盘与竖琴分手 ——
WHITE = {0, 2, 4, 5, 7, 9, 11}


def _cap(ps):
    """一只手最多按几个音：五指，拇指可压两个相邻白键"""
    lo_pair = len(ps) > 1 and any(b - a <= 2 and a % 12 in WHITE and b % 12 in WHITE for a, b in ((ps[0], ps[1]), (ps[-2], ps[-1])))
    return 6 if lo_pair else 5


def hands(pitches, span=16, per=5, count=2):
    """把一组同时的音分给 count 只手（由低到高各拿一段）：返回最省力的分法 [[…],[…]]，分不出返回 None。
    span 一只手的最大跨度（半音），per 每手音数"""
    return min(splits(pitches, span, per, count), key=lambda hs: max([h[-1] - h[0] for h in hs if h] or [0]), default=None)


def splits(pitches, span=16, per=5, count=2):
    """全部做得到的分手法"""
    ps = sorted(set(round(p) for p in pitches)); n = len(ps); out = []
    for cuts in combinations(range(n + 1), count - 1):
        e = (0, *cuts, n); hs = [ps[a:b] for a, b in zip(e, e[1:])]
        if not any(h and (h[-1] - h[0] > span or len(h) > (_cap(h) if per == 5 else per)) for h in hs): out.append(hs)
    return out


# —— 竖琴踏板 ——
LETTERS = 'CDEFGAB'
STRINGS = {'C': (11, 0, 1), 'D': (1, 2, 3), 'E': (3, 4, 5), 'F': (4, 5, 6), 'G': (6, 7, 8), 'A': (8, 9, 10), 'B': (10, 11, 0)}   # 降、还原、升
OPT = {p: [(LETTERS.index(l), a - 1) for l, v in STRINGS.items() for a, x in enumerate(v) if x == p] for p in range(12)}
LEFT = {1, 0, 6}                       # 左脚管 D C B，右脚管 E F G A
SIGN = {-1: 'b', 0: '', 1: '#'}


@lru_cache(8192)
def harp_sets(pcs):
    """这些音级同时要响时，七根弦可能的位置：[{弦: 升降}]；分不出（同一根弦要两种高度）则为空"""
    out = [{}]
    for p in pcs:
        nxt = []
        for d in out:
            for l, a in OPT[p % 12]:
                if d.get(l, a) == a: nxt.append({**d, l: a})
        out = [dict(t) for t in {tuple(sorted(x.items())) for x in nxt}]
        if not out: return ()
    return tuple(tuple(sorted(d.items())) for d in out)


def harp_pedals(events, move=.2, ring=.12, beam=48):
    """events: [(秒, 音级元组)]，求换踏最少且来得及的方案。
    每只脚一次只能动一个踏板，一格约 move 秒、连动两格约一倍半；那根弦拨响 ring 秒之后才能动（否则听得见滑音和杂音）。
    返回 (来不及的 [(秒, 弦名, 差几秒)], 每次换踏 [(秒, 弦名, 新位置)], 起始踏板 {弦名: 升降})"""
    #  状态: (踏板 7 元组, 各弦上次用, 左右脚空出的时刻) → (代价, 历史)
    beams = [((None,) * 7, (-1e9,) * 7, (-1e9, -1e9), 0, 0, ())]
    for t, pcs in events:
        opts = harp_sets(tuple(sorted({p % 12 for p in pcs}))) or None
        if opts is None: continue                              # 同弦两高由另一条规则报
        nxt = {}
        for ped, last, feet, late, moves, hist in beams:
            for o in opts:
                p, la, ft, l2, m2, h2 = list(ped), list(last), list(feet), late, moves, hist
                for s, a in sorted(o, key=lambda x: last[x[0]]):
                    if p[s] is not None and p[s] != a:
                        k = 0 if s in LEFT else 1
                        end = max(la[s] + ring, ft[k]) + move * (1.5 if abs(p[s] - a) > 1 else 1); m2 += 1; miss = end - t
                        h2 = h2 + ((t, s, a, miss if miss > 1e-3 else 0.0),)
                        if miss > 1e-3: l2 += 1
                        ft[k] = min(end, max(t, ft[k]))
                    p[s] = a
                for s, a in o: la[s] = t
                key = (tuple(p), tuple(ft)); v = (tuple(p), tuple(la), tuple(ft), l2, m2, h2)
                if key not in nxt or (l2, m2) < (nxt[key][3], nxt[key][4]): nxt[key] = v
        beams = sorted(nxt.values(), key=lambda v: (v[3], v[4]))[:beam]
    b = beams[0]; first = {}
    for t, s, a, _ in reversed(b[5]): first[s] = a
    return [(t, LETTERS[s] + SIGN[a], m) for t, s, a, m in b[5] if m], [(t, LETTERS[s], SIGN[a] or '♮') for t, s, a, _ in b[5]], b[0]


# —— 长号 ——
PARTIALS = {1: 34, 2: 46, 3: 53, 4: 58, 5: 62, 6: 65, 7: 67.7, 8: 70, 9: 72, 10: 74, 11: 75.5, 12: 77}      # 第一把位（B♭1 为基音）各分音


def slide_positions(p, f=True):
    """音高 p 可用的 [(分音, 把位 1–7)]；f=True 时带 F 键（四度活塞，把位更长只有六个，记作 1–6）"""
    out = [(k, b - p + 1) for k, b in PARTIALS.items() if -.35 <= b - p <= 6.35]
    if f: out += [(-k, (b - 5 - p) * 1.17 + 1) for k, b in PARTIALS.items() if k <= 4 and -.35 <= b - 5 - p <= 5.35]
    return out


def slide_gliss(a, b, f=True):
    """两音之间能不能一根管子拉过去：同一分音、把位都在范围内"""
    A = {k: x for k, x in slide_positions(a, f)}
    return any(k in A for k, _ in slide_positions(b, f))


def slide_moves(ps, f=True):
    """一串音的最省把位走法 → 每两音之间移动几个把位（无解的音记 None）"""
    st = [(0.0, [], x[1]) for x in slide_positions(ps[0], f)] or [(0.0, [], None)]
    for p in ps[1:]:
        c = slide_positions(p, f)
        if not c: st = [(st[0][0], st[0][1] + [None], None)]; continue
        nx = []
        for _, x in c:
            nx.append(min(((s + (0 if q is None else abs(q - x) ** 2), h + [None if q is None else abs(q - x)], x) for s, h, q in st), key=lambda v: v[0]))
        st = nx
    return min(st, key=lambda v: v[0])[1]


# —— 定音鼓 ——
DRUMS = ((38, 45), (41, 48), (46, 53), (50, 57), (53, 60))        # 32″ 29″ 26″ 23″ 20″ 各自能调到的音（实音）


def timpani(events, drums=DRUMS, change=1.0, beam=64):
    """events: [(秒, 音高元组)]。每面鼓一次一个音，改音要 change 秒（踏板）。返回来不及的 [(秒, 音, 说明)]"""
    beams = [((None,) * len(drums), (-1e9,) * len(drums), 0, ())]
    for t, ps in events:
        for p in ps:
            nx = {}
            for tun, last, bad, hist in beams:
                for i, (lo, hi) in enumerate(drums):
                    if not lo - .3 <= p <= hi + .3: continue
                    if tun[i] is not None and abs(tun[i] - p) < .3: b2, h2 = bad, hist
                    elif tun[i] is None or t - last[i] >= change: b2, h2 = bad, hist
                    else: b2, h2 = bad + 1, hist + ((t, p),)
                    tu = tun[:i] + (p,) + tun[i + 1:]; la = last[:i] + (t,) + last[i + 1:]
                    if tu not in nx or b2 < nx[tu][2] or b2 == nx[tu][2] and sum(la) < sum(nx[tu][1]): nx[tu] = (tu, la, b2, h2)
            if nx: beams = sorted(nx.values(), key=lambda v: v[2])[:beam]
    return list(beams[0][3])


def test():
    V, A, C, G = (55, 62, 69, 76), (48, 55, 62, 69), (36, 43, 50, 57), (40, 45, 50, 55, 59, 64)
    v = lambda *p: stops(p, V, 328, 120, True)
    assert v(55, 64) and v(55, 62) and v(57, 69) and v(62, 66, 74) and v(55, 62, 71, 79)      # 含空弦、八度、三音、四音
    assert v(55, 57) is None and v(55, 59) is None                                            # 都只能在 G 弦上
    assert stops((36, 43, 52, 60), C, 690, 210, True)                                         # 大提琴 C 大三和弦四音
    g = lambda *p: stops(p, G, 650, 165)
    for ch in ((40, 47, 52, 56, 59, 64), (48, 52, 55, 60, 64), (41, 48, 53, 57, 60, 65), (47, 54, 59, 63, 66), (40, 47, 52, 55, 62, 64), (43, 47, 50, 55, 59, 67), (50, 57, 62, 66)): assert g(*ch), ch
    assert g(40, 41, 43, 45, 47, 48) is None
    r = lambda ps, dt, *a: travel([(i * dt, p) for i, p in enumerate(ps)], *a)
    S = (36 + 2, 43 + 2, 48 + 2, 53 + 2)                                                      # 西塔尔，主音 D
    assert sum(x[0] > 0 or x[1] > 0 for x in r((75, 51, 73, 51, 75, 51, 73, 51), .1, S, 880, 100)) >= 4      # 高低两把位逐音交替：手跑不过来，不然就得每次跳过一根弦
    assert not any(x[0] for x in r((62, 64, 66, 69, 71, 74, 71, 69), .1, S, 880, 100)) and not any(x[0] for x in r((55, 74, 55, 76, 55, 74), .1, V, 328, 88))      # 音阶；含空弦的大跳
    assert sum(x[1] > 0 for x in r((57, 83, 57, 84, 57, 83), .1, V, 328, 88)) >= 4 and not any(x[1] for x in r((62, 71, 62, 71), .1, V, 328, 88))      # G 弦与 E 弦来回要跳过中间两根
    assert hands((36, 43, 64, 72)) and hands((36, 52, 67, 84)) is None and hands((48, 50, 52, 53, 55, 57, 60, 64, 67))
    assert not harp_sets((0, 1, 2, 3, 4, 5, 6, 7)) and harp_sets((0, 3, 6, 9)) and harp_sets((0, 2, 4, 6, 8, 10))
    scale = [(i * .15, (i % 12,)) for i in range(13)]
    assert harp_pedals(scale)[0] and not harp_pedals([(i * .15, (x,)) for i, x in enumerate((0, 4, 7, 11, 0, 11, 7, 4) * 2)])[0]
    assert not harp_pedals([(0, (0, 4, 7)), (2, (0, 4, 8)), (4, (1, 5, 8)), (6, (0, 4, 7))])[0]
    assert slide_gliss(65, 59) and slide_gliss(58, 52) and not slide_gliss(58, 50) and not slide_gliss(53, 62)
    assert max(slide_moves([46, 40, 46, 40], False)) >= 5 and max(slide_moves([46, 40, 46, 40])) < 3 and max(slide_moves([46, 53, 50, 46])) <= 4
    assert not timpani([(i * .5, (x,)) for i, x in enumerate((50, 45, 50, 45, 50, 43))])
    assert timpani([(i * .12, (x,)) for i, x in enumerate((38, 40, 41, 43, 45, 47, 48, 50, 52, 53, 55, 57))])
    return 'playable 过'


if __name__ == '__main__': print(test())
