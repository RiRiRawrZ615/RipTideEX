import os
import sys
import struct

import nrfile
import nrtools
import nrimp
import nrripdesc


g_pymxsFound   = False
g_MaxPlusFound = False


# pymxs
try:
    from pymxs import runtime as rt
    g_pymxsFound = True
except Exception as e:
    print("pymxs not found")

# MaxPlus
try:
    import MaxPlus
    g_MaxPlusFound = True
except Exception as e:
    print("MaxPlus not found")


def isMaxPlusAvailable():
    return g_MaxPlusFound

def isPymxsAvailable():
    return g_pymxsFound


class kMaterialCreateType:
    Single      = 0
    MultiSubObj = 1


class kConvertMeshTo:
    NoConvert    = 0
    EditablePoly = 1


def matHash(texList):
    res = ""
    for texFile in texList:
        res = res + '__' + os.path.basename(texFile)
    #return hashlib.md5(res).hexdigest()
    return res


class MaterialManager_MaxPlus(object):
    def __init__(self, options_):
        self.options = options_
        self.loadedImgs = []
        self.failedImgs = []


    def __getMaterialFromLibrary(self, srcMatName):
        matlib = MaxPlus.MaterialLibrary.GetSceneMaterialLibrary()
        index = matlib.FindMaterialByName(str(srcMatName))
        if (index is None) or (index == -1):
            return None

        mat = matlib.GetMaterial(index)
        if mat is None :
            return None
        return MaxPlus.Mtl._CastFrom(mat) 


    def createMaterial(self, texList):
        if 0 == len(texList):
            return None

        texList1 = nrtools.createTexListForTexSlot(self.options, texList)

        matName = matHash(texList1)

        material = self.__getMaterialFromLibrary(matName)
        if material:
            #nrtools.logInfo("Using existing material")
            return material
        
        #writeLog("Create new material {:s}".format(matName))


        if self.options.materialCreateType == kMaterialCreateType.Single:
            # Single
            material = self.__createSingleMaterial(matName, texList1)
        elif self.options.materialCreateType == kMaterialCreateType.MultiSubObj:
            # MultiSub
            material = self.__createMultiSubMaterial(matName, texList1)

        if material:
            material.SetName(MaxPlus.WStr(matName))
            #mat_lib = MaxPlus.MaterialLibrary.GetSceneMaterialLibrary()
            #mat_lib.Add(material)

        return material


    def __createSingleMaterial(self, matName, texList):
        material = MaxPlus.Factory.CreateDefaultStdMat()
        #material.SetName(MaxPlus.WStr(matName))
        ########material.ShowTextureMap = True  ##########???????
        ########material.showInViewport = True
        idx = 0
        for texFile in texList:
            bitmapTex = self.__createBitmapTex(texFile)
            #########bitmapTex.ShowTextureMap = True   ##############????????
            #########bitmapTex.showInViewport = True
            if bitmapTex:
                materialSubMaps = MaxPlus.ISubMap._CastFrom(material)
                #############materialSubMaps.ShowTextureMap = True   ###################?????????
                #############materialSubMaps.showInViewport = True
                materialSubMaps.SetSubTexmap(1 + idx, bitmapTex)
                material.SetEnableMap(1 + idx, True)
                idx = idx + 1
        return material


    def __createMultiSubMaterial(self, matName, texList):
        material = MaxPlus.Factory.CreateDefaultMultiMtl()
        #material.SetName(MaxPlus.WStr(matName))
        material.SetNumSubMtls(len(texList))

        idx = 0
        for texFile in texList:
            subMat = material.GetSubMtl(idx)

            if not subMat:
                #writeLog("subMat==None")
                continue

            subMat.SetName(MaxPlus.WStr(matName + "_" + str(idx)))

            bitmapTex = self.__createBitmapTex(texFile)
            if not bitmapTex:
                #writeLog("bitmapTex==None")
                continue

            materialSubMaps = MaxPlus.ISubMap._CastFrom(subMat)
            if not materialSubMaps:
                #writeLog("materialSubMaps==None")
                continue

            materialSubMaps.SetSubTexmap(1, bitmapTex)
            #stdmaterial.SetEnableMap(1, True)

            idx = idx + 1
        return material


    def __createBitmapTex(self, fullpath):
        bitmapTex = None
        try:
            bitmapTex = MaxPlus.Factory.CreateDefaultBitmapTex()
            if bitmapTex:
                bitmapTex.SetMapName(fullpath)
                bitmapTex.ReloadBitmapAndUpdate()
                nrtools.logInfo(u"--> SUCCESSFULL load: {}".format(fullpath))
                self.loadedImgs.append(fullpath)
            else:
                nrtools.logError(u"--> FAILED to load: {}".format(fullpath))
                bitmapTex = None
                self.failedImgs.append(fullpath)
        except Exception as e:
            nrtools.logError(u"--> FAILED to load: {} Error: {}".format(fullpath, str(e)))
            bitmapTex = None
            self.failedImgs.append(fullpath)
        return bitmapTex


