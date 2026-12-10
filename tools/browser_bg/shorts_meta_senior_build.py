"""시니어생활팁 2026-12-07 묶음(84개) 메타를 shorts_meta_senior.json 에 붙인다(기존 s01~s27 유지).
입력: script/숏츠_시니어_20261207_설명1.txt, 설명2.txt  ('## key|제목' 다음에 '초 설명' 줄)
key s28~ 는 파일을 (앞 번호, 이름) 순으로 정렬한 것이고 날짜는 START 부터 하루 1개.
"""
import json, os, re, glob, hashlib, subprocess, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SRC = r"D:\유튜브작업(NAS2Dual)\00.숏츠업로드\01.시니어생활팁\숏폼\20261207"
START = dt.date(2027, 1, 29)
TAGS = ["시니어정보탐정", "시니어생활팁", "AI사용법", "스마트폰사용법", "시니어", "ai", "클로드", "스마트폰"]

files = [f for f in os.listdir(SRC) if f.endswith('.mp4') and not f.startswith('[시니어 필독]')]
files.sort(key=lambda f: (int(f.split('_')[0]), f))
assert len(files) == 84, len(files)
assert len({hashlib.md5(open(os.path.join(SRC, f), 'rb').read()).hexdigest() for f in files}) == 84, '내용이 같은 파일이 있음'

blocks = {}
for p in sorted(glob.glob(os.path.join(ROOT, 'script', '숏츠_시니어_20261207_설명*.txt'))):
    cur = None
    for line in open(p, encoding='utf-8').read().splitlines():
        if line.startswith('## '):
            k, title = line[3:].split('|', 1)
            assert k not in blocks, k
            cur = blocks[k] = dict(title=title.strip(), lines=[])
        elif line.strip():
            sec, text = line.split(' ', 1)
            cur['lines'].append((int(sec), text.strip()))
assert set(blocks) == {f's{i}' for i in range(28, 112)}, '설명이 빠진 key 가 있음'

path = os.path.join(HERE, 'shorts_meta_senior.json')
meta = [m for m in json.load(open(path, encoding='utf-8')) if int(m['key'][1:]) < 28]
for i, f in enumerate(files):
    k = f's{28 + i}'; b = blocks[k]; full = os.path.join(SRC, f)
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', full], capture_output=True, text=True).stdout)
    secs = [s for s, _ in b['lines']]
    assert secs[0] == 0 and secs == sorted(set(secs)) and secs[-1] < dur, (k, secs, dur)
    title = '[시니어 필독] ' + b['title']
    desc = "\n\n".join(f"{s // 60:02d}:{s % 60:02d} {t}" for s, t in b['lines'])
    assert len(title) <= 100 and not re.search(r'[<>]', title + desc), k
    d = START + dt.timedelta(days=i)
    meta.append(dict(key=k, file=full, title=title, description=desc, tags=TAGS, thumb_at=0,
                     schedule_date=d.isoformat(), schedule_time='18:00',
                     schedule_date_text=f'{d.year}. {d.month}. {d.day}.', schedule_time_text='오후 6:00'))
new = [m for m in meta if int(m['key'][1:]) >= 28]
assert len({m['schedule_date'] for m in meta}) == len(meta), '하루 2개 예약 금지'
assert len({m['title'] for m in new}) == len(new), '제목 중복'
json.dump(meta, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
for m in (new[0], new[1], new[-1]):
    print(m['key'], m['schedule_date'], m['title'], '|', os.path.basename(m['file']))
print(len(new), '개 추가, 전체', len(meta))
