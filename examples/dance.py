"""电子舞曲：Progressive House，128，八十五秒

一句话：隔着门听见一句短旋律，十五秒门开；一架钢琴把它说慢一倍，再开一次更高的。
曲式：起 4｜推 4｜落 16｜空 4｜冲 4｜顶 12｜收 1，两次落下在第 9、33 小节（15 秒、60 秒）。
主旋律：弱起低八度的 5 一跳到顶，5' 3' 1' 砸下来，没站稳又从 5' 走下来；头四个音全是附点八分，跨着拍子走。
  说三遍，第四遍整句抬四度，摸到 1''。
谁干什么：拨奏先闷着说；落下以后锯齿主音唱，和弦墙每个音都把旋律顶在墙头，低音同一个嘴型，长音留给侧链一口一口地喘；
  落：第五小节低音改成让开底鼓的滚动十六分；第九小节琶音进来，主角一拖长音，高处就用它的头三个音回一句。
  空：只剩钢琴和一层气，把那句放慢一倍，和声第一次从六级走起，停在升七音上。冲：回到原速，军鼓加密，最后一拍全停。
  顶：和声留在六级起头，上面多一条弦乐长线；末四小节再叠高八度，属和弦正经收住，一记停。
"""
import re
from yue import *

s = Song("电子舞曲", idiom="electronic", key="G minor", tempo=128, meter="4/4", feel="straight", human=0, level="f", seed=8,
         form="起:4 推:4 落:16 空:4 冲:4 顶:12 收:1", brief="dance.brief.json")

s.chords("起", "i | VI | III | VII")
s.chords("推", "i | VI | iv7 | VII")
s.chords("落", "i | VI | III | VII | i | VI | iv7 | VII")
s.chords("空", "VImaj7 | i/5 | iv7 | V7sus4@2 V7@2")
s.chords("冲", "VImaj7 | i | iv7 | V7")
s.chords("顶", "VImaj7 | i | III | VII | VImaj7 | i | iv7 | VII | VImaj7 | VII | iv7 | V7")
s.chords("收", "i")
s.level("起", "mp"); s.level("推", "mp<f"); s.level("落", "f"); s.level("空", "mp"); s.level("冲", "mp<f"); s.level("顶", "ff"); s.level("收", "ff")

s.claim("hook", "*", "[5' - - 3'] [- - 1' -] [- 5' - -] [4' - 3' -] | [2' - - .] . . .", 12, 4, .3)
s.claim("groove", "落 顶", "four_floor")
s.allow("dance_grid", "收", "第 45 小节只是收尾那一记落在下一个乐句的头上，后面没有人接着混，不必补满四小节")

# ── 空间 ──
PUMP = dict(every="1/4", attack=6, hold=40, release="1/8d", shape=1.1)          # 侧链：每一拍压下去，附点八分的工夫放回来
s.bus("hall", E.reverb(type="hall", decay=2.6, predelay=24, damp=.35, lowcut=320, highcut=9000, mix=1), E.duck(depth=8, **PUMP))
s.bus("plate", E.reverb(type="plate", decay=1.2, predelay=12, lowcut=350, highcut=10000, mix=1))

# ── 主旋律 ──
A1 = "[5' - - 3'] [- - 1' -] [- 5' - -] [4' - 3' -] | [2' - - 3'] [- - 1' -] - [- - 5 -]"
A2 = "[5' - - 3'] [- - 1' -] [- 5' - -] [4' - 3' -] | [2' - - 3'] [- - 4' -] - [- - 5 -]"
A3 = "[5' - - 3'] [- - 1' -] [- 5' - -] [4' - 3' -] | [2' - - 3'] [- - 1' -] - [- - 1' -]"
B_ = "[1'' - - 6'] [- - 4' -] [- 1'' - -] [7' - 6' -] | [5' - - 4'] [- - 2' -] - [- - 5 -]"
END = "[1'' - - 6'] [- - 4' -] [- 1'' - -] [7' - 6' -] | [5' - - 4'] [- - 2' -] [- 5' - -] [#7' - - .]"
BGAP = B_.replace("- [- - 5 -]", "- [. . 5 -]")                              # 落下之前那一拍全空，只留弱起这一声
TUNE = f"{A1} || {A2} || {A3} || {B_}"

