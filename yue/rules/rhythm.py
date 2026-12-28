"""节奏：节拍与速度、鼓组与四肢、摇摆、非洲与拉丁时间线、雷鬼、底鼓与低音。

约定：格 = 一个循环均分后的序号（0 起）；clave 的“一侧”是 8 格，写成八分时占一小节 4/4，写成十六分时占半小节 4/4 或一小节 2/4。
鼓谱读规范鼓名（patterns.drum 认别名），一条套鼓轨 = 一名鼓手；role="perc" 的轨算一组人。
"""
import bisect, collections, functools, itertools, math, statistics
from ..grid import YueError
from ..meter import Meter
from ..sources import SHELL, proven
from . import core
from .core import Hit, REQ, claim, rule

E = .01
SNARES = ('snare', 'snare2', 'snare808', 'snare909', 'clap', 'snap', 'rim', 'cajon_slap', 'brush_tap')
KICKS = ('kick', 'kick2', 'kick808', 'kick909', 'cajon', 'surdo', 'grancassa')
HANDS = {'snare', 'snare2', 'rim', 'hat', 'openhat', 'ride', 'ride2', 'ridebell', 'crash', 'crash2', 'splash', 'china', 'tom1', 'tom2', 'tom3', 'floor', 'cowbell', 'mambo_bell', 'cha_bell', 'brush_tap', 'brush_sweep'}
TOMS = ('tom1', 'tom2', 'tom3', 'floor', 'timbale_hi', 'timbale_lo')
E_KITS = {'808', '909', 'techno', 'electronic', 'dance'}      # 程序鼓：没有四肢限制
OTHER = {'3': '2', '2': '3'}
ZH = {'3': '三侧', '2': '二侧'}
(SON3, TWO), (RUM3, _), (_, BOSSA2) = proven("son_clave_32", "clave"), proven("rumba_clave_32", "clave"), proven("bossa", "rim")      # 规则与型库读同一份核对过的抄本，不另写一遍


# ───────── 取数 ─────────
def _in(w, l): return w.scope is None or l.idiom in w.scope


def _drums(w):
    """{轨: {规范鼓名: [音]}}；同一件鼓写了两行就并在一起"""
    from ..patterns import drum
    out = {}
    for l in w.lines:
        if not l.drums or not l.notes or not _in(w, l): continue
        lane = l.name[len(l.of) + 1:]
        try: lane = drum(lane)
        except ValueError: pass
        out.setdefault(l.of, {}).setdefault(lane, []).extend(l.notes)
    for d in out.values():
        for k in d: d[k].sort(key=lambda n: n.beat)
    return out


def _lane(D, *names): return sorted((n for d in D.values() for k in names for n in d.get(k, ())), key=lambda n: n.beat)


def _drummers(w):
    """{人（或轨）: {规范鼓名: [音]}}：写了同一个 player 的几条鼓轨是一个人，并成一份 → (表, 归并过的人)"""
    out, who = {}, set()
    for tr, d in _drums(w).items():
        p = getattr(_track(w, tr), 'player', None); k = p or tr
        if k in out: who.add(k)
        for lane, ns in d.items(): out.setdefault(k, {}).setdefault(lane, []).extend(ns)
    for k in who:
        for v in out[k].values(): v.sort(key=lambda n: n.beat)
    return out, who


def _track(w, name): return w.song.tracks.get(name) if w.song is not None else None


def _human(w, name):
    """这条鼓轨是不是一个真人在打的套鼓"""
    t = _track(w, name)
    return t is None or t.role == 'drums' and getattr(t.source, 'name', '') not in E_KITS | {'orchestra'}


def _voices(w, *roles):
    """{轨: [音]}：同一轨拆成几条线的并回来"""
    out = {}
    for l in w.lines:
        if not l.drums and l.notes and l.role in roles and _in(w, l): out.setdefault(l.of or l.name, []).extend(l.notes)
    for v in out.values(): v.sort(key=lambda n: n.beat)
    return out


def _bars(w, notes):
    """{小节号: [(小节内位置, 音)]}"""
    out = collections.defaultdict(list)
    for n in notes:
        b = w.bar_of(n.beat + E); out[b].append((max(0.0, n.beat - w.bars[b]), n))
    return out


def _at(p, *xs): return any(abs(p - x) < .03 for x in xs)
def _len(w, b): return w.meters[b].bar
def _bpm(w, beat): return w.song.tm.bpm(beat) if w.song is not None else w.tempo


def _runs(idx, n):
    """连续序号里长度 ≥ n 的段 → [(起, 止)]"""
    out, s = [], None
    for i in sorted(idx):
        if s is None or i != e + 1:
            if s is not None and e - s + 1 >= n: out.append((s, e))
            s = i
        e = i
    if s is not None and e - s + 1 >= n: out.append((s, e))
    return out


def _claims(w, *kinds):
    """[(起拍, 止拍, 参数)]"""
    from .core import CLAIMS
    return [(w.song.barb[a], w.song.barb[b], CLAIMS[k].bind(ar, kw)) for k, _, a, b, ar, kw in core.claimed(w, *kinds)]


def _claimed(w, beat, *kinds): return any(a - E <= beat < b - E for a, b, _ in _claims(w, *kinds))


def _feel(w, tr, b):
    """这条轨在第 b 小节实际用的律动：轨自己写的 > 全体这一小节的（s.feel、Song(feel=)、鼓型自带）"""
    from ..perform import get_feel
    c = w.__dict__.setdefault('_feels', {}); f = tr.feel or w.song.feel_at(b)
    if repr(f) not in c: c[repr(f)] = get_feel(f)[0]
    return c[repr(f)]


def _perf(w):
    """{轨: [(谱面拍位（去掉整轨 late）, 实际秒, 音)]}，只算节奏组"""
    if not hasattr(w, '_perf'):
        from ..render import performed
        w._perf = {}
        for t in (w.song.tracks.values() if w.song is not None else ()):
            if t.role not in ('drums', 'perc', 'bass', 'chords', 'arp') or not t.plays: continue
            sn, out = performed(w.song, t); first = {}                  # 倚鼓、滚奏会多出音，扫弦会错开：每个谱面音认自己发出来的声音里离拍子最近的一下
            for o in out:
                if o.src: i = o.src[0]; first[i] = min(first.get(i, o.t), o.t, key=lambda x: abs(x - w.song.tm(sn[i].beat)))
            w._perf[t.name] = [(sn[i].beat, first[i], sn[i]) for i in sorted(first)]
    return w._perf


# ───────── clave ─────────
def _windows(w, H):
    """每一侧的起点；拍号装不下就放 None（循环在此中断）"""
    out = []
    for b, x in enumerate(w.bars):
        L = _len(w, b)
        if abs(L - 4) < E: out += [x] if H == 4 else [x, x + 2]
        elif abs(L - 2) < E and H == 2: out.append(x)
        else: out.append(None)
    return out


def _cells(notes, x, H, n=8):
    """[x, x+H) 内起音落在第几格；有音不在格上就返回 None"""
    out = set()
    for m in notes:
        if x - E <= m.beat < x + H - E:
            c = (m.beat - x) * n / H
            if abs(c - round(c)) > .08: return None
            out.add(round(c))
    return frozenset(out)


def _lines3(w):
    """曲中每条 clave 时间线 → [(轨.件, H, [(起拍, 侧 '3'|'2'|'' 无音|'?' 别的型|None 中断, 种类)])]"""
    if hasattr(w, '_cl') and w._cl[0] == w.scope: return w._cl[1]
    res = []
    for tr, d in _drums(w).items():
        for lane in ('clave', 'rim', 'woodblock_hi', 'woodblock_lo', 'agogo_hi', 'cowbell'):
            for H in (4, 2):
                if lane not in d: continue
                ws, by = [], _bars(w, d[lane])
                for x in _windows(w, H):
                    if x is None: ws.append((None, None, '')); continue
                    c = _cells([n for _, n in by.get(w.bar_of(x + E), ())], x, H)
                    side, kind = ('3', 'son') if c == SON3 else ('3', 'rumba') if c == RUM3 else ('2', '') if c == TWO else ('2', 'bossa') if c == BOSSA2 else ('?', '') if c or c is None else ('', '')
                    ws.append((x, side, kind))
                full = [s for _, s, _ in ws if s]
                if full.count('3') and full.count('2') and full.count('?') <= .4 * len(full): res.append((f'{tr}.{lane}', H, ws)); break
    w._cl = (w.scope, res); return res


def _side(w):
    """(H, {起拍: 侧})：取第一条 clave 时间线；没有就看主张 clave；都没有返回 None"""
    L = _lines3(w)
    if L:
        H, ws = L[0][1], L[0][2]; m = {}; last = None
        for i, (x, s, _) in enumerate(ws):
            if x is None: last = None
            elif s in ('3', '2'): last = (i, s)
            if x is not None and last: m[x] = last[1] if (i - last[0]) % 2 == 0 else OTHER[last[1]]
        return H, m
    for a, b, p in _claims(w, 'clave'):
        H = 2 if p['note'] == '16' else 4; xs = [x for x in _windows(w, H) if x is not None and a - E <= x < b - E]
        if xs: return H, {x: p['dir'][0] if i % 2 == 0 else p['dir'][2] for i, x in enumerate(xs)}
    return None


CL32 = 'x . . x . . x . | . . x . x . . .'; CL23 = '. . x . x . . . | x . . x . . x .'


@rule("clave_direction_flip", "clave 翻了向", "latin african", "必须",
      "响棒从头到尾 3-2-3-2 交替不断；出现 3|3 或 2|2 就是翻向（多半因为段落是奇数小节，循环又从头播起）",
      fix="奇数小节的段落之后改用另一向的型，或把段落补成偶数小节，让响棒整曲连续",
      exceptions="停整整一侧以上再重起；中间换拍号；用奇数小节乐句让旋律换侧而响棒不断", source="Mauleón《Salsa Guidebook》；Peñalosa《The Clave Matrix》",
      bad=dict(form="A:3 B:4", drums={'clave': CL32}), good=[dict(form="A:4 B:4", drums={'clave': CL32}), dict(meter="2/4", drums={'clave': 'x . . x . . x . | . . x . x . . .'})])
def _(w):
    for name, H, ws in _lines3(w):
        last = None
        for i, (x, s, _) in enumerate(ws):
            if x is None or s == '': last = None
            elif s in ('3', '2'):
                if last and s != (last[1] if (i - last[0]) % 2 == 0 else OTHER[last[1]]):
                    yield Hit(x, (name,), f"{name} 到这里连着两个{ZH[s]}，前面是{'3-2' if last[2] == '3' else '2-3'}，方向在此翻转")
                last = (i, s, last[2] if last else s)


@rule("clave_mix", "颂乐与伦巴 clave 同时响", "latin african", "必须",
      "两条时间线的三侧末击不同位（颂乐第 7 格、伦巴第 8 格），同时响就互相打架",
      fix="全曲只选一种：萨尔萨、颂用颂乐 clave，瓜关科、哥伦比亚用伦巴 clave", exceptions="前后段落各用一种", source="Peñalosa《The Clave Matrix》",
      bad=dict(a={'clave': CL32}, b={'woodblock_hi': 'x . . x . . . x | . . x . x . . .'}), good=dict(a={'clave': CL32}, b={'woodblock_hi': CL32}))
def _(w):
    L = _lines3(w)
    for (n1, _, a), (n2, _, b) in itertools.combinations(L, 2):
        m = {x: k for x, s, k in b if s == '3'}
        x = next((x for x, s, k in a if s == '3' and x in m and m[x] != k), None)
        if x is not None: yield Hit(x, (n1, n2), f"{n1} 与 {n2} 一条是颂乐 clave、一条是伦巴 clave，三侧最后一击错开一格")


@rule("clave_montuno_crossed", "钢琴顽固型踩反 clave", "latin jazz", "必须",
      "两小节蒙图诺一侧踩正拍、一侧全在反拍：踩正拍的一侧必须对着 clave 的二侧。手写的、库里取的都按段落逐段查",
      fix="把钢琴型对调两小节（montuno_23 换 montuno_32），或把响棒换向，只动一处",
      exceptions="两侧写法相同的中性型；独奏；有意 cruzado 请破格", source="Mauleón《Salsa Guidebook》",
      bad=dict(chords="Cm7 | Fm7", drums={'clave': CL32}, p=('x . x x . x . x | . x . x . x . x', dict(role='chords'))),
      good=[dict(chords="Cm7 | Fm7", drums={'clave': CL23}, p=('x . x x . x . x | . x . x . x . x', dict(role='chords'))),
            dict(chords="Cm7 | Fm7", drums={'clave': CL32}, p=('. x . x . x . x | . x . x . x . x', dict(role='chords')))])
