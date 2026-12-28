"""一个给 agent 用的作曲工具。先读 AGENTS.md。

  python -m yue new x.brief.json songs/x.py   核对输入，生成谱的骨架
  python -m yue check songs/x.py [--all]      谱面关：编译、规则、主张、乐谱能不能写出来（几秒）；--all 列出每一处，不写每条只列三处
  python -m yue view songs/x.py [--only "A:1-4"]   段落×声部在场表；给了 --only 再打印逐拍网格与每一刻的纵向音程
  python -m yue draft songs/x.py [--only A] [--tracks bass,drums]   不管关卡，先渲染一段来试听，并量出每轨每段的响度与亮度、主旋律逐段清不清楚、hook 实际唱了几遍
  python -m yue score songs/x.py [--out 文件夹]   只出乐谱：MIDI、MusicXML、总谱与分谱 PDF，不渲染、不过关卡，几秒到几十秒；默认写到 work/score/标题/
  python -m yue build songs/x.py              全部关卡都过，才出音频、MIDI、乐谱和验收单
  python -m yue find 词 [词 …]                在知识库、规则、主张、乐器、鼓型、和弦进行、效果…里查，一次可以查好几个；要同时满足就加引号：find "拉丁 4/4"
  python -m yue rules 语汇                    只列这种语汇适用的规则，如 rules jazz
  python -m yue words                        由程序重写 docs/ 里的 words.md、claims.md、rules.md、synth.md，和录音的出处 yue/assets/声音来源.md

都在仓库根目录运行。退出码：0 通过；1 没过关，谱子要改；2 写法有误；3 曲子过了关，工具自己对不上账；4 机器的问题（内存、磁盘、外部程序），谱子不用改，原样再跑。
"""
import argparse, sys, warnings
from pathlib import Path


def main():
    sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
    from .env import fault
    from .grid import YueError
    ap = argparse.ArgumentParser(prog='python -m yue', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['new', 'check', 'view', 'draft', 'score', 'build', 'find', 'rules', 'words']); ap.add_argument('path', nargs='?'); ap.add_argument('to', nargs='*')
    ap.add_argument('--only', help='只看或只渲染这一段，如 A 或 "A:1-4"'); ap.add_argument('--tracks', help='只渲染这几轨，逗号隔开'); ap.add_argument('--out', help='写到哪里'); ap.add_argument('--all', action='store_true', help='check、build 列出每条规则的全部命中')
    a = ap.parse_args()
    if a.cmd != 'words' and not a.path: ap.error(f'{a.cmd} 后面要给文件或词')
    if a.cmd != 'find' and len(a.to) > (a.cmd == 'new'): ap.error(f"多了 {' '.join(a.to)}")
    try:
        if a.cmd == 'new':
            from .brief import load, skeleton
            b = load(a.path); to = Path(a.to[0] if a.to else Path('songs') / (Path(a.path).name.split('.')[0] + '.py'))
            if to.exists(): raise YueError(f"{to} 已经有了，不覆盖")
            to.parent.mkdir(parents=True, exist_ok=True); name = to.stem; dst = to.parent / f'{name}.brief.json'
            if dst.resolve() != Path(a.path).resolve(): dst.write_bytes(Path(a.path).read_bytes())
            to.write_text(skeleton(b, name), encoding='utf-8', newline='\n'); print(f"输入没有问题。骨架在 {to}")
        elif a.cmd == 'find':
            from .docsgen import lookup
            print('\n\n'.join(lookup(q) for q in [a.path, *a.to]))
        elif a.cmd == 'rules':
            from .docsgen import rules_for
            print(rules_for(a.path))
        elif a.cmd == 'words':
            from .docsgen import write
            if not Path('docs').is_dir(): raise YueError("在仓库根目录里运行（找不到 docs/）")
            print('写好了：' + '、'.join(write()))
        elif a.cmd == 'check':
            from .build import check
            r = check(a.path, a.all); sys.exit(0 if r is True else r or 1)
        elif a.cmd == 'build':
            from .build import build
            r = build(a.path, a.out, a.all); sys.exit(0 if r is True else r or 1)
        elif a.cmd == 'score':
            import re
            from .build import load, paper
            song = load(a.path); name = re.sub(r'[\\/:*?"<>|]', '_', song.title); r = paper(song, (Path(a.out) if a.out else Path('work') / 'score' / name) / name, True)
            print(r); sys.exit(3 if '（乐谱自检有' in r or '（PDF 有' in r else 0)
        else:
            from .build import heard, load, meters, Turn
            song = load(a.path); song.build()
            if a.cmd == 'view':
                from .view import view, HEAD
                print(HEAD); print(view(song, a.only))
            else:
                from . import render as R
                if a.out and Path(a.out).suffix.lower() != '.wav': raise YueError(f"--out 要写成 .wav 文件，如 {Path(a.out).with_suffix('.wav')}")
                wav = Path(a.out) if a.out else Path('work') / 'draft' / (f"{song.title}_{a.only or ''}_{a.tracks or ''}".replace(':', '-').replace(' ', '').replace(',', '+').strip('_') + '.wav')
                with Turn(): _, info = R.render(song, out=wav, sections=a.only, tracks=a.tracks.split(',') if a.tracks else None)
                print('\n'.join([meters(song, info), *heard(song, info)])); print(wav)
    except YueError as e: print(f"写法有误：{e}"); sys.exit(2)
    except Exception as e:
        if not (why := fault(e)): raise
        print(f"这次没跑完，是机器的问题，不是谱子的问题：{why}。谱子不用改，过一会儿原样再跑一遍。"); sys.exit(4)


if __name__ == '__main__': main()
