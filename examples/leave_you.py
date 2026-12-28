"""葱留给你（副歌）：女声加三人，半分钟。带歌词的写法看这首

一句话：把屋里的东西一样样留给还住着的人，嘴上轻松，心里舍不得。

钩子四个字，长、短短长：头一个字一律挑阴平（葱、锅、灯），后面都是“留给你”，高、平、平、低，旋律 5 3 3 2 顺着字走，换哪样东西都不倒字。
落在 2 上悬着，还能再送一样；第三次才收到 1。“你”总是抢在小节线前半拍，全队跟着一起抢。
和声不绕圈：低音从 F 一路走下来 F E D C Bb A，再 D G C F 走回家。
"""
from yue import *

s = Song("葱留给你", idiom="pop", key="F major", tempo=108, meter="4/4", form="intro:2 chorus:10", human=.5, seed=11, brief="leave_you.brief.json")
s.claim("shape", "*", "one INTRO=intro A=chorus end=PAC")
s.claim("plan", "chorus", "a2 a'2 b2 b'2 a''2:PAC")
s.claim("hook", "chorus", "5 - [- 3] [3 2] | - - . .", 2)
s.claim("tones", "*", .1)
s.level("intro", "mp"); s.level("chorus", "f")
s.chords("intro", "I | IV/^1")
s.chords("chorus", "I | V/3 | vi7 | v7 I7 | IV | V7/vi | vi7 | V7/V | ii7 V7 | I")

s.bus("plate", E.reverb(type="plate", decay=1.5, predelay=28, lowcut=250, mix=1))
vox = s.track("vox", sf("pop_female"), "voice", at="F4", send={"plate": -13})
hook = P("5 - [- 3] [3 2] | - - . .", name="hook")
vox.play("chorus", hook + hook + "[5 4] [- 2] 4 . | [4 2] [- 3] 2 . || [3 3] [- 2] 1 . | [1 2] [- 3] 2 . || 5 - [- 3] [2 1] | - - - .",
         lyrics="葱留给你 锅留给你 周末煮面 多煮一点 三站地铁 又不算远 灯留给你")

bass = s.track("bass", sf("fingered_bass"), "bass", at="F1")
bass.play("intro", "1 - [- 1] . | 1 - . [5 1]")
bass.play("chorus", "1' - [- 1'] [- 7] | - - 7 [7 7] | 6 - [- 6] [- 5] | - - 1' 3 | 4 [- 4] 4 [4 4] | 3 [- 3] 3 #5 | 6 [- 6] 6 [6 6] | 2 [- 2] #4 2 | 2 - 5 [- 1'] | - - 1' .")

# 和弦最上面藏着一条线，从 A4 半步半步滑下来
keys = s.track("keys", sf("electric_piano"), "chords", at="E3", hi="A4", pan=.28)
keys.play("intro", "(F3 A3 C4) - - - | (F3 Bb3 D4) - - -")
a, b, c, d, e = "(F3 C4 A4)", "(C3 G3 G4)", "(D3 A3 C4 F4)", "(C3 G3 Bb3 Eb4)", "(C3 F3 A3 Eb4)"
walk = " | ".join(f"{k} [- {k}] {k} -" for k in ("(F3 Bb3 D4)", "(E3 G3 C#4)", "(F3 A3 C4)", "(D3 F3 B3)"))
keys.play("chorus", f"{a} - [- {a}] [- {b}] | - - {b} . | {c} - [- {c}] [- {d}] | - - {e} - | {walk} | (D3 F3 Bb3) - (E3 G3 Bb3) [- (C3 F3 A3)] | - - (C3 F3 A3) .")

drums = s.track("drums", kit("std"), "drums")
drums.play("intro", dict(hat="x.x.x.x."))
drums.play("chorus", dict(kick="x.....x.x.x...x. | ..x.....x.x.....", snare="....X.......X...", hat="x.x.x.x.x.x.x.x."))
