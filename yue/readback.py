"""读谱：把 MusicXML 照读谱人的理解读回来，好和源码、演奏逐音对账。只看谱面印出来的东西，不看源码。

    r = read("x.musicxml")
    r.notes        [On]  每个起音（和弦的每个音各一项；延音线并成一个音），按拍位排
    r.tempo(拍)     此刻读谱人心里的速度（每分钟四分音符数）：数字、rit. accel. a tempo 与到达的速度都算进去
    r.sound(拍)     文件里给播放软件的速度（<sound tempo>）
    r.marks        [Mark] 谱上的速度记号；r.dyns 力度与渐变线；r.texts 文字；r.cells 每个声部逐小节的音、休止、空隙
    r.bars         [(起拍, 长)]；拍位与 Song 的绝对拍位一致（弱起小节补回砍掉的拍数）
    python -m yue.readback x.musicxml [分部名]     打印读到的东西

读法的约定（和导出写法一一对应，谱面有歧义时按这里算）：
- 力度：一行谱管整行；大谱表上，写在两行之间（第一行谱的下方）管两只手，写在第一行上方只管上面一行，写在别的行只管那一行；带声部号的只管那个声部的那条线，那条线换了声部、换了行仍归它管。后来的管两只手的记号盖过先前各管各的。
- 渐变线从当时的力度走到线后紧跟着的力度；后面没有写，是不到一档的起伏，算半档。没有起点力度的线，音上记 dyn=None。
- 状态文字（pizz. con sord. sul pont. non vib. una corda l.v. sempre 止音……）一直有效，到写明取消为止；其他文字只管它底下那一个音。
"""
import re
import sys
import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction as F
from pathlib import Path

from .meter import Meter

DYN = dict(pppp=.10, ppp=.16, pp=.26, p=.38, mp=.50, mf=.62, f=.75, ff=.87, fff=.96, ffff=1.0)
_ORDER = list(DYN)
_LET = "CDEFGAB"
_STEP = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
_UNIT = {"breve": 8, "whole": 4, "half": 2, "quarter": 1, "eighth": .5, "16th": .25, "32nd": .125}

# 状态文字 → [(哪一类, 值)]；值为 None 是取消。一类里后写的顶替先写的
STATES = {"pizz.": [("奏", "pizz.")], "arco": [("奏", None)], "col legno": [("奏", "col legno")], "slap": [("奏", "slap")], "pop": [("奏", "pop")], "P.M.": [("奏", "P.M.")], "slap tongue": [("奏", "slap tongue")],
          "sul pont.": [("位", "sul pont.")], "sul tasto": [("位", "sul tasto")], "p.d.l.t.": [("位", "p.d.l.t.")], "pos. ord.": [("位", None)], "ord.": [("奏", None), ("色", None)],
          "con sord.": [("弱音器", "con sord.")], "senza sord.": [("弱音器", None)], "muted": [("弱音器", "muted")], "open": [("弱音器", None)],
          **{w: [("弱音器", w)] for w in ("straight mute", "cup mute", "harmon mute", "plunger mute", "bucket mute", "+ (stopped)")},
          "non vib.": [("揉", "non vib.")], "vib.": [("揉", None)], "vib. ord.": [("揉", None)], "sempre non vib.": [("揉", "non vib.")], "molto vib.": [("揉", "molto vib.")], "non vib., poi vib.": [("揉", None)],
          "una corda": [("踏", "una corda")], "tre corde": [("踏", None)], "l.v. sempre": [("留", "l.v.")], "non l.v.": [("留", None)], "止音": [("留", None)],
          "airy": [("色", "airy")], "falsetto": [("色", "falsetto")], "growl": [("色", "growl")], "flz.": [("色", "flz.")], "hard mallets": [("槌", "hard mallets")], "soft mallets": [("槌", "soft mallets")], "ord. mallets": [("槌", None)]}
# 胡琴一类写中文
STATES.update({"轻弓": STATES["sul tasto"], "近码": STATES["sul pont."], "常弓": STATES["pos. ord."], "不揉": STATES["non vib."], "仍不揉": STATES["non vib."], "揉弦": STATES["vib."], "常揉": STATES["vib."], "大揉": STATES["molto vib."], "先直后揉": STATES["non vib., poi vib."], "拨弦": STATES["pizz."],
               "用弓": STATES["arco"], "加弱音器": STATES["con sord."], "去弱音器": STATES["senza sord."], "弓杆击弦": STATES["col legno"], "余音延续": STATES["l.v. sempre"]})
_RAMP = {"accel.": 1, "stringendo": 1, "渐快": 1, "rit.": -1, "rall.": -1, "渐慢": -1}
_BACK = {"a tempo", "原速", "tempo primo"}


@dataclass
class On:
    part: str
    track: "str|None"        # 源轨名；文件里没带就是 None
    beat: float
    beats: float             # 连音线并完的总时值
    midi: "float|None"       # 实际音高（移调乐器已还原；四分之一音写成 .5）；打击乐为 None
    name: str                # 谱上写的音名；打击乐为鼓件名
    dyn: "float|None"        # 此刻谱上生效的力度，渐变线中间按位置插值；谱上还没写过力度就是 None
    mark: "str|None"         # 最近一个力度字样
    arts: tuple              # 音头音尾的记号：staccato accent …，加 slide-start slide-stop arpeggiate fermata
    states: tuple            # 生效的状态文字
    words: tuple             # 只管这个音的文字
    slur: bool               # 在连线里、不是连线的头一个音
    slurs: tuple             # ("start", 号) ("stop", 号)
    voice: int               # 行内的声部号 1..4
    staff: int
    hand: "str|None"         # 大谱表：右 左 脚
    chord: int               # 这一下和弦里共几个音
    bar: int                 # 第几小节（0 起）
    pos: "tuple|None" = None     # 打击乐：(音级, 八度, 符头)
    faces: tuple = ()            # 写成几个音符，各多长
    dotted_tie: bool = False     # 断奏点写在延音线的音上：自相矛盾
    grace: tuple = ()
    lyric: "str|None" = None


