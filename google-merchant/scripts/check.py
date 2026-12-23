#!/usr/bin/env python3
"""Проверка сайта и товарного фида для Google Merchant Center. Только чтение, без зависимостей."""
import argparse, collections, csv, html, http.client, io, json, os, re, struct, sys, threading, time
import urllib.error, urllib.request, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urljoin, urlsplit

UA = 'Mozilla/5.0 (compatible; feed-check/1.0)'
TAX = 'https://www.google.com/basepages/producttype/taxonomy-with-ids.en-US.txt'
LIMITS = {'id': 50, 'title': 150, 'description': 5000, 'link': 2000, 'image_link': 2000, 'brand': 70,
          'mpn': 70, 'item_group_id': 50, 'product_type': 750, 'short_title': 150}
REQUIRED = ['id', 'title', 'description', 'link', 'image_link', 'availability', 'price']
AVAIL = {'in_stock', 'out_of_stock', 'preorder', 'backorder'}
TRUST = {'контакты': r'контакт|contact|kontakt', 'доставка': r'доставк|dostavk|deliver|shipping',
         'оплата': r'оплат|oplat|payment', 'возврат': r'возврат|vozvrat|refund|return|обмен',
         'персональные данные': r'конфиденциальн|privacy|konfiden|персональн'}


def get(url, limit=None, timeout=10):
    url = quote(url, safe=":/?#[]@!$&'()*+,;=%~")
    head = {'User-Agent': UA}
    if limit:
        head['Range'] = f'bytes=0-{limit - 1}'
    with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=timeout) as r:
        return r.read(limit) if limit else r.read(), r.geturl()


def text(b):
    if b[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return b.decode('utf-16')
    return b.decode('utf-8-sig', 'replace')


def parse(b):
    """Фид -> список {атрибут: [значения]}"""
    s = text(b)
    if not s.lstrip().startswith('<'):
        rows = csv.DictReader(io.StringIO(s), delimiter='\t')
        return [{k.strip().lower().replace(' ', '_'): [v.strip()] for k, v in r.items()
                 if isinstance(k, str) and isinstance(v, str) and v.strip()} for r in rows]
    if '<!DOCTYPE' in s[:2000] or '<!ENTITY' in s[:2000]:
        sys.exit('В файле есть DOCTYPE: это не фид Google (возможно, YML Яндекса или HTML).')
    root = ET.fromstring(b)
    if root.tag == 'yml_catalog':
        sys.exit('Это YML-фид Яндекса, для Google нужен отдельный.')
    out = []
    for n in root.iter():
        if n.tag.split('}')[-1] in ('item', 'entry'):
            d = collections.defaultdict(list)
            for c in n:
                v = (c.text or '').strip() or c.get('href', '') or ('+' if len(c) else '')
                if v:
                    d[c.tag.split('}')[-1]].append(v)
            out.append(dict(d))
    return out


def money(s):
    m = re.fullmatch(r'(\d+(?:\.\d+)?) ?([A-Z]{3})', s or '')
    return (float(m[1]), m[2]) if m else None


def gtin_ok(s):
    s = re.sub(r'[\s-]', '', s)
    if not re.fullmatch(r'\d{8}|\d{12,14}', s):
        return False
    return sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(reversed(s))) % 10 == 0


def dim(b):
    if b[:8] == b'\x89PNG\r\n\x1a\n':
        return struct.unpack('>II', b[16:24])
    if b[:3] == b'GIF':
        return struct.unpack('<HH', b[6:10])
    if b[:4] == b'RIFF':
        k = b[12:16]
        if k == b'VP8X':
            return 1 + int.from_bytes(b[24:27], 'little'), 1 + int.from_bytes(b[27:30], 'little')
        if k == b'VP8 ':
            return tuple(x & 0x3fff for x in struct.unpack('<HH', b[26:30]))
        if k == b'VP8L':
            n = int.from_bytes(b[21:25], 'little')
            return (n & 0x3fff) + 1, ((n >> 14) & 0x3fff) + 1
    if b[:2] == b'\xff\xd8':
        p = 2
        while p + 9 < len(b):
            if b[p] != 0xff or b[p + 1] == 0xff:
                p += 1
                continue
            m = b[p + 1]
            if 0xc0 <= m <= 0xcf and m not in (0xc4, 0xc8, 0xcc):
                h, w = struct.unpack('>HH', b[p + 5:p + 9])
                return w, h
            p += 2 + struct.unpack('>H', b[p + 2:p + 4])[0]
    return None


LOCAL = threading.local()


