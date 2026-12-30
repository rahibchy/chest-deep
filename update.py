"""Fetch the newest food prices, check them, and rebuild the page.

python update.py            fetch, check and build
python update.py --offline  rebuild from the file already in .cache
python update.py --force    accept data that the checks refuse (look at it first)

Uses only the Python standard library.
"""
import csv, http.client, json, re, sys, urllib.request
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles

ROOT = Path(__file__).resolve().parent
PACKAGE = 'https://data.humdata.org/api/3/action/package_show?id=wfp-food-prices-for-bangladesh'
CPI = 'https://api.worldbank.org/v2/country/BD/indicator/FP.CPI.TOTL?format=json&per_page=100'
START = (2006, 10)
BAG = {'rice': ('Rice (coarse)', 'KG', 5), 'dal': ('Lentils (masur)', 'KG', 1), 'oil': ('Oil (palm)', 'L', 1)}
# id, name in the source, unit in the source, English, Bangla, unit shown, step
ITEMS = [
    ('rice', 'Rice (coarse)', 'KG', 'Coarse rice', 'মোটা চাল', 'kg', 1),
    ('flour', 'Wheat flour', 'KG', 'Flour', 'আটা', 'kg', 1),
    ('dal', 'Lentils (masur)', 'KG', 'Masur lentils', 'মসুর ডাল', 'kg', .5),
    ('soy', 'Oil (soybean, fortified)', 'L', 'Soybean oil', 'সয়াবিন তেল', 'litre', .5),
    ('oil', 'Oil (palm)', 'L', 'Palm oil', 'পাম তেল', 'litre', .5),
    ('egg', 'Eggs (brown)', '1 piece', 'Eggs', 'ডিম', 'egg', 4),
    ('chicken', 'Meat (chicken, broiler)', 'KG', 'Broiler chicken', 'ব্রয়লার মুরগি', 'kg', .5),
    ('pangas', 'Fish (live, pangasius)', 'KG', 'Pangas fish', 'পাঙ্গাশ', 'kg', .5),
    ('tilapia', 'Fish (tilapia)', 'KG', 'Tilapia', 'তেলাপিয়া', 'kg', .5),
    ('onion', 'Onions (local)', 'KG', 'Local onions', 'দেশি পেঁয়াজ', 'kg', .5),
    ('garlic', 'Garlic (local, large)', 'KG', 'Local garlic', 'দেশি রসুন', 'kg', .25),
    ('chili', 'Chili (green)', 'KG', 'Green chillies', 'কাঁচা মরিচ', 'kg', .25),
    ('papaya', 'Papaya (green)', 'KG', 'Green papaya', 'কাঁচা পেঁপে', 'kg', .5),
    ('gourd', 'Gourd (bottle)', 'KG', 'Bottle gourd', 'লাউ', 'kg', .5),
    ('snake', 'Snake gourd', 'KG', 'Snake gourd', 'চিচিঙ্গা', 'kg', .5),
    ('red', 'Spinach (red)', 'KG', 'Red spinach', 'লাল শাক', 'kg', .5),
    ('pui', 'Spinach (malabar)', 'KG', 'Malabar spinach', 'পুঁই শাক', 'kg', .5),
    ('sugar', 'Sugar', 'KG', 'Sugar', 'চিনি', 'kg', .5),
]
MIN_MARKETS = 20   # an item needs this many markets in the newest month to be offered
MIN_MATCH = 8      # and this many of the same markets in both months to show a change


class BadData(Exception):
    pass


def idx(month):
    return int(month[:4]) * 12 + int(month[5:7]) - START[0] * 12 - START[1]


def month_at(i):
    y, m = divmod(START[0] * 12 + START[1] - 1 + i, 12)
    return f'{y}-{m + 1:02d}'


def get(url, tries=3):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'food-price-page/1.0'})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except (OSError, http.client.HTTPException):       # the second covers a download cut off halfway
            if n == tries - 1:
                raise


