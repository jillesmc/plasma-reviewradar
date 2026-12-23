import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

// Minimal General page (the full page with API hints and fast-check status is S7).
// Every `cfg_<name>` alias maps to <entry name="<name>"> in contents/config/main.xml.
// The `cfg_<name>Default` properties are filled in by Plasma; declaring them keeps the log clean.
KCM.SimpleKCM {
    property alias cfg_ghHost: hostField.text
    property string cfg_ghHostDefault
    property alias cfg_notificationsInterval: fastSpin.value
    property int cfg_notificationsIntervalDefault
    property alias cfg_fullInterval: fullSpin.value
    property int cfg_fullIntervalDefault

    Kirigami.FormLayout {
        QQC2.TextField {
            id: hostField
            Kirigami.FormData.label: i18n("GitHub host:")
            placeholderText: "github.com"
        }

        QQC2.SpinBox {
            id: fastSpin
            Kirigami.FormData.label: i18n("Fast check every:")
            from: 60
            to: 600
            stepSize: 30
            textFromValue: (value, locale) => i18np("%1 second", "%1 seconds", value)
            valueFromText: (text, locale) => parseInt(text)
        }

        QQC2.SpinBox {
            id: fullSpin
            Kirigami.FormData.label: i18n("Full refresh every:")
            from: 120
            to: 3600
            stepSize: 60
            textFromValue: (value, locale) => i18np("%1 second", "%1 seconds", value)
            valueFromText: (text, locale) => parseInt(text)
        }
    }
}
