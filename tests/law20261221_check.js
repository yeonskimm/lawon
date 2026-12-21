// 2026-12-21 반영 확인 — ① 「노동감독관 집무규정」(고용노동부훈령 제623호, 2026-12-08 시행)으로 근로감독관집무규정(제517호) 교체
// (조문 77개·별표 1~4·별표 3에 노동감독관 직무집행법 조치기준 신설) ② 근로기준법 시행령 별표 1 제11장 연결 조문·개정일
// ③ 근로기준법 시행령 별표 7 개정일. 사용: node tests/law20261221_check.js index.html
const fs=require('fs');
const html=fs.readFileSync(process.argv[2]||'index.html','utf8');
const J=JSON.parse(/<script id="data" type="application\/json">([\s\S]*?)<\/script>/.exec(html)[1].replace(/<\\\//g,'</'));
const byKey={}; J.arts.forEach(e=>byKey[e.l+':'+e.no]=e);
const G=J.arts.filter(e=>e.l==='GAM');
const tab={}; J.bt.tabs.forEach(t=>tab[t.id]=t); const byRow={}; J.bt.rows.forEach(r=>byRow[r.id]=r);
const g3=J.bt.rows.filter(r=>r.tb==='GAM3'), g4=J.bt.rows.filter(r=>r.tb==='GAM4'), g2=J.bt.rows.filter(r=>r.tb==='GAM2');
const L=J.meta.laws;
let f=0; const ok=(n,c,v)=>{ if(!c)f++; console.log((c?'PASS ':'FAIL ')+n+(c||v===undefined?'':' → '+JSON.stringify(v).slice(0,300))); };

// 1. 법령 정보
ok('GAM 법령 정보: 노동감독관 집무규정·고용노동부훈령 제623호(2026-12-08 발령·시행)', L.GAM&&L.GAM.name==='노동감독관 집무규정'&&/고용노동부훈령 제623호\(2026-12-08 발령·시행\)/.test(L.GAM.ver)&&L.GAM.adm===1, L.GAM);
ok('GAM url: 노동감독관집무규정(행정규칙 링크, 공백 없음)', L.GAM.url==='노동감독관집무규정', L.GAM.url);
ok('meta.asOf 2026-12-21', J.meta.asOf==='2026-12-21', J.meta.asOf);

// 2. 조문 77개 — 제1조~제77조, 번호 중복 없음
ok('GAM 조문 77개', G.length===77, G.length);
ok('GAM 조문 번호 제1조~제77조 연속', G.every((e,i)=>e.no==='제'+(i+1)+'조'), G.slice(0,3).map(e=>e.no));
ok('GAM 조문 모두 본문 있음', G.every(e=>e.x&&e.x.trim().length>5), G.filter(e=>!e.x).map(e=>e.no));
ok('옛 조문(제78조 이상·조의2) 없음', !G.some(e=>/제(7[89]|[89]\d)조|의\d+/.test(e.no)));
ok('GAM 조문에 옛 명칭 "근로감독관" 없음', !G.some(e=>/근로감독관/.test(e.x+e.t)), G.filter(e=>/근로감독관/.test(e.x+e.t)).map(e=>e.no));
ok('옛 "내사종결" 없음(행정종결로)', !G.some(e=>/내사종결/.test(e.x)), G.filter(e=>/내사종결/.test(e.x)).map(e=>e.no));

// 3. 장·절 경로(원문)
ok('제1장 총 칙·제2장 사업장 감독ㆍ지도ㆍ예방 등·제3장 신고사건 처리·제4장 일반행정사무',
  JSON.stringify(G[0].p)==='["제1장 총 칙"]'&&JSON.stringify(G[16].p)==='["제2장 사업장 감독ㆍ지도ㆍ예방 등","제1절 사업장 감독"]'&&JSON.stringify(G[45].p)==='["제3장 신고사건 처리"]'&&JSON.stringify(G[59].p)==='["제4장 일반행정사무","제1절 법령질의의 처리"]', [G[0].p,G[16].p,G[45].p,G[59].p]);
ok('제2장에 제5절 중앙ㆍ지방의 협력 및 지원(제39조~제45조)', JSON.stringify(G[38].p)==='["제2장 사업장 감독ㆍ지도ㆍ예방 등","제5절 중앙ㆍ지방의 협력 및 지원"]'&&G[38].no==='제39조', G[38].p);
ok('제4장 제3절 취업규칙 등의 심사(제70조~제77조)', JSON.stringify(G[69].p)==='["제4장 일반행정사무","제3절 취업규칙 등의 심사"]'&&G[76].no==='제77조', G[69].p);

// 4. 원문 문구 표본
ok('제1조: 「노동감독관 직무집행법」(이하 "법"이라 한다)', /^이 훈령은 「노동감독관 직무집행법」\(이하 "법"이라 한다\)/.test(G[0].x), G[0].x.slice(0,60));
ok('제5조 ② 별표 1의 노동감독관 선서', /별표 1의 노동감독관 선서를 하여야 한다/.test(G[4].x), G[4].x.slice(-60));
ok('제46조 신고사건의 정의(진정ㆍ청원ㆍ탄원ㆍ고소ㆍ고발)', /신고사건/.test(G[45].t)&&/진정, 청원, 탄원, 고소, 고발/.test(G[45].x), G[45].t);
ok('제47조 신고사건의 접수', /신고사건이 제기되었을 때/.test(G[46].x));
ok('제28조 ① 별표 3·4 위반사항 조치기준', /별표 3 및 별표 4의 위반사항 조치기준/.test(G[27].x));

// 5. 별표 1·2 — 새 이름·내용
ok('별표 GAM1: "노동감독관 선서"·1줄·문구', tab.GAM1.t==='노동감독관 선서'&&byRow['GAM1.1'].t==='노동감독관 선서'&&/지닌 노동감독관으로서/.test(byRow['GAM1.1'].x)&&/노동감독관 ○ ○ ○/.test(byRow['GAM1.1'].x), byRow['GAM1.1'].t);
ok('별표 GAM1 근거 조문(제5조)', JSON.stringify(tab.GAM1.arts)==='[["GAM","제5조"]]', tab.GAM1.arts);
ok('별표 GAM2: "사업장 감독 시 점검 확인 주요 서류"·89줄·13섹션', tab.GAM2.t==='사업장 감독 시 점검 확인 주요 서류'&&g2.length===89&&tab.GAM2.secs.length===13, [tab.GAM2.t,g2.length]);
ok('별표 GAM2: 남녀고용평등 분야 16줄(배우자 출산전후휴가 등)', tab.GAM2.secs[7].rows.length===16, tab.GAM2.secs[7].rows.length);
ok('별표 GAM2 근거 조문(제26조)', JSON.stringify(tab.GAM2.arts)==='[["GAM","제26조"]]', tab.GAM2.arts);

// 6. 별표 3·4 — 교체 내용
ok('별표 GAM3 265줄·12섹션(공식 별표 3 PDF와 같은 줄 수, 연속 중복 2쌍 제거)', g3.length===265&&tab.GAM3.secs.length===12, [g3.length,tab.GAM3.secs.length]);
ok('별표 GAM3 같은 (법조문·위반사례) 중복 줄 없음', new Set(g3.map(r=>r.up+'|'+r.t)).size===g3.length);
ok('별표 GAM3 공식 원문의 "내사 종결"은 제7조·제4조의4제1항제1호 2줄에만 있고 붙여쓴 "내사종결" 없음', g3.filter(r=>/내사 종결/.test(JSON.stringify(r))).map(r=>r.id).join(',')==='GAM3.96,GAM3.255'&&!g3.some(r=>/내사종결/.test(JSON.stringify(r))), g3.filter(r=>/내사 종결/.test(JSON.stringify(r))).map(r=>r.id));
ok('별표 GAM4 42줄·4섹션', g4.length===42&&tab.GAM4.secs.length===4, [g4.length,tab.GAM4.secs.length]);
ok('별표 GAM3에 "노동감독관 직무집행법" 섹션 신설(3줄: 제9·10·11조)', tab.GAM3.secs[1].h==='노동감독관 직무집행법'&&tab.GAM3.secs[1].rows.length===3, tab.GAM3.secs[1]);
ok('별표 GAM3: 배우자 출산전후휴가 20일(옛 10일)', g3.some(r=>/배우자 출산전후휴가 20일 미부여/.test(r.t)), g3.filter(r=>/배우자 출산전후휴가/.test(r.t)).map(r=>r.t.slice(0,50)));
ok('별표 GAM3: 근기법 제44조의4 제1·4·5·6항 4줄', g3.filter(r=>/제44조의4/.test(r.up||'')).length===4, g3.filter(r=>/제44조의4/.test(r.up||'')).map(r=>r.up));
ok('별표 GAM3 일반조치 기준 note: 행정종결·지방공소청·「민원 처리에 관한 법률」', /행정종결/.test(tab.GAM3.note)&&!/내사종결/.test(tab.GAM3.note)&&/지방공소청/.test(tab.GAM3.note)&&/「민원 처리에 관한 법률」/.test(tab.GAM3.note));
ok('별표 GAM3·4 줄에 "근로감독관"·"내사종결" 없음', ![...g3,...g4].some(r=>/근로감독관|내사종결/.test(JSON.stringify(r))));
ok('별표 GAM3 "행정종결" 문구 7줄 이상', g3.filter(r=>/행정종결/.test(JSON.stringify(r))).length>=7, g3.filter(r=>/행정종결/.test(JSON.stringify(r))).length);
ok('별표 GAM3 별표 줄 번호 연속(GAM3.1~GAM3.265)', g3.every((r,i)=>r.id==='GAM3.'+(i+1))&&g4.every((r,i)=>r.id==='GAM4.'+(i+1)));
ok('별표 GAM3·4 al 연결이 모두 앱 조문', [...g3,...g4].every(r=>(r.al||[]).every(a=>byKey[a[0]+':'+a[1]])), [...g3,...g4].flatMap(r=>(r.al||[]).filter(a=>!byKey[a[0]+':'+a[1]]).map(a=>a.join(':'))).slice(0,5));
ok('조치기준 연결 bt.act: GK 제6조 → GAM3.1, TU 제7조 → GAM4.1', (J.bt.act['GK:제6조']||[]).includes('GAM3.1')&&(J.bt.act['TU:제7조']||[]).includes('GAM4.1'), [J.bt.act['GK:제6조'],J.bt.act['TU:제7조']]);
ok('조치기준 연결 bt.act: 앱에 없는 법(근로복지기본법 등) al 없음·LIO 제9조 → GAM3 줄', (J.bt.act['LIO:제9조']||[]).some(id=>byRow[id]&&byRow[id].tb==='GAM3'), J.bt.act['LIO:제9조']);
ok('별표 GAM3·4 근거 조문 실재', [...tab.GAM3.arts,...tab.GAM4.arts].every(a=>byKey[a[0]+':'+a[1]]), [...tab.GAM3.arts,...tab.GAM4.arts]);

// 7. 용어사전·검색
ok('syn 진정 pin: GAM 제46조·제47조', JSON.stringify(J.syn['진정'].pin)==='[["GAM","제46조"],["GAM","제47조"]]', J.syn['진정'].pin);
ok('syn 노동청에 지방관서장 추가(행정관청 → 지방관서장)', (J.syn['노동청'].add||[]).includes('지방관서장'), J.syn['노동청'].add);

// 8. 근로기준법 시행령 별표 1 제11장 · 별표 7 개정일
ok('GKD 별표 1 제11장: 제101조, 제104조, 제106조', byRow['GD1.8'].x==='제101조, 제104조, 제106조'&&JSON.stringify(byRow['GD1.8'].al)===JSON.stringify([['GK','제101조',''],['GK','제104조',''],['GK','제106조','']]), byRow['GD1.8']);
ok('GKD 별표 1 개정일: 개정 2026. 12. 7.', tab.GD1.amd==='개정 2026. 12. 7.', tab.GD1.amd);
ok('GKD 별표 7 개정일: 개정 2026. 12. 7. (줄 3개 그대로)', tab.GD7.amd==='개정 2026. 12. 7.'&&J.bt.rows.filter(r=>r.tb==='GD7').length===3, tab.GD7.amd);

console.log(f?`\n실패 ${f}건`:'\n모두 통과'); process.exit(f?1:0);
