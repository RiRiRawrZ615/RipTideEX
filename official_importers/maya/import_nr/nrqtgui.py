
import os
import sys


import nrtools
import nrimp
import nrfile


# GUI extra layout class
class GuiOptions(object):
    def __init__(self):
        self.versionStr = None
        self.extraLayout = None
        self.loadNormalVectors = False
        self.groupMeshesCheckbox = False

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


# Add SystemMenu+Close Button+Remove Help Hint
# Maya2025 don't add Close button
def createWindowFlagsForGui(wndFlags):
    origFlags = wndFlags
    try:
        wndFlags = wndFlags & ~Qt.WindowContextHelpButtonHint
        wndFlags = wndFlags | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint
    except Exception as e:
        try:
            wndFlags = wndFlags & ~Qt.WindowType.WindowContextHelpButtonHint
            wndFlags = wndFlags | Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowCloseButtonHint
        except Exception as e:
            wndFlags = origFlags

    return wndFlags


class TexcoordLoadBase(object):
    def __init__(self):
        self.textureSlotSpinBox = None
        self.loadExtraUvData = None
        return

    def getOptionsBase(self, options):
        options.texCoord.textureSlotIdx = self.textureSlotSpinBox.value()
        options.texCoord.useExtraUV = self.loadExtraUvData.isChecked()

    def drawGui(self, mainLayout):
        # Texture Slot
        horLayout = QHBoxLayout()
        horLayout.addWidget(QLabel("Texture Slot"))
        self.textureSlotSpinBox = QSpinBox()
        self.textureSlotSpinBox.setRange(0, 64)
        self.textureSlotSpinBox.setValue(0)
        horLayout.addWidget(self.textureSlotSpinBox)
        horLayout.addStretch()
        mainLayout.addLayout(horLayout)
        horLayout.addStretch()

        # loadExtraUvData
        horLayout = QHBoxLayout()
        self.loadExtraUvData = QCheckBox('Get Extra TexCoords')
        horLayout.addWidget(self.loadExtraUvData)
        mainLayout.addLayout(horLayout)


# UV-attribute idx
#  U-component idx
#  V-component idx
class TexcoordLoadAttribIndex(QWidget, TexcoordLoadBase):
    def __init__(self, parent=None):
        super(TexcoordLoadAttribIndex, self).__init__(parent)

        mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()
        # UV-Attribute index
        gridLayout = QGridLayout()
        gridLayout.addWidget(QLabel("UV-Attribute Index"), 0, 0)
        self.uvAttrIndexSpinBox = QSpinBox()
        self.uvAttrIndexSpinBox.setRange(0, 64)
        self.uvAttrIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.uvAttrIndexSpinBox, 0, 1)

        # U-component index
        gridLayout.addWidget(QLabel("U/V-Component Index"), 1, 0)
        self.uCompIndexSpinBox = QSpinBox()
        self.uCompIndexSpinBox.setRange(0, 3)
        self.uCompIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.uCompIndexSpinBox, 1, 1)
        # V-component index
        self.vCompIndexSpinBox = QSpinBox()
        self.vCompIndexSpinBox.setRange(0, 3)
        self.vCompIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.vCompIndexSpinBox, 1, 2)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()
        mainLayout.addLayout(horLayout)
        mainLayout.addStretch()

        self.drawGui(mainLayout)


    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.AttrComp
        options.texCoord.uAttrComp = nrimp.AttrComp(self.uvAttrIndexSpinBox.value(), self.uCompIndexSpinBox.value())
        options.texCoord.vAttrComp = nrimp.AttrComp(self.uvAttrIndexSpinBox.value(), self.vCompIndexSpinBox.value())
        self.getOptionsBase(options)


# U-attribute idx/U-component idx
# V-attribute idx/V-component idx
class TexcoordLoadAttribCompIndex(QWidget, TexcoordLoadBase):
    def __init__(self, parent=None):
        super(TexcoordLoadAttribCompIndex, self).__init__(parent)
        mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()

        gridLayout = QGridLayout()
        # U-attribute index
        gridLayout.addWidget(QLabel("U-Attribute/Component Index"), 0, 0)
        self.uAttrIndexSpinBox = QSpinBox()
        self.uAttrIndexSpinBox.setRange(0, 64)
        self.uAttrIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.uAttrIndexSpinBox, 0, 1)
        # U-component index
        self.uCompIndexSpinBox = QSpinBox()
        self.uCompIndexSpinBox.setRange(0, 3)
        self.uCompIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.uCompIndexSpinBox, 0, 2)

        # V-attribute index
        gridLayout.addWidget(QLabel("V-Attribute/Component Index"), 1, 0)
        self.vAttrIndexSpinBox = QSpinBox()
        self.vAttrIndexSpinBox.setRange(0, 64)
        self.vAttrIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.vAttrIndexSpinBox, 1, 1)
        # V-component index
        self.vCompIndexSpinBox = QSpinBox()
        self.vCompIndexSpinBox.setRange(0, 3)
        self.vCompIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.vCompIndexSpinBox, 1, 2)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()

        mainLayout.addLayout(horLayout)
        mainLayout.addStretch()

        self.drawGui(mainLayout)


    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.AttrComp
        options.texCoord.uAttrComp = nrimp.AttrComp(self.uAttrIndexSpinBox.value(), self.uCompIndexSpinBox.value())
        options.texCoord.vAttrComp = nrimp.AttrComp(self.vAttrIndexSpinBox.value(), self.vCompIndexSpinBox.value())
        self.getOptionsBase(options)


