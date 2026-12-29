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
    width: Math.min(920, parent ? parent.width - 40 : 880)
    height: Math.min(680, parent ? parent.height - 40 : 640)
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    background: Rectangle { color: Theme.bgCard; radius: 10; border.color: Theme.borderActive; border.width: 1.5 }

    function numOr(txt, defVal) {
        var n = parseFloat(txt)
        return isNaN(n) ? defVal : n
    }

    function refreshTargetRois() {
        if (typeof cameraBridge === "undefined") return
        var selCid = (camCombo.currentValue !== undefined) ? camCombo.currentValue : cameraBridge.activeCamId
        var summary = cameraBridge.roiSummaryList
        var camRois = [{ roiID: 0, roiName: "Frame", cameraID: selCid }]
        var allRois = [{ roiID: 0, roiName: "Frame", cameraID: selCid }]
        for (var i = 0; i < summary.length; i++) {
            var s = summary[i]
            allRois.push({ roiID: s.roiID, roiName: s.roiName + " (Cam " + s.cameraID + ")", cameraID: s.cameraID })
            if (s.cameraID === selCid) {
                camRois.push({ roiID: s.roiID, roiName: s.roiName, cameraID: s.cameraID })
            }
        }
        roiCombo.model = camRois
        refRoiCombo.model = allRois
    }

    function refreshCombos() {
        if (typeof cameraBridge === "undefined") return
        camCombo.model = cameraBridge.connectedCameras
        refreshTargetRois()
    }

    onOpened: refreshCombos()

    ColumnLayout {
        anchors.fill: parent; spacing: 0

        Rectangle {
            Layout.fillWidth: true; height: 48; color: Theme.bgHeader; radius: 10; border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12; spacing: 10
                Text { text: "notifications_active"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentRed }
                Text { text: "ROI ALARM ANALYSIS & EVENT LOGS"; color: Theme.textPrimary; font.pixelSize: 13; font.weight: Font.Bold }
                Item { Layout.fillWidth: true }
                ModernButton {
                    text: (typeof cameraBridge !== "undefined" && cameraBridge.alarmMuted) ? "Unmute Audio" : "Snooze / Mute"
                    active: typeof cameraBridge !== "undefined" && cameraBridge.alarmMuted
                    implicitHeight: 28
                    onClicked: cameraBridge.setAlarmMuted(!cameraBridge.alarmMuted)
                }
                ModernButton { text: "✕"; implicitWidth: 34; implicitHeight: 28; onClicked: root.close() }
            }
        }

        TabBar {
            id: alarmTabs
            Layout.fillWidth: true
            TabButton { text: "Configure Alarm Rules" }
            TabButton { text: "Alarm History Log (" + ((typeof cameraBridge !== "undefined") ? cameraBridge.alarmLogs.length : 0) + ")" }
        }

        StackLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; currentIndex: alarmTabs.currentIndex

            // TAB 1: RULE BUILDER + ACTIVE RULES
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 14; spacing: 12

                Rectangle {
                    Layout.fillWidth: true; implicitHeight: builderGrid.implicitHeight + 96
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 10
                        Text { text: "CREATE NEW ALARM ANALYSIS RULE"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }

                        GridLayout {
                            id: builderGrid; columns: 4; columnSpacing: 10; rowSpacing: 8; Layout.fillWidth: true

                            Text { text: "Camera"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: camCombo; Layout.fillWidth: true; textRole: "name"; valueRole: "camId"; onActivated: root.refreshTargetRois() }

                            Text { text: "Target ROI"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: roiCombo; Layout.fillWidth: true; textRole: "roiName"; valueRole: "roiID" }

                            Text { text: "Temp Source"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: srcCombo; Layout.fillWidth: true; model: ["Max", "Avg", "Min", "VTemp"] }

                            Text { text: "Condition"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: condCombo; Layout.fillWidth: true; model: ["Above", "Below", "Delta", "RateOfChange"] }

                            Text { text: "Threshold (°C)"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: threshInput; text: "120"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                            Text { text: "Critical (°C)"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: critInput; text: "160"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                            Text { text: "Deferment (sec)"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: deferInput; text: "0"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                            Text { text: "Audio Mode"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: audioCombo; Layout.fillWidth: true; model: ["Once", "Continuous", "Off"] }

                            Text { visible: condCombo.currentText === "Delta"; text: "Reference ROI"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { visible: condCombo.currentText === "Delta"; id: refRoiCombo; Layout.fillWidth: true; textRole: "roiName"; valueRole: "roiID" }

                            Text { visible: condCombo.currentText === "RateOfChange"; text: "RoC Interval (s)"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { visible: condCombo.currentText === "RateOfChange"; id: intervalInput; text: "60"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                        }

                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            CheckBox { id: snapChk; text: "One-Shot Snapshot" }
                            CheckBox { id: recChk; text: "Trigger Video Rec" }
                            CheckBox { id: visChk; text: "Visual Alert"; checked: true }
                            CheckBox { id: mailChk; text: "Email Alert" }
                            CheckBox { id: smsChk; text: "SMS Alert" }
                            Item { Layout.fillWidth: true }
                            ModernButton {
                                text: "+ Add Alarm Rule"; primary: true; implicitHeight: 32
                                onClicked: {
                                    var cid = camCombo.currentValue !== undefined ? camCombo.currentValue : 1
                                    var rid = roiCombo.currentValue !== undefined ? roiCombo.currentValue : 0
                                    var refIdx = refRoiCombo.currentIndex
                                    var refModelItem = (refIdx >= 0 && refRoiCombo.model && refIdx < refRoiCombo.model.length) ? refRoiCombo.model[refIdx] : null
                                    cameraBridge.addAlarmRule({
                                        cameraId: cid,
                                        roiId: rid,
                                        roiName: roiCombo.currentText || "Frame",
                                        ruleKind: condCombo.currentText,
                                        tempSource: srcCombo.currentText,
                                        threshold: root.numOr(threshInput.text, 100),
                                        criticalThreshold: root.numOr(critInput.text, 150),
                                        refCameraId: refModelItem && refModelItem.cameraID !== undefined ? refModelItem.cameraID : cid,
                                        refRoiId: refRoiCombo.currentValue !== undefined ? refRoiCombo.currentValue : 0,
                                        intervalSec: Math.round(root.numOr(intervalInput.text, 60)),
                                        defermentSec: Math.round(root.numOr(deferInput.text, 0)),
                                        audioMode: audioCombo.currentText,
                                        captureSnapshot: snapChk.checked,
                                        recordVideo: recChk.checked,
                                        visualAlert: visChk.checked,
                                        emailAlert: mailChk.checked,
                                        smsAlert: smsChk.checked
                                    })
                                }
                            }
                        }
                    }
                }

                // Active Rules List
                Text { text: "ACTIVE ALARM RULES"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                    model: (typeof cameraBridge !== "undefined") ? cameraBridge.alarmRules : []
                    delegate: Rectangle {
                        width: ListView.view.width; height: 42; radius: 6
                        color: Theme.bgCardAlt; border.color: Theme.borderCard; border.width: 1
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 8; spacing: 10
                            Text {
                                text: "Cam " + modelData.CameraID + " • " + modelData.ROIName + " [" + modelData.TempSource + " " + modelData.RuleKind + " " + modelData.Threshold + "° / Crit " + modelData.CriticalThreshold + "°] • Defer " + modelData.DefermentSec + "s • Audio: " + modelData.AudioMode
                                color: Theme.textPrimary; font.pixelSize: 11; elide: Text.ElideRight; Layout.fillWidth: true
                            }
                            ModernButton {
                                text: "Delete"; danger: true; implicitWidth: 68; implicitHeight: 26; fontSize: 10
                                onClicked: cameraBridge.deleteAlarmRule(modelData.ID)
                            }
                        }
                    }
                }
            }

            // TAB 2: ALARM LOGS
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 14; spacing: 10
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Text { text: "RECORDED ALARM EVENTS"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                    Item { Layout.fillWidth: true }
                    ModernButton { text: "Acknowledge All"; implicitHeight: 28; onClicked: cameraBridge.acknowledgeAlarmLogs(-1) }
                    ModernButton { text: "Clear Logs"; danger: true; implicitHeight: 28; onClicked: cameraBridge.clearAlarmLogs() }
                }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                    model: (typeof cameraBridge !== "undefined") ? cameraBridge.alarmLogs : []
                    delegate: Rectangle {
                        width: ListView.view.width; height: 36; radius: 6
                        color: modelData.Severity === "Critical" ? (Theme.isDark ? "#2A1215" : "#FEE2E2") : Theme.bgCardAlt
                        border.color: modelData.Severity === "Critical" ? Theme.accentRed : Theme.accentAmber; border.width: 1
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 8; spacing: 10
                            Text { text: modelData.Timestamp; color: Theme.textMuted; font.pixelSize: 10; font.family: "Consolas"; Layout.preferredWidth: 135 }
                            Text { text: modelData.Severity.toUpperCase(); color: modelData.Severity === "Critical" ? Theme.accentRed : Theme.accentAmber; font.pixelSize: 10; font.weight: Font.Bold; Layout.preferredWidth: 70 }
                            Text { text: modelData.CameraName + " / " + modelData.ROIName; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold; Layout.preferredWidth: 180 }
                            Text { text: modelData.Condition + " (Measured: " + Number(modelData.MeasuredTemp).toFixed(1) + "°)"; color: Theme.textSecondary; font.pixelSize: 11; Layout.fillWidth: true; elide: Text.ElideRight }
                        }
                    }
                }
            }
        }
    }
}
