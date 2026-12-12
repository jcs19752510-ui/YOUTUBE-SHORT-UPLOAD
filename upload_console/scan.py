"""폴더의 mp4를 찾아 해시·길이·화면비를 읽고 DB에 넣는다. 영상을 바꾸거나 옮기지 않는다(읽기 전용)."""
import hashlib
import json
import os
import subprocess
import time

from . import db, rules


def _json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def md5_file(path, chunk=4 * 1024 * 1024):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def probe(path):
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height',
                            '-show_entries', 'format=duration', '-of', 'json', path],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return {'error': (r.stderr or 'ffprobe 실패').strip()[:200]}
        j = json.loads(r.stdout)
        v = next((s for s in j.get('streams', []) if s.get('codec_type') == 'video'), None)
        if not v:
            return {'error': '영상 트랙 없음'}
        return {'width': v.get('width', 0), 'height': v.get('height', 0),
                'duration': float(j['format']['duration']),
                'has_audio': any(s.get('codec_type') == 'audio' for s in j.get('streams', []))}
    except Exception as e:  # ffprobe 없음, 시간 초과 등
        return {'error': str(e)[:200]}


def load_sidecar(path):
    """영상과 같은 이름의 .meta.json(title, description, tags, thumb_at)이 있으면 읽는다. 제작 세션이 만들어 둘 수 있다."""
    side = os.path.splitext(path)[0] + '.meta.json'
    if not os.path.exists(side):
        return {}
    try:
        return _json(side)
    except Exception:
        return {}


def add_file(c, channel, ch_cfg, path):
    """영상 하나를 items 에 넣는다. 중복이면 그 이유를 돌려준다(넣을 때 상태는 duplicate)."""
    fn = os.path.basename(path)
    st = os.stat(path)
    info = probe(path)
    flags = rules.media_flags(info, time.time() - st.st_mtime)
    digest = None if info.get('error') else md5_file(path)
    others = [dict(r) for r in c.execute(
        "SELECT name, md5 FROM items WHERE channel=? AND status NOT IN ('excluded','duplicate')", (channel,))]
    reason = rules.find_duplicate(digest, fn, db.known_for(c, channel), others)
    side = load_sidecar(path)
    title = side.get('title') or ''
    if title and ch_cfg.get('title_prefix') and not title.startswith(ch_cfg['title_prefix']):
        title = ch_cfg['title_prefix'] + title
    status = 'duplicate' if reason else ('ready' if title and side.get('description') else 'new')
    c.execute(
        'INSERT INTO items(channel,path,name,md5,size,duration,width,height,has_audio,flags,title,description,tags,'
        'thumb_at,status,note,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (channel, path, fn, digest, st.st_size, info.get('duration'), info.get('width'), info.get('height'),
         int(bool(info.get('has_audio'))), json.dumps(flags, ensure_ascii=False), title,
         side.get('description', ''), json.dumps(side.get('tags') or ch_cfg.get('tags', []), ensure_ascii=False),
         float(side.get('thumb_at', ch_cfg.get('thumb_default', 0))), status, reason or '', time.time(), time.time()))
    c.commit()
    return reason


def scan_channel(c, channel, ch_cfg):
    """채널 폴더를 훑어 새 파일을 items에 넣고, 요약(dict)을 돌려준다. 이미 있는 항목의 메타는 건드리지 않는다."""
    folder = ch_cfg['folder']
    if not os.path.isdir(folder):
        return {'error': f'폴더가 없음: {folder}', 'added': 0}
    have = {r['path'] for r in c.execute('SELECT path FROM items WHERE channel=?', (channel,))}
    added, dup = 0, 0
    for root, _, files in os.walk(folder):
        for fn in sorted(files):
            path = os.path.join(root, fn)
            if not fn.lower().endswith('.mp4') or path in have:
                continue
            dup += bool(add_file(c, channel, ch_cfg, path))
            added += 1
    return {'added': added, 'duplicates': dup}


def import_old_logs(c, channel, ch_cfg, root):
    """이전 도구가 남긴 업로드 기록(파일 이름·영상 ID)을 '이미 올림' 목록에 넣는다."""
    n = 0
    for rel in ch_cfg.get('old_logs', []):
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        for key, rec in _json(p).items():
            if not isinstance(rec, dict):
                continue
            vid = rec.get('video_id') or (rec.get('link') or '').split('?')[0].rstrip('/').split('/')[-1]
            if not vid:
                continue
            name = os.path.basename(rec.get('file') or '')
            db.add_known(c, channel, name or None, None, vid, os.path.basename(p))
            n += 1
    for rel in ch_cfg.get('old_meta', []):  # 메타의 원래 파일 이름(기록에 파일명이 없는 항목용)
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        done = {}
        for lp in ch_cfg.get('old_logs', []):
            q = os.path.join(root, lp)
            if os.path.exists(q):
                done.update({k: v for k, v in _json(q).items() if isinstance(v, dict) and v.get('video_id')})
        for m in _json(p):
            if m['key'] in done:
                db.add_known(c, channel, os.path.basename(m['file']), None, done[m['key']]['video_id'], 'meta:' + m['key'])
                n += 1
    return n
