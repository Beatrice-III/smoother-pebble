"""合成器浪潮：夜路、霓虹，一条带滑音的锯齿主音唱到底

曲式：过门 2｜A 8｜A' 8｜空 4｜A'' 8 升小三度｜A''' 8 换和弦加独奏｜断 1。
主旋律：5 5 3' 2'—｜1' 7—，同一句说两遍，底下和弦换掉；第三遍六度大跳变成八度，顶到 6'，一级一级落到 2'。
主旋律除了句头全在反拍上，抢在和弦前半拍到；低音和鼓钉在正拍，两边一直在拉。
和声：VI VII i III｜VI iv i64 V，V 每次都躲去 VI，到最后一小节才给 i。末一遍前半换成 iv VII III VI，同一句话忽然亮了。
谁干什么：贝斯十六分不停，滤波一段比一段开，八度跳在主旋律起音的地方；军鼓、嗵鼓进门限混响，响一下就切断；
铺底管和弦；弦机在头上挂一条长线；琶音三个一组绕着四拍走；钟在主音拖长音时回嘴；铜管和主音一起抢拍；合成吉他最后来独奏。
"""
from yue import *

s = Song("合成器浪潮", idiom="electronic", key="A minor", tempo=108, meter="4/4", feel="mechanical", human=.12, level="mf", seed=11,
         form="过门fill:2 A:8 A':8 空:4 A'':8 A''':8 断:1", brief="synthwave.brief.json")
s.key("A'' A''' 断", "C minor")
s.chords("过门fill", "i | -")
s.chords("A", "VImaj7 | VII | i7 | IIImaj7 | VImaj7 | iv7 | i64 | Vsus4@2 V@2")
s.chords("空", "VImaj7 | VII | iv7 | VII")                               # 末小节的 G 就是 C 小调的属和弦
s.chords("A'''", "iv9 | VII | IIImaj7 | VImaj7 | i | iv7 | i64 | Vsus4@2 V@2")
s.chords("断", "i")
s.level("过门fill", "f"); s.level("A", "mf"); s.level("A'", "mf | mf | mf | mf<f | f | f | f | f"); s.level("空", "mf | mf | mp | mp<f"); s.level("A'' A''' 断", "ff")

# ── 音色 ──
VIB = {"to": "pitch", "rate": 5.6, "depth": .24, "delay": .4, "fade": .45, "phase": 0}
def lp(c, res=.1, key=.4, **k): return {"type": "lp24", "cutoff": c, "res": res, "key": key, **k}
def fe(depth, d, s=.2, a=.002, r=.1): return {"to": "cutoff", "depth": depth, "a": a, "d": d, "s": s, "r": r}
def shot(d, h=0): return {"a": .0006, "h": h, "d": d, "s": 0, "gate": False}
lead_ = synth([{"osc": "saw", "unison": 3, "detune": 9, "spread": .5, "drive": 5, "filter": lp(2300, .22, .45), "modenv": fe(1.5, .5, .35, .004, .3), "lfo": VIB, "env": {"a": .006, "d": .5, "s": .82, "r": .2}},
               {"osc": "pulse", "pw": .3, "level": -7, "cents": -6, "filter": lp(2600, .1, .45), "lfo": [VIB, {"to": "pw", "rate": .5, "depth": .12}], "env": {"a": .008, "s": .9, "r": .2}},
               {"name": "hi", "osc": "saw", "semi": 12, "unison": 2, "detune": 7, "spread": .6, "level": -60, "filter": lp(4200, .1, .3), "lfo": VIB, "env": {"a": .006, "s": .85, "r": .2}}],
              mono=True, glide=.075, vel_db=16)
bass_ = synth([{"osc": "saw", "unison": 2, "detune": 7, "spread": .15, "drive": 7, "filter": lp(520, .3, .4, vel=2.4), "modenv": fe(2.1, .11, .12, r=.05), "env": {"a": .002, "d": .16, "s": .55, "r": .03}},
               {"osc": "pulse", "pw": .5, "level": -5, "filter": lp(460), "modenv": fe(1.7, .09, .1, r=.05), "env": {"a": .002, "d": .16, "s": .6, "r": .03}},
               {"osc": "sine", "level": -9, "phase": 0, "env": {"a": .003, "d": .2, "s": .7, "r": .03}}], mono=True, vel_db=16)
