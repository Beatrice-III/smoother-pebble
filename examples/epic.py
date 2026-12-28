"""史诗：管弦乐，D 小调升到 F 小调，4/4

低弦踩着三三二往前走，圆号报出一句话；一路加人，忽然只剩一把大提琴，然后所有人一起说它。
曲式：I 音型｜A 圆号｜B 弦乐高八度｜C 大提琴独唱｜D 攒｜E 升小三度全体｜Z 收
主旋律：上五度、上四度、退一步、再跳四度，落在长音上；第五小节整句抬高三度，第六小节是最高音，压在 VI 级的大七度上再叹下来。
节奏只有一个：旋律、大鼓、铜管短打都落在 3+3+2 上；低弦的十六分把它再切成 3+3+3+3+2+2。
谁干什么：A5 小提琴高处按住一个 A 越来越响，长号垫和弦｜B 圆号改唱对句，填旋律停下来的地方；B5 合唱、铜管短打
C 旋律不动，和声换成 VI–iv–III/3–V｜D 圆号、小号隔两拍追着唱，降 B 大三变小三，滑进 F 小调，空一拍
E 圆号、小号、小提琴三路唱，长号接过对句｜Z 旋律头齐奏，降 A–G–还原 A：最后一下是大三和弦
"""
from yue import *

s = Song("史诗", idiom="film", key="D minor", tempo=106, meter="4/4", form="I:2 A:8 B:8 C:4 D:4 E:8 Z:3",
         human=.45, level="mf", seed=9, brief="epic.brief.json")
s.key("D:3-4 E Z", "F minor")
s.tempo("C:1-2", 84); s.tempo("C:3-4", "84>74"); s.tempo("D", "94>108"); s.tempo("E", 104); s.tempo("E:8", "104>96"); s.tempo("Z", 98)
for w, d in (("I", "f"), ("A", "mf"), ("B", "f"), ("C", "mp"), ("D", "mp<ff"), ("E", "ff"), ("Z", "ff")): s.level(w, d)

s.chords("I", "i | VI/3"); s.chords("A B", "i | VI | III/3 | VII | III | VImaj7 | iv | V")
s.chords("C", "VImaj7 | iv7 | III/3 | V"); s.chords("D", "i | VI | iv | V7")
s.chords("E", "i | VI | III/3 | VII | III | VImaj7 | iv | V"); s.chords("Z", "i | VI@3 VII@5 | I")

HOOK = "1 [- 5] - [1' 7] | 3' - - [2' 1']"
s.claim("hook", "*", HOOK, 8, 10, .35)
s.claim("gap", "D:4", 4)
s.claim("shape", "*", "free top=E:6 end=1", line="corni")

s.bus("room", E.reverb(type="hall", decay=2.2, predelay=26, damp=.45, lowcut=240, highcut=7500, mix=1), E.gain(db=at("start=-3 A.end=-3 B=-2 B.end=-2 C=1 C.end=1 D=-2 end=-1")))      # 录音棚大厅：低频不进混响

# ── 主旋律 ──
HEAD = P("1{tenuto} [- 5{tenuto}] - [1' 7] | 3'{breath} - - [2'~ 1'~]", name="hook")
ANS = P("7{tenuto} [- 5{tenuto}] - [7~ 1'~] | 2' - - .")
LIFT = P("3{tenuto} [- 7{tenuto}] - [3' 2'] | 5'!{breath} - - [4'~ 3'~]")
FALL = P("4' [3'~ 2'~] 3' 1' | 2' - - -")
THEME = HEAD | ANS | LIFT | FALL
ARC = "f | f<ff | f | f<ff | ff | fff>ff | f | f<ff"             # 第六小节是全曲最响的一下，之后先松一口气
CNT = P("5 - - 4 | 3 [1 3] 6 5 | 5 - 4 3 | 2 [7, 2] 4 5 | 3 - 4 5 | 1 [3 5] 1' - | 1' - 7 1' | 1'~ - #7 -")   # 对句：旋律停住它才走

