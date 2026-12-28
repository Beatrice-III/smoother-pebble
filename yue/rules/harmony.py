"""和声规则：凡要知道“此刻是什么和弦”才判断得了的都在这里。识别函数在 yue/harmony_id.py。
和弦以 s.chords 写的为准；没写和弦的作品由纵剖面归约，归约拿不准的地方一律不报。"""
from .core import rule, claim, claimed, Hit, REQ
from .. import harmony_id as _hid
from ..harmony_id import (at, sixfour, nct, misfits, tertian, cadence_at, cadences, heard, parts, outer, during, sounding, last_tone, after, boundary, boundaries, _dia,
                          leave, tail, in_sequence, same, lowest, tonic, nn, pcname, NAMES, _step)

def spans(w):
    """规则能信的和弦：写明的；没写就只信没有乐器的四部和声、合唱。器乐里分解、双音、齐奏多，归约出来的和弦不够准，不拿它挑刺"""
    hs = _hid.spans(w); return hs if hs and hs[0].declared or all(map(_sung, w.mono())) else []


CL, CC, CR = "classical", "classical counterpoint", "classical counterpoint romantic"
KP, AP, ALD = "Kostka/Payne/Almén《Tonal Harmony》", "AP Music Theory 2025 评分标准", "Aldwell & Schachter《Harmony and Voice Leading》"
V4 = lambda key, chords, s, a, t, b, **k: dict(key=key, **(dict(chords=chords) if chords else {}), s=(s, {}), a=(a, {}), t=(t, {}), b=(b, {}), **k)


MOZART = dict(key="C", idiom="classical", chords="I | V7/5 I | IV64 I | V7/3 I", s="C5 - E5 G5 | B4@3 [C5 D5] C5@2 .@2 | A5 - G5 C6 | [G5 F5 E5 F5]@2 E5 .",                            # K. 545 第一乐章开头
              b="[C4 G4 E4 G4] [C4 G4 E4 G4] | [D4 G4 F4 G4] [C4 G4 E4 G4] | [C4 A4 F4 A4] [C4 G4 E4 G4] | [B3 G4 D4 G4] [C4 G4 E4 G4]")
GREENS = dict(key="A minor", idiom="classical", meter="6/8", chords="i | VII | i | V | i | VII | i V | i", b="A2 | G2 | A2 | E2 | A2 | G2 | A2 E2 | A2",                                               # 绿袖子
              s="3@2 4 [5@3 #6]@2 5 | 4@2 2 [7,@3 1]@2 2 | 3@2 1 [1@3 #7,]@2 1 | 2@2 #7, 5,@2 1 | 3@2 4 [5@3 #6]@2 5 | 4@2 2 [7,@3 1]@2 2 | [3@3 2]@2 1 [#7,@3 #6,]@2 #7, | 1@3 1@3")
SILENT = dict(key="C", idiom="classical", meter="6/8", chords="IV | I | V7 | I | I/5 V7 | I", b="F2 | C3 | G2 | C3 | G2 G2 | C3",                                                                    # 平安夜后半
              s="6@2 6 [1'@3 7]@2 6 | [5@3 6]@2 5 3@3 | 2'@2 2' [4'@3 2']@2 7 | 1'@3 3'@3 | [1'@3 5]@2 3 [5@3 4]@2 2 | 1@6")
CANON = dict(key="D", idiom="classical", chords="I V | vi iii | IV I | IV V | I", s="F#5 E5 | D5 C#5 | B4 A4 | B4 C#5 | D5", b="D3 A2 | B2 F#2 | G2 D2 | G2 A2 | D3")                        # 帕赫贝尔


def _phr(h, y):
    """h 与 y 之间隔着乐句边界"""
    return boundary(h.w, y.beat, y.beat)


def _arrive(h, y):
    """属功能 h 到 y 算不算到了：目标和弦、它的六级（阻碍），或以目标为低音的终止四六（重属先到 I64 再到 V）"""
    return y.root in (h.aim, (h.aim - 3) % 12, (h.aim - 4) % 12) or y.pos == 5 and y.bass == h.aim


def _doubling(a, b):
    """这两条线此处正在八度齐奏（前后各一音也隔同样的八度）——算一个声部"""
    x = lambda n, m: n is not None and m is not None and abs(n.beat - m.beat) < 1e-3 and n.midi - m.midi == a.midi - b.midi
    return x(a.prev, b.prev) and x(a.next, b.next)


def _twice(w, h, pc, least=.5):
    """两个独立声部同时唱着音级 pc 达 least 拍 → (拍, 音, 音)"""
    ls = [(l, n) for l in parts(w) + [l for l in w.mono(aux=True) if l.aux] for n in during(l, h.beat, h.end) if round(n.midi) % 12 == pc]
    for i, (l, a) in enumerate(ls):
        for m, b in ls[i + 1:]:
            lo, hi = max(a.beat, b.beat, h.beat), min(a.end, b.end, h.end)
            if l is not m and hi - lo >= least - 1e-6 and not _doubling(a, b) and not (l.of and l.of == m.of and abs(a.beat - b.beat) < 1e-3 and abs(a.midi - b.midi) > 11): return lo, a, b      # 同一轨里同时按下的八度是一个人在加厚（钢琴、管风琴的八度低音）
    return None


# ═════ 重复与缺音 ═════
@rule("doubled_leading_tone", "重复导音", CC, "必须", "属和弦（V、V7、viio 及各种副属、副导）的导音只能由一个独立声部担任；两个声部都有它，就得一起上行成平行八度",
      fix="多出来的那个改成和弦的根音或五音", source=AP + " II.C.1", exceptions="八度齐奏的线、一轨里同时按下的八度都算一个声部；模进中段的 viio；五声部以上；时值不足一拍的经过；一拍以内沿和弦分解掠过导音（5–7–2）",
      bad=V4("C", "I | V | I", "C5 | B4 | C5", "E4 | D4 | E4", "G3 | B3 | G3", "C3 | G2 | C3"), good=V4("C", "I | V | I", "C5 | B4 | C5", "E4 | D4 | E4", "G3 | G3 | G3", "C3 | G2 | C3"))
def _(w):
    if len(parts(w)) > 4: return
    for h in spans(w):
        if not h.declared and h.q in ('dom7', 'dim', 'dim7', 'hdim7') and h.sure and (t := _twice(w, h, (h.root + (4 if h.q == 'dom7' else 0)) % 12, 1)) and not any(_thru(n) for n in t[1:]) \
           and any(n.next is not None and n.next.midi == n.midi + 1 and n.next.dia != n.dia for n in t[1:]):              # 没写和弦：其中一个真的当导音上行了，就不用再问下一个和弦是什么
            yield Hit(t[0], (t[1].line, t[2].line), f"{h.name} 的导音 {pcname(round(t[1].midi) % 12, h)} 同时在 {t[1].line}（{nn(t[1])}）和 {t[2].line}（{nn(t[2])}）"); continue
        if h.lt is None or not h.sure or h.deg == 0: continue                    # I 当作 V/IV 时，三音本来就是主和弦的三音
        y, _ = leave(h, h.lt)
        if y is not None and not y.sure and not h.declared and h.q in ('dom7', 'dim', 'dim7', 'hdim7') and y.next is not None and y.next.beat - h.end <= 1: y = y.next       # 归约没把握的一拍跳过去看
        if y is None or not y.sure or not _arrive(h, y): continue
        if (t := _twice(w, h, h.lt, 1)) and not (h.q == 'dim' and y.root != h.aim and in_sequence(h, h.next)) and not any(_thru(n) for n in t[1:]):
            yield Hit(t[0], (t[1].line, t[2].line), f"{h.name} 的导音 {pcname(h.lt, h)} 同时在 {t[1].line}（{nn(t[1])}）和 {t[2].line}（{nn(t[2])}）")


def _thru(n):
    """1–7–6：从上方级进来、又级进下去的经过；或 5–7–2：一拍以内沿和弦往一个方向分解过去，没有停在导音上"""
    if n.prev is None or n.next is None: return False
    a, b = n.midi - n.prev.midi, n.next.midi - n.midi
    return _step(n.prev, n) < 0 and _step(n, n.next) < 0 or a * b > 0 and 3 <= abs(a) <= 5 and 3 <= abs(b) <= 5 and n.dur <= max(n.w.meter_at(n.beat).unit, 1) + 1e-6 and n.prev.end >= n.beat - 1e-6


@rule("doubled_seventh", "重复七音", CC, "必须", "属七、副属七、减七、半减七的七音只能由一个独立声部担任；它必须下行，两个声部一起下行就是平行八度",
      fix="多出来的那个改成根音", source=AP + " II.C.1", exceptions="八度齐奏的线；五声部以上；不足一拍的经过",
      bad=V4("C", "V7 | I", "F4 | E4", "B3 | C4", "F3 | G3", "G2 | C3"), good=V4("C", "V7 | I", "F4 | E4", "B3 | C4", "G3 | G3", "G2 | C3"))
def _(w):
    if len(parts(w)) > 4: return
    for h in spans(w):
        if h.sure and h.seventh is not None and h.q in ('dom7', 'dim7', 'hdim7') and (t := _twice(w, h, h.seventh, 1)):
            yield Hit(t[0], (t[1].line, t[2].line), f"{h.name} 的七音 {pcname(h.seventh, h)} 同时在 {t[1].line} 和 {t[2].line}")


@rule("doubled_altered", "重复变化音", CC, "应当", "增六和弦的 #4 与 b6、属和弦的升五音都有固定去向，各只用一个声部",
      fix="改为重复主音（增六）或根音（属增五）", source=KP + " 23 章", exceptions="八度齐奏；五声部以上；重叠不到一拍、又不到这个和弦的一半",
      bad=V4("C minor", "It6 | V", "F#4 | G4", "C4 | D4", "F#3 | G3", "Ab2 | G2"), good=V4("C minor", "It6 | V", "F#4 | G4", "C4 | D4", "C4 | B3", "Ab2 | G2"))
def _(w):
    if len(parts(w)) > 4: return
    for h in spans(w):
        if not h.sure: continue
        for pc, t in ([(h.root, 'b6'), (h.tones.get(6), '#4')] if h.kind == 'aug6' else [(h.fifth, '升五音')] if h.aim is not None and h.fifth is not None and (h.fifth - h.root) % 12 == 8 else []):
            if pc is not None and (d := _twice(w, h, pc, min(1, h.dur / 2))): yield Hit(d[0], (d[1].line, d[2].line), f"{h.name} 的{t}（{pcname(pc, h)}）重复")


@rule("aug6_incomplete", "增六和弦没奏全", CR + " film", "应当", "写了 It6、Fr6、Ger6，整个和弦里却没有人奏 b6、#4，或三声部以上的意大利增六里没有主音：没有增六度就不是增六和弦，没有主音就没有调",
      fix="b6、#4、1 三个音先占住，四声部的 It6 重复 1", source=KP + " 23 章", exceptions="两声部；八度齐奏；晚一点由分解补出",
      bad=[V4("C minor", "It6 | V", "F#4 | G4", "F#4 | G4", "Ab3 | G3", "Ab2 | G2"), V4("C minor", "Fr6 | V", "D5 | D5", "C5 | B4", "D4 | D4", "Ab2 | G2")], good=V4("C minor", "It6 | V", "F#4 | G4", "C4 | D4", "C4 | B3", "Ab2 | G2"))
def _(w):
    for h in spans(w):
        if h.kind != 'aug6' or h.dur < .5: continue
        ns = sounding(w, h.beat, h.end); got = {round(n.midi) % 12 for n in ns}
        if len(got) < 2 or max((sum(1 for n in ns if n.beat <= x.beat + 1e-6 < n.end) for x in ns), default=0) < 3: continue
        miss = [(pc, t) for pc, t in ((h.root, 'b6'), (h.tones.get(6), '#4'), (h.third, '1')) if pc is not None and pc not in got]
        if miss: yield Hit(h.beat, (), f"{h.name} 里没有人奏 {'、'.join(f'{t}（{pcname(pc, h)}）' for pc, t in miss)}，响着的只有 {'、'.join(pcname(p, h) for p in sorted(got))}")


@rule("outer_leading_tone", "旋律与低音同担导音", "romantic", "应当", "属和弦（含副属、副导）的导音同时在最低的低音和最高的旋律上，旋律占了一拍以上，随后两拍里又没有上行半音：外框是空八度，倾向也泄掉了",
      fix="旋律换成属和弦的五音、七音，或让它上行到目标音", source=ALD, exceptions="旋律在两拍以内补上了解决；级进下行的经过音；旋律的八度加倍轨不另算；八度齐奏",
      bad=dict(key="C", chords="V/3 | I | IV", s="B4 | G4 | A4", a="D4 | E4 | F4", b="B2 | C3 | F2"), good=dict(key="C", chords="V/3 | I | IV", s="B4 | C5 | A4", a="D4 | E4 | F4", b="B2 | C3 | F2"))
