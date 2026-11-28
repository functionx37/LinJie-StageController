import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ColumnLayout {
    id: form
    objectName: "raffleForm"
    property var desk: stage.raffleDesk
    property string raffleId: ""
    signal cancelled()
    spacing: 0

    ListModel { id: prizes }

    property bool prizeNamesFilled: false

    function checkPrizeNames() {
        prizeNamesFilled = Array.from({length: prizes.count}, (_, i) => prizes.get(i).title.trim()).every(Boolean)
    }

    function load(id, initial) {
        raffleId = id
        let s = initial || {}
        titleInput.text = s.title || ""
        keyword.text = s.keyword || ""
        match.currentIndex = s.match_mode === "contains" ? 1 : 0
        showKeyword.checked = s.show_keyword_danmaku ?? true
        scheduled.checked = !!s.start_at
        startTime.load(s.start_at, 1)
        endMode.currentIndex = s.end_mode === "at" ? 1 : 0
        duration.value = s.duration_seconds || 180
        endTime.load(s.end_at, 4)
        exclude.checked = s.exclude_past_winners ?? true
        autoDraw.checked = s.auto_draw ?? true
        continuousDraw.checked = s.auto_reveal ?? false
        if (s.reveal_order === "forward") forward.checked = true
        else reverse.checked = true
        prizes.clear()
        for (let p of s.prizes || [{}]) addPrize(p)
        scroll.contentItem.contentY = 0
    }

    function addPrize(p) {
        if (prizes.count >= 20) return
        prizes.append({
            prizeId: p.id || "p" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8),
            title: p.title || "",
            item: p.item || "",
            slots: p.count || 1
        })
        checkPrizeNames()
    }

    function save() {
        let items = []
        for (let i = 0; i < prizes.count; i++) {
            let p = prizes.get(i)
            items.push({ id: p.prizeId, title: p.title.trim(), item: p.item.trim(), count: p.slots })
        }
        desk.save(raffleId, {
            title: titleInput.text.trim() || "幸运抽奖", keyword: keyword.text.trim(),
            match_mode: match.currentIndex ? "contains" : "exact",
            show_keyword_danmaku: showKeyword.checked,
            start_at: scheduled.checked ? startTime.timestamp() : null,
            end_mode: endMode.currentIndex ? "at" : "duration",
            end_at: endMode.currentIndex ? endTime.timestamp() : null,
            duration_seconds: duration.value, prizes: items,
            exclude_past_winners: exclude.checked, auto_draw: autoDraw.checked,
            auto_reveal: continuousDraw.checked, reveal_order: reverse.checked ? "reverse" : "forward"
        })
    }

    component Section: Panel {
        id: card
        property string heading
        default property alias controls: body.data
        color: Theme.surface
        radius: 12
        Layout.fillWidth: true
        implicitHeight: body.implicitHeight + 32
        ColumnLayout {
            id: body
            anchors.fill: parent
            anchors.margins: 16
            spacing: 10
            Text {
                text: card.heading
                color: Theme.text
                font.pixelSize: 15
                font.weight: Font.DemiBold
            }
        }
    }

    component FieldLabel: Text {
        color: Theme.muted
        font.pixelSize: 12
    }

    component TimePart: StageCombo {
        id: part
        required property int limit
        readonly property bool valid: editText.length > 0 && Number(editText) < limit
        editable: true
        implicitWidth: 69
        leftPadding: 0
        rightPadding: 24
        inputMethodHints: Qt.ImhDigitsOnly
        validator: RegularExpressionValidator { regularExpression: /[0-9]{0,2}/ }
        model: Array.from({length: limit}, (_, i) => String(i).padStart(2, "0"))
        popup.height: Math.min(230, popup.contentItem.implicitHeight)

        contentItem: TextField {
            text: part.editText
            leftPadding: 10
            rightPadding: 0
            verticalAlignment: TextInput.AlignVCenter
            color: part.enabled ? Theme.text : Theme.muted
            font: part.font
            selectByMouse: true
            inputMethodHints: part.inputMethodHints
            validator: part.validator
            readOnly: part.down
            background: null
        }
    }

    component ClockFields: RowLayout {
        id: clock
        required property string label
        property real originalTime: 0
        readonly property bool valid: hours.valid && minutes.valid
        spacing: 5
        opacity: enabled ? 1 : 0.55

        function load(ms, offsetMinutes) {
            originalTime = ms || 0
            let time = new Date(ms || Date.now() + offsetMinutes * 60000)
            hours.currentIndex = time.getHours()
            minutes.currentIndex = time.getMinutes()
            hours.editText = String(time.getHours()).padStart(2, "0")
            minutes.editText = String(time.getMinutes()).padStart(2, "0")
        }

        function timestamp() {
            if (!valid) return null
            let h = Number(hours.editText), m = Number(minutes.editText)
            // Preserve the date of existing schedules when their time is left as saved.
            let original = new Date(originalTime)
            if (originalTime && original.getHours() === h && original.getMinutes() === m)
                return originalTime
            let today = new Date()
            return today.setHours(h, m, 0, 0)
        }

        TimePart { id: hours; objectName: "hourSelector"; limit: 24; Accessible.name: clock.label + "（时）" }
        FieldLabel { text: ":" }
        TimePart { id: minutes; limit: 60; Accessible.name: clock.label + "（分）" }
    }

    component OrderOption: RadioButton {
        id: option
        implicitHeight: 30
        padding: 2
        spacing: 7
        hoverEnabled: true
        indicator: Rectangle {
            x: option.leftPadding
            y: (option.height - height) / 2
            implicitWidth: 18; implicitHeight: 18; radius: 9
            color: option.hovered ? Theme.hover : Theme.surface
            border.color: option.checked || option.visualFocus ? Theme.accent : Theme.outline
            Rectangle {
                anchors.centerIn: parent
                width: 8; height: 8; radius: 4
                color: Theme.accent; visible: option.checked
            }
        }
        contentItem: Text {
            text: option.text
            font: option.font
            color: Theme.text
            leftPadding: option.indicator.width + option.spacing
            verticalAlignment: Text.AlignVCenter
        }
    }

    ScrollView {
        id: scroll
        implicitHeight: Math.min(590, fields.implicitHeight)
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        GridLayout {
            id: fields
            width: Math.max(0, scroll.availableWidth - 8)
            columns: width >= 690 ? 2 : 1
            columnSpacing: 14
            rowSpacing: 14

            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 410
                spacing: 12

                Section {
                    heading: "参与方式"
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        StageField {
                            id: titleInput
                            objectName: "raffleTitle"
                            Layout.fillWidth: true; Layout.preferredWidth: 1
                            Accessible.name: "抽奖名称"
                            placeholderText: "幸运抽奖"
                            maximumLength: 30
                            selectByMouse: true
                        }
                        StageField {
                            id: keyword
                            objectName: "raffleKeyword"
                            Layout.fillWidth: true; Layout.preferredWidth: 1
                            Accessible.name: "抽奖口令（必填）"
                            placeholderText: "*抽奖口令"
                            maximumLength: 30
                            selectByMouse: true
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 9
                        StageCombo {
                            id: match
                            Accessible.name: "口令匹配方式"
                            model: ["完全一致", "包含口令"]
                            Layout.preferredWidth: 114
                        }
                        StageCheck { id: showKeyword; objectName: "showKeywordDanmaku"; text: "口令也作为弹幕上屏" }
                    }
                }

                Section {
                    heading: "奖项"
                    Repeater {
                        model: prizes
                        ColumnLayout {
                            id: prizeRow
                            required property int index
                            required property string title
                            required property string item
                            required property int slots
                            Layout.fillWidth: true
                            spacing: 6
                            GridLayout {
                                Layout.fillWidth: true
                                columns: width >= 350 ? 4 : 2
                                columnSpacing: 7
                                rowSpacing: 6

                                StageField {
                                    objectName: "rafflePrizeName"
                                    text: prizeRow.title
                                    Accessible.name: "奖项名（必填）"
                                    placeholderText: "*奖项名"
                                    maximumLength: 20
                                    Layout.fillWidth: true; Layout.preferredWidth: 100
                                    selectByMouse: true
                                    onTextEdited: {
                                        prizes.setProperty(prizeRow.index, "title", text)
                                        form.checkPrizeNames()
                                    }
                                }
                                StageField {
                                    text: prizeRow.item
                                    Accessible.name: "奖品名"
                                    placeholderText: "奖品名"
                                    maximumLength: 40
                                    Layout.fillWidth: true; Layout.preferredWidth: 140
                                    selectByMouse: true
                                    onTextEdited: prizes.setProperty(prizeRow.index, "item", text)
                                }
                                RowLayout {
                                    spacing: 6
                                    FieldLabel { text: "名额"; visible: parent.parent.columns === 2 }
                                    StageStep {
                                        Accessible.name: "中奖名额"
                                        ToolTip.visible: hovered
                                        ToolTip.delay: 600
                                        ToolTip.text: "中奖名额"
                                        value: prizeRow.slots; from: 1; to: 200
                                        implicitWidth: 98
                                        onValueModified: prizes.setProperty(prizeRow.index, "slots", value)
                                    }
                                }
                                IconButton {
                                    Layout.alignment: Qt.AlignRight
                                    symbol: "trash"; tip: "移除此奖项"; destructive: true
                                    implicitWidth: 32; implicitHeight: 32; iconSize: 16
                                    enabled: prizes.count > 1
                                    onClicked: {
                                        prizes.remove(prizeRow.index)
                                        form.checkPrizeNames()
                                    }
                                }
                            }
                            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                        }
                    }
                    IconButton { symbol: "add"; tip: "添加奖项"; enabled: prizes.count < 20; onClicked: form.addPrize({}) }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 350
                spacing: 12

                Section {
                    heading: "报名时间"
                    RowLayout {
                        Layout.fillWidth: true
                        StageCheck { id: scheduled; objectName: "scheduledStart"; text: "定时开始" }
                        Item { Layout.fillWidth: true }
                        ClockFields { id: startTime; objectName: "raffleStartTime"; label: "开始时间"; enabled: scheduled.checked }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        StageCombo {
                            id: endMode
                            objectName: "raffleEndMode"
                            Accessible.name: "截止方式"
                            model: ["截止时长", "截止时间"]
                            Layout.preferredWidth: 112
                        }
                        Item { Layout.fillWidth: true }
                        RowLayout {
                            visible: endMode.currentIndex === 0
                            StageStep {
                                id: duration
                                objectName: "raffleDuration"
                                Accessible.name: "报名时长（秒）"
                                Layout.preferredWidth: 116
                                from: 10; to: 86400; value: 180; stepSize: 10
                            }
                            FieldLabel { text: "秒" }
                        }
                        ClockFields { id: endTime; objectName: "raffleEndTime"; label: "截止时间"; visible: endMode.currentIndex === 1 }
                    }
                }

                Section {
                    heading: "开奖与揭晓"
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        StageCheck { id: exclude; text: "不重复中奖" }
                        StageCheck { id: autoDraw; text: "自动开奖" }
                        StageCheck { id: continuousDraw; objectName: "autoContinuousDraw"; text: "自动连续开奖" }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: "揭晓顺序"; color: Theme.text }
                        OrderOption { id: reverse; objectName: "reverseReveal"; text: "倒序"; checked: true }
                        OrderOption { id: forward; text: "正序" }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }
    }

    Rectangle { Layout.fillWidth: true; Layout.topMargin: 12; height: 1; color: Theme.border }
    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 12
        spacing: 8
        Item { Layout.fillWidth: true }
        StageButton { text: "取消"; onClicked: form.cancelled() }
        StageButton {
            text: desk.state.saving ? "保存中…" : "保存抽奖"
            primary: true
            enabled: !desk.state.saving && keyword.text.trim().length > 0 && form.prizeNamesFilled
                && (!scheduled.checked || startTime.valid) && (!endMode.currentIndex || endTime.valid)
            onClicked: form.save()
        }
    }
}
