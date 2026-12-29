// 법ON 문서형 별표 문단·조문 본문의 번호/한글 항목 렌더링 검사
// 점(.) 뒤 공백이 없는 번호 항목(예: '1.안전…', '가.「국가…')도 항목으로 그리고,
// 소수점(3.5)·날짜(2026. 12. 22.)·개정 표기(2018. 10. 5. 개정)는 항목으로 오인하지 않는다.
// 실행: node tests/doc_level_check.js index.html
const fs=require('fs'), vm=require('vm');
const html=fs.readFileSync(process.argv[2]||'index.html','utf8');
function extractFn(h,start){ const i=h.indexOf(start); if(i<0) throw new Error('함수 없음: '+start); let j=h.indexOf('{',i), d=0; for(let k=j;k<h.length;k++){ const c=h[k]; if(c==='{')d++; else if(c==='}'){ d--; if(d===0) return h.slice(i,k+1); } } throw new Error('괄호 불균형: '+start); }
const escRawSrc=extractFn(html,'function escRaw(s){');
const escRaw=vm.runInNewContext('('+escRawSrc+')',{});
const docLv=vm.runInNewContext('('+extractFn(html,'function docLv(s){')+')',{});
const fmtLaw=vm.runInNewContext(escRawSrc+';('+extractFn(html,'function fmtLaw(s){')+')',{});
const raw=/<script id="data" type="application\/json">([\s\S]*?)<\/script>/.exec(html)[1].replace(/<\\\//g,'</');
const D=JSON.parse(raw);
let fail=0,cnt=0;
const chk=(name,ok)=>{ cnt++; if(!ok){ fail++; console.log('FAIL  '+name); } };

// 1) 점 뒤 공백이 없는 번호·한글 항목
chk('docLv 1.안전보건… → 0', docLv('1.안전보건교육기관')===0);
chk('docLv 5.다음 각 목… → 0', docLv('5.다음 각 목의 어느 하나')===0);
chk('docLv 가.「국가기술자격법」… → 1', docLv('가.「국가기술자격법」')===1);
chk('docLv 10의2. 개정 → 0', docLv('10의2. 개정')===0);
chk('fmtLaw 1.안전보건… → l0', /class="lw l0"><span class="lp">1\.<\/span>/.test(fmtLaw('1.안전보건교육기관')));
chk('fmtLaw 가.「국가기술자격법」… → 항목', /class="lw l0"><span class="lp">가\.<\/span>/.test(fmtLaw('가.「국가기술자격법」')));
chk('fmtLaw 1. 안전보건… (공백 있음) → l0', /class="lw l0"><span class="lp">1\.<\/span>/.test(fmtLaw('1. 안전보건교육기관')));

// 2) 오탐: 소수점·날짜·개정 표기
for(const s of ['3.5','3.5억원','2026.12.22.','2026. 12. 22.','2026. 12. 22. 개정','2018. 10. 5. 개정 별표 1. 그 전에 계약한 공사','2024.1.1. 시행','3의2.5']){
  chk('docLv 오탐 없음: '+s, docLv(s)===-1);
  chk('fmtLaw 오탐 없음: '+s, !/class="lw l[0-9]"/.test(fmtLaw(s)));
}
chk('docLv 1) → 2', docLv('1) 내용')===2);
chk('docLv (1) → 4', docLv('(1) 내용')===4);
chk('docLv 가) → 3', docLv('가) 내용')===3);
chk('docLv (가) → 5', docLv('(가) 내용')===5);
chk('docLv 평문 → -1', docLv('제1조 목적')===-1);
// 개정 비교(difLaw)에서 점과 숫자 사이에 diff 표식(\u0001~\u0004)이 끼어도 소수점은 항목이 아님
chk('docLv diff표식 소수점 오탐 없음', docLv('3.\u00016억원\u0002')===-1);
chk('fmtLaw diff표식 소수점 오탐 없음', !/class="lw l[0-9]"/.test(fmtLaw('3.\u00016억원\u0002')));
chk('fmtLaw diff표식 번호 항목 인식', /class="lw l0"><span class="lp">1\.<\/span>/.test(fmtLaw('1.\u0001안전보건\u0002')));
chk('fmtLaw 삭제(\u0003) 표식 줄은 통째 취소선(lx)', /class="lw lx"><s class="dfd">2\.둘<\/s>/.test(fmtLaw('\u00032.둘\u0004')));
const docPara=vm.runInNewContext(escRawSrc.replace('function escRaw','function esc')+';'+extractFn(html,'function docLv(s){')+';'+extractFn(html,'function docPara(p,hr){')+';docPara',{});
chk('docPara가 docLv 분류를 클래스에 반영', html.includes('var k=docLv(s); if(k>=0)lv=k;') && html.includes("'<p class=\"dln l'+(k>=0?lv:lv+'c')"));

// 3) 실데이터: 문서형 별표 문단에 공백 없는 번호 항목이 일반 이어쓰기(l0c 등)로 남지 않음
let miss=[];
for(const T of D.bt.tabs.filter(T=>T.kind==='doc')) for(const b of T.blk) if(b.p!=null) for(const rawLn of b.p.split('\n')){ const s=rawLn.replace(/^\s+/,''); if(/^\d{1,3}(?:의\d+)?\.(?!\d)\S/.test(s)||/^[가-힣]\.\S/.test(s)){ if(docLv(s)<0) miss.push('별표 '+T.id+': '+s.slice(0,40)); } }
chk('문서형 별표 문단 누락 없음 ('+miss.length+'건)', miss.length===0);

// 4) 실데이터: 조문 본문의 공백 없는 번호/한글 항목이 일반 줄(lw lx)로 남지 않고 실제 lw l숫자로 그려짐
let amiss=[], amatch=0;
for(const e of D.arts){ if(!e.x) continue; const out=fmtLaw(e.x);
  for(const rawLn of String(e.x).split('\n')){ const t=rawLn.replace(/^\s+/,'');
    const noSpaceNum=/^\d{1,3}(?:의\d+)?\.(?!\d)\S/.test(t), noSpaceHan=/^[가나다라마바사아자차카타파하](?:의\d+)?\.\S/.test(t);
    if(!noSpaceNum && !noSpaceHan) continue;
    const tk=/^(?:\d{1,3}(?:의\d+)?|[가나다라마바사아자차카타파하](?:의\d+)?)\./.exec(t)[0];
    const isLx=out.indexOf('<div class="lw lx">'+escRaw(t))>=0;
    const clsRes=new RegExp('<div class="lw l[0-9]"><span class="lp">'+tk.replace(/\./g,'\\.')+'</span>').test(out);
    if(isLx || !clsRes) amiss.push(e.l+':'+e.no+' '+t.slice(0,30)); else amatch++;
  }
}
chk('조문 본문 항목 렌더링 누락 없음 ('+amatch+'/'+(amatch+amiss.length)+'건)', amatch>0 && amiss.length===0);
// 대표 사례: 줄이 실제로 존재하고 클래스가 lw l숫자로 바뀌었는지 직접 확인
const byK={}; D.arts.forEach(e=>byK[e.l+':'+e.no]=e);
const rep=[[ 'GAM:제3조', '<div class="lw l2"><span class="lp">가\.</span><span>사업장 감독</span>' ],
 ['GAM:제3조', '<div class="lw l2"><span class="lp">나\.</span><span>신고사건의 접수 및 처리</span>' ],
 ['CWD:제4조의3', '<div class="lw l2"><span class="lp">가\.</span><span>「국가기술자격법」에 따른 국가기술자격' ],
 ['DWD:제11조', '<div class="lw l1"><span class="lp">가\.</span><span>「고용보험 및 산업재해보상보험의 보험료징수 등에 관한 법률」' ],
 ['OAM:제44조', '<div class="lw l2"><span class="lp">가\.</span><span>해당 사업장에서 최근 1년간 화재ㆍ폭발, 붕괴 등 동일한 유형의 사고가 있었던 경우' ] ];
rep.forEach(([k,pat],i)=>{ const e=byK[k]; chk('대표 항목 클래스 #'+(i+1)+' '+k, !!e && new RegExp(pat).test(fmtLaw(e.x))); });
// 원문 줄 전체가 그대로 그려지는지(대표 원문 일치)
chk('GAM 제65조 가.수면시간… 원문 줄·lw l2', !!byK['GAM:제65조'] && fmtLaw(byK['GAM:제65조'].x).indexOf('<div class="lw l2"><span class="lp">가\.</span><span>수면시간 또는 근로자가 자유로이 이용할 수 있는 휴게시간이 8시간 이상 확보되어 있는 경우</span>')>=0);
// 렌더러 출력 텍스트가 원문 텍스트와 같은지(태그·공백·그림 표시 제외) — 누락·변형 방지
const decT=s=>s.replace(/&quot;/g,'"').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
const textOf=h=>decT(h.replace(/<[^>]+>/g,'')).replace(/\(그림은 원문 참조\)/g,'');
let tmis=[], tcnt=0;
for(const e of D.arts){ if(!e.x) continue; tcnt++; const out=fmtLaw(e.x);
  const a=textOf(out).replace(/\s+/g,''), b=String(e.x).replace(/<img[^<>]*>\s*<\/img>/g,'').replace(/^[ \t]*<\/?img[^<>]*>[ \t]*\n?/gm,'').replace(/\s+/g,'');
  if(a!==b) tmis.push(e.l+':'+e.no); }
chk('조문 본문 출력 텍스트 = 원문 텍스트 ('+(tcnt-tmis.length)+'/'+tcnt+'건)', tcnt>0 && tmis.length===0);

// 5) 대표 사례: EDU1 1.안전보건… docLv=0, GRD 제18조 1.「산업표준화법」… → lw l1
const EDU1=D.bt.tabs.find(T=>T.id==='EDU1');
chk('EDU1 1.안전보건… 문단 있음·항목 0(원문 줄 일치)', !!EDU1 && EDU1.blk.some(b=>b.p!=null && b.p.split('\n').some(l=>l.trim()==='1.안전보건교육기관 및 직무교육기관의 강사와 같은 등급 이상의 자격을 가진 사람' && docLv(l.trim())===0)));
chk('docPara EDU1 5.다음 각 목… 문단 있음·항목 0(원문 줄 일치)', !!EDU1 && EDU1.blk.some(b=>b.p!=null && b.p.split('\n').some(l=>l.trim()==='5.다음 각 목의 어느 하나에 해당하는 사람으로서 실무경험을 보유한 사람' && docLv(l.trim())===0)));
// docPara 실제 출력 HTML 검사(함수 결과를 직접 확인)
const eduOut=docPara(EDU1.blk[0].p,null);
chk('docPara EDU1 1.안전보건… → dln l0', eduOut.indexOf('<p class="dln l0">1.안전보건교육기관 및 직무교육기관의 강사와 같은 등급 이상의 자격을 가진 사람</p>')>=0);
chk('docPara EDU1 5.다음 각 목… → dln l0', eduOut.indexOf('<p class="dln l0">5.다음 각 목의 어느 하나에 해당하는 사람으로서 실무경험을 보유한 사람</p>')>=0);
const csc1=D.bt.tabs.find(T=>T.id==='CSC1');
chk('docPara CSC1 개정일 줄 → dln l1c(번호 아님)', !!csc1 && docPara(csc1.blk[4].p,null).indexOf('<p class="dln l1c">2018. 10. 5. 개정 별표 1.')>=0);
let dmis=[], dtot=0;
for(const T of D.bt.tabs.filter(T=>T.kind==='doc')) for(const b of T.blk){ if(b.p==null) continue; const ls=b.p.split('\n').filter(l=>l.replace(/^\s+/,'')!==''); const out=docPara(b.p,null); dtot+=ls.length; const n=(out.match(/<p class="dln l[0-5]c?"/g)||[]).length; if(n!==ls.length) dmis.push(T.id+' '+n+'/'+ls.length); }
chk('docPara 모든 문단 줄·클래스 출력 ('+dtot+'줄)', dmis.length===0);
const grd=D.arts.find(e=>e.l==='GRD'&&e.no==='제18조');
chk('GRD 제18조 1.「산업표준화법」… → lw l1', !!grd && /<div class="lw l1"><span class="lp">1\.<\/span><span>「산업표준화법」/.test(fmtLaw(grd.x)));

console.log((fail?'❌ ':'✅ ')+cnt+'개 검사 중 '+(cnt-fail)+'개 통과'+(fail?' · 실패 '+fail+'건':''));
if(fail) miss.concat(amiss).slice(0,10).forEach(x=>console.log('  - '+x));
process.exit(fail?1:0);
