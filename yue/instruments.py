"""乐器：全系统唯一的乐器表。音源、演奏、规则、导出、文档都只读这里。

    from yue.instruments import instr, voice
    instr("erhu").lo          → 62（D4，内弦空弦）      中文、英文、别名都认；认不出就报最近似的名字
    instr("G调梆笛").tube      → 74                     笛、箫、唢呐可以带调名
    voice("女高")              → 独唱女高音的音域与换声区

音高一律是实际发声的 MIDI 号。real=False 表示音源里没有这件乐器的采样，用别的代替，验收单会照实写出。
命令行：python -m yue.instruments [--test]
"""
import difflib
import re
import sys
from dataclasses import dataclass, replace
from functools import lru_cache

from .grid import YueError


class InstrError(YueError, ValueError):
    """乐器名认不出或有歧义"""


_PC = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)


def _m(s):
    """音名 → MIDI 号"""
    a = re.fullmatch(r"([A-G])([b#]?)(-?\d)", s)
    return _PC[a[1]] + {'': 0, 'b': -1, '#': 1}[a[2]] + 12 * (int(a[3]) + 1)


def pname(m):
    m = int(round(m)); return ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'][m % 12] + str(m // 12 - 1)


def pedalboard(name, family, role):
    """管风琴的脚键盘：角色写 bass 的，或轨名里说了是踏板的。发声、记谱、规则都用这一个判断"""
    return family == 'organ' and (role == 'bass' or bool(re.search(r'踏|脚|ped', str(name), re.I)))


@dataclass(frozen=True)
class Instr:
    name: str
    zh: str
    aliases: tuple
    family: str                  # 演奏族，取值见 FAMILY
    lo: int                      # 最低音：弦乐器是最低空弦，管乐器是全部音孔闭合的音
    hi: int
    best_lo: int                 # 最好听、最稳的音区
    best_hi: int
    gm: int                      # 音源的程序号
    bank: int = 0
    real: bool = True            # 音源里是不是真有这件乐器
    poly: int = 1                # 一个人同时最多几个音；0 = 不限
    section: bool = False        # 一群人（弦乐群、合唱团）：可以分部，换气换弓可以错开
    sustain: bool = True         # 发声后能不能维持并改变音量（击弦、拨弦、敲击的都不能）
    touch: bool = True           # 用力大小影响音量（管风琴、羽管键琴、风笛不影响）
    vibrato: int = 0             # 揉弦或颤音：0 做不到  1 做得到但传统上不默认  2 长音惯常带
    bend: float = 0              # 推、按、压唇能把一个音弯多少半音；0 = 音高固定
    slide: float = 0             # 能连续滑多少半音；0 = 做不到（写滑音时改成逐音跑过去）
    breath: float = 0            # 中等力度下一口气或一弓多少秒；0 = 不需要换
    strings: tuple = ()          # 空弦（低到高）
    tube: "int|None" = None      # 管乐器全闭的筒音（分调的笛、箫、唢呐）
    transpose: tuple = (0, 0)    # 记谱：实音 = 写谱音 + 这么多（自然音级数, 半音数）
    min_vel: tuple = ()          # ((低, 高, 力度), …) 这个音区吹奏不可能比它更弱
    max_vel: tuple = ()          # ((低, 高, 力度), …) 这个音区再用力也只有这么响
    passaggio: tuple = ()        # 人声换声点（第一、第二）
    marks: tuple = ()            # 只有它（和少数同类）才用的演奏法
    ring: float = 0              # 弦从来不按住：每拨一下自己响这么多秒，不管谱上写多长（坦布拉）
    approx: bool = False         # 音域因型号、定弦、调高而异，越界要先看是哪一种
    note: str = ""
    arts: tuple = ()             # 用录音包时：哪些演奏法有专门的录音（pack.dressed 填）
    recorded: bool = False       # 声音来自录音包
    said: str = ""               # 用录音包时的替身说明；是真的这件乐器为空
    flaw: str = ""               # 录音包的短处
    vib: tuple = ()              # 录音包：这件乐器的真人怎么揉，(每秒几次, 音高单侧几音分, 响度单侧几 dB, 高分音比低分音多几 dB)

    @property
    def mono(self): return self.poly == 1
    @property
    def range(self): return self.lo, self.hi
    @property
    def best(self): return self.best_lo, self.best_hi
    @property
    def shape(self):
        """能不能在一个音的中间改变音量"""
        return self.sustain and self.touch
    @property
    def bowed(self): return self.family == 'bowed'

    def limit(self, vel=.62, midi=None):
        """这个力度、这个音区，一口气（一弓）的上限秒数；0 = 不限"""
        if not self.breath or self.section: return 0.0
        if self.bowed:
            k = next(f for v, f in ((.32, 12 / 7), (.45, 9 / 7), (.69, 1), (.81, 5 / 7), (9, 4 / 7)) if vel < v)
        else:
            k = 1.25 if vel < .45 else 1 if vel < .69 else .65
            if midi is not None and midi < self.lo + 7: k *= .7
        return self.breath * k

    def soft_limit(self, midi): return max((v for a, b, v in self.min_vel if a - .5 <= midi <= b + .5), default=0.0)
    def loud_limit(self, midi): return min((v for a, b, v in self.max_vel if a - .5 <= midi <= b + .5), default=1.0)

    @property
    def standin(self):
        """音源不是真采样时的一句话；真采样为空"""
        if self.recorded: return self.said
        return "" if self.real else f"没有{self.zh}的采样，用{BY_GM[self.gm].zh}（{BY_GM[self.gm].name}）代替，音色不是真的{self.zh}"

    @property
    def weak(self):
        """这份采样量得出的短处和替代办法；没有明显短处为空"""
        if self.recorded: return f"{self.zh}的采样：{self.flaw}" if self.flaw else ""
        w = WEAK.get(self.gm) if not self.bank and self.gm >= 0 else None
        return f"{BY_GM[self.gm].zh}的采样：{w[0]}。替代：{w[1]}" if w else ""

    def __str__(self): return f"{self.zh}（{self.name}，{pname(self.lo)}–{pname(self.hi)}）"


# 各族的默认：同一族里绝大多数乐器都这样，例外写在各自那一行
FAMILY = {
    'keys': dict(poly=10, sustain=False), 'harpsichord': dict(poly=10, sustain=False, touch=False), 'organ': dict(poly=10, touch=False),
    'bellows': dict(poly=10), 'bowed': dict(poly=4, vibrato=2, bend=24, slide=24, breath=7), 'winds': dict(vibrato=2, bend=1, slide=2, breath=12),
    'brass': dict(vibrato=1, bend=1, slide=2, breath=12), 'plucked': dict(poly=6, sustain=False, vibrato=1, bend=2, slide=12),
    'bass': dict(poly=2, sustain=False, vibrato=1, bend=2, slide=12), 'mallet': dict(poly=4, sustain=False), 'timpani': dict(poly=2, sustain=False, slide=7),
    'drums': dict(poly=0, sustain=False), 'synth': dict(poly=0, vibrato=1, bend=24, slide=24), 'voice': dict(vibrato=2, bend=5, slide=12, breath=12),
    'choir': dict(poly=0, section=True, vibrato=1, bend=1, slide=2, breath=12)}
INSTR: dict = {}
_ALIAS: dict = {}
BY_GM: dict = {}
_norm = lambda s: re.sub(r"[\W_]+", "_", str(s).lower().replace('♭', 'b').replace('♯', '#').replace('#', 'sharp')).strip("_")