class TexcoordLoadAttribName(QWidget, TexcoordLoadBase):
    def __init__(self, parent=None):
        super(TexcoordLoadAttribName, self).__init__(parent)
        mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()
        horLayout.addWidget(QLabel("Attribute Name"))
        self.attribName  = QLineEdit("TEXCOORD")
        horLayout.addWidget(self.attribName)
        horLayout.addStretch()
        mainLayout.addLayout(horLayout)


        horLayout = QHBoxLayout()
        gridLayout = QGridLayout()
        # U-coord index
        gridLayout.addWidget(QLabel("U/V-Component Index"), 0, 0)
        self.uCompIndexSpinBox = QSpinBox()
        self.uCompIndexSpinBox.setRange(0, 3)
        self.uCompIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.uCompIndexSpinBox, 0, 1)

        # V-coord index
        self.vCompIndexSpinBox = QSpinBox()
        self.vCompIndexSpinBox.setRange(0, 3)
        self.vCompIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.vCompIndexSpinBox, 0, 2)


        # UV-Index
        gridLayout.addWidget(QLabel("UV Map Index"), 1, 0)
        self.uvIndexSpinBox = QSpinBox()
        self.uvIndexSpinBox.setRange(0, 64)
        self.uvIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.uvIndexSpinBox, 1, 1)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()
        mainLayout.addLayout(horLayout)

        mainLayout.addStretch()

        self.drawGui(mainLayout)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.AttrName
        options.texCoord.attrName = self.attribName.text()
        options.texCoord.uvIdx    = self.uvIndexSpinBox.value()
        options.texCoord.uAttrComp = nrimp.AttrComp(0, self.uCompIndexSpinBox.value())
        options.texCoord.vAttrComp = nrimp.AttrComp(0, self.vCompIndexSpinBox.value())
        self.getOptionsBase(options)


class TexcoordLoadAuto(QWidget, TexcoordLoadBase):
    def __init__(self, parent=None):
        super(TexcoordLoadAuto, self).__init__(parent)
        mainLayout = QVBoxLayout(self)
        self.drawGui(mainLayout)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.Auto
        self.getOptionsBase(options)


class TexcoordLoadDisabled(QWidget):
    def __init__(self, parent=None):
        super(TexcoordLoadDisabled, self).__init__(parent)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.Disabled


class PositionPostVsLoadMatrixFromLog(QWidget):
    def __init__(self, parent=None):
        super(PositionPostVsLoadMatrixFromLog, self).__init__(parent)
        self.mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()
        #horLayout.addWidget(QLabel("Matrix"))
        self.matrixLineEdit = QLineEdit("[[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0],[0, 0, 0, 1]]")
        horLayout.addWidget(self.matrixLineEdit)
        self.mainLayout.addLayout(horLayout)

        horLayout = QHBoxLayout()
        self.transposeCheckBox = QCheckBox("Transpose")
        horLayout.addWidget(self.transposeCheckBox)
        horLayout.addStretch()
        self.mainLayout.addLayout(horLayout)

    def getOptions(self, options):
        projMat = nrtools.stringToMat44(self.matrixLineEdit.text())
        if self.transposeCheckBox.isChecked():
            projMat = nrtools.transposeMat(projMat)

        options.posPostVs.transformMode = nrimp.PositionTransformMode.Matrix
        options.posPostVs.projMat = projMat
        return


