import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

Item {
    id: page
    property alias previewSlot: monitor
    readonly property string stateName: stage.interaction.state
    readonly property bool online: stateName === "connected" || stateName === "connecting"
    readonly property var link: stage.interaction.link
    readonly property bool linked: !!link.group
    readonly property bool hasImage: stage.preferences.qrPath.length > 0

    component Heading: Text {
        font.pixelSize: 19; font.weight: Font.DemiBold; color: Theme.text
    }
    component Status: Rectangle {
        property string caption
        property bool active
        implicitWidth: statusText.implicitWidth + 24; implicitHeight: 26; radius: 13
        color: active ? "#e0ebdf" : Theme.field
        Text {
            id: statusText
            anchors.centerIn: parent; text: parent.caption
            font.pixelSize: 12; color: parent.active ? "#36563e" : Theme.muted
        }
    }

    RowLayout {
        id: columns
        anchors { left: parent.left; right: parent.right; top: parent.top }
        readonly property real qrWidth: Math.max(0, (width - 18) * 430 / 940)
        spacing: Math.max(18, qrPanel.implicitHeight - botPanel.implicitHeight - groupPanel.implicitHeight)
        ColumnLayout {
            Layout.fillWidth: true; Layout.preferredWidth: 510; Layout.fillHeight: true
            spacing: 0
            Panel {
                id: botPanel
                objectName: "qqBotPanel"
                Layout.fillWidth: true; implicitHeight: credentials.implicitHeight + 48
                ColumnLayout {
                    id: credentials
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
                    spacing: 16
                    RowLayout {
                        Heading { text: "机器人" }
                        Item { Layout.fillWidth: true }
                        Status {
                            active: page.stateName === "connected"
                            caption: ({connected: "已连接", connecting: "连接中", error: "连接失败"})[page.stateName] || "未连接"
                        }
                    }
                    GridLayout {
                        columns: 2; rowSpacing: 10; columnSpacing: 16; Layout.fillWidth: true
                        Label { text: "AppID"; color: Theme.muted }
                        StageField {
                            id: appId; objectName: "appIdField"; Layout.fillWidth: true
                            Component.onCompleted: text = stage.credentials.appId
                            Accessible.name: "AppID"; readOnly: page.online
                        }
                        Label { text: "AppSecret"; color: Theme.muted }
                        StageField {
                            id: secret; objectName: "secretField"; Layout.fillWidth: true
                            Component.onCompleted: text = stage.credentials.secret
                            Accessible.name: "AppSecret"; echoMode: TextInput.Password; readOnly: page.online
                        }
                    }
                    RowLayout {
                        Layout.alignment: Qt.AlignRight
                        StageButton {
                            primary: true; text: page.online ? "断开" : "连接"
                            onClicked: {
                                if (!page.online && !stage.saveBot(appId.text, secret.text)) return
                                stage.toggleBot()
                            }
                        }
                    }
                }
            }
            Item {
                objectName: "qqGroupGap"
                Layout.fillHeight: true; Layout.minimumHeight: 18
            }
            Panel {
                id: groupPanel
                objectName: "activeGroupPanel"
                Layout.fillWidth: true
                implicitHeight: groupForm.implicitHeight + 48
                ColumnLayout {
                    id: groupForm
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
                    spacing: 12
                    RowLayout {
                        Heading { text: "活动群聊" }
                        Item { Layout.fillWidth: true }
                        Status { active: page.linked; caption: page.linked ? "已连接" : "未连接" }
                    }
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                        text: page.linked ? "群标识  " + page.link.group : "由群主或管理员在群内发送 /启用弹幕"
                        color: Theme.muted
                    }
                    Text {
                        visible: page.linked; color: Theme.muted
                        text: page.linked ? "有效期至 " + Qt.formatDateTime(new Date(page.link.expires), "yyyy-MM-dd HH:mm:ss") : ""
                    }
                    RowLayout {
                        Label { text: "舞台弹幕"; color: Theme.text }
                        Item { Layout.fillWidth: true }
                        IconButton {
                            symbol: stage.interaction.comments ? "eye" : "eye-off"
                            tip: stage.interaction.comments ? "隐藏弹幕" : "显示弹幕"
                            accent: stage.interaction.comments; onClicked: stage.toggleComments()
                        }
                    }
                }
            }
        }
        Panel {
            id: qrPanel
            objectName: "qrPanel"
            Layout.fillHeight: true
            Layout.preferredWidth: columns.qrWidth
            Layout.minimumWidth: columns.qrWidth; Layout.maximumWidth: columns.qrWidth
            implicitHeight: qrForm.implicitHeight + 48
            ColumnLayout {
                id: qrForm
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Heading { text: "入群二维码" }
                    Item { Layout.fillWidth: true }
                    Text { text: "输出预览"; color: Theme.muted; font.pixelSize: 12 }
                }
                Item {
                    Layout.fillWidth: true
                    implicitHeight: Math.min(width / stage.outputAspect, 285)
                    Item {
                        id: monitor
                        objectName: "qqMonitor"
                        anchors.centerIn: parent
                        width: Math.min(parent.width, parent.height * stage.outputAspect)
                        height: width / stage.outputAspect
                    }
                }
                RowLayout {
                    Label { text: "二维码图片"; color: Theme.text }
                    Text {
                        objectName: "qrPathLabel"
                        Layout.fillWidth: true
                        Layout.leftMargin: 6
                        text: stage.preferences.qrPath
                        textFormat: Text.PlainText
                        color: Theme.muted
                        font.pixelSize: 12
                        elide: Text.ElideMiddle
                        HoverHandler { id: qrPathHover }
                        ToolTip.visible: truncated && qrPathHover.hovered
                        ToolTip.text: text
                    }
                    IconButton { symbol: "folder"; tip: "选择二维码图片"; onClicked: stage.chooseQr() }
                }
                RowLayout {
                    Label { text: "输出到屏幕"; color: Theme.text }
                    Item { Layout.fillWidth: true }
                    IconButton {
                        objectName: "qrOutputButton"
                        enabled: page.hasImage; accent: stage.preferences.qrVisible
                        symbol: accent ? "eye" : "eye-off"; tip: accent ? "隐藏二维码" : "展示二维码"
                        onClicked: stage.toggleQr()
                    }
                }
            }
        }
    }
}
