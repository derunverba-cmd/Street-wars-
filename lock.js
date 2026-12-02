/* Екран очікування: логотип з анімацією і відлік до відкриття гри */
(function(){
  const st=document.createElement('style');
  st.textContent=`
  #lock{overflow:hidden;background:radial-gradient(ellipse at 50% 38%,#2a0505 0,#0a0000 55%,#000 100%);flex-direction:column;gap:14px;text-align:center;padding:20px}
  #lock::before{content:"";position:absolute;inset:0;pointer-events:none;background:repeating-linear-gradient(0deg,rgba(255,255,255,.035) 0 1px,transparent 1px 4px);animation:lscan 8s linear infinite}
  #lock img{width:min(68vw,300px);height:auto;border-radius:50%;position:relative;animation:lbreath 3.6s ease-in-out infinite}
  #lockt{font:400 20px "Russo One",Rubik,sans-serif;letter-spacing:2px;color:#f3efe6;position:relative}
  #lockc{display:flex;gap:10px;position:relative}
  #lockc div{min-width:62px;padding:10px 6px;background:rgba(255,255,255,.06);border:1px solid rgba(255,60,60,.35);border-radius:12px}
  #lockc b{display:block;font:400 30px "Russo One",sans-serif;color:#ff3b30;text-shadow:0 0 14px rgba(255,59,48,.6)}
  #lockc small{color:#9aa0b5;font-size:12px}
  #lockd{color:#f3efe6;font-weight:600;position:relative}
  #lockmsg{color:#8f97b5;font-size:14px;position:relative}
  @keyframes lbreath{
    0%,100%{transform:scale(1);filter:drop-shadow(0 0 14px rgba(255,0,0,.3))}
    50%{transform:scale(1.045);filter:drop-shadow(0 0 36px rgba(255,0,0,.8))}
    91%{transform:scale(1.02) translateX(0)}
    92%{transform:scale(1.02) translateX(-4px);filter:drop-shadow(-6px 0 0 rgba(255,0,0,.8)) drop-shadow(6px 0 0 rgba(0,200,255,.5))}
    93%{transform:scale(1.02) translateX(4px)}
    94%{transform:scale(1.02) translateX(0)}}
  @keyframes lscan{to{background-position:0 40px}}
  @media (prefers-reduced-motion:reduce){#lock img,#lock::before{animation:none}}`;
  document.head.append(st);
  const g=id=>document.getElementById(id),el=g('lock'),msg=g('lockmsg');
  el.insertAdjacentHTML('afterbegin','<img src="/logo.webp" alt="Street War"><div id="lockt"></div><div id="lockc"></div><div id="lockd"></div>');
  let at=0,off=0,shown=false,last=0;
  function tick(){
    if(!shown)return;
    const left=Math.max(0,Math.ceil(at-(Date.now()/1000+off)));
    const d=Math.floor(left/86400),h=Math.floor(left%86400/3600),m=Math.floor(left%3600/60),s=left%60;
    g('lockc').innerHTML=[['дн',d],['год',h],['хв',m],['с',s]].map(([l,v])=>`<div><b>${String(v).padStart(2,'0')}</b><small>${l}</small></div>`).join('');
    if(left===0){msg.textContent='Відкриваємо гру…';if(Date.now()-last>2000&&window.refresh){last=Date.now();refresh()}}
  }
  window.lockShow=j=>{
    at=j.launch_at;off=j.now-Date.now()/1000;shown=true;
    g('lockt').textContent='ГРА ВІДКРИЄТЬСЯ';g('lockd').textContent=j.label;
    msg.textContent='Заходити можна буде після відліку.';tick();
  };
  window.lockHide=()=>{shown=false;el.style.display='none'};
  window.lockMsg=t=>{if(!shown)msg.textContent=t};
  setInterval(tick,250);
})();
window.__lock=true;
