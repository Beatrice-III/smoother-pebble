"""Lo-fi

一句话：同一个小句说四遍，每遍只有末一个音往不同的地方去；第三遍该往下，却跳到高八度。

曲式：一拍弱起｜引 2（像从旧收音机里放出来）｜A 8｜B 8｜A' 8｜尾 2
主旋律（吉他）：两个快音弹上去，停在九音，半音滑下来；二、四遍低一级。末音依次是 6、5、高 6、1。
和声：ii9–V13–Imaj9–vi9。A 第 6 小节把小句里那三个半音放慢成四分音符，正好是属和弦的 13–b13–9。
      B 走 IV–bVII13–iii–vi；A' 第 6 小节和尾声换成降二级，低音也半音下来。
谁干什么：
  爵士吉他唱 A；B 里退到低音区，只在长笛换气时咕哝小句的尾巴；A' 用八度弹
  电钢琴垫九和弦，吉他一停它就用四度双音接话；长笛 B 里唱主角，A' 里接过电钢琴的话
  贝斯跟底鼓一个嘴型，每次换和弦前从半音外靠过去；军鼓靠后，B 换鼓边，末两小节鼓全停，磁带停转一拍
  A' 第 5 小节那个高音，底鼓、贝斯、镲、电钢琴一起托着它抢进来
"""
from yue import *

s = Song("Lo-fi", idiom="hiphop", key="F major", tempo=86, meter="4/4", form="up:1 intro:2 A:8 B:8 A':8 outro:2",
         feel="laidback,swing=1.4", human=.5, seed=7, brief="lofi.brief.json")
s.meter("up", "1/4")

s.chords("up", "V13")
s.chords("intro", "ii9 | V13")
s.chords("A", "ii9 | V13 | Imaj9 | vi9 | ii9 | V13@3 V7b13 | I69 | vi9")
s.chords("B", "IVmaj9 | bVII13 | iii7 | vi9 | IVmaj9 | bVII13 | iii7 | VI7b9")
s.chords("A':6", "V13@3 bII9")
s.chords("outro", "ii9@2 bIImaj9@2 | Imaj9")

s.level("up", "mp"); s.level("intro", "mp"); s.level("A", "mf"); s.level("B:1-6", "mp<mf"); s.level("B:7-8", "mp"); s.level("A'", "f"); s.level("outro", "mf>mp")

s.claim("shape", "*", "ternary INTRO=intro A=A B=B OUTRO=outro top=A':5 end=3")
s.claim("hook", "*", "3' [- - b3' 2'] [1' - - .] .", 10, 8, .23)
s.claim("singable", "A", "crowd")

s.allow("instrument_low", "*", "五弦贝斯，最低的那根弦到 B0，长音落在 D1、降 E1 上底子才沉得住")

s.bus("room", E.reverb(type="room", decay=.6, predelay=6, lowcut=220, highcut=6000, mix=1))
s.bus("plate", E.reverb(type="plate", decay=1.5, predelay=24, lowcut=300, highcut=6500, mix=1))
# 吉他和电钢琴录在同一盘旧磁带上：一起晃，一起被底鼓压一下；鼓进来之前只听得见中间一条
s.bus("tape", E.filter(type="hp", cutoff=at("start=300 intro.end=300 A=60"), res=0, slope=12), E.filter(type="lp", cutoff=at("start=3400 intro.end=3400 A=9500"), res=.05, slope=12),
      E.lofi(wow=.22, flutter=.12, noise=-96, crackle=0, lowcut=40, highcut=9500, drive=3), E.duck(side="drums", below=150, depth=3, release=160),
      E.tape_stop(at="B:8.3", dur="1/4", shape=1.4, resume="B:8.4"))

