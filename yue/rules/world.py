"""中国、日本、印度、阿拉伯与土耳其、甘美兰：各自的调式语法、板眼与节拍圈。

原则：同样的音列在不同传统里走法不同（见 yue/modes.py），所以每条规则都只在声明了那种传统时生效。
偏音、清角变宫之类合法用法以 150 首汉族民歌为准（work/v2/world/han.py）：末音 100% 是正音，清角与变宫直接相跳 0 次，
宫系统外的音占比超过 3% 的只有 3 首。
主张：pure_scale banshi luogu yuyaowei zhisheng kuyin xuangong ｜ tala tihai pakad ｜ iqa jins ｜ colotomy pathet irama kotekan
"""
from .core import rule, claim, claimed, Hit, REQ, NAMES
from ..modes import grammar, gong_of, PENTA, PIAN, MODE_CN, JINS, PATHET
from ..grid import YueError
from ..theory import quarter_name

E = 1e-4
CNM = {v: k for k, v in MODE_CN.items()}
FLAT = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']


def nm(pc):
    """音级 → 音名；中立音写 Eqb，别的离平均律两成半音以上的标音分，如 E-25音分"""
    if q := quarter_name(pc): return q.rstrip('-0123456789')
    d = pc - round(pc); return FLAT[round(pc) % 12] + (f"{d * 100:+.0f}音分" if abs(d) >= .2 else "")
def rel(n): return (n.midi - n.key.tonic_pc) % 12                    # 相对主音的半音
def off(x, tones): return min((min(abs(x - t), 12 - abs(x - t)) for t in tones), default=99)      # 离最近的许可音多远
def share(ns, f): return sum(n.dur for n in ns if f(n)) / max(sum(n.dur for n in ns), 1e-9)
def beatlen(n): m = n.w.meter_at(n.beat); return m.bar / max(len(m.groups), 1)
def near(ts, t, e=.02): return any(abs(x - t) < e for x in ts)
def _ins(g, name, **k):
    """例子用的乐器：不出声，只带登记信息"""
    from ..instruments import instr
    from ..render import Fn
    f = Fn(lambda hz, t, n, r: hz * 0); f.instr = instr(name); f.family = f.instr.family
    return g, dict(source=f, **{'at': 'D4', **k})


def tunes(w):
    """旋律性的单声部线：主旋律、人声、副旋律"""
    ls = w.mono('lead', 'voice', 'melody', 'counter')
    m = w.melody
    return ls if ls or m is None or (w.scope and m.idiom not in w.scope) else [m]


def lanes(w, *names):
    """鼓轨里指定的件 → {件: [起音拍]}"""
    out = {}
    for l in w.lines:
        if not l.drums: continue
        k = l.name.rsplit('.', 1)[-1]
        if not names or k in names: out.setdefault(k, []).extend(n.beat for n in l.notes)
    return {k: sorted(v) for k, v in out.items()}


GONG = ('tamtam', 'gong_ageng', 'gong')


def strikes(w, *names):
    """某件打击乐的起音拍：鼓轨里的件名、轨名或乐器名都认（甘美兰的锣也可以是有音高的轨）"""
    out = {round(t, 4) for v in lanes(w, *names).values() for t in v}
    for l in w.lines:
        if not l.drums and ({l.name, l.of, getattr(l.inst, 'name', '')} & set(names)): out |= {round(n.beat, 4) for n in l.notes}
    return sorted(out)


def phrases(line):
    """乐句：谱里写了 || 就按它分，没有就在休止 ≥1 拍处分"""
    out = []
    for n in line.notes:
        if out and (n.phrase[0] == out[-1][-1].phrase[0] if n.phrase and out[-1][-1].phrase else n.beat - out[-1][-1].end < 1 - E): out[-1].append(n)
        else: out.append([n])
    return out


def runs(w, f):
    """按小节的某种属性分段 → [(起小节, 止小节, 值)]"""
    out = []
    for i, k in enumerate(w.keys):
        v = f(k)
        if out and out[-1][2] == v: out[-1][1] = i + 1
        else: out.append([i, i + 1, v])
    return out


def bar_beat(w, i): return w.bars[i] if i < len(w.bars) else w.end
def loops(w): return bool(w.song is not None and getattr(w.song, 'loop', False)) or w.brief.get('use') == '游戏循环'
def gram(w, trad): return lambda n: (g := grammar(n.key)) and g.trad == trad and g
def penta(k): return gong_of(k)[0] is not None and len(k.scale.steps) == 5


# ───────────── 中国 ─────────────
@rule("cn_pian", "五声调式里偏音当正音用", "chinese", "应当",
      "调名是五声，偏音（清角 变徵 闰 变宫）却站在强拍、拖长或跳进跳出，这类音的时值超过旋律的 5% 且不止一处",
      fix="换成相邻正音（4→3 或 5，7→6 或 1'）；若本来就要用，把调名写成 清乐宫、燕乐徵 这样的七声；若是换宫，用 s.key 写明",
      exceptions="弱位、短时值、级进进出的偏音是经过或辅助，民歌里常见，不算；换宫后偏音成为正音", source="黎英海《汉族调式及其和声》第二、三章；汉族民歌 150 首校准",
      bad=dict(key="C 宫", lead="1 2 F5 - | B5 - F5 - | 5 6 B5 - | 1' - - -"),
      good=[dict(key="C 宫", lead="1 2 3 - | 5 [6 5] 3 - | 5 [6 B5] 1' 6 | 1' - - -"), dict(key="C 清乐宫", lead="1 2 4 - | 5 - 4 - | 7 6 7 - | 1' - - -"),
            dict(key="G 徵", lead="5 [4 B5] 2 1 | 2 - - - | 5 [6 5] 4 2 | 1 - - -")])
def _(w):
    for l in tunes(w):
        ns = [n for n in l.notes if penta(n.key)]; bad = []
        for n in ns:
            g, _ = gong_of(n.key); x = round((n.midi - g) % 12, 3)
            if off(x, PIAN) > .35: continue
            u, p, q = beatlen(n), n.prev, n.next
            leap = lambda o: o is None or abs(o.midi - n.midi) > 3.1
            if n.dur >= u - E and (n.strength <= 1 or leap(p) or leap(q)) or n.strength <= 1 and leap(q) or leap(p) and leap(q): bad.append((n, x))
        if len(bad) >= 2 and sum(n.dur for n, _ in bad) > .05 * sum(n.dur for n in ns):
            yield from (Hit(n.beat, (l,), f"{n!r} 是{n.key.name.split()[0]}{gong_of(n.key)[1]}调式里的偏音{PIAN.get(round(x), '')}，却当正音站住了") for n, x in bad)


@rule("cn_foreign", "用了宫系统里没有的音", "chinese", "应当",
      "以宫为 1，五正声加清角 4、变徵 #4、闰 b7、变宫 7 之外只剩 b2 b3 b6；旋律里这三个音占到 3% 以上，或者有一个半拍以上的、前后都不是半音邻音",
      fix="换宫就用 s.key 写出来；只是滑过去的写成滑音 {slide_in} 或 /；否则换回本宫的音", exceptions="一带而过、有半音归宿的变音（3% 以下）；曲中换宫已写明",
      source="黎英海《汉族调式及其和声》；汉族民歌 150 首中超过 3% 的只有 3 首，有孤立外音的只有 1 首", bad=[dict(key="C 宫", lead="1 2 b3 5 | b6 5 b3 2 | 1 - - -"), dict(key="C 宫", lead="1 2 3 5 | 6 5 3 2 | 1 2 3 5 | 6 5 3 2 | 1 2 3 5 | 6 5 b3 5 | 6 5 3 2 | 5 6 1' 6 | 5 3 2 1")], good=dict(key="C 宫", lead="1 2 3 5 | [6 Bb5] 6 5 3 | 1 - - -"))
def _(w):
    for l in tunes(w):
        ns = [n for n in l.notes if gong_of(n.key)[0] is not None]
        bad = [n for n in ns if off((n.midi - gong_of(n.key)[0]) % 12, (1, 3, 8)) < .3 and not n.slur]
        if bad and sum(n.dur for n in bad) <= .03 * sum(n.dur for n in ns): bad = [n for n in bad if n.dur >= .5 and all(o is None or abs(o.midi - n.midi) > 1.1 for o in (n.prev, n.next))]      # 少量的只追究没有半音归宿的
        if bad:
            yield from (Hit(n.beat, (l,), f"{n!r}：{nm(gong_of(n.key)[0])} 宫系统的九个音（五正声加清角变徵闰变宫）里没有它，听上去已经换宫或成了大小调") for n in bad)


@rule("cn_chord_foreign", "五声性调式配了大小调的导音和弦", "chinese", "应当",
      "和弦里出现宫系统外的音（以宫为 1 的 b2 b3 b6）。最常见的是羽调、商调用了和声小调的 V 或 V7，它的三音是升高的导音",
      fix="羽调终止用 v 省三音、bVII→i 或 v7sus4→i；商调用 bVII→i；徵调用 bVII→I 或 IV→I。真要和声小调就把调名写成 A 和声小调",
      exceptions="写明了离调或换宫", source="黎英海《汉族调式及其和声》第十二章", bad=dict(key="A 羽", chords="i | iv | V7 | i", lead="1 3 4 5 | 7 5 4 3 | 4 5 4 3 | 1 - - -"),
      good=[dict(key="A 羽", chords="i | iv | bVII | i", lead="1 3 4 5 | 7 5 4 3 | 4 5 4 3 | 1 - - -"), dict(key="C 宫", chords="I | vi | V | I", lead="1 2 3 5 | 6 5 3 2 | 5 - 3 2 | 1 - - -")])
def _(w):
    out = []
    for a, b, c in w.chords:
        g, _ = gong_of(w.key_at(a))
        if g is None or getattr(c, 'root_pc', None) is None: continue
        x = [(c.root_pc + i) % 12 for i in c.intervals if off((c.root_pc + i - g) % 12, (1, 3, 8)) < .3]
        if x: out.append(Hit(a, (), f"和弦 {getattr(c, 'symbol', '')} 的 {'、'.join(nm(p) for p in x)} 不在 {nm(g)} 宫系统里，一响就成了大小调"))
    yield from out


@rule("cn_tritone_leap", "清角与变宫直接相跳", "chinese", "应当", "旋律里 4 和 7（以宫为 1）相邻，跳出三全音",
      fix="中间垫 5 或 6；或改成 4–b7、3–7 的四五度", exceptions="声明的险腔；秦腔苦音的 4–b7 是纯四度，不触发", source="150 首汉族民歌里一次也没有；童忠良等《中国传统乐理基础教程》",
      bad=dict(key="C 清乐宫", lead="1 2 4 7 | 1' - 5 - | 4 7 6 5 | 1 - - -"), good=dict(key="C 清乐宫", lead="1 2 4 5 | 1' 7 6 5 | 4 5 6 5 | 1 - - -"))
def _(w):
    for l in tunes(w):
        for a, b in l.steps(.01):
            g, _ = gong_of(a.key)
            if g is not None and abs(abs(a.midi - b.midi) - 6) < .1 and {round((a.midi - g) % 12), round((b.midi - g) % 12)} == {5, 11}: yield Hit(b.beat, (l,), f"{a!r} 直接跳到 {b!r}，是清角与变宫之间的三全音")


@rule("cn_chromatic_run", "五声性旋律连续半音级进", "chinese", "应当", "同方向连续三步以上都是半音",
      fix="去掉中间的半音，用滑音（音后加 / 或 {slide_in}）连接两个正音", exceptions="滑音、走手音不算音；现代作品声明", source="150 首汉族民歌校准",
      bad=dict(key="C 宫", lead="5 G#5 A5 Bb5 | B5 1' - - | 6 5 3 - | 1 - - -"), good=dict(key="C 宫", lead="5 6 1' 6 | 5 - 2 - | F5 F#5 5 - | 1 - - -"))
def _(w):
    for l in tunes(w):
        r = d0 = 0
        for a, b in l.steps(.01):
            d = b.midi - a.midi
            r = (r + 1 if d == d0 else 1) if abs(abs(d) - 1) < .05 and not a.slur else 0; d0 = d
            if r == 3 and gong_of(b.key)[0] is not None: yield Hit(b.beat, (l,), f"走到 {b!r} 已连着三步半音，五声性的腔没有这样的走法")


@rule("cn_gong_unheard", "换了宫却没有一个新音", "chinese", "应当", "s.key 换到另一个宫，这一段的旋律、低音与和弦里却没有出现新宫独有的音，听的人不知道换了",
      fix="清角为宫（下五度）让 4 代替 3，变宫为角（上五度）让 7 代替 1，把新音放在强拍；不是真换宫就把 s.key 去掉", exceptions="同宫系统内换主音（C 宫→A 羽）本来就没有新音，不算",
      source="童忠良等《中国传统乐理基础教程》", bad=dict(key="C 宫", keys={"A:3-4": "G 宫"}, lead="1 2 3 5 | 1 - - - | 1 2 5 1 | 1 - - -"),
      good=[dict(key="C 宫", keys={"A:3-4": "G 宫"}, lead="1 2 3 5 | 1 - - - | 1 3 2 3 | 1 - - -"), dict(key="C 宫", keys={"A:3-4": "A 羽"}, lead="1 2 3 5 | 1 - - - | 1 3 4 5 | 1 - - -")])
