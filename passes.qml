/*
 * Passes — Wallet passes (.pkpass) from ~/Passes on the round screen.
 *
 * Three pages side by side: the list of passes that are not expired nor
 * voided, one pass's details, its barcode. Tap a pass to open it; on the
 * details, tap or swipe left for the code; on the code, tap or swipe right to
 * go back; swipe right on the details for the list.
 *
 * QML cannot unzip a .pkpass nor encode a barcode: pkpass_index.py does it on
 * the watch (run by pkpass-index.path when ~/Passes changes) and writes
 * ~/.cache/pkpass/index.qml, which this app loads and reloads when it changes.
 * Expiry is checked here, every minute, so a pass leaves the list at its
 * expiry without a new index.
 */
import QtQuick
import QtCore
import Qt.labs.folderlistmodel

Window {
    id: win
    visible: true
    visibility: Window.FullScreen
    title: "Passes"
    width: 390
    height: 390
    color: "black"

    readonly property string home: StandardPaths.writableLocation(StandardPaths.HomeLocation).toString()
    readonly property string cacheDir: home + "/.cache/pkpass"
    readonly property real box: Math.floor(Math.min(width, height) / Math.SQRT2)

    property int page: 0          // 0 list, 1 details, 2 code
    property int current: -1      // index in `shown`
    property var all: []
    property var shown: []
    property double now: Date.now() / 1000
    property var stamp: null
    property int generation: 0
    readonly property var pass: current >= 0 && current < shown.length ? shown[current] : null

    function refresh() {
        var keepId = pass ? pass.id : ""
        var list = []
        for (var i = 0; i < all.length; i++) {
            var p = all[i]
            if (!p.voided && (p.expires === null || p.expires > now)) list.push(p)
        }
        shown = list
        current = -1
        for (var j = 0; j < list.length; j++) if (list[j].id === keepId) current = j
        if (current < 0 && page > 0) page = 0
    }

    function open(i) { current = i; page = 1 }

    function when(t) {
        if (t === null || t === undefined) return ""
        var d = new Date(t * 1000)
        return Qt.formatDateTime(d, "d MMM hh:mm")
    }

    function joined(fields, key) {
        var out = []
        for (var i = 0; i < (fields || []).length; i++) out.push(fields[i][key])
        return out.join(key === "value" ? "  →  " : "  ·  ")
    }

    // The index: a QtObject written by pkpass_index.py, reloaded when its mtime changes.
    Loader {
        id: indexLoader
        source: win.cacheDir + "/index.qml?g=" + win.generation
        onLoaded: { win.all = item.passes; win.refresh() }
        onStatusChanged: if (status === Loader.Error) { win.all = []; win.refresh() }
    }
    FolderListModel {
        id: indexDir
        folder: win.cacheDir
        nameFilters: ["index.qml"]
        showDirs: false
    }
    Timer {
        interval: 2000; running: true; repeat: true; triggeredOnStart: true
        onTriggered: {
            var m = indexDir.count > 0 ? String(indexDir.get(0, "fileModified")) : ""
            if (m !== win.stamp) { win.stamp = m; win.generation++ }
        }
    }
    Timer {
        interval: 60000; running: true; repeat: true
        onTriggered: { win.now = Date.now() / 1000; win.refresh() }
    }

    property var blanking: null
    function optional(src) {
        try { return Qt.createQmlObject(src, win, "passes-optional") }
        catch (e) { console.log("PASSES optional service missing:", e.message || e); return null }
    }
    Component.onCompleted: {
        blanking = optional('import Nemo.KeepAlive; DisplayBlanking { }')
        keys.forceActiveFocus()
    }
    onPageChanged: if (blanking) blanking.preventBlanking = (page === 2)

    Item {
        id: keys
        focus: true
        Keys.onPressed: (event) => {
            if (event.key === Qt.Key_Back || event.key === Qt.Key_Escape) {
                if (win.page > 0) { win.page--; event.accepted = true }
            }
        }
    }

    Row {
        id: pages
        x: -win.page * win.width
        Behavior on x { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        // --- page 0: the list ---------------------------------------------------
        Item {
            width: win.width; height: win.height

            ListView {
                id: list
                anchors.fill: parent
                spacing: 10
                clip: true
                model: win.shown.length
                header: Item { height: 70; width: 1 }
                footer: Item { height: 70; width: 1 }
                delegate: Item {
                  readonly property var p: win.shown[index]
                  width: list.width; height: 112
                  Rectangle {
                    width: 300; height: 112
                    anchors.horizontalCenter: parent.horizontalCenter
                    radius: 18
                    color: p.bg
                    Column {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 2
                        Text {
                            width: parent.width; elide: Text.ElideRight
                            color: p.labelColor; font.pixelSize: 17
                            text: p.title
                        }
                        Text {
                            width: parent.width; elide: Text.ElideRight
                            color: p.fg; font.pixelSize: 32; font.bold: true
                            text: win.joined(p.primary, "value") || p.description
                        }
                        Text {
                            width: parent.width; elide: Text.ElideRight
                            color: p.fg; font.pixelSize: 17
                            text: win.when(p.relevant) || (p.header.length ? p.header[0].value : "")
                        }
                    }
                    MouseArea { anchors.fill: parent; onClicked: win.open(index) }
                  }
                }
            }
            Text {
                anchors.centerIn: parent
                visible: win.shown.length === 0
                width: win.box
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                color: "#cccccc"
                font.pixelSize: 22
                text: "No valid pass.\nPut .pkpass files in\n~/Passes"
            }
        }

        // --- page 1: details -------------------------------------------------------
        Rectangle {
            width: win.width; height: win.height
            color: win.pass ? win.pass.bg : "black"

            Flickable {
                id: details
                anchors.fill: parent
                contentWidth: width
                contentHeight: col.height + 140
                flickableDirection: Flickable.VerticalFlick
                clip: true

                MouseArea {
                    width: details.width
                    height: Math.max(details.height, details.contentHeight)
                    property real x0: 0
                    onPressed: (m) => { x0 = m.x }
                    onReleased: (m) => {
                        var dx = m.x - x0
                        if (dx > 60) win.page = 0
                        else if (dx < -60 || Math.abs(dx) < 15) win.page = 2
                    }
                }

                Column {
                    id: col
                    y: 60
                    width: 290
                    x: (details.width - width) / 2
                    spacing: 8

                    Image {
                        anchors.horizontalCenter: parent.horizontalCenter
                        source: win.pass && win.pass.logo ? win.pass.logo : ""
                        visible: source != ""
                        height: 40
                        fillMode: Image.PreserveAspectFit
                    }
                    Text {
                        width: parent.width; horizontalAlignment: Text.AlignHCenter
                        color: win.pass ? win.pass.labelColor : "white"; font.pixelSize: 18
                        text: win.pass ? win.joined(win.pass.header, "label") + "  " + win.joined(win.pass.header, "value") : ""
                    }
                    Text {
                        width: parent.width; horizontalAlignment: Text.AlignHCenter
                        color: win.pass ? win.pass.fg : "white"; font.pixelSize: 44; font.bold: true
                        text: win.pass ? win.joined(win.pass.primary, "value") : ""
                    }
                    Text {
                        width: parent.width; horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        color: win.pass ? win.pass.labelColor : "white"; font.pixelSize: 15
                        text: win.pass ? win.joined(win.pass.primary, "label") : ""
                    }
                    Grid {
                        columns: 2
                        columnSpacing: 10
                        rowSpacing: 6
                        width: parent.width
                        Repeater {
                            model: win.pass ? win.pass.secondary.concat(win.pass.auxiliary) : []
                            Column {
                                width: (col.width - 10) / 2
                                Text {
                                    width: parent.width; elide: Text.ElideRight
                                    color: win.pass.labelColor; font.pixelSize: 14
                                    text: modelData.label
                                }
                                Text {
                                    width: parent.width; wrapMode: Text.Wrap
                                    color: win.pass.fg; font.pixelSize: 21; font.bold: true
                                    text: modelData.value
                                }
                            }
                        }
                    }
                    Rectangle { width: parent.width; height: 1; color: win.pass ? win.pass.labelColor : "gray"; opacity: 0.5 }
                    Repeater {
                        model: win.pass ? win.pass.back : []
                        Column {
                            width: col.width
                            visible: modelData.value !== ""
                            Text {
                                width: parent.width; wrapMode: Text.WordWrap
                                color: win.pass.labelColor; font.pixelSize: 14
                                text: modelData.label
                            }
                            Text {
                                width: parent.width; wrapMode: Text.WordWrap
                                color: win.pass.fg; font.pixelSize: 17
                                text: modelData.value
                            }
                        }
                    }
                }
            }
        }

        // --- page 2: the code ------------------------------------------------------
        Rectangle {
            width: win.width; height: win.height
            color: "white"

            Image {
                id: code
                anchors.centerIn: parent
                source: win.pass && win.pass.barcode ? win.pass.barcode.png : ""
                smooth: false
                mipmap: false
                readonly property real n: Math.max(implicitWidth, implicitHeight)
                readonly property real k: n > 0 ? Math.max(1, Math.floor(win.box / n)) : 1
                width: implicitWidth * k
                height: implicitHeight * k
            }
            Text {
                anchors.centerIn: parent
                visible: code.source == ""
                width: win.box
                wrapMode: Text.WrapAnywhere
                horizontalAlignment: Text.AlignHCenter
                color: "black"
                font.pixelSize: 18
                text: !win.pass || !win.pass.barcode ? "No barcode"
                    : win.pass.barcode.format + " not supported\n" + (win.pass.barcode.message || "")
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 26
                color: "#444444"
                font.pixelSize: 16
                text: win.pass && win.pass.barcode ? win.pass.barcode.altText : ""
            }
            MouseArea {
                anchors.fill: parent
                property real x0: 0
                onPressed: (m) => { x0 = m.x }
                onReleased: (m) => { if (m.x - x0 > 60 || Math.abs(m.x - x0) < 15) win.page = 1 }
            }
        }
    }
}
