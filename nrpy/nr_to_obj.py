#!/usr/bin/env python3
"""
nr_to_obj.py - POC B: convert a Ninja Ripper .nr v3 file to Wavefront OBJ.

Uses nrpy's OWN reader (independent of blackninja's parsers) to prove the
format spec is fully understood from scratch.

Usage: python3 nr_to_obj.py input.nr [output.obj]
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nrpy
from nrpy import NrFileReader, VaType, Topology

def component_values(va_type, comp_count, blob, base):
    """Extract comp_count components starting at byte offset `base` of blob."""
    fmt, csz = nrpy._VA_FMT[va_type]
    vals = []
    for c in range(comp_count):
        (v,) = struct.unpack_from('<' + fmt, blob, base + c * csz)
        vals.append(v)
    return vals

def export(nr_path, obj_path):
    nr = NrFileReader().parse(nr_path)
    desc = nr.rip_desc()
    lines = ['# exported by nr_to_obj.py (FOSS POC)',
             '# source: %s' % os.path.basename(nr_path),
             '# gapi=%s exe=%s' % (desc.get('gapi', '?'), desc.get('executable', '?'))]
    v_base = t_base = n_base = 0
    total_v = total_f = 0

    for gi in range(nr.mesh_count()):
        m = nr.mesh(gi)
        if m is None:
            continue
        sem = {a.semantic: a for a in m.attribs}
        pos = sem.get('POSITION')
        nrm = sem.get('NORMAL')
        tex = sem.get('TEXCOORD')
        if pos is None:
            print('  mesh %d: no POSITION, skipped' % gi)
            continue
        if m.topology != Topology.TriangleList:
            print('  mesh %d: topology %d (not TriangleList), skipped' % (gi, m.topology))
            continue

        lines.append('o mesh_%d' % gi)
        # vertices
        for i in range(m.vertex_count):
            base = i * m.vertex_size + pos.offs
            x, y, z = component_values(pos.va_type, pos.comp_count, m.vertex_data, base)
            lines.append('v %.6f %.6f %.6f' % (x, y, z))
            if nrm is not None:
                nx, ny, nz = component_values(nrm.va_type, nrm.comp_count,
                                               m.vertex_data, i * m.vertex_size + nrm.offs)
                lines.append('vn %.6f %.6f %.6f' % (nx, ny, nz))
            if tex is not None:
                u, v = component_values(tex.va_type, tex.comp_count,
                                         m.vertex_data, i * m.vertex_size + tex.offs)
                lines.append('vt %.6f %.6f' % (u, v))
        nv = m.vertex_count
        v_base, n_base, t_base = v_base + nv, n_base + nv, t_base + nv
        # faces (OBJ is 1-based; .nr indices are 0-based into the vertex array)
        for k in range(0, m.index_count - m.index_count % 3, 3):
            f = []
            for idx in m.indices[k:k + 3]:
                vi = v_base + idx + 1
                if nrm is not None:
                    ni = n_base + idx + 1
                    if tex is not None:
                        ti = t_base + idx + 1
                        f.append('%d/%d/%d' % (vi, ti, ni))
                    else:
                        f.append('%d//%d' % (vi, ni))
                else:
                    if tex is not None:
                        ti = t_base + idx + 1
                        f.append('%d/%d' % (vi, ti))
                    else:
                        f.append('%d' % vi)
            lines.append('f ' + ' '.join(f))
            total_f += 1
        total_v += nv
        if m.textures:
            lines.append('# textures (external files): ' + ', '.join(m.textures))

    with open(obj_path, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print('wrote %s: %d meshes-ok, %d verts, %d tris' %
          (obj_path, nr.mesh_count(), total_v, total_f))

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + '.obj'
    export(src, dst)

if __name__ == '__main__':
    main()
