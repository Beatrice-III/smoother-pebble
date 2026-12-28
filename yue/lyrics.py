"""词：把一行歌词拆成音节，带上声调、韵母、重音和词的归属。写法只有一套：

  花 开        汉字一音一字，空格隔开；儿化写在一起：花儿
  月- 亮       同一个词的字用 - 接上（常用双字词不写也认得）
  行:hang2     冒号后给读音：多音字、没装 pypinyin、或粤语（我:ngo5）时用；也可以只写读音 hang2
  a- ˈgain     外文按音节用 - 断开，重读音节前加 ˈ（常用英文词不标也认得）
  _            上一个字继续占这个音（与谱里的 ~ 同义）
"""
from __future__ import annotations
import re, unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

HAN = re.compile(r"[㐀-鿿豈-﫿]")
YUE = ("yue", "粤语", "粤", "cantonese", "zh-hk")
_PUNCT = "，。、；：？！…—“”‘’（）《》,.;:?!\"()[]"

# 相邻出现时几乎必是一个词的双字词（只收没有歧义的；其余由作者用 - 标）
WORDS = set("""我们 你们 他们 她们 咱们 什么 怎么 这么 那么 自己 知道 已经 因为 所以 如果 可以 没有 时候 月亮 太阳 星星 天空 眼睛 世界 朋友 妈妈 爸爸 哥哥 姐姐 弟弟 妹妹 爷爷 奶奶
孩子 姑娘 故乡 家乡 春天 夏天 秋天 冬天 今天 明天 昨天 永远 温柔 美丽 快乐 幸福 寂寞 孤单 孤独 悲伤 忧伤 眼泪 微笑 拥抱 回忆 记忆 梦想 希望 未来 曾经 从前 远方 地方 天涯 海角 草原 森林 河流 海洋 大海 沙漠
蝴蝶 玫瑰 茉莉 芙蓉 牡丹 蔷薇 葡萄 琵琶 徘徊 彷徨 缠绵 朦胧 玲珑 蹉跎 逍遥 潇洒 灿烂 辉煌 凄凉 惆怅 彩虹 黄昏 黎明 清晨 夜晚 早晨 生命 青春 岁月 时光 时间 爱情 心情 灵魂 自由 勇敢 坚强
风景 风筝 影子 样子 日子 房子 桌子 窗子 屋子 鸽子 燕子 种子 叶子 石头 木头 里头 外头 前头 后头 东西 故事 名字 声音 音乐 歌声 脚步 肩膀 胸膛 手掌 头发 脸庞 嘴唇 翅膀 尾巴
喜欢 相信 忘记 记得 觉得 认识 明白 告诉 离开 回来 起来 出来 进来 过来 下来 上来 看见 听见 遇见 开始 结束 等待 期待 流浪 飘荡 飞翔 奔跑 沉默 沉睡 燃烧 闪烁 照耀 北京 上海 长江 黄河 长城 中国 祖国 母亲 父亲
或许 也许 虽然 但是 可是 然后 突然 忽然 仿佛 依然 仍然 究竟 到底 终于 慢慢 轻轻 静静 悄悄 渐渐 常常 默默 深深 紧紧 匆匆 茫茫 漫漫""".split())

# 第二个字读轻声的词（字典常给本调）
_LIGHT = set("""月亮 太阳 星星 眼睛 妈妈 爸爸 哥哥 姐姐 弟弟 妹妹 爷爷 奶奶 孩子 姑娘 朋友 时候 我们 你们 他们 她们 咱们 什么 怎么 这么 那么 知道 风筝 影子 样子 日子 房子 桌子 窗子 屋子 鸽子 燕子 种子 叶子 石头 木头 里头 外头 前头 后头
东西 故事 名字 头发 尾巴 喜欢 记得 觉得 认识 明白 告诉 葡萄 琵琶 玫瑰 回来 起来 出来 进来 过来 下来 上来 看见 听见 遇见 早晨""".split())

