"""Resolve QQ's explicit excerpt boundaries without stretching lyric timestamps."""
import json
import urllib.parse
import urllib.request
from pathlib import Path
import hashlib
import tempfile
import time

from .players import qq_recording_duration
from .songmatch import singer_matches, title_matches
from .timeline import verified_system_position
from .core import DATA_DIR


def _json(url, params):
    request = urllib.request.Request(url + '?' + urllib.parse.urlencode(params), headers={
        'User-Agent': 'Mozilla/5.0 FloatingLyrics', 'Referer': 'https://y.qq.com/'})
    with urllib.request.urlopen(request, timeout=3) as response:
        return json.loads(response.read(2*1024*1024).decode('utf-8'))


def track_matches(track, title, artist, full_duration=0):
    name = track.get('songname', track.get('title', track.get('name', '')))
    singers = ' / '.join(s.get('name','') for s in track.get('singer', []))
    return (title_matches(title, name) and singer_matches(artist, singers)
            and (not full_duration or abs(track.get('interval',0)-full_duration)<=2))


def _detail(mid, identifier):
    payload = {'req': {'module':'music.pf_song_detail_svr', 'method':'get_song_detail_yqq',
                       'param':dict(song_mid=mid,song_id=int(identifier),song_type=0)}}
    data = _json('https://u.y.qq.com/cgi-bin/musicu.fcg', {'data':json.dumps(payload)})
    return data.get('req',{}).get('data',{}).get('track_info',{})


def metadata_path(title,artist):
    key=hashlib.sha256((title+'\0'+artist).encode('utf-8')).hexdigest()
    return DATA_DIR/'qq-timelines'/(key+'.json')


def cached_track(title,artist):
    try:
        data=json.loads(metadata_path(title,artist).read_text('utf-8'))
        track=data['track']
        if data['title']!=title or data['artist']!=artist or time.time()-data['fetched_at']>30*86400:
            return None
        return track if track_matches(track,title,artist,qq_recording_duration(title,artist)) else None
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None


def save_track(title,artist,track):
    if not track_matches(track,title,artist,qq_recording_duration(title,artist)):
        return
    path=metadata_path(title,artist);temporary=None
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,suffix='.tmp',delete=False) as stream:
            temporary=Path(stream.name)
            json.dump(dict(title=title,artist=artist,fetched_at=time.time(),track=track),stream,ensure_ascii=False)
        temporary.replace(path)
    except OSError:
        pass  # Playback may still use the verified metadata in memory.
    finally:
        if temporary:temporary.unlink(missing_ok=True)


def fetch_track(title, artist):
    """Worker-only, bounded public metadata query; never access UI/COM here."""
    full_duration = qq_recording_duration(title, artist)
    try:
        data = _json('https://c.y.qq.com/soso/fcgi-bin/client_search_cp',
                     dict(w=title+' '+artist, format='json', p=1, n=10))
    except (OSError,ValueError):
        data={}
    candidates = [song for song in data.get('data',{}).get('song',{}).get('list',[])
                  if track_matches(song,title,artist,full_duration)]
    # Multiple recordings with the same display name require a native duration
    # match. Do not use the first search result to invent an excerpt origin.
    identities = {song.get('songmid') for song in candidates}
    if len(identities)==1:
        song=candidates[0]
        try:
            track=_detail(song['songmid'],song['songid'])
        except (OSError,ValueError):
            track={}
        if track_matches(track,title,artist,full_duration):
            save_track(title,artist,track)
            return track
    # The legacy search route can time out independently of the detail API.
    # Smartbox provides identifiers, but never use it as timing evidence:
    # fetch full details and re-check singer, version and recording duration.
    data=_json('https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg',
               dict(key=title+' '+artist,format='json'))
    matches={}
    for song in data.get('data',{}).get('song',{}).get('itemlist',[])[:4]:
        if not singer_matches(artist,song.get('singer','')):
            continue
        try:
            track=_detail(song['mid'],song['id'])
        except (OSError,ValueError,KeyError):
            continue
        if track_matches(track,title,artist,full_duration):
            matches[track.get('mid',song['mid'])]=track
    if len(matches)==1:
        track=next(iter(matches.values()))
        save_track(title,artist,track)
        return track
    return None


def excerpt_origin(track, duration):
    """Only accept explicitly named windows whose length matches playback."""
    if not track or duration<=0:
        return None
    full = track.get('interval',0)
    if abs(full-duration)<=2:
        return 0.0
    file = track.get('file',{})
    matches = []
    for begin,end in (('b_30s','e_30s'),('try_begin','try_end')):
        start,stop = file.get(begin),file.get(end)
        if type(start) not in (int,float) or type(stop) not in (int,float):
            continue
        start,stop=start/1000,stop/1000
        if 0<=start<stop<=full+1 and abs(stop-start-duration)<=1.5:
            matches.append(start)
    if not matches or max(matches)-min(matches)>.1:
        return None
    return matches[0]


def align_snapshot(snapshot, track):
    result = dict(snapshot)
    if not track:
        return result
    result['recording_duration'] = track.get('interval',0)
    result['trial']=0<result.get('duration',0)<track.get('interval',0)-2
    if result.get('lyric_offset',0)>0:
        result.setdefault('lyric_alignment','播放器明确起点')
        return result
    origin = excerpt_origin(track,result.get('duration',0))
    if origin is not None:
        result.update(lyric_offset=origin, lyric_alignment='QQ 片段元数据',
                      trial=result.get('duration',0)<track.get('interval',0)-2)
    else:
        result['lyric_alignment'] = '试听起点未确认'
    return result


def merge_native(system, native, track=None):
    """QQ briefly exposes full duration in its lyric page while SMTC stays 60s.

    Keep control-window seconds and recording seconds separate, and compare
    clocks only after they have been expressed in the same window.
    """
    result = dict(system)
    direct = dict(native)
    direct.pop('playing',None)
    if system.get('timeline_valid') and native.get('timeline_valid'):
        spans = [v for v in (system.get('duration',0),native.get('duration',0)) if v>0]
        result['duration'] = (system['duration'] if len(spans)==2 and abs(spans[0]-spans[1])<1
                              else min(spans) if spans else 0)
        result = align_snapshot(result,track)
        if native.get('lyric_offset',0)>0:
            result['lyric_offset'] = native['lyric_offset']
        position = system.get('position',0)
        origin = result.get('lyric_offset',0)
        if system.get('duration',0)>result['duration']+2 and origin:
            position -= origin
        # Native labels can already be recording-relative, e.g. a full detail
        # page paired with a relative 30-second system window.
        check = dict(native)
        if native.get('position',0)>result['duration']+1 and origin:
            check['position'] -= origin
        # QQ stops updating its accessible labels after close-to-tray. They
        # remain valid objects but cannot overrule a live system media clock.
        actual=position if native.get('window_hidden') else verified_system_position(
            position,check,system.get('playing'),system['at'])
        result['position'] = max(0,min(result['duration'],actual))
        for field in ('position','duration','at','timeline_valid','lyric_offset'):
            direct.pop(field,None)
    result.update(direct)
    if system.get('timeline_valid') and native.get('window_hidden'):
        result['timeline_source']='QQ 系统媒体进度（托盘）'
    return align_snapshot(result,track)
