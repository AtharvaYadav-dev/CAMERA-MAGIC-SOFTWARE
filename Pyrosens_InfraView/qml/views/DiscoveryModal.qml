import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Popup {
    id: root
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(860, parent ? parent.width - 48 : 820)
    height: Math.min(640, parent ? parent.height - 48 : 600)
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    background: Rectangle {
        color: Theme.bgCard
        radius: 10
        border.color: Theme.borderActive
        border.width: 1.5
    }

    property string selectedSysIp: (typeof cameraBridge !== "undefined" && cameraBridge.localIpList.length > 0) ? cameraBridge.localIpList[0] : "192.168.1.15"

    onOpened: if (typeof cameraBridge !== "undefined") cameraBridge.refreshLocalIps()

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Header
        Rectangle {
            Layout.fillWidth: true; height: 48
            color: Theme.bgHeader; radius: 10
            border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12
                Text { text: "sensors"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentCyan }
                Text { text: "CAMERA DISCOVERY, CONNECTION & LAYOUT"; color: Theme.textPrimary; font.pixelSize: 13; font.weight: Font.Bold }
                Item { Layout.fillWidth: true }
                ModernButton { text: "✕"; implicitWidth: 34; implicitHeight: 28; onClicked: root.close() }
            }
        }

        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true

            ColumnLayout {
                width: parent.width
                spacing: 14

                // 1. Network Discovery Card
                Rectangle {
                    Layout.fillWidth: true; Layout.topMargin: 14; Layout.leftMargin: 14; Layout.rightMargin: 14
                    implicitHeight: discCol.implicitHeight + 24
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        id: discCol
                        anchors.fill: parent; anchors.margins: 12; spacing: 10

                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            Text { text: "BROWSE CAMERAS OVER NETWORK (GigE / USB)"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                            Item { Layout.fillWidth: true }
                            Text { text: "Adapter IP:"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox {
                                id: sysIpCombo
                                implicitWidth: 150; implicitHeight: 30
                                model: (typeof cameraBridge !== "undefined") ? cameraBridge.localIpList : ["192.168.1.15"]
                                onCurrentTextChanged: root.selectedSysIp = currentText
                            }
                            ModernButton {
                                text: "Discover Cameras"
                                iconName: "refresh"
                                primary: true
                                implicitHeight: 30
                                onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.discoverCameras(sysIpCombo.currentText)
                            }
                        }

                        // Discovered List
                        Repeater {
                            model: (typeof cameraBridge !== "undefined") ? cameraBridge.discoveredCameras : []
                            delegate: Rectangle {
                                Layout.fillWidth: true; height: 42; radius: 6
                                color: Theme.bgInput; border.color: Theme.accentGreen; border.width: 1
                                RowLayout {
                                    anchors.fill: parent; anchors.margins: 8; spacing: 10
                                    Text { text: modelData.model + " (" + modelData.ip + ") SN: " + modelData.serial; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
                                    Item { Layout.fillWidth: true }
                                    ModernButton {
                                        text: "Connect"; primary: true; implicitHeight: 28
                                        onClicked: {
                                            cameraBridge.connectHardwareCamera(modelData.ip, root.selectedSysIp, modelData.model, modelData.camType, modelData.serial)
                                            root.close()
                                        }
                                    }
                                }
                            }
                        }

                        Text {
                            visible: typeof cameraBridge === "undefined" || cameraBridge.discoveredCameras.length === 0
                            text: "No live hardware cameras discovered yet. Use Configured Cameras below, Manual IP, or Add Demo Camera."
                            color: Theme.textMuted; font.pixelSize: 11
                        }
                    }
                }

                // 2. Configured Cameras (from AOIVData.db)
                Rectangle {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14
                    implicitHeight: cfgCol.implicitHeight + 24
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        id: cfgCol
                        anchors.fill: parent; anchors.margins: 12; spacing: 8
                        Text { text: "CONFIGURED CAMERAS (DATABASE)"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }

                        Repeater {
                            model: (typeof cameraBridge !== "undefined") ? cameraBridge.configuredCamerasList : []
                            delegate: Rectangle {
                                Layout.fillWidth: true; height: 40; radius: 6
                                color: Theme.bgInput; border.color: Theme.borderInput; border.width: 1
                                RowLayout {
                                    anchors.fill: parent; anchors.margins: 8; spacing: 10
                                    Text { text: modelData.CameraModel + "  •  " + modelData.CameraIP + "  •  SN: " + modelData.CameraSerialNumber; color: Theme.textPrimary; font.pixelSize: 11 }
                                    Item { Layout.fillWidth: true }
                                    ModernButton {
                                        text: "Connect Hardware"; implicitHeight: 26; fontSize: 11
                                        onClicked: {
                                            cameraBridge.connectHardwareCamera(modelData.CameraIP, root.selectedSysIp, modelData.CameraModel, modelData.CameraType, modelData.CameraSerialNumber)
                                            root.close()
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // 3. Manual IP Connect & Add Demo Camera
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; spacing: 12

                    // Manual Hardware IP
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: Math.max(168, manCol.implicitHeight + 24)
                        color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                        ColumnLayout {
                            id: manCol; anchors.fill: parent; anchors.margins: 12; spacing: 8
                            Text { text: "DIRECT IP CONNECTION"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
                            RowLayout {
                                spacing: 8
                                Text { text: "Camera IP:"; color: Theme.textSecondary; font.pixelSize: 11; Layout.preferredWidth: 70 }
                                TextField { id: manIp; text: "192.168.1.115"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            }
                            RowLayout {
                                spacing: 8
                                Text { text: "Serial No:"; color: Theme.textSecondary; font.pixelSize: 11; Layout.preferredWidth: 70 }
                                TextField { id: manSerial; text: "2026-01-03-04-1115"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            }
                            RowLayout {
                                spacing: 8
                                Text { text: "Model:"; color: Theme.textSecondary; font.pixelSize: 11; Layout.preferredWidth: 70 }
                                ComboBox {
                                    id: manModelCombo; Layout.fillWidth: true; implicitHeight: 28
                                    model: [
                                        { id: 8, name: "THERMCAM 640" },
                                        { id: 0, name: "THERMCAM 384" },
                                        { id: 1, name: "THERMCAM PRO" },
                                        { id: 5, name: "TE 700" },
                                        { id: 3, name: "THERMCAM 160" },
                                        { id: 2, name: "THERMCAM 80" }
                                    ]
                                    textRole: "name"; valueRole: "id"
                                }
                            }
                            ModernButton {
                                text: "Connect by IP"; primary: true; Layout.alignment: Qt.AlignRight; implicitHeight: 30
                                onClicked: {
                                    if (typeof cameraBridge !== "undefined") {
                                        var cidType = manModelCombo.currentValue !== undefined ? manModelCombo.currentValue : 8
                                        cameraBridge.connectHardwareCamera(manIp.text, root.selectedSysIp, manModelCombo.currentText || "THERMCAM 640", cidType, manSerial.text)
                                        root.close()
                                    }
                                }
                            }
                        }
                    }

                    // Demo Thermal Camera Simulator
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: Math.max(168, demoCol.implicitHeight + 24)
                        color: Theme.bgCardAlt; radius: 8; border.color: Theme.accentAmber; border.width: 1
                        ColumnLayout {
                            id: demoCol; anchors.fill: parent; anchors.margins: 12; spacing: 8
                            Text { text: "ADD DEMO / SIMULATED CAMERA"; color: Theme.accentAmber; font.pixelSize: 11; font.weight: Font.Bold }
                            RowLayout {
                                spacing: 8
                                Text { text: "Model:"; color: Theme.textSecondary; font.pixelSize: 11; Layout.preferredWidth: 55 }
                                ComboBox {
                                    id: demoModelCombo; Layout.fillWidth: true; implicitHeight: 28
                                    model: [
                                        { id: 4, label: "THERMCAM 640 (640×480)" },
                                        { id: 0, label: "THERMCAM 384 (384×288)" },
                                        { id: 3, label: "THERMCAM 160 (160×120)" },
                                        { id: 2, label: "THERMCAM 80 (80×64)" }
                                    ]
                                    textRole: "label"; valueRole: "id"
                                }
                            }
                            RowLayout {
                                spacing: 8
                                Text { text: "Scene:"; color: Theme.textSecondary; font.pixelSize: 11; Layout.preferredWidth: 55 }
                                ComboBox {
                                    id: demoSceneCombo; Layout.fillWidth: true; implicitHeight: 28
                                    model: ["Steel Mill (Live)", "PCB Hotspots", "Furnace Ladle", "Rotary Kiln"]
                                }
                            }
                            ModernButton {
                                text: "+ Add Demo Camera"; Layout.alignment: Qt.AlignRight; implicitHeight: 30
                                onClicked: {
                                    if (typeof cameraBridge !== "undefined") {
                                        cameraBridge.addDemoCamera("", demoModelCombo.currentValue, demoSceneCombo.currentIndex)
                                        root.close()
                                    }
                                }
                            }
                        }
                    }
                }

                // 4. Multi-Camera Grid Layout Picker
                Rectangle {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.bottomMargin: 14
                    implicitHeight: 74
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 10
                        Text { text: "MULTI-CAMERA LAYOUT:"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
                        Repeater {
                            model: ["1x1", "1x2", "2x2", "2x3", "3x3"]
                            delegate: ModernButton {
                                text: modelData
                                active: typeof cameraBridge !== "undefined" && cameraBridge.layoutMode === modelData
                                implicitWidth: 58; implicitHeight: 30
                                onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setLayoutMode(modelData)
                            }
                        }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }
    }
}
