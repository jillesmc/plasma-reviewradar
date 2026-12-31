import QtQuick
import QtQuick.Window

import "../../contents/ui" as UI

// Window with the real panel icon, as wide as in a small panel.
// tools/plasma5.py rewrite-tests points the import at build/plasma5.
Window {
    id: host
    width: 100
    height: 100
    visible: true

    // KLocalizedContext stand-ins: the icon calls i18n*() unqualified.
    function i18n(text) { return text; }

    property alias indicator: indicator

    UI.CompactIndicator {
        id: indicator
        width: 24
        height: 24
        loaded: true
        hasData: true
    }
}
