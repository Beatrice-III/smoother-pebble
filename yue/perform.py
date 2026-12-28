"""演奏层：谱面音 SNote → 引擎音 Note。

三层叠加，各自独立可关：
  ① FEELS  律动模板（swing、格子偏移、角色推拖、力度模板）——指定了就完全生效，不受 human 影响
  ② human  基本表情（重音层次、乐句拱形、高音略强、长短对比、同音起伏、相关漂移、呼吸）——0 时完全消失
  ③ ARTS   演奏法与装饰——写在音上（SNote.marks）或整轨默认（art=），显式指令，不受 human 影响
拍的轻重只来自 meter.Meter.weight；乐器能不能做某种演奏法只来自 instruments.Instr（misfit 给规则用，写错了规则会拦）。
音色类演奏法（pizz、mute、harmonic…）除了用时值/力度/明暗近似，还给 Note 附加属性 note.art=规范名（用 getattr(note,"art",None) 取），
供音源换采样层；不写进 Note.p，因为音源会对 p 里不认识的键报错。

用法：python -m yue.perform --doc | --test
"""
import bisect
import difflib
import re
import sys
import warnings
from dataclasses import dataclass, field, replace
from fractions import Fraction

import numpy as np

from .grid import YueError
from .instruments import FAMILY, INSTR, Instr, generic, has, instr, swap_gm
from .ir import Note, SNote, TempoMap
from .meter import Meter


class PerformError(YueError):
    """名字或参数写错。消息里含：错在哪、合法写法、最接近的名字。"""


# ───────────────────────── 参数与注册 ─────────────────────────
@dataclass
class P:
    name: str
    default: object          # None = 自动
    lo: object = None        # 数值下限；若为 tuple 则是可选字符串
    hi: object = None
    unit: str = ""
    doc: str = ""
    words: tuple = ()        # 除数字外还认的词

    def check(self, v, who):
        if v is None:
            return self.default
        if isinstance(v, str) and v in self.words:
            return v
        if isinstance(self.lo, tuple):
            if v in self.lo:
                return v
            raise PerformError(f"{who} 的参数 {self.name}={v!r} 不合法；只能是 {' | '.join(self.lo)}"
                               f"，最接近：{_nearest(str(v), self.lo)}")
        if isinstance(v, (list, tuple)):
            return [self.check(x, who) for x in v]
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise PerformError(f"{who} 的参数 {self.name} 要数字（{self.lo}..{self.hi} {self.unit}），收到 {v!r}")
        if not (self.lo <= v <= self.hi):
            raise PerformError(f"{who} 的参数 {self.name}={v:g} 越界；合法 {self.lo}..{self.hi} {self.unit}，默认 {self.show()}")
        return v

    def show(self):
        return "自动" if self.default is None else (f"{self.default:g}" if isinstance(self.default, (int, float)) else str(self.default))

    def table(self):
        rng = "/".join(self.lo) if isinstance(self.lo, tuple) else f"{self.lo:g}..{self.hi:g}{self.unit}"
        return f"{self.name}={self.show()}（{rng}{'，' + self.doc if self.doc else ''}）"


@dataclass
class Art:
    name: str
    fn: object
    cat: str                 # len 时值 | split 拆音 | pitch 音高 | dyn 力度 | tone 音色 | flag 由主流程处理
    params: list
    fam: tuple               # 空 = 全部
    alias: tuple
    doc: str
    variadic: bool = False
    need: str = ""           # 乐器要有的本事：shape 音中间能变强弱 | touch 力度起作用 | vib 能揉 | bend 音高能弯
    slot: str = ""           # 整轨默认与逐音记号同一格时以逐音的为准，不同格的都保留
    only: tuple = ()         # 只属于这几件乐器的手法


ARTS: dict[str, Art] = {}
ALIAS: dict[str, str] = {}
CATS = {"len": 0, "flag": 0, "split": 1, "pitch": 2, "dyn": 3, "tone": 4}
FAMILIES = tuple(FAMILY)
STR = ("plucked", "bass", "bowed")
PRESET = {"打音": ("grace", {"semi": "down"}), "叠音": ("grace", {"semi": "up"}), "kan": ("grace", {"semi": "up"}), "压揉": ("vib", {"side": "up"}),
          "外弦": ("string", {"n": 1}), "内弦": ("string", {"n": 2}),
          "直式弱音器": ("mute", {"kind": "straight"}), "杯式弱音器": ("mute", {"kind": "cup"}), "哈蒙弱音器": ("mute", {"kind": "harmon"}), "阻塞音": ("mute", {"kind": "stopped"})}
_WAVE = "mordent_up 奏 本音–上方邻音–本音（中文：上波音、顺波音），mordent_down 奏 本音–下方邻音–本音（下波音、逆波音）"
RENAMED = {"mordent": "这个词各家用法相反。" + _WAVE, "inverted_mordent": "这个词各家用法相反。" + _WAVE, "波音": "要写明方向。" + _WAVE,
           "turn": "改写 turn_up（上邻–本–下邻–本，顺回音），或 turn_down（下邻–本–上邻–本，逆回音）", "inverted_turn": "改写 turn_down（下邻–本–上邻–本，逆回音）",
           "勾弦": "吉他左手勾出下一音写 pull，贝斯右手勾起弹回写 pop", "颤音": "有两种意思：与上邻音快速交替写 trill，音高来回摇（揉弦、气颤、歌唱）写 vib", "倚音": "写明长短：抢在拍前的写 短倚音（grace），落在拍上占时值的写 长倚音（appoggiatura）",
           "击勾弦": "从低到高写 hammer，从高到低写 pull"}
RESTRIKE = {"roll", "tremolo", "lunzhi", "yaozhi", "buzz", "ratchet", "stutter", "bisbigliando"}          # 反复起音：衰减乐器靠它才能在长音里变强弱
_SLOT = {"len": "len", "dyn": "attack", "split": "orn", "pitch": "bend", "tone": "tone", "flag": ""}


def art(name, cat, params=(), fam=(), alias="", doc="", variadic=False, need="", slot="", only=""):
    def deco(fn):
        al = tuple(alias.split())
        ARTS[name] = Art(name, fn, cat, list(params), tuple(fam), al, doc, variadic, need, slot or _SLOT[cat] or name, tuple(only.split()))
        for a in (name, *al):
            if ALIAS.get(a, name) != name:
                raise RuntimeError(f"别名重复：{a}")
            ALIAS[a] = name
        return fn
    return deco


def _nearest(s, pool, n=3):
    pool = list(pool)
    r = difflib.get_close_matches(s, pool, n, 0.5)
    if not r:
        r = sorted(pool, key=lambda x: -difflib.SequenceMatcher(None, s, x).ratio())[:n]
    return "、".join(r)


def art_name(name):
    """别名/中文 → 规范名；认不出就报错。"""
    k = str(name).strip()
    k2 = k.lower().replace("-", "_").replace(" ", "_").rstrip(".")
    for x in (k, k2):
        if x in ALIAS: return ALIAS[x]
        if x in PRESET: return PRESET[x][0]
        if x in RENAMED: raise PerformError(f"演奏法 {name!r}：{RENAMED[x]}")
    near = _nearest(k2, ALIAS)
    raise PerformError(f"认不出的演奏法 {name!r}；最接近：{near}（全部名字：python -m yue.perform --doc）")


def parse_art(s):
    """'vib(5.5,30,delay=0.2)' / 'stacc' / ('trill',[2]) / [多个] → [(规范名, {参数})]"""
    if s is None:
        return []
    if isinstance(s, dict):
        raise PerformError("演奏法不要用 dict；写成 'vib(5.5,30)' 或 ('vib',[5.5,30])")
    if isinstance(s, str):
        raw, pos = [], 0
        for m in re.finditer(r"\s*(\[[^\]]*\]|[^\s(),;]+)\s*(?:\(([^)]*)\))?\s*[,;]?", s):
            if m.start() != pos:
                raise PerformError(f"演奏法 {s!r} 第 {pos + 1} 个字符处看不懂（括号没配对？）；写成 'stacc' 或 'vib(5.5,30)'，多个用空格分开")
            pos = m.end()
            args = [x.strip() for x in re.split(r",(?![^\[]*\])", m.group(2))] if m.group(2) else []
            if raw and m.group(2) is None and _is_arg(raw[-1][0], m.group(1)): raw[-1][1].append(m.group(1))   # "vib 5 30" 与 "vib(5,30)" 一样
            else: raw.append((m.group(1), args))
        if pos != len(s.rstrip()) and pos != len(s):
            raise PerformError(f"演奏法 {s!r} 第 {pos + 1} 个字符处看不懂（括号没配对？）")
        return [bind(n, a) for n, a in raw]
    if isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str) and isinstance(s[1], (list, tuple, dict)):
        return [bind(s[0], s[1])]
    out = []
    for x in s:
        out += parse_art(x)
    return out


def _push(fam, x):
    """揉音是不是只能往高处摇：横推有品的弦、压筝弦是；古典吉他顺弦揉、无品乐器滚指则上下都有"""
    return fam in ("plucked", "bass") and x.bend >= 2 and x.slide < 24


def _is_arg(name, t):
    """空格写法里，这个词是前一个演奏法的参数，还是另一个演奏法"""
    if t == "None" or t[0] == "[" or re.fullmatch(r"[+-]?\d*\.?\d+|\w+=\S+", t): return True
    return any(t in p.words or isinstance(p.lo, tuple) and t in p.lo for p in ARTS[art_name(name)].params)


def _value(v):
    """参数的字面：None、[-2,-1] 这样的字串还原成值"""
    if v == "None": return None
    return [float(x) for x in re.findall(r"[+-]?\d*\.?\d+", v)] if isinstance(v, str) and v[:1] == "[" else v


def bind(name, args):
    """(名字, 参数) → (规范名, {参数})：把位置/具名参数对上注册表并校验。"""
    nm = art_name(name)
    A = ARTS[nm]
    pre = PRESET.get(str(name).strip(), (None, {}))[1]
    who = nm if nm == name else f"{name}（{nm}）"
    args = {k: _value(v) for k, v in args.items()} if isinstance(args, dict) else [_value(v) for v in args]
    names = [p.name for p in A.params if p.name not in pre]
    if A.variadic:
        flat = []
        for v in (args.values() if isinstance(args, dict) else args):
            if isinstance(v, (list, tuple)):
                flat += [y for x in v for y in (x if isinstance(x, (list, tuple)) else [x])]
            else:
                flat.append(v)
        return nm, {"pts": [A.params[0].check(v, who) for v in flat]}
    got = {}
    if isinstance(args, dict):
        got = dict(args)
    else:
        i = 0
        for v in args:
            if isinstance(v, str) and "=" in v:
                k, v = (x.strip() for x in v.split("=", 1))
                got[k] = v
            else:
                if i >= len(names):
                    raise PerformError(f"{who} 最多 {len(names)} 个参数（{', '.join(names) or '无参数'}），多出 {v!r}")
                got[names[i]] = v
                i += 1
    for k in got:
        if k not in names:
            raise PerformError(f"{who} 没有参数 {k!r}；合法参数：{', '.join(names) or '无'}")
    got.update(pre)
    return nm, {p.name: p.check(got.get(p.name), who) for p in A.params}


def merge_art(marks, art):
    """逐音记号 + 整轨默认 → 一份。同一格（时值、音头、音内强弱、揉弦、音色…）以逐音的为准，其余都保留。
    marks、art 都是 [(名字, 参数)]，参数可以是列表也可以是 dict"""
    m = [bind(n, a) for n, a in marks]
    have = {ARTS[n].slot for n, _ in m} | {n for n, _ in m}
    return m + [(n, a) for n, a in ([bind(*x) for x in art] if art else []) if ARTS[n].slot not in have]


def _settle(m, where=""):
    """一个音上的几个时值记号：断奏加保持 = 次断音；别的组合互相矛盾"""
    ln = [n for n, _ in m if ARTS[n].slot == "len" and ARTS[n].cat == "len"]
    if len(ln) < 2: return m
    if set(ln) == {"stacc", "tenuto"}: return [x for x in m if x[0] not in ln] + [bind("portato", [])]
    raise PerformError(f"{where}同一个音写了 {'、'.join(ln)}，都在管时值，只能留一个")


def misfit(marks, inst):
    """这件乐器做不了的演奏法 → [(演奏法, 为什么, 改成什么)]；都做得了返回 []。
    inst 是 Instr 或族名；marks 是 [(名字, 参数)] 或名字列表。合成器（family="synth"）什么都能做"""
    x = generic(inst) if isinstance(inst, str) else inst
    if x is None or x.family == "synth": return []
    ns = [art_name(m if isinstance(m, str) else m[0]) for m in marks]; out = []; own = x.name.split("_in_")[0]
    pre = {str(m[0] if not isinstance(m, str) else m) for m in marks}
    for n in dict.fromkeys(ns):
        A = ARTS[n]
        if n in x.marks: continue
        if A.fam and x.family not in A.fam:
            out.append((n, f"{x.zh}没有{A.alias[0] if A.alias else n}这种奏法，它属于 {'、'.join(GROUP[f] for f in A.fam)}", INSTEAD.get(n, "换掉，或换一件能做的乐器")))
        elif A.only and x.gm >= 0 and own not in A.only:
            out.append((n, f"{A.alias[0] if A.alias else n}是{'、'.join(INSTR[i].zh for i in A.only[:4])}的手法，{x.zh}不这样奏", INSTEAD.get(n, "换成这件乐器自己的手法")))
        elif A.need == "shape" and not x.shape and not (set(ns) & RESTRIKE and x.touch):
            out.append((n, f"{x.zh}的音{'敲响、拨响之后只会衰减' if not x.sustain else '不能靠力度改变音量'}，中间不能渐强渐弱",
                        ("长音写 roll 或 tremolo（琵琶、阮 lunzhi，古筝 yaozhi）再配渐强，或让一串音逐个加重" if not x.sustain else "靠加减声部、换音栓来变强弱")))
        elif A.need == "touch" and not x.touch: out.append((n, f"{x.zh}没有力度变化，重音弹不出来", "靠提早断开前一音、加音或延长来突出"))
        elif A.need == "vib" and not x.vibrato: out.append((n, f"{x.zh}不能揉弦或颤音", "删掉，或换能揉的乐器"))
        elif A.need == "bend" and not (x.bend or x.slide): out.append((n, f"{x.zh}的音高是固定的，不能弯、滑", "写成装饰音 grace，或刮奏 hua"))
    return out


GROUP = {"keys": "键盘", "harpsichord": "羽管键琴", "organ": "管风琴", "bellows": "手风琴、笙类", "bowed": "弓弦", "winds": "木管", "brass": "铜管", "plucked": "拨弦", "bass": "贝斯",
         "mallet": "音板打击", "timpani": "定音鼓", "drums": "鼓", "synth": "合成器", "voice": "人声", "choir": "合唱"}
INSTEAD = {"lunzhi": "写 tremolo", "yaozhi": "写 tremolo", "chan": "写 tremolo 或 flutter", "pizz": "写 stacc", "hua": "铜管上冲写 rip，木管写一串快音", "palm": "弓弦的闷音写 mute，短音写 stacc",
           "col_legno": "写 staccatissimo", "slap": "萨克斯、单簧管写 slap_tongue（拨舌）", "slap_tongue": "短促的写 staccatissimo", "harmonic": "写高八度的音", "flutter": "弓弦写 chan", "tremolo": "写 flutter 或 trill"}


# ───────────────────────── 演奏侧写 ─────────────────────────
@dataclass
class Profile:
    gate: float              # 默认时值比（非连奏）
    gap_max: float           # 时值空隙上限，秒（长音不会空一大截）
    overlap: float           # 连奏重叠，秒（只对不能 tie 的乐器有意义）
    trans: float             # 连奏音高过渡，秒
    tie: bool                # 圆滑线是否真连（不重新起音）
    attack: tuple            # 起音软硬：(起点 dB, 到位秒)；(0,0)=硬，交给音源
    vib: tuple               # (延迟秒, 速率 Hz, 深度 cents, 触发的最短时值秒)
    bright: float            # 力度每偏离 0.7 一单位对应的明暗量
    breath: tuple            # (呼吸/换弓间隙秒, 一口气最长秒；0=不限)
    ens: float               # 与别人同时起音时的先后标准差 ms（human=1 时；快音按时值收紧）
    drift: float             # 时间漂移标准差 ms（human=1 时）
    arp: float               # 和弦每音错开 ms（human=1 时，从低到高）
    vel_h: float             # 力度随机标准差（human=1 时）
    max_ms: float            # 微偏移硬上限
    role: str                # 默认角色
    doc: str


PROFILES: dict[str, Profile] = {
    #               gate gapmax ovl  trans  tie   attack       vib(延迟,Hz,cents,最短) bright 呼吸         群奏 漂移 琶动 力度 上限
    "keys":    Profile(.92, .08, .030, .000, False, (0, 0),     (0, 0, 0, 0),          .25, (.06, 0),    1.2, 5, 4.5, .06, 14, "comp", "键盘：手指连奏＝重叠而非真连；和弦低音略先"),
    "bowed":   Profile(.95, .05, .020, .035, True,  (-7, .045), (.18, 5.6, 22, .35),   .35, (.05, 9),    14., 7, 1.0, .05, 22, "lead", "弓弦：软起音、延迟颤音、换弓间隙"),
    "winds":   Profile(.93, .06, .015, .022, True,  (-5, .025), (.28, 5.2, 14, .5),    .40, (.16, 7),    11., 6, 1.0, .05, 20, "lead", "木管：吐音略断、颤音偏晚偏浅、要换气"),
    "brass":   Profile(.90, .07, .015, .025, True,  (-4, .020), (.40, 5.0, 11, .7),    .60, (.18, 6),    11., 6, 1.0, .05, 20, "lead", "铜管：力度→明暗最强、长音才颤、要换气"),
    "plucked": Profile(.97, .04, .040, .008, True,  (0, 0),     (.25, 5.0, 8, .7),     .35, (.03, 0),    0.8, 5, 4.0, .07, 12, "comp", "弹拨：圆滑线＝击弦/勾弦；和弦自然扫开（要明显扫弦请写 strum）"),
    "mallet":  Profile(1.0, .02, .040, .000, False, (0, 0),     (0, 0, 0, 0),          .30, (0, 0),      0.8, 5, 2.0, .07, 12, "comp", "音板：敲下就响，时值几乎不影响"),
    "drums":   Profile(1.0, .00, .000, .000, False, (0, 0),     (0, 0, 0, 0),          .20, (0, 0),      4.0, 3, 0.8, .07, 7,  "drum", "鼓组：偏移上限 6 ms，力度变化为主"),
    "bass":    Profile(.90, .07, .020, .030, True,  (0, 0),     (.35, 4.8, 9, .8),     .30, (.03, 0),    0.0, 4, 1.0, .05, 10, "bass", "贝斯：略断，给底鼓让位"),
    "synth":   Profile(.92, .06, .020, .045, True,  (0, 0),     (.35, 5.5, 8, .6),     .20, (0, 0),      0.0, 2, 0.0, .03, 8,  "comp", "合成器：接近机械，圆滑线＝滑音连奏"),
    "bellows": Profile(.95, .05, .015, .020, True,  (-3, .030), (0, 0, 0, 0),          .30, (.03, 0),    0.0, 5, 1.0, .05, 12, "lead", "手风琴、口琴、笙、风笛：靠风箱、气囊或吹吸交替，不用专门换气，不揉"),
    "harpsichord": Profile(.93, .06, .025, .000, False, (0, 0), (0, 0, 0, 0),          .00, (.05, 0),    0.0, 5, 6.0, .00, 12, "comp", "羽管键琴：没有力度，靠断连和琶开来突出"),
    "timpani": Profile(1.0, .02, .000, .000, False, (0, 0),     (0, 0, 0, 0),          .30, (0, 0),      0.8, 5, 0.0, .07, 10, "bass", "定音鼓：有音高，踏板可以滑；连线不起作用，每个音都敲"),
    "voice":   Profile(.96, .05, .020, .070, True,  (-8, .045), (.35, 5.7, 38, .45),   .40, (.24, 7),    6.0, 8, 0.0, .05, 18, "lead", "独唱：过渡慢、颤音晚而深、必须换气"),
    "choir":   Profile(.97, .05, .030, .080, True,  (-9, .070), (.30, 5.3, 16, .5),    .30, (.20, 9),    16., 7, 0.0, .04, 25, "pad",  "合唱：起音最软、错开最大"),
    "organ":   Profile(.95, .04, .012, .000, False, (0, 0),     (0, 0, 0, 0),          .00, (.05, 0),    0.0, 4, 1.5, .00, 10, "pad",  "管风琴：没有力度，靠时值断连造句"),
}