def _add(gm, name, zh, alias, family, rng, best, **k):
    v = [_m(x) for x in (rng + ' ' + best).split()]
    for a in ('strings',):
        if isinstance(k.get(a), str): k[a] = tuple(_m(x) for x in k[a].split())
    if isinstance(k.get('tube'), str): k['tube'] = _m(k['tube'])
    al = tuple(alias.split()); x = Instr(name, zh.split()[0], al, family, *v, gm, **{**FAMILY[family], **k})
    INSTR[name] = x
    for a in (name, *zh.split(), *al):
        if _ALIAS.setdefault(_norm(a), name) != name: raise RuntimeError(f"乐器别名重复：{a}（{_ALIAS[_norm(a)]}、{name}）")
    return x


def _gm(gm, *a, **k): BY_GM[gm] = _add(gm, *a, **k)
def _alt(like, name, zh, alias, family, rng, best, **k):
    """音源里没有真采样、用 like 代替的乐器"""
    return _add(BY_GM[like].gm, name, zh, alias, family, rng, best, real=False, **k)


_OCT_UP, _OCT_DN, _OCT2_UP = (7, 12), (-7, -12), (14, 24)
_GTR, _BASS, _E = "E2 A2 D3 G3 B3 E4", "E1 A1 D2 G2", dict(vibrato=2, bend=4)

