# 造音色（程序生成：python -m yue words，不要手改）

预设加覆盖：`synth("acid", cutoff=500, res=.6)`。从零造：`synth([{层}, {层}…], gain=-6)`，每层是一个字典；`play(…, cutoff=900)` 只改这一次。

```python
lead = synth([{"osc": "saw", "unison": 3, "detune": 9, "filter": {"type": "lp24", "cutoff": 900, "res": .3}, "env": {"a": .01, "d": .3, "s": .6, "r": .2},
               "modenv": {"to": "cutoff", "depth": 2, "d": .25}, "lfo": {"to": "pitch", "rate": 5, "depth": .15, "delay": .4}},
              {"osc": "sine", "semi": -12, "level": -6}], gain=-3)
```

信号走法：振荡器 → 环形调制 → 滤波器 → 推量 → 音量包络 → 声像，各层相加后再过整体参数。标“可走曲线”的可以写成 `[[秒, 值], …]`。
覆盖的写法：`cutoff=` 改所有层的滤波器；`L1__level=-3`（或给层起了 `name` 就写层名）只改那一层，两个下划线代替点号。

## 一层里可以写

- `name`（str） 层名，可代替 L0/L1 用在覆盖路径里
- `osc` = saw（见振荡器表） 振荡器
- `level` = 0.0（-96–24dB） 层电平，可走曲线
- `semi` = 0.0（-60–60半音） 移调
- `cents` = 0.0（-100–100音分） 微调
- `hz` = 0.0（0–20000Hz） >0 时固定频率，不跟音高（鼓用）
- `at` = 0.0（0–30s） 这一层晚多久进
- `pan` = 0.0（-1–1） 声像，可走曲线
- `drive` = 0.0（0–48dB） 波形整形推量，0=旁路
- `shape` = tanh（tanh|clip|fold|crush） 整形曲线（前三种带 ADAA 抗混叠）
- `env`（dict） 音量包络
- `filter`（dict 或 list） 滤波器，list=串联
- `modenv`（dict 或 list） 调制包络
- `lfo`（dict 或 list） 低频振荡器
- `ring`（dict） 环形调制

## 音量包络 `env`

- `a` = 0.003（0–60s） 起音
- `h` = 0.0（0–60s） 保持
- `d` = 0.2（0–60s） 衰减
- `s` = 1.0（0–1） 延音电平
- `r` = 0.08（0–60s） 松开后的释音
- `curve` = 4.0（0–12） 衰减/释音弯度：0 直线，4 自然指数，8 很陡
- `acurve` = 1.0（-8–8） 起音弯度：正=先快后慢，负=先慢后快
- `gate` = True（bool） False=打击式，一触发就走完 a+h+d，不理会音长
- `rel` = False（bool） True=a/h/d 的单位改成“音长的倍数”（做随段落长度伸缩的上升音效）

## 滤波器 `filter`

- `type` = lp24（lp12|lp24|hp|bp|notch|peak|comb|formant） 类型
- `cutoff` = 2000.0（10–22000Hz） 截止/中心频率（comb 为梳齿基频），可走曲线
- `res` = 0.1（0–1） 共振；comb 为反馈量，可走曲线
- `key` = 0.0（-2–2） 键跟踪：1=截止随音高等比移动，以 C4 为基准
- `vel` = 1.8（-8–8八度） 力度 0→1 时截止移动的八度数，以 0.7 为基准
- `bright` = 2.0（-8–8八度） Note.bright 每 1 移动的八度数
- `gain` = 6.0（-36–36dB） 仅 peak：提升/衰减量
- `vowel` = 0.0（0–4） 仅 formant：a=0 e=1 i=2 o=3 u=4，可插值，可走曲线
- `shift` = 0.0（-24–24半音） 仅 formant：声道大小，+3 偏女声，-3 偏男低

## 调制包络 `modenv`

