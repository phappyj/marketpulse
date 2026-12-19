# 예측판 YECHEUKPAN

**시장이 매긴 확률로 읽는 경제·코인·AI 데이터 사이트**입니다. 미국 CFTC 인가 **Kalshi**와 Polymarket 등 글로벌 공개 시장의 확률을 한국어 해설과 함께 보여주고, 이슈마다 한줄 투표와 댓글로 의견을 모읍니다.
미국 금리 결정, 비트코인 가격 경로, AI 기업가치, 중동·유럽 지정학 리스크를 카드로 보여주고, 그 위에
`👍 YES 간다 / 👎 NO 꺾인다` 투표와 자유 수다방을 얹었습니다. 베팅·거래 기능은 제공하지 않습니다.

- 라이브: https://yecheukpan.kr/
- 준비 중 도메인: `yecheukpan.kr` (가비아 등록 완료 후 GitHub Pages 커스텀 도메인으로 연결 예정)
- 호스팅: GitHub Pages (정적) + Supabase (커뮤니티 DB, 서울 리전)
- 데이터 갱신: GitHub Actions가 **2시간마다** `data/markets.json` 재생성

## 화면 구성

| 탭 | 내용 |
| --- | --- |
| 실시간 예측판 | TOP 3 + 카테고리 필터 + 이슈 카드(시장 확률, 한줄 투표, 댓글) |
| 자유 수다방 | 말머리(금리·증시 / 코인 / AI·빅테크 / 자유) 게시판, 글·댓글 |
| 이슈 해설 | 숫자를 읽는 네 가지 규칙, 여론과 시장 확률의 차이, 운영 원칙, FAQ |
| 확률 리포트 | 검색 키워드형 해설 아티클 `/articles/` — 확률 비교표 · 배경 · 상반된 시각 · FAQ |

## 구조

```
index.html                 메인 (탭 4개: 오늘의 확률 / 확률 리포트 / 자유 수다방 / 이슈 해설)
about.html                 서비스 소개 · 편집 원칙
privacy.html               개인정보처리방침
terms.html                 이용약관
disclaimer.html            면책 고지
404.html                   없는 페이지 안내
assets/style.css           디자인 시스템 (다크 커뮤니티형, 모바일 우선)
assets/config.js           Supabase 프로젝트 URL · 공개(publishable) 키
assets/app.js              데이터 렌더 · 한줄 투표 · 이슈 댓글
assets/community.js        자유 수다방 (목록 · 글쓰기 · 상세 · 댓글)
assets/favicon.svg         파비콘
data/markets.json          사이트가 읽는 데이터 (자동 생성)
data/articles.json         /articles/ 확률 리포트 원본 (제목 · 비교표 · 본문 · FAQ)
articles/                  생성된 아티클 페이지 (index.html + {slug}.html, 손대지 않음)
assets/articles.css        아티클 전용 보조 스타일
db/schema.sql              Supabase 스키마 (테이블 · RLS · RPC)
scripts/fetch_markets.py   Kalshi · Polymarket 공개 API → markets.json (표준 라이브러리만 사용)
scripts/build_issue_pages.py  이슈별 SEO 페이지 · sitemap.xml 생성(아티클 URL 병합)
scripts/articles_lib.py    articles.json 로더 · sitemap 아티클 URL (공용)
scripts/build_articles.py  /articles/ 아티클 페이지 · OG 이미지 생성 (format 3종 지원)
scripts/issue_depth.py     대표 이슈·허브 정책과 심층 보강 문장(판정 기준 해설·최근 변화·FAQ)
scripts/check_internal_links.py  저장소 정적 HTML 내부 링크 404 검사(빌드 후 검증 스텝)
scripts/issue_families.py  같은 주제 묶음 + SAME_QUESTION(같은 질문·다른 출처 이슈를 대표 페이지로 합침)
articles/week-YYYY-wNN.html  하루 시황 기록 주간 묶음(하루 기록 개별 페이지는 noindex — docs/article-formats.md)
scripts/build_pages.py     문서 페이지(about/privacy/terms/disclaimer) 생성 (404.html은 직접 관리)
.github/workflows/update-markets.yml   매 2시간 자동 갱신 워크플로
```