# ───────────────────────── GM 128 件 ─────────────────────────
_gm(0, "acoustic_grand_piano", "钢琴 三角钢琴 大钢琴", "piano grand_piano", 'keys', "A0 C8", "C2 E6")
_gm(1, "bright_piano", "明亮钢琴", "", 'keys', "A0 C8", "E2 F#6")
_gm(2, "electric_grand_piano", "电三角钢琴", "cp80", 'keys', "A0 C8", "C2 C6")
_gm(3, "honky_tonk_piano", "酒吧钢琴", "honky_tonk", 'keys', "A0 C8", "C3 C6")
_gm(4, "electric_piano", "电钢琴", "epiano rhodes ep 罗兹", 'keys', "E1 G7", "E2 C6")
_gm(5, "fm_electric_piano", "FM电钢琴", "dx7 fm_piano", 'keys', "E1 G7", "E2 E6")
_gm(6, "harpsichord", "羽管键琴 大键琴 拨弦古钢琴", "cembalo", 'harpsichord', "F1 F6", "F2 C6")
_gm(7, "clavinet", "电击弦古钢琴", "clavi clav", 'keys', "E1 E6", "C2 E5")
_gm(8, "celesta", "钢片琴", "", 'mallet', "C4 C8", "F4 E7", poly=10, transpose=_OCT_UP, note="键盘乐器，十指可弹")
_gm(9, "glockenspiel", "钟琴", "glock", 'mallet', "G5 C8", "G5 G7", transpose=_OCT2_UP, note="写谱低两个八度")
_gm(10, "music_box", "八音盒", "", 'mallet', "C4 G7", "G4 C7", poly=0)
_gm(11, "vibraphone", "颤音琴", "vibes", 'mallet', "F3 F6", "G3 C6", note="马达颤动是音量起伏，写 tremolo 才转，不写就是停着马达的干净音")
_gm(12, "marimba", "马林巴", "", 'mallet', "C2 C7", "A2 C6")
_gm(13, "xylophone", "木琴", "", 'mallet', "F4 C8", "G4 D7", transpose=_OCT_UP)
_gm(14, "tubular_bells", "管钟", "chimes bells", 'mallet', "C4 F5", "C4 F5", poly=2)
_gm(15, "dulcimer", "锤击扬琴", "hammered_dulcimer", 'mallet', "C3 E6", "G3 C6", poly=2)
_gm(16, "drawbar_organ", "拉杆风琴 哈蒙德风琴", "hammond organ 电风琴", 'organ', "C2 C7", "E2 C6")
_gm(17, "percussive_organ", "打击风琴", "", 'organ', "C2 C7", "E2 C6")
_gm(18, "rock_organ", "摇滚风琴", "", 'organ', "C2 C7", "E2 C6")
_gm(19, "church_organ", "管风琴", "pipe_organ", 'organ', "C1 C8", "C2 G6", note="手键盘 C2–G5（8 尺）；更低更高靠 16、4、2 尺音栓。脚键盘 C2–F4")
_gm(20, "reed_organ", "簧风琴", "harmonium 脚踏风琴", 'bellows', "F1 F6", "C3 C6")
_gm(21, "accordion", "手风琴", "", 'bellows', "F2 A6", "F3 C6")
_gm(22, "harmonica", "口琴", "blues_harp", 'bellows', "C4 C7", "D4 E6", poly=4, vibrato=1, bend=3, slide=2, note="吹吸交替，不必专门换气")
_gm(23, "bandoneon", "班多钮", "tango_accordion 班多纽手风琴 班多尼翁", 'bellows', "C2 A6", "C3 C6")
_gm(24, "nylon_guitar", "古典吉他 尼龙弦吉他 吉他", "guitar classical_guitar", 'plucked', "E2 C6", "G2 E5", strings=_GTR, vibrato=2, bend=1, transpose=_OCT_DN)
_gm(25, "steel_guitar", "民谣吉他 钢弦吉他 木吉他", "acoustic_guitar", 'plucked', "E2 D6", "G2 G5", strings=_GTR, transpose=_OCT_DN)
_gm(26, "jazz_guitar", "爵士吉他", "", 'plucked', "E2 D6", "A2 E5", strings=_GTR, transpose=_OCT_DN)
_gm(27, "clean_guitar", "清音电吉他 电吉他", "electric_guitar", 'plucked', "E2 E6", "G2 G5", strings=_GTR, transpose=_OCT_DN, **_E)
_gm(28, "muted_guitar", "闷音吉他", "palm_mute palm_mute_guitar", 'plucked', "E2 A5", "E2 G4", strings=_GTR, transpose=_OCT_DN, bend=4)
_gm(29, "overdriven_guitar", "过载吉他", "overdrive_guitar", 'plucked', "E2 E6", "E2 G5", strings=_GTR, transpose=_OCT_DN, **_E)
_gm(30, "distortion_guitar", "失真吉他", "distorted_guitar", 'plucked', "E2 E6", "E2 G5", strings=_GTR, transpose=_OCT_DN, **_E)
_gm(31, "guitar_harmonics", "吉他泛音", "gtr_harmonics", 'plucked', "E3 C7", "C4 E6", transpose=_OCT_DN, bend=0, slide=0, vibrato=0)
_gm(32, "acoustic_bass", "原声贝斯 爵士低音提琴", "upright_bass jazz_bass", 'bass', "E1 G4", "E1 E3", strings=_BASS, transpose=_OCT_DN, vibrato=2, slide=24)
_gm(33, "fingered_bass", "电贝斯 贝斯 指弹贝斯", "bass electric_bass bass_guitar finger_bass", 'bass', "E1 G4", "E1 E3", strings=_BASS, transpose=_OCT_DN)
_gm(34, "picked_bass", "拨片贝斯", "pick_bass", 'bass', "E1 G4", "E1 E3", strings=_BASS, transpose=_OCT_DN)
_gm(35, "fretless_bass", "无品贝斯", "fretless", 'bass', "E1 G4", "E1 A3", strings=_BASS, transpose=_OCT_DN, vibrato=2, slide=24)
_gm(36, "slap_bass_1", "拍弦贝斯", "slap_bass", 'bass', "E1 G4", "E1 E3", strings=_BASS, transpose=_OCT_DN)
_gm(37, "slap_bass_2", "勾弦贝斯", "pop_bass", 'bass', "E1 G4", "E1 E3", strings=_BASS, transpose=_OCT_DN)
_SB = dict(poly=0, sustain=True, bend=24, slide=24)
_gm(38, "synth_bass_1", "合成贝斯", "synth_bass", 'bass', "C1 G4", "E1 E3", **_SB)
_gm(39, "synth_bass_2", "合成贝斯二", "", 'bass', "C1 G4", "E1 E3", **_SB)
_gm(40, "violin", "小提琴", "vln", 'bowed', "G3 A7", "G3 E6", strings="G3 D4 A4 E5")
_gm(41, "viola", "中提琴", "vla", 'bowed', "C3 E6", "C3 E5", strings="C3 G3 D4 A4")
_gm(42, "cello", "大提琴", "violoncello vc", 'bowed', "C2 C6", "C2 A4", strings="C2 G2 D3 A3")
_gm(43, "contrabass", "低音提琴 倍大提琴", "double_bass string_bass", 'bowed', "E1 G4", "E1 D3", strings=_BASS, transpose=_OCT_DN, poly=2, breath=5.25, note="带 C 延长器的可到 C1")
_SEC = dict(poly=0, section=True)
_gm(44, "tremolo_strings", "震音弦乐", "tremolo", 'bowed', "E1 C7", "G2 D6", **_SEC)
_gm(45, "pizzicato_strings", "拨奏弦乐", "pizzicato pizz pizz_strings", 'plucked', "E1 C7", "G2 C6", **_SEC, slide=2, bend=0)
_gm(46, "harp", "竖琴", "", 'plucked', "B0 Ab7", "C2 E6", poly=8, vibrato=0, bend=0, slide=0, note="最低弦 Cb1；七个踏板各管一个音名")
_gm(47, "timpani", "定音鼓", "", 'timpani', "D2 C4", "E2 G3", approx=True, note="常备四面鼓到 A3，C4 要加 20 寸小鼓")
_gm(48, "string_ensemble", "弦乐群 弦乐", "strings string_section ensemble", 'bowed', "E1 E7", "E2 E6", **_SEC)
_gm(49, "slow_strings", "慢起弦乐", "strings_slow", 'bowed', "E1 E7", "E2 D6", **_SEC)
_gm(50, "synth_strings_1", "合成弦乐", "synth_strings", 'synth', "E1 E7", "E2 E6")
_gm(51, "synth_strings_2", "合成弦乐二", "", 'synth', "E1 E7", "E2 D6")
_gm(52, "choir_aahs", "合唱啊 合唱团 合唱", "choir aahs", 'choir', "E2 C6", "C3 G5", note="四个声部的总音域；单个声部用 sf(\"合唱女高\") 等")
_gm(53, "voice_oohs", "合唱呜 人声哼鸣", "oohs", 'choir', "E2 C6", "C3 G5")
_gm(54, "synth_voice", "合成人声", "synth_choir", 'synth', "F2 E6", "C3 C6")
_gm(55, "orchestra_hit", "乐队齐击", "orch_hit", 'drums', "C2 C6", "C3 C5")
_gm(56, "trumpet", "小号", "tpt", 'brass', "E3 C6", "Bb3 G5", transpose=(-1, -2), min_vel=((81, 84, .5),), slide=1)
_gm(57, "trombone", "长号", "tbn tenor_trombone 次中音长号", 'brass', "E2 D5", "Bb2 Bb4", breath=9, slide=6, bend=2, min_vel=((69, 74, .5),), note="滑音两端要在同一泛音位的七个把位内（不超过三全音）。带 F 键可到 C2")
_gm(58, "tuba", "大号", "", 'brass', "D1 F4", "F1 Bb3", breath=6, slide=1, min_vel=((60, 65, .5),))
_gm(59, "muted_trumpet", "弱音小号", "mute_trumpet", 'brass', "E3 Bb5", "Bb3 G5", transpose=(-1, -2), min_vel=((81, 82, .5),), slide=1)
_gm(60, "french_horn", "圆号 法国号", "horn f_horn", 'brass', "B1 F5", "F2 C5", transpose=(-4, -7), breath=14, min_vel=((72, 77, .5),), slide=1, note="德奥、英美传统不揉")
_gm(61, "brass_section", "铜管群 铜管", "brass", 'brass', "C2 D6", "Bb2 G5", **_SEC)
_gm(62, "synth_brass_1", "合成铜管", "synth_brass", 'synth', "C2 E6", "G2 G5")
_gm(63, "synth_brass_2", "合成铜管二", "", 'synth', "C2 E6", "G2 G5")
_SAX = dict(breath=14, slide=5, bend=2)
_gm(64, "soprano_sax", "高音萨克斯", "soprano_saxophone", 'winds', "Ab3 E6", "C4 C6", transpose=(-1, -2), **_SAX)
_gm(65, "alto_sax", "中音萨克斯 萨克斯", "sax saxophone alto_saxophone", 'winds', "C#3 A5", "F3 F5", transpose=(-5, -9), **_SAX)
_gm(66, "tenor_sax", "次中音萨克斯", "tenor_saxophone", 'winds', "Ab2 E5", "C3 C5", transpose=(-8, -14), **_SAX)
_gm(67, "baritone_sax", "上低音萨克斯", "baritone_saxophone bari_sax", 'winds', "C2 A4", "Eb2 D4", transpose=(-12, -21), **{**_SAX, 'breath': 11}, note="带低 A 键到 C2，没有的到 Db2")
_gm(68, "oboe", "双簧管", "", 'winds', "Bb3 A6", "D4 C6", breath=20, min_vel=((58, 61, .5),), note="F6 以上是极限音")
_gm(69, "english_horn", "英国管", "cor_anglais", 'winds', "E3 C6", "G3 E5", breath=18, transpose=(-4, -7), min_vel=((52, 56, .5),))
_gm(70, "bassoon", "大管 巴松", "", 'winds', "Bb1 Eb5", "C2 F4", min_vel=((34, 40, .5),))
_gm(71, "clarinet", "单簧管 黑管", "bb_clarinet", 'winds', "D3 Bb6", "E3 C6", breath=16, vibrato=1, slide=5, bend=2, transpose=(-1, -2), note="古典不揉，爵士可揉；实音 F4–Ab4 是喉音区，偏弱")
_gm(72, "piccolo", "短笛", "", 'winds', "D5 C8", "G5 G7", breath=10, transpose=_OCT_UP, max_vel=((74, 78, .5),), min_vel=((98, 108, .62),))
_gm(73, "flute", "长笛", "concert_flute", 'winds', "C4 D7", "G4 G6", breath=10, max_vel=((60, 66, .62),), note="带 B 尾管的可到 B3")
_gm(74, "recorder", "竖笛 木笛", "", 'winds', "C4 D7", "F4 G6", breath=12, vibrato=1, approx=True, note="几支竖笛合起来的音域；单支约两个八度：中音 F4–G6，高音 C5–D7")
_gm(75, "pan_flute", "排箫", "pan_pipes panflute", 'winds', "C4 C7", "D4 D6", breath=8)
_gm(76, "blown_bottle", "吹瓶", "bottle", 'winds', "C3 C6", "G3 G5", vibrato=0, bend=0, slide=0)
_gm(77, "shakuhachi", "尺八", "", 'winds', "D4 D6", "D4 C6", tube="D4", slide=5, bend=2, approx=True, note="一尺八寸管，筒音 D4；长管更低")
_gm(78, "whistle", "口哨", "", 'winds', "G4 G7", "C5 G6", slide=12, bend=5)
_gm(79, "ocarina", "陶笛", "", 'winds', "A4 F6", "A4 C6", vibrato=1, note="十二孔中音 C 调")
for _i, _n, _z, _a, _r, _b in (
        (80, "square_lead", "方波主音", "square", "C2 E7", "C3 E6"), (81, "saw_lead", "锯齿主音", "saw sawtooth lead", "C2 E7", "C3 E6"),
        (82, "calliope_lead", "汽笛主音", "", "C3 E7", "G3 E6"), (83, "chiff_lead", "气头主音", "", "C3 E7", "G3 E6"),
        (84, "charang_lead", "失真主音", "", "C2 C7", "A2 C6"), (85, "voice_lead", "人声主音", "", "C3 G6", "E3 C6"),
        (86, "fifths_lead", "五度主音", "", "C2 G6", "G2 G5"), (87, "bass_and_lead", "低音加主音", "", "E1 G6", "C2 G5"),
        (88, "new_age_pad", "新世纪铺底", "", "C2 C7", "C3 C6"), (89, "warm_pad", "温暖铺底", "pad", "C2 C7", "G2 A5"),
        (90, "polysynth_pad", "复音铺底", "", "C2 C7", "C3 C6"), (91, "choir_pad", "合唱铺底", "", "F2 E6", "C3 A5"),
        (92, "bowed_pad", "擦奏铺底", "", "C2 C7", "C3 C6"), (93, "metallic_pad", "金属铺底", "", "C2 C7", "C3 C6"),
        (94, "halo_pad", "光环铺底", "", "C2 C7", "C3 C6"), (95, "sweep_pad", "扫频铺底", "", "C2 C7", "G2 A5"),
        (96, "rain_fx", "雨滴音效", "", "C2 C7", "C3 C6"), (97, "soundtrack_fx", "配乐音效", "", "C2 C7", "G2 G5"),
        (98, "crystal_fx", "水晶音效", "", "C3 E7", "C4 G6"), (99, "atmosphere_fx", "氛围音效", "", "C2 C7", "C3 C6"),
        (100, "brightness_fx", "明亮音效", "", "C2 C7", "C3 C6"), (101, "goblins_fx", "妖精音效", "", "C2 C7", "C3 G5"),
        (102, "echoes_fx", "回声音效", "", "C2 C7", "C3 C6"), (103, "sci_fi_fx", "科幻音效", "", "C2 C7", "C3 C6")): _gm(_i, _n, _z, _a, 'synth', _r, _b)
