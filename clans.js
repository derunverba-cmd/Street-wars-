/* Клани: панель під картою, стартова клітинка, запрошення */
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let clanKey='';
function drawClans(){
  const key=reg+JSON.stringify(ST.clans||[]);if(key===clanKey)return;clanKey=key;
  const box=$('#marks');box.innerHTML='';
  (ST.clans||[]).forEach(c=>{
    if(!c.start)return;
    const d=document.createElement('div');d.className='cm';d.title=c.name;
    d.style.cssText=`left:${c.start[0]/RW*100}%;top:${c.start[1]/RH*100}%;width:${100/RW}%;height:${100/RH}%;background:${c.color}`;
    box.append(d);
  });
}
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
}
function clanUI(){
  const b=$('#clanbox'),c=ST.clan,inv=ST.invite;let h='';
  if(!ST.oblast){b.innerHTML='';return}
  if(!c&&inv)h=`<div class="card"><b>Запрошення в клан «${esc(inv.name)}»</b><p class="center">${esc(inv.oblast)}</p>${inv.ok?'<button id="cj">Вступити</button>':'<p class="center">Це не твоя область, вступити не можна.</p>'}<button id="cd" class="ghost">Відхилити</button></div>`;
  else if(!c)h='<div class="card"><b>Ти ще без клану</b><p class="center">Створи клан, щоб з’явитись на карті, або прийми запрошення.</p><button id="cc">Створити клан</button></div>';
  else if(!c.start)h=`<div class="card"><b>Клан «${esc(c.name)}»</b><p class="center">${c.mine_owner?'Торкнись клітинки на карті: це буде стартова клітинка клану. Потім натисни «Закріпити». Змінити її буде не можна.':'Засновник ще обирає стартову клітинку.'}</p>${c.mine_owner?'<button id="cs" disabled>Закріпити стартову клітинку</button>':''}</div>`;
  else h=`<div class="card"><b>Клан «${esc(c.name)}»</b> <span style="color:${c.color}">●</span><p class="center">Учасників: ${c.members}</p><button id="ci">Запросити в клан</button></div>`;
  if((ST.clans||[]).length)h+='<div class="card" style="margin-top:10px"><b>Клани області</b>'+ST.clans.map(x=>`<div class="inv-row"><span style="color:${x.color}">●</span><b>${esc(x.name)}<small>учасників: ${x.members}${x.start?'':' · без стартової клітинки'}</small></b></div>`).join('')+'</div>';
  if(b.dataset.h!==h){b.dataset.h=h;b.innerHTML=h;bindClan()}
  const cs=$('#cs');if(cs)cs.disabled=!sel;
}
$('#cx').onclick=()=>$('#clanmk').classList.remove('on');
$('#clanmk').onclick=e=>{if(e.target.id==='clanmk')$('#clanmk').classList.remove('on')};
$('#cgo').onclick=async()=>{if(await act('/api/clan/create',{name:$('#cname').value},'Клан створено'))$('#clanmk').classList.remove('on')};
if(ST&&ST.region){clanUI();drawClans()}
window.__clans=true;