# ── 主旋律：吉他 ───────────────────────────────────
UP, UP2 = "[. . 6~ 1'~]", "[. . 5~ 7~]"
def a(end, v="{vib 5 18}"): return f"3'{v} [- - b3'~ 2'~] [1' - - {end}]"
def b(end, v="{vib 5 18}"): return f"2'{v} [- - b2'~ 1'~] [7 - - {end}]"
TOP, HOME = "6'{vib 5 24}", "1'"
theme = (f"{a('6')} - | - . . {UP2} | {b('5')} - | - . . {UP} | {a(TOP)} - | - [. . 5'~ 4'~] 3' b3' | {b(HOME)} - | - - . .")
gfx = [E.eq(lowcut=90, f1=320, g1=-1.5, q1=.9, f2=1900, g2=2, q2=.8), E.comp(ratio=3, attack=15)]
g = s.track("gtr", sf("jazz_guitar"), "lead", at="F3", pan=-.06, out="tape", send={"room": -14, "plate": -18}, fx=gfx, gain=at("start=2 A':1=3 A':5.3=3 A':5.4=5 A':7=3 outro=2"), player="爵士吉他")
g.play("up", UP, dyn="mf")
g.play("intro", f"{a('6')} - | - . . {UP}", dyn="mf")
g.play("A", theme, dyn="mf | mf | mf | mf | mf<f | f | mf | mf")
g.play("B:8", f". . . {UP}", dyn="mf<f")
g.play("A'", theme.replace("- | - - . .", f"- | - . . {UP}"), dyn="f")
g.play("outro", f"{a('5')} - | - . {UP} 3'{{vib 5 18}}", dyn="mf | mf>mp")
g8 = s.track("gtr8", sf("jazz_guitar"), "counter", at="F2", pan=-.06, out="tape", send={"room": -14, "plate": -18}, fx=gfx, gain=-2.5, player="爵士吉他")
g8.play("B:8", f". . . {UP}", dyn="mf<f")
g8.play("A'", theme.replace("- | - - . .", "- | - . . ."), dyn="f")
# B：吉他退下去，长笛换气时在低音区咕哝小句的尾巴
gb = s.track("gtr_low", sf("jazz_guitar"), "counter", at="F3", pan=-.06, out="tape", send={"room": -14, "plate": -18}, fx=gfx, player="爵士吉他")
gb.play("B:1-6", ". . . . | . [. . b3~ 2~] [1 - - 5,] - | - . . . | . [. . b3~ 2~] [1 - - 6,] - | - . . . | . [. . b3~ 2~] [1 - - 5,] -", dyn="mp")

# ── 长笛：B 的主角，A' 里接话 ─────────────────────────────
fl = s.track("flute", sf("flute"), "lead", at="F4", pan=.12, send={"plate": -11, "room": -14}, gain=-1.5,
             fx=[E.eq(lowcut=200, f3=3200, g3=-2, q3=.8, high_g=-3), E.comp(ratio=2.5), E.lofi(wow=.15, flutter=.1, noise=-96, crackle=0, lowcut=150, highcut=9000, drive=2), E.delay(time="1/8d", feedback=.25, mix=.12, lowcut=500, highcut=3500)])
fl.play("B", ". [5~ 1'~] [2'~ 5'{vib 5 25}~] - | [- 4'~] 3'{vib 5 25} - [2'~ 1'] | 2'{vib 5 25} - [- 7~] [5~ 6] | - - - . || "
             ". [5~ 1'~] [2'~ 5'{vib 5 25}~] - | [- b6'~] 5'{vib 5 25} - [4'~ 3'] | 5'{vib 5 25} - - [3'~ 2'~] | 4'{vib 5 25} - 3'~ #1'~",
        dyn="mp<mf | mf | mf | mf>mp | mf<f | f | mp | mp<mf")
fl.play("A'", "2' - - . | . [. . 5 6] [1' 2' 3' -] [- - 2' -] | - . . . | . [. . 3 5] [6 1' 2' -] [- - 1' -] || - - . [. 1' 2' 3'] | 6' - - b6' | 5' - - - | . [. . 5 6] [1' 2' 3' 5'] [- - 6' -]",
        dyn="mf>p | mf | mf>mp | mf | mf<f | f | f>mf | mf")
fl.play("outro", "5' - 4' - | 3'{dim 10} - . .", dyn="mf | mp")