_gm(104, "sitar", "西塔尔", "", 'plucked', "C2 C6", "D3 F5", strings="C2 G2 C3 F3", poly=4, bend=7, approx=True, marks=('gamak', 'meend'), note="按主音 C 定弦；横拉弦最多约五度")
_gm(105, "banjo", "班卓琴", "", 'plucked', "C3 D6", "D3 G5", poly=5, bend=2)
_gm(106, "shamisen", "三味线", "", 'plucked', "D3 C6", "G3 G5", strings="D3 G3 D4", poly=3, bend=5, approx=True, note="本调子；整体高低随唱者移")
_gm(107, "koto", "日本筝", "japanese_koto", 'plucked', "G2 G6", "D3 C6", poly=8, bend=4, slide=4, approx=True, note="十三弦筝最低约 D3，更低的是十七弦低音筝")
_gm(108, "kalimba", "拇指琴 卡林巴", "thumb_piano", 'mallet', "C4 E6", "C4 C6")
_gm(109, "bagpipe", "苏格兰风笛 风笛", "bagpipes", 'bellows', "Ab4 Bb5", "Ab4 Bb5", poly=1, touch=False, bend=0, note="指管只有九个音，另有持续低音；不能停气，音与音之间靠装饰音隔开")
_gm(110, "fiddle", "民间小提琴", "", 'bowed', "G3 C7", "C4 E6", strings="G3 D4 A4 E5")
_gm(111, "shanai", "沙奈", "shehnai shenai", 'winds', "Bb3 C6", "C4 G5", breath=10, slide=5, bend=2, approx=True)
_gm(112, "tinkle_bell", "碰铃", "", 'mallet', "C4 C7", "C5 G6")
_gm(113, "agogo", "阿哥哥铃", "", 'drums', "C4 C6", "C4 G5")
_gm(114, "steel_drums", "钢鼓", "steelpan steel_pan", 'mallet', "C4 F6", "C4 C6", poly=2, note="高音钢鼓")
_gm(115, "woodblock", "木块", "", 'drums', "C3 C6", "C4 G5")
_gm(116, "taiko", "太鼓", "", 'drums', "C2 C5", "C2 C4")
_gm(117, "melodic_tom", "旋律嗵鼓", "tom", 'drums', "C2 C5", "E2 G4")
_gm(118, "synth_drum", "合成鼓", "", 'drums', "C2 C5", "E2 G4")
_gm(119, "reverse_cymbal", "反向镲", "", 'drums', "C3 C5", "G3 F4")
for _i, _n, _z, _hi, _b in ((120, "guitar_fret_noise", "擦弦声", "C5", "F4"), (121, "breath_noise", "气息声", "C5", "F4"), (122, "seashore", "海浪声", "C5", "F4"),
                            (123, "bird_tweet", "鸟鸣声", "C6", "C5"), (124, "telephone_ring", "电话铃", "C6", "C5"), (125, "helicopter", "直升机声", "C5", "F4"),
                            (126, "applause", "掌声", "C5", "F4"), (127, "gunshot", "枪声", "C5", "F4")):
    _gm(_i, _n, _z, "", 'synth', "C3 " + _hi, "G3 " + _b, vibrato=0, note="音效，没有确定音高")

# ───────────────────────── 音源扩展音色里的真乐器 ─────────────────────────
_add(25, "mandolin", "曼陀林", "", 'plucked', "G3 A6", "G3 D6", bank=16, strings="G3 D4 A4 E5", poly=4, bend=1)
_add(24, "ukulele", "尤克里里", "uke", 'plucked', "C4 A5", "C4 E5", bank=8, strings="C4 E4 G4 A4", poly=4, bend=1, note="高音 G 定弦")
_add(25, "twelve_string_guitar", "十二弦吉他", "12_string_guitar", 'plucked', "E2 D6", "G2 G5", bank=8, strings=_GTR, bend=1, transpose=_OCT_DN)
_add(26, "lap_steel", "夏威夷吉他 滑棒吉他", "hawaiian_guitar slide_guitar", 'plucked', "E2 E6", "G2 G5", bank=8, bend=12, slide=24, vibrato=2)
_add(75, "tin_whistle", "爱尔兰哨笛 锡口笛", "irish_whistle penny_whistle", 'winds', "D5 D7", "D5 B6", bank=24, breath=10, tube="D5", slide=2)
_add(107, "taisho_koto", "大正琴", "", 'plucked', "G3 G5", "G3 D5", bank=8, poly=1, vibrato=0, bend=0, slide=0, approx=True)

# 弦乐各组单写时用（一位独奏仍写 violin、viola、cello、contrabass；轨上写 players=几 也会自动换成这一组的录音）
_add(48, "violin_section", "小提琴组 小提琴群", "violins vlns", 'bowed', "G3 E7", "G3 D6", strings="G3 D4 A4 E5", **_SEC)
_add(48, "viola_section", "中提琴组 中提琴群", "violas vlas", 'bowed', "C3 E6", "C3 D5", strings="C3 G3 D4 A4", **_SEC)
_add(48, "cello_section", "大提琴组 大提琴群", "cellos celli", 'bowed', "C2 C6", "C2 F4", strings="C2 G2 D3 A3", **_SEC)
_add(48, "bass_section", "低音提琴组 低音提琴群", "basses contrabasses", 'bowed', "E1 G4", "E1 D3", strings=_BASS, transpose=_OCT_DN, **_SEC)
_add(48, "woodwind_choir", "木管群", "woodwinds", 'winds', "Bb1 C7", "C3 C6", bank=13, poly=0, section=True)
_add(48, "full_orchestra", "管弦乐队", "orchestra", 'bowed', "E1 E7", "C2 E6", bank=12, poly=0, section=True, slide=0, bend=0)
_add(14, "church_bells", "教堂钟", "bell_tower", 'mallet', "C3 C6", "C4 C5", bank=8, poly=2, approx=True)

