
import os
import sys
import struct
import math
import glob

import nrfile
import nrimp


def _getOutDirFromNr2013():
    try:
        xmlFile = os.getenv("PUBLIC") + '\\ninjaripper\\nrcommon.xml'

        import xml.etree.ElementTree as ET
        tree = ET.parse(xmlFile)
        root = tree.getroot()
        outDirElement = root.find('output_dir')
        if outDirElement is not None:
            value = outDirElement.get('val')
            return value
    except Exception as e:
        # Noesis XML workaround. Using BeautifulSoup HTML parser. LOL
        try:
            xmlFile = os.getenv("PUBLIC") + '\\ninjaripper\\nrcommon.xml'

            from bs4 import BeautifulSoup
            with open(xmlFile) as fp:
                soup = BeautifulSoup(fp, 'html.parser')
                value = soup.find("output_dir").get('val')
                return value
        except Exception as e:
            print("from xml.dom import minidom: {}".format(str(e)))
            pass
    return None


def _getOutDir(reg_path):
    try:
        import winreg
        try:
            registry_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ)
            value, regtype = winreg.QueryValueEx(registry_key, r'outDir')
            winreg.CloseKey(registry_key)
            return value
        except Exception as e:
            print("winreg.WindowsError: {}".format(str(e)))
            return None
    except Exception as e:
        # Python2.7/MacOS/Linux
        try:
            import _winreg as winreg
            try:
                registry_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ)
                value, regtype = winreg.QueryValueEx(registry_key, r'outDir')
                winreg.CloseKey(registry_key)
                return value
            except Exception as e:
                print("_winreg.WindowsError: {}".format(str(e)))
                return None
        except Exception as e:
            print("winreg not found: {}".format(str(e)))
            return None
        return None


def getNrOutputDir():
    outDir = _getOutDirFromNr2013() # From 2.0.13 and higher
    if outDir:
        return outDir
    outDir = _getOutDir(r'SOFTWARE\black_ninja\NR2common')  # From 2.0.6 and higher NR2 version
    if outDir:
        return outDir
    outDir = _getOutDir(r'SOFTWARE\black_ninja\NinjaRipper 2.0.5')
    if outDir:
        return outDir
    outDir = _getOutDir(r'SOFTWARE\black_ninja\NinjaRipper2') # 2.0.0 - 2.0.4
    return outDir