def _(w):
    rs = runs(w, lambda k: (gong_of(k)[0], tuple(k.scale.steps), k.tonic_pc))
    for (a0, a1, x), (b0, b1, y) in zip(rs, rs[1:]):
        if x[0] is None or y[0] is None or x[0] == y[0]: continue
        old = {round((x[2] + s) % 12) for s in x[1]}; new = {round((y[2] + s) % 12) for s in y[1]} - old
        t0, t1 = bar_beat(w, b0), bar_beat(w, b1)
        got = any(t0 - E <= n.beat < t1 - E and round(n.pc) % 12 in new for l in w.lines if not l.drums for n in l.notes)
        got = got or any(t0 - E <= a < t1 - E and c is not None and c.root_pc is not None and {round(c.root_pc + i) % 12 for i in c.intervals} & new for a, _, c in w.chords)
        if new and not got: yield Hit(t0, (), f"从 {nm(x[0])} 宫换到 {nm(y[0])} 宫，新宫才有的 {'、'.join(nm(p) for p in sorted(new))} 一次也没出现")


@rule("cn_parallel_third", "给五声旋律配机械平行三度", "chinese", "应当", "两条线节奏全同、始终差一个三度，并线里因此冒出的偏音超过一成",
      fix="按五声音列隔一个音走（结果三度四度混用，如 1-3 2-5 3-5 5-1' 6-1'），或用平行四五度、支声", exceptions="苗、侗、壮、布依等本来就有三度多声的民歌；流行二重唱换 pop 语汇",
      source="黎英海《汉族调式及其和声》第十章", bad=dict(key="C 宫", lead="6 5 3 5 | 2 3 2 1", counter=("1' B5 5 B5 | F5 5 F5 3", {'at': 'C5'})),
      good=dict(key="C 宫", lead="6 5 3 5 | 2 3 2 1", counter=("2' 1' 6 1' | 5 6 5 3", {'at': 'C5'})))
def _(w):
    for x, y in w.pairs('lead', 'voice', 'melody', 'counter'):
        m = {round(n.beat, 4): n for n in y.notes}; ps = [(n, m[round(n.beat, 4)]) for n in x.notes if round(n.beat, 4) in m and penta(n.key)]
        if len(ps) < 6 or len(ps) < .85 * max(len(x.notes), len(y.notes)): continue
        th = [min(abs(a.midi - b.midi) % 12, 12) in (3, 4) for a, b in ps]
        if sum(th) < .85 * len(ps): continue
        for l, ns in ((x, [a for a, _ in ps]), (y, [b for _, b in ps])):
            if share(ns, lambda n: off(rel(n), n.key.scale.steps) > .35) > .1:
                n = next(n for n in ns if off(rel(n), n.key.scale.steps) > .35); yield Hit(n.beat, (x, y), f"{x.name} 与 {y.name} 全程平行三度，{l.name} 被带出 {n!r} 这样的偏音"); break


@rule("cn_ban_on_one", "板没有打在板位", "chinese", "必须", "一板一眼（2/4）、一板三眼（4/4）里，拍板（ban）只打每小节第 1 拍；一成以上落在别处就是错",
      fix="ban 只写第 1 拍，眼用板鼓 bangu 点；有板无眼（流水、快板、垛板）把拍号写成 1/4", exceptions="每拍都打的按有板无眼看待，4/4 里固定打 1、3 的按两小节 2/4 合记看待；8/4 加赠板时第 5 拍可有赠板；散板不打",
      source="王耀华、杜亚雄《中国传统音乐概论》板眼", bad=dict(meter="4/4", lead="1 2 3 5 | 6 5 3 2", d={"ban": "....x... | ....x...", "bangu": "x.x.x.x. | x.x.x.x."}),
      good=[dict(meter="4/4", lead="1 2 3 5 | 6 5 3 2", d={"ban": "x....... | x.......", "bangu": "..x.x.x. | ..x.x.x."}), dict(meter="1/4", lead="1 | 2 | 3 | 5", d={"ban": "x. | x. | x. | x."})])
def _(w):
    ts = lanes(w, 'ban').get('ban', []); bars, bad = {}, []
    for t in ts: bars.setdefault(w.bar_of(t), []).append(t)
    for i, hs in bars.items():
        m = w.meters[i]; ps = [t - w.bars[i] for t in hs]
        if m.num < 2 or m.den > 4 or all(near(ps, b) for b in m.beats) or m.num == 4 and len(ps) == 2 and near(ps, 0) and near(ps, 2): continue
        bad += [t for t, p in zip(hs, ps) if p > .02 and not (m.num == 8 and abs(p - 4) < .02)]
    if len(ts) >= 2 and len(bad) > .1 * len(ts): yield Hit(bad[0], ("ban",), f"{len(ts)} 下板里有 {len(bad)} 下不在第 1 拍，眼位上打了板")


@rule("cn_luogu_land", "锣鼓点的收头没落在板上", "chinese", "应当", "一组锣鼓结束、唱腔或主奏接着进来时，最后一击大锣（仓）不在强拍",
      fix="把整组点子前移或后移，让末“仓”落在板上，唱腔从它后面起", exceptions="四击头亮相、急急风切住等后面不接唱腔的；乱锤、纽丝等散打", source="京剧锣鼓经通行字谱（需谱本核对个别点子）",
      bad=dict(meter="4/4", lead=". . . . | . . . . | 1 2 3 5 | 6 - - -", d={"daluo": "x....... | ......x. | ........ | ........", "naobo": "x.x.x.x. | x.x.x.x. | ........ | ........"}),
      good=dict(meter="4/4", lead=". . . . | . . . . | 1 2 3 5 | 6 - - -", d={"daluo": "x....... | x....... | ........ | ........", "naobo": "x.x.x.x. | x....... | ........ | ........"}))
def _(w):
    ts = lanes(w, 'daluo').get('daluo', []); ls = tunes(w)
    if not ls: return
    on = sorted(n.beat for l in ls for n in l.notes)
    for i, t in enumerate(ts):
        bar = w.meter_at(t).bar
        if i + 1 < len(ts) and ts[i + 1] - t < bar - E: continue              # 还没收
        nx = next((x for x in on if x > t + E), None)
        if nx is None or nx - t > bar + E or any(l.at(t) or l.at(t - .5) for l in ls) or w.strength(t) <= 1: continue
        yield Hit(t, ("daluo",), "这一击大锣是收头，后面紧跟唱奏，却没落在板上")


@rule("cn_luogu_over_voice", "大锣铙钹压住唱词", "chinese", "应当", "连续两小节以上，人声正在唱时大锣或铙钹每小节还打两下以上",
      fix="唱腔里只留板鼓、小锣，大锣铙钹放在句逗、过门和收束", exceptions="武场群唱、干牌子、高腔帮腔等本来锣鼓伴唱的", source="京剧锣鼓用法；王耀华、杜亚雄《中国传统音乐概论》",
      bad=dict(meter="4/4", voice=("1 2 3 5 | 6 - 5 - | 3 5 3 2 | 1 - - -", {'role': 'voice'}), d={"daluo": "X...x... | X...x... | X...x... | X...x..."}),
      good=dict(meter="4/4", voice=("1 2 3 5 | 6 - 5 - | 3 5 3 2 | 1 - . .", {'role': 'voice'}), d={"bangu": "x...x... | x...x... | x...x... | x...x...", "daluo": "........ | ........ | ........ | ......x."}))
def _(w):
    ts = [t for v in lanes(w, 'daluo', 'naobo').values() for t in v]
    for l in w.mono('voice'):
        r = 0
        for i in range(len(w.bars)):
            a, b = w.bars[i], bar_beat(w, i + 1); sung = sum(min(n.end, b) - max(n.beat, a) for n in l.notes if n.end > a and n.beat < b)
            r = r + 1 if sung > .6 * (b - a) and len({round(t, 2) for t in ts if a - E <= t < b - E and l.at(t)}) >= 2 else 0
            if r == 2: yield Hit(w.bars[i - 1], (l,), f"{l.name} 正在唱，大锣铙钹连着两小节都打两下以上，压在字上听不清词")


def told_ban(w):
    """声明过板式的地方 → [(板式名, 每小节几拍；0 散，-1 紧打慢唱, 起拍, 止拍)]"""
    return [(n := a[0] if a else kw.get('name'), BAN[n][0], w.song.barb[i], w.song.barb[j]) for _, _, i, j, a, kw in claimed(w, 'banshi')]


@rule("cn_free_too_square", "说是散的，奏出来是方的", "chinese", "建议", "声明了散板、导板、哭头，相邻两小节却是同一个节奏型，按实际秒数每个间隔相差都不到 8%；或声明了摇板，唱的音九成以上正好卡在拍和半拍上",
      fix="散板：让长音长短不一，用 hold、tempo 渐变或不同的时值拆开；摇板：唱腔用 {late}、切分让它脱开板，只在句头句尾会板", exceptions="不足三个音的小节；写了 hold 的小节；散板里有意的重复与回声", source="王耀华、杜亚雄《中国传统音乐概论》板眼",
      bad=[dict(key="D 宫", lead="[1 2] 3 - 5 | [2 3] 5 - 6 | 1' - - -", claims=[("banshi", "*", "散板")]), dict(key="D 宫", meter="1/4", lead="1 | - | 2 | - | 3 | - | 5 | - | 6 | - | 5 | - | 3 | - | 2 | - ", d={"ban": "x."}, claims=[("banshi", "*", "摇板")])],
      good=[dict(key="D 宫", lead="[1 2] 3 - 5 | 2 - - [3 5] | 1' - - -", claims=[("banshi", "*", "散板")]), dict(key="D 宫", meter="1/4", lead="1 | [- 2] | - | [3 - 5] | - | [- 6] | - | [- - 5] | - | 3 | [- 2] | -", d={"ban": "x."}, claims=[("banshi", "*", "摇板")])])
def _(w):
    m = w.melody
    if m is None or w.song is None: return
    for name, n, a, b in told_ban(w):
        ns = [x for x in m.notes if a - E <= x.beat < b - E]
        if n == 0:
            held = {w.bar_of(q) for h, _ in w.song._holds for q in w.song.pos(h)}; prev = None
            for i in range(w.bar_of(a), w.bar_of(b - .01) + 1):
                on = [x.beat for x in ns if w.bar_of(x.beat) == i]; pat = [round(x - w.bars[i], 2) for x in on]; ts = [w.song.tm(x) for x in [*on, bar_beat(w, i + 1)]]; gaps = [y - x for x, y in zip(ts, ts[1:])]
                if prev and len(on) >= 3 and i not in held and prev[0] == pat and all(abs(x / y - 1) < .08 for x, y in zip(gaps, prev[1])): yield Hit(w.bars[i], (m,), f"声明的是{name}，这小节和前一小节同一个节奏，每个间隔只差不到 8%，听起来是有板的")
                prev = None if i in held or len(on) < 3 else (pat, gaps)
        elif n < 0:
            c = [x for x in ns if x.prev is not None and x.next is not None and x.beat - x.prev.end < 1 and x.next.beat - x.end < 1]; u = beatlen(ns[0]) if ns else 1
            on = sum(abs(2 * (x.beat - a) / u - round(2 * (x.beat - a) / u)) < .12 for x in c)
            if len(c) >= 6 and on >= .9 * len(c): yield Hit(a, (m,), f"摇板是紧打慢唱，唱腔该脱开板；这里句中 {len(c)} 个音有 {on} 个正好卡在拍或半拍上，只慢不散")


@rule("cn_ban_void", "板位上什么也没有", "chinese", "建议", "声明了有板的板式、又没写拍板这一轨时，超过两成的小节第 1 拍既没有任何声部起音，也没有长音压着", fix="让伴奏或主奏在板位上落一个音，或加拍板",
      exceptions="只有一个声部的独奏；闪板写在这里就用 s.allow 说明", source="王耀华、杜亚雄《中国传统音乐概论》板眼", bad=dict(meter="2/4", key="C 宫", lead=". 2 | . 5 | . 3 | . 1", bass=(". 1 | . 5 | . 3 | . 1", {}), claims=[("banshi", "*", "原板")]),
      good=dict(meter="2/4", key="C 宫", lead=". 2 | . 5 | . 3 | . 1", bass=("1 . | 5 . | 3 . | 1 .", {}), claims=[("banshi", "*", "原板")]))
