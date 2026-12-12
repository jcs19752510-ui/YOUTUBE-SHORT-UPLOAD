"""SQLite 저장소. 하루 1개 규칙은 DB 제약(채널+예약일 유일)으로도 막는다."""
import json
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('CONSOLE_DATA') or os.path.join(ROOT, 'upload_console', 'data')  # 환경 변수는 시험용
DB_PATH = os.path.join(DATA, 'console.db')

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel TEXT NOT NULL,
  path TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  md5 TEXT, size INTEGER, duration REAL, width INTEGER, height INTEGER, has_audio INTEGER,
  flags TEXT NOT NULL DEFAULT '[]',
  title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]',
  thumb_at REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'new',
  note TEXT NOT NULL DEFAULT '',
  schedule_date TEXT,
  video_id TEXT, link TEXT, error TEXT,
  checking_notice INTEGER NOT NULL DEFAULT 0,
  thumbnail_done INTEGER NOT NULL DEFAULT 0,
  created REAL, updated REAL
);
-- 하루 1개: 제외·중복 표시가 아닌 항목끼리는 같은 채널·같은 날짜를 가질 수 없다
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_per_day ON items(channel, schedule_date)
  WHERE schedule_date IS NOT NULL AND status NOT IN ('excluded', 'duplicate');
CREATE TABLE IF NOT EXISTS known (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel TEXT NOT NULL, name TEXT, md5 TEXT, video_id TEXT, source TEXT,
  UNIQUE(channel, name, video_id)
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, channel TEXT NOT NULL, dry_run INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL, log_path TEXT, pid INTEGER, started REAL, ended REAL
);
"""

# 상태: new(새로 찾음) → ready(제목·설명 입력, 승인 전) → approved(승인) → uploading → scheduled(예약 완료)
#       failed(실패: 스튜디오 초안 확인 필요) / excluded(사용자가 제외) / duplicate(중복)
STATUSES = ('new', 'ready', 'approved', 'uploading', 'scheduled', 'failed', 'excluded', 'duplicate')
JSON_COLS = ('flags', 'tags')


def connect():
    os.makedirs(DATA, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript(SCHEMA)
    cols = {r[1] for r in c.execute('PRAGMA table_info(items)')}
    for col, ddl in (('uploaded_at', 'REAL'), ('subtitles_done', 'INTEGER NOT NULL DEFAULT 0'), ('schedule_time', 'TEXT')):
        if col not in cols:  # 예전 DB에 없는 열 추가
            c.execute(f'ALTER TABLE items ADD COLUMN {col} {ddl}')
    c.commit()
    return c


def row_to_dict(r):
    d = dict(r)
    for k in JSON_COLS:
        if k in d:
            d[k] = json.loads(d[k] or '[]')
    return d


def items(c, channel):
    return [row_to_dict(r) for r in c.execute('SELECT * FROM items WHERE channel=? ORDER BY id', (channel,))]


def update(c, item_id, **fields):
    for k in JSON_COLS:
        if k in fields:
            fields[k] = json.dumps(fields[k], ensure_ascii=False)
    fields['updated'] = time.time()
    cols = ', '.join(f'{k}=?' for k in fields)
    c.execute(f'UPDATE items SET {cols} WHERE id=?', (*fields.values(), item_id))
    c.commit()


def known_for(c, channel):
    return [dict(r) for r in c.execute('SELECT name, md5, video_id FROM known WHERE channel=?', (channel,))]


def add_known(c, channel, name, md5, video_id, source):
    c.execute('INSERT OR IGNORE INTO known(channel,name,md5,video_id,source) VALUES (?,?,?,?,?)',
              (channel, name, md5, video_id, source))
    c.commit()
