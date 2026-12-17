(()=>{'use strict';
const root=document.getElementById('racePage'), api='https://go-tracker-api.8hhy772n6b.workers.dev/race/';
const $=id=>document.getElementById(id);let key='',admin=false,me=null,last='',busy=false;
root.innerHTML=`
<h2>🏁 Гонка</h2>
<p id="raceStatus" role="status">Подключитесь к закрытой команде.</p>
<div class="race-auth">
  <label class="race-field">Ключ доступа<input id="raceKey" type="password" autocomplete="off"></label>
  <div class="race-actions"><button id="raceLogin">Войти</button><button id="raceLogout" class="race-secondary">Выйти</button></div>
</div>
<div id="raceBody" hidden>
  <div class="race-heading"><h3>Команда</h3><button id="raceRefresh" class="race-secondary">Обновить</button></div>
  <p class="race-muted">Известные ресурсы команды</p>
  <div id="raceTotals" class="race-metrics race-totals"></div>
  <div id="raceMembers" class="race-members"></div>
  <div id="raceOwn" class="race-panel" hidden>
    <h3>Мои ресурсы</h3>
    <div class="race-form-grid">
      <label class="race-field">Аккаунт<select id="raceAccount"><option value="1">Аккаунт 1</option><option value="2">Аккаунт 2</option></select></label>
      <label class="race-field">Кубики<input id="raceDice" type="number" min="0" inputmode="numeric" placeholder="—"></label>
      <button id="raceRead" class="race-secondary race-wide">Взять кубики из статистики</button>
      <label class="race-field">Флаги<input id="raceFlags" type="number" min="0" inputmode="numeric" placeholder="—"></label>
      <label class="race-field">Резерв кубиков<input id="raceReserve" type="number" min="0" value="0" inputmode="numeric"></label>
    </div>
    <div class="race-preferences">
      <label class="race-check"><input id="raceConsent" type="checkbox"><span>Делиться ресурсами с командой</span></label>
      <label class="race-check"><input id="raceAuto" type="checkbox"><span>Автообновление кубиков<small>Из статистики, пока приложение открыто</small></span></label>
    </div>
    <button id="raceSave" class="race-primary">Сохранить ресурсы и согласие</button>
  </div>
  <div id="raceAdmin" class="race-panel" hidden>
    <h3>Управление командой</h3>
    <div class="race-form-grid">
      <label class="race-field">Участник<select id="raceSlot">${[1,2,3,4].map(i=>`<option>${i}</option>`).join('')}</select></label>
      <label class="race-field">Имя<input id="raceName" maxlength="60"></label>
      <label class="race-field race-wide">Telegram<input id="raceTG" placeholder="@username"></label>
      <button id="raceInvite" class="race-secondary race-wide">Создать новый ключ участника</button>
    </div>
    <p id="raceInviteResult" role="status"></p>
    <label class="race-field">Сообщение<textarea id="raceMessage" maxlength="500">Ребята, обновите ресурсы для гонки!</textarea></label>
    <button id="raceNotify" class="race-primary">Уведомить команду в Telegram</button>
  </div>
</div>`;
async function call(path,body={}){const r=await fetch(api+path,{method:'POST',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.error||r.status);return j;}
function status(s){$('raceStatus').textContent=s;}
const formatResource=v=>v==null?'—':Number(v).toLocaleString('ru');
function metrics(values){
  return values.map(([label,value])=>{
    const item=document.createElement('div'), caption=document.createElement('span'), number=document.createElement('b');
    item.className='race-metric';caption.textContent=label;number.textContent=formatResource(value);
    item.append(caption,number);return item;
  });
}
function show(j){
  admin=j.admin;me=j.me;
  $('raceBody').hidden=false;$('raceAdmin').hidden=!admin;$('raceOwn').hidden=admin;
  const rows=j.members;
  const sum=k=>rows.reduce((s,m)=>s+(m[k]??0),0);
  $('raceTotals').replaceChildren(...metrics([
    ['Кубики',sum('dice')],
    ['Флаги',sum('flags')],
    ['Доступно',rows.reduce((s,m)=>s+(m.dice==null?0:Math.max(0,m.dice-m.reserve)),0)]
  ]));
  $('raceMembers').replaceChildren();
  for(const m of rows){
    const card=document.createElement('article'), name=document.createElement('h4'), resources=document.createElement('div'), updated=document.createElement('small');
    card.className='race-member';name.textContent=m.name;
    resources.className='race-metrics';
    resources.append(...metrics([['Кубики',m.dice],['Флаги',m.flags],['Резерв',m.dice==null?null:m.reserve]]));
    updated.className='race-updated';
    updated.textContent=m.updated_at?'Обновлено: '+new Date(m.updated_at.replace(' ','T')+(m.updated_at.endsWith('Z')?'':'Z')).toLocaleString('ru'):'Нет данных';
    card.append(name,resources,updated);$('raceMembers').append(card);
  }
  status('Команда подключена');
}
async function refresh(init=false){const j=await call('team');show(j);if(init&&!admin){const m=j.members.find(x=>x.id===me);$('raceDice').value=m.dice??'';$('raceFlags').value=m.flags??'';$('raceReserve').value=m.reserve??0;$('raceConsent').checked=!!m.sharing_enabled;}}
function localDice(){if(d.blankFields)return null;const v=d.accounts?.find(x=>x[0]==='Кубики')?.[Number($('raceAccount').value)];return Number.isSafeInteger(Number(v))&&v!==''&&v!=null?Number(v):null;}
function run(fn){return async()=>{try{await fn()}catch(e){status('Ошибка: '+e.message)}}}
$('raceLogin').onclick=run(async()=>{key=$('raceKey').value.trim();$('raceKey').value='';await refresh(true);});$('raceLogout').onclick=()=>{key='';me=null;last='';$('raceBody').hidden=true;$('raceAuto').checked=false;$('raceInviteResult').textContent='';status('Вы вышли');};$('raceRefresh').onclick=run(()=>refresh());$('raceRead').onclick=()=>{const v=localDice();if(v!==null)$('raceDice').value=v;else status('Нет заполненной статистики');};
const num=id=>$(id).value===''?null:Number($(id).value);async function save(){const body={consent:$('raceConsent').checked,dice:num('raceDice'),flags:num('raceFlags'),reserve:num('raceReserve')??0};await call('update',body);last=JSON.stringify(body);await refresh();}$('raceSave').onclick=run(save);
$('raceInvite').onclick=run(async()=>{if(!confirm('Старый ключ этого участника перестанет работать. Продолжить?'))return;const j=await call('admin/invite',{id:Number($('raceSlot').value),name:$('raceName').value.trim(),telegram:$('raceTG').value.trim()});$('raceInviteResult').textContent='Персональный ключ (передайте лично): '+j.token;await refresh();});$('raceNotify').onclick=run(async()=>{if(confirm('Отправить сообщение в группу Telegram?')){await call('admin/notify',{message:$('raceMessage').value});status('Сообщение отправлено');}});
setInterval(async()=>{if(!key||admin||busy||document.hidden||!$('raceAuto').checked||!$('raceConsent').checked)return;const v=localDice();if(v===null)return;const body={consent:true,dice:v,flags:num('raceFlags'),reserve:num('raceReserve')??0};if(JSON.stringify(body)===last)return;busy=true;try{await call('update',body);last=JSON.stringify(body);$('raceDice').value=v;await refresh()}catch(e){status('Синхронизация: '+e.message)}finally{busy=false}},15000);
})();
