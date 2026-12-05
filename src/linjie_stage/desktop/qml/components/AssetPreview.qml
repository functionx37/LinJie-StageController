import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia

Column {
    id: preview
    property var pb: stage.previewPlayback
    readonly property var player: stage.previewPlayer
    spacing: 8
    Text {
        width: parent.width
        text: "素材预览"
        color: Theme.text; font.weight: Font.DemiBold
    }
    Rectangle {
        objectName: "assetPreviewFrame"
        width: parent.width; height: width / stage.outputAspect
        color: "black"; clip: true; radius: 6
        Repeater {
            model: 2
            Item {
                required property int index
                anchors.fill: parent
                opacity: preview.pb.layers[index].opacity
                VideoOutput {
                    id: video
                    anchors.fill: parent
                    visible: preview.pb.layers[index].kind === "video"
                    fillMode: VideoOutput.PreserveAspectFit
                    endOfStreamPolicy: VideoOutput.KeepLastFrame
                    Connections {
                        target: preview.player
                        function onSlotReset(slot) { if (slot === index) video.clearOutput() }
                    }
                    Component.onCompleted: preview.player.attachSink(index, video.videoSink)
                    Component.onDestruction: preview.player.detachSink(index, video.videoSink)
                }
                Image {
                    anchors.fill: parent
                    source: preview.pb.layers[index].kind === "image" && !String(preview.pb.layers[index].source).toLowerCase().endsWith(".gif") ? preview.pb.layers[index].source : ""
                    fillMode: Image.PreserveAspectFit; asynchronous: true
                }
                AnimatedImage {
                    anchors.fill: parent
                    source: preview.pb.layers[index].kind === "image" && String(preview.pb.layers[index].source).toLowerCase().endsWith(".gif") ? preview.pb.layers[index].source : ""
                    playing: preview.pb.playing && preview.visible
                    fillMode: Image.PreserveAspectFit; cache: false
                }
                Image { anchors.centerIn: parent; width: 48; height: 48; visible: preview.pb.layers[index].kind === "audio"; source: "../icons/music.svg" }
            }
        }
        Text { anchors.centerIn: parent; visible: stage.selected.kind === "none"; text: "单击素材预览"; color: "#aaaaaa"; font.pixelSize: 13 }
    }
    RowLayout {
        width: parent.width; spacing: 6; enabled: stage.selected.kind === "cue"
        IconButton {
            Layout.minimumWidth: 38; Layout.maximumWidth: 38
            symbol: preview.pb.playing ? "pause" : "play"
            tip: preview.pb.playing ? "暂停预览" : "播放预览"
            onClicked: stage.togglePreview()
            contentItem: Item {
                Image {
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: preview.pb.playing ? 0 : -2
                    width: 20; height: 20; sourceSize.width: 40; sourceSize.height: 40
                    source: "../icons/" + (preview.pb.playing ? "pause" : "play") + ".svg"
                }
            }
        }
        StageSlider { Layout.fillWidth: true; enabled: preview.pb.duration > 0; from: 0; to: Math.max(1, preview.pb.duration); value: preview.pb.position; onMoved: stage.seekPreview(value) }
        Text {
            text: Math.floor(preview.pb.position / 60000) + ":" + Math.floor(preview.pb.position / 1000 % 60).toString().padStart(2, "0")
            color: Theme.muted; font.pixelSize: 11; font.family: "Consolas"
        }
    }
    RowLayout {
        width: parent.width; spacing: 6
        Item {
            Layout.minimumWidth: 38; Layout.maximumWidth: 38; Layout.preferredHeight: 38
            Image {
                anchors.centerIn: parent; width: 20; height: 20
                source: "../icons/volume.svg"
                opacity: stage.selected.kind === "cue" ? 1 : 0.4
            }
        }
        StageSlider {
            objectName: "previewVolumeSlider"
            Layout.fillWidth: true; Layout.minimumWidth: 30; Layout.maximumWidth: 128
            enabled: stage.selected.kind === "cue" && stage.selected.mediaKind !== "image"
            from: 0; to: 4
            value: Math.sqrt(stage.selected.volume === undefined ? 1 : stage.selected.volume)
            onMoved: stage.edit("volume", Math.round(value * value * 100) / 100)
            Accessible.name: "素材音量"
            ToolTip.visible: hovered
            ToolTip.text: "100% 为原音量，超过 100% 可放大；也可直接输入数值"
        }
        StageStep {
            objectName: "assetVolumeInput"
            Layout.preferredWidth: 100
            enabled: stage.selected.kind === "cue" && stage.selected.mediaKind !== "image"
            from: 0; to: 1600; stepSize: 5
            value: Math.round((stage.selected.volume === undefined ? 1 : stage.selected.volume) * 100)
            font.pixelSize: 12
            textFromValue: function(value, locale) { return value + "%" }
            valueFromText: function(text, locale) { return Math.round(Number(text.replace(/%/g, "").trim())) }
            validator: RegularExpressionValidator { regularExpression: /\d{1,4}%?/ }
            onValueModified: stage.edit("volume", value / 100)
            Accessible.name: "素材音量百分比"
            ToolTip.visible: hovered
            ToolTip.text: "直接输入百分比；100% 为原音量，0% 为静音"
        }
        StageCombo {
            objectName: "previewAudioDeviceCombo"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            Layout.preferredWidth: Math.min(160, preview.width * 0.37)
            model: stage.previewAudioDevices; textRole: "name"
            currentIndex: stage.previewAudioDeviceIndex
            onActivated: stage.previewAudioDevice(currentIndex)
            font.pixelSize: 12
            Accessible.name: "预览音频输出"
            ToolTip.visible: hovered
            ToolTip.text: "预览音频输出 · " + currentText
            ToolTip.delay: 600
        }
    }
    Text {
        width: parent.width
        visible: stage.selected.volumeBusy === true
        text: "正在准备放大播放，完成后自动应用…"
        color: Theme.muted; font.pixelSize: 11; wrapMode: Text.Wrap
    }
}