# ───────────────────────── 管弦乐队里音源没有的 ─────────────────────────
_alt(73, "alto_flute", "中音长笛", "", 'winds', "G3 G6", "G3 G5", breath=9, transpose=(-3, -5), max_vel=((55, 65, .62),))
_alt(73, "bass_flute", "低音长笛", "", 'winds', "C3 C6", "C3 C5", breath=7, transpose=_OCT_DN, max_vel=((48, 62, .5),))
_alt(71, "bass_clarinet", "低音单簧管", "", 'winds', "Bb1 F5", "Bb1 D4", breath=12, vibrato=1, bend=1, transpose=(-8, -14), note="带低 C 键；普通的到 Db2")
_alt(71, "eb_clarinet", "降E调单簧管", "e_flat_clarinet 小单簧管", 'winds', "G3 C7", "Bb3 Bb6", breath=16, vibrato=1, transpose=(2, 3))
_alt(70, "contrabassoon", "低音大管 倍低音管", "", 'winds', "Bb0 D4", "C1 F3", breath=8, vibrato=1, transpose=_OCT_DN, min_vel=((22, 28, .5),))
_alt(56, "flugelhorn", "夫吕号 富鲁格号", "", 'brass', "E3 Bb5", "Bb3 F5", transpose=(-1, -2))
_alt(56, "cornet", "短号", "", 'brass', "E3 C6", "Bb3 G5", transpose=(-1, -2), slide=1)
_alt(0, "upright_piano", "立式钢琴", "", 'keys', "A0 C8", "C2 C6")
_alt(15, "cimbalom", "匈牙利大扬琴", "", 'mallet', "C2 A6", "G2 D6", poly=2, approx=True)
_alt(14, "hand_chimes", "手钟 手钟琴", "handbells handchimes hand_bells", 'mallet', "C4 C7", "C4 C6", poly=0, note="手摇的音叉式长钟，一组人每人管几只")
_alt(92, "wine_glasses", "玻璃杯 玻璃琴 玻璃竖琴", "glass_harp glass_harmonica", 'mallet', "Bb4 G6", "C5 E6", sustain=True, approx=True, note="手指沾水擦杯口，起音慢半拍，不要写快")
_alt(57, "bass_trombone", "低音长号", "", 'brass', "C1 Bb4", "Bb1 F4", breath=7, slide=6, note="常用到 Bb1，再低是踏板音")
_alt(57, "euphonium", "上低音号 次中音号", "baritone_horn", 'brass', "E2 C5", "Bb2 F4", breath=9)

# ───────────────────────── 中国 ─────────────────────────
_HU = dict(poly=2, breath=5.6)
_alt(110, "erhu", "二胡", "", 'bowed', "D4 A6", "D4 D6", strings="D4 A4", **_HU, marks=('gamak', 'cry'), note="两弦之间夹弓，双音只能是同把位的纯五度")
_alt(110, "gaohu", "高胡", "", 'bowed', "G4 D7", "G4 G6", strings="G4 D5", **_HU)
_alt(110, "zhonghu", "中胡", "", 'bowed', "G3 D6", "G3 G5", strings="G3 D4", **_HU)
_alt(110, "banhu", "板胡 高音板胡", "", 'bowed', "D5 E7", "D5 A6", strings="D5 A5", **_HU, approx=True, note="中音板胡低四度到五度")
_alt(110, "jinghu", "京胡", "", 'bowed', "G4 A6", "A4 D6", strings="A4 E5", **_HU, approx=True, note="西皮定 6 3（约 A4 E5），二黄定 5 2（约 G4 D5），随唱腔的调整体升降")
_alt(42, "gehu", "革胡", "", 'bowed', "C2 C6", "C2 A4", strings="C2 G2 D3 A3")
_alt(42, "matouqin", "马头琴", "morin_khuur", 'bowed', "F3 Eb6", "F3 Bb5", strings="F3 Bb3", poly=2, breath=5.6, approx=True)
_LUN = ('lunzhi',)
_alt(106, "pipa", "琵琶", "", 'plucked', "A2 E6", "E3 D6", strings="A2 D3 E3 A3", poly=4, vibrato=2, bend=5, marks=(*_LUN, 'yin'))
_alt(25, "liuqin", "柳琴", "", 'plucked', "G3 E7", "G3 A6", strings="G3 D4 G4 D5", poly=4, bend=2, marks=_LUN)
_alt(24, "zhongruan", "中阮 阮", "ruan", 'plucked', "G2 A5", "G2 E5", strings="G2 D3 G3 D4", poly=4, vibrato=2, bend=2, transpose=_OCT_DN, marks=_LUN)
_alt(24, "daruan", "大阮", "", 'plucked', "D2 E5", "D2 A4", strings="D2 A2 D3 A3", poly=4, vibrato=2, bend=2, transpose=_OCT_DN, marks=_LUN)
_alt(24, "xiaoruan", "小阮", "", 'plucked', "G3 G6", "G3 D6", strings="G3 D4 G4 D5", poly=4, bend=2, marks=_LUN)
_alt(106, "sanxian", "三弦 大三弦", "", 'plucked', "G2 G5", "G2 D5", strings="G2 D3 G3", poly=3, vibrato=2, bend=3, slide=24, marks=_LUN, approx=True, note="没有品，可以连续滑；小三弦高四到五度")
_alt(107, "guqin", "古琴 七弦琴", "qin", 'plucked', "C2 D6", "C2 D5", strings="C2 D2 F2 G2 A2 C3 D3", poly=3, vibrato=2, bend=3, slide=24, max_vel=((36, 86, .55),), marks=('yin', 'nao'), note="正调定弦；音量很小，合奏时别的声部要让")
_alt(107, "guzheng", "古筝 筝", "zheng", 'plucked', "D2 D6", "A2 A5", poly=8, vibrato=2, bend=3, slide=3, strings="D2 E2 F#2 A2 B2 D3 E3 F#3 A3 B3 D4 E4 F#4 A4 B4 D5 E5 F#5 A5 B5 D6",
     marks=('yaozhi', 'lunzhi', 'yin'), note="二十一弦，D 宫五声定弦；定弦外的音靠左手按弦（最多约小三度），换调要移码")
_alt(15, "yangqin", "扬琴", "", 'mallet', "G2 A6", "D3 D6", poly=2, vibrato=0, approx=True, marks=(), note="两支琴竹；大扬琴可到 E2")
_alt(46, "konghou", "箜篌 雁柱箜篌", "", 'plucked', "D1 E7", "D2 D6", poly=8, vibrato=1, bend=2, slide=2, approx=True, note="两排弦，左手可以按弦作揉、滑")
_DI = dict(breath=10, slide=5, bend=2, transpose=_OCT_UP)
_alt(73, "dizi", "曲笛 笛子 竹笛 笛", "qudi", 'winds', "A4 B6", "A4 F#6", tube="A4", **_DI, note="D 调曲笛，筒音作 5；C 调的写 \"C调曲笛\"")
_alt(72, "bangdi", "梆笛", "", 'winds', "D5 E7", "D5 B6", tube="D5", **_DI, min_vel=((93, 100, .5),), note="G 调梆笛，筒音作 5")
_alt(73, "xindi", "新笛", "", 'winds', "G4 C7", "G4 F6", breath=10, slide=3, note="十一孔，不贴笛膜，半音齐全")
_alt(77, "xiao", "洞箫 箫", "dongxiao", 'winds', "D4 E6", "D4 B5", tube="D4", breath=10, slide=5, bend=2, max_vel=((62, 88, .62),), note="G 调箫，筒音作 5")
_alt(79, "xun", "埙 陶埙", "", 'winds', "G3 G5", "A3 D5", breath=9, slide=5, bend=2, max_vel=((55, 79, .55),), approx=True, note="一支埙只有一个八度多，随调高选")
_alt(20, "sheng", "笙 高音笙", "", 'bellows', "G3 F#6", "D4 D6", poly=6, vibrato=0, note="吹吸都响，能吹和音；传统合音用五度、八度、四度")
_alt(20, "zhongyin_sheng", "中音笙", "alto_sheng", 'bellows', "C3 C6", "G3 G5", poly=6, vibrato=0, approx=True)
_alt(111, "suona", "唢呐 高音唢呐", "", 'winds', "A4 B6", "A4 F#6", tube="A4", breath=10, slide=5, bend=2, min_vel=((69, 95, .62),), marks=('gamak',), note="D 调高音唢呐，筒音作 5；G 调的写 \"G调唢呐\"")
_alt(111, "alto_suona", "中音唢呐", "", 'winds', "D4 E6", "D4 B5", tube="D4", breath=10, slide=3, bend=1, min_vel=((62, 88, .5),), note="G 调")
_alt(69, "guanzi", "管子 管", "guan", 'winds', "A3 B5", "A3 F#5", breath=12, slide=5, bend=2, approx=True, note="高音管")
_alt(71, "hulusi", "葫芦丝", "", 'winds', "E4 A5", "G4 A5", breath=12, slide=3, bend=1, approx=True, note="C 调；一个八度多")

