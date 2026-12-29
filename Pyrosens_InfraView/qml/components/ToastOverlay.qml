import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

Item {
    id: root
    anchors.fill: parent
    z: 9999

    property int nextToastId: 1
    ListModel { id: toastModel }

    function dismissToast(tid) {
        for (var i = 0; i < toastModel.count; i++) {
            if (toastModel.get(i).toastId === tid) {
                toastModel.remove(i)
                return
            }
        }
    }

    Connections {
        target: typeof notifications !== "undefined" ? notifications : null
        function onToastTriggered(title, message, level) {
            var tid = root.nextToastId++
            toastModel.insert(0, { toastId: tid, title: title, message: message, level: level })
            if (toastModel.count > 4) toastModel.remove(4, toastModel.count - 4)
        }
    }

    Column {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 18
        anchors.bottomMargin: 42
        spacing: 8
        width: 340

        Repeater {
            model: toastModel
            delegate: Rectangle {
                width: 340
                height: col.implicitHeight + 18
                radius: 8
                color: Theme.isDark ? "#0F172A" : "#FFFFFF"
                border.width: 1.5
                border.color: model.level === "error" ? Theme.accentRed
                            : (model.level === "warning" ? Theme.accentAmber
                            : (model.level === "success" ? Theme.accentGreen : Theme.accentCyan))

                Timer {
                    interval: 4200
                    running: true
                    onTriggered: root.dismissToast(model.toastId)
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 10

                    Rectangle {
                        width: 4
                        Layout.fillHeight: true
                        radius: 2
                        color: parent.parent.border.color
                    }

                    ColumnLayout {
                        id: col
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            text: model.title
                            color: Theme.textPrimary
                            font.pixelSize: 12
                            font.weight: Font.Bold
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Text {
                            text: model.message
                            color: Theme.textSecondary
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }

                    Rectangle {
                        width: 24; height: 24; radius: 4
                        color: closeMa.containsMouse ? Theme.bgCardHover : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: "✕"
                            color: Theme.textMuted
                            font.pixelSize: 12
                        }
                        MouseArea {
                            id: closeMa
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.dismissToast(model.toastId)
                        }
                    }
                }
            }
        }
    }
}
