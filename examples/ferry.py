"""渡口：武侠短片片尾，九十秒

一句话：对着空水面喊了一声没人应；第 52 秒船来了，还是那句喊，只换了一个音，气就提起来了。

明暗靠旋宫，不用和弦进行，主音一直是 D：
  D 羽（F 宫，1 3 4 5 7）→ 船来，F 让位给 E，成 D 商（C 宫，1 2 4 5 7）→ 高处 C 再让位给 B，成 D 徵（G 宫，1 2 4 5 6）。
  每次都是变宫为角，往上五度，一步比一步亮。
板式：散、慢、空、中、散。句法：起承转合，鱼咬尾（上句末音就是下句头音）。
织体：琴箫一问一答；船来后箫与二胡隔着八度支声；笙只叠四五度。没有大三和弦铺底，没有刮奏铺满，没有镲推高潮。
"""
from yue import *

s = Song("渡口", idiom="chinese", key="D 羽", tempo=62, meter="4/4",
         form="S:4 A:8 G:2 C:8 E:2", human=.6, level="mp", seed=7, brief="ferry.brief.json")
s.key("C:1-2", "D 商"); s.key("C:3-8 E", "D 徵")
s.claim("shape", "*", "qczh INTRO=S A=A INTERLUDE=G B=C CODA=E top=C:5-6")
s.claim("plan", "A", "a2:3 a'2:5 b2:5 c2:1")
s.claim("plan", "C", "a2:2 a'2:5 b2:5 c2:1")
s.claim("yuyaowei", "A")
s.claim("xuangong", "C:1-2 C:3-8", "变宫为角")
s.claim("banshi", "S", "散板"); s.claim("banshi", "A", "慢板"); s.claim("banshi", "C", "一板三眼")
s.claim("peak", "C", bar=6)
# S 散  0-15   能量1  琴独自一人，风
# A 慢  15-45  能量3  箫出主题，琴在长音里应
# G 空  45-52  能量0  只剩风、远处一声鼓；二胡从无到有托出一个 A
# C 中  52-78  能量6->8  同一主题高八度，F 变 E，再 C 变 B；第 5-6 小节二胡领到最高点
# E 散  78-90  能量2  箫只喊半句，琴替它说完，落 D；谱到 85 秒，后 5 秒是余音
s.tempo("S", "54>60"); s.tempo("A", 64); s.tempo("G", "64>54"); s.tempo("C", 74); s.tempo("E", "72>62")
s.fit("A", 15.0); s.fit("G", 45.0); s.fit("C", 52.0); s.fit("E", 77.8)
s.level("S", "p"); s.level("A:1-4", "p<mp"); s.level("A:5-8", "mp<mf>p"); s.level("G", "pp")
s.level("C:1-4", "mf"); s.level("C:5-6", "mf<f"); s.level("C:7-8", "f>mp"); s.level("E", "p>pp")

s.bus("shui", E.reverb(type="hall", decay=3.4, predelay=35, damp=.55, lowcut=260, highcut=6000, mix=1), gain=-3)

# ---------- 主题 ----------
# 动机候选：a) 5 - [- 4] [5 7] 绕着 A 打转，太静；b) 1 [- 5] - [4 5] | 3 五度上跳落在弱位，像隔水喊人；
# c) 5 [4 3] 1 下行叹气，会哭；d) 1' - [5 7] 1' | 4' 太英雄；e) 5@3 [7 5] | 4 记不住。 取 b。
qi    = P("1 [- 5{slide_in -2 90}] - [4{grace} 5] | 3{vib 4.6 28 .5; swell 4 .35} - - .")
cheng = P("3 [- 7] - [5 4] | 5{vib 4.6 26 .5; swell 5 .4} - - .")          # 同一个五度跳，从 F 起
zhuan = P("5{grace} [- 1'{slide_in -2 90}] - [7 1'] | 3'{swell 4 .5} [1' 7] 5 -")
he    = P("5 [- 4] [7{mordent_up} 5] [4 3] | 1{vib 4.4 30 .6} - - -")

xiao = s.track("xiao", sf("xiao"), "lead", at="D4", human=.7, pan=-.12, gain=at("start=0 G=0 C=-1.5 end=-1"),
               fx=[E.eq(lowcut=180, f3=3200, g3=-2.5)], send={"shui": -9})
xiao.play("A", qi + cheng + zhuan + he, dyn="mp | mp>p | mp | mp>p | mp<mf | mf | mf>mp | p")
xiao.play("C:1-2", "1'! [- 5'{slide_in -2 80}] - [4' 5'] | 2'{vib 5 30 .4; swell 4 .4} - - .", dyn="mf | mf>mp")
xiao.play("C:3-4", "2' [- 6'] - [5' 4'] | 5'{vib 5 28 .4; swell 4 .4} - - .", dyn="mf<f | mf>mp")
xiao.play("C:5-6", ". . . [. 6'] | 1''{swell 6 .6} - 5' -", dyn="mp | mp")   # 二胡在前，箫在最高处替它把口子撑开
xiao.play("C:7-8", "5' [- 4'] [5'{mordent_up} 4'] 2' | 1'{vib 4.6 30 .5} - - .", dyn="mf | mp>p")
xiao.play("E", "1 [- 5{slide_in -2 120}] - - | - . . .", dyn="mp | p>pp")

# ---------- 二胡：G 末从无到有，C 里与箫支声，5-6 小节领唱 ----------
erhu = s.track("erhu", sf("erhu"), "counter", at="D4", human=.7, pan=.18, gain=4,
               fx=[E.eq(lowcut=200, f3=2800, g3=-3, high_g=-3)], send={"shui": -10})
