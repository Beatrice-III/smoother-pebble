"""python -m yue.rules [规则或领域…]：每条规则的坏例必须触发、好例必须不触发"""
import sys
from .core import selftest
sys.stdout.reconfigure(encoding='utf-8')
n, bad = selftest(set(sys.argv[1:]) or None)
for b in bad: print('✗', *b)
print(f'{n} 条，{len(bad)} 处不对'); sys.exit(bool(bad))
