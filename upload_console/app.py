"""로컬 업로드 콘솔 서버. 내 PC(127.0.0.1)에서만 접속된다.

실행(저장소 루트): python -m uvicorn upload_console.app:app --host 127.0.0.1 --port 18780   (또는 run.bat)
"""
import datetime as dt
import os
import re
import socket
import subprocess
import sys
import tempfile
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, history, rules, scan, worker

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = db.ROOT
CFG = worker.CFG
LOGS = os.path.join(db.DATA, 'logs')
CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
PORT = int(os.environ.get("CONSOLE_PORT", "18780"))  # 8765(제작 프로그램)·8753~8852(윈도우 예약 구간)는 피한다

app = FastAPI(title='숏츠 업로드 콘솔')
app.mount('/static', StaticFiles(directory=os.path.join(HERE, 'static')), name='static')


@app.middleware('http')
async def local_only(request: Request, call_next):
    """다른 웹페이지가 이 서버로 몰래 요청을 보내지 못하게 막는다(변경 요청은 이 화면에서 온 것만)."""
    host = request.headers.get('host', '').lower()
    if host not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}'):  # DNS 리바인딩으로 읽어 가는 것도 막는다
        return JSONResponse({'detail': '허용되지 않은 주소'}, status_code=403)
    if request.method not in ('GET', 'HEAD'):
        origin = request.headers.get('origin', '')
        if origin not in (f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}') or request.headers.get('x-console') != '1':
            return JSONResponse({'detail': '허용되지 않은 요청'}, status_code=403)
    return await call_next(request)


def chrome_up():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(('127.0.0.1', 9333)) == 0


def pid_alive(pid):
    """프로세스가 살아 있는지. 윈도우에서 os.kill(pid, 0)은 확인이 아니라 종료를 시도하므로 쓰지 않는다."""
    if not pid:
        return False
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def running_job(c):
    r = c.execute("SELECT * FROM jobs WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    j = dict(r)
    if pid_alive(j['pid']):
        return j
    else:
        c.execute("UPDATE jobs SET status='ended', ended=? WHERE id=?", (time.time(), j['id'])); c.commit()
        return None


def ch_or_404(channel):
    if channel not in CFG:
        raise HTTPException(404, '모르는 채널')
    return CFG[channel]


@app.get('/')
def index():
    return FileResponse(os.path.join(HERE, 'static', 'index.html'), headers={'Cache-Control': 'no-store'})


@app.get('/api/state')
def state():
    c = db.connect()
    out = {'chrome': chrome_up(), 'job': running_job(c), 'channels': {}}
    for k, v in CFG.items():
        snap = worker.read_snapshot(k)
        try:
            busy = sorted(worker.busy_from(snap['videos'])) if snap else []
        except SystemExit:  # 날짜를 읽지 못한 영상이 있음: 화면은 열고, 업로드 점검에서 막는다
            busy = []
        out['channels'][k] = {
            'name': v['name'], 'folder': v['folder'], 'supported': v['supported'],
            'unsupported_reason': v.get('unsupported_reason'), 'time_text': v['time_text'], 'default_time': v.get('default_time', '18:00'),
            'folder_exists': os.path.isdir(v['folder']),
            'snapshot_age_min': round((time.time() - snap['taken']) / 60) if snap else None,
            'busy_count': len(busy), 'busy_last': busy[-1] if busy else None,
            'items': db.items(c, k), 'known_count': len(db.known_for(c, k)),
        }
    return out


@app.get('/api/{channel}/history')
def api_history(channel: str):
    ch = ch_or_404(channel)
    return {'rows': history.build(db.connect(), channel, ch, ROOT)}


@app.post('/api/{channel}/scan')
def api_scan(channel: str):
    ch = ch_or_404(channel)
    c = db.connect()
    imported = scan.import_old_logs(c, channel, ch, ROOT)
    res = scan.scan_channel(c, channel, ch)
    res['known_imported'] = imported
    return res


MAX_FILE = 2 * 1024 ** 3


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', os.path.basename((name or '').replace('\\', '/'))).strip(' .')
    if not name.lower().endswith('.mp4') or len(name) <= 4:
        raise HTTPException(422, 'mp4 파일만 넣을 수 있습니다')
    return name if len(name) <= 150 else name[:146] + '.mp4'


def take_dropped(c, channel, ch, part, name):
    """끌어다 놓아 받은 임시 파일(part)을 목록에 넣는다. 이미 아는 영상이면 받은 복사본을 지우고 이유를 돌려준다."""
    digest = scan.md5_file(part)
    for r in c.execute('SELECT * FROM items WHERE md5=? ORDER BY (channel=?) DESC', (digest, channel)).fetchall():
        if r['channel'] != channel:
            if r['status'] in ('excluded', 'duplicate'):
                continue
            os.remove(part)
            return {'result': 'other_channel', 'message': f"{CFG[r['channel']]['name']} 채널에 있는 영상이라 넣지 않았습니다"}
        if r['status'] == 'duplicate':
            continue
        os.remove(part)
        if r['status'] == 'excluded':
            db.update(c, r['id'], status='ready' if r['title'] else 'new', note='')
            return {'result': 'restored', 'message': '뺐던 영상을 다시 넣었습니다'}
        if r['status'] == 'scheduled':
            return {'result': 'uploaded', 'message': '이미 올린 영상입니다'}
        return {'result': 'exists', 'message': '이미 목록에 있습니다'}
    for k in c.execute('SELECT * FROM known WHERE md5=? OR name=?', (digest, name)).fetchall():
        if k['channel'] == channel:
            os.remove(part)
            return {'result': 'uploaded', 'message': f"이미 올린 영상입니다 ({k['video_id']})"}
    folder = os.path.dirname(part)
    stem, path, n = name[:-4], os.path.join(folder, name), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f'{stem} ({n}).mp4'), n + 1
    os.replace(part, path)
    c.execute('DELETE FROM items WHERE path=?', (path,))  # 파일이 사라진 옛 항목이 같은 경로를 잡고 있는 경우
    reason = scan.add_file(c, channel, ch, path)
    return {'result': 'duplicate', 'message': reason} if reason else {'result': 'added', 'message': '넣었습니다'}


