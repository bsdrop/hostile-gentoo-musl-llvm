#!/bin/sh
# Start an unprivileged sway session with a private D-Bus bus and audio daemons.
set -eu

if [ "$(id -u)" -eq 0 ]; then
  echo 'Log in as the desktop user before starting sway' >&2
  exit 1
fi
if [ -z "${XDG_RUNTIME_DIR:-}" ] || [ ! -d "$XDG_RUNTIME_DIR" ]; then
  echo 'XDG_RUNTIME_DIR is missing; log in through PAM on the VM console' >&2
  exit 1
fi
if [ "$(stat -c %u "$XDG_RUNTIME_DIR")" != "$(id -u)" ] ||
   [ "$(stat -c %a "$XDG_RUNTIME_DIR")" != 700 ]; then
  echo 'XDG_RUNTIME_DIR must be owned by this user and mode 0700' >&2
  exit 1
fi
for command in dbus-run-session pipewire wireplumber sway swaybg wmenu-run foot pgrep; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "Required desktop command is missing: $command" >&2
    exit 1
  fi
done
if pgrep -u "$(id -u)" -x 'pipewire|wireplumber' >/dev/null; then
  echo 'PipeWire or WirePlumber is already running for this user; close the old session first' >&2
  exit 1
fi

config="${XDG_CONFIG_HOME:-$HOME/.config}/sway/config"
if [ ! -f "$config" ]; then
  config=/etc/gentooshit/sway.conf
fi
if [ ! -r "$config" ]; then
  echo "Sway configuration is unreadable: $config" >&2
  exit 1
fi

exec dbus-run-session -- sh -c '
  set -eu
  cleanup() {
    for pid in "${sway_pid:-}" "${wp_pid:-}" "${pulse_pid:-}" "${pw_pid:-}"; do
      if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
    done
    for pid in "${sway_pid:-}" "${wp_pid:-}" "${pulse_pid:-}" "${pw_pid:-}"; do
      if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
    done
  }
  trap cleanup EXIT
  trap "exit 1" HUP INT TERM
  pipewire & pw_pid=$!
  pipewire -c pipewire-pulse.conf & pulse_pid=$!
  sleep 1
  kill -0 "$pw_pid" "$pulse_pid"
  wireplumber & wp_pid=$!
  sleep 1
  kill -0 "$wp_pid"
  sway -c "$1" & sway_pid=$!
  wait "$sway_pid"
' sh "$config"