hn = s.track("corni", sf("french_horn"), "lead", at="D3", players=4, gain=at("start=-1 A.end=-1 B=-5 B.end=-5 D=-3 D.end=-3 E=-.5 end=-.5"))
hn.play("A", THEME, dyn="mf | mf<f | mf | mf<f | f | f>mf | mf<f | f>mp")
hn.play("B", CNT, dyn="mf"); hn.play("B:8", "1' [- #7] . .", dyn="mf"); hn.play("E", HEAD | ANS | P("3{tenuto} [- 7{tenuto}] - [3' 2'] | 5'!{rip} - - [4'~ 3'~]") | FALL, dyn=ARC)
hn.play("D:1-2", HEAD, dyn="mp | mp<mf"); hn.play("D:3-4", "4 [- 1'] - [1' 7] | 2' - - .", dyn="mf<f | f<ff")
hn.play("Z", "1! [- 5!] - [1' 7] | 3'! [- 2'!] - . | 1'! - - .", dyn="ff")

tp = s.track("tpt", sf("trumpet"), "counter", at="D4", players=2, gain=at("start=0 D.end=0 E=1.5 end=1.5"))
tp.play("D", ". . 1 [- 5] | - [1' 7] 3' - | . . 4 [- 1'] | #7 - - .", dyn="mp | mp<mf | mf<f | f<ff")
tp.play("E", THEME, dyn=ARC); tp.play("Z", "1! [- 5!] - [1' 7] | 3'! [- 2'!] - . | #3'! - - .", dyn="ff")

v1 = s.track("v1", sf("violin_section"), "counter", at="D4", players=14, gain=at("start=3 D.end=3 E=5 E:4.4=5 E:5=0 E.end=-1 Z=3 end=3"))
v1.play("A:5-8", "5'{tremolo} - - - | - - - - | - - - - | - - - -", dyn="p<mf")                       # 高处一个 A 按住不放，四小节里从无到有
CUT = "2'! - . ."                                             # B 末尾全体断在第三拍，大提琴从余音里出来
v1.play("B", THEME, dyn="f | f | f | f | f<ff | ff>f | f | f"); v1.play("B:8", CUT, dyn="ff")
v1.play("E:1-4", HEAD | ANS, dyn="f | f<ff | f | f<ff"); v1.play("E:5-8", (LIFT | FALL).oct(1), dyn="ff | fff>ff | f | f<ff"); v1.play("Z", "1! [- 5!] - [1' 7] | 3'! [- 2'!] - . | #3'! - - .", dyn="ff")

solo = s.track("cello", sf("cello"), "counter", at="D3", gain=5)
solo.play("B:8", ". . . 5,{swell}", dyn="mf")
solo.play("C", "1 [- 5{glide .15}] - [1'~ 7~] | 3'{glide .12; swell 5 .4} - - [2'~ 1'~] | 7 [- 5] - [7~ 1'~] | 2'{swell 5 .4} - #7 .", dyn="mf | mf<f | f>mf | mf>mp")

