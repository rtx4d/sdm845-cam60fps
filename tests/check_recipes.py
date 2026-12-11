#!/usr/bin/env python3
"""Check that every recipe reproduces the committed sensor modules byte for byte.

usage: check_recipes.py FIXTURES

FIXTURES/<recipe name>/{stock,patched}/<blob path>, e.g. extracted from the
vendor commits with:

  c=$(git -C vendor/nubia/nx606j log --format=%H --grep='1080p60' -1)
  git -C vendor/nubia/nx606j show $c^:proprietary/vendor/lib/camera/X.bin > FIXTURES/nubia_nx606j/stock/vendor/lib/camera/X.bin
  git -C vendor/nubia/nx606j show $c:proprietary/vendor/lib/camera/X.bin > FIXTURES/nubia_nx606j/patched/vendor/lib/camera/X.bin

The emitted extract-files.py code is checked too: it runs standalone on the
stock blob and has to give the same bytes.
"""
import glob
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cam60 import recipe as rc  # noqa: E402
from cam60.pp import Module  # noqa: E402


def run_emitted(code, function, path):
    scope = {}
    exec(compile(code, '<emitted>', 'exec'), scope)
    scope[function](None, None, path)


def main():
    fixtures = sys.argv[1]
    failed = 0
    for path in sorted(glob.glob(os.path.join(ROOT, 'recipes', '*.py'))):
        name = os.path.splitext(os.path.basename(path))[0]
        recipe = rc.load(path)
        for blob in recipe.BLOBS:
            stock = os.path.join(fixtures, name, 'stock', blob)
            patched = os.path.join(fixtures, name, 'patched', blob)
            if not os.path.exists(stock):
                print('SKIP %s %s (no fixture)' % (name, os.path.basename(blob)))
                continue
            data = open(stock, 'rb').read()
            ops = recipe.ops(Module(data))
            ok = rc.apply(ops, data) == open(patched, 'rb').read()
            with tempfile.NamedTemporaryFile(delete=False) as tmp:
                tmp.write(data)
            run_emitted(rc.emit(recipe, ops), recipe.FUNCTION, tmp.name)
            ok_emit = open(tmp.name, 'rb').read() == open(patched, 'rb').read()
            os.unlink(tmp.name)
            print('%s %s %s (emitted code %s)' % ('OK  ' if ok and ok_emit else 'FAIL', name,
                                                   os.path.basename(blob), 'ok' if ok_emit else 'differs'))
            failed += not (ok and ok_emit)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
