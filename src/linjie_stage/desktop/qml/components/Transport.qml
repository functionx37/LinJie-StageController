import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: transport
    objectName: "performanceTransport"
    property var pb: PlaybackState.current
    function time(ms) { let s = Math.max(0, Math.floor(ms / 1000)); return Math.floor(s / 60).toString().padStart(2, "0") + ":" + (s % 60).toString().padStart(2, "0") }
    implicitHeight: 158
    height: implicitHeight
    clip: true
    ColumnLayout {
        anchors { fill: parent; margins: Math.min(18, transport.width * 0.035) }
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text { text: transport.pb.progressEnabled ? transport.time(transport.pb.position) : "--:--"; color: Theme.muted; font.family: "Consolas"; font.pixelSize: 12 }
            StageSlider {
                objectName: "transportProgress"
                Layout.fillWidth: true; Layout.minimumWidth: 0
                from: 0; to: Math.max(1, transport.pb.duration)
                value: enabled ? transport.pb.position : 0
                enabled: transport.pb.progressEnabled
                showHandle: enabled
                onMoved: stage.seek(value)
            }
            Text { text: transport.pb.progressEnabled ? transport.time(transport.pb.duration) : "--:--"; color: Theme.muted; font.family: "Consolas"; font.pixelSize: 12 }
        }
        Item {
            id: controls
            Layout.fillWidth: true; Layout.fillHeight: true
            readonly property real sideWidth: Math.max(0, (width - centerButtons.width) / 2 - 10)
            Column {
                anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                width: controls.sideWidth
                spacing: 4
                Text {
                    width: parent.width; text: transport.pb.title
                    color: Theme.text; font.pixelSize: 17; font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: transport.pb.fault ? transport.pb.fault + " · 请重播或切待机"
                          : transport.pb.ppt ? "第 " + stage.pptInfo.index + " / " + stage.pptInfo.slides.length + " 页"
                          : stage.pptInfo.busy ? "正在打开 PPT…" : "NEXT   " + transport.pb.next
                    color: transport.pb.fault ? "#ff6868" : Theme.muted
                    font.pixelSize: 12; elide: Text.ElideRight
                }
            }
            Item {
                id: centerButtons
                parent: transport
                x: (parent.width - width) / 2
                y: controls.parent.y + controls.y + (controls.height - height) / 2
                height: 54
                width: goButton.width + 6 * (buttonWidth + spacing)
                readonly property real spacing: Math.min(12, controls.width * 0.017)
                readonly property real buttonWidth: Math.min(38, controls.width * 0.058)
                component TransportIcon: IconButton {
                    width: centerButtons.buttonWidth; height: 38
                    anchors.verticalCenter: parent.verticalCenter
                    iconSize: Math.min(24, centerButtons.buttonWidth - 8)
                }
                Row {
                    anchors.right: goButton.left; anchors.rightMargin: centerButtons.spacing
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: centerButtons.spacing; height: 38
                    TransportIcon {
                        objectName: "transportPrevious"
                        symbol: transport.pb.ppt ? "chevron-left" : "prev"; tip: transport.pb.ppt ? "上一步" : "上一个"
                        onClicked: transport.pb.ppt ? stage.pptPrevious() : stage.previous()
                    }
                    Item {
                        width: centerButtons.buttonWidth; height: 38
                        TransportIcon {
                            visible: !transport.pb.ppt
                            symbol: transport.pb.playing ? "pause" : "play"
                            tip: "暂停 / 继续"; onClicked: stage.pause()
                        }
                        TransportIcon {
                            visible: transport.pb.ppt
                            objectName: "transportPptNext"
                            symbol: "chevron-right"; tip: "下一步"
                            onClicked: stage.pptNext()
                        }
                    }
                    Item {
                        width: centerButtons.buttonWidth; height: 38
                        TransportIcon {
                            objectName: "transportNext"
                            visible: !transport.pb.ppt
                            symbol: "rewind"; tip: "重播"
                            onClicked: stage.restart()
                        }
                    }
                }
                StageButton {
                    id: goButton
                    objectName: "transportGo"
                    x: (parent.width - width) / 2
                    y: (parent.height - height) / 2
                    text: "GO"; width: Math.min(112, controls.width * 0.17); height: 54
                    font.pixelSize: 24; font.bold: true; primary: true
                    onClicked: stage.go()
                }
                Row {
                    anchors.left: goButton.right; anchors.leftMargin: centerButtons.spacing
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: centerButtons.spacing; height: 38
                    Item {
                        width: centerButtons.buttonWidth; height: 38
                        TransportIcon {
                            objectName: "transportPpt"
                            visible: !transport.pb.ppt
                            symbol: transport.pb.ppt ? "standby" : "ppt"
                            tip: transport.pb.ppt ? "待机 / 恢复" : "切换至 PPT"
                            accent: transport.pb.ppt && (transport.pb.output === "standby" || transport.pb.output === "blank")
                            onClicked: transport.pb.ppt ? stage.standby() : stage.enterPpt()
                        }
                    }
                    Item {
                        width: centerButtons.buttonWidth; height: 38
                        TransportIcon {
                            symbol: "standby"; tip: "待机 / 恢复"
                            accent: transport.pb.output === "standby" || transport.pb.output === "blank"
                            onClicked: stage.standby()
                        }
                    }
                    TransportIcon { symbol: "black"; tip: "黑屏 / 恢复"; accent: transport.pb.output === "black"; onClicked: stage.black() }
                }
            }
            RowLayout {
                objectName: "transportVolumeGroup"
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                width: Math.min(150, controls.sideWidth)
                spacing: 6
                enabled: !transport.pb.ppt
                opacity: enabled ? 1 : 0.45
                IconButton {
                    objectName: "transportMute"
                    Layout.preferredWidth: Math.min(34, controls.sideWidth * 0.4)
                    Layout.maximumWidth: Layout.preferredWidth
                    Layout.minimumWidth: 0
                    symbol: transport.pb.muted || transport.pb.volume === 0 ? "volume-muted" : "volume"
                    tip: transport.pb.muted || transport.pb.volume === 0 ? "解除静音" : "静音"
                    accent: transport.pb.muted || transport.pb.volume === 0
                    onClicked: stage.mute()
                }
                StageSlider {
                    objectName: "transportVolume"
                    Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.maximumWidth: 110
                    from: 0; to: 1; value: transport.pb.volume
                    onMoved: stage.volume(value)
                }
            }
        }
    }
}
