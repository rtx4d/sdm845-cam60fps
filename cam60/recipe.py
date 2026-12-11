"""Recipes: per device sensor module edits as runtime ops.

A recipe is a Python file with
  BLOBS     sensor module paths, as listed in proprietary-files.txt
  FUNCTION  name of the blob fixup function to emit
  COMMENT   what the edit does, emitted above the op list
  ops(m)    -> list of runtime ops, m is the stock cam60.pp.Module

Ops (see runtime.pp_apply):
  ('expect', mode, {field: value})            assert record / image stream fields
  ('copy_mode', dst, src)                      registers, timing and streams of src
  ('regs_from', dst, src, addrs or None)       register values of src (None: all)
  ('regs', dst, {addr: byte})
  ('regs16', dst, {addr: value})               big endian register pairs
  ('stream', dst, index, {field: value})       index 0 image, 1 PDAF; x y width height
  ('stream_copy', dst, index, src)
  ('record', dst, {field: value})              streams line_length frame_length min_hblank
                                               min_vblank pixel_clock hbin vbin fps
  ('capability', dst, value)                   0 normal, 1 high speed
  ('pd_copy', dst, src, width_blocks)          PDAF pattern of src, in place
"""
import importlib.util
import inspect
import os

from . import runtime, smia


def load(path):
    spec = importlib.util.spec_from_file_location(os.path.splitext(os.path.basename(path))[0], path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def crop_mode(dst, rows_from, pll_from, width, height, sensor_width, line_length, frame_length,
              pixel_clock, fps=60.0, analog_crop=True, pll=None, pd_from=None, expect=None, vblank_margin=10):
    """Turn mode dst into a non-binned width x height crop from the sensor center.

    rows_from: mode whose registers (rows, readout, PDAF) the crop starts from,
               usually the non-binned 16:9 / 4K mode
    pll_from:  mode whose PLL and CSI rate it takes, usually the full size mode
    analog_crop: crop with x start / end (shorter lines if the sensor allows it,
               the IMX519 does, the IMX499 doesn't), else read the full width
               and crop digitally
    pll:       {register: value} on top of pll_from, e.g. {0x0306: 341} for a
               faster VT clock (regs16)
    pd_from:   keep the PDAF stream and copy the PD pattern of this mode,
               else drop the PDAF stream
    """
    x0 = (sensor_width - width) // 2
    window = {0x0340: frame_length, 0x0342: line_length, 0x040C: width, 0x040E: height,
              0x034C: width, 0x034E: height}
    if analog_crop:
        window.update({0x0344: x0, 0x0348: x0 + width - 1, 0x0408: 0})
    else:
        window.update({0x0408: x0})
    ops = []
    if expect:
        ops.append(('expect', dst, expect))
    ops += [
        ('regs_from', dst, rows_from, None),
        ('regs_from', dst, pll_from, list(smia.PLL_REGS)),
        ('regs16', dst, {**(pll or {}), **window}),
        ('stream', dst, 0, {'width': width, 'height': height}),
    ]
    record = {'line_length': line_length, 'frame_length': frame_length,
              'min_vblank': frame_length - height - vblank_margin, 'pixel_clock': pixel_clock,
              'hbin': 1, 'vbin': 1, 'fps': fps}
    if pd_from is None:
        record = {'streams': 1, **record}
        ops.append(('record', dst, record))
    else:
        ops += [('stream_copy', dst, 1, pd_from), ('record', dst, record),
                ('pd_copy', dst, pd_from, width // 16)]
    return ops


def apply(ops, data):
    data = bytearray(data)
    runtime.pp_apply(data, ops)
    return data


# emit extract-files.py code

REG_OPS = {'regs': '0x%02X', 'regs16': '%d'}


def fmt_value(v):
    if isinstance(v, float):
        return repr(v)
    return repr(v)


def fmt_op(op):
    name, dst, *args = op
    parts = [repr(name), str(dst)]
    for a in args:
        if isinstance(a, dict) and name in REG_OPS:
            parts.append('{' + ', '.join('0x%04X: %s' % (k, REG_OPS[name] % v) for k, v in a.items()) + '}')
        elif isinstance(a, dict):
            parts.append('{' + ', '.join('%r: %s' % (k, fmt_value(v)) for k, v in a.items()) + '}')
        elif isinstance(a, (list, tuple)) and name == 'regs_from':
            parts.append('(' + ', '.join('0x%04X' % x for x in a) + (',)' if len(a) == 1 else ')'))
        else:
            parts.append(repr(a))
    return '(' + ', '.join(parts) + ')'


def runtime_source():
    src = inspect.getsource(runtime)
    return src[src.index('import struct') :].rstrip() + '\n'


def emit(recipe, ops):
    lines = [runtime_source(), '', '']
    lines.append('def %s(ctx, file, file_path, *args, **kwargs):' % recipe.FUNCTION)
    for c in recipe.COMMENT.strip().splitlines():
        lines.append(('    # ' + c.strip()).rstrip())
    lines += [
        "    with open(file_path, 'rb') as f:",
        '        data = bytearray(f.read())',
        '    pp_apply(data, [',
    ]
    for op in ops:
        lines.append('        %s,' % fmt_op(op))
    lines += [
        '    ])',
        "    with open(file_path, 'wb') as f:",
        '        f.write(data)',
    ]
    entry = ['', 'blob_fixups entry:', '']
    blobs = recipe.BLOBS
    if len(blobs) == 1:
        entry.append('    %r: blob_fixup()' % blobs[0])
    else:
        entry += ['    ('] + ['        %r,' % b for b in blobs] + ['    ): blob_fixup()']
    entry.append('        .call(%s, need_tmp_dir=False),' % recipe.FUNCTION)
    return '\n'.join(lines) + '\n' + '\n'.join('# ' + e if e else '#' for e in entry) + '\n'