def _(w):
    S, B = outer(w)
    if B is None: return
    for h in spans(w):
        y = h.next
        if h.lt is None or not h.sure or h.deg == 0 or y is None or h.bass != h.lt or not _arrive(h, y): continue
        for n in during(S, h.beat, h.end):
            b = B.at(max(n.beat, h.beat))
            if round(n.midi) % 12 != h.lt or n.dur < 1 or _thru(n) or b is None or round(b.midi) % 12 != h.lt or _doubling(n, b): continue
            m = n.next; ok = m is None
            while m is not None and m.beat < y.beat + 2 + 1e-6 and not ok: ok = m.midi == n.midi + 1; m = m.next
            if not ok: yield Hit(max(n.beat, h.beat), (S, B), f"{h.name} 的导音 {pcname(h.lt, h)} 同时在旋律（{nn(n)}）和低音（{nn(b)}），旋律随后走到 {nn(n.next)}，没有上行")
            break


def _sung(l):
    """人声，或没写明乐器的声部"""
    return l.family in ('voice', 'choir') or l.role == 'voice' or l.inst is None


def _four(w, h):
    """四个独立声部都在响的那一刻的音；织体不是四声部就 None"""
    ps = parts(w)
    if len(ps) != 4: return None
    ns = [n for l in ps if (n := l.at(h.beat))]
    return ns if len(ns) == 4 else None


@rule("sixfour_doubling", "四六和弦重复音", CC, "应当", "四声部的四六和弦重复低音（和弦五音）：根音和三音都是要解决的不协和音，重复它们就会带出平行",
      fix="把重复的那个声部改成低音的同名音", source=AP + " II.C.1", exceptions="经过、辅助四六为保持级进可以重复根音；三声部；器乐织体",
      bad=V4("C", "ii/3 | I64 | V", "D5 | C5 | B4", "A4 | E4 | D4", "D4 | C4 | G3", "F2 | G2 | G2"), good=V4("C", "ii/3 | I64 | V", "D5 | C5 | B4", "A4 | G4 | G4", "D4 | E4 | D4", "F2 | G2 | G2"))
def _(w):
    for h in spans(w):
        if h.sure and sixfour(h) == 'cadential' and (ns := _four(w, h)):
            pcs = [round(n.midi) % 12 for n in ns]
            if set(pcs) == h.pcs and pcs.count(h.fifth) < 2:
                d = next(p for p in pcs if pcs.count(p) > 1); yield Hit(h.beat, tuple(n.line for n in ns if round(n.midi) % 12 == d), f"终止四六重复了 {pcname(d, h)}，应重复低音 {pcname(h.fifth, h)}")


@rule("neapolitan_doubling", "那不勒斯六和弦的重复音", CC, "应当", "N6 四声部重复低音（四级音）；b2 是下行倾向音，不重复",
      fix="把重复的 b2 改成四级音", source=KP + " 22 章", exceptions="原位 N；钢琴与浪漫派织体",
      bad=V4("C minor", "N6 | V", "Db5 | B4", "Db4 | D4", "Ab3 | G3", "F2 | G2"), good=V4("C minor", "N6 | V", "Db5 | B4", "F4 | D4", "Ab3 | G3", "F2 | G2"))
def _(w):
    for h in spans(w):
        if h.kind == 'N' and h.pos == 3 and (ns := _four(w, h)):
            pcs = [round(n.midi) % 12 for n in ns]
            if pcs.count(h.root) > 1: yield Hit(h.beat, tuple(n.line for n in ns if round(n.midi) % 12 == h.root), f"b2（{pcname(h.root, h)}）重复了，应重复低音 {pcname(h.third, h)}")


@rule("missing_third", "和弦缺三音", CR + " film", "必须", "写的是三和弦或七和弦，全体声部加起来却只有根音和五音（及七音）：听不出大小，和记号不符；没写和弦的古典四部人声里，整一拍只剩空五度或空八度也算",
      fix="把重复的根音或五音改成三音；真要空五度就把和弦写成 X5，挂留写 Xsus2 / Xsus4", source=AP + " II.A.2",
      exceptions="两个声部的织体；全体齐奏；不足一拍的和弦（带经过音的不足两拍）；开头的空五度；复调作品最后的空五度",
      bad=[V4("C", "I | V", "C5 | D5", "G4 | G4", "C4 | D4", "C3 | G2"), V4("C", "V | I", "D5 | [G5 F5]@2 G5@2", "B4 | G4", "G4 | C4", "G2 | C3")], good=V4("C", "I | V", "C5 | B4", "G4 | G4", "E4 | D4", "C3 | G2"))
def _(w):
    hs = spans(w)
    if hs and not hs[0].declared and w.idiom == 'classical':                 # 没写和弦：四部人声里整整一拍只有根音和五音
        ls = [l for l in parts(w) if _sung(l)]
        for t, d, new in w.slices(ls) if len(ls) == 4 == len(parts(w)) else ():
            pcs = {round(n.midi) % 12 for n in d.values()}
            if len(d) < 4 or len(new) < 3 or len(pcs) > 2 or w.strength(t) > 2 or t <= hs[0].beat + 1e-3: continue
            if len(pcs) == 1 and any(len({round(n.midi) % 12 for l in ls if (n := l.at(u))}) < 2 for u in (t - .05, max(n.end for n in d.values()) + .05) if 0 < u < w.end): continue      # 连着几下都是齐奏
            r = next((p for p in pcs if (p + 7) % 12 in pcs or len(pcs) == 1), None); e = min(max(n.end for n in d.values()), t + 4)
            if r is None or min(n.dur for n in d.values()) < 1 or round(min(d.values(), key=lambda n: n.midi).midi) % 12 != r: continue
            if {round(n.midi) % 12 for l in ls for n in during(l, t, e)} & {(r + 3) % 12, (r + 4) % 12}: continue
            if len(pcs) == 1: yield Hit(t, (), f"四个声部都是 {pcname(r, at(w, t))}，没有三音也没有五音，和声在这一拍空了"); continue
            yield Hit(t, (), f"四个声部只有 {pcname(r, at(w, t))} 和 {pcname(r + 7, at(w, t))}，没有三音，听不出大小")
        return
    for h in hs:
        if not h.declared or h.third is None or h.q in ('dim7', 'hdim7') or h.dur < 1 - 1e-6 or h.kind or h.i == 0 or (h.i == len(hs) - 1 and w.idiom == 'counterpoint'): continue
        ns = sounding(w, h.beat, h.end); pcs = {round(n.midi) % 12 for n in ns}
        if h.third in pcs or h.root not in pcs or h.fifth not in pcs: continue
        if not pcs <= h.pcs:                                       # 有外音：弱位级进的短音不算数，剔掉以后还是空的才报
            if h.dur < 2 - 1e-6 or not all(round(n.midi) % 12 in h.pcs or n.beat > h.beat + 1e-3 and w.strength(n.beat) >= 2 and n.dur <= 1 + 1e-6 and nct(n) in ('passing', 'neighbor', 'escape', 'anticipation') for n in ns): continue
            if h.prev is not None and same(h, h.prev) and w.strength(h.beat) > 0 and h.third in {round(n.midi) % 12 for n in sounding(w, h.prev.beat, h.prev.end)}: continue
            pcs &= h.pcs
        if max(sum(1 for n in ns if n.beat <= x.beat + 1e-6 < n.end) for x in ns) < 3: continue
        yield Hit(h.beat, (), f"{h.name} 里没有人奏三音 {pcname(h.third, h)}，只剩 {'、'.join(pcname(p, h) for p in sorted(pcs))}")


@rule("symbol_root_missing", "标了根音却没人奏", CR + " film modal pop latin jazz", "应当", "写明的和弦从头到尾没有任何声部奏它的根音，而响着的音以最低音为根，恰好是另一个完整的三和弦或七和弦：听到的是那个和弦，记号写错了名字",
      fix="把和弦记号改成实际响着的那个，或在低音、内声部补上根音", source=KP + " 3 章；流行与爵士记谱惯例",
      exceptions="属七、属九省根音剩下减和弦（就是 viio）；增六、那不勒斯、音级集；持续低音；爵士、流行、拉丁里没有低音声部的无根音排列；不足一拍（爵士、流行两拍）的和弦",
      bad=dict(key="D", chords="I | ii7/3 | V", s="F#5 | B4 | A4", a="D5 | D4 | E4", b="D3 | G2 | A2"), good=dict(key="D", chords="I | ii7/3 | V", s="F#5 | B4 | A4", a="D5 | D4 | E4", t="A3 | E4 | C#4", b="D3 | G2 | A2"))
def _(w):
    loose = w.idiom in ('jazz', 'pop', 'latin')
    for h in spans(w):
        if not h.declared or h.kind or h.pos == 0 or h.dur < (2 if loose else 1) - 1e-6: continue
        ns = sounding(w, h.beat, h.end); w8 = {}
        for n in ns: w8[round(n.midi) % 12] = w8.get(round(n.midi) % 12, 0) + min(n.end, h.end) - max(n.beat, h.beat)
        if h.root in w8 or len(w8) < 3 or loose and not any(n.line.role == 'bass' for n in ns): continue
        lo = min((n for n in ns if n.beat <= min(x.beat for x in ns) + 1e-3 or n.beat <= h.beat + 1e-3), key=lambda n: n.midi); r = round(lo.midi) % 12
        if r != h.bass or r == h.root or max(sum(1 for n in ns if n.beat <= x.beat + 1e-6 < n.end) for x in ns) < 3: continue
        iv = {(p - r) % 12 for p in w8}; long_ = {(p - r) % 12 for p, d in w8.items() if d > min(1, h.dur / 4) + 1e-6}
        q = next((q for t, q in (((0, 4, 7, 11), 'maj7'), ((0, 3, 7, 10), 'm7'), ((0, 4, 7, 10), '7'), ((0, 4, 7), ''), ((0, 3, 7), 'm')) if set(t) <= iv and long_ <= set(t) | {2}), None)
        if q is not None: yield Hit(h.beat, (), f"和弦写的是 {h.name}，根音 {pcname(h.root, h)} 却从头到尾没人奏；实际响的是 {'、'.join(pcname(p, h) for p in sorted(w8, key=lambda p: (p - r) % 12))}，听到的是 {pcname(r, h)}{q}")


@rule("incomplete_inversion", "转位和弦不完整", CC, "应当", "四声部里，转位的三和弦与七和弦、减七与半减七要把和弦音奏全；只有原位和弦可以省五音",
      fix="把重复的音换成缺的音", source=AP + " II.A.4", exceptions="三声部以下；同一和弦内由分解补出；和弦里有外音掩着",
      bad=V4("C", "V7/3 | I", "F5 | E5", "G4 | G4", "G3 | C4", "B2 | C3"), good=V4("C", "V7/3 | I", "F4 | E4", "D4 | C4", "G3 | G3", "B2 | C3"))
def _(w):
    for h in spans(w):
        if not h.sure or h.kind or h.dur < 1 or not (h.pos in (3, 5, 7) or h.q in ('dim7', 'hdim7')) or not {3, 5} <= set(h.tones) or max(h.tones) > 7 or not (ns := _four(w, h)): continue
        got = {round(n.midi) % 12 for l in w.lines if not l.drums and l.role != 'fx' for n in during(l, h.beat, h.end)}          # 谁响着都算：双音拆出来的另一个音、伴奏轨里的音
        if got <= h.pcs and (miss := h.pcs - got): yield Hit(h.beat, (), f"{h.name} 缺 {'、'.join(pcname(p, h) for p in miss)}，{'、'.join(pcname(p, h) for p in got)} 里有重复")


# ═════ 倾向音的解决 ═════
def _lt_fail(w, l, h, bass=False):
    """线 l 在属功能和弦 h 上最后停在导音，进到主和弦（或 vi）时没有上行 → (导音, 去处, 目标和弦)"""
    n = last_tone(l, h)
    if n is None or round(n.midi) % 12 != h.lt: return None
    y = h.next
    while y is not None and y.sure and h.lt in y.pcs:            # 导音还在下一个和弦里：由下一个和弦来管
        m = last_tone(l, y)
        if m is None or round(m.midi) % 12 != h.lt: return None
        n, y = m, y.next
    if y is None or not y.sure or not _arrive(h, y) or h.aim not in y.pcs or _phr(h, y): return None
    f = after(n, tail(y))
    if not f or f[0].beat >= y.end - 1e-6: return None
    if any(round(m.midi) % 12 == h.aim and m.midi - n.midi in (1, -11) or m.midi == n.midi + 1 for m in f): return None
    p, m = n.prev, f[0]
    if p is not None and 1 <= p.midi - n.midi <= 2 and _step(n, m) < 0: return None            # 1–7–6 级进下行
    if m.midi == n.midi - 1 and m.dia == n.dia or _step(n, m) < 0 and bass: return None        # 7–b7 半音下行；低音下行音阶
    if any(o is not l and any(x.midi == n.midi + 1 for x in during(o, y.beat, y.end)) for o in parts(w)): return None      # 同一高度由别的声部接过
    if y.kind or h.q in ('dim', 'hdim7') and in_sequence(h, y): return None
    return n, m, y


