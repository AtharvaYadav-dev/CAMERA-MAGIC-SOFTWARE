import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../.."

// Global modal loading overlay during asynchronous CAD vector/raster file import.
// Blocks clicks and keyboard interaction on underlying controls until load completes or is cancelled.
Rectangle {
    id: overlayRoot

    readonly property bool active: (typeof cad !== "undefined" && cad) ? cad.isImportingFile : false
    readonly property real progressValue: (typeof cad !== "undefined" && cad) ? Math.max(0, Math.min(100, cad.importProgress)) : 0
    readonly property string fileName: (typeof cad !== "undefined" && cad && cad.importFileName) ? cad.importFileName : "Vector File"
    readonly property string stageText: (typeof cad !== "undefined" && cad && cad.importStage) ? cad.importStage : "Parsing vector geometry..."

    anchors.fill: parent
    z: 99999
    visible: active
    color: Qt.rgba(0.02, 0.04, 0.09, 0.72)

    // Absorb all pointer & wheel input so underlying buttons/canvas cannot be clicked while loading
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.WaitCursor
        acceptedButtons: Qt.AllButtons
        onPressed: function(mouse) { mouse.accepted = true }
        onReleased: function(mouse) { mouse.accepted = true }
        onClicked: function(mouse) { mouse.accepted = true }
        onWheel: function(wheel) { wheel.accepted = true }
    }

    // Centered modal loading card
    Rectangle {
        id: card
        anchors.centerIn: parent
        width: Math.min(440, parent.width - 48)
        height: contentCol.implicitHeight + 44
        radius: 14
        color: Theme.bgCard
        border.color: Theme.primary
        border.width: 1.5

        // Subtle top accent bar
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 4
            radius: 2
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: Theme.accentCyan }
                GradientStop { position: 0.5; color: Theme.accentBlue }
                GradientStop { position: 1.0; color: Theme.accentCyan }
            }
        }

        ColumnLayout {
            id: contentCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 24
            spacing: 14

            // Header row: pulsing indicator + title + percentage badge
            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                // Animated spinner ring
                Item {
                    width: 24
                    height: 24

                    Rectangle {
                        anchors.fill: parent
                        radius: 12
                        color: "transparent"
                        border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.22)
                        border.width: 2.5
                    }

                    Canvas {
                        id: spinnerCanvas
                        anchors.fill: parent
                        onPaint: {
                            var ctx = getContext("2d")
                            ctx.clearRect(0, 0, width, height)
                            ctx.beginPath()
                            ctx.arc(width / 2, height / 2, (width / 2) - 2, -Math.PI / 2, Math.PI * 0.45)
                            ctx.strokeStyle = Theme.primary.toString()
                            ctx.lineWidth = 2.5
                            ctx.lineCap = "round"
                            ctx.stroke()
                        }
                        RotationAnimator on rotation {
                            from: 0
                            to: 360
                            duration: 950
                            loops: Animation.Infinite
                            running: overlayRoot.visible
                        }
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Text {
                        text: "IMPORTING VECTOR DESIGN"
                        font.family: "Segoe UI, Inter, sans-serif"
                        font.pixelSize: 12
                        font.weight: Font.Bold
                        font.letterSpacing: 0.9
                        color: Theme.textPrimary
                    }

                    Text {
                        Layout.fillWidth: true
                        text: overlayRoot.fileName
                        elide: Text.ElideMiddle
                        font.family: "Segoe UI, Inter, sans-serif"
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                        color: Theme.primary
                    }
                }

                Rectangle {
                    radius: 6
                    color: Theme.bgCardAlt
                    border.color: Theme.borderCard
                    border.width: 1
                    implicitWidth: pctText.implicitWidth + 16
                    implicitHeight: 26

                    Text {
                        id: pctText
                        anchors.centerIn: parent
                        text: Math.round(overlayRoot.progressValue) + "%"
                        font.family: "Consolas, Monospace"
                        font.pixelSize: 12
                        font.weight: Font.Bold
                        color: Theme.primary
                    }
                }
            }

            // Stage description
            Text {
                Layout.fillWidth: true
                text: overlayRoot.stageText
                elide: Text.ElideRight
                font.family: "Segoe UI, Inter, sans-serif"
                font.pixelSize: 12
                color: Theme.textSecondary
            }

            // Progress bar track
            Rectangle {
                id: progressTrack
                Layout.fillWidth: true
                height: 10
                radius: 5
                color: Theme.bgInput
                border.color: Theme.borderMuted
                border.width: 1
                clip: true

                Rectangle {
                    id: progressFill
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    radius: 5
                    width: Math.max(progressTrack.height, progressTrack.width * (overlayRoot.progressValue / 100.0))

                    Behavior on width {
                        NumberAnimation { duration: 150; easing.type: Easing.OutCubic }
                    }

                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: Theme.accentBlue }
                        GradientStop { position: 1.0; color: Theme.accentCyan }
                    }
                }

                // Subtle moving shimmer over active progress bar so even long parse stages visibly animate
                Rectangle {
                    id: shimmer
                    width: 64
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    visible: overlayRoot.visible && overlayRoot.progressValue < 99.0
                    opacity: 0.28
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: "transparent" }
                        GradientStop { position: 0.5; color: "#FFFFFF" }
                        GradientStop { position: 1.0; color: "transparent" }
                    }

                    NumberAnimation on x {
                        from: -64
                        to: progressTrack.width
                        duration: 1250
                        loops: Animation.Infinite
                        running: shimmer.visible
                        easing.type: Easing.InOutQuad
                    }
                }
            }

            // Footer: info + Cancel button
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 2
                spacing: 10

                Text {
                    Layout.fillWidth: true
                    text: "UI actions locked until import completes."
                    font.family: "Segoe UI, Inter, sans-serif"
                    font.pixelSize: 11
                    color: Theme.textMuted
                }

                Rectangle {
                    id: cancelBtn
                    height: 30
                    implicitWidth: cancelTxt.implicitWidth + 24
                    radius: 6
                    color: cancelMa.containsMouse ? Theme.dangerGlow : Theme.bgCardAlt
                    border.color: cancelMa.containsMouse ? Theme.accentRed : Theme.borderInput
                    border.width: 1

                    Text {
                        id: cancelTxt
                        anchors.centerIn: parent
                        text: "Cancel"
                        font.family: "Segoe UI, Inter, sans-serif"
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                        color: cancelMa.containsMouse ? Theme.accentRed : Theme.textSecondary
                    }

                    MouseArea {
                        id: cancelMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (typeof cad !== "undefined" && cad) {
                                cad.cancelImport()
                            }
                        }
                    }
                }
            }
        }
    }
}
