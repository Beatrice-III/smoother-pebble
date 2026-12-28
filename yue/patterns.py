"""节奏型与织体型库：只有数据与查找。解析用 grid，拍号用 meter，摇摆与力度起伏由演奏模块按 feel 做。

鼓型 Groove：{鼓件: 一行网格}，自带 meter feel bpm clave cycle；织体 Comp：一条 P，自带 meter feel bpm clave voicing。
  meter 放进别的拍号会报错（fits）；feel 曲子没指定律动时采用；bpm 一律按四分音符计；
  clave '3-2' / '2-3'；cycle 必须整圈奏完的小节数（clave、塔拉、长伊卡、锣圈），1 = 随处可断；
  approx 真 = 归纳或近似的写法，不能当某地某派的标准谱引用；status 核实/变体/未核实/自拟，ref 书名与网址，note 说明，都由 sources.py 贴上：改型要连抄本一起核对，对不上自检就不过。
塔布拉、达布卡、大锣、锣鼓这些打击乐用 kit() 里的鼓件（tabla_na baya_ge darbuka_dum gong_ageng daluo…），那是专门合成的；sf("tabla") 只是嗵鼓替身。
爵士、洗牌的八分一律写八分格，长短比交给 feel；只有真三连音（加花、半速洗牌的中间音）写三连格。
命令行：python -m yue.patterns 自检 | --show 名字
"""
import difflib, re, sys
from collections import namedtuple
from dataclasses import replace
from fractions import Fraction
from .grid import P, YueError
from .meter import Meter
from . import sources


def _unknown(kind, name, legal, hint=""):
    low = [str(x).lower() for x in legal]; k = str(name).lower()
    c = difflib.get_close_matches(k, low, 4, .45); c += [x for x in low if len(k) > 1 and k in x and x not in c][:4]
    return YueError(f"{kind}里没有“{name}”" + ("；最接近：" + "、".join(c) if c else "；没有相近的名字") + hint)


# ───────────────────────── 鼓件 ─────────────────────────
# gm：通用 MIDI 鼓键号；exact=False 表示 GM 没有这件乐器，键号只是最接近的替身，优先用 synth 预设
# synth：专用合成音色名（打击乐模块按此名提供）；没有专用音色时用 sub（synth.py 现成预设）+ tune（要弹的 MIDI 音高，None=不分音高）顶替
# sub_ok=False 表示 sub 只是凑合的替身；sub="" 表示连替身都没有
Drum = namedtuple("Drum", "gm synth exact choke zh aliases sub tune sub_ok")
DRUMS = {}
_SUB = {   # 专用音色名 → "预设:音高"；~ = 只是凑合
    "kick": "kick_acoustic_ish", "kick_acoustic": "kick_acoustic_ish", "snare": "snare_acoustic", "snare_electric": "snare_909", "snap": "~clap",
    "brush_sweep": "~shaker", "brush_tap": "~shaker", "hat_pedal": "~hat_closed", "ride_bell": "~ride", "splash": "~crash", "china": "~crash", "tom_high": "tom:50",
    "tom_mid": "tom:47", "tom_low": "tom:45", "tom_floor": "tom:41", "tambourine": "~shaker", "vibraslap": "~shaker", "bongo_high": "~tom:67", "bongo_low": "~tom:62",
    "conga_mute": "~tom:59", "conga_slap": "~tom:62", "conga_high": "~tom:58", "conga_low": "~tom:53", "timbale_high": "~tom:64", "timbale_low": "~tom:59",
    "timbale_shell": "~perc_wood:84", "mambo_bell": "~cowbell:62", "cha_bell": "~cowbell:78", "agogo_high": "~cowbell:79", "agogo_low": "~cowbell:72", "cabasa": "~shaker", "maracas": "~shaker", "whistle": "",
    "guiro_short": "~shaker", "guiro_long": "~shaker", "clave": "perc_wood:88", "woodblock_high": "perc_wood:84", "woodblock_low": "perc_wood:78", "cuica": "",
    "triangle_mute": "~bell:100", "triangle": "~bell:100", "jingle_bell": "~shaker", "bell_tree": "~bell:96", "castanets": "~perc_wood:80", "surdo_mute": "~tom:38",
    "surdo": "~tom:36", "tamborim": "~tom:70", "tambora": "~tom:50", "tambora_rim": "~rim", "cajon_bass": "~tom:40", "cajon_slap": "~snare_acoustic",
    "tabla_na": "~tom:72", "tabla_tin": "~tom:69", "tabla_te": "~perc_wood:70", "baya_ge": "~tom:43", "baya_ke": "~rim", "dhol_low": "~tom:40", "dhol_high": "~tom:60",
    "darbuka_dum": "~tom:48", "darbuka_tek": "~tom:72", "darbuka_ka": "~rim", "djembe_bass": "~tom:43", "djembe_tone": "~tom:57", "djembe_slap": "~tom:65",
    "dundun": "~tom:38", "log_drum": "~tom:36", "taiko": "~tom:36", "taiko_large": "~tom:31", "shime_daiko": "~tom:64", "taiko_rim": "~rim", "daluo": "~crash",
    "xiaoluo": "~bell:72", "naobo": "~crash", "bangu": "~perc_wood:82", "tanban": "~perc_wood:74", "bangzi": "perc_wood:86", "muyu": "perc_wood:67", "tanggu": "~tom:45",
    "tanggu_rim": "~rim", "dagu": "~tom:33", "finger_cymbals": "~bell:96", "pengling": "~bell:96", "tamtam": "~crash", "gran_cassa": "~tom:31", "gong_ageng": "~crash", "kempul": "~bell:55", "kenong": "~bell:67", "kethuk": "~perc_wood:65", "kempyang": "~bell:80",
    "sus_cymbal_roll": "~crash", "metal_hit": "~cowbell:60", "noise_tick": "~hat_closed"}


def _d(name, gm, synth, zh, aliases="", exact=True, choke=None):
    pre, _, tune = _SUB.get(synth, synth).lstrip("~").partition(":")
    DRUMS[name] = Drum(gm, synth, exact, choke, zh, tuple(aliases.split()), pre, int(tune) if tune else None, bool(pre) and _SUB.get(synth, "")[:1] != "~")


_d("kick", 36, "kick", "底鼓", "bd bassdrum bass_drum kickdrum 大底鼓")
_d("kick2", 35, "kick_acoustic", "原声底鼓", "kick_acoustic acoustic_kick")
_d("kick808", 35, "kick_808", "808底鼓", "808 sub808 808kick", exact=False)
_d("kick909", 36, "kick_909", "909底鼓", "909 909kick", exact=False)
_d("snare", 38, "snare", "军鼓", "sd snaredrum 小军鼓")
_d("snare2", 40, "snare_electric", "电子军鼓", "electric_snare snare_electric")
_d("snare808", 40, "snare_808", "808军鼓", "808snare", exact=False)
_d("snare909", 40, "snare_909", "909军鼓", "909snare", exact=False)
_d("rim", 37, "rim", "鼓边", "rimshot sidestick side_stick crossstick cross_stick 边击")
_d("clap", 39, "clap", "拍手", "cp handclap 掌声")
_d("snap", 26, "snap", "响指", "fingersnap finger_snap", exact=False)
_d("brush_sweep", 40, "brush_sweep", "鼓刷扫", "brush sweep 刷扫", exact=False)
_d("brush_tap", 38, "brush_tap", "鼓刷点", "brushtap 刷点", exact=False)
_d("hat", 42, "hat_closed", "闭镲", "hh ch chh hihat hi_hat closedhat closed_hat 踩镲", choke="hat")
_d("pedalhat", 44, "hat_pedal", "脚踩镲", "ph pedal_hat foothat", choke="hat")
_d("openhat", 46, "hat_open", "开镲", "oh ohh open_hat hatopen", choke="hat")
_d("ride", 51, "ride", "叮叮镲", "rd ride1 节奏镲")
_d("ridebell", 53, "ride_bell", "镲帽", "ride_bell bell_ride")
_d("ride2", 59, "ride", "第二叮叮镲", "")
_d("crash", 49, "crash", "吊镲", "cr crash1 碎音镲")
_d("crash2", 57, "crash", "第二吊镲", "")
_d("splash", 55, "splash", "水镲", "")
_d("china", 52, "china", "中国镲", "chinacymbal china_cymbal")
_d("tom1", 50, "tom_high", "高嗵", "ht hightom high_tom tomhi 高音嗵鼓")
_d("tom2", 47, "tom_mid", "中嗵", "mt midtom mid_tom tom 嗵鼓")
_d("tom3", 45, "tom_low", "低嗵", "lt lowtom low_tom tomlo")
_d("floor", 41, "tom_floor", "落地嗵", "ft floortom floor_tom tom4 地嗵")
_d("tambourine", 54, "tambourine", "铃鼓", "tamb riq 里克 里克鼓")
_d("cowbell", 56, "cowbell", "牛铃", "cb campana")
_d("mambo_bell", 56, "mambo_bell", "曼波铃", "timbale_bell bigbell 廷巴铃", exact=False)      # 廷巴鼓架上的大牛铃；邦戈手拿的 campana 是 cowbell
_d("cha_bell", 56, "cha_bell", "恰恰铃", "chacha_bell 小牛铃", exact=False)
_d("vibraslap", 58, "vibraslap", "颤击器", "")
_d("bongo_hi", 60, "bongo_high", "高邦戈", "bongo bongohi macho 邦戈鼓")
_d("bongo_lo", 61, "bongo_low", "低邦戈", "bongolo hembra")
_d("conga_mute", 62, "conga_mute", "康加闷音", "conga_heel conga_tip")
_d("conga_slap", 62, "conga_slap", "康加拍击", "", exact=False)
_d("conga_hi", 63, "conga_high", "康加高开音", "conga conga_open quinto 康加鼓")
_d("conga_lo", 64, "conga_low", "康加低开音", "tumba")
_d("timbale_hi", 65, "timbale_high", "高廷巴", "timbale timbales 廷巴鼓")
_d("timbale_lo", 66, "timbale_low", "低廷巴", "")
_d("cascara", 65, "timbale_shell", "廷巴鼓壳", "timbale_shell paila", exact=False)
_d("agogo_hi", 67, "agogo_high", "高阿哥哥铃", "agogo gankogui_hi 阿哥哥铃")
_d("agogo_lo", 68, "agogo_low", "低阿哥哥铃", "gankogui_lo")
_d("cabasa", 69, "cabasa", "卡巴萨", "shekere axatse 沙球网")
_d("maracas", 70, "maracas", "沙锤", "maraca")
_d("whistle", 72, "whistle", "哨子", "samba_whistle apito")
_d("guiro_short", 73, "guiro_short", "短刮瓜", "guira_short guacharaca_short")
_d("guiro", 74, "guiro_long", "刮瓜", "guiro_long guira guacharaca guiro_l 刮胡")
_d("clave", 75, "clave", "响棒", "claves 克拉维")
_d("woodblock_hi", 76, "woodblock_high", "高木鱼块", "woodblock wood_block 木块")
_d("woodblock_lo", 77, "woodblock_low", "低木鱼块", "")
_d("cuica", 79, "cuica", "奎卡鼓", "")
_d("triangle_mute", 80, "triangle_mute", "三角铁闷音", "")
_d("triangle", 81, "triangle", "三角铁", "tri")
_d("shaker", 82, "shaker", "沙筒", "shk egg_shaker 沙蛋")
_d("jinglebell", 83, "jingle_bell", "雪橇铃", "sleighbell sleigh_bells jingle_bells")
_d("belltree", 84, "bell_tree", "风铃树", "windchimes wind_chimes mark_tree 风铃")
_d("castanets", 85, "castanets", "响板", "castanet")
_d("surdo_mute", 86, "surdo_mute", "苏尔多闷音", "")
_d("surdo", 87, "surdo", "苏尔多鼓", "")
_d("tamborim", 65, "tamborim", "坦博林", "", exact=False)
_d("tambora", 64, "tambora", "坦波拉鼓", "", exact=False)
_d("tambora_rim", 37, "tambora_rim", "坦波拉鼓边", "", exact=False)
_d("cajon", 36, "cajon_bass", "箱鼓低音", "cajon_bass 箱鼓", exact=False)
_d("cajon_slap", 38, "cajon_slap", "箱鼓拍击", "", exact=False)
_d("tabla_na", 76, "tabla_na", "塔布拉Na", "tabla na ta 塔布拉", exact=False)
_d("tabla_tin", 77, "tabla_tin", "塔布拉Tin", "tin tun", exact=False)
_d("tabla_te", 75, "tabla_te", "塔布拉Te", "te tit", exact=False)
_d("baya_ge", 64, "baya_ge", "巴亚Ge", "baya ge dagga", exact=False)
_d("baya_ke", 62, "baya_ke", "巴亚Ke", "ke ka_tabla", exact=False)
_d("dhol_lo", 41, "dhol_low", "多尔鼓低", "dhol dagga_dhol 多尔鼓", exact=False)
_d("dhol_hi", 60, "dhol_high", "多尔鼓高", "tilli", exact=False)
_d("darbuka_dum", 64, "darbuka_dum", "达布卡Dum", "darbuka dum doumbek dumbek 达布卡 手鼓", exact=False)
_d("darbuka_tek", 60, "darbuka_tek", "达布卡Tek", "tek", exact=False)
_d("darbuka_ka", 62, "darbuka_ka", "达布卡Ka", "ka_darbuka", exact=False)
_d("djembe_bass", 64, "djembe_bass", "金贝低音", "djembe 金贝鼓 非洲鼓", exact=False)
_d("djembe_tone", 63, "djembe_tone", "金贝中音", "", exact=False)
_d("djembe_slap", 62, "djembe_slap", "金贝拍击", "", exact=False)
_d("dundun", 41, "dundun", "顿顿鼓", "sogo", exact=False)
_d("logdrum", 64, "log_drum", "圆木鼓", "log_drum log", exact=False)
_d("taiko", 41, "taiko", "太鼓", "nagado chudaiko 和太鼓", exact=False)
_d("odaiko", 35, "taiko_large", "大太鼓", "taiko_large", exact=False)
_d("shime", 50, "shime_daiko", "缔太鼓", "shime_daiko shimedaiko 締太鼓", exact=False)
_d("taiko_rim", 37, "taiko_rim", "太鼓边击", "taiko_ka fuchi", exact=False)
_d("daluo", 52, "daluo", "大锣", "gong_opera jingluo 京锣", exact=False)
_d("xiaoluo", 53, "xiaoluo", "小锣", "small_gong 手锣", exact=False)
_d("naobo", 55, "naobo", "铙钹", "bo 钹 镲 小钹 京钹", exact=False)
_d("bangu", 60, "bangu", "板鼓", "danpigu 单皮鼓 单皮", exact=False)
_d("ban", 76, "tanban", "檀板", "tanban paiban 拍板 板", exact=False)
_d("bangzi", 76, "bangzi", "梆子", "", exact=False)
_d("muyu", 77, "muyu", "木鱼", "temple_block templeblock wooden_fish", exact=False)
_d("tanggu", 41, "tanggu", "堂鼓", "", exact=False)
_d("tanggu_rim", 37, "tanggu_rim", "堂鼓边", "堂鼓边击", exact=False)
_d("dagu", 35, "dagu", "中国大鼓", "chinese_bass_drum 大鼓 战鼓", exact=False)
_d("pengling", 81, "pengling", "碰铃", "finger_cymbals 碰钟 zills 指镲", exact=False)
_d("tamtam", 52, "tamtam", "低音大锣", "gong tam_tam 抬锣 锣", exact=False)
_d("gong_ageng", 52, "gong_ageng", "甘美兰大锣", "ageng", exact=False)
_d("kempul", 53, "kempul", "甘美兰挂锣", "", exact=False)
_d("kenong", 56, "kenong", "甘美兰坐锣", "", exact=False)
_d("kethuk", 77, "kethuk", "甘美兰闷小锣", "ketuk", exact=False)
_d("kempyang", 76, "kempyang", "甘美兰高小锣", "", exact=False)
_d("grancassa", 35, "gran_cassa", "管弦大鼓", "gran_cassa concert_bass_drum orchestral_bass_drum", exact=False)
_d("suscymbal", 49, "sus_cymbal_roll", "悬挂镲滚奏", "suspended_cymbal sus_cymbal cymbal_swell", exact=False)
_d("framedrum", 64, "tambora", "框鼓", "frame_drum daf bendir bodhran 大框鼓", exact=False)
_d("framedrum_hi", 60, "tamborim", "小框鼓", "frame_drum_hi", exact=False)
_d("slitdrum", 77, "muyu", "裂缝鼓", "slit_drum teponaztli", exact=False)
_d("slitdrum_hi", 76, "muyu", "高裂缝鼓", "slit_drum_hi", exact=False)
_d("impact", 35, "impact", "电影撞击", "hit boom braam_hit", exact=False)
_d("metalhit", 56, "metal_hit", "金属撞击", "anvil metal_hit 铁砧", exact=False)
_d("noise", 42, "noise_tick", "噪声点", "noise_tick vinyl_tick", exact=False)

_DRUM_ALIAS = {}
for _n, _s in DRUMS.items():
    for _a in (_n, _s.zh) + _s.aliases:
        if _DRUM_ALIAS.setdefault(_a.lower(), _n) != _n:
            raise YueError(f"鼓件别名重复：{_a} 同时指 {_DRUM_ALIAS[_a.lower()]} 和 {_n}")


def drum(name):
    """鼓件名或别名 → 规范名。认不出就报错。"""
    k = str(name).strip().lower()
    if k in _DRUM_ALIAS:
        return _DRUM_ALIAS[k]
    raise _unknown("鼓件名表", name, _DRUM_ALIAS)


def drum_gm(name): return DRUMS[drum(name)].gm

