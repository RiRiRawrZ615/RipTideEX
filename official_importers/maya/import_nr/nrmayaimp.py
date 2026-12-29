import os
import sys
import struct
import datetime
import time
import glob

import nrfile
import nrtools
import nrimp
import nrripdesc


import maya.OpenMaya as om
import maya.cmds as cmds


class MaterialCache(object):    
    def __init__(self, options_):
        self.options = options_
        self.__matId = 0
        self.__materialCache = {}
        self.__textureCache  = {}


    def __matHash(self, texList):
        res = ""
        for texFile in texList:
            res = res + texFile
        return res


    def __createTexture(self, textureFileName):
        fileNode = self.__textureCache.get(textureFileName, "notexturefound")
        if "notexturefound" != fileNode:
            return fileNode

        # Create new texture file
        nrtools.logInfo("Texture load: {}".format(textureFileName))
        fileNode = cmds.shadingNode("file", asTexture=True)
        cmds.setAttr(fileNode + ".fileTextureName", textureFileName, type="string")
        self.__textureCache[textureFileName] = fileNode
        return fileNode


    # First texture in list assumed as "Diffuse"
    def createAndAssignMaterial(self, mesh, texList):
        # Create material if textures presented
        #texList = nrtools.createTexturesList(textures, fileDirectory)

        texList1 = nrtools.createTexListForTexSlot(self.options, texList)
        if 0 == len(texList1):
            return

        matHash = self.__matHash(texList1)
        materialNode = self.__materialCache.get(matHash, "materialnotfound")
        if "materialnotfound" != materialNode:
            cmds.select(mesh.name())
            cmds.hyperShade(a=materialNode)
            return

        # --- Create material ---
        matName = "mat_{}".format(self.__matId)
        self.__matId = self.__matId + 1

        # Create "lambert" material
        materialNode = cmds.shadingNode("lambert", asShader=True, name=matName)
        shadingGroup = cmds.sets(renderable=True, noSurfaceShader=True, empty=True)

        # Connect: materialNode.outColor->shadingGroup.surfaceShader
        cmds.connectAttr('%s.outColor' % materialNode, '%s.surfaceShader' % shadingGroup)

        ## Create "layeredTexture"
        #layeredTextureNode = cmds.shadingNode("layeredTexture", asShader=True)
        ## Connect "layeredTexture.outColor" + "lambert.color"
        #cmds.connectAttr('%s.outColor' % layeredTextureNode, '%s.color' % materialNode)

        idx = 0
        for textureFileName in texList1:
            fileNode = self.__createTexture(textureFileName)
            if 0 == idx:
                # First texture in list is Diffuse(Base color)
                #  Connect file texture node to shader's color
                if fileNode:
                    cmds.connectAttr('%s.outColor' % fileNode, '%s.color' % materialNode)
            
            #cmds.connectAttr('%s.outColor' % fileNode, '%s.inputs[%d].color' % (layeredTextureNode, idx))
            idx = idx + 1

        self.__materialCache[matHash] = materialNode

        # --- Assign material to mesh ---
        cmds.select(mesh.name())
        cmds.hyperShade(a=materialNode)


