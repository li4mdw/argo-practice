Write the Kubernetes files that run one app.

plan.json holds checked facts and decisions. Use them exactly. The examples
folder holds files already running in this cluster: follow their style.

Return one YAML text with these, separated by ---
- A PersistentVolumeClaim for each local-path entry in "storage", with that size,
  storageClassName local-path and accessModes ReadWriteOnce
- A Deployment with 1 replica and strategy Recreate, because its storage can only
  be used by one Pod at a time. Label its Pods app: <name>. Mount every entry in
  "storage", using the claims above for local-path and emptyDir for temporary.
  Set a readinessProbe on the health path, and the memory and CPU from the plan.
- "settings" become env entries with their value. Each name in "secrets" becomes
  an env entry whose secretKeyRef has name <name>-secrets and the same key.
- A Service on port 80 that forwards to the app's port
- An Ingress with ingressClassName traefik and host <name>.lab.test

Name everything after the app. Don't set a namespace, or add anything not listed.
Backups and network rules are added afterwards, so leave them out.
