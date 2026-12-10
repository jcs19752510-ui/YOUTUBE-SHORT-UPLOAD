# shorts_maker — 롱폼에서 숏츠 만들기

샘플 숏츠(시니어생활팁, 720x1280)의 틀을 그대로 재현한다: 제목 2줄(흰색+노랑) / 영상 4:3(원본 자막 유지) / 채널명 / 설명 2줄.
틀 수치는 `templates/senior.json`. 글꼴은 Paperlogy(없으면 Noto Sans KR로 대체).

```
python -m shorts_maker.render --template senior --source 롱폼.mp4 \
  --seg 183.4-191.6 --seg 196.1-230.8 \
  --title "제목 윗줄|제목 아랫줄(노랑)" --desc "설명 1줄|설명 2줄" --out 결과.mp4
```
- `--seg` 여러 개는 쓴 순서대로 이어 붙임(첫 구간을 훅으로).
- 구간은 음성 받아쓰기(faster-whisper) 문장 경계에서 자르면 말이 끊기지 않는다.
- `--meta-title`(+`--meta-desc`, `--meta-tags`)를 주면 영상 옆에 `.meta.json`을 만들어 업로드 콘솔이 바로 읽는다. 결과물은 `shorts_maker/out/`(영상은 git 제외). 업로드는 요청이 있을 때만.
- 시험: `python -m unittest shorts_maker.tests.test_render`
