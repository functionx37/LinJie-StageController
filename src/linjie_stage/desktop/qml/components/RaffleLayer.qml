import QtQuick
import QtWebEngine

Item {
    id: raffleLayer
    property bool rendering: true
    readonly property string pageUrl: stage.rafflePageUrl
    readonly property string payload: JSON.stringify(stage.interaction.stage ?? null)
    readonly property bool hasRaffle: stage.interaction.stage != null
    readonly property real outputScale: Math.max(0.001, width / 1920)

    // Use the same CSS canvas as the original 1920-wide OBS browser source.
    Loader {
        anchors.top: parent.top
        anchors.left: parent.left
        width: 1920
        height: Math.max(1, raffleLayer.height / raffleLayer.outputScale)
        scale: raffleLayer.outputScale
        transformOrigin: Item.TopLeft
        // Start Chromium only when there is a raffle to show. Once loaded, retain
        // the page through hidden previews and cleared raffles to preserve its state.
        active: raffleLayer.pageUrl.length > 0 && (raffleLayer.hasRaffle || status === Loader.Ready)
        visible: raffleLayer.rendering

        sourceComponent: WebEngineView {
            id: browser
            objectName: "raffleWebView"
            url: raffleLayer.pageUrl
            backgroundColor: "transparent"
            audioMuted: true
            enabled: false
            settings.playbackRequiresUserGesture: true

            property bool ready: false
            function publish() {
                if (ready) runJavaScript("window.setStageRaffle(" + raffleLayer.payload + ")")
            }

            onLoadingChanged: function(request) {
                if (request.status === WebEngineView.LoadStartedStatus) ready = false
                if (request.status === WebEngineView.LoadSucceededStatus) {
                    ready = true
                    publish()
                }
            }
            Connections {
                target: raffleLayer
                function onPayloadChanged() { browser.publish() }
            }
        }
    }
}