def _(w):
    if not (sd := _side(w)): return
    H, side = sd
    for name, ns in _voices(w, 'chords', 'arp', 'counter').items():
        by = _bars(w, ns)
        for lab, xs in _by_section(w, side):
            kind = {}
            for x in xs:
                c = _cells([n for _, n in by.get(w.bar_of(x + E), ())], x, H)
                if c: on = len(c & {0, 2, 4, 6}); kind[x] = 'on' if on >= 2 and 0 in c else 'off' if len(c - {0}) >= 3 and not c & {2, 4, 6} else ''
            ons = [x for x, k in kind.items() if k == 'on']; bad = [x for x in ons if side[x] == '3']
            if ons and 'off' in kind.values() and len(bad) > len(ons) / 2:
                yield Hit(bad[0], (name,), f"{name} 在 {lab} 段踩正拍的那一侧落在 clave 的三侧（共 {len(bad)} 次），应当落在二侧")


def _by_section(w, side):
    """[(段名, [这一段里各侧的起拍])]；没有段落就整曲一份"""
    if not w.sections: return [('全曲', sorted(side))]
    return [(x[0], ys) for x in w.sections if (ys := [t for t in sorted(side) if x[1] - E <= t < x[2] - E])]


# 棍棒与铃的一小节属于哪一侧，只认来历表里有谱例的型；太平（四个正拍）、两侧都有人写的（.xx.x.x.）、常一小节循环的手铃（x.xxx.xx）认不出方向，不算
_PLAIN = {frozenset((0, 2, 4, 6)), frozenset((1, 2, 4, 6)), frozenset((0, 2, 3, 4, 6, 7))}
CAS3, CAS2 = ({v[1][i] for v in SHELL.values()} - _PLAIN for i in (0, 1))


def _two_bar(cs):
    """{起拍: 格子} 里去掉一小节一循环的：和前一侧或后一侧逐击相同，就没有方向（手铃常这么敲）"""
    xs = sorted(cs); near = {x: {cs[y] for y in (xs[i - 1:i] if i else []) + xs[i + 1:i + 2]} for i, x in enumerate(xs)}
    return {x: c for x, c in cs.items() if c and c not in near[x]}


@rule("cascara_clave_align", "鼓壳、曼波铃与 clave 错开一小节", "latin", "必须",
      "廷巴手的鼓壳与铃两小节一句：踩正拍起的一小节（鼓壳 x.x.xx.x、曼波铃 x.x.xxxx、手铃 x.x.x.xx）落二侧，切分起的一小节（x.xx.x.x、.xx.xx.x、.xxxx.xx）落三侧；对调就和响棒相反",
      fix="把鼓壳或铃的两小节对调；型库的 salsa、campaneo、salsa_mambo 是按谱例排好的", exceptions="一小节一循环的铃型（手铃 x.xxx.xx 两小节照样反复）没有方向；型库来历表以外的写法认不出方向，不查", source="Fernandez《Latin Percussion Clinic》第 8、14 页；Rendón《Etudes for Latin Percussion Ensemble》第 13、17 页；en.wikipedia.org/wiki/Timbales",
      bad=[dict(drums={'clave': CL32, 'cascara': 'x . x . x x . x | x . x x . x . x'}), dict(drums={'clave': CL23, 'mambo_bell': '. x x x x . x x | x . x . x x x x'}), dict(form="A:4", drums={'clave': CL23, 'cowbell': 'x . x x x . x x | x . x . x . x x'})],
      good=[dict(drums={'clave': CL32, 'cascara': 'x . x x . x . x | x . x . x x . x'}), dict(drums={'clave': CL23, 'mambo_bell': 'x . x . x x x x | . x x x x . x x'}), dict(drums={'clave': CL23, 'cascara': 'x . x . x x . x | . x x . x x . x'}), dict(drums={'clave': CL32, 'cowbell': 'x . x x x . x x'})])
def _(w):
    if not (sd := _side(w)): return
    H, side = sd
    for tr, d in _drums(w).items():
        for lane in ('cascara', 'mambo_bell', 'cha_bell', 'cowbell', 'timbale_lo', 'rim', 'hat', 'ride'):
            if lane not in d: continue
            by = _bars(w, d[lane])
            for lab, xs in _by_section(w, side):             # 逐段查：一段放反了，不能让别的段落盖住
                ok, bad = 0, []; cs = {x: _cells([n for _, n in by.get(w.bar_of(x + E), ())], x, H) for x in xs}
                for x, c in _two_bar(cs).items():
                    k = '3' if c in CAS3 else '2' if c in CAS2 else None
                    if k == side[x]: ok += 1
                    elif k: bad.append(x)
                if len(bad) >= 2 and len(bad) > ok: yield Hit(bad[0], (f'{tr}.{lane}',), f"{lab} 段 {lane} 的{ZH[OTHER[side[bad[0]]]]}型打在 clave 的{ZH[side[bad[0]]]}上")


@rule("melody_clave_side", "旋律重音和 clave 拧着", "latin", "应当",
      "以两侧为一循环，数旋律起音与 clave 重合的击数；整体挪一侧反而每循环多合两击以上，说明乐句放反了",
      fix="把乐句整体移一侧（一小节），或把切分密的动机放到三侧", exceptions="少于四个循环的短句、均匀的四分或八分旋律、自由独奏；一小节一循环的型没有方向", source="Mauleón《Salsa Guidebook》",
      bad=[dict(form="A:8", drums={'clave': CL32}, lead='. . 5 . 3 . . . | 1 . . 2 . . 3 .'), dict(form="A:8 B:6", drums={'clave': CL23}, lead=('1 . 3 . 5 . . . | 1 . . 2 . . 3 .', dict(role='lead')), tb=('. . . 5 . . 5 . | . . 5 . 5 5 . .', dict(role='counter')))], good=dict(form="A:8", drums={'clave': CL32}, lead='1 . . 2 . . 3 . | . . 5 . 3 . . .'))
def _(w):
    if not (sd := _side(w)): return
    H, side = sd; CL = {'3': SON3 | RUM3, '2': TWO}; told = set()
    horns = {}
    for l in w.lines:
        if l.family == 'brass' and l.role not in ('lead', 'voice', 'counter', 'bass') and l.notes and _in(w, l): horns.setdefault(l.of or l.name, []).extend(l.notes)
    for name, ns in {**_voices(w, 'lead', 'voice', 'counter'), **horns}.items():      # 反复的短句单独看：整轨平均会把它盖住。铜管不论写什么角色都查
        by = _bars(w, ns); xs = sorted(side); rows = {}
        for x, y in zip(xs, xs[1:]):
            if side[x] != '2' or abs(y - x - H) > E: continue
            for a, b in ((x, y),):
                c, d = (_cells([n for _, n in by.get(w.bar_of(t + E), ())], t, H) for t in (a, b))
                if c is None or d is None or c == d or len(c or ()) + len(d or ()) < 4: continue
                rows.setdefault((c, d), []).append(x)
        for (c, d), at in rows.items():
            a, b = len(c & CL['2']) + len(d & SON3), len(d & CL['2']) + len(c & SON3)
            if len(at) >= 3 and a <= 1 and b - a >= 3: told.add(name); yield Hit(at[0], (name,), f"{name} 有个两小节的短句反复 {len(at)} 次，只合上 clave {a} 击，整条挪一小节能合 {b} 击")
    for name, ns in _voices(w, 'lead', 'voice').items():
        if name in told: continue
        by = _bars(w, ns); a = b = k = 0; first = None
        for x, s in side.items():
            c = _cells([n for _, n in by.get(w.bar_of(x + E), ())], x, H)
            if c: a += len(c & CL[s]); b += len(c & CL[OTHER[s]]); k += 1; first = x if first is None else first
        if k >= 8 and (b - a) / (k / 2) >= 2: yield Hit(first, (name,), f"{name} 每两小节只合上 clave {a/(k/2):.1f} 击，挪一侧能合 {b/(k/2):.1f} 击")


@rule("tumbao_on_one", "萨尔萨低音老踩第一拍", "latin", "应当",
      "快速萨尔萨（四分 ≥150，有响棒或鼓壳）里低音的骨架是 2& 与 4，第一拍留空由上一小节连过来",
      fix="用 comp(\"tumbao_bass\")：2& 弹五音，4 拍抢下一和弦根音并连过小节线", exceptions="段首、停顿后重入、齐奏；恰恰、波莱罗、梅伦格、昆比亚、巴恰塔", source="Mauleón《Salsa Guidebook》",
      bad=dict(tempo=190, chords="Cm7 | Fm7", form="A:4", drums={'clave': CL32}, bass='h1 - - - h1 - - -'), good=dict(tempo=190, chords="Cm7 | Fm7", form="A:4", drums={'clave': CL32}, bass='. . . h1 - - >h1 - | - - - h1 - - >h1 -'))
def _(w):
    sd = _side(w)
    if not sd or sd[0] != 4: return
    for name, ns in _voices(w, 'bass').items():
        by = _bars(w, ns); bs = [b for b in by if abs(_len(w, b) - 4) < E and _bpm(w, w.bars[b]) >= 150]
        one = [b for b in bs if any(_at(p, 0) for p, _ in by[b])]
        if len(bs) >= 4 and len(one) > .5 * len(bs): yield Hit(w.bars[one[0]], (name,), f"{name} 在 {len(bs)} 小节里有 {len(one)} 小节踩第一拍")


@rule("ponche_wrong_chord", "抢拍低音还弹旧和弦", "latin jazz", "必须",
      "低音在小节最后一拍起音并连过小节线，听者把它当下一小节的根音；若它只属于旧和弦，下一小节就建在错的低音上",
      fix="抢拍的音写 >h1（下一和弦的根音）", exceptions="两和弦的共同音；贯穿整个下一小节的持续音；偶一为之的挂留", source="Mauleón《Salsa Guidebook》通巴奥一章",
      bad=dict(chords="C | F | C | F", bass='. . . 5 - - 7 - | - - - 1 - - 6 - | - - - 5 - - 7 - | - - - 1 - - 6 -'),
      good=dict(chords="C | F | C | F", bass='. . . 5 - - 4 - | - - - 1 - - 1 - | - - - 5 - - 4 - | - - - 1 - - 1 -'))
def _(w):
    for l in w.mono('bass'):
        cross, bad, ch = 0, [], 0
        for i in range(1, len(w.bars)):
            B = w.bars[i]; a, b = w.chord_at(B - .02), w.chord_at(B)
            if not a or not b or a.root_pc is None or b.root_pc is None or a.root_pc == b.root_pc: continue
            ch += 1; n = l.at(B - .02)
            if not n or n.beat < B - 1.02 or n.end < B + .1: continue
            cross += 1; pc = lambda c: {round(x) % 12 for x in c.pcs()}
            if round(n.pc) % 12 not in pc(b) and round(n.pc) % 12 in pc(a) and n.end < B + _len(w, i) - E: bad.append((n, b))
        if cross >= 2 and cross >= .5 * ch:
            for n, b in bad: yield Hit(n.beat, (l,), f"低音 {n!r} 抢到 {b.symbol or b.roman} 小节上，却只属于上一个和弦")


@rule("montuno_chord_late", "蒙图诺没跟着低音抢拍", "latin", "应当",
      "换和弦前的最后半拍：低音已经弹了新根音并延过去，和弦轨这半拍还弹旧和弦，换和弦处又不重新起音，里面还有新和弦、新调内都没有的音：两边差半拍，听来是错音",
      fix="这一下写 >x、>v1（取下一个和弦）；库里的 montuno_… 会自己抢", exceptions="共同音；调内的九音、十一音、十三音；和弦轨在换和弦处重新起音", source="Mauleón《Salsa Guidebook》",
      bad=dict(key="Eb major", chords="Bb7 | Ebm7", bass='. . . h5 - - >h1 - | - - - h5 - - h1 -', p=('x . x x . x . x | . x . x . x . .', dict(role='chords'))),
      good=dict(key="Eb major", chords="Bb7 | Ebm7", bass='. . . h5 - - >h1 - | - - - h5 - - h1 -', p=('x . x x . x . >x | . x . x . x . .', dict(role='chords'))))
def _(w):
    B = [l for l in w.lines if l.role == 'bass' and not l.drums and l.notes and _in(w, l)]
    for name, ns in _voices(w, 'chords', 'arp').items():
        at = collections.defaultdict(list); bad = []
        for n in ns: at[round(n.beat, 3)].append(n)
        for (_, _, a), (t, _, c) in zip(w.chords, w.chords[1:]):
            if a.root_pc == c.root_pc or round(t, 3) in at or not (hit := [n for b in at if t - .5 - E <= b < t - E for n in at[b]]): continue
            if not any((m := l.at(t)) and t - 1.01 <= m.beat < t - E and round(m.pc - c.bass()) % 12 in (0, round(c.root_pc - c.bass()) % 12) for l in B): continue
            k = w.key_at(t); ok = {round(x) % 12 for x in c.pcs()} | {round(k.tonic_pc + x) % 12 for x in k.scale.steps}
            third = {round(x - c.root_pc) % 12 for x in c.pcs()}
            clash = [n for n in hit if round(n.pc) % 12 not in {round(x) % 12 for x in c.pcs()} and (round(n.pc) % 12 not in ok or any(round(n.pc - c.root_pc - x) % 12 == 1 for x in third if x in (3, 10)) or round(n.pc - c.root_pc) % 12 == 11 and 10 in third)]
            if clash: bad.append((clash[0], c))
        if bad: yield Hit(bad[0][0].beat, (name,), f"{name} 在换到 {bad[0][1].symbol or bad[0][1].roman} 前的半拍弹 {bad[0][0]!r}，低音已经在新和弦上了（共 {len(bad)} 处）")