@app.post('/api/{channel}/file')
async def api_file(channel: str, name: str, request: Request):
    """화면에 끌어다 놓은 mp4 를 data/inbox/<채널>/ 에 저장하고 목록에 넣는다(본문 = 파일 내용)."""
    ch = ch_or_404(channel)
    name = safe_name(name)
    folder = os.path.join(db.DATA, 'inbox', channel)
    os.makedirs(folder, exist_ok=True)
    fd, part = tempfile.mkstemp(suffix='.part', dir=folder)
    try:
        size = 0
        with os.fdopen(fd, 'wb') as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_FILE:
                    raise HTTPException(413, '파일이 너무 큽니다(2GB 초과)')
                f.write(chunk)
        if not size:
            raise HTTPException(422, '빈 파일입니다')
        os.utime(part, (time.time() - 3600,) * 2)  # 방금 받았다고 '렌더링 중' 표시가 뜨지 않게
        c = db.connect()
        scan.import_old_logs(c, channel, ch, ROOT)
        return await run_in_threadpool(lambda: take_dropped(db.connect(), channel, ch, part, name))
    finally:
        if os.path.exists(part):
            os.remove(part)


@app.post('/api/item/{item_id}')
async def api_item(item_id: int, request: Request):
    """제목·설명·태그·예약일·썸네일 시각 수정, 또는 action: approve / unapprove / exclude / restore / reset_failed"""
    body = await request.json()
    c = db.connect()
    r = c.execute('SELECT * FROM items WHERE id=?', (item_id,)).fetchone()
    if not r:
        raise HTTPException(404)
    it = db.row_to_dict(r)
    stuck = it['status'] == 'uploading' and body.get('action') == 'reset_failed' and not running_job(c)
    if it['status'] in ('uploading', 'scheduled') and not stuck:
        raise HTTPException(409, '업로드 중이거나 이미 예약된 항목은 바꿀 수 없음')
    f = {k: body[k] for k in ('title', 'description', 'tags', 'schedule_date', 'schedule_time', 'thumb_at') if k in body}
    if 'schedule_time' in f and f['schedule_time'] in ('', None):
        f['schedule_time'] = None
    elif 'schedule_time' in f and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', str(f['schedule_time'])):
        raise HTTPException(422, '시각은 HH:MM 형식(예: 10:45)')
    if 'schedule_date' in f and f['schedule_date'] in ('', None):
        f['schedule_date'] = None
    merged = {**it, **f}
    act = body.get('action')
    if act == 'approve':
        probs = rules.validate_meta(merged['title'], merged['description'], merged['tags'])
        if not merged['schedule_date']:
            probs.append('예약일이 없음 (먼저 일정 만들기)')
        if not os.path.exists(it['path']):
            probs.append('파일이 없음')
        else:  # 스캔 때의 표시는 낡았을 수 있으니 승인할 때 파일을 다시 검사한다
            st = os.stat(it['path'])
            flags = rules.media_flags(scan.probe(it['path']), time.time() - st.st_mtime)
            f['flags'] = flags
            if st.st_size != it['size']:
                probs.append('스캔 뒤에 파일 크기가 바뀜 (제외 후 다시 스캔하세요)')
            probs += flags
        if probs:
            db.update(c, item_id, flags=f.get('flags', it['flags']))
            raise HTTPException(422, '승인할 수 없음: ' + '; '.join(probs))
        f['status'] = 'approved'
    elif act == 'unapprove' and it['status'] == 'approved':
        f['status'] = 'ready'
    elif act == 'exclude':
        f['status'] = 'excluded'
    elif act == 'restore' and it['status'] in ('excluded', 'duplicate'):
        f['status'] = 'ready' if it['title'] else 'new'
        f['note'] = ''
    elif act == 'reset_failed' and it['status'] in ('failed', 'uploading'):
        f['status'] = 'ready'  # 스튜디오 초안을 확인한 뒤 사용자가 누르는 단추
        f['error'] = None
    elif it['status'] in ('new', 'ready') and any(k in f for k in ('title', 'description')):
        f['status'] = 'ready' if merged['title'].strip() and merged['description'].strip() else 'new'
    try:
        db.update(c, item_id, **f)
    except Exception as e:
        raise HTTPException(409, f'저장 실패(같은 날 2개 불가 등): {e}')
    return {'ok': True}


