"""AI바이브생활팁 숏츠 예약 업로드 (하루 1개 검사 포함). 규칙: .claude/skills/shorts-upload-ai/SKILL.md
사용: python tools/browser_bg/yt_upload_shorts_ai.py list              # 채널 현황(읽기만)
      python tools/browser_bg/yt_upload_shorts_ai.py upload 5편_06 ...  # 메타(shorts_meta_ai.json)대로 예약
      python tools/browser_bg/yt_upload_shorts_ai.py thumb 5편_06 ...   # 영상 0.2초 장면(자막 나오기 전)을 썸네일로
전용 크롬(포트 9333, AI바이브생활팁 로그인, 스튜디오 영어 화면)이 떠 있어야 한다.
기록: shorts_upload_log_ai.json
"""
import sys, os, re, json, subprocess, tempfile, datetime as dt
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
CH_ID, CH_NAME, PLAYLIST = 'UC-FuPdYYzwCYj2a7uwoTjsw', 'AI바이브생활팁', 'AI바이브생활팁'
LOG = os.path.join(HERE, 'shorts_upload_log_ai.json')

def load_log():
    return json.load(open(LOG, encoding='utf-8')) if os.path.exists(LOG) else {}

def save_log(log):
    json.dump(log, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def center(pg, loc, dx=None):
    loc.scroll_into_view_if_needed(); pg.wait_for_timeout(1000)
    b = loc.bounding_box()
    pg.mouse.click(b['x'] + (dx if dx is not None else b['width'] / 2), b['y'] + b['height'] / 2)

def goto(pg, url, wait=8000):
    pg.goto(url, wait_until='domcontentloaded'); pg.wait_for_timeout(wait)
    s = pg.get_by_text('SKIP TO YOUTUBE STUDIO')
    if s.count():
        s.first.click(); pg.wait_for_timeout(8000)

def list_videos(pg):
    out = []
    for kind, tab in (('short', 'short'), ('long', 'upload')):
        goto(pg, f'https://studio.youtube.com/channel/{CH_ID}/videos/{tab}', 9000)
        assert CH_ID in pg.url, f'채널이 다릅니다: {pg.url}'
        pg.locator('ytcp-table-footer ytcp-select, ytcp-table-footer #page-size').first.click(); pg.wait_for_timeout(800)
        pg.get_by_text('50', exact=True).last.click(); pg.wait_for_timeout(5000)
        for _ in range(20):
            rows = pg.evaluate(r"""()=>[...document.querySelectorAll('ytcp-video-row')].map(r=>({
                href:(r.querySelector('a[href*="/video/"]')||{}).href,
                vis:((r.querySelector('.tablecell-visibility')||{}).innerText||'').trim(),
                date:((r.querySelector('.tablecell-date')||{}).innerText||'').split('\n')[0].trim()}))""")
            for r in rows:
                if r['href']:
                    out.append(dict(kind=kind, id=r['href'].split('/video/')[1].split('/')[0], vis=r['vis'], date=r['date']))
            nx = pg.locator('#navigate-after')
            if nx.count() and nx.first.get_attribute('aria-disabled') != 'true' and nx.first.is_enabled():
                nx.first.click(); pg.wait_for_timeout(5000)
            else:
                break
    assert out, '영상 목록을 읽지 못했습니다'
    return out

def busy_dates(videos):
    """공개됐거나 예약된 영상(롱폼 포함)이 있는 날짜."""
    busy = {}
    for v in videos:
        if not re.search(r'Scheduled|Public|Unlisted', v['vis']):
            continue
        try:
            d = dt.datetime.strptime(v['date'], '%b %d, %Y').date().isoformat()
        except ValueError:
            raise SystemExit(f"날짜를 읽지 못해 중단: {v}")
        busy.setdefault(d, []).append(v['id'])
    return busy

def upload_one(ctx, m, res):
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1400, 'height': 1100})
    goto(pg, f'https://studio.youtube.com/channel/{CH_ID}', 6000)
    assert CH_ID in pg.url and CH_NAME in pg.inner_text('body'), '채널 확인 실패'
    pg.get_by_role('button', name=re.compile(r'^Create$')).first.click(); pg.wait_for_timeout(1200)
    pg.get_by_text(re.compile(r'Upload videos?')).first.click(); pg.wait_for_timeout(3000)
    cdp = ctx.new_cdp_session(pg); cdp.send('DOM.enable')
    root = cdp.send('DOM.getDocument', {'depth': -1, 'pierce': True})['root']['nodeId']
    nid = cdp.send('DOM.querySelector', {'nodeId': root, 'selector': 'ytcp-uploads-dialog input[type="file"]'})['nodeId']
    cdp.send('DOM.setFileInputFiles', {'files': [m['file']], 'nodeId': nid}); pg.wait_for_timeout(12000)
    D = pg.locator('ytcp-uploads-dialog')

    def put(sel, text):
        D.locator(sel).first.click(); pg.keyboard.press('Control+a'); pg.keyboard.press('Delete')
        pg.keyboard.insert_text(text); pg.wait_for_timeout(600)

    put('#title-textarea #textbox', m['title']); put('#description-textarea #textbox', m['description'])
    link = D.locator('a[href*="youtu.be"], a[href*="/shorts/"]').first.get_attribute('href')
    res['video_id'] = re.split(r'[/=]', link.split('?')[0])[-1]; res['link'] = link
    kids = D.locator('[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').first
    center(pg, kids, 12); pg.wait_for_timeout(500)
    assert kids.get_attribute('aria-checked') == 'true', '아동용 아님 선택 실패'
    center(pg, D.locator('ytcp-video-metadata-playlists').first); pg.wait_for_timeout(2000)
    PD = pg.locator('ytcp-playlist-dialog')
    row = PD.locator('li, label').filter(has_text=PLAYLIST).first
    center(pg, row.locator('ytcp-checkbox-lit, tp-yt-paper-checkbox, [role=checkbox]').first, 12); pg.wait_for_timeout(800)
    center(pg, PD.locator('ytcp-button').filter(has_text=re.compile(r'^Done$')).first); pg.wait_for_timeout(1500)
    assert PLAYLIST in D.locator('ytcp-video-metadata-playlists').first.inner_text(), '재생목록 선택 실패'
    tg = D.locator('#toggle-button').first
    for _ in range(4):
        if tg.inner_text().strip() == 'Show less':
            break
        center(pg, tg); pg.wait_for_timeout(2500)
    for n in ('VIDEO_PAID_PRODUCT_PLACEMENT_NO', 'VIDEO_HAS_ALTERED_CONTENT_NO'):
        e = D.locator(f'[name={n}]').first; center(pg, e, 12); pg.wait_for_timeout(700)
        assert e.get_attribute('aria-checked') == 'true', f'{n} 선택 실패'
    ti = D.locator('#tags-container #text-input').first
    ti.scroll_into_view_if_needed(); pg.wait_for_timeout(1000); ti.click()
    clr = D.locator('#tags-container #clear-button')
    if clr.count() and clr.first.is_visible():
        clr.first.click(); pg.wait_for_timeout(700); ti.click()
    for t in m['tags']:
        pg.keyboard.type(t, delay=40); pg.keyboard.type(',', delay=40); pg.wait_for_timeout(450)
    chips = [c.strip() for c in pg.evaluate("()=>[...document.querySelectorAll('ytcp-uploads-dialog #tags-container ytcp-chip')].map(e=>e.innerText)")]
    assert chips == m['tags'], f'태그 불일치 {chips}'
    D.locator('#next-button').click(); pg.wait_for_timeout(3000)
    na = D.locator('ytcp-checkbox-lit').filter(has_text=re.compile(r'None of the above'))
    if na.count():  # 광고 적합성 설문이 나오는 경우
        center(pg, na.first, 12); pg.wait_for_timeout(1200)
        center(pg, D.get_by_text(re.compile(r'^Submit rating$')).first); pg.wait_for_timeout(3000)
        D.locator('#next-button').click(); pg.wait_for_timeout(3000)
    for _ in range(3):  # 공개 상태 화면까지
        if D.locator('#second-container-expand-button').is_visible():
            break
        D.locator('#next-button').click(); pg.wait_for_timeout(3000)
    center(pg, D.locator('#second-container-expand-button')); pg.wait_for_timeout(2000)
    D.locator('#datepicker-trigger').first.click(); pg.wait_for_timeout(1200)
    di = pg.locator('ytcp-date-picker input').first
    di.click(); pg.keyboard.press('Control+a'); pg.keyboard.type(m['schedule_date_text']); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    tm = D.locator('#time-of-day-container input').first
    tm.click(); pg.keyboard.press('Control+a'); pg.keyboard.type(m['schedule_time_text']); pg.keyboard.press('Enter'); pg.wait_for_timeout(1500)
    shown_date = D.locator('#datepicker-trigger').first.inner_text().strip()
    shown_time = tm.input_value().replace(' ', ' ').strip()
    res['schedule'] = f'{shown_date} {shown_time}'
    assert shown_date == m['schedule_date_text'] and shown_time == m['schedule_time_text'], f'예약 값 불일치: {res["schedule"]}'
    D.locator('#done-button').click(); pg.wait_for_timeout(10000)
    pg.close()