@rule("leading_tone_resolution", "外声部导音未解决", CC, "必须", "旋律或低音停在导音上，和弦进到主和弦（或 vi）时要上行半音到主音；副属的临时导音同样",
      fix="让这个声部上行半音；想要完整的主和弦，由内声部去补五音", source=AP + " III.D.4；" + KP,
      exceptions="1–7–6 级进下行；7–b7 半音下行进入下一个属七；模进中段的 viio；同一高度由别的声部接过；乐句在 V 上结束、下一句另起；内声部降三度到五音",
      bad=[V4("C", "V7 | I", "B4 | G4", "F4 | E4", "D4 | C4", "G2 | C3"), V4("C", "V7/V | V", "F#4 | D4", "C4 | B3", "A3 | G3", "D3 | G2")],
      good=[V4("C", "V7 | I", "B4 | C5", "F4 | E4", "D4 | C4", "G2 | C3"), dict(key="C", chords="V/3 | vi", s="D5 | C5", b="B2 | A2"), dict(key="C", chords="I | V | vi", s="C5 | B4 | A4", b="C3 | G2 | A2"),
            dict(key="C", chords="I V | I V | I", s="E5 B4 || G4 B4 | C5", b="C3 G2 | C3 G2 | C3")])
def _(w):
    S, B = outer(w)
    for h in spans(w):
        if h.lt is None or not h.sure or h.deg == 0: continue                    # V7/IV 的三音就是 I 的三音，不强求
        for l in (S, B):
            if l is not None and (r := _lt_fail(w, l, h, l is B)): yield Hit(r[1].beat, (l,), f"{h.name}→{r[2].name}：{l} 的导音 {nn(r[0])} 走到 {nn(r[1])}，应上行到 {pcname(h.aim, r[2])}")


@rule("dim7_resolution", "减七和弦的根音未上行", CC, "应当", "viio7（含副导）进到目标和弦时，内声部的根音（导音）也要上行半音；七音下行由“七音未下行”管",
      fix="根音上行半音，七音下行级进，减五度向内收到三度", source=KP + " 14 章", exceptions="共同音减七；viio7–V7 只动一个音；连续减七半音滑行",
      bad=V4("C minor", "viio7 | i", "Ab4 | G4", "D4 | Eb4", "B3 | G3", "F2 | Eb2"), good=V4("C minor", "viio7 | i", "Ab4 | G4", "D4 | Eb4", "B3 | C4", "F2 | Eb2"))
def _(w):
    S, B = outer(w)
    if len(parts(w)) != 4: return
    for h in spans(w):
        if h.lt is None or not h.sure or h.q != 'dim7' or h.lt != h.root: continue
        for l in parts(w):
            if l not in (S, B) and (r := _lt_fail(w, l, h)): yield Hit(r[1].beat, (l,), f"{h.name}→{r[2].name}：{l} 的 {nn(r[0])} 走到 {nn(r[1])}，应到 {pcname(h.aim, r[2])}")


@rule("deceptive_voicing", "小调阻碍终止的导音", CC, "应当", "小调 V–VI 里每个声部的导音都上行到主音，VI 重复三音；下行会走出增二度",
      fix="导音到 1，其余上声部下行，VI 重复三音", source=KP + " 6、10 章", exceptions="大调内声部的导音可以降到 6；器乐织体",
      bad=V4("A minor", "V | VI", "B4 | A4", "G#4 | F4", "E4 | C4", "E3 | F3"), good=V4("A minor", "V | VI", "B4 | A4", "G#4 | A4", "E4 | C4", "E3 | F3"))
def _(w):
    S, B = outer(w)
    if len(parts(w)) != 4: return
    for h in spans(w):
        y = h.next
        if h.lt is None or not h.sure or y is None or not y.sure or y.root != (h.aim - 4) % 12 or y.q != 'maj' or y.pos != 1: continue
        for l in parts(w):
            n = last_tone(l, h)
            if l not in (S, B) and n is not None and round(n.midi) % 12 == h.lt and (f := after(n, y)) and f[0].midi < n.midi: yield Hit(f[0].beat, (l,), f"{h.name}→{y.name}：{l} 的导音 {nn(n)} 降到 {nn(f[0])}")


def _later(w, n, y):
    """单条旋律兼着几个声部：七音先跳开，最迟到下一小节头才由同一音区的音接住往下走一级（莫扎特 K.331 主题第 2–4 小节）"""
    m = n.next; lim = y.beat + w.meter_at(y.beat).bar
    while m is not None and m.beat < lim + 1e-6:
        if n.midi - m.midi in (1, 2) and (g := at(w, m.beat)) is not None and round(m.midi) % 12 in g.pcs: return True
        m = m.next
    return False


@rule("seventh_resolution", "七音未级进下行", CC, "必须", "七和弦的七音是不协和音：换到不含它的和弦时，这个声部要下行级进（可以先保持、先绕装饰音）",
      fix="七音向下走一级；想上行就把七音交给别的声部", source=AP + " III.D.3",
      exceptions="目标和弦的低音正是解决音（V43–I6、V7–I6 里七音可以上行，与低音成平行十度）；半音上行成为新的导音（4–#4）；七音在同一和弦内移交；只有一条旋律配伴奏时，先跳开、隔一小节以内才落到解决音；乐句边界；爵士、流行、浪漫派的色彩七音不查",
      bad=V4("C", "V7 | I", "B4 | C5", "F4 | G4", "D4 | E4", "G2 | C3"),
      good=[V4("C", "V7 | I", "B4 | C5", "F4 | E4", "D4 | C4", "G2 | C3"), dict(key="A", meter="6/8", chords="I | V7/3 | vi V/3 | I", s="C#5@1.5 D5@.5 C#5 E5@2 E5 | B4@1.5 C#5@.5 B4 D5@2 D5 | A4@2 A4 B4@2 B4 | C#5@6", b="A3@6 | G#3@6 | F#3@3 G#3@3 | A3@6"), V4("C", "V7/5 | I/3", "B4 | C5", "G4 | G4", "F4 | G4", "D3 | E3"), V4("C", "ii7 | I64 | V", "C5 | C5 | B4", "A4 | G4 | G4", "F4 | E4 | D4", "D3 | G2 | G2")])
def _(w):
    for h in spans(w):
        if h.seventh is None or not (h.sure or h.late and h.q == 'dom7') or h.q not in ('dom7', 'dim7', 'hdim7', 'min7', 'maj7') or (not h.declared and h.q in ('min7', 'maj7')): continue
        y, way = leave(h, h.seventh)
        if y is None or not (y.sure or not h.declared and h.q == 'dom7' and y.root == h.aim and y.kind != 'none') or _phr(h, y) or same(h, y) or (h.lt is not None and h.lt in y.pcs): continue
        for l in parts(w):
            n, ok = last_tone(l, h), True
            if n is None or round(n.midi) % 12 != h.seventh or n.dur < .5 or n.dur < 1 and n.prev and n.next and n.prev.midi == n.next.midi: continue     # 8–7–8 的短邻音
            if any(g.root == h.seventh for g in way): continue                    # 七音留下来成了下一个和弦的根音，已不是不协和音
            for g in way:
                m = last_tone(l, g); ok = ok and m is not None and round(m.midi) % 12 == h.seventh; n = m if ok else n
            f = after(n, tail(y)) if ok else []
            if not f or f[0].beat >= y.end - 1e-6: continue
            if any((round(n.midi) - round(m.midi)) % 12 in (1, 2) and abs(m.midi - n.midi) in (1, 2, 10, 11) for m in f): continue
            if (h.seventh - y.bass) % 12 in (1, 2) or f[0].midi == n.midi + 1 and (f[0].dia == n.dia or y.lt == round(f[0].midi) % 12): continue
            if any(o is not l and (g := next((x for x in during(o, h.beat, h.end) if round(x.midi) % 12 == h.seventh), None)) and any(m.midi - g.midi in (-1, -2) for m in after(g, y)) for o in parts(w)): continue     # 另一个声部的七音照样解决了
            if l is w.melody and len(parts(w)) <= 2 and _later(w, n, y): continue
            yield Hit(f[0].beat, (l,), f"{h.name}→{y.name}：{l} 的七音 {nn(n)} 走到 {nn(f[0])}，应下行到 {pcname(next((p for p in y.pcs if (h.seventh - p) % 12 in (1, 2)), h.seventh - 1), y)}")


@rule("seventh_approach", "大跳下行进入七音", CC, "应当", "七音由级进、共同音或上行跳进引入；从上方跳四度以上落到七音，不协和音没有来路",
      fix="前一个和弦里换一个更近的音", source=AP + " III.C.4", exceptions="同一和弦内换位或分解；声部互换；器乐分解音型",
      bad=dict(key="C", chords="I | V7", s="C5 | F4", b="C3 | G2"), good=dict(key="C", chords="I | V7", s="G4 | F4", b="C3 | G2"))
def _(w):
    for h in spans(w):
        if h.seventh is None or not h.sure or h.q not in ('dom7', 'dim7', 'hdim7') or h.prev is None or not h.prev.sure or h.prev.root == h.root or _phr(h.prev, h) or h.seventh in h.prev.pcs: continue
        for l in parts(w):
            n = l.at(h.beat)
            if n is None or l.role == 'bass' or abs(n.beat - h.beat) > 1e-3 or round(n.midi) % 12 != h.seventh or n.dur < 1 or n.prev is None or n.beat - n.prev.end > .1: continue
            if n.prev.midi - n.midi >= 5 and n.prev.dur >= .5: yield Hit(n.beat, (l,), f"{h.name} 的七音 {nn(n)} 是从 {nn(n.prev)} 跳下来的")


@rule("nondominant_seventh_prep", "副七和弦的七音无准备", "counterpoint", "应当", "ii7、IV7、vi7、iii7、I7 的七音先在前一和弦的同一声部作协和音，再保持过来；V7 与 viio7 不必",
      fix="前一和弦的同一声部先唱这个音", source=KP + " 15 章", exceptions="七音作 8–7 经过音；乐句开头",
      bad=dict(key="C", chords="V | ii7 | V7", s="D5 | C5 | B4", b="G3 | D3 | G2"), good=dict(key="C", chords="I | ii7 | V7", s="C5 | C5 | B4", b="C3 | D3 | G2"))
def _(w):
    for h in spans(w):
        if h.seventh is None or not h.declared or h.aim is not None or h.kind or h.prev is None or _phr(h.prev, h) or same(h, h.prev): continue
        for l in parts(w):
            n = l.at(h.beat)
            if n and round(n.midi) % 12 == h.seventh and n.beat >= h.beat - 1e-3 and n.prev is not None and n.prev.midi != n.midi: yield Hit(n.beat, (l,), f"{h.name} 的七音 {nn(n)} 前面是 {nn(n.prev)}，没有准备")


@rule("v42_resolution", "七音在低音却不下行", CC, "必须", "属七的第三转位（V42，写 V7/7）低音就是七音，离开属功能时低音必须下行级进，通常到 I/3",
      fix="后面接 I/3", source=KP + " 13 章", exceptions="先换成 V 的别的转位；低音换八度后再级进；4–b3 混合",
      bad=V4("C", "V7/7 | I", "B4 | C5", "G4 | G4", "D4 | E4", "F3 | C3"), good=V4("C", "V7/7 | I/3", "B4 | C5", "G4 | G4", "D4 | C4", "F3 | E3"))
def _(w):
    B = outer(w)[1]
    for h in spans(w):
        if h.pos != 7 or h.q != 'dom7' or not h.sure or not h.declared and B is None: continue
        y = h.next
        while y is not None and y.sure and y.bass == h.bass: y = y.next
        if y is None or not y.sure or _phr(h, y) or (y.aim is not None and y.aim == h.aim) or same(h, y): continue
        n = B and last_tone(B, h)
        if B and n is None: continue
        if n and (round(n.midi) % 12 != h.bass or (f := after(n, y)) and (_step(n, f[0]) < 0 or any(m.midi - n.midi in (-1, -2) for m in f))): continue      # 低音自己先换到别的和弦音，或已级进下行
        if (h.bass - y.bass) % 12 not in (1, 2) and y.bass != (h.bass + 1) % 12: yield Hit(y.beat, (B,) if B else (), f"{h.name} 的低音是七音 {pcname(h.bass, h)}，却跳到 {y.name} 的 {pcname(y.bass, y)}")


