"""八位机：红白机的四个声道，八十秒，一口气

一句话：三三二的号角往上冲，一步一步抬高；追兵来了，机器跳到快一档，两个脉冲齐唱着冲线。
曲式：开机 2｜A 8｜A' 8｜B 8 小调｜A'' 8 升小三度｜险 4｜A''' 8 再升大二度、加速｜再 4 抽掉鼓｜收 3。
主旋律：5 1' 3' 5'—｜4' 3' 1' 2'—，整句抬一级再说一遍；转弯两小节往下走；借来的 bVI、bVII 用同一个节奏往上爬，悬在 b7'，最后一次才落到 1''。
谁干什么：脉冲一唱；脉冲二一人顶三样，两帧换一个音的琶音当和弦、主角拖长音时抢着回嘴、加速后低三四度齐唱；
三角波管低音，音头从高处猛掉下来就是底鼓和嗵鼓；噪声一条管全部鼓点，镲和军鼓从不同时响。
死规矩：四条轨四个声道，每条任何时刻只有一个声音，不加混响，三角波没有音量大小。
"""
import re
import numpy as np
from yue import *

s = Song("八位机", idiom="electronic", key="C major", tempo=150, meter="4/4", feel="mechanical", human=0, level="mf", seed=5,
         form="开机:2 A:8 A':8 B:8 A'':8 险:4 A''':8 再:4 收:3", brief="chiptune.brief.json")
s.key("B", "vi"); s.key("A''", "Eb major"); s.key("险", "F minor"); s.key("A''' 再 收", "F major")
s.tempo("A''' 再 收", 180)                                                   # 十六分从六帧跳到五帧

s.chords("开机", "bVI@2 bVII@2 | I")
s.chords("A", "I | V/3 | ii/5 | I/5 | IV | I/3 | bVI | bVII")                 # 低音一级一级往下走，再从降六级爬回来
s.chords("B", "Am | G | F | E7 | Am | G | F | Bb")                            # 最后一个 Bb 就是降 E 调的属和弦
s.chords("险", "Ebdim7 | Ddim7 | Dbdim7 | C7")
s.chords("再", "IV | I/3 | bVI | bVII")
s.chords("收", "I | bVI@2 bVII@2 | I")
s.level("开机", "f"); s.level("A", "mf"); s.level("B", "mf<f"); s.level("A''", "f"); s.level("险", "mp<f"); s.level("A''' 再 收", "ff")

# ── 声道 ──
def pulse(pw, **k):          # 头一帧占空比加宽，像拨了一下；长音过三分之一秒才颤
    return synth([{"osc": "pulse", "pw": pw, "phase": 0, "env": {"a": .002, "d": .22, "s": .6, "r": .01, "curve": 2},
                   "modenv": {"to": "pw", "depth": .2, "d": .025}, "lfo": {"to": "pitch", "rate": 6, "depth": .3, "delay": .34, "fade": .12, "phase": 0}, **k}],
                 mono=True, vel_db=18)
STEP = np.repeat(np.r_[np.arange(15, -1, -1), np.arange(16)] / 7.5 - 1, 64)     # 三角波是三十二级台阶
tri_ = synth([{"osc": "wavetable", "frames": [STEP], "phase": 0, "env": {"a": .001, "s": 1, "r": .006}}], mono=True, vel_db=0)

def _lfsr():
    r, o = 1, []
    for _ in range(32767): o.append(r & 1); b = (r ^ (r >> 1)) & 1; r = (r >> 1) | (b << 14)
    return np.r_[0, np.cumsum(np.array(o) * 2.0 - 1)]
