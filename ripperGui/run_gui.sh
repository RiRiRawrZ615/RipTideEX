#!/bin/sh
# run_gui.sh - launch the ripper GUI on the correct display server.
# Detects Wayland (preferred on KDE Plasma Wayland) vs X11/XWayland and
# sets the env a non-session shell needs to reach the user's session.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
UID_N=$(id -u)
RDIR="/run/user/$UID_N"

if [ -z "${XDG_RUNTIME_DIR:-}" ] && [ -d "$RDIR" ]; then
    export XDG_RUNTIME_DIR="$RDIR"
fi
if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] && [ -S "$RDIR/bus" ]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=$RDIR/bus"
fi

# Wayland: look for the session socket if WAYLAND_DISPLAY is not already set
if [ -z "${WAYLAND_DISPLAY:-}" ]; then
    for w in "$RDIR"/wayland-*; do
        [ -S "$w" ] && export WAYLAND_DISPLAY=$(basename "$w") && break
    done
fi

if [ -n "${WAYLAND_DISPLAY:-}" ] && [ -S "$RDIR/$WAYLAND_DISPLAY" ]; then
    export QT_QPA_PLATFORM=wayland
    echo "run_gui: launching on Wayland ($WAYLAND_DISPLAY) as Qt platform 'wayland'"
elif [ -z "${DISPLAY:-}" ] && [ -e /tmp/.X11-unix/X0 ]; then
    export DISPLAY=:0
    export XAUTHORITY="${XAUTHORITY:-$HOME/.Xauthority}"
    export QT_QPA_PLATFORM=xcb
    echo "run_gui: no usable Wayland socket; launching on X11/XWayland (:0)"
fi

exec python3 "$HERE/ripper_gui.py"
