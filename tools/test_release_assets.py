"""Exercise release integrity, reassembly and rejection of unsafe inputs."""
import json
from pathlib import Path
import tempfile
import unittest
from prepare_release_assets import prepare
from reassemble_installer import reassemble


class ReleaseAssets(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.installer = self.root / 'LocalMusicStudio-0.3.3-Linux-x86_64.run'
        self.data = bytes(range(256)) * 19
        self.installer.write_bytes(self.data)
        self.parts = self.root / 'parts'

    def tearDown(self):
        self.temp.cleanup()

    def test_round_trip_and_no_overwrite(self):
        manifest = prepare(self.installer, self.parts, part_bytes=1024)
        self.assertEqual(len(manifest['parts']), 5)
        self.assertEqual(reassemble(self.parts).read_bytes(), self.data)
        with self.assertRaises(FileExistsError):
            reassemble(self.parts)

    def test_windows_zip_round_trip(self):
        package=self.root/'LocalMusicStudio-0.4.0-beta.1-Windows-x86_64.zip'
        package.write_bytes(self.data)
        prepare(package,self.parts,part_bytes=1024)
        self.assertEqual(reassemble(self.parts).read_bytes(),self.data)

    def test_corruption_rejected_without_publishing_installer(self):
        manifest = prepare(self.installer, self.parts, part_bytes=1024)
        (self.parts / manifest['parts'][0]['file']).write_bytes(b'corrupt')
        with self.assertRaises(ValueError):
            reassemble(self.parts)
        self.assertFalse((self.parts / self.installer.name).exists())
        self.assertFalse(list(self.parts.glob('*.partial')))
        self.assertEqual(self.installer.read_bytes(), self.data)

    def test_manifest_cannot_escape_download_folder(self):
        manifest = prepare(self.installer, self.parts, part_bytes=1024)
        manifest['parts'][0]['file'] = '../outside'
        (self.parts / 'parts.json').write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            reassemble(self.parts)
        self.assertFalse((self.parts / self.installer.name).exists())


if __name__ == '__main__':
    unittest.main()
