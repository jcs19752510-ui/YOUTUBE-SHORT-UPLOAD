"""영상 내용을 보고 제목·설명을 자동으로 쓴다(영상은 바꾸지 않음).

1) faster-whisper(CPU)로 음성을 글자로 바꾼다. 결과는 data/asr/ 에 저장해 다시 쓰지 않는다.
2) 로컬 claude CLI(`claude -p`)에 글자·채널별 작성 규칙을 주고 JSON 으로 받는다.
작성 결과는 화면의 제목·설명 칸에 들어가며, 사람이 고칠 수 있다. 승인·업로드는 따로 사람이 누른다.
"""
import json
import os
import re
import subprocess
import time

from . import db

ASR_DIR = os.path.join(db.DATA, 'asr')

STYLE = {
    'senior': """채널: 시니어생활팁(시니어가 스마트폰·AI 사용법을 배우는 채널).
- 제목: 40자 안팎, 시니어가 검색할 만한 말로 '무엇을 어떻게 하는지'가 드러나게. 접두어는 붙이지 않는다(프로그램이 붙임). 과장·낚시 금지.
- 설명: 시각과 한 줄 요약만. 형식은 줄마다 'MM:SS 내용' 이고 줄 사이에 빈 줄 한 줄. 첫 줄은 00:00. 해시태그·소개 문장·인사말 금지.
  4~6줄, 각 줄은 영상 속 한 단계(예: 'MM:SS 홈 버튼을 2~3초 꾹 누르기'). 시각은 아래 음성 인식의 시작 시각에서 고르고, 앞뒤 줄 간격은 최소 4초.
- 영상에 실제로 나온 내용만 쓴다. 음성 인식이 틀렸을 수 있으니 상식과 맞지 않는 낱말은 문맥으로 바로잡거나 빼라.""",
    'ai': """채널: AI바이브생활팁(클로드 코드 입문 강의 숏폼).
- 제목: 40자 안팎. 접두어 없음.
- 설명: 줄마다 'MM:SS 내용', 줄 사이 빈 줄. 첫 줄 00:00, 줄 간격 최소 10초. 이어서 빈 줄 + 영상 소개 한 문장 + 빈 줄 + '✔ 항목' 2~4줄.
  영상에 명령어가 말로 나온 경우에만 빈 줄 + '영상에 나온 명령어:' + '1. 명령어' 목록을 넣는다(확실하지 않으면 넣지 않는다).
  마지막에 빈 줄 + '클로드 코드 입문 1편의 한 부분입니다. 화면 모양과 메뉴 이름은 버전마다 조금 다를 수 있습니다.' + 줄바꿈 + '#shorts #클로드코드 #바이브코딩 #클로드 #AI입문'""",
}


def transcribe(path, md5):
    """[(시작초, 끝초, 글자)] 를 돌려준다. 같은 영상은 저장된 결과를 쓴다."""
    os.makedirs(ASR_DIR, exist_ok=True)
    cache = os.path.join(ASR_DIR, f'{md5}.json')
    if os.path.exists(cache):
        return json.load(open(cache, encoding='utf-8'))
    from faster_whisper import WhisperModel
    m = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=3)  # GPU 라이브러리(cublas)가 없어 CPU 사용
    segs = [(round(s.start, 1), round(s.end, 1), s.text.strip()) for s in m.transcribe(path, language='ko', vad_filter=True)[0]]
    json.dump(segs, open(cache, 'w', encoding='utf-8'), ensure_ascii=False)
    return segs


def build_prompt(channel, name, duration, segs):
    tr = '\n'.join(f'{int(a // 60):02d}:{int(a % 60):02d} {t}' for a, _, t in segs)
    return f"""유튜브 숏폼 영상의 제목과 설명을 쓴다. 아래 규칙을 지켜라.

{STYLE[channel]}

파일 이름(참고): {name}
영상 길이: {round(duration or 0)}초
음성 인식 결과(시각 글자):
{tr}

출력은 JSON 한 개만. 다른 말·코드블록 금지. 형식:
{{"title": "...", "description": "..."}}
description 안의 줄바꿈은 \\n 으로 쓴다."""


def parse_reply(text):
    m = re.search(r'\{.*\}', text, re.S)
    if not m:
        raise ValueError('답에서 JSON 을 찾지 못함: ' + text[:120])
    d = json.loads(m.group(0))
    title, desc = str(d['title']).strip(), str(d['description']).replace('\r', '').strip()
    if not title or not desc:
        raise ValueError('제목 또는 설명이 비어 있음')
    return title, desc


def ask_claude(prompt):
    r = subprocess.run(['claude', '-p', '--output-format', 'text'], input=prompt, capture_output=True, text=True,
                       encoding='utf-8', timeout=300, cwd=db.DATA)
    if r.returncode != 0:
        raise RuntimeError('claude 호출 실패: ' + (r.stderr or r.stdout)[:200])
    return r.stdout


def normalize_desc(desc):
    """첫 시각 줄이 00:00 이 아니면 00:00 으로 고친다(유튜브 챕터는 0초에서 시작해야 한다. 음성이 늦게 시작하는 영상 때문)."""
    lines = desc.split('\n')
    for i, x in enumerate(lines):
        if re.match(r'^\d\d:\d\d ', x):
            if not x.startswith('00:00 '):
                lines[i] = '00:00 ' + x[6:]
            break
    return '\n'.join(lines)


def check_desc(channel, desc, duration):
    """설명 형식을 검사한다. 문제 문장 목록(없으면 빈 목록)."""
    p = []
    lines = [x for x in desc.split('\n') if re.match(r'^\d\d:\d\d ', x)]
    if not lines or not lines[0].startswith('00:00 '):
        p.append('첫 줄이 00:00 으로 시작하지 않음')
    secs = [int(x[:2]) * 60 + int(x[3:5]) for x in lines]
    if secs != sorted(secs):
        p.append('시각이 오름차순이 아님')
    if duration and secs and secs[-1] > duration:
        p.append('영상 길이를 넘는 시각이 있음')
    if channel == 'senior' and '#' in desc:
        p.append('시니어 설명에는 해시태그를 넣지 않음')
    return p


def write_item(c, it, ch_cfg, channel, log=print):
    """항목 하나의 제목·설명을 써서 DB 에 넣는다. 이미 제목이 있으면 건드리지 않는다."""
    if (it['title'] or '').strip() and (it['description'] or '').strip():
        return False
    t0 = time.time()
    segs = transcribe(it['path'], it['md5'])
    log(f"  음성 인식 {len(segs)}줄 ({time.time() - t0:.0f}초)")
    last = None
    for attempt in (1, 2):
        title, desc = parse_reply(ask_claude(build_prompt(channel, it['name'], it['duration'], segs)))
        desc = normalize_desc(desc)
        last = check_desc(channel, desc, it['duration'])
        if not last:
            break
        log(f'  형식 문제({"; ".join(last)}) → 다시 요청')
    if last:
        raise ValueError('설명 형식 문제: ' + '; '.join(last))
    if ch_cfg.get('title_prefix') and not title.startswith(ch_cfg['title_prefix']):
        title = ch_cfg['title_prefix'] + title
    db.update(c, it['id'], title=title, description=desc, status='ready' if it['status'] == 'new' else it['status'])
    return True