# ── 电钢琴：九和弦（七音、九音贴着放），右手四度双音接话 ─────────────────────
C2, C5, C5b, C1, C69, C6 = "(1 3 4 6)", "(7, 3 4 6)", "(7, b3 4 6)", "(7, 2 3 5)", "(6, 2 3 5)", "(1 3 5 7)"
K4, Kb7, K3, K67, Kb2, Kb9 = "(3 5 6 1')", "(2 5 b6 1')", "(2 3 5 7)", "(#1 3 5 b7)", "(1 b3 4 b6)", "(Fb3 b3 4 b6)"
kfx = [E.eq(lowcut=130, f1=350, g1=-2, q1=.8, high_g=-3), E.tremolo(rate=3.4, depth=.18), E.chorus(rate=.6, depth=.25, mix=.25)]
k = s.track("keys", sf("electric_piano"), "chords", at="F3", pan=.1, width=.8, gain=4, out="tape", send={"room": -14, "plate": -17}, fx=kfx, player="电钢琴")
def lay(c, n=None, tie=False):
    """一小节：第一拍按下，第三拍后半再点一下；n = 第四拍最后一个十六分抢到的下一个和弦"""
    return ("- - " if tie else f"{c} - ") + f"[. . {c}{{stacc}} .] " + (f"[. . . {n}]" if n else ".")
k.play("up", ".")
k.play("intro", f"{C2} - - - | {C5} - - .", dyn="mp")
KA = " | ".join([lay(C2), lay(C5, C1), lay(C1, tie=True), lay(C6), lay(C2), f"{C5} - - {C5b}", f"{C69} - [. . {C69}{{stacc}} .] [. . . {C6}]", f"- - - ."])
k.play("A", KA, dyn="mp")
k.play("B", " | ".join([lay(K4, Kb7), lay(Kb7, tie=True), lay(K3, C6), lay(C6, tie=True), lay(K4, Kb7), lay(Kb7, tie=True), f"{K3} - - -", f"{K67} - - ."]), dyn="mp | mp | mp | mp | mf | mf | mp | mp")
def hit(c, n=None):
    """A' 换的打法：左手跟着底鼓落，第二拍末、第三拍后半各一下"""
    return f"[{c} - - .] [. . . {c}{{stacc}}] [. . {c} -] " + (f"[- . . {n}]" if n else "[- .]")
k.play("A'", " | ".join([hit(C2), hit(C5), hit(C1), hit(C6), f"[{C2} - - .] [. . . {C2}{{stacc}}] [. . . {C2}!] -", f"{C5} - - {Kb9}", hit(C69), hit(C6)]), dyn="mf")
k.play("outro", f"{C2} - {Kb2} - | {C1}{{strum up 60}} - - -", dyn="mf | mp")
kt = s.track("keys_top", sf("electric_piano"), "counter", at="F4", pan=.1, width=.8, gain=1.5, out="tape", send={"room": -14, "plate": -14}, fx=kfx, player="电钢琴")
kt.play("A", ". . . . | . [. (3 6)] [- (2 5)] [- .] | . . . . | . [. (2 5)] [- (1 3)] [- .] | . . . . | . . . . | . . . . | . [. . 3 5] [6 - 5 3] [2 - - .]", dyn="mf")
kt.play("A'", None)

# ── 贝斯 ─────────────────────────────────────
bs = s.track("bass", sf("fingered_bass"), "bass", at="F1", gain=1, send={"room": -26}, fx=[E.filter(type="lp", cutoff=1100, res=0, slope=12), E.eq(lowcut=42, low_f=80, low_g=-3), E.sat(type="tape", drive=7), E.comp(ratio=4, attack=20)])
g_ = "{dead; v .3}"
BA = ["[2 - - -] [- . . 2] [. . 6 -] [- . #4 -]", "[5 - - 5] [- . . .] [. . 5 5] [- . 7, -]", "[1 - - -] [- . . 1] [. . 5 -] [- . #5 -]", "[6 - - 6] [- . . .] [. . 6 3] [- . b3 -]",
      "[2 - - -] [- . . 2] [. . 6 -] [- . #4 -]", "[5 - - 5] [- . . .] [. . 5 5] [- . 7, -]", "[1 - - -] [- . . 1] [. . 5 -] [- . #5 -]", "[6 - - 6] [- . . .] [3 . 6 -] [- . b3 -]"]
bs.play("A", " | ".join(BA), dyn="mf")
bs.play("B", "[4 - - -] [- - - .] [. . 1' -] [- . 3 -] | [b7, - - -] [- . . .] [. . 4 -] [- . 2 -] | [3 - - -] [- - - .] [. . 7 -] [- . b7 -] | [6 - - -] [- . . .] [. . 3 -] [- . #4 -] "
             "| [4 - - -] [- - - .] [. . 1' -] [- . 3 -] | [b7, - - -] [- . . .] [. . 4 -] [- . 2 -] | 3 - - - | 6, - [. 6] [b3 .]", dyn="mp | mp | mp | mp | mf | mf | mp | mp<f")
