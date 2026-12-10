---
name: longform-download-senior
description: 시니어생활팁 채널의 발행(공개) 롱폼 영상을 YouTube Studio에서 내려받는다. "시니어생활팁 롱폼 다운로드", "발행 영상 다운받아" 요청에 사용.
---

# 시니어생활팁 롱폼 다운로드

## 저장 폴더 (반드시 지킬 것)

```
D:\big21\vibe-coding\YOUTUBE-SHORT-UPLOAD\01.시니어생활팁\2.롱폼-업로드-유튜브다운로드\
```

시니어생활팁 롱폼은 **항상 이 폴더**에 받는다. 다른 폴더를 새로 만들지 않는다. (2026-12-09 사용자 지시)

## 대상

- 채널: 시니어생활팁 (`UCz5MoS6OO-wPJCbNbHqYYng`)
- Studio 콘텐츠 → **동영상** 탭의 **공개** 영상. 예약·비공개·Shorts는 제외한다.
- 받기 전에 목록(제목·발행일·길이)을 보여 주고 어느 것을 받을지 확인받는다. 이미 폴더에 있는 영상은 제외하고 알려 준다.

## 방법

1. 내부 브라우저에서는 파일이 저장되지 않았다(2026-12-09 확인). **전용 Chrome**을 써야 하며, 쓰기 전에 사용자에게 허락받는다. 이전 허락을 다음 작업에 그대로 쓰지 않는다.

   ```powershell
   Start-Process "C:\Program Files\Google\Chrome\Application\chrome.exe" -ArgumentList "--remote-debugging-port=9333","--user-data-dir=$env:LOCALAPPDATA\claude_bg_chrome","--new-window","https://studio.youtube.com/channel/UCz5MoS6OO-wPJCbNbHqYYng/videos/upload"
   ```

2. 로그인 화면이 나오면 사용자가 직접 로그인한다.
3. 받을 영상의 ID를 인자로 넘겨 실행한다.

   ```powershell
   python "D:\big21\vibe-coding\YOUTUBE-SHORT-UPLOAD\.claude\skills\longform-download-senior\download.py" <videoId> <videoId>
   ```

   스크립트는 영상별 ⋮ → **오프라인 저장** 링크를 찾아 파일을 받는다.

## 검증

- 개수가 요청한 수와 같은지 확인한다.
- `ffprobe`로 길이(Studio 표시와 1초 안팎)와 음성 트랙을 확인한다.
- Studio 다운로드는 720p였다.

## 주의

- ⋮ 메뉴에는 **영구 삭제**가 함께 있다. 누르지 않는다.
- ⋮ 버튼은 행의 제목에 마우스를 올려야 보인다.
- 스크립트는 목록 첫 페이지(30개)만 본다. 롱폼이 30개를 넘으면 다음 페이지 처리를 추가해야 한다.
- 영상 파일(`*.mp4`)은 `.gitignore`로 깃허브에서 제외되어 있다. 저장소가 공개 상태이므로 해제하지 않는다.

## 받은 기록

- 2026-12-09: 공개 롱폼 11개 전부(파일명 앞 번호 01~11, 01이 최신). 처음에는 `발행영상` 폴더에 받았고, 이후 위 저장 폴더에 있는 것을 확인했다.
