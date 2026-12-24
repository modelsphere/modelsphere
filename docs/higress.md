# Higress: an OpenAI-compatible entry in front of openresty

Higress is the entry clients call. It serves an OpenAI-compatible API at
`/v1/...`, with the model named in the request body, and for every request it:

1. reads `model` from the body and picks that model's route (`model-router`);
2. checks the caller's API key and the model's allow list (`key-auth`);
3. for a caller with model bindings, resolves the name it sent to the bound
   model (`model-binding`);
4. records tokens per route, model and caller (`ai-statistics`);
5. swaps the caller's key for openresty's (`ai-proxy`), so each caller has its
   own key while openresty keeps a single one;
6. picks one of the model's backends (openresty routes) by tier and weight, and
   moves on to the next tier when a backend answers 429/502/503/504
   (`ai-backend-router`);
7. cuts a streamed answer stuck in a repetition loop (`ai-stream-guard`).

```
client POST /v1/chat/completions {"model":"qwen-trial",...}
  -> model-router   x-higress-llm-model: qwen-trial
  -> Ingress llm-fleet-qwen-trial (matches that header)
  -> key-auth -> model-binding -> ai-statistics -> ai-proxy -> ai-backend-router
  -> openresty:8080 /qwen-trial/v1/chat/completions -> engine
```

It comes as two releases:

- **`higress`**: the upstream `higress-core` chart (gateway and controller, no
  console).