# 英文常用词，ˈ 后是重读音节
_EN = """a-ˈbout a-ˈbove a-ˈcross ˈaf-ter a-ˈgain a-ˈgainst a-ˈgo a-ˈlone a-ˈlong al-ˈready al-ˈthough ˈal-ways a-ˈmaz-ing A-ˈmer-i-ca ˈan-gel ˈan-gels ˈan-swer ˈan-y a-ˈpart a-ˈround a-ˈsleep a-ˈwake a-ˈway
ˈba-by ˈbat-tle be-ˈcause be-ˈcome be-ˈfore be-ˈgin be-ˈhind be-ˈlieve be-ˈlong be-ˈlow be-ˈneath be-ˈside be-ˈtween be-ˈyond ˈbet-ter ˈbit-ter ˈbod-y ˈbot-tom ˈbrok-en ˈbro-ken ˈbroth-er ˈbur-den ˈburn-ing
ˈcan-dle ˈcar-ry ˈchil-dren ˈcit-y ˈcol-or ˈcom-fort ˈcom-ing ˈcoun-try ˈcra-zy ˈdan-cing ˈdanc-ing ˈdark-ness ˈdaugh-ter de-ˈlight de-ˈsire ˈdif-ferent ˈdis-tance ˈdis-tant ˈdo-ing ˈdream-ing ˈear-ly ˈemp-ty e-ˈnough ˈeve-ning ˈev-er ˈfad-ing ˈfall-ing ˈfa-ther ˈfeel-ing ˈfe-ver ˈfin-ger ˈfol-low for-ˈev-er for-ˈget for-ˈgive for-ˈgot ˈfor-ward ˈfree-dom
ˈgar-den ˈgen-tle ˈglo-ry ˈgold-en ˈgo-ing good-ˈbye ˈhap-py ˈheart-ache hel-ˈlo he-ˈllo ˈhid-den ˈhol-low ˈho-ly ˈhon-ey ˈhun-gry ˈhurt-ing in-ˈside in-ˈstead ˈjour-ney ˈkill-ing ˈla-dy ˈlaugh-ing ˈlaugh-ter ˈleav-ing ˈlis-ten ˈlit-tle ˈliv-ing ˈlone-ly ˈlook-ing ˈlov-er ˈlov-ing
ˈMa-ry ˈLon-don ma-ˈchine ˈmat-ter ˈmeas-ure ˈmem-o-ry ˈmid-night ˈmir-ror ˈmis-ter ˈmoon-light ˈmorn-ing ˈmoth-er ˈmoun-tain ˈmoun-tains ˈmov-ing ˈmu-sic my-ˈself ˈnev-er ˈnoth-ing ˈnum-ber ˈo-cean ˈon-ly ˈo-pen ˈo-ver ˈoth-er ˈpa-per ˈpeo-ple ˈpic-ture ˈplay-ing ˈprom-ise
ˈqui-et ˈrain-bow ˈrain-y ˈread-y re-ˈmem-ber re-ˈturn ˈriv-er ˈrun-ning ˈse-cret ˈshad-ow ˈshad-ows ˈshin-ing ˈsi-lence ˈsi-lent ˈsil-ver ˈsing-ing ˈsis-ter ˈsleep-ing ˈslow-ly ˈsom-er ˈsome-one ˈsome-thing ˈsome-times ˈsome-where ˈsor-row ˈsor-ry ˈspir-it ˈsto-ry ˈstrang-er ˈsud-den-ly ˈsum-mer ˈsun-light ˈsun-shine sur-ˈren-der ˈsweet-er
ˈta-ble ˈtell-ing ˈthou-sand to-ˈday to-ˈgeth-er to-ˈmor-row to-ˈnight ˈtrav-el ˈtrou-ble ˈtry-ing ˈturn-ing ˈtwin-kle ˈun-der un-ˈtil up-ˈon ˈval-ley ˈvel-vet ˈwait-ing ˈwalk-ing ˈwan-der ˈwa-ter ˈweath-er ˈwhis-per ˈwill-ing ˈwin-dow ˈwin-ter with-ˈin with-ˈout ˈwon-der ˈwor-ry ˈyel-low ˈyes-ter-day your-ˈself
ˈgent-ly ˈmer-ri-ly ˈYan-kee ˈDoo-dle ˈrid-ing a-ˈrid-ing ˈpo-ny ˈbuf-fa-lo ˈbeau-ti-ful ˈev-ery-thing ˈev-ery-bod-y ac-ˈquain-tance ac-ˈquaint-ance ˈdar-ling hal-le-ˈlu-jah al-le-ˈlu-ia ˈheav-en ˈpow-er ˈflow-er ˈev-ery ˈe-ven""".split()
STRESS = {}
for _w in _EN:
    _p = _w.split('-'); STRESS[re.sub(r"[^a-z]", "", _w.lower()), len(_p)] = next(i for i, x in enumerate(_p) if x[0] == 'ˈ')
