# Job Radar

매일 자동으로 갱신되는 백엔드·클라우드 채용 공고 대시보드입니다. 한국과 일본, 싱가포르 등 아시아 지역 공고, 그리고 원격 공고를 모읍니다.

## 동작 방식

1. GitHub Actions가 매일 07:30(KST)에 `scripts/collect.py`를 실행합니다.
2. `sources.json`에 적힌 회사들의 공개 채용 API(Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday, 국내 대기업 채용 사이트: 삼성·SK·LG·현대차·HD현대·한화·두산·CJ·KT·NAVER·카카오 등)와 사람인 Open API(ServiceNow 검색)에서 공고를 받습니다.
3. 직무(백엔드·클라우드/인프라·IT운영/플랫폼·AI/데이터·소프트웨어 개발)와 지역(한국·일본·싱가포르·아시아·원격)으로 거릅니다.
4. 결과를 `docs/data/`에 저장하고 커밋합니다. GitHub Pages가 `docs/`를 웹페이지로 보여줍니다.

## 바꾸는 법

- **회사 추가·삭제**: `sources.json`을 수정합니다. 수정해서 push하면 바로 다시 수집합니다. 국내·해외 모두 대기업·계열사·상장사, 또는 매출 규모가 큰 비상장사(당근·토스·Stripe·OpenAI 등)만 넣습니다. 중소기업·스타트업과 원격 공고 모음 사이트는 넣지 않습니다. 해외 회사는 이름만 들어도 아는 글로벌 대기업이나 ServiceNow·ITSM·클라우드 경력과 맞닿은 회사(ServiceNow 파트너 컨설팅·IT 서비스 기업)만 둡니다. 뺀 회사는 `sources.json`의 `_excluded`에 남아 있어, `sources`로 옮기면 다시 수집합니다.
- **채용 플랫폼 검색 (사람인)**: 사람인 공식 Open API에서 `servicenow`·`서비스나우`·`ITSM`으로 검색한 공고를 받습니다(회사 규모와 관계없이 남기고, 대시보드에 "사람인 경유"로 표시). [oapi.saramin.co.kr](https://oapi.saramin.co.kr)에서 access-key를 발급받아 저장소 시크릿 `SARAMIN_ACCESS_KEY`에 넣어야 동작하며, 없으면 이 출처만 건너뜁니다. 하루 500회 한도이고 재판매 등 상업적 이용은 금지입니다. 검색어는 `sources.json`의 `board`(`|`로 구분)에서 바꿉니다. 원티드·잡코리아·링크드인은 공개 API가 없거나(제휴사·공공기관 전용) 약관·robots.txt가 자동 수집을 막아 넣지 않았습니다.
- **바로가기 링크**: 자동 수집이 안 되는 회사의 채용 페이지는 `docs/data/sites.json`에서 추가·삭제합니다.
- **직접 공고 추가**: 자동 수집이 닿지 않는 공고(국내 대기업 공채 등)는 `docs/data/curated.json`에 추가합니다. `deadline`이 지나면 자동으로 빠집니다.
- **수동 실행**: Actions 탭 → "채용 공고 갱신" → Run workflow를 누릅니다.
- **직무·지역 키워드**: `scripts/collect.py` 위쪽의 `ROLE_RULES`, `REGION_RULES`를 수정합니다.

## 로컬 실행

```bash
python scripts/collect.py
python -m http.server -d docs 8000
```

## 이력서 받기 (비밀번호)

대시보드의 "내 이력서 받기"는 `docs/private/resume.json`(암호화된 이력서·경력기술서)을 비밀번호로 풀어서 내려받습니다. 복호화는 브라우저 안에서만 이뤄지고, 원본 PDF는 저장소에 올리지 않습니다(`.gitignore`에 `*.pdf`).

이력서나 비밀번호를 바꾸려면:

```bash
pip install cryptography
python scripts/encrypt_resume.py "새 비밀번호" 맹재영_이력서.pdf 맹재영_경력기술서.pdf
git add docs/private/resume.json && git commit -m "이력서 갱신" && git push
```

### Google Drive 동기화

`.github/workflows/sync-resume.yml`을 실행하면 Google Drive의 이력서·경력기술서 PDF를 받아, 바뀌었을 때만 `docs/private/resume.json`을 다시 암호화해 커밋합니다(`scripts/sync_resume.py`). 예약 실행은 없고, 새 PDF를 Drive에 올린 뒤 Run workflow에 그 파일 ID(`resume_file_id` / `career_file_id`)를 넣어 실행합니다. 비운 쪽은 지난번 파일을 그대로 씁니다. 쓰고 있는 ID는 `resume.json`의 `sync.ids`에 남습니다. resume-tools 저장소의 Claude 스킬이 업로드부터 실행까지 대신합니다.

처음 한 번 설정:

1. Google Cloud 콘솔에서 프로젝트를 만들고 **Google Drive API**를 사용 설정합니다.
2. **서비스 계정**을 만들고 키(JSON)를 내려받습니다.
3. Drive에서 PDF를 서비스 계정 이메일(`...@...iam.gserviceaccount.com`)에 **뷰어**로 공유합니다. 새로 올리는 PDF도 매번 공유해야 합니다.
4. 저장소 Settings → Secrets and variables → Actions에 `GDRIVE_SA_KEY`(JSON 내용 전체)와 `RESUME_PASSWORD`(이력서 비밀번호)를 추가합니다.
5. Actions 탭 → "이력서 동기화 (Google Drive)" → Run workflow로 한 번 실행해 확인합니다.

비밀번호를 바꿀 때는 `RESUME_PASSWORD` 시크릿을 바꾸고, Run workflow에서 "다시 암호화"를 체크해 실행합니다.
