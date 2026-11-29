const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const tg=window.Telegram&&Telegram.WebApp;
if(tg){tg.ready();tg.expand();if(tg.disableVerticalSwipes)tg.disableVerticalSwipes();}
const INIT=(tg&&tg.initData)||'';
let ST=null,sel=null,W=64,H=64,lastPx='',T={running:false,finished:false,left:0,at:0};

let tt;
function toast(m,ms=1800){const t=$('#toast');t.textContent=m;t.classList.add('on');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('on'),ms)}
async function api(path,body){
  const ac=new AbortController(),tm=setTimeout(()=>ac.abort(),12000);
  try{
    const r=await fetch(path,{method:body?'POST':'GET',headers:{'X-Init-Data':INIT,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,cache:'no-store',signal:ac.signal});
    const j=await r.json().catch(()=>({}));
    if(!r.ok)throw new Error(j.error||'Помилка зв’язку');
    if(!(j&&j.user&&j.battle))throw new Error('Сервер надіслав неправильну відповідь');
    return j;
  }catch(e){if(e.name==='AbortError')throw new Error('Сервер не відповідає, спробуй за хвилину');throw e}
  finally{clearTimeout(tm)}
}
async function act(path,body,ok){try{ST=await api(path,body);paint();if(ok)toast(ok);return true}catch(e){toast(e.message);return false}}
async function refresh(){if(spinning)return;try{ST=await api('/api/state');paint()}catch(e){$('#status').textContent=INIT?e.message:'Відкрий гру через Telegram-бота.'}}

$$('nav button').forEach(b=>b.onclick=()=>{
  $$('nav button').forEach(x=>x.classList.toggle('on',x===b));
  $$('.page').forEach(p=>p.classList.toggle('on',p.id===b.dataset.p));
});

/* Карта з пікселів: масштабування двома пальцями, перетягування, вибір пікселя */
const vp=$('#vp'),pan=$('#pan'),cv=$('#cv');
let z=1,tx=0,ty=0;
function apply(){const w=vp.clientWidth;z=Math.min(8,Math.max(1,z));tx=Math.min(0,Math.max(w*(1-z),tx));ty=Math.min(0,Math.max(w*(1-z),ty));pan.style.transform=`translate(${tx}px,${ty}px) scale(${z})`;pan.style.setProperty('--z',z)}
function zoomAt(f,px,py){const nz=Math.min(8,Math.max(1,z*f)),k=nz/z;tx=px-(px-tx)*k;ty=py-(py-ty)*k;z=nz;apply()}
$('#zi').onclick=()=>zoomAt(1.6,vp.clientWidth/2,vp.clientWidth/2);
$('#zo').onclick=()=>zoomAt(1/1.6,vp.clientWidth/2,vp.clientWidth/2);
vp.addEventListener('wheel',e=>{e.preventDefault();const r=vp.getBoundingClientRect();zoomAt(e.deltaY<0?1.2:1/1.2,e.clientX-r.left,e.clientY-r.top)},{passive:false});
const P=new Map();let moved=0,last=null;
const pinch=()=>{const a=[...P.values()];return a.length<2?null:{d:Math.hypot(a[0][0]-a[1][0],a[0][1]-a[1][1]),cx:(a[0][0]+a[1][0])/2,cy:(a[0][1]+a[1][1])/2}};
vp.addEventListener('pointerdown',e=>{vp.setPointerCapture(e.pointerId);P.set(e.pointerId,[e.clientX,e.clientY]);moved=0;last=pinch()});
vp.addEventListener('pointermove',e=>{
  if(!P.has(e.pointerId))return;
  const old=P.get(e.pointerId);P.set(e.pointerId,[e.clientX,e.clientY]);
  if(P.size===1){const dx=e.clientX-old[0],dy=e.clientY-old[1];moved+=Math.abs(dx)+Math.abs(dy);tx+=dx;ty+=dy;apply()}
  else if(P.size===2){const n=pinch();moved=99;
    if(last){const r=vp.getBoundingClientRect();zoomAt(n.d/last.d,n.cx-r.left,n.cy-r.top);tx+=n.cx-last.cx;ty+=n.cy-last.cy;apply()}
    last=n}
});
const up=e=>{if(!P.has(e.pointerId))return;P.delete(e.pointerId);last=null;if(e.type==='pointerup'&&moved<8&&P.size===0)pick(e)};
vp.addEventListener('pointerup',up);vp.addEventListener('pointercancel',up);
function pick(e){
  const r=cv.getBoundingClientRect(),x=Math.floor((e.clientX-r.left)/r.width*W),y=Math.floor((e.clientY-r.top)/r.height*H);
  if(x<0||y<0||x>=W||y>=H)return;
  sel=[x,y];mark();hitUI();
}
function mark(){
  const m=$('#mk');if(!sel){m.style.display='none';return}
  const r=ST?ST.user.aim:1,k=2*r+1;
  m.style.display='block';m.style.left=(sel[0]-r)/W*100+'%';m.style.top=(sel[1]-r)/H*100+'%';m.style.width=m.style.height=k/W*100+'%';
}
function draw(px,team){
  const c=cv.getContext('2d');cv.width=W;cv.height=H;
  for(let i=0;i<px.length;i++){
    const x=i%W,y=(i/W)|0,p=px[i];let col=p==='b'?'#3c64c8':'#c4443f';
    if(team&&p!==team&&((x>0&&px[i-1]===team)||(x<W-1&&px[i+1]===team)||(y>0&&px[i-W]===team)||(y<H-1&&px[i+W]===team)))col=p==='b'?'#7fa2ff':'#ff8f87';
    c.fillStyle=col;c.fillRect(x,y,1,1);
  }
}
$('#hit').onclick=async()=>{if(!sel)return;$('#hit').disabled=true;if(await act('/api/hit',{x:sel[0],y:sel[1]})){sel=null;mark()}paint()};
$('#pb').onclick=()=>act('/api/team',{team:'b'});
$('#pr').onclick=()=>act('/api/team',{team:'r'});

/* Таймер: відлік іде на сервері, усі бачать те саме */
const fmt=s=>{const h=Math.floor(s/3600),m=Math.floor(s%3600/60),c=s%60,p=n=>String(n).padStart(2,'0');return(h?h+':':'')+p(m)+':'+p(c)};
function paintTimer(){
  const left=T.running?Math.max(0,T.left-Math.round((Date.now()-T.at)/1000)):0;
  $('#tv').textContent=fmt(left);
  $('#timer').classList.toggle('run',T.running&&left>0);
  $('#tl').textContent=T.running&&left>0?'Битва іде':(T.finished||T.running?'Битва завершена':'Чекає старту');
}
setInterval(paintTimer,1000);setInterval(refresh,3000);

/* Магазин */
const glove=(a,b)=>`<svg viewBox="0 0 100 100" aria-hidden="true"><path d="M28 48C26 24 46 12 62 17c16 5 22 20 18 36-2 8-8 12-14 14v14H36V67c-5-4-8-10-8-19z" fill="${a}"/><path d="M28 52c-9-2-12 10-4 15 5 3 11 0 12-6z" fill="${a}"/><rect x="34" y="80" width="34" height="14" rx="4" fill="${b}"/><path d="M42 26c6-5 16-4 20 2" stroke="#fff" stroke-opacity=".35" stroke-width="4" stroke-linecap="round" fill="none"/></svg>`;
const ALL={
 blue:{name:'Сині рукавиці',d:[2,2],cd:120,g:['#3b82f6','#1e3a8a']},
 green:{name:'Зелені рукавиці',d:[2,2],cd:120,g:['#22c55e','#14532d']},
 red:{name:'Червоні рукавиці',d:[3,3],cd:120,g:['#ef4444','#7f1d1d']},
 bgloves:{name:'Бронзові рукавиці',d:[5,10],cd:120,g:['#cd7f32','#6b3e12']},
 bat:{name:'Біта',d:[5,5],cd:300,e:'🏏'},
 air:{name:'Пневматична зброя',d:[15,15],cd:900,e:'🔫'},
 knife:{name:'Бронзовий ніж',d:[10,15],cd:600,e:'🔪'},
 stone:{name:'Камінь',d:[3,7],cd:180,e:'🪨'},
 board:{name:'Дошка',d:[1,5],cd:180,e:'🪵'},
 stick:{name:'Палка',d:[2,2],cd:120,e:'🦯'}
};
const CASE=[['knife','0.01'],['bgloves','0.01'],['stone','25'],['board','35'],['stick','39.98']];
const dl=id=>{const[a,b]=ALL[id].d;return a===b?`${a} ${pxw(a)}`:`${a}–${b} клітинок`};
function hitUI(){
  if(!ST)return;
  const b=ST.battle,u=ST.user,left=Math.max(0,HL.left-Math.round((Date.now()-HL.at)/1000)),bt=$('#hit');
  bt.disabled=!(b.running&&u.team&&sel)||left>0;
  bt.textContent=left>0?'Вдарити через '+fmt(left):'Вдарити';
}
setInterval(hitUI,1000);
const emo=id=>ALL[id].e||'🥊';
function boxAnim(p){
  return new Promise(res=>{
    const o=$('#boxfx');o.className='ov on shake';
    $('#bprize').textContent=emo(p.id);$('#bname').textContent='';$('#bok').style.display='none';
    setTimeout(()=>{o.classList.remove('shake');o.classList.add('open')},1400);
    setTimeout(()=>{$('#bname').textContent=p.text;$('#bok').style.display='block'},2700);
    $('#bok').onclick=()=>{o.className='ov';res()};
  });
}
async function openCase(){
  if(spinning)return;spinning=true;
  try{const j=await api('/api/case',{id:'bronze'});await boxAnim(j.prize);ST=j}catch(e){toast(e.message)}
  spinning=false;if(ST)paint();
}
const SHOP=[['blue',25],['green',25]];
const pxw=n=>n===1?'клітинка':n<5?'клітинки':'клітинок';
const icon=id=>ALL[id].g?glove(...ALL[id].g):`<span class="e">${ALL[id].e}</span>`;
let rot=0,spinning=false,SP={left:0,at:0},HL={left:0,at:0};
const SEG=[{id:'red',l:'🥊',c:'#c4443f',t:'Червоні рукавиці',p:'14.99'},{id:'bat',l:'🏏',c:'#a9742f',t:'Біта',p:'15'},{id:'air',l:'🔫',c:'#6b7280',t:'Пневматична зброя',p:'0.01'},{id:'d2',l:'2 D',c:'#2f9e8f',t:'2 D coins',p:'40'},{id:'d1',l:'1 D',c:'#3c64c8',t:'1 D coin',p:'30'}];
function wheel(){
  let g='';
  SEG.forEach((s,i)=>{const a=(i*72-90)*Math.PI/180,b=((i+1)*72-90)*Math.PI/180,m=(a+b)/2;
    g+=`<path d="M100 110L${100+90*Math.cos(a)} ${110+90*Math.sin(a)}A90 90 0 0 1 ${100+90*Math.cos(b)} ${110+90*Math.sin(b)}Z" fill="${s.c}"/><text x="${100+58*Math.cos(m)}" y="${110+58*Math.sin(m)}" text-anchor="middle" dominant-baseline="central" font-size="18" fill="#fff">${s.l}</text>`});
  $('#wg').innerHTML=g;
  $('#chances').innerHTML=SEG.map(s=>`<div><span>${s.l} ${s.t}</span><b>${s.p}%</b></div>`).join('');
}
function spinUI(){
  const left=ST?Math.max(0,SP.left-Math.round((Date.now()-SP.at)/1000)):0;
  const fr=ST?ST.user.free_spins:0;$('#spin').disabled=spinning||!ST||(left>0&&!fr);
  $('#spinnote').textContent=!ST?'':fr>0?'Безкоштовних спроб: '+fr:left>0?'Наступна спроба через '+fmt(left):'Можна крутити!';
}
setInterval(spinUI,1000);
$('#spin').onclick=async()=>{
  if(spinning)return;spinning=true;spinUI();
  try{
    const j=await api('/api/spin',{}),i=SEG.findIndex(s=>s.id===j.prize.id);
    rot=(Math.floor(rot/360)+6)*360-(i+.5)*72;$('#wg').style.transform=`rotate(${rot}deg)`;
    await new Promise(r=>setTimeout(r,4200));
    ST=j;spinning=false;paint();toast(j.prize.text);
  }catch(e){spinning=false;toast(e.message);spinUI()}
};
function inv(){
  const u=ST&&ST.user,el=$('#inv');if(!u)return;
  el.innerHTML=u.owned.length?u.owned.map(id=>{const i=ALL[id],on=u.equipped===id;return `<div class="inv-row">${icon(id)}<b>${i.name}<small>${dl(id)} · 1 удар на ${i.cd/60} хв</small></b><button data-id="${id}" ${on?'disabled':''}>${on?'Одягнено':'Одягнути'}</button></div>`}).join(''):'<p class="center">Тут поки порожньо. Купи рукавиці в магазині або крути рулетку.</p>';
  $$('#inv button').forEach(b=>b.onclick=()=>act('/api/equip',{id:b.dataset.id},'Предмет змінено'));
}
function shop(){
  const own=ST?ST.user.owned:[];
  let t=SHOP.map(([id,p])=>{const i=ALL[id];return `<div class="card item">${icon(id)}<b>${i.name}</b><div class="price d">${p} D coins</div><small class="center">${dl(id)} · 1 удар на ${i.cd/60} хв</small><button data-id="${id}" ${own.includes(id)?'disabled':''}>${own.includes(id)?'Куплено':'Купити'}</button></div>`}).join('');
  t+=`<div class="card item" style="grid-column:1/-1"><span class="e">📦</span><b>Кейс Бронза</b><div class="price w">20 W coins</div><div class="chances" style="width:100%">${CASE.map(([id,p])=>`<div><span>${ALL[id].e||'🥊'} ${ALL[id].name} (${dl(id)})</span><b>${p}%</b></div>`).join('')}</div><button id="case">Відкрити кейс</button></div>`;
  $('#shop').innerHTML=t;
  $$('#shop button[data-id]').forEach(b=>b.onclick=()=>act('/api/buy',{id:b.dataset.id},'Куплено'));
  $('#case').onclick=openCase;
}
$('#pbtn').onclick=async()=>{if(await act('/api/promo',{code:$('#pin').value},'Промокод активовано'))$('#pin').value=''};

function paint(){
  const u=ST.user,b=ST.battle;W=b.w;H=b.h;
  ['hw','pw'].forEach(i=>$('#'+i).textContent=u.w);
  ['hd','pd'].forEach(i=>$('#'+i).textContent=u.d);
  $('#uid').textContent=u.id;$('#nick').textContent=u.name;$('#lvl').textContent=u.level;
  $('#team').textContent=u.team?(u.team==='b'?'Синя':'Червона'):'—';
  const key=b.px+(u.team||'');if(key!==lastPx){lastPx=key;draw(b.px,u.team)}
  const nb=b.px.split('b').length-1,pb=nb/b.px.length*100;
  $('#sb').style.width=pb+'%';$('#sr').style.width=(100-pb)+'%';$('#pbl').textContent='Сині '+pb.toFixed(1)+'%';$('#prl').textContent='Червоні '+(100-pb).toFixed(1)+'%';
  T={running:b.running,finished:b.finished,left:b.remaining,at:Date.now()};paintTimer();
  $('#pick').classList.toggle('on',b.running&&!u.team);
  const side=u.team==='b'?'синіх':'червоних';
  $('#status').textContent=b.running?(u.team?'Ти за '+side+'. Світліші клітинки — лінія фронту. Обери ціль: приціл покаже зону удару. Потім натисни «Вдарити».':''):
    b.finished?(b.winner==='b'?'Битва закінчилась: перемогли сині.':b.winner==='r'?'Битва закінчилась: перемогли червоні.':'Битва закінчилась унічию.'):
    'Битва ще не почалась. Чекай запуску від адміністратора.';
  HL={left:u.hit_left,at:Date.now()};mark();hitUI();
  SP={left:u.spin_left,at:Date.now()};
  shop();inv();spinUI();
}
/* Поповнення W coins зірками Telegram: 2 зірки = 1 W coin */
const STARS=2;
const costUI=()=>{const n=parseInt($('#tw').value,10);$('#tcost').textContent=n>0?'До сплати: '+n*STARS+' ⭐':''};
function openTop(){$('#tw').value='';costUI();$('#topup').classList.add('on')}
$('#tw').oninput=costUI;
$('#tx').onclick=()=>$('#topup').classList.remove('on');
$('#topup').onclick=e=>{if(e.target.id==='topup')$('#topup').classList.remove('on')};
$('#tgo').onclick=async()=>{
  const n=parseInt($('#tw').value,10);
  if(!(n>0))return toast('Вкажи, скільки W coins поповнити');
  if(!(tg&&tg.openInvoice))return toast('Поповнення працює тільки в Telegram');
  try{
    const j=await api('/api/topup',{w:n});
    $('#topup').classList.remove('on');
    tg.openInvoice(j.link,st=>{
      if(st==='paid'){toast('Оплата пройшла, зараховуємо...',2500);setTimeout(refresh,1500);setTimeout(refresh,4000)}
      else if(st==='failed')toast('Оплата не вдалась');
    });
  }catch(e){toast(e.message)}
};
$$('.chip.w,.coin.w').forEach(el=>{el.style.cursor='pointer';el.onclick=openTop});
shop();inv();wheel();apply();refresh();
window.__ok=true;
