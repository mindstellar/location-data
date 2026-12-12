"""Place names in other languages, one small file per language and country.

The rows in data/ carry one name each: English first, folded to ASCII, because
that name is also where the slug comes from. The scan has always read every
label Wikidata holds, and the build dropped them. This writes them out beside
the dataset, for a consumer that shows "Athens" to one reader and "Αθήνα" to
another:

    names/el/GR.ndjson    the Greek names of the places in GR
    names/el.json         which countries have a Greek file, with its sha256

A row is listed only where the name differs from the one in data/, so a missing
row means "use the stored name". Each row repeats the slug and the position
beside the id, so a consumer can check that the id means the same place there
before it trusts the name.

Nothing in data/, json/ or csv/ changes because of this.
"""

import hashlib
import json
import os
import unicodedata

from contracts import coord
from countryblock import parse_point
from naming import strip_qualifier

LATIN = frozenset(('LATIN', 'MODIFIER'))
CYRILLIC = frozenset(('CYRILLIC', 'MODIFIER'))
ARABIC = frozenset(('ARABIC',))
HAN = frozenset(('CJK', 'IDEOGRAPHIC'))

# File name -> (Wikidata label languages in order of preference, scripts).
#
# The languages Shopclass has a translation for. Adding one is a line here;
# removing or renaming one takes a file away from whoever fetches it.
#
# English is not listed: the stored names are the English ones.
#
# The script is a filter. A Russian label in Latin letters is a label nobody
# has translated, and the stored name already says as much.
LANGUAGES = {
    'ar': (('ar',), ARABIC),
    'ca': (('ca',), LATIN),
    'cs': (('cs',), LATIN),
    'da': (('da',), LATIN),
    'de': (('de',), LATIN),
    'el': (('el',), frozenset(('GREEK',))),
    'es': (('es',), LATIN),
    'fa': (('fa',), ARABIC),
    'fr': (('fr',), LATIN),
    'he': (('he',), frozenset(('HEBREW',))),
    'hi': (('hi',), frozenset(('DEVANAGARI',))),
    'hr': (('hr',), LATIN),
    'hu': (('hu',), LATIN),
    'id': (('id',), LATIN),
    'it': (('it',), LATIN),
    'ja': (('ja',), HAN | {'HIRAGANA', 'KATAKANA', 'KATAKANA-HIRAGANA'}),
    'lt': (('lt',), LATIN),
    'mg': (('mg',), LATIN),
    'nb': (('nb', 'no'), LATIN),
    'nl': (('nl',), LATIN),
    'pl': (('pl',), LATIN),
    'pt': (('pt', 'pt-br'), LATIN),
    'pt-br': (('pt-br', 'pt'), LATIN),
    'ro': (('ro',), LATIN),
    'ru': (('ru',), CYRILLIC),
    'th': (('th',), frozenset(('THAI',))),
    'tr': (('tr',), LATIN),
    'uk': (('uk',), CYRILLIC),
    'vi': (('vi',), LATIN),
    'zh-hans': (('zh-hans', 'zh-cn', 'zh'), HAN),
    'zh-hant': (('zh-hant', 'zh-tw', 'zh-hk', 'zh'), HAN),
}

# A plain 'zh' label may be in either script, and nothing on it says which. These
# two encodings hold one script each, plus the characters both share, so a label
# that fits is right for that reader.
PLAIN_ZH = {'zh-hans': 'gb2312', 'zh-hant': 'big5'}

# The name column these land in holds 100 characters, and a label past that is
# a description. Same limit as naming._MAX_NAME, for the same reason.
MAX_NAME = 100

# Joiners are part of how Persian and Hindi are spelt. Every other invisible
# format character in a label is a copy-and-paste leftover.
_JOINERS = '\u200c\u200d'
_COMMAS = ',،、，'

_scripts = {}


