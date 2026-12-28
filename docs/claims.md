# 主张（程序生成：python -m yue words，不要手改）

`s.claim(种类, 位置, …)`：声称这里是什么，`check` 与 `build` 就逐条核对是不是；不属实就过不了关。

- 位置写法与别处相同（`A`、`A:3-4`、`*`）。写在 `A` 上的主张也管 `A'`；`A'` 自己另写了同类主张，就以自己的为准。
- 音高按听到的核对：`{harmonic 2}` 按响出来的那个音，弯音按停住的地方（推上去停 0.12 秒以上就算到过），没有八尺的管风琴音栓、自带升降八度的合成音色按实际的高低。只有 `open_strings` 看写下的是哪根弦。
- 参数按表里的次序写，或写成 `名字=值`。标“必填”的不能省。

## 安排：留白、紧接、小节头

### withhold

留到这里才给：某个音，或某一步进行，在这个位置之前一次也没有出现过，到了这里才第一次出现。

`s.claim("withhold", "A:5-8", "PAC")`

- `what`（必填）音高 "D6"（只算这个八度）、音名 "Db"（哪个八度都算）、本调级数 "1"；写 PAC（IAC、HC）是主调上的这种终止，按 plan 的句末算；写几个就是接连的进行，如 "4 3"
- `lines`（可不写）哪些轨，空格隔开；空 = 全部有音高的轨
- `least`（不写 = 0.25）短于几个四分音符的不算，默认十六分音符以下的装饰不算

### entries

起了名字的动机在这一段里几次进来：相隔几拍、用什么形态。只认 P(…, name=…) 和它的变形，适合越挤越近的对答、倒影与扩大的进入；赋格的紧接要查手写或守调改过的主题、是不是只在加厚，用 stretto。

`s.claim("entries", "A", "h", "4 4", "原形 倒影 扩大")`

- `name`（必填）动机的名字，即 P("…", name="…") 里写的
- `gaps`（可不写）相邻两次进来相隔几个四分音符，如 "8 4 2 1"；空 = 不核对
- `forms`（可不写）依次是什么形态，如 "原形 倒影 扩大"；可写 原形 倒影 逆行 扩大 缩小，合用写 倒影+扩大；移高移低都算原形

### meet

两条线从不同的音走到同一个音上：在这一段里有一刻同时唱着同一个音高。

`s.claim("meet", "A", "v+c")`

- `lines`（必填）两条轨名，如 "va+vc"
- `how`（不写 = unison）unison 同一个音高；octave 隔着八度也算

### partners

两支旋律叠唱，各自都听得清：起音不能总撞在一起，每句开头的两个音不和对方挤在同一处。

`s.claim("partners", "A", "v+c")`

- `lines`（必填）两条轨名，如 "tpt+tb"
- `most`（不写 = 0.7）两条线同时起音最多占音少的那条的几成

### bars

小节的安排正是说好的样子：拍号依次是这些，或每小节头上依次是这些音。

`s.claim("bars", "A", "4/4 4/4")`

- `meters`（可不写）依次的拍号，如 "5/4 4/4 3/4 2/4 1/4"
- `heads`（可不写）每小节第 1 拍上的音，如 "D C# C B"；写法同 withhold，一小节一个
- `line`（可不写）哪一轨；空 = 主旋律

## 对位

### canon

卡农：后声部隔 lag 小节逐音跟着先声部，音高按 up 级移位（可倒影、逆行、增值、减值）。

`s.claim("canon", "*", "s", "a", 1)`

- `leader`（必填）先声部轨名
- `follower`（必填）后声部轨名；几个就用空格隔开，每个再晚一个 lag
- `lag`（必填）滞后几小节，可写 .5；0 = 同时开始（镜像，配 form=inv）
- `up`（可不写）后声部高几级：4 上五度，3 上四度，-3 下四度；不写 = 同度或八度
- `form`（不写 = same）same 原形 inv 倒影 rev 逆行 revinv 逆行倒影 aug 增值一倍 dim 减值一半
- `exact`（不写 = 否（False））True 时连半音也要一样（真卡农）
- `free`（不写 = 0）末尾自由收束的小节数

