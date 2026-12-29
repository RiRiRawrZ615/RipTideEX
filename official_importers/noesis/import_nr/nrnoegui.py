
# Noesis importer GUI
#  Warning: Pure Win32, no widgets resizing/skins/etc

g_ver = '1.3'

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

import nrnoeimp

import ctypes


#####################################
# Gui absolute coordinates
g_mainWindowW = 450
g_mainWindowH = 550

g_preVsComboX = 10
g_preVsComboY = 60
g_preVsDlgX = 30
g_preVsDlgY = 100

g_postVsComboX = 10
g_postVsComboY = 60
g_postVsDlgX = 30
g_postVsDlgY = 92

g_texcoordComboX = 10
g_texcoordComboY = 270
g_texcoordDlgX = 30
g_texcoordDlgY = 380

#####################################


def isAdvancedViewApiPresent():
    if noesis.getAPIVersion() >= 82:   # Noesis version >= 4.461
        return True
    return False

def writeLog(s):
    print(s)

def makeWPARAM(par0, par1):
    return (((par0 & 0xFFFF) << 16) | (par1 & 0xFFFF))

def makeLPARAM(par0, par1):
    return (((par0 & 0xFFFF) << 16) | (par1 & 0xFFFF))


g_ripDirSet = False
def setRipperDirectory():
    global g_ripDirSet
    if not g_ripDirSet:
        g_ripDirSet = True
        nrnoeimp.setRipperDir()


class ControlGroupBase:
    def __init__(self, noeWnd, xpos, ypos):
        self.noeWnd = noeWnd
        self.xpos = xpos
        self.ypos = ypos
        self.childs = []

    def regCtrl(self, child):
        self.childs.append(child)

    def destroy(self):
        for child in self.childs:
            if isinstance(child, int):
                # Destroy single Win32-control
                ctrl = self.noeWnd.getControlByIndex(child)
                if ctrl:
                    noewin.user32.DestroyWindow(ctrl.hWnd)
                else:
                    writeLog("Control with idx={:d} not found".format(child))
            elif isinstance(child, ControlGroupBase):
                # Destroy child groups
                child.destroy()
            elif isinstance(child, noewin.NoeUserControlBase):
                # Destroy single Win32-control
                ctrl = self.noeWnd.getControlById(child.controlId)
                if ctrl:
                    noewin.user32.DestroyWindow(ctrl.hWnd)
                else:
                    writeLog("Control with controlId={:d} not found".format(controlId))


#####################################################################################################

UDS_WRAP          = 0x0001
UDS_SETBUDDYINT   = 0x0002
UDS_ALIGNRIGHT    = 0x0004
UDS_ALIGNLEFT     = 0x0008
UDS_AUTOBUDDY     = 0x0010
UDS_ARROWKEYS     = 0x0020
UDS_HORZ          = 0x0040
UDS_NOTHOUSANDS   = 0x0080
UDS_HOTTRACK      = 0x0100

WM_USER         = 0x400
UDM_SETRANGE    = (WM_USER+101)
UDM_GETRANGE    = (WM_USER+102)
UDM_SETPOS      = (WM_USER+103)
UDM_GETPOS      = (WM_USER+104)
UDM_SETBUDDY    = (WM_USER+105)
UDM_GETBUDDY    = (WM_USER+106)
UDM_SETACCEL    = (WM_USER+107)
UDM_GETACCEL    = (WM_USER+108)
UDM_SETBASE     = (WM_USER+109)
UDM_GETBASE     = (WM_USER+110)
UDM_SETRANGE32  = (WM_USER+111)
UDM_GETRANGE32  = (WM_USER+112)
UDM_SETPOS32    = (WM_USER+113)
UDM_GETPOS32    = (WM_USER+114)

EM_GETSEL               = 0x00B0
EM_SETSEL               = 0x00B1
EM_GETRECT              = 0x00B2
EM_SETRECT              = 0x00B3
EM_SETRECTNP            = 0x00B4
EM_SCROLL               = 0x00B5
EM_LINESCROLL           = 0x00B6
EM_SCROLLCARET          = 0x00B7
EM_GETMODIFY            = 0x00B8
EM_SETMODIFY            = 0x00B9
EM_GETLINECOUNT         = 0x00BA
EM_LINEINDEX            = 0x00BB
EM_SETHANDLE            = 0x00BC
EM_GETHANDLE            = 0x00BD
EM_GETTHUMB             = 0x00BE
EM_LINELENGTH           = 0x00C1
EM_REPLACESEL           = 0x00C2
EM_GETLINE              = 0x00C4
EM_LIMITTEXT            = 0x00C5
EM_CANUNDO              = 0x00C6
EM_UNDO                 = 0x00C7
EM_FMTLINES             = 0x00C8
EM_LINEFROMCHAR         = 0x00C9
EM_SETTABSTOPS          = 0x00CB
EM_SETPASSWORDCHAR      = 0x00CC
EM_EMPTYUNDOBUFFER      = 0x00CD
EM_GETFIRSTVISIBLELINE  = 0x00CE
EM_SETREADONLY          = 0x00CF
EM_SETWORDBREAKPROC     = 0x00D0
EM_GETWORDBREAKPROC     = 0x00D1
EM_GETPASSWORDCHAR      = 0x00D2