@dataclass
class Mark:
    beat: float
    text: str
    bpm: "float|None"        # 印的数字，折成每分钟四分音符
    ramp: int = 0            # 1 渐快，-1 渐慢
    back: bool = False       # a tempo


@dataclass
class Dyn:
    beat: float
    kind: str                # dyn cresc dim stop
    name: "str|None"
    scope: tuple             # () 全部，(行,)，(行, 声部)
    no: str = "1"
    start: "str|None" = "?"  # 渐变线开始时谱上的力度
    who: tuple = ()          # 只写给一行、一个声部的：当时在那里的几条线，换了行、换了声部仍归它管
    there: tuple = ()        # 当时在场的全部线


@dataclass
class Score:
    title: str = ""
    parts: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    bars: list = field(default_factory=list)
    marks: list = field(default_factory=list)
    dyns: dict = field(default_factory=dict)     # 分部 → [Dyn]
    texts: list = field(default_factory=list)    # [(分部, 拍, 行, 字)]
    cells: dict = field(default_factory=dict)    # (分部, 行, 声部, 小节) → [(拍, 长, '音'|'休'|'空')]
    sounds: list = field(default_factory=list)
    pedals: list = field(default_factory=list)   # [(分部, 拍, 'start'|'stop')]
    holds: list = field(default_factory=list)
    spikes: list = field(default_factory=list)   # [(分部, sfz 一类只管一个音的力度字)]
    free: list = field(default_factory=list)     # 散板：拍号没印出来的几段 [(起, 止)]
    beats: list = field(default_factory=list)    # 逐小节：各拍起点（小节头 = 0），照拍号的分组

    def tempo(self, beat):
        """数字管到下一个记号；渐快渐慢走到自己写明的到达速度，没写就走到紧接着的数字；都没有就按变两成算。散板没有数字可照，用文件里给播放软件的"""
        if self.sounds and any(a - 1e-6 <= beat < z - 1e-6 for a, z in self.free):
            return self.sound(beat)
        return _curve(self._line(), beat)

    def sound(self, beat):
        return _curve([(b, q, q) for b, q in self.sounds], beat) if self.sounds else None

    def _line(self):
        if getattr(self, "_l", None) is not None:
            return self._l
        out, cur, main, open_ = [], 120.0, None, None       # [(拍, 此刻速度, 到下一项时的速度)]
        ms = sorted([*self.marks, *(Mark(a, "", None) for a, _ in self.free if a > 0)], key=lambda m: m.beat)      # 渐变到散板开头为止
        for m in ms:
            if open_ is not None:
                b0, q0, ramp, goal = open_
                goal = goal or (m.bpm if m.bpm and not m.ramp and not m.back and (m.bpm > q0) == (ramp > 0) else q0 * (1.2 if ramp > 0 else 1 / 1.2))
                out.append((b0, q0, goal))
                cur, open_ = goal, None
            if m.back:
                cur = m.bpm or main or cur
            elif m.bpm and not m.ramp:
                cur = m.bpm
            if m.ramp:
                open_ = (m.beat, cur, m.ramp, m.bpm)
            else:
                main = cur
                out.append((m.beat, cur, cur))
        if open_ is not None:
            b0, q0, ramp, goal = open_
            out += [(b0, q0, goal or q0 * (1.2 if ramp > 0 else 1 / 1.2)), (sum(self.bars[-1]), goal or q0, goal or q0)]
        self._l = out
        return out

    def notes_in(self, part, a, z):
        """某分部 [a, z) 里起音的音"""
        if getattr(self, "_i", None) is None:
            self._i = {p: sorted((n for n in self.notes if n.part == p), key=lambda n: n.beat) for p in self.parts}
            self._b = {p: [n.beat for n in ns] for p, ns in self._i.items()}
        return self._i[part][bisect_right(self._b[part], a - 1e-6):bisect_right(self._b[part], z - 1e-6)]

    def level(self, beat, part=None, staff=1, voice=1, track=None):
        """某处谱上生效的力度 → (数值|None, 最近的字样|None)"""
        return _level(self.dyns.get(part or self.parts[0], ()), beat, staff, voice, track)


def _curve(line, beat):
    if not line:
        return 120.0
    i = max(0, bisect_right([q[0] for q in line], beat + 1e-6) - 1)
    b, u, v = line[i]
    if u == v or i + 1 >= len(line):
        return float(u)
    z = line[i + 1][0]
    return float(u + (v - u) * min(max((beat - b) / max(z - b, 1e-9), 0), 1))


def _applies(d, staff, voice, track):
    if not d.scope or track is not None and track in d.who:
        return True
    return (track is None or track not in d.there) and d.scope[0] == staff and (len(d.scope) < 2 or d.scope[1] == voice)


