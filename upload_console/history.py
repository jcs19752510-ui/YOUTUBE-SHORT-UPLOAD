"""업로드 이력: 이전 도구의 기록 + 콘솔로 올린 기록을 합쳐 보여 준다.
- 예약(공개) 일시: 기록의 schedule 값을 읽어 'YYYY-MM-DD HH:MM' 으로 만든다.
- 업로드 처리 일시: 콘솔이 올린 건 기록해 둔다. 이전 도구의 기록에는 그 시각이 없어 None(화면에는 '기록 없음')."""
import datetime
import json
import os
import re

from upload_console import db

_EN = re.compile(r'([A-Z][a-z]{2})\w*\s+(\d{1,2}),\s*(\d{4})\s+(\d{1,2}):(\d{2})\s*(AM|PM)')
_KO = re.compile(r'(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(오전|오후)\s*(\d{1,2}):(\d{2})')
_DATE_ONLY = re.compile(r'(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.')
_MON = {m: i for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)}


def parse_schedule(text):
    """'Dec 21, 2026 6:00 PM' 또는 '2026. 12. 7. 오후 6:00' → '2026-12-21 18:00'. 못 읽으면 None."""
    if not text:
        return None
    m = _EN.search(text)
    if m and m.group(1) in _MON:
        h = int(m.group(4)) % 12 + (12 if m.group(6) == 'PM' else 0)
        return f'{int(m.group(3)):04d}-{_MON[m.group(1)]:02d}-{int(m.group(2)):02d} {h:02d}:{m.group(5)}'
    m = _KO.search(text)
    if m:
        h = int(m.group(5)) % 12 + (12 if m.group(4) == '오후' else 0)
        return f'{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d} {h:02d}:{m.group(6)}'
    m = _DATE_ONLY.search(text)  # 화면 문구가 섞여 시각을 못 읽은 기록: 날짜만
    if m:
        return f'{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
    return None


def _load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def build(c, channel, ch_cfg, root):
    rows = {}
    titles = {}
    for rel in ch_cfg.get('old_meta', []):
        p = os.path.join(root, rel)
        if os.path.exists(p):
            for m in _load(p):
                titles[m['key']] = m.get('title', '')
    for rel in ch_cfg.get('old_logs', []):
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        for key, rec in _load(p).items():
            if not isinstance(rec, dict):
                continue
            vid = rec.get('video_id') or (rec.get('link') or '').split('?')[0].rstrip('/').split('/')[-1]
            if not vid:
                continue
            r = rows.setdefault(vid, {'video_id': vid, 'key': key, 'file': '', 'title': '', 'link': '',
                                      'scheduled_at': None, 'uploaded_at': None, 'source': '이전 도구', 'note': ''})
            r['file'] = r['file'] or os.path.basename(rec.get('file') or '')
            r['link'] = r['link'] or rec.get('link') or f'https://youtube.com/shorts/{vid}'
            r['scheduled_at'] = r['scheduled_at'] or parse_schedule(rec.get('schedule'))
            r['title'] = r['title'] or titles.get(key, '')
            r['uploaded_at'] = r['uploaded_at'] or ch_cfg.get('upload_dates', {}).get(key)
            if rec.get('private') and not r['scheduled_at']:
                r['note'] = '비공개로 올림(예약 없음)'
    for it in db.items(c, channel):
        if it['status'] == 'scheduled' and it.get('video_id'):
            r = rows.setdefault(it['video_id'], {'video_id': it['video_id']})
            r.update({'key': r.get('key') or '', 'file': it['name'], 'title': it['title'], 'link': it.get('link') or '',
                      'scheduled_at': (it['schedule_date'] + ' ' + (it.get('schedule_time') or '18:00')) if it['schedule_date'] else r.get('scheduled_at'),
                      'uploaded_at': datetime.datetime.fromtimestamp(it['uploaded_at']).strftime('%Y-%m-%d %H:%M') if it.get('uploaded_at') else None,
                      'source': '콘솔'})
    return sorted(rows.values(), key=lambda r: (r['scheduled_at'] or '9999', r['video_id']))