def fetch(cache):
    """Save the newest price file, its date, and general prices, in the cache folder."""
    cache.mkdir(exist_ok=True)
    pack = json.loads(get(PACKAGE))['result']
    res = next(r for r in pack['resources'] if r['url'].endswith('wfp_food_prices_bgd.csv'))
    if not res['url'].startswith('https://data.humdata.org/'):
        raise BadData('the price file moved to another site: ' + res['url'])
    (cache / 'prices.csv').write_bytes(get(res['url']))
    (cache / 'meta.json').write_text(json.dumps({'updated': res['last_modified'][:10]}))
    try:
        (cache / 'cpi.json').write_bytes(get(CPI))
    except (OSError, http.client.HTTPException) as e:
        print('World Bank not reachable, keeping the last general prices:', e)


def read_rows(path):
    with open(path, encoding='utf8', newline='') as f:
        rd = csv.DictReader(f)
        missing = {'date', 'admin1', 'market', 'commodity', 'unit', 'pricetype', 'price'} - set(rd.fieldnames or [])
        if missing:
            raise BadData('columns missing from the price file: ' + ', '.join(sorted(missing)))
        out = []
        for r in rd:
            if r['pricetype'] == 'Retail' and r['date'][:4].isdigit():
                try:
                    p = float(r['price'])
                except ValueError:
                    continue
                if p > 0:
                    out.append((r['date'][:7], r['commodity'], r['unit'], r['market'], r['admin1'], p))
    return out


def monthly(rows):
    """Middle price a month for the three foods. Under three markets counts as no price, and gaps are joined."""
    got = {k: defaultdict(list) for k in BAG}
    shops = {k: defaultdict(set) for k in BAG}
    for m, c, u, mk, _, p in rows:
        for k, (name, unit, _q) in BAG.items():
            if c == name and u == unit and idx(m) >= 0:
                got[k][idx(m)].append(p)
                shops[k][idx(m)].add(mk)
    good = {k: {i for i, s in shops[k].items() if len(s) >= 3} for k in BAG}
    if not all(good.values()):
        raise BadData('one of the three foods has no usable prices')
    last = max(set.intersection(*good.values()))
    series = {}
    for k in BAG:
        pts = sorted(i for i in good[k] if i <= last)
        val = {i: median(got[k][i]) for i in pts}
        # Before May 2007 some foods have one or two markets; the first months use what there is.
        for i in range(pts[0]):
            if got[k].get(i):
                val[i] = median(got[k][i])
        pts = sorted(val)
        line = []
        for i in range(last + 1):
            if i in val:
                line.append(val[i])
                continue
            a = max((p for p in pts if p < i), default=None)
            b = min((p for p in pts if p > i), default=None)
            if a is None or b is None:
                line.append(val[b if a is None else a])
            else:
                line.append(val[a] + (val[b] - val[a]) * (i - a) / (b - a))
        series[k] = [round(v, 2) for v in line]
    raw, dropped, total = [], 0, 0
    for k in BAG:
        out = []
        for i in range(last + 1):
            keep = [round(p, 1) for p in got[k].get(i, []) if .5 <= p / series[k][i] <= 2]
            total += len(got[k].get(i, []))
            dropped += len(got[k].get(i, [])) - len(keep)
            out.append(keep)
        raw.append(out)
    return series, raw, dropped, total


def town_name(m):
    return (m.split(' - ')[0].replace(' Sadar', '').replace(' sadar', '').replace(' Municipality Market', '')
            .replace(' Market', '').replace('`', "'").replace('Kawran Bazar Dhaka', 'Karwan Bazar').replace(' 1 no.', ' 1').strip())


def places_on_map(path):
    """Where each market is, for the map. The page works without it, so a file with no coordinates is fine."""
    out = {}
    with open(path, encoding='utf8', newline='') as f:
        for r in csv.DictReader(f):
            try:
                out[r['market'], r['admin1']] = [round(float(r['latitude']), 2), round(float(r['longitude']), 2)]
            except (KeyError, TypeError, ValueError):
                continue
    return out