# ───────────────────────── 过门 / 推进 / 半速 ─────────────────────────
class Groove(dict):
    """{鼓件: 一行网格}，外加 name zh family meter bpm feel clave cycle doc approx status ref note fills build half variant 这些属性"""
    name = zh = family = doc = status = ref = note = feel = build = half = ""; meter = Meter.parse("4/4"); bpm = clave = None; cycle = 1; fills = (); approx = False; variant = "main"

    def __init__(self, rows, **meta):
        super().__init__(rows); self.__dict__.update(meta)

    def new(self, rows, **meta): return Groove(rows, **{**self.__dict__, **meta})

    @property
    def bars(self): return max((P(r).bars if isinstance(r, str) else r.bars for r in self.values()), default=1)

    def variants(self): return ["main"] + [f"fill{i + 1}" for i in range(len(self.fills))] + [v for v in ("build", "half") if getattr(self, v)]

    def hits(self):
        """[(四分音符位置, 鼓件, 'X' 'x' 'o')]，短行重复补满"""
        n, L, out = self.bars, self.meter.bar, []
        for k, r in self.items():
            p = P(r) if isinstance(r, str) else r
            out += [(float(e.t + j * p.bars) * L, k, e.tok.vel or 'x') for j in range(int(n // p.bars)) for e in p.query(0, L) if e.tok.kind != 'tie']
        return sorted(out, key=lambda h: (round(h[0], 6), list(DRUMS).index(drum(h[1]))))


FILLS, BUILDS, HALVES = {}, {}, {}


def _v(reg, name, meter, zh, **rows): reg[name] = Groove(rows, name=name, meter=Meter.parse(meter), zh=zh)


def _tihai(rows, meter, zh, name, cells=16):
    """三遍收句：te te ke ke Dha 说三遍，P=5 G=1，3P+2G=17，从倒数第 16 个十六分起，末一个 Dha 正落在下一小节的 sam（由主型的第一击奏出）。
    rows = 前面几拍照常打的 theka（每拍一格），由程序展开"""
    t = dict(tabla_te="xx....xx....xx..", baya_ke="..xx....xx....xx", tabla_na="....X.....X.....", baya_ge="....X.....X.....")
    n = len(next(iter(rows.values()))) if rows else 0; bar = lambda s: '|'.join(s[i:i + cells] for i in range(0, len(s), cells))
    out = {k: ''.join(c + '...' for c in rows.get(k, '.' * n)) + t.get(k, '.' * 16) for k in dict.fromkeys([*rows, *t])}
    _v(FILLS, name, meter, zh, **{k: bar(s) for k, s in out.items()})


_v(FILLS, "tom_run16", "4/4", "十六分嗵鼓下行", kick="x...x...x...x...", snare="XxxxX...........", tom1="....xxxx........", tom2="........Xxxx....", floor="............XxxX")
_v(FILLS, "half_tom", "4/4", "后半小节嗵鼓", kick="X.......x.....x.", snare="....X...X.xx....", hat="x.x.x.x.........", tom1="............xx..", floor="..............Xx")
_v(FILLS, "snare_pickup", "4/4", "第四拍军鼓抓起", kick="X.......x.x.....", snare="....X.......XxXX", hat="x.x.x.x.x.x.....")
_v(FILLS, "snare_16", "4/4", "整小节军鼓渐强", kick="x...x...x...x...", snare="o.o.o.x.x.xxXXXX")
_v(FILLS, "flam_stop", "4/4", "重击后留空", kick="X.......X.......", snare="X.......X.......", crash="X...............")
_v(FILLS, "linear_funk", "4/4", "线性放克过门", kick="x..x...x..x...x.", snare="..o..X..oX..X..X", hat=".x..x.x....x.x..")
_v(FILLS, "edm_gap", "4/4", "最后一拍抽空", kick="X...X...X.......", clap="....X.......X.X.", hat="..x...x...x.....")
_v(FILLS, "edm_snare", "4/4", "电子军鼓连打", kick="X...X...X...X...", snare2="....x...x.x.xxXX", clap="....X.......X...")
_v(FILLS, "trap_roll", "4/4", "踩镲滚奏加军鼓", kick808="X.....x.........", snare="........X.....XX", hat="x.x.x.x.x.xxx.x.x.x.xxxxxxxxxxxx" )
_v(FILLS, "tape_stop", "4/4", "只留底鼓后抽空", kick="X.....x.........", snare="....X...........", hat="x.x.x.x.........")
_v(FILLS, "dnb_chop", "4/4", "碎拍切片", kick="X.....X...X.....", snare="....X..X.X..X.XX", hat="x.x.x.x.x.x.x.x.")
_v(FILLS, "blast_fill", "4/4", "双踩加嗵鼓", kick="xxxxxxxxxxxxxxxx", snare="XxxX............", tom1="....XxxX........", tom2="........XxxX....", floor="............XxxX")
_v(FILLS, "reggae_fill", "4/4", "雷鬼高军鼓起句", kick="X...............", rim="......x.........", timbale_hi="........X.xxX.x.", crash="..............X.")
_v(FILLS, "latin_abanico", "4/4", "廷巴鼓扇形滚奏", timbale_hi="X.....X.xxxxxxxx", cowbell="x.x.x.x.........", timbale_lo="..............X.")
_v(FILLS, "samba_break", "4/4", "桑巴齐奏停顿", surdo="X.......X.......", tamborim="X..X..X...X.X...", snare="XxxXxxXxxxXxXxxx", agogo_hi="X..X..X...X.X...")
_v(FILLS, "swing_triplet", "4/4", "三连音军鼓嗵鼓", kick="X.....x.....", snare="XxxXxx......", tom1="......Xxx...", floor=".........XxX", pedalhat="...x.....x..")
_v(FILLS, "swing_setup", "4/4", "大乐队踢点前铺垫", ride="x.xxx...", snare=".....X.X", kick="...x..X.", pedalhat="..x...x.")
_v(FILLS, "brush_turn", "4/4", "鼓刷三连收句", brush_sweep="x-x-....", brush_tap="......xxoxxo", kick="x...")
_v(FILLS, "march_roll", "4/4", "军乐滚奏", snare="X.xxX.xxXxxxXxxxXxxxXxxxXXXXX...", kick="x...x...x...x...")
_v(FILLS, "clap_break", "4/4", "只剩拍手", clap="X...X...X.X.XXX.", kick="X...............")
_v(FILLS, "taiko_run", "4/4", "太鼓交替连打", taiko="XxxxXxxxXxXxXXXX", odaiko="X.......X.......", taiko_rim="..x...x.........")
_v(FILLS, "epic_hits", "4/4", "史诗重击三连", impact="X.....X.....X...", taiko="X..x..X..x..XxXx", dagu="X.....X.....X...")
_v(FILLS, "tek_roll", "4/4", "达布卡连打", darbuka_dum="X.......X.......", darbuka_tek="..xx..xx..xxX.X.", darbuka_ka=".x..xx..xx..xxxx")
_v(FILLS, "luogu_shou", "4/4", "锣鼓收头：仓 令才 乙台 仓（近似）", daluo="X...........X...", naobo="X.....x.....X...", xiaoluo="X...x.x...x.X...", bangu="x.x.xxxx..xxX...")
_v(FILLS, "fill_34_tom", "3/4", "三拍嗵鼓下行", kick="X...........", snare="Xxxx........", tom1="....Xxxx....", floor="........XxxX")
_v(FILLS, "fill_34_soft", "3/4", "三拍轻收", kick="X...........", snare="........x.xx", ride="x...x.......")
_v(FILLS, "fill_34_swing", "3/4", "三拍三连收句", snare="XxxXxx...", floor="......XxX", kick="X........")
_v(FILLS, "fill_68_tom", "6/8", "六八嗵鼓下行", kick="X.....x.....", snare="Xxxxxx......", tom1="......Xxx...", floor=".........XxX")
_v(FILLS, "fill_68_soft", "6/8", "六八军鼓抓起", kick="X.....", snare="...XxX", hat="xxx...")
_v(FILLS, "fill_128_tom", "12/8", "十二八嗵鼓下行", kick="X.....X.....", snare="XxxXxx......", tom1="......Xxx...", floor=".........XxX")
_v(FILLS, "fill_128_drum", "12/8", "领鼓呼应", djembe_slap="X.xX.xXxxXxx", dundun="X.....X.....", agogo_hi="x.x.xx.x.x.x")
_v(FILLS, "fill_24_taiko", "2/4", "两拍连打", taiko="XxxxXXXX", odaiko="X.......")
_v(FILLS, "fill_24_luogu", "2/4", "锣鼓收头：仓 才台 仓（近似）", daluo="X...X...", naobo="X.x.X...", xiaoluo="X.xxX...", bangu="xxxxX...")
_v(FILLS, "fill_24_tek", "2/4", "达布卡两拍连打", darbuka_dum="X.......", darbuka_tek="..xxX.X.", darbuka_ka=".x..xxxx")
_v(FILLS, "fill_78", "2+2+3/8", "七八嗵鼓下行（2+2+3）", kick="X...X...X.....", snare="Xxxx..........", tom1="....Xxxx......", floor="........XxxxXx")
_v(FILLS, "fill_78_tek", "3+2+2/8", "七八达布卡连打（3+2+2）", darbuka_dum="X.....X...X...", darbuka_tek="..xxxxX.xxX.xx")
_v(FILLS, "fill_98_tek", "2+2+2+3/8", "九八达布卡连打", darbuka_dum="X...X.......X.....", darbuka_tek="..xxX.xxX.xxX.xxxx")
_v(FILLS, "fill_108_tek", "3+2+2+3/8", "十八达布卡连打", darbuka_dum="X.........X.X.......", darbuka_tek="..xxxxX.xxX.X.X.xxxx")
_v(FILLS, "fill_54", "5/4", "五拍三连收句", ride="x.xxx.....", snare=".......XxXxx...", floor="............XxX", kick="X....")
_v(FILLS, "fill_78_322", "3+2+2/8", "七八嗵鼓下行（3+2+2）", kick="X.....X...X...", snare="Xxxxxx........", tom1="......Xxxx....", floor="..........XxxX")
_v(FILLS, "fill_78_232", "2+3+2/8", "七八嗵鼓下行（2+3+2）", kick="X...X.....X...", snare="Xxxx..........", tom1="....Xxxxxx....", floor="..........XxxX")
_tihai({}, "4/4", "三遍收句，第三遍的 Dha 落在下一小节第一拍", "tihai")
_tihai(dict(tabla_tin="xx.", tabla_na="..x"), "3+2+2/4", "rupak 的 tihai，落回下一圈第一拍", "tihai_rupak", 28)
_tihai(dict(tabla_tin="x.xx.x", tabla_na=".x..x.", baya_ge="X.xx.."), "2+3+2+3/4", "jhaptal 的 tihai，落回 sam", "tihai_jhaptal", 40)
_tihai({}, "2/4", "两小节的 tihai，落回下一小节第一拍", "tihai_24", 8)

_v(BUILDS, "snare_accel", "4/4", "四小节军鼓：四分→八分→十六分→三十二分", kick="X...X...X...X...|X...X...X...X...|X...X...X...X...|X...............", snare="x...x...x...x...|x.x.x.x.x.x.x.x.|xxxxxxxxxxxxxxxx|xxxxxxxxxxxxxxxxXXXXXXXXXXXX....", clap="....x.......x...|....x.......x...|x...x...x...x...|x.x.x.x.........")
_v(BUILDS, "tom_pulse", "4/4", "两小节落地嗵八分渐强", floor="o.o.o.o.x.x.x.x.|x.x.X.X.XxXxXXXX", kick="X...x...x...x...|x...x...x...x...", crash="................|..............X.")
_v(BUILDS, "clap_accel", "4/4", "两小节拍手加密", kick="X...X...X...X...|X...X...X.......", clap="x...x...x...x...|x.x.x.x.xxxxxxxx", hat="..x...x...x...x.|x.x.x.x.xxxxxxxx")
_v(BUILDS, "hat_open", "4/4", "两小节逐步打开踩镲", kick="X.......x.......|X...x...x...x...", snare="....x.......x...|....x...x...xxxx", hat="x.x.x.x.x.x.x.x.|x.x.x.x.........", openhat="................|........X.X.X.X.")
_v(BUILDS, "trap_riser", "4/4", "两小节踩镲加密、低音撤掉", hat="x.x.x.x.x.x.x.x.|xxxxxxxxxxxxxxxx", snare="x.......x.......|x...x...x.x.xxxx")
_v(BUILDS, "swing_crescendo", "4/4", "两小节爵士渐强", ride="x.xxx.xx|X.XXX.XX", pedalhat="..x...x.", snare=".o...o..|[o x] [o x] [x x x] [X X X]", kick="........|x.x.x.X.")
_v(BUILDS, "taiko_accel", "4/4", "四小节太鼓加密", taiko="X.......X.......|X...X...X...X...|X.x.X.x.X.x.X.x.|XxxxXxxxXXXXXXXX", odaiko="X...............|X.......X.......|X...X...X...X...|X...X...X.X.X.X.", suscymbal="................|................|x---------------|----------------")
_v(BUILDS, "perc_layer", "4/4", "两小节打击层叠加", shaker="xxxxxxxxxxxxxxxx|XxxxXxxxXxxxXxxx", conga_mute="................|x.x.x.x.x.x.x.x.", conga_hi="..x...x...x...x.|..x...xx..x.xxxx", clap="................|....x...x...x.x.")
_v(BUILDS, "luogu_cui", "4/4", "两小节催紧（近似撕边）", bangu="x.x.x.x.x.x.x.x.|xxxxxxxxxxxxxxxx", naobo="x...x...x...x...|x.x.x.x.xxxxxxxx", xiaoluo="....x.......x...|x...x...x.x.xxxx", tanggu="x.......x.......|x...x...x.x.x.x.")
_v(BUILDS, "build_34", "3/4", "两小节三拍渐强", floor="o...o...o...|x.x.x.x.XxXx", snare="............|....x.x.xxxx", suscymbal="x-----------|------------")
_v(BUILDS, "build_68", "6/8", "两小节六八渐强", floor="o.....o.....|x.x.x.XxXxXx", snare="......x.....|x.x.x.xxxxxx", kick="X.....x.....|X.....X.....")
_v(BUILDS, "build_128", "12/8", "两小节十二八渐强", floor="o..o..o..o..|x..x..xxxXXX", snare="...x.....x..|...x..xxxXXX", dundun="X.....X.....|X..X..X..X..")
_v(BUILDS, "build_24", "2/4", "四小节两拍渐密", taiko="X...X...|X.x.X.x.|XxxxXxxx|XXXXXXXX", bangu="x.x.x.x.|xxxxxxxx|xxxxxxxx|XXXXXXXX")
_v(BUILDS, "build_78", "2+2+3/8", "两小节七八渐强（2+2+3）", floor="x...x...x.....|xxxxxxxxXXXXXX", kick="X...X...X.....")
_v(BUILDS, "build_98", "2+2+2+3/8", "两小节九八渐强", darbuka_dum="X...X...X...X.....|X...X...X...X.X.X.", darbuka_tek="..x...x...x...x.x.|xxxxxxxxxxxxXXXXXX")
_v(BUILDS, "build_108", "3+2+2+3/8", "两小节十八渐强", darbuka_dum="X.........X.X.......|X.........X.X...X.X.", darbuka_tek="......x.......x.....|x.x.x.xxxxxxxxXXXXXX")
_v(BUILDS, "build_54", "5/4", "两小节五拍渐强", ride="x.xxx.x.x.|X.XXX.X.X.", snare=".o...o....|x x x [x x x] [x x x]", kick="X.....x...|X.x.x.X.X.")
_v(BUILDS, "build_78_322", "3+2+2/8", "两小节七八渐强（3+2+2）", floor="x.....x...x...|xxxxxxxxxxXXXX", kick="X.....X...X...")
_v(BUILDS, "build_78_232", "2+3+2/8", "两小节七八渐强（2+3+2）", floor="x...x.....x...|xxxxxxxxxxXXXX", kick="X...X.....X...")

_v(HALVES, "rock_half", "4/4", "军鼓移到第三拍", kick="X.....x.......x.", snare="........X.......", hat="x.x.x.x.x.x.x.x.")
_v(HALVES, "heavy_half", "4/4", "重型半速：中国镲四分", kick="X..X..x.....X.x.", snare="........X.......", china="X...X...X...X...")
_v(HALVES, "trap_half", "4/4", "陷阱式半速", kick808="X.....x...x.....", clap="........X.......", hat="x.x.x.xxx.x.x.x.")
_v(HALVES, "edm_half", "4/4", "电子半速落点", kick="X.........x.....", snare2="........X.......", clap="........X.......", hat="..x...x...x...xx")
_v(HALVES, "dnb_half", "4/4", "鼓打贝斯半速", kick="X.........X.....", snare="........X.....o.", hat="x.x.x.x.x.x.x.xx", ride="x...x...x...x...")
_v(HALVES, "swing_half", "4/4", "爵士半速：叮叮镲放宽一倍，脚镲落第三拍", ride="X...x..x", pedalhat="....x...", kick="o.......", snare=".....o..")
_v(HALVES, "epic_half", "4/4", "史诗半速", odaiko="X.......x.......", dagu="X.....x.........", snare="........X.......", impact="X...............")
_v(HALVES, "latin_half", "4/4", "拉丁浪漫半速", conga_slap="....x...........", conga_hi="............x.x.", bongo_hi="x.x.x.x.x.x.x.x.", maracas="x.x.x.x.x.x.x.x.", kick="X...........x...")

# ───────────────────────── 风格鼓型 ─────────────────────────
GROOVES, _FAM = {}, {}       # _FAM 家族 → (过门, 推进, 半速, 检索词)


def _fam(name, zh, fills="", build="", half=""): _FAM[name] = (tuple(fills.split()), build, half, zh)


_fam("rock", "摇滚", "tom_run16 half_tom", "tom_pulse", "rock_half")
_fam("pop", "流行", "half_tom snare_pickup", "hat_open", "rock_half")
_fam("metal", "金属 摇滚", "blast_fill tom_run16", "tom_pulse", "heavy_half")
_fam("funk", "放克 灵魂 律动布鲁斯", "linear_funk snare_pickup", "snare_accel", "rock_half")
_fam("dance", "电子 舞曲", "edm_gap edm_snare", "snare_accel", "edm_half")
_fam("break", "电子 碎拍", "dnb_chop snare_16", "snare_accel", "dnb_half")
_fam("hiphop", "嘻哈", "tape_stop snare_pickup", "hat_open", "trap_half")
_fam("trap", "嘻哈 陷阱 电子", "trap_roll tape_stop", "trap_riser", "trap_half")
_fam("african", "非洲", "clap_break snare_pickup", "perc_layer", "edm_half")
_fam("caribbean", "加勒比 拉丁", "tape_stop edm_gap", "snare_accel", "trap_half")
_fam("reggae", "牙买加 雷鬼 加勒比", "reggae_fill tape_stop", "perc_layer", "rock_half")
_fam("latin", "拉丁 古巴 加勒比", "latin_abanico flam_stop", "perc_layer", "latin_half")
_fam("brazil", "拉丁 巴西", "samba_break snare_pickup", "perc_layer", "latin_half")
_fam("jazz", "爵士 摇摆", "swing_triplet swing_setup", "swing_crescendo", "swing_half")
_fam("brush", "爵士 鼓刷", "brush_turn swing_setup", "swing_crescendo")
_fam("shuffle", "布鲁斯 洗牌", "swing_triplet", "swing_crescendo")
_fam("waltz", "圆舞曲 三拍", "fill_34_tom fill_34_soft", "build_34")
_fam("jazzwaltz", "爵士 圆舞曲 三拍", "fill_34_swing fill_34_soft", "build_34")
_fam("68", "六八拍 复拍子", "fill_68_tom fill_68_soft", "build_68")
_fam("128", "十二八拍 复拍子 布鲁斯", "fill_128_tom", "build_128")
_fam("bell", "非洲 铃型 时间线", "fill_128_drum fill_128_tom", "build_128")
_fam("march", "进行曲 军乐", "march_roll snare_16", "snare_accel", "rock_half")
_fam("arab", "阿拉伯 伊卡", "tek_roll", "perc_layer")
_fam("arab24", "阿拉伯 伊卡", "fill_24_tek", "build_24")
_fam("arab108", "阿拉伯 伊卡 奇数拍", "fill_108_tek", "build_108")
_fam("turk98", "土耳其 巴尔干 奇数拍", "fill_98_tek", "build_98")
_fam("balkan78", "巴尔干 奇数拍", "fill_78_tek fill_78_322", "build_78_322")
_fam("78", "奇数拍 前卫", "fill_78", "build_78")
_fam("78c", "奇数拍 前卫", "fill_78_232", "build_78_232")
_fam("india", "印度 塔拉", "tihai", "perc_layer")
_fam("taiko", "日本 太鼓", "taiko_run epic_hits", "taiko_accel", "epic_half")
_fam("epic", "影视 史诗", "epic_hits taiko_run", "taiko_accel", "epic_half")
_fam("opera", "中国 戏曲 锣鼓", "luogu_shou", "luogu_cui")
_fam("opera24", "中国 戏曲 锣鼓", "fill_24_luogu", "build_24")
_fam("ban", "中国 戏曲 板式 板眼")
_fam("gamelan", "甘美兰 爪哇 锣圈")
_fam("spanish", "西班牙 弗拉门戈")
_fam("none", "其他")


def _g(name, zh, fam, meter, bpm, feel, doc, *, approx=False, fills=None, build=None, half=None, clave=None, cycle=1, rows=None, **parts):
    f, b, h, _ = _FAM[fam]; rows = {**(rows or {}), **parts}
    if name in GROOVES: raise YueError(f"鼓型重名 {name}")
    GROOVES[name] = Groove(rows, name=name, zh=zh, family=fam, meter=Meter.parse(meter), bpm=bpm, feel=feel, doc=doc, approx=approx, clave=clave, cycle=cycle,
                           fills=tuple(fills.split()) if fills is not None else f, build=b if build is None else build, half=h if half is None else half)


def _sides(name, zh, fam, meter, bpm, feel, doc, rows, **k):
    """先写 3-2，自动对调两小节得到 2-3"""
    _g(name + "_32", zh + "3-2", fam, meter, bpm, feel, doc + "；三侧在前", clave="3-2", cycle=2, rows=rows, **k)
    swap = {a: '|'.join(b.split('|')[::-1]) for a, b in rows.items()}
    _g(name + "_23", zh + "2-3", fam, meter, bpm, feel, doc + "；二侧在前", clave="2-3", cycle=2, rows=swap, **k)


H8 = "x.x.x.x.x.x.x.x."; H8A = "X.x.X.x.X.x.X.x."; H16 = "XxxxXxxxXxxxXxxx"; H4 = "x...x...x...x..."; BB = "....X.......X..."; FOUR = "X...X...X...X..."; OFF = "..x...x...x...x."

_g("rock_basic", "基本摇滚", "rock", "4/4", (95, 140), "straight", "万用八分摇滚", kick="X.......x.x.....", snare=BB, hat=H8A)
_g("rock_driving", "推进摇滚", "rock", "4/4", (120, 160), "push", "底鼓切分更密，适合副歌", kick="X.....x.x.x...x.", snare=BB, openhat="x...x...x...x...")
_g("rock_ballad", "摇滚慢歌", "rock", "4/4", (60, 85), "laidback", "慢速，军鼓厚", kick="X.....x.x.......", snare=BB, hat=H8A)
_g("rock_halftime", "半速摇滚", "rock", "4/4", (120, 170), "laidback", "军鼓只在第三拍，宽阔", kick="X.....x.......x.", snare="........X.......", ride="x...x...x...x...")
_g("hard_rock", "硬摇滚", "rock", "4/4", (110, 140), "straight", "半开镲四分，底鼓八分推", kick="X.x.....X.x.....", snare=BB, openhat=FOUR)
_g("rock_tom_verse", "嗵鼓主歌", "rock", "4/4", (100, 135), "straight", "落地嗵八分代替镲，主歌暗涌", kick="X.......X.......", snare=BB, floor=H8)
_g("indie_dance", "独立舞曲摇滚", "rock", "4/4", (115, 135), "straight", "四踩加反拍开镲的吉他乐队舞曲", kick=FOUR, snare=BB, hat="x...x...x...x...", openhat=OFF)
_g("surf_rock", "冲浪摇滚", "rock", "4/4", (140, 175), "push", "军鼓双击 2 与 2&", kick="X.......X.......", snare="....X.X.....X...", ride=H8)
_g("punk", "朋克", "rock", "4/4", (160, 210), "push", "底鼓军鼓对打的快八分", kick="X...X...X...X...", snare="..X...X...X...X.", hat=H8)
_g("d_beat", "D-beat硬核", "rock", "4/4", (150, 200), "push", "Discharge 式 D-beat：底鼓 1、2&、3&，军鼓 2、4", kick="X.....x...x.....", snare=BB, crash="x...x...x...x...")
_g("metal_groove", "律动金属", "metal", "4/4", (90, 125), "straight", "底鼓跟吉他切分", kick="X..xx.x.X..x..xx", snare=BB, china="x...x...x...x...")
_g("metal_double_kick", "双踩金属", "metal", "4/4", (110, 160), "straight", "十六分连续双踩", kick="XxxxXxxxXxxxXxxx", snare=BB, ride="X...X...X...X...")
_g("metal_gallop", "奔马金属", "metal", "4/4", (140, 190), "straight", "底鼓 八分+两个十六分", kick="X.xxX.xxX.xxX.xx", snare=BB, hat=H4)
_g("thrash", "鞭挞金属", "metal", "4/4", (170, 220), "push", "对打（skank beat）：底鼓在每个正拍，军鼓在每个反拍", kick=FOUR, snare="..X...X...X...X.", hat=H4)
_g("blast_beat", "爆裂鼓点", "metal", "4/4", (180, 260), "straight", "传统 blast：底鼓镲同时、军鼓交错", kick="x.x.x.x.x.x.x.x.", ride="x.x.x.x.x.x.x.x.", snare=".x.x.x.x.x.x.x.x", half="heavy_half")
_g("hammer_blast", "锤击爆裂", "metal", "4/4", (180, 260), "straight", "底鼓军鼓镲全部齐奏八分", kick="xxxxxxxx", ride="xxxxxxxx", snare="XxXxXxXx")
_g("metal_breakdown", "金属breakdown", "metal", "4/4", (120, 160), "straight", "半速重击，留大空", kick="X..X..X...X..X..", snare="........X.......", china="X...X...X...X...")
_g("pop_basic", "基本流行", "pop", "4/4", (90, 125), "straight", "干净流行，八分镲", kick="X.....x.x.......", snare=BB, hat=H8)
_g("pop_ballad", "流行慢歌", "pop", "4/4", (60, 82), "laidback", "鼓边代军鼓，空间大", kick="X.........x.....", rim=BB, hat=H8)
_g("pop_16", "十六分流行", "pop", "4/4", (80, 105), "straight", "十六分镲、切分底鼓", kick="X..x..x...x.....", snare=BB, hat=H16)
_g("electropop", "电子流行", "dance", "4/4", (110, 128), "straight", "四踩+拍手", kick=FOUR, clap=BB, hat="..x...x...x...x.", shaker="xxxxxxxxxxxxxxxx")
_g("motown", "摩城", "pop", "4/4", (105, 135), "straight", "军鼓四拍全打，铃鼓", kick="X.x.....X.x.....", snare="x...X...x...X...", tambourine="..x.X.x...x.X.x.", hat=H8)
_g("gospel", "福音", "funk", "4/4", (70, 100), "funk16", "重拍手、十六分切分底鼓", kick="X..x..x..xx...x.", snare="....X..o.o..X..o", clap=BB, hat=H8A, tambourine="xxxxxxxxxxxxxxxx")
_g("gospel_shout", "福音呼喊", "funk", "4/4", (180, 230), "push", "快速二拍子：军鼓与拍手都在每个反拍，铃鼓不停", kick="X...X...X...X...", snare="..X...X...X...X.", clap="..X...X...X...X.", tambourine="x.X.x.X.x.X.x.X.", ridebell=H4)
_g("new_wave", "新浪潮", "pop", "4/4", (115, 150), "straight", "机械八分，军鼓大混响", kick="X...X.x.X...X.x.", snare2=BB, hat=H8)
_g("synthwave", "合成器浪潮", "dance", "4/4", (80, 118), "straight", "门限混响军鼓、八分镲", kick=FOUR, snare2=BB, hat="x.x.x.x.x.x.x.x.", tom2="..............x.", half="edm_half")
_g("city_pop", "城市流行", "funk", "4/4", (95, 118), "straight", "十六分镲带开镲，轻放克", kick="X..x..x.X.x.....", snare="....X.......X..o", hat="XxxxXxx.XxxxXxx.", openhat=".......x.......x")
_g("guofeng_pop", "国风流行", "pop", "4/4", (68, 95), "laidback", "流行鼓加堂鼓木鱼点缀", kick="X.....x...x.....", snare=BB, hat=H8, tanggu="x..........x..x.", muyu="..x...x.....x...", pengling="x...............")
_g("rnb", "节奏布鲁斯", "hiphop", "4/4", (62, 92), "swing=1.3,grid=16", "松的十六分镲、响指", kick="X......x..x.....", snare="....X.......X...", snap=BB, hat="x.xxx.x.x.xxx.x.")
_g("neo_soul", "新灵魂乐", "hiphop", "4/4", (70, 95), "dilla", "醉拍感，幽灵军鼓", kick="X..x...x..x.....", snare="....X..o.o..X..o", hat="x.x.x.x.x.x.x.x.")
_g("funk_basic", "基本放克", "funk", "4/4", (92, 115), "straight", "重第一拍", kick="X.x.......x..x..", snare="....X..o....X...", hat=H16)
_g("funk_drummer", "放克鼓手", "funk", "4/4", (92, 108), "funk16", "幽灵军鼓密、单个开镲", kick="X.X...X...X..X..", snare="....X..o.o.oX..o", hat="xxxxxxx.xxxxx.xx", openhat=".......x.....x..")
_g("funk_linear", "线性放克", "funk", "4/4", (85, 110), "straight", "任何时刻只有一件响", kick="X..x......x..x..", snare="....X..o.o..X..o", hat=".xx..xx.x..x..x.")
_g("funk_displaced", "错位放克", "funk", "4/4", (100, 120), "straight", "第二个军鼓提前/推后，两小节", kick="X.x.......x.....|x.x.......x..x..", snare="....X..o.o....X.|.o..X..o.o..X...", hat=H8)
_g("second_line", "新奥尔良二线", "funk", "4/4", (90, 125), "swing=1.6,grid=16", "行进乐队军鼓滚动，重音贴 3-2 克拉维；各乐队打法不同，此为归纳型", approx=True, kick="X..x..x...x.x...", snare="xoXooXoXooXoXxoo", cowbell="x..x..x...x.x...")
_g("purdie_shuffle", "Purdie半速洗牌", "shuffle", "4/4", (115, 175), "shuffle", "反拍只在第三拍，幽灵音填三连的中间一格（真三连，写十二格）；若把反拍记在 2、4，速度要除以二", kick="X....x....x.", snare=".o..o.Xo..o.", hat="x.xx.xx.xx.x", fills="", build="")
_g("disco", "迪斯科", "dance", "4/4", (110, 128), "straight", "四踩、反拍开镲", kick=FOUR, snare=BB, hat="x...x...x...x...", openhat=OFF)
_g("disco_16", "十六分迪斯科", "dance", "4/4", (108, 124), "straight", "十六分镲加康加", kick=FOUR, snare=BB, hat="xx.xxx.xxx.xxx.x", openhat=OFF, conga_hi="..x..x....x..xx.", tambourine="....x.......x...")
_g("house", "浩室", "dance", "4/4", (118, 128), "house", "四踩、反拍开镲、二四拍手", kick=FOUR, clap=BB, openhat=OFF, hat="xx.xxx.xxx.xxx.x")
_g("deep_house", "深浩室", "dance", "4/4", (116, 124), "house", "轻、摇摆、鼓边点缀", kick="x...x...x...x...", clap=BB, openhat=OFF, rim="...x..x....x..x.", shaker="xoxoxoxoxoxoxoxo")
_g("tech_house", "科技浩室", "dance", "4/4", (122, 130), "house", "打击乐循环密，低频干净", kick=FOUR, clap=BB, hat=OFF, conga_lo="...x..x......x..", rim=".x....x..x....x.", shaker="xxxxxxxxxxxxxxxx")
_g("afro_house", "非洲浩室", "african", "4/4", (118, 125), "swing=1.3,grid=16", "四踩加复节奏手鼓", kick=FOUR, rim="x..x..x...x.x...", djembe_tone="..x..x.x..x..x.x", djembe_bass="x.......x.......", shaker=H16)
_g("techno", "铁克诺", "dance", "4/4", (125, 140), "techno", "硬四踩、反拍镲，少变化", kick=FOUR, hat=OFF, clap="............x...", ride="x.x.x.x.x.x.x.x.")
_g("minimal_techno", "极简铁克诺", "dance", "4/4", (122, 130), "techno", "细碎噪声点，三对四错位", kick=FOUR, hat=OFF, noise="x..x..x..x..x..x", rim="..........x..x..")
_g("hard_techno", "硬核铁克诺", "dance", "4/4", (140, 160), "techno", "低频滚动填满反拍", kick="XoooXoooXoooXooo", openhat=OFF, clap=BB)
_g("trance", "迷幻舞曲", "dance", "4/4", (132, 142), "straight", "四踩、反拍开镲、十六分镲", kick=FOUR, clap=BB, openhat=OFF, hat="xx.xxx.xxx.xxx.x", shaker="xxxxxxxxxxxxxxxx")
_g("future_bass", "未来贝斯", "trap", "4/4", (130, 160), "trap", "半速，军鼓拍手叠层", kick="X.....x...x.....", snare2="........X.......", clap="........X.......", hat="x.x.x.x.x.xxx.x.", fills="edm_gap trap_roll", build="snare_accel")
_g("uk_garage", "英式车库2-step", "dance", "4/4", (128, 136), "swing=1.6,grid=16", "底鼓缺第三拍，切碎镲", kick="X.........x.....", snare=BB, hat="..x...x.x.x...x.", rim=".......x..x....x", half="edm_half")
_g("jersey_club", "泽西俱乐部", "dance", "4/4", (130, 145), "straight", "标志性五连底鼓", kick="X...X...X..X..X.", clap=BB, hat="x.x.x.x.x.x.x.x.")
_g("dnb", "鼓打贝斯", "break", "4/4", (170, 178), "dnb", "two-step：底鼓 1 与 3&", kick="X.........X.....", snare=BB, hat=H8, ride="..x...x...x...x.")
_g("liquid_dnb", "流动鼓打贝斯", "break", "4/4", (170, 176), "dnb", "幽灵军鼓多、叮叮镲", kick="X.........x..x..", snare="....X..o.o..X..o", ride=H8, shaker="xxxxxxxxxxxxxxxx")
_g("jungle", "丛林", "break", "4/4", (158, 172), "dnb", "Amen 类碎拍的两小节缩写，第二小节军鼓延后；完整四小节用 amen", kick="X.X.......XX....|X.X.......X.....", snare="....X..o.o..X..o|....X..o.o....X.", ride="x.x.x.x.x.x.x.x.|x.x.x.x.x...x.x.", crash="................|..........x.....")
_g("breakbeat", "碎拍", "break", "4/4", (100, 138), "swing=1.3,grid=16", "Big beat/碎拍舞曲", kick="X.x.......x.....|X.x....x..x.....", snare="....X..o....X...", hat=H8)
_g("dubstep", "回响贝斯", "dance", "4/4", (138, 145), "straight", "半速，军鼓第三拍", kick="X.....x.........|X.........x..x..", snare="........X.......", hat="x..x..x...x..x..", half="trap_half")
_g("trap", "陷阱", "trap", "4/4", (130, 160), "trap", "808 低鼓、滚镲，军鼓第三拍", kick808="X.....x...x.....|X..x......x..x..", clap="........X.......", hat="x.x.x.x.x.x.x.x.x.x.x.xxx.x.x.x.|x.x.x.x.xxxxx.x.x.x.x.x.x.xxxxxx")
_g("trap_soul", "陷阱灵魂", "trap", "4/4", (110, 140), "trap", "慢松、低鼓少", kick808="X.........x.....", snap="........X.......", hat="x.x.x.x.x.xxx.x.")
_g("boom_bap", "东岸嘻哈", "hiphop", "4/4", (84, 98), "swing=1.6,grid=16", "重军鼓、摇摆采样感", kick="X.x....x..x.....", snare=BB, hat=H8A)
_g("lofi", "低保真嘻哈", "hiphop", "4/4", (68, 90), "dilla", "软底鼓、鼓边、懒拍", kick="x......x..x.....", snare=BB, hat="x.x.x.xox.x.x.x.", noise="x.......x.......")
_g("west_coast", "西岸嘻哈", "hiphop", "4/4", (88, 102), "swing=1.3,grid=16", "G-funk，拍手厚", kick="X..x..x...x.....", clap=BB, snare=BB, hat=H8, cowbell="..............x.")
_g("drill", "英式drill", "trap", "4/4", (138, 145), "trap", "3-3-2 镲；军鼓第一小节第三拍、第二小节第四拍（常见教法，也有人放在 4&）", kick808="X.....x....x....|..x...x...x.....", snare="........X.......|............X...", hat="x..x..x.x..x..x.|x..x..x.x..x.xxx")
_g("phonk", "漂移phonk", "trap", "4/4", (130, 165), "trap", "失真 808 与牛铃动机", kick808="X..x..x.X..x..x.", clap=BB, cowbell="x..x..x.x.x..x..", hat=H8, half="trap_half")
_g("reggaeton", "雷击顿dembow", "caribbean", "4/4", (85, 100), "straight", "四踩上叠 3-3-2 军鼓", kick="X...x...X...x...", snare="...x..x....x..x.", hat=H8)
_g("dancehall", "舞厅雷鬼", "caribbean", "4/4", (90, 110), "straight", "底鼓军鼓合成 3-3-2", kick="X..x....X..x....", snare="......X.......X.", hat=H8, rim="...........x....")
_g("moombahton", "慕巴顿", "caribbean", "4/4", (105, 112), "straight", "dembow 加电子厚底", kick=FOUR, snare2="...x..x....x..x.", clap="............x...", openhat=OFF, fills="edm_gap edm_snare")
_g("afrobeat", "非洲节拍Fela", "african", "4/4", (95, 125), "straight", "Tony Allen 式：镲切分、底鼓对话", kick="X..x..x...x..x..", snare="....o..x..o.X..o", hat="x.xxx.x.x.xxx.x.", openhat=".............x..", shaker=H16, agogo_hi="x.x..x.x.x..x.x.", approx=True)
_g("afrobeats", "现代非洲流行", "african", "4/4", (98, 116), "swing=1.3,grid=16", "3-2 鼓边、轻四踩", kick="X...x...x..x....", rim="...x..x...x.x...", shaker="xxXxxxXxxxXxxxXx", conga_hi="......x.......xx")
_g("amapiano", "阿玛皮亚诺", "african", "4/4", (108, 115), "swing=1.3,grid=16", "沙筒推动、圆木鼓低音", kick="x...x...x...x...", shaker="xoXoxoXoxoXoxoXx", logdrum="...x..x....x..xx", rim="......x....x....", clap="............o...")
_g("gqom", "德班gqom", "african", "4/4", (122, 128), "straight", "破碎的三连踩，黑暗", kick="X..X..X...X..X..", clap="......x.......x.", tom3="...x..xx...x..x.", shaker="x.x.x.x.x.x.x.x.")
_g("reggae_one_drop", "雷鬼one-drop", "reggae", "4/4", (130, 170), "reggae", "底鼓鼓边同落第三拍，第一拍空；切音在 2、4。有人把它记成一半速度（drop 在 2、4），本库不用那种记法", kick="........X.......", rim="........X.......", hat="x.x.x.x.x.x.x.xo")
_g("reggae_steppers", "雷鬼steppers", "reggae", "4/4", (130, 170), "reggae", "每个四分都有底鼓（各家叫法不一：也有人把这叫 rockers，把每个八分都有的叫 steppers）", kick=FOUR, rim="........X.....x.", hat="x.xxx.x.x.xxx.x.")
_g("reggae_rockers", "雷鬼rockers", "reggae", "4/4", (130, 170), "reggae", "底鼓一、三拍，第一拍不空，更推动（各家叫法不一，本库取这一种）", kick="X.......X.....x.", rim="........X.......", snare="....o.......o...", hat=H8A)
_g("dub", "回响雷鬼", "reggae", "4/4", (124, 156), "reggae", "极稀，留给延迟", kick="........X.......", rim="........X.....o.", hat="..x.......x...x.", openhat="......x.........")
_g("ska", "斯卡", "reggae", "4/4", (120, 170), "push", "反拍镲、二四军鼓底鼓", kick="....X.......X...", rim=BB, hat="..X...X...X...X.", fills="snare_pickup reggae_fill")
_g("bossa", "巴萨诺瓦", "brazil", "4/4", (110, 150), "bossa", "两小节鼓边型：比颂乐克拉维的最后一击晚一格", kick="x..xx..x", rim="x..x..x.|..x..x..", hat="xxxxxxxx", fills="snare_pickup", half="")
_g("samba", "桑巴", "brazil", "4/4", (90, 125), "samba", "一小节 = 两个 2/4：苏尔多开音在每个 2/4 的第二拍；坦博林为 teleco-teco，阿哥哥铃与它同侧；军鼓十六分不断，重音 x..xx..x", surdo_mute="x.......x.......", surdo="....X.......X...", tamborim="x.x.xx.x.x.x.xx.", shaker="XxxXXxxXXxxXXxxX", agogo_hi="......x......x.x", agogo_lo="x.x.x....x.x....", snare="XooXXooXXooXXooX")
_g("samba_kit", "套鼓桑巴", "brazil", "4/4", (90, 125), "samba", "底鼓 x..xx..x 连绵", kick="x..xX..xx..xX..x", rim="x..x.x.x..x.x.x.", ride="x.xxx.xxx.xxx.xx", pedalhat=BB)
_g("baiao", "巴伊昂", "brazil", "4/4", (95, 125), "swing=1.3,grid=16", "扎本巴低音第一下捂住、第二下放开（x..x....），三角铁十六分不断、每拍反面放开；细枝条敲鼓边是归纳", surdo="...X.......X....", surdo_mute="x.......x.......", rim="......x.......x.", triangle="..x...x...x...x.", triangle_mute="xx.xxx.xxx.xxx.x")
_g("partido_alto", "帕蒂多阿尔托", "brazil", "4/4", (80, 110), "swing=1.3,grid=16", "低音与拍击合成一条切分：x.x..x.x.x..x.x.，二侧在前", kick="x....x.x....x.x.", rim="..x......x......", hat=H16)
_g("songo", "松戈", "latin", "4/4", (95, 125), "straight", "套鼓化的古巴律动", kick="...x..x....x..x.", rim="....x...........", snare="..o..o.x.o....x.", cowbell="x...x...x...x...", tom2="............x...", pedalhat="x...x...x...x...", approx=True)
_g("cha_cha", "恰恰", "latin", "4/4", (110, 130), "straight", "刮瓜 长-短短；廷巴手一直守在小铃（恰恰铃）上打四拍", guiro="X-..X-..", guiro_short="..xx..xx", cha_bell="X.x.X.x.", conga_mute="ox.xox..", conga_slap="..X.....", conga_hi="......XX")
_g("bachata", "巴恰塔", "latin", "4/4", (118, 145), "straight", "第四拍低鼓重", guiro_short="XxxxXxxx", bongo_hi="Xxx.Xxx.", bongo_lo="...x..Xx", kick="x...x.X.", approx=True)
_g("merengue", "梅伦格", "latin", "4/4", (120, 160), "push", "坦波拉两小节 2/4 一句，末拍四个十六分滚入下一句；金属刮瓜、康加为归纳型", kick=FOUR, guiro_short="X.xxX.xxX.xxX.xx", tambora="X..Xx.X.x.X.Xxxx", conga_hi="......xx......xx", approx=True)
_g("cumbia", "昆比亚", "latin", "4/4", (85, 110), "swing=1.3,grid=16", "刮棒长短短、反拍小鼓", kick="X.......X.......", guiro_short="X.xxX.xxX.xxX.xx", conga_hi=OFF, conga_lo="............x.x.", cowbell="x...x...x...x...")
_g("bolero", "拉丁波莱罗", "latin", "4/4", (72, 105), "straight", "浪漫慢板：沙锤八分、康加", maracas="X.x.x.x.x.x.x.x.", conga_slap="....x...........", conga_hi="............x.x.", conga_lo="x...............", bongo_hi="x.xxx.x.x.x.x.x.", rim="x...........x...")
_g("tango", "探戈", "march", "4/4", (110, 132), "tango", "marcato 四拍重一三，弱起入", grancassa="X.......x.......", snare="x...x...x...x.xX", half="", approx=True)
_g("habanera", "哈巴涅拉", "latin", "2/4", (60, 90), "straight", "3-3-2 前身：附点八分-十六分-八分-八分", kick="X..xx.x.", castanets="..x...xx", tambourine="....x...", fills="", build="", half="")
_g("jazz_swing", "爵士摇摆", "jazz", "4/4", (120, 220), "swing_auto", "叮叮镲 spang-a-lang，重音在 2、4；写八分，长短比随速度由 feel 定", ride="x.Xxx.Xx", pedalhat="..X...X.", kick="oooo", snare=".....o..")
_g("jazz_uptempo", "快速爵士", "jazz", "4/4", (220, 320), "swing_auto", "快板，摇摆自然趋平；重音仍在 2、4", ride="x.Xxx.Xx", pedalhat="..x...x.", snare="...o....|.o....o.", kick="........|...x....", fills="snare_pickup", build="", half="")
_g("big_band", "大乐队摇摆", "jazz", "4/4", (130, 200), "swing_auto", "踩镲 1、3 开，2、4 闭；底鼓四拍轻踩", openhat="x...x...", hat="..Xx..Xx", kick="oooo", snare="..o...o.", fills="swing_setup swing_triplet")
_g("brush_ballad", "鼓刷慢板", "brush", "4/4", (55, 80), "swing_medium", "扫圈加轻点；要自由速度就用 s.tempo 曲线", brush_sweep="x-x-x-x-", brush_tap="..x...xo", pedalhat="..x...x.", kick="o...")
_g("brush_swing", "鼓刷中速", "brush", "4/4", (100, 170), "swing_auto", "鼓刷敲 spang-a-lang", brush_tap="x.Xxx.Xx", brush_sweep="x-x-x-x-", pedalhat="..x...x.")
_g("shuffle", "洗牌布鲁斯", "shuffle", "4/4", (95, 160), "shuffle", "德州洗牌：两只手都打长短，2、4 重；写八分，长短交给 feel", kick="X.x.X.x.", snare="ooXoooXo", hat="xxxxxxxx")
_g("slow_blues", "十二八慢布鲁斯", "128", "12/8", (68, 105), "laidback", "三连八分镲（即附点四分 45–70）", kick="X.....X....x", snare="...X.....X..", hat="xxxxxxxxxxxx")
_g("doo_wop", "嘟哇十二八", "128", "12/8", (82, 128), "straight", "五十年代慢三连", kick="X.....X.....", snare="...X.....X..", ride="XxxXxxXxxXxx")
_g("ballad_68", "六八慢歌", "68", "6/8", (68, 112), "laidback", "底鼓一、军鼓四（即附点四分 45–75）", kick="X....x", snare="...X..", hat="xxxxxx")
_g("rock_68", "六八摇滚", "68", "6/8", (90, 142), "straight", "两小节底鼓变化", kick="X....x|X.x..x", snare="...X..", hat="XxxXxx")
_g("irish_jig", "爱尔兰吉格", "68", "6/8", (158, 200), "straight", "宝兰鼓式三连（用太鼓类低鼓近似），附点四分约 105–133", tanggu="XoxXox", shaker="xxxxxx", approx=True)
_g("waltz", "圆舞曲", "waltz", "3/4", (85, 180), "waltz_viennese:0.5", "强弱弱", kick="X...........", snare="....x...x...", hat="....x...x...")
_g("waltz_pop", "流行三拍", "waltz", "3/4", (80, 130), "straight", "军鼓在第三拍或第二拍", kick="X.....x.....", snare="........X...", hat="x.x.x.x.x.x.")
_g("jazz_waltz", "爵士圆舞曲", "jazzwaltz", "3/4", (110, 190), "swing_auto", "叮叮镲 1、2、2&、3，脚镲第二拍", ride="x.Xxx.", pedalhat="..x...", kick="x..", snare="...o..")
_g("bolero_ravel", "西班牙波莱罗", "waltz", "3/4", (60, 76), "straight", "拉威尔式军鼓两小节顽固型（八分音符与十六分三连），响板是一般波莱罗舞曲的添加", snare="X..xxxx..xxxx..x..|X..xxxx..xxxxxxxxx", grancassa="x.....", castanets="x.....", fills="", build="")
_g("jazz_54", "五拍爵士", "jazz", "5/4", (150, 185), "swing_auto", "3+2 分组", ride="x.xxx.x.xx", pedalhat="..x.....x.", kick="X.....x...", snare=".....o...o", fills="fill_54", build="build_54", half="")
_g("prog_78", "七八前卫", "78", "2+2+3/8", (110, 170), "straight", "2+2+3，军鼓落第三、七个八分", kick="X.....x.x.....", snare="....X.......X.", hat="x.x.x.x.x.x.x.")
_g("march", "进行曲", "march", "4/4", (108, 124), "march", "军鼓十六分、大鼓一三", grancassa="X.......X.......", snare="X.xxX.xxX.xxXxxx", crash="x.......x.......")
_g("military_cadence", "军鼓行进", "march", "4/4", (90, 116), "march", "单军鼓队列", snare="X..xX..xXxxxX.x.|X..xX..xXxxxXxxx", grancassa="X.......X.......")
_g("polka", "波尔卡", "march", "2/4", (105, 130), "straight", "蹦擦", kick="X...X...", snare="..x...x.", fills="", build="", half="")
_g("country_train", "乡村火车", "rock", "4/4", (100, 150), "straight", "鼓刷十六分、反拍重音", kick="X...X...X...X...", brush_tap="ooXoooXoooXoooXo", fills="snare_pickup snare_16")
_g("country_two_step", "乡村两步", "rock", "4/4", (90, 130), "straight", "底鼓一三鼓边二四", kick="X.......X.......", rim=BB, hat=H8, fills="snare_pickup half_tom")
_g("maqsum", "马克苏姆", "arab", "4/4", (90, 130), "straight", "D T . T D . T .", darbuka_dum="X.......X.......", darbuka_tek="..x...x.....x...", darbuka_ka="...oo..o.oo..ooo", tambourine="x.xxx.xxx.xxx.xx")
_g("baladi", "巴拉迪", "arab", "4/4", (80, 115), "straight", "D D . T D . T .", darbuka_dum="X.X.....X.......", darbuka_tek="......x.....x...", darbuka_ka="....oo...oo..ooo", tambourine="x...x...x...x...")
_g("saidi", "赛迪", "arab", "4/4", (90, 125), "push", "D T . D D . T .，上埃及棍舞", darbuka_dum="X.....X.X.......", darbuka_tek="..x.........x...", darbuka_ka="...oo....oo..o.o", dhol_lo="X.....X.X.......")
_g("malfuf", "马尔福夫", "arab24", "2/4", (90, 140), "straight", "D..T..T.", darbuka_dum="X.......", darbuka_tek="...x..x.", darbuka_ka=".oo.oo.o")
_g("ayoub", "阿尤布", "arab24", "2/4", (80, 160), "straight", "D..KD.T.，催眠舞", darbuka_dum="X...X...", darbuka_tek="......x.", darbuka_ka="...x....")
_g("samai_thaqil", "萨马伊", "arab108", "3+2+2+3/8", (50, 85), "straight", "D..T.DDT..（即八分 100–170）", darbuka_dum="X....XX...", darbuka_tek="...x...x..", darbuka_ka=".oo.o...oo")
_g("aksak_98", "土耳其九八", "turk98", "2+2+2+3/8", (60, 120), "push", "aksak usulü，karşılama 用：düm te-ke düm tek tek（2+1+1+2+2+1，即八分 120–240）；各地末组不同", darbuka_dum="X...X....", darbuka_tek="..x...x.x", darbuka_ka=".o.x.o.o.")
_g("aksak_78", "巴尔干七八", "balkan78", "3+2+2/8", (90, 140), "push", "3+2+2，kalamatianos 一类（即八分 180–280）", darbuka_dum="X......", darbuka_tek="...x.x.", darbuka_ka=".oo.o.o", tambourine="x..x.x.")
_g("tintal", "印度十六拍tintal", "india", "4/4", (60, 200), "straight", "Dha Dhin Dhin Dha ×2 | Dha Tin Tin Ta | Ta Dhin Dhin Dha；第三小节是 khali，低音鼓从第二拍起收住", cycle=4, tabla_na="X..x|x..x|x..x|x..x", tabla_tin=".xx.|.xx.|.xx.|.xx.", baya_ge="Xxxx|xxxx|x...|.xxx")
_g("keherwa", "印度八拍keherwa", "india", "4/4", (80, 130), "straight", "Dha Ge Na Ti | Na Ka Dhi Na；平直八分，民间风格可另给轻摇摆", tabla_na="X.x.x..x", tabla_te="...x....", tabla_tin="......x.", baya_ge="Xx....x.", baya_ke=".....x..")
_g("dadra", "印度六拍dadra", "none", "6/8", (60, 110), "straight", "Dha Dhin Na | Dha Tin Na；后半另有 Na Tin Na 的传本", tabla_na="X.xx.x", tabla_tin=".x..x.", baya_ge="Xx.x..", fills="fill_68_soft", build="build_68")
_g("bhangra", "旁遮普bhangra", "india", "4/4", (90, 115), "swing=1.6,grid=16", "多尔鼓 chaal 的归纳型：低面点一、三拍，高面不停", approx=True, dhol_lo="X.....x.X.....x.", dhol_hi="x.xxx.x.x.xxx.x.", clap=BB, fills="snare_pickup")
_g("bell_128", "西非标准铃", "bell", "12/8", (135, 202), "straight", "七击标准型 2-2-1-2-2-2-1（即附点四分 90–135）；沙铃 axatse 把铃型打在膝上（重），空当往上打在手上（轻）", agogo_hi="X.x.xx.x.x.x", cabasa="X.XxXXxXxXxX", dundun="X.....x.....")
_g("agbekor", "埃维agbekor", "bell", "12/8", (142, 195), "straight", "铃+沙铃+三对二支鼓", agogo_lo="X...........", agogo_hi="..x.xx.x.x.x", cabasa="X.XxXXxXxXxX", djembe_slap=".xx.xx.xx.xx", djembe_tone="...xx....xx.", dundun="....xx....xx", approx=True)
_g("djembe_kuku", "金贝kuku", "african", "4/4", (105, 140), "swing=1.3,grid=16", "几内亚金贝合奏", djembe_slap="X..x...xX..x...x", djembe_tone="..x..xx...x..xx.", djembe_bass="x.......x.......", dundun="X..x..x.X.x...x.", approx=True)
_g("taiko_matsuri", "太鼓祭典", "taiko", "4/4", (95, 140), "straight", "祭囃子一类 don doko 的归纳型，各地不同", approx=True, taiko="X..xX.x.X..xX.x.", shime="x.xxx.xxx.xxx.xx", taiko_rim="......x.......x.", half="epic_half")
_g("taiko_oroshi", "太鼓渐落", "taiko", "4/4", (60, 110), "straight", "由疏到密的滚落（近似）；真正的加速请配 s.tempo 曲线", odaiko="X.......X.......|X...X...X.X.XXXX", shime="................|..x...x.xxxxxxxx", approx=True)
_g("jijifeng", "急急风", "opera24", "2/4", (150, 220), "push", "仓才仓才……：大锣与铙钹小锣急速交替，配上下场与开打（网格近似，实为散起渐快，请配 s.tempo 曲线）", daluo="X...X...", naobo="X.x.X.x.", xiaoluo="x.x.x.x.", bangu="xxxxxxxx", approx=True)
_g("man_changchui", "慢长锤", "opera", "4/4", (60, 90), "straight", "仓七台七反复；接西皮原板、慢板、二六，速度随唱腔。收住时接 仓七 台才台 | 仓", daluo="X...X...", naobo="Xx.xXx.x", xiaoluo="x.x.x.x.", bangu="x.xxx.xx", ban="x.......", approx=True)
_g("kuai_changchui", "快长锤", "opera24", "2/4", (110, 160), "push", "仓七台七，催场（字谱通例，网格近似）", daluo="X...", naobo="Xx.x", xiaoluo="x.x.", bangu="xxxxxxxx", approx=True)
_g("chou_tou", "抽头", "opera", "4/4", (90, 130), "straight", "仓 台台 才台 乙台；又名七字锣，接二黄原板、四平调，网格近似", daluo="X.......", naobo="X...x...", xiaoluo="x.xxxx.x", bangu="x.xxx.xx", approx=True)
_g("si_ji_tou", "四击头", "opera24", "2/4", (80, 120), "straight", "亮相：大台 | 仓 - | 仓 才台 | 仓台 才台 | 仓，大锣共四记，亮相定在末一记（五小节一次，不循环；网格近似）", daluo="....|X...|X...|X...|X...", naobo="....|X...|X.x.|X.x.|X...", xiaoluo="...x|X...|X.xx|Xxxx|X...", bangu="..xx|x...|x.xx|xxxx|X...", approx=True, build="", cycle=5)
_g("wuxia_epic", "武侠史诗", "epic", "4/4", (85, 125), "straight", "大鼓堂鼓打底，锣镲点睛", dagu="X.....x.X.......", tanggu="X.xxx.xxX.xxxxxx", tanggu_rim="....x.......x...", naobo="........x.......", daluo="X...............|................", bangzi="..x...x...x...x.")
_g("wuxia_chase", "武侠追逐", "epic", "4/4", (130, 165), "push", "板鼓梆子急促，3-3-2 大鼓", dagu="X..x..x.X..x..x.", bangu="xxXxxxXxxxXxxxXx", bangzi="x..x..x.x..x..x.", tanggu="....x.......x.xx", xiaoluo="..............x.")
_g("trailer_epic", "预告片史诗", "epic", "4/4", (70, 100), "straight", "重击+太鼓十六分", impact="X...............|................", odaiko="X.....X...X.....", taiko="XxxxXxxxXxxxXxxx", metalhit="........X.......", suscymbal="................|........x-------")
_g("action_hybrid", "动作混合打击", "epic", "4/4", (120, 150), "straight", "3-3-3-3-2-2 顽固型", taiko="X..X..X..X..X.X.", floor="xxxxxxxxxxxxxxxx", snare="........X.......", metalhit="............x...", odaiko="X...............")
_g("cinematic_pulse", "影视脉冲", "epic", "4/4", (60, 110), "straight", "低鼓心跳加细噪声", grancassa="x..x............", noise="x.x.x.x.x.x.x.x.", rim="........o.......")
_g("ambient_minimal", "氛围极简", "none", "4/4", (50, 90), "straight", "两小节只有几个点", kick="o...............|................", triangle="................|......o.........", shaker="........o.......|............o...")
_g("ambient_ritual", "仪式氛围", "none", "4/4", (45, 75), "straight", "低锣、木鱼、碰铃", tamtam="x---------------|----------------", muyu="x...x...x...x...", pengling="................|x...............")

# 古巴：clave 两侧都写全，方向必须由写谱的人选
_sides("son_clave", "颂乐克拉维", "latin", "4/4", (80, 220), "straight", "两小节五击（八分记谱）",
       rows=dict(clave="x..x..x.|..x.x...", maracas="xxxxxxxx", bongo_hi="XxxxXx.x", bongo_lo="......x."))
_sides("rumba_clave", "伦巴克拉维", "latin", "4/4", (90, 220), "straight", "三侧末击比颂乐晚一个八分；鼓壳行含全部克拉维击点，康加为归纳型", approx=True,
       rows=dict(clave="x..x...x|..x.x...", cascara="x.xx.x.x|x.x.xx.x", conga_lo="x.......", conga_hi="......xx|......x."))
_sides("guaguanco", "瓜宽科", "latin", "4/4", (180, 240), "straight", "伦巴的一种：伦巴克拉维、马坦萨斯式 guagua、低鼓 salidor、中鼓 tres dos；两只鼓的开音各派不同，此处为归纳型，高鼓 quinto 即兴不写", approx=True,
       rows=dict(clave="x..x...x|..x.x...", cascara="xx.xxx.x|x.x.xx.x", conga_mute="xx.xxx..", conga_lo="......X.", conga_hi="..x.....|......xx", maracas="x.x.x.x."))
_sides("salsa", "萨尔萨", "latin", "4/4", (160, 220), "straight", "主歌：廷巴鼓壳 cascara（二侧 x.x.xx.x 踩正拍起，三侧 x.xx.x.x）、克拉维、康加 tumbao、邦戈 martillo",
       rows=dict(clave="x..x..x.|..x.x...", cascara="X.xX.x.X|X.x.Xx.X", conga_mute="ox.xox..", conga_slap="..X.....", conga_hi="......XX", bongo_hi="XxxxXx.x", bongo_lo="......x."))
_sides("salsa_mambo", "萨尔萨副歌", "latin", "4/4", (170, 220), "push", "副歌换铃：邦戈手放下鼓、改敲手铃 campana（cowbell，低音口打正拍，二侧第 2 拍后不加密）；廷巴手同时敲曼波铃就另加一轨，用 campaneo",
       rows=dict(cowbell="X.xxX.xx|X.x.X.xx", clave="x..x..x.|..x.x...", timbale_lo="..x.....", conga_mute="ox.xox..", conga_slap="..X.....", conga_hi="......XX", kick="...x..x."))
_sides("campaneo", "曼波铃", "latin", "4/4", (160, 220), "push", "廷巴手在副歌里敲的铃：二侧 x.x.xxxx 踩正拍起，三侧 .xxxx.xx 让开第一拍；与邦戈手的 campana 一高一低交错",
       rows=dict(mambo_bell=".xxxx.xx|x.x.xxxx", clave="x..x..x.|..x.x..."))
_sides("mozambique", "莫桑比克节奏", "latin", "4/4", (180, 230), "straight", "纽约式铃型，配颂乐克拉维（惯用 2-3）；大鼓、康加为归纳型", approx=True,
       rows=dict(clave="x..x..x.|..x.x...", cowbell=".xx.xx.x|x.x.xx.x", kick="...x..x.", conga_hi="......xx"))
_g("danzon", "丹松", "latin", "2/4", (100, 130), "straight", "baqueteo：五击 cinquillo 一小节，平稳一小节；两小节末一击都是低鼓开音，其余闷击", clave="3-2", cycle=2, timbale_hi="X.xx.x..|x.x.x...", guiro_short="x.xxx.xx", timbale_lo="......X.|......X.", fills="", build="", half="")
_g("cinquillo", "五击型", "latin", "2/4", (80, 130), "straight", "x.xx.xx.", timbale_hi="X.xx.xx.", kick="x...x...", fills="", build="", half="")
_g("tresillo", "三击型", "latin", "4/4", (90, 220), "straight", "x..x..x.，三侧克拉维的前半；拉丁、新奥尔良、流行低音都用它", conga_lo="X..x..x.", maracas="xxxxxxxx", fills="", build="", half="")
_g("soca", "索卡", "caribbean", "4/4", (105, 165), "straight", "四踩、反拍开镲、军鼓在每半小节的第四与第七格；慢的 groovy 110–125，快的 power 155–165", approx=True, kick=FOUR, snare="...x..X....x..X.", openhat=OFF, fills="snare_pickup")
_g("soca_iron", "索卡铁圈", "none", "4/4", (105, 165), "straight", "索卡里另一个人敲的刹车盘或牛铃，叠在 soca 套鼓上，写成 role=\"perc\" 的另一轨", approx=True, cowbell="x.xxx.xxx.xxx.xx")
_g("bo_diddley", "Bo Diddley", "rock", "4/4", (95, 125), "straight", "3-2 颂乐克拉维缩进一小节，落在嗵鼓上；常带一点十六分摇摆", kick="X..x..X...x.X...", floor="X..x..X...x.X...", maracas=H16)
# 西非与古巴的十二八
_g("clave_68", "六八克拉维", "bell", "12/8", (135, 202), "straight", "三分脉搏的伦巴克拉维 x.x..x.x.x..，五击都在标准铃型里", clave="3-2", rows=dict(clave="x.x..x.x.x..", agogo_hi="x.x.xx.x.x.x", shaker="x..x..x..x.."))
_g("bembe", "本贝", "bell", "12/8", (150, 210), "straight", "七击标准铃 2212221 加三分脉搏的伦巴克拉维；葫芦守四个附点拍，康加为归纳型", approx=True, clave="3-2", rows=dict(clave="x.x..x.x.x..", agogo_hi="X.x.xx.x.x.x", cabasa="X..X..X..X..", conga_lo="......x..x..", conga_hi="..xx....xx.."))
_g("gahu", "埃维gahu", "african", "4/4", (105, 130), "straight", "铃型 x..x..x...x...x.，首击用低铃；沙铃与支鼓为归纳型", approx=True, agogo_lo="X...............", agogo_hi="...x..x...x...x.", cabasa="x.xxx.xxx.xxx.xx", dundun="X.......X.......")
_g("samba_reggae", "桑巴雷鬼", "brazil", "4/4", (80, 105), "straight", "巴伊亚街鼓：反复鼓与军鼓走 3+3+4+3+3，苏尔多分声部接力（此处并成两行，归纳型）", approx=True, surdo_mute="x.......x.......", surdo="....X.......X.x.", snare="XooXooXoooXooXoo", tamborim="X..X..X...X..X..")
_g("maracatu", "马拉卡图", "brazil", "4/4", (80, 110), "straight", "累西腓 gonguê 双音铃：低高错落，二侧在前；只收铃型，alfaia 大鼓各团不同，要另写", agogo_lo="x...x...x...x...", agogo_hi="..x...x..x.x..x.")
_g("ijexa", "伊热沙", "brazil", "4/4", (80, 110), "straight", "巴伊亚 afoxé 的双音铃，三侧在前；只收铃型", agogo_hi="xx......x.x.....", agogo_lo="...x.xx.....x.x.")
# 碎拍与金属
_g("amen", "Amen碎拍", "break", "4/4", (134, 175), "straight", "完整四小节：前两小节相同，第三小节军鼓推迟到 4&，第四小节底鼓移位、吊镲落 3&。原速约 136",
   kick="X.X.......XX....|X.X.......XX....|X.X.......X.....|..XX......X.....", snare="....X..o.o..X..o|....X..o.o..X..o|....X..o.o....X.|.o..X..o.o....X.",
   ride="x.x.x.x.x.x.x.x.|x.x.x.x.x.x.x.x.|x.x.x.x.x.x.x.x.|x.x.x.x.x...x.x.", crash="................|................|................|..........X.....")
_g("bomb_blast", "炸弹爆裂", "metal", "4/4", (150, 230), "straight", "军鼓与镲齐奏八分，双踩十六分连续（手的两倍）", kick="xxxxxxxxxxxxxxxx", snare="XxXxXxXx", ride="xxxxxxxx")
_g("gravity_blast", "重力爆裂", "metal", "4/4", (150, 230), "straight", "单手利用鼓圈支点来回打出十六分军鼓，底鼓与镲走八分", kick="xxxxxxxx", ride="xxxxxxxx", snare="xxxxxxxxxxxxxxxx")
_g("thrash_double", "双踩鞭挞", "metal", "4/4", (170, 220), "push", "八分底鼓不停，军鼓在每个反拍", kick="X.x.X.x.X.x.X.x.", snare="..X...X...X...X.", ride=H4)
_g("reverse_gallop", "反奔马金属", "metal", "4/4", (130, 180), "straight", "底鼓 两个十六分+八分", kick="XxX.XxX.XxX.XxX.", snare=BB, hat=H4)
_g("jazz_two_feel", "爵士两拍感", "jazz", "4/4", (90, 200), "swing_auto", "主题第一遍用：底鼓一、三，低音走二分；副歌再换四拍", ride="x.xxx.xx", pedalhat="..x...x.", kick="o.o.")
# 奇数拍
_g("odd_78_232", "七八2+3+2", "78c", "2+3+2/8", (110, 170), "straight", "长组在中间：底鼓点三个组头，军鼓落中组第三个八分与末组第二个八分", approx=True, kick="X...x.....x...", snare="........X...x.", hat="x.x.x.x.x.x.x.")
_g("rachenitsa_78", "保加利亚拉切尼察", "78", "2+2+3/8", (160, 240), "push", "2+2+3，长组在末（即八分 320–480）", darbuka_dum="X...X..", darbuka_tek="..x...x", darbuka_ka=".o.o.o.", tambourine="x.x.x..", fills="fill_78", build="build_78")
_g("rock_54", "五拍摇滚", "none", "5/4", (90, 160), "straight", "3+2：军鼓落第二、第五拍；要 2+3 就把底鼓第二击挪到第三拍", kick="X.....X...", snare="..X.....X.", hat="x.x.x.x.x.", approx=True, fills="", build="")
_g("rock_74", "七拍摇滚", "none", "4+3/4", (90, 160), "straight", "4+3：前四拍照常二四反拍，后三拍军鼓落第二拍", kick="X...x...X...x.", snare="..X...X...X...", hat="x.x.x.x.x.x.x.", approx=True)
_g("jazz_74", "七拍爵士", "none", "4+3/4", (130, 200), "swing_auto", "4+3：一小节 4/4 加一小节爵士圆舞曲", ride="x.Xxx.Xxx.Xxx.", pedalhat="..x...x...x...", kick="o.......o.....", approx=True)
_g("slip_jig", "爱尔兰滑步吉格", "none", "9/8", (165, 210), "straight", "三组三：X.x 的长短感（附点四分 110–140），宝兰鼓用低鼓近似", tanggu="XoxXoxXox", shaker="xxxxxxxxx", approx=True)
_g("psytrance", "迷幻psytrance", "dance", "4/4", (138, 148), "techno", "四踩之间由低音填满三个十六分（配 comp trance_bass），反拍开镲", kick=FOUR, openhat=OFF, clap=BB)
_g("baile_funk", "巴西放克", "caribbean", "4/4", (125, 135), "straight", "底鼓与拍手合成 3-3-4-3-3 的切分；流派内变化很多，此为归纳型", kick="X..x..X...x..x..", clap="......X.....X...", conga_hi="..xx..x.x.xx..x.", approx=True)
# 阿拉伯
_g("masmoudi", "马斯穆迪", "arab", "4/4", (80, 140), "straight", "大马斯穆迪 8/4：D D . T | D . T T，骨架是巴拉迪放慢一倍；ka 填空可变", cycle=2, darbuka_dum="X...X...........|X...............", darbuka_tek="............x...|........x...x...", darbuka_ka="........o.oo..oo|....o.oo......o.")
_g("fallahi", "法拉希", "arab24", "2/4", (120, 200), "straight", "马克苏姆快一倍：D T . T D . T .；也常打成 D k T k D . T .", darbuka_dum="X...X...", darbuka_tek=".x.x..x.", darbuka_ka="..o..o.o")
_g("khaleeji", "哈利吉", "arab24", "2/4", (90, 140), "straight", "海湾地区：D . . D . . T .", darbuka_dum="X..X....", darbuka_tek="......x.", darbuka_ka=".oo.oo.o")
_g("chiftetelli", "奇夫特泰利", "arab", "4/4", (60, 110), "straight", "两小节 8/4（八分格）：D . t T . t T . | D . D . T . . .，慢板即兴的底", cycle=2, darbuka_dum="X...............|X...X...........", darbuka_tek="....x.X...x.X...|........X.......", darbuka_ka="..oo....o..o..oo|..oo..oo..oo.oo.")
_g("sofyan", "索夫扬", "none", "4/4", (80, 140), "straight", "土耳其四拍 usul：düm . te ke", darbuka_dum="X.......", darbuka_tek="....x...", darbuka_ka="......x.")
_g("yuruk_semai", "约吕克塞迈", "68", "6/8", (90, 180), "straight", "土耳其六拍 usul：düm tek tek düm tek .", darbuka_dum="X..X..", darbuka_tek=".xx.x.")
_g("samai_darij", "萨马伊达里吉", "none", "3/4", (100, 170), "straight", "三拍：D T T", darbuka_dum="X.....", darbuka_tek="..x.x.", darbuka_ka=".....o")
_g("devr_i_hindi", "德夫里辛迪", "balkan78", "3+2+2/8", (90, 150), "straight", "土耳其七拍 usul：düm tek tek düm . tek .", darbuka_dum="X..X...", darbuka_tek=".xx..x.")
_g("wahda", "瓦赫达", "arab", "4/4", (70, 130), "straight", "只有一个重 dum：D . . T . . T .，像马尔福夫放慢一倍，伴唱用，ka 填空可变", darbuka_dum="X...............", darbuka_tek="......x.....x...", darbuka_ka="..oo....o.oo..o.")
# 印度
_g("deepchandi", "印度十四拍deepchandi", "none", "3+4+3+4/4", (80, 200), "straight", "Dha Dhin – | Dha Dha Tin – | Ta Tin – | Dha Dha Dhin –；第八拍 khali", tabla_na="X..xx..x..xx..", tabla_tin=".x...x..x...x.", baya_ge="Xx.xx.....xxx.")
_g("rupak", "印度七拍rupak", "none", "3+2+2/4", (60, 180), "straight", "Tin Tin Na | Dhin Na | Dhin Na；第一拍既是 sam 又是 khali，低音鼓不出声", tabla_tin="xx.x.x.", tabla_na="..x.x.x", baya_ge="...x.x.", fills="tihai_rupak")
_g("jhaptal", "印度十拍jhaptal", "none", "2+3+2+3/4", (60, 200), "straight", "Dhin Na | Dhin Dhin Na | Tin Na | Dhin Dhin Na；第六拍 khali", tabla_tin="X.xx.x.xx.", tabla_na=".x..x.x..x", baya_ge="X.xx...xx.", fills="tihai_jhaptal")
_g("ektal", "印度十二拍ektal", "none", "2/4", (40, 200), "straight", "六小节一圈：Dhin Dhin | DhaGe TiRaKiTa | Tu Na | Kat Ta | DhaGe TiRaKiTa | Dhin Na；第三、七拍 khali", cycle=6,
   tabla_tin="X...x...|........|x.......|........|........|x.......", tabla_na="........|x.......|....x...|....x...|x.......|....x...", tabla_te="........|....xx.x|........|........|....xx.x|........",
   baya_ke="........|......x.|........|x.......|......x.|........", baya_ge="X...x...|x.x.....|........|........|x.x.....|x.......", fills="tihai_24")
_g("adi_tala", "南印度adi tala", "none", "4/4", (60, 180), "straight", "八拍 4+2+2 的手势：第一、五、七拍拍掌，第二、三、四拍点指（轻），第六、八拍翻手不出声", cycle=2, clap="X...|X.X.", snap=".ooo|....")
# 弗拉门戈
_g("solea", "索莱亚", "spanish", "3/4", (60, 120), "straight", "十二拍 compás 从 1 数起，重音 3 6 8 10 12", cycle=4, clap="o.o.X.|o.o.X.|o.X.o.|X.o.X.")
_g("bulerias", "布莱里亚", "spanish", "3+3+2+2+2/8", (90, 130), "straight", "同样的十二拍，从 12 起数：12 3 6 8 10 → 3+3+2+2+2（即八分 180–260）", clap="XooXooXoXoXo", cajon="x..x..x.x.x.")
# 舞曲（旋律织体见 comp：minuet sarabande gavotte …）
_g("tarantella", "塔兰泰拉", "68", "6/8", (180, 260), "straight", "铃鼓八分不停，两个附点拍重（附点四分 120–173）", tambourine="XxxXxx", grancassa="x..x..")
_g("polonaise", "波兰舞", "waltz", "3/4", (84, 108), "straight", "八分+两个十六分+四个八分，第一拍重；句尾收在第二或第三拍", snare="X.xxx.x.x.x.", grancassa="X.....", fills="", build="")
# 京剧板式：ban 只敲在板上，眼由板鼓轻点
_g("manban", "慢板", "ban", "4/4", (36, 60), "straight", "一板三眼：板落第一拍，头眼、中眼、末眼在 2、3、4", ban="X...", bangu=".ooo")
_g("yuanban", "原板", "ban", "2/4", (66, 104), "straight", "一板一眼，其余板式都由它放慢、抽紧、打散而来", ban="X.", bangu=".o")
_g("erliu", "二六", "ban", "2/4", (96, 132), "straight", "一板一眼，比原板紧，字密腔少", ban="X.", bangu=".oo.")
_g("liushui", "流水", "ban", "1/4", (130, 180), "straight", "有板无眼：每小节一拍，拍拍是板", ban="X", bangu=".o")
_g("kuaiban", "快板", "ban", "1/4", (180, 260), "straight", "有板无眼，比流水更快，几乎一字一音", ban="X")
_g("yaoban", "摇板", "ban", "1/4", (160, 240), "straight", "紧打慢唱：伴奏拍拍有板、又快又匀，唱腔不对拍、自由伸缩（唱句用延长音或 .span 拉开）", ban="x", bangu="oo")
_g("sanban", "散板", "ban", "4/4", (40, 80), "straight", "无板无眼：没有固定拍子，只在句头垫一点鼓；快慢全写在 s.tempo 曲线与 s.hold 里", bangu="o...............")
_g("chong_tou", "冲头", "opera24", "2/4", (120, 168), "push", "仓才仓才，配人物上下场；网格近似，实际起头与收头另有鼓点", approx=True, daluo="X...", naobo="X.X.", xiaoluo="x.x.", bangu="xxxxxxxx")
# 爪哇锣圈：一小节 = 一个 gatra，重心在第四拍（组末），大锣是一圈的最后一击
_g("lancaran", "爪哇lancaran", "gamelan", "4/4", (100, 180), "straight", "十六拍一圈 TWTN TPTN TPTN TPTG（T=kethuk N=kenong P=kempul W=空）；重心在每小节第四拍", cycle=4,
   gong_ageng="....|....|....|...X", kenong="...x", kempul="....|.x..|.x..|.x..", kethuk="x.x.")
_g("ketawang", "爪哇ketawang", "gamelan", "4/4", (50, 120), "straight", "十六拍一圈 pTpW pTpN pTpP pTpG（p=kempyang T=kethuk）；重心在每小节第四拍", cycle=4,
   gong_ageng="....|....|....|...X", kenong="....|...x", kempul="....|....|...x|....", kethuk=".x..", kempyang="x.x.")
_g("ladrang", "爪哇ladrang", "gamelan", "4/4", (50, 120), "straight", "三十二拍一圈 pTpW pTpN pTpP pTpN pTpP pTpN pTpP pTpG；重心在每小节第四拍", cycle=8,
   gong_ageng="....|....|....|....|....|....|....|...X", kenong="....|...x", kempul="....|....|...x|....|...x|....|...x|....", kethuk=".x..", kempyang="x.x.")

_GROOVE_ALIAS = {}
_EXTRA_ALIAS = {"dembow": "reggaeton", "one_drop": "reggae_one_drop", "steppers": "reggae_steppers", "rockers": "reggae_rockers",
                "swing": "jazz_swing", "train_beat": "country_train", "drum_and_bass": "dnb", "bossa_nova": "bossa", "samai": "samai_thaqil", "aksak": "aksak_98", "karsilama": "aksak_98",
                "kalamatianos": "aksak_78", "teental": "tintal", "kaherba": "keherwa", "duyek": "maqsum", "düyek": "maqsum", "masmudi": "masmoudi", "masmudi_kabir": "masmoudi", "ayyub": "ayoub", "bell": "bell_128", "taiko": "taiko_matsuri", "急急風": "jijifeng",
                "雷鬼": "reggae_one_drop", "布鲁斯": "shuffle", "blues": "shuffle", "funk": "funk_basic", "rock": "rock_basic", "pop": "pop_basic", "metal": "metal_groove", "2step": "uk_garage",
                "ambient": "ambient_minimal", "epic": "trailer_epic", "reggae": "reggae_one_drop", "hiphop": "boom_bap", "长锤": "man_changchui", "武侠": "wuxia_epic", "一板三眼": "manban", "一板一眼": "yuanban"}
for _n, _x in GROOVES.items():
    for _a in (_n, _x.zh):
        if _GROOVE_ALIAS.setdefault(_a.lower(), _n) != _n: raise YueError(f"鼓型别名重复 {_a}")
for _a, _n in _EXTRA_ALIAS.items():
    if _n not in GROOVES or _a in _GROOVE_ALIAS: raise YueError(f"鼓型别名有问题 {_a}→{_n}")
    _GROOVE_ALIAS[_a] = _n
_TWO_SIDED = {"son_clave": "son_clave", "clave": "son_clave", "rumba_clave": "rumba_clave", "rumba": "guaguanco", "guaguanco": "guaguanco", "salsa": "salsa", "cascara": "salsa", "salsa_mambo": "salsa_mambo",
              "mambo": "salsa_mambo", "campaneo": "campaneo", "mambo_bell": "campaneo", "mozambique": "mozambique", "montuno": "montuno"}


def _side(k):
    if k in _TWO_SIDED:
        b = _TWO_SIDED[k]
        raise YueError(f"“{k}”要写明 clave 方向：{b}_32（三侧在前）或 {b}_23（二侧在前）；鼓、钢琴、低音要用同一个方向")


def get_groove(name, part="main"):
    """取鼓型。part：main、fill（fill1）、fill2、build、half，或过门/推进/半速库里同拍号的名字"""
    k = str(name).strip().lower()
    if k not in _GROOVE_ALIAS:
        _side(k); raise _unknown("鼓型库", name, _GROOVE_ALIAS)
    g = GROOVES[_GROOVE_ALIAS[k]]
    if part in (None, "", "main"): return g
    m = re.fullmatch(r"fill(\d*)", str(part)); i = int(m[1] or 1) - 1 if m else 0
    v = (g.fills[i] if 0 <= i < len(g.fills) else "") if m else {"build": g.build, "half": g.half}.get(part, part)
    x = next((r[v] for r in (FILLS, BUILDS, HALVES) if v and v in r), None)
    if x is None:
        legal = g.variants() + [n for r in (FILLS, BUILDS, HALVES) for n, y in r.items() if y.meter == g.meter]
        raise YueError(f"鼓型 {g.name} 没有 {part}；它有：{'、'.join(g.variants())}" + ("；同拍号的还有：" + "、".join(legal[len(g.variants()):][:12]) if len(legal) > len(g.variants()) else ""))
    if x.meter != g.meter: raise YueError(f"{v} 是 {x.meter.text} 的，鼓型 {g.name} 是 {g.meter.text} 的，不能混用；{g.name} 有：{'、'.join(g.variants())}")
    return g.new(dict(x), doc=x.zh, variant=v, cycle=1, status="自拟", ref="", note="")


# ───────────────────────── 织体 ─────────────────────────
# h0 = 和弦实际的低音（斜线和弦、转位时才落得对），h1 h3 h5 h7 = 几度音（h8 高八度根音，h3' 高八度三音，h5, 低八度五音）；v1 v2 v3 = 本轨排列里从低到高第几个声音；x = 整个排列
class Comp(P):
    """一条带说明的 P；变形（.oct .every * + …）之后仍带着拍号、律动、clave 等"""
    META = ("name", "zh", "meter", "roles", "styles", "doc", "feel", "bpm", "clave", "cycle", "voicing", "status", "ref", "note", "approx", "push")
    push = False                                          # 抢拍：换和弦前最后一个八分若不在换和弦处重新起音，就先弹新和弦（蒙图诺）
    zh = styles = doc = status = ref = note = ""; roles = (); bpm = clave = None; cycle = 1; approx = False

    def __init__(self, grid, **meta):
        super().__init__(grid); self.__dict__.update(meta)

    def _new(self, *a, **k):
        p = P._new(self, *a, **k); p.__class__ = Comp
        for m in self.META: setattr(p, m, getattr(self, m))
        return p

    def follow(self, song, evs, g0):
        """长音跨过换和弦：在换和弦处切开，后一段按新和弦重新取音（同一个和弦接着写不切）。evs = [(事件, 起点小节, 第几遍)]，g0 = 全曲第几小节起"""
        same = lambda a, b: a is b or a is not None and b is not None and a.root_pc == b.root_pc and a.bass() == b.bass() and tuple(a.intervals) == tuple(b.intervals)
        new = [c[0] for p, c in zip(song.ch, song.ch[1:]) if not same(p[2], c[2])]; out = []
        on = {round(song.beat_of(g0 + e.t + off), 3) for e, off, _ in evs if e.tok.kind != "tie"} if self.push else set()
        last = song.beat_of(g0 + max((off for _, off, _ in evs), default=0) + self.bars); again = self.push and any(e.t == 0 and off == 0 for e, off, _ in evs)      # 下一遍从头起音，就不用抢
        for e, off, it in evs:
            a = song.beat_of(g0 + e.t + off); b = song.beat_of(g0 + e.t + off + e.d)
            if self.push and e.tok.kind in "xhv" and not e.tok.nxt:
                x = next((x for x in new if a + 1e-6 < x <= a + .5 + 1e-6), None)
                if x is not None and round(x, 3) not in on and not (again and x >= last - 1e-6): e = replace(e, tok=replace(e.tok, nxt=True))
            cut = [x for x in new if a + 1e-6 < x < b - 1e-6] if e.tok.kind in "xhv" else []
            if e.tok.nxt: cut = cut[1:]                       # 抢拍音奏的本来就是下一个和弦
            t = e.t
            for x in cut:
                k = song._bar(x); u = k - g0 + Fraction(x - song.barb[k]).limit_denominator(192) / Fraction(song.met[k].bar).limit_denominator(64) - off
                out.append((replace(e, t=t, d=u - t), off, it)); e = replace(e, tok=replace(e.tok, nxt=False), d=e.t + e.d - u, t=u); t = u
            out.append((e, off, it))
        return out

    def shift(self, x):
        """错后；两小节的 clave 型错后一小节 = 换边"""
        p = P.shift(self, x)
        if self.clave: p.clave = self.clave[::-1] if x == 1 and self.bars == 2 else None
        return p


ROLES = ("bass", "comp", "arp", "pad")
COMPS = {}


def _c(name, zh, meter, roles, styles, grid, doc, feel="straight", bpm=None, clave=None, voicing=None, approx=False):
    if name in COMPS: raise YueError(f"织体重名 {name}")
    c = Comp(grid, name=name, zh=zh, meter=Meter.parse(meter), roles=tuple(roles.split()), styles=styles, doc=doc, feel=feel, bpm=bpm, clave=clave, voicing=voicing, approx=approx)
    c.cycle = 2 if clave else 1; COMPS[name] = c


# 长音与柱式
_c("pad_long", "长音铺底", "4/4", "pad", "通用", "x", "一小节一个和弦")
_c("pad_2bar", "两小节长音", "4/4", "pad", "氛围 影视", "x | -", "和弦跨两小节，只在第一小节按下")
_c("pad_swell", "弱起铺底", "4/4", "pad", "影视 氛围", ". x@3", "第二拍才进，让出重拍")
_c("block_half", "二分柱式", "4/4", "comp pad", "圣咏 慢歌", "x x", "每小节两下")
_c("block_quarter", "四分柱式", "4/4", "comp", "流行钢琴", "x x x x", "四拍齐奏")
_c("pulse_8", "八分脉冲", "4/4", "comp", "流行 摇滚 极简", "x x x x x x x x", "均匀八分和弦")
_c("pulse_16", "十六分脉冲", "4/4", "comp arp", "电子 影视", "[x x x x] [x x x x] [x x x x] [x x x x]", "均匀十六分和弦")
_c("push_pop", "流行抢拍", "4/4", "comp", "流行 摇滚", "x - - x - - x -", "3-3-2 和弦")
_c("anticipation", "提前换和弦", "4/4", "comp", "流行 拉丁", "x - - - x - . >x", "最后一个八分抢进下一和弦")
_c("whole_bass", "全音符根音", "4/4", "bass", "慢歌 氛围", "h0", "一小节一个根音")
_c("half_bass", "二分根音", "4/4", "bass", "慢歌", "h0 h0", "两下根音")
# 分解和弦
_c("alberti", "阿尔贝蒂低音", "4/4", "arp comp", "古典 钢琴", "v1 v3 v2 v3 v1 v3 v2 v3", "低-高-中-高，密集排列")
_c("alberti_16", "十六分阿尔贝蒂", "4/4", "arp comp", "古典", "[v1 v3 v2 v3] [v1 v3 v2 v3] [v1 v3 v2 v3] [v1 v3 v2 v3]", "慢板、中板用十六分")
_c("alberti_wide", "开放阿尔贝蒂", "4/4", "arp", "浪漫派 流行", "h0 h5 h3' h5 h0 h5 h3' h5", "三音移高八度，更透")
_c("alberti_34", "三拍阿尔贝蒂", "3/4", "arp comp", "古典", "v1 v3 v2 v3 v2 v3", "三拍变体")
_c("arp_up", "上行琶音", "4/4", "arp", "通用 电子", "[v1 v2 v3 v4] [v1 v2 v3 v4] [v1 v2 v3 v4] [v1 v2 v3 v4]", "四音一组上行")
_c("arp_down", "下行琶音", "4/4", "arp", "电子", "[v4 v3 v2 v1] [v4 v3 v2 v1] [v4 v3 v2 v1] [v4 v3 v2 v1]", "四音一组下行")
_c("arp_updown", "上下行琶音", "4/4", "arp", "电子 影视", "[v1 v2 v3 v4] [v5 v4 v3 v2] [v1 v2 v3 v4] [v5 v4 v3 v2]", "顶点不重复")
_c("arp_8_up", "八分上行分解", "4/4", "arp comp", "民谣 流行", "v1 v2 v3 v4 v5 v4 v3 v2", "一小节一个来回")
_c("arp_trance", "迷幻琶音", "4/4", "arp", "trance synthwave", "[v1 v3 v4 v2] [v3 v5 v4 v3] [v1 v3 v4 v2] [v3 v5 v4 v6]", "跳进式十六分")
_c("arp_332", "三三二琶音", "4/4", "arp", "电子 流行", "v1 v2 v3 v1 v2 v3 v1 v2", "三音循环压在八分格上")
_c("arp_poly3", "三对四错位琶音", "4/4", "arp", "极简 前卫", "v1 v2 v3 v1 v2 v3 v1 v2 v3 v1 v2 v3 v1 v2 v3 v1", "三音循环跑十六分，每小节从头再来")
_c("arp_triplet", "三连音琶音", "4/4", "arp comp", "浪漫派 慢歌", "[v1 v2 v3] [v1 v2 v3] [v1 v2 v3] [v1 v2 v3]", "《月光》式三连音")
_c("broken_10th", "十度分解", "4/4", "arp comp", "流行钢琴 新世纪", "h0 h5 h3' - h5 - h3' h5", "根-五-高三，留长音")
_c("ballad_piano", "抒情钢琴", "4/4", "comp arp", "流行慢歌", "(h0, h0) h5 h3' h5 x h5 h3' h5", "低音八度起、第三拍和弦")
_c("arp_68", "六八分解", "6/8", "arp comp", "慢歌 民谣", "h0 h5 h8 h3' h8 h5", "一来一回")
_c("arp_128", "十二八分解", "12/8", "arp comp", "慢歌 浪漫派", "h0 h5 h8 h3' h8 h5 h0 h5 h8 h3' h8 h5", "两个来回")
_c("nocturne_128", "夜曲左手", "12/8", "arp comp", "浪漫派", "h0, h5 h3' h8 h3' h5 h0, h5 h3' h8 h3' h5", "低音落深再展开，要踏板")
_c("waltz_oompah", "圆舞曲伴奏", "3/4", "comp", "古典 圆舞曲", "h0, x x", "蹦擦擦")
_c("waltz_two_bar", "两小节圆舞曲", "3/4", "comp", "圆舞曲", "h0, x x | h5, x x", "第二小节低音换五音")
_c("waltz_arp", "三拍分解", "3/4", "arp comp", "流行 民谣", "v1 v2 v3 v4 v3 v2", "八分来回")
_c("guzheng_roll", "古筝琶音", "4/4", "arp", "国风", "[v1 v3 v4 v5] [v6 v7 v8 v9] v10 -", "根五八十度起、上行三个八度，到顶留余音。轨道写 at=\"D2\"：十二个调的三和弦、七和弦都落在古筝 D2–D6 之内，at 再高就会越过最高弦；只有两个音的五度和弦（I5）装不下，改用演奏法 {hua} 或手写", voicing="root")
_c("guzheng_wave", "古筝流水", "4/4", "arp", "国风 武侠", "[v1 v3 v4 v5] [v6 v7 v8 v7] [v6 v5 v4 v3] [v1 v3 v4 v3] [v1 v3 v4 v5] [v6 v7 v8 v9] [v8 v7 v6 v5] [v4 v3 v1 v3]", "三十二分上下行，跨三个八度。轨道写 at=\"D2\"，和弦至少三个音（见 guzheng_roll）", voicing="root")
_c("pipa_lun", "琵琶密轮", "4/4", "comp arp", "国风 武侠", "h1 [h8 h8 h8 h8] [h8 h8 h8 h8] [h8 h8 h8 h8] h1 [h3' h3' h3' h3'] [h3' h3' h3' h3'] [h8 h8 h8 h8]", "低音加密集同音，近似轮指；真轮指用演奏法 {lunzhi}", approx=True)
_c("water_ripple", "水波纹", "4/4", "arp", "印象派 氛围", "[v1 v3 v5 v4] [v6 v5 v3 v5] [v1 v3 v5 v4] [v6 v5 v3 v2]", "不规则高低起伏的十六分")
_c("harp_gliss", "竖琴扫弦", "4/4", "arp", "影视 印象派", "[v1 v2 v3 v4 v5 v6 v7 v8] v9@3", "一拍扫上去后停住")
_c("fingerpick_travis", "特拉维斯指弹", "4/4", "arp comp", "民谣 乡村", "(h0 h3') . h5 h8 h0 h3' h5 h8", "拇指在四个正拍交替根、五，手指补在反拍；首拍捏弦")
_c("folk_pick", "民谣分解", "4/4", "arp comp", "民谣", "h0 h5 h8 h3' h0 h5 h8 h3'", "低音起，向上拨三根弦")
# 键盘、吉他
_c("stride", "大跨步", "4/4", "comp", "ragtime 爵士", "h0, x h5, x", "一三拍低音根五，二四拍和弦")
_c("ragtime", "拉格泰姆", "4/4", "comp", "ragtime", "h0, - x - h5, - x x", "低音和弦交替，末尾加一下；八分平直，不摇摆")
_c("oompah", "进行曲伴奏", "2/4", "comp", "波尔卡 进行曲", "h0 x h5, x", "蹦擦")
_c("boogie", "布吉低音", "4/4", "bass", "boogie-woogie 布鲁斯", "h0 h3 h5 bbbh8 bbh8 bbbh8 h5 h3", "根三五六降七六五三（六音、降七都从根音量），用在大三或属七和弦上", "shuffle", (110, 200))
_c("blues_shuffle", "布鲁斯五六度", "4/4", "comp", "布鲁斯 摇滚", "(h1 h5) (h1 h5) (h1 bbbh8) (h1 bbbh8) (h1 h5) (h1 h5) (h1 bbbh8) (h1 bbbh8)", "根加五度、六度交替；每个和弦都从根音弹起，与排列无关", "shuffle", (80, 160))
_c("charleston", "查尔斯顿", "4/4", "comp", "爵士", "x - - x . . . .", "第一拍（附点四分长）与二拍后半", "swing_auto")
_c("comp_red_garland", "反拍爵士伴奏", "4/4", "comp", "爵士", ". . . x . . . x", "二拍后半与四拍后半", "swing_auto")
_c("comp_freddie", "四拍切奏", "4/4", "comp", "大乐队 摇摆吉他", "[x .] [x .] [x .] [x .]", "短促四分，2、4 略重", "swing_auto")
_c("funk_stab", "放克切分", "4/4", "comp", "放克", "x . . x . . x . . . x . . x . .", "十六分切分短和弦", "funk16")
_c("funk_chank", "放克扫弦", "4/4", "comp", "放克 迪斯科", ". . x x . x . . . . x x . x x .", "避开第一拍", "funk16")
_c("disco_guitar", "迪斯科吉他", "4/4", "comp", "迪斯科 放克", "x . x x . x x . x . x x . x x .", "十六分不停手")
_c("house_stab", "浩室和弦", "4/4", "comp", "house", ". . . x . . x . . . x . . x . .", "切分短和弦")
_c("house_organ", "浩室管风琴", "4/4", "comp", "house garage", "x . . x . . x . . x . . x . . .", "三格一跳")
_c("offbeat_8", "反拍八分", "4/4", "comp", "trance 斯卡 迪斯科", ". x . x . x . x", "全在后半拍")
_c("reggae_skank", "雷鬼切音", "4/4", "comp", "雷鬼", ". . x . . . x .", "二四拍短促（鼓的 drop 在第三拍）", "reggae", (130, 170))
_c("reggae_bubble", "雷鬼管风琴泡泡", "4/4", "comp", "雷鬼", ". h1 x h1 . h1 x h1", "左手垫在切音两边的反拍", "reggae", (130, 170))
_c("ska_upstroke", "斯卡上扫", "4/4", "comp", "斯卡", ". x . x . x . x", "每个后半拍", bpm=(120, 170))
_c("bossa_guitar", "巴萨吉他", "4/4", "comp", "bossa", "(h0, x) . . x h5, . x . | h0, . x . h5, x . .", "拇指一三拍走根五，手指走巴萨切分。吉他上写 at=\"E3\"、voicing=\"shell\"，左手按得出来", "bossa", (110, 150), voicing="shell")
_c("samba_guitar", "桑巴吉他", "4/4", "comp", "samba", "(h0, x) . x . h5, x . x h0, . x . (h5, x) . x .", "十六分切分（一小节 = 两个 2/4）。吉他上写 at=\"E3\"、voicing=\"shell\"", "samba", (90, 125), voicing="shell", approx=True)
_c("montuno_23", "蒙图诺2-3", "4/4", "comp", "salsa", "x . x x . x . x | . x . x . x . x", "二侧（正拍侧）在前的钢琴顽固型", bpm=(150, 220), clave="2-3")
_c("montuno_32", "蒙图诺3-2", "4/4", "comp", "salsa", ". x . x . x . x | x . x x . x . x", "三侧（反拍侧）在前", bpm=(150, 220), clave="3-2")
_c("montuno_arp_23", "分解蒙图诺2-3", "4/4", "comp arp", "salsa timba", "(v1 v4) . v2 (v3 v5) . v2 . (v1 v4) | . v2 . (v3 v5) . v2 . (v1 v4)", "八度夹内声部；二侧在前", bpm=(150, 220), clave="2-3")
_c("montuno_arp_32", "分解蒙图诺3-2", "4/4", "comp arp", "salsa timba", ". v2 . (v3 v5) . v2 . (v1 v4) | (v1 v4) . v2 (v3 v5) . v2 . (v1 v4)", "八度夹内声部；三侧在前", bpm=(150, 220), clave="3-2")
for _k in ("montuno_23", "montuno_32", "montuno_arp_23", "montuno_arp_32"): COMPS[_k].push = True; COMPS[_k].doc += "。换和弦前的最后一个八分自动抢下一个和弦"
_c("cumbia_comp", "昆比亚反拍", "4/4", "comp", "昆比亚", ". x . x . x . x", "手风琴反拍")
_c("tango_marcato", "探戈四拍", "4/4", "comp", "探戈", "(h0, x) x (h5, x) x", "重一三的四拍", "tango", (110, 132))
_c("tango_sincopa", "探戈切分", "4/4", "comp", "探戈", "x x@2 x x - x -", "短-长-短切分，再接两个四分", "tango", (110, 132))
_c("tango_332", "探戈三三二", "4/4", "comp", "探戈 皮亚佐拉", "x - - x - - x -", "3+3+2 重音", "tango", (110, 140))
_c("milonga", "米隆加", "2/4", "bass comp", "探戈 米隆加", "h0 - - h5 h0' - h5 -", "哈巴涅拉节奏加快，附点八分-十六分-八分-八分", bpm=(80, 112))
_c("habanera_comp", "哈巴涅拉低音", "2/4", "bass comp", "哈巴涅拉 探戈", "h0 - - h5 h0' - h5 -", "附点八分-十六分-八分-八分", bpm=(52, 76))
_c("gospel_push", "福音推进", "4/4", "comp", "福音 灵魂", "(h0, x) . . x . . x . x . . x . x >x -", "末尾抢进下一和弦", "swing=1.3,grid=16")
_c("neo_soul_comp", "新灵魂伴奏", "4/4", "comp", "neo soul lofi", "x - - - - - . x - - . . x - . .", "懒散长短交替", "dilla")
_c("lofi_keys", "低保真键盘", "4/4", "comp", "lofi", "x - - - - - - . . . x - - - . .", "两下，第二下晚", "dilla")
_c("trap_keys", "陷阱钢琴动机", "4/4", "arp", "trap drill", "h1 . . h5 . . h8 . . h5 . . h3 . . .", "三格一跳的单音")
_c("reggaeton_pluck", "雷击顿拨弦", "4/4", "comp arp", "reggaeton 流行", "x . . x . . x . x . . x . . x .", "3-3-2 短和弦")
_c("amapiano_keys", "阿玛皮亚诺键盘", "4/4", "comp", "amapiano house", ". . . x - - . x - - . . x - . .", "爵士和弦切分", "swing=1.3,grid=16")
_c("power_8", "八分强力和弦", "4/4", "comp", "摇滚 朋克", "(h1 h5) (h1 h5) (h1 h5) (h1 h5) (h1 h5) (h1 h5) (h1 h5) (h1 h5)", "根加纯五下拨；减、增和弦上五音跟着变")
_c("gallop", "奔马", "4/4", "comp bass", "金属 西部", "h0 [h0 h0] h0 [h0 h0] h0 [h0 h0] h0 [h0 h0]", "八分加两个十六分")
_c("gallop_chord", "奔马和弦", "4/4", "comp", "金属 史诗", "(h1 h5) [(h1 h5) (h1 h5)] (h1 h5) [(h1 h5) (h1 h5)] (h1 h5) [(h1 h5) (h1 h5)] (h1 h5) [(h1 h5) (h1 h5)]", "根五奔马")
_c("tremolo", "震音", "4/4", "comp pad", "弦乐 影视 武侠", "[x x x x] [x x x x] [x x x x] [x x x x] [x x x x] [x x x x] [x x x x] [x x x x]", "三十二分同和弦（量过的震音；不量的用演奏法）；给弦乐，钢琴弹不了这么快的同音，改用 tremolo_alt")
_c("tremolo_alt", "交替震音", "4/4", "comp arp", "钢琴 浪漫派", "[h1 (h3 h5)] [h1 (h3 h5)] [h1 (h3 h5)] [h1 (h3 h5)] [h1 (h3 h5)] [h1 (h3 h5)] [h1 (h3 h5)] [h1 (h3 h5)]", "根音与上方音十六分交替")
_c("ostinato_332", "三三二顽固型", "4/4", "arp comp", "影视 动作", "h0! h0 h5 h0! h0 h5 h0! h5", "3-3-2 重音")
_c("ostinato_string", "弦乐顽固型", "4/4", "arp", "影视 史诗", "[h0 h0 h5 h0] [h8 h0 h5 h0] [h0 h0 h5 h0] [h3' h8 h5 h3]", "十六分弦乐推进")
_c("ostinato_78", "七八顽固型", "2+2+3/8", "arp comp", "前卫 影视", "h0 h5 h8 h5 h0 h5 h8", "2+2+3")
_c("vamp_54", "五拍伴奏", "5/4", "comp", "爵士 前卫", "h0, x x h5, x", "3+2：蹦擦擦加蹦擦")
_c("arp_98", "九八分解", "9/8", "arp comp", "民谣 抒情", "h0 h5 h8 h3' h8 h5 h0 h5 h8", "三组三，上行再回")
_c("heartbeat", "心跳", "4/4", "bass", "影视 悬疑", "h0 [. h0] . .", "咚-咚，后面留空")
_c("stabs_epic", "史诗重击", "4/4", "comp", "预告片", "x . . x . . x . . . . . x . x .", "铜管切分重击")
_c("hocket_offbeat", "一问一答", "4/4", "comp arp", "极简 放克", "h1 . h5 . h3 . h8 .", "给另一声部留出空格")
# 低音（h0 = at 处或其上方最近的低音；导音 >bh0 可能比 at 低半音，at 留一点余地）
_c("root_fifth", "根五低音", "4/4", "bass", "乡村 民谣 波尔卡", "h0 h5", "一拍根音三拍五音；要低五音写 h5,")
_c("root_fifth_bossa", "巴萨低音", "4/4", "bass", "bossa samba", "h0 - - h5 h5 - - >h0", "附点四分-八分，末尾抢下一根音", "bossa", (110, 150))
_c("rock_8_bass", "八分根音", "4/4", "bass", "摇滚 朋克 流行", "h0 h0 h0 h0 h0 h0 h0 h0", "贴底鼓")
_c("rock_8_walkup", "八分根音带经过", "4/4", "bass", "摇滚 流行", "h0 h0 h0 h0 h0 h0 h5 >bh0", "末两个八分走向下一根音")
_c("synth_16_bass", "十六分合成低音", "4/4", "bass", "synthwave techno", "[h0 h0 h0 h0] [h0 h0 h0 h0] [h0 h0 h0 h0] [h0 h0 h0 h0]", "均匀十六分")
_c("trance_bass", "迷幻滚动低音", "4/4", "bass", "trance", "[. h0 h0 h0] [. h0 h0 h0] [. h0 h0 h0] [. h0 h0 h0]", "让开底鼓的十六分")
_c("disco_octave", "迪斯科八度", "4/4", "bass", "disco house", "h0 h0' h0 h0' h0 h0' h0 h0'", "八分根音八度跳")
_c("disco_octave_16", "十六分八度低音", "4/4", "bass", "disco 电子", "h0 . h0' h0 . h0 h0' . h0 . h0' h0 . h0 h0' .", "切分八度")
_c("funk_bass", "放克低音", "4/4", "bass", "放克", "h0! . . h0 . . h0' . . h5 . h0 . . >bh0 .", "重第一拍，八度点缀", "funk16")
_c("motown_bass", "摩城低音", "4/4", "bass", "摩城 灵魂", "h0 . . h0 h3 . h5 . bbbh8 . h5 . h3 . >bh0 .", "切分走句；六音取大六度，用在大三或属七和弦上")
_c("walking", "行走低音", "4/4", "bass", "爵士", "h0 h3 h5 >bh0", "根三五，第四拍从下方半音导入；一小节换两次和弦时用 walking_2ch，否则后一个和弦的根音不出现", "swing_auto")
_c("walking_2bar", "两小节行走低音", "4/4", "bass", "爵士", "h0 h3 h5 bbbh8 | h0' h5 h3 >#h0", "同一和弦占两小节时用：上行再下行，末拍从上方半音导入；六音取大六度", "swing_auto")
_c("walking_2ch", "一小节两和弦行走", "4/4", "bass", "爵士", "h0 >bh0 h0 >bh0", "两拍一换和弦：每个低音都落正位，中间用半音导入", "swing_auto")
_c("walking_two_feel", "两拍行走", "4/4", "bass", "爵士", "h0 - h5 >bh0", "主题第一遍的两拍感", "swing_auto")
_c("tumbao_bass", "通巴奥低音", "4/4", "bass", "salsa 拉丁爵士", ". . . h5 - - >h0 - | - - - h5 - - >h0 -", "二拍后半五音，四拍抢下一根音并连过小节线；第一拍留空", bpm=(150, 220))
_c("reggae_bass", "雷鬼低音", "4/4", "bass", "雷鬼 dub", ". . h0 h0 . h3 h5 - | h0 - . h5 . h3 h0 -", "第一拍留空的旋律低音", "reggae", (130, 170))
_c("dembow_bass", "雷击顿低音", "4/4", "bass", "reggaeton", "h0 - - h0 - - h0 - h0 - - h0 - - h5 -", "3-3-2 贴军鼓")
_c("sub_808", "808长低音", "4/4", "bass", "trap drill", "h0 - - - - - h0 - - - h0 - - - - .", "随底鼓的长音")
_c("dnb_reese", "滚动低音", "4/4", "bass", "dnb", "h0 - - - - - - . . . h0 - - h5 - .", "长音加切分")
_c("offbeat_bass", "反拍低音", "4/4", "bass", "trance house 迪斯科", ". h0 . h0 . h0 . h0", "让开四踩底鼓，全在后半拍")
_c("organ_bass_332", "风琴低音", "4/4", "bass", "house garage", "h0 . . h0 . . h0 . . h0 . . h0 . . .", "三格一跳的短低音")
_c("tango_332_bass", "探戈三三二低音", "4/4", "bass", "探戈 皮亚佐拉", "h0 - - h5 - - h0 -", "3+3+2 重音", "tango", (110, 140))
_c("house_bass", "浩室低音", "4/4", "bass", "house", ". . h0 . . . h0 h0 . . h0 . . h5 . h0'", "反拍为主", "house")
_c("amapiano_log", "圆木鼓低音", "4/4", "bass", "amapiano", ". . . h0 . . h0 - . . . h5 . . h0 h0", "切分低音", "swing=1.3,grid=16")
_c("bass_68", "六八低音", "6/8", "bass", "慢歌", "h0 - - - - h5", "根音长、五音弱起")
_c("bass_128", "十二八低音", "12/8", "bass", "布鲁斯 慢歌", "h0 - h0 h3 - h3 h5 - h5 bbbh8 - h5", "慢布鲁斯三连走句，用在大三或属七和弦上")
_c("bass_34", "三拍低音", "3/4", "bass", "圆舞曲", "h0 - h5", "一拍根三拍五")
_c("pedal_8", "持续音低音", "4/4", "bass", "影视 前卫", "h0 h0 h0' h0 h0 h0' h0 h0", "同音八分，八度重音错位")
_c("drone", "持续低音", "4/4", "bass pad", "氛围 民族", "(h0 h5') | -", "低音加高一个八度的五音，两小节；贴着低音叠五度会糊")
# 古典舞曲骨架：低音与和弦的节奏特征；弱起用 play(pickup=…) 写
_c("minuet", "小步舞曲", "3/4", "comp", "古典 巴洛克 舞曲", "h0, x x | h0, - h5,", "中速三拍，第一拍稳，两小节一句；从第一拍起", bpm=(96, 132))
_c("sarabande", "萨拉班德", "3/4", "comp", "巴洛克 舞曲", "x x! - | x x! -", "慢三拍，第二拍重而长，无弱起", bpm=(48, 76))
_c("gavotte", "加沃特", "2/2", "comp", "巴洛克 舞曲", "x - x x", "二分为一拍；乐句从小节正中起（pickup=\". . x x\" 一类的半小节弱起），两个四分接到下一小节正拍", bpm=(112, 160))
_c("bourree", "布列舞曲", "2/2", "comp", "巴洛克 舞曲", "h0 x h5 x", "二分为一拍，快；乐句以一个四分弱起，不像加沃特从半小节起", bpm=(150, 200))
_c("gigue", "吉格舞曲", "6/8", "comp arp", "巴洛克 舞曲", "h0 - h5 h3' - h5", "快速复拍子，长短长短（附点四分 80–130）", bpm=(120, 195))
_c("siciliana", "西西里舞曲", "6/8", "comp arp", "巴洛克 田园 舞曲", "h0 - - h5 h3' - h0 - - h5 h3' -", "慢六八，附点八分-十六分-八分，田园气（附点四分 30–48）", bpm=(45, 72))
_c("polonaise_comp", "波兰舞伴奏", "3/4", "comp", "浪漫派 舞曲", "h0, [x x] x x x x", "八分+两个十六分+四个八分；句尾和弦落第二或第三拍", bpm=(84, 108))
_c("mazurka", "玛祖卡", "3/4", "comp", "浪漫派 舞曲", "h0, x! x | h0, x x!", "低音一拍，重音游走在第二、第三拍，不在第一拍", bpm=(120, 180))
_c("tarantella_comp", "塔兰泰拉伴奏", "6/8", "comp", "浪漫派 舞曲", "h0 x x h5 x x", "急速六八，八分不停（附点四分 120–173）", bpm=(180, 260))
_c("landler", "兰德勒", "3/4", "comp", "古典 舞曲", "h0, x x", "比圆舞曲慢，三拍都踏实", bpm=(84, 126))

sources.attach(GROOVES, COMPS)
_COMP_ALIAS = {}
for _n, _x in COMPS.items():
    for _a in (_n, _x.zh):
        if _COMP_ALIAS.setdefault(_a.lower(), _n) != _n: raise YueError(f"织体别名重复 {_a}")
for _a, _n in {"walking_bass": "walking", "octave_bass": "disco_octave", "tumbao": "tumbao_bass", "skank": "reggae_skank", "bubble": "reggae_bubble", "bossa": "bossa_guitar", "arpeggio_up": "arp_up",
               "arpeggio_down": "arp_down", "arpeggio_updown": "arp_updown", "pad": "pad_long", "pulse": "pulse_8", "travis": "fingerpick_travis", "guzheng": "guzheng_roll", "oom_pah": "oompah",
               "ripple": "water_ripple", "waltz": "waltz_oompah", "ostinato": "ostinato_string", "menuet": "minuet", "polonaise": "polonaise_comp", "tarantella": "tarantella_comp", "jig": "gigue"}.items():
    if _n not in COMPS or _a in _COMP_ALIAS: raise YueError(f"织体别名有问题 {_a}→{_n}")
    _COMP_ALIAS[_a] = _n


def get_comp(name):
    k = str(name).strip().lower()
    if k == "montuno_arp": raise YueError("“montuno_arp”要写明 clave 方向：montuno_arp_32 或 montuno_arp_23")
    if k not in _COMP_ALIAS:
        _side(k); raise _unknown("织体库", name, _COMP_ALIAS)
    return COMPS[_COMP_ALIAS[k]]


def blurb(x):
    """一行说明：核实没有、拍号、速度、律动、方向、近似"""
    b = [x.zh + (f"〔{x.status}〕" if x.status else ""), x.meter.text]
    if x.bpm: b.append(f"{x.bpm[0]}–{x.bpm[1]}")
    if x.feel and x.feel != "straight": b.append(x.feel)
    if x.clave: b.append("clave " + x.clave)
    if x.cycle > 1: b.append(f"{x.cycle} 小节一圈")
    if x.approx: b.append("≈近似")
    return ' '.join(b) + '　' + x.doc


# ───────────────────────── 自检 ─────────────────────────
def _keys(tab, name): e = sources._entry(tab, name)[1]; return e[1] if e else ()


def show(name):
    k = str(name).lower(); o = []
    if k in _GROOVE_ALIAS:
        for v in (g := get_groove(k)).variants():
            x = get_groove(k, v); w = max(map(len, x)); o += [f"[{g.name} {v}] {blurb(x)}"] + [f"  {d:<{w}} {r}" for d, r in x.items()] + (["  依据 " + sources.stamp(g.status, _keys(sources.GROOVE, g.name), g.note)] if v == "main" and g.status else [])
    if k in _COMP_ALIAS: c = get_comp(k); o += [f"[{c.name}] {'/'.join(c.roles)} {blurb(c)}", "  " + c.src, "  依据 " + sources.stamp(c.status, _keys(sources.COMP, c.name), c.note)]
    if not o: _side(k); raise _unknown("鼓型/织体", name, [*_GROOVE_ALIAS, *_COMP_ALIAS])
    return "\n".join(o)


HANDS = {"snare", "snare2", "rim", "hat", "openhat", "ride", "ridebell", "ride2", "crash", "crash2", "splash", "china", "tom1", "tom2", "tom3", "floor", "cowbell", "mambo_bell", "cha_bell", "brush_tap", "brush_sweep"}
ONE_DRUMMER = {"rock", "pop", "metal", "funk", "reggae", "jazz", "brush", "shuffle", "waltz", "jazzwaltz", "68", "128", "78", "78c"}


def _test():
    from collections import defaultdict
    bad, n = [], 0

    def ck(c, m):
        nonlocal n
        n += 1
        if not c: bad.append(m)

    def err(f, *must):
        try: f(); ck(False, f"本该报错却通过：{must}")
        except YueError as e: ck(all(m in str(e) for m in must), f"报错信息缺 {must}：{e}")
    from .perform import get_feel
    from .perc import PERC
    from .synth import PRESETS
    from .grid import euclid
    for k, d in DRUMS.items():
        ck(0 <= d.gm <= 127, f"{k} 键号"); ck(not d.sub or d.sub in PRESETS, f"{k} 的替身 {d.sub} 不存在"); ck(d.synth in PERC or d.synth in PRESETS, f"{k} 没有合成音色 {d.synth}")
    for reg, kind in ((GROOVES, "鼓型"), (FILLS, "过门"), (BUILDS, "推进"), (HALVES, "半速")):
        for k, g in reg.items():
            for d, r in g.items():
                ck(d in DRUMS, f"{kind} {k}：{d} 不是规范名")
                try: p = P(r)
                except YueError as e: ck(False, f"{kind} {k} {d}：{e}"); continue
                ck(all(g.meter.cells(c) for c in p.counts), f"{kind} {k} {d}：{p.counts} 格放不进 {g.meter.text}"); ck(g.bars % p.bars == 0, f"{kind} {k} {d} {p.bars} 小节不能整除 {g.bars}")
                ck(p.query(0), f"{kind} {k} {d} 整行是空的")
            at = defaultdict(set)
            for t, d, _ in g.hits(): at[round(t, 4)].add(d)
            for t, s in at.items():
                ck(len(s & {"hat", "openhat", "pedalhat"}) < 2, f"{kind} {k} 第 {t} 拍踩镲又开又闭")
                if reg is GROOVES and g.family in ONE_DRUMMER: ck(len(s & HANDS) < 3, f"{k} 第 {t} 拍要三只手 {s}")
    for k, g in GROOVES.items():
        ck(0 < g.bpm[0] < g.bpm[1], f"{k} 速度"); ck(g.bars % g.cycle == 0 or g.cycle % g.bars == 0, f"{k} 周期")
        for v in g.variants():
            try: get_groove(k, v)
            except YueError as e: ck(False, f"{k}/{v}：{e}")
    for k, x in [*GROOVES.items(), *COMPS.items()]:
        try: f = get_feel(x.feel)[0]
        except Exception as e: ck(False, f"{k} feel {x.feel}：{e}"); continue
        ck(not (f.grid == .5 and f.swing != 1 and x.meter.unit < 1), f"{k} 是 {x.meter.text}，不能套八分摇摆")
        per = lambda v: next((q for q in range(1, len(v) + 1) if len(v) % q == 0 and tuple(v) == tuple(v[:q]) * (len(v) // q)), 1)
        ck(x.meter.bar * 4 % per(f.off) == 0 and x.meter.bar * 4 % per(f.vel) == 0, f"{k} 的律动模板与 {x.meter.text} 不等长")
        if f.grid == .5 and f.swing != 1:                   # 摇摆的型只许八分格或整组真三连
            c = {round(e.t % 1 * x.meter.bar * 12) % 12 for r in (x.values() if isinstance(x, Groove) else [x]) for e in (P(r) if isinstance(r, str) else r).query(0)}
            ck(not ({4, 8} & c) or k == "purdie_shuffle", f"{k} 把摇摆写死成了三连格")
    for k, c in COMPS.items():
        ck(set(c.roles) <= set(ROLES) and c.roles, f"{k} 角色"); ck(all(c.meter.cells(q) for q in c.counts), f"{k}：{c.counts} 格放不进 {c.meter.text}"); ck(c.query(0), f"{k} 是空的")
        ck("bass" not in c.roles or not any(e.tok.kind in "vx" for e in c.query(0)), f"{k} 是低音，要用 h，不用 v 和 x")
    from .song import Song                                  # 每个织体配五种和弦都编译得出来，音都在和弦里（写明的经过音除外）
    from .render import Fn
    for k, c in COMPS.items():
        for tx in ("I | V", "ii7 | V7", "Imaj9 | V9", "Isus4 | V7sus4", "I/3 | IV/^5"):
            try:
                s = Song("t", idiom="pop", meter=c.meter.text, form=f"A:{max(2, int(c.bars))}", human=0); s.chords("A", tx)
                t = s.track("p", Fn(lambda hz, t, n, r: hz * 0), "bass" if "bass" in c.roles else "chords", at="C3").play("A", c); ns = t.snotes()
                acc = c.push or any(e.tok.acc or e.tok.nxt for e in c.query(0)); pcs = lambda b: {round(p) % 12 for p in s.chord_at(b)[0].pcs()} | {round(s.chord_at(b)[0].bass()) % 12}
                ck(acc or all(round(x.midi) % 12 in pcs(x.beat) for x in ns), f"{k} 配 {tx} 有和弦外的音")
                ck("bass" not in c.roles or all(round(x.midi - s.chord_at(x.beat)[0].bass()) % 12 == 0 for x in ns if x.bar_beat < 1e-6 and x.stack == 0), f"{k} 配 {tx} 小节头不是和弦的实际低音")
            except YueError as e: ck(False, f"{k} 配 {tx}：{e}")
    pos = lambda g, *ds: sorted(round(t, 4) for t, d, _ in g.hits() if d in ds)
    acc = lambda g, d: {t for t, q, v in g.hits() if q == d and v == 'X'}
    for tab, lib in ((sources.GROOVE, {k: dict(g) for k, g in GROOVES.items()}), (sources.COMP, {k: {'*': c} for k, c in COMPS.items()})):      # 与出处的抄本逐点比对
        for k, rows in lib.items(): (lambda b: ck(not b, '；'.join(b)))(sources.compare(rows, k, tab))
        have = {sources._entry(tab, k)[0] for k in lib}
        for k in tab: ck(k in have, f'来历表里的 {k} 在型库里没有')
    # 传统型的骨架
    S3, R3 = [0, 1.5, 3, 5, 6], [0, 1.5, 3.5, 5, 6]; flip = lambda a: sorted((t + 4) % 8 for t in a)
    for a, b in ((("son_clave", "salsa", "salsa_mambo", "mozambique"), S3), (("rumba_clave", "guaguanco"), R3)):
        for q in a: ck(pos(GROOVES[q + "_32"], "clave") == b and pos(GROOVES[q + "_23"], "clave") == flip(b), f"{q} 克拉维")
    ck(pos(GROOVES["salsa_32"], "cascara") == [i / 2 for i in (0, 2, 3, 5, 7, 8, 10, 12, 13, 15)], "cascara")
    for q in ("guaguanco_32", "rumba_clave_32"): ck(set(pos(GROOVES[q], "clave")) <= set(pos(GROOVES[q], "cascara")), f"{q} 的 guagua 应含全部克拉维击点")
    bell = [i / 2 for i in (0, 2, 4, 5, 7, 9, 11)]
    for q in ("bell_128", "bembe", "clave_68", "agbekor"): ck(pos(GROOVES[q], "agogo_hi", "agogo_lo") == bell, f"{q} 标准铃")
    ck(set(pos(GROOVES["bembe"], "clave")) < set(bell), "六八克拉维应在标准铃里")
    ck(pos(GROOVES["bossa"], "rim") == [0, 1.5, 3, 5, 6.5], "bossa 鼓边")
    for q in ("jazz_swing", "jazz_uptempo"): ck({t % 4 for t in acc(GROOVES[q], "ride")} == {1, 3}, f"{q} 叮叮镲重音应在 2、4")
    ck(pos(GROOVES["big_band"], "openhat") == [0, 2], "摇摆踩镲 1、3 开")
    for q, dum in dict(maqsum=[0, 2], baladi=[0, .5, 2], saidi=[0, 1.5, 2], malfuf=[0], ayoub=[0, 1], samai_thaqil=[0, 2.5, 3], masmoudi=[0, 1, 4]).items(): ck(pos(GROOVES[q], "darbuka_dum") == dum, f"{q} 的 dum")
    ck(not [t for t in pos(GROOVES["tintal"], "baya_ge") if 9 <= t < 13] and not [t for t in pos(GROOVES["rupak"], "baya_ge") if t < 3] and not [t for t in pos(GROOVES["jhaptal"], "baya_ge") if 5 <= t < 7], "khali 处不该有 Ge")
    ck([len(GROOVES[q].hits()) and GROOVES[q].bars * GROOVES[q].meter.bar for q in ("tintal", "rupak", "jhaptal", "ektal", "adi_tala", "lancaran", "ketawang", "ladrang")] == [16, 7, 10, 12, 8, 16, 16, 32], "一圈的拍数")
    for q in ("lancaran", "ketawang", "ladrang"): ck(pos(GROOVES[q], "gong_ageng") == [GROOVES[q].cycle * 4 - 1], f"{q} 大锣应在圈末")
    for q, x in FILLS.items():
        if not q.startswith("tihai"): continue
        L = x.bars * x.meter.bar * 4; h = {d: [round(t * 4) for t in pos(x, d)] for d in x}; da = [t for t in h["tabla_na"] if t >= L - 16] + [L]
        ck(len(da) == 3 and da[1] - da[0] == da[2] - da[1] and all({d - 4, d - 3} <= set(h["tabla_te"]) and {d - 2, d - 1} <= set(h["baya_ke"]) for d in da), f"{q} 三遍不等：{da}")
    for q in ("manban", "yuanban", "erliu", "liushui", "kuaiban", "yaoban"): ck(pos(GROOVES[q], "ban") == [0], f"{q} 板应只在第一拍")
    for name, want in {(3, 8): "x..x..x.", (5, 8): "x.xx.xx.", (2, 5): "x.x..", (3, 4): "x.xx", (3, 5): "x.x.x", (3, 7): "x.x.x..", (4, 7): "x.x.x.x", (4, 9): "x.x.x.x..", (4, 11): "x..x..x..x.", (5, 7): "x.xx.xx",
                       (5, 9): "x.x.x.x.x", (5, 11): "x.x.x.x.x..", (5, 12): "x..x.x..x.x.", (5, 13): "x..x.x..x.x..", (5, 16): "x..x..x..x..x...", (7, 8): "x.xxxxxx", (7, 12): "x.xx.x.xx.x.", (7, 16): "x..x.x.x..x.x.x.",
                       (9, 16): "x.xx.x.x.xx.x.x.", (11, 24): "x..x.x.x.x.x..x.x.x.x.x.", (13, 24): "x.xx.x.x.x.x.xx.x.x.x.x."}.items():
        got = ''.join('x' if v else '.' for v in euclid(*name)); ck(got == want, f"欧几里得 {name}：{got}，Toussaint 2005 为 {want}")
    ck(get_comp("montuno_23").shift(1).clave == "3-2" and get_comp("alberti").oct(1).meter.text == "4/4", "变形后保留说明")
    ck(drum("大锣") == "daluo" and drum("Snare") == "snare" and drum("邦戈鼓") == "bongo_hi", "别名")
    err(lambda: get_groove("hous"), "house"); err(lambda: get_groove("house", "fil1"), "fill1"); err(lambda: get_groove("waltz", "tom_run16"), "4/4", "3/4"); err(lambda: drum("snar"), "snare")
    err(lambda: get_comp("albertti"), "alberti"); err(lambda: get_groove("salsa"), "salsa_23"); err(lambda: get_comp("montuno"), "montuno_32"); err(lambda: get_groove("odd_78_232", "fill_78"), "2+2+3", "2+3+2")
    print(f"检查 {n} 项，失败 {len(bad)} 项；鼓件 {len(DRUMS)}，鼓型 {len(GROOVES)}，过门 {len(FILLS)}，推进 {len(BUILDS)}，半速 {len(HALVES)}，织体 {len(COMPS)}")
    for b in bad: print("  ✗", b)
    return not bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    try:
        if a[:1] == ["--show"]: print("\n\n".join(show(x) for x in a[1:]))
        else: sys.exit(0 if _test() else 1)
    except YueError as e: sys.exit(str(e))
