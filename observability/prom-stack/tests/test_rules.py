#!/usr/bin/env python3
"""Unit-test ../alerts/mooncake-l3.yaml with promtool on synthetic series.

Each scenario is healthy for 1h, then changes; at t=110m the EXACT set of firing
alerts is asserted, so a missed alert fails as loudly as a spurious one. Every
rule must fire in at least one scenario, otherwise the run fails.

Some scenarios also assert the PENDING set, which is the only way to cover a guard
whose condition is shorter than the rule's `for:`: such a guard cannot change
whether the alert fires, so a firing-only assertion passes either way.

  make rules-test                      # from observability/prom-stack
  python3 test_rules.py [promtool] [rules.yaml]

Needs promtool (ships with Prometheus) and PyYAML.
"""
import subprocess, sys, tempfile, pathlib, yaml

_here = pathlib.Path(__file__).resolve().parent
promtool = sys.argv[1] if len(sys.argv) > 1 else "promtool"
rules_file = sys.argv[2] if len(sys.argv) > 2 else str(_here.parent / "alerts" / "mooncake-l3.yaml")
spec = yaml.safe_load(pathlib.Path(rules_file).read_text())["spec"]
ALL = {r["alert"] for g in spec["groups"] for r in g["rules"]}
M, E = 'job="mooncake-master"', 'job="mooncake-etcd"'
GONE = "gone"

def a(m, x=""): return f'{m}{{{M},instance="a"{x}}}'
def b(m, x=""): return f'{m}{{{M},instance="b"{x}}}'
def e(m, i, x=""): return f'{m}{{{E},instance="e{i}"{x}}}'

# value = gauge; ("c", n) = counter growing n per minute
def base(oplog, members=3):
    s = {}
    for i in range(members):
        s[e("up", i)] = 1
        s[e("etcd_server_has_leader", i)] = 1
        s[e("etcd_mvcc_db_total_size_in_bytes", i)] = 8e8
        s[e("etcd_server_quota_backend_bytes", i)] = 16e9
        for le in ("0.01", "0.1", "+Inf"):
            s[e("etcd_disk_wal_fsync_duration_seconds_bucket", i, f',le="{le}"')] = ("c", 600)
    gauges = dict(master_key_count=9880189, master_active_clients=4,
        master_client_liveness_offline_clients=0, master_client_liveness_suspected_clients=0,
        master_allocated_bytes=553e9, master_total_capacity_bytes=644e9,
        master_allocated_file_size_bytes=26.8e12, master_total_file_capacity_bytes=30.7e12)
    counters = dict(master_batch_get_replica_list_items_total=6000,
        master_batch_get_replica_list_failed_items_total=0,
        master_batch_put_start_items_total=6000, master_batch_put_start_failed_items_total=240,
        master_batch_put_start_object_already_exists_total=10,
        master_put_start_alloc_failures_total=230,
        master_batch_put_end_items_total=6000, master_batch_put_end_failed_items_total=0,
        master_attempted_evictions_total=60, master_successful_evictions_total=60,
        # Disk-replica reclaim, counted per BATCH on both counters (the request one
        # increments once per BatchEvictDiskReplica call, the failure one once per
        # batch in which any key failed). Healthy: batches flowing, none failing.
        master_evict_disk_replica_requests_total=600,
        master_evict_disk_replica_failures_total=0,
        # the single-key API family: disjoint from the batch one, exported at 0 by a
        # batch-only deployment (measured). Present here so a rule that reads the wrong
        # family divides by a real 0 instead of by an absent series, which would be empty
        # and silently make the whole term vanish.
        master_get_replica_list_requests_total=0, master_get_replica_list_failures_total=0,
        master_put_start_requests_total=0, master_put_start_failures_total=0,
        master_put_start_object_already_exists_total=0,
        master_put_end_requests_total=0, master_put_end_failures_total=0)
    for f in (a, b):
        on = f is a
        s[f("up")] = 1
        s[f("mooncake_build_info", ',display_version="v1"')] = 1
        for k, v in gauges.items(): s[f(k)] = v if on else 0
        for k, v in counters.items(): s[f(k)] = ("c", v if on else 0)
        s[f("ha_writer_accepting")] = int(oplog and on)
        s[f("ha_standby_state")] = 3 if oplog and not on else 0
        # never updated by Mooncake: always 0, whatever the mode
        for k in ("ha_oplog_last_sequence_id", "ha_pending_mutation_queue_size", "ha_oplog_standby_lag"):
            s[f(k)] = 0
        s[f("ha_writer_durable_sequence")] = 1000000 if oplog and on else 0
        s[f("ha_oplog_applied_sequence_id")] = 999990 if oplog and not on else 0
        for k, v in dict(latest_present=1, durable_batch=7000, latest_batch=6970).items():
            s[f("ha_snapshot_" + k)] = v if oplog and not on else 0
        s[f("ha_snapshot_enabled")] = int(oplog)
        s[f("ha_snapshot_active")] = int(oplog and not on)
        s[f("ha_snapshot_latest_age_seconds")] = 166 if oplog and not on else 0
        s[f("ha_snapshot_uncompacted_batches")] = (6159 if on else 36) if oplog else 0
        for k in ("ha_writer_retry_count", "ha_writer_retry_delay_ms",
                  "ha_writer_stuck_first_sequence", "ha_writer_committed_queue_depth"):
            s[f(k)] = 0
        for k in ("ha_snapshot_errors_total", "ha_snapshot_lease_lost_total"): s[f(k)] = ("c", 0)
    return s

