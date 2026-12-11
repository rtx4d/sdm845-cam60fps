#!/usr/bin/env python3
"""Apply a recipe to a stock sensor module, or emit it as extract-files.py code.

usage:
  mkmode.py RECIPE STOCK.bin -o OUT.bin     write the edited module
  mkmode.py RECIPE STOCK.bin --emit         print the blob fixup function and
                                            the blob_fixups entry for extract-files.py
  mkmode.py RECIPE STOCK.bin --ops          print the resolved op list

Run ppdump.py on OUT.bin to check the result, then push it to the phone.
"""
import argparse
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from cam60 import recipe as rc  # noqa: E402
from cam60.pp import Module  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('recipe')
    ap.add_argument('stock')
    ap.add_argument('-o', '--output')
    ap.add_argument('--emit', action='store_true')
    ap.add_argument('--ops', action='store_true')
    a = ap.parse_args()

    recipe = rc.load(a.recipe)
    with open(a.stock, 'rb') as f:
        stock = f.read()
    ops = recipe.ops(Module(stock))

    if a.ops:
        for op in ops:
            print(rc.fmt_op(op))
    if a.emit:
        print(rc.emit(recipe, ops))
    if a.output:
        data = rc.apply(ops, stock)
        with open(a.output, 'wb') as f:
            f.write(data)
        print('%s %s' % (hashlib.md5(data).hexdigest(), a.output), file=sys.stderr)


if __name__ == '__main__':
    main()
