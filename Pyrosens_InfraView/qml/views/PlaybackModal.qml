import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import PyrosensVision 1.0
import ".."
import "../components"

Popup {
    id: root
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(960, parent ? parent.width - 40 : 920)
    height: Math.min(700, parent ? parent.height - 40 : 660)
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    function openWithVideoDialog() {
        open()
        videoDialog.open()
    }

    function openWithSnapshotDialog() {
        open()
        snapDialog.open()
    }

    onClosed: playbackBridge.pausePlayback()

    Connections {
        target: typeof playbackBridge !== "undefined" ? playbackBridge : null
        function onFrameInfoChanged() {
            if (!pbSlider.pressed) pbSlider.value = playbackBridge.currentFrame
        }
        function onPlaybackStateChanged() {
            pbPalCombo.currentIndex = Math.max(0, playbackBridge.paletteId)
            if (playbackBridge.autoSpan) {
                pbSpanMin.text = String(playbackBridge.spanMinDisp)
                pbSpanMax.text = String(playbackBridge.spanMaxDisp)
            }
        }
    }

    background: Rectangle { color: Theme.bgCard; radius: 10; border.color: Theme.borderActive; border.width: 1.5 }

    FileDialog {
        id: videoDialog
        title: "Open Radiometric Video (.aoraw / .mp4)"
        nameFilters: ["Thermal Recordings (*.aoraw *.mp4 *.avi)", "All files (*)"]
        onAccepted: playbackBridge.openVideo(selectedFile.toString())
    }

    FileDialog {
        id: snapDialog
        title: "Open Radiometric Snapshot (.aot / .jpg)"
        nameFilters: ["Thermal Snapshots (*.aot *.npz *.jpg *.png)", "All files (*)"]
        onAccepted: playbackBridge.openSnapshot(selectedFile.toString())
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0

        // Header
        Rectangle {
            Layout.fillWidth: true; height: 48; color: Theme.bgHeader; radius: 10; border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12; spacing: 10
                Text { text: "movie"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentCyan }
                Text { text: "RADIOMETRIC PLAYBACK & SNAPSHOT ANALYZER"; color: Theme.textPrimary; font.pixelSize: 13; font.weight: Font.Bold }
                Item { Layout.fillWidth: true }
                ModernButton { text: "Open Video"; iconName: "video_file"; primary: true; implicitHeight: 30; onClicked: videoDialog.open() }
                ModernButton { text: "Open Snapshot"; iconName: "image"; implicitHeight: 30; onClicked: snapDialog.open() }
                ModernButton { text: "✕"; implicitWidth: 34; implicitHeight: 28; onClicked: { playbackBridge.stopPlayback(); root.close() } }
            }
        }

        // Video + Scale Bar
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 12; spacing: 8

            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true
                color: "#060A14"; radius: 8; border.color: Theme.borderCard; border.width: 1; clip: true

                ThermalVideoItem {
                    id: pbVideo
                    anchors.fill: parent
                    Component.onCompleted: playbackBridge.registerVideoItem(this)
                }

                MouseArea {
                    anchors.fill: parent; hoverEnabled: true
                    onPositionChanged: function(mouse) {
                        var dw = Math.max(1, pbVideo.drawW), dh = Math.max(1, pbVideo.drawH)
                        var ix = Math.round(((mouse.x - pbVideo.drawX) / dw) * pbVideo.imgW)
                        var iy = Math.round(((mouse.y - pbVideo.drawY) / dh) * pbVideo.imgH)
                        playbackBridge.updateHover(ix, iy)
                    }
                    onExited: playbackBridge.clearHover()
                }

                Rectangle {
                    visible: playbackBridge.hoverText !== ""
                    anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 10
                    height: 24; implicitWidth: pbHoverLbl.implicitWidth + 14; radius: 4
                    color: "#D90A0F1D"; border.color: Theme.accentCyan; border.width: 1
                    Text { id: pbHoverLbl; anchors.centerIn: parent; text: playbackBridge.hoverText; color: "#FFFFFF"; font.pixelSize: 11; font.family: "Consolas"; font.weight: Font.Bold }
                }
            }

            Rectangle {
                width: 44; Layout.fillHeight: true; color: Theme.bgSidebar; radius: 6; border.color: Theme.borderCard; border.width: 1
                ThermalScaleBarItem {
                    anchors.fill: parent; anchors.margins: 8
                    Component.onCompleted: playbackBridge.registerScaleItem(this)
                }
            }
        }

        // Scrubber + Transport + Post-Hoc Palette Controls
        Rectangle {
            Layout.fillWidth: true; height: 96; color: Theme.bgHeader; border.color: Theme.borderCard; border.width: 1
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 10; spacing: 6

                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Slider {
                        id: pbSlider
                        Layout.fillWidth: true
                        from: 0; to: Math.max(1, playbackBridge.totalFrames - 1); stepSize: 1
                        enabled: !playbackBridge.isSnapshotMode && playbackBridge.totalFrames > 1
                        onMoved: playbackBridge.seekFrame(Math.round(value))
                    }
                    Text { text: playbackBridge.infoText; color: Theme.textSecondary; font.pixelSize: 11; font.family: "Consolas" }
                }

                RowLayout {
                    Layout.fillWidth: true; spacing: 6
                    ModernButton { text: "<< Fast Back"; implicitHeight: 30; onClicked: playbackBridge.fastBackward() }
                    ModernButton { text: playbackBridge.isPlaying ? "Pause" : "Play"; primary: true; implicitHeight: 30; onClicked: playbackBridge.playPause() }
                    ModernButton { text: "Stop"; implicitHeight: 30; onClicked: playbackBridge.stopPlayback() }
                    ModernButton { text: "Fast Fwd >>"; implicitHeight: 30; onClicked: playbackBridge.fastForward() }
                    Text { visible: playbackBridge.isPlaying; text: playbackBridge.playbackSpeedLabel; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold; font.family: "Consolas" }

                    Rectangle { width: 1; height: 22; color: Theme.borderMuted }

                    Text { text: "Palette:"; color: Theme.textSecondary; font.pixelSize: 11 }
                    ComboBox {
                        id: pbPalCombo
                        implicitWidth: 118; implicitHeight: 30
                        model: (typeof cameraBridge !== "undefined") ? cameraBridge.paletteOptions : []
                        textRole: "name"; valueRole: "id"
                        onActivated: playbackBridge.setPalette(currentIndex)
                    }
                    ModernButton { text: "Invert"; active: playbackBridge.invertPalette; implicitWidth: 56; implicitHeight: 30; onClicked: playbackBridge.toggleInvert() }
                    ModernButton {
                        text: playbackBridge.autoSpan ? "Auto Span" : "Manual Span"
                        active: playbackBridge.autoSpan
                        implicitHeight: 30
                        onClicked: {
                            var lo = parseFloat(pbSpanMin.text)
                            var hi = parseFloat(pbSpanMax.text)
                            playbackBridge.setSpan(!playbackBridge.autoSpan, isNaN(lo) ? 20 : lo, isNaN(hi) ? 150 : hi)
                        }
                    }
                    TextField {
                        id: pbSpanMin; text: "20"; enabled: !playbackBridge.autoSpan; implicitWidth: 50; implicitHeight: 28; font.pixelSize: 10
                        color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 }
                    }
                    Text { text: ".."; color: Theme.textMuted; font.pixelSize: 11 }
                    TextField {
                        id: pbSpanMax; text: "150"; enabled: !playbackBridge.autoSpan; implicitWidth: 50; implicitHeight: 28; font.pixelSize: 10
                        color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 }
                        onAccepted: if (!playbackBridge.autoSpan) playbackBridge.setSpan(false, parseFloat(pbSpanMin.text) || 0, parseFloat(pbSpanMax.text) || 100)
                    }
                    ModernButton {
                        visible: !playbackBridge.autoSpan
                        text: "Set"; implicitWidth: 44; implicitHeight: 28; fontSize: 10
                        onClicked: {
                            var lo = parseFloat(pbSpanMin.text)
                            var hi = parseFloat(pbSpanMax.text)
                            playbackBridge.setSpan(false, isNaN(lo) ? 0 : lo, isNaN(hi) ? 100 : hi)
                        }
                    }
                    Item { Layout.fillWidth: true }
                }
            }
        }
    }
}
