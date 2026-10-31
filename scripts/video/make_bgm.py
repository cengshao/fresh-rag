"""生成 3 分钟版的无版权环境垫乐（原创合成，无外部素材）。"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 48000
DURATION = 200.0
CHORDS = [
    (220.00, 261.63, 329.63),  # Am
    (174.61, 220.00, 261.63),  # F
    (261.63, 329.63, 392.00),  # C
    (196.00, 246.94, 293.66),  # G
]
CHORD_SEC = 8.0
OUT = Path(r"D:/桌面/高校迎新/results/video-3min/bgm.wav")


def chord_at(t: float) -> tuple[float, float, float]:
    return CHORDS[int(t // CHORD_SEC) % len(CHORDS)]


def envelope(t: float, chord_start: float) -> float:
    x = t - chord_start
    attack = min(1.0, x / 1.8)
    release = min(1.0, max(0.0, (CHORD_SEC - x) / 1.8))
    return max(0.0, min(attack, release))


def main() -> None:
    n = int(SR * DURATION)
    t = np.arange(n) / SR
    left = np.zeros(n, dtype=np.float64)
    for f in (0.0, 0.35):
        chord = np.array([chord_at(x) for x in t])
        env = np.array([envelope(x, (x // CHORD_SEC) * CHORD_SEC) for x in t])
        for i, freq in enumerate((0, 1, 2)):
            left += 0.055 * np.sin(2 * np.pi * (chord[:, i] + f) * t) * env
    # 轻微低通，去掉高频毛刺；再叠一个低八度铺底
    kernel = np.ones(48) / 48
    left = np.convolve(left, kernel, mode="same")
    bass = np.sin(2 * np.pi * 110.0 * t) * 0.025
    left = left + bass
    # 整体淡入淡出
    fade = int(SR * 2.0)
    left[:fade] *= np.linspace(0, 1, fade)
    left[-fade:] *= np.linspace(1, 0, fade)
    peak = np.max(np.abs(left)) or 1.0
    left = left / peak * 0.18
    right = np.roll(left, int(SR * 0.012))
    stereo = np.stack([left, right], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT), "wb") as fh:
        fh.setnchannels(2)
        fh.setsampwidth(2)
        fh.setframerate(SR)
        fh.writeframes(pcm.tobytes())
    print(f"written {OUT}")


if __name__ == "__main__":
    main()
