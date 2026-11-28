import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property int activeSlide: stage.pptInfo.index
    function revealCurrent() {
        if (visible && stage.pptMode && activeSlide > 0)
            list.positionViewAtIndex(activeSlide - 1, ListView.Contain)
    }
    onActiveSlideChanged: revealCurrent()
    onVisibleChanged: revealCurrent()
    ListView {
        id: list
        objectName: "pptSlideList"
        anchors.fill: parent
        clip: true
        spacing: 10
        model: stage.pptPlayer.slideModel
        ScrollBar.vertical: ScrollBar {}
        WheelHandler {
            target: null
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: event => {
                const step = (list.width - 10) / stage.pptInfo.aspect + 20
                const delta = event.pixelDelta.y !== 0
                    ? event.pixelDelta.y : event.angleDelta.y / 120 * step
                list.cancelFlick()
                const bottom = list.originY + Math.max(0, list.contentHeight - list.height)
                list.contentY = Math.max(list.originY, Math.min(bottom, list.contentY - delta))
                event.accepted = true
            }
        }
        delegate: Rectangle {
            required property var slide
            required property int index
            objectName: "pptSlideCard" + slide.index
            width: list.width
            height: (width - 10) / stage.pptInfo.aspect + 10
            radius: 7
            color: stage.pptMode && stage.pptInfo.index === slide.index ? Theme.selected : Theme.field
            border.color: stage.pptMode && stage.pptInfo.index === slide.index ? Theme.accent : Theme.border
            Accessible.name: "第 " + slide.index + " 页：" + slide.title
            Image {
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 5 }
                height: (parent.width - 10) / stage.pptInfo.aspect
                source: slide.thumbnail
                asynchronous: true
                fillMode: Image.PreserveAspectFit
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onDoubleClicked: stage.showPptSlide(slide.index)
            }
        }
    }
    Text {
        anchors.centerIn: parent
        width: parent.width - 12
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        text: stage.pptInfo.busy ? "正在读取主 PPT…" : "请在编排页选择主幻灯片"
        visible: list.count === 0
        color: Theme.muted
        font.pixelSize: 12
    }
}
