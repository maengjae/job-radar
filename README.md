# Job Radar

매일 자동으로 갱신되는 백엔드·클라우드 채용 공고 대시보드입니다. 한국과 일본, 싱가포르 등 아시아 지역 공고, 그리고 원격 공고를 모읍니다.

## 동작 방식

1. GitHub Actions가 매일 07:30(KST)에 `scripts/collect.py`를 실행합니다.
2. `sources.json`에 적힌 회사들의 공개 채용 API(Greenhouse, Lever, Ashby, Workable, SmartRecruiters)에서 공고를 받습니다.
3. 직무(백엔드·클라우드/인프라·IT운영/플랫폼·AI/데이터·소프트웨어 개발)와 지역(한국·일본·싱가포르·아시아·원격)으로 거릅니다.
4. 결과를 `docs/data/`에 저장하고 커밋합니다. GitHub Pages가 `docs/`를 웹페이지로 보여줍니다.

## 바꾸는 법

- **회사 추가·삭제**: `sources.json`을 수정합니다. 수정해서 push하면 바로 다시 수집합니다. 국내·해외 모두 대기업·계열사·상장사, 또는 매출 규모가 큰 비상장사(당근·토스·Stripe·OpenAI 등)만 넣습니다. 중소기업·스타트업과 원격 공고 모음 사이트는 넣지 않습니다. 해외 회사는 이름만 들어도 아는 글로벌 대기업이나 ServiceNow·ITSM·클라우드 경력과 맞닿은 회사(ServiceNow 파트너 컨설팅·IT 서비스 기업)만 둡니다. 뺀 회사는 `sources.json`의 `_excluded`에 남아 있어, `sources`로 옮기면 다시 수집합니다.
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

### Google Drive 자동 동기화

`.github/workflows/sync-resume.yml`이 6시간마다 Google Drive의 이력서·경력기술서 PDF를 확인하고, 바뀌었을 때만 `docs/private/resume.json`을 다시 암호화해 커밋합니다(`scripts/sync_resume.py`). Drive 파일 ID는 스크립트 위쪽 `FILES`에 있습니다.

처음 한 번 설정:

1. Google Cloud 콘솔에서 프로젝트를 만들고 **Google Drive API**를 사용 설정합니다.
2. **서비스 계정**을 만들고 키(JSON)를 내려받습니다.
3. Drive에서 두 PDF를 서비스 계정 이메일(`...@...iam.gserviceaccount.com`)에 **뷰어**로 공유합니다.
4. 저장소 Settings → Secrets and variables → Actions에 `GDRIVE_SA_KEY`(JSON 내용 전체)와 `RESUME_PASSWORD`(이력서 비밀번호)를 추가합니다.
5. Actions 탭 → "이력서 동기화 (Google Drive)" → Run workflow로 한 번 실행해 확인합니다.

### Drive 파일 제자리 교체 (선택)

`.github/workflows/drive-replace.yml`을 `resume_staging_id` / `career_staging_id`(새 PDF를 올려 둔 Drive 스테이징 파일 ID)와 함께 실행하면, `scripts/drive_replace.py`가 그 내용을 **기존 두 PDF의 같은 파일 ID에 새 버전으로** 올립니다. 새 파일을 만들지 않으므로 입사지원 사이트에 연결해 둔 파일이 그대로 최신 내용을 가리키고, 대시보드는 위 동기화가 평소처럼 가져갑니다. 교체 대상은 `FILES`의 두 ID로 고정입니다. 두 PDF를 서비스 계정에 **편집자**로, 스테이징 파일(또는 그 폴더)을 **뷰어** 이상으로 공유해야 합니다. resume-tools 저장소의 `resume-drive-upload` 스킬이 실행합니다.

비밀번호를 바꿀 때는 `RESUME_PASSWORD` 시크릿을 바꾸고, Run workflow에서 "다시 암호화"를 체크해 실행합니다. Drive에서 파일을 새로 올려 ID가 바뀌면 `FILES`도 고쳐 주세요(같은 파일에 "새 버전 업로드"를 하면 ID가 그대로입니다).
