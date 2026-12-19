import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from installer.transaction import recover, replace_files


class TransactionTest(unittest.TestCase):
    def test_success_and_failed_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'app').mkdir()
            (root/'app/game').write_text('original')
            source = root/'new'
            source.write_text('new')
            with self.assertRaises(FileNotFoundError):
                replace_files(root, [(source, 'app/game'), (root/'missing', 'app/other')])
            self.assertEqual((root/'app/game').read_text(), 'original')
            replace_files(root, [(source, 'app/game'), (source, 'app/other')])
            self.assertEqual((root/'app/game').read_text(), 'new')
            self.assertEqual((root/'app/other').read_text(), 'new')

    def test_interrupted_publish_and_unsafe_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            journal = root/'work/update-journal'
            (journal/'backups').mkdir(parents=True)
            (journal/'backups/00000000').write_text('old')
            (root/'game').write_text('new')
            (journal/'journal.json').write_text(json.dumps({'format': 1, 'entries': [
                {'path': 'game', 'existed': True, 'backup': 'backups/00000000'}]}))
            self.assertTrue(recover(root))
            self.assertEqual((root/'game').read_text(), 'old')
            with self.assertRaises(ValueError):
                replace_files(root, [(root/'game', '../outside')])

    def test_process_termination_between_replacements(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'game').write_text('old')
            (root/'source').write_text('new')
            code = r'''
import os, sys
from pathlib import Path
from installer import transaction
root=Path(sys.argv[1]); original=os.replace
def stop(src,dst):
    original(src,dst)
    if str(src).endswith('game.xr-new'): os._exit(83)
transaction.os.replace=stop
transaction.replace_files(root, [(root/'source','game')])
'''
            process = subprocess.run([sys.executable, '-c', code, str(root)], check=False)
            self.assertEqual(process.returncode, 83)
            self.assertEqual((root/'game').read_text(), 'new')
            self.assertTrue(recover(root))
            self.assertEqual((root/'game').read_text(), 'old')


if __name__ == '__main__':
    unittest.main()
