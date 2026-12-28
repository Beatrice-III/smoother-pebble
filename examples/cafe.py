"""三人小店：朋友来家里喝酒时放，两分半

一句话：推门进来时只有贝斯在走、有人打着响指；坐下喝两杯，吉他和钢琴轮流讲段子，讲到最热闹时忽然安静听一句心里话，
再一起把开头那句唱回来，最后像关灯前眨一下眼。

中速摇摆，不写波萨：吉他波萨最容易滑向电梯音乐；有蓝音、有抢拍、有空拍的摇摆更像真有人在台上。
三人 = 箱琴吉他、钢琴、低音提琴；第四个人拿鼓刷，客人打响指。全是弹拨和敲击的乐器，没有长吹的铺底。
"""
from yue import *

s = Song("三人小店", idiom="jazz", key="F major", tempo=144,
         form="intro:4 A:8 A':8 B:8 A'':8 S:16 T:16 B':8 A''':8 coda:6",
         feel="swing_medium", human=.6, level="mp", seed=7, brief="cafe.brief.json")
s.claim("shape", "*", "aaba A=A B=B SOLO=S,T CODA=coda top=T:9 end=IAC")
s.claim("plan", "A", "a2 a'2 b4:HC")
s.claim("plan", "B", "a2 a'2 a''2 b2:HC")
s.claim("plan", "A' A'' A'''", "a2 a'2 b4:PAC")   # 前一遍悬着，后面都收住

# ── 骨架：谁在场、能量 ─────────────────────────────
# in   2  贝斯独自报出主题的影子 + 响指
# A    4  吉他唱主题，钢琴只在空处插嘴
# A'   5  钢琴接过去，吉他低八度齐奏
# B    5  吉他唱长句，低音半音往下走，钢琴垫
# A''  6  两人齐奏加厚；末小节全停，吉他独自溜进独奏
# S    4→7 吉他即兴：先只有贝斯和鼓刷，钢琴第 5 小节才进；后半换叮叮镲
# T    6→9 钢琴即兴，吉他四拍切奏；第 9 小节全曲最高点，块状和弦
# B'   3  忽然只剩钢琴、长音贝斯、响指
# A''' 7  全体唱回主题
# end  3  回到开头的贝斯与响指，最后眨一下眼
s.level("intro", "p<mp"); s.level("A", "mp"); s.level("A'", "mp<mf"); s.level("B", "mp<mf"); s.level("A''", "mf")
s.level("S", "mp<mf"); s.level("T:1-8", "mf<f"); s.level("T:9-12", "f"); s.level("T:13-16", "mf>mp")
s.level("B'", "p<mf"); s.level("A'''", "mf"); s.level("coda", "mp>p")

# ── 和声 ───────────────────────────────────────
# A：低音 F A Bb B C D G C 一路走上去再回家，这条线自己就能唱。
# B：旋律 A G F# F E 半音往下，和弦替它找理由；从 IV 出发、借一下 bVII。
s.chords("intro", "Iadd6 | Iadd6 | Iadd6 | Iadd6")
s.chords("A", "Iadd6 | I7/3 | IVadd6 | #ivo7 | I/5 VI7 | ii7 V7 | Iadd6 VI7 | ii7 V7")
s.chords("A':7-8", "Iadd6 | I7")                  # 推进桥段的 IV
s.chords("A'':7-8", "Iadd6 | Iadd6")                 # 停住，留给吉他
s.chords("A''':7-8", "Iadd6 | Iadd6")
s.chords("B", "IVmaj7 | bVII9 | iii7 | VI7b9 | ii7 | II7 | V7sus4 | V7")
s.chords("S:1-8", "Iadd6 | I7/3 | IVadd6 | #ivo7 | I/5 VI7 | ii7 V7 | Iadd6 VI7 | ii7 V7")
s.chords("S:9-16", "Iadd6 | I7/3 | IVadd6 | #ivo7 | I/5 VI7 | ii7 V7 | Iadd6 | I7")
s.chords("T:1-8", "IVmaj7 | bVII9 | iii7 | VI7b9 | ii7 | II7 | V7sus4 | V7")
s.chords("T:9-16", "Iadd6 | I7/3 | IVadd6 | #ivo7 | I/5 VI7 | ii7 V7 | Iadd6 | I7")
s.chords("coda", "Iadd6 | Iadd6 | Iadd6 | Iadd6 | Iadd6 | I69")