# ── 低弦固定音型：3+3+3+3+2+2 ──
def riff(p, a, b, c, d, e, f): return f"[{a}! {p} {p} {b}!] [{p} {p} {c}! {p}] [{p} {d}! {p} {p}] [{e}! {p} {f}! {p}]"
Ri, RVI = riff("1", "1'", "7", "5", "7", "1'", "3'"), riff("1", "1'", "6", "3", "6", "1'", "3'")
RIII, RVII = riff("7,", "7", "5", "3", "5", "7", "1'"), riff("7,", "7", "4", "2", "4", "7", "2'")
R3, R6 = riff("3", "3'", "7", "5", "7", "3'", "2'"), riff("3", "3'", "1'", "6", "1'", "3'", "5'")
R4, R5 = riff("4", "4'", "1'", "6", "1'", "4'", "3'"), riff("5", "5'", "2'", "#7", "2'", "5'", "2'")
RIFF = " | ".join([Ri, RVI, RIII, RVII, R3, R6, R4, R5])
vc = s.track("vc", sf("cello_section"), "arp", at="D2", players=8, art="spiccato", pan=.12, gain=at("start=7 A.end=8 B=6 B.end=6 D=5 D.end=5 E=4.5 E:4.4=4.5 E:5=6 end=6"))
vc.play("I", f"{Ri} | {RVI}", dyn="f"); vc.play("A", RIFF, dyn="mf"); STOP = f"[5'! 5 5 2'!] [5 5 #7! 5] 5! ."
vc.play("B", RIFF, dyn="f"); vc.play("B:8", STOP, dyn="ff"); vc.play("E", RIFF, dyn=ARC)
vc.play("D", f"{Ri} | {RVI} | {R4} | {R5}", dyn="mp<ff"); vc.play("D:4", R5.rsplit("[", 1)[0] + ".", dyn="ff")
va = s.track("va", sf("viola_section"), "arp", at="D3", players=8, art="spiccato", pan=.3, gain=at("start=6 I.end=6 A=3 A.end=3 B=5 D.end=5 E=5 end=5"))
va.play("I", f"{Ri} | {RVI}", dyn="f"); va.play("A", RIFF, dyn="mp"); va.play("B", RIFF, dyn="mf"); va.play("B:8", STOP, dyn="f"); va.play("E", RIFF, dyn=ARC)
va.play("D", f"{Ri} | {RVI} | {R4} | " + R5.rsplit("[", 1)[0] + ".", dyn="mp<ff")
cb = s.track("cb", sf("bass_section"), "bass", at="G1", players=5, gain=at("start=1 A.end=1 B=0 B.end=0 C=1 C.end=1 D=0 end=0"))
HIT = "[h0! .] [. h0!] . [h0! .]"
cb.play("I A", HIT, dyn="f"); cb.play("B E", "[h0! h0] [h0 h0!] [h0 h0] [h0! h0]", dyn="f"); cb.play("B:8", "[h0! h0] [h0 h0!] h0! .", dyn="ff"); cb.play("C", "h0 - - -", dyn="p")
cb.play("D", "h0 h0 h0 h0 | h0 h0 h0 h0 | h0*2 h0*2 h0*2 h0*2 | h0*2 h0*2 h0*2 .", dyn="mp<ff"); cb.play("Z", "h0! [- h0!] - [h0 h0] | h0! [- h0!] - . | h0! - - .", dyn="ff")
v2 = s.track("v2", sf("violin_section"), "counter", at="D4", players=12, gain=at("start=3 I.end=3 A=2 A:5=6 A.end=6 B=2 D.end=2 E=3 E:5=5 end=5"))
v2.play("A:5-8", " | ".join([R3, R6, R4, R5]), art="spiccato", dyn="p"); v2.play("B", THEME, dyn="f"); v2.play("B:8", CUT, dyn="ff"); v2.play("I", f"{Ri} | {RVI}", art="spiccato", dyn="f")
v2.play("E", THEME, dyn=ARC)
v2.play("E:2", "3' - [1 2 3 4] [5 6 7 1']", dyn="f<ff"); v2.play("E:4", "2' - [7, 1 2 3] [4 5 6 7]", dyn="f<ff")      # 旋律停住，第二小提琴往上冲一把
v2.play("Z", "1! [- 5!] - [1' 7] | 3'! [- 2'!] - . | #3'! - - .", dyn="ff")

