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
        self.cl = TestClient(appmod.app, base_url='http://127.0.0.1:8765', headers={'Origin': 'http://127.0.0.1:8765', 'X-Console': '1'})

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

    def test_foreign_requests_rejected(self):
        from fastapi.testclient import TestClient
        bad = TestClient(self.appmod.app, base_url='http://127.0.0.1:8765', headers={'Origin': 'http://evil.example'})
        self.assertEqual(bad.post('/api/senior/scan').status_code, 403)
        noheader = TestClient(self.appmod.app, base_url='http://127.0.0.1:8765', headers={'Origin': 'http://127.0.0.1:8765'})
        self.assertEqual(noheader.post('/api/senior/scan').status_code, 403)

    def test_unsupported_channel_cannot_upload(self):
        # 채널 설정에서 지원 안 함(ai) → 작업자가 실행 전에 거부해야 함(여기서는 설정만 확인)
        self.assertFalse(self.worker.CFG['ai']['supported'])


if __name__ == '__main__':
    unittest.main()
