import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

from config import FFMPEG_BIN, FFPROBE_BIN, get_device_info


@dataclass
class SubtitleStyleConfig:
    font_name: str = "Be Vietnam Pro"
    font_size: int = 78
    color_both: str = "#FFD700"
    color_male: str = "#00AAFF"
    color_female: str = "#FF6699"
    color_inactive: str = "#FFFFFF"
    color_outline: str = "#121212"
    outline_width: float = 4.0
    lead_in: float = 0.9


def hex_to_ass_color(hex_color: str) -> str:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return "&H0000D7FF"
    r, g, b = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H00{b.upper()}{g.upper()}{r.upper()}"


def _fmt_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs == 100:
        s += 1
        cs = 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _build_ass_header(cfg: SubtitleStyleConfig) -> str:
    c_both = hex_to_ass_color(cfg.color_both)
    c_male = hex_to_ass_color(cfg.color_male)
    c_female = hex_to_ass_color(cfg.color_female)
    c_idle = hex_to_ass_color(cfg.color_inactive)
    c_out = hex_to_ass_color(cfg.color_outline)
    fn = cfg.font_name
    fs = cfg.font_size
    ow = cfg.outline_width

    return f"""[Script Info]
Title: XQ-Karaoke
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TopBoth,{fn},{fs},{c_both},{c_idle},{c_out},&H80000000,-1,0,0,0,100,100,0,0,1,{ow},2,2,80,80,165,1
Style: BotBoth,{fn},{fs},{c_both},{c_idle},{c_out},&H80000000,-1,0,0,0,100,100,0,0,1,{ow},2,2,80,80,65,1
Style: TopMale,{fn},{fs},{c_male},{c_idle},{c_out},&H80000000,-1,0,0,0,100,100,0,0,1,{ow},2,2,80,80,165,1
Style: BotMale,{fn},{fs},{c_male},{c_idle},{c_out},&H80000000,-1,0,0,0,100,100,0,0,1,{ow},2,2,80,80,65,1
Style: TopFemale,{fn},{fs},{c_female},{c_idle},{c_out},&H80000000,-1,0,0,0,100,100,0,0,1,{ow},2,2,80,80,165,1
Style: BotFemale,{fn},{fs},{c_female},{c_idle},{c_out},&H80000000,-1,0,0,0,100,100,0,0,1,{ow},2,2,80,80,65,1
Style: Countdown,Arial,58,{c_both},{c_idle},{c_out},&H80000000,-1,0,0,0,100,100,12,0,1,3,1,2,80,80,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass_file(
    lines: List[Dict],
    ass_path: Path,
    style_cfg: Optional[SubtitleStyleConfig] = None,
) -> Path:
    cfg = style_cfg or SubtitleStyleConfig()
    events: List[str] = []
    prev_line_end = 0.0

    for idx, line in enumerate(lines):
        words = line.get("words", [])
        if not words:
            continue

        words = sorted(words, key=lambda item: float(item["start"]))
        singer = line.get("singer", "both")
        pos = "Top" if idx % 2 == 0 else "Bot"
        suffix = {"male": "Male", "female": "Female"}.get(singer, "Both")
        style = f"{pos}{suffix}"

        first_start = float(words[0]["start"])
        last_end = float(words[-1]["end"])

        if first_start - prev_line_end >= 4.5 and first_start >= 3.2:
            cd_start = first_start - 3.0
            events.append(
                f"Dialogue: 1,{_fmt_time(cd_start)},{_fmt_time(first_start)},"
                f"Countdown,,0,0,0,,{{\kf100}}● {{\kf100}}● {{\kf100}}●"
            )

        disp_start = max(0.0, first_start - cfg.lead_in)
        disp_end = last_end + 0.45
        init_delay = max(0, int(round((first_start - disp_start) * 100)))

        parts = [f"{{\k{init_delay}}}"] if init_delay > 0 else []
        cursor = first_start
        for w in words:
            w_start = float(w["start"])
            w_end = max(w_start + 0.02, float(w["end"]))
            gap_cs = max(0, int(round((w_start - cursor) * 100)))
            dur_cs = max(1, int(round((w_end - w_start) * 100)))
            if gap_cs > 0:
                parts.append(f"{{\k{gap_cs}}}")
            parts.append(f"{{\kf{dur_cs}}}{w['text']} ")
            cursor = w_end

        text_body = "".join(parts).strip()
        events.append(
            f"Dialogue: 0,{_fmt_time(disp_start)},{_fmt_time(disp_end)},"
            f"{style},,0,0,0,,{{\fad(200,200)}}{text_body}"
        )
        prev_line_end = last_end

    ass_path.write_text(_build_ass_header(cfg) + "\n".join(events), encoding="utf-8-sig")
    return ass_path


def get_audio_duration(audio_path: Path) -> float:
    cmd = [
        FFPROBE_BIN, "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return max(1.0, float(out))


def render_karaoke_video(
    beat_path: Path,
    ass_path: Path,
    output_mp4: Path,
    background_video: Optional[Path] = None,
    on_progress: Optional[Callable[[float, str], None]] = None,
) -> Path:
    total_sec = get_audio_duration(beat_path)
    use_nvenc = get_device_info()["device"] == "cuda"

    work_dir = ass_path.parent
    ass_filename = ass_path.name

    vcodec_args = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19"]
        if use_nvenc
        else ["-c:v", "libx264", "-preset", "fast", "-crf", "19"]
    )

    if background_video and background_video.exists():
        cmd = [
            FFMPEG_BIN, "-y",
            "-stream_loop", "-1", "-i", str(background_video),
            "-i", str(beat_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-vf", f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,eq=brightness=-0.12,ass={ass_filename}",
            *vcodec_args,
            "-r", "30",
            "-c:a", "aac", "-b:a", "320k",
            "-shortest",
            "-progress", "pipe:1", "-nostats",
            str(output_mp4),
        ]
    else:
        filter_complex = (
            f"color=c=#0d1117:s=1920x1080:r=30[bg];"
            f"[0:a]showwaves=s=1920x220:mode=cline:colors=#00d7ff@0.65:rate=30[waves];"
            f"[bg][waves]overlay=0:430,ass={ass_filename}[v]"
        )
        cmd = [
            FFMPEG_BIN, "-y",
            "-i", str(beat_path),
            "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "0:a:0",
            *vcodec_args,
            "-c:a", "aac", "-b:a", "320k",
            "-shortest",
            "-progress", "pipe:1", "-nostats",
            str(output_mp4),
        ]

    proc = subprocess.Popen(
        cmd,
        cwd=str(work_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            raw = line.split("=", 1)[1]
            if raw.isdigit():
                cur_sec = int(raw) / 1_000_000.0
                ratio = min(0.99, cur_sec / total_sec)
                if on_progress:
                    on_progress(ratio, f"Đang xuất Video MP4 ({int(ratio * 100)}%)...")

    ret = proc.wait()
    if ret != 0:
        err = proc.stderr.read() if proc.stderr else ""
        raise RuntimeError(f"FFmpeg xuất video thất bại (mã {ret}): {err[-500:]}")

    if on_progress:
        on_progress(1.0, "Xuất Video Karaoke thành công!")
    return output_mp4