def _level(ds, beat, staff, voice, track=None):
    cur, name, wedge, after = None, None, None, None          # wedge = [起拍, 起值, 方向, 号]；after = 线刚停、还没等到新力度
    mine = [d for d in ds if _applies(d, staff, voice, track)]
    for i, d in enumerate(mine):
        if d.beat > beat + 1e-6:
            break
        if d.kind == "dyn":
            cur, name, wedge = DYN[d.name], d.name, None
        elif d.kind in ("cresc", "dim"):
            z = next((e for e in mine[i + 1:] if e.kind == "stop" and e.no == d.no or e.kind == "dyn" and e.beat > d.beat + 1e-6), None)
            stop = z.beat if z else beat
            told = [e for e in mine[i + 1:] if e.kind == "dyn" and stop - 1e-6 <= e.beat <= stop + 1.01]
            goal = next((DYN[e.name] for e in reversed(told) if e.beat < told[0].beat + 1e-6), None)      # 同一刻写了几个，听管得最细的
            if cur is None:
                continue
            if goal is None or (goal - cur) * (1 if d.kind == "cresc" else -1) <= 0:
                k = min(_ORDER, key=lambda n: abs(DYN[n] - cur))
                goal = (cur + DYN[_ORDER[min(max(_ORDER.index(k) + (1 if d.kind == "cresc" else -1), 0), len(_ORDER) - 1)]]) / 2
            cut = next((e.beat for e in mine[i + 1:] if e.kind in ("cresc", "dim")), beat)      # 又起了一条线，就从那里走新的；同一刻起两条的，听管得最细的
            x = min(max((min(beat, cut) - d.beat) / max(stop - d.beat, 1e-9), 0), 1)
            cur = cur + (goal - cur) * x
    return cur, name


def _txt(e, tag, default=None):
    x = e.find(tag)
    return x.text.strip() if x is not None and x.text else default


def _root(path):
    path = Path(path)
    if path.suffix.lower() == ".mxl":
        import zipfile
        with zipfile.ZipFile(path) as z:
            box = ET.fromstring(z.read("META-INF/container.xml"))
            return ET.fromstring(z.read(next(e.get("full-path") for e in box.iter() if e.tag.endswith("rootfile"))))
    return ET.parse(path).getroot()


def read(path):
    root = _root(path)
    if root.tag != "score-partwise":
        raise ValueError(f"只读 score-partwise，收到 <{root.tag}>")
    r = Score(title=root.findtext("work/work-title") or "")
    info = {p.get("id"): p for p in root.iter("score-part")}
    lanes = {f.get("name"): (f.text or "").split("|") for f in root.iter("miscellaneous-field") if (f.get("name") or "").startswith("source-")}
    for pi, part in enumerate(root.findall("part")):
        _part(r, part, info[part.get("id")], lanes.get(f"source-{part.get('id')}"), pi == 0)
    r.notes.sort(key=lambda n: (n.beat, r.parts.index(n.part), n.staff, n.voice, n.midi or 0))
    return r


def _part(r, part, sp, lanes, first):
    name = _txt(sp, "part-name") or part.get("id")
    while name in r.parts:
        name += "′"
    r.parts.append(name)
    drum = {i.get("id"): _txt(i, "instrument-name") for i in sp.iter("score-instrument")}
    div, tr, nst, start, full, beats = F(1), (0, 0), 1, F(0), None, (0,)
    items, dyns, words, cells = [], [], [], r.cells
    for bi, me in enumerate(part.findall("measure")):
        cur = top = prev = F(0)
        ends, here, i0 = {}, [], len(items)
        for el in me:
            if el.tag == "attributes":
                div = F(_txt(el, "divisions")) if el.find("divisions") is not None else div
                nst = int(_txt(el, "staves", nst))
                if (t := el.find("time")) is not None and t.find("beats") is not None:
                    if first:                             # 散板从不印拍号处起，到下一个印出来的拍号止
                        r.free += [[float(start), 1e9]] if t.get("print-object") == "no" else []
                        if r.free and t.get("print-object") != "no":
                            r.free[-1][1] = min(r.free[-1][1], float(start))
                    full = F(sum(map(int, _txt(t, "beats").split("+"))) * 4, int(_txt(t, "beat-type")))
                    try:
                        beats = Meter.parse(f"{_txt(t, 'beats')}/{_txt(t, 'beat-type')}").beats
                    except ValueError:                    # 别处来的谱：没写明分组的 7/8
                        beats = tuple(range(int(full) + 1))
                for t in el.findall("transpose"):
                    o = int(float(_txt(t, "octave-change", 0)))
                    tr = (int(float(_txt(t, "diatonic", 0))) + 7 * o, int(float(_txt(t, "chromatic", 0))) + 12 * o)
                continue
            d = F(_txt(el, "duration", "0")) / div
            if el.tag in ("backup", "forward"):
                cur += d if el.tag == "forward" else -d
            elif el.tag == "direction":
                here.append((cur + F(_txt(el, "offset", "0")) / div, el))
            elif el.tag == "sound" and el.get("tempo"):
                here.append((cur, el))
            elif el.tag == "note":
                at = prev if el.find("chord") is not None else cur
                items.append((bi, at, d, el))
                if el.find("chord") is None and el.find("grace") is None:
                    vs = int(_txt(el, "voice", "1"))
                    st = int(_txt(el, "staff", "1"))
                    row = cells.setdefault((name, st, (vs - 1) % 4 + 1, bi), [])
                    if ends.get(vs, F(0)) < cur:
                        row.append([ends.get(vs, F(0)), cur - ends.get(vs, F(0)), "空"])
                    row.append([cur, d, "休" if el.find("rest") is not None else "音"])
                    prev, cur = cur, cur + d
                    ends[vs] = cur
            top = max(top, cur)
        if bi == 0 and me.get("implicit") == "yes" and full and top < full:      # 弱起小节：拍位照完整小节算
            start = full - top
            r.bars += [(0.0, float(full))] if first else []
        elif first:
            r.bars.append((float(start), float(top)))
        if first:
            r.beats.append(beats)
        for (p, st, v, b), row in cells.items():
            if p == name and b == bi:
                if row and (z := row[-1][0] + row[-1][1]) < top:
                    row.append([z, top - z, "空"])
                row[:] = [(float(start + a), float(d), k) for a, d, k in row]
        for at, el in here:
            _direct(r, name, float(start + at), el, first, nst, dyns, words)
        items[i0:] = [(bi, start + a, d, el) for _, a, d, el in items[i0:]]
        start += top
    dyns.sort(key=lambda d: (round(d.beat, 5), {"stop": 0, "dyn": 1}.get(d.kind, 2), len(d.scope)))
    if lanes and any(d.scope for d in dyns):              # 写给一个声部的力度跟着那条线走：先看当时那里是哪几条线
        heads = []
        for bi, at, d, el in items:
            if el.find("rest") is None and el.find("grace") is None and (m := re.fullmatch(r"P\d+\.t(\d+)\.\d+", el.get("id") or "")) and int(m[1]) < len(lanes):
                heads.append((float(at), float(at + d), int(_txt(el, "staff", "1")), (int(_txt(el, "voice", "1")) - 1) % 4 + 1, lanes[int(m[1])]))
        heads.sort()
        edges = [a + n for a, n in r.bars]
        for d in dyns:
            if d.scope:
                far = max(next((z for z in edges if z > d.beat + 1e-6), d.beat), d.beat + 1)
                seat = {}
                for a, z, st, v, t in heads:              # 正响着的看它，歇着的看下一个音
                    if a > far - 1e-6:
                        break
                    if z > d.beat + 1e-3 and (t not in seat or a <= d.beat + 1e-6):
                        seat[t] = st, v
                d.there, d.who = tuple(seat), tuple(t for t, q in seat.items() if q[:len(d.scope)] == d.scope)
    for i, d in enumerate(dyns):
        if d.kind in ("cresc", "dim"):
            s = d.scope
            d.start = _level([e for e in dyns[:i] if e.beat <= d.beat + 1e-6], d.beat, *(s + (1, 1)[len(s):]), next(iter(d.who), None))[1]
    r.dyns[name] = dyns
    _notes(r, name, items, drum, tr, nst, lanes, dyns, sorted(words, key=lambda w: w[0]))


