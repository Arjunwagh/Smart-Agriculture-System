"""
Train MobileNetV2 using PlantVillage plus compatible PlantDoc classes.

Expected folders (defaults can be overridden):
  backend/PlantVillage/PlantVillage/<class_name>/*.jpg
  backend/PlantDoc/train/<PlantDoc_class>/*.jpg
  backend/PlantDoc/test/<PlantDoc_class>/*.jpg

PlantDoc classes are mapped only when their labels are reasonably equivalent to a
PlantVillage output class. Unmapped PlantDoc classes are intentionally skipped.
The PlantDoc test split is never used for training/validation.
"""
import argparse
import json
import os
import random
from datetime import date
from pathlib import Path

import numpy as np
import tensorflow as tf
from tensorflow.keras import layers

IMG_SIZE = 224
OUT_DIR = Path(__file__).resolve().parent / "model"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

# PlantDoc folder name -> exact PlantVillage output class name.
# Only map classes that are sufficiently equivalent for this classifier.
PLANTDOC_TO_PV = {
    # Exact folder names from the downloaded PlantDoc dataset.
    "Potato leaf early blight": "Potato___Early_blight",
    "Potato leaf late blight": "Potato___Late_blight",
    "Tomato Early blight leaf": "Tomato_Early_blight",
    "Tomato leaf bacterial spot": "Tomato_Bacterial_spot",
    "Tomato leaf late blight": "Tomato_Late_blight",
    "Tomato Septoria leaf spot": "Tomato_Septoria_leaf_spot",
    "Tomato two spotted spider mites leaf": "Tomato_Spider_mites_Two_spotted_spider_mite",
    "Tomato leaf mosaic virus": "Tomato__Tomato_mosaic_virus",
    "Tomato leaf yellow virus": "Tomato__Tomato_YellowLeaf__Curl_Virus",
    "Tomato mold leaf": "Tomato_Leaf_Mold",
    # "Tomato leaf" is ambiguous, so it is deliberately not mapped to healthy.
    # "Bell_pepper leaf spot" is not explicitly confirmed as bacterial spot.
}

def parse_args():
    p = argparse.ArgumentParser()
    backend_dir = Path(__file__).resolve().parent
    p.add_argument("--plantvillage_dir", default=str(backend_dir / "PlantVillage"),
                   help="PlantVillage root; may contain a nested PlantVillage folder")
    p.add_argument("--plantdoc_dir",
                   default=str(backend_dir / "PlantDoc-Dataset-master" / "PlantDoc-Dataset-master"),
                   help="PlantDoc root containing train/ and test/")
    p.add_argument("--epochs", type=int, default=8)
    p.add_argument("--fine_tune_epochs", type=int, default=5)
    p.add_argument("--batch_size", type=int, default=32)
    p.add_argument("--val_split", type=float, default=0.2)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--no_pretrained", action="store_true")
    return p.parse_args()

def find_class_root(root):
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"Dataset folder not found: {root.resolve()}")
    # If the given directory itself contains class folders, use it.
    if any(p.is_dir() for p in root.iterdir()):
        class_dirs = [p for p in root.iterdir() if p.is_dir()]
        if class_dirs and any(any(f.suffix.lower() in IMAGE_EXTS for f in d.iterdir() if f.is_file())
                              for d in class_dirs):
            return root
    # Common nested PlantVillage layout.
    for candidate in (root / "PlantVillage", root / "color", root / "raw" / "color"):
        if candidate.is_dir():
            return candidate
    return root

def image_files(folder):
    return sorted(p for p in Path(folder).rglob("*")
                  if p.is_file() and p.suffix.lower() in IMAGE_EXTS)

