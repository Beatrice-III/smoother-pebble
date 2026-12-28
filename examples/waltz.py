"""圆舞曲：管弦乐，E 小调，3/4

一架钢琴自己转起来，满堂都跟着转；转到最响的地方忽然全停，还是那架钢琴，把最后一句说完。
曲式：A A' B A''｜C 大调中段｜D 攒劲｜T U 升小三度满堂｜E 钢琴收
主旋律：同一个小弯（5 #4 5）往上够，六度、五度、七度，一次一次落回来；B 段把两小节的弯压成一小节，一路攀到最高音。
谁干什么：A 钢琴｜A' 单簧管，拨弦蹦嚓嚓｜B 小提琴攀高，大提琴反着往下走｜A'' 长笛高八度，单簧管跑八分
C 大提琴唱八度大跳的宽句；说第二遍时长笛在上面把主旋律换成大调叠上去｜D 低音半音上爬，木管弦乐一人一句
T 圆号、大提琴把中段那句唱成小调，压在主旋律下面｜U 最高音，停在属和弦上，全停｜E 从 D7 落回 E 小调
"""
from yue import *

s = Song("圆舞曲", idiom="film", key="E minor", tempo=172, meter="3/4", form="A:8 A':8 B:8 A'':8 C:16 D:8 T:8 U:8 E:6",
         feel="waltz_viennese", human=.5, level="mf", seed=4, brief="waltz.brief.json")
s.key("C D", "G major"); s.key("T U", "G minor"); s.key("E", "E minor")
s.tempo("A:1-4", "156>172"); s.tempo("A:5-8 A' B A''", 174); s.tempo("C", 168)
s.tempo("D:1-6", "172>192"); s.tempo("D:7-8", "176>126"); s.hold("D:8.3", .22); s.feel("D:8", "straight")
s.tempo("T", 178); s.tempo("U:1-3", 180); s.tempo("U:4-6", "168>140"); s.tempo("U:7-8", 126); s.hold("U:3.3", .1)      # 冲最高音之前顿一下
s.tempo("E:1-3", 162); s.tempo("E:4-5", "150>96"); s.tempo("E:6", 150)
for w, d in (("A", "mf"), ("A'", "mf"), ("B", "mf<f"), ("A''", "f"), ("C:1-8", "p"), ("C:9-16", "p<mp"), ("D", "p<ff"), ("T", "ff"), ("U", "f<ff"), ("E", "mf")): s.level(w, d)

s.chords("A", "i | i/3 | V43 | V7 | V65 | i | iv | V7"); s.chords("A':7-8 A'':7-8", "V7 | i")
s.chords("B U", "VI | VII7 | III | VI | iv | V65/V | V | V7"); s.chords("T", "i | i/3 | V43 | V7 | V65 | i | iv | V7")
s.chords("U:7", "V7")
s.chords("C", "I | I/5 | V43 | V7 | V65/ii | ii | V7 | V7 | I | I/5 | V43 | V7 | V7/IV | IV | iv | I")
s.chords("D", "V65/ii | ii | V65/iii | iii | V65/iv | iv | viio7/V | V7"); s.chords("E", "i | i/3 | V43 | V7 | V7 | i")

HOOK = "5 [#4 5] 3' | 2' - 1' | 5 [#4 5] 2' | 1' - #7"
s.claim("hook", "*", HOOK, 6, 5, .29)                                    # 四小节，六遍，四秒多说完第一遍
s.claim("groove", "A' B A'' C T", "waltz")
s.claim("shape", "*", "free top=U:4 end=PAC", line="piano+cl+v1+cello")
s.claim("tune", "T", "5, - - | 5 - 6 | 4 - - | - 3 2", line="corno")      # 中段的宽句回到满堂里，和主旋律叠唱

