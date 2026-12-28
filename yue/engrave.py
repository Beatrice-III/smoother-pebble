"""从曲子到乐谱：谁是一位演奏者、叫什么、排第几行、用什么谱号、力度和文字怎么写。记谱与文件格式在 export.py。

    export_song(song, base)   一首曲子 → base.mid、base.musicxml、base.pdf，需要时另出分谱
    song_tracks(song)         每条轨的演奏与谱面音（MIDI 一轨一条）→ (tracks, meta, 说明)
    score_parts(tracks, meta) 一位演奏者并成一个分部，起名、按总谱次序排好（乐谱用）→ (parts, meta)
"""
import copy
import re
from bisect import bisect_left, bisect_right, insort
from fractions import Fraction as F
from pathlib import Path

import numpy as np

from . import export as X
from .instruments import pedalboard
from .ir import curve
from .meter import NOTE_LEN

LEAD_SHEET = {"pop", "jazz", "blues", "latin", "electronic", "hiphop"}       # 总谱和分谱上印和弦名的语汇；古典、影视、民族的谱不印
_FREE_KEY = {"atonal", "raga", "maqam", "gamelan"}                          # 调号怎么写由音阶定，不做“短离调不换调号”
_WORLD = {"raga", "maqam", "gamelan", "african", "japanese"}

# ───────────────────────── 音色：没有乐器表条目的合成音源 ─────────────────────────
_ROLE_GM = dict(lead=81, voice=54, counter=80, bass=38, chords=90, arp=88, pad=89, fx=99, texture=95, perc=115)
_PRESET_GM = {"sub": 38, "acid": 38, "reese": 39, "fm_bass": 39, "pluck_bass": 33, "808_bass": 38, "wobble": 39, "lead_square": 80, "lead_fm": 81, "supersaw": 90, "pluck": 88, "bell": 14, "ep_fm": 5,
              "organ": 16, "glass": 98, "marimba": 12, "kalimba": 108, "music_box": 10, "koto_ks": 107, "guitar_ks": 24, "harp_ks": 46, "pad_warm": 89, "pad_air": 100, "pad_strings": 50, "pad_dark": 95,
              "choir_aah": 52, "drone": 95, "shimmer": 98, "riser": 97, "downer": 97, "sweep": 122, "rain": 122, "wind": 122, "vinyl": 121, "sub_drop": 118, "impact": 118, "noise_hit": 119}
_PRESET_HIT = {"kick_808": 35, "kick_909": 36, "kick_techno": 36, "kick_acoustic_ish": 36, "snare_808": 40, "snare_909": 40, "snare_acoustic": 38, "clap": 39, "hat_closed": 42, "hat_open": 46,
               "ride": 51, "crash": 49, "rim": 37, "tom": 45, "shaker": 82, "cowbell": 56, "perc_wood": 76}
_NOISE = {"riser", "downer", "sweep", "rain", "wind", "vinyl", "sub_drop", "impact", "noise_hit"}
_ROLE_ZH = dict(lead="合成主音", voice="合成人声", counter="合成副旋律", bass="合成贝斯", chords="合成和弦", arp="合成琶音", pad="合成铺底", fx="音效", texture="织体", perc="合成打击")
_PRESET_ZH = {"bell": "钟声", "ep_fm": "电钢琴", "organ": "电风琴", "glass": "玻璃琴", "marimba": "马林巴", "kalimba": "拇指琴", "music_box": "八音盒", "koto_ks": "筝", "guitar_ks": "吉他", "harp_ks": "竖琴", "pad_strings": "合成弦乐",
              "choir_aah": "合成人声", "tom": "嗵鼓", "riser": "上升音效", "downer": "下坠音效", "sweep": "扫频", "rain": "雨声", "wind": "风声", "vinyl": "黑胶底噪", "sub_drop": "低频下坠", "impact": "重击", "noise_hit": "噪声短击"}
_KIT_PROG = dict(std=0, room=8, power=16, electronic=24, dance=26, jazz=32, brush=40, orchestra=48, techno=25, acoustic_synth=0, **{"808": 25, "909": 25})


def _timbre(src, role):
    """音源 → (GM 音色号, 实际八度差（半音）, 鼓键号|None, 名字|None, 只有噪声没有音高)"""
    name = getattr(src, "name", None)
    if name in _PRESET_HIT and name != "tom":
        from .patterns import DRUMS
        k = _PRESET_HIT[name]
        return 0, 0, k, next((d.zh for d in DRUMS.values() if d.gm == k), None), False
    layers = (getattr(src, "patch", None) or {}).get("layers") if isinstance(getattr(src, "patch", None), dict) else None
    gm = _PRESET_GM.get(name, _ROLE_GM.get(role, 81))
    zh = _PRESET_ZH.get(name) or _ROLE_ZH.get(role)
    if not layers:
        return gm, 0, None, zh, bool(getattr(src, "trigger", False))
    pitched = [L for L in layers if L.get("osc") not in ("noise", "cymbal") and not L.get("hz")]
    if not pitched or name in _NOISE:                     # 固定频率或纯噪声：没有音高
        hz = max((float(L.get("hz") or 0) for L in layers), default=0)
        if name in _NOISE or role in ("fx", "texture", "pad") and not hz:
            return gm, 0, None, _PRESET_ZH.get(name, "音效"), True
        short = min((float((L.get("env") or {}).get("d", .3)) for L in layers), default=.3) < .12
        k, z = (36, "底鼓") if 0 < hz < 150 else (77, "低木鱼块") if 0 < hz < 900 else (76, "木鱼块") if hz else (42, "噪声短击") if short else (39, "噪声")
        return 0, 0, k, z, False
    if name == "custom" and "bass" != role:
        o, env = pitched[0].get("osc"), pitched[0].get("env") or {}
        decays = env.get("s", 1) == 0 and env.get("gate", True) is not False
        gm = {"pluck": 25, "modal": 12, "formant": 54}.get(o) or (5 if o == "fm" and decays else 80 if role in ("lead", "counter") and o in ("square", "pulse") else gm)
    semis = [int(L.get("semi", 0)) for L in pitched]
    near = min(semis, key=abs) + int(src.patch.get("tune", 0) or 0)
    return gm, near if near % 12 == 0 else 0, None, zh, False


# ───────────────────────── 力度 ─────────────────────────
def _level_name(v):
    from .song import LEVELS
    return min(LEVELS, key=lambda k: abs(LEVELS[k] - v))


def _step(name, db):
    """从这个力度变几分贝之后叫什么（音量随力度的平方走），至少差一档"""
    seq = ["ppp", "pp", "p", "mp", "mf", "f", "ff", "fff"]
    from .song import LEVELS
    i, j = seq.index(name) if name in seq else 0, seq.index(max(_level_name(min(LEVELS[name] * 10 ** (db / 40), .96)), "ppp", key=LEVELS.get))
    return seq[int(np.clip(j if j != i else i + (1 if db > 0 else -1), 0, 7))]


def _at(pts, b):
    """写下的力度线在 b 拍处的值"""
    q = next((q for q in pts if q[0] - 1e-6 <= b < q[1] - 1e-6), None)
    return None if q is None else q[2] + (q[3] - q[2]) * (b - q[0]) / max(q[1] - q[0], 1e-6)


_step_of = lambda v: float(np.interp(v, list(DYN8.values()), range(8)))       # 力度值 → 第几档，档与档之间按比例
_tail = lambda a, z: z - round(min(max((z - a) * .35, .25), 1.5) * 4) / 4     # 长音里“走到多响”写在哪一拍：靠后，又不挤到后面的休止上


def _dynamics(pts, sn, shaped, mates=()):
    """写下的力度线 → [(拍, 'dyn'|'cresc'|'dim'|'stop', 名)]，写什么印什么。
    写了 < > 就画线，不管走不走得到一档；线从一个音画到一个音，起点必有力度，终点写在真正的音上：接着就到的写在下一个起音，否则写在末一个音（长音自己在走的，写在它快完的地方）。
    歇满一拍，线就断开，歇完重写力度。mates：同一位奏者的其他几层 [(pts, 音)]；这一段写着同一条线的几层起止对齐，印出来才并得成一份。
    shaped：能在按住的音中间变强变弱的乐器。敲响、拨响就衰减的，一个音画不成线"""
    same = lambda q, b, z: all((v := _at(q, x)) is not None and abs(v - _at(pts, x)) < 4e-3 for x in (b, z - 1e-4))
    groups = []                                           # 一气的一段：dict(s=方向, a, b=写下的起止, notes=[(起, 止)], t=谱上从哪里起)
    for a, b, u, v in pts:
        s = 0 if abs(v - u) < 2e-3 else 1 if v > u else -1
        mine = [(n.beat, n.beat + n.beats) for n in sn if a - 1e-6 <= n.beat < b - 1e-6]
        held = s and shaped and any(n.beat < a - 1e-6 and n.beat + n.beats > a + .2 for n in sn) and (not mine or min(mine)[0] > a + 1e-6)      # 按住的音走进渐变
        if not mine and not held:
            continue
        mine += [(n.beat, n.beat + n.beats) for q, ns in mates for n in ns if a - 1e-6 <= n.beat < b - 1e-6 and same(q, n.beat, b)]
        if held:
            mine.append((a, max(n.beat + n.beats for n in sn if n.beat < a - 1e-6)))
        mine.sort()
        q = groups[-1] if groups else None
        straight = lambda: all(abs(_at(pts, x) - (_at(pts, q["a"]) + (v - _at(pts, q["a"])) * (x - q["a"]) / (b - q["a"]))) < .05 for x in [n[0] for n in q["notes"] + mine])      # 先急后缓的不并：中途走到哪一档要写出来
        if q and q["s"] == s and abs(q["v"] - u) <= .03 and (not s or a - q["b"] < 1e-3 and mine[0][0] - max(z for _, z in q["notes"]) < 1 - 1e-6 and straight()):
            q["notes"] += mine
            q.update(b=b, v=v)
            continue
        cut = [[mine[0]]]
        for n in mine[1:]:
            if s and n[0] - max(z for _, z in cut[-1]) >= 1 - 1e-6:
                cut.append([])
            cut[-1].append(n)
        for k, ns in enumerate(cut):
            groups.append(dict(s=s, a=a, b=b, v=v, notes=ns, part=len(cut) > 1, last=k == len(cut) - 1))
    out, now, sung = [], None, -1e9
    for q, nx in zip(groups, [*groups[1:], None]):
        t0, tl = q["notes"][0][0], max(n[0] for n in q["notes"])
        end = min(q["b"], max(z for _, z in q["notes"]))
        name = lambda x: _level_name(_at(pts, x) or _at(pts, x - 1e-3) or q["v"])
        first = name(t0)
        alone = len({n[0] for n in q["notes"]}) < 2
        rest, sung = t0 - sung, max(z for _, z in q["notes"])
        z = nx["notes"][0][0] if nx is not None else tl
        off = (tl - t0) * (1 / max(q["b"] - t0, 1e-6) - 1 / max(z - t0, 1e-6)) * abs(_step_of(q["v"]) - _step_of(_at(pts, t0) or q["v"]))      # 线拖到下一个起音才收，末一个音照谱读会差几档
        join = nx is not None and q["last"] and z - sung < 1 - 1e-6 and z - q["b"] < 1 - 1e-6 and off < .6 and abs(_at(pts, z) - q["v"]) <= .03
        z = z if join else tl
        goal = name(z)
        if not join and shaped and end > tl + .1 and (alone or name(end - 1e-3) != goal):      # 末一个音自己还在走：差得不多就把到达的力度写在它头上，差得多的写在它中间偏后；差得多、音又短得写不下的，只写它起音时到了哪里
            far = abs(_step_of(DYN8.get(name(end - 1e-3), .16)) - _step_of(_at(pts, tl) or q["v"])) > .74
            if alone or not far or end - tl > .7:
                goal, z = name(end - 1e-3), _tail(tl, end) if alone or far else z
        draw = q["s"] and (not alone or shaped and end - t0 > .7)      # 一个短音、衰减的一击画不成线
        if draw and goal == first:                        # 半路进来、没走到头：两头取整成同一档时，往离得近的那头挪一档
            r0, r1 = (_step_of(_at(pts, x) or q["v"]) for x in (t0, max(z, t0) if join or z == tl else end - 1e-3))
            k = _ORDER8.index(first) if first in _ORDER8 else 0
            back, on = abs(r0 - (k - q["s"])), 9 if join else abs(r1 - (k + q["s"]))
            if min(back, on) <= .55 and 0 <= k - q["s"] <= 7 and 0 <= k + q["s"] <= 7:
                first, goal = (_ORDER8[k - q["s"]], goal) if back <= on else (first, _ORDER8[k + q["s"]])
            else:                                         # 奏出来的不到一档的起伏：只画线；被休止断开的一小截、接着又是同一档的，只写力度
                near = nx is not None and nx["notes"][0][0] <= z + 1.01      # 线后紧跟着更响（渐弱后更轻）的力度，会被读成一路走到那里：一小节的渐强只有末尾几个音、下一小节直接 f，这样的也只写力度
                draw = not q["part"] and not join and abs(_step_of(q["v"]) - _step_of(_at(pts, q["a"]) or q["v"])) > .3 and not (near and (_step_of(DYN8.get(name(nx["notes"][0][0]), .5)) - k) * q["s"] > .5)
        if first != now or draw and rest >= 1 - 1e-6:
            out.append((t0, "dyn", first))
        now = first
        if not draw:
            continue
        out += [(t0, "cresc" if q["s"] > 0 else "dim", None), (z, "stop", None)]
        now = None                                        # 线后面总要写明到了多响；不到一档的，下一个音重写
        if goal != first and not join:
            out.append((z, "dyn", goal))
            now = goal
    return out


def _args(marks):
    return {(m if isinstance(m, tuple) else (m, []))[0]: (list(m[1].values()) if isinstance(m[1], dict) else list(m[1] or ())) if isinstance(m, tuple) else [] for m in marks}