class PositionPostVsLoadReprojFull(QWidget):
    def __init__(self, parent=None):
        super(PositionPostVsLoadReprojFull, self).__init__(parent)
        self.mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()
        gridLayout = QGridLayout()
        # FOV
        gridLayout.addWidget(QLabel("FOV_Y"), 0, 0)
        self.fovSpinBox = QDoubleSpinBox()
        self.fovSpinBox.setRange(1, 360)
        self.fovSpinBox.setValue(45)
        self.fovSpinBox.setSingleStep(0.1)
        self.fovSpinBox.setDecimals(2)
        gridLayout.addWidget(self.fovSpinBox, 0, 1)

        # Space
        gridLayout.setRowStretch(1, 1)

        # Screen width
        gridLayout.addWidget(QLabel("Screen Width"), 2, 0)
        self.screenWidth = QSpinBox()
        self.screenWidth.setRange(1, 10000)
        self.screenWidth.setValue(1024)
        gridLayout.addWidget(self.screenWidth, 2, 1)

        # Screen height
        gridLayout.addWidget(QLabel("Screen Height"), 3, 0)
        self.screenHeight = QSpinBox()
        self.screenHeight.setRange(1, 10000)
        self.screenHeight.setValue(768)
        gridLayout.addWidget(self.screenHeight, 3, 1)

        # Space
        gridLayout.setRowStretch(4, 1)

        # Near distance
        gridLayout.addWidget(QLabel("Near"), 5, 0)
        self.nearDist = QDoubleSpinBox()
        self.nearDist.setRange(0.001, 10000)
        self.nearDist.setValue(0.01)
        self.nearDist.setSingleStep(0.01)
        gridLayout.addWidget(self.nearDist, 5, 1)

        # Far distance
        gridLayout.addWidget(QLabel("Far"), 6, 0)
        self.farDist = QSpinBox()
        self.farDist.setRange(1, 1000000)
        self.farDist.setValue(1000)
        gridLayout.addWidget(self.farDist, 6, 1)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()
        self.mainLayout.addLayout(horLayout)

        horLayout = QHBoxLayout()
        self.usePerspMatFovRH = QCheckBox("Flip Geometry")
        horLayout.addWidget(self.usePerspMatFovRH)
        horLayout.addStretch()
        self.mainLayout.addLayout(horLayout)

        self.mainLayout.addStretch()

    def getOptions(self, options):
        options.posPostVs.transformMode = nrimp.PositionTransformMode.Matrix
        fov      = float(self.fovSpinBox.value())
        width    = float(self.screenWidth.value())
        height   = float(self.screenHeight.value())
        nearDist = float(self.nearDist.value())
        farDist  = float(self.farDist.value())

        if self.usePerspMatFovRH.isChecked():
            options.posPostVs.projMat = nrtools.perspMatFovRH(fov, width, height, nearDist, farDist)
        else:
            options.posPostVs.projMat = nrtools.perspMatFovLH(fov, width, height, nearDist, farDist)
        return


class PositionPostVsLoadReprojFov(QWidget):
    def __init__(self, parent=None):
        super(PositionPostVsLoadReprojFov, self).__init__(parent)
        self.mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()
        # FOV
        horLayout.addWidget(QLabel("FOV_Y"))
        self.fovSpinBox = QDoubleSpinBox()
        self.fovSpinBox.setRange(1, 360)
        self.fovSpinBox.setValue(45)
        self.fovSpinBox.setSingleStep(0.1)
        self.fovSpinBox.setDecimals(2)
        horLayout.addWidget(self.fovSpinBox)
        horLayout.addStretch()
        self.mainLayout.addLayout(horLayout)

        horLayout = QHBoxLayout()
        self.usePerspMatFovRH = QCheckBox("Flip Geometry")
        horLayout.addWidget(self.usePerspMatFovRH)
        horLayout.addStretch()
        self.mainLayout.addLayout(horLayout)

        self.mainLayout.addStretch()

    def getOptions(self, options):
        options.posPostVs.transformMode = nrimp.PositionTransformMode.FOV
        options.posPostVs.useRightHanded = self.usePerspMatFovRH.isChecked()
        options.posPostVs.fovY = float(self.fovSpinBox.value())
        return


class PositionPreVsLoadAuto(QWidget):
    def __init__(self, parent=None):
        super(PositionPreVsLoadAuto, self).__init__(parent)

    def getOptions(self, options):
        options.posPreVs.loadMode = nrimp.PositionLoadMode.Auto

# 1
# Position-attribute idx
#  X/Y/Z-component idx
class PositionPreVsLoadAttrib(QWidget):
    def __init__(self, parent=None):
        super(PositionPreVsLoadAttrib, self).__init__(parent)
        mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()
        # UV-Attribute index
        gridLayout = QGridLayout()
        gridLayout.addWidget(QLabel("Position-Attribute Index"), 0, 0)
        self.posAttrIndexSpinBox = QSpinBox()
        self.posAttrIndexSpinBox.setRange(0, 64)
        self.posAttrIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.posAttrIndexSpinBox, 0, 1)

        # X-component index
        gridLayout.addWidget(QLabel("X/Y/Z-Component Index"), 1, 0)
        self.xCompIndexSpinBox = QSpinBox()
        self.xCompIndexSpinBox.setRange(0, 3)
        self.xCompIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.xCompIndexSpinBox, 1, 1)
        # Y-component index
        self.yCompIndexSpinBox = QSpinBox()
        self.yCompIndexSpinBox.setRange(0, 3)
        self.yCompIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.yCompIndexSpinBox, 1, 2)
        # Z-component index
        self.zCompIndexSpinBox = QSpinBox()
        self.zCompIndexSpinBox.setRange(0, 3)
        self.zCompIndexSpinBox.setValue(2)
        gridLayout.addWidget(self.zCompIndexSpinBox, 1, 3)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()

        mainLayout.addLayout(horLayout)
        mainLayout.addStretch()

    def getOptions(self, options):
        options.posPreVs.loadMode = nrimp.PositionLoadMode.AttrComp
        options.posPreVs.x = nrimp.AttrComp(self.posAttrIndexSpinBox.value(), self.xCompIndexSpinBox.value())
        options.posPreVs.y = nrimp.AttrComp(self.posAttrIndexSpinBox.value(), self.yCompIndexSpinBox.value())
        options.posPreVs.z = nrimp.AttrComp(self.posAttrIndexSpinBox.value(), self.zCompIndexSpinBox.value())