pad_ = synth([{"osc": "saw", "unison": 5, "detune": 13, "spread": 1, "filter": lp(1300, .12, .35), "modenv": fe(.8, 1.4, .5, .4, 1), "lfo": {"to": "cutoff", "rate": .16, "depth": .35, "shape": "drift"},
               "env": {"a": .07, "d": 1, "s": .88, "r": .6, "curve": 3}},
              {"osc": "pulse", "pw": .38, "unison": 2, "detune": 8, "spread": 1, "level": -6, "filter": lp(1100), "lfo": {"to": "pw", "rate": .35, "depth": .15}, "env": {"a": .1, "s": .9, "r": .6, "curve": 3}}], vel_db=16)
solina = synth([{"osc": "saw", "unison": 6, "detune": 12, "spread": 1, "filter": [{"type": "hp", "cutoff": 500}, {"type": "lp12", "cutoff": 4500}], "lfo": [{**VIB, "depth": .08}, {"to": "amp", "rate": 5.8, "depth": .07}],
                 "env": {"a": .25, "s": .95, "r": .7, "curve": 3}}], vel_db=16)
arp_ = synth([{"osc": "pulse", "pw": .3, "unison": 2, "detune": 8, "spread": .8, "filter": lp(900, .3, .5), "modenv": fe(2.2, .12, 0), "env": {"a": .002, "d": .28, "s": 0, "r": .12}},
              {"osc": "saw", "semi": 12, "level": -12, "filter": {"type": "lp12", "cutoff": 3000}, "env": {"a": .002, "d": .14, "s": 0, "r": .08}}], vel_db=16)
bell_ = synth([{"osc": "fm", "ops": [{"index": 1, "d": 1.8, "s": 0, "r": .5}, {"ratio": 3.5, "index": 1.3, "to": 0, "d": .5, "s": 0, "vel": 1}, {"ratio": 1.003, "index": .5, "to": -1, "d": 1.5, "s": 0, "r": .5},
                                     {"ratio": 7, "index": .6, "to": 2, "d": .18, "s": 0, "vel": 1}], "env": {"a": .001, "r": .6}}], vel_db=16)
brass_ = synth([{"osc": "saw", "unison": 5, "detune": 14, "spread": .9, "filter": lp(1000, .15, .3, vel=2.5), "modenv": fe(2.3, .3, .35, .035), "env": {"a": .012, "d": .35, "s": .7, "r": .12}}], vel_db=16)
CRY = {**VIB, "rate": 5.9, "depth": .34, "delay": .2, "fade": .25}
gtr_ = synth([{"osc": "sync", "ratio": 1.5, "drive": 14, "filter": {"type": "lp12", "cutoff": 2600, "key": .4}, "modenv": {"to": "sync", "depth": .8, "d": .25, "s": .15}, "lfo": CRY, "env": {"a": .004, "d": .6, "s": .85, "r": .1}},
              {"osc": "saw", "cents": 7, "level": -4, "drive": 10, "filter": {"type": "lp12", "cutoff": 2200, "key": .4}, "lfo": CRY, "env": {"a": .004, "s": .9, "r": .1}}], mono=True, glide=.05, vel_db=14)
simmons = synth([{"osc": "tri", "modenv": [{"to": "pitch", "depth": 15, "d": .07}, {"to": "pitch", "depth": 5, "d": .32}], "drive": 6, "env": shot(.46, .02)},
                 {"osc": "noise", "level": -9, "filter": {"type": "bp", "cutoff": 900}, "modenv": fe(2, .1, 0), "env": shot(.16), "spread": .3}], vel_db=18)
snare_ = synth([{"osc": "tri", "hz": 186, "modenv": {"to": "pitch", "depth": 14, "d": .035}, "drive": 6, "env": shot(.17, .02)},
                {"osc": "noise", "level": -1, "filter": [{"type": "hp", "cutoff": 420}, {"type": "lp12", "cutoff": 9000}], "env": shot(.24, .02)},
                {"osc": "noise", "level": -3, "filter": {"type": "bp", "cutoff": 1700, "res": .2}, "env": shot(.05)}], master_drive=4, vel_db=18)