@rule("agogo_for_bell", "拿阿哥哥铃当牛铃", "latin", "应当", "有响棒、鼓壳或廷巴鼓的古巴系音乐里，敲的是牛铃：邦戈手的 campana、廷巴架上的曼波铃与恰恰铃；阿哥哥铃是桑巴和西非的",
      fix="廷巴手的铃写 mambo_bell 或 cha_bell，邦戈手的写 cowbell", exceptions="同曲有苏尔多、坦博林、奎卡等巴西鼓件；十二拍的本贝铃型；整曲就是阿哥哥铃型", source="Mauleón《Salsa Guidebook》打击乐编制",
      bad=dict(drums={'clave': CL32, 'agogo_lo': 'x . x x . x . x'}), good=dict(drums={'clave': CL32, 'mambo_bell': 'x . x x . x . x'}))
def _(w):
    D = _drums(w); a = _lane(D, 'agogo_hi', 'agogo_lo')
    if a and _lane(D, 'cascara', 'timbale_hi', 'timbale_lo', 'clave', 'conga_hi', 'conga_slap') and not _lane(D, 'surdo', 'surdo_mute', 'tamborim', 'cuica') and not all(m.compound for m in w.meters): yield Hit(a[0].beat, ('agogo',), f"阿哥哥铃 {len(a)} 击，同曲是古巴鼓件")


@rule("hand_drum_static", "邦戈、廷巴一成不变", "latin", "建议", "邦戈的 martillo、廷巴的鼓面连着 16 小节以上逐击相同，没有一处填充：康加、铃、响棒该稳，这两样是说话的",
      fix="每四或八小节末写半小节填充，如 groove(…, \"fill\")", exceptions="康加通巴奥、铃、响棒、鼓壳、沙锤本来就该稳定", source="Mauleón《Salsa Guidebook》",
      bad=dict(form="A:16", drums={'bongo_hi': 'x x x x x x . x', 'bongo_lo': '. . . . . . x .'}), good=dict(form="A:16", drums={'bongo_hi': 'x x x x x x . x | x x x x x x . x | x x x x x x . x | x . x . x x x x', 'bongo_lo': '. . . . . . x .'}))
def _(w):
    D = _drums(w)
    for who, ks in (('邦戈', ('bongo_hi', 'bongo_lo')), ('廷巴鼓', ('timbale_hi', 'timbale_lo'))):
        by = _bars(w, _lane(D, *ks)); run = 0
        for b in range(len(w.bars)):
            now = tuple((round(p, 2), round(n.vel, 2)) for p, n in by.get(b, ())); run = run + 1 if now and b and now == last else 1 if now else 0; last = now
            if run == 16: yield Hit(w.bars[b - 15], (who,), f"{who}从这里起连着 16 小节以上一击不差"); break


@rule("bell_bongo_swap", "邦戈手换铃来不及", "latin", "应当", "邦戈和手铃是同一个人：放下鼓、拿起铃和棒，或反过来，两样之间隔不到 0.6 秒，换不过手",
      fix="前一样提前半小节到一小节收住（换段前正好留给填充或停顿）", exceptions="两件从头到尾交织在一起，那是两个人（写成两条轨，或各写 player=）", source="Rendón《Etudes for Latin Percussion Ensemble》第 13、17 页：邦戈手到副歌改敲手铃",
      bad=dict(form="A:4", tempo=184, drums={'bongo_hi': 'x x x x x x . x | x x x x x x . x | . | .', 'bongo_lo': '. . . . . . x . | . . . . . . x . | . | .', 'cowbell': '. | . | x . x x x . x x | x . x x x . x x'}),
      good=dict(form="A:4", tempo=184, drums={'bongo_hi': 'x x x x x x . x | x x x x . . . . | . | .', 'bongo_lo': '. . . . . . x . | . | . | .', 'cowbell': '. | . | x . x x x . x x | x . x x x . x x'}))
def _(w):
    sec = lambda a, b: w.song.tm(b) - w.song.tm(a) if w.song is not None else (b - a) * 60 / w.tempo
    for who, d in _drummers(w)[0].items():
        ev = sorted([(n.beat, 0) for k in ('bongo_hi', 'bongo_lo') for n in d.get(k, ())] + [(n.beat, 1) for n in d.get('cowbell', ())])
        if len({k for _, k in ev}) < 2: continue
        sw = [(a, b) for (a, i), (b, j) in zip(ev, ev[1:]) if i != j]
        if len(sw) * 8 > ev[-1][0] - ev[0][0] + 8: continue            # 平均不到两小节就换一次：是两个人在同时打
        for a, b in sw:
            if sec(a, b) < .6: yield Hit(b, (who,), f"{who} 的邦戈与手铃之间只隔 {sec(a, b):.2f} 秒，一个人换不过来")


@rule("samba_surdo_two", "桑巴的苏尔多重音不在第二拍", "latin", "必须",
      "桑巴以 2/4 计，最沉的开音（surdo de primeira）在第 2 拍，第 1 拍是闷音或较轻的应答",
      fix="surdo=\"....X.......X...\"，第 1 拍写 surdo_mute", exceptions="没有坦博林的巴伊昂、桑巴雷鬼；开场的齐奏停顿", source="da Fonseca & Weiner《Brazilian Rhythms for Drumset》第 11 页",
      bad=dict(drums={'surdo': 'X . . . . . . . X . . . . . . .', 'tamborim': 'x . . x . x . x . . x . x . x .'}), good=dict(drums={'surdo': 'x . . . X . . . x . . . X . . .', 'tamborim': 'x . . x . x . x . . x . x . x .'}))
def _(w):
    D = _drums(w); s = _lane(D, 'surdo')
    if len(s) < 2 or not _lane(D, 'tamborim'): return
    top = max(n.vel for n in s); H = 4 if _bpm(w, s[0].beat) >= 160 else 2
    p = [w.pos(n.beat) % H for n in s if n.vel > .95 * top]; one, two = sum(_at(x, 0) for x in p), sum(_at(x, H / 2) for x in p)
    if one + two >= 2 and one >= .6 * (one + two): yield Hit(s[0].beat, ('surdo',), f"苏尔多最重的开音有 {one} 次在 2/4 的第 1 拍，只有 {two} 次在第 2 拍")


def _bossa_bars(w):
    out = set()
    for name, H, ws in _lines3(w):
        if any(k == 'bossa' for *_, k in ws): out |= {w.bar_of(x + E) for x, s, _ in ws if s in ('3', '2')}
    return out


@rule("bossa_backbeat", "巴萨里打二四军鼓", "latin jazz", "应当",
      "巴萨诺瓦的骨架是鼓边两小节型加二分律动的低音，没有摇滚式的二四重军鼓",
      fix="去掉军鼓，只留 rim 的两小节型", exceptions="声明的流行或电子改编段落", source="Uribe《The Essence of Brazilian Percussion & Drum Set》",
      bad=dict(drums={'rim': 'x . . x . . x . | . . x . . x . .', 'snare': '. . X . . . X .'}), good=dict(drums={'rim': 'x . . x . . x . | . . x . . x . .', 'kick': 'x . . x x . . x'}))
def _(w):
    bs = _bossa_bars(w); by = _bars(w, _lane(_drums(w), 'snare', 'clap'))
    hit = [b for b in sorted(bs) if all(any(_at(p, q) and n.vel >= .55 for p, n in by.get(b, ())) for q in (1, 3))]
    if bs and len(hit) > .5 * len(bs): yield Hit(w.bars[hit[0]], ('snare',), f"巴萨鼓边型上叠了 {len(hit)} 小节二四军鼓")


@rule("bossa_swing", "巴萨加了爵士摇摆", "latin", "应当", "巴萨诺瓦的八分是平的，套上三连摇摆就成了别的舞曲",
      fix="这些轨写 feel=\"bossa\" 或 feel=\"straight\"", exceptions="摇摆比 1.15 以内的微摇", source="Uribe《The Essence of Brazilian Percussion & Drum Set》",
      bad=dict(drums=({'rim': 'x . . x . . x . | . . x . . x . .'}, dict(feel='swing_medium'))), good=dict(drums=({'rim': 'x . . x . . x . | . . x . . x . .'}, dict(feel='bossa'))))
def _(w):
    bs = _bossa_bars(w)
    if not bs or w.song is None: return
    t = [x.name for x in w.song.tracks.values() if x.plays and x.role != 'lead' and any((s := _feel(w, x, b)).swing != 1 and s.grid == .5 and (s.swing == 0 or s.swing > 1.15) for b in bs)]
    if t: yield Hit(w.bars[min(bs)], tuple(t), f"{'、'.join(t)} 把八分摇成了三连")


BELLS = [frozenset((0, 2, 4, 5, 7, 9, 11)), frozenset((0, 2, 4, 7, 9))]      # 2212221 与它的五击补型


@rule("bell_phase_flip", "铃型中途移位", "african latin", "必须",
      "十二格标准铃（2-2-1-2-2-2-1）是全曲的参照，起点相对小节一旦定下就不能变；换了旋转等于换了参照",
      fix="所有段落的铃都从同一格起；想换重心就移动主鼓或歌，不移动铃", exceptions="铃停一小节以上再重起", source="Locke《Drum Gahu》；Toussaint《The Geometry of Musical Rhythm》",
      bad=dict(meter="12/8", drums={'agogo_hi': 'x . x . x x . x . x . x | x . x x . x . x . x x .'}), good=dict(meter="12/8", form="A:4", drums={'agogo_hi': 'x . x . x x . x . x . x'}))
def _(w):
    for tr, d in _drums(w).items():
        for ls in (('agogo_hi', 'agogo_lo'), ('cowbell',), ('ridebell',), ('clave',)):
            ns = sorted((n for l in ls for n in d.get(l, ())), key=lambda n: n.beat)
            if not ns: continue
            by = _bars(w, ns); last = None
            for b in range(len(w.bars)):
                if b not in by: last = None; continue
                L = _len(w, b)
                if min(abs(L - 6), abs(L - 4)) > E: continue
                c = _cells([n for _, n in by[b]], w.bars[b], L, 12)
                r = next(((i, k) for i, S in enumerate(BELLS) for k in range(12) if c == {(x + k) % 12 for x in S}), None)
                if r and last and r[0] == last[0] and r[1] != last[1]: yield Hit(w.bars[b], (f'{tr}.{ls[0]}',), f"铃型比前面错开 {(r[1]-last[1]) % 12} 格")
                if r: last = r


@rule("afr_unison", "非洲合奏各鼓打同一条节奏", "african", "应当",
      "西非合奏靠几条不同的固定型互相咬合；三条以上打击声部起音几乎全同，就只剩一条节奏",
      fix="铃、沙铃、支鼓各给一条不同的型，主鼓再与它们对话", exceptions="齐奏的召唤与停顿（不满四小节）", source="Locke《Drum Gahu》",
      bad=dict(form="A:4", drums={'djembe_slap': 'x . x x . x . x', 'dundun': 'x . x x . x . x', 'agogo_hi': 'x . x x . x . x'}),
      good=dict(form="A:4", drums={'djembe_slap': 'x . . x . . . x', 'dundun': 'x . . . x . x .', 'agogo_hi': 'x . x x . x . x'}))
def _(w):
    L = {f'{t}.{k}': _bars(w, v) for t, d in _drums(w).items() for k, v in d.items()}
    bad = []
    for b in range(len(w.bars)):
        S = [{round(p, 2) for p, _ in v[b]} for v in L.values() if b in v]
        if len(S) >= 3 and all(len(x) > 2 and len(x & y) > .85 * len(x | y) for x, y in itertools.combinations(S, 2)): bad.append(b)
    for a, b in _runs(bad, 4): yield Hit(w.bars[a], tuple(L), f"连着 {b-a+1} 小节所有打击声部起音相同")


# ───────── 雷鬼 ─────────
@rule("reggae_half_speed", "雷鬼的计数慢了一倍", "pop", "必须",
      "底鼓鼓边落第 3 拍、和弦切音落 2 与 4 是按 130–170 计的写法；速度写成 105 以下，两次切音就隔一秒多，成了慢一倍的雷鬼",
      fix="速度写 130–170；或保留慢计数，把底鼓鼓边移到 2、4，切音写在每个后半拍", exceptions="半速 dub 请破格", source="Wikipedia “Reggae”“One drop rhythm”",
      bad=dict(tempo=75, chords="Am", form="A:4", drums={'kick': '. . x .', 'rim': '. . x .'}, k=('. . x . . . x .', dict(role='chords'))),
      good=dict(tempo=145, chords="Am", form="A:4", drums={'kick': '. . x .', 'rim': '. . x .'}, k=('. . x . . . x .', dict(role='chords'))))
