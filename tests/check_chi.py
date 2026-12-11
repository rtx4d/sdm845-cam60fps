#!/usr/bin/env python3
"""Check the chi / CamX patches against the committed blobs.

usage: check_chi.py FIXTURES

- the known patches of each device turn its stock blobs into the committed ones
- on the devices patched the FindBestSensorMode way (Nubia), the chiscan
  heuristics alone give the committed chi
"""
import glob
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import chiscan  # noqa: E402
from cam60.known_patches import PATCHES  # noqa: E402


def main():
    fixtures = sys.argv[1]
    objdump = shutil.which('llvm-objdump')
    failed = 0
    for device in sorted(os.listdir(fixtures)):
        for patched in sorted(glob.glob(os.path.join(fixtures, device, 'patched', '**', '*'), recursive=True)):
            rel = os.path.relpath(patched, os.path.join(fixtures, device, 'patched'))
            patches = [p for p in PATCHES if p['device'] == device and p['blob'] == rel]
            if not patches:
                continue
            stock = open(os.path.join(fixtures, device, 'stock', rel), 'rb').read()
            want = open(patched, 'rb').read()
            data = stock
            for p in patches:
                find = chiscan.hexbytes(p['find'])
                assert data.count(find) == 1, (device, p['what'])
                data = data.replace(find, chiscan.hexbytes(p['replace']))
            ok = data == want
            print('%s %s %s known patches' % ('OK  ' if ok else 'FAIL', device, os.path.basename(rel)))
            failed += not ok

            if device.startswith('nubia') and rel.endswith('com.qti.chi.override.so') and objdump:
                elf = chiscan.Elf(stock)
                data = bytearray(stock)
                for _, off, size, new in chiscan.heuristics(elf, chiscan.disassemble(objdump, os.path.join(
                        fixtures, device, 'stock', rel), elf.is64)):
                    data[off : off + size] = new
                ok = bytes(data) == want
                print('%s %s %s heuristics' % ('OK  ' if ok else 'FAIL', device, os.path.basename(rel)))
                failed += not ok
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
