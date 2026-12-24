#!/bin/sh
# Fake `pw-metadata` for the settings page tests (IT-305); never talks to PipeWire.
# $FAKE_PW_STATE holds "true", "false" or "unknown" and a delay in seconds. The state is
# read first ($FAKE_PW_STATE.read says so) and answered after the delay, like a slow server.
[ "$*" = "-n route-settings" ] || exit 64 # read-only: a write must never pass
read -r mute delay <"$FAKE_PW_STATE" || exit 1
[ "${delay:-0}" = 0 ] || { : >"$FAKE_PW_STATE.read"; sleep "$delay"; }
echo 'Found "route-settings" metadata 41'
[ "$mute" = unknown ] || printf "update: id:0 key:'%s' value:'%s' type:'%s'\n" \
    "restore.stream.Output/Audio.media.role:Notification" \
    "{ \"mute\": $mute, \"volumes\": [ 1.000000, 1.000000 ], \"channels\": [ \"FL\", \"FR\" ] }" "Spa:String:JSON"
