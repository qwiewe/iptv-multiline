"""No real subscriptions, playback history or network requests."""
import os
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
os.environ.update(IPTV_API_SKIP_VERSION_CHECK='1',PLAYLIST_BASE_URL='http://example.invalid:8080')
os.environ.pop('EXPOSE_ALL',None)
from service import app as web
from utils import live_quality as q, discover
from types import SimpleNamespace as Obj
from urllib.parse import urlsplit

a,b,c=['https://'+x+'.example.invalid/demo.m3u8' for x in ('a','b','c')]
dead=c+'?expire=1600000000'
assert q.expired(dead) and not q.expired(a)
assert not q.allowed('http://127.0.0.1/test')
assert not q.allowed('file:///demo')
assert not q.allowed('http://[broken')
assert discover.norm('CCTV-1 综合 HD')=='CCTV1'
assert asyncio.run(web.pick([dead,a]))==a
assert asyncio.run(web.pick([dead])) is None
rows=[dict(url=x,resolution='1920x1080',speed=2,delay=100) for x in (a,b,c,dead)]
checks={q.key(a):dict(state='static'),q.key(b):dict(state='live',margin=3,start=.1),q.key(c):dict(state='live',margin=1.25,start=1.6)}
assert [r['url'] for r in q.select(rows,{},checks)]==[b,c]
def playlist(items):
    return '#EXTM3U\n'+''.join(f'#EXTINF:-1 group-title="demo",CCTV-1\n{u}\n' for u in items)
with TemporaryDirectory() as tmp:
    path=Path(tmp)/'list.m3u'
    with patch.object(web,'config',Obj(final_file=str(path))):
        client=web.app.test_client()
        assert client.get('/m3u').status_code==503
        path.write_text(playlist([a,b,b,dead]))
        grouped=client.get('/m3u')
        assert grouped.status_code==200 and grouped.text.count('#EXTINF:')==1
        assert not any(x in grouped.text for x in (a,b,dead))
        assert len(next(iter(web.catalog(web.current())[1].values())))==2
        assert client.get('/all.m3u').status_code==404 and client.get('/log').status_code==404
        with patch.dict(os.environ,EXPOSE_ALL='1'):
            assert a in client.get('/all.m3u').text
        route=urlsplit(grouped.text.splitlines()[-1]).path
        path.write_text(playlist([b]))
        response=client.get(route)
        assert response.status_code==302 and response.location==b
        assert client.get('/watch/'+'0'*24+'.m3u8').status_code==404
print('PASS rendering, failover, duplicate removal, expiry, private input, ranking, endpoint isolation and redirect')
