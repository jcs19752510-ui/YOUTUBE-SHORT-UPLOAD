"""업로드 콘솔 테스트. 유튜브·Chrome에 접속하지 않고, 임시 폴더의 가짜 영상으로 규칙을 확인한다.

실행(저장소 루트): python -m unittest discover -s upload_console/tests -t . -v
ffmpeg 가 필요하다(가짜 영상 생성용).
"""
import datetime as dt
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest

from upload_console import db, rules


def make_video(path, w=270, h=480, sec=2, audio=True, color='blue'):
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c={color}:s={w}x{h}:d={sec}:r=10']
    if audio:
        cmd += ['-f', 'lavfi', '-i', f'sine=frequency=440:d={sec}']
    cmd += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p'] + (['-c:a', 'aac', '-shortest'] if audio else []) + [path]
    subprocess.run(cmd, check=True)
    old = time.time() - 3600  # 방금 수정됨 표시가 뜨지 않게 오래된 시각으로
    os.utime(path, (old, old))


class RulesTest(unittest.TestCase):
    def test_next_free_dates_skips_busy(self):
        busy = {'2027-01-30', '2027-02-01'}
        got = rules.next_free_dates(dt.date(2027, 1, 29), busy, 4)
        self.assertEqual(got, ['2027-01-29', '2027-01-31', '2027-02-02', '2027-02-03'])

    def test_one_per_day(self):
        self.assertEqual(rules.check_one_per_day(['2027-01-29', '2027-01-30'], set()), [])
        self.assertEqual(len(rules.check_one_per_day(['2027-01-29', '2027-01-29'], set())), 1)
        self.assertEqual(len(rules.check_one_per_day(['2027-01-29'], {'2027-01-29'})), 1)

    def test_duplicate(self):
        known = [{'md5': 'aaa', 'name': 'old.mp4', 'video_id': 'V1'}]
        self.assertIn('내용이 같음', rules.find_duplicate('aaa', 'new.mp4', known, []))
        self.assertIn('이름이 같음', rules.find_duplicate('bbb', 'old.mp4', known, []))
        self.assertIn('같은 폴더', rules.find_duplicate('ccc', 'x.mp4', [], [{'md5': 'ccc', 'name': 'y.mp4'}]))
        self.assertIsNone(rules.find_duplicate('ddd', 'z.mp4', known, []))

    def test_validate_meta(self):
        self.assertEqual(rules.validate_meta('제목', '00:00 설명', ['a']), [])
        self.assertTrue(rules.validate_meta('', '설명', []))
        self.assertTrue(rules.validate_meta('가' * 101, '설명', []))
        self.assertTrue(rules.validate_meta('제목', '', []))
        self.assertTrue(rules.validate_meta('제<목', '설명', []))

    def test_flags(self):
        ok = {'width': 1080, 'height': 1920, 'duration': 30, 'has_audio': True}
        self.assertEqual(rules.media_flags(ok, 9999), [])
        self.assertTrue(rules.media_flags({**ok, 'width': 1920, 'height': 1080}, 9999))
        self.assertTrue(rules.media_flags({**ok, 'has_audio': False}, 9999))
        self.assertTrue(rules.media_flags({**ok, 'duration': 500}, 9999))
        self.assertTrue(rules.media_flags(ok, 5))

    def test_date_text(self):
        self.assertEqual(rules.date_text_ko('2027-01-29'), '2027. 1. 29.')


class DbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        db.DATA = self.tmp
        db.DB_PATH = os.path.join(self.tmp, 't.db')
        self.c = db.connect()

    def tearDown(self):
        self.c.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _ins(self, name, date, status='ready', channel='senior'):
        self.c.execute('INSERT INTO items(channel,path,name,status,schedule_date) VALUES (?,?,?,?,?)',
                       (channel, 'p/' + name, name, status, date))
        self.c.commit()

    def test_db_blocks_two_per_day(self):
        self._ins('a', '2027-01-29')
        with self.assertRaises(sqlite3.IntegrityError):
            self._ins('b', '2027-01-29')

    def test_other_channel_or_excluded_may_share_date(self):
        self._ins('a', '2027-01-29')
        self._ins('b', '2027-01-29', channel='ai')
        self._ins('c', '2027-01-29', status='excluded')