pl = s.track("pluck", synth("pluck", L0__env__d=.5, L0__env__r=.18), "lead", at="G3", label="拨奏", send={"hall": -13, "plate": -14},
             fx=[E.filter(type="lp", cutoff=at("起=850 起:3=1300 推=2400 推.end=12000 落=9000"), res=.12), E.delay(time="1/8d", feedback=.34, mix=.2, lowcut=500, highcut=7000)],
             gain=at("起=5 推=3.5 落=-5 冲=3 顶=-5"))
pl.play("起", f"{A1} || {A2}", dyn="mf"); pl.play("推", f"{A3} || {BGAP}", dyn="mf<f"); pl.play("冲:4", ". . . [. . 5 -]", dyn="f")
pl.play("落", TUNE); pl.play("顶", f"{TUNE} || {A2} || {END}"); pl.play("收", "1'' . . .")

LEAD = synth([{"osc": "supersaw", "unison": 7, "detune": 13, "spread": .7, "filter": [{"type": "hp", "cutoff": 220}, {"type": "lp12", "cutoff": 7500, "res": .1, "key": .3}],
               "modenv": {"to": "cutoff", "depth": 1.2, "d": .18}, "env": {"a": .003, "d": .35, "s": .78, "r": .12}},
              {"osc": "square", "level": -11, "filter": {"type": "lp12", "cutoff": 3200, "key": .4}, "env": {"a": .002, "d": .3, "s": .6, "r": .1}},
              {"osc": "supersaw", "semi": 12, "unison": 5, "detune": 10, "level": -9, "filter": {"type": "hp", "cutoff": 700}, "env": {"a": .003, "d": .3, "s": .7, "r": .12}}])
ld = s.track("lead", LEAD, "lead", at="G3", label="锯齿主音", send={"hall": -11, "plate": -15}, gain=at("推=0 落=1.5 冲=0 顶=2"),
             fx=[E.eq(lowcut=180, f1=2600, g1=1.5, q1=.8), E.sat(drive=6, mix=.5), E.duck(depth=2.5, **PUMP), E.delay(time="1/8d", feedback=.25, mix=.1, lowcut=700, highcut=7000)])
ld.play("推:4 冲:4", ". . . [. . 5 -]"); ld.play("落", TUNE); ld.play("顶", f"{TUNE} || {A2} || {END}"); ld.play("收", "1''! . . .")

# ── 和弦墙：每个主旋律音底下挂两个和弦音，墙头就是旋律；弱起那一声只留给主音 ──
UNDER = {"i": {"5'": "1' 3'", "3'": "5 1'", "1'": "3 5", "4'": "5 1'", "2'": "3 5"}, "VI": {"5'": "1' 3'", "3'": "6 1'", "1'": "3 6", "4'": "6 1'", "2'": "3 6"},
         "III": {"5'": "7 3'", "3'": "5 7", "1'": "3 5", "4'": "7 3'"}, "VII": {"2'": "4 7", "3'": "4 7", "4'": "7 2'", "5'": "7 2'"},
         "iv": {"1''": "4' 6'", "6'": "1' 4'", "4'": "6 1'", "7'": "1' 4'"}, "V": {"5'": "#7 2'", "4'": "#7 2'", "2'": "5 #7", "#7'": "2' 5'"}}
def wall(tune, chords):
    bars = re.sub(r"\[- - \d'? -\](?= *(\||$))", "[- - . .]", tune).replace("||", "|").split("|")
    return " | ".join(re.sub(r"#?\d'+", lambda m: f"({UNDER[c][m[0]]} {m[0]})", b) for b, c in zip(bars, chords.split()))
SAW = synth([{"osc": "supersaw", "unison": 7, "detune": 19, "spread": 1, "filter": [{"type": "hp", "cutoff": 170}, {"type": "lp12", "cutoff": 8000, "res": .08}],
              "modenv": {"to": "cutoff", "depth": .9, "d": .22}, "env": {"a": .003, "d": .5, "s": .75, "r": .14}},
             {"osc": "supersaw", "semi": 12, "unison": 5, "detune": 15, "spread": 1, "level": -10, "filter": {"type": "hp", "cutoff": 600}, "env": {"a": .004, "s": .8, "r": .14}},
             {"osc": "noise", "level": -21, "filter": {"type": "hp", "cutoff": 5000}, "env": {"a": .001, "d": .12, "s": .15, "r": .08}}])
ch = s.track("stab", SAW, "chords", at="G3", hi="Bb4", voicing="close", label="和弦墙", width=1.8, send={"hall": -13}, gain=at("推=3 落=5.5 冲=4 冲.end=6 顶=6"),
             fx=[E.filter(type="lp", cutoff=at("起=300 推=500 推.end=9000 落=16000 空.end=16000 冲=400 冲.end=11000 顶=18000"), res=.1), E.eq(lowcut=190, f1=420, g1=-2, q1=.8, high_f=6500, high_g=3), E.sat(drive=6, mix=.5), E.duck(depth=9, **PUMP)])
