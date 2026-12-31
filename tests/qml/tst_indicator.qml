import QtQuick
import QtTest

// The changed dot of the real CompactIndicator.qml (IndicatorHost.qml); skipped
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

    // The badge takes the dot's corner and gives it back: the dot moves, and keeps its size.
    function test_dot_keeps_its_size_when_the_badge_comes_and_goes() {
        const dot = findChild(host.indicator, "dot");
        host.indicator.counts = { needs_me: 0, anyChanged: 1, waiting: 1 };
        const size = dot.width, right = dot.parent.width - size;
        verify(dot.visible && size > 0 && size < 12);
        compare(dot.x, right);
        for (let i = 0; i < 2; ++i) {
            host.indicator.counts = { needs_me: 2, anyChanged: 1, waiting: 1 };
            compare([dot.x, dot.width, dot.height], [0, size, size]);
            host.indicator.counts = { needs_me: 0, anyChanged: 1, waiting: 1 };
            compare([dot.x, dot.width, dot.height], [right, size, size]);
        }
    }
}
