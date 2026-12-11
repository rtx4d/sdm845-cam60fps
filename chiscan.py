#!/usr/bin/env python3
"""Find the sensor mode selection patches in com.qti.chi.override.so (and camera.qcom.so).

usage: chiscan.py BLOB [--objdump llvm-objdump] [--dump DIR]

1. known patches: find signatures of the devices in recipes/ that match this
   blob exactly once carry over as they are
2. heuristics (FindBestSensorMode built with inlined conditions, Nubia style,
   32-bit Thumb and AArch64):
   - frame rate: |modeFps - requestedFps| < 0.5 -> -(modeFps - requestedFps) < 0.5,
     so modes at least as fast as requested pass (vabs -> vneg, fabs -> fneg)
   - aspect ratio: the best difference starts at 10.0 and only modes at least as
     close pass, 0.21875 lets 16:9 modes through for a 4:3 preview but keeps
     the 4:3 modes out of 16:9 video
   Check every candidate in the disassembly, the second one especially.
3. --dump DIR writes the disassembly around the code that logs the sensor mode
   selection strings, for patching by hand
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cam60.known_patches import PATCHES  # noqa: E402

ANCHORS = (
    'Select sensor mode condition', 'aspectRatioDiff', 'Selecting mode', 'SelectedMode',
    'IsMatchingWidth', 'IsMatchingHeight', 'IsMatchingAspectRatio', 'IsMatchingFrameRate',
    'IsMatchingBestResolution', 'FindBestSensorMode', 'optimal width', 'BatchSize: %u FPS',
)


def hexbytes(sig):
    return bytes.fromhex(sig.replace(' ', ''))


def sig(data):
    return ' '.join('%02X' % b for b in data)


class Elf:
    def __init__(self, data):
        assert data[:4] == b'\x7fELF', 'not an ELF file'
        self.data = data
        self.is64 = data[4] == 2
        if self.is64:
            phoff, = struct.unpack_from('<Q', data, 0x20)
            phentsize, phnum = struct.unpack_from('<HH', data, 0x36)
        else:
            phoff, = struct.unpack_from('<I', data, 0x1C)
            phentsize, phnum = struct.unpack_from('<HH', data, 0x2A)
        self.loads = []
        for k in range(phnum):
            o = phoff + k * phentsize
            if self.is64:
                ptype, _, offset, vaddr, _, filesz = struct.unpack_from('<IIQQQQ', data, o)
            else:
                ptype, offset, vaddr, _, filesz = struct.unpack_from('<IIIII', data, o)
            if ptype == 1:
                self.loads.append((offset, vaddr, filesz))

    def offset(self, vaddr):
        for off, va, size in self.loads:
            if va <= vaddr < va + size:
                return vaddr - va + off
        return None

    def vaddr(self, offset):
        for off, va, size in self.loads:
            if off <= offset < off + size:
                return offset - off + va
        return None


def unique_sig(data, start, size, replace):
    """Grow find/replace context around data[start:start + size] until it is unique."""
    before = after = 4
    while before + after < 48:
        a, b = start - before, start + size + after
        if data.count(data[a:b]) == 1:
            new = data[a:start] + replace + data[start + size : b]
            return sig(data[a:b]), sig(new)
        before, after = before + 2, after + 2
    return None


def disassemble(objdump, path, is64):
    cmd = [objdump, '-d', '--no-show-raw-insn', path]
    if not is64:
        cmd.insert(2, '--triple=thumbv7-linux-android')
    out = subprocess.run(cmd, capture_output=True, text=True, errors='replace').stdout
    insns = []
    for line in out.splitlines():
        m = re.match(r'\s*([0-9a-f]+):\s+(\S+)\s*(.*)', line)
        if m:
            insns.append((int(m.group(1), 16), m.group(2), m.group(3).split('//')[0].split('@')[0].strip()))
    return insns


def heuristics(elf, insns):
    data = elf.data
    found = []
    half = re.compile(r'#(?:5\.0+e-01|0\.5)')
    ten = re.compile(r'#(?:1\.0+e\+01|10\.0)')
    for k, (addr, mn, ops) in enumerate(insns):
        if mn not in ('vabs.f32', 'fabs'):
            continue
        dst = ops.split(',')[0].strip()
        cmp = [x for x in insns[k + 1 : k + 4] if x[1] in ('vcmpe.f32', 'vcmp.f32', 'fcmpe', 'fcmp')
               and x[2].split(',')[0].strip() == dst]
        if not cmp:
            continue
        other = cmp[0][2].split(',')[1].strip()
        lo = max(0, k - 400)
        if not any(x[1] in ('vmov.f32', 'fmov') and x[2].split(',')[0].strip() == other and half.search(x[2])
                   for x in insns[lo:k]):
            continue
        off = elf.offset(addr)
        word = data[off : off + 4]
        if elf.is64:
            (w,) = struct.unpack('<I', word)
            new = struct.pack('<I', w ^ 0x00018000)  # fabs -> fneg
        else:
            h1, h2 = struct.unpack('<HH', word)
            new = struct.pack('<HH', h1 | 1, h2 & ~0x80)  # vabs -> vneg
        found.append(('frame rate: |d| < 0.5 -> -d < 0.5 at 0x%x' % addr, off, 4, new))

        # best aspect ratio difference initialized to 10.0 near the check
        for addr2, mn2, ops2 in insns[lo : k + 400]:
            if mn2 in ('vmov.f32', 'fmov') and ten.search(ops2) and abs(addr2 - addr) < 0x800:
                off2 = elf.offset(addr2)
                if elf.is64:
                    (w,) = struct.unpack_from('<I', data, off2)
                    new2 = struct.pack('<I', (w & ~(0xFF << 13)) | (0x4C << 13))
                else:
                    h1, h2 = struct.unpack_from('<HH', data, off2)
                    new2 = struct.pack('<HH', (h1 & ~0xF) | 0x4, (h2 & ~0xF) | 0xC)
                found.append(('aspect ratio candidate: %s 10.0 -> 0.21875 at 0x%x' % (ops2.split(',')[0], addr2),
                              off2, 4, new2))
    return found


def xrefs(elf, insns, targets):
    """Code addresses that load the address of one of targets (vaddr -> name)."""
    result = []
    last = {}
    for k, (addr, mn, ops) in enumerate(insns):
        if not elf.is64:
            m = re.match(r'(r\d+), \[pc, #(-?0x[0-9a-f]+|-?\d+)\]', ops)
            if mn.startswith('ldr') and m:
                la = ((addr + 4) & ~3) + int(m.group(2), 0)
                lo = elf.offset(la)
                if lo is not None:
                    last[m.group(1)] = struct.unpack_from('<I', elf.data, lo)[0]
            m = re.match(r'(r\d+), pc$', ops)
            if mn == 'add' and m and m.group(1) in last:
                v = (last[m.group(1)] + addr + 4) & 0xFFFFFFFF
                if v in targets:
                    result.append((addr, targets[v], k))
        else:
            m = re.match(r'(x\d+), (0x[0-9a-f]+)', ops)
            if mn == 'adrp' and m:
                last[m.group(1)] = int(m.group(2), 16)
            m = re.match(r'(x\d+), (x\d+), #(0x[0-9a-f]+|\d+)', ops)
            if mn == 'add' and m and m.group(2) in last:
                v = last[m.group(2)] + int(m.group(3), 0)
                if v in targets:
                    result.append((addr, targets[v], k))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('blob')
    ap.add_argument('--objdump', default=shutil.which('llvm-objdump') or 'llvm-objdump')
    ap.add_argument('--dump')
    a = ap.parse_args()
    data = open(a.blob, 'rb').read()
    elf = Elf(data)
    name = os.path.basename(a.blob)
    print('%s: %s' % (name, 'AArch64' if elf.is64 else 'ARM / Thumb'))

    strings = [s for s in ANCHORS if s.encode() in data]
    if strings:
        flavor = 'separate IsMatching* functions (Meizu / ZTE style)' if b'IsMatchingWidth' in data else \
                 'FindBestSensorMode with inlined conditions (Nubia / Oppo style)'
        print('sensor mode selection: %s\nlog strings: %s' % (flavor, ', '.join(strings)))
    else:
        print('no sensor mode selection log strings (stripped build), use the known patches or Ghidra')

    print('\nknown patches:')
    any_known = False
    for p in PATCHES:
        if os.path.basename(p['blob']) != name:
            continue
        n = data.count(hexbytes(p['find']))
        if n:
            any_known = True
            print('  %s %s: %s' % ('MATCH' if n == 1 else '%d matches' % n, p['device'], p['what']))
            if n == 1:
                print("    .sig_replace('%s',\n                 '%s')" % (p['find'], p['replace']))
    if not any_known:
        print('  none')

    if not name.startswith('com.qti.chi.override'):
        return
    if not shutil.which(a.objdump) and not os.path.exists(a.objdump):
        print('\n%s not found, skipping the heuristics' % a.objdump)
        return
    insns = disassemble(a.objdump, a.blob, elf.is64)
    print('\nheuristics (%d instructions):' % len(insns))
    for what, off, size, new in heuristics(elf, insns):
        s = unique_sig(data, off, size, new)
        print('  %s' % what)
        if s:
            print("    .sig_replace('%s',\n                 '%s')" % s)

    if a.dump:
        os.makedirs(a.dump, exist_ok=True)
        targets = {}
        for s in strings:
            for m in re.finditer(re.escape(s.encode()), data):
                start = data.rfind(b'\0', 0, m.start()) + 1
                va = elf.vaddr(start)
                if va is not None:
                    targets[va] = s
        refs = xrefs(elf, insns, targets)
        for addr, s, k in refs:
            path = os.path.join(a.dump, '%x_%s.txt' % (addr, re.sub(r'\W+', '_', s)[:40]))
            with open(path, 'w') as f:
                for x in insns[max(0, k - 300) : k + 300]:
                    f.write('%8x: %-10s %s%s\n' % (x[0], x[1], x[2], '   <-- "%s"' % s if x[0] == addr else ''))
        print('\n%d code references to the log strings dumped to %s' % (len(refs), a.dump))


if __name__ == '__main__':
    main()
