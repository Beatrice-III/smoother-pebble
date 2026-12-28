"""七拍追逐：游戏战斗，无缝循环，六十秒一圈

一句话：被一个跑得比自己快的东西咬住，躲了一下，然后转身用它的速度打回去；刚喘口气它又来了。

八分音符分组 2+2+3，全曲不换组；四分 = 168，48 小节正好 60 秒。E 小调。
追兵的颜色是 bII（F 和弦，半音贴身），主角的颜色是多利亚的 IV（A 大三和弦）。
两个角色：主角 = 锯齿主音，走“长 短短 长”；追兵 = 303，十六分三个一组，和 2+2+3 错着跑，永远比主角快一倍。
小编制：贝斯、闷音吉他、鼓、一组弦乐、低谷里的大提琴和马林巴。

动机候选（1 = E）：
  a  1 - 5 4 5 - -     长 短短 长，一上来跳五度。选它：节奏正好把 2+2+3 唱出来，跳五度像拔刀
  b  3' - 2' 1' 5 - -  下行，像逃，不像能打（留给反击段第 3 小节）
  c  5 - 5 - 1' 7 5    太像进行曲
  d  1 5 - 4 5 - .     切分好听，但听不出七拍在哪
  e  5 - 1' 2' 3' - -  昂扬，留给反击段当主句（和 a 同节奏，换了走向）
"""
from yue import *

#  起 R:4   只有连复段，追兵在远处露头                能量 5
#  追 A:8   主题第一遍，追兵只在主题的空当里窜         6
#  近 A':8  主题第二遍加弦乐对位，追兵一直贴着；末小节全体刹住  7
#  躲 B:8   几乎空的：大提琴、马林巴、心跳；后半追兵摸过来  2 → 5
#  反 C:12  反击：4 句唱 + 4 句齐唱上最高点 + 4 句主角抢过十六分  9
#  缠 D:8   一人一小节对打，越打越短，越来越薄，停在属和弦上接回开头  7 → 5
s = Song("七拍追逐", idiom="pop", key="E minor", tempo=168, meter="2+2+3/8",
         form="R:4 A:8 A':8 B:8 C:12 D:8", feel="push", human=.45, seed=7, loop=True, brief="seven.brief.json")
s.claim("shape", "*", "loop A=A B=B CLIMAX=C top=C:12 end=loop")
s.claim("plan", "A", "a4:HC a'4:none")
s.claim("plan", "C", "a4 a'4 b4:HC")
s.claim("cadence", "B:7-8 D:7-8", "HC")             # 低谷末与循环末都悬在属和弦上

# ── 和声：低音连起来 E D C B | E G A F-E ──
s.chords("R", "i | i | i | bII@4 V@3")
s.chords("A", "i | i/7 | bVImaj7 | V | i | i/3 | IV | bII@4 i@3")
s.chords("A':7-8", "IV | bVImaj7")                       # 不给落地，骗一下
s.chords("B", "i | - | bIImaj7/7 | - | iv7 | - | Vsus4 | V")
s.chords("C", "bVI | bVII | i | bIII | bVI | bVII | V/3 | i | iv | bVI | bII | V")
s.chords("D", "i | bII | i | bII | iv | bVI | bII | V")

s.level("R", "mf"); s.level("A", "mf"); s.level("A'", "mf<f")
s.level("B", "pp<mf"); s.level("C", "f<ff"); s.level("D", "f>mf")

# ── 主角 ──
q = P("1! - 5 4 5 - . | 1! - 5 4 7{swell} - [6 5] | 6 - 5 4 5 - . | 3 - 4 2 . . .")
a = P("1! - 5 4 5 - . | 1! - 5 7 1'{scoop} - - | 2' - 1' 7 #6 - 5 | 4! - 3 b2 1 . .")
lead = s.track("lead", synth("lead_saw"), "lead", at="E4",
               fx=[E.eq(lowcut=180), E.delay(time="1/8d", feedback=.22, mix=.12, duck=8)])
lead.play("A", q + a, dyn="mp<mf | mf | mf | mf>mp | mf | mf<f | f | f>mf")
lead.play("A':7-8", "2' - 1' 7 1'{scoop} - 2' | 3'!{fall} - - - . . .")