# ───────────────────────── 日本 ─────────────────────────
_alt(20, "sho", "雅乐笙 凤笙", "", 'bellows', "A4 F#6", "A4 F#6", poly=6, vibrato=0, note="十五根发声管，固定的合竹和音")
_alt(111, "hichiriki", "筚篥", "", 'winds', "G4 A5", "A4 A5", slide=5, bend=3)
_alt(72, "ryuteki", "龙笛", "", 'winds', "D5 D7", "E5 B6", breath=10, slide=3, bend=1, approx=True)

# ───────────────────────── 南亚 ─────────────────────────
_IND = dict(marks=('gamak', 'meend'), approx=True)
_alt(105, "sarod", "萨罗德琴 萨罗德", "", 'plucked', "C2 C5", "C3 C5", strings="G2 C3 G3 C4 F4", poly=3, bend=2, slide=12, **{**_IND, 'note': "无品金属指板，靠滑不靠推；定弦随主音移"})
_alt(110, "sarangi", "萨朗吉", "", 'bowed', "G2 C6", "C3 C5", poly=2, **_IND)
_alt(73, "bansuri", "班苏里 印度竹笛", "", 'winds', "B3 B5", "B3 G5", tube="B3", breath=10, slide=5, bend=2, **_IND, note="E 调长笛，筒音是 Pa（低五度的 5）")
_alt(104, "tanpura", "坦布拉", "tambura", 'plucked', "C2 C4", "C2 C4", poly=4, vibrato=0, bend=0, slide=0, ring=9, approx=True, note="只弹四根空弦作持续低音；弦不按住，每一下自己响九秒，不用写 let_ring，也不用另加一轨")
_alt(117, "tabla", "塔布拉", "", 'drums', "C2 C5", "C2 C5", note="有真正的塔布拉合成鼓件：用 kit 的 tabla_na、tabla_tin、baya_ge")

# ───────────────────────── 阿拉伯、土耳其、波斯、高加索 ─────────────────────────
_alt(24, "oud", "乌德琴 乌德", "ud", 'plucked', "C2 F5", "G2 C5", strings="C2 F2 A2 D3 G3 C4", poly=4, vibrato=1, bend=2, slide=24, approx=True, note="无品；阿拉伯定弦")
_alt(77, "ney", "奈伊 纳伊笛 乃伊", "nay", 'winds', "A3 G6", "D4 D6", breath=10, slide=3, bend=2, approx=True, note="一支一调，筒音随管长")
_alt(107, "qanun", "卡农琴 卡龙琴", "kanun 卡农", 'plucked', "A2 E6", "D3 D6", poly=8, vibrato=0, bend=1, slide=0, approx=True, note="拨片拨弦，小拨杆调微分音")
_alt(69, "duduk", "杜杜克", "", 'winds', "F#3 A4", "G3 A4", breath=12, slide=3, bend=2, approx=True, note="A 调；常有第二支吹持续低音，乐手会循环换气")

# ───────────────────────── 印度尼西亚甘美兰（每套定音不同，音域是大概） ─────────────────────────
_GML = dict(approx=True, poly=2)
for _n, _z, _a, _g, _r, _b, _k in (
        ("saron", "萨隆", "saron_barung", 11, "A4 C6", "A4 C6", dict(poly=1)), ("demung", "德蒙", "saron_demung", 11, "A3 C5", "A3 C5", dict(poly=1)),
        ("peking", "佩金", "saron_panerus", 9, "A5 C7", "A5 C7", dict(poly=1)), ("slenthem", "斯伦腾", "", 11, "A2 C4", "A2 C4", dict(poly=1)),
        ("bonang", "博南", "bonang_barung", 14, "C4 D6", "C4 D6", {}), ("bonang_panerus", "高音博南", "", 14, "C5 D7", "C5 D7", {}),
        ("gender", "根德", "gender_barung", 11, "A2 E5", "C3 E5", {}), ("gender_panerus", "高音根德", "", 11, "A3 E6", "C4 E6", {}),
        ("gambang", "甘邦", "", 12, "A2 G6", "C3 C6", {}), ("kenong", "克农", "", 14, "A3 D5", "A3 D5", dict(poly=1)),
        ("kempul", "肯普尔", "", 14, "A2 E4", "A2 E4", dict(poly=1)), ("gong_ageng", "大吊锣", "gong_agung", 14, "E1 C2", "E1 C2", dict(poly=1))):
    _alt(_g, _n, _z, _a, 'mallet', _r, _b, **{**_GML, **_k}, note="斯连德罗、佩洛格两套各自定音，每套甘美兰都不同")
_alt(77, "suling", "苏灵", "", 'winds', "C5 C7", "C5 G6", breath=10, slide=2, approx=True)
_alt(110, "rebab", "列巴布", "", 'bowed', "C3 D5", "C3 C5", poly=1, breath=5.6, approx=True)

# ───────────────────────── 非洲 ─────────────────────────
_alt(46, "kora", "科拉琴", "", 'plucked', "F2 A5", "F2 A5", poly=4, vibrato=0, bend=0, slide=0, approx=True, note="二十一弦，七声定弦，两手四指")
_alt(108, "mbira", "姆比拉", "", 'mallet', "G2 B4", "G2 B4", approx=True, note="绍纳人的二十二键琴，每把定音不同")
_alt(12, "balafon", "巴拉风", "", 'mallet', "C3 C6", "G3 G5", poly=2, approx=True)

# ───────────────────────── 人声 ─────────────────────────
VOICES: dict = {}


def _voice(name, zh, alias, rng, best, pas=(), family='voice', note="", **k):
    x = _alt(53, name, zh, "", family, rng, best, passaggio=tuple(_m(p) for p in pas), note=note, **k) if family == 'voice' else \
        _add(52, name, zh, "", family, rng, best, passaggio=tuple(_m(p) for p in pas), note=note, **k)
    for a in (name, *zh.split(), *alias.split()): VOICES[_norm(a)] = x


_voice("soprano_voice", "女高音 女高 独唱女高", "soprano s", "C4 C6", "F4 A5", ("Eb4", "F#5"))
_voice("mezzo_voice", "女中音 女中 次女高音", "mezzo mezzo_soprano", "A3 A5", "C4 F5", ("E4", "E5"))
_voice("contralto_voice", "女低音 女低", "contralto alto a", "F3 F5", "G3 C5", ("G4", "D5"))
_voice("tenor_voice", "男高音 男高 独唱男高", "tenor t", "C3 C5", "E3 G4", ("D4", "G4"))
_voice("baritone_voice", "男中音 男中", "baritone", "G2 G4", "A2 E4", ("B3", "E4"))
_voice("bass_voice", "男低音 男低", "bass b", "E2 E4", "F2 C4", ("A3", "D4"))
_voice("child_voice", "童声 儿童", "child treble boy_soprano", "A3 F5", "D4 D5", ("B4",), note="合唱训练过的童声到 A5；普通儿童 D4–C5 最稳", approx=True)
_voice("pop_female", "流行女声 流行女", "female 女声", "F3 E5", "G3 C5", ("A4", "D5"), note="真声强声到 C5 上下，更高要混声或假声", approx=True)
_voice("pop_male", "流行男声 流行男", "male 男声", "A2 B4", "C3 G4", ("E4", "G4"), note="G4 以上要强混声或假声；假声另可高五度到八度", approx=True)
_voice("choir_soprano", "合唱女高", "", "C4 A5", "E4 F5", ("E5",), 'choir', poly=1)
_voice("choir_alto", "合唱女低 合唱女中", "", "G3 D5", "A3 B4", ("E5",), 'choir', poly=1)
_voice("choir_tenor", "合唱男高", "", "C3 G4", "E3 E4", ("E4",), 'choir', poly=1)
_voice("choir_bass", "合唱男低 合唱男中", "", "F2 C4", "A2 A3", ("E4",), 'choir', poly=1, note="职业合唱的低音可到 E2 以下")
_voice("choir_child", "童声合唱", "", "A3 G5", "D4 E5", ("B4",), 'choir', poly=2)

