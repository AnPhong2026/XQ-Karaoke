import os
import sys
import tempfile
from pathlib import Path


def get_appdata_dir() -> Path:
    """Lấy thư mục lưu dữ liệu chuẩn của XQ-Karaoke theo từng hệ điều hành."""
    env_override = os.environ.get("XQ_MODELS_DIR")
    if env_override:
        return Path(env_override).parent

    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "XQ-Karaoke"


APP_DIR = get_appdata_dir()
MODELS_DIR = Path(os.environ.get("XQ_MODELS_DIR", APP_DIR / "models"))
TORCH_CACHE_DIR = MODELS_DIR / "torch"
HF_CACHE_DIR = MODELS_DIR / "huggingface"
JOBS_DIR = Path(tempfile.gettempdir()) / "xq_karaoke_jobs"

for _d in (APP_DIR, MODELS_DIR, TORCH_CACHE_DIR, HF_CACHE_DIR, JOBS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Đặt trước khi import torch / demucs / whisperx
os.environ["TORCH_HOME"] = str(TORCH_CACHE_DIR)
os.environ["HF_HOME"] = str(HF_CACHE_DIR)
os.environ["HUGGINGFACE_HUB_CACHE"] = str(HF_CACHE_DIR / "hub")
os.environ["XDG_CACHE_HOME"] = str(MODELS_DIR)
os.environ["PYTHONUTF8"] = "1"

FFMPEG_BIN = os.environ.get("XQ_FFMPEG_PATH", "ffmpeg")
FFPROBE_BIN = os.environ.get("XQ_FFPROBE_PATH", "ffprobe")
YTDLP_BIN = os.environ.get("XQ_YTDLP_PATH", "yt-dlp")
RUBBERBAND_BIN = os.environ.get("XQ_RUBBERBAND_PATH", "rubberband")

# Tự động thêm thư mục chứa binary (ffmpeg.exe, rubberband.exe) vào PATH
for _bin_path in (FFMPEG_BIN, FFPROBE_BIN, YTDLP_BIN, RUBBERBAND_BIN):
    _p = Path(_bin_path)
    if _p.is_file():
        _bin_dir = str(_p.parent)
        if _bin_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = _bin_dir + os.pathsep + os.environ.get("PATH", "")

DEMUCS_MODEL_NAME = "htdemucs_ft"
DEFAULT_WHISPER_MODEL = "medium"


def get_device_info() -> dict:
    """Kiểm tra GPU CUDA khả dụng để chọn thiết bị xử lý tối ưu."""
    import torch

    has_cuda = torch.cuda.is_available()
    return {
        "device": "cuda" if has_cuda else "cpu",
        "compute_type": "float16" if has_cuda else "int8",
        "gpu_name": torch.cuda.get_device_name(0) if has_cuda else None,
    }
