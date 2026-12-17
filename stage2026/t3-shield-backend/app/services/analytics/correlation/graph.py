"""Correlation graph — devices (and rules) as nodes, co-occurrence as edges.

Design decisions:
  * Two node kinds: "device" and "rule". Rule nodes make the picture readable
    for ops ("these 3 devices all hang off SIGNAL_LOSS") without a second
    graph. Node ids are namespaced ("device:D1", "rule:SIGNAL_LOSS") so a
    device named like a rule can never collide.
  * Edge kinds: "co_occurrence" (device↔device, weight = best observed
    co-occurrence count in a window) and "triggered" (device→rule, weight =
    number of anomalies). Device-pair weights use max-merge, so re-feeding
    the same anomalies never inflates them (idempotence).
  * to_dict() is a plain JSON-able dict shaped for a frontend force-graph:
    {nodes: [{id, kind, label, weight}], edges: [{source, target, weight, kind}]},
    deterministically sorted.
"""


class CorrelationGraph:
    """Incrementally built, JSON-exportable correlation graph."""

    def __init__(self) -> None:
        # node_id → {"kind": ..., "label": ..., "weight": ...}
        self._nodes: dict[str, dict] = {}
        # (source_id, target_id, kind) → weight
        self._edges: dict[tuple[str, str, str], float] = {}

    # ── Node helpers ──

    @staticmethod
    def device_node_id(device_id: str) -> str:
        return f"device:{device_id}"

    @staticmethod
    def rule_node_id(rule_id: str) -> str:
        return f"rule:{rule_id}"

    def _touch_node(self, node_id: str, kind: str, label: str, weight_inc: float) -> None:
        node = self._nodes.get(node_id)
        if node is None:
            self._nodes[node_id] = {"kind": kind, "label": label, "weight": weight_inc}
        else:
            node["weight"] += weight_inc

    # ── Building ──

    def add_anomaly(self, device_id: str, rule_id: str) -> None:
        """Record one anomaly: bumps device + rule nodes and their edge.

        Call ONLY for anomalies newly accepted by the window (dedup upstream)
        so weights stay idempotent.
        """
        dev = self.device_node_id(device_id)
        rule = self.rule_node_id(rule_id)
        self._touch_node(dev, "device", device_id, 1.0)
        self._touch_node(rule, "rule", rule_id, 1.0)
        key = (dev, rule, "triggered")
        self._edges[key] = self._edges.get(key, 0.0) + 1.0

    def record_pair(self, device_a: str, device_b: str, count: float) -> None:
        """Set the co-occurrence weight of a device pair (max-merge)."""
        a, b = sorted((device_a, device_b))
        na, nb = self.device_node_id(a), self.device_node_id(b)
        self._touch_node(na, "device", a, 0.0)
        self._touch_node(nb, "device", b, 0.0)
        key = (na, nb, "co_occurrence")
        self._edges[key] = max(self._edges.get(key, 0.0), float(count))

    # ── Export ──

    def to_dict(self) -> dict:
        """JSON export for a frontend force-graph. Deterministically sorted."""
        return {
            "nodes": [
                {"id": node_id, "kind": data["kind"], "label": data["label"], "weight": data["weight"]}
                for node_id, data in sorted(self._nodes.items())
            ],
            "edges": [
                {"source": source, "target": target, "weight": weight, "kind": kind}
                for (source, target, kind), weight in sorted(self._edges.items())
            ],
        }
