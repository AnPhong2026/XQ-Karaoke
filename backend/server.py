import argparse
import asyncio
import json
import multiprocessing
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, List, Literal, Optional

import uvicorn
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

multiprocessing.freeze_support()

import config  # noqa: E402
from model_manager import download_all_models, get_models_status  # noqa: E402
from pipeline.aligner import align_vocals_whisperx  # noqa: E402
from pipeline.pitch_shifter import ensure_shifted_stems, get_shifted_filename  # noqa: E402
from pipeline.renderer import SubtitleStyleConfig, build_ass_file, render_karaoke_video  # noqa: E402
from pipeline.separator import download_from_url, extract_normalized_wav, separate_vocals  # noqa: E402
from ws_manager import progress_manager  # noqa: E402

JOBS_STATE: Dict[str, dict] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    progress_manager.bind_loop(asyncio.get_running_loop())
    yield


app = FastAPI(title="XQ-Karaoke AI Backend", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ModelDownloadRequest(BaseModel):
    whisper_model: str = config.DEFAULT_WHISPER_MODEL
    language: str = "vi"


class WordTiming(BaseModel):
    text: str = Field(..., min_length=1)
    start: float = Field(..., ge=0.0)
    end: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def check_time_order(self):
        if self.end < self.start:
            raise ValueError(f"Mốc kết thúc ({self.end}s) phải >= mốc bắt đầu ({self.start}s).")
        return self


class KaraokeLine(BaseModel):
    words: List[WordTiming] = Field(..., min_length=1)
    singer: Literal["both", "male", "female"] = "both"


class UpdateLyricsRequest(BaseModel):
    lines: List[KaraokeLine]


class KeyShiftRequest(BaseModel):
    semitones: int = Field(..., ge=-6, le=6)
    shift_vocals: bool = True


class StyleOptionsPayload(BaseModel):
    font_name: str = "Be Vietnam Pro"
    font_size: int = Field(default=78, ge=32, le=140)
    color_both: str = "#FFD700"
    color_male: str = "#00AAFF"
    color_female: str = "#FF6699"
    color_inactive: str = "#FFFFFF"
    color_outline: str = "#121212"
    outline_width: float = Field(default=4.0, ge=0.0, le=12.0)
    lead_in: float = Field(default=0.9, ge=0.2, le=3.0)


class RerenderRequest(BaseModel):
    semitones: int = Field(default=0, ge=-6, le=6)
    lines: Optional[List[KaraokeLine]] = None
    style: StyleOptionsPayload = Field(default_factory=StyleOptionsPayload)


def _get_job_or_404(job_id: str) -> dict:
    job = JOBS_STATE.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ Karaoke.")
    return job


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "models_dir": str(config.MODELS_DIR),
        "device": config.get_device_info(),
    }


@app.get("/api/models/status")
def api_models_status(whisper_model: str = config.DEFAULT_WHISPER_MODEL, language: str = "vi"):
    return get_models_status(whisper_model=whisper_model, language=language)


@app.post("/api/models/download")
async def api_download_models(req: ModelDownloadRequest, background_tasks: BackgroundTasks):
    background_tasks.add_task(
        download_all_models,
        channel="models",
        whisper_model=req.whisper_model,
        language=req.language,
    )
    return {"status": "started", "ws_channel": "models"}


def _run_karaoke_pipeline(
    job_id: str,
    work_dir: Path,
    source_file: Optional[Path],
    source_url: Optional[str],
    language: str,
    whisper_model: str,
    custom_lyrics: Optional[str],
) -> None:
    try:
        JOBS_STATE[job_id]["status"] = "running"

        progress_manager.emit_sync(job_id, "prepare", 2.0, "Đang chuẩn bị tệp âm thanh & video...")
        bg_video: Optional[Path] = None
        if source_url:
            bg_video, wav_path = download_from_url(source_url, work_dir)
        elif source_file:
            if source_file.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm"}:
                bg_video = source_file
            wav_path = extract_normalized_wav(source_file, work_dir / "normalized.wav")
        else:
            raise ValueError("Thiếu file đầu vào hoặc đường dẫn URL.")

        JOBS_STATE[job_id]["background_video"] = str(bg_video) if bg_video else None
        JOBS_STATE[job_id]["current_semitones"] = 0
        progress_manager.emit_sync(job_id, "prepare", 10.0, "Chuẩn hóa âm thanh hoàn tất.")

        vocals_path, beat_path = separate_vocals(
            wav_path=wav_path,
            work_dir=work_dir,
            on_progress=lambda r, msg: progress_manager.emit_sync(job_id, "separate", 10.0 + r * 35.0, msg),
        )

        lines = align_vocals_whisperx(
            vocals_path=vocals_path,
            language=language,
            whisper_model=whisper_model,
            custom_lyrics=custom_lyrics,
            on_progress=lambda r, msg: progress_manager.emit_sync(job_id, "align", 45.0 + r * 30.0, msg),
        )
        lyrics_json = work_dir / "lyrics_aligned.json"
        lyrics_json.write_text(json.dumps(lines, indent=2, ensure_ascii=False), encoding="utf-8")

        progress_manager.emit_sync(job_id, "subtitle", 76.0, "Đang tạo hiệu ứng chữ chạy Karaoke (.ASS)...")
        ass_path = build_ass_file(lines, work_dir / "karaoke.ass")
        progress_manager.emit_sync(job_id, "subtitle", 80.0, "Đã tạo xong phụ đề Karaoke.")

        output_mp4 = work_dir / f"XQ-Karaoke_{job_id[:8]}.mp4"
        render_karaoke_video(
            beat_path=beat_path,
            ass_path=ass_path,
            output_mp4=output_mp4,
            background_video=bg_video,
            on_progress=lambda r, msg: progress_manager.emit_sync(job_id, "render", 80.0 + r * 20.0, msg),
        )

        result_files = {
            "video": str(output_mp4),
            "beat": str(beat_path),
            "vocals": str(vocals_path),
            "ass": str(ass_path),
            "lyrics_json": str(lyrics_json),
        }
        JOBS_STATE[job_id].update({"status": "completed", "files": result_files})
        progress_manager.emit_sync(
            job_id,
            stage="done",
            percent=100.0,
            message="Video Karaoke đã sẵn sàng!",
            status="completed",
            extra={"files": result_files},
        )
    except Exception as exc:
        JOBS_STATE[job_id].update({"status": "failed", "error": str(exc)})
        progress_manager.emit_sync(
            job_id,
            stage="error",
            percent=0.0,
            message=f"Xử lý thất bại: {exc}",
            status="failed",
        )


