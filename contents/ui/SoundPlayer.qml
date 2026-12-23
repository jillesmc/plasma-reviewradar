import QtQuick
import org.kde.plasma.plasma5support as P5Support

import "command.js" as Command

// Plays the one sound of a poll with canberra-gtk-play (ADR-004), detached
// through the executable engine: `-i <theme event>` or `-f <file>` from the
// class's sound*Source key, falling back to the class default. The backend
// already resolved priority, disabled classes and DND (events.sound).
Item {
    id: player

    // Plasmoid.configuration (sound*Source keys).
    property var configuration: null

    function play(cls) {
        const key = Command.SOUND_SOURCE_KEYS[cls];
        if (!key)
            return;
        runner.connectSource(Command.soundCommand(configuration ? configuration[key] : "", cls));
    }

    P5Support.DataSource {
        id: runner
        engine: "executable"
        connectedSources: []
        onNewData: sourceName => disconnectSource(sourceName) // one-shot; the player runs detached
    }
}