def make_dataset(paths, labels, batch_size, shuffle, seed):
    paths = np.asarray([str(p) for p in paths])
    labels = np.asarray(labels, dtype=np.int32)
    ds = tf.data.Dataset.from_tensor_slices((paths, labels))
    if shuffle:
        ds = ds.shuffle(len(paths), seed=seed, reshuffle_each_iteration=True)
    def load(path, label):
        raw = tf.io.read_file(path)
        img = tf.io.decode_image(raw, channels=3, expand_animations=False)
        img.set_shape([None, None, 3])
        img = tf.image.resize(img, [IMG_SIZE, IMG_SIZE])
        return img, tf.one_hot(label, depth=_NUM_CLASSES)
    ds = ds.map(load, num_parallel_calls=tf.data.AUTOTUNE)
    return ds.batch(batch_size).prefetch(tf.data.AUTOTUNE)

_NUM_CLASSES = 0

def build_model(num_classes, pretrained=True):
    base = tf.keras.applications.MobileNetV2(
        input_shape=(IMG_SIZE, IMG_SIZE, 3), include_top=False,
        weights="imagenet" if pretrained else None)
    base.trainable = False
    inputs = layers.Input(shape=(IMG_SIZE, IMG_SIZE, 3), name="image")
    x = layers.RandomFlip("horizontal_and_vertical")(inputs)
    x = layers.RandomRotation(0.15)(x)
    x = layers.RandomZoom(0.15)(x)
    x = layers.RandomContrast(0.15)(x)
    x = layers.Rescaling(1.0 / 127.5, offset=-1.0)(x)
    x = base(x, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.3)(x)
    outputs = layers.Dense(num_classes, activation="softmax", name="probs")(x)
    return tf.keras.Model(inputs, outputs), base

