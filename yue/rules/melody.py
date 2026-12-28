"""旋律：可唱、记得住、词与曲相合、音名写对。

大跳与增减音程归 counterpoint，外音与解决归 harmony，动机贯穿归 form，声种音域与换气归 orchestration，五声偏音归 world。
词的写法见 yue/lyrics.py。"""
from __future__ import annotations
import collections, copy, re
from .core import rule, claim, ear, thread, Hit, REQ, NAMES, RULES
from .. import lyrics as L
from ..modes import PENTA, gong_of

TUNE = ("lead", "voice", "melody")
LET = "CDEFGAB"
SUNG = "classical counterpoint romantic modal chinese pop film japanese"
OWN = {"stacc", "staccatissimo", "tenuto", "portato", "accent", "marcato"}


# —— 工具 ——
def told(w, *ids):
    """别的规则已经报过的地方 {(轨名, 拍)}：同一个音、同一个毛病只由归属的那一条说一次"""
    c = w.__dict__.setdefault('_told', {}); out = set()
    for i in ids:
        if i not in c:
            c[i] = set(); r = RULES.get(i); sc = w.scope
            if r is not None and ({l.idiom for l in w.lines} | {w.idiom}) & set(r.idioms):
                w.scope = set(r.idioms)
                try: c[i] = {(getattr(l, 'of', '') or getattr(l, 'name', l), round(h.beat, 3)) for h in r.fn(w) or () if h.beat is not None for l in h.lines or ('',)}
                finally: w.scope = sc
        out |= c[i]
    return out


def said(w, n, *ids): return (n.line.of or n.line.name, round(n.beat, 3)) in told(w, *ids)


def tunes(w): return w.mono(*TUNE)
def sung(w): return [l for l in tunes(w) if any(n.lyric for n in l.notes) or l.role == 'voice' and (l.inst is None or l.family in ('voice', 'choir'))]      # 角色写 voice 的大提琴不是人声
def lang(w): return (w.brief or {}).get('lang') if isinstance(w.brief, dict) else None


def worded(w):
    """带词的线 → [(线, [Syl])]"""
    for l in w.lines:
        if l.drums or not any(n.lyric for n in l.notes) or (w.scope is not None and l.idiom not in w.scope): continue
        c = w.__dict__.setdefault('_syl', {})
        if id(l) not in c: c[id(l)] = L.syllables(l if not l.poly else _top(l), lang(w))
        if c[id(l)]: yield l, c[id(l)]


def _top(l):
    """和弦轨带词：每个起音取最高的那个音，词照旧"""
    from .core import Line
    g = {}
    for n in l.notes: g.setdefault(round(n.beat, 4), []).append(n)
    ns = []
    for _, c in sorted(g.items()):
        t = copy.copy(max(c, key=lambda n: n.midi)); t.lyric = next((n.lyric for n in c if n.lyric), None); ns.append(t)
    return Line(l.name, ns, role=l.role, idiom=l.idiom, w=l.w)


def phrases(l, gap=1.0):
    """按乐句号与 ≥gap 拍的休止切开"""
    out = []
    for n in l.notes:
        p = n.prev
        if p is None or n.beat - p.end >= gap - 1e-6 or (n.phrase and p.phrase and n.phrase[0] != p.phrase[0]): out.append([])
        out[-1].append(n)
    return out


def secs(w, a, b): return (w.song.tm(b) - w.song.tm(a)) if w.song else (b - a) * 60 / w.tempo


