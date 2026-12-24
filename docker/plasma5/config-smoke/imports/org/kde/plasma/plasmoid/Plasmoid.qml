pragma Singleton
import QtQuick 2.15

// Test stub (config-smoke.sh only, never shipped): the real Plasmoid attached
// object exists only inside a Plasma shell. Config pages read
// Plasmoid.configuration and Plasmoid.id; the test fills configuration with
// the main.xml defaults.
QtObject {
    property var configuration: ({})
    property int id: 1
    property string title: "Review Radar"
}