### invertible

可逆对位：这几条线上下换位后仍然成立。at=8 五度变四度；at=10 平行三、六度变平行八、五度；at=12 六度变七度。

`s.claim("invertible", "*", "a t")`

- `voices`（必填）两到四条线的轨名，空格隔开；三条以上两两都查
- `at`（不写 = 8）换位音程：8 八度 15 两个八度 10 十度 12 十二度

### imitation

模仿：各声部先后以同一个开头进来（节奏相同、轮廓相同；允许守调改动一两处）。

`s.claim("imitation", "*", "s a")`

- `voices`（必填）按进入先后写轨名，空格隔开
- `notes`（不写 = 5）至少前几个音相同
- `within`（不写 = 4）相邻两次进入最多隔几小节

### fugue

赋格呈示部：各声部依次以主题、答句进入，答句是主题的正当变形；曲子够长时后三分之一要有主调上的主题。

`s.claim("fugue", "*", "a s", 1)`

- `voices`（必填）按进入先后写轨名，空格隔开
- `subject`（必填）主题长几小节，可带小数；从第一个声部的首音算起
- `answer`（不写 = auto）real/tonal/subdominant 指明答句种类；auto 按惯例查
- `final`（不写 = 是（True））是否要求后三分之一有主调进入

### stretto

赋格的紧接：主题还没唱完，另一部已经进来；倒影、增值、减值的进入也在这里核对。按实际的音认（手写的、守调改过的都认），节奏和每一步的方向都要对；跟着另一部平行三、六度走的只是加厚，不算独立进入。只想核对起了名字的动机隔几拍进来，用 entries。

`s.claim("stretto", "*", "a s", subject="a@A:1", gap=2)`

- `voices`（必填）按进入先后写轨名，后面可加形式：alto soprano:inv tenor:aug（same 原形 inv 倒影 aug 增值 dim 减值 auginv diminv）
- `subject`（可不写）主题在哪：轨名@位置，如 alto@A:1-2；不写就用 fugue 主张里的主题
- `notes`（可不写）核对主题的前几个音；不写就是全部，紧接里常只留主题头
- `gap`（可不写）相邻两次进入隔几拍；各次不同就写成 "4 2 1"
- `overlap`（不写 = 是（True））False = 不要求叠上，只核对进入的形式

### ground

固定低音：同一条低音（或同一串和弦）每 bars 小节原样再来一遍，上面的声部变奏。一轮写成一段的，把连着的几段一起写进位置，如 "A B C"：几段合起来数轮数，都和第一段比。

`s.claim("ground", "*", "b", 4)`

- `track`（必填）低音所在的轨名
- `bars`（必填）一轮几小节
- `by`（不写 = notes）notes 帕萨卡里亚：低音旋律不变；chords 恰空：只有和弦循环不变

## 和声

### cadence

这里停在哪种终止：PAC 完满、IAC 不完满、HC 半（古典要不带七音的原位 V；浪漫派、爵士、流行停在 V7、V7sus4 也算）、PHC 弗里几亚半、DC 阻碍、PC 变格、EC 回避。

`s.claim("cadence", "A:3", "PAC")`

- `type`（必填）终止种类。可选：`PAC`、`IAC`、`HC`、`PHC`、`DC`、`PC`、`EC`、`MC`、`authentic`、`half`、`deceptive`、`plagal`、`phrygian`、`evaded`、`完满`、`不完满`、`半`、`阻碍`、`变格`、`弗里几亚`、`回避`
- `key`（可不写）按哪个调算，不写就用当处的调
- `line`（可不写）以哪条线的落音为准；不写就看当时最高的旋律声部（对唱时主唱在下面，就写明）