@rule("aug6_resolution", "增六度未反向解决", CR + " film", "必须", "意、法、德增六和弦里 #4 上行半音、b6 下行半音，反向走到同一个五级音",
      fix="两个声部各走半音到 5", source=KP + " 23 章", exceptions="接 V7 时 #4 可以半音降到 4；等音改作属七真的转了调；低音不是 b6 的共同音增六直接到 I",
      bad=V4("C minor", "It6 | V", "F#4 | D4", "C4 | B3", "C4 | G3", "Ab2 | G2"), good=V4("C minor", "It6 | V", "F#4 | G4", "C4 | D4", "C4 | B3", "Ab2 | G2"))
def _(w):
    for h in spans(w):
        y = h.next
        if h.kind != 'aug6' or y is None or _phr(h, y): continue
        five = (h.root - 1) % 12
        if not (y.root == five or (y.pos == 5 and y.bass == five)): continue
        for l in parts(w):
            n = last_tone(l, h)
            if n is None or (pc := round(n.midi) % 12) not in (h.root, h.tones[6]) or not (f := after(n, y)): continue
            up = pc != h.root
            if any(m.midi == n.midi + (1 if up else -1) for m in f) or up and 7 in y.tones and f[0].midi == n.midi - 1: continue
            yield Hit(f[0].beat, (l,), f"{h.name}→{y.name}：{l} 的 {nn(n)}（{'#4' if up else 'b6'}）走到 {nn(f[0])}，应{'上' if up else '下'}行半音到 {pcname(five, y)}")


@rule("ger6_outer_fifths", "德国增六直进 V 的外声部五度", CC, "应当", "Ger6 直接到 V，b6–b3 与 5–2 成平行五度；内声部与低音之间叫莫扎特五度，可以接受，落在外声部就露出来了",
      fix="中间插 i64（大调 I64），或改用 It6、Fr6，或把 b3 放进内声部", source=KP + " 23 章", exceptions="低音与内声部之间",
      bad=V4("C minor", "Ger6 | V", "Eb5 | D5", "C5 | B4", "F#4 | G4", "Ab2 | G2"), good=V4("C minor", "Ger6 | i64 | V", "Eb5 | Eb5 | D5", "C5 | C5 | B4", "F#4 | G4 | G4", "Ab2 | G2 | G2"))
def _(w):
    S, B = outer(w)
    if B is None: return
    for h in spans(w):
        y = h.next
        if h.kind != 'aug6' or h.fifth is None or y is None or y.root != (h.root - 1) % 12: continue
        a, b, c, d = last_tone(S, h), last_tone(B, h), S.at(y.beat), B.at(y.beat)
        if a and b and c and d and round(a.midi) % 12 == h.fifth and round(b.midi) % 12 == h.root and c.midi - a.midi == d.midi - b.midi == -1: yield Hit(y.beat, (S, B), f"{nn(b)}–{nn(a)} 到 {nn(d)}–{nn(c)} 是外声部平行五度")


@rule("neapolitan_melodic", "b2 的去向", CC, "应当", "那不勒斯和弦的 b2 向下走：到 7（减三度），或先经过 1；上行到还原的 2 就把半音倾向抹掉了",
      fix="b2 下行到 7 或 1", source=KP + " 22 章", exceptions="浪漫派半音上行线；低音里的 b2",
      bad=V4("C minor", "N6 | V", "Db5 | D5", "F4 | G4", "Ab3 | B3", "F2 | G2"), good=V4("C minor", "N6 | V", "Db5 | B4", "F4 | D4", "Ab3 | G3", "F2 | G2"))
def _(w):
    for h in spans(w):
        if h.kind != 'N' or (y := h.next) is None or _phr(h, y): continue
        for l in parts(w):
            n = last_tone(l, h)
            if l.role != 'bass' and n is not None and round(n.midi) % 12 == h.root and (f := after(n, y)) and f[0].midi == n.midi + 1: yield Hit(f[0].beat, (l,), f"{l} 的 b2（{nn(n)}）上行到 {nn(f[0])}")


@rule("neapolitan_goal", "那不勒斯没有去属", CL, "应当", "N、N6 是下属功能，后面接 V、终止四六或 viio7/V",
      fix="接 V，或 i64–V", source=KP + " 22 章", exceptions="N 自己被延长或被离调；夹在两个同根和弦之间、不过两拍的辅助和弦；弗里几亚调式的 bII–i；浪漫派与电影的 bII–I",
      bad=dict(key="C minor", chords="i | N6 | iv | i", s="G4 | Ab4 | Ab4 | G4", b="C3 | F3 | F3 | C3"), good=dict(key="C minor", chords="i | N6 | V | i", s="C5 | Db5 | B4 | C5", b="C3 | F3 | G3 | C3"))
def _(w):
    for h in spans(w):
        y = h.next
        if h.kind != 'N' or y is None: continue
        T = (h.root - 1) % 12                                      # N6/V 相对它自己的主音
        if h.dur <= 2 + 1e-6 and h.prev is not None and h.prev.root == y.root and w.strength(h.beat) >= w.strength(y.beat): continue          # 夹在两个同样的和弦之间：只是 b2 的辅助和弦
        if y.aim == T or y.aim == (T + 7) % 12 or y.kind or y.root == h.root or y.root == (T + 7) % 12 or sixfour(y) == 'cadential' or y.aim == h.root: continue
        yield Hit(y.beat, (), f"{h.name} 后面是 {y.name}，没有去属")


@rule("mixture_flat6", "借用的 b6 上行", CC, "应当", "大调借来的 iv、iiø7 里，b6 是下行倾向音，要走到 5 或保持",
      fix="b6 下行半音到 5", source=KP + " 21 章", exceptions="b6 是 bVI 的根音；接 bVII；b6 在低音里跳进；流行、电影",
      bad=dict(key="C", chords="iv | I", s="Ab4 | C5", b="F3 | C3"), good=dict(key="C", chords="iv | I", s="Ab4 | G4", b="F3 | C3"))
def _(w):
    for h in spans(w):
        if not h.declared or h.minor or h.deg not in (5, 2) or h.applied or (b6 := (tonic(h.key) + 8) % 12) not in h.pcs or h.root == b6: continue
        y, way = leave(h, b6)
        if y is None or way or _phr(h, y) or y.deg in (10, 8) or tonic(y.key) != tonic(h.key): continue
        for l in parts(w):
            n = last_tone(l, h)
            if n is not None and l.role != 'bass' and round(n.midi) % 12 == b6 and (f := after(n, y)) and not any(m.midi == n.midi - 1 for m in f) and f[0].midi > n.midi:
                yield Hit(f[0].beat, (l,), f"{h.name}→{y.name}：{l} 的 b6（{nn(n)}）上行到 {nn(f[0])}")


# ═════ 四六和弦 ═════
@rule("sixfour_type", "四六和弦没有来由", CC, "必须", "五音在低音的三和弦不稳定，只有四种用法：终止（同低音接 V）、经过（低音级进穿过）、辅助（低音不动）、分解（同和弦换低音）",
      fix="改成原位或第一转位，或让低音级进、保持", source=KP + " 9 章；" + AP + " Q7 A.3", exceptions="四类之外的只有破格；流行、民谣、爵士的 I/5 不查",
      bad=[dict(key="C", chords="I | V64 | vi | I", s="E5 | D5 | C5 | C5", b="C3 | D3 | A2 | C3"), dict(key="C", chords="I | vi64 | IV | V", s="C5 | C5 | C5 | B4", b="C3 | E3 | A2 | G2")],
      good=[V4("C", "I | IV64 | I", "C5 | C5 | C5", "E4 | F4 | E4", "G3 | A3 | G3", "C3 | C3 | C3"), dict(key="C", chords="I | V64 | I/3 | I", s="E5 | D5 | C5 | C5", b="C3 | D3 | E3 | C3"),
            dict(key="C", chords="ii/3 | I64 | V7 | I", s="D5 | C5 | B4 | C5", b="F2 | G2 | G2 | C3"), dict(key="C", chords="I | I64 | I", s="C5 | E5 | C5", b="C3 | G2 | C3"), MOZART])
def _(w):
    B = outer(w)[1]
    for h in spans(w):
        if h.sure and sixfour(h) is None and not all(x is None or x.sure for x in (h.prev, h.next)):          # 前后和弦归约不准：只看低音自己
            n = B and B.at(h.beat)
            if n is None or n.beat != h.beat or n.dur < 1 or n.prev is None or n.next is None or round(n.midi) % 12 != h.bass or boundary(w, n.beat, n.beat) or boundary(w, n.end, n.end): continue
            far = lambda m: min((round(m.midi) - h.bass) % 12, (h.bass - round(m.midi)) % 12) > 2 and not {round(x.midi) % 12 for x in sounding(w, m.beat, m.beat, True)} <= h.pcs
            if n.prev.end > n.beat - 1e-3 and n.next.beat < n.end + 1e-3 and far(n.prev) and far(n.next): yield Hit(h.beat, (B,), f"{h.name} 的五音 {nn(n)} 在低音，从 {nn(n.prev)} 跳进来、又跳到 {nn(n.next)}，后面也没有同低音的 V")
            continue
        if h.sure and sixfour(h) is None:
            p, y = h.prev, h.next
            if y is not None and _phr(h, y) or p is not None and _phr(p, h): continue
            n = B and last_tone(B, h)
            if n and round(n.midi) % 12 != h.bass: continue                         # 五音只是分解低音的一站
            yield Hit(h.beat, (), f"{p.name + '（低音 ' + pcname(p.bass, p) + '）→' if p else ''}{h.name}（低音 {pcname(h.bass, h)}）{'→' + y.name + '（低音 ' + pcname(y.bass, y) + '）' if y else ''}：低音跳进跳出，后面也没有同低音的 V")


@rule("cadential64_meter", "终止四六落在弱位", CC, "应当", "终止四六是属和弦上的双重延留，要比它解决到的 V 落在更强的拍上",
      fix="前面的下属提早半小节，让四六落在强拍", source=KP + " 9 章；" + AP + " Q7 B.3", exceptions="前面已经是 I、低音走到 5 的（分解四六）；三拍子第 2 拍四六、第 3 拍 V；两者各占整小节",
      bad=dict(key="C", chords="ii/3 I64 | V | I", s="D5 C5 | B4 | C5", b="F2 G2 | G2 | C3"), good=dict(key="C", chords="ii/3 | I64 V | I", s="D5 | C5 B4 | C5", b="F2 | G2 G2 | C3"))
def _(w):
    for h in spans(w):
        if not h.sure or sixfour(h) != 'cadential' or h.prev is None or not h.prev.sure or same(h.prev, h): continue       # I–I64–V：低音在 I 里走到 5，算分解
        y = h.next
        while y is not None and y.root != h.bass: y = y.next
        if y is not None and y.sure and h.dur >= .5 and w.strength(h.beat) > w.strength(y.beat): yield Hit(h.beat, (), f"{h.name} 在弱位，{y.name} 反而在强位")


@rule("cadential64_resolution", "终止四六没有下行解决", CC, "必须", "终止四六里低音上方的六度下行到五度、四度下行到三度（3→2、1→7）；要 V7 的七音，由重复的 5 走下来",
      fix="3→2，1→7，重复的 5 可以走到 4", source=AP + " III.D.5", exceptions="有一个声部照样解决了，重复的那个可以另走；解决转给同高度的别的声部；中间插重属",
      bad=V4("C", "I64 | V7 | I", "C5 | B4 | C5", "E4 | F4 | E4", "G3 | G3 | G3", "G2 | G2 | C3"), good=V4("C", "I64 | V7 | I", "C5 | B4 | C5", "G4 | F4 | E4", "E4 | D4 | C4", "G2 | G2 | C3"))
def _(w):
    for h in spans(w):
        if not h.sure or sixfour(h) != 'cadential': continue
        y = h.next
        if y is None or not y.sure or y.root != h.bass or w.strength(h.beat) > w.strength(y.beat): continue      # 落在弱位的另有规则管
        while y.next is not None and same(y, y.next): y = y.next
        for pc, nm, to in ((h.third, '六度', '五度'), (h.root, '四度', '三度')):
            ls = [(l, n) for l in parts(w) if (n := last_tone(l, h)) and round(n.midi) % 12 == pc]; bad = []
            for l, n in ls:
                f = [m for m in after(n, y) if m.beat >= h.end - 1e-3 or m.beat > n.beat]
                if not f or any(m.midi - n.midi in (-1, -2) for m in f) or any(x.line is not l and x.midi - n.midi in (-1, -2) for x in sounding(w, y.beat, y.end)): bad = []; break
                bad.append((l, n, f[0]))
            if bad: l, n, m = bad[0]; yield Hit(m.beat, (l,), f"{h.name}→{y.name}：{l} 的{nm} {nn(n)} 走到 {nn(m)}，应下行级进到{to}")


# ═════ 功能进行 ═════
def _ok_pair(h, y):
    return h.sure and y is not None and y.sure and h.declared and not (h.applied or y.applied or h.kind or y.kind) and tonic(h.key) == tonic(y.key) and h.key.scale.minorish == y.key.scale.minorish and not _phr(h, y)


