"""AI바이브생활팁 숏츠 예약 업로드용 메타 만들기. 규칙: .claude/skills/shorts-upload-ai/SKILL.md
설명 = 시각+한 줄 요약(줄 사이 빈 줄, 10초 이상 간격) → 빈 줄 → 설명 블록. 하루에 1개만 예약.
사용: python tools/browser_bg/shorts_meta_ai_build.py  (다음 묶음은 CH·BLOCK6·START 를 바꾼다)
결과: shorts_meta_ai.json, script/숏츠_예약업로드_초안_AI.md
"""
import json, os, re, datetime as dt

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SRC = r"D:\유튜브작업(NAS2Dual)\00.숏츠업로드\02.AI바이브생활팁\숏폼"
START = dt.date(2026, 12, 21)
TIME = "6:00 PM"
TITLE = "2026년 클로드 왕초보 기초 강의 4가지ㅣ이 영상 하나면 클로드코드 마스터 할 수 있습니다. | claude code 왕초보"
TAGS = ["클로드", "클로드코드", "업무자동화", "ai자동화", "claude", "ai 직원 만들기"]

CH = {
 '5편_06': ["00:00 남이 만든 스킬이 내 일과 맞지 않을 때 내가 만든 스킬을 고쳐 쓰는 방법 소개",
            "00:17 이름을 바꾼 뒤에는 클로드를 다시 시작하고, 말로 고쳐 달라고 부탁하는 명령어 예시",
            "00:37 잠시 끄는 것과 완전히 지우는 것의 차이와 플러그인을 끄는 방법 설명",
            "00:51 플러그인 제거 명령어와 직접 만든 스킬 폴더 정리 방법 안내"],
 '5편_07': ["00:00 공식 목록과 그 밖의 목록은 자동 업데이트 기본값이 다르다는 설명",
            "00:11 업데이트로 내용이 바뀔 수 있어 새 버전은 한 번 더 확인하라는 안내",
            "00:25 막혔을 때 점검 첫째·둘째 — 목록에 안 보이거나 불러도 반응이 없는 경우 안내",
            "00:43 셋째·넷째 — 목록 주소와 SKILL.md 파일 이름 확인 방법 설명"],
 '5편_08': ["00:00 설치 전 확인 세 가지와 설치 후 확인을 한 장으로 정리",
            "00:13 스킬 고쳐 쓰기·끄기·지우기와 업데이트 때 다시 확인한다는 안내",
            "00:27 4편 앱 연결 안전 수칙과 같은 원칙이라는 설명"],
 '6편_01': ["00:00 클로드 한 명에게 조사·작성·확인을 모두 맡기면 생기는 문제 소개",
            "00:14 한 사람이 취재·기사·교열을 혼자 보는 신문사 비유와 작은 팀 꾸리기 안내",
            "00:28 조사·작성·검수 담당(서브에이전트)의 역할 설명",
            "00:46 서브에이전트가 자기 대화 공간에서 일하고 요약만 돌려준다는 설명"],
 '6편_02': ["00:00 한 담당은 한 가지 일만 맡는다는 역할 나누기 기준 설명",
            "00:23 가상의 동호회 모임 안내문 만들기 연습 주제 안내",
            "00:43 읽기만 할 수 있는 조사 담당 만들기 명령어 예시",
            "01:05 허락을 묻는 화면은 읽어 보고 허용한다는 안내"],
 '6편_03': ["00:00 작성 담당과 검수 담당을 만드는 명령어 예시",
            "00:20 .claude/agents 폴더에 생긴 파일의 이름·설명·도구 목록 확인",
            "00:45 도구 목록을 비워 두면 모든 도구를 물려받는다는 주의 안내",
            "01:00 /agents 화면은 버전마다 다를 수 있다는 안내"],
 '6편_04': ["00:00 동시에 맡길 일과 차례로 맡길 일의 구분 설명",
            "00:14 앞의 결과가 필요한 일은 차례로 맡긴다는 안내",
            "00:25 조사 담당 세 개를 동시에 쓰는 명령어 예시",
            "00:48 세 담당이 함께 일하고 요약만 대화창으로 돌아온다는 확인"],
 '6편_05': ["00:00 작성 뒤에 검수가 이어지도록 차례로 맡기는 명령어 예시",
            "00:22 검수 담당에게 기준이 필요한 이유 설명",
            "00:34 확인 기준 세 가지를 검수 담당 파일에 적어 두는 방법 안내"],
 '6편_06': ["00:00 쓰는 권한을 줄여 복구를 쉽게 하는 방법 설명",
            "00:10 원본 자료는 읽기만 하는 담당이 다루게 한다는 안내",
            "00:22 담당이 많아지면 사용량이 늘어나므로 두세 명으로 시작하라는 권장"],
 '6편_07': ["00:00 막혔을 때 확인할 네 가지(이름, 설명 범위, 도구 목록, 파일 위치) 안내",
            "00:32 역할·순서·읽기 도구·확인 기준을 표로 한 장 정리",
            "00:52 서브에이전트는 작은 팀을 꾸리는 일이며 역할과 순서가 핵심이라는 설명"],
}