def _direct(r, name, b, el, first, nst, dyns, words):
    if el.tag == "sound":
        if first or not r.sounds:
            r.sounds.append((b, float(el.get("tempo"))))
        return
    if (s := el.find("sound")) is not None and s.get("tempo"):
        r.sounds.append((b, float(s.get("tempo"))))
    st, v = int(_txt(el, "staff", "1")), _txt(el, "voice")
    scope = (st, (int(v) - 1) % 4 + 1) if v else () if nst == 1 or st == 1 and el.get("placement") != "above" else (st,)
    said, num = [], None
    for x in (x for t in el.findall("direction-type") for x in t):
        if x.tag == "dynamics" and len(x) and x[0].tag in DYN:
            dyns.append(Dyn(b, "dyn", x[0].tag, scope))
        elif x.tag == "dynamics" and len(x):
            words.append((b, st, x[0].tag))
            r.spikes.append((name, x[0].tag))
        elif x.tag == "wedge":
            k = {"crescendo": "cresc", "diminuendo": "dim", "stop": "stop"}.get(x.get("type"))
            if k:
                dyns.append(Dyn(b, k, None, scope, x.get("number") or "1"))
        elif x.tag == "pedal":
            r.pedals.append((name, b, x.get("type")))
        elif x.tag == "words" and x.text:
            said.append(x.text.strip())
        elif x.tag == "metronome" and x.find("per-minute") is not None and (n := re.search(r"[\d.]+", _txt(x, "per-minute", ""))):
            num = float(n[0]) * _UNIT.get(_txt(x, "beat-unit"), 1) * (1.5 if x.find("beat-unit-dot") is not None else 1)
    text = "  ".join(said)
    keys = {re.sub(r"^(poco a poco|un poco|poco|molto)\s+", "", w.strip("（）()→ ")) for t in said for w in re.split(r"\s{2,}", t)}
    ramp = next((_RAMP[k] for k in (re.sub(r"\s*→.*", "", k) for k in keys) if k in _RAMP), 0)
    if num:
        r.unit = _UNIT.get(_txt(el, "direction-type/metronome/beat-unit"), 1) * (1.5 if el.find("direction-type/metronome/beat-unit-dot") is not None else 1)
    elif ramp and (n := re.search(r"→\s*([\d.]+)", text)):      # rit. → 54：单位同前一个数字
        num = float(n[1]) * getattr(r, "unit", 1)
    back = bool(keys & _BACK)
    if num or ramp or back:
        r.marks.append(Mark(b, text, num, ramp, back))
    elif text:
        r.texts.append((name, b, st, text))
        words.append((b, st, text))


def _states_of(text):
    """一处文字 → ([(类, 值)], 剩下的字)"""
    got, rest = [], []
    if text in STATES:
        return STATES[text], []
    for w in re.split(r"[,，]\s*", text):
        w = w.strip()
        if w in STATES:
            got += STATES[w]
        elif w and w != "虚":
            rest.append(w)
    return got, rest


