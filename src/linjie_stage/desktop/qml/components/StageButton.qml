import QtQuick
import QtQuick.Controls

Button {
    id: control
    property bool primary: false
    hoverEnabled: true
    implicitHeight: 34
    leftPadding: 12
    rightPadding: 12
    opacity: enabled ? 1 : 0.45

    contentItem: Text {
        text: control.text
        font: control.font
        color: control.primary ? "white" : Theme.text
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 6
        color: control.primary
            ? (control.down ? Theme.primaryPressed : control.hovered ? Theme.primaryHover : Theme.primary)
            : (control.down ? Theme.pressed : control.hovered ? Theme.hover : Theme.surface)
        border.color: control.visualFocus ? Theme.accent
            : control.primary ? "transparent" : Theme.outline
    }
}