def edown(*ids): return {k: (0 if k.startswith("up{") else GONE) for k in base(True)
                         if any(f'instance="e{i}"' in k for i in ids)}

def values(h, f):
    # "raw:<promtool values>" passes straight through: the h/f pair cannot express a
    # series that appears just before the evaluation, which is the fresh-target case.
    if isinstance(h, str) and h.startswith("raw:"): return h[4:]
    out, last = [], 0
    if h is None: out.append("_x60")
    elif isinstance(h, tuple): out.append(f"0+{h[1]}x60"); last = h[1] * 61
    else: out.append(f"{h:.0f}x60")
    if f == GONE: out.append("stale")
    elif isinstance(f, tuple): out.append(f"{last}+{f[1]}x60")
    else: out.append(f"{f:.0f}x60")
    return " ".join(out)

P = "Mooncake"
S = []  # name, healthy series, overrides after 1h, expected {alert: series count}
def sc(name, over=None, exp=(), oplog=True, members=3, series=None, pending=None):
    exp = {P + x: 1 for x in exp} if not isinstance(exp, dict) else {P + k: v for k, v in exp.items()}
    if pending is not None:
        pending = {P + x: 1 for x in pending} if not isinstance(pending, dict) else {P + k: v for k, v in pending.items()}
    S.append((name, base(oplog, members) if series is None else series, over or {}, exp, pending))

I = "master_batch_put_start_"
G = "master_batch_get_replica_list_"
sc("healthy, oplog on")
sc("healthy, oplog off", oplog=False)
sc("healthy, single-member etcd", members=1)
L3 = 'sglang:prefetched_tokens_total{storage_backend="%s"}'
sc("no mooncake at all", series={"unrelated": 1})
sc("engines on another L3 backend", series={L3 % "file": ("c", 1)})
sc("engines use mooncake, nothing scraped", exp={"ScrapeMissing": 2}, series={L3 % "mooncake": ("c", 1)})
sc("engines use mooncake, etcd not scraped", exp=["ScrapeMissing"],
   series={**{k: v for k, v in base(False).items() if M in k}, L3 % "mooncake": ("c", 1)}, oplog=False)
sc("one etcd member down", edown(0), ["TargetDown"])
sc("etcd quorum lost", edown(0, 1), {"TargetDown": 2, "EtcdNoQuorum": 1})
sc("single-member etcd down", edown(0), ["TargetDown", "EtcdNoQuorum"], members=1)
sc("all etcd down", edown(0, 1, 2), {"TargetDown": 3, "EtcdNoQuorum": 1})
sc("one member without leader", {e("etcd_server_has_leader", 0): 0}, ())
sc("no member sees a leader", {e("etcd_server_has_leader", i): 0 for i in range(3)}, ["EtcdNoQuorum"])
sc("etcd db 75%", {e("etcd_mvcc_db_total_size_in_bytes", 0): 12e9}, ())
sc("etcd db 95%", {e("etcd_mvcc_db_total_size_in_bytes", 0): 15.2e9}, ["EtcdDbNearQuota"])
sc("etcd slow fsync", {e("etcd_disk_wal_fsync_duration_seconds_bucket", 0, ',le="0.01"'): ("c", 0)}, ())
for op in (True, False):
    s = base(op)
    down = {k: (0 if k.startswith("up{") else GONE) for k in s if M in k}
    sc(f"all masters down, oplog {op}", down, {"TargetDown": 2, "NoServingMaster": 1}, oplog=op)
