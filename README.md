# XQ-Karaoke Studio

Phần mềm tạo Video Karaoke bằng AI chất lượng tương đương Youka, hỗ trợ:
- Tách giọng hát & tạo nhạc Beat chuẩn phòng thu (**Demucs v4 `htdemucs_ft`**)
- Đồng bộ lời hát cấp độ từng chữ tiếng Việt (**WhisperX Forced Alignment**)
- Tăng/giảm tông nhạc **±6 bán cung** giữ nguyên tốc độ (**Rubber Band**)
- Chế độ song ca **Nam / Nữ / Chung** + chấm đếm nhịp `● ● ●`
- Re-render nhanh video MP4 1080p sau khi chỉnh sửa lời mà không cần chạy lại AI

---

## Cách xuất file cài đặt `XQ-Karaoke-Setup-1.0.0-x64.exe`

### Cách 1: Xuất trực tiếp trên máy tính Windows (1 lệnh duy nhất)
1. Cài sẵn **Python 3.11** (tích chọn *Add Python to PATH*) và **Node.js 20 LTS**.
2. Giải nén `XQ-Karaoke-Full-Project.zip`, mở **PowerShell** ngay trong thư mục `XQ-Karaoke`.
3. Chạy lệnh:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\build-windows.ps1
   ```
4. Script sẽ tự động tải `ffmpeg.exe`, `ffprobe.exe`, `yt-dlp.exe`, `rubberband.exe`, biên dịch Python AI bằng PyInstaller và đóng gói Electron.
5. Sau khi chạy xong, lấy file cài đặt tại: `release\XQ-Karaoke-Setup-1.0.0-x64.exe`.

### Cách 2: Tạo file `.exe` miễn phí trên đám mây (Không cần cài Python hay Node.js)
1. Tạo một kho chứa (Repository) mới trên [GitHub](https://github.com/new) và tải toàn bộ thư mục `XQ-Karaoke` lên nhánh `main`.
2. Vào mục **Actions** -> chọn workflow **Build XQ-Karaoke Windows Setup (.exe)** -> bấm **Run workflow**.
3. Đợi khoảng 8–12 phút để máy chủ Windows của GitHub biên dịch xong, sau đó tải tệp **`XQ-Karaoke-Windows-Installer`** (chứa file `XQ-Karaoke-Setup-1.0.0-x64.exe`) về cài đặt bình thường.