@app.post("/api/jobs/create")
async def create_karaoke_job(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(default=None),
    url: Optional[str] = Form(default=None),
    language: str = Form(default="vi"),
    whisper_model: str = Form(default=config.DEFAULT_WHISPER_MODEL),
    custom_lyrics: Optional[str] = Form(default=None),
):
    if not file and not url:
        raise HTTPException(status_code=400, detail="Cần gửi tệp âm thanh/video hoặc đường dẫn URL.")

    job_id = uuid.uuid4().hex
    work_dir = config.JOBS_DIR / job_id
    work_dir.mkdir(parents=True, exist_ok=True)

    saved_file: Optional[Path] = None
    if file and file.filename:
        saved_file = work_dir / f"input{Path(file.filename).suffix.lower() or '.mp3'}"
        with saved_file.open("wb") as buf:
            shutil.copyfileobj(file.file, buf)

    JOBS_STATE[job_id] = {"job_id": job_id, "status": "queued", "work_dir": str(work_dir)}
    background_tasks.add_task(
        _run_karaoke_pipeline,
        job_id,
        work_dir,
        saved_file,
        url,
        language,
        whisper_model,
        custom_lyrics,
    )
    return {"job_id": job_id, "ws_channel": job_id}


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str):
    return _get_job_or_404(job_id)


@app.get("/api/jobs/{job_id}/lyrics")
def get_job_lyrics(job_id: str):
    job = _get_job_or_404(job_id)
    lyrics_file = Path(job["work_dir"]) / "lyrics_aligned.json"
    if not lyrics_file.exists():
        raise HTTPException(status_code=404, detail="Chưa có dữ liệu đồng bộ lời.")
    return {
        "job_id": job_id,
        "semitones": job.get("current_semitones", 0),
        "lines": json.loads(lyrics_file.read_text(encoding="utf-8")),
    }


@app.put("/api/jobs/{job_id}/lyrics")
def update_job_lyrics(job_id: str, payload: UpdateLyricsRequest):
    job = _get_job_or_404(job_id)
    work_dir = Path(job["work_dir"])
    lyrics_data = [line.model_dump() for line in payload.lines]

    lyrics_file = work_dir / "lyrics_aligned.json"
    lyrics_file.write_text(json.dumps(lyrics_data, indent=2, ensure_ascii=False), encoding="utf-8")

    ass_path = build_ass_file(lyrics_data, work_dir / "karaoke.ass")
    return {"status": "saved", "line_count": len(lyrics_data), "ass_path": str(ass_path)}


def _run_key_shift_task(job_id: str, work_dir: Path, semitones: int, shift_vocals: bool) -> None:
    try:
        _, vocals_path = ensure_shifted_stems(
            work_dir=work_dir,
            semitones=semitones,
            shift_vocals=shift_vocals,
            on_progress=lambda r, msg: progress_manager.emit_sync(job_id, "key_shift", r * 100.0, msg),
        )
        JOBS_STATE[job_id]["current_semitones"] = semitones
        progress_manager.emit_sync(
            job_id,
            stage="key_shift_done",
            percent=100.0,
            message="Đã chuyển tông nhạc thành công!",
            status="completed",
            extra={
                "semitones": semitones,
                "beat_url": f"/api/jobs/{job_id}/audio/instrumental?semitones={semitones}",
                "vocals_url": f"/api/jobs/{job_id}/audio/vocals?semitones={semitones}" if vocals_path else None,
            },
        )
    except Exception as exc:
        progress_manager.emit_sync(job_id, "error", 0.0, f"Lỗi chuyển tông nhạc: {exc}", status="failed")


