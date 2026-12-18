# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
The version of the tree is in [`VERSION`](VERSION); releases are tagged `vX.Y.Z`.

## [Unreleased]

## [0.2.0] - 2026-12-18

Upgrading from 0.1.0 needs a few steps before `make helm-apply`; see
[docs/upgrading.md](https://github.com/modelsphere/modelsphere/blob/v0.2.0/docs/upgrading.md). Changes marked **BREAKING** are the ones
that need them.

### Added

- Higress as an OpenAI-compatible entry in front of openresty: one `/v1` endpoint,
  the model picked from the request body, per-caller keys, on by default (#90).
- Model Files and Model Serving in the console, installed as the `model-store` and
  `inference-fleets` releases (#106).
- A deployment path for the stack on plain Docker hosts, without Kubernetes (#73).
- arm64 offline bundles, and deploying from the console with no access to GitHub
  (model catalog and engine charts served from the bundle) (#77).
- A PgBouncer Pooler (`cnpg-pooler-rw`) in front of the shared PostgreSQL cluster,
  installed by default (#104, #110).
- `make helm-crds`, run by `make helm-bootstrap`: applies the CRDs every enabled
  chart carries, which helm does not update on upgrade (#115, #119).
- Dashboards: router, prefill and decode replicas of PD services on the health page
  (#27); a video-generation service dashboard with alerts (#100).
- An end-to-end test of the stack on kind, run on every pull request, with and
  without kube-proxy (#30).

### Changed

- Component versions, pinned in `environments/default.yaml`:

  | Component | 0.1.0 | 0.2.0 |
  |---|---|---|
  | autoconfig | 0.4.0 | 0.5.2 |
  | bodylog | 0.1.13 | 0.1.19 |
  | bodylog-exporter | 0.3.1 | 0.3.8 |
  | bodylog-victorialogs | 0.1.0 | 0.1.1 |
  | console | 0.1.2 | 0.3.3 |
  | llmscaleoperator | 0.3.0 | 0.5.2 |
  | llm-slo-decision-gen | 0.3.1 | 0.5.0 |
  | llm-slo-api | 0.2.0 | 0.3.0 |
  | lws | v0.9.0 | v0.11.1 |
  | openresty | 0.1.20 | 0.1.28 |
  | sglang chart | 0.8.2 | 1.0.0 |
  | swiss | 0.6.3 | 0.7.5 |
  | vllm chart | 0.6.2 | 0.9.12 |
  | console-inference-fleets | – | 0.3.5 |
  | model-store | – | 0.3.1 |
  | higress-core | – | 2.2.6 |
  | higress-llm | – | 0.1.4 |
  | Higress plugins: ai-backend-router, ai-stream-guard, model-binding | – | 1.0.1, 1.0.1, 0.1.0 |
  | catalog-mirror | – | 0.2.0 (off by default) |

  Every other component is unchanged.
- **BREAKING:** `swiss.modelPathTemplate` defaults to `/mnt/disk0/models/{{org}}/{{name}}`
  (was `{{name}}`) and must be set (#106).
- **BREAKING:** Higress is on by default and needs `registryMode: upstream`; an
  offline environment must set `enabled.higress: false` or the render fails (#90).
- **BREAKING:** console 0.3, autoconfig 0.5 and lws v0.11 add CRDs, so an upgrade
  needs `make helm-bootstrap ENV=<env>` first (#115, #119).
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

## [0.1.0] - 2026-10-15

First release. See the [release notes](https://github.com/modelsphere/modelsphere/releases/tag/v0.1.0).

[Unreleased]: https://github.com/modelsphere/modelsphere/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/modelsphere/modelsphere/releases/tag/v0.2.0
[0.1.0]: https://github.com/modelsphere/modelsphere/releases/tag/v0.1.0
