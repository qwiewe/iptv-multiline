# IPTV-API 3.1.0 overlay, modified 2026-12-27. See LICENSE.
"""Quality check for IPTV-API. No media files or source addresses are logged."""
import asyncio, collections, hashlib, ipaddress, json, os, socket, sqlite3, statistics, time
from urllib.parse import urljoin, urlsplit, parse_qs
from time import monotonic
import aiohttp, m3u8
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver
from utils.requests.tools import headers as default_headers

def key(url):
    return hashlib.sha256(url.encode()).hexdigest()[:32]

def public(ip):
    x=ipaddress.ip_address(ip)
    return x.is_global and not x.is_multicast
class PublicResolver(AbstractResolver):
    def __init__(self): self.inner=ThreadedResolver()
    async def resolve(self,host,port=0,family=socket.AF_INET):
        answers=await self.inner.resolve(host,port,family)
        if not answers or not all(public(x['host']) for x in answers): raise OSError('address')
        return answers
    async def close(self): await self.inner.close()

def allowed(url):
    if not isinstance(url,str) or any(c.isspace() or c=='\\' for c in url):return False
    try:u=urlsplit(url);u.port
    except (TypeError,ValueError):return False
    if not u.hostname or u.scheme not in ('http','https') or u.username or u.password or '%' in u.hostname: return False
    try: return public(u.hostname)
    except ValueError: return '.' in u.hostname and not u.hostname.endswith(('.local','.lan','.internal'))

async def fetch(session,url,head,media=False):
    if not allowed(url): raise ValueError('address')
    async with session.get(url,headers=head,allow_redirects=False,timeout=aiohttp.ClientTimeout(total=4.5)) as r:
        if r.status in (301,302,303,307,308): return ('redirect',urljoin(url,r.headers['Location']))
        if r.status!=200: raise ValueError('http')
        data=bytearray()
        async for part in r.content.iter_chunked(32768):
            data.extend(part)
            if media and ((len(data)>=768*1024 and r.content_length) or len(data)>=3*1024*1024): break
            if not media and len(data)>512*1024: raise ValueError('manifest size')
        if media:
            if len(data)<4096 or data[:128].lstrip().startswith((b'<',b'{',b'#EXTM3U')): raise ValueError('media')
            return 'data',(len(data), r.content_length or len(data))
        if b'#EXTM3U' not in data[:40]: raise ValueError('not hls')
        return 'data',data.decode('utf-8','replace')

async def read(session,url,head,media=False):
    for _ in range(4):
        kind,val=await fetch(session,url,head,media)
        if kind=='data': return url,val
        if urlsplit(val).netloc!=urlsplit(url).netloc:
            head={k:v for k,v in head.items() if k.lower()=='user-agent'}
        url=val
    raise ValueError('redirect')

async def manifest(s,url,head):
    for _ in range(3):
        base,raw=await read(s,url,head)
        pl=m3u8.loads(raw)
        if pl.playlists:
            url=urljoin(base,max(pl.playlists,key=lambda v:v.stream_info.bandwidth or 0).uri)
            continue
        if not pl.segments: raise ValueError('empty')
        seg=pl.segments[-1]
        return base,pl,(pl.media_sequence,seg.uri,seg.byterange,len(pl.segments))
    raise ValueError('nested')

async def measure(s,sem,url,info,sample):
    head={k:v for k,v in {**default_headers,**(info.get('headers') or {})}.items() if k.lower() in ('user-agent','referer','origin','accept')}
    result={'state':'unknown'}
    try:
        async with sem:
            start=monotonic()
            async with asyncio.timeout(8):
                base,pl,mark=await manifest(s,url,head)
            initial=monotonic()
            result['start']=round(initial-start,3)
            if pl.is_endlist: return {'state':'ended'}
            wait=max(14,min(45,(pl.target_duration or 8)*2.6))
            if sample and len(pl.segments)>=2:
                ratios=[]
                for seg in pl.segments[-2:]:
                    if seg.byterange or not seg.duration: continue
                    try:
                        t=monotonic()
                        async with asyncio.timeout(5):
                            _,(n,total)=await read(s,urljoin(base,seg.uri),head,True)
                        ratios.append(round(seg.duration/((monotonic()-t)*max(1,total/n)),2))
                    except Exception:
                        result['block']=True
                        break
                if ratios: result['margin']=min(ratios)
        await asyncio.sleep(max(0,wait-(monotonic()-initial)))
        async with sem:
            async with asyncio.timeout(8):
                _,pl2,mark2=await manifest(s,url,head)
            result['state']='live' if mark2!=mark else 'static'
        if result['state']=='static':
            await asyncio.sleep(min(14,wait/2))
            async with sem:
                async with asyncio.timeout(8):
                    _,_,mark3=await manifest(s,url,head)
                if mark3!=mark: result['state']='live'
    except Exception:
        result['state']='error'
    return result

