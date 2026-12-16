# Console plugins: Model Files and Model Serving

From Console 0.3.0, two parts of the portal ship as their own charts:

| Plugin | Chart / release | What it adds |
|---|---|---|
| **Model Files** | `model-store` | an agent on every node that reports which model weights are on disk and downloads new ones (Hugging Face, ModelScope) |
| **Model Serving** | `console-inference-fleets` (release `inference-fleets`) | the overview page and ModelFleet creation: plans and installs each member through swissd, then creates the ModelFleet that autoconfig publishes on the Higress gateway |

The helmfile installs both with Console, in `namespaces.console`. Each chart
registers itself with Console (a `Plugin`, a `ReverseProxy` and an `IAMRole`),
so there is nothing to install by hand and no CLI step.

## Switches and versions

In `environments/default.yaml`:

```yaml
versions:
  console: "0.3.2"
  consoleInferenceFleets: "0.3.3"
  modelStore: "0.3.0"

enabled:
  console: true
  consoleInferenceFleets: true
  modelStore: true
```

The three versions move together. Images follow `registry` like every other
image of ours, and their tags follow each chart's appVersion, so an upgrade is
the version line.

Model Serving is installed only when `enabled.autoconfig` and `enabled.higress`
are on too: fleetd creates ModelFleets, autoconfig publishes them on Higress.
With either off (for example offline, where Higress is off, see
[#108](https://github.com/modelsphere/modelsphere/issues/108)), the release is
skipped. Model Files needs only Console.

## Settings

```yaml
modelStore:
  modelDirs:              # where weights live on the nodes
    - /mnt/disk0/models
  agent:
    nodeSelector: {}
    tolerations:          # the agent runs where models run; by default it
      - operator: Exists  # tolerates every taint, GPU nodes included
```

`modelDirs` should be the directory of `swiss.modelPathTemplate`, so that
Model Files shows the weights swissd deploys from. With
`enabled.catalogMirror`, the agent reads the catalog from catalog-mirror
rather than GitHub.

Model Serving needs no settings: it reaches swissd and Console the same way
the console release does, and watches `namespaces.llmRoute` (autoconfig's
namespace) for ModelFleets.

### Per-key access through Console

```yaml
console:
  publicBaseURL: https://console.example.com/v1
  site: ""                # empty uses `name`
```

With `publicBaseURL` set, Console manages which API keys may call which
ModelFleet (`router.fleetAccess`), binding them on the Higress gateway as
APIConsumer models, and invocation examples show this address. It must be
Console's own `/v1` as callers reach it, not the Higress gateway: the gateway
does not apply Console's key expiry and account checks. Empty leaves this off.

## Upgrading from Console 0.2.x

helm installs a chart's `crds/` on first install only. Console 0.3.x adds the
`ReverseProxy`, `Plugin` and `RoleTemplate` CRDs, and the console release's
presync hook (`console/console-crds-check.sh`) refuses the upgrade until they
exist. Apply them first:

```bash
helm pull modelsphere/console --version 0.3.2 --untar
kubectl apply --server-side -f console/crds/
```

Without them the console upgrade fails, and the plugins' registration objects
would be skipped without an error, so the pages would never appear.

## Checking it

```bash
kubectl get plugins.modelsphere.dev
```

`modelsphere.dev--model-files` and `modelsphere.dev--inference-fleets` should
report `Installed`, and the pages appear in Console's menu.
