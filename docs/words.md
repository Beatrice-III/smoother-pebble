# 词表（程序生成：python -m yue words，不要手改）

名字写错会报错并给出最接近的。要看某一项的全文：`python -m yue find 名字`。

## 语汇 `Song(idiom="…")`

必填。它决定适用的规则、母带链、响度、阈值和人性化。

`classical` 古典　`counterpoint` 复调　`romantic` 浪漫派　`modal` 调式、民歌　`chinese` 中国民族　`jazz` 爵士　`blues` 布鲁斯　`pop` 流行　`electronic` 电子舞曲　`hiphop` 嘻哈　`film` 影视配乐　`minimal` 简约　`ambient` 氛围　`atonal` 无调性　`raga` 印度拉格　`maqam` 木卡姆　`gamelan` 甘美兰　`african` 非洲　`latin` 拉丁　`japanese` 日本传统

## 演奏法与装饰 `{名字 参数}`、`art="名字 参数"`

参数按次序写，省略用默认；也认中文别名，如 {轮指}。

- `stacc`（ratio=0.5[0.05–0.9]） 断奏：只响记谱时值的一半
- `staccatissimo`（ratio=0.25[0.03–0.6]） 极短断奏，略重
- `tenuto`（ratio=1[0.8–1.1]） 保持满时值并略加重
- `portato`（ratio=0.78[0.5–0.95]） 软断：每音轻推一下、稍分开
- `detache`（ratio=0.97[0.7–1]） 分弓：每音一弓，几乎不断，起音清楚
- `spiccato`（ratio=0.35[0.1–0.6]） 跳弓：弓弹离弦，短而有余音；再快（每秒 8 音以上）写 sautille
- `sautille`（ratio=0.55[0.3–0.8]） 快跳弓：弓杆自己跳、弓毛几乎不离弦，适合每秒 8 音以上的快速同弓
- `martele`（ratio=0.6[0.3–0.9]） 顿弓：咬弦重起，音后停顿
- `let_ring`（beats=4[0.25–64拍]） 不止音，任其自然衰减
- `choke`（ms=90[10–1000ms]） 敲后捂住（镲片、弦）
- `legato` 与下一音相连（等于 SNote.slur=True）
- `glide`（frac=0.35[0.02–1]） 滑到下一音（等于 SNote.glide=True）；键盘/音板/管风琴自动改成历音跑过去
- `accent`（db=3[0.5–12dB]） 重音：力度加强，头部突出
- `marcato`（db=5[1–14dB]，ratio=0.75[0.3–1]） 强重音并略断
- `sfz`（db=7[1–18dB]，ms=180[20–1000ms]） 突强后落回原力度（衰减乐器上就是重重一击）
- `fp`（db=10[2–24dB]，ms=120[20–1000ms]） 强起立刻变弱并保持弱（钢琴等衰减乐器上只有强起，后面的弱由后面的音来奏）
- `swell`（db=8[1–30dB]，peak=0.6[0.05–0.95]） 一个音内先强后弱
- `cresc`（db=8[0.5–40dB]） 音内渐强到原力度
- `dim`（db=8[0.5–40dB]） 音内从原力度渐弱
- `ghost`（scale=0.35[0.05–0.8]） 几乎听不见的填充音
- `mute`（kind=auto，amount=1[0.1–1]） 弱音器：铜管直式更尖更薄、杯式才变柔；弓弦夹码变暗变柔；弹拨与鼓是用手或布闷住
- `harmonic`（partial=2[2–8]） 泛音：写的是按弦（或空弦）的音，响的是它的第几泛音；人工四度泛音写 4；清而弱
- `palm`（amount=1[0.1–1]） 手掌闷音：暗、快衰减
- `pizz`（amount=1[0.1–1]） 弓弦乐器改用手指拨，约半秒衰尽
- `snap_pizz`（amount=1[0.1–1]） 拨弦打到指板，带啪声
- `col_legno`（amount=1[0.1–1]） 弓杆敲弦，干而短
- `sul_pont`（amount=1[0.1–1]） 近马：刺、泛音多
- `sul_tasto`（amount=1[0.1–1]） 近指板：柔而空
- `dead`（amount=1[0.1–1]） 只有击打声没有音高感
- `slap`（amount=1[0.1–1]） 拇指击弦，亮而冲
- `pop`（amount=1[0.1–1]） 贝斯拍勾弦的“勾”：手指勾起弦弹回，最亮最短
- `slap_tongue`（amount=1[0.1–1]） 舌头吸住哨片猛地弹开，短促带一声“啪”，像拨弦；低音区最清楚
- `una_corda`（amount=1[0.1–1]） 钢琴左踏板：暗而软
- `pdlt`（amount=1[0.1–1]） 竖琴近共鸣板拨：干、硬、像吉他
- `hard_mallet`（amount=1[0.1–1]） 硬槌：起音清、泛音多
- `soft_mallet`（amount=1[0.1–1]） 软槌：起音糊、只剩基音
- `breathy`（amount=1[0.1–1]） 气声：软、暗、气息多
- `string`（n=1[1–7]） 指定在哪一根弦上奏：同一个音放到低一根的弦上，把位高、弦粗，声音更厚更暗；谱上印 sul G、内弦
- `falsetto`（amount=1[0.1–1]） 假声：清、弱、泛音少，起音带一点翻上来
- `growl`（rate=32[15–80Hz]，db=6[1–15dB]） 喉音咆哮：快速幅度粗糙＋变亮
- `flutter`（rate=27[20–50Hz]，db=9[2–20dB]） 花舌：R 音打舌造成的快速断续
- `reverse`（db=40[10–60dB]） 反向包络：从无声涨到最响再切断（音频处理效果，什么音源都行）
- `trill`（semi=None[0.5–3半音]，rate=13[4–24音/秒]，start=main） 与上邻音快速交替；略由慢到快。巴洛克与古典前期从上邻音起（start=upper）
- `finger_tremolo`（semi=4[3–12半音]，rate=12[4–20音/秒]） 两个相隔三度以上的音快速交替（弓弦同弦最多四半音左右，键盘可到八度）
- `mordent_up`（semi=None[-12–12半音]，ms=65[25–200ms]） 本音–上邻–本音
- `mordent_down`（semi=None[-12–12半音]，ms=65[25–200ms]） 本音–下邻–本音
- `turn_up`（ms=85[30–300ms]） 上邻–本音–下邻–本音
- `turn_down`（ms=85[30–300ms]） 下邻–本音–上邻–本音
- `grace`（semi=None[-24–24半音]，ms=55[15–200ms]） 短倚音：抢在拍前，主音仍落在拍上（笛箫叠音=上邻，打音=下邻）
- `zengyin`（semi=None[-12–12半音]，ms=70[25–200ms]） 音快结束时带出一个很短很轻的邻音（笛子赠音）
- `appoggiatura`（semi=None[-12–12半音]，frac=None[0.1–0.8]） 长倚音：落在拍上、占去主音一部分、比主音重
- `hammer`（semi=-2[-12–-0.5半音]，frac=0.25[0.03–0.8]） 击弦：先弹低音，左手锤上主音
- `pull`（semi=2[0.5–12半音]，frac=0.25[0.03–0.8]） 勾弦：先弹高音，左手勾出主音
- `tap`（semi=12[1–24半音]，frac=0.33[0.05–0.8]） 右手点高音再勾回主音
- `flam`（ms=28[8–80ms]） 主击前一个轻击
- `drag`（ms=32[12–80ms]） 主击前两个轻击
- `tremolo`（rate=None[2–32次/秒]，db=7[1–24dB]） 同音快速反复：弹拨/键盘/打击重新起音；弓弦、管、合成用音内起伏
- `chan`（rate=13[6–24次/秒]，db=8[2–20dB]） 弓尖快速来回：每弓强弱不一
- `roll`（rate=16[6–40击/秒]，shape=flat） 双手交替密击填满时值
- `buzz`（rate=32[20–50击/秒]） 压滚：槌在鼓皮上自由弹跳成嘶声
- `lunzhi`（rate=12[5–24音/秒]） 轮指：五指依次弹出，每五音一轮、大指略重
- `yaozhi`（rate=15[6–28音/秒]） 古筝摇指：大指来回托劈，一重一轻，开头略疏、随即变密
- `ratchet`（n=4[2–32次]，shape=flat，gate=0.8[0.1–1]） 把一个音等分成 n 个重复（trap 踩镲、模块合成器）
- `stutter`（n=6[2–32次]，accel=1.5[0.25–4]，gate=0.6[0.1–1]） 间隔逐渐变密（或变疏）的重复，切得干脆
- `hua`（semi=-12[-48–48半音]，ms=320[40–3000ms]，mode=key） 刮奏/历音：拍前按音阶一路跑进主音，渐快渐强
- `rip`（ms=260[60–1500ms]，k=12[8–16]） 铜管上冲：沿同一泛音列（不是音阶）一口气冲进主音，圆号最典型
- `arp`（dir=up，ms=55[5–500ms]，early=0[0–1]） 和弦由低到高（或反向）依次弹出，各音一直保持
- `strum`（dir=down，ms=38[3–400ms]，tilt=0.25[0–0.8]） 扫弦：整个和弦在给定毫秒内扫过；down 低到高，up 高到低且更亮
- `rake`（n=3[1–6弦]，ms=22[8–80ms]） 先扫过几根闷住的低弦，再到主音
- `slide_in`（semi=-2[-24–24半音]，ms=110[10–2000ms]） 从别处滑入主音
- `zhu`（semi=2[0.25–12半音]，ms=140[10–2000ms]） 从上方滑下到主音（古琴“注”、铜管 plop）
- `scoop`（semi=1[0.1–5半音]，ms=130[20–800ms]） 起音偏低、先停一下再兜上来
- `fall`（semi=5[0.5–24半音]，ms=260[30–2000ms]） 音尾向下坠并消失
- `doit`（semi=5[0.5–24半音]，ms=260[30–2000ms]） 音尾向上甩并消失
- `bend`（pts=None[-24–24]） 推弦/任意弯音曲线：bend(2) 或 bend(0,0, .3,2, .7,2, 1,0)；默认 2
- `prebend`（semi=2[0.25–12半音]） 先推好再弹：全程保持高出的音高
- `release_bend`（semi=2[0.25–12半音]，at=0.35[0–0.9]） 从推高的音放回主音
- `meend`（semi=-4[-24–24半音]，frac=0.6[0.1–1]） 长而慢的滑音，路上的音都听得见
- `vib`（rate=None[1–12Hz]，depth=None[1–200cents]，delay=None[0–8s]，side=auto） 揉弦/颤音：延迟后逐渐张开
- `breath` 这个音之后换一口气（弓弦是抬弓）：末尾让出一点时间，下一音重新起奏、算新的一句；谱上印换气号。小节线上的分句写 || 就行
- `novib` 禁止默认颤音
- `shake`（semi=1.5[0.5–5半音]，rate=6[3–10Hz]） 铜管 shake：主音与上方之间的宽而快的抖动
- `gamak`（semi=None[-5–5半音]，rate=4.5[1.5–9Hz]） 主音与邻音之间大幅来回摇，越摇越稳（印度 gamak、戏曲擞音）；一触即过的 kan 是倚音，写 grace
- `yin`（rate=4.5[2–8Hz]，depth=35[5–100cents]） 古琴吟：小幅摇动，渐弱渐收
- `nao`（rate=2.8[1–6Hz]，depth=85[20–250cents]） 古琴猱：大幅、偏慢、苍劲，主要向上方
- `cry`（semi=1.2[0.2–4半音]，amount=1[0.1–2]） 哭腔：音头翻一下掉下来，尾部抽动下坠并变弱

