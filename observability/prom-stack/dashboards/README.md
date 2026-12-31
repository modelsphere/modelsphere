Grafana dashboards (LLM inference observability)
---

The K8s / Node / etcd dashboards that come with kube-prometheus-stack are loaded
by the chart as ConfigMaps and are not here. What is here are the LLM inference
stack's own dashboards; every panel reads the in-cluster Prometheus
(bodylog-exporter, the engines' ServiceMonitors, DCGM, cache-sim).

> Moved here from the llm-monitor repository (`grafana/`) on 2026-09-15. This is
> the one authoritative source. llm-monitor keeps the scripts that operate on or
> check a cluster (`promq.sh`, `check_legends.py`, `check_table.py`, copying a
> dashboard, folder alignment, data checks), and those scripts read the JSON in
> this directory.

| File | What it is |
|---|---|
| `build_dash.py` | **The authoritative source.** Generates a dashboard's POST body (`{"dashboard":{...},"overwrite":true}`) on stdout; arguments pick which |
| `llm-health-dashboard.json` | snapshot of `build_dash.py health`, uid `llm-health` -- service health overview, the landing page for a cluster |
| `llm-obs-dashboard.json` | snapshot of `build_dash.py main`, uid `llm-obs-bodylog` -- LLM inference performance |
| `llm-gpu-dashboard.json` | snapshot of `build_dash.py gpu`, uid `llm-gpu` -- GPU hardware |
| `h3-dashboard.json` | snapshot of `build_dash.py h3`, uid `h3-video` -- H3 video generation, only for clusters running minimax-h3 |
| `phanmovie-m1-dashboard.json` | snapshot of `build_dash.py phanmovie-m1`, uid `phanmovie-m1-video` -- Phanmovie M1 jobs, pools, executor GPUs and health |
| `mooncake-l3-dashboard.json` | snapshot of `build_dash.py mooncake-l3`, uid `mooncake-l3` -- the Mooncake L3 KV-offload store, only for clusters that run one; pairs with `alerts/mooncake-l3.yaml` |

Every dashboard hard-codes its datasource to uid `prometheus`
(kube-prometheus-stack's default datasource), so a cluster importing them must
have that uid.

## The two main dashboards

- **`main`** (uid `llm-obs-bodylog`) -- performance per `$service`, rate limiting
  and 429s, engine state. **For looking into one service.**
- **`health`** (uid `llm-health`) -- **health of every service at once**: one
  table, a row per service (ready / desired / actual replicas, QPS, error rate,
  TTFT p95, output tok/s), plus component health and replica-count graphs.
  **For seeing the whole cluster in one glance.**
  - **The three replica columns are not redundant.** `desired` is the workload's
    `spec.replicas` (the exporter walks ownerRefs up to the top: for LWS it takes
    the LWS itself, not the StatefulSet that a surge has inflated); `actual` is
    every endpoint in the EndpointSlice; `ready` is `conditions.ready`.
    **Degraded means `ready < desired`** -- during a rolling update `actual`
    exceeds `desired` by maxSurge, and using it as the denominator reports a
    fully-staffed service as degraded (measured on kimi, 2026-08-27: ready 2 /
    actual 3 / desired 2).
  - Where `bodylog_service_replicas_desired` is missing (bare pods, or the
    exporter lacking RBAC) the expression `or`s back to `actual`, degrading to
    the old definition rather than blanking the row.

## Where the data comes from (all of it via Prometheus)

- **bodylog exporter** (job `bodylog`): QPS, error rate, TTFT, throughput,
  per-request tok/s, replica counts, 429s, labelled with `service` (=
  ModelRoute's discovery.service, with the LWS `-leader` stripped), `route`,
  `backend`, `model`.
- **the engines** (sglang / vllm, job = their own Service name): KV,
  num_running, num_queue, cache hits. Needs a ServiceMonitor on the engine side.
- **DCGM** (job `nvidia-dcgm-exporter`): GPU temperature, memory, utilisation,
  throttling.
- **cache-sim exporter**: cache hit rate, actual against theoretical maximum
  (`cachesim_*`, with `calib` distinguishing the definition's version). These
  panels are empty on a cluster with no cache-sim.

## Changing a dashboard

Edit `build_dash.py`. **Do not edit in the Grafana UI** -- since the move to
ConfigMaps the UI cannot save anyway. To try something in the UI first, "Save
as" a copy, work on that, then make the same change in `build_dash.py` and
delete the copy.

```bash
cd observability/prom-stack
# 1. edit dashboards/build_dash.py
make dashboards-gen     # 2. regenerate the JSON (= python3 ./dashboards/build_dash.py, all five by default)
# 3. check it (optional; the tools live in llm-monitor's grafana/, see below)
# 4. commit build_dash.py and the JSON together, and merge to master
make dashboards-diff    # 5. on each cluster's jump host: which CMs would change
make dashboards         #    apply -- live in about 5 seconds
```

`build_dash.py`:

- `python3 build_dash.py` -- generate all five JSON files next to the script;
- `python3 build_dash.py health gpu` -- only the ones named (`main`, `health`,
  `gpu`, `h3`, `phanmovie-m1`; an unknown name is an error);
- `python3 build_dash.py --stdout main` -- print the Grafana API POST body
  (`{"dashboard":…,"overwrite":true}`) and write no file, for a cluster still
  importing through the API rather than through ConfigMaps.

Before changing anything, pull the live dashboard once and compare it with the
script's output, to be sure nobody edited it in the UI. If someone did, fold
that into the script first.

The checking tools are in llm-monitor's `grafana/`: verify a new or changed
panel's PromQL with `promq.sh`, then after regenerating the snapshots run
`check_legends.py` (point `DASH_DIR` at this directory), and for a table panel
`check_table.py <this directory>/<dashboard>.json <panel keyword>`.

## Deploying to a cluster (ConfigMaps)

`kustomization.yaml` turns each JSON into a ConfigMap
(`monitoring/grafana-dashboard-*`, labelled `grafana_dashboard: "1"`).
kube-prometheus-stack's grafana sidecar watches that label, writes the JSON into
`/tmp/dashboards`, and Grafana's file provisioner loads it -- the same path the
29 dashboards shipped with the chart take, so **no admin password and no calls
to the Grafana API**.

```bash
cd observability/prom-stack
make dashboards-diff   # what would change
make dashboards-dry    # server-side dry run
make dashboards        # kubectl apply --server-side -k ./dashboards/
```

Behaviour, measured 2026-09-15:

- **A ConfigMap change is live in about 5 seconds** -- the sidecar watches, so
  there is no waiting for the provisioner's 30-second scan.
- **The UI cannot save.** The provider sets `allowUiUpdates: false`, and saving
  reports `Cannot save provisioned dashboard`. Change `build_dash.py`,
  regenerate, `make dashboards`. In the UI you can only "Save as" a copy to
  experiment on.
- **A ConfigMap takes over an existing API-imported dashboard of the same uid**
  in about 6 seconds -- no conflict, no duplicate, the uid and its links
  unchanged. So there is nothing to delete before switching over from the old
  API import.
- **Deleting the ConfigMap deletes the dashboard** (the provider sets
  `disableDeletion: false`), including one that had been imported through the
  API. Do not delete these ConfigMaps by hand.
- Use server-side apply: a client-side apply stores the whole ConfigMap again in
  the `last-applied-configuration` annotation, and annotations are capped at
  256KiB in total.
- The dashboards sit at the root (the provider's `folder: ''`, matching
  production), so they need no folder annotation.

Also:

- To make `llm-health` the landing page: `PATCH /api/org/preferences
  {"homeDashboardUID":"llm-health"}`. That is not in a ConfigMap.
- Moving the chart's own dashboards into a `system` folder needs the new API
  (`/apis/dashboard.grafana.app/v1/.../dashboards/<uid>`, changing only
  `metadata.annotations["grafana.app/folder"]`); the old API answers `Cannot
  save provisioned dashboard` for a provisioned dashboard. After a
  kube-prometheus-stack upgrade, any dashboard whose content changed returns to
  the root.
- `h3-dashboard.json` only has data on a cluster running minimax-h3; elsewhere
  that dashboard is empty.
- `phanmovie-m1-dashboard.json` reads the `phanmovie_*` application metrics plus
  kube-state-metrics. Its primary layout follows H3 (`当前状态` / `积压与吞吐` /
  `运行与健康`). The status table's `积压` column counts only `ready` (jobs
  waiting for an Executor, unlike H3's `queued + running`; executing jobs get
  their own column), while the stacked backlog chart still shows
  `ready + execute`. Shared samples are deduplicated with `max` before any
  cross-pool sum. `retained_*` values remain
  in a collapsed row because they are retention-window gauges. The central
  `完成量(每 10 分钟)+ 历史累计` chart uses the persistent per-pool finished
  and submitted Counters: rate lines use the left axis, cumulative lines the
  right. Submitted rate/cumulative lines are blue/purple, successes green,
  failures red, warnings (terminal status `warning`, mostly NSFW W1001
  rejections) yellow. Their history starts at DB migration. The
  `任务量(随所选时间范围)` row has per-pool Instant Stat panels for submitted,
  succeeded, warning and failed jobs, using
  `phanmovie_pool_jobs_{submitted,finished}_total` at both ends of `$__range`.
  The table's `错误24h`/`警告24h` use `phanmovie_pool_completed_24h`:
  a fixed rolling 24h gauge by `finished_at`, independent of the selected range;
  warnings are not counted as errors. A collapsed `补充:错误与警告明细` row adds
  per-code terminal errors (`phanmovie_task_errors_total`, stage/model folded),
  per-model NSFW rejections (`phanmovie_nsfw_rejections_total{code="W1001"}`)
  and an enhancer-link panel pairing attempt errors by pool+model
  (`phanmovie_enhancer_attempt_errors_total`) with fallback outcomes whose
  failed line is red (`phanmovie_enhancer_fallback_total`, legend includes the
  pool name), all from the 0.1.1 persistent Counters; empty charts are normal
  when nothing fires.
  Cumulative counters start at DB migration; 24h history is backfilled only from
  terminal records still retained at that migration. Router cells stay blank
  because it exposes no per-pool application metrics.

## The `service` label has two spellings (read before editing a panel)

| Source | what `service` holds | example |
|---|---|---|
| bodylog exporter / openresty | `<namespace>/<name>` | `kimi/kimi-k25` |
| engines, sglang / vllm (ServiceMonitor) | the k8s **Service name**, with `namespace` as its own label | `kimi-k25-leader` |
| DCGM | **no** service at all -- only `Hostname` plus `exported_namespace` / `exported_pod` | — |

`$service` follows the bodylog spelling, so engine and GPU panels have to
normalise before they filter. Three helpers in the script do that:

- **`eng(sel)`** -- normalise an engine metric: `label_replace` strips
  `-leader`, `label_join` builds `<ns>/<name>`.
- **`flt(expr)`** -- `and on(service) (count by(service)(bodylog_service_replicas{$service,...}))`.
  This filters by `$service` **and drops Service names that no longer exist**:
  historical series that do not normalise onto a live service (say
  `kimi-sglang-sglang-svc`) disappear on their own.
- **`gpu(agg, metric)`** -- returns two targets and lets **`$gpu_scope`** select
  one (`and on() (vector($gpu_scope) == N)`: when it does not match, the right
  side is an empty vector and the whole target vanishes). **It must be `== N`,
  never `== bool N`** -- with `bool` there is always one series, and `and` only
  tests existence, not value, so the switch would stop working.
  - `$gpu_scope=0`, **by service** (the default): DCGM's `exported_namespace` /
    `exported_pod` are renamed to `namespace` / `pod`, `on(namespace,pod)
    group_left(service)` joins `POD2SVC` for the service, and `flt()` filters.
    **Only the cards the selected service occupies are shown.**
  - `$gpu_scope=1`, **whole cluster**: no join and no filter, `by(Hostname)`
    yields every GPU host, idle and non-inference cards included.
  - `POD2SVC` is a **union of two halves**, without which an LWS worker's cards
    cannot be attributed to a service (only the leader is scraped by the
    ServiceMonitor):
    - ① **leader / single pod** -- straight from the engine metrics;
    - ② **LWS worker** -- a worker's **owning StatefulSet is named exactly like
      the leader's pod** (`kimi-k25-0-1` --owner--> StatefulSet `kimi-k25-0` ==
      the leader pod), so `kube_pod_owner{owner_kind="StatefulSet"}` bridges
      back to ① for the service.
    - ⚠️ While a leader is down or Terminating the bridge breaks, and that
      replica's worker cards disappear for a while. The leader has no metrics
      either at that point, so this is expected.
    - ⚠️ Depends on kube-state-metrics' `kube_pod_owner`. This cluster **does
      not export `kube_pod_labels`** (KSM's label allowlist does not include
      them), which is why this goes through owners rather than LWS labels.

The `$service` dropdown is populated from `bodylog_service_replicas` (live
service discovery) rather than `bodylog_requests_total` (a cumulative counter),
so a deleted service leaves the dropdown once it is out of the time window.

## Mooncake L3: gauges take `max`, counters take `sum` (read before editing that page)

The page shows **seven panels in two rows**: "is L3 serving" (scrape targets, which
master holds the index, how many clients and segments are registered) and "is it
hurting requests" (read/write/reject ratios, engine-side token throughput, pool
utilisation, firing alerts). Every other panel -- per-worker water marks, raw
request rates, eviction, oplog, etcd -- is a breakdown you reach for only once one
of those seven moves, so it sits in a collapsed row: one line each, nothing lost,
and the page still fits on one screen. Keep new panels out of the two open rows
unless the metric changes what a request experiences.


Every Mooncake master describes the **same** pool, so the two aggregations are not
interchangeable, and picking the wrong one fails quietly:

| | aggregation | why |
|---|---|---|
| gauges -- capacity, allocated, `master_key_count`, client counts, `segment_*` | `max(... and on(instance) master_key_count > 0)` | `sum()` double-counts a shared quantity. Worse, the **standby reports `segment_*` negated** (measured: `-161061273600` while the leader reports `+161061273600`), so a cross-master sum cancels to roughly zero -- `sum(segment_allocated_bytes)` was measured swinging between `-5.2e11` and `+5.7e11` and ending **negative**, which a panel renders as "the pool has no capacity". The gate also drops the standby's DRAM figure, a flat `0`. |
| counters -- requests, items, evictions, offload, failures | `sum(rate(...))`, **ungated** | Only one master serves at a time, so the other adds `0` at any instant. Measured across a real handover: the standby's `rate(master_evicted_key_count)` peaked at 751/s while it *was* the leader and sat at exactly `0` afterwards, with the sum tracking the live leader throughout. Gating a counter instead would break `rate()` at every handover. |

The same `sum()`-over-a-shared-pool mistake once shipped in `alerts/mooncake-l3.yaml`
and fired `MooncakeCapacityDrop` for 54 minutes on a healthy cluster: a one-minute
leadership overlap let both masters through the gate, `sum` read 2x the real size,
and `max_over_time(...[1h:1m])` then held that doubled baseline for a full hour.

Two more traps on that page, both measured rather than assumed:

- **sglang exports its L3 counters once per TP rank, with identical values** (the
  spread across the 8 ranks of a pod was exactly `0` over 24h). Dedupe with
  `max by (service, pod)` before summing or the throughput reads 8x too high.
- **`storage_prefetch_hit_tokens_total` is not a subset of `prefetched_tokens_total`**
  -- hit was measured *above* prefetched twice (7449 vs 4769, then 10820 vs 7629).
  They are two different counters in sglang; dividing them does not give a hit rate.

Several panels draw lines that **overlap exactly when everything is healthy**
(`put_start` = `put_end` = offload enqueued; all-layer eviction = DRAM-layer
eviction, because nothing evicts separately on disk). That is the signal, not a
missing series -- the panel descriptions say so, keep it that way.

Replay tooling for this page lives outside this repo (it borrows an in-cluster pod to
reach Prometheus, since the kubeconfigs have `exec` but not `port-forward`): it pulls
every `expr` out of the generated JSON, substitutes the Grafana variables and reports
series count and magnitude per target, so a quoting slip surfaces as an error here
instead of as an empty panel in production.

## TTFT: non-streaming requests are subtracted in Grafana for now

The exporter filters TTFT with `if d.Frt > 0`, and its comment assumes a
non-streaming request has `frt=0`. **In reality a non-streaming request's
`first_chunk_t ≈ rt`** -- there is one body chunk, and the response ends when it
arrives -- so `frt` is always > 0 and nothing is filtered out. The TTFT
histogram therefore fills with samples where frt ≈ rt, and the measured **p99
(82.17s) came out above RT p99 (77.36s)**, which is physically impossible.

The way around it, without touching the exporter: bodylog's details jsonl
**writes the `stream` field only for a streaming request** -- for a
non-streaming one the key is absent -- so the exporter's `stream="unknown"` is
exactly the non-streaming set, and **the rt metric carries the `stream` label**.
`ttft(all) - rt(stream="unknown")` thus subtracts the non-streaming part (native
histograms subtract directly). Measured: the difference has 1.6481/s samples
against 1.7000/s actual streaming requests, and p90 drops from 31.98s to 0.34s.

**The subtraction is automatic; there is no switch in the top bar.** Each
service is classified **by nearest anchor**, with no magic threshold: the TTFT
observation count can only sit near one of two anchors -- while the exporter is
broken it equals the total request count, and once fixed it equals the streaming
request count -- so comparing `|ttft-all|` with `|ttft-streaming|` is enough.
(An earlier version used a `ttft > 1.5 x streaming` threshold, which amounts to
requiring non-streaming traffic to exceed 33% before it can tell, and would miss
a service at 20%.) **Once the exporter is fixed, ttft holds only streaming
requests, the test flips on its own and the subtraction stops** -- it cannot
subtract twice. Measured on modelforge: ttft 3.1296 / all 3.1333 / streaming
0.5741 -- nearest "all", so subtract. On kimi all three are 0.0889 (it was
always streaming), so no subtraction, and there the subtraction would be a
no-op anyway.

How exact the subtraction is, measured: `histogram_count(ttft - rt_nonstreaming)`
equals the streaming request count **per service exactly** (deviation
0.0000/s), and the ttft and rt observation populations agree exactly as well
(0.0000/s apart), so there is no "rt has it, ttft does not" over-subtraction.
Over 426 sampled non-streaming records, **83.1% have frt exactly equal to rt**,
and the rest differ by a median of 0.003% relative -- far below the 10% bucket
width of a native histogram, so they cancel within a bucket. Only **0.5% (2 of
426) have frt=0**, which the exporter skips while rt still counts it: the one
source of over-subtraction. The real fix remains to filter by stream in the
exporter, or to add a stream label to the ttft metric.

## Notes

- **A state-timeline panel must set `options.tooltip` explicitly** -- without it
  Grafana 13 shows no tooltip on hover -- and **`mergeValues` must be `False`**:
  with adjacent equal values merged, the tooltip reports **the start of the
  whole run** rather than the time under the cursor (measured: a tooltip saying
  15:24 while the axis started at 15:40).
- **Do not write `$var` in a panel's description or title.** Grafana
  **interpolates** it (`$gpu_scope` renders as `0`, `$service` as an actual
  service name) and the sentence is ruined. Refer to a dropdown by its display
  name instead. Descriptions also render as **markdown**, so **do not start one
  with `>`** -- it becomes a block quote and the `>` of a `>0` disappears.
- The environment-specific constants -- engine job names (`kimi-k25`,
  `fallback-modelforge-01`), the Prometheus datasource uid `prometheus` -- are at
  the top of `build_dash.py` and in individual panel expressions, and have to be
  changed for another environment.
- **The health table's error rate counts 5xx only**, that being server-side
  failure. 4xx is excluded: it mixes 400 (the client sent something bad), 499
  (the client hung up) and 429 (rate limiting), none of which say anything about
  service health. ⚠️ **The exporter exposes only `status_class`, not exact
  codes, so 499 and 429 cannot be excluded individually in PromQL** -- doing
  that needs a change to `statusClass()` in llm-openresty's
  `bodylog-exporter-go/metrics.go`.
- Counting only 5xx, the numerator can be an empty vector (a service with no
  5xx at all), so it needs an `or (0 * <the total>)` fallback; otherwise that
  table cell is blank instead of 0%.
- The `service` variable's regex `/(.*?)(?:-leader)?$/` folds the LWS `-leader`
  away. `unknown` is a request the exporter could not attribute to a ModelRoute
  (a 4xx with no backend, a non-ModelRoute backend, or the timing window before
  a pod is indexed).
- Layout relies on `_y[0] += 8` for a manual line break. Forget one and panels
  overlap at the same y; Grafana pushes them apart when saving, and the snapshot
  then disagrees with the live gridPos (fixed once, 2026-09-14).
