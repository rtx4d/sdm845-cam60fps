"""Read access to CamX ParameterParser V1.1 sensor module binaries.

Layout:
  "QTI Chromatix Header" | header | descriptor table | data
  descriptor: 64 bytes {u32 id, char name[48], u32 ?, u32 offset, u32 size},
  offset relative to the data base; nodes refer to their children by id.

Sensor mode N is the N-th streamConfiguration node, its register list is the
first regSetting node after it, its timing is the resolutionData record that
refers to the streamConfiguration id, and its capability (0 normal, 1 high
speed) is the capability node that follows the streamConfiguration.
"""
import struct

from . import runtime


class Mode:
    def __init__(self, module, index, config, setting):
        self.module = module
        self.index = index
        self.config = config
        self.setting = setting

    def regs(self):
        """{register address: value}"""
        data = self.module.data
        offsets = runtime.pp_regs(data, self.module.desc, self.setting)
        return {a: struct.unpack_from('<I', data, o)[0] for a, o in offsets.items()}

    def streams(self):
        _, off, size = self.module.desc[self.config]
        fields = ('vc', 'dt', 'x', 'y', 'width', 'height', 'bpp', 'type')
        return [dict(zip(fields, struct.unpack_from('<8I', self.module.data, off + 32 * k)))
                for k in range(size // 32)]

    def get(self, field):
        rec = runtime.pp_record(self.module.data, self.module.desc, self.config)
        pos, fmt = runtime.PP_RECORD[field]
        return struct.unpack_from(fmt, self.module.data, rec + pos)[0]

    @property
    def capability(self):
        try:
            off = runtime.pp_capability(self.module.desc, self.config)
        except ValueError:
            return None
        return struct.unpack_from('<I', self.module.data, off)[0]


class Module:
    def __init__(self, data):
        self.data = bytearray(data)
        self.desc = runtime.pp_parse(self.data)
        self.modes = [Mode(self, k, c, s) for k, (c, s) in enumerate(runtime.pp_modes(self.desc))]

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls(f.read())

    def nodes(self, name):
        return runtime.pp_nodes(self.desc, name)

    def value(self, node_id, fmt='<I', index=0):
        _, off, _ = self.desc[node_id]
        return struct.unpack_from(fmt, self.data, off + index * struct.calcsize(fmt))[0]

    def names(self):
        return sorted({v[0] for v in self.desc.values()})

    def strings(self, name):
        return [self.data[off : off + size].split(b'\0')[0].decode(errors='replace')
                for i in self.nodes(name) for _, off, size in [self.desc[i]]]

    def pd_entries(self):
        """{table name: [entry tuple per mode]}"""
        result = {}
        for name, size, fmt in (('PDSensorNativePatternInfo', 40, '<4I'),
                                ('PDBufferBlockPatternInfo', 16, '<4I')):
            ids = self.nodes(name)
            if ids:
                _, off, length = self.desc[ids[0]]
                result[name] = [struct.unpack_from(fmt, self.data, off + k * size) for k in range(length // size)]
        return result

    def apply(self, ops):
        runtime.pp_apply(self.data, ops)
        self.desc = runtime.pp_parse(self.data)
