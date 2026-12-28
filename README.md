<p align="center">
  <img src="docs/img/banner.jpg" width="100%" alt="十个流派并排：每一条是一首曲子正在响的那一刻">
</p>

<h1 align="center">Smoother Pebble</h1>

<p align="center">
  给 agent 用的作曲工具。<br>
  你说想要什么音乐，它写谱；规则全过了，才交成品。
</p>

<p align="center">
  <sub>A composition tool for agents. Ask in plain words, get a score that has to pass every rule before it becomes sound.</sub>
</p>

<br>

> 给我一首睡前听的，两分钟，像下雨天坐在车里，不要鼓。

交回来一个文件夹：音频、MIDI、能打印的乐谱，和一张验收单。单子上写着你要了什么，它替你定了什么，哪些核对过，哪些得你自己听。

<br>

## 写成这样

```python
from yue import *

s = Song("小样", idiom="classical", key="C minor", tempo=96, meter="3/4", form="A:4")
s.chords("A", "i@2 iv7 | VII7@2 IIImaj7 | VImaj7@2 iiø7 | V7@2 V65")

s.track("melody", sf("church_organ"), "lead", at="C4").play("A",
    "[5 [6 5]] 3' [- 2'] | [4 [5 4]] 2' [- 1'] | [1' [2' 1']] 6' [- 5'] | [4' 3'] [2' 1'] 2'{trill}")
s.track("inner", sf("church_organ"), "chords", at="C3").play("A",
    "(3 1') - - | (4 2') - (5 7) | (3 1') - - | (2 #7) - (4 5)")
s.track("pedal", sf("church_organ"), "bass", at="C3").play("A",
    "1 - 4, | 7, - 3, | 6, - 2, | 5, #6, #7,")
```

## 印成这样

<p align="center">
  <img src="docs/img/score.png" width="820" alt="上面那段谱印出来的四小节管风琴乐谱">
</p>

数字是音阶里的第几个音，撇号高八度，方括号平分一拍，横线延长。声音也从这一份谱里来，乐谱和声音逐音对过账。

## 写错了，它会这样说

这段谱的第一稿有两种错：

```
[必须] 自然七级撞上属和弦的导音 → 这个音写 #7；真要自然七级就把和弦写成 v 或 bVII
      A 第 4 小节第 1 拍　inner 的 Bb3 撞 V7 里的 B

[必须] 管风琴踏板越界 → 高的音改到手键盘
      A 第 1 小节第 3 拍　pedal 的 F1 超出踏板 C2–G4
```

哪一小节、哪一拍、为什么、怎么改。和声、对位、曲式、节奏、配器、混音，四百多条规则按流派分开适用，每条都带着该抓的坏例和不该抓的好例。

想破格也行，写一句音乐上的理由，它会原样印在验收单上。

<br>

## 开始

需要 Python 3.11–3.13。全部在本机算，不联网，不用显卡。

```
git clone https://github.com/Beatrice-III/smoother-pebble
```

然后对你的 agent 说：

> 读 AGENTS.md，给我写一首……

<br>

## 十五首例子

顶上那条横幅，就是其中十首正在响的样子。

<table align="center">
  <tr>
    <td align="center" width="20%"><a href="examples/baroque.py">巴洛克</a></td>
    <td align="center" width="20%"><a href="examples/waltz.py">圆舞曲</a></td>
    <td align="center" width="20%"><a href="examples/ragtime.py">拉格泰姆</a></td>
    <td align="center" width="20%"><a href="examples/big_band.py">大乐队摇摆</a></td>
    <td align="center" width="20%"><a href="examples/cafe.py">爵士三重奏</a></td>
  </tr>
  <tr>
    <td align="center"><a href="examples/chiptune.py">八位机</a></td>
    <td align="center"><a href="examples/synthwave.py">合成器浪潮</a></td>
    <td align="center"><a href="examples/dance.py">电子舞曲</a></td>
    <td align="center"><a href="examples/lofi.py">Lo-fi</a></td>
    <td align="center"><a href="examples/rain_ride.py">氛围</a></td>
  </tr>
  <tr>
    <td align="center"><a href="examples/wuxia.py">武侠</a></td>
    <td align="center"><a href="examples/ferry.py">国风</a></td>
    <td align="center"><a href="examples/epic.py">史诗</a></td>
    <td align="center"><a href="examples/seven.py">七拍追逐</a></td>
    <td align="center"><a href="examples/leave_you.py">带歌词的流行</a></td>
  </tr>
</table>

装好以后（步骤在 AGENTS.md 开头）：

```
python -m yue build examples/baroque.py
```

一两分钟，去 `outputs/巴洛克/` 里听。

<br>

## 它听不见

写谱的 agent 没有耳朵，规则也没有。这几件事只能靠你：

- **好不好听。** 它只能量那一句出现了几遍、有没有被伴奏盖住。
- **像不像哪首现成的曲子。** 它没有曲库可比。
- **替身像不像本尊。** 有些乐器找不到能用的录音，拿近似的顶替，比如曲笛用的是长笛。验收单会写明是哪几件。

<br>

## 里面有什么

<table>
  <tr><td><a href="AGENTS.md"><code>AGENTS.md</code></a></td><td>agent 从这里读起</td></tr>
  <tr><td><a href="docs"><code>docs/</code></a></td><td>写法、步骤、怎么写得好，以及全部名字与规则</td></tr>
  <tr><td><a href="knowledge"><code>knowledge/</code></a></td><td>一千七百多条乐理与做法，多数带能直接用的写法</td></tr>
  <tr><td><a href="examples"><code>examples/</code></a></td><td>十五首例子，各带当初的要求</td></tr>
  <tr><td><a href="yue"><code>yue/</code></a></td><td>程序，和二百多种乐器的声音</td></tr>
  <tr><td><a href="scripts"><code>scripts/</code></a></td><td>从原始录音做音色</td></tr>
  <tr><td><a href="tests"><code>tests/</code></a></td><td>测试</td></tr>
</table>

代码用 MIT 许可。乐器声一部分是真人演奏的录音，一部分取自 GeneralUser GS 音色库；谁录的、什么许可、哪些要署名，都在[声音来源](yue/assets/声音来源.md)里。用到萨克斯的曲子公开发布时需要署名，验收单会把那句话印好。

<br>

<p align="center">
  <sub>名字取自相传是牛顿说的那段话：自己像个在海边玩耍的孩子，<br>
  不时捡到一颗更光滑的石子，而真理的大海在眼前，还没有人看过。</sub>
</p>
