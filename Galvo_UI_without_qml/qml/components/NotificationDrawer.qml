import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

Rectangle {
    id: drawerRoot
    width: 410
    height: 520
    radius: 14
    color: Theme.isDark ? "#0A101E" : "#FFFFFF"
    border.color: Theme.isDark ? "#1E2E48" : "#CBD5E1"
    border.width: 1.5
    clip: true

    scale: visible ? 1.0 : 0.90
    opacity: visible ? 1.0 : 0.0
    Behavior on scale {
        NumberAnimation { duration: 220; easing.type: Easing.OutBack }
    }
    Behavior on opacity {
        NumberAnimation { duration: 160; easing.type: Easing.OutQuad }
    }

    signal requestNavigate(string targetView)

    // Current filter tab: "all", "unread", "alarms"
    property string activeFilter: "all"
    property var notifBridge: (typeof notifications !== "undefined") ? notifications : null

    // Ambient drop shadow simulation
    Rectangle {
        anchors.fill: parent
        anchors.margins: -1
        radius: parent.radius + 1
        color: "transparent"
        border.color: Theme.isDark ? Qt.rgba(0, 229, 255, 0.18) : Qt.rgba(0, 0, 0, 0.10)
        border.width: 1
        z: -1
    }

    // Prevent background clicks and wheel scrolls on drawer body from dismissing or leaking to backside UI
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.AllButtons
        cursorShape: Qt.ArrowCursor
        onClicked: {}
        onWheel: function(wheel) {
            wheel.accepted = true
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        // Top Header Bar
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 36
            spacing: 8

            // Bell icon + title + counter
            RowLayout {
                Layout.alignment: Qt.AlignVCenter
                spacing: 8

                Rectangle {
                    width: 30
                    height: 30
                    radius: 15
                    color: Theme.isDark ? "#142036" : "#EFF6FF"
                    border.color: Theme.isDark ? "#1E3050" : "#DBEAFE"
                    border.width: 1

                    AppIcon {
                        anchors.centerIn: parent
                        name: "notifications"
                        size: 16
                        iconColor: Theme.accentCyan
                    }
                }

                Text {
                    text: "Notifications"
                    font.family: "Segoe UI, Inter, sans-serif"
                    font.pixelSize: 14
                    font.weight: Font.Bold
                    color: Theme.textPrimary
                    Layout.alignment: Qt.AlignVCenter
                }

                // Unread Count Badge
                Rectangle {
                    visible: drawerRoot.notifBridge ? drawerRoot.notifBridge.unreadCount > 0 : false
                    Layout.alignment: Qt.AlignVCenter
                    height: 20
                    radius: 10
                    color: "#D97706"
                    implicitWidth: unreadBadgeText.implicitWidth + 14

                    Text {
                        id: unreadBadgeText
                        anchors.centerIn: parent
                        text: ((drawerRoot.notifBridge && drawerRoot.notifBridge.unreadCount) || 0) + " new"
                        font.family: "Segoe UI, Inter, sans-serif"
                        font.pixelSize: 10
                        font.weight: Font.Bold
                        color: "#FFFFFF"
                    }
                }
            }

            Item { Layout.fillWidth: true }

            // Right Actions Group
            RowLayout {
                Layout.alignment: Qt.AlignVCenter
                spacing: 6

                // Mark All Read Button
                Rectangle {
                    visible: drawerRoot.notifBridge ? drawerRoot.notifBridge.unreadCount > 0 : false
                    height: 28
                    radius: 14
                    color: markMa.containsMouse ? (Theme.isDark ? "#1E2D48" : "#E2E8F0") : (Theme.isDark ? "#111B2C" : "#F1F5F9")
                    border.color: Theme.isDark ? "#243650" : "#CBD5E1"
                    border.width: 1
                    implicitWidth: markRow.implicitWidth + 16

                    RowLayout {
                        id: markRow
                        anchors.centerIn: parent
                        spacing: 5
                        AppIcon {
                            name: "done_all"
                            size: 14
                            iconColor: Theme.accentCyan
                        }
                        Text {
                            text: "Mark read"
                            font.family: "Segoe UI, Inter, sans-serif"
                            font.pixelSize: 10
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                        }
                    }

                    MouseArea {
                        id: markMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (drawerRoot.notifBridge) {
                                drawerRoot.notifBridge.markAllAsRead()
                            }
                        }
                    }
                }

                // Clear All Button
                Rectangle {
                    visible: drawerRoot.notifBridge ? (drawerRoot.notifBridge.list && drawerRoot.notifBridge.list.length > 0) : false
                    height: 28
                    radius: 14
                    color: clearMa.containsMouse ? (Theme.isDark ? "#2D1A1A" : "#FEE2E2") : (Theme.isDark ? "#111B2C" : "#F1F5F9")
                    border.color: clearMa.containsMouse ? "#EF4444" : (Theme.isDark ? "#243650" : "#CBD5E1")
                    border.width: 1
                    implicitWidth: clearRow.implicitWidth + 14

                    RowLayout {
                        id: clearRow
                        anchors.centerIn: parent
                        spacing: 4
                        AppIcon {
                            name: "delete_sweep"
                            size: 14
                            iconColor: clearMa.containsMouse ? "#EF4444" : Theme.textSecondary
                        }
                        Text {
                            text: "Clear"
                            font.family: "Segoe UI, Inter, sans-serif"
                            font.pixelSize: 10
                            font.weight: Font.DemiBold
                            color: clearMa.containsMouse ? "#EF4444" : Theme.textSecondary
                        }
                    }

                    MouseArea {
                        id: clearMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (drawerRoot.notifBridge) {
                                drawerRoot.notifBridge.clearAll()
                            }
                        }
                    }
                }

                // Close Flyout Button
                Rectangle {
                    width: 28
                    height: 28
                    radius: 14
                    color: closeMa.containsMouse ? (Theme.isDark ? "#243650" : "#E2E8F0") : "transparent"

                    AppIcon {
                        anchors.centerIn: parent
                        name: "close"
                        size: 16
                        iconColor: Theme.textSecondary
                    }

                    MouseArea {
                        id: closeMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: drawerRoot.visible = false
                    }
                }
            }
        }

        // Filter Tabs (All / Unread / Alarms)
        Rectangle {
            Layout.fillWidth: true
            height: 32
            radius: 8
            color: Theme.isDark ? "#080D1A" : "#F1F5F9"
            border.color: Theme.isDark ? "#162238" : "#E2E8F0"
            border.width: 1

            RowLayout {
                anchors.fill: parent
                anchors.margins: 2
                spacing: 2

                Repeater {
                    model: [
                        { key: "all", label: "All" },
                        { key: "unread", label: "Unread" },
                        { key: "alarms", label: "Alarms & Errors" }
                    ]

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        radius: 6
                        color: drawerRoot.activeFilter === modelData.key
                            ? (Theme.isDark ? "#16243E" : "#FFFFFF")
                            : (tabMa.containsMouse ? (Theme.isDark ? "#0F1A2E" : "#E2E8F0") : "transparent")
                        border.color: drawerRoot.activeFilter === modelData.key
                            ? Theme.accentCyan
                            : "transparent"
                        border.width: drawerRoot.activeFilter === modelData.key ? 1 : 0

                        Text {
                            anchors.centerIn: parent
                            text: modelData.label
                            font.family: "Segoe UI, Inter, sans-serif"
                            font.pixelSize: 10
                            font.weight: drawerRoot.activeFilter === modelData.key ? Font.Bold : Font.Normal
                            color: drawerRoot.activeFilter === modelData.key ? Theme.accentCyan : Theme.textSecondary
                        }

                        MouseArea {
                            id: tabMa
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: drawerRoot.activeFilter = modelData.key
                        }
                    }
                }
            }
        }

        // Notification Items List
        ListView {
            id: notifList
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 8
            boundsBehavior: Flickable.StopAtBounds

            ScrollBar.vertical: ScrollBar {
                active: true
                width: 4
                contentItem: Rectangle {
                    implicitWidth: 4
                    radius: 2
                    color: Theme.isDark ? "#1F314F" : "#CBD5E1"
                }
            }

            model: {
                if (!drawerRoot.notifBridge || !drawerRoot.notifBridge.list) return []
                var rawList = drawerRoot.notifBridge.list
                if (drawerRoot.activeFilter === "unread") {
                    return rawList.filter(function(n) { return !n.read })
                } else if (drawerRoot.activeFilter === "alarms") {
                    return rawList.filter(function(n) { return n.level === "error" || n.level === "warning" })
                }
                return rawList
            }

            // Empty state placeholder
            Item {
                anchors.centerIn: parent
                visible: notifList.count === 0
                width: parent.width - 40
                height: 140

                ColumnLayout {
                    anchors.centerIn: parent
                    spacing: 8

                    AppIcon {
                        Layout.alignment: Qt.AlignHCenter
                        name: drawerRoot.activeFilter === "unread" ? "done_all" : "notifications_none"
                        size: 36
                        iconColor: Theme.isDark ? "#283C5C" : "#94A3B8"
                    }

                    Text {
                        Layout.alignment: Qt.AlignHCenter
                        text: drawerRoot.activeFilter === "unread"
                            ? "All caught up! No unread messages."
                            : (drawerRoot.activeFilter === "alarms" ? "No critical alarms or warnings." : "Notification stream empty.")
                        font.family: "Segoe UI, Inter, sans-serif"
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                        color: Theme.textSecondary
                    }
                }
            }

            delegate: Rectangle {
                id: card
                width: notifList.width
                implicitHeight: cardCol.implicitHeight + 18
                radius: 10
                color: modelData.read
                    ? (Theme.isDark ? "#0D1627" : "#F8FAFC")
                    : (Theme.isDark ? "#13213B" : "#EEF2FF")
                border.color: {
                    if (modelData.level === "error") return "#EF4444"
                    if (modelData.level === "warning") return Theme.accentAmber
                    if (!modelData.read) return Theme.accentCyan
                    return Theme.isDark ? "#1C2B44" : "#E2E8F0"
                }
                border.width: (!modelData.read || modelData.level === "error" || modelData.level === "warning") ? 1.5 : 1

                property var notifBridge: drawerRoot.notifBridge

                ColumnLayout {
                    id: cardCol
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 6

                    // Top row: Level Icon, Title, Timestamp, Dismiss button
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        AppIcon {
                            name: {
                                if (modelData.level === "error") return "error"
                                if (modelData.level === "warning") return "warning"
                                if (modelData.level === "success") return "check_circle"
                                return "info"
                            }
                            size: 15
                            iconColor: {
                                if (modelData.level === "error") return "#EF4444"
                                if (modelData.level === "warning") return Theme.accentAmber
                                if (modelData.level === "success") return Theme.accentGreen
                                return Theme.accentCyan
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: modelData.title
                            font.family: "Segoe UI, Inter, sans-serif"
                            font.pixelSize: 11
                            font.weight: modelData.read ? Font.DemiBold : Font.Bold
                            color: {
                                if (modelData.level === "error") return "#EF4444"
                                if (modelData.level === "warning") return Theme.accentAmber
                                return Theme.textPrimary
                            }
                            elide: Text.ElideRight
                        }

                        Text {
                            text: modelData.time_ago || modelData.timestamp
                            font.family: "Segoe UI, Inter, sans-serif"
                            font.pixelSize: 9
                            color: Theme.textSecondary
                        }

                        // Dismiss single notification
                        Rectangle {
                            width: 18
                            height: 18
                            radius: 9
                            color: disMa.containsMouse ? (Theme.isDark ? "#283C5C" : "#E2E8F0") : "transparent"

                            AppIcon {
                                anchors.centerIn: parent
                                name: "close"
                                size: 11
                                iconColor: Theme.textSecondary
                            }

                            MouseArea {
                                id: disMa
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    var item = modelData
                                    var nb = card.notifBridge || drawerRoot.notifBridge
                                    if (nb && item && item.id) {
                                        nb.dismiss(item.id)
                                    }
                                }
                            }
                        }
                    }

                    // Message Body
                    Text {
                        Layout.fillWidth: true
                        text: modelData.message
                        font.family: "Segoe UI, Inter, sans-serif"
                        font.pixelSize: 10
                        color: modelData.read ? Theme.textSecondary : Theme.textPrimary
                        wrapMode: Text.WordWrap
                        lineHeight: 1.25
                    }

                    // Bottom Row: Action Deep Link (if target_view is specified)
                    RowLayout {
                        Layout.fillWidth: true
                        visible: modelData.target_view && modelData.target_view.length > 0
                        spacing: 4

                        Item { Layout.fillWidth: true }

                        Rectangle {
                            height: 22
                            radius: 4
                            color: actMa.containsMouse ? (Theme.isDark ? "#1E2E48" : "#DBEAFE") : "transparent"
                            border.color: Theme.accentCyan
                            border.width: 1
                            implicitWidth: actText.implicitWidth + 14

                            Text {
                                id: actText
                                anchors.centerIn: parent
                                text: {
                                    var tv = (modelData.target_view || "").toLowerCase()
                                    if (tv === "cad" || tv === "job") return "Open CAD Workspace →"
                                    if (tv === "focus" || tv === "dro" || tv === "stepper" || tv === "jog") return "Open Z-Focus →"
                                    if (tv === "laser") return "Open Laser Control →"
                                    if (tv === "config") return "Open Hardware Config →"
                                    if (tv === "matrix") return "Open Parameter Matrix →"
                                    if (tv === "calibrate" || tv === "cor") return "Open Calibration →"
                                    if (tv === "settings") return "Open Settings →"
                                    return "Go to Screen →"
                                }
                                font.family: "Segoe UI, Inter, sans-serif"
                                font.pixelSize: 9
                                font.weight: Font.DemiBold
                                color: Theme.accentCyan
                            }

                            MouseArea {
                                id: actMa
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    var item = modelData
                                    if (!item) return
                                    var nid = item.id
                                    var tv = item.target_view || ""
                                    var nb = card.notifBridge || drawerRoot.notifBridge
                                    if (nb) {
                                        if (!item.read) {
                                            nb.markAsRead(nid)
                                        }
                                        if (tv.length > 0) {
                                            nb.navigateTo(tv)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Click card body to mark as read
                MouseArea {
                    anchors.fill: parent
                    z: -1
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var item = modelData
                        if (!item) return
                        var nid = item.id
                        var tv = item.target_view || ""
                        var nb = card.notifBridge || drawerRoot.notifBridge
                        if (nb) {
                            if (!item.read) {
                                nb.markAsRead(nid)
                            }
                            if (tv.length > 0) {
                                nb.navigateTo(tv)
                            }
                        }
                    }
                }
            }
        }
    }
}