# 2
class PositionPreVsLoadAttribComp(QWidget):
    def __init__(self, parent=None):
        super(PositionPreVsLoadAttribComp, self).__init__(parent)
        self.mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()

        gridLayout = QGridLayout()
        # X-attribute index
        gridLayout.addWidget(QLabel("X-Attribute/Component Index"), 0, 0)
        self.xAttrIndexSpinBox = QSpinBox()
        self.xAttrIndexSpinBox.setRange(0, 64)
        self.xAttrIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.xAttrIndexSpinBox, 0, 1)
        # X-component index
        self.xCompIndexSpinBox = QSpinBox()
        self.xCompIndexSpinBox.setRange(0, 3)
        self.xCompIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.xCompIndexSpinBox, 0, 2)


        # Y-attribute index
        gridLayout.addWidget(QLabel("Y-Attribute/Component Index"), 1, 0)
        self.yAttrIndexSpinBox = QSpinBox()
        self.yAttrIndexSpinBox.setRange(0, 64)
        self.yAttrIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.yAttrIndexSpinBox, 1, 1)
        # Y-component index
        self.yCompIndexSpinBox = QSpinBox()
        self.yCompIndexSpinBox.setRange(0, 3)
        self.yCompIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.yCompIndexSpinBox, 1, 2)


        # Z-attribute index
        gridLayout.addWidget(QLabel("Z-Attribute/Component Index"), 2, 0)
        self.zAttrIndexSpinBox = QSpinBox()
        self.zAttrIndexSpinBox.setRange(0, 64)
        self.zAttrIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.zAttrIndexSpinBox, 2, 1)
        # Z-component index
        self.zCompIndexSpinBox = QSpinBox()
        self.zCompIndexSpinBox.setRange(0, 3)
        self.zCompIndexSpinBox.setValue(2)
        gridLayout.addWidget(self.zCompIndexSpinBox, 2, 2)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()

        self.mainLayout.addLayout(horLayout)
        self.mainLayout.addStretch()


    def getOptions(self, options):
        options.posPreVs.loadMode = nrimp.PositionLoadMode.AttrComp
        options.posPreVs.x = nrimp.AttrComp(self.xAttrIndexSpinBox.value(), self.xCompIndexSpinBox.value())
        options.posPreVs.y = nrimp.AttrComp(self.yAttrIndexSpinBox.value(), self.yCompIndexSpinBox.value())
        options.posPreVs.z = nrimp.AttrComp(self.zAttrIndexSpinBox.value(), self.zCompIndexSpinBox.value())


class NormalVectorsLoadAuto(QWidget):
    def __init__(self, parent=None):
        super(NormalVectorsLoadAuto, self).__init__(parent)

    def getOptions(self, options):
        options.normalVecs.loadMode = nrimp.NormalVectorsLoadMode.Auto


class NormalVectorsLoadDisabled(QWidget):
    def __init__(self, parent=None):
        super(NormalVectorsLoadDisabled, self).__init__(parent)

    def getOptions(self, options):
        options.normalVecs.loadMode = nrimp.NormalVectorsLoadMode.Disabled


class NormalVectorsLoadAttrib(QWidget):
    def __init__(self, parent=None):
        super(NormalVectorsLoadAttrib, self).__init__(parent)
        mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()
        # Normal Vectors-Attribute index
        gridLayout = QGridLayout()
        gridLayout.addWidget(QLabel("Normal Vector Attribute Index"), 0, 0)
        self.normAttrIndexSpinBox = QSpinBox()
        self.normAttrIndexSpinBox.setRange(0, 64)
        self.normAttrIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.normAttrIndexSpinBox, 0, 1)

        # X-component index
        gridLayout.addWidget(QLabel("X/Y/Z-Component Index"), 1, 0)
        self.xCompIndexSpinBox = QSpinBox()
        self.xCompIndexSpinBox.setRange(0, 3)
        self.xCompIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.xCompIndexSpinBox, 1, 1)
        # Y-component index
        self.yCompIndexSpinBox = QSpinBox()
        self.yCompIndexSpinBox.setRange(0, 3)
        self.yCompIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.yCompIndexSpinBox, 1, 2)
        # Z-component index
        self.zCompIndexSpinBox = QSpinBox()
        self.zCompIndexSpinBox.setRange(0, 3)
        self.zCompIndexSpinBox.setValue(2)
        gridLayout.addWidget(self.zCompIndexSpinBox, 1, 3)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()

        mainLayout.addLayout(horLayout)
        mainLayout.addStretch()


    def getOptions(self, options):
        options.normalVecs.loadMode = nrimp.NormalVectorsLoadMode.AttrComp
        options.normalVecs.x = nrimp.AttrComp(self.normAttrIndexSpinBox.value(), self.xCompIndexSpinBox.value())
        options.normalVecs.y = nrimp.AttrComp(self.normAttrIndexSpinBox.value(), self.yCompIndexSpinBox.value())
        options.normalVecs.z = nrimp.AttrComp(self.normAttrIndexSpinBox.value(), self.zCompIndexSpinBox.value())