def _tonal(k):
    n = k.scale.name.lower(); return tuple(k.scale.labels) == (1, 2, 3, 4, 5, 6, 7) and not any(x in n for x in ('dorian', 'phryg', 'lydian', 'mixo', 'locr'))


@rule("retrogression", "属倒退到下属", CC, "应当", "同一乐句里 V、viio 之后直接到原位的 IV 或 ii，张力没有解决就退回去了",
      fix="改成 V–vi–IV，或把下属放到 V 前面", source=KP + " 7 章", exceptions="半终止后另起一句；V–IV6 低音级进；IV、ii 只是夹在两个 V 之间的短暂装饰；模进；流行、蓝调、民谣合法",
      bad=dict(key="C", chords="I | V | IV | I/3", s="C5 | B4 | A4 | G4", b="C3 | G3 | F3 | E3"),
      good=[CANON, dict(key="C", chords="I | IV | V | I", s="C5 | C5 | B4 | C5", b="C3 | F3 | G3 | C3"), dict(key="C", chords="I | V | IV/3 | V7/3 | I", s="C5 | D5 | C5 | D5 | C5", b="C3 | G2 | A2 | B2 | C3")])
def _(w):
    for h in spans(w):
        y = h.next
        if not _ok_pair(h, y) or not _tonal(h.key) or h.fn != 'D' or h.aim != tonic(h.key) or y.deg not in (5, 2) or y.pos != 1 or w.strength(y.beat) > w.strength(h.beat): continue
        z = y.next
        if z is not None and z.aim == h.aim and y.dur <= h.dur or in_sequence(h, y): continue
        yield Hit(y.beat, (), f"{h.name}→{y.name}：属没有解决就退回下属")


@rule("weak_succession", "软弱的和弦连接", CC, "应当", "ii→I、ii→iii、iii→ii、iii→I、vi→I（都是原位）、IV→iii 不成进行：缺了属，或倒着走",
      fix="中间补 V 或 viio/3；或把后一个写成第一转位、四六", source=AP + " Q7 A.6；" + KP + " 7 章", exceptions="到 I/3、I64；ii65–I 变格；平行六和弦；模进；IV–iii–vi；调式与流行循环",
      bad=[dict(key="C", chords="I | ii | I", s="E5 | F5 | E5", b="C3 | D3 | C3")], good=[dict(key="C", chords="I | ii | V | I", s="E5 | D5 | B4 | C5", b="C3 | D3 | G2 | C3"), dict(key="C", chords="I | V | vi | iii | IV | I | IV | V", s="C5 | B4 | A4 | G4 | F4 | E4 | F4 | G4", b="C3 | G2 | A2 | E2 | F2 | C2 | F2 | G2")])
def _(w):
    S = {0: 1, 2: 2, 3: 3, 4: 3, 5: 4, 8: 6, 9: 6, 11: 7}
    for h in spans(w):
        y = h.next
        if not _ok_pair(h, y) or not _tonal(h.key) or h.pos != 1 or y.pos != 1 or 7 in h.tones and h.deg == 2: continue
        a, b = S.get(h.deg), S.get(y.deg)
        if (a, b) not in ((2, 1), (2, 3), (3, 2), (3, 1), (6, 1), (4, 3)) or h.q == 'aug' or in_sequence(h, y): continue
        if (a, b) == (4, 3) and (y.next is None or S.get(y.next.deg) in (6, 4)) or min(h.dur, y.dur) < 1: continue
        yield Hit(y.beat, (), f"{h.name}→{y.name}：{'缺少属功能' if b == 1 else '方向倒着走'}")


@rule("root_position_viio", "原位减三和弦", CC, "应当", "viio、iio 三和弦的低音与五音成减五度，不用原位，用第一转位",
      fix="写 viio/3、iio/3，或加七音", source=AP + " Q7 A.7", exceptions="五度圈模进；viio7、viiø7、iiø7；经过性的短和弦",
      bad=dict(key="C", chords="I | viio | I", s="G4 | F4 | E4", a="E4 | D4 | C4", b="C3 | B2 | C3"), good=[dict(key="C", chords="I | viio/3 | I/3", s="C5 | B4 | C5", a="G4 | F4 | G4", b="C3 | D3 | E3"),
      dict(key="C", chords="I IV | viio iii | vi ii | V7 I", s="E5 F5 | D5 E5 | C5 D5 | B4 C5", b="C3 F3 | B2 E3 | A2 D3 | G2 C3")])
def _(w):
    for h in spans(w):
        if not h.declared and (_four(w, h) is None or any(abs(n.beat - h.beat) > 1e-3 for n in _four(w, h))): continue       # 器乐里走动的线拼出来的减三和弦，多半是省了根音的 V65
        if h.q == 'dim' and h.sure and h.pos == 1 and h.dur >= 1 and not (h.next is not None and in_sequence(h, h.next)) and not (h.prev is not None and in_sequence(h.prev, h)) \
           and not (h.next is not None and same(h, h.next) and (h.next.pos != 1 or 7 in h.next.tones)): yield Hit(h.beat, (), f"{h.name} 是原位减三和弦")


@rule("applied_resolution", "副属没有到目标", CC, "应当", "V(7)/x、viio(7)/x 指向 x：接 x，或 x 的六级（阻碍）、x 的四六、又一个副属",
      fix="后面接它指的那个和弦", source=KP + " 16–17 章", exceptions="重属经终止四六到 V；副属连环；浪漫派延后解决；爵士的三全音代理",
      bad=dict(key="C", chords="I | V7/V | IV | I", s="C5 | C5 | C5 | C5", b="C3 | D3 | F3 | C3"), good=[dict(key="C", chords="I | V7/V | V | I", s="C5 | C5 | B4 | C5", b="C3 | D3 | G2 | C3"), dict(key="C", chords="I | V7/V | I64 | V", s="C5 | C5 | C5 | B4", b="C3 | D3 | G2 | G2")])
def _(w):
    for h in spans(w):
        if not (h.applied and h.declared and h.aim is not None): continue
        y = h.next
        if y is None or _phr(h, y) or not y.sure: continue
        t = h.aim
        if y.root in (t, (t - 4) % 12, (t - 3) % 12) or y.aim is not None or y.kind == 'aug6' or same(h, y) or (y.pos == 5 and y.bass == t) or t in y.pcs and y.pos and y.bass == t: continue
        yield Hit(y.beat, (), f"{h.name} 指向 {pcname(t, h)}，后面却是 {y.name}")


@rule("applied_to_diminished", "离调到减三和弦", CC, "应当", "减三和弦自己不稳定，不能当临时主和弦，所以没有 V/viio、小调没有 V/iio",
      fix="目标换成大三或小三和弦", source=KP + " 16 章", exceptions="五度圈模进",
      bad=dict(key="C", chords="V7/viio | viio | I", s="C#5 | D5 | C5", b="F#3 | B2 | C3"), good=dict(key="C", chords="V7/ii | ii | V", s="C#5 | D5 | B4", b="A2 | D3 | G2"))
def _(w):
    for h in spans(w):
        y = h.next
        if h.applied and h.declared and y is not None and y.root == h.aim and y.q in ('dim', 'hdim7', 'dim7') and y.aim != y.root and not in_sequence(h, y): yield Hit(h.beat, (), f"{h.name} 的目标 {y.name} 是减和弦")


@rule("harmonic_syncopation", "和声跨过小节线不换", CC, "应当", "弱拍换上的新和弦一直延过小节线、低音也没动：强拍上没有事发生，拍子就糊了",
      fix="强拍换和弦或换转位；弱拍不要提前说出下一小节的和弦", source=AP + " Q7 B.2；" + KP, exceptions="乐句开头和弱起；用 s.claim(\"meter_feel\", …) 写明的赫米奥拉；三拍子第二拍的萨拉班德；低音在强拍换了八度或换了音；流行、爵士的抢拍",
      bad=dict(key="C", chords="I - - V | V - - - | I", s="E5 - - D5 | D5 - - - | C5", b="C3 - - G2 | G2 - - - | C3"), good=dict(key="C", chords="I - - - | V - - - | I", s="E5 - - - | D5 - - - | C5", b="C3 - - - | G2 - - - | C3"))
def _(w):
    hem = [(w.song.barb[a], w.song.barb[b]) for _, _, a, b, *_ in claimed(w, 'meter_feel')]       # 声明了赫米奥拉等的地方
    for h in spans(w):
        if not h.declared or h.prev is None or _phr(h.prev, h) or w.strength(h.beat) < 2: continue
        if any(a <= h.beat < b for a, b in hem): continue
        i = w.bar_of(h.beat) + 1
        if i >= len(w.bars) or not h.beat < w.bars[i] - 1e-3 < h.end - .5 or w.bars[i] - h.beat > w.meters[i - 1].bar / 2: continue
        lo = lambda t: lowest(sounding(w, t, t + .01, True))
        a, b = lo(h.beat), lo(w.bars[i])
        if a is not None and b is not None and a.midi == b.midi and not (h.prev is not None and w.meters[i - 1].num == 3 and w.strength(h.beat) == 2 and w.pos(h.beat) <= 1):
            yield Hit(h.beat, (b.line,), f"{h.name} 从弱拍一直延到第 {i + 1} 小节强拍，低音 {nn(b)} 没有动")


@rule("minor_v_cadence", "小调终止用了小属", CC, "必须", "小调正格终止的属和弦要升七级：写 V 或 V7。v、bVII 到 i 没有导音，收不住",
      fix="写 V 或 V7（旋律里是 #7）", source=KP + " 7 章", exceptions="调式（多利亚、弗里几亚…）、民谣、流行、电影；v/3 走 1–b7–b6–5 下行低音；变格终止",
      bad=dict(key="A minor", chords="i | iv | v | i", s="C5 | D5 | B4 | A4", b="A2 | D3 | E3 | A2"), good=dict(key="A minor", chords="i | iv | V | i", s="C5 | D5 | B4 | A4", b="A2 | D3 | E3 | A2"))
def _(w):
    for h in spans(w):
        y = h.next
        if h.declared and y is not None and h.minor and _tonal(h.key) and h.pos == 1 and y.pos == 1 and y.deg == 0 and (h.deg == 7 and h.q in ('min', 'min7') or h.deg == 10 and not h.applied) and tonic(h.key) == tonic(y.key) \
           and boundary(w, y.end, y.end) and not _phr(h, y): yield Hit(h.beat, (), f"句末 {h.name}→{y.name}：没有导音 {pcname((tonic(h.key) + 11) % 12, h)}")


@rule("subtonic_over_dominant", "自然七级撞上属和弦的导音", CR + " film pop", "必须", "小调的 V、V7、viio 里是升七级；此时旋律或低音还用自然七级，两个七级同响，差半音",
      fix="这个音写 #7；真要自然七级就把和弦写成 v 或 bVII", source=KP + " 4 章", exceptions="7#9 和弦；弱位的下行经过音；从前一和弦延过来再下行；英国终止式（有意对斜，请声明）",
      bad=dict(key="A minor", chords="i | V7 | i", s="A4 | G4 | A4", b="A2 | E3 | A2"), good=[dict(key="A minor", chords="i | V7 | i", s="A4 | G#4 | A4", b="A2 | E3 | A2"), dict(key="A minor", chords="i | v | i", s="A4 | G4 | A4", b="A2 | E3 | A2")])
def _(w):
    for h in spans(w):
        T = tonic(h.key); b7 = (T + 10) % 12
        if not h.declared or not h.minor or (T + 11) % 12 not in h.pcs or h.deg not in (7, 11) or b7 in h.pcs or h.kind: continue
        for l in w.mono():
            if l.idiom in ('jazz', 'blues'): continue
            for n in during(l, h.beat, h.end):
                if round(n.midi) % 12 != b7 or min(n.end, h.end) - max(n.beat, h.beat) < (.5 if l.idiom in ('classical', 'counterpoint') else 1): continue
                a, b = n.prev, n.next
                if (b is not None and _step(n, b) < 0 and (n.beat < h.beat - 1e-3 or a is not None and a.midi == n.midi or w.strength(n.beat) >= 2 and n.dur <= 1)) or b is not None and b.midi == n.midi + 1: continue
                yield Hit(max(n.beat, h.beat), (l,), f"{l} 的 {nn(n)} 撞 {h.name} 里的 {pcname((T + 11) % 12, h)}"); break


# ═════ 外音 ═════
def _over_bass(n, t):
    """低音朝一个方向级进经过，上面这个音在经过之前和之后都是同一个音：外音是低音，不是它"""
    lo = min((m for l in n.w.mono() if (m := l.at(t))), key=lambda m: m.midi); p, q = lo.prev, lo.next
    if lo.line is n.line or p is None or q is None or lo.beat - p.end > 1e-3 or q.beat - lo.end > 1e-3 or not _step(p, lo) or _step(p, lo) * _step(lo, q) <= 0: return False
    return all((x := n.line.at(b)) is not None and x.midi == n.midi for b in (lo.beat - 1e-2, q.beat))


