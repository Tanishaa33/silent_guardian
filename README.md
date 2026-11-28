# Silent Guardian

**Raspberry Pi acoustic classifier for forest-sound demonstration: bird, chainsaw, gunshot-like sound and background.**

Status: planning and build documentation, v0.1, 28 November 2026.
Audience: ECE undergraduate team building an academic minor project.

> This is a student prototype. It is not a certified security, anti-poaching, wildlife-enforcement or life-safety system. All performance numbers in these documents are **targets or blanks to fill in after testing**. None have been measured yet.

---

## 1. What the project does

A small microphone listens to its surroundings. A Raspberry Pi 4B turns each 1-second slice of sound into a picture of its frequencies (a log-Mel spectrogram), and a small neural network decides what the sound most likely is:

| Class | Meaning |
|---|---|
| `bird` | A bird-like vocalisation. It does **not** name the species. |
| `chainsaw` | A chainsaw-like machine sound. It does not prove illegal logging. |
| `gunshot` | A gunshot-like sudden loud sound. It does not prove a real firearm. |
| `background` | Everything else: wind, rain, speech, fans, silence. |

The `background` class is deliberately added. Without it, every unknown sound would be forced into one of the other three.

## 2. System at a glance

```mermaid
flowchart LR
    S[Sound in the air] --> M[INMP441 I2S microphone]
    M -->|6 wires| PI[Raspberry Pi 4B]
    PI --> F[1 s window: log-Mel features]
    F --> N[TFLite CNN classifier]
    N --> D[Threshold and smoothing]
    D --> L[(Event log: CSV / SQLite)]
    D --> UI[Local dashboard]
    D -->|USB serial, optional| E[ESP32 alert beacon]
    E -.->|Wi-Fi / ESP-NOW, optional| R[Remote receiver]
    SOL[Solar panel] -.-> CH[Solar charge module] -.-> B[Li-ion battery]
```

Dotted lines are optional. The core project is: microphone → Pi → classifier → log and dashboard.

## 3. Which part does what

| Hardware you own | Job in this project |
|---|---|
| Raspberry Pi 4B (4 GB, 32 GB SD) | Runs the classifier, the dashboard and the event log. |
| INMP441 I2S microphone | Turns sound into digital audio. |
| ESP32 | Optional alert beacon (blinks an LED, sends a Wi-Fi message). It does **not** run the classifier in this design. |
| Solar panel DS-A-1.3 (1.3 W, 7.5 V at Pmax) | Optional charging experiment. See the power warning below. |
| Solar charging module | Charges the Li-ion battery from the panel. Model must be confirmed. |
| Li-ion battery 2500 mAh + holder | Stores energy for the ESP32 or small loads. |
| Breadboard and jumper wires | Temporary wiring. |

## 4. Important honest warnings

