# Higress: an OpenAI-compatible entry in front of openresty

Higress is the entry clients call: an OpenAI-compatible API at `/v1/...`, with
the model in the request body. Higress

1. reads `model` from the body (`model-router`) and picks that model's route;
2. authenticates the caller's API key and checks the model's allow list (`key-auth`);
3. records tokens per route, model and caller (`ai-statistics`);
4. replaces the caller's key with the one openresty accepts (`ai-proxy`), so
   openresty keeps a single key while callers each have their own;
5. picks one of the model's backends (openresty routes) by tier and weight and
   forwards under its prefix, moving on to the next tier when it answers
   429/502/503/504 (`ai-backend-router`);
6. cuts a streamed answer stuck in a repetition loop (`ai-stream-guard`,
   `finish_reason: content_filter`; on by default, a fleet opts out with
   `spec.gateway.streamGuard.disabled: true`, detectors in `higress.streamGuard`).

```
client POST /v1/chat/completions {"model":"qwen-trial",...}
  -> model-router   x-higress-llm-model: qwen-trial
  -> Ingress llm-fleet-qwen-trial (matches that header)
  -> key-auth -> ai-statistics -> ai-proxy -> ai-backend-router
  -> openresty:8080 /qwen-trial/v1/chat/completions -> engine
```

