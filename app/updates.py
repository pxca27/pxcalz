"""Read public GitHub releases and commits; deliver Windows binaries to users."""
import json
import re
import urllib.error
import urllib.request

from .build_info import VERSION, SOURCE_REVISION

REPOSITORY = 'pxca27/pxcalz'
REPO_URL = 'https://github.com/' + REPOSITORY
API = 'https://api.github.com/repos/' + REPOSITORY
ASSET_NAME = 'FloatingLyrics-Windows-x64.zip'


def version_number(value):
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)',value or '')
    return tuple(map(int,match.groups())) if match else None


def _get(path):
    request = urllib.request.Request(API+path, headers={
        'User-Agent':'FloatingLyrics/'+VERSION, 'Accept':'application/vnd.github+json'})
    try:
        with urllib.request.urlopen(request,timeout=6) as response:
            return json.loads(response.read(2*1024*1024).decode('utf-8'))
    except urllib.error.HTTPError as exc:
        if exc.code==404:
            return None
        if exc.code in (403,429):
            raise ValueError('GitHub 请求额度暂时用尽，请稍后重试。') from exc
        raise


def select_update(release, commits, comparison=None, version=VERSION, revision=SOURCE_REVISION):
    current=version_number(version)
    latest=version_number((release or {}).get('tag_name',''))
    assets=(release or {}).get('assets',[])
    asset=next((a for a in assets if a.get('name')==ASSET_NAME
                and a.get('browser_download_url','').startswith(REPO_URL+'/releases/download/')),None)
    if release and not release.get('draft') and not release.get('prerelease') and latest and current and latest>current and asset:
        return dict(kind='release',id=release['tag_name'],title='发现新版本 '+release['tag_name'],
                    notes=(release.get('body') or '发布者未填写更新说明，请查看发布页面。')[:16000],
                    url=asset['browser_download_url'],page=REPO_URL+'/releases/latest')
    head=commits[0] if commits else None
    if head and head.get('sha')!=revision and comparison and comparison.get('status')=='ahead':
        changes=comparison.get('commits',[])
        notes='\n'.join('• '+c.get('commit',{}).get('message','').split('\n')[0] for c in reversed(changes[-12:]))
        return dict(kind='source',id=head['sha'],title='代码已更新，安装包尚未发布',
                    notes=notes or '请到仓库查看代码更新内容。',url='',page=REPO_URL+'/commits')
    return dict(kind='current',id=revision,title='当前没有可用的新版本',notes='当前版本：'+version,
                url='',page=REPO_URL+'/releases')


def check_updates():
    release=_get('/releases/latest')
    commits=_get('/commits?per_page=1') or []
    comparison=None
    if commits and commits[0].get('sha')!=SOURCE_REVISION:
        comparison=_get('/compare/'+SOURCE_REVISION+'...'+commits[0]['sha'])
    return select_update(release,commits,comparison)
