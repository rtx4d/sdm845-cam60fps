#!/usr/bin/env python3
"""Report the sensor modes of a CamX sensor module binary.

usage: ppdump.py module.bin [--regs A,B] [--pd] [--nodes]

  --regs A,B   registers that differ between modes A and B
  --pd         per mode PDAF pattern entries
  --nodes      every descriptor (id, name, offset, size)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cam60 import smia  # noqa: E402
from cam60.pp import Module  # noqa: E402


def mode_rows(m):
    rows = []
    for mode in m.modes:
        streams = mode.streams()
        regs = mode.regs()
        s = smia.describe(regs)
        row = {
            'mode': mode.index,
            'image': '%dx%d' % (streams[0]['width'], streams[0]['height']),
            'pd': '%dx%d' % (streams[1]['width'], streams[1]['height']) if len(streams) > 1 else '-',
            'used': mode.get('streams'),
            'fps': mode.get('fps'),
            'll': mode.get('line_length'),
            'fll': mode.get('frame_length'),
            'pclk': mode.get('pixel_clock') / 1e6,
            'bin': '%dx%d' % (mode.get('hbin'), mode.get('vbin')),
            'cap': {0: 'normal', 1: 'HFR', None: '?'}.get(mode.capability, mode.capability),
            'smia': s,
        }
        if s and s.get('vt_clk'):
            # line length units per VT clock, fixed for a sensor: predicts the PLL
            # a new timing needs
            row['ratio'] = row['ll'] * row['fll'] * row['fps'] / 1e6 / s['vt_clk']
        row['binned'] = (s['binning'] not in (0, 0x11)) if s else row['bin'] != '1x1'
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('module')
    ap.add_argument('--regs')
    ap.add_argument('--pd', action='store_true')
    ap.add_argument('--nodes', action='store_true')
    a = ap.parse_args()
    m = Module.load(a.module)

    print('%s: %s, %d nodes, %d modes' % (os.path.basename(a.module), ', '.join(m.strings('sensorName')) or '?',
                                         len(m.desc), len(m.modes)))
    if a.nodes:
        for i in sorted(m.desc):
            print('  %5d %-32s 0x%06x %d' % (i, *m.desc[i]))
        return

    rows = mode_rows(m)
    print('\nmode  image      pd        str  fps     line  frame  pclk(M)  bin  cap     sensor (SMIA)')
    for r in rows:
        s = r['smia']
        sensor = '-'
        if s:
            sensor = 'out %dx%d bin %s x %d-%d y %d-%d dig@%d,%d' % (
                *s['output'], smia.binning_text(s['binning']), s['analog'][0], s['analog'][2],
                s['analog'][1], s['analog'][3], s['digital'][0], s['digital'][1])
            if s.get('vt_vco'):
                sensor += ' vt %.0fMHz' % s['vt_vco']
            if s.get('op_vco'):
                sensor += ' op %.0fMHz' % s['op_vco']
            if s.get('link_mbps'):
                sensor += ' csi %dMbps' % s['link_mbps']
            if r.get('ratio'):
                sensor += ' k=%.2f' % r['ratio']
        print('%4d  %-10s %-9s %3d  %-7g %5d  %5d  %7.1f  %-4s %-7s %s' % (
            r['mode'], r['image'], r['pd'], r['used'], r['fps'], r['ll'], r['fll'], r['pclk'], r['bin'],
            r['cap'], sensor))

    ratios = [r['ratio'] for r in rows if r.get('ratio')]
    if ratios:
        k = sorted(ratios)[len(ratios) // 2]
        top = max(rows, key=lambda r: (r['smia'] or {}).get('vt_vco', 0))
        print('\nk = line_length * frame_length * fps / VT clock = %.2f, VT clock = VT VCO / (0x0301 * 0x0303)'
              % k)
        print('fastest stock VT VCO: %.0f MHz (mode %d)' % (top['smia']['vt_vco'], top['mode']))
        print('line length L, frame length F at 60 fps need VT VCO = L * F * 60 * (0x0301 * 0x0303) / k')

    hint = [r for r in rows if r['fps'] >= 59 and r['binned']]
    if hint:
        print('\n60 fps modes are binned (%s): replace a mode with a non-binned crop, see README'
              % ', '.join(str(r['mode']) for r in hint))

    if a.pd:
        for name, entries in m.pd_entries().items():
            print('\n' + name)
            for k, e in enumerate(entries):
                print('  mode %d: %s' % (k, e))

    if a.regs:
        x, y = (int(v) for v in a.regs.split(','))
        rx, ry = m.modes[x].regs(), m.modes[y].regs()
        print('\nregisters, mode %d -> mode %d' % (x, y))
        for addr in sorted(set(rx) | set(ry)):
            if rx.get(addr) != ry.get(addr):
                fmt = lambda r: '%02X' % r[addr] if addr in r else '--'  # noqa: E731
                print('  %04X: %s -> %s' % (addr, fmt(rx), fmt(ry)))


if __name__ == '__main__':
    main()