sc("standby down", {k: (0 if k.startswith("up{") else GONE) for k in base(False) if 'instance="b"' in k},
   ["TargetDown"], oplog=False)
sc("index emptied", {a("master_key_count"): 0}, ["NoServingMaster"])
sc("index 95% lost", {a("master_key_count"): 4e5}, ["IndexWiped"])
sc("reads failing", {a(G + "failed_items_total"): ("c", 600)}, ["L3ReadFailing"])
sc("writes failing", {a(I + "failed_items_total"): ("c", 840)}, ["L3WriteFailing"])
sc("put_end failing", {a("master_batch_put_end_failed_items_total"): ("c", 600)}, ["L3WriteFailing"])
sc("only already-exists", {a(I + "failed_items_total"): ("c", 5230), a(I + "object_already_exists_total"): ("c", 5000)})
sc("only alloc failures 30%", {a(I + "failed_items_total"): ("c", 1810), a("master_put_start_alloc_failures_total"): ("c", 1800)}, ["AllocFailuresHigh"])
idle = {a(k): ("c", 0) for k in (G + "items_total", I + "items_total", I + "failed_items_total",
        I + "object_already_exists_total", "master_put_start_alloc_failures_total",
        "master_batch_put_end_items_total", "master_attempted_evictions_total", "master_successful_evictions_total")}
sc("clients but no traffic", idle, ["L3NoTraffic"])
# Most reclaim batches failing: stores that cannot free space at all.
sc("disk replica reclaim failing", {a("master_evict_disk_replica_failures_total"): ("c", 540)},
   ["DiskReplicaEvictionFailing"])
# The benign index race at the ratio measured on a production cluster (304 failing
# batches against 7614 requests, about 4%). Must NOT fire: "any failure" would have.
sc("disk replica benign race trickle", {a("master_evict_disk_replica_failures_total"): ("c", 24)})
# A restart is a SPIKE, not a new level: the count shows n+1 while the old liveness
# record lingers, then settles. A constant n+1 would be silent under any baseline and
# would test nothing, so this uses a raw series. Rolled thirteen times within the hour,
# which is where a raw p90 baseline tips over and starts alerting on the gain.
sc("store tier rolled, count spikes each time",
   series=dict(base(True), **{a("master_active_clients"):
       "raw:4x60 " + "5 4x3 " * 13 + "4x30"}))
# Losing exactly one worker is the behaviour this PR adds: 20% used to be needed.
sc("one worker leaves", {a("master_active_clients"): 3}, ["ClientsLost"])
# A single-key client (put/get rather than put_batch/get_batch) drives only the non-batch
# counters. Measured on a live master at ~50 put/s and ~110 get/s: every batch counter stayed
# at 0 and L3NoTraffic fired, which is why the traffic rules now read both families.
SK = {a("master_put_start_requests_total"): ("c", 3000),
      a("master_get_replica_list_requests_total"): ("c", 6600),
      a("master_put_end_requests_total"): ("c", 3000),
      **{a(k): ("c", 0) for k in (G + "items_total", I + "items_total", I + "failed_items_total",
         I + "object_already_exists_total", "master_batch_put_end_items_total")}}
sc("single-key client only", SK, ())
sc("single-key reads failing", {**SK, a("master_get_replica_list_failures_total"): ("c", 660)},
   ["L3ReadFailing"])
sc("single-key writes failing", {**SK, a("master_put_start_failures_total"): ("c", 420)},
   ["L3WriteFailing"])
# ...and the single-key already-exists has to be subtracted on that side too.
sc("single-key already-exists only", {**SK, a("master_put_start_failures_total"): ("c", 2600),
   a("master_put_start_object_already_exists_total"): ("c", 2600)}, ())
sc("single-key put_end failing", {**SK, a("master_put_end_failures_total"): ("c", 300)},
   ["L3WriteFailing"])
sc("single-key alloc failures 60%", {**SK, a("master_put_start_failures_total"): ("c", 1810),
   a("master_put_start_alloc_failures_total"): ("c", 1800)}, ["AllocFailuresHigh"])