def head_bytes(url, limit):
    """Начало файла через постоянное соединение: без нового TLS на каждое фото"""
    u = urlsplit(quote(url, safe=":/?#[]@!$&'()*+,;=%~"))
    pool = LOCAL.__dict__.setdefault('pool', {})
    key = (u.scheme, u.netloc)
    for fresh in (False, True):
        c = pool.get(key)
        if fresh or c is None:
            fresh = True
            cls = http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection
            c = pool[key] = cls(u.netloc, timeout=8)
        try:
            c.request('GET', (u.path or '/') + ('?' + u.query if u.query else ''),
                      headers={'User-Agent': UA, 'Range': f'bytes=0-{limit - 1}'})
            r = c.getresponse()
            b = r.read(limit)
            if not r.isclosed():  # сервер не понял Range: остаток не качаем
                pool.pop(key).close()
            if 300 <= r.status < 400:
                return get(url, limit, 8)[0]
            if r.status >= 400:
                raise urllib.error.HTTPError(url, r.status, r.reason, None, None)
            return b
        except (http.client.HTTPException, OSError) as e:
            if isinstance(e, urllib.error.HTTPError):
                raise
            pool.pop(key, None)
            c.close()
            if fresh:
                raise


def image(url, end):
    if time.time() > end:
        return None
    err = 'формат не распознан'
    for limit in (32768, 400000):  # заголовка обычно хватает, большие EXIF дочитываем
        try:
            d = dim(head_bytes(url, limit))
            if d:
                return d
        except urllib.error.HTTPError as e:
            return f'HTTP {e.code}'
        except Exception as e:
            err = type(e).__name__
    return err


def offers(page):
    """Offer из JSON-LD страницы"""
    found = []
    def walk(x):
        if isinstance(x, list):
            [walk(i) for i in x]
        elif isinstance(x, dict):
            t = x.get('@type')
            if 'Product' in (t if isinstance(t, list) else [t]) and x.get('offers'):
                o = x['offers']
                found.extend(i for i in (o if isinstance(o, list) else [o]) if isinstance(i, dict))
            [walk(v) for v in x.values() if isinstance(v, (dict, list))]
    for m in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            walk(json.loads(m))
        except ValueError:
            pass
    return found


def landing(item, end):
    if time.time() > end:
        return None
    try:
        b, final = get(item['link'][0], timeout=12)
    except urllib.error.HTTPError as e:
        return [f'страница товара: HTTP {e.code}']
    except Exception as e:
        return [f'страница товара не открылась ({type(e).__name__})']
    bad = []
    if urlsplit(final).netloc.removeprefix('www.') != urlsplit(item['link'][0]).netloc.removeprefix('www.'):
        bad.append('страница товара: редирект на другой домен')
    of = offers(text(b))
    if not of:
        return bad + ['страница товара: нет Product/Offer в JSON-LD']
    if any(o.get('@type') == 'AggregateOffer' for o in of):
        bad.append('страница товара: AggregateOffer вместо Offer с одной ценой')
    if not any(o.get('price') or o.get('priceSpecification') for o in of):
        bad.append('страница товара: в разметке нет точной цены')
    want = {m[0] for a in ('price', 'sale_price') if (m := money(item.get(a, [''])[0]))}
    have = set()
    for o in of:
        ps = o.get('priceSpecification')
        ps = ps[0] if isinstance(ps, list) and ps else ps
        for v in (o.get('price'), ps.get('price') if isinstance(ps, dict) else None):
            try:
                have.add(float(str(v).replace(' ', '').replace(',', '.')))
            except ValueError:
                pass
    if want and have and not want & have:
        bad.append('цена в фиде не совпадает с разметкой страницы')
    av = {re.sub(r'(?<!^)(?=[A-Z])', '_', str(o['availability']).split('/')[-1]).lower()
          for o in of if o.get('availability')}
    if not av:
        bad.append('страница товара: в разметке нет availability')
    elif item.get('availability') and item['availability'][0] not in {'preorder' if a == 'pre_order' else 'backorder' if a == 'back_order' else a for a in av}:
        bad.append('наличие в фиде не совпадает с разметкой страницы')
    return bad


def allowed(robots, agent, path):
    groups, agents, rules = [], [], []
    for line in robots.splitlines():
        k, _, v = line.split('#')[0].partition(':')
        k, v = k.strip().lower(), v.strip()
        if k == 'user-agent':
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(v.lower())
        elif k in ('allow', 'disallow') and agents:
            rules.append((k, v))
    groups.append((agents, rules))
    names = [agent.lower()] + (['googlebot'] if agent == 'Googlebot-Image' else []) + ['*']
    for n in names:
        mine = [r for a, rs in groups if n in a for r in rs]
        if any(n in a for a, _ in groups):
            break
    best = (0, True)
    for k, v in mine:
        if v:
            rx = re.escape(v).replace(r'\*', '.*')
            rx = rx[:-2] + '$' if rx.endswith(r'\$') else rx
            if re.match(rx, path):
                best = max(best, (len(v), k == 'allow'))
    return best[1]


