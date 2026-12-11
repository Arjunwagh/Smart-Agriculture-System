
import json
import random
import time
from pathlib import Path

import numpy as np
import pandas as pd
import tensorflow as tf

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    classification_report,
    confusion_matrix
)

# Project settings
BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "model" / "plant_disease_model.keras"
CLASS_PATH = BASE_DIR / "model" / "class_names.json"
PV_DIR = BASE_DIR / "PlantVillage"
IMG_SIZE = 224
BATCH_SIZE = 16
SEED = 42

# Same PlantDoc label mapping as the training script
PLANTDOC_TO_PV = {
    "Potato leaf early blight": "Potato___Early_blight",
    "Potato leaf late blight": "Potato___Late_blight",
    "Tomato Early blight leaf": "Tomato_Early_blight",
    "Tomato leaf bacterial spot": "Tomato_Bacterial_spot",
    "Tomato leaf late blight": "Tomato_Late_blight",
    "Tomato Septoria leaf spot": "Tomato_Septoria_leaf_spot",
    "Tomato two spotted spider mites leaf":
        "Tomato_Spider_mites_Two_spotted_spider_mite",
    "Tomato leaf mosaic virus": "Tomato__Tomato_mosaic_virus",
    "Tomato leaf yellow virus":
        "Tomato__Tomato_YellowLeaf__Curl_Virus",
    "Tomato mold leaf": "Tomato_Leaf_Mold",
}

EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def image_files(folder):
    return sorted(
        p for p in Path(folder).rglob("*")
        if p.is_file() and p.suffix.lower() in EXTS
    )


def find_class_root(root):
    if not root.is_dir():
        raise FileNotFoundError(f"Dataset not found: {root}")

    for candidate in (root, root / "PlantVillage",
                      root / "color", root / "raw" / "color"):
        if candidate.is_dir():
            dirs = [p for p in candidate.iterdir() if p.is_dir()]
            if dirs and any(
                any(f.suffix.lower() in EXTS for f in d.iterdir()
                    if f.is_file())
                for d in dirs
            ):
                return candidate

    raise RuntimeError("Could not find PlantVillage class folders.")


def load_image(path):
    raw = tf.io.read_file(str(path))
    img = tf.io.decode_image(
        raw, channels=3, expand_animations=False
    )
    img.set_shape([None, None, 3])
    img = tf.image.resize(img, [IMG_SIZE, IMG_SIZE])
    return img


def evaluate(name, model, paths, labels, class_names):
    if not paths:
        print(f"No images found for {name}.")
        return None

    y_true = np.asarray(labels, dtype=int)
    predictions = []

    # Warm-up: not included in inference timing
    warmup = load_image(paths[0])
    model.predict(tf.expand_dims(warmup, 0), verbose=0)

    start = time.perf_counter()

    for i in range(0, len(paths), BATCH_SIZE):
        batch_paths = paths[i:i + BATCH_SIZE]
        images = tf.stack([load_image(p) for p in batch_paths])
        probs = model.predict(images, verbose=0)
        predictions.extend(np.argmax(probs, axis=1))

    elapsed = time.perf_counter() - start
    y_pred = np.asarray(predictions)

    accuracy = accuracy_score(y_true, y_pred)
    precision = precision_score(
        y_true, y_pred, average="macro", zero_division=0
    )
    recall = recall_score(
        y_true, y_pred, average="macro", zero_division=0
    )
    f1 = f1_score(
        y_true, y_pred, average="macro", zero_division=0
    )
    inference_ms = elapsed * 1000 / len(paths)

    print(f"\n===== {name} RESULTS =====")
    print(f"Images: {len(paths)}")
    print(f"Accuracy: {accuracy * 100:.2f}%")
    print(f"Macro Precision: {precision:.4f}")
    print(f"Macro Recall: {recall:.4f}")
    print(f"Macro F1-Score: {f1:.4f}")
    print(f"Average Inference Time: {inference_ms:.2f} ms/image")

    report = classification_report(
        y_true, y_pred,
        labels=list(range(len(class_names))),
        target_names=class_names,
        zero_division=0
    )
    print("\nClassification Report:\n", report)

    pd.DataFrame(
        confusion_matrix(
            y_true, y_pred,
            labels=list(range(len(class_names)))
        ),
        index=class_names,
        columns=class_names
    ).to_csv(BASE_DIR / f"{name.lower()}_confusion_matrix.csv")

    return {
        "Dataset": name,
        "Images": len(paths),
        "Accuracy (%)": round(accuracy * 100, 2),
        "Macro Precision": round(precision, 4),
        "Macro Recall": round(recall, 4),
        "Macro F1-Score": round(f1, 4),
        "Inference Time (ms/image)": round(inference_ms, 2)
    }


def main():
    if not MODEL_PATH.is_file():
        raise FileNotFoundError(MODEL_PATH)

    if not CLASS_PATH.is_file():
        raise FileNotFoundError(CLASS_PATH)

    with open(CLASS_PATH, encoding="utf-8") as f:
        class_names = json.load(f)

    model = tf.keras.models.load_model(MODEL_PATH)

    if model.output_shape[-1] != len(class_names):
        raise ValueError("Model output count and class names do not match.")

    print("Model loaded:", MODEL_PATH)
    print("Number of classes:", len(class_names))

    # Recreate the original training script's validation split.
    pv_root = find_class_root(PV_DIR)
    pv_dirs = {p.name: p for p in pv_root.iterdir() if p.is_dir()}

    random.seed(SEED)
    per_class_paths = {}

    for class_name in sorted(pv_dirs):
        files = image_files(pv_dirs[class_name])
        if len(files) >= 2:
            per_class_paths[class_name] = files

    # Include PlantDoc training images if they were present
    # in the original training setup.
    doc_root = BASE_DIR / "PlantDoc-Dataset-master" / "PlantDoc-Dataset-master"
    doc_train = doc_root / "train"

    if doc_train.is_dir():
        for doc_class, pv_class in PLANTDOC_TO_PV.items():
            folder = doc_train / doc_class
            if pv_class in per_class_paths and folder.is_dir():
                per_class_paths[pv_class].extend(image_files(folder))

    val_paths, val_labels = [], []

    for class_name, files in per_class_paths.items():
        random.shuffle(files)
        n_val = max(1, int(len(files) * 0.2))
        n_val = min(n_val, len(files) - 1)

        label = class_names.index(class_name)
        for path in files[:n_val]:
            val_paths.append(path)
            val_labels.append(label)

    if not val_paths:
        raise RuntimeError("No validation images found.")

    results = []

    validation_result = evaluate(
        "Validation", model, val_paths, val_labels, class_names
    )
    if validation_result:
        results.append(validation_result)

    # Independent mapped PlantDoc test set, if available
    doc_test = doc_root / "test"
    test_paths, test_labels = [], []

    if doc_test.is_dir():
        for doc_class, pv_class in PLANTDOC_TO_PV.items():
            folder = doc_test / doc_class
            if folder.is_dir() and pv_class in class_names:
                files = image_files(folder)
                test_paths.extend(files)
                test_labels.extend([class_names.index(pv_class)] * len(files))

    if test_paths:
        result = evaluate(
            "PlantDoc_External", model,
            test_paths, test_labels, class_names
        )
        if result:
            results.append(result)
    else:
        print("\nNo mapped PlantDoc test images found.")
        print("External test results are not available.")

    if results:
        output = BASE_DIR / "evaluation_results.csv"
        pd.DataFrame(results).to_csv(output, index=False)
        print("\nResults saved to:", output)


if __name__ == "__main__":
    main()
