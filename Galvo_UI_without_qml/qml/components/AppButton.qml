import QtQuick
import QtQuick.Controls

Rectangle {
    id: btn
    property string text: ""
    property string iconName: ""
    property color btnColor: Theme.accentCyan
    property color textColor: "#0A0F1D"
    property bool primary: true
    property bool danger: false
    property bool success: false
    property bool enabledState: true

    signal clicked()

    implicitWidth: Math.max(90, row.implicitWidth + 24)
    implicitHeight: 36
    radius: 6

    color: !enabledState ? "#1E293B" : (danger ? (ma.pressed ? "#991B1B" : (ma.containsMouse ? "#DC2626" : "#EF4444")) : (success ? (ma.pressed ? "#065F46" : (ma.containsMouse ? "#059669" : "#10B981")) : (primary ? (ma.pressed ? Qt.darker(btnColor, 1.2) : (ma.containsMouse ? Qt.lighter(btnColor, 1.15) : btnColor)) : (ma.pressed ? "#1E293B" : (ma.containsMouse ? "#1A2438" : "transparent")))))

    border.color: !enabledState ? "#334155" : (primary || danger || success ? "transparent" : (ma.containsMouse ? Theme.accentCyan : Theme.borderInput))
    border.width: primary || danger || success ? 0 : 1

    scale: enabledState && ma.pressed ? 0.96 : (enabledState && ma.containsMouse ? 1.02 : 1.0)
    Behavior on scale { NumberAnimation { duration: 90; easing.type: Easing.OutBack } }
    Behavior on color { ColorAnimation { duration: 120 } }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8

        Text {
            id: iconTxt
            visible: btn.iconName.length > 0
            text: btn.iconName
            font.family: "Material Icons"
            font.pixelSize: 16
            color: !btn.enabledState ? "#64748B" : (btn.primary || btn.danger || btn.success ? btn.textColor : Theme.accentCyan)
            anchors.verticalCenter: parent.verticalCenter
        }

        Text {
            text: btn.text
            font.family: "Inter"
            font.pixelSize: 12
            font.weight: Font.DemiBold
            color: !btn.enabledState ? "#64748B" : (btn.primary || btn.danger || btn.success ? btn.textColor : Theme.textPrimary)
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: btn.enabledState
        cursorShape: btn.enabledState ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            if (btn.enabledState) btn.clicked()
        }
    }
}
