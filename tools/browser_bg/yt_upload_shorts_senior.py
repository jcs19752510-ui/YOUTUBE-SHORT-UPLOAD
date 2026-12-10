"""시니어생활팁 숏츠 예약 업로드 (하루 1개 검사 포함). 규칙: .claude/skills/shorts-upload-senior/SKILL.md
사용: python tools/browser_bg/yt_upload_shorts_senior.py list
      python tools/browser_bg/yt_upload_shorts_senior.py upload s28 s29 ...   (upload all = 남은 것 전부)
      python tools/browser_bg/yt_upload_shorts_senior.py thumb s28 ...        (thumb all)
전용 크롬(포트 9333, 스튜디오 한국어 화면)이 필요하다. 메타 shorts_meta_senior.json, 기록 shorts_upload_log_senior.json
"""
import sys, os, re, json, subprocess, tempfile, datetime as dt
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
CH_ID, CH_NAME, PLAYLIST = 'UCz5MoS6OO-wPJCbNbHqYYng', '시니어생활팁', '시니어생활팁재생목록'
LOG = os.path.join(HERE, 'shorts_upload_log_senior.json')
FIRST_NEW = 28  # s28 부터가 2026-12-08 묶음

class Limit(Exception):
    pass

def load_log():
    return json.load(open(LOG, encoding='utf-8')) if os.path.exists(LOG) else {}

def save_log(log):
    tmp = LOG + '.tmp'
    json.dump(log, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, LOG)

def center(pg, loc, dx=None):
    loc.scroll_into_view_if_needed(); pg.wait_for_timeout(900)
    b = loc.bounding_box()
    pg.mouse.click(b['x'] + (dx if dx is not None else b['width'] / 2), b['y'] + b['height'] / 2)

def goto(pg, url, wait=8000):
    pg.goto(url, wait_until='domcontentloaded'); pg.wait_for_timeout(wait)

def ensure_channel(pg):
    goto(pg, 'https://studio.youtube.com', 7000)
    if CH_ID not in pg.url:
        pg.locator('button#account-button, #avatar-btn, ytcp-header #account-button').first.click(); pg.wait_for_timeout(2500)
        pg.get_by_text(re.compile(r'^(Switch account|계정 전환)$')).first.click(); pg.wait_for_timeout(2500)
        pg.get_by_text(CH_NAME, exact=True).first.click(); pg.wait_for_timeout(9000)
    assert CH_ID in pg.url, f'채널 전환 실패: {pg.url}'

def list_videos(pg):
    out = []
    for kind, tab in (('short', 'short'), ('long', 'upload')):
        goto(pg, f'https://studio.youtube.com/channel/{CH_ID}/videos/{tab}', 10000)
        assert CH_ID in pg.url, f'채널이 다릅니다: {pg.url}'
        pg.locator('ytcp-table-footer ytcp-select, ytcp-table-footer #page-size').first.click(); pg.wait_for_timeout(800)
        pg.get_by_text('50', exact=True).last.click(); pg.wait_for_timeout(8000)
        foot = lambda: pg.locator('ytcp-table-footer').first.inner_text().replace('\n', ' ')
        seen = len(out)
        for _ in range(40):
            rows = pg.evaluate(r'''()=>[...document.querySelectorAll('ytcp-video-row')].map(r=>({
                href:(r.querySelector('a[href*="/video/"]')||{}).href,
                vis:((r.querySelector('.tablecell-visibility')||{}).innerText||'').trim(),
                date:((r.querySelector('.tablecell-date')||{}).innerText||'').split('\n')[0].trim()}))''')
            for r in rows:
                if r['href']:
                    out.append(dict(kind=kind, id=r['href'].split('/video/')[1].split('/')[0], vis=r['vis'].replace('\n', ' '), date=r['date']))
            before = foot()
            nx = pg.locator('#navigate-after').first
            if nx.get_attribute('aria-disabled') == 'true' or not nx.is_enabled():
                break
            nx.click(timeout=15000)
            for _ in range(30):
                pg.wait_for_timeout(1000)
                if foot() != before:
                    break
            pg.wait_for_timeout(6000)
        # 목록을 빠짐없이 읽었는지 확인 (날짜 중복 검사에 쓰므로)
        total = re.search(r'([\d,]+)개 중', foot())
        assert total and len(out) - seen == int(total[1].replace(',', '')), f'목록 누락: {len(out) - seen} / {foot()}'
    assert out, '영상 목록을 읽지 못했습니다'
    return out

