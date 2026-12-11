"""Sensor module edits, self-contained (struct only).

mkmode.py --emit pastes this file (from the marker below) together with a
literal op list into extract-files.py, so a recipe runs the same way at
extraction time as in this repo.
"""
# --- runtime ---
import struct


def pp_parse(data):
    # ParameterParser V1.1: 64-byte descriptors {id, name[48], ?, offset, size}
    for h in range(0x20, 0x100, 4):
        table, size, one, base = struct.unpack_from('<4I', data, h)
        if one == 1 and size and size % 64 == 0 and 0x30 <= table and table + size == base <= len(data):
            break
    else:
        raise ValueError('no ParameterParser V1.1 descriptor table')
    desc = {}
    for o in range(table, table + size, 64):
        (i,) = struct.unpack_from('<I', data, o)
        name = data[o + 4 : o + 52].split(b'\0')[0].decode()
        off, length = struct.unpack_from('<2I', data, o + 56)
        desc[i] = (name, base + off, length)
    return desc


def pp_nodes(desc, name):
    return [i for i in sorted(desc) if desc[i][0] == name]


def pp_modes(desc):
    # Sensor mode N: N-th streamConfiguration and the regSetting following it
    settings = pp_nodes(desc, 'regSetting')
    return [(c, min(s for s in settings if s > c)) for c in pp_nodes(desc, 'streamConfiguration')]


def pp_regs(data, desc, setting):
    # {register address: offset of its value}
    _, off, length = desc[setting]
    result = {}
    for k in range(length // 40):
        entry = struct.unpack_from('<10I', data, off + 4 + k * 40)
        if entry[3] not in desc or desc[entry[3]][0] != 'registerData':
            break
        result[entry[1]] = desc[entry[3]][1]
    return result


def pp_record(data, desc, config):
    # resolutionData record of the mode with this streamConfiguration
    (rid,) = pp_nodes(desc, 'resolutionData')
    _, off, length = desc[rid]
    pos = data.find(struct.pack('<I', config), off, off + length)
    while pos >= 0:
        if (pos - off) % 4 == 0 and 1 <= struct.unpack_from('<d', data, pos + 32)[0] <= 1000:
            return pos - 8
        pos = data.find(struct.pack('<I', config), pos + 1, off + length)
    raise ValueError('no resolutionData record for %d' % config)


def pp_capability(desc, config):
    # the capability node between this streamConfiguration and the next one
    nxt = min([c for c in pp_nodes(desc, 'streamConfiguration') if c > config], default=1 << 32)
    (cap,) = [i for i in pp_nodes(desc, 'capability') if config < i < nxt]
    return desc[cap][1]


PP_RECORD = {
    'streams': (4, '<I'), 'line_length': (12, '<I'), 'frame_length': (16, '<I'),
    'min_hblank': (20, '<I'), 'min_vblank': (24, '<I'), 'pixel_clock': (28, '<I'),
    'hbin': (32, '<I'), 'vbin': (36, '<I'), 'fps': (40, '<d'),
}
PP_STREAM = {'x': 8, 'y': 12, 'width': 16, 'height': 20}


def pp_apply(data, ops):
    desc = pp_parse(data)
    modes = pp_modes(desc)

    def regs(mode):
        return pp_regs(data, desc, modes[mode][1])

    def record(mode):
        return pp_record(data, desc, modes[mode][0])

    def copy(dst, src, size):
        data[dst : dst + size] = data[src : src + size]

    def copy_pattern(src, dst):
        # PDBlockPattern {.., .., coordinates id, ..}: values only, keep the ids
        s_off, d_off = desc[src][1], desc[dst][1]
        for k in (0, 1, 3, 4, 5, 6):
            copy(d_off + 4 * k, s_off + 4 * k, 4)
        s_c, d_c = (struct.unpack_from('<I', data, o + 8)[0] for o in (s_off, d_off))
        copy(desc[d_c][1], desc[s_c][1], desc[d_c][2])

    for op, dst, *args in ops:
        if op == 'expect':
            (values,) = args
            for field, value in values.items():
                if field in PP_RECORD:
                    pos, fmt = PP_RECORD[field]
                    assert struct.unpack_from(fmt, data, record(dst) + pos)[0] == value, (dst, field)
                else:
                    off = desc[modes[dst][0]][1] + PP_STREAM[field]
                    assert struct.unpack_from('<I', data, off)[0] == value, (dst, field)
        elif op == 'copy_mode':
            # registers, timing and stream configuration of another mode
            (src,) = args
            d_regs, s_regs = regs(dst), regs(src)
            assert set(d_regs) == set(s_regs)
            for addr, off in s_regs.items():
                copy(d_regs[addr], off, 4)
            copy(record(dst) + 12, record(src) + 12, 36)
            (_, d_off, d_len), (_, s_off, s_len) = desc[modes[dst][0]], desc[modes[src][0]]
            assert d_len == s_len
            copy(d_off, s_off, d_len)
        elif op == 'regs_from':
            # register values of another mode, all registers or only these
            src, addrs = args
            d_regs, s_regs = regs(dst), regs(src)
            for addr in d_regs if addrs is None else addrs:
                if addr in d_regs and addr in s_regs:
                    copy(d_regs[addr], s_regs[addr], 4)
                else:
                    assert addrs is not None, addr
        elif op in ('regs', 'regs16'):
            (values,) = args
            d_regs = regs(dst)
            for addr, value in values.items():
                if op == 'regs':
                    struct.pack_into('<I', data, d_regs[addr], value)
                else:
                    struct.pack_into('<I', data, d_regs[addr], value >> 8)
                    struct.pack_into('<I', data, d_regs[addr + 1], value & 0xFF)
        elif op == 'stream':
            # entry of the stream configuration: 0 image, 1 PDAF
            index, values = args
            off = desc[modes[dst][0]][1] + 32 * index
            for field, value in values.items():
                struct.pack_into('<I', data, off + PP_STREAM[field], value)
        elif op == 'stream_copy':
            index, src = args
            copy(desc[modes[dst][0]][1] + 32 * index, desc[modes[src][0]][1] + 32 * index, 32)
        elif op == 'record':
            (values,) = args
            for field, value in values.items():
                pos, fmt = PP_RECORD[field]
                struct.pack_into(fmt, data, record(dst) + pos, value)
        elif op == 'capability':
            # 0 normal, 1 high speed (kept out of normal sensor mode selection)
            (value,) = args
            struct.pack_into('<I', data, pp_capability(desc, modes[dst][0]), value)
        elif op == 'pd_copy':
            # PDAF pattern of another mode, in place: the per mode entries refer to
            # pattern nodes by id, and the parser rejects moved references
            src, width_blocks = args
            for name, size in (('PDSensorNativePatternInfo', 40), ('PDBufferBlockPatternInfo', 16)):
                (table,) = pp_nodes(desc, name)
                s_ent, d_ent = desc[table][1] + src * size, desc[table][1] + dst * size
                pattern = struct.unpack_from('<I', data, d_ent + 12)[0]
                copy_pattern(struct.unpack_from('<I', data, s_ent + 12)[0], pattern)
                copy(d_ent, s_ent, size)
                struct.pack_into('<I', data, d_ent + 12, pattern)
            (table,) = pp_nodes(desc, 'PDSensorNativePatternInfo')
            struct.pack_into('<I', data, desc[table][1] + dst * 40, width_blocks)
        else:
            raise ValueError(op)
