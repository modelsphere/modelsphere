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
  console: "0.3.3"
  consoleInferenceFleets: "0.3.5"
  modelStore: "0.3.1"

enabled:
  console: true
  consoleInferenceFleets: true
  modelStore: true
```

All three stay on the 0.3.x line, but their patch versions are independent and
move as each chart is released. Images follow `registry` like every other image
of ours, and their tags follow each chart's appVersion, so an upgrade is the
version line.

Model Serving is installed only when `enabled.autoconfig` and `enabled.higress`
are on too: fleetd creates ModelFleets, autoconfig publishes them on Higress.
With either off (for example offline, where Higress is off, see
[#108](https://github.com/modelsphere/modelsphere/issues/108)), the release is
skipped. Model Files needs only Console.

## Settings

```yaml
modelStore:
  modelDirs: []           # empty: the directory of swiss.modelPathTemplate
  agent:
    nodeSelector: {}
    tolerations:          # the agent runs where models run: the GPU taints
      - { key: nvidia.com/gpu, operator: Exists, effect: NoSchedule }
      - { key: huawei.com/Ascend910, operator: Exists, effect: NoSchedule }
```

Left empty, `modelDirs` follows `swiss.modelPathTemplate`, where swissd puts
a model's weights: the directory before its first placeholder
(`/mnt/disk0/models/{{org}}/{{name}}` gives `/mnt/disk0/models`), scanned as deep as
the template goes (`{{hf}}` counts two levels, `{{org}}`, `{{name}}` and
`{{model}}` one each). That way Model Files shows the weights swissd deploys
from, and downloads land where swissd looks. Set `modelDirs` only to scan
several directories.

That depth sets both `minDepth` and `maxDepth` on the chart, which defaults to
`2..2` for an `<org>/<name>` layout. A flat template keeps its weights one
level down, so the range becomes `1..2` — never narrower than the chart's
default, so a directory holding both layouts stays covered. Leaving `minDepth`
at 2 under a flat template is how Model Files ends up empty with the weights
plainly on disk, and with them the `model.modelsphere.dev/<key>=ready` node
labels that Model Serving places members by.

The helmfile writes `swiss.modelPathTemplate` into swissd's site profile only
once (with `enabled.catalogMirror`, when there is no profile yet); swissd owns
the profile after that. If the path template is changed in Console, change
`swiss.modelPathTemplate` (or `modelDirs`) to match and apply the
`model-store` release again.

`swiss.modelPathTemplate` is now required rather than falling back to
`/mnt/disk0/models/{{name}}`: a wrong path here is a model pod stuck on a
missing hostPath, which is worse than a render that stops and says so. Every
environment in this repo layers `environments/default.yaml`, which sets it, so
nothing needs changing — an environment assembled without that file has to set
it itself.

With `enabled.catalogMirror`, the agent reads the catalog from catalog-mirror
rather than GitHub.

Model Serving needs no settings: it reaches swissd and Console the same way
the console release does, and watches `namespaces.llmRoute` (autoconfig's
namespace) for ModelFleets.

## Upgrading from Console 0.2.x

helm installs a chart's `crds/` on first install only. Console 0.3.x adds the
`ReverseProxy`, `Plugin` and `RoleTemplate` CRDs, and the console release's
presync hook (`console/console-crds-check.sh`) refuses the upgrade until they
exist. Apply them first:

```bash
d=$(mktemp -d)
helm pull modelsphere/console --version 0.3.3 --untar --untardir "$d"
kubectl apply --server-side -f "$d/console/crds/"
```

Without them the console upgrade fails, and the plugins' registration objects
would be skipped without an error, so the pages would never appear.

## Upgrading Model Serving to 0.3.5

0.3.5 restores Fleet deletion against Swiss 0.7.5, which reports neither a
manifest and hook summary nor a Helm release UID. Two things to know before
rolling it out:

- Deletion tasks that already reached `blocked` are not retried by the upgrade.
  Each needs an explicit "continue deletion", which re-runs preflight rather
  than skipping verification.
- With Swiss 0.7.5 the storage check is inactive, not merely narrower: deletion
  accepts an absent summary, and the per-object check that remains cannot see
  storage, because Swiss reports only `ModelRoute`, `LLMScaler`,
  `LLMSLORequirement` and `JobSLORequirement`. A member release is therefore
  uninstalled without being inspected for a `PersistentVolume`,
  `PersistentVolumeClaim` or `Namespace`. This is not a regression — under
  0.3.4 the check never passed with Swiss 0.7.5, so it protected nothing and
  only blocked every deletion — and it re-arms on its own once Swiss reports a
  summary ([swiss#78](https://github.com/modelsphere/swiss/issues/78)). Until
  then, keep storage that must outlive a member outside the member's release.

## Checking it

```bash
kubectl get plugins.modelsphere.dev
```

`modelsphere.dev--model-files` and `modelsphere.dev--inference-fleets` should
report `Installed`, and the pages appear in Console's menu.