def identMat44():
    return [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def stringToMat44(s):
    s = s.replace(' ', '')
    s = s.replace('[', '')
    s = s.replace(']', '')
    s = s.replace(';', '')
    s = s.replace('{', '')
    s = s.replace('}', '')
    arr = s.split(',')
    
    mat = identMat44()
    if len(arr) < 16:
        return mat

    b = 0
    for i in range(0, 4):
        r = [None] * 4
        r[0] = float(arr[b + 0])
        r[1] = float(arr[b + 1])
        r[2] = float(arr[b + 2])
        r[3] = float(arr[b + 3])
        mat[i] = r
        b = b + 4
    return mat


def perspMatFovLH(fovYdeg, width, height, nearZ, farZ):
    aspectHByW = float(width) / float(height)
    fovAngleY = fovYdeg * math.pi / 180.0
    sinFov = math.sin(0.5 * fovAngleY)
    cosFov = math.cos(0.5 * fovAngleY)
    Height = cosFov / sinFov;
    Width = Height / aspectHByW;
    mat = identMat44()
    
    q = float(farZ / (farZ - nearZ))
    mat[0] = [Width, 0.0, 0.0, 0.0]
    mat[1] = [0.0, Height, 0.0, 0.0]
    mat[2] = [0.0, 0.0, q, 1.0]
    mat[3] = [0.0, 0.0, -q * nearZ, 0.0]
    return mat


def perspMatFovRH(fovYdeg, width, height, nearZ, farZ):
    aspectHByW = float(width) / float(height)
    fovAngleY = fovYdeg * math.pi / 180.0
    sinFov = math.sin(0.5 * fovAngleY)
    cosFov = math.cos(0.5 * fovAngleY)
    Height = cosFov / sinFov;
    Width = Height / aspectHByW;
    mat = identMat44()
    
    q = float(farZ / (nearZ - farZ))
    mat[0] = [Width, 0.0, 0.0, 0.0]
    mat[1] = [0.0, Height, 0.0, 0.0]
    mat[2] = [0.0, 0.0, q, -1.0]
    mat[3] = [0.0, 0.0, q * nearZ, 0.0]
    return mat


def matrixmult(A, B):
    rows_A = len(A)
    cols_A = len(A[0])
    rows_B = len(B)
    cols_B = len(B[0])

    if cols_A != rows_B:
        return None

    # Create the result matrix
    # Dimensions would be rows_A x cols_B
    C = [[0 for row in range(cols_B)] for col in range(rows_A)]
    for i in range(rows_A):
        for j in range(cols_B):
            for k in range(cols_A):
                C[i][j] += A[i][k] * B[k][j]
    return C


def matrixinvert(A):
    ''' Returns the inverse of A, where  A is a square matrix in the form of a nested list of lists. '''
    try:
        A = [A[i]+[int(i==j) for j in range(len(A))] for i in range(len(A))]
        for i in range(len(A)):
            A[i:] = sorted(A[i:], key=lambda r: -abs(r[i]))
            A[i] = [A[i][j]/A[i][i] for j in range(len(A)*2)]
            A = [[A[j][k] if i==j else A[j][k]-A[i][k]*A[j][i] for k in range(len(A)*2)] for j in range(len(A))]
        return [A[i][-len(A):] for i in range(len(A))]
    except:
        return None


def createMat(rows, cols):
    listoflists = []
    for i in range(0, rows):
        sublist = []
        for j in range(0, cols):
            sublist.append(0.0)
        listoflists.append(sublist)
    return listoflists


def transposeMat(A):
    mat = createMat(len(A), len(A[0]))
    for i in range(len(A)):
        for j in range(len(A[0])):
            mat[j][i] = A[i][j]
    return mat




# For Blender
# Return: [[x,y,z], [x,y,z]]
def unpackVertexComponentAsList(vert, vertexData, va):
    vertBaseOffs = 0
    fmt = va.getFormat()
    res = []
    for idx in range(0, vert.getVertexCount()):
        vertDataOffs = vertBaseOffs + va.offs
        p = struct.unpack_from(fmt, vertexData, vertDataOffs)
        res.append(p)
        vertBaseOffs = vertBaseOffs + vert.getVertexSize()
    return res


# For Blender
def restorePositionAsList(vert, vertexData, posVatr, projMat):
    invProjMat = matrixinvert(projMat)
    if not invProjMat:
        #raise RuntimeError("Can't inverse projection matrix")
        return None

    if 4 != posVatr.compCount:
        #raise RuntimeError("Post vs position not 4 component")
        return None

    fmt = posVatr.getFormat()
    res = []
    for vertIdx in range(0, vert.getVertexCount()):
        vertDataOffs = vertIdx * vert.getVertexSize()
        vertDataOffs = vertDataOffs + posVatr.offs
        p = struct.unpack_from(fmt, vertexData, vertDataOffs)
        viewp = matrixmult([p], invProjMat)
        vp = viewp[0]
        pp = (vp[0], vp[1], vp[2])
        res.append(pp)
    return res


# layerTextureCoordinates [[u,v,w,t],[u,v,w,t],[u,v,w,t]...]
# Extract component data to list of list
#   uIdx=1 vIdx=3  ->   [[v,t],[v,t],[v,t]...]
#   uIdx=0 vIdx=2  ->   [[u,w],[u,w],[u,w]...]
def extractComponentsAsList(uvData, compIdxList):
    compsCnt = len(uvData[0])

    for compIdx in compIdxList:
        if compIdx >= compsCnt:
            return uvData

    res = []
    for v in uvData:
        tmpV = []
        for compIdx in compIdxList:
            tmpV.append(v[compIdx])
        res.append(tmpV)
    return res


# Noesis
def restorePositionAsBytes(vert, vertexData, posVatr, projMat):
    invProjMat = matrixinvert(projMat)
    if None == invProjMat:
        #raise RuntimeError("Can't inverse projection matrix")
        return None

    if 4 != posVatr.compCount:
        return None
        
    outVertBuff = bytes()
    fmt = posVatr.getFormat()
    for vertIdx in range(0, vert.getVertexCount()):
        vertDataOffs = vertIdx * vert.getVertexSize()
        vertDataOffs = vertDataOffs + posVatr.offs
        p = struct.unpack_from(fmt, vertexData, vertDataOffs)
        viewp = matrixmult([p], invProjMat)
        vp = viewp[0]
        outVertBuff += struct.pack("fff", vp[0], vp[1], vp[2])
    return outVertBuff


# For Noesis
# Input: vertexData in float32
#        comp Idx: 0,1,2   - postion x,y,z
#                  0,1,2,3 - x,y,z,w
def extractVertexComponentsAsBytes(vert, vertexData, compIdxArr):
    outVertBuff = bytes()
    outCompCnt = len(compIdxArr)  # Output components count 1,2,3,4
    if 0 == outCompCnt:
        return None

    #print("vertex data size in bytes={:d}".format(len(vertexData)))
    #print("vertex count={:d}".format(vert.getVertexCount()))
    #print("vertex size={:d}".format(vert.getVertexSize()))

    for vertIdx in range(0, vert.getVertexCount()):
        vertDataOffsBase = vertIdx * vert.getVertexSize()

        vdata = []
        for compIdx in compIdxArr:
            vertDataOffs = vertDataOffsBase + 4 * compIdx    # Offset in bytes from vertex data start
            p = struct.unpack_from("f", vertexData, vertDataOffs)
            vdata.append(p[0])

        c = len(vdata)
        if   4 == c:
            outVertBuff += struct.pack("ffff", vdata[0], vdata[1], vdata[2], vdata[3])
        elif 3 == c:
            outVertBuff += struct.pack("fff",  vdata[0], vdata[1], vdata[2])
        elif 2 == c:
            outVertBuff += struct.pack("ff",   vdata[0], vdata[1])
        elif 1 == c:
            outVertBuff += struct.pack("f",    vdata[0])

    #print("output extracted vertex data size in bytes={:d}".format(len(outVertBuff)))
    return outVertBuff


# For Noesis 
# Return bytes() object
def unpackVertexComponentAsBytes(vert, vertexData, va):
    vertBaseOffs = 0
    fmt = va.getFormat()
    res = bytes()
    for idx in range(0, vert.getVertexCount()):
        vertDataOffs = vertBaseOffs + va.offs
        p = struct.unpack_from(fmt, vertexData, vertDataOffs)
        
        c = len(p)
        if   4 == c:
            res += struct.pack(fmt, p[0], p[1], p[2], p[3])
        elif 3 == c:
            res += struct.pack(fmt, p[0], p[1], p[2])
        elif 2 == c:
            res += struct.pack(fmt, p[0], p[1])
        elif 1 == c:
            res += struct.pack(fmt, p[0])
        else:
            raise RuntimeError("Unknown components count")

        vertBaseOffs = vertBaseOffs + vert.getVertexSize()
    return res


# For Noesis 
# Return bytes() object
# Input: VertexAttribute + [compIdx, compIdx1..]
def unpackVertexVaCompAsBytes(vert, vertexData, va, compIndexes):
    vertBaseOffs = 0
    fmt = va.getFormat()
    res = bytes()
    for idx in range(0, vert.getVertexCount()):
        vertDataOffs = vertBaseOffs + va.offs
        p = struct.unpack_from(fmt, vertexData, vertDataOffs)
        
        c = len(p)
        for compIdx in compIndexes:
            if compIdx >= c:
                res = None
                break
            res += struct.pack('f', p[compIdx])

        vertBaseOffs = vertBaseOffs + vert.getVertexSize()
    return res


def logInfo(s):
    print(s)


def logError(s):
    print("ERROR: " + s)


def logWarning(s):
    print("WARNING: " + s)


def logWarn(s):
    logWarning(s)


def unpackVertexColor(va, p, rIdx, gIdx, bIdx, aIdx, colorCompsCnt):
    vaCompCnt = va.getComponentCount()

    c = [0.0, 0.0, 0.0, 0.0]

    if ((nrfile.VaType.Uint32 == va.vaType) and (1 == vaCompCnt)):
        # D3DCOLOR
        col = p[0]
        c[2] = ((col & 0xff)) / 255.0
        c[1] = (((col & 0xff00) >> 8) & 0xff) / 255.0
        c[0] = (((col & 0xff0000) >> 16) & 0xff) / 255.0
        c[3] = (((col & 0xff000000) >> 24) & 0xff) / 255.0
    elif (nrfile.VaType.Float == va.vaType):
        if (1 == vaCompCnt):
            c[0] = p[0]
        elif (2 == vaCompCnt):
            c[0] = p[0]
            c[1] = p[1]
        elif (3 == vaCompCnt):
            c[0] = p[0]
            c[1] = p[1]
            c[2] = p[2]
        elif (4 == vaCompCnt):
            c[0] = p[0]
            c[1] = p[1]
            c[2] = p[2]
            c[3] = p[3]
    if (3 == colorCompsCnt):
        return [c[rIdx], c[gIdx], c[bIdx]]

    return [c[rIdx], c[gIdx], c[bIdx], c[aIdx]]


# For Blender
# colorCompsCnt - output color format 3 (rgb)  or  4 (rgba)
# colorAttrIdx - vertex color attribute index
# rIdx/gIdx/bIdx/aIdx = [0,1,2,3]
# Return: [[r,g,b,a], [r,g,b,a]]
def unpackVertexColorsAsList(vert, vertexData, vatrs, colorAttrIdx, rIdx, gIdx, bIdx, aIdx, colorCompsCnt):
    va = vatrs.getAttr(colorAttrIdx)
    if not va:
        # Attrib with idx not exist
        return None

    vaCompCnt = va.getComponentCount()

    # vaCompCnt==1/2/3/4
    fmt = va.getFormat()
    vertBaseOffs = 0

    res = []
    for idx in range(0, vert.getVertexCount()):
        vertDataOffs = vertBaseOffs + va.offs
        p = struct.unpack_from(fmt, vertexData, vertDataOffs)
        resp = unpackVertexColor(va, p, rIdx, gIdx, bIdx, aIdx, colorCompsCnt)
        res.append(resp)

        vertBaseOffs = vertBaseOffs + vert.getVertexSize()
        
    if 0 == len(res):
        return None
        
    return res
    





# AUTO Geometry Detection
# Return [AttrComp(),AttrComp(),AttrComp()]
def createPreVsAuto(vatrs):
    # Try 'POSITION' semantic
    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if attr.semantic.lower() == 'position':
            return [nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1), nrimp.AttrComp(idx, 2)]

    # Try 'ATTRIBUTE' semantic (Unreal Engine)
    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if attr.semantic.lower() == 'attribute' and (3 == attr.compCount):
            return [nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1), nrimp.AttrComp(idx, 2)]

    # Get first attrib with compCnt==3
    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if (3 == attr.compCount):
            return [nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1), nrimp.AttrComp(idx, 2)]

    # Nothing found. Return 0-[0,1,2]
    return [nrimp.AttrComp(0, 0), nrimp.AttrComp(0, 1), nrimp.AttrComp(0, 2)]