class NormalVectorsLoadAttribComp(QWidget):
    def __init__(self, parent=None):
        super(NormalVectorsLoadAttribComp, self).__init__(parent)
        self.mainLayout = QVBoxLayout(self)

        horLayout = QHBoxLayout()

        gridLayout = QGridLayout()
        # X-attribute index
        gridLayout.addWidget(QLabel("X-Attribute/Component Index"), 0, 0)
        self.xAttrIndexSpinBox = QSpinBox()
        self.xAttrIndexSpinBox.setRange(0, 64)
        self.xAttrIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.xAttrIndexSpinBox, 0, 1)
        # X-component index
        self.xCompIndexSpinBox = QSpinBox()
        self.xCompIndexSpinBox.setRange(0, 3)
        self.xCompIndexSpinBox.setValue(0)
        gridLayout.addWidget(self.xCompIndexSpinBox, 0, 2)


        # Y-attribute index
        gridLayout.addWidget(QLabel("Y-Attribute/Component Index"), 1, 0)
        self.yAttrIndexSpinBox = QSpinBox()
        self.yAttrIndexSpinBox.setRange(0, 64)
        self.yAttrIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.yAttrIndexSpinBox, 1, 1)
        # Y-component index
        self.yCompIndexSpinBox = QSpinBox()
        self.yCompIndexSpinBox.setRange(0, 3)
        self.yCompIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.yCompIndexSpinBox, 1, 2)


        # Z-attribute index
        gridLayout.addWidget(QLabel("Z-Attribute/Component Index"), 2, 0)
        self.zAttrIndexSpinBox = QSpinBox()
        self.zAttrIndexSpinBox.setRange(0, 64)
        self.zAttrIndexSpinBox.setValue(1)
        gridLayout.addWidget(self.zAttrIndexSpinBox, 2, 1)
        # Z-component index
        self.zCompIndexSpinBox = QSpinBox()
        self.zCompIndexSpinBox.setRange(0, 3)
        self.zCompIndexSpinBox.setValue(2)
        gridLayout.addWidget(self.zCompIndexSpinBox, 2, 2)

        horLayout.addLayout(gridLayout)
        horLayout.addStretch()

        self.mainLayout.addLayout(horLayout)
        self.mainLayout.addStretch()


    def getOptions(self, options):
        options.normalVecs.loadMode = nrimp.NormalVectorsLoadMode.AttrComp
        options.normalVecs.x = nrimp.AttrComp(self.xAttrIndexSpinBox.value(), self.xCompIndexSpinBox.value())
        options.normalVecs.y = nrimp.AttrComp(self.yAttrIndexSpinBox.value(), self.yCompIndexSpinBox.value())
        options.normalVecs.z = nrimp.AttrComp(self.zAttrIndexSpinBox.value(), self.zCompIndexSpinBox.value())


class ExtraOptions(QWidget):
    def __init__(self, mainLayout, guiOptions, parent=None):
        super(ExtraOptions, self).__init__(parent)

        self.groupMeshes = None
        if guiOptions.groupMeshesCheckbox:
            horLayout = QHBoxLayout()
            self.groupMeshes = QCheckBox('Group Meshes')
            self.groupMeshes.setChecked(False);
            horLayout.addWidget(self.groupMeshes)
            mainLayout.addLayout(horLayout)
            mainLayout.addStretch()

        mainLayout.addStretch()

    def getOptions(self, options):
        options.extraOptions.groupMeshes = False
        if self.groupMeshes:
            options.extraOptions.groupMeshes = self.groupMeshes.isChecked()


