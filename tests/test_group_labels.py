import json
from contextlib import closing
import sqlite3
from pathlib import Path
import tempfile
import unittest
from qadam.group_labels import clean_group_label
from repair_group_labels import repair


class GroupLabelTests(unittest.TestCase):
    def test_only_exact_generated_wrappers_are_unwrapped(self):
        self.assertIsNone(clean_group_label(None))
        self.assertEqual(clean_group_label('<span data-no-i18n>SKU &amp; Co</span>'),'SKU & Co')
        self.assertEqual(clean_group_label('<span data-no-i18n>&lt;span data-no-i18n&gt;ПИ-101&lt;/span&gt;</span>'),'ПИ-101')
        for original in ['  SKU  ','<b>SKU</b>','<span class="name">SKU</span>','<span data-no-i18n>Не завершено']:
            self.assertEqual(clean_group_label(original),original)

    def test_repair_backs_up_and_preserves_other_records_and_invite_code(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'tmp') as directory:
            database=Path(directory)/'test.sqlite3'
            dirty='<span data-no-i18n>SKU</span>'
            profile=json.dumps({'university':dirty,'group':'ПИ-101','name':'Куратор','private':'<span data-no-i18n>Do not alter</span>'})
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.executescript('CREATE TABLE campus_groups(id INTEGER,name TEXT,university TEXT,invite_code TEXT); CREATE TABLE browser_profiles(id TEXT,data TEXT); CREATE TABLE users(profile_id TEXT,role TEXT); CREATE TABLE browser_tasks(title TEXT);')
                connection.execute('INSERT INTO campus_groups VALUES (1,?,?,?)',('ПИ-101',dirty,'ABC123'))
                connection.execute('INSERT INTO browser_profiles VALUES (?,?)',('curator',profile))
                connection.execute('INSERT INTO users VALUES (?,?)',('curator','curator'))
                connection.execute('INSERT INTO browser_tasks VALUES (?)',('Личная задача',))
            preview=repair(database)
            self.assertFalse(preview['applied'])
            self.assertEqual(preview['group_records'],1)
            result=repair(database,True)
            self.assertTrue(result['applied'])
            self.assertTrue((Path(directory)/'backups'/result['backup']).is_file())
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute('SELECT university,invite_code FROM campus_groups').fetchone(),('SKU','ABC123'))
                data=json.loads(connection.execute('SELECT data FROM browser_profiles').fetchone()[0])
                self.assertEqual(data['university'],'SKU')
                self.assertIn('data-no-i18n',data['private'])
                self.assertEqual(connection.execute('SELECT title FROM browser_tasks').fetchone()[0],'Личная задача')
            self.assertFalse(repair(database,True)['applied'])
            with closing(sqlite3.connect(Path(directory)/'backups'/result['backup'])) as connection:
                self.assertEqual(connection.execute('SELECT university FROM campus_groups').fetchone()[0],dirty)
