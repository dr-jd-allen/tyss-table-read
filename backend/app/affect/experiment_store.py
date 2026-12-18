from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_EXP_LOCK = threading.RLock()


class ExperimentStore:
    """
    Persists Phase 1+ affective synthesis experiments, reference provenance, objective acoustic
    measurements, blinded audition queues, and human perceptual ratings in MEDIA_PATH/experiments/<exp_id>/.
    """

    def __init__(self, media_path: Path):
        self.media_path = media_path
        self.root = media_path / "experiments"
        self.root.mkdir(parents=True, exist_ok=True)

    def list_experiments(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for d in sorted(self.root.iterdir(), reverse=True):
            if not d.is_dir():
                continue
            mf = d / "experiment_manifest.json"
            if mf.exists():
                try:
                    data = json.loads(mf.read_text(encoding="utf-8"))
                    out.append(
                        {
                            "experiment_id": data["experiment_id"],
                            "title": data.get("title", data["experiment_id"]),
                            "created_at": data.get("created_at", ""),
                            "sample_count": len(data.get("samples", [])),
                            "blinded_trial_count": len(data.get("blinded_trials", [])),
                        }
                    )
                except Exception:
                    continue
        return out

    def load_experiment(self, exp_id: str) -> dict[str, Any]:
        exp_dir = (self.root / exp_id).resolve()
        if not exp_dir.exists() or self.root.resolve() not in exp_dir.parents:
            raise FileNotFoundError(f"Experiment {exp_id} not found.")
        mf = exp_dir / "experiment_manifest.json"
        if not mf.exists():
            raise FileNotFoundError(f"Manifest missing for {exp_id}.")
        manifest = json.loads(mf.read_text(encoding="utf-8"))
        ratings_file = exp_dir / "perceptual_ratings.json"
        ratings = {}
        if ratings_file.exists():
            try:
                ratings = json.loads(ratings_file.read_text(encoding="utf-8"))
            except Exception:
                ratings = {}
        manifest["perceptual_ratings"] = ratings
        return manifest

    def save_trial_rating(self, exp_id: str, trial_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with _EXP_LOCK:
            exp_dir = (self.root / exp_id).resolve()
            if not exp_dir.exists() or self.root.resolve() not in exp_dir.parents:
                raise FileNotFoundError(f"Experiment {exp_id} not found.")
            ratings_file = exp_dir / "perceptual_ratings.json"
            current: dict[str, Any] = {}
            if ratings_file.exists():
                try:
                    current = json.loads(ratings_file.read_text(encoding="utf-8"))
                except Exception:
                    current = {}
            payload = dict(payload)
            payload["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            current[trial_id] = payload
            tmp = ratings_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(str(tmp), str(ratings_file))
            return current