# 一个词指两样东西的，一律要写清楚
AMBIGUOUS = {
    "horns": "圆号写 french_horn（几支圆号加 players=），流行、爵士的铜管组写 brass_section", 
    "soprano": "女高音写 soprano_voice，高音萨克斯写 soprano_sax", "alto": "女低音写 contralto_voice，中音萨克斯写 alto_sax，中音长笛写 alto_flute",
    "tenor": "男高音写 tenor_voice，次中音萨克斯写 tenor_sax", "baritone": "男中音写 baritone_voice，上低音萨克斯写 baritone_sax，上低音号写 euphonium",
    "voice": "写声种：女高音 女中音 女低音 男高音 男中音 男低音 童声 流行女声 流行男声；合唱写 choir", "人声": "写声种：女高音 女中音 女低音 男高音 男中音 男低音 童声 流行女声 流行男声；合唱写 choir",
    "胡琴": "写明哪一种：erhu 二胡、gaohu 高胡、zhonghu 中胡、banhu 板胡、jinghu 京胡", "huqin": "写明哪一种：erhu、gaohu、zhonghu、banhu、jinghu",
    "gamelan": "写明哪一件：saron demung peking slenthem bonang gender gambang kenong kempul gong_ageng suling rebab", "甘美兰": "写明哪一件：saron demung peking slenthem bonang gender gambang kenong kempul gong_ageng suling rebab"}
_KEYED = {'dizi', 'bangdi', 'xiao', 'suona', 'alto_suona', 'bansuri', 'tin_whistle', 'shakuhachi'}
_KEY_OF_TUBE = {'tin_whistle': 0, 'shakuhachi': 0}         # 筒音就是调名音；其余筒音作 5（比调名低四度）


def names():
    """规范名 → Instr"""
    return dict(INSTR)


def _in_key(x, letter, raw):
    """分调的管乐器：换一支调高的，筒音、音域整体移过去（移到最近的八度）"""
    if x.name not in _KEYED: raise InstrError(f"“{raw}”：{x.zh}不分调，直接写 {x.name}；能带调名的有 {'、'.join(INSTR[n].zh for n in sorted(_KEYED))}")
    want = (_m(letter[0].upper() + letter[1:] + '4') + _KEY_OF_TUBE.get(x.name, 7)) % 12
    s = 9 if x.name == 'suona' else 6                      # 唢呐：C、D、降B 是高音，F、G、A 是低一截的中音
    d = (want - x.tube + s) % 12 - s
    mv = lambda z: tuple((a + d, b + d, v) for a, b, v in z)
    return x if not d else replace(x, name=f"{x.name}_in_{letter}", zh=f"{letter[0].upper() + letter[1:]}调{x.zh}", lo=x.lo + d, hi=x.hi + d, best_lo=x.best_lo + d, best_hi=x.best_hi + d,
                                   tube=x.tube + d, min_vel=mv(x.min_vel), max_vel=mv(x.max_vel), note=f"筒音 {pname(x.tube + d)}")


def near(name, n=5):
    """最像的几个名字；一个都不像时按族各举一件"""
    q = _norm(name); pool = list(_ALIAS)
    hit = [k for k in pool if len(q) > 1 and (q in k or k in q and len(k) > 1)]
    hit = sorted(hit, key=lambda k: abs(len(k) - len(q)))[:n] + difflib.get_close_matches(q, pool, n, .6)
    return list(dict.fromkeys(_ALIAS[h] for h in hit))[:n]


@lru_cache(None)
def instr(name):
    """乐器名（中英文、别名）→ Instr"""
    if isinstance(name, Instr): return name
    q = _norm(name)
    if q in AMBIGUOUS: raise InstrError(f"“{name}”有几种意思：{AMBIGUOUS[q]}")
    if q in _ALIAS: return INSTR[_ALIAS[q]]
    m = re.fullmatch(r"([a-g](?:b|sharp)?)_?调_?(.+)", q) or re.fullmatch(r"(?P<n>.+?)_in_(?P<k>[a-g](?:b|sharp)?)", q)
    if m:
        k, n = (m['k'], m['n']) if 'k' in m.re.groupindex else (m[1], m[2])
        if n in _ALIAS: return _in_key(INSTR[_ALIAS[n]], k.replace('sharp', '#'), name)
    c = near(name)
    raise InstrError(f"没有叫“{name}”的乐器" + (f"，最接近的是 {'、'.join(f'{INSTR[x].name}（{INSTR[x].zh}）' for x in c)}" if c else
                     "，也没有名字相近的。挑一件同类的代替并在谱里写明，全部名字：python -m yue.instruments"))


def voice(name):
    """声种（soprano、女高、合唱男低、流行女声…）→ Instr"""
    if isinstance(name, Instr): return name
    q = _norm(name)
    if q in VOICES: return VOICES[q]
    c = difflib.get_close_matches(q, list(VOICES), 3, .5)
    raise InstrError(f"没有叫“{name}”的声种；可用：{'、'.join(dict.fromkeys(v.zh for v in VOICES.values()))}" + (f"。最接近：{VOICES[c[0]].zh}" if c else ""))


@lru_cache(None)
def generic(family):
    """没有具体乐器（合成器、自定义音源）时，按族给一个默认"""
    if family not in FAMILY: raise InstrError(f"没有“{family}”这个乐器族；可用：{' '.join(FAMILY)}")
    return Instr(family, family, (), family, 0, 127, 0, 127, -1, **FAMILY[family])


# 音源里的短处：量过采样点数、移调距离、循环长度之后列的。{程序号: (短处, 换什么)}，经 Instr.weak 给出，验收单照写
_ONE, _FEW = "整个音区只有一两个采样，离得远的音移调十几个半音，音头会变形", "采样点稀，音区两头移调十个半音以上"
_CYC = "长音循环的只有一个波形，超过两秒会发直"
_KEEP = "长音写 {vib} 或 {swell}，两秒以上的留给别的乐器"
WEAK = {9: (_ONE, 'synth("music_box") 或 sf("celesta")'), 14: (_FEW, 'synth("bell")'), 15: (_FEW, '写在 G3–C6，或 synth("koto_ks")'), 32: (_FEW, 'synth("pluck_bass")，或写在 E1–E3'), 46: (_FEW, 'synth("harp_ks")'),
        58: (_FEW + "；" + _CYC, 'sf("trombone") 低音区，或 sf("contrabass") 加倍'), 75: (_ONE, 'sf("recorder")，或 sf("flute") 加 {breathy}'), 76: (_ONE, 'sf("flute") 加 {breathy}'), 77: (_ONE, 'sf("flute") 加 {breathy}{scoop}'),
        79: (_ONE, 'sf("recorder")'), 105: (_FEW, 'sf("steel_guitar")'), 106: (_FEW + "；中央 C 以下采样里没有基频，已另垫一层算出来的弦体", 'synth("koto_ks")'), 107: (_ONE + "；低音区基频弱，已另垫一层算出来的弦体", 'synth("koto_ks")'), 108: (_ONE, 'synth("kalimba")'), 109: (_ONE, '主奏换 sf("shanai")'),
        112: (_ONE, 'synth("bell")'), 114: (_ONE, '写在 C4–C6，或 synth("marimba")'),
        **{g: (_CYC, _KEEP) for g in (21, 23, 56, 57, 60, 65, 66, 67, 70, 111)}}