@rule("unexplained_tone", "强拍音在任何和弦里都讲不通", CL, "必须", "没写和弦的多声部：落在拍上的一刻，找不到一个三度和弦（或增六和弦）能容下其中两三个音，而其余的音都级进离开；说明至少有一个音写错了",
      fix="把这个音改成别的声部正在构成的和弦里的音，或让它下一步级进走开", source=KP + " 11–12 章；" + AP + " V.B", exceptions="经过、辅助、延留、倚音、先绕一个音再解决、持续音；低音级进经过而上面的音留着不动；弱于一拍的位置不查；器乐声部只查跳进跳出、不短于一拍的；写了和弦的由 nct_unclassified 管",
      bad=[V4("C", None, "E5 D5 G5 -", "G4 G4 G4 -", "C4 E4 C4 -", "C3 C3 E3 -"), V4("C", None, "E5 B5 E5 -", "G4 A4 G4 -", "C4 C4 C4 -", "C3 F3 C3 -")],
      good=[V4("C", None, "E5 F5 D5 C5", "G4 A4 F4 E4", "C4 C4 B3 C4", "C3 F2 G2 C3"), V4("C", None, "C5 C5 B4 C5", "G4 A4 G4 E4", "E4 F4 D4 C4", "C3 F2 G2 C3"), V4("C", None, "E5 - D5 -", "C5 - - B4", "G4 - G4 -", "C3 - G2 -")])
def _(w):
    if w.chords: return
    ls = w.mono(); sung = all(map(_sung, ls))
    if len(ls) < 3 or any((l.poly or l.aux) and not l.drums for l in w.lines) or not sung and any(l.inst is not None for l in ls): return               # 有拆不成声部的和弦轨就看不全
    for t, d, new in w.slices(ls):
        if not new or len(d) < 3 or w.strength(t) > 2: continue
        for n in misfits(w, t)[:1]:
            if not sung and (n.beat < t - .05 or min(m.dur for m in d.values()) < 1 or n.prev is None or n.next is None or min(abs(n.midi - n.prev.midi), abs(n.next.midi - n.midi)) < 3): continue      # 器乐里分解、装饰多，只报实打实跳进跳出的长音
            if _over_bass(n, t): continue
            rest = sorted((m for m in d.values() if m is not n), key=lambda m: m.midi); b = n.next
            yield Hit(t, (n.line,), f"{n.line} 的 {nn(n)} 与同时响的 {'、'.join(nn(m) for m in rest)} 合不成任何三度和弦，之后又{'跳到 ' + nn(b) if b is not None else '停在这里'}，也不是外音")


@rule("suspension_upward", "延留不向下解决", CC, "必须", "前一和弦的音留到拍上，与低音成四度或七度的不协和，之后应级进下行；向上走或跳开都不算解决",
      fix="下一个音改为下行级进（4–3、7–6）", source=KP + " 12 章；" + ALD, exceptions="半音上行的延迟音（7–8，导音到主音）与 9–10；先绕一两个音再下行；持续音；和弦在它离开前已经换成能容下它的",
      bad=V4("C", None, "C5 C5 D5 -", "E4 D4 D4 -", "G3 G3 G3 -", "C3 G2 G2 -"), good=[V4("C", None, "C5 C5 B4 -", "E4 D4 D4 -", "G3 G3 G3 -", "C3 G2 G2 -"), V4("C", None, "B4 B4 C5 -", "D4 E4 E4 -", "G3 G3 G3 -", "G2 C3 C3 -")])
def _(w):
    if w.idiom == 'counterpoint' and not w.chords: return                          # 严格对位另有自己的一套
    ls = parts(w); sung = all(map(_sung, ls))
    if len(ls) < 3 or any((l.poly or l.aux) and not l.drums for l in w.lines) or not w.chords and not sung and any(l.inst is not None for l in ls): return
    for l in ls:
        if l.role == 'bass': continue
        for n in l.notes:
            m = n.next; p = n.prev
            if m is None or m.beat - n.end > 1e-3 or (_step(n, m) < 0 and _dia(n, m)) or m.midi - n.midi in (0, 1): continue
            for t in sorted({x.beat for o in ls if o is not l for x in during(o, n.beat, n.end) if n.beat < x.beat - 1e-6} | ({n.beat} if p is not None and p.midi == n.midi and n.beat - p.end < 1e-3 else set())):
                if w.strength(t) > 2 or not .5 <= n.end - t <= 2 or n.dur >= 3: continue
                ns = [x for o in ls if (x := o.at(t))]; rest = [x for x in ns if x.line is not l]; lo = min(ns, key=lambda x: x.midi)
                if len(rest) < 2 or not sung and len({round(x.midi) % 12 for x in rest}) < 3 or lo is n or round(n.midi - lo.midi) % 12 not in (5, 6, 10, 11) or not any(abs(x.beat - t) < 1e-3 for x in rest): continue
                h = at(w, t) if w.chords else None
                if h is not None and (round(n.midi) % 12 in h.pcs or round(n.midi) % 12 == h.bass) or tertian(ns) or not tertian(rest): continue
                later = [x for x in after(n, h or at(w, t), 2) if x.beat <= n.end + 1.01] if (h or at(w, t)) else []
                if any(_step(n, x) < 0 and _dia(n, x) for x in later) or any(o is not l and any(_step(n, x) < 0 and x.beat <= m.beat + 1e-3 for x in during(o, m.beat, m.end)) for o in ls): continue
                if any(tertian([x for o in ls if (x := o.at(u))]) for u in (x.beat for o in ls if o is not l for x in during(o, t + 1e-3, n.end) if x.beat > t + 1e-3)): continue
                yield Hit(t, (l,), f"{l} 的 {nn(n)} 留到这里与低音 {nn(lo)} 成{'四度' if round(n.midi - lo.midi) % 12 == 5 else '不协和'}，却走到 {nn(m)}，应级进下行"); break


@rule("nct_unclassified", "外音没有名目", CC + " romantic", "必须", "不属于和弦的音必须说得出是哪一种：经过、辅助、延留、延迟、倚音、逸音、先现、双邻音、换音、持续音。跳进来又跳出去的，哪种都不是",
      fix="进或出改成级进，或换成和弦音", source=KP + " 11–12 章；" + AP + " V.B", exceptions="装饰音符；先绕一个和弦音再解决；下一和弦的音提前到；持续音；不足四分之一拍的跑动",
      bad=[dict(key="C", chords="I | V", s="E5 F5 A5 E5 | D5 - - -", b="C3 - - - | G2 - - -"), dict(key="C", chords="V | I", s="B4 - G4 - | F4 - A4 -", b="G2 | C3")],
      good=[GREENS, MOZART, SILENT, dict(key="C", chords="I | V", s="E5 F5 G5 E5 | D5 - - -", b="C3 - - - | G2 - - -"), dict(key="C", chords="I | V | I", s="C5 D5 B4 C5 | A4 G4 - C5 | C5", b="C3 | G2 | C3")])
def _(w):
    for l in parts(w):
        for n in l.notes:
            if n.dur >= .25 and not (h := at(w, n.beat)) is None and h.declared and _bare(n) and nct(n) is None: yield _nohit(n, h)


@rule("held_over_change", "拖过换和弦的外音没有解决", CL, "应当", "一个声部的音拖过了和弦的变换，在新和弦里成了外音，响了半拍以上，离开时却是跳走：既不是延留（级进解决），也没有等到下一个和弦里变成和弦音",
      fix="让它级进解决（最好向下），或在换和弦时就换到新和弦的音上", source=KP + " 12 章；" + ALD, exceptions="低音与三拍以上的持续音；先绕一两个音再级进解决；同一高度由别的声部接过去解决；拨弦、踏板的余音；后面是休止",
      bad=V4("C", "I | V | I", "C5 | B4 | C5", ". . . E4 | - G4 - - | E4", "G3 | D4 | C4", "C3 | G2 | C3"), good=V4("C", "I | V | I", "C5 - - - | - B4 - - | C5", "E4 | D4 | E4", "G3 | G3 | G3", "C3 | G2 | C3"))
def _(w):
    for l in parts(w):
        if l.role == 'bass' or l.inst is not None and not getattr(l.inst, 'sustain', True): continue
        for n in l.notes:
            if n.dur >= 3 or any(m and m[0] in ('pizz', 'let_ring') for m in n.marks): continue
            h = at(w, n.end - 1e-3)
            if h is None or not h.declared or h.beat < n.beat + 1e-3 or w.strength(h.beat) > 2: continue
            g = at(w, h.beat - 1e-3); pc = round(n.midi) % 12; m = n.next
            if g is None or g.pcs == h.pcs or pc in h.pcs or pc == h.bass or n.end - h.beat < .5 - 1e-6 or m is None or m.beat - n.end > .5 or _phr(h, h) or m.midi == n.midi or _step(n, m): continue
            if h.next is not None and n.end >= h.end - 1e-3 and pc in h.next.pcs or any(_step(n, x) for x in after(n, h)[:3]): continue
            if any(o is not l and any(x.beat >= n.end - .26 and x.beat <= n.end + .51 and x.prev is not None and abs(x.midi - n.midi) in (1, 2) and x.prev.midi == n.midi for x in during(o, h.beat, n.end + .6)) for o in parts(w)): continue
            rub = next((x for x in sounding(w, h.beat, n.end) if x.line is not l and x.dia is not None and n.dia is not None and (x.dia - n.dia) % 7 == 0 and round(x.midi - n.midi) % 12), None)
            yield Hit(h.beat, (l,), f"{l} 的 {nn(n)} 拖进 {h.name} 成了外音，又跳到 {nn(m)}，没有级进解决" + (f"；同时还和 {rub.line} 的 {nn(rub)} 成增减八度" if rub else ''))


def _bare(n): return not n.orn and not any(m[0] in ('trill', 'turn_up', 'turn_down', 'mordent_up', 'mordent_down', 'grace', 'gliss', 'bend') for m in n.marks if m)


def _nohit(n, h):
    a, b = n.prev, n.next
    return Hit(n.beat, (n.line,), f"{nn(n)} 不是 {h.name}（{'、'.join(pcname(p, h) for p in h.tones.values())}）的音，{'从 ' + nn(a) + ' ' if a else ''}{'跳进' if a and not _step(a, n) else '进入'}、{'又跳到 ' + nn(b) if b else '停在这里不解决'}")


@rule("nct_strong_leap", "长的外音跳进跳出", "film pop modal chinese", "应当", "落在拍上、不短于一拍的旋律音既不在和弦里，也不是常用的加音（2、4、6、7 度的调内音），前后又都是跳：听起来就是弹错了",
      fix="换成和弦音，或级进解决，或把它写进和弦（add9、6、sus4、maj7）", source="旋律审计 accented-dissonance-unresolved；" + KP, exceptions="调内的 9、11、13、7 度色彩音；蓝调三度七度；先现；五声旋律",
      bad=dict(key="C", idiom="pop", chords="I | V", s="E4 - C#4 - | G4 - - -", b="C3 | G2"), good=dict(key="C", idiom="pop", chords="I | IV | V | I", s="E4 - D4 - | A4 - G4 - | D4 - B3 - | C4 - - -", b="C3 | F2 | G2 | C3"))
def _(w):
    m = w.melody
    if m is None or w.scope and m.idiom not in w.scope: return
    for n in m.notes:
        h = at(w, n.beat)
        if n.dur < 1 or h is None or not h.declared or not w.on_beat(n.beat) or not _bare(n) or nct(n) is not None: continue
        r = (round(n.midi) - h.root) % 12
        if h.key.contains(n.midi) and not (h.third is not None and (round(n.midi) - h.third) % 12 == 1 and (h.third - h.root) % 12 == 4 and n.dur >= 2): continue
        if h.third is not None and (r == 10 and (h.third - h.root) % 12 == 4 or r in (3, 4) and round(n.midi) % 12 != h.third): continue      # 同根的另一种三度由 wrong_third 管
        yield _nohit(n, h)


@rule("melody_off_chords", "强拍上几乎没有和弦音", "classical romantic film pop modal", "应当", "一个段落里旋律落在强拍的音有一半以上不属于当时的和弦，又大多不解决：旋律和和弦是两首曲子",
      fix="按旋律强拍的音重配和弦，或把强拍的音挪到和弦音上", source="旋律审计 strong-chordtone-rate", exceptions="整段一个和弦的持续低音；倚音都解决了；五声旋律配延伸和弦（加音写进和弦就算和弦音）",
      bad=dict(key="C", chords="I | V | I | V", s="D5 F5 A4 F4 | C5 E5 C5 A4 | D5 F4 A4 D5 | C5 E5 A4 C5", b="C3 | G2 | C3 | G2"), good=dict(key="C", chords="I | V | I | V", s="C5 D5 E5 F5 | G5 F5 D5 B4 | E5 D5 C5 E5 | D5 C5 B4 D5", b="C3 | G2 | C3 | G2"))
