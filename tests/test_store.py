import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from promptshelf.store import Store, normalize_record, parse_tags, sanitize_collection


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_old_schema_roundtrip(self):
        old = {'positive_prompt': 'a cat', 'negative_prompt': 'blurry', 'tags': 'cat, cute', 'steps': '20', 'cfg': '7', 'seed': '42', 'size': '512x512'}
        rec = normalize_record(old, 'ModelA', '2025.01.01_10-00-00.json')
        self.assertEqual(rec['positive'], 'a cat')
        self.assertEqual(rec['tags'], ['cat', 'cute'])
        self.assertEqual(rec['steps'], 20)
        self.assertEqual(rec['cfg'], 7.0)
        created = self.store.create_prompt('ModelA', rec)
        self.assertEqual(self.store.get_prompt('ModelA', created['filename'])['positive'], 'a cat')
        self.assertEqual(self.store.get_prompt('ModelA', created['filename'])['steps'], 20)

    def test_create_requires_content(self):
        with self.assertRaises(ValueError):
            self.store.create_prompt('X', {})

    def test_search_favorites_and_tags(self):
        a = self.store.create_prompt('A', {'positive': 'cyberpunk street', 'tags': ['night', 'neon']})
        self.store.create_prompt('A', {'positive': 'forest path', 'tags': ['nature']})
        self.store.set_favorite('A', a['filename'], True)
        self.assertEqual(len(self.store.list_prompts(query='cyber')), 1)
        self.assertEqual(len(self.store.list_prompts(tag='neon')), 1)
        self.assertEqual(len(self.store.list_prompts(favorites_only=True)), 1)

    def test_update_moves_collection_and_duplicate(self):
        rec = self.store.create_prompt('A', {'positive': 'test', 'title': 'T'})
        moved = self.store.update_prompt('A', rec['filename'], {**rec, 'collection': 'B'})
        self.assertEqual(moved['collection'], 'B')
        self.assertEqual(len(self.store.list_prompts(collection='A')), 0)
        self.assertEqual(len(self.store.list_prompts(collection='B')), 1)
        self.store.duplicate_prompt('B', rec['filename'])
        self.assertEqual(len(self.store.list_prompts(collection='B')), 2)

    def test_sanitize_and_config(self):
        self.assertEqual(sanitize_collection('My Model!'), 'My_Model')
        with self.assertRaises(ValueError):
            sanitize_collection('..')
        self.assertEqual(self.store.load_config()['theme'], 'system')
        self.assertEqual(self.store.save_config({'theme': 'dark'})['theme'], 'dark')
        self.assertEqual(parse_tags('#Cat, cat, dog'), ['Cat', 'dog'])

    def test_import(self):
        self.assertEqual(self.store.import_prompts('Imp', [{'positive': 'x'}, {'positive_prompt': 'y'}]), 2)
        self.assertEqual(self.store.stats()['total'], 2)


if __name__ == '__main__':
    unittest.main()