def _shaped(sn, wide, dirs, pts):
    """一个长音里自己的渐强、渐弱：起点写弱、终点写到。鼓一下又回来的（swell）不改这里的力度，只画 < >。段落里已经画了跨几个音的线就让段落的"""
    level = lambda b: (lambda v: v and _level_name(v))(_at(pts, b))
    onsets = sorted({n.beat for n in sn})
    for n in sn:
        got = _args(n.marks)
        kind = next((k for k in ("cresc", "dim", "swell") if k in got and k not in wide), None)
        if not kind or n.stack or n.beats < 1:
            continue
        a, b = n.beat, n.beat + n.beats
        open_, busy = None, False
        for d in dirs:
            if d[1] in ("cresc", "dim"):
                open_ = d[0]
            elif d[1] == "stop" and open_ is not None:
                busy |= open_ < b - .01 and d[0] > a + .01
                open_ = None
        if busy:
            continue
        db = float(got[kind][0]) if got[kind] and isinstance(got[kind][0], (int, float)) else 8.0
        top, end = level(a) or _level_name(n.vel), _tail(a, b)
        low = _step(top, -db)
        if kind == "swell":
            k = next((x for x in got[kind][1:] if isinstance(x, (int, float))), .6)
            mid = a + min(max(float(X.snap(n.beats * k, .13)), .125), n.beats - .25)
            dirs += [(a, "cresc", None), (mid, "stop", None), (mid, "dim", None), (b, "stop", None)]
        for k, d in enumerate(dirs) if kind != "swell" else ():      # 前面的渐变本来走到这里，这里却要从弱处起：走到多少写在前一个音上
            if d[1] == "stop" and -1e-6 < a - d[0] < 1.01 and (a - d[0] < 1e-6 or not any(q[1] == "dyn" and abs(q[0] - d[0]) < 1e-6 for q in dirs)) and (got_ := next((q[2] for q in dirs if q[1] == "dyn" and abs(q[0] - a) < 1e-6), None)):
                x = onsets[bisect_left(onsets, d[0] - 1e-6) - 1]
                off = max(n.beat + n.beats for n in sn if n.beat < a - 1e-6)
                x = x if d[0] - x <= 1 or off - x <= 1 else min(off, d[0]) - .5
                if q := next((q for q in dirs if q[1] in ("cresc", "dim") and q[0] < x - 1e-6 and not any(q[0] < w[0] < d[0] - 1e-6 for w in dirs if w[1] == "stop")), None):
                    if (l := level(x) or got_) == level(q[0]):      # 到前一个音为止还没走出一档：不画
                        dirs[k:k + 1] = []
                        dirs.remove(q)
                    else:
                        dirs[k] = (x, "stop", None)
                        dirs.append((x, "dyn", l))
                break
        if kind != "swell":
            dirs[:] = [d for d in dirs if not (d[1] == "dyn" and abs(d[0] - a) < 1e-6)]
        if kind == "cresc":
            dirs += [(a, "dyn", low), (a, "cresc", None), (end, "stop", None), (end, "dyn", top)]
        elif kind == "dim":
            dirs += [(a, "dyn", top), (a, "dim", None), (end, "stop", None), (end, "dyn", low)]
        j = bisect_left(onsets, b - 1e-6)
        if j < len(onsets) and onsets[j] - b < .76 and kind != "swell" and any(d[1] == "dyn" and abs(d[0] - onsets[j]) < 1e-6 for d in dirs):
            dirs[:] = [d for d in dirs if not (d[1] == "dyn" and d[0] == end)]          # 紧跟着就有新的力度，到达的那个不再挤进去
        if j < len(onsets) and (l := level(onsets[j])) and not any(d[1] == "dyn" and abs(d[0] - onsets[j]) < 1e-6 for d in dirs):
            dirs.append((onsets[j], "dyn", l))
        dirs.sort(key=lambda d: (d[0], _ORD[d[1]]))


_ORD = {"stop": 0, "dyn": 1, "cresc": 2, "dim": 2}


def _tidy(dirs):
    """同一时刻只留一个力度，渐强渐弱不重叠，重复的力度不写"""
    out, cur, wedge = [], None, None
    dyn = {}
    for d in dirs:
        if d[1] == "dyn":
            dyn[round(d[0], 5)] = d
    items = sorted([d for d in dirs if d[1] in ("stop", "cresc", "dim")] + list(dyn.values()), key=lambda d: (round(d[0], 5), _ORD[d[1]]))

    def close(b):
        nonlocal wedge, cur
        if wedge is not None:
            if b - wedge[0] < 1e-6:
                out.remove(wedge)
            else:
                out.append((b, "stop", None))
                cur = None
        wedge = None
    for d in items:
        if d[1] == "stop":
            close(d[0])
        elif d[1] == "dyn":
            if wedge is not None and d[0] > wedge[0] + 1e-6:
                close(d[0])
            if d[2] != cur:
                out.append(d)
            cur = d[2]
        else:
            close(d[0])
            out.append(d)
            wedge = d
    if wedge is not None:
        out.remove(wedge)
    return out


_STOPS = {"pppp": "弱音栓", "ppp": "弱音栓", "pp": "8′ 弱音栓", "p": "8′", "mp": "8′ 4′", "mf": "8′ 4′", "f": "8′ 4′ 2′", "ff": "Organo pleno（全奏音栓）", "fff": "Tutti"}


def _registration(dirs, pulled=(), organ=True):
    """键盘按得轻重不影响音量的乐器，力度一换级就写清怎么换：没写 stops 的管风琴译成音栓；写了 stops 的照写，音栓没动而力度动了，写换键盘或加联键器。羽管键琴只写换键盘"""
    out, base, on, keys = [], None, None, "主键盘"
    def name(s):
        """音栓照管风琴谱的写法：2⅔′、1⅓′；2 尺、1⅓ 尺、1 尺一起拉的是混合音栓 Mixtur"""
        mix = {2.0, round(4 / 3, 4), 1.0} <= {round(x, 4) for x in s}
        third = lambda x: f"{int(x) or ''}{'⅓' if x % 1 < .5 else '⅔'}" if min(abs(x % 1 - 1 / 3), abs(x % 1 - 2 / 3)) < .01 else "1⅗" if abs(x - 1.6) < .01 else f"{x:g}"
        return " ".join([third(x) + "′" for x in s if not mix or x > 2] + ["Mixtur"] * mix)
    level = lambda b: next((d[2] for d in reversed(dirs) if d[1] == "dyn" and d[0] <= b + 1e-6), None)
    for b in sorted({d[0] for d in dirs if d[1] == "dyn"} | {b for b, _ in pulled}):
        l, words = level(b), []
        s = next((name(x) for a, x in reversed(pulled) if a <= b + 1e-6), None)
        if organ and not pulled:
            words = [_STOPS[l]] if l and _STOPS[l] != on else []
            on = words[0] if words else on
        else:
            if s and s != on:
                words, on, base = [s] if organ else [], s, l
                if keys != "主键盘":
                    words.append("主键盘")
                keys = "主键盘"
            base = base or l
            d = _ORDER8.index(l) - _ORDER8.index(base) if l in _ORDER8 and base in _ORDER8 else 0
            want = "主键盘" if d == 0 else "副键盘" if d < 0 else "主键盘，加联键器" if d == 1 or not organ else "Organo pleno（全奏音栓）"
            if want != keys:
                words.append("回主键盘" if want == "主键盘" else want)
                keys = want
        if words:
            out.append((b, "text", "，".join(words)))
    return out


DYN8 = dict(ppp=.16, pp=.26, p=.38, mp=.50, mf=.62, f=.75, ff=.87, fff=.96)
_ORDER8 = ["ppp", "pp", "p", "mp", "mf", "f", "ff", "fff"]


def _ranks(n):
    """音栓 → 实际响的各个八度（四尺以下只加亮音色，不另写音）"""
    feet = n.p.get("stops") or (8.0,)
    out = []
    for ft in [f for f in feet if f >= 8] or [max(feet)]:
        q = copy.copy(n)
        q.pitch = n.pitch + [0, round(12 * np.log2(8 / ft))]
        out.append(q)
    return out


def _once(song, t, loops):
    """按秒循环、不跟拍子的轨：谱上只写第一遍，占一小节"""
    out, done = [], set()
    for n in loops:
        bar = song._bar(n.beat)
        i = next((i for i, (a, z, c) in enumerate(_regions(song, t)) if a <= bar < z), None)
        if i is None:
            continue
        a, z, c = _regions(song, t)[i]
        s, d = n.p["free"]
        x = (s - song.tm(song.barb[a])) / c
        if x < 1 - 1e-6:
            q, L = copy.copy(n), song.met[a].bar
            q.bar_beat, q.beats, q.p = x * L, min(d / c, 1 - x) * L, {k: v for k, v in n.p.items() if k != "free"}
            q.beat = song.barb[a] + q.bar_beat
            out.append(q)
    return _to_grid(song, out)


def _to_grid(song, ns):
    """自由时值的音（gen.events、按秒循环的第一遍）在谱上就近取格，就地改。逐拍挑最粗的一种格子，只要几个起音仍分得开、又都差不过 .07 拍；起音不挤过小节线。本来就写得成连音的小节不动"""
    on = sorted({round(n.beat, 6) for n in ns})
    off = {round(n.beat + n.beats, 6) for n in ns}
    cells = []                                            # (起, 长, 格距, 末一个起音能不能落到下一拍头上)
    for i in sorted({song._bar(x) for x in on} | {song._bar(x - 1e-3) for x in off}):
        a0, z0, lat = song.barb[i], song.barb[i + 1], X._Lattice.of(song.met[i])
        near = {x: F(x - a0).limit_denominator(48) for x in {*on, *off} if a0 - 1e-6 <= x <= z0 + 1e-6}
        pts = sorted({F(0), lat.bar, *near.values()})
        if all(abs(q - F(x - a0)) < 1e-5 for x, q in near.items()) and X._cells(tuple((u, v, False) for u, v in zip(pts, pts[1:])), F(0), lat.bar, lat, 9)[0] < 1e8:
            continue
        for a, w in ((a0 + float(b) + k, 1.0 if g in (2, 4) else float(g)) for b, g in zip(lat.beats, lat.groups) for k in range(int(g) if g in (2, 4) else 1)):
            here = [x for x in on if a - 1e-6 <= x < a + w - 1e-6]
            over = a + w < z0 - 1e-6 and not any(-1e-6 < x - a - w < .07 for x in on)
            fits = lambda d: len({_seat(x, a, w, d, over) for x in here}) == len(here) and all(abs(_seat(x, a, w, d, over) - x) <= .07 for x in here)
            cells.append((a, w, next((d for d in (1, 1 / 2, 1 / 4, *((1 / 3, 1 / 6) if w == 1 else ()), 1 / 8, *((1 / 12,) if w == 1 else ()), 1 / 16, 1 / 32) if fits(d)), 1 / 64), over))
    starts = [c[0] for c in cells]

    def put(x, head):
        """→ (落在哪, 那里止点用的格距)；不用动的小节里原样"""
        k = bisect_right(starts, x + 1e-6) - 1
        if k < 0 or x > starts[k] + cells[k][1] - 1e-6:
            return x, 0
        a, w, d, over = cells[k]
        fine = d / 4 if d == 1 else d / 2 if d > .26 else d
        return _seat(x, a, w, d if head else fine, over or not head), fine
    for n in ns:
        z, a = n.beat + n.beats, n.beat - n.bar_beat
        n.beat, d = put(n.beat, True)
        nx = next((x for x in on[bisect_left(on, z - .02):]), None)      # 接着就起的下一个音：止点跟着它走，不叠也不缺
        end = put(nx, True)[0] if nx is not None and nx - z < .02 else min(put(z, False)[0], put(nx, True)[0] if nx is not None else 1e9)
        n.beats, n.bar_beat = max(end - n.beat, d), n.beat - a
    return ns


def _seat(x, a, w, d, over):
    """x 在从 a 起、长 w 的一拍里，落到格距 d 的哪一格；over=False 时不许落到下一拍的拍头"""
    q = min(round((x - a) / d) * d, w)
    return a + (q if over or q < w - 1e-6 else (int(np.ceil(w / d - 1e-6)) - 1) * d)


def _regions(song, t):
    """连着的循环段 → [(起小节, 止小节, 每轮秒数)]"""
    out = []
    for s in song.secs:
        for b in range(s.bars):
            pl = t._owner(s, b)
            c = pl.get("cycle") if pl and pl["body"] else None
            g = s.start + b
            if c and out and out[-1][1] == g and out[-1][2] == c and out[-1][3] == pl["body"]:
                out[-1][1] = g + 1
            elif c:
                out.append([g, g + 1, c, pl["body"]])
    return [(a, z, float(c)) for a, z, c, _ in out]


def _loop_words(song, t):
    return [(song.barb[a], "text", f"自由循环，每轮 {c:g} 秒，不跟拍；奏到第 {z} 小节末") for a, z, c in _regions(song, t)]


# ───────────────────────── 状态文字：写了就一直有效，变回来时也要写 ─────────────────────────
_LINE = {**dict.fromkeys(("pizz", "col_legno", "slap", "pop", "palm"), "mode"), **dict.fromkeys(("sul_pont", "sul_tasto", "pdlt"), "place"), "mute": "mute"}
_HU = {"erhu", "gaohu", "zhonghu", "banhu", "jinghu", "matouqin", "gehu", "rebab"}
_HU_ZH = {"sul tasto": "轻弓，虚", "sul pont.": "近码", "pos. ord.": "常弓", "non vib.": "不揉", "vib.": "揉弦", "vib. ord.": "常揉", "sempre non vib.": "仍不揉", "molto vib.": "大揉", "non vib., poi vib.": "先直后揉", "pizz.": "拨弦", "arco": "用弓",
          "con sord.": "加弱音器", "senza sord.": "去弱音器", "col legno": "弓杆击弦"}


def _states(song, layers, ins):
    """奏法与音色的状态（拨弦、触弦位置、弱音器、揉不揉……各管各的）→ [(拍, 'text', 字)]。按演奏者记，不按轨记：layers 是他各条轨的音，
    合在一起从头走一遍，写了就一直有效，变回来必写恢复的字；只恢复一样时说明是哪一样，别的还管着就再提一句"""
    by, out, cur, vib = {}, [], {}, None
    soft = []                                             # 弱音踏板管整架琴：哪一层踩着就都算踩着
    for sn in layers:
        a = None
        for n in sorted(sn, key=lambda n: n.beat):
            on = "una_corda" in _args(n.marks)
            if on and a is None:
                a = n.beat
            elif not on and a is not None:
                soft, a = [*soft, (a, n.beat)], None
        soft += [(a, 1e9)] if a is not None else []
    for n in (n for sn in layers for n in sn):
        by.setdefault(round(n.beat, 6), []).append(n)
    usual = getattr(ins, "vibrato", 0) == 2
    held = getattr(ins, "sustain", False)
    zh = getattr(ins, "name", "").split("_in_")[0] in _HU
    for b in sorted(by):
        arts = {}
        for n in by[b]:
            for a, v in _args(n.marks).items():
                arts.setdefault(a, v)
        if any(x - 1e-6 <= b < z - 1e-6 for x, z in soft):
            arts.setdefault("una_corda", [])
        sec = max(song.tm(n.beat + n.beats) - song.tm(n.beat) for n in by[b])
        want = {_LINE.get(a, a): X._tone_words(a, v, ins) for a, v in arts.items() if a in X._TONES or a == "mute"}
        plucked = "pizz" in arts or "snap_pizz" in arts
        words, was = [], vib
        for k in dict.fromkeys(["mode", "place", "mute", *cur, *want]):
            w = want.get(k)
            if w == cur.get(k) or w is None and plucked and k == "place":      # 拨弦时弓不在弦上，触弦位置等回到弓再说
                continue
            words.append(w[0] if w else cur[k][1])
            cur[k] = w
        v = arts.get("vib")
        num = [x if isinstance(x, (int, float)) else None for x in v] + [None] * 3 if v is not None else None
        depth, delay = (num[1] or 30, num[2] or 0) if num else (0, 0)
        kind = "non" if "novib" in arts or num and (depth <= 2 or delay >= max(2, .85 * sec)) else "late" if num and delay >= 1.5 and held else "wide" if num and depth >= 38 else "vib" if num else None
        if held and not plucked and (kind == "non" or sec >= .5):
            w = None
            if kind == "non":
                w = "non vib." if vib != "non" else None
            elif kind == "late":
                w = "non vib., poi vib."
            elif kind == "wide":
                w = "molto vib." if vib != "wide" else None
            elif kind == "vib" or usual:
                w = "vib. ord." if vib == "wide" else "vib." if vib == "non" or not usual and vib is None else None
                kind = "vib"
            elif vib in ("vib", "wide", "late"):                 # 平时不揉的乐器，揉过之后回到直音
                w, kind = "non vib.", "non"
            else:
                kind = vib
            words += [w] * bool(w)
            vib = kind
        if "pos. ord." in words and was == vib == "non":
            words.append("sempre non vib.")
        if words:
            out.append((by[b][0].beat, "text", ("，" if zh else ", ").join(_HU_ZH.get(w, w) if zh else w for w in words)))
    return out


