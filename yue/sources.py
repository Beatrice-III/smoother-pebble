"""型的来历：每个有公认写法的型，照哪一页谱例、哪本书核对。抄本是从出处另外抄来的，由程序和型库逐点比对，两边不许悄悄走样。

状态：核实 = 抄本逐点对上；变体 = 有出处，但别处另有写法，或只核对了其中几行，其余是归纳；未核实 = 有公认写法，却没找到能逐点对照的出处；自拟 = 本来就没有唯一写法，只是一种编法。
抄本：行=格子，/ 分小节；a+b 是几行合起来看；> 开头表示型库在抄本之外另加了点缀；* 是织体的全部起音。
“必须”级的规则只准拿逐点核对过的行当依据，用 proven("salsa_32", "cascara") 取：抄本撤了，规则就装不起来。
改型库、改抄本之后跑 python -m yue.sources：逐点比对全部的型、raga、木卡姆、音阶、塔拉、iqa、锣圈，并报各有多少核实。
"""
from fractions import Fraction
from .grid import P, YueError

STATUS = ("核实", "变体", "未核实", "自拟")
W = "https://en.wikipedia.org/wiki/"
PAGE = {   # 键: (书名或网页名, 网址)
    "fernandez": ("Fernandez：Latin Percussion Clinic 讲义第 8、9、14 页（Clark College）", "https://www.clark.edu/about/arts-events/music/jazz_festival/documents/latinpercussionclinicfernandez2020.pdf"),
    "rendon": ("Rendón：Etudes for Latin Percussion Ensemble 样张第 12、13、17 页", "https://hudsonmusic.com/wp-content/uploads/etudesforlatinpercussionensemble-sample.pdf"),
    "fonseca": ("da Fonseca & Weiner：Brazilian Rhythms for Drumset 样张第 10、11 页", "https://hudsonmusic.com/wp-content/uploads/brazilianrhythmsdrumset-sample.pdf"),
    "brazilgroove": ("Brazilian Groove Book 样张第 20 页", "https://hudsonmusic.com/wp-content/uploads/braziliangroovebook-sample.pdf"),
    "forro": ("That Drum Blog：A forró primer, part 2 – Baião", "https://thatdrumblog.blogspot.com/2023/11/a-forro-primer-part-2-baiao.html"),
    "clave": ("Wikipedia：Clave (rhythm)", W + "Clave_(rhythm)"), "timbales": ("Wikipedia：Timbales（铃型谱例）", W + "Timbales"), "bell": ("Wikipedia：Bell pattern", W + "Bell_pattern"),
    "guajeo": ("Wikipedia：Guajeo", W + "Guajeo"), "tumbao": ("Wikipedia：Tumbao", W + "Tumbao"), "guaguanco": ("Wikipedia：Guaguancó", W + "Guaguanc%C3%B3"), "mozambique": ("Wikipedia：Mozambique (music)", W + "Mozambique_(music)"),
    "tresillo": ("Wikipedia：Tresillo (rhythm)", W + "Tresillo_(rhythm)"), "merengue": ("Wikipedia：Merengue music", W + "Merengue_music"), "cumbia": ("Wikipedia：Cumbia", W + "Cumbia"), "bossa": ("Wikipedia：Bossa nova", W + "Bossa_nova"),
    "milonga": ("Wikipedia：Milonga (music)", W + "Milonga_(music)"), "bodiddley": ("Wikipedia：Bo Diddley beat", W + "Bo_Diddley_beat"), "shuffle": ("Wikipedia：Shuffle beat", W + "Shuffle_beat"), "halftime": ("Wikipedia：Half-time (music)", W + "Half-time_(music)"),
    "purdie": ("Wikipedia：Bernard Purdie", W + "Bernard_Purdie"), "blast": ("Wikipedia：Blast beat", W + "Blast_beat"), "disco": ("Wikipedia：Disco", W + "Disco"), "onedrop": ("Wikipedia：One drop rhythm", W + "One_drop_rhythm"),
    "reggae": ("Wikipedia：Reggae", W + "Reggae"), "ska": ("Wikipedia：Ska", W + "Ska"), "backbeat": ("Wikipedia：Backbeat", W + "Beat_(music)#Backbeat"), "waltz": ("Wikipedia：Waltz (music)", W + "Waltz_(music)"), "oompah": ("Wikipedia：Oom-pah", W + "Oom-pah"),
    "stride": ("Wikipedia：Stride", W + "Stride_(music)"), "alberti": ("Wikipedia：Alberti bass", W + "Alberti_bass"), "walking": ("Wikipedia：Bassline（Walking bass）", W + "Walking_bass"), "comping": ("Wikipedia：Comping (jazz)", W + "Comping_(jazz)"),
    "green": ("Wikipedia：Freddie Green", W + "Freddie_Green"), "garland": ("Jazz-Library：Red Garland", "https://jazz-library.com/articles/red-garland/"),
    "tarantella": ("Wikipedia：Tarantella", W + "Tarantella"), "polonaise": ("Wikipedia：Polonaise", W + "Polonaise"), "mazurka": ("Wikipedia：Mazurka", W + "Mazurka"), "siciliana": ("Wikipedia：Siciliana", W + "Siciliana"), "gigue": ("Wikipedia：Gigue", W + "Gigue"),
    "gavotte": ("Wikipedia：Gavotte", W + "Gavotte"), "bourree": ("Wikipedia：Bourrée", W + "Bourr%C3%A9e"), "minuet": ("Wikipedia：Minuet", W + "Minuet"), "bolero": ("Ravel：Boléro 总谱；Wikipedia：Boléro", W + "Bol%C3%A9ro"),
    "bulerias": ("Wikipedia：Bulerías", W + "Buler%C3%ADas"), "compas": ("Wikipedia：Compás", W + "Comp%C3%A1s"), "kalamatianos": ("Wikipedia：Kalamatianos", W + "Kalamatianos"), "euclid": ("Toussaint：The Euclidean Algorithm Generates Traditional Musical Rhythms（2005）", "https://archive.bridgesmathart.org/2005/bridges2005-47.pdf"),
    "sambareggae": ("Wikipedia：Samba-reggae", W + "Samba-reggae"), "colotomy": ("Wikipedia：Colotomy", W + "Colotomy"), "pathet": ("Wikipedia：Pathet", W + "Pathet"),
    "grids": ("Audio.com：Drum patterns", "https://audio.com/blog/drum-patterns"), "drill": ("Audio.com：How to make a drill beat", "https://audio.com/blog/how-to-make-a-drill-beat"), "amen": ("Elephant Drums：Amen Break（鼓谱）", "https://www.elephantdrums.co.uk/blog/guides-and-resources/amen-break-drum-groove/"),
    "jersey": ("Native Instruments：Jersey club", "https://blog.native-instruments.com/jersey-club/"), "swinghat": ("Modern Drummer 2012-01：Swing Hi-Hat", "https://moderndrummer.com/2012/01/jazz-drummers-workshop-swing-hi-hat/"),
    "swing": ("Wessels：A Fresh Approach to the Drumset 第 60 页", "https://ae.vicfirth.com/wp-content/uploads/FADrumset-swingin-easy.pdf"), "secondline": ("Bonedo：The Meters “Cissy Strut”（二线与 3-2 克拉维）", "https://www.bonedo.de/?p=522093"), "tango": ("Adam Tully：Intro to accompaniment rhythm", "https://adamtully.com/single-post/2017/04/27/intro-to-accompaniment-rhythm"),
    "motown": ("Perry：Unsung Heroes（Popular Music, Stars and Stardom 第 6 章，ANU Press）", "https://press-files.anu.edu.au/downloads/press/n4313/html/ch06.xhtml"), "dancehall": ("MusicRadar：How to program dancehall drum patterns", "https://www.musicradar.com/how-to/how-to-program-dancehall-drum-patterns"), "suite": ("Lumen Learning：Suite", "https://courses.lumenlearning.com/suny-musicappreciationtheory/chapter/suite/"),
    "maqam": ("Maqam World：iqa‘ 各页谱例", "https://www.maqamworld.com/en/iqaa.php"), "maqamat": ("Maqam World：maqam 各页", "https://www.maqamworld.com/en/maqam.php"), "ajnas": ("Maqam World：jins 各页", "https://www.maqamworld.com/en/jins.php"),
    "babayaga": ("BabaYaga Music：Middle Eastern Rhythm Diagrams", "https://www.babayagamusic.com/Music/oriental-dance-rhythm-diagrams-and-descriptions.htm"), "dumbek": ("Wikipedia：Dumbek rhythms", W + "Dumbek_rhythms"), "sofyan": ("TDV İslâm Ansiklopedisi：Sofyan", "https://islamansiklopedisi.org.tr/sofyan"),
    "thekas": ("华盛顿大学 Music 428：Some commonly used Thekas", "https://sites.math.washington.edu/~gangolli/Music428Thekas.html"), "batish": ("RagaNet 第 8 期：Some Popular Tabla Thekas", "https://raganet.com/Issues/8/tabla8.html"), "tala": ("Wikipedia：Tala (music)", W + "Tala_(music)"),
    "tanarang": ("Tanarang：Raag Index 各页", "https://tanarang.com/raag-index/"), "junglism": ("Rāga Junglism：Hindustani Raga Index", "https://ragajunglism.org/ragas/"), "wikiraga": ("Wikipedia：各 raga 条目", W + "List_of_ragas_in_Hindustani_classical_music"),
    "luogu": ("京剧常用锣鼓经（照中国戏曲学院刘越教材整理）", "https://blog.sina.com.cn/s/blog_4ea34ee50102vckr.html"), "luogu2": ("京剧清唱常用锣鼓点", "https://m.163.com/dy/article/FMJEL7LN0534LJ7C.html"), "banshi": ("京剧各种板式及特色：二黄", "https://www.sohu.com/a/166336761_711530"),
    "japan": ("小泉文夫论核音（Hynes-Tawa 译），Music Theory Online 30.4", "https://mtosmt.org/issues/mto.24.30.4/mto.24.30.4.hynestawa.html"), "tetrachords": ("Regional Classification of Traditional Japanese Folk Songs（四种四音列的音程）", "https://dh-abstracts.library.virginia.edu/works/3837"),
    "inscale": ("Wikipedia：In scale", W + "In_scale"), "yoscale": ("Wikipedia：Yo scale", W + "Yo_scale"), "insen": ("Wikipedia：Insen scale", W + "Insen_scale"), "iwato": ("Wikipedia：Iwato scale", W + "Iwato_scale"), "hirajoshi": ("Wikipedia：Hirajōshi scale", W + "Hirajoshi_scale"),
    "rhythmchanges": ("Wikipedia：Rhythm changes", W + "Rhythm_changes"), "blues": ("Wikipedia：Twelve-bar blues", W + "Twelve-bar_blues"), "tritone": ("Wikipedia：Tritone substitution", W + "Tritone_substitution"), "backdoor": ("Wikipedia：Backdoor progression", W + "Backdoor_progression"),
    "sowhat": ("Wikipedia：So What chord", W + "So_What_chord"), "coltrane": ("Wikipedia：Coltrane changes", W + "Coltrane_changes"), "leaves": ("Wikipedia：Autumn Leaves", W + "Autumn_Leaves_(1945_song)"), "axis": ("Wikipedia：I–V–vi–IV progression", W + "I%E2%80%93V%E2%80%93vi%E2%80%93IV_progression"), "royal": ("Wikipedia：Royal road progression", W + "Royal_road_progression")}

