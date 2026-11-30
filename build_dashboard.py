"""
기존 index.html에서 ALL_JOBS 데이터를 추출하여
1) 마감된 공고 제거
2) 중복 공고 제거
3) 업데이트된 dashboard.py 템플릿으로 index.html 재생성
"""
import json
import re
import os
import datetime
from model import JobPosting
from dashboard import generate_html

def extract_jobs_from_html(html_path: str):
    with open(html_path, 'r', encoding='utf-8') as f:
        content = f.read()
    match = re.search(r'const ALL_JOBS\s*=\s*(\[.*?\]);\s*\n\s*const CHART_DATA', content, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    return []

def is_expired(deadline: str) -> bool:
    """마감일이 지난 공고인지 판별"""
    dl = deadline.strip().lower()
    
    # 상시/채용시/미기재 → 유효
    if not dl or dl in ('-', '상시', '채용시', '채용시까지', '상시채용', '수시'):
        return False
    
    today = datetime.date.today()  # 2026-07-23
    
    # "~ 08/12(수)" or "~ 07/13(월)" 형식
    m = re.search(r'(\d{2,4})?[/.]?(\d{1,2})[/.](\d{1,2})', dl)
    if m:
        groups = m.groups()
        if groups[0] and len(groups[0]) == 4:
            y = int(groups[0])
        elif groups[0] and len(groups[0]) == 2:
            y = 2000 + int(groups[0])
        else:
            # 연도 없으면 올해로 추정
            y = today.year
        month = int(groups[1])
        day = int(groups[2])
        try:
            deadline_date = datetime.date(y, month, day)
            return deadline_date < today
        except ValueError:
            return False
    
    # "마감" or "종료" 텍스트 포함
    if '마감' in dl or '종료' in dl:
        return True
    
    return False

def deduplicate(jobs: list) -> list:
    """회사명+포지션명 기반 중복 제거, link의 rec_idx 기반으로도 중복 제거"""
    seen_titles = set()
    seen_rec_idx = set()
    unique = []
    
    for j in jobs:
        company = j.get('company', '').strip()
        title = j.get('title', '').strip()
        link = j.get('link', '')
        
        # saramin rec_idx 추출
        rec_match = re.search(r'rec_idx=(\d+)', link)
        rec_idx = rec_match.group(1) if rec_match else None
        
        # rec_idx가 있으면 그걸로 중복 체크
        if rec_idx:
            if rec_idx in seen_rec_idx:
                continue
            seen_rec_idx.add(rec_idx)
        
        # 회사명+제목 기반 중복 체크 (공백/특수문자 정규화)
        norm_key = re.sub(r'\s+', '', f"{company}|{title}").lower()
        if norm_key in seen_titles:
            continue
        seen_titles.add(norm_key)
        
        unique.append(j)
    
    return unique

def main():
    html_path = os.path.abspath('index.html')
    
    if not os.path.exists(html_path):
        print("[Error] index.html not found.")
        return
    
    jobs_data = extract_jobs_from_html(html_path)
    total = len(jobs_data)
    print(f"[1/3] 기존 데이터: {total}개 공고")
    
    # 마감 공고 제거
    active = [j for j in jobs_data if not is_expired(j.get('deadline', ''))]
    expired_count = total - len(active)
    print(f"[2/3] 마감 공고 {expired_count}개 제거 → {len(active)}개 남음")
    
    # 중복 제거
    unique = deduplicate(active)
    dup_count = len(active) - len(unique)
    print(f"[3/3] 중복 공고 {dup_count}개 제거 → {len(unique)}개 남음")
    
    # JobPosting 변환
    postings = []
    for j in unique:
        p = JobPosting(
            company=j.get('company', ''),
            title=j.get('title', ''),
            requirements=j.get('requirements', ''),
            deadline=j.get('deadline', ''),
            link=j.get('link', ''),
            experience=j.get('experience', '경력무관'),
            education=j.get('education', '학력무관'),
            location=j.get('location', '지역무관'),
            company_size=j.get('company_size', '미기재'),
            score=j.get('score', 0),
        )
        postings.append(p)
    
    import yaml
    with open('config.yaml', 'r', encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    
    html = generate_html(postings, cfg['keywords'])
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"\n[Done] 대시보드 갱신 완료!")
    print(f"  원본: {total}개 → 마감 제거: -{expired_count} → 중복 제거: -{dup_count} → 최종: {len(unique)}개")

if __name__ == '__main__':
    main()
