"""导出与反向读入：标准 MIDI、MusicXML 4.0、PDF/PNG 乐谱（总谱与移调分谱）。

    export_song(song, base)            一首曲子 → base.mid、base.musicxml、base.pdf，需要时另出分谱（编排在 engrave.py）
    to_midi(tracks, meta, path)        演奏：秒级时间、弯音、CC11/CC74、踏板、歌词
    to_musicxml(tracks, meta, path)    乐谱：小节、连线、连音、声部、谱号、记号
    to_pdf(xml, pdf) / to_png(xml, png)  用 MuseScore 排版
    from_midi(path) / from_musicxml(path) → (tracks, meta)
    from_snotes(snotes) → measured

track = dict(name, gm_program=0, drums=False, notes=[Note], measured=[...], lyrics=[...])
  gm_program 从 0 数（0=大钢琴，40=小提琴，73=长笛）。
  measured 每项 (起拍, 时值拍, [音名或 MIDI], 力度, 记号list)。一拍恒为四分音符，从 0 起绝对计数。
    音名 "C#4" "Bb3" "F##5" "Bbb3"，微分音 "E4-50"（音分）；MIDI 可为小数。鼓写 GM 鼓键号。音高表为空＝休止。
    力度 0..1 或 "mf" 这样的力度名。记号见 MARKS（python -m yue.export --doc）。
  lyrics 与 measured 等长（或与 notes 等长）；"glo-" 接 "ri-" 接 "a" 表示一个词拆字，"_" 表示拖腔。
  可选：transpose=(自然音级差, 半音差) 实音减谱面音；drum_names={键号: 名}；dirs=[(拍, 'dyn'|'cresc'|'dim'|'stop'|'ped'|'pedup'|'text', 值)]；
        fill=True 鼓谱把短击写满到下一击或拍末；voice=True 人声（力度写在谱上方）；staves=("G2", "F4") 几行谱各用什么谱号（记号 staff:2 指定在第几行）；
        clefs=(…) 只在这几种谱号里选，concert_clefs 只管实音总谱；abbr 缩写；group 方括号分组；cc={控制器: [(拍, 数值)]} 整轨的自动化；written=[(起秒, 止秒, 谱面音高)] 供 MIDI 定键号。
  只给 measured 时，to_midi 按 meta 的速度自行生成演奏。
meta = dict(全部可省)
  title, composer, subtitle
  tempo    [(拍, 每分钟四分音符数)] 或 ir.TempoMap；相邻点之间匀变，突变就在同一拍按先后写两个点
  units    {每分钟四分音符数: 'q' 'q.' 'h' 'e'…}  速度记号用哪种音符写；不给按拍号定
  holds    [(拍, 额外秒数)]  延长号停顿
  time_map [(拍, 秒)]        有自由速度时直接给拍→秒对照，优先于 tempo
  meters   [(拍, "7/8" 或 "2+2+3/8")]
  keys     [(拍, "Am" "Eb" "D dorian" "G 徵"，或 theory.Key)]
  sections [(拍, 名称)]   chords [(拍, "Cmaj7/E" 或 theory.Chord)]
  pickup   弱起小节的拍数   swing "Swing" 这类律动字样，或 [(拍, "Shuffle"), (拍, "Straight 16ths")]
  a4       标准音高 Hz，不写 = 440；MIDI 写成各通道的主调音（音符号不变），谱上注一行字
  repeats  [(起拍, 止拍, 次数)]   endings [(起拍, 止拍, "1")]   只画在谱上，不展开
  words    [(拍, "慢板" "Allegro")] 速度文字   cues [(拍, "0:38.0 门打开")] 画面点   free [(起拍, 止拍)] 散板：不印拍号与速度数字、小节线画虚线
  note     谱首的一句说明
"""
import copy
import difflib
import glob
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from math import lcm
from pathlib import Path

import mido
import numpy as np

from .env import EnvFault, musescore
from .grid import YueError
from .ir import Note, TempoMap, curve, sample_curve
from .lyrics import printed
from .meter import Meter, NOTE_LEN

PPQ = 960
BEND_RANGE = 48


class ExportError(YueError):
    pass


def _nearest(word, options):
    hit = difflib.get_close_matches(str(word), list(options), 1, 0.4)
    return f"最接近的是 {hit[0]!r}。" if hit else ""


# ───────────────────────── 记号 ─────────────────────────
DYNAMICS = {"pppp": .08, "ppp": .16, "pp": .27, "p": .39, "mp": .51, "mf": .63, "f": .75, "ff": .87, "fff": .96, "ffff": 1.0,
            "sfz": .87, "sf": .82, "fz": .82, "rf": .75, "rfz": .78, "fp": .75, "sffz": .95, "sfp": .82}
_LEVELS = ["ppp", "pp", "p", "mp", "mf", "f", "ff", "fff"]
_ACCENTS = {"sfz", "sf", "fz", "rf", "rfz", "fp", "sffz", "sfp"}       # 只管这一个音的力度记号

# 名称: (MusicXML 分组, 标签, 说明)
MARKS = {
    "staccato": ("articulations", "staccato", "断奏"),
    "staccatissimo": ("articulations", "staccatissimo", "极短断奏"),
    "tenuto": ("articulations", "tenuto", "保持"),
    "portato": ("articulations", "detached-legato", "次断奏"),
    "accent": ("articulations", "accent", "重音"),
    "marcato": ("articulations", "strong-accent", "强重音"),
    "spiccato": ("articulations", "spiccato", "跳弓"),
    "breath": ("articulations", "breath-mark", "换气"),
    "caesura": ("articulations", "caesura", "中断"),
    "scoop": ("articulations", "scoop", "从下方滑入"),
    "plop": ("articulations", "plop", "从上方落入"),
    "doit": ("articulations", "doit", "向上甩出"),
    "fall": ("articulations", "falloff", "向下坠落"),
    "trill": ("ornaments", "trill-mark", "颤音；trill:# trill:b trill:n 给上方音加临时记号；波音同样写，回音写上/下两个，如 turn-up:b/n turn-up:/#"),
    "mordent-down": ("ornaments", "mordent", "逆波音：本音-下邻-本音（带竖线的记号）"),
    "mordent-up": ("ornaments", "inverted-mordent", "顺波音：本音-上邻-本音（不带竖线）"),
    "turn-up": ("ornaments", "turn", "回音：上邻-本音-下邻-本音"),
    "turn-down": ("ornaments", "inverted-turn", "逆回音：下邻-本音-上邻-本音"),
    "shake": ("ornaments", "shake", "铜管 shake"),
    "tremolo": ("ornaments", "tremolo", "震音；tremolo:3 指定斜杠数"),
    "up-bow": ("technical", "up-bow", "上弓"),
    "down-bow": ("technical", "down-bow", "下弓"),
    "harmonic": ("technical", "harmonic", "泛音"),
    "string": ("technical", "string", "只管这一个音的指定弦（圈码）；string:2"),
    "open": ("technical", "open-string", "空弦/开放"),
    "stopped": ("technical", "stopped", "闷音/阻塞"),
    "snap-pizz": ("technical", "snap-pizzicato", "巴托克拨弦"),
    "bend": ("technical", "bend", "推弦；bend:2 为推高几个半音，负数为放低；bend:2p 先推好再弹"),
    "fermata": ("", "fermata", "延长号"),
    "arpeggio": ("", "arpeggiate", "琶音；arpeggio:down 由高到低"),
    "slur-start": ("span", "slur", "连线从此音起；可带编号 slur-start:2"),
    "slur-stop": ("span", "slur", "连线到此音止"),
    "gliss": ("line", "glissando", "刮奏线，连到下一音"),
    "slide": ("line", "slide", "滑音线，连到下一音"),
    "cresc-start": ("dir", "wedge", "渐强从此音起"),
    "dim-start": ("dir", "wedge", "渐弱从此音起"),
    "wedge-stop": ("dir", "wedge", "渐强/渐弱到此音末尾止"),
    "ped-start": ("dir", "pedal", "踩下延音踏板"),
    "ped-stop": ("dir", "pedal", "此音末尾抬踏板"),
    "dash-start": ("dir", "dashes", "从此音起的文字加虚线，写明管到哪里；dash-start:sul G"),
    "dash-stop": ("dir", "dashes", "虚线到此音末尾止"),
    "let-ring": ("ring", "", "让它自己响完：音头后一条短弧"),
    "ghost": ("head", "", "幽灵音：小一号的符头；ghost:38,42 只管和弦里的这几个音"),
    "dead": ("head", "", "闷死的音：叉形符头"),
    "pizz": ("words", "pizz.", "拨弦"),
    "arco": ("words", "arco", "恢复弓奏"),
    "con-sord": ("words", "con sord.", "加弱音器"),
    "senza-sord": ("words", "senza sord.", "去弱音器"),
    "sul-pont": ("words", "sul pont.", "靠码"),
    "sul-tasto": ("words", "sul tasto", "靠指板"),
    "acciaccatura": ("grace", "", "短倚音；acciaccatura:D5 或 acciaccatura:D5,E5"),
    "appoggiatura": ("grace", "", "长倚音；appoggiatura:D5"),
    "text": ("words", "", "任意表情文字；text:dolce"),
    "voice": ("voice", "", "指定声部 1..4；voice:2"),
    "staff": ("voice", "", "几行谱里的第几行；staff:2"),
    "cut": ("voice", "", "这个音在第几拍处断成延音线；cut:1.5"),
    "src": ("voice", "", "各音出自第几条源轨，谱上不印，读回核对用；src:0,2"),
    "lyric": ("lyric", "", "这个音唱的字；lyric:月"),
}
MARK_ALIASES = {"(": "slur-start", ")": "slur-stop", "<": "cresc-start", ">": "dim-start", "!": "wedge-stop"}
# perform.ARTS 的演奏法 → 谱面记号
_ARTS = {"stacc": "staccato", "staccatissimo": "staccatissimo", "tenuto": "tenuto", "portato": "portato", "spiccato": "spiccato",
         "martele": "staccatissimo", "accent": "accent", "marcato": "marcato", "sfz": "sfz", "fp": "fp", "ghost": "ghost", "dead": "dead",
         "harmonic": "harmonic", "snap_pizz": "snap-pizz", "tremolo": "tremolo:3", "chan": "tremolo:3", "roll": "tremolo:3", "shake": "shake",
         "buzz": "tremolo:3", "lunzhi": "tremolo:3", "yaozhi": "tremolo:3", "scoop": "scoop", "meend": "scoop", "zhu": "plop",
         "fall": "fall", "doit": "doit", "glide": "slide", "breath": "breath", "let_ring": "let-ring",
         "rip": "scoop", "choke": "text:choke", "tap": "text:T", "sautille": ("staccato", "text:sautillé"), "finger_tremolo": "text:fing.trem.", "zengyin": "text:赠音", "yin": "text:吟", "nao": "text:猱", "kan": "text:颤", "hua": "text:gliss.", "rake": "text:rake"}
_ORNS = {"trill": ("trill", [True]), "mordent_up": ("mordent-up", [True]), "mordent_down": ("mordent-down", [False]), "turn_up": ("turn-up", [True, False]), "turn_down": ("turn-down", [True, False]),
         "inverted_mordent": ("mordent-up", [True]), "mordent": ("mordent-down", [False]), "turn": ("turn-up", [True, False]), "inverted_turn": ("turn-down", [True, False])}      # 记号和它用到的邻音（True 上、False 下）；末四个是旧名
_ONCE = {"sautille", "finger_tremolo", "kan", "yin", "nao", "ratchet", "stutter"}                # 连着多个音都有时只在头一个写字
_SILENT = {"swell", "cresc", "dim", "vib", "novib", "legato", "detache", "glide", "cents", "v", "late", "string"}           # 由 engrave 另行处理，或谱面本就不写
# 音色类演奏法：谱上只在开始和结束处写字
_TONES = {"pizz": ("pizz.", "arco"), "col_legno": ("col legno", "arco"), "una_corda": ("una corda", "tre corde"), "pdlt": ("p.d.l.t.", "pos. ord."), "hard_mallet": ("hard mallets", "ord. mallets"), "soft_mallet": ("soft mallets", "ord. mallets"), "sul_pont": ("sul pont.", "pos. ord."), "sul_tasto": ("sul tasto", "pos. ord."),
          "palm": ("P.M.", "ord."), "slap": ("slap", "ord."), "pop": ("pop", "ord."), "falsetto": ("falsetto", "ord."),
          "breathy": ("airy", "ord."), "slap_tongue": ("slap tongue", "ord."), "growl": ("growl", "ord."), "flutter": ("flz.", "ord.")}
_MUTE = {"straight": "straight mute", "cup": "cup mute", "harmon": "harmon mute", "plunger": "plunger mute", "bucket": "bucket mute", "stopped": "+ (stopped)"}


def _tone_words(a, args, inst):
    """音色类演奏法 → (开始处写的字, 恢复时写的字)。弱音器写明是哪一种：弓弦 con sord.，铜管按器具，手或布闷住的写 muted"""
    if a != "mute":
        return _TONES[a]
    kind = next((x for x in args or () if isinstance(x, str) and x in _MUTE), None)
    fam = getattr(inst, "family", None)
    if fam == "brass" or kind:
        return _MUTE[kind or "straight"], "open"
    return ("con sord.", "senza sord.") if fam in ("bowed", None) else ("muted", "open") if fam in ("drums", "timpani") else ("muted", "ord.")


_ZH = {"erhu", "gaohu", "zhonghu", "banhu", "jinghu", "gehu", "matouqin", "pipa", "sanxian", "guzheng", "guqin", "ruan", "zhongruan", "daruan", "liuqin", "yueqin", "yangqin", "konghou", "dizi", "xiao", "sheng", "suona", "xun", "hulusi", "guanzi", "bawu"}
_chinese = lambda inst: getattr(inst, "name", "").split("_in_")[0] in _ZH      # 这些乐器的谱上写中文


_NEEDS_ARG = {"acciaccatura", "appoggiatura", "text", "voice", "lyric", "staff", "src", "cut", "string", "dash-start"}


def _string(n, k):
    """指定弦只管标着的音：弓弦写 sul G，胡琴写内、外，拨弦写圈码；那根弦上按不出的不写 → (记号, 连着几个音时用虚线管住的字)"""
    st = sorted(getattr(n.inst, "strings", ()) or (), reverse=True)
    if not 1 <= k <= len(st) or n.midi < st[k - 1] - .6:
        return None, None
    if len(st) == 2:
        return "text:" + "外内"[k - 1], None
    if getattr(n.inst, "family", None) == "bowed":
        w = f"sul {'C C# D Eb E F F# G Ab A Bb B'.split()[int(st[k - 1]) % 12]}"
        return f"text:{w}", w
    return f"string:{k}", None


def _mark(raw, where):
    """记号文字 → (名称, 参数)；力度名归到 ('dynamics', 名)"""
    name, _, arg = str(raw).partition(":")
    name = MARK_ALIASES.get(name, name)
    if name in DYNAMICS:
        return "dynamics", name
    if name not in MARKS:
        raise ExportError(f"{where}：不认识的记号 {raw!r}。{_nearest(name, [*MARKS, *DYNAMICS])}"
                          f"合法记号：{' '.join(MARKS)}；力度：{' '.join(DYNAMICS)}")
    if name in _NEEDS_ARG and not arg:
        raise ExportError(f"{where}：记号 {name!r} 要带参数，写法见「{MARKS[name][2]}」")
    if name == "voice" and arg not in "1234":
        raise ExportError(f"{where}：voice 只能是 1..4，收到 {arg!r}")
    return name, arg


# ───────────────────────── 音高、调、和弦 ─────────────────────────
_LET = "CDEFGAB"
_STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_LOF = "FCGDAEB"
_NAME = re.compile(r"^([A-Ga-g])(##|x|#|bb|b|♯|♭|)(-?\d+)([+-]\d+(?:\.\d+)?)?$")
_ACC = {"": 0, "#": 1, "♯": 1, "x": 2, "##": 2, "b": -1, "♭": -1, "bb": -2}
_MODES = {"major": 0, "ionian": 0, "minor": -3, "aeolian": -3, "dorian": -2, "phrygian": -4,
          "lydian": 1, "mixolydian": -1, "locrian": -5}


def parse_pitch(p, fifths=0, minor=False, where="音高"):
    """音名或 MIDI → (step, alter, octave)；alter 含微分音小数。只给 MIDI 时按调号猜同音异名。"""
    if isinstance(p, str):
        m = _NAME.match(p.strip())
        if not m:
            try:
                p = float(p)
            except ValueError:
                raise ExportError(f"{where}：音名 {p!r} 写法不对，应如 C4、F#5、Bb3、E4-50（末尾为音分）") from None
        else:
            return m[1].upper(), _ACC[m[2]] + float(m[4] or 0) / 100, int(m[3])
    p = float(p)
    if not 0 <= p <= 127:
        raise ExportError(f"{where}：MIDI 音高 {p} 超出 0..127")
    n = int(np.floor(p + 0.5))
    lo = fifths - (3 if minor else 4)
    f = lo + (n * 7 - lo) % 12                 # 五度圈上落在调性附近的那个拼写
    step, alter = _LOF[(f + 1) % 7], (f + 1) // 7
    return step, alter + round(p - n, 4), (n - alter - _STEP[step]) // 12 - 1


def midi_of(p):
    s, a, o = parse_pitch(p) if not isinstance(p, tuple) else p
    return round(12 * (o + 1) + _STEP[s] + a, 4)


def pitch_name(step, alter, octave):
    whole = int(np.floor(alter + 0.5)) if abs(alter % 1 - .5) > 1e-6 else int(alter)
    cents = round((alter - whole) * 100, 2)
    acc = {0: "", 1: "#", 2: "##", -1: "b", -2: "bb"}[whole]
    return f"{step}{acc}{octave}" + (f"{cents:+g}" if cents else "")


def spelled(midi, dia, shift=0):
    """MIDI + 自然音级序号（C0=0）→ 音名；升降超过两个或没有拼写时返回 None。微分音就近取四分之一音"""
    if dia is None:
        return None
    dia = int(dia) + shift
    o, l = divmod(dia, 7)
    x = midi - (12 * (o + 1) + _STEP[_LET[l]])
    h = round(x)
    a = h if abs(x - h) < .3 else np.floor(x) + .5
    return pitch_name(_LET[l], a, o) if abs(a) <= 2.01 else None


def spell(midi, key=None, chord=None, shift=0, up=None):
    """没有拼写的音：和弦音跟和弦拼，其余按调的级数拼；调外音上行写升、下行写降（up=True/False）"""
    r = lambda letter: letter + 7 * round((midi - 12 - _STEP[_LET[letter % 7]]) / 12)
    if chord is not None and getattr(chord, "root_pc", None) is not None:
        root = _root_letter(chord)
        x = (midi - chord.root_pc) % 12
        d = next((d for d, iv in chord.tones or () if d and abs((iv - x + 6) % 12 - 6) < .3), None)
        if root is not None and d:
            hit = spelled(midi, r((root + d - 1) % 7), shift)
            if hit:
                return hit
        if root is not None and up is None:                # 排列里带出的九、十一、十三音，按离根音几度拼
            k = {1: 1, 2: 1, 3: 1, 5: 3, 6: 3, 8: 5, 9: 5}.get(round(x) % 12)
            hit = k and spelled(midi, r((root + k) % 7), shift)
            if hit and abs(x - round(x)) < .3:
                return hit
    sc = getattr(key, "scale", None)
    if sc is not None and (sc.parent or len(sc.steps) == 7) and str(key.tonic)[:1] in _LET:
        d, acc, _ = key.degree_of(midi)
        if up is not None and abs(acc) > .7:           # 升四级上行、降七级下行：换到另一侧的邻级
            vals = sc.parent or sc.steps
            q = (midi - key.tonic_pc) % 12
            near = [i for i, v in enumerate(vals, 1) if abs((q - v + 6) % 12 - 6 - (1 if up else -1)) < .3]
            d = near[0] if near else d
        hit = spelled(midi, r((_LET.index(key.tonic[0]) + d - 1) % 7), shift)
        if hit:
            return hit
    f, mode, _s = signature(key) if key is not None else (0, "major", 0)
    s, a, o = parse_pitch(midi, f, mode == "minor")
    return spelled(midi, _LET.index(s) + 7 * o) or pitch_name(s, a, o)


def _tonic_fifths(tonic):
    m = re.match(r"([A-G])((?:#|b|x)*)", tonic)
    return _LOF.index(m[1]) - 1 + 7 * sum({"#": 1, "b": -1, "x": 2}[c] for c in m[2])


@lru_cache(512)
def signature(key):
    """调 → (升降号数, 调式名, 字母平移)。任何音阶都有结果：五声取母调（宫），和声/旋律小调取主音小调，
    其余取与音阶最合的调号，音阶里多出来的变化音写临时记号；对称音阶与十二音不写调号。
    升降号超过 7 个时换同音异名的调，字母平移 ±1 表示谱上所有音名都要跟着换。"""
    if isinstance(key, tuple):
        return (*key, "major", 0)[:3] if len(key) < 3 else key
    if isinstance(key, str):
        m = re.match(r"^([A-Ga-g])([#b♯♭]?)\s*(m|min|maj|[a-z]+)?$", key.strip())
        mode = {"m": "minor", "min": "minor", "maj": "major", None: "major"}.get(m[3], m[3]) if m else ""
        if mode not in _MODES:
            from .theory import Key
            try:
                return signature(Key.parse(key))
            except ValueError as e:
                raise ExportError(f"调 {key!r}：{e}") from None
        f = _LOF.index(m[1].upper()) - 1 + 7 * _ACC[m[2]] + _MODES[mode]
    else:
        sc = key.scale
        name = sc.name
        if name in _MODES:
            f, mode = _tonic_fifths(key.tonic) + _MODES[name], name
        else:
            steps = sc.parent or sc.steps
            if name in ("kuyin", "huanyin"):              # 秦腔苦音、欢音都是徵调，调号随宫
                from .theory import SCALES
                steps = SCALES["zhi"].parent or SCALES["zhi"].steps
            clean = re.fullmatch(r"(?:yayue|yanyue)_(\w+)", name)         # 雅乐、燕乐的变徵、清羽、闰是偏音，调号仍随宫
            if clean:
                from .theory import SCALES
                steps = SCALES["qingyue_" + clean[1]].steps
            pcs = sorted({round((key.tonic_pc + x) % 12, 3) % 12 for x in steps})
            rel = {round(x) % 12 for x in steps if abs(x - round(x)) < .3}
            minor = 3 in rel and 4 not in rel
            home = _tonic_fifths(key.tonic) - (3 if minor else 0)
            mode = "minor" if minor else "major"
            sym = any(rel == {(x + k) % 12 for x in rel} for k in range(1, 12))
            if sym or len(steps) > 8 or abs(getattr(sc, "period", 12) - 12) > 1e-6:
                f, mode = 0, "none"
            else:
                miss = lambda f: sum(min(abs((x - (7 * k) % 12 + 6) % 12 - 6) for k in range(f - 1, f + 6)) > .3 for x in pcs)
                f = min(range(home - 7, home + 8), key=lambda f: (miss(f), abs(f - home)))
                if miss(f) and 11 in rel and miss(home) <= 3:
                    f = home                                              # 有导音：主音的大调或小调调号
    s = 1 if f > 7 else -1 if f < -7 else 0
    return f - 12 * s, mode, s


def modal_signature(key):
    """带中立音的七声调（木卡姆、波斯调）：每个字母升降多少 → {字母: 半音数}，中立音写成四分之一降、升，调号照着写；别的调返回 None"""
    if isinstance(key, str):
        from .theory import Key
        try:
            key = Key.parse(key)
        except ValueError:
            return None
    par = getattr(getattr(key, "scale", None), "parent", None)
    if not par or len(par) != 7 or key.scale.name in ("kuyin", "huanyin") or abs(getattr(key.scale, "period", 12) - 12) > 1e-6 \
            or not any(.3 < x % 1 < .7 for x in par) or any(abs(x * 2 - round(x * 2)) > .24 for x in par):
        return None
    out = {}
    for i, x in enumerate(par):
        s = _LET[(_LET.index(key.tonic[0]) + i) % 7]
        a = round(((key.tonic_pc + x - _STEP[s] + 6) % 12 - 6) * 2) / 2
        if a:
            out[s] = a
    return out if all(abs(a) < 2 for a in out.values()) else None


def _sig(f):
    """升降号数 → {字母: 升降}"""
    return {s: a for i, s in enumerate(_LOF) if (a := (1 if i < f else 0) - (1 if 6 - i < -f else 0))}


def parse_key(k, where="调号"):
    """→ (升降号数, 调式名)"""
    return signature(k)[:2]


