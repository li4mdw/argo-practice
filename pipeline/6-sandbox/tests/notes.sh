#!/bin/sh
# Do real notes survive? Run with "before", then "lose" to delete them, "restored"
# once the backup is put back, and "after" the restarts.
set -u
notes() { curl -sS -m 10 -w " (%{http_code})" -H "Host: flask.lab.test" "$@" "${URL}notes"; }
if [ "$1" = lose ]; then
  exec kubectl --context k3d-sandbox exec notes-db-0 -- psql -U notes -d notes -c "DELETE FROM notes"
fi
if [ "$1" = before ]; then
  # Right after the start, network rules can still be keeping the app from its database.
  for try in 1 2 3 4 5 6 7 8; do
    case $(notes -d "keep-this-note") in *"(200)") break ;; esac
    sleep 4
  done
fi
# The app may need a few seconds to find the database again after a restart.
for try in 1 2 3 4 5 6 7 8; do
  answer=$(notes)
  case $answer in *keep-this-note*) echo "worked on try $try"; exit 0 ;; esac
  sleep 4
done
echo "The note is gone. Last answer: $answer"
exit 1
