// Every sportsbook's own NBA number, as bettingpros.com shows it: node bp.js <date> <market...>   prints JSON {books, events:[[id,home,away,start,status]], mk:{market:[[player,team,event,{book:[line,over,under]}]]}}
// An ordinary browser with nothing hidden that scrolls the page like a person; it keeps what the page itself loads.
const {chromium}=require(process.env.PW||'playwright-core');(async()=>{const b=await chromium.launch(process.env.CH?{executablePath:process.env.CH}:{channel:'chrome'}),c=await b.newContext({viewport:{width:1280,height:1000},timezoneId:'America/New_York'}),[,,date,...mk]=process.argv,t0=Date.now(),out={date,books:{},events:[],mk:{},n:{}},MAX=+(process.env.MAXMS||95000);
const pack=o=>{const p=(o.participants||[])[0]||{},S={};for(const s of o.selections||[]){const k=s.selection||(s.participant===(o.selections[0]||{}).participant?'over':'under');for(const x of s.books||[]){if(!x.id)continue;const l=(x.lines||[]).find(l=>l.main&&l.active&&!l.is_off)||(x.lines||[]).find(l=>l.active&&!l.is_off);if(l&&l.line!=null&&l.cost)((S[x.id]??={})[k]=[l.line,l.cost,l.updated])}}
 const B={};for(const i in S){const q=S[i];if(q.over&&!q.under)B[i]=[q.over[0],q.over[1],0,q.over[0],q.over[2]];if(q.over&&q.under)B[i]=[q.over[0],q.over[1],q.under[1],q.under[0],q.over[2]]}return [p.name||'',(p.player||{}).team||(o.selections||[]).map(s=>s.participant||s.label).join('/'),o.event_id,B]};
const old={},tot={},pk=m=>{const L=Object.values(old[m]||{});if(L.length||!out.n[m])out.n[m]=[L.length,tot[m]||0];if(L.length)out.mk[m]=L.map(pack)};
// out of time: hand over what is there instead of losing the whole read
const end=()=>{mk.forEach(pk);process.stdout.write(JSON.stringify(out),()=>process.exit(0))};setTimeout(end,MAX+15000);
const one=async(m,ix)=>{const p=await c.newPage(),O=old[m]??={};await p.route(/\.(png|jpe?g|webp|svg|woff2?|gif)|googletag|doubleclick|analytics|facebook|segment|quantserve|cookielaw/,r=>r.abort());
 p.on('response',async r=>{if(/\/offers\?/.test(r.url())&&r.status()===200)try{for(const o of (await r.json()).offers||[])O[o.id]=o}catch(e){}});
 try{await p.waitForTimeout(ix*400);await p.goto(`https://www.bettingpros.com/nba/odds/${m}/?date=${date}`,{waitUntil:'domcontentloaded',timeout:Math.max(5000,Math.min(45000,MAX+10000-(Date.now()-t0)))});
 const j=await p.evaluate(()=>{for(const s of document.querySelectorAll('script.island-props')){const j=JSON.parse(s.textContent);if(j.offers)return {o:j.offers,t:(j.offersPagination||{}).total_items||j.offers.length,b:Object.fromEntries(j.books.map(b=>[b.id,b.name])),e:((j.events||{}).events||[]).map(e=>[e.id,e.home,e.visitor,e.scheduled,e.status])}}});if(!j)return;tot[m]=j.t;
 for(const o of j.o)O[o.id]=o;out.books=j.b;if(j.e.length)out.events=j.e;let last=Date.now(),n=0;
 while(Object.keys(O).length<j.t&&Date.now()-t0<MAX){await p.evaluate(()=>{const s=document.getElementById('offersIntersectionObserver');if(s){s.scrollIntoView({block:'end'});setTimeout(()=>window.scrollBy(0,-900),60)}});await p.waitForTimeout(130);const k=Object.keys(O).length;if(k!==n){n=k;last=Date.now()}else if(Date.now()-last>45000)break}   // the page answers slower the further down it is: up to 10 s for the next five players

 pk(m)}catch(e){out.n[m]=[0,0,String(e.message).split('\n')[0].slice(0,90)];pk(m)}await p.close().catch(()=>{})};
await Promise.all(mk.map(one));   // a tab that got stuck half way gets a second try on its own
const again=mk.filter(m=>!out.n[m]||out.n[m][0]<.9*out.n[m][1]);if(again.length&&Date.now()-t0<MAX)await Promise.all(again.map(one));

end()})().catch(e=>{console.error(e.message.split('\n')[0]);process.exit(1)});