def _(w):
    ls = [l for l in w.lines if l.notes]
    if len(ls) < 2 or strikes(w, 'ban'): return
    for name, n, a, b in told_ban(w):
        if n < 1: continue
        bars = range(w.bar_of(a), w.bar_of(b - .01) + 1); void = [i for i in bars if not any(x.beat < w.bars[i] + .05 and x.end > w.bars[i] + .05 for l in ls for x in l.notes)]
        if len(void) > .2 * len(bars): yield Hit(w.bars[void[0]], (), f"{name}的 {len(bars)} 小节里有 {len(void)} 小节板位（第 1 拍）是空的，听的人找不到板")


@rule("cn_hidden_changes", "没写和弦，低声部却自己走出了和弦进行", "chinese", "建议", "没写 chords 的中国语汇里，伴奏声部连续六小节以上每半小节都只是低音加上方五度，低音换过三个以上、其中有四五度跳，与主奏同音的又不到四成",
      fix="让这一轨改弹旋律的骨干音（支声），或只守一两根空弦；真要配和声就写 s.chords", exceptions="只在一两个音上的持续音；声明了 ground、zhisheng 的段落；写了 chords 的新民乐", source="黎英海《汉族调式及其和声》",
      bad=dict(key="D 宫", lead="3 5 6 5 | 3 2 1 2 | 3 5 6 1' | 6 5 3 5 | 6 5 3 2 | 1 2 3 1 | 1 - - -", bass=("1 5 6, 3 | 5, 2 1 5 | 6, 3 5, 2 | 1 5 2 6 | 5, 2 1 5 | 6, 3 5, 2 | 1 5 1 5", {})),
      good=dict(key="D 宫", lead="3 5 6 5 | 3 2 1 2 | 3 5 6 1' | 6 5 3 5 | 6 5 3 2 | 1 2 3 1 | 1 - - -", bass=("1 5 1 5 | 1 5 1 5 | 1 5 1 5 | 1 5 1 5 | 1 5 1 5 | 1 5 1 5 | 1 5 1 5", {})))
def _(w):
    m = w.melody
    if w.chords or m is None or w.song is None: return
    said = [(w.song.barb[x[0]], w.song.barb[x[1]]) for _, _, *x, _, _ in claimed(w, 'ground', 'zhisheng')]
    for l in w.lines:
        if l.drums or l.name == m.name or l.role in ('fx', 'texture', 'perc') or (w.scope and l.idiom not in w.scope): continue
        run = []
        for i in range(len(w.bars) + 1):
            half = []
            if i < len(w.bars) and not any(x - E <= w.bars[i] < y - E for x, y in said):
                L = w.meters[i].bar; q = [[n for n in l.notes if w.bars[i] + k * L / 2 - E <= n.beat < w.bars[i] + (k + 1) * L / 2 - E] for k in (0, 1)]
                half = [min(h, key=lambda n: n.midi) for h in q if len(h) >= 2 and {round(n.midi - min(x.midi for x in h)) % 12 for n in h} == {0, 7}]
            if len(half) == 2: run.append((i, half)); continue
            if len(run) >= 6:
                lows = [n for _, h in run for n in h]; ns = [n for n in l.notes if w.bars[run[0][0]] - E <= n.beat < bar_beat(w, run[-1][0] + 1) - E]; both = [(n, x) for n in ns if (x := m.at(n.beat))]
                if len({round(n.midi) % 12 for n in lows}) >= 3 and any(abs(x.midi - y.midi) in (5, 7) for x, y in zip(lows, lows[1:])) and both and sum(off((n.midi - x.midi) % 12, (0,)) < .3 for n, x in both) < .4 * len(both):
                    yield Hit(w.bars[run[0][0]], (l,), f"{l.name} 连着 {len(run)} 小节都是低音加五度，低音走 {'–'.join(nm(n.midi % 12) for n in lows[:6])}…，听上去是和弦伴奏，不是支声")
            run = []


# ───────────── 调式的收束与停顿（中、日、印、阿拉伯共用） ─────────────
@rule("mode_final", "全曲末音不是这个调式能收的音", "chinese maqam raga japanese", "应当",
      "中国五声性调式以末音定调，木卡姆收在主音，raga 收在主音或能停的音，日本音阶收在核音；末音不合就说明调名写错或没有收住。末音 = 最后起音的那个声部的音：主旋律停在半句上、由别的声部落回主音，算收住",
      fix="末音改到该落的音；或者承认它，把调名改成真正的落音（同宫系统里换主音即可，音不变、级数要重排）", exceptions="循环音乐；套曲中段接下一曲",
      source="汉族民歌 150 首末音全部是正音；maqamworld.com；小泉文夫四音列论", bad=[dict(idiom="chinese", key="D 羽", lead="1 3 4 5 | 7 5 4 3 | 5 4 3 5 | 4 - - -"), dict(idiom="maqam", key="D hijaz", lead="1 2 3 4 | 5 4 3 4 | 5 6 7 6 | 5 - - -")],
      good=[dict(idiom="chinese", key="D 羽", lead="1 3 4 5 | 7 5 4 3 | 5 4 3 7, | 1 - - -"), dict(idiom="chinese", key="D 羽", lead="1 3 4 5 | 7 5 4 3 | 1 5 - - | - . . .", bass=("1 - - - | 4 - - - | 5 - - - | . 3 (1, 5,) -", {})), dict(idiom="maqam", key="D hijaz", lead="1 2 3 4 | 5 4 3 4 | 5 4 3 2 | 1 - - -"), dict(idiom="japanese", key="D 都节", lead="5 6 5 4 | 2 1 2 4 | 5 6 5 4 | 5 - - -")])
def _(w):
    m = w.melody
    if m is None or loops(w) or (w.scope and m.idiom not in w.scope): return
    def fits(n):
        gr = grammar(n.key)
        return off(rel(n), (0,)) <= .35 if gong_of(n.key)[0] is not None else not gr or off(rel(n), gr.rests if gr.trad in ('raga', '日本') else gr.finals) <= .35
    n = m.notes[-1]; ends = [l.notes[-1] for l in w.lines if l.notes and not l.drums and l.role in ('lead', 'voice', 'melody', 'counter', 'bass')]; t = max(e.beat for e in ends) if ends else 0
    z = min((e for l in w.lines if any(e.line is l for e in ends) for e in l.notes if abs(e.beat - t) < E), key=lambda e: e.midi, default=n)       # 最后起音的那一下；是双音就看低的
    if z.beat > n.beat + E:
        if fits(z): return
        if z.line.role != 'bass': n = z
    x, (g, md), gr = rel(n), gong_of(n.key), grammar(n.key)
    if g is not None:
        d = round((n.midi - g) % 12) % 12
        if off(x, (0,)) > .35: yield Hit(n.beat, (m,), f"末音是 {n!r}，不是主音 {n.key.tonic}" + (f"；照末音定调这是 {nm(n.pc)} {CNM[d]}（同属 {nm(g)} 宫系统），不是 {n.key.tonic} {md}" if d in CNM else "，而且落在偏音上，没有收住"))
    elif gr and off(x, gr.rests if gr.trad in ('raga', '日本') else gr.finals) > .35:
        yield Hit(n.beat, (m,), f"{gr.name} 该收在 {'、'.join(nm((t + n.key.tonic_pc) % 12) for t in (gr.rests if gr.trad in ('raga', '日本') else gr.finals))}，末音却是 {n!r}")


@rule("phrase_rests", "乐句总停在站不住的音上", "japanese maqam raga chinese", "应当",
      "四句以上，过半的句尾不在这个调式能停的音：日本是核音（都节、民谣、律、琉球都是 1 4 5），木卡姆是主音、ghammaz 与次级主音，raga 是能停的音，中国是五正声",
      fix="句尾改到能停的音，或让中间音级进落过去", exceptions="故意悬着的半句；几个音的碎句", source="小泉文夫四音列论（mtosmt.org/issues/mto.24.30.4）；maqamworld.com ghammaz",
      bad=[dict(idiom="japanese", key="D 都节", lead="5 4 2 - || 6 5 6 - || 4 5 6 - || 5 4 2 - "), dict(idiom="maqam", key="D bayati", lead="1 2 3 2 || 2 3 4 2 || 3 2 3 6 || 6 5 6 2")],
      good=[dict(idiom="japanese", key="D 都节", lead="5 4 2 1 || 6 5 5 - || 4 2 4 - || 2 1 1 -"), dict(idiom="maqam", key="D bayati", lead="1 2 3 1 || 2 3 4 4 || 5 4 3 4 || 3 2 1 1")])
def _(w):
    for l in tunes(w):
        ps = [p for p in phrases(l) if len(p) >= 3]; bad = []
        for p in ps:
            n = p[-1]; gr = grammar(n.key); r = n.key.scale.steps if penta(n.key) else gr.rests if gr and (gr.trad != "raga" or gr.known) else None
            if r and off(rel(n), r) > .35: bad.append((n, r))
        if len(ps) >= 4 and len(bad) > .5 * len(ps):
            n, r = bad[0]; yield Hit(n.beat, (l,), f"{len(ps)} 句里 {len(bad)} 句停在外面（如 {n!r}）；这个调式的停处是 {'、'.join(nm((t + n.key.tonic_pc) % 12) for t in r)}")


# ───────────── 印度 ─────────────
@rule("raga_foreign", "出现 raga 里没有的音", "raga", "必须", "调名是具体的 raga，却有不属于它上行、下行和惯用点缀音的音（一触即过的不算）",
      fix="删掉，或换成 raga 里相邻的音；转到另一支 raga 就用 s.key 写明", exceptions="mishra（混合）raga、thumri、dhun 要声明", source="Bhatkhande《Kramik Pustak Malika》；各 raga 见 yue/modes.py",
      bad=dict(key="C raga malkauns", lead="1 3 4 G5 | 6 G5 4 D5 | 3 4 3 1 | 1 - - -"), good=[dict(key="C raga malkauns", lead="1 3 4 6 | 7 6 4 3 | 4 3 7, 1 | 1 - - -"), dict(key="C raga khamaj", lead="C5 E5 F5 G5 | A5 B5 C6 - | Bb5 A5 G5 F5 | E5 D5 C5 -")])
def _(w):
    out = []
    for l in w.lines:
        if l.drums or (w.scope and l.idiom not in w.scope): continue
        for n in l.notes:
            g = grammar(n.key)
            if g and g.trad == "raga" and g.status != "未核实" and n.dur >= .15 and off(rel(n), g.tones) > .6: out.append(Hit(n.beat, (l,), f"{n!r} 不属于 {g.name}（它只有 {' '.join(nm((t + n.key.tonic_pc) % 12) for t in g.tones)}）"))
    yield from sorted(out, key=lambda h: h.beat)


def _in_phrase(g, *ns):
    """这几个音是不是该 raga 特征句里的一截（bageshri 的 4 5 6 b3 就带着 5）"""
    q = [round(rel(n)) % 12 for n in ns]
    return any([round(v) % 12 for v in p[i:i + len(q)]] == q for p in g.phrases for i in range(len(p)))


@rule("raga_varjit_up", "上行用了该 raga 上行省去的音", "raga", "应当", "级进上行穿过一个只许下行出现的音（varjit）", fix="改走上行形；只想点一下就写成倚音 {kan}",
      exceptions="曲折进行（vakra）的 raga 与特征句里本来就有的走法不查；各 gharana 说法不同时声明", source="Bhatkhande；en.wikipedia.org/wiki/Bageshri", bad=dict(key="C raga khamaj", lead="C5 D5 E5 F5 | G5 A5 B5 C6 | Bb5 A5 G5 F5 | E5 D5 C5 -"),
      good=[dict(key="C raga khamaj", lead="C5 E5 F5 G5 | A5 B5 C6 - | Bb5 A5 G5 F5 | E5 D5 C5 -"), dict(key="C raga bageshri", lead="C5 Eb5 F5 A5 | Bb5 C6 Bb5 A5 | F5 G5 A5 Eb5 | D5 C5 - -")])
def _(w):
    out = []
    for l in tunes(w):
        for a, b in l.steps(.01):
            c = b.next; g = grammar(b.key)
            if g and g.trad == "raga" and c and c.beat - b.end < .02 and a.midi < b.midi < c.midi and c.midi - a.midi <= 7 and b.dur >= .2 and off(rel(b), g.varjit) < .3 and not _in_phrase(g, a, b, c):
                u = [nm((t + b.key.tonic_pc) % 12) for t in g.up]; out.append(Hit(b.beat, (l,), f"{a!r}–{b!r}–{c!r} 上行穿过 {nm(b.pc)}，{g.name} 上行只走 {' '.join(u)}"))
    yield from out


TWO = {'lalit', 'kedar', 'hamir', 'bihag', 'basant', 'poorvi', 'jog', 'jaijaiwanti', 'kafi', 'bhairavi'}


@rule("raga_two_forms", "同一音级的两种形态紧挨着", "raga", "应当", "一级的高低两形（如自然 7 与降 7）直接相邻", fix="中间隔主音或邻音，如 desh 的 7 1' b7 6 5",
      exceptions="lalit、kedar、hamir、bihag 等本来就有两个 4 相邻的", source="Bhatkhande（vivadi 与两形并用的惯例）", bad=dict(key="C raga desh", lead="C5 D5 F5 G5 | B5 Bb5 A5 G5 | F5 E5 D5 - | C5 - - -"),
      good=dict(key="C raga desh", lead="C5 D5 F5 G5 | B5 C6 Bb5 A5 | G5 F5 E5 D5 | C5 - - -"))
