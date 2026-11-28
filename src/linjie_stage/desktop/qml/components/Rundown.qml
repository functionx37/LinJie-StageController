import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ListView {
    id: list
    objectName: editing ? "editorRundown" : "performanceRundown"
    property bool editing: false
    property int insertionIndex: -1
    property real dragY: 0
    readonly property int cardHeight: editing ? 76 : 54
    readonly property int stride: cardHeight + spacing
    clip: true; spacing: editing ? 8 : 4
    model: stage.rundown
    ScrollBar.vertical: ScrollBar {}
    move: Transition { NumberAnimation { properties: "x,y"; duration: 200; easing.type: Easing.OutCubic } }
    moveDisplaced: Transition { NumberAnimation { properties: "x,y"; duration: 200; easing.type: Easing.OutCubic } }
    add: Transition { NumberAnimation { properties: "x,y"; duration: 170; easing.type: Easing.OutCubic } }
    addDisplaced: Transition { NumberAnimation { properties: "x,y"; duration: 200; easing.type: Easing.OutCubic } }
    remove: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 130 } }
    removeDisplaced: Transition { NumberAnimation { properties: "x,y"; duration: 200; easing.type: Easing.OutCubic } }
    delegate: Rectangle {
        id: card
        required property var entry
        required property int index
        width: list.width; height: list.cardHeight; radius: 10
        opacity: cardMouse.drag.active ? 0.32 : 1
        scale: cardMouse.drag.active ? 0.98 : 1
        Behavior on opacity { NumberAnimation { duration: 120 } }
        Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        color: list.editing && stage.selected.entryId === entry.id ? Theme.selected
             : !list.editing && PlaybackState.current.currentId === entry.id ? Theme.selected
             : cardHover.hovered ? Theme.hover : list.editing ? Theme.field : "transparent"
        border.color: entry.available === false ? Theme.dangerBorder : "transparent"
        Behavior on color { ColorAnimation { duration: 120 } }
        transform: Translate {
            y: list.editing && dropZone.containsDrag && index >= list.insertionIndex ? 7 : 0
            Behavior on y { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
        }
        HoverHandler { id: cardHover; blocking: false }
        Rectangle {
            width: 3; radius: 1
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 8 }
            color: Theme.accent
            visible: !list.editing && PlaybackState.current.currentId === entry.id
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: list.editing ? 12 : 16; anchors.rightMargin: list.editing ? 34 : 10
            spacing: 10
            Text { text: entry.number; color: Theme.muted; font.pixelSize: 12; font.family: "Consolas" }
            Rectangle {
                visible: list.editing
                Layout.preferredWidth: 64; Layout.preferredHeight: 46
                radius: 5; color: Theme.background; clip: true
                Image {
                    anchors.fill: parent; anchors.margins: 2
                    source: entry.thumbnail || (entry.mediaKind === "audio" ? "../icons/music.svg" : "../icons/film.svg")
                    asynchronous: true; fillMode: Image.PreserveAspectFit
                }
            }
            Text {
                text: entry.title; textFormat: Text.PlainText
                color: entry.available === false ? Theme.danger : Theme.text
                font.pixelSize: 13; elide: Text.ElideRight; Layout.fillWidth: true
                wrapMode: list.editing ? Text.Wrap : Text.NoWrap
                maximumLineCount: 2
            }
            Image { visible: entry.mode === "loop"; source: "../icons/repeat.svg"; Layout.preferredWidth: 14; Layout.preferredHeight: 14 }
        }
        MouseArea {
            id: cardMouse
            anchors.fill: parent
            cursorShape: list.editing ? (drag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : Qt.PointingHandCursor
            drag.target: list.editing ? token : null
            drag.axis: Drag.XAndYAxis
            preventStealing: list.editing
            onPressed: mouse => { if (list.editing) token.prepare(cardMouse, mouse) }
            onReleased: { if (list.editing) token.finish() }
            onCanceled: token.Drag.cancel()
            onClicked: stage.select(entry.id)
            onDoubleClicked: { if (!list.editing) stage.playCue(entry.id) }
        }
        IconButton {
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; anchors.rightMargin: 4
            width: 27; height: 27; iconSize: 17
            visible: list.editing && !cardMouse.drag.active && (cardHover.hovered || activeFocus)
            symbol: "close"; tip: "从节目单移除"; destructive: true
            onClicked: stage.removeCue(entry.id)
        }
        DragToken {
            id: token
            width: Math.min(310, card.width)
            mediaPath: card.entry.path; cueId: card.entry.id; title: card.entry.title
            thumbnail: card.entry.thumbnail || ""
            mediaKind: card.entry.mediaKind
            Drag.active: cardMouse.drag.active
        }
    }
    Text {
        anchors.centerIn: parent
        visible: list.count === 0 && !dropZone.containsDrag
        text: list.editing ? "从素材库拖入素材\n拖动卡片调整顺序" : "节目单为空"
        horizontalAlignment: Text.AlignHCenter; color: Theme.muted; font.pixelSize: 12
        lineHeight: 1.5
    }
    DropArea {
        id: dropZone
        anchors.fill: parent; enabled: list.editing
        keys: ["stage-media", "stage-cue"]
        function locate(y) {
            list.dragY = y
            list.insertionIndex = Math.max(0, Math.min(list.count, Math.floor((y + list.contentY + list.stride / 2) / list.stride)))
        }
        onEntered: drag => locate(drag.y)
        onPositionChanged: drag => locate(drag.y)
        onExited: list.insertionIndex = -1
        onDropped: drop => {
            let source = drop.source
            let target = list.insertionIndex
            list.insertionIndex = -1
            if (!source || target < 0) return
            let cueId = source.cueId
            let path = source.mediaPath
            Qt.callLater(function() {
                if (cueId) stage.moveCue(cueId, target)
                else stage.insertMedia(path, target)
            })
            drop.acceptProposedAction()
        }
    }
    Rectangle {
        z: 20; x: 5; width: list.width - 10; height: 4; radius: 2
        y: Math.max(1, Math.min(list.height - height, list.insertionIndex * list.stride - list.contentY - 2))
        opacity: list.editing && dropZone.containsDrag && list.insertionIndex >= 0 ? 1 : 0
        color: Theme.accent
        Behavior on y { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 100 } }
        Rectangle { anchors.verticalCenter: parent.verticalCenter; x: -2; width: 7; height: 7; radius: 4; color: Theme.accent }
    }
    Timer {
        interval: 30; repeat: true
        running: dropZone.containsDrag && list.contentHeight > list.height
        onTriggered: {
            let delta = list.dragY < 36 ? -10 : list.dragY > list.height - 36 ? 10 : 0
            list.contentY = Math.max(0, Math.min(list.contentHeight - list.height, list.contentY + delta))
            dropZone.locate(list.dragY)
        }
    }
}