def nm(n):
    """印在谱上的音名"""
    if n.dia is None: return f"{NAMES[round(n.midi) % 12]}{round(n.midi) // 12 - 1}"
    a = round(n.midi - 12 - (0, 2, 4, 5, 7, 9, 11)[n.dia % 7] - 12 * (n.dia // 7))
    return LET[n.dia % 7] + ('#' * a if a > 0 else 'b' * -a) + str(n.dia // 7)


def acc(n):
    """(级数, 相对本调这一级的升降)；五声等缺级音阶、没有拼写时为 None"""
    k = n.key
    if n.dia is None or k.scale.ndeg != 7 or not k.tonic or k.tonic[0] not in LET: return None
    g = (n.dia - LET.index(k.tonic[0])) % 7 + 1
    return g, round((n.midi - k.pitch(g) + 6) % 12 - 6)


def in_chord(n):
    c = n.chord
    return bool(c and c.pcs and any(abs((p - n.midi + 6) % 12 - 6) < .3 for p in (c.pcs() if callable(c.pcs) else c.pcs)))


def merged(ns):
    """同音紧接的合成一个（数最高点、折返时用）"""
    out = []
    for n in ns:
        if out and out[-1][0].midi == n.midi and n.beat - out[-1][-1].end < 1e-3: out[-1].append(n)
        else: out.append([n])
    return out


def ex(**k): return k


# 公认顺口的老歌（公有领域），当好例，也是词曲规则的校准样本
SONGS_EN = [
    ex(key="G", meter="3/4", v=[". . 5, | 1 - [3~ 1] | 3 - 2 | 1 - 6, | 5, - 5, | 1 - [3~ 1] | 3 - 2 | 5 - - | - - .", "A- maz- ing grace how sweet the sound that saved a wretch like me"]),
    ex(key="C", meter="4/4", v=["1 1 5 5 | 6 6 5 - | 4 4 3 3 | 2 2 1 -", "Twin- kle twin- kle lit- tle star how I won- der what you are"]),
    ex(key="Bb", meter="6/8", v=["5@1.5~ 6@0.5 5 3 - - | 5@1.5~ 6@0.5 5 3 - - | 2' - 2' 7 - - | 1' - 1' 5 - -", "Si- lent night ho- ly night all is calm all is bright"]),
    ex(key="F", meter="4/4", v=[". . . 5, | [1 -] [- 1] 1 3 | [2 -] [- 1] 2 3 | [1 -] [- 1] 3 5 | 6 - - .", "Should auld ac- quain- tance be for- got and nev- er brought to mind"]),
    ex(key="G", meter="4/4", v=["3 2 1 2 | 3 3 3 - | 2 2 2 - | 3 5 5 - | 3 2 1 2 | 3 3 3 3 | 2 2 3 2 | 1 - - .", "Ma- ry had a lit- tle lamb lit- tle lamb lit- tle lamb Ma- ry had a lit- tle lamb its fleece was white as snow"]),
    ex(key="C", meter="4/4", v=["[5 -] [- 6] 5 4 | 3 4 5 - | 2 3 4 - | 3 4 5 -", "Lon- don bridge is fall- ing down fall- ing down fall- ing down"]),
    ex(key="C", meter="6/8", v=["1 - - 1 - - | 1 - 2 3 - - | 3 - 2 3 - 4 | 5 - - - - - | 1' 1' 1' 5 5 5 | 3 3 3 1 1 1 | 5 - 4 3 - 2 | 1 - - - - .", "Row row row your boat gent- ly down the stream mer- ri- ly mer- ri- ly mer- ri- ly mer- ri- ly life is but a dream"]),
    ex(key="G", meter="4/4", v=["1 1 2 3 | 1 3 2 5, | 1 1 2 3 | 1 - 7, -", "Yan- kee Doo- dle went to town a- rid- ing on a po- ny"])]
SONGS_ZH = [
    ex(key="D", meter="4/4", v=["5 [3~ 5] 1' - | 6 1' 5 - | 5 [1~ 2] 3 [2~ 1] | 2 - - .", "长 亭 外 古 道 边 芳 草 碧 连 天"]),
    ex(key="F", meter="2/4", v=["[3 5] [6 [6 5]] | [6 -] [3~ 2] | [3 5] [6 [6 5]] | [6 -] 3", "跑 马 溜 溜 的 山 上 一 朵 溜 溜 的 云 哟"]),
    ex(key="F", meter="4/4", v=["1 2 3 1 | 1 2 3 1 | 3 4 5 - | 3 4 5 - | [5 6] [5 4] 3 1 | [5 6] [5 4] 3 1 | 1 5, 1 - | 1 5, 1 -", "两 只 老 虎 两 只 老 虎 跑 得 快 跑 得 快 一 只 没 有 耳 朵 一 只 没 有 尾 巴 真 奇 怪 真 奇 怪"]),
    ex(key="F", meter="3/4", v=[". . [5, 5,] | 6, 5, 1 | 7, - [5, 5,] | 6, 5, 2 | 1 - .", "祝 你 生 日 快 乐 祝 你 生 日 快 乐"]),
    ex(key="C", meter="4/4", v=["1 1 5 5 | 6 6 5 - | 4 4 3 3 | 2 2 1 - | 5 5 4 4 | 3 3 2 - | 5 5 4 4 | 3 3 2 -", "一 闪 一 闪 亮 晶 晶 满 天 都 是 小 星 星 挂 在 天 空 放 光 明 好 像 许 多 小 眼 睛"])]


def songs(ls, **more):
    """[网格, 词] → snippet 用的 spec"""
    out = []
    for d in ls:
        d = dict(d); g, t = d.pop('v'); out.append(dict(d, idiom=more.get('idiom', 'pop'), v=(g, dict(role="voice", at="C4", play=dict(lyrics=t)))))
    return out


def one(g, t=None, role="voice", at="C4", **k):
    """一条线的小例子"""
    p = dict(role=role, at=at)
    if t: p['play'] = dict(lyrics=t)
    return dict(v=(g, p), **k)


# ══ 记谱 ══
@rule("slur_same_pitch", "同音上写了连线", "*", "必须",
      "a~ b 而两音同高：谱面上是延音线的样子，演奏也不再起音，读的人和写的人会各想各的",
      fix="想延长写 1 -；想再发一次声就去掉 ~；一字多音里的同音也写 -", source="Gould《Behind Bars》连线与延音线",
      exceptions="后一音带断奏、保持等记号的弓上连断（portato），或带装饰音",
      bad=one("1~ 1 2 3", role="lead"), good=[one("1 - 2~ 3", role="lead"), one("1~ 1{tenuto} 2 3", role="lead")])
def _(w):
    for l in w.mono():
        for a, b in l.steps():
            if a.slur and abs(a.midi - b.midi) < .01 and not b.marks: yield Hit(a.beat, (l,), f"{nm(a)} 用 ~ 连到同一个音：分不清是延长还是再唱一次")


HARMONIC = {(1, 0), (2, 1), (2, 2), (3, 3), (3, 4), (4, 5), (4, 6), (5, 7), (6, 8), (6, 9), (7, 10), (7, 11)}     # 和声半音阶的写法：1 b2 2 b3 3 4 #4 5 b6 6 b7 7
MIXED = {(3, 3), (3, 4), (6, 8), (6, 9), (7, 10), (7, 11), (4, 6)}


@rule("chromatic_letter", "半音经过或辅助音的字母写反了", "classical counterpoint romantic modal film", "应当",
      "调外音前后都是半音邻音，而它的字母既不合旋律半音阶（上行升、下行降），也不合和声半音阶（1 b2 2 b3 3 4 #4 5 b6 6 b7 7）；辅助音则必须换字母（2 #1 2、5 b6 5）",
      fix="上行经过 4 #4 5、5 #5 6，下行经过 6 b6 5、2 b2 1；下方辅助 2 #1 2，上方辅助 5 b6 5", source="ABRSM Grade 4–5 半音阶与等音；Gould《Behind Bars》临时记号",
      exceptions="音属于当时的和弦，或没写和弦而与别的声部照这个字母成三六度；大小调混用的 3/b3、6/b6、7/b7 来回；浪漫派、配乐里同字母的上方辅助（5 #5 5），以及不到半拍的快速经过（韦伯等人的原谱怎么好读怎么写）；调外音成串的长跑动",
      bad=[dict(key="C", idiom="classical", v=("6 #5 5 - | 1' - - -", dict(role="lead"))), dict(key="C", idiom="classical", v=("2 b2 2 3 | 1 - - -", dict(role="lead"))), dict(key="C", idiom="classical", v=("4 b5 5 3 | 1 - - -", dict(role="lead")))],
      good=[dict(key="C", idiom="classical", v=("5 #5 6 b6 | 5 - #4 5 | 2 #1 2 b3 | 2 1 - -", dict(role="lead"))), dict(key="C", idiom="classical", v=("6 b7 7 1' | 5 #4 4 3 | 5 b6 6 5 | 1 - - -", dict(role="lead")))])
def _(w):
    for l in w.mono():
        for n in l.notes:
            p, x = n.prev, n.next
            if p is None or x is None or n.beat - p.end > .01 or x.beat - n.end > .01: continue
            a = acc(n)
            if not a or not a[1] or None in (p.dia, x.dia) or n.key.contains(n.midi) or in_chord(n): continue
            u, v = n.midi - p.midi, x.midi - n.midi
            if abs(abs(u) - 1) > .01 or abs(abs(v) - 1) > .01 or n.dur < .5 - 1e-6 and l.idiom in ('romantic', 'film'): continue
            if any((acc(y) or (0, 0))[1] for y in (p, x)): continue                              # 调外音成串
            if n.chord is None and any(m.dia is not None and (m.dia - n.dia) % 7 in (2, 5) and round(m.midi - n.midi) % 12 in (3, 4, 8, 9) for y in w.lines if y is not l and not y.drums for m in y.sounding(n.beat)): continue      # 没写和弦时，别的声部正照这个字母与它成三六度：是当时和弦里的音
            h = (a[0], round((n.midi - n.key.tonic_pc) % 12))
            if (u == v and n.dia == x.dia and h not in HARMONIC) or (u != v and n.dia == p.dia == x.dia and h not in MIXED and not (u > 0 and l.idiom in ('romantic', 'film'))):
                yield Hit(n.beat, (l,), f"{nm(p)}–{nm(n)}–{nm(x)} 里的 {nm(n)} 应写成 {nm(_Fake(n.midi, n.dia + (-1 if (u > 0) == (u == v) else 1)))}")


class _Fake:
    def __init__(s, midi, dia): s.midi, s.dia = midi, dia


@rule("scale_tone_respelled", "调里有的音写成了别的字母", "classical counterpoint romantic modal film pop chinese", "应当",
      "音高就是本调的某一级，字母却是另一级（C 大调把 F 写成 E#，G 大调把 F# 写成 Gb）",
      fix="直接写那一级的数字", source="ABRSM Grade 3–4 等音；Gould《Behind Bars》",
      exceptions="按记号方向走小二度的导音或上邻音（E#→F#、Cb→Bb）；音属于当时的和弦，如减七、增六、副属；离调到远关系调的段落应另写 key",
      bad=dict(key="G", idiom="classical", v=("G4 A4 Gb4 G4", dict(role="lead"))), good=[dict(key="G", idiom="classical", v=("G4 A4 F#4 G4", dict(role="lead"))), dict(key="D", idiom="classical", v=("F#4 E#4 F#4 D4", dict(role="lead")))])
def _(w):
    for l in w.mono():
        for n in l.notes:
            a = acc(n)
            if not a or not a[1] or abs(n.midi - round(n.midi)) > .01 or not n.key.contains(n.midi) or in_chord(n): continue
            x = n.next
            if x is not None and x.dia is not None and x.dia - n.dia == (1 if a[1] > 0 else -1) and abs(x.midi - n.midi) <= 2: continue
            g = next((i for i in range(1, 8) if abs((n.key.pitch(i) - n.midi + 6) % 12 - 6) < .01), None)
            if g: yield Hit(n.beat, (l,), f"{nm(n)} 就是 {n.key.name} 的第 {g} 级，应写 {g}（{nm(_Fake(n.midi, n.dia + ((g - a[0] + 3) % 7 - 3)))}）")


# ══ 可唱 ══
@rule("sung_leap", "一步跳过八度还多", SUNG, "应当", "人声线相邻两音（中间没有换气的休止）相距超过八度",
      fix="中间加一个和弦音，或把后半句移低八度", source="Open Music Theory：旋律写作；合唱写作通则",
      exceptions="跨乐句换区、从两拍以上的长音跳走；约德尔、戏曲翻高、花腔咏叹调（用 allow 写明）；器乐线不查",
      bad=one("1 3' 5 3 | 1 - - .", idiom="pop"), good=one("1 1' 7 6 | 5 - 1 ."))
def _(w):
    for l in sung(w):
        for a, b in l.steps(.24):
            if abs(b.midi - a.midi) > 12.5 and not (a.phrase and b.phrase and a.phrase[0] != b.phrase[0]) and a.dur < 2 - 1e-6 and not said(w, b, 'melodic_aug', 'melodic_leap_strict') and not said(w, a, 'melodic_aug', 'melodic_leap_strict'):
                yield Hit(b.beat, (l,), f"{nm(a)}→{nm(b)} 跳了 {abs(b.midi - a.midi):g} 个半音，超过八度")


@rule("song_too_wide", "一个人唱的音域太宽", SUNG, "应当", "一条人声线最低到最高超过 19 个半音（八度加纯五度；古典、对位、浪漫的合唱与艺术歌曲放到两个八度），短于半拍的装饰音不算",
      fix="副歌比主歌高三到七个半音就够；把最低一句换成高一些的和弦音", source="Essen 民歌集 350 首里只有 1% 超过；巴赫众赞歌三成男低音在 19–24 之间，所以古典放宽",
      exceptions="歌剧、音乐剧的专业独唱；对唱要分成两轨",
      bad=one("1, 3, 5, 1 | 3 5 1' 3' | 5' - 1' -", idiom="pop"), good=one("5, 1 3 5 | 1' - 7 6 | 5 3 1 -", idiom="pop"))
def _(w):
    for l in sung(w):
        ns = [n for n in l.notes if n.dur >= .5 - 1e-6]
        if not ns: continue
        lo, hi = min(ns, key=lambda n: n.midi), max(ns, key=lambda n: n.midi)
        if hi.midi - lo.midi > (24.5 if l.idiom in ('classical', 'counterpoint', 'romantic') else 19.5): yield Hit(hi.beat, (l,), f"从 {nm(lo)}（{w.where(lo.beat)}）到 {nm(hi)}，共 {hi.midi - lo.midi:g} 个半音，普通人唱不下来")


@rule("stray_accidental", "升降音孤零零的", "classical counterpoint romantic modal film", "应当",
      "无伴奏的单条旋律里，一个调外音（半拍以上）两边都是跳进：既不是经过、辅助，也不倾向任何音",
      fix="让它的前或后有一边是二度；要是换了调，就写 key；要是属于某个和弦，就写 chords", source="ABRSM Grade 6 半音装饰；Open Music Theory：外音",
      exceptions="有和弦或有别的声部时由 harmony、counterpoint 管；分解和弦里的变音把和弦写出来就不查；中国调式的偏音与宫外音归 cn_pian、cn_foreign",
      bad=dict(key="C", idiom="modal", v=("1 5 b2 6 | 5 3 1 -", dict(role="lead"))), good=dict(key="C", idiom="modal", v=("1 5 #4 5 | b7 6 5 -", dict(role="lead"))))
def _(w):
    if w.chords or sum(not l.drums for l in w.lines) != 1: return
    for l in w.mono():
        for n in l.notes:
            if n.dur < .5 - 1e-6 or n.key.contains(n.midi, .3) or n.chord: continue
            if n.key.scale.minorish and round((n.midi - n.key.tonic_pc) % 12) in (9, 11): continue
            s = [abs(y.midi - n.midi) for y, g in ((n.prev, n.beat - n.prev.end if n.prev else 9), (n.next, n.next.beat - n.end if n.next else 9)) if y is not None and g < 1]
            if len(s) == 2 and min(s) > 2.3: yield Hit(n.beat, (l,), f"{nm(n)} 不在 {n.key.name} 里，前后又都是跳进（{s[0]:g}、{s[1]:g} 个半音）")


@rule("accidental_litter", "升降号撒得到处都是", "classical counterpoint modal pop film", "应当",
      "调外音占到旋律时值的三成以上，其中一半以上不走半音、也不是和弦音：听起来是走调而不是转调",
      fix="真的转了调就写 key；借来的音配上含它的和弦；其余改回调内音", source="调性旋律写作通则",
      exceptions="中国调式归 cn_foreign；蓝调、爵士、浪漫派半音旋律、无调性不查；半音经过、辅助音不算",
      bad=dict(key="C", idiom="modal", v=("1 b3 #4 b2 | 5 #1 b6 3 | b7 #4 1 #5 | 2 b3 #1 1", dict(role="lead"))), good=dict(key="C", idiom="modal", v=("1 2 #2 3 | 5 #4 4 3 | 2 #1 2 3 | 1 - - -", dict(role="lead"))))
def _(w):
    for l in tunes(w):
        if len(l.notes) < 12: continue
        out = [n for n in l.notes if not n.key.contains(n.midi, .3) and not in_chord(n) and not (n.key.scale.minorish and round((n.midi - n.key.tonic_pc) % 12) in (9, 11))]
        tot = sum(n.dur for n in l.notes); d = sum(n.dur for n in out)
        loose = [n for n in out if not any(y is not None and .5 < abs(y.midi - n.midi) < 1.5 for y in (n.prev, n.next))]
        if d > .3 * tot and len(loose) > .5 * len(out): yield Hit(out[0].beat, (l,), f"{d / tot:.0%} 的时值在 {n.key.name if (n := out[0]) else ''} 之外，{len(loose)} 处没有半音归宿")


@rule("jumpy_line", "一路都在跳", "classical modal chinese film pop japanese", "建议", "人声线里相邻不同音走二度（五声里的邻级也算）的不到两成",
      fix="在骨架音之间填经过音；或者干脆把它交给器乐", source="Huron《Sweet Anticipation》：各地旋律都以小音程为主", exceptions="山歌、号角、约德尔；琶音主题；两个声部合成的复合旋律",
      bad=one("1 5 3 1' | 5 1 6 2 | 5 1' 3 6 | 2 5 1 -"), good=one("1 2 3 5 | 6 5 3 2 | 1 2 3 2 | 1 - - -"))
def _(w):
    for l in sung(w):
        iv = [(a, b) for a, b in l.steps(.5) if abs(a.midi - b.midi) > .3]
        if len(iv) < 12: continue
        r = sum(_step(a, b) for a, b in iv) / len(iv)
        if r < .2: yield Hit(None, (l,), f"相邻音只有 {r:.0%} 是级进，难唱也难记")


def _step(a, b):
    d = abs(a.midi - b.midi)
    if d < (3.6 if a.line.idiom == 'chinese' else 2.6): return True          # 五声里小三度就是邻级
    if d > 4.1: return False
    s = a.key.scale.steps; t = lambda x: next((i for i, v in enumerate(s) if abs((v + a.key.tonic_pc - x + 6) % 12 - 6) < .3), None)
    i, j = t(a.midi), t(b.midi)
    return i is not None and j is not None and (i - j) % len(s) in (1, len(s) - 1)


# ══ 记得住 ══
@rule("nothing_recurs", "一个音型也没再出现过", "classical counterpoint romantic modal chinese pop film electronic", "应当",
      "八小节以上的旋律，没有任何一个小节的节奏型再现，也没有任何五个音的音程走向再现：听完什么都记不住",
      fix="挑一个一两小节的节奏型，每句开头都用它，音高可以变", source="Schoenberg《Fundamentals of Musical Composition》动机章",
      exceptions="散板、即兴引子、无终旋律（写明）；raga、maqam、氛围、无调性不查",
      bad=dict(key="C", idiom="pop", v=("1 - 3 [5 2] | [6 4] 1 - 7 | 2 [. 5] 3 - | [1 2 6] 5 . 4 | 3 . [6 1] - | [7 -] [2 5] 4 . | [5 3 1 6] - 2 - | 4 [5 .] [. 1] 1", dict(role="lead"))),
      good=dict(key="C", idiom="pop", v=("1 [2 3] 5 - | 6 [5 3] 2 - | 1 [2 3] 5 6 | 5 - - . | 1 [2 3] 5 - | 6 [5 3] 2 - | 3 [2 1] 2 7, | 1 - - .", dict(role="lead"))))
def _(w):
    for l in tunes(w):
        bars = collections.defaultdict(list)
        for n in l.notes: bars[w.bar_of(n.beat)].append(n)
        if len(bars) < 8 or len(l.notes) < 16: continue
        rh = collections.Counter(tuple(round(w.pos(n.beat), 3) for n in b) for b in bars.values())
        if any(c > (1 if len(k) > 1 else 2) for k, c in rh.items()): continue
        iv = [round(b.midi - a.midi) for a, b in zip(l.notes, l.notes[1:])]
        dg = [(b.dia - a.dia) if None not in (a.dia, b.dia) else None for a, b in zip(l.notes, l.notes[1:])]
        if any(c > 1 for g in (iv, dg) for k, c in collections.Counter(zip(g, g[1:], g[2:], g[3:])).items() if None not in k and any(k)): continue
        yield Hit(None, (l,), f"{len(bars)} 小节里没有一个节奏型或音型出现过两次")


@rule("same_value_run", "八小节一个时值走到底", "classical pop modal film chinese romantic", "建议", "旋律连续八小节以上所有音等长（人声任何时值，器乐一拍以上），句尾也不停",
      fix="句尾放长，句中加附点或切分", source="Perricone《Melody in Songwriting》节奏对比", exceptions="无穷动、练习曲、圣咏齐唱、分类对位、琶音器",
      bad=dict(key="C", idiom="pop", v=("1 2 3 4 | 5 4 3 2 | 3 4 5 6 | 5 4 3 1 | 2 3 4 5 | 6 5 4 3 | 2 3 4 2 | 3 2 1 1", dict(role="lead"))),
      good=dict(key="C", idiom="pop", v=("1 2 3 4 | 5 - 3 . | 3 4 5 6 | 5 - - . | 2 3 4 5 | 6 - 4 . | 2 3 4 2 | 1 - - .", dict(role="lead"))))
def _(w):
    sg = sung(w)
    for l in tunes(w):
        run = [l.notes[0]]
        for a, b in list(zip(l.notes, l.notes[1:])) + [(l.notes[-1], None)]:
            if b is not None and abs(a.dur - b.dur) < 1e-3 and b.beat - a.end < 1e-3: run.append(b); continue
            if (run[0].dur >= 1 or l in sg) and w.bar_of(run[-1].beat) - w.bar_of(run[0].beat) >= 7 and len(run) >= 16: yield Hit(run[0].beat, (l,), f"从这里起 {len(run)} 个音全是 {run[0].dur:g} 拍，没有长短也没有句读")
            run = [b]


@rule("flat_tune", "八小节走不出大三度", "pop classical romantic film modal chinese", "建议", "旋律连续八小节以上，最高最低相差不到 4 个半音",
      fix="第二句抬高三度，或把句尾翻到五度以上", source="Perricone《Melody in Songwriting》音区与轮廓", exceptions="说唱、念白、吟诵；主歌刻意压低、副歌展开",
      bad=dict(key="C", idiom="pop", v=("1 2 1 2 | 3 2 1 - | 1 2 3 2 | 1 - 2 - | 1 1 2 3 | 2 1 2 - | 3 2 1 2 | 1 - - -", dict(role="lead"))),
      good=dict(key="C", idiom="pop", v=("1 2 1 2 | 3 2 1 - | 5 5 6 5 | 3 - 2 - | 1 1 2 3 | 5 6 5 - | 3 2 1 2 | 1 - - -", dict(role="lead"))))
def _(w):
    for l in tunes(w):
        i, ns = 0, l.notes
        while i < len(ns):
            j, lo, hi = i, ns[i].midi, ns[i].midi
            while j + 1 < len(ns) and max(hi, ns[j + 1].midi) - min(lo, ns[j + 1].midi) < 4.5: j += 1; lo, hi = min(lo, ns[j].midi), max(hi, ns[j].midi)
            if w.bar_of(ns[j].beat) - w.bar_of(ns[i].beat) >= 7 and j - i >= 15: yield Hit(ns[i].beat, (l,), f"连续 {w.bar_of(ns[j].beat) - w.bar_of(ns[i].beat) + 1} 小节只在 {hi - lo:g} 个半音里转"); i = j + 1
            else: i += 1


@rule("two_note_rut", "两个音来回倒", "classical modal pop film chinese romantic", "建议", "同一句里两个音高等长地来回交替六次以上（a b a b a b a）",
      fix="第三次换走向或换节奏", source="Open Music Theory：避免原地打转", exceptions="写出来的颤音、伴奏音型、有意的钟摆动机",
      bad=dict(key="C", idiom="pop", v=("3 2 3 2 | 3 2 3 2 | 1 - - -", dict(role="lead"))), good=dict(key="C", idiom="pop", v=("3 2 3 2 | 3 5 6 5 | 1 - - -", dict(role="lead"))))
def _(w):
    for l in tunes(w):
        ns, i = l.notes, 0
        while i + 6 < len(ns):
            j = i + 1
            while j + 1 < len(ns) and ns[j + 1].midi == ns[j - 1].midi != ns[j].midi and abs(ns[j + 1].dur - ns[j].dur) < 1e-3 and abs(ns[i].dur - ns[j].dur) < 1e-3: j += 1
            if j - i >= 6 and ns[i].dur >= .5: yield Hit(ns[i].beat, (l,), f"{nm(ns[i])} 和 {nm(ns[i + 1])} 来回倒了 {j - i} 次")
            i = max(j, i + 1)


@rule("meter_feel", "写着三拍，走的是两拍（或相反）", "classical modal pop film", "建议",
      "3/4 里八成小节的旋律恰好分成两个附点四分，或 6/8 里八成小节恰好分成三个四分：拍号选错了",
      fix="前者改 6/8，后者改 3/4", source="ABRSM Grade 3 单拍子与复拍子", exceptions="赫米奥拉（两小节以内）；西班牙、拉丁舞曲的 3/4–6/8 交替",
      bad=dict(key="C", idiom="modal", meter="3/4", v=("[1 -] [- 3] - | [5 -] [- 3] - | [4 -] [- 2] - | [1 -] [- 5] -", dict(role="lead"))), good=dict(key="C", idiom="modal", meter="3/4", v=("1 - 3 | 5 - 3 | 4 3 2 | 1 - -", dict(role="lead"))))
def _(w):
    for l in tunes(w):
        c = collections.Counter(); tot = 0; bars = collections.defaultdict(set)
        for n in l.notes: bars[w.bar_of(n.beat)].add(round(w.pos(n.beat), 3))
        for b, s in bars.items():
            m = w.meters[b]
            if (m.num, m.den) not in ((3, 4), (6, 8)) or len(s) < 2: continue
            tot += 1; c[m.den] += s == {0, 1.5} if m.den == 4 else s in ({0, 1, 2}, {1, 2}, {0, 2})
        if tot >= 4:
            for d, k in c.items():
                if k >= .8 * tot: yield Hit(None, (l,), f"{k}/{tot} 小节" + ("是两个附点四分，该写 6/8" if d == 4 else "是三个四分，该写 3/4"))


# ══ 词曲 ══
@rule("lyric_count", "字和音对不上", "*", "必须", "有词的段落里每个起音要有字（总数不等在编译时就报错，这里查漏网的）；多音节英文没断开就挤在一个音上，也算",
      fix="补字或删音；一字多音用 ~ 连起来；英文写成 a- gain", source="声乐记谱通则（Gould《Behind Bars》）", exceptions="诗歌惯常压缩的 heaven power every 等；哼唱写“啊”“hm”；整段没有词的器乐化演唱",
      bad=one("5 3 - -", "love again", idiom="pop"), good=songs(SONGS_EN[:3]) + songs(SONGS_ZH))
def _(w):
    for l, ss in worded(w):
        for s in ss:
            q = L.squeezed(s)
            if q and '\n' not in s.text: yield Hit(s.beat, (l,), f"“{s.text}”有 {q} 个音节却只占一个音，断开写")
        if w.song is None: continue
        own = {id(n) for s in ss for n in s.notes}
        for name, a, b, _ in w.sections:
            ns = [n for n in l.notes if a - 1e-6 <= n.beat < b - 1e-6]; miss = [n for n in ns if id(n) not in own]
            if miss and len(miss) < len(ns): yield Hit(miss[0].beat, (l,), f"{name} 段有 {len(miss)} 个音没有字（从这里起）")


@rule("lyrics_unread", "词没法核对", "classical romantic modal chinese pop film jazz blues", "应当", "多音节外文词没标重音又不在常用词表里，或汉字读不出声调（没装 pypinyin、粤语没写粤拼）：倒字和错重音就查不出来",
      fix="重读音节前加 ˈ，如 for- ˈlorn；汉字写 行:hang2，粤语写 我:ngo5；或 pip install pypinyin；外语歌词在 brief.lang 写明语种", source="本工具：查不了就说查不了", exceptions="brief.lang 写了别的外语（de it fr la …）就不查英文重音；la la、oh 这类衬音不查",
      bad=one("5 1' 3 5", "ver- mil- ion sea", idiom="pop"), good=[one("5 1' 3 5", "ver- ˈmil- ion sea", idiom="pop")] + songs(SONGS_EN[:2]))
def _(w):
    lg = str(lang(w) or 'en').lower()
    for l, ss in worded(w):
        if w.song is None: return
        h = [s for s in ss if s.lang != 'en' and s.tone is None and not s.py]
        if h: yield Hit(h[0].beat, (l,), ("粤语要给粤拼" if h[0].lang == 'yue' else "读不出声调") + "：" + ' '.join(dict.fromkeys(s.text for s in h[:12])))
        if not lg.startswith(('en', 'zh', 'cmn', 'yue', '英', '中', '普', '国', '粤')): continue
        u = [g for g in L.words(ss) if len(g) > 1 and g[0].lang == 'en' and all(s.stress is None for s in g) and len({s.text.lower() for s in g}) > 1 and not all(s.text.lower() in L.VOCABLE for s in g)]
        if u: yield Hit(u[0][0].beat, (l,), "没标重音：" + '、'.join(dict.fromkeys('-'.join(s.text for s in g) for g in u[:8])))


@rule("rest_in_word", "休止把一个词劈成两半", "classical counterpoint romantic modal chinese pop film jazz blues", "应当", "同一个词的两个字或音节之间有四分之一拍以上的空，听成两个词",
      fix="把休止挪到词与词之间，前一字拖满", source="Gould《Behind Bars》声乐；Pattison《Writing Better Lyrics》", exceptions="叹息、抽泣、有意切碎的人声、戏曲断腔（写明）",
      bad=[one("3 . 5 3 | 2 - 1 .", "月 亮 出 来 了", idiom="pop"), one(". 5 . 1' | 5 - - .", "to- night love", idiom="pop")], good=songs(SONGS_EN[:4]) + songs(SONGS_ZH))
def _(w):
    for l, ss in worded(w):
        for a, b in zip(ss, ss[1:]):
            g = b.beat - a.end
            if a.joined and g >= .25 - 1e-6 and secs(w, a.end, b.beat) > .12: yield Hit(a.end, (l,), f"“{a.text}{b.text}”中间空了 {g:g} 拍")


@rule("tone_reversed", "倒字：旋律把字唱成了别的字", "chinese pop film", "应当", "普通话同一个词里，上声本该低，旋律却反着走四度以上（北京唱成下行就成了背景）；变调先算好",
      fix="把上声字放低，或把旋律翻个方向；也可在上声字上写一字多音先沉下去", source="赵元任论歌词中的字调；Ladd & Kirby 2018, Tone–melody matching（各语言都回避反向）",
      exceptions="三度以内的小反向（民歌里很常见）、跨词、跨句、轻声、一字多音已经补出走向的都不报；戏曲方言唱腔按方言字调",
      bad=[one("1' 3 5 - | 1 - - .", "北 京 的 秋", idiom="pop"), one("1 2 1 2 | 5 - - .", "你 知 道 永 远", idiom="chinese")],
      good=songs(SONGS_ZH, idiom="chinese") + [one("3 1' 6 5 | 5 - - .", "北 京 的 秋 天", idiom="pop")])
def _(w):
    for l, ss in worded(w):
        for a, b in zip(ss, ss[1:]):
            if not a.joined or a.lang != 'zh' or b.lang != 'zh' or b.beat - a.end > 1: continue
            d = L.strong_dir(a, b)
            if not d or any(m[0] in ('scoop', 'slide_in', 'zhu', 'fall', 'bend', 'grace') for n in a.notes + b.notes for m in n.marks): continue
            x = a.notes[-1].midi if d < 0 else min(n.midi for n in a.notes); y = min(n.midi for n in b.notes) if d < 0 else max(n.midi for n in b.notes)
            if (y - x) * d <= -5 + .01: yield Hit(b.beat, (l,), f"“{a.text}{b.text}”（{a.py}{a.tone} {b.py}{b.tone}）字调该{'升' if d > 0 else '降'}，旋律 {nm(a.notes[-1])}→{nm(b.notes[0])} 反走 {abs(y - x):g} 个半音")


@rule("yue_tone_reversed", "粤语不协音", "chinese pop film", "必须", "粤语同一个词里相邻两字按收尾高低（高 1 2，中 3 5，低 4 6）该升而旋律降，或该降而旋律升：会听成别的字",
      fix="换字，或让旋律同向、至少同音", source="Ladd & Kirby 2018 引 Lo 2013：约 2700 对相邻字里反向只占 3%，几乎都在乐句或词组边界",
      exceptions="跨词、跨句；说唱念白；同级的字音高随意",
      bad=dict(one("2 5 3 -", "gam1- jat6 heoi3", idiom="pop"), brief=dict(lang="yue")),
      good=dict(one("5 3 5 -", "gam1- jat6 heoi3", idiom="pop"), brief=dict(lang="yue")))
def _(w):
    for l, ss in worded(w):
        for a, b, want, got in L.tone_pairs(ss):
            if a.lang == 'yue' and a.joined and want * got < 0: yield Hit(b.beat, (l,), f"“{a.text}{b.text}”（{a.tone}{b.tone} 声）该{'升' if want > 0 else '降'}，旋律却{'升' if got > 0 else '降'}")


@rule("word_stress", "重音落在了弱读音节上", "classical counterpoint romantic modal film pop jazz blues", "应当", "多音节词的重读音节所在拍位比旁边的弱读音节弱，而且不更长、也不更高：听成了别的词",
      fix="把重读音节挪到强拍，弱读放进弱起；挪不动就让重读音节更长或更高", source="Pattison《Writing Better Lyrics》；AP Music Theory 文字与节拍", exceptions="比强拍早半拍以内抢进来并拖过强拍的，按强拍算；说唱有意错位",
      bad=one("5 5 3 - | 1 - - .", "a- way we go", idiom="pop"), good=songs(SONGS_EN))
def _(w):
    for l, ss in worded(w):
        for g in L.words(ss):
            k = next((i for i, s in enumerate(g) if s.stress), None)
            if k is None or len(g) < 2: continue
            for j in (k - 1, k + 1):
                if not 0 <= j < len(g): continue
                a, b = g[k], g[j]
                if _weight(w, a) > _weight(w, b) and a.dur <= b.dur + 1e-6 and max(n.midi for n in a.notes) <= max(n.midi for n in b.notes):
                    yield Hit(a.beat, (l,), f"“{'-'.join(s.text for s in g)}”该重读 {a.text}，它却在弱位，{b.text} 在更强的拍上又不短不低"); break


def _weight(w, s):
    """这个字实际压在多强的位置（0 最强）；半拍以内的抢拍算到它拖过的那个拍上"""
    n = s.notes[0]; e = n.end; best = w.strength(n.beat); m = w.meter_at(n.beat); b0 = w.bars[w.bar_of(n.beat)]
    for t in [b0 + x for x in m.beats] + [b0 + m.bar]:
        if 1e-6 < t - n.beat <= .5 + 1e-6 and e > t + .24: best = min(best, w.strength(t))
    return best


@rule("words_too_fast", "字密到唱不清", "classical romantic modal chinese pop film jazz blues", "应当", "连续八个字以上，平均每秒超过 7.5 个字", fix="减字、放慢，或把几个字挪进弱起", source="声乐写作通则：清楚地唱约每秒 5–6 字，说唱才到 8 以上",
      exceptions="绕口令式的快歌、说唱段落（写明，或把这一轨 idiom 设为 hiphop）；短促的几个字不算",
      bad=one("[1 1 1 1] [2 2 2 2] [3 3 3 3] 1", "风 吹 过 山 岗 月 照 着 小 河 水 流 远", idiom="pop", tempo=150), good=one("[1 1 1 1] [2 2 2 2] [3 3 3 3] 1", "风 吹 过 山 岗 月 照 着 小 河 水 流 远", idiom="pop", tempo=92))
def _(w):
    if w.song is None: return
    for l, ss in worded(w):
        i = 0
        while i + 8 <= len(ss):
            j = i
            while j + 1 < len(ss) and secs(w, ss[i].beat, ss[j + 1].beat) <= (j + 1 - i) / 7.5 and ss[j + 1].beat - ss[j].end < .5: j += 1
            if j - i >= 8: yield Hit(ss[i].beat, (l,), f"从“{ss[i].text}”到“{ss[j].text}”{j - i} 个字只有 {secs(w, ss[i].beat, ss[j].beat):.1f} 秒，每秒 {(j - i) / secs(w, ss[i].beat, ss[j].beat):.1f} 个"); i = j
            i += 1


@rule("weak_word_on_top", "虚字占了最高最长的音", "chinese pop classical film romantic modal", "建议", "乐句里最高又最长的那个音给了轻声字或冠词、介词（的、了、着、a、the、of），而且落在强拍",
      fix="虚字放到弱位短音上，让实词占顶点", source="黄自论虚字；Pattison《Writing Better Lyrics》", exceptions="句尾拖长的“啊、的、了”；歌名本身以虚词开头",
      bad=one("1 1' - 5 | 3 2 1 .", "我 的 心 在 等 你", idiom="pop"), good=songs(SONGS_EN) + songs(SONGS_ZH))
def _(w):
    for l, ss in worded(w):
        g = []
        for s in ss:
            g.append(s)
            if not s.last: continue
            if len(g) > 3:
                t = max(g[:-1], key=lambda s: (max(n.midi for n in s.notes), s.dur)); top = max(n.midi for n in t.notes)
                weak = t.tone == 5 if t.lang != 'en' else w.song is not None and str(lang(w) or 'en').startswith('en') and not t.joined and t.text.lower() in L.FUNCTION
                if weak and top > max(n.midi for s in g if s is not t for n in s.notes) and t.dur >= max(s.dur for s in g[:-1] if s is not t) and w.strength(t.beat) <= 2: yield Hit(t.beat, (l,), f"这一句最高最长的音给了虚字“{t.text}”")
            g = []


@rule("closed_vowel_on_top", "最高的长音配了闭口音", "chinese pop film", "建议", "全曲最高音拖到两拍以上（且一秒以上），字的韵母却是 i、ü、u：喉咙打不开",
      fix="换成 a o ai ao ang 一类的字，或把这个高音挪到开口字上", source="声乐写作通则；Perricone《Melody in Songwriting》", exceptions="要紧而亮的效果；假声；最高音本来就不高的歌",
      bad=one("1 3 5 1' | 1' - - 6 | 5 - - .", "我 在 等 着 你 呀 啊", idiom="pop"), good=one("1 3 5 6 | 1' - - 6 | 5 - - .", "我 要 飞 向 蓝 天 啊", idiom="pop"))
def _(w):
    for l, ss in worded(w):
        top = max(n.midi for n in l.notes); lo = min(n.midi for n in l.notes)
        if top - lo < 7: continue
        for s in ss:
            if s.lang != 'zh' or not s.py: continue
            for n in s.notes:
                if n.midi == top and n.dur >= 2 - 1e-6 and secs(w, n.beat, n.end) >= 1 and L.final(s.py) in ('i', 'ü', 'u'): yield Hit(n.beat, (l,), f"全曲最高音 {nm(n)} 拖 {n.dur:g} 拍，字是“{s.text}”（{s.py}），换个开口的字")


# ══ 比对旋律 ══
def _rung(m, key):
    """五声里从低到高第几个音，差一个就是走一步；清乐、雅乐、燕乐看它的五正声。不是五声性的调、不在骨架上的音 → None"""
    g = gong_of(key)[0]; s = PENTA if g is not None else tuple(key.scale.steps)
    if len(s) != 5: return None
    o, r = divmod(round(m) - (key.tonic_pc if g is None else g), 12); return 5 * o + s.index(r) if r in s else None


def _parse(w, text, at=0.0):
    """网格谱 → [(起拍, 音高, 自然音级序号或 None)]，按全曲第一个调读；一小节多长照 at 处的拍号"""
    from ..grid import pat
    k = w.keys[0]; m = w.meter_at(at).bar; out = []
    for e in pat(text).query(0):
        t = e.tok
        if t.kind == 'tie': continue                                # 以“-”开头：接着前面的音，不是新的起音
        if t.kind == 'deg':
            d = (LET.index(k.tonic[0]) + int(t.n) - 1 + 7 * t.oct) if k.scale.ndeg == 7 else None
            out.append((float(e.t) * m, k.pitch(int(t.n), t.acc, t.oct), d))
        elif t.kind == 'abs': out.append((float(e.t) * m, t.n + t.acc + 12 * t.oct, None))
        else: raise ValueError("只能用级数或音名")
    return sorted(out)


def match(l, tune, i, loose=False):
    """从 l 的第 i 个音起能对上 tune 的前几个音：允许整体移调、整体放大缩小；loose 时按音阶级数比（调内模进也算，五声性的调按五声的级数走）"""
    ns = l.notes; k = None; home = l.w.keys[0]; step = penta = True      # 两把尺子：半音或七声级数、五声级数；整句要从头到尾都合同一把
    for j, (t, m, d) in enumerate(tune):
        if i + j >= len(ns): return j
        n = ns[i + j]
        free = loose or n.key != home
        step &= abs((n.midi - ns[i].midi) - (m - tune[0][1])) < .6 or free and None not in (n.dia, ns[i].dia, d, tune[0][2]) and n.dia - ns[i].dia == d - tune[0][2]
        if penta: q = [_rung(n.midi, n.key), _rung(ns[i].midi, ns[i].key), _rung(m, home), _rung(tune[0][1], home)] if free else [None]; penta = None not in q and q[0] - q[1] == q[2] - q[3]
        if not (step or penta): return j
        if j:
            r = (n.beat - ns[i].beat) / (t - tune[0][0])
            if k is None: k = r
            if abs(r - k) > .02 * k or (k not in (.25, .5, 1, 2, 4) and loose): return j
    return len(tune)


def _keep(w, text, lines, a=0.0, b=1e9):
    """tune 是否原样出现；→ None 或 (拍, 线, 说明)"""
    try: tune = _parse(w, text)
    except Exception as e: return None, None, f"读不懂这段旋律：{str(e)[:80]}；要写成网格谱，如 \"1 1 5 5 | 6 6 5 -\""
    best = (-1, None, 0)
    for l in lines:
        for i, n in enumerate(l.notes):
            if a - 1e-6 <= n.beat < b - 1e-6:
                c = match(l, tune, i)
                if c == len(tune): return None
                if c > best[0]: best = (c, l, i)
    c, l, i = best
    if l is None: return None, None, "这里没有旋律线"
    n = l.notes[i + c] if i + c < len(l.notes) else None
    return (n or l.notes[-1]).beat, l, f"原旋律共 {len(tune)} 个音，最像的一处只对上前 {c} 个，" + (f"第 {c + 1} 个音写成了 {nm(n)}（{n.dur:g} 拍）" if n else "后面断了")


def quoted(w, text, lines, a, b):
    """这段旋律在 [a, b) 里第一处找得到的地方：→ (时值放大几倍, 移了几个半音)；找不到 None"""
    tune = _parse(w, text, a)
    for l in lines or [l for l in w.lines if not l.poly and not l.drums]:
        for i, n in enumerate(l.notes):
            if a - 1e-6 <= n.beat < b - 1e-6 and match(l, tune, i) == len(tune): return (l.notes[i + 1].beat - n.beat) / (tune[1][0] - tune[0][0]) if len(tune) > 1 else 1.0, n.midi - tune[0][1]


# ══ 主张 ══
def _line(w, name, a, b):
    """指定的线，或这里的主旋律"""
    ls = [l for l in w.lines if not l.drums and not l.poly and any(a - 1e-6 <= n.beat < b - 1e-6 for n in l.notes)]
    if name: return next((l for l in ls if l.name == name), None) or thread(w, name, a, b)
    if w.melody in ls: return w.melody
    c = [l for l in ls if l.role in TUNE] or ls
    return max(c, key=lambda l: sum(n.dur for n in l.notes)) if c else None


def _span(w, name, a, b):
    l = _line(w, name, a, b)
    return l, [n for n in l.notes if a - 1e-6 <= n.beat < b - 1e-6] if l else []


SHAPES = ("arch", "valley", "rise", "fall", "wave", "axis", "terrace")
ZH = dict(arch="拱形", valley="谷形", rise="上行", fall="下行", wave="波浪", axis="绕轴", terrace="阶梯")


def shapes_of(ns):
    """一串音符合哪些轮廓"""
    a, b = ns[0].beat, ns[-1].end; T = max(b - a, 1e-6); out = set()
    def mean(x, y):
        z = [(n.midi, min(n.end, a + y * T) - max(n.beat, a + x * T)) for n in ns]; z = [(m, d) for m, d in z if d > 1e-6]
        return sum(m * d for m, d in z) / sum(d for _, d in z) if z else None
    th = [mean(i / 3, (i + 1) / 3) for i in range(3)]
    if None in th: th = [ns[0].midi, sum(n.midi for n in ns) / len(ns), ns[-1].midi]
    f, l, hi, lo = ns[0].midi, ns[-1].midi, max(n.midi for n in ns), min(n.midi for n in ns)
    ph, pl = [[(n.beat - a) / T for n in ns if n.midi == v] for v in (hi, lo)]
    if hi - f >= 3 and hi - l >= 3 and any(.1 < p < .92 for p in ph) and th[1] >= max(min(th[0], th[2]), (th[0] + th[2]) / 2): out.add('arch')
    if f - lo >= 3 and l - lo >= 3 and any(.1 < p < .92 for p in pl) and th[1] <= min(max(th[0], th[2]), (th[0] + th[2]) / 2): out.add('valley')
    if th[2] - th[0] >= 2 and l - f >= 3: out.add('rise')
    if th[0] - th[2] >= 2 and f - l >= 3: out.add('fall')
    c = collections.Counter()
    for n in ns: c[n.midi] += n.dur
    x, d = c.most_common(1)[0]
    if d >= .35 * sum(c.values()) and hi - x <= 5 and x - lo <= 5: out.add('axis')
    turn, last, s = 0, ns[0].midi, 0                     # 折返：离上个转折点三个半音以上才算
    for n in ns:
        e = n.midi - last
        if s == 0 and abs(e) >= 3: s = 1 if e > 0 else -1; last = n.midi
        elif s and e * s > 0: last = n.midi
        elif s and e * s <= -3: turn += 1; s = -s; last = n.midi
    if turn >= 3: out.add('wave')
    w = ns[0].w; bars = collections.defaultdict(list)
    for n in ns: bars[w.bar_of(n.beat)].append(n.midi)
    k = [max(v) for _, v in sorted(bars.items())]
    if len(k) >= 3 and all(y >= x for x, y in zip(k[:3], k[1:3])) and k[2] - k[0] >= 3 or len(k) >= 4 and sum(y > x for x, y in zip(k, k[1:])) >= .7 * (len(k) - 1): out.add('terrace')
    return out


@rule("top_spent", "最高点之前已经到过顶了", "classical romantic pop film jazz modal chinese", "建议", "shape 里声明了 top=，在它四小节以前，同一批旋律声部已有两次以上在离最高音不到大二度的地方停留一拍以上",
      fix="前面那几处低一个三度，或缩短成经过，把那一带留给最高点", exceptions="最高点那一段本来就是前面材料的重复；最后四小节里一步步推上去", ear="停住", source="Schoenberg《Fundamentals of Musical Composition》高潮只有一个",
      bad=dict(form="A:12", v="1 2 3 5 | 6 - 5 3 | 2 7 - 5 | 3 - 2 1 | 1 2 3 5 | 6 7 - 5 | 3 2 1 2 | 3 - 5 - | 1 2 3 2 | 3 5 6 5 | 1' - 5 3 | 1 - - .", claims=[("shape", "*", "free top=A:11")]),
      good=dict(form="A:12", v="1 2 3 5 | 3 - 5 3 | 2 5 - 3 | 3 - 2 1 | 1 2 3 5 | 3 5 - 5 | 3 2 1 2 | 3 - 5 - | 1 2 3 2 | 3 5 6 5 | 1' - 5 3 | 1 - - .", claims=[("shape", "*", "free top=A:11")]))
def _(w):
    if w.song is None: return
    for k, _, a, kw in w.song.claims:
        m = re.search(r"\btop=(\S+)", str(a[0] if a else kw.get('text', ''))) if k == 'shape' else None
        if not m: continue
        try: x, y = next((w.song.barb[r[0]], w.song.barb[r[1]]) for r in w.song._bars_where(m[1].split(',')[0]))
        except Exception: continue
        ls = [l for l in tunes(w) if not l.poly]; here = [n for l in ls for n in l.notes if x - 1e-6 <= n.beat < y - 1e-6]
        if not here: continue
        t = max(here, key=lambda n: n.midi); near = [n for l in ls for n in l.notes if n.beat < t.beat - 4 * w.meter_at(t.beat).bar and 0 <= t.midi - n.midi < 2 and n.dur >= 1 - 1e-6]
        if len(near) >= 2: yield Hit(near[0].beat, (near[0].line,), f"最高点 {nm(t)} 在{w.where(t.beat)}，可是 {'、'.join(f'{nm(n)}（{w.where(n.beat)}）' for n in near[:3])} 已经在那一带停过，听的人不觉得到了新的高度")


@claim("contour", "这一段旋律的轮廓",
       shape=(REQ, SHAPES, "arch 拱 valley 谷 rise 升 fall 降 wave 波浪 axis 绕着一个音 terrace 一层层抬高"), line=(None, None, "哪一轨，缺省为主旋律"),
       bad=dict(v="5 4 3 2 | 1 - - .", claims=[("contour", "A", "arch")]), good=[dict(v="1 2 3 5 | 6 5 3 1", claims=[("contour", "A", "arch")]), dict(v="5 4 3 2 | 1 - - .", claims=[("contour", "A", "fall")]), dict(v="5 6 5 4 | 5 3 4 5", claims=[("contour", "A", "axis")])], ear="停住")
def _(w, a, b, p):
    l, ns = _span(w, p['line'], a, b)
    if len(ns) < 3: yield Hit(a, (l,) if l else (), "这里没有够长的旋律"); return
    s = shapes_of(ns)
    if p['shape'] not in s: yield Hit(a, (l,), f"说是{ZH[p['shape']]}，实际是{'、'.join(ZH[x] for x in SHAPES if x in s) or '看不出走向'}（{nm(ns[0])} 起，最高 {nm(max(ns, key=lambda n: n.midi))}，最低 {nm(min(ns, key=lambda n: n.midi))}，{nm(ns[-1])} 收）")


@claim("peak", "这一段的最高音只出现一次，并且落在指定的小节", bar=(None, None, "从这一段数起的第几小节；不写就只查唯一"), line=(None, None, "哪一轨，缺省为主旋律"),
       bad=[dict(v="1 5 3 5 | 2 5 3 1", claims=[("peak", "A")]), dict(v="1 2 3 5 | 1 2 3 1", claims=[("peak", "A", 2)])], good=dict(v="1 2 3 2 | 3 6 5 3", claims=[("peak", "A", 2)]), ear="停住")
def _(w, a, b, p):
    l, ns = _span(w, p['line'], a, b)
    if not ns: yield Hit(a, (), "这里没有旋律"); return
    t = max(n.midi for n in ns); g = [m for m in merged(ns) if m[0].midi == t]
    if len(g) > 1: yield Hit(g[1][0].beat, (l,), f"最高音 {nm(g[0][0])} 出现了 {len(g)} 次：{'、'.join(w.where(m[0].beat) for m in g[:4])}")
    k = w.bar_of(g[0][0].beat) - w.bar_of(a) + 1
    if p['bar'] is not None and all(w.bar_of(m[0].beat) - w.bar_of(a) + 1 != p['bar'] for m in g): yield Hit(g[0][0].beat, (l,), f"说最高点在第 {p['bar']} 小节，实际在第 {k} 小节")


@claim("tune", "这里原样引用一段旋律（可移调、可整体放大缩小、可加装饰记号）", text=(REQ, None, "网格谱，如 \"1 1 5 5 | 6 6 5 -\""), line=(None, None, "哪一轨，缺省为任何一条线"),
       bad=dict(v="1 1 5 5 | 6 5 5 -", claims=[("tune", "A", "1 1 5 5 | 6 6 5 -")]), good=dict(v="1 1 5 5 | 6 6 5 -", claims=[("tune", "A", "1 1 5 5 | 6 6 5 -")]))
def _(w, a, b, p):
    rs = [_keep(v, p['text'], [thread(v, p['line'], a, b)] if p['line'] else [l for l in v.lines if not l.poly and not l.drums], a, b) for v in dict.fromkeys((w, ear(w, '停住')))]      # 推弦当装饰听、当两个音听，对得上一种就算
    if all(rs): r = rs[0]; yield Hit(r[0] if r[0] is not None else a, (r[1],) if r[1] else (), r[2])


def hooks(w):
    """声明过的 hook → [(位置词, 起拍, 止拍, 读好的短句)]；读不懂的不在内，由主张自己报"""
    from .core import CLAIMS, claimed
    for _, wd, i, j, a, k in claimed(w, 'hook'):
        try: yield wd, w.song.barb[i], w.song.barb[j], _parse(w, CLAIMS['hook'].bind(a, k)['text'])
        except Exception: continue


def refrain(w, tune, a, b):
    """这个短句（_parse 过的）在 [a, b) 里 → (几遍, 第一遍的起拍, 第一遍到第几秒唱完, 各遍共占几成)；几条线同时唱的算一遍"""
    def said(v):
        got = {}
        for l in v.lines:
            if l.poly or l.drums: continue
            for i, n in enumerate(l.notes):
                if a - 1e-6 <= n.beat < b - 1e-6 and match(l, tune, i, True) == len(tune): got.setdefault(round(n.beat * 4), (n.beat, l.notes[i + len(tune) - 1].end))
        return sorted(got.values())
    r = max((said(v) for v in (w, ear(w, '停住'))), key=len)
    if not r: return 0, None, None, 0.0
    tm = w.song.tm if w.song is not None else (lambda x: x * 60 / w.tempo); c, e = 0.0, a
    for x, y in r: c += max(0.0, tm(y) - tm(max(x, e))); e = max(e, y)
    return len(r), r[0][0], tm(r[0][1]) - tm(a), c / max(tm(b) - tm(a), 1e-6)


@claim("hook", "这个短句是记忆点：在这一段里至少出现几次（移调、调内模进都算，五声性的调按五声的级数模进也算；几条线同时唱只算一次），还可以说好多早就唱完第一遍、总共占全段几成", text=(REQ, None, "网格谱，只写每一遍都不变的那几个音：弱起、句尾会变就别写进去，写了就只认一模一样的那几遍"), times=(3, None, "至少几次"),
       by=(None, None, "第几秒之前要完整唱过一遍，从开声算起；空 = 不核对"), share=(None, None, "各遍加起来至少占这一段时间的几成，如 .25；空 = 不核对"),
       bad=[dict(v="[5 5] 6 5 3 | 1 2 3 - | 4 3 2 - | 1 - - .", claims=[("hook", "A", "[5 5] 6 5 3")]),
            dict(form="A:4", v="[5 5] 6 5 3 | 1 - - . | . . . . | 1 - - .", c=("[5 5] 6 5 3 | 1 - - . | . . . . | 1 - - .", {}), claims=[("hook", "A", "[5 5] 6 5 3", 2)]),
            dict(form="A:8", tempo=60, v="1 - - - | 2 - - - | 3 - - - | 2 - - - | [5 5] 6 5 3 | [5 5] 6 5 3 | [5 5] 6 5 3 | 1 - - .", claims=[("hook", "A", "[5 5] 6 5 3", 3, 10)]),
            dict(form="A:16", v="[5 5] 6 5 3 | 1 - - . | 2 - - . | 3 - - . | [5 5] 6 5 3 | 1 - - . | 2 - - . | 1 - - .", claims=[("hook", "A", "[5 5] 6 5 3", 4, None, .5)]),
            dict(form="A:2 B:2", key="D 清乐羽", keys={"B": "D 清乐宫"}, **{"v@A": "5 - [7 5] [4 5] | 1 - - -", "v@B": "5 - [7 5] [3 5] | 1 - - -"}, claims=[("hook", "*", "5 - [7 5] [4 5]", 2)])],
       good=[dict(v="[5 5] 6 5 3 | [4 4] 5 4 2 | [5 5] 6 5 3 | 1 - - .", claims=[("hook", "A", "[5 5] 6 5 3")]),
             dict(form="A:4", tempo=60, v="[5 5] 6 5 3 | [4 4] 5 4 2 | [5 5] 6 5 3 | 1 - - .", claims=[("hook", "A", "[5 5] 6 5 3", 3, 5, .7)]),
             dict(form="A:2 B:2", key="D 清乐羽", keys={"B": "D 清乐宫"}, **{"v@A": "5 - [7 5] [4 5] | 1 - - -", "v@B": "5 - [6 5] [3 5] | 1 - - -"}, claims=[("hook", "*", "5 - [7 5] [4 5]", 2)]),
             dict(form="A:2", key="C 宫", v="5 - [6 5] [3 5] | 6 - [1' 6] [5 6]", claims=[("hook", "A", "5 - [6 5] [3 5]", 2)])])
def _(w, a, b, p):
    try: tune = _parse(w, p['text'])
    except Exception as e: yield Hit(a, (), f"读不懂这个短句：{str(e)[:80]}"); return
    if len(tune) < 3: yield Hit(a, (), "记忆点至少要三个音"); return
    n, t, first, z = refrain(w, tune, a, b)
    if n < p['times']: yield Hit(a, (), f"只出现了 {n} 次，说好至少 {p['times']} 次")
    if not n: return
    if p['by'] is not None and first > p['by'] + .05: yield Hit(t, (), f"第一遍到第 {first:.1f} 秒才唱完，说好 {p['by']:g} 秒以内：删引子，或让引子先露出这一句")
    if p['share'] is not None and z < p['share']: yield Hit(a, (), f"各遍加起来占 {z:.0%}，说好至少 {p['share']:.0%}")


WHO = dict(child=(14, 9, 6, "儿童"), crowd=(17, 12, 8, "普通人"), trained=(24, 16, 12, "受过训练的人"))


@claim("singable", "这条旋律谁都能唱：音域、跳进、一口气都在范围内", who=("crowd", tuple(WHO), "child 儿童 crowd 大众 trained 专业"), line=(None, None, "哪一轨，缺省为主旋律"),
       bad=[dict(v="1, 5, 1 5 | 1' 5' 3' .", claims=[("singable", "A")]), dict(v="1 7 4 3 | 1 - - .", claims=[("singable", "A")])], good=dict(v="1 2 3 5 | 6 5 3 .", claims=[("singable", "A", "child")]), ear="停住")
def _(w, a, b, p):
    l, ns = _span(w, p['line'], a, b); R, J, S, who = WHO[p['who']]
    if not ns: yield Hit(a, (), "这里没有旋律"); return
    lo, hi = min(ns, key=lambda n: n.midi), max(ns, key=lambda n: n.midi)
    if hi.midi - lo.midi > R: yield Hit(hi.beat, (l,), f"音域 {nm(lo)}–{nm(hi)} 共 {hi.midi - lo.midi:g} 个半音，{who}以 {R} 个为限")
    for x, y in zip(ns, ns[1:]):
        d = abs(y.midi - x.midi)
        if y.beat - x.end < .5 and (d > J or (p['who'] != 'trained' and round(d) in (6, 10, 11))): yield Hit(y.beat, (l,), f"{nm(x)}→{nm(y)} 跳 {d:g} 个半音，{who}唱不准")
    s = ns[0].beat
    for x, y in list(zip(ns, ns[1:])) + [(ns[-1], None)]:
        if y is None or secs(w, x.end, y.beat) >= .15:
            if secs(w, s, x.end) > S: yield Hit(s, (l,), f"连续唱 {secs(w, s, x.end):.1f} 秒没有换气处，{who}以 {S} 秒为限")
            s = y.beat if y else s


@claim("tones", "词曲相合：相邻两字的字调与旋律走反的不超过几成", max=(.25, None, "反向比例上限；粤语用 .05"), line=(None, None, "哪一轨"),
       bad=dict(v=("1' 5 6 3 | 5 3 1 -", dict(role="voice", play=dict(lyrics="我 听 你 说 好 花 开"))), claims=[("tones", "A", .2)]), good=dict(v=("6 5 2 5 | 3 5 6 .", dict(role="voice", play=dict(lyrics="天 上 有 云 我 听 歌"))), claims=[("tones", "A")]))
def _(w, a, b, p):
    l = _line(w, p['line'], a, b); ss = [s for s in L.syllables(l, lang(w)) if a - 1e-6 <= s.beat < b - 1e-6] if l else []
    ps = L.tone_pairs(ss)
    if len(ps) < 2: yield Hit(a, (l,) if l else (), "这里没有够多能读出声调的字，没法核对"); return
    bad = [(x, y) for x, y, want, got in ps if want * got < 0]
    if len(bad) > p['max'] * len(ps) + 1e-9: yield Hit(bad[0][1].beat, (l,), f"{len(ps)} 对里有 {len(bad)} 对反向（{len(bad) / len(ps):.0%}）：{'、'.join(x.text + y.text for x, y in bad[:8])}")


@claim("rhyme", "各句末字按这个格式押韵（同一字母同韵，X 不管；按十三辙，前后鼻音不通押）。句按歌词的停顿算：休止、标点或 ||，不看 plan", scheme=(REQ, None, "如 AABA、XAXA"), line=(None, None, "哪一轨"),
       bad=dict(v=("1 2 3 . | 3 2 1 .", dict(role="voice", play=dict(lyrics="窗 外 雨 月 光 斜"))), claims=[("rhyme", "A", "AA")]), good=dict(v=("1 2 3 . | 3 2 1 .", dict(role="voice", play=dict(lyrics="山 水 长 满 地 霜"))), claims=[("rhyme", "A", "AA")]))
def _(w, a, b, p):
    l = _line(w, p['line'], a, b); ss = [s for s in L.syllables(l, lang(w)) if a - 1e-6 <= s.beat < b - 1e-6] if l else []
    e = [s for s in ss if s.last]; sch = p['scheme'].upper()
    if len(e) < len(sch): yield Hit(a, (l,) if l else (), f"格式 {sch} 要 {len(sch)} 句，这里只断得出 {len(e)} 句（句末要有休止、标点或 ||）"); return
    seen = {}
    for i, s in enumerate(e):
        c = sch[i % len(sch)]
        if i % len(sch) == 0: seen = {}
        if c == 'X': continue
        if s.lang != 'zh' or not s.py: yield Hit(s.beat, (l,), f"“{s.text}”的韵查不出（只查普通话）"); continue
        r = L.rhyme(s.py)
        if c in seen and seen[c][0] != r: yield Hit(s.beat, (l,), f"第 {i + 1} 句“{s.text}”（{s.py}）和“{seen[c][1].text}”（{seen[c][1].py}）不同韵")
        seen.setdefault(c, (r, s))
