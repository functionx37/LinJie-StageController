import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

Item {
    id: libraryRoot
    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            Text { text: "素材库"; color: Theme.text; font.weight: Font.DemiBold }
            Text { text: files.count; color: Theme.muted; font.pixelSize: 12 }
            Item { Layout.fillWidth: true }
            IconButton {
                symbol: "add"
                tip: "添加素材"
                onClicked: stage.importMedia()
            }
            IconButton {
                symbol: "trash"
                tip: "清空素材库"
                destructive: true
                enabled: files.count > 0 || sources.count > 0
                onClicked: clearDialog.open()
            }
        }

        ListView {
            id: sources
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(104, count * 36 - (count > 0 ? spacing : 0))
            visible: count > 0
            model: stage.mediaSources
            clip: true
            spacing: 4
            ScrollBar.vertical: ScrollBar {}

            delegate: Rectangle {
                required property var modelData
                width: sources.width
                height: 32
                color: modelData.error ? Theme.dangerHover : Theme.field
                radius: 5

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 3
                    spacing: 3
                    Text {
                        Layout.fillWidth: true
                        text: modelData.name
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        color: modelData.error ? Theme.danger : Theme.text
                        font.pixelSize: 12
                    }
                    IconButton {
                        symbol: "folder"
                        tip: "修改路径\n" + modelData.path + (modelData.error ? "\n" + modelData.error : "")
                        implicitWidth: 27
                        implicitHeight: 27
                        iconSize: 17
                        onClicked: stage.relinkSource(modelData.id)
                    }
                    IconButton {
                        symbol: "close"
                        tip: "移除文件夹"
                        implicitWidth: 27
                        implicitHeight: 27
                        iconSize: 17
                        onClicked: stage.removeSource(modelData.id)
                    }
                }
            }
        }

        ListView {
            id: files
            objectName: "libraryFiles"
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: stage.library
            clip: true
            spacing: 5
            ScrollBar.vertical: ScrollBar { id: libraryScrollBar }
            TapHandler {
                acceptedButtons: Qt.LeftButton
                onTapped: point => {
                    if (libraryScrollBar.visible && point.position.x >= libraryScrollBar.x)
                        return
                    const position = files.mapToItem(files.contentItem, point.position.x, point.position.y)
                    if (files.indexAt(position.x, position.y) < 0)
                        stage.clearSelection()
                }
            }

            delegate: Rectangle {
                id: card
                required property var media
                readonly property bool problem: !media.available || !!media.error
                width: files.width
                height: 82
                radius: 10
                opacity: cardMouse.drag.active ? 0.32 : 1
                scale: cardMouse.drag.active ? 0.98 : 1
                Behavior on opacity { NumberAnimation { duration: 120 } }
                Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                color: stage.selected.path === media.path ? Theme.selected : problem ? Theme.dangerHover : cardHover.hovered ? Theme.hover : Theme.field
                border.color: problem ? Theme.dangerBorder : "transparent"

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    anchors.rightMargin: 33
                    spacing: 8
                    Rectangle {
                        Layout.preferredWidth: 76
                        Layout.preferredHeight: 56
                        color: Theme.background
                        radius: 4
                        Image {
                            anchors.fill: parent
                            anchors.margins: 2
                            source: media.thumbnail || (media.kind === "audio" ? "icons/music.svg" : "icons/film.svg")
                            fillMode: Image.PreserveAspectFit
                            asynchronous: true
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Text {
                            Layout.fillWidth: true
                            text: media.title || media.name
                            textFormat: Text.PlainText
                            color: card.problem ? Theme.danger : Theme.text
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                        Text {
                            Layout.fillWidth: true
                            text: {
                                if (!media.available) return "文件已删除或移动"
                                if (media.error) return media.error
                                if (!media.ready) return "正在检查…"
                                let kind = ({video: "视频", audio: "音频", image: "图片"})[media.kind]
                                if (!media.duration) return kind
                                let minutes = Math.floor(media.duration / 60000)
                                let seconds = Math.floor(media.duration / 1000 % 60)
                                return kind + " · " + minutes + ":" + seconds.toString().padStart(2, "0")
                            }
                            color: card.problem ? Theme.danger : Theme.muted
                            font.pixelSize: 10
                            elide: Text.ElideRight
                        }
                    }
                }
                HoverHandler { id: cardHover; blocking: false }
                MouseArea {
                    id: cardMouse
                    anchors.fill: parent
                    drag.target: dragToken
                    drag.axis: Drag.XAndYAxis
                    preventStealing: true
                    cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                    onPressed: mouse => dragToken.prepare(cardMouse, mouse)
                    onClicked: stage.toggleMediaSelection(media.path)
                    onReleased: dragToken.finish()
                    onCanceled: dragToken.Drag.cancel()
                }
                DragToken {
                    id: dragToken
                    mediaPath: card.media.path
                    width: Math.min(310, card.width)
                    thumbnail: card.media.thumbnail || ""
                    mediaKind: card.media.kind
                    title: card.media.title || card.media.name
                    Drag.active: cardMouse.drag.active
                }
                IconButton {
                    id: removeButton
                    anchors.top: parent.top
                    anchors.right: parent.right
                    anchors.margins: 4
                    symbol: "close"
                    tip: "从素材库移除"
                    destructive: true
                    width: 27
                    height: 27
                    iconSize: 17
                    visible: cardHover.hovered || activeFocus
                    onClicked: stage.removeMedia(media.path)
                }
                ToolTip.visible: cardHover.hovered && !removeButton.hovered
                ToolTip.delay: 700
                ToolTip.text: media.path + (media.error ? "\n" + media.error : "") + (media.codec ? "\n" + media.codec : "")
            }

            Text {
                anchors.centerIn: parent
                visible: files.count === 0
                text: "添加文件或文件夹\n拖动素材加入节目单"
                horizontalAlignment: Text.AlignHCenter
                color: Theme.muted
                font.pixelSize: 12
            }
        }
    }

    ConfirmDialog {
        id: clearDialog
        objectName: "libraryClearDialog"
        title: "清空素材库"
        message: "移除全部素材和文件夹引用？对应的节目单条目也会移除，磁盘文件和播放设置会保留。"
        confirmText: "清空"
        onAccepted: stage.clearMedia()
    }
    DropArea {
        id: libraryDrop
        anchors.fill: parent
        property bool removing: false
        onEntered: drag => removing = !!(drag.source && drag.source.cueId)
        onExited: removing = false
        onDropped: drop => {
            removing = false
            if (drop.source && drop.source.cueId) {
                let entryId = drop.source.cueId
                Qt.callLater(function() { stage.removeCue(entryId) })
                drop.acceptProposedAction()
            } else if (drop.hasUrls) stage.importUrls(drop.urls)
        }
    }
    Rectangle {
        anchors.fill: parent; z: 20; radius: 12
        color: Theme.surface; border.color: Theme.outline
        opacity: libraryDrop.containsDrag && libraryDrop.removing ? 0.96 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 140 } }
        Column {
            anchors.centerIn: parent; spacing: 8
            Image { anchors.horizontalCenter: parent.horizontalCenter; width: 26; height: 26; source: "icons/trash.svg"; opacity: 0.7 }
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "移出节目单"; color: Theme.text; font.pixelSize: 16; font.weight: Font.DemiBold }
            Text { text: "素材与播放设置会保留"; color: Theme.muted; font.pixelSize: 12 }
        }
    }
}
