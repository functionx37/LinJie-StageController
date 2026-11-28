import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

Item {
    id: page
    objectName: "interactionPage"
    property alias previewSlot: monitor
    property var desk: stage.raffleDesk
    readonly property var deskState: desk.state
    readonly property var record: deskState.selected
    readonly property string phase: record ? record.phase : ""
    readonly property bool onScreen: !!record?.on_screen
    readonly property bool anotherActive: deskState.records.some(r => r.id !== record?.id && active(r.phase))
    readonly property bool canToggleScreen: !!record && phase !== "cancelled" && !deskState.clearing
        && (onScreen ? !active(phase) : !deskState.records.some(r => r.on_screen)
            && (active(phase) || !anotherActive))
    readonly property bool canExtend: onScreen && phase === "open" && !deskState.clearing
    readonly property real listWidth: Math.min(274, Math.round(page.width * 0.266))
    readonly property real outputWidth: Math.min(490, page.width * 0.32,
        Math.max(0, page.width - listWidth - 412 - 32))
    readonly property real scheduledAt: phase === "pending" ? (record?.settings.start_at ?? 0) : 0
    readonly property bool hasStarted: !!record?.opened_at
    readonly property string clockText: scheduledAt ? Qt.formatDateTime(new Date(scheduledAt), "HH:mm")
        : hasStarted ? countdown(phase === "open" ? (record?.closes_at ?? 0) - now : 0) : ""
    readonly property bool manualRevealReady: phase === "revealing"
        && !!record?.manual_reveal_at && now >= record.manual_reveal_at
    readonly property bool redrawReady: phase === "done" && !!record?.can_redraw
        && !deskState.clearing && !deskState.redrawing.includes(record.id)
    property real now: Date.now()

    function active(p) {
        return ["open", "closed", "revealing"].includes(p)
    }

    function phaseName(p) {
        return ({ pending: "待开始", open: "报名中", closed: "已截止",
            revealing: "开奖中", done: "已完成", cancelled: "已取消" })[p] || ""
    }

    function countdown(ms) {
        let seconds = Math.max(0, Math.ceil(ms / 1000))
        return String(Math.floor(seconds / 60)).padStart(2, "0") + ":"
            + String(seconds % 60).padStart(2, "0")
    }

    function run(action, extra) {
        if (record) desk.action(record.id, action, extra || {})
    }

    function edit(id, settings) {
        form.load(id, settings)
        editor.open()
    }

    function confirm(message, action, extra, raffleId) {
        let targetId = raffleId || record?.id
        if (!targetId && action !== "clear") return
        confirmation.message = message
        confirmation.raffleId = targetId ?? ""
        confirmation.action = action
        confirmation.extra = extra || {}
        confirmation.open()
    }

    function confirmDeletion(raffleId) {
        confirm("删除此抽奖及报名记录？", "delete", {}, raffleId)
    }

    readonly property var winnerGroups: {
        if (!record || !["revealing", "done"].includes(phase)) return []
        let prizes = record.settings.prizes.slice()
        if (record.settings.reveal_order === "reverse") prizes.reverse()
        return prizes.map(p => ({ prizeId: p.id, title: p.title,
            winners: (record.results[p.id] || []).map(w => ({
                name: w.name, participantId: w.participant_id, redrawn: w.redrawn_at
            })) }))
    }
    onRecordChanged: {
        let id = record?.id ?? ""
        if (winners && id !== winners.raffleId) {
            winners.raffleId = id
            participants.positionViewAtBeginning()
            winners.positionViewAtBeginning()
        }
    }

    Timer { interval: 250; running: page.visible && ["open", "revealing"].includes(page.phase); repeat: true; triggeredOnStart: true; onTriggered: page.now = Date.now() }

    component SectionTitle: Text {
        color: Theme.text
        font.pixelSize: 15
        font.weight: Font.DemiBold
    }

    component Caption: Text {
        color: Theme.muted
        font.pixelSize: 12
        textFormat: Text.PlainText
    }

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

    component PhaseTag: Rectangle {
        id: tag
        property string phase
        property int labelSize: 11
        implicitWidth: tagRow.implicitWidth + 16
        implicitHeight: Math.max(24, tagRow.implicitHeight + 8)
        radius: height / 2
        color: phase === "open" ? "#e7ede3" : Theme.selected
        Row {
            id: tagRow
            anchors.centerIn: parent
            spacing: 5
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 5; height: 5; radius: 3
                color: tag.phase === "open" ? "#416549" : Theme.accent
                visible: tag.phase === "open" || tag.phase === "revealing"
            }
            Text {
                text: page.phaseName(tag.phase)
                color: tag.phase === "open" ? "#36563c" : Theme.accent
                font.pixelSize: tag.labelSize
                font.weight: Font.DemiBold
            }
        }
    }

    component DetailCard: Panel {
        id: card
        default property alias controls: cardBody.data
        Layout.fillWidth: true
        implicitHeight: cardBody.implicitHeight + 36
        ColumnLayout {
            id: cardBody
            anchors.fill: parent
            anchors.margins: 14
            spacing: 8
        }
    }

    component EmptyState: Column {
        property string heading
        property string description
        spacing: 8
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 54; height: 54; radius: 16
            color: Theme.selected
            Image { anchors.centerIn: parent; width: 25; height: 25; source: "icons/ticket.svg" }
        }
        SectionTitle { anchors.horizontalCenter: parent.horizontalCenter; text: parent.heading }
        Caption { anchors.horizontalCenter: parent.horizontalCenter; text: parent.description }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 16

        Panel {
            Layout.preferredWidth: page.listWidth
            Layout.fillWidth: false
            Layout.fillHeight: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 6
                    SectionTitle { text: "活动列表" }
                    Caption { text: page.deskState.records.length }
                    Item { Layout.fillWidth: true }
                    ActionIcon {
                        objectName: "raffleClear"
                        symbol: "trash"; tip: "清空抽奖列表"; destructive: true
                        implicitWidth: 34; implicitHeight: 34; iconSize: 18
                        enabled: page.deskState.records.length > 0 && !page.deskState.clearing
                        onClicked: page.confirm("清空所有抽奖及报名和中奖记录？", "clear")
                    }
                }
                ListView {
                    id: activityList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 5
                    model: page.deskState.records
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        id: activity
                        required property var modelData
                        readonly property bool selected: modelData.id === page.deskState.selectedId
                        width: ListView.view.width
                        leftPadding: 10; rightPadding: 38
                        topPadding: 10; bottomPadding: 10
                        hoverEnabled: true
                        highlighted: selected
                        HoverHandler { id: cardHover }
                        Accessible.name: modelData.settings.title + "，" + page.phaseName(modelData.phase)
                        onClicked: page.desk.select(modelData.id)
                        background: Rectangle {
                            radius: 10
                            color: activity.selected ? Theme.selected : activity.hovered ? Theme.field : "transparent"
                            border.color: activity.visualFocus ? Theme.accent : "transparent"
                        }
                        contentItem: ColumnLayout {
                            spacing: 6
                            Text {
                                Layout.fillWidth: true
                                text: activity.modelData.settings.title
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: Theme.text
                                font.pixelSize: 14
                                font.weight: Font.DemiBold
                            }
                            RowLayout {
                                PhaseTag { phase: activity.modelData.phase }
                                Caption { text: activity.modelData.entrant_count + " 人" }
                                Image {
                                    visible: activity.modelData.on_screen
                                    source: "icons/monitor.svg"
                                    Layout.preferredWidth: 15; Layout.preferredHeight: 15
                                }
                            }
                        }
                        IconButton {
                            objectName: "raffleCardDelete"
                            anchors.right: parent.right
                            anchors.rightMargin: 5
                            anchors.top: parent.top
                            anchors.topMargin: 5
                            visible: cardHover.hovered || activeFocus
                            enabled: !page.deskState.clearing
                            symbol: "close"; tip: "删除抽奖"; destructive: true
                            implicitWidth: 30; implicitHeight: 30; iconSize: 17
                            onClicked: page.confirmDeletion(activity.modelData.id)
                        }
                    }
                    Caption {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 28
                        visible: activityList.count === 0
                        text: "暂无抽奖活动"
                    }
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 470

            EmptyState {
                anchors.centerIn: parent
                visible: !page.record
                heading: activityList.count ? "选择一场抽奖" : "还没有抽奖活动"
                description: activityList.count ? "点击左侧活动查看详情" : "点击右上角「新建抽奖」"
            }

            ColumnLayout {
                anchors.fill: parent
                visible: !!page.record
                spacing: 12

                DetailCard {
                    Layout.preferredHeight: implicitHeight

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 7
                        PhaseTag { phase: page.phase; labelSize: 13 }
                        Text {
                            Layout.fillWidth: true
                            Layout.leftMargin: 3
                            text: page.record?.settings.title ?? ""
                            textFormat: Text.PlainText
                            color: Theme.text
                            font.pixelSize: 17; font.weight: Font.DemiBold
                            elide: Text.ElideRight
                            ToolTip.visible: titleHover.hovered && truncated
                            ToolTip.text: text
                            HoverHandler { id: titleHover }
                        }
                        ActionIcon {
                            objectName: "raffleScreen"
                            symbol: page.onScreen ? "eye" : "eye-off"
                            tip: page.onScreen ? "收起抽奖" : "展示抽奖"
                            accent: page.onScreen
                            enabled: page.canToggleScreen
                            onClicked: page.run("screen", { visible: !page.onScreen })
                        }
                        ActionIcon {
                            objectName: "raffleEdit"
                            symbol: "edit"; tip: "编辑抽奖"
                            enabled: ["pending", "cancelled"].includes(page.phase) && !page.deskState.clearing
                            onClicked: page.edit(page.record.id, page.record.settings)
                        }
                        ActionIcon {
                            symbol: "trash"; tip: "删除抽奖"; destructive: true
                            enabled: !page.deskState.clearing
                            onClicked: page.confirmDeletion(page.record.id)
                        }
                    }

                    Item {
                        id: keywordArea
                        Layout.fillWidth: true
                        Layout.topMargin: 17
                        Layout.bottomMargin: 16
                        implicitHeight: keywordBadge.height + (clock.visible ? clock.height + clock.anchors.topMargin : 0)

                        Rectangle {
                            id: keywordBadge
                            objectName: "raffleKeywordBadge"
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: Math.min(keywordArea.width, keywordMeasure.advanceWidth + 30)
                            height: keyword.implicitHeight + 16
                            color: Theme.selected
                            radius: 10
                            TextMetrics { id: keywordMeasure; text: keyword.text; font: keyword.font }
                            Text {
                                id: keyword
                                objectName: "raffleKeywordValue"
                                anchors.fill: parent
                                anchors.leftMargin: 15; anchors.rightMargin: 15
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                text: page.record?.settings.keyword ?? ""
                                textFormat: Text.PlainText
                                color: Theme.accent
                                font.pixelSize: 25; font.weight: Font.DemiBold
                                elide: Text.ElideRight
                                Accessible.name: "参与口令：" + text
                                ToolTip.visible: keywordHover.hovered && truncated
                                ToolTip.text: text
                                HoverHandler { id: keywordHover }
                            }
                        }
                        Row {
                            id: clock
                            objectName: "raffleClock"
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.top: keywordBadge.bottom
                            anchors.topMargin: 12
                            visible: page.clockText.length > 0
                            spacing: 6
                            Caption { objectName: "raffleClockLabel"; text: page.scheduledAt ? "开始时间" : "剩余时间" }
                            Caption {
                                objectName: "raffleClockValue"
                                text: page.clockText
                                color: Theme.accent
                                font.weight: Font.DemiBold
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        StageButton {
                            objectName: "raffleStart"
                            text: "开始"; primary: page.phase === "pending"
                            enabled: page.phase === "pending" && !page.anotherActive && !page.deskState.clearing
                            onClicked: page.confirm(page.scheduledAt
                                ? "现在开始报名并覆盖原定开始时间？" : "是否确认开始报名？", "start")
                        }
                        StageButton {
                            objectName: "raffleDraw"
                            text: "开奖"; primary: page.phase === "open" || page.phase === "closed" || page.manualRevealReady
                            Accessible.name: page.phase === "revealing" ? "开启下一个奖项" : "开奖"
                            enabled: page.onScreen && (page.phase === "open" || page.phase === "closed" || page.manualRevealReady)
                                && !page.deskState.clearing
                            onClicked: {
                                if (page.phase === "revealing") page.run("next")
                                else page.confirm("是否确认结束报名并开奖？", "draw")
                            }
                        }
                        StageButton {
                            objectName: "raffleCancel"
                            text: "取消"
                            enabled: !!page.record && !["done", "cancelled"].includes(page.phase)
                                && !page.deskState.clearing
                            onClicked: page.confirm("是否确认取消本次抽奖并撤下画面？", "cancel")
                        }
                        Item { Layout.fillWidth: true }
                        StageButton {
                            objectName: "raffleExtend"
                            text: "延长"
                            enabled: page.canExtend
                            onClicked: page.run("extend", { seconds: extension.value })
                        }
                        StageStep {
                            id: extension
                            objectName: "raffleExtension"
                            Accessible.name: "延长时间（秒）"
                            enabled: page.canExtend
                            implicitWidth: 102
                            from: 1; to: 3600; value: 60; stepSize: 30
                        }
                        Caption { text: "秒" }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 12
                    uniformCellSizes: true

                    DetailCard {
                        objectName: "raffleParticipantsCard"
                        Layout.fillHeight: true
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 34
                            SectionTitle { text: "参与名单" }
                            Item { Layout.fillWidth: true }
                            Caption { text: (page.record?.entrant_count ?? 0) + " 人" }
                        }
                        ListView {
                            id: participants
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            spacing: 3
                            model: page.deskState.entrants
                            ScrollBar.vertical: ScrollBar {}
                            delegate: Rectangle {
                                id: entrant
                                required property var modelData
                                width: ListView.view.width; height: 38
                                radius: 7; color: Theme.field
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 9; anchors.rightMargin: 6
                                    Caption {
                                        Layout.fillWidth: true
                                        text: entrant.modelData.name
                                        color: Theme.text
                                        font.pixelSize: 13
                                        elide: Text.ElideRight
                                    }
                                    IconButton {
                                        symbol: "close"; tip: "移除参与者"; destructive: true
                                        implicitWidth: 26; implicitHeight: 26; iconSize: 15
                                        visible: page.phase === "open"
                                        enabled: !page.deskState.clearing
                                        onClicked: page.confirm("移除「" + entrant.modelData.name + "」并阻止本场再次报名？",
                                            "remove_entrant", { participant_id: entrant.modelData.participant_id })
                                    }
                                }
                            }
                            Caption {
                                anchors.top: parent.top
                                visible: participants.count === 0
                                text: "暂无参与者"
                            }
                        }
                    }

                    DetailCard {
                        objectName: "raffleWinnersCard"
                        Layout.fillHeight: true
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 34
                            spacing: 5
                            SectionTitle { text: "中奖名单" }
                            Item { Layout.fillWidth: true }
                            ActionIcon {
                                objectName: "raffleRedraw"
                                symbol: "refresh"; tip: "重抽所有奖项"
                                implicitWidth: 36; implicitHeight: 34; iconSize: 19
                                enabled: page.redrawReady
                                onClicked: page.confirm("重新抽取所有奖项的中奖名单？", "redraw")
                            }
                            ActionIcon {
                                objectName: "raffleExport"
                                symbol: "save"; tip: "保存"
                                implicitWidth: 36; implicitHeight: 34; iconSize: 19
                                enabled: page.phase === "done" && !page.deskState.clearing
                                onClicked: page.desk.exportResults()
                            }
                        }
                        ListView {
                            id: winners
                            objectName: "raffleWinnerGroups"
                            property string raffleId: ""
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.topMargin: 3
                            clip: true
                            spacing: 16
                            model: page.winnerGroups
                            ScrollBar.vertical: ScrollBar {}
                            delegate: Item {
                                id: prizeGroup
                                objectName: "raffleWinnerGroup"
                                required property var modelData
                                width: ListView.view.width
                                implicitHeight: groupContent.implicitHeight
                                ColumnLayout {
                                    id: groupContent
                                    width: parent.width
                                    spacing: 5
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6
                                        Text {
                                            objectName: "raffleWinnerPrizeTitle"
                                            Layout.fillWidth: true
                                            text: prizeGroup.modelData.title
                                            textFormat: Text.PlainText
                                            color: Theme.accent
                                            font.pixelSize: 14; font.weight: Font.DemiBold
                                            elide: Text.ElideRight
                                        }
                                        IconButton {
                                            objectName: "rafflePrizeRedraw"
                                            symbol: "refresh"; tip: "重抽「" + prizeGroup.modelData.title + "」"
                                            implicitWidth: 30; implicitHeight: 30; iconSize: 18
                                            enabled: page.redrawReady
                                            onClicked: page.confirm("重新抽取「" + prizeGroup.modelData.title + "」的全部名额？",
                                                "redraw", { prize_id: prizeGroup.modelData.prizeId })
                                        }
                                    }
                                    Repeater {
                                        model: prizeGroup.modelData.winners
                                        Rectangle {
                                            id: winner
                                            objectName: "raffleWinner"
                                            required property var modelData
                                            Layout.fillWidth: true
                                            implicitHeight: 38
                                            radius: 7; color: Theme.field
                                            RowLayout {
                                                anchors.fill: parent
                                                anchors.leftMargin: 9; anchors.rightMargin: 4
                                                spacing: 5
                                                Caption {
                                                    Layout.fillWidth: true
                                                    text: winner.modelData.name
                                                    color: Theme.text; font.pixelSize: 13
                                                    elide: Text.ElideRight
                                                }
                                                IconButton {
                                                    objectName: "rafflePersonRedraw"
                                                    symbol: "refresh"; tip: "重抽这一名额"
                                                    implicitWidth: 26; implicitHeight: 26; iconSize: 14
                                                    enabled: page.redrawReady
                                                    onClicked: page.confirm("重抽「" + prizeGroup.modelData.title + "」中「" + winner.modelData.name + "」的名额？",
                                                        "redraw", { prize_id: prizeGroup.modelData.prizeId,
                                                            participant_id: winner.modelData.participantId })
                                                }
                                            }
                                        }
                                    }
                                    Caption {
                                        visible: prizeGroup.modelData.winners.length === 0
                                        text: "暂无中奖者"
                                    }
                                }
                            }
                            Caption {
                                visible: winners.count === 0
                                text: "暂无中奖结果"
                            }
                        }
                    }
                }
            }
        }

        ColumnLayout {
            Layout.preferredWidth: page.outputWidth
            Layout.minimumWidth: page.outputWidth
            Layout.maximumWidth: page.outputWidth
            Layout.fillWidth: false
            Layout.fillHeight: true
            spacing: 14

            Item {
                id: previewArea
                Layout.fillWidth: true
                implicitHeight: previewHeading.implicitHeight + 10 + monitor.height
                SectionTitle { id: previewHeading; text: "输出预览"; font.pixelSize: 14 }
                Item {
                    id: monitor
                    objectName: "raffleMonitor"
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: previewHeading.bottom
                    anchors.topMargin: 10
                    width: Math.max(1, Math.min(previewArea.width, page.height * 0.53 * stage.outputAspect))
                    height: width / stage.outputAspect
                }
            }

            DetailCard {
                visible: !!page.record
                Layout.fillHeight: true
                RowLayout {
                    Layout.fillWidth: true
                    SectionTitle { text: "奖项详情"; font.pixelSize: 17 }
                    Item { Layout.fillWidth: true }
                    Caption { text: (page.record?.settings.prizes.length ?? 0) + " 项" }
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: page.record?.settings.prizes ?? []
                    clip: true
                    spacing: 7
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: prize
                        required property var modelData
                        width: ListView.view.width
                        height: Math.max(54, prizeContent.implicitHeight + 20)
                        radius: 9; color: Theme.field

                        RowLayout {
                            id: prizeContent
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left; anchors.right: parent.right
                            anchors.leftMargin: 12; anchors.rightMargin: 12
                            spacing: 8
                            Text {
                                Layout.preferredWidth: prizeContent.sideWidth
                                text: prize.modelData.title
                                textFormat: Text.PlainText
                                font.pixelSize: 17; font.weight: Font.DemiBold
                                color: Theme.accent
                                wrapMode: Text.WrapAnywhere
                            }
                            Text {
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                text: prize.modelData.item
                                textFormat: Text.PlainText
                                horizontalAlignment: Text.AlignHCenter
                                font.pixelSize: 16; font.weight: Font.Bold
                                color: Theme.text
                                wrapMode: Text.WrapAnywhere
                            }
                            Text {
                                Layout.preferredWidth: prizeContent.sideWidth
                                text: "× " + prize.modelData.count
                                horizontalAlignment: Text.AlignRight
                                font.pixelSize: 17; font.weight: Font.DemiBold
                                color: Theme.text
                            }
                            readonly property real sideWidth: width * 0.28
                        }
                    }
                }
            }
            Item { visible: !page.record; Layout.fillHeight: true }
        }
    }
    component RaffleDialog: Dialog {
        id: dialog
        parent: Overlay.overlay
        modal: true
        padding: 20
        x: (parent.width - width) / 2
        y: (parent.height - height) / 2
        background: Rectangle { color: Theme.background; radius: 18; border.color: Theme.outline }
        Overlay.modal: Rectangle { color: "#662c2924" }
        header: Item {
            implicitHeight: 72
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 20
                anchors.rightMargin: 16
                spacing: 10
                Rectangle {
                    width: 36; height: 36; radius: 10; color: Theme.selected
                    Image { anchors.centerIn: parent; width: 19; height: 19; source: "icons/ticket.svg" }
                }
                SectionTitle { Layout.fillWidth: true; text: dialog.title; font.pixelSize: 20 }
                IconButton { symbol: "close"; tip: "关闭"; onClicked: dialog.reject() }
            }
        }
        topPadding: 0
    }

    RaffleDialog {
        id: editor
        width: Math.min(900, parent.width - 40)
        height: Math.min(form.implicitHeight + header.height + bottomPadding, parent.height - 36)
        title: form.raffleId ? "编辑抽奖" : "新建抽奖"
        closePolicy: Popup.CloseOnEscape
        contentItem: RaffleForm { id: form; onCancelled: editor.reject() }
        Connections { target: page.desk; function onSaved() { editor.close() } }
    }

    RaffleDialog {
        id: confirmation
        objectName: "raffleConfirmation"
        width: Math.min(430, parent.width - 40)
        title: "确认操作"
        property string message: ""
        property string raffleId: ""
        property string action: ""
        property var extra: ({})
        contentItem: ColumnLayout {
            spacing: 16
            Caption { text: confirmation.message; wrapMode: Text.Wrap; Layout.fillWidth: true; font.pixelSize: 14 }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                StageButton { text: "返回"; onClicked: confirmation.reject() }
                StageButton { text: "确认"; primary: true; onClicked: confirmation.accept() }
            }
        }
        onAccepted: {
            if (action === "clear") page.desk.clear()
            else if (action === "delete") page.desk.delete(raffleId)
            else page.desk.action(raffleId, action, extra)
        }
    }
}