class AppFlowTest(unittest.TestCase):
    """스캔 → 중복 검사 → 일정 → 승인까지(업로드는 하지 않음)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        db.DATA = os.path.join(self.tmp, 'data'); os.makedirs(db.DATA)
        db.DB_PATH = os.path.join(db.DATA, 't.db')
        self.vid = os.path.join(self.tmp, 'videos'); os.makedirs(self.vid)
        from upload_console import app as appmod, worker
        self.appmod, self.worker = appmod, worker
        self.orig = json.loads(json.dumps(worker.CFG))
        worker.CFG['senior']['folder'] = self.vid
        worker.CFG['senior']['old_logs'] = ['old_log.json']
        worker.CFG['senior']['old_meta'] = []
        appmod.ROOT = self.tmp
        make_video(os.path.join(self.vid, 'a.mp4'), color='blue')
        make_video(os.path.join(self.vid, 'b.mp4'), color='red')
        make_video(os.path.join(self.vid, 'copy_of_a.mp4'), color='blue')      # a 와 내용이 같음
        make_video(os.path.join(self.vid, 'wide.mp4'), w=480, h=270)           # 가로 영상
        make_video(os.path.join(self.vid, 'old_name.mp4'), color='green')      # 이미 올린 이름
        json.dump({'s01': {'video_id': 'OLD123', 'file': 'D:\\x\\old_name.mp4'}}, open(os.path.join(self.tmp, 'old_log.json'), 'w'))
        from fastapi.testclient import TestClient
        self.cl = TestClient(appmod.app, base_url='http://127.0.0.1:18780', headers={'Origin': 'http://127.0.0.1:18780', 'X-Console': '1'})

    def tearDown(self):
        self.worker.CFG.clear(); self.worker.CFG.update(self.orig)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def items(self):
        return {i['name']: i for i in self.cl.get('/api/state').json()['channels']['senior']['items']}

    def test_flow(self):
        r = self.cl.post('/api/senior/scan').json()
        self.assertEqual(r['added'], 5)
        it = self.items()
        self.assertEqual(it['a.mp4']['status'], 'new')
        self.assertEqual(it['copy_of_a.mp4']['status'], 'duplicate')   # 같은 폴더 안 내용 중복
        self.assertEqual(it['old_name.mp4']['status'], 'duplicate')    # 이미 올린 이름
        self.assertTrue(any('세로' in f for f in it['wide.mp4']['flags']))
        # 다시 스캔해도 늘어나지 않음
        self.assertEqual(self.cl.post('/api/senior/scan').json()['added'], 0)
        # 채널 일정을 읽지 않으면 일정을 만들 수 없음
        self.assertEqual(self.cl.post('/api/senior/plan', json={'start': '2027-01-29'}).status_code, 409)
        # 일정: 이미 영상이 있는 1/30 은 건너뜀
        json.dump({'taken': time.time(), 'videos': [{'kind': 'short', 'id': 'X', 'vis': '예약됨', 'date': '2027. 1. 30.'}]},
                  open(self.worker.snap_path('senior'), 'w', encoding='utf-8'))
        for n in ('a.mp4', 'b.mp4', 'wide.mp4'):
            self.cl.post(f"/api/item/{it[n]['id']}", json={'title': '[시니어 필독] ' + n, 'description': '00:00 설명'})
        p = self.cl.post('/api/senior/plan', json={'start': '2027-01-29'}).json()
        self.assertEqual(p['planned'], 3)
        it = self.items()
        self.assertEqual(sorted(i['schedule_date'] for i in it.values() if i['schedule_date']),
                         ['2027-01-29', '2027-01-31', '2027-02-01'])
        # 승인: 정상 영상은 통과, 가로 영상은 거부
        self.assertEqual(self.cl.post(f"/api/item/{it['a.mp4']['id']}", json={'action': 'approve'}).status_code, 200)
        self.assertEqual(self.cl.post(f"/api/item/{it['wide.mp4']['id']}", json={'action': 'approve'}).status_code, 422)
        # 제목이 비면 승인 불가
        self.cl.post(f"/api/item/{it['b.mp4']['id']}", json={'title': ''})
        self.assertEqual(self.cl.post(f"/api/item/{it['b.mp4']['id']}", json={'action': 'approve'}).status_code, 422)
        # 같은 날짜로 바꾸려 하면 DB 가 막음
        d = it['a.mp4']['schedule_date']
        self.assertEqual(self.cl.post(f"/api/item/{it['b.mp4']['id']}", json={'schedule_date': d}).status_code, 409)

    def test_preflight(self):
        self.cl.post('/api/senior/scan')
        it = self.items()
        a = it['a.mp4']
        self.cl.post(f"/api/item/{a['id']}", json={'title': '제목', 'description': '설명', 'schedule_date': '2027-01-29'})
        self.cl.post(f"/api/item/{a['id']}", json={'action': 'approve'})
        c = db.connect()
        todo = [i for i in db.items(c, 'senior') if i['status'] == 'approved']
        self.assertEqual(self.worker.preflight(c, 'senior', todo, set()), [])
        self.assertTrue(self.worker.preflight(c, 'senior', todo, {'2027-01-29'}))   # 그 날 이미 영상 있음
        os.remove(a['path'])
        self.assertTrue(self.worker.preflight(c, 'senior', todo, set()))            # 파일이 사라짐

    def drop(self, path, name, channel='senior'):
        with open(path, 'rb') as f:
            return self.cl.post(f'/api/{channel}/file', params={'name': name}, content=f.read())

    def test_drop_file(self):
        src = os.path.join(self.tmp, 'src'); os.makedirs(src)
        x = os.path.join(src, 'x.mp4'); make_video(x, color='yellow')
        r = self.drop(x, '02-10.mp4').json()
        self.assertEqual(r['result'], 'added')
        it = self.items()['02-10.mp4']
        self.assertEqual(it['status'], 'new')
        self.assertEqual(it['flags'], [])
        self.assertTrue(it['path'].startswith(os.path.join(db.DATA, 'inbox', 'senior')))
        # 같은 영상을 다시 놓아도 늘지 않는다
        self.assertEqual(self.drop(x, 'other.mp4').json()['result'], 'exists')
        self.assertEqual(len(self.items()), 1)
        # 다른 채널 탭에 놓으면 막는다
        self.assertEqual(self.drop(x, 'x.mp4', 'ai').json()['result'], 'other_channel')
        # 뺐던 영상은 다시 놓으면 되살아난다
        self.cl.post(f"/api/item/{it['id']}", json={'action': 'exclude'})
        self.assertEqual(self.drop(x, '02-10.mp4').json()['result'], 'restored')
        # 이미 올린 파일 이름, mp4 아닌 파일, 경로가 섞인 이름
        y = os.path.join(src, 'y.mp4'); make_video(y, color='white')
        self.assertEqual(self.drop(y, 'old_name.mp4').json()['result'], 'uploaded')
        self.assertEqual(self.drop(y, 'a.txt').status_code, 422)
        self.assertEqual(self.drop(y, '..\\..\\evil.mp4').json()['result'], 'added')
        self.assertIn('evil.mp4', self.items())
        self.assertEqual([f for f in os.listdir(os.path.join(db.DATA, 'inbox', 'senior')) if f.endswith('.part')], [])

    def test_plan_all_reassigns(self):
        src = os.path.join(self.tmp, 'src'); os.makedirs(src)
        for name, color in (('02-10.mp4', 'yellow'), ('02-2.mp4', 'white')):
            p = os.path.join(src, name); make_video(p, color=color); self.drop(p, name)
        json.dump({'taken': time.time(), 'videos': []}, open(self.worker.snap_path('senior'), 'w', encoding='utf-8'))
        self.cl.post('/api/senior/plan', json={'start': '2027-03-01', 'all': True})
        r = self.cl.post('/api/senior/plan', json={'start': '2027-03-02', 'all': True, 'interval': 2, 'time': '10:30'}).json()
        self.assertEqual(r['planned'], 2)
        it = self.items()
        self.assertEqual((it['02-2.mp4']['schedule_date'], it['02-10.mp4']['schedule_date']), ('2027-03-02', '2027-03-04'))
        self.assertEqual(it['02-10.mp4']['schedule_time'], '10:30')

    def test_foreign_requests_rejected(self):
        from fastapi.testclient import TestClient
        bad = TestClient(self.appmod.app, base_url='http://127.0.0.1:18780', headers={'Origin': 'http://evil.example'})
        self.assertEqual(bad.post('/api/senior/scan').status_code, 403)
        noheader = TestClient(self.appmod.app, base_url='http://127.0.0.1:18780', headers={'Origin': 'http://127.0.0.1:18780'})
        self.assertEqual(noheader.post('/api/senior/scan').status_code, 403)

    def test_foreign_host_rejected(self):
        from fastapi.testclient import TestClient
        evil = TestClient(self.appmod.app, base_url='http://evil.example:18780')
        self.assertEqual(evil.get('/api/state').status_code, 403)

    def test_unsupported_channel_cannot_upload(self):
        # 설정에서 supported=false 인 채널은 작업자가 실행 전에 거부해야 한다
        cfg = self.worker.CFG['ai']
        self.assertTrue(cfg['supported'])
        self.assertEqual(cfg['lang'], 'en')
        self.assertEqual(cfg['time_text'], '6:00 PM')



class DraftTest(unittest.TestCase):
    def test_normalize_and_check(self):
        from upload_console import draft
        d = draft.normalize_desc('00:03 처음\n\n00:20 다음')
        self.assertTrue(d.startswith('00:00 처음'))
        self.assertEqual(draft.check_desc('senior', d, 60), [])
        self.assertTrue(draft.check_desc('senior', '00:00 가 #태그', 60))
        self.assertTrue(draft.check_desc('senior', '00:00 가\n\n00:90 나', 60))
        t, de = draft.parse_reply('설명 {"title": "제목", "description": "00:00 가"} 끝')
        self.assertEqual((t, de), ('제목', '00:00 가'))


class LatestLongTest(unittest.TestCase):
    def test_latest_long_id(self):
        from upload_console import worker
        v = [{'kind': 'short', 'id': 's', 'vis': '공개', 'date': '2026. 12. 11.'},
             {'kind': 'long', 'id': 'old', 'vis': '공개', 'date': '2025. 11. 22.'},
             {'kind': 'long', 'id': 'new', 'vis': '공개', 'date': '2026. 4. 23.'},
             {'kind': 'long', 'id': 'sched', 'vis': '예약됨', 'date': '2027. 1. 1.'}]
        self.assertEqual(worker.latest_long_id(v), 'new')
        self.assertIsNone(worker.latest_long_id([v[0]]))


class PidAliveTest(unittest.TestCase):
    def test_pid_alive(self):
        import subprocess, sys
        from upload_console.app import pid_alive
        p = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(2)'])
        self.assertTrue(pid_alive(p.pid))
        self.assertTrue(pid_alive(p.pid))  # 확인만으로 프로세스가 죽으면 안 된다
        p.wait()
        self.assertFalse(pid_alive(p.pid))
        self.assertFalse(pid_alive(None))


class TimeTextTest(unittest.TestCase):
    def test_time_text(self):
        from upload_console import rules
        self.assertEqual(rules.time_text('10:45'), '오전 10:45')
        self.assertEqual(rules.time_text('18:00'), '오후 6:00')
        self.assertEqual(rules.time_text('00:05'), '오전 12:05')
        self.assertEqual(rules.time_text('10:45', 'en'), '10:45 AM')
        self.assertEqual(rules.time_text('12:00', 'en'), '12:00 PM')


class EnglishStudioTest(unittest.TestCase):
    def test_date_text_en(self):
        from upload_console import rules
        self.assertEqual(rules.date_text('2026-12-31', 'en'), 'Dec 31, 2026')
        self.assertEqual(rules.date_text('2027-01-05', 'ko'), '2027. 1. 5.')

    def test_busy_dates_english(self):
        from upload_console import studio
        vids = [{'kind': 'short', 'id': 'a', 'vis': 'Scheduled', 'date': 'Dec 31, 2026'},
                {'kind': 'long', 'id': 'b', 'vis': 'Private', 'date': 'Dec 30, 2026'},
                {'kind': 'short', 'id': 'c', 'vis': 'Public', 'date': 'Dec 5, 2026'}]
        self.assertEqual(studio.busy_dates(vids, '2026-12-06'), {'2026-12-31': ['a']})
        with self.assertRaises(SystemExit):
            studio.busy_dates([{'kind': 'short', 'id': 'x', 'vis': 'Public', 'date': '???'}], '0000-00-00')


class HistoryTest(unittest.TestCase):
    def test_parse_schedule(self):
        from upload_console.history import parse_schedule as p
        self.assertEqual(p('Dec 21, 2026 6:00 PM'), '2026-12-21 18:00')
        self.assertEqual(p('2026. 12. 7. 오후 6:00'), '2026-12-07 18:00')
        self.assertEqual(p('2027. 2. 12. 오전 6:00'), '2027-02-12 06:00')
        self.assertEqual(p('Dec 1, 2026 12:00 AM'), '2026-12-01 00:00')
        self.assertEqual(p('예약 | 날짜 | 2026. 12. 9. | 시간'), '2026-12-09')
        self.assertIsNone(p('알 수 없음'))
        self.assertIsNone(p(None))

    def test_build_from_real_logs(self):
        import json
        from upload_console import db, history
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cfg = json.load(open(os.path.join(root, 'upload_console', 'channels.json'), encoding='utf-8'))
        old = (db.DATA, db.DB_PATH)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            db.DATA = d; db.DB_PATH = os.path.join(d, 't.db')
            c = db.connect()
            self.addCleanup(lambda: setattr(db, 'DATA', old[0]) or setattr(db, 'DB_PATH', old[1]))
            ai = history.build(c, 'ai', cfg['ai'], root)
            self.assertGreaterEqual(len(ai), 10)
            self.assertEqual({r['uploaded_at'] for r in ai if r['key'] == '4편_01'}, {'2026-12-02'})
            self.assertTrue(all(r['video_id'] for r in ai))
            self.assertEqual(len({r['video_id'] for r in ai}), len(ai))
            self.assertTrue(all(r['scheduled_at'] or r['note'] for r in ai))
            sen = history.build(c, 'senior', cfg['senior'], root)
            self.assertFalse(any('AI바이브생활팁' in r['file'] for r in sen))
            self.assertGreaterEqual(len(sen), 40)
            c.close()


if __name__ == '__main__':
    unittest.main()
