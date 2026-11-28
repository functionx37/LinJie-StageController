import QtQuick
import QtQuick.Controls

CheckBox {
    id: control
    implicitHeight: 30
    leftPadding: 2
    rightPadding: 2
    spacing: 8
    hoverEnabled: true
    opacity: enabled ? 1 : 0.46

    indicator: Rectangle {
        x: control.leftPadding
        y: (control.height - height) / 2
        width: 18; height: 18; radius: 5
        color: control.checked ? Theme.accent : control.hovered ? Theme.hover : Theme.surface
        border.color: control.checked || control.visualFocus ? Theme.accent : Theme.outline

        Text {
            anchors.centerIn: parent
            text: "✓"; color: "white"; visible: control.checked
            font.pixelSize: 13; font.bold: true
        }
    }

    contentItem: Text {
        text: control.text
        font: control.font
        color: Theme.text
        leftPadding: control.indicator.width + control.spacing
        verticalAlignment: Text.AlignVCenter
    }
}
