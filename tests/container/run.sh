#!/bin/sh
# Usage: tests/container/run.sh IMAGE
# Checks the start of the day in the built image, once in winter and once in summer.
set -eu
docker run --rm --user 0 --entrypoint sh --volume "$(dirname "$(realpath "$0")"):/checks:ro" "$1" -euc '
  # Before anything is installed, so that it can only be the image that has them.
  test -f /usr/share/zoneinfo/Europe/Riga
  apt-get update -qq
  apt-get install -qq --no-install-recommends faketime >/dev/null 2>&1
  faketime "2027-01-15 12:00:00" python /checks/day_start.py 2
  faketime "2027-07-15 12:00:00" python /checks/day_start.py 3
'
