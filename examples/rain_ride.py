"""雨夜行车：睡前戴着耳机听，两分钟

一句话：主题第一次被问出来时停在半空，再回来时换了和声，问题没有解决，只是不重要了，然后一点点忘掉它。

雨声隔着车窗（切掉高频），越往后越暗；雨刮器是两个左右摆的闷音，只在 2、4 拍；整体响度低于一般流媒体。

段落（能量 0-10）
  intro 2  雨声、雨刮                                     1
  A     8  心事：钢琴独自说主题，低音 C-Bb-Ab-G-F-G-Ab-Bb，停在 2（问）   3
  B     8  车开起来：大提琴长句，第 6 小节全曲最高，随后 IV 变 iv 松下来    5
  A'    8  同一个旋律，低音改成不动的主音，停在 1（答）              3
  coda  6  主题越来越短：两小节、半小节、一个音；雨刮先停，雨最后走       2 到 0

动机候选（级数）：
  a [3 5] - - [6 5] | 2      短长（切分）加四度下落的叹气       <- 选它：同时合得上六级和一级，前两个音就认得出
  b . . . 5 | 3' - [- 2'] 1'  上行六度，太像颂歌
  c 5 - [- 6] 5 | 3           摇篮曲，没有心事
  d 3' - [2' 7] 5 | 6         好听但起点太高，睡前嫌亮
  e . [5 1'] 7 5 | 6          节奏平，记不住
"""
from yue import *

s = Song("雨夜行车", idiom="ambient", key="Eb major", tempo=66, meter="4/4",
         form="intro:2 A:8 B:8 A':8 coda:6", feel="straight", human=.6, level="p", seed=7, brief="rain_ride.brief.json")
s.claim("shape", "*", "ternary A=A B=B end=PC")
s.claim("plan", "A", "a2:2 a'2:7 b4:2")            # 问：停在 2
s.claim("plan", "A'", "a2:2 a'2:7 b4:1")           # 答：停在 1
s.claim("peak", "B", bar=6, line="cello")

# ---- 和声 ----
s.chords("intro", "vi9 | -")
s.chords("A",  "vi9 | V | IVmaj9 | iii7 | ii9 | iii7 | IVmaj9 | V7sus4")
s.chords("B",  "IVmaj9 | I/3 | ii7 | vi9 | IVmaj9 | iii7 | ivadd6 | bVII9")          # 从侧门回家，不用导音推
s.chords("A'", "Iadd9 | IVmaj7/^1 | vi9 | iii7 | IVmaj9 | I/3 | ivadd6 | Iadd9")
s.chords("coda", "Iadd9 | IVmaj7/^1 | Iadd9 | IVmaj7/^1 | Iadd9 | -")

# ---- 速度与力度 ----
s.tempo("A:7-8", "66>62"); s.tempo("B", "66>67"); s.tempo("B:7-8", "66>60")
s.tempo("A'", "64>62");    s.tempo("A':7-8", "61>56"); s.tempo("coda", "58>46")
s.hold("A:8.4", .3); s.hold("B:8.4", .5); s.hold("A':8.4", .5)
s.level("intro", "pp"); s.level("A:1-4", "pp<p"); s.level("A:5-8", "p"); s.level("B:1-6", "p<mp"); s.level("B:7-8", "mp>p")
s.level("A'", "p>pp"); s.level("coda", "pp>ppp")

# ---- 空间：全曲一个 ----
s.bus("night", E.reverb(type="hall", decay=3.6, damp=.65, predelay=28, highcut=4800, lowcut=220, mix=1))

felt = [E.eq(lowcut=70, f1=300, g1=-1.5, q1=.8, f3=2800, g3=-3, q3=.8, high_g=-5)]   # 毡琴：收掉锤头的亮

# ---- 主题：钢琴 ----
m = P("[3 5] - - [6 5] | 2 - - .")
lead = s.track("lead", sf("piano"), "lead", at="Eb4", pan=-.06, fx=felt, send={"night": -11}, pedal="chord")
lead.play("A", m + "[3 5] - - [6 1'] | 7 - - . || [1' 2'] - - [1' 7] | 5 - - . | [6 5] - - [3 1] | 2 - - .",
          dyn="ppp<pp | pp | pp | pp<p | p<mp | mp>p | p | p>pp")
# B 段钢琴只在大提琴拖长音时应一下：动机的头两个音，低三度，不敢高过大提琴
lead.play("B", ". . . . | . . [1 3] - | - . . . | . . [1 3] - | - . . . | . . . . | . . . . | . . . .", dyn="pp")
lead.play("A'", m + "[3 5] - - 6 | 7 - - . || [1' 2'] - - . | 5{grace} - - . | [b6 5] - - [3 2] | 1 - - .",
          dyn="pp | pp | pp | pp | pp<p | p>pp | pp | pp")          # 第 3 小节少一个音、慢一半：开始犯困
lead.play("coda", "[3 5] - - 5 | 2 - - . | [3 5] - - . | . . . . | 3{v .2} - - - | - - - .", dyn="pp | pp>ppp | ppp | ppp | ppp | ppp")

# ---- 左手：旋律动它停，旋律停它动 ----
lh = s.track("lh", sf("piano"), "arp", at="D3", hi="A4", voicing="close", gain=-2, pan=.08, fx=felt,
             send={"night": -10}, pedal="chord")