ch.play("推", "[x x]*4 | [x x]*4 | [x x x x]*4 | [x x x x] [x x x x] [x x x .] .", dyn="p<f")
ch.play("落", wall(TUNE, "i VI III VII i VI iv VII")); ch.play("顶", wall(f"{TUNE} || {A2} || {END}", "VI i III VII VI i iv VII VI VII iv V"))
ch.play("冲", "x - - - | x - - - | [x . x x] [. x x .] [x . x x] [. x x .] | [x x x x] [x x x x] [x x x .] .", dyn="p<f")
ch.play("收", "(3' 5' 1'')! . . .")

pad = s.track("pad", synth("pad_warm", cutoff=1400), "pad", at="D3", hi="G4", voicing="close", label="铺底", width=1.2, send={"hall": -12}, gain=at("起=2 落=0 空=3 顶=0"),
              fx=[E.filter(type="lp", cutoff=at("起=500 推=900 推.end=4000 落=3000 空=1200 冲.end=5000 顶=3500"), res=.05), E.duck(depth=10, **PUMP)])
pad.play("起 推 落 空 冲 顶", "x - - -"); pad.play("推:4 冲:4", "x - - ."); pad.play("空:4", "x - x -")

air = s.track("air", synth("pad_air"), "pad", at="G4", hi="Bb5", voicing="open", label="空气", width=1.4, send={"hall": -6}, gain=at("空=9 冲=7 冲.end=0"))
air.play("空 冲:1-2", "x - - -", dyn="mp"); air.play("空:4", "x - x -", dyn="mp")

# ── 低音 ──
BASS = synth([{"osc": "saw", "unison": 2, "detune": 6, "spread": .2, "filter": {"type": "lp24", "cutoff": 520, "res": .2, "key": .3}, "modenv": {"to": "cutoff", "depth": 2.2, "d": .16},
               "drive": 5, "env": {"a": .003, "d": .4, "s": .7, "r": .05}},
              {"osc": "sine", "phase": 0, "level": -1, "env": {"a": .004, "s": 1, "r": .05}}], mono=True, glide=.03)
bs = s.track("bass", BASS, "bass", at="F1", label="低音", fx=[E.duck(depth=11, **PUMP), E.sat(drive=4, mix=.5), E.mono_below(freq=160)], gain=3)
hit = lambda r, o, tail: f"[{r} - - {r}] [- - {r} -] [- {r} - -] [{o} - {r} .] | {tail}"
bs.play("落:1-4", " | ".join([hit("1", "1'", "[6 - - 6] [- - 6 .] [. 6 . 6] [6' . 5 4]"), hit("3", "3'", "[7, - - 7,] [- - 7, .] [. 7, . 7,] [7 . 7, #7,]")]))
roll = lambda r, o, t="": f"[. {r} {r} {o}] [. {r} {r} {r}] [. {r} {r} {o}] " + (t or f"[. {r} {o} {r}]")
bs.play("落:5-8", " | ".join([roll("1", "1'"), roll("6", "6'", "[. 6 6 5]"), roll("4", "4'"), "[7, - - 7,] [- - 7, .] [. 7, 7 .] ."]))
bs.play("落:9-16", " | ".join([roll("1", "1'"), roll("6", "6'", "[. 6 5 4]"), roll("3", "3'"), roll("7,", "7", "[. 7 7, #7,]"),
                               roll("1", "1'"), roll("6", "6'", "[. 6 6 5]"), roll("4", "4'"), "[7, - - 7,] [- - 7, -] [- . . .] ."]))
bs.play("顶:1-8", " | ".join([roll("6", "6'"), roll("1", "1'", "[. 1 1 2]"), roll("3", "3'"), roll("7,", "7", "[. 7 5 7]"),
                              roll("6", "6'"), roll("1", "1'", "[. 1 2 3]"), roll("4", "4'"), "[7, - - 7,] [- - 7, .] [. 7, . 7,] [7 . 5 7]"]))
bs.play("顶:9-12", " | ".join([roll("6", "6'"), roll("7,", "7", "[. 7 2 3]"), roll("4", "4'"), "[5 - - 5] [- - 5 -] [- 5 - -] [#7, - - .]"])); bs.play("收", "1! . . .")
bs.play("空", "6{v .5} - - - | 5 - - - | 4 - - - | 5 - - -", dyn="p")

