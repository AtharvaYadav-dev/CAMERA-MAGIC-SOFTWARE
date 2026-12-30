import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ThermCamVision 1.0
import ".."

Rectangle {
    id: root

    property var camModel: ({})
    property int camId: camModel.camId !== undefined ? camModel.camId : 1
    readonly property var camInfo: (typeof cameraBridge !== "undefined" && cameraBridge.cameraStates && cameraBridge.cameraStates[String(camId)])
                                   ? cameraBridge.cameraStates[String(camId)]
                                   : camModel
    property bool isSelected: (typeof cameraBridge !== "undefined" && cameraBridge.activeCamId === camId)
    property bool isFullscreen: false

    signal openCameraSettings(int camId)
    signal openRoiSettings(int roiId)
    signal toggleFullscreen(int camId)

    color: Theme.bgCard
    radius: 8
    border.width: isSelected ? 2 : 1
    border.color: isSelected ? Theme.accentCyan : Theme.borderCard
    clip: true

    property var liveStats: (typeof cameraBridge !== "undefined" && cameraBridge.liveTelemetry[String(camId)])
                            ? cameraBridge.liveTelemetry[String(camId)]
                            : ({ minTemp: "--", maxTemp: "--", vTemp: "--", spanMin: "0", spanMax: "100", spanMid: "50", fps: 0, hotX: 0, hotY: 0, coldX: 0, coldY: 0, hover: ({}), unitSymbol: "°C" })

    property var camRois: []
    property bool isDrawing: false
    property real drawStartX: 0
    property real drawStartY: 0
    property real drawCurX: 0
    property real drawCurY: 0
    property var polyVerts: []
    property int draggingRoiId: -1
    property int hoveredRoiId: -1
    property real dragLastImgX: 0
    property real dragLastImgY: 0
    property int contextRoiId: -1
    property real hoverScreenX: -1
    property real hoverScreenY: -1
    property string instantHoverText: ""
    property bool isPanning: false
    property real panLastX: 0
    property real panLastY: 0

    function refreshRoisAndRedraw() {
        if (typeof cameraBridge !== "undefined" && cameraBridge) {
            if (root.draggingRoiId > 0) {
                roiCanvas.requestPaint()
                return
            }
            var raw = cameraBridge.getRoisForCamera(camId)
            var cloned = []
            for (var i = 0; i < raw.length; i++) {
                var s = raw[i]
                cloned.push({
                    roiID: s.roiID,
                    cameraID: s.cameraID,
                    roiType: s.roiType,
                    roiName: s.roiName,
                    defineName: s.defineName,
                    startX: s.startX,
                    startY: s.startY,
                    endX: s.endX,
                    endY: s.endY,
                    polyVertices: s.polyVertices,
                    displayMin: s.displayMin,
                    displayAvg: s.displayAvg,
                    displayMax: s.displayMax,
                    displayHotCold: s.displayHotCold,
                    isHidden: s.isHidden,
                    hideName: s.hideName,
                    boundaryColor: s.boundaryColor,
                    labelColor: s.labelColor,
                    alarmColor: s.alarmColor,
                    chartColor: s.chartColor,
                    minDisp: s.minDisp,
                    maxDisp: s.maxDisp,
                    avgDisp: s.avgDisp,
                    minX: s.minX,
                    minY: s.minY,
                    maxX: s.maxX,
                    maxY: s.maxY,
                    alarmSeverity: s.alarmSeverity
                })
            }
            camRois = cloned
            roiCanvas.requestPaint()
        }
    }

    Connections {
        target: typeof cameraBridge !== "undefined" ? cameraBridge : null
        function onRoisChanged() { root.refreshRoisAndRedraw() }
        function onSelectedRoiChanged() { roiCanvas.requestPaint() }
        function onTelemetryChanged() { roiCanvas.requestPaint() }
        function onToolModeChanged() {
            root.polyVerts = []
            root.isDrawing = false
            root.refreshRoisAndRedraw()
        }
    }

    Component.onCompleted: refreshRoisAndRedraw()

    function screenToImg(sx, sy) {
        var dw = Math.max(1, videoSurface.drawW)
        var dh = Math.max(1, videoSurface.drawH)
        var ix = Math.round(((sx - videoSurface.drawX) / dw) * videoSurface.imgW)
        var iy = Math.round(((sy - videoSurface.drawY) / dh) * videoSurface.imgH)
        ix = Math.max(0, Math.min(videoSurface.imgW - 1, ix))
        iy = Math.max(0, Math.min(videoSurface.imgH - 1, iy))
        return { x: ix, y: iy }
    }

    function imgToScreen(ix, iy) {
        var sx = videoSurface.drawX + (ix / Math.max(1, videoSurface.imgW)) * videoSurface.drawW
        var sy = videoSurface.drawY + (iy / Math.max(1, videoSurface.imgH)) * videoSurface.drawH
        return { x: sx, y: sy }
    }

    function distToSegment(px, py, x1, y1, x2, y2) {
        var dx = x2 - x1, dy = y2 - y1
        var len2 = dx * dx + dy * dy
        var t = len2 > 0 ? Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / len2)) : 0
        return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
    }

    function hitTestRoi(imgX, imgY) {
        var pxScale = videoSurface.imgW / Math.max(1, videoSurface.drawW)
        var ptTol = Math.max(12, Math.round(18 * pxScale))
        for (var i = camRois.length - 1; i >= 0; i--) {
            var r = camRois[i]
            var rt = r.roiType
            if (rt === 1) {
                if (Math.hypot(imgX - r.startX, imgY - r.startY) <= ptTol) return r
            } else if (rt === 2) {
                if (distToSegment(imgX, imgY, r.startX, r.startY, r.endX, r.endY) <= Math.max(10, Math.round(12 * pxScale))) return r
            } else if (rt === 3) {
                var cx = (r.startX + r.endX) * 0.5, cy = (r.startY + r.endY) * 0.5
                var rx = Math.max(10, Math.abs(r.endX - r.startX) * 0.5 + 6)
                var ry = Math.max(10, Math.abs(r.endY - r.startY) * 0.5 + 6)
                var nx = (imgX - cx) / rx, ny = (imgY - cy) / ry
                if (nx * nx + ny * ny <= 1.0) return r
            } else if (rt === 4) {
                var x0 = Math.min(r.startX, r.endX) - 6
                var x1 = Math.max(r.startX, r.endX) + 6
                var y0 = Math.min(r.startY, r.endY) - 6
                var y1 = Math.max(r.startY, r.endY) + 6
                if (imgX >= x0 && imgX <= x1 && imgY >= y0 && imgY <= y1) return r
            } else if (rt === 5) {
                if (r.polyVertices) {
                    var toks = String(r.polyVertices).split(";")
                    var pts = []
                    for (var k = 0; k < toks.length; k++) {
                        var xy = toks[k].split(",")
                        if (xy.length >= 2) {
                            var vx = parseFloat(xy[0]), vy = parseFloat(xy[1])
                            if (!isNaN(vx) && !isNaN(vy)) pts.push({ x: vx, y: vy })
                        }
                    }
                    if (pts.length >= 3) {
                        var inside = false
                        var nearEdge = false
                        for (var a = 0, b = pts.length - 1; a < pts.length; b = a++) {
                            var xi = pts[a].x, yi = pts[a].y
                            var xj = pts[b].x, yj = pts[b].y
                            if (distToSegment(imgX, imgY, xi, yi, xj, yj) <= 10) {
                                nearEdge = true
                                break
                            }
                            var intersect = ((yi > imgY) !== (yj > imgY)) &&
                                            (imgX < (xj - xi) * (imgY - yi) / ((yj - yi) || 1e-9) + xi)
                            if (intersect) inside = !inside
                        }
                        if (nearEdge || inside) return r
                    }
                }
                if (Math.hypot(imgX - r.startX, imgY - r.startY) <= 24) return r
            }
        }
        return null
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ================= TOP CAMERA STREAM HEADER BAR ================= //
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            Layout.maximumHeight: 38
            color: Theme.bgCardHeader
            border.color: Theme.borderMuted
            border.width: 1

            Flickable {
                anchors.fill: parent
                clip: true
                contentWidth: Math.max(width, topHdrRow.implicitWidth + 18)
                contentHeight: height
                flickableDirection: Flickable.HorizontalFlick
                boundsBehavior: Flickable.StopAtBounds

                RowLayout {
                    id: topHdrRow
                    width: Math.max(parent.width, implicitWidth + 18)
                    height: parent.height
                    anchors.leftMargin: 10
                    anchors.rightMargin: 8
                    spacing: 8

                    Item { width: 2 }

                    // Status dot + Name
                    Rectangle {
                        visible: camInfo.showStatus !== false
                        width: 8; height: 8; radius: 4
                        color: camInfo.isDemo ? Theme.accentAmber : Theme.accentGreen
                    }

                Text {
                    text: (camInfo.name || "Camera") + (camInfo.isDemo ? " [DEMO]" : "")
                    color: Theme.textPrimary
                    font.pixelSize: 12
                    font.weight: Font.Bold
                    elide: Text.ElideRight
                }

                Text {
                    text: (camInfo.ip || "") + " • " + (camInfo.width || 640) + "×" + (camInfo.height || 480)
                    color: Theme.textMuted
                    font.pixelSize: 10
                    font.family: "Consolas"
                }

                // Live Telemetry Chips
                Rectangle {
                    visible: camInfo.showMaxTemp !== false
                    height: 22; radius: 4
                    implicitWidth: maxLbl.implicitWidth + 12
                    color: Theme.isDark ? "#2A1215" : "#FEE2E2"
                    border.color: Theme.accentRed; border.width: 1
                    Text {
                        id: maxLbl; anchors.centerIn: parent
                        text: "MAX " + (liveStats.maxTemp || "--")
                        color: Theme.isDark ? "#FCA5A5" : "#991B1B"
                        font.pixelSize: 10; font.weight: Font.Bold; font.family: "Consolas"
                    }
                }

                Rectangle {
                    visible: camInfo.showMinTemp !== false
                    height: 22; radius: 4
                    implicitWidth: minLbl.implicitWidth + 12
                    color: Theme.isDark ? "#082F49" : "#E0F2FE"
                    border.color: Theme.accentCyan; border.width: 1
                    Text {
                        id: minLbl; anchors.centerIn: parent
                        text: "MIN " + (liveStats.minTemp || "--")
                        color: Theme.isDark ? "#67E8F9" : "#075985"
                        font.pixelSize: 10; font.weight: Font.Bold; font.family: "Consolas"
                    }
                }

                Rectangle {
                    visible: camInfo.showVTemp !== false
                    height: 22; radius: 4
                    implicitWidth: vtLbl.implicitWidth + 12
                    color: Theme.bgInput
                    border.color: Theme.borderInput; border.width: 1
                    Text {
                        id: vtLbl; anchors.centerIn: parent
                        text: "VTemp " + (liveStats.vTemp || "--")
                        color: Theme.textSecondary
                        font.pixelSize: 10; font.family: "Consolas"
                    }
                }

                Text {
                    visible: camInfo.showFps !== false
                    text: (liveStats.fps || 0).toFixed(0) + " FPS"
                    color: Theme.accentGreen
                    font.pixelSize: 10; font.weight: Font.Bold; font.family: "Consolas"
                }

                Item { Layout.fillWidth: true }

                // Demo Scene Quick Switcher
                StyledComboBox {
                    visible: Boolean(camInfo.isDemo)
                    Layout.preferredWidth: 122
                    Layout.preferredHeight: 24
                    model: ["Steel Mill (Live)", "PCB Hotspots", "Furnace Ladle", "Rotary Kiln"]
                    currentIndex: camInfo.demoScene !== undefined ? camInfo.demoScene : 0
                    onActivated: if (typeof cameraBridge !== "undefined") cameraBridge.setDemoScene(camId, currentIndex)
                }

                // Line Scan quick toggle
                Rectangle {
                    height: 24; implicitWidth: 64; radius: 4
                    color: camInfo.lineScan ? Theme.accentCyan : Theme.bgInput
                    border.color: Theme.borderInput; border.width: 1
                    Text {
                        anchors.centerIn: parent
                        text: "LineScan"
                        color: camInfo.lineScan ? "#060A14" : Theme.textSecondary
                        font.pixelSize: 10; font.weight: Font.Bold
                    }
                    MouseArea {
                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            var nxt = !camInfo.lineScan
                            var ry = Math.round((camInfo.height || 480) / 2)
                            if (typeof cameraBridge !== "undefined") cameraBridge.setLineScan(camId, nxt, ry)
                            if (typeof deviceBridge !== "undefined") deviceBridge.saveLineScanConfig({ enabled: nxt, indexY: ry })
                        }
                    }
                }

                // Settings Gear
                Rectangle {
                    width: 26; height: 24; radius: 4
                    color: setMa.containsMouse ? Theme.bgCardHover : "transparent"
                    Text { anchors.centerIn: parent; text: "settings"; font.family: "Material Icons"; font.pixelSize: 15; color: Theme.textSecondary }
                    MouseArea {
                        id: setMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: root.openCameraSettings(camId)
                    }
                }

                // Fullscreen
                Rectangle {
                    width: 26; height: 24; radius: 4
                    color: fsMa.containsMouse ? Theme.bgCardHover : "transparent"
                    Text { anchors.centerIn: parent; text: root.isFullscreen ? "fullscreen_exit" : "fullscreen"; font.family: "Material Icons"; font.pixelSize: 16; color: Theme.textSecondary }
                    MouseArea {
                        id: fsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: root.toggleFullscreen(camId)
                    }
                }

                // Close Camera
                Rectangle {
                    width: 26; height: 24; radius: 4
                    color: clsMa.containsMouse ? "#7f1d1d" : "transparent"
                    Text { anchors.centerIn: parent; text: "close"; font.family: "Material Icons"; font.pixelSize: 15; color: clsMa.containsMouse ? "#FFFFFF" : Theme.textMuted }
                    MouseArea {
                        id: clsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.disconnectCamera(camId)
                    }
                }

                Item { width: 2 }
                }
            }
        }

        // ================= CENTER STREAM + THERMAL SCALE BAR ================= //
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Video + ROI Interactive Surface
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true

                ThermalVideoItem {
                    id: videoSurface
                    anchors.fill: parent
                    camId: root.camId
                    zoomFactor: camInfo.zoom !== undefined ? camInfo.zoom : 1.0
                    Component.onCompleted: {
                        if (typeof cameraBridge !== "undefined") cameraBridge.registerVideoItem(root.camId, this)
                    }
                }

                // ROI & Hot/Cold Interactive Canvas
                Canvas {
                    id: roiCanvas
                    anchors.fill: parent
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)

                        var unitSym = liveStats.unitSymbol || "°C"

                        // 1. Frame Hot / Cold Markers
                        if (typeof cameraBridge !== "undefined" && cameraBridge.showHotCold) {
                            var hp = imgToScreen(liveStats.hotX || 0, liveStats.hotY || 0)
                            ctx.strokeStyle = "#EF4444"
                            ctx.fillStyle = "#EF4444"
                            ctx.lineWidth = 1.5
                            ctx.beginPath()
                            ctx.moveTo(hp.x, hp.y - 7); ctx.lineTo(hp.x - 6, hp.y + 4); ctx.lineTo(hp.x + 6, hp.y + 4); ctx.closePath()
                            ctx.stroke()
                            ctx.font = "bold 10px Consolas"
                            ctx.fillText("H " + (liveStats.maxTemp || ""), hp.x + 8, hp.y + 3)

                            var cp = imgToScreen(liveStats.coldX || 0, liveStats.coldY || 0)
                            ctx.strokeStyle = "#00E5FF"
                            ctx.fillStyle = "#00E5FF"
                            ctx.beginPath()
                            ctx.moveTo(cp.x, cp.y + 7); ctx.lineTo(cp.x - 6, cp.y - 4); ctx.lineTo(cp.x + 6, cp.y - 4); ctx.closePath()
                            ctx.stroke()
                            ctx.fillText("C " + (liveStats.minTemp || ""), cp.x + 8, cp.y + 3)
                        }

                        // 2. Render Saved ROIs
                        var selRoiId = (typeof cameraBridge !== "undefined") ? cameraBridge.selectedRoiId : -1
                        var liveMap = (typeof cameraBridge !== "undefined" && cameraBridge.liveRoiStats) ? cameraBridge.liveRoiStats : ({})
                        for (var i = 0; i < camRois.length; i++) {
                            var r = camRois[i]
                            var rt = r.roiType
                            var isSelRoi = (r.roiID === selRoiId)
                            var rLive = liveMap[String(r.roiID)]
                            var alarmSev = rLive ? (rLive.alarmSeverity || "") : (r.alarmSeverity || "")
                            var hasAlarm = alarmSev !== ""
                            var strokeCol = hasAlarm ? (r.alarmColor || "#EF4444") : (isSelRoi ? "#FFFFFF" : (r.boundaryColor || "#00E5FF"))
                            var lblCol = r.labelColor || "#FFFFFF"
                            ctx.strokeStyle = strokeCol
                            ctx.fillStyle = lblCol
                            ctx.lineWidth = isSelRoi ? 2.8 : (hasAlarm ? 2.5 : 1.8)

                            var p1 = imgToScreen(r.startX, r.startY)
                            var p2 = imgToScreen(r.endX, r.endY)

                            if (rt === 1) {
                                // Point / Spot
                                ctx.beginPath()
                                ctx.moveTo(p1.x - 8, p1.y); ctx.lineTo(p1.x + 8, p1.y)
                                ctx.moveTo(p1.x, p1.y - 8); ctx.lineTo(p1.x, p1.y + 8)
                                ctx.stroke()
                                ctx.beginPath(); ctx.arc(p1.x, p1.y, 4, 0, Math.PI * 2); ctx.stroke()
                            } else if (rt === 2) {
                                // Line
                                ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.lineTo(p2.x, p2.y); ctx.stroke()
                            } else if (rt === 3) {
                                // Ellipse
                                var cx = (p1.x + p2.x) * 0.5, cy = (p1.y + p2.y) * 0.5
                                var rx = Math.max(2, Math.abs(p2.x - p1.x) * 0.5)
                                var ry = Math.max(2, Math.abs(p2.y - p1.y) * 0.5)
                                ctx.beginPath()
                                ctx.ellipse(cx - rx, cy - ry, rx * 2, ry * 2)
                                ctx.stroke()
                            } else if (rt === 4) {
                                // Rectangle
                                var rx0 = Math.min(p1.x, p2.x), ry0 = Math.min(p1.y, p2.y)
                                ctx.strokeRect(rx0, ry0, Math.abs(p2.x - p1.x), Math.abs(p2.y - p1.y))
                            } else if (rt === 5 && r.polyVertices) {
                                // Polygon
                                var toks = String(r.polyVertices).split(";")
                                ctx.beginPath()
                                var first = true
                                for (var vi = 0; vi < toks.length; vi++) {
                                    var xy = toks[vi].split(",")
                                    if (xy.length >= 2) {
                                        var vp = imgToScreen(parseFloat(xy[0]), parseFloat(xy[1]))
                                        if (first) { ctx.moveTo(vp.x, vp.y); first = false }
                                        else ctx.lineTo(vp.x, vp.y)
                                    }
                                }
                                ctx.closePath()
                                ctx.stroke()
                            }

                            // Label Pill
                            var minD = rLive ? rLive.minDisp : r.minDisp
                            var avgD = rLive ? rLive.avgDisp : r.avgDisp
                            var maxD = rLive ? rLive.maxDisp : r.maxDisp
                            var minXCoord = rLive ? rLive.minX : r.minX
                            var minYCoord = rLive ? rLive.minY : r.minY
                            var maxXCoord = rLive ? rLive.maxX : r.maxX
                            var maxYCoord = rLive ? rLive.maxY : r.maxY
                            var namePart = (r.hideName === 1) ? "" : (r.defineName || r.roiName)
                            var valParts = []
                            if (rt === 1) {
                                valParts.push(Number(maxD || 0).toFixed(1) + unitSym)
                            } else {
                                if (r.displayMax !== 0) valParts.push("Max:" + Number(maxD || 0).toFixed(1))
                                if (r.displayAvg !== 0) valParts.push("Avg:" + Number(avgD || 0).toFixed(1))
                                if (r.displayMin !== 0) valParts.push("Min:" + Number(minD || 0).toFixed(1))
                            }
                            var lbl = (namePart ? (namePart + " ") : "") + valParts.join(" ")
                            if (lbl.trim() !== "") {
                                var fsz = (typeof cameraBridge !== "undefined") ? cameraBridge.roiFontSize : 11
                                ctx.font = "bold " + fsz + "px 'Segoe UI'"
                                var lx = Math.min(p1.x, p2.x), ly = Math.min(p1.y, p2.y) - 6
                                if (ly < fsz + 4) ly = Math.max(p1.y, p2.y) + fsz + 4
                                var tw = ctx.measureText(lbl).width + 8
                                ctx.fillStyle = hasAlarm ? "rgba(185, 28, 28, 0.85)" : "rgba(10, 15, 29, 0.78)"
                                ctx.fillRect(lx - 2, ly - fsz, tw, fsz + 4)
                                ctx.fillStyle = lblCol
                                ctx.fillText(lbl, lx + 2, ly)
                            }

                            // ROI internal hot/cold crosses
                            if (rt !== 1 && r.displayHotCold !== 0 && root.draggingRoiId !== r.roiID) {
                                var rhp = imgToScreen(maxXCoord !== undefined ? maxXCoord : r.startX, maxYCoord !== undefined ? maxYCoord : r.startY)
                                ctx.fillStyle = "#EF4444"
                                ctx.fillRect(rhp.x - 2, rhp.y - 2, 4, 4)
                                var rcp = imgToScreen(minXCoord !== undefined ? minXCoord : r.startX, minYCoord !== undefined ? minYCoord : r.startY)
                                ctx.fillStyle = "#00E5FF"
                                ctx.fillRect(rcp.x - 2, rcp.y - 2, 4, 4)
                            }

                            // Selection Handles Highlight
                            if (isSelRoi) {
                                var hPts = []
                                if (rt === 1) {
                                    hPts.push(p1)
                                } else if (rt === 2) {
                                    hPts.push(p1); hPts.push(p2)
                                } else if (rt === 3 || rt === 4) {
                                    var hx0 = Math.min(p1.x, p2.x), hx1 = Math.max(p1.x, p2.x)
                                    var hy0 = Math.min(p1.y, p2.y), hy1 = Math.max(p1.y, p2.y)
                                    hPts.push({x: hx0, y: hy0}, {x: hx1, y: hy0}, {x: hx1, y: hy1}, {x: hx0, y: hy1})
                                } else if (rt === 5 && r.polyVertices) {
                                    var ptoks = String(r.polyVertices).split(";")
                                    for (var hi = 0; hi < ptoks.length; hi++) {
                                        var hxy = ptoks[hi].split(",")
                                        if (hxy.length >= 2) hPts.push(imgToScreen(parseFloat(hxy[0]), parseFloat(hxy[1])))
                                    }
                                }
                                for (var hj = 0; hj < hPts.length; hj++) {
                                    ctx.fillStyle = "#00E5FF"
                                    ctx.strokeStyle = "#FFFFFF"
                                    ctx.lineWidth = 1.5
                                    ctx.fillRect(hPts[hj].x - 4, hPts[hj].y - 4, 8, 8)
                                    ctx.strokeRect(hPts[hj].x - 4, hPts[hj].y - 4, 8, 8)
                                }
                            }
                        }

                        // 3. In-Progress Drawing Preview
                        var tool = (typeof cameraBridge !== "undefined") ? cameraBridge.activeTool : "cursor"
                        if (root.isDrawing) {
                            ctx.strokeStyle = "#00E5FF"
                            ctx.lineWidth = 2
                            ctx.setLineDash([5, 3])
                            if (tool === "line") {
                                ctx.beginPath(); ctx.moveTo(root.drawStartX, root.drawStartY); ctx.lineTo(root.drawCurX, root.drawCurY); ctx.stroke()
                            } else if (tool === "rect") {
                                ctx.strokeRect(Math.min(root.drawStartX, root.drawCurX), Math.min(root.drawStartY, root.drawCurY),
                                               Math.abs(root.drawCurX - root.drawStartX), Math.abs(root.drawCurY - root.drawStartY))
                            } else if (tool === "ellipse") {
                                var ecx = (root.drawStartX + root.drawCurX) * 0.5, ecy = (root.drawStartY + root.drawCurY) * 0.5
                                var erx = Math.abs(root.drawCurX - root.drawStartX) * 0.5, ery = Math.abs(root.drawCurY - root.drawStartY) * 0.5
                                ctx.beginPath(); ctx.ellipse(ecx - erx, ecy - ery, erx * 2, ery * 2); ctx.stroke()
                            }
                            ctx.setLineDash([])
                        }
                        if (tool === "polygon" && root.polyVerts.length > 0) {
                            ctx.strokeStyle = "#00E5FF"
                            ctx.lineWidth = 2
                            ctx.beginPath()
                            for (var pi = 0; pi < root.polyVerts.length; pi++) {
                                var sp = imgToScreen(root.polyVerts[pi].x, root.polyVerts[pi].y)
                                if (pi === 0) ctx.moveTo(sp.x, sp.y)
                                else ctx.lineTo(sp.x, sp.y)
                            }
                            if (root.hoverScreenX >= 0) ctx.lineTo(root.hoverScreenX, root.hoverScreenY)
                            ctx.stroke()
                        }
                    }
                }

                // Mouse Interaction Handler
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                    cursorShape: root.isPanning
                                 ? Qt.ClosedHandCursor
                                 : (root.draggingRoiId > 0
                                    ? Qt.SizeAllCursor
                                    : ((typeof cameraBridge !== "undefined" && cameraBridge.activeTool !== "cursor")
                                       ? (cameraBridge.activeTool === "drag" ? Qt.OpenHandCursor : Qt.CrossCursor)
                                       : (root.hoveredRoiId > 0 ? Qt.PointingHandCursor : Qt.ArrowCursor)))

                    onPositionChanged: function(mouse) {
                        root.hoverScreenX = mouse.x
                        root.hoverScreenY = mouse.y
                        if (root.isPanning) {
                            videoSurface.panBy(mouse.x - root.panLastX, mouse.y - root.panLastY)
                            root.panLastX = mouse.x
                            root.panLastY = mouse.y
                            roiCanvas.requestPaint()
                            return
                        }
                        var pt = screenToImg(mouse.x, mouse.y)
                        if (typeof cameraBridge !== "undefined") {
                            root.instantHoverText = cameraBridge.queryHoverTemp(camId, pt.x, pt.y)
                        }
                        if (root.isDrawing) {
                            root.drawCurX = mouse.x
                            root.drawCurY = mouse.y
                            roiCanvas.requestPaint()
                        } else if (root.draggingRoiId > 0) {
                            var dx = pt.x - root.dragLastImgX
                            var dy = pt.y - root.dragLastImgY
                            if (dx !== 0 || dy !== 0) {
                                root.dragLastImgX = pt.x
                                root.dragLastImgY = pt.y
                                for (var i = 0; i < camRois.length; i++) {
                                    if (camRois[i].roiID === root.draggingRoiId) {
                                        var r = camRois[i]
                                        var maxW = (camInfo.width || 640) - 1
                                        var maxH = (camInfo.height || 480) - 1
                                        var minX = Math.min(r.startX, r.endX), maxX = Math.max(r.startX, r.endX)
                                        var minY = Math.min(r.startY, r.endY), maxY = Math.max(r.startY, r.endY)
                                        var cdx = dx < 0 ? Math.max(dx, -minX) : Math.min(dx, maxW - maxX)
                                        var cdy = dy < 0 ? Math.max(dy, -minY) : Math.min(dy, maxH - maxY)
                                        r.startX = Math.max(0, Math.min(maxW, r.startX + cdx))
                                        r.startY = Math.max(0, Math.min(maxH, r.startY + cdy))
                                        r.endX = Math.max(0, Math.min(maxW, r.endX + cdx))
                                        r.endY = Math.max(0, Math.min(maxH, r.endY + cdy))
                                        if (r.roiType === 5 && r.polyVertices) {
                                            var toks = String(r.polyVertices).split(";")
                                            var nverts = []
                                            for (var k = 0; k < toks.length; k++) {
                                                var p = toks[k].split(",")
                                                if (p.length >= 2) {
                                                    var nx = Math.max(0, Math.min(maxW, parseInt(p[0]) + cdx))
                                                    var ny = Math.max(0, Math.min(maxH, parseInt(p[1]) + cdy))
                                                    nverts.push(nx + "," + ny)
                                                }
                                            }
                                            r.polyVertices = nverts.join(";")
                                        }
                                        roiCanvas.requestPaint()
                                        break
                                    }
                                }
                            }
                        } else if (typeof cameraBridge !== "undefined" && cameraBridge.activeTool === "polygon" && root.polyVerts.length > 0) {
                            roiCanvas.requestPaint()
                        } else if (typeof cameraBridge !== "undefined" && (cameraBridge.activeTool === "cursor" || cameraBridge.activeTool === "drag")) {
                            var hRoi = hitTestRoi(pt.x, pt.y)
                            root.hoveredRoiId = hRoi ? hRoi.roiID : -1
                        } else {
                            root.hoveredRoiId = -1
                        }
                    }

                    onExited: {
                        root.hoverScreenX = -1
                        root.hoverScreenY = -1
                        root.instantHoverText = ""
                        root.hoveredRoiId = -1
                    }

                    onPressed: function(mouse) {
                        if (typeof cameraBridge === "undefined") return
                        cameraBridge.setActiveCamId(camId)

                        if (mouse.button === Qt.MiddleButton || (mouse.button === Qt.LeftButton && (mouse.modifiers & Qt.ShiftModifier))) {
                            root.isPanning = true
                            root.panLastX = mouse.x
                            root.panLastY = mouse.y
                            return
                        }

                        var pt = screenToImg(mouse.x, mouse.y)
                        var tool = cameraBridge.activeTool

                        if (mouse.button === Qt.RightButton) {
                            if (tool === "polygon" && root.polyVerts.length >= 3) {
                                finishPolygon()
                                return
                            }
                            var hit = hitTestRoi(pt.x, pt.y)
                            root.contextRoiId = hit ? hit.roiID : -1
                            if (hit) cameraBridge.selectRoi(hit.roiID)
                            streamContextMenu.popup()
                            return
                        }

                        if (tool === "point") {
                            cameraBridge.createRoi(camId, 1, pt.x, pt.y, pt.x, pt.y, "")
                        } else if (tool === "line" || tool === "ellipse" || tool === "rect") {
                            root.isDrawing = true
                            root.drawStartX = mouse.x
                            root.drawStartY = mouse.y
                            root.drawCurX = mouse.x
                            root.drawCurY = mouse.y
                        } else if (tool === "polygon") {
                            var arr = root.polyVerts.slice()
                            arr.push(pt)
                            root.polyVerts = arr
                            roiCanvas.requestPaint()
                        } else if (tool === "drag" || tool === "cursor") {
                            var hitR = hitTestRoi(pt.x, pt.y)
                            if (hitR) {
                                cameraBridge.selectRoi(hitR.roiID)
                                root.draggingRoiId = hitR.roiID
                                root.dragLastImgX = pt.x
                                root.dragLastImgY = pt.y
                            } else {
                                cameraBridge.selectRoi(-1)
                            }
                            roiCanvas.requestPaint()
                        }
                    }

                    onDoubleClicked: function(mouse) {
                        if (typeof cameraBridge === "undefined") return
                        if (cameraBridge.activeTool === "polygon" && root.polyVerts.length >= 3) {
                            finishPolygon()
                            return
                        }
                        var pt = screenToImg(mouse.x, mouse.y)
                        var hitR = hitTestRoi(pt.x, pt.y)
                        if (hitR) {
                            cameraBridge.selectRoi(hitR.roiID)
                            root.openRoiSettings(hitR.roiID)
                        }
                    }

                    onReleased: function(mouse) {
                        if (root.isPanning) {
                            root.isPanning = false
                            return
                        }
                        if (typeof cameraBridge === "undefined") return
                        var tool = cameraBridge.activeTool
                        if (root.isDrawing) {
                            root.isDrawing = false
                            var p1 = screenToImg(root.drawStartX, root.drawStartY)
                            var p2 = screenToImg(mouse.x, mouse.y)
                            if (Math.abs(p2.x - p1.x) >= 3 || Math.abs(p2.y - p1.y) >= 3) {
                                var rtype = tool === "line" ? 2 : (tool === "ellipse" ? 3 : 4)
                                cameraBridge.createRoi(camId, rtype, p1.x, p1.y, p2.x, p2.y, "")
                            }
                            roiCanvas.requestPaint()
                        }
                        if (root.draggingRoiId > 0) {
                            for (var i = 0; i < camRois.length; i++) {
                                if (camRois[i].roiID === root.draggingRoiId) {
                                    var r = camRois[i]
                                    cameraBridge.moveRoi(r.roiID, r.startX, r.startY, r.endX, r.endY, r.polyVertices || "")
                                    break
                                }
                            }
                            root.draggingRoiId = -1
                        }
                    }

                    onWheel: function(wheel) {
                        if (typeof cameraBridge !== "undefined") {
                            var cur = camInfo.zoom || 1.0
                            var nxt = cur + (wheel.angleDelta.y > 0 ? 0.25 : -0.25)
                            cameraBridge.setZoom(camId, nxt)
                        }
                    }
                }

                function finishPolygon() {
                    if (root.polyVerts.length < 3 || typeof cameraBridge === "undefined") return
                    var strs = []
                    var sx = root.polyVerts[0].x, sy = root.polyVerts[0].y
                    var ex = sx, ey = sy
                    for (var i = 0; i < root.polyVerts.length; i++) {
                        strs.push(root.polyVerts[i].x + "," + root.polyVerts[i].y)
                        sx = Math.min(sx, root.polyVerts[i].x); sy = Math.min(sy, root.polyVerts[i].y)
                        ex = Math.max(ex, root.polyVerts[i].x); ey = Math.max(ey, root.polyVerts[i].y)
                    }
                    cameraBridge.createRoi(camId, 5, sx, sy, ex, ey, strs.join(";"))
                    root.polyVerts = []
                    roiCanvas.requestPaint()
                }

                // Hover Temperature Badge
                Rectangle {
                    visible: root.hoverScreenX >= 0 && root.instantHoverText !== ""
                    x: Math.min(parent.width - width - 8, Math.max(8, root.hoverScreenX + 14))
                    y: Math.max(8, root.hoverScreenY - 28)
                    height: 24
                    implicitWidth: hoverLbl.implicitWidth + 14
                    radius: 4
                    color: "#D90A0F1D"
                    border.color: Theme.accentCyan
                    border.width: 1
                    Text {
                        id: hoverLbl
                        anchors.centerIn: parent
                        text: root.instantHoverText
                        color: "#FFFFFF"
                        font.pixelSize: 11
                        font.weight: Font.Bold
                        font.family: "Consolas"
                    }
                }

                // Context Menu (ROI + Camera Quick Actions)
                Menu {
                    id: streamContextMenu
                    MenuItem {
                        text: "ROI Settings..."
                        enabled: root.contextRoiId > 0
                        visible: root.contextRoiId > 0
                        height: visible ? implicitHeight : 0
                        onTriggered: root.openRoiSettings(root.contextRoiId)
                    }
                    MenuItem {
                        text: "Copy ROI (Ctrl+C)"
                        enabled: root.contextRoiId > 0
                        visible: root.contextRoiId > 0
                        height: visible ? implicitHeight : 0
                        onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.copyRoi(root.contextRoiId)
                    }
                    MenuItem {
                        text: "Duplicate ROI (Ctrl+D)"
                        enabled: root.contextRoiId > 0
                        visible: root.contextRoiId > 0
                        height: visible ? implicitHeight : 0
                        onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.duplicateRoi(root.contextRoiId)
                    }
                    MenuItem {
                        text: "Delete ROI (Del)"
                        enabled: root.contextRoiId > 0
                        visible: root.contextRoiId > 0
                        height: visible ? implicitHeight : 0
                        onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.deleteRoi(root.contextRoiId)
                    }
                    MenuItem {
                        text: "Paste ROI Here (Ctrl+V)"
                        enabled: typeof cameraBridge !== "undefined" && cameraBridge.hasClipboardRoi
                        visible: typeof cameraBridge !== "undefined" && cameraBridge.hasClipboardRoi
                        height: visible ? implicitHeight : 0
                        onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.pasteRoi(camId)
                    }
                    MenuItem {
                        text: "Clear All ROIs"
                        enabled: camRois.length > 0
                        visible: camRois.length > 0
                        height: visible ? implicitHeight : 0
                        onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.clearCameraRois(camId)
                    }
                    MenuSeparator { visible: root.contextRoiId > 0; height: visible ? implicitHeight : 0 }
                    MenuItem { text: "Trigger Shutter / NUC"; onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.triggerNuc(camId) }
                    MenuItem { text: "Capture Radiometric Snapshot"; onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.captureSnapshot(camId) }
                    MenuItem { text: camInfo.isRecording ? "Stop Video Recording" : "Start Video Recording"; onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.toggleRecording(camId) }
                    MenuItem { text: "Export Matrix CSV"; onTriggered: if (typeof cameraBridge !== "undefined") cameraBridge.exportSnapshotCsv(camId) }
                    MenuItem { text: "Camera Settings..."; onTriggered: root.openCameraSettings(camId) }
                }
            }

            // ================= RIGHT THERMAL SCALE BAR ================= //
            Rectangle {
                visible: camInfo.showThermalScale !== false
                Layout.fillHeight: true
                width: 68
                color: Theme.bgSidebar
                border.color: Theme.borderMuted
                border.width: 1

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 6
                    spacing: 4

                    // Auto / Manual Span Toggle Pill
                    Rectangle {
                        Layout.fillWidth: true
                        height: 20; radius: 4
                        color: camInfo.autoSpan ? (Theme.isDark ? "#062E20" : "#D1FAE5") : (Theme.isDark ? "#2E2413" : "#FEF3C7")
                        border.color: camInfo.autoSpan ? Theme.accentGreen : Theme.accentAmber
                        border.width: 1
                        Text {
                            anchors.centerIn: parent
                            text: camInfo.autoSpan ? "AUTO" : "MANUAL"
                            color: camInfo.autoSpan ? Theme.accentGreen : Theme.accentAmber
                            font.pixelSize: 9; font.weight: Font.Bold
                        }
                        MouseArea {
                            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setSpanSettings(camId, !camInfo.autoSpan, camInfo.spanMinDisp, camInfo.spanMaxDisp)
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: (liveStats.spanMax || "--") + (liveStats.unitSymbol || "")
                        color: Theme.accentRed
                        font.pixelSize: 10; font.weight: Font.Bold; font.family: "Consolas"
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        ThermalScaleBarItem {
                            id: scaleBarItem
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 22
                            Component.onCompleted: {
                                if (typeof cameraBridge !== "undefined") cameraBridge.registerScaleItem(root.camId, this)
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            onWheel: function(wheel) {
                                if (typeof cameraBridge !== "undefined") {
                                    cameraBridge.adjustSpanEdge(camId, wheel.angleDelta.y > 0 ? 5.0 : -5.0)
                                }
                            }
                            onDoubleClicked: {
                                if (typeof cameraBridge !== "undefined") {
                                    cameraBridge.setSpanSettings(camId, true, camInfo.spanMinDisp, camInfo.spanMaxDisp)
                                }
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: (liveStats.spanMin || "--") + (liveStats.unitSymbol || "")
                        color: Theme.accentCyan
                        font.pixelSize: 10; font.weight: Font.Bold; font.family: "Consolas"
                    }
                }
            }
        }

        // ================= BOTTOM CAMERA MINI-CONTROLS HUD ================= //
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            Layout.maximumHeight: 40
            color: Theme.bgHeader
            border.color: Theme.borderMuted
            border.width: 1

            Flickable {
                anchors.fill: parent
                clip: true
                contentWidth: Math.max(width, botHudRow.implicitWidth + 16)
                contentHeight: height
                flickableDirection: Flickable.HorizontalFlick
                boundsBehavior: Flickable.StopAtBounds

                RowLayout {
                    id: botHudRow
                    width: Math.max(parent.width, implicitWidth + 16)
                    height: parent.height
                    spacing: 6

                    Item { width: 2 }

                // Color Palette Selector
                StyledComboBox {
                    visible: camInfo.showColorPalette !== false
                    Layout.preferredWidth: 106
                    Layout.preferredHeight: 26
                    model: (typeof cameraBridge !== "undefined") ? cameraBridge.paletteOptions : []
                    textRole: "name"
                    valueRole: "id"
                    currentIndex: camInfo.paletteId !== undefined ? camInfo.paletteId : 0
                    onActivated: if (typeof cameraBridge !== "undefined") cameraBridge.setPalette(camId, currentIndex)
                }

                // Invert Palette
                ModernButton {
                    visible: camInfo.showInvertPalette !== false
                    text: "Inv"
                    active: Boolean(camInfo.invertPalette)
                    implicitWidth: 38; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleInvertPalette(camId)
                }

                // Temp Unit Selector (°C / °F / K)
                Row {
                    visible: camInfo.showTempUnit !== false
                    spacing: 2
                    Repeater {
                        model: [{ u: 1, lbl: "°C" }, { u: 0, lbl: "°F" }, { u: 2, lbl: "K" }]
                        delegate: Rectangle {
                            width: 26; height: 26; radius: 4
                            color: camInfo.tempUnit === modelData.u ? Theme.accentCyan : Theme.bgInput
                            border.color: Theme.borderInput; border.width: 1
                            Text {
                                anchors.centerIn: parent
                                text: modelData.lbl
                                color: camInfo.tempUnit === modelData.u ? "#060A14" : Theme.textSecondary
                                font.pixelSize: 10; font.weight: Font.Bold
                            }
                            MouseArea {
                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setTempUnit(camId, modelData.u)
                            }
                        }
                    }
                }

                Rectangle { width: 1; height: 20; color: Theme.borderMuted }

                // Mirror & Flip
                ModernButton {
                    visible: camInfo.showMirror !== false
                    text: "Mirror"
                    active: Boolean(camInfo.mirror)
                    implicitWidth: 54; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleMirror(camId)
                }
                ModernButton {
                    visible: camInfo.showFlip !== false
                    text: "Flip"
                    active: Boolean(camInfo.flip)
                    implicitWidth: 46; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleFlip(camId)
                }

                // Focus In / Out
                Row {
                    visible: camInfo.showOpticalFocus !== false
                    spacing: 2
                    ModernButton {
                        text: "F-"
                        implicitWidth: 34; implicitHeight: 26; fontSize: 10
                        onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.focusOut(camId)
                    }
                    ModernButton {
                        text: "F+"
                        implicitWidth: 34; implicitHeight: 26; fontSize: 10
                        onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.focusIn(camId)
                    }
                }

                // Digital Zoom +/- and Fit
                Row {
                    visible: camInfo.showDigitalZoom !== false || camInfo.showFitDisplay !== false
                    spacing: 2
                    ModernButton {
                        visible: camInfo.showDigitalZoom !== false
                        text: "-"
                        implicitWidth: 24; implicitHeight: 26; fontSize: 11
                        onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setZoom(camId, (camInfo.zoom || 1.0) - 0.25)
                    }
                    ModernButton {
                        visible: camInfo.showFitDisplay !== false
                        text: ((camInfo.zoom || 1.0).toFixed(1) + "x")
                        implicitWidth: 38; implicitHeight: 26; fontSize: 10
                        onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.fitToDisplay(camId)
                    }
                    ModernButton {
                        visible: camInfo.showDigitalZoom !== false
                        text: "+"
                        implicitWidth: 24; implicitHeight: 26; fontSize: 11
                        onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setZoom(camId, (camInfo.zoom || 1.0) + 0.25)
                    }
                }

                Rectangle { width: 1; height: 20; color: Theme.borderMuted }

                // Signal Processing Enhancements (CLAHE AGC, Sharpen, Denoise)
                ModernButton {
                    text: "AGC"
                    active: Boolean(camInfo.contrastBoost)
                    implicitWidth: 40; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setEnhancements(camId, !camInfo.contrastBoost, Boolean(camInfo.sharpenImage), Boolean(camInfo.denoiseImage))
                }
                ModernButton {
                    text: "Sharp"
                    active: Boolean(camInfo.sharpenImage)
                    implicitWidth: 46; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setEnhancements(camId, Boolean(camInfo.contrastBoost), !camInfo.sharpenImage, Boolean(camInfo.denoiseImage))
                }
                ModernButton {
                    text: "Denoise"
                    active: Boolean(camInfo.denoiseImage)
                    implicitWidth: 54; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setEnhancements(camId, Boolean(camInfo.contrastBoost), Boolean(camInfo.sharpenImage), !camInfo.denoiseImage)
                }

                Item { Layout.fillWidth: true }

                // Shutter / NUC
                ModernButton {
                    text: "NUC"
                    implicitWidth: 46; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.triggerNuc(camId)
                }

                // Snapshot
                ModernButton {
                    text: "Snap"
                    iconName: "photo_camera"
                    implicitWidth: 68; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.captureSnapshot(camId)
                }

                // Record with elapsed timer
                ModernButton {
                    text: camInfo.isRecording ? ("REC " + (liveStats.recDuration || "00:00")) : "Rec"
                    iconName: "fiber_manual_record"
                    danger: Boolean(camInfo.isRecording)
                    implicitWidth: camInfo.isRecording ? 88 : 64; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleRecording(camId)
                }

                // CSV
                ModernButton {
                    text: camInfo.isCsvExporting ? "CSV●" : "CSV"
                    active: Boolean(camInfo.isCsvExporting)
                    implicitWidth: 48; implicitHeight: 26; fontSize: 10
                    onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleCsvExport(camId)
                }

                Item { width: 2 }
                }
            }
        }
    }
}
