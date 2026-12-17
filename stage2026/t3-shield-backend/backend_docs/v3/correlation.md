# V3 Part 4 — Event Correlation (`app/services/analytics/correlation/`)

Anomalies were judged in isolation; this package judges them **together**.
It consumes streams of `AnomalyEvent` (the storage-agnostic contract from
`app/services/anomaly/events.py`) and produces auditable
`CorrelatedIncident`s with full evidence, plus a JSON-exportable
correlation graph.

Pure compute: **stdlib + Pydantic only** — no Beanie, Redis, FastAPI,
`app.config` or numpy. Deterministic and idempotent (re-feeding the same
anomalies produces nothing new).

```
models.py         CorrelationConfig, SequencePattern/SequenceStep,
                  CorrelatedIncident, EvidenceRef, event_time(), clamp01()
window.py         SlidingEventWindow — sorted, deduped, pruned buffers
sequences.py      SequenceMatcher + DEFAULT_PATTERNS (the pattern catalog)
collaborative.py  CollaborativeDetector — cross-device synchronisation
cascade.py        CascadeDetector — severity escalation runs
graph.py          CorrelationGraph — force-graph JSON export
engine.py         CorrelationEngine — the facade the worker calls
```

## Entry point

```python
from app.services.analytics.correlation import CorrelationEngine, CorrelationConfig

engine = CorrelationEngine(CorrelationConfig())        # optional custom patterns=
incidents = engine.feed(anomalies, now)                 # list[CorrelatedIncident]
graph_json = engine.graph().to_dict()                   # force-graph payload
catalog = engine.describe_patterns()                    # like AnomalyRule.describe()
```

## Time semantics

- Correlation time of an anomaly = `event_timestamp or detected_at`
  (`models.event_time`): behavioural time beats detection time, because
  sweep rules can detect late.
- `SlidingEventWindow` inserts **sorted** (bisect) — out-of-order arrivals
  across batches are handled — and rejects duplicate anomaly ids, which is
  what makes the whole engine idempotent.
- `prune(now)` drops evidence older than `window_s` (default **600 s**):
  anomalies further apart than the window can never correlate.

## Detection semantics

### 1. Sequences (`kind="sequence"`, per device)

