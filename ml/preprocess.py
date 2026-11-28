"""Phase 5: Group-aware 70/15/15 split and log-Mel feature extraction."""

import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import librosa
import numpy as np
import pandas as pd
import soundfile as sf
from sklearn.model_selection import StratifiedShuffleSplit
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sg_features import N, SR, logmel  # noqa: E402

MANIFEST_CLEAN = Path("data/manifest_clean.csv")
FEATURES_OUT = Path("data/features.npz")
LABELS = ["background", "bird", "chainsaw", "gunshot"]
LABEL_TO_ID = {lbl: i for i, lbl in enumerate(LABELS)}
SEED = 42


def assign_group_splits(df: pd.DataFrame) -> pd.DataFrame:
    """Split by unique group (70% train / 15% val / 15% test), stratified by label4."""
    grp_df = df.groupby("group", as_index=False)["label4"].first()
    groups = grp_df["group"].values
    y_grp = grp_df["label4"].values

    sss1 = StratifiedShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED)
    tr_idx, tmp_idx = next(sss1.split(groups, y_grp))

    sss2 = StratifiedShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED)
    va_sub, te_sub = next(sss2.split(groups[tmp_idx], y_grp[tmp_idx]))
    va_idx, te_idx = tmp_idx[va_sub], tmp_idx[te_sub]

    split_map = {}
    for i in tr_idx:
        split_map[groups[i]] = "train"
    for i in va_idx:
        split_map[groups[i]] = "val"
    for i in te_idx:
        split_map[groups[i]] = "test"

    df = df.copy()
    df["split"] = df["group"].map(split_map)

    # Assert zero group leakage
    for a, b in [("train", "val"), ("train", "test"), ("val", "test")]:
        ga = set(df[df["split"] == a]["group"])
        gb = set(df[df["split"] == b]["group"])
        assert ga.isdisjoint(gb), f"Group leakage between {a} and {b}!"

    return df


def _load_mono_16k(path_str: str) -> np.ndarray:
    try:
        x, sr = sf.read(path_str, dtype="float32", always_2d=True)
        x = x.mean(axis=1)
    except Exception:
        x, sr = librosa.load(path_str, sr=None, mono=True)
        x = x.astype(np.float32)
    if sr != SR:
        x = librosa.resample(x, orig_sr=sr, target_sr=SR).astype(np.float32)
    return x


def _pad_or_slice(x: np.ndarray, start: int, length: int = N) -> np.ndarray:
    end = start + length
    if start < 0:
        pad_left = -start
        chunk = x[0:max(0, end)]
        out = np.pad(chunk, (pad_left, max(0, length - pad_left - len(chunk))))
        return out[:length]
    chunk = x[start:end]
    if len(chunk) < length:
        chunk = np.pad(chunk, (0, length - len(chunk)))
    return chunk


def _extract_windows_for_file(args: tuple[str, str, str]) -> tuple[list[np.ndarray], int, str]:
    path_str, label, split = args
    y_id = LABEL_TO_ID[label]
    try:
        x = _load_mono_16k(path_str)
    except Exception:
        return [], y_id, split

    if len(x) < SR // 2:
        return [], y_id, split

    windows: list[np.ndarray] = []
    if label == "bird":
        hop = SR // 2  # 0.5 s
        if len(x) <= N:
            candidates = [_pad_or_slice(x, 0)]
        else:
            candidates = [x[s : s + N] for s in range(0, len(x) - N + 1, hop)]
        # Keep the 6 loudest windows per recording
        candidates.sort(key=lambda w: float(np.mean(w * w)), reverse=True)
        windows = candidates[:6]
    elif label == "chainsaw":
        hop = SR  # 1.0 s
        if len(x) <= N:
            windows = [_pad_or_slice(x, 0)]
        else:
            windows = [x[s : s + N] for s in range(0, len(x) - N + 1, hop)][:3]
    elif label == "gunshot":
        peak_idx = int(np.argmax(np.abs(x)))
        # Center 1 s window with peak ~0.25 s in (4000 samples)
        start = max(0, min(peak_idx - 4000, max(0, len(x) - N)))
        windows = [_pad_or_slice(x, start)]
    else:  # background
        hop = SR  # 1.0 s
        if len(x) <= N:
            windows = [_pad_or_slice(x, 0)]
        else:
            windows = [x[s : s + N] for s in range(0, len(x) - N + 1, hop)][:5]

    feats = [logmel(w) for w in windows]
    return feats, y_id, split


def main() -> None:
    df = pd.read_csv(MANIFEST_CLEAN)
    df = assign_group_splits(df)
    df.to_csv(MANIFEST_CLEAN, index=False)

    print("Files per split and class:")
    print(df.groupby(["split", "label4"]).size().unstack(fill_value=0))

    tasks = [(str(r["path"]), str(r["label4"]), str(r["split"])) for _, r in df.iterrows()]
    all_X: list[np.ndarray] = []
    all_y: list[int] = []
    all_split: list[str] = []

    with ProcessPoolExecutor() as ex:
        futs = [ex.submit(_extract_windows_for_file, t) for t in tasks]
        for f in tqdm(as_completed(futs), total=len(futs), desc="Extracting log-Mel"):
            feats, y_id, sp = f.result()
            for feat in feats:
                all_X.append(feat)
                all_y.append(y_id)
                all_split.append(sp)

    X = np.stack(all_X, axis=0).astype(np.float32)
    y = np.array(all_y, dtype=np.int64)
    split = np.array(all_split)

    assert X.shape[1:] == (64, 63), f"Unexpected feature shape: {X.shape}"
    np.savez_compressed(FEATURES_OUT, X=X, y=y, split=split, labels=np.array(LABELS))
    print(f"\nSaved {FEATURES_OUT}: X={X.shape}, y={y.shape}")

    summary = pd.DataFrame({"split": split, "label": [LABELS[i] for i in y]})
    print("\nWindows per split and class:")
    print(summary.groupby(["split", "label"]).size().unstack(fill_value=0))


if __name__ == "__main__":
    main()