erhu.play("G:2", ". . 5{cresc 14} -")
erhu.play("C:1-2", "5 - - . | . [. 1] 2{scoop} [4 5]", dyn="mp>p | p<mp")
erhu.play("C:3-4", "2 [- 6{slide_in -2 110}] [- 5] [6 4] | 5 - [. 4] [5 6]", dyn="mp | mp<mf")
erhu.play("C:5-6", "5! [- 1'{slide_in -3 130}] - [6 1'] | 2'!{vib 5.6 38 .25} [1' 6] 5 -", dyn="mf<f | f>mf")
erhu.play("C:7-8", "5{slide_in -2 90} [- 4] [6{mordent_up} 5] [4 2] | 1{vib 5.2 32 .3} - - .", dyn="mf>mp | mp>p")

# ---------- 琴：低音加应答，只在旋律停住时说话 ----------
qin = s.track("qin", synth("harp_ks", decay_x=2.2, release_x=1.6), "bass", at="D3", family="plucked", human=.7, pan=.05, gain=0,
              fx=[E.eq(f2=320, g2=-2, high_g=-3)], send={"shui": -13})
qin.play("S", """(1, 5,)!{let_ring 8} - - - | . 1{let_ring 6} - [. 5{zhu 2 180}]
                 | - [4 5] 3{nao 2.8 70} - | - . 1,{let_ring 8} -""", dyn="mp | mp | mf>mp | p")
qin.play("A", """1,{let_ring 6} . . . | . . [5, 1] 3{yin} | 3,{let_ring 6} . . . | . . [1 4] 5{zhu 2 160}
                 | 1,{let_ring 6} . . [. 5,] | 3,{let_ring 6} . . . | 4,{let_ring} . 5,{let_ring} . | 1,{let_ring 8} . [5, 1] [4 3{nao 2.8 60}]""")
qin.play("G", "1{harmonic; let_ring 8} - - - | . . . .")
qin.play("C", """(1, 5,)!{let_ring 4} . . . | 7,,{let_ring 4} . [4, 7,] . | 4,{let_ring 4} . . [. 1] | 1,{let_ring 4} . [5, 1] .
                 | 4,!{let_ring 4} . [. 1] . | 5,!{let_ring 4} . [. 2] . | 2,{let_ring} . 5,{let_ring} . | 1,!{let_ring 4} - - -""")
qin.play("E", "1,{let_ring 6} . . [. 4] | 5{zhu 2 140} 2{yin 4 40} (1, 5,){let_ring 8} -", dyn="p<mp | mp>p")

# ---------- 筝：船来才有，是水不是瀑布 ----------
zheng = s.track("zheng", sf("guzheng", tune=29), "arp", at="D4", human=.6, pan=-.35, gain=1,
                fx=[E.eq(lowcut=160, high_g=-2)], send={"shui": -9})
zheng.play("C", """. [. 5,] [1 2] . | . . [7, 2 4 5] [7 5 4 2] | . [. 1] [4 5] . | . . [5, 1 2 4] [5 4 2 1]
                 | [4, 1] [4 5] [6 5] [4 1] | [5, 2] [5 6] [1' 6] [5 2] | [2, 6,] [2 4] [5, 2] [4 5] | 1 [. 5,] . .""",
           dyn="p | mp | p | mp | p | p | mp | p")      # 最高处筝退开，让箫透出来

# ---------- 笙：四五度叠置，托高处那口气 ----------
sheng = s.track("sheng", sf("sheng"), "pad", at="D4", human=.3, pan=.3, gain=-1,
                fx=[E.eq(lowcut=180, high_g=-4)], send={"shui": -10})
sheng.play("C:3-8", """(4, 1 5) - - - | (5, 1 5) - - . | (4, 1 4) - - - | (5, 2 5) - - . | (6, 2 6) - (5, 2 5) - | . . . .""",
           dyn="p<mp | mp>p | p<mp | p | p | p")

# ---------- 低弦（革胡的位置）：A 后半悄悄进，C 里走 D C G D | G A E-A D ----------
di = s.track("di", sf("cello"), "pad", at="D2", human=.4, gain=-1, send={"shui": -13},
             fx=[E.eq(f2=260, g2=-2, high_g=-3)])
di.play("A:5-8", "1 - - - | 3 - - - | 4 - 5 - | 1 - - .", dyn="pp<p | p | p | p>pp")
di.play("C", "1 - - - | 7, - - - | 4 - - - | 1 - - . | 4 - - - | 5 - - . | 2 - 5 - | 1 - - -",
        dyn="p<mp | mp | mp<mf | mp | mf | mf<f | mf | mp>pp")

# ---------- 大鼓是桨，碰铃是水光 ----------
gu = s.track("gu", kit("orchestra"), "perc", human=.5, gain=1, send={"shui": -8})
gu.play("G:1", {"dagu": ". . o ."})
gu.play("C:1-4", {"dagu": "x . . . | x . . [. o] | x . . . | x . . [o o]", "pengling": "x . . . | . . . . | . . . . | . . . x"})
gu.play("C:5-8", {"dagu": "X . [. o] . | X . [. o] [. x] | x . x . | x . . .", "pengling": ". . . . | . . . . | . . . . | . . x ."})
gu.play("E:2", {"pengling": ". . . o"})

# ---------- 风：空的地方才听得见 ----------
feng = s.track("feng", synth("wind"), "texture",
               gain=at("start=2 A=-6 A.end=-4 G=3 C=-10 C.end=-12 E=0 end=-8"))
for d, b in [("S", "1"), ("A", "3"), ("G", "1"), ("C", "2"), ("E", "1")]:      # 相邻段换音高，接缝不打架
    feng.play(d, b + " - - -" + " | - - - -" * ({"S": 4, "A": 8, "G": 2, "C": 8, "E": 2}[d] - 1))