def _(w):
    D = _drums(w); k, r = _bars(w, _lane(D, *KICKS)), _bars(w, _lane(D, 'rim', 'snare'))
    drop = {b for b in k if _len(w, b) == 4 and all(_at(p, 2) for p, _ in k[b]) and any(_at(p, 2) for p, _ in r.get(b, ()))}
    for name, ns in _voices(w, 'chords').items():
        c = _bars(w, ns); sk = [b for b in sorted(drop) if b in c and {round(p, 2) for p, _ in c[b]} == {1, 3} and all(n.dur <= .5 + E for _, n in c[b])]
        if len(sk) >= 4 and _bpm(w, w.bars[sk[0]]) < 105:
            t = _bpm(w, w.bars[sk[0]]); yield Hit(w.bars[sk[0]], (name,), f"现在 {t:g} BPM，切音每 {120/t:.2f} 秒才来一次，慢了一倍"); return


# ───────── 套鼓：四肢与镲 ─────────
@rule("three_hands", "一个鼓手三只手", "jazz blues pop latin film", "必须",
      "一条套鼓轨是一个人：同一时刻手打的鼓件最多两件（底鼓与脚踩镲归脚）", fix="删掉一件（多半是踩镲），或把沙筒、铃鼓、拍手放到另一条 role=\"perc\" 的轨",
      exceptions="程序鼓组（808 909 techno electronic dance）；拍手、响指、铃鼓、沙筒按叠录算，不占手——除非几条轨写了同一个 player", source="常识：两手两脚",
      bad=dict(drums={'hat': 'x x x x', 'snare': '. x . x', 'crash': '. x . .'}), good=dict(drums={'hat': 'x . x x', 'snare': '. x . x', 'crash': 'x . . .', 'kick': 'x . x .', 'clap': '. x . x'}))
def _(w):
    D, merged = _drummers(w)
    for tr, d in D.items():
        if tr not in merged and not _human(w, tr): continue
        at = collections.defaultdict(set)
        for k in (set(d) - {'kick', 'kick2', 'kick808', 'kick909', 'pedalhat'} if tr in merged else HANDS & set(d)):      # 写了同一个 player：沙锤、铃鼓也得他自己腾手
            for n in d[k]: at[round(n.beat, 2)].add(k)
        bad = sorted(b for b, s in at.items() if len(s) > 2)
        if bad: yield Hit(bad[0], (tr,), f"{tr} 同时打 {'、'.join(sorted(at[bad[0]]))}，要 {len(at[bad[0]])} 只手（共 {len(bad)} 处）")


@rule("hat_state_conflict", "踩镲同时又开又闭", "jazz blues pop latin film", "必须",
      "同一副踩镲同一刻只能是开、闭、脚踩中的一种；开镲与闭镲（或脚踩）写在同一格，后一个会把前一个掐掉",
      fix="这一格只留一种；让下一格的闭镲去截断开镲", exceptions="程序鼓组的叠层", source="踩镲构造",
      bad=dict(drums={'hat': 'x x x x', 'openhat': '. x . x'}), good=dict(drums={'hat': 'x . x .', 'openhat': '. x . x', 'snare': '. x . x'}))
def _(w):
    for tr, d in _drums(w).items():
        if not _human(w, tr): continue
        o = {round(n.beat, 2) for n in d.get('openhat', ())}
        for k in ('hat', 'pedalhat'):
            bad = sorted(o & {round(n.beat, 2) for n in d.get(k, ())})
            if bad: yield Hit(bad[0], (tr,), f"{tr} 的 openhat 与 {k} 同刻，共 {len(bad)} 处")


def _fast(w, ns, ms, n):
    """间隔都短于 ms 毫秒的连击，长度 ≥ n → [[音…]]"""
    out, cur = [], []
    for a in ns:
        if cur and not (cur[-1].beat + 1e-4 < a.beat and (a.beat - cur[-1].beat) * 60000 / _bpm(w, a.beat) < ms): out.append(cur); cur = []
        cur.append(a)
    return [c for c in out + [cur] if len(c) >= n]


@rule("one_hand_speed", "单手连击过快", "jazz blues pop latin", "应当",
      "一只手连打踩镲或叮叮镲、另一只手同时在打军鼓时，单手十六分的上限约在四分 155 上下（每击 95 毫秒）",
      fix="改成八分；或双手交替打踩镲，军鼓那一格把踩镲让出来", exceptions="程序鼓组；军鼓与踩镲从不同格（双手交替）", source="鼓手单手耐力常识",
      bad=dict(tempo=172, drums={'hat': 'x x x x x x x x x x x x x x x x', 'snare': '. . . . x . . . . . . . x . . .'}), good=dict(tempo=172, drums={'hat': 'x x x x . x x x x x x x . x x x', 'snare': '. . . . x . . . . . . . x . . .'}))
def _(w):
    for tr, d in _drums(w).items():
        if not _human(w, tr): continue
        other = {round(n.beat, 2) for k in ('snare', 'snare2', 'rim', *TOMS) for n in d.get(k, ())}
        for k in ('hat', 'ride', 'ridebell'):
            r = [c for c in _fast(w, d.get(k, []), 95, 8) if any(round(n.beat, 2) in other for n in c)]
            if r: yield Hit(r[0][0].beat, (f'{tr}.{k}',), f"{k} 连打 {len(r[0])} 下，每下只隔 {(r[0][1].beat-r[0][0].beat)*60000/_bpm(w, r[0][0].beat):.0f} 毫秒，另一只手还在打军鼓或嗵鼓")


@rule("foot_speed", "底鼓连击快过任何踏板", "jazz blues pop latin film", "应当", "连续八下以上、每下隔不到 55 毫秒（四分 270 以上的十六分），双踩也踩不出",
      fix="减半密度，或改程序鼓组", exceptions="程序鼓组", source="双踩世界纪录约每分钟一千余下，即约 58 毫秒一下",
      bad=dict(tempo=300, drums={'kick': 'x x x x x x x x x x x x x x x x'}), good=dict(tempo=200, drums={'kick': 'x x x x x x x x x x x x x x x x'}))
def _(w):
    for tr, d in _drums(w).items():
        if _human(w, tr):
            for c in _fast(w, sorted(d.get('kick', []) + d.get('kick2', []), key=lambda n: n.beat), 55, 8)[:1]: yield Hit(c[0].beat, (tr,), f"底鼓连踩 {len(c)} 下，每下 {(c[1].beat-c[0].beat)*60000/_bpm(w, c[0].beat):.0f} 毫秒")


@rule("ghost_too_loud", "幽灵音和重音一样响", "pop jazz blues hiphop", "应当",
      "二四重军鼓之外的密集小击是幽灵音，应明显轻于重击；一样响就听不出反拍", fix="幽灵音写 o，或 {v .2}", exceptions="加花、滚奏、行进鼓、二线、爆裂鼓点（一小节十一击以上的连续军鼓流）", source="Lawrence《The New Breed》一类放克鼓教材",
      bad=dict(form="A:4", drums={'snare': '. . . . x . . x . x . x x . . x'}), good=dict(form="A:4", drums={'snare': '. . . . X . . o . o . o X . . o'}))
def _(w):
    for tr, d in _drums(w).items():
        by = _bars(w, d.get('snare', [])); bad = []
        for b, v in by.items():
            if abs(_len(w, b) - 4) > E: continue
            back = [n.vel for p, n in v if _at(p, 1, 3)]; g = [n.vel for p, n in v if not _at(p, 1, 3) and not _at(p % .5, 0)]
            if len(back) == 2 and 3 <= len(g) and len(v) <= 10 and statistics.mean(g) > .85 * statistics.mean(back): bad.append(b)
        for a, b in _runs(bad, 4)[:1]: yield Hit(w.bars[a], (f'{tr}.snare',), f"连着 {b-a+1} 小节，拍间的小击和二四重击一样响")


@rule("fill_unresolved", "加花之后没有落点", "pop jazz blues", "应当", "段末军鼓嗵鼓加密是把力推向下一小节第 1 拍；那里没有底鼓、镲或低音接住，句子就悬着",
      fix="下一小节第 1 拍给底鼓加吊镲（或低音）", exceptions="第 1 拍全体静默后再进；雷鬼落在第 3 拍", source="鼓组编配常规",
      bad=dict(form="A:5", drums={'snare': '. . . . x . . . . . . . x . . . | . . . . x . . . . . . . x . . . | . . . . x . . . . . . . x . . . | . . . . x . . . x x x x . . . . | . . . . x . . . . . . . x . . .',
                                  'tom1': '. | . | . | . . . . . . . . . . . . x x x x | .', 'hat': 'x x x x'}),
      good=dict(form="A:5", drums={'snare': '. . . . x . . . . . . . x . . . | . . . . x . . . . . . . x . . . | . . . . x . . . . . . . x . . . | . . . . x . . . x x x x . . . . | . . . . x . . . . . . . x . . .',
                                   'tom1': '. | . | . | . . . . . . . . . . . . x x x x | .', 'hat': 'x x x x', 'kick': 'x . x .'}))
def _(w):
    bass = _bars(w, [n for v in _voices(w, 'bass').values() for n in v])
    for tr, d in _drums(w).items():
        f = _bars(w, _lane({0: d}, 'snare', *TOMS)); allb = _bars(w, [n for v in d.values() for n in v])
        strong = _bars(w, _lane({0: d}, *KICKS, 'crash', 'crash2', 'splash', 'china', 'snare', *TOMS, 'openhat', 'ridebell')); kick = _bars(w, _lane({0: d}, *KICKS))
        for b in range(2, len(w.bars) - 1):
            L = _len(w, b); tail = [n for p, n in f.get(b, ()) if p >= L - 2 - E]; toms = _bars(w, _lane({0: d}, *TOMS)).get(b, ()) if len(tail) >= 6 else ()
            prev = statistics.mean([len([1 for p, _ in f.get(c, ()) if p >= _len(w, c) - 2 - E]) for c in range(max(0, b - 4), b)])
            if len(tail) < 6 or not toms or len(tail) < 2 * max(prev, 1): continue
            if not any(p < 1 for p, _ in allb.get(b + 1, ())): continue
            if any(_at(p, 0) for p, _ in strong.get(b + 1, [])) or any(_at(p, 0) for p, _ in bass.get(b + 1, [])): continue
            if kick.get(b + 1) and all(_at(p, 2) for p, _ in kick[b + 1]): continue
            yield Hit(w.bars[b + 1], (tr,), f"{tr} 上一小节末加花 {len(tail)} 击，这里第 1 拍没有底鼓、镲或低音接住")


# ───────── 摇摆 ─────────
def _swing(w, name):
    """{拍（整数四分）: [后半拍实际落在拍内的比例]}，已扣掉这一轨整体的推拖。
    后半拍只认写在半拍上的、和三连音的第三个：第四个十六分不是后半拍；扫弦、琶音取先响的那根"""
    if name not in (c := w.__dict__.setdefault('_swings', {})):
        tm = w.song.tm; g = {}
        for b, t, _ in _perf(w).get(name, []): g[round(b, 3)] = min(t, g.get(round(b, 3), t))
        on = [t - tm(b) for b, t in g.items() if abs(b - round(b)) < 2e-3]; off = statistics.median(on) if on else 0.0; c[name] = {}
        for b, t in g.items():
            if _at(b % 1, .5, 2 / 3): c[name].setdefault(int(b), []).append((t - off - tm(int(b))) / (60 / tm.bpm(b)))
    return c[name]


T8 = '[x . x] [x . x] [x . x] [x . x]'


@rule("swing_clash", "两种摇摆同时响", "jazz blues", "必须",
      "节奏组同一拍的后半应同时落下；一轨按三连、一轨按平八分（或摇摆比不同），每拍后半都错成两响", fix="各轨别单独写 feel：都写八分，摇多少交给全体的 feel；或都写成三连 [a - b]。只有几小节要换律动，写 s.feel(\"A:12\", \"straight\")",
      exceptions="独奏声部的摇摆比小于鼓是常态，不查；声明 dilla 的错拍", source="Friberg & Sundström 2002",
      bad=[dict(tempo=110, form="A:4", chords="C7", drums={'ride': T8}, bass='h1 h1 h1 h1 h1 h1 h1 h1'), dict(tempo=110, form="A:12 B:2", chords="C7", drums={'ride': 'xx' * 4}, **{'bass@A': 'h1 h1 h1 h1 h1 h1 h1 h1', 'bass@B': '[h1 - h1] [h1 - h1] [h1 - h1] [h1 - h1]'})],
      good=[dict(tempo=110, form="A:4", chords="C7", drums={'ride': T8}, bass='[h1 - h1] [h1 - h1] [h1 - h1] [h1 - h1]'),
            dict(tempo=100, form="A:4", chords="C7", drums={'kick': 'X..x..X...x.X...', 'maracas': 'XxxxXxxxXxxxXxxx'}, gtr=('[(1 3 5 1\'){strum} - - (1 3 5 1\'){strum}] [- - (1 3 5 1\'){strum} -] [- - (1 3 5 1\'){strum} -] [(1 3 5 1\'){strum} - . .]', dict(role='chords', at='E3')))])
