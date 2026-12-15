# Console Plugins: Installing Model Files and Model Serving

Starting with Console `0.3.0`, node-level model weight management (**Model Files** / `model-store`) and multi-member fleet serving (**Model Serving** / `console-inference-fleets`) are packaged as independent Helm plugins rather than compiled into Console.

Each plugin ships its own backend, frontend bundle, and self-registering Console `Plugin`, `ReverseProxy`, and `IAMRole` custom resources (gated on `.Capabilities.APIVersions.Has`, so every chart also installs standalone on clusters without Console).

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

3. For **`console-inference-fleets`**, `swissd` and `autoconfig` (which owns the `ModelFleet` CRD) must be installed in the cluster.

## Option 1: Install with `modelsphere` CLI (recommended)

The `modelsphere` CLI (built from [modelsphere/console](https://github.com/modelsphere/console): `go build ./cmd/modelsphere` or `./install.sh --cli-only`) discovers the deployed Console release, binds platform capabilities, validates compatibility, and installs plugins by short name:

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
modelsphere plugin install inference-fleets --repo http://<chartmuseum>:8080 --version 0.3.0 -f fleet-values.yaml
```

## Option 2: Install directly with Helm

Charts published in `modelsphere/helm-charts` (`https://modelsphere.github.io/helm-charts`) default to public Docker Hub images (`4pdosc/*`). Where GHCR is reachable, you can alternatively install directly from `oci://ghcr.io/modelsphere/charts/<chart>`.

```bash
helm repo add modelsphere https://modelsphere.github.io/helm-charts
helm repo update
```

### Model Files (`model-store`)

Configure the node directories where model weights live (`config.modelDirs`) and any model catalogs used for discovery:

```bash
helm upgrade --install model-store modelsphere/model-store \
  --namespace console \
  --set 'config.modelDirs={/mnt/disk0/models}' \
  --set 'agent.tolerations[0].operator=Exists'
```

If `modelsphere/helm-charts` does not yet carry the target version, pull directly from OCI and override the Docker Hub mirror images if your nodes cannot reach `ghcr.io`:

```bash
helm upgrade --install model-store oci://ghcr.io/modelsphere/charts/model-store \
  --version 0.3.0 \
  --namespace console \
  --set agent.image.repository=4pdosc/model-store-agent \
  --set server.image.repository=4pdosc/model-stored \
  --set 'config.modelDirs={/mnt/disk0/models}'
```

### Model Serving (`console-inference-fleets`)

Point `swiss.*` at the `swissd` Service and auth Secret in the same namespace, and set `inferenceFleets.namespace` to your model routing namespace (default `llm-route` in this helmfile). Optionally set `prometheus.url` to show 24-hour inference request trends on the homepage:

```bash
helm upgrade --install inference-fleets modelsphere/console-inference-fleets \
  --namespace console \
  --set console.namespace=console \
  --set console.serviceName=console-console \
  --set swiss.endpoint=http://swissd.console.svc:80/api \
  --set swiss.apiKeyRef=swissd-auth \
  --set swiss.apiKeyKey=proxyKey \
  --set inferenceFleets.namespace=llm-route \
  --set prometheus.url=http://kube-prometheus-stack-prometheus.monitoring.svc:9090 \
  --wait
```

(If your Console release lives in another namespace such as `console-system` and uses a copied `swiss-proxy-key` Secret, adjust `--namespace`, `console.namespace`, `console.serviceName`, and `swiss.*` accordingly.)

## Verify registration

Once the Helm releases are deployed, Console automatically discovers the `Plugin` and `ReverseProxy` resources and distributes each plugin's frontend bundle:

```bash
kubectl get plugins.modelsphere.dev
kubectl -n console get reverseproxies.iam.theriseunion.io
# Or with the CLI:
modelsphere plugin list
```

Both `modelsphere.dev--model-files` and `modelsphere.dev--inference-fleets` should report `PHASE: Installed`.

## Uninstall

```bash
modelsphere plugin uninstall model-files
modelsphere plugin uninstall inference-fleets
# Or directly via Helm:
helm -n console uninstall model-store inference-fleets
```

## Helmfile integration note

Default version pins in `environments/default.yaml` (`console`, `modelStore`, `consoleInferenceFleets`) and bundled helmfile releases for these plugins are tracked after `modelsphere/helm-charts` publishes the corresponding `0.3.x` charts.
