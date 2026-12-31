import json
from tqdm import tqdm as original_tqdm

from config import (
    DEMUCS_MODEL_NAME,
    DEFAULT_WHISPER_MODEL,
    HF_CACHE_DIR,
    MODELS_DIR,
    TORCH_CACHE_DIR,
    get_device_info,
)
from ws_manager import progress_manager

MANIFEST_FILE = MODELS_DIR / "installed_models.json"


def _load_manifest() -> dict:
    if MANIFEST_FILE.exists():
        try:
            return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_manifest(data: dict) -> None:
    MANIFEST_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def get_models_status(whisper_model: str = DEFAULT_WHISPER_MODEL, language: str = "vi") -> dict:
    manifest = _load_manifest()
    demucs_ready = manifest.get("demucs") == DEMUCS_MODEL_NAME and any(TORCH_CACHE_DIR.rglob("*.th"))
    whisper_ready = manifest.get("whisper") == whisper_model and any(HF_CACHE_DIR.rglob("*.bin"))
    align_ready = language in manifest.get("align_languages", [])

    return {
        "ready": demucs_ready and whisper_ready and align_ready,
        "models_dir": str(MODELS_DIR),
        "device": get_device_info(),
        "components": {
            "demucs": {"name": DEMUCS_MODEL_NAME, "installed": demucs_ready},
            "whisper": {"name": whisper_model, "installed": whisper_ready},
            "aligner": {"language": language, "installed": align_ready},
        },
    }


def _make_ws_tqdm(channel: str, stage: str, base_pct: float, span_pct: float, label: str):
    class WebSocketTqdm(original_tqdm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._last_emit = -1.0

        def update(self, n=1):
            res = super().update(n)
            if self.total and self.total > 0:
                ratio = min(1.0, self.n / self.total)
                pct = base_pct + ratio * span_pct
                if pct - self._last_emit >= 0.5 or ratio >= 1.0:
                    self._last_emit = pct
                    mb_done = self.n / (1024 * 1024)
                    mb_total = self.total / (1024 * 1024)
                    progress_manager.emit_sync(
                        channel=channel,
                        stage=stage,
                        percent=pct,
                        message=f"{label} ({mb_done:.1f} / {mb_total:.1f} MB)",
                    )
            return res

    return WebSocketTqdm


def download_all_models(
    channel: str = "models",
    whisper_model: str = DEFAULT_WHISPER_MODEL,
    language: str = "vi",
) -> None:
    import torch.hub
    import whisperx
    import huggingface_hub.utils.tqdm as hf_tqdm_mod
    from demucs.pretrained import get_model as get_demucs_model

    manifest = _load_manifest()
    dev_info = get_device_info()

    try:
        # 1. Demucs (0% - 40%)
        progress_manager.emit_sync(channel, "demucs", 1.0, f"Đang tải mô hình tách giọng {DEMUCS_MODEL_NAME}...")
        ws_tqdm_demucs = _make_ws_tqdm(channel, "demucs", 2.0, 38.0, f"Tải Demucs ({DEMUCS_MODEL_NAME})")
        orig_torch_tqdm = getattr(torch.hub, "tqdm", original_tqdm)
        torch.hub.tqdm = ws_tqdm_demucs
        try:
            _ = get_demucs_model(DEMUCS_MODEL_NAME)
        finally:
            torch.hub.tqdm = orig_torch_tqdm

        manifest["demucs"] = DEMUCS_MODEL_NAME
        _save_manifest(manifest)

        # 2. WhisperX (40% - 80%)
        progress_manager.emit_sync(channel, "whisper", 40.0, f"Đang tải mô hình Whisper ({whisper_model})...")
        ws_tqdm_whisper = _make_ws_tqdm(channel, "whisper", 42.0, 38.0, f"Tải WhisperX ({whisper_model})")
        orig_hf_tqdm = hf_tqdm_mod.tqdm
        hf_tqdm_mod.tqdm = ws_tqdm_whisper
        try:
            model = whisperx.load_model(
                whisper_model,
                device=dev_info["device"],
                compute_type=dev_info["compute_type"],
                download_root=str(HF_CACHE_DIR),
            )
            del model
        finally:
            hf_tqdm_mod.tqdm = orig_hf_tqdm

        manifest["whisper"] = whisper_model
        _save_manifest(manifest)

        # 3. Forced Alignment model (80% - 100%)
        progress_manager.emit_sync(channel, "aligner", 80.0, f"Đang tải bộ căn chỉnh từng từ ({language})...")
        ws_tqdm_align = _make_ws_tqdm(channel, "aligner", 82.0, 17.0, f"Tải bộ căn chỉnh ({language})")
        hf_tqdm_mod.tqdm = ws_tqdm_align
        try:
            align_model, _ = whisperx.load_align_model(
                language_code=language,
                device=dev_info["device"],
                model_dir=str(HF_CACHE_DIR),
            )
            del align_model
        finally:
            hf_tqdm_mod.tqdm = orig_hf_tqdm

        langs = set(manifest.get("align_languages", []))
        langs.add(language)
        manifest["align_languages"] = sorted(langs)
        _save_manifest(manifest)

        progress_manager.emit_sync(
            channel=channel,
            stage="done",
            percent=100.0,
            message="Hoàn tất cài đặt toàn bộ mô hình AI!",
            status="completed",
        )
    except Exception as exc:
        progress_manager.emit_sync(
            channel=channel,
            stage="error",
            percent=0.0,
            message=f"Lỗi tải mô hình AI: {exc}",
            status="failed",
        )
        raise