c1 = P("5 - 1' 2' 3'{vib} - - | 3' - 2' 1' 2'{vib} - . | 3' - 2' 1' 5 - - | 7 - 1' 2' 7 . .")
c2 = P("5 - 1' 2' 3'{vib} - - | 3' - 4' 3' 2' - . | 2'! - 3' 4' 5'{swell} - - | 5'! - 4' 3' 1' - .")
c3 = P("[1'! 7] [1' 5] [4! 5] [3 4] [5! 4] [3 1] [3 4]"
       "| [5! 3] [5 6] [1'! 7] [1' 2'] [3'! 2'] [1' 7] [5 7]"
       "| [1'! b2'] [1' 6] [4! 6] [1' b2'] [4'! b2'] [1' 6] [4 3]"
       "| [5! 2'] [#7 5] [2! 5] [#7 2'] 5'!{fall} . .")
lead.play("C", c1 + c2 + c3)
lead.play("D", ". | 4! - 3 b2 1 . . | . | 1'! - b2' 1' 6 . . | . . . . 5! 4 3 | . . . . 3'! 2' 1' | 4'! - 3' b2' 1'{dim} - - | .")

# ── 追兵：E F B 三个一组，十六分，和 2+2+3 错开 ──
run  = P("[1! b2] [5 1!] [b2 5] [1! b2] [5 1!] [b2 5] [4 b2]")
runV = P("[5,! 6,] [2 5,!] [6, 2] [5,! 6,] [2 5!] [4 2] [#7, 2]")
chase = s.track("chase", synth("acid"), "arp", at="E3", pan=.35,
                fx=[E.filter(type="lp", res=.15, cutoff=at("R=500 R.end=1200 A=1400 A.end=1800 A'=1300 A'.end=3500 B=400 B:5=600 B.end=5000 C=2500 D=5500 D.end=1500"))],
                gain=at("R=-7 A=-4 A'=-6 A'.end=-3 B=-10 B:7=-3 B.end=-1 C=-3 D=0 D:5=-1 D.end=-6"))
chase.play("R:3-4", run + run)
chase.play("A", ". | . | . | . . . . [5,! 6,] [2 5,!] [2 5] | . | . | . | . . . . . [1! b2] [5 6]")
chase.play("A'", run + "[1! 5] [7, 1!] [5 7,] [1! 5] [7, 1!] [5 7,] [5 4]"
           + "[1! 3] [6 1!] [3 6] [1! 3] [6 1!] [3 6] [5 3]" + runV
           + run + "[3! 5] [7, 3!] [5 7,] [3! 5] [7, 3!] [5 7,] [5 4]"
           + "[4! #6,] [1 4!] [#6, 1] [4! #6,] [1 4!] [#6, 1] [5 4]" + "[1! 3] [6 1!] [3 6] [1! 3] 6! . .")
chase.play("B:4", ". . . . [1 b2] [5 1] [b2 5]")
chase.play("B:5-8", "[1! 3] [4 1!] [3 4] . . . . | [1! 3] [4 1!] [3 4] [1! 3] [4 1!] [3 4] [5 3]"
           "| [5,! 1] [2 5,!] [1 2] [5,! 1] [2 5!] [2 1] [2 4] | [5,! #7,] [2 5,!] [#7, 2] [5! 4] 5! . .")
chase.play("C:4", ". . . . . [7, 3] [5 6]"); chase.play("C:8", ". . . . . [1 b2] [5 6]")
chase.play("D", run)
chase.play("D:2", "."); chase.play("D:4", ".")
chase.play("D:5-6", "[1! 3] [4 1!] [3 4] [5! 4] . . . | [1! 3] [6 1!] [3 6] [5! 3] . . .")
chase.play("D:7", "."); chase.play("D:8", ".")

# ── 低音 ──
riff = P("1! 1 . 1 3! - b2")                             # E E . E G F：全曲的脚步，末尾半音咬回 E
bass = s.track("bass", sf("pick_bass"), "bass", at="E1",
               fx=[E.sat(type="tube", drive=5, mix=.5), E.comp(ratio=3.5, attack=15)])
