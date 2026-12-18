# Upgrading

## From 0.1.0 to 0.2.0

The stack upgrades in place with the same `make helm-apply ENV=<env>` that
installed it, but a cluster installed from 0.1.0 needs the steps below first.
Skipping them does not fail loudly: a missing CRD shows up as a release that will
not render, or as a controller that crash-loops while helm reports success.

What changed, and why, is in the [changelog](../CHANGELOG.md#020---2026-12-18).

### 1. Check what the environment will remove

`enabled.<component>: false` means *uninstall*, not *leave alone*. Compare what
the cluster runs with what the environment enables, and make them agree:

```bash
helm ls -A                       # what the cluster runs
make helm-list ENV=<env>         # what this repository manages, and which are enabled
```

0.2.0 turns three new components on by default: `higress`, `modelStore` and
`consoleInferenceFleets` (the last two only with `console`). Set them to `false`
in your environment file if you do not want them.

### 2. Update the environment file

| Setting | When | What to do |
|---|---|---|
| `swiss.modelPathTemplate` | always | Now required, and the default moved from `/mnt/disk0/models/{{name}}` to `/mnt/disk0/models/{{org}}/{{name}}`. Set it to the layout your nodes actually use. |
| `enabled.higress` | `registryMode` is `rewrite` or `mirror` | Set it to `false`. Higress fetches its plugins from inside the gateway pods, which an offline bundle does not cover yet, and the render fails while it is on. |
| `cilium.clusterName` | cilium is installed from this repository | Keep the name the cluster was installed with: `kubectl -n kube-system get cm cilium-config -o jsonpath='{.data.cluster-name}'`. A different name leaves hubble's TLS certificates signed for the old one, and hubble-relay never becomes ready, which fails the apply ([#117](https://github.com/modelsphere/modelsphere/issues/117)). |
| `swiss.rbacScope` | you relied on swissd's per-namespace Role | The default is now `cluster`; set `namespaced` to keep the old behaviour. |

### 3. Keep swissd's data

0.1.0 ran swissd on a 10Gi PVC (`swissd-data`); 0.2.0 turns persistence off, and
helm deletes the claim on upgrade unless told otherwise. That is swissd's sqlite
database: the audit log and the plan history. To keep it, either set
`persistence.enabled: true` in `console/swiss-overrides.yaml.gotmpl` (it needs a
default StorageClass, or `persistence.storageClass` / `persistence.existingClaim`),
or keep the claim before upgrading:

```bash
kubectl -n <console namespace> annotate pvc swissd-data helm.sh/resource-policy=keep
```

The annotation only stops the deletion; swissd still starts on an emptyDir until
persistence is turned back on. See [console.md](console.md).

### 4. Apply the CRDs, then the stack

helm installs a chart's `crds/` only on the first install. console 0.3,
autoconfig 0.5 and lws v0.11 add CRDs, so apply them first:

```bash
make helm-bootstrap ENV=<env>    # Gateway API CRDs, PriorityClasses, and every enabled chart's CRDs
make helm-diff ENV=<env>         # changes to releases already installed
make helm-apply ENV=<env>
```

Use the same `ENV` for all three. `helm-diff` does not show releases this run
will install for the first time; `make helm-list ENV=<env>` names them.

### 5. What restarts

| Component | Why |
|---|---|
| swissd | rolls once: its ConfigMap no longer lists namespaces under the cluster scope |
| cilium-operator | restarts to pick up the one-hour Gateway stream idle timeout; agents and cilium-envoy do not restart and traffic is not interrupted |
| PostgreSQL | only when you apply the new sizing with `make cluster` in `middleware/cloudnative-pg/`: replicas restart first, then the primary switches over (a few seconds of write unavailability). It is not part of `helm-apply` |

The PgBouncer Pooler is a separate step too: `make pooler` in the same directory.
Applications move to it by changing their connection host to `cnpg-pooler-rw`.

### 6. Models are not upgraded

Model releases are applied only when `MODELS=<file>` is passed, so `make helm-apply
ENV=<env>` leaves running models on the engine chart they were installed with.
The new engine charts (sglang 1.0.0, vllm 0.9.12) take effect when a model is
redeployed.

### 7. Check

```bash
helm ls -A | awk 'NR>1 && $8!="deployed"'          # should print nothing
kubectl get pods -A | grep -vE 'Running|Completed'  # look at anything listed
```