## 커뮤니티 백엔드 (Supabase)

- 프로젝트: `yecheukpan` (리전 ap-northeast-2 서울)
- 테이블은 모두 `yp_` 접두어로 분리: `yp_posts`, `yp_comments`, `yp_votes`, `yp_reports`, `yp_banned_words`, `yp_contacts`
- **읽기**는 RLS 정책(`hidden = false and report_count < 3`)이 적용된 컬럼만 공개되고,
  `pw_hash`는 컬럼 권한에서 제외되어 공개 키로 읽을 수 없습니다.
- **쓰기**는 전부 `SECURITY DEFINER` RPC로만 허용됩니다.
  - `yp_vote`, `yp_vote_tally`, `yp_my_votes`
  - `yp_add_issue_comment`, `yp_add_post_comment`, `yp_issue_comments`, `yp_comment_counts`
  - `yp_add_post`, `yp_list_posts`, `yp_get_post`
  - `yp_delete_comment`, `yp_delete_post` (4자리 비밀번호 = bcrypt 검증)
  - `yp_report` (1인 1회, 3회 누적 시 자동 숨김)
- 서버 측 안전장치: 금칙어 검사(`yp_banned_words`), 15초 쿨다운, 1시간 30건 한도, 길이 제한
- 비밀번호는 `crypt(pw, gen_salt('bf'))` 해시로만 저장됩니다.

스키마를 다시 적용하려면 Supabase SQL Editor에서 `db/schema.sql`을 실행합니다(재실행 안전).

## 문의 접수 (/contact.html)

- 폼은 `yp_add_contact()` RPC로만 저장합니다(`db/migrations/2026-11-29-contacts.sql`).
  입력 검증(이름·이메일 형식·길이), 금칙어 검사, 도배 방지(같은 브라우저 1분 1건 / 하루 5건)가 서버에서 돌아갑니다.
- `yp_contacts` 테이블은 **공개 키로 읽을 수 없습니다**(select 정책 없음 + 권한 회수).
  접수된 문의는 Supabase 대시보드 → **Table Editor → `yp_contacts`** 에서 확인하고, `status`를 `new → read → done`으로 바꿔 처리합니다.
  ```sql
  select id, kind, status, name, email, contact, left(body, 60),
         to_char(created_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI') as at
    from public.yp_contacts order by id desc limit 20;
  ```
- 문의 유형(`kind`): `data`(데이터·해설 오류) · `privacy`(삭제·개인정보) · `bug`(사이트 오류) · `partner`(제휴·광고) · `etc`(기타)
- 운영자 개인 메일 주소는 페이지에 넣지 않습니다. 회신은 접수된 이메일로 직접 보내면 됩니다.

## 데이터 만들기

```bash
python3 scripts/fetch_markets.py            # data/markets.json 갱신
python3 scripts/fetch_markets.py --dry-run  # 파일을 쓰지 않고 확인
python3 scripts/build_pages.py              # 문서 페이지 재생성
python3 scripts/build_articles.py           # /articles/ 아티클 페이지 + sitemap 갱신
python3 scripts/build_articles.py --no-sitemap  # sitemap 은 건드리지 않고 페이지만
python3 scripts/build_issue_pages.py --sitemap-only  # sitemap.xml 만 다시 쓰기
```

1. `economy`, `fed`, `crypto`, `ai`, `tech`, `business`, `geopolitics`, `world`, `big-tech`,
   `finance`, `macro` 태그의 인기 이벤트에서 YES/NO 2지선다 마켓을 모읍니다(약 2,500개).
2. `scripts/fetch_markets.py`의 `WATCH` 규칙(한국어 제목 + 해설 + 관전 포인트)에 맞는 마켓을
   카테고리별로 4개씩 고릅니다.