def check_site(site, items):
    ok, bad = [], []
    try:
        b, final = get(site)
    except Exception as e:
        return ok, [f'главная не открылась: {e}']
    page = text(b)
    (ok if final.startswith('https://') else bad).append(f'главная открывается по адресу {final}')
    links = [(html.unescape(h), html.unescape(re.sub(r'<[^>]+>', ' ', t))) for h, t in
             re.findall(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page, re.S | re.I)]
    for name, rx in TRUST.items():
        # короткий текст ссылки: чтобы не принять карточку товара за служебную страницу
        hit = [h for h, t in links if re.search(rx, ' '.join(t.split()), re.I) and len(t.split()) <= 6] \
            or [h for h, _ in links if re.search(rx, urlsplit(h).path, re.I)]
        (ok if hit else bad).append(f'{name}: ' + (urljoin(final, hit[0]) if hit else 'не нашёл ссылку на главной, проверь вручную'))
    for name, rx in {'телефон': r'href=["\']tel:', 'почта': r'href=["\']mailto:|[\w.-]+@[\w-]+\.\w{2,}',
                     'ИНН/ОГРН': r'(ИНН|ОГРН)\D{0,20}\d{10,15}'}.items():
        (ok if re.search(rx, page, re.I) else bad).append(f'{name} на главной' + ('' if re.search(rx, page, re.I) else ': не нашёл, проверь вручную на других страницах'))
    try:
        robots = text(get(urljoin(final, '/robots.txt'))[0])
    except Exception as e:
        robots = ''
        if getattr(e, 'code', None) != 404:
            bad.append(f'robots.txt не прочитан: {e}')
    path = lambda u: (urlsplit(u).path or '/') + ('?' + urlsplit(u).query if urlsplit(u).query else '')
    for agent, attr in (('Googlebot', 'link'), ('Googlebot-Image', 'image_link'), ('StoreBot-Google', 'link')):
        urls = [i[attr][0] for i in items if i.get(attr)] or [final]
        no = [u for u in urls if urlsplit(u).netloc == urlsplit(final).netloc and not allowed(robots, agent, path(u))]
        (bad if no else ok).append(f'robots.txt, {agent}: ' + (f'закрыто {len(no)} из {len(urls)}, например {no[0]}' if no else f'открыто (проверено адресов: {len(urls)})'))
    return ok, bad


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--site')
    a.add_argument('--feed', help='URL или файл')
    a.add_argument('--urls', help='адреса карточек через запятую, если фида ещё нет')
    a.add_argument('--out', help='папка для report.json и problems.csv')
    a.add_argument('--pages', type=int, default=20, help='сколько страниц товаров сверить')
    a.add_argument('--seconds', type=int, default=45, help='лимит на фото и страницы')
    a.add_argument('--no-net', action='store_true', help='не проверять фото и страницы')
    o = a.parse_args()
    if not (o.site or o.feed or o.urls):
        a.error('нужен --site, --feed или --urls')
    probs, items, notes = collections.defaultdict(list), [], []
    if o.feed:
        try:
            raw = get(o.feed, timeout=40)[0] if re.match(r'https?://', o.feed) else open(o.feed, 'rb').read()
            items = parse(raw)
        except (OSError, ET.ParseError) as e:
            sys.exit(f'Фид не прочитан: {e}')
        if not items:
            sys.exit('В фиде нет товаров.')
    tax = None
    if any('google_product_category' in i for i in items):
        try:
            tax = set()
            for line in text(get(TAX)[0]).splitlines()[1:]:
                tax.update(line.split(' - ', 1))
        except Exception as e:
            tax = None
            notes.append(f'категории Google не проверены: {e}')
    ids = collections.Counter(i.get('id', [''])[0].lower() for i in items)
    for n, i in enumerate(items, 1):
        one = lambda k: i.get(k, [''])[0]
        key = one('id') or f'строка {n}'
        add = lambda p: probs[p].append(key)
        for k in REQUIRED:
            if not one(k):
                add(f'нет обязательного {k}')
        for k, m in LIMITS.items():
            if len(one(k)) > m:
                add(f'{k} длиннее {m}')
        if one('id') and ids[one('id').lower()] > 1:
            add('повтор id')
        if one('availability') and one('availability') not in AVAIL:
            add('неверное значение availability')
        if one('availability') in ('preorder', 'backorder') and not one('availability_date'):
            add('нет availability_date для предзаказа')
        p, sp = money(one('price')), money(one('sale_price'))
        if one('price') and (not p or p[0] <= 0):
            add('неверный формат price или 0')
        if one('sale_price') and (not sp or not p or sp[1] != p[1] or sp[0] >= p[0]):
            add('sale_price неверна или не ниже price')
        if one('condition') and one('condition') not in ('new', 'used', 'refurbished'):
            add('неверное значение condition')
        if any(not gtin_ok(g) for g in i.get('gtin', [])):
            add('неверный GTIN')
        no = one('identifier_exists').lower() in ('no', 'false')
        if no and any(one(k) for k in ('gtin', 'mpn', 'brand')):
            add('identifier_exists=no вместе с brand/gtin/mpn')
        if not no and not one('gtin') and not (one('brand') and one('mpn')):
            add('нет gtin и нет пары brand+mpn')
        if tax and one('google_product_category') and one('google_product_category') not in tax:
            add('категории нет в списке Google')
        if len(i.get('additional_image_link', [])) > 10:
            add('больше 10 дополнительных фото')
        if re.search(r'<[a-z/][^>]*>', one('description'), re.I):
            add('HTML в описании')
        for k in ('link', 'image_link'):
            if one(k) and not re.match(r'https?://', one(k)):
                add(f'{k} не начинается с http(s)')
    if items and not o.no_net:
        end = time.time() + o.seconds
        web = lambda i, k: re.match(r'https?://', i.get(k, [''])[0])
        pages = [i for i in items if web(i, 'link')]
        pages = pages[::max(1, len(pages) // max(1, o.pages))][:o.pages]
        imgs = [i for i in items if web(i, 'image_link')]
        with ThreadPoolExecutor(3) as pp, ThreadPoolExecutor(8) as ip:  # бережно к серверу
            pr = [(i, pp.submit(landing, i, end)) for i in pages]
            ir = [(i, ip.submit(image, i['image_link'][0], end)) for i in imgs]
        skip = 0
        for i, f in ir:
            r, key = f.result(), i.get('id', ['?'])[0]
            if r is None:
                skip += 1
            elif isinstance(r, str):
                probs[f'фото не прочитано ({r})'].append(key)
            elif min(r) < 500:
                probs['фото меньше 500×500'].append(f'{key} ({r[0]}×{r[1]})')
            elif min(r) < 1500:
                probs['рекомендация: фото меньше 1500×1500'].append(key)
        pskip = sum(f.result() is None for _, f in pr)
        for i, f in pr:
            for p in f.result() or []:
                probs[p].append(i.get('id', ['?'])[0])
        notes.append(f'фото проверено {len(imgs) - skip} из {len(items)}, страниц товаров {len(pages) - pskip} из {len(items)} (выборка)')
    if o.urls:
        cards = [{'link': [u.strip()]} for u in o.urls.split(',') if u.strip()][:o.pages]
        end = time.time() + o.seconds
        with ThreadPoolExecutor(3) as ex:
            for c, r in zip(cards, ex.map(lambda c: landing(c, end), cards)):
                for p in r or (['не успел проверить'] if r is None else []):
                    probs[p].append(c['link'][0])
        items_for_site = items or cards
        print(f'КАРТОЧКИ: {len(cards)}' + ('' if probs else ', проблем разметки не найдено'))
        if not items:
            [print(f'  {len(l):>5}  {p}: ' + ', '.join(l[:5])) for p, l in probs.items()]
    else:
        items_for_site = items
    ok, bad = check_site(o.site, items_for_site) if o.site else ([], [])
    stat = {k: dict(collections.Counter(i.get(k, ['—'])[0] for i in items).most_common(5))
            for k in ('availability', 'brand', 'identifier_exists', 'google_product_category')} if items else {}
    if items:
        print(f'ФИД: товаров {len(items)}')
        for k, v in stat.items():
            print(f'  {k}: ' + ', '.join(f'{x} – {c}' for x, c in v.items()))
        print('\nПРОБЛЕМЫ ФИДА' + ('' if probs else ': не найдены'))
        for p, l in sorted(probs.items(), key=lambda x: (x[0].startswith('реком'), -len(x[1]))):
            print(f'  {len(l):>5}  {p}: ' + ', '.join(l[:5]) + (' …' if len(l) > 5 else ''))
        if len(items) > 20 and len(stat['availability']) == 1:
            print('  !      у всех товаров одинаковое наличие: проверь, не константа ли это в коде')
    if o.site:
        print('\nСАЙТ')
        [print('  +', x) for x in ok]
        [print('  !', x) for x in bad]
    [print('\nПримечание:', x) for x in notes]
    if o.out:
        os.makedirs(o.out, exist_ok=True)
        with open(os.path.join(o.out, 'report.json'), 'w', encoding='utf-8') as f:
            json.dump({'items': len(items), 'stat': stat, 'problems': probs, 'site_ok': ok, 'site_problems': bad,
                       'notes': notes}, f, ensure_ascii=False, indent=1)
        with open(os.path.join(o.out, 'problems.csv'), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['Проблема', 'Товар'])
            w.writerows((p, x) for p, l in probs.items() for x in l)
            w.writerows((x, 'сайт') for x in bad)
        print('\nОтчёт:', os.path.abspath(o.out))


if __name__ == '__main__':
    main()
