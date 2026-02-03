"""
Launcher cho Facebook Video Downloader (GUI).
- Đặt thư mục làm việc về thư mục chứa script (download fb).
- UTF-8 console (Windows).
- Tùy chọn: --install-deps để cài dependencies + Chromium.
- Chạy gui_app.py.
"""
from __future__ import annotations

import os
import sys
import subprocess


def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        # Exe nằm cùng thư mục download fb hoặc trong dist/
        if os.path.isfile(os.path.join(base, "gui_app.py")):
            return base
        parent = os.path.dirname(base)
        if os.path.isfile(os.path.join(parent, "gui_app.py")):
            return parent
        return base
    return os.path.dirname(os.path.abspath(__file__))


def _setup_console_utf8() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleCP(65001)
        kernel32.SetConsoleOutputCP(65001)
    except Exception:
        pass


def _find_python() -> str:
    if getattr(sys, "frozen", False):
        for name in ("python", "python3", "py"):
            try:
                r = subprocess.run([name, "-c", "print(1)"], capture_output=True, timeout=5)
                if r.returncode == 0:
                    return name
            except Exception:
                continue
        return "python"
    return sys.executable


def _ensure_deps(base: str) -> bool:
    req = os.path.join(base, "requirements.txt")
    if not os.path.isfile(req):
        return True
    py = _find_python()
    try:
        subprocess.run(
            [py, "-m", "pip", "install", "-r", req, "-q"],
            check=False,
            capture_output=True,
            cwd=base,
            timeout=120,
        )
    except Exception:
        pass
    try:
        subprocess.run(
            [py, "-m", "playwright", "install", "chromium"],
            check=False,
            capture_output=True,
            cwd=base,
            timeout=180,
        )
    except Exception:
        pass
    return True


def main() -> None:
    _setup_console_utf8()
    base = _base_dir()
    os.chdir(base)

    gui = os.path.join(base, "gui_app.py")
    if not os.path.isfile(gui):
        print("Không tìm thấy gui_app.py trong thư mục download fb.")
        input("Nhấn Enter để thoát...")
        sys.exit(1)

    if "--install-deps" in sys.argv or "-i" in sys.argv:
        _ensure_deps(base)

    py = _find_python()
    try:
        ec = subprocess.run([py, gui], cwd=base).returncode
    except FileNotFoundError:
        print("Không tìm thấy Python. Vui lòng cài đặt Python 3.8+.")
        input("Nhấn Enter để thoát...")
        sys.exit(1)
    except Exception as e:
        print(f"Lỗi khi chạy GUI: {e}")
        input("Nhấn Enter để thoát...")
        sys.exit(1)
    sys.exit(ec if ec is not None else 0)


if __name__ == "__main__":
    main()
