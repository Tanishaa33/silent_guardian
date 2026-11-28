"""Phase 3: Decode, quality-check, and deduplicate downloaded audio files."""

import hashlib
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import soundfile as sf
from tqdm import tqdm

MANIFEST_IN = Path("data/manifest_downloaded.csv")
MANIFEST_CLEAN = Path("data/manifest_clean.csv")
REPORT_OUT = Path("data/cleaning_report.csv")


def _inspect_one(args: tuple[int, str]) -> dict:
    idx, path_str = args
    p = Path(path_str)
    res = {
        "idx": idx,
        "duration": 0.0,
        "sample_rate": 0,
        "channels": 0,
        "rms": 0.0,
        "peak": 0.0,
        "clip_frac": 0.0,
        "sha256": "",
        "decode_ok": False,
        "drop_reason": "",
    }
    try:
        res["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
        try:
            x, sr = sf.read(p, dtype="float32", always_2d=True)
            channels = x.shape[1]
            mono = x.mean(axis=1)
        except Exception:
            import librosa

            mono, sr = librosa.load(p, sr=None, mono=True)
            channels = 1

        if len(mono) == 0 or sr <= 0:
            res["drop_reason"] = "empty"
            return res

        dur = float(len(mono)) / float(sr)
        rms = float(np.sqrt(np.mean(mono * mono)))
        peak = float(np.max(np.abs(mono)))
        clip_frac = float(np.mean(np.abs(mono) >= 0.99))

        res.update(
            {
                "duration": dur,
                "sample_rate": int(sr),
                "channels": int(channels),
                "rms": rms,
                "peak": peak,
                "clip_frac": clip_frac,
                "decode_ok": True,
            }
        )
        if dur < 0.5:
            res["drop_reason"] = "too_short"
        elif rms < 1e-4:
            res["drop_reason"] = "near_silent"
        elif clip_frac > 0.05:
            res["drop_reason"] = "extremely_clipped"
    except Exception as e:
        res["drop_reason"] = f"decode_error:{type(e).__name__}"
    return res


def main() -> None:
    df = pd.read_csv(MANIFEST_IN)
    df = df[df["download_ok"] == True].copy().reset_index(drop=True)  # noqa: E712
    print(f"Inspecting {len(df)} downloaded files...")

    tasks = [(i, str(r["path"])) for i, r in df.iterrows()]
    results = [None] * len(tasks)
    with ProcessPoolExecutor() as ex:
        futs = [ex.submit(_inspect_one, t) for t in tasks]
        for f in tqdm(as_completed(futs), total=len(futs), desc="Cleaning audio"):
            r = f.result()
            results[r["idx"]] = r

    metrics = pd.DataFrame(results).drop(columns=["idx"])
    rep = pd.concat([df, metrics], axis=1)

    # Deduplicate by sha256 among otherwise valid files
    seen_hashes: set[str] = set()
    for i, row in rep.iterrows():
        if row["drop_reason"] == "":
            h = row["sha256"]
            if h in seen_hashes:
                rep.at[i, "drop_reason"] = "duplicate_hash"
            else:
                seen_hashes.add(h)

    rep["keep"] = rep["drop_reason"] == ""
    rep.to_csv(REPORT_OUT, index=False)

    clean = rep[rep["keep"]].drop(columns=["keep", "drop_reason"]).reset_index(drop=True)
    clean.to_csv(MANIFEST_CLEAN, index=False)

    print(f"\nSaved {len(clean)} clean files to {MANIFEST_CLEAN} (report: {REPORT_OUT}).")
    print("\nKept per class:")
    print(clean["label4"].value_counts())
    dropped = rep[~rep["keep"]]
    if not dropped.empty:
        print("\nDrop reasons:")
        print(dropped["drop_reason"].value_counts())


if __name__ == "__main__":
    main()