## 律动 `feel="…"`

写在 `Song(feel=)`；只换几小节写 `s.feel(位置, …)`；某一轨要和大家不一样才写在轨上。都没写的小节，全体跟鼓型自带的，没有鼓型就跟织体的。

- `straight` 平直，仅基本表情
- `mechanical` 完全机械：关掉一切人性化
- `swing_light` 轻摇摆，约 57%
- `swing_medium` 标准三连音摇摆 2:1（66.7%）
- `swing_hard` 附点式硬摇摆 3:1
- `swing_auto` 摇摆比随速度变：短音守住约 0.1 秒，150 bpm 以下 3:1，200 bpm 2:1，300 bpm 平均
- `shuffle` 布鲁斯 shuffle：2:1，长短分明，正拍重
- `laidback` 整体拖后：鼓底稳住，旋律最拖；另带十六分轻摇（1.15:1，约 53%），要平直写 laidback,swing=1
- `dilla` 醉步：踩镲平直、底鼓摇摆且拖、军鼓抢，几种时间叠在一起
- `push` 整体抢前，紧张向前
- `funk16` 十六分放克：微摇（54%）、第一拍最重
- `bossa` 波萨诺瓦：柔而平，正拍稳、拍后的音略抢
- `samba` 桑巴：每拍第三、四个十六分提前，第四个重
- `reggae` 雷鬼（按 130–170 计数）：切音所在的 2、4 拍重，八分轻摇约 57%，贝斯拖后
- `trap` 陷阱：网格近乎死准，靠踩镲力度与 ratchet
- `house` 浩室：四踩稳，十六分约 53% 摇，反拍踩镲突出
- `techno` 铁克诺：几乎机械
- `dnb` 鼓打贝斯：略抢，微摇
- `waltz_viennese` 维也纳圆舞曲：第二拍抢约 9% 拍，拍子里的音按比例挤紧、放宽，第一拍重；用于 3/4
- `tango` 探戈：正拍咬实，拍前十六分（arrastre）略抢
- `march` 进行曲：一三重，短音干净
- `rubato` 自由速度：全曲随同一条松紧曲线前后移动约 ±0.1 秒，各轨始终对齐；要指定在哪里放慢，用 Song.tempo 写速度曲线

## 乐器 `sf("名字")`

中文名和别名也认。音域为实音；“录”= 真录音；“替”= 音源里没有这件，用近似音色顶替；没标的是旧音色库里的采样。最佳音区、空弦、注意事项用 find 查。

- 键盘：`acoustic_grand_piano` 钢琴 A0–C8 录　`bright_piano` 明亮钢琴 A0–C8 替录　`electric_grand_piano` 电三角钢琴 A0–C8　`honky_tonk_piano` 酒吧钢琴 A0–C8　`electric_piano` 电钢琴 E1–G7 录　`fm_electric_piano` FM电钢琴 E1–G7　`clavinet` 电击弦古钢琴 E1–E6　`upright_piano` 立式钢琴 A0–C8 替录
- 羽管键琴：`harpsichord` 羽管键琴 F1–F6
- 音板与音棒：`celesta` 钢片琴 C4–C8　`glockenspiel` 钟琴 G5–C8 录　`music_box` 八音盒 C4–G7　`vibraphone` 颤音琴 F3–F6 录　`marimba` 马林巴 C2–C7 录　`xylophone` 木琴 F4–C8 录　`tubular_bells` 管钟 C4–F5 录　`dulcimer` 锤击扬琴 C3–E6　`kalimba` 拇指琴 C4–E6 录　`tinkle_bell` 碰铃 C4–C7　`steel_drums` 钢鼓 C4–F6　`church_bells` 教堂钟 C3–C6　`cimbalom` 匈牙利大扬琴 C2–A6 替　`hand_chimes` 手钟 C4–C7 录　`wine_glasses` 玻璃杯 Bb4–G6 录　`yangqin` 扬琴 G2–A6 替录　`saron` 萨隆 A4–C6 替录　`demung` 德蒙 A3–C5 替录　`peking` 佩金 A5–C7 替录　`slenthem` 斯伦腾 A2–C4 替录　`bonang` 博南 C4–D6 替　`bonang_panerus` 高音博南 C5–D7 替　`gender` 根德 A2–E5 替录　`gender_panerus` 高音根德 A3–E6 替录　`gambang` 甘邦 A2–G6 替录　`kenong` 克农 A3–D5 替　`kempul` 肯普尔 A2–E4 替　`gong_ageng` 大吊锣 E1–C2 替　`mbira` 姆比拉 G2–B4 替录　`balafon` 巴拉风 C3–C6 录
- 管风琴类：`drawbar_organ` 拉杆风琴 C2–C7　`percussive_organ` 打击风琴 C2–C7　`rock_organ` 摇滚风琴 C2–C7　`church_organ` 管风琴 C1–C8
- 簧风琴类：`reed_organ` 簧风琴 F1–F6　`accordion` 手风琴 F2–A6　`harmonica` 口琴 C4–C7 录　`bandoneon` 班多钮 C2–A6　`bagpipe` 苏格兰风笛 Ab4–Bb5　`sheng` 笙 G3–F#6 替　`zhongyin_sheng` 中音笙 C3–C6 替　`sho` 雅乐笙 A4–F#6 替
- 拨弦：`nylon_guitar` 古典吉他 E2–C6　`steel_guitar` 民谣吉他 E2–D6　`jazz_guitar` 爵士吉他 E2–D6 录　`clean_guitar` 清音电吉他 E2–E6 录　`muted_guitar` 闷音吉他 E2–A5　`overdriven_guitar` 过载吉他 E2–E6 录　`distortion_guitar` 失真吉他 E2–E6 录　`guitar_harmonics` 吉他泛音 E3–C7　`pizzicato_strings` 拨奏弦乐 E1–C7 录　`harp` 竖琴 B0–Ab7 录　`sitar` 西塔尔 C2–C6　`banjo` 班卓琴 C3–D6　`shamisen` 三味线 D3–C6　`koto` 日本筝 G2–G6　`mandolin` 曼陀林 G3–A6　`ukulele` 尤克里里 C4–A5　`twelve_string_guitar` 十二弦吉他 E2–D6　`lap_steel` 夏威夷吉他 E2–E6　`taisho_koto` 大正琴 G3–G5　`pipa` 琵琶 A2–E6 替　`liuqin` 柳琴 G3–E7 替　`zhongruan` 中阮 G2–A5 替　`daruan` 大阮 D2–E5 替　`xiaoruan` 小阮 G3–G6 替　`sanxian` 三弦 G2–G5 替　`guqin` 古琴 C2–D6 替　`guzheng` 古筝 D2–D6 替录　`konghou` 箜篌 D1–E7 替录　`sarod` 萨罗德琴 C2–C5 替　`tanpura` 坦布拉 C2–C4 替　`oud` 乌德琴 C2–F5 替　`qanun` 卡农琴 A2–E6 替录　`kora` 科拉琴 F2–A5 替录
- 低音拨弦：`acoustic_bass` 原声贝斯 E1–G4 录　`fingered_bass` 电贝斯 E1–G4 录　`picked_bass` 拨片贝斯 E1–G4　`fretless_bass` 无品贝斯 E1–G4　`slap_bass_1` 拍弦贝斯 E1–G4　`slap_bass_2` 勾弦贝斯 E1–G4　`synth_bass_1` 合成贝斯 C1–G4　`synth_bass_2` 合成贝斯二 C1–G4
- 拉弦：`violin` 小提琴 G3–A7 录　`viola` 中提琴 C3–E6 替录　`cello` 大提琴 C2–C6 录　`contrabass` 低音提琴 E1–G4 录　`tremolo_strings` 震音弦乐 E1–C7 录　`string_ensemble` 弦乐群 E1–E7 录　`slow_strings` 慢起弦乐 E1–E7 录　`fiddle` 民间小提琴 G3–C7 录　`violin_section` 小提琴组 G3–E7 录　`viola_section` 中提琴组 C3–E6 录　`cello_section` 大提琴组 C2–C6 录　`bass_section` 低音提琴组 E1–G4 替录　`full_orchestra` 管弦乐队 E1–E7　`erhu` 二胡 D4–A6 录　`gaohu` 高胡 G4–D7 替录　`zhonghu` 中胡 G3–D6 替录　`banhu` 板胡 D5–E7 替录　`jinghu` 京胡 G4–A6 替录　`gehu` 革胡 C2–C6 替录　`matouqin` 马头琴 F3–Eb6 替录　`sarangi` 萨朗吉 G2–C6 替　`rebab` 列巴布 C3–D5 替
- 定音鼓：`timpani` 定音鼓 D2–C4 录
- 合成：`synth_strings_1` 合成弦乐 E1–E7　`synth_strings_2` 合成弦乐二 E1–E7　`synth_voice` 合成人声 F2–E6　`synth_brass_1` 合成铜管 C2–E6　`synth_brass_2` 合成铜管二 C2–E6　`square_lead` 方波主音 C2–E7　`saw_lead` 锯齿主音 C2–E7　`calliope_lead` 汽笛主音 C3–E7　`chiff_lead` 气头主音 C3–E7　`charang_lead` 失真主音 C2–C7　`voice_lead` 人声主音 C3–G6　`fifths_lead` 五度主音 C2–G6　`bass_and_lead` 低音加主音 E1–G6　`new_age_pad` 新世纪铺底 C2–C7　`warm_pad` 温暖铺底 C2–C7　`polysynth_pad` 复音铺底 C2–C7　`choir_pad` 合唱铺底 F2–E6　`bowed_pad` 擦奏铺底 C2–C7　`metallic_pad` 金属铺底 C2–C7　`halo_pad` 光环铺底 C2–C7　`sweep_pad` 扫频铺底 C2–C7　`rain_fx` 雨滴音效 C2–C7　`soundtrack_fx` 配乐音效 C2–C7　`crystal_fx` 水晶音效 C3–E7　`atmosphere_fx` 氛围音效 C2–C7　`brightness_fx` 明亮音效 C2–C7　`goblins_fx` 妖精音效 C2–C7　`echoes_fx` 回声音效 C2–C7　`sci_fi_fx` 科幻音效 C2–C7　`guitar_fret_noise` 擦弦声 C3–C5　`breath_noise` 气息声 C3–C5　`seashore` 海浪声 C3–C5　`bird_tweet` 鸟鸣声 C3–C6　`telephone_ring` 电话铃 C3–C6　`helicopter` 直升机声 C3–C5　`applause` 掌声 C3–C5　`gunshot` 枪声 C3–C5
- 合唱：`choir_aahs` 合唱啊 E2–C6　`voice_oohs` 合唱呜 E2–C6　`choir_soprano` 合唱女高 C4–A5　`choir_alto` 合唱女低 G3–D5　`choir_tenor` 合唱男高 C3–G4　`choir_bass` 合唱男低 F2–C4　`choir_child` 童声合唱 A3–G5
- 打击：`orchestra_hit` 乐队齐击 C2–C6　`agogo` 阿哥哥铃 C4–C6　`woodblock` 木块 C3–C6　`taiko` 太鼓 C2–C5　`melodic_tom` 旋律嗵鼓 C2–C5　`synth_drum` 合成鼓 C2–C5　`reverse_cymbal` 反向镲 C3–C5　`tabla` 塔布拉 C2–C5 替
- 铜管：`trumpet` 小号 E3–C6 录　`trombone` 长号 E2–D5 录　`tuba` 大号 D1–F4 录　`muted_trumpet` 弱音小号 E3–Bb5 录　`french_horn` 圆号 B1–F5 录　`brass_section` 铜管群 C2–D6　`flugelhorn` 夫吕号 E3–Bb5 替录　`cornet` 短号 E3–C6 替录　`bass_trombone` 低音长号 C1–Bb4 替录　`euphonium` 上低音号 E2–C5 替录
- 吹管：`soprano_sax` 高音萨克斯 Ab3–E6 录　`alto_sax` 中音萨克斯 C#3–A5 录　`tenor_sax` 次中音萨克斯 Ab2–E5 录　`baritone_sax` 上低音萨克斯 C2–A4 录　`oboe` 双簧管 Bb3–A6 录　`english_horn` 英国管 E3–C6 替录　`bassoon` 大管 Bb1–Eb5 录　`clarinet` 单簧管 D3–Bb6 录　`piccolo` 短笛 D5–C8 录　`flute` 长笛 C4–D7 录　`recorder` 竖笛 C4–D7 录　`pan_flute` 排箫 C4–C7　`blown_bottle` 吹瓶 C3–C6　`shakuhachi` 尺八 D4–D6　`whistle` 口哨 G4–G7　`ocarina` 陶笛 A4–F6　`shanai` 沙奈 Bb3–C6　`tin_whistle` 爱尔兰哨笛 D5–D7　`woodwind_choir` 木管群 Bb1–C7　`alto_flute` 中音长笛 G3–G6 替录　`bass_flute` 低音长笛 C3–C6 替录　`bass_clarinet` 低音单簧管 Bb1–F5 替录　`eb_clarinet` 降E调单簧管 G3–C7 替录　`contrabassoon` 低音大管 Bb0–D4 替录　`dizi` 曲笛 A4–B6 替录　`bangdi` 梆笛 D5–E7 替录　`xindi` 新笛 G4–C7 替录　`xiao` 洞箫 D4–E6 替录　`xun` 埙 G3–G5 替　`suona` 唢呐 A4–B6 替　`alto_suona` 中音唢呐 D4–E6 替　`guanzi` 管子 A3–B5 替　`hulusi` 葫芦丝 E4–A5 替录　`hichiriki` 筚篥 G4–A5 替　`ryuteki` 龙笛 D5–D7 替录　`bansuri` 班苏里 B3–B5 替录　`ney` 奈伊 A3–G6 替　`duduk` 杜杜克 F#3–A4 替　`suling` 苏灵 C5–C7 替录
- 独唱：`soprano_voice` 女高音 C4–C6 替　`mezzo_voice` 女中音 A3–A5 替　`contralto_voice` 女低音 F3–F5 替　`tenor_voice` 男高音 C3–C5 替　`baritone_voice` 男中音 G2–G4 替　`bass_voice` 男低音 E2–E4 替　`child_voice` 童声 A3–F5 替　`pop_female` 流行女声 F3–E5 替　`pop_male` 流行男声 A2–B4 替

