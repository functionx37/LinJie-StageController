import QtQuick
import QtQuick.Controls

SpinBox {
    id: control
    implicitWidth: 130
    implicitHeight: 38
    leftPadding: 30
    rightPadding: 30
    editable: true
    hoverEnabled: true
    opacity: enabled ? 1 : 0.46

    background: Rectangle {
        radius: 8
        color: Theme.surface
        border.color: control.activeFocus ? Theme.accent : Theme.outline
    }
    contentItem: TextInput {
        text: control.displayText
        font: control.font
        color: Theme.text
        selectionColor: Theme.accent
        selectedTextColor: "white"
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        readOnly: !control.editable
        validator: control.validator
        inputMethodHints: control.inputMethodHints
        selectByMouse: true
    }

    component StepIndicator: Rectangle {
        required property string glyph
        required property var step
        width: 28; height: control.height - 4; radius: 6
        y: 2
        color: step.pressed ? Theme.pressed : step.hovered ? Theme.hover : Theme.field
        Text {
            anchors.centerIn: parent
            text: parent.glyph
            color: parent.enabled ? Theme.text : Theme.outline
            font.pixelSize: 16
        }
    }
    down.indicator: StepIndicator { x: 2; glyph: "−"; step: control.down }
    up.indicator: StepIndicator { x: control.width - width - 2; glyph: "+"; step: control.up }
}
