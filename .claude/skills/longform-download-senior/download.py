"""usage: python download.py <videoId> [<videoId> ...]
전용 Chrome(포트 9333)에서 시니어생활팁 롱폼을 스튜디오의 '오프라인 저장' 링크로 받는다.
"""
import sys, os, time
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8')
CH = 'UCz5MoS6OO-wPJCbNbHqYYng'
OUT = r'D:\big21\vibe-coding\YOUTUBE-SHORT-UPLOAD\01.시니어생활팁\2.롱폼-업로드-유튜브다운로드'

ids = sys.argv[1:]
if not ids:
    sys.exit(__doc__)
os.makedirs(OUT, exist_ok=True)

with sync_playwright() as p:
    ctx = p.chromium.connect_over_cdp('http://127.0.0.1:9333').contexts[0]
    pg = ctx.new_page()
    pg.set_viewport_size({'width': 1400, 'height': 1000})
    for vid in ids:
        pg.goto(f'https://studio.youtube.com/channel/{CH}/videos/upload', wait_until='domcontentloaded')
        pg.wait_for_timeout(8000)
        assert CH in pg.url, f'채널이 다릅니다: {pg.url}'
        row = pg.locator('ytcp-video-row').filter(has=pg.locator(f'a[href*="/video/{vid}/"]')).first
        row.scroll_into_view_if_needed()
        pg.mouse.move(0, 0)
        pg.wait_for_timeout(500)
        row.locator(f'a[href*="/video/{vid}/"]').first.hover()
        pg.wait_for_timeout(2500)
        opt = row.locator('[aria-label="옵션"], [aria-label="Options"]').first
        if opt.is_visible():
            opt.click()
        else:
            opt.dispatch_event('click')
        pg.wait_for_timeout(2000)
        href = pg.locator(f'a[href*="download_my_video?v={vid}"]').first.get_attribute('href')
        pg.keyboard.press('Escape')
        dp = ctx.new_page()
        try:
            with dp.expect_download(timeout=120000) as info:
                try:
                    dp.goto(href)
                except Exception:
                    pass  # 다운로드로 바뀌면 goto 가 오류를 낸다
            d = info.value
            name = os.path.basename(d.suggested_filename)
            dest = os.path.join(OUT, name)
            if os.path.exists(dest):
                dest = os.path.join(OUT, f'{vid}_{name}')  # 기존 파일은 덮어쓰지 않는다
            d.save_as(dest)
            assert not d.failure(), d.failure()
        finally:
            dp.close()
        print(vid, os.path.basename(dest), f'{os.path.getsize(dest) / 1e6:.0f}MB', time.strftime('%H:%M:%S'), flush=True)
    pg.close()
