# 作曲工具：agent 从这里开始

你会拿到一句或一段关于音乐的要求。用这个工具，你写一份文本谱，它负责核对、演奏、发声、导出。
它的规矩只有一条：**说到做到，写错不放过。** 谱面和声音要过全部规则才有成品；有意破格可以，但要写明理由。

## 准备

需要 Python 3.11–3.13。所有命令都在仓库根目录运行。

```
python -m venv .venv
.venv/bin/python -m pip install -e .            # Windows：.venv\Scripts\python -m pip install -e .
.venv/bin/python -m yue.selftest                # 应报“失败 0”
```
下面的 `python` 都指这个环境里的。Windows 终端乱码时设 `PYTHONIOENCODING=utf-8`。首次运行要编译数值代码，会慢一两分钟。同一时间只渲染一首，别的会打印“排队中”等着。
有普通话歌词时加装 `.[lyrics]`（自动查声调）；装了 MuseScore 4 会多出 PDF 乐谱，没装也有 MusicXML。

## 做一首

1. 读 [docs/brief.md](docs/brief.md)，把要求写成 `songs/x.brief.json`。必填四项（用在哪、多长、什么感觉、不要什么）从对方话里读；真缺才问，只问缺的。
2. `python -m yue new songs/x.brief.json songs/x.py`：核对输入，生成谱的骨架。
3. 读 [docs/language.md](docs/language.md)（写法）和 [docs/craft.md](docs/craft.md)（怎么写得好），照 [docs/workflow.md](docs/workflow.md)（步骤）写谱。[examples/](examples/) 里十五首过了全部关卡，各带输入，先看和你要写的最近的一首：巴洛克 `baroque`、圆舞曲 `waltz`、拉格泰姆 `ragtime`、大乐队 `big_band`、爵士三重奏 `cafe`、八位机 `chiptune`、合成器浪潮 `synthwave`、电子舞曲 `dance`、Lo-fi `lofi`、氛围 `rain_ride`、武侠 `wuxia`、国风 `ferry`、史诗管弦 `epic`、七拍追逐 `seven`、带歌词的流行 `leave_you`。
4. `python -m yue check songs/x.py`，把“必须”“应当”逐条处理干净。报错带行号，报告带小节、拍和时间；`--all` 列出每一处。
5. `python -m yue build songs/x.py`。退出码 0 才算完成（1 = 谱子要改；2 = 写法有误，照打印的行号改；3 = 曲子过了关，但工具自己把源码、声音、乐谱对不上账，改谱没用，把打印的几行报给维护者；4 = 内存不够、外部程序崩了这类机器的问题，谱子不用改，原样再跑一遍），成品在 `outputs/曲名/`：音频、MIDI、乐谱、总览图、验收单。
6. 看一眼总览图和验收单，确认没有和要求对不上的地方，再交给对方：音频、验收单，外加一句最没把握的是哪里。

只想先看谱：`python -m yue score songs/x.py`，几十秒出总谱、分谱 PDF，不渲染。改稿时用 `python -m yue view songs/x.py`（谁在哪几小节出声、哪些是继承来的；加 `--only "A:1-4"` 看逐拍网格和纵向音程）、`python -m yue draft songs/x.py --only A`（只渲一段）。

## 查资料

- `python -m yue find 词 [词 …]`：知识库、规则、主张、乐器、鼓型、织体、和弦进行、音阶、效果、演奏法一起查，几个词一次查完；查 raga、木卡姆、日本音阶的名字会给出上下行、重心、能停的音和特征句。动笔前先查你要用的手法和语汇，比凭记忆可靠。
- `python -m yue rules jazz`：只列一种语汇适用的规则。动笔前看一遍，比写完再改省事。
- `knowledge/*.json`：乐理与做法，每条带准确说明、什么时候用、能直接编译的写法、相关规则。
- [docs/words.md](docs/words.md) 全部名字，[docs/claims.md](docs/claims.md) 全部主张，[docs/rules.md](docs/rules.md) 全部规则，[docs/synth.md](docs/synth.md) 造音色的字段与能随时间变的参数。这四份由程序生成，规则那份很长，平时用上面的命令。

## 规矩

- 先有一段单独哼得出来的旋律，再谈结构。规则只能排除毛病，不能替你写出好曲子。
- 不要为了过关去改小毛病改出大毛病；同一处改三次还不过，回头改它的上一层（和声、音区、编制）。
- `s.allow` 只写真正的音乐理由。觉得规则冤枉了合法的写法，就把最小的例子报给维护者，不要用 allow 糊过去。
- 没有听过的东西不要说好听。
- 选音色先选真录音：词表里标“录”的是真人演奏的录音，标“替”的是拿近似的乐器顶替，什么都没标的是旧音色库的采样，差一截。主角和长时间露在外面的声音尽量用标“录”又不带“替”的；曲子非那件不可时照用，验收单会写明，交付时跟对方说一声。
- 要改工具本身：改完跑 `python -m yue.selftest`、`python -m yue.rules`、`python -m yue.sources`（型库与出处的抄本逐点比对；新加或改动有公认写法的型，先在 yue/sources.py 登记出处和抄本）、动过音色库、采样器或乐器音域的再跑 `python -m yue.calibrate`（重量音准和响度的修正表，几分钟）、动过录音包（`yue/assets/packs/`，由 `python -I scripts/make_packs.py 包名` 从原始录音重做）、`yue/pack.py` 或 `yue/drums.py` 的跑 `python -m yue.calibrate 包名`（没有音高的打击跑 `python -m yue.drums --level`）和 `python tests/test_packs.py 乐器名`、`python tests/test_drums.py`、`python -m yue.tech knowledge/*.json`，再 `python -m yue words` 重写文档、`python -m pytest`。新规则必须带会触发的坏例和不触发的好例。