def towns(rows, last, spots=None):
    """Bag cost, and place on the map, for towns with all three prices in at least three of the last six months."""
    got = defaultdict(lambda: defaultdict(list))
    for m, c, u, mk, ad, p in rows:
        if last - 5 <= idx(m) <= last:
            for k, (name, unit, _q) in BAG.items():
                if c == name and u == unit:
                    got[mk, ad][k].append(p)
    out = [[town_name(mk), ad, round(sum(q * median(g[k]) for k, (_, _, q) in BAG.items()), 1),
            *(spots or {}).get((mk, ad), [])]
           for (mk, ad), g in got.items() if len(g) == 3 and min(map(len, g.values())) >= 3]
    return sorted(out, key=lambda t: t[2])


def bazaar(rows, last):
    """Newest prices for everyday foods, with changes measured only in markets present in both months."""
    price = defaultdict(lambda: defaultdict(dict))
    for m, c, u, mk, ad, p in rows:
        if last - 15 <= idx(m) <= last:
            price[c, u][idx(m)][mk, ad] = p
    names, items = [], []

    def change(by, now, options):
        for i in options:
            both = [by[now][k] / by[i][k] - 1 for k in by[now] if k in by.get(i, {})]
            if len(both) >= MIN_MATCH:
                return [round(median(both), 4), month_at(i), len(both)]
        return None

    for key, c, u, en, bn, unit, step in ITEMS:
        by = price[c, u]
        now = by.get(last, {})
        if len(now) < MIN_MARKETS:
            continue
        for k in now:
            if k not in names:
                names.append(k)
        q = quantiles(now.values(), n=4, method='inclusive')
        items.append({'id': key, 'en': en, 'bn': bn, 'unit': unit, 'step': step, 'q': [round(x, 2) for x in q],
                      'p': [[names.index(k), round(p, 2)] for k, p in now.items()],
                      'month': change(by, last, [last - 1, last - 2]),
                      'year': change(by, last, [last - 12, last - 11, last - 13])})
    return {'month': month_at(last), 'items': items, 'markets': [[town_name(m), a] for m, a in names]}


def check(new, old):
    """Reasons not to trust new data. An empty list means it is fine."""
    bad = []
    bag = lambda s: [5 * a + b + c for a, b, c in zip(s['rice'], s['dal'], s['oil'])]
    b = bag(new['series'])
    # One food at a time: in the bag's total a doubled palm oil hardly shows.
    if any(abs(s[i] / s[i - 1] - 1) > .4 for s in new['series'].values() for i in (-3, -2, -1)):
        bad.append('a food in the bag moved more than 40% in one recent month')
    # Other foods swing far more (green chillies rose 189% in July 2025), so only four times either way is refused.
    wild = [i['en'] for i in new['bazaar']['items'] if i['month'] and not .25 <= 1 + i['month'][0] <= 4]
    if wild:
        bad.append('price more than four times higher or lower: ' + ', '.join(wild))
    if new['bazaar']['month'] > new['updated'][:7]:
        bad.append("the newest price month is after the file's own date")
    if len(new['bazaar']['items']) < 8:
        bad.append('fewer than 8 everyday foods have enough markets')
    if len(new['towns']) < 10:
        bad.append('fewer than 10 towns have all three foods')
    if old:
        o = bag(old['series'])
        a = idx('2018-12')                  # everything on the page is measured from this month
        if any(abs(new['series'][k][a] / old['series'][k][a] - 1) > .03 for k in BAG):
            bad.append('December 2018 prices changed by more than 3%')
        if len(b) < len(o):
            bad.append(f"the newest month went backwards, from {month_at(len(o) - 1)} to {month_at(len(b) - 1)}")
        moved = sum(abs(y / x - 1) > .03 for x, y in zip(o, b))
        if moved > 6:
            bad.append(f'{moved} past months changed by more than 3%')
        if new['total'] < .95 * old['total']:
            bad.append('more than 5% of the price records disappeared')
    return bad