# ── 主旋律 ──
H = P("5~ [#4~ 5~] 3'~ | 2'{accent 2}~ - 1'{stacc} | 5~ [#4~ 5~] 2'~ | 1'{accent 2}~ - #7{stacc}", name="hook")
OPEN = H | P("5~ [#4~ 5~] 4'~ | 3'~ 2'~ 1'~ | 6~ - 1'~ | #7 - -")         # 问
SHUT = H | P("5~ [#4~ 5~] 4'~ | 3'~ 2'~ 1'~ | 2'~ - #7~ | 1' - .")        # 答
LIFT = P("1'~ [#7~ 1'~] 3'~ | 2'~ [#1'~ 2'~] 4'~ | 3'~ [2'~ 3'~] 5'~ | 6'!~ - 5' | 4'~ - 3' | 2'~ - 1'~ | #7 - -")
BROADEN = P("1'~ [#7~ 1'~] 3'~ | 2'~ [#1'~ 2'~] 4'~ | 3'~ [2'~ 3'~] 5'~ | 6'!~ - 5' | 4'~ - 3'~ | - 2'~ - | #7 - - | . . .")      # 第二次攀到顶以后，三个二分音符横跨两小节，拉宽了下来
WIDE = P("5,~ - - | 5~ - 6~ | 4~ - - | - 3~ 2", name="wide")               # 中段的宽句

# ── 钢琴：开场、收尾一个人说；中间只在单簧管的长音上“叮、叮”两下 ──
PNO = dict(player="钢琴")
pr = s.track("piano", sf("piano"), "counter", at="E4", gain=5, pan=0, **PNO)
LH = dict(pan=0, hand="左", **PNO)
pt = s.track("piano_t", sf("piano"), "chords", at="E4", gain=8, pan=0, hand="右", **PNO)
pl = s.track("piano_l", sf("piano"), "chords", at="D#2", gain=4, **LH); pc = s.track("piano_c", sf("piano"), "chords", at="F#3", hi="G4", voicing="close", gain=4, **LH)
OOM, PAH = "h0{let_ring 2} . .", ". x{stacc} x{stacc}"
pr.play("A", OPEN, dyn="mf | mf | mf | mf | mf<f | f | f>mf | mf")
pt.play("A:5-8", ". . 2' | 1' - 5 | 4 - 6 | 4 - -", dyn="p")   # 说到后半句，右手底下多一个声部
pl.play("A", OOM, dyn="mf"); pc.play("A", PAH, dyn="mp"); pc.play("A:5", ". (F#3 A3 B3){stacc} (F#3 A3 B3){stacc}", dyn="mp")
pt.play("A'", ". . . | . (1'' 3''){stacc} (1'' 3''){stacc} | . . . | . (#7' 2''){stacc} (#7' 2''){stacc} | . . . | . (1'' 3''){stacc} (1'' 3''){stacc} | . . . | . (1'' 3''){stacc} (1'' 3''){stacc}", dyn="mp"); pr.play("A'", None)
pr.play("A''", None); pt.play("A''", None); pl.play("A' A''", None); pc.play("A' A''", None)
pr.play("E", H | P("5~ [#4~ 5~] #7~ | 1'{stacc} . ."), dyn="mf | mf | mf | mf | mf>mp | f")
pl.play("E:1-5", OOM, dyn="mp"); pc.play("E:1-5", PAH, dyn="mp"); pl.play("E:6", "(h0 h5){stacc} . .", dyn="f")

