import QtQuick
import QtQuick.Controls

Item {
    id: canvasRoot
    property var strokes: []
    property var bounds: ({ minX: -50, maxX: 50, minY: -50, maxY: 50, width: 100, height: 100 })
    property real cursorX: 0.0
    property real cursorY: 0.0
    property bool showCursor: false

    property real zoomScale: 1.0
    property real panX: 0.0
    property real panY: 0.0

    onStrokesChanged: {
        canvas.requestPaint()
        fitView()
    }
    onCursorXChanged: canvas.requestPaint()
    onCursorYChanged: canvas.requestPaint()
    onShowCursorChanged: canvas.requestPaint()
    onWidthChanged: {
        canvas.requestPaint()
        fitView()
    }
    onHeightChanged: {
        canvas.requestPaint()
        fitView()
    }

    function fitView() {
        if (width <= 0 || height <= 0) return
        var bw = bounds && bounds.width > 0 ? bounds.width : 100
        var bh = bounds && bounds.height > 0 ? bounds.height : 100
        var pad = 40
        var sx = (width - pad) / Math.max(bw, 100)
        var sy = (height - pad) / Math.max(bh, 100)
        zoomScale = Math.min(sx, sy, 8.0)
        panX = width / 2
        panY = height / 2
        canvas.requestPaint()
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.bgCanvas
        clip: true

        Canvas {
            id: canvas
            anchors.fill: parent
            renderTarget: Canvas.FramebufferObject

            onPaint: {
                var ctx = getContext("2d")
                ctx.save()
                ctx.clearRect(0, 0, width, height)

                // Background
                ctx.fillStyle = Theme.bgCanvas
                ctx.fillRect(0, 0, width, height)

                // Apply Pan and Zoom
                ctx.translate(canvasRoot.panX, canvasRoot.panY)
                ctx.scale(canvasRoot.zoomScale, -canvasRoot.zoomScale) // Flip Y to CNC +Y up

                // 1. Draw 10mm Background Grid
                ctx.strokeStyle = Theme.canvasGrid
                ctx.lineWidth = 1 / canvasRoot.zoomScale
                ctx.beginPath()
                for (var gx = -100; gx <= 100; gx += 10) {
                    ctx.moveTo(gx, -100)
                    ctx.lineTo(gx, 100)
                }
                for (var gy = -100; gy <= 100; gy += 10) {
                    ctx.moveTo(-100, gy)
                    ctx.lineTo(100, gy)
                }
                ctx.stroke()

                // 2. Machine 100x100mm Field Boundary
                ctx.strokeStyle = Theme.canvasBoundary
                ctx.lineWidth = 1.5 / canvasRoot.zoomScale
                ctx.strokeRect(-50, -50, 100, 100)

                // 3. Center Origin Crosshair (0, 0)
                ctx.strokeStyle = Theme.canvasCrosshair
                ctx.lineWidth = 1.5 / canvasRoot.zoomScale
                ctx.beginPath()
                ctx.moveTo(-8, 0); ctx.lineTo(8, 0)
                ctx.moveTo(0, -8); ctx.lineTo(0, 8)
                ctx.stroke()

                // 4. Vector Toolpath Strokes
                ctx.lineJoin = "round"
                ctx.lineCap = "round"
                ctx.miterLimit = 2.0
                var strokeList = canvasRoot.strokes || []
                for (var i = 0; i < strokeList.length; i++) {
                    var st = strokeList[i]
                    var pts = st.points || []
                    if (pts.length < 2) continue

                    ctx.beginPath()
                    ctx.moveTo(pts[0].x, pts[0].y)
                    for (var p = 1; p < pts.length; p++) {
                        ctx.lineTo(pts[p].x, pts[p].y)
                    }

                    if (st.type === "jump") {
                        ctx.strokeStyle = Theme.canvasJumpStroke
                        ctx.lineWidth = 0.8 / canvasRoot.zoomScale
                    } else {
                        ctx.strokeStyle = Theme.canvasMarkStroke
                        ctx.lineWidth = 1.6 / canvasRoot.zoomScale
                    }
                    ctx.stroke()
                }

                // 5. Live Laser Spot Cursor
                if (canvasRoot.showCursor) {
                    ctx.fillStyle = Theme.canvasCursor
                    ctx.beginPath()
                    ctx.arc(canvasRoot.cursorX, canvasRoot.cursorY, 2.5 / canvasRoot.zoomScale, 0, Math.PI * 2)
                    ctx.fill()

                    ctx.strokeStyle = "#FFFFFF"
                    ctx.lineWidth = 1.0 / canvasRoot.zoomScale
                    ctx.stroke()
                }

                ctx.restore()
            }
        }

        // Pan & Zoom Mouse Area
        MouseArea {
            id: ma
            anchors.fill: parent
            hoverEnabled: true
            drag.target: null

            property real lastX: 0
            property real lastY: 0

            onPressed: function(mouse) {
                lastX = mouse.x
                lastY = mouse.y
            }

            onPositionChanged: function(mouse) {
                if (pressed) {
                    canvasRoot.panX += (mouse.x - lastX)
                    canvasRoot.panY += (mouse.y - lastY)
                    lastX = mouse.x
                    lastY = mouse.y
                    canvas.requestPaint()
                }
            }

            onWheel: function(wheel) {
                var factor = wheel.angleDelta.y > 0 ? 1.15 : 0.87
                var newScale = Math.max(0.1, Math.min(30.0, canvasRoot.zoomScale * factor))
                canvasRoot.zoomScale = newScale
                canvas.requestPaint()
            }

            onDoubleClicked: {
                canvasRoot.fitView()
            }
        }

        // Fit / Reset Zoom Button
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.right: parent.right
            anchors.margins: 12
            width: 32
            height: 32
            radius: 6
            color: fitMa.containsMouse ? "#1E293B" : "#111827"
            border.color: Theme.borderCard
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: "crop_free"
                font.family: "Material Icons"
                font.pixelSize: 18
                color: Theme.accentCyan
            }

            MouseArea {
                id: fitMa
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: canvasRoot.fitView()
                ToolTip.visible: containsMouse
                ToolTip.text: "Fit Design to View"
            }
        }
    }
}
