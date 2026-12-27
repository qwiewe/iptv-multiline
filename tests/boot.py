"""Run inside a disposable test container with networking disabled."""
import os
import subprocess
from time import sleep
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from utils.config import config
assert config.speed_test_mode=='full' and not config.open_epg
assert config.update_interval==4 and config.output_urls_limit==8
assert Path('config/subscribe.txt').read_text()==''
assert Path('config/local.txt').read_text()==''
assert not Path('output/result.m3u').exists()
os.environ.update(IPTV_API_SKIP_VERSION_CHECK='1',PLAYLIST_BASE_URL='http://127.0.0.1:8080')
p=subprocess.Popen(['python','-m','gunicorn','service.app:app','-b','127.0.0.1:5180','--workers=1'])
try:
    for _ in range(50):
        try:
            urlopen('http://127.0.0.1:5180/m3u',timeout=1)
        except HTTPError as e:
            assert e.code==503,e.code
            break
        except OSError:
            sleep(.15)
    else:
        raise RuntimeError('Service not ready')
    Path('output/result.m3u').write_text('#EXTM3U\n#EXTINF:-1,Demo\nhttps://a.example.invalid/live.m3u8\n')
    body=urlopen('http://127.0.0.1:5180/m3u',timeout=2).read().decode()
    assert '/watch/' in body and 'a.example.invalid' not in body
    print('PASS empty state, full speed test configuration, real HTTP playlist')
finally:
    p.terminate()
    p.wait(timeout=10)