- **`higress-llm`**: `modelsphere/higress-llm` from
  [helm-charts](https://github.com/modelsphere/helm-charts/tree/main/charts/higress-llm).
  It holds the seven plugins with their gateway-wide settings, the spill
  EnvoyFilter, and an EnvoyFilter that strips gateway-only headers
  (`x-mse-consumer` and the routing headers) from every incoming request.

Neither release configures models or callers. Both are Kubernetes objects that
autoconfig turns into gateway config:

- each model is a `ModelFleet`: one model name over one or more members, each a
  ModelRoute on one kind of hardware. autoconfig renders it into the Ingress
  `llm-fleet-<name>` and one rule in each of key-auth, ai-statistics, ai-proxy
  and ai-backend-router;
- each caller is an `APIConsumer`, which autoconfig writes into key-auth's
  consumer list.

The chart stays out of both on purpose. A WasmPlugin's `matchRules`, and
key-auth's consumer list, are replaced as a whole on every server-side apply,
so anything the chart rendered there would wipe autoconfig's entries on every
`helm upgrade`.

## Install

Higress is on by default (`enabled.higress` in `environments/default.yaml`);
your environment file only needs what differs. Apply it with
`make helm-apply ENV=<env>`, or just these releases:

```bash
helmfile -e <env> -l name=higress -l name=autoconfig -l name=higress-llm apply
```

Select autoconfig as well: helmfile only orders releases inside the selection.

**Offline clusters turn it off.** With `registryMode: mirror` or `rewrite`, set
`enabled.higress: false`; the helmfile refuses the combination. The gateway
fetches its wasm plugins itself, and neither the offline bundle nor a node
mirror covers that.

**Clients reach it through the cluster's Gateway.** The gateway Service is
`ClusterIP`, and clients call `https://<host>/v1`. After the Gateway's own
objects ([install step 7](install.md#7-gateway-objects)), set the hostname in
`gateway-api/higress/httproute-higress.yaml` to the one in the openresty route,
then:

```bash
kubectl apply -f gateway-api/higress/
```

These manifests sit in their own directory so that a cluster without Higress
applies `gateway-api/openresty/` exactly as before. A cluster without a Gateway
sets `higress.gateway.serviceType: NodePort` (and optionally `httpNodePort`).

The Gateway has its own stream idle timeout, and it applies to requests
through Higress too: cilium-operator's `proxy-stream-idle-timeout-seconds`.
The Cilium this repository installs sets it to 3600 s (Cilium's own default is
300 s). A Gateway installed some other way needs it at least as long as
`idleTimeoutSeconds`, or it cuts a non-streaming answer that takes longer.

**autoconfig.** Higress needs autoconfig 0.5.0 or later, with the ModelFleet
and APIConsumer controllers; the helmfile refuses an older
`versions.autoconfig`. On an existing cluster, apply autoconfig's CRDs by hand
before upgrading it, since `helm upgrade` does not update a chart's `crds/`.
autoconfig looks for its CRDs at startup, so if you apply them while it is
running, restart it (`kubectl rollout restart`).

## Callers and models

Add a caller with a Secret holding its keys and an `APIConsumer` pointing at it:

```bash
kubectl -n llm-route create secret generic tenant-a-keys --from-literal=current=sk-tenant-a
kubectl apply -f - <<'YAML'
apiVersion: routing.modelsphere.dev/v1alpha1
kind: APIConsumer
metadata: {name: tenant-a, namespace: llm-route}
spec:
  gateway: {namespace: higress-system}
  credentialsSecretRef: tenant-a-keys
YAML
```

Every value in the Secret is a key. Adding a tenant or rotating a key needs no
release: to rotate, add the new value, and remove the old one once the caller
has moved. Clients send `Authorization: Bearer <key>`. Each key may belong to
one consumer only; key-auth rejects its whole config on a duplicate. The keys
also end up in plain text in the key-auth WasmPlugin, whose config is pushed to
the data plane as is.

**Model bindings.** By default a caller calls each fleet by the fleet's own
`modelName`, on every fleet whose `authConsumers` lists it. `spec.models` binds
names to fleets for one caller instead:

```yaml
spec:
  models:
    - {name: qwen, fleet: qwen-fast}      # this caller's "qwen" is qwen-fast
    - {name: qwen-fast, fleet: qwen-fast} # a fleet's own name, bound as is
```

- With a binding in effect, the caller may call exactly its bound names, and
  `authConsumers` no longer applies to it. A binding needs no entry in the
  fleet's `authConsumers`, so write access to APIConsumer in a namespace grants
  every non-public fleet in it.
- Two callers can bind one name to different fleets, and one fleet can answer
  to different names for different callers.
- A name other than the fleet's own `modelName` is an alias. `model-binding`
  rewrites it to the fleet's name before the request goes upstream.
- autoconfig refuses a binding, and reports why in `status.models`, when the
  fleet is missing, on another gateway or public (`["*"]`), when the name is
  another fleet's `modelName`, or, for an alias, when the gateway lacks the
  key-auth, model-binding or ai-proxy plugin, or the fleet has no upstream key
  (`upstreamAuthSecretRef: none`). If every binding is refused, the caller keeps
  its `authConsumers` grants.
- Removing the last binding returns the caller to its `authConsumers` grants.

On a ModelFleet, the gateway fields are:

- `spec.gateway.authConsumers`: who may call the model. See
  [`globalAuth`](#things-to-know) for empty lists, `["*"]` and unknown names.
- `spec.gateway.upstreamAuthSecretRef`: the Secret holding openresty's key, so
  that key is in no values file.
- `spec.gateway.namespace`: the namespace of this release
  (`namespaces.higress`). autoconfig looks for the plugins there; a fleet whose
  plugins it cannot find is not synced.

**How the consumer list gets written.** The chart renders key-auth without a
consumer list, because that list has a single owner under server-side apply.
key-auth refuses a config without the list and then fails closed for the whole
gateway, so autoconfig adds an empty list as soon as key-auth appears. Releases
before 0.5.0 never do, which is why the helmfile requires 0.5.0.

The helmfile installs `higress-llm` after both `higress` (which brings the
WasmPlugin CRD) and autoconfig; autoconfig itself does not wait for `higress`.
Until autoconfig adds the list, key-auth rejects every request. Measured: about
5 s for the first key-auth after autoconfig starts, about 0.3 s after that. An
autoconfig started before Higress picks key-auth up on its next periodic pass,
without a restart.

## Check it

```bash
curl https://<gateway host>/v1/chat/completions \
  -H 'Authorization: Bearer sk-tenant-a' -H 'Content-Type: application/json' \
  -d '{"model":"qwen-trial","messages":[{"role":"user","content":"hi"}],"max_tokens":32}'
```

A caller not on the model's allow list gets 403, and a missing or unknown key
401, both from key-auth with an empty body. To see which layer answered, read
the gateway's access log (`route_name`, `response_code_details`), not the body.

## Spilling to the next tier

When a member answers 429, 502, 503 or 504, ai-backend-router marks the
response and an EnvoyFilter (`ai-backend-router-spill`) replays the request,
skipping the tier it already tried. The client does not see it. It is on by
default (`higress.backendRouter.spill`), and it costs:

- **A second pass.** Every pass runs the whole filter chain again
  (authentication, `ai-proxy`, `ai-statistics`), so a request-count rate limit
  counts a spilled request twice.
- **Early errors only.** Only errors before the first response byte spill; a
  stream that breaks midway reaches the client.
- **Buffered bodies.** Request bodies are buffered for the replay, up to
  `backendRouter.maxRequestBodyBytes` (16 MiB; larger requests get 413), on
  **every route of the gateway**, not only fleet routes. The chart refuses a
  limit below the router's own 16 MiB.
- **Two log lines.** A spilled request writes one access-log line per pass, with
  the same `x-request-id`. For billing, keep the line whose
  `response_code_details` does not start with `internal_redirect:`.

`spill: false` drops both the buffer and the replay; a member's 429/5xx then
reaches the client.

## Things to know

- **Plugin images.** The four upstream plugins come from Higress's own
  registry. `ai-backend-router`, `ai-stream-guard` and `model-binding` are ours
  and follow `registry` like our other images: `4pdosc` (the default) pulls from
  Docker Hub, `modelsphere.tencentcloudcr.com/4pdosc` from the TCR mirror in
  mainland China (same tags and digests). Their tags are
  `versions.higressAiBackendRouter`, `versions.higressAiStreamGuard` and
  `versions.higressModelBinding`; a URL in `higress.plugins.*` overrides both.
- **An unreachable plugin stalls the gateway.** The gateway pods fetch the
  plugins themselves. If one URL cannot be fetched, configuration stops for
  every plugin, and new gateway pods never become ready. All seven plugins are
  always deployed, so every image must be reachable even before any fleet
  exists. Try a new URL on a test cluster first, and use the mirror on a cluster
  that cannot reach Docker Hub.
- **No console.** The umbrella `higress` chart always installs it, and the
  console creates its own `key-auth.internal` plugin, serves its page on `/` of
  the data-plane port, and resets key-auth's `global_auth` whenever a consumer
  is saved. Here everything is declared in git.
- **Long requests.** The downstream idle timeout is 3600 s. Rollouts use
  `maxUnavailable: 0` and `EXIT_ON_ZERO_ACTIVE_CONNECTIONS`, and a postsync hook
  sets `terminationGracePeriodSeconds` to 3600 s (the chart has no value for
  it), so a gateway rollout does not cut streams in flight. Because the hook
  changes the pod template, the gateway rolls once more right after the first
  install. higress-core keeps the live `higress-config` over its values, so a
  presync hook deletes that ConfigMap when its idle timeout differs, and the
  upgrade writes it again.
- **`globalAuth` stays `false`.** autoconfig relies on it: it writes a key-auth
  rule for every fleet, so every fleet is checked anyway.
  - `authConsumers` left out or empty renders `allow: []`: every caller gets 403.
  - `["*"]` writes no rule, and is the only way to make a fleet public.
  - A name key-auth does not define keeps the fleet from being published: its
    `GatewaySynced` condition turns `False` (`ResolveError`) and lists the
    unknown names, so a typo never becomes a route that answers 403 to
    everyone. A fleet already published keeps serving its last good rules.
- **Metrics are per gateway pod.** `ai-statistics` counters live in each pod's
  memory; aggregate them with `sum by (...) (increase(...))`. For billing, use
  the per-request `ai_log` in the access log.
- **Repetition cuts (`ai-stream-guard`).** On by default on every fleet route.
  A fleet opts out with `spec.gateway.streamGuard.disabled: true`; the detectors
  are in `higress.streamGuard`, and autoconfig picks up a change within 30 s.
  - The client gets `finish_reason: content_filter` and `[DONE]`, with no usage
    chunk. `/v1/messages` clients get `stop_reason: "content_filter"` and a
    `message_delta` without `usage`, which the Anthropic TypeScript SDK reports
    as an error.
  - **A cut stream is not billed.** Neither `ai_log` nor the bodylog has its
    tokens, and the bodylog has no `finish_reason` or other marker for it. Find
    cuts in `ai_log` (`stream_guard_action: cut`) or in the gateway's
    `ai-stream-guard: cut stream` warning.
  - The plugin is `FAIL_OPEN`: if it fails to load (`ai-stream-guard ... failed
    to load` in the gateway log), streams pass uncut and nothing else shows it.
- **Unknown models.** A request whose `model` matches no Ingress falls through
  to whatever else the gateway routes; with nothing else, it gets 404.