TAIL6 = "클로드 코드 입문 6편의 한 부분입니다. 화면 모양과 메뉴 이름은 버전마다 조금 다를 수 있습니다.\n#shorts #클로드코드 #바이브코딩 #클로드 #AI입문"
C1 = "자료 조사를 맡는 subagent를 만들어 주세요. 이름은 researcher로 하고, 파일은 읽기만 할 수 있게 해 주세요. 파일을 고치는 도구는 빼 주세요."
C2 = "글쓰기를 맡는 subagent writer와, 내용 확인을 맡는 subagent reviewer를 만들어 주세요. writer는 새 파일을 만들 수 있게 해 주세요. reviewer는 읽기만 할 수 있게 해 주세요."
C3 = "researcher subagent 세 개를 동시에 사용해서, 참석자 명단, 장소 후보 목록, 지난 모임 후기를 각각 조사하고 요약해 주세요."
C4 = "방금 조사 요약을 바탕으로 writer가 모임 안내문 초안을 새 파일로 만들고, 완성되면 reviewer가 날짜와 장소가 자료와 맞는지 확인해 주세요."
C5 = "reviewer 파일의 안내문에 확인 기준을 적어 주세요. 날짜가 자료와 같은지, 장소 이름이 같은지, 자료에 없는 내용이 들어 있지 않은지 세 가지입니다."

def block6(intro, checks, cmds=()):
    s = intro + "\n\n" + "\n".join("✔ " + c for c in checks)
    if cmds:
        s += "\n\n영상에 나온 명령어:\n" + "\n".join(f"{i}. {c}" for i, c in enumerate(cmds, 1))
    return s + "\n\n" + TAIL6

BLOCK6 = {
 '6편_01': block6("클로드 한 명에게 모두 맡기면 뒤로 갈수록 내용이 섞일 수 있습니다. 역할을 나눠 작은 팀을 꾸립니다.",
                  ["조사·작성·검수 담당이 한 가지씩 맡습니다", "서브에이전트는 자기 대화 공간에서 일하고 요약만 돌려줍니다"]),
 '6편_02': block6("한 담당은 한 가지 일만 맡습니다. 조사 담당부터 만듭니다.",
                  ["조사 담당은 읽기만 하고 고치지 않습니다", "어디서 틀렸는지 찾기가 쉬워집니다"], [C1]),
 '6편_03': block6("작성 담당과 검수 담당을 만들고, 만들어진 파일을 확인합니다.",
                  ["꼭 필요한 항목은 이름과 설명 두 가지입니다", "도구 목록을 비워 두면 모든 도구를 물려받습니다"], [C2]),
 '6편_04': block6("동시에 맡길 일과 차례로 맡길 일을 구분합니다.",
                  ["서로 관계가 없는 일은 동시에 맡길 수 있습니다", "앞의 결과가 필요한 일은 차례로 맡깁니다"], [C3]),
 '6편_05': block6("차례로 맡기고, 검수 기준을 정해 둡니다.",
                  ["작성이 끝난 뒤에 검수가 이어집니다", "확인 기준은 검수 담당의 파일에 적어 둡니다"], [C4, C5]),
 '6편_06': block6("복구를 쉽게 하려면 쓰는 권한을 줄입니다.",
                  ["원본 자료는 읽기만 하는 담당이 다룹니다", "처음에는 두세 명으로 시작해 보시기를 권합니다"]),
 '6편_07': block6("막혔을 때 확인할 것과 오늘 내용 한 장 정리입니다.",
                  ["이름, 설명 범위, 도구 목록, agents 폴더를 확인합니다", "많이 만드는 것보다 역할과 순서를 정하는 것이 핵심입니다"],
                  [C1, C2, C3, C4, C5]),
}

doc = open(os.path.join(ROOT, 'script', '숏츠_설명글_2-5편.md'), encoding='utf-8').read()

def block5(k):
    n, m = k.split('_')
    h = re.search(r'^## ' + n + ' ' + m + r' — `[^`]+`', doc, re.M)
    sect = re.split(r'^## ', doc[h.end():], flags=re.M)[0]
    return re.search(r'```\n(.*?)\n```', sect, re.S).group(1).strip()

# 썸네일 장면(초). 기본 0.2초에 자막이 있거나 눈을 감은 영상만 지정
THUMB_AT = {'6편_01': 0.0, '6편_06': 0.0}
files = os.listdir(SRC)
out, md = [], ["# 숏츠 예약 업로드 초안 (AI바이브생활팁)", ""]
for i, (k, chs) in enumerate(CH.items()):
    found = [f for f in files if f.startswith(f"숏츠_{k}_") and f.endswith('.mp4')]
    assert len(found) == 1, (k, found)
    secs = [int(c[:2]) * 60 + int(c[3:5]) for c in chs]
    assert secs[0] == 0 and all(b - a >= 10 for a, b in zip(secs, secs[1:])), (k, secs)
    desc = "\n\n".join(chs) + "\n\n" + (BLOCK6[k] if k in BLOCK6 else block5(k))
    assert len(desc) <= 5000 and '<' not in desc and '>' not in desc, k
    d = START + dt.timedelta(days=i)
    out.append(dict(key=k, file=os.path.join(SRC, found[0]), title=TITLE, description=desc, tags=TAGS,
                    thumb_at=THUMB_AT.get(k, 0.2), schedule_date=d.isoformat(), schedule_date_text=f"{d:%b} {d.day}, {d.year}", schedule_time_text=TIME))
    md += [f"## {k} — {d.isoformat()} {TIME} — `{found[0]}`", "", "```", desc, "```", ""]
assert len({m['schedule_date'] for m in out}) == len(out), "하루 2개 예약 금지"
json.dump(out, open(os.path.join(ROOT, 'tools', 'browser_bg', 'shorts_meta_ai.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
open(os.path.join(ROOT, 'script', '숏츠_예약업로드_초안_AI.md'), 'w', encoding='utf-8').write("\n".join(md))
for m in out:
    print(m['key'], m['schedule_date_text'], os.path.basename(m['file']))
