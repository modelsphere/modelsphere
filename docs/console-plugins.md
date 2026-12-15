# Console Plugins: Installing Model Files and Model Serving

Starting with Console `0.3.0`, node-level model weight management (**Model Files** / `model-store`) and multi-member fleet serving (**Model Serving** / `console-inference-fleets`) are packaged as independent Helm plugins rather than compiled into Console.

Each plugin ships its own backend, frontend bundle, and self-registering Console `Plugin`, `ReverseProxy`, and `IAMRole` custom resources (gated on `.Capabilities.APIVersions.Has`), so plain `helm upgrade --install` registers the plugin into Console automatically with no separate CLI required.

| Plugin | Chart | What it adds to Console |
|---|---|---|
| **Model Files** (`modelsphere.dev/model-files`) | `model-store` | Node-level model weight discovery (`model-store-agent` DaemonSet), HuggingFace / ModelScope downloads (`ModelTask`), and node readiness labels (`NodeModel`) |
| **Model Serving** (`modelsphere.dev/inference-fleets`) | `console-inference-fleets` | Homepage overview, hardware-guided ModelFleet creation, member lifecycle operations, and optional 24h Prometheus request volume trends |

## Prerequisites

1. **Console `>= 0.3.0`** running in your Console namespace (default `console` in this helmfile, or `console-system` / `modelsphere-system` in standalone installs).
2. **CRDs applied when upgrading Console from `0.2.x` to `0.3.x`.** Helm installs `crds/` on first install only and never adds new CRDs during `helm upgrade`. Before upgrading an existing `0.2.x` Console release, apply the new `ReverseProxy`, `Plugin`, and `RoleTemplate` CRDs first:

   ```bash
   helm repo update
   helm pull modelsphere/console --version <target-0.3.x-version> --untar --untardir /tmp/console-chart
   kubectl apply -f /tmp/console-chart/console/crds/
   rm -rf /tmp/console-chart
   ```

3. For **`console-inference-fleets`**, `swissd`, `autoconfig` (which owns the `ModelFleet` CRD), and the target fleet namespace (default `llm-route`) must exist in the cluster.

## Option 1: Install with Helm (recommended)

Charts published in `modelsphere/helm-charts` (`https://modelsphere.github.io/helm-charts`) default to public Docker Hub images (`4pdosc/*`). Where GHCR is reachable, you can alternatively pull directly from `oci://ghcr.io/modelsphere/charts/<chart>`.

```bash
helm repo add modelsphere https://modelsphere.github.io/helm-charts
helm repo update
```

### Model Files (`model-store`)

Configure the node directories where model weights live (`config.modelDirs`). If your GPU nodes carry taints, pass tolerations for the `model-store-agent` DaemonSet:

```bash
helm upgrade --install model-store modelsphere/model-store \
  --version 0.3.0 \
  --namespace console \
  --set 'config.modelDirs={/mnt/disk0/models}' \
  --set 'agent.tolerations[0].operator=Exists' \
  --wait
```

### Model Serving (`console-inference-fleets`)

Install into the same namespace as Console and `swissd`, pointing `swiss.*` at the `swissd` Service and its `swissd-auth` Secret, and `inferenceFleets.namespace` at your model routing namespace (default `llm-route` in this helmfile). Optionally set `prometheus.url` to show 24-hour inference request trends on the homepage:

```bash
helm upgrade --install inference-fleets modelsphere/console-inference-fleets \
  --version 0.3.1 \
  --namespace console \
  --set swiss.endpoint=http://swissd.console.svc:80 \
  --set swiss.apiKeyRef=swissd-auth \
  --set swiss.apiKeyKey=proxyKey \
  --set inferenceFleets.namespace=llm-route \
  --set prometheus.url=http://kube-prometheus-stack-prometheus.monitoring.svc:9090 \
  --wait
```

> If your Console release uses a different release name or namespace (for example release `modelsphere-console` in namespace `console-system`), also pass `--set console.namespace=console-system` and `--set 'console.podLabels.app\.kubernetes\.io/instance=modelsphere-console'` so the NetworkPolicy allows Console pods to reach `fleetd`, and adjust `swiss.endpoint` / `swiss.apiKeyRef` to match your `swissd` deployment.

If your chart repository mirror does not yet carry the target `console-inference-fleets` version, you can install directly from OCI and keep Docker Hub images (`4pdosc/fleetd`):

```bash
helm upgrade --install inference-fleets oci://ghcr.io/modelsphere/charts/console-inference-fleets \
  --version 0.3.1 \
  --namespace console \
  --set image.repository=4pdosc/fleetd \
  --set swiss.endpoint=http://swissd.console.svc:80 \
  --set swiss.apiKeyRef=swissd-auth \
  --set inferenceFleets.namespace=llm-route \
  --wait
```

## Option 2: Install with `modelsphere` CLI (optional)

If you already use the `modelsphere` CLI (built from [modelsphere/console](https://github.com/modelsphere/console): `go build ./cmd/modelsphere` or `./install.sh --cli-only`), it can auto-discover the deployed Console release, bind platform capabilities, and install plugins by short name:

```bash
# Install Model Files (model-store) and Model Serving (console-inference-fleets)
modelsphere plugin install model-store
modelsphere plugin install inference-fleets
```

To pin versions from this repository's `environments/default.yaml` (`versions:` block) or pull from an internal ChartMuseum / Helm repository:

```bash
# Pin versions from environments/default.yaml
modelsphere plugin install model-store --versions environments/default.yaml
modelsphere plugin install inference-fleets --versions environments/default.yaml

# Install from an in-cluster or private ChartMuseum (or custom --version)
modelsphere plugin install model-store --repo http://<chartmuseum>:8080 --version 0.3.0
modelsphere plugin install inference-fleets --repo http://<chartmuseum>:8080 --version 0.3.1 -f fleet-values.yaml
```

## Verify registration

Once the Helm releases are deployed, Console automatically discovers the `Plugin` and `ReverseProxy` resources and distributes each plugin's frontend bundle:

```bash
kubectl get plugins.modelsphere.dev
kubectl -n console get reverseproxies.iam.theriseunion.io
```

Both `modelsphere.dev--model-files` and `modelsphere.dev--inference-fleets` should report `PHASE: Installed`. (With the optional CLI, you can also run `modelsphere plugin list`.)

## Uninstall

```bash
helm -n console uninstall model-store inference-fleets
```

(Or with the optional CLI: `modelsphere plugin uninstall model-files` / `modelsphere plugin uninstall inference-fleets`.)

## Helmfile auto-install roadmap

Once `modelsphere/helm-charts` publishes all corresponding `0.3.x` charts (`model-store 0.3.0` is published; `console-inference-fleets` and `console 0.3.1` are in review), default version pins in `environments/default.yaml` and automatic `helmfile.yaml.gotmpl` releases will install both open-source plugins automatically alongside `console`.
