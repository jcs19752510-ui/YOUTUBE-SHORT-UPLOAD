"""업로드 규칙(순수 함수). 화면·DB·브라우저와 무관하므로 단독 테스트할 수 있다.

규칙(사용자 지시): 하루에 영상 1개만 예약한다. 이미 올린 영상은 다시 올리지 않는다.
"""
import datetime as dt
import re

TITLE_MAX = 100
DESC_MAX = 5000
TAGS_MAX_CHARS = 500
SHORTS_MAX_SEC = 180
RECENT_WRITE_SEC = 60


def next_free_dates(start: dt.date, busy: set, count: int, step: int = 1) -> list:
    """start 이후 busy(이미 공개·예약된 날짜, 'YYYY-MM-DD')를 피해 step 일 간격으로 count개 날짜를 돌려준다."""
    step = max(1, int(step))
    out, d = [], start
    while len(out) < count:
        iso = d.isoformat()
        if iso not in busy:
            out.append(iso)
        d += dt.timedelta(days=step)
    return out


def check_one_per_day(dates: list, busy: set) -> list:
    """같은 날 2개 이상이거나 이미 영상이 있는 날짜를 문제 목록으로 돌려준다. 비어 있으면 통과."""
    problems, seen = [], set()
    for d in dates:
        if d in seen:
            problems.append(f'{d}: 이번 묶음 안에서 2개 이상 지정됨')
        if d in busy:
            problems.append(f'{d}: 채널에 이미 공개·예약된 영상이 있음')
        seen.add(d)
    return problems


def find_duplicate(md5: str, name: str, known: list, other_items: list):
    """이미 올린 영상(known) 또는 같은 폴더의 다른 파일(other_items)과 겹치면 이유를 돌려준다.

    known / other_items 원소는 dict(md5=..., name=..., video_id=...|None).
    파일 내용(md5)이 같거나, 파일 이름이 같으면 같은 영상으로 본다.
    """
    for k in known:
        if k.get('md5') and md5 and k['md5'] == md5:
            return f"이미 올린 영상과 내용이 같음 ({k.get('video_id') or k.get('name')})"
        if k.get('name') and k['name'] == name:
            return f"이미 올린 영상과 파일 이름이 같음 ({k.get('video_id') or k['name']})"
    for o in other_items:
        if o.get('md5') and md5 and o['md5'] == md5:
            return f"같은 폴더의 다른 파일과 내용이 같음 ({o['name']})"
    return None


def validate_meta(title: str, description: str, tags: list) -> list:
    """승인 전에 제목·설명·태그를 점검한다. 문제 문장 목록을 돌려준다."""
    p = []
    if not (title or '').strip():
        p.append('제목이 비어 있음')
    elif len(title) > TITLE_MAX:
        p.append(f'제목이 {TITLE_MAX}자를 넘음 ({len(title)}자)')
    if not (description or '').strip():
        p.append('설명이 비어 있음')
    elif len(description) > DESC_MAX:
        p.append(f'설명이 {DESC_MAX}자를 넘음')
    if sum(len(t) for t in tags) + len(tags) > TAGS_MAX_CHARS:
        p.append('태그 글자 수 합이 너무 큼')
    if any(('<' in t or '>' in t) for t in tags):
        p.append('태그에 < > 문자를 쓸 수 없음')
    if re.search(r'[<>]', title or ''):
        p.append('제목에 < > 문자를 쓸 수 없음')
    return p


def media_flags(info: dict, age_sec: float) -> list:
    """ffprobe 결과(info)와 마지막 수정 후 경과 초(age_sec)로 파일 문제 표시를 만든다."""
    f = []
    if info.get('error'):
        f.append('읽기 실패: ' + info['error'])
        return f
    if age_sec < RECENT_WRITE_SEC:
        f.append('방금 수정됨(렌더링 중일 수 있음)')
    if not info.get('width') or info['height'] <= info['width']:
        f.append('세로 화면이 아님')
    if info.get('duration', 0) > SHORTS_MAX_SEC:
        f.append(f'{SHORTS_MAX_SEC}초 초과 (숏츠가 아닐 수 있음)')
    if not info.get('has_audio'):
        f.append('음성 트랙 없음')
    return f


def date_text_en(iso: str) -> str:
    """'2026-12-31' -> 'Dec 31, 2026' (스튜디오 영어 화면 형식)"""
    d = dt.date.fromisoformat(iso)
    return f"{['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.month - 1]} {d.day}, {d.year}"


def time_text(hhmm: str, lang: str = 'ko') -> str:
    """'10:45' -> '오전 10:45' / '10:45 AM', '18:00' -> '오후 6:00' / '6:00 PM' (스튜디오 시각 형식)"""
    h, m = (int(x) for x in hhmm.split(':'))
    assert 0 <= h < 24 and 0 <= m < 60, hhmm
    h12 = h % 12 or 12
    if lang == 'en':
        return f"{h12}:{m:02d} {'AM' if h < 12 else 'PM'}"
    return f"{'오전' if h < 12 else '오후'} {h12}:{m:02d}"


def date_text(iso: str, lang: str = 'ko') -> str:
    return date_text_en(iso) if lang == 'en' else date_text_ko(iso)


def date_text_ko(iso: str) -> str:
    """'2027-01-29' -> '2027. 1. 29.' (스튜디오 한국어 화면 형식)"""
    d = dt.date.fromisoformat(iso)
    return f'{d.year}. {d.month}. {d.day}.'
