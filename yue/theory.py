"""乐理：音阶/调、和弦、配置（voicing）、四声部、律制、音级集与十二音、和弦进行。

约定（别的模块按这个用）
- 音高一律 MIDI 浮点数，60=C4；音级类 pc 是 0..12 的浮点数（四分音 = .5）。拼写用 dia：自然音级序号，C0=0，每个字母 +1。
- 级数 = 当前调音阶的级数，1 永远是主音（小调也是）。七声音阶 1..7；五声/六声沿用母调编号（宫 1 2 3 5 6；小调五声 1 3 4 5 7），
  缺的级 Key.outside(级数)=True。对称音阶（全音、八声、梅西安……）与等分律按 1..n 顺序编号，高八度主音 = n+1。
  两种形态并存的级（desh 的 7 与 #7、蓝调的 5 与 b5）写作 7 与 #7；沿音阶移级时只走不带升降的那几级。
- 罗马数字：级数相对“同主音大调”。C 小调里 bIII=Eb bVI=Ab bVII=Bb。
  小调类调式里不带记号的 III VI VII（iii vi vii 同）一律指自然小调的级（Eb Ab Bb），与和声、旋律小调无关；
  vio viø viio viiø 是升六、升七级上的和弦（C 小调 viio7=B 减七）。#VI #VII 与 nVI nVII 都取大调的级。布鲁斯音阶按大调读。
- 大小写定大小三和弦：V7=属七、I7=I 上的属七、Imaj7=大七、i7=小七。
- 裸的 6 不收：第一转位写 I/3，加六和弦写 Iadd6。64 65 43 42 是转位。字母和弦 C6 = 加六。
- X/Y 都是罗马数字 = 离调，只允许 X 为 V、vii、ii、subV、N、增六（V7/ii、viio7/V、Ger6/V）；
  X/数字 = 该和弦的几度音作低音（I/3、V7/7、II/b7）；X/^数字 = 调的第几级作低音（IV/^5）；X/音名 = 指定低音（C/E）。
- 11 和弦带大三度时省略三音；13 和弦带大三度时省略十一音（通行奏法）。
- 音级集 {0,1,4,6}：固定 0=C；整体移位写 T3{0,1,4,6}。
"""
from __future__ import annotations
import difflib, itertools, math, re, sys
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
import numpy as np
from .grid import YueError
from . import modes as _modes


class TheoryError(YueError):
    """名字或写法认不出：消息里有错在哪、合法写法、最接近的名字。"""


def _norm(s):
    s = str(s).strip().lower().replace("♭", "b").replace("♯", "#").replace("（", "(").replace("）", ")")
    return re.sub(r"[\s_\-'·.’]+", "", s)


def _closest(x, pool, n=4):
    """pool: {归一化名: 显示名}"""
    got = difflib.get_close_matches(_norm(x), list(pool), n=n * 2, cutoff=0.45)
    nx = _norm(x)
    if len(nx) >= 3:
        got += [k for k in pool if nx in k or (len(k) >= 3 and k in nx)]
    out = []
    for g in got:
        if pool[g] not in out: out.append(pool[g])
    return out[:n]


def _num(x):
    x = round(float(x), 6)
    return int(x) if x == int(x) else x


# ───────────────────────── (1) 音阶 ─────────────────────────
MAJOR = (0, 2, 4, 5, 7, 9, 11)
MINOR = (0, 2, 3, 5, 7, 8, 10)


@dataclass(frozen=True)
class Scale:
    name: str
    steps: tuple            # 半音（浮点），从 0 起升序
    labels: tuple           # 每个音的级数：int；(级, 升降) 是附加音（蓝调 b5、desh 的 #7），沿音阶移级时不走它
    parent: tuple | None    # 七声母调的 7 个值；None = 按 1..n 顺序编号
    period: float = 12.0
    aliases: tuple = ()
    family: str = ""
    doc: str = ""

    @property
    def ndeg(self): return 7 if self.parent else len(self.steps)

    @property
    def minorish(self):
        """小调类：三级是小三度。布鲁斯音阶按大调算（I7 IV7 V7）"""
        if "blues" in self.name: return False
        if self.parent: return self.parent[2] <= 3.25
        s = set(self.steps)
        return 3 in s and 4 not in s

    def has(self, degree):
        """这一级在不在音阶里（不计升降，只看有没有原形）"""
        d = (int(degree) - 1) % self.ndeg + 1
        return d in self.labels or (d, 0.0) in self.labels

    @property
    def even12(self):
        """全部落在十二平均律的格子上"""
        return self.period == 12 and all(abs(s - round(s)) < 1e-6 for s in self.steps)


SCALES: dict[str, Scale] = {}
_SALIAS: dict[str, str] = {}


def _reg(name, steps, labels=None, parent=None, al="", fam="", doc="", period=12.0):
    steps = tuple(float(x) for x in steps)
    if labels is None:
        if len(steps) == 7: parent, labels = steps, tuple(range(1, 8))
        else: labels = tuple(range(1, len(steps) + 1))
    else:
        lab = []
        for x in str(labels).split():
            lab.append(int(x) if x.isdigit() else (int(x[1:]), {"#": 1.0, "b": -1.0, "+": 0.0}[x[0]]))      # +7 = 可用而不算骨干
        labels = tuple(lab)
        parent = SCALES[parent].steps if isinstance(parent, str) else tuple(float(x) for x in parent)
        assert len(labels) == len(steps), name
        for st, l in zip(steps, labels):
            v = parent[l - 1] if isinstance(l, int) else parent[l[0] - 1] + l[1]
            assert abs(v - st) < 1e-9, f"{name}: {l} 与母调不符"
    aliases = tuple(a.strip() for a in al.split(",") if a.strip())
    assert name not in SCALES, name
    SCALES[name] = Scale(name, steps, labels, parent, period, aliases, fam, doc)
    for a in (name,) + aliases:
        k = _norm(a)
        assert _SALIAS.get(k, name) == name, f"音阶别名重复：{a}（{_SALIAS.get(k)} / {name}）"
        _SALIAS[k] = name


def _rot(steps, i, period=12.0):
    s = list(steps)
    return tuple(round((x - s[i]) % period, 6) for x in s[i:] + s[:i])


def _reg_raga(name, g, fam):
    """raga 的音列 = 上行 ∪ 下行；同一级有两种形态时，基本形写数字，另一形写 #/b"""
    st = sorted({round(x) % 12 for x in g.up} | {round(x) % 12 for x in g.down})
    L = {0: 1, 1: 2, 2: 2, 3: 3, 4: 3, 5: 4, 6: 4, 7: 5, 8: 6, 9: 6, 10: 7, 11: 7}; form = {}
    for x in st: form.setdefault(L[x], []).append(x)
    down = {round(x) % 12 for x in g.down}
    up = {round(x) % 12 for x in g.up}
    def main(v):                          # 两形并存：只有一形在下行就取它，否则取上行独用的那形，再否则取较低的
        for x in {"jaijaiwanti": (4,), "basant": (6,)}.get(name, ()):     # 曲折进行的 raga 看不出主次，直接指明
            if x in v: return x
        for S in (down, up):
            if sum(x in S for x in v) == 1: return next(x for x in v if x in S)
        return v[0]
    base = {d: main(v) for d, v in form.items()}
    parent = tuple(float(base.get(d, MAJOR[d - 1])) for d in range(1, 8))
    lab = " ".join(str(L[x]) if base[L[x]] == x else ("#" if x > base[L[x]] else "b") + str(L[x]) for x in st)
    also = [a for a, n in _modes._AL.items() if n == name and a != _norm(name)]
    _reg(name, st, lab, parent, ",".join(also), fam, "；".join(x for x in (g.time, g.doc) if x))


def _build_scales():
    R = _reg
    f = "教会调式"
    R("major", MAJOR, al="ionian,maj,大调,自然大调,伊奥尼亚", fam=f, doc="明亮、稳定")
    R("dorian", _rot(MAJOR, 1), al="多利亚", fam=f, doc="小调但六级大：开阔、民谣、放克")
    R("phrygian", _rot(MAJOR, 2), al="弗里几亚,弗里吉亚", fam=f, doc="b2：暗、西班牙、金属")
    R("lydian", _rot(MAJOR, 3), al="利底亚", fam=f, doc="#4：漂浮、奇幻、电影")
    R("mixolydian", _rot(MAJOR, 4), al="混合利底亚,mixo", fam=f, doc="b7：摇滚、凯尔特")
    R("minor", MINOR, al="aeolian,min,m,naturalminor,小调,自然小调,爱奥利亚", fam=f, doc="自然小调：忧郁")
    R("locrian", _rot(MAJOR, 6), al="洛克里亚", fam=f, doc="b2 b5：不稳定")
    hm = (0, 2, 3, 5, 7, 8, 11); f = "和声小调系"
    R("harmonic_minor", hm, al="和声小调", fam=f, doc="小调加导音（7 已经是导音），6–7 增二度")
    R("locrian_nat6", _rot(hm, 1), al="locrian#6,locrian natural 6", fam=f, doc="和声小调第 2 式")
    R("ionian_aug", _rot(hm, 2), al="ionian#5,augmented major", fam=f, doc="和声小调第 3 式")
    R("ukrainian_dorian", _rot(hm, 3), al="dorian#4,romanian minor,mi sheberach,misheberach,乌克兰多利亚", fam=f, doc="和声小调第 4 式：犹太/东欧")
    R("phrygian_dominant", _rot(hm, 4), al="phrygian major,freygish,ahava raba,spanish gypsy,弗里几亚属,弗里吉亚属", fam=f, doc="和声小调第 5 式：弗拉门戈、克莱兹默")
    R("lydian_sharp2", _rot(hm, 5), al="lydian#2,lydian#9", fam=f, doc="和声小调第 6 式")
    R("ultralocrian", _rot(hm, 6), al="superlocrian bb7,altered bb7", fam=f, doc="和声小调第 7 式")
    mm = (0, 2, 3, 5, 7, 9, 11); f = "旋律小调系"
    R("melodic_minor", mm, al="jazz minor,旋律小调,爵士小调", fam=f, doc="上行形；古典下行用 minor")
    R("dorian_b2", _rot(mm, 1), al="phrygian#6,phrygian natural 6", fam=f, doc="旋律小调第 2 式，配 susb9")
    R("lydian_augmented", _rot(mm, 2), al="lydian#5", fam=f, doc="旋律小调第 3 式，配 maj7#5")
    R("lydian_dominant", _rot(mm, 3), al="lydianb7,overtone,acoustic,mixolydian#4,mixolydian#11,泛音音阶", fam=f, doc="配 7#11、三全音代理")
    R("mixolydian_b6", _rot(mm, 4), al="mixolydianb13,aeolian dominant,hindu", fam=f, doc="旋律小调第 5 式")
    R("locrian_nat2", _rot(mm, 5), al="locrian#2,half diminished,aeolianb5", fam=f, doc="配 m7b5(9)")
    R("altered", _rot(mm, 6), al="super locrian,diminished whole tone,变化音阶", fam=f, doc="配 V7alt")
    hM = (0, 2, 4, 5, 7, 8, 11); f = "和声大调系"
    R("harmonic_major", hM, al="ionianb6,和声大调", fam=f, doc="大调加 b6：甜中带苦")
    R("dorian_b5", _rot(hM, 1), al="locrian natural 2 natural 6", fam=f, doc="和声大调第 2 式")
    R("phrygian_b4", _rot(hM, 2), fam=f, doc="和声大调第 3 式")
    R("lydian_b3", _rot(hM, 3), al="lydian minor3,melodic minor #4", fam=f, doc="和声大调第 4 式")
    R("mixolydian_b2", _rot(hM, 4), al="mixolydianb9", fam=f, doc="和声大调第 5 式，配 13b9")
    R("lydian_aug_sharp2", _rot(hM, 5), al="lydian augmented #2", fam=f, doc="和声大调第 6 式")
    R("locrian_bb7", _rot(hM, 6), fam=f, doc="和声大调第 7 式")
    f = "异域七声"
    R("double_harmonic", (0, 1, 4, 5, 7, 8, 11), al="byzantine,gypsy major,double harmonic major,拜占庭,双和声大调", fam=f, doc="两个增二度：中东、神秘")
    R("hungarian_minor", (0, 2, 3, 6, 7, 8, 11), al="gypsy minor,double harmonic minor,匈牙利小调", fam=f, doc="吉普赛、李斯特")
    R("hungarian_major", (0, 3, 4, 6, 7, 9, 10), al="匈牙利大调", fam=f)
    R("romanian_major", (0, 1, 4, 6, 7, 9, 10), fam=f)
    R("neapolitan_minor", (0, 1, 3, 5, 7, 8, 11), al="那不勒斯小调", fam=f)
    R("neapolitan_major", (0, 1, 3, 5, 7, 9, 11), al="那不勒斯大调", fam=f)
    R("persian", (0, 1, 4, 5, 6, 8, 11), al="波斯", fam=f)
    R("oriental", (0, 1, 4, 5, 6, 9, 10), fam=f)
    R("enigmatic", (0, 1, 4, 6, 8, 10, 11), al="scala enigmatica,谜音阶", fam=f, doc="威尔第")
    R("major_locrian", (0, 2, 4, 5, 6, 8, 10), al="arabian,locrian major", fam=f)
    R("leading_whole_tone", (0, 2, 4, 6, 8, 10, 11), fam=f)
    f = "五声"
    R("gong", (0, 2, 4, 7, 9), "1 2 3 5 6", "major", "宫,宫调,宫调式,宫音阶,major pentatonic,pentatonic,pentatonic major,majpent,大调五声,五声,五声大调,五声音阶", f, "大调五声：明朗")
    R("shang", (0, 2, 5, 7, 10), "1 2 4 5 7", "dorian", "商,商调,商调式,egyptian,suspended pentatonic,埃及五声", f, "悬而不决、苍劲")
    R("jue", (0, 3, 5, 8, 10), "1 3 4 6 7", "phrygian", "角,角调,角调式,man gong,blues minor pentatonic", f, "少见、幽")
    R("zhi", (0, 2, 5, 7, 9), "1 2 4 5 6", "mixolydian", "徵,徴,徵调,徵调式,征调式,scottish pentatonic,yo sen", f, "民歌、开阔")
    R("yu", (0, 3, 5, 7, 10), "1 3 4 5 7", "minor", "羽,羽调,羽调式,羽音阶,minor pentatonic,pentatonic minor,minpent,小调五声,五声小调", f, "小调五声：摇滚、忧郁")
    f = "中国七声"
    for zh, py, base, d in (("清乐", "qingyue", MAJOR, "加清角、变宫"), ("雅乐", "yayue", _rot(MAJOR, 3), "加变徵、变宫"),
                            ("燕乐", "yanyue", _rot(MAJOR, 4), "加清角、闰")):
        for m, mp, i in (("宫", "gong", 0), ("商", "shang", 1), ("角", "jue", 2), ("徵", "zhi", 4), ("羽", "yu", 5)):
            al = f"{zh}{m},{zh}{m}调,{zh}{m}调式,{m}{zh}"
            if i == 0: al += f",{zh},{zh}音阶,{py}"
            R(f"{py}_{mp}", _rot(base, i), al=al, fam=f, doc=f"{zh}音阶（{d}）以{m}为主音")
    f = "日本"
    R("miyako_bushi", (0, 1, 5, 7, 8, 10), "1 2 4 5 6 +7", "phrygian", "in,in scale,in sen pou,都节,都節,都节音阶,阴音阶,阴旋,陰旋,阴旋法,sakura", f, "都节/阴旋：上行可用 7 代 6")
    R("yo", (0, 2, 5, 7, 9), "1 2 4 5 6", "mixolydian", "yo scale,阳音阶,陽,ritsu,律,律音阶,律旋", f, "阳/律音阶：民谣、雅乐")
    R("min_yo", (0, 3, 5, 7, 10), "1 3 4 5 7", "minor", "minyo,民谣音阶,民謡", f, "日本民谣音阶")
    R("hirajoshi", (0, 2, 3, 7, 8), "1 2 3 5 6", "minor", "平调子,平調子", f, "筝的平调子")
    R("insen", (0, 1, 5, 7, 10), "1 2 4 5 7", "phrygian", "in sen", f, "静、尺八")
    R("iwato", (0, 1, 5, 6, 10), "1 2 4 5 7", "locrian", "岩户,岩戸", f)
    R("kumoi", (0, 2, 3, 7, 9), "1 2 3 5 6", "dorian", "", f, "西方爵士书里的 Kumoi；筝的云井调子是 kumoi_joshi")
    R("kumoi_joshi", (0, 1, 5, 7, 8), "1 2 4 5 6", "phrygian", "云井,雲井,云井调子,雲井調子", f, "筝的云井调子，半音型")
    R("ryo", (0, 2, 4, 7, 9), "1 2 3 5 6", "major", "吕,呂,吕旋,吕音阶", f, "雅乐吕音阶"); R("yonanuki_minor", (0, 2, 3, 7, 8), "1 2 3 5 6", "minor", "四七抜き短音階,四七抜短音阶", f, "演歌的小调"); R("yonanuki", (0, 2, 4, 7, 9), "1 2 3 5 6", "major", "四七抜き,四七抜长音阶", f, "唱歌、演歌的大调")
    R("ryukyu", (0, 4, 5, 7, 11), "1 3 4 5 7", "major", "okinawan,okinawa,琉球,冲绳,沖縄", f, "冲绳")
    f = "中国地方调式（中立音随剧种与演员浮动）"
    R("kuyin", (0, 2, 3.5, 5, 7, 9, 10.5), al="苦音,秦腔苦音,秦腔哭音,哭音,乙反,乙凡,乙反调,kuyin zhi", fam=f, doc="徵为主音的苦音/乙反：骨干 1 3 4 5 7，3（简谱 7）偏低、7（简谱 4）偏高，2 与 6 只作经过")
    R("huanyin", _rot(MAJOR, 4), al="欢音,秦腔欢音,花音,huanyin zhi", fam=f, doc="徵为主音的欢音：骨干 1 2 4 5 6，3 与 7 作经过")
    f = "印度 thaat（只是音列；同名 raga 直接写名字）"
    for n, s in (("bilaval", MAJOR), ("kalyan", _rot(MAJOR, 3)), ("khamaj", _rot(MAJOR, 4)), ("kafi", _rot(MAJOR, 1)), ("asavari", MINOR), ("bhairavi", _rot(MAJOR, 2)),
                 ("bhairav", (0, 1, 4, 5, 7, 8, 11)), ("poorvi", (0, 1, 4, 6, 7, 8, 11)), ("marwa", (0, 1, 4, 6, 7, 9, 11)), ("todi", (0, 1, 3, 6, 7, 8, 11))):
        R(f"thaat_{n}", s, al=f"{n} thaat", fam=f)
    f = "印度 raga（上下行、重心见 Key.grammar）"
    for n, g in _modes.RAGA.items(): _reg_raga(n, g, f)
    R("alhaiya_bilaval", (0, 2, 4, 5, 7, 9, 10, 11), "1 2 3 4 5 6 b7 7", "major", "bilaval,bilawal,alhaiya", f, "自然七声，下行里绕一下降 7")
    R("vachaspati", (0, 2, 4, 6, 7, 9, 10), fam=f); R("mayamalavagowla", (0, 1, 4, 5, 7, 8, 11), fam=f, doc="卡纳提克 15 号母调，与 bhairav 同列"); R("hamsanandi", (0, 1, 4, 6, 9, 11), "1 2 3 4 6 7", "thaat_marwa", "", f, "卡纳提克")
    R("madhyamavati", (0, 2, 5, 7, 10), "1 2 4 5 7", "dorian", "", f, "卡纳提克")
    R("malahari", (0, 1, 4, 5, 7, 8), "1 2 3 4 5 6", "thaat_bhairav", "", f, "卡纳提克")
    f = "maqam（24 平均近似）"
    for n, s, al, d in (
        ("rast", (0, 2, 3.5, 5, 7, 9, 10.5), "拉斯特", "三、七级为中立音；庄重"), ("bayati", (0, 1.5, 3, 5, 7, 8, 10), "bayat,巴亚提", "二级中立；最常用"),
        ("hijaz", (0, 1, 4, 5, 7, 8, 10), "希贾兹", "增二度"), ("saba", (0, 1.5, 3, 4, 7, 8, 10), "萨巴", "减四度：悲。高处的主音常降半音，写 b1'"),
        ("sikah", (0, 1.5, 3.5, 5.5, 7, 8.5, 10.5), "西卡", "主音常为 E 四分之一降（写 Eqb sikah）"), ("huzam", (0, 1.5, 3.5, 4.5, 7.5, 8.5, 10.5), "", "sikah + hijaz"),
        ("nahawand_murassa", (0, 2, 3, 5, 6, 9, 10), "nahawand murassaa", "第五级降低，上接 hijaz"), ("kurd", _rot(MAJOR, 2), "kurdi,库尔德", "近弗里几亚"),
        ("ajam", MAJOR, "ajam ushayran,阿贾姆", "近大调"), ("nawa_athar", (0, 2, 3, 6, 7, 8, 11), "neveser", "近匈牙利小调"), ("nikriz", (0, 2, 3, 6, 7, 9, 10), "", ""),
        ("hijaz_kar", (0, 1, 4, 5, 7, 8, 11), "hijazkar,zirgulah", "多从高八度起往下走"), ("shadd_araban", (0, 1, 4, 5, 7, 8, 11), "", "同列于 hijaz_kar，主音 G"), ("muhayyar", (0, 1.5, 3, 5, 7, 8, 10), "", "bayati 的下行走法"), ("hijaz_kar_kurd", _rot(MAJOR, 2), "", ""), ("husayni", (0, 1.5, 3, 5, 7, 8.5, 10), "", "与 bayati 音近，重心在 5"),
        ("suznak", (0, 2, 3.5, 5, 7, 8, 11), "", "rast + hijaz"), ("mahur", (0, 2, 3.5, 5, 7, 9, 11), "", ""), ("nairuz", (0, 2, 3.5, 5, 7, 8.5, 10), "", "rast + bayati"),
        ("jiharkah", (0, 2, 4, 5, 7, 9, 10.5), "", ""), ("iraq", (0, 1.5, 3.5, 5, 6.5, 8.5, 10.5), "", ""), ("bastanikar", (0, 1.5, 3.5, 5, 6.5, 7.5, 10.5), "", ""),
        ("zanjaran", (0, 1, 4, 5, 7, 9, 10), "", "hijaz + ajam"), ("athar_kurd", (0, 1, 3, 6, 7, 8, 11), "", "")):
        R(n, s, al=al, fam=f, doc=d)
    R("nahawand", (0, 2, 3, 5, 7, 8, 10, 11), "1 2 3 4 5 6 7 #7", "minor", "纳哈万德,nahawand hijaz", f, "上行可用 #7（上接 hijaz），下行 7（上接 kurd）")
    f = "土耳其 makam（53 逗号理论值）"
    for n, cm, al, d in (("rast", (0, 9, 17, 22, 31, 40, 48), "", "三级约 385 音分"), ("ussak", (0, 8, 13, 22, 31, 35, 44), "uşşak,ushshaq", ""), ("huseyni", (0, 8, 13, 22, 31, 39, 44), "huseyni,hüseyni", ""),
                         ("hicaz", (0, 5, 17, 22, 31, 39, 44), "hicaz", "增二度 12 逗号，比平均律窄"), ("segah", (0, 5, 14, 22, 31, 36, 48), "segah,segâh", ""), ("huzzam", (0, 5, 14, 19, 31, 36, 48), "hüzzam,huzzam", ""),
                         ("nihavend", (0, 9, 13, 22, 31, 35, 44), "nihavend,nihavent", ""), ("kurdi", (0, 4, 13, 22, 31, 35, 44), "kürdi,kürdî", "")):
        R(f"turkish_{n}", tuple(12 * c / 53 for c in cm), al=al, fam=f, doc=d)
    f = "波斯 dastgah（24 平均近似；与阿拉伯、土耳其的同名者不是一回事）"
    R("persian_segah", (0, 1.5, 3.5, 5, 6.5, 8.5, 10.5), fam=f, doc="主音是中立音"); R("persian_mahur", MAJOR, fam=f, doc="近大调"); R("persian_nava", (0, 2, 3, 5, 7, 8.5, 10), al="nava", fam=f); R("persian_rast_panjgah", MAJOR, al="rast panjgah", fam=f, doc="近大调，转调多")
    R("shur", (0, 1.5, 3, 5, 7, 8, 10), al="shour", fam=f); R("homayoun", (0, 1.5, 4, 5, 7, 8, 10), fam=f); R("chahargah", (0, 1.5, 4, 5, 7, 8.5, 11), fam=f)
    f = "非洲"
    R("tizita_major", (0, 2, 4, 7, 9), "1 2 3 5 6", "major", "tizita", f, "埃塞俄比亚：怀旧")
    R("tizita_minor", (0, 2, 3, 7, 8), "1 2 3 5 6", "minor", "", f); R("bati", (0, 4, 5, 7, 11), "1 3 4 5 7", "major", "bati major", f)
    R("ambassel", (0, 1, 5, 7, 8), "1 2 4 5 6", "phrygian", "", f); R("anchihoye", (0, 1, 5, 6, 9), "1 2 4 5 6", (0, 1, 4, 5, 6, 9, 10), "anchihoy", f)
    f = "蓝调与爵士"
    R("blues", (0, 3, 5, 6, 7, 10), "1 3 4 b5 5 7", "minor", "minor blues,blues minor,蓝调,布鲁斯,小调蓝调", f, "b5 写作 5 降半音")
    R("major_blues", (0, 2, 3, 4, 7, 9), "1 2 b3 3 5 6", "major", "blues major,大调蓝调", f, "b3 写作 3 降半音")
    R("bebop_dominant", (0, 2, 4, 5, 7, 9, 10, 11), al="bebop,bebop mixolydian", fam=f, labels="1 2 3 4 5 6 7 #7", parent="mixolydian"); R("bebop_major", (0, 2, 4, 5, 7, 8, 9, 11), "1 2 3 4 5 #5 6 7", "major", fam=f)
    R("bebop_dorian", (0, 2, 3, 4, 5, 7, 9, 10), "1 2 3 #3 4 5 6 7", "dorian", al="bebop minor", fam=f); R("bebop_melodic_minor", (0, 2, 3, 5, 7, 8, 9, 11), "1 2 3 4 5 #5 6 7", "melodic_minor", fam=f)
    f = "对称/现代"
    R("whole_tone", (0, 2, 4, 6, 8, 10), al="wholetone,messiaen1,全音,全音音阶", fam=f, doc="按 1..6 编号，7 = 高八度主音；梦幻、失重")
    R("diminished_hw", (0, 1, 3, 4, 6, 7, 9, 10), al="octatonic,octatonic hw,half whole,halfwhole diminished,dominant diminished,messiaen2,八声,八声音阶,减音阶,半全减", fam=f, doc="半-全：配 13b9")
    R("diminished_wh", (0, 2, 3, 5, 6, 8, 9, 11), al="octatonic wh,whole half,wholehalf diminished,diminished,全半减", fam=f, doc="全-半：配减七")
    R("augmented", (0, 3, 4, 7, 8, 11), al="增音阶,hexatonic", fam=f, doc="小三度-半音交替；按 1..6 编号")
    R("tritone", (0, 1, 4, 6, 7, 10), "1 2 3 4 5 7", "romanian_major", "petrushka,三全音音阶", f)
    R("prometheus", (0, 2, 4, 6, 9, 10), "1 2 3 4 6 7", "lydian_dominant", "mystic,scriabin,普罗米修斯", f, "斯克里亚宾")
    R("chromatic", range(12), al="12edo,12tet,半音,半音阶", fam=f)
    R("messiaen3", (0, 2, 3, 4, 6, 7, 8, 10, 11), fam=f); R("messiaen4", (0, 1, 2, 5, 6, 7, 8, 11), fam=f); R("messiaen5", (0, 1, 5, 6, 7, 11), al="messiaen v", fam=f, doc="6 音无母调，按 1..6 编号")
    R("messiaen6", (0, 2, 4, 5, 6, 8, 10, 11), fam=f); R("messiaen7", (0, 1, 2, 3, 5, 6, 7, 8, 9, 11), fam=f)
    R("spanish_8", (0, 1, 3, 4, 5, 6, 8, 10), "1 2 3 #3 4 b5 6 7", "phrygian", al="eight tone spanish,spanish phrygian,西班牙八声", fam=f)
    f = "甘美兰（平均实测近似，各套乐器不同）"
    sl = (0, 2.31, 4.74, 6, 7.17, 9.55, 10.8)
    R("slendro", (0, 2.31, 4.74, 7.17, 9.55), "1 2 3 5 6", sl, "斯连德罗,salendro", f, "多套乐器的平均值，各套可差 ±30 音分；编号同 kepatihan 谱，1 就是谱上的 1")
    for pt in ("nem", "sanga", "manyura"): R(f"slendro_{pt}", (0, 2.31, 4.74, 7.17, 9.55), "1 2 3 5 6", sl, f"slendro pathet {pt}", f, "锣音与弱音见 Key.grammar")
    pl = (0, 1.2, 2.7, 5.4, 6.7, 7.85, 9.5)
    R("pelog", pl, al="培罗格,佩洛格", fam=f, doc="7 音全套，编号同 kepatihan 谱；各套可差 ±30 音分")
    R("pelog_bem", (0, 1.2, 2.7, 6.7, 7.85), "1 2 3 5 6", pl, "", f)
    for pt in ("lima", "nem"): R(f"pelog_{pt}", (0, 1.2, 2.7, 5.4, 6.7, 7.85), "1 2 3 +4 5 6", pl, f"pelog pathet {pt}", f, "4 只作替换音")
    R("pelog_barang", (1.2, 2.7, 5.4, 6.7, 7.85, 9.5), "2 3 +4 5 6 7", pl, "pelog pathet barang", f, "用 7 不用 1；调名里的音仍指谱上的 1"); R("pelog_12tet", (0, 1, 3, 7, 8), "1 2 3 5 6", "phrygian", "balinese,pelog selisir", f, "12 平均近似")
    f = "微分/自然律"
    R("harmonic_series", tuple(12 * math.log2(k / 8) for k in range(8, 16)), al="overtone series,otonal,自然泛音列", fam=f, doc="第 8–15 泛音，1..8 编号")
    R("just_major", tuple(12 * math.log2(Fraction(x)) for x in ("1", "9/8", "5/4", "4/3", "3/2", "5/3", "15/8")), al="纯律大调,ji major", fam=f)
    R("just_minor", tuple(12 * math.log2(Fraction(x)) for x in ("1", "9/8", "6/5", "4/3", "3/2", "8/5", "9/5")), al="纯律小调,ji minor", fam=f)
    R("thai_7", tuple(12 * i / 7 for i in range(7)), al="7edo,7tet,thai", fam=f, doc="理论上的七等分；实测各乐团都有偏离")
    bp = 12 * math.log2(3)
    R("bohlen_pierce", tuple(bp * i / 13 for i in range(13)), al="bp", fam=f, doc="周期为 3:1（十二度）", period=bp)
    R("bp_lambda", tuple(bp * i / 13 for i in (0, 2, 3, 4, 6, 7, 9, 10, 12)), fam=f, doc="BP 的 Lambda 式", period=bp)


