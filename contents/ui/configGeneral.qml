import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

// Every `cfg_<name>` alias maps to <entry name="<name>"> in contents/config/main.xml.
// The `cfg_<name>Default` properties are filled in by Plasma; declaring them keeps the log clean.
KCM.SimpleKCM {
    property alias cfg_interval: intervalSpin.value
    property int cfg_intervalDefault
    property alias cfg_showText: showTextCheck.checked
    property bool cfg_showTextDefault

    Kirigami.FormLayout {
        QQC2.SpinBox {
            id: intervalSpin
            Kirigami.FormData.label: i18n("Refresh every:")
            from: 1
            to: 3600
            textFromValue: (value, locale) => i18np("%1 second", "%1 seconds", value)
            valueFromText: (text, locale) => parseInt(text)
        }

        QQC2.CheckBox {
            id: showTextCheck
            Kirigami.FormData.label: i18n("Panel:")
            text: i18n("Show value next to the icon")
        }
    }
}