# 名 | 状态 | 出处 | 抄本 | 注。两侧的古巴型只写 3-2，2-3 由它对调
_GROOVE = """
son_clave|核实|clave fernandez rendon|clave=x..x..x./..x.x...; bongo_hi+bongo_lo=xxxxxxxx; bongo_lo=......x.|
rumba_clave|变体|clave timbales|clave=x..x...x/..x.x...; cascara=x.xx.x.x/x.x.xx.x|鼓壳行即维基所列第一种廷巴铃型，“出自伦巴鼓壳”；康加是归纳
guaguanco|变体|clave guaguanco|clave=x..x...x/..x.x...; cascara=xx.xxx.x/x.x.xx.x|guagua 照马坦萨斯式；两只低鼓的开音是归纳
salsa|核实|fernandez timbales rendon|clave=x..x..x./..x.x...; cascara=x.xx.x.x/x.x.xx.x; conga_mute+conga_slap+conga_hi=xxxxxxxx; conga_slap=..x.....; conga_hi=......xx; bongo_lo=......x.|三处印的二侧都是 x.x.xx.x；三侧另有 .xx.xx.x、.xxx.x.x（维基第三、四种）
salsa_mambo|变体|rendon bell|clave=x..x..x./..x.x...; cowbell=x.xxx.xx/x.x.x.xx; conga_slap=..x.....; conga_hi=......xx|手铃两处一致；常见的一小节简化型 x.xxx.xx 两侧同形，没有方向；低廷巴与底鼓是归纳
campaneo|核实|fernandez timbales|clave=x..x..x./..x.x...; mambo_bell=.xxxx.xx/x.x.xxxx|维基 Changuito 双铃谱的上一行同形
mozambique|变体|mozambique clave|clave=x..x..x./..x.x...; cowbell=.xx.xx.x/x.x.xx.x|铃型核对过；大鼓、康加是归纳
danzon|核实|timbales|timbale_hi+timbale_lo=x.xx.xx./x.x.x.x.; timbale_lo=......x./......x.|刮瓜是归纳
cinquillo|核实|bell euclid|timbale_hi=x.xx.xx.|
tresillo|核实|tresillo euclid|conga_lo=x..x..x.|
clave_68|核实|clave bell|clave=x.x..x.x.x..; agogo_hi=x.x.xx.x.x.x|
bembe|变体|bell clave|clave=x.x..x.x.x..; agogo_hi=x.x.xx.x.x.x|康加是归纳
bo_diddley|核实|bodiddley clave|kick=x..x..x...x.x...|
habanera|核实|tresillo|kick=x..xx.x.|
songo|未核实||
cha_cha|核实|fernandez rendon|guiro+guiro_short=x.xxx.xx; cha_bell=x.x.x.x.; conga_slap=..x.....; conga_hi=......xx|
bachata|未核实||
merengue|变体|merengue|tambora=x..xx.x.x.x.xxxx|坦波拉核对过；刮瓜与康加是归纳
cumbia|变体|cumbia|guiro_short=x.xxx.xxx.xxx.xx|出处只说刮棒是“长 短短 长”，鼓是归纳
bolero|未核实||
tango|变体|tango|grancassa+snare=>x...x...x...x...; grancassa=x.......x.......|四拍断奏、一三拍重；弱起是归纳
bossa|核实|clave bossa|rim=x..x..x./..x..x..|底鼓取 x..xx..x，即桑巴底鼓放慢一倍
samba|核实|fonseca brazilgroove clave|surdo=....x.......x...; surdo_mute=x.......x.......; tamborim=x.x.xx.x.x.x.xx.; snare=xxxxxxxxxxxxxxxx; shaker=xxxxxxxxxxxxxxxx; agogo_lo=x.x.x....x.x....; agogo_hi=......x......x.x|阿哥哥铃照维基“更常见”的一种，转到与坦博林同侧
samba_kit|变体|brazilgroove|kick=x..xx..xx..xx..x|鼓边与镲是归纳
baiao|变体|forro|surdo+surdo_mute=x..x....x..x....; surdo_mute=x.......x.......; triangle=..x...x...x...x.|第一下捂住、第二下（第 1 拍的第四个十六分）放开；三角铁在每拍反面放开。细枝条那一行是归纳
partido_alto|核实|clave|kick=x....x.x....x.x.; rim=..x......x......|
samba_reggae|变体|clave sambareggae|tamborim=x..x..x...x..x..|3+3+4+3+3 核对过；苏尔多分部是归纳
maracatu|核实|clave bell|agogo_lo=x...x...x...x...; agogo_hi=..x...x..x.x..x.|
ijexa|核实|clave bell|agogo_hi=xx......x.x.....; agogo_lo=...x.xx.....x.x.|
bell_128|核实|bell|agogo_hi=x.x.xx.x.x.x; cabasa=x.xxxxxxxxxx|
agbekor|变体|bell|agogo_hi+agogo_lo=x.x.xx.x.x.x; cabasa=x.xxxxxxxxxx|三面鼓是归纳
gahu|变体|bell|agogo_hi+agogo_lo=x..x..x...x...x.|铃型核对过；首击用低铃、沙铃与鼓是归纳
djembe_kuku|未核实||
afrobeat|未核实||
afrobeats|未核实||
amapiano|未核实||
gqom|未核实||
afro_house|自拟||
second_line|变体|secondline|kick=x..x..x...x.x...|出处只说重音贴 3-2 克拉维，军鼓滚动是归纳
reggae_one_drop|核实|onedrop reggae|kick=........x.......; rim=........x.......|
reggae_steppers|变体|onedrop|kick=x...x...x...x...|维基把这叫 rockers
reggae_rockers|未核实||
dub|自拟||
ska|变体|ska|hat=..x...x...x...x.|出处印的是反拍切音，鼓是通行写法
reggaeton|核实|grids|kick=x...x...x...x...; snare=...x..x....x..x.|
moombahton|变体|grids|snare2=...x..x....x..x.|
dancehall|变体|dancehall|kick+snare=x..x..x.x..x..x.|合起来的 3+3+2 核对过，哪一击归底鼓各家不同
baile_funk|未核实||
soca|未核实||
soca_iron|未核实||
rock_basic|变体|grids|kick=>x.......x.......; snare=....x.......x...; hat=x.x.x.x.x.x.x.x.|基本反拍加一个切分
rock_halftime|变体|grids|snare=........x.......|
rock_driving|自拟||
rock_ballad|自拟||
hard_rock|自拟||
rock_tom_verse|自拟||
indie_dance|自拟||
surf_rock|未核实||
punk|变体|blast|kick=x...x...x...x...; snare=..x...x...x...x.|与 skank beat 同形
d_beat|未核实|||底鼓落点各家记法不一：另有 x..x..x.x..x..x.
metal_groove|自拟||
metal_double_kick|自拟||
metal_gallop|自拟||
reverse_gallop|自拟||
metal_breakdown|自拟||
thrash|核实|blast|kick=x...x...x...x...; snare=..x...x...x...x.|skank beat：传统爆裂放慢一倍
thrash_double|自拟||
blast_beat|核实|blast|kick=x.x.x.x.x.x.x.x.; ride=x.x.x.x.x.x.x.x.; snare=.x.x.x.x.x.x.x.x|
hammer_blast|核实|blast|kick=xxxxxxxx; snare=xxxxxxxx|
bomb_blast|核实|blast|kick=xxxxxxxxxxxxxxxx; snare=x.x.x.x.x.x.x.x.|
gravity_blast|核实|blast|snare=xxxxxxxxxxxxxxxx; kick=xxxxxxxx|
pop_basic|自拟||
pop_ballad|自拟||
pop_16|自拟||
electropop|自拟||
motown|变体|motown|snare=x...x...x...x...|四拍军鼓核对过；底鼓、铃鼓是归纳
gospel|自拟||
gospel_shout|未核实||
new_wave|自拟||
synthwave|自拟||
city_pop|自拟||
guofeng_pop|自拟||
rnb|自拟||
neo_soul|自拟||
funk_basic|自拟||
funk_drummer|自拟||
funk_linear|自拟||
funk_displaced|自拟||
purdie_shuffle|变体|halftime purdie|hat=x.xx.xx.xx.x; snare=>......x.....; kick=>x...........|镲与反拍核对过；幽灵音的疏密、底鼓补音各家不同
disco|核实|disco grids|kick=x...x...x...x...; snare=....x.......x...; openhat=..x...x...x...x.|
disco_16|变体|disco|kick=x...x...x...x...; snare=....x.......x...; hat+openhat=xxxxxxxxxxxxxxxx|康加、铃鼓是归纳
house|核实|grids|kick=x...x...x...x...; clap=....x.......x...; openhat=..x...x...x...x.|
deep_house|自拟||
tech_house|自拟||
techno|变体|grids|kick=x...x...x...x...|
minimal_techno|自拟||
hard_techno|自拟||
trance|自拟||
psytrance|未核实||
future_bass|自拟||
uk_garage|核实|grids|kick=x.........x.....; snare=....x.......x...|镲与鼓边是归纳
jersey_club|核实|jersey|kick=x...x...x..x..x.|
dnb|核实|grids|kick=x.........x.....; snare=....x.......x...|
liquid_dnb|自拟||
jungle|变体|amen|kick=x.x.......xx..../x.x.......x.....|Amen 的缩写
amen|核实|amen|kick=x.x.......xx..../x.x.......xx..../x.x.......x...../..xx......x.....; snare=....x..x.x..x..x/....x..x.x..x..x/....x..x.x....x./.x..x..x.x....x.; ride=x.x.x.x.x.x.x.x./x.x.x.x.x.x.x.x./x.x.x.x.x.x.x.x./x.x.x.x.x...x.x.; crash=................/................/................/..........x.....|
breakbeat|自拟||
dubstep|变体|grids|snare=........x.......|
trap|变体|grids|clap=........x.......|
trap_soul|自拟||
boom_bap|变体|grids|kick=>x......x..x.....; snare=....x.......x...|
lofi|自拟||
west_coast|自拟||
drill|核实|drill|snare=........x......./............x...; hat=>x..x..x.x..x..x./x..x..x.x..x..x.|
phonk|自拟||
jazz_swing|核实|swing|ride=x.xxx.xx; pedalhat=..x...x.; kick=xxxx|
jazz_uptempo|变体|swing|ride=x.xxx.xx; pedalhat=..x...x.|军鼓、底鼓点缀是归纳
jazz_two_feel|自拟||
big_band|核实|swinghat swing|openhat=x...x...; hat=..xx..xx|
brush_ballad|未核实||
brush_swing|变体|swing|brush_tap=x.xxx.xx|扫圈手法是归纳
shuffle|变体|shuffle|hat=xxxxxxxx; snare=>..x...x.|德州式两手同打；维基印的是军鼓二四
slow_blues|变体|shuffle|hat=xxxxxxxxxxxx; snare=...x.....x..; kick=>x.....x.....|
doo_wop|核实|shuffle|ride=xxxxxxxxxxxx; snare=...x.....x..; kick=x.....x.....|
ballad_68|自拟||
rock_68|自拟||
irish_jig|未核实||
slip_jig|未核实||
waltz|核实|waltz|kick=x...........; snare=....x...x...|
waltz_pop|自拟||
jazz_waltz|未核实||
bolero_ravel|核实|bolero|snare=x..xxxx..xxxx..x../x..xxxx..xxxxxxxxx|
jazz_54|自拟||
prog_78|自拟||
odd_78_232|自拟||
rock_54|自拟||
rock_74|自拟||
jazz_74|自拟||
march|自拟||
military_cadence|自拟||
polka|变体|oompah|kick=x...x...; snare=..x...x.|
country_train|未核实||
country_two_step|自拟||
maqsum|核实|maqam|darbuka_dum=x...x...; darbuka_tek=.x.x..x.|
baladi|核实|maqam babayaga|darbuka_dum=xx..x...; darbuka_tek=...x..x.|
saidi|核实|maqam|darbuka_dum=x..xx...; darbuka_tek=.x....x.|
malfuf|核实|maqam babayaga|darbuka_dum=x.......; darbuka_tek=...x..x.|
ayoub|核实|maqam dumbek|darbuka_dum=x...x...; darbuka_tek=......x.; darbuka_ka=...x....|
samai_thaqil|核实|maqam|darbuka_dum=x....xx...; darbuka_tek=...x...x..|
aksak_98|核实|maqam|darbuka_dum=x...x....; darbuka_tek=..x...x.x|即 aqsaq 第一式；第二式第 6 格多一下 düm
aksak_78|变体|kalamatianos|darbuka_dum=x......|3+2+2 的分组核对过，tek 是归纳
rachenitsa_78|变体|euclid|tambourine=x.x.x..|2+2+3 的分组核对过，击法是归纳
masmoudi|核实|maqam|darbuka_dum=x.x...../x.......; darbuka_tek=......x./....x.x.|
fallahi|核实|babayaga|darbuka_dum=x...x...; darbuka_tek=.x.x..x.|Maqam World 印的是 D ka T ka D . T .
khaleeji|核实|babayaga|darbuka_dum=x..x....; darbuka_tek=......x.|
chiftetelli|核实|maqam|darbuka_dum=x......./x.x.....; darbuka_tek=..xx.xx./....x...|
sofyan|变体|sofyan|darbuka_dum+darbuka_tek+darbuka_ka=x...x.x.|出处只写四拍三击；2+1+1 的时值是通行口诀
yuruk_semai|核实|maqam|darbuka_dum=x..x..; darbuka_tek=.xx.x.|
samai_darij|核实|maqam babayaga|darbuka_dum=x.....; darbuka_tek=..x.x.|
devr_i_hindi|核实|maqam|darbuka_dum=x..x...; darbuka_tek=.xx..x.|
wahda|核实|maqam|darbuka_dum=x.......; darbuka_tek=...x..x.|
tintal|核实|thekas batish|tabla_na=x..x/x..x/x..x/x..x; tabla_tin=.xx./.xx./.xx./.xx.; baya_ge=xxxx/xxxx/x.../.xxx|
keherwa|核实|thekas batish|tabla_na=x.x.x..x; tabla_te=...x....; tabla_tin=......x.; baya_ge=xx....x.; baya_ke=.....x..|
dadra|核实|thekas batish|tabla_na=x.xx.x; tabla_tin=.x..x.; baya_ge=>xx.x..|
deepchandi|核实|thekas|tabla_na=x..xx..x..xx..; tabla_tin=.x...x..x...x.; baya_ge=xx.xx.....xxx.|
rupak|核实|thekas batish|tabla_tin=xx.x.x.; tabla_na=..x.x.x; baya_ge=...x.x.|
jhaptal|核实|thekas batish|tabla_tin=x.xx.x.xx.; tabla_na=.x..x.x..x; baya_ge=x.xx...xx.|
ektal|核实|thekas batish|tabla_tin=x...x.../......../x......./......../......../x.......; baya_ge=x...x.../x.x...../......../......../x.x...../x.......|
adi_tala|核实|tala|clap=x.../x.x.|手指计拍与翻手只轻点
bhangra|未核实||
solea|核实|compas|clap=xxx/xxx/xxx/xxx|重音 3 6 8 10 12 另由自检核对
bulerias|核实|bulerias compas|cajon=x..x..x.x.x.|
tarantella|核实|tarantella|tambourine=xxxxxx; grancassa=x..x..|
polonaise|核实|polonaise|snare=x.xxx.x.x.x.|
manban|核实|banshi|ban=x...|
yuanban|核实|banshi|ban=x.|
erliu|未核实||
liushui|核实|banshi|ban=x|
kuaiban|核实|banshi|ban=x|
yaoban|变体|banshi|ban=x|出处写“紧拉慢唱”，拍拍有板是通行说法
sanban|自拟||
chong_tou|核实|luogu|daluo=x.; naobo=xx; xiaoluo=xx|只核对字谱“仓才”，时值是近似
jijifeng|核实|luogu|daluo=x.x.; naobo=xxxx; xiaoluo=xxxx|字谱“仓才”反复；时值是近似
man_changchui|核实|luogu luogu2|daluo=x...x...; naobo=xx.xxx.x; xiaoluo=x.x.x.x.|字谱“仓七台七”反复
kuai_changchui|核实|luogu|daluo=x...; naobo=xx.x; xiaoluo=x.x.|
chou_tou|核实|luogu2 luogu|daluo=x.......; naobo=x...x...; xiaoluo=x.xxxx.x|字谱“仓 台台 才台 乙台”
si_ji_tou|核实|luogu luogu2|daluo=..../x.../x.../x.../x...; naobo=..../x.../x.x./x.x./x...; xiaoluo=...x/x.../x.xx/xxxx/x...|各派另有加花；“大台”的大是板鼓
lancaran|核实|colotomy|gong_ageng=..../..../..../...x; kenong=...x; kempul=..../.x../.x../.x..; kethuk=x.x.|
ketawang|核实|colotomy|gong_ageng=..../..../..../...x; kenong=..../...x; kempul=..../..../...x/....; kethuk=.x..; kempyang=x.x.|
ladrang|核实|colotomy|gong_ageng=..../..../..../..../..../..../..../...x; kenong=..../...x; kempul=..../..../...x/..../...x/..../...x/....; kethuk=.x..; kempyang=x.x.|
taiko_matsuri|未核实||
taiko_oroshi|未核实||
wuxia_epic|自拟||
wuxia_chase|自拟||
trailer_epic|自拟||
action_hybrid|自拟||
cinematic_pulse|自拟||
ambient_minimal|自拟||
ambient_ritual|自拟||
"""
_COMP = """
alberti|核实|alberti|*=xxxxxxxx|低 高 中 高
alberti_16|核实|alberti|*=xxxxxxxxxxxxxxxx|
montuno_23|核实|guajeo|*=x.xx.x.x/.x.x.x.x|
montuno_32|核实|guajeo|*=.x.x.x.x/x.xx.x.x|
montuno_arp_23|变体|guajeo|*=x.xx.x.x/.x.x.x.x|节奏核对过，内声部走法是归纳
montuno_arp_32|变体|guajeo|*=.x.x.x.x/x.xx.x.x|节奏核对过，内声部走法是归纳
tumbao_bass|核实|tumbao|*=...x..x./...x..x.|
bossa_guitar|变体|clave bossa|*=>x..x..x./..x..x..|手指走鼓边型；维基另印一种 x.x..x.. 每小节同形
root_fifth_bossa|变体|bossa|*=x..xx..x|
samba_guitar|未核实||
habanera_comp|核实|tresillo|*=x..xx.x.|
milonga|核实|milonga tresillo|*=x..xx.x.|
tango_marcato|核实|tango|*=xxxx|
tango_sincopa|未核实|||Adam Tully 讲的基本形是第 1 拍两个八分、第 3 拍一个二分，与这里不同
tango_332|核实|tango|*=x..x..x.|
tango_332_bass|核实|tango|*=x..x..x.|
charleston|核实|comping|*=x..x....|
comp_red_garland|核实|garland|*=...x...x|
comp_freddie|变体|green|*=x.x.x.x.|
walking|变体|walking|*=xxxx|四分行走核对过，走哪几个音是一种教法
walking_2bar|自拟||
walking_2ch|自拟||
walking_two_feel|自拟||
stride|核实|stride|*=xxxx|低音 1、3，和弦 2、4
ragtime|变体|stride|*=x.x.x.xx|
oompah|核实|oompah|*=xxxx|
waltz_oompah|核实|waltz|*=xxx|
waltz_two_bar|变体|waltz|*=xxx/xxx|
reggae_skank|核实|reggae ska|*=..x...x.|
reggae_bubble|未核实||
ska_upstroke|核实|ska|*=.x.x.x.x|
offbeat_8|变体|ska|*=.x.x.x.x|
cumbia_comp|未核实||
disco_octave|变体|disco|*=xxxxxxxx|维基印的是低八分接两个高十六分
disco_octave_16|自拟||
dembow_bass|未核实||
minuet|变体|minuet|*=xxx/x.x|只是伴奏骨架
sarabande|变体|suite|*=xx./xx.|出处只说慢三拍、重在第二拍
gavotte|核实|gavotte|*=x.xx|半小节弱起另写
bourree|核实|bourree|*=xxxx|一个四分的弱起另写
gigue|核实|gigue|*=x.xx.x|
siciliana|核实|siciliana|*=x..xx.x..xx.|
polonaise_comp|核实|polonaise|*=x.xxx.x.x.x.|
mazurka|变体|mazurka|*=xxx/xxx|重音在第 3 拍（也常在第 2 拍）
tarantella_comp|核实|tarantella|*=xxxxxx|
landler|未核实||
boogie|未核实||
blues_shuffle|未核实||
fingerpick_travis|未核实||
trance_bass|未核实||
pad_long|自拟||
pad_2bar|自拟||
pad_swell|自拟||
block_half|自拟||
block_quarter|自拟||
pulse_8|自拟||
pulse_16|自拟||
push_pop|自拟||
anticipation|自拟||
whole_bass|自拟||
half_bass|自拟||
alberti_wide|自拟||
alberti_34|自拟||
arp_up|自拟||
arp_down|自拟||
arp_updown|自拟||
arp_8_up|自拟||
arp_trance|自拟||
arp_332|自拟||
arp_poly3|自拟||
arp_triplet|自拟||
broken_10th|自拟||
ballad_piano|自拟||
arp_68|自拟||
arp_128|自拟||
nocturne_128|自拟||
waltz_arp|自拟||
guzheng_roll|自拟||
guzheng_wave|自拟||
pipa_lun|自拟||
water_ripple|自拟||
harp_gliss|自拟||
folk_pick|自拟||
funk_stab|自拟||
funk_chank|自拟||
disco_guitar|自拟||
house_stab|自拟||
house_organ|自拟||
gospel_push|自拟||
neo_soul_comp|自拟||
lofi_keys|自拟||
trap_keys|自拟||
reggaeton_pluck|自拟||
amapiano_keys|自拟||
power_8|自拟||
gallop|自拟||
gallop_chord|自拟||
tremolo|自拟||
tremolo_alt|自拟||
ostinato_332|自拟||
ostinato_string|自拟||
ostinato_78|自拟||
vamp_54|自拟||
arp_98|自拟||
heartbeat|自拟||
stabs_epic|自拟||
hocket_offbeat|自拟||
root_fifth|自拟||
rock_8_bass|自拟||
rock_8_walkup|自拟||
synth_16_bass|自拟||
funk_bass|自拟||
motown_bass|自拟||
reggae_bass|自拟||
sub_808|自拟||
dnb_reese|自拟||
offbeat_bass|自拟||
organ_bass_332|自拟||
house_bass|自拟||
amapiano_log|自拟||
bass_68|自拟||
bass_128|自拟||
bass_34|自拟||
pedal_8|自拟||
drone|自拟||
"""

