import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(420, parent.width - 48)
    modal: true
    padding: 24
    topPadding: 4
    bottomPadding: 12
    property string message: ""
    property string confirmText: "确认"
    background: Rectangle { radius: 18; color: Theme.surface; border.color: Theme.border }
    Overlay.modal: Rectangle { color: "#662c2924" }
    header: Item {
        implicitHeight: 68
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 24; anchors.rightMargin: 16
            Text { Layout.fillWidth: true; text: dialog.title; color: Theme.text; font.pixelSize: 18; font.weight: Font.DemiBold }
            IconButton { symbol: "close"; tip: "关闭"; onClicked: dialog.reject() }
        }
    }
    contentItem: Text { text: dialog.message; color: Theme.muted; wrapMode: Text.Wrap; font.pixelSize: 13; lineHeight: 1.55 }
    footer: Item {
        implicitHeight: 68
        RowLayout {
            anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.rightMargin: 24; anchors.bottomMargin: 20; spacing: 10
            StageButton { text: "取消"; implicitWidth: 82; implicitHeight: 36; onClicked: dialog.reject() }
            StageButton { text: dialog.confirmText; primary: true; implicitWidth: 82; implicitHeight: 36; onClicked: dialog.accept() }
        }
    }
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140 }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: 160; easing.type: Easing.OutCubic }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 100 } }
}
