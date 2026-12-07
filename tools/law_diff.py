#!/usr/bin/env python3
# 법ON 법령 본문 대조(신구대조 보고서) — 2026. 9. 27. 신설
# - 법제처 국가법령정보 Open API(law.go.kr, 인증키 LAW_OC)로 수록 법령의 조문·별표를 받아
#   tools/law_snapshot/<코드>.json(앱이 반영한 기준본)과 조문별로 비교하고, 바뀐 조문을 보고서로 만든다.
# - 발견·보고만 한다. 앱 데이터(index.html)는 고치지 않는다(반영은 원문 확인 후 사람이 한다).
# - 사용: python3 tools/law_diff.py diff            → 주간 대조(보고서: law_diff_report.md)
#         python3 tools/law_diff.py base all|GK,OSH → 기준본 갱신(반영을 마친 법령만). all이면 앱 대조표도 만든다
#         python3 tools/law_diff.py audit [all|GK,OSH] [--snapshot] → 앱 조문 ↔ 법제처 현행 전체 대조(2026-10-18 신설, 매월).
#             기준본은 건드리지 않는다. 의도된 차이는 tools/audit_ignore.json(법제처·앱 문구 해시가 같을 때만 제외).
#             --snapshot: 법제처 대신 기준본(law_snapshot)을 현행으로 보고 대조(인증키 없이 로컬 점검용)
# - 2026-10-21: 기준본에 편·장·절 경로(paths)·조문별 늦은 시행일(aef)·서식 목록(fms)·시행 예정판의 바뀐 조문(pend[].arts·rm)을 함께 저장.
#             앱 수록 전 새 법령은 law_versions.json에 넣고 base에 코드를 직접 적으면 받음 — Claude 작업 환경은 법제처 접속이 막혀
#             새 법령 원문을 이 기준본으로 받아 수록한다. 대조(diff·audit)는 종전처럼 arts·bts만 비교
# - 표준 라이브러리만 사용. 인증키는 어떤 파일·출력에도 남기지 않는다.
# - 2026-12-07: 통신 안정화 — 요청 timeout 30초, 재시도 5회(간격 5·15·45·90초, 429·503 등은 Retry-After 최대 60초),
#             JSON·XML이 아닌 응답(HTML 오류 페이지 등)도 재시도, 요청 사이 0.5~1초 간격, 전체 32분 한도(작업 40분 안에 보고서 작성).
#             diff는 1차에 조회 실패한 법령만 남은 시간 200초 초과 시 120~180초 쉬고 한 번 더 조회, 조회 실패 1건이라도 status=error
import datetime, difflib, email.utils, hashlib, json, os, random, re, sys, time
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SNAP = os.path.join(HERE, 'law_snapshot')
BASE = 'https://www.law.go.kr/DRF/'
KST = datetime.timezone(datetime.timedelta(hours=9))
NOW = datetime.datetime.now(KST)
TODAY = NOW.strftime('%Y%m%d')
OC = os.environ.get('LAW_OC', '').strip()
DIAG = {}


class ApiError(Exception):
    pass


def scrub(s):
    s = str(s)
    return s.replace(OC, '***') if OC else s


# ───────── 통신 ─────────
TIMEOUT = 30                  # 요청 1건 timeout(초)
WAITS = (5, 15, 45, 90)       # 재시도 간격(초) — 첫 시도 + 재시도 4회 = 최대 5회
RETRY_AFTER_MAX = 60          # 서버 Retry-After 상한(초)
GAP = (0.5, 1.0)              # 요청 사이 간격(초, 무작위)
BUDGET = 32 * 60              # 전체 통신 한도(초) — 워크플로 timeout-minutes 40 안에서 보고서까지 쓰도록
T0 = time.monotonic()
_LAST = [0.0]


class Transient(Exception):
    """재시도할 만한 응답 이상(JSON·XML 아님, 해석 실패 등)"""


def snippet(t, ctype=''):
    """오류 응답 앞부분 — HTML이면 <title>을 앞에 두고 태그·공백을 걷어 120자, 인증키는 가림"""
    m = re.search(r'<title[^>]*>(.*?)</title>', t, re.S | re.I)
    s = re.sub(r'\s+', ' ', re.sub(r'<[^>]*>', ' ', t)).strip()
    s = ((m.group(1).strip() + ' | ') if m else '') + s
    return scrub(('[%s] ' % ctype if ctype else '') + s[:120])


def decode(t, kind, ctype):
    if kind == 'JSON':
        s = t.lstrip()
        if not s.startswith('{'):
            raise Transient('JSON이 아닌 응답: ' + snippet(t, ctype))
        try:
            return json.loads(s)
        except ValueError as ex:
            raise Transient('JSON 해석 실패(%s): %s' % (ex, snippet(t, ctype)))
    try:
        return ET.fromstring(t)
    except ET.ParseError as ex:
        raise Transient('XML 해석 실패(%s): %s' % (ex, snippet(t, ctype)))


