"""YouTube Studio(한국어 화면) 조작. 시니어생활팁에서 실제로 검증된 tools/browser_bg/yt_upload_shorts_senior.py 의 함수를
채널 설정(ch)을 받도록만 바꾼 것이다. 동작 순서·대기 시간·검사는 원본 그대로다.
원본이 바뀌어 화면이 달라지면 이 파일과 원본을 함께 고친다.
"""
import datetime as dt
import os
import re
import subprocess
import tempfile

class Limit(Exception):
    pass

def center(pg, loc, dx=None):
    loc.scroll_into_view_if_needed(); pg.wait_for_timeout(900)
    b = loc.bounding_box()
    pg.mouse.click(b['x'] + (dx if dx is not None else b['width'] / 2), b['y'] + b['height'] / 2)

def goto(pg, url, wait=8000):
    pg.goto(url, wait_until='domcontentloaded'); pg.wait_for_timeout(wait)

def ensure_channel(pg, ch):
    CH_ID, CH_NAME = ch["id"], ch["name"]
    goto(pg, 'https://studio.youtube.com', 7000)
    if CH_ID not in pg.url:
        pg.locator('button#account-button, #avatar-btn, ytcp-header #account-button').first.click(); pg.wait_for_timeout(2500)
        pg.get_by_text(re.compile(r'^(Switch account|계정 전환)$')).first.click(); pg.wait_for_timeout(2500)
        pg.get_by_text(CH_NAME, exact=True).first.click(); pg.wait_for_timeout(9000)
    assert CH_ID in pg.url, f'채널 전환 실패: {pg.url}'

def list_videos(pg, ch):
    CH_ID = ch["id"]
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
        total = re.search(r'([\d,]+)개 중', foot()) or re.search(r'of ([\d,]+)', foot())
        assert total and len(out) - seen == int(total[1].replace(',', '')), f'목록 누락: {len(out) - seen} / {foot()}'
    assert out, '영상 목록을 읽지 못했습니다'
    return out

def busy_dates(videos, since):
    """since 이후에 공개·예약된 영상이 있는 날짜."""
    busy = {}
    for v in videos:
        m = re.match(r'(\d{4})\. (\d{1,2})\. (\d{1,2})\.', v['date'])
        if not re.search(r'예약|공개|Scheduled|Public|Unlisted', v['vis']) or v['vis'] in ('비공개', 'Private'):
            continue
        if m:
            d = dt.date(*map(int, m.groups())).isoformat()
        else:  # 영어 화면: 'Dec 21, 2026'
            try:
                d = dt.datetime.strptime(v['date'], '%b %d, %Y').date().isoformat()
            except ValueError:
                raise SystemExit(f'날짜를 읽지 못해 중단: {v}')
        if d >= since:
            busy.setdefault(d, []).append(v['id'])
    return busy

def upload_one(ctx, ch, m, res, save):
    PLAYLIST = ch["playlist"]
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1400, 'height': 1100})
    try:
        ensure_channel(pg, ch)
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
        shown = D.locator('ytcp-video-metadata-playlists .dropdown-trigger-text').first.inner_text().strip()
        assert shown == PLAYLIST, f'재생목록 선택 실패(표시: {shown!r})'  # 선택 창의 목록 이름이 아니라 선택된 값 표시줄을 본다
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
        notice = pg.locator('tp-yt-paper-dialog').filter(has_text=re.compile(r'(아직 동영상 검사 중|still checking|checks are still)', re.I))
        for _ in range(15):
            pg.wait_for_timeout(2000)
            btn = notice.last.get_by_role('button', name=re.compile(r'^(확인|OK|Close)$')) if notice.count() else None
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
                lines = [x.strip() for x in body.splitlines()]
                if not any(x in body for x in ('초안 수정', 'Edit draft')) and ('예약됨' in lines or 'Scheduled' in lines):
                    break
                chk.wait_for_timeout(27000)
            else:
                raise AssertionError('예약 상태가 아님(초안으로 남았을 수 있음)')
        finally:
            chk.close()
        res['done'] = True
    finally:
        pg.close()
    # 영상은 이미 예약됐다. 아래 후처리는 실패해도 영상 상태를 '실패'로 바꾸지 않고 결과만 남긴다.
    post_errors = res.setdefault('post_errors', [])
    steps = [('재생목록', lambda: ensure_playlist(ctx, ch, res['video_id']))]
    if ch.get('finish_related_latest_long'):
        steps.append(('관련 동영상', lambda: res.__setitem__('related', set_related_latest_long(ctx, res['video_id'], ch.get('latest_long_id')))))
    if ch.get('finish_subtitles_done'):
        steps.append(('자막', lambda: res.__setitem__('subtitles', publish_subtitles(ctx, res['video_id']))))
    for name, fn in steps:
        try:
            fn()
        except Exception as e:
            post_errors.append(f'{name}: {str(e)[:120]}')


