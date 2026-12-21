"""Small UI helpers shared by HoTools modules."""


def popup_error(operator, message):
    operator.report({'ERROR'}, message)


def draw_pose_falloff_switch(layout, context):
    wm = context.window_manager
    if not hasattr(wm, 'ho_pose_falloff_enabled'):
        return
    cell = layout.row(align=True)
    cell.alert = wm.ho_pose_falloff_enabled
    cell.prop(wm, "ho_pose_falloff_enabled", toggle=True,
              icon='PROP_ON' if wm.ho_pose_falloff_enabled else 'PROP_OFF')