def key_name(fifths, mode="major"):
    mode = mode if mode in _MODES else "major"
    f = fifths - _MODES[mode]
    tonic = _LOF[(f + 1) % 7] + {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}[(f + 1) // 7]
    return tonic + {"major": "", "minor": "m"}.get(mode, " " + mode)


# 后缀 → (MusicXML kind, 附加音级)
_CHORDS = {"": ("major", ""), "m": ("minor", ""), "7": ("dominant", ""), "maj7": ("major-seventh", ""), "m7": ("minor-seventh", ""),
           "mmaj7": ("major-minor", ""), "dim": ("diminished", ""), "dim7": ("diminished-seventh", ""), "aug": ("augmented", ""),
           "aug7": ("augmented-seventh", ""), "m7b5": ("half-diminished", ""), "6": ("major-sixth", ""), "m6": ("minor-sixth", ""),
           "69": ("major-sixth", "9"), "9": ("dominant-ninth", ""), "maj9": ("major-ninth", ""), "m9": ("minor-ninth", ""),
           "11": ("dominant-11th", ""), "maj11": ("major-11th", ""), "m11": ("minor-11th", ""), "13": ("dominant-13th", ""),
           "maj13": ("major-13th", ""), "m13": ("minor-13th", ""), "sus2": ("suspended-second", ""), "sus4": ("suspended-fourth", ""),
           "sus": ("suspended-fourth", ""), "7sus4": ("suspended-fourth", "7"), "9sus4": ("suspended-fourth", "7 9"),
           "7sus": ("suspended-fourth", "7"), "5": ("power", ""), "alt": ("other", ""), "7alt": ("other", "")}
_CHORD_SPELL = [("△", "maj"), ("Δ", "maj"), ("ø7", "m7b5"), ("ø", "m7b5"), ("°", "dim"), ("+", "aug"), ("min", "m"), ("-", "m"),
                ("M", "maj"), ("6/9", "69"), ("(", ""), (")", ""), (",", ""), (" ", "")]


def parse_chord(c, where="和弦"):
    """'Bbm7b5/E' → (根音step, 根音alter, kind, 原后缀, [(alter, 音级, 'add'|'alter'|'subtract')], (低音step, alter)|None)"""
    if str(c).strip().upper().rstrip(".") in ("N.C", "NC"):
        return None, 0, "none", "N.C.", [], None
    m = re.match(r"^([A-G])((?:#|b|♯|♭)*)(.*?)(?:/([A-G])((?:#|b|♯|♭)*))?$", str(c).strip())
    if not m:
        raise ExportError(f"{where}：和弦 {c!r} 写法不对，应以大写根音开头，如 Am7、F#m7b5、C/E")
    q = m[3]
    for a, b in _CHORD_SPELL:
        q = q.replace(a, b)
    q = "maj7" if m[3] in ("△", "Δ") else "" if q == "maj" else q
    base = max((k for k in _CHORDS if q.startswith(k)), key=len)
    kind, extra = _CHORDS[base]
    rest = q[len(base):]
    degs = re.findall(r"([#b]?)(\d+)", extra + " " + rest)
    if re.sub(r"(?:add)?[#b]?\d+", "", rest):              # 少见写法：谱上照原文印
        kind, degs = "other", []
    acc = lambda s: s.count("#") + s.count("♯") - s.count("b") - s.count("♭")
    return (m[1], acc(m[2]), kind, m[3], [({"": 0, "#": 1, "b": -1}[a], int(d), "alter" if d == "5" else "add") for a, d in degs],
            (m[4], acc(m[5])) if m[4] else None)


def _root_letter(ch):
    r = getattr(ch, "root_dia", None)
    if r is not None:
        return int(r) % 7
    m = re.match(r"[A-G]", getattr(ch, "symbol", "") or "")
    return _LET.index(m[0]) if m else None


def _pc_name(letter, pc):
    """字母 0–6 与音级 → (step, alter)"""
    return _LET[letter % 7], int(round((pc - _STEP[_LET[letter % 7]] + 6) % 12 - 6))


_TRIADS = {(4, 7): "major", (3, 7): "minor", (3, 6): "diminished", (4, 8): "augmented"}
_SEVENTHS = {(4, 7, 10): "dominant", (4, 7, 11): "major-seventh", (3, 7, 10): "minor-seventh", (3, 7, 11): "major-minor",
             (3, 6, 10): "half-diminished", (3, 6, 9): "diminished-seventh", (4, 8, 10): "augmented-seventh",
             (4, 7, 9): "major-sixth", (3, 7, 9): "minor-sixth"}
_EXT = {"dominant": "dominant", "major-seventh": "major", "minor-seventh": "minor"}


def chord_parts(ch):
    """theory.Chord → 与 parse_chord 同形的元组；音集与说不清的叠置返回 None（不冒充和弦符号）"""
    if ch.root_pc is None:
        return None, 0, "none", "N.C.", [], None
    root = _root_letter(ch)
    if root is None or ch.kind == "set" or not ch.tones:
        return None
    step, alter = _pc_name(root, ch.root_pc)
    text = re.sub(r"/[A-G][#b]*$", "", ch.symbol or "")
    text = re.sub(r"^[A-G][#b]*", "", text)
    bass = None
    if ch.bass_pc is not None and abs((ch.bass_pc - ch.root_pc + 6) % 12 - 6) > .3:
        b = getattr(ch, "bass_dia", None)
        if b is None:
            iv = (ch.bass_pc - ch.root_pc) % 12
            d = next((d for d, x in ch.tones if d and abs((x - iv + 6) % 12 - 6) < .3), None)
            m = re.search(r"/([A-G])[#b]*$", ch.symbol or "")
            b = _LET.index(m[1]) if m else root + d - 1 if d else _LET.index(parse_pitch(60 + ch.bass_pc % 12)[0])
        bass = _pc_name(int(b), ch.bass_pc)
    tones = [(d, x) for d, x in ch.tones]
    if "alt" in text:                                     # 变化属和弦的习惯写法就是 7alt，不逐个列变化音；种类写 other，排版软件才照文字印（写 dominant 它只印 7）
        return step, alter, "other", text, [], bass
    if any(abs(x - round(x)) > .3 for _, x in tones):
        return step, alter, "other", text, [], bass
    t = {}
    for d, x in tones:
        t.setdefault(int(d), []).append(int(round(x)))
    degs = []
    third = t.pop(3, [None])[0]
    sus = next((d for d in (4, 2) if third is None and d in t and t[d][0] in (5, 2)), None)
    fifths = t.pop(5, []) + ([t.pop(4)[0]] if 4 in t and t[4][0] == 6 else [])
    fifth = 7 if 7 in fifths else fifths[0] if fifths else None
    sev = t.pop(7, [None])[0]
    if sev is None and 6 in t:
        sev = t.pop(6)[0]
    if sus:
        t.pop(sus)
        kind = {4: "suspended-fourth", 2: "suspended-second"}[sus]
        degs += [(sev - 10, 7, "add")] if sev in (10, 11) else [(0, 6, "add")] if sev == 9 else []
        degs += [(fifth - 7, 5, "alter")] if fifth not in (7, None) else []
    elif third is None:
        kind = "power" if sev is None else {10: "dominant", 11: "major-seventh", 9: "major-sixth"}.get(sev, "other")
        degs += [(0, 3, "subtract")] if sev is not None else []
    else:
        f5 = 7 if fifth is None else fifth
        if sev is None:
            kind = _TRIADS.get((third, f5))
            if kind is None:
                kind = "major" if third == 4 else "minor"
                degs.append((f5 - 7, 5, "alter"))
        else:
            kind = _SEVENTHS.get((third, f5, sev)) if not (f5 == 8 and "#5" in text) else None      # 写的是 7#5 就印 7#5
            if kind is None:
                kind = _SEVENTHS.get((third, 7, sev))
                if kind:
                    degs.append((f5 - 7, 5, "alter"))
                else:                                                      # 如减三和弦加大七度
                    kind = _TRIADS.get((third, f5), "major" if third == 4 else "minor")
                    degs.append((sev - 10, 7, "add"))
        if fifth is None:
            degs.append((0, 5, "subtract"))
    ext = {d: [x - {9: 14, 11: 17, 13: 21, 2: 2, 4: 5, 6: 9}.get(d, x) for x in v] for d, v in t.items() if d > 1}
    moved = []
    if kind in _EXT and ext.get(9) and sev in (10, 11) and (0 in ext[9] or 0 in ext.get(13, ()) or 0 in ext.get(11, ())):      # 九、十一、十三：有九音才升格；13b9 是十三和弦把九音降半音，不是 7b9 另加 13
        top = 13 if 0 in ext.get(13, ()) else 11 if 0 in ext.get(11, ()) else 9
        kind = _EXT[kind] + {9: "-ninth", 11: "-11th", 13: "-13th"}[top]
        if 0 not in ext[9]:
            moved = [(ext[9].pop(0), 9, "alter")]
        for d in (9, 11, 13):
            if d <= top and 0 in ext.get(d, ()):
                ext[d].remove(0)
        if top > 9 and third is None and not re.search(r"(no|omit)3", text):      # 十一和弦照例不弹三音，用不着注明
            degs.remove((0, 3, "subtract"))
    degs += [(a, 5, "alter") for a in sorted({x - 7 for x in fifths if x != fifth})] + moved
    degs += [(a, d, "add") for d, v in sorted(ext.items()) for a in v]
    return step, alter, kind, text, degs, bass


# ───────────────────────── 时间：拍、小节、速度 ─────────────────────────
_GRID = [1, 2, 4, 3, 8, 6, 5, 16, 12, 7, 10, 24, 32, 20, 14, 9, 28, 48]


def snap(x, tol=2e-3):
    """拍数 → 能写在谱上的分数（二分、三/五/七/九连音及其嵌套）；太散的落到最近的 1/16 拍或 1/12 拍"""
    if isinstance(x, F):
        return x
    x = float(x)
    q = F(x).limit_denominator(192)
    if abs(q - F(x)) < 1e-6 and _odd(q.denominator) in (1, 3, 5, 7, 9, 11, 13, 15, 21, 25, 27, 35, 45):
        return q
    for d in _GRID:
        r = round(x * d)
        if abs(r / d - x) <= tol:
            return F(r, d)
    return min((F(round(x * d), d) for d in (16, 12)), key=lambda q: abs(float(q) - x))


def _odd(d):
    while d % 2 == 0:
        d //= 2
    return d


def _meter(m, where="拍号"):
    """→ Meter。读外来文件时遇到没写分组的 7/8 之类，按最常见的分法补上"""
    if isinstance(m, Meter):
        return m
    try:
        return Meter.parse(str(m))
    except YueError as e:
        k = re.fullmatch(r"(5|7|10|11|13)/(8|16|32)", str(m).strip())
        if k:
            return Meter.parse({"5": "3+2", "7": "2+2+3", "10": "3+3+2+2", "11": "3+3+3+2", "13": "3+3+3+2+2"}[k[1]] + "/" + k[2])
        raise ExportError(f"{where}：{e}") from None


@dataclass(frozen=True, eq=False)
class _Lattice:
    """一段时间里哪儿重哪儿轻：小节由 Meter 得来；连音内部由 n 个等分单位得来。位置用分数，四分音符为 1"""
    bar: F
    heads: tuple          # 次强拍
    beats: tuple          # 各拍起点
    groups: tuple         # 每拍长
    unit: F               # 分母单位；拍长大于它时拍内先按它划分
    kind: str             # simple | quad | compound | additive | tuplet

    @staticmethod
    @lru_cache(256)
    def of(m):
        q = lambda x: F(x).limit_denominator(64)
        kind = "compound" if m.compound else "additive" if max(m.groups) > 1 else "quad" if m.num == 4 or m.num == 2 else "simple"
        return _Lattice(q(m.bar), tuple(map(q, m.heads)), tuple(map(q, m.beats)), tuple(g * F(4, m.den) for g in m.groups), F(4, m.den), kind)

    @staticmethod
    @lru_cache(256)
    def tuplet(n, unit):
        return _Lattice(n * unit, (), tuple(i * unit for i in range(n)), (unit,) * n, unit, "tuplet")

    @lru_cache(65536)
    def level(self, x):
        """0 小节线  1 次强拍  2 拍  3 拍内主要划分  往下每细分一层加 1"""
        if x == 0 or x == self.bar:
            return 0
        if x in self.heads:
            return 1
        i = bisect_right(self.beats, x) - 1
        rel, size, lv = x - self.beats[i], self.groups[i], 2
        if rel == 0:
            return 2
        if size > self.unit:
            size, lv = self.unit, 3
            if rel % size == 0:
                return 3
        while rel % size and lv < 12:
            size, lv = size / 2, lv + 1
        return lv


class _Bars:
    """小节表：start[i]、length[i]、lat[i]（强弱格）、off[i]（弱起小节从整小节的哪里开始）；meter_at[i] 仅在变拍处有值"""

    def __init__(self, meta, end):
        meters = _points(meta, "meters", [(0, "4/4")])
        if meters[0][0] > 0:
            meters.insert(0, (F(0), "4/4"))
        self.pickup = snap(meta.get("pickup") or 0)
        self.start, self.length, self.lat, self.off, self.meter_at, self.meter = [], [], [], [], {}, []
        pos, cur, i = F(0), None, 0
        while pos < end or not self.start or i < len(meters):
            if i < len(meters) and meters[i][0] <= pos:
                if meters[i][0] < pos:
                    raise ExportError(f"meters 第 {i + 1} 项：拍号 {meters[i][1]!r} 放在第 {float(meters[i][0]):g} 拍，"
                                      f"不在小节线上；相邻的小节线在 {float(self.start[-1]):g} 和 {float(pos):g}")
                cur = _meter(meters[i][1], f"meters 第 {i + 1} 项")
                if not self.meter or cur.text != self.meter[-1].text:
                    self.meter_at[len(self.start)] = cur
                i += 1
            lat = _Lattice.of(cur)
            size, off = lat.bar, F(0)
            if not self.start and self.pickup:
                if self.pickup >= size:
                    raise ExportError(f"pickup={float(self.pickup):g} 拍，应小于一小节的 {float(size):g} 拍")
                off, size = size - self.pickup, self.pickup
            self.start.append(pos)
            self.length.append(size)
            self.lat.append(lat)
            self.off.append(off)
            self.meter.append(cur)
            pos += size
        self.end = pos

    def index(self, beat):
        return bisect_right(self.start, beat) - 1

    def edge(self, beat, where):
        """beat 必须是小节线，返回以它开头的小节序号"""
        b = snap(beat)
        if b == self.end:
            return len(self.start)
        i = self.index(b)
        if self.start[i] != b:
            raise ExportError(f"{where}：第 {float(b):g} 拍不在小节线上，相邻小节线在 {float(self.start[i]):g} 和 {float(self.start[i] + self.length[i]):g}")
        return i


_META_KEYS = ["title", "subtitle", "composer", "tempo", "units", "holds", "time_map", "meters", "keys", "sections", "chords", "pickup", "swing", "repeats", "endings", "a4", "words", "cues", "free", "note"]


def _points(meta, key, default=()):
    out = []
    for i, it in enumerate(meta.get(key) if meta.get(key) is not None else default):
        it = tuple(it)
        if len(it) < 2 or isinstance(it[0], str):
            raise ExportError(f"meta[{key!r}] 第 {i + 1} 项应为 (拍, 值)，收到 {it!r}")
        out.append((snap(it[0]), *it[1:]))
    return sorted(out, key=lambda e: e[0])


def _check(tracks, meta):
    meta = dict(meta or {})
    for k in meta:
        if k not in _META_KEYS and k[0] != "_":
            raise ExportError(f"meta 里不认识 {k!r}。{_nearest(k, _META_KEYS)}可用：{' '.join(_META_KEYS)}")
    if not tracks:
        raise ExportError("tracks 是空的，至少要一条声部")
    for i, tr in enumerate(tracks):
        w = f"第 {i + 1} 轨 {tr.get('name', '')!r}"
        if not (tr.get("notes") or tr.get("measured")):
            raise ExportError(f"{w}：notes 和 measured 都是空的")
        if not 0 <= int(tr.get("gm_program") or 0) <= 127:
            raise ExportError(f"{w}：gm_program={tr['gm_program']} 应在 0..127（从 0 数）")
        for j, e in enumerate(tr.get("measured") or []):
            if len(e) != 5 or isinstance(e[2], (str, int, float)) or isinstance(e[4], str):
                raise ExportError(f"{w} measured 第 {j + 1} 项应为 (起拍, 时值拍, [音高...], 力度, [记号...])，收到 {e!r}")
            if e[0] < 0 or e[1] <= 0:
                raise ExportError(f"{w} measured 第 {j + 1} 项：起拍 {e[0]} 须 ≥0，时值 {e[1]} 须 >0（装饰音用 acciaccatura:音名 记号）")
            if isinstance(e[3], str) and e[3] not in DYNAMICS:
                raise ExportError(f"{w} measured 第 {j + 1} 项：力度 {e[3]!r} 不认识。{_nearest(e[3], DYNAMICS)}可用 0..1 或 {' '.join(DYNAMICS)}")
    return meta


def _vel(v):
    return DYNAMICS[v] if isinstance(v, str) else float(np.clip(v, 0, 1))


_JUMP = 1e-7


def _tempo(meta):
    t = meta.get("tempo")
    if t is None:
        t = [(0, 120)]
    if not isinstance(t, TempoMap):
        pts = [tuple(map(float, q)) for q in t]
        for q in pts:
            if len(q) != 2 or not 5 <= q[1] <= 1000:
                raise ExportError(f"meta['tempo'] 的 {q!r} 不对：应为 (拍, 每分钟四分音符数)，速度在 5..1000")
        pts.sort(key=lambda q: q[0])
        for i in range(len(pts) - 1):                   # 同拍两点＝突变；TempoMap 要求拍位不重合
            if pts[i + 1][0] - pts[i][0] < _JUMP:
                pts[i] = (pts[i][0] - _JUMP, pts[i][1])
        t = TempoMap(pts, [(float(b), float(h)) for b, h in meta.get("holds") or ()])
    return t


def time_map(meta):
    """→ (拍数组, 秒数组)，线性插值即可互换；末尾已向后延长"""
    if meta.get("time_map") is not None:
        a = np.asarray(meta["time_map"], float)
        if a.ndim != 2 or a.shape[1] != 2 or len(a) < 2 or (np.diff(a, axis=0) <= 0).any():
            raise ExportError("meta['time_map'] 应为至少两行、两列都严格递增的 [(拍, 秒)]")
        b, s = a[:, 0], a[:, 1]
    else:
        tm = _tempo(meta)
        knots = {0.0, float(tm.b[-1]), float(tm.b[-1]) + 1}
        for b0, b1, q0, q1 in zip(tm.b, tm.b[1:], tm.q, tm.q[1:]):
            knots |= set(np.linspace(b0, b1, max(2, int(np.ceil((b1 - b0) * 8)) + 1) if q0 != q1 and b1 - b0 > 1e-4 else 2))
        ramps = [(hb, h, max(.125, h / 15)) for hb, h in tm.holds]      # 延长号的停顿摊在其后极短的一段拍上
        for hb, _, w in ramps:
            knots |= {hb, hb + w}
        b = np.array(sorted(knots))
        b = b[np.append(np.diff(b) > 1e-6, True)]
        plain = copy.copy(tm)
        plain.holds = []
        s = np.array([plain(x) for x in b]) + sum(h * np.clip((b - hb) / w, 0, 1) for hb, h, w in ramps)
    slope = (s[-1] - s[-2]) / (b[-1] - b[-2])
    return np.append(b, b[-1] + 1e5), np.append(s, s[-1] + 1e5 * slope)



def _lyrics(tr, beats, secs):
    """→ [(拍, 歌词)]"""
    ly = tr.get("lyrics")
    me, no = tr.get("measured") or [], tr.get("notes") or []
    if not ly:
        return [(float(e[0]), m[6:]) for e in me for m in e[4] or () if str(m).startswith("lyric:")]
    if len(ly) == len(me):
        at = [float(e[0]) for e in me]
    elif len(ly) == len(no):
        at = [float(np.interp(n.t, secs, beats)) for n in no]
        if me:                                          # 演奏时间有松动，贴回谱面最近的音
            st = np.array(sorted({float(e[0]) for e in me}))
            at = [float(st[np.abs(st - a).argmin()]) for a in at]
    else:
        raise ExportError(f"轨 {tr.get('name')!r}：lyrics 有 {len(ly)} 项，应与 measured（{len(me)}）或 notes（{len(no)}）等长，没字的位置填 None")
    return [(a, t) for a, t in zip(at, ly) if t]


def _dia(n):
    d = getattr(n, "dia", None)
    return d if d is not None else (n.p or {}).get("dia")


def _pc_label(name):
    """音名 → 谱上文字：C#4 → ♯C"""
    m = re.match(r"([A-G])(##|#|bb|b)?", name)
    return {"##": "×", "#": "♯", "bb": "♭♭", "b": "♭", None: "", "": ""}[m[2]] + m[1]


def _neighbour(n, name, up, semi, shift):
    """n 的上/下邻音音名：高低照演奏层奏的那个（给了半音数就按它，否则取调内邻音）；二度写在相邻的字母上，五声里隔着三度的照调里的写法（A 上去是 C，不是 B♯）"""
    from .perform import _nbr
    m = re.match(r"([A-G])(?:##|#|bb|b)?(-?\d+)", name)
    d = _LET.index(m[1]) + 7 * int(m[2]) + (1 if up else -1)
    natural, x = 12 * (d // 7 + 1) + _STEP[_LET[d % 7]], _nbr(n, 1 if up else -1, semi)
    hit = spelled(n.midi + x, d)
    return hit if hit and abs(x) < 2.6 and abs(n.midi + x - natural) < 1.5 else spell(n.midi + x, n.key, None, shift)


def _aside(n, name, ups, semi, shift):
    """颤音、波音、回音的邻音在谱上怎么认：相邻字母上的写临时记号（"n"；上下都有的回音 "b/n"），写不成的（隔着三度、差四分之一音）写字 → (记号参数, [文字])"""
    out, say = [], []
    for up in ups:
        nm = _neighbour(n, name, up, semi, shift)
        x, k = _accidental(nm, n.key), _dia_of(parse_pitch(nm)) - _dia_of(parse_pitch(name))
        if k != (1 if up else -1) or x[:1] == "q":
            s, x = midi_of(parse_pitch(nm)) - midi_of(parse_pitch(name)), ""
            say.append(f"text:{'上' if s > 0 else '下'}邻音隔{ {3: '小三度', 4: '大三度'}.get(abs(s)) or (f' {abs(s):g} 个半音' if s % 1 == 0 else f' {abs(s) * 100:.0f} 音分')}")
        out.append(x)
    return "/".join(out) if any(out) else "", say


def _accidental(name, key):
    """音名相对调号要不要写临时记号 → '' '#' 'b' 'n' 'x' 'bb'"""
    s, a, _ = parse_pitch(name)
    sig = (modal_signature(key) or _sig(signature(key)[0])).get(s, 0) if key is not None else 0
    return "" if a == sig else {0: "n", 1: "#", -1: "b", 2: "x", -2: "bb", -.5: "qb", .5: "qs"}.get(round(a * 2) / 2, "")


def _way(pts):
    """bend 的参数（一个数，或 时值位置, 半音 成对）→ 依次经过的几个高度，比本音高几个半音：起点、每个转折处、终点。一路同方向的只记两头，来回不到 .15 的不算"""
    p = [float(x) for x in np.ravel(pts) if isinstance(x, (int, float, np.number))] if pts is not None else []
    y = p[1::2] if len(p) > 1 else [0.0, *(p or [2.0])]
    out = y[:1]
    for v in y[1:]:
        if len(out) > 1 and (v - out[-1]) * (out[-1] - out[-2]) > 0:
            out[-1] = v
        elif abs(v - out[-1]) >= .15:
            out.append(v)
    return out


def _bend_marks(n, way, name, sh, tune, strings):
    """弯音在谱上说清楚三件事：从哪里起、往哪边走、停在哪里。从本音起的写“↗ A”“↘ ♯F，再回”；从别处来的写出起点：“♯G ↘ G”。不是音级的写差多少音分。
    排版软件不画 MusicXML 的推弦记号，所以拨弦乐器也写字"""
    near = lambda y: abs(y) <= .12

    def label(y, about, up):
        nm, c = _landing(n, y, sh, tune, up) if not near(y) else (name, 0)
        return _pc_label(nm) if not c and not re.search(r"[+-]", nm) else (about or ("高" if y > 0 else "低")) + f" {abs(y) * 100:.0f} 音分"
    if len(way) == 1 and near(way[0]):
        return []
    out = ([f"bend:{max(way, key=abs):g}"] if near(way[0]) else [f"bend:{way[0]:g}p"] if way[0] > 0 else []) if strings else []
    first = "" if near(way[0]) else ("预推 " if strings and way[0] > 0 else "奏成 " if len(way) == 1 else "") + label(way[0], None, way[0] < 0)
    back = first == "" and len(way) > 2 and near(way[-1])
    for a, b in zip(way, way[1:-1] if back else way[1:]):
        first += f" {'↗' if b > a else '↘'} " + label(b, "约" if near(a) else None, b > a)
    return [*out, "text:" + first.strip() + "，再回" * back]


def _landing(n, off, sh, tune=None, up=None):
    """弯到离本音 off 个半音处叫什么：先和本曲律制下的音级比，差 12 音分以内就是那个音 → (音名, 差几音分)。up：变音按上行还是下行拼，不写看它在本音哪一边"""
    goal, best = n.midi + off, None
    d0, off = _dia(n), off if up is None else 1 if up else -1
    for m in range(int(round(goal)) - 1, int(round(goal)) + 2):
        nm = _neighbour_name(n, m, d0, off, sh)
        real = tune(m, _dia_of(parse_pitch(nm)), n.beat) if tune else m
        if best is None or abs(goal - real) < abs(best[1]):
            best = (nm, goal - real)
    if abs(best[1]) <= .12:
        return best[0], 0
    near = round(goal * 2) / 2                            # 不是音级：记最近的四分之一音，还差得多的再注音分
    tries = [(_neighbour_name(n, w, d0, off, sh), near - w) for w in {int(np.floor(near)), int(np.ceil(near))}]
    nm, over = min(tries, key=lambda q: (abs(parse_pitch(q[0])[1] + q[1]), abs(q[1])))      # 升降号越简单越好认
    return nm + (f"{over * 100:+g}" if over else ""), round((goal - near) * 100)


def _neighbour_name(n, m, d0, off, sh):
    """m 这个整半音的拼写：同调音级照调，变音按来的方向走；两个半音以内不和本音撞同一个字母"""
    for d in ((d0 + k for k in range(0, 9) for k in ((k, -k) if off > 0 else (-k, k))) if d0 is not None else ()):
        nm = spelled(m, d)
        if nm and n.key is not None and not _accidental(nm, n.key):
            return nm
    return f"{'C D EF G A B'[m % 12]}{m // 12 - 1}" if 'C D EF G A B'[m % 12] != " " else spell(m, n.key, None, sh, off > 0)      # 白键上的音写原名：B 往上半音是 C，不是 ♯B


def _settle(n, sh, tune):
    """弯音、滑音停住的地方：离开本音后停在别处、一直到完的，拆成本音、滑线、到位的音，谱上才看得出何时起滑、何时到、停多久。
    → [各段的音]；回到本音或停不满半拍的返回 None，由文字说明"""
    pts = next((m[1] for m in n.marks if isinstance(m, tuple) and m[0] == "bend"), None)
    pts = pts.values() if isinstance(pts, dict) else pts or ()
    flat = [float(x) for x in np.ravel([y for y in pts]) if isinstance(x, (int, float, np.number))]
    if len(flat) < 4 or abs(flat[1]) > .05 or n.beats < .75:
        return None
    t, v = [*flat[::2]], [*flat[1::2]]
    if t[-1] < 1:
        t, v = [*t, 1.0], [*v, v[-1]]
    stay = []                                             # 停留的几段 [起, 止, 差几个半音]
    for a, b, x, y in zip(t, t[1:], v, v[1:]):
        if abs(x - y) < .04:
            if stay and abs(stay[-1][2] - y) < .04 and stay[-1][1] >= a - 1e-6:
                stay[-1][1] = b
            else:
                stay.append([a, b, y])
    if not stay or stay[-1][1] < .999 or abs(stay[-1][2]) <= .05 or (1 - stay[-1][0]) * n.beats < .49:
        return None
    step = .25 if n.beats >= 1 else .125
    grid = lambda x: round(x * n.beats / step) * step
    leave = grid(stay[0][1]) if stay[0][0] < .01 and abs(stay[0][2]) < .05 else 0.0
    stops = [q for q in stay[:-1] if q[0] > .01 and (q[1] - q[0]) * n.beats >= .2] + [stay[-1]]
    if len(_way(flat)) != len(_way([x for q in [(0, 0, 0), *stops] for x in (q[0], q[2])])):      # 路上还拐过弯（先上去再下来停住）：拆开写会把拐弯漏掉
        return None
    out, at = [copy.copy(n)], 0.0
    for a, _, off in stops:
        x = min(max(grid(a), at + step), n.beats - step)
        if x <= at + 1e-9:
            continue
        q = copy.copy(n)
        nm, cents = _landing(n, off, sh, tune)
        q.beat, q.midi, q.marks = n.beat + x, n.midi + off, [m for m in n.marks if (m[0] if isinstance(m, tuple) else m) in ("let_ring", "pizz", "sul_tasto", "sul_pont", "mute", "novib", "string")]
        q.dia, q.bar_beat, q.p = _dia_of(parse_pitch(nm)), n.bar_beat + x, {**{k: w for k, w in (n.p or {}).items() if k != "lyric"}, "name": nm, "cents_off": cents, "held": True}
        out[-1].beats, out[-1].slur, out[-1].glide = x - at, True, True
        out.append(q)
        at = x
    out[-1].beats, out[-1].slur, out[-1].glide = n.beats - at, n.slur, n.glide
    out[0].marks = [m for m in n.marks if (m[0] if isinstance(m, tuple) else m) != "bend"]
    if .24 < leave < out[0].beats - .24:                  # 先停一会儿才滑：断成延音线，滑线从后一个音头画起
        out[0].p = {**(n.p or {}), "cut": leave}
    return out


_DOTS = {"stacc": .5, "staccatissimo": .25, "spiccato": .5, "martele": .6, "sautille": .4}


def _clip(n, ratio):
    """断奏点不写在延音线和一拍以上的音上：按实际奏出的长短改成短音 → (新时值, 点还留不留)；不用改时返回 None"""
    if n.meter is None or n.beats <= 0:
        return None
    lat, s, d = _Lattice.of(n.meter), snap(n.bar_beat), snap(n.beats)
    one = max(F(1), lat.groups[0]) if lat.kind != "additive" else F(1)
    pieces = lambda L: len(_split(s, s + L, lat, False)) if s + L <= lat.bar and _dyadic(s + L) and _dyadic(s) else 1 if s + L <= next((b for b in (*lat.beats, lat.bar) if b > s), lat.bar) else 9
    if d <= one and pieces(d) == 1:
        return None
    best = None
    home = next((b for b in (*lat.beats, lat.bar) if b > s), lat.bar) - s
    for L in {F(1), F(3, 4), F(1, 2), F(1, 4), F(1, 8), home} if _dyadic(s) else {home, home / 2}:
        if not 0 < L <= min(d, one) or pieces(L) > 2:
            continue
        for dot in (True, False):
            if dot and pieces(L) > 1:
                continue
            c = abs(np.log2(float(L) * (ratio if dot else .9) / (float(d) * ratio))) + .4 * (not dot) + .5 * (pieces(L) - 1)
            if best is None or c < best[0] - 1e-9:
                best = (c, float(L), dot)
    return best and best[1:]


def from_snotes(snotes, chord_at=None, skipped=None, sec=None, wide=(), tune=None):
    """谱面音 ir.SNote 列表 → measured：同起同长并成和弦，音名按 dia 拼写，slur/glide/演奏法换成谱面记号。
    chord_at(拍) → Chord，供没有拼写的音参考；skipped 是集合时，收下谱面没有记号可写的演奏法名；wide 是整轨都用的演奏法，断奏一类改成开头写一句。
    tune(整半音, 音级序号, 拍) → 本曲律制下的音高，认弯音落在哪个音级用。
    拨弦、弱音器、揉弦、渐强这类管一段的状态不在这里写，由 engrave 统一处理。"""
    from .perform import tied
    ns = [q for n in snotes for q in (_settle(n, signature(n.key)[2] if n.key is not None else 0, tune) or [copy.copy(n)])]
    ns.sort(key=lambda n: (n.beat, n.stack, n.midi))
    starts = [n.beat for n in ns]
    vals = lambda a: list(a.values()) if isinstance(a, dict) else list(a or ())      # 演奏层核对过的是 {参数: 值}，手写的是 [值]
    arts = [{(m if isinstance(m, tuple) else (m, []))[0]: vals(m[1]) if isinstance(m, tuple) else [] for m in reversed(n.marks)} for n in ns]
    nxt = [None] * len(ns)
    for i in range(len(ns) - 1, -1, -1):                # 从后往前，同音相连可以一路并下去
        n = ns[i]
        soft = "legato" in arts[i]
        if not (n.slur or n.glide or soft):
            continue
        end = n.beat + n.beats
        lo, hi = bisect_left(starts, end - .03), bisect_right(starts, end + .03)
        cand = [j for j in range(max(lo, i + 1), hi) if ns[j].beats > 0 and ns[j].beat > n.beat]
        if not cand:
            continue
        j = min(cand, key=lambda j: (abs(ns[j].midi - n.midi) > .01, ns[j].stack != n.stack, abs(ns[j].midi - n.midi)))      # 先找同音（延音线），再找同一声部
        if tied(n, ns[j]):
            n.beats, n.slur, n.glide = ns[j].beats + n.beats, ns[j].slur, ns[j].glide     # 同音相连＝延音
            ns[j].beats, nxt[i] = 0, nxt[j]
            continue
        if n.slur or n.glide and "held" in (ns[j].p or {}) or (soft and n.phrase[0] == ns[j].phrase[0] and abs(ns[j].midi - n.midi) > .01):
            nxt[i] = j
    for i, n in enumerate(ns):
        ratio = next((_DOTS[a] for a in arts[i] if a in _DOTS), None)
        if ratio and n.beats > 0 and (new := _clip(n, ratio)):
            n.beats, nxt[i] = new[0], None
            if not new[1]:
                arts[i] = {a: x for a, x in arts[i].items() if a not in _DOTS}
    name = {}
    prev = {}
    for i, n in enumerate(ns):
        sh = signature(n.key)[2] if n.key is not None else 0
        nm = (n.p or {}).get("name") or spelled(n.midi, _dia(n), sh)
        if nm is None:                                    # 半音靠到下一个音的，按解决的方向拼：B–C、D♭–C
            j = next((j for j in range(i + 1, min(i + 12, len(ns))) if ns[j].stack == n.stack and ns[j].beat >= n.beat + n.beats - .03), None)
            ch = chord_at(n.beat) if chord_at else None
            inside = ch is not None and ch.root_pc is not None and any(abs((n.midi - ch.root_pc - iv + 6) % 12 - 6) < .3 for _, iv in ch.tones or ())
            if j is not None and not inside and _dia(ns[j]) is not None and abs(abs(ns[j].midi - n.midi) - 1) < .3 and ns[j].beat - n.beat <= 1.01:
                nm = spelled(n.midi, _dia(ns[j]) + (1 if n.midi > ns[j].midi else -1), sh)
        if nm is None:
            p = prev.get(n.stack)
            stacked = any(q.beat == n.beat and q.stack != n.stack for q in ns[max(0, i - 8):i + 8])
            nm = spell(n.midi, n.key, ch, sh, None if stacked or p is None or abs(p - n.midi) < .5 else n.midi > p)
        name[i], prev[n.stack] = nm, n.midi
    rows = {}
    for i, n in enumerate(ns):
        if n.beats > 0:
            rows.setdefault((round(n.beat, 6), round(n.beats, 6)), []).append(i)
    row_of = {i: k for k, v in rows.items() for i in v}
    tail = {}                                           # 连线：链头 → 链尾，和弦只画一条
    seen = set(j for j in nxt if j is not None)
    spans = set()
    for i in range(len(ns)):
        if nxt[i] is None or i in seen or ns[i].beats <= 0:
            continue
        j = i
        while nxt[j] is not None:
            j = nxt[j]
        spans.add((row_of[i], row_of[j]))
    begin, stop = {}, {}
    for k, (a, b) in enumerate(sorted(spans)):
        begin.setdefault(a, []).append(k % 6 + 1)
        stop.setdefault(b, []).append(k % 6 + 1)
    out, last, sung = [], set(), False                  # sung：整轨都留响的，写一次 l.v. sempre，遇到不留响的写止音
    order = sorted(rows)
    zh = _chinese(next((n.inst for n in ns if getattr(n, "inst", None) is not None), None))
    ropes = [_string(ns[rows[k][0]], int((arts[rows[k][0]]["string"] or [1])[0])) if "string" in arts[rows[k][0]] else (None, None) for k in order]
    for at, key in enumerate(order):
        ids = rows[key]
        got = {}
        for i in ids:
            for a, args in arts[i].items():
                got.setdefault(a, (i, args))
        marks = [f"slur-stop:{k}" for k in stop.get(key, ())]
        for a, (i, args) in got.items():
            n, arg = ns[i], (args[0] if args and isinstance(args[0], (int, float, list, tuple)) else None)
            sh = signature(n.key)[2] if n.key is not None else 0
            if a in ("grace", "appoggiatura", "flam", "drag", "hammer", "pull"):
                semi = {"flam": [0], "drag": [0, 0]}.get(a) or (args[0] if args else {"hammer": -2, "pull": 2}.get(a))
                names = [name[i] if a in ("flam", "drag") else _neighbour(n, name[i], x != "down", None, sh) if x is None or isinstance(x, str) else spell(n.midi + x, n.key, None, sh) for x in (semi if isinstance(semi, (list, tuple)) else [semi])]
                marks.append(("appoggiatura:" if a == "appoggiatura" else "acciaccatura:") + ",".join(map(str, names)))
            elif a in _ORNS:
                x, say = _aside(n, name[i], _ORNS[a][1], arg if len(_ORNS[a][1]) == 1 else None, sh)
                marks += [_ORNS[a][0] + (":" + x if x else ""), *say]
            elif a == "strum" and getattr(getattr(n, "inst", None), "family", None) == "plucked":      # 拨弦的扫弦写下扫、上扫；整轨都扫的开头写一句
                marks += [] if "strum" in wide else ["up-bow" if "up" in args else "down-bow"]
            elif a in ("arp", "strum"):
                marks.append("arpeggio:down" if ("down" if a == "arp" else "up") in args else "arpeggio")   # 扫弦 down 是低音弦先
            elif a in ("bend", "prebend", "release_bend"):
                way = _way(arg) if a == "bend" else [arg or 2.0] if a == "prebend" else [arg or 2.0, 0.0]
                marks += _bend_marks(n, way, name[i], sh, tune, getattr(getattr(n, "inst", None), "family", None) in (None, "plucked", "bass", "synth"))
            elif a in ("slide_in", "meend"):
                marks.append("plop" if arg is not None and arg > 0 else "scoop")
            elif a in ("ratchet", "stutter"):
                marks.append({2: "tremolo:1", 4: "tremolo:2", 8: "tremolo:3"}.get(arg, f"text:×{arg:g}" if arg else "tremolo:2"))
            elif a == "ghost":
                marks.append("ghost:" + ",".join(str((ns[k].p or {}).get("as", int(round(ns[k].midi))) if (ns[k].p or {}).get("drum") is not None else name[k]) for k in ids if "ghost" in arts[k]))
            elif a in _ARTS:
                if a == "let_ring" and "let_ring" in wide:
                    marks += [] if sung else ["text:余音延续" if zh else "text:l.v. sempre"]
                    sung = True
                elif not (a in _ONCE and a in last):
                    marks += [_ARTS[a]] if isinstance(_ARTS[a], str) else _ARTS[a]
            elif a not in _TONES and a != "mute" and a not in _SILENT and skipped is not None:
                skipped.add(a)
        if sung and "let_ring" not in got:
            marks, sung = [*marks, "text:止音" if zh else "text:non l.v."], False
        rope, line = ropes[at]
        if line and (ropes[at - 1][1] if at else None) == line:       # 同一根弦上连着的几个音：头一个写字，虚线管到末一个
            marks += ["dash-stop"] if at + 1 == len(order) or ropes[at + 1][1] != line else []
        elif rope:
            marks.append(f"dash-start:{line}" if line and at + 1 < len(order) and ropes[at + 1][1] == line else rope)
        if (ns[ids[0]].p or {}).get("hand"):              # 作者指定的左右手
            marks.append(f"staff:{ns[ids[0]].p['hand']}")
        if (ns[ids[0]].p or {}).get("cut"):
            marks.append(f"cut:{ns[ids[0]].p['cut']:g}")
        if (c := (ns[ids[0]].p or {}).get("cents_off")):
            marks.append(f"text:{'高' if c > 0 else '低'} {abs(c)} 音分")
        last = set(got)
        if "marcato" in marks:
            marks = [m for m in marks if m != "accent"]
        marks += [f"slur-start:{k}" for k in begin.get(key, ())]
        if any(ns[i].glide for i in ids) and "slide" not in marks:
            marks.append("slide")
        ly = next((ns[i].p["lyric"] for i in ids if (ns[i].p or {}).get("lyric")), None)
        if ly and (ly := printed(ly)):                    # 读音和重音记号是给规则看的，不印上谱；标点照原文印
            marks.append(f"lyric:{ly}")
        lane = {n.p.get("drum") for n in (ns[i] for i in ids)} != {None}
        pit = [(ns[i].p or {}).get("as", int(round(ns[i].midi))) if lane else name[i] for i in ids]
        out.append((*key, list(dict.fromkeys(pit)), round(float(np.mean([ns[i].vel for i in ids])), 3), marks))
    return out


# ───────────────────────── MIDI 写 ─────────────────────────
def _nominal(n, written=None):
    """键号 = 谱上写的那个音（滑音、坠音、弯音都从它算起）；不知道谱面时取音内停留最久的半音。written: [(起秒, 止秒, 音高)] 按起点排好"""
    c = curve(n.pitch)
    if len(c) == 1:
        return min(max(int(np.floor(c[0, 1] + 0.5)), 0), 127)
    if written:
        near = [(max(a - n.t, n.t - z, 0) + .3 * abs(a - n.t), p) for a, z, p in written if a - .35 <= n.t <= z + .05]
        lo, hi = c[:, 1].min() - .6, c[:, 1].max() + .6
        near = [q for q in near if lo <= q[1] <= hi]
        if near:
            return int(np.clip(np.floor(min(near)[1] + .5), 0, 127))
    x = sample_curve(c, np.linspace(0, max(n.dur, 1e-3), 65))
    return int(np.clip(np.floor(np.median(x) + 0.5), 0, 127))


def _notes_from_measured(tr, beats, secs):
    out = []
    for b, d, ps, v, marks in tr["measured"]:
        if not len(ps or ()):
            continue
        t0, t1 = np.interp([float(b), float(b) + float(d)], beats, secs)
        names = {_mark(m, "记号")[0] for m in marks or ()}
        k = .5 if names & {"staccato", "staccatissimo"} else .75 if "portato" in names else 1
        vel = min(1.0, _vel(v) + (.12 if names & {"accent", "marcato"} else 0))
        out += [Note(float(t0), float(t1 - t0) * k, curve(float(p) % 128 if tr.get('drums') and not isinstance(p, str) else midi_of(p)), vel) for p in ps or ()]
    return out


def to_midi(tracks, meta, path, *, mpe=False):
    """写标准 MIDI（格式 1，960 tick）。
    mpe=False：每轨占一个通道，仅当同时发声的音各有各的弯音/强弱/明暗时才多占；超过 16 通道换端口。
    mpe=True：每轨一个端口，1 通道为主控，2–16 通道逐音轮转（MPE 下区）。"""
    meta = _check(tracks, meta)
    beats, secs = time_map(meta)
    tick = lambda t: int(round(float(np.interp(t, secs, beats)) * PPQ))
    btick = lambda b: int(round(float(b) * PPQ))
    mid = mido.MidiFile(type=1, ticks_per_beat=PPQ, charset="utf-8")

    def add(name, events):
        """events: (tick, 次序, 消息)"""
        tk = mido.MidiTrack([mido.MetaMessage("track_name", name=name)])
        last = 0
        for t, _, msg in sorted(events, key=lambda e: e[:2]):
            tk.append(msg.copy(time=t - last))
            last = t
        mid.tracks.append(tk)

    M = mido.MetaMessage
    ev, prev = [], None
    for i in range(len(beats) - 1):
        us = int(np.clip(round((secs[i + 1] - secs[i]) / (beats[i + 1] - beats[i]) * 1e6), 1, 0xFFFFFF))
        if us != prev:
            ev.append((btick(beats[i]), 0, M("set_tempo", tempo=us)))
            prev = us
    for b, m, *_ in _points(meta, "meters", [(0, "4/4")]):
        m = _meter(m)
        ev.append((btick(b), 0, M("time_signature", numerator=m.num, denominator=m.den, clocks_per_click=max(1, min(255, round(24 * m.groups[0] * m.unit))))))
    for b, k, *_ in _points(meta, "keys"):
        f, mode = parse_key(k)
        minor = mode in ("minor", "aeolian")
        ev.append((btick(b), 0, M("key_signature", key=key_name(f, "minor" if minor else "major"))))
    ev += [(btick(b), 1, M("marker", text=str(x))) for k in ("sections", "words", "cues") for b, x, *_ in _points(meta, k)]
    ev += [(btick(b), 1, M("cue_marker", text=str(getattr(x, "symbol", x)))) for b, x, *_ in _points(meta, "chords")]
    add(str(meta.get("title") or "速度与段落"), ev)

    used = 0                                            # 已分出的旋律通道数（跨端口累计）
    kits = [int(tr.get("gm_program") or 0) for tr in tracks if tr.get("drums")]      # 打击共用一个通道，鼓组只能有一套
    kitp = max(set(kits) - {0}, key=kits.count, default=0)
    st = 12 * float(np.log2(float(meta.get("a4") or 440) / 440))
    tune = None if abs(st) < 1e-6 else (round(st), min(16383, round(8192 + 8192 * (st - round(st)))))
    swap = lambda tr, n: (tr.get("swap") or (lambda n: None))(n)       # 拨奏、弱音小号等：这个音改用哪个音色号
    for ti, tr in enumerate(tracks):
        notes = sorted(tr.get("notes") or _notes_from_measured(tr, beats, secs), key=lambda n: (n.t, n.tie))
        drums = bool(tr.get("drums"))
        ev, chans = [], []                              # chans: dict(id, end, sig, keys)
        peak = max([0.0] + [float(curve(n.gain)[:, 1].max()) for n in notes if n.gain is not None])
        limit = 1 if drums else 15
        auto = {k: np.array([(b + 1e-6 * i, v) for i, (b, v) in enumerate(q)], float) for k, q in (tr.get("cc") or {}).items()}      # 整轨的音量（7）、明暗（74，叠加在逐音的明暗上）
        shade = lambda sec: np.interp(np.interp(sec, secs, beats), auto[74][:, 0], auto[74][:, 1]) if 74 in auto else 0 * np.asarray(sec, float)

        def new_channel():
            nonlocal used
            if drums:
                port, ch = 0, 9
            elif mpe:
                port, ch = ti, 1 + len(chans)
            else:
                port, k = divmod(used, 15)
                ch = k + (k >= 9)
                used += 1
            first = kitp if drums else int(tr.get("gm_program") or 0)
            c = dict(port=port, ch=ch, end=-1, sig=None, keys={}, state={}, prog=first)
            chans.append(c)
            if mpe:
                set_range(c)
            if tune and not drums:                       # 主调音：RPN 2 = 半音，RPN 1 = 音分
                for q, v in ((101, 0), (100, 2), (6, 64 + tune[0]), (38, 0), (100, 1), (6, tune[1] >> 7), (38, tune[1] & 127), (101, 127), (100, 127)):
                    ev.append((0, 0, mido.Message("control_change", channel=ch, control=q, value=v)))
            ev.append((0, 0, mido.Message("program_change", channel=ch, program=first)))
            if peak > 0:
                ev.append((0, 0, mido.Message("control_change", channel=ch, control=7, value=min(127, round(100 * 10 ** (peak / 40))))))
            return c

        def set_range(c):
            c["bend"] = True
            for q, v in ((101, 0), (100, 0), (6, BEND_RANGE), (38, 0), (101, 127), (100, 127)):
                ev.append((0, 0, mido.Message("control_change", channel=c["ch"], control=q, value=v)))

        def send(c, t, kind, value):
            if c["state"].get(kind, {"bend": 0, 11: 127, 74: 64}[kind]) == value:
                return
            c["state"][kind] = value
            if kind == "bend":
                if not c.get("bend"):                   # 用到弯音的通道才改范围
                    set_range(c)
                ev.append((t, 2, mido.Message("pitchwheel", channel=c["ch"], pitch=value)))
            else:
                ev.append((t, 2, mido.Message("control_change", channel=c["ch"], control=kind, value=value)))

        for n in notes:
            t0, t1 = tick(n.t), max(tick(n.t + n.dur), tick(n.t) + 1)
            key = _nominal(n, tr.get("written"))
            loud = float(np.clip(n.vel, 0, 1))
            if drums and 7 in auto:                       # 打击的音量自动化写进力度，免得牵动同通道的别件
                loud *= float(np.interp(np.interp(n.t, secs, beats), auto[7][:, 0], auto[7][:, 1])) / 100
            pc = curve(n.pitch) - [0, key]
            if np.abs(pc[:, 1]).max() > BEND_RANGE:
                raise ExportError(f"轨 {tr.get('name')!r} 第 {n.t:.2f} 秒的音滑动超过 ±{BEND_RANGE} 半音，MIDI 弯音装不下")
            plain = drums or n.gain is None and n.bright is None and 74 not in auto and not np.any(np.abs(pc[:, 1]) > 1e-9)
            sig = None if plain else (t0, pc.tobytes(), *(b"" if g is None else curve(g).tobytes() for g in (n.gain, n.bright)))
            free = [c for c in chans if c["end"] <= t0]
            share = [] if mpe else [c for c in chans if c["end"] > t0 and c["sig"] == sig]
            if n.tie and chans and not mpe:             # 真连奏：留在上一音的通道，新音先起、旧音后收
                c = max(chans, key=lambda q: q["last"])
            elif drums and chans:
                c = chans[0]
            elif share:
                c = share[0]
            elif free and not (mpe and len(chans) < limit):
                c = min(free, key=lambda q: q["end"])
            elif len(chans) < limit:
                c = new_channel()
            else:
                c = min(chans, key=lambda q: q["end"])
            prog = swap(tr, n)
            prog = int(tr.get("gm_program") or 0) if prog is None else prog
            if prog != c["prog"] and not drums:
                ev.append((t0, 1, mido.Message("program_change", channel=c["ch"], program=prog)))
                c["prog"] = prog
            old = c["keys"].get(key)
            if old and old[2][0] > t0:                  # 同键重击：先收旧音
                old[2][0] = t0
            grid = np.arange(0, n.dur, 0.005)
            tt = np.round(np.interp(n.t + grid, secs, beats) * PPQ).astype(int).tolist() if not plain else [t0]
            for kind, cv, conv in (
                    ("bend", pc, lambda x: np.clip(np.round(x / BEND_RANGE * 8192), -8192, 8191)),
                    (11, n.gain, lambda x: np.clip(np.round(127 * 10 ** ((x - peak) / 40)), 0, 127)),
                    (74, n.bright, lambda x: np.clip(np.round(64 + 63 * x), 0, 127))):
                if plain:
                    send(c, t0, kind, {"bend": 0, 11: round(127 * 10 ** (-peak / 40)), 74: 64}[kind])
                    continue
                vals = conv(sample_curve(0.0 if cv is None else cv, grid if cv is not None and len(curve(cv)) > 1 or kind == 74 and 74 in auto else grid[:1]))
                if kind == 74 and 74 in auto:
                    vals = np.clip(np.round(vals + shade(n.t + grid)), 0, 127)
                vals = vals.astype(int)
                for t, v in zip(tt, vals):
                    send(c, max(t, t0), kind, int(v))
            stop = [t1, 3.5 if n.tie else 0]
            c["keys"][key] = (t0, t1, stop)
            c.update(end=max(c["end"], t1), sig=sig, last=t0)
            if n.tie:
                ev.append((t0, 2, mido.Message("control_change", channel=c["ch"], control=68, value=127)))
                for k2, o in c["keys"].items():         # 旧音让到新音之后收
                    if k2 != key and o[1] >= t0 - 2 and o[2][0] <= t0:
                        o[2][:] = [t0, 4]
            elif c["state"].get("legato"):
                ev.append((t0, 2, mido.Message("control_change", channel=c["ch"], control=68, value=0)))
            c["state"]["legato"] = n.tie
            ev.append((t0, 3, mido.Message("note_on", channel=c["ch"], note=key, velocity=1 + int(round(loud * 126)))))
            ev.append((stop, 0, mido.Message("note_off", channel=c["ch"], note=key, velocity=64)))
        ev = [(e[0][0], e[0][1], e[2]) if isinstance(e[0], list) else e for e in ev]
        if 7 in auto and not drums:
            q = auto[7]
            at = sorted({float(b) for b in q[:, 0]} | {float(b) for a, z, u, v in zip(q[:, 0], q[1:, 0], q[:, 1], q[1:, 1]) if z - a > .01 and abs(u - v) > .5 for b in np.arange(a, z, max(.125, (z - a) / 64))})
            ev = [e for e in ev if not (e[2].type == "control_change" and e[2].control == 7)]
            ev += [(btick(b), 1, mido.Message("control_change", channel=c["ch"], control=7, value=int(round(np.interp(b, q[:, 0], q[:, 1]))))) for b in at for c in chans]
        for b, d, _p, _v, marks in tr.get("measured") or []:
            for m in marks or ():
                k = _mark(m, "记号")[0]
                if k in ("ped-start", "ped-stop"):
                    on = k == "ped-start"
                    ev += [(btick(b) + 1 if on else btick(b + d), 1, mido.Message("control_change", channel=c["ch"], control=64, value=127 * on)) for c in chans]
        for b, k, *_ in tr.get("dirs") or ():
            if k in ("ped", "pedup"):
                ev += [(max(0, btick(b) + (1 if k == "ped" else -1)), 1, mido.Message("control_change", channel=c["ch"], control=64, value=127 * (k == "ped"))) for c in chans]
        ev += [(btick(b), 1, M("lyrics", text=x)) for b, x in _lyrics(tr, beats, secs)]
        ports = {c["port"] for c in chans}
        if mpe and not drums:
            for q, v in ((101, 0), (100, 6), (6, 15), (101, 127), (100, 127)):
                ev.append((0, -1, mido.Message("control_change", channel=0, control=q, value=v)))
        for i, port in enumerate(sorted(ports)):        # 一个 MTrk 只能属于一个端口，跨端口就拆开
            chs = {c["ch"] for c in chans if c["port"] == port}
            part = [e for e in ev if (i == 0 if e[2].is_meta else e[2].channel in chs or (mpe and e[2].channel == 0))]
            add(tr.get("name") or f"轨 {ti + 1}", [(0, -2, M("midi_port", port=port)), *part])
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mid.save(str(path))
    return path


# ───────────────────────── 记谱：声部、切分、连音、连尾 ─────────────────────────
class _Ev:
    """一个声部里的一个音/和弦（起止为全曲拍位）"""
    __slots__ = ("s", "e", "pitches", "vel", "marks", "lyric", "dyn", "staff", "src", "cut")

    def __init__(self, s, e, pitches, vel, marks):
        self.s, self.e, self.pitches, self.vel, self.marks = s, e, pitches, vel, marks
        self.lyric = self.dyn = self.cut = None
        self.staff, self.src = 0, [0] * len(pitches)


class _Atom:
    """谱面上的一个音符或休止符。dur 是实际拍数，face 是符头所示拍数，tups 由外到内的连音 [[编号, n, m, 单位拍数, 是否起, 是否止]]"""
    __slots__ = ("s", "dur", "face", "ev", "first", "last", "tups", "whole", "fermata", "hide", "at", "go")

    def __init__(self, s, dur, face, ev):
        self.s, self.dur, self.face, self.ev = s, dur, face, ev
        self.first = self.last = True
        self.whole = self.fermata = self.hide = False   # 整小节休止；延长号；不印的休止
        self.go = False                                 # 滑音线从这个符头画起
        self.tups = []


_TYPES = {F(8): "breve", F(4): "whole", F(2): "half", F(1): "quarter", F(1, 2): "eighth", F(1, 4): "16th",
          F(1, 8): "32nd", F(1, 16): "64th", F(1, 32): "128th", F(1, 64): "256th"}


@lru_cache(4096)
def _face(d):
    """拍数 → (类型, 附点数)；一个音符写不下时返回 None"""
    for k, dots in ((F(1), 0), (F(3, 2), 1), (F(7, 4), 2)):
        if d / k in _TYPES:
            return _TYPES[d / k], dots
    return None


def _inner(s, e, lat):
    """(s, e) 之间最重的层级与落在那一层的各点"""
    step = F(1, 16)
    while (e - s) / step > 64:
        step *= 2
    pts, x = [], (s // step + 1) * step
    while x < e:
        pts.append((lat.level(x), x))
        x += step
    if not pts:
        return None, []
    top = min(pts)[0]
    return top, [x for lv, x in pts if lv == top]


def _fits(s, e, lat, rest):
    """[s, e) 能不能就写成一个音符（休止符）而不遮住重拍"""
    d = e - s
    fc = _face(d)
    if not fc:
        return False
    if s == 0 and e == lat.bar and fc[1] < 2:
        return True
    top, tops = _inner(s, e, lat)
    ls, le = lat.level(s), lat.level(e)
    grouped = lat.kind in ("compound", "additive")
    i = bisect_right(lat.beats, s) - 1
    beat = lat.groups[i]
    if fc[1] == 2:                                      # 双附点：单拍子里从拍上起、不超过两拍
        return not rest and lat.kind in ("simple", "quad") and top is not None and ls <= min(2, top) and d <= 2 * beat
    if rest:
        if grouped:
            if top is not None and top <= 2:            # 跨拍：只有十二拍类半小节的附点二分休止
                return lat.kind == "compound" and len(lat.beats) % 4 == 0 and d == 2 * beat and s % d == 0
            rel = s - lat.beats[i]
            return d == beat or fc[1] == 0 and (rel % d == 0 if d <= lat.unit else rel == 0)
        if fc[1]:
            return lat.kind != "tuplet" and d in lat.heads and s % d == 0
        limit = 2 * beat if lat.kind == "quad" and len(lat.beats) == 4 else beat if lat.kind != "tuplet" else 4 * beat
        return s % d == 0 and d <= limit or lat.kind == "tuplet" and s % lat.unit == 0 and d <= 2 * beat
    if top is None or lat.kind == "compound" and top >= 3 and fc[1] == 1 and (s - lat.beats[i]) % d == 0:      # 复拍子里的二连、四连写成附点
        return True
    if grouped and top <= 2:                            # 跨过拍点：两头都得在拍上，且正好是整拍
        if ls > 2 or le > 2:
            return False
        return top > 1 or ls <= 1 and (le <= 1 or lat.kind == "additive") or lat.kind == "compound" and len(tops) == 1 and len(lat.beats) == 4
    if lat.kind == "simple" and top == 1 and lat.heads: # 5/4 7/4 6/4：分组线必须看得见
        return ls <= 1 and le <= 1
    return ls <= top or (ls - top == 1 and le - top <= 1 and len(tops) == 1)


@lru_cache(65536)
def _split(s, e, lat, rest):
    """把 [s, e) 切成写得下、且不遮住重拍的几段"""
    if _fits(s, e, lat, rest):
        return ((s, e),)
    _, tops = _inner(s, e, lat)
    if not tops:
        return ((s, e),)
    good = [x for x in tops if _fits(s, x, lat, rest)]
    cut = max(good) if good else tops[0]
    return _split(s, cut, lat, rest) + _split(cut, e, lat, rest)


def _dyadic(x):
    return _odd(x.denominator) == 1


@lru_cache(4096)
def _ratio(n, L):
    """n 个音占 L 拍 → (替代的正常个数 m, 每个的符面拍数)：取比 n 小的最大的那个"""
    best = None
    for k in range(-4, 6):
        unit = F(4) / 2 ** k if k >= 0 else F(4) * 2 ** -k
        m = L / unit
        if m.denominator == 1 and unit in _TYPES:
            if m < n:
                best = (int(m), unit)
            elif best is None:
                return (int(m), unit) if m > n else None
    return best


@lru_cache(16384)
def _cells(notes, lo, hi, lat, depth=0):
    """把 [lo, hi) 里的连音框出来 → (代价, ((起, 长, n), …))。notes: ((起, 止, 是不是休止), …)，铺满全段。
    代价 = 框数 + 被框边切断的音 + 没对齐拍子、盖住拍点、写法别扭的程度；取最小"""
    bounds = sorted({x for n in notes for x in n[:2]} | {lo, hi})
    bad = [b for b in bounds if not _dyadic(b)]
    if not bad:
        return 0.0, ()
    step = min(lat.unit / 2, F(1, 2)) if hi - lo <= 8 else F(1)
    grid = {b for b in bounds if _dyadic(b)}
    x = lo
    while x <= hi:
        grid.add(x)
        x += step
    grid = sorted(grid)
    best = {hi: (0.0, ())}
    for i in range(len(grid) - 2, -1, -1):
        p = grid[i]
        k = bisect_left(bad, p)
        q = grid[i + 1]
        opt = best.get(q, (1e9, ())) if k == len(bad) or bad[k] > q else (1e9, ())
        for q in grid[i + 1:]:
            if k == len(bad) or bad[k] >= q or q not in best or best[q][0] + 1 >= opt[0]:
                continue
            c = _cell_cost(notes, p, q, bounds, lat, hi - lo, depth, opt[0] - best[q][0])
            if c is not None and c[0] + best[q][0] < opt[0] - 1e-9:
                opt = (c[0] + best[q][0], ((p, q - p, c[1]), *best[q][1]))
        best[p] = opt
    return best[lo]


def _cell_cost(notes, p, q, bounds, lat, span, depth, limit):
    L = q - p
    o = _odd(L.numerator)
    if o > 7 or L.denominator > 16:
        return None
    inside = [b for b in bounds if p < b < q]
    N = lcm(*[((b - p) / L).denominator for b in inside]) if inside else 1
    odd = _odd(N)
    if odd == 1 or odd > 45:
        return None
    cut = sum(.05 if r else 1 for a, b, r in notes if a < p < b or a < q < b)
    if lat.kind != "tuplet":                              # 框边在拍子半中间切断长音：[E G -] - 要写成三连音里的四分音符，再连到下一拍
        cut += .5 * sum(1 for a, b, r in notes for x in (p, q) if not r and a < x < b and x not in lat.beats and x != lat.bar)
    home = lat.beats[max(0, bisect_right(lat.beats, p) - 1)]
    size = lat.groups[max(0, bisect_right(lat.beats, p) - 1)]
    cost = 1 + cut + (0 if (p - home) % L == 0 or L > size and p % L == 0 else .4)
    cost += sum(2 for b in inside if lat.level(b) <= 2 and _dyadic(b)) if lat.kind != "tuplet" else sum(.5 for b in inside if _dyadic(b))
    cost += .5 * (lat.kind != "tuplet" and any(p < h < q for h in lat.heads) and lat.level(p) > 1)
    cost += 0 if o == 1 or L == size or L == span else .6 if o == 3 else 1
    if lat.kind != "tuplet" and any(p < b < q for b in lat.beats) and (odd < N or any(r for a, b, r in notes if a < q and b > p and (b - a) * odd > L)):
        cost += 1.3                                       # 里面还有更细的音，或带着长休止：括号跨过拍点就看不出拍子，宁可在拍点断开
    if cost >= limit:
        return None
    parts = [(max(a, p), min(b, q), r) for a, b, r in notes if a < q and b > p]
    options = [odd] if depth == 9 else [n for n in range(min(odd, 15), 2, -1) if odd % n == 0]
    got = None
    for n in options:
        r = _ratio(n, L)
        if r is None or n != odd and cost + 1 >= (got[0] if got else limit):
            continue
        k = n * r[1] / L
        inner = tuple(((a - p) * k, (b - p) * k, r) for a, b, r in parts)
        nested = any(not _dyadic(x) for t in inner for x in t[:2])
        if nested and (depth >= 2 or n == odd):
            continue
        sub, _ = _cells(inner, F(0), n * r[1], _Lattice.tuplet(n, r[1]), depth + 1) if nested else (0.0, ())
        big = 0 if n <= 7 else .3 * (n - 7) / 2
        if n in (9, 15) and depth < 9 and any((b - a) >= L / (3 if n == 9 else 5) - F(1, 999) for a, b, _ in parts):
            big += 2                                      # 外层是完整的一格：写成嵌套更清楚
        ties = sum(len(_split(a, b, _Lattice.tuplet(n, r[1]), False)) - 1 for a, b, _ in inner if _dyadic(a) and _dyadic(b))
        fine = .3 * max(0, len(bin(N // odd)) - 3)
        c = cost + sub + big + .5 * ties + fine
        if got is None or c < got[0] - 1e-9:
            got = (c, n)
    return got


_tid = iter(range(1, 1 << 60))


def _is_rest(ev):
    while isinstance(ev, tuple):
        ev = ev[1]
    return ev is None


def _notate(segs, lo, hi, lat, top=True, nested=False):
    """一个声部一段时间的 [(s, e, ev|None)]（铺满 lo..hi）→ [_Atom]"""
    cost, cells = _cells(tuple((s, e, _is_rest(ev)) for s, e, ev in segs), lo, hi, lat, 0 if nested else 9)
    if cost >= 1e8:
        x = next(b for s, e, _ in segs for b in (s, e) if not _dyadic(b))
        raise ExportError(f"小节内第 {float(x):.3f} 拍处的节奏写不成连音（起点和时值要能归到 3/5/7/9/11/13/15 连音格里）")
    edges = sorted({x for a, L, _ in cells for x in (a, a + L)})
    made = []                                             # (段序号, atom)
    for a0, L, n in cells:
        parts = [(i, max(s, a0), min(e, a0 + L), ev) for i, (s, e, ev) in enumerate(segs) if s < a0 + L and e > a0]
        m, unit = _ratio(n, L)
        even = {(e - s) * n / L for _, s, e, _ in parts}
        if len(even) == 1 and (w := next(iter(even))) in (F(1, 2), F(1, 4)) and n / w <= 14 and len(parts) > 3 and sum(_is_rest(p[3]) for p in parts) < 2:
            n, (m, unit) = int(n / w), _ratio(int(n / w), L)           # 六个均分写成六连音，不写成“三连音里的十六分”
        k = n * unit / L
        inner = _notate([((s - a0) * k, (e - a0) * k, (i, ev)) for i, s, e, ev in parts], F(0), n * unit, _Lattice.tuplet(n, unit), False, nested)
        tid = next(_tid)
        for j, at in enumerate(inner):
            i, ev = at.ev
            at.s, at.dur, at.ev = a0 + at.s / k, at.dur / k, ev
            at.tups.insert(0, [tid, n, m, unit, j == 0, j == len(inner) - 1])
            made.append((i, at))
    for i, (s, e, ev) in enumerate(segs):
        cuts = [s, *[x for x in edges if s < x < e], e]
        for a, b in zip(cuts, cuts[1:]):
            if any(c <= a < c + L for c, L, _ in cells):
                continue
            rest = _is_rest(ev)
            whole = rest and top and a == lo and b == hi
            for x, y in [(a, b)] if whole else _split(a, b, lat, rest):
                at = _Atom(x, y - x, y - x, ev)
                at.whole = whole and lo == 0
                if whole and lo:                          # 弱起小节整个休止：按格切开写
                    made += [(i, _Atom(u, v - u, v - u, ev)) for u, v in _split(x, y, lat, True)]
                    continue
                made.append((i, at))
    made.sort(key=lambda q: q[1].s)
    if top:
        by = {}
        for i, at in made:
            by.setdefault(i, []).append(at)
        for ats in by.values():
            for j, at in enumerate(ats):
                at.first, at.last = j == 0, j == len(ats) - 1
    return [at for _, at in made]


def _flags(a):
    t = _face(a.face)
    return {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4, "128th": 5, "256th": 6}.get(t[0], 0) if t and a.ev else 0


def _beams(atoms, lat):
    """按拍连符尾 → {id(atom): [(层, 状态)]}。4/4、2/4 里纯八分音符每两拍一组；3/8 整小节一组；复拍子与加法拍按组"""
    spans = [(b, b + g) for b, g in zip(lat.beats, lat.groups)]
    if lat.kind in ("quad", "simple") and lat.unit <= F(1, 2) and lat.bar <= 2:
        spans = [(F(0), lat.bar)]
    elif lat.unit == 2:                                   # 2/2 3/2 4/2：一拍里有十六分或连音时再按四分音符分
        fine = lambda x, y: any(x <= a.s < y and _flags(a) and (_flags(a) > 1 or a.tups) for a in atoms)
        spans = [s for x, y in spans for s in ([(x, x + 1), (x + 1, y)] if fine(x, y) else [(x, y)])]
    elif lat.kind == "quad" and lat.unit == 1:
        out = []
        for (a, _), (_, b) in zip(spans[::2], spans[1::2]):
            here = [q for q in atoms if a <= q.s < b]
            plain = all(q.ev and not q.tups and q.face == F(1, 2) for q in here if q.dur < 1)
            out += [(a, b)] if plain else [(a, (a + b) / 2), ((a + b) / 2, b)]
        spans = out

    def key(a):
        i = max(0, bisect_right(spans, (a.s, F(10 ** 6))) - 1)
        if a.tups:
            tid, n, m, unit = a.tups[0][:4]
            if m * unit > spans[i][1] - spans[i][0]:      # 比一组还长的连音自成一组
                return ("t", tid)
        return i
    out, run, last = {}, [], None
    for a in [*atoms, None]:
        k = key(a) if a is not None else None
        if a is not None and _flags(a) and (not run or k == last):
            run.append(a)
            last = k
            continue
        if len(run) > 1:
            fl = [_flags(q) for q in run]
            for i, q in enumerate(run):
                out[id(q)] = []
                for lv in range(1, fl[i] + 1):
                    L, R = i > 0 and fl[i - 1] >= lv, i + 1 < len(run) and fl[i + 1] >= lv
                    out[id(q)].append((lv, "continue" if L and R else "end" if L else "begin" if R
                                       else "forward hook" if i == 0 or (q.s / (2 * q.dur)).denominator == 1 and i + 1 < len(run) else "backward hook"))
        run = [a] if a is not None and _flags(a) else []
        last = k
    return out


def _voices(evs, limit=4):
    """重叠的事件分到不同声部；同起同止并成和弦"""
    merged = {}
    for v, e in evs:
        k = (v, e.s, e.e)
        if k in merged:
            m = merged[k]
            m.pitches, m.src = m.pitches + e.pitches, m.src + e.src
            m.marks = m.marks + [x for x in e.marks if x not in m.marks]
            m.lyric = m.lyric or e.lyric
        else:
            merged[k] = e
    voices = {}
    order = sorted(merged.items(), key=lambda it: (it[1].s, -max(map(midi_of, it[1].pitches)), -it[1].e))
    for (v, _, _), e in order:
        if v:
            last = voices.setdefault(v, [])
            if last and last[-1].e > e.s:
                raise ExportError(f"voice:{v} 里第 {float(e.s):g} 拍的音和前一个音重叠了，换一个声部号")
            last.append(e)
            continue
        for v in range(1, limit + 1):
            if not voices.get(v) or voices[v][-1].e <= e.s:
                break
        else:                                           # 声部用尽：截短最早收的那个
            v = min(voices, key=lambda q: voices[q][-1].e)
            voices[v][-1].e = e.s
            if voices[v][-1].s >= e.s:
                voices[v][-1].pitches += e.pitches
                voices[v][-1].src += e.src
                voices[v][-1].e = e.e
                continue
        voices.setdefault(v, []).append(e)
    return dict(sorted(voices.items()))



# ───────────────────────── MusicXML 写 ─────────────────────────
# GM 鼓键号: (谱面音级, 八度, 符头, 名称)
_DRUMS = {35: ("F", 4, "", "低音鼓 2"), 36: ("F", 4, "", "低音鼓"), 37: ("C", 5, "x", "鼓边"), 38: ("C", 5, "", "军鼓"), 39: ("C", 5, "diamond", "拍手"),
          40: ("C", 5, "", "军鼓 2"), 41: ("A", 4, "", "落地嗵鼓低"), 42: ("G", 5, "x", "闭镲"), 43: ("A", 4, "", "落地嗵鼓高"), 44: ("D", 4, "x", "踩镲"),
          45: ("B", 4, "", "低嗵鼓"), 46: ("G", 5, "circle-x", "开镲"), 47: ("D", 5, "", "中低嗵鼓"), 48: ("D", 5, "", "中高嗵鼓"), 49: ("A", 5, "x", "吊镲 1"),
          50: ("E", 5, "", "高嗵鼓"), 51: ("F", 5, "x", "叮叮镲"), 52: ("B", 5, "x", "中国镲"), 53: ("F", 5, "diamond", "镲帽"), 54: ("E", 5, "triangle", "铃鼓"),
          55: ("B", 5, "x", "水镲"), 56: ("E", 5, "triangle", "牛铃"), 57: ("A", 5, "x", "吊镲 2"), 59: ("F", 5, "x", "叮叮镲 2"), 70: ("E", 5, "x", "沙槌")}
_KIT = {35, 36, 38, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 57}
# 一只鼓的几种打法写在同一线上，符头不同：鼓件 → (哪只鼓的线, 符头)
_STROKE = {"conga_slap": ("conga_hi", "x"), "conga_mute": ("conga_hi", "triangle"), "djembe_slap": ("djembe_tone", "x"), "baya_ke": ("baya_ge", "x"), "tabla_te": ("tabla_na", "x"), "tabla_tin": ("tabla_na", "triangle"), "darbuka_ka": ("darbuka_tek", "x"),
           "surdo_mute": ("surdo", "x"), "triangle_mute": ("triangle", "x"), "guiro_short": ("guiro", "x"), "cajon_slap": ("cajon_hi", "x"), "taiko_rim": ("taiko", "x"), "tanggu_rim": ("tanggu", "x"), "tambora_rim": ("tambora", "x")}
# 不在套鼓通行位置上的件，从高到低：谱上高的在上
_HEIGHT = """triangle pengling belltree jinglebell whistle tambourine shaker maracas cabasa castanets mambo_bell cha_bell cowbell cascara agogo_hi agogo_lo clave ban bangzi woodblock_hi woodblock_lo muyu slitdrum_hi slitdrum xiaoluo naobo kempyang kenong kethuk
bangu bongo_hi bongo_lo tamborim timbale_hi timbale_lo conga_hi conga_lo guiro cajon_hi djembe_tone djembe_bass tabla_na baya_ge darbuka_tek darbuka_dum dhol_hi dhol_lo framedrum_hi framedrum shime taiko tanggu tambora dundun logdrum cuica vibraslap metalhit
surdo dagu odaiko grancassa daluo tamtam kempul gong_ageng impact cajon""".split()
_HEADS = ("x", "triangle", "diamond", "slashed", "square", "cross", "circle-x", "inverted triangle", "arrow up", "arrow down")
_LINES = [("E", 4), ("F", 4), ("G", 4), ("A", 4), ("B", 4), ("C", 5), ("D", 5), ("E", 5), ("F", 5), ("G", 5)]
_FEET = {35, 36, 44}
# 移调乐器：gm_program → (自然音级差, 半音差)，实际音减谱面音
_TRANSPOSE = {8: (7, 12), 9: (14, 24), 13: (7, 12), 43: (-7, -12), 56: (-1, -2), 59: (-1, -2), 60: (-4, -7), 64: (-1, -2), 65: (-5, -9), 66: (-8, -14),
              67: (-12, -21), 68: (-4, -7), 71: (-1, -2), 72: (7, 12), **{k: (-7, -12) for k in range(24, 40)}}
_GM_LANE = dict(bongo_hi=60, bongo_lo=61, conga_slap=62, conga_hi=63, conga_lo=64, timbale_hi=65, timbale_lo=66, agogo_hi=67, agogo_lo=68, cabasa=69, maracas=70, guiro=74, clave=75, woodblock_hi=76, woodblock_lo=77, triangle_mute=80, triangle=81, shaker=82,
                cowbell=56, tambourine=54, vibraslap=58, surdo_mute=86, surdo=87, castanets=85)
_SEMI_DIA = [0, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 6]
_KEYBOARDS = {*range(0, 9), *range(16, 24), 46}
_CLEF = {"G2": ("G", 2, 0, 30, 38), "F4": ("F", 4, 0, 18, 26), "C3": ("C", 3, 0, 24, 32), "C4": ("C", 4, 0, 22, 30), "G2-8": ("G", 2, -1, 23, 31), "G2+8": ("G", 2, 1, 37, 45), "F4-8": ("F", 4, -1, 11, 19)}
_CLEFS = {41: ("C3", "G2"), 42: ("F4", "C4", "G2"), 70: ("F4", "C4"), 57: ("F4", "C4"), 43: ("F4", "C4"), 47: ("F4",), 58: ("F4",),
          **{k: ("F4",) for k in range(32, 40)}, **{k: ("G2",) for k in (8, 9, 13, 40, 56, 59, 60, 64, 65, 66, 67, 68, 69, 71, 72, 73, 74, 75, 78, 110)},
          **{k: ("G2",) for k in range(24, 32)}}

# 音色号 → MusicXML 的标准音色名。不写时排版软件按音色号猜，会把人声、鸟鸣、气头主音认成打击乐，整条旋律印在一条线上
_SOUND = """keyboard.piano.grand keyboard.piano.grand keyboard.piano.electric keyboard.piano.honky-tonk keyboard.piano.electric keyboard.piano.electric keyboard.harpsichord keyboard.clavichord
keyboard.celesta pitched-percussion.glockenspiel pitched-percussion.music-box pitched-percussion.vibraphone pitched-percussion.marimba pitched-percussion.xylophone pitched-percussion.tubular-bells pluck.dulcimer
keyboard.organ.drawbar keyboard.organ.percussive keyboard.organ keyboard.organ.pipe keyboard.organ.reed keyboard.accordion wind.reed.harmonica keyboard.bandoneon
pluck.guitar.nylon-string pluck.guitar.steel-string pluck.guitar.electric pluck.guitar.electric pluck.guitar.electric pluck.guitar.electric pluck.guitar.electric pluck.guitar.electric
pluck.bass.acoustic pluck.bass.electric pluck.bass.electric pluck.bass.fretless pluck.bass.electric pluck.bass.electric pluck.bass.synth pluck.bass.synth
strings.violin strings.viola strings.cello strings.contrabass strings.group strings.group pluck.harp drum.timpani
strings.group strings.group strings.group.synth strings.group.synth voice.aa voice.oo voice.synth brass.group.synth
brass.trumpet brass.trombone brass.tuba brass.trumpet brass.french-horn brass.group brass.group.synth brass.group.synth
wind.reed.saxophone.soprano wind.reed.saxophone.alto wind.reed.saxophone.tenor wind.reed.saxophone.baritone wind.reed.oboe wind.reed.english-horn wind.reed.bassoon wind.reed.clarinet
wind.flutes.flute.piccolo wind.flutes.flute wind.flutes.recorder wind.flutes.panpipes wind.flutes.bottle wind.flutes.shakuhachi wind.flutes.whistle wind.flutes.ocarina""".split() + ["synth.tone.square", "synth.tone.sawtooth"] + ["synth.tone.sine"] * 22 + """
pluck.sitar pluck.banjo pluck.shamisen pluck.koto pitched-percussion.kalimba wind.pipes.bagpipes strings.fiddle wind.reed.shenai""".split() + ["synth.tone.sine"] * 16
_SINGER = {"soprano": "soprano", "mezzo": "mezzo-soprano", "contralto": "alto", "alto": "alto", "tenor": "tenor", "baritone": "baritone", "bass": "bass", "child": "child", "female": "female", "male": "male"}


def _sound(tr, gm):
    ins = tr.get("inst")
    if getattr(ins, "family", None) in ("voice", "choir") or tr.get("voice"):
        return "voice." + next((v for w, v in _SINGER.items() if w in getattr(ins, "name", "").split("_")), "vocals")
    return _SOUND[gm]


def interval(semis):
    """实音减谱面音的半音数 → (自然音级差, 半音差)"""
    if isinstance(semis, (tuple, list)):
        return tuple(semis)
    s, o = (1 if semis >= 0 else -1), abs(int(semis))
    return s * (_SEMI_DIA[o % 12] + 7 * (o // 12)), s * o


def _shift(p, diatonic, chromatic):
    """按音程移动 (step, alter, octave)，拼写随音程走"""
    s, a, o = p
    whole = int(np.floor(a + 0.5)) if abs(a % 1 - .5) > 1e-6 else int(np.floor(a))
    d = _LET.index(s) + 7 * o + diatonic
    m = 12 * (o + 1) + _STEP[s] + whole + chromatic
    return _LET[d % 7], m - 12 * (d // 7 + 1) - _STEP[_LET[d % 7]] + (a - whole), d // 7


def _E(tag, *kids, **attr):
    e = ET.Element(tag, {k.replace("_", "-"): str(v) for k, v in attr.items()})
    for k in kids:
        if isinstance(k, ET.Element):
            e.append(k)
        elif k is not None:
            e.text = str(k)
    return e


def _direction(*types, staff=1, placement="below", sound=None):
    d = _E("direction", *[_E("direction-type", t) for t in types], placement=placement)
    d.append(_E("staff", staff))
    if sound:
        d.append(_E("sound", **sound))
    return d


_FONTS = {"win32": "Microsoft YaHei", "darwin": "PingFang SC"}.get(sys.platform, "Noto Sans CJK SC"), "Edwin"      # 中文字体要有真粗体、西文也好看


def _words(text, tag="words", **attr):
    """文字：含中文的用中文字体、不用斜体；其余写明用西文衬线体"""
    if re.search(r"[\u3400-\u9fff]", str(text)):
        bold = attr.pop("font_weight", None) == "bold"
        attr.pop("font_style", None)
        attr["font_family"] = _FONTS[0]
        if bold:
            attr["font_weight"] = "bold"
    else:
        attr["font_family"] = _FONTS[1]
    return _E(tag, text, **attr)


def _dia_of(p):
    return _LET.index(p[0]) + 7 * p[2]


def _clefs(tr, evs, bars, transpose, names=None):
    """逐小节选谱号 → [(小节, 名)]：在这件乐器惯用的几种里，让加线最少又不频繁更换"""
    gm = int(tr.get("gm_program") or 0)
    rows = [[] for _ in bars.start]
    for e in evs:
        for p in e.pitches:
            d = _dia_of(_shift(p, -transpose[0], -transpose[1])) if transpose else _dia_of(p)
            rows[bars.index(e.s)].append(d)
    names = names or tr.get("clefs") or _CLEFS.get(gm)
    if not names:
        flat = sorted(d for r in rows for d in r) or [35]
        cost = {c: sum(max(0, _CLEF[c][3] - d, d - _CLEF[c][4]) for d in flat) + (c == "G2-8") * 1.5 * len(flat) for c in ("G2", "F4", "G2-8", "G2+8")}
        cost["G2+8"] += len(flat) * 6 if flat[len(flat) // 10] < 47 else 0        # 高八度谱号只给整段都在高处的声部
        names = (min(cost, key=cost.get),)
    if len(names) == 1:
        return [(0, names[0])]
    leger = lambda c, d: max(0, _CLEF[c][3] - d, d - _CLEF[c][4]) // 2
    price = lambda c, r: sum((0, .4, 1.8, 4, 7, 10, 14)[min(leger(c, d), 6)] for d in r) + (2.5 if r and all(leger(c, d) > 1 for d in r) else 0)      # 一条加线不碍事，整小节都在两条以上就该换
    INF = 1e9
    far = 10
    far = {c: far + 8 * (i > 1) for i, c in enumerate(names)}      # 大提琴、大管先换次中音谱号，再高才用高音谱号
    state = {c: (0 if c == names[0] else far[c], [c]) for c in names}
    for r in rows:
        new = {}
        for c in names:                                  # 换出去贵，换回本来的谱号便宜；本来的谱号够用时不留在别处
            move = 0, 1.9 if c == names[0] else far[c]
            b = min(names, key=lambda b: state[b][0] + move[b != c])
            new[c] = (state[b][0] + move[b != c] + price(c, r) + (0 if c == names[0] or not r else .2 if price(names[0], r) > 2.5 else max(price(names[0], r) + .3, 2)), state[b][1] + [c])
        state = new
    path = min(state.values(), key=lambda s: s[0])[1][1:]
    out = [(0, path[0])]
    for i, c in enumerate(path):
        if c != out[-1][1]:
            first = next((j for j in range(i, len(rows)) if rows[j]), i)
            out.append((first, c))
    return out


def _measured(tr, meta):
    return tr.get("measured") or _quantize(tr["notes"], *time_map(meta))


def _positions(tr, used):
    """鼓键号 → (音级, 八度, 符头, 名称, 要不要在谱上注明)。套鼓用通行位置；别的打击乐高的在上、低的在下，同一只鼓的几种打法同线不同符头。
    任何两件都不会既同线又同符头。键号超过 127 的是同键异件：余 128 才是 GM 键号"""
    names, lanes = tr.get("drum_names") or {}, tr.get("drum_lanes") or {}
    gm = lambda k: k % 128
    kit = bool({gm(k) for k in used} & _KIT)
    label = lambda k: names.get(k) or _DRUMS.get(gm(k), ("", 0, "", f"打击乐 {k}"))[3]
    if len(used) == 1 and not (kit and len(names) > 1):  # 只有一件：一线谱，符头在线上
        k = used[0]
        return {k: ("E", 4, _DRUMS.get(gm(k), ("", 0, ""))[2] if gm(k) in _KIT else "", label(k), False)}
    out, seat = {}, {}                                    # seat：哪只鼓占了哪条线
    taken = lambda *q: q in {v[:3] for v in out.values()}
    lane = lambda k: lanes.get(k) or next((x for x, g in _GM_LANE.items() if g == gm(k)), "")
    fixed = [k for k in used if gm(k) in _DRUMS and (kit and lane(k) not in _HEIGHT and lane(k) not in _STROKE or gm(k) in _KIT and lane(k) not in _HEIGHT)]
    for k in sorted(fixed, key=lambda k: (gm(k) == 35, k)):
        st, oc, head, _ = _DRUMS[gm(k)]
        if gm(k) == 35 and taken("F", 4, ""):
            oc, st = 4, "E"                               # 两个底鼓：第二个写低一线
        clash = taken(st, oc, head)
        if clash:
            head = next((h for h in _HEADS if not taken(st, oc, h)), head)
        out[k] = (st, oc, head, label(k), gm(k) not in _KIT or clash)
    rest = [k for k in used if k not in out]
    drum = lambda k: _STROKE.get(lane(k), (lane(k) or f"#{k}", ""))
    order = lambda d: _HEIGHT.index(d) if d in _HEIGHT else 999
    drums = sorted(dict.fromkeys(drum(k)[0] for k in rest), key=lambda d: (order(d), -used.index(next(k for k in rest if drum(k)[0] == d)) if order(d) == 999 else 0))
    busy = {v[:2] for v in out.values()}
    free = [q for q in _LINES if q not in busy] + ([q for q in (("A", 5), ("B", 5)) if q not in busy] if kit else [])
    if any(gm(k) in _FEET for k in used):                 # 脚踩的在最下面，手打的不写到它底下去
        free = [q for q in free if _dia_of((q[0], 0, q[1])) > 4 * 7 + 4] or free
    if len(drums) == 1 and not busy:
        free = [("B", 4)]
    elif len(drums) == 2 and not busy:
        free = [("G", 4), ("D", 5)]
    elif len(drums) <= 5 and not busy:                    # 件数少时只用线，不用间
        free = {3: [("G", 4), ("B", 4), ("D", 5)], 4: [("E", 4), ("G", 4), ("B", 4), ("D", 5)], 5: [("E", 4), ("G", 4), ("B", 4), ("D", 5), ("F", 5)]}[len(drums)]
    free.sort(key=lambda q: _dia_of((q[0], 0, q[1])), reverse=True)
    n = len(drums)
    for i, d in enumerate(drums):
        seat[d] = free[round(i * (len(free) - 1) / max(n - 1, 1))] if n <= len(free) else free[i % len(free)]
    for k in rest:
        d, head = drum(k)
        st, oc = seat[d]
        head = head or ("x" if d == "cascara" else "triangle" if re.search(r"bell|agogo|triangle|pengling|luo|tamtam|naobo|ke[nmt]|gong", d) else "")
        if taken(st, oc, head):
            head = next((h for h in ("", *_HEADS) if not taken(st, oc, h)), head)
        out[k] = (st, oc, head, label(k), True)
    if rest:                                              # 混着别的件时，通行位置上的也注明，免得军鼓被当成廷巴
        out = {k: (*v[:4], True) for k, v in out.items()}
    return out


def _unpitched(used):
    """谱面键号 → 写进文件的 GM 键号。排版软件按键号认符头，同一分部里两件不能共用一个键：同键异件的第二件借最近的空键"""
    out = {k: k for k in used if k < 128}
    for k in used:
        if k >= 128:
            out[k] = min((x for x in range(27, 88) if x not in out.values()), key=lambda x: abs(x - k % 128))
    return out


def _events(tr, bars, keyat, meta):
    """measured → {(staff, voice): [_Ev]}"""
    drums, w = bool(tr.get("drums")), f"轨 {tr.get('name')!r}"
    rows = sorted(_measured(tr, meta), key=lambda r: r[0])
    beats, secs = time_map(meta)
    lyr, last = {}, None
    hyphen = False
    for b, t in _lyrics(tr, beats, secs):
        if t == "_":
            if last is not None:
                lyr[last][2] = True
            continue
        hy = t.endswith("-") and len(t) > 1
        last = snap(b)
        lyr[last] = [t[:-1] if hy else t, {(0, 0): "single", (0, 1): "begin", (1, 1): "middle", (1, 0): "end"}[hyphen, hy], False]
        hyphen = hy
    evs, explicit = [], False
    for b, d, ps, v, marks in rows:
        s = snap(b)
        e = snap(b + d)
        if abs(float(e - s) - d) > 2e-3 or e <= s:
            e = s + (snap(d) or F(1, 16))
        mk = [_mark(m, f"{w} 第 {float(s):g} 拍") for m in marks or ()]
        explicit |= any(m[0] == "dynamics" and m[1] not in _ACCENTS for m in mk)
        voice = next((int(a) for n, a in mk if n == "voice"), 0)
        row = next((int(a) for n, a in mk if n == "staff"), 0)
        if not len(ps or ()):
            continue
        fifths, mode = keyat(s)[:2]
        pit = [("C", int(p) - 12, 0) for p in ps] if drums and all(not isinstance(p, str) for p in ps) else [parse_pitch(p, fifths, mode in ("minor", "aeolian"), f"{w} 第 {float(s):g} 拍") for p in ps]
        ev = _Ev(s, e, pit, _vel(v), [m for m in mk if m[0] not in ("voice", "lyric", "staff", "src", "cut")])
        ev.src = (lambda q: q if len(q) == len(pit) else (q or [0])[:1] * len(pit))([int(x) for n, a in mk if n == "src" for x in a.split(",")])
        ev.cut = next((s + snap(float(a)) for n, a in mk if n == "cut"), None)
        ev.dyn = v if isinstance(v, str) else None
        ev.staff = row
        evs.append((voice, ev))
    span = [midi_of(p) for _, e in evs for p in e.pitches] or [60]
    staves = tr.get("staves")
    grand = bool(staves) or staves is None and not drums and int(tr.get("gm_program") or 0) in _KEYBOARDS - {8} and min(span) < 55 and max(span) > 64
    solo = all(b.s >= a.e for (_, a), (_, b) in zip(evs, evs[1:]))      # 键盘上的单条旋律：留在一行谱里，越出太远才换行
    parts, hand = {k + 1: [] for k in range(len(staves) if staves else 2)}, None
    for voice, e in evs:
        if drums:
            feet = [p for p in e.pitches if int(round(midi_of(p))) % 128 in _FEET]
            hands = [p for p in e.pitches if p not in feet]
            groups = [(1, voice, e.pitches)] if voice else [(1, 1, hands), (1, 2, feet)] if {k % 128 for k in map(round, span)} & (_KIT - _FEET) else [(1, 1, e.pitches)]      # 有军鼓、镲的才是手脚并用的套鼓
        elif staves and e.staff:
            groups = [(e.staff, voice, e.pitches)]
        elif grand:
            ms = sorted(e.pitches, key=midi_of)
            wide = midi_of(ms[-1]) - midi_of(ms[0]) > 12
            mean = sum(map(midi_of, ms)) / len(ms)
            hand = (2 if mean < 60 else 1) if hand is None or not solo else 2 if mean < 55 else 1 if mean > 64 else hand
            up = [p for p in ms if midi_of(p) >= 60] if wide else ms if hand == 1 else []
            groups = [(1, voice, up), (2, voice, [p for p in ms if p not in up])]
        else:
            groups = [(1, voice, e.pitches)]
        first = True
        for staff, v, ps in groups:
            if ps:
                q = _Ev(e.s, e.e, ps, e.vel, e.marks if first else [m for m in e.marks if m[0] in MARKS and MARKS[m[0]][0] in ("articulations", "head")])
                q.dyn, first = e.dyn if first else None, False
                q.src, q.cut = [e.src[next(i for i, x in enumerate(e.pitches) if x is p)] for p in ps], e.cut
                parts[staff].append((v, q))
    if drums and tr.get("fill"):                        # 短击写满到下一击或拍末，不留一串碎休止
        for v in {q for q, _ in parts[1]}:
            lst = [e for q, e in parts[1] if q == v]
            on = sorted({e.s for e in lst})
            for e in lst:
                if any(m[0] == "tremolo" for m in e.marks):
                    continue
                bi = bars.index(e.s)
                x, lat = e.s - bars.start[bi] + bars.off[bi], bars.lat[bi]
                edge = next((b for b in (*lat.beats, lat.bar) if b > x)) - bars.off[bi] + bars.start[bi]
                nx = on[bisect_right(on, e.s)] if bisect_right(on, e.s) < len(on) else edge
                e.e = min(edge, nx)
    out = {}
    for staff, lst in parts.items():
        for v, voice in _voices(lst).items():
            out[staff, v] = voice
    for key in sorted(out):                             # 歌词挂在最上面的声部
        for e in out[key]:
            if e.s in lyr and e.lyric is None:
                e.lyric = lyr.pop(e.s)
    for key in sorted(out):                             # 一字多音：后面没有新字的连音都归这个字，末一个音标延长线的终点
        cur = hold = None
        for a, b in zip(out[key], [*out[key][1:], None]):
            names = {m[0] for m in a.marks}
            if a.lyric and a.lyric[0]:
                cur, hold = a, "字" if a.lyric[2] is True else "连" if "slur-start" in names else None
                a.lyric[2] = False
            elif hold == "连" and "slur-stop" in names:
                hold = None
            if hold and b is not None and b.lyric is None and b.s <= a.e:
                if cur.lyric[1] in ("single", "end"):   # 词没唱完的拖腔由排版软件画连字符
                    cur.lyric[2], b.lyric = "start", ["", "", "on"]
            else:
                if a.lyric and a.lyric[2] == "on":
                    a.lyric[2] = "stop"
                cur = hold = None
    # 力度：写名字的照写；给数字又没有另列力度线的，按小节平均取档，变化够大才标
    flat = sorted((e for k in sorted(out) for e in out[k]), key=lambda e: e.s)
    cur = None
    for e in flat:
        if e.dyn and e.dyn == cur:
            e.dyn = None
        cur = e.dyn or cur
    if not explicit and cur is None and tr.get("levels", True) and not any(d[1] == "dyn" for d in tr.get("dirs") or ()):
        byb, level = {}, None
        for e in flat:
            byb.setdefault(bars.index(e.s), []).append(e)
        for _, es in sorted(byb.items()):
            mean = float(np.mean([e.vel for e in es]))
            if level is None or abs(mean - DYNAMICS[level]) > .09:
                level = min(_LEVELS, key=lambda n: abs(DYNAMICS[n] - mean))
                es[0].dyn = level
    return out, grand


_ACCID = {0: "natural", 1: "sharp", 2: "double-sharp", -1: "flat", -2: "flat-flat", .5: "quarter-sharp", -.5: "quarter-flat",
          1.5: "three-quarters-sharp", -1.5: "three-quarters-flat"}


def _accidentals(table, bars, sigs, trans):
    """→ {(id(atom), 音序号): (临时记号名, 是否提示性)}。同一小节同一线间一次为准；上一小节变过的音回到调号时加括号提示"""
    out, before, cur_key = {}, {}, None
    for bi in range(len(bars.start)):
        f = sigs[bi]
        sig = {s: f.get(s, 0) for s in _LOF}
        state, warn = {}, before if cur_key == f else {}
        items = [(a.s, st, v, id(a), a) for st, v, atoms in table.get(bi, ()) for a in atoms if a.ev]
        for _, st, _, _, a in sorted(items, key=lambda q: q[:3]):
            for i, p in enumerate(sorted(a.ev.pitches, key=midi_of)):
                s, al, o = _written(p, trans[bi])
                now = state.get((st, s, o), sig[s])
                if a.first:
                    if al != now:
                        out[id(a), i] = (_ACCID.get(round(al * 2) / 2, "natural"), False)
                    elif al == sig[s] and (st, s, o) not in state and (
                            warn.get((st, s, o), sig[s]) != sig[s] or any(k[0] == st and k[1] == s and v != sig[s] for k, v in state.items())):
                        out[id(a), i] = (_ACCID.get(round(al * 2) / 2, "natural"), True)
                    state[st, s, o] = al
        before, cur_key = state, f
    return out


def _written(p, tr):
    return _shift(p, -tr[0], -tr[1]) if tr else p


def _note_xml(at, div, ctx, voice, staff, beams, slide_stop, trans, accid):
    """一个 _Atom → [note 元素]，和弦各音依次排列"""
    typ = _face(at.face)
    ev = at.ev
    vno = voice + 4 * (staff - 1)
    tail = [_E("staff", staff)] if ctx["grand"] else []
    pos = ctx["pos"]
    if ev is None:
        n = _E("note", _E("rest"), _E("duration", int(at.dur * div)), _E("voice", vno), **({"print_object": "no"} if at.hide else {}))
        if at.whole and not at.tups:
            n[0].set("measure", "yes")
            typ = None
        ps = [None]
    else:
        ps, src = zip(*sorted(zip(ev.pitches, ev.src), key=lambda q: midi_of(q[0])))
    out = []
    names = {m[0] for m in ev.marks} if ev else set()
    for i, p in enumerate(ps):
        if p is not None:
            n = _E("note", id=f"{ctx['pid']}.t{src[i]}.{next(ctx['count'])}", dynamics=round(ev.vel * 127 / 90 * 100, 2))
            if i:
                n.append(_E("chord"))
            _pitch_xml(n, p, pos, trans)
            n.append(_E("duration", int(at.dur * div)))
            if not at.first:
                n.append(_E("tie", type="stop"))
            if not at.last:
                n.append(_E("tie", type="start"))
            if pos is not None:
                n.append(_E("instrument", id=f"{ctx['pid']}-I{int(round(midi_of(p))) + 1}"))
            n.append(_E("voice", vno))
        if typ:
            n.append(_E("type", typ[0]))
            n.extend([_E("dot") for _ in range(typ[1])])
        ac = accid.get((id(at), i)) if p is not None else None
        if ac:
            n.append(_E("accidental", ac[0], **({"cautionary": "yes", "parentheses": "yes"} if ac[1] else {})))
        if at.tups:
            num = den = 1
            for _, a, b, *_ in at.tups:
                num, den = num * a, den * b
            n.append(_E("time-modification", _E("actual-notes", num), _E("normal-notes", den), _E("normal-type", _TYPES[at.tups[-1][3]])))
        if pos is not None and p is not None and ctx["voices"] > 1:
            n.append(_E("stem", "down" if voice == 2 else "up"))
        if p is not None:
            head = "x" if "dead" in names else pos[int(round(midi_of(p)))][2] if pos is not None else ""
            if head:
                n.append(_E("notehead", head))
            if "ghost" in names and n.find("type") is not None:      # 幽灵音印小音符：MuseScore 把括号符头的两个括号叠在一起，认不出
                only = [q for m, a in ev.marks if m == "ghost" and a for q in a.split(",")]
                if not only or any(abs((float(q) if q.lstrip("-").isdigit() else midi_of(q)) - midi_of(p)) < .3 for q in only):
                    n.find("type").set("size", "cue")
        n.extend(tail)
        if i == 0:
            n.extend([_E("beam", st, number=k) for k, st in beams or ()])
        no = _E("notations")
        if p is not None:
            if not at.first:
                no.append(_E("tied", type="stop"))
            if not at.last:
                no.append(_E("tied", type="start"))
            elif "let-ring" in names:
                no.append(_E("tied", type="let-ring"))
        if i == 0:
            for k, (tid, a, b, unit, start, stop) in enumerate(at.tups, 1):
                if start:
                    t = _E("tuplet", type="start", number=k, bracket="no" if tid in ctx["beamed"] else "yes",
                           show_number="both" if b not in (2, 4, 8) else "actual")
                    if len(at.tups) > 1:
                        t.extend([_E("tuplet-actual", _E("tuplet-number", a), _E("tuplet-type", _TYPES[unit])),
                                  _E("tuplet-normal", _E("tuplet-number", b), _E("tuplet-type", _TYPES[unit]))])
                    no.append(t)
            for k, (tid, a, b, unit, start, stop) in reversed(list(enumerate(at.tups, 1))):
                if stop:
                    no.append(_E("tuplet", type="stop", number=k))
            if ev:
                _marks_xml(no, at, vno, slide_stop, ('below' if voice in (2, 4) else 'above') if staff in ctx.get('shared', ()) else None, trans)
            if at.fermata:
                no.append(_E("fermata", type="upright"))
        elif ev and at.first and (m := next((m for m in ev.marks if m[0] == "arpeggio"), None)):
            no.append(_E("arpeggiate", **({"direction": "down"} if m[1] == "down" else {})))
        if len(no):
            n.append(no)
        if i == 0 and ev and at.first and ev.lyric:
            text, syl, ext = ev.lyric
            if text:
                n.append(_E("lyric", _E("syllabic", syl), _E("text", text), _E("extend", type="start") if ext == "start" else _E("extend") if ext else None, number=1))
            elif ext == "stop":
                n.append(_E("lyric", _E("extend", type="stop"), number=1))
        out.append(n)
    return out


def _pitch_xml(n, p, pos, trans):
    if pos is not None:
        st, oc = pos[int(round(midi_of(p)))][:2]
        n.append(_E("unpitched", _E("display-step", st), _E("display-octave", oc)))
    else:
        s, a, o = _written(p, trans)
        a = round(a * 2) / 2                             # 谱面只写到四分之一音，零碎音分留在 MIDI 里
        n.append(_E("pitch", _E("step", s), _E("alter", f"{a:g}") if a else None, _E("octave", o)))


_SIGNS = {"#": 1, "b": -1, "n": 0, "x": 2, "bb": -2, "qb": -.5, "qs": .5}


def _marks_xml(no, at, vno, slide_stop, side=None, trans=None):
    groups, stop = {}, []
    if slide_stop and at.first:                           # 先收上一条滑音线，再起下一条，不然排版软件会丢掉一条
        no.append(_E(slide_stop, type="stop", number=1, line_type="solid" if slide_stop == "slide" else "wavy"))
    for name, arg in at.ev.marks:
        if name == "dynamics" or MARKS[name][0] in ("dir", "ring", "voice"):
            continue
        grp, tag, _ = MARKS[name]
        if name == "slur-start" and at.first:
            no.append(_E("slur", type="start", number=arg or vno, **({"placement": side} if side else {})))
        elif name == "slur-stop" and at.last:
            stop.append(_E("slur", type="stop", number=arg or vno))
        elif grp == "line" and at.go:
            no.append(_E(tag, type="start", number=1, line_type="solid" if name == "slide" else "wavy"))
        elif name == "fermata" and at.last:
            no.append(_E("fermata", type="upright"))
        elif name == "arpeggio" and at.first:
            no.append(_E("arpeggiate", **({"direction": "down"} if arg == "down" else {})))
        elif grp in ("articulations", "ornaments", "technical"):
            if at.last if name in ("breath", "caesura", "fall", "doit") else at.first or name == "tremolo":
                k = _E(tag, "comma" if name == "breath" else (arg or 3) if name == "tremolo" else arg if name == "string" else None)
                if name == "tremolo":
                    k.set("type", "single")
                if name == "marcato":
                    k.set("type", "up")
                if name == "bend":
                    k.extend([_E("bend-alter", (arg or "2").rstrip("p")), *[_E("pre-bend")] * (arg or "").endswith("p")])
                g = groups.setdefault(grp, _E(grp))
                g.append(k)
                if name in ("trill", "mordent-up", "mordent-down", "turn-up", "turn-down") and arg:
                    for j, x in enumerate(arg.split("/")):
                        if x:                             # 邻音的记号：移调谱上跟着邻音一起移，还原可能变成升降
                            up = name != "mordent-down" and not j
                            k = _dia_of((max if up else min)(at.ev.pitches, key=midi_of)) + (1 if up else -1)
                            g.append(_E("accidental-mark", _ACCID[_written((_LET[k % 7], _SIGNS[x], k // 7), trans)[1]], placement="above" if up else "below"))
    for k in stop:
        no.insert(0, k)
    no.extend(groups.values())


def _harmony(c, where, trans=None, shift=0):
    parts = parse_chord(c, where) if isinstance(c, str) else chord_parts(c)
    if parts is None:
        return None
    root, alter, kind, text, degs, bass = parts
    if root is None:
        return _E("harmony", _E("root", _E("root-step", "C", text="")), _E("kind", kind, text=text))

    def mv(step, alter):
        s, a, o = step, alter, 4
        if shift:
            s, a, o = _shift((s, a, o), shift, 0)
        if trans:
            s, a, o = _shift((s, a, o), -trans[0], -trans[1])
        if abs(a) > 1:                                    # 和弦名不用重升重降
            s, a, _ = parse_pitch(midi_of((s, a, o)), 1 if a > 0 else -1)
        return s, int(a)
    root, alter = mv(root, alter)
    bass = mv(*bass) if bass else None
    return _E("harmony", _E("root", _E("root-step", root), _E("root-alter", alter) if alter else None), _E("kind", kind, text=text),
              _E("bass", _E("bass-step", bass[0]), _E("bass-alter", bass[1]) if bass[1] else None) if bass else None,
              *[_E("degree", _E("degree-value", d), _E("degree-alter", a), _E("degree-type", how)) for a, d, how in degs])


_UNIT = {"w": "whole", "h": "half", "q": "quarter", "e": "eighth", "s": "16th"}


def _tempo_marks(meta, bars):
    """→ [(拍, direction 或 sound)]。照谱读得出每一刻的速度：起速写数字；渐变写 rit. / accel.，后面接得上的在到达处写数字，接不上的（跳到别的速度、或一直到完）
    在开头写明走到多少（rit. → 54，单位同前）；快慢变化率不同的两段渐变各写各的，接头处写数字。正好回到谱上最近印的那个速度才写 a tempo，别的都写数字。
    曲子里明写了速度的段首（meta 的 _tempo_at）差百分之二就印，其余差百分之四才印。散板里数字和渐变都不印，快慢由奏的人定；散板过后写明数字。
    沿途的速度另写进 <sound>，播放软件照着走。"""
    if meta.get("time_map") is not None:
        b, s = time_map(meta)
        pts = [(0.0, 60 * (b[-2] - b[0]) / (s[-2] - s[0]))]
    else:
        tm = _tempo(meta)
        pts = list(zip(tm.b, tm.q))
    last = float(bars.end)
    told = sorted(float(x) for x in meta.get("_tempo_at") or ())
    said_at = lambda b: any(abs(x - b) < 1e-3 for x in told)
    segs = []                                             # [起拍, 止拍, 起速, 止速, 方向]；方向相同、首尾相接的渐变并成一条
    for (b0, q0), (b1, q1) in zip(pts, [*pts[1:], (last, pts[-1][1])]):
        if b1 - b0 < 1e-4 or b0 >= last - 1e-4:
            continue
        up = int(q1 > q0) - int(q1 < q0) if abs(q1 / q0 - 1) > .002 else 0
        g = segs[-1] if segs else None
        same = lambda: not up or abs(g[2] + (q1 - g[2]) * (b0 - g[0]) / (b1 - g[0]) - q0) < .015 * q0
        if g and g[4] == up and abs(g[3] / q0 - 1) < .01 and same():
            g[1], g[3] = b1, q1
        else:
            segs.append([b0, b1, q0, q1, up])
    segs = [[a, min(z, last), u, u + (v - u) * (min(z, last) - a) / (z - a), k] for a, z, u, v, k in segs]
    zh = meta.get("_idiom") == "chinese"
    free = [(float(a), float(z)) for a, z in meta.get("free") or ()]
    for x in sorted({x for q in free for x in q}):        # 进出散板处切开：出来的第一拍要重写数字
        i = next((i for i, q in enumerate(segs) if q[0] + 1e-4 < x < q[1] - 1e-4), None)
        if i is not None:
            a, z, u, v, k = segs[i]
            m = u + (v - u) * (x - a) / (z - a)
            segs[i:i + 1] = [a, x, u, m, k], [x, z, m, v, k]
    words = {}
    for b, w, *_ in meta.get("words") or ():
        words[snap(b)] = "  ".join(dict.fromkeys([*words.get(snap(b), "").split("  "), str(w)])).strip()
    feels = meta.get("swing") or ()
    feels = {snap(b): w for b, w in ([(0, feels)] if isinstance(feels, str) else feels)}
    units = meta.get("units") or {}
    out, now, shown, unit0, was, done, said, need = [], None, None, None, False, set(), None, False      # shown：谱上最近印的那个数字

    def number(q, u):
        size = NOTE_LEN[u[0]] * (1.5 if "." in u else 1)
        return _E("metronome", _E("beat-unit", _UNIT[u[0]]), _E("beat-unit-dot") if "." in u else None, _E("per-minute", f"{q / size:.0f}"))

    def mark(b, q, u, words_, show):
        types = [_words(w + ("  " if show else ""), font_weight="bold") for w in words_] + ([number(q, u)] if show else [])
        if not types:
            return
        out.append((snap(b), _direction(*types, placement="above", sound={"tempo": f"{q:.4f}".rstrip("0").rstrip(".")})))
    for k, (b0, b1, q0, q1, up) in enumerate(segs):
        ramp = abs(q1 / q0 - 1) > .04
        m = bars.meter[bars.index(snap(b0))]
        u = next((u for v, u in units.items() if abs(v / q0 - 1) < 1e-3), None) or \
            ("q." if m.compound and m.den == 8 else "e." if m.compound and m.den == 16 else "q")
        loose = any(a - 1e-6 <= b0 < z - 1e-6 for a, z in free)
        w = [words[snap(b0)]] if snap(b0) in words else []
        done |= {snap(b0)} & set(words)
        w, said = [x for x in w if x != said], w[0] if w else said      # 同一个词接着用就不重复写
        off = abs(q0 / now - 1) if now else 1
        start = [feels.pop(snap(b0))] if snap(b0) in feels else []
        if loose:                                         # 散板：数字、渐变都不印
            if w or start:
                mark(b0, q0, u, start + w, False)
            else:
                out.append((snap(b0), _E("sound", tempo=f"{q0:.3f}")))
        elif was and shown and abs(q0 / shown - 1) < .01 and not w and u == unit0:
            mark(b0, q0, u, [*start, "原速" if zh else "a tempo"], False)
        elif now is None or w or u != unit0 or need or off > (.02 if said_at(b0) else .04):
            mark(b0, q0, u, start + w, True)
            shown = q0
        else:
            q0 = now if not ramp else q0                  # 差得太少，读谱人仍按原来的走
            for x in start:
                out.append((snap(b0), _direction(_words(x, font_weight="bold"), placement="above")))
        nx = segs[k + 1] if k + 1 < len(segs) else None
        need = ramp and not loose and nx is not None and abs(nx[2] / q1 - 1) <= .02 and not any(a - 1e-6 <= nx[0] < z - 1e-6 for a, z in free)
        if ramp:                                          # 到达的速度：接得上的写在到达处，接不上的写在这里
            if not loose:
                word = ("渐慢" if q1 < q0 else "渐快") if zh else ("poco " if abs(q1 / q0 - 1) < .1 else "") + ("rit." if q1 < q0 else "accel.")
                size = NOTE_LEN[u[0]] * (1.5 if "." in u else 1)      # 只写数，单位就是刚写过的那种音符：一处放两个节拍器记号，排版软件只认后一个
                out.append((snap(b0), _direction(_words(word + ("" if need else f" → {q1 / size:.0f}"), font_style="italic"), placement="above")))
            n = min(max(int(np.ceil(abs(np.log(q1 / q0)) / .02)), 2), int((b1 - b0) * 4 + .01) or 1)
            for i in range(1, n):
                x = snap(round((b0 + (b1 - b0) * i / n) * 4) / 4)
                if b0 < x < b1 and (not out or out[-1][0] < x):
                    out.append((x, _E("sound", tempo=f"{q0 + (q1 - q0) * (float(x) - b0) / (b1 - b0):.3f}")))
        now, was, unit0 = None if loose else q1 if ramp else q0, ramp and not loose, u
    for b, w in [*((b, w) for b, w in words.items() if b not in done), *feels.items()]:      # 速度没变、只写了字的地方
        out.append((b, _direction(_words(w, font_weight="bold"), placement="above")))
    return out


def to_musicxml(tracks, meta, path, *, transposed=False, nested=False):
    """写 MusicXML 4.0。transposed=True 时移调乐器按谱面音记（分谱、演出总谱），否则记实际音高；
    吉他、贝斯、低音提琴、短笛、钟琴这类八度移调乐器总按习惯的八度记。
    连音里套连音默认摊平成一个等值的连音（三连音里套三连音写成九连音）：MuseScore 读不了嵌套；nested=True 照嵌套写。"""
    meta = _check(tracks, meta)
    end = max([F(0)] + [snap(r[0] + r[1]) for tr in tracks for r in _measured(tr, meta)] + ([snap(meta["_end"])] if "_end" in meta else []))
    bars = _Bars(meta, end)
    n = len(bars.start)
    keys = [(b, *signature(k)) for b, k, *_ in _points(meta, "keys")]
    keyat = lambda b: next(((f, m, s) for kb, f, m, s in reversed(keys) if kb <= b), (0, "major", 0))
    keybar = {bars.edge(b, f"keys 第 {i + 1} 项"): (f, m) for i, (b, f, m, _) in enumerate(keys)}
    keybar.setdefault(0, keyat(F(0))[:2])
    modal = {bars.edge(b, "keys"): modal_signature(k) for b, k, *_ in _points(meta, "keys")}      # 中立音写进调号
    left, right = {}, {}
    for i, r in enumerate(meta.get("repeats") or ()):
        a, z, times = (*r, 2)[:3]
        left.setdefault(bars.edge(a, f"repeats 第 {i + 1} 项"), []).append(_E("repeat", direction="forward"))
        right.setdefault(bars.edge(z, f"repeats 第 {i + 1} 项") - 1, []).append(_E("repeat", direction="backward", **({"times": times} if times > 2 else {})))
    for i, (a, z, no) in enumerate(meta.get("endings") or ()):
        left.setdefault(bars.edge(a, f"endings 第 {i + 1} 项"), []).insert(0, _E("ending", number=no, type="start"))
        right.setdefault(bars.edge(z, f"endings 第 {i + 1} 项") - 1, []).insert(0, _E("ending", number=no, type="stop"))
    secs = _points(meta, "sections")
    double = {bars.index(b) - 1 for b, *_ in secs if b > 0 and bars.start[bars.index(min(b, bars.end - F(1, 64)))] == b}

    parts, dens = [], {1}
    for ti, tr in enumerate(tracks):
        voices, grand = _events(tr, bars, keyat, meta)
        table = {}
        for (staff, v), evs in voices.items():
            low = min(q for st, q in voices if st == staff)
            i = 0
            for bi, (b0, size, off, lat) in enumerate(zip(bars.start, bars.length, bars.off, bars.lat)):
                segs, pos = [], b0
                while i < len(evs) and evs[i].e <= b0:
                    i += 1
                for j in range(i, len(evs)):
                    e = evs[j]
                    if e.s >= b0 + size:
                        break
                    if e.s > pos:
                        segs.append((pos - b0 + off, e.s - b0 + off, None))
                    pos = min(e.e, b0 + size)
                    for x, y in zip(q := [max(e.s, b0), *[c for c in (e.cut,) if c and max(e.s, b0) < c < pos], pos], q[1:]):
                        segs.append((x - b0 + off, y - b0 + off, e))
                if pos < b0 + size:
                    segs.append((pos - b0 + off, size + off, None))
                if all(s[2] is None for s in segs) and (v > low or any(e.s < b0 + size and e.e > b0 for (s2, w), es in voices.items() if s2 == staff and w != v for e in es)):
                    continue                              # 这一小节别的声部有音，空着的声部不印悬空的全休止
                try:
                    atoms = _notate(segs, off, off + size, lat, True, nested)
                except ExportError as x:
                    raise ExportError(f"轨 {tr.get('name')!r} 第 {bi + 1} 小节：{x}") from None
                for a in atoms:
                    if a.ev:                            # 跨小节：是否整音的首尾
                        a.first, a.last = a.s + b0 - off == a.ev.s, a.s + a.dur + b0 - off == a.ev.e
                        a.go = a.s + b0 - off == a.ev.cut if a.ev.cut else a.last
                    dens.add(a.dur.denominator)
                    for h, *_ in meta.get("holds") or ():
                        if v == low and a.s + b0 - off <= F(h + 1e-5).limit_denominator(10000) < a.s + a.dur + b0 - off:
                            a.fermata = True
                table.setdefault(bi, []).append((staff, v, atoms))
        parts.append((tr, table, voices, grand))

    lead = next((i for i, tr in enumerate(tracks) if not tr.get("drums")), 0)
    glob = [(b, 2, _direction(_E("rehearsal", x), placement="above")) for b, x, *_ in secs] + [(b, 3, d) for b, d in _tempo_marks(meta, bars)]
    glob += [(b, 1.5, _direction(_words(x, enclosure="rectangle", font_size=9), placement="above")) for b, x, *_ in _points(meta, "cues")]
    if meta.get("note"):
        glob.append((F(0), 1.6, _direction(_words(meta["note"], font_size=9), placement="above")))
    free = [(snap(a), snap(z)) for a, z in meta.get("free") or ()]
    loose = [any(a <= b < z for a, z in free) for b in bars.start]
    chords = [(b, c, keyat(b)[2]) for b, c, *_ in _points(meta, "chords")] if any(not tr.get("drums") for tr in tracks) else []      # 打击乐分谱用不着和弦名，印了反而把长休止拆碎
    if transposed and len(parts) == 1 and chords:         # 分谱：歇着的小节不印和弦名，长休止才并得起来；歇完进来的那一小节补上当时的和弦
        busy = {bi for bi, rows in parts[0][1].items() if any(a.ev for _, _, ats in rows for a in ats)}
        kept = []
        for bi in sorted(busy):
            b0, here = bars.start[bi], [c for c in chords if bars.start[bi] <= c[0] < bars.start[bi] + bars.length[bi]]
            now = next((c for c in reversed(chords) if c[0] <= b0), None)
            kept += ([(b0, *now[1:])] if now and bi - 1 not in busy and not any(c[0] == b0 for c in here) else []) + here
        chords = kept
    dens |= {b.denominator for b, *_ in glob} | {b.denominator for b, *_ in chords} | {snap(d[0]).denominator for tr in tracks for d in tr.get("dirs") or ()}
    div = lcm(*dens)

    title = _E("work", _E("work-title", meta.get("title") or ""))
    root = _E("score-partwise", title, version="4.0")
    root.append(_E("identification", _E("creator", meta["composer"], type="composer") if meta.get("composer") else None, _E("encoding", _E("software", "yue")),
                   _E("miscellaneous", *[_E("miscellaneous-field", "|".join(tr.get("sources") or [str(tr.get("id") or tr.get("name") or "")]), name=f"source-P{i + 1}") for i, tr in enumerate(tracks)])))
    lines = sum(len(tr.get("staves") or ()) or 1 + grand for tr, _, _, grand in parts)
    moved = not transposed and any(not tr.get("drums") and (interval(tr["transpose"]) if tr.get("transpose") is not None else _TRANSPOSE.get(int(tr.get("gm_program") or 0), (0, 0)))[1] % 12 for tr, *_ in parts)
    corner = meta.get("subtitle") or ("实音总谱　Score in C" if moved else None)
    wide, high = (210, 297) if lines <= 30 else (297, 420)      # 三十行以上 A4 上要缩得看不清，用 A3
    size = 7 if lines <= 3 else 6 if lines <= 8 else 4.8 if lines <= 12 else 4.4 * min(1, (26 if lines <= 30 else 38) / lines)      # 谱行多就用小一号的谱，一页至少放下一整组；真放不放得下，排完再看（typeset）
    u = 40 / size                                         # 单位是 1/10 线距
    margins = _E("page-margins", *[_E(m, round(12 * u)) for m in ("left-margin", "right-margin", "top-margin", "bottom-margin")], type="both")
    root.append(_E("defaults", _E("scaling", _E("millimeters", size), _E("tenths", 40)), _E("concert-score") if moved else None, _E("page-layout", _E("page-height", round(high * u)), _E("page-width", round(wide * u)), margins), _E("word-font", font_family=_FONTS[0], font_size=10), _E("lyric-font", font_family=_FONTS[not re.search(r"[\u3400-\u9fff]", "".join(str(m) for tr in tracks for r in _measured(tr, meta) for m in r[4] or () if str(m).startswith("lyric:")))], font_size=10)))
    top = round((high - 12) * u)
    root.append(_E("credit", _E("credit-type", "title"), _words(tag="credit-words", text= meta.get("title") or "", default_x=round(wide / 2 * u), default_y=top, font_size=22, justify="center", valign="top"), page="1"))
    if corner:
        root.append(_E("credit", _E("credit-type", "part name" if meta.get("subtitle") else "lyricist"), _words(tag="credit-words", text= corner, default_x=round(12 * u), default_y=round(top - 14 * u) if not meta.get("subtitle") else top, font_size=11, justify="left", valign="top"), page="1"))
    if meta.get("composer"):
        root.append(_E("credit", _E("credit-type", "composer"), _words(tag="credit-words", text= meta["composer"], default_x=round((wide - 12) * u), default_y=round(top - 14 * u), font_size=11, justify="right", valign="bottom"), page="1"))
    plist = _E("part-list")
    root.append(plist)
    fam = [tr.get("group") for tr, *_ in parts]
    spans = {}                                            # 同族两件以上用方括号
    for i, g in enumerate(fam):
        if g and (i == 0 or fam[i - 1] != g):
            z = next((j for j in range(i, len(fam)) if fam[j] != g), len(fam))
            if z - i > 1:
                spans[i] = z - 1
    for pi, (tr, table, voices, grand) in enumerate(parts):
        if pi in spans:
            plist.append(_E("part-group", _E("group-symbol", "bracket"), _E("group-barline", "no" if fam[pi] == "合唱" else "yes"), type="start", number=1))
        pid, drums, gm = f"P{pi + 1}", bool(tr.get("drums")), int(tr.get("gm_program") or 0)
        t0 = None if drums else interval(tr["transpose"]) if tr.get("transpose") is not None else _TRANSPOSE.get(gm)
        later = t0 if t0 and not transposed and t0[1] % 12 else None      # 实音总谱里的移调乐器：告诉软件抽分谱时怎样移
        t0 = None if not t0 or t0 == (0, 0) or later else t0
        used = sorted({int(round(midi_of(p))) for evs in voices.values() for e in evs for p in e.pitches}) if drums else [0]
        pos, keys_of = (_positions(tr, used), _unpitched(used)) if drums else (None, {})
        name = tr.get("name") or pid
        sp = _E("score-part", _E("part-name", name), _E("part-abbreviation", tr["abbr"]) if tr.get("abbr") else None, id=pid)
        sp.extend([_E("score-instrument", _E("instrument-name", pos[k][3] if drums else name), None if drums else _E("instrument-sound", _sound(tr, gm)), id=f"{pid}-I{k + 1}") for k in used])
        ch = 10 if drums else (pi % 15) + 1 + (pi % 15 >= 9)
        sp.extend([_E("midi-instrument", _E("midi-channel", ch), _E("midi-program", gm + 1), _E("midi-unpitched", keys_of[k] + 1) if drums else None, id=f"{pid}-I{k + 1}") for k in used])
        plist.append(sp)
        if pi in spans.values():
            plist.append(_E("part-group", type="stop", number=1))
        part = _E("part", id=pid)
        root.append(part)
        own = tr.get("staves") or (("G2", "F4") if grand else ())
        staves = tuple(range(1, len(own) + 1)) or (1,)
        # 移调后的调号：超过七个升降号时换同音异名，音名随之换字母
        fs, trans, cur = [], [], keybar[0][0]
        for bi in range(n):
            cur = keybar[bi][0] if bi in keybar else cur
            f, t = cur, t0
            if t0 and keyat(bars.start[bi])[1] != "none":      # 无调性的不写调号，移调分谱也不写
                f = cur - 7 * t0[1] + 12 * t0[0]
                if abs(f) > 7:
                    d = 1 if f > 7 else -1
                    f, t = f - 12 * d, (t0[0] - d, t0[1])
            fs.append(f)
            trans.append(t)
        sigs, now = [], None
        for bi in range(n):
            now = modal.get(bi, now)
            own_ = {q[0]: q[1] for s in _LET if (q := _written((s, now.get(s, 0), 4), trans[bi]))[1]} if now else None
            sigs.append(_sig(fs[bi]) if own_ is None else {k: v for k, v in own_.items()})
        clefs = {}
        for s in staves:
            evs = [e for (st, _), es in voices.items() if st == s for e in es]
            pick = {"G2": ("G2", "F4"), "F4": ("F4", "G2")} if len(own) > 1 and s < 3 else {}      # 大谱表：一只手长时间待在另一头才换谱号，脚键盘不换
            for bi, c in () if drums else _clefs(tr, evs, bars, t0, pick.get(own[s - 1], own[s - 1:s]) if own else tr.get("concert_clefs") if not transposed else None):
                clefs.setdefault(bi, []).append((s, c))
        slides = {}                                       # 滑音线的终点：下一音 → 线型
        for evs in voices.values():
            for a, b in zip(evs, evs[1:]):
                kind = next((MARKS[m][1] for m, _ in a.marks if m in ("gliss", "slide")), None)
                if kind:
                    slides[id(b)] = kind
        accid = _accidentals(table, bars, sigs, trans) if not drums else {}
        ctx = dict(pid=pid, pos=pos, count=iter(range(1, 1 << 40)), grand=grand and len(staves),  voices=len({v for _, v in voices}), beamed=set())
        above = "above" if tr.get("voice") else "below"
        dirs, open_ = [(b, w, d) for b, w, d in (glob if pi == 0 else ())], {}      # open_：正画着的渐变线（哪一行、哪个声部）→ 编号，同时有两条时不串
        for b, kind, arg, *where in tr.get("dirs") or ():
            low_staff = staves[-1] if kind in ("ped", "pedup", "low") else 1
            line = (*where, None, None)[:2]
            if kind in ("cresc", "dim"):
                open_[line] = next(k for k in range(1, 17) if k not in open_.values())
            no = open_.pop(line, 1) if kind == "stop" else open_.get(line, 1)
            kind = "text" if kind == "low" else kind          # low：写在最下一行谱上的字（管风琴踏板的音栓）
            el, w = {"dyn": lambda: (_E("dynamics", _E(arg)) if arg else None, 5), "cresc": lambda: (_E("wedge", type="crescendo", number=no), 6),
                     "dim": lambda: (_E("wedge", type="diminuendo", number=no), 6), "stop": lambda: (_E("wedge", type="stop", number=no), 1),
                     "ped": lambda: (_E("pedal", type="start", line="yes"), 6), "pedup": lambda: (_E("pedal", type="stop", line="yes"), 1),
                     "text": lambda: (_words(arg, font_style="italic"), 4)}[kind]()
            row, v = line                                     # 力度只管一行、一个声部的：上面的写在谱上方，下面的写在下方
            side = "above" if kind == "text" else "below" if kind in ("ped", "pedup") else above if row is None and v is None else "above" if v in (1, 3) or v is None and grand and row == 1 else "below"
            d = _direction(el, staff=row or low_staff, placement=side)
            if v:
                d.insert(list(d).index(d.find("staff")), _E("voice", v + 4 * ((row or 1) - 1)))
            dirs.append((snap(b), w, d))
        heap = {}                                         # 同一刻、同一侧写着两个声部各自的力度：上下错开，不然叠成一团认不出
        for b, _, d in dirs:
            if d.find("direction-type/dynamics") is not None and d.find("voice") is not None:
                heap.setdefault((b, d.findtext("staff"), d.get("placement")), []).append(d)
        for (*_, side), ds in heap.items():
            for k, d in enumerate(sorted(ds, key=lambda d: int(d.findtext("voice")), reverse=side == "above")):
                if k:
                    d.find("direction-type/dynamics").set("relative-y", str((25 if side == "above" else -25) * k))
        seen = set()
        breaks = {k for k in range(n) if k in double or k in right or k + 1 in left or k + 1 in keybar or k + 1 in bars.meter_at
                  or any(bars.start[k] < b < min(bars.start[k] + bars.length[k] + (bars.length[k + 1] if k + 1 < n else 0), bars.end) for b, *_ in [*dirs, *(chords if pi == lead else ())])}
        def veil(ats, others, spots):
            """一行里不止一个声部时，哪些休止不印：它的音此刻写在别处、别的声部又正响着的。一小节里要么全藏要么全印；三个声部以上挤在一起的逐个看，只留起音前的。拍子里面起音前的必印"""
            rests = [a for a in ats if a.ev is None]
            on = lambda x: any(b.ev and b.s <= x < b.s + b.dur for bs in others for b in bs)
            sung = lambda a: all(on(x) for x in {a.s, *(b.s for bs in others for b in bs if a.s < b.s < a.s + a.dur)})
            starts, beat = {a.s for a in ats if a.ev}, {*bars.lat[bi].beats, bars.lat[bi].bar}
            ok = [any(q[0] <= a.s + b0 - off + F(1, 512) < q[1] and (len(q) < 3 or {a.s, a.s + a.dur} <= beat) for q in spots) and sung(a) and not (a.s + a.dur in starts and a.s + a.dur not in beat) for a in rests]
            for a, x in zip(rests, ok):
                a.hide = x if len(others) > 1 else all(ok)

        empty = lambda k: all(a.ev is None for _, _, ats in table.get(k, ()) for a in ats) and not bars.off[k]
        for bi, (b0, size, off) in enumerate(zip(bars.start, bars.length, bars.off)):
            z = b0 + size
            me = _E("measure", number=bi if bars.pickup else bi + 1, **({"implicit": "yes"} if off else {}))
            part.append(me)
            if bi in left:
                me.append(_E("barline", *_barline(left[bi], "left"), location="left"))
            at = _E("attributes")
            if bi == 0:
                at.append(_E("divisions", div))
            if not drums and (bi in keybar or bi and sigs[bi] != sigs[bi - 1]):
                mode = keybar[bi][1] if bi in keybar else None
                own_ = [(k, sigs[bi][k]) for k in [*(k for k in reversed(_LOF) if sigs[bi].get(k, 0) < 0), *(k for k in _LOF if sigs[bi].get(k, 0) > 0)]]
                at.append(_E("key", _E("fifths", fs[bi]), _E("mode", mode) if mode else None) if sigs[bi] == _sig(fs[bi]) else
                          _E("key", *[q for k, a in own_ for q in (_E("key-step", k), _E("key-alter", f"{a:g}"), _E("key-accidental", _ACCID[a]))]))
            back = bi and loose[bi - 1] and not loose[bi]                      # 散板结束，重新写明拍号
            if bi in bars.meter_at or back or loose[bi] and not loose[bi - 1]:
                m = bars.meter[bi]                       # 写了分组的照印；8/8 按 3+3+2 分，也印出来
                at.append(_E("time", _E("beats", m.text.split("/")[0] if m.num != 8 or "+" in m.text else "3+3+2" if m.den == 8 else m.num), _E("beat-type", m.den), **({"print-object": "no"} if loose[bi] else {})))
            if bi == 0 and grand:
                at.append(_E("staves", len(staves)))
            if bi == 0 and drums:
                at.append(_E("clef", _E("sign", "percussion")))
            for s, c in clefs.get(bi, ()):
                sign, line, octv = _CLEF[c][:3]
                at.append(_E("clef", _E("sign", sign), _E("line", line), _E("clef-octave-change", octv) if octv else None, **({"number": s} if grand else {})))
            if bi == 0 and pos is not None and len(pos) == 1:
                at.append(_E("staff-details", _E("staff-lines", 1)))
            for how, q in (("transpose", t0), ("part-transpose", later)) if bi == 0 else ():
                if q:
                    o = int(q[1] / 12) if q[1] % 12 == 0 else -((-q[1]) // 12) if q[1] < 0 else q[1] // 12
                    el = _E(how, _E("diatonic", q[0] - 7 * o), _E("chromatic", q[1] - 12 * o), _E("octave-change", o) if o else None)
                    at.append(el if q is t0 else _E("for-part", el))
            if transposed and len(parts) == 1 and empty(bi) and not (bi and empty(bi - 1) and bi - 1 not in breaks):
                k = bi
                while k + 1 < n and empty(k + 1) and k not in breaks:
                    k += 1
                if k > bi:
                    at.append(_E("measure-style", _E("multiple-rest", k - bi + 1)))
            if len(at):
                me.append(at)
            cur = F(0)

            def move(to):
                nonlocal cur
                if to != cur:
                    me.append(_E("forward" if to > cur else "backup", _E("duration", int(abs(to - cur) * div))))
                    cur = to
            here = [(b - b0, w, el) for b, w, el in dirs if b0 <= b < z or b == z and (w == 1 or bi == n - 1)]
            here = [q for q in here if not (q[0] == 0 and q[1] == 1 and bi)]             # 小节线上的“止”放在前一小节末尾
            if pi == lead:
                here += [(b - b0, 0, h) for b, c, sh in chords if b0 <= b < z and (h := _harmony(c, f"第 {bi + 1} 小节的和弦", trans[bi], sh)) is not None]
            here.sort(key=lambda q: q[:2])
            main = min((st, v) for st, v, _ in table[bi]) if table.get(bi) else None

            def flush(upto, inclusive=False):
                """把落在当前位置之前（含）的文字、力度、和弦写出来；要倒退就用 backup"""
                nonlocal cur
                while here and (here[0][0] < upto or inclusive and here[0][0] <= upto):
                    p, _, el = here.pop(0)
                    back = cur
                    move(p)
                    me.append(copy.deepcopy(el))
                    if p < back:
                        move(back)
            for st, v, ats in table.get(bi, ()) if not drums else ():
                veil(ats, [q for s2, w, q in table[bi] if s2 == st and w != v], (tr.get("quiet") or {}).get((st, v), ()))
            crowd = [st for st, _, ats in table.get(bi, ()) if any(a.ev for a in ats)]
            ctx["shared"] = {st for st in crowd if crowd.count(st) > 1}
            for staff, v, atoms in table.get(bi, ()):
                beams = _beams(atoms, bars.lat[bi])
                runs = {}
                for a in atoms:
                    for tid, *_ in a.tups:
                        runs.setdefault(tid, []).append(beams.get(id(a)))
                ctx["beamed"] = {tid for tid, bs in runs.items() if all(bs) and all(b[0][1] == "continue" for b in bs[1:-1])
                                 and bs[0][0][1] in ("begin", "continue") and bs[-1][0][1] in ("end", "continue")}
                low = min(q for st, q, _ in table[bi] if st == staff)
                for a in atoms:
                    if a.hide:
                        if v != low and not a.tups:
                            continue
                    move(a.s - off)
                    if (staff, v) == main:
                        flush(a.s - off, True)
                    if a.ev and a.first:
                        me.extend(_before(a.ev, staff, v + 4 * (staff - 1), ctx, trans[bi], above))
                        if pos is not None:                # 不在通行鼓谱位置上的件，第一次出现时注明
                            for k in dict.fromkeys(int(round(midi_of(p))) for p in a.ev.pitches):
                                if pos[k][4] and k not in seen and len(used) > 1:
                                    me.append(_direction(_words(pos[k][3], font_size="8"), placement="above"))
                                seen.add(k)
                    me.extend(_note_xml(a, div, ctx, v, staff, beams.get(id(a)), slides.get(id(a.ev)) if a.ev else None, trans[bi], accid))
                    cur = a.s - off + a.dur
                    if a.ev and a.last:
                        names = [m[0] for m in a.ev.marks]
                        if "wedge-stop" in names:
                            me.append(_direction(_E("wedge", type="stop", number=1), staff=staff, placement=above))
                        if "dash-stop" in names:
                            me.append(_direction(_E("dashes", type="stop", number=1), staff=staff, placement="above"))
                        if "ped-stop" in names:
                            me.append(_direction(_E("pedal", type="stop", line="yes"), staff=staves[-1]))
                if (staff, v) == main:
                    flush(size, True)
            if grand:                                      # 有一行谱整小节没音时也要有休止
                for s in staves:
                    if not any(st == s for st, _, _ in table.get(bi, ())):
                        move(F(0))
                        me.append(_E("note", _E("rest", measure="yes"), _E("duration", int(size * div)), _E("voice", 1 + 4 * (s - 1)), _E("staff", s)))
                        cur = size
            move(size)
            flush(size, True)
            if bi in right or bi == n - 1:
                me.append(_E("barline", *_barline(right.get(bi, []), "right"), location="right"))
            elif bi in double and bi + 1 not in left:
                me.append(_E("barline", _E("bar-style", "light-light"), location="right"))
            elif loose[bi]:
                me.append(_E("barline", _E("bar-style", "dashed"), location="right"))
    ET.indent(root, " ")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
            '"http://www.musicxml.org/dtds/partwise.dtd">\n')
    path.write_text(head + ET.tostring(root, encoding="unicode"), encoding="utf-8")
    return path


def _barline(items, side):
    has = any(e.tag == "repeat" for e in items)
    style = ("heavy-light" if side == "left" else "light-heavy") if has else None if side == "left" or items else "light-heavy"
    return [_E("bar-style", style) if style else None, *items]


def _before(ev, staff, vno, ctx, trans, above):
    """音符之前的记号：力度、渐变、踏板、文字、装饰音"""
    out, grand, pos = [], ctx["grand"], ctx["pos"]
    dyn = [a for n, a in ev.marks if n == "dynamics"] or ([ev.dyn] if ev.dyn else [])
    if dyn:
        out.append(_direction(_E("dynamics", _E(dyn[0])), staff=staff, placement=above))
    for n, arg in ev.marks:
        grp = MARKS[n][0] if n in MARKS else ""
        if n in ("cresc-start", "dim-start"):
            out.append(_direction(_E("wedge", type="crescendo" if n[0] == "c" else "diminuendo", number=1), staff=staff, placement=above))
        elif n == "dash-start":
            out.append(_E("direction", _E("direction-type", _words(arg, font_style="italic")), _E("direction-type", _E("dashes", type="start", number=1)), _E("staff", staff), placement="above"))
        elif n == "ped-start":
            out.append(_direction(_E("pedal", type="start", line="yes"), staff=ctx["grand"] or 1))
        elif grp == "words":
            out.append(_direction(_words(arg if n == "text" else MARKS[n][1], font_style="italic"), staff=staff, placement="above"))
        elif grp == "grace":
            ps = [parse_pitch(x, where=f"装饰音 {n}:{arg}") for x in arg.split(",")]
            for i, p in enumerate(ps):
                g = _E("note", _E("grace", **({"slash": "yes"} if n == "acciaccatura" and len(ps) == 1 else {})))
                _pitch_xml(g, p, pos, trans)
                if pos is not None and midi_of(p) in map(midi_of, ev.pitches):
                    g.append(_E("instrument", id=f"{ctx['pid']}-I{int(midi_of(p)) + 1}"))
                g.extend([_E("voice", vno), _E("type", "eighth" if len(ps) == 1 else "16th")])
                if grand:
                    g.append(_E("staff", staff))
                if len(ps) > 1:
                    g.extend([_E("beam", "begin" if i == 0 else "end" if i == len(ps) - 1 else "continue", number=k) for k in (1, 2)])
                out.append(g)
    return out


# ───────────────────────── 排版 ─────────────────────────
def _run(jobs, *args):
    """MuseScore 启动一次，做完一批转换。jobs: [(来源, [去向…])]。它偶尔会中途退出，再试一次；还不行就是机器的事"""
    exe = musescore()
    if not exe:
        raise ExportError("没找到 MuseScore 4。装上它，或把环境变量 YUE_MUSESCORE 设成它的可执行文件，就能排 PDF")
    jobs = [(Path(a).resolve(), [Path(b).resolve() for b in bs]) for a, bs in jobs]
    for b in (b for _, bs in jobs for b in bs):
        b.parent.mkdir(parents=True, exist_ok=True)
        for old in b.parent.glob(f"{glob.escape(b.stem)}-*.png") if b.suffix == ".png" else [b] * b.exists():
            old.unlink()
    done = lambda b: any(b.parent.glob(f"{glob.escape(b.stem)}-*.png")) if b.suffix == ".png" else b.exists()
    with tempfile.TemporaryDirectory(prefix="yue_") as tmp:
        job = Path(tmp) / "job.json"
        for _ in range(2):
            left = [(a, bs) for a, bs in jobs if not all(map(done, bs))]
            if not left:
                break
            job.write_text(json.dumps([{"in": str(a), "out": [str(b) for b in bs]} for a, bs in left], ensure_ascii=False), "utf-8")
            r = subprocess.run([exe, "-f", *args, "-j", str(job)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180 + 20 * len(left))
    for a, bs in jobs:
        if not all(map(done, bs)):
            raise EnvFault(f"MuseScore 转换 {a.name} 失败（返回码 {r.returncode}）：{(r.stderr or r.stdout)[-600:]}")


def _named(d, xml):
    """和弦名照写下的字印。MuseScore 读 MusicXML 时按种类和变化音自己另起名字：7#9#5 换了次序，C11 加了 no3，写不进种类的字就丢了；这里逐个改回来。
    按小节、按先后对，根音对不上的不动"""
    fifths = lambda h: _LOF.index(h.findtext("root/root-step")) - 1 + 7 * int(float(h.findtext("root/root-alter") or 0))
    want = [q for p in ET.fromstring(xml.encode("utf-8")).findall("part") for m in p.findall("measure") if (q := [(fifths(h), h.find("kind").get("text") or "") for h in m.iter("harmony")])]
    have = [q for st in ET.fromstring(d).findall("Score/Staff") for m in st.findall("Measure") if (q := [int(h.findtext(".//root") or 14) - 14 for h in m.iter("Harmony")])]
    names = []
    for w, r in zip(want, have):                          # 移调谱上根音整体差一个定数
        ok = len(w) == len(r) and len({(a - b) % 12 for (a, t), b in zip(w, r) if t != "N.C."}) <= 1
        names += [t if t != "N.C." else None for _, t in w] if ok else [None] * len(r)
    names = iter(names if len(want) == len(have) else ())

    def put(m):
        t = next(names, None)
        if t is None:
            return m[0]
        t = f"<name>{t.replace('&', '&amp;').replace('<', '&lt;')}</name>"
        return re.sub(r"<name>[^<]*</name>", lambda _: t, m[0], count=1) if "<name>" in m[0] else m[0].replace("<root>", t + "<root>", 1)
    return re.sub(r"<Harmony>.*?</Harmony>", put, d, flags=re.S)


def _rows(d, xml, f):
    """MuseScore 文件里逐行谱逐小节改：f(MusicXML 的这一小节, 分部里第几行, 它写的这一小节) → 改好的"""
    parts = ET.fromstring(xml.encode("utf-8")).findall("part")
    owner = [i for i, q in enumerate(ET.fromstring(d).iter("Part")) for _ in q.findall("Staff")]
    out = []
    for block in re.split(r"(?=<Staff id=)", d[(cut := d.rindex("</Part>")):]):
        if m := re.match(r'<Staff id="(\d+)">', block):
            i = owner[int(m[1]) - 1]
            row, bars = str(int(m[1]) - owner.index(i)), iter(parts[i].findall("measure"))
            block = re.sub(r"<Measure[ >].*?</Measure>", lambda b: b[0] if "<multiMeasureRest>" in b[0] else f(next(bars), row, b[0]), block, flags=re.S)      # 并起来的长休止是它另加的一小节
        out.append(block)
    return d[:cut] + "".join(out)


def _apart(bar, row, b):
    """叠在同一处的两个力度字上下错开：MusicXML 里写了 relative-y，MuseScore 读的时候不理，在它自己的文件里补上"""
    here = sorted((q for q in bar.findall("direction") if q.find("direction-type/dynamics") is not None and (q.findtext("staff") or "1") == row), key=lambda q: int(q.findtext("voice") or 0))
    for j, q in enumerate(here):
        y = q.find("direction-type/dynamics").get("relative-y")
        if y:
            kin = lambda q: (q.find("direction-type/dynamics")[0].tag, q.get("placement"))
            nth, seen = sum(kin(w) == kin(q) for w in here[:j]), iter(range(10 ** 6))
            want = lambda e: f"<subtype>{kin(q)[0]}</subtype>" in e[0] and (kin(q)[1] == "above") == ("<direction>up</direction>" in e[0])
            b = re.sub(r"<Dynamic>.*?</Dynamic>", lambda e: e[0].replace("<eid>", f'<avoidBarLines>0</avoidBarLines><minDistance>{abs(float(y)) / 10 + 2:g}</minDistance><offset x="0" y="{-float(y) / 10:g}"/><eid>', 1) if want(e) and next(seen) == nth else e[0], b, flags=re.S)
    return b


def _aided(bar, row, b):
    """颤音、波音、回音旁的临时记号：MuseScore 读的时候丢掉 accidental-mark，改告诉它邻音隔哪种二度、记号总要写出来，由它来画"""
    chords, todo = [], []
    for n in bar.findall("note"):
        if n.find("pitch") is not None and (n.findtext("staff") or "1") == row:
            chords += [[]] if n.find("chord") is None or not chords else []
            chords[-1].append(n)
    for ns in sorted(chords, key=lambda ns: int(ns[0].findtext("voice") or 1)):
        ps = sorted(((q.findtext("pitch/step"), float(q.findtext("pitch/alter") or 0), int(q.findtext("pitch/octave"))) for q in ns), key=midi_of)
        for o in ns[0].iterfind("notations/ornaments/*"):
            if o.tag in ("trill-mark", "mordent", "inverted-mordent", "turn", "inverted-turn"):
                todo.append("")
            elif o.tag == "accidental-mark" and todo:
                up = o.get("placement") != "below"
                p, k = ps[-1 if up else 0], _dia_of(ps[-1 if up else 0]) + (1 if up else -1)
                s = abs(midi_of((_LET[k % 7], next(a for a, w in _ACCID.items() if w == o.text), k // 7)) - midi_of(p))
                todo[-1] += f"<interval{'Above' if up else 'Below'}>second,{ {0: 'diminished', 1: 'minor', 2: 'major'}.get(s, 'augmented')}</interval{'Above' if up else 'Below'}>"
    todo = iter(todo)
    return re.sub(r"<Ornament>(?=\s*<subtype>ornament(Trill|Mordent|ShortTrill|Turn|TurnInverted)<)", lambda m: m[0] + ((x := next(todo, "")) and "<ornamentShowAccidental>2</ornamentShowAccidental>" + x), b)


_POS = 4320                                               # MuseScore 的 mpos：一英寸 4320 格


def _fit(mscz, mpos):
    """排完看每一组谱落在哪：首页只有标题没有谱、或一组谱比纸还高，就把谱缩到放得下；要缩到三毫米半以下时换成 A3 → 动过没有"""
    boxes = [(int(e.get("page")), float(e.get("y")), float(e.get("sy"))) for e in ET.parse(mpos).getroot().iter("element")]
    with zipfile.ZipFile(mscz) as z:
        files = {n: z.read(n) for n in z.namelist()}
    mss = next(n for n in files if n.endswith(".mss"))
    st = files[mss].decode("utf-8")
    get = lambda k: float(re.search(rf"<{k}>([^<]*)", st)[1])
    sp, high, foot = get("spatium"), get("pageHeight"), get("pageOddBottomMargin")
    late, tall = min((p for p, *_ in boxes), default=0) > 0, max((h for *_, h in boxes), default=0) / _POS
    if not late and all(y + h <= (high - foot) * _POS + 100 for _, y, h in boxes):
        return False
    head = lambda s: (27 + 13.5 * s if late else 12 + 8 * s) / 25.4      # 第一组谱从纸上哪里起：有标题的、没有标题的

    def shrink(high):
        s = sp
        while head(s) + tall * s / sp + 3 * s / 25.4 > high - foot and s > .3:
            s *= .98
        return s
    new = min(shrink(high), sp * .97)
    if new * 4 < 3.5 and high < 14:
        k = 420 / 297
        for name, v in (("pageHeight", high * k), ("pageWidth", get("pageWidth") * k), ("pagePrintableWidth", get("pagePrintableWidth") + get("pageWidth") * (k - 1))):
            st = re.sub(rf"(<{name}>)[^<]*", rf"\g<1>{v:.5f}", st)
        new = min(shrink(high * k), 1.1)
    files[mss] = re.sub(r"(<spatium>)[^<]*", rf"\g<1>{new:.4f}", st).encode("utf-8")
    with zipfile.ZipFile(mscz, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n, d)
    return True


def _dress(mscz, xml):
    """刚读进来的 MuseScore 文件 → 改好版面、连尾和和弦名；返回 {分部序号: 它要画的 [渐变线, 滑音线, 力度字、调号]}，好查有没有认错、漏画"""
    text = Path(xml).read_text("utf-8")
    style = {"lyricsMinDistance": .8}                     # 两个词之间看得见词距
    if len(re.findall(r"<score-part ", text)) > 6:        # 六件以上：整行没音的谱行从第二组起收起来，总谱通例
        style.update(hideEmptyStaves=1, dontHideStavesInFirstSystem=1)
    with zipfile.ZipFile(mscz) as z:
        files = {n: z.read(n) for n in z.namelist()}
    for n, d in files.items():
        if n.endswith(".mss"):
            d = d.decode("utf-8")
            for k, v in style.items():
                d = re.sub(rf"(<{k}>)[^<]*", rf"\g<1>{v}", d) if f"<{k}>" in d else d.replace("<Style>", f"<Style>\n<{k}>{v}</{k}>", 1)
            files[n] = d.encode("utf-8")
        elif n.endswith(".mscx"):
            d = d.decode("utf-8")
            if re.search(r"<beats>\d+\+", text):           # MuseScore 把连尾的末一个音当“自动”，按它自己的 7/8 分组断开
                d = _join_beams(d)
            if "<harmony" in text:
                d = _named(d, text)
            if "relative-y=" in text:
                d = _rows(d, text, _apart)
            if "<accidental-mark" in text:
                d = _rows(d, text, _aided)
            files[n] = d.encode("utf-8")
            root = ET.fromstring(d)
            owner = [i for i, q in enumerate(root.iter("Part")) for _ in q.findall("Staff")]
            count = {}
            for st in root.findall("Score/Staff"):
                i = owner[int(st.get("id")) - 1]
                q = count.setdefault(i, [0, 0, Counter(), []])
                q[0] += len(list(st.iter("HairPin")))
                q[1] += len(list(st.iter("Glissando")))
                q[2] += Counter(k.findtext("subtype") for k in st.iter("Dynamic"))
                if not q[3]:                              # 调号：几升几降；自定的写有几个记号
                    q[3] = [("自定", len(k.findall("CustDef"))) if k.find("custom") is not None and k.find("CustDef") is not None else int(k.findtext("actualKey") or k.findtext("concertKey") or 0) for k in st.iter("KeySig")]
                    if st.find("Measure") is None or next(st.find("Measure").iter("KeySig"), None) is None:      # 开头没有升降号，它不存
                        q[3].insert(0, 0)
    with zipfile.ZipFile(mscz, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n, d)
    return count


def typeset(xmls, *, png=False, dpi=150):
    """几份 MusicXML 一次排成同名 PDF（png=True 排成图）；同时让 MuseScore 把它读到的谱写回来，和原件逐音比：音高、起止、谱号、歌词、力度、奏法、渐变线。
    MusicXML 写得对、排版软件却认错了的（把人声认成打击乐，整条旋律印在一条线上），只有这样看得出来 → [哪里不一样]"""
    from .readback import same
    xmls = [Path(x) for x in xmls]
    with tempfile.TemporaryDirectory(prefix="yue_") as tmp:
        mid = [Path(tmp) / f"{i}.mscz" for i in range(len(xmls))]
        _run([(x, [m]) for x, m in zip(xmls, mid)])
        seen = [_dress(m, x) for x, m in zip(xmls, mid)]
        left = list(zip(xmls, mid))
        for turn in range(5):
            _run([(m, [x.with_suffix(".png" if png else ".pdf"), m.with_suffix(".musicxml"), m.with_suffix(".mpos")]) for x, m in left], *(("-r", str(dpi)) if png else ()))
            left = [(x, m) for x, m in left if _fit(m, m.with_suffix(".mpos"))]      # 放不下的缩过再排
            if not left:
                break
        return [f"{x.stem}：谱行太多，一页放不下一整组" for x, _ in left] + [f"{x.stem}：{w}" for x, m, c in zip(xmls, mid, seen) for w in same(x, m.with_suffix(".musicxml"), c)]


def _join_beams(x):
    """mscx：一组符尾里 begin/mid 之后没写方式的那个音，明写为 mid"""
    out, open_ = [], False
    for part in re.split(r"(?=<Chord>|</voice>)", x):
        if part.startswith("<Chord>") and "<grace" not in part and "<acciaccatura" not in part and "<appoggiatura" not in part:
            m = re.search(r"<BeamMode>(\w+)</BeamMode>", part)
            if open_ and not m:
                part = part.replace("<durationType>", "<BeamMode>mid</BeamMode>\n<durationType>", 1)
            open_ = bool(m) and m[1] in ("begin", "mid")
        elif part.startswith("</voice>"):
            open_ = False
        out.append(part)
    return "".join(out)


def to_pdf(xml, pdf=None):
    """MusicXML/MIDI → PDF，返回路径"""
    pdf = Path(pdf or Path(xml).with_suffix(".pdf"))
    _run([(xml, [pdf])])
    return pdf


def to_png(xml, png=None, dpi=150):
    """MusicXML/MIDI → 每页一张 PNG（名字带 -1 -2…），返回路径表"""
    png = Path(png or Path(xml).with_suffix(".png"))
    _run([(xml, [png])], "-r", str(dpi))
    return sorted(png.parent.glob(f"{glob.escape(png.stem)}-*.png"))


# ───────────────────────── 反向读入 ─────────────────────────
def _quantize(notes, beats, secs):
    """Note 列表 → measured（起止各自吸附到常用节奏格；同起同止并成和弦）"""
    rows = {}
    for n in notes:
        b0, b1 = np.interp([n.t, n.t + n.dur], secs, beats)
        s, e = snap(b0, .02), snap(b1, .02)
        c = curve(n.pitch)
        p = round(float(c[0, 1]), 2) if len(c) == 1 or np.ptp(c[:, 1]) < 1e-6 else _nominal(n)
        rows.setdefault((s, max(e - s, F(1, 16))), []).append((int(p) if p == int(p) else p, n.vel))
    return [(float(s), float(d), [p for p, _ in v], round(float(np.mean([x for _, x in v])), 3), []) for (s, d), v in sorted(rows.items())]


def _tempo_points(steps):
    """[(拍, bpm)] 阶跃 → TempoMap 用的点（突变处写两个点）"""
    out = []
    for b, q in steps:
        if out and out[-1][0] == b:
            out[-1] = (b, q)
        elif not out or abs(out[-1][1] - q) > 1e-6:
            if out:
                out.append((b - _JUMP, out[-1][1]))
            out.append((b, q))
    return out or [(0.0, 120.0)]


def _held(pts):
    """控制器是阶跃的：密集处连成线，久未变化处保持原值到下次改变前"""
    out = pts[:1]
    for a, b in zip(pts, pts[1:]):
        if b[0] - a[0] > .012:
            out.append((b[0] - .005, a[1]))
        out.append(b)
    return np.array(out)


def from_midi(path):
    """标准 MIDI → (tracks, meta)。notes 保留原始时间与弯音/CC11/CC74；measured 已吸附到节奏格。"""
    mid = mido.MidiFile(str(path), charset="utf-8")
    ppq = mid.ticks_per_beat
    absolute = [list(zip(np.cumsum([m.time for m in tk]).tolist(), tk)) for tk in mid.tracks]
    steps, meta = [], {"meters": [], "keys": [], "sections": [], "chords": []}
    for tk in absolute:
        for t, m in tk:
            b = t / ppq
            if m.type == "set_tempo":
                steps.append((b, 60e6 / m.tempo))
            elif m.type == "time_signature":
                meta["meters"].append((b, f"{m.numerator}/{m.denominator}"))
            elif m.type == "key_signature":
                meta["keys"].append((b, m.key))
            elif m.type == "marker":
                meta["sections"].append((b, m.text))
            elif m.type == "cue_marker":
                meta["chords"].append((b, m.text))
    if not steps or steps[0][0] > 0:
        steps.insert(0, (0.0, 120.0))
    meta["tempo"] = _tempo_points(sorted(steps, key=lambda s: s[0]))
    beats, secs = time_map(meta)
    sec = lambda t: float(np.interp(t / ppq, beats, secs))
    tracks = []
    for ti, tk in enumerate(absolute):
        name = next((m.name for _, m in tk if m.type == "track_name"), "") or f"轨 {ti + 1}"
        if ti == 0 and mid.type == 1 and not any(m.type == "note_on" for _, m in tk):
            meta["title"] = name
        chans = sorted({m.channel for _, m in tk if m.type == "note_on"})
        zone = any(a.type == b.type == "control_change" and (a.control, a.value, b.control, b.value) == (100, 6, 6, 15) for (_, a), (_, b) in zip(tk, tk[1:]))
        groups = [chans] if zone else [[c] for c in chans] if mid.type == 0 else [g for g in ([c for c in chans if c != 9], [c for c in chans if c == 9]) if g]
        for g in filter(None, groups):
            st = {c: dict(rng=2.0, rpn=(127, 127), bend=0.0, v11=127, v74=64, on={}, tune=[0.0, 0.0, 0]) for c in g}
            notes, prog, lyr = [], 0, []
            for t, m in tk:
                if m.type == "lyrics":
                    lyr.append((t / ppq, m.text))
                if m.is_meta or m.type == "sysex" or getattr(m, "channel", None) not in st:
                    continue
                s = st[m.channel]
                if m.type == "program_change":
                    prog = m.program
                elif m.type == "control_change":
                    if m.control in (100, 101):
                        s["rpn"] = (m.value, s["rpn"][1]) if m.control == 101 else (s["rpn"][0], m.value)
                    elif m.control == 6 and s["rpn"] == (0, 0):
                        s["rng"] = float(m.value)
                    elif s["rpn"] == (0, 2) and m.control == 6:
                        s["tune"][0] = m.value - 64
                    elif s["rpn"] == (0, 1) and m.control in (6, 38):
                        s["tune"][2] = (m.value << 7 | s["tune"][2] & 127) if m.control == 6 else s["tune"][2] & ~127 | m.value
                        s["tune"][1] = s["tune"][2] / 8192 - 1
                        if s["tune"][0] or s["tune"][1]:
                            meta["a4"] = round(440 * 2 ** (sum(s["tune"][:2]) / 12), 2)
                    elif m.control in (11, 74):
                        s[f"v{m.control}"] = m.value
                        for lst in s["on"].values():
                            for n in lst:
                                n[f"c{m.control}"].append((t, m.value))
                elif m.type == "pitchwheel":
                    s["bend"] = m.pitch / 8192 * s["rng"]
                    for lst in s["on"].values():
                        for n in lst:
                            n["bend"].append((t, s["bend"]))
                elif m.type == "note_on" and m.velocity:
                    s["on"].setdefault(m.note, []).append(dict(t=t, vel=m.velocity, bend=[(t, s["bend"])], c11=[(t, s["v11"])], c74=[(t, s["v74"])]))
                elif m.type in ("note_off", "note_on") and s["on"].get(m.note):
                    n = s["on"][m.note].pop(0)
                    t0 = sec(n["t"])
                    cv = lambda pts, f: _held([(sec(q) - t0, f(v)) for q, v in pts])
                    notes.append(Note(t0, sec(t) - t0, cv(n["bend"], lambda v: round(m.note + v, 4)), max(0, n["vel"] - 1) / 126,
                                      cv(n["c11"], lambda v: 40 * np.log10(max(v, 1) / 127)) if len(n["c11"]) > 1 or n["c11"][0][1] != 127 else None,
                                      cv(n["c74"], lambda v: (v - 64) / 63) if len(n["c74"]) > 1 or n["c74"][0][1] != 64 else None))
            notes.sort(key=lambda n: n.t)
            tr = dict(name=name if len(groups) == 1 else f"{name} {g[0] + 1}", gm_program=prog, drums=g == [9], notes=notes, measured=_quantize(notes, beats, secs))
            if lyr:
                at = {round(e[0], 3): i for i, e in reversed(list(enumerate(tr["measured"])))}
                tr["lyrics"] = [None] * len(tr["measured"])
                for b, x in lyr:
                    i = at.get(round(float(snap(b, .02)), 3))
                    if i is not None:
                        tr["lyrics"][i] = x
            if notes:
                tracks.append(tr)
    return tracks, {k: v for k, v in meta.items() if v}


def _num(e, tag, default=0.0):
    x = e.find(tag)
    return float(x.text) if x is not None and x.text else default


def from_musicxml(path):
    """MusicXML（.musicxml .xml .mxl）→ (tracks, meta)。连线合并成一个音，移调乐器还原为实际音高。"""
    path = Path(path)
    if path.suffix.lower() == ".mxl":
        with zipfile.ZipFile(path) as z:
            box = ET.fromstring(z.read("META-INF/container.xml"))
            root = ET.fromstring(z.read(next(e.get("full-path") for e in box.iter() if e.tag.endswith("rootfile"))))
    else:
        root = ET.parse(path).getroot()
    if root.tag != "score-partwise":
        raise ExportError(f"{path.name} 的根元素是 <{root.tag}>，只支持 score-partwise；请先用 MuseScore 另存为 MusicXML")
    parts = root.findall("part")
    info = {sp.get("id"): sp for sp in root.iter("score-part")}

    def walk(part):
        """逐小节给出 (小节号, 小节元素, [(元素, 小节内拍位)], 小节长)"""
        div = F(1)
        for i, me in enumerate(part.findall("measure")):
            cur = top = prev = F(0)
            items = []
            for el in me:
                if el.tag == "attributes" and el.find("divisions") is not None:
                    div = F(el.find("divisions").text)
                d = F(el.find("duration").text) / div if el.find("duration") is not None else F(0)
                if el.tag == "backup":
                    cur -= d
                elif el.tag == "forward":
                    cur += d
                elif el.tag == "note" and el.find("chord") is not None:
                    items.append((el, prev, d))
                else:
                    items.append((el, cur, d))
                    if el.tag == "note" and el.find("grace") is None:
                        prev = cur
                        cur += d
                top = max(top, cur)
            yield i, me, items, top

    walked = [list(walk(p)) for p in parts]
    lens = [max((w[i][3] for w in walked if i < len(w)), default=F(0)) for i in range(max(map(len, walked)))]
    starts = [sum(lens[:i], F(0)) for i in range(len(lens) + 1)]
    meta = dict(meters=[], keys=[], sections=[], chords=[], repeats=[], endings=[])
    title = root.findtext("work/work-title") or root.findtext("movement-title")
    composer = next((c.text for c in root.iter("creator") if c.get("type") == "composer"), None)
    steps, tracks, rep, ending = [], [], F(0), F(0)
    back = {(g, tag): n for n, (g, tag, _) in MARKS.items() if tag}
    rate = {"whole": 4, "half": 2, "quarter": 1, "eighth": .5, "16th": .25}
    for pi, part in enumerate(parts):
        sp = info[part.get("id")]
        unp = {mi.get("id"): int(_num(mi, "midi-unpitched")) - 1 for mi in sp.iter("midi-instrument") if mi.find("midi-unpitched") is not None}
        drums = part.find(".//unpitched") is not None
        rows, ties, tr_, vel, grace, pend, last = [], {}, (0, 0), .63, {}, [], None
        for i, me, items, _ in walked[pi]:
            for el, pos, d in items:
                b = float(starts[i] + pos)
                if el.tag == "attributes":
                    for t in el.findall("transpose"):
                        o = int(_num(t, "octave-change"))
                        tr_ = (int(_num(t, "diatonic")) + 7 * o, int(_num(t, "chromatic")) + 12 * o)
                    if pi == 0 or (not meta["keys"] and not drums):
                        for t in el.findall("time")[:1]:
                            if pi == 0 and t.find("beats") is not None:
                                meta["meters"].append((b, f"{t.findtext('beats')}/{t.findtext('beat-type')}"))
                        for k in el.findall("key")[:1]:
                            f = int(_num(k, "fifths")) + 7 * tr_[1] - 12 * tr_[0]
                            meta["keys"].append((b, key_name(f, k.findtext("mode") or "major")))
                elif el.tag == "harmony":
                    r, k, bs = el.find("root"), el.find("kind"), el.find("bass")
                    if r is None:
                        continue
                    if k.text == "none":
                        meta["chords"].append((b, "N.C."))
                        continue
                    acc = lambda n, t: n.findtext(t + "-step") + {1: "#", -1: "b", 2: "##", -2: "bb"}.get(int(_num(n, t + "-alter")), "")
                    text = k.get("text")
                    if text is None:
                        text = next((q for q, (kk, x) in _CHORDS.items() if kk == k.text and not x), "")
                        text += "".join(("add" if not _num(g, "degree-alter") else "") + {1: "#", -1: "b"}.get(int(_num(g, "degree-alter")), "") + g.findtext("degree-value") for g in el.findall("degree"))
                    meta["chords"].append((b, acc(r, "root") + text + ("/" + acc(bs, "bass") if bs is not None else "")))
                elif el.tag == "barline":
                    for r in el.findall("repeat"):
                        if pi == 0 and r.get("direction") == "forward":
                            rep = starts[i]
                        elif pi == 0:
                            meta["repeats"].append((float(rep), float(starts[i + 1]), int(r.get("times") or 2)))
                    for r in el.findall("ending"):
                        if pi == 0 and r.get("type") == "start":
                            ending = starts[i]
                        elif pi == 0:
                            meta["endings"].append((float(ending), float(starts[i + 1]), r.get("number")))
                if el.tag in ("direction", "sound"):
                    snd = el if el.tag == "sound" else el.find("sound")
                    met = el.find("direction-type/metronome")
                    if snd is not None and snd.get("tempo"):
                        steps.append((b, float(snd.get("tempo"))))
                    elif met is not None and met.find("per-minute") is not None:
                        x = re.search(r"[\d.]+", met.findtext("per-minute") or "")
                        if x:
                            steps.append((b, float(x[0]) * rate.get(met.findtext("beat-unit"), 1) * (1.5 if met.find("beat-unit-dot") is not None else 1)))
                    for ty in el.findall("direction-type"):
                        for x in ty:
                            if x.tag == "rehearsal":
                                meta["sections"].append((b, x.text))
                            elif x.tag == "dynamics" and len(x):
                                nm = x[0].tag
                                if nm in DYNAMICS:
                                    vel = DYNAMICS[nm]
                                    pend.append(nm)
                            elif x.tag == "wedge" and x.get("type") in ("crescendo", "diminuendo"):
                                pend.append("cresc-start" if x.get("type")[0] == "c" else "dim-start")
                            elif x.tag == "pedal" and x.get("type") == "start":
                                pend.append("ped-start")
                            elif x.tag in ("wedge", "pedal") and x.get("type") == "stop" and last:
                                last[4].append("wedge-stop" if x.tag == "wedge" else "ped-stop")
                            elif x.tag == "words" and (x.text or "").strip() and x.text not in ("rit.", "accel.") and x.get("font-size") != "8" and x.get("font-weight") != "bold":
                                w = x.text.strip()
                                pend.append(back.get(("words", w)) or f"text:{w}")
                if el.tag != "note" or el.find("rest") is not None or el.find("cue") is not None:
                    continue
                v = el.findtext("voice") or "1"
                if drums:
                    ins = el.find("instrument")
                    k = unp.get(ins.get("id")) if ins is not None else None
                    if k is None:
                        at = (el.findtext("unpitched/display-step"), int(_num(el, "unpitched/display-octave")))
                        k = next((q for q, w in _DRUMS.items() if w[:2] == at), 38)
                    p = k
                else:
                    pt = el.find("pitch")
                    p = pitch_name(*_shift((pt.findtext("step"), _num(pt, "alter"), int(pt.findtext("octave"))), *tr_))
                if el.find("grace") is not None:
                    grace.setdefault(v, (["appoggiatura", "acciaccatura"][el.find("grace").get("slash") == "yes"], []))[1].append(str(p))
                    continue
                tie = {t.get("type") for t in el.findall("tie")}
                marks = _read_marks(el, back)
                if "stop" in tie and (v, p) in ties:
                    row = ties.pop((v, p))
                    row[1] += d
                    row[4] += [m for m in marks if m not in row[4]]
                else:
                    if v in grace:
                        g = grace.pop(v)
                        marks.append(f"{g[0]}:{','.join(g[1])}")
                    ly = el.find("lyric")
                    tx = None
                    if ly is not None and ly.find("text") is not None:
                        tx = (ly.findtext("text") or "") + ("-" if ly.findtext("syllabic") in ("begin", "middle") else "")
                    nv = float(el.get("dynamics")) * 90 / 12700 if el.get("dynamics") else vel
                    row = [starts[i] + pos, d, p, nv, pend + marks, v, tx]
                    pend = []
                    rows.append(row)
                last = row
                if "start" in tie:
                    ties[v, p] = row
        chords = {}
        for r in sorted(rows, key=lambda r: r[0]):
            g = chords.setdefault((r[0], r[1], r[5]), [r[0], r[1], [], r[3], [], r[6]])
            g[2].append(r[2])
            g[4] += [m for m in r[4] if m not in g[4]]
            g[5] = g[5] or r[6]
        me_ = [(float(s), float(d), ps, round(min(v, 1), 3), mk) for s, d, ps, v, mk, _ in chords.values()]
        prog = next((int(_num(mi, "midi-program", 1)) - 1 for mi in sp.iter("midi-instrument")), 0)
        tr = dict(name=sp.findtext("part-name") or part.get("id"), gm_program=prog, drums=drums, notes=[], measured=me_)
        if any(g[5] for g in chords.values()):
            tr["lyrics"] = [g[5] for g in chords.values()]
        if me_:
            tracks.append(tr)
    if meta["meters"]:
        full = F(_meter(meta["meters"][0][1]).bar)
        if lens and lens[0] < full and len(lens) > 1:
            meta["pickup"] = float(lens[0])
    meta["tempo"] = _tempo_points(sorted(steps, key=lambda s: s[0])) if steps else None
    meta.update(title=title, composer=composer)
    return tracks, {k: v for k, v in meta.items() if v}


def _read_marks(el, back):
    out = []
    head = el.find("notehead")
    if head is not None:
        out += ["ghost"] * (head.get("parentheses") == "yes") + ["dead"] * (head.text == "x" and el.find("unpitched") is None)
    for no in el.findall("notations"):
        for x in no:
            if x.tag in ("articulations", "ornaments", "technical"):
                for y in x:
                    n = back.get((x.tag, y.tag))
                    if n:
                        out.append(f"tremolo:{y.text}" if n == "tremolo" and y.text else n)
            elif x.tag == "slur" and x.get("type") in ("start", "stop"):
                out.append("slur-" + x.get("type"))
            elif x.tag in ("glissando", "slide") and x.get("type") == "start":
                out.append("gliss" if x.tag == "glissando" else "slide")
            elif x.tag in ("fermata", "arpeggiate"):
                out.append("fermata" if x.tag == "fermata" else "arpeggio")
    return out



# ───────────────────────── 一首曲子 → 文件：编排在 engrave.py ─────────────────────────
def __getattr__(name):
    if name in ("export_song", "song_tracks", "score_parts", "_pickup"):
        from . import engrave
        return getattr(engrave, name)
    raise AttributeError(name)


def _doc():
    print("| 记号 | 作用 |\n|---|---|")
    for k, (_, _, doc) in MARKS.items():
        print(f"| `{k}` | {doc} |")
    print("\n简写：" + "，".join(f"`{a}` = {b}" for a, b in MARK_ALIASES.items()))
    print("\n力度（可作力度值，也可作记号）：" + " ".join(f"{k}={v}" for k, v in DYNAMICS.items()))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    _doc() if "--doc" in sys.argv else print(__doc__)
