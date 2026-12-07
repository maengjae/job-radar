"""Google Drive의 이력서·경력기술서 PDF가 바뀌면 docs/private/resume.json 을 다시 만든다.

GitHub Actions(.github/workflows/sync-resume.yml)가 주기적으로 실행합니다.

환경 변수:
    GDRIVE_SA_KEY    Google 서비스 계정 JSON 키 (두 PDF를 이 계정에 '뷰어'로 공유해 두어야 함)
    RESUME_PASSWORD  대시보드에서 이력서를 열 때 쓰는 비밀번호
    FORCE=1          Drive 파일이 그대로여도 다시 암호화 (비밀번호를 바꾼 뒤 등)

Drive 파일의 md5Checksum을 resume.json의 "sync" 항목(평문)에 적어 두고,
값이 달라졌을 때만 새로 암호화합니다. PDF 원본은 저장소에 남기지 않습니다.
"""
import json
import os
import sys

from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from encrypt_resume import OUT, encrypt, save  # noqa: E402

# (저장할 파일명, Drive 파일 ID). 파일명에 '이력서'/'경력기술서'가 들어가야 대시보드가 구분합니다.
FILES = [
    ("맹재영_이력서.pdf", "1LOa71Z9aaDquvo2Obs-2DX2lDJ-26cSa"),
    ("맹재영_경력기술서.pdf", "1_PFnac79rMynnIeRybKzpAmf1S6JJI2W"),
]
API = "https://www.googleapis.com/drive/v3/files/"


def main():
    key, password = os.environ.get("GDRIVE_SA_KEY"), os.environ.get("RESUME_PASSWORD")
    if not key or not password:
        print("GDRIVE_SA_KEY / RESUME_PASSWORD 시크릿이 없어 건너뜁니다.")
        return 0
    creds = service_account.Credentials.from_service_account_info(
        json.loads(key), scopes=["https://www.googleapis.com/auth/drive.readonly"])
    s = AuthorizedSession(creds)

    meta = {}
    for name, fid in FILES:
        r = s.get(API + fid, params={"fields": "md5Checksum,modifiedTime", "supportsAllDrives": "true"})
        r.raise_for_status()
        meta[fid] = r.json()

    old = {}
    if OUT.exists():
        old = json.loads(OUT.read_text(encoding="utf-8")).get("sync", {}).get("files", {})
    changed = [fid for _, fid in FILES if old.get(fid, {}).get("md5") != meta[fid]["md5Checksum"]]
    if not changed and os.environ.get("FORCE") != "1":
        print("Drive 파일 변경 없음")
        return 0

    files = []
    for name, fid in FILES:
        r = s.get(API + fid, params={"alt": "media", "supportsAllDrives": "true"})
        r.raise_for_status()
        if not r.content.startswith(b"%PDF"):
            raise SystemExit(f"{name}: PDF가 아닙니다 (Google 문서라면 PDF 파일로 올려 주세요)")
        files.append((name, r.content))
        print(f"{name}: {len(r.content):,} bytes, 수정 {meta[fid]['modifiedTime']}")

    sync = {"files": {fid: {"md5": meta[fid]["md5Checksum"], "modified": meta[fid]["modifiedTime"]}
                      for _, fid in FILES}}
    save(encrypt(password, files, {"sync": sync}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
