"""语汇表：idiom 是唯一的风格参数。它决定母带链、响度、真峰、人性化默认、各角色的响度、共用房间和音频检查的阈值。

数字的依据
- lufs：流媒体按约 -14 归一，更响只会被调低（Spotify 官方页），所以成品类一律 -14；原声、古典、氛围留动态取 -18（EBU R 128 的广播 -23 另走用途表）。
  要更响由用途决定（舞池 -9），不由风格决定。响于 -14 时真峰上限自动 -2 dBTP（Spotify 官方页），其余 -1（EBU R 128 第 m 条）。
- roles：在“大家都写 mf”时各角色相对主角的响度差（LU）。流行一列取自低音 -5～-8、铺底 -9～-13、点缀 -12～-16、氛围 -16～-22 的配平惯例，
  五轨齐奏时主角比其余总和高约 1 dB；舞曲以鼓为锚；复调各声部平等；其余是经验值，用 gain 改。
- psr：最响 3 秒里 真峰 − 短时响度 的下限（低于 8 dB 瞬态开始被压平；电子、嘻哈可到 6）。
- room：RT60，房间 0.3–0.8、板 1–2.2、厅 1.8–3、氛围 5 秒以上。wet：在角色默认送量上再加多少 dB。
- human：电子 0–0.2，流行 0.4–0.5，抒情独奏 0.6–0.7。
"""
import difflib
from .grid import YueError

# 角色：(低切上限 Hz，默认声像，混响送量 dB)。低切只往下走：自动取 min(这里, 0.7 × 该轨最低音)。
ROLES = {'lead': (110, 0, -17), 'voice': (90, 0, -17), 'counter': (140, .22, -15), 'bass': (28, 0, None), 'chords': (120, -.15, -16), 'arp': (160, .25, -14),
         'pad': (140, 0, -12), 'drums': (25, 0, -24), 'perc': (150, .3, -18), 'fx': (60, 0, -14), 'texture': (120, 0, None)}
LEAD = -19.0                 # 主角写 mf 时的响度 LUFS；母带前总线因此落在 -16 左右，留足余量

_order = 'voice counter bass chords arp pad drums perc fx texture'.split()
def _r(*v): return {'lead': 0.0, **dict(zip(_order, map(float, v)))}
#                voice counter bass chords arp pad drums perc fx texture
_POP = _r(         1,  -5,   -6,  -9,  -11, -12, -4.5, -10, -10, -18)
_ORCH = _r(        1,  -2,   -3,  -4,  -4,  -6,  -4,   -6,  -8,  -16)
_SOLO = _r(        1,  -3,   -5,  -6,  -6,  -13, -4,   -5,  -10, -18)

_HALL, _CHAMBER, _ROOM, _PLATE = (lambda d, **k: dict(type='hall', decay=d, lowcut=120.0, **k)), (lambda d: dict(type='chamber', decay=d, lowcut=150.0)), \
    (lambda d: dict(type='room', decay=d, lowcut=200.0, predelay=8.0)), (lambda d: dict(type='plate', decay=d, lowcut=250.0))


def _i(zh, chain, lufs, human, roles, room, wet=0, psr=9.0, flat=False, lows=-6.0, silence=1.5, wet_max=-9.0, mask=True, wide=False):
    """flat：各段一样响是常态，不查起伏；lows：120 Hz 以下侧/中上限；silence：允许的全体休止秒数；wet_max：湿声比干声最多响到多少 LU；
    mask：主角必须听得清；wide：允许长时间左右反相般的宽"""
    return dict(zh=zh, chain=chain, lufs=lufs, tp=-2.0 if lufs > -14 else -1.0, human=human, roles=roles, room=room, wet=wet, psr=psr, flat=flat, lows=lows,
                silence=silence, wet_max=wet_max, mask=mask, wide=wide)


