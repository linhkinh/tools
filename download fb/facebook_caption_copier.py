"""
Script để cập nhật caption cho các video đã tải.
Quét lại Reels feed để lấy caption mới và cập nhật file .json và .txt.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

# Import các hàm từ facebook_video_downloader
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from facebook_video_downloader import (
    DEFAULT_FB_URL,
    DEFAULT_OUT_DIR,
    check_logged_in,
    extract_caption_from_card_text,
    extract_video_id,
    parse_caption_to_metadata,
    _normalize_url,
)

def find_video_bases(video_dir: str) -> dict:
    """
    Tìm tất cả file .mp4 trong video_dir và trích xuất video_id từ tên file.
    Trả về { video_id: path_base } (path_base không có extension).
    """
    video_bases = {}
    if not os.path.exists(video_dir):
        print(f"❌ Thư mục không tồn tại: {video_dir}")
        return video_bases
    
    for file in os.listdir(video_dir):
        if not file.endswith(".mp4"):
            continue
        path_base = os.path.join(video_dir, os.path.splitext(file)[0])
        # Tên file có dạng: YYYYMMDD_title_videoID.mp4
        # Tìm video_id (dãy số >= 10 chữ số) ở cuối tên file
        match = re.search(r'(\d{10,})(?:\.mp4)?$', file)
        if match:
            video_id = match.group(1)
            video_bases[video_id] = path_base
    
    return video_bases

def main():
    parser = argparse.ArgumentParser(description="Cập nhật caption cho video đã tải từ Reels.")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="Thư mục chứa video đã tải")
    parser.add_argument("--url", default=DEFAULT_FB_URL, help="URL Facebook Reels")
    args = parser.parse_args()
    fb_url = args.url
    video_dir = args.out_dir

    print("=" * 60)
    print("  CẬP NHẬT CAPTION CHO VIDEO ĐÃ TẢI")
    print("=" * 60)
    print()
    print(f"📂 Thư mục video: {video_dir}")
    print(f"🌐 URL Reels: {fb_url}")
    print()
    
    # Tìm tất cả video đã tải
    video_bases = find_video_bases(video_dir)
    if not video_bases:
        print("❌ Không tìm thấy video nào trong thư mục!")
        return
    
    print(f"📹 Tìm thấy {len(video_bases)} video đã tải.")
    print()
    
    wanted_ids = set(video_bases.keys())
    print(f"🔍 Đang quét Reels feed để lấy caption cho {len(wanted_ids)} video...")
    print()
    
    user_data_dir = os.path.join(video_dir, "browser_data")
    
    playwright_instance = None
    browser = None
    page = None
    
    try:
        playwright_instance = sync_playwright().start()
        browser = playwright_instance.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=False,
            args=["--disable-notifications", "--mute-audio"]
        )
        page = browser.pages[0] if browser.pages else browser.new_page()
        
        # Đăng nhập nếu cần
        page.goto(fb_url, wait_until="domcontentloaded", timeout=60000)
        if not check_logged_in(page):
            print("🔑 VUI LÒNG ĐĂNG NHẬP FACEBOOK...")
            while not check_logged_in(page):
                if page.is_closed():
                    return
                import time
                time.sleep(2)
            print("✅ Đăng nhập thành công!")
            print()
        
        # Quét Reels feed để lấy caption
        from facebook_video_downloader import scan_reels_feed_for_captions
        id_to_caption = scan_reels_feed_for_captions(page, fb_url, wanted_ids, max_scrolls=60)
        
        print()
        print(f"✅ Đã lấy được {len(id_to_caption)} caption từ Reels feed.")
        print()
        
        # Cập nhật metadata cho từng video
        updated_count = 0
        skipped_count = 0
        
        for video_id, path_base in video_bases.items():
            caption = id_to_caption.get(video_id, "")
            
            if not caption:
                print(f"⚠️  Không tìm thấy caption cho video {video_id}")
                skipped_count += 1
                continue
            
            # Parse caption thành metadata
            metadata = parse_caption_to_metadata(caption)
            
            # Ghi đè file .json
            json_path = path_base + ".json"
            try:
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump(metadata, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"❌ Lỗi khi ghi {json_path}: {e}")
                continue
            
            # Ghi đè file .txt (chỉ title)
            txt_path = path_base + ".txt"
            try:
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write(metadata["title"])
            except Exception as e:
                print(f"❌ Lỗi khi ghi {txt_path}: {e}")
                continue
            
            print(f"✅ Đã cập nhật: {os.path.basename(path_base)}")
            print(f"   📝 Title: {metadata['title'][:60]}...")
            if metadata.get("hashtags"):
                print(f"   🏷️  Hashtags: {', '.join(metadata['hashtags'][:5])}")
            updated_count += 1
        
        print()
        print("=" * 60)
        print(f"📊 Tổng kết:")
        print(f"   ✅ Đã cập nhật: {updated_count} video")
        print(f"   ⚠️  Bỏ qua: {skipped_count} video")
        print("=" * 60)
        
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

if __name__ == "__main__":
    main()
