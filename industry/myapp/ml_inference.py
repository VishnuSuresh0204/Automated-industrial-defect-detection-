import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_LOCK = threading.Lock()
_MODEL = None
_CLASS_LABELS = None

MODEL_VERSION = "MobileNetV2-v1.0"
IMG_SIZE = (224, 224)
# Lower cutoff makes inspections more cautious by catching weaker defect signals.
DEFECT_THRESHOLD = 0.35


def _get_project_root() -> Path:
    try:
        from django.conf import settings

        if settings.configured:
            return Path(settings.BASE_DIR).parent
    except Exception:
        pass
    return Path(__file__).resolve().parents[2]


def _ensure_keras_home():
    if "KERAS_HOME" not in os.environ:
        cache_dir = Path(tempfile.gettempdir()) / "industrial_defect_keras_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ["KERAS_HOME"] = str(cache_dir)


def _get_model_paths():
    project_root = _get_project_root()
    model_path = project_root / "model" / "defect_model.keras"
    labels_path = project_root / "model" / "class_labels.json"
    return model_path, labels_path


def _find_env_python() -> Path | None:
    project_root = _get_project_root()
    candidates = [
        project_root / "env" / "Scripts" / "python.exe",
        project_root / ".venv" / "Scripts" / "python.exe",
        project_root / "env" / "bin" / "python",
        project_root / ".venv" / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def load_defect_model():
    """Lazily load and cache the trained Keras model and class label mapping."""
    global _MODEL, _CLASS_LABELS
    if _MODEL is not None and _CLASS_LABELS is not None:
        return _MODEL, _CLASS_LABELS

    with _LOCK:
        if _MODEL is not None and _CLASS_LABELS is not None:
            return _MODEL, _CLASS_LABELS

        _ensure_keras_home()
        import tensorflow as tf

        model_path, labels_path = _get_model_paths()
        if not model_path.exists():
            raise FileNotFoundError(f"Trained model not found at {model_path}")

        _MODEL = tf.keras.models.load_model(str(model_path))

        if labels_path.exists():
            with open(labels_path, "r", encoding="utf-8") as f:
                _CLASS_LABELS = json.load(f)
        else:
            _CLASS_LABELS = {"0": "defective", "1": "non_defective"}

        return _MODEL, _CLASS_LABELS


def _predict_in_subprocess(image_path: str) -> dict:
    """Fallback when Django runs under a Python interpreter without TensorFlow."""
    env_python = _find_env_python()
    if env_python is None or Path(sys.executable).resolve() == env_python.resolve():
        raise ModuleNotFoundError(
            "No module named 'tensorflow'. Please run the server with the project virtual environment (env\\Scripts\\python.exe)."
        )

    proc = subprocess.run(
        [str(env_python), str(Path(__file__).resolve()), str(image_path)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or "Subprocess ML inference failed").strip()
        raise RuntimeError(err_msg.splitlines()[-1])

    # Parse last JSON line in case TensorFlow emitted info messages
    for line in reversed(proc.stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            return json.loads(line)

    raise RuntimeError(f"Unexpected ML worker output: {proc.stdout[:200]}")


def predict_defect(image_path: str) -> dict:
    """
    Run binary defect classification on an image file.

    Returns a dict with:
        verdict: "Defective" or "Non-Defective"
        confidence_score: float in [0.0, 1.0]
        defective_probability: float in [0.0, 100.0]
        non_defective_probability: float in [0.0, 100.0]
        model_version: str
        processing_time_ms: int
    """
    try:
        model, labels = load_defect_model()
        import numpy as np
        from PIL import Image
        from tensorflow.keras.applications.mobilenet_v2 import preprocess_input
    except ModuleNotFoundError as exc:
        if exc.name in ("tensorflow", "numpy", "PIL"):
            return _predict_in_subprocess(image_path)
        raise

    start = time.perf_counter()

    with Image.open(image_path) as img:
        rgb_img = img.convert("RGB").resize(IMG_SIZE, Image.Resampling.BILINEAR)
        arr = np.asarray(rgb_img, dtype=np.float32)

    batch = preprocess_input(np.expand_dims(arr, axis=0))
    raw_pred = float(model.predict(batch, verbose=0)[0][0])
    raw_pred = max(0.0, min(1.0, raw_pred))

    elapsed_ms = max(1, int(round((time.perf_counter() - start) * 1000)))

    # image_dataset_from_directory assigns 0 -> labels["0"], 1 -> labels["1"]
    label_1 = str(labels.get("1", "non_defective")).lower()
    if label_1 == "defective":
        prob_defective = raw_pred
        prob_non_defective = 1.0 - raw_pred
    else:
        prob_non_defective = raw_pred
        prob_defective = 1.0 - raw_pred

    if prob_defective >= DEFECT_THRESHOLD:
        verdict = "Defective"
        confidence = prob_defective
    else:
        verdict = "Non-Defective"
        confidence = prob_non_defective

    return {
        "verdict": verdict,
        "confidence_score": round(confidence, 4),
        "defective_probability": round(prob_defective * 100, 2),
        "non_defective_probability": round(prob_non_defective * 100, 2),
        "model_version": MODEL_VERSION,
        "processing_time_ms": elapsed_ms,
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python ml_inference.py <image_path>", file=sys.stderr)
        sys.exit(2)
    try:
        res = predict_defect(sys.argv[1])
        print(json.dumps(res))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
