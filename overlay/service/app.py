# IPTV-API 3.1.0 overlay, modified 2026-12-27. See LICENSE.
import argparse
import ctypes
import ipaddress
import os
import socket
import sys
import threading
import time

sys.path.append(os.path.dirname(sys.path[0]))
from flask import Flask, cli as flask_cli, send_from_directory, make_response, request, jsonify, Response
from utils.tools import get_result_file_content, resource_path, get_public_url, get_version_info
from utils.config import config
from utils.resources import bundled_resource_path
import utils.constants as constants
import atexit
from service.rtmp import start_rtmp_service, stop_rtmp_service, app_rtmp_url, hls_temp_path, STREAMS_LOCK, \
    hls_running_streams, start_hls_to_rtmp, start_hls_to_rtmp_async, hls_last_access, HLS_IDLE_TIMEOUT, \
    HLS_WAIT_TIMEOUT, HLS_WAIT_INTERVAL, stop_all_streams, stop_stream, stream_capacity_snapshot
import logging
from utils.i18n import t
from utils.rtmp_runtime import install_rtmp_runtime, rtmp_runtime_status
from utils.run_state import read_run_state
from utils.version_check import log_new_version_if_available, start_version_log_monitor
from werkzeug.utils import secure_filename
import mimetypes

import re
from urllib.parse import urlsplit
from collections import defaultdict
groups='央视综合 卫视频道 央视频道精选 新闻财经 电影电视剧 体育赛事 少儿动画 纪录科教 音乐戏曲 港澳频道 台湾频道 广东本地 云南本地 浙江本地 华东地方 华北华中 东北地方 西南地方 西北地方 其他地方 国际频道'.split()
groups[0]='央视主频道'
groups[2]='央视专题'
def classify(n,g):
    def hit(pattern):return re.search(pattern,n,re.I)
    if hit(r'^CCTV-([1-9]|1[0-7])\+?$'):return 0
    if hit('凤凰|Phoenix |TVB News|TVBS|Now财经|有线新闻|TVBS|中天新闻|寰宇新闻|RTHK|Jade|HOY TV|ViuTV|TDM-|莲花卫视|翡翠|明珠|澳门|香港|澳門|东森|民视|中视|台湾|台视|TTV |FTV |CTV |PTS |Taiwan|SET News|DaAi|Hakka TV|Indigenous TV|Congress Channel|TVB|纬来|無綫|无线新闻|美亚|美亞'):
        if hit('电影|剧场|星河'):return 4
        if hit('体育'):return 5
        return 10 if hit('TVBS|中天|寰宇|东森|民视|中视|台湾|台视|TTV |FTV |CTV |PTS |Taiwan|SET News|DaAi|Hakka TV|Indigenous TV|Congress Channel') else 9
    if hit('卫视|Guangdong Satellite|Nei Monggol TV|Ando TV|Kangba TV'):return 1
    if hit('体育|篮球|足球|网球|台球|高尔夫|Billiards|Golf|Football|Sports|电竞|游戏风云') or '体育' in g:return 5
    if hit('CHC|电影|影視|影视|影院|剧场|剧院|剧集|Theater|Movies?|人在囧途|大时代|寒战|封神榜|药神|拆弹专家|让子弹飞|长影频道|KIX|双河影|China Movie') or '影视' in g:return 4
    if hit('少儿|卡通|动画|儿童|Cartoon|BabyFirst|Kids|金鹰卡通') or '少儿' in g:return 6
    if hit('音乐|戏曲|梨园|Music|春晚|演唱会'):return 8
    if hit('纪录|纪实|科教|教育|地理|Nature|Geography|CETV|科技|动物|宠物|Pet Club|Discovery'):return 7
    if hit('^CCTV'):return 2
    if hit('CGTN|财经|第一财经|中国蓝新闻|TV BRICS|VoA|NTD |新闻台|News Network'):return 3
    if hit('广东|广州|深圳|珠江|番禺|东莞|Dongguan|佛山|珠海|汕头|惠州|中山|江门|南方|南国都市') or '广东' in g:return 11
    if hit('云南|昆明|大理|Dali TV|Chuxiong|易门|通海|红河|曲靖|丽江|玉溪|楚雄|保山|西双版纳|普洱'):return 12
    if hit('浙江|Zhejiang|之江|湖州|嘉兴|海宁|绍兴|杭州|宁波|义乌|温州|台州|象山|金华|萧山|龙泉|缙云|上虞|龙游|嵊泗'):return 13
    if hit('上海|江苏|苏州|福建|山东|安徽|江西|晋江|芜湖|镇江|句容|固镇|常熟|广德|滨海|福州|南京|无锡|济南|青岛|QTV|铜陵|靖江|厦门|东方|Dragon TV'):return 14
    if hit('北京|天津|河北|山西|内蒙|河南|湖南|湖北|赤峰|万荣|太谷|大宁|长子|Hunan|Yichang|Chifeng|津南|新野|永城|荥阳|宜昌|郑州|长沙|武汉|江夏|黄石|晋城'):return 15
    if hit('东北|辽宁|吉林|黑龙江|哈尔滨|长春|沈阳|大连|七台河|白山|长白山|东丰|九台|双辽|延边|德惠|敦化|柳河|桦甸|梅河口|汪清|甘南县|磐石|舒兰|辉南|通化|珲春|靖宇|龙井|Harbin|Siping|Tonghua|Baicheng'):return 16
    if hit('四川|广安|重庆|西藏|贵州|万州|乐至|井研|仁寿|剑阁|名山|夹江|广元|朝天|璧山|甘孜|荥经|铜梁|雅安|青川|江津|金川|旺苍|成都|遵义'):return 17
    if hit('新疆|宁夏|甘肃|青海|陕西|伊犁|兵团|可克达拉|嘉峪关|天祝|奎屯|张掖|永昌|渭源|玛纳斯|白银|西峰|Xinjiang|Lanzhou|兰州|西安|银川'):return 18
    if hit('Guangxi|广西|海南|南宁|来宾|北海|柳州|三亚|广安|综合|都市|公共|民生|电视台|乡村|新闻|本地') or '地方' in g:return 19
    if hit('[a-z]|海外|国际|环球'):return 20
    return 19