def _(w):
    for l in tunes(w):
        for a, b in l.steps(.01):
            g = grammar(b.key)
            if g and g.trad == "raga" and g.name not in TWO and {round(rel(a)), round(rel(b))} in ({1, 2}, {3, 4}, {5, 6}, {8, 9}, {10, 11}) and not a.slur and off(rel(a), g.tones) < .3 and off(rel(b), g.tones) < .3:
                yield Hit(b.beat, (l,), f"{a!r} 与 {b!r} 是同一级的两形，{g.name} 里不直接相连")


@rule("raga_vadi_weight", "vadi、samvadi 没有分量", "raga", "应当", "除主音外时值最长的三个音里，既没有 vadi 也没有 samvadi；同音列的 raga 就靠重心区分",
      fix="长音、句尾优先放 vadi 与 samvadi", exceptions="16 个音以下的短句；流派异说", source="Bhatkhande 体系各 raga 的 vadi/samvadi",
      bad=dict(key="C raga yaman", lead="C5 D5 F#5 G5 | A5 - F#5 - | D5 F#5 G5 A5 | F#5 - D5 G5 | A5 - D5 - | C5 - - -"), good=dict(key="C raga yaman", lead="B4 D5 E5 - | G5 F#5 E5 D5 | E5 - B4 D5 | F#5 G5 E5 - | B4 - D5 - | C5 - - -"))
def _(w):
    m = w.melody
    if m is None or len(m.notes) < 16: return
    g = grammar(m.notes[0].key)
    if not g or g.trad != "raga" or g.vadi is None: return
    d = {}
    for n in m.notes: d[round(rel(n)) % 12] = d.get(round(rel(n)) % 12, 0) + n.dur
    top = [p for p in sorted(d, key=d.get, reverse=True) if p][:3]; want = [round(x) for x in (g.vadi, g.samvadi) if x]
    t = m.notes[0].key.tonic_pc
    if want and not set(want) & set(top): yield Hit(m.notes[0].beat, (m,), f"{m.name} 这一轨：{g.name} 该以 {'、'.join(nm((x + t) % 12) for x in want)} 为重心，现在最长的却是 {'、'.join(nm((x + t) % 12) for x in top)}")


@rule("raga_chords", "给 raga 换和弦", "raga", "必须", "raga 语汇里写了两个以上不同根音的和弦：换根音就毁掉了相对主音的听法", fix="只留 tanpura 式持续音（1 与 5，无 5 的 raga 用 1 与 4 或 1 与 7）",
      exceptions="融合、宝莱坞、电影配乐请把语汇写成 film 或 pop", source="Jairazbhoy《The Rāgs of North Indian Music》", bad=dict(key="C raga yaman", chords="I | vi | II | V", lead="B4 D5 E5 - | G5 F#5 E5 D5 | E5 - B4 D5 | C5 - - -"),
      good=dict(key="C raga yaman", chords="I5", lead="B4 D5 E5 - | G5 F#5 E5 D5 | E5 - B4 D5 | C5 - - -"))
def _(w):
    rs = {}
    for a, b, c in w.chords:
        if getattr(c, 'root_pc', None) is not None: rs.setdefault(round(c.root_pc) % 12, a)
    if len(rs) > 1: yield Hit(sorted(rs.values())[1], (), f"和弦根音换了 {len(rs)} 个（{'、'.join(nm(r) for r in rs)}），raga 只有一个不动的主音")


@rule("raga_drone", "没有主音持续音", "raga", "应当", "八小节以上的 raga 旋律，八成以上的小节里没有别的声部给出主音", fix="加一轨 tanpura 式持续音：1 与 5；malkauns 用 1 与 4，marwa、puriya、sohni 用 1 与 7",
      exceptions="鼓独奏；西塔琴、萨朗吉自带共鸣弦的短独奏", source="Jairazbhoy《The Rāgs of North Indian Music》", bad=dict(key="C raga bhupali", lead="1 2 3 5 | 6 5 3 - | 5 3 2 - | 3 - - - | 1 2 3 5 | 6 5 3 - | 5 3 2 6, | 1 - - -"),
      good=dict(key="C raga bhupali", lead="1 2 3 5 | 6 5 3 - | 5 3 2 - | 3 - - - | 1 2 3 5 | 6 5 3 - | 5 3 2 6, | 1 - - -", pad=("(1 5) - - - | - - - - | - - - - | - - - - | (1 5) - - - | - - - - | - - - - | - - - -", {'role': 'pad', 'at': 'C3'})))
def _(w):
    m = w.melody
    if m is None or len(w.bars) < 8: return
    g = grammar(m.notes[0].key)
    if not g or g.trad != "raga": return
    sa = [n for l in w.lines if l is not m and not l.drums for n in l.notes if off(rel(n), (0,)) < .3]
    bare = [i for i in range(len(w.bars)) if not any(n.beat < bar_beat(w, i + 1) - E and n.end > w.bars[i] + E for n in sa)]
    if len(bare) > .8 * len(w.bars): yield Hit(w.bars[bare[0]], (m,), f"{len(w.bars)} 小节里 {len(bare)} 小节除了主奏 {m.name}，没有别的声部给出主音 {m.notes[0].key.tonic}，听者无从判断每个音的位置")


@rule("raga_sa_shift", "中途改了主音高度", "raga", "必须", "s.key 改变了主音：Sa 从头到尾不动，换 raga 只换音列", fix="主音保持不变，只换后面的 raga 名（ragamalika）", exceptions="演示 murchhana；电影音乐换语汇",
      source="Jairazbhoy《The Rāgs of North Indian Music》", bad=dict(key="C raga bhupali", keys={"A:3-4": "D raga bhupali"}, lead="6, 1 2 3 | 5 3 2 1 | 6, 1 2 3 | 1 - - -"),
      good=dict(key="C raga bhupali", keys={"A:3-4": "C raga malkauns"}, lead="6, 1 2 3 | 5 3 2 1 | 7, 1 3 4 | 1 - - -"))
def _(w):
    for (a0, a1, x), (b0, b1, y) in zip(rs := runs(w, lambda k: round(k.tonic_pc, 2)), rs[1:]): yield Hit(bar_beat(w, b0), (), f"主音从 {nm(x)} 挪到 {nm(y)}，持续音和鼓的定音都跟不过来")


LOWISH = {'darbari', 'malkauns', 'puriya', 'mian_malhar'}      # 本来就在低音区见长


def tala_spans(w): return [(a[0] if a else kw.get('name'), float((a[1] if len(a) > 1 else kw.get('matra')) or 1), w.song.barb[i], w.song.barb[j]) for _, _, i, j, a, kw in claimed(w, 'tala')]


@rule("raga_nyasa", "长停在这支 raga 不停的音上", "raga", "建议", "主奏反复停在能停的音之外：没有鼓的段落里一个音连同重拨满 2 秒且达全段中位时值两倍，有 tala 的段落里落在 sam 上且满两拍；同一音级三次以上",
      fix="改停到 vadi、samvadi 或能停的音（find 该 raga 名可以看到），这个音只经过", exceptions="滑音途中；各派说法不同；停音没有出处的 raga 不查", source="tanarang.com 各 raga 的 Vishranti Sthan（停音），见 yue/sources.py",
      bad=dict(key="C raga yaman", tempo=60, lead="7, 2 [3 4] 7 | [6 5] 7, [2 3] 6 | 4 - - [3 2] | 3 5 [6 7] 5 | 4 - - [3 2] | 7, 2 3 5 | 4 - - [3 2] | 1 - - -"),
      good=dict(key="C raga yaman", tempo=60, lead="7, 2 [3 4] 7 | [6 5] 7, [2 3] 6 | 3 - - [4 3] | 2 5 [6 7] 5 | 3 - - [4 3] | 7, 2 3 5 | 3 - - [4 2] | 1 - - -"))