# ───────────────────────── 曲线工具 ─────────────────────────
@dataclass
class Ev:
    """演奏中的音；曲线时间都从 t 起算。"""
    t: float
    dur: float
    pitch: np.ndarray
    vel: float
    gain: "np.ndarray|None" = None
    bright: "np.ndarray|None" = None
    tie: bool = False
    p: dict = field(default_factory=dict)
    art: "str|None" = None
    ramp: "np.ndarray|None" = None      # 只有段落渐强渐弱的那一份 dB 曲线：混音定响度时要知道


def _c(*pts):
    """整理断点：时间不减，重合点错开 0.1 ms（不产生真正的跳变）"""
    a = np.array(pts, float).reshape(-1, 2)
    for i in range(1, len(a)):
        if a[i, 0] <= a[i - 1, 0]:
            a[i, 0] = a[i - 1, 0] + 1e-4
    return a


def _add(base, c):
    """两条曲线相加（时间点取并集）"""
    if base is None:
        return c
    t = np.union1d(base[:, 0], c[:, 0])
    return np.column_stack([t, np.interp(t, base[:, 0], base[:, 1]) + np.interp(t, c[:, 0], c[:, 1])])


def _cut(c, t0, dur):
    """取曲线 [t0, t0+dur] 一段并平移到 0"""
    ins = c[(c[:, 0] > t0) & (c[:, 0] < t0 + dur)]
    e = np.interp([t0, t0 + dur], c[:, 0], c[:, 1])
    return np.vstack([[0, e[0]], ins - [t0, 0], [dur, e[1]]])


def _ease(t0, t1, v0, v1, n=6):
    """S 形过渡断点"""
    x = np.linspace(0, 1, n)
    y = x * x * (3 - 2 * x)
    return [(t0 + (t1 - t0) * a, v0 + (v1 - v0) * b) for a, b in zip(x, y)]


def _osc(dur, rate, depth, delay=0.0, ramp=0.25, rng=None, wobble=0.0, tail=0.0, bias=0.0, n=12):
    """颤音曲线：delay 后 ramp 秒内张开；wobble=速率/深度的缓慢起伏；bias=-1 只往下 / +1 只往上；tail=末尾收回秒数"""
    dt = 1 / (rate * n)
    t = np.arange(0, max(dur, dt) + dt, dt)
    env = np.clip((t - delay) / max(ramp, 1e-3), 0, 1)
    if tail > 0:
        env = env * np.clip((dur - t) / tail, 0, 1)
    ph = 2 * np.pi * rate * np.maximum(t - delay, 0)
    if rng is not None and wobble > 0:
        k = max(2, int(dur * 2) + 2)
        xs = np.linspace(0, max(dur, dt), k)
        ph = ph + np.interp(t, xs, np.cumsum(rng.normal(0, wobble * 1.5, k)))
        env = env * (1 + np.interp(t, xs, rng.normal(0, wobble, k)))
    return np.column_stack([t, depth * env * (np.sin(ph) + bias)])


def _breathe(x, rate, cents, delay, ramp, rng, wobble, w):
    """吹奏的颤音：气一紧一松，音高、强弱、明暗一起动，强弱动得比音高明显。w 是 Instr.vib（量真人揉的录音得来），音高深度写成别的数时，强弱和明暗跟着同比例走"""
    o = _osc(x.dur, rate, 1., delay, ramp, rng, wobble, tail=.08); r = float(np.clip(cents / w[1], .3, 1.6)); f = lambda d: np.column_stack([o[:, 0], o[:, 1] * d])
    x.pitch = _add(x.pitch, f(cents / 100)); x.gain = _add(x.gain, f(w[2] * r)); x.bright = _add(x.bright, f(w[3] * r / 12))      # 明暗每 0.1 约合高分音 1.2 dB


def _gain(evs, c, curve):
    """在整组（可能已拆成多音）上加一条 dB 曲线；多音时一半走力度一半走增益，这样滚奏的渐强连音色一起变"""
    t0 = evs[0].t
    for e in evs:
        g = _cut(curve, e.t - t0, e.dur)
        if len(evs) > 1:
            e.vel *= 10 ** (g[0, 1] / 80)               # 力度律是 40·log10，一半的 dB 要除以 80
            g = g * [1, .5]
        e.gain = _add(e.gain, g)


def _bri(evs, v):
    cv = v if isinstance(v, np.ndarray) else _c((0, v))
    for e in evs:
        e.bright = _add(e.bright, cv)


def _tag(evs, name):
    for e in evs:
        e.art = name


def _rec(c, name):
    """这件乐器（鼓组：这一件鼓）有没有这个记号的专门录音"""
    return has(c.inst, name) or c.lane is not None and f"{c.lane}:{name}" in c.inst.arts


def _own(evs, c, name):
    """录音包里有这种短弓就标上名字，发声时换过去"""
    if name in c.inst.arts: _tag(evs, name)


def _span(evs):
    return max(e.t + e.dur for e in evs) - evs[0].t


@dataclass
class Ctx:
    fam: str
    prof: Profile
    full: float              # 记谱时值（秒）
    spb: float               # 每拍秒数
    midi: float
    key: object
    rng: object
    h: float
    stack: int = 0
    nstack: int = 1
    slurred: bool = False    # 本音连到下一音
    next: "float|None" = None
    inst: "Instr|None" = None
    beats: float = 1.0       # 记谱时值（四分音符数）
    lane: "str|None" = None  # 鼓组里的哪一件
    room: float = 9.0        # 离前一个起音几秒：抢在拍前的装饰只能占这里面的

    @property
    def sus(self): return self.inst.shape

    @property
    def tie(self):
        return self.prof.tie


def _pcs(key):
    """从调对象取音级集合（鸭子类型；取不到返回 None）"""
    if key is None:
        return None
    if isinstance(key, (set, frozenset, list, tuple)):
        return {int(round(x)) % 12 for x in key}
    if callable(getattr(key, "pcs", None)):              # 真实音集（五声调不混进缺的级）
        return {x % 12 for x in key.pcs()}
    if callable(getattr(key, "pitch", None)):            # theory.Key.pitch(音级) → MIDI；逐级取到满八度
        try:
            r = key.pitch(1); v = [r]
            for d in range(2, 14):
                x = key.pitch(d)
                if x - r > 11.5: break
                v.append(x)
            return {int(round(x)) % 12 for x in v}
        except (TypeError, ValueError, KeyError, IndexError):
            pass
    for a in ("pcs", "scale_pcs", "pitch_classes", "scale"):
        v = getattr(key, a, None)
        if callable(v):
            try:
                v = v()
            except TypeError:
                continue
        if v is not None and not isinstance(v, str):
            try:
                return {int(round(float(x))) % 12 for x in v}
            except (TypeError, ValueError):
                pass
    ton = next((getattr(key, a) for a in ("tonic_pc", "tonic", "root", "pc") if isinstance(getattr(key, a, None), (int, float))), None)
    st = next((getattr(key, a) for a in ("steps", "intervals", "semis") if getattr(key, a, None) is not None), None)
    if ton is not None and st is not None and not callable(st):
        return {int(round(ton + x)) % 12 for x in st}
    return None


def _nbr(c, d, semi=None):
    """邻音距离（半音）：给了就用；否则取调内邻音；无调时上邻 +2、下邻 -1"""
    if semi is not None:
        return semi
    pcs = _pcs(c.key)
    if pcs and any(abs(x - round(x)) > .2 for x in pcs):     # 调里有中立音：按实际音高找邻音，不凑成整半音
        s = min((x for x in ((d * (p - c.midi)) % 12 for p in pcs) if x > .7), default=9)
        if s <= 4: return d * round(s, 4)
    if pcs:
        for s in range(1, 5):
            if (int(round(c.midi)) + d * s) % 12 in pcs:
                return d * (2 if s == 3 and len(pcs) >= 7 else s)         # 和声小调的增二度：装饰音照例取大二度
    return 2 if d > 0 else -1


def _seq(evs, c, segs, trans=.016, bump=1.5):
    """把主音换成一串音 segs=[(距主音起点秒, 时长, 偏移半音, 力度倍数)]，首尾相接。
    能真连的乐器：一个 Note + 阶梯音高（最稳，不依赖音源的 tie 实现）；其他：多个 Note，略重叠。"""
    m = evs[-1]
    t0 = segs[0][0]
    if c.tie:
        pts, g = [], [(0, 0)]
        for i, (dt, ln, s, v) in enumerate(segs):
            a = dt - t0
            tr = min(trans, ln * .4)
            pts += [(a, s)] if i == 0 else _ease(a, a + tr, segs[i - 1][2], s, 4)
            pts.append((a + ln - 1e-4, s))
            if i:
                g += [(a, 0), (a + tr, bump * v), (a + min(ln * .8, tr + .05), 0)]
        end = segs[-1][0] + segs[-1][1] - t0
        # 原主音已有的曲线平移到新起点
        sh = lambda k: None if k is None else k + [[max(0, -t0), 0]]
        e = replace(m, t=m.t + t0, dur=end, pitch=_add(sh(m.pitch), _c(*pts)), vel=min(1, m.vel * segs[0][3]),
                    gain=_add(m.gain, _c(*g)), p=dict(m.p))
        return evs[:-1] + [e]
    out = []
    for i, (dt, ln, s, v) in enumerate(segs):
        ov = .012 if i < len(segs) - 1 else 0
        out.append(replace(m, t=m.t + dt, dur=ln + ov, pitch=m.pitch + [[0, s]], vel=m.vel * v,
                           gain=None if m.gain is None else _cut(m.gain, max(dt, 0), ln), tie=m.tie and i == 0, p=dict(m.p)))
    return evs[:-1] + out


def _hits(evs, times, durs, vels, semis=None):
    """重新起音的一串同音；times 相对主音起点"""
    m = evs[-1]
    out = []
    for i, (t, d, v) in enumerate(zip(times, durs, vels)):
        s = 0 if semis is None else semis[i]
        out.append(replace(m, t=m.t + t, dur=d, pitch=(m.pitch if len(m.pitch) == 1 else _cut(m.pitch, max(t, 0), d)) + [[0, s]],
                           vel=m.vel * v, gain=None if m.gain is None else _cut(m.gain, max(t, 0), d),
                           tie=m.tie and i == 0, p=dict(m.p)))
    return evs[:-1] + out


def _stream(evs, c, rate, pat, jitter=.05, legato=.95, accel=1.0):
    """按速率重奏填满主音；pat=循环力度型；accel=开头间隔是结尾的几倍（>1 由疏到密）"""
    m = evs[-1]
    n = max(2, int(round(m.dur * rate)))
    st = m.dur / n
    j = c.rng.normal(0, jitter * st * min(1, c.h * 2), n)
    j[0] = 0
    ts = np.arange(n) * st
    if accel != 1:
        w = np.geomspace(accel, 1, n) if n < 9 else np.interp(np.arange(n), [0, 8], [accel, 1]); w = w / w.sum() * m.dur; ts = np.concatenate([[0], np.cumsum(w)[:-1]])
    ts = ts + np.clip(j, -.2 * st, .2 * st)
    v = np.array([pat[i % len(pat)] for i in range(n)]) * (1 + c.rng.normal(0, .06, n) * min(1, c.h * 2))
    return _hits(evs, ts, [st * legato] * n, v)


# ───────────────────────── ARTS：时值 ─────────────────────────
def _len(evs, c, ratio, lo=.03):
    evs[-1].dur = max(min(lo, c.full), c.full * ratio)


@art("stacc", "len", [P("ratio", .5, .05, .9, "", "时值比")], alias="staccato 断奏 跳音 顿音", doc="断奏：只响记谱时值的一半")
def _(e, a, c): _len(e, c, a["ratio"]); _own(e, c, "stacc"); return e


@art("staccatissimo", "len", [P("ratio", .25, .03, .6, "", "时值比")], alias="极断奏 短跳音", doc="极短断奏，略重")
def _(e, a, c): _len(e, c, a["ratio"]); e[-1].vel *= 1.08; _own(e, c, "staccatissimo"); return e


@art("tenuto", "len", [P("ratio", 1.0, .8, 1.1, "", "时值比")], alias="ten 保持音", doc="保持满时值并略加重")
def _(e, a, c): _len(e, c, a["ratio"]); e[-1].vel *= 1.05; return e


@art("portato", "len", [P("ratio", .78, .5, .95, "", "时值比")], alias="mezzo_staccato 断连奏 次断音", doc="软断：每音轻推一下、稍分开")
def _(e, a, c):
    _len(e, c, a["ratio"])
    d = e[-1].dur
    if c.sus: _gain(e, c, _c((0, -3), (min(.06, d * .3), 0), (d * .6, 0), (d, -4)))
    return e


@art("detache", "len", [P("ratio", .97, .7, 1, "", "时值比")], fam=("bowed",), alias="分弓", doc="分弓：每音一弓，几乎不断，起音清楚")
def _(e, a, c): _len(e, c, a["ratio"]); _gain(e, c, _c((0, 1.5), (.08, 0))); return e


@art("spiccato", "len", [P("ratio", .35, .1, .6, "", "时值比")], fam=("bowed",), alias="跳弓", doc="跳弓：弓弹离弦，短而有余音；再快（每秒 8 音以上）写 sautille")
def _(e, a, c):
    _len(e, c, a["ratio"]); d = e[-1].dur
    if not has(c.inst, "spiccato"): _gain(e, c, _c((0, 2), (d * .4, 0), (d, -14)))
    _tag(e, "spiccato"); return e


@art("sautille", "len", [P("ratio", .55, .3, .8, "", "时值比")], fam=("bowed",), alias="快跳弓", doc="快跳弓：弓杆自己跳、弓毛几乎不离弦，适合每秒 8 音以上的快速同弓")
def _(e, a, c):
    _len(e, c, a["ratio"]); d = e[-1].dur
    if not has(c.inst, "spiccato"): _gain(e, c, _c((0, 1), (d * .5, 0), (d, -8)))
    _tag(e, "spiccato"); return e


@art("martele", "len", [P("ratio", .6, .3, .9, "", "时值比")], fam=("bowed",), alias="顿弓", doc="顿弓：咬弦重起，音后停顿")
def _(e, a, c): _len(e, c, a["ratio"]); e[-1].vel *= 1.2; _gain(e, c, _c((0, 3), (.09, 0), (e[-1].dur, -3))); _own(e, c, "martele"); return e


@art("let_ring", "len", [P("beats", 4, .25, 64, "拍", "从起点算响多久")], alias="lv laissez_vibrer 留响 任其振动", doc="不止音，任其自然衰减")
def _(e, a, c): e[-1].dur = max(e[-1].dur, a["beats"] * c.spb); return e


@art("choke", "len", [P("ms", 90, 10, 1000, "ms", "多久后捂住")], fam=("drums", "mallet", "plucked", "timpani"), alias="捂镲 止音 damp", doc="敲后捂住（镲片、弦）")
def _(e, a, c): e[-1].dur = min(e[-1].dur, a["ms"] / 1000); _gain(e, c, _c((0, 0), (e[-1].dur * .8, 0), (e[-1].dur, -40))); _tag(e, "choke"); return e


@art("legato", "flag", slot="len", alias="leg 连奏 圆滑", doc="与下一音相连（等于 SNote.slur=True）")
def _(e, a, c): return e


@art("glide", "flag", [P("frac", .35, .02, 1, "", "滑动占本音时值")], alias="portamento porta gliss_to 滑音 滑向下音", doc="滑到下一音（等于 SNote.glide=True）；键盘/音板/管风琴自动改成历音跑过去")
def _(e, a, c): return e


# ───────────────────────── ARTS：力度 ─────────────────────────
@art("accent", "dyn", [P("db", 3, .5, 12, "dB", "加重量")], need="touch", alias="acc 重音 >", doc="重音：力度加强，头部突出")
def _(e, a, c):
    for x in e[:1]:
        x.vel *= 10 ** (a["db"] / 40)
        x.gain = _add(x.gain, _c((0, a["db"] / 2), (min(.12, x.dur), 0)))
    return e


@art("marcato", "dyn", [P("db", 5, 1, 14, "dB", "加重量"), P("ratio", .75, .3, 1, "", "时值比")], need="touch", alias="marc 强调音 ^", doc="强重音并略断")
def _(e, a, c):
    if len(e) == 1: _len(e, c, a["ratio"])
    e[0].vel *= 10 ** (a["db"] / 40); e[0].gain = _add(e[0].gain, _c((0, a["db"] / 2), (min(.15, e[0].dur), 0))); return e


@art("sfz", "dyn", [P("db", 7, 1, 18, "dB", "突强量"), P("ms", 180, 20, 1000, "ms", "回落时间")], need="touch", alias="sforzando sf 突强", doc="突强后落回原力度（衰减乐器上就是重重一击）")
def _(e, a, c):
    if not c.sus: e[0].vel *= 10 ** (a["db"] / 22); return e
    e[0].vel *= 10 ** (a["db"] / 50); _gain(e, c, _c((0, a["db"] * .6), (a["ms"] / 3000, a["db"] * .6), (a["ms"] / 1000, 0))); return e


@art("fp", "dyn", [P("db", 10, 2, 24, "dB", "落差"), P("ms", 120, 20, 1000, "ms", "落下时间")], need="touch", alias="forte_piano sfp 强后即弱", doc="强起立刻变弱并保持弱（钢琴等衰减乐器上只有强起，后面的弱由后面的音来奏）")
def _(e, a, c):
    e[0].vel *= 1.12
    if not c.sus: return e
    _gain(e, c, _c((0, 1), (a["ms"] / 3000, 1), (a["ms"] / 1000, -a["db"]))); return e