_build_scales()


def scale(name) -> Scale:
    """按名字取音阶。也认 "19edo"、"cents:0,204,386,498,702,884,1088[;period=1200]"、"steps:0,2,3,7"。"""
    if isinstance(name, Scale): return name
    raw = str(name).strip()
    k = _norm(raw)
    if k in _SALIAS: return SCALES[_SALIAS[k]]
    m = re.fullmatch(r"(\d+)(edo|tet|平均律?)", k)
    if m:
        n = int(m[1])
        if not 1 <= n <= 311: raise TheoryError(f"音阶 '{raw}'：等分数要在 1..311")
        st = tuple(12.0 * i / n for i in range(n))
        return Scale(f"{n}edo", st, tuple(range(1, n + 1)), None, 12.0, (), "等分", f"八度 {n} 等分")
    m = re.match(r"(cents|steps|音分|半音表)\s*[:：=]\s*([^;；]+)(?:[;；]\s*period\s*=\s*([\d.]+))?$", raw, re.I)
    if m:
        d = 100.0 if m[1].lower() in ("cents", "音分") else 1.0
        try: v = [float(x) / d for x in re.split(r"[,，\s]+", m[2].strip())]
        except ValueError: raise TheoryError(f"音阶 '{raw}'：表里有不是数字的项；写法如 cents:0,204,386,498,702,884,1088") from None
        per = float(m[3]) / d if m[3] else 12.0
        if v and v[-1] == per: v.pop()
        if not v or v[0] != 0 or any(b <= a for a, b in zip(v, v[1:])) or v[-1] >= per:
            raise TheoryError(f"音阶 '{raw}'：要从 0 起、严格升序、都小于周期 {per * d:g}")
        seven = len(v) == 7
        return Scale(raw, tuple(v), tuple(range(1, len(v) + 1)), tuple(v) if seven else None, per, (), "自定义", "")
    if k.startswith("makam") and "turkish" + k[5:] in _SALIAS: return SCALES[_SALIAS["turkish" + k[5:]]]
    k2 = re.sub(r"^(maqam|makam|raga|raag|rag|thaat|that|mode|木卡姆|拉格)|(scale|mode|调式|音阶|thaat|调)$", "", k)
    if k2 != k and k2 in _SALIAS: return SCALES[_SALIAS[k2]]
    near = _closest(k2 or k, _SALIAS)
    raise TheoryError(f"音阶 '{raw}' 不认识。最接近：{'、'.join(near) if near else '（无相近名）'}；也可写 19edo 或 cents:0,204,…。全表：python -m yue.theory --doc")


# ───────────────────────── (2) 调 ─────────────────────────
_LET = "CDEFGAB"
_NAT = dict(zip(_LET, MAJOR))
_ACC = {"#": 1.0, "b": -1.0, "x": 2.0, "qs": 0.5, "qb": -0.5}
_SHARP = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_FLAT = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
_NOTE_RE = r"([A-Ga-g])((?:#|b|x|qs|qb)*)"
# 只知道音高时归到哪一级：大三度类的调读成 #1 b3 #4 b6 b7，小调类读成 b2 #3 #4 #6 #7（都是最常见的拼写）
_PLAIN = {v: k for k, v in _NAT.items()}
_PREF = {0: 1, 1: 1, 2: 2, 3: 3, 4: 3, 5: 4, 6: 4, 7: 5, 8: 6, 9: 6, 10: 7, 11: 7}
_PREFm = {**_PREF, 1: 2}


def _accval(a): return sum(_ACC[x] for x in re.findall(r"qs|qb|#|b|x", a))


def _accstr(v):
    v = round(v, 3)
    s = {0.5: "qs", -0.5: "qb", 1.5: "#qs", -1.5: "bqb"}.get(v)
    if s: return s
    if v != int(v): return f"{v * 100:+.0f}c"
    return "#" * int(v) if v > 0 else "b" * int(-v)


def parse_note(s) -> float:
    """"F#4"→66.0；"Eqb4"→63.5（qs/qb = 升/降四分之一音）；可加音分 "A4+14c"。"""
    m = re.fullmatch(_NOTE_RE + r"(-?\d+)(?:([+-]\d+(?:\.\d+)?)c)?", str(s).strip().replace("♭", "b").replace("♯", "#"))
    if not m: raise TheoryError(f"音名 '{s}' 不认识；写法：字母 A–G + 可选 #/b/x/qs/qb + 八度，如 F#4、Bb3、Eqb4（C4=60）")
    return 12.0 * (int(m[3]) + 1) + _NAT[m[1].upper()] + _accval(m[2]) + float(m[4] or 0) / 100


def dia_at(letter, midi) -> int:
    """字母 0–6（C=0）+ 音高 → 自然音级序号：取离这个音高最近的那个八度"""
    letter = int(letter) % 7
    return letter + 7 * (round((midi - MAJOR[letter]) / 12) - 1)


def note_name(midi, dia=None) -> str:
    """(音高, 自然音级序号) → 音名，如 (61, 28) → "C#4"；dia 为 None 时按常用拼写"""
    if dia is None:
        n = _plain(midi % 12); L = _LET.index(n[0]); dia = dia_at(L, midi)
    L, o = dia % 7, dia // 7
    return f"{_LET[L]}{_accstr(midi - (12 * (o + 1) + MAJOR[L]))}{o}"


def quarter_name(midi):
    """四分之一音 → 能照抄进网格的名字（63.5 → Eqb4，60.5 → Cqs4）；不是四分之一音的返回 None"""
    lo = math.floor(midi); up = lo + 1
    if not .46 < midi - lo < .54: return None
    m, a = (up, "qb") if up % 12 in _NAT.values() else (lo, "qs")
    return f"{_PLAIN[m % 12]}{a}{m // 12 - 1}"


def _spell(letter, pc, deg):
    """按“距主音字母 deg-1 个字母”拼写；拼不成 ≤ 双升降就退回普通拼法"""
    L = _LET[(_LET.index(letter[0]) + deg - 1) % 7]
    a = round((pc - _NAT[L] + 6) % 12 - 6, 3)
    return L + _accstr(a) if abs(a) <= 2 else _plain(pc)


def _plain(pc, flat=True):
    r = round(pc) % 12
    c = round((pc - round(pc)) * 100)
    return (_FLAT if flat else _SHARP)[r] + (f"{c:+d}c" if c else "")


def _shown(rest, sc):
    """报告里怎么称呼这个调：谱上写什么就叫什么（羽、清乐徵、raga darbari），缩写和自定义音程表用音阶的正式名"""
    r = " ".join(str(rest or "").split())
    return sc.name if not r or len(r) <= 3 and r.isascii() or r == "major" or sc.family == "自定义" or _norm(r) == _norm(sc.name) else r


# “1=D 羽”：1= 定的是 do，羽的主音是 la
_DO = {"major": 0, "minor": 9, "harmonic_minor": 9, "melodic_minor": 9, "dorian": 2, "phrygian": 4, "lydian": 5, "mixolydian": 7, "locrian": 11,
       "gong": 0, "shang": 2, "jue": 4, "zhi": 7, "yu": 9, "kuyin": 7, "huanyin": 7}


@dataclass(frozen=True)
class Key:
    tonic_pc: float
    scale: Scale
    name: str
    tonic: str = "C"
    declared: str = ""              # 写谱的人原来写的调名（raga darbari 不会变成 asavari）

    @staticmethod
    def parse(s) -> "Key":
        """"D dorian" "F#m" "Bb major" "C" "G 徵" "A maqam rast" "Eqb sikah" "1=D" "1=D 羽"（=B 羽） "C 19edo" "D cents:0,…" """
        if isinstance(s, Key): return s
        raw = str(s).strip()
        t = raw.replace("♭", "b").replace("♯", "#").replace("：", ":")
        t, do = re.subn(r"^(1|do)\s*=\s*", "", t)
        m = re.match(_NOTE_RE + r"([+-]\d+(?:\.\d+)?c)?", t)
        if not m:
            raise TheoryError(f"调 '{raw}'：开头要是主音 A–G（可加 #/b/qs/qb），后接音阶名；如 C、F#m、D dorian、G 徵")
        rest = t[m.end():].strip(" :")
        if not rest:
            if m[1].islower(): raise TheoryError(f"调 '{raw}'：小写单字母有歧义，写 '{m[1].upper()}{m[2]}'（大调）或 '{m[1].upper()}{m[2]}m'（小调）")
            sc = SCALES["major"]
        elif rest == "M": sc = SCALES["major"]
        else:
            try: sc = scale(rest)
            except TheoryError as e: raise TheoryError(f"调 '{raw}'：主音 {m[1].upper()}{m[2]} 可以，{e}") from None
        tn = m[1].upper() + m[2]
        pc = (_NAT[m[1].upper()] + _accval(m[2]) + float((m[3] or "0c")[:-1]) / 100) % 12
        if do and rest:
            off = _DO.get(re.sub(r"^(qingyue|yayue|yanyue)_", "", sc.name))
            if off is None: raise TheoryError(f"调 '{raw}'：1= 定的是 do，{sc.name} 的主音是哪个唱名没有定论；直接写主音，如 '{tn} {rest}'")
            pc = (pc + off) % 12; tn = _spell(tn, pc, {0: 1, 2: 2, 4: 3, 5: 4, 7: 5, 9: 6, 11: 7}[off])
        return Key(float(pc), sc, f"{tn}{m[3] or ''} {_shown(rest, sc)}", tn, rest or "major")

    @property
    def grammar(self):
        """这个调的走法（modes.Grammar）：上下行、重心、可停的音、点缀音。没有语法可言的音阶返回 None"""
        return _grammar(self)

    # —— 级数 ↔ 音高
    def outside(self, degree) -> bool:
        """这个级数不在音阶里（五声等取了母调的值）"""
        return bool(self.scale.parent) and not self.scale.has(degree)

    @property
    def sharp(self) -> float:
        """一个 # 是多少半音：等分律里是该律的半音步（19 平均一步、31 平均两步），其余为 1"""
        return _edo_apotome(self.scale.name)

    def pitch(self, degree: int, acc: float = 0.0, octave: int = 0) -> float:
        if int(degree) != degree: raise TheoryError(f"级数要是整数，收到 {degree}；升降用 acc")
        sc = self.scale
        o, i = divmod(int(degree) - 1, sc.ndeg)
        v = (sc.parent or sc.steps)[i]
        return round(60.0 + self.tonic_pc + v + acc * self.sharp + sc.period * (o + octave), 6)

    def note(self, degree: int, acc: float = 0.0, octave: int = 0):
        """级数 → (MIDI, 自然音级序号)，写错就报错：0 级、缺的级、升降后撞到另一个调内级、本来已降的级再降"""
        sc, d = self.scale, int(degree); txt = _accstr(acc) + str(d)
        if d == 0: raise TheoryError("没有第 0 级；低八度的 7 写 7,")
        if acc and sc.period != 12: raise TheoryError(f"{self.name} 的周期不是八度，# b 没有定义；用 1..{sc.ndeg} 的级数写")
        d1 = (d - 1) % sc.ndeg + 1; a = round(acc, 3)
        if (d1, float(a)) not in sc.labels:
            if self.outside(d):
                raise TheoryError(f"{self.name} 里没有第 {d1} 级（有的是 {' '.join(_lab(x) for x in sc.labels)}）。" + ("要用偏音就换成清乐、雅乐或燕乐调名，或写绝对音名" if sc.family == "五声" else "要用就写绝对音名"))
            if a and sc.ndeg == 7 and sc.period == 12:
                if abs(sc.parent[d1 - 1] % 1 - .5) < .01 and not sc.name.endswith("edo"): acc = a = a - math.copysign(.5, a)      # 中立级：b 降到下面那个半音，# 升到上面那个（C rast 的 b7 是降 B，#3 是还原 E）
                p = self.pitch(d1, a)
                for x in range(d1 - 2, d1 + 3):
                    if x != d1 and not self.outside(x) and abs(self.pitch(x) - p) < 0.01:
                        o = (x - 1) % 7 + 1
                        raise TheoryError(f"{self.name} 里 {txt} 就是第 {o} 级，级数已按本调算" + ("（7 已经是导音）" if d1 == 7 and a > 0 else "") + f"。要这个音写 {o}；要等音拼写写绝对音名，如 {note_name(p, self._dia(d1, p))}")
                own = sc.parent[d1 - 1]
                if a < 0 and a == int(a) and d1 in (2, 3, 6, 7) and own < MAJOR[d1 - 1] - 0.4:
                    raise TheoryError(f"{self.name} 的第 {d1} 级已经是降的（{note_name(self.pitch(d1), self._dia(d1, self.pitch(d1)))}），{txt} 会再降一次。要这个音写 {d1}；真要再降写绝对音名 {note_name(p, self._dia(d1, p))}")
        m = self.pitch(d, acc, octave)
        return m, self.dia(d, acc, octave)

    def _dia(self, d1, midi): return dia_at(_LET.index(self.tonic[0]) + d1 - 1, midi)

    def dia(self, degree: int, acc: float = 0.0, octave: int = 0):
        """级数 → 自然音级序号（C0=0）。非七声编号的音阶按常用拼写推；周期不是八度的返回 None"""
        sc = self.scale
        if sc.period != 12: return None
        m = self.pitch(degree, acc, octave); t = _LET.index(self.tonic[0]); i = (int(degree) - 1) % sc.ndeg
        if sc.parent: return dia_at(t + i, m)
        base = m - acc * self.sharp
        return dia_at(t + _letter_step(sc, i), base)

    def dia_of(self, midi, chord=None):
        """只知道音高时推拼写：先按当前和弦的几度，再按本调"""
        if chord is not None:
            d = chord.dia_of(midi)
            if d is not None: return d
        if self.scale.period != 12: return None
        if self.scale.parent:
            d, acc, o = self.degree_of(midi); return self.dia(d, 0, o) if not acc else dia_at(_LET.index(self.tonic[0]) + d - 1, midi)
        r = (midi - self.tonic_pc) % 12
        i = min(range(len(self.scale.steps)), key=lambda j: abs((self.scale.steps[j] - r + 6) % 12 - 6))
        if abs((self.scale.steps[i] - r + 6) % 12 - 6) < 0.3: return dia_at(_LET.index(self.tonic[0]) + _letter_step(self.scale, i), midi)
        return dia_at(_LET.index(self.tonic[0]) + _PREF[round(r) % 12] - 1, midi)

    def degree_of(self, midi):
        """→ (degree 1..n, acc, octave)；key.pitch(*key.degree_of(m)) == m 恒成立"""
        sc, n = self.scale, self.scale.ndeg; u = self.sharp or 1.0
        rel = midi - 60.0 - self.tonic_pc
        o, r = divmod(rel, sc.period)
        o = int(o)
        if abs(r - sc.period) < 1e-6: o, r = o + 1, 0.0
        for st, l in zip(sc.steps, sc.labels):
            if not isinstance(l, int) and abs(st - r) < 1e-6: return l[0], l[1], o
        vals = sc.parent or sc.steps
        pref = (_PREFm if sc.minorish or sc.parent and sc.parent[1] < 1.6 else _PREF).get(round(r) % 12) if sc.parent else None
        best = min(((round(abs(r - v - sc.period * k), 6), 0 if d == pref else 1, abs(k), d, k, v)
                    for k in (0, 1) for d, v in enumerate(vals, 1)))
        _, _, _, d, k, v = best
        return d, round((r - v - sc.period * k) / u, 6) + 0.0, o + k

    def contains(self, midi, tol=0.01):
        r = (midi - self.tonic_pc - 60) % self.scale.period
        return any(min(abs(r - s), self.scale.period - abs(r - s)) <= tol for s in self.scale.steps)

    # —— 沿本调实有的音走
    def _bones(self):
        """移级时算一步的音：[(级, 半音)]；附加音（蓝调 b5、desh 的 #7）不算"""
        return [(l, s) for l, s in zip(self.scale.labels, self.scale.steps) if isinstance(l, int)]

    def shift(self, degree: int, steps: int) -> int:
        """级数沿本调实有的音移 steps 步：五声里 3 上一步是 5，6 上一步是 8（高八度主音）"""
        steps, n = int(steps), self.scale.ndeg; L = [l for l, _ in self._bones()]
        o, d = divmod(int(degree) - 1, n); d += 1
        if d in L: i = L.index(d)
        elif steps == 0: return int(degree)
        else: i = sum(l < d for l in L) - (1 if steps > 0 else 0)       # 夹在两音之间：往哪边走就先到哪边那个
        q, r = divmod(o * len(L) + i + steps, len(L))
        return q * n + L[r]

    def mirror(self, degree: int, axis: int) -> int:
        """以 axis 为镜面按步数对称（沿本调实有的音）"""
        L = [l for l, _ in self._bones()]; n = self.scale.ndeg

        def idx(x):
            o, d = divmod(int(x) - 1, n); return o * len(L) + sum(l < d + 1 for l in L)
        return self.shift(axis, idx(axis) - idx(degree))

    def _at(self, i):
        b = self._bones(); o, j = divmod(i, len(b))
        return round(60 + self.tonic_pc + self.scale.period * o + b[j][1], 6)

    def step(self, midi, n: int, keep=False) -> float:
        """沿音阶走 n 级。变化音按所属级数算（C 大调 F#：+1=G，-1=E）；落点总是音阶内的音。
        keep=True 时保留原来的升降（严格模进用）。n=0 原样返回。"""
        n = int(n)
        if n == 0: return float(midi)
        L = [l for l, _ in self._bones()]
        d, acc, o = self.degree_of(midi)
        if d in L and (self.scale.parent or abs(acc) < 1e-6):
            return round(self._at(o * len(L) + L.index(d) + n) + (acc * self.sharp if keep else 0.0), 6)
        i = math.floor((midi - 60 - self.tonic_pc) / self.scale.period) * len(L) - 1   # 夹在两音之间：往哪边走就先到哪边那个
        while self._at(i + 1) <= midi + 1e-6: i += 1
        return self._at(i + n if n > 0 else i + 1 + n)

    def pcs(self): return [_num((self.tonic_pc + s) % 12) for s in self.scale.steps]

    def snap(self, midi):
        """吸附到最近的音阶音（等距取低）"""
        sc = self.scale; o = math.floor((midi - 60 - self.tonic_pc) / sc.period)
        return min((round(60 + self.tonic_pc + s + sc.period * k, 6) for k in (o - 1, o, o + 1) for s in sc.steps), key=lambda p: (round(abs(p - midi), 6), p))

    def spell(self, midi, chord=None) -> str:
        """音高 → 音名：给了和弦先按和弦几度拼（C 大调 V7/ii 里 61 → C#4），再按本调"""
        d = self.dia_of(midi, chord)
        return note_name(midi, d) if d is not None and abs(midi - _dia_midi(d)) <= 2.01 else note_name(midi)

    def spell_degree(self, degree, acc=0.0, octave=0) -> str:
        """级数 → 音名：字母随级数，升降随记号（C 大调 #5 → G#4，不是 Ab4）"""
        return note_name(self.pitch(degree, acc, octave), self.dia(degree, acc, octave))

    def transpose(self, n) -> "Key":
        pc = (self.tonic_pc + n) % 12
        tn = _plain(pc, "b" in self.tonic or n % 12 in (1, 3, 8, 10))
        return Key(pc, self.scale, f"{tn} {_shown(self.declared, self.scale)}", tn, self.declared)

    def with_scale(self, name) -> "Key":
        sc = scale(name)
        return Key(self.tonic_pc, sc, f"{self.tonic} {_shown(name if not isinstance(name, Scale) else '', sc)}", self.tonic, str(name) if not isinstance(name, Scale) else sc.name)

    def major7(self):
        """罗马数字用的本调七级（相对主音半音）"""
        if "blues" in self.scale.name: return MAJOR
        return self.scale.parent or (MINOR if self.scale.minorish else MAJOR)

    def diatonic(self, degree, n=3) -> "Chord":
        """在音阶第 degree 级上按三度叠 n 个音（3=三和弦，4=七和弦）"""
        base = self.pitch(degree)
        iv = [round(self.pitch(degree + 2 * i) - base, 6) for i in range(n)]
        d = (degree - 1) % 7 + 1
        root = _spell(self.tonic, base % 12, d) if self.scale.parent else _plain(base % 12)
        q = _QNAME.get(tuple(iv), "{" + ",".join(f"{x:g}" for x in iv) + "}")
        c = Chord(base % 12, iv, None, root + q, "", tones=[(1 + 2 * i, x) for i, x in enumerate(iv)], key=self, local=self, root_dia=_LET.index(root[0]))
        c.roman = _roman_of(c, self); c.func = _func(c, self)
        return c

    def own_tuning(self):
        """自带律制的调（19edo、rast、slendro、纯律大调）里和弦该用的律：fn(midi, dia, key, chord)；十二平均的调返回 None。
        旋律级数已在本律上，和弦音吸附到同一张表，免得同名音两种音高；本调上下行里另有的音（rast 下行的 b7）不动。
        .snaps = 只有调内几个音的表：吸附只为和弦而设，级数的升降和绝对音名不许被它拉走（见 Song.tune）。十二个音的表是一套律制，音名就是它的键"""
        sc = self.scale
        if sc.even12: return None
        if re.fullmatch(r"\d+edo", sc.name): return tuning(sc.name)
        if sc.name in ("just_major", "just_minor"): return tuning("just")

        own = self.grammar.tones if self.grammar else ()

        def fit(midi, dia=None, key=None, chord=None):
            if any(abs((midi - self.tonic_pc - t + 6) % 12 - 6) < .01 for t in own): return float(midi)
            p = self.snap(midi); return p if abs(p - midi) <= 0.7 else float(midi)
        fit.snaps = len(sc.steps) != 12
        return fit