_N = {}
for (_w, _k), _i in STRESS.items(): _N.setdefault(_w, set()).add(_k)
_SQUEEZE = {"heaven", "power", "flower", "every", "even", "over", "ever", "never", "spirit", "quiet"}     # 诗歌里惯常压成一个音节
FUNCTION = set("a an the of to and in on at for from with by as or nor but if than that is are was am it its".split())
VOCABLE = set("la na da doo dee dum ba bop shoo wop oo ooh oh o ah a hey ho yeah ya yo wo whoa mm hm hmm uh eh ay fa tra ta ti do re mi so".split())


@dataclass
class Syl:
    text: str                     # 去掉标记后的字
    notes: list                   # 它占的音（一字多音时不止一个）
    lang: str                     # zh yue en
    raw: str = ""
    py: str = ""                  # 不带调的读音
    tone: int | None = None       # 连上变调之后的声调；5 = 轻声；读不出为 None
    joined: bool = False          # 与下一个音节同属一词
    word: int = 0
    stress: bool | None = None    # 外文多音节词：是否重读；None = 单音节或没标
    phrase: object = None
    last: bool = False            # 乐句最后一字

    @property
    def beat(s): return s.notes[0].beat
    @property
    def end(s): return s.notes[-1].end
    @property
    def dur(s): return s.end - s.beat


class Tok(str):
    """一个音节。标点不算字，记在 head、tail 里，印谱时照原文写回去"""
    head = tail = ''


_OPEN = "“‘（《(["


def split(text):
    """一行歌词 → 逐音节的记号。汉字挨着写也逐字拆开；标点不占音，跟着前一个字（开引号、开括号跟着后一个字）印在谱上"""
    out, head = [], ''
    for chunk in str(text).split():
        for k, seg in enumerate(re.split(r'([，。、；：！？…（）《》“”‘"!?;()\[\]]+|[,.]+(?=$|[^\w]))', chunk)):
            if k % 2 or seg and not seg.strip(_PUNCT):
                for c in seg:
                    if c in _OPEN or c == '"' and (k <= 1 and seg == chunk[:len(seg)]): head += c
                    elif out: out[-1].tail += c
                continue
            new = [Tok(t) for t in _split(seg)]
            if new: new[0].head, head = head, ''; out += new
    return out


def _split(text):
    """没有标点的一截 → 逐音节"""
    out = []
    for w in text.split():
        w = w.strip(_PUNCT); m = re.fullmatch(r"([^:\s]+:[a-zü]+\d-?)|([^㐀-鿿豈-﫿]+)", w, re.I)
        if m and not (m[1] and len(re.findall(r"[㐀-鿿豈-﫿]", w)) > 1): out.append(w); continue      # 几个汉字连写又带读音的，读音只管末一个字
        if re.fullmatch(r"[㐀-鿿]儿-?", w) and w[0] not in "女婴孤幼宠健胎男小": out.append(w); continue          # 儿化占一个音
        for m in re.finditer(r"[㐀-鿿豈-﫿](?::[a-zü]+\d)?-?|[^㐀-鿿豈-﫿]+", w, re.I):
            t = ''.join(c for c in m[0] if c not in _PUNCT.replace(':', ''))
            if t: out.append(t)
    return out


def printed(tok):
    """歌词记号 → 连标点一起印在谱上的字；词没完的末尾留着 -"""
    t = clean(tok); h, z = getattr(tok, 'head', ''), getattr(tok, 'tail', '')
    return h + (t[:-1] + z + '-' if t.endswith('-') and len(t) > 1 else t + z)


