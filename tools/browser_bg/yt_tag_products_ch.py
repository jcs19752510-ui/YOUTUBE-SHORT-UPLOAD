"""영상에 제품(YouTube 쇼핑 제휴)을 태그한다.
사용: python tools/browser_bg/yt_tag_products_ch.py <채널키> <key> [<key> ...]
- shorts_upload_log_<채널키>.json 의 video_id 로 편집 페이지를 열고 '제품 태그하기'에서 '최근 태그된 제품' 5개를 추가 -> 완료 -> 저장.
- 결과: shorts_product_log_<채널키>.json
"""
import sys, os, re, json
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__))
key_ch = sys.argv[1]
UP = json.load(open(os.path.join(HERE, f'shorts_upload_log_{key_ch}.json'), encoding='utf-8'))
LOG = os.path.join(HERE, f'shorts_product_log_{key_ch}.json')
log = json.load(open(LOG, encoding='utf-8')) if os.path.exists(LOG) else {}
PRODUCTS = ["누아트 미러 그립 스마트톡 스마일 핑크샌드 3개", "Samsung Galaxy 12gb", "Samsung Galaxy S25 Ultra 12gb 6.9",
            "Samsung Galaxy S24 Ultra 12gb 6.8", "Samsung Galaxy S23 Fe 8gb/256gb 6.4"]
SKIPS = ("SKIP TO YOUTUBE STUDIO", "YOUTUBE 스튜디오로 건너뛰기")

def tag_one(ctx, key, vid):
    res = {'key': key, 'video_id': vid}
    pg = ctx.new_page(); pg.set_viewport_size({"width": 1400, "height": 1100})
    try:
        pg.goto(f"https://studio.youtube.com/video/{vid}/edit", wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
        for t in SKIPS:
            s = pg.get_by_text(t)
            if s.count(): s.first.click(); pg.wait_for_timeout(9000); break
        pg.wait_for_timeout(3000)
        pb = pg.locator("#products-description-button")
        if "접기" not in (pb.get_attribute("aria-label") or pb.inner_text() or ""): pb.click(); pg.wait_for_timeout(2500)
        pg.locator("#product_tagging").scroll_into_view_if_needed(); pg.wait_for_timeout(800)
        before = pg.locator("#product_tagging").inner_text().replace("\n", " ")
        res['before'] = before[:80]
        if "태그된 제품 5개" in before.replace("  ", " ") and "없음" not in before:
            res['status'] = 'already_tagged'; return res
        pg.locator("#shopping-toolbar-edit").click(); pg.wait_for_timeout(4000)
        DLG = pg.locator("ytcp-dialog").filter(has_text="제품 태그하기").first
        ITEM = "ytshopping-product-picker-search-result"
        added = []
        for name in PRODUCTS:
            item = pg.locator(ITEM).filter(has_text=name)
            for _ in range(6):
                if item.count(): break
                pg.mouse.move(400, 600); pg.mouse.wheel(0, 500); pg.wait_for_timeout(600)
                item = pg.locator(ITEM).filter(has_text=name)
            if not item.count(): res.setdefault('missing', []).append(name); continue
            it = item.first; it.scroll_into_view_if_needed(); pg.wait_for_timeout(500)
            it.locator("ytcp-icon-button, button").last.click(); pg.wait_for_timeout(1000); added.append(name)
        res['added'] = len(added)
        right = DLG.inner_text().replace("\n", " ")
        res['dialog_text_has_5'] = bool(re.search(r"태그된 제품 5개", right))
        DLG.get_by_role("button", name=re.compile(r"^(완료|Done)$")).first.click(); pg.wait_for_timeout(2500)
        pg.get_by_role("button", name=re.compile(r"^(저장|Save)$")).first.click(); pg.wait_for_timeout(6000)
        pg.goto(f"https://studio.youtube.com/video/{vid}/edit", wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
        for t in SKIPS:
            s2 = pg.get_by_text(t)
            if s2.count(): s2.first.click(); pg.wait_for_timeout(9000); break
        pg.wait_for_selector("#products-description-button", timeout=40000); pg.wait_for_timeout(2000)
        pb = pg.locator("#products-description-button")
        res['after'] = (pb.get_attribute("aria-label") or pb.inner_text() or "").strip()[:40]
        res['status'] = 'done' if ("5개" in res['after']) else 'check'
    except Exception as e:
        res['status'] = 'error'; res['error'] = str(e)[:300]
    finally:
        try: pg.close()
        except Exception: pass
    return res

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333"); ctx = b.contexts[0]
    for key in sys.argv[2:]:
        if key in log and log[key].get('status') in ('done', 'already_tagged'): print(key, '이미 완료'); continue
        log[key] = tag_one(ctx, key, UP[key]['video_id']); print(json.dumps(log[key], ensure_ascii=False), flush=True)
        json.dump(log, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    b.close()
