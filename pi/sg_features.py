"""Shared audio feature extraction for Silent Guardian (training and Raspberry Pi).

Keep ml/sg_features.py and pi/sg_features.py identical.
"""

import librosa
import numpy as np

SR = 16000
N = 16000  # 1.0 second window


def logmel(x: np.ndarray) -> np.ndarray:
    """Convert a 1.0 s mono 16 kHz audio window to a (64, 63) log-Mel spectrogram."""
    x = np.asarray(x, dtype=np.float32)
    x = x - np.mean(x)
    rms = np.sqrt(np.mean(x * x)) + 1e-8
    x = np.clip(x * min(10.0, 0.1 / rms), -1.0, 1.0)
    m = librosa.feature.melspectrogram(
        y=x,
        sr=SR,
        n_fft=1024,
        hop_length=256,
        n_mels=64,
        fmin=50,
        fmax=8000,
        power=2.0,
    )
    return librosa.power_to_db(m, ref=1.0, top_db=80).astype(np.float32)
