"""Lấy danh sách video đang công khai trên kênh YouTube @duydia rồi ghi vào danh-sach.js.
   python3 cap-nhat-video.py <danh-sach.js> [danh sách đang có trên web]
Máy ở nhà chạy qua "./dong-bo-web.sh video", GitHub tự chạy theo giờ trong workflows/pages.yml.
Trang kênh không đọc được thì thêm video mới từ RSS (15 video gần nhất). Hỏng cả hai thì giữ danh sách cũ."""
import json, os, re, ssl, sys, time, unicodedata, urllib.error, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

KENH, MA_KENH, LE = '/@duydia', 'UCEC_QO7r1UkIVCTm0363QaA', 'Phim lẻ và giải thích'
YT = os.environ.get('YT', 'https://www.youtube.com')  # đổi được để thử lúc YouTube hỏng
ctx = ssl.create_default_context(cafile='/etc/ssl/cert.pem' if os.path.exists('/etc/ssl/cert.pem') else None)

def lay(u, d=None):
    r = urllib.request.Request(u, data=d and json.dumps(d).encode(), headers={'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'vi', **({'Content-Type': 'application/json'} if d else {})})
    for lan in range(3):
        try: return urllib.request.urlopen(r, timeout=25, context=ctx).read().decode()
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404) or lan == 2: raise
        except OSError:
            if lan == 2: raise
        time.sleep(2 + 3 * lan)

def ma_tiep(o):
    if isinstance(o, dict):
        if 'continuationItemRenderer' in o:
            m = re.search(r'"token": "([^"]+)"', json.dumps(o['continuationItemRenderer']))
            if m: yield m[1]
        for v in o.values(): yield from ma_tiep(v)
    elif isinstance(o, list):
        for v in o: yield from ma_tiep(v)

def ds(muc):
    s = lay(f'{YT}{KENH}/{muc}'); tim = lambda k: re.search(f'"{k}":"([^"]+)', s)[1]
    khach = {'clientName': 'WEB', 'clientVersion': tim('INNERTUBE_CLIENT_VERSION'), 'hl': 'vi', 'gl': 'VN', 'visitorData': tim('visitorData')}
    o = json.loads(re.search(r'var ytInitialData = (\{.*?\});</script>', s, re.S)[1]); ids = []
    for _ in range(60):
        ids += [k for k in dict.fromkeys(re.findall(r'"(?:contentId|videoId)": "([\w-]{11})"', json.dumps(o))) if k not in ids]
        c = list(ma_tiep(o))
        if not c: break
        o = json.loads(lay(f'{YT}/youtubei/v1/browse?key=' + tim('INNERTUBE_API_KEY'), {'context': {'client': khach}, 'continuation': c[0]}))
    return ids

def ten(i):
    try: d = json.loads(lay(f'{YT}/oembed?format=json&url=https://www.youtube.com/watch?v=' + i))
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403, 404): return None  # đã xoá, riêng tư hoặc không cho nhúng
        raise
    return [i, re.sub(r'^ấu Phá', 'Đấu Phá', d['title'].strip())] if d['author_url'].lower().endswith(KENH) else None

def co_ten(ids):
    with ThreadPoolExecutor(8) as p: return [v for v in p.map(ten, ids) if v]

def doc(f):
    s = open(f, encoding='utf-8').read(); s = s[s.index('{'):s.rindex('}') + 1]
    o = json.loads(re.sub(r'^ (ngan|dai):', r'"\1":', s, flags=re.M))
    return o['ngan'], [x for _, l in o['dai'] for x in l]

def tu_kenh(cu):
    ngan, dai = co_ten(ds('shorts')), co_ten(ds('videos'))
    for moi, c, m in ((ngan, cu[0], 'ngắn'), (dai, cu[1], 'dài')):
        if len(moi) < max(10, .7 * len(c)): raise ValueError(f'chỉ thấy {len(moi)} video {m}, trước đó có {len(c)}')
    return ngan, dai

def tu_rss(cu):
    ns = {'a': 'http://www.w3.org/2005/Atom', 'y': 'http://www.youtube.com/xml/schemas/2015'}
    co = {i for l in cu for i, _ in l}; ngan, dai = [], []
    for e in ET.fromstring(lay(f'{YT}/feeds/videos.xml?channel_id={MA_KENH}')).findall('a:entry', ns):
        i = e.find('y:videoId', ns).text
        if i not in co: (ngan if '/shorts/' in e.find('a:link', ns).get('href') else dai).append(i)
    return co_ten(ngan) + cu[0], co_ten(dai) + cu[1]

def gom(dai):  # phim nhiều phần: gom theo tên bộ, xếp từ phần 1
    nhom, le = {}, []
    for i, t in dai:
        t = unicodedata.normalize('NFC', t); m = re.match(r'(.+?)\s*[-–—:|]\s*Phần\s*(\d+)', t, re.I)
        if m: nhom.setdefault(re.sub(r'\s+', ' ', m[1]).casefold(), []).append((int(m[2]), m[1], i, t))
        else: le.append([i, t])
    # các bộ giữ thứ tự: bộ nào có phần mới nhất đứng trước
    return [[sorted(v)[0][1], [[i, t] for _, _, i, t in sorted(v)]] for v in nhom.values()] + [[LE, le]]

def ghi(f, ngan, dai):
    v = lambda x: json.dumps(x, ensure_ascii=False)
    s = '// Tệp này do máy tạo ra (cap-nhat-video.py), đừng sửa tay.\nwindow.VIDEO = {\n ngan: [\n' + ',\n'.join('  ' + v(x) for x in ngan) + '],\n dai: [\n' + ',\n'.join('  [' + v(b) + ', [\n' + ',\n'.join('   ' + v(x) for x in l) + ']]' for b, l in gom(dai)) + ']\n};\n'
    open(f, 'w', encoding='utf-8').write(s)

if __name__ == '__main__':
    dich, cu = sys.argv[1], None
    for f in reversed(sys.argv[1:]):  # ưu tiên danh sách đang chạy trên web
        try: cu = cu or doc(f)
        except (OSError, ValueError, KeyError): print('Không đọc được danh sách cũ', f)
    if not cu: sys.exit('Không có danh sách cũ nào đọc được.')
    for nguon, ham in (('trang kênh', tu_kenh), ('RSS', tu_rss)):
        try: ngan, dai = ham(cu); break
        except Exception as e: print(f'::warning::Không lấy được từ {nguon}: {type(e).__name__} {e}')
    else: nguon, (ngan, dai) = 'danh sách cũ', cu
    ghi(dich, ngan, dai)
    co = {i for l in cu for i, _ in l}; nay = {i for l in (ngan, dai) for i, _ in l}
    print(f'Lấy từ {nguon}: {len(ngan)} video ngắn, {len(dai)} video dài. Thêm {len(nay - co)}, bớt {len(co - nay)}.')