# ── 弦乐 ──
vn = s.track("v1", sf("violin_section"), "lead", at="E4", players=12, gain=at("start=2 B.end=2 A''=0 A''.end=0 D=0 D.end=0 T=-1 end=-1"))
vn.play("B", LIFT | P("- - ."), dyn="mf | mf | mf<f | f | f | mf | mf>mp | mp")
vn.play("A''", SHUT, dyn="f | f | f | f | f | f | f | f>mf")
vn.play("D:5-8", "1~ [7,~ 1~] b7~ | b6~ - 5~ | 1'~ [7~ 1'~] b3'~ | 2'{trill} - -", dyn="mf | mf | f | f<ff")
FF, F = "f | f | f<ff | ff | ff | ff | ff | ff", "mf | mf | mf<f | f | f | f | f | f"       # 满堂的后八小节：先收一点，到最高音再全放开
vn.play("T", OPEN, dyn="ff | ff | ff | ff | f<ff | ff | ff>f | f"); vn.play("U", BROADEN, dyn=FF)
v2 = s.track("v2", sf("violin_section"), "counter", at="E3", players=10, gain=at("start=0 D.end=0 T=-3.5 end=-3.5"))
v2.play("D:3-4", "7~ [#6~ 7~] 6'~ | 5'~ - #4'", dyn="mf<f")
v2.play("T", OPEN, dyn="ff"); v2.play("U", BROADEN, dyn=FF)
va = s.track("va", sf("viola_section"), "chords", at="D3", hi="F4", players=6, voicing="close", gain=at("start=5 A''.end=5 D=2 D.end=-1 T=0 end=-1"))
va.play("B A''", ". x{stacc} x{stacc}", dyn="mf")
va.play("D", "x{stacc} x{stacc} x{stacc}", dyn="p | p | mp | mp | mf | mf | f | f"); va.play("D:8", "x{tremolo} - -", dyn="mf<f")
va.play("T", ". x{stacc} x{stacc}", dyn="f"); va.play("U", ". x{stacc} x{stacc} | " * 7 + ". . .", dyn=F); va.play("U:7-8", "x{tremolo} - - | . . .", dyn="ff")
solo = s.track("cello", sf("cello"), "counter", at="E3", gain=7)
CANTO = P("5,{glide .12} - - | 5~ - 6~ | 4~ - - | - 3~ 2")                      # 大提琴一个人唱时，八度那一下带一点滑
solo.play("C", CANTO | P("6,{glide .12} - - | 6~ - 7~ | 5~ 4~ 3~ | 2 - -") + CANTO | P("1~ 3~ 5~ | 1'~ - 6~ | b6~ - - | 5 - -"),
          dyn="mp | mp<mf | mf | mf>mp | mp | mp<mf | mf | mf>mp | mp | mp<mf | mf | mf>mp | mp<mf | mf | mf>mp | mp")
vc = s.track("vc", sf("cello_section"), "counter", at="E3", players=8, gain=at("start=0 A''.end=0 T=-5 end=-5"))
DOWN = P("1'~ - - | 7~ - - | 5~ - - | 3~ - - | 4~ - 6~ | #6~ - - | 5 - -")                  # 和攀高的旋律反着走
vc.play("B", DOWN | P("4 - ."), dyn="mf")
vc.play("A''", "5~ - - | 1'~ - 5~ | 4~ - - | 2~ - 4 | 4~ - 2~ | 3~ - - | 4~ - - | 3 - .", dyn="mf")
BROAD = WIDE | P("4~ - - | 3~ - 5~ | 6~ - 4~ | 5 - -")
vc.play("T", BROAD, dyn="f"); vc.play("U", DOWN | P(". . ."), dyn=FF)
cb = s.track("cb", sf("bass_section"), "bass", at="E1", players=5, gain=at("start=4 A'.end=4 B=3 B.end=3 A''=1 A''.end=1 C=4 C.end=4 D=0 T=-3 end=-3"))
cb.play("A' C", "h0{pizz} . .", dyn="mp"); cb.play("B", "h0{pizz} . .", dyn="mf"); cb.play("A''", "h0{pizz} . .", dyn="f")
cb.play("D", "h0 h0 h0", art="detache", dyn="p | p | mp | mp | mf | mf | f | f"); cb.play("D:7-8", "h0{tremolo} - - | h0{tremolo} - -", dyn="mf<f")
cb.play("T", "h0 - .", dyn="ff"); cb.play("U", "h0 - . | " * 7 + ". . .", dyn=FF); cb.play("U:7-8", "h0{tremolo} - - | . . .", dyn="ff"); cb.play("E:6", "h1{pizz} . .", dyn="mf")
pz = s.track("pizz", sf("pizzicato_strings"), "chords", at="G3", hi="G4", voicing="close", gain=5)
pz.play("A'", ". x x", dyn="mf"); pz.play("C", ". x x", dyn="mp"); pz.play("E:6", "x . .", dyn="mf")
pad = s.track("strings", sf("string_ensemble"), "pad", at="B3", hi="G5", voicing="close", gain=at("start=3 C.end=3 D=0 D.end=-3 end=-3"))
pad.play("C", "x - -", dyn="p"); pad.play("D", "x - -", dyn="p<f")

