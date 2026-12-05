import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

Item {
    component FileSection: ColumnLayout {
        id: section
        property string heading
        property string filePath
        property bool busy: false
        signal choose()
        spacing: 2
        RowLayout {
            Layout.fillWidth: true
            Text { text: heading; color: Theme.text; font.weight: Font.DemiBold }
            Item { Layout.fillWidth: true }
            IconButton {
                objectName: section.objectName + "Button"
                symbol: "folder"; tip: "选择" + heading + "文件"
                enabled: !busy
                onClicked: section.choose()
            }
        }
        Text {
            Layout.fillWidth: true
            text: busy ? "正在提取 PPT 第一张画面…" : filePath.length ? filePath : "尚未选择文件"
            textFormat: Text.PlainText
            color: Theme.muted; font.pixelSize: 12; elide: Text.ElideMiddle
            HoverHandler { id: fileHover }
            ToolTip.visible: truncated && fileHover.hovered
            ToolTip.text: text
        }
    }
    RowLayout {
        id: columns
        anchors.fill: parent
        spacing: 18
        Panel {
            id: libraryPanel
            Layout.fillWidth: true; Layout.preferredWidth: 300; Layout.fillHeight: true
            MediaLibrary { anchors.fill: parent; anchors.margins: 12 }
        }
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 300; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "节目单"; color: Theme.text; font.weight: Font.DemiBold }
                    Text { text: stage.rows.length; color: Theme.muted; font.pixelSize: 12 }
                    Item { Layout.fillWidth: true }
                    IconButton {
                        symbol: "trash"; tip: "清空节目单"; destructive: true
                        enabled: stage.rows.length > 0
                        onClicked: clearDialog.open()
                    }
                }
                Rundown { Layout.fillWidth: true; Layout.fillHeight: true; editing: true }
            }
        }
        Flickable {
            id: details
            Layout.fillWidth: true; Layout.preferredWidth: 390; Layout.fillHeight: true
            contentWidth: width; contentHeight: detailContent.height
            clip: true; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ColumnLayout {
                id: detailContent
                width: details.width
                height: Math.max(implicitHeight, details.height)
                spacing: 0
                FileSection {
                    objectName: "mainSlidesSection"
                    Layout.fillWidth: true
                    heading: "主幻灯片"; filePath: stage.preferences.mainSlidesPath
                    onChoose: stage.chooseMainSlides()
                }
                Item { Layout.minimumHeight: 10; Layout.maximumHeight: 10 }
                FileSection {
                    objectName: "standbySection"
                    Layout.fillWidth: true
                    heading: "待机画面"; filePath: stage.preferences.standbySource
                    busy: stage.preferences.standbyBusy
                    onChoose: stage.chooseStandby()
                }
                Item { Layout.fillHeight: true; Layout.minimumHeight: 22 }
                AssetPreview { objectName: "editorAssetPreview"; Layout.fillWidth: true }
                Item { Layout.fillHeight: true; Layout.minimumHeight: 22 }
                Panel {
                    objectName: "editorPlaybackSettings"
                    Layout.fillWidth: true; Layout.preferredHeight: settingsForm.implicitHeight + 28
                    ColumnLayout {
                        id: settingsForm
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
                        opacity: stage.selected.kind === "cue" ? 1 : 0
                        enabled: stage.selected.kind === "cue"
                        spacing: 10
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "替换此项目"; color: Theme.muted; font.pixelSize: endAction.font.pixelSize }
                            Item { Layout.fillWidth: true }
                            IconButton {
                                objectName: "replaceMediaButton"
                                symbol: "folder"; tip: "替换此项目"
                                onClicked: stage.replaceSelectedMedia()
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            Text { text: "播放结束时"; color: Theme.muted; font.pixelSize: endAction.font.pixelSize }
                            Item { Layout.fillWidth: true }
                            StageCombo {
                                id: endAction
                                objectName: "endActionCombo"
                                readonly property var modes: stage.selected.mediaKind === "image"
                                                             ? ["ppt", "next"] : ["ppt", "next", "hold", "loop"]
                                model: stage.selected.mediaKind === "image"
                                       ? ["切回 PPT", "续播下项"] : ["切回 PPT", "续播下项", "定格尾帧", "循环播放"]
                                readonly property real optionWidth: Math.max(optionMetrics.advanceWidth("切回 PPT"), optionMetrics.advanceWidth("续播下项"))
                                Layout.preferredWidth: optionWidth + 72
                                font.pixelSize: 13
                                currentIndex: Math.max(0, modes.indexOf(stage.selected.mode))
                                onActivated: stage.edit("mode", modes[currentIndex])
                                Accessible.name: "播放结束时"
                                FontMetrics { id: optionMetrics; font: endAction.font }
                                contentItem: Text {
                                    text: endAction.displayText
                                    leftPadding: 10; rightPadding: 30
                                    color: Theme.text; verticalAlignment: Text.AlignVCenter
                                    font.family: endAction.font.family; font.pixelSize: endAction.font.pixelSize
                                    font.letterSpacing: Math.max(0, (endAction.optionWidth - optionMetrics.advanceWidth(text)) / Math.max(1, text.length - 1))
                                }
                                delegate: ItemDelegate {
                                    required property int index
                                    required property string modelData
                                    width: endAction.width
                                    highlighted: endAction.highlightedIndex === index
                                    contentItem: Text {
                                        text: modelData; color: Theme.text
                                        font.family: endAction.font.family; font.pixelSize: endAction.font.pixelSize
                                        font.letterSpacing: Math.max(0, (endAction.optionWidth - optionMetrics.advanceWidth(text)) / Math.max(1, text.length - 1))
                                    }
                                    background: Rectangle { radius: 6; color: parent.highlighted ? Theme.selected : Theme.surface }
                                }
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: stage.selected.kind === "none"; text: "单击素材查看预览和设置"
                        color: Theme.muted; font.pixelSize: 13
                    }
                }
            }
        }
    }
    IconButton {
        objectName: "addAllMediaButton"
        x: libraryPanel.x + libraryPanel.width + (columns.spacing - width) / 2
        y: (columns.height - height) / 2; z: 10; symbol: "arrow-right"
        tip: stage.selected.kind === "cue" && !stage.selected.entryId
             ? "将选中素材追加到节目单" : "按默认顺序将全部素材追加到节目单"
        accent: true
        onClicked: stage.addSelectedOrAllMedia()
        background: Rectangle { radius: 8; color: parent.hovered ? Theme.selected : Theme.surface; border.color: Theme.border }
    }
    ConfirmDialog {
        id: clearDialog
        objectName: "rundownClearDialog"
        title: "清空节目单"
        message: "移除节目单中的全部条目？素材和播放设置会保留。"
        confirmText: "清空"
        onAccepted: stage.clearRundown()
    }
}
