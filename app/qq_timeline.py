"""Resolve QQ's explicit excerpt boundaries without stretching lyric timestamps."""
import json
import urllib.parse
import urllib.request

from .players import qq_recording_duration
from .songmatch import singer_matches, title_matches
from .timeline import verified_system_position


def _json(url, params):
    request = urllib.request.Request(url + '?' + urllib.parse.urlencode(params), headers={
        'User-Agent': 'Mozilla/5.0 FloatingLyrics', 'Referer': 'https://y.qq.com/'})
    with urllib.request.urlopen(request, timeout=4) as response:
        return json.loads(response.read(2*1024*1024).decode('utf-8'))


def track_matches(track, title, artist, full_duration=0):
    name = track.get('songname', track.get('title', track.get('name', '')))
    singers = ' / '.join(s.get('name','') for s in track.get('singer', []))
    return (title_matches(title, name) and singer_matches(artist, singers)
            and (not full_duration or abs(track.get('interval',0)-full_duration)<=2))


def fetch_track(title, artist):
    """Worker-only, bounded public metadata query; never access UI/COM here."""
    full_duration = qq_recording_duration(title, artist)
    data = _json('https://c.y.qq.com/soso/fcgi-bin/client_search_cp',
                 dict(w=title+' '+artist, format='json', p=1, n=10))
    candidates = [song for song in data.get('data',{}).get('song',{}).get('list',[])
                  if track_matches(song,title,artist,full_duration)]
    # Multiple recordings with the same display name require a native duration
    # match. Do not use the first search result to invent an excerpt origin.
    identities = {song.get('songmid') for song in candidates}
    if len(identities)!=1:
        return None
    song = candidates[0]
    payload = {'req': {'module':'music.pf_song_detail_svr', 'method':'get_song_detail_yqq',
                       'param':dict(song_mid=song['songmid'],song_id=song['songid'],song_type=0)}}
    data = _json('https://u.y.qq.com/cgi-bin/musicu.fcg', {'data':json.dumps(payload)})
    track = data.get('req',{}).get('data',{}).get('track_info',{})
    return track if track_matches(track,title,artist,full_duration) else None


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
        result['position'] = max(0,min(result['duration'], verified_system_position(
            position,check,system.get('playing'),system['at'])))
        for field in ('position','duration','at','timeline_valid','lyric_offset'):
            direct.pop(field,None)
    result.update(direct)
    return align_snapshot(result,track)