### modulation

这一段转到了 to 调，并用 V–I 巩固。

`s.claim("modulation", "A", "G major", "pivot")`

- `to`（必填）新调，如 G major
- `by`（不写 = any）手法：pivot 共同和弦、direct 直接、chromatic 半音进行、enharmonic 等音、common 共同音、any 不限

## 曲式

### plan

句表：a4:HC a'4:PAC。核对句长之和、每句的终止或落音、同字母的开头是否真的相同。

`s.claim("plan", "A", "a4:HC a'4:PAC")`

- `text`（必填）句 = 字母+小节数[+扩充][:终止[@调]][^叠接]，如 a4:HC a'4+2:PAC
- `line`（可不写）旋律看哪条线：轨名；几条轮流唱的用 + 连起来，如 oud+qanun。空 = 旋律角色里这时唱得最多的那条

### shape

全曲曲式：曲式名 + 功能=位置 + top= + end=。核对各部分的次序与次数、骨架、最高点、结尾方式。

`s.claim("shape", "*", "ternary A=X:1-4 B=X:5-8 A'=X:9-12 end=PAC")`

- `text`（必填）如 ternary A=a B=b top=b:3 end=PAC；end=1 是末音落在主音（第 1 级）
- `line`（可不写）旋律看哪条线：轨名；几条轮流唱的用 + 连起来，如 oud+qanun。空 = 旋律角色里这时唱得最多的那条

## 旋律与词曲

### contour

这一段旋律的轮廓。

`s.claim("contour", "A", "arch")`

- `shape`（必填）arch 拱 valley 谷 rise 升 fall 降 wave 波浪 axis 绕着一个音 terrace 一层层抬高
- `line`（可不写）哪一轨，缺省为主旋律

### peak

这一段的最高音只出现一次，并且落在指定的小节。

`s.claim("peak", "A", 2)`

- `bar`（可不写）从这一段数起的第几小节；不写就只查唯一
- `line`（可不写）哪一轨，缺省为主旋律

### tune

这里原样引用一段旋律（可移调、可整体放大缩小、可加装饰记号）。

`s.claim("tune", "A", "1 1 5 5 | 6 6 5 -")`

- `text`（必填）网格谱，如 "1 1 5 5 | 6 6 5 -"
- `line`（可不写）哪一轨，缺省为任何一条线

### hook

这个短句是记忆点：在这一段里至少出现几次（移调、调内模进都算，五声性的调按五声的级数模进也算；几条线同时唱只算一次），还可以说好多早就唱完第一遍、总共占全段几成。

`s.claim("hook", "A", "[5 5] 6 5 3")`

- `text`（必填）网格谱，只写每一遍都不变的那几个音：弱起、句尾会变就别写进去，写了就只认一模一样的那几遍
- `times`（不写 = 3）至少几次
- `by`（可不写）第几秒之前要完整唱过一遍，从开声算起；空 = 不核对
- `share`（可不写）各遍加起来至少占这一段时间的几成，如 .25；空 = 不核对

### singable

这条旋律谁都能唱：音域、跳进、一口气都在范围内。

`s.claim("singable", "A", "child")`

- `who`（不写 = crowd）child 儿童 crowd 大众 trained 专业
- `line`（可不写）哪一轨，缺省为主旋律

### tones

词曲相合：相邻两字的字调与旋律走反的不超过几成。

`s.claim("tones", "A")`

- `max`（不写 = 0.25）反向比例上限；粤语用 .05
- `line`（可不写）哪一轨

### rhyme

各句末字按这个格式押韵（同一字母同韵，X 不管；按十三辙，前后鼻音不通押）。句按歌词的停顿算：休止、标点或 ||，不看 plan。

`s.claim("rhyme", "A", "AA")`

- `scheme`（必填）如 AABA、XAXA
- `line`（可不写）哪一轨