class Importer_MaxPlus(object):
    def __init__(self, options_):
        self.options = options_
        self.matMgr = MaterialManager_MaxPlus(options_)
        return


    def _createTexCoordsExtraUV(self, mesh, nrmesh, faces):
        indx1 = nrmesh.getIndexes(1)
        if not indx1:
            nrtools.logError("indexes1 == Null")
            return False

        facesCount1 = int(indx1.getIndexCount() / 3)
        if (facesCount1 != len(faces)):
            nrtools.logError("Different primitive count: {} != {}".format(len(faces), facesCount1))
            return False

        triangles1 = indx1.read()
        faces1 = []
        for idx in range(0, facesCount1):
            p = struct.unpack_from("iii", triangles1, 12*idx)
            faces1.append(p)

        vert1  = nrmesh.getVertexes(1)
        if not vert1:
            nrtools.logError("vert1 == Null")
            return False

        vatrs1 = nrmesh.getVertexAttributes(1)
        if not vatrs1:
            nrtools.logError("vatrs1 == Null")
            return False

        vertexData1 = vert1.read()
        if not vertexData1:
            nrtools.logError("vertexData1 == Null")
            return False

        #............
        texCoordAttrCompIdxList = nrtools.createTexCoordList(self.options, vatrs1)

        uvCnt = len(texCoordAttrCompIdxList)
        if 0 == uvCnt:
            return False


        tex_uvIdx = self.options.texCoord.uvIdx
        for uvIdx in range(0, uvCnt):
            tcAttrComp = texCoordAttrCompIdxList[uvIdx]

            layerTextureCoordinates = nrtools.unpackVertexComponentVaAsList(vert1, vertexData1, vatrs1, [tcAttrComp.u, tcAttrComp.v])
            if None == layerTextureCoordinates:
                #writeLog("UV coordinates not found for U:{:s}-V:{:s}".format(str(texScatterU), str(texScatterV)))
                continue
            
            if 0 == len(layerTextureCoordinates):
                #writeLog("No texture coordinates")
                continue
            if len(layerTextureCoordinates[0]) < 2:
                #writeLog("UV components < 2")
                continue


            uvwList = []
            for tctc in layerTextureCoordinates:
                uvw = MaxPlus.Point3(float(tctc[0]), 1.0 - float(tctc[1]), 0.0)
                uvwList.append(uvw)

            # Set additional UV in custom map
            customMap = mesh.GetCustomMap(1 + uvIdx)
            if customMap:
                customMap.SetNumTextureVertices(len(uvwList))
                for idx in range(0, len(uvwList)):
                    customMap.SetTextureVertex(idx, uvwList[idx])
                for idx in range(0, len(faces1)):
                    customMap.SetTextureFace(idx, faces1[idx][0], faces1[idx][1], faces1[idx][2])

            if tex_uvIdx == uvIdx:
                mesh.DefaultMap.SetNumTextureVertices(len(uvwList))
                for idx in range(0, len(uvwList)):
                    mesh.DefaultMap.SetTextureVertex(idx, uvwList[idx])   # 1+idx -> ERRROR   VALID: 0-N
                for idx in range(0, len(faces1)):
                    mesh.DefaultMap.SetTextureFace(idx, faces1[idx][0], faces1[idx][1], faces1[idx][2])

        return True


    def _createTexCoords(self, mesh, vert, vertexData, vatrs, faces):
        texCoordAttrCompIdxList = nrtools.createTexCoordList(self.options, vatrs)

        uvCnt = len(texCoordAttrCompIdxList)
        if 0 == uvCnt:
            return False

        tex_uvIdx = self.options.texCoord.uvIdx
        for uvIdx in range(0, uvCnt):
            tcAttrComp = texCoordAttrCompIdxList[uvIdx]

            layerTextureCoordinates = nrtools.unpackVertexComponentVaAsList(vert, vertexData, vatrs, [tcAttrComp.u, tcAttrComp.v])
            if None == layerTextureCoordinates:
                #writeLog("UV coordinates not found for U:{:s}-V:{:s}".format(str(texScatterU), str(texScatterV)))
                continue
            
            if 0 == len(layerTextureCoordinates):
                #writeLog("No texture coordinates")
                continue
            if len(layerTextureCoordinates[0]) < 2:
                #writeLog("UV components < 2")
                continue

            uvwList = []
            for tctc in layerTextureCoordinates:
                uvw = MaxPlus.Point3(float(tctc[0]), 1.0 - float(tctc[1]), 0.0)
                uvwList.append(uvw)

            # Set additional UV in custom map
            customMap = mesh.GetCustomMap(1 + uvIdx)
            if customMap:
                customMap.SetNumTextureVertices(len(uvwList))
                for idx in range(0, len(uvwList)):
                    customMap.SetTextureVertex(idx, uvwList[idx])
                for idx in range(0, len(faces)):
                    customMap.SetTextureFace(idx, faces[idx][0], faces[idx][1], faces[idx][2])

            if tex_uvIdx == uvIdx:
                mesh.DefaultMap.SetNumTextureVertices(len(uvwList))
                for idx in range(0, len(uvwList)):
                    mesh.DefaultMap.SetTextureVertex(idx, uvwList[idx])   # 1+idx -> ERRROR   VALID: 0-N
                for idx in range(0, len(faces)):
                    mesh.DefaultMap.SetTextureFace(idx, faces[idx][0], faces[idx][1], faces[idx][2])

        return True


    def createMesh(self, nrmesh, vert, vertexData, vatrs, positions3, meshName, texList):
        indx = nrmesh.getIndexes(0)
        if not indx:
            nrtools.logError("indexes == Null")
            return False


        geom = MaxPlus.Factory.CreateGeomObject(MaxPlus.ClassIds.TriMeshGeometry)
        tri = MaxPlus.TriObject._CastFrom(geom)

        node = MaxPlus.Factory.CreateNode(tri)
        node.SetName(meshName)

        mesh = tri.GetMesh()

        mesh.SetNumVerts(len(positions3))
        #pointList = []
        for idx in range(0, len(positions3)):
            pnt = MaxPlus.Point3(float(positions3[idx][0]), float(positions3[idx][1]), float(positions3[idx][2]))
            #pointList.append(pnt)
            mesh.SetVert(idx, pnt)


        triangles = indx.read()
        faces = []
        mesh.SetNumFaces(int(indx.getIndexCount()/3))
        for idx in range(0, int(indx.getIndexCount()/3) ):
            p = struct.unpack_from("iii", triangles, 12*idx)
            #f = MaxPlus.Point3(1 + p[0], 1 + p[1], 1 + p[2])
            faces.append(p)
            mesh.GetFace(idx).SetVerts(p[0], p[1], p[2])

        mesh.AutoSmooth(30, False)

        if self.options.isTexCoordEnabled():
            if not self.options.texCoord.useExtraUV:
                self._createTexCoords(mesh, vert, vertexData, vatrs, faces)
            else:
                self._createTexCoordsExtraUV(mesh, nrmesh, faces)


            # Create material if textures presented
            material = self.matMgr.createMaterial(texList)
            if material:
                node.Material = material
                # Show Shaded Material in Viewport
                MaxPlus.Core.EvalMAXScript('showTextureMap $' + node.Name + '.material  true') 


        #mod = MaxPlus.Factory.CreateObjectModifier(MaxPlus.ClassIds.Edit_Mesh)
        ##mod = MaxPlus.Factory.CreateObjectModifier(MaxPlus.ClassIds.Edit_Patch)  
        #node.AddModifier(mod)
        #node.Collapse(True)
        #node.Convert(MaxPlus.ClassIds.PolyMeshObject)

        if self.options.convertMeshTo == kConvertMeshTo.EditablePoly:
            mod = MaxPlus.Factory.CreateObjectModifier(MaxPlus.ClassIds.Edit_Patch)  
            node.AddModifier(mod)
            node.Collapse(True)
            node.Convert(MaxPlus.ClassIds.PolyMeshObject)


        mesh.InvalidateGeomCache()
        mesh.InvalidateTopologyCache()

        return True