def defaultCommandMethod(noeWnd, controlId, wParam, lParam):
    return False


# Spin Control
class SpinBoxBuddyCtrl(noewin.NoeUserControlBase):
    def __init__(self, noeParentWnd, name, x, y, width, height, commandMethod):
        super().__init__(noeParentWnd, noeParentWnd.currentControlId, x, y, width, height, commandMethod)
        self.exStyle= noewin.WS_EX_LEFT | noewin.WS_EX_CLIENTEDGE | noewin.WS_EX_CONTEXTHELP
        self.name   = name
        self.style  = noewin.WS_CHILDWINDOW | noewin.WS_VISIBLE | noewin.WS_BORDER | noewin.ES_NUMBER | noewin.ES_LEFT
        self.hWnd   = noewin.user32.CreateWindowExW(self.exStyle, "Edit", self.name, self.style, x, y, width, height, noeParentWnd.hWnd, self.controlId, noeParentWnd.hInst, 0)

    def getText(self):
        l = noewin.user32.GetWindowTextLengthW(self.hWnd) + 1
        textBuffer = ctypes.create_unicode_buffer(l)
        noewin.user32.GetWindowTextW(self.hWnd, textBuffer, l)
        return textBuffer.value
    def setText(self, text):
        noewin.user32.SetWindowTextW(self.hWnd, text)


class SpinBoxCtrl(noewin.NoeUserControlBase):
    def __init__(self, noeParentWnd, name, x, y, width, height, minVal, maxVal, horiz, defVal, commandMethod):
        super().__init__(noeParentWnd, noeParentWnd.currentControlId, x, y, width, height, commandMethod)
        self.name = name
        self.exStyle = noewin.WS_EX_LEFT | noewin.WS_EX_LTRREADING
        self.style = noewin.WS_CHILDWINDOW | noewin.WS_VISIBLE | UDS_AUTOBUDDY | UDS_SETBUDDYINT | UDS_ALIGNRIGHT | UDS_ARROWKEYS | UDS_HOTTRACK
        if horiz:
            self.style = self.style | UDS_HORZ

        self.hWnd = noewin.user32.CreateWindowExW(self.exStyle, "msctls_updown32", self.name, self.style, x, y, width, height, noeParentWnd.hWnd, self.controlId, noeParentWnd.hInst, 0)
        noewin.user32.SendMessageW(self.hWnd, UDM_SETRANGE, 0, makeLPARAM(minVal, maxVal))
        noewin.user32.SendMessageW(self.hWnd, UDM_SETPOS32, 0, makeLPARAM(0, defVal))


# SpinBox control (Label+Edit+UpDown)
class SpinBoxGroup(ControlGroupBase):
    def __init__(self, noeWnd, name, xpos, ypos, width, height, minVal, maxVal, horiz, defVal, commandMethod, labelWidth1):
        super().__init__(noeWnd, xpos, ypos)

        labelWidth = 60
        if labelWidth1:
            labelWidth = labelWidth1

        # Label
        self.labelIdx = noeWnd.createStatic(name, xpos + 0, ypos + 5, labelWidth, 20)
        self.regCtrl(self.labelIdx)

        # Edit
        self.edit   = SpinBoxBuddyCtrl(noeWnd, str(defVal), self.xpos + labelWidth, self.ypos + 0, 70, 26, commandMethod)
        noeWnd.addControl(self.edit)
        self.regCtrl(self.edit)

        # Up-Down
        self.spin   = SpinBoxCtrl(noeWnd, str(defVal), self.xpos + labelWidth , self.ypos + 0, 50, 26, minVal, maxVal, horiz, defVal, commandMethod)
        spinIdx = noeWnd.addControl(self.spin)
        self.regCtrl(self.spin)
    def getText(self):
        return self.edit.getText()
    def setText(self, text):
        return self.edit.setText(text)


def createSpinBoxGroup(noeWnd, label, x, y, width, height, minVal, maxVal, horiz, defVal, commandMethod = defaultCommandMethod, labelWidth = None):
    if noeWnd.hWnd:
        spinBoxGrp = SpinBoxGroup(noeWnd, label, x, y, width, height, minVal, maxVal, horiz, defVal, commandMethod, labelWidth)
        return spinBoxGrp
    return None


##########################################################

class EditLineCtrl(noewin.NoeUserControlBase):
    def __init__(self, noeParentWnd, name, x, y, width, height, commandMethod = defaultCommandMethod):
        super().__init__(noeParentWnd, noeParentWnd.currentControlId, x, y, width, height, commandMethod)
        self.exStyle= noewin.WS_EX_LEFT | noewin.WS_EX_CLIENTEDGE | noewin.WS_EX_CONTEXTHELP 
        self.name   = name
        self.style  = noewin.WS_CHILDWINDOW | noewin.WS_VISIBLE | noewin.WS_BORDER | noewin.ES_AUTOHSCROLL
        self.hWnd   = noewin.user32.CreateWindowExW(self.exStyle, "Edit", self.name, self.style, x, y, width, height, noeParentWnd.hWnd, self.controlId, noeParentWnd.hInst, 0)
        self.setText(str(name))
    def getText(self):
        l = noewin.user32.GetWindowTextLengthW(self.hWnd) + 1
        textBuffer = ctypes.create_unicode_buffer(l)
        noewin.user32.GetWindowTextW(self.hWnd, textBuffer, l)
        return textBuffer.value
    def setText(self, text):
        noewin.user32.SetWindowTextW(self.hWnd, text)