# ── 木管 ──
cl = s.track("cl", sf("clarinet"), "counter", at="E4", gain=at("start=5 A'.end=5 A''=4 C=5 D=5 D.end=4 T=0 end=-1"))
TRILL = P("5{stacc} [#4~ 5~] 3'~ | 2'{mordent_up}~ - 1'{stacc} | 5{stacc} [#4~ 5~] 2'~ | 1'{mordent_up}~ - #7{stacc} | 5{stacc} [#4~ 5~] 4'~ | 3'~ 2'~ 1'~ | 2'{mordent_up}~ - #7~ | 1' - .", name="hook")
cl.play("A'", TRILL, dyn="mf | mf | mf | mf | mf<f | f | f>mf | mf")     # 单簧管把它吹俏皮：头一个音跳，长音上打个波音
cl.play("A''", "[h1, h3,] [h5, h1] [h5, h3,]", dyn="mp")
cl.play("C:1-8", ". . . | . [#4~ 5~] 3'~ | 2' - . | . . . | . . . | . [#5~ 6~] 4'~ | - - 3'~ | 2' [2~ 3~] [4~ #4]", dyn="p | mp | p | p | p | mp | mp>p | p<mp")   # 先露一下头，第二遍长笛才整句唱出来
CHROM = "[5~ #5~ 6~ b7~] [7~ 1'~ #1'~ 2'~] [b3'~ 3'~ 4'~ #4'~]"
cl.play("D:1-2", "6,~ [#5,~ 6,~] 5~ | 4~ - 3", dyn="mf"); cl.play("D:8", CHROM, dyn="mf<ff")
fl = s.track("fl", sf("flute"), "counter", at="E5", gain=at("start=1 B.end=1 A''=-1 A''.end=-1 C=4 C.end=4 T=0 T.end=0 U=-1 end=-1"))
fl.play("B:8", "[#7,~ 1~] [2~ 3~] [4~ #4~]", dyn="mp<f"); fl.play("A''", SHUT, dyn="mf")
fl.play("C:9-16", (P(HOOK.replace("#7", "7")) | P("5~ [#4~ 5~] 3'~ | 4'~ - - | - - - | 3' - .")).oct(-1), dyn="mp | mp | mp | mp | mp<mf | mf | mf>mp | mp>p")
ob = s.track("ob", sf("oboe"), "counter", at="E4", gain=at("start=6 A'.end=6 D=3 T=-3 end=-3"))
ob.play("A':5-8", ". . 2'~ | 1'~ - 5~ | #7~ - 5~ | 3 - .", dyn="mp")   # 后半句双簧管在三度、六度上陪着
ob.play("D:3-4", "7,~ [#6,~ 7,~] 6~ | 5~ - #4", dyn="mf"); ob.play("T", OPEN, dyn="f"); ob.play("U", BROADEN, dyn=F)
bn = s.track("bn", sf("bassoon"), "bass", at="E2", gain=1)
bn.play("A'", "h0{stacc} . .", dyn="mp"); bn.play("B A''", "h0{stacc} . .", dyn="mf")
pic = s.track("picc", sf("piccolo"), "counter", at="E5", gain=-5)
pic.play("T", OPEN, dyn="f"); pic.play("U", BROADEN, dyn=F)
RUN = P("5{stacc} . . | . [1~ 2~] [3~ 4~] | 5{stacc} . . | . [5,~ #6,~] [#7,~ 1~] | 2{stacc} . . | . [1~ 2~] [3~ 4~] | 6{stacc} . . | . [5,~ #6,~] [#7,~ 1]")
fl.play("D:8", P(CHROM).oct(-1), dyn="f<ff"); fl.play("T", RUN, dyn="f"); fl.play("U", BROADEN.oct(-1), dyn=F)      # 旋律停在长音上，木管往上冲一把
cl.play("T", RUN, dyn="f"); cl.play("U", BROADEN, dyn=F)