## 节奏

### polyrhythm

复节奏：两个声部在同一段时长里各自等分，等分数互质，同起同落。

`s.claim("polyrhythm", "A", "3:2", "a", "b")`

- `ratio`（必填）几对几，如 3:2（前一个数是 a 的等分数）
- `a`（必填）轨名，鼓件写 轨.鼓件
- `b`（必填）另一条轨
- `beats`（可不写）一轮占几个四分音符，默认一小节

### metric_modulation

节拍转换：换段处旧速度的某个时值等于新速度的某个时值，新 BPM = 旧 BPM × 新时值 ÷ 旧时值。

`s.claim("metric_modulation", "B", "e", "e")`

- `old`（必填）旧速度里的时值：q e s，可加 . 或 3 5 6 7，如 e3 = 三连八分
- `new`（必填）新速度里与它等长的时值

### clave

这一段的 clave 方向与种类：响棒、鼓壳、钢琴顽固型都要和它一致。

`s.claim("clave", "A", "3-2")`

- `dir`（必填）从哪一侧开始。可选：`3-2`、`2-3`
- `type`（不写 = son）种类。可选：`son`、`rumba`、`bossa`
- `note`（不写 = 8）8 = 一侧占一小节 4/4（八分记谱）；16 = 一侧占半小节 4/4 或一小节 2/4

### gap

这些小节的某一格没有任何起音：全体让开的洞、一直留空的一击。只查起音，不查从前面延过来的长音。

`s.claim("gap", "A", 4)`

- `step`（必填）第几格，从 1 数起
- `of`（可不写）一小节分几格；不写 = 拍数
- `tracks`（不写 = *）只查哪几轨，逗号隔开
- `but`（可不写）哪几轨可以响，逗号隔开

### meter_feel

听感上的节拍与记谱不同：half 半速反拍、double 倍速反拍，或写一个拍号（如 4/4 里 3+3+2/8、3/4 里 3/2 的赫米奥拉）。

`s.claim("meter_feel", "A", "half")`

- `feel`（必填）half、double，或一个拍号

### groove

这一段的律动就是某个有名字的型：核对拍号、速度与骨架击点（四分之三以上的小节做到；加花可以破）。

`s.claim("groove", "A", "one_drop")`

- `name`（必填）型名。可选：`backbeat`、`four_floor`、`one_drop`、`skank`、`ska`、`dembow`、`habanera`、`tresillo`、`samba`、`baiao`、`half_time`、`dnb`、`two_step`、`bo_diddley`、`two_feel`、`waltz`、`polonaise`、`siciliana`、`rock_68`、`linear`、`shuffle`

## 爵士与流行

### blues

这一段是布鲁斯：小节数与第 1、5、9 小节等处的支柱和弦对得上所选曲型。

`s.claim("blues", "*", "12")`

- `type`（不写 = 12）12 基本型｜jazz 爵士型（9–10 小节 ii–V）｜minor 小调型｜bird 波普型｜8 八小节｜16 十六小节

### reharm

这一段是在原进行上重配的和声：和弦确有改动，旋律每个停住的音在新和弦里都站得住，落点仍回到原来的和弦。

`s.claim("reharm", "*", "IV | V7 | I")`

- `original`（必填）原来的和弦进行，写法同 s.chords，如 "Imaj7 | vi7 | ii7 | V7"
- `end`（不写 = same）最后一个和弦：same 根音与原来一致｜free 有意改了落点

## 配器与人声

### double

一轨加倍另一轨：起音相同，音高始终差固定的半音数（0 同度、12 高八度、-12 低八度）。

`s.claim("double", "A", "vn", "fl", 12)`

- `of`（必填）被加倍的轨
- `by`（必填）加倍它的轨
- `semis`（不写 = 0）高几个半音

### layers

这一段同时在响的轨数（含鼓）始终在 lo 到 hi 之间：用来保证先薄后厚。

