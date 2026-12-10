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

1. **내부 브라우저로 받는다**(2026-12-11 확인, 사용자 지시: 전용 Chrome 창을 띄우지 않는다). Studio 콘텐츠 목록에서 해당 영상 행의 ⋮ → "오프라인 저장"을 누르면 `C:\Users\jcs19\Downloads\`에 저장되며, 파일이 나타나기까지 시간이 걸리니 바로 없다고 판단하지 말고 잠시 뒤 다시 찾는다. 행 메뉴는 JS로 `ytcp-video-row` 안 `ytcp-icon-button[aria-label="옵션"]`을 클릭해 연 뒤 메뉴 항목을 실제 클릭한다. 채널은 `youtube.com/channel_switcher`에서 고른다. 받은 파일은 아래 폴더로 옮긴다.
   (예전 `download.py`의 전용 Chrome 방식은 쓰지 않는다.)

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