def _(w):
    if w.song is None: return
    T = [t for t in w.song.tracks.values() if t.plays and t.role in ('drums', 'bass', 'chords', 'arp') and any(l.of == t.name and _in(w, l) for l in w.lines)]
    S = {t.name: {x: v for x, v in _swing(w, t.name).items() if _feel(w, t, w.bar_of(x)).name != 'dilla'} for t in T}
    near = lambda a, b, x: min(((u, v) for u in S[a][x] for v in S[b][x]), key=lambda q: abs(q[0] - q[1])); ms = lambda q, x: abs(q[0] - q[1]) * 60000 / _bpm(w, x)
    for a, b in itertools.combinations(S, 2):                    # 一段一段地看：只错一段，放在全曲里比例很小
        for _, lo, hi, _ in w.sections:
            c = sorted(x for x in set(S[a]) & set(S[b]) if lo - E <= x < hi - E); bad = [x for x in c if ms(near(a, b, x), x) > 25]
            if len(bad) >= 3 and len(bad) >= .5 * len(c):
                x = bad[0]; u, v = near(a, b, x); yield Hit(x, (a, b), f"后半拍 {a} 落在拍内 {u:.0%}、{b} 落在 {v:.0%}，差 {ms((u, v), x):.0f} 毫秒（这一段 {len(c)} 拍里有 {len(bad)} 拍这样）")


@rule("swing_too_wide_fast", "快板摇摆比过大", "jazz", "应当", "鼓手的短音守在约 100 毫秒，速度越快摇摆越平；短音短于 80 毫秒还守 2:1，听来像跳房子",
      fix="feel=\"swing_auto\"，镲写八分格", exceptions="无", source="Friberg & Sundström 2002",
      bad=dict(tempo=280, form="A:4", drums={'ride': T8}), good=dict(tempo=280, form="A:4", drums=({'ride': 'x x x x x x x x'}, dict(feel='swing=1.2'))))
def _(w):
    if w.song is None: return
    for tr, d in _drums(w).items():
        if not ({'ride', 'hat', 'brush_tap'} & set(d)): continue
        S = {x: g for x, v in _swing(w, tr).items() if (1 - (g := max(v))) * 60000 / _bpm(w, x) < 80 and g > .6}
        if len(S) >= 8: x = min(S); yield Hit(x, (tr,), f"{_bpm(w, x):g} BPM 下短音只有 {(1-S[x])*60000/_bpm(w, x):.0f} 毫秒，摇摆比 {S[x]/(1-S[x]):.1f}:1")


@rule("swing_on_compound", "复拍子或奇数拍上又套八分摇摆", "*", "必须", "摇摆把两个八分一长一短配对；6/8、12/8 三个八分一拍，7/8 又有单数组，一配对就把拍子拆错",
      fix="去掉这些轨的 feel，或给这几小节写 s.feel(\"B\", \"straight\")；想要洗牌感直接用 12/8 平奏；只摇十六分写 swing=…,grid=16", exceptions="grid=16 的十六分摇摆", source="拍号定义",
      bad=dict(meter="6/8", lead=('1 2 3 4 5 6', dict(feel='swing_medium'))), good=dict(meter="6/8", lead='1 2 3 4 5 6'))
def _(w):
    if w.song is None: return
    bs = [b for b, m in enumerate(w.meters) if m.den >= 8 and max(m.groups) > 2]
    if not bs: return
    bad = {}
    for t in w.song.tracks.values():
        if any((f := _feel(w, t, b)).swing != 1 and f.grid == .5 for b in bs):
            L = _bars(w, [n for l in w.lines if l.of == t.name for n in l.notes]); x = [b for b in bs if (f := _feel(w, t, b)).swing != 1 and f.grid == .5 and any(not _at(p, 0) for p, _ in L.get(b, ()))]
            if x: bad[t.name] = x[0]
    if bad: b = min(bad.values()); yield Hit(w.bars[b], tuple(bad), f"{'、'.join(bad)} 的八分摇摆用在 {w.meters[b].text} 上")


@rule("feel_wrong_meter", "律动模板与拍号不合", "*", "必须", "维也纳圆舞曲律动把第 2 拍提前，只对 3/4 有意义；放进别的拍号每小节错位不同", fix="换 feel，或把拍号改成 3/4", exceptions="无", source="律动模板定义",
      bad=dict(lead=('1 2 3 4', dict(feel='waltz_viennese'))), good=dict(meter="3/4", lead=('1 2 3', dict(feel='waltz_viennese'))))
def _(w):
    if w.song is None: return
    for t in w.song.tracks.values():
        if t.plays:
            b = next((b for b in range(len(w.bars)) if w.meters[b].text != '3/4' and _feel(w, t, b).name == 'waltz_viennese' and any(l.of == t.name and any(w.bar_of(n.beat) == b for n in l.notes) for l in w.lines)), None)
            if b is not None: yield Hit(w.bars[b], (t.name,), f"{t.name} 的 waltz_viennese 用在 {w.meters[b].text}")


def _ride_bars(w):
    """爵士叮叮镲型（每拍都打，2 与 4 后有短音）的小节 → {小节: {拍: 力度}}"""
    out = {}
    for tr, d in _drums(w).items():
        for b, v in _bars(w, _lane({0: d}, 'ride', 'brush_tap')).items():
            if abs(_len(w, b) - 4) < E and not any(.1 < p % 1 < .45 for p, _ in v) and all(any(_at(p, q) for p, _ in v) for q in range(4)) and all(any(q + .45 < p < q + .8 for p, _ in v) for q in (1, 3)): out[b] = (tr, {q: next(n.vel for p, n in v if _at(p, q)) for q in range(4)})
    return out


SPANG = '[x . .] [X . x] [x . .] [X . x]'


@rule("ride_accent_one_three", "叮叮镲重音在一三", "jazz", "应当", "摇摆的叮叮镲重心在 2、4；重音放 1、3 就成了进行曲", fix="2、4 拍写 X，1、3 拍写 x", exceptions="传统两拍爵士、300 以上平打", source="Riley《The Art of Bop Drumming》",
      bad=dict(form="A:4", drums={'ride': '[X . .] [x . x] [X . .] [x . x]', 'pedalhat': '. x . x'}), good=dict(form="A:4", drums={'ride': SPANG, 'pedalhat': '. x . x'}))
def _(w):
    R = _ride_bars(w); bad = [b for b, (_, v) in R.items() if v[0] + v[2] > 1.05 * (v[1] + v[3])]
    if len(bad) >= 2 and len(bad) > .5 * len(R): yield Hit(w.bars[min(bad)], (R[min(bad)][0],), f"{len(bad)} 小节叮叮镲的 1、3 拍重于 2、4 拍")


@rule("jazz_hihat_two_four", "爵士脚踩镲不在二四", "jazz", "应当", "四拍摇摆里左脚把踩镲踩在 2、4，是全队的反拍参照", fix="pedalhat=\". x . x\"", exceptions="现代的打散时值、慢板鼓刷、鼓独奏（请破格）", source="Riley《The Art of Bop Drumming》",
      bad=dict(form="A:8", drums={'ride': SPANG}), good=dict(form="A:8", drums={'ride': SPANG, 'pedalhat': '. x . x'}))
def _(w):
    R = _ride_bars(w); h = _bars(w, _lane(_drums(w), 'pedalhat', 'hat'))
    bad = [b for b in R if not all(any(_at(p, q) for p, _ in h.get(b, ())) for q in (1, 3))]
    if len(R) >= 4 and len(bad) > .5 * len(R): yield Hit(w.bars[min(bad)], (R[min(bad)][0],), f"{len(R)} 小节摇摆里有 {len(bad)} 小节脚踩镲没踩在 2、4")


@rule("swing_hat_open_closed", "摇摆踩镲开合写反", "jazz blues", "必须", "用踩镲走摇摆时 1、3 拍打开、2、4 拍闭合，“嚓—嚓”的闭合声正是反拍", fix="openhat=\"x . x .\"，2、4 拍及其短音写 hat",
      exceptions="全闭的洗牌踩镲", source="Modern Drummer 2012-01 Swing Hi-Hat",
      bad=dict(form="A:2", drums={'openhat': '. x . x', 'hat': '[x . .] [. . x] [x . .] [. . x]'}), good=dict(form="A:2", drums={'openhat': 'x . x .', 'hat': '[. . .] [x . x] [. . .] [x . x]'}))
def _(w):
    for tr, d in _drums(w).items():
        if 'ride' in d or 'hat' not in d: continue
        sw = {b for b, v in _bars(w, d['hat'] + d.get('openhat', [])).items() if abs(_len(w, b) - 4) < E and sum(.6 < p % 1 < .7 for p, _ in v) >= 2}
        o = [(p, n) for b, v in _bars(w, d.get('openhat', [])).items() if b in sw for p, n in v]; bad = [n for p, n in o if _at(p, 1, 3)]
        if len(bad) >= 2 and len(bad) > sum(_at(p, 0, 2) for p, _ in o): yield Hit(bad[0].beat, (tr,), f"{tr} 的开镲有 {len(bad)} 次落在 2、4 拍")


@rule("half_time_shuffle_tempo", "半速洗牌慢了一倍", "blues pop jazz", "应当", "三连格、军鼓只在第 3 拍的半速洗牌，速度应写 115–175；写成 110 以下，两次反拍隔两秒多",
      fix="速度写 115–175；或保留 80–90，把反拍写到 2、4、三连写成十六分三连", exceptions="有意拖到极慢的 dub 化", source="《Fool in the Rain》约 130、《Rosanna》约 86（反拍记在 2、4）",
      bad=dict(tempo=88, form="A:4", drums={'hat': T8, 'snare': '[. o .] [. o .] [X o .] [. o .]'}), good=dict(tempo=132, form="A:4", drums={'hat': T8, 'snare': '[. o .] [. o .] [X o .] [. o .]'}))
def _(w):
    for tr, d in _drums(w).items():
        s, h, bad = _bars(w, d.get('snare', [])), _bars(w, _lane({0: d}, 'hat', 'ride')), []
        for b, v in s.items():
            top = max(n.vel for _, n in v); acc = [p for p, n in v if n.vel > .8 * top]
            if len(v) >= 4 and abs(_len(w, b) - 4) < E and len(acc) == 1 and _at(acc[0], 2) and sum(.6 < p % 1 < .7 for p, _ in h.get(b, ())) >= 3 and _bpm(w, w.bars[b]) < 110: bad.append(b)
        if len(bad) >= 2: yield Hit(w.bars[bad[0]], (tr,), f"{_bpm(w, w.bars[bad[0]]):g} BPM 的半速洗牌，反拍隔 {240/_bpm(w, w.bars[bad[0]]):.1f} 秒")


@rule("triplet_vs_sixteenth", "三连音和直十六分糊在一起", "blues jazz pop hiphop", "应当",
      "两条伴奏打击声部在同一拍一条走三连、一条走十六分，第二击只差十二分之一拍，听来是打不齐", fix="统一细分；真要复节奏就用 claim(\"polyrhythm\", …) 写明并留一层守拍",
      exceptions="一小节以内的加花；声明的复节奏", source="细分一致常规",
      bad=dict(form="A:4", drums={'hat': '[x x x x] [x x x x] [x x x x] [x x x x]', 'conga_hi': '[x x x] [x x x] [x x x] [x x x]'}), good=dict(form="A:4", drums={'hat': '[x x x x] [x x x x] [x x x x] [x x x x]', 'conga_hi': 'x . x x . x . x'}))
def _(w):
    T, S = collections.defaultdict(dict), collections.defaultdict(dict)
    for tr, d in _drums(w).items():
        for k, ns in d.items():
            for n in ns:
                f = (n.beat + 1e-6) % 1; x = math.floor(n.beat + 1e-6)
                if _at(f, 1 / 3, 2 / 3): T[x][f'{tr}.{k}'] = 1
                elif _at(f, .25, .75): S[x][f'{tr}.{k}'] = 1
    for a, b in _runs([x for x in T if x in S and set(T[x]) != set(S[x])], 8):
        if not _claimed(w, a, 'polyrhythm', 'groove'): yield Hit(float(a), (*T[a], *S[a]), f"连着 {b-a+1} 拍，{'、'.join(T[a])} 走三连、{'、'.join(S[a])} 走十六分")


# ───────── 节拍与速度 ─────────
def _heads(groups): return frozenset(itertools.accumulate((0, *groups[:-1])))


@functools.lru_cache(None)
def _regroup(groups): return [(q, _heads(q)) for q in sorted(set(itertools.permutations(groups))) if q != groups]


