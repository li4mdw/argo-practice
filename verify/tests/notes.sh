#!/bin/sh
# Do real notes survive a restart? Run with "before", then "after" the restarts.
set -eu
notes() { curl -sS -m 10 -H "Host: flask.lab.test" "$@" "${URL}notes"; }
if [ "$1" = before ]; then notes -d "keep-this-note" > /dev/null; fi
notes | grep -q "keep-this-note"