def regroup(raw):
    buckets=[defaultdict(list) for _ in groups]
    pre,*blocks=raw.split('#EXTINF:')
    for block in blocks:
        lines=block.strip().splitlines()
        if len(lines)<2:continue
        meta,_,name=lines[0].rpartition(',')
        g=re.search('group-title="([^"]*)"',meta)
        if len(lines)<2 or not name or not q.allowed(lines[-1]) or q.expired(lines[-1]):continue
        idx=classify(name,g[1] if g else '')
        lines[0]='#EXTINF:'+re.sub('group-title="[^"]*"','group-title="'+groups[idx]+'"',meta)+','+name
        buckets[idx][name].append(lines)
    out=[pre.rstrip()];txt=[]
    for i,b in enumerate(buckets):
        if not b:continue
        txt.append(groups[i]+',#genre#')
        names=list(b)
        if i==0:names.sort(key=lambda n:(int(n[5:].rstrip('+')),n.endswith('+')))
        for name in names:
            for lines in b[name]:
                out.extend(lines);txt.append(name+','+lines[-1])
    return '\n'.join(out)+'\n','\n'.join(txt)+'\n'

_original_file=get_result_file_content
def get_result_file_content(path=None,show_content=False,file_type=None):
    if path in (config.final_file,constants.ipv4_result_path,constants.ipv6_result_path) and file_type in ('m3u','txt'):
        f=os.path.splitext(path)[0]+'.m3u'
        if os.path.isfile(f) and os.path.getsize(f):
            try:
                with open(f,encoding='utf8') as stream:raw=stream.read()
                if raw.startswith('#EXTM3U') and '#EXTINF:' in raw:
                    m,t=regroup(raw)
                    if path==config.final_file and file_type=='m3u':
                        m=catalog(m)[0]
                    response=Response(m if file_type=='m3u' else t,content_type='audio/x-mpegurl; charset=utf-8' if file_type=='m3u' else 'text/plain; charset=utf-8')
                    response.cache_control.no_cache=True
                    response.add_etag()
                    return response.make_conditional(request)
            except Exception as exc:
                return Response(status=503)
        if path==config.final_file and file_type=='m3u':return Response(status=503)
    return _original_file(path,show_content,file_type)
