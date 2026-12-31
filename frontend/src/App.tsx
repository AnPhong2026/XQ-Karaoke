import React, { useEffect, useRef, useState } from "react";
import {
  Download,
  Loader2,
  Mic2,
  Music,
  Play,
  Pause,
  RefreshCw,
  Sliders,
  Sparkles,
  Upload,
  Volume2,
} from "lucide-react";
import { KaraokeLine, ProgressEvent, StyleOptions } from "./types";

const DEFAULT_STYLE: StyleOptions = {
  font_name: "Be Vietnam Pro",
  font_size: 78,
  color_both: "#FFD700",
  color_male: "#00AAFF",
  color_female: "#FF6699",
  color_inactive: "#FFFFFF",
  color_outline: "#121212",
  outline_width: 4,
  lead_in: 0.9,
};

export default function App() {
  const [apiBase, setApiBase] = useState<string>("http://127.0.0.1:8000");
  const [modelsReady, setModelsReady] = useState<boolean | null>(null);
  const [deviceName, setDeviceName] = useState<string>("CPU");
  const [modelProgress, setModelProgress] = useState<ProgressEvent | null>(null);

  // Input form
  const [file, setFile] = useState<File | null>(null);
  const [youtubeUrl, setYoutubeUrl] = useState<string>("");
  const [language, setLanguage] = useState<string>("vi");
  const [customLyrics, setCustomLyrics] = useState<string>("");

  // Active Job state
  const [jobId, setJobId] = useState<string | null>(null);
  const [jobProgress, setJobProgress] = useState<ProgressEvent | null>(null);
  const [lines, setLines] = useState<KaraokeLine[]>([]);
  const [semitones, setSemitones] = useState<number>(0);
  const [style, setStyle] = useState<StyleOptions>(DEFAULT_STYLE);

  // Preview audio player (Beat + Vocal Guide dual-track)
  const beatAudioRef = useRef<HTMLAudioElement | null>(null);
  const vocalAudioRef = useRef<HTMLAudioElement | null>(null);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const [vocalVolume, setVocalVolume] = useState<number>(0.25);
  const [beatSrc, setBeatSrc] = useState<string>("");
  const [vocalSrc, setVocalSrc] = useState<string>("");

  // 1. Kết nối Electron để lấy đúng cổng Python AI Sidecar
  useEffect(() => {
    const init = async () => {
      let base = "http://127.0.0.1:8000";
      if (window.xqApi?.getBackendUrl) {
        base = await window.xqApi.getBackendUrl();
      }
      setApiBase(base);
      try {
        const res = await fetch(`${base}/api/models/status?language=vi`);
        const data = await res.json();
        setModelsReady(Boolean(data.ready));
        setDeviceName(data.device?.gpu_name || data.device?.device?.toUpperCase() || "CPU");
      } catch {
        setModelsReady(false);
      }
    };
    init();
  }, []);

  // Cập nhật âm lượng giọng hát mẫu (Vocal Guide)
  useEffect(() => {
    if (vocalAudioRef.current) {
      vocalAudioRef.current.volume = vocalVolume;
    }
  }, [vocalVolume]);

  const wsUrlFor = (channel: string) =>
    `${apiBase.replace(/^http/, "ws")}/ws/${channel}`;

  // 2. Tải mô hình AI vào AppData
  const handleDownloadModels = async () => {
    const ws = new WebSocket(wsUrlFor("models"));
    ws.onmessage = (ev) => {
      const msg: ProgressEvent = JSON.parse(ev.data);
      setModelProgress(msg);
      if (msg.status === "completed") {
        setModelsReady(true);
        ws.close();
      } else if (msg.status === "failed") {
        ws.close();
      }
    };
    await fetch(`${apiBase}/api/models/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ whisper_model: "medium", language }),
    });
  };

  // 3. Khởi chạy tạo Karaoke
  const handleCreateKaraoke = async () => {
    if (!file && !youtubeUrl.trim()) {
      alert("Vui lòng chọn tệp nhạc/video hoặc dán đường dẫn YouTube.");
      return;
    }
    const form = new FormData();
    if (file) form.append("file", file);
    if (youtubeUrl.trim()) form.append("url", youtubeUrl.trim());
    form.append("language", language);
    if (customLyrics.trim()) form.append("custom_lyrics", customLyrics);

    const res = await fetch(`${apiBase}/api/jobs/create`, { method: "POST", body: form });
    const data = await res.json();
    const id: string = data.job_id;
    setJobId(id);
    setSemitones(0);

    const ws = new WebSocket(wsUrlFor(id));
    ws.onmessage = async (ev) => {
      const msg: ProgressEvent = JSON.parse(ev.data);
      setJobProgress(msg);
      if (msg.status === "completed" && msg.stage === "done") {
        const lyrRes = await fetch(`${apiBase}/api/jobs/${id}/lyrics`);
        const lyrData = await lyrRes.json();
        setLines(lyrData.lines || []);
        setBeatSrc(`${apiBase}/api/jobs/${id}/audio/instrumental?semitones=0&t=${Date.now()}`);
        setVocalSrc(`${apiBase}/api/jobs/${id}/audio/vocals?semitones=0&t=${Date.now()}`);
        ws.close();
      } else if (msg.status === "failed") {
        ws.close();
      }
    };
  };

  // 4. Đổi tông nhạc (±6 bán cung)
  const handleKeyShift = async (nextSemi: number) => {
    if (!jobId) return;
    setSemitones(nextSemi);
    const ws = new WebSocket(wsUrlFor(jobId));
    ws.onmessage = (ev) => {
      const msg: ProgressEvent = JSON.parse(ev.data);
      setJobProgress(msg);
      if (msg.stage === "key_shift_done" && msg.status === "completed") {
        const ts = Date.now();
        setBeatSrc(`${apiBase}/api/jobs/${jobId}/audio/instrumental?semitones=${nextSemi}&t=${ts}`);
        setVocalSrc(`${apiBase}/api/jobs/${jobId}/audio/vocals?semitones=${nextSemi}&t=${ts}`);
        ws.close();
      } else if (msg.status === "failed") {
        ws.close();
      }
    };
    await fetch(`${apiBase}/api/jobs/${jobId}/key-shift`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ semitones: nextSemi, shift_vocals: true }),
    });
  };

  // 5. Re-render nhanh sau khi sửa lời / màu song ca / tông nhạc
  const handleRerender = async () => {
    if (!jobId) return;
    const ws = new WebSocket(wsUrlFor(jobId));
    ws.onmessage = (ev) => {
      const msg: ProgressEvent = JSON.parse(ev.data);
      setJobProgress(msg);
      if (msg.status === "completed" || msg.status === "failed") {
        ws.close();
      }
    };
    await fetch(`${apiBase}/api/jobs/${jobId}/rerender`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ semitones, lines, style }),
    });
  };

  // Điều khiển phát thử đồng bộ Beat + Vocal
  const togglePlay = () => {
    const b = beatAudioRef.current;
    const v = vocalAudioRef.current;
    if (!b) return;
    if (isPlaying) {
      b.pause();
      v?.pause();
      setIsPlaying(false);
    } else {
      if (v) v.currentTime = b.currentTime;
      b.play();
      v?.play();
      setIsPlaying(true);
    }
  };

  const updateLineSinger = (idx: number, singer: "both" | "male" | "female") => {
    setLines((prev) => prev.map((ln, i) => (i === idx ? { ...ln, singer } : ln)));
  };

  const updateWordText = (lineIdx: number, wordIdx: number, text: string) => {
    setLines((prev) =>
      prev.map((ln, i) =>
        i === lineIdx
          ? { ...ln, words: ln.words.map((w, wi) => (wi === wordIdx ? { ...w, text } : w)) }
          : ln
      )
    );
  };

  // Tìm 2 dòng karaoke hiện hành để hiển thị trực tiếp ở khung Preview
  const activeIdx = lines.findIndex((ln) => {
    const first = ln.words[0]?.start ?? 0;
    const last = ln.words[ln.words.length - 1]?.end ?? 0;
    return currentTime >= first - style.lead_in && currentTime <= last + 0.5;
  });
  const topLine = activeIdx >= 0 ? lines[activeIdx] : lines[0];
  const botLine = activeIdx >= 0 ? lines[activeIdx + 1] : lines[1];

  const getSingerColor = (singer?: string) => {
    if (singer === "male") return style.color_male;
    if (singer === "female") return style.color_female;
    return style.color_both;
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Header */}
      <header className="border-b border-slate-800 px-6 py-3 flex items-center justify-between bg-slate-900/80">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-cyan-500/20 border border-cyan-400/50 flex items-center justify-center">
            <Mic2 className="w-5 h-5 text-cyan-400" />
          </div>
          <div>
            <h1 className="font-bold text-lg tracking-tight text-white">XQ-Karaoke Studio</h1>
            <p className="text-xs text-slate-400">Thiết bị AI: {deviceName}</p>
          </div>
        </div>
        {jobId && (
          <div className="flex items-center gap-2">
            <button
              onClick={handleRerender}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold text-sm transition"
            >
              <RefreshCw className="w-4 h-4" /> Xuất lại nhanh (Re-render)
            </button>
            <a
              href={`${apiBase}/api/jobs/${jobId}/download/video`}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-sm transition"
            >
              <Download className="w-4 h-4" /> Tải Video MP4
            </a>
          </div>
        )}
      </header>

      {/* Modal cài đặt Model AI lần đầu */}
      {modelsReady === false && (
        <div className="mx-6 mt-4 p-5 rounded-xl bg-slate-900 border border-cyan-500/40 flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-cyan-300 flex items-center gap-2">
                <Sparkles className="w-4 h-4" /> Cài đặt mô hình AI (Demucs v4 + WhisperX) lần đầu
              </h2>
              <p className="text-sm text-slate-400 mt-1">
                Mô hình sẽ được lưu tại thư mục AppData và dùng vĩnh viễn không cần mạng cho những lần sau.
              </p>
            </div>
            <button
              onClick={handleDownloadModels}
              className="px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-sm"
            >
              Tải ngay (~1.6 GB)
            </button>
          </div>
          {modelProgress && (
            <div className="space-y-1">
              <div className="flex justify-between text-xs text-slate-300">
                <span>{modelProgress.message}</span>
                <span>{modelProgress.percent}%</span>
              </div>
              <div className="h-2.5 bg-slate-800 rounded-full overflow-hidden">
                <div
                  className="h-full bg-cyan-400 transition-all duration-300"
                  style={{ width: `${modelProgress.percent}%` }}
                />
              </div>
            </div>
          )}
        </div>
      )}

      {/* Workspace chính */}
      <main className="flex-1 grid grid-cols-12 gap-4 p-6">
        {/* Cột trái: Khung xem trước Karaoke + Bộ trộn âm */}
        <section className="col-span-12 lg:col-span-7 flex flex-col gap-4">
          <div className="aspect-video rounded-2xl bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-950 border border-slate-800 flex flex-col items-center justify-end p-8 relative overflow-hidden">
            <div className="absolute top-4 left-4 text-xs px-2.5 py-1 rounded-full bg-slate-900/80 border border-slate-700 text-cyan-300">
              Xem trước Karaoke 1080p • Tông: {semitones > 0 ? `+${semitones}` : semitones}
            </div>

            {lines.length === 0 ? (
              <div className="my-auto text-center text-slate-500">
                <Music className="w-12 h-12 mx-auto mb-3 opacity-40" />
                <p>Tải bài hát hoặc dán link YouTube bên phải để bắt đầu tạo Karaoke</p>
              </div>
            ) : (
              <div className="w-full space-y-4 text-center select-none">
                {[topLine, botLine].map(
                  (ln, idx) =>
                    ln && (
                      <div key={idx} className="text-2xl md:text-3xl font-extrabold tracking-wide drop-shadow-[0_2px_6px_rgba(0,0,0,0.95)]">
                        {ln.words.map((w, wi) => {
                          const sung = currentTime >= w.start;
                          return (
                            <span
                              key={wi}
                              style={{ color: sung ? getSingerColor(ln.singer) : style.color_inactive }}
                              className="mx-1 transition-colors duration-100"
                            >
                              {w.text}
                            </span>
                          );
                        })}
                      </div>
                    )
                )}
              </div>
            )}
          </div>

          {/* Thanh phát nhạc & Vocal Guide & Đổi tông */}
          <div className="p-4 rounded-xl bg-slate-900 border border-slate-800 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <button
                onClick={togglePlay}
                disabled={!beatSrc}
                className="w-11 h-11 rounded-full bg-cyan-500 hover:bg-cyan-400 disabled:opacity-40 text-slate-950 flex items-center justify-center"
              >
                {isPlaying ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5 ml-0.5" />}
              </button>
              <audio
                ref={beatAudioRef}
                src={beatSrc}
                onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                onEnded={() => setIsPlaying(false)}
              />
              <audio ref={vocalAudioRef} src={vocalSrc} />
              <div className="text-sm font-mono text-slate-300">{currentTime.toFixed(1)}s</div>
            </div>

            <div className="flex items-center gap-2 text-xs text-slate-300">
              <Volume2 className="w-4 h-4 text-cyan-400" />
              <span>Giọng mẫu:</span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={vocalVolume}
                onChange={(e) => setVocalVolume(parseFloat(e.target.value))}
                className="w-28 accent-cyan-400"
              />
            </div>

            <div className="flex items-center gap-2 text-xs">
              <Sliders className="w-4 h-4 text-amber-400" />
              <span>Tông nhạc:</span>
              <button
                disabled={!jobId || semitones <= -6}
                onClick={() => handleKeyShift(semitones - 1)}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              >
                -1
              </button>
              <span className="w-8 text-center font-bold text-amber-300">
                {semitones > 0 ? `+${semitones}` : semitones}
              </span>
              <button
                disabled={!jobId || semitones >= 6}
                onClick={() => handleKeyShift(semitones + 1)}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              >
                +1
              </button>
            </div>
          </div>

          {/* Thanh tiến trình WebSocket */}
          {jobProgress && (
            <div className="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
              <div className="flex items-center justify-between text-sm">
                <span className="flex items-center gap-2 text-cyan-300">
                  {jobProgress.status === "running" && <Loader2 className="w-4 h-4 animate-spin" />}
                  {jobProgress.message}
                </span>
                <span className="font-mono font-semibold">{jobProgress.percent}%</span>
              </div>
              <div className="h-2.5 bg-slate-800 rounded-full overflow-hidden">
                <div
                  className={`h-full transition-all duration-300 ${
                    jobProgress.status === "failed" ? "bg-rose-500" : "bg-cyan-400"
                  }`}
                  style={{ width: `${jobProgress.percent}%` }}
                />
              </div>
            </div>
          )}
        </section>

        {/* Cột phải: Nhập nguồn + Chỉnh sửa lời & màu song ca */}
        <section className="col-span-12 lg:col-span-5 flex flex-col gap-4">
          <div className="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-3">
            <h2 className="font-semibold text-sm text-cyan-300 uppercase tracking-wider">
              1. Nguồn nhạc / Video đầu vào
            </h2>
            <label className="flex items-center justify-center gap-2 border-2 border-dashed border-slate-700 hover:border-cyan-500 rounded-xl p-4 cursor-pointer text-sm text-slate-300">
              <Upload className="w-4 h-4 text-cyan-400" />
              <span>{file ? file.name : "Chọn tệp MP3 / WAV / MP4 từ máy tính"}</span>
              <input
                type="file"
                accept="audio/*,video/*"
                className="hidden"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
              />
            </label>
            <input
              type="text"
              placeholder="Hoặc dán đường dẫn YouTube tại đây..."
              value={youtubeUrl}
              onChange={(e) => setYoutubeUrl(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm focus:outline-none focus:border-cyan-400"
            />
            <div className="flex gap-2">
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm"
              >
                <option value="vi">Tiếng Việt</option>
                <option value="en">Tiếng Anh</option>
                <option value="ja">Tiếng Nhật</option>
                <option value="ko">Tiếng Hàn</option>
              </select>
              <button
                onClick={handleCreateKaraoke}
                className="flex-1 py-2 px-4 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold text-sm transition"
              >
                Tạo Video Karaoke bằng AI
              </button>
            </div>
            <textarea
              rows={3}
              placeholder="(Tùy chọn) Dán lời bài hát sạch vào đây nếu muốn AI căn chỉnh đúng chính tả tuyệt đối..."
              value={customLyrics}
              onChange={(e) => setCustomLyrics(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs focus:outline-none focus:border-cyan-400"
            />
          </div>

          {/* Trình sửa lời & gán màu song ca Nam / Nữ */}
          <div className="flex-1 p-4 rounded-xl bg-slate-900 border border-slate-800 flex flex-col min-h-[260px]">
            <h2 className="font-semibold text-sm text-amber-300 uppercase tracking-wider mb-3">
              2. Biên tập lời & Song ca ({lines.length} câu)
            </h2>
            <div className="flex-1 overflow-y-auto space-y-2 max-h-[360px] pr-1">
              {lines.map((ln, idx) => (
                <div key={idx} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 space-y-2">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>
                      Câu {idx + 1} ({ln.words[0]?.start.toFixed(1)}s - {ln.words[ln.words.length - 1]?.end.toFixed(1)}s)
                    </span>
                    <select
                      value={ln.singer}
                      onChange={(e) => updateLineSinger(idx, e.target.value as "both" | "male" | "female")}
                      className="bg-slate-900 border border-slate-700 rounded px-2 py-0.5 text-xs"
                    >
                      <option value="both">Chung (Vàng)</option>
                      <option value="male">Nam (Xanh)</option>
                      <option value="female">Nữ (Hồng)</option>
                    </select>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {ln.words.map((w, wi) => (
                      <input
                        key={wi}
                        value={w.text}
                        onChange={(e) => updateWordText(idx, wi, e.target.value)}
                        className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-xs w-20 focus:border-cyan-400 focus:outline-none"
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