ask, hold_ = P(". [v2 v3] v4 ."), P(". v2 [v3 v4] v3")
lh.play("intro", ". . . . | . . [v2 v3] v4", dyn="ppp")
lh.play("A", ask + hold_ + ask + ". v2 [v3 v5] v4" + ask + hold_ + ask + ". [v2 v3] v4 -", dyn="pp | pp<p | pp | pp<p | p | p | p>pp | pp")
run = P("[. v2] [v3 v4] [v5 v4] [v3 v2]")
lh.play("B", run + "[. v2] [v3 v4] . [. v3]" + run + "[. v2] [v3 v4] . [. v3]" + run
        + "[. v2] [v3 v5] [v6 v5] [v4 v3]" + "[. v2] v3 v4 v3" + ". v2 v3 -", dyn="pp<p | p | p | p | p<mp | mp | p | p>pp")
lh.play("A'", ask + ". v3 v4 ." + ask + ". v3 v4 ." + ". v2 [v3 v4] v5" + ". v3 v4 -" + ". v3 - ." + ". v2 [v3 v4] -", dyn="pp")
lh.play("coda", ". [v2 v3] v4 . | . v3 - . | . . v3 - | . . . . | . . . . | . . . .", dyn="pp>ppp")

# ---- 低音：一小节一个长音，自己就是一条能唱的线 ----
bass = s.track("bass", synth("sub"), "bass", at="F1",
               gain=at("A:1=-13 A:5=-8 B:1=-7 B:6=-6 A':1=-8 coda:1=-9 coda:5=-20"))
bass.play("A", "h0 - - -", dyn="pp<p>pp")
bass.play("B", "h0 - - -", dyn="p<mp>p")
bass.play("A'", "h0 - - - | - - - - | h0 - - - | h0 - - - | h0 - - - | h0 - - - | h0 - - - | h0 - - -", dyn="p>pp")
bass.play("coda", "h0 - - - | - - - - | h0{dim 14} - - - | - - - - | . . . . | . . . .", dyn="pp")

# ---- 垫：A 第 3 小节才悄悄进，A' 开头两小节抽掉 ----
pad = s.track("pad", synth("pad_warm"), "pad", at="C3", hi="Ab4", gain=-3, send={"night": -8},
              fx=[E.filter(type="lp", cutoff=at("start=500 A:5=600 B:1=900 B:6=1700 B.end=900 A'.end=700 coda.end=350"), res=.05)])
pad.play("intro", "x - - - | - - - -", dyn="pp")
pad.play("A:3-8", "x - - -", dyn="ppp<pp")
pad.play("B", "x - - -", dyn="pp<p>pp")
pad.play("A':3-8", "x - - -", dyn="pp")
pad.play("coda", "x - - - | x - - - | x - - - | x - - - | x{dim 12} - - - | - - - .", dyn="pp>ppp")

# ---- 大提琴：中段的长句；回来时只留一条往下走的线 ----
vc = s.track("cello", sf("cello"), "counter", at="Eb3", gain=1, pan=.14, send={"night": -9},
             fx=[E.eq(lowcut=60, f3=2500, g3=-3, high_g=-6),
                 E.filter(type="lp", cutoff=at("B:1=2600 B:5=2400 B:6=1600 B:7=2200 A':1=2600"), res=0, slope=12)])  # 高把位采样偏亮，压住
vc.play("B", "3'{swell 5 .5} - - [2'~ 1'] | 2'{swell 4 .4} - - 5 | 1'{swell 5 .5} - - [7~ 6] | 7{swell 4 .4} - [- 5] . || "
             "3'{cresc 5} - [- 4'~] 3'~ | 5'{vib} - - 2' | 1'{dim 4} - b6~ - | 5{dim 7} - - .",
        dyn="pp | p | p | p | p<mp | mp | mp>p | p>pp")
vc.play("A':5-8", "6{swell 4 .5} - - - | 5{swell 4 .4} - - - | 4{swell 4 .4} - - - | 3{dim 8} - - .", dyn="p>pp")

# ---- 雨刮：2、4 拍左右各一下，5 和 2 两个音合得上所有和弦 ----
w = s.track("wiper", synth("kalimba"), "arp", at="Eb3", gain=-6, send={"night": -12},
            fx=[E.eq(highcut=1800), E.autopan(rate="1/1", depth=.55)])
w.play("intro A B A'", ". 5 . 2", dyn="pp")
w.play("A:4 A:8 B:8 A':4 A':8", ". 5 . .")
w.play("coda", ". 5 . 2 | . 5 . . | . 5 . . | . 5{v .15} . . | . . . . | . . . .", dyn="pp>ppp")

# ---- 雨：隔着车窗，越来越远 ----
rain = s.track("rain", synth("rain"), "texture", at="Eb3", width=1.4,
               gain=at("start=-12 intro:2=8 A:1=8 A:3=5 B:1=4 A':1=6 coda:3=9 coda:5=8 coda:6=4 coda.end=-14"),
               fx=[E.filter(type="lp", cutoff=at("start=3800 B:1=3200 A':1=2600 coda.end=1300"), res=0, slope=12)])
rain.play("*", "1 - - - | - - - -")
