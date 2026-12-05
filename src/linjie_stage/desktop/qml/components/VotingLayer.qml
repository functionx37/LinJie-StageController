import QtQuick
import QtWebEngine

Item {
    id: votingLayer
    property bool rendering: true
    readonly property string pageUrl: stage.pollPageUrl
    readonly property string payload: JSON.stringify(stage.interaction.poll ?? null)
    readonly property bool hasPoll: stage.interaction.poll != null
    readonly property real outputScale: Math.max(0.001, width / 1920)

    Loader {
        anchors.top: parent.top; anchors.left: parent.left
        width: 1920; height: Math.max(1, votingLayer.height / votingLayer.outputScale)
        scale: votingLayer.outputScale; transformOrigin: Item.TopLeft
        active: votingLayer.pageUrl.length > 0 && (votingLayer.hasPoll || status === Loader.Ready)
        visible: votingLayer.rendering
        sourceComponent: WebEngineView {
            id: browser
            objectName: "pollWebView"
            url: votingLayer.pageUrl; backgroundColor: "transparent"; audioMuted: true; enabled: false
            property bool ready: false
            function publish() { if (ready) runJavaScript("window.setStagePoll(" + votingLayer.payload + ")") }
            onLoadingChanged: function(request) {
                if (request.status === WebEngineView.LoadStartedStatus) ready = false
                if (request.status === WebEngineView.LoadSucceededStatus) { ready = true; publish() }
            }
            Timer {
                id: updateTimer
                interval: 80
                onTriggered: browser.publish()
            }
            Connections {
                target: votingLayer
                function onPayloadChanged() { if (!updateTimer.running) updateTimer.start() }
            }
        }
    }
}