# ── 主题 ───────────────────────────────────────
# 候选动机：
#  a  5 6 1' . | 太常见，没有脾气
#  b  1' [. 6] 5 3 | 下行，像结束不像开头
#  c  3 [. #2] 3 5 | [6 5]  ← 选它：先踏一步、滑一下脚、再往前走；半音邻音一听就记得，还带一点醉
#  d  [5 5] [. 5] 6 5 | 节奏好但音高太平，留给钢琴独奏用
#  e  1 3 5 b7 | 琶音，不像人哼的
# 铺句：c 原样 → 跟着低音升一级再说一遍 → 第三次冲到最高音 A5 → 级进下来收
head = P("3 [. #2] 3 5 | [6 5] - . . | 4 [. 3] 4 6 | [1' 6] - . . | 1' [. 7] #1' 3'! | [2' 1'] 6 5 [. 2]")
tail1 = P("1 - . . | . . . [. #2]")             # 第一次：落地就让位，末尾滑脚进下一遍
tail2 = P("1 [. #2] 3 5 | 1'! . . .")           # 第二次：把动机当成句号
bridge = P("3' - - [1' 3'] | 2' - - . | 2' - - [7 2'] | #1' - - . | 1' - - [6 1'] | 7 - - . "
           "| 5 [. 5] [6 7] [1' 2'] | [b3' 2'] [1' 6] 5 [. #2]")

# ── 吉他手（一个人两条轨：唱的时候不切，切的时候不唱）──────────
room = {"shop": -15}
s.bus("shop", E.reverb(type="room", decay=.9, damp=.55, predelay=8, mix=1))
gtr = s.track("gtr", sf("jazz_guitar"), "lead", at="F3", player="吉他", pan=-.28, send=room, gain=1)
gA = P("3 [. #2{slide_in -1}] 3 5 | [6 5{vib 5 18}] - . . | 4 [. 3] 4 6 | [1' 6{vib 5 18}] - . . "
       "| 1' [. 7] #1' 3'!{slide_in -2} | [2' 1'] 6 5 [. 2]")
gtr.play("A", gA + tail1, dyn="mp<mf>mp | mp | mp<mf>mp | mp | mf<f | f>mf | mp | mp")
gtr.play("A'", head + tail2, dyn="mp<mf")
gtr.play("A''", head + "1 [. #2] 3 5 | 1'!{stacc} [. 5] [6 1'] [2' #2'/]", dyn="mf<f")   # 末小节：全停，独自溜进去
gtr.play("A'''", head + tail2, dyn="mf<f")
gB = P("3'{slide_in -2; vib 5 25} - - [1' 3'] | 2'{vib 5 22} - - . | 2'{slide_in -1; vib 5 25} - - [7 2'] | #1'{vib 5 25} - - . "
       "| 1'{slide_in -1; vib 5 25} - - [6 1'] | 7{vib 5 22} - - . | 5 [. 5] [6 7] [1' 2'] | [b3'/ 2'] [1' 6] 5 [. #2]")
gtr.play("B", gB, dyn="mf>mp | mp | mf>mp | mp | mf>mp | mp | mp<mf | mf")
gtr.play("B'", None)

# 吉他即兴：从主题的话头开始，先少说；第 9 小节三拍一组的小赖皮，第 14 小节三连音倒豆子，最后把动机递给钢琴
gtr.play("S:1-8", "3' [. #2'] [3' 5'] . | [. 5'] [b7' 5'] [3' b3'/] 1' | [. 6] [1' 2'] 4'{vib 5 25} - | . [. #4'] [6' #4'] [b3' 1'] "
         "| . [5' 3'] [#1' 3'] [b7' 6'] | [4' 2'] [1' 6] [7 2'] [4' 3'] | [5'! 3'] 1' . . | . . [. 5] [6 1']",
         dyn="mp | mp<mf | mf | mp | mp<mf | mf>mp | mf>mp | p<mf")
gtr.play("S:9-16", "[b3'/ 3'] 1' . [b3'/ 3'] | 1' . [b3'/ 3'] 1' | [. 2'] [3' 4'] 6'!{vib 5 25} - | [6' #4'] [b3' 1'] [7 1'] [b3' #4'] "
         "| 5' . [#1' 3'] [5' 6'] | [4' 5' 4'] [2' 1' 6] [5 7 2'] [4' 3' 2'] | 1' [. #2'] 3' 5' | (3' 5')!{stacc} . . .",
         dyn="mf | mf | f>mf | mf | mf<f | f>mf | mf | f")