# 古巴棍棒与铃的两小节型，三侧在前：名 | 出处 | 三侧/二侧。规则认“哪一侧”只凭这张表
_SHELL = """
鼓壳、廷巴铃一 | fernandez rendon timbales | x.xx.x.x/x.x.xx.x
廷巴铃二 | timbales | x.xx.x.x/x.x.x.x.
廷巴铃三、纽约莫桑比克 | timbales mozambique | .xx.xx.x/x.x.xx.x
廷巴铃四、《Manteca》铃 | timbales bell | .xxx.x.x/x.x.xx.x
campaneo、Changuito 双铃 | fernandez timbales | .xxxx.xx/x.x.xxxx
guagua（马坦萨斯） | guaguanco | xx.xxx.x/x.x.xx.x
songo 棍型 | mozambique | xxx.xx.x/x.x.xx.x
conga de comparsa | mozambique | .xx.x.x./x.x.xx.x
手铃 campana | rendon bell | x.xxx.xx/x.x.x.xx
"""
# raga：名 | 状态 | 出处 | 上行 / 下行 | vadi samvadi | 停音 Vishranti Sthan（主音不必写，+ 是本库归纳加的）| 注。小写 = 降，m 还原 4、M 升 4
_RAGA = """
yaman|核实|tanarang wikiraga|N R S G M P D N / S N D P M G R S|G N|G N P|
bhupali|核实|tanarang wikiraga|S R G P D S / S D P G R S|G D|R G P|
deshkar|核实|tanarang junglism|S R G P D S / S D P G R S|D G|P D|
shuddha_kalyan|核实|tanarang junglism|S R G P D S / S N D P M G R S|G D|G P|
malkauns|核实|tanarang junglism|S g m d n S / S n d m g S|m S|g m d n|两家都说各音均衡，五个音都停得住
durga|核实|tanarang wikiraga|S R m P D S / S D P m R S|m S|R P D m|
bageshri|核实|tanarang wikiraga|S R g m D n S / S n D m P D m g R S|m S|m D g|上行的 2 有人省去（维基），有人用（Tanarang），不判错
kafi|变体|tanarang wikiraga|S R g m P D n S / S n D P m g R S|P S|P R|samvadi 另有作 2 的
bhimpalasi|核实|tanarang wikiraga|n S g m P n S / S n D P m g R S|m S|m P|
khamaj|核实|tanarang wikiraga|S G m P D N S / S n D P m G R S|G N|m P G|
desh|核实|tanarang wikiraga|S R m P N S / S n D P m G R S|R P|R P N|
asavari|变体|wikiraga junglism|S R m P d S / S n d P m g R S|d g||停音没有出处，是归纳
jaunpuri|核实|tanarang wikiraga|S R m P d n S / S n d P m g R S|d g|R P d g|
darbari|变体|tanarang wikiraga|S R g m P d n S / S d n P m P g m R S|R P|R P +g +d|降 3、降 6 的长摇（andolan）另加进停音
bhairavi|核实|tanarang wikiraga|S r g m P d n S / S n d P m g r S|m S|m P|
bhairav|核实|tanarang wikiraga|S r G m P d N S / S N d P m G r S|d r|m P d r|
ahir_bhairav|变体|tanarang junglism|S r G m P D n S / S n D P m G r S|m S|r m P|维基作 6 与降 2
nat_bhairav|核实|tanarang wikiraga|S R G m P d N S / S N d P m G R S|m S|R m d|
bairagi|核实|tanarang wikiraga|S r m P n S / S n P m r S|m S|r m P|
gunkali|核实|tanarang wikiraga|S r m P d S / S d P m r S|d r|r d|
todi|核实|tanarang wikiraga|S r g M P d N S / S N d P M g r S|d g|g d|
gujari_todi|核实|tanarang wikiraga|S r g M d N S / S N d M g r S|d r|r g d|
multani|核实|tanarang wikiraga|N S g M P N S / S N d P M g r S|P S|g P N|
marwa|核实|tanarang junglism|N r G M D N S / S N D M G r S|r D|r D|
puriya|核实|tanarang wikiraga|N r G M D N S / S N D M G r S|G N|G N|
sohni|核实|tanarang junglism|S G M D N S / S N D M G r S|D G|G D|
puriya_dhanashri|变体|wikiraga tanarang|N r G M P d N S / S N d P M G r S|P r|G P N r|Tanarang 作 5 与 1
poorvi|核实|tanarang wikiraga|S r G M P d N S / S N d P M m G r S|G N|G P N|
shree|核实|tanarang wikiraga|S r M P N S / S N d P M G r S|r P|r P|
lalit|核实|tanarang junglism|N r G m M d N S / S N d M m G r S|m S|G m|
basant|核实|tanarang wikiraga|S G M d N S / S N d P M G r S|S P|G P|另有在下行点一下还原 4 的
bihag|核实|tanarang wikiraga|S G m P N S / S N D P M P G m G R S|G N|G P N|
kedar|核实|tanarang wikiraga|S m G P D N S / S N D P M P D P m R S|m S|m P|
hamir|核实|tanarang wikiraga|S G m D N S / S N D P M P D P G m R S|D G|D P R|
jaijaiwanti|核实|tanarang wikiraga|S R G m P N S / S n D P m G R g R S|R P|R P N|
miyan_ki_malhar|变体|tanarang junglism|S m R P n D N S / S n D P m g R S||R P N|vadi 各家不同（Tanarang 作 5 与 1），不用来判
megh|变体|tanarang wikiraga|S R m P n S / S n P m R S||m P R|vadi 各家不同（4 与 1、1 与 5），不用来判
brindavani_sarang|核实|tanarang wikiraga|S R m P N S / S n P m R S|R P|R P N|
shivaranjani|核实|tanarang junglism|S R g P D S / S D P g R S|P S|P|
hamsadhwani|变体|tanarang wikiraga|S R G P N S / S N P G R S|S P|G P N R|维基作 2 与 5
jog|核实|tanarang wikiraga|S G m P n S / S n P m G g S|m S|G m P|
tilang|核实|tanarang wikiraga|S G m P N S / S n P m G S|G N|G P N|
madhuvanti|核实|tanarang junglism|N S g M P N S / S N D P M g R S|P S|g P N R|
patdeep|核实|tanarang wikiraga|N S g m P N S / S N D P m g R S|P S|g P N D R|
chandrakauns|核实|tanarang junglism|S g m d N S / S N d m g S|m S|m N|
vibhas|核实|tanarang wikiraga|S r G P d S / S d P G r S|d r|r P d|
kirwani|核实|tanarang junglism|S R g m P d N S / S N d P m g R S|P S|R P|
charukeshi|变体|tanarang junglism|S R G m P d n S / S n d P m G R S||R G m P d|vadi 只有一家列出（4 与 1），不用来判
alhaiya_bilaval|核实|tanarang wikiraga|S R G P D N S / S N D n P m G R S|D G|G P|
madhyamavati|变体|wikiraga|S R m P n S / S n P m R S|||停音是归纳
mayamalavagowla|变体|wikiraga|S r G m P d N S / S N d P m G r S|||停音是归纳
hamsanandi|变体|wikiraga|S r G M D N S / S N D M G r S|||停音是归纳
vachaspati|变体|wikiraga tanarang|S R G M P D n S / S n D P M G R S||G P n D R|南印度音列；停音照北印度的弹法
malahari|变体|wikiraga|S r m P d S / S d P m G r S|||停音是归纳
"""
# 木卡姆：名 | 状态 | 出处 | 由哪些 jins 叠成（@ 后是离主音的半音）| 注。第二个 jins 的起音就是 ghammaz；停音按各 jins 的主音归纳
_MAQAM = """
rast|核实|maqamat|rast@0 upper_rast@7 nahawand@7|
bayati|核实|maqamat|bayati@0 nahawand@5 rast@5|
husayni|核实|maqamat|bayati@0 bayati@7 nahawand@5|
muhayyar|核实|maqamat|bayati@0 rast@5 nahawand@5|
hijaz|核实|maqamat|hijaz@0 nahawand@5 rast@5|
saba|核实|maqamat|saba@0 hijaz@3 ajam@8|
sikah|核实|maqamat|sikah@0 rast@3.5 rast@8.5|
huzam|核实|maqamat|sikah@0 hijaz@3.5 rast@8.5|
nahawand|核实|maqamat|nahawand@0 hijaz@7 kurd@7|
nahawand_murassa|核实|maqamat|nahawand_murassa@0 hijaz@5|
kurd|核实|maqamat|kurd@0 nahawand@5|
ajam|核实|maqamat|ajam@0 upper_ajam@7 nahawand@7|
nikriz|核实|maqamat|nikriz@0 nahawand@7|
nawa_athar|核实|maqamat|nikriz@0 hijazkar@7|
hijaz_kar|核实|maqamat|hijaz@0 nikriz@5 hijazkar@12|
shadd_araban|核实|maqamat|hijaz@0 nikriz@5 hijazkar@12|Maqam World 把它列作 hijazkar 移到 G
hijaz_kar_kurd|核实|maqamat|kurd@0 nahawand@5 hijazkar@12|
suznak|核实|maqamat|rast@0 hijaz@7|
nairuz|核实|maqamat|rast@0 bayati@7|
mahur|核实|maqamat|rast@0 upper_ajam@7|
jiharkah|核实|maqamat|jiharkah@0 upper_rast@7|
iraq|核实|maqamat|sikah@0 bayati@3.5 rast@8.5|
zanjaran|核实|maqamat|hijaz@0 ajam@5|
athar_kurd|核实|maqamat|athar_kurd@0 hijazkar@7|
"""
_UPPER = {"upper_rast": (0, 2, 3.5, 5), "upper_ajam": (0, 2, 4, 5), "hijazkar": (-1, 0, 1, 4, 5)}      # 只在上方出现、jins 表里不单列的几个
# jins：名 | 状态 | 出处 | ghammaz | 注
_JINS = """
rast|核实|ajnas|7|
bayati|核实|ajnas|5|
hijaz|核实|ajnas|5|
nahawand|核实|ajnas|7|
kurd|核实|ajnas|5|
ajam|变体|maqamat|7|三音、五音两种大小都有
saba|核实|ajnas|3|另可停在第六级
sikah|核实|ajnas|3.5|
huzam|未核实|||旧理论的五音 jins；Maqam World 拆成 sikah 加 hijaz
nikriz|核实|ajnas|7|
nahawand_murassa|变体|ajnas maqamat|5|出处说它没有 ghammaz，5 是第二个 jins 的起音
jiharkah|变体|ajnas|7|出处只说是五音 jins
athar_kurd|核实|ajnas|7|
saba_zamzam|核实|ajnas|3|另可停在第六级
"""
# 日本：名 | 状态 | 出处 | 音 | 注
_JAPAN = """
miyako_bushi|核实|tetrachords inscale japan|0 1 5 7 8|
min_yo|核实|tetrachords japan|0 3 5 7 10|
yo|核实|tetrachords yoscale|0 2 5 7 9|即律音阶
ryukyu|核实|tetrachords|0 4 5 7 11|
insen|核实|insen|0 1 5 7 10|
hirajoshi|核实|hirajoshi|0 2 3 7 8|同一串音程另有从别的音起写的
iwato|核实|iwato|0 1 5 6 10|
kumoi_joshi|未核实||0 1 5 7 8|同名的另一种写法是 0 2 3 7 9
"""
# pathet：名 | 状态 | 出处 | 重音 强音 | 回避（slendro）或少用（pelog）
_PATHET = """
slendro nem|核实|pathet|2 5|1
slendro sanga|核实|pathet|5 1|3
slendro manyura|核实|pathet|6 2|5
pelog lima|核实|pathet|2 5|7
pelog nem|核实|pathet|5 1|7
pelog barang|核实|pathet|6 2|1
"""
# 标准进行：名 | 状态 | 出处 | 注
_STD = """
ii-V-I C A型|核实|rhythmchanges|
ii-V-I F B型|核实|rhythmchanges|
小调 iiø-V7b9-i|核实|leaves|《枯叶》后半同一进行
三全音代理|核实|tritone|
rhythm changes A|核实|rhythmchanges|
rhythm 桥|核实|rhythmchanges|
爵士布鲁斯 F|变体|blues|第 4、6、8 小节的替代各家不同
基本布鲁斯 E|核实|blues|第 2 小节快换到 IV
小调布鲁斯|变体|blues|
圣者进行|未核实||
奇异恩典 流行|自拟||旋律是传统曲，和声是一种流行配法
四和弦 流行|核实|axis|
王道进行|核实|royal|
bossa|未核实||
So What 排列|核实|sowhat|
枯叶式五度圈|核实|leaves|
三度圈|核实|coltrane|后两小节自写
后门|核实|backdoor|
福音/摇滚 混合|自拟||
lofi|自拟||
E 民谣小调|未核实||
"""


