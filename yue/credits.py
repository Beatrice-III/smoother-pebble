"""声音来源：哪件乐器用的是谁录的声音、什么许可。写成 assets/声音来源.md（python -m yue words 时一并重写）。
每套录音的作者与许可写在 SETS；哪件乐器取自哪套，从录音包里每份录音记着的原始文件名数出来，不手写，所以不会和实际用的对不上。"""
from collections import Counter
from pathlib import Path

FILE = Path(__file__).parent / 'assets' / '声音来源.md'

CC0, BY = 'CC0 1.0（公有领域，可商用，不必署名）', 'CC BY 4.0（可商用，**要署名**），https://creativecommons.org/licenses/by/4.0/'
GH = 'https://github.com/'
# 原始录音的文件夹名 → (名字, 作者, 许可, 网址, 取用的提交号, 附言)
SETS = {
    'VSCO-2-CE': ('VSCO 2 Community Edition', 'Versilian Studios（Sam Gossner）、Ivy Audio（Simon Dalzell）录音，Elan Hickler / Soundemote 剪辑', CC0, GH + 'sgossner/VSCO-2-CE', '52ceb8232052f43e60090dbdccc6eff7d0252ac2', '作者在说明里希望提到他们的名字（不是许可的要求）'),
    'VCSL': ('Versilian Community Sample Library', 'Versilian Studios LLC', CC0, GH + 'sgossner/VCSL', '7f9e4b50cf48d03092cbcb8091c77bc67cd81409', ''),
    'karoryfer-bigcat.cello': ('Karoryfer x bigcat cello', 'Karoryfer Lecolds、bigcat instruments，演奏 Kamila Borowiak', CC0, GH + 'sfzinstruments/karoryfer-bigcat.cello', '6fd75fbfc1dbb3109bf26220ba1adea46188a18b', ''),
    'dsmolken.double-bass': ('1958 Otto Rubner double bass', '演奏、整理 D. Smolken', CC0, GH + 'sfzinstruments/dsmolken.double-bass', 'c2985eb647109d2a8f30a70071e3e163339d7396', ''),
    'aliexpress-erhu': ('Aliexpress erhu', 'sfzinstruments', CC0, GH + 'sfzinstruments/aliexpress-erhu', '6615047b2fd06126877483e97b8bb4af9d00b080', ''),
    'SplendidGrandPiano': ('Splendid Grand Piano', 'AKAI 录的施坦威，2000 年初放弃版权；kinwie 整理', '公有领域（出处的说明这样写，没有另附许可文件）', GH + 'sfzinstruments/SplendidGrandPiano', '1c595d827b7fd7f0be3134aaed0f90b3662a09cf', ''),
    'jlearman.jRhodes3d': ('jRhodes3d（1977 年 Rhodes Mark I Stage 73）', 'Jeff Learman', BY, GH + 'sfzinstruments/jlearman.jRhodes3d', '4508215a0ec6613a2af19d6f4dc7b329e0e7bba0', '作者另写明：拿它奏出来的音乐按 CC0，不要求署名；再分发录音本身（比如这个仓库）要署名'),
    'MTG.SoloSax': ('MTG Solo Saxophones', 'Music Technology Group（Universitat Pompeu Fabra，巴塞罗那）录音，freesound.org 用户 MTG 的 packs 20239、20247、20251、20253；kinwie 剪辑并编成 SFZ', BY, GH + 'sfzinstruments/MTG.SoloSax', 'b494d256549b3d088fdec176ce82867f8a1f58b2', ''),
    'hungarian_zither': ('Hungarian zither', 'sfzinstruments', CC0, GH + 'sfzinstruments/hungarian_zither', '973d9445ba890661a4f4cd8e417d36134fb5f337', ''),
    'karoryfer.black-and-green-guitars': ('Black And Green Guitars（黑色 Hofner Club）', 'Karoryfer Lecolds，演奏、录音 Brian Wood', CC0, GH + 'sfzinstruments/karoryfer.black-and-green-guitars', 'b3b3249d37dc977a1a297bd2dc053e6d9b6b805c', ''),
    'karoryfer.emilyguitar': ('Emilyguitar（Epiphone，平卷弦，线路直录）', 'Karoryfer Lecolds，演奏 D. Smolken', CC0, GH + 'sfzinstruments/karoryfer.emilyguitar', 'b4920dc662fd9cad6dcaccdeecffdd91c8725d8c', ''),
    'karoryfer.pastabass': ('Pastabass 的 fetuccine（Squier Bass VI）', 'Karoryfer Samples，录音 spacecoyote，剪辑 D. Smolken', CC0, GH + 'sfzinstruments/karoryfer.pastabass', '90135cd026db5d4fa0fe538240b4203f085f5244', ''),
    'karoryfer.swirly-drums': ('Swirly Drums', 'Karoryfer Lecolds', CC0, GH + 'sfzinstruments/karoryfer.swirly-drums', 'c40dafe0011cb2e54c0c220ff0fa308a11fc60f5', ''),
    'GeneralUser-GS': ('GeneralUser GS 2.0.3', 'S. Christian Collins', '音乐制作不限用途、可商用，可随软件分发；全文与作者对个别采样来源的说明见 GeneralUser-GS-LICENSE.txt', 'http://www.schristiancollins.com', '', '')}