def _lab(l): return str(l) if isinstance(l, int) else {1.0: "#", -1.0: "b", 0.0: ""}[l[1]] + str(l[0])


def _dia_midi(d): return 12 * (d // 7 + 1) + MAJOR[d % 7]


@lru_cache(None)
def _edo_apotome(name):
    m = re.fullmatch(r"(\d+)edo", name)
    if not m: return 1.0
    N = int(m[1]); return (7 * round(N * math.log2(1.5)) - 4 * N) * 12 / N


def _letter_step(sc, i):
    """没有七声母调的音阶：第 i 个音（0 起）用离主音几个字母拼。等分律按五度链取升降最少的写法"""
    m = re.fullmatch(r"(\d+)edo", sc.name)
    if m:
        N = int(m[1]); V = round(N * math.log2(1.5)); ap = 7 * V - 4 * N
        pos = {g: (f * V) % N for g, f in enumerate((0, 2, 4, -1, 1, 3, 5))}       # 各字母离主音几个五度
        best = min(((abs(k), g != _PREF[round(i * 12 / N) % 12] - 1, g) for g in range(7) for k in range(-3, 4) if (pos[g] + k * ap - i) % N == 0), default=None)
        if best: return best[2]
    return _PREF[round(sc.steps[i]) % 12] - 1


_PENTA_WEST = {_norm(x) for x in "major pentatonic,pentatonic,pentatonic major,majpent,大调五声,五声,五声大调,五声音阶,egyptian,suspended pentatonic,埃及五声,man gong,blues minor pentatonic,scottish pentatonic,yo sen,minor pentatonic,pentatonic minor,minpent,小调五声,五声小调".split(",")}
_CN_DOC = {"gong": ("宫", (5,)), "shang": ("商", (5, 4)), "jue": ("角", (4, 6)), "zhi": ("徵", (4, 5)), "yu": ("羽", (5, 4))}


@lru_cache(None)
def _grammar(key):
    G = _modes.Grammar; sc = key.scale; n = sc.name; p = sc.parent; at = lambda *ds: tuple(p[d - 1] for d in ds)
    g = _modes.grammar(key) or next((t[n] for t in (_modes.RAGA, _modes.MAQAM, _modes.JAPAN) if n in t), None)
    if g: return g
    base, _, mode = n.rpartition("_")
    if mode in _CN_DOC and base in ("", "qingyue", "yayue", "yanyue"):
        if _norm(key.declared) in _PENTA_WEST: return None             # 欧美说的五声音阶不套宫调文法
        zh, sup = _CN_DOC[mode]; bone = SCALES[mode]; main = bone.steps; pian = tuple(s for s in sc.steps if s not in main)
        return G(key.declared or n, "中国", main, main, at(sup[0])[0], None, (0.0,), tuple(sorted((0.0,) + at(*sup))), pian, (), "", "",
                 f"{zh}调式：骨干五音，主音上方四、五度的正音作支持" + ("；偏音只作经过、辅助，不占强拍长音" if pian else "；没有偏音"))
    if n in ("kuyin", "huanyin"):
        main = at(1, 3, 4, 5, 7) if n == "kuyin" else at(1, 2, 4, 5, 6); pian = tuple(s for s in sc.steps if s not in main)
        return G(key.declared or n, "中国", main, main, at(4)[0], None, (0.0,), at(1, 4, 5), pian, (), "下行", "",
                 "徵为主音；特性音 3（简谱 7，偏低）与 7（简谱 4，偏高）要带腔地下滑，2、6 只经过" if n == "kuyin" else "徵为主音；3 与 7 只经过")
    fam, _, pt = n.partition("_"); pt = "manyura" if pt == "manyuro" else pt
    if (fam, pt) in _modes.PATHET:
        gong, weak = _modes.PATHET[fam, pt]; full = SCALES[fam].parent; deg = [l for l in sc.labels if isinstance(l, int)]
        main = tuple(full[d - 1] for d in deg); ex = tuple(full[l[0] - 1] for l in sc.labels if not isinstance(l, int))
        return G(key.declared or n, "甘美兰", main, main, full[gong[0] - 1], full[gong[1] - 1], tuple(full[d - 1] for d in gong), tuple(full[d - 1] for d in gong), ex, (), "", "",
                 f"大锣落在 {gong[0]}（次 {gong[1]}），乐节末拍避开 {weak}")
    return None


# ───────────────────────── (3) 和弦 ─────────────────────────
@dataclass
class Chord:
    root_pc: float | None            # N.C. 时为 None
    intervals: list                  # 从根音起的半音，升序，首项 0
    bass_pc: float | None = None     # 指定的低音；None = 根音
    symbol: str = ""                 # 绝对和弦名
    roman: str = ""
    note: str = ""                   # 没按字面理解的地方；验收单会列出
    tones: list = field(default_factory=list)   # [(几度, 半音)]，与 intervals 对应
    key: object = None
    kind: str = ""                   # ""/"aug6"/"N"/"set"/"nc"
    root_dia: int | None = None      # 根音字母 0–6（C=0）
    bass_dia: int | None = None      # 低音字母；没指定低音时同根音
    func: str = ""                   # 'T' 'S' 'D'，离调写 'D/ii' 'S/V'；认不出为 ""
    local: object = None             # 离调和弦所属的局部调（V7/ii → ii 的调），否则同 key

    def __post_init__(self):
        if self.bass_dia is None: self.bass_dia = self.root_dia

    def pcs(self):
        """升序不重复的音级类（含指定低音）"""
        if self.root_pc is None: return []
        s = {_num((self.root_pc + i) % 12) for i in self.intervals}
        if self.bass_pc is not None: s.add(_num(self.bass_pc % 12))
        return sorted(s)

    def degree(self, d):
        """和弦的几度音 → 半音（9 与 2 视同）；没有返回 None"""
        for a, b in self.tones:
            if a == d: return b
        for a, b in self.tones:
            if (a % 7) == (d % 7) and self.kind != "set": return b
        return None

    def member(self, d):
        """几度音 → 相对根音的半音，没有就 None。挂留（与省三音的 11）里 3 取被挂的那个音；8 = 高八度根音；
        9 11 13 与 2 4 6 互通（差八度）；alt 里 5 取 b13（=#5）"""
        d = int(d)
        if self.root_pc is None: return None
        if d in (1, 8): return 0 if d == 1 else 12
        t = {}
        for a, b in self.tones: t.setdefault(a, b)
        if self.kind == "set": return None
        if d in t: return t[d]
        if d == 3: return t.get(4, t.get(2, t[11] - 12 if 11 in t else None))
        if d in (9, 11, 13): return t[d - 7] + 12 if d - 7 in t else None
        if d in (2, 4, 6): return t[d + 7] - 12 if d + 7 in t else None
        if d == 5 and 7 in t and 13 in t and t[13] == 20: return 8
        return None

    def letter(self, d):
        """几度音的字母 0–6"""
        return None if self.root_dia is None else (self.root_dia + int(d) - 1) % 7

    def dia_of(self, midi):
        """和弦音（含指定低音）→ 自然音级序号；不是和弦音返回 None"""
        if self.root_pc is None or self.root_dia is None or self.kind == "set": return None
        r = (midi - self.root_pc) % 12
        for d, iv in self.tones:
            if abs((iv - r + 6) % 12 - 6) < 0.35: return dia_at(self.letter(d), midi)
        if self.bass_pc is not None and abs((midi - self.bass_pc + 6) % 12 - 6) < 0.35: return dia_at(self.bass_dia, midi)
        return None

    def bass(self): return self.root_pc if self.bass_pc is None else self.bass_pc

    @property
    def quality(self):
        """maj min dom maj7 min7 minmaj hdim dim dim7 aug sus power；音级集与 N.C. 为 "" """
        if self.root_pc is None or self.kind == "set": return ""
        t = {}
        for a, b in self.tones: t.setdefault(a, b)
        th, f, s = t.get(3), t.get(5, 7), t.get(7)
        if self.kind == "aug6": return "aug6"
        if th is None: return "power" if not ({2, 4, 11} & set(t)) and s is None else "sus" if {2, 4, 11} & set(t) else "dom" if s == 10 else "maj7"
        if th >= 3.6: return "dom" if s == 10 else "maj7" if s == 11 else "aug" if f == 8 else "maj"
        if f == 6: return {10: "hdim", 9: "dim7"}.get(s, "dim")
        return {10: "min7", 11: "minmaj"}.get(s, "min")

    @property
    def leading(self):
        """这个和弦里要上行半音的导音的音级类；没有返回 None（属、导和弦，按局部调算）"""
        if self.root_pc is None or not self.func.startswith("D") or self.quality not in ("maj", "dom", "aug", "dim", "dim7", "hdim"): return None
        r = self.root_pc
        if self.quality in ("maj", "dom", "aug"):
            if self.func == "D" and self.local is not None and round(r - self.local.tonic_pc) % 12 != 7: return None      # 三全音代理、小调的 VII
            return _num((r + 4) % 12)
        return _num(r % 12)


_QNAME = {(0, 4, 7): "", (0, 3, 7): "m", (0, 3, 6): "dim", (0, 4, 8): "aug", (0, 4, 6): "(b5)", (0, 4, 7, 11): "maj7", (0, 3, 7, 10): "m7",
          (0, 4, 7, 10): "7", (0, 3, 6, 10): "m7b5", (0, 3, 6, 9): "dim7", (0, 3, 7, 11): "mmaj7", (0, 4, 8, 11): "maj7#5", (0, 4, 8, 10): "7#5",
          (0, 4, 7, 10, 14): "9", (0, 4, 7, 11, 14): "maj9", (0, 3, 7, 10, 14): "m9"}
_RNUM = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7}
_ROM = r"([b#n♮]*)(VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)"
_CHROM = ("I", "bII", "II", "bIII", "III", "IV", "#IV", "V", "bVI", "VI", "bVII", "VII")
_NATIV = {2: 2, 4: 5, 6: 9, 9: 14, 11: 17, 13: 21}
# 供报错时找相近写法
SUFFIXES = ["", "m", "5", "6", "69", "7", "9", "11", "13", "maj7", "maj9", "maj13", "maj7#11", "maj7#5", "m6", "m69", "m7", "m9", "m11", "m13", "mmaj7", "mmaj9",
            "m7b5", "o", "o7", "ø7", "dim", "dim7", "aug", "+", "+7", "sus2", "sus4", "7sus4", "9sus4", "13sus4", "7susb9", "7b9", "7#9", "7b5", "7#5", "7b13", "7#11",
            "13b9", "13#11", "7alt", "add6", "add9", "madd9", "add11", "add#11", "7b9b13", "7b9#9", "7#9#5", "6/9", "64", "65", "43", "42"]


def _quality(s, lower, tok, head, roman):
    """后缀 → (tones, 古典数字低音度数|None, notes)"""
    s = re.sub(r"\(([^()]*)\)", lambda m: "".join("add" + x.strip() if x.strip() in ("9", "11", "13") else x for x in re.split(r"[,，]", m[1])) if m.start() else m[1], s)
    s = s.replace("(", "").replace(")", "").replace("Maj", "maj").replace("Min", "min").replace(",", "").replace(" ", "").replace("°", "o").replace("º", "o").replace("△", "Δ").replace("−", "-").replace("–", "-")
    full = s
    t = {1: 0, 3: 3 if lower else 4, 5: 7}
    ext, notes = [], []
    maj7 = dim = hd = base = False
    fig = None

    def eat(rx):
        nonlocal s
        m = re.match(rx, s)
        if m: s = s[m.end():]
        return m

    def bad(why=""):
        i = len(full) - len(s)
        near = _closest(full, {_norm(x) or "": x for x in SUFFIXES if x and (roman or x not in ("64", "65", "43", "42", "add6")) and not (roman and x in ("6", "m6"))}, 3)
        raise TheoryError(f"和弦 '{tok}'：'{head}' 后面第 {i + 1} 个字符起 '{s}' 认不出{('，' + why) if why else ''}。最接近的合法写法：{'、'.join(head + x for x in near) or head}")

    def six():
        raise TheoryError(f"和弦 '{tok}'：罗马数字后面裸的 6 有两种读法。第一转位写 {head}{full.split('6')[0]}/3，加六和弦写 {head}{full.split('6')[0]}add6（第一转位的七和弦写 65）")

    if eat(r"maj|ma(?=\d)|M"): base, maj7 = True, True
    elif eat(r"Δ"):
        base, maj7 = True, True
        if not re.match(r"\d", s): s = "7" + s
    elif eat(r"min|mi(?!n)|m|-(?!5)"):
        base = True; t[3] = 3
        if eat(r"(maj|ma|M|Δ)(?=7|9|11|13)"): maj7 = True
        elif eat(r"Δ"): maj7 = True; s = "7" + s
    elif eat(r"dim|o(?!mit)"): base = dim = True; t[3], t[5] = 3, 6
    elif eat(r"ø|hdim"): base = hd = True; t[3], t[5] = 3, 6
    elif eat(r"aug|\+"): base = True; t[3], t[5] = 4, 8
    m = eat(r"13|11|69|65|64|43|42|7|9|6|5|2|4")
    sev = None
    if m:
        n = m[0]
        if n in ("65", "64", "43", "42"):
            if not roman: s = n + s; bad("古典数字低音只用于罗马数字；绝对和弦写 C/E 这样")
            fig = {"65": 3, "64": 5, "43": 5, "42": 7}[n]
            n = "7" if n != "64" else ""
        if n in ("2", "4"): s = n + s; bad("要写 sus2 / sus4 或 add9 / add11")
        if n == "5":
            if base or lower and not roman: s = n + s; bad("五度和弦直接写根音加 5")
            del t[3]
        if n in ("6", "69"):
            if n == "6" and roman: six()
            t[6] = 9
            if n == "69": t[9] = 14
        if n in ("7", "9", "11", "13"): sev = 11 if maj7 else 9 if dim else 10
        if n in ("9", "11", "13"): t[9] = 14
        if n == "11":
            t[11] = 17
            if t[3] == 4: del t[3]; notes.append("11 和弦省略大三度音")
        if n == "13":
            t[13] = 21
            if t[3] == 3: t[11] = 17
    elif hd: sev = 10
    if sev: t[7] = sev
    altd = set()
    while s:
        if eat(r"(maj|M|Δ)7") or (7 in t and eat(r"M")): t[7] = 11
        elif (m := eat(r"sus(9|13)")):
            t.pop(3, None); t[4] = 5; t[7] = 10; t[9] = 14
            if m[1] == "13": t[13] = 21
        elif (m := eat(r"sus(24|2|4)?")):
            t.pop(3, None); k = m[1] or "4"
            if "2" in k: t[2] = 2
            if "4" in k: t.pop(11, None); t[4] = 5
        elif (m := eat(r"add([b#]?)(13|11|9|6|4|2)")):
            d = int(m[2]); ext.append((d, _NATIV[d] + (m[1] == "#") - (m[1] == "b")))
        elif eat(r"alt"):
            t.pop(5, None); t.pop(9, None); t[7] = 10; ext += [(9, 13), (9, 15), (13, 20)]; notes.append("alt = b9 #9 b13（#5），还可加 #11（b5）")
        elif (m := eat(r"(?:no|omit)(\d+)")):
            d = int(m[1])
            if d not in t: s = m[0] + s; bad(f"和弦里没有 {d} 度音可省")
            del t[d]
        elif (m := eat(r"([b#+\-])(13|11|9|6|5)")):
            d, a = int(m[2]), 1 if m[1] in "#+" else -1
            if d == 5:
                if 5 in altd: ext.append((5, 7 + a))
                else: t[5] = 7 + a
            else:
                if d not in altd: t.pop(d, None)
                ext.append((d, _NATIV[d] + a))
                if 7 not in t and d > 6 and not altd: notes.append(f"没写 7，读作三和弦加 {m[1]}{d}；属七加 {m[1]}{d} 写 7{m[1]}{d}")
            altd.add(d)
        elif 7 in t and eat(r"aug|\+"): t[5] = 8
        else: bad()
    tones = sorted(set(list(t.items()) + ext), key=lambda x: x[1])
    return tones, fig, notes


def _roman_of(c, key):
    if c.root_pc is None: return "N.C."
    rel = (c.root_pc - key.tonic_pc) % 12
    i = round(rel) % 12
    n = _CHROM[i]
    iv = [x for _, x in c.tones] or c.intervals
    q = _QNAME.get(tuple(iv))
    mn = 3 in iv and 4 not in iv
    if key.scale.minorish and i in (4, 9, 11) and not (mn and 6 in iv and 7 not in iv): n = "n" + n        # 小调里不带记号的 III VI VII 是降级
    if mn: n = n.replace("I", "i").replace("V", "v")
    if q is None:
        m = re.match(r"[A-G](?:#|b)*(?:[+-]\d+c)?([^/]*)", c.symbol); q = m[1] if m else ""
    if mn: q = {"dim": "o", "dim7": "o7", "m7b5": "ø7"}.get(q, re.sub(r"^m(?!aj)", "", q))
    if q[:1] == "6" and q[:2] != "69": q = "add" + q
    return n + {"aug": "+"}.get(q, q) + (f"{(rel - round(rel)) * 100:+.0f}c" if abs(rel - round(rel)) > 0.01 else "")


def _func(c, key, applied=""):
    """功能：T S D；离调 'D/x' 'S/x'。调性功能只对大小调类有意义，用法见各语汇规则"""
    if c.root_pc is None or c.kind == "set": return ""
    if c.kind in ("aug6", "N"): return "S" + applied
    rel = round(c.root_pc - key.tonic_pc) % 12; q = c.quality; mn = key.scale.minorish
    if applied: return ("S" if rel in (2, 5) and not c.roman.startswith("sub") else "D") + applied
    if c.bass_pc is not None and round(c.bass_pc - key.tonic_pc) % 12 == 7 and rel in (2, 5): return "D"        # Dm7/G、F/G = 挂留的属
    if rel == 7: return "D"
    if rel == 11: return "D/iii" if q in ("maj", "dom") else "D"
    if q in ("dim7", "dim") and not (rel == 2 and mn):                     # 根音是某级的导音
        t = {1: "ii", 3: "iii", 6: "V", 8: "vi", 4: "IV", 9: "bVII", 0: "bII", 2: "bIII", 5: "bV", 10: "VII"}.get(rel)
        if rel in (1, 6, 8, 4) or rel == 3 and not mn: return "D/" + t
    if q == "dom" and rel == 1: return "D"                                  # 三全音代理
    if rel == 0: return "T"
    if q in ("maj", "dom") and rel in (2, 4, 9) and not (rel == 2 and key.scale.name == "lydian"): return "D/" + {2: "V", 4: "vi", 9: "ii"}[rel]
    if rel == 10: return ("D/III" if q == "dom" else "D") if mn else "S"
    if rel in (3, 4, 9): return "T"
    if rel == 8: return "T" if mn else "S"
    if rel in (1, 2, 5, 6): return "S"
    return ""


_AUG = {"It6": [(1, 0), (3, 4), (6, 10)], "Ger6": [(1, 0), (3, 4), (5, 7), (6, 10)], "Fr6": [(1, 0), (3, 4), (4, 6), (6, 10)]}


def parse_chord(tok, key) -> Chord:
    if isinstance(tok, Chord): return tok
    key = Key.parse(key)
    raw = str(tok).strip()
    s = raw.replace("♭", "b").replace("♯", "#").replace("♮", "n").replace("／", "/")
    if s.upper() in ("N.C.", "NC", "N.C"): return Chord(None, [], None, "N.C.", "N.C.", kind="nc", key=key, local=key)
    m = re.fullmatch(r"(?:T(\d+))?\{([^}]*)\}", s)
    if m:
        try: v = [float({"t": 10, "e": 11, "T": 10, "E": 11}.get(x, x)) + int(m[1] or 0) for x in re.split(r"[,\s]+", m[2].strip())]
        except ValueError: raise TheoryError(f"音级集 '{raw}'：花括号里要是 0–11 的数（0=C，T/E=10/11），用逗号隔开，如 {{0,1,4,6}}") from None
        iv = sorted({_num((x - v[0]) % 12) for x in v})
        return Chord(v[0] % 12, iv, None, raw, raw, tones=[(0, x) for x in iv], key=key, kind="set", local=key)
    s = re.sub(r"6/9(?!\d)", "69", s)
    if (m := re.match(_ROM + r"(ø|o|°)?6/5$", s)): raise TheoryError(f"和弦 '{raw}'：第一转位七和弦写 {m[1]}{m[2]}{m[3] or ''}65")
    parts = s.split("/")
    head = parts[0]
    am6 = re.fullmatch(r"(It|Ger|Fr)\+?(?:6|65|43)", head); nap = re.fullmatch(r"N(6?)", head); sub = re.fullmatch(r"subV(7.*|9.*|13.*)?", head)
    rm = None if (am6 or nap or sub) else re.match(_ROM, head)
    roman = bool(am6 or nap or sub or rm)
    sec, bass_tok = [], None
    for p in parts[1:]:
        if roman and p in ("N", "N6") and bass_tok is None: sec.append("bII")
        elif roman and re.match(_ROM, p) and bass_tok is None: sec.append(p)
        elif bass_tok is None and p: bass_tok = p
        else: raise TheoryError(f"和弦 '{raw}'：斜线后 '{p}' 多余或为空；写法 V7/V、I/3、C/E、IV/^5、V7/V/3")
    if sec and rm and (rm[1] or rm[2] not in ("V", "vii", "ii") or (rm[2] == "ii" and len(sec) > 1)):
        t = sec[0]; d = _RNUM.get(re.match(_ROM, t)[2].upper())
        raise TheoryError(f"和弦 '{raw}'：两边都是罗马数字读作离调，只允许 V、vii、ii、subV、N、增六作分子。要 {head} 和弦、低音放在调的第 {d} 级写 {head}/^{d}；低音放在本和弦的几度写 {head}/3 {head}/5")
    k, notes = key, []
    for p in reversed(sec):
        c = parse_chord(p, k); mn = c.degree(3) == 3
        tn = re.match(_NOTE_RE, c.symbol); tn = tn[1] + tn[2]
        k = Key(c.root_pc, SCALES["minor" if mn else "major"], f"{tn} {'minor' if mn else 'major'}", tn)
    applied = "/" + "/".join(re.match(_ROM, p)[0] for p in sec) if sec else ""
    fig, kind = None, ""
    if am6:
        n = am6[1] + "6"; kind = "aug6"; root = (k.tonic_pc + 8) % 12; tones = _AUG[n]; rname = _spell(k.tonic, root, 6)
        sym = rname + {"It6": "7no5", "Ger6": "7", "Fr6": "7b5"}[n]
        notes.append(f"增六和弦：低音 {rname} 下行、{_spell(k.tonic, (root + 10) % 12, 4)}（增六度）上行，反向到 {_spell(k.tonic, (k.tonic_pc + 7) % 12, 5)}")
    elif nap:
        kind = "N"; root = (k.tonic_pc + 1) % 12; tones = [(1, 0), (3, 4), (5, 7)]; sym = rname = _spell(k.tonic, root, 2)
        notes.append("那不勒斯和弦 = bII" + ("/3" if nap[1] else ""))
        if nap[1] and not bass_tok: bass_tok = "3"
    elif sub:
        root = (k.tonic_pc + 1) % 12; rname = _spell(k.tonic, root, 2); tones, _, nt = _quality(sub[1] or "7", False, raw, "subV", True); notes += nt
        sym = rname + (sub[1] or "7"); notes.append(f"三全音代理：{sym} 半音下行到 {k.tonic}")
    elif rm:
        acc, num = rm[1], rm[2]
        lower, deg = num.islower(), _RNUM[num.upper()]
        q = head[rm.end():]
        tones, fig, nt = _quality(q, lower, raw, rm[0], True)
        notes += nt
        own = k.major7()[deg - 1]; maj = MAJOR[deg - 1]
        isdim = dict((a, b) for a, b in tones).get(5) == 6 and dict(tones).get(3) == 3
        rel = maj + acc.count("#") - acc.count("b")
        if k.scale.minorish and deg in (3, 6, 7):
            if not acc and not isdim:
                rel = MINOR[deg - 1]
                if abs(own - rel) > 0.4: notes.append(f"{num} 取自然小调的 {deg} 级 {_spell(k.tonic, (k.tonic_pc + rel) % 12, deg)}（和弦记号不随{k.scale.name}改变）；要升高的那级写 n{num}")
            elif acc == "#":
                rel = maj; notes.append(f"小调里 #{num} 取升高的 {deg} 级（= 大调的 {deg} 级 {_spell(k.tonic, (k.tonic_pc + maj) % 12, deg)}）")
        elif k.scale.minorish and deg == 2 and not acc and lower and not isdim and not sec and k.major7()[5] < 8.4:
            notes.append(f"小调的调内二级是 {num}o / {num}ø7；这里照写成小三和弦，五音 {_spell(k.tonic, (k.tonic_pc + 9) % 12, 6)} 是升六级")
        elif not acc and 0.4 < abs(own - maj) < 0.9:
            notes.append(f"{num} 按大调的 {deg} 级取根音；{k.scale.name} 自身的 {deg} 级是中立音，要用调内和弦请 key.diatonic({deg})")
        elif not acc and abs(own - maj) > 0.4 and not k.scale.minorish:
            notes.append(f"{num} 按大调的 {deg} 级取根音；{k.scale.name} 自身的 {deg} 级要写 {'b' if own < maj else '#'}{num}")
        if deg == 7 and lower and not acc and not isdim and (not k.scale.minorish and own > 10.5 or sec):
            notes.append(f"调内七级是 {num}o / {num}ø7；这里照写成小三和弦，五音是 {_spell(k.tonic, (k.tonic_pc + rel + 7) % 12, 4)}")
        root = (k.tonic_pc + rel) % 12
        rname = _spell(k.tonic, root, deg)
        if lower and not re.match(r"o(?!mit)|°|º|dim|ø|hdim|m(?!aj)|-|\+|aug|5", q): q = "m" + q
        q = re.sub(r"^(o(?!mit)|°|º)", "dim", q)
        if fig:
            if 7 in dict(tones) and deg in (1, 4) and not lower and not sec and dict(tones)[7] == 10 and not k.scale.minorish and "blues" not in k.scale.name:
                notes.append(f"{num}7 是属七（等于 V7/{ {1: 'IV', 4: 'bVII'}[deg]}）；要调内大七和弦的这个转位写 {num}maj7/{fig}")
            q = re.sub("64", "", re.sub("65|43|42", "7", q))
        sym = rname + q
    else:
        am = re.match(r"([A-G])((?:#|b)*)", head)
        if not am:
            near = _closest(raw, {_norm(x): x for x in ("Imaj7", "ii7", "V7", "vi", "IV", "bVII", "viio7", "viiø7", "N6", "It6", "Ger6", "Fr6", "subV7", "N.C.", "Am7", "Cmaj7", "Dm9", "G7", "C")}, 4)
            hint = "（音名用大写）" if re.match(r"[a-g]", head) else ""
            raise TheoryError(f"和弦 '{raw}'：开头认不出{hint}；要是罗马数字 I–VII / i–vii（可加 b #）、音名 A–G、N6/It6/Ger6/Fr6、subV7、N.C. 或 {{0,1,4}}。最接近：{'、'.join(near) or 'I、V7、Am7'}")
        rname = am[0]
        tones, _, nt = _quality(head[am.end():], False, raw, rname, False)
        notes += nt
        if am[2] and head[am.end():] == "5": notes.append(f"读作根音 {rname} 的五度和弦；要 {am[1]} 和弦加变化五音写 {am[1]}({am[2]}5)")
        root = (_NAT[am[1]] + _accval(am[2])) % 12
        sym = head
    ivs = [_num(x) for _, x in tones]
    rd = _LET.index(rname[0])
    c = Chord(float(root), ivs, None, sym, raw if roman else "", "", list(tones), key, kind, rd, None, "", k)
    if fig and not bass_tok: bass_tok = str(fig)
    if bass_tok:
        if bass_tok == "1": raise TheoryError(f"和弦 '{raw}'：/1 就是本和弦的根音，等于没写。要主音作低音写 {head}/^1，要原位就去掉 /1")
        if (m := re.fullmatch(r"\^([b#]?)(\d+)", bass_tok)):
            d = int(m[2]); a = (m[1] == "#") - (m[1] == "b")
            if not 1 <= d <= 7: raise TheoryError(f"和弦 '{raw}'：/^ 后面是调的级数，要在 1..7")
            p = key.pitch(d, a); c.bass_pc = p % 12; bn = _spell(key.tonic, c.bass_pc, d)
        elif (m := re.fullmatch(r"([b#]?)(\d+)", bass_tok)):
            d = int(m[2]); iv = c.member(d) if not m[1] else None
            if iv is None:
                if not 1 <= d <= 13: raise TheoryError(f"和弦 '{raw}'：低音度数 {d} 要在 1..13")
                iv = MAJOR[(d - 1) % 7] + (m[1] == "#") - (m[1] == "b")
                if not m[1]:
                    g = (rd + d - 1 - _LET.index(k.tonic[0])) % 7; own = (k.tonic_pc + k.major7()[g] - root) % 12
                    if abs((own - iv + 6) % 12 - 6) <= 1.01: iv = own
                notes.append(f"低音的 {bass_tok} 度不是和弦音，取{'调内的' if not m[1] else ''} {_spell(rname[0], (root + iv) % 12, (d - 1) % 7 + 1)}")
            c.bass_pc = (root + iv) % 12
            bn = _spell(rname[0], c.bass_pc, (d - 1) % 7 + 1)
        elif (m := re.fullmatch(r"([A-G])((?:#|b)*)", bass_tok)):
            c.bass_pc = float((_NAT[m[1]] + _accval(m[2])) % 12); bn = bass_tok
        else: raise TheoryError(f"和弦 '{raw}'：斜线后 '{bass_tok}' 认不出；可写 本和弦几度（3 5 7）、调的级数（^5）、音名（E、Bb）或罗马数字（V、ii）")
        c.bass_pc = _num(c.bass_pc)
        if abs(c.bass_pc - c.root_pc) < 1e-6: c.bass_pc = None
        else: c.symbol += "/" + bn; c.bass_dia = _LET.index(bn[0])
    if not roman: c.roman = _roman_of(c, key) + (f"/{bn}" if c.bass_pc is not None else "")
    c.note = "；".join(notes)
    c.func = _func(c, k, applied)
    return c