def clean(tok):
    """歌词记号 → 印在谱上的字（导出也用它）：去掉读音与重音记号，保留表示断音节的 -"""
    t = tok.split(':')[0] if re.search(r":[a-zü]+\d$", tok, re.I) else tok
    return t.replace('ˈ', '')


@lru_cache(4096)
def _pinyin(text):
    """一串汉字 → 每字 (音, 调)；没有 pypinyin 时返回 None"""
    try: from pypinyin import lazy_pinyin, Style
    except ImportError: return None
    r = lazy_pinyin(list(text) if len(text) == 1 else text, style=Style.TONE3, neutral_tone_with_five=True, v_to_u=True)
    return [(re.sub(r"\d", "", x), int(x[-1]) if x[-1:].isdigit() else None) for x in r] if len(r) == len(text) else None


def _sandhi(run):
    """run: 连着唱、中间没有休止的一串字。三声连读、一、不"""
    for i, s in enumerate(run):
        nx = run[i + 1] if i + 1 < len(run) else None; c = s.text[:1]
        if s.tone is None: continue
        if c == '不' and nx and nx.tone == 4: s.tone = 2
        if c == '一' and nx and nx.tone and not (i and run[i - 1].text[:1] in '第十初') and nx.text[:1] not in '二三四五六七八九十月':
            s.tone = 2 if nx.tone in (4, 5) else 4
    i = 0
    while i < len(run):
        j = i
        while j < len(run) and run[j].tone == 3: j += 1
        if j - i == 2: run[i].tone = 2
        elif j - i > 2:                                 # 三个以上连着，切法因人而异：只有末两字确定
            for k in range(i, j - 2): run[k].tone = None
            run[j - 2].tone = 2
        i = max(j, i + 1)


def syllables(line, lang=None):
    """一条唱词的线 → [Syl]。没有字又没连着前一音的音不在里面（由 lyric_count 报）"""
    out, cur = [], None
    for n in line.notes:
        t = n.lyric
        if t is None or t == '_':
            if cur and n.prev is cur.notes[-1] and (t == '_' or n.prev.slur or n.beat - n.prev.end < -1e-6): cur.notes.append(n)
            else: cur = None
            continue
        raw = t; join = len(t) > 1 and t[-1] in '-‐–'
        if join: t = t[:-1]
        m = re.fullmatch(r"(?:(.*?):)?([a-zü]+)(\d)", t, re.I); han = bool(HAN.search(t) or m)
        cur = Syl(clean(t).strip(_PUNCT), [n], ('yue' if str(lang).lower() in YUE else 'zh') if han else 'en', raw, joined=join, phrase=n.phrase[0] if n.phrase else None)
        if m:
            cur.py, cur.tone = m[2].lower().replace('v', 'ü'), int(m[3]) or 5
            if not m[1]: cur.text = m[2]
        if 'ˈ' in t: cur.stress = True
        out.append(cur)
    for a, b in zip(out, out[1:]): a.last = a.phrase != b.phrase or b.beat - a.end >= 1 - 1e-6 or any(c in a.raw for c in '，。；！？,.;!?')
    if out: out[-1].last = True
    # 连着唱的一串
    run = []
    for i, s in enumerate(out):
        run.append(s)
        if s.last or i + 1 == len(out) or out[i + 1].lang != s.lang or out[i + 1].beat - s.end > .26:
            _read(run); run = []
    i = 0
    while i + 1 < len(out):                             # 常用双字词；作者标了 - 的以作者为准
        a, b = out[i], out[i + 1]
        if a.lang == 'zh' and not a.joined and a.text[-1:] + b.text[:1] in WORDS and b.beat - a.end < 2 and not (i and out[i - 1].joined): a.joined = True; i += 1
        i += 1
    w = 0
    for i, s in enumerate(out):
        s.word = w
        if not s.joined: w += 1
    _stress(out); return out


def _read(run):
    if run[0].lang == 'en': return
    tx = ''.join(s.text[:1] for s in run)
    if run[0].lang == 'zh':
        r = _pinyin(tx) if all(HAN.match(c) for c in tx) else [(_pinyin(c) or [('', None)])[0] if HAN.match(c) else ('', None) for c in tx]
        for s, x in zip(run, r or ()):
            if not s.py: s.py, s.tone = x
        for a, b in zip(run, run[1:]):
            if a.text[-1:] + b.text[:1] in _LIGHT and ':' not in b.raw: b.tone = 5
        _sandhi(run)