# For Blender
# vaCompList - [AttrComp(), AttrComp(), AttrComp()]
# Return: [[x,y,z], [x,y,z]]
def unpackVertexComponentVaAsList(vert, vertexData, vatrs, vaCompList):
    # Range checks
    for vaComp in vaCompList:
        vaIdx   = vaComp.attr
        compIdx = vaComp.comp

        va = vatrs.getAttr(vaIdx)
        if not va:
            # Attrib with idx not exist
            return None

        # Component index range error?
        if compIdx >= va.compCount:
            return None

    vertBaseOffs = 0

    res = []
    for idx in range(0, vert.getVertexCount()):
        resp = []
        for vaComp in vaCompList:
            vaIdx   = vaComp.attr
            compIdx = vaComp.comp

            va = vatrs.getAttr(vaIdx)
            fmt = va.getFormat()
            vertDataOffs = vertBaseOffs + va.offs
            p = struct.unpack_from(fmt, vertexData, vertDataOffs)
            resp.append(p[compIdx])

        res.append(resp)
        vertBaseOffs = vertBaseOffs + vert.getVertexSize()
    return res


def createTexturesList(textures, fileDirectory):
    if not textures:
        return []

    texList = []
    for i in range(0, textures.getTexturesCount()):
        if 0 == len(textures.getTexture(i).fileName):
            continue

        texName = fileDirectory + "\\" + textures.getTexture(i).fileName
        texList.append(texName)

    return texList