## 合成音色 `synth("名字")`

- `kick_808` 808 底鼓：长而圆的正弦尾巴，嘻哈/陷阱/电子流行；稳态约 49 Hz（G1），配别的调用 tune
- `kick_909` 909 底鼓：紧实有冲击，house/disco；稳态约 51 Hz（近 G#1）
- `kick_techno` 硬底鼓：过载、短尾、带低频滚动，techno/硬派电子；稳态约 47 Hz（近 F#1）
- `kick_acoustic_ish` 近似真鼓的底鼓：鼓皮共振 + 毛毡槌头，流行/摇滚/影视
- `snare_808` 808 军鼓：两个音头 + 高通噪声，干净偏薄
- `snare_909` 909 军鼓：厚身 + 脆响沙带，house/流行
- `snare_acoustic` 近似真鼓的军鼓：鼓腔模态 + 沙带余响，摇滚/流行
- `clap` 拍手：三次错落击掌 + 空间尾音
- `hat_closed` 闭镲：短而脆（六方波比例同 808，整体高八度）
- `hat_open` 开镲：嘶声拖尾 0.35 秒
- `ride` 叮叮镲：清楚的槌点 + 长金属尾音
- `crash` 碎镲：段落重音，2.5 秒铺开
- `rim` 鼓边：短木质敲击，拉丁/慢歌
- `tom` 通鼓：跟音高走，高中低音 48/45/41
- `shaker` 沙锤：柔起柔收的沙声
- `cowbell` 808 牛铃：540 与 800 Hz 两个方波
- `perc_wood` 木鱼/木块：跟音高走
- `sub` 纯低音：正弦加一点二三次谐波，小音箱也听得见
- `acid` 303 酸性贝斯：共振低通 + 滤波包络，重音靠力度，滑音靠 tie
- `reese` Reese：失谐锯齿缓慢拍频，DnB/暗色电子
- `fm_bass` FM 贝斯：硬弹拨头 + 圆尾，80 年代流行/放克
- `pluck_bass` 拨弦贝斯：弦体 + 低频支撑，接近指弹电贝斯
- `808_bass` 可滑音的 808 长贝斯：tie 连音就滑，陷阱/drill
- `wobble` 摇摆贝斯：LFO 推滤波，lfo.rate 设成拍速（140 BPM 八分三连=7 Hz）
- `lead_saw` 锯齿主音：双锯齿微失谐，延迟颤音
- `lead_square` 方波主音：空心木管感，芯片/合成流行
- `lead_fm` FM 主音：带铜管咬劲，力度越大越亮
- `supersaw` 超级锯齿：七声部大和弦，trance/EDM 副歌
- `pluck` 合成拨奏：滤波包络快收，琶音/house 和弦
- `bell` 钟：非谐泛音，长余韵
- `ep_fm` FM 电钢琴：琴体 + 音叉叮声，力度越大越咬，慢速声像摆动
- `organ` 拉杆风琴：16' 8' 5⅓' 为主的厚配比，加打击音，旋转音箱轻晃
- `glass` 玻璃琴：柔起音、清澈长音
- `marimba` 马林巴：木条 + 共鸣筒，软槌
- `kalimba` 拇指琴：簧片基音 + 指甲拨片杂音
- `music_box` 八音盒：高而细的簧片，长余音
- `koto_ks` 筝/日本筝：靠码硬拨，音头微微下滑
- `guitar_ks` 尼龙弦吉他：指弹，琴箱共鸣
- `harp_ks` 竖琴：弦中软拨，任其延响
- `pad_warm` 暖垫：模拟味失谐锯齿，低通缓开
- `pad_air` 空气垫：气声噪声 + 轻薄高频，氛围/片头
- `pad_strings` 合成弦乐：齐奏弦群感，延迟颤音
- `pad_dark` 暗垫：闷而沉，悬疑/夜景
- `choir_aah` 人声“啊”合唱：vowel 可改 a e i o u 或走曲线
- `drone` 持续低鸣：根音五度八度缓慢蠕动
- `shimmer` 闪光垫：高八度泛音各自闪烁
- `riser` 上升推进：音长=推进时长，结尾落在下一段第一拍
- `downer` 下坠：音长=下坠时长
- `impact` 重击：低频爆点 + 碎屑，2.5 秒尾巴
- `sweep` 扫频：噪声在音长内扫上再扫下
- `noise_hit` 噪声一击：短促白噪拍点，电子段落点缀
- `rain` 雨：底噪沙沙 + 随机雨滴
- `wind` 风：带通噪声缓慢起伏
- `vinyl` 黑胶底噪：低频隆声 + 零星爆豆
- `sub_drop` 低频下坠：段落落点压下去，音长=下坠时长

## 鼓组 `kit("名字")`

`brush` 是鼓刷原样，`jazz` 小而响、镲有鼓槌的点，`std` 干而紧，`room` 大屋子，`power` 更低更重。另可 `kit("std", mix={"hat": -3}, snare="snare_909")`，`kit("std", font="gu")` 用旧音色库。

真录音：std room power jazz brush　采样：electronic orchestra dance　合成：808 909 techno acoustic_synth

## 鼓件

标“录”的是真录音：架子鼓的件只在上面几套真录音的鼓组里，手持打击、锣、大鼓在哪套鼓组里都是真的。`{mute}` 捂着打，`{roll}` 在 tambourine、triangle、crash、suscymbal 上换成真的滚奏录音，`suscymbal` 写多长就滚多长、音尾到顶。

`kick` 底鼓 录　`kick2` 原声底鼓 录　`kick808` 808底鼓　`kick909` 909底鼓　`snare` 军鼓 录　`snare2` 电子军鼓 录　`snare808` 808军鼓　`snare909` 909军鼓　`rim` 鼓边 录　`clap` 拍手 录　`snap` 响指　`brush_sweep` 鼓刷扫 录　`brush_tap` 鼓刷点 录　`hat` 闭镲 录　`pedalhat` 脚踩镲 录　`openhat` 开镲 录　`ride` 叮叮镲 录　`ridebell` 镲帽 录　`ride2` 第二叮叮镲 录　`crash` 吊镲 录　`crash2` 第二吊镲 录　`splash` 水镲 录　`china` 中国镲 录　`tom1` 高嗵 录　`tom2` 中嗵 录　`tom3` 低嗵 录　`floor` 落地嗵 录　`tambourine` 铃鼓 录　`cowbell` 牛铃 录　`mambo_bell` 曼波铃 录　`cha_bell` 恰恰铃 录　`vibraslap` 颤击器　`bongo_hi` 高邦戈 录　`bongo_lo` 低邦戈 录　`conga_mute` 康加闷音 录　`conga_slap` 康加拍击 录　`conga_hi` 康加高开音 录　`conga_lo` 康加低开音 录　`timbale_hi` 高廷巴　`timbale_lo` 低廷巴　`cascara` 廷巴鼓壳　`agogo_hi` 高阿哥哥铃 录　`agogo_lo` 低阿哥哥铃 录　`cabasa` 卡巴萨 录　`maracas` 沙锤 录　`whistle` 哨子　`guiro_short` 短刮瓜　`guiro` 刮瓜　`clave` 响棒 录　`woodblock_hi` 高木鱼块 录　`woodblock_lo` 低木鱼块 录　`cuica` 奎卡鼓　`triangle_mute` 三角铁闷音 录　`triangle` 三角铁 录　`shaker` 沙筒 录　`jinglebell` 雪橇铃　`belltree` 风铃树　`castanets` 响板　`surdo_mute` 苏尔多闷音　`surdo` 苏尔多鼓　`tamborim` 坦博林　`tambora` 坦波拉鼓　`tambora_rim` 坦波拉鼓边　`cajon` 箱鼓低音 录　`cajon_slap` 箱鼓拍击 录　`tabla_na` 塔布拉Na 录　`tabla_tin` 塔布拉Tin 录　`tabla_te` 塔布拉Te 录　`baya_ge` 巴亚Ge 录　`baya_ke` 巴亚Ke 录　`dhol_lo` 多尔鼓低　`dhol_hi` 多尔鼓高　`darbuka_dum` 达布卡Dum 录　`darbuka_tek` 达布卡Tek 录　`darbuka_ka` 达布卡Ka 录　`djembe_bass` 金贝低音　`djembe_tone` 金贝中音　`djembe_slap` 金贝拍击　`dundun` 顿顿鼓　`logdrum` 圆木鼓　`taiko` 太鼓　`odaiko` 大太鼓　`shime` 缔太鼓　`taiko_rim` 太鼓边击　`daluo` 大锣　`xiaoluo` 小锣　`naobo` 铙钹　`bangu` 板鼓　`ban` 檀板　`bangzi` 梆子　`muyu` 木鱼　`tanggu` 堂鼓　`tanggu_rim` 堂鼓边　`dagu` 中国大鼓　`pengling` 碰铃 录　`tamtam` 低音大锣 录　`gong_ageng` 甘美兰大锣　`kempul` 甘美兰挂锣　`kenong` 甘美兰坐锣　`kethuk` 甘美兰闷小锣　`kempyang` 甘美兰高小锣　`grancassa` 管弦大鼓 录　`suscymbal` 悬挂镲滚奏 录　`framedrum` 框鼓 录　`framedrum_hi` 小框鼓 录　`slitdrum` 裂缝鼓 录　`slitdrum_hi` 高裂缝鼓 录　`impact` 电影撞击　`metalhit` 金属撞击　`noise` 噪声点

