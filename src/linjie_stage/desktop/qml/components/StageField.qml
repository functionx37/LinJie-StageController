import QtQuick
import QtQuick.Controls

TextField {
    id: control
    implicitHeight: 38
    padding: 10
    color: Theme.text
    placeholderTextColor: Theme.muted
    background: Rectangle {
        radius: 8
        color: Theme.surface
        border.color: control.activeFocus ? Theme.accent : Theme.outline
    }
}
