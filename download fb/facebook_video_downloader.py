import argparse
import glob
import json
import os
import re
import sys
import time
import threading
import unicodedata
from datetime import datetime, timedelta
from typing import Any


def _setup_console_utf8() -> None:
    """
    Thiết lập console Windows dùng UTF-8 để in emoji/ký tự Unicode.
    Tránh lỗi UnicodeEncodeError: 'charmap' codec can't encode character ...
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleCP(65001)
        kernel32.SetConsoleOutputCP(65001)
    except Exception:
        # Nếu thất bại thì bỏ qua, dùng code page mặc định
        pass


_setup_console_utf8()
# Ép stdout/stderr dùng UTF-8 (khi chạy từ GUI/subprocess, pipe mặc định Windows có thể cp1252 → lỗi tiếng Việt)
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    import yt_dlp
except ImportError:
    print("❌ Lỗi: Thiếu thư viện 'yt_dlp'. Vui lòng cài đặt bằng lệnh: pip install yt-dlp")
    input("\nNhấn Enter để thoát...")
    sys.exit(1)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("❌ Lỗi: Thiếu thư viện 'playwright'. Vui lòng cài đặt bằng lệnh: pip install playwright && playwright install chromium")
    input("\nNhấn Enter để thoát...")
    sys.exit(1)

# --- CẤU HÌNH MẶC ĐỊNH ---
DEFAULT_FB_URL = "https://www.facebook.com/manh.thuan.5661/reels/" 
DEFAULT_OUT_DIR = r"D:\videofb\videos"
HISTORY_FILE = "download_history.json"
CONFIG_FILE = "fb_upload_config.json"

def ensure_dir(path: str):
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)

def replace_cua_hoi(text: str) -> str:
    """
    Thay thế 'Cửa Hội' (mọi biến thể: có dấu/không dấu, viết hoa/thường) thành 'Cửa Lò'.
    """
    if not text: return ""
    
    # Pattern 1: Cửa Hội (có dấu, case-insensitive)
    # Pattern 2: Cua Hoi (không dấu, case-insensitive)
    # Sử dụng \s+ để match khoảng trắng (1 hoặc nhiều)
    patterns = [
        (re.compile(r'cửa\s+hội', re.IGNORECASE), "Cửa Lò"),
        (re.compile(r'cua\s+hoi', re.IGNORECASE), "Cửa Lò"),
    ]
    
    result = text
    for pattern, replacement in patterns:
        result = pattern.sub(replacement, result)
    
    return result

def process_caption_with_hashtags(caption: str) -> tuple[str, str]:
    """
    Xử lý caption: thay thế 'Cửa Hội' thành 'Cửa Lò' và tách hashtags.
    
    Args:
        caption: Caption gốc
    
    Returns:
        Tuple (caption_text, hashtags_string): Caption đã xử lý và chuỗi hashtags
    """
    if not caption:
        return "", ""
    
    # Thay thế "Cửa Hội" thành "Cửa Lò"
    processed = replace_cua_hoi(caption)
    
    # Trích xuất hashtags có sẵn
    existing_hashtags = extract_hashtags(processed)
    
    # Loại bỏ hashtags khỏi caption để lấy nội dung sạch
    caption_clean = processed
    for tag in existing_hashtags:
        caption_clean = re.sub(r'\s*' + re.escape(tag) + r'\s*', ' ', caption_clean)
    caption_clean = ' '.join(caption_clean.split()).strip()
    
    # Thêm hashtags mặc định nếu chưa có
    hashtags_to_add = ["#dulichcualo", "#revewdulichcualo", "#BienCuaLo", "#CuaHoi"]
    all_hashtags = list(existing_hashtags)
    for tag in hashtags_to_add:
        if tag not in all_hashtags:
            all_hashtags.append(tag)
    
    # Tạo chuỗi hashtags (cách nhau bằng dấu cách)
    hashtags_string = " ".join(all_hashtags)
    
    return caption_clean, hashtags_string

def extract_hashtags(text: str) -> list:
    """Trích xuất hashtags từ text."""
    if not text: return []
    hashtags = re.findall(r'#\w+', text)
    return sorted(list(set(hashtags)), key=str.lower)

# Title/caption generic – không dùng làm nội dung thật
GENERIC_BLACKLIST = {
    "facebook", "video", "watch", "reel", "fbreel",
    "facebook watch", "facebook reel", "video facebook",
    "đăng nhập", "log in", "login", "sign up",
}

def is_generic_title(s: str) -> bool:
    """True nếu chuỗi là generic (Facebook, Video, ...), không phải nội dung thật."""
    if not s or not isinstance(s, str): return True
    t = s.strip().lower()
    if len(t) < 3: return True
    if t in GENERIC_BLACKLIST: return True
    if re.match(r'^(facebook|video|watch|reel)\s*$', t): return True
    return False

def first_non_generic_line(text: str, max_len: int = 80) -> str:
    """Lấy dòng đầu tiên có nội dung thật (bỏ qua Facebook, Video, …)."""
    if not text: return ""
    for line in text.split("\n"):
        s = line.strip()
        if s and not is_generic_title(s):
            return (s[:max_len] + "...") if len(s) > max_len else s
    return ""

def parse_caption_to_metadata(caption: str) -> dict:
    """Chuyển đổi caption thành metadata với title, caption, hashtags."""
    if not caption or not isinstance(caption, str):
        return {"title": "Video Facebook", "caption": "", "hashtags": []}
    c = caption.strip()
    if not c or c == "Video Facebook" or is_generic_title(c):
        return {"title": "Video Facebook", "caption": "", "hashtags": []}
    
    # Áp dụng replace_cua_hoi
    caption = replace_cua_hoi(caption)
    
    # Trích xuất hashtags
    hashtags = extract_hashtags(caption)
    
    # Loại bỏ hashtags khỏi caption để lấy nội dung sạch
    caption_clean = caption
    for tag in hashtags:
        # Loại bỏ hashtag và khoảng trắng xung quanh
        caption_clean = re.sub(r'\s*' + re.escape(tag) + r'\s*', ' ', caption_clean)
    caption_clean = ' '.join(caption_clean.split())  # Chuẩn hóa khoảng trắng
    
    # Tách title và caption
    # Title là dòng đầu tiên (nếu có nhiều dòng) hoặc 80 ký tự đầu
    lines = [line.strip() for line in caption_clean.split('\n') if line.strip()]
    
    if lines:
        # Lấy dòng đầu tiên làm title
        title = lines[0]
        if len(title) > 100:
            title = title[:100] + "..."
        
        # Caption là tất cả các dòng còn lại (hoặc toàn bộ nếu chỉ có 1 dòng)
        if len(lines) > 1:
            caption_text = '\n'.join(lines[1:]).strip()
        else:
            caption_text = title  # Nếu chỉ có 1 dòng, dùng làm caption luôn
    else:
        # Nếu không có dòng nào, lấy 80 ký tự đầu
        title = caption_clean[:80].strip()
        if len(caption_clean) > 80:
            title = title + "..."
        caption_text = caption_clean
    
    # Đảm bảo caption không rỗng
    if not caption_text or caption_text.strip() == "":
        caption_text = title
    
    return {
        "title": title,
        "caption": caption_text,
        "hashtags": hashtags
    }

def _normalize_url(u: str) -> str:
    if not u: return ""
    u = u.split('?')[0].split('&')[0].rstrip('/')
    return u.lower()

def extract_video_id(url: str):
    """Lấy video ID từ URL Facebook. Ưu tiên /reel/ID, /videos/ID, rồi ?v=ID."""
    if not url: return None
    m = re.search(r'(?:/reel/|/videos/|/watch/\?v=)(\d{10,})', url, re.I)
    if m: return m.group(1)
    m = re.search(r'[?&]v=(\d{10,})', url)
    if m: return m.group(1)
    parts = url.replace('?', '/').replace('&', '/').split('/')
    for p in reversed(parts):
        digits = "".join(filter(str.isdigit, p))
        if len(digits) >= 10: return digits
    return None

def check_video_exists_by_id(video_id: str, out_dir: str) -> str | None:
    """Kiểm tra xem video với video_id đã tồn tại trong thư mục chưa. Trả về path_base nếu tìm thấy, None nếu chưa có."""
    if not video_id or not os.path.exists(out_dir):
        return None
    # Tìm tất cả file .mp4 có chứa video_id trong tên
    for file in os.listdir(out_dir):
        if file.endswith(".mp4") and video_id in file:
            # Tìm video_id trong tên file (phải là số >= 10 chữ số)
            match = re.search(r'(\d{10,})', file)
            if match and match.group(1) == video_id:
                # Trả về path_base (không có extension)
                return os.path.join(out_dir, os.path.splitext(file)[0])
    return None

def load_history(out_dir: str) -> set:
    path = os.path.join(out_dir, HISTORY_FILE)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except: return set()
    return set()

def save_history(out_dir: str, history: set):
    path = os.path.join(out_dir, HISTORY_FILE)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(list(history), f, ensure_ascii=False, indent=2)

def load_config() -> dict:
    """Đọc cấu hình từ file config."""
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), CONFIG_FILE)
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_config(config: dict):
    """Lưu cấu hình vào file config."""
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), CONFIG_FILE)
    try:
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⚠️ Không lưu được config: {e}")

def get_fanpages_list(page) -> list:
    """
    Lấy danh sách các fanpage mà user quản lý hoặc có quyền truy cập.
    
    Returns:
        List of dict: [{"name": "Page Name", "url": "https://facebook.com/pagename"}, ...]
    """
    pages_list = []
    seen_urls = set()  # Khai báo ở ngoài để dùng chung
    try:
        # Thử nhiều cách để lấy danh sách fanpage
        
        # Cách 1: Truy cập trang Pages của user
        try:
            page.goto("https://www.facebook.com/pages/manage/", wait_until="domcontentloaded", timeout=30000)
            time.sleep(4)
            
            # Scroll để load thêm pages
            for _ in range(3):
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(1)
            
            # Tìm các link đến fanpage
            page_links = page.query_selector_all('a[href*="/pages/"], a[href*="/"]')
            
            for link in page_links:
                try:
                    href = link.get_attribute("href")
                    if not href:
                        continue
                    
                    # Lấy text của link (tên page)
                    page_name = link.inner_text().strip()
                    if not page_name or len(page_name) < 2:
                        continue
                    
                    # Chuẩn hóa URL
                    if href.startswith("/"):
                        full_url = "https://www.facebook.com" + href
                    elif "facebook.com" in href:
                        full_url = href
                    else:
                        continue
                    
                    # Loại bỏ query params và normalize
                    full_url = full_url.split("?")[0].split("#")[0].rstrip("/")
                    
                    # Chỉ lấy các URL là fanpage (không phải groups, events, profile)
                    if ("/pages/" in full_url or "/" in full_url.split("facebook.com/")[-1]) and \
                       "/groups/" not in full_url and \
                       "/events/" not in full_url and \
                       "/profile.php" not in full_url and \
                       "/settings" not in full_url and \
                       "/edit" not in full_url:
                        
                        # Lấy tên page từ link hoặc từ parent element
                        if not page_name or len(page_name) < 2:
                            # Thử lấy từ parent
                            try:
                                parent = link.evaluate_handle("el => el.closest('div, span, a')")
                                if parent:
                                    page_name = page.evaluate("el => el.innerText", parent).strip()
                            except:
                                pass
                        
                        if page_name and len(page_name) > 2 and full_url not in seen_urls:
                            seen_urls.add(full_url)
                            pages_list.append({
                                "name": page_name[:50],  # Giới hạn độ dài tên
                                "url": full_url
                            })
                            
                except:
                    continue
        except Exception as e:
            pass
        
        # Cách 2: Nếu không tìm thấy, thử tìm trong menu sidebar
        if not pages_list:
            try:
                page.goto("https://www.facebook.com", wait_until="domcontentloaded", timeout=30000)
                time.sleep(3)
                
                # Tìm menu Pages trong sidebar
                pages_menu_items = page.query_selector_all('a[href*="pages"], div[role="menuitem"]')
                
                for item in pages_menu_items:
                    try:
                        link = item if item.tag_name == "A" else item.query_selector("a")
                        if not link:
                            continue
                            
                        href = link.get_attribute("href")
                        page_name = link.inner_text().strip() or item.inner_text().strip()
                        
                        if href and page_name and len(page_name) > 2:
                            if href.startswith("/"):
                                full_url = "https://www.facebook.com" + href
                            elif "facebook.com" in href:
                                full_url = href
                            else:
                                continue
                            
                            full_url = full_url.split("?")[0].split("#")[0].rstrip("/")
                            
                            if "/pages/" in full_url and full_url not in seen_urls:
                                seen_urls.add(full_url)
                                pages_list.append({
                                    "name": page_name[:50],
                                    "url": full_url
                                })
                    except:
                        continue
            except:
                pass
        
        # Loại bỏ trùng lặp (sử dụng URL làm key)
        unique_pages = []
        final_seen_urls = set()
        for p in pages_list:
            if p["url"] not in final_seen_urls:
                final_seen_urls.add(p["url"])
                unique_pages.append(p)
        
        return unique_pages
        
    except Exception as e:
        print(f"    ⚠️ Không lấy được danh sách fanpage: {e}")
        return []

def normalize_fanpage_url(input_str: str) -> str:
    """
    Chuẩn hóa URL fanpage từ input của user.
    Hỗ trợ: URL đầy đủ, URL ngắn, Page ID, username.
    """
    if not input_str:
        return ""
    
    input_str = input_str.strip()
    
    # Nếu đã là URL đầy đủ
    if input_str.startswith("http://") or input_str.startswith("https://"):
        return input_str.split("?")[0].split("#")[0].rstrip("/")
    
    # Nếu là số (Page ID)
    if input_str.isdigit():
        return f"https://www.facebook.com/{input_str}"
    
    # Nếu bắt đầu bằng / thì bỏ đi
    if input_str.startswith("/"):
        input_str = input_str.lstrip("/")
    
    # Loại bỏ facebook.com nếu có
    if "facebook.com/" in input_str:
        input_str = input_str.split("facebook.com/")[-1]
    
    # Tạo URL đầy đủ
    return f"https://www.facebook.com/{input_str}"

def select_fanpage_interactive(page) -> str | None:
    """
    Hiển thị menu tương tác để chọn fanpage.
    Cho phép nhập link hoặc ID page trực tiếp.
    
    Returns:
        URL của fanpage được chọn, hoặc None nếu chọn profile cá nhân
    """
    print("\n" + "="*60)
    print("📄 CHỌN NƠI ĐĂNG VIDEO")
    print("="*60)
    
    # Hiển thị menu chính
    print("\n📋 Chọn cách đăng video:")
    print("  0. Đăng lên profile cá nhân")
    print("  1. Nhập link hoặc ID fanpage (khuyến nghị)")
    print("  2. Chọn từ danh sách fanpage (nếu có)")
    
    while True:
        try:
            main_choice = input("\n👉 Chọn (0/1/2): ").strip()
            
            # Option 0: Profile cá nhân
            if main_choice == "0" or main_choice == "":
                print("✅ Đã chọn: Profile cá nhân")
                return None
            
            # Option 1: Nhập link/ID thủ công (khuyến nghị)
            elif main_choice == "1":
                print("\n💡 Bạn có thể nhập:")
                print("  - URL đầy đủ: https://www.facebook.com/yourpage")
                print("  - URL ngắn: facebook.com/yourpage hoặc /yourpage")
                print("  - Username: yourpage")
                print("  - Page ID: 123456789012345")
                
                user_input = input("\n👉 Nhập link hoặc ID fanpage: ").strip()
                
                if not user_input:
                    print("⚠️ Không có input, quay lại menu...")
                    continue
                
                # Chuẩn hóa URL
                fanpage_url = normalize_fanpage_url(user_input)
                
                if fanpage_url:
                    print(f"✅ Đã chọn: {fanpage_url}")
                    
                    # Lưu vào config
                    config = load_config()
                    config["default_fanpage_url"] = fanpage_url
                    save_config(config)
                    print(f"   💾 Đã lưu vào config (sẽ dùng mặc định lần sau)")
                    
                    return fanpage_url
                else:
                    print("❌ URL không hợp lệ, vui lòng thử lại")
                    continue
            
            # Option 2: Chọn từ danh sách (nếu có)
            elif main_choice == "2":
                print("\n🔍 Đang lấy danh sách fanpage...")
                pages_list = get_fanpages_list(page)
                
                if not pages_list:
                    print("    ⚠️ Không tìm thấy fanpage nào.")
                    print("    💡 Vui lòng chọn option 1 để nhập link/ID thủ công")
                    continue
                
                # Hiển thị danh sách
                print(f"\n📋 Tìm thấy {len(pages_list)} fanpage:")
                print("\n  0. Quay lại menu chính")
                
                for i, page_info in enumerate(pages_list, 1):
                    print(f"  {i}. {page_info['name']}")
                    print(f"     URL: {page_info['url']}")
                
                while True:
                    try:
                        choice = input(f"\n👉 Chọn fanpage (0-{len(pages_list)}): ").strip()
                        
                        if choice == "0":
                            break  # Quay lại menu chính
                        
                        choice_num = int(choice)
                        if 1 <= choice_num <= len(pages_list):
                            selected = pages_list[choice_num - 1]
                            print(f"✅ Đã chọn: {selected['name']}")
                            print(f"   URL: {selected['url']}")
                            
                            # Lưu vào config
                            config = load_config()
                            config["default_fanpage_url"] = selected['url']
                            save_config(config)
                            print(f"   💾 Đã lưu vào config (sẽ dùng mặc định lần sau)")
                            
                            return selected['url']
                        else:
                            print(f"❌ Vui lòng chọn số từ 0 đến {len(pages_list)}")
                    except ValueError:
                        print("❌ Vui lòng nhập số hợp lệ")
                    except KeyboardInterrupt:
                        print("\n⚠️ Đã hủy")
                        return None
                
                # Quay lại menu chính
                print("\n📋 Chọn cách đăng video:")
                print("  0. Đăng lên profile cá nhân")
                print("  1. Nhập link hoặc ID fanpage (khuyến nghị)")
                print("  2. Chọn từ danh sách fanpage (nếu có)")
                continue
            
            else:
                print("❌ Vui lòng chọn 0, 1 hoặc 2")
                continue
                
        except KeyboardInterrupt:
            print("\n⚠️ Đã hủy")
            return None
        except Exception as e:
            print(f"❌ Lỗi: {e}")
            continue

def check_logged_in(page) -> bool:
    try:
        cookies = page.context.cookies()
        return any(c['name'] == 'c_user' for c in cookies)
    except: return False

def read_txt_content(video_path: str) -> str:
    """Đọc nội dung từ file .txt có cùng tên với video."""
    txt_path = os.path.splitext(video_path)[0] + ".txt"
    if os.path.exists(txt_path):
        try:
            with open(txt_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                return content if content else ""
        except Exception as e:
            print(f"    ⚠️ Không đọc được file .txt: {e}")
            return ""
    return ""

def wait_for_video_approval(page, max_wait_minutes: int = 30) -> bool:
    """
    Chờ video được Facebook duyệt thành công.
    
    Args:
        page: Playwright page object
        max_wait_minutes: Thời gian tối đa chờ duyệt (phút)
    
    Returns:
        True nếu video đã được duyệt, False nếu timeout
    """
    print(f"    ⏳ Đang chờ Facebook duyệt video (tối đa {max_wait_minutes} phút)...")
    print(f"    💡 Video sẽ được duyệt tự động, vui lòng đợi...")
    
    start_time = time.time()
    max_wait_seconds = max_wait_minutes * 60
    check_interval = 30  # Kiểm tra mỗi 30 giây
    
    last_check_time = 0
    
    while time.time() - start_time < max_wait_seconds:
        try:
            current_time = time.time()
            
            # Kiểm tra định kỳ (mỗi 30 giây)
            if current_time - last_check_time >= check_interval:
                last_check_time = current_time
                
                # Kiểm tra xem có thông báo video đã được duyệt không
                # Facebook thường hiển thị video ngay sau khi duyệt
                # Kiểm tra xem có video mới xuất hiện trên timeline không
                
                # Kiểm tra các indicator cho thấy video đã được duyệt:
                # 1. Không còn dialog upload
                # 2. Video xuất hiện trên timeline
                # 3. Không có thông báo "Đang xử lý" hoặc "Processing"
                
                upload_dialog = page.query_selector('div[role="dialog"]')
                processing_indicators = [
                    'div:has-text("Processing")',
                    'div:has-text("Đang xử lý")',
                    'div:has-text("Video is processing")',
                    'div:has-text("Video đang được xử lý")',
                ]
                
                is_processing = False
                for indicator in processing_indicators:
                    if page.query_selector(indicator):
                        is_processing = True
                        break
                
                # Nếu không còn dialog upload và không có thông báo đang xử lý
                # thì có thể video đã được duyệt
                if (not upload_dialog or not upload_dialog.is_visible()) and not is_processing:
                    # Kiểm tra thêm: xem có video mới trên timeline không
                    # (có thể kiểm tra bằng cách tìm video element)
                    elapsed_minutes = int((current_time - start_time) / 60)
                    print(f"    ✓ Video có vẻ đã được duyệt (sau {elapsed_minutes} phút)")
                    return True
                
                elapsed_minutes = int((current_time - start_time) / 60)
                if elapsed_minutes > 0 and elapsed_minutes % 5 == 0:
                    print(f"    ⏳ Đã chờ {elapsed_minutes} phút, vẫn đang chờ duyệt...")
            
            time.sleep(5)  # Sleep ngắn để không tốn CPU
            
        except Exception as e:
            # Nếu có lỗi, tiếp tục chờ
            time.sleep(5)
            continue
    
    elapsed_minutes = int((time.time() - start_time) / 60)
    print(f"    ⚠️ Đã chờ {elapsed_minutes} phút nhưng chưa xác nhận được video đã được duyệt")
    print(f"    💡 Giả sử video đã được duyệt để tiếp tục...")
    return True  # Giả sử thành công để tiếp tục

def upload_video_to_facebook(video_path: str, page, caption: str = None, fanpage_url: str = None, max_wait_seconds: int = 300) -> bool:
    """
    Upload video lên Facebook với nội dung từ file .txt.
    
    Args:
        video_path: Đường dẫn đến file video (.mp4)
        page: Playwright page object (đã đăng nhập Facebook)
        caption: Nội dung caption (nếu None, sẽ đọc từ file .txt cùng tên)
        fanpage_url: URL fanpage để đăng lên (ví dụ: https://www.facebook.com/yourpage). Nếu None thì đăng lên profile cá nhân
        max_wait_seconds: Thời gian tối đa chờ upload hoàn tất (giây)
    
    Returns:
        True nếu upload thành công, False nếu thất bại
    """
    if not os.path.exists(video_path):
        print(f"    ❌ File video không tồn tại: {video_path}")
        return False
    
    # Đọc caption từ file .txt nếu chưa có
    if caption is None:
        caption = read_txt_content(video_path)
        if not caption:
            print(f"    ⚠️ Không tìm thấy file .txt, dùng caption mặc định")
            caption = "Video"
    
    # Xử lý caption: thay thế "Cửa Hội" thành "Cửa Lò" và tách hashtags
    caption_text, hashtags_string = process_caption_with_hashtags(caption)
    
    print(f"    📤 Đang upload video: {os.path.basename(video_path)}")
    print(f"    📝 Caption: {caption_text[:80]}...")
    if hashtags_string:
        print(f"    🏷️ Hashtags: {hashtags_string}")
    if fanpage_url:
        print(f"    📄 Đăng lên fanpage: {fanpage_url}")
    else:
        print(f"    👤 Đăng lên profile cá nhân")
    
    try:
        # Điều hướng đến trang fanpage hoặc trang chủ
        if fanpage_url:
            # Điều hướng đến fanpage
            if not fanpage_url.startswith("http"):
                fanpage_url = f"https://www.facebook.com/{fanpage_url.lstrip('/')}"
            page.goto(fanpage_url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(3)
            
            # Kiểm tra xem có quyền đăng lên fanpage không
            # Tìm nút "Create Post" hoặc "Tạo bài viết" trên fanpage
            print("    🔍 Đang kiểm tra quyền truy cập fanpage...")
        else:
            # Điều hướng đến trang chủ cá nhân
            page.goto("https://www.facebook.com", wait_until="domcontentloaded", timeout=60000)
            time.sleep(2)
        
        # Kiểm tra đăng nhập
        if not check_logged_in(page):
            print("    ❌ Chưa đăng nhập Facebook. Vui lòng đăng nhập trước.")
            return False
        
        # Nếu đang ở fanpage, tìm và click nút "Create Post" hoặc "Tạo bài viết"
        if fanpage_url:
            create_post_button_selectors = [
                'div[aria-label*="Create post"]',
                'div[aria-label*="Tạo bài viết"]',
                'div[role="button"]:has-text("Create post")',
                'div[role="button"]:has-text("Tạo bài viết")',
                'span:has-text("Create post")',
                'span:has-text("Tạo bài viết")',
                'div[data-pagelet="ProfileTimeline"] div[role="button"]',
            ]
            
            for selector in create_post_button_selectors:
                try:
                    btn = page.query_selector(selector)
                    if btn and btn.is_visible():
                        print("    📝 Đang mở form tạo bài viết trên fanpage...")
                        btn.click()
                        time.sleep(3)
                        break
                except:
                    continue
        
        # QUAN TRỌNG: Thiết lập file chooser listener TRƯỚC KHI làm bất cứ điều gì
        # Đăng ký listener ngay từ đầu để chặn file dialog
        abs_video_path = os.path.abspath(video_path)
        file_chooser_set = False
        
        def handle_file_chooser(file_chooser):
            """Tự động set file khi file chooser mở (chặn dialog)"""
            nonlocal file_chooser_set
            try:
                print("    🔒 Phát hiện file dialog đang mở, đang chặn và set file tự động...")
                file_chooser.set_files(abs_video_path)
                file_chooser_set = True
                print("    ✓ Đã chặn file dialog và set file tự động")
            except Exception as e:
                print(f"    ⚠️ Lỗi khi set file qua chooser: {e}")
        
        # Đăng ký listener TRƯỚC KHI click bất kỳ nút nào (rất quan trọng!)
        print("    🔒 Đang đăng ký file chooser listener để chặn file dialog...")
        page.on("filechooser", handle_file_chooser)
        
        # Tìm và click vào ô "Bạn đang nghĩ gì?" hoặc "What's on your mind?"
        # Thử nhiều selector khác nhau
        create_post_selectors = [
            'div[data-testid="status-attachment-mentions-input"]',
            'div[aria-label*="Bạn đang nghĩ gì"]',
            'div[aria-label*="What\'s on your mind"]',
            'div[contenteditable="true"][role="textbox"]',
            'div[data-testid="status-attachment-mentions-input"]',
            'div[aria-label*="Create a post"]',
            'div[aria-label*="Write something"]',
            'div[aria-label*="Viết gì đó"]',
        ]
        
        post_input = None
        for selector in create_post_selectors:
            try:
                post_input = page.query_selector(selector)
                if post_input and post_input.is_visible():
                    break
            except:
                continue
        
        if not post_input:
            # Thử tìm nút "Photo/Video" hoặc "Ảnh/Video"
            photo_video_selectors = [
                'div[aria-label*="Photo/Video"]',
                'div[aria-label*="Ảnh/Video"]',
                'span:has-text("Photo/Video")',
                'span:has-text("Ảnh/Video")',
                'div[role="button"]:has-text("Photo/Video")',
                'div[role="button"]:has-text("Ảnh/Video")',
            ]
            
            for selector in photo_video_selectors:
                try:
                    btn = page.query_selector(selector)
                    if btn and btn.is_visible():
                        btn.click()
                        time.sleep(2)
                        break
                except:
                    continue
        
        # Tìm nút upload video hoặc input file (KHÔNG click vào input để tránh mở file dialog)
        # Facebook thường dùng input[type="file"] ẩn
        file_input = None
        file_input_selectors = [
            'input[type="file"][accept*="video"]',
            'input[type="file"]',
            'input[accept*="video"]',
        ]
        
        # Tìm input file (KHÔNG click)
        for selector in file_input_selectors:
            try:
                file_input = page.query_selector(selector)
                if file_input:
                    # Đảm bảo input sẵn sàng (không click)
                    time.sleep(0.5)
                    break
            except:
                continue
        
        # Nếu không tìm thấy input file, thử click vào các nút upload (KHÔNG click vào input file)
        if not file_input:
            upload_button_selectors = [
                'div[aria-label*="Add Photo/Video"]',
                'div[aria-label*="Thêm ảnh/Video"]',
                'div[role="button"]:has-text("Add Photo/Video")',
                'div[role="button"]:has-text("Thêm ảnh/Video")',
                'span:has-text("Add Photo/Video")',
                'span:has-text("Thêm ảnh/Video")',
            ]
            
            for selector in upload_button_selectors:
                try:
                    btn = page.query_selector(selector)
                    if btn and btn.is_visible():
                        print("    🔍 Tìm thấy nút upload, đang click (listener sẽ chặn dialog)...")
                        # Sử dụng wait_for_file_chooser() để chờ và xử lý dialog ngay lập tức
                        try:
                            # Bắt đầu chờ file chooser trong background
                            with page.expect_file_chooser(timeout=5000) as fc_info:
                                btn.click()
                            # Nếu file chooser xuất hiện, set file ngay lập tức
                            file_chooser = fc_info.value
                            file_chooser.set_files(abs_video_path)
                            file_chooser_set = True
                            print("    ✓ Đã chặn file dialog và set file (dùng expect_file_chooser)")
                            time.sleep(2)
                            break
                        except:
                            # Nếu không có file chooser (có thể đã set được), thử cách khác
                            pass
                        
                        # Fallback: Click và tìm input ngay lập tức
                        btn.click()
                        time.sleep(0.1)  # Đợi rất ngắn (100ms) để input xuất hiện
                        # Tìm input file NGAY LẬP TỨC và set file TRƯỚC KHI dialog mở
                        for sel in file_input_selectors:
                            file_input = page.query_selector(sel)
                            if file_input:
                                # Set file NGAY LẬP TỨC để tránh dialog mở
                                try:
                                    if os.path.exists(abs_video_path):
                                        file_input.set_input_files(abs_video_path, timeout=1000)  # Timeout ngắn hơn
                                        print("    ✓ Đã set file ngay sau khi click nút upload (tránh dialog)")
                                        file_chooser_set = True  # Đánh dấu đã set
                                        time.sleep(1)
                                        break
                                except:
                                    pass
                        if file_input or file_chooser_set:
                            break
                        time.sleep(0.5)  # Nếu chưa set được, đợi thêm (ngắn hơn)
                except:
                    continue
        
        if not file_input and not file_chooser_set:
            print("    ⚠️ Không tìm thấy input file, nhưng listener sẽ xử lý khi cần")
            print("    💡 Nếu file dialog mở, nó sẽ tự động được xử lý")
        
        # Upload file (KHÔNG mở file dialog - đã có listener chặn dialog)
        if not file_chooser_set:
            print("    📎 Đang chọn file video (KHÔNG mở file dialog)...")
            
            # Đảm bảo file tồn tại
            if not os.path.exists(abs_video_path):
                print(f"    ❌ File không tồn tại: {abs_video_path}")
                try:
                    page.remove_listener("filechooser", handle_file_chooser)
                except:
                    pass
                return False
            
            # Nếu đã set file qua chooser listener, không cần set lại
            if file_chooser_set:
                print("    ✓ File đã được set qua file chooser listener")
                time.sleep(2)
            elif file_input:
                try:
                    # Set file trực tiếp (KHÔNG click, KHÔNG focus)
                    # Listener sẽ tự động chặn nếu dialog mở
                    file_input.set_input_files(abs_video_path, timeout=3000)
                    print("    ✓ Đã chọn file video (KHÔNG mở file dialog)")
                    time.sleep(2)
                except Exception as e:
                    # Nếu lỗi, có thể dialog đã mở và listener đã xử lý
                    if file_chooser_set:
                        print("    ✓ File đã được set qua listener")
                    else:
                        print(f"    ⚠️ Lỗi khi set file: {e}")
                        print("    💡 Thử tìm lại input file...")
                        # Tìm lại input file
                        time.sleep(1)
                        file_input_new = None
                        for selector in file_input_selectors:
                            try:
                                file_input_new = page.query_selector(selector)
                                if file_input_new:
                                    break
                            except:
                                continue
                        
                        if file_input_new:
                            try:
                                file_input_new.set_input_files(abs_video_path, timeout=3000)
                                print("    ✓ Đã chọn file video (cách 2)")
                                time.sleep(2)
                            except:
                                if not file_chooser_set:
                                    print("    ⚠️ Không thể set file, nhưng tiếp tục...")
                        else:
                            if not file_chooser_set:
                                print("    ❌ Không thể tìm lại input file")
                                try:
                                    page.remove_listener("filechooser", handle_file_chooser)
                                except:
                                    pass
                                return False
        
        # Kiểm tra xem file đã được set chưa
        if not file_chooser_set and file_input:
            # Đợi một chút để xem listener có xử lý không
            time.sleep(1)
            # Kiểm tra lại
            try:
                files = file_input.get_attribute("value") or ""
                if not files and not file_chooser_set:
                    print("    ⚠️ File có thể chưa được set, nhưng tiếp tục...")
            except:
                pass
        
        # Gỡ listener sau khi xong
        try:
            page.remove_listener("filechooser", handle_file_chooser)
        except:
            pass
        
        # Chờ dialog upload xuất hiện
        print("    ⏳ Đang chờ dialog upload...")
        time.sleep(5)
        
        # Chờ Facebook quét bản quyền xong (CHỈ CHỜ, KHÔNG NHẬP GÌ)
        print("    🔍 Đang chờ Facebook quét bản quyền...")
        max_wait_scan = 120  # Chờ tối đa 2 phút để quét bản quyền
        start_scan = time.time()
        scan_complete = False
        
        while time.time() - start_scan < max_wait_scan:
            try:
                # Kiểm tra xem còn thông báo "Đang kiểm tra" không
                checking_indicators = [
                    'div:has-text("Đang kiểm tra nội dung có bản quyền")',
                    'div:has-text("Checking for copyrighted content")',
                    'div:has-text("Đang xử lý")',
                    'div:has-text("Processing")',
                    'div:has-text("Đang tải lên")',
                    'div:has-text("Uploading")',
                ]
                
                is_checking = False
                for indicator in checking_indicators:
                    try:
                        elem = page.query_selector(indicator)
                        if elem and elem.is_visible():
                            is_checking = True
                            break
                    except:
                        continue
                
                # Kiểm tra xem nút "Tiếp" đã xuất hiện và enabled chưa (dấu hiệu quét xong)
                next_button_selectors = [
                    'div[aria-label*="Tiếp"]',
                    'div[aria-label*="Next"]',
                    'button:has-text("Tiếp")',
                    'button:has-text("Next")',
                    'div[role="button"]:has-text("Tiếp")',
                    'div[role="button"]:has-text("Next")',
                ]
                
                next_button_ready = None
                for selector in next_button_selectors:
                    try:
                        btn = page.query_selector(selector)
                        if btn and btn.is_visible():
                            # Kiểm tra xem button có disabled không
                            disabled = btn.get_attribute("disabled") or btn.get_attribute("aria-disabled") == "true"
                            if not disabled:
                                next_button_ready = btn
                                break
                    except:
                        continue
                
                # Nếu không còn thông báo kiểm tra VÀ có nút "Tiếp" enabled -> quét xong
                if not is_checking and next_button_ready:
                    scan_complete = True
                    elapsed = int(time.time() - start_scan)
                    print(f"    ✅ Facebook đã quét bản quyền xong (sau {elapsed} giây)")
                    break
                
                # Hiển thị tiến trình mỗi 10 giây
                elapsed = int(time.time() - start_scan)
                if elapsed > 0 and elapsed % 10 == 0:
                    status = "đang quét" if is_checking else "đang chờ nút Tiếp"
                    print(f"    ⏳ Đã chờ {elapsed} giây - {status}...")
                    
            except Exception as e:
                pass
            
            time.sleep(2)
        
        if not scan_complete:
            print(f"    ⚠️ Đã chờ {max_wait_scan} giây nhưng chưa xác nhận quét xong")
            print("    💡 Tiếp tục thử click nút 'Tiếp'...")
        
        # Click "Tiếp" LẦN 1 (sau khi quét bản quyền xong)
        print("    🔍 Đang tìm nút 'Tiếp' (lần 1 - sau quét bản quyền)...")
        time.sleep(2)  # Chờ một chút để đảm bảo UI đã cập nhật
        
        next_button_selectors = [
            'div[aria-label*="Tiếp"]',
            'div[aria-label*="Next"]',
            'button:has-text("Tiếp")',
            'button:has-text("Next")',
            'div[role="button"]:has-text("Tiếp")',
            'div[role="button"]:has-text("Next")',
            'span:has-text("Tiếp")',
            'span:has-text("Next")',
            # Thêm nhiều selector khác
            'div[role="button"][aria-label*="Tiếp"]',
            'div[role="button"][aria-label*="Next"]',
            'button[aria-label*="Tiếp"]',
            'button[aria-label*="Next"]',
            # Tìm bằng text trong toàn bộ page
            'div:has-text("Tiếp"):has(div[role="button"])',
            'div:has-text("Next"):has(div[role="button"])',
        ]
        
        # Đợi nút "Tiếp" enabled (polling) - tương tự như lần 2
        next_button = None
        max_wait_next = 30  # Chờ tối đa 30 giây để nút enabled
        start_wait = time.time()
        button_clicked = False
        
        while not button_clicked and (time.time() - start_wait) < max_wait_next:
            for selector in next_button_selectors:
                try:
                    next_button = page.query_selector(selector)
                    if next_button and next_button.is_visible():
                        # Scroll vào view để đảm bảo nút visible
                        try:
                            next_button.scroll_into_view_if_needed()
                            time.sleep(0.5)
                        except:
                            pass
                        
                        # Kiểm tra xem button có disabled không (nhiều cách)
                        disabled = False
                        try:
                            disabled_attr = next_button.get_attribute("disabled")
                            aria_disabled = next_button.get_attribute("aria-disabled")
                            class_name = next_button.get_attribute("class") or ""
                            
                            disabled = (
                                disabled_attr is not None and disabled_attr != "false" or
                                aria_disabled == "true" or
                                "disabled" in class_name.lower()
                            )
                        except:
                            pass
                        
                        # Kiểm tra bằng JavaScript xem có thực sự disabled không
                        try:
                            is_disabled_js = page.evaluate("""
                                (btn) => {
                                    return btn.disabled || 
                                           btn.getAttribute('aria-disabled') === 'true' ||
                                           btn.classList.contains('disabled') ||
                                           window.getComputedStyle(btn).pointerEvents === 'none' ||
                                           window.getComputedStyle(btn).opacity === '0.5';
                                }
                            """, next_button)
                            if is_disabled_js:
                                disabled = True
                        except:
                            pass
                        
                        if not disabled:
                            print("    ⏭️ Tìm thấy nút 'Tiếp' (lần 1) và đã enabled, đang click...")
                            
                            # Thử nhiều cách click
                            click_success = False
                            
                            # Cách 1: Click thông thường với force
                            try:
                                next_button.click(timeout=5000, force=True)
                                time.sleep(2)
                                click_success = True
                                print("    ✓ Đã click nút 'Tiếp' (lần 1 - cách 1)")
                            except Exception as e1:
                                print(f"    ⚠️ Click thông thường không thành công: {e1}")
                                
                                # Cách 2: Click bằng JavaScript
                                try:
                                    page.evaluate("""
                                        (btn) => {
                                            btn.click();
                                        }
                                    """, next_button)
                                    time.sleep(2)
                                    click_success = True
                                    print("    ✓ Đã click nút 'Tiếp' (lần 1 - bằng JavaScript)")
                                except Exception as e2:
                                    print(f"    ⚠️ Click bằng JavaScript không thành công: {e2}")
                                    
                                    # Cách 3: Click bằng dispatchEvent
                                    try:
                                        page.evaluate("""
                                            (btn) => {
                                                const event = new MouseEvent('click', {
                                                    bubbles: true,
                                                    cancelable: true,
                                                    view: window
                                                });
                                                btn.dispatchEvent(event);
                                            }
                                        """, next_button)
                                        time.sleep(2)
                                        click_success = True
                                        print("    ✓ Đã click nút 'Tiếp' (lần 1 - bằng dispatchEvent)")
                                    except Exception as e3:
                                        print(f"    ⚠️ Click bằng dispatchEvent không thành công: {e3}")
                            
                            if click_success:
                                # Kiểm tra xem có chuyển trang không (kiểm tra nhiều dấu hiệu)
                                time.sleep(2)
                                
                                # Kiểm tra xem có vào trang "Chỉnh sửa thước phim" chưa
                                page_changed = False
                                
                                # Dấu hiệu 1: Có ô "Tiêu đề thước phim" xuất hiện
                                try:
                                    title_exists = page.query_selector('input[placeholder*="Tiêu đề"], input[placeholder*="title"], input[placeholder*="Tiêu đề thước phim"]')
                                    if title_exists and title_exists.is_visible():
                                        print("    ✅ Đã click nút 'Tiếp' (lần 1) thành công (ô tiêu đề đã xuất hiện)")
                                        page_changed = True
                                except:
                                    pass
                                
                                # Dấu hiệu 2: Có text "Tiêu đề thước phim" hoặc "Chỉnh sửa thước phim" trên trang
                                if not page_changed:
                                    try:
                                        page_text = page.evaluate("() => document.body.innerText || ''")
                                        if "Tiêu đề thước phim" in page_text or "Chỉnh sửa thước phim" in page_text or "Edit Reel" in page_text:
                                            print("    ✅ Đã click nút 'Tiếp' (lần 1) thành công (đã vào trang chỉnh sửa)")
                                            page_changed = True
                                    except:
                                        pass
                                
                                # Dấu hiệu 3: URL thay đổi hoặc có dialog "Chỉnh sửa thước phim"
                                if not page_changed:
                                    try:
                                        current_url = page.url
                                        if "edit" in current_url.lower() or "reel" in current_url.lower():
                                            print("    ✅ Đã click nút 'Tiếp' (lần 1) thành công (URL đã thay đổi)")
                                            page_changed = True
                                    except:
                                        pass
                                
                                # Dấu hiệu 4: Có ô "Thêm thẻ" xuất hiện
                                if not page_changed:
                                    try:
                                        tags_exists = page.query_selector('input[placeholder*="Thêm thẻ"], input[placeholder*="Add tags"]')
                                        if tags_exists and tags_exists.is_visible():
                                            print("    ✅ Đã click nút 'Tiếp' (lần 1) thành công (ô thêm thẻ đã xuất hiện)")
                                            page_changed = True
                                    except:
                                        pass
                                
                                # Nếu đã chuyển trang, đánh dấu thành công
                                if page_changed:
                                    button_clicked = True
                                    break
                                
                                # Nếu chưa chuyển trang, kiểm tra xem nút "Tiếp" còn tồn tại không
                                # (có thể là nút mới ở trang mới)
                                try:
                                    still_exists = page.query_selector(selector)
                                    if still_exists and still_exists.is_visible():
                                        # Kiểm tra xem có phải là nút mới không (bằng cách kiểm tra context)
                                        # Nếu có ô "Tiêu đề thước phim" gần đó, đây là nút "Tiếp" lần 2
                                        try:
                                            parent = still_exists.evaluate_handle("el => el.closest('div, form, section')")
                                            if parent:
                                                parent_text = page.evaluate("el => el.innerText || ''", parent)
                                                if "Tiêu đề thước phim" in parent_text or "Thêm thẻ" in parent_text:
                                                    print("    ✅ Đã click nút 'Tiếp' (lần 1) thành công (đã vào trang chỉnh sửa, đây là nút Tiếp lần 2)")
                                                    button_clicked = True
                                                    break
                                        except:
                                            pass
                                        
                                        # Nếu không phải nút mới, có thể chưa chuyển trang
                                        print("    ⚠️ Nút 'Tiếp' vẫn còn, kiểm tra lại...")
                                except:
                                    # Nếu không tìm thấy nút, có thể đã chuyển trang
                                    print("    ✅ Đã click nút 'Tiếp' (lần 1) thành công (nút không còn)")
                                    button_clicked = True
                                    break
                        else:
                            # Nút bị disabled, đợi thêm
                            elapsed = int(time.time() - start_wait)
                            if elapsed % 5 == 0 and elapsed > 0:
                                print(f"    ⏳ Đang chờ nút 'Tiếp' (lần 1) enabled... ({elapsed}s)")
                except:
                    continue
            
            if not button_clicked:
                time.sleep(1)
        
        if not button_clicked:
            print("    ⚠️ Không tìm thấy nút 'Tiếp' (lần 1) hoặc nút bị disabled quá lâu")
            print("    💡 Vui lòng click nút 'Tiếp' thủ công sau khi Facebook quét bản quyền xong")
            print("    💡 Tool sẽ tiếp tục sau 10 giây...")
            time.sleep(10)
        
        # Sau khi click "Tiếp" lần 1, chờ giao diện load và nhập nội dung
        print("    📝 Đang tìm ô 'Tiêu đề thước phim' và 'Thêm thẻ' (sau khi click Tiếp lần 1)...")
        time.sleep(2)  # Chờ giao diện load
        
        # Selectors cho ô "Tiêu đề thước phim" (Reel title) - nhiều cách tìm
        title_selectors = [
            # Tìm bằng placeholder (ưu tiên)
            'input[placeholder*="Tiêu đề thước phim"]',
            'input[placeholder*="Đặt tiêu đề"]',
            'input[placeholder*="Set a title"]',
            'textarea[placeholder*="Tiêu đề thước phim"]',
            'textarea[placeholder*="Đặt tiêu đề"]',
            'textarea[placeholder*="Set a title"]',
            # Tìm bằng aria-label
            'input[aria-label*="Tiêu đề thước phim"]',
            'input[aria-label*="Reel title"]',
            'input[aria-label*="Title"]',
            'textarea[aria-label*="Tiêu đề thước phim"]',
            'textarea[aria-label*="Reel title"]',
            # Tìm bằng contenteditable
            'div[contenteditable="true"][placeholder*="Tiêu đề"]',
            'div[contenteditable="true"][placeholder*="title"]',
            # Tìm bằng label text gần đó
            'label:has-text("Tiêu đề thước phim") + input',
            'label:has-text("Tiêu đề thước phim") ~ input',
            'label:has-text("Reel title") + input',
            # Tìm bằng data attribute
            'input[data-testid*="title"]',
            'input[data-testid*="reel-title"]',
            'textarea[data-testid*="title"]',
            # Tìm bằng name attribute
            'input[name*="title"]',
            'textarea[name*="title"]',
            # Tìm bằng type và vị trí (input text đầu tiên trong form)
            'form input[type="text"]:first-of-type',
            'div[role="dialog"] input[type="text"]:first-of-type',
        ]
        
        # Selectors cho ô "Thêm thẻ" (Add tags)
        tags_selectors = [
            'input[placeholder*="Thêm thẻ"]',
            'input[placeholder*="Add tags"]',
            'input[aria-label*="Thêm thẻ"]',
            'input[aria-label*="Add tags"]',
            'textarea[placeholder*="Thêm thẻ"]',
            'textarea[placeholder*="Add tags"]',
            'div[contenteditable="true"][placeholder*="Thêm thẻ"]',
        ]
        
        # Nhập vào "Tiêu đề thước phim" - tìm bằng nhiều cách
        title_entered = False
        if caption_text:
            title_input = None
            max_retries = 8  # Tăng số lần thử
            
            # Cách 1: Tìm bằng selector
            for retry in range(max_retries):
                for selector in title_selectors:
                    try:
                        title_input = page.query_selector(selector)
                        if title_input and title_input.is_visible():
                            # Kiểm tra thêm: xem có phải là ô tiêu đề không (có placeholder hoặc label gần đó)
                            try:
                                placeholder = title_input.get_attribute("placeholder") or ""
                                if "tiêu đề" in placeholder.lower() or "title" in placeholder.lower() or "đặt tiêu đề" in placeholder.lower():
                                    break
                            except:
                                pass
                            # Nếu không có placeholder, vẫn dùng nếu là input đầu tiên
                            if retry >= 3:  # Sau 3 lần thử, chấp nhận input đầu tiên
                                break
                    except:
                        continue
                
                if title_input:
                    break
                
                if retry < max_retries - 1:
                    time.sleep(1)
            
            # Cách 2: Tìm bằng text "Tiêu đề thước phim" gần đó (dùng JavaScript để tìm selector)
            if not title_input:
                try:
                    # Dùng JavaScript để tìm selector của input gần text "Tiêu đề thước phim"
                    selector_info = page.evaluate("""
                        () => {
                            // Tìm tất cả elements có chứa "Tiêu đề thước phim"
                            const allElements = document.querySelectorAll('*');
                            for (let el of allElements) {
                                const text = el.innerText?.toLowerCase() || el.textContent?.toLowerCase() || '';
                                if (text.includes('tiêu đề thước phim') || text.includes('reel title') || text.includes('đặt tiêu đề')) {
                                    // Tìm input gần đó
                                    let parent = el;
                                    for (let i = 0; i < 5 && parent; i++) {
                                        const inputs = parent.querySelectorAll('input[type="text"], textarea, input:not([type="hidden"]), div[contenteditable="true"]');
                                        for (let inp of inputs) {
                                            if (inp.offsetParent !== null && inp.style.display !== 'none' && inp.style.visibility !== 'hidden') {
                                                // Tạo unique selector
                                                if (inp.id) return '#' + inp.id;
                                                if (inp.name) return `input[name="${inp.name}"]`;
                                                if (inp.className) {
                                                    const classes = Array.from(inp.classList).filter(c => c && !c.includes('fb-'));
                                                    if (classes.length > 0) {
                                                        return inp.tagName.toLowerCase() + '.' + classes[0];
                                                    }
                                                }
                                                // Fallback: tìm bằng vị trí
                                                const siblings = Array.from(parent.children);
                                                const index = siblings.indexOf(inp);
                                                if (index >= 0) {
                                                    return `${inp.tagName.toLowerCase()}:nth-of-type(${index + 1})`;
                                                }
                                            }
                                        }
                                        parent = parent.parentElement;
                                    }
                                }
                            }
                            return null;
                        }
                    """)
                    
                    if selector_info:
                        try:
                            title_input = page.query_selector(selector_info)
                        except:
                            pass
                except Exception as e:
                    pass
            
            # Cách 3: Tìm tất cả input trong dialog và chọn input phù hợp
            if not title_input:
                try:
                    # Tìm trong dialog "Chỉnh sửa thước phim"
                    dialog = page.query_selector('div[role="dialog"], div[aria-label*="Chỉnh sửa"], div[aria-label*="Edit"]')
                    search_container = dialog if dialog else page
                    
                    all_inputs = search_container.query_selector_all('input[type="text"], textarea, input:not([type="hidden"]), div[contenteditable="true"]')
                    for inp in all_inputs:
                        try:
                            if inp.is_visible():
                                placeholder = (inp.get_attribute("placeholder") or "").lower()
                                aria_label = (inp.get_attribute("aria-label") or "").lower()
                                # Kiểm tra placeholder hoặc aria-label
                                if ("tiêu đề" in placeholder or "title" in placeholder or 
                                    "tiêu đề" in aria_label or "title" in aria_label or
                                    not placeholder):  # Nếu placeholder rỗng, có thể là ô tiêu đề
                                    # Kiểm tra thêm: xem có text "Tiêu đề thước phim" gần đó không
                                    try:
                                        parent = inp.evaluate_handle("el => el.closest('div, section, form')")
                                        if parent:
                                            parent_text = page.evaluate("el => el.innerText", parent).lower()
                                            if "tiêu đề thước phim" in parent_text or "reel title" in parent_text:
                                                title_input = inp
                                                break
                                    except:
                                        # Nếu không kiểm tra được, vẫn dùng nếu là input đầu tiên
                                        if not title_input:
                                            title_input = inp
                        except:
                            continue
                except:
                    pass
            
            if title_input:
                try:
                    # Scroll vào view để đảm bảo element visible
                    title_input.scroll_into_view_if_needed()
                    time.sleep(0.5)
                    
                    title_input.click()
                    time.sleep(0.5)
                    page.keyboard.press("Control+A")
                    time.sleep(0.3)
                    title_input.fill(caption_text)
                    time.sleep(1)
                    title_entered = True
                    print("    ✓ Đã nhập nội dung vào 'Tiêu đề thước phim'")
                except Exception as e:
                    try:
                        title_input.scroll_into_view_if_needed()
                        time.sleep(0.5)
                        title_input.click()
                        time.sleep(0.5)
                        page.keyboard.press("Control+A")
                        time.sleep(0.3)
                        page.keyboard.type(caption_text, delay=50)
                        time.sleep(1)
                        title_entered = True
                        print("    ✓ Đã nhập tiêu đề (bằng keyboard.type)")
                    except Exception as e2:
                        print(f"    ⚠️ Không nhập được tiêu đề: {e2}")
                        # Thử cách cuối: dùng evaluate để set value trực tiếp
                        try:
                            page.evaluate("""
                                (element, value) => {
                                    element.value = value;
                                    element.dispatchEvent(new Event('input', { bubbles: true }));
                                    element.dispatchEvent(new Event('change', { bubbles: true }));
                                }
                            """, title_input, caption_text)
                            time.sleep(1)
                            title_entered = True
                            print("    ✓ Đã nhập tiêu đề (bằng JavaScript)")
                        except Exception as e3:
                            print(f"    ⚠️ Không nhập được tiêu đề bằng cả 3 cách: {e3}")
            else:
                print("    ⚠️ Không tìm thấy ô 'Tiêu đề thước phim'")
                print("    💡 Vui lòng nhập tiêu đề thủ công vào ô 'Tiêu đề thước phim'")
        
        # Nhập vào "Thêm thẻ"
        tags_entered = False
        if hashtags_string:
            tags_input = None
            max_retries = 5
            for retry in range(max_retries):
                for selector in tags_selectors:
                    try:
                        tags_input = page.query_selector(selector)
                        if tags_input and tags_input.is_visible():
                            break
                    except:
                        continue
                
                if tags_input:
                    break
                
                if retry < max_retries - 1:
                    time.sleep(1)
            
            if tags_input:
                try:
                    tags_input.click()
                    time.sleep(0.5)
                    page.keyboard.press("Control+A")
                    time.sleep(0.3)
                    tags_input.fill(hashtags_string)
                    time.sleep(1)
                    tags_entered = True
                    print("    ✓ Đã nhập hashtags vào 'Thêm thẻ'")
                except Exception as e:
                    try:
                        tags_input.click()
                        time.sleep(0.5)
                        page.keyboard.press("Control+A")
                        time.sleep(0.3)
                        page.keyboard.type(hashtags_string, delay=50)
                        time.sleep(1)
                        tags_entered = True
                        print("    ✓ Đã nhập hashtags (bằng keyboard.type)")
                    except Exception as e2:
                        print(f"    ⚠️ Không nhập được hashtags: {e2}")
            else:
                print("    ⚠️ Không tìm thấy ô 'Thêm thẻ'")
        
        # Sau khi nhập xong tiêu đề và hashtags, click "Tiếp" LẦN 2
        print("    🔍 Đang tìm nút 'Tiếp' (lần 2 - sau khi nhập tiêu đề và hashtags)...")
        time.sleep(2)  # Chờ đủ lâu để đảm bảo đã nhập xong và UI đã cập nhật
        
        # Kiểm tra và đóng modal "Rời khỏi trang?" nếu có (modal này che phủ nút "Tiếp")
        print("    🔍 Đang kiểm tra modal 'Rời khỏi trang?'...")
        modal_closed = False
        modal_selectors = [
            'div[role="dialog"]:has-text("Rời khỏi trang")',
            'div[role="dialog"]:has-text("Leave page")',
            'div[aria-label*="Rời khỏi trang"]',
            'div[aria-label*="Leave page"]',
        ]
        
        for modal_selector in modal_selectors:
            try:
                modal = page.query_selector(modal_selector)
                if modal and modal.is_visible():
                    print("    ⚠️ Phát hiện modal 'Rời khỏi trang?', đang đóng...")
                    # Tìm nút "Tiếp tục chỉnh sửa" (Continue editing)
                    continue_editing_selectors = [
                        'button:has-text("Tiếp tục chỉnh sửa")',
                        'button:has-text("Continue editing")',
                        'div[role="button"]:has-text("Tiếp tục chỉnh sửa")',
                        'div[role="button"]:has-text("Continue editing")',
                        'span:has-text("Tiếp tục chỉnh sửa")',
                        'span:has-text("Continue editing")',
                    ]
                    
                    for btn_selector in continue_editing_selectors:
                        try:
                            continue_btn = page.query_selector(btn_selector)
                            if continue_btn and continue_btn.is_visible():
                                continue_btn.click()
                                time.sleep(1)
                                modal_closed = True
                                print("    ✓ Đã đóng modal 'Rời khỏi trang?'")
                                break
                        except:
                            continue
                    
                    # Nếu không tìm thấy nút "Tiếp tục chỉnh sửa", thử tìm và click nút đóng (X) hoặc ESC
                    if not modal_closed:
                        try:
                            # Thử nhấn ESC để đóng modal
                            page.keyboard.press("Escape")
                            time.sleep(1)
                            modal_closed = True
                            print("    ✓ Đã đóng modal bằng ESC")
                        except:
                            pass
                    
                    break
            except:
                continue
        
        if not modal_closed:
            # Kiểm tra lại bằng cách tìm text "Rời khỏi trang" trong toàn bộ page
            try:
                page_text = page.evaluate("() => document.body.innerText")
                if "Rời khỏi trang" in page_text or "Leave page" in page_text:
                    # Tìm và click nút "Tiếp tục chỉnh sửa" bằng JavaScript
                    closed = page.evaluate("""
                        () => {
                            const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
                            for (let btn of buttons) {
                                const text = btn.innerText || btn.textContent || '';
                                if (text.includes('Tiếp tục chỉnh sửa') || text.includes('Continue editing')) {
                                    btn.click();
                                    return true;
                                }
                            }
                            return false;
                        }
                    """)
                    if closed:
                        time.sleep(1)
                        modal_closed = True
                        print("    ✓ Đã đóng modal bằng JavaScript")
            except:
                pass
        
        # Đợi nút "Tiếp" enabled (polling)
        next_button_2 = None
        max_wait_next = 30  # Chờ tối đa 30 giây để nút enabled
        start_wait = time.time()
        button_clicked = False
        
        while not button_clicked and (time.time() - start_wait) < max_wait_next:
            for selector in next_button_selectors:
                try:
                    next_button_2 = page.query_selector(selector)
                    if next_button_2 and next_button_2.is_visible():
                        # Scroll vào view để đảm bảo nút visible
                        try:
                            next_button_2.scroll_into_view_if_needed()
                            time.sleep(0.5)
                        except:
                            pass
                        
                        # Kiểm tra xem button có disabled không (nhiều cách)
                        disabled = False
                        try:
                            disabled_attr = next_button_2.get_attribute("disabled")
                            aria_disabled = next_button_2.get_attribute("aria-disabled")
                            class_name = next_button_2.get_attribute("class") or ""
                            
                            disabled = (
                                disabled_attr is not None and disabled_attr != "false" or
                                aria_disabled == "true" or
                                "disabled" in class_name.lower()
                            )
                        except:
                            pass
                        
                        # Kiểm tra bằng JavaScript xem có thực sự disabled không
                        try:
                            is_disabled_js = page.evaluate("""
                                (btn) => {
                                    return btn.disabled || 
                                           btn.getAttribute('aria-disabled') === 'true' ||
                                           btn.classList.contains('disabled') ||
                                           window.getComputedStyle(btn).pointerEvents === 'none';
                                }
                            """, next_button_2)
                            if is_disabled_js:
                                disabled = True
                        except:
                            pass
                        
                        if not disabled:
                            # Kiểm tra lại xem có modal che phủ không
                            try:
                                has_modal = page.evaluate("""
                                    () => {
                                        const dialogs = document.querySelectorAll('div[role="dialog"]');
                                        for (let dialog of dialogs) {
                                            const text = dialog.innerText || dialog.textContent || '';
                                            if (text.includes('Rời khỏi trang') || text.includes('Leave page')) {
                                                return true;
                                            }
                                        }
                                        return false;
                                    }
                                """)
                                if has_modal:
                                    print("    ⚠️ Vẫn còn modal 'Rời khỏi trang?', đang đóng lại...")
                                    # Đóng modal bằng ESC
                                    page.keyboard.press("Escape")
                                    time.sleep(1)
                                    # Hoặc tìm và click "Tiếp tục chỉnh sửa"
                                    page.evaluate("""
                                        () => {
                                            const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
                                            for (let btn of buttons) {
                                                const text = btn.innerText || btn.textContent || '';
                                                if (text.includes('Tiếp tục chỉnh sửa') || text.includes('Continue editing')) {
                                                    btn.click();
                                                    return;
                                                }
                                            }
                                        }
                                    """)
                                    time.sleep(1)
                            except:
                                pass
                            
                            print("    ⏭️ Tìm thấy nút 'Tiếp' (lần 2) và đã enabled, đang click...")
                            
                            # Thử nhiều cách click
                            click_success = False
                            
                            # Cách 1: Click thông thường với force (bỏ qua element che phủ)
                            try:
                                # Thử click với force=True để bỏ qua element che phủ
                                next_button_2.click(timeout=5000, force=True)
                                time.sleep(2)
                                click_success = True
                                print("    ✓ Đã click nút 'Tiếp' (cách 1 - force)")
                            except Exception as e1:
                                print(f"    ⚠️ Click thông thường không thành công: {e1}")
                                
                                # Cách 2: Click bằng JavaScript
                                try:
                                    page.evaluate("""
                                        (btn) => {
                                            btn.click();
                                        }
                                    """, next_button_2)
                                    time.sleep(2)
                                    click_success = True
                                    print("    ✓ Đã click nút 'Tiếp' (bằng JavaScript)")
                                except Exception as e2:
                                    print(f"    ⚠️ Click bằng JavaScript không thành công: {e2}")
                                    
                                    # Cách 3: Click bằng dispatchEvent
                                    try:
                                        page.evaluate("""
                                            (btn) => {
                                                const event = new MouseEvent('click', {
                                                    bubbles: true,
                                                    cancelable: true,
                                                    view: window
                                                });
                                                btn.dispatchEvent(event);
                                            }
                                        """, next_button_2)
                                        time.sleep(2)
                                        click_success = True
                                        print("    ✓ Đã click nút 'Tiếp' (bằng dispatchEvent)")
                                    except Exception as e3:
                                        print(f"    ⚠️ Click bằng dispatchEvent không thành công: {e3}")
                            
                            if click_success:
                                # Kiểm tra xem có chuyển trang không (kiểm tra nhiều dấu hiệu)
                                time.sleep(2)
                                
                                page_changed = False
                                
                                # Dấu hiệu 1: Có nút "Post" hoặc "Đăng" xuất hiện
                                try:
                                    post_exists = page.query_selector('div[aria-label="Post"], div[aria-label="Đăng"], button[aria-label="Post"], button[aria-label="Đăng"]')
                                    if post_exists and post_exists.is_visible():
                                        print("    ✅ Đã click nút 'Tiếp' (lần 2) thành công (nút Post đã xuất hiện)")
                                        page_changed = True
                                except:
                                    pass
                                
                                # Dấu hiệu 2: Có text "Post" hoặc "Đăng" trên trang
                                if not page_changed:
                                    try:
                                        page_text = page.evaluate("() => document.body.innerText || ''")
                                        if "Đăng" in page_text or "Post" in page_text:
                                            # Kiểm tra xem có phải là nút Post không
                                            post_buttons = page.query_selector_all('div[role="button"], button')
                                            for btn in post_buttons:
                                                try:
                                                    btn_text = btn.inner_text() or ""
                                                    if "Đăng" in btn_text or "Post" in btn_text:
                                                        print("    ✅ Đã click nút 'Tiếp' (lần 2) thành công (nút Post đã xuất hiện)")
                                                        page_changed = True
                                                        break
                                                except:
                                                    continue
                                    except:
                                        pass
                                
                                # Dấu hiệu 3: Không còn ô "Tiêu đề thước phim" (đã rời khỏi trang chỉnh sửa)
                                if not page_changed:
                                    try:
                                        title_exists = page.query_selector('input[placeholder*="Tiêu đề thước phim"], input[placeholder*="Tiêu đề"]')
                                        if not title_exists or not title_exists.is_visible():
                                            print("    ✅ Đã click nút 'Tiếp' (lần 2) thành công (đã rời khỏi trang chỉnh sửa)")
                                            page_changed = True
                                    except:
                                        pass
                                
                                # Dấu hiệu 4: URL thay đổi
                                if not page_changed:
                                    try:
                                        current_url = page.url
                                        if "edit" not in current_url.lower() and "reel" not in current_url.lower():
                                            print("    ✅ Đã click nút 'Tiếp' (lần 2) thành công (URL đã thay đổi)")
                                            page_changed = True
                                    except:
                                        pass
                                
                                # Nếu đã chuyển trang, đánh dấu thành công
                                if page_changed:
                                    button_clicked = True
                                    break
                                
                                # Nếu chưa chuyển trang, kiểm tra xem nút "Tiếp" còn tồn tại không
                                try:
                                    still_exists = page.query_selector(selector)
                                    if still_exists and still_exists.is_visible():
                                        # Kiểm tra xem có phải là nút mới không (bằng cách kiểm tra context)
                                        # Nếu có nút "Post" gần đó, đây là trang mới
                                        try:
                                            parent = still_exists.evaluate_handle("el => el.closest('div, form, section')")
                                            if parent:
                                                parent_text = page.evaluate("el => el.innerText || ''", parent)
                                                if "Post" in parent_text or "Đăng" in parent_text:
                                                    print("    ✅ Đã click nút 'Tiếp' (lần 2) thành công (đã vào trang Post)")
                                                    button_clicked = True
                                                    break
                                        except:
                                            pass
                                        
                                        # Nếu không phải nút mới, có thể chưa chuyển trang
                                        print("    ⚠️ Nút 'Tiếp' vẫn còn, kiểm tra lại...")
                                except:
                                    # Nếu không tìm thấy nút, có thể đã chuyển trang
                                    print("    ✅ Đã click nút 'Tiếp' (lần 2) thành công (nút không còn)")
                                    button_clicked = True
                                    break
                        else:
                            # Nút bị disabled, đợi thêm
                            elapsed = int(time.time() - start_wait)
                            if elapsed % 5 == 0 and elapsed > 0:
                                print(f"    ⏳ Đang chờ nút 'Tiếp' enabled... ({elapsed}s)")
                except:
                    continue
            
            if not button_clicked:
                time.sleep(1)
        
        if not button_clicked:
            print("    ⚠️ Không tìm thấy nút 'Tiếp' (lần 2) hoặc nút bị disabled quá lâu")
            print("    💡 Vui lòng click nút 'Tiếp' thủ công sau khi đã nhập tiêu đề và hashtags")
            print("    💡 Tool sẽ tiếp tục sau 10 giây...")
            time.sleep(10)
        
        # Tìm và click nút "Post" hoặc "Đăng" - thử nhiều cách
        print("    🔍 Đang tìm nút Post/Đăng...")
        post_button = None
        
        # Cách 1: Tìm bằng aria-label
        post_button_selectors = [
            'div[aria-label="Post"]',
            'div[aria-label="Đăng"]',
            'button[aria-label="Post"]',
            'button[aria-label="Đăng"]',
            'div[aria-label*="Post"]',
            'div[aria-label*="Đăng"]',
        ]
        
        for selector in post_button_selectors:
            try:
                post_button = page.query_selector(selector)
                if post_button and post_button.is_visible():
                    print(f"    ✓ Tìm thấy nút Post bằng selector: {selector}")
                    break
            except:
                continue
        
        # Cách 2: Tìm bằng text content
        if not post_button:
            try:
                # Tìm tất cả button và div có role="button"
                all_buttons = page.query_selector_all('button, div[role="button"]')
                for btn in all_buttons:
                    try:
                        text = btn.inner_text().strip().lower()
                        if text in ['post', 'đăng', 'publish', 'xuất bản']:
                            if btn.is_visible():
                                post_button = btn
                                print(f"    ✓ Tìm thấy nút Post bằng text: {text}")
                                break
                    except:
                        continue
            except:
                pass
        
        # Cách 3: Tìm bằng data-testid
        if not post_button:
            testid_selectors = [
                'div[data-testid="react-composer-post-button"]',
                'button[data-testid*="post"]',
                'div[data-testid*="post-button"]',
            ]
            for selector in testid_selectors:
                try:
                    post_button = page.query_selector(selector)
                    if post_button and post_button.is_visible():
                        print(f"    ✓ Tìm thấy nút Post bằng data-testid")
                        break
                except:
                    continue
        
        # Cách 4: Tìm trong dialog/composer
        if not post_button:
            try:
                # Tìm trong dialog upload
                dialog = page.query_selector('div[role="dialog"]')
                if dialog:
                    buttons_in_dialog = dialog.query_selector_all('button, div[role="button"]')
                    for btn in buttons_in_dialog:
                        try:
                            text = btn.inner_text().strip().lower()
                            aria_label = btn.get_attribute("aria-label") or ""
                            if 'post' in text or 'đăng' in text or 'post' in aria_label.lower() or 'đăng' in aria_label.lower():
                                if btn.is_visible():
                                    post_button = btn
                                    print(f"    ✓ Tìm thấy nút Post trong dialog")
                                    break
                        except:
                            continue
            except:
                pass
        
        if not post_button:
            print("    ⚠️ Không tìm thấy nút Post. Vui lòng click thủ công.")
            print("    💡 Đợi video upload xong rồi click nút 'Đăng' hoặc 'Post' thủ công.")
            print("    💡 Tool sẽ tiếp tục chờ để kiểm tra upload thành công...")
            # Vẫn tiếp tục để chờ upload hoàn tất
        else:
            # Click nút Post
            print("    🚀 Đang đăng bài viết...")
            try:
                post_button.click()
                time.sleep(2)
            except Exception as e:
                print(f"    ⚠️ Không click được nút Post: {e}")
                print("    💡 Vui lòng click thủ công nút 'Đăng' hoặc 'Post'")
        
        # Chờ upload hoàn tất (kiểm tra xem dialog upload có biến mất không)
        print(f"    ⏳ Đang chờ upload hoàn tất (tối đa {max_wait_seconds} giây)...")
        print("    💡 Nếu không tìm thấy nút Post, vui lòng click thủ công và tool sẽ tự động phát hiện khi upload xong")
        
        start_time = time.time()
        upload_complete = False
        check_count = 0
        
        while time.time() - start_time < max_wait_seconds:
            try:
                check_count += 1
                elapsed = int(time.time() - start_time)
                
                # Kiểm tra xem dialog upload còn hiển thị không
                upload_dialog = page.query_selector('div[role="dialog"]')
                dialog_visible = upload_dialog and upload_dialog.is_visible() if upload_dialog else False
                
                # Kiểm tra xem có thông báo thành công không
                success_indicators = [
                    'div:has-text("Posted")',
                    'div:has-text("Đã đăng")',
                    'div:has-text("Your post")',
                    'div:has-text("Bài viết của bạn")',
                    'div:has-text("published")',
                    'div:has-text("đã xuất bản")',
                ]
                
                found_success = False
                for indicator in success_indicators:
                    try:
                        if page.query_selector(indicator):
                            found_success = True
                            break
                    except:
                        continue
                
                # Kiểm tra xem có video mới xuất hiện trên timeline không (bằng cách kiểm tra URL)
                current_url = page.url
                if fanpage_url and fanpage_url in current_url:
                    # Đang ở trang fanpage, có thể đã đăng thành công
                    if not dialog_visible:
                        found_success = True
                
                # Nếu không còn dialog và không có thông báo lỗi
                if not dialog_visible and not found_success:
                    # Kiểm tra xem có thông báo lỗi không
                    error_indicators = [
                        'div:has-text("Error")',
                        'div:has-text("Lỗi")',
                        'div:has-text("Failed")',
                        'div:has-text("Thất bại")',
                    ]
                    
                    has_error = False
                    for indicator in error_indicators:
                        try:
                            if page.query_selector(indicator):
                                has_error = True
                                break
                        except:
                            continue
                    
                    if not has_error:
                        # Không có dialog, không có lỗi -> có thể đã thành công
                        found_success = True
                
                if found_success:
                    upload_complete = True
                    print(f"    ✅ Phát hiện upload thành công sau {elapsed} giây!")
                    break
                
                # Hiển thị tiến trình mỗi 10 giây
                if check_count % 5 == 0:
                    print(f"    ⏳ Đã chờ {elapsed} giây... (dialog: {'còn' if dialog_visible else 'đã đóng'})")
                    
            except Exception as e:
                # Nếu có lỗi, tiếp tục chờ
                pass
            
            time.sleep(2)
        
        if upload_complete:
            print("    ✅ Upload hoàn tất!")
            
            # Chờ Facebook duyệt video thành công trước khi tiếp tục
            approval_success = wait_for_video_approval(page, max_wait_minutes=30)
            if approval_success:
                print("    ✅ Video đã được Facebook duyệt thành công!")
                return True
            else:
                print("    ⚠️ Không xác nhận được video đã được duyệt, nhưng sẽ tiếp tục...")
                return True  # Vẫn trả về True để tiếp tục
        elif time.time() - start_time >= max_wait_seconds:
            print(f"    ⚠️ Đã chờ {max_wait_seconds} giây nhưng chưa xác nhận được upload thành công")
            print("    💡 Nếu bạn đã click Post thủ công, video có thể đã được đăng thành công")
            print("    💡 Tool sẽ tiếp tục với video tiếp theo...")
            return True  # Giả sử thành công để tiếp tục
        else:
            print("    ⚠️ Không xác định được trạng thái upload")
            return False
        
    except Exception as e:
        print(f"    ❌ Lỗi khi upload: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

def upload_videos_from_directory(video_dir: str, page, fanpage_url: str = None, pattern: str = "*.mp4") -> dict:
    """
    Upload tất cả video trong thư mục lên Facebook.
    
    Args:
        video_dir: Thư mục chứa video
        page: Playwright page object (đã đăng nhập Facebook)
        fanpage_url: URL fanpage để đăng lên (nếu None thì đăng lên profile cá nhân)
        pattern: Pattern để tìm file video (mặc định: *.mp4)
    
    Returns:
        Dict với thống kê: {"success": count, "failed": count, "total": count}
    """
    
    if not os.path.exists(video_dir):
        print(f"❌ Thư mục không tồn tại: {video_dir}")
        return {"success": 0, "failed": 0, "total": 0}
    
    # Tìm tất cả file video
    video_files = glob.glob(os.path.join(video_dir, pattern))
    video_files = [f for f in video_files if os.path.isfile(f)]
    
    if not video_files:
        print(f"❌ Không tìm thấy video nào trong: {video_dir}")
        return {"success": 0, "failed": 0, "total": 0}
    
    print(f"📤 Tìm thấy {len(video_files)} video để upload")
    if fanpage_url:
        print(f"📄 Đăng lên fanpage: {fanpage_url}")
    
    stats = {"success": 0, "failed": 0, "total": len(video_files)}
    
    for i, video_path in enumerate(video_files, 1):
        print(f"\n{'='*60}")
        print(f"[{i}/{len(video_files)}] Xử lý: {os.path.basename(video_path)}")
        print(f"{'='*60}")
        
        # Đọc caption từ file .txt (sẽ được xử lý trong upload_video_to_facebook)
        caption = read_txt_content(video_path)
        
        # Upload video (hàm này sẽ tự động chờ video được duyệt)
        if upload_video_to_facebook(video_path, page, caption, fanpage_url):
            stats["success"] += 1
            print(f"    ✅ Video {i} đã được upload và duyệt thành công!")
        else:
            stats["failed"] += 1
            print(f"    ❌ Video {i} upload thất bại!")
        
        # Nghỉ giữa các lần upload để tránh bị Facebook chặn
        # (Video đã được duyệt trong hàm upload_video_to_facebook)
        if i < len(video_files):
            wait_time = 5  # Chờ thêm 5 giây để đảm bảo
            print(f"\n    ⏳ Chờ {wait_time} giây trước khi upload video tiếp theo...")
            time.sleep(wait_time)
    
    print(f"\n📊 Tổng kết upload: {stats['success']}/{stats['total']} thành công, {stats['failed']} thất bại")
    return stats

def hide_browser_window_after_delay(page, delay_seconds=180):
    """Ẩn cửa sổ browser sau một khoảng thời gian (mặc định 3 phút)."""
    def hide_window():
        time.sleep(delay_seconds)
        try:
            # Di chuyển cửa sổ ra ngoài màn hình (ẩn đi)
            page.evaluate("""
                if (window.moveTo) {
                    window.moveTo(-2000, -2000);
                }
            """)
            print("  ℹ️ Đã ẩn cửa sổ browser (vẫn chạy ngầm)")
        except Exception as e:
            pass  # Ignore errors when hiding
    
    thread = threading.Thread(target=hide_window, daemon=True)
    thread.start()
    return thread

def parse_count(text: str) -> int:
    """Chuyển đổi các chuỗi như '1,2K', '500' thành số nguyên."""
    if not text: return 0
    # Loại bỏ các ký tự không phải số, dấu chấm, dấu phẩy, K, M
    cleaned = re.sub(r'[^\d.,kmKM]', '', text.lower().strip())
    if not cleaned: return 0
    
    # Thay dấu phẩy bằng dấu chấm
    cleaned = cleaned.replace(',', '.')
    
    # Tìm số (phải có ít nhất 1 chữ số)
    match = re.search(r'(\d+(?:\.\d+)?)', cleaned)
    if not match: return 0
    
    try:
        num_str = match.group(1)
        # Kiểm tra chắc chắn: phải chứa ít nhất 1 chữ số
        if not num_str or not any(c.isdigit() for c in num_str):
            return 0
        num = float(num_str)
        if 'k' in text.lower(): num *= 1000
        if 'm' in text.lower(): num *= 1000000
        return int(num)
    except (ValueError, AttributeError, TypeError):
        return 0

def get_metadata_ytdlp(url: str, cookies_file: str | None) -> dict | None:
    """Lấy title + description từ yt-dlp (không tải). Dùng làm metadata thay vì scrape."""
    opts = {
        "quiet": True, "no_warnings": True,
        "cookiefile": cookies_file if cookies_file and os.path.exists(cookies_file) else None,
        "skip_download": True,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not info: return None
            title = info.get("title") or ""
            desc = info.get("description") or info.get("title") or ""
            return {"title": title, "description": desc}
    except Exception:
        return None

def download_video(info: dict, out_dir: str, cookies_file: str | None) -> str | None:
    url = info.get("url")
    if not url:
        print(f"    ❌ Không có URL")
        return None

    video_id = extract_video_id(url)
    if not video_id:
        print(f"    ❌ Không tìm thấy video ID từ URL")
        return None

    # Kiểm tra video đã tồn tại bằng video_id (tránh trùng lặp hoàn toàn)
    existing_path = check_video_exists_by_id(video_id, out_dir)
    if existing_path:
        print(f"    ℹ️ Video đã tồn tại (ID: {video_id}), bỏ qua")
        return existing_path

    title_raw = info.get("title") or "video"
    title_clean = "".join([c if (c.isalnum() or c in " _-") else "_" for c in title_raw]).strip()
    title_clean = (title_clean.replace(" ", "_")[:50] or "video")

    filename = f"{datetime.now().strftime('%Y%m%d')}_{title_clean}_{video_id}"
    out_tmpl = os.path.join(out_dir, filename + ".%(ext)s")

    # Kiểm tra lại file với tên chính xác (phòng trường hợp đã tải trong cùng ngày)
    existing_mp4 = os.path.join(out_dir, filename + ".mp4")
    if os.path.exists(existing_mp4):
        print(f"    ℹ️ File đã tồn tại, bỏ qua")
        return os.path.join(out_dir, filename)

    ck = cookies_file if cookies_file and os.path.exists(cookies_file) else None
    ydl_opts = {
        "outtmpl": out_tmpl,
        "cookiefile": ck,
        "format": "bestvideo+bestaudio/best",
        "merge_output_format": "mp4",
        "quiet": True, "no_warnings": True,
    }

    urls_to_try = [url]
    watch_url = f"https://www.facebook.com/watch/?v={video_id}"
    if "watch/?v=" not in url.lower():
        urls_to_try.append(watch_url)

    for try_url in urls_to_try:
        for retry in range(2):
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    label = "watch URL" if "watch/?v=" in try_url else "Reel URL"
                    print(f"    🔄 Tải ({label}, lần {retry + 1})...")
                    ydl.download([try_url])
                for ext in [".mp4", ".mkv", ".webm", ".m4a"]:
                    p = os.path.join(out_dir, filename + ext)
                    if os.path.exists(p):
                        if ext != ".mp4":
                            mp4 = os.path.join(out_dir, filename + ".mp4")
                            try: os.rename(p, mp4)
                            except Exception: pass
                        return os.path.join(out_dir, filename)
            except Exception as e:
                err = str(e)
                if "Unsupported URL" in err or "Private video" in err or "No video formats" in err:
                    print(f"    ⚠ {err[:80]}")
                else:
                    print(f"    ❌ Lỗi: {err[:100]}")
            time.sleep(3)
    print(f"    ❌ Không tải được sau thử watch URL + retry")
    return None

def parse_days_ago_from_text(text: str) -> int:
    """
    Parse số ngày trước từ text thẻ Reels (VD: "2 ngày", "1 tuần trước", "Hôm qua").
    Returns: số ngày (0 = hôm nay/gần đây), 999 nếu không parse được (coi như gần đây, không lọc bỏ).
    """
    if not text or not isinstance(text, str):
        return 999
    t = text.strip().lower()
    # Hôm nay / gần đây
    if re.search(r"hôm nay|vừa xong|phút trước|\d+\s*giây", t):
        return 0
    # Hôm qua
    if re.search(r"hôm qua", t):
        return 1
    # X giờ
    m = re.search(r"(\d+)\s*giờ\s*(trước)?", t)
    if m:
        h = int(m.group(1))
        return max(0, h // 24)
    # X ngày
    m = re.search(r"(\d+)\s*ngày\s*(trước)?", t)
    if m:
        return min(999, int(m.group(1)))
    # X tuần
    m = re.search(r"(\d+)\s*tuần\s*(trước)?", t)
    if m:
        return min(999, int(m.group(1)) * 7)
    # X tháng
    m = re.search(r"(\d+)\s*tháng\s*(trước)?", t)
    if m:
        return min(999, int(m.group(1)) * 30)
    return 999


def extract_caption_from_card_text(card_text: str) -> str:
    """Từ innerText của thẻ reel trên feed (Reels): bỏ like/comment/view/Xem thêm, lấy phần còn lại làm caption."""
    if not card_text or not isinstance(card_text, str):
        return ""
    skip = re.compile(
        r"^(?:\d+[\d,.]*[KkMm]?\s*(?:lượt xem|views?|Thích|likes?)|\d+[\d,.]*[KkMm]?\s*bình luận"
        r"|Xem thêm|Chia sẻ|Thích|Bình luận|Bình luận về bài viết này)\s*$",
        re.I,
    )
    lines = []
    for line in card_text.split("\n"):
        s = line.strip()
        if not s or skip.match(s):
            continue
        if len(s) < 4 and not re.search(r"[a-zA-ZÀ-ỹ]{2,}", s):
            continue
        lines.append(s)
    cap = "\n".join(lines).strip()
    if len(cap) < 10 or is_generic_title(cap):
        return ""
    return cap


def _is_bad_caption(txt: str) -> bool:
    """Loại các đoạn rõ ràng không phải caption (số like/view, UI, quảng cáo mẫu)."""
    if not txt or len(txt) < 10 or is_generic_title(txt):
        return True
    if not re.search(r"[a-zA-ZÀ-ỹ]", txt):
        return True
    if re.search(r"^(\d+[\s,\.]*(?:Thích|Like|thích|like|bình luận|lượt xem|views))$", txt, re.I):
        return True
    if re.search(r"Xuất sắc!|Chưa đọc|Thước phim của bạn|đạt.*lượt|tạo thước phim|Video Facebook", txt, re.I):
        return True
    return False


def extract_caption_from_video_page(page, video_url: str) -> str:
    """Mở tab mới, lấy caption từ trang video. Ưu tiên message/article, fallback first-match toàn trang (tránh longest để không lặp cùng 1 block)."""
    video_page = None
    try:
        video_page = page.context.new_page()
        video_page.goto(video_url, wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)
        for _ in range(3):
            video_page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(1)
        video_page.evaluate("window.scrollTo(0, 0)")
        time.sleep(1)

        msg_selectors = [
            '[data-ad-comet-preview="message"]',
            '[data-ad-preview="message"]',
            '[data-testid="post_message"]',
        ]
        containers = [
            video_page.query_selector('div[role="article"]'),
            video_page.query_selector('[role="main"]'),
            video_page.query_selector("main"),
        ]

        for container in containers:
            if not container:
                continue
            for sel in msg_selectors:
                el = container.query_selector(sel)
                if el:
                    txt = el.inner_text().strip()
                    if len(txt) > 10 and not _is_bad_caption(txt):
                        if video_page:
                            video_page.close()
                        print(f"    ✓ Message ({len(txt)} ký tự): {txt[:50]}...")
                        return txt

            for te in container.query_selector_all('div[dir="auto"], span[dir="auto"], p[dir="auto"]'):
                txt = te.inner_text().strip()
                if 10 <= len(txt) <= 3000 and not _is_bad_caption(txt):
                    if video_page:
                        video_page.close()
                    print(f"    ✓ Article/main ({len(txt)} ký tự): {txt[:50]}...")
                    return txt

        # Cuối cùng: toàn trang, lấy **đoạn đầu tiên** hợp lệ (first, không longest) để tránh lặp cùng 1 block
        try:
            lines = video_page.inner_text().split("\n")
            for line in lines:
                line = line.strip()
                if 20 <= len(line) <= 500 and not _is_bad_caption(line):
                    if video_page:
                        video_page.close()
                    print(f"    ✓ Page first ({len(line)} ký tự): {line[:50]}...")
                    return line
        except Exception:
            pass

        if video_page:
            video_page.close()
        print("    ⚠ Không tìm thấy nội dung, dùng mặc định")
        return "Video Facebook"

    except Exception as e:
        if video_page:
            try:
                video_page.close()
            except Exception:
                pass
        print(f"    ❌ Lỗi: {str(e)[:100]}")
        return "Video Facebook"


def scan_reels_feed_for_captions(page, fb_url: str, wanted_ids: set, max_scrolls: int = 60) -> dict:
    """Cuộn trang Reels, lấy caption từ mỗi thẻ. Trả về { video_id: caption } cho các id nằm trong wanted_ids."""
    id_to_caption = {}
    seen_norm = set()
    page.goto(fb_url, wait_until="domcontentloaded", timeout=60000)
    time.sleep(4)
    last_height = 0
    scrolls = 0
    while scrolls < max_scrolls:
        for a in page.query_selector_all('a[href*="/reel/"], a[href*="/videos/"], a[href*="/watch/"]'):
            try:
                href = a.get_attribute("href")
                if not href:
                    continue
                full_url = "https://www.facebook.com" + href if href.startswith("/") else href
                norm = _normalize_url(full_url)
                if norm in seen_norm:
                    continue
                seen_norm.add(norm)
                vid = extract_video_id(full_url)
                if not vid or (wanted_ids is not None and vid not in wanted_ids):
                    continue
                card_text = ""
                try:
                    parent = a.evaluate_handle("el => el.closest('div[role=\"article\"]')")
                    if parent:
                        card_text = page.evaluate("el => el.innerText", parent)
                except Exception:
                    try:
                        parent = a.evaluate_handle("el => el.closest('div')")
                        if parent:
                            card_text = page.evaluate("el => el.innerText", parent)
                    except Exception:
                        pass
                cap = extract_caption_from_card_text(card_text) if card_text else ""
                if cap:
                    id_to_caption[vid] = cap
            except Exception:
                pass
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(2)
        new_h = page.evaluate("document.body.scrollHeight")
        if new_h == last_height:
            break
        last_height = new_h
        scrolls += 1
        if wanted_ids and len(id_to_caption) >= len(wanted_ids):
            break
        if scrolls % 10 == 0:
            print(f"  ... Đã quét {scrolls} lần, có {len(id_to_caption)} caption.")
    return id_to_caption


def extract_from_reels(
    fb_url: str,
    out_dir: str,
    continuous_mode: bool = False,
    check_interval_hours: float = 2.0,
    check_duplicate_before_download: bool = False,
    top_n_first_run: int = 50,
    scan_mode: str = "first",
    scan_days: int = 0,
    top_n: int = 50,
):
    """
    Tải video từ Reels.
    
    Args:
        fb_url: URL Facebook Reels
        out_dir: Thư mục lưu video
        continuous_mode: True = chạy 24/7, mỗi chu kỳ quét theo cấu hình (scan_mode + scan_days + top_n)
        check_interval_hours: Khoảng thời gian giữa các lần kiểm tra (giờ) khi continuous_mode=True
        check_duplicate_before_download: True = so sánh với file trong folder trước khi tải
        top_n_first_run: Số video top tương tác trong lần chạy đầu (chế độ cũ)
        scan_mode: "first" | "daily" | "days_all" | "days_top_n"
            - days_all: quét X ngày (scan_days), tải tất cả
            - days_top_n: quét X ngày (scan_days), tải top N video (top_n)
        scan_days: Số ngày quét (chỉ dùng khi scan_mode là days_all hoặc days_top_n). 0 = không lọc theo ngày
        top_n: Số video tải về khi scan_mode=days_top_n (top video theo tương tác)
    """
    ensure_dir(out_dir)
    print(f"📂 Thư mục lưu trữ: {out_dir}")
    if check_duplicate_before_download:
        print("🔍 Bật quét trùng lặp: so sánh URL với file trong folder trước khi tải.")
    
    if continuous_mode:
        if scan_mode in ("days_all", "days_top_n") and scan_days > 0:
            print(f"🔄 Chế độ 24/7: Mỗi {check_interval_hours} giờ quét theo cấu hình (số ngày: {scan_days}, chế độ: {'tải tất cả' if scan_mode == 'days_all' else f'top {top_n} video'})")
        else:
            print(f"🔄 Chế độ 24/7: Kiểm tra mỗi {check_interval_hours} giờ, quét theo cấu hình hiện tại.")
        print("  💡 Nhấn Ctrl+C để dừng\n")
    
    user_data_dir = os.path.join(out_dir, "browser_data")
    cookies_file = os.path.join(out_dir, "fb_cookies.txt")
    
    playwright_instance = None
    browser = None
    page = None
    
    try:
        while True:  # Loop vô hạn nếu continuous_mode
            history = load_history(out_dir)  # Reload mỗi lần để tránh trùng
            is_first_run = len(history) == 0
            
            video_entries = []
            seen_urls = set()

            # Khởi tạo Playwright và browser - giữ mở trong suốt quá trình
            if not playwright_instance:
                playwright_instance = sync_playwright().start()
                browser = playwright_instance.chromium.launch_persistent_context(
                    user_data_dir=user_data_dir, headless=False,
                    args=["--disable-notifications", "--mute-audio"]
                )
                page = browser.pages[0] if browser.pages else browser.new_page()

            print(f"\n{'='*60}")
            print(f"🌐 [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Truy cập Reels: {fb_url}")
            page.goto(fb_url, wait_until="domcontentloaded", timeout=60000)

            # Bắt đầu timer để ẩn cửa sổ sau 3 phút (180 giây) - chỉ lần đầu
            if is_first_run:
                hide_browser_window_after_delay(page, delay_seconds=180)
                print("  ⏱️ Cửa sổ sẽ tự động ẩn sau 3 phút để bạn có thời gian xác thực đăng nhập...")

            if not check_logged_in(page):
                print("🔑 VUI LÒNG ĐĂNG NHẬP FACEBOOK...")
                print("  💡 Bạn có 3 phút để đăng nhập và xác thực thiết bị. Cửa sổ sẽ tự động ẩn sau đó.")
                while not check_logged_in(page):
                    if page.is_closed(): 
                        if continuous_mode:
                            time.sleep(60)
                            continue
                        return
                    time.sleep(2)
                print("✅ Đăng nhập thành công!")

            print("🔍 Đang quét Reels và tính điểm tương tác trực tiếp...")

            last_height = 0
            scroll_attempts = 0
            # Khi dùng chế độ theo số ngày (days_all/days_top_n) hoặc continuous: scroll đủ để có nội dung trong khoảng ngày
            if scan_mode in ("days_all", "days_top_n") and scan_days > 0:
                max_scrolls = min(80, 20 + scan_days * 5)  # scroll tương ứng số ngày cần quét
            elif continuous_mode:
                max_scrolls = 15  # 24/7: mỗi chu kỳ scroll vừa đủ
            elif is_first_run:
                max_scrolls = 80
            else:
                max_scrolls = 10

            while scroll_attempts < max_scrolls:
                # Tìm các video trên trang Reels
                video_elements = page.query_selector_all('a[href*="/reel/"], a[href*="/videos/"], a[href*="/watch/"]')
                new_on_page = 0

                for video_elem in video_elements:
                    href = video_elem.get_attribute("href")
                    if not href: continue

                    full_url = "https://www.facebook.com" + href if href.startswith("/") else href
                    norm_url = _normalize_url(full_url)

                    if norm_url not in seen_urls:
                        seen_urls.add(norm_url)

                        try:
                            # Tìm phần tử cha (article) để lấy engagement
                            engagement_text = ""
                            try:
                                parent_article = video_elem.evaluate_handle("el => el.closest('div[role=\"article\"]')")
                                if parent_article:
                                    engagement_text = page.evaluate("el => el.innerText", parent_article)
                            except:
                                try:
                                    container = video_elem.evaluate_handle("el => el.closest('div')")
                                    if container:
                                        engagement_text = page.evaluate("el => el.innerText", container)
                                except:
                                    pass

                            likes = 0
                            comments = 0
                            if engagement_text:
                                like_match = re.search(r'(\d+(?:[,\d]*[KkMm]?)?)\s*(?:\n|Thích|Like)', engagement_text)
                                if like_match:
                                    like_str = like_match.group(1).strip()
                                    if like_str and any(c.isdigit() for c in like_str):
                                        likes = parse_count(like_str)
                                comment_match = re.search(r'(\d+(?:[,\d]*[KkMm]?)?)\s*bình luận', engagement_text, re.I)
                                if comment_match:
                                    comment_str = comment_match.group(1).strip()
                                    if comment_str and any(c.isdigit() for c in comment_str):
                                        comments = parse_count(comment_str)

                            score = (likes * 5) + (comments * 10)
                            card_cap = extract_caption_from_card_text(engagement_text) if engagement_text else ""
                            days_ago = parse_days_ago_from_text(engagement_text) if engagement_text else 999
                            video_entries.append({
                                "url": full_url,
                                "caption": card_cap,
                                "norm": norm_url,
                                "score": score,
                                "days_ago": days_ago,
                                "engagement_info": f"👍 {likes} | 💬 {comments}"
                            })
                            new_on_page += 1
                        except Exception as e:
                            video_entries.append({
                                "url": full_url,
                                "caption": "",
                                "norm": norm_url,
                                "score": 0,
                                "days_ago": 999,
                                "engagement_info": "👍 0 | 💬 0"
                            })
                            new_on_page += 1

                # Lần sau: dừng sớm nếu không còn video mới (đã quét hết video mới)
                if not is_first_run and new_on_page == 0 and scroll_attempts >= 3:
                    print("✓ Đã quét hết video mới. Dừng lại.")
                    break

                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(3)
                new_height = page.evaluate("document.body.scrollHeight")
                if new_height == last_height: break
                last_height = new_height
                scroll_attempts += 1
                if scroll_attempts % 5 == 0:
                    print(f"  ... Tìm thấy {len(video_entries)} video với dữ liệu tương tác...")

            # Lưu cookies để dùng cho tải video
            cookies = browser.cookies()
            with open(cookies_file, "w", encoding="utf-8") as f:
                f.write("# Netscape HTTP Cookie File\n")
                for c in cookies:
                    domain = ("." + c["domain"]) if not c["domain"].startswith(".") else c["domain"]
                    f.write(f"{domain}\tTRUE\t{c['path']}\t{'TRUE' if c['secure'] else 'FALSE'}\t{int(c['expires']) if c['expires'] != -1 else 0}\t{c['name']}\t{c['value']}\n")

            print("  ℹ️ Giữ cửa sổ browser mở để duy trì session...")

            # Lọc theo số ngày (chế độ days_all / days_top_n)
            if scan_mode in ("days_all", "days_top_n") and scan_days > 0:
                before_days = len(video_entries)
                video_entries = [v for v in video_entries if v.get("days_ago", 999) <= scan_days]
                print(f"  📅 Lọc theo {scan_days} ngày gần nhất: {len(video_entries)}/{before_days} video.")

            # Lọc video chưa tải (theo history)
            to_download = [v for v in video_entries if v["norm"] not in history]
            # Tùy chọn: quét trùng lặp với folder trước khi tải (so sánh video_id với file .mp4 có sẵn)
            if check_duplicate_before_download and to_download:
                before = len(to_download)
                to_download = [v for v in to_download if not check_video_exists_by_id(extract_video_id(v["url"]), out_dir)]
                skipped = before - len(to_download)
                if skipped > 0:
                    print(f"  🔍 Quét trùng lặp: bỏ qua {skipped} video đã có file tương ứng trong folder.")
            if not to_download:
                print("✅ Không có video mới nào.")
                if not continuous_mode:
                    try:
                        browser.close()
                        playwright_instance.stop()
                    except Exception:
                        pass
                    break  # Thoát loop nếu không phải continuous
                # Continuous mode: tiếp tục chờ và chạy lại
                interval_seconds = int(check_interval_hours * 3600)
                print(f"⏳ Chờ {check_interval_hours} giờ ({interval_seconds // 60} phút) trước lần kiểm tra tiếp theo...")
                print(f"   (Nhấn Ctrl+C để dừng)")
                try:
                    time.sleep(interval_seconds)
                except KeyboardInterrupt:
                    print("\n\n⚠️ Đã dừng bởi người dùng (Ctrl+C)")
                    break
                continue  # Quay lại đầu loop

            # Chọn danh sách tải: theo chế độ quét
            if scan_mode == "days_all":
                print(f"🚀 Chế độ 'Quét số ngày, tải tất cả': {len(to_download)} video trong {scan_days} ngày gần nhất.")
            elif scan_mode == "days_top_n":
                n_val = max(1, int(top_n))
                to_download.sort(key=lambda x: x.get("score", 0), reverse=True)
                to_download = to_download[:n_val]
                print(f"🚀 Chế độ 'Quét số ngày, top video': Đã chọn {len(to_download)} video tương tác cao nhất (top {n_val}).")
            elif is_first_run:
                try:
                    n_top = int(top_n_first_run)
                except (TypeError, ValueError):
                    n_top = 50
                if n_top <= 0:
                    n_top = 50
                print(f"📊 Lần đầu chạy: Đang sắp xếp {len(to_download)} video theo tương tác cao nhất...")
                to_download.sort(key=lambda x: x.get("score", 0), reverse=True)
                to_download = to_download[:n_top]
                print(f"🚀 Đã chọn ra {len(to_download)} video 'khủng' nhất để tải (top {n_top}).")
            else:
                print(f"🚀 Tìm thấy {len(to_download)} video mới. Tiến hành tải TẤT CẢ (không giới hạn).")

            # Sử dụng lại browser đã mở từ phần quét
            if not page or page.is_closed():
                page = browser.new_page()
            
            # TIẾN HÀNH TẢI VÀ LẤY CAPTION
            success_count = 0
            failed_count = 0

            for i, item in enumerate(to_download, 1):
                print(f"\n[{i}/{len(to_download)}] Xử lý ({item['engagement_info']}): {item['url']}")
                try:
                    metadata = None
                    # 0. Ưu tiên caption đã lấy từ thẻ Reels (feed) khi quét
                    feed_cap = (item.get("caption") or "").strip()
                    if feed_cap and not is_generic_title(feed_cap):
                        metadata = parse_caption_to_metadata(feed_cap)
                        print(f"  📝 Caption từ feed Reels: {metadata['title'][:50]}...")
                    # 1. Thử yt-dlp nếu chưa có
                    if not metadata:
                        meta_yt = get_metadata_ytdlp(item["url"], cookies_file)
                        use_yt = False
                        if meta_yt and (meta_yt.get("title") or meta_yt.get("description")):
                            raw_title = replace_cua_hoi(meta_yt.get("title") or "").strip()
                            desc = replace_cua_hoi(meta_yt.get("description") or "").strip()
                            if is_generic_title(raw_title):
                                raw_title = ""
                            title = ""
                            if raw_title and not is_generic_title(raw_title):
                                title = raw_title[:100] + ("..." if len(raw_title) > 100 else "")
                            elif desc:
                                title = first_non_generic_line(desc, 80)
                            if title and title != "Video Facebook":
                                use_yt = True
                            if use_yt:
                                if not desc:
                                    desc = title
                                metadata = {
                                    "title": title,
                                    "caption": desc,
                                    "hashtags": extract_hashtags(meta_yt.get("description") or ""),
                                }
                                print(f"  📝 Metadata từ yt-dlp: {metadata['title'][:50]}...")
                    # 2. Fallback: mở tab video
                    if not metadata:
                        print("  📝 Lấy nội dung từ trang video (Playwright)...")
                        caption = extract_caption_from_video_page(page, item["url"])
                        metadata = parse_caption_to_metadata(caption)

                    # 3. Tải video (dùng title cho tên file)
                    print("  ⬇️ Đang tải video...")
                    path_base = download_video({"url": item["url"], "title": metadata["title"]}, out_dir, cookies_file)

                    if path_base:
                        json_path = path_base + ".json"
                        with open(json_path, "w", encoding="utf-8") as f:
                            json.dump(metadata, f, ensure_ascii=False, indent=2)
                        txt_path = path_base + ".txt"
                        with open(txt_path, "w", encoding="utf-8") as f:
                            f.write(metadata["title"])
                        history.add(item["norm"])
                        save_history(out_dir, history)
                        success_count += 1
                        print(f"  ✅ Đã tải và lưu: {os.path.basename(path_base)}")
                        print(f"     📝 Title: {metadata['title'][:50]}...")
                        if metadata.get("hashtags"):
                            print(f"     🏷️ Hashtags: {', '.join(metadata['hashtags'][:5])}")
                    else:
                        failed_count += 1
                        print("  ❌ Không tải được – bỏ qua, tiếp tục video tiếp theo.")
                except Exception as e:
                    failed_count += 1
                    print(f"  ❌ Lỗi: {str(e)[:100]}")

                time.sleep(1)

            print(f"\n📊 Tổng kết: {success_count} video thành công, {failed_count} video thất bại")
            
            # Nếu không phải continuous mode, đóng browser và thoát
            if not continuous_mode:
                print("\n  ℹ️ Browser vẫn đang mở để duy trì session. Bạn có thể đóng thủ công khi không cần nữa.")
                print("  💡 Browser sẽ tự đóng khi bạn nhấn Enter để thoát script.")
                input("\nNhấn Enter để đóng browser và thoát...")
                try:
                    browser.close()
                    playwright_instance.stop()
                except:
                    pass
                break
            else:
                # Continuous mode: đợi rồi chạy lại
                interval_seconds = int(check_interval_hours * 3600)
                print(f"\n⏳ Chờ {check_interval_hours} giờ ({interval_seconds // 60} phút) trước lần kiểm tra tiếp theo...")
                print(f"   (Nhấn Ctrl+C để dừng)")
                try:
                    time.sleep(interval_seconds)
                except KeyboardInterrupt:
                    print("\n\n⚠️ Đã dừng bởi người dùng (Ctrl+C)")
                    break
                    
    except KeyboardInterrupt:
        print("\n\n⚠️ Đã dừng bởi người dùng (Ctrl+C)")
    except Exception as e:
        print(f"\n❌ Lỗi: {e}")
    finally:
        if browser:
            try:
                browser.close()
            except:
                pass
        if playwright_instance:
            try:
                playwright_instance.stop()
            except:
                pass
        if continuous_mode:
            print("\n✅ Đã dừng chế độ 24/7.")

def main():
    parser = argparse.ArgumentParser(
        description="Tải video Facebook Reels hoặc Upload video lên Facebook. Dùng --upload để upload video.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ sử dụng:
  # Download video từ Reels:
  python facebook_video_downloader.py --url "https://facebook.com/user/reels/" --out-dir "D:\\videos"
  
  # Upload video lên Facebook:
  python facebook_video_downloader.py --upload --upload-file "video.mp4"
  python facebook_video_downloader.py --upload --upload-dir "D:\\videos" --fanpage-url "https://facebook.com/yourpage"
  
  # Hoặc dùng upload.py (đơn giản hơn):
  python upload.py
  python upload.py --file "video.mp4" --page "https://facebook.com/yourpage"
        """
    )
    parser.add_argument("--url", action="append", dest="urls", help="URL Facebook Reels (lặp --url để thêm nhiều FB)")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="Thư mục lưu video")
    parser.add_argument(
        "--continuous", 
        action="store_true", 
        help="Chạy 24/7, chỉ lấy video mới (2 ngày gần nhất). Nhấn Ctrl+C để dừng."
    )
    parser.add_argument(
        "--check-interval", 
        type=float, 
        default=2.0,
        help="Khoảng thời gian (giờ) giữa các lần quét khi dùng --continuous. Mặc định: 2.0"
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=50,
        help="Số video top tương tác (lần chạy đầu hoặc chế độ 'Quét số ngày + top video'). Mặc định: 50.",
    )
    parser.add_argument(
        "--scan-mode",
        type=str,
        choices=["first", "daily", "days_all", "days_top_n"],
        default="first",
        help="Chế độ quét: first=lần đầu top N/lần sau tất cả; daily=24/7; days_all=quét X ngày tải tất cả; days_top_n=quét X ngày tải top N.",
    )
    parser.add_argument(
        "--scan-days",
        type=int,
        default=0,
        help="Số ngày quét (dùng với --scan-mode days_all hoặc days_top_n). 0 = không lọc theo ngày.",
    )
    parser.add_argument(
        "--check-duplicate-before-download",
        action="store_true",
        help="Quét trùng lặp trước khi tải: so sánh URL với file trong folder (video_id), bỏ qua video đã có file tương ứng."
    )
    parser.add_argument(
        "--upload",
        action="store_true",
        help="Upload video lên Facebook. Dùng với --upload-dir hoặc --upload-file"
    )
    parser.add_argument(
        "--upload-dir",
        type=str,
        help="Thư mục chứa video cần upload (upload tất cả video trong thư mục)"
    )
    parser.add_argument(
        "--upload-file",
        type=str,
        help="Đường dẫn đến file video cần upload (upload 1 video)"
    )
    parser.add_argument(
        "--fanpage-url",
        type=str,
        help="URL hoặc ID fanpage để đăng video lên. Có thể nhập: URL đầy đủ, URL ngắn, username, hoặc Page ID. Ví dụ: --fanpage-url 'https://facebook.com/yourpage' hoặc --fanpage-url 'yourpage' hoặc --fanpage-url '123456789'. Nếu không chỉ định, tool sẽ hiển thị menu để chọn"
    )
    args = parser.parse_args()
    
    # Chế độ upload
    if args.upload:
        if not args.upload_dir and not args.upload_file:
            print("❌ Cần chỉ định --upload-dir hoặc --upload-file khi dùng --upload")
            return
        
        # Khởi tạo browser
        user_data_dir = os.path.join(args.out_dir, "browser_data")
        ensure_dir(user_data_dir)
        
        playwright_instance = None
        browser = None
        page = None
        
        try:
            playwright_instance = sync_playwright().start()
            browser = playwright_instance.chromium.launch_persistent_context(
                user_data_dir=user_data_dir, headless=False,
                args=["--disable-notifications", "--mute-audio"]
            )
            page = browser.pages[0] if browser.pages else browser.new_page()
            
            # Điều hướng đến Facebook và kiểm tra đăng nhập
            page.goto("https://www.facebook.com", wait_until="domcontentloaded", timeout=60000)
            time.sleep(2)
            
            if not check_logged_in(page):
                print("🔑 VUI LÒNG ĐĂNG NHẬP FACEBOOK...")
                print("  💡 Bạn có 3 phút để đăng nhập.")
                hide_browser_window_after_delay(page, delay_seconds=180)
                while not check_logged_in(page):
                    if page.is_closed():
                        return
                    time.sleep(2)
                print("✅ Đăng nhập thành công!")
            
            # Xác định fanpage URL
            fanpage_url = args.fanpage_url
            
            # Nếu không có --fanpage-url, hiển thị menu chọn
            if not fanpage_url:
                # Kiểm tra config mặc định
                config = load_config()
                default_fanpage = config.get("default_fanpage_url")
                
                if default_fanpage:
                    print(f"\n💾 Tìm thấy fanpage mặc định: {default_fanpage}")
                    use_default = input("👉 Dùng fanpage mặc định? (Y/n, hoặc Enter để chọn khác): ").strip().lower()
                    
                    if use_default in ['y', 'yes', '']:
                        fanpage_url = default_fanpage
                        print(f"✅ Sử dụng fanpage mặc định: {default_fanpage}")
                    else:
                        # Hiển thị menu chọn
                        fanpage_url = select_fanpage_interactive(page)
                else:
                    # Hiển thị menu chọn
                    fanpage_url = select_fanpage_interactive(page)
            else:
                # Có --fanpage-url từ command line - chuẩn hóa URL
                fanpage_url = normalize_fanpage_url(fanpage_url)
                print(f"📄 Sử dụng fanpage từ command line: {fanpage_url}")
                # Lưu vào config để dùng lần sau
                config = load_config()
                config["default_fanpage_url"] = fanpage_url
                save_config(config)
            
            # Upload video
            if args.upload_file:
                # Upload 1 file
                if not os.path.exists(args.upload_file):
                    print(f"❌ File không tồn tại: {args.upload_file}")
                    return
                caption = read_txt_content(args.upload_file)
                upload_video_to_facebook(args.upload_file, page, caption, fanpage_url)
            elif args.upload_dir:
                # Upload tất cả video trong thư mục
                upload_videos_from_directory(args.upload_dir, page, fanpage_url)
            
            print("\n✅ HOÀN TẤT UPLOAD!")
            input("\nNhấn Enter để đóng browser...")
            
        except KeyboardInterrupt:
            print("\n\n⚠️ Đã dừng bởi người dùng (Ctrl+C)")
        except Exception as e:
            print(f"\n❌ Lỗi: {e}")
            import traceback
            traceback.print_exc()
        finally:
            if browser:
                try:
                    browser.close()
                except:
                    pass
            if playwright_instance:
                try:
                    playwright_instance.stop()
                except:
                    pass
    else:
        # Chế độ download (mặc định)
        urls = args.urls if args.urls else [DEFAULT_FB_URL]
        if args.continuous and len(urls) > 1:
            print("⚠ Chế độ 24/7 chỉ dùng 1 URL đầu. Các URL khác bỏ qua.")
            urls = urls[:1]
        print("="*60)
        print("📥 CHẾ ĐỘ TẢI VIDEO TỪ FACEBOOK REELS")
        print("="*60)
        print(f"URL(s): {len(urls)}")
        for i, u in enumerate(urls, 1):
            print(f"  {i}. {u}")
        print(f"Thư mục lưu: {args.out_dir}")
        if args.continuous:
            print(f"Chế độ 24/7: Kiểm tra mỗi {args.check_interval} giờ")
        print("="*60)
        print()

        try:
            for i, fb_url in enumerate(urls, 1):
                if len(urls) > 1:
                    print(f"\n📌 [{i}/{len(urls)}] Đang quét: {fb_url}")
                extract_from_reels(
                    fb_url,
                    args.out_dir,
                    continuous_mode=args.continuous,
                    check_interval_hours=args.check_interval,
                    check_duplicate_before_download=args.check_duplicate_before_download,
                    top_n_first_run=args.top_n,
                    scan_mode=args.scan_mode,
                    scan_days=args.scan_days,
                    top_n=args.top_n,
                )
                if args.continuous:
                    break
            if not args.continuous:
                print("\n🎉 HOÀN TẤT!")
        except KeyboardInterrupt:
            print("\n\n⚠️ Đã dừng bởi người dùng (Ctrl+C)")
        except Exception as e:
            print(f"\n❌ Lỗi khi tải video: {e}")
            import traceback
            traceback.print_exc()
            input("\nNhấn Enter để thoát...")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ Đã dừng bởi người dùng (Ctrl+C)")
    except SystemExit:
        # Đã có sys.exit() trong code, không cần xử lý
        pass
    except Exception as e:
        print("\n" + "="*60)
        print("❌ LỖI KHÔNG MONG ĐỢI")
        print("="*60)
        print(f"Lỗi: {e}")
        print("\nChi tiết lỗi:")
        import traceback
        traceback.print_exc()
        print("="*60)
    finally:
        # Luôn giữ cửa sổ mở để xem lỗi
        try:
            input("\nNhấn Enter để thoát...")
        except:
            pass