## 鼓型 `groove("名字")`

没写拍号的是 4/4；数字是速度区间（四分音符）；≈ = 近似或归纳的写法；? = 有公认写法但还没找到能逐点对照的出处，别当标准谱引用（`find 名字` 看出处）。拍号放错会报错，古巴的型必须写明 3-2 或 2-3。变化：`groove("名字", "fill")`、`"fill2"`、`"build"`、`"half"`，用 `find 名字` 看有哪些。

- 摇滚：`rock_basic` 基本摇滚 95–140　`rock_driving` 推进摇滚 120–160　`rock_ballad` 摇滚慢歌 60–85　`rock_halftime` 半速摇滚 120–170　`hard_rock` 硬摇滚 110–140　`rock_tom_verse` 嗵鼓主歌 100–135　`indie_dance` 独立舞曲摇滚 115–135　`surf_rock` 冲浪摇滚 140–175 ?　`punk` 朋克 160–210　`d_beat` D-beat硬核 150–200 ?　`country_train` 乡村火车 100–150 ?　`country_two_step` 乡村两步 90–130　`bo_diddley` Bo Diddley 95–125
- 金属 摇滚：`metal_groove` 律动金属 90–125　`metal_double_kick` 双踩金属 110–160　`metal_gallop` 奔马金属 140–190　`thrash` 鞭挞金属 170–220　`blast_beat` 爆裂鼓点 180–260　`hammer_blast` 锤击爆裂 180–260　`metal_breakdown` 金属breakdown 120–160　`bomb_blast` 炸弹爆裂 150–230　`gravity_blast` 重力爆裂 150–230　`thrash_double` 双踩鞭挞 170–220　`reverse_gallop` 反奔马金属 130–180
- 流行：`pop_basic` 基本流行 90–125　`pop_ballad` 流行慢歌 60–82　`pop_16` 十六分流行 80–105　`motown` 摩城 105–135　`new_wave` 新浪潮 115–150　`guofeng_pop` 国风流行 68–95
- 电子 舞曲：`electropop` 电子流行 110–128　`synthwave` 合成器浪潮 80–118　`disco` 迪斯科 110–128　`disco_16` 十六分迪斯科 108–124　`house` 浩室 118–128　`deep_house` 深浩室 116–124　`tech_house` 科技浩室 122–130　`techno` 铁克诺 125–140　`minimal_techno` 极简铁克诺 122–130　`hard_techno` 硬核铁克诺 140–160　`trance` 迷幻舞曲 132–142　`uk_garage` 英式车库2-step 128–136　`jersey_club` 泽西俱乐部 130–145　`dubstep` 回响贝斯 138–145　`psytrance` 迷幻psytrance 138–148 ?
- 放克 灵魂 律动布鲁斯：`gospel` 福音 70–100　`gospel_shout` 福音呼喊 180–230 ?　`city_pop` 城市流行 95–118　`funk_basic` 基本放克 92–115　`funk_drummer` 放克鼓手 92–108　`funk_linear` 线性放克 85–110　`funk_displaced` 错位放克 100–120　`second_line` 新奥尔良二线 90–125 ≈
- 嘻哈：`rnb` 节奏布鲁斯 62–92　`neo_soul` 新灵魂乐 70–95　`boom_bap` 东岸嘻哈 84–98　`lofi` 低保真嘻哈 68–90　`west_coast` 西岸嘻哈 88–102
- 布鲁斯 洗牌：`purdie_shuffle` Purdie半速洗牌 115–175　`shuffle` 洗牌布鲁斯 95–160
- 非洲：`afro_house` 非洲浩室 118–125　`afrobeat` 非洲节拍Fela 95–125 ≈ ?　`afrobeats` 现代非洲流行 98–116 ?　`amapiano` 阿玛皮亚诺 108–115 ?　`gqom` 德班gqom 122–128 ?　`djembe_kuku` 金贝kuku 105–140 ≈ ?　`gahu` 埃维gahu 105–130 ≈
- 嘻哈 陷阱 电子：`future_bass` 未来贝斯 130–160　`trap` 陷阱 130–160　`trap_soul` 陷阱灵魂 110–140　`drill` 英式drill 138–145　`phonk` 漂移phonk 130–165
- 电子 碎拍：`dnb` 鼓打贝斯 170–178　`liquid_dnb` 流动鼓打贝斯 170–176　`jungle` 丛林 158–172　`breakbeat` 碎拍 100–138　`amen` Amen碎拍 134–175
- 加勒比 拉丁：`reggaeton` 雷击顿dembow 85–100　`dancehall` 舞厅雷鬼 90–110　`moombahton` 慕巴顿 105–112　`soca` 索卡 105–165 ≈ ?　`baile_funk` 巴西放克 125–135 ≈ ?
- 牙买加 雷鬼 加勒比：`reggae_one_drop` 雷鬼one-drop 130–170　`reggae_steppers` 雷鬼steppers 130–170　`reggae_rockers` 雷鬼rockers 130–170 ?　`dub` 回响雷鬼 124–156　`ska` 斯卡 120–170
- 拉丁 巴西：`bossa` 巴萨诺瓦 110–150　`samba` 桑巴 90–125　`samba_kit` 套鼓桑巴 90–125　`baiao` 巴伊昂 95–125　`partido_alto` 帕蒂多阿尔托 80–110　`samba_reggae` 桑巴雷鬼 80–105 ≈　`maracatu` 马拉卡图 80–110　`ijexa` 伊热沙 80–110
- 拉丁 古巴 加勒比：`songo` 松戈 95–125 ≈ ?　`cha_cha` 恰恰 110–130　`bachata` 巴恰塔 118–145 ≈ ?　`merengue` 梅伦格 120–160 ≈　`cumbia` 昆比亚 85–110　`bolero` 拉丁波莱罗 72–105 ?　`habanera` 哈巴涅拉 2/4 60–90　`son_clave_32` 颂乐克拉维3-2 80–220　`son_clave_23` 颂乐克拉维2-3 80–220　`rumba_clave_32` 伦巴克拉维3-2 90–220 ≈　`rumba_clave_23` 伦巴克拉维2-3 90–220 ≈　`guaguanco_32` 瓜宽科3-2 180–240 ≈　`guaguanco_23` 瓜宽科2-3 180–240 ≈　`salsa_32` 萨尔萨3-2 160–220　`salsa_23` 萨尔萨2-3 160–220　`salsa_mambo_32` 萨尔萨副歌3-2 170–220　`salsa_mambo_23` 萨尔萨副歌2-3 170–220　`campaneo_32` 曼波铃3-2 160–220　`campaneo_23` 曼波铃2-3 160–220　`mozambique_32` 莫桑比克节奏3-2 180–230 ≈　`mozambique_23` 莫桑比克节奏2-3 180–230 ≈　`danzon` 丹松 2/4 100–130　`cinquillo` 五击型 2/4 80–130　`tresillo` 三击型 90–220
- 进行曲 军乐：`tango` 探戈 110–132 ≈　`march` 进行曲 108–124　`military_cadence` 军鼓行进 90–116　`polka` 波尔卡 2/4 105–130
- 爵士 摇摆：`jazz_swing` 爵士摇摆 120–220　`jazz_uptempo` 快速爵士 220–320　`big_band` 大乐队摇摆 130–200　`jazz_54` 五拍爵士 5/4 150–185　`jazz_two_feel` 爵士两拍感 90–200
- 爵士 鼓刷：`brush_ballad` 鼓刷慢板 55–80 ?　`brush_swing` 鼓刷中速 100–170
- 十二八拍 复拍子 布鲁斯：`slow_blues` 十二八慢布鲁斯 12/8 68–105　`doo_wop` 嘟哇十二八 12/8 82–128
- 六八拍 复拍子：`ballad_68` 六八慢歌 6/8 68–112　`rock_68` 六八摇滚 6/8 90–142　`irish_jig` 爱尔兰吉格 6/8 158–200 ≈ ?　`yuruk_semai` 约吕克塞迈 6/8 90–180　`tarantella` 塔兰泰拉 6/8 180–260
- 圆舞曲 三拍：`waltz` 圆舞曲 3/4 85–180　`waltz_pop` 流行三拍 3/4 80–130　`bolero_ravel` 西班牙波莱罗 3/4 60–76　`polonaise` 波兰舞 3/4 84–108
- 爵士 圆舞曲 三拍：`jazz_waltz` 爵士圆舞曲 3/4 110–190 ?
- 奇数拍 前卫：`prog_78` 七八前卫 2+2+3/8 110–170　`rachenitsa_78` 保加利亚拉切尼察 2+2+3/8 160–240
- 阿拉伯 伊卡：`maqsum` 马克苏姆 90–130　`baladi` 巴拉迪 80–115　`saidi` 赛迪 90–125　`masmoudi` 马斯穆迪 80–140　`chiftetelli` 奇夫特泰利 60–110　`wahda` 瓦赫达 70–130
- 阿拉伯 伊卡：`malfuf` 马尔福夫 2/4 90–140　`ayoub` 阿尤布 2/4 80–160　`fallahi` 法拉希 2/4 120–200　`khaleeji` 哈利吉 2/4 90–140
- 阿拉伯 伊卡 奇数拍：`samai_thaqil` 萨马伊 3+2+2+3/8 50–85
- 土耳其 巴尔干 奇数拍：`aksak_98` 土耳其九八 2+2+2+3/8 60–120
- 巴尔干 奇数拍：`aksak_78` 巴尔干七八 3+2+2/8 90–140　`devr_i_hindi` 德夫里辛迪 3+2+2/8 90–150
- 印度 塔拉：`tintal` 印度十六拍tintal 60–200　`keherwa` 印度八拍keherwa 80–130　`bhangra` 旁遮普bhangra 90–115 ≈ ?
- 其他：`dadra` 印度六拍dadra 6/8 60–110　`ambient_minimal` 氛围极简 50–90　`ambient_ritual` 仪式氛围 45–75　`soca_iron` 索卡铁圈 105–165 ≈ ?　`rock_54` 五拍摇滚 5/4 90–160 ≈　`rock_74` 七拍摇滚 4+3/4 90–160 ≈　`jazz_74` 七拍爵士 4+3/4 130–200 ≈　`slip_jig` 爱尔兰滑步吉格 9/8 165–210 ≈ ?　`sofyan` 索夫扬 80–140　`samai_darij` 萨马伊达里吉 3/4 100–170　`deepchandi` 印度十四拍deepchandi 3+4+3+4/4 80–200　`rupak` 印度七拍rupak 3+2+2/4 60–180　`jhaptal` 印度十拍jhaptal 2+3+2+3/4 60–200　`ektal` 印度十二拍ektal 2/4 40–200　`adi_tala` 南印度adi tala 60–180
- 非洲 铃型 时间线：`bell_128` 西非标准铃 12/8 135–202　`agbekor` 埃维agbekor 12/8 142–195 ≈　`clave_68` 六八克拉维 12/8 135–202　`bembe` 本贝 12/8 150–210 ≈
- 日本 太鼓：`taiko_matsuri` 太鼓祭典 95–140 ≈ ?　`taiko_oroshi` 太鼓渐落 60–110 ≈ ?
- 中国 戏曲 锣鼓：`jijifeng` 急急风 2/4 150–220 ≈　`kuai_changchui` 快长锤 2/4 110–160 ≈　`si_ji_tou` 四击头 2/4 80–120 ≈　`chong_tou` 冲头 2/4 120–168 ≈
- 中国 戏曲 锣鼓：`man_changchui` 慢长锤 60–90 ≈　`chou_tou` 抽头 90–130 ≈
- 影视 史诗：`wuxia_epic` 武侠史诗 85–125　`wuxia_chase` 武侠追逐 130–165　`trailer_epic` 预告片史诗 70–100　`action_hybrid` 动作混合打击 120–150　`cinematic_pulse` 影视脉冲 60–110
- 奇数拍 前卫：`odd_78_232` 七八2+3+2 2+3+2/8 110–170 ≈
- 西班牙 弗拉门戈：`solea` 索莱亚 3/4 60–120　`bulerias` 布莱里亚 3+3+2+2+2/8 90–130
- 中国 戏曲 板式 板眼：`manban` 慢板 36–60　`yuanban` 原板 2/4 66–104　`erliu` 二六 2/4 96–132 ?　`liushui` 流水 1/4 130–180　`kuaiban` 快板 1/4 180–260　`yaoban` 摇板 1/4 160–240　`sanban` 散板 40–80
- 甘美兰 爪哇 锣圈：`lancaran` 爪哇lancaran 100–180　`ketawang` 爪哇ketawang 50–120　`ladrang` 爪哇ladrang 50–120

