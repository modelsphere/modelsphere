# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
The version of the tree is in [`VERSION`](VERSION); releases are tagged `vX.Y.Z`.

## [Unreleased]

### Added

- **PostgreSQL from helmfile**: `enabled.cloudnativePg` (off by default) installs the
  CloudNativePG operator and backup plugin and creates the shared database when the
  cluster has none. Until now `middleware/cloudnative-pg/` could only be installed by hand.

### Changed

- **`make install` in `middleware/cloudnative-pg/` now installs everything**: besides the
  operator and the backup plugin, it creates the credentials, the database and the PgBouncer
  pooler where they are missing. `cnpg-pooler-rw` is the documented default address for
  applications.

### Fixed

- **Cilium cluster name.** The cilium release refuses an upgrade whose
  `cilium.clusterName` differs from the live `cilium-config`, before hubble-relay
  crash-loops on a certificate for the old name (#117).

## [0.2.0] - 2026-12-19

Upgrading from 0.1.0 needs a few steps before `make helm-apply`; see
[docs/upgrading.md](https://github.com/modelsphere/modelsphere/blob/v0.2.0/docs/upgrading.md).
**BREAKING** marks a change where skipping that step loses data or interrupts
service.

### Added

- **Heterogeneous deployment.** One model served on several kinds of hardware
  (H100, Ascend 910B, RTX 6000D, ...) behind one name and one endpoint: a
  `ModelFleet` joins the per-hardware services, llm-slo-decision-gen sets the
  traffic split between them, and the console's Model Serving page manages them.
- **Higress as the OpenAI-compatible entry**: one `/v1` endpoint, the model picked
  from the request body, per-caller API keys; on by default (#90).
- **Console 0.3**: a plugin architecture, Model Files and Model Serving, an
  inference creation wizard, and deploying catalog variants with GPU placement and
  per-role resources (#106).
- **LLMService**, a declarative API for model deployments (llmscaleoperator 0.5),
  which swiss can deploy through instead of helm.
- **SLO-driven autoscaling of prefill/decode deployments**, decided by
  llm-slo-decision-gen and applied through swiss.
- **Generation recovery in the engine charts**: continuation_gateway as an opt-in
  subchart, resuming a streamed completion when the engine stalls or drops it.
- **KV cache offload and data-parallel multi-node serving** in the sglang and vllm
  charts.
- **arm64**: images for the routing, logging and configuration components, and
  arm64 offline bundles (#32, #77).
- **Air-gapped installs without GitHub**: the model catalog and engine charts are
  served from the offline bundle, so the console can deploy with no internet
  access (#77).
- **A deployment path without Kubernetes**, on plain Docker hosts (#73).
- **PostgreSQL connection pooling**: a PgBouncer Pooler in front of the shared
  cluster, which is sized for 500 connections (#104, #109, #110).

### Changed

- **BREAKING:** console 0.3, autoconfig 0.5 and lws v0.11 add CRDs, which helm
  does not install on upgrade. Run `make helm-bootstrap ENV=<env>` before
  `make helm-apply`; it now applies every enabled chart's CRDs (#119).
- `swiss.modelPathTemplate` defaults to `/mnt/disk0/models/{{org}}/{{name}}` (was
  `{{name}}`) and must be set (#106).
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

### Fixed

- An engine is no longer killed over and over during a long model load: in the
  sglang chart, an engine that is unreachable for longer than
  `hangWatcher.config.goneSec` counts as gone, not hung.
- A non-streaming request through the Cilium Gateway is no longer cut off with a
  504 after five minutes (#102).

## [0.1.0] - 2026-10-15

First release. See the [release notes](https://github.com/modelsphere/modelsphere/releases/tag/v0.1.0).

[Unreleased]: https://github.com/modelsphere/modelsphere/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/modelsphere/modelsphere/releases/tag/v0.2.0
[0.1.0]: https://github.com/modelsphere/modelsphere/releases/tag/v0.1.0