async def inspect(items,priority,workers=3):
    sem=asyncio.Semaphore(workers)
    resolver=PublicResolver()
    try:
        conn=aiohttp.TCPConnector(resolver=resolver,limit=workers,limit_per_host=2,ttl_dns_cache=90)
        async with aiohttp.ClientSession(connector=conn,cookie_jar=aiohttp.DummyCookieJar(),trust_env=False) as s:
            async def one(url):
                if '.m3u8' not in url.lower() or not allowed(url): return {}
                return await measure(s,sem,url,items[url],url in priority)
            pairs=list(items)
            tasks=[asyncio.create_task(one(url)) for url in pairs]
            if not tasks:return {}
            try:
                _,pending=await asyncio.wait(tasks,timeout=1120)
                for task in pending:task.cancel()
                results=await asyncio.gather(*tasks,return_exceptions=True)
            finally:
                for task in tasks:
                    if not task.done():task.cancel()
            return {key(u):v for u,v in zip(pairs,results) if isinstance(v,dict) and v}
    finally: await resolver.close()

DB='file:output/data/channel_results.db?mode=ro'
def history(omit=None):
    hist=collections.defaultdict(list)
    with sqlite3.connect(DB,uri=True,timeout=4) as db:
        runs=db.execute("select run_id from runs where status='success' and run_id!=? order by started_at desc limit 8",(omit or '',)).fetchall()
        for (run,) in runs:
            seen=set()
            for u,v,s,d,res in db.execute("""select p.url,m.valid,m.speed,m.delay,m.resolution from candidate_measurements m join candidate_pool p using(channel_key,result_key) where m.run_id=?""",(run,)):
                if u not in seen:hist[u].append((v,s or 0,d or 0,res))
                seen.add(u)
    return hist

def expired(url):
    args=parse_qs(urlsplit(url).query)
    for field in ('txTime','wsTime','expire','expires'):
        try:
            stamp=int(args[field][0],16 if field in ('txTime','wsTime') else 10)
            if 1500000000<stamp<time.time()+120:return True
        except (KeyError,ValueError,IndexError): pass
    return False

def evaluate(item,hist,checks):
    url=item['url']
    host=urlsplit(url).hostname or ''
    q=checks.get(key(url),{})
    state=q.get('state')
    if item.get('origin') in ('whitelist','hls'): return (0,1000)
    if expired(url) or host in ('www.youtube.com','youtu.be','youtube.com','m.youtube.com') or state in ('static','ended'):return (4,0)
    if item.get('_retry_only') and (state!='live' or q.get('block') or q.get('margin',0)<1.6 or q.get('start',10)>2):
        return (4,0)
    prev=hist.get(url,[])
    good=sum(1 for v,_,_,_ in prev if v)
    rate=(good+2)/(len(prev)+3)
    speed=item.get('speed') or 0
    delay=max((item.get('delay') or 0)/1000,q.get('start',0))
    res=item.get('resolution') or ''
    try:height=int(res.split('x')[1])
    except Exception: height=0
    goal=1.65 if height>=1600 else .85 if height>=900 else .50 if height>=700 else .33
    med=statistics.median([s for _,s,_,_ in prev]+[speed])
    m=q.get('margin')
    # When segment timing is available, compare against the actual media bitrate.
    headroom=min(m,5)/5 if m is not None else min(1,(.55*speed+.45*med)/(goal*2.0))
    score=33*rate+28*headroom+12*min(med/goal,1)+10*min(speed/goal,1)+9*min(height/1080,1)+8/(1+delay)
    if state=='live': score+=5
    if state=='error' or q.get('block') or (m is not None and m<1.05):return (3,score)
    if not height or delay>1.8 or (m is not None and m<1.45) or (len(prev)>=4 and rate<.46):return (2,score)
    if (m is None and speed<goal*.9) or (m is not None and m<2) or delay>1 or (len(prev)>=4 and rate<.65):return (1,score)
    return (0,score)

