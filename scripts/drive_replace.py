"""Drive 스테이징 PDF의 내용으로 기존 이력서·경력기술서 파일을 '제자리에서' 교체한다.

새 파일을 올리지 않고 같은 파일 ID에 새 버전을 올리므로(Drive의 "새 버전 업로드"와 같음),
입사지원 사이트에 연결해 둔 기존 파일이 그대로 최신 내용을 가리킨다.

.github/workflows/drive-replace.yml(수동 실행)에서 쓴다. 대시보드는 sync-resume.yml이 평소처럼 가져간다.

환경 변수:
    GDRIVE_SA_KEY       서비스 계정 JSON 키. 대상 두 PDF에 '편집자'로, 스테이징 파일에 '뷰어' 이상으로
                        공유되어 있어야 한다.
    RESUME_STAGING_ID   새 이력서 PDF가 담긴 Drive 파일 ID (없으면 이력서는 건너뜀)
    CAREER_STAGING_ID   새 경력기술서 PDF가 담긴 Drive 파일 ID (없으면 건너뜀)

교체 대상은 sync_resume.FILES의 두 ID로 고정이고, 입력으로 바꿀 수 없다.
"""
import hashlib
import json
import os
import re
import sys

from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sync_resume import API, FILES  # noqa: E402

UPLOAD = "https://www.googleapis.com/upload/drive/v3/files/"
TARGETS = {"RESUME_STAGING_ID": FILES[0], "CAREER_STAGING_ID": FILES[1]}
ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,100}$")


def main():
    jobs = [(env, os.environ.get(env, "").strip()) for env in TARGETS]
    jobs = [(env, sid) for env, sid in jobs if sid]
    if not jobs:
        print("교체할 스테이징 파일이 없습니다.")
        return 0
    key = os.environ.get("GDRIVE_SA_KEY")
    if not key:
        raise SystemExit("GDRIVE_SA_KEY 시크릿이 없습니다.")
    creds = service_account.Credentials.from_service_account_info(
        json.loads(key), scopes=["https://www.googleapis.com/auth/drive"])
    s = AuthorizedSession(creds)

    for env, sid in jobs:
        name, target = TARGETS[env]
        if not ID_RE.match(sid):
            raise SystemExit(f"{env}: 파일 ID 형식이 아닙니다")
        if sid == target:
            raise SystemExit(f"{env}: 스테이징 파일이 대상 파일과 같습니다")
        r = s.get(API + sid, params={"alt": "media", "supportsAllDrives": "true"})
        r.raise_for_status()
        data = r.content
        if not data.startswith(b"%PDF"):
            raise SystemExit(f"{env}: 스테이징 파일이 PDF가 아닙니다")
        md5 = hashlib.md5(data).hexdigest()

        r = s.patch(UPLOAD + target,
                    params={"uploadType": "media", "supportsAllDrives": "true",
                            "fields": "id,name,md5Checksum,size,modifiedTime"},
                    data=data, headers={"Content-Type": "application/pdf"})
        if r.status_code == 403:
            raise SystemExit(f"{name}: 서비스 계정에 편집 권한이 없습니다 (Drive에서 '편집자'로 공유해 주세요)")
        r.raise_for_status()
        meta = r.json()
        if meta.get("id") != target or meta.get("md5Checksum") != md5:
            raise SystemExit(f"{name}: 교체 후 확인 실패 {meta}")
        print(f"{name}: 같은 파일 ID({target})에 새 버전 업로드 완료, "
              f"{int(meta['size']):,} bytes, md5 {md5}, 수정 {meta['modifiedTime']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