It is on by default (`enabled.higress`; set it to `false` in an offline
environment, see below). Two releases: `higress` (the
`higress-core` chart: gateway and controller, no console) and `higress-llm`
(`modelsphere/higress-llm` from
[helm-charts](https://github.com/modelsphere/helm-charts/tree/main/charts/higress-llm):
the six plugins, the spill EnvoyFilter and one that strips gateway-only
headers (`x-mse-consumer`, the routing headers) from every request, with their gateway-wide settings
only).

**Models are not configured here.** Each model clients can ask for is a
`ModelFleet` (`routing.modelsphere.dev/v1alpha1`): one or more members, each a
ModelRoute (one per kind of hardware), under one model name. autoconfig renders
a fleet into the Ingress `llm-fleet-<name>` and one rule in each of key-auth,
ai-statistics, ai-proxy and ai-backend-router. A model on a single kind of
hardware is a fleet with one member. The chart writes no per-route rule because
a WasmPlugin's `matchRules` is replaced as a whole on every write: if the chart
owned any rule, each `helm upgrade` would drop the ones autoconfig wrote.

## Settings

It is on in `environments/default.yaml`. In your environment file you only set
what differs.

**Reaching it.** The gateway Service is `ClusterIP`: clients come in through
the cluster's Gateway at `https://<host>/v1`. After the Gateway's own objects
([install step 7](install.md#7-gateway-objects)), set the hostname in
`gateway-api/higress/httproute-higress.yaml` to the openresty route's and apply
`kubectl apply -f gateway-api/higress/`. It is a directory of its own so that a
cluster without Higress (an offline one) applies `gateway-api/openresty/` as
before. The Gateway's own stream idle timeout (cilium-operator's
`proxy-stream-idle-timeout-seconds`, 300 s by default) also bounds a request
through Higress: raise it to at least `idleTimeoutSeconds`, or a non-streaming
answer longer than that is cut by the Gateway. A cluster without a Gateway sets
`higress.gateway.serviceType: NodePort` (optionally `httpNodePort`).

To leave it out, set `enabled.higress: false`. An offline environment
(`registryMode: mirror` or `rewrite`) has to: the gateway fetches its wasm
plugins from the `higress.plugins.*` URLs itself, which neither the bundle nor
a node mirror covers, so the helmfile refuses it there.

Then `make helm-apply ENV=<env>`, or

```bash
helmfile -e <env> -l name=higress -l name=autoconfig -l name=higress-llm apply
```

(select autoconfig too, since a release outside the selection is not ordered),
then create an APIConsumer per caller and a ModelFleet per model.

**Callers are not configured here either.** Each is an `APIConsumer`
(`routing.modelsphere.dev/v1alpha1`) whose keys are the values of a Secret in its
namespace; autoconfig writes every APIConsumer into key-auth's consumer list.
Adding a tenant or rotating a key (add the new value to the Secret, remove the
old one once the caller has moved) needs no release:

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

Clients send the key as `Authorization: Bearer <key>`. The keys end up in plain
text in the key-auth WasmPlugin (its config is pushed to the data plane as is).
Which consumers may call a model is the fleet's `spec.gateway.authConsumers` (a
fleet naming a consumer that key-auth does not define is not published; see
`globalAuth` below); openresty's key is the Secret named by
`spec.gateway.upstreamAuthSecretRef`, so it is not in any values file. A fleet's
`spec.gateway.namespace` must be the namespace of this release
(`namespaces.higress`): autoconfig looks for the plugins there, and a fleet
whose plugins it cannot find is not synced.

This needs an autoconfig release with the ModelFleet and APIConsumer
controllers, and their CRDs applied by hand on an existing cluster
(`helm upgrade` does not update a chart's `crds/`). Apply them before upgrading
autoconfig: autoconfig looks for the CRDs when it starts, so CRDs applied after
it is running need `kubectl rollout restart` of its deployment.

**key-auth's consumer list belongs to autoconfig.** The chart renders key-auth
without it: the list has a single owner under server-side apply, and a value
from the chart would be written over autoconfig's on every upgrade. key-auth
refuses a config without the list and fails closed, for the whole gateway, so
autoconfig adds an empty one when it is missing. This needs autoconfig 0.5.0 or
later (the helmfile refuses an older `versions.autoconfig`): an earlier release
never adds the list, and the gateway stays closed. The helmfile installs
`higress-llm` after both `higress` (which brings the WasmPlugin CRD) and
autoconfig; autoconfig itself does not wait for `higress`. Until autoconfig adds
the list, key-auth rejects every request on the gateway. With the CRD already there autoconfig sees key-auth appear and adds
the list: measured about 5 s for the first key-auth after autoconfig starts (its
watch is set up on that first event) and about 0.3 s after that. An autoconfig
started before Higress picks key-auth up on its next periodic pass instead,
without a restart. Each key may belong to one consumer only: key-auth rejects
the whole config on a duplicate credential.

Check it:

```bash
curl https://<gateway host>/v1/chat/completions \
  -H 'Authorization: Bearer sk-tenant-a' -H 'Content-Type: application/json' \
  -d '{"model":"qwen-trial","messages":[{"role":"user","content":"hi"}],"max_tokens":32}'
```

A caller not on the model's allow list gets 403, a missing or unknown key 401,
both from key-auth with an empty body. To see which layer answered, use the
gateway's access log (`route_name`, `response_code_details`), not the body.

## Spilling to the next tier

When a member answers 429, 502, 503 or 504, ai-backend-router marks the
response and an EnvoyFilter (`ai-backend-router-spill`) replays the original
request, which then skips the tier it already tried, invisibly to the client.
It is on by default (`higress.backendRouter.spill`). What that costs:

- every pass runs the whole filter chain again: authentication, `ai-proxy`,
  `ai-statistics`; a request-count rate limit counts a spilled request twice;
- only errors before the first response byte move on; a stream that breaks
  midway reaches the client;
- request bodies are buffered for the replay, up to
  `backendRouter.maxRequestBodyBytes` (16 MiB; larger requests get 413), on
  **every route of the gateway**, not only fleet routes. The chart refuses a
  limit below the router's own (16 MiB). `spill: false` drops the buffer and the
  replay; a member's 429/5xx then reaches the client;
- a spilled request writes one access-log line per pass with the same
  `x-request-id`; for billing keep the line whose `response_code_details`
  does not start with `internal_redirect:`.

## Things to know

- **Only `registryMode: upstream`.** The gateway pods fetch the wasm plugins
  themselves (`higress.plugins.*`), which neither the offline bundle nor a node
  registry mirror covers; the helmfile refuses the other modes. One plugin URL
  the gateway cannot fetch stalls configuration updates for every plugin on it,
  so check a new URL on a test cluster first. All six plugins are always
  deployed, `ai-backend-router` included, so its image must be reachable from
  the gateway pods even before any fleet exists.
- **Where the plugins come from.** The four upstream plugins from Higress's own
  registry. `ai-backend-router` and `ai-stream-guard` are ours and follow
  `registry`, like every other image of ours: `registry: 4pdosc` takes them from
  Docker Hub, `registry: modelsphere.tencentcloudcr.com/4pdosc` from the TCR
  mirror in mainland China (same tags, same digests). Their tags are
  `versions.higressAiBackendRouter` / `versions.higressAiStreamGuard`; a URL in
  `higress.plugins.*` overrides both.
- **No console.** The umbrella `higress` chart always installs it, and the
  console creates a `key-auth.internal` plugin and an Ingress `default` that
  serves its page on `/` of the data-plane port, and resets key-auth's
  `global_auth` when a consumer is saved. Everything here is declared in git.
- **Long requests.** Downstream idle timeout 3600s, rollouts with
  `maxUnavailable: 0`, `EXIT_ON_ZERO_ACTIVE_CONNECTIONS`, and a 3600s
  `terminationGracePeriodSeconds` set by the release's postsync hook (the
  chart has no value for it): a gateway rollout does not cut streams in flight.
  The hook changes the pod template, so right after the first install the
  gateway rolls once more (one pod at a time, as above).
- **`globalAuth`.** `false`, and autoconfig relies on it: it writes a key-auth
  rule for every fleet, so each fleet is checked anyway. `authConsumers` names
  who may call; left out or empty, it renders `allow: []` and every caller gets
  403. `["*"]` writes no rule, and only that makes a fleet public. A fleet
  naming a consumer that key-auth does not define is not published: its
  `GatewaySynced` condition is `False` (`ResolveError`) and names the unknown
  consumers, so a typo never becomes a route that answers 403 to everyone. A
  fleet that was already published keeps serving its last good rules.
- **Metrics are per gateway pod.** `ai-statistics` counters live in each pod's
  memory: aggregate with `sum by (...) (increase(...))`. For billing use the
  per-request `ai_log` in the access log.
- **Repetition cuts (`ai-stream-guard`).** On by default on every fleet route
  (`spec.gateway.streamGuard.disabled: true` opts a fleet out; detectors in
  `higress.streamGuard`, picked up by autoconfig within a resync, at most 30 s). The
  client gets `finish_reason: content_filter` and `[DONE]` with no usage chunk;
  `/v1/messages` clients get `stop_reason: "content_filter"` and a `message_delta`
  without `usage`, which the Anthropic TypeScript SDK reports as an error. **A cut
  stream is not billed:** neither `ai_log` nor the bodylog has its tokens (the usage
  chunk never arrives), and the bodylog has no `finish_reason` and no marker for it.
  Find cuts in `ai_log` (`stream_guard_action: cut`) or in the gateway's
  `ai-stream-guard: cut stream` warn line. The plugin is `FAIL_OPEN`: if it cannot load
  (look for `ai-stream-guard ... failed to load` in the gateway log), streams pass uncut
  and nothing else shows it.
- **Unknown models.** A request whose `model` matches no Ingress falls through
  to whatever else the gateway routes; with nothing else, it gets 404.
