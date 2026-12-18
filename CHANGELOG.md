# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
The version of the tree is in [`VERSION`](VERSION); releases are tagged `vX.Y.Z`.

## [Unreleased]

## [0.2.0] - 2026-12-18

Upgrading from 0.1.0 needs a few steps before `make helm-apply`; see
[docs/upgrading.md](https://github.com/modelsphere/modelsphere/blob/v0.2.0/docs/upgrading.md). **BREAKING** marks a change
where skipping that step loses data or interrupts service.

### Added

- **Heterogeneous deployment: one model, several kinds of hardware, one endpoint.**
  A model served on, say, H100, Ascend 910B and RTX 6000D used to be three
  services with three names and three addresses. A `ModelFleet` now joins them
  into one model behind the Higress `/v1` entry; llm-slo-decision-gen writes the
  traffic split between the members, and a member can be switched off by hand.
  Engines request the accelerator their hardware actually exposes
  (`model.gpuResource`), swiss derives that resource and the node
  affinity from the catalog variant, and the console's Model Serving page manages
  the fleets. Pieces: autoconfig 0.5 (ModelFleet), Higress entry (#90),
  llm-slo-decision-gen 0.9 (traffic split), console-inference-fleets, sglang/vllm
  charts (`model.gpuResource`), swiss 0.7 (resource and affinity from the variant),
  and Ascend 910B4 / RTX 6000D / B300 variants in the model catalog.
- Higress as an OpenAI-compatible entry in front of openresty: one `/v1` endpoint,
  the model picked from the request body, per-caller keys, on by default (#90).
- Model Files and Model Serving in the console, installed as the `model-store` and
  `inference-fleets` releases (#106).
- A deployment path for the stack on plain Docker hosts, without Kubernetes (#73).
- arm64 offline bundles, and deploying from the console with no access to GitHub
  (model catalog and engine charts served from the bundle) (#77).
- A PgBouncer Pooler (`cnpg-pooler-rw`) in front of the shared PostgreSQL cluster,
  now step 4 of the documented CloudNativePG install (`make pooler` in
  `middleware/cloudnative-pg/`); it is not part of `helm-apply` (#104, #110).
- `make helm-crds`, run by `make helm-bootstrap`: applies the CRDs every enabled
  chart carries, which helm does not update on upgrade (#115, #119).
- Dashboards: router, prefill and decode replicas of PD services on the health page
  (#27); a video-generation service dashboard with alerts (#100).
- An end-to-end test of the stack on kind, run on every pull request, with and
  without kube-proxy (#30).

New in the components. Versions in this list are the components' own (image)
versions; the table under Changed lists the chart versions `environments/default.yaml`
pins, which differ for llmscaleoperator, bodylog-exporter and llm-slo-decision-gen:

- **autoconfig 0.5.2** (from 0.4.0): `ModelFleet`, with a per-member kill switch
  and an even split when no traffic policy is set; `APIConsumer`, one object per
  caller, so adding or rotating a key is not a release; per-caller model bindings,
  so two callers can reach different fleets under one model name; a per-route
  request body limit (`max_body_size`).
- **console 0.3.3** (from 0.1.2): a plugin architecture, through which Model Files
  and Model Serving are installed; an inference creation wizard and an operations
  home page; deploying with GPU placement, per-role resources, tolerations picked
  from node taints, site profile presets, an image section and a YAML override
  editor; configuring generation recovery at deploy time; PD autoscaling in the
  site profile, with the prefill/decode decision shown; self-service fleet-scoped
  API keys; browsing and deploying from catalog schema v1 and v2, and editing a
  writable catalog.
- **swiss 0.7.5** (from 0.6.3): LLMService as a deployment backend beside helm
  (`applyWith`); catalog schema v2 and `/api/v2/compose`, with a variant's required
  inputs answered from the site profile and recorded on the release; GPU resource
  and node affinity derived from the variant, GPU aliases in the site profile and a
  GPU inventory check; PD autoscaling driven by decision-gen; video-generation
  releases; named value presets in the site profile; a chart catalog server, and
  an API for editing a writable model catalog.
- **llmscaleoperator 0.5.2** (from 0.4.0): the `LLMService` v1alpha1 API and
  controller, with staged deletion; `LLMScaler` status with `observedGeneration`,
  `lastScaleTime` and HPA-style conditions, and a timeout on deferred scaling.
- **llm-slo-decision-gen 0.9.0** and **slo-api 0.3.0**: traffic splits for
  ModelFleets; scaling of PD engines from `pdengine` SLO requirements; a surge step
  for job queues far above their depth limit, with `JobSLORequirement` served by
  slo-api.
- **openresty 0.1.28** (from 0.1.20): adaptive concurrency holds its value while
  traffic is idle and recovers to its initial value after an overload; a per-route
  request body limit; `/_route_opts`, listing the options a route can set.
- **bodylog 0.1.19** and **bodylog-exporter 0.2.15**: the listener deletes the
  oldest data when the disk is too full, and records the model the client asked
  for (`req_model`); the exporter adds generation-only metrics, replica gauges by
  PD role and a count of responses that end without a finish reason.
- **sglang chart 1.0.1** (from 0.8.2) and **vllm chart 0.9.13** (from 0.6.2):
  `model.gpuResource` for accelerators other than NVIDIA; data-parallel multi-node
  serving (`lws.mode: dp`); local and storage-backed KV cache offload; a host-level
  compile cache for vLLM; support for SGLang 1.0.
- Carried by the engine charts:
  - **hang-watcher** (from 0.1.22; 0.1.29 in the sglang chart, 0.1.27 in the vllm
    chart): `GET /engine`, reporting which engine instance is running and since
    when; a warm-up grace period after readiness (`warmup_sec`); fewer false hang
    verdicts on vLLM prefill and long sglang requests, with defaults retuned from
    measurements. In the sglang chart, an engine unreachable for longer than
    `hangWatcher.config.goneSec` (default 1800 s) counts as gone rather than hung,
    so a long model load is no longer killed in a loop.
  - **continuation_gateway 0.2.8**, new as an opt-in subchart of the engine
    charts (`continuationGateway.enabled`, off by default): it resumes a
    streamed completion once if the engine stalls or drops mid-stream. Its
    policies cover verified model and engine combinations including Kimi-K3
    on vLLM, DeepSeek-V4, Qwen3.6 and Ascend 910B4.
  - **cache-aware router 0.6.6** (from v0.6.4): published for linux/arm64.
  - The sglang PD router runs on [smg](https://github.com/lightseekorg/smg) 1.14.0.
- Published for linux/arm64: openresty, bodylog, bodylog-exporter, autoconfig and
  the cache-aware router, so the stack installs on arm64 nodes. The engine
  sidecar hang-watcher is arm64-clean from 0.1.28: the sglang chart carries
  0.1.29, but the vllm chart still carries 0.1.27, whose arm64 image holds an
  amd64 binary -- on arm64 nodes, set `hangWatcher.image.tag: 0.1.29` for vllm
  releases.
- Upstream: [lws v0.11.1](https://github.com/kubernetes-sigs/lws/releases/tag/v0.11.1)
  (from v0.9.0; its chart adds CRDs, see the upgrade guide), and
  [higress-core 2.2.6](https://github.com/alibaba/higress/releases).

### Changed

- Component chart versions, pinned in `environments/default.yaml`:

  | Component | 0.1.0 | 0.2.0 |
  |---|---|---|
  | autoconfig | 0.4.0 | 0.5.2 |
  | bodylog | 0.1.13 | 0.1.19 |
  | bodylog-exporter (app 0.2.7 → 0.2.15) | 0.3.1 | 0.3.8 |
  | bodylog-victorialogs | 0.1.0 | 0.1.1 |
  | console | 0.1.2 | 0.3.3 |
  | llmscaleoperator (app 0.4.0 → 0.5.2) | 0.3.0 | 0.5.2 |
  | llm-slo chart (decision-gen 0.1.0 → 0.9.0) | 0.3.1 | 0.5.0 |
  | llm-slo-api | 0.2.0 | 0.3.0 |
  | lws | v0.9.0 | v0.11.1 |
  | openresty | 0.1.20 | 0.1.28 |
  | sglang chart | 0.8.2 | 1.0.1 |
  | swiss | 0.6.3 | 0.7.5 |
  | vllm chart | 0.6.2 | 0.9.13 |
  | console-inference-fleets | – | 0.3.5 |
  | model-store | – | 0.3.1 |
  | higress-core | – | 2.2.6 |
  | higress-llm | – | 0.1.4 |
  | Higress plugins: ai-backend-router, ai-stream-guard, model-binding | – | 1.0.1, 1.0.1, 0.1.0 |
  | catalog-mirror | – | 0.2.0 (off by default) |

  Every other component is unchanged.
- `swiss.modelPathTemplate` defaults to `/mnt/disk0/models/{{org}}/{{name}}`
  (was `{{name}}`) and must be set (#106).
- Higress is on by default and needs `registryMode: upstream`; an
  offline environment must set `enabled.higress: false` or the render fails (#90).
- **BREAKING:** console 0.3, autoconfig 0.5 and lws v0.11 add CRDs, so an upgrade
  needs `make helm-bootstrap ENV=<env>` first (#115, #119).
- swissd keeps its database (audit log and plan history) on an emptyDir by
  default, so it is lost when the pod is replaced; set `persistence.enabled: true`
  in `console/swiss-overrides.yaml.gotmpl` to keep it (#29).
- `make helm-bootstrap` takes `ENV`, since it now resolves charts through helmfile (#119).
- `make helm-diff` skips releases not yet installed, as `make helm-apply` does, so it
  runs on a cluster where a release needs a CRD another one creates (#114, #119).
- swissd uses a cluster-wide ClusterRole by default (`swiss.rbacScope: cluster`);
  `namespaced` remains available (#31).
- The console publishes model routes by default, and can read the route ConfigMap (#112).
- Pinned releases are the multi-arch (amd64 and arm64) ones (#32).
- The Cilium Gateway lets a stream sit idle for an hour instead of five minutes, so a
  long non-streaming generation is no longer cut off with a 504 (#102).
- PostgreSQL is sized for 500 connections: `max_connections` 500, 16Gi memory,
  `shared_buffers` 4GB (#104, #109).
- The bodylog-exporter ServiceMonitor follows `enabled.kubePrometheusStack` (#47).
- The offline bundle pulls charts only for releases the environment installs (#77).
- openresty: adaptive concurrency holds its value when idle, and cross-tier
  fallback is on, by default; the request body ceiling is 200 MiB (was 100 MiB).
- sglang and vllm charts: PD releases roll out atomically (tear down, then
  redeploy) by default; `scaler.maxReplicas` defaults to 1000 (was 5).
- Docs: `enabled.<component>: false` uninstalls a component, now said where the
  value is copied, with an inventory procedure for an existing cluster (#116, #119);
  `routeAuth.secretRef` is written as `namespace/name` (#113); how to open the
  console after installing (#45).

### Fixed

- Under `registryMode: rewrite`, the Ascend device plugin image was still pulled
  from Docker Hub (#78).
- Dashboards: duplicate-labelset errors with colocated prefill/decode releases (#25);
  router replica counts (#48, #53); dead services in the service picker (#58).
- The replica alerts fired for every role instead of the router's (#49).
- openresty records time to first token when the first token arrives, not when the
  request ends.
- sglang and vllm charts: the PD router follows replica changes without a rollout
  and without keeping dead upstreams, and restarts its replicas one at a time
  with preStop eviction.
- llm-slo-decision-gen never decides outside an SLO requirement's bounds, and holds
  every service while the request log is stale.

## [0.1.0] - 2026-10-15

First release. See the [release notes](https://github.com/modelsphere/modelsphere/releases/tag/v0.1.0).

[Unreleased]: https://github.com/modelsphere/modelsphere/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/modelsphere/modelsphere/releases/tag/v0.2.0
[0.1.0]: https://github.com/modelsphere/modelsphere/releases/tag/v0.1.0
