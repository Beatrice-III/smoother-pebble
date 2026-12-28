"""从原始录音重做录音包。python -I scripts/make_packs.py [包名 …]（不写包名就列出有哪些）。做完再跑 python -m yue.calibrate <包名> 量修正表。

每个配方是一个函数：读哪些文件、怎么裁、哪几层力度、哪种奏法给哪些记号，写在同目录的 packs_*.py 里（各件乐器各写各的文件，互不相干）。
"""
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8'); recipes = {}
    for f in sorted(HERE.glob('packs_*.py')): recipes.update(importlib.import_module(f.stem).PACKS)
    if not sys.argv[1:]: print('  '.join(recipes))
    for n in sys.argv[1:]:
        if n not in recipes: raise SystemExit(f"没有配方 {n}；有：{'  '.join(recipes)}")
        recipes[n]()