def busy_dates(videos, since):
    """since 이후에 공개·예약된 영상이 있는 날짜."""
    busy = {}
    for v in videos:
        m = re.match(r'(\d{4})\. (\d{1,2})\. (\d{1,2})\.', v['date'])
        if not re.search(r'예약|공개', v['vis']) or '비공개' == v['vis']:
            continue
        if not m:
            raise SystemExit(f'날짜를 읽지 못해 중단: {v}')
        d = dt.date(*map(int, m.groups())).isoformat()
        if d >= since:
            busy.setdefault(d, []).append(v['id'])
    return busy

def upload_one(ctx, m, res, save):
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1400, 'height': 1100})
    try:
        ensure_channel(pg)
        pg.get_by_role('button', name=re.compile(r'^(Create|만들기)$')).first.click(); pg.wait_for_timeout(1200)
        pg.get_by_text(re.compile(r'(Upload videos?|동영상 업로드)')).first.click(); pg.wait_for_timeout(3000)
        cdp = ctx.new_cdp_session(pg); cdp.send('DOM.enable')
        root = cdp.send('DOM.getDocument', {'depth': -1, 'pierce': True})['root']['nodeId']
        nid = cdp.send('DOM.querySelector', {'nodeId': root, 'selector': 'ytcp-uploads-dialog input[type="file"]'})['nodeId']
        cdp.send('DOM.setFileInputFiles', {'files': [m['file']], 'nodeId': nid}); pg.wait_for_timeout(12000)
        D = pg.locator('ytcp-uploads-dialog')
        if re.search(r'(일일 업로드 한도|Daily upload limit)', D.inner_text()):
            raise Limit('유튜브 하루 업로드 한도')

        def put(sel, text):
            D.locator(sel).first.click(); pg.keyboard.press('Control+a'); pg.keyboard.press('Delete')
            pg.keyboard.insert_text(text); pg.wait_for_timeout(600)

        put('#title-textarea #textbox', m['title']); put('#description-textarea #textbox', m['description'])
        link = D.locator('a[href*="youtu.be"], a[href*="/shorts/"]').first.get_attribute('href')
        res['video_id'] = re.split(r'[/=]', link.split('?')[0])[-1]; res['link'] = link; save()
        kids = D.locator('[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').first
        center(pg, kids, 12); pg.wait_for_timeout(500)
        assert kids.get_attribute('aria-checked') == 'true', '아동용 아님 선택 실패'
        center(pg, D.locator('ytcp-video-metadata-playlists').first); pg.wait_for_timeout(2000)
        PD = pg.locator('ytcp-playlist-dialog')
        row = PD.locator('li, label').filter(has_text=PLAYLIST).first
        center(pg, row.locator('ytcp-checkbox-lit, tp-yt-paper-checkbox, [role=checkbox]').first, 12); pg.wait_for_timeout(800)
        center(pg, PD.locator('ytcp-button').filter(has_text=re.compile(r'^(Done|완료)$')).first); pg.wait_for_timeout(1500)
        assert PLAYLIST in D.locator('ytcp-video-metadata-playlists').first.inner_text(), '재생목록 선택 실패'
        tg = D.locator('#toggle-button').first
        for _ in range(4):
            if tg.inner_text().strip() in ('Show less', '간략히 보기', '간략히'):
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
            pg.keyboard.type(t, delay=30); pg.keyboard.type(',', delay=30); pg.wait_for_timeout(350)
        chips = [c.strip() for c in pg.evaluate("()=>[...document.querySelectorAll('ytcp-uploads-dialog #tags-container ytcp-chip')].map(e=>e.innerText)")]
        assert chips == m['tags'], f'태그 불일치 {chips}'
        D.locator('#next-button').click(); pg.wait_for_timeout(3000)
        na = D.locator('ytcp-checkbox-lit').filter(has_text=re.compile(r'(None of the above|해당 사항 없음)'))
        if na.count():
            center(pg, na.first, 12); pg.wait_for_timeout(1200)
            center(pg, D.get_by_text(re.compile(r'^(Submit rating|평가 제출)$')).first); pg.wait_for_timeout(3000)
            D.locator('#next-button').click(); pg.wait_for_timeout(3000)
        for _ in range(3):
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
        # 파일 전송이 끝난 뒤에 누르고, '예약됨' 확인 창이 떠야만 성공으로 본다
        for _ in range(60):
            if not re.search(r'(업로드 중 \d|\d+% 업로드|Uploading \d)', D.inner_text()):
                break
            pg.wait_for_timeout(5000)
        pg.wait_for_timeout(3000)
        D.locator('#done-button').click()
        ok = pg.get_by_text(re.compile(r'(동영상 예약됨|Video scheduled)'))
        notice = pg.locator('tp-yt-paper-dialog').filter(has_text='아직 동영상 검사 중')
        for _ in range(15):
            pg.wait_for_timeout(2000)
            btn = notice.last.get_by_role('button', name='확인') if notice.count() else None
            if btn is not None and btn.count() and btn.first.is_visible():
                btn.first.click(); res['checking_notice'] = True  # 검사 중 안내: 게시일 전에 다시 확인
                pg.wait_for_timeout(5000); break
            if any(ok.nth(i).is_visible() for i in range(ok.count())):
                break
        # 성공 판정은 상세 화면의 실제 상태로 한다. 처리 대기 중이면 업로드 창을 둔 채 최대 약 15분 기다린다
        chk = ctx.new_page(); chk.set_viewport_size({'width': 1400, 'height': 1100})
        try:
            for _ in range(25):
                goto(chk, f"https://studio.youtube.com/video/{res['video_id']}/edit", 9000)
                body = chk.inner_text('body')
                if '초안 수정' not in body and '예약됨' in [x.strip() for x in body.splitlines()]:
                    break
                chk.wait_for_timeout(27000)
            else:
                raise AssertionError('예약 상태가 아님(초안으로 남았을 수 있음)')
        finally:
            chk.close()
        res['done'] = True
    finally:
        pg.close()

