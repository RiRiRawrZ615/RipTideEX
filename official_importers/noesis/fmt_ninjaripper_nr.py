##############################
# Noesis importer
##############################

g_dumpOptions = True

from inc_noesis import *

import noesis
import rapi
import os
import hashlib
import json
import sys
import glob


# Add addon dir to system modules directory
scriptDir = os.path.dirname(__file__) + '/import_nr/'
sys.path.append(scriptDir) if scriptDir not in sys.path else sys.path


import nrfile
import nrtools
import nrdump
import nrimp
import nrnoeimp
import nrripdesc


def isNoeWinAvailable():
    res = False
    try:
        import noewin
        res = True
    except Exception as e:
        res = False
    return res


def registerNoesisTypes():
    noesis.logPopup()
    
    noesis.setDataViewerSetting("Hidden items in shellview", "1")

    handle = noesis.register("NinjaRipper 2", ".nr")
    noesis.setHandlerTypeCheck(handle, nrCheckType)
    noesis.setHandlerLoadModel(handle, nrLoadModel)

    if isNoeWinAvailable():
        import nrnoegui
        handle = noesis.registerTool("&Ninja Ripper 2 World Space Import", nrnoegui.postVsImportGuiMethod)
        handle = noesis.registerTool("&Ninja Ripper 2 Local Space Import", nrnoegui.preVsImportGuiMethod)
    return 1


def nrCheckType(data):
    if len(data) < 8:
        return 0

    bs = NoeBitStream(data)
    if bs.readUInt() != nrfile.getNrMagic():
        return 0

    return 1


def nrLoadModel(data, mdlList):
    ctx = rapi.rpgCreateContext()

    fileName = rapi.getInputName()

    # Global options
    options = nrnoeimp.getOptions()

    if isNoeWinAvailable():
        import nrnoegui
        if options.noeWnd:
            nrnoegui.getOptionsFromGui(options.noeWnd, options)

    options.fileName = fileName

    importer = nrnoeimp.NoesisImporter()

    # Load rip description info
    descFile = nrripdesc.getRipDescFileNameFromFileName(fileName)
    if not importer.ripDesc.load(descFile):
        nrtools.logError("RipDescription loading failed: {}".format(descFile))

    global g_dumpOptions
    
    if nrnoeimp.ImportType.PostVs == options.importType:
        print("PostVs import")
        if g_dumpOptions:
            options.dump(True)
        importer.importMesh(True,  fileName, options, mdlList)
        
    elif nrnoeimp.ImportType.PreVs == options.importType:
        print("PreVs import")
        if g_dumpOptions:
            options.dump(False)
        importer.importMesh(False, fileName, options, mdlList)

    return 1
