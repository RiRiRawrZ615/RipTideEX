
g_versionStr = 'VersionNotSet'

import sys
sys.dont_write_bytecode = True

import os
import platform

import maya.OpenMayaUI as omui

import nrqtgui
import nrmayaimp
import nrtools
import nrripdesc



try:
    from shiboken6 import wrapInstance
except Exception as e:
    try:
        from shiboken2 import wrapInstance
    except Exception as e:
        try:
            from shiboken import wrapInstance
        except Exception as e:
            print('shiboken6/shiboken2/shiboken: Not found')
            exit()


try:
    from PySide6.QtWidgets import *
    from PySide6.QtCore    import *
    from PySide6.QtGui     import *
except Exception as e:
    try:
        from PySide2.QtWidgets import *
        from PySide2.QtCore    import *
        from PySide2.QtGui     import *
    except Exception as e:
        try:
            from PySide.QtCore import *
            from PySide.QtGui  import *
        except Exception as e:
            print('PySide6/PySide2/PySide: Not found')
            exit()



# Python 3 compatibility
if platform.python_version_tuple()[0] == '3':
    long = int


def __getMainMayaWindow():
    main_window_ptr = omui.MQtUtil.mainWindow()
    return wrapInstance(long(main_window_ptr), QWidget)


def __closeImpl(wndName):
    for child_window in __getMainMayaWindow().children():
        if hasattr(child_window, 'windowTitle'):
            if child_window.windowTitle() == wndName:
                child_window.close()
                child_window.deleteLater()


def closeExistingWindows():
    # TODO: Hardcoded title string
    WINDOW_NAME0 = "Ninja Ripper 2 World Space Import  {}".format(g_versionStr)
    WINDOW_NAME1 = "Ninja Ripper 2 Local Space Import  {}".format(g_versionStr)
    __closeImpl(WINDOW_NAME0)
    __closeImpl(WINDOW_NAME1)


class ImportLoop(object):
    def importMeshes(self, loadPostVs, fileNamesList, options):
        importer = nrmayaimp.MayaImporter(loadPostVs, options)

        # Load rip description info
        descFile = nrripdesc.getRipDescFileNameFromPathList(fileNamesList)
        if not importer.ripDesc.load(descFile):
            nrtools.logError("RipDescription loading failed: {}".format(descFile))

        for fileName in fileNamesList:
            importer.importMesh(fileName)

        importer.printInfo()
        return


class ExtraGuiLayout(object):
    def __init__(self):
        return

    def getOptions(self, options):
        return

    def createExtraGui(self, mainLayout):
        return


def __mainImport(postVs):
    closeExistingWindows()

    dlg = None

    guiOptions = nrqtgui.GuiOptions()
    guiOptions.versionStr = g_versionStr
    guiOptions.extraLayout = ExtraGuiLayout()
    guiOptions.loadNormalVectors = True

    mainWindow = __getMainMayaWindow()
    importLoop = ImportLoop()

    if postVs:
        dlg = nrqtgui.PostVsImportGui(mainWindow, importLoop, guiOptions)
    else:
        dlg = nrqtgui.PreVsImportGui(mainWindow, importLoop, guiOptions)

    dlg.show()


def importWorld():
    __mainImport(True)


def importLocal():
    __mainImport(False)


def setVersionString(s):
    global g_versionStr
    g_versionStr = s
