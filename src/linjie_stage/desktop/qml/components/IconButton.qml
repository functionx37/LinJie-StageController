import QtQuick
import QtQuick.Controls

Button {
    id: root
    property string symbol: "play"
    property string tip: ""
    property bool accent: false
    property bool destructive: false
    property int iconSize: 20
    property int cornerRadius: 8

    implicitWidth: 38
    implicitHeight: 38
    padding: 6
    hoverEnabled: true
    opacity: enabled ? 1 : 0.4
    Accessible.name: tip
    ToolTip.visible: hovered && tip.length > 0
    ToolTip.text: tip
    ToolTip.delay: 600

    contentItem: Item {
        Image {
            anchors.centerIn: parent
            width: Math.min(root.iconSize, parent.width)
            height: width
            source: "../icons/" + root.symbol + ".svg"
            sourceSize.width: root.iconSize * 2
            sourceSize.height: root.iconSize * 2
            fillMode: Image.PreserveAspectFit
        }
    }
    background: Rectangle {
        radius: root.cornerRadius
        color: root.destructive && (root.hovered || root.down) ? Theme.dangerHover
             : root.down ? Theme.pressed
             : root.accent ? Theme.selected
             : root.hovered ? Theme.hover : "transparent"
        border.color: root.visualFocus ? Theme.accent : "transparent"
    }
}