@rule("additive_group_drift", "奇数拍各轨分组不一致", "*", "必须", "7/8、5/8 之类的拍子靠低音、和弦、底鼓共同标出分组；拍号写 2+2+3 而低音走 3+2+2，听者找不到拍",
      fix="低音、和弦、底鼓都落在拍号写的组首，或改拍号的分组", exceptions="旋律可自由；声明了 polyrhythm 或 meter_feel 的段落", source="Bartók、巴尔干 aksak 记谱惯例",
      bad=dict(meter="2+2+3/8", form="A:4", bass='1 - - 1 - 1 -'), good=[dict(meter="2+2+3/8", form="A:4", bass='1 - 1 - 1 - -'), dict(meter="3+2+2/8", form="A:4", bass='1 - - 1 - 1 -')])
def _(w):
    bs = [b for b, m in enumerate(w.meters) if m.additive and m.den >= 8]
    if len(bs) < 2: return
    V = {k: _bars(w, v) for k, v in _voices(w, 'bass', 'chords', 'arp').items()} | {f'{t}.底鼓': _bars(w, _lane({0: d}, *KICKS)) for t, d in _drums(w).items()}
    for name, by in V.items():
        bad = []
        for b in bs:
            m = w.meters[b]; G = _heads(m.groups); S = {round(p / m.unit, 2) for p, _ in by.get(b, ())}
            if G <= S or len(S) > len(G) + 1: continue
            alt = next((q for q, H in _regroup(m.groups) if H <= S), None)
            if alt and not _claimed(w, w.bars[b], 'polyrhythm', 'meter_feel'): bad.append((b, alt))
        if len(bad) >= 2: yield Hit(w.bars[bad[0][0]], (name,), f"拍号是 {w.meters[bad[0][0]].text}，{name} 却按 {'+'.join(map(str, bad[0][1]))} 起音（{len(bad)} 小节）")


@rule("chord_off_unit", "奇数拍小节里和弦从中间劈开", "*", "必须", "7/8、5/8、9/8 小节平分成两半会落在两个八分之间，那里没有任何拍点，和弦不能换在那儿",
      fix="按分组写格数，让新和弦落在组首：2+2+3 写 “C@4 F@3”", exceptions="无", source="拍号定义",
      bad=dict(meter="2+2+3/8", chords="C@3.5 F@3.5", lead='1 2 3 4 5 6 7'), good=dict(meter="2+2+3/8", chords="C@4 F@3", lead='1 2 3 4 5 6 7'))
def _(w):
    for a, _, c in w.chords:
        m = w.meter_at(a + E); u = max(0.0, w.pos(a + E) - E)
        if m.den >= 8 and m.num % 2 and abs(u / m.unit - round(u / m.unit)) > .05: yield Hit(a, (), f"和弦 {c.symbol or c.roman} 换在 {m.text} 第 {u/m.unit+1:g} 个八分的位置")


@rule("compound_as_simple", "6/8 写成了 3/4，或反过来", "classical romantic modal pop film", "应当", "6/8 是两拍各分三，3/4 是三拍各分二；所有声部连着几小节只落在对方的拍点上，拍号就写错了",
      fix="改拍号，或让低音回到本拍号的拍点", exceptions="终止前一两小节的赫米奥拉；声明的 6/8 与 3/4 交替", source="Lerdahl & Jackendoff 的节拍规则；Gould《Behind Bars》",
      bad=dict(meter="6/8", form="A:4", lead='1 - 2 - 3 -', bass='1 - 5 - 5 -'), good=dict(meter="6/8", form="A:4", lead='1 - 2 3 - 5', bass='1 - - 5 - -'))
def _(w):
    A = _bars(w, [n for l in w.lines for n in l.notes if _in(w, l)]); bad = []
    for b, m in enumerate(w.meters):
        P = {round(p / m.unit, 2) for p, _ in A.get(b, ())}
        if (m.num, m.den) == (6, 8) and {2, 4} <= P and 3 not in P or (m.num, m.den) == (3, 4) and P == {0, 1.5}: bad.append(b)
    for a, b in _runs(bad, 4):
        if not _claimed(w, w.bars[a], 'meter_feel', 'polyrhythm'): yield Hit(w.bars[a], (), f"{w.meters[a].text} 里连着 {b-a+1} 小节全体只落在{'三个四分' if w.meters[a].den == 8 else '两个附点四分'}上")


@rule("downbeat_lost", "第一拍没人守", "classical counterpoint romantic modal pop electronic film", "应当", "没有鼓的段落里连着六小节以上，全体没有一个声部在小节头起音，听者会把切分听成新的强拍，错拍效果反而消失",
      fix="每两到四小节让低音、底鼓或和弦回到第 1 拍一次", exceptions="有鼓守拍的段落（雷鬼、斯卡本来就空着第 1 拍）；引子、散板", source="Krebs《Fantasy Pieces》：错位要有参照才成立",
      bad=dict(form="A:8", lead='. 1 - 2 - 3 - 5', bass='. 1 - - - 5 - -'), good=dict(form="A:8", lead='. 1 - 2 - 3 - 5', bass='1 - - - 5 - - -'))
def _(w):
    A = _bars(w, [n for l in w.lines for n in l.notes]); D = {w.bar_of(n.beat + E) for l in w.lines if l.drums for n in l.notes}
    if sum(not l.drums for l in w.lines) < 2: return
    bad = [b for b, v in A.items() if b not in D and len(v) > 2 and not any(_at(p, 0) for p, _ in v)]
    for a, b in _runs(bad, 6): yield Hit(w.bars[a], (), f"连着 {b-a+1} 小节没有任何声部在小节头起音")


@rule("pulse_speed", "拍速快慢离谱", "classical counterpoint romantic modal pop jazz blues film latin african", "应当",
      "裸数字的速度按四分计；6/8 写 60，附点四分只有 40。复拍子按附点四分、混合拍按八分算出的拍速不在人能打的范围里", fix="写明单位：tempo=\"q.=60\" 表示附点四分 60", exceptions="按八分打拍的极慢板（附点四分 32 以上不报）", source="速度记号惯例",
      bad=dict(meter="6/8", tempo=40, form="A:2", lead='1 2 3 4 5 6'), good=dict(meter="6/8", tempo=90, form="A:2", lead='1 2 3 4 5 6'))
def _(w):
    if w.song is None: return
    last = None
    for b, m in enumerate(w.meters):
        q = _bpm(w, w.bars[b] + E); k = (m.text, round(q)); r = q / 1.5 if m.compound else None; e = q * 2 if m.additive and m.den == 8 else None
        if k != last and (r and not 32 <= r <= 200 or e and not 80 <= e <= 600):
            yield Hit(w.bars[b], (), f"{m.text} 四分 {q:g}，即" + (f"附点四分 {r:.0f}" if r else f"八分 {e:.0f}"))
        last = k


@rule("waltz_bass_on_one", "圆舞曲低音不在第一拍", "classical romantic pop jazz", "应当", "“蹦擦擦”靠低音在 1、和弦在 2 和 3；低音不落 1，三拍就站不住", fix="低音写 “h1 . .”，和弦写 “. x x”",
      exceptions="赫米奥拉小节、玛祖卡、爵士圆舞曲的四拍叠三拍", source="圆舞曲伴奏惯例",
      bad=dict(meter="3/4", form="A:6", chords="C", k=('. x x', dict(role='chords')), bass='. h1 -'), good=dict(meter="3/4", form="A:6", chords="C", k=('. x x', dict(role='chords')), bass='h1 - -'))
def _(w):
    bass = _bars(w, [n for v in _voices(w, 'bass').values() for n in v])
    for name, ns in _voices(w, 'chords').items():
        c = _bars(w, ns); wz = [b for b, v in c.items() if abs(_len(w, b) - 3) < E and w.meters[b].den == 4 and {round(p, 2) for p, _ in v} == {1, 2}]
        bs = [b for b in wz if b in bass]; bad = [b for b in bs if not any(_at(p, 0) for p, _ in bass[b])]
        if len(bs) >= 4 and len(bad) > .3 * len(bs): yield Hit(w.bars[bad[0]], ('bass',), f"{len(bs)} 小节圆舞曲伴奏里低音有 {len(bad)} 小节不在第 1 拍")


@rule("compound_backbeat", "6/8 套鼓的军鼓落点不对", "pop blues", "应当", "6/8 慢歌的反拍是第 4 个八分，12/8 是第 4 与第 10 个（半速时第 7 个）；军鼓重击落在别处，三连拍会听成三拍子",
      fix="6/8 写 snare=\". . . X . .\"", exceptions="吉格、贝贝之类的民族鼓型（没有底鼓军鼓对打）", source="布鲁斯与灵魂乐 12/8 鼓型",
      bad=dict(meter="6/8", tempo=90, form="A:4", drums={'kick': 'x . . . . .', 'snare': '. . X . X .', 'hat': 'x x x x x x'}), good=dict(meter="6/8", tempo=90, form="A:4", drums={'kick': 'x . . . . x', 'snare': '. . . X . .', 'hat': 'x x x x x x'}))
def _(w):
    for tr, d in _drums(w).items():
        s, k = _bars(w, _lane({0: d}, *SNARES[:5])), _bars(w, _lane({0: d}, *KICKS)); n, bad = 0, []
        for b, v in s.items():
            m = w.meters[b]
            if not m.compound or m.num not in (6, 12) or b not in k: continue
            top = max(x.vel for _, x in v); n += 1
            if not any(_at(p % 3, 1.5) or m.num == 12 and _at(p, 3) for p, x in v if x.vel > .9 * top): bad.append(b)
        if n >= 4 and len(bad) > .5 * n: yield Hit(w.bars[bad[0]], (f'{tr}.snare',), f"{n} 小节里有 {len(bad)} 小节军鼓重击不在反拍")


# ───────── 合奏的时间 ─────────
@rule("kick_bass_flam", "底鼓与低音错成双响", "pop electronic hiphop", "应当", "谱面同一格的底鼓与低音，演奏后差 10–35 毫秒，低频听来是一下变两下",
      fix="两轨用同一个 feel、把低音的 late 归零，或干脆错到下一格", exceptions="同一个 feel 自带的推拖（雷鬼、dilla）", source="Danielsen 等对低频起音同步的研究",
      bad=dict(form="A:4", chords="C", drums={'kick': 'x x x x'}, bass=('h1 h1 h1 h1', dict(late=20))), good=dict(form="A:4", chords="C", drums={'kick': 'x x x x'}, bass='h1 h1 h1 h1'))
def _(w):
    if w.song is None: return
    S = w.song; K = [t for t in S.tracks.values() if t.role == 'drums' and t.plays]; B = [t for t in S.tracks.values() if t.role == 'bass' and t.plays]
    for k in K:
        for b in B:
            if S.pulse(k) == S.pulse(b) and k.late == b.late: continue
            ks = {round(x, 2): t for x, t, n in _perf(w).get(k.name, []) if n.p.get('drum') in KICKS}
            d = [(round(x, 2), abs(t - ks[round(x, 2)]) * 1000) for x, t, _ in _perf(w).get(b.name, []) if round(x, 2) in ks]
            bad = [x for x, e in d if 10 <= e <= 35]
            if len(d) >= 8 and len(bad) > .4 * len(d): yield Hit(bad[0], (k.name, b.name), f"{len(d)} 处同格里有 {len(bad)} 处差 10–35 毫秒，中位 {statistics.median(e for _, e in d):.0f} 毫秒")


@rule("everyone_late", "所有轨一起拖后", "*", "应当", "拖后是相对的：每条轨都写了同向的 late，彼此之间没有差别，只是整曲晚到", fix="至少让底鼓或踩镲 late=0，别的轨相对它拖",
      exceptions="只有一条轨", source="微时值是声部间关系",
      bad=dict(lead=('1 2 3 4', dict(late=15)), bass=('1 1 1 1', dict(late=12))), good=dict(lead=('1 2 3 4', dict(late=15)), bass='1 1 1 1'))
def _(w):
    if w.song is None: return
    L = [t.late for t in w.song.tracks.values() if t.plays]
    if len(L) >= 2 and (min(L) > 5 or max(L) < -5): yield Hit(None, tuple(w.song.tracks), f"{len(L)} 条轨的 late 全在 {min(L):g} 到 {max(L):g} 毫秒，没有参照")


@rule("rubato_ensemble", "伴奏里有人自由速度，有人不跟", "*", "应当", "写了 feel=\"rubato\" 的轨随同一条松紧曲线前后移动；伴奏声部有的写了、有的没写，谱上同一刻的音能差到十分之一秒", fix="写给全体：Song(feel=\"rubato\") 或 s.feel(\"A\", \"rubato\")；要指定在哪里放慢，写 s.tempo(\"A\", \"72>60\")",
      exceptions="旋律自己拖抢、伴奏守拍（偷时）；不起拍的长音", source="自由速度属于全体共用的速度图",
      bad=dict(k=('1 3 5 3', dict(role='chords', feel='rubato')), bass='1 5 1 5'), good=[dict(lead=('1 2 3 4', dict(feel='rubato')), bass=('1 5 1 5', dict(feel='rubato'))), dict(lead=('1 2 3 4', dict(feel='rubato')), bass='1 5 1 5'), dict(k=('1 3 5 3', dict(role='chords', feel='rubato')), bass='1 - - -')])