def assemble(rows, wages, cpi, updated, spots=None):
    series, raw, dropped, total = monthly(rows)
    last = len(series['rice']) - 1
    # A final rate that starts after the newest prices is still the coming one until its month has prices.
    later = [{'amount': v, 'status': 'final, from ' + m} for m, v in wages['rates'] if idx(m) > last]
    return {'series': series, 'raw': raw, 'dropped': dropped, 'total': total, 'towns': towns(rows, last, spots),
            'bazaar': bazaar(rows, last), 'cpi': cpi, 'updated': updated,
            'wages': [[idx(m), v] for m, v in wages['rates'] if idx(m) <= last], 'next': later[0] if later else wages.get('next')}


def facts(d):
    """Numbers used in the page's sentences, worked out here so that no sentence goes stale."""
    s = d['series']
    mix = lambda w: [w[0] * a + w[1] * b + w[2] * c for a, b, c in zip(s['rice'], s['dal'], s['oil'])]
    a, z = idx('2018-12'), idx('2023-11')

    def short(w):
        b = mix(w)
        return sum(max(0, 8000 * b[i] / b[a] - 8000) for i in range(a, z + 1))

    def stayed(rent):
        # 2018 rules: basic Tk 4,100, 5% yearly increment on it; house rent is half of basic
        b = mix((5, 1, 1))
        pay = lambda i: 8000 + 4100 * (1.05 ** ((i - a) // 12) - 1) * rent
        return round(sum(max(0, 8000 * b[i] / b[a] - pay(i)) for i in range(a, z + 1)) / 8000)

    b = mix((5, 1, 1))
    others = [(5, 1, 1), (1, 0, 0), (3, 1, 1), (5, 1, 2), (5, 2, 1), (9.87, .51, .9)]
    sh, need = [short(w) for w in others], [8000 * mix(w)[z] / mix(w)[a] for w in others]
    k = lambda v: f'{round(v, -3):,.0f}'
    year = lambda y: sum(b[idx(f'{y}-01'):idx(f'{y}-12') + 1])
    full = [int(y) for y in d['cpi'] if idx(f'{y}-12') < len(b)]
    cy = max(full)
    return {'MONTHS_LOST': round(sh[0] / 8000), 'INC_LO': stayed(1.5), 'INC_HI': stayed(1), 'LOST_LO': k(min(sh)), 'LOST_HI': k(max(sh)),
            'ML_LO': round(min(sh) / 8000), 'ML_HI': round(max(sh) / 8000),
            'NEED_LO': f'{round(min(need), -2):,.0f}', 'NEED_HI': f'{round(max(need), -2):,.0f}',
            'NOT_RICE': round(100 * (1 - 5 * (s['rice'][z] - s['rice'][a]) / (b[z] - b[a]))),
            'CPI': round(100 * (d['cpi'][str(cy)] / d['cpi']['2018'] - 1)), 'CPI_YEAR': cy,
            'BAG': round(100 * (year(cy) / year(2018) - 1)), 'DROP': d['dropped'], 'ALL': f"{d['total']:,}",
            'NTOWNS': len(d['towns']), 'NSTRETCH': len(b) - 60}


def bangla_number(v):
    s = re.sub(r'\d{1,3}(,\d{3})+', lambda m: lakh(m[0].replace(',', '')), str(v))
    return s.translate(str.maketrans('0123456789', '০১২৩৪৫৬৭৮৯'))


def lakh(n):
    return n if len(n) < 4 else re.sub(r'(?<=\d)(?=(\d\d)+$)', ',', n[:-3]) + ',' + n[-3:]


def bangla(t):
    """The template with every sentence in src/bangla.txt swapped for its Bangla."""
    en, missing = None, []
    for line in (ROOT / 'src/bangla.txt').read_text(encoding='utf8').splitlines():
        if line.startswith('= '):
            en = line[2:]
        elif line.startswith('> '):
            if en not in t:
                missing.append(en[:80])
            t = t.replace(en, line[2:])
    if missing:
        raise BadData('src/bangla.txt no longer matches the page: ' + ' | '.join(missing))
    return t


def place_names():
    return dict(x.split('=', 1) for x in (ROOT / 'src/places.txt').read_text(encoding='utf8').splitlines() if '=' in x and x[0] != '#')


def untranslated(d):
    """Places that would show in English on the Bangla page."""
    used = {x for a, b, *_ in d['towns'] + d['bazaar']['markets'] for x in (a, b)}
    return sorted(used - set(place_names()))


def places(d):
    """The data with place names in Bangla. Each market also keeps its English name, so a saved town is the same on both pages."""
    names = place_names()
    n = lambda x: names.get(x, x)
    return {**d, 'towns': [[n(a), n(b), *c] for a, b, *c in d['towns']],
            'bazaar': {**d['bazaar'], 'markets': [[n(a), n(b), a + '|' + b] for a, b in d['bazaar']['markets']]}}


def build(d, lang='en'):
    t = (ROOT / 'src/template.html').read_text(encoding='utf8')
    num = facts(d)
    if lang == 'bn':
        t, d, num = bangla(t), places(d), {k: bangla_number(v) for k, v in num.items()}
    if not (d['next'] or {}).get('status', '').startswith('draft'):
        t = re.sub(r' <span class="draft">.*?</span>', '', t)
    for k, v in num.items():
        if '{{' + k + '}}' not in t:
            raise BadData('the template no longer uses ' + k)
        t = t.replace('{{' + k + '}}', str(v))
    t = t.replace('__OUTLINE__', (ROOT / 'src/outline.txt').read_text().strip())
    t = t.replace('__DATA__', json.dumps({k: v for k, v in d.items() if k != 'raw'}, separators=(',', ':'), ensure_ascii=False).replace('</', '<\\/'))
    if '{{' in t or '__DATA__' in t:
        raise BadData('a number in the template was not filled in')
    return t


def save(path, text):
    with open(path, 'w', encoding='utf8', newline='\n') as f:
        f.write(text)


def main(args, cache=None, state=None, page=None):
    cache = cache or ROOT / '.cache'
    state = state or ROOT / 'data/latest.json'
    page = page or ROOT / 'site/index.html'
    if '--offline' not in args:
        fetch(cache)
    old = json.loads(state.read_text(encoding='utf8')) if state.exists() else None
    cpi = old['cpi'] if old else {}
    if (cache / 'cpi.json').exists():
        try:
            got = {x['date']: round(x['value'], 2) for x in json.loads((cache / 'cpi.json').read_text())[1] if x['value'] and x['date'] >= '2006'}
            years = sorted(got)
            # Every year already known, and no year more than 25% above or 20% below the one before.
            if set(cpi) <= set(got) and all(.8 < got[b] / got[a] < 1.25 for a, b in zip(years, years[1:])):
                cpi = got
            else:
                print('General prices look incomplete or wrong, keeping the last ones')
        except (ValueError, LookupError, TypeError):
            print('General prices could not be read, keeping the last ones')
    wages = json.loads((ROOT / 'data/wages.json').read_text(encoding='utf8'))
    d = assemble(read_rows(cache / 'prices.csv'), wages, cpi, json.loads((cache / 'meta.json').read_text())['updated'],
                 places_on_map(cache / 'prices.csv'))
    bad = check(d, old)
    if bad and '--force' not in args:
        raise BadData('; '.join(bad))
    html, html_bn = build(d), build(d, 'bn')
    if untranslated(d):
        print('No Bangla name in src/places.txt for: ' + ', '.join(untranslated(d)))
    save(state, json.dumps(d, separators=(',', ':'), ensure_ascii=False))
    save(page, html)
    (page.parent / 'bn').mkdir(exist_ok=True)
    save(page.parent / 'bn/index.html', html_bn)
    was = month_at(len(old['series']['rice']) - 1) if old else 'nothing'
    print(f"Prices to {d['bazaar']['month']} (was {was}). {len(d['bazaar']['items'])} foods, {len(d['bazaar']['markets'])} markets, {len(d['towns'])} towns.")
    return d


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except BadData as e:
        sys.exit(f'Not updated, the page keeps its last good version. Reason: {e}')
