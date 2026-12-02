import bpy
from bpy.types import Panel

from . import HumanoidAnimationExporter, BoneCollectionExporter, FbxExporter, HoCameraExport, StlExporter


def reg_props():
    return


def ureg_props():
    return


cls = []


def register():
    FbxExporter.register()
    HumanoidAnimationExporter.register()
    StlExporter.register()
    HoCameraExport.register()
    BoneCollectionExporter.register()

    for i in cls:
        bpy.utils.register_class(i)
    reg_props()


def unregister():
    BoneCollectionExporter.unregister()
    HoCameraExport.unregister()
    StlExporter.unregister()
    HumanoidAnimationExporter.unregister()
    FbxExporter.unregister()

    for i in cls:
        bpy.utils.unregister_class(i)
    ureg_props()
