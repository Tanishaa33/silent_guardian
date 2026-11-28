"""Download audio files for data/manifest_raw.csv into data/raw/<class>/."""

import argparse
import os
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests
from tqdm import tqdm

MANIFEST_IN = Path("data/manifest_raw.csv")
MANIFEST_OUT = Path("data/manifest_downloaded.csv")
RAW_DIR = Path("data/raw")
ESC50_ZIP_URL = "https://github.com/karolpiczak/ESC-50/archive/refs/heads/master.zip"


def download_esc50_background(df: pd.DataFrame) -> None:
    """Download ESC-50 archive once and extract needed background WAVs."""
    bg = df[df["label4"] == "background"]
    if bg.empty:
        return

    needed = {}
    for _, r in bg.iterrows():
        rel = str(r["filename"])  # esc50/1-100032-A-0.wav
        dest = RAW_DIR / "background" / rel
        if not (dest.exists() and dest.stat().st_size > 0):
            needed[Path(rel).name] = dest

    if not needed:
        print(f"[background] All {len(bg)} files already present.")
        return

    zip_path = Path("data/_tmp_esc50.zip")
    if not zip_path.exists():
        print(f"[background] Downloading ESC-50 zip (~600 MB) for {len(needed)} files...")
        with requests.get(ESC50_ZIP_URL, stream=True, timeout=120) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length", 0))
            with open(zip_path, "wb") as f, tqdm(total=total, unit="B", unit_scale=True, desc="ESC-50") as pbar:
                for chunk in resp.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
                    pbar.update(len(chunk))

    print("[background] Extracting selected WAV files...")
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            if member.endswith(".wav") and "/audio/" in member:
                fname = Path(member).name
                if fname in needed:
                    dest = needed[fname]
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)

    zip_path.unlink(missing_ok=True)
    print(f"[background] Done. Remaining missing: {sum(not p.exists() for p in needed.values())}")


def _fetch_url(url: str, dest: Path, timeout: int = 30) -> bool:
    """Download a single URL to dest with retries."""
    if dest.exists() and dest.stat().st_size > 0:
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=timeout, allow_redirects=True)
            if r.status_code == 200 and len(r.content) > 0:
                dest.write_bytes(r.content)
                return True
            if r.status_code in (429, 503):
                time.sleep(2.0 * (attempt + 1))
        except Exception:
            time.sleep(1.0 * (attempt + 1))
    return False


def download_gunshots(df: pd.DataFrame) -> None:
    """Download Codec-SUPERB original_*.wav and Kaggle gunshot-audio-dataset."""
    gs = df[df["label4"] == "gunshot"]
    if gs.empty:
        return

    # 1. Codec-SUPERB originals (repo stores them in parquet on Hugging Face)
    syn = gs[gs["url"].str.contains("Codec-SUPERB", na=False)]
    syn_missing = {}
    for _, r in syn.iterrows():
        dest = RAW_DIR / "gunshot" / "synth" / str(r["filename"])
        if not (dest.exists() and dest.stat().st_size > 0):
            syn_missing[str(r["filename"])] = dest

    if syn_missing:
        print(f"[gunshot/synth] Loading {len(syn_missing)} Codec-SUPERB originals from HF...")
        try:
            from datasets import Audio, load_dataset

            hf_token = os.environ.get("HF_TOKEN")
            ds = load_dataset(
                "Codec-SUPERB/gunshot_triangulation_synth",
                data_files={"original": "data/original-*.parquet"},
                split="original",
                token=hf_token,
            )
            ds = ds.cast_column("audio", Audio(decode=False))
            target_names = sorted(syn_missing.keys())
            saved = 0
            for idx, row in enumerate(ds):
                aud = row.get("audio") or {}
                if idx < len(target_names) and aud.get("bytes"):
                    dest = syn_missing[target_names[idx]]
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(aud["bytes"])
                    saved += 1
            print(f"[gunshot/synth] Saved {saved}/{len(syn_missing)} files.")
        except Exception as e:
            print(f"[gunshot/synth] Skipped ({type(e).__name__}: {e})")
    else:
        print(f"[gunshot/synth] All {len(syn)} files already present.")

    # 2. Kaggle gunshot-audio-dataset
    kag = gs[gs["url"].str.contains("kaggle.com", na=False)]
    kag_missing = []
    for _, r in kag.iterrows():
        dest = RAW_DIR / "gunshot" / str(r["primary_label"]) / str(r["filename"])
        if not (dest.exists() and dest.stat().st_size > 0):
            kag_missing.append((str(r["primary_label"]), str(r["filename"]), dest))

    if kag_missing:
        tmp_dir = Path("data/_tmp_kaggle_gunshot")
        if not tmp_dir.exists() or not any(tmp_dir.rglob("*.wav")):
            tmp_dir.mkdir(parents=True, exist_ok=True)
            print("[gunshot/kaggle] Downloading via Kaggle API...")
            from kaggle.api.kaggle_api_extended import KaggleApi
            api = KaggleApi()
            api.authenticate()
            api.dataset_download_files("emrahaydemr/gunshot-audio-dataset", path=str(tmp_dir), unzip=True)

        # Index extracted wavs by (folder_hint, filename) and filename
        all_wavs = list(tmp_dir.rglob("*.wav"))
        by_name = {}
        for p in all_wavs:
            by_name.setdefault(p.name, []).append(p)

        copied = 0
        for plabel, fname, dest in kag_missing:
            weapon = plabel.replace("gunshot_", "").strip().lower()
            candidates = by_name.get(fname, [])
            chosen = None
            for c in candidates:
                if weapon in c.parent.name.lower():
                    chosen = c
                    break
            if chosen is None and candidates:
                chosen = candidates[0]
            if chosen is not None:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(chosen, dest)
                copied += 1
        shutil.rmtree(tmp_dir, ignore_errors=True)
        print(f"[gunshot/kaggle] Copied {copied}/{len(kag_missing)} files.")
    else:
        print(f"[gunshot/kaggle] All {len(kag)} files already present.")


