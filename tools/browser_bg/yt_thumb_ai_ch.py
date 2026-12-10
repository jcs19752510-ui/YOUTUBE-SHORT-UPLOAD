"""숏츠 썸네일을 YouTube Studio AI(추천받기)로 생성해 교체한다 (전용 Chrome 9333 + Playwright).
사용: python tools/browser_bg/yt_thumb_ai_ch.py <채널키> <video_id|key> [...]
- 교체 전 기존 썸네일을 thumb_backup_<채널키>/ 에 저장, 생성 이미지(컨셉1)를 thumb_new_<채널키>/ 에 저장.
- 생성 이미지를 input#file-loader 로 업로드 > 저장 > 재로드 후 썸네일 URL(v=) 변경 확인.
- 결과: thumb_ai_log_<채널키>.json
"""
import sys, os, re, json, time, base64
sys.stdout.reconfigure(encoding="utf-8")
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__))
ch = sys.argv[1]
UPF = os.path.join(HERE, f'shorts_upload_log_{ch}.json')
UP = json.load(open(UPF, encoding='utf-8')) if os.path.exists(UPF) else {}
LOG = os.path.join(HERE, f'thumb_ai_log_{ch}.json')
log = json.load(open(LOG, encoding='utf-8')) if os.path.exists(LOG) else {}
BK = os.path.join(HERE, f'thumb_backup_{ch}'); NW = os.path.join(HERE, f'thumb_new_{ch}')
os.makedirs(BK, exist_ok=True); os.makedirs(NW, exist_ok=True)
SKIPS = ("SKIP TO YOUTUBE STUDIO", "YOUTUBE 스튜디오로 건너뛰기")
JS_GEN = """() => { const out=[]; const walk=(r)=>{ r.querySelectorAll('*').forEach(e=>{ if(e.tagName==='IMG'&&e.naturalWidth>=300&&(e.className||'').toString().includes('GeneratedImage')) out.push(e.src); if(e.shadowRoot) walk(e.shadowRoot);});}; walk(document); return out; }"""
JS_CUR = """() => { const o=[...document.querySelectorAll('img')].map(e=>e.src).filter(s=>/ytimg\\.com\\/vi/.test(s)); return o; }"""
JS_FETCH = """async (u) => { const r = await fetch(u, {credentials:'include'}); const b = new Uint8Array(await r.arrayBuffer()); let s=''; for (let i=0;i<b.length;i+=8192) s+=String.fromCharCode.apply(null,b.subarray(i,i+8192)); return {ct:r.headers.get('content-type'), b64:btoa(s)}; }"""

def open_edit(pg, vid):
    for attempt in range(3):  # 로딩 지연 시 재시도
        pg.goto(f"https://studio.youtube.com/video/{vid}/edit", wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
        for t in SKIPS:
            s = pg.get_by_text(t)
            if s.count(): s.first.click(); pg.wait_for_timeout(9000); break
        try:
            pg.wait_for_selector("#toggle-button", timeout=50000); break
        except Exception:
            if attempt == 2: raise
    pg.wait_for_timeout(3000)

def thumb_ver(pg):
    cur = pg.evaluate(JS_CUR)
    return cur[0] if cur else ''

def do_one(ctx, vid):
    res = {'video_id': vid}
    pg = ctx.new_page(); pg.set_viewport_size({"width": 1500, "height": 1100})
    try:
        open_edit(pg, vid)
        res['before_url'] = thumb_ver(pg)
        if res['before_url']:
            try:
                rr = ctx.request.get(res['before_url'])
                if rr.ok: open(os.path.join(BK, f"{vid}.jpg"), 'wb').write(rr.body()); res['backup'] = True
                else: res['backup'] = f'http {rr.status}'
            except Exception as e: res['backup'] = f'fail {str(e)[:80]}'
        btn = pg.get_by_role("button", name=re.compile(r"(추천받기|Get suggestions)")).first
        btn.scroll_into_view_if_needed(); pg.wait_for_timeout(800); btn.click()
        t0 = time.time(); gen = []
        while time.time() - t0 < 900:
            pg.wait_for_timeout(10000)
            gen = pg.evaluate(JS_GEN)
            if gen: break
        res['gen_sec'] = int(time.time() - t0)
        if not gen: res['status'] = 'no_generation'; return res
        pg.wait_for_timeout(20000)  # 3컨셉 모두 나올 때까지 잠시 대기
        gen = pg.evaluate(JS_GEN); res['n_concepts'] = len(gen)
        f = pg.evaluate(JS_FETCH, gen[0]); ext = 'png' if 'png' in (f['ct'] or '') else 'jpg'
        path = os.path.join(NW, f"{vid}.{ext}"); open(path, 'wb').write(base64.b64decode(f['b64'])); res['new_file'] = path
        fl = pg.locator('input#file-loader'); res['file_loader'] = fl.count()
        fl.first.set_input_files(path); pg.wait_for_timeout(8000)
        sv = pg.get_by_role("button", name=re.compile(r"^(저장|Save)$")).first
        for _ in range(12):
            if sv.is_enabled(): break
            pg.wait_for_timeout(2000)
        try: sv.click(timeout=8000)
        except Exception: sv.evaluate("e => e.click()"); res['save_js_click'] = True  # 가로채기/안정성 문제 대비
        pg.wait_for_timeout(8000)
        open_edit(pg, vid); res['after_url'] = thumb_ver(pg)
        res['status'] = 'done' if res['after_url'] and res['after_url'] != res['before_url'] else 'check'
    except Exception as e:
        res['status'] = 'error'; res['error'] = str(e)[:300]
    finally:
        try: pg.close()
        except Exception: pass
    return res

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333"); ctx = b.contexts[0]
    for a in sys.argv[2:]:
        vid = UP[a]['video_id'] if a in UP else a
        if vid in log and log[vid].get('status') == 'done': print(vid, '이미 완료'); continue
        log[vid] = do_one(ctx, vid); print(json.dumps(log[vid], ensure_ascii=False), flush=True)
        cur = json.load(open(LOG, encoding='utf-8')) if os.path.exists(LOG) else {}  # 병렬 워커 병합 저장
        cur[vid] = log[vid]
        json.dump(cur, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    b.close()
