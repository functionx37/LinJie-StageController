import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    objectName: "audioMatchDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(660, parent.width - 40)
    height: Math.min(600, parent.height - 40)
    modal: true
    padding: 24
    topPadding: 0
    bottomPadding: 0
    closePolicy: matchState.busy ? Popup.NoAutoClose : Popup.CloseOnEscape
    readonly property var matcher: stage.audioMatch
    readonly property var matchState: matcher.state
    readonly property bool done: matchState.phase === "done"
    readonly property bool scanning: matchState.phase === "scan"
    readonly property bool preparing: matchState.phase === "prepare"
    readonly property bool playing: stage.playback.state === "running" && stage.playback.playing && !stage.playback.ppt

    background: Rectangle { radius: 18; color: Theme.surface; border.color: Theme.border }
    Overlay.modal: Rectangle { color: "#662c2924" }

    ListModel { id: materials }
    function syncRows() {
        let rows = matcher.state.rows
        if (materials.count !== rows.length) materials.clear()
        for (let i = 0; i < rows.length; ++i) {
            let r = rows[i]
            let data = {filePath: r.path, title: r.title, kind: r.kind, hint: r.hint,
                        selected: r.selected, eligible: r.eligible, status: r.status,
                        volume: r.volume}
            if (i >= materials.count) materials.append(data)
            else materials.set(i, data)
        }
    }
    onOpened: syncRows()
    onClosed: matcher.cancel()
    Connections { target: dialog.matcher; function onChanged() { dialog.syncRows() } }

    header: Item {
        implicitHeight: 80
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 24; anchors.rightMargin: 16
            spacing: 12
            Rectangle {
                Layout.preferredWidth: 36; Layout.preferredHeight: 36
                color: Theme.selected; radius: 11
                Image { anchors.centerIn: parent; width: 20; height: 20; source: "../icons/spark.svg" }
            }
            Text {
                Layout.fillWidth: true
                text: "自动音量匹配"; color: Theme.text
                font.pixelSize: 20; font.weight: Font.DemiBold
            }
            IconButton {
                objectName: "closeAudioMatchButton"
                symbol: "close"; tip: dialog.matchState.busy ? "取消并关闭" : "关闭"
                onClicked: dialog.close()
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: 14
        Text {
            Layout.fillWidth: true
            visible: !dialog.done
            text: "让素材切换时，声音大小更接近。"
            color: Theme.text; font.pixelSize: 15; font.weight: Font.Medium
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !dialog.done
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: "已选 " + dialog.matchState.selected + " / " + materials.count + " 个素材"
                color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold
            }
            StageButton {
                objectName: "audioMatchSelectAll"
                text: "全选"; implicitHeight: 28
                enabled: dialog.matchState.phase === "choose"
                onClicked: dialog.matcher.selectAll(true)
            }
            StageButton {
                text: "清空"; implicitHeight: 28
                enabled: dialog.matchState.phase === "choose"
                onClicked: dialog.matcher.selectAll(false)
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true
            visible: !dialog.done
            color: Theme.field; radius: 10; border.color: Theme.border
            ListView {
                id: list
                objectName: "audioMatchList"
                anchors.fill: parent; anchors.margins: 1
                model: materials
                clip: true; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                delegate: ItemDelegate {
                    id: row
                    required property int index
                    required property string title
                    required property string filePath
                    required property string kind
                    required property string hint
                    required property string status
                    required property bool selected
                    required property bool eligible
                    required property real volume
                    readonly property bool selectable: eligible || status === "pending"
                    readonly property bool warning: status === "quiet" || volume === 0
                    width: list.width; height: 70
                    padding: 12
                    enabled: !dialog.preparing
                    onClicked: if (selectable) dialog.matcher.select(index, !selected)
                    background: Rectangle {
                        color: row.hovered ? Theme.hover : row.selected ? Theme.surface : "transparent"
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
                    }
                    contentItem: RowLayout {
                        spacing: 12
                        StageCheck {
                            objectName: "audioMatchCheck" + row.index
                            checked: row.selected; enabled: row.selectable
                            Accessible.name: row.title
                            onClicked: dialog.matcher.select(row.index, checked)
                        }
                        Image {
                            Layout.preferredWidth: 20; Layout.preferredHeight: 20
                            source: "../icons/" + (row.kind === "audio" ? "music" : "film") + ".svg"
                            opacity: row.eligible ? 0.85 : 0.4
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 4
                            Text {
                                Layout.fillWidth: true
                                text: row.title; textFormat: Text.PlainText
                                color: Theme.text; font.pixelSize: 13; elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: row.hint; textFormat: Text.PlainText
                                color: row.warning ? Theme.warning : Theme.muted
                                font.pixelSize: 11; elide: Text.ElideRight
                            }
                        }
                        Text {
                            text: row.status === "pending" ? "检查中" : !row.eligible ? "跳过"
                                  : row.warning ? "请留意" : "就绪"
                            color: row.warning ? Theme.warning : Theme.muted
                            font.pixelSize: 11
                        }
                    }
                    ToolTip.visible: hovered
                    ToolTip.text: filePath + "\n" + hint
                    ToolTip.delay: 700
                }
                Text {
                    anchors.centerIn: parent
                    width: parent.width - 40
                    visible: materials.count === 0
                    text: "还没有可匹配的音视频\n先将文件添加到素材库，再来试试。"
                    horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                    color: Theme.muted; font.pixelSize: 13; lineHeight: 1.7
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: !dialog.done && (dialog.matchState.busy || dialog.playing || dialog.matchState.message.length > 0)
            spacing: 7
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 4
                visible: dialog.matchState.busy
                radius: 2; color: Theme.selected
                Rectangle {
                    width: parent.width * dialog.matchState.progress
                    height: parent.height; radius: 2; color: Theme.accent
                    Behavior on width { NumberAnimation { duration: 120 } }
                }
            }
            Text {
                Layout.fillWidth: true
                text: dialog.playing ? "当前正在播放，请先暂停后再开始匹配。" : dialog.matchState.message
                textFormat: Text.PlainText; elide: Text.ElideMiddle
                color: dialog.playing ? Theme.warning : Theme.muted; font.pixelSize: 12
            }
        }
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            visible: dialog.done
            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(400, parent.width)
                spacing: 18
                Rectangle {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: 64; Layout.preferredHeight: 64
                    radius: 32; color: Theme.selected
                    Image { anchors.centerIn: parent; width: 30; height: 30; source: "../icons/check.svg" }
                }
                Text {
                    Layout.fillWidth: true
                    text: dialog.matchState.resultCount === 0 ? "没有调整素材"
                          : stage.canUndoAudioMatch ? "音量已设好" : "已恢复原音量"
                    horizontalAlignment: Text.AlignHCenter
                    color: Theme.text; font.pixelSize: 22; font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true; text: dialog.matchState.message
                    horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                    color: Theme.muted; font.pixelSize: 13; lineHeight: 1.6
                }
            }
        }
    }

    footer: Item {
        implicitHeight: 80
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 24; anchors.rightMargin: 24
            spacing: 10
            Item { Layout.fillWidth: true }
            StageButton {
                objectName: "undoAudioMatchButton"
                visible: dialog.done && stage.canUndoAudioMatch
                text: "撤销本次匹配"
                onClicked: stage.undoAudioMatch()
            }
            StageButton {
                visible: !dialog.done
                text: dialog.matchState.busy ? "取消" : "暂不调整"
                onClicked: dialog.close()
            }
            StageButton {
                objectName: "startAudioMatchButton"
                text: dialog.done ? "完成" : dialog.scanning ? "正在检查…" : dialog.preparing ? "正在匹配…" : "开始匹配"
                primary: true; implicitWidth: 110; implicitHeight: 36
                enabled: dialog.done || (dialog.matchState.phase === "choose" && dialog.matchState.selected > 0 && !dialog.playing)
                onClicked: dialog.done ? dialog.close() : stage.startAudioMatch()
            }
        }
    }
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140 }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: 160; easing.type: Easing.OutCubic }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 100 } }
}