def _(w):
    if w.song is None: return
    T = [t for t in w.song.tracks.values() if t.plays and t.role not in ('lead', 'voice', 'counter') and sum(len(l.notes) for l in w.lines if l.of == t.name) > max(1, len(w.bars))]
    for b in range(len(w.bars)):
        on = [t.name for t in T if _feel(w, t, b).flow]
        if on and len(on) < len(T): yield Hit(w.bars[b], tuple(on), f"{'、'.join(on)} 在自由速度，{'、'.join(t.name for t in T if t.name not in on)} 照原速走"); return


class _G(dict): bpm = (68, 90); name = 'lofi'      # 例子用：带速度区间的鼓型


@rule("groove_tempo", "鼓型用在离谱的速度", "*", "建议", "每个鼓型有它成立的速度区间，超出一成半以上，疏密与重量都变了：慢型加快像倒带，快型放慢像散架",
      fix="换速度，或换一个型：python -m yue find \"拉丁 4/4 bpm=180\"", exceptions="有意的融合（请破格）", source="patterns.py 各鼓型的 bpm 区间（经验值）",
      bad=dict(tempo=200, drums=_G(kick='x . x .')), good=[dict(tempo=80, drums=_G(kick='x . x .')), dict(form="A:2 A':2", tempo=80, tempos={"A'": 160}, drums=_G(kick='x . x .'), **{"drums@A'": dict(kick='x . . .')})])
def _(w):
    if w.song is None: return
    for t in w.song.tracks.values():
        said = set()
        for p, _, bars in t.owned():
            if not p.get('bpm') or id(p) in said: continue
            a = bars[0]; q = w.song.tm.bpm(w.song.barb[a] + E); lo, hi = p['bpm']
            if not lo / 1.15 <= q <= hi * 1.15: said.add(id(p)); yield Hit(w.song.barb[a], (t.name,), f"{p['tag']} 的速度区间是 {lo}–{hi}，这里 {q:g}")


@rule("meter_change_uncued", "换拍号没有落点", "*", "应当", "换拍号的第一小节若没有声部在小节头起音，听者不知道拍子变了", fix="新拍号第 1 拍给低音、底鼓或和弦",
      exceptions="前面停一拍以上再进；单线散板", source="Gould《Behind Bars》换拍号一章",
      bad=dict(form="A:2 B:2", meters={'B': '3/4'}, lead='[. 1]', bass='[. 1]'), good=dict(form="A:2 B:2", meters={'B': '3/4'}, lead='1', bass='1'))
def _(w):
    if len([l for l in w.lines if l.notes]) < 2: return
    for b in range(1, len(w.bars)):
        if w.meters[b].text == w.meters[b - 1].text: continue
        B = w.bars[b]; ns = [n for l in w.lines for n in l.notes if B - 1 < n.end and n.beat < B + _len(w, b)]
        if any(abs(n.beat - B) < E for n in ns) or not any(n.beat >= B for n in ns) or not any(n.end > B - 1 and n.beat < B - E for n in ns): continue
        yield Hit(B, (), f"换到 {w.meters[b].text}，第 1 拍没有任何声部起音")


# ───────── 主张 ─────────
VAL = dict(w=4, h=2, q=1, e=.5, s=.25, t=.125)


def note_value(x):
    """'q' 'e.' 'q3'（三连四分）'s5'（五连十六分）→ 四分音符数"""
    b, r = VAL.get(str(x)[:1]), str(x)[1:]
    if b is None or r not in ('', '.', '3', '5', '6', '7'): raise YueError(f"时值“{x}”认不出：w h q e s t 后面可加 .（附点）或 3 5 6 7（连音），如 q. e3 s5")
    return b * {'': 1, '.': 1.5, '3': 2 / 3, '5': 4 / 5, '6': 4 / 6, '7': 4 / 7}[r]


def _find(w, name):
    """轨名或 轨.鼓件 → 音；找不到就报错并列出可用的名字"""
    ns = sorted((n for l in w.lines if name in (l.name, l.of) for n in l.notes), key=lambda n: n.beat)
    if not ns: raise YueError(f"主张里没有叫“{name}”的声部；可用 {'、'.join(dict.fromkeys(x for l in w.lines for x in (l.of, l.name)))}")
    return ns


@claim("polyrhythm", "复节奏：两个声部在同一段时长里各自等分，等分数互质，同起同落",
       bad=[dict(form="A:2", meter="3/4", a='1 1 1', b='1 1 1', claims=[('polyrhythm', 'A', '3:2', 'a', 'b')]), dict(form="A:2", a='1 1 1 1', b='1 1', claims=[('polyrhythm', 'A', '4:2', 'a', 'b')])],
       good=[dict(form="A:2", meter="3/4", a='1 1 1', b='[1 1]@3', claims=[('polyrhythm', 'A', '3:2', 'a', 'b')]),
             dict(form="A:4", drums={'hat': '[x x x]@4', 'kick': 'x x x x'}, claims=[('polyrhythm', 'A', '3:4', 'drums.hat', 'drums.kick')])],
       ratio=(REQ, None, "几对几，如 3:2（前一个数是 a 的等分数）"), a=(REQ, None, "轨名，鼓件写 轨.鼓件"), b=(REQ, None, "另一条轨"), beats=(None, None, "一轮占几个四分音符，默认一小节"))
def _(w, a, b, p):
    try: r = [int(x) for x in str(p['ratio']).split(':')]; assert len(r) == 2 and min(r) > 1
    except Exception: raise YueError(f"polyrhythm 的 ratio“{p['ratio']}”要写成 3:2 这样，两个数都大于 1")
    if math.gcd(*r) > 1: yield Hit(a, (), f"{p['ratio']} 不互质，约分后是 {r[0]//math.gcd(*r)}:{r[1]//math.gcd(*r)}，只是倍数关系，不构成复节奏"); return
    T = float(p['beats'] or w.meter_at(a + E).bar); n = int((b - a) / T + E)
    if not n: yield Hit(a, (), f"一轮 {T:g} 拍，比这一段还长"); return
    for k, name in zip(r, (p['a'], p['b'])):
        ns = [x for x in _find(w, name) if a - E <= x.beat < b - E]
        for i in range(n):
            c0 = a + i * T; c = [((x.beat - c0) * k / T, x) for x in ns if c0 - E <= x.beat < c0 + T - E]
            on = [x for q, x in c if abs(q - round(q)) < .03]; miss = k - len({round(q) for q, _ in c if abs(q - round(q)) < .03}); ex = [x for q, x in c if abs(q - round(q)) >= .03]
            if miss: yield Hit(c0, (name,), f"{name} 这一轮没有把 {T:g} 拍等分成 {k} 下，缺 {miss} 下"); break
            if ex and statistics.mean(x.vel for x in on) < statistics.mean(x.vel for x in ex) + .05: yield Hit(ex[0].beat, (name,), f"{name} 在 {k} 等分之外还有同样重的起音，听不出 {k} 下"); break


@claim("metric_modulation", "节拍转换：换段处旧速度的某个时值等于新速度的某个时值，新 BPM = 旧 BPM × 新时值 ÷ 旧时值",
       bad=[dict(form="A:2 B:2", lead='[1 2 3] [1 2 3] [1 2 3] [1 2 3]', claims=[('metric_modulation', 'B', 'e3', 'e')]), dict(form="A:2 B:2", lead='1 2 3 4', claims=[('metric_modulation', 'B', 's', 's')])],
       good=dict(form="A:2 B:2", lead='1 2 3 4 5 6 7 1\'', claims=[('metric_modulation', 'B', 'e', 'e')]),
       old=(REQ, None, "旧速度里的时值：q e s，可加 . 或 3 5 6 7，如 e3 = 三连八分"), new=(REQ, None, "新速度里与它等长的时值"))
def _(w, a, b, p):
    o, n = note_value(p['old']), note_value(p['new'])
    if a < E: yield Hit(a, (), "这一段就是开头，前面没有旧速度可换算"); return
    q0, q1 = _bpm(w, a - E), _bpm(w, a + E); want = q0 * n / o
    if abs(q1 / want - 1) > .006: yield Hit(a, (), f"旧 {p['old']} = 新 {p['new']} 要求新速度 {want:.2f}，现在是 {q1:.2f}")
    for lo, hi, v, nm in ((max(0, a - 2 * w.meter_at(a - E).bar), a, o, '旧段末尾'), (a, min(b, a + 2 * w.meter_at(a + E).bar), n, '新段开头')):
        t = [sorted({round(x.beat, 4) for x in l.notes if lo - E <= x.beat < hi - E}) for l in w.lines]
        if not any(any(abs(y - x - v) < .02 for x, y in zip(z, z[1:])) for z in t): yield Hit(lo, (), f"{nm}两小节没有任何声部奏出 {p['old'] if nm[0] == '旧' else p['new']} 的脉动，听者抓不住公共时值")


@claim("clave", "这一段的 clave 方向与种类：响棒、鼓壳、钢琴顽固型都要和它一致",
       bad=[dict(form="A:4", drums={'clave': CL23}, claims=[('clave', 'A', '3-2')]), dict(form="A:4", chords="Cm7", p=('x . x x . x . x | . x . x . x . x', dict(role='chords')), claims=[('clave', 'A', '3-2')])],
       good=[dict(form="A:4", drums={'clave': CL32}, claims=[('clave', 'A', '3-2')]), dict(form="A:4", chords="Cm7", p=('x . x x . x . x | . x . x . x . x', dict(role='chords')), claims=[('clave', 'A', '2-3')])],
       dir=(REQ, ('3-2', '2-3'), "从哪一侧开始"), type=('son', ('son', 'rumba', 'bossa'), "种类"), note=('8', ('8', '16'), "8 = 一侧占一小节 4/4（八分记谱）；16 = 一侧占半小节 4/4 或一小节 2/4"))
def _(w, a, b, p):
    H = 2 if p['note'] == '16' else 4; xs = [x for x in _windows(w, H) if x is not None and a - E <= x < b - E]; want = {x: p['dir'][0 if i % 2 == 0 else 2] for i, x in enumerate(xs)}
    if len(xs) < 2: yield Hit(a, (), "不足一个 clave 循环（要两小节 4/4，或写 note=\"16\"）"); return
    got = False; T = {'3': RUM3 if p['type'] == 'rumba' else SON3, '2': BOSSA2 if p['type'] == 'bossa' else TWO}
    for tr, d in _drums(w).items():
        for lane in ('clave', 'rim', 'cascara'):
            c = {x: _cells(d.get(lane, ()), x, H) for x in xs}; c = {x: v for x, v in c.items() if v or v is None}
            if lane == 'rim' and sum(v in (SON3, RUM3, TWO, BOSSA2) for v in c.values()) < .6 * max(1, len(c)) or not c: continue
            if lane == 'cascara': c = {x: v for x, v in _two_bar(c).items() if v in CAS3 | CAS2}      # 别的写法认不出方向，不拿来判
            if not c: continue
            ok = lambda x: c[x] == T[want[x]] if lane != 'cascara' else c[x] in (CAS3 if want[x] == '3' else CAS2)
            bad = [x for x in c if not ok(x)]; got = True
            if len(bad) > .15 * len(c): yield Hit(bad[0], (f'{tr}.{lane}',), f"{lane} 在这里应是{ZH[want[bad[0]]]}（{p['type']} {p['dir']}），实际不是")
    for name, ns in _voices(w, 'chords', 'arp').items():
        c = {x: _cells(ns, x, H) or frozenset() for x in xs}; on = [x for x in xs if 0 in c[x] and len(c[x] & {0, 2, 4, 6}) >= 2]; off = [x for x in xs if len(c[x]) >= 3 and not c[x] & {0, 2, 4, 6}]
        if on and off:
            got = True; bad = [x for x in on if want[x] == '3']
            if len(bad) > len(on) / 2: yield Hit(bad[0], (name,), f"{name} 踩正拍的一侧落在{ZH['3']}")
    if not got: yield Hit(a, (), "没有响棒、鼓壳或分得出两侧的钢琴型，听不出 clave 方向")


def _step(x):
    if isinstance(x, bool) or not isinstance(x, int) or x < 1: raise YueError(f"gap 的 step 从 1 数起，收到 {x!r}")


@claim("gap", "这些小节的某一格没有任何起音：全体让开的洞、一直留空的一击。只查起音，不查从前面延过来的长音",
       bad=dict(chords="C", drums={'kick': 'x x x x'}, claims=[("gap", "A", 4)]), good=dict(chords="C", drums={'kick': 'x x x .'}, claims=[("gap", "A", 4)]),
       step=(REQ, _step, "第几格，从 1 数起"), of=(None, None, "一小节分几格；不写 = 拍数"), tracks=("*", None, "只查哪几轨，逗号隔开"), but=("", None, "哪几轨可以响，逗号隔开"))