class PostVsImportGui(QDialog):
    def __init__(self, parent, importLoop, guiOptions):
        super(PostVsImportGui, self).__init__(parent)
 
        self.importLoop = importLoop
        self.guiOptions = guiOptions

        self.setWindowTitle("Ninja Ripper 2 World Space Import  {}".format(self.guiOptions.versionStr))
        self.setWindowFlags(createWindowFlagsForGui(self.windowFlags()))

        # User selected files
        self.fileNamesList = []

        # Main Vertical layout
        self.mainLayout = QVBoxLayout(self)

        # File select button and Horizontal layout
        horLayout = QHBoxLayout()
        button = QPushButton("Select Files")
        horLayout.addWidget(button)
        self.mainLayout.addLayout(horLayout)
        button.clicked.connect(self.filesSelectSlot)

        # Position reconstruction layout
        self.positionLayout = QVBoxLayout()
        horLayout = QHBoxLayout()
        horLayout.addWidget(QLabel("Position"))
        self.positionCombo = QComboBox()
        self.positionCombo.addItem("Reprojection (FOV)")   # 0
        self.positionCombo.addItem("Reprojection (Full)")  # 1
        self.positionCombo.addItem("Matrix From Log")      # 2
        self.positionCombo.currentIndexChanged.connect(self.positionComboChangeSlot)
        horLayout.addWidget(self.positionCombo)
        horLayout.addStretch()
        self.positionLayout.addLayout(horLayout)
        self.positionLoadDlg = PositionPostVsLoadReprojFov() # Default
        self.positionLayout.addWidget(self.positionLoadDlg)
        self.mainLayout.addLayout(self.positionLayout)
        
        self.mainLayout.addStretch()

        # Texcoord load
        self.texcoordLoadLayoutMain = QVBoxLayout()
        horLayout = QHBoxLayout()
        horLayout.addWidget(QLabel("Texcoords"))
        self.texcoordLoadCombo = QComboBox()
        self.texcoordLoadCombo.addItem("Auto")                      # 0
        self.texcoordLoadCombo.addItem("Disabled")                  # 1
        self.texcoordLoadCombo.addItem("Attribute Name")            # 2
        self.texcoordLoadCombo.addItem("Attribute Index")           # 3
        self.texcoordLoadCombo.addItem("Attribute/Component Index") # 4
        horLayout.addWidget(self.texcoordLoadCombo)

        horLayout.addStretch()
        self.texcoordLoadLayoutMain.addLayout(horLayout)
        self.texcoordLoadCombo.currentIndexChanged.connect(self.texcoordLoadComboChangeSlot)

        # Set default widget
        self.texcoordLoadLayout = QVBoxLayout()
        self.texcoordLoadDlg = TexcoordLoadAuto()
        self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        self.texcoordLoadLayoutMain.addLayout(self.texcoordLoadLayout)
        self.mainLayout.addLayout(self.texcoordLoadLayoutMain)
        horLayout.addStretch()
        self.mainLayout.addStretch()


        # Normal Vectors load
        self.normalVectorsLoadDlg = None
        if self.guiOptions.loadNormalVectors:
            self.normalVectorsLoadLayoutMain = QVBoxLayout()
            horLayout = QHBoxLayout()
            horLayout.addWidget(QLabel("Normal Vectors Load"))
            self.normalVectorsLoadCombo = QComboBox()
            self.normalVectorsLoadCombo.addItem("Auto")                      # 0
            self.normalVectorsLoadCombo.addItem("Disabled")                  # 1
            self.normalVectorsLoadCombo.addItem("Attribute Index")           # 2
            self.normalVectorsLoadCombo.addItem("Attribute/Component Index") # 3
            horLayout.addWidget(self.normalVectorsLoadCombo)

            horLayout.addStretch()
            self.normalVectorsLoadLayoutMain.addLayout(horLayout)
            self.normalVectorsLoadCombo.currentIndexChanged.connect(self.normalVectorsLoadComboChangeSlot)

            # Set default widget
            self.normalVectorsLoadLayout = QVBoxLayout()
            self.normalVectorsLoadDlg = NormalVectorsLoadAuto()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
            self.normalVectorsLoadLayoutMain.addLayout(self.normalVectorsLoadLayout)
            self.mainLayout.addLayout(self.normalVectorsLoadLayoutMain)

            self.mainLayout.addStretch()

        self.extraOptionsDlg = ExtraOptions(self.mainLayout, guiOptions)

        # IMPL-EXTRA DLG
        if self.guiOptions.extraLayout:
            self.guiOptions.extraLayout.createExtraGui(self.mainLayout)
            self.mainLayout.addStretch()

        # Import button
        horLayout = QHBoxLayout()
        self.importButton = QPushButton("Import")
        self.importButton.setMinimumHeight(30)
        horLayout.addWidget(self.importButton)
        self.mainLayout.addLayout(horLayout)
        self.importButton.clicked.connect(self.importSlot)

        self.mainLayout.addStretch()


    @Slot()
    def filesSelectSlot(self):
        outDir = nrtools.getNrOutputDir()
        if outDir:
            dialog = QFileDialog(self, "Select files", outDir)
        else:
            dialog = QFileDialog(self, "Select files")
        dialog.setFileMode(QFileDialog.ExistingFiles)
        dialog.setNameFilter("Ninja Ripper 2 files (*.nr)")
        if dialog.exec_():
            self.fileNamesList = dialog.selectedFiles();


    @Slot()
    def positionComboChangeSlot(self, idx):
        if 0 == idx:
            self.positionLoadDlg.deleteLater()
            self.positionLoadDlg = None
            self.positionLoadDlg = PositionPostVsLoadReprojFov()
            self.positionLayout.addWidget(self.positionLoadDlg)
        elif 1 == idx:
            self.positionLoadDlg.deleteLater()
            self.positionLoadDlg = None
            self.positionLoadDlg = PositionPostVsLoadReprojFull()
            self.positionLayout.addWidget(self.positionLoadDlg)
        elif 2 == idx:
            self.positionLoadDlg.deleteLater()
            self.positionLoadDlg = None
            self.positionLoadDlg = PositionPostVsLoadMatrixFromLog()
            self.positionLayout.addWidget(self.positionLoadDlg)


    @Slot()
    def texcoordLoadComboChangeSlot(self, idx):
        if 0 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAuto()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 1 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadDisabled()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 2 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAttribName()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 3 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAttribIndex()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 4 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAttribCompIndex()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)


    @Slot()
    def normalVectorsLoadComboChangeSlot(self, idx):
        if 0 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadAuto()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
        elif 1 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadDisabled()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
        elif 2 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadAttrib()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
        elif 3 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadAttribComp()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)


    def getOptions(self):
        options = nrimp.ImportOptions()

        # Position options
        self.positionLoadDlg.getOptions(options)

        # Texcoord options
        self.texcoordLoadDlg.getOptions(options)

        # NormalVector options
        if self.normalVectorsLoadDlg:
            self.normalVectorsLoadDlg.getOptions(options)

        # Extra options
        self.extraOptionsDlg.getOptions(options)

        # IMPL-EXTRA DLG
        if self.guiOptions.extraLayout:
            self.guiOptions.extraLayout.getOptions(options)
        return options


    @Slot()
    def importSlot(self):
        options = self.getOptions()
        options.dump(True)
        if len(self.fileNamesList):
            print("Import started")
            self.importLoop.importMeshes(True, self.fileNamesList, options)
            print("Import finished")
        else:
            print("No nr-files selected")