#########################################################################


class MaterialManager_pymxs(object):    
    def __init__(self, options_):
        self.options = options_
        self.loadedImgs = []
        self.failedImgs = []


    def __isMaterialExist(self, matName):
        for mat in rt.sceneMaterials:
            if mat.name == matName:
                return mat
        return None


    def createMaterial(self, texList):
        if 0 == len(texList):
            return None

        texList1 = nrtools.createTexListForTexSlot(self.options, texList)

        matName = matHash(texList1)

        material = self.__isMaterialExist(matName)
        if material:
            return material

        if self.options.materialCreateType == kMaterialCreateType.Single:
            # Single
            material = self.__createSingleMaterial(matName, texList1)
        elif self.options.materialCreateType == kMaterialCreateType.MultiSubObj:
            # MultiSub
            material = self.__createMultiSubMaterial(matName, texList1)
        return material


    def __createBitmap(self, fullpath):
        bitmap = None
        try:
            bitmap = rt.openBitMap(fullpath)
            if bitmap:
                nrtools.logInfo(u"--> SUCCESSFULL load: {}".format(fullpath))
                self.loadedImgs.append(fullpath)
            else:
                nrtools.logError(u"--> FAILED to load: {}".format(fullpath))
                self.failedImgs.append(fullpath)
        except Exception as e:
            nrtools.logError(u"--> FAILED to load: {} Error: {}".format(fullpath, str(e)))
            bitmap = None
            self.failedImgs.append(fullpath)
        return bitmap


    def __createSingleMaterial(self, matName, texList):
        idx = 0
        #material = rt.StandardMaterial(name=matName)
        material = rt.PhysicalMaterial(name=matName)
        rt.showTextureMap(material, True)
        for texFile in texList:
            bitmap = self.__createBitmap(texFile)
            if bitmap:
                bmt = rt.bitmapTex()
                bmt.bitmap = bitmap
                rt.SetSubTexmap(material, 2 + idx, bmt)  # Set BASE COLOR MAP
            idx = idx + 1
        return material


    def __createMultiSubMaterial(self, matName, texList):
        idx = 0
        material = rt.Multimaterial(name=matName, numsubs=len(texList))
        for texFile in texList:
            subMat = rt.getSubMtl(material, 1 + idx)
            bitmap = self.__createBitmap(texFile)
            if bitmap:
                bmt = rt.bitmapTex()
                bmt.bitmap = bitmap
                rt.SetSubTexmap(subMat, 2, bmt)  # Set BASE COLOR MAP
            idx = idx + 1
        return material


