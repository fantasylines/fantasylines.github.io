// The 24/7 gap check for basketball, like the football app's: opens the live app the way a phone does, lets it run, opens every tab, and saves what doesn't fit.
// node gaps.js <file to write> <address...>     {at, L: [{n: matchups, boards: different boards seen, gaps: [[text, times]], err: [text]}]}
const {chromium}=require(process.env.PW||'playwright-core'),fs=require('fs');
(async()=>{const [,,to,...urls]=process.argv,b=await chromium.launch(process.env.CH?{executablePath:process.env.CH}:{channel:'chrome'}),L=[];
for(const url of urls){const c=await b.newContext({viewport:{width:402,height:874},timezoneId:'America/New_York'}),p=await c.newPage(),err=[],seen=new Set();p.on('pageerror',e=>err.push(String(e.message).slice(0,120)));
 let g={list:[]},n=0,scr=[];
 try{await p.goto(url,{waitUntil:'load',timeout:30000});await p.waitForFunction(()=>window.fantasyGaps&&window.fantasyGaps().on,null,{timeout:40000}).catch(()=>err.push('the board did not start'));
 for(let i=0;i<8;i++){seen.add(await p.evaluate(()=>[...document.querySelectorAll('#view .b .o')].map(e=>e.textContent).join()));await p.waitForTimeout(3000)}
 for(const t of ['futures','props','next','rules','games']){const k=await p.evaluate(t=>{const e=document.querySelector(`#tabs [data-v="${t}"]`);if(!e||e.hidden)return -1;e.click();return document.getElementById('view').innerText.trim().length},t);if(k>=0&&k<25)err.push(`the ${t} tab is empty`);await p.waitForTimeout(300)}
 // what the screen really says: a price past +3000 that no ticket takes, a word that is no word
 scr=await p.evaluate(()=>{const out=[],num=e=>+e.textContent.replace('\u2212','-');for(const t of ['futures','props','next','games']){const e=document.querySelector(`#tabs [data-v="${t}"]`);if(!e||e.hidden)continue;e.click();for(const o of document.querySelectorAll('#view button.b[data-id] .o'))if(num(o)>3000)out.push(`Price: ${o.closest('[data-id]').dataset.id} shows ${o.textContent}, no ticket takes that`);const w=document.getElementById('view').innerText.match(/\b(?:NaN|undefined|Infinity|null)\b/);if(w)out.push(`${w[0]} stands on the ${t} tab`)}return [...new Set(out)]});
 g=await p.evaluate(()=>window.fantasyGaps());n=await p.evaluate(()=>document.querySelectorAll('.vsx[data-mu],.dteam,[data-dt]').length)}catch(e){err.push(String(e.message).split('\n')[0].slice(0,120))}
 L.push({n,boards:seen.size,gaps:g.list.filter(x=>x.n>1).map(x=>[x.t,x.n]).concat(scr.map(t=>[t,1])).slice(0,12),err:[...new Set(err)].slice(0,5)});await c.close()}
await b.close();const o={at:Math.floor(Date.now()/1000),L};fs.writeFileSync(to+'.new',JSON.stringify(o));fs.renameSync(to+'.new',to);
console.log('gaps',JSON.stringify(L).slice(0,900))})().catch(e=>{console.log('FAILED '+e.message.split('\n')[0]);process.exit(1)});
