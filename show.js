(() => {
  'use strict';
  const $=id=>document.getElementById(id), scene=window.DYM_SCENE, field=window.DYM_FIELD;
  const play=$('play'), note=$('caption-text');
  const fail=()=>{play.disabled=true;note.textContent='Не вдалося завантажити локальні кадри поля. Перевірте папку assets.';};
  if(!scene?.rows || !field?.frames?.length){fail();return;}
  const frames=field.frames, rows=scene.rows, end=frames.at(-1).t;
  const fmt=new Intl.NumberFormat('uk-UA',{maximumFractionDigits:1,minimumFractionDigits:1});
  const at=(records,sec)=>Math.max(0,records.findLastIndex(r=>r.t<=sec));
  const clamp=x=>Math.max(0,Math.min(1,x));
  const imgs=frames.map(frame=>{const im=new Image();im.alt='';im.src=frame.src;$('clouds').append(im);return im;});
  const coords=(el,p,dy=0)=>{el.style.left=`${100*p[0]}%`;el.style.top=`calc(${100*p[1]}% - ${dy}px)`;};
  coords($('a-pin'),scene.anchors.a,10);coords($('b-pin'),scene.anchors.b,16);
  $('wind').textContent=`${fmt.format(field.speed)} м/с`;
  let t=0, running=false, started=false, raf, stamp, oldRow=-1, oldSecond=-1, ready=false;
  function paint(){
    const i=at(frames,t),next=frames[i+1],u=next?clamp((t-frames[i].t)/(next.t-frames[i].t)):0;
    imgs.forEach((im,k)=>{im.style.opacity=k===i?1-u:k===i+1?u:0;});
    const j=at(rows,t),row=rows[j], alarm=row.led===2;
    if(j!==oldRow){
      $('co-b').textContent=fmt.format(row.co_b);$('pm-b').textContent=fmt.format(row.pm_b);$('co-a').textContent=fmt.format(row.co_a);
      $('sample-time').textContent=row.t+' с';$('noise').textContent=row.noise+' / 100';document.body.classList.toggle('alarm',alarm);
      coords($('lamp'),alarm?scene.anchors.led:[scene.anchors.led[0],scene.anchors.led[1]-.008]);
      $('status-title').textContent=alarm?'Поріг перевищено':row.led===1?'Підвищений рівень':'Фоновий рівень';oldRow=j;
    }
    const sec=Math.floor(t);
    if(sec!==oldSecond){$('duration').textContent=`${sec} / ${end} с`;$('clock').textContent='00:'+String(sec).padStart(2,'0');oldSecond=sec;}
    $('progress').value=t;
    $('engine').textContent=row.running?'Працює':started?'Запускається':'Вимкнено';
    $('step').textContent=t===end?'Завершено':running?'Триває вимірювання':started?'На паузі':'Готово до запуску';
    $('play-text').textContent=t===end?'Повторити':running?'Пауза':started?'Продовжити':'Запустити';
    $('icon').textContent=t===end?'↻':running?'Ⅱ':'▶';document.body.classList.toggle('playing',running);
    const text=alarm?'На висоті 1,5 м індекс у вузлі Б перевищив модельний поріг 65. Корпус показує червоний сигнал.':started?'Потік розсіюється вздовж фасаду. Вузол Б оновить показ за наступного заміру.':'Вітер розносить вихлоп уздовж фасаду. Вузол Б вимірює повітря лише там, де встановлений.';
    if(note.textContent!==text)note.textContent=text;
  }
  function frame(now){if(!running)return;t=Math.min(end,t+(now-stamp)/1000);stamp=now;if(t>=end)running=false;paint();if(running)raf=requestAnimationFrame(frame);}
  function toggle(){if(!ready)return;if(t>=end)t=0;started=true;running=!running;cancelAnimationFrame(raf);stamp=performance.now();paint();if(running)raf=requestAnimationFrame(frame);}
  play.addEventListener('click',toggle);document.addEventListener('keydown',e=>{if(e.code==='Space'){e.preventDefault();if(!e.repeat)toggle();}});
  document.addEventListener('visibilitychange',()=>{if(document.hidden && running){running=false;cancelAnimationFrame(raf);paint();}});
  Promise.all(imgs.map(im=>im.decode())).then(()=>{ready=true;play.disabled=false;paint();}).catch(fail);
})();