`to` 可选：`pitch` 半音、`cutoff` 八度（第一级滤波器）、`amp` 0..1 颤音深度、`pan` -1..1、`pw` 脉宽 0..1、`pos` 波表/颗粒位置 0..1、`index` FM 指数倍率（1=翻倍）、`vowel` 元音 0..4、`sync` 硬同步比（加到 ratio 上）、`ring` 环形调制混合 0..1；其余同音量包络，另有 `depth` 深度。

## 低频振荡 `lfo`

- `to` = pitch（pitch|cutoff|amp|pan|pw|pos|index|vowel|sync|ring） 目标
- `rate` = 5.0（0.001–60Hz） 速率，可走曲线
- `depth` = 0.2（-96–96目标的单位） 深度，可走曲线
- `shape` = sine（sine|tri|saw|square|sh|drift） 波形；sh=采样保持，drift=平滑随机漂移
- `delay` = 0.0（0–30s） 延迟
- `fade` = 0.0（0–30s） 渐入
- `phase` = -1.0（-1–1周） 起始相位，-1=随机

## 环形调制 `ring`

- `ratio` = 1.5（0.01–32×音高） 调制频率比
- `hz` = 0.0（0–20000Hz） >0 时用固定频率
- `mix` = 1.0（0–1） 混合，可走曲线

## 振荡器 `osc`

齐奏类（正弦、锯齿、方波、三角、脉冲、齐奏锯齿、加法、波表、人声）都收：`unison` 齐奏声部数　`detune` 最外侧声部的失谐　`spread` 齐奏声部左右铺开　`ratios` 直接给各声部频率比，代替 unison/detune（金属簇、和音叠置）　`phase` 起始相位，-1=随机

- `sine` 正弦
- `saw` 锯齿
- `square` 方波
- `tri` 三角
- `pulse` 脉冲：`pw` 脉宽，可走曲线
- `supersaw` 齐奏锯齿
- `additive` 加法：谐波幅度表：`harm` 第 1,2,3… 谐波的振幅
- `wavetable` 波表扫描：`frames` 各帧：波形名 | 谐波幅度表 | 单周期 ndarray；`pos` 扫描位置，可走曲线
- `sync` 硬同步锯齿：`ratio` 从振荡器/主振荡器频率比，可走曲线
- `noise` 噪声：`color` 颜色
- `fm` FM 算子链：`ops` 算子表，见 FM 算子参数
- `pluck` Karplus-Strong 拨弦：`decay` C4 的 T60，每高八度缩到 0.7 倍；`damp` 高频阻尼：0 钢弦，0.5 尼龙，0.9 闷；`pos` 拨弦位置：0.05 靠琴码（尖），0.5 弦中（空）；`pick` 拨片硬度：0 指肚，1 硬拨片
- `modal` 模态：一组衰减正弦：`table` 模态表；给了 ratios 就忽略；`decays` 各模态相对衰减；`amps` 各模态振幅；`decay` 基频 T60（C4），每高八度缩到 0.7 倍；用 hz 时不缩放；`hard` 槌硬度：越大高模态越多
- `grain` 颗粒：`src` 颗粒素材；`root` 素材原始音高；`size` 颗粒长度；`density` 密度；`pos` 读取位置，可走曲线；`scan` 读取位置自动前进速度，1=原速；`jitter` 读取位置随机量；`scatter` 每颗随机音高范围；`dyn` 每颗随机音量范围
- `sample` 采样：`file` 素材；`root` 原始音高；`start` 起点；`end` 终点，0=到结尾；`slices` 等分段数；`slice` 播放第几段；`reverse` 反向；`loop` 循环区间（秒，相对素材开头）；`xfade` 循环接缝交叉淡化
- `formant` 人声元音：`vowel` 仅 formant：a=0 e=1 i=2 o=3 u=4，可插值，可走曲线；`shift` 仅 formant：声道大小，+3 偏女声，-3 偏男低；`tense` 声门紧张度：0 气声柔和，1 明亮