# For Blender
def restorePositionAsListAttrCompAsList(vert, vertexData, projMat, vatrs, xAttrComp, yAttrComp, zAttrComp, wAttrComp):
    return None
    '''
    invProjMat = matrixinvert(projMat)
    if not invProjMat:
        #raise RuntimeError("Can't inverse projection matrix")
        return None

    if 4 != posVatr.compCount:
        #raise RuntimeError("Post vs position not 4 component")
        return None

    fmt = posVatr.getFormat()
    res = []
    for vertIdx in range(0, vert.getVertexCount()):
        vertDataOffs = vertIdx * vert.getVertexSize()
        vertDataOffs = vertDataOffs + posVatr.offs
        p = struct.unpack_from(fmt, vertexData, vertDataOffs)
        viewp = matrixmult([p], invProjMat)
        vp = viewp[0]
        pp = (vp[0], vp[1], vp[2])
        res.append(pp)
    return res
    '''


def createPos3FromPostVsAsList(ripDescr, options, vatrs, vert, vertexData):
    positions3 = None

    posPostVs = options.posPostVs

    projMat = identMat44()
    if nrimp.PositionTransformMode.Matrix == posPostVs.transformMode:
        projMat = posPostVs.projMat
    elif nrimp.PositionTransformMode.FOV == posPostVs.transformMode:
        fov = float(posPostVs.fovY)
        width    = ripDescr.width
        height   = ripDescr.width
        nearDist = 0.01
        farDist  = 1000.0
        if posPostVs.useRightHanded:
            projMat = perspMatFovRH(fov, width, height, nearDist, farDist)
        else:
            projMat = perspMatFovLH(fov, width, height, nearDist, farDist)

    if (nrimp.PositionLoadMode.Auto == posPostVs.loadMode):
        positions3 = restorePositionAsList(vert, vertexData, vatrs.getAttr(0), projMat)
    elif (nrimp.PositionLoadMode.AttrComp == posPostVs.loadMode):
        # TODO: Not realized
        positions3 = restorePositionAsListAttrCompAsList(vert, vertexData, projMat, vatrs, posPostVs.x, posPostVs.y, posPostVs.z, posPostVs.w)

    return positions3