def _texts(g):
    """一位演奏者的状态文字，加上各轨自己的别的文字 → [(拍, 'text', 字)]，同一处同样的字只留一个"""
    said = next((q["states"] for q in g if q.get("states")), None)
    own = said([q["sn"] for q in g if q["sn"]]) if said else []
    return own + list(dict.fromkeys(tuple(d) for q in g for d in q["text"]))


# ───────────────────────── 混音里才有的变化 ─────────────────────────
def _points(song, v):
    if not hasattr(v, "text"):
        return []
    return sorted(((b, float(x)) for w in v.text.split() for a, x in [w.rsplit("=", 1)] for b in song.pos(a)), key=lambda q: q[0])


def _mix(song, t, rows):
    """音量、滤波、送混响的突变：照谱奏听不到，要写字；MIDI 里给 CC7、CC74 → (dirs, {控制器: [(拍, 数值)]})"""
    cc, moves = {}, {}
    g = _points(song, t.gain)
    if len(g) > 1 and np.ptp([v for _, v in g]) >= 1:
        top = max(v for _, v in g)
        cc[7] = [(b, float(np.clip(100 * 10 ** ((v - top) / 40), 0, 127))) for b, v in g]
        moves["gain"] = [(b, v / 2.5) for b, v in g]
    for f in t.fx:
        if getattr(f, "name", "") == "filter" and f.p.get("type", "lp") in ("lp", "bp") and (c := _points(song, f.p.get("cutoff"))):
            cc[74] = [(b, float(np.clip(16 * np.log2(min(v, 8000) / 8000), -60, 0))) for b, v in c]
            moves["cut"] = [(b, np.log2(min(v, 12000)) / .7) for b, v in c]
    for bus, v in (t.send or {}).items():
        if s := _points(song, v):
            moves.setdefault("send", [(b, -v / 5) for b, v in s])
    if not {"cut", "send"} & set(moves) or song.idiom in LEAD_SHEET | {"ambient", "minimal"}:       # 电子与流行：谱本来就不管混音
        return [], cc, []
    jumps = {}
    for pts in moves.values():
        for (b0, u), (b1, v) in zip(pts, pts[1:]):
            if abs(v - u) >= 1 and b1 - b0 <= 4.01:
                q = jumps.setdefault(round(b0, 4), [0, b1 - b0])
                q[0] += v - u
    out, hard, ons = [], [], sorted((r[0], r[0] + r[1]) for r in rows)
    cut = moves.get("cut")
    if cut and cut[0][1] < np.log2(1500) / .7 and jumps:
        out.append((ons[0][0], "text", "远而闷，如隔一道门（混音滤波）"))
    for b, (d, w) in sorted(jumps.items()):
        if abs(d) < 1.6 or b < ons[0][0]:
            continue
        if w < .3:
            hard.append((b, d))
        held = any(a < b - 1e-6 and z > b + 1e-6 for a, z in ons)
        out.append((b, "text", ("忽然移近、转亮" if w < .3 else "渐近、渐亮") + ("，音不重起" if held else "") + "（混音）" if d > 0 else
                    ("忽然移远、转闷" if w < .3 else "渐远、渐闷") + "（混音）"))
    return out, cc, hard


# ───────────────────────── 踏板、换气 ─────────────────────────
def _pedals(song, t, onsets):
    edges = [float(x) for x in song.chb] if t.pedal == "chord" and len(song.chb) else []
    edges = sorted({*edges, *(song.barb if t.pedal != "chord" or not edges else []), song.barb[-1]})
    out = []
    for a, b in zip(edges, edges[1:]):
        i = bisect_left(onsets, a - 1e-6)
        if i < len(onsets) and onsets[i] < b - 1e-6:
            out += [(onsets[i], "ped", None), (b, "pedup", None)]
    return out


def _breaths(rows, phrases, tm):
    """乐句末尾紧接下一句、离上次停顿已有四秒时写换气号。弱起属于后面的正拍，气口退到弱起之前；连线里面不写"""
    since, slur, inside = tm(rows[0][0]), 0, []
    word = lambda r: next((str(m)[6:] for m in r[4] if str(m).startswith("lyric:")), None)
    text, split = None, []                                # 有词的：这个音之后是不是还在一个词里（音节没唱完，或一字多音）
    for r, nx in zip(rows, [*rows[1:], None]):
        text = word(r) or text
        split.append(text is not None and nx is not None and (text.endswith("-") or word(nx) is None))
    for r in rows:
        slur += sum(str(m).startswith("slur-start") for m in r[4]) - sum(str(m).startswith("slur-stop") for m in r[4])
        inside.append(slur > 0)
    for i, (r, nx) in enumerate(zip(rows, rows[1:])):
        if nx[0] - r[0] - r[1] > .2:
            since = tm(nx[0])
        if "breath" in r[4]:                              # 作者自己写了气口
            since = tm(nx[0])
            continue
        if tm(nx[0]) - since < 4 or phrases.get(round(r[0], 4)) == phrases.get(round(nx[0], 4)) or abs(r[0] + r[1] - nx[0]) > .02:
            continue
        j = i
        while j > 0 and rows[j][1] <= 1 and rows[j][1] < rows[j + 1][1] + (j < i) * 1e-3 and nx[0] - rows[j][0] <= 2.01 and abs(rows[j - 1][0] + rows[j - 1][1] - rows[j][0]) < .02:
            j -= 1
        if j < i and rows[j][1] < 1:                      # 往回找不到可以收气的长音
            continue
        if split[j]:                                      # 词当中不换气：退到弱起之前会切开一个词，就留在句末
            j = i
        if j == i and r[1] < .5 or inside[j] or split[j] or "breath" in rows[j][4]:
            continue
        rows[j][4].append("breath")
        since = tm(rows[j + 1][0])