bass.play("R", riff * 3 + "b2! b2 . b2 5! - b2")
bass.play("A", "h0! h0 . h0 h0! . h5 | h0! h0 . h0 h0 - >#h0")
bass.play("A:8", "h0! h0 . h0 h0! . 5")
bass.play("A':8", "h0! h0 h0 h0 h0!{stacc} . .")
bass.play("B:1-4", "h0 - - - - - - | - - - - - . .")
bass.play("B:5-8", "h0 - - - h0 - - | h0 - - - h0 - h0 | h0 . h0 . h0 . h0 | h0 h0 h0 h0 h0!{stacc} . .")
bass.play("C", "h0! h0 h5 h0 h0! h0 h5 | h0! h0 h5 h0 h0! h5 >#h0")
bass.play("C:12", "h0! h0 h0 h0 h0!{stacc} . .")
bass.play("D", "h0! - . h0 h0! - .")
bass.play("D:7-8", "h0! h0 . h0 h0! - . | 5! . 5 . 5 4 b2")

# ── 闷音吉他：低八度咬住连复段；反击段换成放开的强力和弦 ──
gtr = s.track("gtr", sf("palm_mute"), "chords", at="D2", hi="E4", voicing="power", pan=-.3, players=2,
              fx=[E.sat(type="tube", drive=9, mix=.6), E.eq(lowcut=110)])
gtr.play("R", riff * 3 + "b2! b2 . b2 5! - b2")
gtr.play("A:5-7", "(v1 v2)! . (v1 v2) . (v1 v2)! . [(v1 v2) (v1 v2)]")      # 前四小节先不进，主题只有低音和鼓托着；只弹下面两个音，把 E4 以上让给主角
gtr.play("A:8", "(v1 v2)! . (v1 v2) . (v1 v2)! . .")
gtr.play("A'", "(v1 v2)! (v1 v2) . (v1 v2) (v1 v2)! . [(v1 v2) (v1 v2)]")
gtr.play("A':2", "(7 4') (7 4') . (7 4') (7 4')! . [(7 4') (7 4')]")
gtr.play("A':8", "(v1 v2)! (v1 v2) (v1 v2) (v1 v2) (v1 v2)! . .")
gtr.play("D:7", "(v1 v2)! . (v1 v2) . (v1 v2)! . .")
opn = s.track("opn", sf("overdrive_guitar"), "chords", at="D2", hi="E4", voicing="power", pan=-.3, players=2, gain=-1,
              fx=[E.eq(lowcut=120, f2=350, g2=-3)])
opn.play("C:1-8", "X - - x X - . | X - - x X - x")
opn.play("C:6-7", "(7 4' 7')! - - (7 4' 7') (7 4' 7')! - x | (5 2' 5')! - - (5 2' 5') (5 2' 5')! - .")   # 转位和弦的强力排列会掉出音域，手写
opn.play("C:9-12", "X - - - X - - | X - - - X - - | X - - - X - - | X . x . X . .")

# ── 弦乐：主角停下来它才走；C 后半低八度齐唱，抢十六分时托高音 ──
strg = s.track("strings", sf("strings"), "counter", at="E3", pan=.12)
strg.play("A'", ". . . . 3 4 5 | 7 - - - 5 - - | . . . . 3 2 1 | #7{swell} - - - - - . "
          "| 1' - - - 3' 2' 1' | 5 - - - 3 4 5 | #6 - - - 1' - - | 1'! - - - . . .", art="detache")
strg.play("C:1-4", "5' - - - 3' 2' 1' | 7 - - - 2' 1' 7 | 5 - - - 1' 2' 3' | 5 - 7 - 3' 2' 7", art="detache")
strg.play("C:5-8", c2)
strg.play("C:9-12", "1''{cresc} - - - - - - | 3''{cresc} - - - - - - | 4''{cresc} - - - - - - | 5''! - - - . . .")