def download_chainsaw(df: pd.DataFrame) -> None:
    """Download rfcx/frugalai chainsaw clips using Hugging Face datasets."""
    cs = df[df["label4"] == "chainsaw"]
    if cs.empty:
        return

    needed = {}
    for _, r in cs.iterrows():
        fname = str(r["filename"])
        dest = RAW_DIR / "chainsaw" / fname
        if not (dest.exists() and dest.stat().st_size > 0):
            needed[fname] = dest

    if not needed:
        print(f"[chainsaw] All {len(cs)} files already present.")
        return

    hf_token = os.environ.get("HF_TOKEN")
    if not hf_token:
        raise RuntimeError("HF_TOKEN environment variable is required for rfcx/frugalai.")

    from datasets import Audio, get_dataset_split_names, load_dataset

    splits = get_dataset_split_names("rfcx/frugalai", token=hf_token)
    print(f"[chainsaw] Streaming rfcx/frugalai splits {splits} for {len(needed)} files...")
    saved = 0
    for split in splits:
        if not needed:
            break
        ds = load_dataset("rfcx/frugalai", split=split, streaming=True, token=hf_token)
        ds = ds.cast_column("audio", Audio(decode=False))
        for row in tqdm(ds, desc=f"rfcx/frugalai ({split})"):
            ap = row["audio"].get("path") or ""
            fname = Path(ap).name
            if fname in needed:
                dest = needed.pop(fname)
                dest.parent.mkdir(parents=True, exist_ok=True)
                b = row["audio"].get("bytes")
                if b:
                    dest.write_bytes(b)
                    saved += 1
                elif ap and Path(ap).exists():
                    shutil.copy2(ap, dest)
                    saved += 1
            if not needed:
                break
    print(f"[chainsaw] Saved {saved} files. Remaining missing: {len(needed)}")


def download_birds(
    df: pd.DataFrame,
    max_workers: int = 8,
    limit: int | None = None,
    per_species: int | None = None,
) -> None:
    """Download Xeno-canto bird clips with polite rate limiting."""
    birds = df[df["label4"] == "bird"]
    if per_species is not None:
        birds = birds.groupby("primary_label", sort=False).head(per_species)
    if limit is not None:
        birds = birds.head(limit)
    if birds.empty:
        return

    tasks = []
    for _, r in birds.iterrows():
        dest = RAW_DIR / "bird" / str(r["filename"])
        if not (dest.exists() and dest.stat().st_size > 0):
            xc_id = str(int(r["xc"])) if pd.notna(r["xc"]) else str(r["url"]).rstrip("/").split("/")[-1]
            tasks.append((f"https://xeno-canto.org/{xc_id}/download", dest))

    if not tasks:
        print(f"[bird] All {len(birds)} requested files already present.")
        return

    print(f"[bird] Downloading {len(tasks)} Xeno-canto clips (workers={max_workers})...")
    ok = 0
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(_fetch_url, u, d, 45) for u, d in tasks]
        for f in tqdm(as_completed(futs), total=len(futs), desc="Xeno-canto"):
            if f.result():
                ok += 1
    print(f"[bird] Downloaded {ok}/{len(tasks)} files.")


def update_manifest_paths(df: pd.DataFrame) -> None:
    """Record local file paths and existence status in MANIFEST_OUT."""
    paths = []
    exists = []
    for _, r in df.iterrows():
        lbl = str(r["label4"])
        fn = str(r["filename"])
        if lbl == "background":
            p = RAW_DIR / "background" / fn
        elif lbl == "chainsaw":
            p = RAW_DIR / "chainsaw" / fn
        elif lbl == "bird":
            p = RAW_DIR / "bird" / fn
        elif "Codec-SUPERB" in str(r["url"]):
            p = RAW_DIR / "gunshot" / "synth" / fn
        else:
            p = RAW_DIR / "gunshot" / str(r["primary_label"]) / fn
        ok = p.exists() and p.stat().st_size > 0
        paths.append(str(p) if ok else "")
        exists.append(ok)

    df = df.copy()
    df["path"] = paths
    df["download_ok"] = exists
    df.to_csv(MANIFEST_OUT, index=False)
    print(f"\nUpdated {MANIFEST_OUT}: {sum(exists)}/{len(df)} files present on disk.")
    print(df.groupby("label4")["download_ok"].value_counts().unstack(fill_value=0))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--classes", nargs="+", default=["background", "gunshot", "chainsaw", "bird"])
    ap.add_argument("--bird-limit", type=int, default=None, help="Optional limit on bird clips to download")
    ap.add_argument("--bird-per-species", type=int, default=None, help="Optional cap per bird species")
    ap.add_argument("--bird-workers", type=int, default=8)
    args = ap.parse_args()

    df = pd.read_csv(MANIFEST_IN)
    if "background" in args.classes:
        download_esc50_background(df)
    if "gunshot" in args.classes:
        download_gunshots(df)
    if "chainsaw" in args.classes:
        download_chainsaw(df)
    if "bird" in args.classes:
        download_birds(
            df,
            max_workers=args.bird_workers,
            limit=args.bird_limit,
            per_species=args.bird_per_species,
        )

    update_manifest_paths(df)


if __name__ == "__main__":
    main()
