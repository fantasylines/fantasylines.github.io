// The 24/7 gap check for basketball, like the football app's: opens the live app the way a phone does, lets it run, opens every tab, and saves what doesn't fit.
// It also writes down the closing lines for everybody (closing.json next to it: league -> week -> roster|roster): before a matchup's first tip the newest line, from the tip on never again. closing_seed.json = lines settled by hand (the week the league drafted in).
// node gaps.js <file to write> <address...>     {at, L: [{n: matchups, boards: different boards seen, gaps: [[text, times]], err: [text]}]}
const {chromium}=require(process.env.PW||'playwright-core'),fs=require('fs');
const path=require('path'),rd=f=>{try{return JSON.parse(fs.readFileSync(f,'utf8'))}catch(e){return null}};
// the points of the odds graph, each one written once: graph<week>.json, league -> roster|roster -> points
const turn=s=>s&&{...s,pa:1-s.pa,mean:s.mean.slice().reverse(),v:s.v.slice().reverse(),pts:s.pts.slice().reverse(),own:s.own.slice().reverse()};   // sn: how both teams stood at the last point, for the reasons of the next one
const flip=p=>[p[0],1-p[1],p[2],p[3],p[5],p[4],p[7],p[6],(p[8]||[]).map(q=>[1-q[0],...q.slice(1)]),(([a,b,c,d,...r])=>[b,a,-d,-c,...r.reverse()])(p[9]||[0,0,0,0]),p[10]];
function graph_(z){if(!z.lt)return;   // without the times of the locks (lineups.json: l) the points would be wrong for good
 const f=path.join(path.dirname(process.argv[2]),`graph${z.w}.json`),O=rd(f)||{},V=O.pv??={};if(z.pv&&V[z.lg]!==z.pv){V[z.lg]=z.pv;O[z.lg]={};if(O.sn)O.sn[z.lg]={}}   // a reprice (PV in nba.js): this week's graph is drawn again from its first game, all at the new prices
 const N=((O.sn??={})[z.lg]??={}),W=O[z.lg]??={},T=p=>+new Date(p[0]);let n=0;
 for(const g of z.L){const r=g.k.split('|').reverse().join('|'),rev=!W[g.k]&&W[r],L=rev?W[r]:W[g.k]??=[],l=L.length?T(L[L.length-1]):0;for(const p of g.st||[])if(T(p)>l+6e4&&T(p)<Date.now()-3e4){L.push(rev?flip(p):p);n++}
  const s=g.sn,q=rev?r:g.k;if(s&&L.length&&Math.abs(s.t-T(L[L.length-1]))<2e3&&(!N[q]||N[q].t!==s.t)){N[q]=rev?turn(s):s;n++}}
 if(n){fs.writeFileSync(f+'.new',JSON.stringify(O));fs.renameSync(f+'.new',f)}}
function close_(z){const f=path.join(path.dirname(process.argv[2]),'closing.json'),O=rd(f)||{},was=JSON.stringify(O),S=rd(path.join(__dirname,'closing_seed.json'))||{};
 if(z&&z.ok)for(const g of z.L){const {k,st,sn,...v}=g,W=((O[z.lg]??={})[z.w]??={}),r=k.split('|').reverse().join('|'),q=W[k]||W[r];if(q&&q.b)continue;if(g.b&&q)q.b=1;else{delete W[r];W[k]=v}}
 for(const l in S)for(const w in S[l])for(const k in S[l][w])((O[l]??={})[w]??={})[k]=S[l][w][k];
 if(z&&z.ok)graph_(z);
 if(JSON.stringify(O)!==was){fs.writeFileSync(f+'.new',JSON.stringify(O));fs.renameSync(f+'.new',f)}}
(async()=>{const [,,to,...urls]=process.argv,b=await chromium.launch(process.env.CH?{executablePath:process.env.CH}:{channel:'chrome'}),L=[];
for(const url of urls){const c=await b.newContext({viewport:{width:402,height:874},timezoneId:'America/New_York'}),p=await c.newPage(),err=[],seen=new Set();p.on('pageerror',e=>err.push(String(e.message).slice(0,120)));
 let g={list:[]},n=0,scr=[],cl=null;
 try{await p.goto(url,{waitUntil:'load',timeout:30000});await p.waitForFunction(()=>window.fantasyGaps&&window.fantasyGaps().on,null,{timeout:40000}).catch(()=>err.push('the board did not start'));
 for(let i=0;i<8;i++){seen.add(await p.evaluate(()=>[...document.querySelectorAll('#view .b .o')].map(e=>e.textContent).join()));await p.waitForTimeout(3000)}
 cl=await p.evaluate(()=>window.fantasyClose?window.fantasyClose():null);
 for(const t of ['futures','props','next','rules','games']){const k=await p.evaluate(t=>{const e=document.querySelector(`#tabs [data-v="${t}"]`);if(!e||e.hidden)return -1;e.click();return document.getElementById('view').innerText.trim().length},t);if(k>=0&&k<25)err.push(`the ${t} tab is empty`);await p.waitForTimeout(300)}
 // what the screen really says: a price past +3000 that no ticket takes, a word that is no word
 scr=await p.evaluate(()=>{const out=[],num=e=>+e.textContent.replace('\u2212','-');for(const t of ['futures','props','next','games']){const e=document.querySelector(`#tabs [data-v="${t}"]`);if(!e||e.hidden)continue;e.click();for(const o of document.querySelectorAll('#view button.b[data-id] .o'))if(num(o)>3000)out.push(`Price: ${o.closest('[data-id]').dataset.id} shows ${o.textContent}, no ticket takes that`);const w=document.getElementById('view').innerText.match(/\b(?:NaN|undefined|Infinity|null)\b/);if(w)out.push(`${w[0]} stands on the ${t} tab`)}return [...new Set(out)]});
 g=await p.evaluate(()=>window.fantasyGaps());n=await p.evaluate(()=>document.querySelectorAll('.vsx[data-mu],.dteam,[data-dt]').length)}catch(e){err.push(String(e.message).split('\n')[0].slice(0,120))}
 try{close_(cl)}catch(e){err.push('closing: '+String(e.message).slice(0,80))}
 L.push({n,boards:seen.size,gaps:g.list.filter(x=>x.n>1).map(x=>[x.t,x.n]).concat(scr.map(t=>[t,1])).slice(0,12),err:[...new Set(err)].slice(0,5)});await c.close()}
await b.close();const o={at:Math.floor(Date.now()/1000),L};fs.writeFileSync(to+'.new',JSON.stringify(o));fs.renameSync(to+'.new',to);
console.log('gaps',JSON.stringify(L).slice(0,900))})().catch(e=>{console.log('FAILED '+e.message.split('\n')[0]);process.exit(1)});
