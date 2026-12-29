"""
nrpy - clean-room writer/reader for the Ninja Ripper 2 (.nr) v3 file format.

MIT License. POC, part of the FOSS Linux ripper effort (2026-12-28).

Format derived 100% from blackninja's own Python importers shipped inside
the official NinjaRipper221 installer (noesis/import_nr/nrfile.py and
nrripdesc.py), which are the de-facto specification of the container.

File layout (all little-endian):

  header:   u32 magic = 0x5049524E ("NRIP")
            u32 version = 3
            u32 reserved0 = 0
            u32 reserved1 = 0
  chunks:   repeated until EOF:
              u32 rawSize        ; total chunk size INCLUDING this 12-byte header
              u32 tag            ; fourcc, low byte first ('VERT' -> 'V','E','R','T')
              u32 idx            ; per-tag occurrence index, must equal order of appearance
              <chunk header + data, rawSize-12 bytes>

Chunk payloads:
  GEOM:  u32 flags            ; bits0-1 topology (1=TriList,2=PointList,3=LineList),
                               ; bits2-4 shader stage (1=PreVs,2=Vs,3=DsGs)
         u32 entriesCount
         u32 drawCallId, instanceCount, ripId, group0Id, group1Id, frameId
         entriesCount x (u32 tag, u32 idx)  ; refs to global VERT/INDX/VATR/TXTR/SHD1/PROP chunks
  VERT:  u32 vertexCount, u32 vertexSize, vertexCount*vertexSize raw interleaved bytes
  INDX:  u32 indexCount, u32 topology, indexCount x u32
  VATR:  u32 attribCount, then per attrib:
             zstring semantic, u32 semanticIdx(=0), u32 vaType, u32 offs, u32 compCount
  TXTR:  u32 texCount, then per tex: u32 reserved0, u32 reserved1, zstring fileName
         (pixel data lives in external image files, NOT in the .nr)
  SHD1:  u32 shaderCount, then per shader: zstring hashVal
  PROP:  u32 innerTag, u32 propsCnt, then TLV entries:
             zstring name, u16 type (1=Dword,2=String), u16 length, length bytes

All strings are UTF-8, NUL-terminated (the NUL is NOT counted in any size).
"""

import struct

MAGIC = 0x5049524E
VERSION = 3

# --- enums mirroring the official importer ---------------------------------

class VaType:
    Float = 0
    Uint32 = 1
    Uint16 = 2
    Uint8 = 3
    Sint32 = 4
    Sint16 = 5
    Sint8 = 6
    Float64 = 7
    Uint64 = 8
    Sint64 = 9

class Topology:
    TriangleList = 1
    PointList = 2
    LineList = 3

class ShaderStage:
    PreVs = 1
    Vs = 2
    DsGs = 3

class TlvType:
    Dword = 1
    String = 2

class Gapi:  # from nrripdesc.GraphicsAPIEnum
    Unknown = 0
    D3D = 1
    OpenGL = 2
    Vulkan = 3

_VA_FMT = {  # VaType -> (struct code, component size)
    VaType.Float:  ('f', 4), VaType.Uint32: ('I', 4), VaType.Uint16: ('H', 2),
    VaType.Uint8:  ('B', 1), VaType.Sint32: ('i', 4), VaType.Sint16: ('h', 2),
    VaType.Sint8:  ('b', 1), VaType.Float64: ('d', 8), VaType.Uint64: ('Q', 8),
    VaType.Sint64: ('q', 8),
}

def tag4(s: str) -> int:
    """'VERT' -> little-endian-packed u32 matching the official createTag()."""
    assert len(s) == 4
    return (ord(s[3]) << 24) | (ord(s[2]) << 16) | (ord(s[1]) << 8) | ord(s[0])

def _cstr(s: str) -> bytes:
    return s.encode('utf-8') + b'\0'

def _chunk(tag: int, idx: int, payload: bytes) -> bytes:
    return struct.pack('<III', 12 + len(payload), tag, idx) + payload

# --- writer -----------------------------------------------------------------

class Attribute:
    """One vertex attribute stream description."""
    __slots__ = ('semantic', 'va_type', 'comp_count')
    def __init__(self, semantic: str, va_type: int = VaType.Float, comp_count: int = 3):
        self.semantic = semantic
        self.va_type = va_type
        self.comp_count = comp_count
    @property
    def comp_size(self) -> int:
        return _VA_FMT[self.va_type][1]
    @property
    def size(self) -> int:
        return self.comp_size * self.comp_count