`fm` 的每个算子：`ratio` 频率比；`hz` >0 时用固定频率；`index` 作调制器=调制指数；作载波=振幅；`to` 调制哪个算子；-1=直接输出（载波）。只能指向号更小的算子；`fb` 自反馈；`vel` 指数随力度变化的程度；`key` 指数随音高升高而减小的程度，防止高音刺耳；另可写包络 a d s r。

## 整体参数

- `gain` = 0.0（-96–48dB） 整体电平（在预设校准之上加减）
- `width` = 1.0（0–2） 立体声宽度，0=单声道
- `glide`（0–5s） 连音（~）滑到新音高的时间；不写约 0.045 秒，0 = 当场跳到位，相位不断（芯片琶音）
- `mono` = False（bool） 单声部：新音切断旧音
- `master_drive` = 0.0（0–48dB） 各层混合后的 tanh 推量
- `vel_db` = 24.0（0–60dB） 力度 0→1 的响度跨度，0.7 为基准
- `bright` = 0.0（-4–4八度） 宏：整体明暗
- `tune` = 0.0（-48–48半音） 宏：整体移调（固定频率的鼓也动）
- `attack_x` = 1.0（0.01–100×） 宏：所有音量起音乘以
- `decay_x` = 1.0（0.01–100×） 宏：所有衰减乘以
- `release_x` = 1.0（0.01–100×） 宏：所有释音乘以

## 能随时间变的参数

写成 `at("A=400 A.end=6000")`。轨道的 `gain` `pan` `width` `send` 和总线的 `gain` 都能；效果里能的是：

- `E.gain`：db
- `E.pan`：pos
- `E.width`：width
- `E.mono_below`：freq
- `E.haas`：time　mix
- `E.eq`：lowcut　low_f　low_g　f1　g1　q1　f2　g2　q2　f3　g3　q3　f4　g4　q4　high_f　high_g　highcut
- `E.filter`：cutoff　res　drive　env　env_attack　env_release　lfo_rate　lfo_depth　mix
- `E.comp`：threshold　ratio　attack　release　knee　makeup　mix
- `E.duck`：depth　attack　release　shape
- `E.multiband`：split_low　split_high　low_thr　low_ratio　low_gain　mid_thr　mid_ratio　mid_gain　high_thr　high_ratio　high_gain　attack　release　mix
- `E.gate`：threshold　range　attack　release
- `E.expander`：threshold　ratio　range　attack　release
- `E.transient`：attack　sustain
- `E.deess`：freq　threshold　range
- `E.limiter`：gain
- `E.sat`：drive　tone　output　mix
- `E.exciter`：freq　drive　amount
- `E.bitcrush`：bits　rate　mix
- `E.ring`：freq　mix
- `E.lofi`：wow　flutter　noise　crackle　lowcut　highcut　drive　mix
- `E.tremolo`：rate　depth
- `E.autopan`：rate　depth
- `E.vibrato`：rate　depth　mix
- `E.chorus`：rate　depth　delay　width　mix
- `E.flanger`：rate　depth　delay　feedback　mix
- `E.phaser`：rate　center　depth　feedback　mix
- `E.delay`：time　feedback　lowcut　highcut　duck　width　mix
- `E.reverb`：lowcut　highcut　width　mix
- `E.reverse_reverb`：lowcut　highcut　width　mix
- `E.convolve`：lowcut　highcut　mix
- `E.freeze`：mix
- `E.granular`：grain　density　jitter　pitch　pitch_spread　spread　mix
- `E.stutter`：mix
- `E.trancegate`：attack　release　depth
- `E.reverse`：mix
- `E.pitchshift`：semis　mix
- `E.timestretch`：speed
- `E.vocoder`：hiss　mix

其余参数只收单个值，写了 `at(…)` 会报错。
