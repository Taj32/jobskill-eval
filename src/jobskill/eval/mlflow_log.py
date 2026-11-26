"""Optional MLflow logging (spec s11). Skipped with a note if mlflow is not installed."""
from __future__ import annotations

from pathlib import Path


def log_run(root: Path, cfg: dict, run_name: str, params: dict, metrics: dict, artifacts: list[Path]) -> str | None:
    try:
        import mlflow
    except ImportError:
        return None
    mlflow.set_tracking_uri("sqlite:///" + (root / cfg["tracking_db"]).resolve().as_posix())
    mlflow.set_experiment(cfg["experiment"])
    with mlflow.start_run(run_name=run_name) as run:
        mlflow.log_params({k: str(v)[:250] for k, v in params.items()})
        mlflow.log_metrics({k: float(v) for k, v in metrics.items() if isinstance(v, (int, float)) and v == v})
        for a in artifacts:
            if a.exists():
                mlflow.log_artifact(str(a))
        return run.info.run_id