def playlist_shown(pg):
    t = pg.locator('ytcp-video-metadata-playlists .dropdown-trigger-text')
    return t.first.inner_text().strip() if t.count() else ''


def ensure_playlist(ctx, ch, vid):
    """상세 화면을 새로 불러 재생목록이 실제로 들어갔는지 확인하고, 비어 있으면 지정해 저장한 뒤 다시 확인한다."""
    PLAYLIST = ch['playlist']
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1500, 'height': 1200})
    try:
        for attempt in range(2):
            goto(pg, f'https://studio.youtube.com/video/{vid}/edit', 15000)
            if playlist_shown(pg) == PLAYLIST:
                return
            if attempt == 1:
                break
            el = pg.locator('ytcp-video-metadata-playlists').first
            center(pg, el); pg.wait_for_timeout(2000)
            PD = pg.locator('ytcp-playlist-dialog')
            row = PD.locator('li, label').filter(has_text=PLAYLIST).first
            box = row.locator('ytcp-checkbox-lit, tp-yt-paper-checkbox, [role=checkbox]').first
            if box.get_attribute('aria-checked') != 'true':
                center(pg, box, 12); pg.wait_for_timeout(800)
            center(pg, PD.locator('ytcp-button').filter(has_text=re.compile(r'^(Done|완료)$')).first); pg.wait_for_timeout(1500)
            sv = pg.get_by_role('button', name=re.compile(r'^(Save|저장)$')).first
            assert sv.is_enabled(), '재생목록을 골랐지만 저장 버튼이 켜지지 않음'
            sv.click(); pg.wait_for_timeout(8000)
        raise AssertionError(f'재생목록 지정 실패(표시: {playlist_shown(pg)!r})')
    finally:
        pg.close()

def _open_detail(ctx, vid, wait=15000):
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1500, 'height': 1200})
    goto(pg, f'https://studio.youtube.com/video/{vid}/edit', wait)
    return pg


RELATED_LABEL = re.compile(r'^(Related video|관련 동영상)$')


def related_shown(pg):
    """상세 화면 오른쪽 '관련 동영상' 칸에 표시된 영상 제목(없으면 '')."""
    return pg.evaluate("""()=>{const l=[...document.querySelectorAll('ytcp-video-metadata-editor-sidepanel *')]
      .find(e=>e.children.length==0 && /^(Related video|관련 동영상)$/.test((e.innerText||'').trim()));
      if(!l) return '';
      let n=l; for(let i=0;i<6 && n;i++){ n=n.parentElement; const t=(n&&n.innerText||'').split('\\n').map(x=>x.trim()).filter(Boolean);
        if(t.length>=2) return t.filter(x=>!/^(Related video|관련 동영상)$/.test(x))[0]||''; }
      return ''}""")


def video_title(ctx, vid):
    pg = _open_detail(ctx, vid)
    try:
        return pg.locator('#title-textarea #textbox').first.inner_text().strip()
    finally:
        pg.close()


