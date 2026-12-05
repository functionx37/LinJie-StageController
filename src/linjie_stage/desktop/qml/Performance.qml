import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

Item {
    id: performance
    property alias previewSlot: monitor
    property bool slidesPanel: false
    readonly property real sidebarWidth: Math.min(300, width * 0.29)
    readonly property real leftWidth: Math.max(1, width - sidebarWidth - 18)
    readonly property real previewWidth: Math.max(1, Math.min(leftWidth,
        Math.max(1, height - 26 - 14 - transport.implicitHeight) * stage.outputAspect))

    Item {
        id: previewColumn
        x: (performance.leftWidth - width) / 2
        width: performance.previewWidth
        Text {
            text: stage.outputActive ? "屏幕输出" : "输出预览"
            color: Theme.text; font.weight: Font.DemiBold
        }
        Item {
            id: monitor
            objectName: "performanceMonitor"
            y: 26
            width: parent.width
            height: width / stage.outputAspect
            MouseArea {
                objectName: "pptPreviewInput"
                anchors.fill: parent
                z: 10
                enabled: stage.pptMode
                cursorShape: Qt.PointingHandCursor
                acceptedButtons: Qt.LeftButton
                property real wheelRemainder: 0
                onClicked: stage.pptNext()
                onDoubleClicked: mouse => { mouse.accepted = false }
                onWheel: wheel => {
                    let delta = wheel.angleDelta.y || wheel.pixelDelta.y * 4
                    wheelRemainder += delta
                    while (Math.abs(wheelRemainder) >= 120) {
                        if (wheelRemainder > 0) { stage.pptPrevious(); wheelRemainder -= 120 }
                        else { stage.pptNext(); wheelRemainder += 120 }
                    }
                    wheel.accepted = true
                }
            }
            PptMediaControls {
                objectName: "pptMediaControls"
                anchors.fill: parent
                z: 11
            }
        }
        Transport {
            id: transport
            y: monitor.y + monitor.height + 14
            width: parent.width
        }
    }
    Panel {
        objectName: "performanceRundownPanel"
        x: performance.leftWidth + 18
        width: performance.sidebarWidth
        height: monitor.y + monitor.height
        ColumnLayout {
            anchors { fill: parent; margins: 14 }
            spacing: 12
            RowLayout {
                Text { text: performance.slidesPanel ? "PPT 预览" : "节目单"; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                Item { Layout.fillWidth: true }
                IconButton {
                    objectName: "togglePptSidebar"
                    symbol: "switch"
                    width: 28; height: 28; iconSize: 18
                    tip: performance.slidesPanel ? "切换至节目单" : "切换至 PPT 预览"
                    onClicked: {
                        performance.slidesPanel = !performance.slidesPanel
                        if (performance.slidesPanel) stage.loadPptPreview()
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
            Rundown { visible: !performance.slidesPanel; Layout.fillWidth: true; Layout.fillHeight: true }
            SlideList { visible: performance.slidesPanel; Layout.fillWidth: true; Layout.fillHeight: true }
        }
    }
    Panel {
        objectName: "performanceOutput"
        x: performance.leftWidth + 18
        y: transport.y
        width: performance.sidebarWidth
        height: transport.height
        ColumnLayout {
            anchors { fill: parent; margins: 12 }
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Text { objectName: "outputScreenLabel"; text: "画面"; color: Theme.muted; font.pixelSize: 14 }
                Item { Layout.fillWidth: true }
                StageCombo {
                    objectName: "outputScreenCombo"
                    Accessible.name: "画面输出屏幕"
                    Layout.preferredWidth: Math.min(200, (performance.sidebarWidth - 24) * 0.74)
                    Layout.minimumWidth: 0
                    implicitHeight: 32
                    font.pixelSize: 14
                    model: stage.screens; textRole: "name"
                    currentIndex: stage.outputScreenIndex
                    displayText: currentIndex < 0 ? (count ? "选择输出屏幕" : "未连接其他屏幕") : currentText
                    onActivated: stage.selectScreen(currentIndex)
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Text { objectName: "outputAudioLabel"; text: "声音"; color: Theme.muted; font.pixelSize: 14 }
                Item { Layout.fillWidth: true }
                StageCombo {
                    objectName: "outputAudioCombo"
                    Accessible.name: "声音输出设备"
                    Layout.preferredWidth: Math.min(200, (performance.sidebarWidth - 24) * 0.74)
                    Layout.minimumWidth: 0
                    implicitHeight: 32
                    font.pixelSize: 14
                    model: stage.audioDevices; textRole: "name"
                    currentIndex: stage.outputAudioIndex
                    displayText: currentIndex < 0 ? (count ? "选择声音设备" : "无可用声音设备") : currentText
                    onActivated: stage.audioDevice(currentIndex)
                }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                IconButton {
                    objectName: "outputToggle"
                    symbol: "screen-output"
                    checkable: true; checked: stage.outputActive; accent: checked
                    enabled: stage.outputActive || stage.outputReady
                    tip: stage.outputActive ? "收回屏幕输出" : "输出到屏幕"
                    Accessible.checkable: true; Accessible.checked: checked
                    onClicked: stage.toggleOutputWindow()
                }
            }
        }
    }
}
