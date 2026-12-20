"""채용 공고 수집기.

sources.json에 적힌 회사들의 공개 채용 API(Greenhouse, Lever, Ashby, Workable,
SmartRecruiters, Workday, Amazon·토스·LINE 공식 API, 국내 대기업 채용 사이트)와 사람인 공식 Open API의 ServiceNow 키워드 검색에서 공고를 받아 직무·지역으로 거른 뒤 docs/data/에 저장한다.
표준 라이브러리만 사용한다.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
KST = dt.timezone(dt.timedelta(hours=9))
UA = "job-radar/1.0 (+https://github.com/)"

# 직무 키워드: 제목에 하나라도 있으면 수집 대상
ROLE_RULES = [
    ("IT운영/플랫폼", r"servicenow|itsm|service ?now|it ?운영|시스템 ?운영|정보시스템|전산|플랫폼 ?(개발|운영|엔지니어)|platform (engineer|developer|operations)"),
    ("클라우드/인프라", r"cloud|infra|devops|solutions? architect|\bsre\b|site reliability|platform engineer|kubernetes|클라우드|인프라|데브옵스"),
    ("백엔드", r"back[- ]?end|server|\bapi\b|java|kotlin|spring|golang|\bgo\b|백엔드|서버"),
    ("AI/데이터", r"(?<![a-z])ai(?![a-z]).{0,20}(engineer|developer|개발|엔지니어)|ai ?(엔지니어|개발자)|mlops|ml ops|\bllm\b|data engineer|데이터 ?엔지니어|데이터 ?플랫폼"),
    ("소프트웨어", r"software\b.{0,40}\b(engineer|developer)|software development|product engineer|full[- ]?stack|소프트웨어|개발자|풀스택|(it|sw|s/w|시스템|서비스|프로덕트|웹|응용|애플리케이션|어플리케이션|솔루션|금융 ?it|디지털)\s*(설계/)?개발|운영/개발|개발/운영"),
]
EXCLUDE = r"security|secops|appsec|cyber|penetration|pentest|vulnerab|threat|\bsoc\b|ciso|identity and access|보안|정보보호|침해|취약점|관제|모의해킹|intern(ship)?\b|산업기능요원|전문연구요원|인턴|contract|contractor|계약직|temporary|\btemp\b|fixed[- ]term|part[- ]time|freelance|\d+[- ]?month|파견|new grad|graduate|sales|account exec|recruit|marketing|(?<!운)영업|마케팅|designer|android|\bios\b|front[- ]?end|data scientist|machine learning research|manager,|counsel|legal|assistant|project manager|program manager|product manager"
SENIOR = r"senior|\bsr\.?\b|staff|principal|lead|head of|director|manager|architect|distinguished|시니어|리드|수석"

# 지역 판별: 아시아·원격만 남긴다
REGION_RULES = [
    ("한국", r"korea|seoul|pangyo|busan|서울|판교|한국"),
    ("일본", r"japan|tokyo|osaka|fukuoka|kyoto|nagoya|日本|東京"),
    ("싱가포르", r"singapore"),
    ("아시아 기타", r"taiwan|taipei|hong kong|vietnam|ho chi minh|hanoi|thailand|bangkok|malaysia|kuala lumpur|indonesia|jakarta|philippines|manila|apac|asia"),
    ("원격", r"remote.*(anywhere|global|worldwide|emea.*apac|apac)|anywhere|worldwide"),
]


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def iso(v):
    """여러 형식의 날짜를 YYYY-MM-DD로."""
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return dt.datetime.fromtimestamp(v / 1000, dt.timezone.utc).date().isoformat()
    return str(v)[:10]


# 자체 채용 사이트를 쓰는 회사는 absolute_url이 채용 홈페이지(?gh_jid=)로 가므로, 브라우저에서 확인한 공고 전용 주소를 쓴다.
GH_JOB_URL = {
    "daangn": "https://careers.daangn.com/jobs/role/{id}/",
    "coupang": "https://job-boards.greenhouse.io/coupang/jobs/{id}",  # coupang.jobs의 해당 공고 페이지로 이동
    "stripe": "https://stripe.com/jobs/listing/x/{id}",
    "thunes": "https://job-boards.greenhouse.io/embed/job_app?for=thunes&token={id}",
}


def gh_url(board, j):
    if board in GH_JOB_URL:
        return GH_JOB_URL[board].format(id=j["id"])
    return j.get("absolute_url", "")


def from_greenhouse(board):
    d = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs")
    for j in d.get("jobs", []):
        yield {
            "jid": str(j["id"]),
            "title": j.get("title", ""),
            "location": (j.get("location") or {}).get("name", ""),
            "url": gh_url(board, j),
            "posted": iso(j.get("first_published") or j.get("updated_at")),
        }


def from_lever(board):
    d = fetch_json(f"https://api.lever.co/v0/postings/{board}?mode=json")
    for j in d:
        cat = j.get("categories") or {}
        locs = cat.get("allLocations") or [cat.get("location", "")]
        yield {
            "jid": j["id"],
            "title": j.get("text", ""),
            "location": " / ".join(x for x in locs if x),
            "url": j.get("hostedUrl", ""),
            "posted": iso(j.get("createdAt")),
            "etype": cat.get("commitment", ""),
        }


def from_ashby(board):
    d = fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{board}")
    for j in d.get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location", "")] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        yield {
            "jid": j["id"],
            "title": j.get("title", ""),
            "location": " / ".join(x for x in locs if x) + (" (Remote)" if j.get("isRemote") else ""),
            "url": j.get("jobUrl", ""),
            "posted": iso(j.get("publishedAt")),
            "etype": j.get("employmentType", ""),
        }


def from_workable(board):
    d = fetch_json(f"https://apply.workable.com/api/v1/widget/accounts/{board}")
    for j in d.get("jobs", []):
        loc = ", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x)
        if j.get("telecommuting"):
            loc += " (Remote)"
        yield {
            "jid": j.get("shortcode") or j.get("url"),
            "title": j.get("title", ""),
            "location": loc,
            "url": j.get("url") or j.get("application_url", ""),
            "posted": iso(j.get("published_on") or j.get("created_at")),
            "etype": j.get("employment_type") or j.get("type") or "",
        }


def from_smartrecruiters(board):
    board, _, country = board.partition("|")
    cq = f"&country={country}" if country else ""
    offset, total = 0, None
    while total is None or offset < min(total, 1000):
        d = fetch_json(f"https://api.smartrecruiters.com/v1/companies/{board}/postings?limit=100&offset={offset}{cq}")
        total = d.get("totalFound", 0)
        for j in d.get("content", []):
            loc = j.get("location") or {}
            yield {
                "jid": j["id"],
                "title": j.get("name", ""),
                "location": ", ".join(x for x in [loc.get("city"), loc.get("country")] if x) + (" (Remote)" if loc.get("remote") else ""),
                "url": f"https://jobs.smartrecruiters.com/{board}/{j['id']}",
                "posted": iso(j.get("releasedDate")),
                "etype": (j.get("typeOfEmployment") or {}).get("label", ""),
            }
        offset += 100
        if not d.get("content"):
            break


# ── 대기업·외국계 자체 채용 시스템 ──

def post_json(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def workday_post(url, body):
    """Workday는 요청이 몰리면 429를 돌려준다. 잠깐 쉬었다가 몇 번 다시 시도한다."""
    for wait in (5, 15, 30, None):
        try:
            d = post_json(url, body)
            time.sleep(1)  # 다음 요청까지 간격을 둔다
            return d
        except urllib.error.HTTPError as e:
            if e.code != 429 or wait is None:
                raise
            ra = e.headers.get("Retry-After", "")
            time.sleep(int(ra) if ra.isdigit() and int(ra) <= 60 else wait)


def from_workday(board):
    """board = "tenant|wdN|site|검색어" (예: nvidia|wd5|NVIDIAExternalCareerSite|Seoul)"""
    tenant, wd, site, query = (board.split("|") + ["Seoul"])[:4]
    base = f"https://{tenant}.{wd}.myworkdayjobs.com"
    offset, total = 0, None
    while total is None or offset < min(total, 400):
        d = workday_post(f"{base}/wday/cxs/{tenant}/{site}/jobs", {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": query})
        if total is None:
            total = d.get("total", 0)
        posts = d.get("jobPostings", [])
        for j in posts:
            path = j.get("externalPath", "")
            loc = j.get("locationsText", "")
            if not re.search(r"korea|seoul|서울", loc, re.I):
                loc = path.split("/")[2].replace("-", " ") if path.count("/") >= 2 else loc  # "2 Locations"이면 경로의 첫 위치 사용
            yield {
                "jid": path.rsplit("_", 1)[-1] or path,
                "title": j.get("title", ""),
                "location": loc,
                "url": f"{base}/en-US/{site}{path}",
                "posted": None,
            }
        offset += 20
        if not posts:
            break


def from_amazon(board):
    """board = 국가 코드 (예: KOR)"""
    offset, hits = 0, None
    while hits is None or offset < min(hits, 500):
        d = fetch_json(f"https://www.amazon.jobs/en/search.json?normalized_country_code%5B%5D={board}&result_limit=100&offset={offset}&sort=recent")
        if hits is None:
            hits = d.get("hits", 0)
        for j in d.get("jobs", []):
            if j.get("is_intern"):
                continue
            yield {
                "jid": str(j.get("id_icims") or j.get("id")),
                "title": j.get("title", ""),
                "company": "Amazon / AWS",
                "location": j.get("location", ""),
                "url": "https://www.amazon.jobs" + j.get("job_path", ""),
                "posted": None,
                "etype": j.get("job_schedule_type", ""),
            }
        offset += 100
        if not d.get("jobs"):
            break


def from_toss(board):
    d = fetch_json("https://api-public.toss.im/api/v3/ipd-eggnog/career/jobs")
    for j in d.get("success", []):
        meta = {m.get("name"): m.get("value") for m in j.get("metadata") or []}
        etype = str(meta.get("Employment_Type") or "")
        yield {
            "jid": str(j["id"]),
            "title": j.get("title", ""),
            "company": meta.get("포지션의 소속 자회사를 선택해 주세요.") or "토스",
            "location": (j.get("location") or {}).get("name", "") or "Seoul",
            "url": j.get("absolute_url", ""),
            "posted": iso(j.get("first_published")),
            "etype": "regular" if etype.startswith("정규직") else etype,
        }


def from_line(board):
    d = fetch_json("https://careers.linecorp.com/page-data/ko/jobs/page-data.json")
    today = dt.date.today().isoformat()
    for e in d["result"]["data"]["allStrapiJobs"]["edges"]:
        n = e["node"]
        if not n.get("publish") or not n.get("is_public"):
            continue  # 마감·비공개 공고
        if n.get("end_date") and str(n["end_date"])[:10] < today:
            continue
        cities = " / ".join(f'{c.get("name", "")} {c.get("country", "")}' for c in n.get("cities") or [])
        jid = n.get("strapiId") or n.get("id")
        yield {
            "jid": str(jid),
            "title": n.get("title", ""),
            "company": ((n.get("companies") or [{}])[0].get("name") or "LINE Plus"),
            "location": cities,
            "url": f"https://careers.linecorp.com/ko/jobs/{jid}",
            "posted": iso(n.get("start_date") or n.get("published_at")),
            "etype": ((n.get("employment_type") or [{}])[0].get("name") or ""),
        }


# ── 국내 대기업 자체 채용 사이트 (robots.txt 허용 확인) ──

def post_form(url, form):
    import urllib.parse
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(), headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def from_lg(board):
    d = post_json("https://api.careers.lg.com/rmk/search/retrieveJobNoticesList", {"lnbSearch": "", "hashTagText": "", "recDate": "POST_START_DATE", "order": "DESC", "careerList": [], "companyCodeList": [], "desireLocList": [], "jobGroupList": []})
    for j in d["data"]["jobNoticeList"]:
        if j.get("noticeStatus") not in (None, "POSTING"):
            continue
        yield {
            "jid": str(j["jobNoticeId"]),
            "title": j.get("jobNoticeName", ""),
            "company": j.get("companyName") or "LG",
            "location": (j.get("workLocationName") or "") + " Korea",
            "url": f"https://careers.lg.com/apply/detail?id={j['jobNoticeId']}",
            "posted": None,
            "deadline": (j.get("recEndDateTime") or "")[:10].replace(".", "-") or None,
        }


def from_hanwha(board):
    page = 0
    while page < 10:
        d = post_json("https://hwadm.hanwhain.com/new-backend/portal/api/rcRecruit/search-rcrt", {"langCd": "ko", "searchText": "", "sdSeqList": None, "rtNrcrtYn": "", "rtCarrYn": "", "rtIntnYn": "", "rtPermanentWorkYn": "", "rtTempWorkYn": "", "djSeqList": None, "rjSeqList": None, "page": page, "size": 100})["data"]
        for j in d.get("list", []):
            yield {
                "jid": str(j["rtSeq"]),
                "title": j.get("rtNm", ""),
                "company": j.get("sdNm") or "한화",
                "location": "Korea",
                "url": f"https://www.hanwhain.com/portal/apply/recruit/detail?rtSeq={j['rtSeq']}",
                "posted": None,
                "deadline": (j.get("rtAcptEndDttm") or "")[:10].replace(".", "-") or None,
                "etype": " ".join(t.get("rttgNm", "") for t in j.get("tagList") or []),
            }
        if not d.get("hasNext"):
            break
        page += 1


def from_sk(board):
    d = post_form("https://www.skcareers.com/Recruit/GetRecruitList", {"sort": "2", "searchText": "", "corpCode": "", "jobRole": "0", "recruitType": "", "workingType": "", "workingRegion": ""})
    for j in d.get("list", []):
        yield {
            "jid": j["noticeID"],
            "title": j.get("title", ""),
            "company": j.get("corpName") or "SK",
            "location": (j.get("workingArea") or "") + " Korea",
            "url": f"https://www.skcareers.com/Recruit/Detail/{j['noticeID']}",
            "posted": None,
            "etype": j.get("workingType", ""),
        }


def from_hyundai(board):
    d = fetch_json("https://talent.hyundai.com/api/rec/AP-HM-FO-02700?hgrCd=1&lang=ko&page=1&pageblock=200&searchFieldList=&searchOccupList=&searchPlaceList=&searchSectorList=&searchText=&jdSec=&srcOrd=")
    for j in d["data"]["list"]:
        end = j.get("applyEndDt") or ""
        yield {
            "jid": f'{j["recuYy"]}-{j["recuType"]}-{j["recuCls"]}',
            "title": j.get("recuNoticeNm", ""),
            "company": "현대자동차",
            "location": "Korea",
            "url": f'https://talent.hyundai.com/apply/applyView.hc?recuYy={j["recuYy"]}&recuType={j["recuType"]}&recuCls={j["recuCls"]}',
            "posted": None,
            "deadline": f"{end[:4]}-{end[4:6]}-{end[6:8]}" if len(end) == 8 else None,
        }


def from_cj(board):
    d = post_json("https://recruit.cj.net/recruit/ko/recruit/recruit/searchNewGonggoList.fo", {"pageVal": "1", "pageIndex": "300", "orderDesc": "1", "sch_title": "", "arrGubun": "", "arrRecBu": "", "arrRecJob": "", "arrRecArea": "", "schArea": "N"})
    for j in d.get("ds_newRecruitList", []):
        if j.get("zz_close_yn") == "Y":
            continue
        yield {
            "jid": str(j.get("zz_jo_num")),
            "title": j.get("zz_title", ""),
            "company": j.get("compnm") or "CJ",
            "location": (j.get("location_cd_nm") or "") + " Korea",
            "url": f'https://recruit.cj.net/recruit/ko/recruit/recruit/detail.fo?zz_jo_num={j.get("zz_jo_num")}',
            "posted": iso(j.get("zz_str_dt")),
        }


def from_kb(board):
    page = 1
    while page <= 10:
        d = fetch_json(f"https://careers.kbfg.com/api/career/recruites?page={page}&pageSize=50&totalCount=0&totalPageCount=-1&ord=EDDT&affcomCd=&enggTypCd=&carrTypCd=&jbClsfiCd=")
        items = d["result"].get("recruties") or []
        for j in items:
            yield {
                "jid": str(j["enggId"]),
                "title": j.get("enggTitl", ""),
                "company": j.get("affcomNm") or "KB금융",
                "location": "Korea",
                "url": j.get("enggLink") or "https://careers.kbfg.com/",
                "posted": iso(j.get("enggStdt")),
                "deadline": j.get("enggEddt"),
                "etype": j.get("enggTypNm", ""),
            }
        if len(items) < 50:
            break
        page += 1


def from_kakao(board):
    page = 1
    while page <= 20:
        d = fetch_json(f"https://careers.kakao.com/public/api/job-list?skillSet=&part=TECHNOLOGY&company=ALL&keyword=&employeeType=&page={page}")
        items = d.get("jobList") or []
        for j in items:
            if j.get("closeFlag"):
                continue
            yield {
                "jid": j["realId"],
                "title": re.sub(r"^\[공동체\]\s*", "", j.get("jobOfferTitle", "")),
                "company": j.get("companyName") or "카카오",
                "location": (j.get("locationName") or "") + " Korea",
                "url": f"https://careers.kakao.com/jobs/{j['realId']}",
                "posted": iso(j.get("regDate")),
                "etype": j.get("employeeTypeName", ""),
            }
        if not items or page >= (d.get("totalPage") or page):
            break
        page += 1


def from_kakaobank(board):
    page, pages = 1, 1
    while page <= min(pages, 20):
        d = post_json("https://recruit.kakaobank.com/api/recruits", {"pageNumber": page, "pageSize": 20})
        pages = (d.get("paging") or {}).get("totalPages") or 1
        for j in d.get("list", []):
            yield {
                "jid": str(j["recruitNoticeSn"]),
                "title": j.get("recruitNoticeName", ""),
                "company": "카카오뱅크",
                "location": "Korea",
                "url": f"https://recruit.kakaobank.com/jobs/{j['recruitNoticeSn']}",
                "posted": iso(j.get("receiveStartDatetime")),
                "deadline": (j.get("receiveEndDatetime") or "")[:10] or None,
            }
        page += 1


def from_naver(board):
    first, seen = 0, set()
    while first < 1000:
        d = fetch_json(f"https://recruit.navercorp.com/rcrt/loadJobList.do?annoId=&sw=&subJobCdArr=&sysCompanyCdArr=&empTypeCdArr=&entTypeCdArr=&workAreaCdArr=&firstIndex={first}")
        items = [j for j in d.get("list") or [] if j["annoId"] not in seen]
        if not items:
            break
        for j in items:
            seen.add(j["annoId"])
            end = j.get("endYmd") or ""
            yield {
                "jid": str(j["annoId"]),
                "title": re.sub(r"^\[[^\]]+\]\s*", "", j.get("annoSubject", "")),
                "company": j.get("sysCompanyCdNm") or "NAVER",
                "location": "Korea",
                "url": j.get("jobDetailLink") or f"https://recruit.navercorp.com/rcrt/view.do?annoId={j['annoId']}",
                "posted": None,
                "deadline": f"{end[:4]}-{end[4:6]}-{end[6:8]}" if len(end) == 8 else None,
                "etype": j.get("empTypeCdNm", ""),
            }
        first += len(items)


# ── 국내 대기업 자체 채용 사이트 2 (robots.txt 허용 확인, 2026-12) ──

def pick_title(notice, parts):
    """그룹 공채처럼 제목이 '경력사원 채용'뿐이면 직무에 맞는 모집 분야를 제목 뒤에 붙인다."""
    if classify(notice):
        return notice
    for part in parts:
        if part and classify(part):
            return f"{notice} · {part}"
    return notice


def get_text(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"} if data else {"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def strip_tags(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def from_recruiter(board):
    """마이다스 채용 솔루션을 쓰는 그룹 채용 사이트(HD현대 recruit.hd.com, KT recruit.kt.com). board = 사이트 주소."""
    if board == "recruit.hd.com":
        d = fetch_json("https://recruit.hd.com/api/v1/jobda/getRecruitNoticeList?isPost=true&LANG=KR")
    else:
        d = fetch_json(f"https://{board}/api/recruit?currentPage=1&pageSize=200&isInProgress=true&isContainsContents=false")
    today = dt.date.today().isoformat()
    for j in d.get("data") or []:
        end = (j.get("receiveEndDatetime") or "")[:10]
        if j.get("isPost") is False or j.get("isInProgress") is False or (end and end < today):
            continue
        sectors = j.get("recruitSectorList") or []
        parts = [x.get("jobDetail") or x.get("job") or re.sub(r"-[^-]*$", "", x.get("recruitSectorName", "")) for x in sectors]
        name = j.get("recruitNoticeName", "")
        company = j.get("company") or (sectors[0].get("companyName") if sectors else None) or j.get("companyCategory") or ""
        m = re.match(r"^\[([^\]]+)\]\s*", name)
        if m:
            company = company or m.group(1)
            name = name[m.end():]
        yield {
            "jid": str(j["recruitNoticeSn"]),
            "title": pick_title(name, list(dict.fromkeys(parts))),
            "company": company or None,
            "location": " / ".join(dict.fromkeys(x.get("area", "") for x in sectors if x.get("area"))) + " Korea",
            "url": j.get("recruitNoticeUrl") or f"https://{board}/",
            "posted": iso(j.get("receiveStartDatetime")),
            "deadline": end or None,
            "etype": j.get("recruitTypeName", ""),
        }


def from_doosan(board):
    """두산그룹 커리어두산(career.doosan.com). 목록 HTML 한 장에 진행 중 공고가 모두 나온다."""
    page = get_text("https://career.doosan.com/dsp/sa/RecList.jsp")
    for m in re.finditer(r"goDetail\('(\d+)'[^>]*class=\"list-tit\">(.*?)</a>", page, re.S):
        block = m.group(2)
        company = strip_tags(re.sub(r"<span.*", "", re.search(r'class="company">(.*?)</div>', block, re.S).group(1), flags=re.S)).replace("(주)", "")
        kind = strip_tags((re.search(r'class="badge-type">(.*?)</span>', block, re.S) or [None, ""])[1])
        title = strip_tags((re.search(r"<strong>(.*?)</strong>", block, re.S) or [None, ""])[1])
        period = re.findall(r"\d{4}-\d{2}-\d{2}", block)
        yield {
            "jid": m.group(1),
            "title": title,
            "company": company or "두산",
            "location": "Korea",
            "url": "https://career.doosan.com/dsp/sa/RecList.jsp",  # 상세는 POST 화면이라 목록으로 연결
            "posted": period[0] if period else None,
            "deadline": period[-1] if len(period) > 1 else None,
            "etype": kind,
            # (주)두산 디지털이노베이션(DI)은 그룹 IT 조직이라 '분야별 경력채용'도 IT운영으로 본다
            "category": "IT운영/플랫폼" if "디지털이노베이션" in company else None,
        }


def from_samsung(board):
    """삼성 커리어스(samsungcareers.com) 채용공고 목록. 모집 분야 태그로 직무를 판단한다."""
    import urllib.parse
    page, pages = 1, 1
    while page <= min(pages, 10):
        form = {"currentPageNo": page, "intNo": 0, "strVal": "", "strTxt": "", "strKey": "", "strCompany": "", "strType": "", "strOrderBy": "", "strEntity": ""}
        text = get_text("https://www.samsungcareers.com/hr/list.data", urllib.parse.urlencode(form).encode())
        mx = re.search(r'class="divCnt"[^>]*data-max="(\d+)"', text)
        pages = int(mx.group(1)) if mx else 1
        for li in re.split(r"<li>", text)[1:]:
            no = re.search(r'<a href="/#none"\s+data-value="([\d,]+)"', li)
            if not no:
                continue
            no = no.group(1).replace(",", "")
            title = strip_tags((re.search(r'class="title">(.*?)</h3>', li, re.S) or [None, ""])[1])
            tags = [strip_tags(t) for t in re.findall(r'class="flag grey">(.*?)</span>', li, re.S)]
            period = re.findall(r"\d{4}\.\d{2}\.\d{2}", li)
            yield {
                "jid": no,
                "title": pick_title(title, tags),
                "company": strip_tags((re.search(r'class="company">(.*?)</p>', li, re.S) or [None, ""])[1]) or "삼성",
                "location": "Korea",
                "url": f"https://www.samsungcareers.com/hr/?no={no}",
                "posted": period[0].replace(".", "-") if period else None,
                "deadline": period[-1].replace(".", "-") if len(period) > 1 else None,
            }
        page += 1


def from_greetinghr(board):
    """그리팅(GreetingHR) 채용 사이트. board = "사이트주소/공고목록경로" (예: career.hyundai-autoever.com/ko/apply).
    페이지에 함께 내려오는 __NEXT_DATA__의 공고 목록을 읽는다."""
    host = board.split("/")[0]
    page = get_text(f"https://{board}")
    nd = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S).group(1))
    props = nd["props"]["pageProps"]
    queries = props["dehydratedState"]["queries"]
    company = (props.get("careerBaseInfo") or {}).get("workspace", {}).get("name") or host
    openings = next(q["state"]["data"] for q in queries if q["queryKey"][0] == "openings")
    for o in openings:
        pos = (o.get("openingJobPosition") or {}).get("openingJobPositions") or [{}]
        place = pos[0].get("workspacePlace") or {}
        emp = (pos[0].get("jobPositionEmployment") or {}).get("employmentType", "")
        yield {
            "jid": str(o["openingId"]),
            "title": o.get("title", ""),
            "company": (o.get("group") or {}).get("name") or company,
            "location": (place.get("location") or place.get("place") or "") + " Korea",
            "url": f"https://{host}/ko/o/{o['openingId']}",
            "posted": iso(o.get("openDate")),
            "deadline": iso(o.get("dueDate")),
            "etype": "regular" if emp == "FULL_TIME_WORKER" else emp,
        }


# ── 공고 모음 사이트 (공개 API, 출처 표기 조건 준수: 각 공고 링크가 원 사이트로 연결됨) ──

def remote_loc(restr):
    """원격 공고의 지원 가능 지역을 위치 문자열로."""
    restr = [r for r in (restr or []) if r]
    return "Remote - " + (", ".join(restr) if restr else "Worldwide")


def from_remoteok(board):
    d = fetch_json("https://remoteok.com/api")
    for j in d:
        if not isinstance(j, dict) or "position" not in j:
            continue  # 첫 항목은 이용 약관 안내
        loc = (j.get("location") or "").strip()
        yield {
            "jid": str(j["id"]),
            "title": j.get("position", ""),
            "company": j.get("company", ""),
            "location": remote_loc([loc] if loc and loc.lower() not in ("remote", "anywhere") else []),
            "url": j.get("url", ""),
            "posted": iso(j.get("date")),
        }


def from_remotive(board):
    d = fetch_json(f"https://remotive.com/api/remote-jobs?category={board}")
    for j in d.get("jobs", []):
        loc = (j.get("candidate_required_location") or "").strip()
        yield {
            "jid": str(j["id"]),
            "title": j.get("title", ""),
            "company": j.get("company_name", ""),
            "location": remote_loc([] if loc.lower() in ("", "worldwide", "anywhere") else [loc]),
            "url": j.get("url", ""),
            "posted": iso(j.get("publication_date")),
            "etype": j.get("job_type", ""),
        }


def from_himalayas(board):
    cursor, pages = None, 0
    while pages < 10:
        d = fetch_json("https://himalayas.app/jobs/api?limit=100" + (f"&cursor={cursor}" if cursor else ""))
        for j in d.get("jobs", []):
            pub = j.get("pubDate")
            yield {
                "jid": str(j.get("guid") or j.get("applicationLink")),
                "title": j.get("title", ""),
                "company": j.get("companyName", ""),
                "location": remote_loc(j.get("locationRestrictions")),
                "url": j.get("applicationLink") or j.get("guid", ""),
                "posted": iso(pub * 1000 if isinstance(pub, (int, float)) and pub < 1e12 else pub),
                "etype": j.get("employmentType", ""),
            }
        cursor, pages = d.get("nextCursor"), pages + 1
        if not cursor or not d.get("jobs"):
            break


# ── 채용 플랫폼 키워드 검색 (공식 API만 사용) ──

SERVICENOW = r"servicenow|service ?now|서비스 ?나우|\bitsm\b"


def from_saramin(board):
    """사람인 Open API(https://oapi.saramin.co.kr) 키워드 검색. board = "검색어|검색어" (검색어마다 따로 부른다).

    access-key는 SARAMIN_ACCESS_KEY 환경 변수(Actions 시크릿)로 받는다. 하루 500회 한도라 검색어당 최대 3페이지만 본다.
    상업적 재판매 금지·출처 오인 금지 조건이 있어, 대시보드에 "사람인 경유"로 표시하고 원 공고 링크로 보낸다.
    """
    import urllib.parse
    key = os.environ.get("SARAMIN_ACCESS_KEY", "").strip()
    if not key:
        raise RuntimeError("SARAMIN_ACCESS_KEY 시크릿이 없어 건너뜀")
    seen = set()
    for kw in [k.strip() for k in board.split("|") if k.strip()]:
        for page in range(3):
            q = urllib.parse.urlencode({"access-key": key, "keywords": kw, "count": 110, "start": page, "sort": "pd"})
            d = fetch_json(f"https://oapi.saramin.co.kr/job-search?{q}")
            jobs = ((d.get("jobs") or {}).get("job")) or []
            for j in jobs:
                if j["id"] in seen or str(j.get("active", "1")) != "1":
                    continue
                seen.add(j["id"])
                pos = j.get("position") or {}
                title = html.unescape(pos.get("title", ""))
                tags = html.unescape(str(j.get("keyword") or ""))
                exp = j.get("expiration-timestamp")
                yield {
                    "jid": str(j["id"]),
                    "title": title,
                    "company": html.unescape(((j.get("company") or {}).get("detail") or {}).get("name", "")),
                    "location": html.unescape((pos.get("location") or {}).get("name", "")).replace(",", " / ") + " Korea",
                    "url": j.get("url", ""),
                    "posted": iso(int(j["posting-timestamp"]) * 1000) if str(j.get("posting-timestamp", "")).isdigit() else None,
                    "deadline": dt.datetime.fromtimestamp(int(exp), KST).date().isoformat() if str(exp or "").isdigit() else None,
                    "etype": html.unescape((pos.get("job-type") or {}).get("name", "")),
                    # 제목이나 공고 키워드에 ServiceNow·ITSM이 있으면 제목이 직무 규칙에 안 맞아도 IT운영으로 남긴다
                    "category": "IT운영/플랫폼" if re.search(SERVICENOW, f"{title} {tags}".lower()) else None,
                }
            total = int((d.get("jobs") or {}).get("total") or 0)
            if (page + 1) * 110 >= total:
                break


FETCHERS = {
    "greenhouse": from_greenhouse,
    "lever": from_lever,
    "ashby": from_ashby,
    "workable": from_workable,
    "smartrecruiters": from_smartrecruiters,
    "remoteok": from_remoteok,
    "remotive": from_remotive,
    "himalayas": from_himalayas,
    "workday": from_workday,
    "amazon": from_amazon,
    "toss": from_toss,
    "line": from_line,
    "lg": from_lg,
    "sk": from_sk,
    "hanwha": from_hanwha,
    "hyundai": from_hyundai,
    "cj": from_cj,
    "kb": from_kb,
    "kakao": from_kakao,
    "kakaobank": from_kakaobank,
    "naver": from_naver,
    "saramin": from_saramin,
    "recruiter": from_recruiter,
    "doosan": from_doosan,
    "samsung": from_samsung,
    "greetinghr": from_greetinghr,
}
AGGREGATORS = {"remoteok": "Remote OK", "remotive": "Remotive", "himalayas": "Himalayas", "saramin": "사람인"}


FOREIGN = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")  # 일본어 가나·한자(중국어 포함)


def classify(title, hint=None):
    t = title.lower()
    if re.search(EXCLUDE, t):
        return None
    if hint:
        return hint
    if FOREIGN.search(t):
        # 영어·한국어가 아닌 글자가 섞인 제목은 영어 부분만으로 직무를 판단한다.
        # 일본어로만 된 공고(예: バックエンドエンジニア)는 여기서 빠진다.
        t = FOREIGN.sub(" ", t)
        # 영어 부분에 직무명이 있어야 남긴다 (예: "テクニカル プロジェクト マネージャー・City Infrastructure"는 제외)
        if not re.search(r"engineer|developer|\bsre\b", t):
            return None
    for name, pat in ROLE_RULES:
        if re.search(pat, t):
            return name
    return None


def is_permanent(etype):
    """채용 시스템이 알려준 고용 형태가 계약직·인턴·파트타임이면 제외. 정보가 없으면 제목 필터에 맡긴다."""
    e = str(etype or "").lower().replace("-", "").replace("_", "").replace(" ", "")
    if "\uc815\uaddc\uc9c1" in e:  # 정규직 (예: 사람인의 "정규직,계약직")
        return True
    bad = ("contract", "temp", "fixed", "intern", "parttime", "freelance", "seasonal",
           "\u5951\u7d04", "\u6d3e\u9063", "\u30a4\u30f3\u30bf\u30fc\u30f3", "\u30a2\u30eb\u30d0\u30a4\u30c8",  # 契約, 派遣, インターン, アルバイト
           "\uacc4\uc57d", "\uc778\ud134", "\ud30c\uacac")  # 계약, 인턴, 파견
    return not any(b in e for b in bad)


def clean_title(title):
    """영어·일본어 병기 제목에서 일본어 부분을 지워 영어만 남긴다."""
    if not FOREIGN.search(title):
        return title.strip()
    t = re.sub(r"[　-〿぀-ヿ㐀-䶿一-鿿！-ﾟ・（）【】]+", " ", title)
    t = re.sub(r"\s*/\s*(?=[,/)\-]|$)|(?<=^)\s*/\s*|\(\s*\)", "", t)
    t = re.sub(r"\s*/\s*,", ",", t)
    return re.sub(r"\s{2,}", " ", t).strip(" /,-")


def region_of(location):
    loc = location.lower()
    for name, pat in REGION_RULES:
        if re.search(pat, loc):
            return name
    return None


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def main():
    now = dt.datetime.now(KST)
    today = now.date().isoformat()
    cfg = load(ROOT / "sources.json", {"sources": []})
    prev = {j["id"]: j for j in load(DATA / "jobs.json", {"jobs": []}).get("jobs", [])}

    jobs, status = {}, []
    for src in cfg["sources"]:
        name = f'{src["company"]} ({src["ats"]}:{src["board"]})'
        entry = {"company": src["company"], "ats": src["ats"], "board": src["board"], "total": 0, "kept": 0}
        try:
            raw = list(FETCHERS[src["ats"]](src["board"]))
            entry["total"] = len(raw)
            for r in raw:
                if not is_permanent(r.get("etype", "")):
                    continue
                if r.get("deadline") and re.match(r"\d{4}-\d{2}-\d{2}$", str(r["deadline"])) and r["deadline"] < today:
                    continue  # 마감 지난 공고
                cat = classify(r["title"], r.get("category"))
                reg = region_of(r["location"])
                if not cat or not reg:
                    continue
                jid = f'{src["ats"]}:{src["board"]}:{r["jid"]}'
                jobs[jid] = {
                    "id": jid,
                    "company": (r.get("company") or src["company"]).strip(),
                    "title": clean_title(r["title"]),
                    "category": cat,
                    "senior": bool(re.search(SENIOR, r["title"].lower())),
                    "location": r["location"],
                    "region": reg,
                    "url": r["url"],
                    "posted": r["posted"],
                    "firstSeen": prev.get(jid, {}).get("firstSeen", today),
                    "source": AGGREGATORS.get(src["ats"], src["ats"]),
                    "foreign": bool(src.get("foreign")),
                    "deadline": r.get("deadline"),
                }
                entry["kept"] += 1
            entry["ok"] = True
        except urllib.error.HTTPError as e:
            entry.update(ok=False, error=f"HTTP {e.code}")
        except Exception as e:  # noqa: BLE001 — 출처 하나가 실패해도 나머지는 계속
            entry.update(ok=False, error=f"{type(e).__name__}: {e}"[:200])
        status.append(entry)
        print(f'{"OK " if entry.get("ok") else "ERR"} {name}: {entry["kept"]}/{entry["total"]} {entry.get("error", "")}', flush=True)

    # 직접 추가한 공고(마감 전이고 자동 수집과 겹치지 않는 것만)
    seen_urls = {j["url"].rstrip("/") for j in jobs.values()}
    for c in load(DATA / "curated.json", {"jobs": []}).get("jobs", []):
        dl = c.get("deadline", "상시")
        if re.match(r"\d{4}-\d{2}-\d{2}$", dl) and dl < today:
            continue
        if c.get("url", "").rstrip("/") in seen_urls:
            continue
        cid = "curated:" + c["id"]
        jobs[cid] = {**c, "id": cid, "source": "직접 추가", "firstSeen": prev.get(cid, {}).get("firstSeen", c.get("foundAt", today))}

    out = sorted(jobs.values(), key=lambda j: (j["firstSeen"], j.get("posted") or ""), reverse=True)
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "jobs.json").write_text(json.dumps({"updatedAt": now.isoformat(timespec="minutes"), "jobs": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / "status.json").write_text(json.dumps({"updatedAt": now.isoformat(timespec="minutes"), "sources": status}, ensure_ascii=False, indent=1), encoding="utf-8")

    hist = load(DATA / "history.json", [])
    hist = [h for h in hist if h["date"] != today]
    counts = {}
    for j in out:
        counts[j["region"]] = counts.get(j["region"], 0) + 1
    hist.append({"date": today, "total": len(out), "new": sum(j["firstSeen"] == today for j in out), "byRegion": counts})
    (DATA / "history.json").write_text(json.dumps(hist[-120:], ensure_ascii=False, indent=1), encoding="utf-8")

    ok = sum(s.get("ok", False) for s in status)
    print(f"\n{len(out)} jobs kept, {ok}/{len(status)} sources OK")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