E8 = kit("electronic")                                                    # 鼓机的底鼓和军鼓

# ── 空间：板混响给旋律；门限混响给军鼓和嗵鼓，军鼓一收就切 ──
s.bus("plate", E.reverb(type="plate", decay=2.4, predelay=30, lowcut=350, highcut=8000, mix=1))
s.bus("gate", E.reverb(type="hall", decay=2.6, predelay=0, damp=.25, lowcut=160, highcut=9000, mix=.43), E.gate(side="big", threshold=-34, range=70, attack=.5, hold=170, release=35), gain=2)
def echo(t, mix, fb=.3, **k): return E.delay(time=t, feedback=fb, lowcut=400, highcut=4200, pingpong=True, mix=mix, **k)
PUMP = dict(side="kick", attack=3, hold=25)

lead = s.track("lead", lead_, "lead", at="A3", label="锯齿主音", gain=at("A=0 A'=1 A''=1 A'':5=2 A'''=1"), send={"plate": -7}, fx=[E.eq(f1=1500, g1=2, q1=.8), echo("1/8d", .22, duck=6)])
twin = s.track("twin", lead_, "counter", at="A3", label="锯齿二", gain=-4, pan=.3, send={"plate": -7})
gtr = s.track("gtr", gtr_, "counter", at="A3", label="合成吉他", pan=-.2, gain=1, send={"plate": -8}, fx=[E.eq(lowcut=250, f1=1100, g1=3, high_g=-3, highcut=6500), echo("1/4", .2, duck=6)])
bell = s.track("bell", bell_, "counter", at="A3", label="调频钟", pan=.35, gain=2, send={"plate": -5}, fx=[E.chorus(rate=.7, depth=2, mix=.4), echo("1/8d", .3, .4)])
bass = s.track("bass", bass_, "bass", at="E1", label="合成贝斯", fx=[E.eq(f1=140, g1=2, q1=.8), E.duck(depth=8, release=110, **PUMP)])
pad = s.track("pad", pad_, "pad", at="G3", hi="B4", voicing="close", label="模拟铺底", gain=at("过门fill=7 A=6 A'=5 空=4 A''=6"), width=1.4, send={"plate": -10}, fx=[E.chorus(rate=.55, depth=3.5, voices=4, mix=.5), E.duck(depth=8, release=190, **PUMP)])
strg = s.track("strg", solina, "pad", at="A3", label="弦机", gain=2, width=1.3, send={"plate": -6}, fx=[E.chorus(rate=.8, depth=3, voices=4, mix=.5)])
arp = s.track("arp", arp_, "arp", at="A4", voicing="close", label="琶音", pan=-.4, width=1.3, send={"plate": -10}, fx=[echo("1/8d", .32, .4)])
brass = s.track("brass", brass_, "chords", at="C4", hi="G5", voicing="close", label="合成铜管", gain=2, width=1.4, send={"plate": -9}, fx=[E.chorus(rate=.5, depth=2, mix=.35)])
kick = s.track("kick", kit("909", kick=E8["kick"]), "drums", label="底鼓", gain=-2)
big = s.track("big", kit("909", snare=snare_, tom1=simmons, tom2=simmons, floor=simmons, snare2=E8["snare"]), "drums", label="大军鼓与嗵鼓", out="gate")
hats = s.track("hats", kit("909"), "drums", label="镲", gain=-12, pan=.1, send={"plate": -20})
fx_ = s.track("fx", kit("909", rise=synth("riser"), boom=synth("impact")), "fx", label="音效", send={"plate": -12})