class Mesh:
    """One ripped mesh: interleaved vertex rows + u32 indices."""
    def __init__(self, name: str, attribs, topology: int = Topology.TriangleList,
                 shader_stage: int = ShaderStage.Vs):
        self.name = name
        self.attribs = list(attribs)      # list[Attribute]
        self.topology = topology
        self.shader_stage = shader_stage
        self.rows = []                    # list of tuples, one value per attrib
        self.indices = []                 # flat list of ints
        self.textures = []                # external image file names
        self.shaders = []                 # shader hash strings
        self.props = []                   # list of (inner_tag_int, [(name, type, value)])
        # computed
        self.stride = sum(a.size for a in self.attribs)
        self.offsets = []
        off = 0
        for a in self.attribs:
            self.offsets.append(off)
            off += a.size

    def add_vertex(self, *values):
        assert len(values) == len(self.attribs)
        self.rows.append(tuple(values))

    def add_triangle(self, i0, i1, i2):
        self.indices += [i0, i1, i2]

    def pack_vertices(self) -> bytes:
        out = bytearray()
        for row in self.rows:
            for a, off, val in zip(self.attribs, self.offsets, row):
                code, csz = _VA_FMT[a.va_type]
                for c in range(a.comp_count):
                    out += struct.pack('<' + code, val[c])
        return bytes(out)

class NrFileWriter:
    """Serializes Mesh objects into a .nr v3 file."""
    def __init__(self):
        self.meshes = []

    def add_mesh(self, mesh: Mesh):
        self.meshes.append(mesh)
        return mesh

    def write(self, path: str, rip_desc: dict | None = None):
        """rip_desc: optional dict with rippingType/gapi/gapi_majorVer/
        gapi_minorVer/executable/width/height written as a PROP chunk
        (the chunk nrripdesc.py reads)."""
        return self._write_final(path, rip_desc)

    # -- internals ----------------------------------------------------------
    def _prop_chunk(self, idx, inner_tag, props: dict) -> bytes:
        payload = struct.pack('<II', inner_tag, len(props))
        for name, val in props.items():
            if isinstance(val, str):
                payload += _cstr(name) + struct.pack('<HH', TlvType.String, len(val.encode('utf-8')))
                payload += val.encode('utf-8')
            else:
                payload += _cstr(name) + struct.pack('<HH', TlvType.Dword, 4)
                payload += struct.pack('<I', int(val) & 0xFFFFFFFF)
        return _chunk(tag4('PROP'), idx, payload)

    def _write_final(self, path, rip_desc):
        out = bytearray()
        out += struct.pack('<IIII', MAGIC, VERSION, 0, 0)
        # rip description PROP (idx 0) first
        desc = rip_desc or {'rippingType': 1, 'gapi': Gapi.Vulkan,
                            'gapi_majorVer': 1, 'gapi_minorVer': 3,
                            'executable': 'nrpy_poc', 'width': 0, 'height': 0}
        out += self._prop_chunk(0, tag4('PROP'), desc)
        prop_idx = 1
        for gi, m in enumerate(self.meshes):
            # desc PROP (idx 0) referenced first: nrripdesc-style lookups match
            # on the inner tag, so the description chunk must win first-match
            refs = [(tag4('PROP'), 0),
                    (tag4('VERT'), gi), (tag4('INDX'), gi), (tag4('VATR'), gi)]
            vdata = m.pack_vertices()
            out += _chunk(tag4('VERT'), gi, struct.pack('<II', len(m.rows), m.stride) + vdata)
            out += _chunk(tag4('INDX'), gi,
                          struct.pack('<II', len(m.indices), m.topology)
                          + struct.pack('<%dI' % len(m.indices), *m.indices))
            vat = struct.pack('<I', len(m.attribs))
            for a, off in zip(m.attribs, m.offsets):
                vat += _cstr(a.semantic) + struct.pack('<IIII', 0, a.va_type, off, a.comp_count)
            out += _chunk(tag4('VATR'), gi, vat)
            if m.textures:
                tx = struct.pack('<I', len(m.textures))
                for fn in m.textures:
                    tx += struct.pack('<II', 0, 0) + _cstr(fn)
                out += _chunk(tag4('TXTR'), gi, tx)
                refs.append((tag4('TXTR'), gi))
            if m.shaders:
                sh = struct.pack('<I', len(m.shaders))
                for h in m.shaders:
                    sh += _cstr(h)
                out += _chunk(tag4('SHD1'), gi, sh)
                refs.append((tag4('SHD1'), gi))
            for inner_props in m.props:
                inner_tag, props = inner_props
                out += self._prop_chunk(prop_idx, inner_tag, dict(props))
                refs.append((tag4('PROP'), prop_idx))
                prop_idx += 1
            flags = (m.topology & 3) | ((m.shader_stage & 7) << 2)
            geom = struct.pack('<IIIIIIII', flags, len(refs),
                               gi, 1, gi, 0, 0, gi)
            for t, i in refs:
                geom += struct.pack('<II', t, i)
            out += _chunk(tag4('GEOM'), gi, geom)
        with open(path, 'wb') as f:
            f.write(out)
        return path