# 演奏法 → 音源里对应的真采样（程序号）。发声（render）、演奏近似（perform）、MIDI（export）都读这一张。
# 只收音色对得上的：独奏弓弦的颤弓不换成一群人的震音弦乐，失真、木吉他的闷音不换成清音电吉他的
_PZ = dict(pizz=45, snap_pizz=45)
SWAP = {**{g: _PZ for g in (40, 41, 42, 44, 110)}, 43: dict(pizz=32, snap_pizz=32), **{g: dict(_PZ, tremolo=44, chan=44) for g in (48, 49)},
        **{g: dict(palm=28, mute=28, harmonic=31) for g in (26, 27)}, **{g: dict(slap=36, pop=37) for g in (33, 34)}, 56: dict(mute=59)}


def swap_gm(x, art):
    """这件乐器用这个演奏法时，音源里有没有对应的真采样 → 程序号或 None。art：名字或一组名字"""
    if x is None or not art or x.bank or x.gm not in SWAP: return None
    return next((SWAP[x.gm][a] for a in ([art] if isinstance(art, str) else art) if a in SWAP[x.gm]), None)


def has(x, art):
    """这个演奏法有没有专门的录音（录音包里的，或旧音色库里的）：有就换过去，不再叠一层近似"""
    return x is not None and (art in x.arts or swap_gm(x, art) is not None)


GROUPS = {'keys': '键盘', 'harpsichord': '羽管键琴', 'organ': '风琴', 'bellows': '簧片与风箱', 'bowed': '弓弦', 'winds': '木管', 'brass': '铜管', 'plucked': '拨弦',
          'bass': '贝斯', 'mallet': '音板与槌击', 'timpani': '定音鼓', 'drums': '打击', 'synth': '合成', 'voice': '独唱', 'choir': '合唱'}


def doc():
    """乐器表 → markdown"""
    from .pack import dressed
    L = ["音高是实际发声。“真录音”= 用录音包，其余来自旧音色库；“替身”= 音源里没有这件乐器，用括号里的代替。", ""]
    for f, z in GROUPS.items():
        L += [f"### {z} `{f}`", "", "| 名字 | 中文 | 音域 | 最佳 | 空弦或筒音 | 一口气/一弓 | 别名 | 说明 |", "|---|---|---|---|---|---|---|---|"]
        for x in map(dressed, INSTR.values()):
            if x.family != f: continue
            s = ' '.join(map(pname, x.strings)) if 0 < len(x.strings) < 9 else f"{len(x.strings)} 弦" if x.strings else f"筒音 {pname(x.tube)}" if x.tube else ""
            L.append(f"| {x.name} | {x.zh} | {pname(x.lo)}–{pname(x.hi)}{'（约）' if x.approx else ''} | {pname(x.best_lo)}–{pname(x.best_hi)} | {s} | {f'{x.breath:g} 秒' if x.breath and not x.section else ''} | "
                     f"{' '.join(x.aliases)} | {'真录音。' if x.recorded and x.real else x.said + '。' if x.recorded else '' if x.real else f'替身（{BY_GM[x.gm].zh}）。'}{'换声 ' + ' '.join(map(pname, x.passaggio)) + '。' if x.passaggio else ''}{x.note}{f' 录音短处：{x.flaw}。' if x.flaw else f' 采样短处：{WEAK[x.gm][0]}；替代：{WEAK[x.gm][1]}。' if x.weak else ''} |")
        L.append("")
    return '\n'.join(L)


def test():
    bad = []
    def ok(c, m):
        if not c: bad.append(m); print("✗", m)
    for x in INSTR.values():
        ok(x.lo <= x.best_lo < x.best_hi <= x.hi, f"{x.name} 音域次序不对")
        ok(x.family in FAMILY and x.family in GROUPS, f"{x.name} 族名")
        ok(not x.strings or list(x.strings) == sorted(x.strings) and (x.strings[0] == x.lo or x.approx), f"{x.name} 最低空弦应等于音域下限")
        ok(x.tube is None or x.tube == x.lo, f"{x.name} 筒音应等于音域下限")
        ok(x.sustain or x.family in ('keys', 'harpsichord', 'plucked', 'bass', 'mallet', 'timpani', 'drums'), f"{x.name} 不能持续？")
        ok(all(x.lo <= a <= b <= x.hi for a, b, _ in x.min_vel + x.max_vel), f"{x.name} 力度区间越出音域")
        ok(x.gm in BY_GM, f"{x.name} 程序号")
    ok(sorted(BY_GM) == list(range(128)), "GM 128 件不齐")
    def err(f, *w):
        try: f(); return False
        except InstrError as e: return all(k in str(e) for k in w)
    ok(instr("二胡") is instr("erhu") and instr("erhu").lo == 62 and not instr("erhu").real, "二胡")
    ok(instr("G调唢呐").range == (62, 88) and instr("C调唢呐").lo == 67 and instr("Bb调唢呐").lo == 65, "分调唢呐")
    ok(instr("C调曲笛").tube == 67 and instr("dizi in C").lo == 67 and instr("F调梆笛").tube == 72 and instr("F调箫").tube == 60, "分调笛箫")
    ok(err(lambda: instr("tenor"), "tenor_sax", "男高音") and err(lambda: instr("violni"), "violin") and err(lambda: instr("胡琴"), "erhu"), "歧义与错名")
    ok(err(lambda: instr("C调二胡"), "不分调"), "不分调的乐器"); ok(voice("tenor").lo == 48 and voice("女高").passaggio == (63, 78) and voice("合唱男低").hi == 60, "声种")
    ok(err(lambda: voice("女高高"), "女高"), "声种错名")
    ok(abs(instr("flute").limit(.8) - 6.5) < 1e-9 and instr("strings").limit() == 0 and instr("violin").limit(.2) == 12 and instr("accordion").limit() == 0, "换气换弓")
    ok(instr("oboe").soft_limit(59) == .5 and instr("oboe").soft_limit(70) == 0 and instr("flute").loud_limit(62) == .62, "力度界限")
    from .synth import PRESETS
    for g, (_, alt) in WEAK.items():
        for kind, n in re.findall(r'(sf|synth)\("(\w+)"\)', alt): ok(n in PRESETS if kind == 'synth' else instr(n).gm not in WEAK or WEAK[instr(n).gm][0] == _CYC, f"{BY_GM[g].name} 的替代 {n} 不存在或自己也有短处")
    ok("采样" in instr("guzheng").weak and not instr("violin").weak, "采样短处")
    ok(swap_gm(instr("violin"), "pizz") == 45 and swap_gm(instr("contrabass"), "pizz") == 32 and swap_gm(instr("violin"), "tremolo") is None and swap_gm(instr("strings"), {"tremolo"}) == 44
       and swap_gm(instr("harp"), "mute") is None and swap_gm(instr("timpani"), "tremolo") is None and swap_gm(instr("woodwind_choir"), "tremolo") is None and swap_gm(instr("distortion_guitar"), "palm") is None, "换音表")
    print(f"{len(INSTR)} 件（真采样 {sum(x.real for x in INSTR.values())}，替身 {sum(not x.real for x in INSTR.values())}），名字 {len(_ALIAS)} 个；{'全部通过' if not bad else f'{len(bad)} 处不对'}")
    return not bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--test" in sys.argv: sys.exit(0 if test() else 1)
    print(doc())
