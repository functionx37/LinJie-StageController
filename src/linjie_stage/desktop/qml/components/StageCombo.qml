import QtQuick
import QtQuick.Controls

ComboBox {
    id: control
    implicitHeight: 38
    hoverEnabled: true
    background: Rectangle {
        radius: 8
        color: control.down ? Theme.pressed : control.hovered ? Theme.hover : Theme.surface
        border.color: control.activeFocus ? Theme.accent : Theme.outline
    }
    contentItem: Text {
        text: control.displayText
        leftPadding: 10
        rightPadding: 24
        color: Theme.text
        font: control.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Image {
        source: "../icons/down.svg"
        width: 16; height: 16
        x: control.width - width - 10
        y: (control.height - height) / 2
    }
}