@app.post("/api/jobs/{job_id}/key-shift")
async def api_key_shift(job_id: str, req: KeyShiftRequest, background_tasks: BackgroundTasks):
    job = _get_job_or_404(job_id)
    work_dir = Path(job["work_dir"])
    if not (work_dir / "instrumental.wav").exists():
        raise HTTPException(status_code=400, detail="Tác vụ chưa hoàn tất tách nhạc nền.")

    background_tasks.add_task(_run_key_shift_task, job_id, work_dir, req.semitones, req.shift_vocals)
    return {"status": "started", "job_id": job_id, "semitones": req.semitones, "ws_channel": job_id}


@app.get("/api/jobs/{job_id}/audio/{stem}")
def stream_stem_audio(job_id: str, stem: Literal["instrumental", "vocals"], semitones: int = 0):
    job = _get_job_or_404(job_id)
    work_dir = Path(job["work_dir"])
    target = work_dir / get_shifted_filename(stem, semitones)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Chưa có tệp âm thanh cho tông này.")
    return FileResponse(target, media_type="audio/wav", filename=target.name)


def _run_fast_rerender(job_id: str, work_dir: Path, req: RerenderRequest) -> None:
    try:
        JOBS_STATE[job_id]["status"] = "rerendering"
        lyrics_file = work_dir / "lyrics_aligned.json"

        if req.lines is not None:
            lines_data = [line.model_dump() for line in req.lines]
            lyrics_file.write_text(json.dumps(lines_data, indent=2, ensure_ascii=False), encoding="utf-8")
        else:
            if not lyrics_file.exists():
                raise FileNotFoundError("Không tìm thấy tệp lời lyrics_aligned.json.")
            lines_data = json.loads(lyrics_file.read_text(encoding="utf-8"))

        beat_path, _ = ensure_shifted_stems(
            work_dir=work_dir,
            semitones=req.semitones,
            shift_vocals=False,
            on_progress=lambda r, msg: progress_manager.emit_sync(job_id, "key_shift", 5.0 + r * 20.0, msg),
        )
        JOBS_STATE[job_id]["current_semitones"] = req.semitones

        progress_manager.emit_sync(job_id, "subtitle", 27.0, "Đang cập nhật hiệu ứng chữ Karaoke (.ASS)...")
        style_cfg = SubtitleStyleConfig(**req.style.model_dump())
        ass_path = build_ass_file(lines_data, work_dir / "karaoke.ass", style_cfg=style_cfg)

        bg_raw = JOBS_STATE[job_id].get("background_video")
        bg_video = Path(bg_raw) if bg_raw and Path(bg_raw).exists() else None
        key_tag = f"_key{req.semitones:+d}" if req.semitones != 0 else ""
        output_mp4 = work_dir / f"XQ-Karaoke_{job_id[:8]}{key_tag}.mp4"

        render_karaoke_video(
            beat_path=beat_path,
            ass_path=ass_path,
            output_mp4=output_mp4,
            background_video=bg_video,
            on_progress=lambda r, msg: progress_manager.emit_sync(job_id, "render", 30.0 + r * 70.0, msg),
        )

        JOBS_STATE[job_id]["status"] = "completed"
        JOBS_STATE[job_id].setdefault("files", {})["video"] = str(output_mp4)
        JOBS_STATE[job_id]["files"]["ass"] = str(ass_path)
        JOBS_STATE[job_id]["files"]["beat"] = str(beat_path)

        progress_manager.emit_sync(
            job_id,
            stage="done",
            percent=100.0,
            message="Đã xuất lại Video Karaoke thành công!",
            status="completed",
            extra={"semitones": req.semitones, "video_url": f"/api/jobs/{job_id}/download/video"},
        )
    except Exception as exc:
        JOBS_STATE[job_id]["status"] = "failed"
        progress_manager.emit_sync(job_id, "error", 0.0, f"Lỗi xuất lại video: {exc}", status="failed")


@app.post("/api/jobs/{job_id}/rerender")
async def api_fast_rerender(job_id: str, req: RerenderRequest, background_tasks: BackgroundTasks):
    job = _get_job_or_404(job_id)
    work_dir = Path(job["work_dir"])
    if not (work_dir / "instrumental.wav").exists():
        raise HTTPException(status_code=400, detail="Không thể re-render khi chưa có tệp nhạc nền.")

    background_tasks.add_task(_run_fast_rerender, job_id, work_dir, req)
    return {"status": "started", "job_id": job_id, "semitones": req.semitones, "ws_channel": job_id}


@app.get("/api/jobs/{job_id}/download/{asset}")
def download_job_asset(job_id: str, asset: str):
    job = _get_job_or_404(job_id)
    if job.get("status") != "completed":
        raise HTTPException(status_code=404, detail="Tác vụ chưa hoàn tất.")
    file_path = job["files"].get(asset)
    if not file_path or not Path(file_path).exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp yêu cầu.")
    return FileResponse(file_path, filename=Path(file_path).name)


@app.websocket("/ws/{channel_id}")
async def websocket_progress(websocket: WebSocket, channel_id: str):
    await progress_manager.connect(channel_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        progress_manager.disconnect(channel_id, websocket)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
