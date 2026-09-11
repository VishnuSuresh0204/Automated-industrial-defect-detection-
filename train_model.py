"""
Trains a binary defect classifier (Defective vs Non-Defective) using
transfer learning on MobileNetV2.

Expected dataset layout:

    dataset/
        train/
            defective/
                img001.jpg
                ...
            non_defective/
                img101.jpg
                ...
        val/
            defective/
                ...
            non_defective/
                ...

Run:
    python train_model.py --data_dir ./dataset --epochs 15 --out ./model

Outputs:
    model/defect_model.keras   - the trained model
    model/class_labels.json    - {"0": "Non-Defective", "1": "Defective"}
"""

import argparse
import json
import os

import tensorflow as tf
from tensorflow.keras import layers, models
from tensorflow.keras.applications import MobileNetV2
from tensorflow.keras.applications.mobilenet_v2 import preprocess_input

IMG_SIZE = (224, 224)
BATCH_SIZE = 32


def build_datasets(data_dir):
    train_dir = os.path.join(data_dir, "train")
    val_dir = os.path.join(data_dir, "val")

    train_ds = tf.keras.utils.image_dataset_from_directory(
        train_dir,
        image_size=IMG_SIZE,
        batch_size=BATCH_SIZE,
        label_mode="binary",
        shuffle=True,
    )
    val_ds = tf.keras.utils.image_dataset_from_directory(
        val_dir,
        image_size=IMG_SIZE,
        batch_size=BATCH_SIZE,
        label_mode="binary",
        shuffle=False,
    )

    class_names = train_ds.class_names  # e.g. ["defective", "non_defective"] (alphabetical)

    # Light augmentation to help with small industrial datasets
    augmentation = tf.keras.Sequential([
        layers.RandomFlip("horizontal"),
        layers.RandomRotation(0.08),
        layers.RandomZoom(0.1),
        layers.RandomContrast(0.1),
    ])

    def prep(ds, training):
        ds = ds.map(lambda x, y: (preprocess_input(tf.cast(x, tf.float32)), y))
        if training:
            ds = ds.map(lambda x, y: (augmentation(x, training=True), y))
        return ds.prefetch(tf.data.AUTOTUNE)

    return prep(train_ds, True), prep(val_ds, False), class_names


def build_model():
    base = MobileNetV2(input_shape=IMG_SIZE + (3,), include_top=False, weights="imagenet")
    base.trainable = False  # freeze for initial training

    inputs = tf.keras.Input(shape=IMG_SIZE + (3,))
    x = base(inputs, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.3)(x)
    outputs = layers.Dense(1, activation="sigmoid")(x)

    model = models.Model(inputs, outputs)
    model.compile(
        optimizer=tf.keras.optimizers.Adam(1e-3),
        loss="binary_crossentropy",
        metrics=["accuracy", tf.keras.metrics.AUC(name="auc")],
    )
    return model, base


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data_dir", default="./dataset")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--fine_tune_epochs", type=int, default=5)
    parser.add_argument("--out", default="./model")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)

    train_ds, val_ds, class_names = build_datasets(args.data_dir)
    model, base = build_model()

    print(f"Class order from folder names: {class_names}")
    print("Stage 1: training the classification head (base frozen)...")
    model.fit(train_ds, validation_data=val_ds, epochs=args.epochs)

    # Stage 2: unfreeze the top layers of the base model and fine-tune
    # at a low learning rate. Helps squeeze out extra accuracy once the
    # head has converged.
    print("Stage 2: fine-tuning the top of the base model...")
    base.trainable = True
    for layer in base.layers[:-30]:
        layer.trainable = False

    model.compile(
        optimizer=tf.keras.optimizers.Adam(1e-5),
        loss="binary_crossentropy",
        metrics=["accuracy", tf.keras.metrics.AUC(name="auc")],
    )
    model.fit(train_ds, validation_data=val_ds, epochs=args.fine_tune_epochs)

    val_loss, val_acc, val_auc = model.evaluate(val_ds)
    print(f"Final validation — accuracy: {val_acc:.4f}, AUC: {val_auc:.4f}")

    model_path = os.path.join(args.out, "defect_model.keras")
    model.save(model_path)
    print(f"Saved model to {model_path}")

    # class_names come from image_dataset_from_directory in alphabetical
    # order of the subfolder names, index 0/1 maps to sigmoid output.
    # With folders "defective" / "non_defective" alphabetically:
    # index 0 = "defective", index 1 = "non_defective"
    label_map = {str(i): name for i, name in enumerate(class_names)}
    labels_path = os.path.join(args.out, "class_labels.json")
    with open(labels_path, "w") as f:
        json.dump(label_map, f, indent=2)
    print(f"Saved class label mapping to {labels_path}: {label_map}")


if __name__ == "__main__":
    main()