def main():
    global _NUM_CLASSES
    args = parse_args()
    random.seed(args.seed)
    np.random.seed(args.seed)
    tf.random.set_seed(args.seed)

    pv_root = find_class_root(args.plantvillage_dir)
    pv_dirs = {p.name: p for p in pv_root.iterdir() if p.is_dir()}
    if not pv_dirs:
        raise RuntimeError(f"No class folders found under {pv_root.resolve()}")

    # Output classes remain the PlantVillage class names so existing disease_info
    # and Flask class-name handling continue to work.
    class_names = sorted(pv_dirs)
    class_to_id = {name: i for i, name in enumerate(class_names)}
    _NUM_CLASSES = len(class_names)

    train_paths, train_labels = [], []
    per_class_paths = {}
    for class_name in class_names:
        files = image_files(pv_dirs[class_name])
        if len(files) < 2:
            print(f"[warning] Skipping class with fewer than 2 images: {class_name}")
            continue
        per_class_paths[class_name] = files

    # Add PlantDoc TRAIN images only when the class maps to an existing output class.
    doc_root = Path(args.plantdoc_dir)
    doc_train = doc_root / "train"
    doc_test = doc_root / "test"
    if doc_train.is_dir():
        for doc_class, pv_class in PLANTDOC_TO_PV.items():
            folder = doc_train / doc_class
            if pv_class in per_class_paths and folder.is_dir():
                files = image_files(folder)
                per_class_paths[pv_class].extend(files)
                if files:
                    print(f"[PlantDoc train] {doc_class} -> {pv_class}: {len(files)} images")
    else:
        print(f"[warning] PlantDoc train folder not found: {doc_train.resolve()}")

    # Make a stratified train/validation split per output class.
    val_paths, val_labels = [], []
    for class_name, files in per_class_paths.items():
        random.shuffle(files)
        n_val = max(1, int(len(files) * args.val_split))
        n_val = min(n_val, len(files) - 1)
        val_files, train_files = files[:n_val], files[n_val:]
        label = class_to_id[class_name]
        train_paths.extend(train_files)
        train_labels.extend([label] * len(train_files))
        val_paths.extend(val_files)
        val_labels.extend([label] * len(val_files))

    if not train_paths or not val_paths:
        raise RuntimeError("Not enough images to create training and validation sets.")

    print(f"\nPlantVillage root: {pv_root.resolve()}")
    print(f"Output classes ({len(class_names)}):")
    print("\n".join(class_names))
    print(f"Training images: {len(train_paths)} | validation images: {len(val_paths)}")

    train_ds = make_dataset(train_paths, train_labels, args.batch_size, True, args.seed)
    val_ds = make_dataset(val_paths, val_labels, args.batch_size, False, args.seed)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    model_path = OUT_DIR / "plant_disease_model.keras"
    model, base = build_model(len(class_names), pretrained=not args.no_pretrained)
    callbacks = [
        tf.keras.callbacks.ModelCheckpoint(str(model_path), monitor="val_accuracy",
                                           save_best_only=True, verbose=1),
        tf.keras.callbacks.EarlyStopping(monitor="val_accuracy", patience=3,
                                         restore_best_weights=True),
        tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.5,
                                             patience=1, verbose=1),
    ]

    model.compile(optimizer=tf.keras.optimizers.Adam(1e-3),
                  loss="categorical_crossentropy", metrics=["accuracy"])
    print("\n== Phase 1: training classifier head ==")
    model.fit(train_ds, validation_data=val_ds, epochs=args.epochs, callbacks=callbacks)

    if args.fine_tune_epochs > 0:
        base.trainable = True
        for layer in base.layers[:-30]:
            layer.trainable = False
        for layer in base.layers:
            if isinstance(layer, layers.BatchNormalization):
                layer.trainable = False
        model.compile(optimizer=tf.keras.optimizers.Adam(1e-5),
                      loss="categorical_crossentropy", metrics=["accuracy"])
        print("\n== Phase 2: fine-tuning ==")
        model.fit(train_ds, validation_data=val_ds,
                  epochs=args.epochs + args.fine_tune_epochs,
                  initial_epoch=args.epochs, callbacks=callbacks)

    best = tf.keras.models.load_model(model_path)
    loss, acc = best.evaluate(val_ds, verbose=0)
    print(f"\nBest model - validation accuracy: {acc * 100:.2f}% (loss {loss:.4f})")

    # Independent PlantDoc test evaluation, only on mapped classes.
    if doc_test.is_dir():
        test_paths, test_labels = [], []
        for doc_class, pv_class in PLANTDOC_TO_PV.items():
            folder = doc_test / doc_class
            if folder.is_dir() and pv_class in class_to_id:
                files = image_files(folder)
                test_paths.extend(files)
                test_labels.extend([class_to_id[pv_class]] * len(files))
        if test_paths:
            test_ds = make_dataset(test_paths, test_labels, args.batch_size, False, args.seed)
            test_loss, test_acc = best.evaluate(test_ds, verbose=0)
            print(f"PlantDoc mapped test accuracy: {test_acc * 100:.2f}% "
                  f"on {len(test_paths)} images from mapped classes.")
        else:
            test_acc = None
            print("[warning] No PlantDoc test images matched the configured label mapping.")
    else:
        test_acc = None
        print(f"[warning] PlantDoc test folder not found: {doc_test.resolve()}")

    with open(OUT_DIR / "class_names.json", "w", encoding="utf-8") as f:
        json.dump(class_names, f, indent=2)
    with open(OUT_DIR / "metadata.json", "w", encoding="utf-8") as f:
        json.dump({
            "version": f"mobilenetv2-plantvillage-plantdoc-{date.today().isoformat()}",
            "val_accuracy": round(float(acc) * 100, 2),
            "plantdoc_mapped_test_accuracy": None if test_acc is None else round(float(test_acc) * 100, 2),
            "num_classes": len(class_names),
            "img_size": IMG_SIZE,
            "pretrained": not args.no_pretrained,
            "plantdoc_mapped_classes": PLANTDOC_TO_PV,
        }, f, indent=2)
    print(f"Saved model to {model_path}\nRun: python app.py")

if __name__ == "__main__":
    main()
