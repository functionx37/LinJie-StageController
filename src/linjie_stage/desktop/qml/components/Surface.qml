import QtQuick
import QtMultimedia

Rectangle {
    id: surface
    color: "black"; clip: true
    property bool rendering: visible && Window.window && Window.window.visible
    property bool monitor: false
    property var pb: PlaybackState.current
    readonly property bool blackedOut: pb.output === "black"
    Repeater {
        model: 2
        Item {
            required property int index
            anchors.fill: parent
            opacity: surface.pb.layers[index].opacity
                     * (surface.pb.pptVisible ? 0 : 1)
                     * (surface.pb.output === "blank" ? 0 : 1)
            Behavior on opacity { enabled: !surface.pb.pptVisible; NumberAnimation { duration: 180; easing.type: Easing.InOutQuad } }
            visible: surface.pb.output !== "blank" || opacity > 0
            VideoOutput {
                id: video
                anchors.fill: parent
                visible: surface.pb.layers[index].kind === "video"
                fillMode: VideoOutput.PreserveAspectFit
                endOfStreamPolicy: VideoOutput.KeepLastFrame
                Connections {
                    target: decks
                    function onSlotReset(slot) { if (slot === index) video.clearOutput() }
                }
                property bool receiving: surface.rendering && surface.pb.layers[index].kind === "video"
                onReceivingChanged: {
                    if (receiving) decks.attachSurface(index, video.videoSink, surface.monitor)
                    else decks.detachSurface(index, video.videoSink, surface.monitor)
                }
                Component.onCompleted: if (receiving) decks.attachSurface(index, video.videoSink, surface.monitor)
                Component.onDestruction: decks.detachSurface(index, video.videoSink, surface.monitor)
            }
            Image { anchors.fill: parent; source: surface.pb.layers[index].kind === "image" && !String(surface.pb.layers[index].source).toLowerCase().endsWith(".gif") ? surface.pb.layers[index].source : ""; fillMode: Image.PreserveAspectFit; asynchronous: true }
            AnimatedImage {
                anchors.fill: parent
                source: surface.pb.layers[index].kind === "image" && String(surface.pb.layers[index].source).toLowerCase().endsWith(".gif") ? surface.pb.layers[index].source : ""
                playing: surface.rendering && surface.pb.playing && visible
                fillMode: Image.PreserveAspectFit; cache: false
            }
        }
    }
    VideoOutput {
        id: pptVideo
        objectName: "pptVideoOutput"
        anchors.fill: parent
        z: 0.25
        fillMode: VideoOutput.PreserveAspectFit
        endOfStreamPolicy: VideoOutput.KeepLastFrame
        opacity: surface.pb.pptVisible ? 1 : 0
        property bool receiving: surface.rendering && surface.pb.pptVisible
        onReceivingChanged: {
            if (receiving) stage.pptPlayer.attachSink(videoSink)
            else stage.pptPlayer.detachSink(videoSink)
        }
        Component.onCompleted: if (receiving) stage.pptPlayer.attachSink(videoSink)
        Component.onDestruction: stage.pptPlayer.detachSink(videoSink)
    }
    Rectangle {
        anchors.fill: parent
        z: 0.5
        color: "black"
        opacity: surface.blackedOut ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
    }
    Item {
        z: 1
        width: 1280; height: surface.height / Math.max(0.001, scale)
        scale: surface.width / width; transformOrigin: Item.TopLeft
        DanmakuLayer { anchors.fill: parent; rendering: surface.rendering }
    }
    RaffleLayer {
        anchors.fill: parent
        z: 3
        rendering: surface.rendering
    }
    VotingLayer {
        anchors.fill: parent
        z: 4
        rendering: surface.rendering
    }
    Image {
        objectName: "groupQrOverlay"
        anchors.centerIn: parent
        readonly property real side: Math.min(parent.width, parent.height) * 0.85
        width: side; height: side
        source: stage.preferences.qrUrl
        z: 2
        visible: stage.preferences.qrVisible
        cache: false
        fillMode: Image.PreserveAspectFit
    }
}
