import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ApplicationWindow {
    id: root
    objectName: "controlWindow"
    visible: true
    readonly property var workArea: stage.primaryWorkArea
    readonly property var operation: stage.shutdownState.busy ? stage.shutdownState : stage.resetState
    width: Math.round(workArea.width * Math.sqrt(2 / 3))
    height: Math.round(workArea.height * Math.sqrt(2 / 3))
    minimumWidth: Math.min(720, Math.round(workArea.width * 0.46))
    minimumHeight: Math.min(460, Math.round(workArea.height * 0.45))
    title: "临界 · Stage Controller"
    flags: Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint
           | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
    readonly property color captionColor: Theme.navigation
    readonly property color captionTextColor: Theme.text
    color: Theme.background
    font.family: "Microsoft YaHei UI"
    font.pixelSize: 14

    property int page: 0
    onPageChanged: stage.stopPreview()
    palette {
        window: Theme.background
        windowText: Theme.text
        text: Theme.text
        buttonText: Theme.text
        base: Theme.surface
        alternateBase: Theme.field
        button: Theme.field
        highlight: Theme.accent
        highlightedText: "white"
        placeholderText: Theme.muted
        mid: Theme.outline
        dark: Theme.muted
        light: Theme.hover
    }
    component SideTab: IconButton {
        id: tab
        required property int pageIndex
        accent: root.page === pageIndex
        implicitWidth: 58; implicitHeight: 57
        onClicked: if (pageIndex >= 0) root.page = pageIndex
        Rectangle {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            width: 2; height: 20; radius: 1
            color: Theme.accent
            visible: tab.accent
        }
        contentItem: ColumnLayout {
            spacing: 3
            Image {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 21; Layout.preferredHeight: 21
                source: "icons/" + tab.symbol + ".svg"
                sourceSize.width: 42; sourceSize.height: 42
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: tab.tip
                color: tab.accent ? Theme.accent : Theme.muted
                font.pixelSize: 11
                font.weight: tab.accent ? Font.DemiBold : Font.Normal
            }
        }
    }

    Shortcut { sequence: "Space"; enabled: root.page === 0 && !root.operation.busy; onActivated: stage.go() }
    Shortcut { sequence: "B"; enabled: root.page === 0 && !root.operation.busy; onActivated: stage.black() }
    Shortcut {
        sequences: ["Up", "Left", "PgUp"]
        enabled: root.page === 0 && stage.pptMode && root.active && !root.operation.busy
        onActivated: stage.pptPrevious()
    }
    Shortcut {
        sequences: ["Down", "Right", "PgDown"]
        enabled: root.page === 0 && stage.pptMode && root.active && !root.operation.busy
        onActivated: stage.pptNext()
    }
    onClosing: close => {
        close.accepted = stage.shutdownState.finished
        if (!close.accepted && !root.operation.busy) stage.quit()
    }

    Item {
        id: workspace
        anchors.fill: parent
        readonly property real contentScale: Math.min(1, width / 1120, height / 610)
        RowLayout {
            transformOrigin: Item.TopLeft
            scale: workspace.contentScale
            width: workspace.width / scale
            height: workspace.height / scale
            spacing: 0
            Rectangle {
                Layout.preferredWidth: 80
                Layout.fillHeight: true
                color: Theme.navigation

                Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.border }
                SideTab {
                    objectName: "clearCacheButton"
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 16
                    pageIndex: -1; symbol: "trash"; tip: "清空缓存"
                    onClicked: clearCacheDialog.open()
                }
                Column {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: parent.top; anchors.topMargin: 19
                    spacing: 8

                    Image {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 42; height: 42
                        source: "icons/brand.svg"; sourceSize.width: 84; sourceSize.height: 84
                    }
                    Item { width: 1; height: 4 }
                    Repeater {
                        model: [
                            { icon: "monitor", title: "演出" },
                            { icon: "edit", title: "编排" },
                            { icon: "ticket", title: "抽奖" },
                            { icon: "vote", title: "投票" },
                            { icon: "bot", title: "QQ" }
                        ]
                        delegate: SideTab {
                            required property var modelData
                            required property int index
                            symbol: modelData.icon
                            tip: modelData.title
                            pageIndex: index
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillHeight: true; Layout.fillWidth: true
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true; Layout.preferredHeight: 78
                    Layout.leftMargin: 24; Layout.rightMargin: 26
                    spacing: 10
                    Text {
                        text: ["演出现场", "节目编排", "抽奖活动", "现场投票", "QQ"][root.page]
                        color: Theme.text; font.pixelSize: 25; font.weight: Font.DemiBold
                    }
                    Item { Layout.fillWidth: true }
                    StageButton {
                        objectName: "autoMatchVolumeButton"
                        text: "自动音量匹配"; visible: root.page === 1
                        onClicked: { stage.openAudioMatch(); audioMatchDialog.open() }
                    }
                    StageButton {
                        objectName: "newRaffleButton"
                        text: "＋ 新建抽奖"; visible: root.page === 2; primary: true
                        onClicked: if (rafflePage.item) rafflePage.item.edit("", null)
                    }
                    StageButton {
                        objectName: "newPollButton"
                        text: "＋ 新建投票"; visible: root.page === 3; primary: true
                        onClicked: if (pollPage.item) pollPage.item.edit("", null)
                    }
                }
                StackLayout {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.leftMargin: 24; Layout.rightMargin: 24; Layout.bottomMargin: 24
                    currentIndex: root.page
                    Performance { id: performancePage }
                    // Retain each page after its first visit, including forms and scroll state.
                    Loader {
                        focus: root.page === 1
                        active: root.page === 1 || status === Loader.Ready
                        source: "Editor.qml"
                    }
                    Loader {
                        id: rafflePage
                        focus: root.page === 2
                        active: root.page === 2 || status === Loader.Ready
                        source: "Interaction.qml"
                    }
                    Loader {
                        id: pollPage
                        focus: root.page === 3
                        active: root.page === 3 || status === Loader.Ready
                        source: "Voting.qml"
                    }
                    Loader {
                        id: qqPage
                        focus: root.page === 4
                        active: root.page === 4 || status === Loader.Ready
                        source: "QQPage.qml"
                    }
                }
            }
        }
        Surface {
            objectName: "controlPreview"
            monitor: true
            readonly property Item slot: root.page === 0 ? performancePage.previewSlot
                                       : root.page === 2 && rafflePage.item ? rafflePage.item.previewSlot
                                       : root.page === 3 && pollPage.item ? pollPage.item.previewSlot
                                       : root.page === 4 && qqPage.item ? qqPage.item.previewSlot : null
            parent: slot || performancePage.previewSlot
            anchors.fill: parent
            visible: slot !== null
            rendering: visible && root.visible && root.visibility !== Window.Minimized
        }
    }

    AudioMatchDialog { id: audioMatchDialog }

    Dialog {
        id: clearCacheDialog
        objectName: "clearCacheDialog"
        anchors.centerIn: parent
        width: Math.min(440, root.width - 40)
        title: "清空缓存"
        modal: true
        padding: 20
        topPadding: 0
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { color: Theme.background; radius: 18; border.color: Theme.outline }
        Overlay.modal: Rectangle { color: "#662c2924" }
        header: Item {
            implicitHeight: 72
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 20; anchors.rightMargin: 16
                spacing: 10
                Rectangle {
                    width: 36; height: 36; radius: 10; color: Theme.selected
                    Image { anchors.centerIn: parent; width: 19; height: 19; source: "icons/trash.svg" }
                }
                Text { Layout.fillWidth: true; text: clearCacheDialog.title; font.pixelSize: 20; font.weight: Font.DemiBold; color: Theme.text }
                IconButton { symbol: "close"; tip: "关闭"; onClicked: clearCacheDialog.reject() }
            }
        }
        onAccepted: stage.clearCache()
        contentItem: ColumnLayout {
            spacing: 16
            Text {
                color: Theme.muted
                Layout.fillWidth: true
                text: "确定清空全部软件数据并重启？\n节目单、设置、QQ 连接配置和抽奖记录等将被清空，原始素材文件不会删除。"
                wrapMode: Text.Wrap
                font.pixelSize: 14
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                StageButton { text: "取消"; onClicked: clearCacheDialog.reject() }
                StageButton { text: "清空并重启"; primary: true; onClicked: clearCacheDialog.accept() }
            }
        }
    }
    Popup {
        id: resetProgress
        objectName: stage.shutdownState.busy ? "shutdownProgressDialog" : "resetProgressDialog"
        anchors.centerIn: parent
        width: Math.min(420, root.width - 40)
        padding: 26
        modal: true
        closePolicy: Popup.NoAutoClose
        visible: root.operation.busy
        background: Rectangle { radius: 18; color: Theme.background; border.color: Theme.outline }
        Overlay.modal: Rectangle { color: "#662c2924" }
        contentItem: ColumnLayout {
            spacing: 18
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text { text: stage.shutdownState.busy ? "正在关闭软件" : "正在清空缓存"; color: Theme.text; font.pixelSize: 19; font.weight: Font.DemiBold }
                Text { text: root.operation.phase; color: Theme.muted; font.pixelSize: 13 }
            }
            ProgressBar {
                id: resetBar
                Layout.fillWidth: true
                from: 0; to: 1
                value: Math.max(0, root.operation.progress)
                indeterminate: root.operation.progress < 0
                background: Rectangle { implicitHeight: 6; radius: 3; color: Theme.field }
                contentItem: Item {
                    implicitHeight: 6
                    Rectangle {
                        id: resetFill
                        objectName: "operationProgressFill"
                        width: resetBar.indeterminate ? parent.width * 0.28
                               : parent.width * resetBar.visualPosition
                        height: parent.height; radius: 3; color: Theme.accent
                        SequentialAnimation on x {
                            onRunningChanged: if (!running) resetFill.x = 0
                            running: root.operation.busy && root.operation.progress < 0
                            loops: Animation.Infinite
                            NumberAnimation { to: resetProgress.width * 0.55; duration: 800; easing.type: Easing.InOutSine }
                            NumberAnimation { to: 0; duration: 800; easing.type: Easing.InOutSine }
                        }
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: stage.shutdownState.busy ? "请稍候，完成后窗口将自动关闭。"
                                              : "原始素材文件会保留，完成后软件将自动重启。"
                wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: 12
            }
        }
    }
    Popup {
        id: notice
        x: (root.width - width) / 2; y: root.height - 90
        padding: 14; closePolicy: Popup.NoAutoClose
        property string message: ""
        background: Rectangle { color: Theme.text; radius: 10 }
        contentItem: Text { text: notice.message; color: "white"; font.pixelSize: 13 }
        Timer { id: noticeTimer; interval: 3200; onTriggered: notice.close() }
        Connections {
            target: stage
            function onToast(message) {
                if (root.operation.busy) return
                notice.message = message
                notice.open()
                noticeTimer.restart()
            }
        }
    }

    Window {
        id: output
        objectName: "stageOutput"
        title: "LinJie · 舞台输出"
        visible: false; width: 1280; height: 720; color: "black"
        transientParent: null
        flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
        Surface { anchors.fill: parent }
        onClosing: function(close) { close.accepted = !stage.outputActive }
    }
}