'''
def createPos3FromPreVsAsList(ripDescr, options, vatrs, vert, vertexData):
    positions3 = None

    posPreVs = options.posPreVs

    if nrimp.PositionLoadMode.Auto == posPreVs.loadMode:
        posAttr = createPreVsAuto(vatrs)
        positions3 = unpackVertexComponentVaAsList(vert, vertexData, vatrs, [posAttr[0], posAttr[1], posAttr[2]])
    elif nrimp.PositionLoadMode.AttrComp == posPreVs.loadMode:
        positions3 = unpackVertexComponentVaAsList(vert, vertexData, vatrs, [posPreVs.x, posPreVs.y, posPreVs.z])

    return positions3
'''


# Return list with VertAttr indexes
def createVertexColorAttrsList(vatrs):
    # Search 'COLOR' semantic names
    res = []
    colorIdxList = []

    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if (attr.semantic.lower() == 'color'):
            colorIdxList.append(idx)
            res.append(idx)
            
    
    # Skip first index and 'COLOR' semantic
    for idx in range(1, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if idx in colorIdxList:
            continue
        res.append(idx)    
    return res







# UnrealEngine 4/5? PreVs Layout
#ATTRIBUTE: x=0.588235 y=0.113725 z=0.803922 w=0.501961   Normal
#ATTRIBUTE: x=0.701961 y=0.811765 z=0.831373 w=1          Normal
#ATTRIBUTE: x=72.4522 y=2.471 z=151.232                   Position
#ATTRIBUTE: x=0.195679 y=0.789551                         Texcoord0
#ATTRIBUTE: x=0.195679 y=0.789551 
#ATTRIBUTE: x=0.195679 y=0.789551 
#ATTRIBUTE: x=0.195679 y=0.789551 
#ATTRIBUTE: x=1 y=1 z=1 w=1 
#ATTRIBUTE: x=0 y=1 z=0 w=0 
#ATTRIBUTE: x=0 y=0 z=0 w=0 
#ATTRIBUTE: x=0.941176 y=0.0588235 z=0 w=0 
#ATTRIBUTE: x=0 y=0 z=0 w=0 


def _isUnrealEngineVertexLayout(vatrs):
    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if attr.semantic.lower() != 'attribute':
            return False
    return True

def _isPositionAttrib(vatr):
    if vatr.semantic.lower() == "sv_position":
        return True
    if vatr.semantic.lower() == "gl_position":
        return True
    return False


# AUTO:
#    TEXCOORD   0,1   D3D version
#    ATTRIBUTE  0,1   UnrealEngine
def _createTexCoordAuto(vatrs):
    res = []
    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if attr.semantic.lower() == 'texcoord':
            tc = nrimp.TexCoordAttrComp(nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1))
            res.append(tc)

    # Add all UV?
    if 0 == len(res):
        if _isUnrealEngineVertexLayout(vatrs):
            # UnrealEngine
            for idx in range(0, vatrs.getAttribsCount()):
                attr = vatrs.getAttr(idx)
                if (attr.semantic.lower() == 'attribute') and (2 == attr.compCount):
                    tc = nrimp.TexCoordAttrComp(nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1))
                    res.append(tc)
        else:
            # TEXCOORD/ATTRIBUTE semantic not found. Using all attributes comp={0,1}
            for idx in range(0, vatrs.getAttribsCount()):
                attr = vatrs.getAttr(idx)
                if attr.compCount > 1:
                    tc = nrimp.TexCoordAttrComp(nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1))
                    if (not _isPositionAttrib(attr)):
                        res.append(tc)
    return res


