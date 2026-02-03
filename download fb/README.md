# Facebook Video Downloader

Tool tải video từ Facebook Reels: nhiều tab FB, chế độ quét theo số ngày (tải tất cả / top N), quét định kỳ, cập nhật caption.

## Cài đặt

```bash
install.bat
```

(Hoặc: `pip install -r requirements.txt` và `playwright install chromium`)

## Chạy

| Cách | Lệnh / File |
|------|-------------|
| **GUI (khuyến nghị)** | `run_gui.bat` hoặc `python gui_app.py` |
| **Exe** | Build: `build_exe.bat` → `DownloadFB.exe`. Lần đầu: `DownloadFB.exe --install-deps`, sau đó: `DownloadFB.exe` |
| **CLI 1 lần** | `run.bat` (dùng URL/out_dir mặc định trong script) |
| **CLI quét định kỳ** | `run_24_7.bat` (sửa tham số trong file nếu cần) |
| **Cập nhật caption** | `run_caption_copier.bat` |
| **Đăng nhập FB (CLI)** | `python open_login_window.py --out-dir "D:\videofb\videos"` (khi cần lưu phiên cho thư mục đó) |

Exe cần đặt cùng thư mục với: `gui_app.py`, `facebook_video_downloader.py`, `facebook_caption_copier.py`, `open_login_window.py`.

## Cấu trúc thư mục (download fb)

| File | Mô tả |
|------|--------|
| `gui_app.py` | Giao diện chính (tab FB, quét & tải, quét định kỳ, caption) |
| `facebook_video_downloader.py` | Script tải video từ Reels (chế độ số ngày + tải tất cả/top N) |
| `facebook_caption_copier.py` | Cập nhật caption cho video đã tải |
| `open_login_window.py` | Mở browser đăng nhập FB, lưu phiên (chạy tay khi cần) |
| `launcher.py` | Entry point cho exe (gọi gui_app) |
| `requirements.txt` | yt-dlp, playwright |
| `install.bat` | Cài dependencies + Chromium |
| `run_gui.bat` | Chạy GUI |
| `run.bat` | Chạy tải 1 lần (mặc định) |
| `run_24_7.bat` | Chạy quét định kỳ (CLI) |
| `run_caption_copier.bat` | Chạy cập nhật caption |
| `build_exe.bat` | Build DownloadFB.exe |
| `cleanup.bat` | Xóa build/, dist/, __pycache__ (dọn dẹp) |

## Dọn dẹp file tạm

- Chạy `cleanup.bat` để xóa `__pycache__`, `build/`, `dist/`, `*.spec` (sau khi build exe hoặc khi không cần).
- Cấu hình GUI lưu trong `gui_config.json` (không xóa nếu muốn giữ cấu hình).

## Lưu ý

- Mỗi tab FB = một URL Reels + thư mục lưu; có thể chạy song song nhiều tab qua nút "Quét & Tải tất cả".
- Phiên đăng nhập FB lưu trong `&lt;thư mục lưu&gt;/browser_data`. Cần đăng nhập (chạy `open_login_window.py` với đúng out-dir) trước khi quét nếu FB yêu cầu.