# ── 低谷：大提琴把主题放慢一倍；马林巴当秒针 ──
vc = s.track("cello", sf("cello"), "lead", at="E3", gain=-1, send={"room": -10})
vc.play("B", "1{swell} - - - 5 - - | 4 - - - 5{vib} - . | 1{swell} - - - 6 - - | 5 - - - 4{vib} - . "
        "| 3 - 4 5 1'{swell} - - | - - - 7 5 - . | 1'{swell} - - - 7 - - | #7{cresc} - - - . . .", dyn="mp<mf>mp<f")
mar = s.track("marimba", sf("marimba"), "arp", at="D4", hi="E6", voicing="open", pan=-.35, gain=-3)
mar.play("B", "v1! v3 v2! v3 v4! v3 v2")
mar.play("B:8", "v1! v3 v2! v3 v4! . .")

# ── 鼓 ──
d = s.track("drums", kit("power"), "drums", feel="straight")
G1 = {"kick": "x.....x.x.....", "snare": "....X.......X.", "hat": "X.x.X.x.X.x.x."}
G2 = {"kick": "x..x..x.x..x..", "snare": "....X..o....Xo", "hat": "X.x.X.x.X.x.xx"}
def two(p, r, **k):
    return {n: p.get(n, "." * 14) + " | " + r.get(n, "." * 14) for n in dict.fromkeys(list(p) + list(r))}
d.play("R", {"kick": "x.......x.....", "hat": "X.x.X.x.X.x.x.", "snare": "............o."})
d.play("R:1", {"kick": "x.......x.....", "hat": "X.x.X.x.X.x.x.", "crash": "x............."})
d.play("R:4", {"kick": "x.......x.....", "hat": "X.x.X.x.......", "snare": "........X.oxxX"})
d.play("A", two(G1, G2))
d.play("A:1", dict(G1, crash="x............."))
d.play("A:4", {"kick": "x.....x.x.....", "snare": "....X.......X.", "hat": "X.x.X.x.x....."})
d.play("A:8", {"kick": "x.....x.x.....", "snare": "....X...o.xxXX", "hat": "X.x.X.x......."})
d.play("A':8", {"kick": "x.x.x.x.X.....", "snare": "x.x.x.x.X.....", "crash": "........x....."})
d.play("B", {"kick": "x.......o....."})
d.play("B:5-6", {"kick": "x.......x.....", "hat": "o...o...o...o."})
d.play("B:7", {"kick": "x...x...x...x.", "hat": "o.o.x.o.x.o.x.", "snare": "............oo"})
d.play("B:8", {"kick": "x.x.x.x.X.....", "snare": "o.o.x.x.X....."})
C1 = {"kick": "x.x...x.x..x..", "snare": "....X..o....X.", "ride": "X.x.X.x.X.x.x."}
C2 = {"kick": "x.x...x.x.x...", "snare": "....X..o....Xo", "ride": "X.x.X.x.X.x.x."}
d.play("C", two(C1, C2))
for b in ("C:1", "C:5", "C:9"):
    d.play(b, dict(C1, crash="x............."))
d.play("C:4", {"kick": "x.x...x.x.....", "snare": "....X...x.xxXX", "ride": "X.x.X.x......."})
d.play("C:8", {"kick": "x.x...x.x.....", "snare": "....X.....xxXX", "ride": "X.x.X.x......."})
d.play("C:12", {"kick": "x.x.x.x.X.....", "snare": "x.x.x.x.X.....", "crash": "........x....."})
d.play("D", {"kick": "x.......x.....", "tom1": "....x.........", "tom2": "..........x...", "hat": "x.x.x.x.x.x.x."})
d.play("D:2 D:4", {"kick": "x.....x.x.....", "snare": "....X.......X.", "hat": "X.x.X.x.X.x.x."})
d.play("D:7", {"kick": "x.....x.x.....", "snare": "....X.......X.", "hat": "X.x.X.x.X.x.x."})
d.play("D:8", {"kick": "x...x...x...x.", "snare": "........o.oxxX", "hat": "x.x.x.x......."})

s.track("riser", synth("riser"), "fx", at="E4", gain=-6).play("B:7-8", "1 - - - - - - | - - - - - - -")

s.master(chain="rock")