def _(w):
    m = w.melody
    if m is None or len(m.notes) < 12: return
    g = grammar(m.notes[0].key)
    if not g or g.trad != "raga" or not g.known: return
    held = []
    for n in m.notes:
        if held and abs(held[-1][0].midi - n.midi) < .1 and n.beat - held[-1][1] < .3: held[-1][1] = n.end
        else: held.append([n, n.end])
    sec = lambda a, b: w.song.tm(b) - w.song.tm(a) if w.song is not None else (b - a) * 60 / w.tempo
    med = sorted(sec(n.beat, e) for n, e in held)[len(held) // 2]; sp = tala_spans(w); bad = {}
    for n, e in held:
        tl = next((x for x in sp if x[2] - E <= n.beat < x[3] - E), None)
        long = e - n.beat >= 2 - E and tl[0] in TALA and abs((n.beat - tl[2]) % (TALA[tl[0]][0] * tl[1])) < .05 if tl else sec(n.beat, e) >= 2 and sec(n.beat, e) >= 2 * med
        if long and not n.slur and not any(k[0] in SLIDE - {'vib'} for k in n.marks) and off(rel(n), g.rests) > .35 and off(rel(n), g.tones) < .35: bad.setdefault(round(rel(n)) % 12, []).append(n)
    for ns in bad.values():
        if len(ns) >= 3: yield Hit(ns[0].beat, (m,), f"{m.name} 有 {len(ns)} 次长停在 {ns[0]!r}，{g.name} 能停的音是 {' '.join(nm((x + ns[0].key.tonic_pc) % 12) for x in g.rests)}")


@rule("raga_tanpura_free", "坦布拉跟着鼓的拍子拨", "raga", "应当", "坦布拉是自己循环的底子，不守 tala：有鼓的段落里六圈以上、八成的 sam 都正好落在它一轮的第一下；或者跟着速度曲线，最长一轮和最短一轮的秒数差到三分之一以上",
      fix="按秒循环：play(\"*\", \"5, 1 1 1,\", cycle=4.8)，整条每 4.8 秒走一遍，不跟小节和速度", exceptions="写了 cycle= 的；整块按着的持续音；swarmandal 刮奏、融合与电影写法用 s.allow 说明", source="Clayton《Time in Indian Music》：tanpura 与 tala 无关",
      bad=dict(key="C raga bhupali", form="A:24", lead="1 2 3 5 | 6 5 3 2 | 3 - 2 - | 1 - - -", pad=("5, 1 1 1, | - - - -", dict(role="pad", at="C3")), claims=[("tala", "*", "keherwa")]),
      good=[dict(key="C raga bhupali", form="A:24", lead="1 2 3 5 | 6 5 3 2 | 3 - 2 - | 1 - - -", pad=("5, 1 1 1,", dict(role="pad", at="C3", play=dict(cycle=4.8))), claims=[("tala", "*", "keherwa")]), dict(key="C raga bhupali", form="A:24", lead="1 2 3 5 | 6 5 3 2 | 3 - 2 - | 1 - - -", pad=("(1, 5,) - - -", dict(role="pad", at="C3")), claims=[("tala", "*", "keherwa")])])
def _(w):
    for k in {l.of or l.name for l in w.lines if not l.drums}:
        ls = [l for l in w.lines if (l.of or l.name) == k and l.notes and (w.scope is None or l.idiom in w.scope)]
        if w.song is not None and any(p['cycle'] for p, *_ in w.song.tracks[k].owned()): continue
        if not ls or not (ls[0].role == 'pad' or any(x in k.lower() for x in ('tanpura', 'tambura', '坦布拉'))): continue
        ns = sorted((n for l in ls for n in l.notes), key=lambda n: n.beat); q = [round(n.midi, 1) for n in ns]
        if len(ns) < 24 or len(set(q)) > 4 or any(y.beat - x.beat < .02 for x, y in zip(ns, ns[1:])): continue      # 整块按着的持续音不是坦布拉
        p = next((p for p in range(3, 9) if len(set(q[:p])) > 1 and sum(x == y for x, y in zip(q, q[p:])) >= .95 * (len(q) - p)), 0)
        if not p: continue
        heads = [ns[i].beat for i in range(0, len(ns), p)]; sams = [a + c * TALA[t][0] * u for t, u, a, b in tala_spans(w) if t in TALA for c in range(int((b - a) / (TALA[t][0] * u) + E))]
        hit = [s for s in sams if near(heads, s, .06)]
        if len(sams) >= 6 and len(hit) >= .8 * len(sams): yield Hit(hit[0], (k,), f"{k} 每圈都在 sam 上重新从第一根弦拨起（{len(sams)} 圈里 {len(hit)} 圈），成了节奏声部")
        ts = [w.song.tm(b) for b in heads] if w.song is not None else []; d = [y - x for x, y in zip(ts, ts[1:]) if .5 < y - x < 12]
        if len(d) >= 8 and max(d) > 1.35 * min(d): i = d.index(min(d)); yield Hit(heads[i], (k,), f"{k} 一轮 {p} 下，慢的地方 {max(d):.1f} 秒，快的地方 {min(d):.1f} 秒，跟着主奏的速度跑了；坦布拉的快慢是自己的")


@rule("raga_gat_register", "有鼓的段落老待在主奏弦够不着的低区", "raga", "建议", "西塔尔在声明了 tala 的段落里，过半时值低于主奏弦（baj）的空弦音，而且连续八圈以上：主题的家通常在中音 Sa 上下，低区留给 alap",
      fix="gat 的主题移到中音区（at 高一个八度），低音区只作展开再翻回来", exceptions="darbari、malkauns、puriya 等以低音区见长的 raga；surbahar、sarod", source="西塔尔定弦：baj 弦定在中音 Sa 下方的 Ma",
      bad=dict(key="C raga yaman", form="A:16", lead=_ins("7, 2 3 5 | 3 2 7, 1 | 5, 6, 7, 2 | 1 - - -", "sitar", at="C3"), claims=[("tala", "*", "keherwa")]), good=dict(key="C raga yaman", form="A:16", lead=_ins("7, 2 3 5 | 3 2 7, 1 | 5, 6, 7, 2 | 1 - - -", "sitar", at="C4"), claims=[("tala", "*", "keherwa")]))
def _(w):
    m = w.melody
    if m is None or getattr(m.inst, 'name', '') != 'sitar': return
    g = grammar(m.notes[0].key)
    if g and g.name in LOWISH: return
    baj = 60 + m.notes[0].key.tonic_pc % 12 - 7
    for t, u, a, b in tala_spans(w):
        if t not in TALA: continue
        ns = inside(m, a, b); c = (b - a) / (TALA[t][0] * u)
        if c >= 8 and ns and share(ns, lambda n: n.midi < baj - .5) > .5: yield Hit(a, (m,), f"{m.name} 在 {t} 的 {c:.0f} 圈里有 {share(ns, lambda n: n.midi < baj - .5):.0%} 的时值低于主奏弦空弦 {nm(baj % 12)}{int(baj) // 12 - 1}，鼓一起来主题听不清")


# ───────────── 中立音与律制 ─────────────
ACC = ('chords', 'pad', 'arp', 'bass', 'texture')
SLIDE = {'slide_in', 'glide', 'bend', 'vib', 'meend', 'gamak', 'cry', 'kan', 'slide_out', 'fall', 'scoop'}


@rule("quarter_clash", "中立音与平均律音同响打架", "maqam gamelan raga african chinese japanese", "必须", "两个音同时响半拍以上，音级差（八度内）在 25–75 音分之间：听上去是走音",
      fix="中立音写进调名（\"D rast\"），别只在一个声部手写音分；或伴奏改空五度、持续音，让中立音只由旋律唱", exceptions="滑音、揉弦、弯音途经的；蓝调语汇的蓝音对大三和弦；几个音分的成对失谐不算；木卡姆与甘美兰的伴奏声部由 chord_off_tuning 报", source="Touma《The Music of the Arabs》",
      bad=[dict(idiom="maqam", key="D", lead="1 2 3{-50c} - | 3{-50c} 4 3{-50c} - | 1 - - -", counter=("1 - 3 - | 3 - 3 - | 1 - - -", {'at': 'D4'})), dict(idiom="maqam", key="D rast", lead="1 2 3 - | 3 4 3 - | 1 - - -", counter=("1 - 3{+50c} - | 3{+50c} - 3{+50c} - | 1 - - -", {'at': 'D4'}))],
      good=dict(idiom="maqam", key="D rast", chords="I5", lead="1 2 3 - | 3 4 3 - | 1 - - -", pad=("x - - - | x - - - | x - - -", {'role': 'pad', 'at': 'D3'})))
def _(w):
    ns = sorted((n for l in w.lines if not l.drums and (w.scope is None or l.idiom in w.scope) for n in l.notes if n.dur >= .5), key=lambda n: n.beat); live, out = [], []
    for n in ns:
        live = [m for m in live if m.end - n.beat >= .5]
        for m in live:
            if any(o.line.idiom in ('maqam', 'gamelan') and o.line.role in ACC for o in (n, m)): continue
            x = abs(n.midi - m.midi) % 12; x = min(x, 12 - x)
            if .25 < x < .75 and min(n.end, m.end) - n.beat >= .5 and not any(k[0] in SLIDE for o in (n, m) for k in o.marks): out.append(Hit(n.beat, (n.line, m.line), f"{m.line.name} 与 {n.line.name} 同时差 {x * 100:.0f} 音分（都近似 {nm(round(m.pc))}），像跑调")); break
        live.append(n)
    yield from out


@rule("chord_off_tuning", "伴奏的音不在这套音律里", "maqam gamelan", "必须", "调里有中立音（或是 slendro、pelog），伴奏声部却奏着别的律的三音六音，和本调的同级音差 25–75 音分：多半是 Song(tuning=…) 盖过了调自带的律，或伴奏写了绝对音名、手写了音分",
      fix="删掉 Song 的 tuning；含中立音的木卡姆只用避开中立级的和弦（bayati 的 i、iv、bIII，rast 的 I5、IV5）或空五度；甘美兰不写和弦，用骨干、加花、锣分层", exceptions="ajam、nahawand、kurd、hijaz 等没有中立音的木卡姆可以配和声；和弦音已吸附到本调音律的不算；融合作品换语汇",
      source="Touma；en.wikipedia.org/wiki/Slendro", bad=[dict(idiom="maqam", key="D rast", tuning="12tet", lead="1 2 3 4 | 5 4 3 2 | 1 - - -", pad=("(D3 F#3 A3) - - - | (G3 B3 D4) - - - | (D3 F#3 A3) - - -", {'role': 'pad'})), dict(idiom="gamelan", key="C slendro", tuning="12tet", lead="1 2 3 5", pad=("(C3 E3 G3) - - -", {'role': 'pad'}))],
      good=[dict(idiom="maqam", key="D bayati", chords="i | iv | i", lead="1 2 3 4 | 4 3 2 - | 1 - - -", pad=("x - - - | x - - - | x - - -", {'role': 'pad', 'at': 'D3'})), dict(idiom="gamelan", key="C slendro", lead="1 2 3 5", pad=("(1 5) - - -", {'role': 'pad', 'at': 'C3'}))])
def _(w):
    out, seen = [], set()
    for l in w.lines:
        if l.drums or l.role not in ACC or (w.scope and l.idiom not in w.scope): continue
        for n in l.notes:
            k = n.key; g = grammar(k); st = (*k.scale.steps, *(g.tones if g else ())); x = off(rel(n), st)
            if n.dur < .5 or all(abs(s - round(s)) < .2 for s in st) or not .22 < x < (9 if k.scale.name.startswith(('slendro', 'pelog')) else .78) or (l.of or l.name, round(n.pc, 1)) in seen: continue
            seen.add((l.of or l.name, round(n.pc, 1))); out.append(Hit(n.beat, (l,), f"{l.of or l.name} 的 {n!r} 与 {k.name} 的同级音差 {x * 100:.0f} 音分，这套音律里没有它"))
    yield from sorted(out, key=lambda h: h.beat)


@rule("maq_foreign", "木卡姆里孤零零一个外来音", "maqam", "应当", "调名是具体的木卡姆，旋律里有个半拍以上的音不在它的上行、下行音列里，前后四小节又再没有出现过：转 jins 会把新音用上两三回，只出现一次的多半是写错",
      fix="换回本调相邻的音；真要转 jins 就让新音多走几步，并写 s.claim(\"jins\", …) 或 s.key", exceptions="主音、ghammaz 下方的半音导音级进上去；滑音与装饰；已声明 jins 或换调的地方", source="maqamworld.com（jins 与转调）；Touma《The Music of the Arabs》",
      bad=dict(key="D bayati", lead="1 2 3 4 | 5 F#4 5 4 | 3 2 1 2 | 1 - - -"), good=[dict(key="D bayati", lead="1 2 3 4 | 4 Ab4 B4 C5 | B4 Ab4 4 3 | 2 - 1 -"), dict(key="D bayati", lead="1 2 3 4 | 3 2 #7, 1 | 1 - - -")])
def _(w):
    sure = [(w.song.barb[a], w.song.barb[b]) for _, x, a, b, *_ in claimed(w, 'jins') if x != '*' and b - a < len(w.bars)]
    out = []
    for l in tunes(w):
        for n in l.notes:
            g = grammar(n.key); q = n.next
            if not g or g.trad != "maqam" or n.dur < .5 or off(rel(n), g.tones) < .4 or n.slur or any(m[0] in SLIDE for m in n.marks) or any(a <= n.beat < b for a, b in sure): continue
            if q is not None and 0 < q.midi - n.midi <= 1.1 and off(rel(q), (0, g.vadi or 0)) < .3: continue
            bar = 4 * w.meter_at(n.beat).bar
            if any(m is not n and abs(m.beat - n.beat) <= bar and off((m.midi - n.midi) % 12, (0,)) < .3 for m in l.notes): continue
            out.append(Hit(n.beat, (l,), f"{n!r} 不在 {n.key.name} 里（{' '.join(nm((t + n.key.tonic_pc) % 12) for t in g.tones)}），只出现这一次，像写错"))
    yield from out


@rule("maq_fixed_pitch", "定音键盘弹中立音", "maqam", "应当", "钢琴、键盘、音条类乐器写了中立音（四分之一音）", fix="换乌德、奈伊、提琴类；键盘只弹主音和五度", exceptions="按木卡姆调好的东方键盘、手风琴、卡农，写明即可",
      source="en.wikipedia.org/wiki/Arabic_maqam", bad=dict(key="D rast", lead=("1 2 3 4 | 5 4 3 2 | 1 - - -", {'family': 'keys'})), good=dict(key="D rast", lead=("1 2 3 4 | 5 4 3 2 | 1 - - -", {'family': 'bowed'})))
def _(w):
    for l in w.lines:
        if l.drums or l.family not in ('keys', 'mallet') or (w.scope and l.idiom not in w.scope): continue
        n = next((n for n in l.notes if .2 < n.midi % 1 < .8), None)
        if n: yield Hit(n.beat, (l,), f"{l.name} 是定音乐器，弹不出 {nm(n.pc)} 这样的中立音")


@rule("cycle_declared", "节拍圈没有声明", "raga maqam gamelan", "应当", "用了塔布拉、达布卡或大锣这类按圈循环的打击乐，却没声明是哪种圈，整圈与骨架就无从核对",
      fix='s.claim("tala", "A", "tintal")、s.claim("iqa", "A", "maqsum")、s.claim("colotomy", "A", "ladrang")', exceptions="鼓独奏、自由即兴写明理由", source="Clayton《Time in Indian Music》；maqamworld.com iqa'",
      bad=dict(idiom="maqam", key="D bayati", lead="1 2 3 4 | 3 2 1 - | 1 2 3 4 | 3 2 1 -", d={"darbuka_dum": "X...X...", "darbuka_tek": ".x.x..x."}),
      good=dict(idiom="maqam", key="D bayati", lead="1 2 3 4 | 3 2 1 - | 1 2 3 4 | 3 2 1 -", d={"darbuka_dum": "X...X...", "darbuka_tek": ".x.x..x."}, claims=[("iqa", "*", "maqsum")]))
def _(w):
    if w.song is None: return
    said = {c[0] for c in w.song.claims}
    for idi, kind, ks in (("raga", "tala", ('tabla_na', 'tabla_tin', 'tabla_te', 'baya_ge')), ("maqam", "iqa", ('darbuka_dum',)), ("gamelan", "colotomy", GONG)):
        ls = lanes(w, *ks); ts = strikes(w, *ks)
        if w.idiom == idi and len(ts) >= 4 and len({w.bar_of(t) for t in ts}) >= 4 and kind not in said: yield Hit(ts[0], tuple(ls), f"{'、'.join(ls) or '大锣'} 在循环，却没有 s.claim(\"{kind}\", …) 说明是哪一种")


@rule("usul_grouping", "加法拍的旋律不照分组走", "maqam", "应当", "拍号写了 3+2+2+3 这样的分组，四小节以上，旋律与低音的长音只有不到四成落在组首", fix="把长音和低音移到组首，或改拍号的分组",
      exceptions="鼓守住分组、领奏自由穿越的散奏", source="maqamworld.com iqa'；en.wikipedia.org/wiki/Usul_(music)", bad=dict(key="D bayati", meter="3+2+2+3/8", lead="1 - . 2 - 3 - 1 2 - | 1 4 - . 3 - 2 - 1 - | 1 - . 2 - 3 - 1 2 - | 1 4 - . 3 - 2 - 1 -"),
      good=dict(key="D bayati", meter="3+2+2+3/8", lead="1 - 2 3 - 2 - 1 - - | 4 - 3 2 - 3 - 1 - - | 1 - 2 3 - 2 - 1 - - | 4 - 3 2 - 3 - 1 - -"))
def _(w):
    for l in w.mono('lead', 'voice', 'melody', 'bass'):
        c = [(n, any(abs(w.pos(n.beat) - h) < .02 for h in m.beats)) for n in l.notes if (m := w.meter_at(n.beat)).additive and n.dur >= 2 * m.unit - E]
        if len({w.bar_of(n.beat) for n, _ in c}) >= 4 and len(c) >= 8 and sum(h for _, h in c) < .4 * len(c):
            n = next(n for n, h in c if not h); yield Hit(n.beat, (l,), f"{l.name} 的 {len(c)} 个长音只有 {sum(h for _, h in c)} 个在 {w.meter_at(n.beat).text} 的组首，听不出这个分组")


# ───────────── 甘美兰 ─────────────
@rule("gam_gong_end", "曲终没有大锣", "gamelan", "必须", "爪哇甘美兰的重心在一圈的末尾：全曲最后一个骨干音要和大锣同响", fix="把大锣写在每个 gongan 的最后一拍；若习惯把强拍写在小节头，就整体右移一拍，并在最后补一小节只写那一声",
      exceptions="循环音乐；巴厘的自由结尾", source="en.wikipedia.org/wiki/Colotomy；Sorrell《A Guide to the Gamelan》", bad=dict(key="C pelog", lead="2 1 2 6, | 2 1 2 3 | 5 3 2 1 | 3 2 1 6,", d={"tamtam": "x... | .... | .... | ...."}),
      good=dict(key="C pelog", lead="2 1 2 6, | 2 1 2 3 | 5 3 2 1 | 3 2 1 6,", d={"tamtam": ".... | .... | .... | ...x"}))
def _(w):
    g = strikes(w, *GONG); ls = [l for l in w.lines if not l.drums and l.notes and getattr(l.inst, 'name', '') not in GONG]
    if not g or not ls or loops(w): return
    t = max(max(n.beat for n in l.notes) for l in ls); last = (w.melody or ls[0]).notes[-1]
    if not near(g, last.beat, .05) and not near(g, t, .05): yield Hit(last.beat, ("tamtam",), f"最后的骨干音 {last!r} 没有大锣，圈没有合上；最后一声锣在{w.where(g[-1])}")


# ═════════════ 主张 ═════════════
def inside(l, a, b): return [n for n in l.notes if a - E <= n.beat < b - E]
def line(w, name):
    r = [l for l in w.lines if name in (l.name, l.of)]
    if not r: raise YueError(f"主张里写的轨“{name}”不存在；有：{'、'.join(dict.fromkeys(l.of or l.name for l in w.lines))}")
    return r


@claim("pure_scale", "这里所有有音高的声部与和弦只用本调音列（五声就真是五声）", line=("", None, "只查某一轨；空 = 全部"),
       bad=dict(idiom="chinese", key="C 宫", chords="I | V", lead="1 2 3 5 | 1 - - -", claims=[("pure_scale", "*")]), good=dict(idiom="chinese", key="C 宫", chords="Iadd6 | Vsus4", lead="1 2 3 5 | 1 - - -", claims=[("pure_scale", "*")]), ear="停住")
def _(w, a, b, p):
    for l in line(w, p['line']) if p['line'] else [l for l in w.lines if not l.drums]:
        bad = [n for n in inside(l, a, b) if off(rel(n), n.key.scale.steps) > .3]
        if bad: yield Hit(bad[0].beat, (l,), f"{bad[0]!r} 不在 {bad[0].key.name} 里（共 {len(bad)} 个）")
    if not p['line']:
        for t, _, c in w.chords:
            if a - E <= t < b - E and c.root_pc is not None:
                k = w.key_at(t); x = [(c.root_pc + i) % 12 for i in c.intervals if off((c.root_pc + i - k.tonic_pc) % 12, k.scale.steps) > .3]
                if x: yield Hit(t, (), f"和弦 {c.symbol} 带出 {'、'.join(map(nm, x))}，不在 {k.name} 里")


BAN = {"慢板": (4, "一板三眼"), "一板三眼": (4, "一板三眼"), "原板": (2, "一板一眼"), "二六": (2, "一板一眼"), "一板一眼": (2, "一板一眼"), "流水": (1, "有板无眼"), "快板": (1, "有板无眼"),
       "垛板": (1, "有板无眼"), "有板无眼": (1, "有板无眼"), "加赠板": (8, "一板三眼加赠板"), "散板": (0, "散"), "导板": (0, "散"), "哭头": (0, "散"), "摇板": (-1, "紧打慢唱")}


@claim("banshi", "这段是某种板式：核对拍号、板的位置、散与紧打慢唱", name=(REQ, tuple(BAN), "板式名；摇板就是紧打慢唱：伴奏每拍都打，唱得稀"),
       bad=[dict(idiom="chinese", meter="4/4", lead="1 2 3 5", d={"ban": "x......."}, claims=[("banshi", "*", "流水")]), dict(idiom="chinese", meter="1/4", lead="[1 2] | [3 5] | [6 5] | [3 2]", d={"ban": "x."}, claims=[("banshi", "*", "摇板")])],
       good=[dict(idiom="chinese", meter="1/4", lead="[1 2] | [3 5] | 6 | 5", d={"ban": "x."}, claims=[("banshi", "*", "流水")]), dict(idiom="chinese", meter="1/4", lead="1 | - | - | 6 | - | 5", d={"ban": "x."}, claims=[("banshi", "*", "摇板")]),
             dict(idiom="chinese", meter="2/4", lead="1 2 | 3 5", d={"ban": "x...", "bangu": "..x."}, claims=[("banshi", "*", "原板")])])
def _(w, a, b, p):
    n, zh = BAN[p['name']]; ds = {'ban': strikes(w, 'ban'), '*': strikes(w, 'ban', 'bangu', 'bangzi', 'tanban')}; ts = [t for t in ds.get('ban', []) if a - E <= t < b - E]; i0, i1 = w.bar_of(a), w.bar_of(b - .01) + 1
    m = w.melody; sung = inside(m, a, b) if m else []
    if n > 0:
        for i in range(i0, i1):
            if w.meters[i].num != n or w.meters[i].den != 4: yield Hit(w.bars[i], (), f"{p['name']}是{zh}，拍号该是 {n}/4，这里是 {w.meters[i].text}"); break
        miss = [i for i in range(i0, i1) if not near(ts, w.bars[i])]
        if ts and len(miss) > .1 * (i1 - i0): yield Hit(w.bars[miss[0]], ("ban",), f"{i1 - i0} 小节里 {len(miss)} 小节的板位没有板")
    elif n == 0:
        d = [round(y - x, 2) for x, y in zip(ts, ts[1:])]
        if len(d) >= 4 and len(set(d)) == 1: yield Hit(ts[0], ("ban",), f"{p['name']}是散的，板却等距打了 {len(ts)} 下")
    else:
        beat = b - a; hits = {round(t, 2) for t in ds['*'] if a - E <= t < b - E}
        if len(hits) < .9 * beat: yield Hit(a, ("ban",), f"摇板要紧打：每拍都有板、板鼓或梆子，现在 {beat:g} 拍只有 {len(hits)} 下")
        if len(sung) > .6 * beat: yield Hit(a, (m,), f"摇板要慢唱：{beat:g} 拍里唱了 {len(sung)} 个音，和伴奏一样密")


LUO = {"仓": ("daluo", "naobo", "xiaoluo"), "才": ("naobo", "xiaoluo"), "台": ("xiaoluo",), "令": ("xiaoluo",), "七": ("naobo",), "扑": ("naobo",), "匡": ("daluo",), "顷": ("daluo",)}
GU = "大八打扎搭嘟多"


@claim("luogu", "这里打的就是这段锣鼓经：仓=大锣铙钹小锣同击，才=铙钹小锣，台令=小锣，七扑=铙钹，匡顷=大锣，大八打扎=板鼓或板，乙=空", text=(REQ, None, "字谱，空格分字、| 分小节，每小节的字均分"),
       bad=dict(idiom="chinese", meter="4/4", lead="1 2 3 5", d={"daluo": "x...", "naobo": "x.x.", "xiaoluo": "xx.x"}, claims=[("luogu", "*", "仓 台 才 台")]),
       good=dict(idiom="chinese", meter="4/4", lead="1 2 3 5", d={"daluo": "x...", "naobo": "x.x.", "xiaoluo": "xxxx"}, claims=[("luogu", "*", "仓 台 才 台")]))
def _(w, a, b, p):
    bars = [x.split() for x in p['text'].strip('| ').split('|')]; ds = lanes(w); used = set()
    for i in range(w.bar_of(a), w.bar_of(b - .01) + 1):
        cell = bars[(i - w.bar_of(a)) % len(bars)]; L = w.meters[i].bar
        for j, z in enumerate(cell):
            t = w.bars[i] + L * j / len(cell); got = {k for k in ("daluo", "naobo", "xiaoluo") if near(ds.get(k, []), t)}; used |= {(k, round(t, 2)) for k in got}
            if z not in LUO and z not in GU and z not in "乙.-空": raise YueError(f"锣鼓经里的“{z}”认不出；可用 {' '.join(LUO)} {' '.join(GU)} 乙")
            want = set(LUO.get(z, ()))
            if got != want: yield Hit(t, tuple(got), f"字谱是“{z}”，该是 {'+'.join(LUO.get(z, ())) or '没有锣钹'}，实际是 {'+'.join(sorted(got)) or '空'}")
            elif z in GU and not (near(ds.get('bangu', []), t) or near(ds.get('ban', []), t)): yield Hit(t, ("bangu",), f"字谱是“{z}”，该有板鼓或板")
    for k in ("daluo", "naobo", "xiaoluo"):
        x = [t for t in ds.get(k, []) if a - E <= t < b - E and (k, round(t, 2)) not in used]
        if x: yield Hit(x[0], (k,), f"{k} 有 {len(x)} 下不在字谱的格子上")


@claim("yuyaowei", "鱼咬尾：下一句从上一句的末音开始（可差八度）", bad=dict(idiom="chinese", key="C 宫", lead="1 2 3 5 || 2 3 5 6 || 1' 6 5 3 || 2 3 2 1", claims=[("yuyaowei", "*")]),
       good=dict(idiom="chinese", key="C 宫", lead="1 2 3 5 || 5 3 5 6 || 6 5 3 2 || 2 3 2 1", claims=[("yuyaowei", "*")]), ear="停住")
def _(w, a, b, p):
    ps = [q for q in (([n for n in ph if a - E <= n.beat < b - E]) for ph in phrases(w.melody)) if q]
    if len(ps) < 2: yield Hit(a, (w.melody,), "不到两句，谈不上鱼咬尾；句子之间用 || 分开")
    for x, y in zip(ps, ps[1:]):
        if abs((x[-1].midi - y[0].midi + 6) % 12 - 6) > .1: yield Hit(y[0].beat, (w.melody,), f"上句收在 {x[-1]!r}，下句却从 {y[0]!r} 起")


@claim("zhisheng", "支声：几条线是同一骨干的繁简变体，强拍合、中间分（江南丝竹、阿拉伯 takht）", lines=(REQ, None, "轨名，用 + 连，如 \"笛+二胡+琵琶\""),
       bad=dict(idiom="chinese", key="D 宫", lead="1 2 3 5 | 6 5 3 2", c=("1 2 3 5 | 6 5 3 2", {}), claims=[("zhisheng", "*", "lead+c")]),
       good=dict(idiom="chinese", key="D 宫", lead="1 2 3 5 | 6 5 3 2", c=("[1 6, 1] 2 [3 2 3] 5 | [6 1' 6] 5 [3 5] 2", {}), claims=[("zhisheng", "*", "lead+c")]))
def _(w, a, b, p):
    ls = [line(w, x)[0] for x in p['lines'].split('+')]
    for i, x in enumerate(ls):
        for y in ls[i + 1:]:
            bs = [w.bars[k] + t for k in range(w.bar_of(a), w.bar_of(b - .01) + 1) for t in w.meters[k].beats if w.strength(w.bars[k] + t) <= 1]
            v = [(t, m, n) for t in bs if (m := x.at(t)) and (n := y.at(t))]; same = [z for z in v if off((z[1].midi - z[2].midi) % 12, (0,)) < .3]
            if v and len(same) < .6 * len(v): t = next(z for z in v if z not in same); yield Hit(t[0], (x, y), f"{x.name} 与 {y.name} 强拍上只有 {len(same)}/{len(v)} 处同音（如 {t[1]!r} 对 {t[2]!r}），不是同一支骨干")
            ox, oy = {round(n.beat, 3) for n in inside(x, a, b)}, {round(n.beat, 3) for n in inside(y, a, b)}
            if ox and len(ox & oy) > .9 * len(ox | oy): yield Hit(a, (x, y), f"{x.name} 与 {y.name} 起音几乎全同，是齐奏不是支声")


@claim("kuyin", "秦腔的苦音或欢音：以宫为 1，苦音重 4 与 b7（可微升微降），欢音重 3 与 6", which=("苦音", ("苦音", "欢音"), "哪一种"), gong=("", None, "宫音音名，如 G；空 = 按调名推"),
       bad=dict(idiom="chinese", key="D 徵", lead="1 2 6 - | 2 - 6 5 | 6 - 2 - | 1 - - -", claims=[("kuyin", "*", "苦音")]), good=dict(idiom="chinese", key="D 燕乐徵", lead="1 3 4 - | 7 - 5 4 | 7 - 3 - | 1 - - -", claims=[("kuyin", "*", "苦音")]), ear="停住")
def _(w, a, b, p):
    from ..theory import Key
    g = Key.parse(p['gong']).tonic_pc if p['gong'] else gong_of(w.key_at(a))[0]
    if g is None: raise YueError("主张 kuyin：调名推不出宫音，补上 gong=\"G\" 这样的宫音")
    ns = inside(w.melody, a, b); k = share(ns, lambda n: off((n.midi - g) % 12, (5.2, 10.4)) <= .75); h = share(ns, lambda n: off((n.midi - g) % 12, (4, 9)) < .25)
    if (k <= h) if p["which"] == "苦音" else (h <= k): yield Hit(a, (w.melody,), f"4 与 b7 占 {k:.0%}，3 与 6 占 {h:.0%}，听起来是{'欢音' if h >= k else '苦音'}")


@claim("xuangong", "这里从前一段旋宫：清角为宫 = 往下五度（4 代 3），变宫为角 = 往上五度（7 代 1）", how=(REQ, ("清角为宫", "变宫为角"), "哪一种"),
       bad=dict(idiom="chinese", key="C 宫", keys={"A:3-4": "G 宫"}, lead="1 2 3 5 | 1 - - - | 1 3 2 3 | 1 - - -", claims=[("xuangong", "A:3-4", "清角为宫")]),
       good=dict(idiom="chinese", key="C 宫", keys={"A:3-4": "F 宫"}, lead="1 2 3 5 | 1 - - - | 1 3 2 1 | 1 - - -", claims=[("xuangong", "A:3-4", "清角为宫")]), ear="停住")
def _(w, a, b, p):
    i = w.bar_of(a); g0, g1 = (gong_of(w.keys[i - 1])[0] if i else None), gong_of(w.keys[i])[0]
    if g0 is None or g1 is None: yield Hit(a, (), "前后两段都要写成中国调名，才谈得上旋宫"); return
    d = 5 if p['how'] == "清角为宫" else 7
    if round(g1 - g0) % 12 != d: yield Hit(a, (), f"从 {nm(g0)} 宫到 {nm(g1)} 宫不是{p['how']}；{p['how']}该到 {nm((g0 + d) % 12)} 宫")
    elif (new := round(g1 + (0 if d == 5 else 4)) % 12) not in {round(n.pc) % 12 for l in w.lines if not l.drums for n in inside(l, a, b)}: yield Hit(a, (), f"关键的 {nm(new)} 一直没有出现，听不出旋宫")


# —— 印度 ——
TALA = {  # 名: (拍数, 分段, 空拍段起点, 没有低音开音 Ge 的拍, theka)
    "tintal": (16, "4+4+4+4", (9,), (10, 11, 12, 13), "Dha Dhin Dhin Dha | Dha Dhin Dhin Dha | Dha Tin Tin Ta | Ta Dhin Dhin Dha"),
    "ektal": (12, "2+2+2+2+2+2", (3, 7), (5, 6, 7, 8), "Dhin Dhin | DhaGe TiRaKiTa | Tu Na | Kat Ta | DhaGe TiRaKiTa | Dhin Na"),
    "jhaptal": (10, "2+3+2+3", (6,), (6, 7), "Dhi Na | Dhi Dhi Na | Ti Na | Dhi Dhi Na"),
    "rupak": (7, "3+2+2", (1,), (1, 2, 3), "Tin Tin Na | Dhi Na | Dhi Na"), "dadra": (6, "3+3", (4,), (5,), "Dha Dhin Na | Dha Tin Na"),
    "keherwa": (8, "4+4", (5,), (5, 6), "Dha Ge Na Ti | Na Ka Dhin Na"), "deepchandi": (14, "3+4+3+4", (8,), (8, 9), "Dha Dhin – | Dha Dha Tin – | Ta Tin – | Dha Dha Dhin –"),
    "chautal": (12, "2+2+2+2+2+2", (3, 7), (), ""), "dhamar": (14, "5+2+3+4", (8,), (), ""), "tivra": (7, "3+2+2", (), (), ""), "adi": (8, "4+2+2", (), (), "")}


@claim("tala", "这里走某个 tala：长度是整圈，每圈的 sam 有击点（塔布拉，或南印守拍的击掌 clap），空拍段不打低音开音（三分之一以上的圈打了才报）", name=(REQ, tuple(TALA), "tala 名"), matra=(1.0, None, "一拍 matra 等于几个四分音符"),
       bad=[dict(idiom="raga", key="C raga bhupali", form="A:6", lead="1 - - -", d={"tabla_na": "x..x", "baya_ge": "xxxx | xxxx | x... | .xxx | xxxx | xxxx"}, claims=[("tala", "*", "tintal")]),
            dict(idiom="raga", key="C raga bhupali", lead="1 - - - | 2 - - - | 3 - - - | 1 - - -", d={"tabla_na": "x..x", "baya_ge": "xxxx"}, claims=[("tala", "*", "tintal")])],
       good=[dict(idiom="raga", key="C raga bhupali", lead="1 - - - | 2 - - - | 3 - - - | 1 - - -", d={"tabla_na": "x..x", "tabla_tin": ".xx.", "baya_ge": "xxxx | xxxx | x... | .xxx"}, claims=[("tala", "*", "tintal")]),
             dict(idiom="raga", key="C raga bhupali", meter="3+2+2/4", lead="1 2 3 5 6 5 3", d={"tabla_tin": "xx.....", "tabla_na": "..x.x.x", "baya_ge": "...x.x."}, claims=[("tala", "*", "rupak")])])
def _(w, a, b, p):
    M, vb, kh, noge, th = TALA[p['name']]; u = float(p['matra']); L = (b - a) / u; cyc = M * u
    ds = lanes(w, 'tabla_na', 'tabla_tin', 'tabla_te', 'baya_ge', 'baya_ke', 'clap'); allh = sorted(t for v in ds.values() for t in v if a - E <= t < b - E)
    if not allh: yield Hit(a, (), "这里没有塔布拉，无从核对"); return
    full = int(L // M + E); rest = L - full * M
    if rest > .01 and any(t > a + full * cyc + u / 2 for t in allh): yield Hit(a + full * cyc, (), f"{p['name']} 一圈 {M} 拍（{vb}），这里 {L:g} 拍，末圈只走了 {rest:g} 拍；段长凑成 {M} 的倍数，或只在下一圈第 1 拍收一声")
    ge = [t for t in ds.get('baya_ge', []) if a - E <= t < b - E]; bad = {}
    for t in ge:
        q = (t - a) / u; c, m = int(q // M + E), int(q % M + E) + 1
        if m in noge and c < max(full, 1): bad.setdefault(c, t)
    if len(bad) > max(full, 1) / 3: yield Hit(min(bad.values()), ("baya_ge",), f"{p['name']} 第 {'、'.join(map(str, noge))} 拍是空的那一边，不打低音 Ge；theka：{th}。现按一拍 = {u:g} 个四分音符核对，不对就写 matra=")
    miss = [c for c in range(full) if not near(allh, a + c * cyc, .05)]
    if miss: yield Hit(a + miss[0] * cyc, (), "这一圈的 sam（第 1 拍）没有击点")


@claim("tihai", "tihai：同一句原样三遍、两处间隔相等，末一击落在 sam。算式 3P+2G = 到 sam 的格数+1（P 含末击）。位置只写三遍所在的小节，连成一段：末击落在紧接着的下一小节头也会看到，不用把那一小节另写进位置", line=(REQ, None, "旋律轨或鼓轨名"), cycle=(0.0, None, "一圈多少四分音符，从罩着这里的 tala 主张的起点数起，没有就从所在段落的起点数；0 = 落在小节头即可"),
       bad=dict(idiom="raga", key="C raga bhupali", lead="1 - - - | 1 - - -", d={"tabla_na": "X....X..x..X..x. | X..............."}, claims=[("tihai", "*", "d")]),
       good=[dict(idiom="raga", key="C raga bhupali", lead="1 - - - | 1 - - -", d={"tabla_na": "X.xxX.X.xxX.X.xx | X..............."}, claims=[("tihai", "*", "d")]),
             {**dict(idiom="raga", key="C raga bhupali", form="A:1 B:2", meters={"A": "3/4"}, claims=[("tihai", "B", "d", 4)]), "lead@B": "1 - - - | 1 - - -", "d@B": {"tabla_na": "X.xxX.X.xxX.X.xx | X..............."}}])
def _(w, a, b, p):
    def sam(t):
        """落点是不是一圈的头：圈从 tala 主张、段落的起点数；正好是新的一段（或另一个 tala）的开头也算"""
        o = {max([x for _, _, x, y in tala_spans(w) if x - E <= q < y - E], default=(w.section_at(q) or (0, 0.0))[1]) for q in (a + E, t)}
        return any(abs((t - x + .001) % p['cycle'] - .001) < .01 for x in o)
    ev = {}
    for l in line(w, p['line']):
        for n in l.notes:
            if a - E <= n.beat <= b + E: ev.setdefault(round(n.beat, 3), set()).add(l.name if l.drums else round(n.midi, 2))
    ts = sorted(ev); heads = [t for t in [*w.bars, w.end] if a + E < t <= b + E and near(ts, t) and (not p['cycle'] or sam(t))]
    sig = lambda s, L: tuple((round(t - s, 2), tuple(sorted(map(str, ev[t])))) for t in ts if s - E <= t <= s + L + E)
    for T in reversed(heads):
        for s3 in [t for t in reversed(ts) if t < T - E]:
            L = T - s3; one = sig(s3, L)
            for s2 in [t for t in reversed(ts) if t + L <= s3 + E]:
                s1 = round(2 * s2 - s3, 3)
                if s1 < a - .01 or len(one) < 2: continue
                nog = lambda x, y: not any(x + E < t < y - E for t in ts)
                if [k for k, _ in one] == [k for k, _ in sig(s2, L)] == [k for k, _ in sig(s1, L)] and one[:-1] == sig(s2, L)[:-1] == sig(s1, L)[:-1] and set(one[-1][1]) >= set(sig(s2, L)[-1][1]) and nog(s2 + L, s3) and nog(s1 + L, s2): return
    yield Hit(a, (p['line'],), "找不到“同一句三遍、间隔相等、末击落在 sam”" + ("" if heads else "：这几小节里和紧接着的小节头上都没有落点；位置要写三遍所在的小节，几处分开写的位置各自核对") + "。先定句长 P（含末击），再调间隔 G，使 3P+2G 等于到 sam 的格数加 1，如 16 格用 P=5、G=1")


@claim("pakad", "这里出现了该 raga 的特征句（八度内移位、重复音不计）", phrase=("", None, "自己给特征句，如 \"N R G\"；空 = 用 yue/modes.py 收录的"),
       bad=dict(idiom="raga", key="C raga yaman", lead="C5 D5 F#5 G5 | A5 - G5 -", claims=[("pakad", "*")]), good=dict(idiom="raga", key="C raga yaman", lead="B4 D5 E5 - | G5 F#5 E5 D5", claims=[("pakad", "*")]), ear="停住")
def _(w, a, b, p):
    from ..modes import _sw
    g = grammar(w.key_at(a)); want = [_sw(p['phrase'])] if p['phrase'] else list(g.phrases) if g else []
    if not want: raise YueError(f"主张 pakad：没有收录 {w.key_at(a).name} 的特征句，用 phrase=\"N R G\" 自己写")
    x = []
    for n in inside(w.melody, a, b):
        if not x or x[-1] != round(n.midi - n.key.tonic_pc) % 12: x.append(round(n.midi - n.key.tonic_pc) % 12)
    if not any(x[i:i + len(q)] == [round(v) % 12 for v in q] for q in want for i in range(len(x))): yield Hit(a, (w.melody,), f"主奏 {w.melody.name} 在这里没有走过特征句：" + "；".join(' '.join(nm((v + w.key_at(a).tonic_pc) % 12) for v in q) for q in want))


# —— 阿拉伯、土耳其 ——
IQA = {  # 名: (一圈几个四分音符, dum 位置, tek 位置)
    "maqsum": (4, (0, 2), (.5, 1.5, 3)), "duyek": (4, (0, 2), (.5, 1.5, 3)), "baladi": (4, (0, .5, 2), (1.5, 3)), "saidi": (4, (0, 1.5, 2), (.5, 3)), "masmudi_kabir": (8, (0, 1, 4), (3, 6)),
    "malfuf": (2, (0,), (.75, 1.5)), "ayyub": (2, (0, 1), (1.5,)), "khaleeji": (2, (0, .75), (1.5,)), "fallahi": (2, (0, 1), (.25, .75, 1.5)), "chiftetelli": (8, (0, 4, 5), (1.5, 3, 6)),
    "samai_thaqil": (5, (0, 2.5, 3), (1.5, 3.5)), "samai_darij": (3, (0,), (1, 2)), "yuruk_semai": (3, (0, 1.5), (.5, 1, 2)), "sofyan": (4, (0,), (2,)), "wahda": (4, (0,), ()), "aksak": (4.5, (0, 2), (1, 3, 4)), "devr_i_hindi": (3.5, (0, 1.5), (.5, 1, 2.5))}
IQA2 = {"fallahi": [((0, 1), (.5, 1.5))], "aksak": [((0, 2, 2.5), (1, 3, 4))]}      # 另有谱例的骨架：fallahi D ka T ka D . T .，aksak 第二式


@claim("iqa", "这里打某个 iqa 或 usul：每圈 dum 的位置与骨架完全一致，骨架里的 tek 都在（空处可用 ka 加花）", name=(REQ, tuple(IQA), "节奏圈名"),
       bad=dict(idiom="maqam", key="D bayati", lead="1 2 3 1", d={"darbuka_dum": "..X.X...", "darbuka_tek": "x..x..x."}, claims=[("iqa", "*", "maqsum")]),
       good=dict(idiom="maqam", key="D bayati", lead="1 2 3 1", d={"darbuka_dum": "X...X...", "darbuka_tek": ".x.x..x."}, claims=[("iqa", "*", "maqsum")]))
def _(w, a, b, p):
    L, D, T = IQA[p['name']]; ds = lanes(w, 'darbuka_dum', 'darbuka_tek'); f = lambda k, c: {round(t - c, 2) for t in ds.get(k, []) if c - .02 <= t < c + L - .02 and a - E <= t < b - E}
    bad = []; k = int((b - a) / L + E)
    if (b - a) % L > .01: yield Hit(a, (), f"{p['name']} 一圈 {L:g} 个四分音符，这里 {b - a:g} 个，不是整圈")
    for i in range(k):
        c = a + i * L; d, t = f('darbuka_dum', c), f('darbuka_tek', c)
        if any(d == {round(x, 2) for x in d2} and {round(x, 2) for x in t2} <= t for d2, t2 in IQA2.get(p['name'], ())): continue
        if d != {round(x, 2) for x in D}: bad.append((c, f"dum 在 {sorted(d)}，骨架是 {list(D)}"))
        elif not {round(x, 2) for x in T} <= t: bad.append((c, f"少了 tek：{sorted({round(x, 2) for x in T} - t)}"))
    if len(bad) > .1 * max(k, 1): yield Hit(bad[0][0], ("darbuka_dum",), f"{p['name']}：{bad[0][1]}（从圈头数的四分音符）；{k} 圈里 {len(bad)} 圈不对")


@claim("jins", "这段旋律在某个 jins 里：八成以上的音属于它，并停在它的主音或 ghammaz", name=(REQ, tuple(JINS), "jins 名"), on=(REQ, None, "jins 的主音，如 G、Eqb"), line=("", None, "看哪条线（轨名）；空 = 这一段里旋律角色唱得最多的那条"),
       bad=dict(idiom="maqam", key="D bayati", lead="1 2 3 4 | 3 2 1 -", claims=[("jins", "*", "hijaz", "D")]), good=dict(idiom="maqam", key="D bayati", lead="1 2 3 4 | 3 2 1 -", claims=[("jins", "*", "bayati", "D")]), ear="停住")
def _(w, a, b, p):
    from ..theory import Key
    from .form import lead, only
    with only(w, p['line']): l = lead(w, w.bar_of(a), w.bar_of(b - 1e-3) + 1)
    r = Key.parse(p['on']).tonic_pc; ts, gh = JINS[p['name']]; ns = inside(l, a, b) if l else []; out = [n for n in ns if off((n.midi - r) % 12, ts) > .3]
    if not ns: yield Hit(a, (), "这里没有旋律"); return
    far = set(map(id, out)); out = [n for i, n in enumerate(ns) if id(n) in far and not (0 < i < len(ns) - 1 and id(ns[i - 1]) not in far and id(ns[i + 1]) not in far and max(abs(n.midi - ns[i - 1].midi), abs(n.midi - ns[i + 1].midi)) <= 2.1 or i < len(ns) - 1 and off((ns[i + 1].midi - r) % 12, (0,)) < .3 and 0 < ns[i + 1].midi - n.midi <= 2.1)]          # 夹在 jins 音中间的邻音、从下方一步进到主音的那个音，都是装饰
    if sum(n.dur for n in out) > .2 * sum(n.dur for n in ns): yield Hit(out[0].beat, (l,), f"{out[0]!r} 等不在 {p['on']} 上的 jins {p['name']}（{' '.join(nm((t + r) % 12) for t in ts)}）里")
    if off((ns[-1].midi - r) % 12, (0, gh)) > .3: yield Hit(ns[-1].beat, (l,), f"句尾停在 {ns[-1]!r}，该停在 {nm(r)} 或 ghammaz {nm((r + gh) % 12)}")


# —— 甘美兰 ——
COLO = {"lancaran": "TWTN TPTN TPTN TPTG", "ketawang": "pTpW pTpN pTpP pTpG", "ladrang": "pTpW pTpN pTpP pTpN pTpP pTpN pTpP pTpG"}


@claim("colotomy", "锣点结构：T=kethuk p=kempyang P=kempul N=kenong G=大锣 W=空（wela）", form=(REQ, tuple(COLO), "曲式"), map=("G=gong", None, "记号=鼓件名、轨名或乐器名，如 \"G=tamtam N=kenong P=kempul T=woodblock_lo\"；G=gong 自动找大锣"), beat=(1.0, None, "一个骨干拍等于几个四分音符"),
       bad=dict(idiom="gamelan", key="C pelog", lead="2 1 2 6, | 2 1 2 3 | 5 3 2 1 | 3 2 1 6,", d={"tamtam": ".... | .... | .... | ...x", "muyu": "x..."}, claims=[("colotomy", "*", "lancaran", {"map": "G=tamtam N=muyu"})]),
       good=dict(idiom="gamelan", key="C pelog", lead="2 1 2 6, | 2 1 2 3 | 5 3 2 1 | 3 2 1 6,", d={"tamtam": ".... | .... | .... | ...x", "muyu": "...x | ...x | ...x | ....", "dagu": ".... | .x.. | .x.. | .x..", "woodblock_lo": "x.x."}, claims=[("colotomy", "*", "lancaran", {"map": "G=tamtam N=muyu P=dagu T=woodblock_lo"})]))
def _(w, a, b, p):
    s = COLO[p['form']].replace(' ', ''); n, u = len(s), float(p['beat']); mp = dict(x.split('=') for x in p['map'].split()); ds = {k: [t for t in strikes(w, *(GONG if v == 'gong' else (v,))) if a - E <= t < b + E] for k, v in mp.items()}
    if set(mp) - set("TpPNG") or 'G' not in mp: raise YueError("主张 colotomy：map 的记号只有 T p P N G，且必须有 G")
    G = ds['G']
    if not G: yield Hit(a, (), "没有大锣，谈不上锣圈"); return
    for x, y in zip(G, G[1:]):
        if abs((y - x) - n * u) > .05 and x - a > n * u - 1.5 * u: yield Hit(y, (mp['G'],), f"两声大锣隔 {(y - x) / u:g} 拍，{p['form']} 一圈是 {n} 拍")
    for g in G:
        if g - (n - 1) * u < a - .05: continue
        for i, z in enumerate(s):
            t = g - (n - 1 - i) * u
            for k in set(mp) - {'G'}:
                h = near(ds[k], t, .05)
                if h and z != k and not (k == 'N' and z == 'G'): yield Hit(t, (mp[k],), f"第 {i + 1} 拍该是 {z if z != 'W' else '空（wela）'}，却打了 {k}"); return
                if not h and z == k: yield Hit(t, (mp[k],), f"第 {i + 1} 拍该有 {k}，没打"); return


@claim("pathet", "调式 pathet：大锣同拍的骨干音不落在该回避的音；barang 用 7 不用 1（各地师承有出入，按 Wikipedia Pathet 的表）", name=(REQ, tuple(' '.join(k) for k in PATHET), "如 slendro manyura"),
       bad=dict(idiom="gamelan", key="C slendro", lead="1 2 3 5 | 1 2 3 5 | 2 1 2 5 | 3 2 1 5", d={"tamtam": ".... | .... | .... | ...x"}, claims=[("pathet", "*", "slendro manyura")]),
       good=dict(idiom="gamelan", key="C slendro", lead="3 5 3 2 | 3 5 3 2 | 1 2 3 2 | 3 2 1 6,", d={"tamtam": ".... | .... | .... | ...x"}, claims=[("pathet", "*", "slendro manyura")]))
def _(w, a, b, p):
    lar, pt = p['name'].split(); good, avoid = PATHET[lar, pt]; k = w.key_at(a)
    if not k.scale.name.startswith(lar): yield Hit(a, (), f"调是 {k.name}，不是 {lar}"); return
    def deg(n): i = min(range(len(k.scale.steps)), key=lambda i: off(rel(n), (k.scale.steps[i],))); x = k.scale.labels[i]; return x if isinstance(x, int) else x[0]
    m = w.melody; g = [t for t in strikes(w, *GONG) if a - E <= t < b + E]
    for t in g:
        n = m.at(t)
        if n and deg(n) == avoid: yield Hit(t, (m,), f"大锣落在 {avoid} 上，正是 {pt} 要回避的音；{pt} 的锣音是 {'、'.join(map(str, good))}")
    if pt == "barang" and share(inside(m, a, b), lambda n: deg(n) == 1) > .1: yield Hit(a, (m,), "pelog barang 用 7 代 1，这里 1 占了一成以上")


@claim("irama", "密度层级：加花声部每个骨干音对应几下（lancar 1、tanggung 2、dados 4、wilet 8、rangkep 16）", level=(REQ, ("lancar", "tanggung", "dados", "wilet", "rangkep"), "层级"), line=(REQ, None, "加花轨（如 peking）"), bone=(REQ, None, "骨干轨"),
       bad=dict(idiom="gamelan", key="C slendro", lead="2 1 2 6,", c="[2 1 2] [1 2 1] [2 6, 2] [6, 2 6,]", claims=[("irama", "*", "dados", "c", "lead")]), good=dict(idiom="gamelan", key="C slendro", lead="2 1 2 6,", c="[2 1 2 1] [2 1 2 1] [2 6, 2 6,] [2 6, 2 6,]", claims=[("irama", "*", "dados", "c", "lead")]))
def _(w, a, b, p):
    k = dict(lancar=1, tanggung=2, dados=4, wilet=8, rangkep=16)[p['level']]; x, y = len(inside(line(w, p['line'])[0], a, b)), len(inside(line(w, p['bone'])[0], a, b))
    if not y or abs(x / y - k) > .1 * k: yield Hit(a, (p['line'],), f"每个骨干音 {x / max(y, 1):.3g} 下，{p['level']} 该是 {k} 下")


@claim("kotekan", "巴厘交织：polos 与 sangsih 合起来填满每一格，单独任何一部都有空，同时出声要么同音要么是固定的和音且不超过三成半", polos=(REQ, None, "轨"), sangsih=(REQ, None, "轨"), unit=(.25, None, "一格几个四分音符"),
       bad=dict(idiom="gamelan", key="C pelog", lead="[1 . 2 .] [1 . 2 .] [1 . 2 .] [1 . 2 .]", c="[3 . 2 .] [3 . 2 .] [3 . 2 .] [3 . 2 .]", claims=[("kotekan", "*", "lead", "c")]),
       good=dict(idiom="gamelan", key="C pelog", lead="[1 2 . 2] [1 . 2 1] [. 2 1 .] [2 1 . 2]", c="[. 2 3 .] [. 3 2 .] [3 2 . 3] [2 . 3 2]", claims=[("kotekan", "*", "lead", "c")]))
def _(w, a, b, p):
    u = float(p['unit']); x, y = ({round((n.beat - a) / u): n for n in inside(line(w, p[k])[0], a, b)} for k in ('polos', 'sangsih')); N = round((b - a) / u)
    hole = [i for i in range(N) if i not in x and i not in y]
    if hole: yield Hit(a + hole[0] * u, (p['polos'], p['sangsih']), f"{N} 格里有 {len(hole)} 格两部都空着，交织断了")
    if len(x) == N or len(y) == N: yield Hit(a, (), "有一部自己就填满了，不是交织")
    tog = [i for i in x if i in y and abs(x[i].midi - y[i].midi) > .5]
    if len(tog) > .35 * N: yield Hit(a + tog[0] * u, (), f"两部同时敲不同音 {len(tog)} 格，超过三成半")
