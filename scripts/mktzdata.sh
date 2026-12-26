#!/bin/sh
#
# A simple shell script to generate the appropriate zoneinfo files we require
# for YAM.
#

ZIC=zic
CP=cp
RM=rm
TZLIB="src/tools/tz"
TZDIR="../../../dist/common/YAM/Resources/Zoneinfo"

set -eu

if [ ! -e "${TZLIB}" ]; then
  echo "ERROR: You have to call this script from the top-level directory."
  exit 2
fi

# change in TZLIB
cd "${TZLIB}"

# zone.tab lists locations by country, including links defined in backward.
links=$(mktemp "${TMPDIR:-/tmp}/yam-tz-links.XXXXXXXX")
copy=
trap '${RM} -f "${links}"; if [ -n "${copy}" ]; then ${RM} -f "${copy}"; fi' EXIT
trap 'exit 1' HUP INT TERM
awk 'NR == FNR { if ($1 !~ /^#/ && NF >= 3) zones[$3] = 1; next }
     $1 == "Link" && $3 in zones { print }' zone.tab backward > "${links}"

${ZIC} -b fat -d "${TZDIR}" africa antarctica asia australasia europe \
  northamerica southamerica "${links}"

# Ensure every selectable location is a regular file, even if zic used symlinks.
while read -r country coordinates zone rest; do
  case "${country}" in
    ""|\#*) continue ;;
  esac
  if [ ! -f "${TZDIR}/${zone}" ]; then
    echo "ERROR: Missing timezone file ${zone}" >&2
    exit 1
  fi
  if [ -L "${TZDIR}/${zone}" ]; then
    copy=$(mktemp "${TZDIR}/.yam-zone.XXXXXXXX")
    ${CP} -L "${TZDIR}/${zone}" "${copy}"
    mv -f "${copy}" "${TZDIR}/${zone}"
    copy=
  fi
done < zone.tab

${CP} zone.tab "${TZDIR}/zone.tab"