`s.claim("layers", "A", 1, 2)`

- `lo`（必填）最少几轨
- `hi`（必填）最多几轨

### open_strings

这里的每个音都是这件弓弦（弹拨）乐器某根空弦的本音，没有按、没有推；弓拉的，同时的几个音要落在相邻的弦上。

`s.claim("open_strings", "A", "vn")`

- `by`（必填）哪一轨
- `harmonics`（不写 = 否（False））空弦上的自然泛音也算，写成 {harmonic 几}

### handoff

旋律从一轨接到另一轨：后者进来时，前者的最后一个音还没断（重叠或首尾相接），接口音程不超过一个八度。

`s.claim("handoff", "A", "ob", "cl")`

- `frm`（必填）先奏的轨
- `to`（必填）接过去的轨

## 中国与世界各传统

### pure_scale

这里所有有音高的声部与和弦只用本调音列（五声就真是五声）。

`s.claim("pure_scale", "*")`

- `line`（可不写）只查某一轨；空 = 全部

### banshi

这段是某种板式：核对拍号、板的位置、散与紧打慢唱。

`s.claim("banshi", "*", "流水")`

- `name`（必填）板式名；摇板就是紧打慢唱：伴奏每拍都打，唱得稀。可选：`慢板`、`一板三眼`、`原板`、`二六`、`一板一眼`、`流水`、`快板`、`垛板`、`有板无眼`、`加赠板`、`散板`、`导板`、`哭头`、`摇板`

### luogu

这里打的就是这段锣鼓经：仓=大锣铙钹小锣同击，才=铙钹小锣，台令=小锣，七扑=铙钹，匡顷=大锣，大八打扎=板鼓或板，乙=空。

`s.claim("luogu", "*", "仓 台 才 台")`

- `text`（必填）字谱，空格分字、| 分小节，每小节的字均分

### yuyaowei

鱼咬尾：下一句从上一句的末音开始（可差八度）。

`s.claim("yuyaowei", "*")`

没有参数。

### zhisheng

支声：几条线是同一骨干的繁简变体，强拍合、中间分（江南丝竹、阿拉伯 takht）。

`s.claim("zhisheng", "*", "lead+c")`

- `lines`（必填）轨名，用 + 连，如 "笛+二胡+琵琶"

### kuyin

秦腔的苦音或欢音：以宫为 1，苦音重 4 与 b7（可微升微降），欢音重 3 与 6。

`s.claim("kuyin", "*", "苦音")`

- `which`（不写 = 苦音）哪一种。可选：`苦音`、`欢音`
- `gong`（可不写）宫音音名，如 G；空 = 按调名推

### xuangong

这里从前一段旋宫：清角为宫 = 往下五度（4 代 3），变宫为角 = 往上五度（7 代 1）。

`s.claim("xuangong", "A:3-4", "清角为宫")`

- `how`（必填）哪一种。可选：`清角为宫`、`变宫为角`

### tala

这里走某个 tala：长度是整圈，每圈的 sam 有击点（塔布拉，或南印守拍的击掌 clap），空拍段不打低音开音（三分之一以上的圈打了才报）。

`s.claim("tala", "*", "tintal")`

- `name`（必填）tala 名。可选：`tintal`、`ektal`、`jhaptal`、`rupak`、`dadra`、`keherwa`、`deepchandi`、`chautal`、`dhamar`、`tivra`、`adi`
- `matra`（不写 = 1.0）一拍 matra 等于几个四分音符

### tihai

tihai：同一句原样三遍、两处间隔相等，末一击落在 sam。算式 3P+2G = 到 sam 的格数+1（P 含末击）。位置只写三遍所在的小节，连成一段：末击落在紧接着的下一小节头也会看到，不用把那一小节另写进位置。

`s.claim("tihai", "*", "d")`

