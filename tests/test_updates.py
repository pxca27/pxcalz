import unittest
from app.updates import select_update,REPO_URL,ASSET_NAME


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.release=dict(tag_name='v1.2.0',body='修复试听时间轴',assets=[dict(
            name=ASSET_NAME,browser_download_url=REPO_URL+'/releases/download/v1.2.0/'+ASSET_NAME)])

    def test_new_release_downloads_windows_binary_and_shows_notes(self):
        result=select_update(self.release,[],version='1.1.0')
        self.assertEqual(result['kind'],'release')
        self.assertEqual(result['notes'],'修复试听时间轴')
        self.assertTrue(result['url'].endswith(ASSET_NAME))

    def test_source_only_has_notes_without_install_download(self):
        result=select_update(None,[dict(sha='new')],dict(status='ahead',commits=[
            dict(commit=dict(message='修复歌词\n技术细节'))]),revision='old')
        self.assertEqual(result['kind'],'source')
        self.assertEqual(result['url'],'')
        self.assertIn('修复歌词',result['notes'])

    def test_older_same_prerelease_and_drafts_not_offered(self):
        for changes in (dict(tag_name='v1.0.0'),dict(tag_name='v1.1.0'),dict(draft=True),dict(prerelease=True)):
            result=select_update(dict(self.release,**changes),[],version='1.1.0')
            self.assertEqual(result['kind'],'current')

    def test_missing_binary_or_wrong_download_host_not_installable(self):
        for assets in ([],[dict(name=ASSET_NAME,browser_download_url='https://example.com/a.zip')]):
            result=select_update(dict(self.release,assets=assets),[],version='1.1.0')
            self.assertEqual(result['kind'],'current')

    def test_old_remote_or_diverged_branch_does_not_raise_false_source_update(self):
        for status in ('behind','identical','diverged'):
            self.assertEqual(select_update(None,[dict(sha='other')],dict(status=status),revision='local')['kind'],'current')
