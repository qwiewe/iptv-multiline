# IPTV-API 3.1.0 overlay, modified 2026-12-27. See LICENSE.
import re,json,sqlite3,concurrent.futures,requests,os,time,ipaddress,socket
from urllib.parse import urlsplit,quote
from pathlib import Path
from collections import defaultdict
from utils.live_quality import allowed,public,expired
def feeds(filename):
    file=Path('config')/filename
    if not file.is_file():return []
    values=[]
    for line in file.read_text(encoding='utf-8-sig').splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+',line) or '..' in line:
            raise ValueError('Invalid public repository path')
        values.append('https://raw.githubusercontent.com/'+line)
    return list(dict.fromkeys(values))[:32]
def focus(n):return n.startswith('CCTV') or n.endswith('卫视')
def get(u):
    with requests.get(u,stream=True,timeout=(4,9),allow_redirects=False) as r:
        if r.status_code!=200:raise ValueError()
        data=bytearray()
        for part in r.iter_content(65536):
            data.extend(part)
            if len(data)>5000000:raise ValueError()
        return data.decode('utf-8-sig','replace')
def norm(n):
    n=re.sub(r'\s*\(\d+p\).*','',n.strip())
    n=re.sub('[- ]','',n).upper().replace('＋','+')
    n=re.sub(r'(?:超高清|高清|蓝光|FHD|HD|1080P|720P|标清)+$','',n)
    n=re.sub(r'^(CCTV(?:1[0-7]|[1-9])\+?)(?:综合|财经|综艺|中文国际|体育赛事|体育|电影|国防军事|电视剧|纪录|科教|戏曲|社会与法|新闻|少儿|音乐|奥林匹克|农业农村)$',r'\1',n)
    return n
def read(u):
    try:
        s=get(u)
        if not s.lstrip().startswith('#EXTM3U'):return {}
        rows=defaultdict(list);n=''
        for l in s.splitlines():
            l=l.strip()
            if l.startswith('#EXTINF:'):n=norm(l.rsplit(',',1)[-1])
            elif n and l.startswith(('https://','http://')):
                try:
                    if len(l)<1024 and not re.search(r'[\s,$|#\\]',l) and allowed(l) and urlsplit(l).path.lower().endswith('.m3u8') and not expired(l):rows[n].append(l)
                except Exception:pass
                n=''
        return rows
    except Exception:return {}
def refresh(write=True):
    lists=feeds('extra-v4.txt')
    if not lists:return
    dest=Path('config/local/candidate-auto.txt')
    if write and dest.exists() and time.time()-dest.stat().st_mtime<10800:return
    names={norm(v):v for v in reversed(Path('config/user_demo.txt').read_text().splitlines()) if v and not v.startswith('#') and ',' not in v}
    known=set(Path('config/subscribe.txt').read_text().splitlines())
    if not Path('output/data/channel_results.db').exists():return
    db=sqlite3.connect('file:output/data/channel_results.db?mode=ro',uri=True)
    existing={v for v, in db.execute("select url from channel_results where origin='subscribe'")}
    prev={u:(valid,res or '') for u,valid,res in db.execute("select url,valid,resolution from channel_results where origin='local' and tested_at is not null")}
    db.close()
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        lists=[u for u in lists if u not in known]
        data=list(pool.map(read,lists))
        print('新增清单解析',sum(bool(x) for x in data[-17:]),flush=True)
    candidates=defaultdict(dict)
    for group in data:
        for n,urls in group.items():
            if n in names:
                for u in urls:
                    if u not in existing:candidates[n].setdefault(urlsplit(u).hostname,u)
    counts=defaultdict(int)
    result=Path('output/result.m3u')
    for l in (result.read_text().splitlines() if result.exists() else []):
        if l.startswith('#EXTINF:'):counts[norm(l.rsplit(',',1)[-1])]+=1
    import random
    rng=random.Random(int(time.time()//14400))
    order=sorted(candidates,key=lambda n:(0 if n.startswith('CCTV') or n.endswith('卫视') else 1 if counts[n]<2 else 2,rng.random()))
    choices={n:list(candidates[n].items()) for n in order}
    for opts in choices.values():
        rng.shuffle(opts)
        opts.sort(key=lambda p:(0 if prev.get(p[1],(0,))[0] else 2 if p[1] in prev else 1,not bool(re.search('1080|hd|fhd',p[1],re.I))))
    ranked=[n for n in order if focus(n)]
    other=[n for n in order if not focus(n)]
    selected=[];cache={}
    for i,batch in [(i,ranked) for i in range(5)]+[(0,other),(1,other)]:
        for n in batch:
            if focus(n) and len(selected)>=220:break
            options=choices[n]
            if len(options)<=i:continue
            h,v=options[i]
            if h not in cache:
                try:
                    ipaddress.IPv4Address(h)
                    cache[h]=public(h)
                except ValueError:
                    if not re.fullmatch(r'[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',h) or len(cache)>260:continue
                    try:
                        addrs=socket.getaddrinfo(h,None,socket.AF_INET)
                        cache[h]=bool(addrs) and all(public(a[4][0]) for a in addrs)
                    except Exception:cache[h]=False
            if cache[h]:selected.append(names[n]+','+v)
            if len(selected)>=320:break
        if len(selected)>=320:break
    print('自动发现',len(lists),'清单',sum(map(bool,data)),'可解析',len(selected),'候选',len({l.split(",")[0] for l in selected}),'频道',flush=True)
    print('央视卫视候选',sum(focus(norm(l.split(',')[0])) for l in selected),flush=True)
    if write and selected and sum(map(bool,data))>=min(2,len(lists)) and (not dest.exists() or len(selected)>=len(dest.read_text().splitlines())*.5):
        dest.parent.mkdir(exist_ok=True)
        tmp=dest.with_suffix('.tmp')
        tmp.write_text('\n'.join(selected)+'\n')
        tmp.chmod(0o600);os.replace(tmp,dest)
    return selected
if __name__=='__main__':refresh(False)