bs.play("A'", " | ".join(BA), dyn="f"); bs.play("A':5", "[2 - - -] [- . . 2] [. . . 6!] [- . #4 -]", dyn="f"); bs.play("A':6", "[5 - - 5] [- . . .] [. . 5 5] [b2 - - .]", dyn="f")
bs.play("outro", "[2 - - -] [- . . 2] [b2 - - -] [- . b2 -] | 1 - - -", dyn="mf | mp")

# ── 鼓 ──────────────────────────────────────
dr = s.track("drums", kit("std"), "drums", gain=2.5, send={"room": -13},
             fx=[E.bitcrush(bits=12, rate=26040), E.sat(type="tape", drive=9), E.eq(low_f=90, low_g=2, f2=400, g2=-1.5, q2=.9, high_f=7000, high_g=-3, highcut=11000), E.comp(ratio=4, attack=22, release=90, threshold=-22)])
def bars(where, *b, **kw):
    names = sorted({x for d in b for x in d}); dr.play(where, {x: " | ".join(d.get(x, "................") for d in b) for x in names}, **kw)
plus = lambda d, **kw: {**d, **kw}
D1 = dict(kick="X......x..x.....", snare="....X..o....X...", hat="X.x.X.xoX.x.X.x.")
D2 = dict(kick="X..x......xx....", snare="....X....o..X..o", hat="X.x.X.x.X.xoX.x.")
D3 = plus(D1, hat="X.x.X.xoX.x.X...", openhat="..............x.")
F1 = dict(kick="X..x......x.....", snare="....X....o..X.xx", hat="X.x.X.x.X.x.....")
bars("intro:2", dict(kick="X..x......xx....", snare="....X....o..X.xx", hat="X.x.X.xoX.x....."), dyn="mf")
bars("A", D1, D2, D1, plus(D2, snare="....X....o..X.o."), D1, D2, D3, F1, dyn="mf")
B1 = dict(kick="X......x..x.....", rim="....X.......X...", shaker="x.xox.xox.xox.xo")
bars("B:1-6", B1, plus(B1, kick="X.........xx...."), B1, plus(B1, kick="X.........xx...."), B1, plus(B1, kick="X.........x.....", rim="....X.....x.X..."), dyn="mp<mf")
bars("B:8", dict(kick="........x.....X.", snare="..........x.X.xx"), dyn="mf<f")
E1 = plus(D1, shaker="o.xoo.xoo.xoo.xo", clap="....x.......x...")
E2 = plus(D2, shaker="o.xoo.xoo.xoo.xo", clap="....x.......x...")
bars("A'", plus(E1, crash="x..............."), E2, plus(E1, hat="X.x.X.xoX.x.X...", openhat="..............x."), E2, plus(E1, kick="X......x...X....", crash="...........X....", hat="X.x.X.xoX.x...x."), plus(E2, kick="X..x......x.X..."), plus(E1, hat="X.x.X.xoX.x.X...", openhat="..............x."), plus(F1, clap="....x..........."), dyn="f")
bars("outro", dict(kick="X......xX.....x.", snare="....X.......X...", hat="X.x.X.x.X.x.X.x."), dict(kick="X..............."), dyn="mf | mp")

# ── 唱片底噪和窗外的雨 ─────────────────────────────────
breathe = E.duck(side="drums", depth=5, release=220)
v = s.track("dust", synth("vinyl"), "texture", at="F3", gain=at("start=5 A=2.5 outro=5"), fx=[breathe]); v.play("*", "1 - - - | - - - -"); v.play("up", "1")
r = s.track("rain", synth("rain"), "texture", at="F3", width=1.3, gain=at("start=3 A=1 B:7=2 A'=0 outro=3"), fx=[E.filter(type="lp", cutoff=6000, res=0, slope=12), breathe]); r.play("*", "1 - - - | - - - -"); r.play("up", "1")

s.master(lufs=-14, tp=-1, chain="lofi", fx=[E.comp(threshold=-21, ratio=2.5, attack=25, release=130), E.sat(type="tape", drive=4)])