def _(w):
    m = w.melody
    if m is None or not spans(w) or not spans(w)[0].declared or w.scope and m.idiom not in w.scope: return
    for name, a, b, *_ in (w.sections or [('全曲', 0, w.end)]):
        ns = [n for n in during(m, a, b) if n.beat >= a - 1e-6 and w.strength(n.beat) <= 1]; hs = [at(w, n.beat) for n in ns]
        ns = [(n, h) for n, h in zip(ns, hs) if h is not None]
        if len(ns) < 8 or len({h.root for _, h in ns}) < 2: continue
        c = [nct(n) for n, _ in ns]; off = sum(x != 'chord' for x in c); loose = sum(x in (None, 'escape', 'pedal', 'delayed') for x in c)
        if off > .5 * len(ns) and loose >= .2 * len(ns): yield Hit(ns[0][0].beat, (m,), f"{name}：强拍上 {len(ns)} 个旋律音，{off} 个不在和弦里")


@rule("pedal_point", "持续音的起止", CR, "应当", "低音持续音开始和结束时都要是和弦音，中间才能和上面的和弦冲突；用主音或属音",
      fix="第一个和最后一个和弦选含有这个低音的", source=KP + " 12 章", exceptions="民谣、拉格、氛围的长鸣；结尾主持续音；高声部与内声部持续音",
      bad=dict(key="C", chords="V7/C | ii/C | V7/C | V7", s="B4 | A4 | B4 | B4", b="C3 | C3 | C3 | G2"), good=dict(key="C", chords="I | IV/C | V7/C | I", s="C5 | A4 | B4 | C5", b="C3 | C3 | C3 | C3"))
def _(w):
    hs = [h for h in spans(w) if h.declared]; i = 0
    while i < len(hs):
        j = i
        while j + 1 < len(hs) and hs[j + 1].bass == hs[i].bass and hs[j].next is hs[j + 1]: j += 1
        g = hs[i:j + 1]
        if len(g) >= 3 and len({h.root for h in g}) >= 2 and any(h.pos == 0 for h in g):
            for h, t in ((g[0], '开始'), (g[-1], '结束')):
                if h.pos == 0: yield Hit(h.beat, (), f"持续音 {pcname(h.bass, h)} 在 {h.name} 上{t}，它不是这个和弦的音"); break
        i = j + 1


# ═════ 记号与实际 ═════
@rule("bass_symbol_mismatch", "实际低音与和弦记号不符", CR + " pop film", "必须", "和弦响起时最低的音必须是记号写的低音：写 V 而低音在 B，奏出来的是 V/3",
      fix="低音写 h0（和弦记号里的低音），或把记号改成 X/3、X/5、X/音名", source="Kelley 部写错误表；" + KP + " 3 章",
      exceptions="低音里的倚音或经过音随即走到记号的低音；分解低音稍后给出；持续三个和弦以上的低音；只有一条旋律在响；低音休止时看它的第一个音",
      bad=dict(key="C", chords="I | V", s="C5 | D5", a="E4 | G4", b="C3 | B2"), good=[dict(key="C", chords="I | V/3", s="C5 | D5", a="E4 | G4", b="C3 | B2")])
def _(w):
    bl = [l for l in w.lines if l.role == 'bass' and not l.drums and l.notes]; mel = w.melody; hs = [h for h in spans(w) if h.declared]
    for h in hs:
        if h.dur < .5: continue
        ns = sounding(w, h.beat, h.end); at0 = [n for n in ns if n.beat <= h.beat + 1e-3]
        bs = [n for l in bl for n in during(l, h.beat, h.end)]
        if bs and not any(n.beat <= h.beat + 1e-3 for n in bs):                # 低音先休止：看它进来的第一个音
            f = min(bs, key=lambda n: n.beat); at0 = [n for n in ns if n.beat <= f.beat + 1e-3 < n.end]
        elif bl and not bs or not at0: continue
        lo = lowest(at0)
        if len({n.line for n in at0}) < 2 or (lo.line is mel and not bl): continue
        if round(lo.midi) % 12 == h.bass: continue
        real = min(at0, key=lambda n: n.midi)                                                                            # 标着 bass 的轨不在最下面（大提琴在高处唱、中提琴在托）：以真正最低的为准
        if real.line is not lo.line and round(real.midi) % 12 == h.bass and round(lo.midi) % 12 in h.pcs and real.dur >= min(1, h.dur / 2) - 1e-6: continue
        low = [n for n in ns if n.line is lo.line or n.midi <= lo.midi]
        if any(round(n.midi) % 12 == h.bass and n.midi <= lo.midi + 7 and n.beat < h.beat + max(1.01, min(h.dur / 2 if len({m.beat for m in low if m.beat < h.beat + 2 - 1e-3}) > 1 or lo.dur < 1.01 else 0, w.meter_at(h.beat).bar / 2) + .01) for n in low if n.line.role == lo.line.role): continue    # 倚音、分解低音随即到位
        k = [g for g in hs[max(0, h.i - 3):h.i + 4] if any(n.midi == lo.midi for n in sounding(w, g.beat, g.beat + .01, True) if n.line is lo.line)]
        if len(k) >= 3 and all(x.next is y for x, y in zip(k, k[1:])): continue                                    # 持续音
        if lo.beat < h.beat - 1e-3 and lo.end < h.beat + .51: continue                                                # 前一低音拖过来一点
        pos = next((d for d, p in h.tones.items() if p == round(lo.midi) % 12), None)
        yield Hit(h.beat, (lo.line,), f"和弦写的是 {h.name}（低音 {pcname(h.bass, h)}），实际最低音是 {lo.line} 的 {nn(lo)}" + (f"，奏出来是它的第 {pos} 音在低音" if pos else "，不是和弦音"))


@rule("rn_minor_supertonic", "小调里写了 ii", CR, "应当", "小调的二级三和弦是减三和弦 iio，七和弦是 iiø7；写 ii、ii7 会带出升六级",
      fix="写 iio/3、iiø65；要多利亚色彩就把调写成 dorian", source=KP + " 4 章", exceptions="多利亚；升六级接着上行到升七级（旋律小调）；爵士小调",
      bad=dict(key="A minor", chords="i | ii/3 | V | i", s="C5 | B4 | B4 | A4", b="A2 | D3 | E3 | A2"), good=dict(key="A minor", chords="i | iio/3 | V | i", s="C5 | B4 | B4 | A4", b="A2 | D3 | E3 | A2"))
def _(w):
    for h in spans(w):
        if not (h.declared and h.minor and _tonal(h.key) and h.deg == 2 and h.q in ('min', 'min7')) or h.applied: continue
        s6 = (tonic(h.key) + 9) % 12; y = h.next
        if y is not None and any((n := last_tone(l, h)) is not None and round(n.midi) % 12 == s6 and (f := after(n, y)) and f[0].midi == n.midi + 2 for l in parts(w)): continue
        yield Hit(h.beat, (), f"{h.name} 含升六级 {pcname(s6, h)}；小调的二级是 {pcname(h.root, h)} 减三和弦（iio）")


@rule("rn_major_quality7", "把 I7、IV7 当成自然七和弦", CC, "应当", "I7、IV7 在记号里是属七性质（降七音）；大调的自然七和弦是大七，写 Imaj7、IVmaj7",
      fix="写 Imaj7、IVmaj7；当副属用就写 V7/IV", source=KP + " 15 章", exceptions="I7 后面真的去 IV（等于 V7/IV）；蓝调、爵士、放克",
      bad=dict(key="C", chords="I | IV7 | V | I", s="C5 | Eb5 | D5 | C5", b="C3 | F3 | G3 | C3"), good=dict(key="C", chords="I | IVmaj7 | V | I", s="E5 | E5 | D5 | C5", b="C3 | F3 | G3 | C3"))
def _(w):
    for h in spans(w):
        if h.declared and not h.minor and h.q == 'dom7' and h.deg in (0, 5) and h.name.lstrip('b#')[:1] in 'IV' and '/' not in h.name.replace('/3', '').replace('/5', '').replace('/7', '') and (y := h.next) is not None and y.root != (h.root + 5) % 12:
            yield Hit(h.beat, (), f"{h.name} 带降七音 {pcname(h.seventh, h)}，后面却没有去 {pcname((h.root + 5) % 12)}")


# ═════ 转调 ═════
def _regions(w):
    """[(调, 起拍, 止拍)]：按写的调合并相邻小节"""
    out = []
    for i, k in enumerate(w.keys):
        a, b = w.bars[i], w.bars[i + 1] if i + 1 < len(w.bars) else w.end; g = (tonic(k), k.scale.minorish)
        if out and out[-1][3] == g: out[-1][2] = b
        else: out.append([k, a, b, g])
    return out


def _fits(h, k):
    """和弦 h 在调 k 里是自然音和弦，或公认的变化和弦（N、增六、减七、副属、借用的 iv）"""
    T = tonic(k); pcs = {(T + round(x)) % 12 for x in k.scale.steps} | ({(T + 11) % 12} if k.scale.minorish else set())
    r = (h.root - T) % 12
    return h.pcs <= pcs or bool(h.kind) or h.q == 'dim7' or (h.q == 'dom7' and ((h.root + 5) % 12) in pcs) or (h.q == 'maj' and r in (1, 2, 8, 7)) or (h.q in ('min', 'hdim7') and r in (5, 2))


@rule("modulation_unconfirmed", "转调没有巩固", CR, "应当", "写了换调，新调里却没有一次 V–I（或 viio–I）：听的人只会当成离调",
      fix="补一个新调的终止；只是路过就别换调，用 V7/x", source=KP + " 18 章", exceptions="展开部、连接部、过渡、引子；调式；不足两小节的调按离调看",
      bad=dict(key="C", keys={"A:2-3": "G major"}, chords="I | IV | V | I", s="E5 | E5 | D5 | C5", b="C3 | C3 | D3 | C3"), good=dict(key="C", keys={"A:2-4": "G major"}, chords="I | V7 | I | I", s="E5 | C5 | B4 | B4", b="C3 | D3 | G2 | G2"))
def _(w):
    hs = spans(w)
    if not hs or not hs[0].declared: return
    for k, a, b, g in _regions(w)[1:]:
        if not _tonal(k): continue
        sec = w.section_at(a); nm = (sec[0].lower() if sec else '')
        if any(x in nm for x in ('dev', 'tr', 'intro', 'cad', '展开', '连接', '过渡', '引')): continue
        if not any(h.aim == g[0] and any(y.root == g[0] and y.pos in (1, 3) for y in (h.next, h.next and h.next.next) if y is not None) for h in hs if a - 1e-6 <= h.beat < b - 1e-6 or h.next is not None and a <= h.next.beat < b):
            yield Hit(a, (), f"换到 {k.name} 之后，直到下次换调都没有 {pcname((g[0] + 7) % 12)}（7）→{pcname(g[0])} 的进行")


@rule("modulation_no_pivot", "句中转调没有交代", CL, "应当", "乐句中间换调，前后两个和弦在对方的调里都讲不通：没有共同和弦，也没有新调的属来引",
      fix="插一个两调共有的和弦，或先出新调的 V7；想直接转就转在乐句边界", source=KP + " 18–19 章", exceptions="段落、乐句边界的直接转调；减七、增六的等音转调；模进转调",
      bad=dict(key="C", keys={"A:2": "F# major"}, chords="I | I", s="G5 | F#5", b="C3 | F#3"), good=dict(key="C", keys={"A:3-4": "G major"}, chords="I | vi | V7 | I", s="E5 | E5 | D5 | B4", b="C3 | A2 | D3 | G2"))
def _(w):
    rs = _regions(w)
    for (k0, *_), (k1, a, _, g) in zip(rs, rs[1:]):
        q = at(w, a); p = at(w, a - 1e-3)
        if p is None or q is None or not q.declared or boundary(w, a, a) or not (_tonal(k0) and _tonal(k1)): continue
        if not (_fits(p, k1) or _fits(q, k0) or p.root == q.root or in_sequence(p, q)): yield Hit(a, (), f"{p.name}（{k0.name}）直接到 {q.name}（{k1.name}），两边都不是对方调里的和弦")


@rule("final_chord", "最后的和弦不协和", CC, "必须", "全曲停住的那个和弦只能是协和的大三或小三和弦（可省五音，古风可以是空五度），低音不能是五音",
      fix="最后一刻让每个声部都落在主和弦的音上，低音落根音", source=KP + " 10 章；" + ALD, exceptions="循环曲；最后一个音里先挂留再解决的，看解决之后；低音拨一下先停、上面还延着的，低音照算",
      bad=V4("C", None, "D5 | C5", "G4 | F4", "B3 | G3", "G2 | C3"), good=[V4("C", None, "D5 | C5", "G4 | G4", "B3 | E4", "G2 | C3"), V4("C", None, "D5 | C5", "G4 | E4", "B3 | G3", "G2 . . . | C3 . . .")])