# ── 铜管 ──
tb = s.track("tbn", sf("trombone"), "chords", at="D3", hi="D4", voicing="close", players=4, gain=at("start=2 A=1 A.end=1 B=3 B.end=3 Z=0 end=0"))
tb.play("I", "x{fp} - - -", dyn="f"); tb.play("A:5-8", "x - - -", dyn="p<mf"); tb.play("B:5-8", "[x! .] [. x!] . [x! .]", art="marcato", dyn="f"); tb.play("B:8", "[x! .] [. x!] x! .", art="marcato", dyn="ff")
tb.play("Z", "x! [- x!] - [x x] | x! [- x!] - . | x! - - .", dyn="ff")
tc = s.track("tbn2", sf("trombone"), "counter", at="D3", players=3, gain=-2); tc.play("E", CNT, dyn=ARC)
tu = s.track("tuba", sf("tuba"), "bass", at="G1", gain=at("start=1 A=-3 B=0 B.end=0 D=-3 E=-5 E.end=-5 Z=-2"))
tu.play("I", "h0{fp} - - -", dyn="f"); tu.play("B:5-8", "[h0! .] [. h0!] . [h0! .]", dyn="f"); tu.play("B:8", "[h0! .] [. h0!] h0! .", dyn="ff"); tu.play("E", "h0! [- h0!] - h0!", dyn=ARC)
tu.play("D:3-4", "h0 - - - | h0 - - .", dyn="mf<ff"); tu.play("Z", "h0! [- h0!] - [h0 h0] | h0! [- h0!] - . | h0! - - .", dyn="ff")

# ── 合唱、铺底、竖琴 ──
ch = s.track("choir", sf("choir_aahs"), "pad", at="A3", hi="F5", voicing="close", gain=at("start=4 B.end=4 E=1 end=1"))
ch.play("B:5-8", "x - - -", dyn="mf<f"); ch.play("B:8", "x - . .", dyn="f"); ch.play("E", "x - - -", dyn=ARC); ch.play("Z", ". . . . | x [- x] - . | x - - .", dyn="ff")
pad = s.track("strings", sf("string_ensemble"), "pad", at="A3", hi="F5", voicing="close", gain=at("start=0 B.end=0 C=6 C.end=6 D=0 end=0"))
pad.play("A:5-8", "x - - -", dyn="p<mf"); pad.play("C", "x - - -", dyn="p"); pad.play("D", "x{tremolo} - - - | x{tremolo} - - - | x{tremolo} - - - | x{tremolo} - - .", dyn="mp<ff")
hp = s.track("harp", sf("harp"), "arp", at="D3", hi="D5", gain=5); hp.play("C", "[h1 h5] [h8 h3'] h5' -", dyn="p")

