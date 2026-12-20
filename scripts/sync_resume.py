"""Google Drive의 이력서·경력기술서 PDF가 바뀌면 docs/private/resume.json 을 다시 만든다.

GitHub Actions(.github/workflows/sync-resume.yml)를 수동 실행(workflow_dispatch)할 때 돈다.
예약 실행은 없다: 이력서를 새로 올린 쪽(resume-tools의 Claude 스킬 또는 사람)이 실행한다.

환경 변수:
    GDRIVE_SA_KEY     Google 서비스 계정 JSON 키 (PDF를 이 계정에 '뷰어'로 공유해 두어야 함)
    RESUME_PASSWORD   대시보드에서 이력서를 열 때 쓰는 비밀번호
    RESUME_FILE_ID    새 이력서 PDF의 Drive 파일 ID (없으면 지난번 ID)
    CAREER_FILE_ID    새 경력기술서 PDF의 Drive 파일 ID (없으면 지난번 ID)
    FORCE=1           Drive 파일이 그대로여도 다시 암호화 (비밀번호를 바꾼 뒤 등)

쓰고 있는 파일 ID와 md5Checksum을 resume.json의 "sync" 항목(평문)에 적어 두고,
ID나 내용이 달라졌을 때만 새로 암호화합니다. PDF 원본은 저장소에 남기지 않습니다.
"""
import json
import os
import re
import sys

from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from encrypt_resume import OUT, encrypt, save  # noqa: E402

# (저장할 파일명, 처음 Drive 파일 ID, 새 ID를 받는 환경 변수).
# 파일명에 '이력서'/'경력기술서'가 들어가야 대시보드가 구분합니다.
# 처음 ID는 resume.json에 기록된 ID가 없을 때만 씁니다.
FILES = [
    ("맹재영_이력서.pdf", "1LOa71Z9aaDquvo2Obs-2DX2lDJ-26cSa", "RESUME_FILE_ID"),
    ("맹재영_경력기술서.pdf", "1_PFnac79rMynnIeRybKzpAmf1S6JJI2W", "CAREER_FILE_ID"),
]
API = "https://www.googleapis.com/drive/v3/files/"
ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,100}$")


def current_ids(old_sync):
    """파일명 → 이번에 쓸 Drive 파일 ID. 환경 변수 > resume.json의 지난 ID > 처음 ID."""
    ids = {}
    for name, first, env in FILES:
        fid = os.environ.get(env, "").strip() or old_sync.get("ids", {}).get(name) or first
        if not ID_RE.match(fid):
            raise SystemExit(f"{env}: Drive 파일 ID 형식이 아닙니다")
        ids[name] = fid
    return ids


def main():
    key, password = os.environ.get("GDRIVE_SA_KEY"), os.environ.get("RESUME_PASSWORD")
    if not key or not password:
        print("GDRIVE_SA_KEY / RESUME_PASSWORD 시크릿이 없어 건너뜁니다.")
        return 0
    creds = service_account.Credentials.from_service_account_info(
        json.loads(key), scopes=["https://www.googleapis.com/auth/drive.readonly"])
    s = AuthorizedSession(creds)

    old_sync = {}
    if OUT.exists():
        old_sync = json.loads(OUT.read_text(encoding="utf-8")).get("sync", {})
    ids = current_ids(old_sync)

    meta = {}
    for name, fid in ids.items():
        r = s.get(API + fid, params={"fields": "name,mimeType,md5Checksum,modifiedTime",
                                     "supportsAllDrives": "true"})
        if r.status_code == 404:
            raise SystemExit(f"{name}: 파일 {fid}을 찾을 수 없습니다 (서비스 계정에 '뷰어'로 공유했는지 확인)")
        r.raise_for_status()
        meta[fid] = r.json()
        print(f"{name}: Drive '{meta[fid]['name']}' ({fid}), 수정 {meta[fid]['modifiedTime']}")

    old = old_sync.get("files", {})
    changed = [fid for fid in ids.values() if old.get(fid, {}).get("md5") != meta[fid].get("md5Checksum")]
    if not changed and os.environ.get("FORCE") != "1":
        print("Drive 파일 변경 없음")
        return 0

    files = []
    for name, fid in ids.items():
        r = s.get(API + fid, params={"alt": "media", "supportsAllDrives": "true"})
        r.raise_for_status()
        if not r.content.startswith(b"%PDF"):
            raise SystemExit(f"{name}: PDF가 아닙니다 (Google 문서라면 PDF 파일로 올려 주세요)")
        files.append((name, r.content))
        print(f"{name}: {len(r.content):,} bytes 암호화")

    sync = {"ids": ids,
            "files": {fid: {"md5": meta[fid]["md5Checksum"], "modified": meta[fid]["modifiedTime"]}
                      for fid in ids.values()}}
    save(encrypt(password, files, {"sync": sync}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