def _parse(t):
    out = {}
    for ln in t.strip().splitlines():
        n, st, pg, rows, note = (ln.split('|') + ['', ''])[:5] if ln.count('|') >= 2 else [ln, '', '', '', '']
        if n in out: raise YueError(f"来历表重名 {n}")
        out[n] = (st, tuple(pg.split()), {a.strip(): b.strip() for a, _, b in (r.partition('=') for r in rows.split(';') if r.strip())}, note)
    return out


def _p5(t, k):
    out = {}
    for ln in t.strip().splitlines():
        c = [x.strip() for x in ln.split('|')]; c += [''] * (k - len(c))
        if c[0] in out: raise YueError(f"来历表重名 {c[0]}")
        out[c[0]] = c[1:]
    return out


GROOVE, COMP = _parse(_GROOVE), _parse(_COMP)
SHELL = {n: (tuple(pg.split()), tuple(frozenset(i for i, c in enumerate(b) if c == 'x') for b in rows.split('/'))) for n, (pg, rows) in _p5(_SHELL, 3).items()}
RAGA, MAQAM, JINS, JAPAN, PATHET, STD = _p5(_RAGA, 7), _p5(_MAQAM, 5), _p5(_JINS, 5), _p5(_JAPAN, 5), _p5(_PATHET, 5), _p5(_STD, 4)