# ── 落的后八小节：琶音、长音里的回话 ──
arp = s.track("arp", synth("pluck", cutoff=900, L0__env__d=.22), "arp", at="D4", hi="D6", voicing="close", label="琶音", pan=.3, width=1.4, send={"hall": -11}, gain=4,
              fx=[E.eq(lowcut=400), E.duck(depth=6, **PUMP), E.delay(time="1/8", feedback=.3, mix=.2, lowcut=700)])
arp.play("落:9-16 顶", "[v1 v3 v2 v4] [v3 v2 v4 v3] [v1 v3 v2 v4] [v3 v4 v2 v3]", dyn="mf"); arp.play("落:16", "[v1 v3 v2 v4] [v3 v2 v4 .] . ."); arp.play("顶:12", ". . . .")
an = s.track("answer", synth("pluck", L0__env__d=.6, L1__level=-20, cutoff=2600), "counter", at="G4", label="高音对句", pan=-.2, send={"hall": -8}, gain=at("落=8.5 顶=6"),
             fx=[E.eq(lowcut=450), E.duck(depth=4, **PUMP), E.delay(time="1/8d", feedback=.42, mix=.3, lowcut=700, highcut=8000)])
an.play("落:9-16", ". . . . | . . [5' - 3' -] [1' - . .] | . . . . | . . [4' - 2' -] [7 - . .] | . . . . | . . [5' - 3' -] [1' - . .] | . . . . | . . . .", dyn="mf<f")
an.play("顶:1-8", ". . . . | . . [5' - 3' -] [1' - . .] | . . . . | . . [4' - 2' -] [7 - . .] | . . . . | . . [5' - 3' -] [1' - . .] | . . . . | . . [7 - 2' -] [4' - . .]", dyn="f")
sky = s.track("sky", synth("pad_strings"), "counter", at="G4", label="高音长线", width=1.3, send={"hall": -9}, gain=1, fx=[E.eq(lowcut=500, high_g=2), E.duck(depth=6, **PUMP)])
sky.play("顶", "3' - - - | - - - 2' | 3' - - - | 4' - - - | 5' - - - | - - - 4' | 3' - - 4' | 2' - - - | 3' - - 4' | 2' - - - | 3' - - 4' | 5' - - .", dyn="mf")
OCT = synth([{"osc": "supersaw", "unison": 5, "detune": 12, "spread": .8, "filter": [{"type": "hp", "cutoff": 450}, {"type": "lp12", "cutoff": 9000, "res": .05}], "env": {"a": .004, "d": .3, "s": .75, "r": .14}}])
o8 = s.track("octave", OCT, "counter", at="G4", label="高八度", send={"hall": -10}, gain=0, fx=[E.eq(lowcut=450), E.duck(depth=3, **PUMP)])
o8.play("顶:9-12", f"{A2} || {END}"); o8.play("收", "1'' . . .")

# ── 钢琴 ──
rh = s.track("piano", sf("piano"), "lead", at="G3", label="钢琴", player="钢琴", send={"hall": -9}, pedal="chord", fx=[E.eq(lowcut=90, f1=3000, g1=2, q1=.7, high_g=4)], gain=at("空=5 冲=1 冲:4.4=1 冲:4.4=-50"))
rh.play("空", "5' [- 3'] - 1' | [- 5'] - 4' 3' | 2' [- 3'] - 1' | - - #7 [- 5]", dyn="mp<mf>mp")
rh.play("冲", f"{A3} || " + B_.replace("- [- - 5 -]", "- ."), dyn="mf<f")
lh = s.track("piano_l", sf("piano"), "chords", at="G3", label="钢琴", player="钢琴", hand="左", send={"hall": -10}, pedal="chord", fx=[E.eq(lowcut=60)], gain=at("空=0 冲=-1 冲:4.4=-1 冲:4.4=-50"))
g, c, d = "(G3 Bb3 D4)", "(Eb3 Bb3 D4)", "(A3 C4 D4)"                          # 低音一级级往下，上面三个音几乎不动
lh.play("空", f"Eb2 [- {g}] - {g} | D2 {g} - [- {g}] | C2 [- {c}] - {c} | D2 {d} {d} -", dyn="p<mp")
beat = lambda b, x: f"[{b} - - {x}] [- - {x} -] [- {x} - -] [{x} - - -]"
lh.play("冲", f"{beat('Eb2', g)} | {beat('G2', g)} | {beat('C2', '(G3 Bb3 Eb4)')} | [D2 - - {d}] [- - {d} -] - .", dyn="mp<f")

