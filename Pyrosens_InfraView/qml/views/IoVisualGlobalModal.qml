import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import PyrosensVision 1.0
import ".."
import "../components"

Popup {
    id: root
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(980, parent ? parent.width - 36 : 940)
    height: Math.min(720, parent ? parent.height - 36 : 680)
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property alias initialTab: tabs.currentIndex

    background: Rectangle { color: Theme.bgCard; radius: 10; border.color: Theme.borderActive; border.width: 1.5 }

    function numOr(txt, defVal) {
        var n = parseFloat(txt)
        return isNaN(n) ? defVal : n
    }

    onOpened: {
        var gs = deviceBridge.globalSettings
        storageInput.text = gs.storagePath || ""
        recPathInput.text = gs.recordingPath || ""
        recDurInput.text = String(gs.recordingDurationMin !== undefined ? gs.recordingDurationMin : 10)
        threshAudioInput.text = gs.thresholdAudio || ""
        critAudioInput.text = gs.criticalAudio || ""
        smtpInput.text = gs.smtpServer || ""
        smtpPortInput.text = gs.smtpPort || "587"
        smtpUserInput.text = gs.smtpUser || ""
        emailToInput.text = gs.emailTo || ""
        emailCcInput.text = gs.emailCc || ""
        emailBccInput.text = gs.emailBcc || ""
        smsUrlInput.text = gs.smsUrl || ""
        smsNumsInput.text = gs.smsNumbers || ""
        wsCombo.model = deviceBridge.listWorkspaces()

        var opc = deviceBridge.opcStatus
        opcEnableChk.checked = Boolean(opc.enabled)
        opcEndpointInput.text = opc.endpoint || ""
        opcPrefixInput.text = opc.prefix || ""

        var ret = deviceBridge.retractionStatus
        retAutoChk.checked = Boolean(ret.autoRetract)
        retThreshInput.text = String(ret.thresholdC || 250)
        pcbPortInput.text = ret.pcbPort || "COM3"
        pcbBaudInput.text = String(ret.pcbBaud || 115200)
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0

        Rectangle {
            Layout.fillWidth: true; height: 48; color: Theme.bgHeader; radius: 10; border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12; spacing: 10
                Text { text: "hub"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentCyan }
                Text { text: "COMMUNICATIONS, HARDWARE I/O, GLOBAL SETTINGS & SECURITY"; color: Theme.textPrimary; font.pixelSize: 13; font.weight: Font.Bold }
                Item { Layout.fillWidth: true }
                ModernButton { text: "✕"; implicitWidth: 34; implicitHeight: 28; onClicked: root.close() }
            }
        }

        TabBar {
            id: tabs; Layout.fillWidth: true
            TabButton { text: "I/O (AO/DO/DI)" }
            TabButton { text: "OPC Server" }
            TabButton { text: "Retraction & PCB" }
            TabButton { text: "Visual RTSP" }
            TabButton { text: "Global & Alerts" }
            TabButton { text: "Users & Help" }
        }

        StackLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; currentIndex: tabs.currentIndex

            // TAB 0: FULL I/O MODULE (AO 4-20mA / DO RELAY / DI TRIGGERS)
            ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true; contentWidth: availableWidth; clip: true
                ColumnLayout {
                    width: parent.width; spacing: 12
                    RowLayout {
                        Layout.fillWidth: true; Layout.margins: 14
                        Text { text: "INDUSTRIAL I/O MODULES (4-20mA ANALOG • RELAY DO • DIGITAL INPUT TRIGGERS)"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                        Item { Layout.fillWidth: true }
                        ComboBox { id: ioSysIpCombo; implicitWidth: 140; implicitHeight: 30; model: (typeof cameraBridge !== "undefined") ? cameraBridge.localIpList : ["192.168.1.15"] }
                        ModernButton { text: "Discover I/O Modules"; primary: true; implicitHeight: 30; onClicked: deviceBridge.discoverIoModules(ioSysIpCombo.currentText || "192.168.1.15") }
                    }
                    Repeater {
                        model: deviceBridge.ioModules
                        delegate: Rectangle {
                            Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14
                            implicitHeight: ioCol.implicitHeight + 24; radius: 8
                            color: Theme.bgCardAlt; border.color: Theme.borderCard; border.width: 1
                            ColumnLayout {
                                id: ioCol; anchors.fill: parent; anchors.margins: 12; spacing: 10
                                RowLayout {
                                    Layout.fillWidth: true
                                    Text { text: modelData.name + "  •  " + modelData.ip + ":" + modelData.port; color: Theme.textPrimary; font.pixelSize: 12; font.weight: Font.Bold }
                                    Item { Layout.fillWidth: true }
                                    Text { text: modelData.status + "  |  AO1 Output: " + modelData.ao1Ma + " mA"; color: Theme.accentGreen; font.pixelSize: 11; font.family: "Consolas"; font.weight: Font.Bold }
                                }
                                // Analog Output 4-20mA
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 10
                                    Text { text: "4-20mA AO Source:"; color: Theme.textSecondary; font.pixelSize: 11 }
                                    ComboBox {
                                        id: aoSrc; model: ["Frame Max", "Frame Min", "Camera VTemp"]; implicitWidth: 140
                                        currentIndex: Math.max(0, ["Frame Max", "Frame Min", "Camera VTemp"].indexOf(modelData.ao1Source || "Frame Max"))
                                    }
                                    Text { text: "Min (°C):"; color: Theme.textSecondary; font.pixelSize: 11 }
                                    TextField { id: aoMin; text: String(modelData.ao1Min !== undefined ? modelData.ao1Min : 0); implicitWidth: 64; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                    Text { text: "Max (°C):"; color: Theme.textSecondary; font.pixelSize: 11 }
                                    TextField { id: aoMax; text: String(modelData.ao1Max !== undefined ? modelData.ao1Max : 500); implicitWidth: 64; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                }
                                // Relay Digital Output
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 12
                                    CheckBox { id: do1Chk; text: "Relay DO1 Active"; checked: Boolean(modelData.do1State) }
                                    ComboBox {
                                        id: do1Cond; model: ["Above", "Below"]; implicitWidth: 96
                                        currentIndex: Math.max(0, ["Above", "Below"].indexOf(modelData.do1Cond || "Above"))
                                    }
                                    TextField { id: do1Thresh; text: String(modelData.do1Thresh !== undefined ? modelData.do1Thresh : 150); implicitWidth: 64; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                    CheckBox { id: do2Chk; text: "Relay DO2 Active"; checked: Boolean(modelData.do2State) }
                                }
                                // Digital Input (DI) Automated Actions
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 12
                                    Text { text: "On DI1 Trigger:"; color: Theme.textSecondary; font.pixelSize: 11 }
                                    CheckBox { id: diSnap; text: "Capture Snapshot"; checked: Boolean(modelData.di1TriggerSnap) }
                                    CheckBox { id: diRec; text: "Start Recording"; checked: Boolean(modelData.di1TriggerRec) }
                                    CheckBox { id: diCsv; text: "Log CSV"; checked: Boolean(modelData.di1TriggerCsv) }
                                    Item { Layout.fillWidth: true }
                                    ModernButton {
                                        text: "Apply I/O Config"; primary: true; implicitHeight: 28
                                        onClicked: deviceBridge.saveIoFullConfig(modelData.id, {
                                            ao1Source: aoSrc.currentText, ao1Min: root.numOr(aoMin.text, 0), ao1Max: root.numOr(aoMax.text, 500),
                                            do1State: do1Chk.checked, do1Cond: do1Cond.currentText, do1Thresh: root.numOr(do1Thresh.text, 150), do2State: do2Chk.checked,
                                            di1TriggerSnap: diSnap.checked, di1TriggerRec: diRec.checked, di1TriggerCsv: diCsv.checked
                                        })
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // TAB 1: OPC SERVER & LIVE TAGS
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 16; spacing: 12
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: 116; color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 8
                        Text { text: "OPC UA / DA SERVER CONFIGURATION"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            CheckBox { id: opcEnableChk; text: "Enable OPC Server" }
                            TextField { id: opcEndpointInput; placeholderText: "opc.tcp://localhost:4840/InfraView/Server"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            TextField { id: opcPrefixInput; placeholderText: "Tag Prefix"; Layout.preferredWidth: 160; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            ModernButton {
                                text: "Apply OPC"; primary: true; implicitHeight: 30
                                onClicked: deviceBridge.saveOpcConfig(opcEnableChk.checked, opcEndpointInput.text, opcPrefixInput.text)
                            }
                        }
                    }
                }
                Text { text: "LIVE PUBLISHED OPC TAGS"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                    model: deviceBridge.opcStatus.tags
                    delegate: Rectangle {
                        width: ListView.view.width; height: 34; radius: 5; color: Theme.bgCardAlt; border.color: Theme.borderCard; border.width: 1
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 8
                            Text { text: modelData.tag; color: Theme.textPrimary; font.pixelSize: 11; font.family: "Consolas"; Layout.fillWidth: true }
                            Text { text: modelData.value; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold; font.family: "Consolas" }
                        }
                    }
                }
            }

            // TAB 2: RETRACTION SYSTEM & PCB CONTROLLER
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 16; spacing: 12
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: 170; color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 14; spacing: 10
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "PNEUMATIC / MOTORIZED RETRACTION SHROUD"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                            Item { Layout.fillWidth: true }
                            Text { text: "State: " + deviceBridge.retractionStatus.state; color: Theme.accentGreen; font.pixelSize: 11; font.weight: Font.Bold }
                        }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            ModernButton { text: "Extend Camera"; primary: true; implicitHeight: 34; onClicked: deviceBridge.commandRetract("extend") }
                            ModernButton { text: "Emergency Retract"; danger: true; implicitHeight: 34; onClicked: deviceBridge.commandRetract("retract") }
                            CheckBox { id: retAutoChk; text: "Auto-Retract on Over-Temp (°C):" }
                            TextField { id: retThreshInput; text: "250"; implicitWidth: 70; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                        }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            Text { text: "PCB Serial Port:"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: pcbPortInput; text: "COM3"; implicitWidth: 90; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            Text { text: "Baud Rate:"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: pcbBaudInput; text: "115200"; implicitWidth: 90; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            Item { Layout.fillWidth: true }
                            ModernButton {
                                text: "Connect & Save PCB"; primary: true; implicitHeight: 30
                                onClicked: deviceBridge.saveRetractionPcbConfig(retAutoChk.checked, parseFloat(retThreshInput.text) || 250, pcbPortInput.text, parseInt(pcbBaudInput.text) || 115200)
                            }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
            }

            // TAB 3: VISUAL RTSP CAMERA
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 16; spacing: 10
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    TextField { id: rtspIpInput; text: "192.168.1.120"; placeholderText: "Camera IP"; Layout.preferredWidth: 130; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                    TextField { id: rtspUrlInput; text: "0"; placeholderText: "RTSP URL (rtsp://user:pass@ip:554/stream) or webcam index (0)"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                    TextField { id: rtspUserInput; text: "admin"; placeholderText: "User"; Layout.preferredWidth: 80; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                    TextField { id: rtspPassInput; text: "admin"; echoMode: TextInput.Password; placeholderText: "Pass"; Layout.preferredWidth: 80; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                    ModernButton {
                        text: deviceBridge.isVisualStreaming ? "Stop Stream" : "Start Visual Stream"
                        primary: !deviceBridge.isVisualStreaming; danger: deviceBridge.isVisualStreaming; implicitHeight: 32
                        onClicked: deviceBridge.isVisualStreaming ? deviceBridge.stopVisualStream() : deviceBridge.startVisualStream(rtspUrlInput.text)
                    }
                    ModernButton { text: "Save RTSP"; implicitHeight: 32; onClicked: deviceBridge.addVisualCamera(rtspIpInput.text, rtspUrlInput.text, rtspUserInput.text, rtspPassInput.text, 1280, 720) }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
                    Rectangle {
                        Layout.fillWidth: true; Layout.fillHeight: true; color: "#060A14"; radius: 8; border.color: Theme.borderCard; border.width: 1; clip: true
                        VisualVideoItem {
                            anchors.fill: parent
                            Component.onCompleted: deviceBridge.registerVisualItem(this)
                        }
                    }
                    Rectangle {
                        width: 240; Layout.fillHeight: true; color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 8; spacing: 6
                            Text { text: "SAVED VISUAL CAMERAS"; color: Theme.accentCyan; font.pixelSize: 10; font.weight: Font.Bold }
                            ListView {
                                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                                model: deviceBridge.visualCameras
                                delegate: Rectangle {
                                    width: ListView.view.width; height: 42; radius: 5; color: Theme.bgInput; border.color: Theme.borderInput; border.width: 1
                                    RowLayout {
                                        anchors.fill: parent; anchors.margins: 6; spacing: 6
                                        ColumnLayout {
                                            Layout.fillWidth: true; spacing: 1
                                            Text { text: modelData.IP || "RTSP"; color: Theme.textPrimary; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight; Layout.fillWidth: true }
                                            Text { text: modelData.URL || ""; color: Theme.textMuted; font.pixelSize: 9; elide: Text.ElideRight; Layout.fillWidth: true }
                                        }
                                        ModernButton { text: "Go"; primary: true; implicitWidth: 34; implicitHeight: 24; fontSize: 10; onClicked: { rtspUrlInput.text = modelData.URL || "0"; deviceBridge.startVisualStream(rtspUrlInput.text) } }
                                        ModernButton { text: "✕"; danger: true; implicitWidth: 26; implicitHeight: 24; fontSize: 10; onClicked: deviceBridge.deleteVisualCamera(modelData.ID) }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // TAB 4: GLOBAL SETTINGS, AUDIO, EMAIL (TO/CC/BCC), SMS & WORKSPACES
            ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true; contentWidth: availableWidth; clip: true
                ColumnLayout {
                    width: parent.width; spacing: 12
                    Rectangle {
                        Layout.fillWidth: true; Layout.margins: 14; implicitHeight: gGrid.implicitHeight + 92
                        color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 12; spacing: 8
                            Text { text: "STORAGE, ALARM AUDIO, EMAIL (TO/CC/BCC) & SMS GATEWAY"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                            GridLayout {
                                id: gGrid; columns: 2; columnSpacing: 12; rowSpacing: 8; Layout.fillWidth: true
                                Text { text: "Snapshot Storage Folder"; color: Theme.textSecondary; font.pixelSize: 11 }
                                TextField { id: storageInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                                Text { text: "Recording Folder"; color: Theme.textSecondary; font.pixelSize: 11 }
                                TextField { id: recPathInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                                Text { text: "Max Rec Segment (min)"; color: Theme.textSecondary; font.pixelSize: 11 }
                                TextField { id: recDurInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                                Text { text: "Threshold Audio (.wav)"; color: Theme.textSecondary; font.pixelSize: 11 }
                                TextField { id: threshAudioInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                                Text { text: "Critical Audio (.wav)"; color: Theme.textSecondary; font.pixelSize: 11 }
                                TextField { id: critAudioInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                                Text { text: "SMTP Server / Port / User"; color: Theme.textSecondary; font.pixelSize: 11 }
                                RowLayout {
                                    TextField { id: smtpInput; placeholderText: "smtp.company.com"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                    TextField { id: smtpPortInput; text: "587"; Layout.preferredWidth: 64; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                    TextField { id: smtpUserInput; placeholderText: "username"; Layout.preferredWidth: 140; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                }

                                Text { text: "Email To (comma-sep)"; color: Theme.textSecondary; font.pixelSize: 11 }
                                TextField { id: emailToInput; placeholderText: "ops@plant.com, lead@plant.com"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                                Text { text: "Email CC / BCC"; color: Theme.textSecondary; font.pixelSize: 11 }
                                RowLayout {
                                    TextField { id: emailCcInput; placeholderText: "CC addresses"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                    TextField { id: emailBccInput; placeholderText: "BCC addresses"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                }

                                Text { text: "SMS Gateway URL & Numbers"; color: Theme.textSecondary; font.pixelSize: 11 }
                                RowLayout {
                                    TextField { id: smsUrlInput; placeholderText: "https://sms-gateway/api"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                    TextField { id: smsNumsInput; placeholderText: "+9198..., +9199..."; Layout.preferredWidth: 180; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                }
                            }
                            ModernButton {
                                text: "Save Global Settings"; primary: true; Layout.alignment: Qt.AlignRight; implicitHeight: 30
                                onClicked: deviceBridge.saveGlobalSettings({
                                    storagePath: storageInput.text, recordingPath: recPathInput.text,
                                    recordingDurationMin: parseInt(recDurInput.text) || 10,
                                    thresholdAudio: threshAudioInput.text, criticalAudio: critAudioInput.text,
                                    smtpServer: smtpInput.text, smtpPort: smtpPortInput.text, smtpUser: smtpUserInput.text,
                                    emailTo: emailToInput.text, emailCc: emailCcInput.text, emailBcc: emailBccInput.text,
                                    smsUrl: smsUrlInput.text, smsNumbers: smsNumsInput.text
                                })
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.bottomMargin: 14
                        implicitHeight: 90; color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 12; spacing: 8
                            Text { text: "WORKSPACE PROFILES"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 8
                                TextField { id: wsNameInput; text: "workspace1"; Layout.preferredWidth: 180; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                ModernButton { text: "Save Workspace"; primary: true; implicitHeight: 30; onClicked: { deviceBridge.saveWorkspace(wsNameInput.text); wsCombo.model = deviceBridge.listWorkspaces() } }
                                ComboBox { id: wsCombo; Layout.fillWidth: true; implicitHeight: 30 }
                                ModernButton { text: "Load Workspace"; implicitHeight: 30; onClicked: if (wsCombo.currentText !== "") deviceBridge.loadWorkspace(wsCombo.currentText) }
                            }
                        }
                    }
                }
            }

            // TAB 5: USER ROLES, PERMISSIONS, MANUAL & ABOUT
            ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true; contentWidth: availableWidth; clip: true
                ColumnLayout {
                    width: parent.width; spacing: 12
                    Rectangle {
                        Layout.fillWidth: true; Layout.margins: 14; implicitHeight: authCol.implicitHeight + 28; color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                        ColumnLayout {
                            id: authCol; anchors.fill: parent; anchors.margins: 14; spacing: 8
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "ACTIVE USER: " + deviceBridge.currentUser.name + " (" + deviceBridge.currentUser.role + ")"; color: Theme.accentGreen; font.pixelSize: 12; font.weight: Font.Bold }
                                Item { Layout.fillWidth: true }
                                ModernButton { visible: deviceBridge.currentUser.isLoggedIn; text: "Sign Out"; implicitHeight: 26; fontSize: 10; onClicked: deviceBridge.logout() }
                            }
                            RowLayout {
                                spacing: 8
                                TextField { id: loginUser; text: "admin"; placeholderText: "Username"; Layout.preferredWidth: 180; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                TextField { id: loginPass; placeholderText: "Password"; echoMode: TextInput.Password; Layout.preferredWidth: 160; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                ModernButton {
                                    text: "Sign In"; primary: true; implicitHeight: 30
                                    onClicked: {
                                        if (deviceBridge.login(loginUser.text, loginPass.text)) loginPass.text = ""
                                    }
                                }
                            }
                            RowLayout {
                                spacing: 8
                                TextField { id: newUserName; placeholderText: "New Username"; Layout.preferredWidth: 140; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                TextField { id: newUserPass; placeholderText: "Password"; echoMode: TextInput.Password; Layout.preferredWidth: 120; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                ComboBox { id: newUserRole; model: [{id:1, name:"Admin"}, {id:2, name:"Operator"}, {id:3, name:"Viewer"}]; textRole: "name"; valueRole: "id"; implicitWidth: 120 }
                                ModernButton {
                                    text: "+ Add User"; implicitHeight: 30
                                    onClicked: {
                                        if (deviceBridge.createUser(newUserName.text, newUserPass.text, newUserRole.currentValue, "")) {
                                            newUserName.text = ""
                                            newUserPass.text = ""
                                        }
                                    }
                                }
                            }
                            Text { text: "REGISTERED USERS (" + deviceBridge.usersList.length + ")"; color: Theme.textSecondary; font.pixelSize: 10; font.weight: Font.Bold }
                            Flow {
                                Layout.fillWidth: true; spacing: 6
                                Repeater {
                                    model: deviceBridge.usersList
                                    delegate: Rectangle {
                                        height: 24; width: uChipLbl.implicitWidth + 16; radius: 4; color: Theme.bgInput; border.color: Theme.borderInput; border.width: 1
                                        Text { id: uChipLbl; anchors.centerIn: parent; text: modelData.NAME + " (" + modelData.RoleName + ")"; color: Theme.textPrimary; font.pixelSize: 10 }
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; implicitHeight: 160
                        color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 14; spacing: 8
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "PYROSENS INFRAVIEW STUDIO — HELP & USER MANUAL"; color: Theme.accentCyan; font.pixelSize: 12; font.weight: Font.Bold }
                                Item { Layout.fillWidth: true }
                                ModernButton { text: "Open User Manual (PDF)"; iconName: "menu_book"; primary: true; implicitHeight: 32; onClicked: deviceBridge.openUserManual() }
                            }
                            Text {
                                text: "Complete PySide6 + QML replacement for InfraView 2.0 supporting AccuOpt/Pyrosens GigE & USB thermal cameras (AOCameraSDKWrapper.dll), 11 palettes, Spot/Line/Ellipse/Rect/Polygon ROIs, Isotherms, LineScan, Charts, Histogram, Line Profile, 3D Thermal Surface, Above/Below/Delta/RoC Alarms, Radiometric Snapshots/Playback, OPC, I/O Modules, Retraction/PCB, Visual RTSP, and HTML Inspection Reports."
                                color: Theme.textSecondary; font.pixelSize: 11; wrapMode: Text.Wrap; Layout.fillWidth: true
                            }
                        }
                    }
                }
            }
        }
    }
}
