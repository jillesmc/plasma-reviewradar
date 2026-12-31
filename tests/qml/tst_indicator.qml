import QtQuick
import QtTest

// The changed dot and the count of the real CompactIndicator.qml (IndicatorHost.qml); skipped
// where Plasma components are missing.
TestCase {
    name: "Indicator"

    property var host: null

    function init() {
        if (Qt.createComponent("PlasmaProbe.qml").status !== Component.Ready)
            skip("org.kde.plasma.components is not installed");
        const component = Qt.createComponent("IndicatorHost.qml");
        verify(component.status === Component.Ready, component.errorString());
        host = component.createObject(null);
        verify(host);
    }

    function cleanup() {
        if (host)
            host.destroy();
        tryVerify(() => host === null); // see tst_fullview.qml
    }

    // The dot stays in its corner, round, while the count comes and goes.
    function test_dot_keeps_its_place_and_size() {
        const dot = findChild(host.indicator, "dot"), badge = findChild(host.indicator, "badge");
        for (const needsMe of [0, 2, 0, 12, 0]) {
            host.indicator.counts = { needs_me: needsMe, anyChanged: 1, waiting: 1 };
            compare(dot.visible, true);
            compare([dot.x, dot.y, dot.width, dot.height], [18, 0, 6, 6]);
            compare(badge.visible, needsMe > 0);
            verify(!badge.visible || dot.y + dot.height <= badge.y);
        }
    }

    // Big digits, whole inside the badge. Up to 99 it leaves the drawing's left side free.
    function test_count_is_large_and_fits_data() {
        return [
            { tag: "3", needsMe: 3, text: "3", smallest: 12, widest: 13 },
            { tag: "12", needsMe: 12, text: "12", smallest: 10, widest: 18 },
            { tag: "99+", needsMe: 120, text: "99+", smallest: 8, widest: 24 }
        ];
    }

    function test_count_is_large_and_fits(data) {
        host.indicator.counts = { needs_me: data.needsMe, anyChanged: 0, waiting: 0 };
        const badge = findChild(host.indicator, "badge"), count = findChild(host.indicator, "count");
        compare(count.text, data.text);
        verify(count.font.pixelSize >= data.smallest, count.font.pixelSize); // smaller in a wide font
        verify(badge.width <= data.widest, badge.width);
        verify(count.implicitWidth <= badge.width, count.implicitWidth);
        compare([badge.x + badge.width, badge.y + badge.height], [24, 24]);
    }
}