app = Flask(__name__)

# Serve only the playback endpoints. Keep administrative and log routes private.
@app.before_request
def playlist_only():
    if request.path not in ('/m3u','/all.m3u') and not re.fullmatch(r'/watch/[0-9a-f]{24}\.m3u8',request.path):
        return Response(status=404)

import asyncio,hashlib,time as clock
from flask import redirect
from utils import live_quality as q
from urllib.parse import urlsplit
def public_base():
    value=os.environ.get('PLAYLIST_BASE_URL','http://127.0.0.1:8080').rstrip('/')
    parts=urlsplit(value)
    if parts.scheme not in ('http','https') or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or any(ch.isspace() for ch in value):
        raise ValueError('Invalid PLAYLIST_BASE_URL')
    return value
def catalog(text):
    header,*entries=text.split('#EXTINF:')
    auto=['#EXTM3U']
    routes={}
    for entry in entries:
        lines=entry.strip().splitlines()
        n=lines[0].rsplit(',',1)[-1]
        code=hashlib.sha256(n.encode()).hexdigest()[:24]
        if code not in routes:
            routes[code]=[]
            group=re.search(r'group-title="([^"]*)"',lines[0])
            label=group[1] if group and group[1] in groups else 'Other'
            auto.extend([f'#EXTINF:-1 group-title="{label}",{n}',public_base()+'/watch/'+code+'.m3u8'])
        if lines[-1] not in routes[code]:routes[code].append(lines[-1])
    return '\n'.join(auto)+'\n',routes

def current():
    with open(os.path.splitext(config.final_file)[0]+'.m3u',encoding='utf8') as f:
        return regroup(f.read())[0]

@app.route('/all.m3u')
def original_list():
    if os.getenv('EXPOSE_ALL')!='1':return Response(status=404)
    return Response(current(),content_type='audio/x-mpegurl; charset=utf-8',headers={'Cache-Control':'no-cache'})

async def pick(urls):
    urls=[u for u in urls if q.allowed(u) and not q.expired(u)]
    if not urls:return None
    if len(urls)==1:return urls[0]
    resolver=q.PublicResolver()
    try:
        async with q.aiohttp.ClientSession(connector=q.aiohttp.TCPConnector(resolver=resolver,limit=3),cookie_jar=q.aiohttp.DummyCookieJar(),trust_env=False) as s:
            async def probe(i,u):
                try:
                    await asyncio.sleep(min(i*.32,1.8))
                    async with asyncio.timeout(3.3):
                        base,pl,_=await q.manifest(s,u,{'User-Agent':q.default_headers['User-Agent']})
                        if not pl.segments or pl.is_endlist:return None
                        target=q.urljoin(base,pl.segments[-1].uri)
                        if not q.allowed(target):return None
                        async with s.get(target,allow_redirects=False) as r:
                            if r.status not in (200,206):return None
                            first=await r.content.readexactly(2048)
                            if first.lstrip().startswith((b'<',b'{',b'#EXTM3U')):return None
                            return u
                except Exception:return None
            tasks=[asyncio.create_task(probe(i,u)) for i,u in enumerate(urls[:8])]
            try:
                for task in asyncio.as_completed(tasks):
                    winner=await task
                    if winner:return winner
            finally:
                for task in tasks:task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
    finally:await resolver.close()
    return next((u for u in urls if not q.expired(u)),None)