# ── 鼓 ──
REAL = kit("std")
K9 = kit("909", kick=synth("kick_909", tune=-.7), crash=REAL["crash"], ride=REAL["ride"], shaker=REAL["shaker"], mix={"kick": 2.5, "hat": -5, "openhat": -4})
dr = s.track("drums", K9, "drums", label="鼓组", fx=[E.filter(type="lp", cutoff=at("起=260 起:3=420 推=900 推.end=20000 落=20000"), res=.05), E.eq(high_f=8000, high_g=3)])
dr.play("起", {"kick": "x...x...x...x..."}, dyn="mp"); dr.play("推:1-3", {"kick": "x...x...x...x...", "clap": "....x.......x..."}, dyn="mp<f")
G1 = {"kick": "X...X...X...X...", "clap": "....X.......X...", "openhat": "..x...x...x...x.", "hat": "x..xx..xx..xx..x"}
dr.play("落:1-8", G1)
dr.play("落:8", {"kick": "X...X...X.......", "clap": "....X.......X.xX", "openhat": "..x...x...x.....", "hat": "x..xx..xx..x...."})
dr.play("落:4", {**G1, "snare": "..............oX"})
dr.play("落:9-16", {**G1, "shaker": "xoXoxoXoxoXoxoXo", "clap": "....X.......X...|....X..x....X..."}); dr.play("落:13-15", {**G1, "shaker": "xoXoxoXoxoXoxoXo", "ride": "..x...x...x...x."})
dr.play("落:16", {"kick": "X...X...........", "clap": "....X...........", "openhat": "..x...x.........", "hat": "x..xx..x........"})
dr.play("冲:1-2", {"kick": "x...x...x...x..."}, dyn="mp<mf")
dr.play("顶", {**G1, "ride": "x.x.x.x.x.x.x.x.", "shaker": "xoXoxoXoxoXoxoXo", "snare": "....x.......x...", "clap": "....X.......X...|....X..x....X..x"})
dr.play("落:12", {**G1, "shaker": "xoXoxoXoxoXoxoXo", "snare": "...........o..oX"})
dr.play("顶:4", {**G1, "ride": "x.x.x.x.x.x.x.x.", "shaker": "xoXoxoXoxoXoxoXo", "snare": "....x......ox.oX"})
dr.play("顶:8", {"kick": "X...X...X.......", "clap": "....X.......X.xX", "snare": "....x.......x.xx", "openhat": "..x...x...x.....", "hat": "x..xx..xx..x...."})
dr.play("顶:12", {"kick": "X..X..X..X..X...", "clap": "X..X..X..X..X..."}); dr.play("收", {"kick": "X...............", "crash": "X...............", "clap": "X..............."})
dr.play("落:5-7", {**G1, "shaker": "..x...x...x...x."}); dr.play("落:5", {**G1, "crash": "x...............", "hat": "...xx..xx..xx..x", "shaker": "..x...x...x...x."})
dr.play("落:1 顶:1", {**G1, "crash": "X...............", "hat": "...xx..xx..xx..x"}); dr.play("落:9 顶:9", {**G1, "crash": "X...............", "hat": "...xx..xx..xx..x", "shaker": "xoXoxoXoxoXoxoXo"})

rl = s.track("roll", kit("909"), "perc", label="军鼓滚", send={"plate": -10}, gain=-4, fx=[E.eq(lowcut=at("推=150 推.end=700 落=150 冲=150 冲.end=900"))])
rl.play("推", {"snare": "................ | ....x.......x... | x...x...x...x... | x.x.x.x.xxxx...."}, dyn="mp<f")
rl.play("冲", {"snare": "x...x...x...x... | x.x.x.x.x.x.x.x. | xxxxxxxxxxxxxxxx | [x*8] [x*8] [x*8] ."}, dyn="mp<ff")

# ── 过门 ──
fx = s.track("fx", synth("riser"), "fx", at="G3", label="上升", send={"hall": -12}, gain=2)
fx.play("推 冲", "1 - - - | - - - - | - - - - | - - - .", dyn="f")
dn = s.track("down", synth("downer"), "fx", at="G3", label="下坠", send={"hall": -10}, gain=5); dn.play("落:1 顶:1 空:1", "1 - - -")
im = s.track("impact", synth("impact"), "fx", at="G2", label="重击", send={"hall": -12}, gain=4); im.play("落:1 空:1 顶:1 收", "1 . . .")