@art("swell", "dyn", [P("db", 8, 1, 30, "dB", "起伏量"), P("peak", .6, .05, .95, "", "峰值位置")], need="shape", slot="shape", alias="messa_di_voce 渐强渐弱 鼓起", doc="一个音内先强后弱")
def _(e, a, c):
    d = _span(e); _gain(e, c, _c(*_ease(0, d * a["peak"], -a["db"], 0), *_ease(d * a["peak"], d, 0, -a["db"])))
    _bri(e, _c((0, -.2), (d * a["peak"], .1), (d, -.2))); return e


@art("cresc", "dyn", [P("db", 8, .5, 40, "dB", "从低多少开始")], need="shape", slot="shape", alias="crescendo 渐强 <", doc="音内渐强到原力度")
def _(e, a, c): d = _span(e); _gain(e, c, _c((0, -a["db"]), (d, 0))); return e


@art("dim", "dyn", [P("db", 8, .5, 40, "dB", "落到低多少")], need="shape", slot="shape", alias="diminuendo decresc 渐弱", doc="音内从原力度渐弱")
def _(e, a, c): d = _span(e); _gain(e, c, _c((0, 0), (d, -a["db"]))); return e


@art("ghost", "dyn", [P("scale", .35, .05, .8, "", "力度倍数")], need="touch", alias="ghost_note 幽灵音 鬼音", doc="几乎听不见的填充音")
def _(e, a, c):
    for x in e: x.vel *= a["scale"]
    _bri(e, -.25); return e


# ───────────────────────── ARTS：音色 ─────────────────────────
def _tone(name, bright, db, vel=1.0, ratio=None, decay=None, fam=(), alias="", doc="", only=""):
    """音色类演奏法：标签 + 明暗/电平/时值/衰减近似"""
    def fn(e, a, c):
        k = a["amount"]; real = _rec(c, name)          # 音源里有真采样就直接用，不再叠一层近似
        for x in e:
            if ratio and len(e) == 1: x.dur = min(x.dur, max(.03, c.full * (1 + (ratio - 1) * k)))
            x.vel *= 1 + (vel - 1) * k
            if real: x.art = name; continue
            g = _c((0, db * k)) if not decay else _c((0, db * k), (.03, db * k), (decay, db * k - 30 * k))
            x.gain = _add(x.gain, g)
            x.bright = _add(x.bright, _c((0, bright * k)))
            x.art = name
        return e
    art(name, "tone", [P("amount", 1, .1, 1, "", "程度")], fam, alias, doc, only=only)(fn)


_MUTES = {  # 名: (明暗, 电平 dB)。弱音器把低频切掉的（直式、哈蒙、手塞）听起来更尖更薄，把高频吸掉的（杯式、桶式）更柔
    "straight": (.30, -4), "cup": (-.40, -5), "harmon": (.45, -8), "plunger": (-.45, -4), "bucket": (-.55, -5), "stopped": (.45, -4), "sord": (-.45, -4), "damp": (-.55, -3)}


@art("mute", "tone", [P("kind", "auto", ("auto", "straight", "cup", "harmon", "plunger", "bucket", "stopped"), doc="铜管用哪种：直式、杯式、哈蒙、皮碗、桶式、圆号手塞；自动=铜管直式"), P("amount", 1, .1, 1, "", "程度")],
     ("brass", "bowed", "plucked", "bass", "drums", "timpani"), "con_sord 弱音器 闷音 加弱音器", "弱音器：铜管直式更尖更薄、杯式才变柔；弓弦夹码变暗变柔；弹拨与鼓是用手或布闷住", slot="mute")
def _(e, a, c):
    kd = a["kind"]
    if kd != "auto" and c.fam != "brass": raise PerformError(f"mute 的 {kd} 是铜管弱音器；{c.inst.zh}直接写 mute")
    if kd == "auto": kd = {"brass": "straight", "bowed": "sord"}.get(c.fam, "damp")
    if kd == "stopped" and c.inst.gm >= 0 and "圆号" not in c.inst.zh: raise PerformError(f"阻塞音（stopped）只有圆号能用手塞出来；{c.inst.zh}写 mute straight 或 cup")
    b, db = _MUTES[kd]; real = c.inst.gm == 59 or _rec(c, "mute") and kd in ("straight", "harmon", "damp")      # 小号、清音电吉他有弱音的真采样
    own = next((n for n in (f"mute_{kd}", "mute" if kd in ("straight", "damp", "sord") else "") if n in c.inst.arts), None)      # 录音包里这种弱音器自己的录音：短音也用它（没有“加了弱音器的短吐”这种录音）
    if own: _tag(e, own); return e
    for x in e:
        x.gain = _add(x.gain, _c((0, (0 if real else db) * a["amount"]))); x.bright = _add(x.bright, _c((0, (0 if real else b) * a["amount"])))
        if x.art is None: x.art = "mute" if real or c.fam in ("plucked", "bass", "drums", "timpani") else f"mute_{kd}"
    return e


@art("harmonic", "tone", [P("partial", 2, 2, 8, "", "第几泛音：2=高八度 3=高十二度 4=高两个八度")], STR, "harm flageolet 泛音 自然泛音", "泛音：写的是按弦（或空弦）的音，响的是它的第几泛音；人工四度泛音写 4；清而弱")
def _(e, a, c):
    if a["partial"] != int(a["partial"]): raise PerformError(f"harmonic 的 partial 要整数，收到 {a['partial']:g}")
    for x in e:
        x.pitch = x.pitch + [[0, 12 * np.log2(a["partial"])]]; x.gain = _add(x.gain, _c((0, -5))); x.bright = _add(x.bright, _c((0, -.35))); x.art = "harmonic"
    return e


_tone("palm", -.5, -2, ratio=.6, decay=.35, fam=("plucked", "bass"), alias="palm_mute pm 手掌闷音", doc="手掌闷音：暗、快衰减")
_tone("pizz", -.1, 0, ratio=.9, decay=.55, fam=("bowed",), alias="pizzicato 拨奏 拨弦", doc="弓弦乐器改用手指拨，约半秒衰尽")
_tone("snap_pizz", .5, 3, vel=1.3, ratio=.9, decay=.5, fam=("bowed", "bass"), alias="bartok_pizz 巴托克拨弦 崩弦", doc="拨弦打到指板，带啪声")
_tone("col_legno", .35, -6, ratio=.3, decay=.12, fam=("bowed",), alias="弓杆击弦", doc="弓杆敲弦，干而短")
_tone("sul_pont", .7, -2, fam=("bowed",), alias="ponticello 近马奏法 靠码", doc="近马：刺、泛音多")
_tone("sul_tasto", -.45, -2, fam=("bowed",), alias="flautando 指板上奏 近指板", doc="近指板：柔而空")
_tone("dead", -.8, -6, ratio=.15, decay=.08, fam=("plucked", "bass", "drums"), alias="dead_note 死音 消音", doc="只有击打声没有音高感")
_tone("slap", .45, 2, vel=1.2, ratio=.7, fam=("bass", "plucked"), alias="拍弦 拇指击弦", doc="拇指击弦，亮而冲")
_tone("pop", .65, 3, vel=1.25, ratio=.5, fam=("bass", "plucked"), alias="勾拍", doc="贝斯拍勾弦的“勾”：手指勾起弦弹回，最亮最短")
_tone("slap_tongue", .25, 1, vel=1.1, ratio=.3, decay=.14, fam=("winds",), alias="拨舌 拍舌 slaptongue", doc="舌头吸住哨片猛地弹开，短促带一声“啪”，像拨弦；低音区最清楚", only="soprano_sax alto_sax tenor_sax baritone_sax clarinet bass_clarinet")
_tone("una_corda", -.28, -3, vel=.9, fam=("keys",), alias="柔音踏板 弱音踏板", doc="钢琴左踏板：暗而软")
_tone("pdlt", .35, -2, fam=("plucked",), alias="近共鸣板", doc="竖琴近共鸣板拨：干、硬、像吉他", only="harp konghou kora")
_tone("hard_mallet", .35, 0, fam=("mallet", "timpani"), alias="硬槌", doc="硬槌：起音清、泛音多")
_tone("soft_mallet", -.40, -1, fam=("mallet", "timpani"), alias="软槌", doc="软槌：起音糊、只剩基音")
_tone("breathy", -.35, -3, vel=.8, fam=("voice", "choir", "winds"), alias="气声 气音", doc="气声：软、暗、气息多")


@art("string", "tone", [P("n", 1, 1, 7, "", "第几弦：1 = 最高的那根。小提琴 4 = G 弦，二胡 1 = 外弦、2 = 内弦")], ("bowed", "plucked", "bass"), "sul 指定弦", "指定在哪一根弦上奏：同一个音放到低一根的弦上，把位高、弦粗，声音更厚更暗；谱上印 sul G、内弦", slot="string")
def _(e, a, c):
    st = sorted(getattr(c.inst, "strings", ()) or (), reverse=True); k = int(a["n"]); up = c.midi - st[k - 1] if k <= len(st) else 5
    _bri(e, -float(np.clip(.03 * up, .03, .45))); return e


@art("falsetto", "tone", [P("amount", 1, .1, 1, "", "程度")], ("voice",), "假声 小嗓", "假声：清、弱、泛音少，起音带一点翻上来")
def _(e, a, c):
    k = a["amount"]; _bri(e, -.45 * k); _gain(e, c, _c((0, -8 * k), (.06, -3 * k)))
    e[0].pitch = _add(e[0].pitch, _c(*_ease(0, .05, -1.2 * k, 0))); _tag(e, "falsetto"); return e


@art("growl", "tone", [P("rate", 32, 15, 80, "Hz", "粗糙频率"), P("db", 6, 1, 15, "dB", "调制深度")], ("voice", "brass", "winds", "synth"), "咆哮 嘶吼 吼音", "喉音咆哮：快速幅度粗糙＋变亮")
def _(e, a, c):
    for x in e:
        x.gain = _add(x.gain, _osc(x.dur, a["rate"], a["db"] / 2, 0, .06, c.rng, .15, bias=-1, n=6)); x.vel *= 1.1
        x.pitch = _add(x.pitch, _osc(x.dur, a["rate"], .12, 0, .06, c.rng, .15, n=6))
    _bri(e, .35); _tag(e, "growl"); return e


@art("flutter", "tone", [P("rate", 27, 20, 50, "Hz", "打舌频率"), P("db", 9, 2, 20, "dB", "深度")], ("winds", "brass"), "flutter_tongue 花舌 flz", "花舌：R 音打舌造成的快速断续")
def _(e, a, c):
    for x in e: x.gain = _add(x.gain, _osc(x.dur, a["rate"], a["db"] / 2, .02, .05, c.rng, .06, bias=-1, n=6))
    _bri(e, .1); _tag(e, "flutter"); return e


@art("reverse", "dyn", [P("db", 40, 10, 60, "dB", "起始低多少")], (), "倒放 反向", "反向包络：从无声涨到最响再切断（音频处理效果，什么音源都行）", slot="shape")
def _(e, a, c): d = _span(e); _gain(e, c, _c((0, -a["db"]), (d * .5, -a["db"] * .35), (d * .97, 0), (d, 0))); _bri(e, _c((0, -.5), (d, .2))); _tag(e, "reverse"); return e


# ───────────────────────── ARTS：装饰（拆音/阶梯音高） ─────────────────────────
def _orn(e, c, semis, unit, vels=None):
    """拍上装饰：前几个音各占 unit 秒，最后一个占余下"""
    d = e[-1].dur
    k = len(semis) - 1
    u = min(unit, d * .75 / k)
    return _seq(e, c, [(i * u, u if i < k else d - k * u, s, (vels[i] if vels else 1.0)) for i, s in enumerate(semis)])


_SEMI = lambda d="": P("semi", None, -12, 12, "半音", d or "自动=调内邻音")


@art("trill", "split", [P("semi", None, .5, 3, "半音", "自动=调内上邻音；再大就不是颤音，写 finger_tremolo"), P("rate", 13, 4, 24, "音/秒", "换音速率"), P("start", "main", ("main", "upper"), doc="从哪个音起")], alias="tr 颤音装饰 音级颤音", doc="与上邻音快速交替；略由慢到快。巴洛克与古典前期从上邻音起（start=upper）")
def _(e, a, c):
    up = _nbr(c, 1, a["semi"]); d = e[-1].dur
    n = max(3, int(round(d * a["rate"])))
    if a["start"] == "main" and n % 2 == 0: n += 1
    if a["start"] == "upper" and n % 2: n += 1
    w = np.interp(np.arange(n), [0, max(1, min(n - 1, 5))], [1.35, 1.0]); w = w / w.sum() * d
    t = np.concatenate([[0], np.cumsum(w)[:-1]])
    first = 0 if a["start"] == "main" else 1
    return _seq(e, c, [(t[i], w[i], up if (i + first) % 2 else 0, 1 if i == 0 else .85) for i in range(n)], trans=.012, bump=.8)


@art("finger_tremolo", "split", [P("semi", 4, 3, 12, "半音", "与上方几半音交替"), P("rate", 12, 4, 20, "音/秒", "换音速率")], alias="指震音 双音震音", doc="两个相隔三度以上的音快速交替（弓弦同弦最多四半音左右，键盘可到八度）")
def _(e, a, c):
    d = e[-1].dur; k = max(2, int(round(d * a["rate"]))); st = d / k
    return _seq(e, c, [(i * st, st, a["semi"] if i % 2 else 0, 1 if i == 0 else .85) for i in range(k)], trans=.012, bump=.8)


@art("mordent_up", "split", [_SEMI("自动=上邻音"), P("ms", 65, 25, 200, "ms", "每个装饰音")], alias="上波音 顺波音 upper_mordent pralltriller", doc="本音–上邻–本音")
def _(e, a, c): return _orn(e, c, [0, _nbr(c, 1, a["semi"]), 0], a["ms"] / 1000, [1.05, .85, .95])


@art("mordent_down", "split", [_SEMI("自动=下邻音"), P("ms", 65, 25, 200, "ms", "每个装饰音")], alias="下波音 逆波音 lower_mordent", doc="本音–下邻–本音")
def _(e, a, c): return _orn(e, c, [0, _nbr(c, -1, a["semi"]), 0], a["ms"] / 1000, [1.05, .85, .95])


@art("turn_up", "split", [P("ms", 85, 30, 300, "ms", "每个装饰音")], alias="顺回音 回音 gruppetto", doc="上邻–本音–下邻–本音")
def _(e, a, c): return _orn(e, c, [_nbr(c, 1), 0, _nbr(c, -1), 0], a["ms"] / 1000, [1.05, .9, .88, .95])


@art("turn_down", "split", [P("ms", 85, 30, 300, "ms", "每个装饰音")], alias="逆回音", doc="下邻–本音–上邻–本音")
def _(e, a, c): return _orn(e, c, [_nbr(c, -1), 0, _nbr(c, 1), 0], a["ms"] / 1000, [1.05, .9, .88, .95])


@art("grace", "split", [P("semi", None, -24, 24, "半音", "自动=上邻音；up、down=调内上、下邻音；多个写列表 [-2,-1]", ("up", "down")), P("ms", 55, 15, 200, "ms", "每个装饰音")], alias="acciaccatura 短倚音 前倚音", doc="短倚音：抢在拍前，主音仍落在拍上（笛箫叠音=上邻，打音=下邻）")
def _(e, a, c):
    s = [_nbr(c, -1) if x == "down" else _nbr(c, 1) if x in ("up", None) else x for x in (a["semi"] if isinstance(a["semi"], list) else [a["semi"]])]
    k = len(s); u = lead("grace", a, c.room) / k
    return _seq(e, c, [(-(k - i) * u, u, x, .8) for i, x in enumerate(s)] + [(0, e[-1].dur, 0, 1 if not c.tie else 1.25)])


@art("zengyin", "split", [_SEMI("自动=上邻音"), P("ms", 70, 25, 200, "ms", "尾音多长")], ("winds", "voice", "bowed", "plucked"), "赠音 后倚音 尾音点 nachschlag", "音快结束时带出一个很短很轻的邻音（笛子赠音）")
def _(e, a, c):
    d = e[-1].dur; u = min(a["ms"] / 1000, d * .3); return _seq(e, c, [(0, d - u, 0, 1), (d - u, u, _nbr(c, 1, a["semi"]), .5)], bump=-2)


@art("appoggiatura", "split", [_SEMI("自动=上邻音"), P("frac", None, .1, .8, "", "占主音时值；自动=二分的音占一半，附点音占三分之二")], alias="长倚音", doc="长倚音：落在拍上、占去主音一部分、比主音重")
def _(e, a, c):
    x = c.beats * 64 / 3; dot = abs(x - round(x)) < 1e-3 and _even(c.beats)             # 附点音：能三等分，又落在二分网格上
    d = e[-1].dur; f = d * (a["frac"] or (2 / 3 if dot else .5))
    e = _seq(e, c, [(0, f, _nbr(c, 1, a["semi"]), 1.1), (f, d - f, 0, .82)], trans=.03, bump=0)
    if c.tie: _gain(e, c, _c((0, 1), (f, 0), (f + .1, -2)))
    return e


@art("hammer", "split", [P("semi", -2, -12, -.5, "半音", "先弹的低音"), P("frac", .25, .03, .8, "", "低音占比")], ("plucked", "bass"), "hammer_on 击弦 捶弦 打弦", "击弦：先弹低音，左手锤上主音")
def _(e, a, c): d = e[-1].dur; f = d * a["frac"]; return _seq(e, c, [(0, f, a["semi"], 1), (f, d - f, 0, .8)], trans=.004, bump=-1)


@art("pull", "split", [P("semi", 2, .5, 12, "半音", "先弹的高音"), P("frac", .25, .03, .8, "", "高音占比")], ("plucked", "bass"), "pull_off 带起 左手勾弦", "勾弦：先弹高音，左手勾出主音")
def _(e, a, c): d = e[-1].dur; f = d * a["frac"]; return _seq(e, c, [(0, f, a["semi"], 1), (f, d - f, 0, .75)], trans=.004, bump=-1)


@art("tap", "split", [P("semi", 12, 1, 24, "半音", "点弦高音"), P("frac", .33, .05, .8, "", "高音占比")], ("plucked", "bass"), "tapping 点弦", "右手点高音再勾回主音")
def _(e, a, c): d = e[-1].dur; f = d * a["frac"]; r = _seq(e, c, [(0, f, a["semi"], .9), (f, d - f, 0, .8)], trans=.004, bump=-1); _tag(r, "tap"); return r


@art("flam", "split", [P("ms", 28, 8, 80, "ms", "提前量")], ("drums", "mallet", "plucked", "timpani"), "双打 前打", "主击前一个轻击")
def _(e, a, c): u = a["ms"] / 1000; return _hits(e, [-u, 0], [u, e[-1].dur], [.45, 1])


@art("drag", "split", [P("ms", 32, 12, 80, "ms", "两轻击间隔")], ("drums", "timpani"), "ruff 拖击", "主击前两个轻击")
def _(e, a, c): u = a["ms"] / 1000; return _hits(e, [-2 * u, -u, 0], [u, u, e[-1].dur], [.35, .4, 1])


