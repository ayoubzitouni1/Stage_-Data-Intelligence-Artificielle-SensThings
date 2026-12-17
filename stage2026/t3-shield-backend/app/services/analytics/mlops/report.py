"""Global MLOps status assembly — one dict for the future API endpoint.

Design decisions:
  - a free function over live objects, not a class with state: the worker
    already owns the monitors/registry/tracker singletons; this helper only
    aggregates their current view into one JSON-serializable payload.
  - every input is optional so the endpoint can render a partial status
    while some subsystems are disabled (MLOPS_ENABLED gates pieces
    independently in the worker).
  - the summary message is French (user-facing); keys are stable English
    identifiers for the frontend.
"""

from datetime import datetime, timezone
from typing import Any, Mapping, Protocol, Sequence

from app.services.analytics.mlops.drift import DriftReport
from app.services.analytics.mlops.registry import ModelRegistry
from app.services.analytics.mlops.tracking import ExperimentTracker


class _SupportsReport(Protocol):
    def report(self) -> DriftReport: ...


def build_mlops_status(
    monitors: Mapping[str, _SupportsReport] | None = None,
    registry: ModelRegistry | None = None,
    tracker: ExperimentTracker | None = None,
    model_names: Sequence[str] | None = None,
    max_runs: int = 5,
) -> dict[str, Any]:
    """Assemble drift summaries + champions + recent runs into one dict.

    `monitors` maps a label (e.g. "features", "predictions", "concept") to
    any object exposing report() -> DriftReport.
    """
    drift: dict[str, Any] = {}
    any_drift = False
    for label, monitor in (monitors or {}).items():
        rep = monitor.report()
        drift[label] = rep.as_dict()
        any_drift = any_drift or rep.drifted

    champions: dict[str, Any] = {}
    if registry is not None:
        for name in model_names or []:
            champ = registry.get_champion(name)
            champions[name] = {
                "champion": champ,
                "n_versions": len(registry.list_versions(name)),
            }

    recent_runs: list[dict[str, Any]] = []
    if tracker is not None:
        recent_runs = tracker.list_runs()[:max_runs]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "drift": drift,
        "drift_detected": any_drift,
        "champions": champions,
        "recent_runs": recent_runs,
        "message": (
            "Dérive détectée — voir le détail par moniteur."
            if any_drift
            else "Aucune dérive détectée — plateforme stable."
        ),
    }
