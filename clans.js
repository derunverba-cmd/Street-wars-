/* Клани: панель під картою, стартова клітинка, запрошення */
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let clanKey='';
function drawClans(){
  const reg0=ST.region||{},runs=reg0.own||[],my=ST.clan?ST.clan.id:0,war=ST.war&&ST.war.state==='war';
  const key=reg+'|'+JSON.stringify(runs)+'|'+my+'|'+war+'|'+JSON.stringify((ST.clans||[]).map(c=>c.color));
  if(key===clanKey)return;clanKey=key;
  const own=[];runs.forEach(([id,n])=>{for(let k=0;k<n;k++)own.push(id)});
  const col={};(ST.clans||[]).forEach(c=>col[c.id]=c.color);
  const c=cv.getContext('2d');
  for(let i=0;i<mask.length;i++){
    if(mask[i]!=='1')continue;
    const x=i%RW,y=(i/RW)|0,o=own[i]||0;
    c.fillStyle=o?(col[o]||'#888'):'#46607f';c.fillRect(x,y,1,1);
    if(war&&my&&o!==my&&((x>0&&own[i-1]===my)||(x<RW-1&&own[i+1]===my)||(y>0&&own[i-RW]===my)||(y<RH-1&&own[i+RW]===my))){
      c.fillStyle='rgba(255,255,255,.35)';c.fillRect(x,y,1,1);
    }
  }
  const box=$('#marks');box.innerHTML='';     // стартові клітинки кланів: кольорова точка з білою рамкою
  (ST.clans||[]).forEach(k=>{
    if(!k.start)return;
    const d=document.createElement('div');d.className='cm';d.title=k.name;
    d.style.cssText=`left:${k.start[0]/RW*100}%;top:${k.start[1]/RH*100}%;width:${100/RW}%;height:${100/RH}%;background:${k.color}`;
    box.append(d);
  });
}
let WR={left:0,at:0};
function warHTML(){
  const w=ST.war||{state:'idle'},c=ST.clan;
  if(w.state==='poll')return `<div class="card" style="margin-bottom:10px"><b>⚔️ Опитування в боті</b><p class="center">Голоси ✅: ${w.yes} із ${w.need}. Лишилось <b id="wt"></b></p></div>`;
  if(w.state==='prep')return '<div class="card" style="margin-bottom:10px"><b>🛡 Підготовка до воєнного стану</b><p class="center">До початку війни: <b id="wt"></b></p></div>';
  if(w.state==='war')return `<div class="card" style="margin-bottom:10px"><b>⚔️ Війна триває</b><p class="center">Залишилось: <b id="wt"></b></p>${c?'<p class="center">Світліші клітинки — лінія фронту. Обери ціль: приціл покаже зону удару.</p><button id="hb" disabled>Вдарити</button>':'<p class="center">Створи клан або вступи в клан, щоб битись.</p>'}</div>`;
  if(c&&c.mine_owner&&c.start)return '<div class="card" style="margin-bottom:10px"><b>Завоювати область</b><p class="center">Усім гравцям області прийде запитання в боті.</p><button id="cw">Завоювати</button></div>';
  return '';
}
function hbUpdate(){
  const b=$('#hb');if(!b||!ST)return;
  const left=Math.max(0,HL.left-Math.round((Date.now()-HL.at)/1000));
  b.disabled=!sel||left>0;b.textContent=left>0?'Вдарити через '+fmt(left):'Вдарити';
}
function warTick(){const e=$('#wt');if(e&&ST&&ST.war)e.textContent=fmt(Math.max(0,WR.left-Math.round((Date.now()-WR.at)/1000)));hbUpdate()}
setInterval(warTick,1000);
function invite(){
  const link=ST.clan&&ST.clan.link;if(!link)return toast('Посилання поки недоступне');
  const text='Вступай до мого клану «'+ST.clan.name+'»!';
  if(tg&&tg.openTelegramLink)tg.openTelegramLink('https://t.me/share/url?url='+encodeURIComponent(link)+'&text='+encodeURIComponent(text));
  else if(navigator.clipboard){navigator.clipboard.writeText(link);toast('Посилання скопійовано')}
}
function bindClan(){
  const on=(id,f)=>{const e=$('#'+id);if(e)e.onclick=f};
  on('cc',()=>{$('#cname').value='';$('#clanmk').classList.add('on')});
  on('cs',async()=>{if(sel&&await act('/api/clan/start',{x:sel[0],y:sel[1]},'Стартову клітинку закріплено')){sel=null;mark()}});
  on('cj',()=>act('/api/clan/join',{id:ST.invite.id},'Ти в клані'));
  on('cd',()=>act('/api/clan/decline',{}));
  on('ci',invite);
  on('cw',()=>act('/api/war/start',{},'Запитання розіслано в боті'));
  on('hb',()=>{if(sel)act('/api/war/hit',{x:sel[0],y:sel[1]},'Удар нанесено')});
}
function clanUI(){
  const b=$('#clanbox'),c=ST.clan,inv=ST.invite;let h='';
  if(!ST.oblast){b.innerHTML='';return}
  if(!c&&inv)h=`<div class="card"><b>Запрошення в клан «${esc(inv.name)}»</b><p class="center">${esc(inv.oblast)}</p>${inv.ok?'<button id="cj">Вступити</button>':'<p class="center">Це не твоя область, вступити не можна.</p>'}<button id="cd" class="ghost">Відхилити</button></div>`;
  else if(!c)h='<div class="card"><b>Ти ще без клану</b><p class="center">Створи клан, щоб з’явитись на карті, або прийми запрошення.</p><button id="cc">Створити клан</button></div>';
  else if(!c.start)h=`<div class="card"><b>Клан «${esc(c.name)}»</b><p class="center">${c.mine_owner?'Торкнись клітинки на карті: це буде стартова клітинка клану. Потім натисни «Закріпити». Змінити її буде не можна.':'Засновник ще обирає стартову клітинку.'}</p>${c.mine_owner?'<button id="cs" disabled>Закріпити стартову клітинку</button>':''}</div>`;
  else h=`<div class="card"><b>Клан «${esc(c.name)}»</b> <span style="color:${c.color}">●</span><p class="center">Учасників: ${c.members}</p><button id="ci">Запросити в клан</button></div>`;
  h=warHTML()+h;WR={left:(ST.war||{}).left||0,at:Date.now()};
  HL={left:(ST.user&&ST.user.hit_left)||0,at:Date.now()};
  const TOT=Math.max(1,mask.split('1').length-1);
  if((ST.clans||[]).length)h+='<div class="card" style="margin-top:10px"><b>Клани області</b>'+ST.clans.map(x=>`<div class="inv-row"><span style="color:${x.color}">●</span><b>${esc(x.name)}<small>учасників: ${x.members} · ${x.cells||0} клітинок (${((x.cells||0)/TOT*100).toFixed(1)}%)${x.start?'':' · без стартової клітинки'}</small></b></div>`).join('')+'</div>';
  if(b.dataset.h!==h){b.dataset.h=h;b.innerHTML=h;bindClan()}
  const cs=$('#cs');if(cs)cs.disabled=!sel;
  warTick();
}
$('#cx').onclick=()=>$('#clanmk').classList.remove('on');
$('#clanmk').onclick=e=>{if(e.target.id==='clanmk')$('#clanmk').classList.remove('on')};
$('#cgo').onclick=async()=>{if(await act('/api/clan/create',{name:$('#cname').value},'Клан створено'))$('#clanmk').classList.remove('on')};
if(ST&&ST.region){clanUI();drawClans()}
window.__clans=true;