IDIOM = {
    'classical':    _i('古典', 'orchestral', -18, .5, _ORCH, _HALL(1.9), 3, 10, lows=0, silence=4, wet_max=-5),
    'counterpoint': _i('复调', 'transparent', -18, .35, _r(0, 0, 0, 0, 0, -4, -4, -6, -8, -16), _CHAMBER(1.4), 1, 10, True, 0, 3, -6, mask=False),
    'romantic':     _i('浪漫派', 'orchestral', -18, .65, _ORCH, _HALL(2.1), 3, 10, lows=0, silence=4, wet_max=-5),
    'modal':        _i('调式、民歌', 'transparent', -18, .5, _SOLO, _CHAMBER(1.4), 1, 9, True, -3, 3, -6),
    'chinese':      _i('中国民族', 'transparent', -18, .55, _r(1, -2, -5, -6, -5, -10, -3, -5, -10, -18), _CHAMBER(1.3), 1, 9, lows=-3, silence=3, wet_max=-6),
    'jazz':         _i('爵士', 'jazz', -16, .5, _r(1, -3, -5, -7, -8, -11, -6, -9, -10, -18), _ROOM(.7), 0, 9, True, -4, 3),
    'blues':        _i('布鲁斯', 'jazz', -14, .6, _r(1, -4, -5, -7, -8, -12, -5, -9, -10, -18), _ROOM(.6), 0, 8, True, -6, 2.5),
    'pop':          _i('流行', 'pop', -14, .45, _POP, _PLATE(1.3), 0, 8),
    'electronic':   _i('电子舞曲', 'edm', -14, .1, _r(0, -5, -2, -7, -6, -9, 2, -6, -6, -16), _PLATE(1.1), 0, 6, True, silence=4),
    'hiphop':       _i('嘻哈', 'hiphop', -14, .3, _r(2, -5, -1, -7, -8, -10, 1, -7, -8, -16), _ROOM(.5), -3, 6, True, silence=4),
    'film':         _i('影视配乐', 'orchestral', -18, .5, _r(1, -4, -5, -6, -7, -8, -3, -5, -6, -14), _HALL(2.4), 4, 9, lows=-2, silence=5, wet_max=-3),
    'minimal':      _i('简约', 'transparent', -18, .2, _r(0, -1, -3, -2, 0, -6, -3, -3, -8, -16), _HALL(1.6), 1, 9, True, -3, 3, -5, mask=False),
    'ambient':      _i('氛围', 'ambient', -18, .4, _r(0, -4, -6, -4, -6, -3, -9, -10, -6, -10), _HALL(5.0), 6, 9, True, 0, 6, 3, mask=False, wide=True),
    'atonal':       _i('无调性', 'orchestral', -18, .45, _r(1, -1, -1, -2, -2, -5, -3, -4, -6, -14), _HALL(1.7), 2, 10, lows=0, silence=8, wet_max=-5, mask=False),
    'raga':         _i('印度拉格', 'transparent', -18, .6, _r(0, -3, -6, -10, -10, -14, -3, -3, -10, -14), _CHAMBER(1.2), 1, 9, True, -3, 4, -6),
    'maqam':        _i('木卡姆', 'transparent', -18, .6, _r(1, -1, -5, -6, -6, -12, -4, -4, -10, -18), _ROOM(.8), 1, 9, True, -3, 3),
    'gamelan':      _i('甘美兰', 'transparent', -18, .35, _r(0, -1, -2, -2, -2, -6, -2, -2, -8, -16), _ROOM(.8), 1, 9, True, 0, 3, -6, mask=False),
    'african':      _i('非洲', 'transparent', -16, .35, _r(1, -2, -3, -4, -3, -8, 0, -1, -8, -16), _ROOM(.5), 0, 8, True, -4, 2, mask=False),
    'latin':        _i('拉丁', 'pop', -14, .35, _r(1, -4, -4, -5, -6, -11, -4, -5, -9, -18), _ROOM(.7), 0, 8, True),
    'japanese':     _i('日本传统', 'transparent', -18, .55, _r(1, -2, -5, -6, -4, -10, -3, -4, -9, -16), _CHAMBER(1.4), 1, 9, True, -2, 8, -5),
}

# 用途 → (LUFS 或 None=听语汇的，依据)
USE = {'听': (None, ''), '发布': (-14.0, '流媒体按 -14 归一'), '短片': (-14.0, '视频平台 -14，只降不升'), '片尾': (-16.0, '跟在对白后面，不突然变响'), '广告': (-14.0, '网络投放 -14；上电视改 -23'),
       '睡前': (-20.0, '小音量听，留动态'), '学习工作': (-18.0, '当背景'), '游戏循环': (-20.0, '给音效和对白留出 3–6 LU'), '舞池': (-9.0, '俱乐部播放不归一'),
       '演出': (-16.0, '现场另有调音'), '教学': (-16.0, '讲解人声之下')}


def get(idiom):
    if idiom not in IDIOM:
        m = difflib.get_close_matches(str(idiom), [*IDIOM, *(v['zh'] for v in IDIOM.values())], 1, .4)
        m = next((k for k, v in IDIOM.items() if m and m[0] in (k, v['zh'])), None)
        raise YueError(f"语汇 idiom={idiom!r} " + ("必须写明" if idiom is None else "不认识") + (f"，最接近的是 {m}" if m else "") + "；可用：" + "、".join(f"{k}（{v['zh']}）" for k, v in IDIOM.items()))
    return IDIOM[idiom]


def target(idiom, use=None, lufs=None, tp=None):
    """→ (LUFS, dBTP, 由什么定)。谱上写的最优先，其次用途，最后语汇；安静的语汇不会被用途推响"""
    d = get(idiom); why = f"语汇 {idiom}"; L = d['lufs']
    if use in USE and USE[use][0] is not None:
        u = USE[use][0]
        if L >= -14 or u < L: L, why = u, f"用途 {use}：{USE[use][1]}"
    if lufs is not None: L, why = float(lufs), "谱上写的"
    return L, (-2.0 if L > -14 else -1.0) if tp is None else float(tp), why


def doc():
    out = ["| 语汇 | 母带链 | LUFS | 人性化 | 房间 | 主角之外的响度差（voice counter bass chords arp pad drums perc fx texture） |", "|---|---|---|---|---|---|"]
    for k, v in IDIOM.items():
        off = " ".join(f"{v['roles'][r]:+g}" for r in _order)
        out.append(f"| {k} {v['zh']} | {v['chain']} | {v['lufs']} | {v['human']} | {v['room']['type']} {v['room']['decay']} 秒 | {off} |")
    return "\n".join(out)