chop = s.track("gtr_chop", sf("jazz_guitar"), "chords", at="C3", player="吉他", hi="F5", voicing="shell", pan=-.28, send=room, gain=-3)
chop.play("T:1-8", "x{stacc} x!{stacc} x{stacc} x!{stacc}", dyn="mp<mf")
chop.play("T:9-12", "x!{stacc} [. x!{stacc}] . [. x{stacc}] | x{stacc} . [x{stacc} x{stacc}] .")
chop.play("T:13-15", "x{stacc} x!{stacc} x{stacc} x!{stacc}", dyn="mf>mp")
chop.play("T:16", "x{strum; let_ring} - - .")
chop.play("B':5-8", "x{strum down 45} - - . | x{strum down 45} - - . | x{strum} - [. x{stacc}] . | x{stacc} x!{stacc} x{stacc} x!{stacc}", dyn="p<mf")
chop.play("coda:1-4", ". x{stacc} . x{stacc}", dyn="mp>p")

# ── 钢琴手 ─────────────────────────────────────
rh = s.track("piano", sf("piano"), "lead", at="F4", player="钢琴", pan=.22, send=room, gain=0)
# A：只在吉他换气处插嘴
rh.play("A", ". . . . | . . [. (b7 3'){v .42}] (1' 5'){stacc} | . . . . | . . [. (1' b3'){v .42}] (6 1'){stacc} "
        "| . . . . | . . . . | . . [. 5] [6 1'] | [b3'{grace} 3'] 1' [5' 3'] .", dyn="mp")
rh.play("A'", head + tail2, dyn="mp<mf")
rh.play("B", ". . . . | . . [. 4] [6 b6'] | . . . . | . . [. b7'] [5' 3'] | . . . . | . . [. #4] [6 1'] | . . . . | . . (4 7){stacc} .", dyn="p<mp")
block = P("(1 3) [. (7, #2)] (1 3) (3 5) | [(4 6) (3 5)] - . . | (2 4) [. (b2 3)] (2 4) (4 6) | [(6 1') (#4 6)] - . . "
          "| (3 1') [. (2 7)] (3 #1') (#1' 3')! | [(4 2') (3 1')] (4 6) (2 5) [. (7, 2)] | (6, 1) [. (7, #2)] (1 3) (3 5) | (3 1')!{stacc} . . .")
rh.play("A''", block, dyn="mf<f")
rh.play("A'''", block, dyn="mf<f")
rh.play("S", None)
rh.play("S:16", ". . [. 6] [7 1']", dyn="mp<mf")
# 钢琴即兴：先接着吉他的话，越说越密；7-8 小节同一个音敲着往上爬，第 9 小节全员最热闹，然后自己笑着收回来
rh.play("T:1-8", "[2' 3'] 5' [3' 1'] . | [b6' 4'] [2' 1'] [b7 1'] 2' | 3' [. 2'] [7 5] [3 5] | [6 #1' 3'] [b7' 5'] [3' #1'] [b7 6] "
        "| [4 6] [1' 3'] 2' . | [. #4] [6 1'] 3' [2' 1'] | [5'! 5'] [. 5'!] . [5' 5'!] | [. 5'!] [5' #5'] [6' b7'] 7'!",
        dyn="mf | mf<f | mf | mf<f | mf | mf | mf<f | f")
rh.play("T:9-16", "(1' 3' 5' 1'')! [. (1' 3' 5' 1'')!] . [. (6 1' 3' 6')] | (b7 1' 3' b7') - [(6 1' 3' 6') (5 1' 3' 5')!] . "
        "| (1' 2' 4' 1'')! [. (1' 2' 4' 1'')!] . [. (6 2' 4' 6')] | (1' b3' #4' 6') - [(6 1' b3' #4') (#4 6 1' b3')!] . "
        "| [. 5'] [5' 3'] [#1' 3'] [6 b7] | [4' 2'] [1' 6] [5 4] [3 2] | 1 . [. 1'{grace}] [6 5] | b7{let_ring} - . .",
        dyn="f | f | f | f>mf | mf | mf>mp | mp | mp>p")
