
import sys
import os
import re
import struct


# For meshinfo.py
import nrfile



def printTextures(mesh):
    textures = mesh.getTextures()
    if not textures:
        return
        
    print("---->Textures")
    print("Textures count={:d}".format(textures.getTexturesCount()))
    for idx in range(0, textures.getTexturesCount()):
        tex = textures.getTexture(idx)
        print("[{}] -> {}".format(idx, tex.fileName))
    print("<----Textures\n")


def printIndexes1(mesh, maxIndexDumpCount, indx):
    # Index info dump
    print("----Index info----")    
    indxCnt = indx.getIndexCount()

    print("Index count={}".format(indxCnt))

    indxData = indx.read()
    print("Index raw data size: {}".format(len(indxData)))


    dumpIndexCount = indxCnt
    if -1 != maxIndexDumpCount:
        dumpIndexCount = maxIndexDumpCount
    if dumpIndexCount > indxCnt:
        dumpIndexCount = indxCnt
    print("dumpIndexCount={}".format(dumpIndexCount))


    print("Indexes:")
    for idx in range(0, dumpIndexCount):
        i = struct.unpack_from('i', indxData, 4 * idx)
        print("{} -> {}".format(idx, i[0]))
        
    if dumpIndexCount < indxCnt:
        print("...") # Mark as not full dump       


    # Get max index (for validation)
    maxIndex = 0
    for idx in range(0, indxCnt):
        i = struct.unpack_from('i', indxData, 4 * idx)
        if i[0] > maxIndex:
            maxIndex = i[0]
    print("Max index value={}".format(maxIndex))
    
    print("\n")
    
    print("----Index info end----")
    print("\n")
    return maxIndex


def printIndexes(mesh, maxIndexDumpCount, idx):
    # Index info dump
    print("----Indexes dump {}----".format(idx))
    indx = mesh.getIndexes(idx)
    if not indx:
        return None
    return printIndexes1(mesh, maxIndexDumpCount, indx)


def printVertAttr1(mesh, vatrs):
    # Vertex attributes
    #print("----Vertex Attributes info----")
    
    print("Attr count={:d}".format(vatrs.getAttribsCount()))
    for idx in range(0, vatrs.getAttribsCount()):
        va = vatrs.getAttr(idx)
        #print("---Idx: {:d}---".format(idx))
        print("Semantic={}. SemIdx={}. VaType={}. Offset={}  CompCnt={}".format(va.semantic, va.semanticIdx, nrfile.attrCompTypeToStr(va.vaType), va.offs, va.compCount))

    print("\n")
    return vatrs
 
 
def printVertAttribs(mesh, idx):
    # Vertex attributes
    vatrs = mesh.getVertexAttributes(idx)
    if not vatrs:
        return None

    print("----Vertex Attributes info {}----".format(idx))
    printVertAttr1(mesh, vatrs)
    return vatrs


def printVertexes1(vert, mesh, maxIndex, maxVertexDumpCount, vatrs):
    #print("----Vertex attributes info----")
    
    #vatrs = mesh.getVertexAttributes()
    #if not vatrs:
    #    print("Vertex attributes not found\n")
    #    return

    print("Vertex count: {}".format(vert.getVertexCount()))
    print("Vertex size : {}".format(vert.getVertexSize()))
    
    if maxIndex >= vert.getVertexCount():
        print("**********************ERROR: MAX_INDEX_COUNT >= VERTEX_COUNT")
        
    vertexData = vert.read()
    print("Vertex raw data size: {}".format(len(vertexData)))


    dumpVertCnt = vert.getVertexCount()
    if -1 != maxVertexDumpCount:
        dumpVertCnt = maxVertexDumpCount
    if dumpVertCnt > vert.getVertexCount():
        dumpVertCnt = vert.getVertexCount()

    print("dumpVertCnt={}".format(dumpVertCnt))

    print("Vertex data:")
    vertBaseOffs = 0
    for idx in range(0, dumpVertCnt):
        for attrIdx in range(0, vatrs.getAttribsCount()):
            va = vatrs.getAttr(attrIdx)
            fmt = va.getFormat()
            offs = va.offs
            vertDataOffs = vertBaseOffs + offs
            p = struct.unpack_from(fmt, vertexData, vertDataOffs)
            print("{} - {} {}".format(idx, va.semantic, str(p)))
        vertBaseOffs = vertBaseOffs + vert.getVertexSize()
        #print("\n")
    print("----Vertex info end----")


def printVertexes(mesh, maxIndex, maxVertexDumpCount, idx):
    print("----Vertexes info dump {}----".format(idx))
    vert = mesh.getVertexes(idx)
    if not vert:
        return None
    vatrs = mesh.getVertexAttributes(idx)
    if not vatrs:
        return None
    printVertexes1(vert, mesh, maxIndex, maxVertexDumpCount, vatrs)
    return vert


def printProperties(nr, mesh):
    # Vertex attributes
    print("----Properties info----")

    allProps = mesh.getAllProperties()

    print("Total PROP {}".format(len(allProps)))

    for props in allProps:
        print("Tag {} PropsCnt={}".format(nrfile.tagToString(props.tag), props.getPropsCount()))
        for idx in range(0, props.getPropsCount()):
            prop = props.getProp(idx)
            print("{}  {}={}".format(idx, prop.name, str(prop.getValue())))
        print("\n")


def printChunks(nr):
    chunkMap = nr.getChunkMap()
    keys = chunkMap.keys();
    for k in keys:
        arr = chunkMap.get(k)
        cnt = 0
        if arr:
            cnt = len(arr)
        print("Tag: {} Count={}".format(nrfile.tagToString(k), cnt))



def printShaders(mesh):
    # Shaders info
    print("---->Shaders")
    shaders = mesh.getShaders()
    if not shaders:
        return
        
    print("Shaders count={}".format(shaders.getShadersCount()))
    for idx in range(0, shaders.getShadersCount()):
        shader = shaders.getShader(idx)
        print("[{}] -> {}".format(idx, shader.hashVal))
    print("<----Shaders\n")