def _script(char):
    script = _scripts.get(char)
    if script is None:
        # "CJK UNIFIED IDEOGRAPH-4E0B" -> CJK, "GREEK SMALL LETTER ..." -> GREEK
        script = _scripts[char] = unicodedata.name(char, '?').split()[0]
    return script


def _in_script(text, scripts):
    """Every letter belongs to the language's script, and there is a letter."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and all(_script(c) in scripts for c in letters)


def _fits(text, encoding):
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        return False
    return True


def _capitalised(text, lang):
    """Wikidata writes descriptive labels in lower case where the language
    does -- "périphérie d'Attique" -- and a list of places wants a capital."""
    first = text[0]
    if not first.islower():
        return text
    if first == 'i' and lang == 'tr':
        return 'İ' + text[1:]
    upper = first.upper()
    return upper + text[1:] if len(upper) == 1 else text


def clean_label(text, stored, lang):
    """A label as a name to show, or None where it is not one.

    `stored` is the name in data/. The label's own disambiguation comes off, as
    it did there: a bracket always, and everything after a comma when the
    stored name has none. What that makes ambiguous is settled afterwards, by
    drop_clashes().
    """
    text = unicodedata.normalize('NFC', text).replace('（', '(').replace('）', ')')
    text = ''.join(c for c in text
                   if c in _JOINERS or unicodedata.category(c) not in ('Cf', 'Cc') or c in '\t\n')
    text = strip_qualifier(' '.join(text.split()), usable=bool)[0]
    if not any(c in stored for c in _COMMAS):
        for comma in _COMMAS:
            text = text.split(comma)[0]
        text = text.strip()
    if not text or len(text) > MAX_NAME or any(c in text for c in '()[]<>|{}'):
        return None
    if not _in_script(text, LANGUAGES[lang][1]):
        return None
    return _capitalised(text, lang)


def translate(labels, stored):
    """{file language: name} for one place, only where the name differs.

    'mul' is Wikidata's "same in every language", and editors now delete the
    per-language copies of it. Left out, a French reader would lose the accents
    of "Saint-Étienne" the day someone tidied that item.
    """
    out = {}
    bare = strip_qualifier(stored)[0]
    for lang, (sources, scripts) in LANGUAGES.items():
        for source in sources + (('mul',) if scripts is LATIN else ()):
            text = labels.get(source)
            if text and source == 'zh' and not _fits(text, PLAIN_ZH[lang]):
                continue
            name = clean_label(text, stored, lang) if text else None
            if name:
                # The label matched the stored name before that was qualified,
                # so it adds nothing and only loses the qualifier.
                if name not in (stored, bare):
                    out[lang] = name
                break
    return out


def drop_clashes(rows, names):
    """The names that leave every row in one list telling itself apart.

    `rows` are (id, stored name) pairs that are shown together: the settlements
    of one region, or the regions of one country. `names` is id -> name. The
    stored names are unique in a region because some were qualified, "Aach
    (Konstanz)", and the translated ones have lost that. Two places showing one
    name is the failure the whole dataset is arranged to avoid, so a name that
    would do it is dropped and the row goes back to its stored name.

    One exception: when the rows sharing a name are all translated and exactly
    one of them has a plain stored name, that one keeps the translation. It is
    the place the name usually means -- see emit._qualify().

    Repeated until nothing changes, since a row going back to its stored name
    can meet a translation there. It ends because names are only ever removed.
    """
    names = dict(names)
    while names:
        shown = {}
        for qid, stored in rows:
            shown.setdefault(names.get(qid, stored).casefold(), []).append((qid, stored))
        dropped = False
        for sharing in shown.values():
            if len(sharing) < 2:
                continue
            translated = [qid for qid, _ in sharing if qid in names]
            plain = [qid for qid, stored in sharing if not stored.endswith(')')]
            keep = plain[0] if len(translated) == len(sharing) and len(plain) == 1 else None
            for qid in translated:
                if qid != keep:
                    del names[qid]
                    dropped = True
        if not dropped:
            break
    return names


def country_names(country, records, country_record, bucket_path):
    """{language: [row, ...]} for one built country.

    Labels are read again from the build's own per-country bucket rather than
    carried through build_country(): everything put on a row there has to be
    taken off again before it ships, and this way the published files cannot
    change because of the names.

    `records` holds the region records by id.
    """
    stored = {s['id']: s['name'] for r in country['regions'] for s in r['settlements']}
    found = {}
    if os.path.exists(bucket_path):
        with open(bucket_path, encoding='utf-8') as handle:
            for line in handle:
                record = json.loads(line)
                if record['id'] in stored and record['id'] not in found:
                    found[record['id']] = translate(record.get('labels') or {},
                                                    stored[record['id']])
    region_names = {}
    for region in country['regions']:
        record = records.get(region['id'])
        if record is None and region['id'] == country['id']:
            record = country_record
        region_names[region['id']] = translate((record or {}).get('labels') or {}, region['name'])
    country_labels = (country_record or {}).get('labels') or {}
    own = translate(country_labels, country['name'])
    lat, lng = parse_point((country_record or {}).get('coord'))

    def pick(source, ids, lang):
        return {i: source[i][lang] for i in ids if lang in source.get(i, ())}

    def row(kind, place, name):
        return {'type': kind, 'id': place['id'], 'slug': place['slug'],
                'latitude': place['latitude'], 'longitude': place['longitude'], 'name': name}

    out = {}
    for lang in LANGUAGES:
        rows = []
        if lang in own:
            rows.append(row('country', {'id': country['id'], 'slug': country['slug'],
                                        'latitude': coord(lat), 'longitude': coord(lng)}, own[lang]))
        regions = drop_clashes([(r['id'], r['name']) for r in country['regions']],
                               pick(region_names, region_names, lang))
        for region in country['regions']:
            if region['id'] in regions:
                rows.append(row('region', region, regions[region['id']]))
            settlements = region['settlements']
            kept = drop_clashes([(s['id'], s['name']) for s in settlements],
                                pick(found, [s['id'] for s in settlements], lang))
            rows.extend(row('settlement', s, kept[s['id']]) for s in settlements if s['id'] in kept)
        if rows:
            out[lang] = rows
    return out


def write_names(code, by_lang, names_dir):
    """names/<lang>/<CC>.ndjson. Returns {lang: index entry}."""
    entries = {}
    for lang, rows in by_lang.items():
        directory = os.path.join(names_dir, lang)
        os.makedirs(directory, exist_ok=True)
        payload = ''.join(json.dumps(row, separators=(',', ':'), ensure_ascii=False) + '\n'
                          for row in rows).encode('utf-8')
        with open(os.path.join(directory, '%s.ndjson' % code), 'wb') as out:
            out.write(payload)
        entries[lang] = {'code': code, 'file': 'names/%s/%s.ndjson' % (lang, code),
                         'rows': len(rows), 'bytes': len(payload),
                         'sha256': hashlib.sha256(payload).hexdigest()}
    return entries


def write_indexes(entries, names_dir):
    """names/<lang>.json, and what the manifest says about each language.

    One index per language, not 7,000 more entries in the manifest: every
    consumer downloads the manifest, and one that wants Greek wants only Greek.
    """
    summary = {}
    for lang in sorted(entries):
        countries = sorted(entries[lang], key=lambda entry: entry['code'])
        payload = (json.dumps({'language': lang, 'license': 'CC0-1.0', 'countries': countries},
                              indent=1, sort_keys=True) + '\n').encode('utf-8')
        with open(os.path.join(names_dir, '%s.json' % lang), 'wb') as out:
            out.write(payload)
        summary[lang] = {'file': 'names/%s.json' % lang, 'countries': len(countries),
                         'rows': sum(entry['rows'] for entry in countries),
                         'sha256': hashlib.sha256(payload).hexdigest()}
    return summary