# B'：安静下来，钢琴把那句长的说给大家听
rh.play("B'", "(1' 3') - - [1' 3'] | (b7 2') - - . | (7 2') - - [7 2'] | (5 #1') - - . | (4 1') - - [6 1'] | (4 7) - - . "
        "| 5 [. 5] [6 7] [1' 2'] | [b3' 2'] [1' 6] 5 [. #2]", dyn="mp>p | p | mp>p | p | mp>p | p | p<mp | mp<mf")
rh.play("coda:3-4", ". . . . | . . [. (3' 5'){v .42}] (1' 3'){stacc}", dyn="p")
# 眨眼：动机原样，停半拍，收
rh.play("coda:5-6", "3 [. #2] 3 5 | [6 5{stacc}] . (3 6 2' 5')!{arp up 70} -", dyn="mp")
gtr.play("coda:5-6", "3 [. #2] 3 5 | [6 5{stacc}] . 1,{let_ring} -", dyn="mp")

lh = s.track("piano_lh", sf("piano"), "chords", at="C3", hi="A4", player="钢琴", voicing="rootless", pan=.16, send=room, gain=-10)
lh.play("A", ". . . . | . . . . | . . . . | . . . . | . . . x{stacc} | [. x{stacc}] . . x{stacc} | . . . . | . . x{stacc} .", dyn="p<mp")   # 吉他说到换和弦快的地方，左手才点一下
lh.play("A'", "x{stacc} [. x{stacc}] . . | . [. o{stacc}] . . | x{stacc} [. x{stacc}] . . | . . [. x{stacc}] . "
        "| x{stacc} . x{stacc} . | x{stacc} . [. x{stacc}] . | x{stacc} . . . | x!{stacc} . . x{stacc}", dyn="mp<mf")
lh.play("B", "x - - . | x - [. x{stacc}] .", dyn="p<mp")
lh.play("A''", "x{stacc} [. x{stacc}] . . | . [. x{stacc}] . x{stacc} | x{stacc} [. x{stacc}] . . | . [. x{stacc}] . . "
        "| x{stacc} . x{stacc} . | x{stacc} . [. x{stacc}] . | x{stacc} . . . | x!{stacc} . . .", dyn="mf")
lh.play("A'''", "x{stacc} [. x{stacc}] . . | . [. x{stacc}] . x{stacc} | x{stacc} [. x{stacc}] . . | . [. x{stacc}] . . "
        "| x{stacc} . x{stacc} . | x{stacc} . [. x{stacc}] . | x{stacc} . . . | x!{stacc} . . .", dyn="mf")
# 伴着吉他独奏：前四小节不出声，后面越来越爱接话，但只在他换气处多说
lh.play("S:5-8", "[. x{stacc}] . [. x{stacc}] . | . . . [. x{stacc}] | . . x{stacc} [. x{stacc}] | . . [. x{stacc}] .", dyn="p<mp")
lh.play("S:9-16", ". . x{stacc} . | . [. x{stacc}] . . | x{stacc} [. x{stacc}] . . | . [. x{stacc}] . x{stacc} "
        "| . x{stacc} . . | [. x{stacc}] . [. x{stacc}] . | x{stacc} . . . | x!{stacc} . . .", dyn="mp<mf")
lh.play("T:1-8", "[. x{stacc}] . . . | . [. x{stacc}] . . | . . . [. x{stacc}] | . x{stacc} . . | . . . x{stacc} | [. x{stacc}] . . . "
        "| . . x!{stacc} . | x!{stacc} . . x!{stacc}", dyn="mp<mf")
lh.play("T:9-12", "x!{stacc} [. x!{stacc}] . [. x{stacc}] | x - . .", dyn="f")
lh.play("T:13-15", "x{stacc} . . . | . x{stacc} . . | . . x{stacc} .", dyn="mf>mp")
lh.play("B'", "x{arp up 60; let_ring} - - .", dyn="p<mp")
lh.play("B':7-8", "x - - . | x{stacc} . x!{stacc} .", dyn="mp<mf")

