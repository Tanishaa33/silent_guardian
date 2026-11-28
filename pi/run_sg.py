"""Phase 10: Real-time audio classification loop (works on laptop and Raspberry Pi 4B)."""

import argparse
import csv
import time
from collections import deque
from pathlib import Path

import librosa
import numpy as np
import sounddevice as sd

try:
    from ai_edge_litert.interpreter import Interpreter
except ImportError:
    try:
        from tflite_runtime.interpreter import Interpreter
    except ImportError:
        import tensorflow as tf

        Interpreter = tf.lite.Interpreter

from sg_features import N, SR, logmel

LABELS = ["background", "bird", "chainsaw", "gunshot"]
THRESH = {"bird": 0.75, "chainsaw": 0.85, "gunshot": 0.90}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="artifacts/sg.tflite")
    ap.add_argument("--norm", default="artifacts/norm.npy")
    ap.add_argument("--log", default="results/events.csv")
    ap.add_argument("--rate", type=int, default=SR, help="Capture sample rate (e.g. 16000 or 48000)")
    ap.add_argument("--device", default=None, help="Optional sounddevice input device index or name")
    ap.add_argument("--cooldown", type=float, default=5.0, help="Cooldown seconds per class")
    ap.add_argument("--esp32-port", default=None, help="Optional serial port for ESP32 alerts")
    args = ap.parse_args()

    mu, sd_ = np.load(args.norm)
    it = Interpreter(model_path=args.model)
    it.allocate_tensors()
    inp, out = it.get_input_details()[0], it.get_output_details()[0]

    ser = None
    if args.esp32_port:
        import serial

        ser = serial.Serial(args.esp32_port, 115200, timeout=1)
        time.sleep(2)

    cap_n = args.rate  # 1.0 s buffer at capture rate
    buf: deque[float] = deque(maxlen=cap_n)

    def cb(indata, frames, t, status):
        if status:
            print("Audio status:", status)
        buf.extend(indata[:, 0])

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = open(log_path, "a", newline="")
    writer = csv.writer(log_f)

    recent: deque[str] = deque(maxlen=2)
    last_alert: dict[str, float] = {}

    print(f"Listening at {args.rate} Hz (model={args.model})... Press Ctrl+C to stop.")
    try:
        with sd.InputStream(
            samplerate=args.rate,
            channels=1,
            blocksize=args.rate // 4,
            device=args.device,
            callback=cb,
        ):
            while True:
                time.sleep(0.5)
                if len(buf) < cap_n:
                    continue

                t0 = time.time()
                x = np.array(buf, dtype=np.float32)
                if args.rate != SR:
                    x = librosa.resample(x, orig_sr=args.rate, target_sr=SR).astype(np.float32)
                x = x[-N:]

                f = ((logmel(x) - mu) / sd_)[None, :, :, None].astype(np.float32)
                it.set_tensor(inp["index"], f)
                it.invoke()
                z = it.get_tensor(out["index"])[0]
                p = np.exp(z - z.max())
                p /= p.sum()

                k = int(p.argmax())
                name = LABELS[k]
                conf = float(p[k])
                ok = name != "background" and conf >= THRESH[name]
                recent.append(name if ok else "none")
                ms = (time.time() - t0) * 1000.0

                # Gunshots can be brief (single window); bird/chainsaw require 2 consecutive windows
                triggered = False
                if ok and name == "gunshot":
                    triggered = True
                elif len(recent) == 2 and recent[0] == recent[1] != "none":
                    triggered = True

                now = time.time()
                if triggered and (now - last_alert.get(name, 0.0) >= args.cooldown):
                    last_alert[name] = now
                    ts = time.strftime("%Y-%m-%d %H:%M:%S")
                    writer.writerow([ts, name, f"{conf:.3f}", f"{ms:.0f}"])
                    log_f.flush()
                    print(f"[{ts}] {name.upper():8s} conf={conf:.2f} ({ms:.0f} ms)")
                    if ser is not None:
                        ser.write(f"ALERT,{name},{conf:.2f}\n".encode())
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        log_f.close()
        if ser is not None:
            ser.close()


if __name__ == "__main__":
    main()
