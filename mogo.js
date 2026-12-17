/* Factual calendar, separate from account progress and the reward database. */
(() => {
  'use strict';
  const page = document.getElementById('eventsPage');
  if (!page) return;
  const KEY = 'go_tracker_mogo_schedule_v1';
  const TYPES = {main:'Основное', tournament:'Турнир', partner:'Партнёры', race:'Гонка', flash:'Бонус', other:'Другое'};
  const root = document.createElement('details');
  root.style.cssText = 'background:#162331;border:1px solid #344456;border-radius:10px;padding:10px;margin:12px 0';
  root.open = false;
  page.insertBefore(root, document.getElementById('eventTabs'));
  function node(tag, value, parent) {
    const n = document.createElement(tag);
    if (value !== undefined) n.textContent = value;
    if (parent) parent.append(n);
    return n;
  }
  node('summary','Календарь MOGO Stickers',root);
  const status = node('p','Загрузка расписания…',root);
  status.setAttribute('role','status');
  const controls = node('div',undefined,root);
  const kindLabel = node('label','Тип события',controls);
  const kind = node('select',undefined,kindLabel);
  kind.style.cssText = 'width:100%;font-size:16px;box-sizing:border-box;padding:10px;border:1px solid #52647e;border-radius:8px;color:#e5edf8;background:#1a2636;margin:4px 0 8px';
  node('option','Все события',kind).value = 'all';
  for (const [k,v] of Object.entries(TYPES)) node('option',v,kind).value = k;
  const rangeLabel = node('label','Период',controls);
  const range = node('select',undefined,rangeLabel);
  range.style.cssText = kind.style.cssText;
  for (const [k,v] of [['24','Сейчас и следующие 24 часа'],['168','Следующие 7 дней'],['all','Всё расписание'],['active','Только активные']]) node('option',v,range).value = k;
  const reload = node('button','Обновить из базы GO Tracker',root);
  reload.type = 'button';
  const list = node('div',undefined,root);
  const source = node('a','Открыть MOGO Stickers',root);
  source.href = 'https://mogostickers.com/monopoly-go/events';
  source.target = '_blank'; source.rel = 'noopener noreferrer';
  let data = {events:[],updatedAt:null};
  let message = '', checkedAt = null, nextAttemptAt = null;
  let lastSignature = '';

  function validate(f) {
    if (!f || !Array.isArray(f.events) || f.events.length > 500) throw Error('Неверное расписание');
    const ids = new Set();
    for (const e of f.events) {
      if (!e || typeof e.id !== 'string' || ids.has(e.id) || !TYPES[e.type] ||
          typeof e.name !== 'string' || !e.name || e.name.length > 180 ||
          !/^https:\/\/mogostickers\.com\/monopoly-go\/events\/[a-z0-9-]+$/.test(e.source) ||
          !Number.isFinite(Date.parse(e.start)) || !(Date.parse(e.end) > Date.parse(e.start)) ||
          (e.durationMinutes != null && (!Number.isSafeInteger(e.durationMinutes) || e.durationMinutes <= 0 || e.durationMinutes > 1440))) throw Error('Некорректное событие');
      ids.add(e.id);
    }
    return f;
  }

  try { const saved = JSON.parse(localStorage.getItem(KEY)); if(saved) data = validate(saved); } catch {}
  function formatDate(s) { return new Date(s).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}); }
  function timeLeft(t) {
    const sec = Math.max(0, Math.ceil((t-Date.now())/1000));
    return (sec>=86400 ? Math.floor(sec/86400)+' д ' : '') + (sec>=3600 ? Math.floor(sec%86400/3600)+' ч ' : '') + Math.floor(sec%3600/60)+' мин '+sec%60+' сек';
  }
  function render(force=false) {
    const now = Date.now();
    const available = data.events.filter(e => Date.parse(e.end)>now && (kind.value==='all'||e.type===kind.value) &&
      (range.value==='active' ? Date.parse(e.start)<=now : range.value==='all'||Date.parse(e.start)<now+Number(range.value)*3600000));
    const signature = JSON.stringify([available.map(e=>[e.id,e.end,Date.parse(e.start)<=now]),kind.value,range.value,data.updatedAt,message,checkedAt,nextAttemptAt,typeof feed!=='undefined'?feed.updatedAt:null]);
    if (signature === lastSignature && !force) {
      for (const timer of list.querySelectorAll('[data-mogo-time]')) timer.textContent = (timer.dataset.active==='true'?'До конца: ':'До начала: ')+timeLeft(Number(timer.dataset.mogoTime));
      return;
    }
    lastSignature = signature;
    const age = (checkedAt || data.updatedAt) && Date.parse(checkedAt||data.updatedAt);
    status.textContent = (message ? message+' · ' : '') + (age ? 'Данные от '+formatDate(age)+(now-age>30*3600000?' · проверьте актуальность источника':'') : 'Данные ещё не получены') + (nextAttemptAt ? ' · Следующая проверка не ранее '+formatDate(nextAttemptAt) : '');
    list.replaceChildren();
    if (!available.length) node('p','Нет событий для выбранного периода. Измените фильтр или проверьте источник.',list);
    const sorted = available.sort((a,b)=>Number(Date.parse(b.start)<=now)-Number(Date.parse(a.start)<=now)||Date.parse(a.start)-Date.parse(b.start));
    for (const e of sorted) {
      const active = Date.parse(e.start)<=now;
      const item = node('details',undefined,list);
      item.style.cssText = 'border-top:1px solid #344456;padding:10px 0;';
      const title = node('summary',e.name+' · '+(active?'сейчас':formatDate(e.start)),item);
      title.style.color = active?'#69d6ae':'inherit';
      node('p',TYPES[e.type]+' · '+(active?'Активно':'Предстоящее'),item);
      node('p',formatDate(e.start)+' — '+formatDate(e.end),item);
      const timer = node('small',(active?'До конца: ':'До начала: ')+timeLeft(Date.parse(active?e.end:e.start)),item);
      timer.dataset.mogoTime = String(Date.parse(active?e.end:e.start));
      timer.dataset.active = String(active);
      if (e.durationMinutes) node('p','Бонус после входа в игру: '+e.durationMinutes+' мин.',item);
      const link = node('a','Подробнее у источника',item);
      link.href=e.source; link.target='_blank';link.rel='noopener noreferrer';
      if (e.type==='main'||e.type==='tournament') {
        const match = typeof events==='function' && events().find(x=>x.type===e.type && x.name===e.name && Date.parse(x.start)===Date.parse(e.start) && x.levels.length);
        if (match) {
          const b = node('button','Награды и расчёт этапа',item);
          b.type='button';
          b.onclick=()=>{ eventTab=match.type;selectedEvents[match.type]=match.id;if(eventState(match)!=='Активно')showAll=true;saveEventNav();renderEvents();document.getElementById('eventCards').scrollIntoView({block:'start',behavior:'smooth'}); };
        } else node('p','Таблица наград ещё не загружена.',item);
      }
    }
  }

  async function load() {
    reload.disabled=true;
    try {
      const r=await fetch('./mogo-schedule.json',{cache:'no-store'});
      if(!r.ok)throw Error('HTTP '+r.status);
      const next=validate(await r.json());
      if(next.events.length || !data.events.length) {
        data=next;
        try { localStorage.setItem(KEY,JSON.stringify(next)); } catch {}
      }
      message='Расписание доступно';
      try {
        const sr=await fetch('./source-status.json',{cache:'no-store'});
        if(sr.ok) {
          const report=await sr.json();
          const sourceStatus=report.sources?.MOGO?.status;
          checkedAt=report.sources?.MOGO?.checkedAt||null;
          nextAttemptAt=report.sources?.MOGO?.nextAttemptAt||null;
          message=({disabled:'Источник не включён',partial:'Часть наград недоступна',error:'Ошибка источника — сохранены последние данные',schedule:'Суточная синхронизация завершена',checking:'Выполняется суточная синхронизация'})[sourceStatus]||message;
        }
      } catch {}
    } catch { message='Нет связи с календарём — сохранённые данные'; }
    finally { reload.disabled=false; render(true); }
  }
  kind.onchange=range.onchange=()=>render(true);
  reload.onclick=async()=>{if(typeof loadEvents==='function')await loadEvents(); await load();};
  render(true);
  load();
  setInterval(load,30*60*1000);
  setInterval(()=>{if(!page.hidden && root.open)render()},1000);
  window.addEventListener('focus',()=>render(true));
})();
