"""names/: which labels become names, and which are held back."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from names import (  # noqa: E402
    clean_label,
    country_names,
    drop_clashes,
    translate,
    write_indexes,
    write_names,
)


class CleanLabel(unittest.TestCase):
    def test_the_script_has_to_be_the_languages_own(self):
        self.assertEqual(clean_label('Αθήνα', 'Athens', 'el'), 'Αθήνα')
        self.assertIsNone(clean_label('Athina', 'Athens', 'el'))
        self.assertIsNone(clean_label('Αθήνα', 'Athens', 'fr'))
        self.assertEqual(clean_label('東京', 'Tokyo', 'ja'), '東京')

    def test_a_bracket_comes_off(self):
        self.assertEqual(clean_label('Άγιος (Κρήτη)', 'Agios', 'el'), 'Άγιος')
        self.assertEqual(clean_label('朝陽（北京）', 'Chaoyang', 'zh-hant'), '朝陽')

    def test_a_comma_comes_off_only_when_the_stored_name_has_none(self):
        self.assertEqual(clean_label('Paris, Texas', 'Paris', 'de'), 'Paris')
        self.assertEqual(clean_label('Genf, Stadt', 'Geneva, City', 'de'), 'Genf, Stadt')

    def test_what_is_not_a_name(self):
        for text in ('', '1234', 'x' * 101, 'a [b'):
            self.assertIsNone(clean_label(text, 'Stored', 'fr'), text)

    def test_a_lower_case_label_gets_a_capital(self):
        self.assertEqual(clean_label("périphérie d'Attique", 'Attica', 'fr'), "Périphérie d'Attique")
        self.assertEqual(clean_label('izmir', 'Smyrna', 'tr'), 'İzmir')

    def test_invisible_characters_go_but_joiners_stay(self):
        self.assertEqual(clean_label('‎Αθήνα‏', 'Athens', 'el'), 'Αθήνα')
        self.assertIn('‌', clean_label('نجف‌آباد', 'Najafabad', 'fa'))


class Translate(unittest.TestCase):
    def test_a_label_equal_to_the_stored_name_is_not_listed(self):
        self.assertNotIn('de', translate({'de': 'Berlin'}, 'Berlin'))
        self.assertNotIn('de', translate({'de': 'Aach'}, 'Aach (Konstanz)'))

    def test_a_label_that_only_restores_accents_is(self):
        self.assertEqual(translate({'pt': 'São Paulo'}, 'Sao Paulo')['pt'], 'São Paulo')

    def test_fallbacks(self):
        self.assertEqual(translate({'pt': 'Genebra'}, 'Geneva')['pt-br'], 'Genebra')
        self.assertEqual(translate({'zh': '雅典'}, 'Athens')['zh-hans'], '雅典')
        self.assertEqual(translate({'mul': 'Saint-Étienne'}, 'Saint-Etienne')['fr'], 'Saint-Étienne')
        self.assertNotIn('el', translate({'mul': 'Saint-Étienne'}, 'Saint-Etienne'))

    def test_a_plain_chinese_label_goes_only_where_its_script_fits(self):
        simplified = translate({'zh': '摩纳哥市镇'}, 'Monaco')
        self.assertIn('zh-hans', simplified)
        self.assertNotIn('zh-hant', simplified)
        self.assertNotIn('zh-hans', translate({'zh': '臺灣'}, 'Taiwan'))

    def test_a_label_equal_to_the_stored_name_beats_the_fallback(self):
        self.assertNotIn('pt-br', translate({'pt-br': 'Geneva', 'pt': 'Genebra'}, 'Geneva'))


class DropClashes(unittest.TestCase):
    def test_two_places_never_show_one_name(self):
        rows = [(1, 'Agios (A)'), (2, 'Agios (B)'), (3, 'Chania')]
        self.assertEqual(drop_clashes(rows, {1: 'Άγιος', 2: 'Άγιος', 3: 'Χανιά'}), {3: 'Χανιά'})

    def test_the_plain_one_keeps_it(self):
        self.assertEqual(drop_clashes([(1, 'Agios'), (2, 'Agios (B)')], {1: 'Άγιος', 2: 'Άγιος'}), {1: 'Άγιος'})

    def test_a_stored_name_wins_over_a_translation(self):
        self.assertEqual(drop_clashes([(1, 'Roma'), (2, 'Rome')], {2: 'Roma'}), {})

    def test_a_row_put_back_can_meet_another_translation(self):
        rows = [(1, 'A'), (2, 'B'), (3, 'C')]
        # 1 goes back to "A" because of 3, and then 2 may not be called "A".
        self.assertEqual(drop_clashes(rows, {1: 'C', 2: 'A'}), {})


class Files(unittest.TestCase):
    def test_rows_and_index(self):
        place = {'latitude': '37.000000', 'longitude': '23.000000'}
        country = {'id': 41, 'name': 'Greece', 'slug': 'greece', 'regions': [
            {'id': 100, 'name': 'Attica', 'slug': 'attica', **place, 'settlements': [
                {'id': 1, 'name': 'Athens', 'slug': 'athens', **place},
                {'id': 2, 'name': 'Volos', 'slug': 'volos', **place}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            bucket = os.path.join(tmp, 'GR.jsonl')
            with open(bucket, 'w', encoding='utf-8') as out:
                out.write(json.dumps({'id': 1, 'labels': {'el': 'Αθήνα'}}) + '\n')
                out.write(json.dumps({'id': 2, 'labels': {'en': 'Volos'}}) + '\n')
            by_lang = country_names(country, {100: {'labels': {'el': 'Αττική'}}},
                                    {'labels': {'el': 'Ελλάδα'}}, bucket)
            self.assertEqual([(r['type'], r['slug'], r['name']) for r in by_lang['el']],
                             [('country', 'greece', 'Ελλάδα'), ('region', 'attica', 'Αττική'),
                              ('settlement', 'athens', 'Αθήνα')])
            entries = {lang: [entry] for lang, entry in write_names('GR', by_lang, tmp).items()}
            summary = write_indexes(entries, tmp)
            self.assertEqual((summary['el']['file'], summary['el']['rows']), ('names/el.json', 3))
            with open(os.path.join(tmp, 'el.json'), encoding='utf-8') as handle:
                self.assertEqual(json.load(handle)['countries'][0]['file'], 'names/el/GR.ndjson')


if __name__ == '__main__':
    unittest.main()