def _(w, a, b, p):
    names = {l.of or l.name for l in w.lines}; pick = lambda s: {x.strip() for x in str(s).split(',') if x.strip()}
    for x in (pick(p['tracks']) - {'*'}) | pick(p['but']):
        if x not in names: raise YueError(f"主张 gap 里的轨“{x}”不存在；有 {'、'.join(sorted(names))}")
    use = (names if p['tracks'] == '*' else pick(p['tracks'])) - pick(p['but'])
    for i, t in enumerate(w.bars):
        if not a - E <= t < b - E: continue
        m = w.meters[i]; k = p['of'] or (len(m.beats) if m.compound else m.num)
        if p['step'] > k: raise YueError(f"主张 gap：一小节只有 {k} 格，没有第 {p['step']} 格")
        x = t + (p['step'] - 1) * m.bar / k; who = [l.name for l in w.lines if (l.of or l.name) in use and any(abs(n.beat - x) < .03 for n in l.notes)]
        if who: yield Hit(x, tuple(who), f"第 {p['step']} 格该空着，{'、'.join(who)} 在这里起音")


@claim("meter_feel", "听感上的节拍与记谱不同：half 半速反拍、double 倍速反拍，或写一个拍号（如 4/4 里 3+3+2/8、3/4 里 3/2 的赫米奥拉）",
       bad=[dict(form="A:4", drums={'kick': 'x . x .', 'snare': '. x . x'}, claims=[('meter_feel', 'A', 'half')]), dict(form="A:4", a='1 1 1 1', b='1 1 1 1', claims=[('meter_feel', 'A', '3+3+2/8')])],
       good=[dict(form="A:4", drums={'kick': 'x . . .', 'snare': '. . x .'}, claims=[('meter_feel', 'A', 'half')]), dict(form="A:4", a='1 . . 1 . . 1 .', b='1 - - 5 - - 1 -', claims=[('meter_feel', 'A', '3+3+2/8')]),
             dict(form="A:2", meter="3/4", a='1 - 1 | - 1 -', b='1 - 5 | - 1 -', claims=[('meter_feel', 'A', '3/2')])],
       feel=(REQ, None, "half、double，或一个拍号"))
def _(w, a, b, p):
    f = str(p['feel'])
    if f in ('half', 'double'):
        by = _bars(w, [n for n in _lane(_drums(w), *SNARES) if a - E <= n.beat < b - E]); bs = [i for i, x in enumerate(w.bars) if a - E <= x < b - E]; bad = []
        for i in bs:
            v = by.get(i, []); top = max((n.vel for _, n in v), default=0); q = {round(x, 2) for x, n in v if n.vel > .85 * top}; L = _len(w, i)
            if not (q == {L / 2} if f == 'half' else {x + .5 for x in range(int(L))} <= q): bad.append(i)
        if len(bad) > .25 * len(bs): yield Hit(w.bars[bad[0]], (), f"{len(bs)} 小节里有 {len(bad)} 小节反拍不在" + ("小节正中（4/4 的第 3 拍）" if f == 'half' else "每拍的后半"))
        return
    M = Meter.parse(f); L = M.bar
    if abs((b - a) / L - round((b - a) / L)) > E: yield Hit(a, (), f"这一段 {b-a:g} 拍，装不下整数个 {f}"); return
    ns = [n for l in w.lines if a - E <= (l.notes[0].beat if l.notes else -1) or l.notes for n in l.notes if a - E <= n.beat < b - E]
    if not ns: yield Hit(a, (), "这一段没有音"); return
    prof = collections.Counter()
    for n in ns:
        k = 2 if n.line.role == 'bass' or n.line.drums and n.line.name.split('.')[-1] in KICKS else 1.5 if n.line.role == 'chords' else 1
        prof[round((n.beat - a) % L, 3)] += k * n.vel * (1 + min(n.dur, 2) / 4)
    real = {round((w.bars[i] + x - a) % L, 3) for i in range(len(w.bars)) if a - E <= w.bars[i] < b - E for x in w.meters[i].beats}
    C = {round(x, 3) for x in M.beats}; other = (real - C) or {round(i * M.unit, 3) for i in range(M.num)} - C; C0 = C - {0.0}
    mean = lambda S: sum(prof[x] for x in S) / len(S) if S else 0
    miss = [x for x in sorted(C) if not prof[x]]
    if miss: yield Hit(a + miss[0], (), f"{f} 的拍点（第 {miss[0]/M.unit+1:g} 个单位）从来没有起音")
    elif C0 and other and mean(C0) < 1.25 * mean(other): yield Hit(a, (), f"重量没有落在 {f} 的拍点上：那些位置平均 {mean(C0):.1f}，记谱拍点上的其余位置 {mean(other):.1f}")


def _need(D, V, w, bs, who, on, off=(), least=.75, only=False):
    """这些小节里 who（鼓件或角色）在 on 各拍都有起音、off 各拍没有；only = 除 on 外不许有别的。→ 不合的小节"""
    ns = [n for k in who for n in (V.get(k) or _lane(D, k))]; by = _bars(w, ns)
    bad = [b for b in bs if not (all(any(_at(p, q) for p, _ in by.get(b, ())) for q in on) and not any(_at(p, *off) for p, _ in by.get(b, ()) if off) and not (only and any(not _at(p, *on) for p, _ in by.get(b, ()))))]
    return bad if len(bad) > (1 - least) * len(bs) else []


SN = ('snare', 'snare2', 'snare808', 'snare909', 'clap', 'snap', 'rim', 'brush_tap'); KK = ('kick', 'kick2', 'kick808', 'kick909'); LOW = ('bass',)
GROOVE = {   # 名: (中文, 拍号, 速度区间, [(谁, 说法, 必有的拍, 不许有的拍, 只许这些)])；拍位以四分计
    'backbeat': ('二四反拍', '4/4', (60, 220), [(SN, '军鼓或拍手', (1, 3), (), 0)]),
    'four_floor': ('四踩', '4/4', (100, 180), [(KK, '底鼓', (0, 1, 2, 3), (), 0)]),
    'one_drop': ('雷鬼 one drop', '4/4', (110, 190), [(KK, '底鼓', (2,), (0,), 0), (('rim', 'snare'), '鼓边或军鼓', (2,), (), 0)]),
    'skank': ('雷鬼切音', '4/4', (110, 190), [(('chords',), '和弦', (1, 3), (0, 2), 0)]),
    'ska': ('斯卡切音', '4/4', (110, 200), [(('chords',), '和弦', (.5, 1.5, 2.5, 3.5), (0, 1, 2, 3), 0)]),
    'dembow': ('雷击顿 dembow', '4/4', (80, 112), [(KK, '底鼓', (0, 2), (), 0), (SN, '军鼓', (.75, 1.5, 2.75, 3.5), (), 0)]),
    'habanera': ('哈巴涅拉', '2/4', (45, 100), [(('bass', *KICKS), '低音', (0, .75, 1, 1.5), (), 1)]),
    'tresillo': ('三三二', '4/4', (60, 260), [(('bass', *KICKS, 'conga_lo', 'floor', 'dundun', 'djembe_bass'), '低音', (0, 1.5, 3), (), 0)]),
    'samba': ('桑巴', '2/4', (70, 160), [(('surdo',), '苏尔多开音', (1,), (), 0)]),
    'baiao': ('巴伊昂', '2/4', (70, 140), [(('surdo', 'surdo_mute', *KK, 'bass'), '低鼓', (0, .75), (), 0)]),
    'half_time': ('半速', '4/4', (60, 180), [(SN, '军鼓', (2,), (1, 3), 0)]),
    'dnb': ('鼓打贝斯', '4/4', (158, 185), [(SN, '军鼓', (1, 3), (), 0), (KK, '底鼓', (0,), (), 0)]),
    'two_step': ('两步车库', '4/4', (125, 140), [(SN, '军鼓或拍手', (1, 3), (), 0), (KK, '底鼓', (0,), (2,), 0)]),
    'bo_diddley': ('Bo Diddley', '4/4', (80, 230), [((*SN, *TOMS, 'chords', 'maracas'), '节奏型', (0, .75, 1.5, 2.5, 3), (), 0)]),
    'two_feel': ('爵士两拍感', '4/4', (60, 260), [(LOW, '低音', (0, 2), (), 0)]),
    'waltz': ('圆舞曲', '3/4', (60, 220), [(('bass', *KICKS), '低音或底鼓', (0,), (1, 2), 0), (('chords', *SN, 'hat'), '和弦或军鼓', (1, 2), (), 0)]),
    'polonaise': ('波洛奈兹', '3/4', (60, 120), [(('chords', 'bass', *SN), '伴奏', (0, .5, .75, 1, 1.5, 2, 2.5), (), 0)]),
    'siciliana': ('西西里舞曲', '6/8', (45, 105), [(('lead', 'voice', 'chords'), '旋律', (0, .75, 1), (), 0)]),
    'rock_68': ('六八慢歌', '6/8', (60, 150), [(KK, '底鼓', (0,), (), 0), (SN, '军鼓', (1.5,), (0,), 0)])}


@claim("groove", "这一段的律动就是某个有名字的型：核对拍号、速度与骨架击点（四分之三以上的小节做到；加花可以破）",
       bad=[dict(form="A:4", tempo=150, drums={'kick': 'x . x .', 'rim': '. . x .'}, claims=[('groove', 'A', 'one_drop')]), dict(form="A:4", tempo=126, drums={'kick': 'x . x x'}, claims=[('groove', 'A', 'four_floor')]),
            dict(form="A:4", drums={'kick': 'x . x .', 'hat': 'x x x x'}, claims=[('groove', 'A', 'linear')])],
       good=[dict(form="A:4", tempo=150, drums={'kick': '. . x .', 'rim': '. . x .'}, claims=[('groove', 'A', 'one_drop')]), dict(form="A:4", tempo=126, drums={'kick': 'x x x x'}, claims=[('groove', 'A', 'four_floor')]),
             dict(form="A:4", drums={'kick': 'x . x .', 'hat': '. x . x'}, claims=[('groove', 'A', 'linear')])],
       name=(REQ, (*GROOVE, 'linear', 'shuffle'), "型名"))
def _(w, a, b, p):
    bs = [i for i, x in enumerate(w.bars) if a - E <= x < b - E]; D = _drums(w); V = {r: [n for v in _voices(w, r).values() for n in v] for r in ('bass', 'chords', 'lead', 'voice')}
    if p['name'] == 'linear':
        at = collections.Counter(round(n.beat, 2) for d in D.values() for v in d.values() for n in v if a - E <= n.beat < b - E); x = next((t for t in sorted(at) if at[t] > 1), None)
        if x is not None: yield Hit(x, (), "线性律动任何时刻只有一件鼓响，这里有两件同响")
        if not at: yield Hit(a, (), "这一段没有鼓")
        return
    if p['name'] == 'shuffle':
        ns = [n.beat % 1 for d in D.values() for k in ('hat', 'ride', 'snare', 'brush_tap') for n in d.get(k, ()) if a - E <= n.beat < b - E]; t, e = sum(_at(x, 2 / 3) for x in ns), sum(_at(x, .5) for x in ns)
        sw = any((f := _feel(w, x, i)).swing != 1 and f.grid == .5 for x in w.song.tracks.values() if x.name in D for i in bs) if w.song else False
        if t + (e if sw else 0) < .6 * (b - a) or (e > .2 * max(t, 1) and not sw): yield Hit(a, (), f"{b-a:g} 拍里只有 {t} 拍的后半落在三连位，直八分 {e} 个，不成洗牌")
        return
    zh, mt, (lo, hi), need = GROOVE[p['name']]; M = Meter.parse(mt); q = _bpm(w, a + E)
    if not lo <= q <= hi: yield Hit(a, (), f"{zh} 的速度在四分 {lo}–{hi}，现在 {q:g}")
    m = w.meter_at(a + E); r = m.bar / M.bar
    if m.den >= 8 and M.den < 8 or m.compound != M.compound or r not in (1, 2): yield Hit(a, (), f"{zh} 是 {mt}，这里是 {m.text}"); return
    for who, nm, on, off, only in need:
        ex = lambda xs: tuple(x + k * M.bar for k in range(int(r)) for x in xs)
        bad = _need(D, V, w, bs, who, ex(on), ex(off), only=bool(only))
        if bad: yield Hit(w.bars[bad[0]], (), f"{zh}：{nm}应在第 {'、'.join(f'{x/m.unit+1:g}' for x in ex(on))} 拍" + (f"、不在第 {'、'.join(f'{x/m.unit+1:g}' for x in ex(off))} 拍" if off else '') + f"，{len(bs)} 小节里有 {len(bad)} 小节不是")
