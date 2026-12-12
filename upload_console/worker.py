"""별도 프로세스로 도는 작업자. 서버가 띄우고, 로그는 파일로 남는다.

사용(저장소 루트에서):
  python -m upload_console.worker snapshot <channel>            채널의 공개·예약 영상 목록 읽기(읽기 전용)
  python -m upload_console.worker upload   <channel> [--real]   승인된 항목 예약 업로드(--real 이 없으면 점검만)
  python -m upload_console.worker thumb    <channel> [--real]   예약 완료 항목의 썸네일(영상 0초 장면) 설정
전용 Chrome(포트 9333)이 떠 있고 해당 채널에 로그인되어 있어야 한다.
"""
import ctypes
import json
import os
import re
import sys
import time

from . import db, rules

sys.stdout.reconfigure(encoding='utf-8')
CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'channels.json'), encoding='utf-8'))
CDP = 'http://127.0.0.1:9333'
SNAP_MAX_AGE = 30 * 60  # 일정 확인 결과를 믿는 시간(초). 넘으면 업로드 전에 다시 읽는다.


def keep_awake():
    """작업 중 PC 절전을 막는다(절전 때문에 브라우저 연결이 끊긴 적이 있다)."""
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
    except Exception:
        pass


def snap_path(channel):
    return os.path.join(db.DATA, f'snapshot_{channel}.json')


def read_snapshot(channel):
    p = snap_path(channel)
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None


def busy_from(videos, since='0000-00-00'):
    from . import studio
    return studio.busy_dates(videos, since)


def latest_long_id(vids):
    """채널 목록에서 공개된 롱폼 중 가장 최근 것의 ID. 없으면 None."""
    def key(v):
        m = re.findall(r'\d+', v.get('date') or '')
        return tuple(int(x) for x in m[:3]) if len(m) >= 3 else (0, 0, 0)
    longs = [v for v in vids if v.get('kind') == 'long' and v.get('vis') in ('공개', 'Public')]
    return max(longs, key=key)['id'] if longs else None