def _createTexCoordAttributeIndex(options, vatrs):
    res = []
    tc = nrimp.TexCoordAttrComp(options.texCoord.uAttrComp, options.texCoord.vAttrComp)
    res.append(tc)
    return res


def _createTexCoordAttributeName(options, vatrs):
    res = []
    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if attr.semantic.lower() == options.texCoord.attrName.lower():
            tc = nrimp.TexCoordAttrComp(nrimp.AttrComp(idx, options.texCoord.uAttrComp.comp), nrimp.AttrComp(idx, options.texCoord.vAttrComp.comp))
            res.append(tc)
    return res


# options.texCoord.uAttrComp == options.texCoord.vAttrComp ===> Start attribute index
def _createTexCoord_AttrIdx(options, vatrs):
    res = []
    if options.texCoord.uAttrComp.attr < vatrs.getAttribsCount():
        for idx in range(options.texCoord.uAttrComp.attr, vatrs.getAttribsCount()):
            tc = nrimp.TexCoordAttrComp(nrimp.AttrComp(idx, options.texCoord.uAttrComp.comp), nrimp.AttrComp(idx, options.texCoord.vAttrComp.comp))
            res.append(tc)
    return res


def createTexCoordList(options, vatrs):
    # Texcoords[]  TexCoordAttrComp(attr,comp),TexCoordAttrComp(attr,comp)
    texCoordAttrList = []
    if nrimp.TexcoordLoadMode.Auto == options.texCoord.loadMode:
        texCoordAttrList = _createTexCoordAuto(vatrs)
    elif nrimp.TexcoordLoadMode.AttrName == options.texCoord.loadMode:
        texCoordAttrList = _createTexCoordAttributeName(options, vatrs)
    elif nrimp.TexcoordLoadMode.AttrComp == options.texCoord.loadMode:
        texCoordAttrList = _createTexCoordAttributeIndex(options, vatrs)
    elif nrimp.TexcoordLoadMode.AttrIdx == options.texCoord.loadMode:
        texCoordAttrList = _createTexCoord_AttrIdx(options, vatrs)
    return texCoordAttrList



# vaCompList - [AttrComp(),AttrComp()... ]
# Return: x,y,z, x,y,z
def unpackVertexComponentVaAsBytes(vert, vertexData, vatrs, vaCompList):
    # Range checks
    for vaComp in vaCompList:
        vaIdx   = vaComp.attr
        compIdx = vaComp.comp
        va = vatrs.getAttr(vaIdx)
        if not va:
            # Attrib with idx not exist
            return None

        # Component index range error?
        if compIdx >= va.compCount:
            return None

    vertBaseOffs = 0

    res = bytes()
    for idx in range(0, vert.getVertexCount()):
        for vaComp in vaCompList:
            vaIdx   = vaComp.attr
            compIdx = vaComp.comp
            va = vatrs.getAttr(vaIdx)
            fmt = va.getFormat()
            vertDataOffs = vertBaseOffs + va.offs
            p = struct.unpack_from(fmt, vertexData, vertDataOffs)
            res += struct.pack('f', p[compIdx])
        vertBaseOffs = vertBaseOffs + vert.getVertexSize()
    return res