## 伴奏织体 `comp("名字")`

自动跟和弦走。写谱用 `find 名字` 看它的网格；用 h 的不受排列影响，用 v、x 的跟本轨 voicing。

- 低音：`whole_bass` 全音符根音　`half_bass` 二分根音　`boogie` 布吉低音 110–200 ?　`milonga` 米隆加 2/4 80–112　`habanera_comp` 哈巴涅拉低音 2/4 52–76　`heartbeat` 心跳　`root_fifth` 根五低音　`root_fifth_bossa` 巴萨低音 110–150　`rock_8_bass` 八分根音　`rock_8_walkup` 八分根音带经过　`synth_16_bass` 十六分合成低音　`trance_bass` 迷幻滚动低音 ?　`disco_octave` 迪斯科八度　`disco_octave_16` 十六分八度低音　`funk_bass` 放克低音　`motown_bass` 摩城低音　`walking` 行走低音　`walking_2bar` 两小节行走低音　`walking_2ch` 一小节两和弦行走　`walking_two_feel` 两拍行走　`tumbao_bass` 通巴奥低音 150–220　`reggae_bass` 雷鬼低音 130–170　`dembow_bass` 雷击顿低音 ?　`sub_808` 808长低音　`dnb_reese` 滚动低音　`offbeat_bass` 反拍低音　`organ_bass_332` 风琴低音　`tango_332_bass` 探戈三三二低音 110–140　`house_bass` 浩室低音　`amapiano_log` 圆木鼓低音　`bass_68` 六八低音 6/8　`bass_128` 十二八低音 12/8　`bass_34` 三拍低音 3/4　`pedal_8` 持续音低音　`drone` 持续低音
- 和弦伴奏：`block_half` 二分柱式　`block_quarter` 四分柱式　`pulse_8` 八分脉冲　`pulse_16` 十六分脉冲　`push_pop` 流行抢拍　`anticipation` 提前换和弦　`ballad_piano` 抒情钢琴　`waltz_oompah` 圆舞曲伴奏 3/4　`waltz_two_bar` 两小节圆舞曲 3/4　`pipa_lun` 琵琶密轮 ≈　`stride` 大跨步　`ragtime` 拉格泰姆　`oompah` 进行曲伴奏 2/4　`blues_shuffle` 布鲁斯五六度 80–160 ?　`charleston` 查尔斯顿　`comp_red_garland` 反拍爵士伴奏　`comp_freddie` 四拍切奏　`funk_stab` 放克切分　`funk_chank` 放克扫弦　`disco_guitar` 迪斯科吉他　`house_stab` 浩室和弦　`house_organ` 浩室管风琴　`offbeat_8` 反拍八分　`reggae_skank` 雷鬼切音 130–170　`reggae_bubble` 雷鬼管风琴泡泡 130–170 ?　`ska_upstroke` 斯卡上扫 120–170　`bossa_guitar` 巴萨吉他 110–150　`samba_guitar` 桑巴吉他 90–125 ≈ ?　`montuno_23` 蒙图诺2-3 150–220　`montuno_32` 蒙图诺3-2 150–220　`montuno_arp_23` 分解蒙图诺2-3 150–220　`montuno_arp_32` 分解蒙图诺3-2 150–220　`cumbia_comp` 昆比亚反拍 ?　`tango_marcato` 探戈四拍 110–132　`tango_sincopa` 探戈切分 110–132 ?　`tango_332` 探戈三三二 110–140　`gospel_push` 福音推进　`neo_soul_comp` 新灵魂伴奏　`lofi_keys` 低保真键盘　`reggaeton_pluck` 雷击顿拨弦　`amapiano_keys` 阿玛皮亚诺键盘　`power_8` 八分强力和弦　`gallop` 奔马　`gallop_chord` 奔马和弦　`tremolo` 震音　`tremolo_alt` 交替震音　`vamp_54` 五拍伴奏 5/4　`stabs_epic` 史诗重击　`hocket_offbeat` 一问一答　`minuet` 小步舞曲 3/4 96–132　`sarabande` 萨拉班德 3/4 48–76　`gavotte` 加沃特 2/2 112–160　`bourree` 布列舞曲 2/2 150–200　`gigue` 吉格舞曲 6/8 120–195　`siciliana` 西西里舞曲 6/8 45–72　`polonaise_comp` 波兰舞伴奏 3/4 84–108　`mazurka` 玛祖卡 3/4 120–180　`tarantella_comp` 塔兰泰拉伴奏 6/8 180–260　`landler` 兰德勒 3/4 84–126 ?
- 分解：`alberti` 阿尔贝蒂低音　`alberti_16` 十六分阿尔贝蒂　`alberti_wide` 开放阿尔贝蒂　`alberti_34` 三拍阿尔贝蒂 3/4　`arp_up` 上行琶音　`arp_down` 下行琶音　`arp_updown` 上下行琶音　`arp_8_up` 八分上行分解　`arp_trance` 迷幻琶音　`arp_332` 三三二琶音　`arp_poly3` 三对四错位琶音　`arp_triplet` 三连音琶音　`broken_10th` 十度分解　`arp_68` 六八分解 6/8　`arp_128` 十二八分解 12/8　`nocturne_128` 夜曲左手 12/8　`waltz_arp` 三拍分解 3/4　`guzheng_roll` 古筝琶音　`guzheng_wave` 古筝流水　`water_ripple` 水波纹　`harp_gliss` 竖琴扫弦　`fingerpick_travis` 特拉维斯指弹 ?　`folk_pick` 民谣分解　`trap_keys` 陷阱钢琴动机　`ostinato_332` 三三二顽固型　`ostinato_string` 弦乐顽固型　`ostinato_78` 七八顽固型 2+2+3/8　`arp_98` 九八分解 9/8
- 铺底：`pad_long` 长音铺底　`pad_2bar` 两小节长音　`pad_swell` 弱起铺底

## 调与音阶 `key="D 名字"`

中文名（宫商角徵羽、都节、拉斯特…）也认；另可写 `19edo` 这类等分律。

`major` `dorian` `phrygian` `lydian` `mixolydian` `minor` `locrian` `harmonic_minor` `locrian_nat6` `ionian_aug` `ukrainian_dorian` `phrygian_dominant` `lydian_sharp2` `ultralocrian` `melodic_minor` `dorian_b2` `lydian_augmented` `lydian_dominant` `mixolydian_b6` `locrian_nat2` `altered` `harmonic_major` `dorian_b5` `phrygian_b4` `lydian_b3` `mixolydian_b2` `lydian_aug_sharp2` `locrian_bb7` `double_harmonic` `hungarian_minor` `hungarian_major` `romanian_major` `neapolitan_minor` `neapolitan_major` `persian` `oriental` `enigmatic` `major_locrian` `leading_whole_tone` `gong` `shang` `jue` `zhi` `yu` `qingyue_gong` `qingyue_shang` `qingyue_jue` `qingyue_zhi` `qingyue_yu` `yayue_gong` `yayue_shang` `yayue_jue` `yayue_zhi` `yayue_yu` `yanyue_gong` `yanyue_shang` `yanyue_jue` `yanyue_zhi` `yanyue_yu` `miyako_bushi` `yo` `min_yo` `hirajoshi` `insen` `iwato` `kumoi` `kumoi_joshi` `ryo` `yonanuki_minor` `yonanuki` `ryukyu` `kuyin` `huanyin` `thaat_bilaval` `thaat_kalyan` `thaat_khamaj` `thaat_kafi` `thaat_asavari` `thaat_bhairavi` `thaat_bhairav` `thaat_poorvi` `thaat_marwa` `thaat_todi` `yaman` `bhupali` `deshkar` `shuddha_kalyan` `malkauns` `durga` `bageshri` `kafi` `bhimpalasi` `khamaj` `desh` `asavari` `jaunpuri` `darbari` `bhairavi` `bhairav` `ahir_bhairav` `nat_bhairav` `bairagi` `gunkali` `todi` `gujari_todi` `multani` `marwa` `puriya` `sohni` `puriya_dhanashri` `poorvi` `shree` `lalit` `basant` `bihag` `kedar` `hamir` `jaijaiwanti` `miyan_ki_malhar` `megh` `brindavani_sarang` `shivaranjani` `hamsadhwani` `jog` `tilang` `madhuvanti` `patdeep` `chandrakauns` `vibhas` `kirwani` `charukeshi` `alhaiya_bilaval` `vachaspati` `mayamalavagowla` `hamsanandi` `madhyamavati` `malahari` `rast` `bayati` `hijaz` `saba` `sikah` `huzam` `nahawand_murassa` `kurd` `ajam` `nawa_athar` `nikriz` `hijaz_kar` `shadd_araban` `muhayyar` `hijaz_kar_kurd` `husayni` `suznak` `mahur` `nairuz` `jiharkah` `iraq` `bastanikar` `zanjaran` `athar_kurd` `nahawand` `turkish_rast` `turkish_ussak` `turkish_huseyni` `turkish_hicaz` `turkish_segah` `turkish_huzzam` `turkish_nihavend` `turkish_kurdi` `persian_segah` `persian_mahur` `persian_nava` `persian_rast_panjgah` `shur` `homayoun` `chahargah` `tizita_major` `tizita_minor` `bati` `ambassel` `anchihoye` `blues` `major_blues` `bebop_dominant` `bebop_major` `bebop_dorian` `bebop_melodic_minor` `whole_tone` `diminished_hw` `diminished_wh` `augmented` `tritone` `prometheus` `chromatic` `messiaen3` `messiaen4` `messiaen5` `messiaen6` `messiaen7` `spanish_8` `slendro` `slendro_nem` `slendro_sanga` `slendro_manyura` `pelog` `pelog_bem` `pelog_lima` `pelog_nem` `pelog_barang` `pelog_12tet` `harmonic_series` `just_major` `just_minor` `thai_7` `bohlen_pierce` `bp_lambda`