def _notes(r, name, items, drum, tr, nst, lanes, dyns, words):
    axis, state_at, loose = {}, [], {}
    for b, st, text in words:
        got, rest = _states_of(text)
        if got:
            axis = {**axis, **dict(got)}
            state_at.append((b, axis))
        for w in rest:
            loose.setdefault(round(b, 4), []).append(w)
    held, grace = {}, {}                                # 没收尾的延音线；攒着的装饰音
    out, last = [], {}
    for bi, at, d, el in items:
        if el.find("rest") is not None:
            if el.find("notations/fermata") is not None:
                r.holds.append(float(at))
            continue
        st, vs = int(_txt(el, "staff", "1")), int(_txt(el, "voice", "1"))
        v = (vs - 1) % 4 + 1
        pt, un = el.find("pitch"), el.find("unpitched")
        pos = midi = None
        if pt is not None:
            s, a, o = _txt(pt, "step"), float(_txt(pt, "alter", "0")), int(_txt(pt, "octave"))
            midi = 12 * (o + 1) + _STEP[s] + a + tr[1]
            nm = s + {0: "", 1: "#", -1: "b", 2: "##", -2: "bb", .5: "+", -.5: "-", 1.5: "#+", -1.5: "b-"}.get(a, f"({a:g})") + str(o)
        else:
            pos = (_txt(un, "display-step"), int(_txt(un, "display-octave")), _txt(el, "notehead", "normal"))
            nm = drum.get(i.get("id")) if (i := el.find("instrument")) is not None else f"{pos[0]}{pos[1]}"
        if el.find("grace") is not None:
            grace.setdefault((st, v), []).append(nm)
            continue
        ties = {t.get("type") for t in el.findall("tie")}
        arts, sl, ferm = [], [], False
        for no in el.findall("notations"):
            for x in no:
                if x.tag in ("articulations", "ornaments", "technical"):
                    arts += [(f"{y.tag}:{y.text.strip()}" if y.tag in ("tremolo", "string") and y.text else f"{y.get('placement', 'above')}-{y.text}" if y.tag == "accidental-mark" else y.tag) for y in x]
                elif x.tag == "slur" and x.get("type") in ("start", "stop"):
                    sl.append((x.get("type"), x.get("number") or "1"))
                elif x.tag in ("slide", "glissando"):
                    arts.append(f"slide-{x.get('type')}")
                elif x.tag in ("arpeggiate", "fermata"):
                    arts.append(x.tag)
        if el.find("type") is not None and el.find("type").get("size") == "cue" or el.find("notehead") is not None and el.find("notehead").get("parentheses") == "yes":
            arts.append("ghost")
        if pt is not None and _txt(el, "notehead") == "x":
            arts.append("dead")
        chord = el.find("chord") is not None
        key = (nm, st if pt is None else 0)
        was = next((q for q in held.get(key, ()) if abs(q.beat + q.beats - float(at)) < 1e-3), None) if "stop" in ties else None      # 同一个音高可能有两条延音线挂着（另一个声部先读到），按接上的时刻认
        if was is not None:
            n = was
            held[key].remove(was)
            n.beats += float(d)
            n.faces += (float(d),)
            n.dotted_tie |= any(q.startswith("stacc") for q in n.arts) or any(q.startswith("stacc") for q in arts) and "start" in ties
            n.arts += tuple(q for q in arts if q not in n.arts)
            n.slurs += tuple(sl)
        else:
            i = bisect_right([q[0] for q in state_at], float(at) + 1e-6) - 1
            src = None
            if lanes and (m := re.fullmatch(r"P\d+\.t(\d+)\.\d+", el.get("id") or "")):
                src = lanes[int(m[1])] if int(m[1]) < len(lanes) else None
            lv = _level(dyns, float(at), st, v, src)
            n = On(name, src, float(at), float(d), midi, nm, *lv, tuple(arts), tuple(x for x in (state_at[i][1] if i >= 0 else {}).values() if x), tuple(loose.get(round(float(at), 4), ())), False, tuple(sl), v, st,
                   None if nst == 1 else "右左脚"[st - 1], 1, bi, pos, (float(d),), grace=tuple(grace.pop((st, v), ())) if not chord else (), lyric=_txt(el, "lyric/text"))
            out.append(n)
            group = [n] if not chord else [*last.get(vs, []), n]
            for q in group:
                q.chord = len(group)
            last[vs] = group
        if "start" in ties:
            held.setdefault(key, []).append(n)
    # 连线管到哪几个音：同一分部里起点到终点之间、与起点同声部（换行的跟着源轨）的音
    open_ = {}
    for n in out:
        for kind, no in n.slurs:
            if kind == "start":
                open_.setdefault(no, []).append([n, None])
        for kind, no in n.slurs:
            if kind == "stop" and open_.get(no):
                q = next((q for q in open_[no] if q[1] is None and (q[0] is not n or len(n.faces) > 1)), None)
                if q:
                    q[1] = n
    for a, z in (q for qs in open_.values() for q in qs if q[1] is not None):
        for n in out:
            if a.beat + 1e-6 < n.beat <= z.beat + 1e-6 and (n.track == a.track if a.track else (n.staff, n.voice) in ((a.staff, a.voice), (z.staff, z.voice))):
                n.slur = True
    r.notes += out


# ───────────────────────── 自检：谱上读到的和写下的对不对得上 ─────────────────────────
_MUTES = {v for ws in STATES.values() for k, v in ws if k == "弱音器" and v}
_STATE_ART = {"pizz": "pizz.", "col_legno": "col legno", "sul_pont": "sul pont.", "sul_tasto": "sul tasto", "una_corda": "una corda", "palm": "P.M.", "flutter": "flz.", "growl": "growl", "falsetto": "falsetto", "mute": "弱音器", "novib": "non vib."}


def _rank(v):
    """力度值 → 第几档，档与档之间按比例"""
    ks = list(DYN.values())
    i = min(max(bisect_right(ks, v) - 1, 0), len(ks) - 2)
    return i + (v - ks[i]) / (ks[i + 1] - ks[i])