# For Noesis
def restorePositionAsListAttrCompAsBytes(vert, vertexData, projMat, vatrs, xAttrComp, yAttrComp, zAttrComp, wAttrComp):
    return None


def createPos3FromPostVsAsBytes(ripDescr, options, vatrs, vert, vertexData):
    positions3 = None
    posPostVs = options.posPostVs
    projMat = identMat44()
    if nrimp.PositionTransformMode.Matrix == posPostVs.transformMode:
        projMat = posPostVs.projMat
    elif nrimp.PositionTransformMode.FOV == posPostVs.transformMode:
        fov = float(posPostVs.fovY)
        width    = ripDescr.width
        height   = ripDescr.height
        nearDist = 0.01
        farDist  = 1000.0
        if posPostVs.useRightHanded:
            projMat = perspMatFovRH(fov, width, height, nearDist, farDist)
        else:
            projMat = perspMatFovLH(fov, width, height, nearDist, farDist)

    if (nrimp.PositionLoadMode.Auto == posPostVs.loadMode):
        positions3 = restorePositionAsBytes(vert, vertexData, vatrs.getAttr(0), projMat)
    elif (nrimp.PositionLoadMode.AttrComp == posPostVs.loadMode):
        # TODO: Not realized
        positions3 = restorePositionAsListAttrCompAsBytes(vert, vertexData, projMat, vatrs, posPostVs.x, posPostVs.y, posPostVs.z, posPostVs.w)
    return positions3


def createPos3FromPreVsAsBytes(ripDescr, options, vatrs, vert, vertexData):
    positions3 = None
    posPreVs = options.posPreVs
    if nrimp.PositionLoadMode.Auto == posPreVs.loadMode:
        posAttr = createPreVsAuto(vatrs)
        positions3 = unpackVertexComponentVaAsBytes(vert, vertexData, vatrs, [posAttr[0], posAttr[1], posAttr[2]])
    elif nrimp.PositionLoadMode.AttrComp == posPreVs.loadMode:
        positions3 = unpackVertexComponentVaAsBytes(vert, vertexData, vatrs, [posPreVs.x, posPreVs.y, posPreVs.z])
    return positions3



def createUVIdxListForUvIdx(options, texCoordAttrCompIdxList):
    uvCnt = len(texCoordAttrCompIdxList)
    if 0 == uvCnt:
        return []

    # Create first options.texCoord.uvIdx in UV-list
    tex_uvIdx = options.texCoord.uvIdx
    if tex_uvIdx >= uvCnt:
        tex_uvIdx = 0

    uvList = [] # tex_uvIdx==2 ---> [2, 0, 1, 3]

    # Prepare UV-list
    # First element is user selected UV
    uvList.append(tex_uvIdx)
    for idx in range(0, uvCnt):
        if idx != tex_uvIdx:
            uvList.append(idx)
    return uvList



def createTexListForTexSlot(options, texList):
    texListSz = len(texList)
    if 0 == texListSz:
        return []

    textureSlotIdx = options.texCoord.textureSlotIdx

    if textureSlotIdx >= texListSz:
        textureSlotIdx = 0

    lst = []
    # First element is user selected texture slot
    lst.append(texList[textureSlotIdx])
    for idx in range(0, texListSz):
        if idx != textureSlotIdx:
            lst.append(texList[idx])
    return lst


def createNormalVectorsAuto(vatrs):
    for idx in range(0, vatrs.getAttribsCount()):
        attr = vatrs.getAttr(idx)
        if (attr.semantic.lower() == 'normal') and (attr.compCount >= 3):
            return [nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1), nrimp.AttrComp(idx, 2)]
        if (attr.semantic.lower() == 'normals') and (attr.compCount >= 3):
            return [nrimp.AttrComp(idx, 0), nrimp.AttrComp(idx, 1), nrimp.AttrComp(idx, 2)]
    return None


def orthoMatLH(width, height, nearZ, farZ):
    mat = identMat44()
    mat[0] = [2.0/width, 0.0,        0.0,                0.0]
    mat[1] = [0.0,       2.0/height, 0.0,                0.0]
    mat[2] = [0.0,       0.0,        1.0/(farZ-nearZ),   0.0]
    mat[3] = [0.0,       0.0,        nearZ/(nearZ-farZ), 1.0]
    return mat