- `line`（必填）旋律轨或鼓轨名
- `cycle`（不写 = 0.0）一圈多少四分音符，从罩着这里的 tala 主张的起点数起，没有就从所在段落的起点数；0 = 落在小节头即可

### pakad

这里出现了该 raga 的特征句（八度内移位、重复音不计）。

`s.claim("pakad", "*")`

- `phrase`（可不写）自己给特征句，如 "N R G"；空 = 用 yue/modes.py 收录的

### iqa

这里打某个 iqa 或 usul：每圈 dum 的位置与骨架完全一致，骨架里的 tek 都在（空处可用 ka 加花）。

`s.claim("iqa", "*", "maqsum")`

- `name`（必填）节奏圈名。可选：`maqsum`、`duyek`、`baladi`、`saidi`、`masmudi_kabir`、`malfuf`、`ayyub`、`khaleeji`、`fallahi`、`chiftetelli`、`samai_thaqil`、`samai_darij`、`yuruk_semai`、`sofyan`、`wahda`、`aksak`、`devr_i_hindi`

### jins

这段旋律在某个 jins 里：八成以上的音属于它，并停在它的主音或 ghammaz。

`s.claim("jins", "*", "bayati", "D")`

- `name`（必填）jins 名。可选：`rast`、`bayati`、`hijaz`、`nahawand`、`kurd`、`ajam`、`saba`、`sikah`、`huzam`、`nikriz`、`nahawand_murassa`、`jiharkah`、`athar_kurd`、`saba_zamzam`
- `on`（必填）jins 的主音，如 G、Eqb
- `line`（可不写）看哪条线（轨名）；空 = 这一段里旋律角色唱得最多的那条

### colotomy

锣点结构：T=kethuk p=kempyang P=kempul N=kenong G=大锣 W=空（wela）。

`s.claim("colotomy", "*", "lancaran", map="G=tamtam N=muyu P=dagu T=woodblock_lo")`

- `form`（必填）曲式。可选：`lancaran`、`ketawang`、`ladrang`
- `map`（不写 = G=gong）记号=鼓件名、轨名或乐器名，如 "G=tamtam N=kenong P=kempul T=woodblock_lo"；G=gong 自动找大锣
- `beat`（不写 = 1.0）一个骨干拍等于几个四分音符

### pathet

调式 pathet：大锣同拍的骨干音不落在该回避的音；barang 用 7 不用 1（各地师承有出入，按 Wikipedia Pathet 的表）。

`s.claim("pathet", "*", "slendro manyura")`

- `name`（必填）如 slendro manyura。可选：`slendro nem`、`slendro sanga`、`slendro manyura`、`pelog lima`、`pelog nem`、`pelog barang`

### irama

密度层级：加花声部每个骨干音对应几下（lancar 1、tanggung 2、dados 4、wilet 8、rangkep 16）。

`s.claim("irama", "*", "dados", "c", "lead")`

- `level`（必填）层级。可选：`lancar`、`tanggung`、`dados`、`wilet`、`rangkep`
- `line`（必填）加花轨（如 peking）
- `bone`（必填）骨干轨

### kotekan

巴厘交织：polos 与 sangsih 合起来填满每一格，单独任何一部都有空，同时出声要么同音要么是固定的和音且不超过三成半。

`s.claim("kotekan", "*", "lead", "c")`

- `polos`（必填）轨
- `sangsih`（必填）轨
- `unit`（不写 = 0.25）一格几个四分音符

## 二十世纪以来

### row

十二音（或任意长度的）音列：每个声部的音级次序必须是所列音列的 P/I/R/RI 某一移位，一次走完再接下一次。同音紧接重复、颤音、两音摆动不算违例；同时起音的几个音不分先后，但次序号要相连；前一次的末几音可兼作下一次的头几音。

`s.claim("row", "A", "0 1 6 7 t e 5 4 3 2 9 8")`