def retry_after(headers):
    v = headers.get('Retry-After') if headers is not None else None
    if not v:
        return None
    v = v.strip()
    if v.isdigit():
        return int(v)
    try:
        d = email.utils.parsedate_to_datetime(v)
        return max(0, int((d - datetime.datetime.now(datetime.timezone.utc)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def left():
    return BUDGET - (time.monotonic() - T0)


def call(endpoint, params, kind='JSON', tries=len(WAITS) + 1):
    q = dict(params, OC=OC, type=kind)
    url = BASE + endpoint + '?' + urllib.parse.urlencode(q)
    last = ''
    for i in range(tries):
        if left() <= 0:
            raise ApiError('실행 시간 한도(%d분) 초과로 조회 중단' % (BUDGET // 60) + (' — 직전 오류: ' + last if last else ''))
        gap = _LAST[0] + random.uniform(*GAP) - time.monotonic()
        if gap > 0:
            time.sleep(gap)
        hint = None
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'lawon-law-diff'})
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                    t = r.read().decode('utf-8', 'replace')
                    ctype = r.headers.get('Content-Type', '') if r.headers else ''
            finally:
                _LAST[0] = time.monotonic()
            if '검증에 실패' in t:
                raise ApiError('인증키·IP 검증 거절')
            return decode(t, kind, ctype)
        except ApiError:
            raise
        except urllib.error.HTTPError as ex:
            last = 'HTTP %d %s' % (ex.code, scrub(ex.reason))
            if ex.code < 500 and ex.code not in (408, 425, 429):   # 요청 자체가 잘못된 4xx는 다시 해도 같음
                raise ApiError(last + '(재시도 안 함)')
            hint = retry_after(ex.headers)
        except Transient as ex:
            last = str(ex)
        except Exception as ex:
            last = '%s %s' % (type(ex).__name__, scrub(ex))
        if i < tries - 1:
            w = WAITS[min(i, len(WAITS) - 1)] if hint is None else min(max(hint, 1), RETRY_AFTER_MAX)
            time.sleep(max(0, min(w, left())))
    raise ApiError('접속 실패(%d회): %s' % (tries, last))


def listify(v):
    if v is None or v == '':
        return []
    return v if isinstance(v, list) else [v]


def flat(v):
    if v is None:
        return ''
    if isinstance(v, str):
        return '' if v.startswith('<img') or v.startswith('</img') else v
    if isinstance(v, list):
        return '\n'.join(x for x in (flat(i) for i in v) if x)
    if isinstance(v, dict):
        return flat(v.get('content', ''))
    return str(v)


def nz(s):
    return ''.join(ch for ch in (s or '') if ch not in ' \u00b7\u318d\u2027\u30fb\t\n')


# ───────── 비교용 정규화 ─────────
TAG = re.compile(r'<[^<>]*>|\[[^\[\]]*(?:개정|신설|삭제|이동|종전|시행일|본조|제목|위헌|헌법|원문 확인)[^\[\]]*\]')
SUP = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789')


def norm(s):
    s = s or ''
    s = re.sub(r'\[시행일\s*:[^\]]*\]\s*제\d+조(?:의\d+)?', '', s)   # 법제처 머리 표시: [시행일 : 2021.1.26] 제16조
    s = re.sub(r'\[시행일\][\s\S]*$', '', s)                        # 앱 조문 끝의 [시행일] 안내(부칙)
    s = re.sub(r'\*\*제\d+(?:장|절|관|속)[^*]*\*\*', '', s)             # 앱 조문 끝에 붙은 장·절·속 제목
    s = TAG.sub('', s).translate(SUP)
    for a, b in (('“', '"'), ('”', '"'), ('‘', "'"), ('’', "'"), ('ㆍ', '·'), ('∙', '·'), ('•', '·'), ('〈', '<'), ('〉', '>')):
        s = s.replace(a, b)
    return re.sub(r'\s+', '', s)


def h(s):
    return hashlib.sha1(s.encode('utf-8')).hexdigest()[:12]


HEAD = re.compile(r'^\s*제\d+조(?:의\d+)?\s*(?:\((?:[^()]|\([^()]*\))*\))?\s*')
LVL = {'편': 0, '장': 1, '절': 2, '관': 3}


def art_key(no, br):
    no = str(int(no)) if str(no).isdigit() else str(no)
    br = str(br or '0').strip()
    return '제%s조' % no + ('의%d' % int(br) if br.isdigit() and int(br) else '')


def compose(u):
    out = []
    head = flat(u.get('조문내용')).strip()
    rest = HEAD.sub('', head, count=1).strip() if head else ''
    if rest:
        out.append(rest)

    def walk(node):
        if isinstance(node, list):
            for n in node:
                walk(n)
            return
        if not isinstance(node, dict):
            return
        for k in ('항내용', '호내용', '목내용'):
            if k in node:
                t = flat(node[k]).strip()
                if t:
                    out.append(t)
        for k in ('호', '목'):
            if k in node:
                walk(node[k])
    walk(u.get('항'))
    walk(u.get('호'))
    walk(u.get('목'))
    return '\n'.join(out)


def parse_law(j):
    L = j.get('법령') if isinstance(j, dict) else None
    if not isinstance(L, dict):
        raise ApiError('법령 본문 없음(응답 키: %s)' % ','.join(list(j)[:5]) if isinstance(j, dict) else '법령 본문 없음')
    arts, paths, aef, stack = {}, {}, {}, ['', '', '', '']
    for u in listify((L.get('조문') or {}).get('조문단위')):
        if isinstance(u, dict) and u.get('조문여부') == '전문':   # 2026-10-21: 편·장·절·관 제목 → 조문별 경로(새 법령 수록용 — 비교에는 쓰지 않음)
            s = re.sub(r'\s+', ' ', TAG.sub('', flat(u.get('조문내용')))).strip()
            m = re.match(r'^제\d+(?:의\d+)?\s*(편|장|절|관)', s)
            if m:
                lv = LVL[m.group(1)]
                stack[lv:] = [s] + [''] * (3 - lv)
            continue
        if not isinstance(u, dict) or u.get('조문여부') != '조문' or not str(u.get('조문번호', '')).strip():
            continue
        k = art_key(u.get('조문번호'), u.get('조문가지번호'))
        arts[k] = {'t': flat(u.get('조문제목')).strip(), 'x': compose(u)}
        paths[k] = [x for x in stack if x]
        ae = re.sub(r'\D', '', str(u.get('조문시행일자', '')))
        if len(ae) == 8 and ae > TODAY:   # 조문 단위로 시행일이 늦은 조문(분리 시행)
            aef[k] = ae
    bts, fms = {}, []
    for b in listify((L.get('별표') or {}).get('별표단위')):
        if not isinstance(b, dict):
            continue
        n, g = str(b.get('별표번호', '')).lstrip('0') or '0', str(b.get('별표가지번호', '')).lstrip('0')
        if (b.get('별표구분') or '별표') == '서식':   # 2026-10-21: 서식 목록(번호·제목·원문 파일) — 앱 '서식(앱 미수록)' 연결용, 비교에는 쓰지 않음
            fms.append({'n': n + ('의%s' % g if g else ''), 't': flat(b.get('별표제목')).strip(),
                        'pdf': str(b.get('별표서식PDF파일링크') or ''), 'hwp': str(b.get('별표서식파일링크') or '')})
            continue
        if (b.get('별표구분') or '별표') != '별표':
            continue
        k = '별표 %s' % n + ('의%s' % g if g else '')
        body = flat(b.get('별표내용'))
        bts[k] = {'t': flat(b.get('별표제목')).strip(), 'h': h(norm(body)) if body else ''}
    info = L.get('기본정보') or {}
    return {'arts': arts, 'bts': bts, 'paths': paths, 'aef': aef, 'fms': fms,
            'pno': str(info.get('공포번호', '')), 'ef': str(info.get('시행일자', ''))}


def parse_adm(root):
    arts, cur = {}, None
    for el in root.iter('조문내용'):
        for line in (el.text or '').strip().split('\n\n') if el.text else []:
            s = line.strip()
            m = re.match(r'^제(\d+)조(?:의(\d+))?\s*(?:\(((?:[^()]|\([^()]*\))*)\))?\s*', s)
            if m:
                cur = art_key(m.group(1), m.group(2))
                arts[cur] = {'t': (m.group(3) or '').strip(), 'x': s[m.end():].strip()}
            elif cur and s and not re.match(r'^제\d+(장|절|관)', s):
                arts[cur]['x'] += '\n' + s
    if not arts:   # 2026-10-18: 조문 형식이 아닌 고시(단순노무직종·자체심사업체 등 한두 문단) → 앱과 같은 '본문' 한 개
        body = '\n'.join((el.text or '').strip() for el in root.iter('조문내용') if (el.text or '').strip())
        if body:
            arts['본문'] = {'t': '', 'x': body}
    bts = {}
    for i, u in enumerate(root.iter('별표단위')):   # 2026-10-16: 고시 별표(관리비 계상기준표 등)는 내용 변경도 알림 — 키는 종전과 같은 순번(훈령 기준본 호환)
        body = (u.findtext('별표내용') or '').strip()
        bts['별표 %d' % (i + 1)] = {'t': (u.findtext('별표제목') or '').strip(), 'h': h(norm(body)) if body else ''}
    if not bts:
        for i, el in enumerate(root.iter('별표제목')):
            bts['별표 %d' % (i + 1)] = {'t': (el.text or '').strip(), 'h': ''}
    info = root.find('행정규칙기본정보')
    g = (lambda t: (info.findtext(t) or '').strip()) if info is not None else (lambda t: '')
    return {'arts': arts, 'bts': bts, 'pno': g('발령번호'), 'ef': g('시행일자')}


# ───────── 조회 ─────────
def law_versions(name):
    """→ (현행 {mst,id,pno,ef}|None, 시행예정 [{mst,id,pno,ef}])"""
    cur = None
    j = call('lawSearch.do', {'target': 'law', 'query': name, 'display': 100})
    for x in listify((j.get('LawSearch') or {}).get('law')):
        if nz(x.get('법령명한글')) == nz(name) and x.get('현행연혁코드', '현행') == '현행':
            cur = {'mst': str(x.get('법령일련번호')), 'id': str(x.get('법령ID')),
                   'pno': str(x.get('공포번호')), 'ef': str(x.get('시행일자')), 'via': 'law'}
            break
    # 시행일 기준 현행(eflaw nw=3): 분리 시행·후속 개정이 있는 법령은 이쪽이 오늘 시행 중인 조문이다
    try:
        j = call('lawSearch.do', {'target': 'eflaw', 'query': name, 'display': 100, 'nw': 3})
        rows = [x for x in listify((j.get('LawSearch') or {}).get('law'))
                if x.get('현행연혁코드') == '현행' and (nz(x.get('법령명한글')) == nz(name) or (cur and str(x.get('법령ID')) == cur['id']))
                and str(x.get('시행일자', '99999999')) <= TODAY]
        DIAG.setdefault('versions', {})[name] = {
            'law': cur and [cur['mst'], cur['pno'], cur['ef']],
            'eflaw_cur': [[str(x.get('법령일련번호')), str(x.get('공포번호')), str(x.get('시행일자'))] for x in rows][:6]}
        if rows:
            x = max(rows, key=lambda r: (str(r.get('시행일자')), str(r.get('공포일자'))))
            cur = {'mst': str(x.get('법령일련번호')), 'id': str(x.get('법령ID')),
                   'pno': str(x.get('공포번호')), 'ef': str(x.get('시행일자')), 'via': 'eflaw'}
    except ApiError as ex:
        DIAG.setdefault('versions', {})[name] = {'eflaw_cur_error': str(ex)}
    pend = []
    try:
        j = call('lawSearch.do', {'target': 'eflaw', 'query': name, 'display': 100, 'nw': 2})
        rows = listify((j.get('LawSearch') or {}).get('law'))
        DIAG.setdefault('eflaw_sample', [scrub(json.dumps(r, ensure_ascii=False))[:400] for r in rows[:3]])
        seen = set()
        for x in rows:
            if x.get('현행연혁코드') != '시행예정':
                continue
            if nz(x.get('법령명한글')) != nz(name) and not (cur and str(x.get('법령ID')) == cur['id']):
                continue
            key = (str(x.get('법령일련번호')), str(x.get('시행일자')))
            if key in seen or key[1] <= TODAY:
                continue
            seen.add(key)
            pend.append({'mst': key[0], 'id': str(x.get('법령ID')), 'pno': str(x.get('공포번호')), 'ef': key[1]})
    except ApiError as ex:
        raise ApiError('시행예정 목록 조회 실패 — ' + str(ex))
    pend.sort(key=lambda p: p['ef'])
    return cur, pend


def fetch_slice(ver, today=False):
    if today:
        try:
            j = call('lawService.do', {'target': 'eflaw', 'MST': ver['mst'], 'efYd': ver['ef']})
            parse_law(j)
            DIAG.setdefault('today_path', {})[ver['mst']] = 'eflaw MST+efYd(%s, %s)' % (ver['ef'], ver.get('via'))
        except ApiError as ex:
            DIAG.setdefault('today_path', {})[ver['mst']] = 'law MST 대체(%s)' % ex
            j = call('lawService.do', {'target': 'law', 'MST': ver['mst']})
    else:
        j = call('lawService.do', {'target': 'eflaw', 'MST': ver['mst'], 'efYd': ver['ef']})
    if 'raw_top' not in DIAG:
        L = j.get('법령', {}) if isinstance(j, dict) else {}
        us = listify((L.get('조문') or {}).get('조문단위'))
        DIAG['raw_top'] = list(j)[:10] if isinstance(j, dict) else str(type(j))
        DIAG['raw_law_keys'] = list(L)[:20]
        DIAG['raw_units'] = [scrub(json.dumps(u, ensure_ascii=False))[:1500] for u in us[:4]]
        bs = listify((L.get('별표') or {}).get('별표단위'))
        DIAG['raw_bt'] = [scrub(json.dumps({k: (v if k != '별표내용' else '(%d자)' % len(flat(v))) for k, v in b.items()}, ensure_ascii=False))[:600] for b in bs[:2]]
    p = parse_law(j)
    if not p['arts']:
        raise ApiError('조문 0건')
    return p


def adm_current(name):
    hits = []
    for q in dict.fromkeys([name, name.split('(')[0].strip()]):
        root = call('lawSearch.do', {'target': 'admrul', 'query': q, 'display': 50}, kind='XML')
        hits = list(root.iter('admrul'))
        if any(nz(x.findtext('행정규칙명')) == nz(name) for x in hits):
            break
    for x in hits:
        if nz(x.findtext('행정규칙명')) == nz(name) and (x.findtext('현행연혁구분') or '현행') == '현행':
            seq = (x.findtext('행정규칙일련번호') or '').strip()
            r = call('lawService.do', {'target': 'admrul', 'ID': seq}, kind='XML')
            if 'adm_top' not in DIAG:
                DIAG['adm_top'] = [c.tag for c in r][:15]
            p = parse_adm(r)
            if not p['arts']:
                raise ApiError('행정규칙 조문 0건')
            p['mst'] = seq
            return p
    raise ApiError('행정규칙 현행 검색 결과 없음')


# ───────── 앱 데이터 ─────────
def load_app():
    s = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    m = re.search(r'<script id="data"[^>]*>(.*?)</script>', s, re.S)
    D = json.loads(m.group(1))
    idx = {}
    for a in D['arts']:
        idx[(a['l'], a['no'])] = a
    return D['meta']['laws'], idx


def app_note(code, key, new_x, app, new_t=None):
    a = app.get((code, key))
    if not a:
        return '앱 미수록'
    tn = norm(new_t) if new_t is not None else None   # 2026-10-22(5-53): 제목도 비교 — 개정 예정 제목(chg.t) 누락을 못 잡았음
    tbad = lambda t: tn is not None and norm(t) != tn
    tags = []
    if a.get('s') or a.get('fn') or a.get('sn'):
        tags.append('벌칙·과태료 연결')
    target = norm(new_x)
    if a.get('chg') and norm(a.get('x', '')) == target:
        # 2026-10-14: 개정 예정이 있어도 앱 본문이 이미 법제처 현행과 같으면 일치로 본다
        # (근기법 제105조 — 12. 8. '삭제' 예정은 비교할 문구가 없어 늘 🔵로 나왔음)
        stg = [a['chg']] + list(a['chg'].get('nx') or [])
        tags.append('앱 조문 이미 일치 · 개정 예정(%s) 수록' % ' · '.join(c.get('date', '') for c in stg))
        if tbad(a.get('t', '')):
            tags.append('🔴 제목 다름(앱: %s)' % a.get('t', ''))
    elif a.get('chg'):
        stg = [a['chg']] + list(a['chg'].get('nx') or [])   # 2026-10-02: 여러 단계 개정(chg.nx)
        hit, tt, ht = [], a.get('t', ''), {}
        for c in stg:
            tt = c.get('t') or tt   # 단계별 제목(chg.t) — 없으면 앞 단계 제목 그대로
            if c.get('x') and norm(c['x']) == target:
                hit.append(c.get('date', '')); ht[c.get('date', '')] = tt
        tags.append('앱에 개정 예정(%s) 수록 — %s' % (' · '.join(c.get('date', '') for c in stg),
                    ('신 조문과 일치(%s 단계)' % hit[0]) if hit else '🔵 신 조문과 다름'))
        if hit and tbad(ht[hit[0]]):
            tags.append('🔵 개정 예정 제목 다름(앱: %s → 법제처: %s)' % (ht[hit[0]], new_t))
    elif a.get('fut'):
        tags.append('앱에 시행 예정 조문 수록 — ' + ('일치' if norm(a.get('x', '')) == target and not tbad(a.get('t', '')) else '🔵 다름'))
    else:
        tags.append('앱 조문 ' + ('이미 일치' if norm(a.get('x', '')) == target else '🔴 수정 필요'))
        if tbad(a.get('t', '')):
            tags.append('🔴 제목 다름(앱: %s)' % a.get('t', ''))
    return ' · '.join(tags)


# ───────── 비교·보고 ─────────
def wdiff(a, b, ctx=8, limit=1500):
    A, B = (a or '').split(), (b or '').split()
    sm = difflib.SequenceMatcher(None, A, B, autojunk=False)
    parts = []
    ops = sm.get_opcodes()
    for i, (op, a1, a2, b1, b2) in enumerate(ops):
        if op == 'equal':
            seg = A[a1:a2]
            if len(seg) > ctx * 2:
                left = ' '.join(seg[:ctx]) if i > 0 else ''
                right = ' '.join(seg[-ctx:]) if i < len(ops) - 1 else ''
                parts.append(' … '.join(x for x in (left, right) if x) if (left and right) else (left + (' …' if left else '') if not right else '… ' + right))
            else:
                parts.append(' '.join(seg))
        else:
            if a2 > a1:
                parts.append('~~' + ' '.join(A[a1:a2]) + '~~')
            if b2 > b1:
                parts.append('**' + ' '.join(B[b1:b2]) + '**')
    s = ' '.join(p for p in parts if p)
    return s if len(s) <= limit else s[:limit] + ' …(생략)'


def compare(old, new):
    ch, add, rm = [], [], []
    for k, v in new['arts'].items():
        o = old['arts'].get(k)
        if o is None:
            add.append(k)
        elif norm(o['x']) != norm(v['x']) or norm(o['t']) != norm(v['t']):
            ch.append(k)
    rm = [k for k in old['arts'] if k not in new['arts']]
    bch = []
    for k, v in new['bts'].items():
        o = old['bts'].get(k)
        if o is None:
            bch.append((k, '신설', v['t']))
        elif (o['h'] and v['h'] and o['h'] != v['h']) or norm(o['t']) != norm(v['t']):
            bch.append((k, '변경', v['t']))
    for k, o in old['bts'].items():
        if k not in new['bts']:
            bch.append((k, '삭제', o['t']))
    return ch, add, rm, bch


def sortkey(k):
    m = re.match(r'제(\d+)조(?:의(\d+))?', k)
    return (int(m.group(1)), int(m.group(2) or 0)) if m else (99999, 0)


def section(code, name, label, old, new, app):
    ch, add, rm, bch = compare(old, new)
    if not (ch or add or rm or bch):
        return ''
    L = ['### %s — %s' % (name, label),
         '- 조문: 변경 %d · 신설 %d · 삭제 %d / 별표: %d' % (len(ch), len(add), len(rm), len(bch))]
    for k in sorted(ch, key=sortkey):
        o, n = old['arts'][k], new['arts'][k]
        L += ['<details><summary>%s(%s) — %s</summary>' % (k, n['t'] or o['t'], app_note(code, k, n['x'], app, n['t'])), '']
        if norm(o['t']) != norm(n['t']):
            L.append('- 제목: ~~%s~~ → **%s**' % (o['t'], n['t']))
        L += ['- ' + wdiff(o['x'], n['x']), '', '</details>']
    for k in sorted(add, key=sortkey):
        n = new['arts'][k]
        L += ['<details><summary>%s(%s) 신설 — %s</summary>' % (k, n['t'], app_note(code, k, n['x'], app, n['t'])), '',
              '- ' + (n['x'][:800] + (' …' if len(n['x']) > 800 else '')), '', '</details>']
    for k in sorted(rm, key=sortkey):
        L.append('- %s(%s) 조문 없어짐 — %s' % (k, old['arts'][k]['t'], '앱 수록' if (code, k) in app else '앱 미수록'))
    for k, how, t in bch:
        L.append('- %s(%s) %s — 원문 파일로 대조 필요%s' % (k, t, how, ' · 🔴 관리비 계산기 요율(index.html CSR)·calc_test 확인' if code == 'CSC' and '계상기준표' in t else ''))
    return '\n'.join(L) + '\n'


def snap_path(code):
    return os.path.join(SNAP, code + '.json')


def load_snap(code):
    try:
        return json.load(open(snap_path(code), encoding='utf-8'))
    except FileNotFoundError:
        return None


def ymd(s):
    s = re.sub(r'\D', '', s or '')
    return '%s. %d. %d.' % (s[:4], int(s[4:6]), int(s[6:8])) if len(s) == 8 else '-'


def get_state(code, meta):
    """→ {'cur': slice, 'pend': [slice...]}"""
    name = meta['name']
    if meta.get('adm'):
        p = adm_current(name)
        p['mst'] = p.get('mst', '')
        return {'cur': p, 'pend': []}
    cur, pend = law_versions(name)
    if cur:
        c = fetch_slice(cur, today=True)
        c.update(mst=cur['mst'], id=cur['id'], pno=c['pno'] or cur['pno'])
    elif pend:
        first = pend.pop(0)
        c = fetch_slice(first)
        c.update(mst=first['mst'], id=first['id'], pno=first['pno'], ef=first['ef'], pending_as_cur=1)
    else:
        raise ApiError('법제처 현행·시행예정 검색 결과 없음')
    ps = []
    for v in pend:
        s = fetch_slice(v)
        s.update(mst=v['mst'], pno=v['pno'], ef=v['ef'])
        ps.append(s)
    return {'cur': c, 'pend': ps}


def whole(p):
    return h(json.dumps({k: norm(v['x']) + '|' + norm(v['t']) for k, v in sorted(p['arts'].items())}, ensure_ascii=False))


def cmd_diff(codes, metas, app):
    secs, fails, pend_new = [], [], 0
    retry, at, snaps = [], {}, {}   # 2026-12-07: 1차 조회 실패 코드(순서대로) · fails 안 위치 · 기준본

    def check(code, meta, snap):
        nonlocal pend_new
        old = snap['cur']
        st = get_state(code, meta)
        c = st['cur']
        if whole(c) != whole(old):
            acked = {p['h']: p for p in snap.get('pend', [])}
            lab = ('예정 개정 시행됨(%s) — 확인 후 기준 갱신' % ymd(acked[whole(c)]['ef'])) if whole(c) in acked else \
                  ('현행 변경(공포번호 %s, 시행 %s)' % (c.get('pno') or '-', ymd(c.get('ef'))))
            secs.append(section(code, meta['name'], lab, old, c, app))
        known = {(p['mst'], p['ef']) for p in snap.get('pend', [])}
        for p in st['pend']:
            if (p['mst'], p['ef']) in known:
                continue
            pend_new += 1
            secs.append(section(code, meta['name'], '새 시행 예정 개정(공포번호 %s, 시행 %s)' % (p['pno'] or '-', ymd(p['ef'])), old, p, app)
                        or '### %s — 새 시행 예정 개정(공포번호 %s, 시행 %s)\n- 조문 차이 없음(부칙 등만 변경으로 보임)\n' % (meta['name'], p['pno'] or '-', ymd(p['ef'])))

    for code in codes:
        meta = metas[code]
        snap = load_snap(code)
        if not snap:
            fails.append('%s: 기준본 없음 — base 실행 필요' % meta['name'])
            continue
        try:
            check(code, meta, snap)
        except ApiError as ex:
            at[code] = len(fails)
            snaps[code] = snap
            retry.append(code)
            fails.append('%s: %s' % (meta['name'], ex))
    if retry:   # 2026-12-07: 실패한 법령만 한 번 더 — 시간이 200초 넘게 남았을 때만 2~3분 쉬고 순서대로
        if left() > 200:
            time.sleep(random.uniform(120, 180))
            for code in retry:
                meta = metas[code]
                try:
                    check(code, meta, snaps[code])
                    fails[at[code]] = None
                except ApiError as ex:
                    fails[at[code]] = '%s: %s' % (meta['name'], ex)
            fails = [f for f in fails if f is not None]
        else:
            for code in retry:
                fails[at[code]] += ' (시간 부족으로 재조회 못 함)'
    secs = [s for s in secs if s]
    body = ''.join(s + '\n' for s in secs)
    if fails:
        body += '### 조회 실패\n' + ''.join('- %s\n' % f for f in fails)
    sig = h(norm(body))
    head = '법ON 법령 대조 %s — ' % NOW.strftime('%Y. %-m. %-d.')
    title = head + ('%d건 확인 필요' % len(secs) if secs else ('조회 실패 %d건' % len(fails) if fails else '변경 없음'))
    guide = ('- 🔴 수정 필요: 앱 조문을 고쳐야 함 / 🔵 다름: 앱의 개정 예정 조문과 법제처 조문이 다름\n'
             '- ~~지운 부분~~ **추가된 부분** (띄어쓰기 단위 비교)\n'
             '- 반영을 마치면 Actions → 법령 본문 대조 → Run workflow에서 mode=base, codes=해당 코드로 기준본 갱신\n\n')
    rep = '## ' + title + '\n' + (guide if secs else '') + body + '\n<!-- law-diff:%s -->\n' % sig
    open(os.path.join(ROOT, 'law_diff_report.md'), 'w', encoding='utf-8').write(rep)
    short = rep if len(rep) <= 60000 else (rep[:58000] + '\n\n</details>\n\n…(길어서 생략 — 전체는 이 실행의 Actions 요약 화면에 있음)\n<!-- law-diff:%s -->\n' % sig)
    open(os.path.join(ROOT, 'law_diff_issue.md'), 'w', encoding='utf-8').write(short)
    open(os.path.join(ROOT, 'law_diff_title.txt'), 'w', encoding='utf-8').write(title)
    alert = bool(secs or fails)
    status = 'error' if fails else 'ok'   # 2026-12-07: 1건이라도 실패하면 error(종전: 3건·절반 이상일 때만)
    out(alert=int(alert), sig=sig, status=status)
    print(rep)


def audit(code, meta, cur, app):
    """앱 조문 ↔ 법제처 현행(오늘 시행) 1회 대조"""
    mine = {k[1]: a for k, a in app.items() if k[0] == code}
    same = diff = 0
    rows, only_app = [], []
    for no, a in sorted(mine.items(), key=lambda x: sortkey(x[0])):
        if a.get('fut'):
            continue
        x = a['x']
        c = a.get('chg')
        for st in ([c] + list(c.get('nx') or [])) if c else []:   # 2026-10-02: 오늘까지 시행된 마지막 단계
            if st.get('date', '9') <= NOW.strftime('%Y-%m-%d'):
                x = st.get('x', x)
        n = cur['arts'].get(no)
        if n is None:
            only_app.append(no)
        elif norm(x) == norm(n['x']):
            same += 1
        else:
            diff += 1
            rows.append('<details><summary>%s(%s)</summary>\n\n- %s\n\n</details>' % (no, n['t'], wdiff(x, n['x'], ctx=6, limit=900)))
    only_api = [k for k in cur['arts'] if k not in mine and cur['arts'][k]['x'].strip() and not re.search(r'삭\s*제', cur['arts'][k]['x'][:20])]   # 2026-10-18: '<삭 제>'(띄어 쓴 삭제)도
    s = '### %s (%s)\n- 일치 %d · 다름 %d · 앱에만 %d · 법제처에만 %d\n' % (meta['name'], code, same, diff, len(only_app), len(only_api))
    if only_app:
        s += '- 앱에만: ' + ', '.join(only_app[:30]) + (' …' if len(only_app) > 30 else '') + '\n'
    if only_api:
        s += '- 법제처에만(앱 미수록): ' + ', '.join(sorted(only_api, key=sortkey)[:30]) + (' …' if len(only_api) > 30 else '') + '\n'
    return s + '\n'.join(rows) + '\n', (same, diff)


def pend_delta(c, p):
    """2026-10-21: 시행 예정판에서 현행과 달라지는 조문만(본문·제목·경로) — 개정 예정 수록(chg·fut)을 원문 그대로 하려고 기준본에 둠. 비교(h)는 그대로"""
    ch = {k: v for k, v in p['arts'].items()
          if k not in c['arts'] or norm(v['x']) != norm(c['arts'][k]['x']) or norm(v['t']) != norm(c['arts'][k]['t'])}
    d = {}
    if ch:
        d['arts'] = ch
        d['paths'] = {k: p.get('paths', {}).get(k, []) for k in ch}
    rm = [k for k in c['arts'] if k not in p['arts']]
    if rm:
        d['rm'] = rm
    return d


def cmd_base(codes, metas, app, do_audit):
    os.makedirs(SNAP, exist_ok=True)
    done, fails, aud, tot = [], [], [], [0, 0]
    for code in codes:
        meta = metas[code]
        try:
            st = get_state(code, meta)
        except ApiError as ex:
            fails.append('%s(%s): %s' % (meta['name'], code, ex))
            continue
        c = st['cur']
        snap = {'code': code, 'name': meta['name'], 'updated': NOW.strftime('%Y-%m-%d'),
                'cur': {k: c.get(k) for k in ('mst', 'id', 'pno', 'ef', 'arts', 'bts', 'paths', 'aef', 'fms', 'pending_as_cur') if c.get(k) is not None},
                'pend': [dict({'mst': p['mst'], 'pno': p['pno'], 'ef': p['ef'], 'h': whole(p)}, **pend_delta(c, p)) for p in st['pend']]}
        with open(snap_path(code), 'w', encoding='utf-8') as f:
            f.write(scrub(json.dumps(snap, ensure_ascii=False, indent=0, sort_keys=True)))
        done.append('%s(%s) 조문 %d · 별표 %d · 시행예정 %d' % (meta['name'], code, len(c['arts']), len(c['bts']), len(st['pend'])))
        if do_audit:
            s, (a, b) = audit(code, meta, c, app)
            aud.append(s)
            tot[0] += a
            tot[1] += b
    rep = '## 기준본 갱신 %s\n' % NOW.strftime('%Y. %-m. %-d.') + ''.join('- %s\n' % d for d in done)
    if fails:
        rep += '\n### 실패\n' + ''.join('- %s\n' % f for f in fails)
    if do_audit:
        a = ('# 앱 ↔ 법제처 현행 조문 대조 (%s)\n' % NOW.strftime('%Y. %-m. %-d.') +
             '- 비교: 띄어쓰기·개정표시(<개정 …>, [본조신설 …])·따옴표·가운뎃점 차이 무시. 시행 전 조문(fut) 제외\n'
             '- 전체: 일치 %d · 다름 %d\n\n' % tuple(tot) + '\n'.join(aud))
        open(os.path.join(SNAP, '_app_audit.md'), 'w', encoding='utf-8').write(scrub(a))
    json.dump(DIAG, open(os.path.join(SNAP, '_diag.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    open(os.path.join(ROOT, 'law_diff_report.md'), 'w', encoding='utf-8').write(rep)
    out(changed=int(bool(done)), status='error' if fails else 'ok')
    print(rep)


# ───────── 앱 ↔ 법제처 전체 대조(2026-10-18) ─────────
IGN_PATH = os.path.join(HERE, 'audit_ignore.json')


def app_text_now(a):
    """앱 조문의 오늘 기준 본문 — 시행일이 지난 개정 단계(chg·chg.nx)는 반영(audit()와 같은 규칙)"""
    x = a['x']
    c = a.get('chg')
    for st in ([c] + list(c.get('nx') or [])) if c else []:
        if st.get('date', '9') <= NOW.strftime('%Y-%m-%d'):
            x = st.get('x', x)
    return x


def app_title_now(a):
    """2026-10-22(5-53): 앱 조문의 오늘 기준 제목 — 시행일이 지난 단계의 제목 변경(chg.t) 반영"""
    t = a.get('t', '')
    c = a.get('chg')
    for st in ([c] + list(c.get('nx') or [])) if c else []:
        if st.get('date', '9') <= NOW.strftime('%Y-%m-%d') and st.get('t'):
            t = st['t']
    return t


def audit_rows(code, cur, app):
    mine = {k[1]: a for k, a in app.items() if k[0] == code}
    same, diffs, only_app = 0, [], []
    for no, a in sorted(mine.items(), key=lambda x: sortkey(x[0])):
        if a.get('fut'):
            continue
        x = app_text_now(a)
        n = cur['arts'].get(no)
        if n is None:
            only_app.append(no)
        elif norm(x) == norm(n['x']) and norm(app_title_now(a)) == norm(n.get('t', '')):
            same += 1
        else:
            diffs.append((no, n.get('t', ''), x, n['x'], app_title_now(a)))
    only_api = [k for k in cur['arts'] if k not in mine and cur['arts'][k]['x'].strip() and not re.search(r'삭\s*제', cur['arts'][k]['x'][:20])]   # 2026-10-18: '<삭 제>'(띄어 쓴 삭제)도
    return same, diffs, only_app, sorted(only_api, key=sortkey)


def load_ignore():
    try:
        L = json.load(open(IGN_PATH, encoding='utf-8'))
    except FileNotFoundError:
        return {}
    return {(e['code'], e['no']): e for e in L}


def cmd_audit(codes, metas, app, offline):
    ign = load_ignore()
    secs, fails, excl, info = [], [], [], []
    tot = [0, 0, 0]
    for code in codes:
        meta = metas[code]
        try:
            if offline:
                sn = load_snap(code)
                if not sn:
                    raise ApiError('기준본 없음')
                cur = sn['cur']
            else:
                cur = get_state(code, meta)['cur']
        except ApiError as ex:
            fails.append('%s(%s): %s' % (meta['name'], code, ex))
            continue
        same, diffs, only_app, only_api = audit_rows(code, cur, app)
        real = []
        for no, t, ax, lx, at in diffs:
            e = ign.get((code, no))
            if e and e.get('hl') == h(norm(lx)) and e.get('ha') == h(norm(ax)) and norm(at) == norm(t):
                excl.append('%s %s — %s' % (meta['name'], no, e.get('why', '')))
            else:
                real.append((no, t, ax, lx, bool(e), at))
        tot[0] += same; tot[1] += len(real); tot[2] += len(only_app)
        if real or only_app:
            s = '### %s (%s)\n' % (meta['name'], code)
            for no, t, ax, lx, was, at in real:
                tl = ('- 제목: 앱 %s → 법제처 %s\n' % (at, t)) if norm(at) != norm(t) else ''   # 2026-10-22(5-53)
                s += '<details><summary>🔴 %s(%s)%s</summary>\n\n%s%s\n\n</details>\n' % (no, t, ' — 예외 목록에 있으나 문구가 바뀜' if was else '', tl, ('- ' + wdiff(ax, lx, ctx=6, limit=900)) if norm(ax) != norm(lx) else '')
            if only_app:
                s += '- 🔴 앱에만 있는 조문(법제처 현행에 없음): ' + ', '.join(only_app) + '\n'
            secs.append(s)
        if only_api:
            info.append('%s %d개' % (meta['name'], len(only_api)))
    body = ''.join(s + '\n' for s in secs)
    if fails:
        body += '### 조회 실패\n' + ''.join('- %s\n' % f for f in fails)
    sig = h(norm(body))
    n = tot[1] + tot[2]
    title = '법ON 앱↔법제처 전체 대조 %s — ' % NOW.strftime('%Y. %-m. %-d.') + ('%d건 확인 필요' % n if n else ('조회 실패 %d건' % len(fails) if fails else '이상 없음'))
    guide = ('- 앱 조문(~~지운 부분~~)과 법제처 현행(**추가된 부분**)이 다름 — 원문 확인 후 앱을 고치거나, 의도된 차이면 tools/audit_ignore.json에 추가\n'
             '- 주간 대조(law-diff)는 법제처 변화만 보므로, 앱 수록 때부터 틀린 문구는 이 대조에서만 잡힘\n\n') if n else ''
    tail = ''
    if excl:
        tail += '\n<details><summary>의도된 차이 %d건(예외 목록)</summary>\n\n' % len(excl) + ''.join('- %s\n' % x for x in excl) + '\n</details>\n'
    if info:
        tail += '\n<details><summary>법제처에만 있는 조문(앱 미수록 — 참고)</summary>\n\n- ' + ' · '.join(info) + '\n\n</details>\n'
    src = '기준본(law_snapshot) — 로컬 점검' if offline else '법제처 현행(오늘 시행 중인 판)'
    rep_ = '## ' + title + '\n- 비교: 앱 조문(시행일 지난 개정 반영, 시행 전 조문 제외) ↔ ' + src + '. 띄어쓰기·개정 표시 등은 무시\n- 일치 %d · 확인 필요 %d · 앱에만 %d\n\n' % tuple(tot) + guide + body + tail + '\n<!-- law-audit:%s -->\n' % sig
    open(os.path.join(ROOT, 'law_audit_report.md'), 'w', encoding='utf-8').write(scrub(rep_))
    open(os.path.join(ROOT, 'law_audit_issue.md'), 'w', encoding='utf-8').write(scrub(rep_))
    open(os.path.join(ROOT, 'law_audit_title.txt'), 'w', encoding='utf-8').write(title)
    out(alert=int(bool(n or fails)), sig=sig, status='error' if fails else 'ok')
    print(rep_)
    return tot, fails


def out(**kw):
    p = os.environ.get('GITHUB_OUTPUT')
    if p:
        with open(p, 'a') as f:
            for k, v in kw.items():
                f.write('%s=%s\n' % (k, v))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'diff'
    offline = '--snapshot' in sys.argv[2:]
    args = [a for a in sys.argv[2:] if a != '--snapshot']
    arg = (args[0] if args else 'all').strip() or 'all'
    if not OC and not (mode == 'audit' and offline):
        print('LAW_OC 비밀값이 없습니다.')
        out(status='error')
        sys.exit(1)
    metas, app = load_app()
    vers = json.load(open(os.path.join(HERE, 'law_versions.json'), encoding='utf-8'))
    allc = list(metas)
    codes = allc if arg.lower() == 'all' else [c.strip().upper() for c in arg.split(',') if c.strip()]
    if mode == 'base':   # 2026-10-21: 앱 수록 전 새 법령(기준표 law_versions.json에만 있음)도 코드를 직접 적으면 원문 기준본을 받음(수록 원문용). all에는 넣지 않음
        for x in vers.get('laws', []):
            if x.get('code') in codes and x['code'] not in metas and x.get('kind') == '앱 조문':
                metas[x['code']] = {'name': x['name']}
    bad = [c for c in codes if c not in metas]
    if bad:
        print('모르는 코드:', ', '.join(bad), '/ 가능한 코드:', ', '.join(allc))
        out(status='error')
        sys.exit(1)
    if mode == 'base':
        cmd_base(codes, metas, app, do_audit=(arg.lower() == 'all'))
    elif mode == 'audit':
        cmd_audit(codes, metas, app, offline)
    else:
        cmd_diff(codes, metas, app)


if __name__ == '__main__':
    main()
