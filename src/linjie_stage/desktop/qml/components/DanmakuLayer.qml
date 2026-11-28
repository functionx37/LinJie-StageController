import QtQuick

Item {
    id: danmakuRoot
    objectName: "danmakuLayer"
    clip: true
    property bool rendering: true
    property var lanes: []
    Connections {
        target: stage
        function onDanmaku(message) {
            danmakuRoot.showComment(message)
        }
    }
    function showComment(message) {
        if (!rendering || !stage.interaction.comments || width <= 0 || height <= 0) return
        let now = Date.now(), line = -1
        let size = Math.max(16, danmakuRoot.width / 64)
        for (let i=0; i<Math.floor(danmakuRoot.height/(size*1.7)); i++) {
            if ((danmakuRoot.lanes[i] || 0) < now) { line=i; break }
        }
        if (line < 0) return
        let item = comment.createObject(danmakuRoot, {segments:message.segments || [{type:"text",text:message.text}], ink:message.color || "white", fontSize:size, y:line*size*1.7+12})
        danmakuRoot.lanes[line] = now + (item.implicitWidth+size*3)/(danmakuRoot.width/8)*1000
        item.fly.start()
    }
    Component {
        id: comment
        Row {
            id: line
            objectName: "danmakuComment"
            visible: stage.interaction.comments
            property var segments: []
            property color ink: "white"
            property real fontSize: 28
            property alias fly: flight
            spacing: 1
            x: danmakuRoot.width
            Repeater {
                model: line.segments
                Item {
                    required property var modelData
                    width: modelData.type === "emoji" ? line.fontSize*1.45 : label.implicitWidth
                    height: line.fontSize*1.55
                    Text {
                        id: label
                        anchors.verticalCenter: parent.verticalCenter
                        visible: modelData.type === "text"
                        text: modelData.text || ""; textFormat: Text.PlainText
                        color: line.ink; font.pixelSize: line.fontSize; font.weight: Font.DemiBold
                        style: Text.Outline; styleColor: "#80000000"
                    }
                    Image {
                        objectName: modelData.type === "emoji" ? "qqEmoji" : ""
                        anchors.fill: parent; anchors.margins: 1
                        visible: modelData.type === "emoji"
                        source: modelData.url || ""; fillMode: Image.PreserveAspectFit
                    }
                }
            }
            NumberAnimation { id: flight; target: line; property: "x"; from: danmakuRoot.width; to: -line.implicitWidth; duration: (danmakuRoot.width+line.implicitWidth)/(danmakuRoot.width/8)*1000; onFinished: line.destroy() }
        }
    }
}