# ── 主旋律 ──
HOOK = P("5 [- 5/] [- 3'] [- 2'] | - - [1' 7] -", name="hook")
TOP = "5 [- 5/] [- 5'] [- 6'{slide_in -1 90}] | - - [5' 4'] [- 5'] | - - [4' 3'] [- 2'] | - - - ."
s.claim("hook", "*", "5 [- 5] [- 3'] [- 2'] | - - [1' 7] -", 8, 10, .3)
s.claim("cadence", "断:1", "PAC", line="lead")                               # 躲了三遍的主和弦，只在这里给
s.claim("shape", "*", "free INTRO=过门fill A=A,A' BREAK=空 CLIMAX=A'' CODA=断 top=A'':5 end=1", line="lead")
lead.play("A", HOOK * 2 + TOP, dyn="mf | mf | mf | mf | mf<f | f | f>mf | mf>mp")
lead.play("A'", HOOK * 2 + TOP, dyn="mf<f | f | f | f | f | f<ff | ff>f | f>mf")
lead.play("空:3-4", "4' - [- 3'] [- 4'] | - [5' 6'] 7' -", dyn="mp<f")
lead.play("A''", HOOK * 2 + TOP, dyn="f | f | f | f | f<ff | ff | ff | ff>f", L2__level=-4)
lead.play("A''':5-8", "5 [- 5/] [- 5'] [- 6'{slide_in -1 90}] | - - [5' 4'] [- 5'] | - - [4' 3'] [- 2'] | - - [#7 2'] -", L2__level=-4)
lead.play("断", "1' . . .", L2__level=-4)
LOW = "3 [- 3] [- 3'] [- 4'] | - - [3' 2'] [- 3'] | - - [2' 1'] [- #7] | - - "
twin.play("A':5-8", LOW + "- ."); twin.play("A''", "3 [- 3] [- 1'] [- 7] | - - [6 5] - | 3 [- 3] [- 1'] [- 7] | - - [6 5] - || " + LOW + "- .")
twin.play("A''':5-8", LOW + "[5 #7] -")

# ── 贝斯 ──
P1, RUN = "[h0! h0 h0 h0] [h0! h0 h0 h8] [h0! h0 h0 h0] [h0! h0 h8 h0]", "[h0! h0 h0 h0] [h0! h0 h0 h8] [h0! h0 h0 h0] [h0! h8 h5 h3]"
POP, ANS = "[h0! h0 h0 h0] [h0 h0 h8! h0] [h0 h0 h8! h0] [h0 h0 h8! h0]", "[h0! h0 h0 h0] [h0! h0 h0 h8] [h0! h0 h8! h0] [h0 h0 h0 h8]"
bass.play("过门fill", P(P1) * 2, cutoff=380)
bass.play("A", " | ".join([P1, P1, P1, RUN, P1, P1, P1, "[h0! h0 h0 h0] [h0! h0 h0 h0] h0! ."]))
bass.play("A' A''", " | ".join([POP, ANS, POP, RUN, POP, ANS, ANS, "[h0! h0 h0 h0] [h0! h0 h0 h8] [h0! h0 h0 h0] [h0! h0 h0 h0]"]), cutoff=680)
bass.play("空:3-4", "[h0 h0] [h0 h0] [h0 h0] [h0 h0] | [h0 h0 h0 h0] [h0 h0 h0 h0] [h0 h0 h0 h0] [h0! .]", dyn="mp<f", cutoff=300)
bass.play("A'''", " | ".join([POP, ANS, POP, RUN, POP, ANS, ANS, "[h0! h0 h0 h0] [h0! h0 h0 h0] h0! ."]), cutoff=900)
bass.play("断", "h0! . . .")

# ── 铺底、弦机、琶音、钟、铜管 ──
pad.play("*", "x - - -"); pad.play("A:8 A':8 A'':8 A''':8", "x - x -"); pad.play("断", "x . . ."); pad.play("A'':1-4", "x - - -", dyn="f")
strg.play("A:5-8 A'':5-8", "3'' - - - | 4'' - - - | 3'' - - - | 2'' - #7' .", dyn="mf")
strg.play("A''':1-4", "1'' - - - | 7' - - - | 5' - - - | 1'' - - -", dyn="mf")
ARP = "[v1 v2 v4 v1] [v2 v4 v1 v2] [v4 v1 v2 v4] [v3 v4 v3 v2]"
arp.play("A' A'' A'''", ARP); arp.play("A''':8", "[v1 v2 v4 v1] [v2 v4 v1 v2] v4 ."); arp.play("空:1-3", ARP, dyn="mp", cutoff=420)
bell.play("A'", ". . . . | [. 4'] [5' 7'] . . | . . . . | [. 3''] [2'' 7'] . . | . . . . | [. 6'] [1'' 4''] . . | [. 3''] [1'' 5'] . . | [. #7'] [2'' 5''] - .")
bell.play("空:1-2", HOOK.oct(1), dyn="ff")
brass.play("A''", "[x .] [. x] [. x] [. >x] | [- .] . [x x] . | [x .] [. x] [. x] [. >x] | [- .] . [x x] [. >x] | [- .] [. x] [. x] [. >x] | - . [x x] [. >x] | - . [x x] [. >x] | - . x .", dyn="f | f | f | f<ff | ff | ff | ff | ff")

