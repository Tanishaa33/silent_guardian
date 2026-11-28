"""Phase 6 & 8: Train baseline + CNN classifier, evaluate, and export TFLite."""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import tensorflow as tf
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from tensorflow.keras import layers as L

FEATURES_PATH = Path("data/features.npz")
ARTIFACTS_DIR = Path("artifacts")
RESULTS_DIR = Path("results")
SEED = 42


def set_seeds() -> None:
    np.random.seed(SEED)
    tf.random.set_seed(SEED)


def build_cnn() -> tf.keras.Model:
    m = tf.keras.Sequential(
        [
            L.Input((64, 63, 1)),
            L.Conv2D(16, 3, padding="same", activation="relu"),
            L.BatchNormalization(),
            L.MaxPool2D(2),
            L.Conv2D(32, 3, padding="same", activation="relu"),
            L.BatchNormalization(),
            L.MaxPool2D(2),
            L.Conv2D(64, 3, padding="same", activation="relu"),
            L.BatchNormalization(),
            L.MaxPool2D(2),
            L.GlobalAveragePooling2D(),
            L.Dropout(0.3),
            L.Dense(4),
        ]
    )
    m.compile(
        optimizer="adam",
        loss=tf.keras.losses.SparseCategoricalCrossentropy(from_logits=True),
        metrics=["accuracy"],
    )
    return m


def save_confusion_matrix(cm: np.ndarray, labels: list[str], out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(labels)), labels=labels, rotation=30, ha="right")
    ax.set_yticks(range(len(labels)), labels=labels)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("Test Confusion Matrix")
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center", color="black")
    fig.colorbar(im, ax=ax)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def save_training_curves(history: tf.keras.callbacks.History, out_path: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
    ax1.plot(history.history["loss"], label="train")
    ax1.plot(history.history["val_loss"], label="val")
    ax1.set_title("Loss")
    ax1.legend()
    ax2.plot(history.history["accuracy"], label="train")
    ax2.plot(history.history["val_accuracy"], label="val")
    ax2.set_title("Accuracy")
    ax2.legend()
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def check_tflite_parity(keras_model: tf.keras.Model, tflite_path: Path, X_te: np.ndarray) -> float:
    it = tf.lite.Interpreter(model_path=str(tflite_path))
    it.allocate_tensors()
    inp = it.get_input_details()[0]
    out = it.get_output_details()[0]

    keras_logits = keras_model.predict(X_te, verbose=0)
    tflite_logits = []
    for i in range(len(X_te)):
        it.set_tensor(inp["index"], X_te[i : i + 1].astype(np.float32))
        it.invoke()
        tflite_logits.append(it.get_tensor(out["index"])[0])
    tflite_logits = np.array(tflite_logits)
    max_diff = float(np.max(np.abs(keras_logits - tflite_logits)))
    keras_pred = keras_logits.argmax(axis=1)
    tflite_pred = tflite_logits.argmax(axis=1)
    agree = float(np.mean(keras_pred == tflite_pred))
    print(f"TFLite ({tflite_path.name}) parity: max_abs_diff={max_diff:.6f}, pred_agreement={agree:.4f}")
    return agree


def main() -> None:
    set_seeds()
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    d = np.load(FEATURES_PATH, allow_pickle=False)
    X_raw, y, s = d["X"], d["y"], d["split"]
    labels = [str(x) for x in d["labels"]]

    tr, va, te = s == "train", s == "val", s == "test"
    mu = float(X_raw[tr].mean())
    sd = float(X_raw[tr].std()) + 1e-8
    np.save(ARTIFACTS_DIR / "norm.npy", np.array([mu, sd], dtype=np.float32))
    print(f"Saved norm.npy: mu={mu:.4f}, sd={sd:.4f}")

    X = ((X_raw - mu) / sd)[..., None].astype(np.float32)

    # 1. Baseline: band mean + std -> Logistic Regression
    X_stat = np.concatenate([X_raw.mean(axis=2), X_raw.std(axis=2)], axis=1)
    clf = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=SEED)
    clf.fit(X_stat[tr], y[tr])
    base_pred = clf.predict(X_stat[te])
    base_f1 = f1_score(y[te], base_pred, average="macro")
    print(f"\nBaseline (LogReg on band stats) test macro-F1: {base_f1:.4f}")

    # 2. CNN
    cw = {i: float(len(y[tr])) / (len(labels) * max(1, int((y[tr] == i).sum()))) for i in range(len(labels))}
    print("Class weights:", cw)

    m = build_cnn()
    hist = m.fit(
        X[tr],
        y[tr],
        validation_data=(X[va], y[va]),
        epochs=60,
        batch_size=64,
        class_weight=cw,
        callbacks=[
            tf.keras.callbacks.EarlyStopping(
                monitor="val_loss", patience=8, restore_best_weights=True
            )
        ],
        verbose=2,
    )
    m.save(ARTIFACTS_DIR / "sg_keras.keras")
    save_training_curves(hist, RESULTS_DIR / "training_curves.png")

    # Evaluate CNN on test
    logits_te = m.predict(X[te], verbose=0)
    y_pred = logits_te.argmax(axis=1)
    cnn_f1 = f1_score(y[te], y_pred, average="macro")
    report = classification_report(y[te], y_pred, target_names=labels, digits=4)
    cm = confusion_matrix(y[te], y_pred)

    report_text = (
        f"Baseline (LogReg) test macro-F1: {base_f1:.4f}\n"
        f"CNN test macro-F1: {cnn_f1:.4f}\n\n"
        f"Classification Report (CNN, test split):\n{report}\n"
        f"Confusion Matrix:\n{cm}\n"
    )
    (RESULTS_DIR / "test_report.txt").write_text(report_text)
    save_confusion_matrix(cm, labels, RESULTS_DIR / "confusion_matrix.png")
    print("\n" + report_text)

    # Convert to TFLite (float32 + dynamic-range quantized)
    conv = tf.lite.TFLiteConverter.from_keras_model(m)
    tflite_bytes = conv.convert()
    tflite_path = ARTIFACTS_DIR / "sg.tflite"
    tflite_path.write_bytes(tflite_bytes)
    print(f"Saved {tflite_path} ({len(tflite_bytes) / 1024:.1f} KB)")

    conv_q = tf.lite.TFLiteConverter.from_keras_model(m)
    conv_q.optimizations = [tf.lite.Optimize.DEFAULT]
    tflite_q_bytes = conv_q.convert()
    tflite_q_path = ARTIFACTS_DIR / "sg_quant.tflite"
    tflite_q_path.write_bytes(tflite_q_bytes)
    print(f"Saved {tflite_q_path} ({len(tflite_q_bytes) / 1024:.1f} KB)")

    check_tflite_parity(m, tflite_path, X[te])
    check_tflite_parity(m, tflite_q_path, X[te])


if __name__ == "__main__":
    main()
