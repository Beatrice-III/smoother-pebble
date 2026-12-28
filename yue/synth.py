"""可编程合成器音源。

    synth("acid")                               预设
    synth("acid", filter__cutoff=500, glide=.1) 预设 + 覆盖（"__" 等于 "."）
    synth([{"osc":"saw", "filter":{"type":"lp24","cutoff":900}}], gain=-6)   自己搭

信号流（每层）：osc → ring → filter（可串多级）→ drive → env（音量包络）→ pan；
各层相加 → master_drive → width → gain。调制只有两种来源：modenv（包络）和 lfo，都用 to 指定目标。

覆盖路径：
    filter.cutoff=800      所有带滤波器的层        L0.filter.cutoff=800   只改第 0 层
    cutoff=800             同上的简写；另有 res attack hold decay sustain release
                           滤波器串联时不写序号只改低通那级（没有低通就改第一级），要改别的写 filter.1.cutoff
    lfo.rate=4             该层所有 LFO            L1.lfo.0.rate=4        第 1 层第 0 个 LFO
Note.p 用同一套写法，只对那一个音生效。
"""
import copy
import difflib
import functools
import math
import os
import sys
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from numba import njit

from .grid import YueError
from .ir import SR, Note, curve, sample_curve

CTL = 16                      # 控制率 = 采样率/16（3 kHz），听感上连续
P = namedtuple("P", "default lo hi unit doc")
_C = "，可走曲线"

# ───────────────────────── 参数表（文档与校验都从这里生成） ─────────────────────────
ENV = {
    "a": P(0.003, 0, 60, "s", "起音"), "h": P(0.0, 0, 60, "s", "保持"),
    "d": P(0.2, 0, 60, "s", "衰减"), "s": P(1.0, 0, 1, "", "延音电平"),
    "r": P(0.08, 0, 60, "s", "松开后的释音"),
    "curve": P(4.0, 0, 12, "", "衰减/释音弯度：0 直线，4 自然指数，8 很陡"),
    "acurve": P(1.0, -8, 8, "", "起音弯度：正=先快后慢，负=先慢后快"),
    "gate": P(True, None, None, "bool", "False=打击式，一触发就走完 a+h+d，不理会音长"),
    "rel": P(False, None, None, "bool", "True=a/h/d 的单位改成“音长的倍数”（做随段落长度伸缩的上升音效）"),
}
TARGETS = {"pitch": "半音", "cutoff": "八度（第一级滤波器）", "amp": "0..1 颤音深度", "pan": "-1..1",
           "pw": "脉宽 0..1", "pos": "波表/颗粒位置 0..1", "index": "FM 指数倍率（1=翻倍）",
           "vowel": "元音 0..4", "sync": "硬同步比（加到 ratio 上）", "ring": "环形调制混合 0..1"}
MODENV = {"to": P("cutoff", None, None, "|".join(TARGETS), "目标"),
          "depth": P(1.0, -96, 96, "目标的单位", "深度"), **ENV,
          "s": P(0.0, 0, 1, "", "延音电平"), "a": P(0.0, 0, 60, "s", "起音")}
LFO = {"to": P("pitch", None, None, "|".join(TARGETS), "目标"),
       "rate": P(5.0, 0.001, 60, "Hz", "速率" + _C), "depth": P(0.2, -96, 96, "目标的单位", "深度" + _C),
       "shape": P("sine", None, None, "sine|tri|saw|square|sh|drift", "波形；sh=采样保持，drift=平滑随机漂移"),
       "delay": P(0.0, 0, 30, "s", "延迟"), "fade": P(0.0, 0, 30, "s", "渐入"),
       "phase": P(-1.0, -1, 1, "周", "起始相位，-1=随机")}
FILTER = {"type": P("lp24", None, None, "lp12|lp24|hp|bp|notch|peak|comb|formant", "类型"),
          "cutoff": P(2000.0, 10, 22000, "Hz", "截止/中心频率（comb 为梳齿基频）" + _C),
          "res": P(0.1, 0, 1, "", "共振；comb 为反馈量" + _C),
          "key": P(0.0, -2, 2, "", "键跟踪：1=截止随音高等比移动，以 C4 为基准"),
          "vel": P(1.8, -8, 8, "八度", "力度 0→1 时截止移动的八度数，以 0.7 为基准"),
          "bright": P(2.0, -8, 8, "八度", "Note.bright 每 1 移动的八度数"),
          "gain": P(6.0, -36, 36, "dB", "仅 peak：提升/衰减量"),
          "vowel": P(0.0, 0, 4, "", "仅 formant：a=0 e=1 i=2 o=3 u=4，可插值" + _C),
          "shift": P(0.0, -24, 24, "半音", "仅 formant：声道大小，+3 偏女声，-3 偏男低")}
RING = {"ratio": P(1.5, 0.01, 32, "×音高", "调制频率比"), "hz": P(0.0, 0, 20000, "Hz", ">0 时用固定频率"),
        "mix": P(1.0, 0, 1, "", "混合" + _C)}
OP = {"ratio": P(1.0, 0, 64, "×音高", "频率比"), "hz": P(0.0, 0, 20000, "Hz", ">0 时用固定频率"),
      "index": P(1.0, 0, 40, "弧度", "作调制器=调制指数；作载波=振幅"),
      "to": P(-1, -1, 7, "算子号", "调制哪个算子；-1=直接输出（载波）。只能指向号更小的算子"),
      "fb": P(0.0, 0, 3, "弧度", "自反馈"), "vel": P(0.5, 0, 2, "", "指数随力度变化的程度"),
      "key": P(0.3, 0, 2, "", "指数随音高升高而减小的程度，防止高音刺耳"), **ENV}

LAYER = {
    "name": P("", None, None, "str", "层名，可代替 L0/L1 用在覆盖路径里"),
    "osc": P("saw", None, None, "见振荡器表", "振荡器"),
    "level": P(0.0, -96, 24, "dB", "层电平" + _C),
    "semi": P(0.0, -60, 60, "半音", "移调"), "cents": P(0.0, -100, 100, "音分", "微调"),
    "hz": P(0.0, 0, 20000, "Hz", ">0 时固定频率，不跟音高（鼓用）"),
    "at": P(0.0, 0, 30, "s", "这一层晚多久进"),
    "pan": P(0.0, -1, 1, "", "声像" + _C),
    "drive": P(0.0, 0, 48, "dB", "波形整形推量，0=旁路"),
    "shape": P("tanh", None, None, "tanh|clip|fold|crush", "整形曲线（前三种带 ADAA 抗混叠）"),
    "env": P(ENV, None, None, "dict", "音量包络"), "filter": P(FILTER, None, None, "dict 或 list", "滤波器，list=串联"),
    "modenv": P(MODENV, None, None, "dict 或 list", "调制包络"), "lfo": P(LFO, None, None, "dict 或 list", "低频振荡器"),
    "ring": P(RING, None, None, "dict", "环形调制"),
}
_UNI = {"unison": P(1, 1, 16, "个", "齐奏声部数"), "detune": P(12.0, 0, 200, "音分", "最外侧声部的失谐"),
        "spread": P(0.6, 0, 1, "", "齐奏声部左右铺开"),
        "ratios": P(None, None, None, "list", "直接给各声部频率比，代替 unison/detune（金属簇、和音叠置）"),
        "phase": P(-1.0, -1, 1, "周", "起始相位，-1=随机")}
_SP = {"spread": P(0.6, 0, 1, "", "左右铺开")}
OSC = {
    "sine": ("正弦", {**_UNI, "phase": P(0.0, -1, 1, "周", "起始相位，-1=随机")}),
    "saw": ("锯齿", _UNI), "square": ("方波", _UNI), "tri": ("三角", _UNI),
    "pulse": ("脉冲", {"pw": P(0.5, 0.02, 0.98, "", "脉宽" + _C), **_UNI}),
    "supersaw": ("齐奏锯齿", {**_UNI, "unison": P(7, 1, 16, "个", "齐奏声部数"),
                            "detune": P(16.0, 0, 200, "音分", "最外侧声部的失谐"), "spread": P(0.85, 0, 1, "", "左右铺开")}),
    "additive": ("加法：谐波幅度表", {"harm": P([1.0], None, None, "list", "第 1,2,3… 谐波的振幅"), **_UNI}),
    "wavetable": ("波表扫描", {"frames": P(["sine", "saw"], None, None, "list", "各帧：波形名 | 谐波幅度表 | 单周期 ndarray"),
                              "pos": P(0.0, 0, 1, "", "扫描位置" + _C), **_UNI}),
    "sync": ("硬同步锯齿", {"ratio": P(1.6, 1, 16, "×", "从振荡器/主振荡器频率比" + _C)}),
    "noise": ("噪声", {"color": P("white", None, None, "white|pink|brown", "颜色"),
                     "spread": P(0.5, 0, 1, "", "0=单声道，1=左右完全独立")}),
    "fm": ("FM 算子链", {"ops": P([{"ratio": 1}], None, None, "list", "算子表，见 FM 算子参数")}),
    "pluck": ("Karplus-Strong 拨弦", {
        "decay": P(3.0, 0.02, 60, "s", "C4 的 T60，每高八度缩到 0.7 倍"),
        "damp": P(0.3, 0, 1, "", "高频阻尼：0 钢弦，0.5 尼龙，0.9 闷"),
        "pos": P(0.2, 0.01, 0.5, "", "拨弦位置：0.05 靠琴码（尖），0.5 弦中（空）"),
        "pick": P(0.6, 0, 1, "", "拨片硬度：0 指肚，1 硬拨片")}),
    "modal": ("模态：一组衰减正弦", {
        "table": P("bar", None, None, "见 MODES", "模态表；给了 ratios 就忽略"),
        "ratios": P(None, None, None, "list", "频率比"), "decays": P(None, None, None, "list", "各模态相对衰减"),
        "amps": P(None, None, None, "list", "各模态振幅"),
        "decay": P(1.5, 0.01, 60, "s", "基频 T60（C4），每高八度缩到 0.7 倍；用 hz 时不缩放"),
        "hard": P(0.5, 0, 1, "", "槌硬度：越大高模态越多"), **_SP}),
    "grain": ("颗粒", {"src": P("sine", None, None, "wav 路径|波形名|noise|ndarray", "颗粒素材"),
                     "root": P(60.0, 0, 127, "MIDI", "素材原始音高"), "size": P(0.08, 0.001, 2, "s", "颗粒长度"),
                     "density": P(30.0, 0.1, 2000, "个/s", "密度"), "pos": P(0.0, 0, 1, "", "读取位置" + _C),
                     "scan": P(0.0, -8, 8, "×", "读取位置自动前进速度，1=原速"),
                     "jitter": P(0.05, 0, 10, "s", "读取位置随机量"),
                     "scatter": P(0.0, 0, 48, "半音", "每颗随机音高范围"),
                     "dyn": P(0.0, 0, 40, "dB", "每颗随机音量范围"), **_SP}),
    "sample": ("采样", {"file": P("", None, None, "wav 路径|ndarray", "素材"), "root": P(60.0, 0, 127, "MIDI", "原始音高"),
                      "start": P(0.0, 0, 36000, "s", "起点"), "end": P(0.0, 0, 36000, "s", "终点，0=到结尾"),
                      "slices": P(1, 1, 256, "段", "等分段数"), "slice": P(0, 0, 255, "号", "播放第几段"),
                      "reverse": P(False, None, None, "bool", "反向"),
                      "loop": P(None, None, None, "[起,止]", "循环区间（秒，相对素材开头）"),
                      "xfade": P(0.01, 0, 2, "s", "循环接缝交叉淡化")}),
    "formant": ("人声元音", {"vowel": FILTER["vowel"], "shift": FILTER["shift"],
                          "tense": P(0.5, 0, 1, "", "声门紧张度：0 气声柔和，1 明亮"), **_UNI}),
}
PATCH = {
    "gain": P(0.0, -96, 48, "dB", "整体电平（在预设校准之上加减）"),
    "cal": P(0.0, -96, 48, "dB", "电平校准，预设自带，一般不动"), "width": P(1.0, 0, 2, "", "立体声宽度，0=单声道"),
    "glide": P(None, 0, 5, "s", "连音（~）滑到新音高的时间；不写约 0.045 秒，0 = 当场跳到位，相位不断（芯片琶音）"),
    "mono": P(False, None, None, "bool", "单声部：新音切断旧音"),
    "master_drive": P(0.0, 0, 48, "dB", "各层混合后的 tanh 推量"),
    "vel_db": P(24.0, 0, 60, "dB", "力度 0→1 的响度跨度，0.7 为基准"),
    "bright": P(0.0, -4, 4, "八度", "宏：整体明暗"), "tune": P(0.0, -48, 48, "半音", "宏：整体移调（固定频率的鼓也动）"),
    "attack_x": P(1.0, 0.01, 100, "×", "宏：所有音量起音乘以"), "decay_x": P(1.0, 0.01, 100, "×", "宏：所有衰减乘以"),
    "release_x": P(1.0, 0.01, 100, "×", "宏：所有释音乘以"),
    "range": P((24, 96), None, None, "(lo,hi)", "合理音域"), "cat": P("自定义", None, None, "str", "分类"),
    "doc": P("", None, None, "str", "说明"), "layers": P(None, None, None, "list", "层"),
}
_VOW = {"a": 0.0, "e": 1.0, "i": 2.0, "o": 3.0, "u": 4.0}


# ───────────────────────── 校验与覆盖 ─────────────────────────
def _hint(k, names):
    m = difflib.get_close_matches(str(k), list(names), 1, 0.4)
    return (f"，最接近的是 {m[0]!r}" if m else "") + f"。可用：{', '.join(names)}"


def _check(k, v, p, where):
    """校验单个参数，返回规范化后的值"""
    choices = p.unit.split("|") if isinstance(p.default, str) and "|" in p.unit and "路径" not in p.unit else None
    if choices and v not in choices:
        raise YueError(f"{where}.{k}={v!r} 不是合法值{_hint(v, choices)}")
    if k == "vowel" and isinstance(v, str):
        if v not in _VOW:
            raise YueError(f"{where}.vowel={v!r} 不对，用 a e i o u 或 0..4")
        v = _VOW[v]
    if p.lo is not None and (v is not None or p.default is not None):
        if isinstance(v, (str, bool, dict)) or v is None:
            raise YueError(f"{where}.{k}={v!r} 应为数值（{p.unit}），范围 {p.lo}..{p.hi}")
        if not np.isscalar(v):
            if "可走曲线" not in p.doc:
                raise YueError(f"{where}.{k} 只收单个数值（{p.unit}），范围 {p.lo}..{p.hi}，收到 {v!r}")
            v = curve(v)
        x = np.asarray(v)[..., 1] if np.ndim(v) else v
        if np.min(x) < p.lo or np.max(x) > p.hi or not np.all(np.isfinite(x)):
            raise YueError(f"{where}.{k}={v!r} 越界，合法范围 {p.lo}..{p.hi} {p.unit}（{p.doc}）")
    return v


