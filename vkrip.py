#!/usr/bin/env python3
"""
vkrip.py - POC D: the mesh ripper. Turns a vkcap capture directory
(capture.jsonl + vkcap_buf_<handle>.bin dumps) into:
  * a Ninja Ripper .nr v3 file (via nrpy, so the official Blender/Noesis/
    Maya importers open it), and
  * a Wavefront OBJ (via nr_to_obj).

Usage:
  python3 vkrip.py CAPTURE_DIR [-o out.nr] [--obj out.obj] [--verify]
                         [--layout layout.json]

Default vertex layout assumption (no --layout): one POSITION attribute,
float3, stride 12, offset 0. Real games need the pipeline's vertex-input
state; supply it as JSON:
  {"0x3f3348e0": {"stride": 32,
                  "attribs": [{"semantic": "POSITION", "vaType": "float",
                               "comp": 3, "offset": 0}, ...]}, ...}
(pipeline-capture integration in vkcap is the documented next step.)

Notes:
  - one output mesh per recorded draw call (POC grouping)
  - indexed draws read u32 (type 1) or u16 (type 2) indices from the IB dump
    starting at firstIndex, honoring vertexOffset
  - indices >= vertex count are dropped (degenerate triangles skipped)
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'nrpy'))
import nrpy
from nrpy import Attribute, Mesh, NrFileWriter, VaType, Topology
import nr_to_obj

FMT_CODE = {'float': 'f', 'uint32': 'I', 'sint32': 'i',
            'uint16': 'H', 'sint16': 'h', 'uint8': 'B', 'sint8': 'b',
            'float64': 'd'}
VA_TYPE = {'float': VaType.Float, 'uint32': VaType.Uint32, 'uint16': VaType.Uint16,
           'uint8': VaType.Uint8, 'sint32': VaType.Sint32, 'sint16': VaType.Sint16,
           'sint8': VaType.Sint8, 'float64': VaType.Float64}
COMP_SIZE = {'f': 4, 'I': 4, 'i': 4, 'H': 2, 'h': 2, 'B': 1, 'b': 1, 'd': 8}


def parse_capture(jsonl_path):
    """Yield mesh specs: draw events paired with their *_counts event."""
    pending = None
    skipped = 0
    with open(jsonl_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                skipped += 1
                continue
            name = ev.get('ev', '')
            if name in ('draw', 'drawIndexed'):
                pending = ev
            elif name in ('draw_counts', 'drawIndexed_counts') and pending is not None:
                yield {'kind': 'indexed' if name == 'drawIndexed_counts' else 'plain',
                       'bind': pending, 'counts': ev}
                pending = None
    if skipped:
        print('  (parse_capture: skipped %d malformed jsonl lines)' % skipped)


def handle_to_file(dump_dir, handle_str):
    h = int(handle_str, 16)
    return os.path.join(dump_dir, 'vkcap_buf_%x.bin' % h)


def default_stride(layout):
    return sum(COMP_SIZE[FMT_CODE[a.get('type', 'float')]] * a.get('comp', 3)
               for a in layout['attribs'])

def read_rows(blob, layout, count, base_vertex=0):
    """Extract `count` vertex rows from the interleaved blob. Each row is a
    tuple with one component-tuple PER LAYOUT ATTRIBUTE (layout order),
    matching what nrpy Mesh.add_vertex(*row) expects."""
    stride = layout.get('stride') or default_stride(layout)
    rows = []
    for i in range(count):
        row = []
        ok = True
        for a in layout['attribs']:
            code = FMT_CODE[a.get('type', 'float')]
            csz = COMP_SIZE[code]
            comp = a.get('comp', 3)
            off = a.get('offset', 0)
            b = base_vertex * stride + i * stride + off
            if b + csz * comp > len(blob):
                ok = False
                break
            row.append(tuple(struct.unpack_from('<' + code * comp, blob, b)))
        if not ok:
            break
        rows.append(tuple(row))
    return rows


def build_meshes(cap_dir, layout_map):
    jsonl = os.path.join(cap_dir, 'capture.jsonl')
    if not os.path.exists(jsonl):
        cand = [x for x in os.listdir(cap_dir) if x.endswith('.jsonl')]
        if not cand:
            raise SystemExit('no capture.jsonl in %s' % cap_dir)
        jsonl = os.path.join(cap_dir, cand[0])
    meshes = []
    for di, spec in enumerate(parse_capture(jsonl)):
        bind, counts = spec['bind'], spec['counts']
        vbs = bind.get('vb') or []
        if not vbs:
            print('  draw %d: no vertex buffer bound, skipped' % di)
            continue
        vb0 = vbs[0]
        vb_file = handle_to_file(cap_dir, vb0['buf'])
        if not os.path.exists(vb_file):
            print('  draw %d: dump %s missing, skipped' % (di, vb_file))
            continue
        vb_blob = open(vb_file, 'rb').read()
        layout = layout_map.get(vb0['buf']) \
            or layout_map.get(hex(int(vb0['buf'], 16))) \
            or {'stride': 12, 'attribs': [{'semantic': 'POSITION', 'type': 'float',
                                           'comp': 3, 'offset': 0}]}
        m = Mesh('draw_%d' % di,
                 [Attribute(a['semantic'],
                            VA_TYPE[a.get('type', 'float')],
                            a.get('comp', 3)) for a in layout['attribs']])
        # recompute strides/offsets from the actual layout for nrpy writing:
        # (nrpy packs rows attribute-by-attribute; we feed it decoded rows)
        if spec['kind'] == 'indexed':
            ib = bind.get('ib')
            if not ib:
                print('  draw %d: indexed but no IB, skipped' % di)
                continue
            ib_blob = open(handle_to_file(cap_dir, ib['buf']), 'rb').read()
            icount = counts['indexCount']
            fidx = counts.get('firstIndex', 0)
            voff = counts.get('vertexOffset', 0)
            code = '<I' if ib.get('type', 1) == 1 else '<H'
            esz = 4 if ib.get('type', 1) == 1 else 2
            n_idx = min(icount, max(0, (len(ib_blob) - fidx * esz) // esz))
            fmt = code[0] + code[1] * n_idx   # '<I' -> '<III' (NOT '<I'*n!)
            raw = list(struct.unpack_from(fmt, ib_blob, fidx * esz)) if n_idx else []
            stride = layout.get('stride') or default_stride(layout)
            vcount = len(vb_blob) // stride
            valid = [r + voff for r in raw if 0 <= r + voff < vcount]
            rows = read_rows(vb_blob, layout, vcount)
            for r in rows:
                m.add_vertex(*r)
            for k in range(0, len(valid) - len(valid) % 3, 3):
                m.add_triangle(valid[k], valid[k + 1], valid[k + 2])
        else:
            vcount = counts.get('vertexCount', 0)
            fvert = counts.get('firstVertex', 0)
            stride = layout.get('stride') or default_stride(layout)
            avail = max(0, len(vb_blob) // stride - fvert)
            vcount = min(vcount, avail)
            rows = read_rows(vb_blob, layout, vcount, base_vertex=fvert)
            for r in rows:
                m.add_vertex(*r)
            for k in range(0, vcount - vcount % 3, 3):
                m.add_triangle(k, k + 1, k + 2)
        if not m.rows or not m.indices:
            print('  draw %d: empty after clamping, skipped' % di)
            continue
        m.props = [(nrpy.tag4('PROP'), {
            'source': 'vkrip', 'drawCallId': di,
            'instanceCount': counts.get('instanceCount', 1),
            'firstInstance': counts.get('firstInstance', 0),
        })]
        m.mv = bind.get('mv')
        meshes.append((m, counts, tuple(bind.get('tex') or ())))
        print('  mesh draw_%d: %d verts, %d indices (%s) tex=%s' %
              (di, len(m.rows), len(m.indices), spec['kind'],
               ','.join(bind.get('tex') or ()) or '-'))
    return meshes


def dedup_meshes(meshes):
    """Content-hash dedup with instancing: games redraw the same mesh
    thousands of times (often transformed). Keep one representative per
    unique geometry plus the per-draw modelview matrices, so exporters can
    emit instances (gltf nodes with matrices / transformed obj copies).
    Returns (unique_meshes, index_map_per_draw, instances_per_unique)."""
    import hashlib
    seen = {}
    unique = []
    imap = []
    inst = []
    for m, counts, texids in meshes:
        h = hashlib.md5()
        h.update(m.pack_vertices())
        if m.indices:
            h.update(struct.pack('<%dI' % len(m.indices), *m.indices))
        h.update(repr([(a.semantic, a.va_type, a.comp_count)
                       for a in m.attribs]).encode())
        k = h.hexdigest()
        mv = getattr(m, 'mv', None)
        if k in seen:
            imap.append(seen[k])
            # collapse repeated identical transforms: a game redrawing the
            # same mesh with the same matrix each frame is ONE instance
            if mv not in inst[seen[k]]:
                inst[seen[k]].append(mv)
            continue
        seen[k] = len(unique)
        unique.append((m, counts, texids))
        imap.append(len(unique) - 1)
        inst.append([mv])
    return unique, imap, inst


def _xform(p, mv):
    """Apply a column-major 4x4 GL modelview matrix to a vertex triple."""
    x = p[0]
    y = p[1] if len(p) > 1 else 0.0
    z = p[2] if len(p) > 2 else 0.0
    if not mv or len(mv) < 16:
        return (x, y, z)
    return (mv[0] * x + mv[4] * y + mv[8] * z + mv[12],
            mv[1] * x + mv[5] * y + mv[9] * z + mv[13],
            mv[2] * x + mv[6] * y + mv[10] * z + mv[14])


def collect_textures(cap_dir):
    """tex id (hex str) -> {file, w, h} from 'texture' events."""
    jsonl = os.path.join(cap_dir, 'capture.jsonl')
    if not os.path.exists(jsonl):
        cand = [x for x in os.listdir(cap_dir) if x.endswith('.jsonl')]
        if not cand:
            return {}
        jsonl = os.path.join(cap_dir, cand[0])
    tex = {}
    with open(jsonl) as f:
        for line in f:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get('ev') == 'texture' and ev.get('file'):
                tex[ev.get('tex')] = {'file': ev['file'],
                                      'w': ev.get('w', 0), 'h': ev.get('h', 0)}
    return tex


def materialize_pngs(tex_info, out_dir):
    """raw .rgba uploads -> PNG files; returns {tex_id: png_path}."""
    from PIL import Image
    out = {}
    for tid, info in tex_info.items():
        src = info['file']
        if not src or not os.path.exists(src) or not info['w'] or not info['h']:
            continue
        dst = os.path.join(out_dir, 'tex_%s.png' % tid.replace('0x', ''))
        try:
            data = open(src, 'rb').read()
            need = info['w'] * info['h'] * 4
            img = Image.frombytes('RGBA', (info['w'], info['h']), data[:need])
            img.save(dst)
            out[tid] = dst
        except Exception as e:  # noqa: BLE001 - POC tolerance
            print('  texture %s materialize failed: %s' % (tid, e))
    return out


def _rows_of_sem(m, semantic):
    for i, a in enumerate(m.attribs):
        if a.semantic == semantic:
            return i, a
    return None, None


def export_obj(meshes, tex_pngs, inst, obj_path, mtl_path):
    """Materials-aware Wavefront OBJ writer (v/vt/vn/f + usemtl + .mtl)."""
    mat_index = {}
    mtl_lines = ['# RipTideEX POC material library']
    def mat_for(texids):
        key = texids[0] if texids else None
        if key not in mat_index:
            mat_index[key] = len(mat_index) + 1
            mid = mat_index[key]
            mtl_lines.append('newmtl mat_%d' % mid)
            mtl_lines.append('Ka 1 1 1')
            mtl_lines.append('Kd 1 1 1')
            mtl_lines.append('Ks 0.2 0.2 0.2')
            png = tex_pngs.get(key) if key else None
            if png:
                mtl_lines.append('map_Kd %s' % os.path.basename(png))
            mtl_lines.append('')
        return mat_index[key]
    lines = ['# RipTideEX POC export', 'mtllib %s' % os.path.basename(mtl_path)]
    vbase = 1
    for ui, (m, counts, texids) in enumerate(meshes):
        pi, pa = _rows_of_sem(m, 'POSITION')
        if pi is None:
            continue
        ni, na = _rows_of_sem(m, 'NORMAL')
        ti, ta = _rows_of_sem(m, 'TEXCOORD')
        mid = mat_for(texids)
        base_name = getattr(m, 'name', None) or ('mesh_%d' % ui)
        for ki, mv in enumerate(inst[ui] if inst and ui < len(inst) else [None]):
            lines.append('o %s_inst%d' % (base_name, ki))
            lines.append('usemtl mat_%d' % mid)
            for row in m.rows:
                p = _xform(row[pi], mv)
                lines.append('v %.6f %.6f %.6f' % p)
            for row in m.rows:
                if na is not None:
                    n = _xform(row[ni][:3], mv)
                    lines.append('vn %.6f %.6f %.6f' % n)
            for row in m.rows:
                if ta is not None:
                    t = row[ti]
                    lines.append('vt %.6f %.6f' % (t[0], t[1] if len(t) > 1 else 0.0))
            nv = len(m.rows)
            for k in range(0, len(m.indices) - len(m.indices) % 3, 3):
                f = []
                for idx in m.indices[k:k + 3]:
                    vi = vbase + idx
                    if na is not None:
                        f.append('%d/%d/%d' % (vi, vi, vi))
                    else:
                        f.append('%d/%d' % (vi, vi))
                lines.append('f ' + ' '.join(f))
            vbase += nv
    open(obj_path, 'w').write('\n'.join(lines) + '\n')
    open(mtl_path, 'w').write('\n'.join(mtl_lines) + '\n')
    print('wrote %s + %s (%d materials)'
          % (obj_path, mtl_path, len(mat_index)))


def _fbx_json_tree(meshes, tex_pngs):
    """FBX json node tree (4-tuples: name, data, types, children) in the
    schema Blender's io_scene_fbx/json2fbx.parse_json expects."""
    mats = []
    mat_for_mesh = []
    for m, counts, texids in meshes:
        key = texids[0] if texids else None
        for i, (mid, mk) in enumerate(mats):
            if mk == key:
                mat_for_mesh.append(mid)
                break
        else:
            mid = 2000 + len(mats)
            mats.append((mid, key))
            mat_for_mesh.append(mid)

    def node(name, data, types, children=None):
        return [name, list(data), types, children or []]

    top = []
    top.append(node('FBXHeaderExtension', [], [], [
        node('FBXHeaderVersion', [1003], ['I']),
        ['FBXVersion', [7400], 'I', []],
        node('Creator', ['RipTideEX'], ['S']),
    ]))
    top.append(node('GlobalSettings', [], [], [node('Version', [1000], ['I'])]))
    defs = [('Model', len(meshes)), ('Geometry', len(meshes)),
            ('Material', len(mats))]
    top.append(node('Definitions', [], [], [
        node('Version', [100], ['I']),
        node('Count', [sum(c for _, c in defs)], ['I']),
    ] + [node('ObjectType', [t], ['S'], [node('Count', [c], ['I'])])
         for t, c in defs]))
    objs = []
    for mid, key in mats:
        nm = ('Material::tex_%s' % key) if key else ('Material::default_%d' % mid)
        objs.append(node('Material', [mid, nm, 'Material'], ['L', 'S', 'S'], [
            node('Version', [100], ['I']),
            node('Properties70', [], [], []),
        ]))
    gi = 1000
    for mi, (m, counts, texids) in enumerate(meshes):
        pi, pa = _rows_of_sem(m, 'POSITION')
        if pi is None:
            continue
        ni, na = _rows_of_sem(m, 'NORMAL')
        ti, ta = _rows_of_sem(m, 'TEXCOORD')
        name = getattr(m, 'name', None) or ('mesh_%d' % mi)
        verts, norms, uvs = [], [], []
        for row in m.rows:
            p = row[pi]
            verts += [p[0], p[1], p[2] if len(p) > 2 else 0.0]
            if na is not None:
                n = row[ni]
                norms += [n[0], n[1], n[2] if len(n) > 2 else 0.0]
            if ta is not None:
                t = row[ti]
                uvs += [t[0], t[1] if len(t) > 1 else 0.0]
        pvi = []
        for k in range(0, len(m.indices) - len(m.indices) % 3, 3):
            a, b, c = m.indices[k:k + 3]
            pvi += [a, b, -(c + 1)]
        mid = mat_for_mesh[mi]
        g_children = [
            node('Vertices', [verts], ['f']),
            node('PolygonVertexIndex', [pvi], ['i']),
            node('Layer', [0], ['I'], [
                node('LayerElement', [], [], [
                    node('Type', ['LayerElementNormal'], ['S']),
                    node('TypedIndex', [0], ['I']),
                    node('Version', [100], ['I'])]),
                node('LayerElement', [], [], [
                    node('Type', ['LayerElementMaterial'], ['S']),
                    node('TypedIndex', [0], ['I']),
                    node('Version', [100], ['I']),
                    node('MappingInformationType', ['ByPolygon'], ['S']),
                    node('ReferenceInformationType', ['IndexToDirect'], ['S']),
                    node('Materials', [[0]], ['i'])]),
                node('LayerElement', [], [], [
                    node('Type', ['LayerElementUV'], ['S']),
                    node('TypedIndex', [0], ['I']),
                    node('Version', [100], ['I'])]),
            ]),
        ]
        if norms:
            g_children.append(node('LayerElementNormal', [0], ['I'], [
                node('Version', [100], ['I']), node('Name', [''], ['S']),
                node('MappingInformationType', ['ByVertex'], ['S']),
                node('ReferenceInformationType', ['Direct'], ['S']),
                node('Normals', [norms], ['f'])]))
        if uvs:
            g_children.append(node('LayerElementUV', [0], ['I'], [
                node('Version', [100], ['I']), node('Name', [''], ['S']),
                node('MappingInformationType', ['ByPolygon'], ['S']),
                node('ReferenceInformationType', ['IndexToDirect'], ['S']),
                node('UV', [uvs], ['f']),
                node('UVIndex', [list(range(len(uvs) // 2))], ['i'])]))
        g_children.append(node('LayerElementMaterial', [0], ['I'], [
            node('Version', [100], ['I']), node('Name', [''], ['S']),
            node('MappingInformationType', ['ByPolygon'], ['S']),
            node('ReferenceInformationType', ['IndexToDirect'], ['S']),
            node('Materials', [[mid]], ['i'])]))
        objs.append(node('Geometry', [gi, 'Geometry::%s' % name, 'Mesh'],
                         ['L', 'S', 'S'], g_children))
        objs.append(node('Model', [gi + 500000, 'Model::%s' % name, 'Mesh'],
                         ['L', 'S', 'S'], [
                             node('Version', [100], ['I']),
                             node('Properties70', [], [], [])]))
        gi += 1
    top.append(node('Objects', [], [], objs))
    conns = []
    gi = 1000
    for mi, (m, counts, texids) in enumerate(meshes):
        pi, pa = _rows_of_sem(m, 'POSITION')
        if pi is None:
            continue
        conns.append(node('Connect', ['OO', gi, gi + 500000], ['S', 'L', 'L']))
        conns.append(node('Connect', ['OO', gi + 500000, 0], ['S', 'L', 'L']))
        gi += 1
    top.append(node('Connections', [], [], conns))
    return top


def _encode_fbx_binary(tree, path):
    """Encode an FBX json tree with Blender's OWN binary encoder, so the
    output is compatible by construction (Blender 5.2 rejects ASCII FBX).
    Falls back by raising; caller decides."""
    import sys
    addon = '/usr/share/blender/5.2/scripts/addons_core/io_scene_fbx'
    if not os.path.isdir(addon):
        raise RuntimeError('blender io_scene_fbx addon not found')
    if addon not in sys.path:
        sys.path.insert(0, addon)
    import encode_bin
    import json2fbx
    with encode_bin.FBXElem.enable_multithreading_cm():
        root, ver = json2fbx.parse_json(tree)
    encode_bin.write(path, root, ver)
    return ver


def _blender_bin():
    import shutil
    for c in ('blender', '/usr/bin/blender', '/usr/local/bin/blender'):
        p = shutil.which(c) if c == 'blender' else (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def _encode_fbx_via_blender(gltf_path, fbx_path):
    """Compatible-by-construction FBX: headless Blender imports our glTF
    (materials + textures included) and exports a real binary FBX with its
    own exporter. Blender 5.2 rejects ASCII FBX on import, so this is the
    only route that is guaranteed importer-compatible."""
    import subprocess
    bl = _blender_bin()
    if not bl or not gltf_path or not os.path.exists(gltf_path):
        raise RuntimeError('blender/gltf unavailable')
    expr = (
        "import bpy;"
        "bpy.ops.wm.read_factory_settings(use_empty=True);"
        "bpy.ops.import_scene.gltf(filepath=%r);"
        "bpy.ops.export_scene.fbx(filepath=%r, bake_anim=False, "
        "add_leaf_bones=False)"
        % (gltf_path, fbx_path))
    r = subprocess.run([bl, '-b', '--python-expr', expr],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not os.path.exists(fbx_path):
        raise RuntimeError('blender fbx export failed: %s'
                           % (r.stderr or '')[-300:])
    return True


def export_fbx(meshes, tex_pngs, path, gltf_path=None):
    """FBX writer, most-compatible first: (1) headless Blender as encoder
    via our glTF, (2) hand-rolled binary FBX via Blender's encode_bin,
    (3) ASCII fallback. Texture FILE binding is not emitted in the
    hand-rolled forms (documented); the Blender route carries materials
    and textures from the glTF."""
    if gltf_path:
        try:
            _encode_fbx_via_blender(gltf_path, path)
            print('wrote %s (FBX via Blender encoder, %d meshes)'
                  % (path, len(meshes)))
            return path
        except Exception as e:  # noqa: BLE001
            print('  blender FBX encode failed (%s); writing ASCII' % e)
    # NOTE: the hand-rolled binary encoder (_fbx_json_tree +
    # _encode_fbx_binary) stays in this file as EXPERIMENTAL, unrouted:
    # its output writes but Blender's importer rejects the skeleton
    # ('No GlobalSettings'); route 1 covers binary FBX whenever headless
    # Blender exists, ASCII is the universal last resort.
    return _export_fbx_ascii(meshes, tex_pngs, path)


def mats_count(meshes):
    keys = set()
    for m, counts, texids in meshes:
        keys.add(texids[0] if texids else None)
    return keys


def _export_fbx_ascii(meshes, tex_pngs, path):
    """Minimal FBX 7.1 ASCII writer: geometry + normals + UV + material
    slots per mesh. Texture FILE binding in FBX is left out (documented
    limitation); PNGs ship alongside."""
    mats = []
    mat_for_mesh = []
    for m, counts, texids in meshes:
        key = texids[0] if texids else None
        for i, (mid, mk) in enumerate(mats):
            if mk == key:
                mat_for_mesh.append(mid)
                break
        else:
            mid = 2000 + len(mats)
            mats.append((mid, key))
            mat_for_mesh.append(mid)
    out = []
    w = out.append
    w('; FBX 7.1 ASCII - RipTideEX POC export')
    w('FBXHeaderExtension:  {')
    w('  FBXHeaderVersion: 1003')
    w('  FBXVersion: 7100')
    w('  Creator: "RipTideEX"')
    w('}')
    w('GlobalSettings:  {')
    w('  Version: 1000')
    w('  Properties70:  {')
    w('  }')
    w('}')
    defs = [('Model', len(meshes)), ('Geometry', len(meshes)),
            ('Material', len(mats))]
    w('Definitions:  {')
    w('  Version: 100')
    w('  Count: %d' % sum(c for _, c in defs))
    for t, c in defs:
        w('  ObjectType: "%s" { Count: %d }' % (t, c))
    w('}')
    w('Objects:  {')
    for mid, key in mats:
        nm = ('Material::tex_%s' % key) if key else ('Material::default_%d' % mid)
        w('  Material: %d, "%s", "Material" {' % (mid, nm))
        w('    Version: 100')
        w('    Properties70:  {')
        w('    }')
        w('  }')
    gi = 1000
    for mi, (m, counts, texids) in enumerate(meshes):
        pi, pa = _rows_of_sem(m, 'POSITION')
        if pi is None:
            continue
        ni, na = _rows_of_sem(m, 'NORMAL')
        ti, ta = _rows_of_sem(m, 'TEXCOORD')
        name = getattr(m, 'name', None) or ('mesh_%d' % mi)
        verts = []
        norms = []
        uvs = []
        for row in m.rows:
            p = row[pi]
            verts += ['%.6f' % p[0], '%.6f' % p[1],
                      '%.6f' % (p[2] if len(p) > 2 else 0.0)]
            if na is not None:
                n = row[ni]
                norms += ['%.6f' % n[0], '%.6f' % n[1],
                          '%.6f' % (n[2] if len(n) > 2 else 0.0)]
            if ta is not None:
                t = row[ti]
                uvs += ['%.6f' % t[0], '%.6f' % (t[1] if len(t) > 1 else 0.0)]
        pvi = []
        for k in range(0, len(m.indices) - len(m.indices) % 3, 3):
            a, b, c = m.indices[k:k + 3]
            pvi += [str(a), str(b), str(-(c + 1))]
        mid = mat_for_mesh[mi]
        w('  Geometry: %d, "Geometry::%s", "Mesh" {' % (gi, name))
        w('    Vertices: %s' % ','.join(verts))
        w('    PolygonVertexIndex: %s' % ','.join(pvi))
        w('    Layer: 0 {')
        w('      Version: 100')
        w('      LayerElement:  {')
        w('        Type: "LayerElementNormal"')
        w('        TypedIndex: 0')
        w('        Version: 100')
        w('      }')
        w('      LayerElement:  {')
        w('        Type: "LayerElementMaterial"')
        w('        TypedIndex: 0')
        w('        Version: 100')
        w('        MappingInformationType: "ByPolygon"')
        w('        ReferenceInformationType: "IndexToDirect"')
        w('        Materials: 0')
        w('      }')
        w('      LayerElement:  {')
        w('        Type: "LayerElementUV"')
        w('        TypedIndex: 0')
        w('        Version: 100')
        w('      }')
        w('    }')
        if norms:
            w('    LayerElementNormal: 0 {')
            w('      Version: 100')
            w('      Name: ""')
            w('      MappingInformationType: "ByVertex"')
            w('      ReferenceInformationType: "Direct"')
            w('      Normals: %s' % ','.join(norms))
            w('    }')
        if uvs:
            w('    LayerElementUV: 0 {')
            w('      Version: 100')
            w('      Name: ""')
            w('      MappingInformationType: "ByPolygon"')
            w('      ReferenceInformationType: "IndexToDirect"')
            w('      UV: %s' % ','.join(uvs))
            w('      UVIndex: %s' % ','.join(str(i) for i in range(len(uvs) // 2)))
            w('    }')
        w('    LayerElementMaterial: 0 {')
        w('      Version: 100')
        w('      Name: ""')
        w('      MappingInformationType: "ByPolygon"')
        w('      ReferenceInformationType: "IndexToDirect"')
        w('      Materials: %d' % mid)
        w('    }')
        w('  }')
        w('  Model: %d, "Model::%s", "Mesh" {' % (gi + 500000, name))
        w('    Version: 100')
        w('    Properties70:  {')
        w('    }')
        w('  }')
        gi += 1
    w('}')
    w('Connections:  {')
    gi = 1000
    for mi, (m, counts, texids) in enumerate(meshes):
        pi, pa = _rows_of_sem(m, 'POSITION')
        if pi is None:
            continue
        w('  Connect: "OO", %d, %d' % (gi, gi + 500000))
        w('  Connect: "OO", %d, 0' % (gi + 500000))
        gi += 1
    w('}')
    open(path, 'w').write('\n'.join(out) + '\n')
    print('wrote %s (%d meshes, %d materials)' % (path, len(meshes), len(mats)))
    return path


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    flags = {a for a in sys.argv[1:] if a.startswith('--')}
    if not args:
        print(__doc__)
        sys.exit(1)
    cap_dir = args[0]
    out_nr = None
    out_obj = None
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == '-o' and i + 1 < len(argv):
            out_nr = argv[i + 1]
        if a == '--obj' and i + 1 < len(argv):
            out_obj = argv[i + 1]
    if out_nr is None:
        out_nr = os.path.join(cap_dir, 'ripped.nr')
    if out_obj is None:
        out_obj = os.path.splitext(out_nr)[0] + '.obj'

    layout_map = {}
    if '--layout' in argv:
        li = argv.index('--layout')
        layout_map = json.load(open(argv[li + 1]))

    meshes = build_meshes(cap_dir, layout_map)
    if not meshes:
        raise SystemExit('no meshes recovered from capture')

    tex_info = collect_textures(cap_dir)
    tex_pngs = materialize_pngs(tex_info, cap_dir)
    if tex_pngs:
        print('materialized %d textures to PNG' % len(tex_pngs))

    unique, imap, inst = dedup_meshes(meshes)
    if len(unique) != len(meshes):
        print('dedup: %d draws -> %d unique meshes (%.1fx reduction, %d instances)'
              % (len(meshes), len(unique), len(meshes) / max(1, len(unique)),
                 sum(len(i) for i in inst)))
    meshes = unique

    w = NrFileWriter()
    for m, counts, texids in meshes:
        w.add_mesh(m)
    desc = {'rippingType': 1, 'gapi': nrpy.Gapi.Vulkan,
            'gapi_majorVer': 1, 'gapi_minorVer': 0,
            'executable': 'vkrip_poc', 'width': 0, 'height': 0}
    w.write(out_nr, desc)
    print('wrote %s (%d meshes, %d bytes)' % (out_nr, len(meshes), os.path.getsize(out_nr)))

    li = argv.index('--obj') if '--obj' in argv else None
    op = argv[li + 1] if li is not None and li + 1 < len(argv) else out_obj
    export_obj(meshes, tex_pngs, inst, op, os.path.splitext(op)[0] + '.mtl')

    if '--gltf' in argv:
        li = argv.index('--gltf')
        gp = argv[li + 1] if li + 1 < len(argv) and not argv[li + 1].startswith('--') \
            else os.path.splitext(out_nr)[0] + '.gltf'
    else:
        gp = os.path.splitext(out_nr)[0] + '.gltf'
    if '--gltf' in argv or '--fbx' in argv:
        mat_for = [tex_pngs.get(t[0]) if t else None for (_, _, t) in meshes]
        if '--gltf' in argv or not os.path.exists(gp):
            export_gltf(out_nr, gp, os.path.splitext(gp)[0] + '.bin', mat_for, inst)

    if '--fbx' in argv:
        li = argv.index('--fbx')
        fp = argv[li + 1] if li + 1 < len(argv) and not argv[li + 1].startswith('--') \
            else os.path.splitext(out_nr)[0] + '.fbx'
        export_fbx(meshes, tex_pngs, fp, gltf_path=gp)

    if '--verify' in flags:
        verify(out_nr, meshes)


def export_gltf(nr_path, gltf_path, bin_path, mat_for=None, inst=None):
    """Minimal valid glTF 2.0 exporter (JSON + external .bin).

    Per mesh: POSITION (required by us), optional NORMAL / TEXCOORD0,
    u32/u16 index accessor, TRIANGLES mode, one default PBR material.
    POSITION accessors carry min/max as the spec requires.
    """
    import json
    from nrpy import NrFileReader
    nr = NrFileReader().parse(nr_path)
    buf = bytearray()
    views = []
    accs = []

    def add_view(data, target):
        off = len(buf)
        buf.extend(data)
        views.append({'buffer': 0, 'byteOffset': off,
                      'byteLength': len(data), 'target': target})
        return len(views) - 1

    def add_acc(view, comp, type_, count, mn=None, mx=None):
        a = {'bufferView': view, 'componentType': comp,
             'count': count, 'type': type_}
        if mn is not None:
            a['min'] = mn
            a['max'] = mx
        accs.append(a)
        return len(accs) - 0 - 1  # placeholder replaced below

    meshes = []
    names = []
    for gi in range(nr.mesh_count()):
        m = nr.mesh(gi)
        if m is None:
            continue
        sem = {a.semantic: a for a in m.attribs}
        stride = m.vertex_size
        n = m.vertex_count

        def rows_of(attr):
            out = []
            code = {0: 'f', 4: 'i', 1: 'I', 5: 'h', 2: 'H',
                    6: 'b', 3: 'B'}.get(attr.va_type)
            if code is None:
                return None
            for i in range(n):
                b = i * stride + attr.offs
                out.append(list(struct.unpack_from('<' + code * attr.comp_count,
                                                   m.vertex_data, b)))
            return out

        pos = sem.get('POSITION')
        if pos is None:
            continue
        prows = rows_of(pos)
        if prows is None:
            continue
        comp = pos.comp_count if pos.comp_count in (2, 3, 4) else 3
        flat = [c for r in prows for c in r[:3]]
        while len(flat) % comp:
            flat.append(0.0)
        pdata = struct.pack('<%df' % len(flat), *flat)
        mn = [min(flat[i::comp]) for i in range(comp)]
        mx = [max(flat[i::comp]) for i in range(comp)]
        attrs = {}
        attrs['POSITION'] = add_acc(
            add_view(pdata, 34962), 5126,
            'VEC3' if comp == 3 else 'VEC2', n, mn, mx)
        for sem_name, gname, cc in (('NORMAL', 'NORMAL', 3),
                                    ('TEXCOORD', 'TEXCOORD_0', 2)):
            a = sem.get(sem_name)
            if a is None:
                continue
            arows = rows_of(a)
            if arows is None:
                continue
            af = [c for r in arows for c in r[:cc]]
            while len(af) % cc:
                af.append(0.0)
            attrs[gname] = add_acc(add_view(
                struct.pack('<%df' % len(af), *af), 34962), 5126,
                'VEC3' if cc == 3 else 'VEC2', n)
        idx_comp = 5125 if max(m.indices or [0]) < 65536 else 5126
        if m.indices:
            idata = struct.pack('<%d%s' % (len(m.indices),
                                           'H' if idx_comp == 5125 else 'I'),
                                *m.indices)
            attrs['indices'] = add_acc(add_view(idata, 34963), idx_comp,
                                       'SCALAR', len(m.indices))
        name = getattr(m, 'name', None) or ('mesh_%d' % gi)
        names.append(name)
        meshes.append({'name': name,
                       'primitives': [{'attributes': attrs, 'mode': 4}]})
    if not meshes:
        raise SystemExit('no meshes for gltf')
    if inst:
        nodes = []
        for ui, nm in enumerate(names):
            for k, mv in enumerate(inst[ui] if ui < len(inst) else [None]):
                nd = {'mesh': ui, 'name': '%s_inst%d' % (nm, k)}
                if mv and len(mv) >= 16:
                    nd['matrix'] = [round(float(v), 6) for v in mv]
                nodes.append(nd)
    else:
        nodes = [{'mesh': i, 'name': n} for i, n in enumerate(names)]
    images, textures, samplers, materials = [], [], [], []
    mat_idx_for = {}
    def gltf_material(png):
        if png in mat_idx_for:
            return mat_idx_for[png]
        i = len(materials)
        ti = len(textures)
        images.append({'uri': os.path.basename(png)})
        samplers.append({'magFilter': 9729, 'minFilter': 9987})
        textures.append({'sampler': 0, 'source': len(images) - 1})
        materials.append({'name': 'tex_%d' % i,
                          'pbrMetallicRoughness': {
                              'baseColorTexture': {'index': ti},
                              'metallicFactor': 0.0, 'roughnessFactor': 0.9}})
        mat_idx_for[png] = i
        return i
    if mat_for:
        for png in mat_for:
            if png:
                gltf_material(png)
    gltf = {
        'asset': {'version': '2.0', 'generator': 'RipTideEX (FOSS)'},
        'scene': 0,
        'scenes': [{'nodes': list(range(len(nodes)))}],
        'nodes': nodes,
        'meshes': meshes,
        'accessors': accs,
        'bufferViews': views,
        'buffers': [{'byteLength': len(buf), 'uri': os.path.basename(bin_path)}],
        'materials': materials or [{'name': 'default',
                       'pbrMetallicRoughness': {
                           'baseColorFactor': [1, 1, 1, 1],
                           'metallicFactor': 0.0, 'roughnessFactor': 0.9}}],
        'images': images,
        'textures': textures,
        'samplers': samplers,
    }
    for i, mesh in enumerate(gltf['meshes']):
        for p in mesh['primitives']:
            png = mat_for[i] if mat_for and i < len(mat_for) else None
            p['material'] = mat_idx_for.get(png, 0) if png else 0
    with open(gltf_path, 'w') as f:
        json.dump(gltf, f, indent=1)
    with open(bin_path, 'wb') as f:
        f.write(buf)
    print('wrote %s + %s (%d bytes bin, %d meshes, %d accessors)'
          % (gltf_path, bin_path, len(buf), len(meshes), len(accs)))
    return gltf_path


def verify(nr_path, meshes):
    """Parse the output with blackninja's OWN parser and compare geometry."""
    sys.path.insert(0, os.path.join(HERE, 'official_importers', 'noesis', 'import_nr'))
    import nrfile
    import nrripdesc
    nr = nrfile.NRFile()
    assert nr.parse(nr_path), nr.getErrorString()
    assert nr.getMeshCount() == len(meshes), 'mesh count mismatch'
    for gi, (m, counts, texids) in enumerate(meshes):
        g = nr.getMesh(gi)
        assert g is not None
        v = g.getVertexes(0)
        assert v.getVertexCount() == len(m.rows), (gi, 'vert count')
        assert v.read() == m.pack_vertices(), (gi, 'vert bytes')
        ix = g.getIndexes(0)
        assert ix.getIndexCount() == len(m.indices), (gi, 'idx count')
        assert ix.read() == struct.pack('<%dI' % len(m.indices), *m.indices), (gi, 'idx bytes')
    rd = nrripdesc.RipDescription()
    assert rd.load(nr_path)
    assert rd.gapi == nrripdesc.GraphicsAPIEnum.Vulkan
    print('[verify] OFFICIAL parser accepts %s: %d meshes, geometry byte-identical, gapi=Vulkan'
          % (os.path.basename(nr_path), len(meshes)))


if __name__ == '__main__':
    main()
