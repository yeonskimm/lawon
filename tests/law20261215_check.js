// 2026-12-15 반영 확인 — ① 노동감독관 직무집행법 시행령(대통령령 제36905호, 12-08 시행)·시행규칙(고용노동부령 제490호, 12-08 시행) 수록
// ② 산업안전보건법 시행령 제36540호(2026-07-28 공포, 2027-01-01 시행) 시행예정 표기 ③ 과태료 부과기준 별표·서식 연결
// 사용: node tests/law20261215_check.js index.html
const fs=require('fs');
const html=fs.readFileSync(process.argv[2]||'index.html','utf8');
const J=JSON.parse(/<script id="data" type="application\/json">([\s\S]*?)<\/script>/.exec(html)[1].replace(/<\\\//g,'</'));
const byKey={}; J.arts.forEach(e=>byKey[e.l+':'+e.no]=e);
const cnt=l=>J.arts.filter(e=>e.l===l).length;
const L=J.meta.laws;
let f=0; const ok=(n,c,v)=>{ if(!c)f++; console.log((c?'PASS ':'FAIL ')+n+(c||v===undefined?'':'  → '+JSON.stringify(v).slice(0,300))); };

// 1. 시행령·시행규칙 수록
ok('LIOD·LIOR 법령 정보', L.LIOD&&L.LIOR&&L.LIOD.name==='노동감독관 직무집행법 시행령'&&L.LIOR.name==='노동감독관 직무집행법 시행규칙', [L.LIOD,L.LIOR]);
ok('LIOD 표기: 대통령령 제36905호(2026-12-07 공포, 2026-12-08 시행)', /제36905호.*2026-12-08 시행/.test(L.LIOD.ver), L.LIOD.ver);
ok('LIOR 표기: 고용노동부령 제490호(2026-12-08 공포ㆍ시행)', /제490호.*2026-12-08/.test(L.LIOR.ver), L.LIOR.ver);
ok('조문 수: 시행령 21 · 시행규칙 18', cnt('LIOD')===21&&cnt('LIOR')===18, [cnt('LIOD'),cnt('LIOR')]);
ok('모든 조문에 본문·장 경로(법 제N장…)', ['LIOD','LIOR'].every(l=>J.arts.filter(e=>e.l===l).every(e=>e.x&&e.x.trim()&&/^법 제\d+장/.test((e.p||[])[0]||''))));

// 2. 모법 조문 연결
const badUp=['LIOD','LIOR'].reduce((a,l)=>a.concat(J.arts.filter(e=>e.l===l&&(e.up||[]).some(u=>!byKey[u])).map(e=>l+':'+e.no)),[]);
ok('모법(노동감독관 직무집행법) 연결이 모두 실제 조문', !badUp.length, badUp);
ok('시행령 제21조 → 법 제43조, 시행규칙 제4조 → 영 제10조', (byKey['LIOD:제21조'].up||[])[0]==='LIO:제43조'&&(byKey['LIOR:제4조'].up||[])[0]==='LIO:제9조'&&(byKey['LIOR:제4조'].rel||[]).includes('LIOD:제10조'), [byKey['LIOD:제21조'].up,byKey['LIOR:제4조'].up,byKey['LIOR:제4조'].rel]);

// 3. 원문 문구 표본
ok('시행령 제2조: 「노동감독관 직무집행법」(이하 "법"이라 한다) 제6조', /「노동감독관 직무집행법」\(이하 "법"이라 한다\) 제6조/.test(byKey['LIOD:제2조'].x));
ok('시행령 제20조: 법 제41조에 따른 권한 위임', /^법 제41조에 따라/.test(byKey['LIOD:제20조'].x));
ok('시행령 제19조: 2호·3호 항목 분리(원문 XML 붙음 보정)', / 2\. 「축산법」/.test(byKey['LIOD:제19조'].x)&&/ 3\. 「전기사업법」/.test(byKey['LIOD:제19조'].x)&&!/정보3/.test(byKey['LIOD:제19조'].x));
ok('시행규칙 제4조: 별지 제3호서식 노동감독관증', /별지 제3호서식/.test(byKey['LIOR:제4조'].x)&&/\(이하 "영"이라 한다\) 제10조/.test(byKey['LIOR:제4조'].x));
ok('시행규칙 제18조: 준용(영 제4조 → 영 제13조)', /"영 제4조"는 "영 제13조"로 본다/.test(byKey['LIOR:제18조'].x), byKey['LIOR:제18조'].x.slice(-60));

// 4. 과태료 부과기준 별표(일반기준만) + 위반 조문 금액
const tab={}; J.bt.tabs.forEach(t=>tab[t.id]=t); const rows=J.bt.rows.filter(r=>r.tb==='LD1');
ok('별표 LD1: 일반기준 5줄·일부 수록·과태료 키', !!tab.LD1&&rows.length===5&&tab.LD1.part===1&&tab.LD1.fine==='LIO'&&!!J.fineNote.LIO, [!!tab.LD1,rows.length]);
ok('별표 LD1 근거 조문(시행령 제21조·법 제43조) 실재', tab.LD1.arts.every(a=>byKey[a[0]+':'+a[1]]), tab.LD1.arts);
ok('별표 LD1: 가중 기간 5년·감경 2분의 1·규모별 90/80/70·100만원 하한', /최근 5년간/.test(rows[0].t)&&/2분의 1 범위/.test(rows[2].t)&&/100분의 90/.test(rows[3].sub||'')&&/100만원으로 부과/.test(rows[4].t));
ok('시행령 제21조 → 별표 LD1 연결', (J.bt.art['LIOD:제21조']||[]).some(x=>x.t==='LD1'));
const fn=k=>(byKey[k].fn||[]);
ok('법 제9조 과태료 1차 1,000·300·1,000만원', fn('LIO:제9조')[0].b==='제43조제1항'&&JSON.stringify(fn('LIO:제9조')[0].rows.map(r=>r.a[0]))==='[1000,300,1000]', fn('LIO:제9조')[0]);
ok('법 제10조 과태료 500·150만원', fn('LIO:제10조')[0].b==='제43조제2항제1호'&&JSON.stringify(fn('LIO:제10조')[0].rows.map(r=>r.a))==='[[500,500,500],[150,300,500]]');
ok('법 제11조 과태료 500·150·500만원', fn('LIO:제11조')[0].b==='제43조제2항제2호'&&JSON.stringify(fn('LIO:제11조')[0].rows.map(r=>r.a))==='[[500,500,500],[150,300,500],[500,500,500]]');

// 5. 시행규칙 별지 서식 15개 — 앱 미수록·원문 연결
const miss=(J.bt.miss&&J.bt.miss.LIOR)||[];
ok('시행규칙 별지 서식 15개 미수록 목록', miss.length===15&&miss.every(x=>x[3]==='f'&&/flDownload\.do/.test(x[4]||'')), miss.length);
ok('서식 1 노동감독관 기피 신청서(제2조 관련)', miss[0][0]==='1'&&/기피 신청서/.test(miss[0][1])&&/제2조/.test(miss[0][2]), miss[0]);

// 6. 산업안전보건법 시행령 제36540호 시행예정 표기
ok('SD 표기: 현행 제36905호 + 시행예정 제36540호(2027-01-01)', /제36905호/.test(L.SD.ver)&&/제36540호\(2026-07-28 공포, 2027-01-01 시행\)/.test(L.SD.ver), L.SD.ver);
ok('meta.pending 에 2027-01-01 있음(가중·시행예정 표시)', (J.meta.pending||[]).includes('2027-01-01'));

// 7. 법령집 순서·도구 파일
ok('분야 법령 순서: 직무집행법 → 시행령 → 시행규칙', html.includes("'LIO','LIOD','LIOR','JPA'"));
try{
  const M=JSON.parse(fs.readFileSync('tools/law_meta.json','utf8'));
  ok('law_meta.json: LIOR 등록(고용노동부령 제490호, 2026-12-08 시행)', M.laws.LIOR&&M.laws.LIOR.kind==='고용노동부령'&&M.laws.LIOR.no==='490'&&M.laws.LIOR.eff==='20261208', M.laws.LIOR);
  ok('law_meta.json: LIOD 등록(대통령령 제36905호)', M.laws.LIOD&&M.laws.LIOD.no==='36905'&&M.laws.LIOD.eff==='20261208', M.laws.LIOD);
}catch(e){ ok('tools/law_meta.json 읽기', false, String(e)); }
try{
  const V=JSON.parse(fs.readFileSync('tools/law_versions.json','utf8')).laws;
  ok('law_versions.json: LIOD·LIOR 감시 목록 등록', V.some(x=>x.code==='LIOD'&&x.known.includes('36905'))&&V.some(x=>x.code==='LIOR'&&x.known.includes('490')));
  ok('law_versions.json: SD 시행예정 제36540호 note', V.some(x=>x.code==='SD'&&/제36540호/.test(x.note||'')));
}catch(e){ ok('tools/law_versions.json 읽기', false, String(e)); }

console.log(f?`\n실패 ${f}건`:'\n전체 통과'); process.exit(f?1:0);
