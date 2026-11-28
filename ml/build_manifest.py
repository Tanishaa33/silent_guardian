"""Build data/manifest_raw.csv from data/combined_shuffled-1.csv."""

import re
from pathlib import Path
import pandas as pd

CSV_IN = Path("data/combined_shuffled-1.csv")
CSV_OUT = Path("data/manifest_raw.csv")


def main() -> None:
    d = pd.read_csv(CSV_IN)
    d["xc"] = d["url"].str.extract(r"xeno-canto\.org/(\d+)")[0]

    # Drop Xeno-canto IDs with conflicting species labels (38 rows)
    bad = d.dropna(subset=["xc"]).groupby("xc")["primary_label"].nunique()
    d = d[~d["xc"].isin(bad[bad > 1].index)]

    def label4(r: pd.Series) -> str:
        p = str(r["primary_label"])
        if p == "chainsaw":
            return "chainsaw"
        if p.startswith("gunshot"):
            return "gunshot"
        if p == "background":
            return "background"
        return "bird"

    d["label4"] = d.apply(label4, axis=1)

    # Keep only original_* files for Codec-SUPERB synthetic gunshots
    syn = (d["label4"] == "gunshot") & d["url"].str.contains("Codec-SUPERB", na=False)
    d = d[~syn | d["filename"].str.startswith("original_")]

    def group(r: pd.Series) -> str:
        lbl = r["label4"]
        fn = str(r["filename"])
        url = str(r["url"])
        if lbl == "bird":
            return f"xc_{r['xc']}"
        if lbl == "chainsaw":
            return re.sub(r"_\d+-\d+\.wav$", "", fn)
        if lbl == "background":
            # ESC-50 filename format: esc50/{fold}-{src_file}-{take}-{target}.wav
            base = fn.split("/")[-1]
            parts = base.split("-")
            src_id = parts[1] if len(parts) >= 2 else base
            return f"esc50_{src_id}"
        if "Codec-SUPERB" in url:
            m = re.search(r"_(\d+)\.wav", fn)
            return "syn_" + (m.group(1) if m else fn)
        return "kaggle_" + fn

    d["group"] = d.apply(group, axis=1)

    # Cap each bird species at 60 clips
    bird = d[d["label4"] == "bird"].groupby("primary_label").head(60)
    d = pd.concat([bird, d[d["label4"] != "bird"]]).reset_index(drop=True)

    assert d["group"].notna().all() and (d["group"].str.len() > 0).all(), "Empty group found!"

    d.to_csv(CSV_OUT, index=False)
    print(f"Saved {len(d)} rows to {CSV_OUT}")
    print("\nClass counts:")
    print(d["label4"].value_counts())
    print("\nUnique groups per class:")
    print(d.groupby("label4")["group"].nunique())


if __name__ == "__main__":
    main()
