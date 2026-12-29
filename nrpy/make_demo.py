#!/usr/bin/env python3
"""
make_demo.py - generate a demo .nr v3 file with nrpy, then verify it TWO ways:
  1. parse it with the OFFICIAL blackninja importer parser (nrfile.py from the
     NinjaRipper 2.2.1 installer) and assert every field round-trips
  2. parse it with nrpy's own independent reader and cross-compare

Usage: python3 make_demo.py [out.nr]
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nrpy
from nrpy import Attribute, Mesh, NrFileWriter, VaType, Topology

OFFICIAL = os.path.normpath(os.path.join(
    HERE, '..', 'official_importers', 'noesis', 'import_nr'))

def build_demo():
    w = NrFileWriter()

    # --- mesh 0: cube, POSITION+NORMAL+TEXCOORD, texture + shader + material PROP
    cube = Mesh('demo_cube', [
        Attribute('POSITION', VaType.Float, 3),
        Attribute('NORMAL',   VaType.Float, 3),
        Attribute('TEXCOORD', VaType.Float, 2),
    ])
    s = 0.5
    faces = [  # (normal, 4 corners)
        ((0, 0, 1),  [(-s,-s, s), ( s,-s, s), ( s, s, s), (-s, s, s)]),
        ((0, 0, -1), [( s,-s,-s), (-s,-s,-s), (-s, s,-s), ( s, s,-s)]),
        ((1, 0, 0),  [( s,-s, s), ( s,-s,-s), ( s, s,-s), ( s, s, s)]),
        ((-1,0, 0),  [(-s,-s,-1*0-s*0), ] ),  # placeholder replaced below
    ]
    # build all 6 faces explicitly (keep it dumb and correct)
    faces = [
        ((0, 0, 1),  [(-s,-s, s), ( s,-s, s), ( s, s, s), (-s, s, s)]),
        ((0, 0, -1), [( s,-s,-s), (-s,-s,-s), (-s, s,-s), ( s, s,-s)]),
        ((1, 0, 0),  [( s,-s, s), ( s,-s,-s), ( s, s,-s), ( s, s, s)]),
        ((-1,0, 0),  [(-s,-s,-s), (-s,-s, s), (-s, s, s), (-s, s,-s)]),
        ((0, 1, 0),  [(-s, s, s), ( s, s, s), ( s, s,-s), (-s, s,-s)]),
        ((0,-1, 0),  [(-s,-s,-s), ( s,-s,-s), ( s,-s, s), (-s,-s, s)]),
    ]
    uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for normal, corners in faces:
        base = len(cube.rows)
        for c, uv in zip(corners, uvs):
            cube.add_vertex(c, normal, uv)
        cube.add_triangle(base, base + 1, base + 2)
        cube.add_triangle(base, base + 2, base + 3)
    cube.textures = ['cube_diffuse.png']
    cube.shaders = ['0x1234abcd_deadbeef']
    cube.props = [(nrpy.tag4('PROP'), {
        'materialName': 'demo_mat',          # string TLV
        'doubleSided': 1,                    # dword TLV
    })]
    w.add_mesh(cube)

    # --- mesh 1: quad, POSITION only (proves minimal VATR works)
    quad = Mesh('demo_quad', [Attribute('POSITION', VaType.Float, 3)])
    for v in [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)]:
        quad.add_vertex(v)
    quad.add_triangle(0, 1, 2)
    quad.add_triangle(0, 2, 3)
    w.add_mesh(quad)

    desc = {'rippingType': 1, 'gapi': nrpy.Gapi.Vulkan,
            'gapi_majorVer': 1, 'gapi_minorVer': 3,
            'executable': 'nrpy_poc_demo', 'width': 1280, 'height': 720}
    return w, desc, cube, quad

def expected_vert_bytes(m):
    out = bytearray()
    for row in m.rows:
        for a, val in zip(m.attribs, row):
            for c in range(a.comp_count):
                out += struct.pack('<f', float(val[c]))
    return bytes(out)

def verify_official(path, cube, quad):
    sys.path.insert(0, OFFICIAL)
    import nrfile
    nr = nrfile.NRFile()
    assert nr.parse(path), nr.getErrorString()
    assert nr.getNrVersion() == 3
    assert nr.getMeshCount() == 2, 'mesh count'
    print('[official] parse OK, version 3, mesh count 2')

    m0 = nr.getMesh(0)
    assert m0.getPrimitiveTopology() == nrfile.PrimitiveTopology.TriangleList
    assert m0.getShaderStage() == nrfile.ShaderStage.Vs
    v = m0.getVertexes(0)
    assert v.getVertexCount() == 24 and v.getVertexSize() == 32, 'vert hdr'
    assert v.read() == expected_vert_bytes(cube), 'vert bytes differ'
    ix = m0.getIndexes(0)
    assert ix.getIndexCount() == 36
    assert ix.read() == struct.pack('<36I', *cube.indices), 'index bytes differ'
    va = m0.getVertexAttributes(0)
    assert va.getAttribsCount() == 3
    want = [('POSITION', 0, 0, 3), ('NORMAL', 0, 12, 3), ('TEXCOORD', 0, 24, 2)]
    for i, (sem, si, offs, cc) in enumerate(want):
        a = va.getAttr(i)
        assert a.semantic == sem and a.vaType == nrfile.VaType.Float
        assert a.offs == offs and a.compCount == cc, (sem, a.offs, a.compCount)
    pos = va.findSemantic('POSITION')
    assert len(pos) == 1
    tx = m0.getTextures()
    assert tx.getTexturesCount() == 1
    assert tx.getTexture(0).fileName == 'cube_diffuse.png'
    sh = m0.getShaders()
    assert sh.getShadersCount() == 1
    assert sh.getShader(0).hashVal == '0x1234abcd_deadbeef'
    prop = m0.getProperties(nrfile.createTag('P', 'R', 'O', 'P'))
    assert prop.getValue('rippingType', 0) == 1
    assert prop.getValue('gapi', 0) == 3          # Vulkan
    assert prop.getValue('gapi_majorVer', 0) == 1
    assert prop.getValue('gapi_minorVer', 0) == 3
    assert prop.getValue('executable', '') == 'nrpy_poc_demo'
    assert prop.getValue('width', 0) == 1280 and prop.getValue('height', 0) == 720
    # material props live in a second PROP chunk; find it by content
    mat = None
    for p in m0.getAllProperties():
        if p.getVal('materialName') is not None:
            mat = p
            break
    assert mat is not None, 'material prop chunk not found'
    assert mat.getValue('materialName', '') == 'demo_mat'
    assert mat.getValue('doubleSided', 0) == 1
    print('[official] mesh0: verts/idx/vatr/txtr/shd1/prop all match')

    m1 = nr.getMesh(1)
    v1 = m1.getVertexes(0)
    assert v1.getVertexCount() == 4 and v1.getVertexSize() == 12
    assert v1.read() == expected_vert_bytes(quad)
    va1 = m1.getVertexAttributes(0)
    assert va1.getAttribsCount() == 1
    assert va1.getAttr(0).semantic == 'POSITION'
    assert m1.getTextures() is None
    print('[official] mesh1 (minimal POSITION-only) OK')

    # also run the official rip-description loader end to end
    sys.path.insert(0, OFFICIAL)
    import nrripdesc
    rd = nrripdesc.RipDescription()
    assert rd.load(path), 'RipDescription.load failed'
    assert rd.gapi == nrripdesc.GraphicsAPIEnum.Vulkan
    assert rd.executable == 'nrpy_poc_demo'
    print('[official] nrripdesc.RipDescription.load OK (gapi=Vulkan)')

def verify_nrpy_own(path, cube, quad):
    r = nrpy.NrFileReader().parse(path)
    assert r.version == 3 and r.mesh_count() == 2
    d = r.rip_desc()
    assert d['gapi'] == 3 and d['executable'] == 'nrpy_poc_demo'
    m = r.mesh(0)
    assert m.vertex_count == 24 and m.vertex_size == 32
    assert m.vertex_data == expected_vert_bytes(cube)
    assert m.indices == cube.indices
    assert [a.semantic for a in m.attribs] == ['POSITION', 'NORMAL', 'TEXCOORD']
    assert m.textures == ['cube_diffuse.png']
    assert any(p.get('materialName') == 'demo_mat' for _, p in m.props)
    m1 = r.mesh(1)
    assert m1.vertex_count == 4 and m1.vertex_data == expected_vert_bytes(quad)
    print('[nrpy]  own reader round-trip OK')

def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'demo.nr')
    w, desc, cube, quad = build_demo()
    w.write(out, desc)
    print('wrote', out, os.path.getsize(out), 'bytes')
    verify_official(out, cube, quad)
    verify_nrpy_own(out, cube, quad)
    print('ALL CHECKS PASSED')

if __name__ == '__main__':
    main()