- `row`（必填）音列本身："0 1 6 7 t e 5 4 3 2 9 8"（0=C）或 "E F G Db …"
- `form`（可不写）用到的形式，按陈述次序："P4 I10"；空 = 48 式里任一
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看
- `split`（不写 = 0）把音列切成几音一段、各段可以同时进行（分割）；0 = 不切。可选：`0`、`2`、`3`、`4`、`6`
- `repeat`（不写 = 否（False））一次陈述内可以回头反复已出现的音（固定音型）
- `cut`（不写 = 否（False））末尾故意断在半路
- `combo`（不写 = 0）几条线同位的几音一段合起来凑满十二音（6 = 六音组合性，两条线）。可选：`0`、`3`、`4`、`6`
- `derived`（不写 = 0）音列本身由几音的同一集合类派生。可选：`0`、`2`、`3`、`4`、`6`

### setclass

这里的音属于某个集合类。of：all=这一段全部音合起来；chord=每个纵响；line=每条线由它的片段连成；mix=和弦与旋律都由它构成。

`s.claim("setclass", "A", "4-Z15")`

- `set`（必填）"0146"、"4-Z15" 或音级表
- `of`（不写 = all）看哪一维。可选：`all`、`chord`、`line`、`mix`
- `rel`（不写 = =）= 正好是；sub 是它的子集；super 包含它
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看
- `min`（不写 = 0.0）至少多大比例符合；默认 all/chord 要全部，line/mix 要六成的音

### mlt

有限移位调式：音全在梅西安第 1–7 调式（1=全音阶，2=八声音阶）或增音阶等的某一个移位里；弱位短时值的级进外音不算。

`s.claim("mlt", "A", 2)`

- `mode`（必填）1–7，或 whole_tone、octatonic、augmented…
- `on`（可不写）移位：起始音名，如 D；空 = 自动认
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### nonretrograde

非逆行节奏：每条线的时值序列（含休止）正着读、倒着读一样。

`s.claim("nonretrograde", "A")`

- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### serial

整体序列：同一个音级（或同一个音高）每次出现都用同样的时值、力度、奏法。

`s.claim("serial", "A")`

- `by`（不写 = pc）映射的键：音级，或具体音高（《时值与力度的模式》那种）。可选：`pc`、`pitch`
- `of`（不写 = dur vel）序列化了哪几项："dur vel art" 任选
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### cycle

音程循环：这条线相邻两音（或和弦根音）始终相隔同一个音程级。

`s.claim("cycle", "A", 4)`

- `n`（必填）音程级：1 半音 2 全音 3 小三 4 大三 5 四五度 6 三全音
- `of`（不写 = line）看旋律音还是和弦根音。可选：`line`、`root`
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### acentric

没有中心音：没有哪个音级在时值上独大。

`s.claim("acentric", "*")`

- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### planing

平行和声：和弦整块平移。exact=各声部移动同样的半音；diatonic=各声部沿音阶移动同样的级数；mixed=同向移动、各声部相差不过两个半音，个别声部可以不动。

`s.claim("planing", "A", "diatonic")`

- `how`（必填）哪一种平行。可选：`exact`、`diatonic`、`mixed`
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### cluster

音簇：纵响里相邻的音一个挨一个，中间没有缝。any=相邻不超过全音；chromatic=全是半音；diatonic=同一自然音阶里相邻；pentatonic=黑键一类五声里相邻；quarter=四分音。

`s.claim("cluster", "A", "chromatic")`

- `how`（不写 = any）哪一种簇。可选：`any`、`chromatic`、`diatonic`、`pentatonic`、`quarter`
- `n`（不写 = 3）至少几个音
- `by`（可不写）键盘怎么按：手指每手至多 5 键、手掌约一个八度、前臂约两个八度。可选：``、`fingers`、`palm`、`forearm`
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### quartal