def _fill(spec, d, where):
    if not isinstance(d, dict):
        raise YueError(f"{where} 应为 dict，收到 {type(d).__name__}：{d!r}")
    for k in d:
        if k not in spec:
            raise YueError(f"{where} 没有参数 {k!r}{_hint(k, spec)}")
    return {k: _check(k, d.get(k, p.default), p, where) for k, p in spec.items()}


def _fill_layer(L, i):
    where = f"L{i}"
    if not isinstance(L, dict):
        raise YueError(f"{where} 应为 dict，收到 {L!r}")
    osc = L.get("osc", "saw")
    if osc not in OSC:
        raise YueError(f"{where}.osc={osc!r} 不存在{_hint(osc, OSC)}")
    spec = {**{k: p for k, p in LAYER.items() if not isinstance(p.default, dict)}, **OSC[osc][1]}
    sub = {k: L[k] for k in ("env", "filter", "modenv", "lfo", "ring") if L.get(k)}
    bad = [k for k in L if k not in spec and k not in LAYER]
    if bad:
        raise YueError(f"{where}(osc={osc}) 没有参数 {bad[0]!r}{_hint(bad[0], [*spec, *(k for k in LAYER if k not in spec)])}")
    out = _fill(spec, {k: v for k, v in L.items() if k in spec}, where)
    out["env"] = _fill(ENV, sub.get("env", {}), where + ".env")
    for k, s in (("filter", FILTER), ("modenv", MODENV), ("lfo", LFO)):
        v = sub.get(k, [])
        out[k] = [_fill(s, e, f"{where}.{k}.{j}") for j, e in enumerate(v if isinstance(v, (list, tuple)) else [v])]
    out["ring"] = _fill(RING, sub["ring"], where + ".ring") if "ring" in sub else None
    if osc == "fm":
        out["ops"] = [_fill(OP, o, f"{where}.ops.{j}") for j, o in enumerate(out["ops"])]
        for j, o in enumerate(out["ops"]):
            if o["to"] >= j:
                raise YueError(f"{where}.ops.{j}.to={o['to']}：只能填 -1（直接输出）" + (f"或号更小的算子 0..{j - 1}" if j else "，因为它是第 0 号") + f"")
    if osc == "modal":
        if out["ratios"] is None and out["table"] not in MODES:
            raise YueError(f"{where}.table={out['table']!r} 不存在{_hint(out['table'], MODES)}")
        n = len(out["ratios"]) if out["ratios"] is not None else 0
        for k in ("ratios", "decays", "amps"):
            v = out[k]
            if v is None:
                continue
            if not n:
                raise YueError(f"{where}.{k} 要和 ratios 一起给")
            if len(v) != n or not all(isinstance(q, (int, float)) and q >= (0 if k == "amps" else 1e-6) for q in v) or not any(v):
                raise YueError(f"{where}.{k}={v!r} 不对：要 {n} 个正数，和 ratios 一一对应；amps 是线性振幅（1 最响），不是 dB")
    if osc == "sample" and out["loop"] is not None:
        v = out["loop"]
        if not isinstance(v, (list, tuple)) or len(v) != 2 or not 0 <= v[0] < v[1]:
            raise YueError(f"{where}.loop={v!r} 不对，写 [起, 止]（秒，相对素材的 start）")
    return out


ALIAS = {"cutoff": "filter.cutoff", "res": "filter.res", "attack": "env.a", "hold": "env.h", "decay": "env.d",
         "sustain": "env.s", "release": "env.r"}      # 简写；振荡器自己有同名参数（pluck/modal 的 decay）时以振荡器为准


def _override(patch, key, val):
    """按路径把一个覆盖写进补丁（就地）"""
    path = key.replace("__", ".").split(".")
    layers = patch["layers"]
    for L in layers:                # 单个 dict 与一元 list 等价，路径里都能写序号
        for k in ("filter", "modenv", "lfo"):
            if isinstance(L.get(k), dict):
                L[k] = [L[k]]
    if path[0] in PATCH and len(path) == 1:
        patch[path[0]] = val
        return
    sel = [i for i, L in enumerate(layers) if path[0] == f"L{i}" or (L.get("name") and path[0] == L["name"])]
    if sel:
        path = path[1:]
    else:
        sel = range(len(layers))
    hit, full = False, path
    if len(path) == 1 and path[0] in ALIAS:     # 简写只动主体层：有低通就不碰高通层，不把几毫秒的敲击噪声拉长
        own = [i for i in sel if path[0] in OSC[layers[i].get("osc", "saw")][1]]
        lp = [i for i in sel if any(f.get("type", "lp24") in ("lp12", "lp24") for f in layers[i].get("filter") or [])]
        body = [i for i in sel if (layers[i].get("env") or {}).get("gate", True) or layers[i]["env"].get("d", 1) > .05]
        sel = own or ((lp if ALIAS[path[0]].startswith("filter") else body) or sel)
    for i in sel:
        L = layers[i]
        path = full
        if len(path) == 1 and path[0] in ALIAS and path[0] not in OSC[L.get("osc", "saw")][1]:
            path = ALIAS[path[0]].split(".")
        if not path:
            raise YueError(f"覆盖 {key!r} 只写了层，没写参数")
        nodes = [L]
        ok = path[0] in OSC[L.get("osc", "saw")][1] or path[0] in LAYER
        if len(path) == 1:
            if ok:
                L[path[0]] = val
                hit = True
            continue
        if not ok:
            continue
        for tok in path[:-1]:
            nxt = []
            for nd in nodes:
                c = nd[int(tok)] if isinstance(nd, list) and tok.isdigit() and int(tok) < len(nd) else \
                    nd.setdefault(tok, {}) if isinstance(nd, dict) and tok == "env" else \
                    nd.get(tok) if isinstance(nd, dict) else None
                if tok == "filter" and isinstance(c, list) and c and not path[1].isdigit():
                    c = [f for f in c if f.get("type", "lp24") in ("lp12", "lp24")] or c[:1]
                if c is not None:
                    nxt += c if isinstance(c, list) and not path[path.index(tok) + 1].isdigit() else [c]
            nodes = nxt
        for nd in nodes:
            if isinstance(nd, dict):
                nd[path[-1]] = val
                hit = True
    if not hit:
        if full[0] in ("cutoff", "res", "filter"):
            raise YueError(f"覆盖 {key!r}：选中的层没有滤波器可改。先加一个，如 filter={{'type':'lp12','cutoff':2000}}，"
                             "或用宏 bright=-1 整体变暗")
        names = [*PATCH, *ALIAS, *LAYER, *{k for L in layers for k in OSC[L.get("osc", "saw")][1]}]
        raise YueError(f"覆盖 {key!r} 对不上任何层（共 {len(layers)} 层，振荡器 "
                         f"{[L.get('osc', 'saw') for L in layers]}）{_hint(path[0], names)}")


def _build(patch, over):
    p = copy.deepcopy(patch)
    for k, v in over.items():
        _override(p, k, v)
    out = _fill(PATCH, p, "patch")
    if not out["layers"]:
        raise YueError("补丁至少要有一层 layers=[{...}]")
    out["layers"] = [_fill_layer(L, i) for i, L in enumerate(out["layers"])]
    for L in out["layers"]:
        L["env"]["a"] *= out["attack_x"]
        L["env"]["d"] *= out["decay_x"]
        L["env"]["r"] *= out["release_x"]
        if "decay" in L:
            L["decay"] *= out["decay_x"]
    return out


