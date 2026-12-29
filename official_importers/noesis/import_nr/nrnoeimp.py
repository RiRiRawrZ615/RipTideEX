from inc_noesis import *

import noesis
import rapi
import os
import hashlib
import json
import sys


from ctypes import *
import noewin

import nrfile
import nrtools
import nrdump
import nrimp
import nrripdesc


class ImportType:
    PreVs  = 0
    PostVs = 1


class NoesisImportOptions(nrimp.ImportOptions):
    def __init__(self):
        super(NoesisImportOptions, self).__init__()
        self.importType = ImportType.PostVs
        self.noeWnd     = None
        self.fileName   = None
        self.autoReload = False
        self.texCoord.loadMode = nrimp.TexcoordLoadMode.Disabled

    def dump(self, postVs):
        super(NoesisImportOptions, self).dump(postVs)
        print("FileName={} AutoReload={}".format(str(self.fileName), str(self.autoReload)))


g_options = None

def getOptions():
    global g_options
    if not g_options:
        # Create global options object
        g_options = NoesisImportOptions()
    return g_options


def isNoesisCanSetSelectDir():
    return hasattr(noesis, "setSelectedDirectory")


def setRipperDir():
    if isNoesisCanSetSelectDir():
        ripDir = nrtools.getNrOutputDir()
        if ripDir:
            # Noesis Console + UTF-8 issues
            #print("DIR_TYPE={}".format(type(ripDir)))
            print("Ripper Output Directory {}".format(ripDir))
            noesis.setDataViewerSetting("Hidden items in shellview", "1")
            noesis.setSelectedDirectory(ripDir)