def set_related_latest_long(ctx, vid, long_id=None):
    """관련 동영상을 가장 최근 발행된 롱폼으로 지정하고 저장한 뒤 새로 불러 확인한다. 제목을 돌려준다.
    long_id 가 있으면 그 영상(제목)을 선택 창에서 검색해 고른다. 없으면 창의 맨 앞 카드를 쓴다(숏폼이 더 최신이면 틀리므로 long_id 를 주는 것이 맞다)."""
    want = video_title(ctx, long_id) if long_id else None
    pg = _open_detail(ctx, vid)
    try:
        lab = pg.locator('ytcp-video-metadata-editor-sidepanel').get_by_text(RELATED_LABEL).first
        center(pg, lab); pg.wait_for_timeout(3500)
        cards = pg.locator('ytcp-video-pick-dialog ytcp-entity-card')
        cards.first.wait_for(timeout=20000)
        if want:
            box = pg.locator('ytcp-video-pick-dialog input').first
            box.click(); box.fill(want[:40]); pg.keyboard.press('Enter'); pg.wait_for_timeout(4000)
            cards = pg.locator('ytcp-video-pick-dialog ytcp-entity-card')
            hit = None
            for i in range(cards.count()):
                lab = cards.nth(i).get_attribute('aria-label') or ''
                if lab.startswith(want):
                    hit = cards.nth(i); break
            assert hit is not None, f'선택 창에서 최신 롱폼을 찾지 못함: {want!r}'
            title = want
            if not re.search(r'(Not selected|선택되지 않음)$', hit.get_attribute('aria-label')):
                pass  # 이미 선택됨
            else:
                hit.click(); pg.wait_for_timeout(2500)
        else:
            title = cards.first.get_attribute('aria-label').rsplit(', ', 1)[0]
            if cards.first.get_attribute('aria-label').endswith('Not selected') or '선택' in cards.first.get_attribute('aria-label'):
                cards.first.click(); pg.wait_for_timeout(2500)
        # 창이 아직 열려 있으면 확인 버튼(Save/저장/Done/완료)을 누른다
        dlg = pg.locator('ytcp-video-pick-dialog')
        if dlg.count() and dlg.first.is_visible():
            b = dlg.first.get_by_role('button', name=re.compile(r'^(Save|저장|Done|완료|Select|선택)$'))
            if b.count():
                b.last.click(); pg.wait_for_timeout(2500)
        sv = pg.get_by_role('button', name=re.compile(r'^(Save|저장)$')).first
        if sv.is_enabled():
            sv.click(); pg.wait_for_timeout(8000)
    finally:
        pg.close()
    chk = _open_detail(ctx, vid)
    try:
        shown = related_shown(chk)
    finally:
        chk.close()
    assert shown and (title.startswith(shown.rstrip('…. ')) or shown.startswith(title[:20])), f'관련 동영상 지정 실패(표시: {shown!r}, 기대: {title!r})'
    return title


def publish_subtitles(ctx, vid):
    """자막(자동 생성 한국어) 편집 창을 열어 '완료/Done'을 누른다. 창이 닫히고 저장 오류가 없어야 성공."""
    pg = _open_detail(ctx, vid)
    try:
        trg = pg.locator('ytcp-text-dropdown-trigger.classic-studio-editors-links').filter(has_text=re.compile(r'(Subtitles|자막)')).first
        center(pg, trg); pg.wait_for_timeout(9000)
        done = pg.get_by_role('button', name=re.compile(r'^(Done|완료)$'))
        assert done.count(), '자막 편집 창이 열리지 않음'
        for _ in range(6):  # 갓 올린 영상은 자동 자막이 아직 없어 완료 버튼이 꺼져 있다
            if done.last.is_enabled():
                break
            pg.wait_for_timeout(5000)
        else:
            return 'pending'  # 자동 자막 생성 대기: 나중에 '자막 완료' 작업으로 다시 한다
        done.last.click(); pg.wait_for_timeout(6000)
        for _ in range(10):  # 확인 창이 뜨면 게시/확인을 누른다
            c = pg.locator('tp-yt-paper-dialog:visible, ytcp-dialog:visible').get_by_role('button', name=re.compile(r'^(Publish|게시|Confirm|확인|OK)$'))
            if c.count():
                c.last.click(); pg.wait_for_timeout(4000)
            else:
                break
        assert not pg.get_by_role('button', name=re.compile(r'^(Done|완료)$')).count() or not pg.locator('ytcp-caption-editor, ytcp-sub-editor').count(), '자막 편집 창이 닫히지 않음'
        return 'done'
    finally:
        pg.close()


def _norm(t):
    return re.sub(r'\s+', ' ', t or '').strip()


def set_description(ctx, vid, text):
    """올라간 영상의 설명을 text 로 바꾸고 저장한 뒤, 새로 불러 같은지 확인한다."""
    pg = _open_detail(ctx, vid)
    try:
        box = pg.locator('#description-textarea #textbox').first
        center(pg, box); pg.wait_for_timeout(800)
        pg.keyboard.press('Control+a'); pg.keyboard.press('Delete')
        pg.keyboard.insert_text(text); pg.wait_for_timeout(1500)
        sv = pg.get_by_role('button', name=re.compile(r'^(Save|저장)$')).first
        assert sv.is_enabled(), '설명을 바꿨지만 저장 버튼이 켜지지 않음'
        sv.click(); pg.wait_for_timeout(8000)
    finally:
        pg.close()
    chk = _open_detail(ctx, vid)
    try:
        got = chk.locator('#description-textarea #textbox').first.inner_text()
    finally:
        chk.close()
    assert _norm(got) == _norm(text), '설명 저장 확인 실패(다시 불러온 내용이 다름)'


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
