"""
신선한 공고 데이터를 빠르게 크롤링합니다.
- 사이트: 사람인 + 잡코리아 (빠른 2곳)
- 키워드: 프로필 핵심 15개만
- 페이지당 1페이지 (속도 우선)
이후 run.py의 필터링/스코어링 + dashboard.py 템플릿 적용
"""
import os
import re
import yaml
import datetime
from typing import List
from model import JobPosting
from crawler import crawl_saramin, crawl_jobkorea
from dashboard import generate_html

# ── 신입/무관 허용
ALLOWED_EXP = ['신입', '무관', '인턴', '미기재']
CAREER_PATTERN = re.compile(r'경력\s*\d|경력직|경력자|경력\s*채용')
ALLOWED_LOC = ['서울', '경기', '인천', '판교', '분당', '성남', '미기재', '전국']
BAD_ROLES = ['개발자', '디자이너', '엔지니어', '프론트엔드', '백엔드', '퍼블리셔',
             '웹개발', '앱개발', '서버', '인프라']

FAST_KEYWORDS = [
    # 콘텐츠/SNS (1순위)
    '숏폼 PD',
    '영상 편집',
    '콘텐츠 기획',
    'SNS 마케팅',
    '유튜브 운영',
    '숏폼 콘텐츠',
    '바이럴 마케팅',
    '콘텐츠 마케팅',
    # AI/기획/PM (2순위)
    'AI 기획',
    'PM',
    '서비스 기획',
    '채용형 인턴',
    '그로스 마케팅',
    '퍼포먼스 마케팅',
    '영상 기획',
]

def is_expired(deadline: str) -> bool:
    dl = deadline.strip().lower()
    if not dl or dl in ('-', '상시', '채용시', '채용시까지', '상시채용', '수시'):
        return False
    today = datetime.date.today()
    m = re.search(r'(\d{2,4})?[/.]?(\d{1,2})[/.](\d{1,2})', dl)
    if m:
        g = m.groups()
        y = int(g[0]) if g[0] and len(g[0]) == 4 else (2000 + int(g[0]) if g[0] else today.year)
        try:
            return datetime.date(y, int(g[1]), int(g[2])) < today
        except ValueError:
            return False
    return '마감' in dl or '종료' in dl

def determine_size(p: JobPosting) -> str:
    c = p.company.lower()
    LARGE = ['삼성','lg','sk','현대','기아','롯데','cj','신세계','한화','gs','kt',
             'posco','카카오','네이버','쿠팡','배달의민족','토스','야놀자','넥슨',
             '엔씨소프트','크래프톤','신한','국민은행','하이브','sm엔터','jyp','yg']
    for k in LARGE:
        if k in c: return '대기업'
    for k in ['직방','뱅크샐러드','카카오페이','클래스101','에듀윌','쏘카','왓챠',
              '뤼튼','에이블리','무신사','마켓컬리','원티드랩','사람인','잡코리아',
              '하이퍼커넥트','콴다','현대오토에버','삼성sds','lgcns','nhn']:
        if k in c: return '중견·유니콘'
    if any(x in p.link for x in ['saramin','jobkorea','wanted','jumpit']):
        return '스타트업/중소'
    return '미확인'

def is_valid(p: JobPosting) -> bool:
    title = p.title.lower()
    req   = p.requirements.lower()
    exp   = p.experience.lower()
    loc   = p.location.lower()
    p.company_size = determine_size(p)
    if p.company_size == '미확인': return False
    if p.company in ('N/A','','n/a') or len(p.company.strip()) <= 2: return False
    if not any(a in exp for a in ALLOWED_EXP): return False
    if CAREER_PATTERN.search(title) and not any(a in title for a in ALLOWED_EXP): return False
    if not any(l in loc for l in ALLOWED_LOC): return False
    if any(b in title or b in req for b in BAD_ROLES): return False
    if is_expired(p.deadline): return False
    return True

def score(p: JobPosting) -> int:
    s = 0
    title = p.title.lower()
    req   = p.requirements.lower()
    for kw in ['숏폼','쇼츠','pd','영상 기획','콘텐츠 기획','sns 운영','유튜브 운영',
               '바이럴 마케팅','그로스 해킹','콘텐츠 마케팅','영상 편집','편집자',
               '크리에이터','게임','엔터테인먼트']:
        if kw in title: s += 8
    for kw in ['쇼츠','유튜브','sns','릴스','틱톡','바이럴','콘텐츠','영상','편집']:
        if kw in req: s += 4
    for kw in ['ai','pm','기획','콘텐츠','sns','유튜브','숏폼','영상','바이럴',
               '크리에이터','채널','그로스','퍼포먼스','마케팅','브랜드']:
        if kw in title: s += 5
        if kw in req:   s += 2
    for ex in ['백엔드','프론트엔드','개발자','엔지니어','세일즈','회계','재무']:
        if ex in title: return -100
    return s

def deduplicate(posts):
    seen_idx, seen_key = set(), set()
    out = []
    for p in posts:
        m = re.search(r'rec_idx=(\d+)', p.link)
        rid = m.group(1) if m else None
        key = re.sub(r'\s+', '', f"{p.company}|{p.title}").lower()
        if rid and rid in seen_idx: continue
        if key in seen_key: continue
        if rid: seen_idx.add(rid)
        seen_key.add(key)
        out.append(p)
    return out

def main():
    print("=" * 50)
    print("[Start] 신선한 공고 크롤링 시작 (사람인 + 잡코리아)")
    print(f"   키워드 {len(FAST_KEYWORDS)}개 × 2개 사이트")
    print("=" * 50)

    all_posts: List[JobPosting] = []
    MAX_PER_KW = 30  # 키워드당 최대 30개 (빠른 크롤링)

    for i, kw in enumerate(FAST_KEYWORDS, 1):
        print(f"[{i:02d}/{len(FAST_KEYWORDS)}] '{kw}' 크롤링 중...", end=' ', flush=True)
        try:
            sr = crawl_saramin(kw, MAX_PER_KW)
            print(f"사람인 {len(sr)}개", end=' ', flush=True)
        except Exception as e:
            sr = []
            print(f"사람인 실패({e})", end=' ', flush=True)
        try:
            jk = crawl_jobkorea(kw, MAX_PER_KW)
            print(f"잡코리아 {len(jk)}개", flush=True)
        except Exception as e:
            jk = []
            print(f"잡코리아 실패({e})", flush=True)
        all_posts.extend(sr + jk)

    print(f"\n총 수집: {len(all_posts)}개")

    # 필터링
    filtered = [p for p in all_posts if is_valid(p)]
    print(f"필터 후: {len(filtered)}개 (마감·경력직·지역 외 제거)")

    # 스코어링
    for p in filtered:
        p.score = score(p)
    filtered.sort(key=lambda x: x.score, reverse=True)

    # 중복 제거
    unique = deduplicate(filtered)
    print(f"중복 제거 후: {len(unique)}개")

    # HTML 생성
    with open('config.yaml', 'r', encoding='utf-8') as f:
        cfg = yaml.safe_load(f)

    html = generate_html(unique, FAST_KEYWORDS)
    out = os.path.abspath('index.html')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)

    print(f"\n[Done] 완료! 최종 {len(unique)}개 공고 → {out}")
    print("   브라우저에서 Ctrl+Shift+R (강제 새로고침)으로 확인하세요.")

if __name__ == '__main__':
    main()