class Importer_pymxs(object):
    def __init__(self, options_):
        self.options = options_
        self.matMgr = MaterialManager_pymxs(options_)
        return


    def _createTexCoords(self, mesh, vert, vertexData, vatrs, faces):
        texCoordAttrCompIdxList = nrtools.createTexCoordList(self.options, vatrs)

        uvCnt = len(texCoordAttrCompIdxList)
        if 0 == uvCnt:
            #writeLog("Texture coords list is empty")
            return

        tex_uvIdx = self.options.texCoord.uvIdx
        rt.meshop.setNumMaps(mesh, 1 + uvCnt)
        for uvIdx in range(0, uvCnt):
            tcAttrComp = texCoordAttrCompIdxList[uvIdx]

            layerTextureCoordinates = nrtools.unpackVertexComponentVaAsList(vert, vertexData, vatrs, [tcAttrComp.u, tcAttrComp.v])
            if None == layerTextureCoordinates:
                #writeLog("UV coordinates not found for U:{:s}-V:{:s}".format(str(texScatterU), str(texScatterV)))
                continue
            
            if 0 == len(layerTextureCoordinates):
                #writeLog("No texture coordinates")
                continue
            if len(layerTextureCoordinates[0]) < 2:
                #writeLog("UV components < 2")
                continue

            uvwList = []

            for tctc in layerTextureCoordinates:
                uvw = rt.Point3(float(tctc[0]), 1.0 - float(tctc[1]), 0.0)
                uvwList.append(uvw)

            mapChannel = 1 + uvIdx
            rt.meshop.setMapSupport(mesh, mapChannel, True)

            # A 3ds Max mapping channel has its own vertex array AND face-index
            # array. The old pymxs port only populated map vertices, leaving
            # custom channels with implicit/incorrect face topology.
            #
            # Channel 1 is the Default Texture Mapping channel and must use the
            # TVert/TVFace API (setNumMapFaces is unsafe for channels 0/1).
            if mapChannel == 1:
                rt.buildTVFaces(mesh, False)
                rt.meshop.setNumTVerts(mesh, len(uvwList))
                for idx in range(0, len(uvwList)):
                    rt.setTVert(mesh, 1 + idx, uvwList[idx])
                for idx in range(0, len(faces)):
                    rt.setTVFace(mesh, 1 + idx, faces[idx])
            else:
                rt.meshop.setNumMapVerts(mesh, mapChannel, len(uvwList))
                rt.meshop.setNumMapFaces(mesh, mapChannel, len(faces))
                for idx in range(0, len(uvwList)):
                    rt.meshop.setMapVert(mesh, mapChannel, 1 + idx, uvwList[idx])
                for idx in range(0, len(faces)):
                    rt.meshop.setMapFace(mesh, mapChannel, 1 + idx, faces[idx])

            # Preserve the original importer behaviour: the UV set selected by
            # Texture Slot is also copied to 3ds Max's default texture channel.
            if uvIdx == tex_uvIdx and mapChannel != 1:
                rt.buildTVFaces(mesh, False)
                rt.meshop.setNumTVerts(mesh, len(uvwList))
                for idx in range(0, len(uvwList)):
                    rt.setTVert(mesh, 1 + idx, uvwList[idx])
                for idx in range(0, len(faces)):
                    rt.setTVFace(mesh, 1 + idx, faces[idx])


    def _createTexCoordsExtraUV(self, mesh, nrmesh, faces):
        indx1 = nrmesh.getIndexes(1)
        if not indx1:
            nrtools.logError("indexes1 == Null")
            return False

        faceCount1 = int(indx1.getIndexCount()/3)
        if (faceCount1 != len(faces)):
            nrtools.logError("Different primitive count: {} != {}".format(len(faces), faceCount1))
            return False


        # Indexes started from 1 ?!
        triangles1 = indx1.read()
        faces1 = []
        for idx in range(0, faceCount1):
            p = struct.unpack_from("iii", triangles1, 12*idx)
            f = rt.Point3(1 + p[0], 1 + p[1], 1 + p[2])
            faces1.append(f)


        vert1  = nrmesh.getVertexes(1)
        if not vert1:
            nrtools.logError("vert1 == Null")
            return False

        vatrs1 = nrmesh.getVertexAttributes(1)
        if not vatrs1:
            nrtools.logError("vatrs1 == Null")
            return False

        vertexData1 = vert1.read()
        if not vertexData1:
            nrtools.logError("vertexData1 == Null")
            return False

        texCoordAttrCompIdxList = nrtools.createTexCoordList(self.options, vatrs1)

        uvCnt = len(texCoordAttrCompIdxList)
        if 0 == uvCnt:
            return False

        tex_uvIdx = self.options.texCoord.uvIdx
        rt.meshop.setNumMaps(mesh, 1 + uvCnt)
        for uvIdx in range(0, uvCnt):
            tcAttrComp = texCoordAttrCompIdxList[uvIdx]

            layerTextureCoordinates = nrtools.unpackVertexComponentVaAsList(vert1, vertexData1, vatrs1, [tcAttrComp.u, tcAttrComp.v])
            if None == layerTextureCoordinates:
                #writeLog("UV coordinates not found for U:{:s}-V:{:s}".format(str(texScatterU), str(texScatterV)))
                continue
            
            if 0 == len(layerTextureCoordinates):
                #writeLog("No texture coordinates")
                continue
            if len(layerTextureCoordinates[0]) < 2:
                #writeLog("UV components < 2")
                continue


            uvwList = []
            for tctc in layerTextureCoordinates:
                uvw = rt.Point3(float(tctc[0]), 1.0 - float(tctc[1]), 0.0)
                uvwList.append(uvw)


            mapChannel = 1 + uvIdx
            rt.meshop.setMapSupport(mesh, mapChannel, True)

            # World-space geometry and local-space texcoords can use completely
            # different vertex/index domains. Therefore each mapping channel
            # must use the LOCAL index buffer (faces1) as its map-face topology,
            # matching the Blender importer and the legacy MaxPlus path.
            #
            # Channel 1 is the Default Texture Mapping channel and must use the
            # TVert/TVFace API (setNumMapFaces is unsafe for channels 0/1).
            if mapChannel == 1:
                rt.buildTVFaces(mesh, False)
                rt.meshop.setNumTVerts(mesh, len(uvwList))
                for idx in range(0, len(uvwList)):
                    rt.setTVert(mesh, 1 + idx, uvwList[idx])
                for idx in range(0, len(faces1)):
                    rt.setTVFace(mesh, 1 + idx, faces1[idx])
            else:
                rt.meshop.setNumMapVerts(mesh, mapChannel, len(uvwList))
                rt.meshop.setNumMapFaces(mesh, mapChannel, len(faces1))
                for idx in range(0, len(uvwList)):
                    rt.meshop.setMapVert(mesh, mapChannel, 1 + idx, uvwList[idx])
                for idx in range(0, len(faces1)):
                    rt.meshop.setMapFace(mesh, mapChannel, 1 + idx, faces1[idx])

            # Preserve the original importer behaviour: the UV set selected by
            # Texture Slot is also copied to 3ds Max's default texture channel.
            if uvIdx == tex_uvIdx and mapChannel != 1:
                rt.buildTVFaces(mesh, False)
                rt.meshop.setNumTVerts(mesh, len(uvwList))
                for idx in range(0, len(uvwList)):
                    rt.setTVert(mesh, 1 + idx, uvwList[idx])
                for idx in range(0, len(faces1)):
                    rt.setTVFace(mesh, 1 + idx, faces1[idx])

        return True


    def createRTMesh(self, meshName, pointList, faces1, material1):
        mesh = None
        if material1:
            mesh = rt.mesh(name=meshName, vertices=pointList, faces=faces1, material=material1)
        else:
            mesh = rt.mesh(name=meshName, vertices=pointList, faces=faces1)
        return mesh


    def createMesh(self, nrmesh, vert, vertexData, vatrs, positions3, meshName, texList):
        indx = nrmesh.getIndexes(0)
        if not indx:
            nrtools.logError("indexes == Null")
            return False

        pointList = []
        for idx in range(0, len(positions3)):
            pnt = rt.Point3(float(positions3[idx][0]), float(positions3[idx][1]), float(positions3[idx][2]))
            pointList.append(pnt)

        # Indexes started from 1 ?!
        triangles = indx.read()
        faces1 = []
        for idx in range(0, int(indx.getIndexCount()/3) ):
            p = struct.unpack_from("iii", triangles, 12*idx)
            f = rt.Point3(1 + p[0], 1 + p[1], 1 + p[2])
            faces1.append(f)


        # Create material from textures
        material1 = None
        if self.options.isTextureLoadingEnabled():
            material1 = self.matMgr.createMaterial(texList)

        mesh = self.createRTMesh(meshName, pointList, faces1, material1)

        if self.options.isTexCoordEnabled():
            if not self.options.texCoord.useExtraUV:
                self._createTexCoords(mesh, vert, vertexData, vatrs, faces1)
            else:
                # Extra UV
                self._createTexCoordsExtraUV(mesh, nrmesh, faces1)

        rt.update(mesh)
        return True


