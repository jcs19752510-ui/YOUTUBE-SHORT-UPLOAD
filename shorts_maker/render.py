"""롱폼 영상에서 구간을 잘라 숏츠(720x1280)를 만든다. 샘플 숏츠와 같은 틀(제목 2줄·영상 4:3·채널명·설명 2줄)을 쓴다.

사용(저장소 루트):
  python -m shorts_maker.render --template senior --source "롱폼.mp4" \
      --seg 41.7-45.9 --seg 4.7-35.1 --title "서울대 교수보다 똑똑한|AI 비서 1분 만에 설치" \
      --desc "첫째 줄|둘째 줄" --out 결과.mp4
  --seg 은 여러 번 쓸 수 있고 쓴 순서대로 이어 붙인다(훅을 앞에 두는 구성 가능).
  --preview-only 면 영상 없이 틀(제목·채널·설명) 이미지만 만든다.
"""
import argparse
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))


def load_template(name_or_path):
    p = name_or_path if os.path.exists(name_or_path) else os.path.join(HERE, 'templates', f'{name_or_path}.json')
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def pick_font(spec):
    """spec 은 글꼴 경로 문자열 또는 후보 경로 목록. 처음으로 있는 파일을 쓴다(다른 PC에 글꼴이 없을 때 대비)."""
    for c in ([spec] if isinstance(spec, str) else spec):
        c = os.path.expandvars(c)
        if os.path.exists(c):
            return c
    raise FileNotFoundError('글꼴을 찾을 수 없음: %s' % (spec,))


def _font(path, weight, size):
    f = ImageFont.truetype(path, size)
    if weight:
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass  # 가변 글꼴이 아니면 기본 굵기
    return f


def _fit_font(path, weight, text, target_w, lo=12, hi=140):
    """text 의 가로 길이가 target_w 에 가장 가깝게 되는 글자 크기를 찾는다."""
    best = lo
    for size in range(lo, hi):
        w = _font(path, weight, size).getlength(text)
        if w <= target_w:
            best = size
        else:
            break
    return best


def _draw_centered(d, font, text, cx, cy, color, stroke=0, stroke_fill=None):
    l, t, r, b = d.textbbox((0, 0), text, font=font, stroke_width=stroke)
    x, y = cx - (l + r) / 2, cy - (t + b) / 2
    d.text((x, y), text, font=font, fill=tuple(color), stroke_width=stroke, stroke_fill=stroke_fill)


def make_frame(tpl, title_lines, desc_lines, out_png):
    """영상 아래에 깔리는 배경과 글자(제목·채널명·설명)를 한 장의 PNG로 만든다. 영상 자리(video)는 배경색 그대로 둔다."""
    W, H = tpl['canvas']
    img = Image.new('RGB', (W, H), tuple(tpl['bg']))
    d = ImageDraw.Draw(img)
    t = tpl['title']
    tfont = pick_font(t.get('font', tpl['font']))
    if len(title_lines) != len(t['lines']):
        raise ValueError(f"제목은 {len(t['lines'])}줄이어야 함 (받은 줄 수 {len(title_lines)})")
    size = _fit_font(tfont, t.get('weight'), title_lines[0], t['fit_width'])
    for line in title_lines:  # 모든 줄이 화면 폭 안에 들어오도록 글자 크기를 줄인다
        size = min(size, _fit_font(tfont, t.get('weight'), line, W - 60))
    if size < t.get('min_size', 44):
        raise ValueError(f'제목이 너무 길어 글자가 {size}px 로 작아짐: {title_lines} (줄여 쓰세요)')
    f = _font(tfont, t.get('weight'), size)
    for line, spec in zip(title_lines, t['lines']):
        _draw_centered(d, f, line, W / 2, spec['cy'], spec['color'])
    c = tpl['channel']
    av = Image.open(os.path.join(HERE, c['avatar'])).convert('RGB')
    img.paste(av, tuple(c['avatar_xy']))
    cfont = pick_font(c.get('font', tpl['font']))
    cs = _fit_font(cfont, c.get('weight'), c['name'], c['name_fit_width'])
    cf = _font(cfont, c.get('weight'), cs)
    l, tp, r, b = d.textbbox((0, 0), c['name'], font=cf)
    d.text((c['name_x'] - l, c['cy'] - (tp + b) / 2), c['name'], font=cf, fill=tuple(c['color']))
    ds = tpl['desc']
    if len(desc_lines) > len(ds['lines_cy']):
        raise ValueError('설명은 최대 %d줄' % len(ds['lines_cy']))
    dfont = pick_font(ds.get('font', tpl['font']))
    dsize = _fit_font(dfont, ds.get('weight'), desc_lines[0], ds['fit_width']) if desc_lines else 20
    df = _font(dfont, ds.get('weight'), min(dsize, 30))
    for line, cy in zip(desc_lines, ds['lines_cy']):
        if df.getlength(line) > W - 40:
            raise ValueError(f'설명 줄이 너무 김: {line!r}')
        _draw_centered(d, df, line, W / 2, cy, ds['color'])
    img.save(out_png)
    return {'title_size': size, 'channel_size': cs, 'desc_size': min(dsize, 30)}