def take_snapshot(ctx, channel):
    from . import studio
    ch = CFG[channel]
    pg = ctx.new_page(); pg.set_viewport_size({'width': 1400, 'height': 1100})
    try:
        studio.ensure_channel(pg, ch)
        videos = studio.list_videos(pg, ch)
    finally:
        pg.close()
    json.dump({'taken': time.time(), 'videos': videos}, open(snap_path(channel), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return videos


def to_meta(it, ch):
    return {'file': it['path'], 'title': it['title'], 'description': it['description'], 'tags': it['tags'],
            'schedule_date': it['schedule_date'], 'schedule_date_text': rules.date_text(it['schedule_date'], ch.get('lang', 'ko')),
            'schedule_time_text': rules.time_text(it['schedule_time'], ch.get('lang', 'ko')) if it.get('schedule_time') else ch['time_text'], 'thumb_at': it['thumb_at']}


def preflight(c, channel, items, busy):
    """업로드 전에 모든 승인 항목을 다시 점검한다. 문제 목록을 돌려준다(비어 있으면 통과)."""
    problems = []
    for it in items:
        if not os.path.exists(it['path']):
            problems.append(f"{it['name']}: 파일이 없음")
            continue
        if os.path.getsize(it['path']) != it['size']:
            problems.append(f"{it['name']}: 승인 후 파일 크기가 바뀜 (다시 스캔·승인 필요)")
        problems += [f"{it['name']}: {p}" for p in rules.validate_meta(it['title'], it['description'], it['tags'])]
        if not it['schedule_date']:
            problems.append(f"{it['name']}: 예약일이 없음")
    problems += rules.check_one_per_day([i['schedule_date'] for i in items if i['schedule_date']], busy)
    return problems


def set_thumbs(c, ctx, ch, channel):
    """예약된 항목 중 썸네일을 아직 안 붙인 것에 붙인다. 실패해도 나머지는 계속한다."""
    from . import studio
    todo = [i for i in db.items(c, channel) if i['status'] == 'scheduled' and not i['thumbnail_done'] and i['video_id']]
    print(f'썸네일 대상 {len(todo)}개', flush=True)
    for it in todo:
        try:
            studio.set_thumb(ctx, to_meta(it, ch), it['video_id'])
            db.update(c, it['id'], thumbnail_done=1); print(it['name'], '썸네일 저장', flush=True)
        except Exception as e:
            print(it['name'], '썸네일 실패', str(e)[:200], flush=True)


def draft_all(c, ch, channel):
    from . import draft
    todo = [i for i in db.items(c, channel) if i['status'] in ('new', 'ready') and not ((i['title'] or '').strip() and (i['description'] or '').strip())]
    print(f'제목·설명 자동 작성 대상 {len(todo)}개', flush=True)
    ok = 0
    for n, it in enumerate(todo, 1):
        print(f"[{n}/{len(todo)}] {it['name']}", flush=True)
        try:
            if draft.write_item(c, it, ch, channel, log=lambda m: print(m, flush=True)):
                ok += 1
                print('  작성됨', flush=True)
        except Exception as e:
            print('  실패:', str(e)[:200], flush=True)
    print(f'완료: {ok}/{len(todo)}개 작성', flush=True)


def main():
    mode, channel = sys.argv[1], sys.argv[2]
    real = '--real' in sys.argv
    ch = CFG[channel]
    keep_awake()
    c = db.connect()
    if mode == 'draft':  # 브라우저가 필요 없다
        return draft_all(c, ch, channel)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = p.chromium.connect_over_cdp(CDP).contexts[0]
        if mode == 'snapshot':
            vids = take_snapshot(ctx, channel)
            print(f'채널 영상 {len(vids)}개 읽음. 공개·예약 날짜 {len(busy_from(vids))}일', flush=True)
            return
        if not ch.get('supported'):
            raise SystemExit('중단: ' + ch.get('unsupported_reason', '지원하지 않는 채널'))
        from . import studio
        if mode == 'upload':
            todo = [i for i in db.items(c, channel) if i['status'] == 'approved']
            if not todo:
                print('승인된 항목이 없음'); return
            bad = [i for i in db.items(c, channel) if i['status'] in ('failed', 'uploading')]
            if bad:
                raise SystemExit('중단: 실패·진행 중 상태 항목이 있음. 스튜디오에서 초안을 확인하고 화면에서 상태를 정리하세요: '
                                 + ', '.join(i['name'] for i in bad))
            snap = read_snapshot(channel)
            if not snap or time.time() - snap['taken'] > SNAP_MAX_AGE:
                print('채널 일정을 새로 읽는 중…', flush=True)
                vids = take_snapshot(ctx, channel)
            else:
                vids = snap['videos']
            busy = set(busy_from(vids, min(i['schedule_date'] for i in todo if i['schedule_date']) if all(i['schedule_date'] for i in todo) else '0000-00-00'))
            problems = preflight(c, channel, todo, busy)
            if problems:
                print('점검 실패:\n- ' + '\n- '.join(problems)); raise SystemExit('중단: 점검 실패')
            print(f'점검 통과: {len(todo)}개, 예약일 ' + ', '.join(i['schedule_date'] for i in todo), flush=True)
            if not real:
                print('점검만 했습니다(실제 업로드는 하지 않음).'); return
            ch = {**ch, 'latest_long_id': latest_long_id(vids)}  # 관련 동영상으로 쓸 최근 발행 롱폼
            print('관련 동영상 대상(최근 롱폼):', ch['latest_long_id'], flush=True)
            for n, it in enumerate(todo, 1):
                print(f"[{n}/{len(todo)}] {it['name']} 업로드 중", flush=True)
                db.update(c, it['id'], status='uploading', error=None)
                res = {}
                def save(it=it, res=res):
                    if res.get('video_id'):
                        db.update(c, it['id'], video_id=res['video_id'], link=res.get('link'))
                try:
                    studio.upload_one(ctx, ch, to_meta(it, ch), res, save)
                except studio.Limit as e:
                    db.update(c, it['id'], status='approved', error=None)
                    raise SystemExit(f"중단: {it['name']} — {e}")
                except Exception as e:
                    db.update(c, it['id'], status='failed', error=str(e)[:300], video_id=res.get('video_id'), link=res.get('link'))
                    raise SystemExit(f"중단: {it['name']} 실패 — {str(e)[:300]}  (스튜디오에 초안이 남았는지 확인하세요)")
                notes = []
                if res.get('subtitles') == 'pending':
                    notes.append('자막 대기(자동 자막 생성 전): 나중에 [자막 완료] 실행')
                notes += [f'후처리 확인 필요 — {e}' for e in res.get('post_errors', [])]
                db.update(c, it['id'], status='scheduled', error=None, video_id=res['video_id'], link=res.get('link'),
                          checking_notice=int(bool(res.get('checking_notice'))), uploaded_at=time.time(),
                          subtitles_done=int(res.get('subtitles') == 'done'), note='; '.join(notes))
                db.add_known(c, channel, it['name'], it['md5'], res['video_id'], 'console')
                busy.add(it['schedule_date'])
                print(it['name'], res['video_id'], res.get('schedule'), flush=True)
            set_thumbs(c, ctx, ch, channel)
            return
        if mode == 'subs':
            todo = [i for i in db.items(c, channel) if i['status'] == 'scheduled' and not i['subtitles_done'] and i['video_id']]
            print(f'자막 완료 대상 {len(todo)}개', flush=True)
            if not real:
                print('점검만 했습니다.'); return
            for it in todo:
                try:
                    r = studio.publish_subtitles(ctx, it['video_id'])
                except Exception as e:
                    print(it['name'], '자막 실패', str(e)[:200], flush=True); continue
                if r == 'done':
                    db.update(c, it['id'], subtitles_done=1, note=''); print(it['name'], '자막 완료', flush=True)
                else:
                    print(it['name'], '아직 자동 자막이 없음(나중에 다시)', flush=True)
            return
        if mode == 'thumb':
            if not real:
                print('점검만 했습니다.'); return
            set_thumbs(c, ctx, ch, channel)
            return
        raise SystemExit(f'알 수 없는 작업: {mode}')


if __name__ == '__main__':
    main()