## 和弦进行 `prog("名字")`

- `axis` I | V | vi | IV　四和弦 1564 万能流行、昂扬 流行
- `sensitive` vi | IV | I | V　6415 抒情、史诗副歌 流行/EDM
- `doo_wop` I | vi | IV | V　1645 怀旧、甜 50 年代
- `fifties_minor` i | VI | iv | V　50 年代进行的小调版 流行/摇滚
- `canon` I V | vi iii | IV I | IV V　卡农 pachelbel 庄重渐进、婚礼 巴洛克/流行
- `royal_road` IVmaj7 | V7 | iii7 | vi7　王道进行 4536 酸甜、青春 J-pop/动画
- `komuro` vi | IV | V | I　小室进行 6451 冲劲、热血 J-pop/舞曲
- `just_two` IVmaj7 III7 | vi7 - v7 I7　丸之内进行 marunouchi 都市、微醺 R&B/city pop
- `royal_dim` IVmaj7 | V7 | #vo7 | vi7　推进、揪心 J-pop
- `three_chord` I | IV | V | V　145 直白有力 摇滚/民谣
- `folk_plagal` I | IV | I | V　朴素 民谣/乡村
- `mixo_rock` I | bVII | IV | I　double_plagal 粗犷、开阔（双变格） 摇滚
- `blues_rock` I | bIII | IV | I　硬朗、布鲁斯味 摇滚
- `epic_bvi` bVI | bVII | I | I　mario cadence 马里奥终止 胜利、升华 游戏/电影
- `minor_plagal` I | IV | iv | I　小下属 惜别、温柔的痛 流行/爵士
- `creep` I | III | IV | iv　疏离、悲喜交叠 另类摇滚
- `andalusian` i | bVII | bVI | V　安达卢西亚 宿命、弗拉门戈 西班牙/摇滚
- `aeolian_epic` i | VI | VII | i　史诗、战斗 电影/金属
- `minor_rock` i | bVII | bVI | bVII　下去又回来，循环推进 摇滚
- `dorian_vamp` i7 | IV7　律动、冷静 放克/灵魂乐
- `phrygian_vamp` i | bII　压迫、异域 金属/嘻哈
- `lydian_float` I | II　飞翔、惊奇 电影
- `lydian_wonder` Imaj7 | II/^1　漂浮、辽阔：主音低音不动 电影/后摇
- `minor_1451` i | iv | V7 | i　小调正格终止 古典
- `ii_v_i` ii7 | V7 | Imaj7 | Imaj7　251 归家 爵士
- `minor_ii_v_i` iiø7 | V7b9 | iadd6 | iadd6　小调251 暗色归家 爵士
- `one_six_two_five` Imaj7 vi7 | ii7 V7　1625 轻快循环 爵士
- `turnaround` I7 VI7 | ii7 V7　blues turnaround 3625 回头 段末转回开头 爵士/蓝调
- `iii_vi_ii_v` iii7 VI7 | ii7 V7　3625 连环推进 爵士/ragtime
- `ragtime` I | VI7 | II7 V7 | I　俏皮 ragtime/乡村
- `rhythm_changes_a` I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | I/5 V7 | I　rhythm changes 的 A 段（收束版） 爵士
- `rhythm_bridge` III7 | III7 | VI7 | VI7 | II7 | II7 | V7 | V7　rhythm changes 的桥段：连环属 爵士
- `rhythm_changes` I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | iii7 VI7 | ii7 V7 | I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | I/5 V7 | I | III7 | III7 | VI7 | VI7 | II7 | II7 | V7 | V7 | I VI7 | ii7 V7 | iii7 VI7 | ii7 V7 | I I7 | IV #ivo7 | I/5 V7 | I　32 小节 AABA 即兴 爵士
- `tadd_dameron` Imaj7 bIII7 | bVImaj7 bII7　意外、滑行 爵士
- `tritone_sub` ii7 | bII7 | Imaj7 | Imaj7　三全音代理 半音滑入 爵士
- `backdoor` iv7 | bVII7 | Imaj7 | Imaj7　后门进行 柔和侧门归家 爵士
- `coltrane` Imaj7 bIII7 | bVImaj7 VII7 | IIImaj7 V7 | Imaj7　大三度圈，每小节两和弦 爵士
- `giant_steps` Imaj7 bIII7 | bVImaj7 VII7 | IIImaj7 | bvii7 bIII7 | bVImaj7 VII7 | IIImaj7 V7 | Imaj7 | #iv7 VII7 | IIImaj7 | bvii7 bIII7 | bVImaj7 | ii7 V7 | Imaj7 | #iv7 VII7 | IIImaj7 | ii7 V7　16 小节大三度圈 爵士
- `modal_aaba` i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | bii7 | bii7 | bii7 | bii7 | bii7 | bii7 | bii7 | bii7 | i7 | i7 | i7 | i7 | i7 | i7 | i7 | i7　so what changes 32 小节调式爵士，桥段升半音 爵士
- `autumn_leaves` iv7 | VII7 | IIImaj7 | VImaj7 | iiø7 | V7 | i | i　枯叶 秋意、连环五度 爵士
- `blues_12` I7 | I7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | I7 | V7　十二小节蓝调 12 bar blues 十二小节蓝调 蓝调
- `blues_quick` I7 | IV7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | I7 IV7 | I7 V7　quick change 第二小节就到 IV 的十二小节蓝调 蓝调
- `blues_8` I7 | V7 | IV7 | IV7 | I7 | V7 | I7 | V7　八小节蓝调 8 bar blues 八小节蓝调 蓝调
- `blues_16` I7 | I7 | I7 | I7 | IV7 | IV7 | I7 | I7 | V7 | IV7 | V7 | IV7 | V7 | IV7 | I7 | I7　十六小节蓝调 16 bar blues 十六小节蓝调：第三句反复 蓝调
- `jazz_blues` I7 | IV7 | I7 | v7 I7 | IV7 | #ivo7 | I7 | VI7 | ii7 | V7 | I7 VI7 | ii7 V7　爵士蓝调 爵士
- `minor_blues` i7 | i7 | i7 | i7 | iv7 | iv7 | i7 | i7 | bVI7 | V7 | i7 | V7　小调蓝调 蓝调
- `bird_blues` Imaj7 | viiø7 III7 | vi7 II7 | v7 I7 | IV7 | iv7 bVII7 | iii7 VI7 | biii7 bVI7 | ii7 | V7 | Imaj7 VI7 | ii7 V7　波普蓝调，十二小节 爵士
- `circle_major` I IV | viio iii | vi ii | V I　五度圈 连环五度 巴洛克
- `circle_minor` i iv | VII III | VI iio | V i　戏剧推进 巴洛克
- `romanesca` III | VII | i | V | III | VII | i V | i　古雅舞曲 文艺复兴
- `passamezzo` i | VII | i | V | III | VII | i V | i　passamezzo antico 古舞 文艺复兴
- `passamezzo_moderno` I | IV | I | V | I | IV | I V | I　古舞的大调版 文艺复兴
- `folia` i | V | i | VII | III | VII | i | V | i | V | i | VII | III | VII | i V | i　福利亚 la folia 庄严变奏，十六小节 巴洛克
- `lament` i | V/3 | v/3 | IV/3 | iv/3 | V　半音哀歌低音 1 7 b7 6 b6 5 巴洛克
- `lament_diatonic` i | v/3 | iv/3 | V　phrygian lament 自然音哀歌低音 1 b7 b6 5 巴洛克
- `authentic` I | IV | V7 | I　正格终止 T–S–D–T；高声部落 1 才是完满终止 古典
- `plagal` I | IV | I　amen 变格终止、阿门 古典
- `deceptive` IV | V7 | vi　阻碍终止、意外 古典
- `half_cadence` I | ii/3 | V　半终止、留白 古典
- `phrygian_half` i | iv/3 | V　弗里几亚半终止：低音 b6–5 巴洛克
- `cadential64` I | ii/3 | I64 V7 | I　终止四六、正式收束 古典
- `neapolitan` i | N6 | V7 | i　悲剧性 古典/浪漫
- `aug6_cadence` i | Ger6 | i64 V7 | i　德国增六经终止四六到属，免平行五度 浪漫
- `aug6_french` i | Fr6 | V7 | i　法国增六直接到属 浪漫
- `secondary_dom` I V7/vi | vi V7/V | V7 | I　色彩推进 古典/流行
- `chromatic_med` I | bVI | I | bIII　魔法、宏大 电影
- `hexatonic_pole` i | nIII　诡异、死亡 电影
- `tarnhelm` i | bvi　阴森、反派 电影
- `time_travel` I | #IV　超自然 科幻电影
- `line_cliche` i imaj7/7 | i7/7 iadd6/6　下行线 暗潮、间谍：低音半音下行 1 7 b7 6 流行/电影
- `line_cliche_major` I Imaj7 | I7 IV　温情下行 流行
- `gospel_walk` I I7/3 | IV #ivo7 | I/5 V7 | I　低音走上去 福音
- `neo_soul` ii9 | V13b9 | Imaj9 | VI7#9　丝滑 neo soul
- `lofi` ii9 | V13 | Imaj9 | vi9　慵懒 lo-fi
- `trap_minor` i | i | VI | V　阴冷 trap
- `house_minor` i7 | bVII | bVImaj7 | v7　深夜律动 house
- `trance` i | VI | III | VII　minor_axis 小调万能 振奋、悲壮；四和弦从小调主起 trance/流行
- `future_bass` IVmaj9 | Vadd6 | iii7 | vi9　绚烂 future bass
- `bossa` Imaj7 | Imaj7 | II7 | II7 | ii7 | bII7 | Imaj7 | bII7　慵懒摇曳 bossa nova
- `montuno` i7 iv7 | V7 iv7　热舞，两小节配一轮 clave salsa
- `pentatonic_cn` Iadd6 | vi7 | IIsus4 | Vsus4 | Iadd6　宫调五声 宫调，和弦音全在五声里 国风
- `cn_shang` Isus4 | bVIIadd6 | v7 | Isus2　商调五声 商调，和弦音全在五声里 国风
- `cn_zhi` Isus4 | IVadd6 | Vsus4 | Isus4　徵调五声 徵调，和弦音全在五声里 国风
- `cn_yu` i7 | bVIIsus4 | IV7sus4 | bVIIsus2 | i7　羽调五声 羽调国风 羽调，和弦音全在五声里 国风
- `guofeng_pop` I | vi | ii | V　国风流行 国风 国风流行：功能和声，带 4 与 7 流行
- `sus_ambient` Isus2 | IVsus2 | vi7sus4 | Vsus4　悬停、空灵 氛围
- `quartal_modal` i11 | IV9sus4 | i11 | IV9sus4　冷、现代 现代爵士

