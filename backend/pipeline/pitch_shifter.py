from pathlib import Path
from typing import Callable, Optional, Tuple
import numpy as np
import pyrubberband as pyrb
import soundfile as sf

MIN_SEMITONES = -6
MAX_SEMITONES = 6


def validate_semitones(semitones: int) -> int:
    if not (MIN_SEMITONES <= semitones <= MAX_SEMITONES):
        raise ValueError(f"Số bán cung phải nằm trong khoảng từ {MIN_SEMITONES} đến {MAX_SEMITONES}.")
    return int(semitones)


def get_shifted_filename(stem_name: str, semitones: int) -> str:
    if semitones == 0:
        return f"{stem_name}.wav"
    sign = "+" if semitones > 0 else ""
    return f"{stem_name}_key_{sign}{semitones}.wav"


def _shift_single_file(
    src_wav: Path,
    dst_wav: Path,
    semitones: int,
    preserve_formant: bool = False,
) -> Path:
    if semitones == 0:
        return src_wav
    if dst_wav.exists():
        return dst_wav

    audio, sr = sf.read(str(src_wav), dtype="float32", always_2d=True)
    rbargs = {"--formant": ""} if preserve_formant else {}
    shifted = pyrb.pitch_shift(audio, sr, n_steps=float(semitones), rbargs=rbargs)
    shifted = np.clip(shifted, -1.0, 1.0)
    sf.write(str(dst_wav), shifted, sr, subtype="PCM_16")
    return dst_wav


def ensure_shifted_stems(
    work_dir: Path,
    semitones: int,
    shift_vocals: bool = True,
    on_progress: Optional[Callable[[float, str], None]] = None,
) -> Tuple[Path, Optional[Path]]:
    semitones = validate_semitones(semitones)
    orig_beat = work_dir / "instrumental.wav"
    orig_vocals = work_dir / "vocals.wav"

    if not orig_beat.exists():
        raise FileNotFoundError("Không tìm thấy tệp nhạc beat gốc (instrumental.wav).")

    if semitones == 0:
        if on_progress:
            on_progress(1.0, "Sử dụng tông nhạc gốc (0 bán cung).")
        return orig_beat, (orig_vocals if orig_vocals.exists() else None)

    label = f"+{semitones}" if semitones > 0 else str(semitones)
    dst_beat = work_dir / get_shifted_filename("instrumental", semitones)
    dst_vocals: Optional[Path] = None

    if on_progress:
        on_progress(0.15, f"Đang chuyển tông nhạc Beat ({label} bán cung)...")
    _shift_single_file(orig_beat, dst_beat, semitones, preserve_formant=False)

    if shift_vocals and orig_vocals.exists():
        if on_progress:
            on_progress(0.60, f"Đang chuyển tông giọng hát mẫu ({label} bán cung)...")
        dst_vocals = work_dir / get_shifted_filename("vocals", semitones)
        _shift_single_file(orig_vocals, dst_vocals, semitones, preserve_formant=True)

    if on_progress:
        on_progress(1.0, f"Hoàn tất chuyển tông ({label} bán cung)!")
    return dst_beat, dst_vocals
