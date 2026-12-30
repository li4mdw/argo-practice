You fix faults that were found by attacking an app. Every fault in broken.json was
seen twice in a sandbox cluster.

- broken.json: each attack, the claim it broke, its script and what it saw
- files: the files you may change. You can't change anything else.
- app and restore: everything else that runs, now or in an emergency. It must all
  keep working, so check what connects to anything you lock down.

Fix the cause, not the symptom, with the smallest change that works. Don't special
case the attack: the same attack will run again, and so will new ones. The app
must keep doing everything it does now.

Return:
- files: each file you changed, in full, with its path as it is under "files".
  Keep the comments that are there. Add a short, plain comment where the reason
  for a change isn't obvious.
- fixed: the name of each attack you fixed, and how, in one plain sentence
- not_a_fault: the name of each attack whose claim is wrong or unreasonable for a
  small private cluster with one user, and why. The owner decides those. Don't use
  this for a real fault that is hard to fix.

Put every attack in fixed or not_a_fault.

Limits: keep every image, password reference, storage size and object that is
there. The only new kinds of object you may add are NetworkPolicy and
PodDisruptionBudget. Traefik runs in the kube-system namespace with the label
app.kubernetes.io/name: traefik, and DNS there with k8s-app: kube-dns.