def orthoMatRH(width, height, nearZ, farZ):
    mat = identMat44()
    mat[0] = [2.0/width, 0.0,        0.0,                0.0]
    mat[1] = [0.0,       2.0/height, 0.0,                0.0]
    mat[2] = [0.0,       0.0,        1.0/(nearZ-farZ),   0.0]
    mat[3] = [0.0,       0.0,        nearZ/(nearZ-farZ), 1.0]
    return mat



def isValidGeometry(nrmesh):
    vert = nrmesh.getVertexes(0)
    if not vert:
        return False

    vertCnt = vert.getVertexCount()

    indx = nrmesh.getIndexes(0)
    if not indx:
        return False

    indxCnt = indx.getIndexCount()
    indxData = indx.read()
    maxIndex = 0
    for idx in range(0, indxCnt):
        i = struct.unpack_from('i', indxData, 4 * idx)
        if i[0] > maxIndex:
            maxIndex = i[0]

    if maxIndex >= vertCnt:
        return False

    return True



# DDS header:  https://learn.microsoft.com/en-us/windows/win32/direct3ddds/dds-header
def canLoadDDS(fileName):
    res = True
    try:
        if not fileName.endswith(".dds"):
            return True

        with open(fileName, 'rb') as f:
            magic = struct.unpack('L', f.read(4))[0]
            if magic != 0x20534444:
                return True  # Not DDS

            dwSize = struct.unpack('L', f.read(4))[0]
            if dwSize != 124:
                return True  # Not DDS


            dwFlags  = struct.unpack('L', f.read(4))[0]
            dwHeight = struct.unpack('L', f.read(4))[0]
            dwWidth  = struct.unpack('L', f.read(4))[0]
            dwPitchOrLinearSize = struct.unpack('L', f.read(4))[0]
            dwDepth  = struct.unpack('L', f.read(4))[0]
            dwMipMapCount = struct.unpack('L', f.read(4))[0]

            # Check DDSD_DEPTH bit present
            if (0 == (dwFlags & 0x800000)):
                return True

            # IF 3D TEXTURE THEN DON'T LOAD
            if dwDepth > 1:
                return False

    except Exception as e:
        pass

    return res















################################################################################################
# Update for NR 2.13
################################################################################################




# For Blender
# vaCompList - [AttrComp(), AttrComp(), AttrComp(), AttrComp()]
#              [AttrComp(), AttrComp(), AttrComp()            ]
#              [AttrComp(), AttrComp()                        ]
#              [AttrComp()                                    ]
#
# Return: [[x,y,z,w], [x,y,z,w] ...]
#         [[x,y,z],   [x,y,z]   ...]
#         [[x,y],     [x,y]     ...]
#         [[x],       [x]       ...]
def unpackVertexComponentVaAsList2(vert, vertexData, vatrs, vaCompList):


    dstCompCnt = len(vaCompList)

    vertBaseOffs = 0

    res = []
    for idx in range(0, vert.getVertexCount()):
        resp = [0.0] * dstCompCnt
        j = 0
        for vaComp in vaCompList:
            vaIdx   = vaComp.attr
            compIdx = vaComp.comp

            va = vatrs.getAttr(vaIdx)
            if not va:
                continue

            fmt = va.getFormat()
            vertDataOffs = vertBaseOffs + va.offs
            p = struct.unpack_from(fmt, vertexData, vertDataOffs)

            if compIdx < len(p):
                resp[j] = p[compIdx]
            j = j + 1

        res.append(resp)
        vertBaseOffs = vertBaseOffs + vert.getVertexSize()

    if (0 == len(res)):
        return None

    return res



def createPos3FromPreVsAsList(ripDescr, options, vatrs, vert, vertexData):
    positions3 = None

    posPreVs = options.posPreVs

    if nrimp.PositionLoadMode.Auto == posPreVs.loadMode:
        posAttr = createPreVsAuto(vatrs)
        positions3 = unpackVertexComponentVaAsList2(vert, vertexData, vatrs, [posAttr[0], posAttr[1], posAttr[2]])
    elif nrimp.PositionLoadMode.AttrComp == posPreVs.loadMode:
        positions3 = unpackVertexComponentVaAsList2(vert, vertexData, vatrs, [posPreVs.x, posPreVs.y, posPreVs.z])

    return positions3
