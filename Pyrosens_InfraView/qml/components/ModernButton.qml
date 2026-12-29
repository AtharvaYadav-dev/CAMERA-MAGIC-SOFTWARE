import QtQuick
import QtQuick.Controls
import ".."

Item {
    id: root

    property alias text: label.text
    property string iconName: ""
    property bool primary: false
    property bool danger: false
    property bool active: false
    property int fontSize: 12

    property color btnColor: (primary || danger) ? "transparent" : (active ? (Theme.isDark ? "#1A3254" : "#E0F2FE") : (Theme.isDark ? "#17233D" : "#FFFFFF"))
    property color hoverColor: Theme.isDark ? "#22355C" : "#F1F5F9"
    property color textColor: (primary || danger) ? "#FFFFFF" : (active ? Theme.accentCyan : Theme.textPrimary)
    property color borderColor: (primary || danger) ? "transparent" : (active ? Theme.accentCyan : (Theme.isDark ? "#28344E" : "#CBD5E1"))
    property int radius: 6

    signal clicked()

    implicitWidth: Math.max(72, rowContent.implicitWidth + 20)
    implicitHeight: 34

    readonly property color resolvedBg: {
        if (danger) return mouseArea.pressed ? "#b91c1c" : (mouseArea.containsMouse ? "#ef4444" : "#991b1b")
        if (primary) return mouseArea.pressed ? "#0099cc" : (mouseArea.containsMouse ? "#22d3ee" : "#00b4d8")
        return mouseArea.pressed ? (Theme.isDark ? "#121C30" : "#E2E8F0") : (mouseArea.containsMouse ? hoverColor : btnColor)
    }

    Rectangle {
        anchors.fill: parent
        radius: root.radius
        color: root.resolvedBg
        border.color: root.danger ? "#ef4444" : (root.primary ? "#00e5ff" : root.borderColor)
        border.width: (root.primary || root.danger || root.active) ? 1.5 : 1

        Behavior on color { ColorAnimation { duration: 110 } }

        Row {
            id: rowContent
            anchors.centerIn: parent
            spacing: 6

            Text {
                visible: root.iconName !== ""
                text: root.iconName
                font.family: "Material Icons"
                font.pixelSize: 15
                color: root.textColor
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                id: label
                visible: text !== ""
                color: root.textColor
                font.pixelSize: root.fontSize
                font.weight: (root.primary || root.danger || root.active) ? Font.Bold : Font.DemiBold
                font.family: "Segoe UI"
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    MouseArea {
        id: mouseArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