A `SequencePattern` is an ordered list of steps; each step matches any
anomaly whose `rule_id` is in the step's set, and must occur within
`max_gap_s` of the previously matched step (first step's gap is ignored).
Matching is exhaustive (backtracking over anchors) and returns the earliest
match. **Dedup:** at most one incident per `(device, pattern)` per window —
a new match fires only if all its steps start after the previous emit's
last step.

`DEFAULT_PATTERNS` (in `sequences.py` — extend the list there, or pass
`patterns=` to the engine):

| id | name (FR) | steps (rule_ids) | max_gap_s | severity | base_score |
|---|---|---|---|---|---|
| `SEQ_FRAUDE_PROBABLE` | Fraude probable | {DEVICE_OFFLINE, SIGNAL_LOSS, MISSING_DATA} → {ZONE_EXIT, FORBIDDEN_ZONE} → {SIGNAL_LOSS, UNUSUAL_BEHAVIOR} | 300 / 300 | critical | 0.9 |
| `SEQ_EVASION` | Tentative d'évasion | {ZONE_EXIT, FORBIDDEN_ZONE} → {ABNORMAL_SPEED} | 120 | high | 0.8 |
| `SEQ_MASQUAGE` | Masquage suspect | {SENSOR_FAULT, DATA_INCONSISTENCY} → {ABNORMAL_IMMOBILITY, DEVICE_OFFLINE, MISSING_DATA} | 300 | high | 0.7 |

All rule_ids come from `app/services/anomaly/rules/` (`build_default_rules`).
The third fraud step is "RF or behaviour": `SIGNAL_LOSS` is today's closest
RF proxy; when a dedicated RF-detection rule ships, add its rule_id to that
step's set — no code change in the matcher.

### 2. Collaborative (`kind="collaborative"`, cross-device, same org unit)

Anomalies of one org unit are greedily clustered into time buckets of span
≤ `sync_jitter_s` (default **30 s**). A bucket containing ≥ 2 distinct
devices is one *co-occurrence time*. Device pairs that co-occur in
≥ `min_sync_occurrences` buckets (default **2** — one coincidence is not
collaboration) form a graph whose connected components are the reported
groups (`A~B` and `B~C` merge into `{A, B, C}`). Devices without an
org_unit are grouped together under `None`. **Dedup:** one incident per
`(org_unit, device set)` per engine lifetime.

### 3. Cascades (`kind="cascade"`, per device)

A run of anomalies with non-decreasing severity, consecutive gaps
≤ `cascade_max_gap_s` (default 300 s), length ≥ `cascade_min_events`
(default 3), spanning ≥ `cascade_min_categories` (default 2) distinct rule
categories, ending at ≥ `cascade_min_final_severity` (default high) with a
strict escalation from first to last. Category diversity separates a real
multi-front escalation from one rule re-firing. **Dedup:** by the first
evidence anomaly id — a chain that merely grows is the same escalation.

## Scoring — always [0, 1], higher = more suspicious

| kind | formula |
|---|---|
| sequence | `base_score × (0.55 + 0.30·tightness + 0.15·severity_factor)` where `tightness = 1 − elapsed / Σ max_gap_s` and `severity_factor = max SEVERITY_ORDER / 3` — faster and graver ⇒ higher, capped at `base_score` |
| collaborative | `0.45·occ_norm + 0.25·size_norm + 0.30·tightness` with `occ_norm = occurrences / (2·min_sync_occurrences)`, `size_norm = group_size / 5`, `tightness = 1 − mean_bucket_span / sync_jitter_s` |
| cascade | `0.35 + 0.25·escalation_span + 0.20·length_norm + 0.20·tightness` |

Score is monotonic in tightness for every kind (tested).

## Incident anatomy (audit trail)

Every `CorrelatedIncident` carries: `kind`, `pattern_id` (sequences),
`client_id` / `org_unit_id`, `device_ids`, `score`, `severity`, French
`title` / `message`, `window_start` / `window_end`, `detected_at`,
free-form `details` (elapsed_s, tightness, occurrence times, …) and
`evidence`: the list of constituent anomalies as
`{anomaly_id, device_id, rule_id, timestamp}` (capped at
`max_evidence = 20`). A supervisor can open each referenced anomaly and
verify the incident claim by claim.

## Graph export

`engine.graph().to_dict()`:

```json
{
  "nodes": [{"id": "device:D1", "kind": "device", "label": "D1", "weight": 4.0},
             {"id": "rule:SIGNAL_LOSS", "kind": "rule", "label": "SIGNAL_LOSS", "weight": 6.0}],
  "edges": [{"source": "device:D1", "target": "device:D2", "weight": 2.0, "kind": "co_occurrence"},
             {"source": "device:D1", "target": "rule:SIGNAL_LOSS", "weight": 3.0, "kind": "triggered"}]
}
```

Node ids are namespaced (`device:` / `rule:`). Device node and `triggered`
edge weights count anomalies (incremented only for window-accepted, i.e.
new, anomalies); `co_occurrence` weights are the best observed pair count
(max-merge) — both stable under re-feeds. Output is deterministically
sorted, ready for a frontend force-graph.

## How the V3 worker feeds it

Per `backend_docs/v3-architecture.md` §5, behind `CORRELATION_ENABLED`
(default off), the future `workers/v3_intelligence.py` job:

1. collects the `AnomalyEvent`s persisted/emitted since its durable cursor
   (from the anomaly repository — the correlation package itself **never**
   touches Mongo or Redis);
2. calls `engine.feed(anomalies, now)` — safe to re-send overlapping
   batches, dedup is by anomaly id;
3. persists returned incidents to the new `correlated_incidents`
   collection and publishes them on `devices:{client_id}` with a new
   `type` discriminator, via bridge/pubsub_v3 modules;
4. serves `engine.graph().to_dict()` and `engine.describe_patterns()`
   through the future `/api/v1/correlation` router.

Tests: `tests/test_correlation.py` (pure pytest, no Mongo).
