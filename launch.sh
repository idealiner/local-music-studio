#!/bin/sh
set -eu
APP=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -x "$APP/runtime/tools/bwrap" ]; then
 export LD_LIBRARY_PATH="$APP/runtime/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
 BWRAP="$APP/runtime/tools/bwrap"
 if [ -x /usr/bin/bwrap ]; then BWRAP=/usr/bin/bwrap; fi
 umask 077
 mkdir -p "$APP/data/jobs" "$APP/state/cache"
 chmod 700 "$APP/data" "$APP/state"
 if "$BWRAP" --unshare-net --die-with-parent --bind / / --dev /dev --proc /proc \
  --tmpfs /opt --ro-bind "$APP/runtime" /opt/local-music-studio-runtime \
  --setenv LD_LIBRARY_PATH /opt/local-music-studio-runtime/lib \
  --setenv QT_QPA_PLATFORM xcb --setenv XDG_CACHE_HOME "$APP/state/cache" \
  --setenv HF_HUB_OFFLINE 1 --setenv TRANSFORMERS_OFFLINE 1 --setenv HF_HUB_DISABLE_TELEMETRY 1 \
  "$APP/runtime/env/bin/python" "$APP/bundle_bootstrap.py" "$@" >> "$APP/state/launch.log" 2>&1; then
  exit 0
 else
  "$APP/runtime/tools/zenity" --error --title="Local Music Studio" --text="The app could not start with offline protection. See state/launch.log. No online fallback was used."
  exit 1
 fi
fi
PYTHON=$(/usr/bin/python3 "$APP/config.py" qt_python)
umask 077
mkdir -p "$APP/data/jobs" "$APP/state/cache"
chmod 700 "$APP/data" "$APP/state"
if /usr/bin/bwrap --unshare-net --die-with-parent --bind / / --dev /dev --proc /proc \
 --setenv QT_QPA_PLATFORM xcb --setenv LD_LIBRARY_PATH "$APP/runtime/usr/lib/x86_64-linux-gnu" \
 --setenv XDG_CACHE_HOME "$APP/state/cache" \
 "$PYTHON" "$APP/app.py" "$@" >> "$APP/state/launch.log" 2>&1; then
 exit 0
else
 /usr/bin/zenity --error --title="Local Music Studio" --text="The app could not run with offline protection. Check state/launch.log and the setup guide. No online fallback was used."
 exit 1
fi
