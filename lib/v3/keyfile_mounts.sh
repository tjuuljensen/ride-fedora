#!/usr/bin/env bash
#
# Purpose:
#   Manage one explicitly selected encrypted keyfile mount mapping.
#
# Behavior:
#   Validates the mapper selection and delegates safe observation, removal, and exact recovery to its helper.
#
# Compatibility:
#   Bash on Fedora targets declared by the catalog.
#
# Usage:
#   Sourced by the RIDE v3 provider; not a standalone command.
#
# Inputs / environment:
#   Catalog entry with one selected mapper name and owned helper state.
#
# Outputs / side effects:
#   Changes only the selected keyfile mapping and RIDE recovery state.
#
# Prerequisites:
#   Bash, jq, Python 3, and the keyfile mount state helper.
#
# Author:
#   RIDE Fedora maintainers.
#
# Based on:
#   RIDE v3 setting lifecycle.
#
# Version:
#   3.0.0
#
# Changelog:
#   3.0.0: Align the module header and version with the RIDE v3 client.


# shellcheck disable=SC2034
RIDE_MODULE_VERSION=3.0.0

ride_keyfile_mounts_mapper() {
  local entry=$1 value
  value=$(jq -r '.selectedValue // ""' <<< "$entry")
  [[ "$value" =~ ^[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}$ ]] ||
    ride_die 'keyfile mount operation requires --value with one mapper name'
  printf '%s\n' "$value"
}

ride_keyfile_mounts_call() {
  local action=$1 mapper=$2
  ride_require_command python3
  python3 "$RIDE_ROOT/tools/keyfile-mount-state.py" "$action" --mapper "$mapper"
}

ride_keyfile_mounts_observe() {
  local entry=$1 mapper
  if ! jq -e 'has("selectedValue")' <<< "$entry" >/dev/null; then
    printf 'selection-required\n'
    return 0
  fi
  mapper=$(ride_keyfile_mounts_mapper "$entry") || return 1
  ride_keyfile_mounts_call observe "$mapper"
}

ride_keyfile_mounts_change() {
  local entry=$1 state=$2 mapper
  mapper=$(ride_keyfile_mounts_mapper "$entry") || return 1
  case "$state" in
    absent) ride_keyfile_mounts_call remove "$mapper" ;;
    configured) ride_keyfile_mounts_call restore "$mapper" ;;
    *) ride_die "invalid keyfile mount state: $state" ;;
  esac
}