1. **The Pi 4B cannot run on your solar panel.**
   - A Pi 4B idles around 3 W (about 600 mA at 5 V) and officially needs a 5.1 V, 3 A supply. [Raspberry Pi power notes](https://forums.raspberrypi.com/viewtopic.php?t=351068)
   - Your panel gives at most 1.3 W in perfect sun.
   - Rough numbers: the Pi needs about 72 Wh a day; the panel might give about 3 Wh a day. That is roughly 4%. Your 2500 mAh battery holds about 9.25 Wh, which is a few hours of Pi.
   - Power the Pi from a proper 5 V / 3 A USB-C adapter or power bank. Use the solar parts for the ESP32 or as a charging demo.
2. **Your solar module may not accept your panel.** Some modules accept only about 4.4–6 V; your panel's best-power voltage is 7.5 V and its open-circuit voltage will be higher. Read `06_MISSING_COMPONENTS.md` and check the module name before connecting anything.
3. **The dataset sources differ a lot** (Xeno-canto birds, Rainforest Connection chainsaw clips, synthetic and Kaggle gunshots). A model can learn the recording style instead of the sound. You must test on recordings from your own microphone.
4. **Gunshot detection is experimental.** Only about 88 unique synthetic gunshot clips plus 851 Kaggle clips are in the CSV. Test with recorded playback only. Never use real firearms, blank guns or fireworks.

## 5. Documentation map

| File | Read it when |
|---|---|
| [`01_PRODUCT_REQUIREMENTS.md`](01_PRODUCT_REQUIREMENTS.md) | You need scope, requirements and acceptance tests. |
| [`02_AIML_WORKFLOW.md`](02_AIML_WORKFLOW.md) | You want to understand data → model → deployment. |
| [`03_ROADMAP_SOFTWARE_AIML.md`](03_ROADMAP_SOFTWARE_AIML.md) | You are ready to code, step by step. |
| [`04_ROADMAP_HARDWARE_ELI5.md`](04_ROADMAP_HARDWARE_ELI5.md) | You are about to touch wires. Written for a complete beginner. |
| [`05_ESP32_AND_ALERTS.md`](05_ESP32_AND_ALERTS.md) | You want the ESP32 alert beacon. |
| [`06_MISSING_COMPONENTS.md`](06_MISSING_COMPONENTS.md) | You are deciding what to buy or borrow. |

## 6. Repository layout

```text
silent_guardian/
├── README.md
├── pyproject.toml
├── requirements.lock.txt
├── docs/                      # planning & hardware/software roadmaps
├── dataset/
│   └── combined_shuffled (1).csv
├── data/                      # git-ignored; sync via Google Drive across devices
│   ├── raw/{bird,chainsaw,gunshot,background}/
│   ├── combined_shuffled-1.csv
│   ├── esc50.csv
│   ├── manifest_raw.csv
│   ├── manifest_downloaded.csv
│   ├── manifest_clean.csv     # has: path,label4,group,split,license,source
│   ├── cleaning_report.csv
│   └── features.npz
├── ml/
│   ├── build_manifest.py
│   ├── download_data.py
│   ├── clean_audio.py
│   ├── sg_features.py         # SHARED with pi/. Never edit only one copy.
│   ├── preprocess.py
│   └── train.py
├── artifacts/
│   ├── norm.npy
│   ├── sg.tflite
│   ├── sg_quant.tflite
│   └── sg_keras.keras
├── pi/
│   ├── run_sg.py              # live inference (laptop or Raspberry Pi 4B)
│   ├── dashboard.py           # Streamlit live monitor
│   └── sg_features.py         # identical copy of ml/sg_features.py
├── esp32/
│   └── alert_beacon/
└── results/                   # confusion matrices, test report, event logs
```

## 7. Running locally (Windows / macOS / Linux)

### A. Environment setup (Python 3.11)

**macOS / Linux:**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.lock.txt
```

**Windows (PowerShell):**
```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.lock.txt
```
*(In Windows CMD, activate with `.venv\Scripts\activate.bat`.)*

*(If `pip install -r requirements.lock.txt` fails on a platform-specific wheel between macOS and Windows, install the core dependencies directly instead:)*
```bash
pip install numpy pandas scipy soundfile librosa scikit-learn matplotlib tqdm requests tensorflow sounddevice streamlit
```

### B. Sync `data/` from Google Drive (no re-downloading needed)

The `data/` directory is git-ignored. Download your `data/` folder from Google Drive and place it at the repository root (`silent_guardian/data/`), so `data/features.npz`, `data/manifest_clean.csv`, and `data/raw/` are available locally.

### C. Train & export the model (`ml/train.py`)

With `.venv` activated:
- **If `data/features.npz` is already present (from Google Drive):**
  ```bash
  python ml/train.py
  ```
- **If you want to rebuild features from `data/raw/` first:**
  ```bash
  python ml/clean_audio.py
  python ml/preprocess.py
  python ml/train.py
  ```
Outputs are written to `artifacts/` (`sg.tflite`, `sg_quant.tflite`, `norm.npy`, `sg_keras.keras`) and `results/` (`test_report.txt`, `confusion_matrix.png`, `training_curves.png`).

### D. Run live microphone inference (`pi/run_sg.py`)

**macOS / Linux:**
```bash
PYTHONPATH=pi python pi/run_sg.py
```

**Windows (PowerShell):**
```powershell
$env:PYTHONPATH="pi"; python pi/run_sg.py
```

**Windows (CMD):**
```cmd
set PYTHONPATH=pi && python pi/run_sg.py
```

Optional flags: `--rate 48000` (if your mic requires 48 kHz), `--device <id>`, `--model artifacts/sg_quant.tflite`, `--cooldown 5.0`. Events are logged to `results/events.csv`.

### E. Run the live dashboard (`pi/dashboard.py`)

In a second terminal (with `.venv` activated):
```bash
streamlit run pi/dashboard.py
```
Open `http://localhost:8501` in your browser.

### F. Deploy to Raspberry Pi 4B

1. Follow `docs/04_ROADMAP_HARDWARE_ELI5.md` to wire the INMP441 I2S microphone and verify `arecord`.
2. Copy `artifacts/sg.tflite`, `artifacts/norm.npy`, and `pi/` (`run_sg.py`, `dashboard.py`, `sg_features.py`) to the Pi (`scp`).
3. On the Pi (see `docs/03_ROADMAP_SOFTWARE_AIML.md` Phases 9–11):
   ```bash
   python run_sg.py --model sg.tflite --norm norm.npy --log events.csv
   streamlit run dashboard.py --server.address 0.0.0.0
   ```

## 8. Licences and data

- Birds come from Xeno-canto under mostly CC BY-NC-SA and CC BY-SA licences.
- Chainsaw clips are labelled CC BY-NC 4.0 in your CSV.
- Gunshot rows have a blank licence (synthetic set) or "Unknown" (Kaggle set). Check each source page before publishing anything.
- For an academic project this is workable. Keep an attribution file and do not use the data commercially.

## 9. Credits and references

- Adafruit: [I2S MEMS microphone on Raspberry Pi](https://learn.adafruit.com/adafruit-i2s-mems-microphone-breakout/raspberry-pi-wiring-test)
- DFRobot: [Solar Power Manager for 9V/12V/18V panels](https://www.dfrobot.com/product-1714.html)
- Google: [LiteRT / TensorFlow Lite](https://github.com/google-ai-edge/litert)
- Datasets: Xeno-canto, `rfcx/frugalai` (Hugging Face), Codec-SUPERB gunshot synthetic set, Kaggle gunshot audio dataset.
