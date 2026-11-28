import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: token
    parent: Overlay.overlay
    property string mediaPath: ""
    property string cueId: ""
    property string title: ""
    property string thumbnail: ""
    property string mediaKind: "video"
    width: 280; height: 70; z: 1000
    visible: Drag.active
    scale: Drag.active ? 1.025 : 0.98
    Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    Drag.source: token
    Drag.keys: [cueId ? "stage-cue" : "stage-media"]
    Drag.hotSpot.x: width / 2; Drag.hotSpot.y: height / 2
    Drag.supportedActions: Qt.MoveAction | Qt.CopyAction
    function prepare(area, mouse) {
        let point = area.mapToItem(parent, mouse.x, mouse.y)
        x = point.x - width / 2; y = point.y - height / 2
    }
    function finish() { Drag.drop() }
    Rectangle { x: 0; y: 6; width: parent.width; height: parent.height; radius: 12; color: "#18000000" }
    Rectangle { x: 0; y: 3; width: parent.width; height: parent.height; radius: 12; color: "#10000000" }
    Rectangle { anchors.fill: parent; radius: 11; color: Theme.surface; border.color: Theme.outline }
    RowLayout {
        anchors.fill: parent; anchors.margins: 10; spacing: 12
        Rectangle {
            Layout.preferredWidth: 66; Layout.fillHeight: true
            radius: 6; color: Theme.field
            Image {
                anchors.fill: parent; anchors.margins: 3
                source: token.thumbnail || (token.mediaKind === "audio" ? "../icons/music.svg" : "../icons/film.svg")
                fillMode: Image.PreserveAspectFit
            }
        }
        Text { Layout.fillWidth: true; text: token.title; textFormat: Text.PlainText; maximumLineCount: 2; wrapMode: Text.Wrap; elide: Text.ElideRight; color: Theme.text; font.pixelSize: 13 }
    }
}