四度（或五度）叠置：纵响按四度叠起来。转位（四度变二度、五度）和 So What（三个四度加顶上一个大三度）都算；能听成三度叠置的不算。

`s.claim("quartal", "A")`

- `how`（不写 = quartal）四度叠还是五度叠。可选：`quartal`、`quintal`
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### polytonal

复调性：两层以上同时各在各的调里，合起来不能归成一个调。

`s.claim("polytonal", "A", "a=C major; b=F# major")`

- `keys`（必填）哪轨在什么调："rh=C major; lh=F# major"

### mirror

镜像和声：每个纵响以轴为镜面上下对称。real=半音对称（八度也对应）；pc=只看音级；tonal=沿音阶的级数对称。给 lag 时改查两条线：b 比 a 晚 lag 拍、逐音倒影。

`s.claim("mirror", "A")`

- `axis`（可不写）轴："D4"、"D4/Eb4"（两音正中）；空 = 各和弦以自己的中心为轴；写了 lag 时必填
- `how`（不写 = real）哪种对称。可选：`real`、`pc`、`tonal`
- `lag`（不写 = 0.0）镜像卡农晚几拍（四分音符）
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### pandiatonic

泛自然音：只用一个自然音阶的音，自由叠置，没有属—主的功能终止。

`s.claim("pandiatonic", "A")`

- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### phase

相位过程：follower 奏与 leader 相同的循环型，相对位置每次错开同样的一小步（或用略短的循环连续漂移）；中间的加速过渡可以有。

`s.claim("phase", "A", "a", "b")`

- `leader`（必填）不动的那一轨
- `follower`（必填）移位的那一轨
- `step`（不写 = 0.0）每次错开几个四分音符；0 = 只要每次相等
- `cell`（不写 = 0.0）循环型长几个四分音符；0 = 自动认

### process

极简的加减过程。additive=每遍比上一遍多几个音（可先原样重复几遍）；subtractive=每遍少几个；arch=先加后减；buildup=循环长度不变，逐遍用音填休止；reduction=反过来；augment=同一串音每遍按同样的差或同样的比变长（或变短）。

`s.claim("process", "A", "additive", 1)`

- `how`（必填）哪种过程。可选：`additive`、`subtractive`、`arch`、`buildup`、`reduction`、`augment`
- `by`（不写 = 0）每遍加减几个音；0 = 不限
- `cycle`（不写 = 0.0）buildup/reduction 的循环长几个四分音符；0 = 一小节
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### micropoly

微复调：许多声部挤在一起、各走各的，听不出单条线，只听到一团在动的声音。

`s.claim("micropoly", "A", lines="v1+v2+v3+v4+v5+v6")`

- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### spectrum

频谱和声：每个音都落在同一个基音的分音上。harmonic=f0·n^s；sub=f0/n（下泛音）；fm=|f0±k·m|（调频、环调的边频）。

`s.claim("spectrum", "A", "C2")`

- `f0`（必填）基音（fm 时为载波）："C2"、"C2+14c" 或 "65.4Hz"
- `how`（不写 = harmonic）哪种频谱。可选：`harmonic`、`sub`、`fm`
- `stretch`（不写 = 1.0）s：1 为谐波，>1 拉伸
- `m`（可不写）fm 的调制频率：音名或 Hz
- `tol`（不写 = 0.0）容差（音分）；0 = 合成器 6、原声乐器 26（四分音记谱的误差）；只要平均律近似写 50
- `top`（不写 = 40）最高用到第几分音
- `lines`（可不写）哪些轨：""各轨分别看，"a b" 只看这几轨，"a+b" 合起来看

### beating

两轨同名的音故意差一点点，拍频是所说的赫兹数（甘美兰成对调音、有意的拍）。

`s.claim("beating", "A", 6, "a", "b")`

- `hz`（必填）每秒拍几次
- `a`（必填）一轨
- `b`（必填）另一轨
- `tol`（不写 = 0.6）容差（赫兹）