def parse_progression(text, key):
    """"ii7 V7 | Imaj7" → [Chord,...]（竖线与延续号 - 只作分隔；% 重复上一小节）"""
    out, last = [], []
    for bar in re.split(r"\|+", text.strip()):
        toks = [t for t in re.split(r"[\s–—→]+|-(?=[b#]*[IVivA-GN])", bar.strip()) if t and t != "-"]
        if not toks: continue
        cur = last if toks == ["%"] else [parse_chord(t, key) for t in toks]
        out += cur; last = cur
    return out


# ───────────────────────── (4) 配置 ─────────────────────────
VOICINGS = {
    "close": "密集排列，各转位都可；顶上两声不隔半音", "open": "开放排列：密集的第二音移高八度", "drop2": "四音密集，从上数第 2 音落低八度", "drop3": "同上，第 3 音", "drop24": "同上，第 2、4 音",
    "shell": "根 3 7 或 根 7 3，写明的延伸音加在上面；三和弦为 1 3 5", "rootless": "无根音 3-5-7-9 / 7-9-3-5；写了 13 #11 b13 就代 5；调外的 9 用根音代。另要有低音奏根音",
    "quartal": "四度叠置：必含三、七音，不碰避免音（小七为 1 4 b7 b3，大七为 7 3 6 9，属七为 b7 3 13 9）；减七叠不出时同 rootless", "so_what": "三个四度加一个大三度：小七 1 4 b7 b3 5，大七 3 6 9 5 7；只用于小七、大七、挂四",
    "spread": "低音 1-5 或 1-7，中间空开，上方三声含三、七音与延伸音", "power": "根五八", "triad": "只取 1 3 5 密集", "block": "锁手：四音密集，最高声再低八度重复一次",
    "cluster": "真音簇：和弦音阶里连续几音，相邻不超过大二度", "upper": "左手 3、7，右手叠一个含延伸音的大/小三和弦；可指定 upper:II upper:bVI upper:bII 等（相对和弦根音）；减七等没有可叠的三和弦时同 rootless"}
_CLASSICAL = {"close", "open", "spread", "triad"}
_LIL = {0: 0, 1: 52, 2: 51, 3: 48, 4: 46, 5: 46, 6: 47, 7: 34, 8: 43, 9: 41, 10: 41, 11: 41, 12: 0, 13: 40, 14: 39, 15: 36, 16: 34}   # 低音区间距下限（该音程的下方音不得低于）
_JAZZ = {"rootless", "quartal", "so_what", "upper", "cluster"}
_FIXED = _JAZZ | {"drop2", "drop3", "drop24", "block"}


def _low_ok(ps):
    return all(ps[i] >= _LIL.get(int(round(ps[i + 1] - ps[i])), 0) for i in range(len(ps) - 1))


def _spread_low(ps, hi):
    ps = sorted(ps)
    for _ in range(8):
        for i in range(len(ps) - 1):
            d = ps[i + 1] - ps[i]
            if ps[i] < _LIL.get(int(round(d)), 0):
                if ps[i + 1] + 12 > hi or any(abs(ps[i + 1] + 12 - q) < 0.1 for q in ps): return None
                ps[i + 1] += 12; ps.sort(); break
        else: return ps
    return None


def _low3(c): return c.member(3)                  # 三音；挂留时为被挂的音


def _tones(c):
    """排列时用的音：alt 记号不全弹，取 #9 b13（#5），略去 b9"""
    return [t for t in c.tones if t != (9, 13)] if "alt" in c.symbol else c.tones


def _named(c):
    """写明的延伸与变化音（9 11 13 类与变化五音）：[(几度, 半音)]。13 自带的 9、11 不算写明"""
    m = re.match(r"[A-G](?:#|b)*([^/]*)", c.symbol); q = m[1] if m else ""
    out = []
    for d, iv in _tones(c):
        if d in (9, 11, 13) and (iv != {9: 14, 11: 17, 13: 21}[d] or re.search(rf"(?<!\d){d}", q) or "alt" in q): out.append((d, iv))
        elif d == 9 and iv == 14 and "69" in q: out.append((d, iv))
        elif d == 5 and iv != 7: out.append((d, iv))
    if any(d == 11 and iv == 17 for d, iv in out) and c.degree(3) is None: out = [x for x in out if x != (11, 17)]      # C11 里 11 已经当三音用
    return out


def _sev(c):
    t = {}
    for a, b in c.tones: t.setdefault(a, b)
    return t.get(7, t.get(6))


def _keyset(c):
    """本调音级（相对根音）"""
    return {round((p - c.root_pc) % 12) % 12 for p in c.key.pcs()} if c.key is not None else set()


def tensions(c):
    """和弦可用的延伸音与避免音（相对根音 0..11）：(可用, 避免)。写明的一定可用；其余取调内、又不在和弦音上方半音的；
    小七和弦的 13 是避免音（它是下一个属和弦的三音），多利亚的主和弦除外；属和弦的 b9 b13 可用"""
    ch = {round(i) % 12 for i in c.intervals}; q = c.quality; K = _keyset(c)
    named = {round(iv) % 12 for _, iv in _named(c)}; ok, no = set(named), set()
    third = c.degree(3)
    if q == "dom" and c.key is not None and round(c.root_pc - c.key.tonic_pc) % 12 in (1, 3, 6, 8, 10): K = {0, 2, 4, 6, 7, 9, 10}      # 三全音代理、后门属：利底亚属，不按调内音找
    for r in sorted(K - ch):
        clash = any((r - x) % 12 == 1 for x in ch)
        if r in (10, 11) and _sev(c) is not None or r == 7 and c.member(5) not in (None, 7) or r in (3, 4) and third is not None and not (q == "dom" and r == 3): no.add(r); continue      # 同一级的另一形
        if q == "dom":
            if r == 5 and third is not None or r in (11, 7) or r == 0: no.add(r); continue
            if r in (1, 3) and 2 in ch or r == 2 and ch & {1, 3} or r == 8 and (9 in ch) or r == 9 and (8 in ch) or r == 3 and 1 not in ch and 1 not in K: continue
            ok.add(r); continue
        if q == "min7" and r == 9 and not (c.key.scale.name in ("dorian", "melodic_minor") and round(c.root_pc - c.key.tonic_pc) % 12 == 0): no.add(r); continue
        if q == "sus" and r in (3, 4): no.add(r); continue
        if q in ("hdim", "dim") and r in (1, 7, 11, 4): no.add(r); continue
        if q == "dim7": continue
        (no if clash else ok).add(r)
    return tuple(sorted(ok)), tuple(sorted(no))


def _clash(ps, c, style="close"):
    """行家不会这样摆的地方：返回罚分，≥100 = 不许。ps 为相对根音的半音（升序）"""
    if c.kind == "set" or style == "cluster": return 0.0
    P = 0.0; ps = sorted(ps); dom = c.quality in ("dom", "aug6") or c.quality == "sus" and _sev(c) == 10
    maj3 = c.degree(3) is not None and round(c.degree(3)) == 4; n9 = {round(iv) % 12 for d, iv in c.tones if d == 9}
    for i, x in enumerate(ps):
        for y in ps[i + 1:]:
            d = round(y - x)
            if d in (13, 25) and not (dom and round(x) % 12 == 0 and round(y) % 12 == 1): P += 100      # 小九度：只许属和弦的 b9 在根音上面
            if maj3 and 3 in n9 and round(x) % 12 == 3 and round(y) % 12 == 4 and d < 12: P += 100        # #9 压在三音下面
    if len(ps) >= 3 and round(ps[-1] - ps[-2]) == 1: P += 100                                       # 顶上两声隔半音
    if dom and any(round(x) % 12 == 1 for x in ps):                                                 # b9 要在根音上面
        r0 = [x for x in ps if round(x) % 12 == 0]; P += 8 if r0 and min(x for x in ps if round(x) % 12 == 1) < r0[0] else 0
    P += 2.5 * sum(round(b - a) == 1 for a, b in zip(ps, ps[1:]))
    if style in _JAZZ or len(c.tones) > 4: P += 3 * max(0, sum(round(b - a) <= 2 for a, b in zip(ps, ps[1:])) - 1)
    return P


def _priority(c):
    """去掉音时的保留顺序：三音、七音、变化五音、写明的延伸音、根音、自带的延伸音、纯五度"""
    nm = _named(c)

    def k(t):
        d, iv = t
        if d == 3 or (c.degree(3) is None and (d == 4 or d == 2 and not any(a == 4 for a, _ in c.tones) or d == 11 and not any(a in (2, 4) for a, _ in c.tones))): return 0
        if d in (7, 6): return 1
        if t in nm: return 2 - 0.01 * d
        if d == 1: return 3
        if d == 5: return 5
        return 4 - 0.01 * iv
    return sorted(_tones(c), key=k)


def _reduce(c, n=None):
    """选哪几个音：n 个；不给 n 时五个音以上、或有 b13 #11 时省纯五度"""
    pr = _priority(c)
    if n: pr = pr[:n]
    elif len(pr) > 5 or any(t in ((13, 20), (11, 18)) for t in pr): pr = [t for t in pr if t != (5, 7)]
    return sorted(iv for _, iv in pr)


def _four(c):
    """四音排列用的四个音：1 3 5 7，写明的 9 类代根音，写明的 11、13 类代五音；三、七音与写明的音都不丢"""
    t3, t7, nm = _low3(c), _sev(c), _named(c)
    if t7 is None:                                           # 三和弦：加 9 就用它，否则重复根音
        s = [0, t3, c.member(5) if c.member(5) is not None else 7] + [iv for d, iv in c.tones if d in (9, 11, 13, 2, 6) and iv != t3]
        return sorted({x % 12 for x in s if x is not None})[:5]
    a = [iv for d, iv in nm if d == 9]; b = [iv for d, iv in nm if d in (11, 13, 5)]
    if len(a) > 1: a = [15] if any(iv == 20 for _, iv in nm) else a      # alt：3 b7 #9 b13
    if len(b) > 1 and any(d == 13 for d, _ in nm): b = [iv for d, iv in nm if d in (13, 11) and iv != 17] or b
    f = c.member(5)
    s = [t3, t7] + (a or [0]) + (b or ([f] if f is not None else [0]))
    return sorted({round(x % 12, 3) for x in s if x is not None})