##########################################################


# LabledEdit control (Static+Edit)
class LabelAndEditGroup(ControlGroupBase):
    def __init__(self, noeWnd, label, defVal, xpos, ypos, width, height, labelWidth1 = None):
        super().__init__(noeWnd, xpos, ypos)

        labelWidth = 60
        if labelWidth1:
            labelWidth = labelWidth1

        # Label
        self.labelIdx = noeWnd.createStatic(label, xpos + 0, ypos + 5, labelWidth, 20)
        self.regCtrl(self.labelIdx)
        # Edit
        #self.editIdx = noeWnd.createEditBox(xpos + 60, ypos, width, height, str(defVal), None, False)
        self.edit = EditLineCtrl(noeWnd, defVal, xpos + labelWidth, ypos, width, height)
        noeWnd.addControl(self.edit)
        self.regCtrl(self.edit)
    def getText(self):
        return self.edit.getText()


###############################################################################
# LABEL SPIN0
class LabelSpin1Group(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos, paramsDict):
        super().__init__(noeWnd, xpos, ypos)
        # paramsDict['label']
        # paramsDict['label_width']
        # paramsDict['spin0_min']
        # paramsDict['spin0_max']
        # paramsDict['spin0_def']

        lab = paramsDict['label']
        self.spin0Grp = createSpinBoxGroup(noeWnd, lab, xpos + 0, ypos, paramsDict['label_width'], 32, paramsDict['spin0_min'], paramsDict['spin0_max'], False, paramsDict['spin0_def'], defaultCommandMethod, paramsDict['label_width'])
        self.regCtrl(self.spin0Grp)

    def getValue(self, idx = 0):
        return int(self.spin0Grp.getText())


# LABEL SPIN0|SPIN1
class LabelSpin2Group(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos, paramsDict):
        super().__init__(noeWnd, xpos, ypos)
        # paramsDict['label']
        # paramsDict['label_width']
        # paramsDict['spin0_min']
        # paramsDict['spin0_max']
        # paramsDict['spin0_def']
        # paramsDict['spin1_min']
        # paramsDict['spin1_max']
        # paramsDict['spin1_def']

        lab = paramsDict['label']
        self.spin0Grp = createSpinBoxGroup(noeWnd, lab, xpos + 0, ypos, paramsDict['label_width'], 32, paramsDict['spin0_min'], paramsDict['spin0_max'], False, paramsDict['spin0_def'], defaultCommandMethod, paramsDict['label_width'])
        self.regCtrl(self.spin0Grp)

        self.spin1Grp = createSpinBoxGroup(noeWnd, '',  xpos + paramsDict['label_width'] + 12, ypos, 70, 32, paramsDict['spin1_min'], paramsDict['spin1_max'], False, paramsDict['spin1_def'], defaultCommandMethod)
        self.regCtrl(self.spin1Grp)

    def getValue(self, idx):
        if 0 == idx:
            return int(self.spin0Grp.getText())
        if 1 == idx:
            return int(self.spin1Grp.getText())
        return 0


# LABEL SPIN0|SPIN1|SPIN2
class LabelSpin3Group(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos, paramsDict):
        super().__init__(noeWnd, xpos, ypos)

        # paramsDict['label']
        # paramsDict['label_width']
        # paramsDict['spin0_min']
        # paramsDict['spin0_max']
        # paramsDict['spin0_def']
        # paramsDict['spin1_min']
        # paramsDict['spin1_max']
        # paramsDict['spin1_def']
        # paramsDict['spin2_min']
        # paramsDict['spin2_max']
        # paramsDict['spin2_def']

        lab = paramsDict['label']
        self.spin0Grp = createSpinBoxGroup(noeWnd, lab, xpos + 0, ypos, paramsDict['label_width'], 32, paramsDict['spin0_min'], paramsDict['spin0_max'], False, paramsDict['spin0_def'], defaultCommandMethod, paramsDict['label_width'])
        self.regCtrl(self.spin0Grp)

        self.spin1Grp = createSpinBoxGroup(noeWnd, '',  xpos + paramsDict['label_width'] + 12, ypos, 70, 32, paramsDict['spin1_min'], paramsDict['spin1_max'], False, paramsDict['spin1_def'], defaultCommandMethod)
        self.regCtrl(self.spin1Grp)

        self.spin2Grp = createSpinBoxGroup(noeWnd, '',  xpos + paramsDict['label_width'] + 84, ypos, 70, 32, paramsDict['spin2_min'], paramsDict['spin2_max'], False, paramsDict['spin2_def'], defaultCommandMethod)
        self.regCtrl(self.spin2Grp)

    def getValue(self, idx):
        if 0 == idx:
            return int(self.spin0Grp.getText())
        if 1 == idx:
            return int(self.spin1Grp.getText())
        if 2 == idx:
            return int(self.spin2Grp.getText())
        return 0

#####################################################################################################
# Get import parametes and reload model/scene