def cite(keys):
    """出处键 → 书名或网页名加网址"""
    return "；".join(f"{PAGE[k][0]} {PAGE[k][1]}" for k in (keys.split() if isinstance(keys, str) else keys))


def stamp(status, keys, note=""):
    """给人看的一行：核实　注　← 出处"""
    return status + (f"：{note}" if note else "") + (f"　← {cite(keys)}" if keys else "")


def _entry(tab, name):
    """带 _32 _23 的用同一条"""
    k = name if name in tab else name[:-3] if name[-3:] in ("_32", "_23") else name
    return k, tab.get(k)


def printed(name, row):
    """抄本里的一行 → (是否允许另加点缀, [每小节的格子])；2-3 的由 3-2 对调"""
    k, e = _entry(GROOVE, name)
    if e is None or row not in e[2]: return None
    t = e[2][row]; bars = t.lstrip('>').split('/')
    return t[0] == '>', bars[::-1] if name.endswith("_23") and k != name and len(bars) == 2 else bars


def proven(name, row):
    """这一行逐点核对过 → [每小节起音的格子集合]。没有抄本、允许加花或状态不够的一律报错，“必须”级规则从这里取依据"""
    k, e = _entry(GROOVE, name); p = printed(name, row)
    if e is None or e[0] not in ("核实", "变体") or not p or p[0]: raise YueError(f"{name} 的 {row} 没有逐点核对过（{e[0] if e else '不在来历表里'}），不能拿来判“必须”")
    return [frozenset(i for i, c in enumerate(b) if c == 'x') for b in p[1]]


