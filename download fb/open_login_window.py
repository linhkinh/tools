"""
Cửa sổ đăng nhập Facebook – mở browser với persistent context để đăng nhập
và lưu phiên (cookies/session) cho các lần quét sau.
Chung thư mục browser_data với facebook_video_downloader (out_dir/browser_data).
"""
import argparse
import os
import sys


def main():
    parser = argparse.ArgumentParser(description="Mở cửa sổ đăng nhập Facebook và lưu phiên cho lần sau.")
    parser.add_argument("--out-dir", required=True, help="Thư mục lưu video (browser_data nằm trong đó)")
    parser.add_argument("--url", default="https://www.facebook.com", help="URL mở (Facebook hoặc Reels)")
    args = parser.parse_args()
    out_dir = os.path.abspath(args.out_dir)
    url = args.url.strip() or "https://www.facebook.com"
    user_data_dir = os.path.join(out_dir, "browser_data")
    os.makedirs(user_data_dir, exist_ok=True)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("❌ Thiếu thư viện playwright. Chạy: pip install playwright && playwright install chromium")
        input("Nhấn Enter để thoát...")
        sys.exit(1)

    import tkinter as tk

    playwright_instance = None
    browser = None

    def close_and_exit():
        try:
            if browser:
                browser.close()
        except Exception:
            pass
        try:
            if playwright_instance:
                playwright_instance.stop()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass
        sys.exit(0)

    try:
        playwright_instance = sync_playwright().start()
        browser = playwright_instance.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=False,
            args=["--disable-notifications", "--mute-audio"],
            locale="vi-VN",
        )
        page = browser.pages[0] if browser.pages else browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)

        root = tk.Tk()
        root.title("Đăng nhập Facebook")
        root.geometry("440x140")
        root.resizable(False, False)
        root.configure(bg="#0a1929")

        tk.Label(
            root,
            text="Đăng nhập Facebook trong cửa sổ browser.\nCó thể thu nhỏ (minimize) cửa sổ browser để làm việc khác;\nkhi xong đăng nhập, bấm nút bên dưới để lưu phiên và đóng.",
            font=("Segoe UI", 10),
            bg="#0a1929",
            fg="#e6f1ff",
            justify="center",
        ).pack(pady=(18, 12))

        btn = tk.Button(
            root,
            text="✅ Đã đăng nhập xong",
            font=("Segoe UI", 10, "bold"),
            bg="#00d4ff",
            fg="#0a1929",
            command=close_and_exit,
            padx=20,
            pady=8,
            cursor="hand2",
            relief="flat",
        )
        btn.pack(pady=6)
        root.protocol("WM_DELETE_WINDOW", close_and_exit)
        root.mainloop()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"Lỗi: {e}")
        import traceback
        traceback.print_exc()
    finally:
        try:
            if browser:
                browser.close()
        except Exception:
            pass
        try:
            if playwright_instance:
                playwright_instance.stop()
        except Exception:
            pass
    sys.exit(0)


if __name__ == "__main__":
    main()
