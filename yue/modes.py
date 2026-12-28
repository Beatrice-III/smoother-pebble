"""调式语法：同样的音列，不同传统有不同的走法。音阶只说“有哪些音”，这里说“怎么走、停在哪、哪些音不能碰”。

grammar("raga bageshri") / grammar(Key) → Grammar 或 None。一切音高都是相对主音的半音数（中立音为 1.5、3.5 这类小数）。
theory.Key.grammar 与 rules/world.py 都读这张表。
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from functools import lru_cache
from . import sources

SW = dict(S=0, r=1, R=2, g=3, G=4, m=5, M=6, P=7, d=8, D=9, n=10, N=11)      # 印度唱名：小写 = 降（m 是还原 4，M 是升 4）


@dataclass(frozen=True)
class Grammar:
    name: str                       # 原名（不会变成它的 thaat 或同音列邻居）
    trad: str                       # raga | maqam | 中国 | 日本 | 甘美兰
    up: tuple                       # 上行用的音
    down: tuple                     # 下行用的音
    vadi: float | None = None       # raga 主要音；maqam 的 ghammaz 也放这里
    samvadi: float | None = None
    finals: tuple = (0,)            # 能收的音
    rests: tuple = ()               # 句尾能停的音（含 finals）
    extra: tuple = ()               # 允许点缀的音
    phrases: tuple = ()             # 特征句（pakad），相对主音的半音，可为负
    sayr: str = ""                  # 走向：上行 | 下行 | 居中
    time: str = ""                  # 演唱时间
    doc: str = ""
    status: str = ""                # 核实 | 变体 | 未核实，与出处一起记在 sources.py
    src: str = ""
    known: bool = False             # 能停的音有出处；没有的不拿来判“停错了”

    @property
    def tones(s): return tuple(sorted(set(s.up) | set(s.down) | set(s.extra)))
    @property
    def forbid(s): return tuple(x for x in range(12) if all(abs(x - t) > .6 for t in s.tones))
    @property
    def varjit(s): return tuple(x for x in s.down if x not in s.up)        # 上行省去、下行才有的音


def _sw(t):
    """"'N S g m"（' 低八度，S' 高八度）→ 半音"""
    out = []
    for w in t.split():
        c = w.strip("'"); out.append(SW[c] - 12 * w.startswith("'") + 12 * w.endswith("'"))
    return tuple(out)


def _set(t): return tuple(sorted({x % 12 for x in _sw(t)}))


RAGA, _AL = {}, {}


def _seal(tab, name, note): e = tab[name]; return e[0], sources.stamp("", e[1], e[note] if len(e) > note else "").lstrip("：")


def _r(name, up, down, vs="", rests="", pakad="", extra="", time="", al="", doc="", vakra=False):
    v = _sw(vs) if vs else (None, None); u, d = _set(up), _set(down)
    if vakra: u = tuple(sorted(set(u) | set(d)))           # 曲折进行：不能只凭“上行”判禁音
    e = tuple(range(12)) if extra == "*" else _set(extra) if extra else ()
    fin = (0,); rs = _set("S " + rests) if rests else tuple(sorted({0} | {x for x in v if x is not None}))
    RAGA[name] = Grammar(name, "raga", u, d, *v, fin, rs, e, tuple(_sw(p) for p in pakad.split("|")) if pakad else (), "", time, doc, *_seal(sources.RAGA, name, 5), bool(sources.RAGA[name][4]))
    for a in [name] + [x for x in al.split(",") if x]: _AL[_n(a)] = name


def _n(s): return re.sub(r"[\s_\-'’]", "", str(s).lower())


# 名字 上行 下行 | vadi samvadi | 可停的音 | 特征句 | 可点缀的音 | 时间
_r("yaman", "N R G M P D N S'", "S' N D P M G R S", "G N", "G P N", "'N R G|P M G R S", time="夜初", al="iman,eman,kalyan,yaman kalyan", doc="常从低 7 起、上行绕开 1 与 5")
_r("bhupali", "S R G P D S'", "S' D P G R S", "G D", "R G P D", "G R S 'D S R G", time="夜初", al="bhoop,bhopali,mohanam", doc="重心在 3，低中音区；与 deshkar 同音不同重心")
_r("deshkar", "S R G P D S'", "S' D P G R S", "D G", "G P D", "", time="上午", doc="重心在 6，中高音区")
_r("shuddha_kalyan", "S R G P D S'", "S' N D P M G R S", "G D", "G P D", "", time="夜初", al="shuddh kalyan")
_r("malkauns", "S g m d n S'", "S' n d m g S", "m S", "g m d n", "g m d n d m g S|m g S 'n S", time="深夜", al="malkosh,hindolam", doc="无 2、5；持续音用 1 与 4")
_r("durga", "S R m P D S'", "S' D P m R S", "m S", "R m P D", "", time="夜")
_r("bageshri", "S R g m D n S'", "S' n D m P D m g R S", "m S", "g m D", "D n S m|m P D g R S", time="深夜", al="bageshree,bagesri", doc="上行无 5，2 可有可无；5 只在下行里绕一下")
_r("kafi", "S R g m P D n S'", "S' n D P m g R S", "P S", "R P", "", extra="G N", doc="轻古典里常点缀自然 3、7")
_r("bhimpalasi", "'n S g m P n S'", "S' n D P m g R S", "m S", "m P", "'n S m|m g P m g R S", time="下午", al="bhimpalashri", doc="上行无 2、6")
_r("khamaj", "S G m P D N S'", "S' n D P m G R S", "G N", "G m P N", "n D m P D m G", time="夜", doc="上行无 2 用自然 7，下行用降 7")
_r("desh", "S R m P N S'", "S' n D P m G R S", "R P", "R P N", "R m P N S' n D P|m G R G 'N S", time="夜、雨季", al="des", doc="上行无 3、6 用自然 7，下行用降 7")
_r("asavari", "S R m P d S'", "S' n d P m g R S", "d g", "R g m P d", "", time="上午", doc="上行无 3、7")
_r("jaunpuri", "S R m P d n S'", "S' n d P m g R S", "d g", "R g P d", "", time="上午", doc="上行无 3")
_r("darbari", "S R g m P d n S'", "S' d n P m P g m R S", "R P", "R g P d", "g m R S|S R 'd 'n S", time="深夜", al="darbari kanada,darbari kanhra", vakra=True, doc="低中音区；3、6 缓慢大幅摇动（andolan）")
_r("bhairavi", "S r g m P d n S'", "S' n d P m g r S", "m S", "m P", "", extra="*", time="终曲", doc="十二个音都可点缀")
_r("bhairav", "S r G m P d N S'", "S' N d P m G r S", "d r", "r m P d", "G m d P|G m r S", time="清晨", doc="2、6 缓慢摇动")
_r("ahir_bhairav", "S r G m P D n S'", "S' n D P m G r S", "m S", "r m P", "", time="清晨", al="chakravakam")
_r("nat_bhairav", "S R G m P d N S'", "S' N d P m G R S", "m S", "R m d", "")
_r("bairagi", "S r m P n S'", "S' n P m r S", "m S", "r m P", "", time="清晨", al="bairagi bhairav,revati")
_r("gunkali", "S r m P d S'", "S' d P m r S", "d r", "r d", "", time="清晨", al="gunakri,gunkri")
_r("todi", "S r g M P d N S'", "S' N d P M g r S", "d g", "g d", "'d 'N S r g|M g r S", time="上午", al="miyan ki todi,darbari todi", doc="5 很弱，多在下行")
_r("gujari_todi", "S r g M d N S'", "S' N d M g r S", "d r", "r g d", "", time="上午", al="gurjari todi", doc="完全没有 5")
_r("multani", "'N S g M P N S'", "S' N d P M g r S", "P S", "g P N", "", time="下午", doc="上行无 2、6")
_r("marwa", "'N r G M D N S'", "S' N D M G r S", "r D", "r D", "'D 'N r G r|D M G r", time="日落", al="marva", doc="无 5；少停 1，悬在降 2 与 6；持续音用 1 与 7（或 6）")
_r("puriya", "'N r G M D N S'", "S' N D M G r S", "G N", "G N", "G 'N r S|M G", time="日落", doc="无 5；重心在 3 与低 7，低音区")
_r("sohni", "S G M D N S'", "S' N D M G r S", "D G", "G D", "", time="后半夜", doc="无 5；高音区，绕着高 1")
_r("puriya_dhanashri", "'N r G M P d N S'", "S' N d P M G r S", "P r", "r G P N", "", time="日落", al="puriya dhanashree,puriya dhanasri")
_r("poorvi", "S r G M P d N S'", "S' N d P M G m G r S", "G N", "G P N", "", time="日落", al="purvi,poorbi")
_r("shree", "S r M P N S'", "S' N d P M G r S", "r P", "r P", "", time="日落", al="shri,sri", doc="上行无 3、6")
_r("lalit", "'N r G m M m G M d N S'", "S' N d M m G r S", "m S", "G m", "", time="黎明前", doc="无 5；两个 4 可以相邻")
_r("basant", "S G M d N S'", "S' N d P M G r S", "S P", "G P", "", extra="m", time="春", vakra=True)
_r("bihag", "'N S G m P N S'", "S' N D P M P G m G R S", "G N", "G P N", "P M G m G", time="夜", al="behag", doc="2、6 只在下行")
_r("kedar", "S m G P M P D N S'", "S' N D P M P D P m G m R S", "m S", "m P", "", time="夜初", vakra=True)
_r("hamir", "S R G m D N S'", "S' N D P M P D P G m R S", "D G", "R G P D", "", time="夜初", al="hameer", vakra=True)
_r("jaijaiwanti", "S R G m P N S'", "S' n D P m G R g R S", "R P", "R P N", "", time="夜", al="jaijaivanti", vakra=True)
_r("miyan_ki_malhar", "S R m P n D N S'", "S' n P m P g m R S", "", "R P N", "", time="雨季", al="miyan malhar", vakra=True)
_r("megh", "S R m P n S'", "S' n P m R S", "", "R m P", "", time="雨季", al="megh malhar")
_r("brindavani_sarang", "'N S R m P N S'", "S' n P m R S", "R P", "R P N", "", time="正午", al="sarang,vrindavani sarang", doc="上行自然 7，下行降 7；无 3、6")
_r("shivaranjani", "S R g P D S'", "S' D P g R S", "P S", "P", "", al="sivaranjani")
_r("hamsadhwani", "S R G P N S'", "S' N P G R S", "S P", "R G P N", "")
_r("jog", "S G m P n S'", "S' n P m G m g S", "m S", "G m P", "")
_r("tilang", "S G m P N S'", "S' n P m G S", "G N", "G P N", "", al="tilang")
_r("madhuvanti", "'N S g M P N S'", "S' N D P M g R S", "P S", "R g P N", "", time="下午", doc="上行无 2、6")
_r("patdeep", "'N S g m P N S'", "S' N D P m g R S", "P S", "R g P D N", "", time="下午", al="patdip")
_r("chandrakauns", "S g m d N S'", "S' N d m g S", "m S", "m N", "", time="夜")
_r("vibhas", "S r G P d S'", "S' d P G r S", "d r", "r P d", "", time="清晨", al="bibhas")
_r("kirwani", "S R g m P d N S'", "S' N d P m g R S", "P S", "R P", "", al="keeravani,kirvani")
_r("charukeshi", "S R G m P d n S'", "S' n d P m G R S", "", "R G m P d", "")

_done = dict(RAGA)
_r("alhaiya_bilaval", "S R G P D N S'", "S' N D n D P m G R S", "D G", "G P D", "", time="上午", al="alhaiya bilawal", vakra=True, doc="降 7 只夹在两个 6 之间")
_r("madhyamavati", "S R m P n S'", "S' n P m R S", "", "R m P n", "")
_r("mayamalavagowla", "S r G m P d N S'", "S' N d P m G r S", "", "r G m P d", "")
_r("hamsanandi", "S r G M D N S'", "S' N D M G r S", "", "G D N", "")
_r("vachaspati", "S R G M P D n S'", "S' n D P M G R S", "", "R G P D n", "")
_r("malahari", "S r m P d S'", "S' d P m G r S", "", "r m P d", "", doc="上行无 3；南印度入门 gitam 多用")
RAGA2 = {k: RAGA.pop(k) for k in list(RAGA) if k not in _done}      # theory.py 自己登记了音列的几支，这里只补语法

# —— 阿拉伯 jins：名 → (相对该 jins 主音的音, ghammaz)。取 24 平均近似；实际中立音随曲种与地区略有高低 ——
JINS = {
    "rast": ((0, 2, 3.5, 5, 7), 7), "bayati": ((0, 1.5, 3, 5), 5), "hijaz": ((0, 1, 4, 5), 5), "nahawand": ((0, 2, 3, 5, 7), 7),
    "kurd": ((0, 1, 3, 5), 5), "ajam": ((0, 2, 4, 5, 7), 7), "saba": ((0, 1.5, 3, 4), 3), "sikah": ((0, 1.5, 3.5), 3.5),
    "huzam": ((0, 1.5, 3.5, 4.5, 7.5), 3.5), "nikriz": ((0, 2, 3, 6, 7), 7), "nahawand_murassa": ((0, 2, 3, 5, 6), 5),
    "jiharkah": ((0, 2, 4, 5, 7), 7), "athar_kurd": ((0, 1, 3, 6, 7), 7), "saba_zamzam": ((0, 1, 3, 4), 3)}
# maqam 名: (上行, 下行或 None 表示相同, ghammaz, 句尾可停, 走向, 说明, 可换用的音)。ghammaz = 第二个 jins 的起音，由哪些 jins 叠成见 sources.py
_M = {
    "rast": ((0, 2, 3.5, 5, 7, 9, 10.5), (0, 2, 3.5, 5, 7, 9, 10), 7, (0, 2, 3.5, 5, 7), "上行", "上行第七级中立，下行常降成 b7"),
    "bayati": ((0, 1.5, 3, 5, 7, 8, 10), None, 5, (0, 3, 5, 7, 10), "上行", "先在 1–4 展开；六级可升成中立", (8.5,)),
    "husayni": ((0, 1.5, 3, 5, 7, 8.5, 10), (0, 1.5, 3, 5, 7, 8, 10), 7, (0, 3, 5, 7, 10), "居中", "音与 bayati 相近，但重心在 5"),
    "muhayyar": ((0, 1.5, 3, 5, 7, 8, 10), None, 5, (0, 5, 7, 10), "下行", "从高八度主音起往下走", (8.5,)),
    "hijaz": ((0, 1, 4, 5, 7, 8.5, 10), (0, 1, 4, 5, 7, 8, 10), 5, (0, 4, 5, 7, 10), "上行", "六级上行常为中立、下行降 6"),
    "saba": ((0, 1.5, 3, 4, 7, 8, 10), None, 3, (0, 3, 8), "上行", "第三级上接 hijaz，高处常唱降低的八度"),
    "sikah": ((0, 1.5, 3.5, 5.5, 7, 8.5, 10.5), (0, 1.5, 3.5, 5.5, 7, 8.5, 10.5), 3.5, (0, 3.5, 8.5), "上行", "主音本身是中立音，写 Eqb sikah"),
    "huzam": ((0, 1.5, 3.5, 4.5, 7.5, 8.5, 10.5), None, 3.5, (0, 3.5, 8.5), "上行", "sikah 上接 hijaz"),
    "nahawand": ((0, 2, 3, 5, 7, 8, 11), (0, 2, 3, 5, 7, 8, 10), 7, (0, 3, 5, 7), "上行", "上行可用自然 7（接 hijaz），下行 b7（接 kurd）"),
    "nahawand_murassa": ((0, 2, 3, 5, 6, 9, 10), None, 5, (0, 3, 5), "上行", "第五级降低；不是和声小调"),
    "kurd": ((0, 1, 3, 5, 7, 8, 10), None, 5, (0, 3, 5, 7, 10), "上行", ""),
    "ajam": ((0, 2, 4, 5, 7, 9, 11), None, 7, (0, 4, 5, 7), "上行", "上方可换成 nahawand，七级降低", (10,)),
    "nikriz": ((0, 2, 3, 6, 7, 9, 10), None, 7, (0, 2, 7), "上行", ""),
    "nawa_athar": ((0, 2, 3, 6, 7, 8, 11), None, 7, (0, 2, 7), "上行", ""),
    "hijaz_kar": ((0, 1, 4, 5, 7, 8, 11), None, 5, (0, 4, 5, 7), "下行", "多从高八度主音起"),
    "shadd_araban": ((0, 1, 4, 5, 7, 8, 11), None, 5, (0, 4, 5, 7), "下行", "hijaz_kar 移到 G"),
    "hijaz_kar_kurd": ((0, 1, 3, 5, 7, 8, 10), None, 5, (0, 3, 5, 7), "下行", "八度主音下方可用自然 7", (11,)),
    "suznak": ((0, 2, 3.5, 5, 7, 8, 11), None, 7, (0, 2, 3.5, 5, 7), "上行", "rast 上接 hijaz"),
    "nairuz": ((0, 2, 3.5, 5, 7, 8.5, 10), None, 7, (0, 2, 3.5, 5, 7), "上行", "rast 上接 bayati"),
    "mahur": ((0, 2, 3.5, 5, 7, 9, 11), None, 7, (0, 2, 3.5, 5, 7), "下行", ""),
    "jiharkah": ((0, 2, 4, 5, 7, 9, 10.5), None, 7, (0, 4, 5, 7), "居中", ""),
    "iraq": ((0, 1.5, 3.5, 5, 6.5, 8.5, 10.5), None, 3.5, (0, 3.5, 8.5), "居中", ""),
    "zanjaran": ((0, 1, 4, 5, 7, 9, 10), None, 5, (0, 4, 5), "上行", ""),
    "athar_kurd": ((0, 1, 3, 6, 7, 8, 11), None, 7, (0, 7), "上行", "")}
_MAL = {"bayat": "bayati", "hicaz": "hijaz", "huseyni": "husayni", "kurdi": "kurd", "ajamushayran": "ajam", "neveser": "nawa_athar", "hijazkar": "hijaz_kar", "shaddaraban": "shadd_araban",
        "nihavend": "nahawand", "nahawandmurassaa": "nahawand_murassa", "拉斯特": "rast", "巴亚提": "bayati", "希贾兹": "hijaz", "萨巴": "saba", "西卡": "sikah", "纳哈万德": "nahawand", "库尔德": "kurd", "阿贾姆": "ajam"}
MAQAM = {k: Grammar(k, "maqam", u, d or u, g, None, (0,), rs, x[0] if x else (), (), sy, "", doc, *_seal(sources.MAQAM, k, 3)) for k, (u, d, g, rs, sy, doc, *x) in _M.items()}

# —— 日本：核音（四音列两端的音）可停可收 ——
_J = {"miyako_bushi": ((0, 1, 5, 7, 8), (0, 5, 7), (10,)), "min_yo": ((0, 3, 5, 7, 10), (0, 5, 7), ()), "yo": ((0, 2, 5, 7, 9), (0, 5, 7), (10, 3)), "ryukyu": ((0, 4, 5, 7, 11), (0, 5, 7), (2,)),
      "insen": ((0, 1, 5, 7, 10), (0, 5, 7), (8,)), "hirajoshi": ((0, 2, 3, 7, 8), (0, 2, 7), (5, 10)), "iwato": ((0, 1, 5, 6, 10), (0, 5, 10), ()),
      "kumoi_joshi": ((0, 1, 5, 7, 8), (0, 5, 7), (10,))}
JAPAN = {k: Grammar(k, "日本", t, t, None, None, r, r, e, (), "", "", "", *_seal(sources.JAPAN, k, 3)) for k, (t, r, e) in _J.items()}

# —— 甘美兰 pathet：重音与强音、该回避（slendro）或少用（pelog）的音（按 kepatihan 数字），直接取自 sources.py；各地、各师承有出入 ——
PATHET = {tuple(k.split()): (tuple(map(int, e[2].split())), int(e[3])) for k, e in sources.PATHET.items()}

# —— 中国：宫 商 角 徵 羽 各自主音离宫多少半音；一个宫系统里可能出现的全部音（五正声 + 清角 变徵 闰 变宫）——
MODE_CN = {"宫": 0, "商": 2, "角": 4, "徵": 7, "羽": 9}
PENTA = (0, 2, 4, 7, 9)
PIAN = {5: "清角", 6: "变徵", 10: "闰", 11: "变宫"}
_CN = {"gong": 0, "shang": 2, "jue": 4, "zhi": 7, "yu": 9}


def gong_of(key):
    """中国五声/清乐/雅乐/燕乐调 → (宫音音级 0–11, 调式名)；不是中国调名时 (None, "")"""
    if key.scale.name in ("kuyin", "huanyin"): return (key.tonic_pc - 7) % 12, "徵"        # 秦腔苦音、欢音以徵为主音
    n = key.scale.name.split("_")
    if n[-1] not in _CN or (len(n) == 2 and n[0] not in ("qingyue", "yayue", "yanyue", "liusheng")): return None, ""
    return (key.tonic_pc - _CN[n[-1]]) % 12, next(z for z, v in MODE_CN.items() if v == _CN[n[-1]])


@lru_cache(None)
def _find(raw, scale):
    t = _n(re.sub(r"^\s*[A-Ga-g](#|b|qs|qb)*([+-][\d.]+c)?\s+", "", raw)); u = re.sub(r"^(maqam|makam|raga|raag|rag|thaat|木卡姆|拉格)", "", t); hinted = raw.lower()
    if u in _AL and "thaat" not in hinted: return RAGA.get(_AL[u]) or RAGA2[_AL[u]]
    for x in (u, _n(scale)):
        x = _n(_MAL.get(x, x))
        for tab in (MAQAM, JAPAN):
            for k in tab:
                if _n(k) == x: return tab[k]
    if _n(scale) in _AL and "thaat" not in hinted: return RAGA.get(_AL[_n(scale)]) or RAGA2[_AL[_n(scale)]]
    return None


def grammar(key):
    """Key 或调名 → Grammar；没有语法可言的音阶返回 None"""
    if isinstance(key, str): return _find(key, key)
    return _find(str(getattr(key, "declared", None) or key.name), key.scale.name)
