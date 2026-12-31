import { app, BrowserWindow, ipcMain, shell } from "electron";
import { ChildProcess, execSync, spawn } from "child_process";
import net from "net";
import path from "path";

let mainWindow: BrowserWindow | null = null;
let backendProcess: ChildProcess | null = null;
let backendPort = 8000;

function getFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      if (address && typeof address === "object") {
        const port = address.port;
        server.close(() => resolve(port));
      } else {
        reject(new Error("Không thể cấp phát cổng mạng."));
      }
    });
    server.on("error", reject);
  });
}

function getResourcePath(...segments: string[]): string {
  const base = app.isPackaged
    ? process.resourcesPath
    : path.join(__dirname, "..", "..", "resources");
  return path.join(base, ...segments);
}

async function waitForBackendHealth(url: string, timeoutMs: number): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // Backend đang khởi tạo
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error("Python AI Backend khởi động quá thời gian chờ.");
}

async function startBackend(): Promise<number> {
  backendPort = await getFreePort();
  const modelsDir = path.join(app.getPath("userData"), "models");

  const env = {
    ...process.env,
    PYTHONUTF8: "1",
    XQ_FFMPEG_PATH: getResourcePath("bin", "ffmpeg.exe"),
    XQ_FFPROBE_PATH: getResourcePath("bin", "ffprobe.exe"),
    XQ_YTDLP_PATH: getResourcePath("bin", "yt-dlp.exe"),
    XQ_RUBBERBAND_PATH: getResourcePath("bin", "rubberband.exe"),
    XQ_MODELS_DIR: modelsDir,
  };

  if (app.isPackaged) {
    const backendExe = getResourcePath("backend", "xq-backend.exe");
    backendProcess = spawn(backendExe, ["--port", String(backendPort)], {
      env,
      windowsHide: true,
    });
  } else {
    backendProcess = spawn(
      "python",
      [path.join(__dirname, "..", "..", "backend", "server.py"), "--port", String(backendPort)],
      { env }
    );
  }

  backendProcess.stdout?.on("data", (d) => console.log(`[XQ-AI]: ${d}`));
  backendProcess.stderr?.on("data", (d) => console.error(`[XQ-AI ERR]: ${d}`));

  await waitForBackendHealth(`http://127.0.0.1:${backendPort}/health`, 45000);
  return backendPort;
}

function stopBackend() {
  if (!backendProcess?.pid) return;
  try {
    if (process.platform === "win32") {
      execSync(`taskkill /pid ${backendProcess.pid} /T /F`, { stdio: "ignore" });
    } else {
      backendProcess.kill("SIGTERM");
    }
  } catch {
    // Tiến trình đã thoát
  }
  backendProcess = null;
}

app.whenReady().then(async () => {
  await startBackend();

  ipcMain.handle("get-backend-url", () => `http://127.0.0.1:${backendPort}`);
  ipcMain.handle("open-external", (_e, url: string) => shell.openExternal(url));

  mainWindow = new BrowserWindow({
    width: 1380,
    height: 880,
    minWidth: 1120,
    minHeight: 720,
    title: "XQ-Karaoke Studio",
    backgroundColor: "#0b1120",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  if (app.isPackaged) {
    mainWindow.loadFile(path.join(__dirname, "..", "..", "frontend", "dist", "index.html"));
  } else {
    mainWindow.loadURL("http://localhost:5173");
  }
});

app.on("will-quit", stopBackend);
app.on("window-all-closed", () => {
  stopBackend();
  app.quit();
});
