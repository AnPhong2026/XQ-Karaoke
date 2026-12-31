import subprocess
from pathlib import Path
from typing import Callable, Tuple
import numpy as np
import soundfile as sf
import torch

from config import DEMUCS_MODEL_NAME, FFMPEG_BIN, YTDLP_BIN, get_device_info


def download_from_url(url: str, work_dir: Path) -> Tuple[Path, Path]:
    """Tải video MP4 từ YouTube/URL bằng yt-dlp."""
    out_tpl = str(work_dir / "source_video.%(ext)s")
    cmd = [
        YTDLP_BIN,
        "-f", "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format", "mp4",
        "-o", out_tpl,
        url,
    ]
    if Path(FFMPEG_BIN).is_file():
        cmd.extend(["--ffmpeg-location", str(Path(FFMPEG_BIN).parent)])

    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    video_path = work_dir / "source_video.mp4"
    audio_path = extract_normalized_wav(video_path, work_dir / "normalized.wav")
    return video_path, audio_path


def extract_normalized_wav(input_media: Path, output_wav: Path) -> Path:
    """Chuẩn hóa về WAV Stereo 44.1kHz + cân bằng âm lượng -14 LUFS."""
    cmd = [
        FFMPEG_BIN, "-y",
        "-i", str(input_media),
        "-vn",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-ar", "44100",
        "-ac", "2",
        "-c:a", "pcm_s16le",
        str(output_wav),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output_wav


def separate_vocals(
    wav_path: Path,
    work_dir: Path,
    on_progress: Callable[[float, str], None],
) -> Tuple[Path, Path]:
    """Tách giọng hát (vocals.wav) và nhạc nền (instrumental.wav) bằng Demucs v4."""
    from demucs.apply import apply_model
    from demucs.audio import convert_audio
    from demucs.pretrained import get_model

    dev = get_device_info()["device"]
    on_progress(0.05, f"Đang nạp mô hình {DEMUCS_MODEL_NAME} ({dev.upper()})...")

    model = get_model(DEMUCS_MODEL_NAME)
    model.to(dev)
    model.eval()

    data, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    wav_tensor = torch.from_numpy(data.T)
    wav_tensor = convert_audio(wav_tensor, sr, model.samplerate, model.audio_channels)

    ref = wav_tensor.mean(0)
    wav_norm = (wav_tensor - ref.mean()) / (ref.std() + 1e-8)

    on_progress(0.20, "Đang tách giọng ca sĩ và nhạc beat bằng AI...")

    with torch.no_grad():
        sources = apply_model(
            model,
            wav_norm[None],
            device=dev,
            shifts=1,
            split=True,
            overlap=0.25,
            progress=False,
        )[0]

    sources = sources * (ref.std() + 1e-8) + ref.mean()
    sources = sources.cpu().numpy()

    on_progress(0.85, "Đang xuất track Vocals và Instrumental...")

    vocal_idx = model.sources.index("vocals")
    vocals = np.clip(sources[vocal_idx], -1.0, 1.0)
    instrumental = np.clip(
        np.sum([sources[i] for i in range(len(model.sources)) if i != vocal_idx], axis=0),
        -1.0,
        1.0,
    )

    vocals_path = work_dir / "vocals.wav"
    beat_path = work_dir / "instrumental.wav"

    sf.write(str(vocals_path), vocals.T, model.samplerate, subtype="PCM_16")
    sf.write(str(beat_path), instrumental.T, model.samplerate, subtype="PCM_16")

    del model, sources, wav_tensor, wav_norm
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    on_progress(1.0, "Tách giọng hoàn tất!")
    return vocals_path, beat_path