def _(w):
    if w.song is not None and w.song.loop or not w.lines: return
    ls = [l for l in parts(w) if l.notes]; end = max((l.notes[-1].end for l in ls), default=0); ns = [l.notes[-1] for l in ls if l.notes[-1].end > end - .26]
    if len(ns) < 3: return
    t = max(n.beat for n in ns); g = at(w, end - 1e-3); t = min(t, g.beat if g is not None else t)                          # 终和弦从这里起
    early = [n for l in ls if (n := l.notes[-1]) not in ns and n.end > t + 1e-3 and n.beat > t - 1e-3]          # 与终和弦一同起音、先停下来的
    lo = lowest(ns + early); ns += [lo] if lo in early else []; pcs = {(round(n.midi) - round(lo.midi)) % 12 for n in ns}
    if any(pcs <= s for s in ({0, 4, 7}, {0, 3, 7}, {0, 3, 8}, {0, 4, 9})): return                      # 第一转位不够稳，但不刺耳，由 final_dominant_inverted 提醒
    bad = [n for n in ns if n is not lo and (round(n.midi) - round(lo.midi)) % 12 not in (0, 3, 4, 7)]
    yield Hit(max(n.beat for n in ns), tuple(n.line for n in bad or ns), f"停在 {'、'.join(nn(n) for n in sorted(ns, key=lambda n: n.midi))}：" + (f"{'、'.join(nn(n) for n in bad)} 对低音 {nn(lo)} 不是三和弦的音" if bad else "大小三音同时在响"))


@rule("final_dominant_inverted", "结尾的 V–I 用了转位", CL, "应当", "全曲最后一次 V–I 里，属和弦或主和弦是转位（或用 viio 代替 V）：低音没有 5–1，收得不实",
      fix="最后的属用原位：低音 5–1", source=AP + " 终止式；" + KP + " 10 章", exceptions="其后还有原位正格或变格补充；写了 shape、plan 的由 final_weak 管；循环曲",
      bad=dict(key="C", chords="I | IV | V/3 | I", s="E5 | F5 | D5 | C5", a="G4 | A4 | G4 | G4", b="C3 | F3 | B2 | C3"), good=dict(key="C", chords="I | IV | V | I", s="E5 | F5 | D5 | C5", a="G4 | A4 | G4 | G4", b="C3 | F3 | G2 | C3"))
def _(w):
    if w.song is not None and (w.song.loop or any(c[0] in ('shape', 'plan') for c in getattr(w.song, 'claims', ()))): return
    hs = [h for h in spans(w) if h.sure]
    if not hs or hs[-1] is not spans(w)[-1] or hs[-1].deg != 0: return
    c = cadence_at(w, hs[-1].beat)
    if c is not None and c.goal.kind != 'clausula' and c.kind in ('IAC', 'EC') and (c.goal.pos != 1 or c.pre.root != (c.tonic + 7) % 12 or c.pre.pos != 1): yield Hit(c.beat, (), f"全曲收在 {c.pre.name}→{c.goal.name}，低音是 {pcname(c.pre.bass, c.pre)}–{pcname(c.goal.bass, c.goal)}，不是 5–1")


@rule("minor_67_direction", "小调六七级走反", CC, "应当", "小调里升六级是为了上到升七级，还原的六级往下走到五级；升六级半音退回还原六级后又跳开，或直接跳走，两头都落空",
      fix="上行用 #6 #7 1，下行用 b7 b6 5；半音下行就一路走到 5", source=KP + " 4 章；" + ALD, exceptions="#6–b6–5 半音下行；#6 落到 5 或作辅助音；同一和弦里分解；多利亚",
      bad=V4("A minor", "i | IV/3 | iv/3 | i", "C5 | A4 | A4 | A4", "E4 | D4 | D4 | E4", "A3 | A3 | D4 | C4", "A2 | F#3 | F3 | A2"), good=V4("A minor", "i | IV/3 | iv/3 | V", "C5 | A4 | A4 | G#4", "E4 | D4 | D4 | E4", "A3 | A3 | D4 | B3", "A2 | F#3 | F3 | E3"))
def _(w):
    for l in parts(w):
        for n in l.notes:
            h = at(w, n.beat); m = n.next
            if h is None or not h.declared or h.applied or not h.minor or not _tonal(h.key) or m is None or m.beat - n.end > 1e-3 or round(n.midi) % 12 != (tonic(h.key) + 9) % 12 or round(n.midi) % 12 not in h.pcs or n.dur < 1: continue
            y = at(w, m.beat)
            if y is None or y is h or tonic(y.key) != tonic(h.key) or not y.minor or _phr(h, y) or y.applied: continue
            k = m.next; d = m.midi - n.midi
            if d == -1 and k is not None and k.midi != m.midi and not _step(m, k) and at(w, k.beat) is not y and not boundary(w, k.beat, k.beat): yield Hit(m.beat, (l,), f"{l} {nn(n)}→{nn(m)}→{nn(k)}：六级降回本位后要下到 {pcname(tonic(h.key) + 7, h)}")
            elif abs(d) > 2 and not any(abs(x.midi - n.midi) <= 2 and x.midi != n.midi for x in after(n, y)[:3]): yield Hit(m.beat, (l,), f"{l} 的升六级 {nn(n)} 跳到 {nn(m)}，没有上到 {pcname(tonic(h.key) + 11, h)}")


# ═════ 主张 ═════
ALIAS = dict(authentic='PAC', half='HC', deceptive='DC', plagal='PC', phrygian='PHC', evaded='EC', 完满='PAC', 不完满='IAC', 半='HC', 阻碍='DC', 变格='PC', 弗里几亚='PHC', 回避='EC')


@claim("cadence", "这里停在哪种终止：PAC 完满、IAC 不完满、HC 半（古典要不带七音的原位 V；浪漫派、爵士、流行停在 V7、V7sus4 也算）、PHC 弗里几亚半、DC 阻碍、PC 变格、EC 回避", type=(REQ, tuple(NAMES) + tuple(ALIAS), "终止种类"), key=(None, None, "按哪个调算，不写就用当处的调"), line=(None, None, "以哪条线的落音为准；不写就看当时最高的旋律声部（对唱时主唱在下面，就写明）"),
       bad=[dict(key="C", chords="I | V7 | I", s="E5 | D5 | E5", b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC")]), dict(key="C", idiom="counterpoint", s="E5 | D5 | E5", a="G4 | G4 | G4", t="C4 | B3 | C4", b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC")]),
            dict(key="D minor", idiom="film", chords="i | V | i", ob="F5 | C#5 | - - - -", a=("D4 | E4 | D4", dict(role="lead")), b="D3 | A2 | D3", claims=[("cadence", "A:3", "PAC")])], good=[dict(key="C", chords="I | V7 | I", s="E5 | D5 | C5", b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC")]),
       dict(key="C", chords="I | V7 | I", s="E5 | D5 | [E5 D5] C5 - -", b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC")]), dict(key="C", chords="I | V7 | I", s="E5 | D5 | E5 - C5 -", b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC")]),
       dict(key="F", idiom="jazz", chords="Imaj7 | ii7 | V7", s="A4 | G4 | G4", b="F2 | G2 | C3", claims=[("cadence", "A:3", "HC")]), dict(key="F", idiom="pop", chords="I | IV | V7sus4", s="A4 | Bb4 | G4", b="F2 | Bb2 | C3", claims=[("cadence", "A:3", "HC")]),
       dict(key="C minor", chords="i | iv/3 | V", s="C5 | C5 | B4", b="C3 | Ab2 | G2", claims=[("cadence", "A:3", "PHC")]),
       dict(key="C", idiom="counterpoint", s="E5 | D5 | C5", a="G4 | G4 | G4", t="C4 | B3 | E4", b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC")]), dict(key="C", idiom="modal", s="E5 | D5 | C5", b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC")]),
       dict(key="C", idiom="classical", s="E5 | D5 B4 | C5", b="C3 | G2 - | C3", claims=[("cadence", "A:3", "PAC")]), dict(key="C", idiom="counterpoint", s="E5 | F5 | D5", a="G4 | A4 | B4", b="C3 | F3 | G3", claims=[("cadence", "A:3", "HC")]),
       dict(key="C", chords="I | V7 | I", s="E5 | D5 | E5", a=("C4 | B3 | C4", dict(role="voice")), b="C3 | G2 | C3", claims=[("cadence", "A:3", "PAC", dict(line="a"))])], ear="停住")
def _(w, a, b, p):
    from ..theory import Key
    want = ALIAS.get(p['type'], p['type']); cs = cadences(w, a, b, Key.parse(p['key']) if p['key'] else None, p['line'])
    if want == 'HC': cs = [c for c in cs if c.kind not in ('HC', 'PHC')] + [c for c in cs if c.kind in ('HC', 'PHC')] if cs and cs[-1].kind in ('HC', 'PHC') else cs
    if not cs: yield Hit(b - 1e-3, (), f"这里没有终止：最后两个和弦是 {'→'.join(h.name for h in heard(w) if h.beat < b - 1e-6 and h.kind != 'none')[-40:] or '（没写和弦，按响着的音也归不出和弦）'}"); return
    last = [c for c in cs if c.beat >= w.bars[w.bar_of(b - 1e-3)] - 1e-6]
    c = next((c for c in reversed(last) if c.kind == want), cs[-1]) if want in ('PAC', 'IAC', 'PC') else cs[-1]      # 到达之后同一小节里再接引子不算
    if c.kind != want and not (want == 'HC' and c.kind == 'PHC'): yield Hit(c.beat, (), f"声称{NAMES[want]}，实际 {c.pre.name}→{c.goal.name} 是{c.name}" + (f"：{c.why}" if c.why else ''))
    elif want == 'HC' and not c.strict: yield Hit(c.beat, (), f"{c.goal.name}：{c.why}")


HOW = ('pivot', 'direct', 'chromatic', 'enharmonic', 'common', 'any')


@claim("modulation", "这一段转到了 to 调，并用 V–I 巩固", to=(REQ, None, "新调，如 G major"), by=('any', HOW, "手法：pivot 共同和弦、direct 直接、chromatic 半音进行、enharmonic 等音、common 共同音、any 不限"),
       bad=dict(key="C", keys={"A:2-3": "G major"}, chords="I | IV | V | I", s="E5 | E5 | D5 | C5", b="C3 | C3 | D3 | C3", claims=[("modulation", "A", "G major")]),
       good=dict(key="C", keys={"A:3-4": "G major"}, chords="I | vi | V7 | I", s="E5 | E5 | D5 | B4", b="C3 | A2 | D3 | G2", claims=[("modulation", "A", "G major", "pivot")]))
def _(w, a, b, p):
    from ..theory import Key
    k = Key.parse(p['to']); g = (tonic(k), k.scale.minorish); rs = _regions(w)
    i = next((i for i, r in enumerate(rs) if r[3] == g and r[2] > a + 1e-6 and r[1] < b - 1e-6), None)
    if i is None: yield Hit(a, (), f"这里没有换到 {k.name}（用 s.key 写）"); return
    lo, hi = max(a, rs[i][1]), min(b, rs[i][2])
    if not any(c.kind in ('PAC', 'IAC') for c in cadences(w, lo, hi, k)): yield Hit(hi - 1e-3, (), f"{k.name} 里没有正格终止来巩固")
    if i == 0 or p['by'] == 'any': return
    k0 = rs[i - 1][0]; q, z = at(w, rs[i][1]), at(w, rs[i][1] - 1e-3)
    if q is None or z is None: return
    diat = lambda h, key: h.pcs <= {(tonic(key) + round(x)) % 12 for x in key.scale.steps} | ({(tonic(key) + 11) % 12} if key.scale.minorish else set())
    near = [h for h in (z.prev, z, q) if h is not None]; by = p['by']
    if by == 'pivot' and not any(diat(h, k0) and diat(h, k) for h in near): yield Hit(q.beat, (), f"换调前后（{'、'.join(h.name for h in near)}）没有 {k0.name} 与 {k.name} 共有的自然和弦")
    if by == 'direct' and not boundary(w, q.beat, q.beat): yield Hit(q.beat, (), "直接转调要转在乐句或段落的边界")
    if by == 'enharmonic' and not any(h.kind == 'aug6' or h.q in ('dim7', 'dom7', 'aug') for h in near): yield Hit(q.beat, (), "等音转调要有减七、增六/属七或增三和弦作枢纽")
    if by == 'chromatic' and not any((n := last_tone(l, z)) and (f := l.at(q.beat)) and abs(f.midi - n.midi) == 1 for l in parts(w)): yield Hit(q.beat, (), "没有声部走半音")
    if by == 'common' and not any((n := l.at(z.beat)) and (f := l.at(q.beat)) and f.midi == n.midi for l in parts(w)): yield Hit(q.beat, (), "没有声部保持共同音")
