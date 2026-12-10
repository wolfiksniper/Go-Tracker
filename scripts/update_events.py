"""Public Wiki parser. Run only with permission; obey robots.txt and stop on errors."""
import datetime as dt, json, os, re, time, urllib.request, urllib.robotparser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup
BASE='https://monopolygo.wiki'
AGENT='GOTracker/2.1'
UTC=dt.timezone.utc

def links(soup, pattern):
    return list(dict.fromkeys(urljoin(BASE,a['href']) for a in soup.select('a[href]') if re.fullmatch(pattern,urlsplit(urljoin(BASE,a['href'])).path,re.I) and urlsplit(urljoin(BASE,a['href'])).netloc=='monopolygo.wiki'))

def parse(html,url):
    soup=BeautifulSoup(html,'html.parser')
    name=soup.h1.get_text(' ',strip=True)
    text=soup.get_text(' ',strip=True)
    kind='tournament' if 'tournament' in name.lower() or '_TN_' in url else 'main' if re.search(r'\b(Banner|Main Event)\b',text[:500],re.I) or '_BN_' in url else None
    if not kind: raise ValueError('Unknown event type')
    # Event detail page displays UTC; require explicit machine timestamps when available.
    times=[x.get('datetime') for x in soup.select('time[datetime]')]
    dates=[]
    for t in times:
        try:
            v=dt.datetime.fromisoformat(t.replace('Z','+00:00'))
            if v.tzinfo: dates.append(v.astimezone(UTC))
        except ValueError: pass
    if len(dates)>=2 and dates[1]>dates[0]: start,end=dates[:2]
    else:
        m=re.search(r'([A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2} [AP]M)\s*[-–—]\s*([A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2} [AP]M)',text)
        year=re.search(r'/\d{4}(20\d{2})_',url)
        if not m or not year: raise ValueError('Missing dates')
        # Explicit operator configuration: never silently assume the site's timezone.
        from zoneinfo import ZoneInfo
        zone=ZoneInfo(os.environ.get('WIKI_TIMEZONE','UTC'))
        start,end=[dt.datetime.strptime(x+' '+year[1],'%b %d, %I:%M %p %Y').replace(tzinfo=zone).astimezone(UTC) for x in m.groups()]
        if end<start and start.month==12 and end.month==1: end=end.replace(year=end.year+1)
    if end<=start: raise ValueError('Invalid dates')
    levels=[]; previous=0
    for li in soup.select('li'):
        t=li.get_text(' ',strip=True)
        m=re.match(r'Milestone\s+(\d+)\s+([\d,]+)\s+total points\s*(.+)',t,re.I)
        if not m: continue
        n,total,reward=int(m[1]),int(m[2].replace(',','')),m[3]
        if n!=len(levels)+1 or total<=previous: raise ValueError('Invalid milestone sequence')
        reward=re.sub(r'Set map number to calculate','',reward).strip()
        reward=re.sub(r'Event-dependent',' (при активном событии)',reward,flags=re.I)
        reward=re.sub(r'otherwise','иначе',reward,flags=re.I)
        row={'level':n,'goal':total-previous,'reward':reward,'dice':0,'tokens':0}
        for k,pat in [('dice','Rolls'),('tokens','Partner Tokens')]:
            match=re.search(r'([\d,]+)\s*×\s*'+pat,reward,re.I)
            if match: row[k]=int(match[1].replace(',',''))
        if 'иначе' in reward: row['dice']=0 # conditional fallback is not guaranteed
        for a,b in [('Partner Tokens','жетонов партнёров'),('Rolls','кубиков'),('Sticker Pack','набор наклеек'),('Cash Boost','Cash Boost'),('Cash','деньги')]:
            reward=re.sub(r'\b'+a+r'\b',b,reward,flags=re.I)
        row['reward']=reward; levels.append(row); previous=total
    count=re.search(r'View all\s+(\d+)\s+milestones',text,re.I)
    if not count or len(levels)!=int(count[1]): raise ValueError('Incomplete milestones')
    return dict(id=urlsplit(url).path.split('/')[-1],name=name,type=kind,start=start.isoformat(),end=end.isoformat(),source=url,levels=levels)

def main():
    if os.environ.get('WIKI_ALLOWED')!='true': print('Set WIKI_ALLOWED=true after confirming permission'); return
    rp=urllib.robotparser.RobotFileParser(BASE+'/robots.txt'); rp.read()
    def fetch(url):
        if not rp.can_fetch(AGENT,url): raise RuntimeError('robots.txt disallows '+url)
        time.sleep(max(2,rp.crawl_delay(AGENT) or 0))
        with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':AGENT}),timeout=30) as r:
            return r.read(5_000_000).decode('utf-8')
    articles=links(BeautifulSoup(fetch(BASE+'/tag/events'),'html.parser'),r'/todays-events-[^/]+/?')[:4]
    if not articles: raise RuntimeError('No daily articles')
    urls=set()
    for a in articles: urls.update(links(BeautifulSoup(fetch(a),'html.parser'),r'/events/[^/]+/?'))
    p=Path('events.json'); old=json.loads(p.read_text()); events={e['id']:e for e in old['events']}; found=0
    for url in sorted(urls):
        try:
            e=parse(fetch(url),url); events[e['id']]=e; found+=1
        except ValueError as exc: print(url,exc)
    if not found: raise RuntimeError('No valid event tables; previous database preserved')
    now=dt.datetime.now(UTC); data=[e for e in events.values() if dt.datetime.fromisoformat(e['end'].replace('Z','+00:00'))>now-dt.timedelta(days=2)]
    if data!=old['events']:
        tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps({'updatedAt':now.isoformat(),'events':data},ensure_ascii=False,indent=2)+'\n'); tmp.replace(p)
if __name__=='__main__': main()