#########################################################################


class MaxImporter(object):
    def __init__(self, loadPostVs_, options_):
        self.loadPostVs = loadPostVs_
        self.options = options_

        self.totalFilesCount = 0
        self.totalCreated = 0

        self.imp_MaxPlus = Importer_MaxPlus(options_)
        self.imp_pymxs   = Importer_pymxs(options_)

        self.ripDesc = nrripdesc.RipDescription()

        self._maxNrSize = 0
        self._maxMeshName = ''


    def printInfo(self):
        nrtools.logInfo("Parsed files count={}".format(self.totalFilesCount))
        nrtools.logInfo("Created meshes count={}".format(self.totalCreated))
        nrtools.logInfo("Largest NR-file: {}. FileSize={}".format(self._maxMeshName, self._maxNrSize))


    def _importTriangleMesh(self, nrmesh, vert, vertexData, vatrs, positions3, meshName, texList):
        # Create mesh pymxs/MaxPlus
        meshCreated = False
        if isMaxPlusAvailable():
            meshCreated = self.imp_MaxPlus.createMesh(nrmesh, vert, vertexData, vatrs, positions3, meshName, texList)
        elif isPymxsAvailable():
            meshCreated = self.imp_pymxs.createMesh(nrmesh, vert, vertexData, vatrs, positions3, meshName, texList)
        else:
            nrtools.logError("Import API Not Found pymxs/MaxPlus")

        return meshCreated


    def _importMeshImpl(self, fileName):
        nrtools.logInfo(u"Loading: {}".format(fileName))

        nr = nrfile.NRFile()
        if not nr.parse(fileName):
            nrtools.logError("Ninja Ripper file parsing failed: {}".format(nr.getErrorString()))
            return False

        fileDirectory = os.path.dirname(os.path.abspath(fileName))

        skipPrinted = False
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
                nrtools.logError("vatrs == None")
                continue

            if self.loadPostVs:
                # PostVS attribute with idx==0 is always POSITION with four components (homogeneous coordinates xyzw)
                if vatrs.getAttr(0).compCount != 4:
                    nrtools.logError("Post vs position not 4 component")
                    continue

            vert = nrmesh.getVertexes(0)
            if not vert:
                nrtools.logError("vert == None")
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
            texList = nrtools.createTexturesList(nrmesh.getTextures(), fileDirectory)

            if nrfile.PrimitiveTopology.TriangleList == nrmesh.getPrimitiveTopology():
                meshCreated = self._importTriangleMesh(nrmesh, vert, vertexData, vatrs, positions3, meshName, texList)
            else:
                # Create line/point mesh
                nrtools.logError("Import not realized for primitive topology={}".format(nrfile.topologyToStr(indx.getPrimitiveTopology())))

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
            nrtools.logError("_importMeshImpl() exception: {}".format(str(e)))
        return res
