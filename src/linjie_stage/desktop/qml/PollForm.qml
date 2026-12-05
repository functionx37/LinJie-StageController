import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ColumnLayout {
    id: form
    objectName: "pollForm"
    property var desk: stage.pollDesk
    property string pollId: ""
    property bool filled: false
    readonly property int optionLimit: numbering.currentIndex === 1 ? 9 : 26
    readonly property int preferredHeight: Math.max(360, options.count * 46 + 260)
    signal cancelled()
    spacing: 14

    ListModel { id: options }

    function check() {
        filled = Array.from({length: options.count}, (_, i) => options.get(i).labelText.trim()).every(Boolean)
    }
    function removeOption(index) {
        if (options.count <= 2) return
        options.remove(index)
        check()
    }
    function code(i) { return numbering.currentIndex === 1 ? String(i + 1) : String.fromCharCode(65 + i) }
    function load(id, initial) {
        pollId = id
        const s = initial || {}
        titleInput.text = s.title || ""
        numbering.currentIndex = s.numbering === "number" ? 1 : 0
        options.clear()
        for (const text of s.options || ["", "", "", ""]) options.append({labelText: text})
        multi.checked = s.multiple || false
        maxChoices.value = s.max_choices || 2
        mode.currentIndex = ({append: 0, replace: 1, ignore: 2})[s.change_mode] ?? 0
        showVoteDanmaku.checked = s.show_vote_danmaku ?? true
        check()
        scroll.contentItem.contentY = 0
    }
    function save() {
        const texts = Array.from({length: options.count}, (_, i) => options.get(i).labelText.trim())
        desk.save(pollId, {title: titleInput.text.trim(), numbering: numbering.currentIndex === 1 ? "number" : "letter",
            options: texts, multiple: multi.checked, max_choices: multi.checked ? maxChoices.value : 1,
            change_mode: ["append", "replace", "ignore"][mode.currentIndex],
            show_vote_danmaku: showVoteDanmaku.checked})
    }

    component Caption: Text {
        color: Theme.muted; font.pixelSize: 12
        wrapMode: Text.Wrap; textFormat: Text.PlainText
    }
    component Heading: Text { color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold }

    Heading { text: "投票标题" }
    StageField {
        id: titleInput; objectName: "pollTitleInput"
        Layout.fillWidth: true
        maximumLength: 60; Accessible.name: "投票标题"
    }
    RowLayout {
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 20
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 380
            spacing: 10
            RowLayout {
                Layout.fillWidth: true; Layout.preferredHeight: 38
                Heading { text: "投票选项" }
                Item { Layout.fillWidth: true }
                StageCombo {
                    id: numbering; objectName: "pollNumbering"
                    model: ["字母 A–Z", "数字 1–9"]
                    Layout.preferredWidth: 120; Accessible.name: "选项序号"
                }
            }
            ScrollView {
                id: scroll
                objectName: "pollOptionsScroll"
                Layout.fillWidth: true; Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true; wheelEnabled: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: scroll.availableWidth
                    spacing: 10
                    Repeater {
                        model: options
                        delegate: RowLayout {
                            id: optionRow
                            required property int index
                            required property string labelText
                            Layout.fillWidth: true; spacing: 8
                            Rectangle {
                                width: 32; height: 36; radius: 8; color: Theme.selected
                                Text { anchors.centerIn: parent; text: form.code(optionRow.index); color: Theme.accent; font.weight: Font.DemiBold }
                            }
                            StageField {
                                Layout.fillWidth: true
                                objectName: "pollOptionInput" + optionRow.index
                                text: optionRow.labelText; placeholderText: "选项内容"
                                maximumLength: 80
                                Accessible.name: "选项 " + form.code(optionRow.index)
                                onTextEdited: { options.setProperty(optionRow.index, "labelText", text); form.check() }
                            }
                            IconButton {
                                objectName: "deletePollOption" + optionRow.index
                                symbol: "close"; tip: "删除选项"; destructive: true
                                implicitWidth: 30; implicitHeight: 36; enabled: options.count > 2
                                onClicked: form.removeOption(optionRow.index)
                            }
                        }
                    }
                }
            }
            IconButton {
                objectName: "addPollOption"
                symbol: "add"; tip: "添加选项"; enabled: options.count < form.optionLimit
                onClicked: { options.append({labelText: ""}); form.check() }
            }
        }
        Rectangle {
            Layout.preferredWidth: 1; Layout.fillHeight: true
            color: Theme.border
        }
        ColumnLayout {
            objectName: "pollRuleSettings"
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 340
            spacing: 12
            RowLayout {
                Layout.fillWidth: true; Layout.preferredHeight: 38
                Heading { text: "投票规则" }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Caption {
                    objectName: "pollMultipleLabel"
                    text: "允许多选"; color: Theme.text; font.pixelSize: 14
                    TapHandler { onTapped: multi.checked = !multi.checked }
                }
                StageCheck {
                    id: multi; objectName: "pollMultiple"
                    Accessible.name: "允许多选"
                    text: ""; implicitWidth: 24
                    Layout.preferredWidth: 24; Layout.preferredHeight: 38
                    font.pixelSize: 14
                    leftPadding: 0; rightPadding: 0; topPadding: 0; bottomPadding: 0; spacing: 0
                }
                Item { Layout.fillWidth: true }
                StageStep {
                    id: maxChoices; objectName: "pollMaxChoices"
                    from: 1; to: Math.max(1, options.count); value: 2
                    enabled: multi.checked
                    Layout.preferredWidth: 100; Accessible.name: "多选上限"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text {
                    objectName: "pollRepeatLabel"
                    text: "多次投票时"; color: Theme.text; font.pixelSize: 14
                }
                Item { Layout.fillWidth: true }
                StageCombo {
                    id: mode; objectName: "pollChangeMode"
                    Layout.preferredWidth: 120
                    model: ["追加新选择", "替换原选择", "无视新选择"]
                    Accessible.name: "多次投票时"
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Caption {
                    objectName: "pollVoteDanmakuLabel"
                    text: "投票消息也作为弹幕上屏"; color: Theme.text; font.pixelSize: 14
                    TapHandler { onTapped: showVoteDanmaku.checked = !showVoteDanmaku.checked }
                }
                StageCheck {
                    id: showVoteDanmaku; objectName: "pollVoteDanmaku"
                    Accessible.name: "投票消息也作为弹幕上屏"
                    text: ""; implicitWidth: 24; checked: true
                    Layout.preferredWidth: 24; Layout.preferredHeight: 38
                    font.pixelSize: 14
                    leftPadding: 0; rightPadding: 0; topPadding: 0; bottomPadding: 0; spacing: 0
                }
                Item { Layout.fillWidth: true }
            }
            Item { Layout.fillHeight: true }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true }
        StageButton { text: "取消"; onClicked: form.cancelled() }
        StageButton {
            objectName: "savePollButton"
            text: desk.state.saving ? "保存中…" : "保存投票"; primary: true
            enabled: !desk.state.saving && titleInput.text.trim().length > 0 && form.filled && options.count <= form.optionLimit
            onClicked: form.save()
        }
    }
}