# Prefix reuse: a client whose writes are almost all already-exists is healthy. Now that the
# numerator counts both families, the subtraction has to as well, once per family; this pins
# the batch side down while the single-key counters are present at 0.
sc("batch already-exists only, single-key family present",
   {a(I + "failed_items_total"): ("c", 5230), a(I + "object_already_exists_total"): ("c", 5000)}, ())
sc("client offline", {a("master_client_liveness_offline_clients"): 1}, ["ClientsLost"])
sc("client suspected", {a("master_client_liveness_suspected_clients"): 1}, ())
sc("clients 4 to 3", {a("master_active_clients"): 3}, ["ClientsLost"])
# One master is gone and the survivor reports fewer clients and less DRAM than the 1h
# high-water mark. Both baseline rules must stay silent: the 1h max still holds the dead
# master's contribution, so before the gate any restart kept them firing for an hour
# (measured: run 4's healthy phase still reported ClientsLost from run 3's kills).
# TargetDown is the alert that belongs to this state.
sc("one master gone, survivor smaller",
   {**{k: (0 if k.startswith("up{") else GONE) for k in base(False) if 'instance="a"' in k},
    b("master_key_count"): 9880189, b("master_active_clients"): 3,
    b("master_total_capacity_bytes"): 5e11, b("master_allocated_bytes"): 4e11,
    b("master_total_file_capacity_bytes"): 30.7e12, b("master_allocated_file_size_bytes"): 26.8e12,
    # the survivor is serving, otherwise L3NoTraffic would fire and hide the point
    b(G + "items_total"): ("c", 6000), b(I + "items_total"): ("c", 6000),
    b("master_batch_put_end_items_total"): ("c", 6000)},
   ["TargetDown"], oplog=False)
sc("version skew", {b("mooncake_build_info", ',display_version="v1"'): GONE,
                    b("mooncake_build_info", ',display_version="v2"'): 1}, ())
sc("dram 97%", {a("master_allocated_bytes"): 625e9}, ())
sc("disk 97%", {a("master_allocated_file_size_bytes"): 29.8e12}, ())
sc("dram segment lost", {a("master_total_capacity_bytes"): 5.7e11, a("master_allocated_bytes"): 4e11}, ["CapacityDrop"])
sc("disk capacity to 0", {a("master_total_file_capacity_bytes"): 0}, ["CapacityDrop"])
sc("evictions 50% fail", {a("master_successful_evictions_total"): ("c", 30)}, ())
sc("evictions 2% in flight", {a("master_attempted_evictions_total"): ("c", 100), a("master_successful_evictions_total"): ("c", 98)})
sc("no primary", {a("ha_writer_accepting"): 0, a("ha_standby_state"): 3}, ["NoServingMaster"])
# The writer stops accepting while it retries: the standby is healthy, so no StandbyNotReady.
sc("oplog writes stuck", {a("ha_writer_accepting"): 0, a("ha_writer_retry_delay_ms"): 1000,
   a("ha_writer_retry_count"): ("c", 60)}, ["OplogWriteStalled", "NoServingMaster"])
sc("oplog writer keeps retrying", {a("ha_writer_retry_count"): ("c", 10)}, ["OplogWriteStalled"])
sc("oplog writer rare retries", {a("ha_writer_retry_count"): ("c", 1)}, ())
# What a real stall looks like (etcd frozen, writes in flight, measured on 0.3.14): the writer
# blocks inside the etcd call, so every retry counter stays at 0; only the stuck sequence moves,
# the durable sequence freezes and the committed queue saturates at --oplog_batch_max_entries.
# The writer loses the leader lease within seconds of blocking, so accepting is 0 and
# NoServingMaster fires alongside: that is the measured shape, not an extra fault.
stall = {a("ha_writer_stuck_first_sequence"): 1000001, a("ha_writer_committed_queue_depth"): 1024,
         a("ha_writer_durable_sequence"): 1000000, a("ha_writer_accepting"): 0,
         a("ha_standby_state"): 8}
sc("oplog writer blocked in etcd", stall,
   ["OplogWriteStalled", "OplogWriteStalledQueue", "NoServingMaster"])