@app.route('/watch/<code>.m3u8')
def choose_route(code):
    try:urls=catalog(current())[1].get(code)
    except OSError:return Response(status=503)
    if not urls:return Response(status=404)
    winner=asyncio.run(pick(urls))
    if not winner:return Response(status=503)
    reply=redirect(winner,code=302)
    reply.headers['Cache-Control']='no-store'
    return reply

log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)
SERVICE_ID = "iptv-api-desktop-service"
_service_parent_pid = 0
_service_started_at = time.time()


def _configure_service_output():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not reconfigure:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def _start_version_check():
    if os.getenv("IPTV_API_SKIP_VERSION_CHECK"):
        return
    version = str(get_version_info().get("version") or "0")

    def check_and_monitor():
        log_new_version_if_available(version)
        start_version_log_monitor(version)

    threading.Thread(target=check_and_monitor, name="service-version-check", daemon=True).start()


_start_version_check()


def _service_port_is_open(port):
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.2):
            return True
    except OSError:
        return False


def _process_exists(pid):
    try:
        pid = int(pid)
        if pid <= 0 or pid == os.getpid():
            return False
        if sys.platform == "win32":
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            kernel32.WaitForSingleObject.restype = ctypes.c_ulong
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            handle = kernel32.OpenProcess(0x00100000, False, pid)
            if not handle:
                return ctypes.get_last_error() == 5
            try:
                return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
            finally:
                kernel32.CloseHandle(handle)
        os.kill(pid, 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def _watch_parent(parent_pid, interval=1.0):
    while _process_exists(parent_pid):
        time.sleep(interval)
    try:
        stop_all_streams()
    finally:
        try:
            stop_rtmp_service()
        finally:
            os._exit(0)


def _start_parent_monitor(parent_pid):
    if not parent_pid:
        return None
    thread = threading.Thread(
        target=_watch_parent,
        args=(parent_pid,),
        name="service-parent-monitor",
        daemon=True,
    )
    thread.start()
    return thread


@app.route("/")
def show_index():
    return get_result_file_content(
        path=config.final_file,
        file_type="m3u" if config.open_m3u_result else "txt"
    )


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(os.path.dirname(bundled_resource_path('favicon.ico')), 'favicon.ico',
                               mimetype='image/vnd.microsoft.icon')


@app.route('/logo/<path:filename>')
def show_logo(filename):
    if not filename:
        return jsonify({"error": "filename required"}), 400

    try:
        safe_name = secure_filename(filename, allow_unicode=True)
    except TypeError:
        safe_name = os.path.basename(filename)
        safe_name = safe_name.replace('/', '').replace('\\', '')
        safe_name = safe_name.lstrip('.')

    if not safe_name:
        return jsonify({"error": "filename required"}), 400

    logo_dir = resource_path(constants.channel_logo_path)
    file_path = os.path.join(logo_dir, safe_name)

    if not os.path.exists(file_path):
        return jsonify({"error": "logo not found"}), 404

    mime_type, _ = mimetypes.guess_type(safe_name)
    return send_from_directory(logo_dir, safe_name, mimetype=mime_type or 'application/octet-stream')


@app.route("/txt")
def show_txt():
    return get_result_file_content(path=config.final_file, file_type="txt")


@app.route("/ipv4/txt")
def show_ipv4_txt():
    return get_result_file_content(path=constants.ipv4_result_path, file_type="txt")


@app.route("/ipv6/txt")
def show_ipv6_txt():
    return get_result_file_content(path=constants.ipv6_result_path, file_type="txt")


@app.route("/hls")
def show_hls():
    return get_result_file_content(path=constants.hls_result_path,
                                   file_type="m3u" if config.open_m3u_result else "txt")


@app.route("/hls/txt")
def show_hls_txt():
    return get_result_file_content(path=constants.hls_result_path, file_type="txt")


@app.route("/hls/ipv4/txt")
def show_hls_ipv4_txt():
    return get_result_file_content(path=constants.hls_ipv4_result_path, file_type="txt")


@app.route("/hls/ipv6/txt")
def show_hls_ipv6_txt():
    return get_result_file_content(path=constants.hls_ipv6_result_path, file_type="txt")


@app.route("/m3u")
def show_m3u():
    return get_result_file_content(path=config.final_file, file_type="m3u")


@app.route("/hls/m3u")
def show_hls_m3u():
    return get_result_file_content(path=constants.hls_result_path, file_type="m3u")


@app.route("/ipv4/m3u")
def show_ipv4_m3u():
    return get_result_file_content(path=constants.ipv4_result_path, file_type="m3u")


@app.route("/ipv4")
def show_ipv4_result():
    return get_result_file_content(
        path=constants.ipv4_result_path,
        file_type="m3u" if config.open_m3u_result else "txt"
    )


@app.route("/hls/ipv4")
def show_hls_ipv4():
    return get_result_file_content(
        path=constants.hls_ipv4_result_path,
        file_type="m3u" if config.open_m3u_result else "txt"
    )


@app.route("/ipv6/m3u")
def show_ipv6_m3u():
    return get_result_file_content(path=constants.ipv6_result_path, file_type="m3u")


@app.route("/ipv6")
def show_ipv6_result():
    return get_result_file_content(
        path=constants.ipv6_result_path,
        file_type="m3u" if config.open_m3u_result else "txt"
    )


@app.route("/hls/ipv6")
def show_hls_ipv6():
    return get_result_file_content(
        path=constants.hls_ipv6_result_path,
        file_type="m3u" if config.open_m3u_result else "txt"
    )


@app.route("/hls/ipv4/m3u")
def show_hls_ipv4_m3u():
    return get_result_file_content(path=constants.hls_ipv4_result_path, file_type="m3u")


@app.route("/hls/ipv6/m3u")
def show_hls_ipv6_m3u():
    return get_result_file_content(path=constants.hls_ipv6_result_path, file_type="m3u")


@app.route("/content")
def show_content():
    return get_result_file_content(
        path=config.final_file,
        file_type="m3u" if config.open_m3u_result else "txt",
        show_content=True
    )


@app.route("/epg/epg.xml")
def show_epg():
    return get_result_file_content(path=constants.epg_result_path, file_type="xml", show_content=False)


@app.route("/epg/epg.gz")
def show_epg_gz():
    return get_result_file_content(path=constants.epg_gz_result_path, file_type="gz", show_content=False)


@app.route("/log/result")
def show_result_log():
    return _show_log_file(constants.result_log_path, constants.result_jsonl_path)


@app.route("/log/speed-test")
def show_speed_log():
    return _show_log_file(constants.speed_test_log_path, constants.speed_test_jsonl_path)


@app.route("/log/statistic")
def show_statistic_log():
    return _show_log_file(constants.statistic_log_path, constants.statistic_jsonl_path)


@app.route("/log/unmatch")
def show_unmatch_log():
    return _show_log_file(constants.unmatch_log_path, constants.unmatch_jsonl_path)


def _show_log_file(text_path, jsonl_path):
    use_jsonl = request.args.get("format", "").lower() in {"json", "jsonl", "ndjson"}
    path = jsonl_path if use_jsonl else text_path
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        with open(path, "r", encoding="utf-8") as file:
            content = file.read()
    else:
        state = read_run_state()
        status = state.get("status", "never_run")
        response = jsonify({
            "status": status,
            "message": t({
                "never_run": "msg.log_empty_never",
                "running": "msg.log_empty_running",
                "completed_empty": "msg.log_empty_after_run",
                "failed": "msg.log_empty_failed",
                "cancelled": "msg.log_empty_cancelled",
            }.get(status, "msg.log_empty")),
        })
        response.status_code = {
            "never_run": 404,
            "running": 202,
            "completed_empty": 404,
            "failed": 503,
            "cancelled": 409,
        }.get(status, 404)
        return response
    response = make_response(content)
    response.mimetype = "application/x-ndjson" if use_jsonl else "text/plain"
    return response


@app.route('/hls_proxy/<channel_id>', methods=['GET'])
def hls_proxy(channel_id):
    if not channel_id:
        return jsonify({t("name.error"): t("msg.error_channel_id_required")}), 400

    channel_file = f'{channel_id}.m3u8'
    m3u8_path = os.path.join(hls_temp_path, channel_file)

    need_start = False
    with STREAMS_LOCK:
        proc = hls_running_streams.get(channel_id)
        if not proc or proc.poll() is not None:
            need_start = True
            if channel_id in hls_running_streams:
                hls_running_streams.pop(channel_id, None)

    if need_start:
        host = f"{app_rtmp_url}/hls"
        client_ua = request.headers.get('User-Agent') if request and hasattr(request, 'headers') else None
        print(f"▶️ {client_ua}")
        process = start_hls_to_rtmp(host, channel_id, client_user_agent=client_ua)
        if process is None:
            capacity = stream_capacity_snapshot()
            occupied = set(capacity["active_streams"]) | set(capacity["starting_streams"])
            if channel_id not in occupied and capacity["available_slots"] == 0:
                return jsonify({
                    t("name.error"): t("msg.rtmp_capacity_reached").format(
                        limit=capacity["max_streams"],
                        active=capacity["active_count"],
                        starting=capacity["starting_count"],
                    ),
                    "error_code": "capacity_reached",
                    **capacity,
                }), 409

    hls_min_segments = 3
    waited = 0.0
    while waited < HLS_WAIT_TIMEOUT:
        if os.path.exists(m3u8_path):
            try:
                with open(m3u8_path, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                segment_count = content.count('#EXTINF')
                ends_with_discont = content.rstrip().endswith('#EXT-X-DISCONTINUITY')
                if segment_count >= hls_min_segments and not ends_with_discont:
                    break
            except Exception as e:
                print(t("msg.error_channel_id_m3u8_read_info").format(channel_id=channel_id, info=e))
        time.sleep(HLS_WAIT_INTERVAL)
        waited += HLS_WAIT_INTERVAL

    if not os.path.exists(m3u8_path):
        return jsonify({t("name.error"): t("msg.m3u8_hls_not_ready")}), 503

    try:
        with open(m3u8_path, 'rb') as f:
            data = f.read()
    except Exception as e:
        print(t("msg.error_channel_id_m3u8_read_info").format(channel_id=channel_id, info=e))
        return jsonify({t("name.error"): t("msg.error_m3u8_read")}), 500

    now = time.time()
    with STREAMS_LOCK:
        hls_last_access[channel_id] = now

    return Response(data, mimetype='application/vnd.apple.mpegurl')


@app.post('/on_done')
def on_done():
    form = request.form
    channel_id = form.get('name', '')

    print(t("msg.rtmp_on_done").format(channel_id=channel_id))
    return ''


def _local_request():
    remote = request.remote_addr or ""
    forwarded = request.headers.get("X-Real-IP") if remote in {"127.0.0.1", "::1"} else None
    try:
        return ipaddress.ip_address(forwarded or remote).is_loopback
    except ValueError:
        return False


@app.post('/api/rtmp/streams/<channel_id>/<action>')
def control_rtmp_stream(channel_id, action):
    if not _local_request():
        return jsonify({t("name.error"): t("msg.api_local_only")}), 403
    if action not in {"start", "stop", "restart"}:
        return jsonify({t("name.error"): t("msg.invalid_stream_action")}), 400
    if action in {"stop", "restart"}:
        stop_stream(channel_id)
    if action in {"start", "restart"}:
        host = f"{app_rtmp_url}/hls"
        result = start_hls_to_rtmp_async(host, channel_id)
        if not result["accepted"]:
            result.update({
                "channel_id": channel_id,
                "action": action,
                "error": t("msg.rtmp_capacity_reached").format(
                    limit=result["max_streams"],
                    active=result["active_count"],
                    starting=result["starting_count"],
                ),
                "error_code": "capacity_reached",
            })
            return jsonify(result), 409
        return jsonify({"channel_id": channel_id, "action": action, **result}), 202
    return jsonify({"channel_id": channel_id, "action": action, "accepted": True}), 202


@app.get('/api/rtmp/runtime')
def rtmp_runtime():
    if not _local_request():
        return jsonify({t("name.error"): t("msg.api_local_only")}), 403
    now = time.time()
    with STREAMS_LOCK:
        streams = {
            channel_id: {
                "last_access": last_access,
                "idle_timeout": HLS_IDLE_TIMEOUT,
                "idle_remaining": max(0, HLS_IDLE_TIMEOUT - (now - last_access)),
            }
            for channel_id, last_access in hls_last_access.items()
        }
    return jsonify({
        "sampled_at": now,
        "idle_timeout": HLS_IDLE_TIMEOUT,
        "streams": streams,
        **stream_capacity_snapshot(),
    })


@app.post('/api/rtmp/shutdown')
def shutdown_rtmp_runtime():
    if not _local_request():
        return jsonify({t("name.error"): t("msg.api_local_only")}), 403
    stop_all_streams()
    stop_rtmp_service()
    return jsonify({"stopped": True})


@app.get('/api/runtime/identity')
def runtime_identity():
    if not _local_request():
        return jsonify({t("name.error"): t("msg.api_local_only")}), 403
    version = get_version_info()
    return jsonify({
        "service": SERVICE_ID,
        "pid": os.getpid(),
        "parent_pid": _service_parent_pid,
        "parent_alive": (
            _process_exists(_service_parent_pid) if _service_parent_pid else None
        ),
        "started_at": _service_started_at,
        "version": version.get("version"),
        "build_revision": version.get("build_revision"),
    })


def _prompt_rtmp_install():
    status = rtmp_runtime_status()
    if sys.platform != "darwin" or not config.open_rtmp or status.get("available") or not sys.stdin.isatty():
        return
    try:
        answer = input(t("msg.rtmp_install_prompt")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer not in {"y", "yes"}:
        print(t("msg.rtmp_install_cancelled"))
        return
    print(t("msg.rtmp_installing"))
    result = install_rtmp_runtime(lambda content: print(content, end="", flush=True))
    if result.get("available"):
        print(t("msg.rtmp_install_success"))
    else:
        print(t("msg.rtmp_install_failed").format(
            info=result.get("output") or t(f"msg.rtmp_{result.get('error_code')}", result.get("error_code"))
        ))


def run_service(prompt_for_install=True, parent_pid=0):
    global _service_parent_pid, _service_started_at
    _configure_service_output()
    try:
        if not os.getenv("GITHUB_ACTIONS"):
            if _service_port_is_open(config.app_port):
                return
            _service_parent_pid = int(parent_pid or 0)
            _service_started_at = time.time()
            _start_parent_monitor(_service_parent_pid)
            if prompt_for_install:
                _prompt_rtmp_install()
            rtmp_started = False
            if config.rtmp_available and sys.platform in {"win32", "darwin"}:
                rtmp_started = start_rtmp_service()
                atexit.register(stop_rtmp_service)
            public_url = (
                get_public_url()
                if config.public_url
                else get_public_url(
                    config.service_port if rtmp_started else config.app_port
                )
            )
            mode = [t("name.direct_connection")]
            if rtmp_started:
                mode.append(t("name.push_streaming"))
            for m in mode:
                if m == t("name.push_streaming"):
                    print(t("msg.rtmp_full_api").format(mode=m, api=f"{public_url}/hls"))
                else:
                    print(t("msg.full_api").format(mode=m, api=public_url))
            flask_cli.show_server_banner = lambda *args, **kwargs: None
            app.run(host="0.0.0.0", port=config.app_port, use_reloader=False)
    except Exception as e:
        print(t("msg.error_service_start_failed").format(info=e))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent-pid", type=int, default=0)
    arguments, _ = parser.parse_known_args()
    run_service(parent_pid=arguments.parent_pid)