def build_cmd(tpl, frame_png, source, segments, out):
    W, H = tpl['canvas']
    v = tpl['video']
    cmd = ['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-framerate', str(tpl['fps']), '-i', frame_png]
    for s, e in segments:
        cmd += ['-ss', f'{s:.3f}', '-t', f'{e - s:.3f}', '-i', source]
    parts = []
    for i in range(len(segments)):
        k = i + 1
        parts.append(f'[{k}:v]scale=-2:{v["h"]},crop={v["w"]}:{v["h"]},setsar=1,fps={tpl["fps"]}[v{i}]')
        parts.append(f'[{k}:a]aresample=44100,asetpts=PTS-STARTPTS[a{i}]')
    cat = ''.join(f'[v{i}][a{i}]' for i in range(len(segments)))
    parts.append(f'{cat}concat=n={len(segments)}:v=1:a=1[vv][aa]')
    parts.append(f'[0:v][vv]overlay=0:{v["y"]}:shortest=1,format=yuv420p[out]')
    cmd += ['-filter_complex', ';'.join(parts), '-map', '[out]', '-map', '[aa]',
            '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-r', str(tpl['fps']),
            '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', out]
    return cmd


def render_short(template, source, segments, title_lines, desc_lines, out, preview_only=False):
    tpl = load_template(template) if isinstance(template, str) else template
    for s, e in segments:
        if not (0 <= s < e):
            raise ValueError(f'구간이 잘못됨: {s}-{e}')
    frame = os.path.splitext(out)[0] + '_frame.png'
    info = make_frame(tpl, title_lines, desc_lines, frame)
    if preview_only:
        return info
    if not os.path.exists(source):
        raise FileNotFoundError(source)
    r = subprocess.run(build_cmd(tpl, frame, source, segments, out), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError('ffmpeg 실패: ' + r.stderr[-800:])
    os.remove(frame)
    return info


def write_meta(video_path, title, description, tags):
    from upload_console.rules import validate_meta
    probs = validate_meta(title, description, tags)
    if probs:
        raise ValueError('메타 오류: ' + '; '.join(probs))
    side = os.path.splitext(video_path)[0] + '.meta.json'
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'title': title, 'description': description, 'tags': tags}, f, ensure_ascii=False, indent=2)
    return side


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--template', default='senior')
    ap.add_argument('--source')
    ap.add_argument('--seg', action='append', default=[], help='시작-끝(초). 여러 번 쓰면 이어 붙임')
    ap.add_argument('--title', required=True, help='제목 줄들을 | 로 구분')
    ap.add_argument('--desc', default='', help='설명 줄들을 | 로 구분')
    ap.add_argument('--out', required=True)
    ap.add_argument('--preview-only', action='store_true')
    ap.add_argument('--meta-title', help='업로드 제목. 주면 영상 옆에 .meta.json 을 함께 만든다(업로드 콘솔이 읽음)')
    ap.add_argument('--meta-desc', default='', help='업로드 설명(타임스탬프 등). 줄바꿈은 \\n')
    ap.add_argument('--meta-tags', default='', help='쉼표로 구분한 태그')
    a = ap.parse_args()
    segs = [tuple(float(x) for x in s.split('-')) for s in a.seg]
    if not a.preview_only and not (a.source and segs):
        ap.error('--source 와 --seg 가 필요합니다')
    info = render_short(a.template, a.source, segs, a.title.split('|'), [x for x in a.desc.split('|') if x], a.out, a.preview_only)
    if a.meta_title and not a.preview_only:
        write_meta(a.out, a.meta_title, a.meta_desc.replace('\\n', '\n'), [t.strip() for t in a.meta_tags.split(',') if t.strip()])
    print('완료', a.out, info)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