class NoesisImporter(object):
    def __init__(self):
        self.ripDesc = nrripdesc.RipDescription()
        return


    def createTexCoords(self, options, vert, vertexData, vatrs, texCoordAttrCompIdxList):
        uvCnt = len(texCoordAttrCompIdxList)
        if 0 == uvCnt:
            return

        if uvCnt <= options.texCoord.uvIdx:
            nrtools.logError("Texture coords index out of range uvCnt={} uvIdx={}".format(uvCnt, options.texCoord.uvIdx))
            return

        tcAttrComp = texCoordAttrCompIdxList[options.texCoord.uvIdx]

        uvs = nrtools.unpackVertexComponentVaAsBytes(vert, vertexData, vatrs, [tcAttrComp.u, tcAttrComp.v])
        if not uvs:
            #nrtools.logError('UV loading failed for uAttrIdx={} uCompIdx={} vAttrIdx={} vCompIdx={}'.format(tcAttrComp.uAttrIdx, tcAttrComp.uCompIdx,  tcAttrComp.vAttrIdx, tcAttrComp.vCompIdx))
            return

        rapi.rpgBindUV1Buffer(uvs, noesis.RPGEODATA_FLOAT, 8)


    def addUvCoords(self, options, vert, vertexData, vatrs, loadExtraUvData, vert1, vertexData1, vatrs1):
        if not loadExtraUvData:
            texCoordAttrList = nrtools.createTexCoordList(options, vatrs)
            self.createTexCoords(options, vert, vertexData, vatrs, texCoordAttrList)
        else:
            texCoordAttrList = nrtools.createTexCoordList(options, vatrs1)
            self.createTexCoords(options, vert1, vertexData1, vatrs1, texCoordAttrList)


    def _createMesh(self, options, vert, vertexData, vatrs,  vert1, vertexData1, vatrs1, meshName, fileDirectory, loadExtraUvData, positions3, indx, textures):
        # Get Textures object (TXTR tag in rip file)
        #  textures = texture files list
        # Material create
        material = None
        matList = []
        texList = []
        if (not(options.texCoord.loadMode == nrimp.TexcoordLoadMode.Disabled)):
            if textures:
                texCnt = textures.getTexturesCount()
                if options.texCoord.textureSlotIdx < texCnt:
                    tex = textures.getTexture(options.texCoord.textureSlotIdx)
                    texName = fileDirectory + "\\" + tex.fileName

                    textureObj = rapi.loadExternalTex(texName)
                    if textureObj:
                        nrtools.logInfo("Texture Loaded: {}".format(texName))

                        material = NoeMaterial(texName, texName)
                        material.setTexture(texName)
                        matList.append(material)
                        texList.append(textureObj)
                        rapi.rpgSetMaterial(texName)
                    else:
                        nrtools.logError("Texture loading failed: {}".format(texName))
                else:
                    nrtools.logError("Texture Slot Idx({}) >= Textures Count({})".format(options.texCoord.textureSlotIdx, texCnt))


        # Vertex position
        rapi.rpgBindPositionBuffer(positions3, noesis.RPGEODATA_FLOAT, 12)
        
        # Texture coordinates
        self.addUvCoords(options, vert, vertexData, vatrs, loadExtraUvData, vert1, vertexData1, vatrs1)
        

        triangles = indx.read()
        rapi.rpgCommitTriangles(triangles, noesis.RPGEODATA_UINT, indx.getIndexCount(), noesis.RPGEO_TRIANGLE, 1)

        rapi.rpgClearBufferBinds() #reset in case a subsequent mesh doesn't have the same components

        mdl = rapi.rpgConstructModel()

        if material:
            mdl.setModelMaterials(NoeModelMaterials(texList, matList))

        return mdl


    def _importTriangleMesh(self, options, nrmesh, indx, vert, vertexData, vatrs, positions3, meshName, fileDirectory):
        # Extra vatrs/vertexes
        loadExtraUvData = False
        vert1  = None
        vatrs1 = None
        vertexData1 = None
        if options.texCoord.useExtraUV:
            while (True):
                vert1  = nrmesh.getVertexes(1)
                vatrs1 = nrmesh.getVertexAttributes(1)
                if (not vert1) or (not vatrs1):
                    break

                vertexData1 = vert1.read()
                if not vertexData1:
                    break

                if vert.getVertexCount() != vert1.getVertexCount():
                    nrtools.logError("Vertex count != Extra vertex count {} != {}".format(vert.getVertexCount(), vert1.getVertexCount()))
                    break

                loadExtraUvData = True
                break

        # Get Textures object (TXTR tag in rip file)
        #  textures = texture files list
        textures = nrmesh.getTextures()

        # Create mesh
        return self._createMesh(options, vert, vertexData, vatrs,  vert1, vertexData1, vatrs1, meshName, fileDirectory, loadExtraUvData, positions3, indx, textures)


    def _importMeshImpl(self, options, loadPostVs, fileName, mdlList):
        nrtools.logInfo("Loading: {}".format(fileName))

        nr = nrfile.NRFile()
        if not nr.parse(fileName):
            nrtools.logError("Ninja Ripper file parsing failed: {}".format(nr.getErrorString()))
            return 0

        fileDirectory = os.path.dirname(os.path.abspath(fileName))
        
        for meshIdx in range(0, nr.getMeshCount()):
            nrmesh = nr.getMesh(meshIdx)

            meshName = os.path.basename(fileName)
            meshName = os.path.splitext(meshName)[0]

            # ---Fast checks for mesh stage---
            if loadPostVs:
                # PostVS processing
                if nrfile.ShaderStage.PreVs == nrmesh.getShaderStage():
                    continue
            else:
                # PreVS processing
                if nrfile.ShaderStage.PreVs != nrmesh.getShaderStage():
                    continue

            vatrs = nrmesh.getVertexAttributes(0)
            if not vatrs:
                nrtools.logError("vertexAttribs == None")
                continue

            if loadPostVs:
                # PostVS attribute with idx==0 is always POSITION with four components (homogeneous coordinates xyzw)
                if vatrs.getAttr(0).compCount != 4:
                    nrtools.logError("Post vs position not 4 component")
                    continue

            vert = nrmesh.getVertexes(0)
            if not vert:
                nrtools.logError("vertexes == None")
                continue

            vertexData = vert.read()
            if not vertexData:
                nrtools.logError("vertexData == None")
                continue


            positions3 = None
            if loadPostVs:
                # PostVS
                positions3 = nrtools.createPos3FromPostVsAsBytes(self.ripDesc, options, vatrs, vert, vertexData)
            else:
                positions3 = nrtools.createPos3FromPreVsAsBytes(self.ripDesc, options, vatrs, vert, vertexData)

            if not positions3:
                nrtools.logError("positions3 == None")
                continue

            mdl = None

            if nrfile.PrimitiveTopology.TriangleList == nrmesh.getPrimitiveTopology():
                # Create triangle mesh
                indx = nrmesh.getIndexes(0)
                if not indx:
                    nrtools.logError("indexes == None")
                    continue

                mdl = self._importTriangleMesh(options, nrmesh, indx, vert, vertexData, vatrs, positions3, meshName, fileDirectory)
            else:
                # Create line/point mesh
                nrtools.logError("Import not realized for index topology={}".format(nrfile.topologyToStr(nrmesh.getPrimitiveTopology())))

            if mdl:
                mdlList.append(mdl)
        return 1


    def importMesh(self, loadPostVs, fileName, options, mdlList):
        res = 0
        try:
            res = self._importMeshImpl(options, loadPostVs, fileName, mdlList)
        except Exception as e:
            nrtools.logError('_importMeshImpl() exception: {}'.format(str(e)))
        return res
