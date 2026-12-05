import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    visible: stage.pptMode && PlaybackState.current.pptVisible
    readonly property var media: stage.pptInfo.media || []
    readonly property real slideWidth: Math.min(width, height * stage.pptInfo.aspect)
    readonly property real slideHeight: slideWidth / stage.pptInfo.aspect
    readonly property real slideLeft: (width - slideWidth) / 2
    readonly property real slideTop: (height - slideHeight) / 2
    // Keep delegates alive as position/state reports arrive, including during a drag.
    readonly property string layout: JSON.stringify(media.map(m => ({
        slideId: m.slideId, id: m.id, x: m.x, y: m.y, width: m.width, height: m.height
    })))

    function control(item, operation, value) {
        stage.pptMediaControl(item.slideId, item.id, operation, value || 0)
    }
    function timeLabel(milliseconds) {
        const seconds = Math.floor(Math.max(0, milliseconds) / 1000)
        return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0")
    }

    Repeater {
        model: JSON.parse(root.layout)
        Item {
            id: target
            required property var modelData
            readonly property var media: root.media.find(m => m.id === modelData.id
                                                          && m.slideId === modelData.slideId) || modelData
            property bool expanded: false
            x: root.slideLeft + modelData.x * root.slideWidth
            y: root.slideTop + modelData.y * root.slideHeight
            width: Math.max(12, modelData.width * root.slideWidth)
            height: Math.max(12, modelData.height * root.slideHeight)
            visible: !media.hidden && (!media.hideWhenStopped || media.state === 0 || media.state === 1)
                     && modelData.x < 1 && modelData.y < 1
                     && modelData.x + modelData.width > 0 && modelData.y + modelData.height > 0

            function hoverChanged() {
                if (shapeHover.hovered || barHover.hovered) {
                    hideTimer.stop()
                    expanded = true
                } else if (!volumePopup.opened) {
                    hideTimer.restart()
                }
            }
            Timer { id: hideTimer; interval: 600; onTriggered: target.expanded = false }
            HoverHandler { id: shapeHover; onHoveredChanged: target.hoverChanged() }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.control(target.media, target.media.state === 0 ? "pause" : "play")
            }
            Rectangle {
                id: bar
                objectName: "pptMediaBar" + target.modelData.id
                x: Math.max(-target.x, Math.min(0, root.width - target.x - width))
                y: target.y + target.height + height + 4 <= root.height ? target.height + 4 : -height - 4
                width: Math.min(340, root.width)
                height: 46
                radius: 8
                color: "#f2f0ece6"
                border.color: Theme.border
                visible: target.expanded
                HoverHandler { id: barHover; onHoveredChanged: target.hoverChanged() }
                MouseArea { anchors.fill: parent } // Consume clicks between controls.
                RowLayout {
                    anchors { fill: parent; margins: 4 }
                    spacing: 6
                    IconButton {
                        objectName: "pptMediaToggle" + target.modelData.id
                        symbol: target.media.state === 0 ? "pause" : "play"
                        tip: target.media.state === 0 ? "暂停 PPT 内媒体" : "播放 PPT 内媒体"
                        enabled: target.media.state !== 3
                        onClicked: root.control(target.media, target.media.state === 0 ? "pause" : "play")
                    }
                    StageSlider {
                        id: progress
                        objectName: "pptMediaSeek" + target.modelData.id
                        Layout.fillWidth: true
                        from: 0; to: Math.max(1, target.media.duration || 0)
                        enabled: target.media.state !== 3 && target.media.duration > 0
                        Binding {
                            target: progress; property: "value"
                            value: target.media.position || 0
                            when: !progress.pressed
                            restoreMode: Binding.RestoreNone
                        }
                        onPressedChanged: if (!pressed && enabled) root.control(target.media, "seek", Math.round(value))
                        onMoved: if (!pressed) root.control(target.media, "seek", Math.round(value))
                    }
                    Text {
                        text: root.timeLabel(progress.value) + " / " + root.timeLabel(target.media.duration || 0)
                        color: Theme.text; font.pixelSize: 11
                        Layout.rightMargin: 6
                    }
                    IconButton {
                        symbol: (target.media.volume || 0) > 0 ? "volume" : "volume-muted"
                        tip: "PPT 内媒体音量"
                        onClicked: volumePopup.open()
                    }
                }
                Popup {
                    id: volumePopup
                    x: bar.width - width; y: -height - 4
                    width: 150; height: 48
                    padding: 10
                    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
                    onOpened: { hideTimer.stop(); target.expanded = true }
                    onClosed: target.hoverChanged()
                    background: Rectangle { radius: 8; color: Theme.surface; border.color: Theme.border }
                    contentItem: StageSlider {
                        id: volume
                        from: 0; to: 1000
                        Binding {
                            target: volume; property: "value"
                            value: (target.media.volume === undefined ? 1 : target.media.volume) * 1000
                            when: !volume.pressed
                            restoreMode: Binding.RestoreNone
                        }
                        onPressedChanged: if (!pressed) root.control(target.media, "volume", Math.round(value))
                        onMoved: if (!pressed) root.control(target.media, "volume", Math.round(value))
                    }
                }
            }
        }
    }
}