def _stress(out):
    i = 0
    while i < len(out):
        j = i
        while j + 1 < len(out) and out[j].joined: j += 1
        g = out[i:j + 1]
        if g[0].lang == 'en' and len(g) > 1:
            k = next((n for n, s in enumerate(g) if s.stress), None)
            if k is None: k = STRESS.get((re.sub(r"[^a-z]", "", ''.join(s.text for s in g).lower()), len(g)))
            for n, s in enumerate(g): s.stress = None if k is None else n == k
        i = j + 1


def words(ss):
    """[Syl] → 每个词的音节列表"""
    out = []
    for s in ss:
        if out and out[-1][-1].joined: out[-1].append(s)
        else: out.append([s])
    return out


def squeezed(s):
    """一个没断开的英文词却含两个以上音节（该写成 a- gain）→ 应有的音节数"""
    if s.lang != 'en' or s.joined: return 0
    w = re.sub(r"[^a-z]", "", s.text.lower())
    return 0 if w in _SQUEEZE else min(_N.get(w, {0}))


# —— 韵 ——
_FIN = re.compile(r"^(?:[zcs]h?|[bpmfdtnlgkhjqxrwy])?(.*)$")
RHYME = {'a': 'a ia ua', 'o': 'o uo e', 'ie': 'ie üe ê', 'ai': 'ai uai', 'ei': 'ei uei ui', 'ao': 'ao iao', 'ou': 'ou iou iu', 'an': 'an ian uan üan', 'en': 'en in uen un ün', 'ang': 'ang iang uang',
         'eng': 'eng ing ueng ong iong', 'i': 'i ü er -i', 'u': 'u'}                # 十三辙：发花 梭坡 乜斜 怀来 灰堆 遥条 由求 言前 人辰 江阳 中东 一七 姑苏
_R = {f: k for k, v in RHYME.items() for f in v.split()}


def final(py):
    """不带调的拼音 → 韵母（y w 还原，ju qu xu yu 的 u 是 ü）"""
    p = py.replace('v', 'ü')
    if p.startswith('yu'): return 'ü' + p[2:]
    if p.startswith('y'): return p[1:] if p[1:2] == 'i' else 'i' + p[1:]
    if p.startswith('w'): return p[1:] if p[1:2] == 'u' else 'u' + p[1:]
    f = _FIN.match(p)[1]
    if p[:1] in 'jqx' and f.startswith('u'): return 'ü' + f[1:]
    return f


def rhyme(py): return _R.get(final(py), final(py))


# —— 声调与旋律 ——
JYUT = {1: 3, 2: 3, 3: 2, 5: 2, 4: 1, 6: 1}             # 粤语九声按收尾高度归高中低三级（入声 1 3 6 同）
TAIL = {1: 5, 2: 5, 3: 1, 4: 3}                           # 普通话连读时的收尾高度；句末去声降到 1


def strong_dir(a, b):
    """普通话两字之间，起头和收尾都指同一方向、听错就成别的字的才给出：+1 该升，-1 该降，0 不管"""
    if a.tone is None or b.tone is None or 5 in (a.tone, b.tone): return 0
    if b.tone == 3 and a.tone in (1, 2): return -1
    if a.tone == 3 and b.tone in (1, 2, 4): return 1
    return 0


def tail(s):
    if s.tone is None or s.tone == 5: return None
    if s.lang == 'yue': return JYUT.get(s.tone)
    return 1 if s.tone == 4 and s.last else TAIL.get(s.tone)


def tone_pairs(ss):
    """同一乐句里相邻两字 → [(前, 后, 字调该走的方向, 旋律实际走的方向)]"""
    out = []
    for a, b in zip(ss, ss[1:]):
        if a.last or a.lang != b.lang or a.lang == 'en': continue
        x, y = tail(a), tail(b)
        if x is None or y is None: continue
        d = b.notes[-1].midi - a.notes[-1].midi
        out.append((a, b, (y > x) - (y < x), (d > .5) - (d < -.5)))
    return out