def select(rows,hist,checks):
    def sort_key(row):
        tier,score=evaluate(row,hist,checks)
        # Prefer measured HD only among routes with comparable playback stability.
        try: height=int((row.get('resolution') or '0x0').split('x')[1])
        except Exception:height=0
        if tier<=1 and checks.get(key(row['url']),{}).get('state')=='live':
            score+=12 if height>=1080 else 7 if height>=720 else 0
        return tier,-score
    return sorted((r for r in rows if evaluate(r,hist,checks)[0]<3 and not expired(r['url'])),key=sort_key)

def apply_quality(data,hist,checks):
    stats=collections.Counter()
    for group in data.values():
        for name,rows in list(group.items()):
            if not rows:continue
            chosen=select(rows,hist,checks)
            stats['before']+=len(rows)
            stats['after']+=len(chosen)
            stats['changed']+=bool(chosen and chosen[0]['url']!=rows[0]['url'])
            stats['hidden']+=not chosen
            if chosen:stats['tier'+str(evaluate(chosen[0],hist,checks)[0])]+=1
            for row in chosen:row.pop('_retry_only',None)
            group[name]=chosen
    return dict(stats)

async def confirm_close_calls(data,hist,checks):
    # A burst at the beginning of a segment may overstate sustained throughput.
    candidates={}
    for group in data.values():
        for name,rows in group.items():
            if len(rows)<2:continue
            ordered=select(rows,hist,checks)
            if not ordered:continue
            first=checks.get(key(ordered[0]['url']),{})
            if name!='CCTV-1' and not (first.get('block') or first.get('margin',10)<1.5): continue
            for row in ordered[:5]:
                url=row['url']
                if checks.get(key(url),{}).get('state')=='live':candidates[url]=row
    if not candidates:return
    resolver=PublicResolver()
    sem=asyncio.Semaphore(2)
    try:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(resolver=resolver,limit=2),cookie_jar=aiohttp.DummyCookieJar(),trust_env=False) as session:
            async def check(url):
                async with sem:
                    head={'User-Agent':default_headers['User-Agent']}
                    try:
                        async with asyncio.timeout(21):
                            base,pl,_=await manifest(session,url,head)
                            ratios=[]
                            for seg in pl.segments[-3:]:
                                target=urljoin(base,seg.uri)
                                if not allowed(target) or seg.byterange or not seg.duration:return
                                start=monotonic()
                                async with session.get(target,headers=head,allow_redirects=False,timeout=aiohttp.ClientTimeout(total=7)) as r:
                                    if r.status in (301,302,303,307,308):return
                                    if r.status!=200:raise ValueError()
                                    size=0
                                    async for chunk in r.content.iter_chunked(65536):
                                        size+=len(chunk)
                                        if size>12*1024*1024:return
                                    if size<4096:raise ValueError()
                                ratios.append(seg.duration/(monotonic()-start))
                            if len(ratios)>=2:
                                result=checks[key(url)]
                                result.pop('block',None)
                                result['margin']=min(ratios)
                    except Exception:
                        checks[key(url)]['block']=True
            await asyncio.gather(*(check(u) for u in list(candidates)[:32]))
    finally:await resolver.close()

async def finalize(data):
    ordered=sorted(((name,rows) for group in data.values() for name,rows in group.items()),key=lambda item:not (item[0].startswith('CCTV') or '卫视' in item[0]))
    items={row["url"]:row for name,rows in ordered for row in rows}
    # preserve priority for national channels in the bounded retest

    if not items:return
    hist=await asyncio.to_thread(history)
    checks=await inspect(items,set(items),workers=3)
    try:
        async with asyncio.timeout(240):
            await confirm_close_calls(data,hist,checks)
    except TimeoutError:pass
    stats=apply_quality(data,hist,checks)
    print('直播质量复核',stats,dict(collections.Counter(v['state'] for v in checks.values())),flush=True)