# ── 铜管 ──
hs = s.track("corni", sf("french_horn"), "chords", at="G3", hi="G4", voicing="close", players=4, gain=at("start=4 A''.end=4 D=-3 end=-3"))
hs.play("B A''", ". x{stacc} x{stacc}", dyn="mf"); hs.play("D", "x - -", dyn="p<f"); hs.play("D:8", "x - -", dyn="mf<f")
co = s.track("corno", sf("french_horn"), "counter", at="E3", players=2, gain=at("start=2 C.end=2 T=-3 end=-3"))
co.play("C:9-12", WIDE, dyn="mp"); co.play("T", P("5, - - | 5{rip 90}~ - 6~ | 4~ - - | - 3~ 2") | P("4~ - - | 3~ - 5~ | 6~ - 4~ | 5 - -"), dyn="ff | ff | f | f | f | f | f | f<ff"); co.play("U", DOWN | P(". . ."), dyn=F)
tp = s.track("tpt", sf("trumpet"), "counter", at="E3", players=2, gain=-4)
tp.play("T", OPEN, dyn="f"); tp.play("U", BROADEN, dyn=F)
tb = s.track("tbn", sf("trombone"), "chords", at="D3", hi="D4", voicing="close", players=4, gain=-2)
tb.play("D:7-8", "x - - | x - -", dyn="mp<f"); tb.play("T", ". x{stacc} x{stacc}", dyn="f"); tb.play("U", ". x{stacc} x{stacc} | " * 7 + ". . .", dyn=F); tb.play("U:7-8", "x - - | . . .", dyn="ff")
tu = s.track("tuba", sf("tuba"), "bass", at="D#1", gain=-3)
tu.play("T", "h0 . .", dyn="f"); tu.play("U", "h0 . . | " * 7 + ". . .", dyn=F); tu.play("U:7-8", "h0 - - | . . .", dyn="ff")

# ── 竖琴、打击 ──
hp = s.track("harp", sf("harp"), "arp", at="E3", hi="G5", gain=6)
hp.play("B:1", "1''{hua -24 700} . .", dyn="ff"); hp.play("T:1", "5'{hua -24 600} . .", dyn="f")
hp.play("C", "[h1 h5] [h8 h3'] [h5' h3']", dyn="mp")
tm = s.track("timp", sf("timpani"), "perc", at="D2", gain=-3)
tm.play("D:7-8", "D3{roll} - - | D3{roll} - -", dyn="p<ff")
tm.play("T", "G2 . . | G2 . . | D3 . . | D3 . . | D3 . . | G2 . . | C3 . . | D3 D3 D3", dyn="f")
tm.play("U", ". . . | . . . | Bb2 . . | Eb3 . . | C3 . . | . . . | D3{roll} - - | . . .", dyn="ff"); tm.play("E:6", "E2 . .", dyn="mf")
tr = s.track("tri", kit("room"), "perc", gain=2)
tr.play("A'", {"triangle": "x . . | . . ."}, dyn="p"); tr.play("B A''", {"triangle": "x . ."}, dyn="mp"); tr.play("T", {"triangle": "x x x"}, dyn="mf"); tr.play("E:6", {"triangle": "x . ."}, dyn="mp")
sn = s.track("snare", kit("room"), "perc")
sn.play("A''", {"snare": ". x x"}, dyn="mp"); sn.play("D:5-8", {"snare": ". x x | x x x | [x x] [x x] [x x] | x{roll} - -"}, dyn="p | mp | mf | mf<f"); sn.play("T", {"snare": ". x x"}, dyn="mf"); sn.play("U", {"snare": ". x x | " * 7 + ". . ."}, dyn=F); sn.play("U:7-8", {"snare": "x{roll} - - | . . ."}, dyn="f")
bd = s.track("cassa", kit("room"), "perc", gain=-4)
bd.play("T", {"grancassa": "x . ."}, dyn="f"); bd.play("U", {"grancassa": "x . . | " * 7 + ". . ."}, dyn="mf | mf | mf | ff | f | f | f | f"); bd.play("U:7-8", {"grancassa": "x . . | . . ."}, dyn="ff")
cy = s.track("piatti", kit("room"), "perc", gain=at("start=-5 D=-7 D.end=-7 T=-4 end=-5"))
cy.play("A':8", {"suscymbal": "x - -"}, dyn="mp"); cy.play("D:7-8", {"suscymbal": "x - - | - - -"}, dyn="f")
cy.play("T:5", {"crash": "o . ."}, dyn="f"); cy.play("T:1", {"crash": "X . ."}, dyn="ff"); cy.play("U:1", {"crash": "o . ."}, dyn="f"); cy.play("U:4", {"crash": "X . ."}, dyn="ff")

# ── 母线：一点磁带的厚度 ──
s.master(fx=[E.sat(type="tape", drive=8)])
