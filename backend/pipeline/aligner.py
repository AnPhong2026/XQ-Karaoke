import gc
from pathlib import Path
from typing import Callable, Dict, List, Optional
import torch

from config import DEFAULT_WHISPER_MODEL, HF_CACHE_DIR, get_device_info


def _split_into_karaoke_lines(words: List[Dict], max_words: int = 8, max_gap: float = 1.6) -> List[Dict]:
    lines: List[Dict] = []
    current: List[Dict] = []

    for w in words:
        if "start" not in w or "end" not in w:
            continue
        item = {
            "text": w["word"].strip(),
            "start": round(float(w["start"]), 3),
            "end": round(float(w["end"]), 3),
        }
        if not item["text"]:
            continue

        should_break = False
        if current:
            gap = item["start"] - current[-1]["end"]
            if len(current) >= max_words or gap >= max_gap:
                should_break = True

        if should_break:
            lines.append({"words": current, "singer": "both"})
            current = [item]
        else:
            current.append(item)

    if current:
        lines.append({"words": current, "singer": "both"})
    return lines


def align_vocals_whisperx(
    vocals_path: Path,
    language: str = "vi",
    whisper_model: str = DEFAULT_WHISPER_MODEL,
    custom_lyrics: Optional[str] = None,
    on_progress: Optional[Callable[[float, str], None]] = None,
) -> List[Dict]:
    import whisperx

    dev_info = get_device_info()
    device = dev_info["device"]
    compute_type = dev_info["compute_type"]

    def report(ratio: float, msg: str) -> None:
        if on_progress:
            on_progress(ratio, msg)

    report(0.05, f"Đang nạp WhisperX ({whisper_model})...")
    audio = whisperx.load_audio(str(vocals_path))

    model = whisperx.load_model(
        whisper_model,
        device=device,
        compute_type=compute_type,
        language=language,
        download_root=str(HF_CACHE_DIR),
    )

    report(0.25, "Đang phân tích giọng hát thành văn bản...")
    result = model.transcribe(audio, batch_size=8 if device == "cuda" else 4, language=language)
    segments = result.get("segments", [])

    del model
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    if custom_lyrics and custom_lyrics.strip() and segments:
        user_lines = [ln.strip() for ln in custom_lyrics.splitlines() if ln.strip()]
        if len(user_lines) == len(segments):
            for seg, clean_text in zip(segments, user_lines):
                seg["text"] = clean_text

    report(0.65, "Đang căn chỉnh mốc thời gian từng chữ (Forced Alignment)...")
    align_model, metadata = whisperx.load_align_model(
        language_code=language,
        device=device,
        model_dir=str(HF_CACHE_DIR),
    )
    aligned = whisperx.align(
        segments,
        align_model,
        metadata,
        audio,
        device,
        return_char_alignments=False,
    )

    del align_model
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    all_words: List[Dict] = []
    for seg in aligned.get("segments", []):
        for w in seg.get("words", []):
            if "start" in w and "end" in w:
                all_words.append(w)

    lines = _split_into_karaoke_lines(all_words)
    report(1.0, f"Đã đồng bộ thành công {len(lines)} câu hát!")
    return lines