@art("tremolo", "split", [P("rate", None, 2, 32, "次/秒", "自动=每拍 8 次上下取 9..15"), P("db", 7, 1, 24, "dB", "持续乐器的起伏深度")], alias="trem 震音", doc="同音快速反复：弹拨/键盘/打击重新起音；弓弦、管、合成用音内起伏")
def _(e, a, c):
    if a["rate"] is None and "tremolo" in c.inst.arts and c.full > .3: _tag(e, "tremolo"); return e          # 有真的震音录音；写明了每秒几次的，照写的算
    r = a["rate"] or next((x / c.spb for x in (8, 6, 4, 12, 3) if 9 <= x / c.spb <= 15), 12)
    if c.inst.sustain: return _am(e, c, r, a["db"])
    return _stream(e, c, r, [1, .82])


def _am(e, c, rate, db):
    """逐次运弓的起伏：每次强弱不同，变向处瞬间变弱"""
    x = e[-1]; n = max(2, int(round(x.dur * rate))); st = x.dur / n; w = min(1, c.h * 2)
    pk = c.rng.normal(0, 1.0 * w, n); j = np.clip(c.rng.normal(0, .06 * w, n), -.2, .2); j[0] = 0
    pts = []
    for i in range(n): pts += [((i + j[i]) * st, -db + pk[i]), ((i + j[i] + .35) * st, pk[i]), ((i + .75) * st, pk[i] - db * .25)]
    x.gain = _add(x.gain, _c(*pts)); return e


@art("chan", "split", [P("rate", 13, 6, 24, "次/秒", "运弓速率"), P("db", 8, 2, 20, "dB", "每弓起伏")], ("bowed",), "bow_tremolo 颤弓 抖弓", "弓尖快速来回：每弓强弱不一")
def _(e, a, c):
    if a["rate"] == 13 and "tremolo" in c.inst.arts: _tag(e, "tremolo"); return e
    r = _am(e, c, a["rate"], a["db"]); _tag(r, "tremolo"); return r


@art("roll", "split", [P("rate", 16, 6, 40, "击/秒", "击速"), P("shape", "flat", ("flat", "cresc", "dim", "swell"), doc="力度走向")], ("drums", "mallet", "plucked", "keys", "timpani"), "滚奏 滚击 轮鼓", "双手交替密击填满时值")
def _(e, a, c):
    real = a["rate"] == 16 and _rec(c, "roll") and c.full > .3                    # 有真的滚奏录音（定音鼓、悬挂镲、三角铁、铃鼓）：照样一击一击写出来（MIDI、对账、渐强都靠它），发声时整串换成那一条录音；写明击速的照写的算
    e = _stream(e, c, a["rate"], [.8, .7], legato=1.0); x = np.linspace(0, 1, len(e))
    k = {"flat": np.ones_like(x), "cresc": .35 + .85 * x, "dim": 1.2 - .85 * x, "swell": .45 + .75 * np.sin(np.pi * x)}[a["shape"]]
    for y, m in zip(e, k): y.vel *= m
    if real: _tag(e, "roll")
    return e


@art("buzz", "split", [P("rate", 32, 20, 50, "击/秒", "弹跳密度")], ("drums",), "press_roll 压滚", "压滚：槌在鼓皮上自由弹跳成嘶声")
def _(e, a, c): return _stream(e, c, a["rate"], [.5, .4, .32, .45, .36], jitter=.12)


@art("lunzhi", "split", [P("rate", 12, 5, 24, "音/秒", "出音速率")], ("plucked",), "轮指 轮 琵琶轮指", "轮指：五指依次弹出，每五音一轮、大指略重", only="pipa zhongruan daruan xiaoruan liuqin sanxian guzheng")
def _(e, a, c): r = _stream(e, c, a["rate"], [.95, .84, .88, .8, .9], jitter=.05); _tag(r, "lunzhi"); return r


@art("yaozhi", "split", [P("rate", 15, 6, 28, "音/秒", "摇速")], ("plucked",), "摇指 摇 长摇", "古筝摇指：大指来回托劈，一重一轻，开头略疏、随即变密", only="guzheng koto konghou")
def _(e, a, c): r = _stream(e, c, a["rate"], [.92, .78], jitter=.04, accel=1.5); _tag(r, "yaozhi"); return r


@art("ratchet", "split", [P("n", 4, 2, 32, "次", "切几下"), P("shape", "flat", ("flat", "up", "down", "alt"), doc="力度走向"), P("gate", .8, .1, 1, "", "每下时值比")], (), "切分重复 连击 棘轮", "把一个音等分成 n 个重复（trap 踩镲、模块合成器）")
def _(e, a, c):
    n = int(a["n"]); st = e[-1].dur / n; x = np.linspace(0, 1, n)
    v = {"flat": np.ones(n), "up": .5 + .5 * x, "down": 1 - .5 * x, "alt": np.where(np.arange(n) % 2, .7, 1)}[a["shape"]]
    return _hits(e, np.arange(n) * st, [st * a["gate"]] * n, v)


@art("stutter", "split", [P("n", 6, 2, 32, "次", "重复次数"), P("accel", 1.5, .25, 4, "", "首尾间隔比，>1 越来越快"), P("gate", .6, .1, 1, "", "每下时值比")], (), "口吃 结巴 卡顿", "间隔逐渐变密（或变疏）的重复，切得干脆")
def _(e, a, c):
    n = int(a["n"]); w = np.geomspace(a["accel"], 1, n); w = w / w.sum() * e[-1].dur
    return _hits(e, np.concatenate([[0], np.cumsum(w)[:-1]]), w * a["gate"], [1] * n)


@art("hua", "split", [P("semi", -12, -48, 48, "半音", "从哪里跑来"), P("ms", 320, 40, 3000, "ms", "跑多久"), P("mode", "key", ("key", "penta", "chrom", "white"), doc="经过的音")], ("plucked", "keys", "harpsichord", "organ", "mallet", "bowed"), "gliss glissando 历音 刮奏 花指 滑奏", "刮奏/历音：拍前按音阶一路跑进主音，渐快渐强")
def _(e, a, c): return _run_in(e, c, a["semi"], lead("hua", {"ms": a["ms"]}, c.room), a["mode"])


def _penta(key, m):
    """本调的五声：调本来就是五声就用它；大调类以主音为宫，小调类以主音上小三度为宫；没有调时以本音为宫"""
    ks = _pcs(key); gong = lambda r: {int(round(r + x)) % 12 for x in (0, 2, 4, 7, 9)}
    if not ks: return gong(m)
    if len(ks) == 5: return ks
    t = getattr(key, "tonic_pc", None)
    if t is None and callable(getattr(key, "pitch", None)): t = key.pitch(1)
    return next((g for g in (gong((t or 0) + d) for d in (0, 3, 10, 5, 7, 2)) if g <= ks), gong(t if t is not None else m))