def proof(r, tracks, meta):
    """导出后的自检 → [(拍, 分部, 话)]。r 是 read() 的结果；tracks、meta 是 engrave.song_tracks 给出的源轨（sn 是写下的音，pts 是写下的力度线）。
    保证：每个起音都在、时值相同；力度、状态文字、速度照谱读出来和写的一样；一条旋律线不并进别的线的和弦，连线起止在同一条轨上；断奏点不压在延音线上；
    声部里没有说不清的空拍；一只手能少张开就不张开过大九度；打击乐两件不会同线同符头。"""
    from .perform import tied
    bad, by = [], {}
    for n in r.notes:
        by.setdefault(n.track, []).append(n)
    bar = lambda b: bisect_right([a for a, _ in r.bars], b + 1e-6)
    say = lambda b, who, t: bad.append((round(float(b), 3), who, f"第 {bar(b)} 小节 {b - r.bars[bar(b) - 1][0] + 1:.4g} 拍｜{who}：{t}"))
    both = {}
    for x in tracks:
        for n in x["sn"]:
            both.setdefault((x.get("key"), round(n.beat, 3)), []).append([m[0] if isinstance(m, tuple) else m for m in n.marks])
    solo, shared = {}, {p: len({n.track for n in r.notes if n.part == p}) > 1 for p in r.parts}
    for x in tracks:
        got, src = by.get(str(x["id"])), [n for n in x["sn"] if "free" not in n.p]
        if not got and "reg" not in x.get("note", ()):    # 十六尺音栓并进管风琴那一行，另写成文字
            say(src[0].beat if src else 0, str(x["id"]), "整条轨在谱上找不到" if any(t for t in by if t) else "谱里没带源轨标记，没法逐音核对")
        if not got or len(src) < len(x["sn"]) or x.get("noise"):
            continue
        who, seen, i = str(x["id"]), {}, 0
        for n in got:
            seen.setdefault(round(n.beat, 2), []).append(n)
        near = lambda b: [n for k in (-.01, 0, .01) for n in seen.get(round(b + k, 2), ())]
        joined, heads = set(), []
        order = sorted(src, key=lambda n: (n.beat, n.stack))
        starts = [n.beat for n in order]
        for k, n in enumerate(order):
            if k in joined:
                continue
            beats, q, j = n.beats, n, k
            while q.slur or q.glide:                      # 写了 ~ 的同音是一个音
                z = q.beat + q.beats
                j2 = next((j for j in range(bisect_right(starts, z - .03), bisect_right(starts, z + .03)) if order[j].beat > q.beat and not x["drums"] and tied(q, order[j])), None)
                if j2 is None:
                    break
                joined.add(j2)
                q = order[j2]
                beats += q.beats
            heads.append((n, beats))
        solo[who] = not x["drums"] and x["role"] in ("lead", "voice", "counter") and "shade" not in x.get("note", ())
        level = x.get("pts") or []
        for n, beats in heads:
            arts = {m[0] if isinstance(m, tuple) else m for m in n.marks}
            here = [g for g in near(n.beat) if x["drums"] or abs(g.midi - n.midi) < .8]
            if not here and shared[got[0].part] and any(g.midi is not None and abs(g.midi - n.midi) < .3 and abs(g.beat - n.beat) < .02 for g in r.notes_in(got[0].part, n.beat - .02, n.beat + .02)):
                continue                                  # 同一个人的两条轨恰好同一个音，谱上只写一个
            if not here:
                say(n.beat, who, f"写了 {n.midi:g}，谱上没有这个音")
                continue
            g = here[0]
            if not x["drums"] and not arts & {"stacc", "staccatissimo", "spiccato", "martele", "sautille", "bend"} and abs((L := max(q.beats for q in here)) - beats) > .03 \
                    and not (n.p.get("loose") and L < beats and any(q.midi == g.midi or (q.staff, q.voice) == (g.staff, g.voice) for q in r.notes_in(g.part, g.beat + L - .01, g.beat + L + .01))):
                # 自由时值的音叠得一行谱的声部排不下、或同一个音又敲了一次：先前的写到让位的那一刻为止，不算错
                say(n.beat, who, f"{g.name} 写了 {beats:g} 拍，谱上是 {g.beats:g} 拍")
            if x.get("levels") and level and not arts & {"cresc", "dim", "swell", "fp"} and "swell" not in x.get("wide", ()):
                v = next((u + (w - u) * (n.beat - a) / max(z - a, 1e-6) for a, z, u, w in level if a - 1e-6 <= n.beat < z - 1e-6), None)
                if g.dyn is None:
                    say(n.beat, who, f"{g.name} 处谱上还没有力度")
                elif v is not None and abs(_rank(v) - _rank(g.dyn)) > .75:
                    k = lambda q: min(DYN, key=lambda w: abs(DYN[w] - q))
                    say(n.beat, who, f"{g.name} 写的是 {k(v)}（{v:.2f}），照谱读是 {g.mark}（{g.dyn:.2f}）")
            if not x["drums"]:                            # 状态按演奏者算：同一刻他另一条轨上写的也算
                want = {_STATE_ART[a] for a in arts | {a for q in both.get((x.get("key"), round(n.beat, 3)), ()) for a in q} if a in _STATE_ART}
                have = {"弱音器" if w in _MUTES else w for w in g.states if w in _MUTES or w in _STATE_ART.values()}
                if shared[g.part]:                        # 弱音踏板一踩管整架琴
                    want, have = want - {"una corda"}, have - {"una corda"}
                if "pizz." in want | have or not getattr(x.get("inst"), "sustain", False) or n.beats < 2:      # 拨弦时弓不在弦上；短音、按不住的音揉不揉看不出来
                    want, have = want - {"sul pont.", "sul tasto", "non vib."}, have - {"sul pont.", "sul tasto", "non vib."}
                if getattr(x.get("inst"), "vibrato", 0) != 2:      # 平时就不揉的乐器，不写也是直音
                    want, have = want - {"non vib."}, have - {"non vib."}
                if want != have:
                    say(n.beat, who, f"{g.name} 该是 {' '.join(want) or '平常奏法'}，谱上写着 {' '.join(have) or '平常奏法'}")
    for n in r.notes:
        if n.midi is not None and any(a.startswith("stacc") for a in n.arts) and (n.dotted_tie or n.beats > 1.01 and len(n.faces) > 1):
            say(n.beat, n.part, f"{n.name} 的断奏点写在延音线上")
    groups, slurs, stacks = {}, {}, {}
    for n in r.notes:                                     # 这一小节里同时不止一个音的轨，不算单线
        stacks[n.track, n.bar, round(n.beat, 3)] = stacks.get((n.track, n.bar, round(n.beat, 3)), 0) + 1
    thick = {(t, b) for (t, b, _), k in stacks.items() if k > 1}
    for n in r.notes:
        groups.setdefault((n.part, n.staff, n.voice, round(n.beat, 3)), []).append(n)
        for kind, no in n.slurs:
            slurs.setdefault((n.part, no), []).append((n.beat + (sum(n.faces[:-1]) if kind == "stop" and len(n.faces) > 1 else 0), kind == "start", n))
    for (p, *_, b), ns in groups.items():
        lines = {n.track for n in ns if solo.get(n.track) and (n.track, n.bar) not in thick}
        if len(lines) > 1 and any((a.midi - b.midi) % 12 for a in ns for b in ns if a.track in lines and b.track in lines and a.track != b.track):
            say(b, p, f"{' '.join(lines)} 是各自独立的线，谱上并成了一个和弦")
    of = lambda n: {q.track for q in groups[n.part, n.staff, n.voice, round(n.beat, 3)]}      # 连线记在和弦最低的那个音上，看的是整个和弦
    for (p, no), qs in slurs.items():
        a = None
        for b, start, n in sorted(qs, key=lambda q: (q[0], q[1])):
            if start and a is not None or not start and a is None:
                say(b, p, f"{n.name} 的连线缺了另一头")
            elif not start and not of(a) & of(n):
                say(b, p, f"连线从 {a.track} 画到了 {n.track}")
            a = n if start else None
        if a is not None:
            say(a.beat, p, f"{a.name} 的连线缺了另一头")
    heads = [float(b) for b, *_ in meta.get("sections") or ()]
    for p, ds in r.dyns.items():
        ns, once = sorted((n.beat, n.beat + n.beats) for n in r.notes if n.part == p), set()
        for d in ds:
            if d.kind in ("cresc", "dim") and d.start is None:
                say(d.beat, p, "渐变线没有起点力度")
            if d.kind == "dyn" and not any(a <= d.beat + 1e-6 and z > d.beat + 1e-3 for a, z in ns):
                say(d.beat, p, f"力度 {d.name} 印在了休止上")
            if d.kind == "dyn" and (round(d.beat, 3), d.name, d.scope) in once:
                say(d.beat, p, f"力度 {d.name} 重复印了")
            once.add((round(d.beat, 3), d.name, d.scope))
        for h, z in zip(heads, [*heads[1:], 1e9]) if ds else ():      # 换段：头一个音要看得到力度，除非渐变线正画着、或前一小节里刚写过
            f = next((a for a, _ in ns if h - 1e-6 <= a < z - 1e-6), None)
            told = f is None or any(d.kind == "dyn" and h - r.bars[max(bar(h - 1e-3) - 1, 0)][1] - 1e-6 <= d.beat <= f + 1e-3 for d in ds)
            if not told and not any(d.kind in ("cresc", "dim") and d.beat < h and next((e.beat for e in ds[i:] if e.kind == "stop" and e.no == d.no), 1e9) > h for i, d in enumerate(ds)):
                say(f, p, "换段没有重写力度")
    loose = [(a, z) for a, z in meta.get("free") or ()]
    tm = meta["tempo"]
    for a, L in r.bars:
        if L <= 0 or any(x - 1e-6 <= a < z for x, z in loose):
            continue
        for b in (a, a + L / 2):
            q = tm.bpm(b + 1e-4)
            for v, w in ((r.tempo(b), "照谱读"), (r.sound(b), "文件里")):
                if v and abs(v / q - 1) > .06:
                    say(b, "速度", f"写的是 {q:.1f}，{w}是 {v:.1f}")
    span, on_beat = {}, lambda x, bi: any(abs(x - r.bars[bi][0] - q) < .01 for q in (*r.beats[bi], r.bars[bi][1]))
    for n in r.notes:
        span.setdefault((n.part, n.track), []).append((n.beat, n.beat + n.beats))
    for (p, st, v, bi), cells in r.cells.items():
        if not any(k == "音" for *_, k in cells):
            continue
        a0, z0 = cells[0][0], cells[-1][0] + cells[-1][1]
        mine = {n.track for n in r.notes_in(p, a0 - 8, z0) if n.staff == st and n.voice == v}
        for a, d, k in cells:
            if k == "空" and d > .02 and not (on_beat(a, bi) and on_beat(a + d, bi) and sum((p, st, w, bi) in r.cells for w in (1, 2, 3, 4)) > 2) and not any(x < a + d - .01 and z > a + .01 for t in mine for x, z in span[p, t]):
                say(a, p, f"第 {st} 行第 {v} 声部空着 {d:g} 拍，没有休止")
    for p, h in {(n.part, n.hand) for n in r.notes if n.hand in ("右", "左")}:
        if h == "左" or not any(x["family"] in ("organ", "harpsichord") for x in tracks if str(x["id"]) in {n.track for n in r.notes if n.part == p}):
            continue
        ns = [n for n in r.notes if n.part == p and n.hand in ("右", "左")]
        for b in sorted({n.beat for n in ns}):
            on = [n for n in ns if n.beat <= b + 1e-6 < n.beat + n.beats - 1e-3]
            H = {h: sorted(n.midi for n in on if n.hand == h) for h in ("右", "左")}
            wide = lambda q: q[-1] - q[0] if q else 0
            if max(map(wide, H.values())) <= 14:
                continue
            m = sorted(n.midi for n in on)
            k = next((k for k in range(1, len(m)) if m[k - 1] - m[0] <= 14 and m[-1] - m[k] <= 14), None)
            if k and all(n.beat >= b - 1e-6 for n in on):
                say(b, p, f"一只手要张开 {max(map(wide, H.values())):g} 个半音，换个分法两手都够得着")
    seats = {}
    for n in r.notes:
        if n.pos:
            seats.setdefault((n.part, n.pos), {}).setdefault(n.name, n.beat)
    for (p, _), names in seats.items():
        if len(names) > 1:
            say(max(names.values()), p, f"{' 和 '.join(names)} 写在同一线、同一种符头上，分不开")
    return sorted(bad)