# ───────────────────────── numba 内核 ─────────────────────────
@njit(cache=True, nogil=True)
def _up(c, n):
    """控制率 → 音频率（线性）"""
    out = np.empty(n)
    for i in range(n):
        j = i // CTL
        f = (i - j * CTL) / CTL
        out[i] = c[j] + (c[j + 1] - c[j]) * f
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _osc(inc, tabs, pos, pw, use_pw, ph0, ratio, gl, gr):
    """多声部波表振荡器。tabs[帧, 层级, 4096+3]；层级按谐波数每半个八度一档。"""
    n = len(inc)
    out = np.zeros((n, 2), np.float32)
    F, LV, N = tabs.shape[0], tabs.shape[1], tabs.shape[2] - 3
    for v in range(len(ph0)):
        ph = ph0[v]
        for b in range(0, n, 64):
            lev = int(math.ceil(2 * math.log2(max(1024 * inc[b] * ratio[v] / 0.475, 1e-9))))
            lev = min(max(lev, 0), LV - 1)
            if inc[b] * ratio[v] > 0.475:
                for i in range(b, min(b + 64, n)):
                    ph += inc[i] * ratio[v]
                ph -= math.floor(ph)
                continue
            for i in range(b, min(b + 64, n)):
                fp = pos[i // CTL] * (F - 1) if F > 1 else 0.0
                f0 = min(int(fp), F - 1)
                s = 0.0
                for q in range(2 if use_pw else 1):
                    x = ph + (pw[i // CTL] if q else 0.0)
                    x = (x - math.floor(x)) * N
                    k = int(x)
                    if k >= N:
                        k = 0
                    t = x - k
                    w0 = -t * (t - 1) * (t - 2) / 6
                    w1 = (t + 1) * (t - 1) * (t - 2) / 2
                    w2 = -(t + 1) * t * (t - 2) / 2
                    w3 = (t + 1) * t * (t - 1) / 6
                    T = tabs[f0, lev]
                    y = w0 * T[k] + w1 * T[k + 1] + w2 * T[k + 2] + w3 * T[k + 3]
                    if F > 1 and f0 < F - 1:
                        T = tabs[f0 + 1, lev]
                        z = w0 * T[k] + w1 * T[k + 1] + w2 * T[k + 2] + w3 * T[k + 3]
                        y += (z - y) * (fp - f0)
                    s += -y if q else y
                out[i, 0] += s * gl[v]
                out[i, 1] += s * gr[v]
                ph += inc[i] * ratio[v]
                if ph >= 1.0:
                    ph -= math.floor(ph)
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _sync(inc, ratio, os):
    """硬同步锯齿，os 倍过采样 + polyBLEP"""
    n = len(inc)
    y = np.zeros(n * os + 1)
    m = s = 0.0
    for i in range(n * os):
        a = inc[i // os] / os
        b = a * ratio[i // os // CTL]
        m += a
        s += b
        c = 0.0
        if s >= 1.0:
            s -= 1.0
            t = min(s / b, 1.0)
            c += (1 - t) ** 2
            y[i] -= t * t
        if m >= 1.0:
            m -= 1.0
            t = m / a
            e = s - t * b
            e -= math.floor(e)
            h = -2 * e
            c -= h * (1 - t) ** 2 / 2
            y[i] += h * t * t / 2
            s = t * b
        y[i + 1] = 2 * s - 1 + c
    return y


@njit(cache=True, fastmath=True, nogil=True)
def _decim(x, h, M, n):
    """FIR 抽取，线性相位、已对齐延迟"""
    out = np.zeros(n)
    c, K, X = len(h) // 2, len(h), len(x)
    for i in range(n):
        s = 0.0
        j0 = i * M - c
        for k in range(max(0, -j0), min(K, X - j0)):
            s += h[k] * x[j0 + k]
        out[i] = s
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _fm(inc, amp, ratio, hz, to, fb, sr):
    """算子链，2 倍过采样。amp[算子, 控制点]"""
    n, K = len(inc), len(ratio)
    out = np.zeros(2 * n)
    ph, y1, y2, mod = np.zeros(K), np.zeros(K), np.zeros(K), np.zeros(K)
    for i in range(2 * n):
        c = i // (2 * CTL)
        f = (i - c * 2 * CTL) / (2 * CTL)
        mod[:] = 0
        s = 0.0
        for k in range(K - 1, -1, -1):
            a = amp[k, c] + (amp[k, c + 1] - amp[k, c]) * f
            y = math.sin(6.283185307179586 * ph[k] + mod[k] + fb[k] * 0.5 * (y1[k] + y2[k]))
            y2[k], y1[k] = y1[k], y
            if to[k] < 0:
                s += a * y
            else:
                mod[to[k]] += a * y
            ph[k] += (hz[k] / sr if hz[k] > 0 else inc[i >> 1] * ratio[k]) * 0.5
            ph[k] -= math.floor(ph[k])
        out[i] = s
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _ks(inc, exc, t60, damp, sr):
    """Karplus-Strong：分数延迟（4 点拉格朗日）+ 单极点阻尼，已补偿滤波器相位延迟"""
    n = len(inc)
    y = np.zeros(n)
    M = 1 << 13
    buf = np.zeros(M)
    lp, D, g = 0.0, 100.0, 1.0
    for i in range(n):
        if i % CTL == 0:
            w = 6.283185307179586 * inc[i]
            pd = math.atan2(damp * math.sin(w), 1 - damp * math.cos(w)) / w
            D = min(max(1 / inc[i] - pd, 2.0), M - 4.0)
            mag = (1 - damp) / math.sqrt(1 - 2 * damp * math.cos(w) + damp * damp)
            g = min(10 ** (-3 / (inc[i] * sr * t60)) / mag, 1 / 1.0000001)
        d = int(D)
        t = D - d
        r = i - d
        a, b, c, e = buf[(r + 1) % M], buf[r % M], buf[(r - 1) % M], buf[(r - 2) % M]
        v = (-t * (t - 1) * (t - 2) / 6 * a + (t + 1) * (t - 1) * (t - 2) / 2 * b
             - (t + 1) * t * (t - 2) / 2 * c + (t + 1) * t * (t - 1) / 6 * e)
        lp = (1 - damp) * v + damp * lp
        s = (exc[i] if i < len(exc) else 0.0) + g * lp
        buf[i % M] = s
        y[i] = s
    return y


@njit(cache=True, fastmath=True, nogil=True)
def _modal(inc, ratio, t60, gl, gr, ph0, sr):
    n = len(inc)
    out = np.zeros((n, 2))
    const = inc.min() == inc.max()
    for m in range(len(ratio)):
        if inc[0] * ratio[m] > 0.46 or gl[m] + gr[m] < 1e-6:
            continue
        x, y = math.cos(ph0[m]), math.sin(ph0[m])
        r = 10 ** (-3 / (t60[m] * sr))
        e = min(n, int(t60[m] * sr * 1.4))
        c = s = 0.0
        for i in range(e):
            if i == 0 or (not const and i % CTL == 0):
                w = 6.283185307179586 * min(inc[i] * ratio[m], 0.49)
                c, s = r * math.cos(w), r * math.sin(w)
            out[i, 0] += y * gl[m]
            out[i, 1] += y * gr[m]
            x, y = x * c - y * s, x * s + y * c
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _read(src, x, L):
    """4 点三次读取，越界为 0"""
    k = int(math.floor(x))
    if k < 1 or k + 2 >= L:
        return 0.0
    t = x - k
    a, b, c, d = src[k - 1], src[k], src[k + 1], src[k + 2]
    return b + 0.5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)))


@njit(cache=True, fastmath=True, nogil=True)
def _grains(n, src, on, pos, rate, size, gl, gr):
    out = np.zeros((n, 2))
    C, L = src.shape[1], len(src)
    for g in range(len(on)):
        for j in range(min(size, n - on[g])):
            w = 0.5 - 0.5 * math.cos(6.283185307179586 * (j + 0.5) / size)
            x = pos[g] + j * rate[g]
            out[on[g] + j, 0] += w * gl[g] * _read(src[:, 0], x, L)
            out[on[g] + j, 1] += w * gr[g] * _read(src[:, C - 1], x, L)
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _sampler(rate, src, lo, hi, l0, l1, xf):
    n, L, C = len(rate), len(src), src.shape[1]
    out = np.zeros((n, 2))
    x = lo
    for i in range(n):
        for ch in range(2):
            s = src[:, min(ch, C - 1)]
            v = _read(s, x, L)
            if l1 > l0 and x > l1 - xf:
                f = (x - (l1 - xf)) / xf
                v = v * math.cos(f * 1.5707963) + _read(s, x - (l1 - l0), L) * math.sin(f * 1.5707963)
            out[i, ch] = v
        x += rate[i]
        if l1 > l0 and x >= l1:
            x -= l1 - l0
        elif x >= hi:
            break
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _filt(x, mode, fc, res, gain, sr):
    """0 lp12  1 lp24  2 hp  3 bp  4 notch  5 peak  6 comb；TPT/ZDF 结构，系数控制率更新"""
    n = len(x)
    out = np.empty((n, 2), np.float32)
    A = 10 ** (gain / 20)
    if mode == 6:
        M = 1 << 13
        buf = np.zeros((M, 2))
        for i in range(n):
            D = min(max(sr / fc[i // CTL], 2.0), M - 3.0)
            d = int(D)
            t = D - d
            fb = min(res[i // CTL], 0.98)
            for ch in range(2):
                v = buf[(i - d) % M, ch] * (1 - t) + buf[(i - d - 1) % M, ch] * t
                buf[i % M, ch] = x[i, ch] + fb * v
                out[i, ch] = buf[i % M, ch] * (1 - 0.5 * fb)
        return out
    z = np.zeros((2, 4))
    g = k = a1 = G = R = 0.0
    for i in range(n):
        if i % CTL == 0:
            j = i // CTL
            g = math.tan(math.pi * min(max(fc[j], 8.0), 0.46 * sr) / sr)
            if mode == 1:
                k = 3.95 * res[j]
                G = g / (1 + g)
                R = 1 / (1 + k * G ** 4)
            else:
                k = 1 / (0.707 * 30 ** res[j])
                a1 = 1 / (1 + g * (g + k))
        for ch in range(2):
            v = x[i, ch]
            if mode == 1:
                b = 1 / (1 + g)
                S = ((z[ch, 0] * G + z[ch, 1]) * G + z[ch, 2]) * G * b + z[ch, 3] * b
                u = (v * (1 + 0.6 * k) - k * S) * R
                u = u / math.sqrt(1 + 0.12 * u * u)
                for p in range(4):
                    q = (u - z[ch, p]) * G
                    u = q + z[ch, p]
                    z[ch, p] = u + q
                out[i, ch] = u
                continue
            bp = (z[ch, 0] + g * (v - z[ch, 1])) * a1
            lp = z[ch, 1] + g * bp
            z[ch, 0], z[ch, 1] = 2 * bp - z[ch, 0], 2 * lp - z[ch, 1]
            out[i, ch] = (lp if mode == 0 else v - k * bp - lp if mode == 2 else k * bp if mode == 3
                          else v - k * bp if mode == 4 else v + (A - 1) * k * bp)
    return out


_FM = np.array([[650, 1080, 2650, 2900, 3250], [400, 1700, 2600, 3200, 3580], [290, 1870, 2800, 3250, 3540],
                [400, 800, 2600, 2800, 3000], [350, 600, 2700, 2900, 3300]], float)
_FA = np.array([[0, -6, -7, -8, -22], [0, -14, -12, -14, -20], [0, -15, -18, -20, -30],
                [0, -10, -12, -12, -26], [0, -20, -17, -14, -26]], float)
_FB = np.array([[80, 90, 120, 130, 140], [70, 80, 100, 120, 120], [40, 90, 100, 120, 120],
                [40, 80, 100, 120, 120], [40, 60, 100, 120, 120]], float)


@njit(cache=True, fastmath=True, nogil=True)
def _vowel(x, vow, scale, F, A, B, sr):
    """5 个并联带通共振峰，元音之间插值"""
    n = len(x)
    out = np.zeros((n, 2), np.float32)
    for f in range(5):
        z = np.zeros((2, 2))
        g = k = a1 = am = 0.0
        for i in range(n):
            if i % CTL == 0:
                v = min(max(vow[i // CTL], 0.0), 4.0)
                a = min(int(v), 3)
                t = v - a
                fc = (F[a, f] + (F[a + 1, f] - F[a, f]) * t) * scale
                bw = (B[a, f] + (B[a + 1, f] - B[a, f]) * t) * 1.3
                am = 10 ** ((A[a, f] + (A[a + 1, f] - A[a, f]) * t) / 20) * (-1 if f % 2 else 1)
                g = math.tan(math.pi * min(fc, 0.45 * sr) / sr)
                k = bw / fc
                a1 = 1 / (1 + g * (g + k))
            for ch in range(2):
                bp = (z[ch, 0] + g * (x[i, ch] - z[ch, 1])) * a1
                lp = z[ch, 1] + g * bp
                z[ch, 0], z[ch, 1] = 2 * bp - z[ch, 0], 2 * lp - z[ch, 1]
                out[i, ch] += am * k * bp
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _over(x, h):
    """2 倍上采样，线性相位、延迟已对齐"""
    n, c = len(x), len(h) // 2
    out = np.zeros((2 * n, 2), np.float32)
    for ch in range(2):
        for i in range(2 * n):
            s = 0.0
            for k in range((i + c) % 2, len(h), 2):
                j = (i + c - k) >> 1
                if 0 <= j < n:
                    s += h[k] * x[j, ch]
            out[i, ch] = 2 * s
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _dcblock(x, sr):
    r = math.exp(-2 * math.pi * 6 / sr)
    out = np.empty_like(x)
    for ch in range(2):
        a = b = 0.0
        for i in range(len(x)):
            b = x[i, ch] - a + r * b
            a = x[i, ch]
            out[i, ch] = b
    return out


def _drive(x, shape, db, sr):
    """波形整形：2 倍过采样 + ADAA，去直流"""
    mode, g, n = ["tanh", "clip", "fold", "crush"].index(shape), 10 ** (db / 20), len(x)
    if mode == 3:
        return _shape(x, 3, g)
    y = _shape(_over(x, _fir(2)), mode, g)
    y = np.stack([_decim(y[:, c].astype(np.float64), _fir(2), 2, n) for c in (0, 1)], 1).astype(np.float32)
    return _dcblock(y, sr)


def _vowel_makeup(v, scale, f0, slope):
    """基频碰上共振峰时会突然变响（真歌手会收力）：按谐波与共振峰的重合度抵消八成"""
    a = min(int(max(v, 0)), 3)
    w = min(max(v - a, 0), 1)
    F, A, B = ((1 - w) * T[a] + w * T[a + 1] for T in (_FM, _FA, _FB))
    f = f0 * np.arange(1, max(2, int(6000 / f0)) + 1)
    q = 1j * f[:, None] * B * 1.3
    H = (10 ** (A / 20) * [1, -1, 1, -1, 1] * q / ((F * scale) ** 2 - f[:, None] ** 2 + q * scale)).sum(1)
    return 0.5 * (np.sqrt(np.sum((np.abs(H) * np.arange(1, len(f) + 1) ** -slope) ** 2)) + 1e-4) ** -0.8


@njit(cache=True, fastmath=True, nogil=True)
def _shape(x, mode, g):
    """0 tanh 1 clip 2 fold：一阶 ADAA；3 crush：位深/采样率降低（故意带混叠）"""
    n = len(x)
    out = np.empty((n, 2), np.float32)
    norm = 1 / math.tanh(g) if mode == 0 else 1.0
    for ch in range(2):
        u0 = F0 = 0.0
        if mode == 2:
            F0 = -1.0
        hold, step, lv = 0.0, max(1.0, g / 2), 2 ** max(3.0, 12 - 1.4 * g)
        cnt = 0.0
        for i in range(n):
            if mode == 3:
                cnt += 1
                if cnt >= step:
                    cnt -= step
                    hold = round(x[i, ch] * lv) / lv
                out[i, ch] = hold
                continue
            u = x[i, ch] * g
            m = 0.5 * (u + u0)
            if mode == 0:
                a = abs(u)
                F1 = a + math.log1p(math.exp(-2 * a)) - 0.6931471805599453
                y = (F1 - F0) / (u - u0) if abs(u - u0) > 1e-4 else math.tanh(m)
            elif mode == 1:
                a = abs(u)
                F1 = 0.5 * u * u if a <= 1 else a - 0.5
                y = (F1 - F0) / (u - u0) if abs(u - u0) > 1e-4 else min(max(m, -1.0), 1.0)
            else:
                F1 = -math.cos(u)
                y = (F1 - F0) / (u - u0) if abs(u - u0) > 1e-4 else math.sin(m)
            u0, F0 = u, F1
            out[i, ch] = y * norm
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _tilt(x, db, sr):
    """没有滤波器的层用它响应明暗：1.8 kHz 以上搁架，db 在控制率"""
    a = 1 - math.exp(-2 * math.pi * 1800 / sr)
    out = np.empty_like(x)
    for ch in range(2):
        lp = 0.0
        for i in range(len(x)):
            lp += a * (x[i, ch] - lp)
            out[i, ch] = lp + (x[i, ch] - lp) * 10 ** (db[i // CTL] / 20)
    return out


@njit(cache=True, fastmath=True, nogil=True)
def _color(w, kind):
    out = np.empty_like(w)
    for ch in range(w.shape[1]):
        a = b = c = d = 0.0
        for i in range(len(w)):
            x = w[i, ch]
            if kind == 1:       # Kellet 粉噪
                a = 0.99765 * a + x * 0.0990460
                b = 0.96300 * b + x * 0.2965164
                c = 0.57000 * c + x * 1.0526913
                out[i, ch] = (a + b + c + x * 0.1848) * 0.33
            else:
                d = 0.998 * d + 0.0632 * x
                out[i, ch] = d
    return out


# ───────────────────────── 波表与素材 ─────────────────────────
_N, _LV = 4096, 21


def _harm(name):
    h = np.arange(1, 1025, dtype=float)
    odd = h % 2 == 1
    return {"sine": (h == 1) * 1.0, "saw": -2 / np.pi / h, "square": odd * 4 / np.pi / h,
            "tri": odd * 8 / np.pi ** 2 / h ** 2 * np.where(h % 4 == 1, 1, -1)}[name]


@functools.lru_cache(64)
def _table(key):
    """谐波幅度（正弦相位）→ [层级, 4096+3]，首尾各补点供三次插值"""
    if isinstance(key, bytes):
        spec = np.fft.rfft(np.frombuffer(key, np.float64))[1:]
        b = np.zeros(1024, complex)
        m = min(1024, len(spec))
        b[:m] = spec[:m] * 2 / (len(spec) * 2) * 1j
    elif isinstance(key, str):
        b = _harm(key).astype(complex)
    else:
        b = np.zeros(1024, complex)
        b[:len(key)] = key[:1024]
    out = np.empty((_LV, _N + 3), np.float32)
    for lv in range(_LV):
        H = max(1, int(1024 / 2 ** (lv / 2)))
        S = np.zeros(_N // 2 + 1, complex)
        S[1:H + 1] = b[:H] * -0.5j * _N
        w = np.fft.irfft(S, _N)
        out[lv] = np.concatenate([w[-1:], w, w[:2]])
    return out


def _frame(f, where):
    if isinstance(f, str):
        if f not in ("sine", "saw", "square", "tri"):
            raise YueError(f"{where} 波形 {f!r} 不存在{_hint(f, ['sine', 'saw', 'square', 'tri'])}")
        return _table(f)
    if isinstance(f, np.ndarray):
        return _table(f.astype(np.float64).tobytes())
    return _table(tuple(float(x) for x in f))


@functools.lru_cache(8)
def _load(path, sr):
    import soundfile as sf
    if not os.path.exists(path):
        raise YueError(f"采样文件不存在：{os.path.abspath(path)}")
    x, s = sf.read(path, dtype="float32", always_2d=True)
    if s != sr:
        from scipy.signal import resample_poly
        g = math.gcd(s, sr); x = resample_poly(x, sr // g, s // g, axis=0).astype(np.float32)
    return x[:, :2].astype(np.float64)


def _source(src, sr, root):
    """颗粒素材：文件 / 数组 / 内部波形（2 秒，root 音高）"""
    if isinstance(src, np.ndarray):
        return src.reshape(len(src), -1).astype(np.float64)
    if src == "noise":
        return np.random.default_rng(1).standard_normal((2 * sr, 2)) * 0.5
    if src in ("sine", "saw", "square", "tri"):
        n = 2 * sr
        one = np.ones(1)
        return _osc(np.full(n, _hz(root) / sr), _table(src)[None], np.zeros(n // CTL + 2), np.zeros(1), False,
                    np.zeros(1), one, one, one).astype(np.float64)
    return _load(str(src), sr)


def _cymbal(n, lo, hi, seed):
    r = np.random.default_rng(seed)
    f = np.sort(lo * (hi / lo) ** (r.random(n) ** 0.75))
    return f, (f / lo) ** -0.45 * r.uniform(0.6, 1.4, n), r.uniform(0.3, 1.0, n) * (f / lo) ** 0.1


# 频率比、相对衰减、振幅
MODES = {
    "bar": ([1, 4, 10, 18.6], [1, .28, .12, .06], [1, .28, .1, .05]),                      # 马林巴类（调过音的木条）
    "xylo": ([1, 3, 6.2, 10.8], [1, .45, .25, .12], [1, .5, .3, .15]),
    "tine": ([1, 5.42, 12.1, 21.3], [1, .22, .1, .05], [1, .22, .1, .05]),                 # 拇指琴：压条使比例偏离理想悬臂梁，取近似值
    "reed": ([1, 6.27, 17.55, 34.39], [1, .2, .08, .04], [1, .25, .1, .04]),               # 八音盒簧片：理想悬臂梁（cos·cosh=-1 的解）
    "bell": ([.5, 1, 1.183, 1.506, 2, 2.514, 2.662, 3.011, 4.166, 5.433],
             [1.6, 1, .8, .7, .75, .4, .38, .3, .2, .12], [.45, 1, .55, .45, .8, .35, .3, .3, .25, .15]),
    "tubular": ([.224, .617, 1.21, 2, 2.99, 4.17, 5.56], [1.3, 1.2, 1.1, 1, .8, .6, .45], [.12, .25, .45, 1, .8, .55, .3]),   # 管钟：自由棒第 4–6 模态近 2:3:4，听到的敲击音是第 4 模态低八度，故以它为 1
    "glass": ([1, 2.32, 4.25, 6.63, 9.38], [1, .55, .35, .2, .12], [1, .35, .2, .1, .05]),
    "membrane": ([1, 1.594, 2.136, 2.296, 2.653, 2.918, 3.156, 3.5, 3.6], [1, .7, .55, .5, .42, .36, .3, .28, .25],
                 [1, .55, .42, .3, .3, .22, .2, .15, .13]),
    "block": ([1, 1.47, 2.09, 2.56, 3.9], [1, .8, .5, .4, .25], [1, .6, .4, .3, .2]),
    "cymbal": _cymbal(150, 1, 38, 5), "ride": _cymbal(70, 1, 24, 9),
}


def _hz(m):
    return 440.0 * 2.0 ** ((np.asarray(m, float) - 69) / 12)


@functools.lru_cache(4)
def _fir(M):
    from scipy.signal import firwin
    return firwin(32 * M + 1, 0.92 / M, window=("kaiser", 8.0))


# ───────────────────────── 控制信号 ─────────────────────────
def _bend(x, c):
    return x if abs(c) < 1e-3 else (1 - np.exp(-c * x)) / (1 - math.exp(-c))


def _env_len(e, gate):
    k = gate if e["rel"] else 1.0
    return (e["a"] + e["h"] + e["d"]) * k if not e["gate"] else gate + e["r"]


def _env(e, t, gate):
    k = gate if e["rel"] else 1.0
    a, h, d = max(e["a"] * k, 1e-5), e["h"] * k, max(e["d"] * k, 1e-5)

    def body(t):
        up = _bend(np.clip(t / a, 0, 1), e["acurve"])
        return up * (1 - (1 - e["s"]) * _bend(np.clip((t - a - h) / d, 0, 1), e["curve"]))
    y = body(t)
    if e["gate"]:
        off = t > gate
        y[off] = body(np.array([gate]))[0] * (1 - _bend(np.clip((t[off] - gate) / max(e["r"], 1e-5), 0, 1), e["curve"]))
    return y


def _val(v, t):
    return np.full(len(t), float(v)) if np.isscalar(v) else sample_curve(v, t)


def _lfo(l, t, rng):
    """返回 -1..1（已乘深度和渐入）"""
    dt = t[1] - t[0]
    rate = _val(l["rate"], t)
    ph = np.concatenate([[0], np.cumsum(rate[:-1]) * dt]) + (rng.random() if l["phase"] < 0 else l["phase"])
    s, f = l["shape"], ph % 1
    if s in ("sh", "drift"):
        r = rng.uniform(-1, 1, int(ph[-1]) + 4)
        k = ph.astype(int)
        y = r[k] if s == "sh" else r[k] + (r[k + 1] - r[k]) * (f * f * (3 - 2 * f))
    else:
        y = {"sine": np.sin(2 * np.pi * f), "tri": 1 - 4 * np.abs((f + .25) % 1 - .5), "saw": 2 * f - 1,
             "square": np.where(f < .5, 1.0, -1.0)}[s]
    if l["delay"] or l["fade"]:
        y = y * np.clip((t - l["delay"]) / max(l["fade"], 1e-3), 0, 1)
    return y * _val(l["depth"], t)


# ───────────────────────── 单层渲染 ─────────────────────────
def _voices(L, rng):
    """齐奏声部的频率比、相位、左右增益（等功率）"""
    if L["ratios"] is not None:
        ratio = np.asarray(L["ratios"], float)
    else:
        n = int(L["unison"])
        ratio = 2 ** (L["detune"] * (np.linspace(-1, 1, n) if n > 1 else np.zeros(1)) / 1200)
    n = len(ratio)
    ph = rng.random(n) if L["phase"] < 0 else np.full(n, L["phase"] % 1.0)
    # 交替排布：高低失谐声部左右交错，避免一边偏高一边偏低
    pan = np.zeros(n) if n == 1 else np.linspace(-1, 1, n)[np.argsort(np.arange(n) * 7 % n, kind="stable")] * L["spread"]
    th = (pan + 1) * np.pi / 4
    k = 1 / math.sqrt(n)
    return ph, ratio, np.cos(th) * k * 1.41421356, np.sin(th) * k * 1.41421356


def _render_layer(L, patch, note, gate, sr, rng):
    o, e = L["osc"], L["env"]
    dur = _env_len(e, gate)
    n = max(int(dur * sr), 32)
    t = np.arange(n // CTL + 2) * (CTL / sr)
    mod = {}
    for m in L["modenv"]:
        mod[m["to"]] = mod.get(m["to"], 0) + m["depth"] * _env(m, t, gate)
    for l in L["lfo"]:
        mod[l["to"]] = mod.get(l["to"], 0) + _lfo(l, t, rng)
    vel = note.vel - 0.7
    bright = patch["bright"] / 2 + (sample_curve(note.bright, t) if note.bright is not None else 0.0)

    struck = o in ("fm", "modal")                           # 敲、拨出来的声音没有两下相同：每次的音高、各泛音强弱都差一点
    base = 69 + 12 * math.log2(L["hz"] / 440) if L["hz"] > 0 else sample_curve(note.pitch, t)
    pm = base + L["semi"] + L["cents"] / 100 + patch["tune"] + mod.get("pitch", 0) + (.016 * float(np.clip(rng.normal(), -2, 2)) if struck else 0) + np.zeros(len(t))
    p0 = float(np.median(pm))
    inc = _up(np.minimum(_hz(pm) / sr, 0.49), n)
    if pm.min() == pm.max():
        inc[:] = inc[0]

    # 振荡器 → x (n,2)
    if o in ("sine", "saw", "square", "tri", "supersaw", "pulse", "additive", "wavetable", "formant"):
        ph, ratio, gl, gr = _voices(L, rng)
        pos, pw = np.zeros(len(t)), np.zeros(len(t))
        if o == "wavetable":
            tabs = np.stack([_frame(f, "frames") for f in L["frames"]])
            pos = np.clip(_val(L["pos"], t) + mod.get("pos", 0), 0, 1)
        elif o == "additive":
            tabs = _frame(L["harm"], "harm")[None]
        elif o == "formant":
            tabs = _table(tuple(np.arange(1, 400) ** -(1.9 - 0.9 * L["tense"])))[None]
        else:
            tabs = _table({"supersaw": "saw", "pulse": "saw"}.get(o, o))[None]
        if o == "pulse":
            pw = np.clip(_val(L["pw"], t) + mod.get("pw", 0), 0.02, 0.98)
        x = _osc(inc, tabs, pos, pw, o == "pulse", ph, ratio, gl, gr)
        if o == "formant":
            v = _val(L["vowel"], t) + mod.get("vowel", 0)
            x = _vowel(x, v, 2 ** (L["shift"] / 12), _FM, _FA, _FB, sr) * _vowel_makeup(
                float(np.median(v)), 2 ** (L["shift"] / 12), float(_hz(p0)), 1.9 - 0.9 * L["tense"])
    elif o == "noise":
        s = L["spread"]
        w = rng.standard_normal((n, 2 if s > 0 else 1), dtype=np.float32) * 0.4
        if s > 0:
            w = np.stack([w[:, 0], w[:, 0] * math.sqrt(1 - s * s) + w[:, 1] * s], 1)
        else:
            w = np.repeat(w, 2, 1)
        x = w if L["color"] == "white" else _color(w, 1 if L["color"] == "pink" else 2)
    elif o == "sync":
        y = _sync(inc, np.clip(_val(L["ratio"], t) + mod.get("sync", 0), 1, 32), 8)
        x = _decim(y, _fir(8), 8, n)
    elif o == "fm":
        ops = L["ops"]
        amp = np.empty((len(ops), len(t)))
        for k, op in enumerate(ops):
            amp[k] = op["index"] * _env(op, t, gate)
            if op["to"] >= 0:
                amp[k] *= 2 ** (.22 * float(np.clip(rng.normal(), -2, 2)))
                amp[k] *= (2 ** (vel * 2 * op["vel"] - op["key"] * (p0 - 60) / 12 + bright)
                           * np.maximum(1 + mod.get("index", 0), 0))
        y = _fm(inc, amp, *(np.array([op[k] for op in ops], float) for k in ("ratio", "hz")),
                np.array([op["to"] for op in ops]), np.array([op["fb"] for op in ops], float), sr)
        x = _decim(y, _fir(2), 2, n)
    elif o == "pluck":
        per = max(int(1 / inc[0]), 4)
        w = rng.standard_normal(per)
        pick = float(np.clip(L["pick"] + vel * 0.6 + 0.4 * np.mean(bright), 0, 1))
        # 拨片软硬：对激励做环形低通，不改变音高
        S = np.fft.rfft(w) / (1 + (np.arange(per // 2 + 1) * inc[0] * sr / (500 * 24 ** pick)) ** 2)
        S[0] = 0
        w = np.fft.irfft(S, per)
        w = w - np.roll(w, max(1, int(per * L["pos"])))
        w *= 0.35 / (np.sqrt(np.mean(w * w)) + 1e-9)
        t60 = L["decay"] * 2 ** (-(p0 - 60) / 24)
        x = _ks(inc, w, t60, L["damp"] * 0.75 * min(1, 0.004 / inc[0]) ** 0.5 if inc[0] > 0.004 else L["damp"] * 0.75, sr)
    elif o == "modal":
        if L["ratios"] is None and L["table"] not in MODES:
            raise YueError(f"modal.table={L['table']!r} 不存在{_hint(L['table'], MODES)}")
        r, dc, am = (np.asarray(v, float) for v in MODES[L["table"]]) if L["ratios"] is None else (
            np.asarray(L["ratios"], float),
            np.asarray(L["decays"] if L["decays"] is not None else 1 / np.sqrt(L["ratios"]), float),
            np.asarray(L["amps"] if L["amps"] is not None else 1 / np.asarray(L["ratios"], float), float))
        if not len(r) == len(dc) == len(am):
            raise YueError(f"modal 的 ratios/decays/amps 长度要一致，现在是 {len(r)}/{len(dc)}/{len(am)}")
        hard = L["hard"] + 0.5 * vel + 0.4 * float(np.mean(bright))
        am = am * r ** ((hard - 0.5) * 1.6)
        am = am * 10 ** (np.clip(rng.normal(0, 2, len(am)), -4, 4) / 20)      # 槌落点每次不同
        am = am / math.sqrt(np.sum(am ** 2))
        dec = L["decay"] * (1 if L["hz"] > 0 else 2 ** (-(p0 - 60) / 24))
        dense = len(r) > 40
        pan = np.where(np.arange(len(r)) % 2, 1, -1) * L["spread"] * np.minimum(1, np.arange(len(r)) / 3)
        ph = rng.uniform(0, 2 * np.pi, len(r)) if dense else np.zeros(len(r))
        x = _modal(inc, r, dec * dc, am * np.cos((pan + 1) * np.pi / 4) * 1.414, am * np.sin((pan + 1) * np.pi / 4) * 1.414, ph, sr)
    elif o == "grain":
        src = _source(L["src"], sr, L["root"])
        m = max(1, rng.poisson(L["density"] * n / sr))
        on = np.sort(rng.integers(0, n, m))
        size = max(8, int(L["size"] * sr))
        tt = on / sr
        ps = (np.interp(tt, t, np.clip(_val(L["pos"], t) + mod.get("pos", 0), 0, 1)) * len(src)
              + tt * sr * L["scan"] + rng.uniform(0, 1, m) * L["jitter"] * sr)
        ps = ps % max(len(src) - size * 2, 1)
        rate = inc[on] * sr / _hz(L["root"]) * 2 ** (rng.uniform(-1, 1, m) * L["scatter"] / 12)
        g = 10 ** (-rng.uniform(0, 1, m) * L["dyn"] / 20) / math.sqrt(max(1, L["density"] * L["size"] * 0.5))
        th = (rng.uniform(-1, 1, m) * L["spread"] + 1) * np.pi / 4
        x = _grains(n, src, on, ps, rate, size, g * np.cos(th) * 1.414, g * np.sin(th) * 1.414)
    else:  # sample
        src = L["file"] if isinstance(L["file"], np.ndarray) else _load(str(L["file"]), sr)
        src = src.reshape(len(src), -1).astype(np.float64)
        lo, hi = L["start"] * sr, (L["end"] * sr or len(src))
        if not lo < min(hi, len(src)):
            raise YueError(f"sample 起点 {L['start']} s 不在素材内（素材长 {len(src) / sr:.3f} s，终点 {hi / sr:.3f} s）")
        w = (min(hi, len(src)) - lo) / L["slices"]
        lo, hi = lo + w * (L["slice"] % L["slices"]), lo + w * (L["slice"] % L["slices"] + 1)
        if L["reverse"]:
            src, lo, hi = src[::-1].copy(), len(src) - hi, len(src) - lo
        rate = inc * sr / _hz(L["root"])
        if rate.max() > 1.05:       # 升调先低通，防混叠
            from scipy.signal import butter, sosfiltfilt
            src = sosfiltfilt(butter(8, 0.9 / rate.max(), output="sos"), src, axis=0)
        l0, l1 = (np.array(L["loop"], float) * sr) if L["loop"] is not None else (0.0, 0.0)
        x = _sampler(rate, np.ascontiguousarray(src), float(lo), float(hi), l0, l1, max(L["xfade"] * sr, 1.0))
    if x.ndim == 1:
        x = np.repeat(x[:, None], 2, 1)
    x = x.astype(np.float32, copy=False)

    if L["ring"]:
        r = L["ring"]
        w = np.full(n, r["hz"] / sr) if r["hz"] > 0 else inc * r["ratio"]
        mix = _up(np.clip(_val(r["mix"], t) + mod.get("ring", 0), 0, 1), n)
        x = x * (1 - mix + mix * np.sin(2 * np.pi * np.cumsum(w)))[:, None].astype(np.float32)

    for j, f in enumerate(L["filter"]):
        if f["type"] == "formant":
            x = _vowel(x, _val(f["vowel"], t) + mod.get("vowel", 0), 2 ** (f["shift"] / 12), _FM, _FA, _FB, sr) * 3
            continue
        fc = _val(f["cutoff"], t)
        octs = f["key"] * (pm - 60) / 12 if f["key"] else 0.0
        if f["type"] in ("lp12", "lp24"):
            octs = octs + f["vel"] * vel + f["bright"] * bright
        if j == 0:
            octs = octs + mod.get("cutoff", 0)
        if patch["tune"] and L["hz"] > 0:
            octs = octs + patch["tune"] / 12
        x = _filt(x, ["lp12", "lp24", "hp", "bp", "notch", "peak", "comb"].index(f["type"]), fc * 2.0 ** octs + np.zeros(len(t)),
                  _val(f["res"], t), f["gain"], sr)
    if o not in ("fm", "modal"):                           # 力度也改音色；有低通的层滤波已随力度动，这里只补一半
        db = (8 if vel < 0 else 4) * vel if any(f["type"] in ("lp12", "lp24") for f in L["filter"]) or o == "pluck" else 9 * bright + (12 if vel < 0 else 5) * vel
        if np.any(db):
            x = _tilt(x, db + np.zeros(len(t)), sr)

    if L["drive"] > 0:
        x = _drive(x, L["shape"], L["drive"], sr)

    amp = _env(e, t, gate) * 10 ** (_val(L["level"], t) / 20)
    if "amp" in mod:
        amp = amp * np.clip(1 + mod["amp"], 0, 2)
    amp = _up(amp, n)
    if not (np.isscalar(L["pan"]) and L["pan"] == 0) or "pan" in mod:
        th = (np.clip(_up(_val(L["pan"], t) + mod.get("pan", 0), n), -1, 1) + 1) * np.pi / 4
        return x * np.stack([np.cos(th) * amp, np.sin(th) * amp], 1).astype(np.float32) * 1.4142135
    return x * amp[:, None].astype(np.float32)


# ───────────────────────── 音源 ─────────────────────────
class Synth:
    """实现接口约定里的 Source。用 synth() 构造。"""

    def __init__(self, patch, name="custom"):
        self.name, self._raw, self.patch = name, patch, _build(patch, {})
        self.range = tuple(self.patch["range"])
        self._cache = {}

    def _patch(self, p):
        if not p:
            return self.patch
        k = repr(sorted(p.items(), key=lambda kv: kv[0]))
        if k not in self._cache:
            self._cache[k] = _build(self._raw, p)
        return self._cache[k]

    def render(self, note, sr=SR, rng=None):
        rng = rng if rng is not None else np.random.default_rng(0)
        P_ = self._patch(note.p)
        gate = max(note.dur, 0.001)
        parts = [(int(L["at"] * sr), _render_layer(L, P_, note, gate, sr, rng)) for L in P_["layers"]]
        n = max(o + len(x) for o, x in parts)
        y = np.zeros((n, 2), np.float32)
        for o, x in parts:
            y[o:o + len(x)] += x
        if P_["master_drive"] > 0:
            y = _drive(y, "tanh", P_["master_drive"], sr)
        if P_["width"] != 1:
            m, s = y.mean(1), (y[:, 0] - y[:, 1]) * 0.5 * P_["width"]
            y = np.stack([m + s, m - s], 1)
        db = P_["gain"] + P_["cal"] + P_["vel_db"] * (note.vel - 0.7)
        if note.gain is not None:
            t = np.arange(n // CTL + 2) * (CTL / sr)
            y = y * _up(10 ** ((db + sample_curve(note.gain, t)) / 20), n)[:, None]
        else:
            y = y * 10 ** (db / 20)
        if note.tie:            # 单独渲染连音：柔化起头
            k = min(n, int(0.015 * sr))
            y[:k] *= np.linspace(0, 1, k)[:, None]
        return y.astype(np.float32)

    def render_track(self, notes, sr=SR, rng=None):
        """整轨：把 tie 连成一个长音（音高按 glide 滑过去），mono 时新音切断旧音"""
        rng = rng if rng is not None else np.random.default_rng(0)
        ph = _phrases(sorted(notes, key=lambda n: n.t), self)
        starts = [int(round(p.t * sr)) for p in ph]
        y = np.zeros((0, 2), np.float32)
        # 每个音各拿一个子随机流，多线程也逐样本可重复；分批混入，内存不随音符数增长
        jobs = list(zip(ph, rng.spawn(len(ph))))
        with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as ex:
            for b in range(0, len(jobs), 24):
                for i, x in enumerate(ex.map(lambda j: self.render(j[0], sr, j[1]), jobs[b:b + 24]), b):
                    s = starts[i]
                    if self.patch["mono"] and i + 1 < len(ph) and starts[i + 1] - s < len(x):
                        keep = max(starts[i + 1] - s, 0)
                        x = x[:keep + int(0.006 * sr)]
                        x[keep:] *= np.linspace(1, 0, len(x) - keep, dtype=np.float32)[:, None]
                    if s + len(x) > len(y):
                        y = np.concatenate([y, np.zeros((s + len(x) - len(y) + 20 * sr, 2), np.float32)])
                    y[s:s + len(x)] += x
                    end = max(end, s + len(x)) if i else s + len(x)
        return y[:end] if ph else y


def _phrases(notes, syn):
    out = []
    for n in notes:
        prev = None
        if n.tie:       # 接到最近结束的那个音上（和弦里取音高最近的）
            c = [p for p in out if abs(p.t + p.dur - n.t) < 0.06]
            prev = min(c, key=lambda p: abs(p.pitch[-1, 1] - curve(n.pitch)[0, 1]), default=None)
        if prev is None:
            m = copy.copy(n)
            m.tie, m.pitch, m._v0 = False, curve(n.pitch), n.vel
            out.append(m)
            continue
        T = n.t - prev.t
        pp = syn._patch(prev.p)
        g = 0.012 if pp["glide"] is None else pp["glide"]
        dv = pp["vel_db"] * (n.vel - prev._v0)
        prev.pitch = _join(prev.pitch, curve(n.pitch), T, g)
        if prev.gain is not None or n.gain is not None or dv:
            cur = curve(n.gain if n.gain is not None else 0.0).copy()
            cur[:, 1] += dv
            prev.gain = _join(curve(prev.gain if prev.gain is not None else 0.0), cur, T, 0.02)
        if prev.bright is not None or n.bright is not None:
            prev.bright = _join(curve(prev.bright if prev.bright is not None else 0.0),
                                curve(n.bright if n.bright is not None else 0.0), T, 0.02)
        prev.dur = T + n.dur
    return out


def _join(a, b, T, g):
    """曲线 a 在 T 秒接到曲线 b，中间用 g 秒平滑过渡"""
    a0 = float(sample_curve(a, T))
    b1 = float(sample_curve(b, g))
    s = np.linspace(0, 1, 7)
    mid = np.stack([T + s * g, a0 + (b1 - a0) * s * s * (3 - 2 * s)], 1)
    tail = b[b[:, 0] > g] + [T, 0]
    return np.concatenate([a[a[:, 0] < T], mid, tail])


def synth(preset_or_layers="lead_saw", **over):
    """构造音源。参数：预设名 | 层 dict | 层列表 | 完整补丁 dict；其余关键字为覆盖。"""
    x = preset_or_layers
    if isinstance(x, str):
        if x not in PRESETS:
            raise YueError(f"没有预设 {x!r}{_hint(x, PRESETS)}")
        patch, name = {**PRESETS[x], "cal": GAIN.get(x, 0.0)}, x
    else:
        patch = dict(x) if isinstance(x, dict) and "layers" in x else {"layers": [x] if isinstance(x, dict) else list(x)}
        name = "custom"
    patch = copy.deepcopy(patch)
    for k, v in over.items():
        _override(patch, k, v)
    return Synth(patch, name)


# ───────────────────────── 预设 ─────────────────────────
PRESETS = {}


def _p(name, cat, doc, layers, rng=(24, 96), **kw):
    if cat == "鼓":
        kw.setdefault("vel_db", 18.0)
    PRESETS[name] = {"cat": cat, "doc": doc, "layers": layers, "range": rng, **kw}


def _hit(d, a=0.0, h=0.0, curve=5.0):
    """打击式音量包络"""
    return {"a": a, "h": h, "d": d, "s": 0, "curve": curve, "gate": False}


def _pe(depth, d, curve=5.0, **k):
    return {"to": "pitch", "depth": depth, "d": d, "curve": curve, **k}


def _fe(depth, d, s=0.0, a=0.0, r=0.2, **k):
    return {"to": "cutoff", "depth": depth, "a": a, "d": d, "s": s, "r": r, **k}


def _f(type, cutoff, res=0.1, **k):
    return {"type": type, "cutoff": cutoff, "res": res, **k}


def _noise(level, env, *filters, **k):
    return {"osc": "noise", "level": level, "env": env, "filter": list(filters), **k}


_D = (36, 84)
_METAL = [1, 1.483, 1.8, 2.546, 2.63, 3.897]      # 808 镲的六个方波频率比

# —— 鼓：固定频率，不跟音高（tom、perc_wood 除外）；整体升降用 tune ——
_p("kick_808", "鼓", "808 底鼓：长而圆的正弦尾巴，嘻哈/陷阱/电子流行；稳态约 49 Hz（G1），配别的调用 tune", [
    {"osc": "sine", "hz": 49, "modenv": [_pe(26, .035), _pe(3, .25)], "drive": 3, "env": _hit(.95, .0008, .05, 4)},
    _noise(-24, _hit(.012), _f("lp12", 3500), spread=0)], _D)
_p("kick_909", "鼓", "909 底鼓：紧实有冲击，house/disco；稳态约 51 Hz（近 G#1）", [
    {"osc": "sine", "hz": 51, "modenv": [_pe(30, .06), _pe(7, .16)], "drive": 7, "env": _hit(.42, .0005, .04, 3.5)},
    {"osc": "tri", "hz": 190, "level": -16, "modenv": _pe(24, .02), "env": _hit(.03)},
    _noise(-14, _hit(.012), _f("hp", 1800), _f("lp12", 9000), spread=0)], _D)
_p("kick_techno", "鼓", "硬底鼓：过载、短尾、带低频滚动，techno/硬派电子；稳态约 47 Hz（近 F#1）", [
    {"osc": "sine", "hz": 47, "modenv": [_pe(38, .05, 6), _pe(8, .2)], "drive": 15, "env": _hit(.34, .0005, .07, 3)},
    {"osc": "sine", "hz": 47, "level": -13, "at": .11, "drive": 6, "env": _hit(.3, .06), "lfo": {"to": "amp", "rate": 27, "depth": .3}},
    _noise(-17, _hit(.014), _f("bp", 3800, .2), spread=0)], _D)
_p("kick_acoustic_ish", "鼓", "近似真鼓的底鼓：鼓皮共振 + 毛毡槌头，流行/摇滚/影视", [
    {"osc": "sine", "hz": 58, "modenv": [_pe(12, .03), _pe(3, .12)], "drive": 2, "env": _hit(.3, .001, .02, 4)},
    {"osc": "modal", "table": "membrane", "hz": 68, "decay": .3, "hard": .4, "level": -9, "env": _hit(.4)},
    _noise(-8, _hit(.018), _f("bp", 3200, .15), spread=.1),
    _noise(-11, _hit(.07), _f("lp24", 420), spread=.2)], _D)
_p("snare_808", "鼓", "808 军鼓：两个音头 + 高通噪声，干净偏薄", [
    {"osc": "sine", "hz": 182, "modenv": _pe(7, .02), "env": _hit(.16)},
    {"osc": "sine", "hz": 330, "level": -5, "modenv": _pe(5, .02), "env": _hit(.09)},
    _noise(1, _hit(.22, .001), _f("hp", 1400), _f("lp12", 8500))], _D)
_p("snare_909", "鼓", "909 军鼓：厚身 + 脆响沙带，house/流行", [
    {"osc": "tri", "hz": 188, "modenv": _pe(13, .03), "drive": 4, "env": _hit(.14)},
    {"osc": "tri", "hz": 286, "level": -6, "modenv": _pe(10, .02), "env": _hit(.08)},
    _noise(-3, _hit(.24, .001, .01, 4), _f("hp", 900), _f("lp12", 11000)),
    _noise(-3, _hit(.03), _f("hp", 3500), spread=.2)], _D, master_drive=3)
_p("snare_acoustic", "鼓", "近似真鼓的军鼓：鼓腔模态 + 沙带余响，摇滚/流行", [
    {"osc": "modal", "table": "membrane", "hz": 196, "decay": .22, "hard": .6, "env": _hit(.3)},
    _noise(-4, _hit(.2, .001, .008, 4), _f("peak", 4200, .1, gain=6), _f("hp", 500), _f("lp12", 9500)),
    _noise(-4, _hit(.012), _f("bp", 2600, .1), spread=.1)], _D, master_drive=4)
_clap = [_f("bp", 1250, .28), _f("hp", 600), _f("lp12", 8500)]
_p("clap", "鼓", "拍手：三次错落击掌 + 空间尾音", [
    _noise(0, _hit(.011, .0005), *_clap, spread=.3), _noise(-1, _hit(.011, .0005), *_clap, at=.0105, spread=.5),
    _noise(0, _hit(.012, .0005), *_clap, at=.022, spread=.3), _noise(-3, _hit(.2, .001), *_clap, at=.031, spread=.8)], _D)
_p("hat_closed", "鼓", "闭镲：短而脆（六方波比例同 808，整体高八度）", [
    {"osc": "square", "hz": 410, "ratios": _METAL, "spread": .3, "level": 2, "filter": [_f("bp", 10000, .1), _f("hp", 7000)], "env": _hit(.09)},
    _noise(-7, _hit(.08), _f("hp", 8000), spread=.3)], _D)
_p("hat_open", "鼓", "开镲：嘶声拖尾 0.35 秒", [
    {"osc": "square", "hz": 410, "ratios": _METAL, "spread": .4, "level": 2, "filter": [_f("bp", 10000, .1), _f("hp", 6500)], "env": _hit(.38, 0, .03, 3)},
    _noise(-6, _hit(.36, 0, .02, 3), _f("hp", 7500), spread=.5)], _D)
_p("ride", "鼓", "叮叮镲：清楚的槌点 + 长金属尾音", [
    {"osc": "modal", "table": "ride", "hz": 420, "decay": 6, "hard": .62, "spread": .5, "filter": _f("hp", 450), "env": _hit(2.8, 0, 0, 3)},
    {"osc": "modal", "ratios": [1, 1.52, 2.31], "decays": [1, .7, .5], "amps": [1, .6, .5], "hz": 3150, "decay": .5, "level": -9, "env": _hit(.5)},
    _noise(-15, _hit(.02), _f("hp", 6000), spread=.2)], _D)
_p("crash", "鼓", "碎镲：段落重音，2.5 秒铺开", [
    {"osc": "modal", "table": "cymbal", "hz": 340, "decay": 8, "hard": .72, "spread": .8, "filter": _f("hp", 350), "env": _hit(3.0, .002, 0, 3)},
    _noise(-4, _hit(2.4, .002, 0, 4), _f("hp", 4200), _f("lp12", 13000), spread=.9)], _D)
_p("rim", "鼓", "鼓边：短木质敲击，拉丁/慢歌", [
    {"osc": "modal", "ratios": [1, 2.72, 3.9, 5.3], "decays": [1, .8, .5, .4], "amps": [.8, 1, .5, .3], "hz": 455, "decay": .16, "env": _hit(.18, curve=3)},
    _noise(-14, _hit(.006), _f("hp", 2500), spread=0)], _D)
_p("tom", "鼓", "通鼓：跟音高走，高中低音 48/45/41", [
    {"osc": "sine", "modenv": [_pe(9, .03), _pe(2.5, .2)], "drive": 2, "env": _hit(.5, .0008, .01, 4)},
    {"osc": "modal", "table": "membrane", "semi": 0, "decay": .3, "hard": .5, "level": -8, "spread": .3, "env": _hit(.5)},
    _noise(-17, _hit(.05), _f("bp", 1800, .05), spread=.2)], (36, 60))
_p("shaker", "鼓", "沙锤：柔起柔收的沙声", [
    _noise(0, _hit(.075, .028, 0, 3), _f("bp", 7200, .22), _f("hp", 3500), spread=.35)], _D)
_p("cowbell", "鼓", "808 牛铃：540 与 800 Hz 两个方波", [
    {"osc": "square", "hz": 540, "ratios": [1, 1.481], "spread": 0, "filter": [_f("bp", 1400, .2), _f("lp12", 6000)], "env": _hit(.32, .0005, .012, 6)}], _D)
_p("perc_wood", "鼓", "木鱼/木块：跟音高走", [
    {"osc": "modal", "table": "block", "decay": .22, "hard": .5, "spread": .2, "env": _hit(.3, curve=3)},
    _noise(-18, _hit(.005), _f("bp", 3000), spread=0)], (55, 91))

# —— 贝斯 ——
_B = (24, 55)
_p("sub", "贝斯", "纯低音：正弦加一点二三次谐波，小音箱也听得见", [
    {"osc": "additive", "harm": [1, .14, .06, .02], "phase": 0, "env": {"a": .006, "r": .06}, "drive": 2}], _B, glide=.05, mono=True)
_p("acid", "贝斯", "303 酸性贝斯：共振低通 + 滤波包络，重音靠力度，滑音靠 tie", [
    {"osc": "saw", "filter": _f("lp24", 320, .78, vel=3), "modenv": _fe(2.6, .22, r=.05), "drive": 8,
     "env": {"a": .002, "d": .9, "s": .35, "r": .025}}], (28, 60), glide=.06, mono=True)
_p("reese", "贝斯", "Reese：失谐锯齿缓慢拍频，DnB/暗色电子", [
    {"osc": "saw", "ratios": [.9925, 1, 1.0078], "spread": .55, "filter": _f("lp24", 1300, .22, key=.45, vel=1.5), "lfo": {"to": "cutoff", "rate": .23, "depth": .45},
     "drive": 6, "env": {"a": .01, "r": .09}},
    {"osc": "sine", "level": -3, "env": {"a": .01, "r": .09}}], _B, glide=.07, mono=True)
_p("fm_bass", "贝斯", "FM 贝斯：硬弹拨头 + 圆尾，80 年代流行/放克", [
    {"osc": "fm", "ops": [{"ratio": 1, "index": 1, "a": .002, "d": 1.4, "s": .35, "r": .07},
                          {"ratio": 1, "index": 1.9, "to": 0, "d": .35, "s": .25, "fb": .5, "vel": 1, "r": .07},
                          {"ratio": 3, "index": 1.1, "to": 0, "d": .07, "s": 0, "vel": 1.2}],
     "env": {"a": .001, "r": .07}}], _B)
_p("pluck_bass", "贝斯", "拨弦贝斯：弦体 + 低频支撑，接近指弹电贝斯", [
    {"osc": "pluck", "decay": 5, "damp": .55, "pos": .16, "pick": .42, "filter": [_f("peak", 160, .1, gain=3), _f("lp12", 3200)], "env": {"a": .001, "r": .09}},
    {"osc": "sine", "level": -10, "env": {"a": .005, "d": 1.8, "s": .2, "r": .08}}], _B)
_p("808_bass", "贝斯", "可滑音的 808 长贝斯：tie 连音就滑，陷阱/drill", [
    {"osc": "sine", "modenv": _pe(14, .03), "drive": 9, "env": {"a": .001, "h": .05, "d": 3.2, "s": 0, "r": .1, "curve": 3}},
    _noise(-26, _hit(.01), _f("lp12", 3000), spread=0)], (24, 52), glide=.09, mono=True)
_p("wobble", "贝斯", "摇摆贝斯：LFO 推滤波，lfo.rate 设成拍速（140 BPM 八分三连=7 Hz）", [
    {"osc": "saw", "unison": 3, "detune": 14, "spread": .5, "filter": _f("lp24", 850, .5, key=.5), "drive": 9,
     "lfo": {"to": "cutoff", "rate": 4.667, "depth": 1.9, "phase": .75}, "env": {"a": .004, "r": .06}},
    {"osc": "square", "semi": -12, "level": -8, "filter": _f("lp24", 300), "env": {"a": .004, "r": .06}},
    {"osc": "sine", "level": -8, "env": {"a": .004, "r": .06}}], _B, glide=.05, mono=True)

# —— 旋律 ——
_VIB = {"to": "pitch", "rate": 5.3, "depth": .14, "delay": .28, "fade": .4}
_p("lead_saw", "旋律", "锯齿主音：双锯齿微失谐，延迟颤音", [
    {"osc": "saw", "unison": 3, "detune": 7, "spread": .45, "filter": _f("lp24", 2600, .18, key=.4), "modenv": _fe(1.2, .35, .35),
     "drive": 3, "lfo": _VIB, "env": {"a": .006, "d": .4, "s": .75, "r": .12}},
    {"osc": "saw", "semi": -12, "level": -10, "filter": _f("lp12", 1500, key=.4), "lfo": _VIB, "env": {"a": .006, "r": .12}}], (48, 91), glide=.05)
_p("lead_square", "旋律", "方波主音：空心木管感，芯片/合成流行", [
    {"osc": "pulse", "pw": .42, "unison": 2, "detune": 5, "spread": .35, "filter": _f("lp12", 3400, .15, key=.5), "modenv": _fe(.8, .25, .3),
     "lfo": [_VIB, {"to": "pw", "rate": .6, "depth": .08}], "env": {"a": .005, "d": .3, "s": .75, "r": .1}}], (48, 91), glide=.04)
_p("lead_fm", "旋律", "FM 主音：带铜管咬劲，力度越大越亮", [
    {"osc": "fm", "ops": [{"index": 1}, {"ratio": 1.003, "index": 2.0, "to": 0, "a": .02, "d": .5, "s": .6, "fb": .6, "vel": 1.1, "r": .15},
                          {"ratio": 2, "index": .7, "to": 0, "d": .3, "s": .25, "r": .15}],
     "lfo": _VIB, "env": {"a": .012, "d": .4, "s": .8, "r": .14}}], (48, 88), glide=.05)
_p("supersaw", "旋律", "超级锯齿：七声部大和弦，trance/EDM 副歌", [
    {"osc": "supersaw", "detune": 17, "filter": [_f("hp", 160), _f("lp12", 9000, .1, key=.3)], "env": {"a": .008, "d": .6, "s": .8, "r": .28}},
    {"osc": "supersaw", "semi": 12, "unison": 5, "detune": 13, "level": -11, "filter": _f("hp", 500), "env": {"a": .008, "r": .28}}], (48, 88))
_p("pluck", "旋律", "合成拨奏：滤波包络快收，琶音/house 和弦", [
    {"osc": "saw", "unison": 4, "detune": 9, "spread": .7, "filter": _f("lp24", 520, .25, key=.5, vel=2.5), "modenv": _fe(3.4, .2, r=.2),
     "env": {"a": .002, "d": .6, "s": 0, "r": .25}},
    {"osc": "square", "level": -10, "filter": _f("lp24", 700, .1, key=.5), "modenv": _fe(2.5, .1), "env": {"a": .002, "d": .4, "s": 0, "r": .2}}], (48, 91))
_p("bell", "旋律", "钟：非谐泛音，长余韵", [
    {"osc": "modal", "table": "bell", "decay": 4.5, "hard": .45, "spread": .5, "env": {"a": .001, "r": 2.5, "curve": 3}},
    {"osc": "fm", "level": -13, "ops": [{"index": 1, "d": 1.2, "s": 0}, {"ratio": 3.5, "index": 1.6, "to": 0, "d": .7, "s": 0}], "env": {"a": .001, "r": 1}}], (55, 96))
_p("ep_fm", "旋律", "FM 电钢琴：琴体 + 音叉叮声，力度越大越咬，慢速声像摆动", [
    {"osc": "fm", "ops": [{"index": 1, "d": 3.5, "s": 0, "curve": 3, "r": .18}, {"ratio": 1, "index": .85, "to": 0, "d": 1.4, "s": .15, "vel": 1.6, "r": .2},
                          {"ratio": 1.002, "index": .45, "to": -1, "d": 3, "s": 0, "r": .18}, {"ratio": 14, "index": .32, "to": 2, "d": .16, "s": 0, "vel": 1.5, "key": .8}],
     "lfo": {"to": "pan", "rate": 4.2, "depth": .22, "phase": 0}, "env": {"a": .0015, "r": .2}},
    {"osc": "fm", "cents": 5, "level": -9, "pan": .3, "ops": [{"index": 1, "d": 2.5, "s": 0}, {"ratio": 1, "index": .6, "to": 0, "d": .8, "s": .1}], "env": {"a": .002, "r": .2}}], (36, 91))
_p("organ", "旋律", "拉杆风琴：16' 8' 5⅓' 为主的厚配比，加打击音，旋转音箱轻晃", [
    {"osc": "additive", "semi": -12, "harm": [.8, 1, .75, .45, 0, .2, 0, .22, 0, .08, 0, .06, 0, 0, 0, .1], "phase": 0,
     "lfo": [{"to": "pitch", "rate": 6.4, "depth": .055}, {"to": "amp", "rate": 6.4, "depth": .1}, {"to": "pan", "rate": 6.4, "depth": .25}],
     "drive": 3, "env": {"a": .004, "r": .03}},
    {"osc": "sine", "semi": 19, "level": -13, "env": _hit(.22, .001)},
    _noise(-34, _hit(.006), _f("bp", 2500), spread=0)], (36, 96))
_p("glass", "旋律", "玻璃琴：柔起音、清澈长音", [
    {"osc": "additive", "harm": [1, .04, .1, 0, .02], "unison": 2, "detune": 4, "spread": .7, "lfo": {"to": "amp", "rate": 4.4, "depth": .12, "delay": .2, "fade": .5},
     "env": {"a": .07, "r": .7}},
    {"osc": "modal", "table": "glass", "decay": 2.4, "hard": .4, "level": -8, "spread": .6, "env": {"a": .004, "r": 1}},
    _noise(-34, {"a": .1, "r": .5}, _f("bp", 3500, .3, key=.6))], (55, 96))
_p("marimba", "旋律", "马林巴：木条 + 共鸣筒，软槌", [
    {"osc": "modal", "table": "bar", "decay": 1.1, "hard": .38, "spread": .25, "env": {"a": .0008, "r": .6, "curve": 3}},
    _noise(-22, _hit(.012), _f("lp12", 900, key=.3), spread=.1)], (45, 96))
_p("kalimba", "旋律", "拇指琴：簧片基音 + 指甲拨片杂音", [
    {"osc": "modal", "table": "tine", "decay": 1.7, "hard": .55, "spread": .3, "modenv": _pe(.25, .04), "env": {"a": .0008, "r": 1.0, "curve": 3}},
    {"osc": "modal", "ratios": [1, 1.7, 2.6], "decays": [1, .8, .6], "hz": 310, "decay": .07, "level": -16, "env": _hit(.1)},
    _noise(-24, _hit(.008), _f("bp", 4200), spread=.1)], (52, 91))
_p("music_box", "旋律", "八音盒：高而细的簧片，长余音", [
    {"osc": "modal", "table": "reed", "decay": 3.4, "hard": .5, "spread": .35, "env": {"a": .0006, "r": 2.2, "curve": 3}},
    _noise(-26, _hit(.006), _f("bp", 5200, .2), spread=.1)], (67, 103))
_p("koto_ks", "旋律", "筝/日本筝：靠码硬拨，音头微微下滑", [
    {"osc": "pluck", "decay": 4.5, "damp": .16, "pos": .09, "pick": .85, "modenv": _pe(.3, .05), "filter": [_f("peak", 420, .15, gain=4), _f("peak", 2600, .1, gain=3)], "env": {"a": .0008, "r": 1.1}},
    _noise(-24, _hit(.012), _f("bp", 2800, .2), spread=.1)], (43, 86))
_p("guitar_ks", "旋律", "尼龙弦吉他：指弹，琴箱共鸣", [
    {"osc": "pluck", "decay": 3.4, "damp": .42, "pos": .21, "pick": .5, "filter": [_f("peak", 110, .3, gain=4), _f("peak", 215, .25, gain=4), _f("lp12", 6000)], "env": {"a": .001, "r": .16}},
    _noise(-28, _hit(.02), _f("bp", 900, .1), spread=.1)], (40, 83))
_p("harp_ks", "旋律", "竖琴：弦中软拨，任其延响", [
    {"osc": "pluck", "decay": 5, "damp": .3, "pos": .38, "pick": .4, "filter": [_f("peak", 300, .1, gain=3), _f("lp12", 7000)], "env": {"a": .001, "r": 2.2, "curve": 3}}], (31, 98))

# —— 铺底 ——
_K = (36, 84)
_p("pad_warm", "铺底", "暖垫：模拟味失谐锯齿，低通缓开", [
    {"osc": "saw", "unison": 5, "detune": 13, "spread": .9, "filter": _f("lp24", 620, .12, key=.35), "modenv": _fe(.9, 2.5, .6, a=1.1, r=1.5),
     "lfo": {"to": "cutoff", "rate": .14, "depth": .3, "shape": "drift"}, "env": {"a": .5, "d": 1, "s": .9, "r": 1.4, "curve": 3}},
    {"osc": "tri", "semi": -12, "level": -9, "env": {"a": .4, "r": 1.2, "curve": 3}}], _K)
_p("pad_air", "铺底", "空气垫：气声噪声 + 轻薄高频，氛围/片头", [
    {"osc": "tri", "unison": 4, "detune": 9, "spread": 1, "env": {"a": .9, "r": 2, "curve": 3}},
    {"osc": "saw", "semi": 12, "unison": 5, "detune": 15, "spread": 1, "level": -15, "filter": [_f("hp", 1200), _f("lp12", 7000)], "env": {"a": 1.3, "r": 2.2, "curve": 3}},
    _noise(-11, {"a": 1.2, "r": 2, "curve": 3}, _f("bp", 1050, .45, key=1), spread=1, lfo={"to": "cutoff", "rate": .3, "depth": .15, "shape": "drift"})], (48, 88))
_p("pad_strings", "铺底", "合成弦乐：齐奏弦群感，延迟颤音", [
    {"osc": "saw", "unison": 7, "detune": 11, "spread": .9, "filter": [_f("hp", 170), _f("peak", 1100, .05, gain=-3), _f("lp12", 3300, .05, key=.35)],
     "modenv": {"to": "pitch", "depth": -.08, "d": .25}, "lfo": [{**_VIB, "depth": .07}, {"to": "amp", "rate": 3.1, "depth": .08, "shape": "drift"}],
     "env": {"a": .24, "d": .8, "s": .88, "r": .55, "curve": 3}}], _K)
_p("pad_dark", "铺底", "暗垫：闷而沉，悬疑/夜景", [
    {"osc": "pulse", "pw": .35, "unison": 4, "detune": 10, "spread": .8, "filter": _f("lp24", 340, .22, key=.65),
     "lfo": [{"to": "pw", "rate": .19, "depth": .12}, {"to": "cutoff", "rate": .11, "depth": .5, "shape": "drift"}], "env": {"a": .8, "r": 1.8, "curve": 3}},
    {"osc": "sine", "semi": -12, "level": -7, "env": {"a": .6, "r": 1.5, "curve": 3}}], (33, 76))
_p("choir_aah", "铺底", "人声“啊”合唱：vowel 可改 a e i o u 或走曲线", [
    {"osc": "formant", "vowel": "a", "shift": 1.5, "tense": .55, "unison": 6, "detune": 14, "spread": .95,
     "lfo": [{**_VIB, "rate": 5.1, "depth": .16}, {"to": "pitch", "rate": 1.7, "depth": .1, "shape": "drift"}], "env": {"a": .22, "d": 1, "s": .9, "r": .5, "curve": 3}},
    _noise(-20, {"a": .2, "r": .4}, _f("formant", 1000, vowel="a", shift=1.5), spread=.9)], (43, 81))
_p("drone", "铺底", "持续低鸣：根音五度八度缓慢蠕动", [
    {"osc": "saw", "ratios": [1, 1.004, 1.498, 2.003, .5], "spread": .9, "filter": _f("lp24", 700, .3, key=.3), "lfo": [{"to": "cutoff", "rate": .08, "depth": 1, "shape": "drift"},
     {"to": "amp", "rate": .17, "depth": .2, "shape": "drift"}], "drive": 3, "env": {"a": 1.5, "r": 3, "curve": 3}},
    _noise(-20, {"a": 2, "r": 3}, _f("bp", 400, .4), spread=1)], (24, 60))
_p("shimmer", "铺底", "闪光垫：高八度泛音各自闪烁", [
    {"osc": "additive", "harm": [1, .3, .12], "unison": 3, "detune": 6, "spread": .9, "level": -3, "env": {"a": .7, "r": 2.2, "curve": 3}},
    {"osc": "sine", "semi": 12, "level": -8, "pan": -.6, "lfo": {"to": "amp", "rate": 2.3, "depth": .8, "shape": "drift"}, "env": {"a": 1, "r": 2.5, "curve": 3}},
    {"osc": "sine", "semi": 19, "level": -13, "pan": .6, "lfo": {"to": "amp", "rate": 3.1, "depth": .9, "shape": "drift"}, "env": {"a": 1.3, "r": 2.5, "curve": 3}},
    {"osc": "sine", "semi": 24, "level": -15, "cents": 4, "lfo": {"to": "amp", "rate": 4.1, "depth": .9, "shape": "drift"}, "env": {"a": 1.6, "r": 3, "curve": 3}}], (48, 84))

# —— 效果：长度跟音长走（rel） ——
_R = (36, 84)
_rise = {"a": .97, "acurve": -3, "d": 0, "s": 1, "r": .06, "rel": True}
_p("riser", "效果", "上升推进：音长=推进时长，结尾落在下一段第一拍", [
    _noise(0, _rise, _f("bp", 500, .35), modenv={"to": "cutoff", "depth": 4.3, "a": 1, "s": 1, "acurve": 0, "rel": True}, spread=.9),
    {"osc": "supersaw", "level": -9, "filter": _f("lp12", 900), "modenv": [{"to": "pitch", "depth": 24, "a": 1, "s": 1, "acurve": -1, "rel": True},
     {"to": "cutoff", "depth": 3, "a": 1, "s": 1, "rel": True}], "env": _rise}], _R)
_p("downer", "效果", "下坠：音长=下坠时长", [
    _noise(-2, _hit(1, .01, 0, 2) | {"rel": True}, _f("bp", 300, .35), modenv={"to": "cutoff", "depth": 4.7, "d": 1, "curve": 2, "rel": True}, spread=.9),
    {"osc": "saw", "unison": 5, "detune": 20, "level": -7, "semi": -24, "filter": _f("lp12", 1800), "modenv": {"to": "pitch", "depth": 36, "d": 1, "curve": 1.5, "rel": True},
     "env": _hit(1, .01, 0, 2) | {"rel": True}}], _R)
_p("impact", "效果", "重击：低频爆点 + 碎屑，2.5 秒尾巴", [
    {"osc": "sine", "hz": 38, "modenv": [_pe(26, .09), _pe(6, .6)], "drive": 10, "env": _hit(2.0, .001, .05, 4)},
    _noise(-7, _hit(2.4, .002, 0, 6), _f("lp24", 900), modenv=_fe(3, .5), spread=.9),
    {"osc": "modal", "table": "cymbal", "hz": 210, "decay": 3, "hard": .35, "level": -12, "spread": .9, "env": _hit(2.4, 0, 0, 4)}], _R)
_p("sweep", "效果", "扫频：噪声在音长内扫上再扫下", [
    _noise(0, {"a": .5, "d": .5, "s": 0, "r": .05, "curve": 1.5, "acurve": 0, "rel": True, "gate": False}, _f("bp", 350, .5),
           modenv={"to": "cutoff", "depth": 4.2, "a": .5, "d": .5, "acurve": 0, "curve": .5, "rel": True}, spread=.9)], _R)
_p("noise_hit", "效果", "噪声一击：短促白噪拍点，电子段落点缀", [
    _noise(0, _hit(.32, .001, .02, 5), _f("hp", 500), _f("lp12", 9000), modenv=None, spread=.8, drive=4)], _R)
_p("rain", "效果", "雨：底噪沙沙 + 随机雨滴", [
    _noise(-9, {"a": 1, "r": 1.5, "curve": 2}, _f("hp", 900), _f("lp12", 7500), color="pink", spread=1),
    {"osc": "grain", "src": "sine", "root": 60, "hz": 2400, "scatter": 16, "size": .007, "density": 130, "dyn": 26, "spread": 1, "level": -2, "env": {"a": .8, "r": 1.2}},
    {"osc": "grain", "src": "noise", "hz": 261.6, "size": .012, "density": 22, "dyn": 18, "spread": 1, "level": 0, "filter": _f("bp", 1700, .1), "env": {"a": .8, "r": 1.2}}], _R)
_p("wind", "效果", "风：带通噪声缓慢起伏", [
    _noise(0, {"a": 1.2, "r": 2, "curve": 2}, _f("bp", 480, .5), color="pink", spread=.8,
           lfo=[{"to": "cutoff", "rate": .35, "depth": 1.0, "shape": "drift"}, {"to": "amp", "rate": .4, "depth": .5, "shape": "drift"}]),
    _noise(-12, {"a": 1.5, "r": 2, "curve": 2}, _f("bp", 1500, .65), spread=1,
           lfo=[{"to": "cutoff", "rate": .5, "depth": .8, "shape": "drift"}, {"to": "amp", "rate": .6, "depth": .8, "shape": "drift"}])], _R)
_p("vinyl", "效果", "黑胶底噪：低频隆声 + 零星爆豆", [
    _noise(-13, {"a": .3, "r": .3}, _f("hp", 60), _f("lp12", 2600), color="pink", spread=.8),
    {"osc": "grain", "src": "noise", "hz": 261.6, "size": .0016, "density": 9, "dyn": 24, "spread": .9, "level": 1, "filter": _f("bp", 2800, .05), "env": {"a": .05, "r": .1}},
    {"osc": "grain", "src": "noise", "hz": 261.6, "size": .0011, "density": 45, "dyn": 20, "spread": 1, "level": -11, "filter": _f("hp", 2500), "env": {"a": .05, "r": .1}}], _R)
_p("sub_drop", "效果", "低频下坠：段落落点压下去，音长=下坠时长", [
    {"osc": "sine", "hz": 30, "modenv": {"to": "pitch", "depth": 19, "d": 1, "curve": 2, "rel": True}, "drive": 5, "env": _hit(.6, .004, .4, 3) | {"rel": True}}], _R)

# 电平校准（python -m yue.synth --calibrate 生成）：0.7 力度、音域中部，最响 100 ms 窗的 K 加权响度 = -18 LUFS
GAIN = {
    "kick_808": -14.6, "kick_909": -15.6, "kick_techno": -17.0, "kick_acoustic_ish": -13.3, "snare_808": -11.7,
    "snare_909": -12.8, "snare_acoustic": -12.7, "clap": 7.3, "hat_closed": -3.8, "hat_open": -12.2, "ride": -19.1,
    "crash": -19.7, "rim": -7.5, "tom": -15.7, "shaker": -3.9, "cowbell": -10.5, "perc_wood": -6.7, "sub": -16.5,
    "acid": -15.1, "reese": -17.1, "fm_bass": -12.9, "pluck_bass": -12.9, "808_bass": -17.2, "wobble": -17.8,
    "lead_saw": -16.2, "lead_square": -21.2, "lead_fm": -14.7, "supersaw": -18.3, "pluck": -12.6, "bell": -17.6,
    "ep_fm": -20.9, "organ": -18.5, "glass": -19.8, "marimba": -14.0, "kalimba": -15.0, "music_box": -16.5,
    "koto_ks": -13.9, "guitar_ks": -11.3, "harp_ks": -12.3, "pad_warm": -15.2, "pad_air": -18.3, "pad_strings":
    -18.3, "pad_dark": -16.7, "choir_aah": -10.9, "drone": -14.8, "shimmer": -18.4, "riser": -11.5, "downer": -11.1,
    "impact": -16.5, "sweep": -5.5, "noise_hit": -13.2, "rain": -10.1, "wind": -0.9, "vinyl": 0.0, "sub_drop": -17.0}


# ───────────────────────── 测量与自测 ─────────────────────────
def loudness(y, sr=SR, win=0.1):
    """最响 win 秒窗口的 K 加权响度（LUFS）。鼓点很短，3 秒窗会被静音稀释，所以用短窗。"""
    from scipy.signal import lfilter
    from .fx import _kcoef
    y = np.concatenate([y.astype(np.float64), np.zeros((int(win * sr), 2))])
    for b0, b1, b2, a1, a2 in _kcoef(sr):
        y = lfilter([b0, b1, b2], [1, a1, a2], y, axis=0)
    c = np.cumsum(np.concatenate([[0], (y ** 2).sum(1)]))
    w = int(win * sr)
    return -0.691 + 10 * math.log10(max((c[w:] - c[:-w]).max() / w, 1e-20))


def _mid_note(name, pitch=None, vel=0.7, **k):
    lo, hi = PRESETS[name]["range"]
    long = PRESETS[name]["cat"] in ("铺底", "效果")
    return Note(0.0, 3.0 if long else 0.8, curve(float(pitch if pitch is not None else (lo + hi) // 2)), vel, **k)


def _calibrate():
    g = {}
    for k in PRESETS:
        GAIN[k] = 0.0
        ys = [synth(k).render(_mid_note(k), SR, np.random.default_rng(s)) for s in range(3)]
        L, pk = np.mean([loudness(y) for y in ys]), max(float(np.abs(y).max()) for y in ys)
        # 极短的声音峰值会很高：允许最多低 2 LU，换峰值不超过 -4.5 dBFS
        g[k] = round(float(max(min(-18 - L, -4.5 - 20 * math.log10(pk)), -20 - L)), 1)
    src = open(__file__, encoding="utf-8").read()
    i = src.index("\nGAIN = {") + 1
    j = src.index("}", i) + 1
    import textwrap
    body = textwrap.fill(", ".join(f'"{k}": {v}' for k, v in g.items()), 116, break_long_words=False,
                         initial_indent="    ", subsequent_indent="    ")
    open(__file__, "w", encoding="utf-8", newline="\n").write(src[:i] + "GAIN = {\n" + body + "}" + src[j:])
    print("已写回 GAIN：", g)


def _f0(x, sr, guess):
    """加窗 FFT + 抛物线插值，取 guess ±1.5 半音内的峰"""
    n = 1 << 19
    S = np.abs(np.fft.rfft(x * np.blackman(len(x)), n))
    a, b = (int(guess * 2 ** (s / 12) * n / sr) for s in (-1.5, 1.5))
    k = a + int(np.argmax(S[a:b]))
    p, q, r = np.log(S[k - 1:k + 2] + 1e-20)
    return (k + 0.5 * (p - r) / (p - 2 * q + r)) * sr / n


def _alias_db(x, sr, f0):
    """20 kHz 以内的非谐波能量 / 总能量"""
    S = np.abs(np.fft.rfft(x * np.kaiser(len(x), 28))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    h = np.abs(f / f0 - np.round(f / f0)) * f0
    ok = (h > 12 * sr / len(x)) & (f > 20) & (f < 20000)
    return 10 * math.log10(S[ok].sum() / S.sum() + 1e-20)


def _test():
    import time
    t0, bad = time.time(), []

    def ck(name, val, ok, unit=""):
        print(f"  {'通过' if ok else '失败'}  {name}: {val}{unit}")
        if not ok:
            bad.append(name)
    flat = {"a": .001, "r": .01}

    def one(layer, m, dur=1.0, **k):
        return synth([{"env": flat, **layer}], **k).render(Note(0, dur, curve(m)), SR, np.random.default_rng(1))[:, 0].astype(float)

    print("音高误差（音分）")
    for osc, ex in (("sine", {}), ("saw", {}), ("pulse", {"pw": .3}), ("sync", {}), ("fm", {"ops": [{}, {"index": 1, "to": 0}]}),
                    ("pluck", {"decay": 8}), ("modal", {"decay": 6}), ("formant", {})):
        e = []
        for m in (33, 57, 81):
            f = 440 * 2 ** ((m - 69) / 12)
            e.append(1200 * math.log2(_f0(one({"osc": osc, **ex}, m)[2000:46000], SR, f) / f))
        ck(osc, " / ".join(f"{v:+.2f}" for v in e), max(map(abs, e)) < 3)

    f = _f0(one({"osc": "pluck", "decay": 8, "cents": 5}, 57)[2000:46000], SR, 220)
    ck("对照：故意高 5 音分应测出 5", round(1200 * math.log2(f / 220), 2), abs(1200 * math.log2(f / 220) - 5) < .5)

    print("混叠（20 kHz 内非谐波能量占比，A2/A5/A6/A7）")
    for osc, ex, lim in (("saw", {}, -65), ("square", {}, -65), ("pulse", {"pw": .2}, -65), ("wavetable", {"pos": .5}, -65),
                         ("sync", {"ratio": 2.37}, -55), ("fm", {"ops": [{}, {"index": 3, "to": 0, "key": 0}]}, -65), ("saw+tanh12dB", {"osc": "saw", "drive": 12}, -40),
                         ("sine+fold12dB", {"osc": "sine", "drive": 12, "shape": "fold"}, -40)):
        v = [_alias_db(one({"osc": osc, **ex}, m)[4000:44000], SR, 440 * 2 ** ((m - 69) / 12)) for m in (45, 81, 93, 105)]
        ck(osc, " / ".join(f"{q:.0f}" for q in v) + f"（要求 <{lim}，A7 不计）", max(v[:3]) < lim, " dB")

    print("包络与控制")
    y = np.abs(one({"osc": "sine", "hz": 4000, "env": {"a": .1, "acurve": 0, "d": .1, "s": .5, "r": .2, "curve": 0}}, 60, .5))
    e = np.array([y[i:i + 48].max() for i in range(0, len(y), 48)])
    t9 = np.argmax(e > .9 * e.max())
    ck("起音 100 ms 到 90%", t9, abs(t9 - 90) <= 2, " ms")
    ck("延音电平 0.5", round(float(e[300] / e.max()), 3), abs(e[300] / e.max() - .5) < .01)
    ck("释音 200 ms 中点", round(float(e[600] / e.max()), 3), abs(e[600] / e.max() - .25) < .01)
    ck("总长 0.7 s", len(y) / SR, abs(len(y) / SR - .7) < .001)
    y = one({"osc": "saw", "filter": {"type": "lp24", "cutoff": 1000, "res": 0, "vel": 0}}, 45)
    S = np.abs(np.fft.rfft(y[4000:44000] * np.hanning(40000)))
    r = one({"osc": "saw"}, 45)
    R = np.abs(np.fft.rfft(r[4000:44000] * np.hanning(40000)))
    at = lambda A, h: 20 * math.log10(A[int(110 * h * 40000 / SR) - 3:int(110 * h * 40000 / SR) + 4].max())
    s = (at(S, 72) - at(R, 72)) - (at(S, 36) - at(R, 36))
    ck("lp24 斜率 4→8 kHz", round(s, 1), -27 < s < -20, " dB/oct")
    y = synth("lead_saw", lfo__depth=0, detune=0).render_track([Note(0, .5, curve(60)), Note(.5, .8, curve(67), tie=True)], SR, np.random.default_rng(0))[:, 0].astype(float)
    f = _f0(y[int(.7 * SR):int(1.2 * SR)], SR, 392)
    dip = np.sqrt(np.mean(y[int(.5 * SR):int(.53 * SR)] ** 2)) / np.sqrt(np.mean(y[int(.4 * SR):int(.45 * SR)] ** 2))
    ck("tie 滑到 G4 且不断音", f"{1200 * math.log2(f / 391.995):+.1f} 音分，接缝电平比 {dip:.2f}", abs(1200 * math.log2(f / 391.995)) < 4 and dip > .6)

    def cen(**k):
        y = synth("lead_saw").render(_mid_note("lead_saw", 60, **k), SR, np.random.default_rng(0))[:, 0]
        S = np.abs(np.fft.rfft(y))
        return float((S * np.arange(len(S))).sum() / S.sum() * SR / len(y))
    a, b, c = (cen(bright=curve(v)) for v in (-1, 0, 1))
    ck("bright -1/0/+1 频谱重心", f"{a:.0f} / {b:.0f} / {c:.0f}", a < b * .85 < b < c * .9, " Hz")

    print(f"全部 {len(PRESETS)} 个预设：0.7 力度响度、峰值、确定性、满力度")
    lufs, pk, pk1, cost, dc = {}, {}, {}, {}, {}
    for k in PRESETS:
        s = synth(k)
        y = s.render(_mid_note(k), SR, np.random.default_rng(11))
        t1 = time.time()        # 第二遍才计时，避开首次编译
        z = s.render(_mid_note(k), SR, np.random.default_rng(11))
        cost[k] = (time.time() - t1) / (len(y) / SR)
        v = s.render(_mid_note(k, vel=1.0), SR, np.random.default_rng(2))
        if not (np.isfinite(y).all() and np.isfinite(v).all() and np.array_equal(y, z) and y.dtype == np.float32 and y.shape[1] == 2):
            bad.append(k)
            print("  失败 ", k, "NaN/不确定/形状")
        lufs[k], pk[k], pk1[k] = loudness(y), float(np.abs(y).max()), float(np.abs(v).max())
        dc[k] = abs(float(y.mean()))
        if np.abs(y[-24:]).max() > .003:
            bad.append(k + " 结尾咔哒")
            print("  失败 ", k, "结尾不归零", np.abs(y[-24:]).max())
    lo, hi = min(lufs, key=lufs.get), max(lufs, key=lufs.get)
    ck("响度范围", f"{lufs[lo]:.1f}（{lo}）.. {lufs[hi]:.1f}（{hi}）", lufs[lo] > -21 and lufs[hi] < -15, " LUFS")
    m = sorted(pk, key=pk.get)[-4:]
    ck("0.7 力度最高峰值", "，".join(f"{k} {pk[k]:.2f}" for k in m), pk[m[-1]] < 1)
    m = sorted(pk1, key=pk1.get)[-6:]
    ck("满力度最高峰值", "，".join(f"{k} {pk1[k]:.2f}" for k in m), pk1[m[-1]] < 2)
    m = max(dc, key=dc.get)
    ck("最大直流", f"{dc[m]:.4f}（{m}）", dc[m] < .01)
    m = sorted(cost, key=cost.get)[-3:]
    ck("最慢渲染（秒/秒音频）", "，".join(f"{k} {cost[k]:.3f}" for k in m), True)
    keys = {}
    for k, pr in PRESETS.items():
        if pr["cat"] in ("贝斯", "旋律", "铺底"):
            lo, hi = pr["range"]
            v = [loudness(synth(k).render(_mid_note(k, q), SR, np.random.default_rng(3))) for q in np.linspace(lo + 3, hi - 3, 4)]
            keys[k] = max(v) - min(v)
    m = sorted(keys, key=keys.get)[-4:]
    ck("音域内响度差最大", "，".join(f"{k} {keys[k]:.1f}" for k in m), True, " dB")

    print("预设没用到的功能")
    rg = lambda: np.random.default_rng(4)
    w = np.stack([np.sin(2 * np.pi * 261.6256 * np.arange(SR) / SR)] * 2, 1)
    fs = [(m, _f0(one({"osc": "sample", "file": w, "root": 60, **ex}, m, .8)[3000:33000], SR, 440 * 2 ** ((m - 69) / 12)) /
           (440 * 2 ** ((m - 69) / 12))) for m, ex in ((60, {}), (67, {"loop": [.2, .2 + 78 / 261.6256]}), (53, {"reverse": True}))]
    ck("sample 变调/循环/反向 音高", " / ".join(f"{1200 * math.log2(r):+.2f}" for _, r in fs), all(abs(1200 * math.log2(r)) < 4 for _, r in fs), " 音分")
    y = one({"osc": "sample", "file": w * np.linspace(0, 1, SR)[:, None], "slices": 4, "slice": 2}, 60, .2)
    ck("sample 切片 2/4 电平", round(float(np.abs(y).max()), 2), .6 < np.abs(y).max() < .85)
    y = one({"osc": "sine", "ring": {"hz": 100}}, 69)
    ck("ring 440×100 Hz 差频", round(_f0(y[2000:46000], SR, 340), 1), abs(_f0(y[2000:46000], SR, 340) - 340) < .5, " Hz")
    for t in ("comb", "notch", "hp", "formant"):
        y = synth([{"osc": "saw", "filter": {"type": t, "cutoff": 440, "res": .8}}]).render(Note(0, .3, curve(57)), SR, rg())
        ck(f"filter {t}", f"峰值 {np.abs(y).max():.2f}", np.isfinite(y).all() and .01 < np.abs(y).max() < 6)
    y = synth("choir_aah", L0__vowel=[[0, 0], [1, 4]]).render(Note(0, 1.2, curve([[0, 60], [1, 64]]), gain=curve([[0, -12], [1, 0]]), p={"release_x": .5}), SR, rg())
    ck("元音/音高/音内强弱曲线", f"峰值 {np.abs(y).max():.2f}", np.isfinite(y).all())

    print("报错提示")
    for f in (lambda: synth("acide"), lambda: synth("acid", filter__cutof=3), lambda: synth("acid", filter__cutoff=99999),
              lambda: synth([{"osc": "sawtooth"}]), lambda: synth("pad_warm", pw=.3)):
        try:
            f()
            ck("应当报错", "没有报", False)
        except ValueError as ex:
            print("   ", str(ex)[:150])
    print(f"{'全部通过' if not bad else '失败项：' + '；'.join(bad)}  用时 {time.time() - t0:.1f} s")
    return not bad


def _doc():
    out = ["# 合成器参数表（由 yue/synth.py 生成）", __doc__]

    def tab(title, spec):
        out.extend([f"\n## {title}", "| 参数 | 默认 | 范围 | 单位/取值 | 说明 |", "|---|---|---|---|---|"])
        for k, p in spec.items():
            d = "见子表" if isinstance(p.default, dict) else p.default
            out.append(f"| {k} | {d} | {'' if p.lo is None else f'{p.lo}..{p.hi}'} | {p.unit.replace('|', ' / ')} | {p.doc} |")
    tab("补丁级（synth 的关键字、宏）", {k: v for k, v in PATCH.items() if k != "layers"})
    tab("层", LAYER)
    for k, (d, s) in OSC.items():
        tab(f"振荡器 {k}：{d}", s)
    tab("FM 算子 ops[]", OP)
    tab("env 音量包络", ENV)
    tab("filter", FILTER)
    tab("modenv 调制包络（其余同 env）", {k: MODENV[k] for k in ("to", "depth", "a", "s")})
    tab("lfo", LFO)
    tab("ring", RING)
    out += ["\n## 调制目标", *(f"- {k}：{v}" for k, v in TARGETS.items()), "\n## 模态表\n" + "、".join(MODES),
            "\n## 预设", "| 名字 | 类 | 音域 | 说明 |", "|---|---|---|---|"]
    out += [f"| {k} | {v['cat']} | {v['range'][0]}–{v['range'][1]} | {v['doc']} |" for k, v in PRESETS.items()]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import importlib
    M = importlib.import_module("yue.synth")      # 用正式模块名运行，numba 缓存才能共用
    if "--doc" in sys.argv:
        print(M._doc())
    elif "--calibrate" in sys.argv:
        M._calibrate()
    elif "--test" in sys.argv:
        sys.exit(0 if M._test() else 1)
    else:
        print("用法：python -m yue.synth --test | --doc | --calibrate")