# The same stall with the stuck gauge removed: the queue backstop must still catch it.
sc("oplog writer blocked, stuck gauge gone",
   {k: v for k, v in stall.items() if "stuck_first_sequence" not in k},
   ["OplogWriteStalledQueue", "NoServingMaster"])
# A full committed queue is normal while the writer is draining it: the durable sequence moves.
sc("oplog queue busy but draining", {a("ha_writer_committed_queue_depth"): 1024,
   a("ha_writer_durable_sequence"): ("c", 600)}, ())
# The other master took over and L3 writes resumed, but the master that blocked is a FAILED
# standby exporting the sequence and the queue depth it died on for the life of the process.
# Neither stall rule may fire: the cluster is writing. SnapshotNotTrimming and StandbyNotReady
# are the correct reading of "one master is dead and nobody is trimming the oplog".
# The capacity gauges are left alone on purpose: the point is the two stall rules staying
# silent, and a failover that also moves the tiers has its own scenarios above.
sc("stall ended by failover, old master wedged", {**stall,
   b("ha_writer_accepting"): 1, b("ha_standby_state"): 0,
   b("ha_writer_durable_sequence"): 1000500, b("ha_snapshot_active"): 0},
   ["SnapshotNotTrimming", "StandbyNotReady"])
sc("stale writer error after step-down", {a("ha_writer_last_error"): -900}, ())
sc("standby lagging", {b("ha_oplog_applied_sequence_id"): 995000}, ["StandbyNotReady"])
sc("standby down, oplog on", {k: (0 if k.startswith("up{") else GONE) for k in base(True) if 'instance="b"' in k},
   ["TargetDown", "SnapshotNotTrimming"])  # only the standby trims the oplog
sc("failover, old master demoted", {a("ha_writer_accepting"): 0, a("ha_standby_state"): 3,
   a("ha_oplog_applied_sequence_id"): 1000500, a("ha_snapshot_active"): 1, a("ha_snapshot_uncompacted_batches"): 36,
   a("ha_snapshot_latest_present"): 1, a("ha_snapshot_durable_batch"): 7000, a("ha_snapshot_latest_batch"): 6970,
   b("ha_writer_accepting"): 1, b("ha_standby_state"): 0, b("ha_writer_durable_sequence"): 1000510,
   b("ha_snapshot_active"): 0}, ())
# A new leader takes over the clients and the DRAM pool along with the keys; only the disk
# tier is at risk of not being learned. Leaving the new leader at zero clients and zero DRAM
# would model a state worth alerting on, and now does: before the key-count gate, the demoted
# master's stale copy stood in for the leader and kept these scenarios quiet.
fo = {a("master_key_count"): 0, b("master_key_count"): 9880189,
      b("master_active_clients"): 4, b("master_total_capacity_bytes"): 644e9}
sc("failover keeps disk tier", {**fo, b("master_total_file_capacity_bytes"): 30.7e12}, ())
sc("failover loses disk tier, old gauge stale", fo, ["CapacityDrop"])
# A failover leaves two measured shapes, and the rules have to survive both.
#
# 1. The handover itself: for a scrape or two BOTH masters hold keys and report the whole
#    shared pool, because it is mirrored, not partitioned. Nothing has left the pool, so
#    nothing may fire -- but a sum reads that phase as twice the pool and then alerts on the
#    drop back to its real size for as long as the 1h baseline remembers the phantom peak.
OVERLAP = dict(master_key_count=9880189, master_active_clients=4,
               master_total_capacity_bytes=644e9, master_total_file_capacity_bytes=30.7e12)
sc("failover overlap, then the demoted master drops out", series={**base(True),
   **{b(k): v for k, v in OVERLAP.items()}}, over={b(k): 0 for k in OVERLAP}, exp=())
#
# 2. What the demoted master settles into, measured 80 minutes after a production failover:
#    key count and DRAM zeroed, but still reporting the leader's client count and the
#    leader's disk capacity, indefinitely. Those two stale gauges are why max alone is not
#    enough: it would hold the stale copy and hide a real loss on the leader. The key-count
#    gate drops the demoted master, so the leader's own numbers are what is read.
STALE = {b("master_key_count"): 0, b("master_total_capacity_bytes"): 0,
         b("master_active_clients"): 4, b("master_total_file_capacity_bytes"): 30.7e12}
sc("demoted master stale, leader loses the disk tier",
   series={**base(True), **{b(k): v for k, v in OVERLAP.items()}},
   over={**STALE, a("master_total_file_capacity_bytes"): 0}, exp=["CapacityDrop"])
