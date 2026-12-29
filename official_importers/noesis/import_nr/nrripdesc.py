
import os
import sys
import struct

import nrfile


class RippingType:
    NoRipping = 0
    Frame     = 1
    Forced    = 2


class GraphicsAPIEnum:
    Unknown = 0
    D3D     = 1
    OpenGL  = 2
    Vulkan  = 3



class RipDescription(object):
    def __init__(self):
        self.rippingType = RippingType.NoRipping
        self.gapi = GraphicsAPIEnum.Unknown
        self.gapi_majorVer = 0
        self.gapi_minorVer = 0
        self.executable = ""
        self.width  = 1920
        self.height = 1080

    def load(self, fileName):
        if not fileName:
            return False

        res = False
        try:
            nr = nrfile.NRFile()
            if not nr.parse(fileName):
                return False

            nrmesh = nr.getMesh(0)
            if not nrmesh:
                return False

            propProp = nrmesh.getProperties(nrfile.createTag('P', 'R', 'O', 'P'))

            self.rippingType   = propProp.getValue('rippingType', RippingType.NoRipping)
            self.gapi          = propProp.getValue('gapi', GraphicsAPIEnum.Unknown)
            self.gapi_majorVer = propProp.getValue('gapi_majorVer', 0)
            self.gapi_minorVer = propProp.getValue('gapi_minorVer', 0)
            self.executable    = propProp.getValue('executable', "")
            self.width         = propProp.getValue('width',  1920)
            self.height        = propProp.getValue('height', 1080)

            res = True
        except Exception as e:
            res = False
        return res


def getRipDescFileNameFromPathList(paths):
    if (0==len(paths)):
        return None
    file = paths[0]
    if os.path.isfile(file):
        return os.path.dirname(os.path.abspath(file)) + "/ripdesc"
    elif os.path.isdir(file):
        return os.path.dirname(os.path.abspath(file)) + "/ripdesc"
    return None



def getRipDescFileNameFromFileName(file):
    if os.path.isfile(file):
        return os.path.dirname(os.path.abspath(file)) + "/ripdesc"
    elif os.path.isdir(file):
        return os.path.dirname(os.path.abspath(file)) + "/ripdesc"
    return None