def set_thumb(ctx, m, vid):
    jpg = os.path.join(tempfile.gettempdir(), f'thumb_{vid}.jpg')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(m.get('thumb_at', 0.2)), '-i', m['file'], '-frames:v', '1', '-q:v', '2', jpg], check=True)
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1500, 'height': 1100})
    goto(pg, f'https://studio.youtube.com/video/{vid}/edit', 9000)
    pg.locator('input#file-loader').first.set_input_files(jpg); pg.wait_for_timeout(7000)
    sv = pg.get_by_role('button', name=re.compile(r'^Save$')).first
    assert sv.is_enabled(), '썸네일을 넣었지만 저장 버튼이 켜지지 않음'
    sv.click(); pg.wait_for_timeout(8000); pg.close(); os.remove(jpg)

def main():
    mode, keys = sys.argv[1], sys.argv[2:]
    with sync_playwright() as p:
        ctx = p.chromium.connect_over_cdp('http://127.0.0.1:9333').contexts[0]
        pg = ctx.new_page(); pg.set_viewport_size({'width': 1400, 'height': 1100})
        if mode == 'list':
            for v in list_videos(pg):
                print(v['kind'], v['id'], v['vis'], v['date'])
            pg.close(); return
        meta = {m['key']: m for m in json.load(open(os.path.join(HERE, 'shorts_meta_ai.json'), encoding='utf-8'))}
        log = load_log()
        if mode == 'thumb':
            pg.close()
            for k in keys:
                set_thumb(ctx, meta[k], log[k]['video_id']); log[k]['thumbnail'] = f"frame_{meta[k].get('thumb_at', 0.2)}s"; save_log(log); print(k, '썸네일 저장')
            return
        assert mode == 'upload'
        dates = [meta[k]['schedule_date'] for k in keys]
        if len(set(dates)) != len(dates):
            raise SystemExit('중단: 같은 날짜에 2개 이상 지정됨 (하루 1개 규칙)')
        busy = busy_dates(list_videos(pg)); pg.close()
        for k in keys:
            m = meta[k]
            if k in log:
                print(k, '기록이 이미 있어 건너뜀(실패 기록이면 스튜디오에서 초안을 확인한 뒤 기록을 지울 것):', log[k].get('video_id'), log[k].get('error', ''))
                continue
            if m['schedule_date'] in busy:
                raise SystemExit(f"중단: {m['schedule_date']} 에 이미 영상이 있음 {busy[m['schedule_date']]} (하루 1개 규칙)")
            res = log[k] = {'key': k, 'file': os.path.basename(m['file'])}
            try:
                upload_one(ctx, m, res)
            except Exception as e:
                res['error'] = str(e)[:300]; save_log(log)
                raise SystemExit(f'중단: {k} 실패 — {res["error"]}')
            busy[m['schedule_date']] = [res['video_id']]
            save_log(log); print(json.dumps(res, ensure_ascii=False), flush=True)

main()
