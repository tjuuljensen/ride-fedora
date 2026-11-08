#!/usr/bin/env bash
#
# Purpose:
#   Select an allowed ExpressVPN location and optionally request a connection.
#
# Behavior:
#   Reads an explicit location allowlist, avoids the last successful request where possible, and invokes expressvpnctl connect without disconnecting first. A successful exit confirms request acceptance only.
#
# Compatibility:
#   Bash 4.4+ on Linux with the ExpressVPN app and GNU coreutils.
#
# Usage:
#   tools/expressvpn-rotate.sh [--dry-run|--rotate] [--config FILE] [--client FILE] [--help|--version]
#
# Inputs / environment:
#   User location allowlist and optional XDG config/state paths.
#
# Outputs / side effects:
#   Dry run prints selection; --rotate submits a connection request and records it after zero exit. It does not verify route or DNS state.
#
# Prerequisites:
#   Activated ExpressVPN app; GNU flock and shuf; writable user config/state directories.
#
# Author:
#   RIDE Fedora maintainers.
#
# Based on:
#   ExpressVPN documented expressvpnctl connect interface; see docs/migrations/system-security-vpn-automation.md.
#
# Version:
#   0.1.0
#
# Changelog:
#   0.1.0: Align script header and version interface with the repository script model.

set -Eeuo pipefail
SCRIPT_VERSION=0.1.0

usage() {
  cat <<'EOF'
Usage: expressvpn-rotate.sh [--dry-run | --rotate] [--config FILE]
                            [--client FILE] [--help | --version]

Read an explicit location allowlist and choose one location. By default,
print the choice without changing the VPN. Use --rotate to request a connection.

Options:
  --dry-run       Select and print a location (default)
  --rotate        Run expressvpnctl connect LOCATION
  --config FILE   Read allowed locations from FILE
  --client FILE   Use FILE instead of finding expressvpnctl on PATH
  --help          Show this help
  --version       Show the tool version

The config file contains one exact location name per line. Blank lines and
lines beginning with # are ignored. At least two unique locations are needed.
EOF
}

fail() {
  printf 'expressvpn-rotate: %s\n' "$*" >&2
  exit 1
}

mode=dry-run
mode_seen=false
config_file="${XDG_CONFIG_HOME:-${HOME:?HOME is not set}/.config}/ride/expressvpn-rotate.conf"
client_path=
while (($#)); do
  case "$1" in
    --dry-run|--rotate)
      [[ "$mode_seen" == false ]] || fail 'Choose only one of --dry-run and --rotate.'
      mode_seen=true
      [[ "$1" == --rotate ]] && mode=rotate
      shift
      ;;
    --config|--client)
      (($# >= 2)) || fail "Missing value for $1."
      if [[ "$1" == --config ]]; then
        config_file=$2
      else
        client_path=$2
      fi
      shift 2
      ;;
    --help)
      usage
      exit 0
      ;;
    --version)
      printf 'expressvpn-rotate %s\n' "$SCRIPT_VERSION"
      exit 0
      ;;
    *) fail "Unknown option: $1" ;;
  esac
done

[[ -f "$config_file" && -r "$config_file" ]] || fail "Location list is not readable: $config_file"
locations=()
while IFS= read -r line || [[ -n "$line" ]]; do
  line=${line%$'\r'}
  [[ -z "$line" || "$line" == \#* ]] && continue
  [[ "$line" == *$'\t'* || "$line" == *$'\n'* ]] && fail 'Location entries may not contain tabs or newlines.'
  locations+=("$line")
done < "$config_file"

declare -A seen=()
for location in "${locations[@]}"; do
  [[ -n "$location" ]] || fail 'Location entries may not be empty.'
  [[ "$location" == "${location# }" && "$location" == "${location% }" ]] || \
    fail "Location has leading or trailing spaces: '$location'"
  [[ -z "${seen[$location]+x}" ]] || fail "Duplicate location: $location"
  seen[$location]=1
done
((${#locations[@]} >= 2)) || fail 'At least two unique locations are required.'

state_dir="${XDG_STATE_HOME:-${HOME:?HOME is not set}/.local/state}/ride/expressvpn-rotate"
if [[ "$mode" == rotate ]]; then
  [[ ! -L "$state_dir" ]] || fail "State directory must not be a symlink: $state_dir"
  mkdir -p -- "$state_dir"
  [[ ! -L "$state_dir" ]] || fail "State directory must not be a symlink: $state_dir"
  owner=$(stat -c '%u' -- "$state_dir")
  [[ "$owner" == "$EUID" ]] || fail "State directory is not owned by uid $EUID: $state_dir"
  chmod 700 -- "$state_dir"
  lock_file="$state_dir/lock"
  [[ ! -L "$lock_file" ]] || fail "Lock path must not be a symlink: $lock_file"
  [[ ! -e "$lock_file" || ( -f "$lock_file" && -O "$lock_file" ) ]] || \
    fail "Lock path is not a regular file owned by uid $EUID: $lock_file"
  umask 077
  exec {lock_fd}>"$lock_file"
  flock -n "$lock_fd" || fail 'Another rotation request is already running.'
fi

last_location=
if [[ -r "$state_dir/last-location" ]]; then
  IFS= read -r last_location < "$state_dir/last-location" || true
fi
choices=()
for location in "${locations[@]}"; do
  [[ "$location" == "$last_location" ]] || choices+=("$location")
done
((${#choices[@]})) || choices=("${locations[@]}")
selected=$(printf '%s\n' "${choices[@]}" | shuf -n 1)
[[ -n "$selected" ]] || fail 'Could not select a location.'

if [[ "$mode" == dry-run ]]; then
  printf 'Selected location: %s\n' "$selected"
  exit 0
fi

if [[ -z "$client_path" ]]; then
  client_path=$(command -v expressvpnctl || true)
  [[ -n "$client_path" ]] || client_path=/opt/expressvpn/bin/expressvpnctl
fi
[[ -x "$client_path" ]] || fail "expressvpnctl is not executable: $client_path"

printf 'Requesting ExpressVPN location: %s\n' "$selected"
if ! "$client_path" connect "$selected"; then
  fail "ExpressVPN rejected the connection request for '$selected'; last-location state was not changed."
fi

state_tmp=$(mktemp "$state_dir/.last-location.XXXXXX")
trap 'rm -f -- "$state_tmp"' EXIT
chmod 600 -- "$state_tmp"
printf '%s\n' "$selected" > "$state_tmp"
mv -f -- "$state_tmp" "$state_dir/last-location"
trap - EXIT
printf 'ExpressVPN accepted the request. Route and DNS recovery were not checked.\n'