# ───────────────────────── 一条轨 ─────────────────────────
def _plain_names(sn, song):
    """爵士流行谱取好读的拼法：和弦根音是重降、重升时连同和弦里的音一起换成同音异名，记号与音符用同一套"""
    off = lambda n, d: round(n.midi - (12 * (d // 7 + 1) + X._STEP[X._LET[d % 7]]))
    for n in sn:
        d = getattr(n, "dia", None)
        if d is None or n.p.get("drum"):
            continue
        ch = song.chord_at(n.beat)[0]
        r = getattr(ch, "root_dia", None) if ch is not None else None
        k = 0 if r is None else X._pc_name(int(r) % 7, ch.root_pc)[1]
        inside = k and any(abs((n.midi - ch.root_pc - iv + 6) % 12 - 6) < .3 for _, iv in ch.tones or ())
        if abs(k) >= 2 and (inside or abs(off(n, d)) >= 2) and abs(off(n, d + (1 if k > 0 else -1))) <= 1:
            n.dia = d + (1 if k > 0 else -1)


def _sole(song):
    """brief 的 players 里某件乐器只写了一位，这件乐器的几条单人轨就都是他奏的 → {轨名: 奏者}"""
    from .instruments import instr
    names = []
    for p in (song.brief.get("players") or ()) if isinstance(song.brief, dict) else ():
        try:
            names.append(instr(re.sub(r"[（(].*|\s*[×xX]?\s*1$", "", str(p)).strip()))
        except Exception:
            continue
    out = {}
    for x in {i.name: i for i in names}.values():
        ts = [t for t in song.tracks.values() if t.plays and getattr(t.instr, "name", None) == x.name and t.players[0] == 1 and not t.player]
        if [i.name for i in names].count(x.name) == 1 and len(ts) > 1:
            out.update({t.name: x.zh for t in ts})
    return out


def _levels(x, mates):
    """一条轨的力度文字（管风琴、羽管键琴写成音栓、键盘）→ x["dyn"]、x["dirs"]"""
    pts = x["pts"]
    dyn = _dynamics(pts, x["sn"], x["shaped"], mates)
    if x["levels"]:
        _shaped(x["sn"], x["wide"], dyn, pts)
        dyn = _tidy(dyn)
    else:
        x["reg"] = [d for d in dyn if d[1] == "dyn"], x["pulled"], x["family"] == "organ" and x["gm_program"] in (19, 20)
        dyn = _registration(*x["reg"])
    for b, d in x.get("jumps") or ():                     # 混音里忽然移近、移远：渐强渐弱到此为止，写明到了多响
        l = _at(pts, b)
        l = l and _level_name(l)
        if l and any(r[0] <= b + 1e-6 < r[0] + r[1] for r in x["measured"]):
            dyn = _tidy([e for e in dyn if e[0] != b or e[1] == "stop"] + [(b, "dyn", _step(l, 6 if d > 0 else -6))])
    x["dyn"], x["dirs"] = dyn, sorted(dyn + x["ped"] + x["text"], key=lambda d: d[0])


def song_tracks(song):
    """Song → (tracks, meta, 说明)。每条轨带着演奏（notes）、谱面音（measured）和写在谱上的力度文字（dirs）"""
    from . import render as R
    from .instruments import swap_gm
    song.build()
    tracks, say, skipped = [], [], set()
    who = {t.name: k for k, ts in song.people().items() for t in ts}
    who = {**_sole(song), **who}
    for t in song.tracks.values():
        _, notes = R.performed(song, t)
        trigger = getattr(t.source, "trigger", False)
        if song.a4 != 440 and not t.drums and not trigger:                 # 标准音高写进主调音，音符号照谱面
            for n in notes:
                n.pitch = np.column_stack([n.pitch[:, 0], n.pitch[:, 1] - 12 * np.log2(song.a4 / 440)])
        w = copy.copy(t)                                  # 谱面写的是记谱时值：不带踏板的延长，不带整轨的提前错后
        w.pedal, w.late = None, 0
        sn = w.snotes()
        if not sn:
            continue
        loops = [n for n in sn if "free" in n.p]
        sn = [n for n in sn if "free" not in n.p]
        for n in sn:                                      # 个别音的 {late} 也退回谱面位置：小节头加小节内拍位
            i = song._bar(n.beat)
            n.beat = min((song.barb[k] + n.bar_beat for k in (i - 1, i, i + 1) if 0 <= k < song.nbars), key=lambda b: abs(b - n.beat))
        _to_grid(song, [n for n in sn if n.p.get("loose")])
        sn += _once(song, t, loops)
        idiom = t.idiom or song.idiom
        drums, ins, hit, noise, zh = t.drums, t.instr, None, False, getattr(t.instr, "zh", None)
        prog = getattr(t.source, "prog", None)
        prog = getattr(ins, "gm", None) if prog is None else prog
        if drums:
            prog = _KIT_PROG.get(getattr(t.source, "name", ""), 0)
        elif not isinstance(prog, int):
            prog, oct_, hit, zh, noise = _timbre(t.source, t.role)
            if hit is not None:
                drums = True
                for n in sn:
                    n.midi, n.dia, n.p = float(hit), None, {**n.p, "drum": "hit"}
                for n in notes:
                    n.pitch = curve(float(hit))
            elif oct_:
                for n in sn:
                    n.midi, n.dia = n.midi + oct_, None if n.dia is None else n.dia + 7 * oct_ // 12
                for n in notes:
                    n.pitch = n.pitch + [0, oct_]
        for n in sn:                                      # 泛音写的是按弦的音，印响出来的音加小圆圈：照谱找得到音，不会读成那根空弦
            if "harmonic" in (got := _args(n.marks)) and not drums:
                k = int((got["harmonic"] or [2])[0])
                n.midi, n.dia = n.midi + round(12 * np.log2(k)), None if n.dia is None else n.dia + {2: 7, 3: 11, 4: 14, 5: 16, 6: 18, 7: 20, 8: 21}.get(k, 7)
        fam, touch = getattr(ins, "family", None), getattr(ins, "touch", True)
        if any(n.p.get("stops") for n in notes):          # 十六尺音栓低八度响：MIDI 里也有那一层
            notes = [q for n in notes for q in _ranks(n)]
        if idiom in LEAD_SHEET:
            _plain_names(sn, song)
        onsets = sorted({n.beat for n in sn})
        steps = not touch and not drums
        shaped = bool(getattr(ins, "shape", False)) or any("line" in n.p for n in sn)
        pts = t.written(steps=steps)
        wide = {m[0] for a in [t.art, *(p["art"] for p in t.plays)] if a for m in t._arts(a)}
        for n in sn:                                      # 单独加重的音：比这里的力度高出一截，谱上给重音记号；鼓的轻击写括号
            l = _at(pts, n.beat)
            loud, soft = (n.vel >= l * 1.22 + .03, n.vel <= l * .5) if l and drums else (l and n.vel >= l + .2, False)
            if (loud or soft) and not set(_args(n.marks)) & {"accent", "marcato", "sfz", "fp", "ghost"}:
                n.marks = [*n.marks, ("accent" if loud else "ghost", [])]
        if drums:
            keyed = _drum_keys(song, t, sn, hit, zh)
        if fam in ("keys", "harpsichord") and t.pedal and t.role in ("lead", "voice") and idiom in ("romantic", "classical", "film", "minimal", "ambient", "modal") \
                and not any(n.slur or set(_args(n.marks)) & {"stacc", "staccatissimo", "portato", "legato"} for n in sn):
            for n in sn:                                  # 踏板连着的键盘旋律：按作者分的乐句画连线
                n.marks = [*n.marks, ("legato", [])]
        tune = song.tune if song.tuning else None
        spell = lambda ns, lost: X.from_snotes(ns, lambda b: song.chord_at(b)[0], lost, lambda b: song.tm(b), wide, tune)
        m = spell(sn, skipped)
        pulled = [(n.beat, n.p["stops"]) for n in sn if n.p.get("stops")]
        x = dict(name=t.name, id=t.name, zh=zh, gm_program=prog, drums=drums, notes=notes, measured=m, inst=ins, role=t.role, family=fam, idiom=idiom, player=who.get(t.name) or t.player, label_=t.label,
                 count=int(t.players[0]), swap=(lambda n, i=ins: swap_gm(i, getattr(n, "art", None))), synth=ins is None and not t.drums, kit=getattr(t.source, "name", "") if t.drums else "",
                 levels=touch, pts=pts, wide=wide, note={}, shaped=shaped, pulled=pulled, voice=fam in ("voice", "choir") or t.role == "voice" and ins is None, sn=sn, noise=noise, dyn=[], ped=[], text=[], states=None if drums else lambda layers, i=ins: _states(song, layers, i))
        lay = sorted({getattr(n, "voice", 0) for n in sn})
        if len(lay) > 1 and not drums:                    # 一轨两个声部：分手、分声部时照作者分的来
            x["layers"] = [spell([n for n in sn if n.voice == v], None) for v in lay]
        if loops:
            x["text"] += _loop_words(song, t)
        x["text"] += [(b, "text", w) for where, w, who in song._texts if who == t.name for b in song.pos(where)]
        x["written"] = [] if drums else sorted((song.tm(n.beat), song.tm(n.beat + n.beats), float(n.midi)) for n in sn)
        if "swell" in wide and not drums and (b := next((r[0] for r in m if r[1] >= 2), None)) is not None:
            x["text"].append((b, "text", "长音自然起伏"))
        if "strum" in wide and fam == "plucked" and m:
            x["text"].append((m[0][0], "text", "扫弦" if idiom == "chinese" else "strum"))
        words, x["cc"], x["jumps"] = _mix(song, t, m)
        x["text"] += words
        if drums:
            _drum_info(x, sn, hit, zh, keyed)
        else:
            tr = getattr(ins, "transpose", None)
            x["transpose"] = X.interval(tr) if tr is not None and np.any(tr) else (0, 0)
            if t.pedal:
                x["ped"] = _pedals(song, t, onsets)
            if fam in ("winds", "brass", "voice") or x["voice"]:
                _breaths(m, {round(n.beat, 4): n.phrase[0] for n in sn if n.stack == 0}, song.tm)
            _clef_info(x, sn)
        if x["synth"] and t.role not in ("chords", "arp"):
            x["staves"] = ()                              # 合成器的单条线不写大谱表
        tracks.append(x)
    if not tracks:
        raise X.ExportError("整首没有一个音，没有东西可以导出")
    if re.search(r"联弹|双钢琴|两架|four.?hand|two pianos", str(song.brief), re.I):
        for x in tracks:
            x["two_pianos"] = True
    for x in tracks:
        _levels(x, [(y["pts"], y["sn"]) for y in tracks if y is not x and _player(y) == _player(x)])
    _names(tracks, song.idiom)
    keys = [x["key"] for x in tracks]
    for x in tracks:                                      # MIDI 一轨一条：同一人的几轨名字后面带上作者的轨名
        x["label"] = x["name"]
        if keys.count(x["key"]) > 1 and not _cjk(str(x["id"])):
            x["name"] = f"{x['label']} {x['id']}"
    for i, (j, foot) in _registers(tracks).items():       # 管风琴的低八度音栓：MIDI 里也是管风琴，不是贝斯
        tracks[i].update(gm_program=tracks[j]["gm_program"], name=f"{tracks[j]['label']} {foot}")
    lost = skipped - {""}
    if lost:
        say.append(f"（这些演奏法五线谱没有通用记号，只在声音和 MIDI 里：{' '.join(sorted(lost))}）")
    return tracks, _meta(song, tracks), say


_CONCERT = {"tenor_sax": ("G2-8",), "baritone_sax": ("F4",), "bass_clarinet": ("F4",), "french_horn": ("G2", "F4"), "euphonium": ("F4",), "bass_flute": ("G2",), "contrabassoon": ("F4",)}
_OWN_CLEF = {"sitar": ("G2-8",), "sheng": ("G2",), "zhongyin_sheng": ("G2-8", "G2"), "reed_organ": ("G2", "F4"), "harmonica": ("G2",), "sho": ("G2",), "dulcimer": ("G2",), "yangqin": ("G2",), "pipa": ("G2",), "shamisen": ("G2",), "sanxian": ("G2-8",), "sarod": ("G2-8",), "oud": ("G2-8",), "tanpura": ("F4",), "banjo": ("G2-8",), "guqin": ("F4", "G2"), "bass_trombone": ("F4",), "tuba": ("F4",),
             "sarangi": ("G2-8",), "duduk": ("G2",), "mbira": ("G2-8",), "slenthem": ("F4",), "gong_ageng": ("F4",), "kempul": ("F4",), "euphonium": ("F4",)}


def _clef_info(x, sn):
    """谱号合乐器也合流派：爵士、拉丁、流行的长号只用低音谱号；实音总谱里低音移调乐器用低音谱号"""
    n = getattr(x["inst"], "name", "").split("_in_")[0]
    mid = float(np.mean([s.midi for s in sn]))
    if x["voice"]:
        x["clefs"] = ("G2",) if mid >= 60 else ("G2-8",) if mid >= 52 else ("F4",)
    elif n in _OWN_CLEF:
        x["clefs"] = _OWN_CLEF[n]
    elif n == "trombone" and x["idiom"] in LEAD_SHEET:
        x["clefs"] = ("F4",)
    elif x["synth"]:
        x["clefs"] = ("F4-8",) if mid < 38 else ("F4",) if mid < 54 else ("G2",) if mid < 84 else ("G2+8",)
    if n in _CONCERT:
        x["concert_clefs"] = _CONCERT[n]


# ───────────────────────── 打击乐 ─────────────────────────
_FAMILY = (("conga", "康加鼓"), ("bongo", "邦戈鼓"), ("timbale", "廷巴鼓"), ("cascara", "廷巴鼓"), ("mambo", "曼波铃"), ("tabla", "塔布拉"), ("baya", "塔布拉"), ("darbuka", "达布卡"), ("djembe", "金贝鼓"),
           ("surdo", "苏尔多鼓"), ("agogo", "阿哥哥铃"), ("guiro", "刮瓜"), ("cajon", "箱鼓"), ("woodblock", "木鱼块"), ("triangle", "三角铁"), ("dhol", "多尔鼓"), ("tanggu", "堂鼓"), ("tambora", "坦波拉鼓"),
           ("grancassa", "大鼓"), ("gran_cassa", "大鼓"), ("framedrum", "框鼓"), ("slitdrum", "裂缝鼓"), ("brush", "架子鼓"))
_KIT_LANE = {"kick", "kick2", "kick808", "kick909", "snare", "snare2", "snare808", "snare909", "rim", "hat", "pedalhat", "openhat", "ride", "ridebell", "ride2", "crash", "crash2", "splash", "china", "tom1", "tom2",
             "tom3", "floor", "clap", "snap"}


def _canon(k):
    from .patterns import drum
    try:
        return drum(k)
    except Exception:
        return k


def _drum_keys(song, t, sn, hit, zh):
    """每个音打的是哪一件 → {谱面键号: (鼓件, 名字, GM 键号)}。GM 里几件鼓共用一个键号（康加闷音与拍击），谱面键号加 128 的倍数分开"""
    from .patterns import DRUMS
    if hit is not None:
        return {hit: ("", zh, hit)}
    used = {_canon(n.p.get("drum")) for n in sn}
    latin = any(k.startswith(("timbale", "cascara")) for k in used)          # 廷巴手架上的铃是曼波铃，不是阿哥哥铃
    swap = {k: ("mambo_bell", "曼波铃", 56) for k in used if latin and k.startswith("agogo")}
    if getattr(t.source, "name", "") == "orchestra":
        swap.update({k: ("grancassa", "大鼓", 36) for k in used if k in ("kick", "kick2")})
    out = {}
    for n in sn:
        k = _canon(n.p.get("drum"))
        lane, z, g = swap.get(k) or (k, DRUMS[k].zh if k in DRUMS else k, int(round(n.midi)))
        same = list(dict.fromkeys([d for d in DRUMS if DRUMS[d].gm == g and d == _canon(d)] + [l for l, _, q in out.values() if q == g and l not in DRUMS] + [lane]))      # 自己起名的件接在后面，一件一个号
        key = next((q for q, v in out.items() if v[0] == lane), g + 128 * same.index(lane))
        out[key] = (lane, z, g)
        n.p = {**n.p, "as": key, "lane": lane}
    return out


def _drum_info(x, sn, hit, zh, keyed):
    """鼓件名、MIDI 键号、这一行叫什么"""
    from .patterns import DRUMS
    x["drum_names"], x["drum_lanes"], x["zh"] = {k: z for k, (_, z, _) in keyed.items()}, {k: l for k, (l, _, _) in keyed.items()}, zh
    if hit is not None:
        return
    lanes = {}
    swap = {k: (z, g) for k, z, g in keyed.values()}
    for n in sn:
        lanes[n.p["lane"]] = lanes.get(n.p["lane"], 0) + 1
    moved = {int(round(n.midi)): swap[n.p["lane"]][1] for n in sn if int(round(n.midi)) != swap[n.p["lane"]][1]}
    for n in x["notes"] if moved else ():
        k = int(round(n.pitch[0, 1]))
        if k in moved:
            n.pitch = curve(float(moved[k]))
    x["fill"] = True
    fam = {}
    for k, c in lanes.items():
        z = "大鼓" if k == "grancassa" else next((z for p, z in _FAMILY if k.startswith(p)), "" if k in _KIT_LANE else DRUMS[k].zh if k in DRUMS else str(k))
        fam[z] = fam.get(z, 0) + c
    pieces = [k for k in lanes if k in _KIT_LANE]
    if "廷巴鼓" in fam or "架子鼓" in fam and pieces:      # 廷巴手自己踩的底鼓、打的军鼓和镲都在同一行
        fam.pop("", None)
    if "" in fam:
        fam.pop("")
        solo = set(pieces)
        elec = x["kit"] in ("808", "909", "techno", "electronic", "dance")
        z = DRUMS[pieces[0]].zh if len(solo) == 1 else "踩镲" if solo <= {"hat", "openhat", "pedalhat"} else "鼓机" if elec else "架子鼓"
        fam = {z: 1, **fam} if len(fam) < 3 else {"打击乐": 1}
    if "廷巴鼓" in fam:
        fam = {"廷巴鼓": 1}
    x["zh"] = "、".join(fam) if len(fam) <= 2 else "打击乐"

# ───────────────────────── 名字与次序 ─────────────────────────
_VN = r"(?:v|vn|vln|vl|viol|violin|violins|小提琴|小提)"
_STRINGS = ((rf"^{_VN}[_\s]?(?:1|i|one)$|^(?:1st|first|第一|一)[_\s]?{_VN}$", "第一小提琴"), (rf"^{_VN}[_\s]?(?:2|ii|two)$|^(?:2nd|second|第二|二)[_\s]?{_VN}$", "第二小提琴"),
            (rf"^{_VN}s?$", "小提琴"), (r"^(?:va|vla|vlas|viola|violas|中提琴?)\d?$", "中提琴"), (r"^(?:vc|vcl|vlc|vcs|ce|celli|cello|cellos|大提琴?)\d?$", "大提琴"),
            (r"^(?:cb|db|kb|bass|basses|contrabass|double_?bass|低音提琴|低提)\d?$", "低音提琴"))
_ABBR = {"合唱女高": "女高", "合唱女低": "女低", "合唱男高": "男高", "合唱男低": "男低", "流行女声": "女声", "流行男声": "男声", "第一小提琴": "一提", "第二小提琴": "二提", "中提琴": "中提", "大提琴": "大提", "低音提琴": "低提", "独奏大提琴": "独大提", "独奏小提琴": "独小提", "独奏中提琴": "独中提", "单簧管": "单簧", "双簧管": "双簧",
         "低音单簧管": "低单簧", "英国管": "英管", "次中音萨克斯": "次中萨", "中音萨克斯": "中萨", "高音萨克斯": "高萨", "上低音萨克斯": "低萨", "定音鼓": "定音", "低音长号": "低长号", "电贝斯": "贝斯", "管风琴": "管风琴",
         "廷巴鼓": "廷巴", "康加鼓": "康加", "邦戈鼓": "邦戈", "塔布拉": "塔布拉", "西塔尔": "西塔尔", "坦布拉": "坦布拉", "架子鼓": "鼓", "合成主音": "主音", "合成贝斯": "贝斯", "合成和弦": "和弦", "合成铺底": "铺底"}
_ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI"]
_cjk = lambda s: bool(re.search(r"[一-鿿]", s or ""))
_NO = r"(?:\d+|(?<![A-Za-z])[IVX]+|[一二三四五六七八九十]+|[甲乙丙丁])"
_NUMBERED = re.compile(rf"^(.*?[^\s\d一二三四五六七八九十甲乙丙丁、–])(\s*)({_NO}(?:\s*[、，,/&–—~-]\s*{_NO})*)$")      # 名字末尾的编号：长笛 2、3，中音萨克斯二，Violin II


def _short(name):
    """第二页起印的缩写：乐器名缩短，末尾的编号一个不丢，同类乐器才分得清是第几部"""
    name = re.sub(r"（.*?）|\(.*?\)", "", name).strip() or name
    m = _NUMBERED.match(name)
    stem, tail = (m[1], m[2] + (m[3] if _cjk(m[3]) else m[3].replace("、", ","))) if m else (name, "")
    stem = stem.split("、")[0]                             # 一个人兼几件的，写头一件
    if not _cjk(stem):                                    # 西文：每个词留四个字母
        return (stem if len(stem) <= 8 else " ".join(w if len(w) <= 5 else w[:4] + "." for w in stem.split())) + tail
    if stem not in _ABBR and len(stem) > 4:
        for k in sorted([*_ABBR, "小提琴", "萨克斯"], key=len, reverse=True):
            if len(k) > 2 and k in stem:
                stem = stem.replace(k, {"小提琴": "小提", "萨克斯": "萨"}.get(k) or _ABBR[k])
                break
    return _ABBR.get(stem, stem[:6]) + tail


def _names(tracks, idiom):
    """中文总谱的叫法：第一小提琴、独奏大提琴、小号 II、圆号 I–IV……"""
    strings = lambda x: x["family"] == "bowed" and (x["gm_program"] in (40, 41, 42, 43, 48, 49, 44) and getattr(x["inst"], "bank", 0) == 0) and getattr(x["inst"], "real", True)
    base = {}
    for i, x in enumerate(tracks):
        ident, z = str(x["id"]).strip(), x["zh"]
        if _cjk(ident):
            base[i] = ident if not z or z in ident or x["drums"] or x["family"] in ("voice", "choir") else f"{ident}（{z}）"
            continue
        if strings(x):
            hit = next((n for r, n in _STRINGS if re.match(r, ident.lower())), None)
            group = getattr(x["inst"], "section", False)
            own = {40: "小提琴", 41: "中提琴", 42: "大提琴", 43: "低音提琴"}.get(x["gm_program"])
            z = (hit if hit and (group or own and own in hit) else own) or "弦乐"
        if x["role"] == "voice" and z in ("合唱啊", "合唱呜") and x["idiom"] in LEAD_SHEET:
            z = "人声"
        base[i] = z or ident
    for i, x in enumerate(tracks):                        # 弦乐群的一轨按名字认出是哪个声部，谱号、移调也跟着那个声部
        g = next((c for w, c in (("小提琴", ("G2",)), ("中提琴", ("C3", "G2")), ("大提琴", ("F4", "C4", "G2")), ("低音提琴", ("F4",))) if base[i].endswith(w)), None)
        if strings(x) and g:
            x["clefs"] = g
            if g == ("F4",):
                x["transpose"] = (-7, -12)
    many = {n for i, n in base.items() if strings(tracks[i]) and (getattr(tracks[i]["inst"], "section", False) or tracks[i]["count"] > 1)}
    for i, x in enumerate(tracks):                        # 有大提琴组时，单独一把的写“独奏”
        if strings(x) and x["count"] == 1 and not getattr(x["inst"], "section", False) and base[i] in {"小提琴", "中提琴", "大提琴", "低音提琴"} and any(base[i] in n for n in many):
            base[i] = "独奏" + base[i]
    if sum(n == "小提琴" for n in base.values()) > 1:       # 没编号的几把小提琴，按出现次序
        for k, i in enumerate([i for i, n in base.items() if n == "小提琴"], 1):
            base[i] = f"第{'一二三四五六七八'[min(k, 8) - 1]}小提琴"
    for x in tracks:
        x["key"] = _player(x)
    alone = [x["key"] for x in tracks]
    for i, x in enumerate(tracks):                        # 奏者有中文名、又不止一轨：分部就叫这个名字
        if x["player"] and _cjk(x["player"]) and alone.count(x["key"]) > 1 and (x["drums"] or x["zh"] in x["player"] or x["player"] in (x["zh"] or "")):
            base[i] = x["player"]
    mine = {x["key"]: x["label_"] for x in reversed(tracks) if x["label_"]}
    for i, x in enumerate(tracks):                        # 作者自己起的分部名（label=）照印；鼓件名里原来的鼓名去掉
        if x["key"] in mine:
            if x["drums"]:
                x["drum_names"] = {k: z.removeprefix(x["zh"] or "") or z for k, z in x["drum_names"].items()}
            base[i] = mine[x["key"]]
    seen = {}
    for i, n in base.items():
        seen.setdefault(n, []).append(i)
    for i, x in enumerate(tracks):
        n, same = base[i], seen[base[i]]
        x["base"] = n
        peers = list(dict.fromkeys(tracks[j]["key"] for j in same))
        k, c = peers.index(x["key"]) + 1, x["count"]
        no = ""
        if x["family"] in ("winds", "brass") and c > 1 and not _NUMBERED.match(n):      # 几支同度的管乐：圆号 I–IV；作者自己写了“圆号 2、4”的不再编号
            a = sum(tracks[j]["count"] for j in same if j < i)
            no = f" {_ROMAN[min(a + 1, 16)]}{'、' if c == 2 else '–'}{_ROMAN[min(a + c, 16)]}"
        elif len(peers) > 1:
            no = f" {_ROMAN[min(k, 16)]}"
        n += no
        x["name"] = n + (f"（{c} 人）" if c > 1 and x["family"] not in ("winds", "brass") else "")
        x["abbr"] = _short(base[i]) + (no.replace("、", ",") if len(peers) > 1 else "")
        if c > 1 and x["family"] in ("winds", "brass"):    # 几个人共用一行：一开头、分成两音之后、歇过一小节之后，单音都写明几个人吹
            bar, end, split = 4.0, None, True
            for r in x["measured"]:
                bar = getattr(next((s.meter for s in x["sn"] if abs(s.beat - r[0]) < 1e-6 and s.meter), None), "bar", bar)
                if len(r[2]) == 1 and (split or r[0] - end >= bar - 1e-6):
                    x["text"].append((r[0], "text", f"a {c}"))
                split, end = len(r[2]) > 1, r[0] + r[1]
            x["dirs"] = sorted(x["dyn"] + x["ped"] + x["text"], key=lambda d: d[0])


_KEYS = {"keys", "harpsichord", "organ", "bellows"}


def _player(x):
    """同一位演奏者的各条轨得到同一个键。写了 player 就照写的；没写时，一架键盘乐器（或竖琴、筝）拆成的几条轨算一个人"""
    ins, ident = x["inst"], str(x["id"]).lower()
    n = getattr(ins, "name", None)
    if x["player"]:
        return ("人", str(x["player"]), "鼓" if x["drums"] else n or "合成")
    two = n and (x["family"] in _KEYS and getattr(ins, "poly", 0) != 1 or n in ("harp", "celesta", "guzheng", "koto", "konghou"))
    if two and not x.get("two_pianos") and not re.search(r"(?:pf|pno|piano|org|organ|harp|hp|key|keys|ep|rhodes|钢琴|琴)[_\s]?\d$", ident):
        return ("键", n, "")
    return ("轨", x["id"], "")


_WOOD = [72, 73, 74, 75, 79, 78, 77, 111, 68, 69, 71, 70, 64, 65, 66, 67]
_BRASS = [60, 56, 59, 57, 58, 61]


def _rank(x, kind, i):
    """总谱里排第几：管弦乐按木管、铜管、打击、键盘、人声、独奏、弦乐；室内乐钢琴在最下；乐队节奏组在下；民族与世界音乐主奏在上"""
    f, g, n = x["family"], x["gm_program"], getattr(x["inst"], "name", "") or ""
    sub = float(-np.mean([s.midi for s in x["sn"]])) / 1000 if not x["drums"] else 0
    lead = x["role"] in ("lead", "voice")
    if x["drums"]:
        c = "鼓" if any(w in x["base"] for w in ("架子鼓", "鼓机", "底鼓", "踩镲", "廷巴")) else "打"
    else:
        c = {"winds": "木", "brass": "铜", "timpani": "定", "mallet": "槌", "keys": "键", "harpsichord": "键", "organ": "键", "bellows": "键", "voice": "声", "choir": "声", "bowed": "弦", "plucked": "拨", "bass": "低"}.get(f, "合")
        c = "琴" if n in ("harp", "konghou") else "键" if n == "celesta" else "合低" if c == "合" and x["role"] == "bass" else c
    if c == "木":
        sub += _WOOD.index(g) + (.5 if n in ("alto_flute", "bass_clarinet", "contrabassoon") else 0) if g in _WOOD else 20
    if c == "铜":
        sub += _BRASS.index(g) + (.5 if n in ("bass_trombone", "euphonium") else 0) if g in _BRASS else 20
    if c == "弦":
        sub += next((k for k, w in enumerate(("第一小", "第二小", "小提琴", "中提琴", "大提琴", "低音提琴")) if w in x["base"]), 9)
    if kind == "管弦":
        o = dict(木=0, 铜=1, 定=2, 打=3, 鼓=3, 槌=4, 琴=5, 键=6, 合=6, 拨=6, 声=7, 弦=9, 低=9.5, 合低=9.5)
        return (8 if x["base"].startswith("独奏") else o[c], sub, i)
    if kind == "乐队":
        o = dict(声=0, 木=1, 铜=2, 弦=3, 合=4 if lead else 5.5, 拨=4.5, 琴=4.6, 槌=4.7, 键=5, 低=7, 合低=7, 定=8, 打=8, 鼓=9)
        return (o[c] + (6 if x["noise"] else 0), sub, i)
    if kind == "民族":
        big = x.get("big")
        o = dict(木=0, 拨=1, 琴=1, 槌=1, 键=1.5, 打=2, 鼓=2, 定=2, 声=2.5, 弦=3, 铜=.5, 低=4, 合=3.5, 合低=4) if big else dict(声=0, 木=.5, 铜=.6, 弦=1, 拨=2, 琴=2, 槌=2, 键=2.5, 合=3, 低=4, 合低=4, 打=5, 鼓=5, 定=5)
        return (-1 if lead and not big and x["base"] != "" and c != "打" else o[c], sub, i)
    if kind == "世界":
        return (0 if lead else 3 if n == "tanpura" or x["role"] in ("pad", "bass") else 2 if x["drums"] else 1, 0, i)
    o = dict(木=0, 铜=1, 定=2, 打=2, 鼓=2, 槌=2.5, 声=3, 弦=4, 拨=5, 琴=6, 键=7, 合=7.5, 低=8, 合低=8)
    return (o[c], sub, i)


def _kind(tracks, idiom):
    if idiom in LEAD_SHEET:
        return "乐队"
    if idiom == "chinese":
        big = len(tracks) > 7
        for x in tracks:
            x["big"] = big
        return "民族"
    if idiom in _WORLD:
        return "世界"
    return "管弦" if any(x["family"] == "bowed" and (x["count"] > 1 or getattr(x["inst"], "section", False)) for x in tracks) else "室内"


# ───────────────────────── 一位演奏者的几条轨 → 一个分部 ─────────────────────────
_PITCH_NO = lambda p: X.midi_of(p) if isinstance(p, str) else float(p)
_lines = lambda m, s: max(0, (63 - m) / 3.4) + max(0, (m - 82) / 3.4) if s == 1 else max(0, (m - 61) / 3.4) + max(0, (38 - m) / 3.4)


def _hands(layers, fixed, strict=False, solo=(), bars=(), pedal=False):
    """各层的每个音归哪只手 → 每层一串 1（上、右手）| 2（下、左手）| (k,)（一只手张不开：从低往高数第 k 个音起归右手）。layers: [[(起, 止, [音高], 作者指定的手|None)]]，起止是写下的时值。
    几层一起排：逐个起音枚举各种分法，一只手同时按着的不超过大九度，按着的音不换手，加线少。旋律一口气唱下来的（中间没歇满一拍）留在一行，除非那只手真的弹不到。
    strict：没有踏板替手指留音的（管风琴、羽管键琴），按着的音也算在这只手里；有踏板的，左手的低音可以交给踏板，右手按着的旋律不行"""
    heads = {round(b, 4) for b in bars}
    evs, told = {}, {(i, k): h for i, L in enumerate(layers) for k, (_, _, _, h) in enumerate(L) if h}
    for i, L in enumerate(layers):
        for k, (s, e, ps, _) in enumerate(L):
            evs.setdefault(round(s, 5), []).append((i, k, e, sorted(ps)))
    wide = lambda sp, hard: 0 if sp <= 14 else 60 + 10 * (sp - 14) + 340 * (sp > 16) if hard else 8 if sp <= 16 else 10 + 1.5 * (sp - 16) if pedal else 20 * (sp - 15)      # 钢琴的十度可以琶开；踩着踏板，更宽的先放低音再上去
    beam = {((0,) * len(layers), ()): (0.0, None)}        # (各层上一个音在哪只手, 还按着的 (止, 低, 高, 手, 层)) → (代价, 来路)
    ends = [None] * len(layers)
    for s in sorted(evs):
        new, now = evs[s], {}
        picks = [[]]
        for i, k, e, ps in new:
            if (i, k) in told:
                can = [told[i, k]]
            elif len(ps) > 1 and ps[-1] - ps[0] > 14:     # 张不开的和弦分给两手，在最宽的空处断开
                cut = min(range(1, len(ps)), key=lambda c: (max(ps[c - 1] - ps[0], ps[-1] - ps[c]), abs(ps[c] - 60)))
                can = [(cut,)]
            else:
                can = [fixed[i]] if i in fixed else [1, 2]
            picks = [p + [h] for p in picks for h in can]
        for (last, held), (c0, link) in beam.items():
            held = [q for q in held if q[0] > s + 1e-3]
            for p in picks:
                c, on, seat = c0, list(held), list(last)
                for (i, k, e, ps), h in zip(new, p):
                    if isinstance(h, tuple):
                        on += [(e, ps[0], ps[h[0] - 1], 2, i, s), (e, ps[h[0]], ps[-1], 1, i, s)]
                        continue
                    c += sum(v if v < 1.5 else v * v * 1.2 - 1.2 for v in (_lines(x, h) for x in ps)) / len(ps) ** .5
                    if last[i] and last[i] != h:          # 旋律少换行；和弦、织体哪只手顺手就归哪只
                        gap = s - ends[i]
                        c += (1.2 + 3 * (not on) if gap >= 1 else 30 + (0 if round(s, 4) in heads else 4 if s % 1 < 1e-6 else 9)) if i in solo else .8 if gap > .2 or s % 1 < 1e-6 else 2.5
                    seat[i] = h
                    on.append((e, ps[0], ps[-1], h, i, s))
                lohi = {}
                for h in (1, 2):
                    H = [q for q in on if q[3] == h]
                    fresh = [q for q in H if q[5] == s]
                    if H:
                        lohi[h] = min(q[1] for q in H), max(q[2] for q in H)
                    if not fresh:
                        continue
                    c += wide(max(q[2] for q in fresh) - min(q[1] for q in fresh), strict)
                    if len(fresh) < len(H):
                        c += wide(lohi[h][1] - lohi[h][0], True) if strict else (.1 if pedal and h == 2 else 1.2) * max(0, lohi[h][1] - lohi[h][0] - 14)
                    n = len({q[4] for q in H})
                    c += 1.5 * max(0, n - 2) + .8 * (n > 1 and not any(q[3] != h for q in on))
                if len(lohi) == 2 and lohi[1][0] < lohi[2][1]:
                    c += 4 if strict else 1
                key = tuple(seat), tuple(sorted(on))
                if key not in now or c < now[key][0]:
                    now[key] = (c, (link, [(i, k, h) for (i, k, _, _), h in zip(new, p)]))
        beam = dict(sorted(now.items(), key=lambda q: q[1][0])[:28])
        for i, k, e, _ in new:
            ends[i] = max(ends[i] or 0, e)
    out, link = [[1] * len(L) for L in layers], min(beam.values(), key=lambda q: q[0])[1]
    while link:
        link, got = link
        for i, k, h in got:
            out[i][k] = h
    return out


def _lay(rows, bars, tied, lines, bass):
    """一行谱里的各层分声部，按小节分段（音跨过小节线的几小节算一段）。一条旋律线始终自己一个声部、自己的符干和休止，不和别的线、不和低音并成和弦；
    和弦、织体层整段都与别的层同起同止、力度相同的并成和弦，互不重叠的接成一个声部。最高的 1（符干朝上），两个声部时低的是 2，三个是 1 3 4。
    rows: [dict(s, e, ps, m, layer, …)]；tied(甲层, 乙层, 段) 两层能不能并；lines：哪些层是旋律、对位（在这一段里始终单音才算），bass：哪些层是低音 → (rows, {声部: [(起, 止)]} 不印休止的空隙)"""
    rows.sort(key=lambda r: (r["s"], -max(r["m"])))
    spans, end = [], None
    for r in rows:
        a, z = bars[bisect_right(bars, r["s"] + 1e-6) - 1], bars[min(bisect_left(bars, r["e"] - 1e-6), len(bars) - 1)]
        if spans and a < spans[-1][1] - 1e-6:
            spans[-1][1] = max(spans[-1][1], z)
            spans[-1][2].append(r)
        else:
            spans.append([a, z, [r]])
    out, lanes_of = [], []
    for a, z, g in spans:
        one, moved = {}, {}
        by = {}
        for r in g:
            by.setdefault(r["layer"], []).append(r)
        key = lambda r: (round(r["s"], 4), round(r["e"], 4))
        single = {i for i, rs in by.items() if all(len(r["m"]) == 1 for r in rs) and all(q["s"] >= p["e"] - 2e-3 for p, q in zip(rs, rs[1:]))}
        solo = single & (lines | bass)
        at = {i: {key(r): r["m"][0] for r in by[i]} for i in single}
        within = lambda i, j: {key(r) for r in by[i]} <= {key(r) for r in by[j]}
        echo = lambda i, j: i in at and j in at and within(i, j) and all((m - at[j][k]) % 12 == 0 for k, m in at[i].items())      # 整段八度重叠的两层是一条线加厚
        alone = lambda i, j: i != j and bool({i, j} & solo) and {i, j} <= solo | bass and not echo(i, j) and not echo(j, i)
        into = {}                                         # 整层并进哪一层；只有几个音凑巧同起同止的不并，免得一层音忽而在这个声部忽而在那个
        for j in sorted(by, key=lambda j: (j in lines, j in bass)):
            i = next((i for i in sorted(by, key=lambda i: (i not in lines, i)) if i != j and i not in into and j not in into.values() and within(j, i) and not alone(i, j) and tied(i, j, a, z)), None)
            if i is not None:
                into[j] = i
        for r in sorted(g, key=lambda r: r["layer"] in into):
            home = into.get(r["layer"], r["layer"])
            q = next((q for q in one.get(key(r), ()) if q["layer"] == home), None)
            if q is None:
                one.setdefault(key(r), []).append(r)
                continue
            add = [k for k, m in enumerate(r["m"]) if m not in q["m"]]
            for w in ("ps", "m", "src"):
                q[w] = q[w] + [r[w][k] for k in add]
            q["marks"] = q["marks"] + [m for m in r["marks"] if m not in q["marks"] and (not str(m).startswith("slur") or r["layer"] == q["layer"])]
            q["vel"] = max(q["vel"], r["vel"])
            q.setdefault("also", set()).add(r["layer"])
            moved.setdefault(r["layer"], []).append((r["s"], r["e"]))
        lanes = []
        free = lambda A, B: all(q["e"] <= r["s"] + 2e-3 or q["s"] >= r["e"] - 2e-3 for q in A for r in B)
        for r in sorted((r for q in one.values() for r in q), key=lambda r: (r["s"], -max(r["m"]))):
            lane = next((l for l in lanes if l["of"] == {r["layer"]} and free(l["rs"], [r])), None)
            if lane:
                lane["rs"].append(r)
            else:
                lanes.append(dict(of={r["layer"]}, rs=[r]))
        high = lambda l: -np.mean([p for r in l["rs"] for p in r["m"]])
        lanes.sort(key=high)
        for tough in (False, True):                       # 互不重叠的层接成一条；声部多到写不下时不再挑剔
            i = 0
            while i < len(lanes) - 1:
                for j in range(i + 1, len(lanes)):
                    A, B = lanes[i], lanes[j]
                    if (not tough or len(lanes) > 4) and free(A["rs"], B["rs"]) and (tough or not any(alone(x, y) for x in A["of"] for y in B["of"]) and all(tied(x, y, a, z) for x in A["of"] for y in B["of"])):
                        A["rs"], A["of"] = A["rs"] + B["rs"], A["of"] | B["of"]
                        lanes.pop(j)
                        break
                else:
                    i += 1
        lanes.sort(key=high)
        num = {1: [1], 2: [1, 2], 3: [1, 3, 4]}.get(len(lanes), [1, 2, 3, 4])      # 从高到低编号递增：排版软件按编号决定休止往哪边让
        for k, l in enumerate(lanes):
            l["v"], l["mid"] = num[min(k, 3)], 0 < k < len(lanes) - 1
            for r in l["rs"]:
                r["v"] = l["v"]
        last = {}
        for r in sorted((r for l in lanes for r in l["rs"]), key=lambda r: r["s"]):      # 真挤不下时截短先开始的
            q = last.get(r["v"])
            if q and q["e"] > r["s"] + 2e-3:
                q["e"] = r["s"]
            last[r["v"]] = r
        out += [r for l in lanes for r in l["rs"] if r["e"] > r["s"] + 2e-3]
        lanes_of.append((a, z, [(l["v"], l["of"], moved, l["mid"]) for l in lanes]))
    return out, lanes_of


def _weave(layers, bars, heads=()):
    """同一分部里几层各自的力度 → 一份谱面力度，差一档也写：同一刻各层一样就写一个（大谱表写在两行之间，管两只手）；一行里一样，写给这一行；不然各写在自己那个声部旁边。
    写给一个声部的，跟着那条线走，换了声部、换了行仍有效（readback 照同一条规矩读）。全体歇过一小节、换段（heads）都重写。
    layers: [dict(dyn=[(拍, 类, 名)], pts=写下的力度线, on=[(起, 止)], at={拍: (行, 声部)})]，第一层最要紧 → [(拍, 类, 名, 行|None, 声部|None)]"""
    for L in layers:
        L["on"] = sorted(set(L["on"]))
        L["b"] = [a for a, _ in L["on"]]
        L["names"], L["wedges"], open_ = [], [], None
        for b, k, v in L["dyn"]:
            if k == "dyn":
                L["names"].append((b, v))
            elif k in ("cresc", "dim"):
                open_ = [b, k]
            elif open_:
                L["wedges"].append((open_[0], b, open_[1]))
                open_ = None
    layers = [L for L in layers if L["names"]]            # 次序就是轻重
    barend = lambda b: bars[min(bisect_right(bars, b + 1e-6), len(bars) - 1)]
    hits = lambda L, a, z: bisect_left(L["b"], z - 1e-6) > bisect_left(L["b"], a - 1e-6)
    sounds = lambda L, b: (i := bisect_right(L["b"], b + 1e-6) - 1) >= 0 and L["on"][i][1] > b + 1e-3
    inside = lambda L, b: any(a + 1e-6 < b < z - 1e-6 for a, z, _ in L["wedges"])

    def force(L, b):
        """这一层在 b 处写的力度；此刻歇着、这一小节里就要进来的，看它进来时写的"""
        i = bisect_left(L["b"], b - 1e-6)
        x = L["b"][i] if i < len(L["b"]) and L["b"][i] < barend(b) - 1e-6 and not sounds(L, b) else b
        return next((v for a, v in reversed(L["names"]) if a <= x + 1e-6), L["names"][0][1])

    def seat(i, b):
        """这一层此刻写在哪一行、哪个声部：正响着的音；歇着就看下一个音"""
        L = layers[i]
        k = bisect_right(L["b"], b + 1e-6) - 1
        return L["at"].get(round(L["b"][min(max(k + (not sounds(L, b)), 0), len(L["b"]) - 1)], 4), (1, 1))

    out, said, host = [], [], {}                          # said: (力度名|None＝要重写, 写在哪里, 管哪几层, 当时在场的几层)

    def read(i, b):
        """照谱面已经写下的记号，这一层此刻读到的力度"""
        st, v = seat(i, b)
        return next((n for n, sc, who, there in reversed(said) if sc[0] is None or i in who or i not in there and sc[0] == st and sc[1] in (None, v)), None)

    def split(b, who, there):
        """who 这几层写着同样的东西，写在哪儿：在场的都一样就写一个，一整行一样写给这一行，不然各写各的 → [((行, 声部), 哪几层)]"""
        rows, own = {}, {}
        for i in who:
            if host.get(i, i) == i:
                rows.setdefault(seat(i, b)[0], []).append(i)
                own.setdefault(seat(i, b), []).append(i)      # 一层正响、一层歇着等下一个音，写在同一个声部的：只写一个
        return [((None, None), there)] if set(there) <= set(who) else \
            [q for st, got in rows.items() for q in ([((st, None), got)] if all(i in who for i in there if seat(i, b)[0] == st) else [(k, g) for k, g in own.items() if k[0] == st])]

    def put(sc, got, there, items):
        out.extend((x, k, v, *sc) for x, k, v in items)
        here = lambda i: sc[0] is None or seat(i, b)[0] == sc[0] and sc[1] in (None, seat(i, b)[1])      # 歇着、下一个音就接在这个声部里的层，读谱人也会照这个力度奏
        said.append((items[0][2], sc, [i for i in there if host.get(i, i) in got or here(i)], there))
    every, j, end, turn, done = sorted({q for L in layers for q in L["on"]}), 0, None, sorted(heads), set()
    todo = sorted({round(b, 6) for L in layers for b in [*L["b"], *(a for a, _ in L["names"]), *(a for a, _, _ in L["wedges"])]})
    for b in todo:                                        # 走着走着还会添新的地方（线截短了，走到多响写在长音中间）
        while j < len(every) and every[j][0] <= b + 1e-6:
            a, z = every[j]
            if end is not None and a - end >= barend(end) - bars[max(0, bisect_right(bars, end + 1e-6) - 1)] - 1e-6:
                said.append((None, (None, None), (), ()))
            end, j = max(end or 0, z), j + 1
        while turn and turn[0] <= b + 1e-6:               # 换段重写；渐变线正画着就不打断
            near_by = turn[0] - bars[max(0, bisect_left(bars, turn[0] - 1e-6) - 1)]
            if not any(inside(L, turn[0]) for L in layers) and not any(d[1] == "dyn" and turn[0] - near_by - 1e-6 <= d[0] < turn[0] - 1e-6 for d in out):      # 前一小节里刚写过的不重复
                said.append((None, (None, None), (), ()))
            turn.pop(0)
        there = [i for i, L in enumerate(layers) if sounds(L, b) or hits(L, b, max(barend(b), b + 1)) or inside(L, b)]
        near = lambda x: abs(x - b) < 1e-5
        fresh = lambda L: any(near(a) for a, _ in L["names"]) or any(near(a) for a, _, _ in L["wedges"]) or hits(L, b, b + 1e-4)
        host = {i: next((k for k in there if k < i and sounds(layers[k], b) and sounds(layers[i], b) and seat(k, b) == seat(i, b)), i) for i in there}      # 和更要紧的一层并成了和弦，力度跟着那一层
        open_end = lambda L: any(near(z) for _, z, _ in L["wedges"]) and not any(near(a) for a, _ in L["names"])      # 不到一档的线画完，下一个音再写力度
        shy = lambda i: not sounds(layers[i], b) and any(sounds(layers[k], b) and seat(k, b) == seat(i, b) and force(layers[k], b) != force(layers[i], b) for k in there if k != i)      # 还歇着，它要用的声部里别人正响着另一种力度：等它进来再写，不然一处写两个
        need = [i for i in there if fresh(layers[i]) and not inside(layers[i], b) and not open_end(layers[i]) and host[i] == i and not shy(i) and read(i, b) != force(layers[i], b)]
        for v in dict.fromkeys(force(layers[i], b) for i in need):
            if any(read(i, b) != v for i in need if force(layers[i], b) == v):
                for sc, got in split(b, [i for i in there if not inside(layers[host[i]], b) and force(layers[host[i]], b) == v], there):
                    if sc[0] is None or set(got) & set(need):      # 这一拍还没进来的，等它进来再写
                        put(sc, got, there, [(b, "dyn", v)])
        for i in there:
            while w := next((w for w in layers[i]["wedges"] if near(w[0]) and (i, w) not in done), None):
                a, z, k = w
                span = [m for m, M in enumerate(layers) if hits(M, a, z) or sounds(M, a)]
                level = lambda m: (force(layers[m], a), force(layers[m], z))
                who = [m for m in span if m == i or host.get(m) == i or w in layers[m]["wedges"] and level(m) == level(i)]
                done |= {(m, w) for m in (i, *who)}      # 这一层自己在线里没有音（线是跟着同伴画的）也算处理过，不然原地打转
                for sc, got in split(b, who, sorted({*span, *there})) if host[i] == i else ():      # 分开写的，各自从自己进来的音画到自己末一个音，不画进休止
                    mine = [L["b"][x] for L in (layers[m] for m in got) for x in range(bisect_left(L["b"], a - 1e-6), bisect_left(L["b"], z - 1e-6))]
                    a2 = a if any(sounds(layers[m], a) for m in got) or not mine else min(mine)
                    long = any(layers[m]["shaped"] and sounds(layers[m], z - .01) for m in got) and mine and z - max(mine) > .7
                    z2 = z if any(sounds(layers[m], z) for m in got) or not mine else _tail(max(mine), z) if long else max(mine)
                    if (a2, z2) != (a, z):
                        for L in (layers[m] for m in got):
                            told = [(a2, a2)] * (a2 != a) + [(z2, z - 1e-3 if long else z2)] * (z2 != z)
                            L["names"] = sorted({*L["names"], *((x, _level_name(_at(L["pts"], y))) for x, y in told if _at(L["pts"], y))}, key=lambda q: q[0])
                            L["wedges"] = [q for q in L["wedges"] if q != w] + [(a2, z2, k)] * (z2 > a2)
                            for x in {round(x, 6) for x, _ in told} - set(todo):
                                insort(todo, x)
                    elif z2 > a2 and not any(q[0] == b and q[1] in ("cresc", "dim") and q[3:] == sc for q in out):
                        out[:] = [(b, *q[1:]) if q[1] == "stop" and q[0] > b and q[3:] == sc else q for q in out]      # 同一个声部里上一条线还没画完（那一层随后换到别处去了）：到这里为止
                        put(sc, got, span, [(b, k, None), (z, "stop", None)])
    return sorted(out, key=lambda d: (round(d[0], 5), _ORD[d[1]], sum(x is not None for x in d[3:])))


def _limbs(g, bars):
    """一位鼓手的几条轨 → [(声部号, 并好的一条)]。同响的小节里力度线都一样的并成一条来写力度，每小节照有音的那条轨；不一样的各占一个声部，踩底鼓的在下面"""
    here = lambda q, a, z: [r[0] for r in q["measured"] if a - 1e-6 <= r[0] < z - 1e-6]
    name = lambda q, b: _level_name(_at(q["pts"], b) or .62)
    same = lambda p, q: all(name(p, b) == name(q, b) for a, z in zip(bars, bars[1:]) if (x := here(p, a, z)) and (y := here(q, a, z)) for b in (*x, *y))
    lots = []
    for q in sorted(g, key=lambda q: -len(q["measured"])):      # 音最多的打头；四个声部也排不下的，跟着头一个
        lot = next((l for l in lots if all(same(q, p) for p in l)), lots[0] if len(lots) > 3 else None)
        lot.append(q) if lot else lots.append([q])
    lots.sort(key=lambda l: any(int(p) % 128 in X._FEET for q in l for r in q["measured"] for p in r[2]))
    out = []
    for v, l in zip({1: (1,), 2: (1, 2), 3: (1, 3, 2)}.get(len(lots), (1, 3, 4, 2)), lots):
        pts = []
        for a, z in zip(bars, bars[1:]):
            q = next((q for q in l if here(q, a, z)), None)
            pts += [(s, e, _at([p], s), p[3] if e == p[1] else _at([p], e)) for p in (q["pts"] if q else ()) for s, e in [(max(a, p[0]), min(z, p[1]))] if e - s > 1e-6]
        y = {**l[0], "ids": [q["id"] for q in l], "pts": pts, "sn": sorted((n for q in l for n in q["sn"]), key=lambda n: n.beat), "measured": sorted((r for q in l for r in q["measured"]), key=lambda r: r[0]), "shaped": any(q["shaped"] for q in l)}
        _levels(y, ())
        out.append((v, y))
    return out


def _merge(g, song_bars, heads=()):
    """一位演奏者的几条轨 → 一个分部：分手、分声部，力度与踏板各只留一份"""
    if g[0]["drums"]:
        x = dict(max(g, key=lambda q: len(q["measured"])))
        x["sources"] = [q["id"] for q in g]
        x["measured"] = sorted(((*r[:4], [*r[4], "src:" + ",".join([str(i)] * len(r[2]))]) for i, q in enumerate(g) for r in q["measured"]), key=lambda r: r[0])
        for w in ("drum_names", "drum_lanes"):
            x[w] = {k: v for q in g for k, v in q[w].items()}
        x["notes"], x["sn"] = [n for q in g for n in q["notes"]], [s for q in g for s in q["sn"]]
        own = _limbs(g, song_bars)
        if len(own) > 1:                                  # 各打各的力度：一种力度一个声部，不分手脚
            no = {i: v for v, y in own for i, q in enumerate(g) if q["id"] in y["ids"]}
            x["measured"] = [(*r[:4], [*r[4], f"voice:{no[int(r[4][-1][4:].split(',')[0])]}"]) for r in x["measured"]]
        x["dyn"] = _weave([dict(dyn=y["dyn"], pts=y["pts"], shaped=y["shaped"], at={round(r[0], 4): (1, v) for r in y["measured"]}, on=[(r[0], r[0] + r[1]) for r in y["measured"]]) for v, y in own], song_bars, heads)
        x["text"] = _texts(g)
        x["dirs"] = sorted(x["dyn"] + x["ped"] + x["text"], key=lambda d: d[0])
        x["name"] = x["base"] = "、".join(dict.fromkeys(q["base"] for q in g)) if len({q["base"] for q in g}) <= 2 else "打击乐"
        x["abbr"] = _short(x["base"])
        return x
    height = lambda q: float(np.mean([_PITCH_NO(p) for r in q["measured"] for p in r[2]]))
    x = dict(max(g, key=lambda q: (q["role"] in ("lead", "voice"), height(q))))
    organ = x["family"] == "organ" and x["gm_program"] == 19
    keyed = (x["family"] in _KEYS or getattr(x["inst"], "name", "") in ("harp", "celesta", "guzheng", "koto", "konghou")) and not x["drums"]
    foot = [organ and pedalboard(q["id"], q["family"], q["role"]) for q in g]
    x["sources"] = list(dict.fromkeys(str(q["id"]) for q in g))
    told = lambda r: next((int(m[6:]) for m in r[4] if str(m).startswith("staff:")), None)      # 作者写了 hand= 的
    layers = [[dict(s=r[0], e=r[0] + r[1], ps=list(r[2]), m=[_PITCH_NO(p) for p in r[2]], src=[x["sources"].index(str(q["id"]))] * len(r[2]), vel=r[3], marks=[m for m in r[4] if not str(m).startswith("staff:")], hand=told(r), layer=i) for r in q["measured"] if len(r[2])] for i, q in enumerate(g)]
    lines = {i for i, q in enumerate(g) if q["role"] in ("lead", "voice", "counter") and not q.get("split")}
    bass = {i for i, q in enumerate(g) if q["role"] == "bass"}
    top = [{round(r["s"], 4): max(r["m"]) for r in L} for L in layers]
    alike = lambda i, j: all(abs(_step_of(_at(g[i]["pts"], b) or .62) - _step_of(_at(g[j]["pts"], b) or .62)) <= .75 for b in top[i] if b in top[j])
    for i in sorted(lines):                               # 大半时间八度跟着另一条线走、力度也一样的，是那条线的加厚，力度跟着它
        if any(j != i and g[j]["role"] in ("lead", "voice") and alike(i, j) and sum(b in top[j] and (m - top[j][b]) % 12 == 0 for b, m in top[i].items()) > .6 * len(top[i]) for j in lines):
            g[i]["note"]["shade"] = True
    hand = [i for i in range(len(g)) if not foot[i]]
    if keyed:
        fixed = {}
        for k, i in enumerate(hand):
            w = str(g[i]["id"]).lower()
            if re.search(r"rh$|right|右", w):
                fixed[k] = 1
            elif re.search(r"lh$|left|左", w):
                fixed[k] = 2
        strict = x["family"] in ("organ", "harpsichord", "bellows")
        for i, seq in zip(hand, _hands([[(r["s"], r["e"], r["m"], r["hand"]) for r in layers[i]] for i in hand], fixed, strict, {k for k, i in enumerate(hand) if i in lines}, song_bars, any(q["ped"] for q in g))):
            new = []
            for r, h in zip(layers[i], seq):
                if isinstance(h, tuple):
                    by = sorted(range(len(r["m"])), key=lambda k: r["m"][k])
                    pick = lambda ks, **k: {**r, **{w: [r[w][k] for k in ks] for w in ("ps", "m", "src")}, **k}
                    new += [pick(by[h[0]:], staff=1), pick(by[:h[0]], staff=2, marks=[m for m in r["marks"] if str(m) in ("let-ring", "staccato", "accent", "tenuto")])]
                else:
                    new.append({**r, "staff": h})
            layers[i] = new
    for i, L in enumerate(layers):
        for r in L:
            r["staff"] = 3 if foot[i] else r.get("staff", 1)
    touch = getattr(x["inst"], "touch", True)
    marked = [i for i, q in enumerate(g) if any(d[1] == "dyn" for d in q["dyn"])] if touch else []
    lead_of = {i: next((j for j in marked if g[j]["id"] == g[i]["id"]), i) for i in range(len(g))}      # 从一条轨拆出来的几层共用它的力度
    names = {i: [(d[0], d[2]) for d in g[i]["dyn"] if d[1] == "dyn"] for i in marked}
    wedge = {i: [d[0] for d in g[i]["dyn"] if d[1] in ("cresc", "dim")] for i in marked}

    def tied(i, j, a, z):
        """这一段里两层的力度一样（名字与渐变都一样），才可以并成一个声部"""
        i, j = lead_of[i], lead_of[j]
        if i == j or i not in names or j not in names:
            return True
        if "shade" in {**g[i]["note"], **g[j]["note"]}:    # 八度加厚的一层并成八度，力度跟着旋律
            return True
        cut = lambda k: ([v for b, v in names[k] if b <= a + 1e-6][-1:], [(round(b - a), v) for b, v in names[k] if a + 1e-6 < b < z - 1e-6], [round(b - a) for b in wedge[k] if a - 1e-6 <= b < z - 1e-6])
        return cut(i) == cut(j)
    rows, quiet, seats = [], {}, {}
    for st in (1, 2, 3):
        got, lanes = _lay([r for L in layers for r in L if r["staff"] == st], song_bars, tied, lines, bass)
        rows += got
        for a, z, ls in lanes:
            for v, of, moved, mid in ls:
                for i in of:                              # 这一层此刻写在别的行、并进了别的声部：这里的空隙不是休止
                    quiet.setdefault((st, v), []).extend([(r["s"], r["e"]) for r in layers[i] if r["staff"] != st and r["e"] > a and r["s"] < z] + moved.get(i, []))
                if mid:                                   # 夹在中间的声部：整拍的休止不印，免得和别的声部叠在一起；拍子里的仍印。这一小节上面、下面真有音才算夹在中间
                    mine = sorted((r["s"], r["e"]) for r in got if r["v"] == v and a - 1e-6 <= r["s"] < z)
                    for b0, b1 in zip(song_bars, song_bars[1:]):
                        if b1 <= a + 1e-6 or b0 >= z - 1e-6 or not {-1, 1} <= {int(np.sign(r["v"] - v)) for r in got if r["s"] < b1 - 1e-6 and r["e"] > b0 + 1e-6}:
                            continue
                        for p, q in zip([a, *(e for _, e in mine)], [*(b for b, _ in mine), z]):
                            quiet[st, v].append((max(b0, p), min(b1, q), "整拍"))
    for r in rows:
        for i in {lead_of[k] for k in (r["layer"], *r.get("also", ()))}:
            seats.setdefault(i, {}).setdefault(round(r["s"], 4), (r["staff"], r["v"]))
    _renumber(rows)
    used = max(r["staff"] for r in rows)
    solid = used > 1 or keyed
    x["staves"] = ("G2", "F4", "F4")[:3 if used == 3 else 2] if solid else None
    x["quiet"] = quiet
    x["measured"] = [(r["s"], r["e"] - r["s"], r["ps"], r["vel"], [m for m in r["marks"]] + [f"voice:{r['v']}", "src:" + ",".join(map(str, r["src"]))] + ([f"staff:{r['staff']}"] if solid else [])) for r in sorted(rows, key=lambda r: (r["s"], r["staff"], r["v"]))]
    x["notes"] = [n for q in g for n in q["notes"]]
    x["sn"] = [s for q in g for s in q["sn"]]
    if touch:
        prio = sorted(marked, key=lambda i: (g[i]["role"] not in ("lead", "voice"), i not in lines, -height(g[i])))
        x["dyn"] = _weave([dict(dyn=g[i]["dyn"], pts=g[i]["pts"], shaped=g[i]["shaped"], at=seats.get(i, {}), on=[(r[0], r[0] + r[1]) for j, q in enumerate(g) if lead_of[j] == i for r in q["measured"]]) for i in prio], song_bars, heads)
    else:                                                 # 音栓只有一套：几层合起来看，变了才写
        regs = [q["reg"] for i, q in enumerate(g) if not foot[i] and q.get("reg")]
        x["dyn"] = _registration(sorted({d[0]: d for r in reversed(regs) for d in r[0]}.values()), sorted({b: (b, v) for r in reversed(regs) for b, v in r[1]}.values()), regs[0][2]) if regs else []
    spans = []
    for q in g:
        p = [d[0] for d in q["ped"]]
        spans += list(zip(p[::2], p[1::2]))
    x["ped"] = []
    for a, b in sorted(spans):
        if x["ped"] and a < x["ped"][-1][0] - 1e-6:
            x["ped"][-1] = (max(b, x["ped"][-1][0]), "pedup", None)
        else:
            x["ped"] += [(a, "ped", None), (b, "pedup", None)]
    x["text"] = _texts(g)
    for i, q in enumerate(g):                             # 踏板的音栓写在踏板那一行
        x["text"] += [(d[0], "low", d[2].replace(" ", " + ")) for d in q["dyn"] if foot[i] and d[1] == "text" and "16′" in d[2]]
    x["dirs"] = sorted(x["dyn"] + x["ped"] + x["text"], key=lambda d: d[0])
    return x


def _two_rows(x):
    """钢琴一类的键盘、竖琴、筝，总是写两行谱"""
    return not x["drums"] and (x["family"] in ("keys", "harpsichord", "organ") or getattr(x["inst"], "name", "") in ("harp", "guzheng", "koto", "konghou", "accordion", "bandoneon", "reed_organ"))


def _lanes(x):
    """一条轨里同时有长短不一的音时，拆成高低两层，好分手、分声部"""
    if x.get("layers"):
        return [{**x, "measured": m} if i == 0 else {**x, "measured": m, "dyn": [], "ped": [], "text": [], "notes": [], "sn": []} for i, m in enumerate(x["layers"])]
    up, dn, rows = [], [], x["measured"]
    top = lambda r: max(map(_PITCH_NO, r[2]))
    for i, r in enumerate(rows):
        near = [q for q in rows[max(0, i - 12):i + 12] if q is not r and q[0] < r[0] + r[1] - 2e-3 and q[0] + q[1] > r[0] + 2e-3]
        (dn if near and top(r) < np.mean([top(q) for q in near]) or not near and top(r) < 55 else up).append(r)
    if not up or not dn:
        return [x]
    return [{**x, "measured": up, "split": True}, {**x, "measured": dn, "split": True, "dyn": [], "ped": [], "text": [], "role": "chords", "notes": [], "sn": []}]


def _renumber(rows):
    """几层的连线合到一个分部里，编号重排，不串线；没有另一头的去掉"""
    ev = []
    for r in rows:
        for m in [m for m in r["marks"] if str(m).startswith("slur-")]:
            ev.append((r["s"], "start" in m, r, (r["layer"], str(m).partition(":")[2])))
        r["marks"] = [m for m in r["marks"] if not str(m).startswith("slur-")]
    busy, until = {}, {}                                  # (层, 原号) → (新号, 起点那一行)；收在延音线上的，到那个音完了才能再用这个号
    for s, start, r, k in sorted(ev, key=lambda q: (q[0], q[1])):
        if start:
            busy[k] = (next(n for n in range(1, 17) if n not in {b[0] for b in busy.values()} and until.get(n, -1) <= s + 1e-6), r)
        elif k in busy:
            no, a = busy.pop(k)
            until[no] = r["e"]
            a["marks"].append(f"slur-start:{no}")
            r["marks"].insert(0, f"slur-stop:{no}")


def _registers(tracks):
    """低八度（高八度）重叠在管风琴声部上的合成音，是一个音栓，不是另一件乐器 → {这条轨: (管风琴轨, '16′')}"""
    out = {}
    org = [i for i, x in enumerate(tracks) if x["family"] == "organ" and x["gm_program"] == 19]
    pcs = lambda x: {(round(r[0], 3), round(_PITCH_NO(p)) % 12) for r in x["measured"] for p in r[2]}
    for i, x in enumerate(tracks):
        if not (x["synth"] or x["family"] == "organ") or x["drums"]:
            continue
        for j in org:
            y = tracks[j]
            if i == j or not pcs(x) <= pcs(y) or j in out:
                continue
            first = {round(r[0], 3): min(map(_PITCH_NO, r[2])) for r in y["measured"]}
            d = round(min(map(_PITCH_NO, x["measured"][0][2])) - first[round(x["measured"][0][0], 3)])
            if d in (-24, -12, 0, 12, 24) and (d or re.search(r"\d+", str(x["id"]))):
                foot = {-24: "32′", -12: "16′", 0: "8′", 12: "4′", 24: "2′"}[d]
                out[i] = (j, foot)
                break
    return out


def _alone(x, bars, heads=()):
    """只有一条轨的分部：力度照样走一遍，歇过一小节的重写"""
    dyn = _weave([dict(dyn=x["dyn"], pts=x["pts"], shaped=x["shaped"], at={}, on=[(r[0], r[0] + r[1]) for r in x["measured"]])], bars, heads) if any(d[1] == "dyn" for d in x["dyn"]) else x["dyn"]
    text = _texts([x])
    return {**x, "sources": [str(x["id"])], "dyn": dyn, "text": text, "dirs": sorted(dyn + x["ped"] + text, key=lambda d: d[0])}


def _clash(x):
    """同一个音上又有力度字又有只管这一个音的 sfz、fp：叠在一起认不出。sfz 改成重音记号；fp 留着，力度挪到下一个起音再写"""
    told, beats = {round(d[0], 4) for d in x["dirs"] if d[1] == "dyn"}, sorted({r[0] for r in x["measured"]})
    for r in x["measured"]:
        if round(r[0], 4) in told and (hit := [m for m in r[4] if m in X._ACCENTS]):
            if hit[0] in ("fp", "sfp"):
                nx = next((b for b in beats if b > r[0] + 1e-6), None)
                x["dirs"] = sorted(((nx if nx and abs(d[0] - r[0]) < 1e-4 and d[1] == "dyn" else d[0]), *d[1:]) for d in x["dirs"]) if nx and not any(abs(d[0] - r[0]) < 1e-4 and d[1] in ("cresc", "dim") for d in x["dirs"]) else x["dirs"]
            else:
                r[4][:] = [m for m in r[4] if m not in hit] + ["accent"] * (not {"accent", "marcato"} & set(r[4]))


def score_parts(tracks, meta):
    """→ (分部表, meta)：并轨、起名、总谱次序、弱起"""
    regs, idiom = _registers(tracks), meta.get("_idiom", "")
    for i, (j, foot) in regs.items():
        y = tracks[j]
        tracks[i]["note"]["reg"] = True
        y["text"] = [d for d in y["text"] if "′" not in d[2]]
        y["dyn"] = [d for d in y["dyn"] if d[1] != "text"]
        y["text"].insert(0, (y["measured"][0][0], "low", f"{foot} + 8′"))
        y["dirs"] = sorted(y["dyn"] + y["ped"] + y["text"], key=lambda d: d[0])
    groups = {}
    for i, x in enumerate(tracks):
        if i not in regs:
            groups.setdefault(x["key"], []).append({**x, "name": x["label"]})
    bars, heads = meta["_bars"], [b for b, _ in meta["sections"]]
    parts = [_merge([y for q in g for y in (_lanes(q) if q.get("layers") else [q])] if len(g) > 1 else _lanes(g[0]), bars, heads) if len(g) > 1 or _two_rows(g[0]) or g[0].get("layers") else _alone(g[0], bars, heads) for g in groups.values()]
    for x in parts:
        _clash(x)
    same = [x["abbr"] for x in parts]
    for x in parts:                                       # 缩短以后撞了名的照全名印：小号三、小号三（弱音器）
        if same.count(x["abbr"]) > 1:
            x["abbr"] = re.sub(r"（\d+ 人）$", "", x["name"])
    kind = _kind(parts, idiom)
    parts = [x for _, x in sorted(((_rank(x, kind, i), x) for i, x in enumerate(parts)), key=lambda q: q[0])]
    for x in parts:
        x["group"] = None if kind in ("世界", "民族") else {"winds": "木管", "brass": "铜管", "bowed": "弦乐", "voice": "合唱", "choir": "合唱"}.get(x["family"]) if not x["base"].startswith("独奏") else None
        if x["noise"] and not x["drums"]:                 # 没有音高的音效：用打击谱号记
            x.update(drums=True, drum_names={49: x["name"]}, measured=[(s, d, [49], v, [m for m in mk if ":" not in m or m.startswith("text")]) for s, d, _, v, mk in x["measured"]])
    return _pickup(parts, meta)


# ───────────────────────── 全曲信息 ─────────────────────────
def _pace(f, bpm):
    """律动 → 谱上写的字：Shuffle、Swing（摇八分）、Swing 16ths（摇十六分）；平的和不到 5:4 的微摇写不出来，照平的读 → ''"""
    from .perform import _ratio, get_feel
    F, k = get_feel(f)
    return "" if F.swing and _ratio(F, k, None, bpm) < .556 or not k else "Swing 16ths" if F.grid == .25 else "Shuffle" if F.name == "shuffle" else "Swing"


def _feels(song, tracks):
    """照实际奏的律动写字：不管它来自 Song(feel=)、s.feel、鼓型还是织体 → [(小节, 字)]，变了才写，那一段里没有分得出平摇的音就不写；回到平的写 Straight 8ths、16ths。
    自己写了 feel、和全体不一样的轨，字写在它自己那一行上"""
    N, fine = song.nbars, {}                              # fine：(轨, 小节) → 写到多细，2 = 有后半拍的八分，4 = 有十六分
    for x in tracks:
        for n in x["sn"]:
            u = abs(n.bar_beat * 4 - round(n.bar_beat * 4)) < .02 and {0: 0, 2: 2}.get(round(n.bar_beat * 4) % 4, 4)
            if u:
                k = x["id"], song._bar(n.beat)
                fine[k] = max(u, fine.get(k, 0))
    own = {t.name: t.feel for t in song.tracks.values() if t.feel}
    pace = lambda f, i: _pace(f, song.tm.bpm(song.barb[i] + 1e-6))

    def everyone(i):
        """这一小节全体的律动；全体没有、各轨自己写了同一种的也算"""
        if song.feel_at(i) is not None:
            return pace(song.feel_at(i), i)
        got = {pace(own[t], i) if t in own else "" for t, b in fine if b == i}
        return got.pop() if len(got) == 1 else ""
    word = [everyone(i) for i in range(N)]
    out, shown, i = [], "", 0
    level = lambda who, a, z: max((u for (t, b), u in fine.items() if a <= b < z and who(t)), default=0)
    while i < N:
        j = next((j for j in range(i, N) if word[j] != word[i]), N)
        u = level(lambda t: t not in own, i, j)
        if word[i] != shown and (i == 0 or u >= (4 if "Swing 16ths" in (word[i], shown) else 2)):
            out.append((i, word[i] or f"Straight {'16' if u == 4 else '8'}ths"))
            shown = word[i]
        for x in tracks:
            if x["id"] in own and (w := pace(own[x["id"]], i)) != shown and (u := level(lambda t: t == x["id"], i, j)):
                at = next(n.beat for n in x["sn"] if song._bar(n.beat) >= i)
                x["text"].append((at, "text", w or f"straight {'16' if u == 4 else '8'}ths"))
        i = j
    return out


_LOOSE = {"散板": "散板（廾）", "导板": "导板（廾）", "哭头": "哭头（廾）"}
_ALAP = re.compile(r"^(?:alap|taqsim|taksim|avaz|mawwal|散|散板|散序)'*$", re.I)
_ITALIAN = ((44, "Largo"), (56, "Adagio"), (68, "Larghetto"), (84, "Andante"), (100, "Moderato"), (116, "Allegretto"), (152, "Allegro"), (176, "Vivace"), (999, "Presto"))


def _signatures(song, idiom):
    """调号只在站得住的地方换：连着不到 8 小节、又不是自成一段的离调，用临时记号"""
    sig, B = [X.signature(k)[0] for k in song.keys], song.barb
    keys, i, N = list(song.keys), 0, song.nbars
    heads = {s.start for s in song.secs} | {N}
    while i < N:
        j = i
        while j < N and sig[j] == sig[i]:
            j += 1
        if i and j - i < 8 and not {i, j} <= heads and idiom not in _FREE_KEY:
            keys[i:j] = [keys[i - 1]] * (j - i)
        i = j
    return [(B[i], keys[i]) for i in range(N) if i == 0 or keys[i] is not keys[i - 1] and keys[i] != keys[i - 1]]


def _meta(song, tracks):
    B, N = song.barb, song.nbars
    heads = {round(B[s.start], 6) for s in song.secs}
    chords, prev = [], None
    for c in song.ch if song.idiom in LEAD_SHEET else ():
        ch = c[2] if c[2] is not None else "N.C."
        nm = getattr(ch, "symbol", ch)
        if nm != prev or round(c[0], 6) in heads:         # 同一个和弦接着响就不重复写，换段时再写一次
            chords.append((c[0], ch))
        prev = nm
    units = {}
    for _, v in song._tempo:
        u = re.match(r"\s*([whqes]\.?)\s*=", str(v))
        for x in re.findall(r"\d+(?:\.\d+)?", str(v)) if u else ():
            units[float(x) * NOTE_LEN[u[1][0]] * (1.5 if "." in u[1] else 1)] = u[1]
    words, free = [], []
    for kind, where, a, k in song.claims:                 # 板式写在谱上；散板没有拍号
        name = k.get("name") or (a[0] if a else None)
        if kind == "banshi" and name:
            for w in where.split():
                for i, j, _, _ in song._bars_where(w):
                    words.append((B[i], _LOOSE.get(name, name)))
                    if name in _LOOSE:
                        free.append((B[i], B[j]))
    for s in song.secs:
        if _ALAP.match(s.label) and not any(a <= B[s.start] < b for a, b in free):
            free.append((B[s.start], B[s.start + s.bars]))
            words.append((B[s.start], "自由节拍"))
    if song.idiom in ("classical", "romantic") and not words:
        shown = None
        for s in song.secs:
            m, q = song.met[s.start], song.tm.bpm(B[s.start] + 1e-6)
            beat = q / (m.bar / len(m.beats)) if m.compound else q / (4 / m.den if m.den <= 4 else 1)
            if shown is None or abs(beat / shown - 1) > .15:
                words.append((B[s.start], next(w for lim, w in _ITALIAN if beat < lim)))
                shown = beat
    brief = song.brief if isinstance(getattr(song, "brief", None), dict) else {}
    end, cues = song.tm(B[-1]), []
    for sec, what in brief.get("sync") or ():
        if 0 <= float(sec) <= end:
            lo, hi = 0.0, B[-1]
            for _ in range(50):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if song.tm(mid) < float(sec) - 1e-6 else (lo, mid)
            b = round(hi * 4) / 4 if abs(hi - round(hi * 4) / 4) < .1 else hi
            cues.append((min(b, B[-1] - .25), f"{int(sec // 60)}:{sec % 60:04.1f} {what}"))
    words += [(b, w) for where, w, who in song._texts if who is None for b in song.pos(where)]
    meta = dict(title=song.title, tempo=song.tm, units=units, holds=[(float(b), float(s)) for b, s in song.tm.holds], meters=[(B[i], song.met[i]) for i in range(N) if i == 0 or song.met[i] != song.met[i - 1]],
                keys=_signatures(song, song.idiom), sections=[(B[s.start], s.label) for s in song.secs], chords=chords, words=words, free=free, cues=cues, _tempo_at=sorted({0.0, *(float(B[q[0]]) for w, _ in song._tempo for x in w.split() for q in song._bars_where(x))}), _end=B[-1], _bars=list(B), _idiom=song.idiom)
    said = {song._bar(b) for b, w in words if re.search(r"swing|shuffle|straight|even 8|摇|洗牌|平奏", str(w), re.I)}
    meta["swing"] = [(B[i], w) for i, w in _feels(song, tracks) if i not in said]      # 作者自己写了字的地方不再重复
    if song.loop:
        meta["repeats"] = [(0, B[-1])]
    note = []
    if song.a4 != 440:
        meta["a4"] = song.a4
        note.append(f"a¹ = {song.a4:g} Hz")
    if song.tuning and str(song.tuning).lower() not in ("12tet", "12edo", "equal", "et"):
        note.append(f"律制 {song.tuning}，谱面写最接近的音" if len(str(song.tuning)) < 16 else "用自定的律，谱面写最接近的音")
    if note:
        meta["note"] = "；".join(note)
    return meta


def _pickup(tracks, meta):
    """第一小节前面全空时改成不完全小节：砍掉的拍数 → 平移后的 (tracks, meta)；MIDI 不受影响"""
    first = min(r[0] for t in tracks for r in t["measured"])
    m = X._meter(meta["meters"][0][1])
    cut = float(int(first / m.unit + 1e-6) * m.unit)
    if first < m.bar / 2 - 1e-6 or first >= m.bar - 1e-6 or cut <= 0 or meta.get("repeats"):
        return tracks, meta
    mv = lambda b: max(0.0, b - cut)
    out = [{**t, "measured": [(r[0] - cut, *r[1:]) for r in t["measured"]], "dirs": [(mv(d[0]), *d[1:]) for d in t["dirs"]], "quiet": {k: [(mv(q[0]), mv(q[1]), *q[2:]) for q in v] for k, v in (t.get("quiet") or {}).items()}} for t in tracks]
    me = dict(meta, pickup=m.bar - cut, _end=meta["_end"] - cut)
    for k in ("meters", "keys", "sections", "holds", "words", "cues", "swing"):
        me[k] = [(mv(x[0]), *x[1:]) for x in meta.get(k) or ()]
    me["free"], me["_tempo_at"] = [(mv(a), mv(b)) for a, b in meta.get("free") or ()], [mv(b) for b in meta.get("_tempo_at") or ()]
    ch = [x for x in meta["chords"] if x[0] >= cut - 1e-6]
    if not ch or ch[0][0] > cut + 1e-6:
        ch = meta["chords"][max(0, len(meta["chords"]) - len(ch) - 1):][:1] + ch if len(ch) < len(meta["chords"]) else ch
    me["chords"] = [(mv(x[0]), *x[1:]) for x in ch]
    tm = meta["tempo"]
    me["tempo"] = [(mv(b), q) for b, q in zip(tm.b, tm.q)]
    return out, me


def _ours(p):
    """这份乐谱是不是本程序写的"""
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            return "<software>yue</software>" in f.read(4000)
    except OSError:
        return False


def _sweep(folder, keep):
    """分谱文件夹里上次留下、这次不再生成的旧谱清掉，免得照文件夹打印发错谱。只动本程序写的 MusicXML 和它排出的同名 PDF"""
    gone = []
    for p in sorted(folder.glob("*.musicxml")) if folder.is_dir() else ():
        if p not in keep and _ours(p):
            for q in (p, p.with_suffix(".pdf")):
                if q.exists():
                    q.unlink()
                    gone.append(q.name)
    for p in keep:                                        # 谱重写了、这次却没有重排的 PDF 也是旧的
        q = p.with_suffix(".pdf")
        if q.exists() and q.stat().st_mtime < p.stat().st_mtime - 1:
            q.unlink()
            gone.append(q.name)
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
    return gone


def export_song(song, base, parts=None):
    """一首曲子 → MIDI、MusicXML、PDF 总谱（实际音高）。parts=True 另出每件乐器的移调分谱；
    不写时，输入说明是演出、教学或列了 players 就出。写完照谱读一遍和源码对账；再让 MuseScore 把排好的谱写回来，和 MusicXML 逐音比。对不上的一条条说出来；分谱文件夹里过期的旧谱清掉。
    返回一行一个路径的文字；没有 MuseScore 时说明缺 PDF，不算失败。"""
    from .readback import proof, read
    base = Path(base)
    base.parent.mkdir(parents=True, exist_ok=True)
    tracks, meta, say = song_tracks(song)
    out = [str(X.to_midi(tracks, {k: v for k, v in meta.items() if k != "repeats"}, f"{base}.mid"))]
    st, sm = score_parts(tracks, meta)
    xml = X.to_musicxml(st, sm, f"{base}.musicxml")
    out.append(str(xml))
    bad = proof(read(xml), tracks, meta)
    if bad:
        say.append(f"（乐谱自检有 {len(bad)} 处和写的对不上，属于导出的毛病：{'；'.join(q[2] for q in bad[:5])}{'……' if len(bad) > 5 else ''}）")
    have = X.musescore()
    out.append(str(xml.with_suffix(".pdf")) if have else "（没有 PDF：没找到 MuseScore 4；装上它或设 YUE_MUSESCORE 就会一起排出来）")
    brief = song.brief if isinstance(getattr(song, "brief", None), dict) else {}
    if parts is None:
        parts = bool(brief.get("players") or brief.get("use") in ("演出", "教学"))
    parts = parts and len(st) > 1
    d, made = base.parent / f"{base.name}_分谱", []
    for t in st if parts else ():
        name = re.sub(r'[\\/:*?<>|"]', "_", t["name"])
        while d / f"{name}.musicxml" in made:
            name += "′"
        p = X.to_musicxml([t], dict(sm, subtitle=t["name"]), d / f"{name}.musicxml", transposed=True)
        made.append(p)
        out.append(str(p.with_suffix(".pdf") if have else p))
    if have and (bad := X.typeset([xml, *made])):
        say.append(f"（PDF 有 {len(bad)} 处和 MusicXML 不一样，是排版这一步走了样，别拿这份 PDF 发谱：{'；'.join(bad[:5])}{'……' if len(bad) > 5 else ''}）")
    _sweep(d, made)
    return "\n".join(out + say)
