import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

Item {
    id: page
    objectName: "votingPage"
    property alias previewSlot: monitor
    property var desk: stage.pollDesk
    readonly property var state: desk.state
    readonly property var record: state.selected
    readonly property string phase: record?.phase ?? ""
    readonly property bool available: state.ready && !state.busy && !state.saving
    readonly property real listWidth: Math.min(274, Math.round(page.width * 0.266))
    readonly property real detailWidth: Math.min(listWidth * 2, Math.max(0, (width - listWidth - 32) / 2))
    readonly property real outputWidth: Math.max(0, width - listWidth - detailWidth - 32)
    readonly property var ranked: {
        if (!record) return []
        const order = {}
        record.options.forEach((option, index) => order[option.code] = index)
        return record.options.slice().sort((a, b) => b.count - a.count || order[a.code] - order[b.code])
    }

    function phaseName(p) { return ({pending: "待开始", open: "投票中", closed: "已结束"})[p] || "" }
    function run(action, extra) { if (record) desk.action(record.id, action, extra || {}) }
    function edit(id, settings) { form.load(id, settings); editor.open() }
    function ask(action, message, id) {
        if (!record && action !== "clear" && !id) return
        confirmation.pollId = id || record?.id || ""
        confirmation.action = action
        confirmation.message = message
        confirmation.open()
    }
    function confirmDeletion(id) { ask("delete", "删除此投票及全部投票记录？", id) }

    component Heading: Text { color: Theme.text; font.pixelSize: 15; font.weight: Font.DemiBold; textFormat: Text.PlainText }
    component Caption: Text { color: Theme.muted; font.pixelSize: 12; textFormat: Text.PlainText }
    component ActionIcon: IconButton {
        id: actionIcon
        implicitWidth: 40; implicitHeight: 40; iconSize: 20
        background: Rectangle {
            radius: actionIcon.cornerRadius
            color: actionIcon.destructive && actionIcon.hovered ? Theme.dangerHover
                : actionIcon.down ? Theme.pressed : actionIcon.accent ? Theme.selected
                : actionIcon.hovered ? Theme.hover : Theme.field
            border.color: actionIcon.visualFocus ? Theme.accent : Theme.border
        }
    }
    component Status: Rectangle {
        id: tag
        property string phase
        property int labelSize: 11
        implicitWidth: statusRow.implicitWidth + 16
        implicitHeight: Math.max(24, statusRow.implicitHeight + 8)
        radius: height / 2
        color: phase === "open" ? "#e7ede3" : Theme.selected
        Row {
            id: statusRow
            anchors.centerIn: parent; spacing: 5
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 5; height: 5; radius: 3
                color: "#416549"; visible: tag.phase === "open"
            }
            Text {
                text: page.phaseName(tag.phase)
                color: tag.phase === "open" ? "#36563c" : Theme.accent
                font.pixelSize: tag.labelSize; font.weight: Font.DemiBold
            }
        }
    }
    component DetailCard: Panel {
        default property alias controls: body.data
        Layout.fillWidth: true
        implicitHeight: body.implicitHeight + 36
        ColumnLayout { id: body; anchors.fill: parent; anchors.margins: 14; spacing: 12 }
    }

    RowLayout {
        anchors.fill: parent; spacing: 16
        Panel {
            objectName: "pollListPanel"
            Layout.preferredWidth: page.listWidth
            Layout.minimumWidth: page.listWidth; Layout.maximumWidth: page.listWidth
            Layout.fillWidth: false; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 8
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 6
                    Heading { text: "活动列表" }
                    Caption { text: page.state.records.length }
                    Item { Layout.fillWidth: true }
                    ActionIcon {
                        objectName: "pollClear"
                        symbol: "trash"; tip: "清空投票列表"; destructive: true
                        implicitWidth: 34; implicitHeight: 34; iconSize: 18
                        enabled: page.state.records.length > 0 && page.available
                        onClicked: page.ask("clear", "清空所有投票及投票记录？")
                    }
                }
                ListView {
                    id: polls
                    objectName: "pollActivityList"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 5; model: page.state.records
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        id: poll
                        required property var modelData
                        readonly property bool selected: modelData.id === page.state.selectedId
                        width: ListView.view.width
                        leftPadding: 10; rightPadding: 38; topPadding: 10; bottomPadding: 10
                        hoverEnabled: true; highlighted: selected
                        HoverHandler { id: cardHover }
                        Accessible.name: modelData.settings.title + "，" + page.phaseName(modelData.phase)
                        onClicked: page.desk.select(modelData.id)
                        background: Rectangle {
                            radius: 10
                            color: poll.selected ? Theme.selected : poll.hovered ? Theme.field : "transparent"
                            border.color: poll.visualFocus ? Theme.accent : "transparent"
                        }
                        contentItem: ColumnLayout {
                            spacing: 6
                            Text {
                                Layout.fillWidth: true
                                text: poll.modelData.settings.title; textFormat: Text.PlainText
                                elide: Text.ElideRight; color: Theme.text
                                font.pixelSize: 14; font.weight: Font.DemiBold
                            }
                            RowLayout {
                                Status { phase: poll.modelData.phase }
                                Caption { text: poll.modelData.participants + " 人" }
                                Image {
                                    visible: poll.modelData.on_screen; source: "icons/monitor.svg"
                                    Layout.preferredWidth: 15; Layout.preferredHeight: 15
                                }
                            }
                        }
                        IconButton {
                            objectName: "pollCardDelete"
                            anchors.right: parent.right; anchors.rightMargin: 5
                            anchors.top: parent.top; anchors.topMargin: 5
                            visible: cardHover.hovered || activeFocus
                            enabled: page.available
                            symbol: "close"; tip: "删除投票"; destructive: true
                            implicitWidth: 30; implicitHeight: 30; iconSize: 17
                            onClicked: page.confirmDeletion(poll.modelData.id)
                        }
                    }
                    Caption {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 28; visible: polls.count === 0; text: "暂无投票活动"
                    }
                }
            }
        }
        Item {
            objectName: "pollDetails"
            Layout.preferredWidth: page.detailWidth
            Layout.minimumWidth: page.detailWidth; Layout.maximumWidth: page.detailWidth
            Layout.fillWidth: false; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; spacing: 12; visible: !!page.record
                DetailCard {
                    RowLayout {
                        Layout.fillWidth: true; spacing: 7
                        Status { phase: page.phase; labelSize: 13 }
                        Item { Layout.fillWidth: true }
                        ActionIcon {
                            objectName: "pollScreenButton"
                            symbol: page.record?.on_screen ? "eye" : "eye-off"
                            tip: page.record?.on_screen ? "收起投票" : "展示投票"
                            accent: !!page.record?.on_screen; enabled: page.available
                            onClicked: page.run("screen", {visible: !page.record.on_screen})
                        }
                        ActionIcon {
                            objectName: "pollEditButton"
                            symbol: "edit"; tip: "编辑投票"
                            enabled: page.available && page.phase === "pending"
                            onClicked: page.edit(page.record.id, page.record.settings)
                        }
                        ActionIcon {
                            objectName: "pollDeleteButton"
                            symbol: "trash"; tip: "删除投票"; destructive: true
                            enabled: page.available
                            onClicked: page.confirmDeletion(page.record.id)
                        }
                    }
                    Text {
                        objectName: "pollDetailTitle"
                        Layout.fillWidth: true; Layout.topMargin: 12; Layout.bottomMargin: 12
                        text: page.record?.settings.title ?? ""; textFormat: Text.PlainText
                        horizontalAlignment: Text.AlignHCenter; color: Theme.text
                        font.pixelSize: 25; font.bold: true; wrapMode: Text.Wrap
                        maximumLineCount: 3; elide: Text.ElideRight
                        ToolTip.visible: titleHover.hovered && truncated
                        ToolTip.text: text
                        HoverHandler { id: titleHover }
                    }
                    StageButton {
                        objectName: page.phase === "open" ? "pollCloseButton" : "pollStartButton"
                        Layout.alignment: Qt.AlignHCenter; Layout.preferredWidth: 140
                        text: page.phase === "open" ? "结束投票" : page.phase === "closed" ? "继续投票" : "开始投票"
                        primary: true
                        enabled: page.available && (page.phase === "open" || stage.interaction.state === "connected")
                        onClicked: {
                            if (page.phase === "open") page.ask("close", "结束这场投票并保留当前结果？")
                            else page.run(page.phase === "closed" ? "resume" : "start")
                        }
                    }
                }
                DetailCard {
                    Layout.fillHeight: true
                    Heading { text: "实时排名" }
                    ListView {
                        objectName: "pollRankingList"
                        Layout.fillWidth: true; Layout.fillHeight: true
                        clip: true; spacing: 8; model: page.ranked
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Rectangle {
                            id: resultRow
                            required property var modelData
                            required property int index
                            width: ListView.view.width; height: 78; radius: 8; color: Theme.field
                            HoverHandler { id: resultHover }
                            ToolTip.visible: resultHover.hovered
                            ToolTip.text: modelData.text; ToolTip.delay: 500
                            Rectangle {
                                anchors.left: parent.left; anchors.bottom: parent.bottom
                                height: 3; radius: 1; color: Theme.accent; opacity: 0.35
                                width: parent.width * resultRow.modelData.count / Math.max(1, page.ranked[0]?.count ?? 1)
                                Behavior on width { NumberAnimation { duration: 400; easing.type: Easing.OutCubic } }
                            }
                            RowLayout {
                                anchors.fill: parent; anchors.margins: 10; spacing: 8
                                Caption { text: String(resultRow.index + 1).padStart(2, "0"); font.pixelSize: 11 }
                                Heading { text: resultRow.modelData.code; color: Theme.accent; font.pixelSize: 16 }
                                Text {
                                    Layout.fillWidth: true
                                    text: resultRow.modelData.text; textFormat: Text.PlainText
                                    color: Theme.text; font.pixelSize: 20; font.bold: true
                                    horizontalAlignment: Text.AlignHCenter
                                    wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                }
                                Heading { text: resultRow.modelData.count; font.pixelSize: 16 }
                                Caption { text: "票" }
                            }
                        }
                    }
                }
            }
        }
        ColumnLayout {
            objectName: "pollMonitorColumn"
            Layout.preferredWidth: page.outputWidth
            Layout.minimumWidth: page.outputWidth; Layout.maximumWidth: page.outputWidth
            Layout.fillWidth: false; Layout.fillHeight: true; spacing: 14
            Heading { Layout.leftMargin: 6; text: "输出预览" }
            Item {
                Layout.fillWidth: true; Layout.fillHeight: true
                Item {
                    id: monitor
                    objectName: "pollPreviewSlot"
                    anchors.centerIn: parent
                    width: Math.min(parent.width, parent.height * 16 / 9)
                    height: width * 9 / 16; clip: true
                }
            }
        }
    }

    Dialog {
        id: editor
        objectName: "pollEditor"
        parent: Overlay.overlay; modal: true
        width: Math.min(840, parent.width - 40)
        height: Math.min(form.preferredHeight + header.height + bottomPadding, 660, parent.height - 36)
        x: (parent.width - width) / 2; y: (parent.height - height) / 2
        padding: 20; topPadding: 0; closePolicy: Popup.CloseOnEscape
        title: form.pollId ? "编辑投票" : "新建投票"
        background: Rectangle { radius: 18; color: Theme.background; border.color: Theme.outline }
        Overlay.modal: Rectangle { color: "#662c2924" }
        header: Item {
            implicitHeight: 72
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 20; anchors.rightMargin: 16; spacing: 10
                Rectangle {
                    width: 36; height: 36; radius: 10; color: Theme.selected
                    Image { anchors.centerIn: parent; width: 19; height: 19; source: "icons/vote.svg" }
                }
                Heading { Layout.fillWidth: true; text: editor.title; font.pixelSize: 20 }
                IconButton { symbol: "close"; tip: "关闭"; onClicked: editor.reject() }
            }
        }
        contentItem: PollForm { id: form; onCancelled: editor.reject() }
        Connections { target: page.desk; function onSaved() { editor.close() } }
    }
    ConfirmDialog {
        id: confirmation
        objectName: "pollConfirmation"
        title: "确认操作"
        property string pollId: ""
        property string action: ""
        onAccepted: {
            if (action === "clear") page.desk.clear()
            else if (action === "delete") page.desk.delete(pollId)
            else page.desk.action(pollId, action, {})
        }
    }
}