CUM = _lfsr(); RATE = 1789773 / np.array([4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068])      # 十六档时钟
def noise(*fr):              # 每帧一个 (音量 0–15, 时钟档 0–15)
    vol, clk = np.array([f[0] for f in fr] + [0]) / 15, RATE[[f[1] for f in fr] + [fr[-1][1]]]
    def f(hz, t, note, rng):
        i = np.minimum((t * 60).astype(int), len(fr)); step = clk[i] / 48000; ph = np.cumsum(step)
        c = lambda x: (x // 32767) * CUM[-1] + np.interp(x % 32767, np.arange(32768), CUM)
        return vol[i] * (c(ph) - c(ph - step)) / step
    return Fn(f, tail=.003)
NES = kit("808", kick=noise((15, 10), (14, 12), (11, 13), (7, 13), (3, 14)),
          snare=noise((15, 4), (14, 7), (12, 7), (10, 7), (9, 7), (7, 7), (6, 7), (5, 7), (4, 7), (3, 7), (2, 7), (1, 7)),
          hat=noise((6, 1), (3, 1), (1, 1)), openhat=noise(*[(v, 2) for v in (8, 7, 6, 5, 5, 4, 4, 3, 3, 2, 2, 1)]),
          crash=noise(*[(max(1, round(14 * .955 ** i)), 3 if i < 3 else 4) for i in range(48)]))
LANE = dict(kick="k", snare="s", hat="h", openhat="o", crash="c")
def beat(*bars):             # 一行字就是噪声声道：k s h o c，大写重，- 拖着；不可能有两件同时响
    out = {}
    for n, ch in LANE.items():
        rows = []
        for b in bars:
            r, on = "", False
            for c in b:
                if c == "-": r += "-" if on else "."
                else: on = c.lower() == ch; r += "." if not on else "X" if c.isupper() else "x"
            rows.append(r)
        if any(set(r) & set("xX") for r in rows): out[n] = " | ".join(rows)
    return out
def arp(*bars):              # 十六格一小节，"节奏:三个音"：x 起一个琶音，- 拖着，每格三个音、每音两帧；半小节换和弦用 ;。“/” 后面直接写音，一音一格
    out = []
    for b in bars:
        b, _, tail = b.partition("/"); r, _, v = b.partition(":"); v = v.split(";"); g, i = [], 0
        while i < len(r):
            n = 1
            while i + n < len(r) and r[i + n] == "-": n += 1
            g.append((f"[{' '.join([v[min(i // 8, len(v) - 1)]] * n)}]~" if r[i] == "x" else ".") + (f"@{n}" if n > 1 else "")); i += n
        out.append(" ".join(g + tail.split()))
    return P(" | ".join(out))
def low(t, keep="3, 4,"):    # ^ 底鼓：低八度，音头四十二毫秒里掉两个八度；° 嗵鼓。keep 里的音已经够低，不再往下
    t = re.sub(r"(?<![A-Gb\d])(b?\d,*)\^", lambda m: m[1] + ("" if m[1] in keep.split() else ",") + "{slide_in 24 42}", t)
    return P(t.replace("^", "{slide_in 24 42}").replace("°", "{slide_in 14 80}"))

p1 = s.track("p1", pulse(.25), "lead", at="C4", label="脉冲一", pan=-.12, send={})
p2 = s.track("p2", pulse(.125), "counter", at="C4", label="脉冲二", pan=.22, send={},
             gain=at("开机=2 A=3 B=4 A''=2.5 险=3 A'''=0"))
tri = s.track("tri", tri_, "bass", at="C3", label="三角波", send={}, gain=1.5)
nz = s.track("noise", NES, "drums", label="噪声", send={}, gain=-1.5)

# ── 主旋律 ──
HOOK = "[5 - - 1'] [- - 3' -] 5'! - | [4' - - 3'] [- - 1' -] 2'! -"                                  # 说一遍
TWO = "[6 - - 2'] [- - 4' -] 6'! - | [5' - - 4'] [- - 2' -] 3'! -"                                   # 抬一级再说一遍
TURN = "[4' 5'] [6'! -] [- 5'] [4' 5'] | [3' 4'] [5'! -] [- 3'] 1'"                                  # 转弯，往下走
RISE = "[b6 - - 1'] [- - b3' -] b6'! - | [b7 - - 2'] [- - 4' -] b7'! -"                              # 同一个节奏往上爬，悬住
def tune(m="", *parts): return P(" || ".join(parts or (HOOK, TWO, TURN + " | " + RISE)).replace("!", "!" + m))      # m 加在每个长音上
s.claim("hook", "*", "[5 - - 1'] [- - 3' -] 5' - | [4' - - 3'] [- - 1' -] 2' -", 8, 8, .3)
s.claim("withhold", "收:1", "F6")                                              # 悬了五遍的那个主音，冲线才给

p1.play("A", tune())
p1.play("A'", tune(), pw=.5)
p1.play("A''", tune("{slide_in -2 60}"))
p1.play("A'''", tune())

# ── 开机 ──
p1.play("开机", "[b6 1' b3' b6'] [b3' 1' b3' b6'] [b7 2' 4' b7'] [4' 2' 4' b7'] | [5'! . . .] . . .")
p2.play("开机", arp("x-x-x-x-x-x-x-x-:b3 b6 1';4 b7 2'", "x---............:3 5 1'"), pw=.25)
tri.play("开机", low("[b6,^ . . b6,] [. . b6, .] [b7,^ . . b7,] [. . b7, .] | [1^ . . 1^] [. . 5°@2] [3°@2 1°@2] [5,°@2 . 5,]"))
nz.play("开机", beat("C-------s-h-s-hh", "K--k--S---S-S-SS"))

# ── A ──
def b1(r, t, f):   # 前四小节：和号角一起打三三二，后半小节走八分
    return f"[{r}^ . . {r}] [. . {r} .] [{r}^ . {r} .] [{t} . {f} .]"
def b2(r, R):      # 八度跳
    return f"[{r}^ . {R} .] [{r} . {R} {r}] [{r}^ . {R} .] [{r} . {R} {R}]"
tri.play("A", low(" | ".join([b1("1", "5", "3"), b1("7,", "2", "5,"), b1("6,", "2", "4"), "[5,^ . . 5,] [. . 5, .] [5,^ . 1 .] [3 . 5 .]",
                              b2("4,", "4"), b2("3,", "3"), "[b6,^ . . b6,] [. . b6, .] [b6,^ . 1 .] [b3 . 1 .]", "[b7,^ . . b7,] [. . b7, .] [b7,^ . 4° .] [2° . b7,° .]"])))
I, V, II, IV, bVI, bVII = "3 5 1'", "2 5 7", "2 4 6", "4 6 1'", "b3 b6 1'", "4 b7 2'"
call, flow = "x-.x-.x-..xx.xx-:", "x---x---x---x---:"                      # 和号角一起敲三下，号角一停就回两声
p2.play("A", arp(call + I, call + V, call + II, call + I, flow + IV, flow + I, call + bVI, "x-.x-.x-xxxxxxxx:" + bVII), dyn="mf")
nz.play("A", beat("K-h-S-hkk-h-S-hh", "K-h-S-hkk-h-S-hk", "K-h-S-hkk-h-S-hh", "K-h-S-hkk-hsS-ss", "KhhhShhkkhhhShhh", "KhhhShhkkhhhShhk", "K-hkS-k-K-h-S-hh", "K-hkS-k-S-s-SsSS"))

# ── A'：每喊完一句，脉冲二用四倍快把那句抢着说一遍；转弯处换成迟三格的回声；末两小节全体只跟着号角敲四下就停 ──
p2.play("A'", arp(f"x-.x-.x-x-x-:{I}/5 1' 3' 5'", f"x-.x-.x-x-x-:{V}/4' 3' 1' 2'", f"x-.x-.x-x-x-:{II}/6 2' 4' 6'", f"x-.x-.x-x-x-:{I}/5' 4' 2' 3'",
                  "/. . . 4' - 5' - 6' - - - - - 5' - 4'", "/- 5' - 3' - 4' - 5' - - - - - 3' - 1'",
                  f"x-.x-.x-x...:{bVI}/b6 1' b3' b6'", f"x-.x-.x-:{bVII}/b7 2' 4' 2' b7 4 b7 2'"), dyn="mf | mf | mf | mf | mp | mp | mf | mf")
tri.play("A'", low(" | ".join([b2("1", "1'"), b2("7,", "7"), b2("6,", "6"), "[5,^ . 5 .] [5, . 5 5,] [5,^ . 1 .] [3 . 5 .]",
                               "[4,^ . 6, .] [1 . 4 .] [4,^ . 6, .] [1 . 4 .]", "[3,^ . 5, .] [1 . 3 .] [3,^ . 5, .] [1 . 3 .]",
                               "[b6,^ . . b6,^] [. . b6,^ .] [b6,^ . . .] .", "[b7,^ . . b7,^] [. . b7,^ .] [4° . 4° .] [2° . b7,° .]"])))
nz.play("A'", beat("KhohShokkhohShoh", "KhohShokkhohShhk", "KhohShokkhohShoh", "KhohShokk-hsS-ss", "KhhhShhkkhhhShhh", "KhhhShhkkhhhShhk", "K--K--K-S-......", "K--K--K-S-S-SsSS"))

# ── B：小调。脉冲一低着头快说，脉冲二是它迟三格的影子；后四小节换手，脉冲一放开唱，往上走，低音往下走 ──
riff = ["1' 1' . 1' . 7 1' . 3' . 2' . 1' . 7 .", "7 7 . 7 . 5 7 . 2' . 1' . 7 . 5 .", "6 6 . 6 . 5 6 . 1' . 7 . 6 . 5 .", "5 5 . 5 . #7 2' . 4' . 2' . #7 . 5 ."]
bars = lambda t: " | ".join(" ".join(t[i:i + 16]) for i in range(0, len(t), 16))
p1.play("B:1-4", " | ".join(riff), pw=.125)
p2.play("B:1-4", bars((". . . " + " ".join(riff)).split()[:64]), dyn="mp")
p1.play("B:5-8", "3'! - - [2' 3'] | 4'! - - [3' 4'] | 5'! - 6'! - | - - [4' 6'] [b2''! .]", pw=.25)
p2.play("B:5-8", " | ".join(riff[:3] + ["6 6 . 6 . 4 6 . b2' . 6 . 4 . 6 ."]), dyn="mp<mf")
def gal(r, R, t, f): return f"[{r}^ . {r} {r}] [{R} . {r} {r}] [{r}^ . {r} {r}] [{t} . {f} {r}]"     # 奔马
tri.play("B", low(" | ".join([gal("1", "1'", "5", "3"), gal("7,", "7", "4", "2"), gal("6,", "6", "3", "1"), gal("5,", "5", "2", "#7,"),
                              gal("1", "1'", "5", "3"), gal("7,", "7", "4", "2"), gal("6,", "6", "3", "1"), "[b2^ . b2 b2] [b2 . b2 b2] [6° . 6° .] [4° . b2° .]"]), keep="6, 5,"))
nz.play("B", beat(*["K-hhS-hhk-hhS-hh"] * 3, "K-hhS-hhk-S-S-ss", "KhkhShkhkhkkShkh", "KhkhShkhkhkkShhk", "KhkhShkhkhkkShkh", "K-hhS-hhS-S-SSSS"))

# ── A''：升小三度。号角一停，脉冲二就接着往下说，是另一支旋律 ──
p2.play("A'':1-4", "3 - [5 6] [7 1'] | 2' - [7 6] [5 3] | 4 - [2 4] [6 7] | 1' - [5 6] [7 1']", pw=.5, dyn="mf")
p2.play("A'':5-8", arp("/1 4 6 1' 6 4 1 4 6 1' 6 4 1 4 6 4", "/1 3 5 1' 5 3 1 3 5 1' 5 3 1 3 5 3", "x-.x-.x-xxxxxxxx:" + bVI, "x-.x-.x-xxxxxxxx:" + bVII), dyn="mf")
def b3(r, R, t, f): return f"[{r}^ . {r} {R}] [. {r} {R} .] [{r}^ . {r} {R}] [{t} . {f} .]"
tri.play("A''", low(" | ".join([b3("1", "1'", "5", "3"), b3("7,", "7", "2", "5,"), b3("6,", "6", "2", "4"), b3("5,", "5", "3", "5"), b3("4,", "4", "1", "4"), b3("3,", "3", "1", "3"),
                                "[b6,^ . . b6,] [. . b6, .] [b6,^ . 1 .] [b3 . 1 .]", "[b7,^ . . b7,] [. . b7, .] [4° . 4° .] [2° . b7,° .]"]), keep=""))
nz.play("A''", beat("ChokShhkkhokShhk", "KhokShhkkhokShss", "KhokShhkkhokShhk", "KhokShhkk-ssS-SS", "KhhkShhkkhhkShhk", "KhhkShhkkhhkShss", "K-hkS-k-KhokShok", "K-hkS-k-S-S-SSSS"))

# ── 险：号角的节奏变成警报，每小节抬一级；三角波每小节沉半音；噪声一倍一倍加密；最后半拍全停 ──
p1.play("险", "[Gb4 - - A4] [- - C5 -] Eb5! - | [Ab4 - - B4] [- - D5 -] F5! - | [Bb4 - - Db5] [- - E5 -] G5! - | [C5 - - E5] [- - G5 -] Bb5! [- .]", pw=.125)
p2.play("险", arp("x-------x-------:Eb4 Gb4 A4", flow + "D4 F4 Ab4", "x-x-x-x-x-x-x-x-:Db4 E4 G4", "xxxxxxxxxxxxxx..:C4 E4 Bb4"))
tri.play("险", low("[Eb2^ . Eb3 .] [Eb2 . Eb3 .] [Eb2^ . Eb3 .] [Eb2 . Eb3/@2] | [D2^ . D3 .] [D2 . D3 .] [D2^ . D3 .] [D2 . D3/@2] | [Db2^ . Db3 .] [Db2 . Db3 .] [Db2^ . Db3 .] [Db2 . Db3/@2]"
                   " | [C2^ C3 C2 C3] [C2^ C3 C2 C3] [C2^ C3 C2^ C3] [C4{fall 24 180} .]"))
nz.play("险", beat("K---S---K---S---", "K-s-K-s-K-s-K-s-", "KsssKsssKsssKsss", "SSSSSSSSSSSSSS.."))

# ── A'''：快一档，两个脉冲同一种音色并着唱 ──
low3 = P("[3 - - 5] [- - 1' -] 3'! - | [2' - - 1'] [- - 6 -] 7! - || [4 - - 6] [- - 2' -] 4'! - | [3' - - 2'] [- - 7 -] 1'! -")
low3b = P("[b3 - - b6] [- - 1' -] b3'! - | [4 - - b7] [- - 2' -] 4'! -")
p2.play("A'''", low3 + "[1' 3'] [4'! -] [- 3'] [2' 3'] | [1' 2'] [3'! -] [- 1'] 5" + low3b, pw=.25, dyn="ff")
def b4(r, R, t, f): return f"[{r}^ . {r} {R}] [{r} . {r} {R}] [{r}^ . {r} {R}] [{t} . {f} {r}]"
def b5(r, R, t): return f"[{r}^ . {r} {R}] [{r}^ . {r} {R}] [{r}^ . {r} {R}] [{t}^ . {r} {R}]"      # 鼓翻一倍，底鼓每拍都在
tri.play("A'''", low(" | ".join([b4("1", "1'", "5", "3"), b4("7,", "7", "2", "5,"), b4("6,", "6", "2", "4"), b4("5,", "5", "3", "5"), b5("4,", "4", "1"), b5("3,", "3", "1"),
                                 "[b6,^ . . b6,^] [. . b6,^ .] [b6,^ . 1 .] [b3 . 1 .]", "[b7,^ . . b7,^] [. . b7,^ .] [4° . 4° .] [2° . b7,° .]"]), keep=""))
nz.play("A'''", beat("C-hkS-hkK-hkS-hk", "K-hkS-hkK-hkS-ss", "K-hkS-hkK-hkS-hk", "K-hkS-hkK-S-S-SS", "K-S-K-S-K-S-K-S-", "K-S-K-S-K-S-K-SS", "K--K--K-K-S-K-S-", "K--K--K-S-S-SSSS"))

# ── 再：鼓忽然没了，两个脉冲隔一拍追着唱，再一起冲上去 ──
p1.play("再", tune("", TURN, RISE))
p2.play("再", P(". [4 5] [6! -] [- 5] | [4 5] [3 4] [5! -] [- 3]") + low3b, pw=.25, dyn="mf | mf | ff | ff")
tri.play("再", low("4, - [6, -] [1 -] | 3, - [5, -] [1 -] | [b6,^ . . b6,^] [. . b6,^ .] [b6,^ . b6, b6,] [b6,^ . b6, b6,] | [b7,^ . . b7,^] [. . b7,^ .] [b7,^ b7, b7, b7,] [b7,^ b7, b7, b7,]"))
nz.play("再:3-4", beat("K--K--K-S-S-S-S-", "K--K--K-SSSSSSSS"))

# ── 收：号角的头三个音，这回跳到底 ──
p1.play("收", "1''! - - - | - - 2''! - | [5! - - 1'!] [- - 3'! -] 1''! .")
fast = lambda v: " ".join(f"[{' '.join((v.split() * 7)[i:i + 5])}]~" for i in range(0, 20, 5))      # 180 时一个八分是十帧：五个音，仍是两帧一音
p2.play("收", P(f"5 - - 1' - - 3' - 5' - - - - - - - | {fast(bVI)} {fast(bVII)} | [3! - - 5!] [- - 1'! -] 3'! ."), pw=.25)
tri.play("收", low("[1^ . 1 1'] [1 . 1 1'] [1^ . 1 1'] [1 . 5, 1] | [b6,^ . b6, b6] [b6, . b6, b6] [b7,^ . b7, b7] [b7, . b7, b7] | [1^ . . 1^] [. . 1^ .] 1^ ."))
nz.play("收", beat("C---S-hkK-hkS-hk", "K-hkS-hkK-SkS-SS", "K--K--K-C---...."))