## 效果 `E.名字(参数=…)`

参数的默认值与范围用 `find 名字` 查。

- `gain` 音量：db
- `pan` 声像：等响度，偏到一侧时另一侧的内容并过来，不丢东西（与轨道的 pan 同一条律）：pos
- `width` 立体声宽度（M/S）：width
- `mono_below` 低频合并为单声道，高于分频点不变：freq
- `haas` 哈斯加宽：一侧延迟几毫秒：time side mix
- `eq` 参数均衡：低切、低架、钟形×4、高架、高切：lowcut lowcut_slope low_f low_g f1 g1 q1 f2 g2 q2 f3 g3 q3 f4 g4 q4 high_f high_g highcut highcut_slope
- `filter` 共振滤波器，可扫频、跟随包络（自动哇音）、跟随低频振荡：type cutoff res slope drive env env_attack env_release lfo_rate lfo_depth mix
- `comp` 压缩器（立体声联动，对数域软拐点）：threshold ratio attack release knee makeup detector sc_lowcut side mix
- `duck` 闪避/泵感：按拍点或按侧链把音量压下去再放回来：depth side every offset attack hold release shape below
- `multiband` 三段压缩；up>0 时同时向上压（OTT 式密实）：split_low split_high low_thr low_ratio low_gain mid_thr mid_ratio mid_gain high_thr high_ratio high_gain attack release up mix
- `gate` 噪声门：threshold range attack hold release hysteresis side
- `expander` 向下扩展：让安静处更安静，动态更大：threshold ratio range attack release side
- `transient` 瞬态塑形，与音量大小无关：attack sustain
- `deess` 去齿音：齿音出现时动态压低高架，平时完全不动：freq threshold range
- `limiter` 真峰值前瞻限幅器：gain ceiling release lookahead
- `sat` 饱和/失真，4 倍过采样，自动对齐音量：type drive tone output mix
- `exciter` 激励器：只给高频加谐波，增加亮度和存在感：freq drive amount
- `bitcrush` 降位深、降采样率：bits rate mix
- `ring` 环形调制：freq mix
- `lofi` 低保真：抖晃、底噪、炒豆声、窄带宽、轻微磁带饱和：wow flutter noise crackle lowcut highcut drive mix
- `tremolo` 音量颤动：rate depth shape
- `autopan` 自动声像：rate depth shape
- `vibrato` 音高颤动（无固定延迟）：rate depth mix
- `chorus` 合唱：多个声部各自漂移，左右铺开：rate depth delay voices width mix
- `flanger` 镶边：rate depth delay feedback stereo mix
- `phaser` 移相：rate center depth stages feedback stereo mix
- `delay` 延迟/回声；time 走曲线时有磁带式变调：time feedback lowcut highcut pingpong duck width mix
- `reverb` 混响：type decay damp size predelay lowcut highcut width mod shimmer mix
- `reverse_reverb` 反向混响：尾音倒着涌向每个音头：type decay damp size predelay lowcut highcut width mod shimmer mix
- `convolve` 用外部脉冲响应文件卷积（空间、箱体、音色染色）：ir predelay length lowcut highcut mix
- `freeze` 频谱冻结：抓住某一刻的音色无限延长：at dur fade size mix
- `granular` 颗粒化：把声音打碎成云雾：grain density jitter pitch pitch_spread spread reverse mix
- `stutter` 口吃：每个周期里取一小片连续重复：slice every start repeats decay pitch mix
- `trancegate` 节奏门：按字符串节奏型开关：pattern step attack release length depth swing
- `tape_stop` 磁带停转/起转：音高和速度一起掉到零或从零拉起：at dur mode shape resume
- `reverse` 倒放：every mix
- `pitchshift` 移调，时长不变：semis formant mix
- `timestretch` 变速不变调；输出长度会变：speed
- `vocoder` 声码器：本轨做调制（人声、鼓），side 轨做载波（合成器）：side bands low high attack release formant hiss mix

## 母带 `s.master(chain="…")`

默认由语汇决定。

`transparent` `pop` `rock` `edm` `hiphop` `lofi` `ambient` `jazz` `orchestral`

## 主张 `s.claim("种类", 位置, …)`

声称是什么，就核对是什么。

