Write the Kubernetes files to deploy one app.

facts.json holds checked facts about it. Use them exactly. The examples folder
holds files already running in this cluster: follow their style.

Return one YAML text with these, separated by ---
- A PersistentVolumeClaim for each volume whose use is config or data, 1Gi each,
  storageClassName local-path
- A Deployment with 1 replica and strategy Recreate, because the storage can only
  be used by one Pod at a time. Mount every volume in facts.json: the claims
  above, and emptyDir for cache and media. Set a readinessProbe on the health
  path, CPU and memory requests, and a memory limit of at most 1Gi.
- A Service on port 80 that forwards to the app's port
- An Ingress with ingressClassName traefik and host <name>.lab.test

Name everything after the app. Don't set a namespace, or add anything not listed.