# ── 低音提琴 ────────────────────────────────────
bass = s.track("bass", sf("upright_bass"), "bass", at="E1", pan=0, send={"shop": -24}, gain=1)
riff = P("1 [. #2] 3 5 | [6 5] 3 . [. 5,{v .42}]")            # 主题的影子，开头结尾都是它（5, = C1 越界，见下行改写）
riff = P("1 [. #2] 3 5 | [6 5] 3 . [. 2{v .42}]")
bass.play("intro", riff + "1 [. #2] 3 5 | [6 5] 3 5 b2", dyn="mp<mf")
two = P("1 - 5 [- 5{v .42}] | 3 - 5 [- 3{v .42}] | 4 - 6 [- 4{v .42}] | #4 - 6 [- #4{v .42}] | 5 - 6 [- #1{v .42}] | 2 - 5 [- 7,{v .42}]")
bass.play("A", two + "1 - 6 #1 | 2 4 5 b2", dyn="mp")
bass.play("A'", two + "1 - 5 [- 3{v .42}] | 1 5 b7 5", dyn="mp<mf")
bass.play("B", "4 - 1' [- 6{v .42}] | b7 - 4 [- b3{v .42}] | 3 - 7 [- b7{v .42}] | 6 - 3 [- b3{v .42}] | 2 - 6 [- 4{v .42}] | 2 - #4 [- b6{v .42}] | 5 - 2 - | 5 4 3 2", dyn="mp<mf")
bass.play("A''", two + "1 - 5 [- 3{v .42}] | 1!{stacc} . . .", dyn="mf")
walkA = P("1 3 5 6 | 3 5 b7 3 | 4 6 1' 4 | #4 6 1' #4 | 5 3 6 #1' | 2' 1' 5 7 | 1' 5 6 #1 | 2 4 5 b2")
walkB = P("1' 5 1 #2 | 3 5 b7 5 | 4 1' 6 4 | #4 6 1' 6 | 5 3 6 b3' | 2' 6 5 b2' | 1' 5 1 5 | 1 3 5 3")
walkC = P("4 6 1' 6 | b7 2' b7 b3 | 3 5 7 b7 | 6 #1' 3' b3' | 2' 1' 6 4 | 2 #4 6 b6 | 5 2 4 2 | 5 4 3 2")
bass.play("S", walkA + walkB, dyn="mp<mf")
bass.play("S:4", "#4 [6 6{v .42}] 1' #4"); bass.play("S:12", "#4 [6 6{v .42}] 1' 6")
bass.play("T", walkC + "1 3 5 6 | 3 5 b7 3 | 4 6 1' 4 | #4 6 1' #4 | 5 3 6 #1' | 2' 6 5 b2 | 1 - 5 - | 1 - - .", dyn="mf<f")
bass.play("B'", "4 - - . | b7 - - . | 3 - - . | 6 - - b3 | 2 - 6 - | 2 - #4 b6 | 5 - 2 - | 5 4 3 2", dyn="p<mf")
bass.play("A'''", two + "1 - 5 [- 3{v .42}] | 1! . 5 b2", dyn="mf")
bass.play("coda", riff + "1 [. #2] 3 5 | [6 5] 3 5 b2 | 1 . . . | . . 1{let_ring} -", dyn="mp>p")

# ── 鼓刷与响指 ───────────────────────────────────
d = s.track("brushes", kit("brush"), "drums", send=room, gain=0)
d.play("intro:3-4", groove("brush_swing"), dyn="p<mp")
d.play("A A' B", groove("brush_swing"))
d.play("A:8 B:8 A':8", groove("brush_swing", "fill"))
d.play("A''", groove("brush_swing"))
d.play("A'':8", {"kick": "x . . .", "snare": "x . . ."})                 # 全停
d.play("S:1-8", groove("brush_swing"))
d.play("S:8", groove("brush_swing", "fill"))
d.play("S:9-16", groove("jazz_swing")); d.play("S:16", groove("jazz_swing", "fill"))
d.play("T:1-15", groove("jazz_swing")); d.play("T:8", groove("jazz_swing", "fill"))
d.play("T:16", {"ride": "x - - -", "pedalhat": ". x . x"})
d.play("B':1-6", {"pedalhat": ". x . x"}, dyn="p")
d.play("B':7", groove("brush_swing"), dyn="p<mp"); d.play("B':8", groove("brush_swing", "fill"))
d.play("A'''", groove("brush_swing")); d.play("A''':8", groove("brush_swing", "fill"))
d.play("coda:3-4", {"pedalhat": ". x . x"}, dyn="p")
d.play("coda:6", {"ride": ". . x -", "kick": ". . o ."}, dyn="p")

snap = s.track("snaps", kit("std"), "perc", pan=.45, send={"shop": -9}, gain=-2)
snap.play("intro A:1-4 B':1-6 coda:1-4", {"snap": ". x . x"}, dyn="mp")
snap.play("coda:6", {"snap": ". x . ."})

s.hold("coda:6.3", .9)