MUSIC_FREE = {'jlearman.jRhodes3d'}      # 作者写明：奏出来的音乐按 CC0
CHANGED = '校准音高、拉平强弱、去底噪、重找循环、按音区校音色、改成 Vorbis 压缩'


def used(a, P):
    """这种奏法的录音取自哪几套，多的在前"""
    return [k for k, _ in Counter(P.S[i]['src'].replace('\\', '/').split('/')[0] for i in P.arts[a]['ids']).most_common()]


def cite(k):
    n, who, _, url, *_ = SETS[k]; return f"“{n}”，{who}。许可 Creative Commons Attribution 4.0 International，https://creativecommons.org/licenses/by/4.0/ 。来源 {url} 。改动：{CHANGED}。"


def owed(packs):
    """用到这些录音包的曲子，公开发布时要带上的署名"""
    ks = dict.fromkeys(s['src'].replace('\\', '/').split('/')[0] for P in packs for s in P.S); return [cite(k) for k in ks if SETS[k][2] == BY and k not in MUSIC_FREE]


def page():
    from .instruments import INSTR
    from .kit import _FAMZH
    from .pack import dressed, load, packs
    from .patterns import DRUMS
    from . import drums
    H = packs(); by, old, art = {}, {}, {}; short = {k: v[0].split('（')[0] for k, v in SETS.items()}; zh = dict(sus='', stac='短音', trem='震音', spic='跳弓', pizz='拨奏', tasto='近指板', mute='弱音', straight='直式弱音', harmon='哈蒙弱音', roll='滚奏', soft='软槌', hard='硬槌', mbira='')
    for x in INSTR.values():
        if x.name not in H: old.setdefault(_FAMZH.get(x.family, x.family), []).append(x.zh); continue
        P = load(H[x.name][0]); spec = H[x.name][1]; sets = {}
        for a in dict.fromkeys([spec.get('main', 'sus'), *spec.get('arts', {}).values()]):
            for s in used(a, P): sets.setdefault(s, []).append(zh.get(a, a))
        one = len(sets) == 1; by.setdefault(_FAMZH.get(x.family, x.family), []).append(f"| {x.zh} `{x.name}` | " + '；'.join(short[s] + ('' if one or not any(v) else f"（{'、'.join(q or '平常' for q in v)}）") for s, v in sets.items()) + f" | {'替身：' + d.said if (d := dressed(x)).said else '真的琴，音箱是算出来的' if spec.get('amp') else '真的这件'} |")
    o = ['# 声音来源（程序生成：python -m yue words，不要手改）', '', '这里说明每件乐器的声音是谁录的、按什么许可用。录音都做过处理：' + CHANGED + '。做法全在 `scripts/`，从原始录音一条命令重做。', '', '## 要署名的', '',
         '下面两套是 CC BY 4.0。用到萨克斯的曲子公开发布时请带上第一句（验收单会把它印出来）；电钢琴的作者写明奏出来的音乐不必署名，再分发录音本身（比如这个仓库）时才要。', '',
         f"- 萨克斯：{cite('MTG.SoloSax')}", f"- 电钢琴：{cite('jlearman.jRhodes3d')}", '', '## 各套录音', '']
    for k, (n, who, lic, url, rev, note) in SETS.items(): o.append(f"- **{n}**：{who}。许可 {lic}　来源 {url}" + (f"　提交 `{rev[:12]}`" if rev else '') + (f"　{note}。" if note else ''))
    o += ['', '## 每件乐器取自哪套', '']
    for f, rows in by.items(): o += [f"### {f}", '', '| 乐器 | 取自 | 是不是真的这件 |', '|---|---|---|', *rows, '']
    o += ['### 鼓与打击', '', '架子鼓用于 `std` `jazz` `brush` `room` `power`；手持打击、大鼓、锣在各套鼓组里通用。这套鼓录的时候是用塑料鼓刷打的：`brush` 是原样，另外四套的鼓槌感是照鼓槌录音的谱补上去的。', '', '| 鼓件 | 取自 |', '|---|---|']; rows = {}
    for n in dict.fromkeys(k for K in (*drums.KITS.values(), drums.HAND) for k in K):
        s = {}; d = [K[n] for K in (*drums.KITS.values(), drums.HAND) if n in K]
        for p in dict.fromkeys(p for q in d for p in [*(p for p, _ in q['parts']), *q.get('alt', {}).values(), *([q['roll']] if q.get('roll') else [])]):
            for t in used(p, drums.Piece.of(p).pack): s[t] = 1
        rows.setdefault('；'.join(short[t] for t in s), []).append(DRUMS[n].zh + ('（替身）' if d[0].get('say') else ''))
    o += [f"| {'、'.join(v)} | {k} |" for k, v in rows.items()] + ['', '## 仍用旧音色库（GeneralUser GS）的', '', '没有合适的真录音，或试过不比它更像：', ''] + [f"- {f}：{'、'.join(v)}" for f, v in old.items()]
    return '\n'.join(o + ['', '`electronic` `dance` `orchestra` 鼓组和上面没列的打击也取自它；`808` `909` `techno` 与 `synth(…)` 的声音是算出来的，不是录音。']) + '\n'