- `withhold` 留到这里才给：某个音，或某一步进行，在这个位置之前一次也没有出现过，到了这里才第一次出现；参数 what（必填），lines=，least=0.25
- `entries` 起了名字的动机在这一段里几次进来：相隔几拍、用什么形态。只认 P(…, name=…) 和它的变形，适合越挤越近的对答、倒影与扩大的进入；赋格的紧接要查手写或守调改过的主题、是不是只在加厚，用 stretto；参数 name（必填），gaps=，forms=
- `meet` 两条线从不同的音走到同一个音上：在这一段里有一刻同时唱着同一个音高；参数 lines（必填），how=unison〔unison|octave〕
- `partners` 两支旋律叠唱，各自都听得清：起音不能总撞在一起，每句开头的两个音不和对方挤在同一处；参数 lines（必填），most=0.7
- `bars` 小节的安排正是说好的样子：拍号依次是这些，或每小节头上依次是这些音；参数 meters=，heads=，line=
- `canon` 卡农：后声部隔 lag 小节逐音跟着先声部，音高按 up 级移位（可倒影、逆行、增值、减值）；参数 leader（必填），follower（必填），lag（必填），up=None，form=same〔same|inv|rev|revinv|aug|dim〕，exact=False〔True|False〕，free=0
- `invertible` 可逆对位：这几条线上下换位后仍然成立。at=8 五度变四度；at=10 平行三、六度变平行八、五度；at=12 六度变七度；参数 voices（必填），at=8〔8|10|12|15〕
- `imitation` 模仿：各声部先后以同一个开头进来（节奏相同、轮廓相同；允许守调改动一两处）；参数 voices（必填），notes=5，within=4
- `fugue` 赋格呈示部：各声部依次以主题、答句进入，答句是主题的正当变形；曲子够长时后三分之一要有主调上的主题；参数 voices（必填），subject（必填），answer=auto〔auto|real|tonal|subdominant〕，final=True〔True|False〕
- `stretto` 赋格的紧接：主题还没唱完，另一部已经进来；倒影、增值、减值的进入也在这里核对。按实际的音认（手写的、守调改过的都认），节奏和每一步的方向都要对；跟着另一部平行三、六度走的只是加厚，不算独立进入。只想核对起了名字的动机隔几拍进来，用 entries；参数 voices（必填），subject=None，notes=None，gap=None，overlap=True〔True|False〕
- `ground` 固定低音：同一条低音（或同一串和弦）每 bars 小节原样再来一遍，上面的声部变奏。一轮写成一段的，把连着的几段一起写进位置，如 "A B C"：几段合起来数轮数，都和第一段比；参数 track（必填），bars（必填），by=notes〔notes|chords〕
- `cadence` 这里停在哪种终止：PAC 完满、IAC 不完满、HC 半（古典要不带七音的原位 V；浪漫派、爵士、流行停在 V7、V7sus4 也算）、PHC 弗里几亚半、DC 阻碍、PC 变格、EC 回避；参数 type（必填）〔PAC|IAC|HC|PHC|DC|PC|EC|MC|authentic|half|deceptive|plagal|phrygian|evaded|完满|不完满|半|阻碍|变格|弗里几亚|回避〕，key=None，line=None
- `modulation` 这一段转到了 to 调，并用 V–I 巩固；参数 to（必填），by=any〔pivot|direct|chromatic|enharmonic|common|any〕
- `plan` 句表：a4:HC a'4:PAC。核对句长之和、每句的终止或落音、同字母的开头是否真的相同；参数 text（必填），line=
- `shape` 全曲曲式：曲式名 + 功能=位置 + top= + end=。核对各部分的次序与次数、骨架、最高点、结尾方式；参数 text（必填），line=
- `contour` 这一段旋律的轮廓；参数 shape（必填）〔arch|valley|rise|fall|wave|axis|terrace〕，line=None
- `peak` 这一段的最高音只出现一次，并且落在指定的小节；参数 bar=None，line=None
- `tune` 这里原样引用一段旋律（可移调、可整体放大缩小、可加装饰记号）；参数 text（必填），line=None
- `hook` 这个短句是记忆点：在这一段里至少出现几次（移调、调内模进都算，五声性的调按五声的级数模进也算；几条线同时唱只算一次），还可以说好多早就唱完第一遍、总共占全段几成；参数 text（必填），times=3，by=None，share=None
- `singable` 这条旋律谁都能唱：音域、跳进、一口气都在范围内；参数 who=crowd〔child|crowd|trained〕，line=None
- `tones` 词曲相合：相邻两字的字调与旋律走反的不超过几成；参数 max=0.25，line=None
- `rhyme` 各句末字按这个格式押韵（同一字母同韵，X 不管；按十三辙，前后鼻音不通押）。句按歌词的停顿算：休止、标点或 ||，不看 plan；参数 scheme（必填），line=None
- `polyrhythm` 复节奏：两个声部在同一段时长里各自等分，等分数互质，同起同落；参数 ratio（必填），a（必填），b（必填），beats=None
- `metric_modulation` 节拍转换：换段处旧速度的某个时值等于新速度的某个时值，新 BPM = 旧 BPM × 新时值 ÷ 旧时值；参数 old（必填），new（必填）
- `clave` 这一段的 clave 方向与种类：响棒、鼓壳、钢琴顽固型都要和它一致；参数 dir（必填）〔3-2|2-3〕，type=son〔son|rumba|bossa〕，note=8〔8|16〕
- `gap` 这些小节的某一格没有任何起音：全体让开的洞、一直留空的一击。只查起音，不查从前面延过来的长音；参数 step（必填），of=None，tracks=*，but=
- `meter_feel` 听感上的节拍与记谱不同：half 半速反拍、double 倍速反拍，或写一个拍号（如 4/4 里 3+3+2/8、3/4 里 3/2 的赫米奥拉）；参数 feel（必填）
- `groove` 这一段的律动就是某个有名字的型：核对拍号、速度与骨架击点（四分之三以上的小节做到；加花可以破）；参数 name（必填）〔backbeat|four_floor|one_drop|skank|ska|dembow|habanera|tresillo|samba|baiao|half_time|dnb|two_step|bo_diddley|two_feel|waltz|polonaise|siciliana|rock_68|linear|shuffle〕
- `blues` 这一段是布鲁斯：小节数与第 1、5、9 小节等处的支柱和弦对得上所选曲型；参数 type=12〔12|jazz|minor|bird|8|16〕
- `reharm` 这一段是在原进行上重配的和声：和弦确有改动，旋律每个停住的音在新和弦里都站得住，落点仍回到原来的和弦；参数 original（必填），end=same〔same|free〕
- `double` 一轨加倍另一轨：起音相同，音高始终差固定的半音数（0 同度、12 高八度、-12 低八度）；参数 of（必填），by（必填），semis=0
- `layers` 这一段同时在响的轨数（含鼓）始终在 lo 到 hi 之间：用来保证先薄后厚；参数 lo（必填），hi（必填）
- `open_strings` 这里的每个音都是这件弓弦（弹拨）乐器某根空弦的本音，没有按、没有推；弓拉的，同时的几个音要落在相邻的弦上；参数 by（必填），harmonics=False〔True|False〕
- `handoff` 旋律从一轨接到另一轨：后者进来时，前者的最后一个音还没断（重叠或首尾相接），接口音程不超过一个八度；参数 frm（必填），to（必填）
- `pure_scale` 这里所有有音高的声部与和弦只用本调音列（五声就真是五声）；参数 line=
- `banshi` 这段是某种板式：核对拍号、板的位置、散与紧打慢唱；参数 name（必填）〔慢板|一板三眼|原板|二六|一板一眼|流水|快板|垛板|有板无眼|加赠板|散板|导板|哭头|摇板〕
- `luogu` 这里打的就是这段锣鼓经：仓=大锣铙钹小锣同击，才=铙钹小锣，台令=小锣，七扑=铙钹，匡顷=大锣，大八打扎=板鼓或板，乙=空；参数 text（必填）
- `yuyaowei` 鱼咬尾：下一句从上一句的末音开始（可差八度）；参数 无
- `zhisheng` 支声：几条线是同一骨干的繁简变体，强拍合、中间分（江南丝竹、阿拉伯 takht）；参数 lines（必填）
- `kuyin` 秦腔的苦音或欢音：以宫为 1，苦音重 4 与 b7（可微升微降），欢音重 3 与 6；参数 which=苦音〔苦音|欢音〕，gong=
- `xuangong` 这里从前一段旋宫：清角为宫 = 往下五度（4 代 3），变宫为角 = 往上五度（7 代 1）；参数 how（必填）〔清角为宫|变宫为角〕
- `tala` 这里走某个 tala：长度是整圈，每圈的 sam 有击点（塔布拉，或南印守拍的击掌 clap），空拍段不打低音开音（三分之一以上的圈打了才报）；参数 name（必填）〔tintal|ektal|jhaptal|rupak|dadra|keherwa|deepchandi|chautal|dhamar|tivra|adi〕，matra=1.0
- `tihai` tihai：同一句原样三遍、两处间隔相等，末一击落在 sam。算式 3P+2G = 到 sam 的格数+1（P 含末击）。位置只写三遍所在的小节，连成一段：末击落在紧接着的下一小节头也会看到，不用把那一小节另写进位置；参数 line（必填），cycle=0.0
- `pakad` 这里出现了该 raga 的特征句（八度内移位、重复音不计）；参数 phrase=
- `iqa` 这里打某个 iqa 或 usul：每圈 dum 的位置与骨架完全一致，骨架里的 tek 都在（空处可用 ka 加花）；参数 name（必填）〔maqsum|duyek|baladi|saidi|masmudi_kabir|malfuf|ayyub|khaleeji|fallahi|chiftetelli|samai_thaqil|samai_darij|yuruk_semai|sofyan|wahda|aksak|devr_i_hindi〕
- `jins` 这段旋律在某个 jins 里：八成以上的音属于它，并停在它的主音或 ghammaz；参数 name（必填）〔rast|bayati|hijaz|nahawand|kurd|ajam|saba|sikah|huzam|nikriz|nahawand_murassa|jiharkah|athar_kurd|saba_zamzam〕，on（必填），line=
- `colotomy` 锣点结构：T=kethuk p=kempyang P=kempul N=kenong G=大锣 W=空（wela）；参数 form（必填）〔lancaran|ketawang|ladrang〕，map=G=gong，beat=1.0
- `pathet` 调式 pathet：大锣同拍的骨干音不落在该回避的音；barang 用 7 不用 1（各地师承有出入，按 Wikipedia Pathet 的表）；参数 name（必填）〔slendro nem|slendro sanga|slendro manyura|pelog lima|pelog nem|pelog barang〕
- `irama` 密度层级：加花声部每个骨干音对应几下（lancar 1、tanggung 2、dados 4、wilet 8、rangkep 16）；参数 level（必填）〔lancar|tanggung|dados|wilet|rangkep〕，line（必填），bone（必填）
- `kotekan` 巴厘交织：polos 与 sangsih 合起来填满每一格，单独任何一部都有空，同时出声要么同音要么是固定的和音且不超过三成半；参数 polos（必填），sangsih（必填），unit=0.25
- `row` 十二音（或任意长度的）音列：每个声部的音级次序必须是所列音列的 P/I/R/RI 某一移位，一次走完再接下一次。同音紧接重复、颤音、两音摆动不算违例；同时起音的几个音不分先后，但次序号要相连；前一次的末几音可兼作下一次的头几音；参数 row（必填），form=，lines=，split=0〔0|2|3|4|6〕，repeat=False〔False|True〕，cut=False〔False|True〕，combo=0〔0|3|4|6〕，derived=0〔0|2|3|4|6〕
- `setclass` 这里的音属于某个集合类。of：all=这一段全部音合起来；chord=每个纵响；line=每条线由它的片段连成；mix=和弦与旋律都由它构成；参数 set（必填），of=all〔all|chord|line|mix〕，rel==〔=|sub|super〕，lines=，min=0.0
- `mlt` 有限移位调式：音全在梅西安第 1–7 调式（1=全音阶，2=八声音阶）或增音阶等的某一个移位里；弱位短时值的级进外音不算；参数 mode（必填），on=，lines=
- `nonretrograde` 非逆行节奏：每条线的时值序列（含休止）正着读、倒着读一样；参数 lines=
- `serial` 整体序列：同一个音级（或同一个音高）每次出现都用同样的时值、力度、奏法；参数 by=pc〔pc|pitch〕，of=dur vel，lines=
- `cycle` 音程循环：这条线相邻两音（或和弦根音）始终相隔同一个音程级；参数 n（必填）〔1|2|3|4|5|6〕，of=line〔line|root〕，lines=
- `acentric` 没有中心音：没有哪个音级在时值上独大；参数 lines=
- `planing` 平行和声：和弦整块平移。exact=各声部移动同样的半音；diatonic=各声部沿音阶移动同样的级数；mixed=同向移动、各声部相差不过两个半音，个别声部可以不动；参数 how（必填）〔exact|diatonic|mixed〕，lines=
- `cluster` 音簇：纵响里相邻的音一个挨一个，中间没有缝。any=相邻不超过全音；chromatic=全是半音；diatonic=同一自然音阶里相邻；pentatonic=黑键一类五声里相邻；quarter=四分音；参数 how=any〔any|chromatic|diatonic|pentatonic|quarter〕，n=3，by=〔|fingers|palm|forearm〕，lines=
- `quartal` 四度（或五度）叠置：纵响按四度叠起来。转位（四度变二度、五度）和 So What（三个四度加顶上一个大三度）都算；能听成三度叠置的不算；参数 how=quartal〔quartal|quintal〕，lines=
- `polytonal` 复调性：两层以上同时各在各的调里，合起来不能归成一个调；参数 keys（必填）
- `mirror` 镜像和声：每个纵响以轴为镜面上下对称。real=半音对称（八度也对应）；pc=只看音级；tonal=沿音阶的级数对称。给 lag 时改查两条线：b 比 a 晚 lag 拍、逐音倒影；参数 axis=，how=real〔real|pc|tonal〕，lag=0.0，lines=
- `pandiatonic` 泛自然音：只用一个自然音阶的音，自由叠置，没有属—主的功能终止；参数 lines=
- `phase` 相位过程：follower 奏与 leader 相同的循环型，相对位置每次错开同样的一小步（或用略短的循环连续漂移）；中间的加速过渡可以有；参数 leader（必填），follower（必填），step=0.0，cell=0.0
- `process` 极简的加减过程。additive=每遍比上一遍多几个音（可先原样重复几遍）；subtractive=每遍少几个；arch=先加后减；buildup=循环长度不变，逐遍用音填休止；reduction=反过来；augment=同一串音每遍按同样的差或同样的比变长（或变短）；参数 how（必填）〔additive|subtractive|arch|buildup|reduction|augment〕，by=0，cycle=0.0，lines=
- `micropoly` 微复调：许多声部挤在一起、各走各的，听不出单条线，只听到一团在动的声音；参数 lines=
- `spectrum` 频谱和声：每个音都落在同一个基音的分音上。harmonic=f0·n^s；sub=f0/n（下泛音）；fm=|f0±k·m|（调频、环调的边频）；参数 f0（必填），how=harmonic〔harmonic|sub|fm〕，stretch=1.0，m=，tol=0.0，top=40，lines=
- `beating` 两轨同名的音故意差一点点，拍频是所说的赫兹数（甘美兰成对调音、有意的拍）；参数 hz（必填），a（必填），b（必填），tol=0.6

## 知识库

`python -m yue find 领域名` 列出该领域全部条目，`find 短名或词` 看全文与可直接用的写法。

- `counterpoint` 117 条：协和与不协和、四种进行、平行五八度、八度加倍不是平行八度、反行连续五八度、隐伏五八度…
- `design` 7 条：留到最后才给、越挤越近（紧接）、两条线走成一个音、两支旋律叠唱、两条线同时互为倒影、拍号自己在倒数…
- `form` 186 条：动机、音型不是动机、基本乐思、对比乐思、复合乐思、乐节…
- `harmony` 108 条：四种三和弦、六种七和弦、I7 与 Imaj7、转位的写法、哪些音可以省、小调的六、七级…
- `jazzpop` 137 条：三和弦的四种性质、挂留与加音的区别、add9、maj9、9 三者不同、加六和弦与第一转位、6/9 和弦、大七和弦的写法…
- `melody` 126 条：拱形轮廓、下行轮廓、上行轮廓、谷形轮廓、波浪轮廓、绕着一个音唱…
- `modern` 157 条：十二平均律、五限纯律、纯律按音程名取值、纯律里的小七度、纯律换和弦时的持续音、音差漂移…
- `orchestration` 148 条：弓弦四件的空弦与音域、低音提琴 C 延长与五弦贝斯、双音：相邻两弦各放一指、三四音和弦要滚着拉、分奏与双音要写清、弓法：分弓、连弓、顿弓、跳弓、抛弓…
- `rhythm` 202 条：节拍层级、强拍相隔二或三拍、什么让人听成强拍、强拍宜早、终止落强拍、单拍子与复拍子…
- `sound` 396 条：信号流、增益分级、力度照实保留、静态配平先行、主奏伴奏比、按语汇定锚…
- `world` 164 条：宫商角徵羽五调式、同宫系统、同主音五调式差几个调号、简谱 1=X 换成本工具的调名、清乐、雅乐、燕乐七声、六声调式…