3. 규칙에 맞는 마켓이 모자라면 거래량 기준 자동 선별로 채웁니다.
4. 새 항목이 8개 미만이면 **기존 파일을 덮어쓰지 않습니다**(API 장애 시 사이트 보호).

### 확률 리포트(아티클) 추가하기

`data/articles.json` 의 `articles` 배열에 항목을 넣고 `python3 scripts/build_articles.py` 를 돌립니다.
`slug` · `title` · `published` · `sections`(h2 + html) · `faq` · `table` · `related_keys`(markets.json 의 key)를 채우면
목록 페이지·개별 페이지·sitemap·OG 이미지가 한 번에 만들어집니다. `related_keys` 는 `markets.json` 에 실제로 있는
마켓만 링크되므로, 마켓이 사라져도 깨진 내부 링크가 남지 않습니다.

**아티클 포맷은 3종**(`format`: `flash` 속보형 · `analysis` 해설형(기본) · `guide` 심층 가이드형)이며, 상세 규칙은
[`docs/article-formats.md`](docs/article-formats.md)에 있습니다. 모든 글에 작성자·최종 수정일·JSON-LD `author`가 들어갑니다.

### 이슈 페이지 정책(대표 이슈·허브·noindex)

- `scripts/issue_depth.py` 의 `REPRESENTATIVE_PRIORITY` 에 있는 이슈(살아 있으면 최대 20개)가 **대표 이슈**로 색인되고,
  판정 기준 해설·최근 확률 변화·자주 묻는 질문·관련 아티클 역링크로 보강됩니다.
- 나머지 이슈는 `noindex,follow` 로 두고 `sitemap.xml`에서 빼며, 같은 주제의 허브 페이지(`issues/group-*.html`, 6~10개)로 묶어
  허브에서 모든 질문으로 들어갈 수 있게 합니다.
- 본문 1,500자 미만의 얇은 이슈 페이지(마감 기록 포함)는 대표가 아니면 자동으로 `noindex,follow` 처리됩니다.
- 빌드 후 `python3 scripts/check_internal_links.py` 로 내부 링크 404 0건을 확인합니다(`build_weekly.py` 가 빌드 끝에 자동 실행).

### 해설을 추가하려면

`scripts/fetch_markets.py`의 `WATCH` 리스트에 항목을 추가합니다.

```python
dict(
    key="my-issue", cat="economy", rank=5,          # cat: economy | crypto | ai | global
    q=r"정규식으로_마켓_질문_매칭",                  # 예: r"Bitcoin dip to \$60,000 by December 31"
    title="카드에 보일 한국어 제목",
    explain="이슈 배경 2~3문장",
    watch="관전 포인트 1~2문장",
),
```

## 운영 원칙 (법적·정책 안전선)

- 베팅·거래·입금·회원가입 기능 **없음**, 예측시장/베팅 사이트로 가는 **링크·제휴 코드 없음**
- 국내 정치·선거 관련 마켓은 수집 단계에서 제외 (`KOREA_BLOCK`)
- 커뮤니티: 도박·사설 토토·리딩방·텔레그램·레퍼럴·욕설은 금칙어 필터로 차단, 신고 3회 시 자동 숨김
- 모든 카드에 해설 필수, 카드마다 **출처 배지(Kalshi / Polymarket)** 표시
- Kalshi는 공개 API가 브라우저 교차 출처 요청을 허용하지 않아(Origin 헤더 → 403) 60초 실시간 조회에서 제외하고 저장값을 유지한다
- `about` / `privacy` / `terms` / `disclaimer` 페이지로 정보 제공 목적과 한계를 고지

## 로컬 미리보기

```bash
python3 -m http.server 8000
# http://localhost:8000
```

`data/markets.json`과 Supabase RPC를 `fetch`로 호출하므로 `file://`로 열면 동작하지 않습니다.