@art("rip", "split", [P("ms", 260, 60, 1500, "ms", "跑多久"), P("k", 12, 8, 16, "", "主音当第几泛音，越大经过的音越密")], ("brass",), "上冲音 冲音", "铜管上冲：沿同一泛音列（不是音阶）一口气冲进主音，圆号最典型")
def _(e, a, c):
    k = int(a["k"]); q = list(range(max(4, k // 2), k)); T = lead("rip", a, c.room); w = np.linspace(1.2, .8, len(q)); w = w / w.sum() * T; t = np.cumsum(w) - w - T
    return _seq(e, c, [(float(t[i]), float(w[i]), 12 * np.log2(p / k), .5 + .3 * i / len(q)) for i, p in enumerate(q)] + [(0, e[-1].dur, 0, 1.25)], trans=.008, bump=1)


def _run_in(e, c, semi, sec, mode="key"):
    ks = _pcs(c.key); m = int(round(c.midi)); d = 1 if semi < 0 else -1
    pcs = {"chrom": set(range(12)), "white": {0, 2, 4, 5, 7, 9, 11}, "key": ks or {0, 2, 4, 5, 7, 9, 11}}.get(mode)
    if mode == "penta": pcs = _penta(c.key, m)
    off = [s for s in range(int(round(semi)), 0, d) if (m + s) % 12 in pcs] or [int(round(semi))]
    k = len(off); w = np.linspace(1.3, .8, k); w = w / w.sum() * sec; t = -sec + np.concatenate([[0], np.cumsum(w)[:-1]])
    M = e[-1]
    run = [replace(M, t=M.t + t[i], dur=float(w[i]) + .06, pitch=_c((0, m + off[i])), vel=M.vel * (.5 + .35 * i / k), gain=None, bright=None,
                   tie=False, p=dict(M.p)) for i in range(k)]
    M.tie = False
    return run + e


def lead(name, a, room=9.0):
    """短倚音、上冲音、刮奏抢在拍前几秒，主音仍落在拍上；room 是离前一个起音几秒，前一个音至少留三成。演奏和对账都用这一个算法"""
    return min((len(a["semi"]) if isinstance(a.get("semi"), list) else 1) * a["ms"] / 1000, .7 * room) if name in ("grace", "rip", "hua") else 0.0


def spread(name, a, k, n):
    """琶音、扫弦：和弦里从低到高第 k 个音（0 起，共 n 个）写明比拍点晚几秒，负的是抢在拍前。演奏和对账都用这一个算法"""
    if name == "strum": return a["ms"] / 1000 * (k if a["dir"] == "down" else n - 1 - k) / max(1, n - 1)
    return ((n - 1 - k if a["dir"] == "down" else k) - a["early"] * (n - 1)) * a["ms"] / 1000


@art("arp", "split", [P("dir", "up", ("up", "down", "updown"), doc="方向"), P("ms", 55, 5, 500, "ms", "每音间隔"), P("early", 0, 0, 1, "", "1=全部抢在拍前，0=从拍上开始")], ("keys", "plucked", "mallet", "bowed", "synth", "organ", "harpsichord", "bellows"), "arpeggio 琶音 琶奏", "和弦由低到高（或反向）依次弹出，各音一直保持")
def _(e, a, c):
    n = c.nstack; i = c.stack if a["dir"] != "down" else n - 1 - c.stack
    if a["dir"] == "updown": i = c.stack
    x = e[0]; s = min(spread("arp", a, c.stack, n), x.dur * .8); x.t += s; x.dur -= s; x.vel *= .9 + .1 * (i + 1) / n
    if n == 1: warnings.warn("arp 写在单音上没有效果：需要和弦（多个 SNote 同一 beat）")
    if a["dir"] == "updown" and c.stack < n - 1:     # 上去再下来：非最高音各再弹一次
        t2 = (2 * (n - 1) - c.stack) * a["ms"] / 1000 - s
        if t2 < x.dur * .9: return [replace(x, dur=t2, p=dict(x.p)), replace(x, t=x.t + t2, dur=x.dur - t2, vel=x.vel * .85, p=dict(x.p))]
    return e


@art("strum", "split", [P("dir", "down", ("down", "up"), doc="down=低音弦先"), P("ms", 38, 3, 400, "ms", "从第一根到最后一根"), P("tilt", .25, 0, .8, "", "后到的弦轻多少")], ("plucked", "keys", "bowed"), "扫弦 扫", "扫弦：整个和弦在给定毫秒内扫过；down 低到高，up 高到低且更亮")
def _(e, a, c):
    n = c.nstack; i = c.stack if a["dir"] == "down" else n - 1 - c.stack; f = i / max(1, n - 1)
    x = e[0]; s = min(spread("strum", a, c.stack, n), x.dur * .8); x.t += s; x.dur -= s; x.vel *= 1 - a["tilt"] * f
    if a["dir"] == "up": x.vel *= .9; _bri(e, .12)
    if n == 1: warnings.warn("strum 写在单音上没有效果：需要和弦（多个 SNote 同一 beat）")
    return e


@art("rake", "split", [P("n", 3, 1, 6, "弦", "先扫过几根闷弦"), P("ms", 22, 8, 80, "ms", "弦间隔")], ("plucked", "bass"), "扫闷弦 耙弦", "先扫过几根闷住的低弦，再到主音")
def _(e, a, c):
    if c.stack: return e
    n = int(a["n"]); u = a["ms"] / 1000; M = e[-1]
    g = [replace(M, t=M.t - (n - i) * u, dur=.03, pitch=M.pitch[:1] - [[0, 5 * (n - i)]], vel=M.vel * (.3 + .08 * i), gain=_c((0, -2), (.03, -30)),
                 bright=_c((0, -.7)), tie=False, p=dict(M.p), art="dead") for i in range(n)]
    M.tie = False
    return g + e


# ───────────────────────── ARTS：音高曲线 ─────────────────────────
def _pit(e, cv):
    e[-1].pitch = _add(e[-1].pitch, cv); return e


@art("slide_in", "pitch", need="bend", slot="in", params=[P("semi", -2, -24, 24, "半音", "负=从下，正=从上"), P("ms", 110, 10, 2000, "ms", "滑多久")], alias="滑入 上滑音 绰", doc="从别处滑入主音")
def _(e, a, c): return _pit(e, _c(*_ease(0, min(a["ms"] / 1000, e[-1].dur * .8), a["semi"], 0)))


@art("zhu", "pitch", need="bend", slot="in", params=[P("semi", 2, .25, 12, "半音", "从高多少"), P("ms", 140, 10, 2000, "ms", "滑多久")], alias="注 下滑音 plop 从上滑入", doc="从上方滑下到主音（古琴“注”、铜管 plop）")
def _(e, a, c): return _pit(e, _c(*_ease(0, min(a["ms"] / 1000, e[-1].dur * .8), a["semi"], 0)))


@art("scoop", "pitch", [P("semi", 1, .1, 5, "半音", "低多少"), P("ms", 130, 20, 800, "ms", "多久到位")], ("voice", "winds", "brass", "bowed", "plucked", "bass", "synth", "choir", "bellows"), "舀 兜音 抄音", "起音偏低、先停一下再兜上来", need="bend", slot="in")
def _(e, a, c): T = min(a["ms"] / 1000, e[-1].dur * .8); return _pit(e, _c((0, -a["semi"]), *_ease(T * .3, T, -a["semi"], 0)))


@art("fall", "pitch", need="bend", slot="out", params=[P("semi", 5, .5, 24, "半音", "落多少"), P("ms", 260, 30, 2000, "ms", "落多久")], alias="fall_off 坠音 跌落", doc="音尾向下坠并消失")
def _(e, a, c):
    x = e[-1]; T = min(a["ms"] / 1000, x.dur * .7); y = np.linspace(0, 1, 7)
    x.gain = _add(x.gain, _c((0, 0), (x.dur - T, 0), (x.dur, -16))); return _pit(e, _c((0, 0), *[(x.dur - T + T * k, -a["semi"] * k ** 1.6) for k in y]))


@art("doit", "pitch", need="bend", slot="out", params=[P("semi", 5, .5, 24, "半音", "扬多少"), P("ms", 260, 30, 2000, "ms", "扬多久")], alias="lift 上扬尾音 扬音", doc="音尾向上甩并消失")
def _(e, a, c):
    x = e[-1]; T = min(a["ms"] / 1000, x.dur * .7); y = np.linspace(0, 1, 7)
    x.gain = _add(x.gain, _c((0, 0), (x.dur - T, 0), (x.dur, -14))); return _pit(e, _c((0, 0), *[(x.dur - T + T * k, a["semi"] * k ** 1.6) for k in y]))


@art("bend", "pitch", [P("pts", None, -24, 24, "", "一个数=推到几半音；成对数=(时值位置0..1, 半音)…")], alias="推弦 弯音 按音", doc="推弦/任意弯音曲线：bend(2) 或 bend(0,0, .3,2, .7,2, 1,0)；默认 2", variadic=True, need="bend")
def _(e, a, c):
    p = a["pts"] or [2.0]; d = e[-1].dur
    if len(p) == 1: return _pit(e, _c((0, 0), *_ease(min(.03, d * .05), min(.22, d * .35), 0, p[0])))
    if len(p) % 2: raise PerformError(f"bend 的曲线要成对写 (位置, 半音)，收到 {len(p)} 个数：{p}")
    q = [(p[i] * d, p[i + 1]) for i in range(0, len(p), 2)]
    if any(not 0 <= x <= 1 for x in p[::2]) or any(b[0] < a_[0] for a_, b in zip(q, q[1:])):
        raise PerformError(f"bend 的位置要在 0..1 且递增，收到 {p[::2]}")
    return _pit(e, _c(*q))


@art("prebend", "pitch", [P("semi", 2, .25, 12, "半音", "预推多少")], ("plucked", "bass", "synth"), "预推弦", "先推好再弹：全程保持高出的音高", need="bend")
def _(e, a, c): return _pit(e, _c((0, a["semi"])))


@art("release_bend", "pitch", [P("semi", 2, .25, 12, "半音", "从高多少放下"), P("at", .35, 0, .9, "", "何时开始放")], ("plucked", "bass", "synth"), "bend_release 放弦 回放", "从推高的音放回主音", need="bend")
def _(e, a, c): d = e[-1].dur; return _pit(e, _c((0, a["semi"]), *_ease(d * a["at"], min(d, d * a["at"] + max(.08, d * .2)), a["semi"], 0)))


@art("meend", "pitch", [P("semi", -4, -24, 24, "半音", "从哪里来"), P("frac", .6, .1, 1, "", "滑动占时值")], ("plucked", "bowed", "voice", "winds", "synth"), "慢滑 走手音 印度滑音", "长而慢的滑音，路上的音都听得见", need="bend", slot="in")
def _(e, a, c): d = e[-1].dur; return _pit(e, _c((0, a["semi"]), *_ease(d * .08, d * a["frac"], a["semi"], 0, 12)))


@art("vib", "pitch", [P("rate", None, 1, 12, "Hz", "自动=乐器默认"), P("depth", None, 1, 200, "cents", "单侧幅度"), P("delay", None, 0, 8, "s", "延迟"), P("side", "auto", ("auto", "both", "up"), doc="往哪边摇；自动=推弦、压弦的只往上，其余上下都摇")], alias="vibrato 揉弦 揉音 揉 气颤", doc="揉弦/颤音：延迟后逐渐张开", need="vib", slot="vib")
def _(e, a, c):
    v = c.prof.vib; r = a["rate"] or v[1] or 5.5; dp = a["depth"] or max(v[2], 20) * 1.3; dl = a["delay"] if a["delay"] is not None else (v[0] * .6)
    x = e[-1]; up = a["side"] == "up" or a["side"] == "auto" and _push(c.fam, c.inst)
    if (w := c.inst.vib) and a["side"] == "auto" and c.fam in ("winds", "brass", "bellows"):
        _breathe(x, a["rate"] or w[0], a["depth"] or w[1] * 1.5, min(dl, x.dur * .4), min(.25, x.dur * .3), c.rng, .08 * min(1, c.h * 2), w); return e
    return _pit(e, _osc(x.dur, r, dp / 100, min(dl, x.dur * .4), min(.25, x.dur * .3), c.rng, .08 * min(1, c.h * 2), bias=float(up)))


@art("breath", "flag", fam=("winds", "brass", "voice", "choir", "bowed", "bellows"), alias="换气 气口 呼吸", doc="这个音之后换一口气（弓弦是抬弓）：末尾让出一点时间，下一音重新起奏、算新的一句；谱上印换气号。小节线上的分句写 || 就行")
def _(e, a, c):
    for x in e[-1:]: x.dur = min(x.dur, max(c.full * .5, c.full - (c.prof.breath[0] or .12)))
    return e


@art("novib", "flag", slot="vib", alias="non_vib senza_vib 直音 不揉", doc="禁止默认颤音")
def _(e, a, c): return e


@art("shake", "pitch", [P("semi", 1.5, .5, 5, "半音", "上方幅度"), P("rate", 6, 3, 10, "Hz", "速率")], ("brass", "winds", "bowed", "voice", "plucked"), "唇颤 大抖", "铜管 shake：主音与上方之间的宽而快的抖动", need="vib", slot="vib")
def _(e, a, c): x = e[-1]; return _pit(e, _osc(x.dur, a["rate"], a["semi"] / 2, min(.12, x.dur * .2), .15, c.rng, .06, bias=1))


@art("gamak", "pitch", [P("semi", None, -5, 5, "半音", "自动=上邻音"), P("rate", 4.5, 1.5, 9, "Hz", "摇摆速率")], ("voice", "plucked", "bowed", "winds", "synth"), "gamaka 甘玛克 擞音 戏曲擞音 擞", "主音与邻音之间大幅来回摇，越摇越稳（印度 gamak、戏曲擞音）；一触即过的 kan 是倚音，写 grace", need="bend", slot="vib")
def _(e, a, c):
    x = e[-1]; s = _nbr(c, 1, a["semi"]); o = _osc(x.dur, a["rate"], s / 2, min(.05, x.dur * .1), .08, c.rng, .1, tail=x.dur * .35, bias=1); return _pit(e, o)


@art("yin", "pitch", [P("rate", 4.5, 2, 8, "Hz", "速率"), P("depth", 35, 5, 100, "cents", "幅度")], ("plucked", "bowed"), "吟 吟音", "古琴吟：小幅摇动，渐弱渐收", need="vib", slot="vib", only="guqin guzheng pipa")
def _(e, a, c): x = e[-1]; return _pit(e, _osc(x.dur, a["rate"], a["depth"] / 100, min(.1, x.dur * .15), .1, c.rng, .08, tail=x.dur * .6))


@art("nao", "pitch", [P("rate", 2.8, 1, 6, "Hz", "速率"), P("depth", 85, 20, 250, "cents", "幅度")], ("plucked", "bowed"), "猱 猱音", "古琴猱：大幅、偏慢、苍劲，主要向上方", need="vib", slot="vib", only="guqin")
def _(e, a, c): x = e[-1]; return _pit(e, _osc(x.dur, a["rate"], a["depth"] / 200, min(.1, x.dur * .15), .12, c.rng, .12, tail=x.dur * .4, bias=1))


@art("cry", "pitch", [P("semi", 1.2, .2, 4, "半音", "翻起幅度"), P("amount", 1, .1, 2, "", "程度")], ("voice", "bowed", "winds"), "哭腔 泣音 sob", "哭腔：音头翻一下掉下来，尾部抽动下坠并变弱", need="bend")
def _(e, a, c):
    x = e[-1]; d = x.dur; k = a["amount"]; s = a["semi"] * k; T = min(.16, d * .3)
    x.pitch = _add(x.pitch, _c((0, s * .5), (T * .35, s), *_ease(T * .45, T, s, -.15 * k), (d * .6, 0), (d, -.7 * k)))
    x.pitch = _add(x.pitch, _osc(d, 6.5, .28 * k, d * .45, .15, c.rng, .15))
    x.gain = _add(x.gain, _c((0, 0), (T * .4, 0), (T * .55, -7 * k), (T, 0), (d * .6, 0), (d, -6 * k))); _bri(e, -.1); _tag(e, "cry"); return e


# ───────────────────────── FEELS：律动 ─────────────────────────
@dataclass
class Feel:
    name: str
    swing: float = 1.0       # 长:短；2.0=三连音摇摆。0=随速度自动
    grid: float = .5         # 作用网格：.5=八分，.25=十六分
    off: tuple = ()          # 每个 16 分格的偏移，单位=拍（随速度伸缩）
    ms: tuple = ()           # 每个 16 分格的偏移，毫秒（不随速度）
    role: dict = field(default_factory=dict)        # 角色整体推拖，毫秒，正=拖
    role_swing: dict = field(default_factory=dict)  # 某些角色用不同的 swing
    vel: tuple = ()          # 每个 16 分格的力度倍数
    human: float = 1.0       # 对 human 的倍率
    flow: float = 0.0        # 全曲共同的松紧，秒：各轨随同一条曲线一起前后移动，不会互相错开
    beats: int = 0           # 只适用于每小节几拍的拍号（圆舞曲 3）；0 = 不限
    doc: str = ""
    src: str = "经验值"


_L = "laidback"
FEELS: dict[str, Feel] = {f.name: f for f in [
    Feel("straight", doc="平直，仅基本表情"),
    Feel("mechanical", human=0, doc="完全机械：关掉一切人性化", src="定义"),
    Feel("swing_light", 1.35, .5, doc="轻摇摆，约 57%"),
    Feel("swing_medium", 2.0, .5, vel=(1, .9, .9, .85) * 4, doc="标准三连音摇摆 2:1（66.7%）", src="三连音定义；中速爵士实测约在此处（Friberg & Sundström 2002）"),
    Feel("swing_hard", 3.0, .5, vel=(1, .85, .85, .8) * 4, doc="附点式硬摇摆 3:1", src="慢速爵士鼓手可达约 3:1 以上（Friberg & Sundström 2002）"),
    Feel("swing_auto", 0.0, .5, vel=(1, .9, .9, .85) * 4, doc="摇摆比随速度变：短音守住约 0.1 秒，150 bpm 以下 3:1，200 bpm 2:1，300 bpm 平均", src="中快速爵士鼓手的短音约恒为 100 ms（Friberg & Sundström 2002）"),
    Feel("shuffle", 2.0, .5, role={"snare": 4}, vel=(1.05, .8, .82, .8) * 4, doc="布鲁斯 shuffle：2:1，长短分明，正拍重"),
    Feel("laidback", 1.15, .25, role={"snare": 14, "lead": 18, "comp": 10, "bass": 8, "hat": 4}, doc="整体拖后：鼓底稳住，旋律最拖；另带十六分轻摇（1.15:1，约 53%），要平直写 laidback,swing=1"),
    Feel("dilla", 1.25, .25, ms=(0, 0, 4, 0) * 4, role={"kick": 14, "snare": -12, "bass": 18, "comp": 10}, role_swing={"hat": 1.0, "kick": 1.4}, vel=(1, .85, .95, .8) * 4,
         doc="醉步：踩镲平直、底鼓摇摆且拖、军鼓抢，几种时间叠在一起", src="做法依 Charnas《Dilla Time》(2022) 的描述，毫秒为经验值"),
    Feel("push", role={"snare": -6, "hat": -5, "lead": -10, "comp": -8, "bass": -6}, doc="整体抢前，紧张向前"),
    Feel("funk16", 1.18, .25, role={"snare": 5}, vel=(1.12, .78, .9, .82, 1, .78, .92, .86) * 2, doc="十六分放克：微摇（54%）、第一拍最重"),
    Feel("bossa", off=(0, -.012, -.014, -.018) * 4, vel=(.95, .85, .95, .9, 1, .85, .95, .9) * 2, doc="波萨诺瓦：柔而平，正拍稳、拍后的音略抢"),
    Feel("samba", off=(0, .010, -.030, -.045) * 4, vel=(.9, .75, .8, 1.05) * 4, doc="桑巴：每拍第三、四个十六分提前，第四个重", src="三、四格提前依 Naveda 等 2011、Gerischer 2006；幅度为经验值"),
    Feel("reggae", 1.3, .5, role={"comp": 8, "bass": 16, "snare": 6}, vel=(.85, .85, .95, .9, 1.1, .85, .95, .9) * 2, doc="雷鬼（按 130–170 计数）：切音所在的 2、4 拍重，八分轻摇约 57%，贝斯拖后"),
    Feel("trap", role={"snare": 4, "bass": 0}, vel=(1, .8, .9, .8) * 4, human=.5, doc="陷阱：网格近乎死准，靠踩镲力度与 ratchet"),
    Feel("house", 1.13, .25, role={"hat": 3}, vel=(1, .85, 1.08, .85) * 4, human=.5, doc="浩室：四踩稳，十六分约 53% 摇，反拍踩镲突出"),
    Feel("techno", role={}, vel=(1, .9, 1.03, .92) * 4, human=.25, doc="铁克诺：几乎机械"),
    Feel("dnb", 1.08, .25, role={"snare": -3, "hat": -3}, vel=(1, .8, .92, .85) * 4, human=.6, doc="鼓打贝斯：略抢，微摇"),
    Feel("waltz_viennese", off=(0, -.0225, -.045, -.0675, -.09, -.0725, -.055, -.0375, -.02, -.015, -.01, -.005), vel=(1.12, .9, .9, .9, .9, .85, .85, .85, .85, .85, .85, .85), beats=3,
         doc="维也纳圆舞曲：第二拍抢约 9% 拍，拍子里的音按比例挤紧、放宽，第一拍重；用于 3/4", src="“第一拍短、第二拍早”依 Bengtsson & Gabrielsson 的测量；幅度为经验值"),
    Feel("tango", off=(0, 0, 0, -.03) * 4, role={"bass": -3}, vel=(1.15, .85, .9, 1.02, 1.05, .85, .9, .95) * 2, doc="探戈：正拍咬实，拍前十六分（arrastre）略抢"),
    Feel("march", vel=(1.12, .85, .92, .85, 1, .85, .92, .85) * 2, human=.6, doc="进行曲：一三重，短音干净"),
    Feel("rubato", flow=.045, doc="自由速度：全曲随同一条松紧曲线前后移动约 ±0.1 秒，各轨始终对齐；要指定在哪里放慢，用 Song.tempo 写速度曲线"),
]}
FEEL_ALIAS = {"平直": "straight", "机械": "mechanical", "量化": "mechanical", "quantized": "mechanical", "轻摇摆": "swing_light", "摇摆": "swing_medium", "swing": "swing_medium",
              "硬摇摆": "swing_hard", "自动摇摆": "swing_auto", "爵士": "swing_auto", "拖后": _L, "lazy": _L, "醉步": "dilla", "drunk": "dilla", "抢前": "push", "放克": "funk16", "funk": "funk16",
              "波萨诺瓦": "bossa", "bossa_nova": "bossa", "桑巴": "samba", "雷鬼": "reggae", "陷阱": "trap", "浩室": "house", "铁克诺": "techno", "drum_and_bass": "dnb",
              "维也纳圆舞曲": "waltz_viennese", "waltz": "waltz_viennese", "圆舞曲": "waltz_viennese", "探戈": "tango", "进行曲": "march", "自由速度": "rubato"}


def get_feel(f):
    """None | 'dilla' | 'dilla:0.6'（强度）| 'swing=1.6,grid=16' | {'name':..,'amount':..,'swing':..,'grid':8|16,…} | Feel → (Feel, 强度)"""
    if f is None:
        return FEELS["straight"], 1.0
    if isinstance(f, Feel):
        return f, 1.0
    d = f
    if isinstance(f, str):
        d = {}
        for part in re.split(r"[,\s]+", f.strip()):
            if "=" in part:
                k, v = part.split("=", 1); d[k.strip()] = v
            elif part:
                nm, _, am = part.partition(":"); d["name"] = nm
                if am: d["amount"] = am
    if not isinstance(d, dict):
        raise PerformError(f"feel 要写成名字、'名字:强度' 或 dict，收到 {type(f).__name__}")
    d = dict(d); nm = d.pop("name", "straight"); key = str(nm).lower().replace("-", "_")
    key = FEEL_ALIAS.get(key, key)
    if key not in FEELS:
        raise PerformError(f"认不出的律动 {nm!r}；最接近：{_nearest(key, [*FEELS, *FEEL_ALIAS])}；全部：{' '.join(FEELS)}")
    out = replace(FEELS[key])
    try:
        am = float(d.pop("amount", 1))
        if not 0 <= am <= 2: raise PerformError(f"律动强度 {am:g} 越界；合法 0..2，默认 1")
        for k, v in d.items():
            if k == "grid":
                g = float(v); g = {8: .5, 16: .25, .5: .5, .25: .25}.get(g)
                if g is None: raise PerformError(f"律动 grid={v} 不合法；只能是 8（八分）或 16（十六分）")
                out.grid = g
            elif k == "swing":
                v = float(v)
                if 50 <= v <= 80: v = v / (100 - v)          # MPC 式百分比
                if not (v == 0 or .5 <= v <= 4): raise PerformError(f"swing={v:g} 越界；写比例 0.5..4（2=三连音）、百分比 50..80，或 0=自动")
                out.swing = v; out.role_swing = {}
            elif k in ("role", "role_swing", "off", "ms", "vel"):
                setattr(out, k, v)
            elif k in ("human", "flow"):
                v = float(v); hi = 2 if k == "human" else .12
                if not 0 <= v <= hi: raise PerformError(f"律动 {k}={v:g} 越界；合法 0..{hi:g}")
                setattr(out, k, v)
            else:
                raise PerformError(f"律动没有参数 {k!r}；合法：amount swing grid off ms role role_swing vel human flow；最接近：{_nearest(k, ['amount', 'swing', 'grid', 'off', 'ms', 'role', 'role_swing', 'vel', 'human', 'flow'], 1)}")
    except ValueError as x:
        if isinstance(x, PerformError): raise
        raise PerformError(f"律动 {f!r} 的参数要数字：{x}")
    return out, am


_DRUM = {**{k: "kick" for k in (35, 36)}, **{k: "snare" for k in (37, 38, 39, 40)}, **{k: "hat" for k in (42, 44, 46)},
         **{k: "tom" for k in (41, 43, 45, 47, 48, 50)}, **{k: "ride" for k in (49, 51, 52, 53, 55, 57, 59)}}


_LANE = (("snare", "snare"), ("clap", "snare"), ("rim", "snare"), ("sd", "snare"), ("kick", "kick"), ("bd", "kick"), ("808", "kick"), ("hat", "hat"), ("hh", "hat"),
         ("ride", "ride"), ("crash", "ride"), ("cym", "ride"), ("splash", "ride"), ("china", "ride"), ("tom", "tom"))


def _role(fam, midi, lane=None):
    """鼓的角色：有鼓件名（SNote.p['drum']）先看名字，否则看 GM 键号"""
    if fam == "drums" and lane:
        return next((r for k, r in _LANE if k in str(lane).lower()), "perc")
    return _DRUM.get(int(round(midi)), "perc") if fam == "drums" else PROFILES[fam].role


def swing_ratio(bpm):
    """这个速度下八分摇摆的 长:短（短音约 0.1 秒，封顶 3:1）"""
    return float(np.clip((60000 / bpm - 100) / 100, 1.0, 3.0))


def _ratio(feel, am, role, bpm):
    r = feel.role_swing.get(role, feel.swing)
    if r == 0: r = swing_ratio(bpm)
    fr = r / (1 + r)
    return .5 + (fr - .5) * am


def _even(x):
    """落在二分网格上（不是三连、五连等连音的位置或长度）"""
    return abs(x * 64 - round(x * 64)) < 2e-3


def swings(f):
    """这个律动摇不摇（有没有哪个角色把一对格子奏成长短）"""
    return any(r != 1 for r in (f.swing, *f.role_swing.values()))


def pinned(x, grid):
    """一对格子里的位置 x（0–1）上写了音，把后半拍钉在哪里（占这一对的几成）；None = 没有钉住，照律动摇。
    十六分、六连音、五连音这些钉在正中，等值的音才不会长长短短，先写的也不会后响；一拍三连音，旁边的八分跟第三个三连音走"""
    d = Fraction(float(x)).limit_denominator(48).denominator
    return None if d <= 2 or d == 3 and grid != .5 else 2 / 3 if d == 3 else .5


def _pairs(m, grid):
    """这个拍号里，每一拍能不能两两成对地摇：6/8、7/8 的八分不能，6/8 的十六分能"""
    return all(_even(g * m.unit / (2 * grid)) and abs(g * m.unit / (2 * grid) - round(g * m.unit / (2 * grid))) < 1e-6 for g in m.groups)


def fits(feel, meter):
    """律动能不能用在这个拍号 → '' 或原因"""
    F = get_feel(feel)[0]; m = meter if isinstance(meter, Meter) else Meter.parse(meter)
    if F.beats and (m.compound or m.num != F.beats): return f"{F.name} 是每小节 {F.beats} 拍的律动，{m.text} 用不上"
    if swings(F) and not _pairs(m, F.grid):
        return f"{m.text} 的一拍不能两两成对，{'八分' if F.grid == .5 else '十六分'}摇摆没有意义" + ("；想要三连的摇晃感，6/8、12/8 直接写平直就是，或用 grid=16 摇十六分" if m.compound else "；写 straight")
    if F.off and (m.compound or m.additive and m.den >= 8): return f"{F.name} 的推拖是按“一拍四个十六分”写的，{m.text} 用不上"
    return ""


def _warp(bb, grid, fr):
    """小节内拍位 → 摇摆后的拍位"""
    pair = 2 * grid
    k = np.floor(bb / pair + 1e-7); x = bb / pair - k
    if x < 1e-6: return bb
    x = x * 2 * fr if x <= .5 else fr + (x - .5) * 2 * (1 - fr)
    return (k + x) * pair


# ───────────────────────── 基本表情 ─────────────────────────
def _meter_of(s):
    """谱面音所在小节的拍号；上游没填时只能按小节长度猜（6/8 与 3/4 分不清，按 3/4）"""
    m = getattr(s, "meter", None)
    if m is not None: return m
    n = s.bar_len
    return Meter.parse(f"{int(round(n))}/4") if abs(n - round(n)) < 1e-6 else Meter.parse({3: "3/8", 5: "3+2/8", 7: "2+2+3/8", 9: "9/8"}.get(int(round(n * 2)), f"{int(round(n * 4))}/16") if abs(n * 2 - round(n * 2)) < 1e-6 else "4/4")


_FL = [(3.1, .3, .4), (5.3, 1.9, .7), (8.9, 4.1, 1.0), (14.7, 2.6, 1.1)]     # 周期秒、相位、幅度


def _flow(t, amp):
    """各轨共用的松紧曲线：只由时间决定，所以怎么调用都一致；斜率小于 1，不会前后颠倒"""
    f = lambda x: sum(a * np.sin(2 * np.pi * x / T + p) for T, p, a in _FL)
    return amp * (f(t) - f(0)) / 1.6 * min(1.0, t / 2)


def _drift(ts, rng, taus=(.35, 1.8, 9.0)):
    """相关漂移（几个时间常数的 AR(1) 相加，近似 1/f），单位方差。
    依据：人打节奏的误差是长程相关的，不是白噪声（Gilden 1995；Hennig 等 2011）"""
    out = np.zeros(len(ts))
    for tau in taus:
        x = rng.normal()
        z = rng.normal(size=len(ts))
        for i in range(len(ts)):
            if i:
                a = np.exp(-max(0, ts[i] - ts[i - 1]) / tau)
                x = a * x + np.sqrt(1 - a * a) * z[i]
            out[i] += x
    return out / np.sqrt(len(taus))


def _sections(sections):
    out = []
    for s in sections or ():
        if isinstance(s, dict):
            s = dict(s)
            try: b0, b1 = float(s.pop("beat")), float(s.pop("end"))
            except KeyError as k: raise PerformError(f"sections 每段要有 beat 和 end（拍位），缺 {k}")
            o = s
        else:
            try: b0, b1, o = s
            except (TypeError, ValueError): raise PerformError(f"sections 每段写成 (起拍, 止拍, {{human/feel/art/vel}}) ，收到 {s!r}")
        bad = [k for k in o if k not in ("human", "feel", "art", "vel", "name")]
        if bad: raise PerformError(f"sections 不认识 {bad}；合法键：human feel art vel name")
        out.append((b0, b1, o))
    return out


def _human(h):
    try: h = float(h)
    except (TypeError, ValueError): raise PerformError(f"human 要 0..1 的数字，收到 {h!r}")
    if not 0 <= h <= 1: raise PerformError(f"human={h:g} 越界；合法 0..1（0=机械，0.5=默认，1=很自由）")
    return h


STRUCK = {"accent", "marcato", "sfz", "fp", "ghost", "stacc", "staccatissimo", "tenuto", "portato", "detache", "spiccato", "sautille", "martele"}      # 写了就是另起一下，不管前一个音写没写
HELD = {"let_ring", "legato", "glide", "breath", "novib", "swell", "cresc", "dim", "vib", "shake", "gamak", "yin", "nao", "bend", "release_bend", "meend", "fall", "doit", "cry", "sul_pont", "sul_tasto", "breathy", "growl", "flutter"}      # 音按着的时候就能加上去的


def tied(a, b):
    """写了 ~ 的两个首尾相接的音，是不是延音线（后一个不再起音）。演奏、记谱、规则都用这一个判断，三处才不会各说各话。
    a、b 是 SNote 或规则用的 N；False = 后一个要重敲：音高不同、另写了字，或带着重音、断奏、装饰这类起音记号"""
    if not a.slur or a.glide or abs(a.midi - b.midi) > .01: return False
    if getattr(b, "lyric", None) or (getattr(b, "p", None) or {}).get("lyric"): return False
    A, B = ({m[0] if isinstance(m, tuple) else m for m in x.marks or ()} for x in (a, b))
    A, B = ({art_name(n) for n in x} for x in (A, B))
    return not (B & STRUCK or A & (STRUCK - {"accent", "marcato", "sfz", "fp", "ghost"}) or B - HELD - A)


def _wrote(s): return s.p.get("wrote", s.beats)          # 踏板拖长的不算写下的时值


def _ties(sn, family):
    """延音线并成一个音：只起一次，响到最后一个的末尾。后一段另写了揉弦、渐弱时，能持续的乐器留作两段接着奏（不重起），别的乐器并掉"""
    out, gone, at = [], set(), {}
    for i, s in enumerate(sn): at.setdefault((round(s.beat, 3), round(s.midi, 2)), []).append(i)
    for i, s in enumerate(sn):
        if i in gone: continue
        if s.slur and not s.glide and family != "drums":
            e, last, src, line, ring = s.beat + _wrote(s), s, s.p.get("#", ()), list(s.p.get("line") or ()), []
            while last.slur and not last.glide:
                j = next((j for j in at.get((round(e, 3), round(s.midi, 2)), ()) if j not in gone and j != i), None)
                if j is None or not tied(last, sn[j]): break
                n = sn[j]; own = [m for m in n.marks if m not in s.marks]
                if PROFILES[family].tie and any(m[0] != "let_ring" for m in own): break
                ring += [("let_ring", {"beats": n.beat - s.beat + (list(m[1].values()) if isinstance(m[1], dict) else list(m[1]) or [4.0])[0]}) for m in own if m[0] == "let_ring"]
                if n.p.get("line"):
                    k = (line[-1][1] if line else s.vel) / n.p["line"][0][1]; line = (line or [(s.beat, s.vel), (n.beat, s.vel)]) + [(b, v * k) for b, v in n.p["line"][1:]]
                elif line: line.append((n.beat + _wrote(n), line[-1][1]))
                gone.add(j); src += n.p.get("#", ()); last, e = n, n.beat + _wrote(n)
            if last is not s: s = replace(s, beats=last.beat + last.beats - s.beat, slur=last.slur, glide=last.glide, marks=[m for m in s.marks if not ring or m[0] != "let_ring"] + ring[-1:], p={**s.p, "wrote": e - s.beat, **({"#": src} if src else {}), **({"line": tuple(line)} if line else {})})
        out.append(s)
    return out


# ───────────────────────── 主函数 ─────────────────────────
def perform(snotes, tm, family, feel=None, human=0.5, art=None, rng=None, sections=None, inst=None, pins=None, glide=None):
    """SNote 列表 → Note 列表（按起点排序）。
    inst：Instr；不给就看 SNote.inst，再没有就按族取默认。family 与乐器自己的族不同时以 family 为准（写 "synth" = 当效果用，不管真乐器做不做得到）。
    art：整轨默认演奏法（音上写了同类记号时以音上的为准）。
    sections：[(起拍, 止拍, {human, feel, art, vel(力度倍数)})]，对该段覆盖整轨设置。
    pins：后半拍被写明的细分钉住的格子对 {(起拍, 格): 落在几成处}，由 Song.pins 按全体定；不给就只看这几个音自己。
    glide：合成器写明的连音滑多久（秒，音色或 play(…, glide=) 里写的）；写明了就由音源自己滑，这里不再加过渡。"""
    if family not in PROFILES:
        raise PerformError(f"认不出的乐器族 {family!r}；合法：{' '.join(PROFILES)}；最接近：{_nearest(str(family), PROFILES, 1)}")
    if not snotes:
        return []
    pr = PROFILES[family]
    rng = rng if rng is not None else np.random.default_rng(0)
    sn = _ties(sorted(snotes, key=lambda s: (s.beat, s.stack, s.midi)), family)
    N = len(sn)
    inst = inst or next((x for x in (getattr(s, "inst", None) for s in sn) if x is not None), None)
    if inst is None or inst.family != family: inst = generic(family)
    mono = inst.mono or family == "voice"
    MT = [_meter_of(s) for s in sn]
    base = (*get_feel(feel), _human(human), parse_art(art), 1.0)
    felt = {}; feel_ = lambda f: felt.setdefault(repr(f), get_feel(f))      # 同一种律动只有一份：前后几段都写它，算一处
    secs = [(b0, b1, feel_(o["feel"]) if "feel" in o else base[:2], _human(o["human"]) if "human" in o else base[2],
             parse_art(o["art"]) if "art" in o else base[3], float(o.get("vel", 1))) for b0, b1, o in _sections(sections)]

    def conf(b):
        for b0, b1, f, h, a, v in secs:
            if b0 - 1e-9 <= b < b1 - 1e-9:
                return f[0], f[1], h * f[0].human, a, v
        return base[0], base[1], base[2] * base[0].human, base[3], base[4]
    bars0 = [s.p.get("bar", s.beat - s.bar_beat) for s in sn]             # 谱上小节头的拍位；拖后（late）已经加进 s.beat，不能拿它找格子
    cf = [conf(b + s.bar_beat) for b, s in zip(bars0, sn)]; ce = [conf(b + s.bar_beat + s.beats) for b, s in zip(bars0, sn)]      # 音头、音尾各归各的段：长音按到换了律动的地方，收尾跟那边走
    use = {}                                                            # 律动与拍号不合：全都不合就报错，只有几小节不合（中途换拍）就那几小节平直
    for c, m in zip(cf, MT): use.setdefault(id(c[0]), (c[0], set()))[1].add(m)
    bad = {}
    for f, ms in use.values():
        why = {m: fits(f, m) for m in ms}
        if all(why.values()): raise PerformError(f"律动用错了拍号：{next(iter(why.values()))}")
        bad.update({(id(f), m): True for m, w in why.items() if w})

    # —— 记号 ——
    marks, told = [], set()
    for s, c in zip(sn, cf):
        m = _settle(merge_art(s.marks, c[3]), f"第 {s.beat:g} 拍：")
        for n, why, fix in misfit(m, inst):
            if n not in told: told.add(n); warnings.warn(f"{n}：{why}。{fix}")
            if ARTS[n].need and not (ARTS[n].fam and family not in ARTS[n].fam): m = [x for x in m if x[0] != n]      # 物理上做不到的不假装
        marks.append(m)

    # —— 和弦分组、整和弦记号扩散 ——
    groups, starts = [], []
    for i, s in enumerate(sn):
        if groups and abs(s.beat - starts[-1]) < 1e-6:
            groups[-1].append(i)
        else:
            groups.append([i]); starts.append(s.beat)
    pos = {}
    for g in groups:
        for k, i in enumerate(sorted(g, key=lambda i: sn[i].midi)):
            pos[i] = (k, len(g))
        if len(g) > 1:
            for nm in ("arp", "strum", "rake"):
                src = next((x for i in g for x in marks[i] if x[0] == nm), None)
                if src:
                    for i in g:
                        if all(x[0] != nm for x in marks[i]): marks[i].append(src)

    # —— 起点：律动 + 人性化 ——
    gt = np.array([tm(b) for b in starts])
    dr = _drift(gt, rng)
    ens = rng.normal(size=N)
    vn = _drift(gt, rng, (.2, 1.0))
    vz = rng.normal(size=N)
    T = np.zeros(N); E = np.zeros(N); V = np.zeros(N)
    pm = {}
    for s in sn:
        pm.setdefault(s.phrase[0], []).append(s.midi)
    pm = {k: float(np.mean(v)) for k, v in pm.items()}
    # 乐句内位置：全为 0（上游没填）时按拍位自己算
    span = {}
    for s in sn:
        a = span.setdefault(s.phrase[0], [s.beat, s.beat, 0.0]); a[0] = min(a[0], s.beat); a[1] = max(a[1], s.beat); a[2] = max(a[2], s.phrase[1])
    PX = [float(np.clip(s.phrase[1], 0, 1)) if span[s.phrase[0]][2] > 0 else (s.beat - span[s.phrase[0]][0]) / max(1e-9, span[s.phrase[0]][1] - span[s.phrase[0]][0]) for s in sn]
    rep = {}
    # 摇摆只摇成对的格子；这一对里有谁写了更细的，后半拍就钉在那里。音头音尾各看自己落在哪一对
    spot = lambda i, w, F: (round(bars0[i] + int(w / (2 * F.grid) + 1e-7) * 2 * F.grid, 3), F.grid)
    if pins is None:
        pins = {}
        for i, s in enumerate(sn):
            if y := pinned(s.bar_beat / (2 * cf[i][0].grid) % 1, cf[i][0].grid): k = spot(i, s.bar_beat, cf[i][0]); pins[k] = min(y, pins.get(k, 1))
    for gi, g in enumerate(groups):
        for i in g:
            s = sn[i]; F, am, h, _, vs = cf[i]
            role = "perc" if family == "drums" and inst.gm >= 0 and inst.bank < 120 else _role(family, s.midi, s.p.get("drum"))      # 有音高的单件鼓：音高不是键号
            bpm = tm.bpm(s.beat); bar0 = s.beat - s.bar_beat
            M = MT[i]; fit = (id(F), M) not in bad; quad = fit and not M.compound and not (M.additive and M.den >= 8)      # quad：一拍四个十六分，格子型才对得上
            def sway(x, f, a):                                          # 写明的连音（三连、六连、五连）不再摇
                return x if not swings(f) or not _even(x) or (id(f), M) in bad or not _pairs(M, f.grid) else _warp(x, f.grid, pins.get(spot(i, x, f)) or _ratio(f, a, role, bpm))
            w, w_end = sway(s.bar_beat, F, am), sway(s.bar_beat + s.beats, *ce[i][:2])
            slot = s.bar_beat * 4; lean = lambda q: float(np.interp(slot % len(q), range(len(q) + 1), (*q, q[0]))) if quad and q else 0      # 格与格之间的音（三连、三十二分）按比例跟着挪
            off = am * (F.role.get(role, 0) + lean(F.ms)) / 1000; w += am * lean(F.off)
            v = s.vel * vs
            if F.vel and quad and inst.touch:
                q = F.vel[int(slot + 1e-6) % len(F.vel)]
                v *= 1 + (q - 1) * am * (.5 if role in ("kick", "snare") else 1)
            t = tm(bar0 + w); e = tm(bar0 + w_end)
            if F.flow: t += _flow(t, F.flow * am); e += _flow(e, F.flow * am)
            v0 = v
            if h > 0:
                x = PX[i]; hasp = s.phrase != (0, 0.0) or len(pm) > 1
                d = h * pr.drift * dr[gi] + h * pr.ens * ens[i] * min(1.0, (e - t) / .5)      # 合奏的先后参差约 5–15 毫秒，快音自然收紧
                if hasp and family != "drums":
                    d += h * 6 * np.sin(2 * np.pi * x)       # 乐句两头略慢、中间略快（Todd 1985 的拱形，位移首尾归零）
                    v *= 1 + h * .16 * ((1 - ((x - .6) / .6) ** 2) - .6)
                if pos[i][1] > 1:
                    d += h * pr.arp * (pos[i][0] - (pos[i][1] - 1) / 2)
                lim = pr.max_ms
                off += float(np.clip(d, -lim, lim)) / 1000
                v *= 1 + h * (.10 if family == "drums" else .17) * (M.weight(s.bar_beat) - .45)
                if family != "drums":
                    v *= 1 + float(np.clip(h * .010 * (s.midi - pm[s.phrase[0]]), -.1, .1))   # 越高越响（KTH 规则 high-loud 的弱化）
                    if pos[i][1] > 1 and pos[i][0] == pos[i][1] - 1: v *= 1 + .08 * h             # 和弦最高音当旋律
                v *= 1 + h * .035 * float(np.clip(np.log2(max(s.beats, 1e-3)), -2, 2))             # 长短对比
                r, lb = rep.get(int(round(s.midi)), (0, -9)); r = r + 1 if s.beat - lb <= 1.01 else 0
                rep[int(round(s.midi))] = (r, s.beat)
                if r: v *= 1 + h * .04 * np.sin(r * 2.4)                                         # 同音反复不等强
                v *= 1 + h * pr.vel_h * (.7 * vn[gi] + .7 * vz[i])
                if not inst.touch: v = v0                                                        # 触键力度不起作用的乐器：音量只随谱面
            T[i] = max(0.0, t + off); E[i] = max(T[i] + .005, e + off); V[i] = v

    # —— 连接关系：谁连到谁 ——
    nxt = [None] * N; prv = [None] * N; conn = [""] * N; hold = [False] * N; frac = [.35] * N
    top = {i: pos[i][1] - 1 - pos[i][0] for i in range(N)}
    for i, s in enumerate(sn):
        end = s.beat + s.beats
        j = bisect.bisect_left(starts, max(end - .03, s.beat + 1e-6))
        if j < len(groups) and starts[j] - end <= .03:
            nxt[i] = next((x for x in groups[j] if top[x] == top[i]), None)
        gl = next((a for n, a in marks[i] if n == "glide"), None)
        if gl: frac[i] = gl["frac"]
        want = "glide" if (gl or s.glide) else ("slur" if s.slur or any(n == "legato" for n, _ in marks[i]) else "")
        if want and family == "drums":
            warnings.warn("鼓组没有连奏/滑音，已忽略 slur/glide"); want = ""
        if want and any(ARTS[n].cat == "len" and n != "tenuto" and n != "let_ring" for n, _ in marks[i]) and want == "slur":
            want = ""                                                   # 写了断奏就断开（等于 portato 写法）
        if any(n == "breath" for n, _ in marks[i]): want = ""               # 写了换气就断开，整轨 legato 也一样
        if want == "slur" and nxt[i] is not None and abs(sn[nxt[i]].midi - s.midi) < .01 and not tied(s, sn[nxt[i]]): want = ""      # 同音要再响一声，只能重起
        if want and nxt[i] is not None:
            dm = abs(sn[nxt[i]].midi - s.midi); conn[i] = want
            # 真的不重新起音：弓、管、人声；拨弦只在左手够得着时（同弦击勾约五半音，筝类靠按弦，竖琴做不到）
            hold[i] = pr.tie and (family not in ("plucked", "bass") or dm <= (inst.slide if want == "glide" else min(5, inst.slide)))
            if hold[i]: prv[nxt[i]] = i

    # —— 换气/换弓 ——
    cut = np.zeros(N)
    pend = {}                                                           # 每个乐句最后一个起点
    for s in sn: pend[s.phrase[0]] = max(pend.get(s.phrase[0], -1e9), s.beat)
    lastset = {i for i, s in enumerate(sn) if s.beat > pend[s.phrase[0]] - 1e-6} if len(pm) > 1 else set()
    if pr.breath[0]:
        for i in lastset: cut[i] = pr.breath[0]
        lim = inst.limit(float(np.median(V)))
        if lim:
            t0 = T[0]; run = []
            for gi, g in enumerate(groups):
                i = g[-1]
                if run and (T[i] - E[run[-1]] > .1 or cut[run[-1]]): t0 = T[i]; run = []
                run.append(i)
                if E[i] - t0 > lim and len(run) > 1:
                    cand = [j for j in run[len(run) // 2 - 1:-1] if not conn[j]] or [j for j in run[:-1] if not conn[j]]
                    if cand:
                        j = max(cand, key=lambda j: (sn[j].beats, j)); jg = next(q for q in groups if j in q)
                        for q in jg: cut[q] = pr.breath[0] * .7
                        run = run[run.index(j) + 1:]; t0 = T[run[0]] if run else E[i]

    # —— 逐音演奏 ——
    before = {i: max(T[k] for k in p) if p else -9.0 for p, g in zip([(), *groups], groups) for i in g}      # 前一个起音在几秒
    out = [None] * N
    for i, s in enumerate(sn):
        F, am, h, _, _ = cf[i]; k = min(1.0, 2 * h); m = marks[i]; names = {n for n, _ in m}
        full = E[i] - T[i]; j = nxt[i]
        if conn[i]:
            dur = max(.005, T[j] - T[i]) + (0 if hold[i] else pr.overlap)
        else:
            dur = full - k * min(full * (1 - pr.gate), pr.gap_max)
            if h > 0 and cut[i]: dur = min(dur, max(full * .5, full - cut[i] * k))
            if h > 0 and j is not None and round(sn[j].midi) == round(s.midi) and family != "drums":
                dur = min(dur, max(full * .5, T[j] - T[i] - .012))      # 同音重弹前必须先松手
        if inst.ring and not any(ARTS[n].cat == "len" and n != "let_ring" for n in names): dur = max(dur, min(inst.ring, float(E.max()) + 2.5 - T[i]))      # 坦布拉：手指划过就离开，弦自己响
        ev = Ev(T[i], dur, np.array([[0.0, float(s.midi)]]), V[i], p=dict(s.p))
        ev.tie = prv[i] is not None
        c = Ctx(family, pr, full, 60 / tm.bpm(s.beat), float(s.midi), s.key, rng, h, *pos[i], bool(conn[i]), None if j is None else sn[j].midi, inst, s.beats, s.p.get("drum"), T[i] - before[i] if pr.tie else 9.0)
        if h > 0:
            if pr.attack[1] and not inst.recorded and not ev.tie and not names & {"accent", "marcato", "sfz", "fp", "pizz", "snap_pizz", "col_legno", "staccatissimo", "spiccato", "martele", "reverse"} and inst.shape:
                a = min(pr.attack[1], dur * .3); ev.gain = _c((0, pr.attack[0] * k * (1.3 - .6 * min(1, V[i]))), (a, 0))
            if pr.bright: ev.bright = _c((0, float(np.clip(pr.bright * (V[i] - .7) * k, -.4, .4))))
            if i in lastset and dur > .25 and inst.shape and not s.p.get("line"): ev.gain = _add(ev.gain, _c((0, 0), (dur * .55, 0), (dur, -4 * h)))
        evs = [ev]
        for n, a in sorted(m, key=lambda x: CATS[ARTS[x[0]].cat]):
            evs = ARTS[n].fn(evs, a, c)
        # 默认颤音：没有别的音高装饰才加；最低那根空弦上没有手指，揉不了
        vb = pr.vib; x = evs[-1]
        if h > 0 and vb[2] and inst.vibrato == 2 and x.dur >= vb[3] and "novib" not in names and not (inst.strings and s.midi <= inst.strings[0] + .01) and x.art not in ("pizz", "harmonic", "falsetto") \
                and not any(ARTS[n].cat == "pitch" for n in names) and not names & {"trill", "finger_tremolo", "chan", "tremolo", "flutter"} and len(evs) == 1:
            dl = vb[0] * (.4 if ev.tie else 1)
            sp = 1 + rng.normal(0, .04) * k
            if inst.vib: _breathe(x, inst.vib[0] * sp, inst.vib[1] * k * (.6 + .6 * min(1, V[i])), min(dl, x.dur * .4), .3, rng, .1 * k, inst.vib)
            else: x.pitch = _add(x.pitch, _osc(x.dur, vb[1] * sp, vb[2] / 100 * k * (.6 + .6 * min(1, V[i])), min(dl, x.dur * .4), .3, rng, .1 * k, tail=.08, bias=float(_push(family, inst))))
            if family in ("winds", "voice", "choir") and not inst.vib:
                x.gain = _add(x.gain, _osc(x.dur, vb[1] * sp, .5 * k, min(dl, x.dur * .4), .3))
        # 持续音不会一动不动：气息、弓压缓慢起伏；不揉的乐器全靠它
        if h > 0 and inst.shape and family not in ("synth", "organ") and len(evs) == 1 and x.dur > .6 and not s.p.get("line") and not any(ARTS[n].cat == "dyn" and n != "accent" for n in names):
            q = np.linspace(0, x.dur, max(3, int(x.dur / .22) + 1)); r = rng.normal(size=(2, len(q))); r[:, 0] = 0; u = k * (1.4 if inst.vibrato < 2 or "novib" in names else 1)
            r[:, 1:-1] = .25 * r[:, :-2] + .5 * r[:, 1:-1] + .25 * r[:, 2:] if len(q) > 3 else r[:, 1:-1]
            r = np.clip(r, -1.5, 1.5); x.gain = _add(x.gain, np.column_stack([q, .75 * u * r[0]])); x.bright = _add(x.bright, np.column_stack([q, .09 * u * (.6 * r[0] + .8 * r[1])]))
            if inst.bend: x.pitch = _add(x.pitch, np.column_stack([q, .015 * k * r[1]]))      # 音高也有一两音分的浮动
        ln = s.p.get("line")
        if ln and names & RESTRIKE and len(evs) > 1:                    # 滚奏、震音、轮指：一下一下照着线加重或放轻
            for q in evs: q.vel *= float(np.interp(q.t, [tm(b) for b, _ in ln], [v for _, v in ln])) / ln[0][1]
        elif ln and inst.shape:                                         # 段落的渐强渐弱：按住的音自己跟着走，明暗随力度变
            t0, v0, top = tm(ln[0][0]), ln[0][1], max(v for _, v in ln); c_ = _c(*[(tm(b) - t0, 40 * np.log10(v / top)) for b, v in ln])
            for q in evs: q.vel *= top / v0                              # 按最响处的力度起音、再压低，不往上推：到点时正好接上下一个音，MIDI 的表情控制器也不用留余量
            _gain(evs, c, c_); x.ramp = c_
            if len(evs) == 1: _bri(evs, _c(*[(tm(b) - t0, float(np.clip(pr.bright * (v - v0) + .45 * (v - top), -.6, .4))) for b, v in ln]))
        # 滑到下一音
        if conn[i] == "glide":
            dm = sn[j].midi - s.midi; x = evs[-1]
            if hold[i] or family == "timpani" and abs(dm) <= inst.slide:        # 定音鼓：踏板滑过去，下一音照样敲
                x.pitch = _add(x.pitch, _c((0, 0), *_ease(x.dur * (1 - frac[i]), x.dur, 0, dm, 9)))
            elif abs(dm) >= 2:
                sec = x.dur * frac[i]; tgt = replace(x, t=T[j], pitch=np.array([[0.0, float(sn[j].midi)]]), p=dict(x.p))
                c2 = replace(c, midi=float(sn[j].midi))
                evs = evs + _run_in([tgt], c2, -dm, sec)[1:-1]          # 去掉起点音与目标音本身
                x.dur = max(.02, min(x.dur, T[j] - sec - x.t + .03))
        evs.sort(key=lambda e: e.t)
        for e in evs[1:]: e.tie = False                                 # 拆出来的后续音都是重新起音
        out[i] = evs

    # —— 连奏接缝：长度对齐到下一音真正的起点，音高从上一音接过来 ——
    if pr.tie:
        for i in range(N):                              # 先把后音推到前音之后（装饰叠加时可能倒挂），再统一定长度
            if hold[i]:
                x, y = out[i][-1], out[nxt[i]][0]; y.t = max(y.t, x.t + .005)
                if len(out[nxt[i]]) > 1:
                    for p_, q_ in zip(out[nxt[i]], out[nxt[i]][1:]): q_.t = max(q_.t, p_.t + .005)
    for i in range(N):
        j = nxt[i] if hold[i] else None
        if mono and not conn[i] and (q := bisect.bisect_right(starts, sn[i].beat + 1e-6)) < len(groups) and sn[i].beat + _wrote(sn[i]) <= starts[q] + .03:
            x = out[i][-1]; x.dur = max(.02, min(x.dur, min(out[k][0].t for k in groups[q]) - x.t))      # 一口气只有一个音：人性化、保持音都不能让前一个压到后一个上
        if j is None:
            # 下一音带拍前装饰时，单声部乐器先让出位置
            q = nxt[i]
            if q is not None and pr.tie and not conn[i] and out[q][0].t < T[q] - 1e-6 and pos[i][1] == 1:
                x = out[i][-1]; x.dur = max(.02, min(x.dur, out[q][0].t - x.t))
            continue
        x, y = out[i][-1], out[j][0]
        x.dur = y.t - x.t
        y.tie = True
        if not {n for n, _ in marks[j]} & {"slide_in", "zhu", "scoop", "meend", "falsetto"} and not (family == "synth" and sn[i].p.get("glide", glide) is not None):
            d = float(np.interp(x.dur, x.pitch[:, 0], x.pitch[:, 1])) - y.pitch[0, 1]
            if abs(d) > 1e-6:
                y.pitch = _add(y.pitch, _c(*_ease(0, min(pr.trans, y.dur * .5), d, 0, 5)))

    notes = []
    for s, evs in zip(sn, out):
        for q, e in enumerate(evs):
            for k in ("bar", "pickup", "motif", "line", "wrote", "own", "loose", "plain", "#"): e.p.pop(k, None)      # 谱面层自己用的键，不往音源传
            if q: e.p.pop("lyric", None)             # 一个音拆成几个时，字只唱一次
            if e.t < 0:
                e.dur = max(.005, e.dur + e.t); e.t = 0.0
            ends = lambda q: None if q is None else (_cut(q, 0, e.dur) if len(q) > 1 and q[-1, 0] > e.dur + 1e-3 else q)
            br = ends(e.bright)
            nt = Note(float(e.t), float(max(e.dur, .005)), ends(e.pitch), float(np.clip(e.vel, .01, 1.0)), ends(e.gain),
                              None if br is None else np.column_stack([br[:, 0], np.clip(br[:, 1], -1, 1)]), bool(e.tie), e.p)
            if e.art: nt.art = e.art
            if e.ramp is not None and len(evs) == 1: nt.ramp = e.ramp
            nt.src = s.p.get("#", ())                # 出自谱面第几个音（延音线并掉的都在内）：对账、掐断开镲用
            notes.append(nt)
    notes.sort(key=lambda n: (n.t, float(n.pitch[0, 1])))
    return notes


# ───────────────────────── 文档 ─────────────────────────
def doc():
    cn = {"len": "时值", "flag": "连接", "split": "拆音", "pitch": "音高", "dyn": "力度", "tone": "音色"}
    L = ["## 演奏法 ARTS", "", "写法：`名字` 或 `名字(参数,…)`，参数可具名 `vib(rate=5,depth=30)`。没写的取默认。", "",
         "| 名字 | 类 | 别名 | 参数=默认（范围） | 适用 | 作用 |", "|---|---|---|---|---|---|"]
    for a in sorted(ARTS.values(), key=lambda a: (CATS[a.cat], a.cat)):
        who = '、'.join(INSTR[i].zh for i in a.only) or ' '.join(GROUP[f] for f in a.fam) or {'shape': '能在音中间变强弱的', 'touch': '有力度变化的', 'vib': '能揉的', 'bend': '音高能弯的', '': '全部'}[a.need]
        L.append(f"| {a.name} | {cn[a.cat]} | {' '.join(a.alias).replace('|', '/')} | {'；'.join(p.table() for p in a.params) or '—'} | {who} | {a.doc} |")
    L += ["", "带参数的别名：" + "；".join(f"{k} = {n}({'，'.join(f'{x}={y}' for x, y in a.items())})" for k, (n, a) in PRESET.items()), "", "改了名的：" + "；".join(f"`{k}` {v}" for k, v in RENAMED.items())]
    L += ["", "## 律动 FEELS", "", "写法：`dilla`、`dilla:0.6`（强度 0..2）、`swing=62,grid=16`（百分比或比例）、或 dict。", "",
          "| 名字 | swing 长:短 | 网格 | 角色推拖 ms | 格子偏移 | human 倍率 | 说明 | 依据 |", "|---|---|---|---|---|---|---|---|"]
    for f in FEELS.values():
        o = (f"{'/'.join(f'{x:+.3g}' for x in f.off[:12 if len(f.off) == 12 else 4])} 拍" if f.off else "") + (f" {'/'.join(f'{x:+g}' for x in f.ms[:4])} ms" if f.ms else "")
        L.append(f"| {f.name} | {'随速度' if f.swing == 0 else f'{f.swing:g}'} | {'1/8' if f.grid == .5 else '1/16'} | {' '.join(f'{k}{v:+g}' for k, v in f.role.items()) or '—'} | {o or '—'} | {f.human:g} | {f.doc} | {f.src} |")
    L += ["", "依据栏的文献是凭记忆引用、未核对原文；凡写“经验值”的数字没有文献来源，以听感为准。"]
    L += ["", f"律动别名：{' '.join(f'{k}={v}' for k, v in FEEL_ALIAS.items())}", "", "## 演奏侧写 PROFILES", "",
          "| 族 | 时值比 | 圆滑线 | 过渡 ms | 颤音 延迟s/Hz/cents | 呼吸 s / 一口气 s | 偏移上限 ms | 说明 |", "|---|---|---|---|---|---|---|---|"]
    for k, p in PROFILES.items():
        L.append(f"| {k} | {p.gate:g} | {'真连 tie' if p.tie else f'重叠 {p.overlap * 1000:g} ms'} | {p.trans * 1000:g} | {'—' if not p.vib[2] else '/'.join(f'{x:g}' for x in p.vib[:3])} | {p.breath[0]:g} / {generic(k).breath or '不限'} | {p.max_ms:g} | {p.doc} |")
    return "\n".join(L)


# ───────────────────────── 自测 ─────────────────────────
def test():
    import time
    t00 = time.time(); fails = []; cnt = [0]

    def ok(cond, msg):
        cnt[0] += 1
        if not cond: fails.append(msg); print("FAIL", msg)
    tm = TempoMap([(0, 120)])
    R = lambda s=1: np.random.default_rng(s)
    sig = lambda ns: [(n.t, n.dur, n.vel, n.tie, n.pitch.tobytes(), None if n.gain is None else n.gain.tobytes(), None if n.bright is None else n.bright.tobytes(), str(n.p), getattr(n, "art", None)) for n in ns]
    line = lambda ps, d=.5, **k: [SNote(i * d, d, p, bar_beat=(i * d) % 4, phrase=(0, i / len(ps)), **k) for i, p in enumerate(ps)]
    warnings.simplefilter("ignore")

    # 1 每个演奏法对 1 拍音（和弦类对三和弦）有可测变化，且数据健康
    for nm, A in ARTS.items():
        fam = A.fam[0] if A.fam else "bowed"
        mk = lambda m: ([SNote(4, 1, p, stack=i, marks=m) for i, p in enumerate((60, 64, 67))] if nm in ("arp", "strum")
                        else [SNote(4, 1, 60, marks=m), SNote(5, 1, 64)])
        h = .5 if nm == "novib" else 0
        a = perform(mk([]), tm, fam, human=h, rng=R()); b = perform(mk([(nm, [])]), tm, fam, human=h, rng=R())
        ok(sig(a) != sig(b), f"{nm}@{fam} 没有产生变化")
        for n in b:
            ok(n.dur > 0 and n.t >= 0 and 0 < n.vel <= 1 and np.isfinite(n.pitch).all() and (np.diff(n.pitch[:, 0]) > 0).all()
               and (n.gain is None or (np.isfinite(n.gain).all() and (np.diff(n.gain[:, 0]) > 0).all())), f"{nm} 数据不健康")
        for f in FAMILIES:                                               # 任何族上都不能崩
            perform([SNote(4, 1, 60, marks=[(nm, [])]), SNote(5, .03, 64, marks=[(nm, [])])], tm, f, rng=R())
    # 2 具体数值
    one = lambda m, f="bowed", h=0, d=1: perform([SNote(4, d, 60, marks=m)], tm, f, human=h, rng=R())
    pv = lambda n, x: float(np.interp(x, n.pitch[:, 0], n.pitch[:, 1]))
    ok(abs(one([("stacc", [])])[0].dur - .25) < 1e-9, "stacc 时值")
    n = one([("grace", [-1, 60])])[0]; ok(abs(n.t - 1.94) < 1e-9 and pv(n, .01) == 59 and abs(pv(n, .2) - 60) < 1e-9, "grace 应抢在拍前")
    ns = one([("grace", [-1, 60])], "keys"); ok(len(ns) == 2 and abs(ns[1].t - 2) < 1e-9, "grace 键盘主音在拍上")
    n = one([("vib", [6, 50, 0])], d=4)[0]; y = np.interp(np.arange(.6, 1.9, .001), n.pitch[:, 0], n.pitch[:, 1])
    ok(abs(y.max() - 60.5) < .03 and abs(np.sum(np.diff(np.sign(y - 60)) > 0) / 1.3 - 6) < .9, "vib 速率/深度")
    n = one([("bend", [0, 0, .5, 2, 1, 0])], "plucked")[0]; ok(abs(pv(n, .25) - 62) < 1e-6, "bend 曲线")
    ok(len(one([("ratchet", [3])], "drums")) == 3 and len(one([("lunzhi", [12])], "plucked")) == 6, "拆音个数")
    ns = one([("trill", [])], "keys"); ok({float(x.pitch[0, 1]) for x in ns} == {60., 62.} and ns[-1].pitch[0, 1] == 60 and abs(ns[-1].t + ns[-1].dur - 2.5) < 1e-6, "trill")
    ns = perform([SNote(4, 1, p, stack=i, marks=[("strum", ["up", 60])] if i == 0 else []) for i, p in enumerate((60, 64, 67))], tm, "plucked", human=0)
    ok([float(x.pitch[0, 1]) for x in ns] == [67, 64, 60] and abs(ns[2].t - ns[0].t - .06) < 1e-9, "strum up 扩散到整个和弦")
    ns = one([("roll", [16, "cresc"])], "drums", d=2); ok(ns[-1].vel > ns[0].vel * 2, "roll cresc")
    ns = perform([SNote(4, 1, 72, marks=[("hua", [])], key={0, 2, 4, 5, 7, 9, 11})], tm, "keys", human=0); ok(len(ns) == 8 and ns[-1].t == 2.0, "hua 一个八度 7 音 + 主音")
    # 3 连奏 / 滑音
    for h in (0, .5, 1):
        s = line([60, 62, 64, 65]); [setattr(x, "slur", True) for x in s[:3]]
        ns = perform(s, tm, "bowed", human=h, rng=R())
        ok(all(abs(a.t + a.dur - b.t) < 1e-9 and b.tie for a, b in zip(ns, ns[1:])), f"连奏有缝 h={h}")
        ok(all(abs(pv(a, a.dur) - b.pitch[0, 1]) < 1e-3 for a, b in zip(ns, ns[1:])), f"连奏音高不衔接 h={h}")
        ns = perform(s, tm, "keys", human=h, rng=R()); ok(all(a.t + a.dur > b.t and not b.tie for a, b in zip(ns, ns[1:])), "键盘连奏应重叠")
    s = line([60, 67], 1); s[0].glide = True; ns = perform(s, tm, "voice", human=0)
    ok(abs(pv(ns[0], ns[0].dur) - 67) < 1e-6 and ns[1].tie and pv(ns[0], .3) == 60 and 61 < pv(ns[0], .41) < 66, "glide")
    s[0].glide = False; s[0].marks = [("glide", [.8])]; ok(pv(perform(s, tm, "voice", human=0)[0], .3) > 60.5, "glide 占比可调")
    s[0].marks = [("glide", [])]; ok(len(perform(s, tm, "keys", human=0)) > 3, "键盘 glide 改历音")
    # 4 swing
    s8 = line([60] * 8)
    on = [n.t for n in perform(s8, tm, "keys", "swing_medium", 0)]
    ok(np.allclose(on, [(i // 2 + (2 / 3 if i % 2 else 0)) * .5 for i in range(8)], atol=1e-9), "swing 2:1 起点")
    on = [n.t for n in perform(line([60] * 8, .25), tm, "keys", "swing=62,grid=16", 0)]
    ok(abs(on[1] - .5 * .62 * .5) < 1e-9 and on[2] == .25, "16 分 62% swing")
    on = [n.t for n in perform(line([60] * 3, 1 / 3), tm, "keys", "swing_medium", 0)]; ok(np.allclose(on, [0, 1 / 6, 1 / 3]), "写明的三连音不该再摇")
    w = perform([SNote(b, 1, 60, bar_beat=b, bar_len=3) for b in range(3)], tm, "keys", "waltz_viennese", 0); ok(abs(w[1].t - .455) < 1e-9 and w[2].t < 1, "圆舞曲第二拍抢")
    d = perform([SNote(0, 1, 36), SNote(1, 1, 38, bar_beat=1), SNote(1, 1, 42, bar_beat=1)], tm, "drums", "dilla", 0); ok(abs(d[0].t - .014) < 1e-9 and abs(d[1].t - .488) < 1e-9 and d[2].t == .5, "dilla 角色推拖")
    ml = lambda ps, d, mt, **k: [SNote(i * d, d, p, bar_beat=(i * d) % mt.bar, bar_len=mt.bar, meter=mt, phrase=(0, i / len(ps)), **k) for i, p in enumerate(ps)]
    M = Meter.parse
    for f, F in FEELS.items():
        ok(len(perform(ml(range(60, 72), .25, M("3/4" if F.beats == 3 else "4/4")), tm, "keys", f, .5, rng=R())) == 12, f"feel {f}")
    # 4b 拍号：重音按分组，摇摆只给能两两成对的拍，连音不摇
    def lv(mt, n, d=.5): return [x.vel for x in perform(ml(range(60, 60 + n), d, M(mt)), tm, "drums", None, 1, rng=type("Z", (), {"normal": lambda self, *a, size=None, **k: np.zeros(size) if size else 0.0})())]
    v = lv("6/8", 6); ok(v[0] > v[3] > max(v[1], v[2], v[4], v[5]), f"6/8 第四个八分应是次强 {np.round(v, 3)}")
    v = lv("3/4", 6); ok(v[2] > v[3] and v[4] > v[3], "3/4 的八分成对")
    v = lv("2+2+3/8", 7); ok(min(v[2], v[4]) > max(v[1], v[3], v[5], v[6]), "7/8 各组首重"); v = lv("3+2/4", 5, 1); ok(v[3] > max(v[1], v[2], v[4]), "5/4 第四拍次强")
    for mt in ("6/8", "12/8", "2+2+3/8", "3/8"):
        try: perform(ml([60] * 6, .5, M(mt)), tm, "keys", "swing_medium", 0); ok(False, f"{mt} 八分摇摆应报错")
        except PerformError as x: ok("成对" in str(x), f"{mt} 报错内容")
    on = [n.t for n in perform(ml([60] * 12, .25, M("6/8")), tm, "keys", "swing=2,grid=16", 0)]; ok(np.allclose(on[:4], [0, .5 / 3, .25, .25 + .5 / 3]), "6/8 十六分摇摆可以")
    mix = ml([60] * 8, .5, M("4/4")) + [SNote(4 + i * .5, .5, 60, bar_beat=i * .5, bar_len=3, meter=M("6/8")) for i in range(6)]
    on = [n.t for n in perform(mix, tm, "keys", "swing_medium", 0)]; ok(abs(on[1] - 1 / 3) < 1e-9 and np.allclose(on[8:], 2 + np.arange(6) * .25), "中途换 6/8：那几小节平直")
    on = [n.t for n in perform(line([60] * 6, 1 / 6), tm, "keys", "swing_medium", 0)]; ok(np.allclose(on, np.arange(6) / 12), "六连音的第四个不该被推走")
    on = [n.t for n in perform([SNote(i * .2, .2, 60, bar_beat=i * .2) for i in range(5)], tm, "keys", "swing_medium", 0)]; ok(np.allclose(on, np.arange(5) * .1), "五连音不摇")
    ok(fits("waltz_viennese", "4/4") and not fits("waltz_viennese", "3/4") and fits("bossa", "6/8") and not fits("laidback", "6/8") and not fits("march", "6/8"), "律动与拍号")
    ok((swing_ratio(100), swing_ratio(200), swing_ratio(300)) == (3.0, 2.0, 1.0), "摇摆比")
    s4 = line([60, 62, 64, 65] * 8, 1); s2 = line([48] * 16, 2)
    a = {round(n.pitch[0, 1]) and round(x.beat, 3): n.t for n, x in zip(perform(s4, tm, "bowed", "rubato", 0, rng=R(1)), s4)}; b = {round(x.beat, 3): n.t for n, x in zip(perform(s2, tm, "keys", "rubato", 0, rng=R(2)), s2)}
    ok(all(abs(a[k] - b[k]) < 1e-9 for k in b if k in a) and max(abs(a[k] - k / 2) for k in a) > .03 and all(np.diff(list(a.values())) > 0), "rubato 各轨同漂")
    w = perform(line([60] * 8), tm, "keys", None, 0, sections=[(0, 2, {"feel": "swing_medium"})]); ok(abs(w[1].t - 1 / 3) < 1e-9 and w[5].t == 1.25, "分段的律动")
    w = perform([SNote(.5, 2, 60, bar_beat=.5), SNote(2.5, 1.5, 62, bar_beat=2.5)], tm, "keys", None, 0, sections=[(0, 2, {"feel": "swing_medium"})]); ok(abs(w[0].t - 1 / 3) < 1e-9 and w[1].t == 1.25 and w[0].t + w[0].dur <= 1.2501, "长音收在换了律动的地方")
    ok([pinned(x, .5) for x in (0, .5, 1 / 3, 2 / 3, .25, .75, 1 / 6, 5 / 6, .125, .2)] == [None] * 2 + [2 / 3] * 2 + [.5] * 6 and pinned(1 / 3, .25) is None, "哪些位置把后半拍钉住")
    # 4c 乐器做不到的事
    I = lambda n, m, d=2, h=1, **k: perform([SNote(4, d, instr(n).best_lo + 5, marks=m, meter=M("4/4")), SNote(4 + d, 1, instr(n).best_lo + 7)], tm, instr(n).family, human=h, rng=R(), inst=instr(n), **k)
    flat = lambda n: len(n.pitch) == 1 or np.ptp(n.pitch[:, 1]) < .07       # 两三音分的浮动不算揉
    for q in ("piano", "harp", "marimba", "harpsichord", "timpani", "church_organ"):
        ok(flat(I(q, [("vib", [])])[0]) and flat(I(q, [("bend", [2])])[0]) == (q != "timpani") and misfit([("vib", [])], instr(q)), f"{q} 不能揉")
        ok(misfit([("swell", [])], instr(q)) and (I(q, [("swell", [])], h=0)[0].gain is None), f"{q} 不能音内渐强")
    ok(not misfit([("roll", [16]), ("cresc", [])], instr("timpani")) and not misfit(["tremolo", "swell"], instr("piano")) and not misfit(["swell", "vib", "glide"], instr("accordion")[0:0] if False else instr("violin")), "滚奏可以渐强")
    ok(flat(I("french_horn", [])[0]) and flat(I("clarinet", [])[0]) and not flat(I("french_horn", [("vib", [])])[0]) and not flat(I("flute", [])[0]) and flat(I("accordion", [])[0]), "圆号、单簧、手风琴默认不揉")
    for q, a_, yes in (("violin", "lunzhi", 0), ("pipa", "lunzhi", 1), ("guitar", "lunzhi", 0), ("flute", "pizz", 0), ("violin", "pizz", 1), ("guzheng", "yaozhi", 1), ("pipa", "yaozhi", 0), ("guqin", "nao", 1), ("french_horn", "hua", 0), ("french_horn", "rip", 1),
                       ("erhu", "gamak", 1), ("piano", "fp", 1), ("harpsichord", "accent", 0), ("organ", "trill", 1), ("dizi", "flutter", 1), ("harp", "pdlt", 1), ("bass", "slap", 1), ("piano", "glide", 1), ("G调梆笛", "打音", 1)):
        ok(bool(misfit([a_], instr(q))) != bool(yes), f"misfit {q} {a_}：{misfit([a_], instr(q))}")
    ok(not misfit(["pizz", "vib"], "synth"), "合成器不限")
    ok(perform([SNote(1, 1, 38, bar_beat=1)], tm, "drums", "dilla", 0, inst=instr("taiko"))[0].t == .5 and perform([SNote(1, 1, 38, bar_beat=1)], tm, "drums", "dilla", 0)[0].t < .5, "太鼓的音高不是键号")
    v = [n.vel for n in perform([SNote(i * .5, .5, 60, bar_beat=i * .5 % 4) for i in range(16)], tm, "harpsichord", human=1, rng=R())]; ok(np.ptp(v) < 1e-9, "羽管键琴没有力度起伏")
    s = line([60, 67], 1); s[0].slur = True; ns = perform(s, tm, "plucked", human=0, inst=instr("harp")); ok(not ns[1].tie and ns[0].dur > .5, "竖琴连线是留响，不是击弦")
    s[0].slur = False; s[0].glide = True; ok(len(perform(s, tm, "plucked", human=0, inst=instr("harp"))) > 3, "竖琴滑音改历音")
    s2 = line([60, 60, 60], 1); s2[0].slur = s2[1].slur = True
    for fam in ("keys", "bowed", "plucked", "mallet", "organ"): ns = perform(s2, tm, fam, human=0); ok(len(ns) == 1 and abs(ns[0].dur / (s2[2].beat + 1 - s2[0].beat) / (60 / tm.bpm(0)) - 1) < .1, f"{fam} 的延音线只起一次音")
    ns = perform(s, tm, "timpani", human=0, inst=instr("timpani")); ok(len(ns) == 2 and abs(pv(ns[0], .5) - 67) < 1e-6 and not ns[1].tie, "定音鼓踏板滑奏")
    lg = lambda n: perform([SNote(i * .5, .5, instr(n).best_lo + 5 + i % 3, bar_beat=i * .5 % 4) for i in range(80)], tm, instr(n).family, human=1, rng=R(), inst=instr(n))
    ok(min(n.dur for n in lg("accordion")) > .2 and min(n.dur for n in lg("flute")) < .17, "手风琴不插换气，长笛要换气")
    # 4d 名字、合并、参数
    for q, w_ in (("mordent", "mordent_up"), ("inverted_mordent", "mordent_down"), ("波音", "方向"), ("turn", "turn_up"), ("勾弦", "pull"), ("颤音", "trill"), ("倚音", "长倚音")):
        try: art_name(q); ok(False, f"{q} 应报错")
        except PerformError as x: ok(w_ in str(x), f"{q} 的解释")
    K7 = {0, 2, 4, 5, 7, 9, 11}; seq = lambda m, k=K7, p=60, f="keys": [round(float(x.pitch[0, 1]), 2) for x in perform([SNote(4, 1, p, marks=[m], key=k)], tm, f, human=0)]
    ok(seq(("顺波音", [])) == [60, 62, 60] and seq(("逆波音", [])) == [60, 59, 60] and seq(("turn_up", [])) == [62, 60, 59, 60] and seq(("逆回音", [])) == [59, 60, 62, 60], "波音回音方向")
    ok(seq(("打音", [])) == [59, 60] and seq(("叠音", [])) == [62, 60] and seq(("kan", [])) == [62, 60] and seq(("赠音", [])) == [60, 62], "打音叠音赠音")
    ok(set(seq(("trill", []), {0, 2, 3, 5, 7, 8, 11}, 68)) == {68, 70}, "和声小调六级颤音取大二度")
    ok(set(seq(("hua", [-12, 300, "penta"]), K7, 64)) <= {52, 55, 57, 60, 62, 64} and {x % 12 for x in seq(("hua", [-12, 300, "penta"]), {9, 11, 0, 2, 4, 5, 7}, 69)} <= {0, 2, 4, 7, 9}, "penta 以本调为宫")
    ok(np.allclose(seq(("rip", []), K7, 72, "keys")[:3], [60, 62.67, 64.98], atol=.01), "上冲音走泛音列")
    mg = lambda a_, b_: [n for n, _ in merge_art(a_, parse_art(b_))]
    ok(mg([("accent", [])], "stacc") == ["accent", "stacc"] and mg([("tenuto", [])], "stacc") == ["tenuto"] and mg([("slide_in", [])], "vib mute") == ["slide_in", "vib", "mute"] and mg([("novib", [])], "vib") == ["novib"] and mg([("trill", [])], "swell") == ["trill", "swell"], "按格合并")
    ok(abs(one([("stacc", []), ("tenuto", [])])[0].dur - .39) < 1e-9, "断奏加保持=次断音")
    try: one([("stacc", []), ("spiccato", [])]); ok(False, "两种时值应报错")
    except PerformError: ok(True, "")
    ok(parse_art("grace [-2,-1] stacc") == parse_art("grace([-2,-1]) stacc") and parse_art("grace [-2,-1]")[0][1]["semi"] == [-2, -1] and parse_art("roll 16 cresc")[0][1]["shape"] == "cresc", "列表与选项参数")
    ok(all(parse_art(f"{n} {' '.join(map(str, bind(n, [])[1].values()))}") == [bind(n, [])] for n in ARTS if not ARTS[n].variadic), "默认参数写成字串再读回来不变")
    ok(parse_art("vib 5 30") == parse_art("vib(5,30)") and parse_art("直式弱音器")[0][1]["kind"] == "straight", "空格写参数")
    br = lambda m, n: float(np.interp(.1, *I(n, m, h=0)[0].bright.T)); ok(br([("mute", ["straight"])], "trombone") > .2 and br([("mute", ["cup"])], "trombone") < -.2 and br([("mute", [])], "violin") < -.2, "直式弱音器更尖，杯式更柔")
    ap = lambda b: (lambda ns: round((ns[1].t - ns[0].t) / (b * .5), 3))(perform([SNote(4, b, 60, marks=[("长倚音", [])])], tm, "keys", human=0))
    ok([ap(b) for b in (1, 2, 1.5, 3, .75, 4)] == [.5, .5, .667, .667, .667, .5], "长倚音：附点音占三分之二")
    hi = lambda q: (lambda y: (y.max(), y.min()))(I(q, [("vib", [5, 40, 0])], h=0)[0].pitch[:, 1] - instr(q).best_lo - 5)
    ok(abs(hi("clean_guitar")[1]) < .02 and hi("nylon_guitar")[1] < -.3 and hi("violin")[1] < -.3 and hi("oud")[1] < -.3 and abs(hi("guzheng")[1]) < .02, "推弦只往上揉，古典吉他与无品的上下都揉")
    ok(abs(one([("harmonic", [3])], "bowed")[0].pitch[0, 1] - 79.02) < .01, "三次泛音高十二度")
    # 5 human=0 等于谱面；种子；偏移上限
    tm2 = TempoMap([(0, 90), (8, 140)], [(4, .5)])
    for fam in FAMILIES:
        s = line([60, 62, 64, 64, 65, 67, 60, 72]); ns = perform(s, tm2, fam, human=0)
        ok(all(n.t == tm2(x.beat) and abs(n.dur - (tm2(x.beat + x.beats) - tm2(x.beat))) < 1e-12 and n.vel == x.vel and n.pitch.tolist() == [[0, x.midi]]
               and n.gain is None and n.bright is None and not n.tie for n, x in zip(ns, s)), f"human=0 不等于谱面 {fam}")
        ok(sig(perform(s, tm2, fam, human=0)) == sig(perform(s, tm2, fam, "mechanical", 1)), f"mechanical {fam}")
        big = line([60 + (i * 7) % 12 for i in range(400)], .5)
        for i, x in enumerate(big): x.phrase = (i // 16, (i % 16) / 16)
        a = perform(big, tm, fam, human=1, rng=R(7)); b = perform(big, tm, fam, human=1, rng=R(7))
        ok(sig(a) == sig(b), f"同种子不同输出 {fam}"); ok(sig(a) != sig(perform(big, tm, fam, human=1, rng=R(8))), f"换种子没变化 {fam}")
        dv = np.array([n.t for n in a]) - np.arange(400) * .25; lim = PROFILES[fam].max_ms / 1000
        ok(np.abs(dv).max() <= lim + 1e-9 and dv.std() > 2e-4, f"偏移越界 {fam} {np.abs(dv).max() * 1000:.1f}ms")
        ok(fam == "drums" or np.corrcoef(dv[:-1], dv[1:])[0, 1] > .25, f"漂移不相关 {fam}")
        ok(max(n.vel for n in a) <= 1 and np.std([n.vel for n in a]) > .01 or fam == "organ", f"力度没有起伏 {fam}") if fam != "harpsichord" else None
    # 6 报错要带最接近的名字；分段覆盖
    def err(f, *w):
        try: f(); return False
        except PerformError as x: return all(k in str(x) for k in w)
    ok(err(lambda: one([("stacato", [])]), "stacato", "stacc"), "拼错演奏法"); ok(err(lambda: one([("论指", [])]), "轮指"), "中文错名")
    ok(err(lambda: get_feel("dila"), "dilla"), "拼错律动"); ok(err(lambda: one([("stacc", [3])]), "ratio", "0.9"), "参数越界"); ok(err(lambda: one([("vib", ["rat=3"])]), "rate"), "参数名错")
    ok(err(lambda: perform(s8, tm, "string"), "bowed"), "族名错"); ok(err(lambda: parse_art("vib(5"), "括号"), "括号没配对")
    ok(art_name("揉弦") == "vib" and art_name("长倚音") == "appoggiatura" and parse_art("vib(5.5, 30) stacc")[1][0] == "stacc", "别名/解析")
    ns = perform(s8, tm, "keys", human=0, art="stacc", sections=[(2, 4, {"art": None, "feel": "swing_medium"})]); ok(abs(ns[0].dur - .125) < 1e-9 and abs(ns[7].t - (3 + 2 / 3) * .5) < 1e-9, "分段覆盖")
    s = line([60]); s[0].marks = [("tenuto", [])]; ok(perform(s, tm, "keys", human=0, art="stacc")[0].dur == .25, "音上记号优先于整轨")
    class K:                                                            # 与 song.py 用法一致的调对象：C 小调
        def pitch(self, d, acc=0, oct=0): return 60 + (0, 2, 3, 5, 7, 8, 10)[(d - 1) % 7] + 12 * ((d - 1) // 7)
    ns = perform([SNote(0, 1, 62, marks=[("trill", [])], key=K())], tm, "keys", human=0); ok({float(n.pitch[0, 1]) for n in ns} == {62., 63.}, "邻音跟调走")
    d = perform([SNote(0, 1, 0, p={"drum": "snare"}), SNote(0, 1, 0, p={"drum": "kick"})], tm, "drums", "laidback", 0); ok({round(n.t, 4) for n in d} == {0., .014}, "按鼓件名认角色")
    n = one([("pizz", [])])[0]; ok(n.art == "pizz" and "art" not in n.p, "音色标签不进 p")
    s = [SNote(i * .5, .5, 60 + i % 5, bar_beat=i * .5 % 4, phrase=(i // 8, 0.0)) for i in range(16)]; ns = perform(s, tm, "winds", human=.5, rng=R())
    ok(ns[7].dur < min(n.dur for n in ns[:7]) - .02 and ns[4].vel > ns[0].vel * .8, "句尾应换气；乐句位置自动补")
    t0 = time.time(); perform([SNote(i * .25, .25, 60 + i % 12, bar_beat=(i * .25) % 4, phrase=(i // 32, i % 32 / 32)) for i in range(4000)], tm, "voice", rng=R()); el = time.time() - t0
    print(f"{cnt[0] - len(fails)}/{cnt[0]} 项通过；演奏法 {len(ARTS)} 个（含别名 {len(ALIAS)} 个名字），律动 {len(FEELS)} 个；4000 音用时 {el:.2f}s；总 {time.time() - t00:.1f}s")
    return not fails


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--doc" in sys.argv: print(doc())
    elif "--test" in sys.argv: sys.exit(0 if test() else 1)
    else: print(__doc__)