@app.post('/api/{channel}/plan')
async def api_plan(channel: str, request: Request):
    """예약일이 없는 항목(제외·중복 제외)에 시작일부터 하루 1개씩, 채널에 이미 영상이 있는 날은 건너뛰어 날짜를 붙인다."""
    ch_or_404(channel)
    body = await request.json()
    try:
        start = dt.date.fromisoformat(body['start'])
    except Exception:
        raise HTTPException(422, '시작일 형식은 YYYY-MM-DD')
    snap = worker.read_snapshot(channel)
    if not snap:
        raise HTTPException(409, '먼저 "채널 일정 읽기"를 실행하세요 (이미 영상이 있는 날을 알아야 합니다)')
    c = db.connect()
    everything = bool(body.get('all'))  # 전체 적용: 대기 중인 영상의 날짜·시각을 파일 이름 순서로 다시 붙인다
    items = [i for i in db.items(c, channel) if i['status'] in ('new', 'ready', 'approved') and (everything or not i['schedule_date'])]
    items.sort(key=lambda i: [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)', i['name'])])
    mine = {i['schedule_date'] for i in db.items(c, channel) if i['schedule_date'] and i['status'] not in ('excluded', 'duplicate')}
    if everything:
        redo = {i['id'] for i in items}
        mine = {i['schedule_date'] for i in db.items(c, channel)
                if i['schedule_date'] and i['id'] not in redo and i['status'] not in ('excluded', 'duplicate')}
    busy = set(worker.busy_from(snap['videos'])) | mine
    try:
        step = int(body.get('interval') or 1)
        assert 1 <= step <= 30
    except Exception:
        raise HTTPException(422, '간격은 1~30일')
    tm = body.get('time') or None
    if tm and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', tm):
        raise HTTPException(422, '시각은 HH:MM 형식')
    dates = rules.next_free_dates(start, busy, len(items), step)
    for it in items:  # 먼저 비워야 같은 날짜 금지 제약에 걸리지 않는다
        db.update(c, it['id'], schedule_date=None)
    for it, d in zip(items, dates):
        db.update(c, it['id'], schedule_date=d, schedule_time=tm)
    return {'planned': len(items), 'first': dates[0] if dates else None, 'last': dates[-1] if dates else None}


@app.post('/api/{channel}/job')
async def api_job(channel: str, request: Request):
    ch_or_404(channel)
    body = await request.json()
    kind, real = body['kind'], bool(body.get('real'))
    if kind not in ('snapshot', 'upload', 'thumb', 'subs', 'draft'):
        raise HTTPException(422, '모르는 작업')
    c = db.connect()
    if running_job(c):
        raise HTTPException(409, '다른 작업이 실행 중')
    if kind != 'draft' and not chrome_up():
        raise HTTPException(409, '전용 Chrome(포트 9333)이 꺼져 있음. "전용 Chrome 열기"를 누르고 채널에 로그인하세요')
    os.makedirs(LOGS, exist_ok=True)
    cur = c.execute('INSERT INTO jobs(kind,channel,dry_run,status,started) VALUES (?,?,?,?,?)',
                    (kind, channel, int(not real), 'running', time.time()))
    jid = cur.lastrowid
    log = os.path.join(LOGS, f'job_{jid}.log')
    cmd = [sys.executable, '-X', 'utf8', '-m', 'upload_console.worker', kind, channel] + (['--real'] if real else [])
    with open(log, 'wb') as lf:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=lf, stderr=subprocess.STDOUT)
    c.execute('UPDATE jobs SET log_path=?, pid=? WHERE id=?', (log, proc.pid, jid)); c.commit()
    return {'job': jid}


@app.get('/api/job/{jid}/log')
def job_log(jid: int):
    c = db.connect()
    r = c.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
    if not r:
        raise HTTPException(404)
    j = dict(r)
    running_job(c)
    j = dict(c.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone())
    text = open(j['log_path'], encoding='utf-8', errors='replace').read() if j['log_path'] and os.path.exists(j['log_path']) else ''
    return {'status': j['status'], 'text': text[-8000:]}


@app.post('/api/chrome/open')
def chrome_open():
    """전용 Chrome 창을 띄운다. 로그인은 사용자가 이 창에서 직접 한다."""
    if chrome_up():
        return {'ok': True, 'already': True}
    prof = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'claude_bg_chrome')
    subprocess.Popen([CHROME, '--remote-debugging-port=9333', f'--user-data-dir={prof}', '--new-window', 'https://studio.youtube.com'])
    return {'ok': True}