# --- minimal reader (independent of the official parser) --------------------

class AttribInfo:
    __slots__ = ('semantic', 'semantic_idx', 'va_type', 'offs', 'comp_count')

class MeshRead:
    pass

class _R:
    def __init__(self, data: bytes):
        self.d = data
        self.p = 0
    def u32(self):
        v = struct.unpack_from('<I', self.d, self.p)[0]; self.p += 4; return v
    def u16(self):
        v = struct.unpack_from('<H', self.d, self.p)[0]; self.p += 2; return v
    def cstr(self):
        e = self.d.index(b'\0', self.p)
        s = self.d[self.p:e].decode('utf-8'); self.p = e + 1; return s
    def take(self, n):
        v = self.d[self.p:self.p + n]; self.p += n; return v

class NrFileReader:
    """Parse a .nr v3 file written by anyone following the spec above."""
    def __init__(self):
        self.chunks = {}   # tag -> list of (idx, payload_reader_bytes)
        self.version = VERSION

    def parse(self, path: str):
        with open(path, 'rb') as f:
            d = f.read()
        r = _R(d)
        magic, self.version, _, _ = r.u32(), r.u32(), r.u32(), r.u32()
        if magic != MAGIC:
            raise ValueError('bad magic')
        while r.p < len(d):
            raw_size, tag, idx = r.u32(), r.u32(), r.u32()
            body = r.take(raw_size - 12)
            self.chunks.setdefault(tag, []).append((idx, body))
        return self

    def get(self, tag: int, idx: int):
        arr = self.chunks.get(tag)
        if arr and idx < len(arr):
            return arr[idx][1]
        return None

    def mesh_count(self):
        return len(self.chunks.get(tag4('GEOM'), []))

    def mesh(self, gi: int):
        body = self.get(tag4('GEOM'), gi)
        if body is None:
            return None
        r = _R(body)
        flags = r.u32(); cnt = r.u32()
        ids = [r.u32() for _ in range(6)]  # drawCallId..frameId
        refs = [(r.u32(), r.u32()) for _ in range(cnt)]
        m = MeshRead()
        m.textures = []
        m.props = []
        m.topology = flags & 3
        m.shader_stage = (flags >> 2) & 7
        m.draw_call_id, m.instance_count, m.rip_id = ids[0], ids[1], ids[2]
        m.group0_id, m.group1_id, m.frame_id = ids[3], ids[4], ids[5]
        m.refs = refs
        for t, i in refs:
            if t == tag4('VERT'):
                vr = _R(self.get(t, i))
                m.vertex_count, m.vertex_size = vr.u32(), vr.u32()
                m.vertex_data = vr.take(m.vertex_count * m.vertex_size)
            elif t == tag4('INDX'):
                ir = _R(self.get(t, i))
                m.index_count, m.index_topology = ir.u32(), ir.u32()
                m.indices = list(struct.unpack_from('<%dI' % m.index_count, ir.d, ir.p))
            elif t == tag4('VATR'):
                ar = _R(self.get(t, i))
                m.attribs = []
                for _ in range(ar.u32()):
                    ai = AttribInfo()
                    ai.semantic = ar.cstr(); ai.semantic_idx = ar.u32()
                    ai.va_type = ar.u32(); ai.offs = ar.u32(); ai.comp_count = ar.u32()
                    m.attribs.append(ai)
            elif t == tag4('TXTR'):
                tr = _R(self.get(t, i))
                m.textures = []
                for _ in range(tr.u32()):
                    tr.u32(); tr.u32(); m.textures.append(tr.cstr())
            elif t == tag4('PROP'):
                pr = _R(self.get(t, i))
                inner = pr.u32(); n = pr.u32()
                props = {}
                for _ in range(n):
                    name = pr.cstr(); ty = pr.u16(); ln = pr.u16()
                    data = pr.take(ln)
                    props[name] = struct.unpack('<I', data)[0] if ty == 1 and ln == 4 \
                        else (data.decode('utf-8') if ty == 2 else data)
                m.props = getattr(m, 'props', []) + [(inner, props)]
        return m

    def rip_desc(self):
        """Read the global description PROP (innerTag 'PROP', idx 0)."""
        body = self.get(tag4('PROP'), 0)
        if body is None:
            return {}
        pr = _R(body)
        pr.u32(); n = pr.u32()
        out = {}
        for _ in range(n):
            name = pr.cstr(); ty = pr.u16(); ln = pr.u16()
            data = pr.take(ln)
            out[name] = struct.unpack('<I', data)[0] if ty == 1 and ln == 4 else data.decode('utf-8')
        return out
