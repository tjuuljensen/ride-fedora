#!/usr/bin/env bash
#
# Purpose:
#   Expose ArtCraft download helpers to legacy maintenance workflows.
#
# Behavior:
#   Delegates discovery, archive download, and Fedora dependency staging to
#   repository-owned tools; does not install or execute ArtCraft applications.
#
# Compatibility:
#   Bash on Linux; library is sourced by maintenance scripts.
#
# Usage:
#   Source from a Bash maintenance script; this module has no standalone CLI.
#
# Inputs / environment:
#   Optional ARTCRAFT_DOWNLOADDIR, ARTCRAFT_ARCH, ARTCRAFT_FEDORA_RELEASE,
#   and ARTCRAFT_DEPENDENCY_ARCH environment variables.
#
# Outputs / side effects:
#   Writes catalogs and archives beneath the selected download directory;
#   dependency staging invokes lib/artcraft/download-dependencies.sh.
#
# Prerequisites:
#   Bash, Python 3, GitHub HTTPS access, and Fedora DNF/Flatpak/OStree tools
#   when dependency staging is requested.
#
# Author:
#   RIDE Fedora maintainers.
#
# Based on:
#   Local ArtCraft archive maintenance tooling.
#
# Version:
#   0.1.0.
#
# Changelog:
#   - 0.1.0: Add a structured module header and version constant.
#

# shellcheck disable=SC2034
ARTCRAFT_MODULE_VERSION=0.1.0
ARTCRAFT_REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"

CheckArtCraftDownloads(){
  python3 "${ARTCRAFT_REPO_ROOT}/tools/download-artcraft.py" discover \
    --catalog "${SCRIPT_DOWNLOADDIR:-${DOWNLOADDIR:-/tmp}}/artcraft-catalog.json" \
    --arch "${ARTCRAFT_ARCH:-all}"
}

GetArtCraft(){
  local destination="${ARTCRAFT_DOWNLOADDIR:-${SCRIPT_DOWNLOADDIR:-${DOWNLOADDIR:-/tmp}}/artcraft-linux}"
  python3 "${ARTCRAFT_REPO_ROOT}/tools/download-artcraft.py" all \
    --catalog "${destination}/catalog.json" --destination "$destination" \
    --arch "${ARTCRAFT_ARCH:-all}"
}

GetArtCraftDependencies(){
  local destination="${ARTCRAFT_DOWNLOADDIR:-${SCRIPT_DOWNLOADDIR:-${DOWNLOADDIR:-/tmp}}/artcraft-linux}"
  bash "${ARTCRAFT_REPO_ROOT}/lib/artcraft/download-dependencies.sh" \
    "$destination" "${ARTCRAFT_FEDORA_RELEASE:-$(rpm -E %fedora)}" \
    "${ARTCRAFT_DEPENDENCY_ARCH:-$(uname -m)}"
}
