
########################################################################
# Maya   Comment                        Tested
########################################################################
# 2026                                  +
# 2025                                  +
# 2024                                  -
# 2023                                  +
# 2022                                  +
# 2021                                  -
# 2020.2                                +
# 2020.1                                -
# 2020                                  -
# 2019                                  -
# 2018                                  -
# 2016                                  -
# 2017                                  -
# 2015                                  -
# 2014                                  -
# 2013                                  -


import inspect, os, sys

import maya.api.OpenMaya as OpenMaya
import maya.mel as mel
import maya.cmds as cmds

from maya import OpenMaya as om

#import pymel.core as pm

import_nrVersion = '1.5'


#gproc = 'global proc string globFileMenu(){global string $gMainFileMenu; return $gMainFileMenu;}'

##gMainFileMenu = pm.language.melGlobals['gMainFileMenu']
gMainFileMenu = mel.eval('global proc string globFileMenu(){global string $gMainFileMenu; return $gMainFileMenu;} globFileMenu();')


# Using the Maya Python API 2.0.
def maya_useNewAPI():
    pass


# Import only when a menu item is actually used, so we don't spend time during Maya
# load importing scripts that aren't being used.
def doImportWorld(unused):
    print("Import world space")
    import import_nr.import_nr as nr
    nr.setVersionString(import_nrVersion)
    nr.importWorld()

def doImportLocal(unused):
    print("Import local space")
    import import_nr.import_nr as nr
    nr.setVersionString(import_nrVersion)
    nr.importLocal()


class PluginMenu(object):
    def add_menu_items(self):
        # Work around Python forgetting to define __file__ for files run with execfile().
        filename = os.path.abspath(inspect.getsourcefile(lambda: 0))
        installation_path = os.path.dirname(filename)

        # Add this directory to the Python path.
        if installation_path not in sys.path:
            sys.path.append(installation_path)

        # Make sure the file menu is built.
        #mel.eval('buildFileMenu')
        mel.eval("buildFileMenu()")

        #pm.setParent(gMainFileMenu, menu=True)
        cmds.setParent(gMainFileMenu, menu=True)

        # In case this has already been created, remove the old one.  Maya is a little silly
        # here and throws an error if it doesn't exist, so just ignore that if it happens.
        try:
            #pm.deleteUI('zNinjaRipperImport_Top', menuItem=True)
            cmds.deleteUI('zNinjaRipperImport_Top', menuItem=True)
        except RuntimeError:
            pass

        # Add menu items.
        #pm.menuItem('zNinjaRipperImport_Top', label='Ninja Ripper 2 Importer', subMenu=True, tearOff=True, insertAfter='exportActiveFileOptions')
        #pm.menuItem('zNinjaRipperImport_ImportWorld', label='Import World Space', command=doImportWorld)
        #pm.menuItem('zNinjaRipperImport_ImportLocal', label='Import Local Space', command=doImportLocal)


        cmds.menuItem('zNinjaRipperImport_Top', label='Ninja Ripper 2 Importer', subMenu=True, tearOff=True, insertAfter='exportActiveFileOptions')
        cmds.menuItem('zNinjaRipperImport_ImportWorld', label='Import World Space', command=doImportWorld)
        cmds.menuItem('zNinjaRipperImport_ImportLocal', label='Import Local Space', command=doImportLocal)

        #pm.setParent("..", menu=True)
        cmds.setParent("..", menu=True)

    def remove_menu_items(self):
        try:
            #pm.deleteUI('zNinjaRipperImport_Top', menuItem=True)
            cmds.deleteUI('zNinjaRipperImport_Top', menuItem=True)
        except RuntimeError:
            pass


menu = PluginMenu()
def initializePlugin(mobject):
    pluginFn = OpenMaya.MFnPlugin(mobject, 'black_ninja', import_nrVersion, 'Any')
    menu.add_menu_items()

def uninitializePlugin(mobject):
    pluginFn = OpenMaya.MFnPlugin(mobject, 'black_ninja', import_nrVersion, 'Any')
    menu.remove_menu_items()