#####################################################################
#####################################################################



class PreVsImportGui(QDialog):
    def __init__(self, parent, importLoop, guiOptions):
        super(PreVsImportGui, self).__init__(parent)

        self.importLoop = importLoop
        self.guiOptions = guiOptions

        self.setWindowTitle("Ninja Ripper 2 Local Space Import  {}".format(self.guiOptions.versionStr))
        self.setWindowFlags(createWindowFlagsForGui(self.windowFlags()))

        # User selected files
        self.fileNamesList = []

        # Main Vertical layout
        self.mainLayout = QVBoxLayout(self)

        # File select button and Horizontal layout
        horLayout = QHBoxLayout()
        button = QPushButton("Select Files")
        horLayout.addWidget(button)
        self.mainLayout.addLayout(horLayout)
        button.clicked.connect(self.filesSelectSlot)

        # Position load layout
        self.positionLayout = QVBoxLayout()
        horLayout = QHBoxLayout()
        horLayout.addWidget(QLabel("Position"))
        self.positionCombo = QComboBox()
        self.positionCombo.addItem("Auto")                      # 0
        self.positionCombo.addItem("Attribute Index")           # 1
        self.positionCombo.addItem("Attribute/Component Index") # 2
        self.positionCombo.currentIndexChanged.connect(self.positionComboChangeSlot)
        horLayout.addWidget(self.positionCombo)
        horLayout.addStretch()
        self.positionLayout.addLayout(horLayout)
        self.positionLoadDlg = PositionPreVsLoadAuto() # Default
        self.positionLayout.addWidget(self.positionLoadDlg)
        self.mainLayout.addLayout(self.positionLayout)
        
        self.mainLayout.addStretch()

        # Texturing reconstruction
        self.texcoordLoadLayoutMain = QVBoxLayout()

        horLayout = QHBoxLayout()
        horLayout.addWidget(QLabel("Texcoord Load"))
        self.texcoordLoadCombo = QComboBox()
        self.texcoordLoadCombo.addItem("Auto")                      # 0
        self.texcoordLoadCombo.addItem("Disabled")                  # 1
        self.texcoordLoadCombo.addItem("Attribute Name")            # 2
        self.texcoordLoadCombo.addItem("Attribute Index")           # 3
        self.texcoordLoadCombo.addItem("Attribute/Component Index") # 4

        horLayout.addWidget(self.texcoordLoadCombo)

        horLayout.addStretch()
        self.texcoordLoadLayoutMain.addLayout(horLayout)
        self.texcoordLoadCombo.currentIndexChanged.connect(self.texcoordLoadComboChangeSlot)


        # Set default widget
        self.texcoordLoadLayout = QVBoxLayout()
        self.texcoordLoadDlg = TexcoordLoadAuto()
        self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        self.texcoordLoadLayoutMain.addLayout(self.texcoordLoadLayout)
        self.mainLayout.addLayout(self.texcoordLoadLayoutMain)

        self.mainLayout.addStretch()



        # Normal Vectors load
        self.normalVectorsLoadDlg = None
        if self.guiOptions.loadNormalVectors:
            self.normalVectorsLoadLayoutMain = QVBoxLayout()
            horLayout = QHBoxLayout()
            horLayout.addWidget(QLabel("Normal Vectors Load"))
            self.normalVectorsLoadCombo = QComboBox()
            self.normalVectorsLoadCombo.addItem("Auto")                      # 0
            self.normalVectorsLoadCombo.addItem("Disabled")                  # 1
            self.normalVectorsLoadCombo.addItem("Attribute Index")           # 2
            self.normalVectorsLoadCombo.addItem("Attribute/Component Index") # 3
            horLayout.addWidget(self.normalVectorsLoadCombo)

            horLayout.addStretch()
            self.normalVectorsLoadLayoutMain.addLayout(horLayout)
            self.normalVectorsLoadCombo.currentIndexChanged.connect(self.normalVectorsLoadComboChangeSlot)

            # Set default widget
            self.normalVectorsLoadLayout = QVBoxLayout()
            self.normalVectorsLoadDlg = NormalVectorsLoadAuto()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
            self.normalVectorsLoadLayoutMain.addLayout(self.normalVectorsLoadLayout)
            self.mainLayout.addLayout(self.normalVectorsLoadLayoutMain)

            self.mainLayout.addStretch()

        self.extraOptionsDlg = ExtraOptions(self.mainLayout, guiOptions)

        # IMPL-EXTRA DLG
        if self.guiOptions.extraLayout:
            self.guiOptions.extraLayout.createExtraGui(self.mainLayout)
            self.mainLayout.addStretch()


        # Import button
        horLayout = QHBoxLayout()
        self.importButton = QPushButton("Import")
        self.importButton.setMinimumHeight(30)
        horLayout.addWidget(self.importButton)
        self.mainLayout.addLayout(horLayout)
        self.importButton.clicked.connect(self.importSlot)

        self.mainLayout.addStretch()

    @Slot()
    def filesSelectSlot(self):
        outDir = nrtools.getNrOutputDir()
        if outDir:
            dialog = QFileDialog(self, "Select files", outDir)
        else:
            dialog = QFileDialog(self, "Select files")
        dialog.setFileMode(QFileDialog.ExistingFiles)
        dialog.setNameFilter("Ninja Ripper 2 files (*.nr)")
        if dialog.exec_():
            self.fileNamesList = dialog.selectedFiles();

    @Slot()
    def positionComboChangeSlot(self, idx):
        if 0 == idx:
            self.positionLoadDlg.deleteLater()
            self.positionLoadDlg = PositionPreVsLoadAuto()
            self.positionLayout.addWidget(self.positionLoadDlg)
        elif 1 == idx:
            self.positionLoadDlg.deleteLater()
            self.positionLoadDlg = PositionPreVsLoadAttrib()
            self.positionLayout.addWidget(self.positionLoadDlg)
        elif 2 == idx:
            self.positionLoadDlg.deleteLater()
            self.positionLoadDlg = PositionPreVsLoadAttribComp()
            self.positionLayout.addWidget(self.positionLoadDlg)

    @Slot()
    def texcoordLoadComboChangeSlot(self, idx):
        if 0 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAuto()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 1 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadDisabled()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 2 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAttribName()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 3 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAttribIndex()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)
        elif 4 == idx:
            self.texcoordLoadDlg.deleteLater()
            self.texcoordLoadDlg = TexcoordLoadAttribCompIndex()
            self.texcoordLoadLayout.addWidget(self.texcoordLoadDlg)

    @Slot()
    def normalVectorsLoadComboChangeSlot(self, idx):
        if 0 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadAuto()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
        if 1 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadDisabled()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
        if 2 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadAttrib()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)
        if 3 == idx:
            self.normalVectorsLoadDlg.deleteLater()
            self.normalVectorsLoadDlg = NormalVectorsLoadAttribComp()
            self.normalVectorsLoadLayout.addWidget(self.normalVectorsLoadDlg)


    def getOptions(self):
        options = nrimp.ImportOptions()

        # Position options
        self.positionLoadDlg.getOptions(options)

        # Texcoord options
        self.texcoordLoadDlg.getOptions(options)

        # NormalVector options
        if self.normalVectorsLoadDlg:
            self.normalVectorsLoadDlg.getOptions(options)

        # Extra options
        self.extraOptionsDlg.getOptions(options)
        
        # IMPL-EXTRA DLG
        if self.guiOptions.extraLayout:
            self.guiOptions.extraLayout.getOptions(options)
        return options



    @Slot()
    def importSlot(self):
        options = self.getOptions()
        options.dump(False)
        if len(self.fileNamesList):
            print("Import started")
            self.importLoop.importMeshes(False, self.fileNamesList, options)
            print("Import finished")
        else:
            print("No nr-files selected")