def set_thumb(ctx, m, vid):
    jpg = os.path.join(tempfile.gettempdir(), f'thumb_{vid}.jpg')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(m.get('thumb_at', 0)), '-i', m['file'], '-frames:v', '1', '-q:v', '3', jpg], check=True)
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1500, 'height': 1100})
    try:
        goto(pg, f'https://studio.youtube.com/video/{vid}/edit', 9000)
        pg.locator('input#file-loader').first.set_input_files(jpg); pg.wait_for_timeout(6000)
        sv = pg.get_by_role('button', name=re.compile(r'^(Save|저장)$')).first
        assert sv.is_enabled(), '썸네일 저장 버튼이 켜지지 않음'
        sv.click(); pg.wait_for_timeout(7000)
    finally:
        pg.close(); os.remove(jpg)

def main():
    mode, keys = sys.argv[1], sys.argv[2:]
    with sync_playwright() as p:
        ctx = p.chromium.connect_over_cdp('http://127.0.0.1:9333').contexts[0]
        meta = {m['key']: m for m in json.load(open(os.path.join(HERE, 'shorts_meta_senior.json'), encoding='utf-8'))}
        if keys == ['all']:
            keys = [k for k in meta if int(k[1:]) >= FIRST_NEW]
        log = load_log()
        pg = ctx.new_page(); pg.set_viewport_size({'width': 1400, 'height': 1100})
        ensure_channel(pg)
        if mode == 'list':
            for v in list_videos(pg):
                print(v['kind'], v['id'], v['vis'], v['date'])
            pg.close(); return
        if mode == 'thumb':
            pg.close()
            for k in keys:
                if not log.get(k, {}).get('done') or log[k].get('thumbnail'):
                    continue
                try:
                    set_thumb(ctx, meta[k], log[k]['video_id']); log[k]['thumbnail'] = 'video_frame'; save_log(log); print(k, '썸네일 저장', flush=True)
                except Exception as e:
                    print(k, '썸네일 실패', str(e)[:200], flush=True)
            return
        assert mode == 'upload'
        dates = [meta[k]['schedule_date'] for k in keys]
        if len(set(dates)) != len(dates):
            raise SystemExit('중단: 같은 날짜에 2개 이상 지정됨 (하루 1개 규칙)')
        todo = [k for k in keys if not log.get(k, {}).get('done')]
        if not todo:
            print('올릴 것이 없음'); pg.close(); return
        busy = busy_dates(list_videos(pg), min(meta[k]['schedule_date'] for k in todo)); pg.close()
        for k in todo:
            m = meta[k]
            if k in log:
                raise SystemExit(f'중단: {k} 에 실패 기록이 있음. 스튜디오의 초안({log[k].get("video_id")})을 확인한 뒤 기록을 지울 것: {log[k].get("error")}')
            if m['schedule_date'] in busy:
                raise SystemExit(f"중단: {m['schedule_date']} 에 이미 영상이 있음 {busy[m['schedule_date']]} (하루 1개 규칙)")
            res = {'key': k, 'file': os.path.basename(m['file']), 'channel': CH_NAME}
            log[k] = res
            try:
                upload_one(ctx, m, res, lambda: save_log(log))
            except Limit as e:
                del log[k]; save_log(log); raise SystemExit(f'중단: {k} — {e}')
            except Exception as e:
                res['error'] = str(e)[:300]; save_log(log)
                raise SystemExit(f'중단: {k} 실패 — {res["error"]}')
            busy[m['schedule_date']] = [res['video_id']]
            save_log(log); print(k, res['video_id'], res['schedule'], flush=True)

main()