# ── 打击 ──
tm = s.track("timp", sf("timpani"), "perc", at="D2", gain=5)
tm.play("I", "D2 . . . | D2 . . D2", dyn="f"); tm.play("A:5-8", "F2 . . . | . . . . | G2 . . . | A2 . . [A2 A2]", dyn="mf"); tm.play("B", "D2 . . . | . . . . | A2 . . . | . . . . | F2 [. F2] . [F2 F2] | . . . . | G2 [. G2] . [G2 G2] | A2 [. A2] A2 .", dyn="f")
tm.play("D:3-4", "F2{roll} - - - | C3{roll} - - .", dyn="mp<ff"); tm.play("E", "F2 [. F2] . [F2 F2] | . . . . | C3 [. C3] . . | . . . . | Ab2 . . . | . . . . | Bb2 . . . | C3{roll} - - -", dyn="ff | ff | f | f | ff | ff | f | f<ff")
tm.play("Z", "F2 [. F2] . [F2 F2] | . . . [C3 C3] | F2{roll} - - .", dyn="ff")
tk = s.track("taiko", kit("power"), "drums", gain=at("start=4 I.end=4 A=6 A.end=6 B=6 B.end=6 D=5 D.end=5 E=7.5 E:4.4=7.5 E:5=9 E:7=7.5 E.end=7 Z=6.5 end=7"))
tk.play("I", {"odaiko": "X...............|X.....X.....X...", "taiko": "XooxooXooxooXoxo"}, dyn="f")
tk.play("A", {"odaiko": "X.....x.....x...", "taiko": "xooxooxooxooxoxo"}, dyn="mf")
tk.play("A:4", {"taiko": "xooxooxooxoXxXxX"}, dyn="mf"); tk.play("A:8", {"taiko": "XooxXooxXxXxXXXX"}, dyn="mf<f")      # 过门
tk.play("B", {"odaiko": "X.....X.....X...", "taiko": "XooxooXooxooXoXo"}, dyn="f"); tk.play("B:4", {"taiko": "XooxooXooxXxXXXX"}, dyn="f"); tk.play("B:8", {"odaiko": "X.....X.X.......", "taiko": "XxxXxxXxX......."}, dyn="ff"); tk.play("E:1-4", {"odaiko": "X.....X.....X...", "taiko": "X..x..X..x..X.x."}, dyn="ff | f | f | f"); tk.play("E:4", {"taiko": "X..x..X..xXxXXXX"}, dyn="f<ff"); tk.play("E:5-8", {"odaiko": "X.....X.....X...", "taiko": "XooxooXooxooXoxo"}, dyn="f | ff | f | f"); tk.play("E:8", {"taiko": "XooXooXoXxXxXXXX"}, dyn="f<ff")
tk.play("D", {"taiko": "x.......x.......|x...x...x...x...|x.x.x.x.x.x.x.x.|xxxxxxxxXXXX....", "odaiko": "................|x...............|X.......X.......|X...X...X......."}, dyn="mp<ff")
tk.play("Z", {"odaiko": "X.....X.....X...|X.....X.........|X...............", "taiko": "X..x..X..x..X.X.|X.....X.....XXXX|X..............."}, dyn="ff")
bd = s.track("cassa", kit("power"), "perc", pan=0, gain=at("start=5 I.end=5 A=6.5 A.end=6.5 B=5 D.end=5 E=6 E:4.4=6 E:5=7 E:7=5.5 E.end=5 Z=5 end=6"))
bd.play("I", {"grancassa": "X...............|X...........X...", "floor": "X..x..x..x..x.x."}, dyn="f"); bd.play("A", {"grancassa": "X...............|x...........x...", "floor": "x.....x.....x...|x..x..x..x..x.x."}, dyn="mf")
bd.play("B", {"grancassa": "X.....x.........", "floor": "x..x..x..x..x.x."}, dyn="f"); bd.play("B:8", {"grancassa": "X.....X.X.......", "floor": "X..x..X.X......."}, dyn="ff"); bd.play("C:1", {"grancassa": "x..............."}, dyn="mp")
bd.play("E", {"grancassa": "X.....X.....X...", "floor": "X..x..X..x..X.X."}, dyn="ff | f | f | f<ff | f | ff | f | f"); bd.play("E:8", {"floor": "X..x..X..x..XXXX"}, dyn="f<ff"); bd.play("Z", {"grancassa": "X.....X.........|X.....X.........|X...............", "floor": "X..x..X..x..X.X.|X.....X.....XXXX|X..............."}, dyn="ff")
sn = s.track("snare", kit("power"), "perc", gain=5)
sn.play("D:3-4", {"snare": "x{roll} - - - | x{roll} - - ."}, dyn="mp<ff")
cy = s.track("piatti", kit("power"), "perc", gain=at("start=0 E:4.4=0 E:5=-4 E.end=-4 Z=0 end=0"))
cy.play("I:1", {"tamtam": "x - - -"}, dyn="f"); cy.play("A:8", {"suscymbal": "x - - -"}, dyn="mf"); cy.play("B:1", {"crash": "x . . ."}, dyn="f")
cy.play("D:3-4", {"suscymbal": "x - - - | - - - ."}, dyn="ff"); cy.play("E:1", {"crash": "X . . ."}, dyn="ff"); cy.play("E:5", {"suscymbal": "x - - -"}, dyn="f"); cy.play("E:6", {"crash": "X . . ."}, dyn="ff"); cy.play("Z:3", {"crash": "X . . ."}, dyn="ff")