def same(a, b, drawn=None):
    """写给排版软件的 a 和它读完再写回来的 b，是不是同一份谱 → [不一样的地方]。逐音比音高与线位、起止、谱行、歌词、奏法、状态文字，再比谱号。
    drawn：它要画的东西 {分部序号: [渐变线几条, 滑音线几条, Counter(力度字), [调号]]}。这几样它画得对、写回来时却会漏掉一些，所以直接看它的文件"""
    x, y = read(a), read(b)
    if len(x.parts) != len(y.parts):
        return [f"分部 {len(x.parts)} 个，排出来 {len(y.parts)} 个"]
    out, bar = [], lambda k: bisect_right([e for e, _ in x.bars], k[0] + 1e-6)

    def signs(f):
        """逐分部：(谱号表, 调号变化表, 移不移调)"""
        for part in _root(f).findall("part"):
            clefs, keys = [], []
            for i, m in enumerate(part.findall("measure")):
                clefs += [(i, c.get("number") or "1", _txt(c, "sign"), _txt(c, "line") if _txt(c, "sign") != "percussion" else None, _txt(c, "clef-octave-change") or "0") for c in m.iter("clef")]
                for k in m.iter("key"):
                    q = ("自定", len(k.findall("key-step"))) if k.find("key-step") is not None else int(_txt(k, "fifths"))
                    keys += [q] if keys[-1:] != [q] else []
            yield sorted(clefs), keys

    def lay(r, p):
        """(拍, 音高或线位) → (起音, 奏法)，和弦的奏法归在一起"""
        ns, arts, got = [n for n in r.notes if n.part == p], {}, {}
        seat = lambda n: (round(n.beat, 2), n.staff, n.voice)
        for n in ns:
            arts.setdefault(seat(n), set()).update(q for w in n.arts for q in (("staccato", "tenuto") if w == "detached-legato" else (w,)) if w not in ("ghost", "dead", "bend", "shake", "other-ornament"))
        for n in ns:
            got.setdefault((round(n.beat, 2), n.midi if n.pos is None else n.pos[:2]), (n, arts[seat(n)]))
        return got
    for i, (p, q, (ca, ka), (cb, _)) in enumerate(zip(x.parts, y.parts, signs(a), signs(b))):
        A, B = lay(x, p), lay(y, q)
        for k in sorted(A, key=lambda k: (k[0], str(k[1]))):
            if k not in B:
                out.append(f"{p} 第 {bar(k)} 小节：{A[k][0].name} 没有排出来，或排在了别的位置")
                continue
            (n, u), (m, v) = A[k], B[k]
            v = {q for q in v if q in u or not re.match("(above|below)-", q)}      # 同一小节里变过又还原的，它会替颤音多写一个提示记号，不算错；少了才算
            for w, c, d in (("时值", round(n.beats, 2), round(m.beats, 2)), ("歌词", n.lyric, m.lyric), ("谱行", n.staff, m.staff), ("奏法", sorted(u), sorted(v)), ("状态", n.states, m.states)):
                if c != d and not (w == "奏法" and m.pos is not None):
                    out.append(f"{p} 第 {bar(k)} 小节：{n.name} 的{w}是 {c or '无'}，排出来是 {d or '无'}")
        out += [f"{p} 第 {bar(k)} 小节：多排出一个音" for k in B if k not in A]
        if ca != cb:
            out.append(f"{p}：谱号不一样，{sorted(set(ca) ^ set(cb), key=str)[:3]}")
        if drawn is None:
            continue
        got, names = drawn.get(i, [0, 0, Counter(), [0]]), Counter(d.name for d in x.dyns[p] if d.kind == "dyn") + Counter(w for z, w in x.spikes if z == p)
        for w, c, d in (("渐变线条数", sum(d.kind in ("cresc", "dim") for d in x.dyns[p]), got[0]), ("滑音线条数", sum("slide-start" in n.arts for n in x.notes if n.part == p), got[1]),
                        ("力度字", dict(sorted(names.items())), dict(sorted(got[2].items()))), ("调号", ka, [k for j, k in enumerate(got[3]) if j == 0 or k != got[3][j - 1]])):
            if c != d and not (w == "调号" and any(z[2] == "percussion" for z in ca)):
                out.append(f"{p}：{w}写的是 {c}，排出来是 {d}")
    return out


def show(r, only=None):
    print(r.title, "｜", " ".join(r.parts))
    print("速度：", "；".join(f"{m.beat:g} {m.text} {m.bpm or ''}".strip() for m in r.marks))
    for p in r.parts:
        if only and only not in p:
            continue
        ns = [n for n in r.notes if n.part == p]
        print(f"── {p}：{len(ns)} 个音；力度 " + " ".join(f"{d.beat:g}{'' if not d.scope else d.scope}{d.name or {'cresc': '<', 'dim': '>', 'stop': '|'}[d.kind]}" for d in r.dyns[p]))
        for n in ns if only else ():
            print(f"  {n.bar + 1:>3} {n.beat:8.3f} {n.beats:6.3f} {n.name:<8}{n.staff}/{n.voice} {'—' if n.dyn is None else f'{n.dyn:.2f}'} {n.mark or ''} {' '.join(n.arts)} {'⌒' if n.slur else ''} {' '.join(n.states)} {' '.join(n.words)} {n.track or ''}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    show(read(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