sc("demoted master stale, leader loses clients",
   series={**base(True), **{b(k): v for k, v in OVERLAP.items()}},
   over={**STALE, a("master_active_clients"): 2}, exp=["ClientsLost"])
sc("standby not watching", {b("ha_standby_state"): 5}, ["StandbyNotReady"])
sc("snapshot stalled", {b("ha_snapshot_latest_age_seconds"): 4000}, ["SnapshotNotTrimming"])
sc("idle store, old snapshot", {b("ha_snapshot_latest_age_seconds"): 90000, b("ha_snapshot_latest_batch"): 7000}, ())
sc("no snapshot ever succeeded", {b("ha_snapshot_latest_present"): 0, b("ha_snapshot_latest_age_seconds"): 0,
   b("ha_snapshot_latest_batch"): 0}, ["SnapshotNotTrimming"])
sc("nobody snapshotting", {b("ha_snapshot_active"): 0}, ["SnapshotNotTrimming"])
sc("snapshots disabled", {f(k): 0 for f in (a, b) for k in ("ha_snapshot_enabled", "ha_snapshot_active")}, ["SnapshotNotTrimming"])
sc("snapshot errors", {b("ha_snapshot_errors_total"): ("c", 1)}, ())
sc("snapshot not trimming", {b("ha_snapshot_uncompacted_batches"): 6000}, ["SnapshotNotTrimming"])
sc("snapshot lease lost", {b("ha_snapshot_lease_lost_total"): ("c", 1)}, ())

# A scrape target that has only just appeared: one sample, so rate() over any of its
# counters is empty and the `or vector(0)` guards read that as zero traffic. Measured on
# a live cluster -- MooncakeL3NoTraffic went pending the moment the targets were first
# applied, with clients already reporting, and cleared one scrape later. Nothing may fire.
def _fresh():
    s = base(False)
    for k in list(s):
        if E in k: continue                      # etcd has been up all along
        v = s[k]
        n = 0 if isinstance(v, tuple) else v     # counters: one sample, so no rate
        # Not %g: 6 significant digits turns master_key_count=9880189 into 9.88019e+06.
        s[k] = "raw:_x109 %sx0" % (int(n) if float(n).is_integer() else repr(float(n)))
    return s
# exp=() alone proves nothing here: `for: 30m` cannot be satisfied by a series that
# exists for one evaluation, so the alert could never reach firing with or without the
# guard. The pending assertion is the one that fails against the unguarded rules.
sc("master target one scrape old", series=_fresh(), exp=(), pending=())

tests = []
for name, healthy, over, exp, pending in S:
    assert set(exp) <= ALL, (name, set(exp) - ALL)
    assert pending is None or set(pending) <= ALL, (name, set(pending or ()) - ALL)
    keys = list(healthy) + [k for k in over if k not in healthy]
    checks = [{"expr": 'count by (alertname) (ALERTS{alertstate="firing"})', "eval_time": "110m",
        "exp_samples": [{"labels": f'{{alertname="{k}"}}', "value": v} for k, v in sorted(exp.items())]}]
    if pending is not None:
        checks.append({"expr": 'count by (alertname) (ALERTS{alertstate="pending"})', "eval_time": "110m",
            "exp_samples": [{"labels": f'{{alertname="{k}"}}', "value": v} for k, v in sorted(pending.items())]})
    tests.append({"name": name, "interval": "1m",
        "input_series": [{"series": k, "values": values(healthy.get(k), over.get(k, healthy.get(k)))} for k in keys],
        "promql_expr_test": checks})
uncovered = ALL - {k for s in S for k in s[3]}
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    (d / "rules.yaml").write_text(yaml.safe_dump({"groups": spec["groups"]}))
    (d / "tests.yaml").write_text(yaml.safe_dump(
        {"rule_files": ["rules.yaml"], "evaluation_interval": "1m", "tests": tests}))
    rc = subprocess.run([promtool, "check", "rules", str(d / "rules.yaml")]).returncode
    rc |= subprocess.run([promtool, "test", "rules", str(d / "tests.yaml")]).returncode
print(f"{len(S)} scenarios, {len(ALL)} rules, never fired: {sorted(uncovered) or 'none'}")
sys.exit(1 if rc or uncovered else 0)
