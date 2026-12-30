
What you can read:
- target.json: the app under attack, and the names of everything running
- app: the Kubernetes files. restore: the job that puts a backup back. source: the app's own code, if it is ours
- earlier.json: attacks already tried, and what happened

Write up to 4 attacks. Choose the ones most likely to find a real fault in this
app, after reading its files. Don't repeat earlier ones. If earlier.json is empty,
this is the first round: always write at least 2, even if you expect them to hold.
Later, if nothing worthwhile is left, return an empty list. That is a good answer.
In "looked_at", say in one or two sentences what you considered and left out.

How an attack runs, in a sandbox cluster that is thrown away afterwards:
- "script" is Python 3.13, standard library only, in its own Pod. It has 60
  seconds, 256 MB of memory, no root and no internet.
- "from" is who the attacker is. neighbour: an unrelated Pod in the same
  namespace. app: a Pod with the app's own labels, as if the app was hacked.
- Reach things by their Service name, such as http://flask or notes-db:5432.
  From outside, use http://traefik.kube-system with the Host header set to
  <name>.lab.test. The nightly backups were just run, and are in /backups.
  They were taken before any attack, so they won't hold what an attack saved.
  storage01 (192.168.56.13) and the internet don't exist here, so failing to reach
  them proves nothing. Don't test that.
- "event" is done for you to the workload named in "event_on". stop: it is
  switched off before the script, and back on after it. delete_pod: one of its
  Pods is deleted 5 seconds after the script starts. Otherwise use none and "".
- "check" is a second script that runs once everything is back, or "". It gets
  what the first script printed in the FIRST_OUTPUT environment variable.
- "app" is the name of the app it attacks.

The last script must end by printing one of these, as its last line:
    BROKEN: <exactly what you saw>
    HELD: <exactly what you saw>
Print BROKEN only when the script itself saw the claim fail. Print HELD only when
it saw the claim hold: if the claim says "refused with a 4xx" and it got a 200,
that is BROKEN. If it couldn't test it, print neither. Set a timeout on every
request, and allow a few seconds for normal start-up.

"claim" is what should always be true, in one plain sentence. Make it something
the app's owner would agree with, for a small private cluster with one user. A
missing feature isn't a fault. "tries" is what the attack does, in one plain
sentence. Give each attack a short name such as empty-note.