# ── 合成吉他 ──
gtr.play("A''':1-7", "1''{slide_in -3 140} - - . | [5' 7' 1'' 2''] [- 1''] 2'' - | 3'' - [- 2''] [1'' 7'] | [1'' 7' 5' 3'] [4' 5' 7' 1''] 5''{slide_in -2 110} - | - - . . | . [4' 5' 7' 1''] 3'' - | 2'' [1'' 7' 5' 7'] 1'' -")
gtr.play("断", "1'' . . .")

# ── 鼓 ──
SN = "....X.......X..."
kick.play("过门fill", {"kick": "X.......X.x..... | X.......X......."})
kick.play("A", {"kick": "X.......X.x..... | X.......X.x...x."})
kick.play("A' A'''", {"kick": "X.....x.X.x..... | X.....x.X.x...x."})
kick.play("A''", {"kick": "X...X...X...X..."})
kick.play("A''':5-7", {"kick": "X...X...X...X.x."})
kick.play("A''':8", {"kick": "X.....x.X......."})
kick.play("断", {"kick": "X..............."})
def hit(where, sn, t1=None, t2=None, fl=None):
    row = lambda at: "".join("X" if i in at else "." for i in range(16))
    big.play(where, {k: row(v) for k, v in dict(snare=sn, snare2=sn, tom1=t1, tom2=t2, floor=fl).items() if v})
hit("A A' A'' A'''", [4, 12])
hit("过门fill:1", [4, 12]); hit("过门fill:2", [4], [8, 9], [11, 12], [14, 15])
hit("A:4 A''':2", [4, 12], None, [14], [15])
hit("A:8", [4], [8, 9], [11, 12], [14, 15])
hit("A':4 A'':4", [4, 12], [13], [14], [15])
hit("A':8", [4], [6, 7], [9, 10], [12, 13, 14, 15])
hit("空:4", [], [0, 1, 3, 4], [6, 7, 9, 10], [12, 13])
hit("A'':8 A''':4", [4, 12, 15], [6, 7], [9, 10], [13, 14])
hit("A''':8", [4, 14, 15], None, [6, 7], [9, 10])
hit("断", [0], None, None, [0])
hats.play("过门fill A:1-4", {"hat": "x.x.x.x.x.x.x.x."})
hats.play("A:5-8", {"hat": "x.x.x.x.x.x.x...", "openhat": "..............x."})
hats.play("A'", {"hat": "xoxoxoxoxoxoxoxo"})
hats.play("A''", {"hat": "xo.oxo.oxo.oxo.o", "openhat": "..x...x...x...x."})
hats.play("A''':1-4", {"hat": "xoxoxoxoxoxoxo.o", "openhat": "..............x."}); hats.play("A''':5-7", {"hat": "xo.oxo.oxo.oxo.o", "openhat": "..x...x...x...x."}); hats.play("A''':8", {"hat": "xoxoxoxo........"})
fx_.play("过门fill:2", {"rise": "x - - -"}); fx_.play("空:3-4", {"rise": "x - - - | - - - [- .]"}); fx_.play("过门fill:1 A:1 A':1 A''':1 断", {"crash": "x - - -"}); fx_.play("A'':6 A''':6", {"crash": "x - - -"}); fx_.play("A'':1", {"boom": "x - - -", "crash": "x - - -"})

s.master(chain="pop", fx=[E.sat(type="tape", drive=3)])
