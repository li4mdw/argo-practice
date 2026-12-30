#!/bin/sh
# Do real notes survive a restart? Run with "before", then "after" the restarts.
set -u
notes() { curl -sS -m 10 -w " (%{http_code})" -H "Host: flask.lab.test" "$@" "${URL}notes"; }
if [ "$1" = before ]; then notes -d "keep-this-note" > /dev/null; fi
# The app may need a few seconds to find the database again after a restart.
for try in 1 2 3 4 5 6 7 8; do
  answer=$(notes)
  case $answer in *keep-this-note*) echo "worked on try $try"; exit 0 ;; esac
  sleep 4
done
echo "The note is gone. Last answer: $answer"
exit 1
