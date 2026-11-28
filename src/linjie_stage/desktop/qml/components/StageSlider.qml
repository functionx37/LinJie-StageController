import QtQuick
import QtQuick.Controls

Slider {
    id: control
    property bool showHandle: true
    implicitHeight: 28
    clip: true
    opacity: enabled ? 1 : 0.55
    // 先合成轨道与滑块再降低透明度，避免禁用时轨道透过滑块。
    layer.enabled: !enabled
    background: Rectangle {
        x: control.leftPadding
        y: control.topPadding + control.availableHeight / 2 - height / 2
        implicitWidth: 140; implicitHeight: 4
        width: Math.max(0, control.availableWidth); height: 4; radius: 2
        color: Theme.outline
        Rectangle {
            width: control.visualPosition * parent.width
            height: parent.height; radius: 2
            color: Theme.accent
        }
    }
    handle: Rectangle {
        visible: control.showHandle
        x: control.leftPadding + control.visualPosition * Math.max(0, control.availableWidth - width)
        y: control.topPadding + control.availableHeight / 2 - height / 2
        implicitWidth: 14; implicitHeight: 14; radius: 7
        width: Math.min(14, Math.max(0, control.availableWidth))
        color: control.pressed ? Theme.selected : Theme.surface
        border.color: Theme.accent
        border.width: 2
    }
}
