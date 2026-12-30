import csv, http.client, io, json, random, re, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import update as u

WAGES = json.loads((ROOT / 'data/wages.json').read_text(encoding='utf8'))
CPI = {str(y): 70 + 10 * (y - 2006) for y in range(2006, 2026)}


def rows(last, seed=1, mult=lambda key, i: 1, markets=30):
    """Made-up prices from October 2006 to the month with index `last`."""
    rnd, out = random.Random(seed), []
    base = {i[1]: 10 + 9 * n for n, i in enumerate(u.ITEMS)}
    for i in range(last + 1):
        many = i > last - 16
        for key, name, unit, *_ in u.ITEMS:
            if not many and key not in u.BAG:
                continue
            for m in range(markets if many else 4):
                p = base[name] * (1 + i / 300) * (1 + .1 * rnd.random()) * mult(key, i)
                out.append((u.month_at(i), name, unit, f'M{m}', 'Dhaka', round(p, 2)))
    return out


def made(r, wages=WAGES):
    return u.assemble(r, wages, CPI, '2026-12-13')


class Update(unittest.TestCase):
    def test_month_index(self):
        self.assertEqual(u.idx('2006-10'), 0)
        for i in (0, 2, 3, 146, 241):
            self.assertEqual(u.idx(u.month_at(i)), i)

    def test_new_month_is_accepted_and_built(self):
        a, b = made(rows(241)), made(rows(242))
        self.assertEqual(u.check(b, a), [])
        self.assertEqual(b['bazaar']['month'], '2026-12')
        self.assertIn('"month":"2026-12"', u.build(b))

    def test_bangla_page_is_complete(self):
        page = u.build(made(rows(241)), 'bn')          # stops if any sentence no longer matches the English page
        text = re.sub(r'<script.*?</script>|<style.*?</style>|<[^>]+>', ' ', page, flags=re.S)
        left = set(re.findall(r'[A-Za-z]{2,}', text)) - {'Chest', 'deep', 'English'}
        self.assertEqual(left, set())
        self.assertFalse(re.search(r'[0-9]', text))
        self.assertEqual(u.bangla_number('177,000'), '১,৭৭,০০০')
        self.assertEqual(u.bangla_number('13,039'), '১৩,০৩৯')
        self.assertEqual(u.bangla_number('2,41,17,000'.replace(',', '')), '২৪১১৭০০০')

    def test_towns_are_placed_on_the_map(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / 'prices.csv'
            f.write_text('market,admin1,latitude,longitude\nKaliganj,Khulna,23.42,89.14\nKaliganj,Rangpur,25.97,89.2\nM2,Dhaka,,\n')
            spots = u.places_on_map(f)
        self.assertEqual(spots, {('Kaliganj', 'Khulna'): [23.42, 89.14], ('Kaliganj', 'Rangpur'): [25.97, 89.2]})
        d = u.assemble(rows(241), WAGES, CPI, '2026-12-13', {('M1', 'Dhaka'): [23.8, 90.4]})
        self.assertEqual(sorted(len(t) for t in d['towns'])[-2:], [3, 5])
        self.assertEqual(next(t for t in d['towns'] if t[0] == 'M1')[3:], [23.8, 90.4])
        for lang in ('en', 'bn'):
            self.assertIn('[23.8,90.4]'[1:-1], u.build(d, lang))

    def test_new_scene_words_are_in_bangla(self):
        page = u.build(made(rows(241)), 'bn')
        for word in ('Needed to keep up', 'Bricks = pay', 'Water = prices', 'Replay', 'Cheaper town', 'Bay of Bengal', 'Did not hold', 'Raise\'', 'short that month'):
            self.assertNotIn(word, page)

    def test_older_file_is_refused(self):
        self.assertTrue(any('backwards' in x for x in u.check(made(rows(240)), made(rows(241)))))

    def test_rewritten_history_is_refused(self):
        bad = made(rows(241, mult=lambda k, i: 1.2 if i < 100 else 1))
        self.assertTrue(any('past months' in x for x in u.check(bad, made(rows(241)))))

    def test_wild_jump_is_refused(self):
        self.assertTrue(any('40%' in x for x in u.check(made(rows(241, mult=lambda k, i: 3 if i == 241 else 1)), None)))

    def test_thin_month_is_not_used(self):
        r = rows(241) + [('2026-12', n, un, 'M1', 'Dhaka', 50.0) for n, un, _ in u.BAG.values()]
        self.assertEqual(made(r)['bazaar']['month'], '2026-11')

    def test_changes_compare_the_same_markets(self):
        r = [x for x in rows(241) if not (x[0] == '2026-11' and x[1] == 'Sugar')]
        old = {m: p for d, c, _, m, _, p in r if d == '2026-10' and c == 'Sugar'}
        r += [('2026-11', 'Sugar', 'KG', m, 'Dhaka', round(p * 1.1, 4)) for m, p in old.items()]
        r += [('2026-11', 'Sugar', 'KG', f'New{n}', 'Dhaka', 999.0) for n in range(40)]
        s = next(i for i in made(r)['bazaar']['items'] if i['id'] == 'sugar')
        self.assertAlmostEqual(s['month'][0], .1, places=3)
        self.assertEqual(s['month'][2], 30)

    def test_new_wage_joins_the_story_when_final(self):
        w = {'rates': WAGES['rates'] + [['2026-12', 17000]], 'next': None}
        self.assertEqual(made(rows(241), w)['wages'][-1], [206, 12500])
        self.assertEqual(made(rows(242), w)['wages'][-1], [242, 17000])

    def test_final_wage_stays_on_the_page_until_prices_reach_it(self):
        w = {'rates': WAGES['rates'] + [['2026-12', 17000]], 'next': None}
        waiting, started, draft = made(rows(241), w), made(rows(242), w), made(rows(241))
        self.assertEqual(waiting['next']['amount'], 17000)
        self.assertIsNone(started['next'])
        for lang, word in (('en', 'still a draft'), ('bn', 'খসড়া পর্যায়ে')):
            self.assertIn(word, u.build(draft, lang))
            self.assertNotIn(word, u.build(waiting, lang))

    def test_missing_column_is_refused_and_page_kept(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'meta.json').write_text('{"updated": "2026-12-13"}')
            (t / 'page.html').write_text('last good page')
            with open(t / 'prices.csv', 'w', newline='') as f:
                csv.writer(f).writerows([['date', 'cost'], ['2026-11-15', '5']])
            with self.assertRaises(u.BadData):
                u.main(['--offline'], t, t / 'state.json', t / 'page.html')
            self.assertEqual((t / 'page.html').read_text(), 'last good page')

    def test_good_file_writes_both_pages(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'meta.json').write_text('{"updated": "2026-12-13"}')
            (t / 'cpi.json').write_text(json.dumps([{}, [{'date': y, 'value': v} for y, v in CPI.items()]]))
            head = ['date', 'commodity', 'unit', 'market', 'admin1', 'price', 'pricetype']
            with open(t / 'prices.csv', 'w', newline='', encoding='utf8') as f:
                csv.writer(f).writerows([head] + [[r[0] + '-15', *r[1:], 'Retail'] for r in rows(241)])
            u.main(['--offline'], t, t / 'state.json', t / 'index.html')
            self.assertIn('<html lang="en">', (t / 'index.html').read_text(encoding='utf8'))
            self.assertIn('<html lang="bn">', (t / 'bn/index.html').read_text(encoding='utf8'))

    def test_one_bad_food_is_refused(self):
        old = made(rows(241))
        for key, times, month in (('sugar', 10, 241), ('egg', 12, 241), ('oil', 2.0, 241), ('sugar', .1, 241)):
            bad = made(rows(241, mult=lambda k, i: times if k == key and i == month else 1))
            self.assertTrue(u.check(bad, old), (key, times))

    def test_a_real_swing_in_chillies_is_accepted(self):
        self.assertEqual(u.check(made(rows(241, mult=lambda k, i: 3 if k == 'chili' and i == 241 else 1)), made(rows(241))), [])

    def test_changed_december_2018_is_refused(self):
        bad = made(rows(241, mult=lambda k, i: 1.3 if i == u.idx('2018-12') else 1))
        self.assertTrue(any('2018' in x for x in u.check(bad, made(rows(241)))))

    def test_a_month_after_the_files_own_date_is_refused(self):
        self.assertTrue(u.check(u.assemble(rows(242), WAGES, CPI, '2026-11-30'), None))

    def test_bad_general_prices_keep_the_last_ones(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'meta.json').write_text('{"updated": "2026-12-13"}')
            (t / 'state.json').write_text(json.dumps(made(rows(241))))
            head = ['date', 'commodity', 'unit', 'market', 'admin1', 'price', 'pricetype']
            with open(t / 'prices.csv', 'w', newline='', encoding='utf8') as f:
                csv.writer(f).writerows([head] + [[r[0] + '-15', *r[1:], 'Retail'] for r in rows(241)])
            for reply in ({}, {y: v for y, v in CPI.items() if y != '2018'}, {**CPI, '2025': CPI['2025'] * 10}):
                (t / 'cpi.json').write_text(json.dumps([{}, [{'date': y, 'value': v} for y, v in reply.items()]]))
                self.assertEqual(u.main(['--offline'], t, t / 'state.json', t / 'index.html')['cpi'], CPI)

    def test_a_cut_off_download_keeps_the_last_general_prices(self):
        pack = {'result': {'resources': [{'url': 'https://data.humdata.org/x/wfp_food_prices_bgd.csv',
                                          'last_modified': '2026-12-13'}]}}

        def get(url, timeout):
            if 'worldbank' in url.full_url:
                raise http.client.IncompleteRead(b'[')
            return io.BytesIO(json.dumps(pack).encode())
        with tempfile.TemporaryDirectory() as t, mock.patch('urllib.request.urlopen', get):
            u.fetch(Path(t))
            self.assertFalse((Path(t) / 'cpi.json').exists())

    def test_the_bangla_page_keeps_the_english_name_of_each_market(self):
        d = made(rows(241))
        d['bazaar']['markets'][0] = ['Manirampur', 'Khulna']
        en, bn = d['bazaar']['markets'][0], u.places(d)['bazaar']['markets'][0]
        self.assertNotEqual(bn[:2], en)
        self.assertEqual(bn[2], '|'.join(en))

    def test_a_market_without_a_bangla_name_is_named(self):
        self.assertEqual(u.untranslated({'towns': [['Nowhere', 'Dhaka', 1]], 'bazaar': {'markets': [['Manirampur', 'Khulna']]}}),
                         ['Nowhere'])


if __name__ == '__main__':
    unittest.main()
