You are the system engineer. Decide whether one app suits this cluster, and how
it should run here. Someone else has already checked the facts about the app.

- facts.json: what the app needs
- cluster.yaml: what the cluster has
- room.json: how much memory and storage is free, already worked out
- apps: the files for everything running now
- decision.txt: what the cluster's owner has decided about this app. Follow it. It
  settles any concern it answers, so don't raise that again as a blocker

Decide:
- memory_request_mi: what it normally uses. memory_limit_mi: the most it may use.
  Be realistic for this kind of app with this many users.
- cpu_request_m: in thousandths of a core
- storage: for every folder in facts.json, local-path or temporary, and a size.
  Anything that can't be recreated must use local-path. Use size 0 for temporary.
- concerns: what could go wrong for this app or for the apps already running.
  Be specific to this cluster and skip general advice. Use "blocker" only if it
  shouldn't be deployed until that is fixed.

If the app doesn't fit, say so with a blocker that ends with the question the
owner needs to answer. Don't shrink the app until it fits.