def _rots(pcs, n):
    """密集排列各转位（从 0..11 起的半音），不足 n 往上重复"""
    p = sorted({round(x % 12, 3) for x in pcs}); L = len(p)
    return [[p[(i + j) % L] + 12 * ((i + j) // L) for j in range(n)] for i in range(L)]


def _good(c, shapes, style):
    """只留行家会用的摆法；一个都不合格时才留最轻的"""
    sc = [(_clash(s, c, style), s) for s in shapes]
    if not sc: return []
    ok = [(p, s) for p, s in sc if p < 100]
    return ok or [min(sc, key=lambda x: x[0])]


def _above(low, pcs):
    """把一组音级（相对根音）叠在 low 之上，各种起始音都试；每个转位从第一个高于 low 的位置放起"""
    out = []
    for r in _rots(pcs, len({round(x % 12, 3) for x in pcs})):
        k = 0
        while r[0] + 12 * k <= low: k += 1
        out.append([x + 12 * k for x in r])
    return out


def _shapes(c, style, n, tri=None):
    """→ [(罚分, [相对根音的半音])]"""
    iv = c.intervals
    if c.kind == "set":
        if style in ("rootless", "upper", "so_what", "shell", "quartal", "spread"): return []
        m = n or len(iv); r = _rots(iv, m)
        if style in ("open",): r = [sorted(x + 12 if j == 1 else x for j, x in enumerate(s)) for s in r]
        if style in ("drop2", "drop3", "drop24"): r = [sorted(x - 12 if (m - j) in {"drop2": (2,), "drop3": (3,), "drop24": (2, 4)}[style] else x for j, x in enumerate(s)) for s in r]
        if style == "block": r = [[s[-1] - 12] + s for s in r]
        return [(0.0, s) for s in r]
    third, sev, fifth, nm = _low3(c), _sev(c), c.member(5), _named(c)
    f = fifth if fifth is not None else 7
    if c.quality == "power" and sev is None or style == "power":           # 五度和弦怎么排都只有根五八
        return [(0.0, [0, f, 12, 12 + f, 24][:max(2, n or 3)])]
    if style in ("close", "open"):
        t = _reduce(c, n); m = max(n or 0, len(t)); r = _rots(t, m)
        if style == "open": r = [sorted(x + 12 if j == 1 or j == 3 and m >= 5 else x for j, x in enumerate(s)) for s in r]
        elif len(t) >= 5:                                                    # 五音和弦：原位三度叠置也算密集
            st = sorted(iv2 for d, iv2 in _priority(c) if iv2 % 12 in {x % 12 for x in t})
            if st[-1] <= 16 and (not n or len(st) == n): r.append(st)
        return _good(c, r, style)
    if style in ("drop2", "drop3", "drop24", "block"):
        t = _four(c) if n is None or n >= 4 else sorted({x % 12 for x in _reduce(c, n)}); m = max(4 if style != "block" else 3, len(t))
        r = _rots(t, m)
        if style == "block":
            f4 = [s for s in r if _clash(s, c, "close") < 100] or r
            r = [[s[-1] - 12] + s for s in f4 if _clash([s[-1] - 12] + s, c, "close") < 100] or f4      # 重复音会撞的（#9 在上）就不重复
        else: r = [sorted(x - 12 if (m - j) in {"drop2": (2,), "drop3": (3,), "drop24": (2, 4)}[style] else x for j, x in enumerate(s)) for s in r]
        return _good(c, r, style)
    if style == "triad":
        return [(0.0, s) for s in _rots([x for x in (0, third, f) if x is not None], n or 3)]
    if style == "shell":
        g = sorted({x % 12 for x in (third, sev if sev is not None else f) if x is not None})
        base = [[0] + g] + ([[0, g[1], g[0] + 12]] if len(g) == 2 else [])
        ex = [iv for d, iv in nm if d != 5 or sev is not None]
        if sev is not None and not ex and n and n > 3: ex = [14] if 2 in tensions(c)[0] or any(x == 14 for x in iv) else [12]
        if n and n > 3 and not ex: ex = [12]
        ex = ex[:n - 3] if n else ex
        out = []
        for b in base:
            opts = [b]
            for e in sorted(ex, key=lambda x: x % 12):
                opts = [sorted(o + [e % 12 + 12 * k]) for o in opts for k in (1, 2) if e % 12 + 12 * k not in o and e % 12 + 12 * k > o[1]]
            out += opts
        return _good(c, out, style)
    av, no = tensions(c)
    if style == "rootless":
        if sev is None and c.quality in ("maj", "min", "aug", "dim"):          # 三和弦没有七音：3 5 加 9（调内）或根音
            nine = next((iv for d, iv in c.tones if d == 9), 14 if 2 in av else 12)
            t = [third, f, nine] + [iv for d, iv in nm if d in (11, 13)]
        else:
            nine = [iv for d, iv in nm if d == 9] or [iv for d, iv in c.tones if d == 9]
            if len(nine) > 1 and any(iv == 20 for _, iv in nm): nine = [15]
            if not nine: nine = [14] if 2 in av and fifth != 6 else [0]
            five = [iv for d, iv in nm if d in (11, 13, 5)] or ([fifth] if fifth is not None else [21] if any(iv == 21 for _, iv in c.tones) else [])
            t = [third, sev] + nine + five
        t = sorted({round(x % 12, 3) for x in t if x is not None})
        if len(t) < 3: t = sorted({0.0, *t})
        m = n or len(t)
        if m < len(t): t = [x for x in t if x in (third % 12, sev % 12 if sev is not None else -1)] + [x for x in t if x not in (third % 12, sev % 12 if sev is not None else -1)][:m - 2]
        guide = {round(x % 12, 3) for x in (third, sev) if x is not None}
        r = [s for s in _rots(t, max(m, len(set(t)))) if round(s[0] % 12, 3) in guide]
        if 3 in {round(x) % 12 for x in nine if sev is not None} if sev is not None else False:      # #9 与三音同在：再给 7 3 b13 #9 的开放形
            rest = [x for x in t if x not in guide and round(x) != 3]
            r.append(sorted([sev % 12, third % 12 + 12, 27] + [x % 12 + (12 if x % 12 > third % 12 else 24) for x in rest]))
        return _good(c, r, style)
    if style == "spread":
        lows = [(0, f)] if fifth is not None and fifth == 7 or sev is None else []
        if sev is not None: lows.append((0, sev))
        out = []
        for lo2 in lows or [(0, f)]:
            up = [third] + ([sev] if sev is not None and sev not in lo2 else []) + [iv for _, iv in nm if iv not in lo2]
            if len({x % 12 for x in up}) < 3 and c.quality not in ("dim7",):
                for x in [iv for d, iv in c.tones if d == 9] + ([14] if 2 in av and sev is not None else []) + [f, 0]:
                    if x % 12 not in {y % 12 for y in up} and x not in lo2[1:] and len({y % 12 for y in up}) < 3: up.append(x)
            elif len({x % 12 for x in up}) < 3: up += [x for x in iv if x not in lo2 and x % 12 not in {y % 12 for y in up}]
            m = max(3, (n or 5)) - 2
            if n: up = up[:m]
            for s in _above(max(lo2[1] + 2, 12) - 0.5, up): out.append([*lo2, *s])
            if len(up) >= 3:                                              # 上三声再拉开一档
                for s in _above(max(lo2[1] + 2, 12) - 0.5, up): out.append(sorted([*lo2, s[0], s[2], s[1] + 12, *s[3:]]))
        return _good(c, out, style)
    guide = {round(x % 12, 3) for x in (third, sev) if x is not None}
    want = {round(x % 12, 3) for _, x in nm}
    col = sorted({round(x % 12, 3) for x in iv} | set(av)); m = n or 4
    if style == "so_what":
        q = c.quality; s = None
        if q == "min7" or q == "min" and sev is None: s = [0, 5, 10, 15, 19] if (q == "min7" or 10 in col) and not 9 in want else None
        elif q in ("maj7", "maj") and fifth == 7: s = [11, 16, 21, 26, 30] if 6 in want else [4, 9, 14, 19, 24 if sev == 9 else 23]
        elif q == "sus" and third == 5: s = [7, 12, 17, 22, 26]
        if s is None: raise TheoryError(f"{c.symbol} 不用 so_what 排列（它只给小七、大七、挂四）；属和弦、半减换 quartal、rootless 或 upper")
        if {x for x in want if x in (1, 3, 8)} - {x % 12 for x in s}: raise TheoryError(f"{c.symbol} 的变化延伸音放不进 so_what 排列；换 quartal 或 rootless")
        return [(0.0, s[:n] if n else s)]
    if style == "quartal":
        out = []
        for a in col:
            st = [([a], 0.0)]
            for _ in range(m - 1):
                st = [(s + [s[-1] + d], p + pen) for s, p in st for d, pen in ((5, 0.0), (6, 1.0), (4, 1.0), (7, 2.5), (3, 4.0)) if round((s[-1] + d) % 12, 3) in col]
            for s, p in st:
                have = {round(x % 12, 3) for x in s}
                if len(have) < min(m, 3) or guide - have or fifth not in (None, 7) and round(fifth % 12, 3) not in have: continue
                q = p + 4 * len(want - have) + 1.5 * (m - len(have)) + _clash(s, c, style)
                if c.quality == "min7" and 9 not in want and any(round(y - x) % 12 == 6 for x in s for y in s if y > x): q += 6
                out.append((q, s))
        if not out: return []
        b = min(q for q, _ in out)
        return [(q - b, s) for q, s in out if q <= b + 1.6]
    if style == "cluster":
        par = (c.key.scale.parent if c.key is not None else None) or (MINOR if c.quality in ("min7", "min", "hdim", "minmaj") else MAJOR)
        t0 = c.key.tonic_pc if c.key is not None and c.key.scale.parent else c.root_pc
        ch = {round(x % 12, 3) for x in iv}
        full = {round((t0 + s - c.root_pc) % 12, 3) for s in par}
        full = sorted(ch | {x for x in full if not any(abs((x - y + 6) % 12 - 6) == 1 and abs(x - y) in (1, 11) and _same_letter(c, x, y) for y in ch)})
        win = lambda F: [s for s in _rots(F, max(2, n or min(4, len(F)))) if all(b - a <= 2.01 for a, b in zip(s, s[1:]))]
        r = win(full)
        if not r:                                                              # 调外和弦：换成和弦自己的音阶
            base = {"maj": (0, 2, 4, 6, 7, 9, 11), "maj7": (0, 2, 4, 6, 7, 9, 11), "aug": (0, 2, 4, 6, 8, 9, 11), "hdim": (0, 2, 3, 5, 6, 8, 10), "dim": (0, 2, 3, 5, 6, 8, 10), "dim7": (0, 2, 3, 5, 6, 8, 9), "min": (0, 2, 3, 5, 7, 9, 10), "min7": (0, 2, 3, 5, 7, 9, 10), "minmaj": (0, 2, 3, 5, 7, 9, 11)}.get(c.quality, (0, 2, 4, 5, 7, 9, 10))
            r = win(sorted(ch | {float(x) for i, x in enumerate(base) if not any((d - 1) % 7 == i for d, _ in c.tones)}))
        r = [s for s in r if not any(round(b - a) == 1 and round(d - b) == 1 for a, b, d in zip(s, s[1:], s[2:]))] or r
        sc = [(3.0 * len(((guide or ch) | want) - {round(x % 12, 3) for x in s}) + 1.0 * len({round(x % 12, 3) for x in s} - ch), s) for s in r]
        b = min((p for p, _ in sc), default=0)
        return [(p - b, s) for p, s in sc if p <= b + 1]
    if style == "upper":
        if third is None or sev is None and not nm and c.quality not in ("maj", "min"): return []
        core = {0.0, round(third % 12, 3), round(f % 12, 3)} | guide
        lows = [sorted([third % 12, sev % 12])] if sev is not None else [[third % 12, 12]]
        if sev is not None: lows.append(sorted([sev % 12, third % 12 + 12]))
        dom = c.quality == "dom"
        if dom: col = [x for x in col if not (x == 7 and want & {6, 8})]
        T3 = lambda C: any(want <= {(r + x) % 12 for x in (0, t, 7)} | guide and {(r + x) % 12 for x in (0, t, 7)} <= set(C) for r in C for t in (3, 4))
        if dom and want & {1, 3, 8} and not T3(col): col = sorted(set(col) - {2.0} | {1.0, 3.0} | ({6.0} if 9 not in want else set()))      # 变化属：允许同族的 b9 #9 #11
        out = []
        for a, b in lows:
            for r in (range(12) if tri else col):
                for mi, t3 in ((0, 4), (1, 3)):
                    if tri and (r, mi) != tri: continue
                    p = [round((r + x) % 12, 3) for x in (0, t3, 7)]
                    if not tri and not (set(p) <= set(col) and (set(p) - core or c.quality == "min7" and r == 3)): continue      # 小七可叠自己的 b3 三和弦
                    if dom and r == 0 and not tri: continue                  # 右手弹本和弦的根音三和弦不算上层结构
                    score = -4 * len(want & set(p)) - len(set(p) - core) + 0.5 * len(set(p) & {third % 12, (sev or 0) % 12}) - (2 if c.quality == "sus" and (r, mi) == (10, 0) else 0)
                    for q in _above(b, p):
                        k = _clash([a, b, *q], c, style)
                        out.append((score + k, [a, b, *q]))
        if not out: return []
        b = min(x for x, _ in out)
        if b >= 90 and not tri: return []
        return [(x - b, s) for x, s in out if x <= b + 0.5]
    raise AssertionError(style)


def _same_letter(c, x, y):
    """相对根音的两个音级是不是同一级的两种形态（和弦的 b3 与调里的 3）"""
    key = c.key
    if key is None or c.root_dia is None: return False
    a, b = key.dia_of(60 + c.root_pc + x), c.dia_of(60 + c.root_pc + y)
    return a is not None and b is not None and a % 7 == b % 7


def _move(prev, cur):
    """两组音之间的最小总移动（允许声部数不同）"""
    a, b = sorted(prev), sorted(cur)
    if len(a) == len(b): return sum(abs(x - y) for x, y in zip(a, b))
    if len(a) > len(b): a, b = b, a
    k = len(b) - len(a)       # 从长的里跳过 k 个，剩下按序配对；被跳过的按到最近音的一半计
    skip = [0.5 * min(abs(y - x) for x in a) for y in b]
    D = [[math.inf] * (k + 1) for _ in range(len(a) + 1)]
    D[0][0] = 0
    for i in range(len(a) + 1):
        for j in range(k + 1):
            if i: D[i][j] = min(D[i][j], D[i - 1][j] + abs(a[i - 1] - b[i - 1 + j]))
            if j: D[i][j] = min(D[i][j], D[i][j - 1] + skip[i + j - 1])
    return D[len(a)][k]


def parallels(a, b):
    """两个同声部数的和弦之间，同一对声部接连成纯五度或八度（含同度）而且两声部都动：[(低声部, 高声部, 5|8|1, "平行"|"反向")]。
    1 = 同度接同度；反向 = 五度到十二度这类反向进行"""
    out = []
    if len(a) != len(b): return out
    for i, j in itertools.combinations(range(len(a)), 2):
        x, y = round((a[j] - a[i]) % 12, 2), round((b[j] - b[i]) % 12, 2); p, q = b[i] - a[i], b[j] - a[j]
        if x == y and x in (0, 7) and abs(p) > 0.01 and abs(q) > 0.01:
            uni = abs(a[j] - a[i]) < 0.01 and abs(b[j] - b[i]) < 0.01
            out.append((i, j, 1 if uni else 5 if x == 7 else 8, "平行" if p * q > 0 else "反向"))
    return out


def voice(chord, style="close", lo=48, hi=76, prev=None, n=None) -> list:
    """和弦 → 从低到高的 MIDI 音。prev=上一个和弦的音时取总移动最小的；落在 [lo,hi]，实在放不下才越出至多 5 个半音。
    指定了低音（C/E）时，除 rootless/quartal/so_what/cluster/upper/block 外最低音就是它。style="upper:II" 指定上层三和弦（小写 = 小三和弦）"""
    if isinstance(chord, str): raise TheoryError("voice 要的是 Chord；先 parse_chord(记号, 调)")
    style, _, spec = str(style).partition(":"); tri = None
    if style not in VOICINGS:
        near = _closest(style, {_norm(k): k for k in VOICINGS})
        raise TheoryError(f"配置 '{style}' 不认识。最接近：{'、'.join(near) or '无'}；全部：{' '.join(VOICINGS)}")
    if spec:
        m = re.fullmatch(_ROM, spec.strip())
        if style != "upper" or not m: raise TheoryError(f"配置 '{style}:{spec}'：只有 upper 能指定，写 upper:II、upper:bVI、upper:v（相对和弦根音，小写为小三和弦）")
        tri = ((MAJOR[_RNUM[m[2].upper()] - 1] + m[1].count("#") - m[1].count("b")) % 12, int(m[2].islower()))
    if chord.root_pc is None: return []
    if n is not None and not 1 <= n <= 10: raise TheoryError(f"voice 的 n={n} 要在 1..10")
    rooted = style not in ("rootless", "quartal", "cluster", "upper", "so_what", "block")
    fixroot = style in ("shell", "spread", "power")
    bass = chord.bass_pc if rooted else None
    cands = {}
    shapes = _shapes(chord, style, n, tri)
    if not shapes and style in ("quartal", "upper") and not tri and chord.kind != "set": shapes = _shapes(chord, "rootless", n)      # 减七这类叠不出四度，也没有上层三和弦
    if not shapes: raise TheoryError(f"和弦 {chord.symbol} 排不出 '{style}{':' + spec if spec else ''}'（缺三音、七音，或那个三和弦撞和弦音）；换 close / open / shell")

    def put(ps, pen=0.0):
        rel = lambda q: [x - chord.root_pc for x in q]
        base = _clash(rel(ps), chord, style) if bass is None else 0
        if style in _FIXED: q = ps if _low_ok(ps) else None      # 这些排列的形状就是它自己，不拉开；太低就往上放
        else: q = _spread_low(ps, hi)
        if q is not None and q != sorted(ps) and bass is None and _clash(rel(q), chord, style) >= 100 > base: q = None
        if q is None and n is None and style not in _FIXED:         # 又低又窄：省掉纯五度音或重复音再试
            for i in range(1, len(ps)):
                d = round((ps[i] - chord.root_pc) % 12, 3)
                if d == 7 or any(abs((ps[i] - y) % 12) < 0.01 for y in ps[:i]):
                    q = _spread_low(ps[:i] + ps[i + 1:], hi)
                    if q and bass is None and _clash(rel(q), chord, style) >= 100: q = None
                    if q: pen += 12; break
        if q is None: q, pen = ps, pen + 40
        t = tuple(round(x, 6) for x in q)
        cands[t] = min(pen, cands.get(t, 1e9))
    need = min(s[-1] - s[0] for _, s in shapes)
    if style == "spread" and need > hi - lo - 11: shapes = shapes + [(20.0 + p, s) for p, s in _shapes(chord, "shell", n)]      # 音域不够宽：退成根 3 7 加延伸音
    def fill(shapes):                      # lo、hi 取调用时的值
        for p0, s in shapes:
            fill1(p0, s)

    def fill1(p0, s):
        for o in range(-1, 11):
            ps = [chord.root_pc + x + 12 * o for x in s]
            if bass is not None and abs((ps[0] - bass) % 12) > 0.01:
                bp = [p for p in ps if abs((p - bass) % 12) < 0.01]
                rest = [p for p in ps if p not in bp] if (n or bp) else ps
                if n and len(rest) >= n: rest = rest[-(n - 1):] if n > 1 else []
                b = bass + 12 * math.floor(((rest[0] if rest else ps[0]) - 0.01 - bass) / 12)
                ps = [b] + rest
                if style == "power": ps = [b] + ps[1:]
                p0 = p0 + min(20, 0.2 * _clash([x - chord.root_pc for x in ps], chord, style))
            if ps[0] < lo - 1e-6 or ps[-1] > hi + 1e-6: continue
            put(ps, p0)
        if bass is not None and style in ("spread", "shell"):       # 固定根音的样式遇到指定低音：低音放底，其余往上铺
            gap = 5 if style == "spread" else 3
            rest = sorted({round((chord.root_pc + x) % 12, 6) for x in s} - {round(bass % 12, 6)})
            for b in (bass + 12 * o for o in range(11)):
                if b < lo - 1e-6 or b > hi: continue
                for pm in itertools.permutations(rest):
                    ps = [b]
                    for x in pm: ps.append(x + 12 * math.ceil((ps[-1] + gap - x) / 12 - 1e-9))
                    if ps[-1] <= hi + 1e-6: put(ps, 1.0 + 0.2 * min(100, _clash([x - chord.root_pc for x in ps], chord, style)))
    fill(shapes)
    if not cands and rooted and style not in ("close", "triad"):       # 音域太窄：退成密集排列，三、七音与延伸音都在；只该有那几个音的（shell 根三七、power 根五）仍只用那几个
        own = {round(x % 12, 3) for x in shapes[0][1]}; fill([(25.0 + p, s) for p, s in (_good(chord, _rots(own, max(n or 0, len(own))), style) if style in ("shell", "power") else _shapes(chord, "close", n))])
    lo0, hi0 = lo, hi
    for x in range(1, 6):                                                          # 差一点放不下：宁可略越界，也不丢音、不摆出撞音
        if cands: break
        lo, hi = lo0 - x, hi0 + x; fill(shapes)
    lo, hi = lo0, hi0
    if not cands:
        raise TheoryError(f"{chord.symbol} 的 '{style}' 放不进 {lo}..{hi}：至少要约 {need:g} 个半音的跨度并容得下某个八度位置；放宽 lo/hi、减小 n 或换 close")
    mid = (lo + hi) / 2

    def cost(ps):
        c = cands[ps]
        c += 0.25 * abs(sum(ps) / len(ps) - mid)
        isroot = abs((ps[0] - chord.bass()) % 12) < 0.01
        if rooted and not isroot: c += 5.0 if ps[0] < 50 else (0.0 if prev else 1.5)
        if prev:
            c += _move(prev, ps) + 0.5 * abs(max(ps) - max(prev))
            if style in _CLASSICAL: c += 30.0 * len(parallels(sorted(prev), ps))
        return (round(c, 6), ps)
    best = min(cands, key=cost)
    if prev and style in _CLASSICAL and parallels(sorted(prev), best):
        # 样式内的排法都有平行：放开各音的八度（音不变），跨度按样式封顶，另加偏离代价
        cap = {"close": 16, "triad": 16, "open": 24, "spread": 36}[style]
        pc_ = [x % 12 for x in best]; dbl = [pc_]
        if len(prev) == len(best) and len(pc_) <= 5:
            for i in range(len(pc_)):       # 有重复音时换一个音重复
                if any(abs(pc_[i] - y) < 0.01 for j, y in enumerate(pc_) if j != i):
                    dbl += [pc_[:i] + [z] + pc_[i + 1:] for z in set(pc_)]
        strict = _clash([x - chord.root_pc for x in best], chord, style) < 100
        for pcs_ in dbl if len(pc_) <= 5 else ():
            for ps in itertools.product(*[[x + 12 * o for o in range(11) if lo <= x + 12 * o <= hi] for x in pcs_]):
                ps = tuple(sorted(round(x, 6) for x in ps))
                if ps in cands or len(set(ps)) < len(ps) or ps[-1] - ps[0] > cap or not _low_ok(ps): continue
                if rooted and (bass is not None or fixroot) and abs((ps[0] - chord.bass()) % 12) > 0.01: continue
                if strict and _clash([x - chord.root_pc for x in ps], chord, style) >= 100: continue
                cands[ps] = 5.0
        best = min(cands, key=cost)
    return [float(x) for x in best]


# ───────────────────────── (4b) 四声部 ─────────────────────────
SATB_RANGE = ((40, 60), (48, 67), (55, 74), (60, 79))    # B T A S


def _tend(c, nx, key=None):
    """倾向音：[(音级, 允许的移动量, 名称, 各声部不照办的罚分 BTAS)]，仅当下一和弦有解决音"""
    if c.root_pc is None or nx.root_pc is None or set(c.pcs()) == set(nx.pcs()): return []
    np_ = set(nx.pcs()); out = []; r = c.root_pc
    has = lambda p: _num(p % 12) in np_
    if c.kind == "aug6":
        out.append((_num((r + 10) % 12), (1, -1) if has(r + 9) and not has(r + 11) else (1,), "增六度上方音", (400,) * 4))
        if has(r - 1): out.append((_num(r % 12), (-1,), "增六度低音", (400,) * 4))
        return out
    if c.kind == "N":
        mv = tuple(d for d in (0, -1, -2) if has(r + d))
        if mv: out.append((_num(r % 12), mv, "降二级", (0, 200, 200, 300)))
        return out
    if c.bass_pc is not None and c.quality in ("maj", "min") and abs((c.bass_pc - r) % 12 - 7) < 0.01 and abs((nx.root_pc - c.bass_pc) % 12) < 0.01 and nx.quality in ("maj", "dom"):
        th = c.degree(3)                                                    # 终止四六：六度、四度都级进下行
        out.append((_num((r + th) % 12), (-1, -2), "四六和弦的六度", (0, 400, 400, 400))); out.append((_num(r % 12), (-1,), "四六和弦的四度", (0, 400, 400, 400)))
        return out
    lt = c.leading
    if lt is not None and has(lt + 1) and not has(lt):
        out.append((lt, (1,) + ((-1,) if nx.quality == "dom" and _num((lt - 1) % 12) == _num((nx.root_pc + 10) % 12) else ()), "导音", (300, 30, 30, 400)))
    sev = next((b for a, b in c.tones if a == 7), None)
    if sev is not None:
        mv = tuple(-d for d in (0, 1, 2) if has(r + sev - d))
        if mv:
            if c.bass_pc is not None and abs((c.bass_pc - r) % 12 - 7) < 0.01 and nx.bass_pc is not None and nx.degree(3) is not None and abs((nx.bass_pc - nx.root_pc - nx.degree(3)) % 12) < 0.01: mv += (1, 2)      # V43–I6
            out.append((_num((r + sev) % 12), mv, "七音", (400,) * 4))
    return out


def _lt_ok(i, d, nx, lt):
    """导音不上行也合法的走法：内声部下行三度补五音；1–7–6 级进下行（去六级时）"""
    if i in (1, 2) and d in (-3, -4): return 8.0
    if d in (-1, -2) and _num((lt + d) % 12) in nx.pcs(): return 5.0 if i == 0 else 40.0
    return None


def _satb_cands(c, ranges):
    tones = _priority(c); root = _num(c.root_pc % 12); bpc = _num(c.bass() % 12); inv = c.bass_pc is not None
    up = [t for t in tones if _num((c.root_pc + t[1]) % 12) != bpc]                    # 低音已奏一个，上三声至多再放三个
    if len(up) > 3: tones = [t for t in tones if t not in up] + ([t for t in up if t != (5, 7)] + [(5, 7)])[:3]
    pcs = [_num((c.root_pc + iv) % 12) for _, iv in tones]
    roles = {p: d for p, (d, _) in reversed(list(zip(pcs, tones)))}; iv5 = next((iv for d, iv in tones if d == 5), None)
    p5 = _num((c.root_pc + 7) % 12) if iv5 == 7 else None
    must = {p for p in pcs if not (p == p5 and not inv)}                    # 只有原位和弦的纯五度可省
    use = list(dict.fromkeys(pcs)); lt = c.leading; q = c.quality
    first = inv and c.degree(3) is not None and abs((bpc - root - c.degree(3)) % 12) < 0.01; second = inv and iv5 is not None and abs((bpc - root - iv5) % 12) < 0.01

    def dbl(p):                                                             # 重复这个音的代价
        d = roles.get(p, 0)
        if c.kind == "aug6": return 0.0 if d == 3 else 4.0 if d == 5 else 400.0
        if p == lt: return 400.0
        if d == 7: return 300.0
        if c.kind == "N": return {3: 0.0, 5: 6.0, 1: 9.0}.get(d, 6.0)
        if second: return 0.0 if p == bpc else 9.0
        if q == "dim": return {3: 0.0, 5: 3.0}.get(d, 6.0)
        if first: return {1: 0.0, 5: 0.5, 3: 1.0 if q == "min" else 4.0}.get(d, 4.0)
        return {1: 0.0, 5: 1.5, 3: 3.0 if q == "min" else 5.0}.get(d, 4.0)
    dc = {p: dbl(p) for p in set(use) | {bpc}}
    B, T, A, S = [[p + 12 * o for o in range(0, 11) for p in ([bpc] if v == 0 else use) if ranges[v][0] <= p + 12 * o <= ranges[v][1]] for v in range(4)]
    mids = [(a + b) / 2 for a, b in ranges]
    out, cost = [], []
    for t, a, s in itertools.product(T, A, S):
        if not (t <= a <= s and a - t <= 12 and s - a <= 12): continue
        up = [_num(x % 12) for x in (t, a, s)]
        have = set(up) | {bpc}
        if must - have: continue
        cnt = {}
        for p in up + [bpc]: cnt[p] = cnt.get(p, 0) + 1
        k0 = sum((n - 1) * dc.get(p, 4.0) + (5 if n > 2 else 0) for p, n in cnt.items() if n > 1)
        k0 += 5 * len(set(use) - have) + (3 if t == a or a == s else 0) + 0.15 * (abs(s - mids[3]) + abs(a - mids[2]) + abs(t - mids[1]))
        for b in B:
            if b > t or t - b > 24: continue
            out.append((b, t, a, s)); cost.append(k0 + (0 if t - b >= 3 or b >= 48 else 6) + 0.1 * abs(b - mids[0]) + (2 if t == b else 0))
    let = {p: (d % 7 if (d := c.dia_of(p)) is not None else -99) for p in set(use) | {bpc}}
    A_ = np.array(out, float).reshape(-1, 4)
    return A_, np.array(cost), np.array([[let[_num(x % 12)] for x in v] for v in out], int).reshape(-1, 4)


def _keys(key, n):
    if isinstance(key, (list, tuple)):
        if len(key) != n: raise TheoryError(f"satb：{n} 个和弦给了 {len(key)} 个调")
        return [Key.parse(k) for k in key]
    return [Key.parse(key)] * n


def satb(chords, keys, ranges=SATB_RANGE) -> list:
    """和弦列表 → [[B,T,A,S],...]（动态规划求全局最优）。keys：一个调，或逐和弦当时的调。N.C. 处返回 []，前后各自成段。
    不出平行五八、增二度、重复的导音与七音；倾向音、终止四六按规矩解决。ranges 可换成 ((低,高),…) 四个音域"""
    chords = list(chords); ks = _keys(keys, len(chords))
    ch = [parse_chord(c, k) for c, k in zip(chords, ks)]
    res = [[] for _ in ch]; i = 0
    while i < len(ch):
        if ch[i].root_pc is None: i += 1; continue
        j = i
        while j < len(ch) and ch[j].root_pc is not None: j += 1
        for x, r in enumerate(_satb_seg(ch[i:j], ranges)): res[i + x] = r
        i = j
    return res


def _satb_seg(ch, ranges):
    cs = [_satb_cands(c, ranges) for c in ch]
    for c, x in zip(ch, cs):
        if not len(x[0]): raise TheoryError(f"和弦 {c.symbol} 在四声部音域里排不出来（音太多或低音不合）；简化和弦或改用 voice()")
    tot = cs[0][1]; back = []
    for x in range(1, len(ch)):
        A, B = cs[x - 1][0], cs[x][0]; LA, LB = cs[x - 1][2], cs[x][2]; same_chord = ch[x - 1].pcs() == ch[x].pcs()
        D = B[None] - A[:, None]; ab = np.abs(D)
        C = ab @ np.array([0.4, 1, 1, 1.0]) + 3 * (ab[..., 1:] > 5).sum(-1) + 40 * (ab > 12).sum(-1) + 8 * np.isin(ab, (10, 11)).sum(-1)
        G = np.where(D > 0, LB[None] - LA[:, None], LA[:, None] - LB[None]) % 7
        if not same_chord: C += (400.0 * ((ab == 3) & (G == 1)) + 30.0 * ((ab == 6) & (G == 3)) + 60.0 * ((ab == 8) & (G == 4)) + 6.0 * ((ab == 6) & (G == 4))).sum(-1)
        moz = ch[x - 1].kind == "aug6"
        for i, j in itertools.combinations(range(4), 2):
            ia, ib = (A[:, j] - A[:, i]) % 12, (B[:, j] - B[:, i]) % 12
            same = (ia[:, None] == ib[None]) & ((ib == 0) | (ib == 7))[None]
            C += np.where(ib[None] == 7, 60.0 if moz else 1000.0, 1000.0) * (same & (ab[..., i] > 0) & (ab[..., j] > 0))
            if i == 0: C += 6 * ((ia == 6)[:, None] & (ib == 7)[None] & (D[..., 0] * D[..., j] > 0))         # 减五接纯五，含低音
        ob = (B[:, 3] - B[:, 0]) % 12
        if not same_chord: C += 60 * (((ob == 0) | (ob == 7))[None] & (D[..., 0] * D[..., 3] > 0) & (ab[..., 3] > 2))
        C += 6 * ((np.sign(D).sum(-1) == 4) | (np.sign(D).sum(-1) == -4))
        for i in range(3):
            C += 45 * (B[None, :, i] > A[:, None, i + 1]) + 45 * (B[None, :, i + 1] < A[:, None, i])
        for pc, mv, nm, w in _tend(ch[x - 1], ch[x]):
            on = np.abs(A % 12 - pc) < 0.01; R = np.round(D, 3)
            for i in range(4):
                pen = np.where(np.isin(R[..., i], mv), 0.0, float(w[i] if nm != "导音" else (300, 300, 300, 400)[i]))
                if nm == "导音":
                    for d in (-1, -2, -3, -4):
                        k = _lt_ok(i, d, ch[x], pc)
                        if k is not None: pen = np.where(R[..., i] == d, np.minimum(pen, k), pen)
                C += on[:, None, i] * pen
        T = tot[:, None] + C
        b = T.argmin(0); back.append(b); tot = T[b, np.arange(len(B))] + cs[x][1]
    k = int(tot.argmin()); path = [k]
    for b in reversed(back): k = int(b[k]); path.append(k)
    return [[float(v) for v in cs[x][0][k]] for x, k in enumerate(reversed(path))]


def satb_check(voicings, chords, keys, ranges=SATB_RANGE) -> list:
    """检查四声部，返回问题列表（空 = 没问题）：音域、交叉、间距、超越、平行/反向五八、外声部隐伏五八、增二度等增音程、
    导音与七音及四六的解决、重复的导音与七音、缺音。keys 同 satb"""
    chords = list(chords); ks = _keys(keys, len(chords)); ch = [parse_chord(c, k) for c, k in zip(chords, ks)]; out = []; nm = "BTAS"
    for x, v in enumerate(voicings):
        if not v: continue
        c = ch[x]; at = f"第{x + 1}个（{c.symbol}）"; N = lambda p: c.key.spell(p, c)
        for i, p in enumerate(v):
            if not ranges[i][0] <= p <= ranges[i][1]: out.append(f"{at} {nm[i]} 超音域 {N(p)}")
        if any(a > b for a, b in zip(v, v[1:])): out.append(f"{at} 声部交叉")
        if v[3] - v[2] > 12 or v[2] - v[1] > 12: out.append(f"{at} 上三声部相邻间距超过八度")
        pcs = [_num(p % 12) for p in v]; lt = c.leading
        if lt is not None and pcs.count(lt) > 1: out.append(f"{at} 重复导音 {N(lt + 60)}")
        sev = next((b for a, b in c.tones if a == 7), None)
        if sev is not None and pcs.count(_num((c.root_pc + sev) % 12)) > 1: out.append(f"{at} 重复七音 {N(c.root_pc + sev + 60)}")
        full = len({_num((c.root_pc + iv) % 12) for _, iv in c.tones} | {_num(c.bass() % 12)}) > 4      # 五个音四声部放不下，省纯五度
        for d, iv in c.tones:
            if len(c.tones) <= 4 and _num((c.root_pc + iv) % 12) not in pcs and not (d == 5 and iv == 7 and (c.bass_pc is None or full)): out.append(f"{at} 缺{d}音")
        if x == 0 or not voicings[x - 1]: continue
        u, p0 = voicings[x - 1], ch[x - 1]; at = f"第{x}→{x + 1}个（{p0.symbol}→{c.symbol}）"
        for i, j, k, how in parallels(u, v):
            if not (p0.kind == "aug6" and k == 5): out.append(f"{at} {nm[i]}{nm[j]} {how}{ {5: '五', 8: '八', 1: '一'}[k]}度")
        if p0.pcs() == c.pcs(): continue
        if (v[3] - u[3]) * (v[0] - u[0]) > 0 and abs(v[3] - u[3]) > 2 and round(v[3] - v[0]) % 12 in (0, 7): out.append(f"{at} 外声部隐伏五八度")
        for i in range(3):
            if v[i] > u[i + 1] or v[i + 1] < u[i]: out.append(f"{at} {nm[i]}{nm[i + 1]} 声部超越")
        for i in range(4):
            a, b = p0.dia_of(u[i]), c.dia_of(v[i])
            if a is not None and b is not None and (abs(b - a), abs(round(v[i] - u[i]))) in ((1, 3), (3, 6), (4, 8)): out.append(f"{at} {nm[i]} 走增{ {1: '二', 3: '四', 4: '五'}[abs(b - a)]}度 {N(u[i]) if a is None else p0.key.spell(u[i], p0)}→{N(v[i])}")
        for pc, mv, what, w in _tend(p0, c):
            for i in range(4):
                if not w[i] or abs(u[i] % 12 - pc) > 0.01 or round(v[i] - u[i], 3) in mv: continue
                if what == "导音" and _lt_ok(i, round(v[i] - u[i]), c, pc) is not None and (i < 3 or (x > 1 and voicings[x - 2] and voicings[x - 2][3] - u[3] == 1)): continue
                out.append(f"{at} {nm[i]} {what}未解决")
    return out


# ───────────────────────── (5) 律制 ─────────────────────────
def _c(*r): return [1200 * math.log2(Fraction(x)) for x in r]


# 五限纯律的音程表：(几度-1, 相对大音阶的升降) → 比例。增四与减五、增五与小六、增二与小三各是各的
_JI = {k: Fraction(v) for k, v in {(0, 0): "1", (0, 1): "25/24", (0, -1): "48/25", (1, -1): "16/15", (1, 0): "9/8", (1, 1): "75/64", (1, -2): "256/243", (2, -2): "256/225", (2, -1): "6/5", (2, 0): "5/4", (2, 1): "125/96",
       (3, -1): "32/25", (3, 0): "4/3", (3, 1): "45/32", (4, -1): "64/45", (4, 0): "3/2", (4, 1): "25/16", (5, -1): "8/5", (5, 0): "5/3", (5, 1): "225/128", (6, -2): "128/75", (6, -1): "9/5", (6, 0): "15/8", (6, 1): "125/64"}.items()}
_COMMA = Fraction(81, 80)
TUNINGS = {   # 名: (12 个音分或 None, 起点, 说明)。起点 key = 主音等于十二平均律的主音；A = A4 保持 440
    "12tet": (None, "", "十二平均律（四分音原样保留）"),
    "just": (None, "key", "五限纯律：按拼写取比例，和弦与旋律同一张表；和弦根音取能让最多和弦音落在调内纯律音上的位置，无漂移。主音不变"),
    "just7": (None, "key", "七限纯律：属七与增六的七度为 7/4、减五度 7/5，其余同 just"),
    "pythagorean": (None, "key", "五度相生：按拼写沿纯五度链取音（F# 与 Gb 不同）。主音不变"),
    "meantone": (None, "A", "四分之一逗号中庸全音律：按拼写取音，C# 与 Db 不同，所以没有狼音（人声、弦乐、分键键盘）。A4 不变"),
    "meantone12": ([0, 76.049, 193.157, 310.265, 386.314, 503.422, 579.471, 696.578, 772.627, 889.735, 1006.843, 1082.892], "C", "同上，但键盘只有 12 键（Eb–G#）：降 Ab、升 D# 一类远关系和弦有狼音"),
    "werckmeister": ([0, 90.225, 192.18, 294.135, 390.225, 498.045, 588.27, 696.09, 792.18, 888.27, 996.09, 1092.18], "C", "Werckmeister III（1691），12 键"),
    "kirnberger": ([0, 90.225, 193.157, 294.135, 386.314, 498.045, 590.224, 696.578, 792.18, 889.735, 996.09, 1088.269], "C", "Kirnberger III，12 键"),
    "vallotti": ([0, 94.135, 196.09, 298.045, 392.18, 501.955, 592.18, 698.045, 796.09, 894.135, 1000, 1090.225], "C", "Vallotti：温和的巴洛克不等律，12 键"),
    "stretched": (None, "A", "钢琴拉伸调律：中央八度约宽 1–2 音分，最低音约低 30、最高音约高 30 音分")}
_TALIAS = {"equal": "12tet", "12edo": "12tet", "et": "12tet", "tet": "12tet", "ji": "just", "纯律": "just", "五度相生律": "pythagorean", "五度相生": "pythagorean", "pyth": "pythagorean",
           "中庸全音律": "meantone", "quartercomma": "meantone", "werckmeister3": "werckmeister", "werckmeisteriii": "werckmeister", "well": "werckmeister",
           "kirnberger3": "kirnberger", "kirnbergeriii": "kirnberger", "平均律": "12tet", "十二平均律": "12tet", "stretch": "stretched", "railsback": "stretched"}
_FIFTHS = (0, 2, 4, -1, 1, 3, 5)                              # 各字母在五度链上离 C 几步


def _ratio(g, a, q="", seven=False):
    """音程（字母差 0–6、升降）→ 比例。q 为和弦性质：大三和弦上的小七度取 16/9（与下属音一致），小三和弦上取 9/5"""
    a = round(a)
    if g == 6 and a == -1 and q in ("dom", "sus"): return Fraction(7, 4) if seven and q == "dom" else Fraction(16, 9)
    if seven and g == 5 and a == 1: return Fraction(7, 4)
    if seven and g == 4 and a == -1: return Fraction(7, 5)
    if (g, a) in _JI: return _JI[g, a]
    s = 1 if a > 0 else -1
    return _ratio(g, a - s) * Fraction(25, 24) ** s


def _sameclass(a, b):
    r = a / b
    while r >= 2: r /= 2
    while r < 1: r *= 2
    return r == 1


@lru_cache(4096)
def _root_ratio(tonic, tl, root, rl, tones, q, seven):
    """和弦根音的比例：调内纯律位置，或差一个普通逗号的位置——取让最多和弦音落回调内纯律音的那个"""
    def spot(l, pc):
        g = (l - tl) % 7; a = (pc - tonic - MAJOR[g] + 6) % 12 - 6
        return _ratio(g, a)
    base = spot(rl, root); best = None
    for i, r in enumerate((base, base / _COMMA, base * _COMMA)):
        n = 0
        for d, iv in tones:
            g = (d - 1) % 7; a = round((iv - MAJOR[g] + 6) % 12 - 6)
            n += _sameclass(r * _ratio(g, a, q, seven), spot((rl + d - 1) % 7, root + iv))
        if best is None or n > best[0]: best = (n, r)
    return best[1]


def _just_ratio(midi, dia, key, chord, seven=False):
    """音 → 相对主音的比例（不计八度）；四分音等拼不进去的返回 None"""
    key = key if key is not None else _CMAJ
    if dia is None: dia = key.dia_of(midi, chord)
    if dia is None: return None
    tl = _LET.index(key.tonic[0])
    if chord is not None and chord.root_dia is not None and chord.kind != "set" and chord.dia_of(midi) is not None and (chord.dia_of(midi) - dia) % 7 == 0:
        g = (dia - chord.root_dia) % 7; a = (midi - chord.root_pc - MAJOR[g] + 6) % 12 - 6
        if any((d - 1) % 7 == g for d, _ in chord.tones) and abs(a - round(a)) < 1e-6 and all(abs(x - round(x)) < 1e-6 for _, x in chord.tones):
            q = "dom" if chord.kind == "aug6" else chord.quality
            if q == "sus" and _sev(chord) != 10: q = ""
            return _root_ratio(key.tonic_pc, tl, chord.root_pc, chord.root_dia, tuple(chord.tones), q, seven) * _ratio(g, a, q, seven)
    g = (dia - tl) % 7; a = (midi - key.tonic_pc - MAJOR[g] + 6) % 12 - 6
    return _ratio(g, a) if abs(a - round(a)) < 1e-6 and abs(a) < 4 else None


def _near(t, rel, midi):
    """t + rel（半音）移到离 midi 最近的八度"""
    p = t + rel; return p + 12 * round((midi - p) / 12)


def tuning(name="12tet"):
    """律制名 → fn(midi, dia=None, key=None, chord=None) → 校正后的 midi。dia 是自然音级序号（C0=0），不给就按和弦、调推拼写；
    和弦音与旋律音走同一张表，所以同一个音不会有两种高度。
    "just" "just@D" "werckmeister@D"（这张律表从 D 起，D 不动，换调也不跟着走）"meantone@key"（主音不变）"19edo"
    "cents:0,112,204,…"（12 个值=逐半音对应；其他个数=吸附到最近音，相对主音）"ratios:1/1,9/8,…" """
    raw = str(name).strip(); body, _, ref = raw.partition("@")
    refpc = None
    if ref and ref.lower() != "key":
        m = re.fullmatch(r"([A-Ga-g])((?:#|b)*)", ref)
        if not m: raise TheoryError(f"律制 '{raw}'：@ 后要是音名（@D、@Bb）或 @key")
        refpc = (_NAT[m[1].upper()] + _accval(m[2])) % 12

    def tonic(key, default):
        if refpc is not None: return refpc
        if ref.lower() == "key" or default == "key": return key.tonic_pc if key is not None else 0.0
        return 9.0 if default == "A" else 0.0

    k = _norm(body); m = re.match(r"\s*(cents|ratios|音分|比例)\s*[:：=]\s*(.+)$", body, re.I)
    table = None
    if m:
        try:
            v = [x for x in re.split(r"[,，\s]+", m[2].strip()) if x]
            table = [float(x) for x in v] if m[1].lower() in ("cents", "音分") else _c(*v)
        except (ValueError, ZeroDivisionError): raise TheoryError(f"律制 '{raw}'：表里有认不出的数；写法 cents:0,204,386 或 ratios:1/1,9/8,5/4") from None
        if table and abs(table[-1] - 1200) < 1e-6: table.pop()
        if not table or abs(table[0]) > 1e-9 or any(b <= a for a, b in zip(table, table[1:])) or table[-1] > 1200:
            raise TheoryError(f"律制 '{raw}'：要从 0（1/1）起、严格升序、在一个八度内")
        dflt = "key"
    else:
        k = _TALIAS.get(k, k)
        e = re.fullmatch(r"(\d+)(edo|tet|平均律?)", k)
        if e and k not in TUNINGS:
            N = int(e[1])
            if not 5 <= N <= 311: raise TheoryError(f"律制 '{raw}'：等分数要在 5..311")
            V, T3 = round(N * math.log2(1.5)), round(N * math.log2(1.25)); chain = 4 * V - 2 * N == T3 or abs(T3 * 1200 / N - 386.31) > 25     # 五度链已含大三度，或该律没有像样的 5/4：全用五度链

            def steps(r):                                  # 比例 → 等分步数（3 与 5 各用最近的步）
                n = 0
                for p, w in ((2, N), (3, V + N), (5, T3 + 2 * N)):
                    a, b = r.numerator, r.denominator
                    while a % p == 0: a //= p; n += w
                    while b % p == 0: b //= p; n -= w
                    r = Fraction(a, b)
                return n

            def edo(midi, dia=None, key=None, chord=None):
                t = tonic(key, "key"); rel = midi - t; ky = key if key is not None else _CMAJ
                if dia is None: dia = ky.dia_of(midi, chord)
                g = None if dia is None else dia % 7; a = 0 if g is None else (midi - MAJOR[g] + 6) % 12 - 6
                tl = _LET.index(ky.tonic[0]); ta = (ky.tonic_pc - MAJOR[tl] + 6) % 12 - 6; ap = (a - ta) * (7 * V - 4 * N)      # 两个音的升降相差几步；四分之一降就是半个
                if g is None or refpc is not None or abs(ap - round(ap)) > 1e-6 or not chain and abs(a - round(a)) + abs(ta - round(ta)) > 1e-6: return t + round(rel * N / 12) * 12 / N        # 已经在格子上，或拼不出
                if chain: n = (_FIFTHS[g] - _FIFTHS[tl]) * V + round(ap)
                else: n = steps(_just_ratio(midi, dia, ky, chord))
                return _near(t, (n % N) * 12 / N, midi)
            return edo
        if k not in TUNINGS:
            near = _closest(k, {**{_norm(x): x for x in TUNINGS}, **{_norm(a): b for a, b in _TALIAS.items()}})
            raise TheoryError(f"律制 '{raw}' 不认识。最接近：{'、'.join(near) or '无'}；全部：{' '.join(TUNINGS)}、任意 Nedo、cents:…、ratios:…")
        if k == "12tet": return lambda midi, dia=None, key=None, chord=None: float(midi)
        if k == "stretched":
            def st(midi, dia=None, key=None, chord=None):
                x = midi - 69; return float(midi + (0.12 * x + (26 / 39 ** 3 if x > 0 else 25 / 48 ** 3) * x ** 3) / 100)
            return st
        table, dflt, _d = TUNINGS[k]
        if k in ("just", "just7"):
            home = None if refpc is None else Key.parse(ref[0].upper() + ref[1:])      # @D：比例都从 D 量起，不能拿“离主音的比例”加到 D 上

            def just(midi, dia=None, key=None, chord=None):
                if home is not None and dia is None: dia = (key if key is not None else _CMAJ).dia_of(midi, chord)
                r = _just_ratio(midi, dia, home or key, chord, k == "just7")
                return float(midi) if r is None else _near(tonic(key, "key"), 12 * math.log2(r), midi)
            return just
        if k in ("pythagorean", "meantone"):
            fifth = 12 * math.log2(1.5) if k == "pythagorean" else 3 * math.log2(5)

            def fn5(midi, dia=None, key=None, chord=None):
                ky = key if key is not None else _CMAJ; t = tonic(key, dflt)
                if dia is None: dia = ky.dia_of(midi, chord)
                if dia is None: return float(midi)
                g = dia % 7; a = (midi - MAJOR[g] + 6) % 12 - 6
                if refpc is not None or dflt == "A" and ref.lower() != "key":             # 起点是一个固定音名
                    rl, ra = (_LET.index(ref[0].upper()), _accval(ref[1:])) if refpc is not None else (5, 0)
                else: rl = _LET.index(ky.tonic[0]); ra = (ky.tonic_pc - MAJOR[rl] + 6) % 12 - 6
                n = _FIFTHS[g] + 7 * a - _FIFTHS[rl] - 7 * ra
                return _near(t, n * fifth, midi)
            return fn5
    if len(table) != 12:
        tb = [x / 100 for x in table]

        def snap(midi, dia=None, key=None, chord=None):
            t = tonic(key, dflt); o, r = divmod(midi - t, 12)
            return t + 12 * o + min(tb + [12.0], key=lambda x: abs(x - r))
        snap.snaps = True
        return snap
    off = [x / 100 - i for i, x in enumerate(table)] + [0.0]
    absolute = dflt == "C"

    def dev(rel):
        r = rel % 12; i = int(r); f = r - i
        if f > 0.999: i, f = i + 1, 0
        return off[i] if f < 1e-3 else off[i] * (1 - f) + off[i + 1] * f     # 小数音高：在相邻半音的偏移间插值

    def fn(midi, dia=None, key=None, chord=None):
        t = tonic(key, dflt)
        return midi + dev(midi - t) - (dev(9 - t) if absolute else 0.0)       # 历史律以 A4=440 为准
    return fn


_CMAJ = Key.parse("C")


# ───────────────────────── (6) 音级集与十二音 ─────────────────────────
def _pcset(p):
    if isinstance(p, Chord): p = p.pcs()
    v = []
    for x in p:
        if abs(float(x) - round(float(x))) > 1e-6: raise TheoryError(f"音级集只收 0–11 的整数，收到 {x}（四分音不在十二音级集合论里）")
        v.append(int(round(float(x))) % 12)
    if not v: raise TheoryError("音级集是空的")
    return sorted(set(v))


def invert(pcs, n=0):
    """T_nI：x → n - x（mod 12），保持原顺序。n 是指数和，不是镜面；镜面在 n/2"""
    out = []
    for x in pcs:
        if float(x) != int(x): raise TheoryError(f"倒影只收整数音级，收到 {x}")
        out.append((n - int(x)) % 12)
    return out


def _rots_norm(p):
    p = _pcset(p); n = len(p)
    return [[p[(i + j) % n] for j in range(n)] for i in range(n)]


def normal_order(pcs):
    """Rahn/Straus 算法的标准序"""
    def k(r): return tuple((r[-1 - j] - r[0]) % 12 for j in range(len(r) - 1)) + (r[0],)
    return min(_rots_norm(pcs), key=k)


def prime_form(pcs):
    """Rahn/Straus 原型（与 Forte 表仅 5-20 6-Z29 6-31 7-18 7-20 8-26 不同）"""
    def z(q): n = normal_order(q); return [(x - n[0]) % 12 for x in n]
    a, b = z(pcs), z(invert(_pcset(pcs)))
    return min(a, b, key=lambda r: tuple(reversed(r)))


def interval_vector(pcs):
    v = [0] * 6
    for a, b in itertools.combinations(_pcset(pcs), 2):
        d = (b - a) % 12; v[min(d, 12 - d) - 1] += 1
    return v


class Row:
    """十二音列。Pn = 从音级 n 开始的原形；In = 从 n 开始的倒影；Rn / RIn = Pn / In 的逆行（所以结束在 n）。0=C。"""
    def __init__(self, pcs):
        if isinstance(pcs, str): pcs = [{"t": 10, "e": 11}.get(x.lower(), x) for x in re.split(r"[,\s]+", pcs.strip())]
        self.row = [int(x) % 12 for x in pcs]
        if sorted(self.row) != list(range(12)):
            miss = sorted(set(range(12)) - set(self.row)); dup = sorted({x for x in self.row if self.row.count(x) > 1})
            raise TheoryError(f"音列要正好 12 个不同音级（0–11）：现有 {len(self.row)} 个，缺 {miss}，重复 {dup}")

    def P(self, n=None): n = self.row[0] if n is None else n; return [(x - self.row[0] + n) % 12 for x in self.row]
    def I(self, n=None): n = self.row[0] if n is None else n; return [(self.row[0] - x + n) % 12 for x in self.row]
    def R(self, n=None): return self.P(n)[::-1]
    def RI(self, n=None): return self.I(n)[::-1]

    def form(self, name):
        """"P0" "I5" "R11" "RI3"：数字一律是（逆行前的）起始音级，0=C"""
        m = re.fullmatch(r"(RI|P|I|R)(\d{1,2})?", str(name).strip().upper())
        if not m or (m[2] and int(m[2]) > 11): raise TheoryError(f"音列形式 '{name}' 不认识；写 P0–P11、I0–I11、R0–R11、RI0–RI11")
        return getattr(self, m[1])(int(m[2]) if m[2] else None)

    def matrix(self): return [self.P(x) for x in self.I()]


def row(pcs): return Row(pcs)


# ───────────────────────── (7) 和弦进行 ─────────────────────────
@dataclass(frozen=True)
class Progression:
    """chords 是带小节线的原文：一小节几个和弦、各占多长照写，"I - - V7" = 前三拍 I"""
    name: str; chords: str; mode: str; use: str; style: str; aliases: tuple = ()

    @property
    def roman(self):
        """可直接放进 song.chords 的写法"""
        return self.chords

    @property
    def bars(self): return len(self.chords.split("|"))

    def key(self, tonic="C") -> Key:
        """只给主音（"D"）时用本进行自带的调式"""
        if isinstance(tonic, Key): return tonic
        return Key.parse(tonic if re.search(r"[a-z\u4e00-\u9fff]{3}|m$", str(tonic)) else f"{tonic} {self.mode}")

    def parse(self, key="C"):
        return parse_progression(self.chords, self.key(key))


PROGRESSIONS: dict[str, Progression] = {}
_PALIAS: dict[str, str] = {}
# 名字 ; 和弦（| 为小节线，X*4 = 重复 4 小节） ; 调式 ; 用途 ; 风格 ; 别名
_PROG = """axis; I | V | vi | IV; major; 万能流行、昂扬; 流行; 四和弦,1564
sensitive; vi | IV | I | V; major; 抒情、史诗副歌; 流行/EDM; 6415
doo_wop; I | vi | IV | V; major; 怀旧、甜; 50 年代; 1645
fifties_minor; i | VI | iv | V; minor; 50 年代进行的小调版; 流行/摇滚; 
canon; I V | vi iii | IV I | IV V; major; 庄重渐进、婚礼; 巴洛克/流行; 卡农,pachelbel
royal_road; IVmaj7 | V7 | iii7 | vi7; major; 酸甜、青春; J-pop/动画; 王道进行,4536
komuro; vi | IV | V | I; major; 冲劲、热血; J-pop/舞曲; 小室进行,6451
just_two; IVmaj7 III7 | vi7 - v7 I7; major; 都市、微醺; R&B/city pop; 丸之内进行,marunouchi
royal_dim; IVmaj7 | V7 | #vo7 | vi7; major; 推进、揪心; J-pop; 
three_chord; I | IV | V | V; major; 直白有力; 摇滚/民谣; 145
folk_plagal; I | IV | I | V; major; 朴素; 民谣/乡村; 
mixo_rock; I | bVII | IV | I; major; 粗犷、开阔（双变格）; 摇滚; double_plagal
blues_rock; I | bIII | IV | I; major; 硬朗、布鲁斯味; 摇滚; 
epic_bvi; bVI | bVII | I | I; major; 胜利、升华; 游戏/电影; mario cadence,马里奥终止
minor_plagal; I | IV | iv | I; major; 惜别、温柔的痛; 流行/爵士; 小下属
creep; I | III | IV | iv; major; 疏离、悲喜交叠; 另类摇滚; 
andalusian; i | bVII | bVI | V; minor; 宿命、弗拉门戈; 西班牙/摇滚; 安达卢西亚
aeolian_epic; i | VI | VII | i; minor; 史诗、战斗; 电影/金属; 
minor_rock; i | bVII | bVI | bVII; minor; 下去又回来，循环推进; 摇滚; 
dorian_vamp; i7 | IV7; dorian; 律动、冷静; 放克/灵魂乐; 
phrygian_vamp; i | bII; phrygian; 压迫、异域; 金属/嘻哈; 
lydian_float; I | II; lydian; 飞翔、惊奇; 电影; 
lydian_wonder; Imaj7 | II/^1; lydian; 漂浮、辽阔：主音低音不动; 电影/后摇; 
minor_1451; i | iv | V7 | i; minor; 小调正格终止; 古典; 
ii_v_i; ii7 | V7 | Imaj7 | Imaj7; major; 归家; 爵士; 251
minor_ii_v_i; iiø7 | V7b9 | iadd6 | iadd6; minor; 暗色归家; 爵士; 小调251
one_six_two_five; Imaj7 vi7 | ii7 V7; major; 轻快循环; 爵士; 1625
turnaround; I7 VI7 | ii7 V7; major; 段末转回开头; 爵士/蓝调; blues turnaround,3625 回头
iii_vi_ii_v; iii7 VI7 | ii7 V7; major; 连环推进; 爵士/ragtime; 3625
ragtime; I | VI7 | II7 V7 | I; major; 俏皮; ragtime/乡村; 
rhythm_changes_a; I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | I/5 V7 | I; major; rhythm changes 的 A 段（收束版）; 爵士; 
rhythm_bridge; III7*2 | VI7*2 | II7*2 | V7*2; major; rhythm changes 的桥段：连环属; 爵士; 
rhythm_changes; I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | iii7 VI7 | ii7 V7 | I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | I/5 V7 | I | III7*2 | VI7*2 | II7*2 | V7*2 | I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | I/5 V7 | I; major; 32 小节 AABA 即兴; 爵士; 
tadd_dameron; Imaj7 bIII7 | bVImaj7 bII7; major; 意外、滑行; 爵士; 
tritone_sub; ii7 | bII7 | Imaj7 | Imaj7; major; 半音滑入; 爵士; 三全音代理
backdoor; iv7 | bVII7 | Imaj7 | Imaj7; major; 柔和侧门归家; 爵士; 后门进行
coltrane; Imaj7 bIII7 | bVImaj7 VII7 | IIImaj7 V7 | Imaj7; major; 大三度圈，每小节两和弦; 爵士; 
giant_steps; Imaj7 bIII7 | bVImaj7 VII7 | IIImaj7 | bvii7 bIII7 | bVImaj7 VII7 | IIImaj7 V7 | Imaj7 | #iv7 VII7 | IIImaj7 | bvii7 bIII7 | bVImaj7 | ii7 V7 | Imaj7 | #iv7 VII7 | IIImaj7 | ii7 V7; major; 16 小节大三度圈; 爵士; 
modal_aaba; i7*16 | bii7*8 | i7*8; dorian; 32 小节调式爵士，桥段升半音; 爵士; so what changes
autumn_leaves; iv7 | VII7 | IIImaj7 | VImaj7 | iiø7 | V7 | i | i; minor; 秋意、连环五度; 爵士; 枯叶
blues_12; I7 | I7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | I7 | V7; major; 十二小节蓝调; 蓝调; 十二小节蓝调,12 bar blues
blues_quick; I7 | IV7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | I7 IV7 | I7 V7; major; 第二小节就到 IV 的十二小节蓝调; 蓝调; quick change
blues_8; I7 | V7 | IV7 | IV7 | I7 | V7 | I7 | V7; major; 八小节蓝调; 蓝调; 八小节蓝调,8 bar blues
blues_16; I7*4 | IV7 | IV7 | I7 | I7 | V7 | IV7 | V7 | IV7 | V7 | IV7 | I7 | I7; major; 十六小节蓝调：第三句反复; 蓝调; 十六小节蓝调,16 bar blues
jazz_blues; I7 | IV7 | I7 | v7 I7 | IV7 | #ivo7 | I7 | VI7 | ii7 | V7 | I7 VI7 | ii7 V7; major; 爵士蓝调; 爵士; 
minor_blues; i7*4 | iv7 | iv7 | i7 | i7 | bVI7 | V7 | i7 | V7; minor; 小调蓝调; 蓝调; 
bird_blues; Imaj7 | viiø7 III7 | vi7 II7 | v7 I7 | IV7 | iv7 bVII7 | iii7 VI7 | biii7 bVI7 | ii7 | V7 | Imaj7 VI7 | ii7 V7; major; 波普蓝调，十二小节; 爵士; 
circle_major; I IV | viio iii | vi ii | V I; major; 连环五度; 巴洛克; 五度圈
circle_minor; i iv | VII III | VI iio | V i; minor; 戏剧推进; 巴洛克; 
romanesca; III | VII | i | V | III | VII | i V | i; minor; 古雅舞曲; 文艺复兴; 
passamezzo; i | VII | i | V | III | VII | i V | i; minor; 古舞; 文艺复兴; passamezzo antico
passamezzo_moderno; I | IV | I | V | I | IV | I V | I; major; 古舞的大调版; 文艺复兴; 
folia; i | V | i | VII | III | VII | i | V | i | V | i | VII | III | VII | i V | i; minor; 庄严变奏，十六小节; 巴洛克; 福利亚,la folia
lament; i | V/3 | v/3 | IV/3 | iv/3 | V; minor; 半音哀歌低音 1 7 b7 6 b6 5; 巴洛克; 
lament_diatonic; i | v/3 | iv/3 | V; minor; 自然音哀歌低音 1 b7 b6 5; 巴洛克; phrygian lament
authentic; I | IV | V7 | I; major; 正格终止 T–S–D–T；高声部落 1 才是完满终止; 古典; 
plagal; I | IV | I; major; 变格终止、阿门; 古典; amen
deceptive; IV | V7 | vi; major; 阻碍终止、意外; 古典; 
half_cadence; I | ii/3 | V; major; 半终止、留白; 古典; 
phrygian_half; i | iv/3 | V; minor; 弗里几亚半终止：低音 b6–5; 巴洛克; 
cadential64; I | ii/3 | I64 V7 | I; major; 终止四六、正式收束; 古典; 
neapolitan; i | N6 | V7 | i; minor; 悲剧性; 古典/浪漫; 
aug6_cadence; i | Ger6 | i64 V7 | i; minor; 德国增六经终止四六到属，免平行五度; 浪漫; 
aug6_french; i | Fr6 | V7 | i; minor; 法国增六直接到属; 浪漫; 
secondary_dom; I V7/vi | vi V7/V | V7 | I; major; 色彩推进; 古典/流行; 
chromatic_med; I | bVI | I | bIII; major; 魔法、宏大; 电影; 
hexatonic_pole; i | nIII; minor; 诡异、死亡; 电影; 
tarnhelm; i | bvi; minor; 阴森、反派; 电影; 
time_travel; I | #IV; major; 超自然; 科幻电影; 
line_cliche; i imaj7/7 | i7/7 iadd6/6; minor; 暗潮、间谍：低音半音下行 1 7 b7 6; 流行/电影; 下行线
line_cliche_major; I Imaj7 | I7 IV; major; 温情下行; 流行; 
gospel_walk; I I7/3 | IV #ivo7 | I/5 V7 | I; major; 低音走上去; 福音; 
neo_soul; ii9 | V13b9 | Imaj9 | VI7#9; major; 丝滑; neo soul; 
lofi; ii9 | V13 | Imaj9 | vi9; major; 慵懒; lo-fi; 
trap_minor; i | i | VI | V; minor; 阴冷; trap; 
house_minor; i7 | bVII | bVImaj7 | v7; minor; 深夜律动; house; 
trance; i | VI | III | VII; minor; 振奋、悲壮；四和弦从小调主起; trance/流行; minor_axis,小调万能
future_bass; IVmaj9 | Vadd6 | iii7 | vi9; major; 绚烂; future bass; 
bossa; Imaj7 | Imaj7 | II7 | II7 | ii7 | bII7 | Imaj7 | bII7; major; 慵懒摇曳; bossa nova; 
montuno; i7 iv7 | V7 iv7; minor; 热舞，两小节配一轮 clave; salsa; 
pentatonic_cn; Iadd6 | vi7 | IIsus4 | Vsus4 | Iadd6; gong; 宫调，和弦音全在五声里; 国风; 宫调五声
cn_shang; Isus4 | bVIIadd6 | v7 | Isus2; shang; 商调，和弦音全在五声里; 国风; 商调五声
cn_zhi; Isus4 | IVadd6 | Vsus4 | Isus4; zhi; 徵调，和弦音全在五声里; 国风; 徵调五声
cn_yu; i7 | bVIIsus4 | IV7sus4 | bVIIsus2 | i7; yu; 羽调，和弦音全在五声里; 国风; 羽调五声,羽调国风
guofeng_pop; I | vi | ii | V; major; 国风流行：功能和声，带 4 与 7; 流行; 国风流行,国风
sus_ambient; Isus2 | IVsus2 | vi7sus4 | Vsus4; major; 悬停、空灵; 氛围; 
quartal_modal; i11 | IV9sus4 | i11 | IV9sus4; dorian; 冷、现代; 现代爵士; """


def _bars(t):
    out = []
    for b in t.split("|"):
        m = re.fullmatch(r"\s*(\S+)\*(\d+)\s*", b)
        out += [m[1]] * int(m[2]) if m else [" ".join(b.split())]
    return " | ".join(out)


for _l in _PROG.split("\n"):
    _n, _ch, _m, _u, _st, _al = (x.strip() for x in _l.split(";"))
    assert _n not in PROGRESSIONS, _n
    PROGRESSIONS[_n] = Progression(_n, _bars(_ch), _m, _u, _st, tuple(a.strip() for a in _al.split(",") if a.strip()))
    for _a in (_n,) + PROGRESSIONS[_n].aliases:
        assert _norm(_a) not in _PALIAS, f"进行别名重复：{_a}"
        _PALIAS[_norm(_a)] = _n
_PGONE = {"minorclimb": "minor_rock", "minor151": "minor_1451"}      # 改过名的：报错时直说


def progression(name) -> Progression:
    k = _norm(name)
    if k in _PALIAS: return PROGRESSIONS[_PALIAS[k]]
    if k in _PGONE: raise TheoryError(f"和弦进行 '{name}' 名不副实，已改名 {_PGONE[k]}")
    raise TheoryError(f"和弦进行 '{name}' 不认识。最接近：{'、'.join(_closest(k, _PALIAS)) or '无'}；全表：python -m yue.theory --doc")


# ───────────────────────── 文档 / 自测 ─────────────────────────
def doc() -> str:
    o = ["# 乐理模块参考", "", (__doc__ or "").strip(), "", f"## 音阶（{len(SCALES)} 个，另有任意 Nedo、cents:…、steps:…）", "",
         "| 名字 | 别名 | 半音 | 级数编号 | 类 | 说明 |", "|---|---|---|---|---|---|"]
    lab = lambda l: str(l) if isinstance(l, int) else ("b" if l[1] < 0 else "#") + str(l[0])
    for s in SCALES.values():
        o.append(f"| {s.name.replace('|', '')} | {'、'.join(s.aliases)} | {' '.join(f'{x:.4g}' for x in s.steps)} | {' '.join(map(lab, s.labels))} | {s.family} | {s.doc} |")
    o += ["", "## 和弦后缀", "", "罗马数字与绝对和弦通用：" + " ".join(f"`{x}`" for x in SUFFIXES if x), "", "| 例（C 大调） | 和弦 | 半音 |", "|---|---|---|"]
    for t in ("I", "ii7", "IVmaj7", "V7", "V7alt", "V13", "V9sus", "viio7", "viiø7", "V7/V", "viio7/ii", "I/3", "V7/7", "N6", "It6", "Ger6", "Fr6", "Iadd6", "ii7/V", "subV7", "IV/^5", "II/b7", "E5", "Bbmaj7#11"):
        c = parse_chord(t, "C"); o.append(f"| {t} | {c.symbol} | {' '.join(map(str, c.intervals))} |")
    o += ["", "## 配置 voice(style)", "", "| 名字 | 说明 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in VOICINGS.items()] + ["| satb | 四部写作（S A T B 音域，倾向音、重复音、平行五八、增二度、终止四六都按规矩） |"]
    o += ["", "## 律制 tuning(name)", "", "| 名字 | 说明 |", "|---|---|"] + [f"| {k} | {v[2]} |" for k, v in TUNINGS.items()]
    o += ["| 19edo 等 | 任意等分，以主音为起点吸附 |", "| cents:… / ratios:… | 自定义 |", "", f"## 和弦进行（{len(PROGRESSIONS)} 个；¦ 为小节线）", "",
          "| 名字 | 别名 | 和弦 | 调式 | 用途/情绪 | 风格 |", "|---|---|---|---|---|---|"]
    o += [f"| {p.name} | {'、'.join(p.aliases)} | {p.chords.replace('|', '¦')} | {p.mode} | {p.use} | {p.style} |" for p in PROGRESSIONS.values()]
    return "\n".join(o)


def _more_tests(eq, raises, K, P):
    """审计指出过的每一处，一处一例"""
    # D2 级数
    for key, d, a, part, what in (("C", 0, 0, "7,", "0 级"), ("A harmonic_minor", 7, 1, "导音", "和声小调 #7"), ("D dorian", 7, -1, "第 6 级", "多利亚 b7"), ("C", 3, 1, "第 4 级", "大调 #3"), ("A minor", 3, -1, "第 2 级", "小调 b3"),
                                  ("A minor", 7, -1, "已经是降的", "小调 b7"), ("C 宫", 4, 0, "清乐", "宫调写 4"), ("A minor pentatonic", 2, 0, "没有第 2 级", "小调五声写 2")): raises(lambda: K(key).note(d, a), part, what)
    for key, d, a, nm in (("C", 1, 1, "C#4"), ("C", 2, 1, "D#4"), ("C", 5, 1, "G#4"), ("C", 6, -1, "Ab4"), ("A minor", 4, 1, "D#5"), ("A minor", 7, 1, "G#5"), ("D dorian", 1, 1, "D#4"), ("D dorian", 4, 1, "G#4"), ("C 清乐", 4, 0, "F4"), ("C desh", 7, 1, "B4"), ("C desh", 7, 0, "Bb4"), ("C desh", 8, 0, "C5"),
                          ("C blues", 5, -1, "Gb4"), ("G bebop_dominant", 8, 0, "G5"), ("C whole_tone", 5, 0, "Ab4"), ("C whole_tone", 7, 0, "C5"), ("F# major", 7, 0, "E#5"), ("C 都节", 7, 0, "Bb4"), ("C nahawand", 7, 1, "B4")):
        m, dia = K(key).note(d, a); eq(note_name(m, dia), nm, f"{key} 的 {_accstr(a)}{d}")
    eq((K("C").dia(1), K("A minor").dia(7, 1), K("C 19edo").dia(7)), (28, 39, 30), "dia：C4=28、G#5=39、19 平均第 7 级拼 E"); eq(round(K("C 19edo").pitch(1, 1), 4), 60.6316, "19 平均的 # 是一步"); raises(lambda: K("C bp").note(1, 1), "周期", "BP 没有 #")
    eq([K("C 宫").shift(3, 1), K("C 宫").shift(6, 1), K("C 宫").shift(1, -1), K("C").shift(7, 2), K("C blues").shift(4, 1), K("C desh").shift(7, 1), K("C 都节").shift(6, 1), K("C whole_tone").shift(6, 1), K("C 清乐").shift(3, 1)], [5, 8, -1, 9, 5, 8, 8, 7, 4], "shift 沿本调实有的音")
    eq([[K("C 宫").mirror(d, 3) for d in (1, 2, 3, 5)], [K("C").mirror(d, 1) for d in (1, 5, 8)], [K("C chromatic").pitch(K("C chromatic").mirror(d, 1)) for d in (1, 5, 8, 13)]], [[6, 5, 3, 2], [1, -3, -6], [60.0, 56.0, 53.0, 48.0]], "mirror")
    # 调名不丢、文法
    for s, nm, dec in (("C raga darbari", "darbari", "raga darbari"), ("C bageshri", "bageshri", "bageshri"), ("C raga marwa", "marwa", "raga marwa"), ("C thaat marwa", "thaat_marwa", "thaat marwa"), ("C 阴旋", "miyako_bushi", "阴旋"), ("C 云井", "kumoi_joshi", "云井"), ("D segah", "turkish_segah", "segah"), ("D hicaz", "turkish_hicaz", "hicaz"), ("G 苦音", "kuyin", "苦音"), ("G 乙反", "kuyin", "乙反"), ("C nahawand murassa", "nahawand_murassa", "nahawand murassa")):
        k = K(s); eq((k.scale.name, k.declared), (nm, dec), s)
    eq((K("C raga marwa").outside(5), K("C thaat marwa").outside(5)), (True, False), "marwa 无 5，thaat 有"); eq((K("C raga khamaj").contains(71), K("C raga khamaj").contains(70)), (True, True), "khamaj 两个 7")
    g = K("C raga bageshri").grammar; eq((7 in g.up, 7 in g.down, g.vadi, g.samvadi), (False, True, 5, 0), "bageshri 上行无 5"); eq(K("D bayati").grammar.vadi, 5, "bayati 的 ghammaz"); eq(K("C").grammar, None, "大调没有文法")
    g = K("C 宫").grammar; eq((g.trad, g.up, g.extra), ("中国", (0, 2, 4, 7, 9), ()), "宫"); g = K("C 清乐").grammar; eq(g.extra, (5, 11), "清乐的偏音"); g = K("A 雅乐羽").grammar; eq((g.up, g.extra), ((0, 3, 5, 7, 10), (2, 9)), "雅乐羽的偏音")
    eq(K("C pentatonic").grammar, None, "欧美说的五声不套宫调"); g = K("G 苦音").grammar; eq((g.extra, g.vadi), ((2, 9), 5), "苦音骨干 1 3 4 5 7"); eq(K("C 都节").grammar.rests, (0, 5, 7), "都节核音")
    g = K("C slendro_sanga").grammar; eq((g.trad, g.finals), ("甘美兰", (7.17, 0)), "sanga 锣音 5"); eq(K("C pelog_barang").outside(1), True, "barang 不用 1"); eq(K("C slendro").scale.steps[1], 2.31, "slendro 实测")
    eq(all(K(f"C {x}").grammar for x in list(_modes.RAGA) + list(_modes.MAQAM) + list(_modes.JAPAN)), True, "modes 里每个调名都能直接当 key 用")
    # D3 罗马数字
    for tok, key, part, what in (("I6", "C", "I/3", "裸 6"), ("viio6", "C", "viio/3", "viio6"), ("ii6", "C", "iiadd6", "ii6"), ("iv6", "C minor", "iv/3", "iv6"), ("V6/5", "C", "V65", "V6/5"), ("IV/V", "C", "IV/^5", "IV/V"), ("bVI/bVII", "C", "/^7", "bVI/bVII"), ("V7/1", "C", "/^1", "/1"), ("I/^9", "C", "1..7", "/^9")): raises(lambda: parse_chord(tok, key), part, what)
    for key, tok, sym, pcs in (("A harmonic_minor", "VII", "G", [2, 7, 11]), ("A harmonic_minor", "III", "C", [0, 4, 7]), ("A melodic_minor", "VI", "F", [0, 5, 9]), ("A harmonic_minor", "viio7", "G#dim7", [2, 5, 8, 11]), ("C blues", "VI7", "A7", [1, 4, 7, 9]), ("C blues", "iii7", "Em7", [2, 4, 7, 11]),
                               ("C", "IV/^5", "F/G", [0, 5, 7, 9]), ("A minor", "V/^1", "E/A", [4, 8, 9, 11]), ("C", "V/7", "G/F", [2, 5, 7, 11]), ("C", "II/b7", "D/C", [0, 2, 6, 9]), ("C lydian", "II/^1", "D/C", [0, 2, 6, 9]), ("C", "Ger6/V", "Eb7", [1, 3, 7, 10]), ("C", "N6/V", "Ab/C", [0, 3, 8]), ("C", "ii7/V", "Am7", [0, 4, 7, 9]), ("C", "iiø7/ii", "Em7b5", [2, 4, 7, 10]),
                               ("C", "subV7", "Db7", [1, 5, 8, 11]), ("C", "subV7/V", "Ab7", [0, 3, 6, 8]), ("C", "CmΔ", "CmΔ", [0, 3, 7, 11]), ("C", "C-Δ", "C-Δ", [0, 3, 7, 11]), ("C", "Csus9", "Csus9", [0, 2, 5, 7, 10]), ("C", "Vsus9", "Gsus9", [0, 2, 5, 7, 9]), ("C", "C6", "C6", [0, 4, 7, 9]), ("C", "V43", "G7/D", [2, 5, 7, 11])):
        try: c = P(tok, key); eq((c.symbol if tok not in ("iiø7/ii",) else sym, c.pcs()), (sym, pcs), f"{key}: {tok}")
        except TheoryError as e: eq(str(e), None, f"{key}: {tok}")
    eq([bool(P(t, k).note) for t, k in (("ii", "C minor"), ("VII", "A harmonic_minor"), ("C#5", "C"), ("V7alt", "C"), ("V/7", "C"), ("I", "C"), ("iio", "C minor"), ("VII", "A minor"), ("vii7", "C"), ("viiø7", "C"))], [True, True, True, True, True, False, False, False, True, False], "没按字面理解的写进 note")
    eq([P(x, "C minor").roman for x in ("E", "Eb", "A7", "Bdim7", "Ab")], ["nIII", "bIII", "nVI7", "viio7", "bVI"], "小调里反推的罗马数字能原样读回"); eq((P("V7/N").symbol, bool(P("I65").note), bool(P("Vb9").note), bool(P("V65").note)), ("Ab7", True, True, False), "V7/N、I65、Vb9")
    for cs, k in (("I V7alt I", "C"), ("ii7 Dm7/G Imaj7", "C"), ("ii9 V13 Imaj9 VI7b9 ii7", "C")): r = satb(cs.split(), k); eq(satb_check(r, cs.split(), k), [], f"四声部放得下 {cs} {r}")
    eq([P(t, "C").func for t in "I ii V7 viio7 V7/ii viio7/V N6 Ger6 Ger6/V II7 #ivo7 bII7 F/G Dm7/G subV7/V vi".split()], ["T", "S", "D", "D", "D/ii", "D/V", "S", "S", "S/V", "D/V", "D/V", "D", "D", "D", "D/V", "T"], "功能")
    c = P("V7", "C"); eq([c.member(x) for x in (1, 3, 5, 7, 8, 9, 2)], [0, 4, 7, 10, 12, None, None], "member"); eq([P("Gsus4").member(3), P("G9sus4").member(3), P("Csus2").member(3), P("C9").member(2), P("C").member(7), P("C5").member(3), P("C7alt").member(5)], [5, 5, 2, 2, None, None, 8], "挂留的 3、互通的 9 与 2")
    eq([(c.root_dia, c.bass_dia) for c in (P("V7/3", "A"), P("bVI", "C"), P("Ger6", "C"), P("V7/vi", "C"), P("IV/^5", "Eb"))], [(2, 4), (5, 5), (5, 5), (2, 2), (5, 6)], "根音、低音字母")
    k = K("C"); eq([k.spell(68, P("V7/vi")), k.spell(63, P("V7/iii")), k.spell(61, P("V7/ii")), K("A minor").spell(75, P("V7/V", "A minor")), k.spell(61), k.spell(63), k.spell(68), k.spell(66, P("Ger6"))], ["G#4", "D#4", "C#4", "D#5", "C#4", "Eb4", "Ab4", "F#4"], "按和弦拼写")
    eq([P("V", "E minor").leading, P("V/V").leading, P("viio7/ii").leading, P("v", "C minor").leading, P("bII7").leading, P("I").leading], [3, 6, 1, None, None, None], "导音按局部调")
    # 排列：每条被指出的错
    pc = lambda v: {round(x) % 12 for x in v}; at = lambda c, v, r: next((x for x in v if round(x - c.root_pc) % 12 == r), None)
    for st in ("close", "drop2", "drop3", "drop24", "spread", "rootless", "shell", "block"):
        c = P("C7#9"); v = voice(c, st, 43, 84); eq(at(c, v, 4) < at(c, v, 3) if at(c, v, 3) else None, True, f"7#9 的 #9 在三音之上：{st} {v}")
    BAD = lambda c, v: [(a, b) for i, a in enumerate(v) for b in v[i + 1:] if round(b - a) in (13, 25) and not (c.quality in ("dom", "sus") and round(a - c.root_pc) % 12 == 0)]
    for t in "C6 C69 Cmaj7 Cmaj9 Cmaj7#11 Cmaj13 Cm7 Cm9 Cm11 Cm6 CmM7 C7 C9 C13 C7#11 C13#11 C7#9 C7b9 C13b9 C7b13 C7b9b13 C7alt C11 C7sus4 C9sus4 Cm7b5 Cdim7 Cmaj7#5".split():
        for ks in ("C", "F", "Bb", "C minor"):
            c = P(t, ks); gd = {x % 12 for x in (c.member(3), _sev(c)) if x is not None}; nm = {x % 12 for _, x in _named(c)}
            for st in VOICINGS:
                try: v = voice(c, st, 45, 80)
                except TheoryError as e:
                    if st in ("so_what", "upper"): continue
                    eq(f"{t} {st} {e}", None, "排列"); continue
                rel = {x for x in ((round(y - c.root_pc)) % 12 for y in v)}
                if BAD(c, v): eq((ks, t, st, v), None, "小九度")
                if st != "cluster" and v[-1] - v[-2] == 1: eq((ks, t, st, v), None, "顶上两声隔半音")
                if st not in ("triad", "power", "cluster") and gd - rel: eq((ks, t, st, v), None, "丢三、七音")
                if st in ("close", "open", "drop2", "drop3", "drop24", "shell", "rootless", "spread", "block") and nm - rel: eq((ks, t, st, v), None, "丢写明的延伸音")
                if st == "cluster" and any(b - a > 2 for a, b in zip(v, v[1:])): eq((ks, t, st, v), None, "音簇不相邻")
    eq((tensions(P("subV7"))[0], tensions(P("ii7"))[1], tensions(P("IVmaj7"))[0], 11 in tensions(P("C6"))[0]), ((2, 6, 9), (9,), (2, 6, 9), False), "可用延伸：三全音代理取利底亚属、ii7 避 13、IV 可 #11、C6 不加大七")
    names = lambda t, st, lo=48, hi=76: " ".join(K("C").spell(x, P(t)) for x in voice(P(t), st, lo, hi))
    eq([names("G11", "shell", 40, 72), names("C5", "drop2"), names("Dm7", "quartal", 48, 70), names("Cmaj7#11", "rootless", 48, 70), names("Dm7", "so_what", 48, 72), names("Cmaj7", "so_what", 48, 74)], ["G2 F3 C4", "C4 G4 C5", "D3 G3 C4 F4", "E3 F#3 B3 D4", "D3 G3 C4 F4 A4", "E3 A3 D4 G4 B4"], "几个标准排列")
    c = P("G7"); eq([sorted(pc(voice(c, f"upper:{x}", 48, 84)) - {5, 11}) for x in ("II", "bVI", "bII", "bV")], [[1, 4, 9], [3, 7, 10], [0, 3, 8], [1, 8]], "指定上层三和弦"); raises(lambda: voice(c, "close:II"), "upper", "只有 upper 能指定")
    v = voice(P("Cmaj9"), "upper", 48, 84); eq(0 in pc(v), False, f"大七的上层不含根音 {v}"); v = voice(P("Cmaj7"), "block", 48, 80); eq((len(v), v[-1] - v[0]), (5, 12), "block 八度重复旋律")
    for r_ in "C Db D Eb E F Gb G Ab A Bb B".split():               # 轨道默认音域（C4 起 19 个半音）里什么和弦都放得下
        for q_ in ("7#9", "7alt", "5", "13", "maj7", "m7b5", "/5"):
            v = voice(P(r_ + q_), "close", 60, 79); eq(v[0] >= 55 and v[-1] <= 84, True, f"{r_}{q_} {v}")
    # 四声部
    for key in ("A minor", "C minor", "E minor", "G minor", "D minor", "F# minor"):
        for prog in ("i VI V i", "i VI V7 i", "i VI viio7 i", "i iv V i", "i iio/3 V7 i", "i N6 V i", "i iv/3 V i", "i VI iio/3 V7 i"):
            cs = prog.split(); r = satb(cs, key); eq(satb_check(r, cs, key), [], f"SATB {key} {prog} {r}")
    for key in ("C", "F", "G", "D", "Bb", "A", "Eb", "C minor", "D minor", "G minor"):
        cs = ("I ii/3 I64 V7 I" if "minor" not in key else "i iio/3 i64 V7 i").split(); r = satb(cs, key); eq(satb_check(r, cs, key), [], f"终止四六 {key} {r}")
    for key, prog in (("C", "I V/V V I"), ("C", "I viiø7 I"), ("C", "I viio/3 I/3"), ("C", "I V/3 vi"), ("C", "I IV V vi"), ("C", "I V7/IV IV V7 I"), ("C", "I V43 I/3 IV V7 I"), ("C", "I V42 I/3 IV V I"), ("G", "I vi IV ii V7 I"), ("C minor", "i i/3 iv V7 VI")):
        cs = prog.split(); r = satb(cs, key); eq(satb_check(r, cs, key), [], f"SATB {key} {prog} {r}")
    import random
    rnd = random.Random(7); NX = {"I": "V IV V7 vi ii/3 V65 viio/3 V43 V/V V7/IV V7/ii IV/3 ii7 V/3 V7/vi", "V": "I vi V7", "I/3": "IV ii/3 V ii65", "IV": "V V7 I64 viio/3 I V7/V", "V7": "I vi", "vi": "ii IV ii/3 V7/V ii65", "ii": "V V7", "ii/3": "V V7 I64 V7/V", "V65": "I", "viio/3": "I I/3", "V43": "I I/3", "V42": "I/3",
          "IV/3": "V65 V/3", "I64": "V V7", "V/V": "V", "V7/V": "V V7 I64", "V7/IV": "IV", "V7/ii": "ii ii/3", "ii7": "V V7 V43", "ii65": "V V7 I64", "V/3": "I vi", "V7/vi": "vi", "i": "V iv V7 VI iio/3 V65 viio/3 V43 VII v/3 III N6 Ger6 iv/3 viio7", "i/3": "iv iio/3 V", "iv": "V V7 i64 iio/3", "VI": "iv iio/3 N6 V III", "iio/3": "V V7 i64",
          "i64": "V V7", "VII": "III", "III": "VI iv", "N6": "V V7 i64", "Ger6": "i64", "It6": "V", "Fr6": "V", "iv/3": "V It6 Fr6", "v/3": "iv/3 VI", "viio7": "i"}
    for i in range(40):                                               # 随机走 40 条符合功能的进行，换着调写，一处毛病都不许有
        mn = i % 2; low = lambda t: (t if not mn or t[0].islower() else {"I": "i", "I/3": "i/3", "vi": "VI"}.get(t, t)); key = rnd.choice("C D E F G A Bb Eb".split()) + (" minor" if mn else ""); cs = ["i" if mn else "I"]
        while len(cs) < 8 or cs[-1] not in ("I", "i"):
            t = low(rnd.choice(NX[cs[-1]].split())); cs.append("VI" if mn and t == "vi" else t)
            if len(cs) > 24: break
        r = satb(cs, key); eq(satb_check(r, cs, key), [], f"SATB {key} {' '.join(cs)}")
    v = satb(["i", "N6", "V", "i"], "C minor")[1]; eq(sum(round(x) % 12 == 5 for x in v), 2, f"N6 重复低音 {v}"); v = satb(["I", "viiø7", "I"], "C")[1]; eq(pc(v), {11, 2, 5, 9}, f"viiø7 不缺音 {v}")
    r = satb(["I", "V", "V7", "I"], ["C", "C", "E", "E"]); eq(satb_check(r, ["I", "V", "V7", "I"], ["C", "C", "E", "E"]), [], "逐和弦用当时的调"); eq(_tend(P("V", "E"), P("I", "E")) != [], True, "E 大调的导音")
    A = K("A minor"); W = lambda *names: [float(parse_note(x)) for x in names]
    for vs, cs, key, part in (([W("F2", "F3", "C4", "A4"), W("E2", "G#3", "B3", "E4")], ["VI", "V"], "A minor", "增二度"), ([W("E3", "G#3", "B3", "G#4")], ["V"], "A minor", "重复导音"), ([W("G2", "F3", "B3", "F4")], ["V7"], "C", "重复七音"), ([W("C3", "E3", "C4", "E5")], ["I"], "C", "间距"),
                              ([W("G2", "G3", "C4", "E4"), W("G2", "G3", "B3", "F4")], ["I64", "V7"], "C", "六度"), ([W("B2", "D4", "A4", "D5")], ["viiø7"], "C", "缺"), ([W("C3", "G3", "C4", "E4"), W("D3", "A3", "D4", "F4")], ["I", "ii"], "C", "平行"), ([W("C3", "G3", "C4", "E4"), W("F3", "A3", "C4", "C5")], ["I", "IV"], "C", "隐伏"),
                              ([W("G2", "D4", "G4", "B4"), W("C3", "C4", "G4", "G4")], ["V", "I"], "C", "导音")): eq(part in "；".join(satb_check(vs, cs, key)), True, f"satb_check 该报“{part}”：{satb_check(vs, cs, key)}")
    eq([x for x in satb_check([W("C3", "G3", "C4", "E4"), W("B2", "G3", "D4", "G4"), W("A2", "A3", "C4", "E4")], ["I", "V/3", "vi"], "C") if "导音" in x], [], "低音 1–7–6 不算导音未解决")
    eq([parallels([48, 55], [50, 57]), parallels([48, 55], [43, 62]), parallels([60, 60], [62, 62]), parallels([48, 55], [48, 55])], [[(0, 1, 5, "平行")], [(0, 1, 5, "反向")], [(0, 1, 1, "平行")], []], "平行、反向、同度分开")
    # 进行表
    eq([progression(x).bars for x in ("blues_12", "jazz_blues", "minor_blues", "bird_blues", "blues_quick", "blues_8", "blues_16", "rhythm_changes_a", "rhythm_bridge", "rhythm_changes", "giant_steps", "folia", "autumn_leaves", "modal_aaba")], [12, 12, 12, 12, 12, 8, 16, 8, 8, 32, 16, 16, 8, 32], "小节数与名目相符")
    eq([progression(x).chords.split(" | ")[4].split()[0] for x in ("blues_12", "jazz_blues", "bird_blues", "blues_quick", "minor_blues")], ["IV7"] * 4 + ["iv7"], "第 5 小节到 IV"); eq([c.symbol for c in progression("jazz_blues").parse("C blues")][8], "A7", "布鲁斯键里 VI7 = A7")
    base = lambda n, k: [K(k).spell(48 + c.bass(), c)[:-1] for c in progression(n).parse(k)]
    eq((base("line_cliche", "A minor"), base("lament", "C minor"), base("lydian_wonder", "C lydian")), (["A", "G#", "G", "F#"], ["C", "B", "Bb", "A", "Ab", "G"], ["C", "C"]), "低音线")
    for n in ("pentatonic_cn", "cn_yu", "cn_zhi", "cn_shang"): k = progression(n).key("C"); eq(all(k.contains(60 + p) for c in progression(n).parse(k) for p in c.pcs()), True, f"{n} 全在五声里")
    for n in ("quartal_modal", "house_minor", "dorian_vamp"): k = progression(n).key("C"); eq(all(k.contains(60 + p) for c in progression(n).parse(k) for p in c.pcs()), True, f"{n} 全在调内")
    eq(len({p.chords + p.mode for p in PROGRESSIONS.values()}), len(PROGRESSIONS), "没有两条相同的进行"); raises(lambda: progression("minor_151"), "minor_1451", "改名的进行")
    # 音级集
    raises(lambda: prime_form([0, 3.5, 7]), "整数", "四分音不进集合"); raises(lambda: invert([0, 3.5]), "整数", "倒影收整数")


def _test():
    ok = bad = 0

    def eq(got, want, what):
        nonlocal ok, bad
        same = got == want if not isinstance(want, float) else abs(got - want) < 1e-3
        if same: ok += 1
        else: bad += 1; print(f"  失败 {what}：得 {got}，应为 {want}")

    def raises(f, part, what):
        nonlocal ok, bad
        try: r = f()
        except TheoryError as e:
            if part in str(e): ok += 1; return
            bad += 1; print(f"  失败 {what}：报错没提到 '{part}'：{e}"); return
        bad += 1; print(f"  失败 {what}：没报错，得 {r}")
    K = Key.parse
    eq(len(SCALES) >= 70 and len(PROGRESSIONS) >= 40, True, "数量")
    # 调
    for s, pc, sc in (("D dorian", 2, "dorian"), ("F#m", 6, "minor"), ("Bb major", 10, "major"), ("C", 0, "major"), ("G 徵", 7, "zhi"), ("A maqam rast", 9, "rast"), ("D rast", 2, "rast"),
                      ("Eqb sikah", 3.5, "sikah"), ("1=D 羽", 11, "yu"), ("1=C 小调", 9, "minor"), ("1=C 徵", 7, "zhi"), ("1=G 清乐商", 9, "qingyue_shang"), ("a小调", 9, "minor"), ("C 都节", 0, "miyako_bushi"), ("B blues", 11, "blues"), ("Bb blues", 10, "blues"), ("E 19edo", 4, "19edo"), ("1=D", 2, "major"),
                      ("G raga bhupali", 7, "bhupali"), ("D 燕乐宫", 2, "yanyue_gong"), ("Cb", 11, "major")):
        k = K(s); eq((k.tonic_pc, k.scale.name), (pc, sc), s)
    k = K("D dorian"); eq([k.pitch(i) for i in range(1, 9)], [62, 64, 65, 67, 69, 71, 72, 74], "D dorian 音高")
    eq(K("B").pitch(1), 71.0, "主音落 B4"); eq(K("C").pitch(0), 59.0, "级数 0"); eq(K("C").pitch(-6), 48.0, "级数 -6"); eq(K("A minor").pitch(7, 1), 80.0, "小调导音")
    g = K("C 宫"); eq([g.pitch(i) for i in (1, 2, 3, 5, 6, 8)], [60, 62, 64, 67, 69, 72], "宫"); eq((g.outside(4), g.outside(5)), (True, False), "宫缺级")
    y = K("A yu"); eq([y.pitch(i) for i in (1, 3, 4, 5, 7)], [69, 72, 74, 76, 79], "羽"); eq(K("D rast").pitch(3), 65.5, "rast 三级")
    eq(K("C blues").pitch(5, -1), 66.0, "蓝调 b5"); eq(K("C blues").degree_of(66), (5, -1.0, 0), "蓝调 b5 反查"); eq(K("C octatonic").pitch(9), 72.0, "八声 9=高八度"); eq(K("C 31edo").pitch(32), 72.0, "31edo")
    eq(K("C").degree_of(66), (4, 1.0, 0), "F#=#4"); eq(K("C").degree_of(70), (7, -1.0, 0), "Bb=b7"); eq(K("C").degree_of(59), (7, 0.0, -1), "B3"); eq(K("A minor").degree_of(80), (7, 1.0, 0), "G#=#7")
    for s in list(SCALES) + ["19edo", "cents:0,150,400,700"]:
        for tn in ("C", "F#", "B"):
            k = K(f"{tn} {s}")
            for m in np.arange(40, 90, 0.5 if tn == "C" else 1): 
                if abs(k.pitch(*k.degree_of(m)) - m) > 1e-5: eq((s, tn, m, k.degree_of(m)), None, "degree_of 往返"); break
            for i in range(-9, 10):
                a = k._at(3); b = k.step(a, i)
                if abs(b - k._at(3 + i)) > 1e-5: eq((s, i, b), k._at(3 + i), "step"); break
    k = K("C"); eq([k.step(60, 2), k.step(60, -1), k.step(66, 1), k.step(66, -1), k.step(70, -1), k.step(70, 1)], [64, 59, 67, 64, 69, 72], "step")
    eq([g.step(65, 1), g.step(65, -1), g.step(64, 1)], [67, 64, 67], "五声 step"); eq(K("C blues").step(65, 1), 67.0, "蓝调 step 不走 b5")
    eq([K("F# major").spell(65), K("C minor").spell(63), K("C").spell(66), K("Cb").spell(71)], ["E#4", "Eb4", "F#4", "Cb5"], "拼写"); eq(parse_note("Eqb4"), 63.5, "音名")
    # 和弦
    for key, tok, sym, pcs in (
        ("C", "I", "C", [0, 4, 7]), ("C", "ii", "Dm", [2, 5, 9]), ("C", "iii", "Em", [4, 7, 11]), ("C", "V7", "G7", [2, 5, 7, 11]), ("C", "viio7", "Bdim7", [2, 5, 8, 11]), ("C", "viiø7", "Bø7", [2, 5, 9, 11]),
        ("C", "bVII", "Bb", [2, 5, 10]), ("C", "IVmaj7", "Fmaj7", [0, 4, 5, 9]), ("C", "i9", "Cm9", [0, 2, 3, 7, 10]), ("C", "V7b9", "G7b9", [2, 5, 7, 8, 11]), ("C", "V7#9", "G7#9", [2, 5, 7, 10, 11]),
        ("C", "V7alt", "G7alt", [3, 5, 7, 8, 10, 11]), ("C", "IV13", "F13", [0, 2, 3, 5, 7, 9]), ("C", "Iadd6", "Cadd6", [0, 4, 7, 9]), ("C", "Iadd9", "Cadd9", [0, 2, 4, 7]), ("C", "Vsus4", "Gsus4", [0, 2, 7]),
        ("C", "V9sus", "G9sus", [0, 2, 5, 7, 9]), ("C", "ii7b5", "Dm7b5", [0, 2, 5, 8]), ("C", "bII7", "Db7", [1, 5, 8, 11]), ("C", "N6", "Db/F", [1, 5, 8]), ("C", "It6", "Ab7no5", [0, 6, 8]),
        ("C", "Ger6", "Ab7", [0, 3, 6, 8]), ("C", "Fr6", "Ab7b5", [0, 2, 6, 8]), ("C", "I+", "C+", [0, 4, 8]), ("C", "io", "Cdim", [0, 3, 6]), ("C", "V7/V", "D7", [0, 2, 6, 9]), ("C", "viio7/ii", "C#dim7", [1, 4, 7, 10]),
        ("C", "V7/vi", "E7", [2, 4, 8, 11]), ("C", "V7/7", "G7/F", [2, 5, 7, 11]), ("C", "V7/V/3", "D7/F#", [0, 2, 6, 9]), ("C", "IIm7", "Dm7", [0, 2, 5, 9]), ("C", "V65", "G7/B", [2, 5, 7, 11]), ("C", "I64", "C/G", [0, 4, 7]),
        ("C minor", "VI", "Ab", [0, 3, 8]), ("C minor", "bVI", "Ab", [0, 3, 8]), ("C minor", "VII", "Bb", [2, 5, 10]), ("C minor", "III", "Eb", [3, 7, 10]), ("C minor", "viio7", "Bdim7", [2, 5, 8, 11]),
        ("C minor", "#viio7", "Bdim7", [2, 5, 8, 11]), ("C minor", "viø7", "Aø7", [0, 3, 7, 9]), ("C minor", "nIII", "E", [4, 8, 11]), ("C dorian", "VI", "Ab", [0, 3, 8]), ("C dorian", "nVI", "A", [1, 4, 9]), ("E", "bVI", "C", [0, 4, 7]), ("F# minor", "V7", "C#7", [1, 5, 8, 11]),
        ("C", "Dm9", "Dm9", [0, 2, 4, 5, 9]), ("C", "F#7b9", "F#7b9", [1, 4, 6, 7, 10]), ("C", "C/E", "C/E", [0, 4, 7]), ("C", "Bbmaj7#11", "Bbmaj7#11", [2, 4, 5, 9, 10]), ("C", "Asus2", "Asus2", [4, 9, 11]),
        ("C", "E5", "E5", [4, 11]), ("C", "N.C.", "N.C.", []), ("C", "{0,1,4,6}", "{0,1,4,6}", [0, 1, 4, 6]), ("C", "T3{0,1,4,6}", "T3{0,1,4,6}", [3, 4, 7, 9]), ("C", "CmM7", "CmM7", [0, 3, 7, 11]), ("C", "Dm7(11)", "Dm7(11)", [0, 2, 5, 7, 9]), ("C", "V7(9,13)", "G7(9,13)", [2, 4, 5, 7, 9, 11]), ("C", "CmMaj7", "CmMaj7", [0, 3, 7, 11]), ("C", "C(b9)", "C(b9)", [0, 1, 4, 7]), ("C", "C6/9", "C69", [0, 2, 4, 7, 9]),
        ("C", "C/D", "C/D", [0, 2, 4, 7]), ("C", "G7(b9,b13)", "G7(b9,b13)", [2, 3, 5, 7, 8, 11]), ("C", "Imaj9", "Cmaj9", [0, 2, 4, 7, 11]), ("C", "bIII+", "Eb+", [3, 7, 11]), ("C", "Bm7b5", "Bm7b5", [2, 5, 9, 11])):
        try: c = parse_chord(tok, key); eq((c.symbol, c.pcs()), (sym, pcs), f"{key}: {tok}")
        except Exception as e: eq(repr(e), None, f"{key}: {tok}")
    eq(parse_chord("I/3", "C").bass_pc, 4.0, "I/3"); eq([parse_chord(x, "C").roman for x in ("Dm7", "Bb", "F#dim7", "G7")], ["ii7", "bVII", "#ivo7", "V7"], "反推罗马")
    eq([k.diatonic(i, 4).symbol for i in range(1, 8)], ["Cmaj7", "Dm7", "Em7", "Fmaj7", "G7", "Am7", "Bm7b5"], "调内七和弦")
    eq([c.symbol for c in parse_progression("I-V-vi-IV | D-7 - G7 → Cmaj7", "C")], ["C", "G", "Am", "F", "D-7", "G7", "Cmaj7"], "进行分隔符")
    raises(lambda: K("D doriann"), "dorian", "拼错调式"); raises(lambda: K("a"), "歧义", "小写"); raises(lambda: K("H"), "A–G", "H"); raises(lambda: parse_chord("V7x9", "C"), "V7", "坏后缀"); raises(lambda: parse_chord("C2", "C"), "sus2", "C2")
    raises(lambda: parse_chord("am7", "C"), "大写", "小写音名"); raises(lambda: voice(parse_chord("I", "C"), "drop4"), "drop", "坏配置"); raises(lambda: voice(parse_chord("G7", "C"), "so_what"), "quartal", "属和弦不用 so_what"); raises(lambda: tuning("wreckmeister"), "werckmeister", "坏律制"); raises(lambda: progression("andalucian"), "andalusian", "坏进行")
    eq(progression("axis").roman, "I | V | vi | IV", "进行的小节写法")
    # 进行全部可解析
    for p in PROGRESSIONS.values():
        try: cs = p.parse("D"); eq(len(cs), len([t for t in p.chords.replace("|", " ").split() if t != "-"]), p.name)
        except Exception as e: eq(str(e), None, p.name)
    # 配置
    P = lambda t, key="C": parse_chord(t, key)
    pc = lambda v: sorted({_num(x % 12) for x in v})
    v = voice(P("Cmaj7"), "drop2", 48, 76); s = sorted(v); eq(pc(v), [0, 4, 7, 11], "drop2 音齐"); eq(12 < s[-1] - s[0] <= 17, True, f"drop2 跨度 {v}")
    v = voice(P("G7"), "shell", 40, 70); eq((v[0] % 12, pc(v)), (7.0, [5, 7, 11]), "shell")
    for t, w in (("Bb7", [2, 8, 10]), ("Cm7", [0, 3, 10]), ("F6", [2, 5, 9]), ("Gm6", [4, 7, 10]), ("Ebmaj7", [2, 3, 7]), ("G9", [5, 7, 9, 11])):
        for lo, hi in ((50, 62), (45, 57), (52, 66), (40, 70)): eq(pc(voice(P(t), "shell", lo, hi)), w, f"shell 不管音域多窄都只有根、三、七（六）和写明的延伸音：{t} {lo}–{hi}")
    eq(pc(voice(P("E5"), "power", 45, 53)), [4, 11], "强力和弦放不下也不添三音"); v = voice(P("Dm7"), "rootless", 48, 72); eq(pc(v), [0, 4, 5, 9], "Dm7 无根=F A C E")
    v = voice(P("Em7"), "rootless", 48, 72); eq(6 in pc(v), False, "iii7 无根不加调外 F#"); eq([b - a for a, b in zip(*(lambda q: (q, q[1:]))(voice(P("E5"), "power", 40, 64)))], [7, 5], "power")
    v = voice(P("Dm7"), "quartal", 48, 76); eq(all(4 <= b - a <= 7 for a, b in zip(v, v[1:])), True, f"quartal {v}"); v = voice(P("V7alt"), "upper", 48, 84); eq(len(v), 5, f"upper {v}")
    v = voice(P("C/E"), "close", 48, 76); eq(v[0] % 12, 4.0, "C/E 低音 E"); eq(voice(P("C"), "triad", 60, 72), [60.0, 64.0, 67.0], "C 三和弦")
    v = voice(P("C"), "close", 36, 67); eq(_low_ok(v), True, f"低音区间距 {v}"); v = voice(P("C"), "close", 24, 48); eq(_low_ok(v), True, f"极低音区 {v}")
    n0 = n1 = n2 = 0; res = {}
    for p in PROGRESSIONS.values():
        for st in VOICINGS:
            prev = None
            for c in p.parse("Eb"):
                try: v = voice(c, st, 43, 79, prev)
                except TheoryError as e:
                    if st == "upper" and "缺三音" in str(e) or st == "so_what" and "so_what" in str(e): continue
                    eq(f"{p.name}/{st}/{c.symbol}: {e}", None, "配置"); continue
                n0 += 1
                if not v or v[0] < 43 or v[-1] > 79 or v != sorted(v) or len(set(v)) != len(v): eq((p.name, st, c.symbol, v), None, "越界/重音")
                if prev and st in _CLASSICAL: k1 = len(parallels(prev, v)); n1 += k1; n2 += k1 if len(v) <= 4 and st != 'spread' else 0; res[st] = res.get(st, 0) + k1
                prev = v
    print(f"  配置 {n0} 个和弦；古典类风格残余平行 {n1} 处 {res}，其中 ≤4 声部且非 spread 的 {n2} 处"); eq(n2, 0, "voice 平行五八（≤4 声部）")
    mv = lambda a, b: _move(a, b); a = voice(P("Dm7"), "rootless", 48, 72); b = voice(P("G9"), "rootless", 48, 72, a); eq(mv(a, b) <= 5, True, f"ii–V 平滑 {a}→{b}")
    # 四声部
    for key, prog in (("C", "I IV V7 I"), ("C", "I vi ii/3 V7 I"), ("A minor", "i iv V7 i"), ("C", "I ii/3 I64 V7 I"), ("C minor", "i N6 V7 i"), ("C minor", "i Ger6 V i"), ("G", "I V7/3 I V7/7 I/3 ii/3 V7 I"), ("C minor", "i Ger6 i64 V7 i"), ("C minor", "i Fr6 V i"), ("A minor", "i VI iv V i"),
                      ("C", "I V vi iii IV I IV V I"), ("D", "I V7/vi vi V7/V V7 I"), ("A minor", "i viio7 i iiø7 V7 VI")):
        cs = prog.split(); r = satb(cs, key); eq(satb_check(r, cs, key), [], f"SATB {key} {prog} {r}")
    import time; t0 = time.time(); satb(("I vi ii7 V7 " * 16).split(), "C"); print(f"  SATB 64 和弦 {time.time() - t0:.2f}s")
    tr = 0
    for p in PROGRESSIONS.values():
        if p.style in ("古典", "巴洛克", "古典/浪漫", "浪漫", "古典/流行", "巴洛克/流行", "文艺复兴"):
            cs = p.parse("G"); r = satb(cs, p.key("G")); pr = satb_check(r, cs, p.key("G")); tr += len(pr)
            if pr: print(f"  SATB {p.name}: {pr}")
    eq(tr, 0, "进行表四声部问题数")
    # 律制：fn(midi, dia, key, chord)
    C = K("C"); T = lambda nm, note, key="C", ch=None: tuning(nm)(parse_note(note), dia_at(_LET.index(note[0]), parse_note(note)), K(key), P(ch, key) if ch else None)
    iv = lambda nm, a, b, key="C", ch=None: round(100 * (T(nm, b, key, ch) - T(nm, a, key, ch)), 1)
    for what, got, want in (("纯律大三度", iv("just", "C4", "E4"), 386.3), ("ii 的五度纯", iv("just", "D4", "A4", ch="Dm"), 702.0), ("V7/vi 的大三度", iv("just", "E4", "G#4", ch="V7/vi"), 386.3),
                            ("减五度 64/45", iv("just", "B3", "F4", ch="viio"), 609.8), ("减七里三五音 6/5·… 纯小三度", iv("just", "D4", "F4", ch="viio7"), 294.1), ("#11 = 45/32", iv("just", "F4", "B4", ch="Fmaj7#11"), 590.2),
                            ("增五度 25/16", iv("just", "C4", "G#4", ch="C+"), 772.6), ("增三和弦上方三度也纯", iv("just", "E4", "G#4", ch="C+"), 386.3), ("小六度 8/5", iv("just", "C4", "Ab4", ch="Ab"), 813.7),
                            ("V7 的七度 16/9", iv("just", "G3", "F4", ch="V7"), 996.1), ("ii7 的七度 9/5", iv("just", "D4", "C5", ch="ii7"), 1017.6), ("just7 属七 7/4", iv("just7", "G3", "F4", ch="V7"), 968.8),
                            ("just7 小七仍 9/5", iv("just7", "D4", "C5", ch="ii7"), 1017.6), ("just7 的 ii7 三五七成纯五", iv("just7", "F4", "C5", ch="ii7"), 702.0),
                            ("五度相生 F#", iv("pythagorean", "C4", "F#4"), 611.7), ("五度相生 Gb", iv("pythagorean", "C4", "Gb4"), 588.3), ("中庸大三度", iv("meantone", "C4", "E4"), 386.3), ("中庸 Ab 大调不出狼音", iv("meantone", "Ab3", "C4", "Ab"), 386.3),
                            ("12 键中庸 Ab–C 有狼音", iv("meantone12", "Ab3", "C4", "Ab"), 427.4), ("19 平均大三度 6 步", iv("19edo", "E4", "G#4", ch="V7/vi"), 378.9), ("19 平均 D#", iv("19edo", "B3", "D#4", ch="V7/iii"), 378.9), ("19 平均五度", iv("19edo", "B3", "F#4", ch="V7/iii"), 694.7),
                            ("31 平均大三度 10 步", iv("31edo", "A3", "C#4", ch="V7/ii"), 387.1), ("22 平均大三度 7 步", iv("22edo", "C4", "E4", ch="I"), 381.8), ("22 平均 V7/V 五度", iv("22edo", "D4", "A4", ch="V7/V"), 709.1), ("22 平均 bIII 五度", iv("22edo", "Eb4", "Bb4", ch="bIII"), 709.1),
                            ("17 平均大三度按五度链", iv("17edo", "E4", "G#4", ch="V7/vi"), 423.5), ("19 平均 C#≠Db", iv("19edo", "C#4", "Db4"), 63.2)): eq(got, want, what)
    eq([round(tuning("just@D")(m, d, K("C")), 2) for m, d in ((62, 29), (64, 30), (60, 28), (69, 33))], [62.0, 64.04, 60.18, 69.02], "just@D：D 不动，C 大调不被整体移高")
    eq((K("D 羽").name, K("1=D 羽").name, K("C raga darbari").name, K("Am").name, K("C").name, K("D 羽").transpose(5).name), ("D 羽", "B 羽", "C raga darbari", "A minor", "C major", "G 羽"), "调名按谱上写的显示")
    eq((T("just", "F4"), T("just", "F4", ch="V7"), T("just", "F4", ch="IV")), (T("just", "F4"),) * 3, "F 在 IV、V7、旋律上同一高度"); eq(T("just", "F4", ch="ii"), T("just", "F4"), "ii 的 F 与旋律同高")
    eq(tuning("meantone")(69), 69.0, "A 不变"); eq(tuning("werckmeister")(67) - tuning("werckmeister")(60), 6.9609, "Werckmeister 五度"); eq(tuning("19edo")(K("C 19edo").pitch(7), None, K("C 19edo")), K("C 19edo").pitch(7), "已在格子上的音不动")
    eq(tuning("ratios:1/1,9/8,5/4,3/2,5/3")(65, None, C) in (63.86313713864835, 67.01955000865388), True, "自定义比例"); eq(tuning("12tet")(61.5), 61.5, "12tet 保留四分音")
    s_ = tuning("stretched"); eq((s_(69), 0.01 < s_(81) - 81 < 0.04, 0.2 < s_(108) - 108 < 0.4, -0.4 < s_(21) - 21 < -0.2), (69.0, True, True, True), "拉伸调律")
    eq([K(x).own_tuning() is None for x in ("C", "D rast", "C 19edo")], [True, False, False], "自带律制"); eq(K("D rast").own_tuning()(66), 65.5, "rast 的和弦三音吸附到中立音"); eq(K("C 19edo").own_tuning()(64, 30, K("C 19edo"), None), 60 + 6 * 12 / 19, "19edo 键里的和弦音")
    _more_tests(eq, raises, K, P)
    # 音级集
    eq(prime_form([0, 4, 7]), [0, 3, 7], "大三和弦原型"); eq(prime_form([7, 8, 11, 1]), [0, 1, 4, 6], "0146"); eq(prime_form([0, 1, 3, 7]), [0, 1, 3, 7], "0137"); eq(prime_form([2, 5, 8, 11]), [0, 3, 6, 9], "减七")
    eq(prime_form([0, 1, 5, 6, 8]), [0, 1, 5, 6, 8], "5-20 Rahn"); eq(interval_vector([0, 1, 4, 6]), [1] * 6, "全音程四音"); eq(interval_vector(MAJOR), [2, 5, 4, 3, 6, 1], "自然音阶向量"); eq(invert([0, 4, 7]), [0, 8, 5], "倒影")
    r = Row("4 5 7 1 6 3 8 2 11 0 9 10")     # 勋伯格 op.25
    eq(r.form("I10"), [10, 9, 7, 1, 8, 11, 6, 0, 3, 2, 5, 4], "op.25 I10"); eq(r.form("R4"), [10, 9, 0, 11, 2, 8, 3, 6, 1, 7, 5, 4], "R4"); eq(r.RI(4)[-1], 4, "RI4 结束在 4")
    M = r.matrix(); eq(all(M[i][i] == 4 for i in range(12)) and all(sorted(c) == list(range(12)) for c in zip(*M)), True, "矩阵"); raises(lambda: Row(range(11)), "缺", "坏音列")
    print(f"音阶 {len(SCALES)}，进行 {len(PROGRESSIONS)}；通过 {ok}，失败 {bad}")
    return bad == 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--doc" in sys.argv: print(doc())
    elif "--test" in sys.argv: sys.exit(0 if _test() else 1)
    else: print("用法：python -m yue.theory --doc | --test")