def reloadWithView(fileName):
    #writeLog("reloadWithView")
    if noesis.isPreviewModuleRAPIValid():
        noesis.setPreviewModuleRAPI()
        #you could also use rapi.getOpenPreviewFile() here to determine whether to preserve the view across loads based on the currently open filename
        viewData = rapi.getInternalViewData()
    else:
        viewData = None
    noesis.openFile(fileName)
    if viewData:
        noesis.setPreviewModuleRAPI() #the preview module was invalidated when we loaded a new scene, so set it again
        rapi.setInternalViewData(viewData)


def reload3dModel(noeWnd):
    #writeLog("reload3dModel")

    options = nrnoeimp.getOptions()
    getOptionsFromGui(noeWnd, options)

    fileName = options.fileName
    if not fileName:
        return

    if not isAdvancedViewApiPresent():
        noesis.openFile(fileName)
    else:
        reloadWithView(fileName)



###############################################################################
class TexcoordLoadAuto(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.Auto

class TexcoordLoadDisabled(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.Disabled

class TexcoordLoadAttribName(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)

        self.attrName = LabelAndEditGroup(noeWnd, 'Attribute Name', 'TEXCOORD', xpos + 0, ypos + 0, 160, 22, 200)
        self.regCtrl(self.attrName)

        paramsDict = {}
        paramsDict['label'] = 'U/V-Component Index'
        paramsDict['label_width'] = 200
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 3
        paramsDict['spin0_def'] = 0
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 1
        self.uvCompIdx = LabelSpin2Group(noeWnd, xpos + 0, ypos + 32, paramsDict)
        self.regCtrl(self.uvCompIdx)

        paramsDict = {}
        paramsDict['label'] = 'Assign Texture From Stage'
        paramsDict['label_width'] = 200
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 0
        self.uvIdx = LabelSpin1Group(noeWnd, xpos + 0, ypos + 64, paramsDict)
        self.regCtrl(self.uvIdx)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.AttrName
        options.texCoord.attrName = self.attrName.getText()
        options.texCoord.uvIdx    = self.uvIdx.getValue()
        options.texCoord.uAttrComp = nrimp.AttrComp(0, self.uvCompIdx.getValue(0))
        options.texCoord.vAttrComp = nrimp.AttrComp(0, self.uvCompIdx.getValue(1))
        

class TexcoordLoadAttribIndex(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)

        paramsDict = {}
        paramsDict['label'] = 'UV-Attribute Index'
        paramsDict['label_width'] = 200
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 0
        self.uvAttrIdx = LabelSpin1Group(noeWnd, xpos + 0, ypos + 0, paramsDict)
        self.regCtrl(self.uvAttrIdx)

        paramsDict = {}
        paramsDict['label'] = 'U/V-Component Index'
        paramsDict['label_width'] = 200
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 3
        paramsDict['spin0_def'] = 0
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 1
        self.uvCompIdx = LabelSpin2Group(noeWnd, xpos + 0, ypos + 32, paramsDict)
        self.regCtrl(self.uvCompIdx)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.AttrComp
        options.texCoord.uAttrComp = nrimp.AttrComp(self.uvAttrIdx.getValue(0), self.uvCompIdx.getValue(0))
        options.texCoord.vAttrComp = nrimp.AttrComp(self.uvAttrIdx.getValue(0), self.uvCompIdx.getValue(1))


class TexcoordLoadAttribCompIndex(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        paramsDict = {}
        paramsDict['label'] = 'U-Attribute/Component Index'
        paramsDict['label_width'] = 200
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 1
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 0
        self.uAttrCompIdx = LabelSpin2Group(noeWnd, xpos + 0, ypos + 0, paramsDict)
        self.regCtrl(self.uAttrCompIdx)

        paramsDict = {}
        paramsDict['label'] = 'V-Attribute/Component Index'
        paramsDict['label_width'] = 200
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 1
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 1
        self.vAttrCompIdx = LabelSpin2Group(noeWnd, xpos + 0, ypos + 32, paramsDict)
        self.regCtrl(self.vAttrCompIdx)

    def getOptions(self, options):
        options.texCoord.loadMode = nrimp.TexcoordLoadMode.AttrComp
        options.texCoord.uAttrComp = nrimp.AttrComp(self.uAttrCompIdx.getValue(0), self.uAttrCompIdx.getValue(1))
        options.texCoord.vAttrComp = nrimp.AttrComp(self.vAttrCompIdx.getValue(0), self.vAttrCompIdx.getValue(1))



def texcoordLoadComboMethod(noeWnd, controlId, wParam, lParam):
    notificationId = (wParam >> 16)
    if notificationId == noewin.CBN_SELCHANGE:
        ctrl = noeWnd.getControlByIndex(noeWnd.gui.texcoordLoadCombo.comboIdx)
        comboIndex = ctrl.getSelectionIndex()
        comboStr   = ctrl.getStringForIndex(comboIndex)

        #writeLog("texcoordLoadComboMethod. comboIndex={:d}".format(comboIndex))
        #writeLog("texcoordLoadComboMethod. comboStr={:s}".format(comboStr))

        if noeWnd.gui.texcoordLoadDlg:
            noeWnd.gui.texcoordLoadDlg.destroy()
            del noeWnd.gui.texcoordLoadDlg

        # Absolute position in dialog
        xp = g_texcoordDlgX
        yp = g_texcoordDlgY
        if comboStr == 'Auto':
            noeWnd.gui.texcoordLoadDlg = TexcoordLoadAuto(noeWnd, xp, yp)
        elif comboStr == 'Attribute Name':
            noeWnd.gui.texcoordLoadDlg = TexcoordLoadAttribName(noeWnd, xp, yp)
        elif comboStr == 'Attribute Index':
            noeWnd.gui.texcoordLoadDlg = TexcoordLoadAttribIndex(noeWnd, xp, yp)
        elif comboStr == 'Attribute/Component Index':
            noeWnd.gui.texcoordLoadDlg = TexcoordLoadAttribCompIndex(noeWnd, xp, yp)
        elif comboStr == 'Disabled':
            noeWnd.gui.texcoordLoadDlg = TexcoordLoadDisabled(noeWnd, xp, yp)
        else:
            writeLog("Unknown combo index")
    return False


class TexcoordLoadCombo(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos, texCoordFromWorldSpace):
        super().__init__(noeWnd, xpos, ypos)
        self.labelIdx = noeWnd.createStatic("Texcoords:", xpos + 0, ypos + 5, 120, 20)
        self.comboIdx = noeWnd.createComboBox(xpos + 120, ypos + 0, 200, 20, texcoordLoadComboMethod)
        self.regCtrl(self.labelIdx)
        self.regCtrl(self.comboIdx)


        # Texture slot index control
        paramsDict = {}
        paramsDict['label'] = 'Texture Slot'
        paramsDict['label_width'] = 120
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 0
        self.texSlotIdx = LabelSpin1Group(noeWnd, xpos + 0, ypos + 32, paramsDict)
        self.regCtrl(self.texSlotIdx)


        checkBoxMsg = 'Get Extra TexCoords'
        #if texCoordFromWorldSpace:
        #    checkBoxMsg = 'Get Texcoords From World Space'
        self.checkboxIdx = noeWnd.createCheckBox(checkBoxMsg, self.xpos + 0, self.ypos + 64, 250, 32)
        self.regCtrl(self.checkboxIdx)

        comboBox = noeWnd.getControlByIndex(self.comboIdx)
        comboBox.addString("Auto")
        comboBox.addString("Disabled")
        comboBox.addString("Attribute Name")
        comboBox.addString("Attribute Index")
        comboBox.addString("Attribute/Component Index")
        comboBox.selectString("Disabled")   # Textures disabled by default


def updateButtonMethod(noeWnd, controlId, wParam, lParam):
    reload3dModel(noeWnd)
    return True


class PostVsUpdateControl(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        self.updateButtonIdx   = noeWnd.createButton("Update", self.xpos + 0, self.ypos + 0, 96, 32, updateButtonMethod, True)
        self.autoReloadFlagIdx = noeWnd.createCheckBox("Auto Reload on FOV change", self.xpos + 120, self.ypos + 0, 216, 32)
        self.regCtrl(self.updateButtonIdx)
        self.regCtrl(self.autoReloadFlagIdx)

    def getOptions(self, options):
        options.autoReload = False
        if self.noeWnd.getControlByIndex(self.autoReloadFlagIdx).isChecked():
            options.autoReload = True
        return


class PreVsUpdateControl(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        self.updateButtonIdx = noeWnd.createButton("Update", self.xpos + 0, self.ypos + 0, 96, 32, updateButtonMethod, True)
        self.regCtrl(self.updateButtonIdx)

    def getOptions(self, options):
        return




class PositionPostVsLoadReprojFull(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        self.spinBoxGrp = createSpinBoxGroup(noeWnd, "FOV_Y:", xpos + 0, ypos + 0, 70, 32, 0, 180, False, 45, fovSpinBoxMethodCallback)
        self.regCtrl(self.spinBoxGrp)

        setattr(noeWnd, 'spinBoxEditId',  self.spinBoxGrp.edit.controlId)
        #writeLog('Full_spinEditId={}'.format(self.spinBoxGrp.edit.controlId));

        self.widthEdit = LabelAndEditGroup(noeWnd, "Width", "1024", xpos + 0, ypos + 32, 100, 28)
        self.regCtrl(self.widthEdit)

        self.heightEdit = LabelAndEditGroup(noeWnd, "Height", "768", xpos + 0, ypos + 64, 100, 28)
        self.regCtrl(self.heightEdit)

        self.nearEdit = LabelAndEditGroup(noeWnd, "Near", "0.01", xpos + 0, ypos + 100, 100, 28)
        self.regCtrl(self.nearEdit)

        self.farEdit = LabelAndEditGroup(noeWnd, "Far", "1000", xpos + 0, ypos + 132, 100, 28)
        self.regCtrl(self.farEdit)

    def calcProjMat(self):
        fov      = float(self.spinBoxGrp.getText())
        width    = float(self.widthEdit.getText())
        height   = float(self.heightEdit.getText())
        nearDist = float(self.nearEdit.getText())
        farDist  = float(self.farEdit.getText())
        return nrtools.perspMatFovLH(fov, width, height, nearDist, farDist)

    def getOptions(self, options):
        options.posPostVs.transformMode = nrimp.PositionTransformMode.Matrix
        options.posPostVs.projMat = self.calcProjMat()
        return


class PositionPostVsLoadReprojFov(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        self.spinBoxGrp = createSpinBoxGroup(noeWnd, "FOV_Y:", xpos + 0, ypos + 0, 70, 32, 0, 360, False, 45, fovSpinBoxMethodCallback)
        self.regCtrl(self.spinBoxGrp)

        setattr(noeWnd, 'spinBoxEditId',  self.spinBoxGrp.edit.controlId)
        #writeLog('Fov_spinEditId={}'.format(self.spinBoxGrp.edit.controlId));

    def getOptions(self, options):
        options.posPostVs.transformMode = nrimp.PositionTransformMode.FOV
        options.posPostVs.fovY = float(self.spinBoxGrp.getText())
        return


class PositionPostVsLoadMatrixFromLog(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        self.matrix = LabelAndEditGroup(noeWnd, "Matrix:", "[[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0],[0, 0, 0, 1]]", xpos + 0, ypos + 0, 300, 28)
        self.regCtrl(self.matrix)
        self.transposeIdx = noeWnd.createCheckBox("Transpose", self.xpos + 0, self.ypos + 32, 100, 32)
        self.regCtrl(self.transposeIdx)

    def getOptions(self, options):
        options.posPostVs.transformMode = nrimp.PositionTransformMode.Matrix
        projMat = nrtools.stringToMat44(self.matrix.getText())
        if self.noeWnd.getControlByIndex(self.transposeIdx).isChecked():
            projMat = nrtools.transposeMat(projMat)
        options.posPostVs.projMat = projMat
        return


def positionPostVsLoadComboMethod(noeWnd, controlId, wParam, lParam):
    notificationId = (wParam >> 16)
    if notificationId == noewin.CBN_SELCHANGE:
        ctrl = noeWnd.getControlByIndex(noeWnd.gui.positionLoadCombo.comboIdx)
        comboIndex = ctrl.getSelectionIndex()
        comboStr   = ctrl.getStringForIndex(comboIndex)

        if noeWnd.gui.positionLoadDlg:
            noeWnd.gui.positionLoadDlg.destroy()
            del noeWnd.gui.positionLoadDlg

        xp = g_postVsDlgX
        yp = g_postVsDlgY
        if comboStr == 'Reprojection (Full)':
            noeWnd.gui.positionLoadDlg = PositionPostVsLoadReprojFull(noeWnd, xp, yp)
        elif comboStr == 'Reprojection (FOV)':
            noeWnd.gui.positionLoadDlg = PositionPostVsLoadReprojFov(noeWnd, xp, yp)
        elif comboStr == 'Matrix From Log':
            noeWnd.gui.positionLoadDlg = PositionPostVsLoadMatrixFromLog(noeWnd, xp, yp)
        else:
            writeLog("Unknown combo index {}".format(comboStr))

    return False


class PositionPostVsLoadCombo(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        self.labelIdx = noeWnd.createStatic("Position:", xpos + 0, ypos + 5, 120, 20)
        self.comboIdx = noeWnd.createComboBox(xpos + 120, ypos + 0, 150, 64, positionPostVsLoadComboMethod)
        self.regCtrl(self.labelIdx)
        self.regCtrl(self.comboIdx)
        comboBox = noeWnd.getControlByIndex(self.comboIdx)
        comboBox.addString("Reprojection (FOV)")
        comboBox.addString("Reprojection (Full)")
        comboBox.addString("Matrix From Log")
        comboBox.selectString("Reprojection (FOV)")


###############################################################################
###############################################################################


class PositionPreVsLoadAuto(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)

    def getOptions(self, options):
        options.posPreVs.loadMode = nrimp.PositionLoadMode.Auto
        return


class PositionPreVsLoadAttribIndex(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)

        paramsDict = {}
        paramsDict['label'] = 'Position-Attribute Index'
        paramsDict['label_width'] = 160
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 0
        self.attrIndex = LabelSpin1Group(noeWnd, xpos + 0, ypos + 0, paramsDict)
        self.regCtrl(self.attrIndex)


        paramsDict = {}
        paramsDict['label'] = 'X/Y/Z-Component Index'
        paramsDict['label_width'] = 160
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 3
        paramsDict['spin0_def'] = 0
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 1
        paramsDict['spin2_min'] = 0
        paramsDict['spin2_max'] = 3
        paramsDict['spin2_def'] = 2
        self.compIndex = LabelSpin3Group(noeWnd, xpos + 0, ypos + 32, paramsDict)
        self.regCtrl(self.compIndex)

    def getOptions(self, options):
        options.posPreVs.loadMode = nrimp.PositionLoadMode.AttrComp
        options.posPreVs.x = nrimp.AttrComp(self.attrIndex.getValue(), self.compIndex.getValue(0))
        options.posPreVs.y = nrimp.AttrComp(self.attrIndex.getValue(), self.compIndex.getValue(1))
        options.posPreVs.z = nrimp.AttrComp(self.attrIndex.getValue(), self.compIndex.getValue(2))
        return


class PositionPreVsLoadAttribCompIndex(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)

        paramsDict = {}
        paramsDict['label'] = 'X-Attr./Comp. Index'
        paramsDict['label_width'] = 160
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 0
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 0
        self.posX = LabelSpin2Group(noeWnd, xpos + 0, ypos + 0, paramsDict)
        self.regCtrl(self.posX)

        paramsDict = {}
        paramsDict['label'] = 'Y-Attr./Comp. Index'
        paramsDict['label_width'] = 160
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 0
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 1
        self.posY = LabelSpin2Group(noeWnd, xpos + 0, ypos + 32, paramsDict)
        self.regCtrl(self.posY)

        paramsDict = {}
        paramsDict['label'] = 'Z-Attr./Comp. Index'
        paramsDict['label_width'] = 160
        paramsDict['spin0_min'] = 0
        paramsDict['spin0_max'] = 64
        paramsDict['spin0_def'] = 0
        paramsDict['spin1_min'] = 0
        paramsDict['spin1_max'] = 3
        paramsDict['spin1_def'] = 2
        self.posZ = LabelSpin2Group(noeWnd, xpos + 0, ypos + 64, paramsDict)
        self.regCtrl(self.posZ)

    def getOptions(self, options):
        options.posPreVs.loadMode = nrimp.PositionLoadMode.AttrComp
        options.posPreVs.x = nrimp.AttrComp(self.posX.getValue(0), self.posX.getValue(1))
        options.posPreVs.y = nrimp.AttrComp(self.posY.getValue(0), self.posY.getValue(1))
        options.posPreVs.z = nrimp.AttrComp(self.posZ.getValue(0), self.posZ.getValue(1))
        return


def positionPrevsLoadComboMethod(noeWnd, controlId, wParam, lParam):
    notificationId = (wParam >> 16)
    if notificationId == noewin.CBN_SELCHANGE:
        ctrl = noeWnd.getControlByIndex(noeWnd.gui.positionLoadCombo.comboIdx)
        comboIndex = ctrl.getSelectionIndex()
        comboStr   = ctrl.getStringForIndex(comboIndex)

        #writeLog("geometryCombo. comboIndex={:d}".format(comboIndex))
        #writeLog("texturingParametersComboMethod. comboStr={:s}".format(comboStr))

        if noeWnd.gui.positionLoadDlg:
            noeWnd.gui.positionLoadDlg.destroy()
            del noeWnd.gui.positionLoadDlg

        xp = g_preVsDlgX
        yp = g_preVsDlgY
        if comboStr == 'Auto':
            noeWnd.gui.positionLoadDlg = PositionPreVsLoadAuto(noeWnd, xp, yp)
        elif comboStr == 'Attribute Index':
            noeWnd.gui.positionLoadDlg = PositionPreVsLoadAttribIndex(noeWnd, xp, yp)
        elif comboStr == 'Attribute/Component Index':
            noeWnd.gui.positionLoadDlg = PositionPreVsLoadAttribCompIndex(noeWnd, xp, yp)
        else:
            writeLog("Unknown combo index {}".format(comboStr))
    return False


class PositionPreVsLoadCombo(ControlGroupBase):
    def __init__(self, noeWnd, xpos, ypos):
        super().__init__(noeWnd, xpos, ypos)
        self.labelIdx = noeWnd.createStatic("Position:", xpos + 0, ypos + 5, 150, 20)
        self.comboIdx = noeWnd.createComboBox(xpos + 120, ypos + 0, 200, 20, positionPrevsLoadComboMethod)
        self.regCtrl(self.labelIdx)
        self.regCtrl(self.comboIdx)

        comboBox = noeWnd.getControlByIndex(self.comboIdx)
        comboBox.addString("Auto")
        comboBox.addString("Attribute Index")
        comboBox.addString("Attribute/Component Index")
        comboBox.selectString("Auto")



###############################################################################
def testWindowProc(hWnd, message, wParam, lParam):
    #writeLog('Message {:d}'.format(message))
    if message == noewin.WM_PAINT:
        noeWnd = noewin.getNoeWndForHWnd(hWnd)
        ps = noewin.PAINTSTRUCT()
        rect = noewin.RECT()
        hDC = noewin.user32.BeginPaint(hWnd, byref(ps))
        oldFont = None
        if noeWnd.hFont:
            oldFont = noewin.gdi32.SelectObject(hDC, noeWnd.hFont)  
        
        noewin.user32.GetClientRect(hWnd, byref(rect))
        noewin.user32.DrawTextW(hDC, "", -1, byref(rect), noewin.DT_SINGLELINE | noewin.DT_CENTER | noewin.DT_VCENTER)
        noewin.user32.EndPaint(hWnd, byref(ps))
        
        if oldFont:
            noewin.gdi32.SelectObject(hDC, oldFont)
        return 0
    if message == noewin.WM_CLOSE:
        #writeLog('WM_CLOSE')
        options = nrnoeimp.getOptions()
        if options.noeWnd:
            options.noeWnd.closeWindow()
            options.noeWnd = None
    return noewin.defaultWindowProc(hWnd, message, wParam, lParam)


def getTexcoordLoadOptions(noeWnd, gui, options):
    options.texCoord.useExtraUV = False
    if noeWnd.getControlByIndex(gui.texcoordLoadCombo.checkboxIdx).isChecked():
        options.texCoord.useExtraUV = True
    options.texCoord.textureSlotIdx = gui.texcoordLoadCombo.texSlotIdx.getValue()
    gui.texcoordLoadDlg.getOptions(options)


class PostVsImportGui(object):
    def __init__(self, noeWnd):        
        self.noeWnd = noeWnd

        self.updateControl = PostVsUpdateControl(noeWnd, 10, 10)

        self.positionLoadDlg   = PositionPostVsLoadReprojFov(noeWnd, g_postVsDlgX, g_postVsDlgY)      # Default
        self.positionLoadCombo = PositionPostVsLoadCombo(noeWnd, g_postVsComboX, g_postVsComboY)

        self.texcoordLoadDlg   = TexcoordLoadDisabled(noeWnd, g_texcoordDlgX, g_texcoordDlgY)         # Default
        self.texcoordLoadCombo = TexcoordLoadCombo(noeWnd, g_texcoordComboX, g_texcoordComboY, True)

    def getOptions(self, options):
        self.updateControl.getOptions(options)
        self.positionLoadDlg.getOptions(options)
        getTexcoordLoadOptions(self.noeWnd, self, options)


# World space import UI
def postVsImportGuiMethod(toolIndex):
    setRipperDirectory()

    writeLog("PostVs space gui create")

    options = nrnoeimp.getOptions()
    if options.noeWnd:
        options.noeWnd.closeWindow()
        options.noeWnd = None


    noeWnd = noewin.NoeUserWindow("Ninja Ripper 2 World Space Import {}".format(g_ver), "NinjaRipper2WorldSpaceImportWindowClass", g_mainWindowW, g_mainWindowH, testWindowProc)
    #offset a bit into the noesis window
    noeWindowRect = noewin.getNoesisWindowRect()
    if noeWindowRect:
        windowMargin = 64
        noeWnd.x = noeWindowRect[0] + windowMargin
        noeWnd.y = noeWindowRect[1] + windowMargin
    if not noeWnd.createWindow():
        print("Failed to create window.")
        return 0

    noeWnd.setFont("Arial", 14)

    options.importType = nrnoeimp.ImportType.PostVs
    options.noeWnd = noeWnd
    gui = PostVsImportGui(noeWnd)
    setattr(noeWnd, 'gui', gui)
    return 0


##################################################################


class PreVsImportGui(object):
    def __init__(self, noeWnd):        
        self.noeWnd = noeWnd

        self.updateControl = PreVsUpdateControl(noeWnd, 10, 10)
        
        self.positionLoadDlg   = PositionPreVsLoadAuto(noeWnd, g_preVsDlgX, g_preVsDlgY)            # Default
        self.positionLoadCombo = PositionPreVsLoadCombo(noeWnd, g_preVsComboX, g_preVsComboY)

        self.texcoordLoadDlg   = TexcoordLoadDisabled(noeWnd, g_texcoordDlgX, g_texcoordDlgY)       # Default
        self.texcoordLoadCombo = TexcoordLoadCombo(noeWnd, g_texcoordComboX, g_texcoordComboY, True)

    def getOptions(self, options):
        self.updateControl.getOptions(options)
        self.positionLoadDlg.getOptions(options)
        getTexcoordLoadOptions(self.noeWnd, self, options)

# Local space import UI
def preVsImportGuiMethod(toolIndex):
    setRipperDirectory()

    writeLog("PreVs space gui create")

    options = nrnoeimp.getOptions()
    if options.noeWnd:
        options.noeWnd.closeWindow()
        options.noeWnd = None

    noeWnd = noewin.NoeUserWindow("Ninja Ripper 2 Local Space Import {}".format(g_ver), "NinjaRipper2LocalSpaceImportWindowClass", g_mainWindowW, g_mainWindowH, testWindowProc)
    #offset a bit into the noesis window
    noeWindowRect = noewin.getNoesisWindowRect()
    if noeWindowRect:
        windowMargin = 64
        noeWnd.x = noeWindowRect[0] + windowMargin
        noeWnd.y = noeWindowRect[1] + windowMargin
    if not noeWnd.createWindow():
        print("Failed to create window.")
        return 0

    noeWnd.setFont("Arial", 14)

    options.importType = nrnoeimp.ImportType.PreVs
    options.noeWnd = noeWnd
    gui = PreVsImportGui(noeWnd)
    setattr(noeWnd, 'gui', gui)
    return 0


##################################################################


def getOptionsFromGui(noeWnd, options):
    if hasattr(noeWnd, 'gui'):
        if noeWnd.gui:
            noeWnd.gui.getOptions(options)


def fovSpinBoxMethodCallback(noeWnd, controlId, wParam, lParam):
    notificationId = (wParam >> 16)
    #writeLog("fovSpinBoxMethodCallback controlId={} wParam={}  lParam={}".format(controlId, wParam, lParam))

    if hasattr(noeWnd, 'spinBoxEditId'):
        if controlId == noeWnd.spinBoxEditId:
            options = nrnoeimp.getOptions()
            getOptionsFromGui(noeWnd, options)
            if options.autoReload:
                reload3dModel(noeWnd)

    return False
