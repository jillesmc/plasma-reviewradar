import QtQuick
import org.kde.plasma.components as PlasmaComponents3

// Loads only where Plasma components are installed (not in the CI `test` job,
// which has bare Qt Quick); tst_menus.qml skips when it does not.
Item {}