class MayaImporter(object):
    def __init__(self, loadPostVs_, options_):
        self.loadPostVs = loadPostVs_
        self.options = options_
        self.totalFilesCount = 0
        self.totalCreated = 0
        self._maxNrSize = 0
        self._maxMeshName = ''
        self._matCache = MaterialCache(options_)
        self.ripDesc = nrripdesc.RipDescription()


    def printInfo(self):
        nrtools.logInfo("Parsed files count={}".format(self.totalFilesCount))
        nrtools.logInfo("Created meshes count={}".format(self.totalCreated))
        nrtools.logInfo("Largest NR-file: {}. FileSize={}".format(self._maxMeshName, self._maxNrSize))


    def createTexCoordsExtraUV(self, mesh, nrmesh, faces):
        indx1 = nrmesh.getIndexes(1)
        if not indx1:
            nrtools.logError("indexes1 == None")
            return False

        faces1 = om.MIntArray()
        polyVerticesCount1 = om.MIntArray()

        # Create list of faces
        triangles1 = indx1.read()

        facesCount1 = int(indx1.getIndexCount()/3)

        if (len(faces) != 3*facesCount1):
            nrtools.logError("Different primitive count: {} != {}".format(len(faces), 3*facesCount1))
            return False


        for idx in range(0, facesCount1):
            p = struct.unpack_from("iii", triangles1, 12*idx)
            faces1.append(p[0])
            faces1.append(p[1])
            faces1.append(p[2])
            polyVerticesCount1.append(3)


        vert1  = nrmesh.getVertexes(1)
        if (not vert1):
            nrtools.logError("vert1 == None")
            return False

        vatrs1 = nrmesh.getVertexAttributes(1)
        if (not vatrs1):
            nrtools.logError("vatrs1 == None")
            return False

        vertexData1 = vert1.read()
        if not vertexData1:
            nrtools.logError("vertexData1 == None")
            return False


        texCoordAttrCompIdxList = nrtools.createTexCoordList(self.options, vatrs1)
        uvCnt = len(texCoordAttrCompIdxList)
        if 0 == uvCnt:
            return False


        # Select object
        cmds.select(mesh.name(), r=True)

        firstUv = True
        tex_uvIdx = self.options.texCoord.uvIdx
        
        idxNum = 0
        for uvIdx in range(0, uvCnt):
            tcAttrComp = texCoordAttrCompIdxList[uvIdx]

            layerTextureCoordinates = nrtools.unpackVertexComponentVaAsList(vert1, vertexData1, vatrs1, [tcAttrComp.u, tcAttrComp.v])

            if None == layerTextureCoordinates:
                #nrtools.logWarning("UV coordinates not found for U:{:s}-V:{:s}".format(str(texScatterU), str(texScatterV)))
                continue
            
            if 0 == len(layerTextureCoordinates):
                #nrtools.logWarning("No texture coordinates")
                continue
            if len(layerTextureCoordinates[0]) < 2:
                #nrtools.logWarning("UV components < 2")
                continue

            vertexCount = len(layerTextureCoordinates)
            uArray = om.MFloatArray()
            vArray = om.MFloatArray()
            for idx in range(0, vertexCount):
                uArray.append(layerTextureCoordinates[idx][0])
                vArray.append(1.0 - layerTextureCoordinates[idx][1])  ################################

            uvName = str("uv_{}".format(uvIdx))

            if 0 == idxNum:
                #print("Create temp uv set")
                cmds.polyUVSet(create=True, uvSet='tmpMap0')

            #print("Creating New UV Set {}".format(uvName))            
            cmds.polyUVSet(create=True, uvSet=uvName)

            mesh.setUVs(uArray, vArray)
            mesh.assignUVs(polyVerticesCount1, faces1)

            if 0 == idxNum:
                cmds.polyUVSet(copy=True, nuv='tmpMap0')

            cmds.polyUVSet(copy=True, nuv=uvName)
            idxNum = idxNum + 1

        # Copy from "tmpMap0" to "map1"
        # Delete temp UV Set "tmpMap0"
        # Delete UV Set "uv_0"
        # Rename "map1" to "uv_0"
        if idxNum > 0:
            cmds.polyUVSet(copy=True, nuv='map1', uvSet='tmpMap0')
            cmds.polyUVSet(delete=True, uvSet='tmpMap0')
            cmds.polyUVSet(delete=True, uvSet='uv_0')
            cmds.polyUVSet(rename=True, newUVSet='uv_0', uvSet= 'map1')


        return True


    def createTexCoords(self, mesh, vert, vertexData, vatrs, polyVerticesCount, faces1):
        texCoordAttrCompIdxList = nrtools.createTexCoordList(self.options, vatrs)

        uvCnt = len(texCoordAttrCompIdxList)
        if 0 == uvCnt:
            return

        # Select object
        cmds.select(mesh.name(), r=True)

        firstUv = True
        tex_uvIdx = self.options.texCoord.uvIdx
        
        idxNum = 0
        for uvIdx in range(0, uvCnt):
            tcAttrComp = texCoordAttrCompIdxList[uvIdx]

            layerTextureCoordinates = nrtools.unpackVertexComponentVaAsList(vert, vertexData, vatrs, [tcAttrComp.u, tcAttrComp.v])

            if None == layerTextureCoordinates:
                #nrtools.logWarning("UV coordinates not found for U:{:s}-V:{:s}".format(str(texScatterU), str(texScatterV)))
                continue
            
            if 0 == len(layerTextureCoordinates):
                #nrtools.logWarning("No texture coordinates")
                continue
            if len(layerTextureCoordinates[0]) < 2:
                #nrtools.logWarning("UV components < 2")
                continue

            vertexCount = len(layerTextureCoordinates)
            uArray = om.MFloatArray()
            vArray = om.MFloatArray()
            for idx in range(0, vertexCount):
                uArray.append(layerTextureCoordinates[idx][0])
                vArray.append(1.0 - layerTextureCoordinates[idx][1])  ################################

            uvName = str("uv_{}".format(uvIdx))

            if 0 == idxNum:
                #print("Create temp uv set")
                cmds.polyUVSet(create=True, uvSet='tmpMap0')

            #print("Creating New UV Set {}".format(uvName))            
            cmds.polyUVSet(create=True, uvSet=uvName)

            mesh.setUVs(uArray, vArray)
            mesh.assignUVs(polyVerticesCount, faces1)

            if 0 == idxNum:
                cmds.polyUVSet(copy=True, nuv='tmpMap0')

            cmds.polyUVSet(copy=True, nuv=uvName)
            idxNum = idxNum + 1

        # Copy from "tmpMap0" to "map1"
        # Delete temp UV Set "tmpMap0"
        # Delete UV Set "uv_0"
        # Rename "map1" to "uv_0"
        if idxNum > 0:
            cmds.polyUVSet(copy=True, nuv='map1', uvSet='tmpMap0')
            cmds.polyUVSet(delete=True, uvSet='tmpMap0')
            cmds.polyUVSet(delete=True, uvSet='uv_0')
            cmds.polyUVSet(rename=True, newUVSet='uv_0', uvSet= 'map1')


    # Creates triangle mesh
    def _createMesh(self, nrmesh, vert, vertexData, vatrs, positions3, meshName, fileDirectory):

        indx = nrmesh.getIndexes(0)
        if None == indx:
            nrtools.logError("indexes == None")
            return False

        if vert.getVertexCount() < 3:
            nrtools.logError("TriangleMesh VertexCount < 3")
            return False


        faces = om.MIntArray()
        vertices = om.MPointArray()
        polyVerticesCount = om.MIntArray()
        #vertexNormals = om.MVectorArray()

        # Create list of faces
        triangles = indx.read()

        facesCount = int(indx.getIndexCount()/3)

        for idx in range(0, facesCount):
            p = struct.unpack_from("iii", triangles, 12*idx)
            faces.append(p[0])
            faces.append(p[1])
            faces.append(p[2])
            polyVerticesCount.append(3)


        vertexCount = len(positions3)
        for idx in range(0, vertexCount):
            vertices.append(om.MPoint(positions3[idx][0], positions3[idx][1], positions3[idx][2]))

        # Create new mesh
        mesh = om.MFnMesh()
        mesh.create(vertexCount, facesCount, vertices, polyVerticesCount, faces)

        # Set mesh name
        selectionList = om.MSelectionList()
        selectionList.add(mesh.name())
        dagPathToMesh = om.MDagPath()
        selectionList.getDagPath(0, dagPathToMesh)
        dagPathToMesh.pop()
        # print dagPathToMesh.fullPathName()
        # Set mesh name
        cmds.rename(dagPathToMesh.fullPathName(), meshName)

        #print("NAME={}".format(mesh.name()))

        # set attributes
        cmds.setAttr(mesh.name() + ".doubleSided", 1)


        # TexCoords
        if self.options.isTexCoordEnabled():
            if not self.options.texCoord.useExtraUV:
                self.createTexCoords(mesh, vert, vertexData, vatrs, polyVerticesCount, faces)
            else:
                self.createTexCoordsExtraUV(mesh, nrmesh, faces)


        # Assign normal vectors
        #self.assignNormals(mesh, vatrs, vert, vertexData, faces, options)


        # Assign material to mesh
        texList = nrtools.createTexturesList(nrmesh.getTextures(), fileDirectory)
        self._matCache.createAndAssignMaterial(mesh, texList)
        return True


    def _importMeshImpl(self, fileName):
        nrtools.logInfo("Loading: {}".format(fileName))

        nr = nrfile.NRFile()
        if not nr.parse(fileName):
            nrtools.logError("Ninja Ripper file parsing failed: {}".format(nr.getErrorString()))
            return False

        fileDirectory = os.path.dirname(os.path.abspath(fileName))

        for meshIdx in range(0, nr.getMeshCount()):
            nrmesh = nr.getMesh(meshIdx)

            if self.loadPostVs:
                if nrfile.ShaderStage.PreVs == nrmesh.getShaderStage():
                    continue
            else:
                if nrfile.ShaderStage.PreVs != nrmesh.getShaderStage():
                    continue

            vatrs = nrmesh.getVertexAttributes(0)
            if not vatrs:
                nrtools.logError("vertexAttribs == None")
                continue

            if self.loadPostVs:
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
            if self.loadPostVs:
                # PostVS
                positions3 = nrtools.createPos3FromPostVsAsList(self.ripDesc, self.options, vatrs, vert, vertexData)
            else:
                positions3 = nrtools.createPos3FromPreVsAsList(self.ripDesc, self.options, vatrs, vert, vertexData)

            if not positions3:
                nrtools.logError("positions3 == None")
                continue


            meshName = os.path.basename(fileName)
            meshName = os.path.splitext(meshName)[0]
            meshCreated = False

            if nrfile.PrimitiveTopology.TriangleList == nrmesh.getPrimitiveTopology():
                meshCreated = self._createMesh(nrmesh, vert, vertexData, vatrs, positions3, meshName, fileDirectory)
            else:
                # Create line/point mesh
                nrtools.logError("Import not realized for index topology={}".format(nrfile.topologyToStr(indx.getPrimitiveTopology())))

            if meshCreated:
                if nr.getFileSize() > self._maxNrSize:
                    self._maxNrSize = nr.getFileSize()
                    self._maxMeshName = meshName
                self.totalCreated = self.totalCreated + 1

        self.totalFilesCount = self.totalFilesCount + 1
        return True


    def importMesh(self, fileName):
        res = False
        try:
            res = self._importMeshImpl(fileName)
        except Exception as e:
            nrtools.logError("Import Exception: {}".format(str(e)))
        return res
