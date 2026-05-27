from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from ml.evaluation.metrics import mape, rmse
from ml.features.build_features import write_sample_dataset
from shared.observability.metrics import FORECAST_ACCURACY


NUMERIC_FEATURES = [
    "stock_level",
    "historical_demand",
    "nearby_demand",
    "weather_score",
    "holiday_flag",
]
CATEGORICAL_FEATURES = ["season", "city", "medicine_name", "pharmacy_category"]
TARGET = "target_demand"
logger = logging.getLogger(__name__)


def load_dataset(path: Path) -> pd.DataFrame:
    if not path.exists():
        write_sample_dataset(path)
    return pd.read_csv(path)


def candidate_models(random_state: int):
    models = {
        "random_forest": RandomForestRegressor(
            n_estimators=180,
            min_samples_leaf=4,
            n_jobs=-1,
            random_state=random_state,
        )
    }
    try:
        from xgboost import XGBRegressor

        models["xgboost"] = XGBRegressor(
            n_estimators=240,
            max_depth=5,
            learning_rate=0.06,
            subsample=0.85,
            colsample_bytree=0.85,
            objective="reg:squarederror",
            random_state=random_state,
        )
    except Exception as exc:
        logger.info("xgboost_unavailable", extra={"error": repr(exc)})
    try:
        from catboost import CatBoostRegressor

        models["catboost"] = CatBoostRegressor(
            iterations=350,
            depth=6,
            learning_rate=0.05,
            loss_function="RMSE",
            verbose=False,
            random_seed=random_state,
        )
    except Exception as exc:
        logger.info("catboost_unavailable", extra={"error": repr(exc)})
    return models


def train(input_path: Path, output_dir: Path, random_state: int = 42) -> dict:
    frame = load_dataset(input_path)
    features = frame[NUMERIC_FEATURES + CATEGORICAL_FEATURES]
    target = frame[TARGET]
    x_train, x_test, y_train, y_test = train_test_split(
        features,
        target,
        test_size=0.20,
        random_state=random_state,
        stratify=frame["medicine_name"],
    )
    preprocessor = ColumnTransformer(
        transformers=[
            ("numeric", "passthrough", NUMERIC_FEATURES),
            ("categorical", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_FEATURES),
        ]
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    best_name = ""
    best_score = float("inf")
    best_pipeline = None
    for name, estimator in candidate_models(random_state).items():
        pipeline = Pipeline([("preprocessor", preprocessor), ("model", estimator)])
        pipeline.fit(x_train, y_train)
        predictions = pipeline.predict(x_test)
        metrics = {"rmse": rmse(y_test, predictions), "mape": mape(y_test, predictions)}
        FORECAST_ACCURACY.labels(name).observe(metrics["mape"])
        results[name] = metrics
        if metrics["rmse"] < best_score:
            best_name = name
            best_score = metrics["rmse"]
            best_pipeline = pipeline

    import joblib

    assert best_pipeline is not None
    joblib.dump(best_pipeline, output_dir / "demand_forecast_model.joblib")
    summary = {"best_model": best_name, "metrics": results}
    (output_dir / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train demand forecast model candidates.")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "datasets" / "sample_demand_features.csv",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "models",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print(json.dumps(train(args.input, args.output_dir), indent=2))