def _on(p, bars):
    """一条 P 的起音，循环补满 bars 小节"""
    return {e.t + j * p.bars for j in range(int(bars // p.bars)) for e in p.query(0) if e.tok.kind != 'tie'}


def _lcm(*xs):
    import math
    n = 1
    for x in xs: n = n * int(x) // math.gcd(n, int(x))
    return n


def compare(rows, name, table=GROOVE):
    """型库的行对抄本 → [不合之处]。rows = {行名: P 或网格}；织体传 {"*": P}"""
    bad = []; k, e = _entry(table, name)
    if e is None: return [f"{name} 没有登记来历"]
    st, pg, want, _ = e
    if st not in STATUS: bad.append(f"{name} 的状态“{st}”认不出")
    bad += [f"{name} 的出处 {q} 没有登记网址" for q in pg if q not in PAGE]
    if st in ("核实", "变体") and not (pg and want): bad.append(f"{name} 标了{st}，却缺出处或抄本")
    if st in ("未核实", "自拟") and (pg or want): bad.append(f"{name} 有出处有抄本，状态不该是{st}")
    for row, t in want.items():
        loose, bars = printed(name, row) if table is GROOVE else (t[0] == '>', t.lstrip('>').split('/')); parts = row.split('+')
        if any(x not in rows for x in parts): bad.append(f"{name} 没有 {row} 这一行"); continue
        ps = [rows[x] if not isinstance(rows[x], str) else P(rows[x]) for x in parts]; n = _lcm(len(bars), *(p.bars for p in ps))
        got = set().union(*(_on(p, n) for p in ps)); ref = {Fraction(i, len(b)) + j + m * len(bars) for m in range(n // len(bars)) for j, b in enumerate(bars) for i, c in enumerate(b) if c == 'x'}
        got = {Fraction(x).limit_denominator(192) for x in got}
        if ref - got or not loose and got - ref: bad.append(f"{name} 的 {row} 与抄本不合：少 {sorted(map(str, ref - got))}，多 {sorted(map(str, got - ref)) if not loose else []}")
    return bad


def attach(grooves, comps):
    """把状态与出处贴到型库的每个型上"""
    for tab, lib in ((GROOVE, grooves), (COMP, comps)):
        for n, x in lib.items():
            _, e = _entry(tab, n)
            if e: x.status, x.ref, x.note = e[0], cite(e[1]), e[3]


def tally():
    """{表: {状态: 个数}}；古巴两侧算一个型"""
    from collections import Counter
    return {k: Counter(v[0] for v in t.values()) for k, t in dict(鼓型=GROOVE, 织体=COMP, raga=RAGA, 木卡姆=MAQAM, jins=JINS, 日本音阶=JAPAN, pathet=PATHET, 标准进行=STD).items()}


_VAKRA = {"basant", "kedar", "hamir", "jaijaiwanti", "miyan_ki_malhar", "alhaiya_bilaval"}      # 曲折进行的，上行表是上下行合起来的


def check():
    """全部的表对抄本 → [不合之处]"""
    from . import jazzstd, modes, patterns as pt
    from .rules import world
    bad = []; say = lambda ok, m: None if ok else bad.append(m)
    for tab, lib in ((GROOVE, {k: dict(g) for k, g in pt.GROOVES.items()}), (COMP, {k: {'*': c} for k, c in pt.COMPS.items()})):
        for k, rows in lib.items(): bad.extend(compare(rows, k, tab))
        have = {_entry(tab, k)[0] for k in lib}
        for k in tab: say(k in have, f"来历表里的 {k} 在型库里没有")
    sw = lambda t: {modes.SW[x] for x in t.split()}
    for nm, tab, lib in (("raga", RAGA, {**modes.RAGA, **modes.RAGA2}), ("木卡姆", MAQAM, modes.MAQAM), ("jins", JINS, modes.JINS), ("日本音阶", JAPAN, modes.JAPAN), ("pathet", PATHET, {' '.join(k): 0 for k in modes.PATHET}), ("标准进行", STD, jazzstd.STD)):
        say(set(tab) == set(lib), f"{nm} 的来历表与数据对不上：{sorted(set(tab) ^ set(lib))}")
        for k, e in tab.items():
            say(e[0] in STATUS, f"{nm} {k} 的状态“{e[0]}”认不出"); say(all(q in PAGE for q in e[1].split()), f"{nm} {k} 的出处没有登记网址"); say(bool(e[1]) == (e[0] in ("核实", "变体")), f"{nm} {k} 标了{e[0]}，出处却{'有' if e[1] else '缺'}")
    for k, (st, _, sc, vs, rs, _) in RAGA.items():
        g = modes.RAGA.get(k) or modes.RAGA2[k]; u, d = (sw(x) for x in sc.split('/')); vk = k in _VAKRA
        say(set(g.down) | set(g.up) == u | d, f"{k} 的音 {sorted(set(g.up) | set(g.down))}，抄本 {sorted(u | d)}"); say(vk or set(g.up) == u, f"{k} 上行 {sorted(g.up)}，抄本 {sorted(u)}")
        say(tuple(x for x in (g.vadi, g.samvadi) if x is not None) == tuple(modes.SW[x] for x in vs.split()), f"{k} 的 vadi samvadi 与抄本“{vs}”不合")
        say(g.known == bool(rs) and (not rs or set(g.rests) == {0} | sw(rs.replace('+', '')) | sw(vs)), f"{k} 能停的音 {sorted(g.rests)}，抄本“{rs}”")
    js = {**modes.JINS, **{k: (v, None) for k, v in _UPPER.items()}}
    for k, (st, _, mk, _) in MAQAM.items():
        g = modes.MAQAM[k]; parts = [(a, float(b)) for a, b in (x.split('@') for x in mk.split())]; want = {b + t for a, b in parts for t in js[a][0] if b + t < 11.9}
        say(set(g.tones) == want, f"{k} 的音 {sorted(g.tones)}，由 {mk} 叠出来是 {sorted(want)}"); say(g.vadi == parts[1][1], f"{k} 的 ghammaz 是 {g.vadi}，第二个 jins 起在 {parts[1][1]}"); say(set(g.rests) <= want and 0 in g.rests, f"{k} 的停音不在音列里")
    for k, e in JINS.items(): say(not e[2] or float(e[2]) == modes.JINS[k][1], f"jins {k} 的 ghammaz 与抄本不合")
    for k, e in JAPAN.items(): say(tuple(map(int, e[2].split())) == modes.JAPAN[k].up, f"{k} 的音与抄本不合")
    # 主张用的骨架表与型库说的是同一件事
    at = lambda g, *ds: {round(t, 3) for t, d, _ in g.hits() if d in ds}; same = dict(ayyub="ayoub", duyek="maqsum", masmudi_kabir="masmoudi", aksak="aksak_98")
    for k, (L, D, T) in world.IQA.items():
        g = pt.GROOVES[same.get(k, k)]; say(g.bars * g.meter.bar == L and at(g, "darbuka_dum") == set(D) and set(T) <= at(g, "darbuka_tek"), f"主张 iqa {k} 的骨架与鼓型不是同一个")
    for k, (n, vb, kh, noge, _) in world.TALA.items():
        g = pt.GROOVES.get(k if k != "adi" else "adi_tala")
        if g is None: continue
        u = g.bars * g.meter.bar / n; say(not {int(t / u) + 1 for t in at(g, "baya_ge")} & set(noge), f"{k} 的鼓型在空拍段打了低音 Ge"); say(sum(map(int, vb.split('+'))) == n, f"{k} 的分段加起来不是 {n}")
    for k, t in world.COLO.items():
        g = pt.GROOVES[k]; t = t.replace(' ', '')
        for c, d in dict(T="kethuk", p="kempyang", P="kempul", N="kenong", G="gong_ageng").items(): say(at(g, d) - {len(t) - 1.0} == {float(i) for i, x in enumerate(t) if x == c} - {len(t) - 1.0}, f"主张 colotomy {k} 的 {d} 与鼓型不合")
    say(not {v[1][0] for v in SHELL.values()} & {v[1][1] for v in SHELL.values()}, "棍棒型表里同一小节既算三侧又算二侧")
    return bad


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8"); b = check(); tot = dict.fromkeys(STATUS, 0)
    for k, c in tally().items():
        print(f"{k} {sum(c.values())}：" + "　".join(f"{x} {c[x]}" for x in STATUS if c[x]))
        for x in STATUS: tot[x] += c[x]
    print(f"合计 {sum(tot.values())}：" + "　".join(f"{x} {n}" for x, n in tot.items()))
    for x in b: print("✗", x)
    print(f"与出处的抄本不合 {len(b)} 处"); sys.exit(bool(b))
