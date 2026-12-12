from flask import Flask, request, redirect, url_for, render_template_string, session, jsonify
import requests, re, random, os, json, html, time
from html.parser import HTMLParser
from urllib.parse import urlparse

APP_SECRET = os.environ.get('APP_SECRET', 'change_this_secret')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin123')
DOMAINS_FILE = 'domains.json'
API_MAILBOX = 'https://api.catchmail.io/api/v1/mailbox'
API_MESSAGE = 'https://api.catchmail.io/api/v1/message/{}'

DEFAULT_DOMAINS = [
    'vua36.online', 'sena36.online', 'paris36.site', 'hanoi36.shop',
    'quynhon36.store', 'todoi36.online', 'thanhhoa.store', 'thanhhoa.fun',
    'shop36.online', 'shop36.site', 'shopthanhhoa.online'
]

HO = ['nguyen','tran','le','pham','hoang','huynh','phan','vu','vo','dang','bui','do','ho','ngo','duong','ly']
TEN_DEM = ['van','minh','quang','duc','gia','thanh','tuan','bao','anh','nhat','hoai','trung','ngoc','huu']
TEN = ['anh','hieu','huy','long','nam','phuc','khang','dat','son','duy','tuan','phong','linh','trang','vy','ngan','thao','han','nhi','my']

app = Flask(__name__)
app.secret_key = APP_SECRET


def load_domains():
    if not os.path.exists(DOMAINS_FILE):
        return DEFAULT_DOMAINS
    try:
        with open(DOMAINS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) and data else DEFAULT_DOMAINS
    except Exception:
        return DEFAULT_DOMAINS


def clean_domain(domain):
    return domain.strip().lower().replace('https://','').replace('http://','').replace('/','')


def email_domain(email):
    return email.split('@')[-1].lower().strip() if '@' in email else ''


def is_allowed_domain(email):
    return email_domain(email) in load_domains()


def random_email(domain):
    name = f"{random.choice(HO)}{random.choice(TEN_DEM)}{random.choice(TEN)}{random.randint(1000,9999)}"
    return f'{name}@{domain}'


def generate_two_cross_domain():
    domains = load_domains()
    if len(domains) < 2:
        return None, 'Cần ít nhất 2 domain để tạo 2 email không trùng domain.'
    selected = random.sample(domains, 2)
    return [{'domain': d, 'email': random_email(d)} for d in selected], None


VOID_HTML_TAGS = {
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
    'link', 'meta', 'param', 'source', 'track', 'wbr'
}
DROP_CONTENT_TAGS = {'script', 'iframe', 'frame', 'frameset', 'object', 'applet'}
DROP_VOID_TAGS = {'base', 'embed'}

ACTION_TEXT_KEYWORDS = (
    'sign in', 'log in', 'login', 'verify', 'confirm', 'activate',
    'continue', 'accept', 'approve', 'authorize', 'authenticate',
    'reset', 'recover', 'magic link', 'get code', 'complete',
    'validate', 'claim', 'open ', 'click here',
    'xác minh', 'xác nhận', 'đăng nhập', 'kích hoạt', 'tiếp tục'
)
STRONG_AUTH_TEXT_KEYWORDS = (
    'sign in', 'log in', 'login', 'verify', 'confirm', 'activate',
    'reset', 'magic link', 'xác minh', 'xác nhận', 'đăng nhập', 'kích hoạt'
)
ACTION_URL_KEYWORDS = (
    'magic-link', 'magic_link', 'magiclink', 'verify', 'confirm',
    'signin', 'sign-in', 'login', 'log-in', 'auth', 'activate',
    'token', 'oauth', 'callback', 'validate', 'reset', 'code',
    'invite', 'action', 'sso'
)
NOISE_TEXT_KEYWORDS = (
    'unsubscribe', 'privacy', 'terms', 'cookie', 'help', 'support',
    'contact', 'opt out', 'opt-out', 'manage preferences', 'email preferences',
    'view in browser', 'view online', 'twitter', 'linkedin', 'youtube',
    'instagram', 'facebook', 'tiktok', 'status', 'blog', 'about us', 'careers'
)
SOCIAL_HOSTS = (
    'twitter.com', 'x.com', 'linkedin.com', 'youtube.com',
    'instagram.com', 'facebook.com', 'tiktok.com'
)
NOISE_URL_KEYWORDS = ('unsubscribe', 'privacy', 'terms', 'optout', 'opt-out', 'preferences')


def is_safe_url(url, allow_mailto=False, allow_data_image=False):
    if not url or not isinstance(url, str):
        return False
    u = url.strip()
    if not u or any(ord(c) < 32 or ord(c) == 127 for c in u):
        return False
    if allow_data_image and re.match(
        r'^data:image/(?:png|jpe?g|gif|webp|bmp|ico);base64,[a-z0-9+/=\s]+$', u, re.I
    ):
        return True
    try:
        parsed = urlparse(u)
    except Exception:
        return False
    scheme = parsed.scheme.lower()
    if scheme in ('http', 'https'):
        return bool(parsed.netloc)
    if allow_mailto and scheme == 'mailto':
        return bool(parsed.path)
    return False


def html_to_text(raw_html):
    if not raw_html:
        return ''
    text = re.sub(r'<!--.*?-->', ' ', raw_html, flags=re.S)
    text = re.sub(r'<(script|style)\b[^>]*>.*?</\1>', ' ', text, flags=re.S | re.I)
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.I)
    text = re.sub(r'</(?:p|div|tr|li|h[1-6]|table|section|blockquote)>', '\n', text, flags=re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = html.unescape(text)
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.splitlines()]
    cleaned = '\n'.join(lines)
    return re.sub(r'\n{3,}', '\n\n', cleaned).strip()


def get_body_parts(msg):
    body = msg.get('body', '')
    if isinstance(body, dict):
        body_text = body.get('text') or ''
        body_html = body.get('html') or ''
        if body_html and not body_text:
            body_text = html_to_text(body_html)
        if not body_text and not body_html:
            body_text = str(body)
        return str(body_text), str(body_html)
    raw = '' if body is None else str(body)
    if re.search(r'<(?:!doctype|html|body|div|table|p|a|br)\b', raw, re.I):
        return html_to_text(raw), raw
    return raw, ''


def get_body(msg):
    return get_body_parts(msg)[0]


class _LinkExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._stack = []
        self._current = None

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        attr_map = {k.lower(): (v or '') for k, v in attrs if k}
        if t == 'a' and self._current is None:
            href = attr_map.get('href', '').strip()
            parent_style = ''
            parent_class = ''
            for pt, pstyle, pclass in reversed(self._stack):
                if pt in ('td', 'div', 'span', 'p', 'th'):
                    parent_style = pstyle
                    parent_class = pclass
                    break
            self._current = {
                'url': href,
                'parts': [],
                'has_img': False,
                'img_alt': '',
                'style': attr_map.get('style', ''),
                'class': attr_map.get('class', ''),
                'parent_style': parent_style,
                'parent_class': parent_class,
            }
        elif t == 'img' and self._current is not None:
            self._current['has_img'] = True
            alt = attr_map.get('alt', '').strip()
            if alt and not self._current['img_alt']:
                self._current['img_alt'] = alt
        if t not in VOID_HTML_TAGS:
            self._stack.append((t, attr_map.get('style', ''), attr_map.get('class', '')))

    def handle_endtag(self, tag):
        t = tag.lower()
        if t == 'a' and self._current is not None:
            label = re.sub(r'\s+', ' ', ''.join(self._current['parts'])).strip()
            self.links.append({
                'url': self._current['url'],
                'label': label,
                'has_img': self._current['has_img'],
                'img_alt': self._current['img_alt'],
                'style': self._current['style'],
                'class': self._current['class'],
                'parent_style': self._current['parent_style'],
                'parent_class': self._current['parent_class'],
            })
            self._current = None
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx][0] == t:
                del self._stack[idx:]
                break

    def handle_data(self, data):
        if self._current is not None:
            self._current['parts'].append(data)


def _is_noise_link(label, img_alt, has_img, url):
    label_low = label.lower()
    alt_low = img_alt.lower()
    if not label and has_img:
        return True
    has_strong_auth = any(k in label_low for k in STRONG_AUTH_TEXT_KEYWORDS)
    if not has_strong_auth:
        if any(k in label_low for k in NOISE_TEXT_KEYWORDS) or any(k in alt_low for k in NOISE_TEXT_KEYWORDS):
            return True
    try:
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        path_q = f"{parsed.path}?{parsed.query}".lower()
    except Exception:
        host, path_q = '', ''
    if any(host == sh or host.endswith('.' + sh) for sh in SOCIAL_HOSTS):
        return True
    if not has_strong_auth and any(k in path_q for k in NOISE_URL_KEYWORDS):
        return True
    return False


def _score_action_link(item):
    label = item['label']
    url = item['url']
    if not is_safe_url(url):
        return -1
    if _is_noise_link(label, item.get('img_alt', ''), item.get('has_img', False), url):
        return -1
    label_low = label.lower()
    url_low = url.lower()
    style_blob = ' '.join([
        item.get('style', ''),
        item.get('class', ''),
        item.get('parent_style', ''),
        item.get('parent_class', ''),
    ]).lower()
    score = 0
    if any(k in label_low for k in ACTION_TEXT_KEYWORDS):
        score += 10
    if any(k in url_low for k in ACTION_URL_KEYWORDS):
        score += 8
    if any(k in style_blob for k in ('padding', 'background', 'border-radius', 'inline-block', 'btn', 'button')):
        score += 4
    return score


def extract_action_links(body_html, body_text):
    candidates = []
    seen_urls = {}
    if body_html:
        extractor = _LinkExtractor()
        try:
            extractor.feed(body_html)
            extractor.close()
        except Exception:
            pass
        for item in extractor.links:
            url = item['url']
            if not is_safe_url(url):
                continue
            if url in seen_urls:
                prev = candidates[seen_urls[url]]
                if not prev['label'] and item['label']:
                    prev['label'] = item['label']
                continue
            seen_urls[url] = len(candidates)
            candidates.append(item)

    if body_text:
        for raw_url in re.findall(r'https?://[^\s<>"\'\)\]]+', body_text):
            url = raw_url.rstrip('.,;:!?')
            if not is_safe_url(url) or url in seen_urls:
                continue
            seen_urls[url] = len(candidates)
            candidates.append({
                'url': url,
                'label': '',
                'has_img': False,
                'img_alt': '',
                'style': '',
                'class': '',
                'parent_style': '',
                'parent_class': '',
            })

    scored = []
    for idx, item in enumerate(candidates):
        score = _score_action_link(item)
        if score > 0:
            label = item['label'] or 'Mở liên kết xác minh'
            if len(label) > 60:
                label = label[:57] + '...'
            scored.append((score, -idx, {'label': label, 'url': item['url']}))

    if scored:
        scored.sort(reverse=True)
        return [x[2] for x in scored[:5]]

    if not body_html and candidates:
        fallback = []
        for item in candidates:
            if not _is_noise_link(item['label'], '', False, item['url']):
                fallback.append({'label': item['label'] or 'Mở liên kết', 'url': item['url']})
            if len(fallback) >= 3:
                break
        return fallback
    return []


class _EmailHTMLSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out = []
        self.drop_depth = 0
        self.in_style = False
        self.has_html = False
        self.has_head = False
        self.base_injected = False

    def _emit_tag(self, tag, attrs):
        t = tag.lower()
        if t in DROP_VOID_TAGS:
            return
        if t in DROP_CONTENT_TAGS:
            self.drop_depth += 1
            return
        if self.drop_depth > 0:
            return
        if t == 'meta' and any(k and k.lower() == 'http-equiv' for k, _ in attrs):
            return
        if t == 'form':
            t = 'div'
        if t == 'html':
            self.has_html = True
        elif t == 'head':
            self.has_head = True
        elif t == 'style':
            self.in_style = True

        cleaned_attrs = []
        for k, v in attrs:
            if not k:
                continue
            kl = k.lower()
            if kl.startswith('on') or kl == 'srcdoc':
                continue
            if t == 'a':
                if kl in ('target', 'rel'):
                    continue
                if kl == 'href':
                    if v is None:
                        continue
                    vs = v.strip()
                    if not (vs.startswith('#') or is_safe_url(vs, allow_mailto=True)):
                        continue
                    v = vs
            elif t in ('img', 'source') and kl == 'src':
                if v is None or not is_safe_url(v, allow_data_image=True):
                    continue
            elif kl in ('action', 'formaction', 'poster', 'background'):
                if v is None or not is_safe_url(v):
                    continue
            cleaned_attrs.append((k, v))

        if t == 'a':
            cleaned_attrs.append(('target', '_blank'))
            cleaned_attrs.append(('rel', 'noopener noreferrer'))

        attr_str = ''
        for k, v in cleaned_attrs:
            if v is None:
                attr_str += f' {k}'
            else:
                attr_str += f' {k}="{html.escape(v, quote=True)}"'
        self.out.append(f'<{t}{attr_str}>')
        if t == 'head' and not self.base_injected:
            self.out.append('<base target="_blank">')
            self.base_injected = True

    def handle_starttag(self, tag, attrs):
        self._emit_tag(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        t = tag.lower()
        if t in DROP_CONTENT_TAGS or t in DROP_VOID_TAGS:
            return
        self._emit_tag(tag, attrs)

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in DROP_CONTENT_TAGS:
            if self.drop_depth > 0:
                self.drop_depth -= 1
            return
        if self.drop_depth > 0 or t in VOID_HTML_TAGS:
            return
        if t == 'form':
            t = 'div'
        if t == 'style':
            self.in_style = False
        self.out.append(f'</{t}>')

    def handle_data(self, data):
        if self.drop_depth > 0:
            return
        if self.in_style:
            safe_css = re.sub(r'javascript\s*:', 'blocked:', data, flags=re.I)
            safe_css = re.sub(r'expression\s*\(', 'blocked(', safe_css, flags=re.I)
            self.out.append(safe_css.replace('<', '&lt;'))
        else:
            self.out.append(data.replace('<', '&lt;').replace('>', '&gt;'))

    def handle_entityref(self, name):
        if self.drop_depth == 0:
            self.out.append(f'&{name};')

    def handle_charref(self, name):
        if self.drop_depth == 0:
            self.out.append(f'&#{name};')

    def handle_decl(self, decl):
        if self.drop_depth == 0:
            self.out.append(f'<!{decl}>')

    def handle_comment(self, data):
        return


def sanitize_email_html(raw_html):
    if not raw_html or not raw_html.strip():
        return ''
    parser = _EmailHTMLSanitizer()
    try:
        parser.feed(raw_html)
        parser.close()
    except Exception:
        return ''
    cleaned = ''.join(parser.out).strip()
    if not cleaned:
        return ''
    if not parser.has_html:
        return (
            '<!doctype html><html><head><meta charset="utf-8"><base target="_blank">'
            '<style>body{font-family:Arial,sans-serif;font-size:14px;color:#111;margin:12px;'
            'word-break:break-word}img{max-width:100%;height:auto}</style></head>'
            f'<body>{cleaned}</body></html>'
        )
    if not parser.base_injected:
        cleaned = re.sub(
            r'(<html\b[^>]*>)',
            r'\1<head><meta charset="utf-8"><base target="_blank"></head>',
            cleaned,
            count=1,
            flags=re.I
        )
    return cleaned


def linkify_text(text):
    if not text:
        return ''
    out = []
    last = 0
    for m in re.finditer(r'https?://[^\s<>"\'\)\]]+', text):
        start, end = m.span()
        raw_url = m.group(0)
        url = raw_url.rstrip('.,;:!?')
        trailing = raw_url[len(url):]
        out.append(html.escape(text[last:start]))
        if is_safe_url(url):
            esc_url = html.escape(url, quote=True)
            out.append(f'<a href="{esc_url}" target="_blank" rel="noopener noreferrer">{esc_url}</a>')
            out.append(html.escape(trailing))
        else:
            out.append(html.escape(raw_url))
        last = end
    out.append(html.escape(text[last:]))
    return ''.join(out)


def find_otp(text):
    m6 = re.findall(r'\b\d{6}\b', text)
    if m6:
        return m6[0]
    m = re.findall(r'\b\d{4,8}\b', text)
    return m[0] if m else None


MAILBOX_CACHE_TTL = 20
MESSAGE_CACHE_TTL = 3600
MAILBOX_CACHE = {}
MESSAGE_CACHE = {}


class CatchMailRateLimitError(Exception):
    def __init__(self, retry_after=20, detail=''):
        super().__init__(detail or f'Rate limit exceeded. Retry after {retry_after}s.')
        self.retry_after = retry_after
        self.detail = detail


class CatchMailError(Exception):
    def __init__(self, status_code=500, detail=''):
        super().__init__(detail or f'CatchMail HTTP {status_code}')
        self.status_code = status_code
        self.detail = detail


def _parse_catchmail_error(res):
    detail = ''
    try:
        payload = res.json()
        if isinstance(payload, dict):
            detail = str(payload.get('detail') or payload.get('error') or '')
    except Exception:
        detail = ''
    if not detail:
        detail = f'CatchMail HTTP {res.status_code}'
    retry_after = 20
    raw_ra = res.headers.get('Retry-After') if hasattr(res, 'headers') and res.headers else None
    if raw_ra:
        try:
            retry_after = max(1, min(60, int(float(str(raw_ra).strip()))))
        except Exception:
            retry_after = 20
    return retry_after, detail


def _set_cache(cache, key, value, max_size):
    if key not in cache and len(cache) >= max_size:
        try:
            cache.pop(next(iter(cache)))
        except StopIteration:
            pass
    cache[key] = value


def _get_cached_mailbox(email):
    entry = MAILBOX_CACHE.get(email)
    if entry and (time.time() - entry[0]) < MAILBOX_CACHE_TTL:
        return entry[1], entry[2]
    return None


def _get_cached_message(email, msg_id):
    if not email or not msg_id:
        return None
    entry = MESSAGE_CACHE.get((email, msg_id))
    if entry and (time.time() - entry[0]) < MESSAGE_CACHE_TTL:
        return entry[1]
    return None


def _process_message(msg):
    body_text, body_html = get_body_parts(msg)
    sanitized_html = sanitize_email_html(body_html) if body_html else ''
    msg['_body_text'] = body_text
    msg['_body_html'] = sanitized_html
    msg['_otp'] = find_otp(body_text)
    msg['_action_links'] = extract_action_links(body_html, body_text)
    return msg


def get_mailbox(email, force=False):
    if not force:
        cached = _get_cached_mailbox(email)
        if cached is not None:
            return cached
    res = requests.get(API_MAILBOX, params={'address': email}, timeout=10)
    if res.status_code == 429:
        retry_after, detail = _parse_catchmail_error(res)
        raise CatchMailRateLimitError(retry_after, detail)
    if not res.ok:
        _, detail = _parse_catchmail_error(res)
        raise CatchMailError(res.status_code, detail)
    data = res.json()
    if not isinstance(data, dict):
        raise CatchMailError(res.status_code, 'Phản hồi CatchMail không hợp lệ.')
    messages = data.get('messages', []) or []
    count = data.get('count', len(messages))
    _set_cache(MAILBOX_CACHE, email, (time.time(), messages, count), 100)
    return messages, count


def get_message(email, msg_id):
    cached = _get_cached_message(email, msg_id)
    if cached is not None:
        return cached
    res = requests.get(API_MESSAGE.format(msg_id), params={'mailbox': email}, timeout=10)
    if res.status_code == 429:
        retry_after, detail = _parse_catchmail_error(res)
        raise CatchMailRateLimitError(retry_after, detail)
    if not res.ok:
        _, detail = _parse_catchmail_error(res)
        raise CatchMailError(res.status_code, detail)
    msg = res.json()
    if not isinstance(msg, dict):
        raise CatchMailError(res.status_code, 'Phản hồi CatchMail không hợp lệ.')
    _process_message(msg)
    _set_cache(MESSAGE_CACHE, (email, msg_id), (time.time(), msg), 200)
    return msg


def build_inbox_data(email, fetch_remote=True):
    if not fetch_remote:
        return {
            'email': email, 'messages': [], 'count': 0,
            'selected_id': None, 'selected_message': None,
            'error': None, 'rate_limited': False, 'retry_after': 0,
            'pending_message': False, 'deferred': True,
        }
    try:
        messages, count = get_mailbox(email)
        selected_id = messages[0].get('id') if messages else None
        selected_message = _get_cached_message(email, selected_id) if selected_id else None
        return {
            'email': email, 'messages': messages, 'count': count,
            'selected_id': selected_id, 'selected_message': selected_message,
            'error': None, 'rate_limited': False, 'retry_after': 0,
            'pending_message': bool(selected_id and not selected_message),
            'deferred': False,
        }
    except CatchMailRateLimitError as e:
        return {
            'email': email, 'messages': [], 'count': 0,
            'selected_id': None, 'selected_message': None,
            'error': None, 'rate_limited': True, 'retry_after': e.retry_after,
            'pending_message': False, 'deferred': False,
        }
    except Exception as e:
        return {
            'email': email, 'messages': [], 'count': 0,
            'selected_id': None, 'selected_message': None,
            'error': str(e), 'rate_limited': False, 'retry_after': 0,
            'pending_message': False, 'deferred': False,
        }

HTML = r'''
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>CatchMail Realtime Inbox Tool</title>
<style>
*{box-sizing:border-box}body{font-family:Arial,sans-serif;max-width:1180px;margin:24px auto;padding:0 16px;background:#fafafa;color:#111}input,button{padding:10px;font-size:15px}button{cursor:pointer;border:1px solid #bbb;background:white;border-radius:5px}button:hover{background:#f2f2f2}.box{border:1px solid #ddd;border-radius:10px;padding:16px;margin:16px 0;background:white}.admin-only{border-color:#c6a700;background:#fffdf0}.error{color:#b00020;font-weight:bold}.rate-notice{background:#fff8e1;border:1px solid #ffe082;color:#7a4f01;padding:10px 12px;border-radius:6px;font-size:13px;margin:8px 0}.ok{color:green;font-weight:bold}.small{color:#666;font-size:13px}.otp{font-size:26px;font-weight:bold;color:#d00}.input-row{display:flex;gap:8px}.input-row input{flex:1}.generated-table{width:100%;border-collapse:collapse;margin-top:10px}.generated-table th,.generated-table td{border:1px solid #ddd;padding:10px}.generated-table th{background:#f1f1f1}.generated-email{font-weight:bold}.notice{border:1px solid #d8d8d8;background:white;padding:14px;border-radius:10px;margin:14px 0}.inline-inbox-section{margin-top:18px}.inbox-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;align-items:start}.mailbox-card{border:1px solid #d8d8d8;border-radius:10px;background:#fff;overflow:hidden}.mailbox-top{text-align:center;padding:16px;border-bottom:1px solid #ddd;background:#fbfbfb}.email-line{display:flex;justify-content:center;align-items:center;margin:8px 0}.email-box{border:1px solid #ccc;padding:10px;min-width:300px;font-weight:bold;background:white;overflow-wrap:anywhere}.refresh-line{display:flex;justify-content:center;gap:10px;align-items:center;margin-top:8px}.live-dot{display:inline-block;width:9px;height:9px;background:#00b894;border-radius:50%;margin-right:5px}.inbox-wrap{display:grid;grid-template-columns:38% 62%;min-height:330px}.inbox-list{border-right:1px solid #ddd;max-height:620px;overflow-y:auto}.inbox-title{padding:10px;border-bottom:1px solid #ddd;font-size:18px;background:#fff;position:sticky;top:0}.message-item{display:block;padding:10px;border-bottom:1px solid #eee;color:#111;text-decoration:none;cursor:pointer}.message-item:hover{background:#f5f5f5}.message-item.active{background:#eef5ff}.subject{font-weight:bold;font-size:15px;margin-bottom:4px}.from{color:#06c;font-size:13px;margin-bottom:4px;overflow-wrap:anywhere}.snippet{color:#555;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.message-view{padding:12px;max-height:620px;overflow-y:auto}.message-head{border-bottom:1px solid #ddd;padding-bottom:10px;margin-bottom:10px}.message-head h3{margin-top:0}.action-links-box{margin-top:10px;padding:10px;border:1px solid #b6d4fe;background:#f0f6ff;border-radius:8px}.action-links-title{font-weight:bold;font-size:13px;margin-bottom:8px;color:#084298}.action-link-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px}.action-link-row:last-child{margin-bottom:0}.action-btn{display:inline-block;padding:8px 14px;background:#1677ff;color:#fff;text-decoration:none;border-radius:6px;font-weight:bold;font-size:14px}.action-btn:hover{background:#0958d9}.copy-link-btn{padding:7px 10px;font-size:13px}.action-link-url{font-size:12px;color:#555;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;word-break:break-all}.body-header{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:10px 0 8px}.body-header h4{margin:0}.body-tabs{display:flex;gap:6px}.body-tab-btn{padding:5px 10px;font-size:12px}.body-tab-btn.active{background:#111;color:#fff;border-color:#111}.email-frame{width:100%;height:420px;border:1px solid #ddd;border-radius:6px;background:#fff;display:block}.body-box{border:1px solid #ddd;padding:10px;min-height:150px;white-space:pre-wrap;overflow-wrap:anywhere;background:#fff;font-size:13px}.body-box a{color:#06c;word-break:break-all}@media(max-width:980px){.inbox-grid{grid-template-columns:1fr}}@media(max-width:700px){.input-row{flex-direction:column}.inbox-wrap{grid-template-columns:1fr}.inbox-list{border-right:0;border-bottom:1px solid #ddd}}
</style>
</head>
<body>
<h2>🚀 CatchMail Realtime Inbox Tool</h2>
<div class="box">
<h3>🔍 Người dùng: nhập full email để xem inbox / OTP</h3>
<form method="GET" action="/inbox" class="input-row">
<input type="text" name="email" placeholder="Ví dụ: nguyenvananh1234@thanhhoa.store" value="{{ inbox_email or '' }}" required>
<button type="submit">Mở inbox</button>
</form>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
</div>
{% if inbox_email and not error %}{{ render_inbox_card(single_inbox)|safe }}{% endif %}
<div class="box admin-only">
<h3>🔐 Admin</h3>
{% if admin %}
<p class="ok">Đang đăng nhập admin.</p>
<h4>🎲 Tạo 2 email random xen kẽ domain</h4>
<p class="small">Mỗi lần tạo lấy 2 domain khác nhau trong danh sách, không trùng nhau.</p>
<form method="POST" action="/generate"><button type="submit">Tạo 2 email random</button></form>
{% if generate_error %}<p class="error">{{ generate_error }}</p>{% endif %}
{% if generated_emails %}
<div class="notice">
<h4>✅ Bảng thông báo email vừa tạo</h4>
<table class="generated-table"><thead><tr><th>#</th><th>Domain</th><th>Email</th><th>Copy</th></tr></thead><tbody>
{% for item in generated_emails %}<tr><td>{{ loop.index }}</td><td>{{ item.domain }}</td><td class="generated-email">{{ item.email }}</td><td><button onclick="copyText('{{ item.email }}')">Copy</button></td></tr>{% endfor %}
</tbody></table>
<div class="inline-inbox-section"><h4>📬 Inbox realtime tự hiện cho 2 email vừa tạo</h4><div class="inbox-grid">{% for inbox in generated_inboxes %}{{ render_inbox_card(inbox)|safe }}{% endfor %}</div></div>
</div>
{% endif %}
<hr>
<h4>➕ Domain</h4>
<p class="small">Trên Vercel, thêm/xóa domain bằng web có thể không lưu bền. Ổn định nhất là sửa domains.json trên GitHub.</p>
<p>Domain hiện có:</p>
<table class="generated-table"><thead><tr><th>#</th><th>Domain</th></tr></thead><tbody>{% for d in domains %}<tr><td>{{ loop.index }}</td><td><b>{{ d }}</b></td></tr>{% endfor %}</tbody></table>
<form method="POST" action="/logout"><button type="submit">Đăng xuất admin</button></form>
{% else %}
<p class="small">Chỉ admin mới tạo email random.</p>
<form method="POST" action="/admin-login" class="input-row"><input type="password" name="password" placeholder="Mật khẩu admin"><button type="submit">Đăng nhập admin</button></form>
{% endif %}
</div>
<p class="small">Tool chỉ đọc được email thuộc domain đã trỏ MX về CatchMail.</p>
<script>
const POLL_INTERVAL_MS=22000;
const MSG_CACHE={};
async function copyText(t,btn){try{await navigator.clipboard.writeText(t)}catch(e){const ta=document.createElement('textarea');ta.value=t;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();document.execCommand('copy');ta.remove()}if(btn){const old=btn.dataset.origLabel||btn.textContent;btn.dataset.origLabel=old;btn.textContent='Đã copy!';clearTimeout(btn._copyTimer);btn._copyTimer=setTimeout(()=>{btn.textContent=old},1500)}}
function esc(t){if(t===null||t===undefined)return '';return String(t).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#039;')}
function linkifyText(t){if(!t)return '';const s=String(t);const re=/https?:\/\/[^\s<>"'\)\]]+/g;let out='',last=0,m;while((m=re.exec(s))!==null){const raw=m[0];const url=raw.replace(/[.,;:!?]+$/,'');const trail=raw.slice(url.length);out+=esc(s.slice(last,m.index));const eu=esc(url);out+=`<a href="${eu}" target="_blank" rel="noopener noreferrer">${eu}</a>${esc(trail)}`;last=m.index+raw.length}out+=esc(s.slice(last));return out}
function toggleBodyMode(btn,mode){const view=btn.closest('.message-view');if(!view)return;const frame=view.querySelector('.email-frame');const box=view.querySelector('.body-box');view.querySelectorAll('.body-tab-btn').forEach(b=>b.classList.toggle('active',b.dataset.mode===mode));if(frame)frame.style.display=mode==='html'?'block':'none';if(box)box.style.display=mode==='text'?'block':'none'}
async function fetchResJson(url){const r=await fetch(url,{cache:'no-store'});let data={};try{data=await r.json()}catch(e){}return {status:r.status,ok:r.ok,data}}
function itemHtml(msg,activeId){const a=msg.id===activeId?'active':'';return `<div class="message-item ${a}" data-message-id="${esc(msg.id)}"><div class="subject">${esc(msg.subject||'(No subject)')}</div><div class="from">${esc(msg.from||'')}</div><div class="snippet">${esc(msg.date||'')} · Size: ${esc(msg.size||'')}</div></div>`}
function emptyView(){return `<h3>Chưa có mail</h3><p>Email này chưa nhận được mail nào.</p>`}
function setPollStatus(card,text,isError=false){const el=card.querySelector('.poll-status');if(!el)return;el.textContent=text||'';el.style.color=isError?'#b00020':'#666'}
function clearCardPoll(card){if(card._pollTimer){clearTimeout(card._pollTimer);card._pollTimer=null}if(card._pollCountdown){clearInterval(card._pollCountdown);card._pollCountdown=null}}
function schedulePoll(card,delayMs=POLL_INTERVAL_MS,prefix='Tự cập nhật sau'){clearCardPoll(card);let secs=Math.max(1,Math.ceil(delayMs/1000));setPollStatus(card,`${prefix} ${secs}s`);card._pollCountdown=setInterval(()=>{secs-=1;if(secs<=0){clearInterval(card._pollCountdown);card._pollCountdown=null;return}setPollStatus(card,`${prefix} ${secs}s`)},1000);card._pollTimer=setTimeout(()=>refreshCard(card,true,false),delayMs)}
function viewHtml(msg){if(!msg)return emptyView();let otp='';if(msg.otp){otp=`<p>OTP:</p><p class="otp">${esc(msg.otp)}</p><button type="button" data-copy="${esc(msg.otp)}" onclick="copyText(this.dataset.copy,this)">Copy OTP</button>`}let linksHtml='';if(msg.links&&msg.links.length){const rows=msg.links.map(l=>`<div class="action-link-row"><a class="action-btn" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.label||'Mở liên kết')} ↗</a><button type="button" class="copy-link-btn" data-copy="${esc(l.url)}" onclick="copyText(this.dataset.copy,this)">Copy link</button><span class="action-link-url" title="${esc(l.url)}">${esc(l.url)}</span></div>`).join('');linksHtml=`<div class="action-links-box"><div class="action-links-title">🔗 Nút / Link xác minh phát hiện được</div>${rows}</div>`}let bodySection='';if(msg.body_html){bodySection=`<div class="body-header"><h4>Nội dung mail</h4><div class="body-tabs"><button type="button" class="body-tab-btn active" data-mode="html" onclick="toggleBodyMode(this,'html')">HTML (có nút)</button><button type="button" class="body-tab-btn" data-mode="text" onclick="toggleBodyMode(this,'text')">Text thuần</button></div></div><iframe class="email-frame" sandbox="allow-popups allow-popups-to-escape-sandbox" referrerpolicy="no-referrer" srcdoc="${esc(msg.body_html)}"></iframe><div class="body-box" style="display:none">${linkifyText(msg.body||'')}</div>`}else{bodySection=`<div class="body-header"><h4>Nội dung mail</h4></div><div class="body-box">${linkifyText(msg.body||'')}</div>`}return `<div class="message-head"><h3>${esc(msg.subject||'(No subject)')}</h3><p><b>From:</b> ${esc(msg.from||'')}</p><p><b>Date:</b> ${esc(msg.date||'')}</p>${otp}${linksHtml}</div>${bodySection}`}
async function loadMessage(card,msgId){const email=card.dataset.email;const view=card.querySelector('.message-view');if(card._msgRetryTimer){clearTimeout(card._msgRetryTimer);card._msgRetryTimer=null}if(card._msgCountdown){clearInterval(card._msgCountdown);card._msgCountdown=null}card.dataset.selectedId=msgId;card.querySelectorAll('.message-item').forEach(i=>i.classList.toggle('active',i.dataset.messageId===msgId));const cacheKey=email+'::'+msgId;if(MSG_CACHE[cacheKey]){card.dataset.hasBody='1';view.innerHTML=viewHtml(MSG_CACHE[cacheKey]);schedulePoll(card,POLL_INTERVAL_MS);return}card.dataset.hasBody='0';view.innerHTML='<p>Đang tải nội dung mail...</p>';try{const {data}=await fetchResJson(`/api/message?email=${encodeURIComponent(email)}&id=${encodeURIComponent(msgId)}`);if(!data||!data.ok){if(data&&data.rate_limited){const waitSec=Math.max(1,Number(data.retry_after)||20);view.innerHTML=`<div class="rate-notice">⏳ CatchMail giới hạn 1 lượt/20s — tự tải nội dung mail sau <b class="msg-retry-sec">${waitSec}</b>s... <button type="button" data-msg-id="${esc(msgId)}" onclick="loadMessage(this.closest('.mailbox-card'),this.dataset.msgId)">Thử lại ngay</button></div>`;schedulePoll(card,(waitSec+23)*1000,'Tự cập nhật inbox sau');let left=waitSec;card._msgCountdown=setInterval(()=>{left-=1;const sp=view.querySelector('.msg-retry-sec');if(sp)sp.textContent=String(Math.max(0,left));if(left<=0){clearInterval(card._msgCountdown);card._msgCountdown=null}},1000);card._msgRetryTimer=setTimeout(()=>{if(card.dataset.selectedId===msgId)loadMessage(card,msgId)},(waitSec+1)*1000);return}view.innerHTML=`<p class="error">${esc((data&&data.error)||'Lỗi tải mail')}</p><button type="button" data-msg-id="${esc(msgId)}" onclick="loadMessage(this.closest('.mailbox-card'),this.dataset.msgId)">Thử lại</button>`;schedulePoll(card,POLL_INTERVAL_MS);return}MSG_CACHE[cacheKey]=data.message;card.dataset.hasBody='1';view.innerHTML=viewHtml(data.message);schedulePoll(card,POLL_INTERVAL_MS)}catch(e){view.innerHTML=`<p class="error">Lỗi tải mail: ${esc(e)}</p>`;schedulePoll(card,POLL_INTERVAL_MS,'Tự thử lại sau')}}
async function refreshCard(card,keepSelected=true,manual=false){clearCardPoll(card);const email=card.dataset.email;const list=card.querySelector('.message-list-body');const count=card.querySelector('.message-count');if(manual)setPollStatus(card,'Đang làm mới...');try{const {data}=await fetchResJson(`/api/mailbox?email=${encodeURIComponent(email)}${manual?'&force=1':''}`);if(!data||!data.ok){if(data&&data.rate_limited){const waitSec=Math.max(1,Number(data.retry_after)||20);if(card.dataset.hasList!=='1'){list.innerHTML=`<div style="padding:14px" class="rate-notice">⏳ CatchMail giới hạn tốc độ, tự tải lại sau ${waitSec}s...</div>`}schedulePoll(card,(waitSec+1)*1000,'⏳ Giới hạn tốc độ, thử lại sau');return}setPollStatus(card,(data&&data.error)||'Lỗi tải inbox',true);schedulePoll(card,POLL_INTERVAL_MS,'Tự thử lại sau');return}card.dataset.hasList='1';count.textContent=data.count;if(!data.messages.length){list.innerHTML='<div style="padding:14px">❌ Chưa có mail nào.</div>';card.dataset.selectedId='';card.dataset.hasBody='0';card.querySelector('.message-view').innerHTML=emptyView();schedulePoll(card,POLL_INTERVAL_MS);return}const ids=data.messages.map(m=>m.id);let selected=(keepSelected&&ids.includes(card.dataset.selectedId))?card.dataset.selectedId:data.messages[0].id;list.innerHTML=data.messages.map(m=>itemHtml(m,selected)).join('');list.querySelectorAll('.message-item').forEach(i=>i.addEventListener('click',()=>loadMessage(card,i.dataset.messageId)));if(card.dataset.selectedId!==selected||card.dataset.hasBody!=='1'||manual){await loadMessage(card,selected)}else{schedulePoll(card,POLL_INTERVAL_MS)}}catch(e){setPollStatus(card,`Lỗi mạng: ${e}`,true);schedulePoll(card,POLL_INTERVAL_MS,'Lỗi mạng, thử lại sau')}}
function setupRealtime(){const cards=Array.from(document.querySelectorAll('.mailbox-card[data-email]'));cards.forEach((card,idx)=>{card.querySelectorAll('.message-item').forEach(i=>i.addEventListener('click',()=>loadMessage(card,i.dataset.messageId)));const retryAfter=Number(card.dataset.retryAfter)||0;if(card.dataset.deferred==='1'){const delay=idx===0?0:idx*POLL_INTERVAL_MS;if(delay===0)refreshCard(card,true,false);else schedulePoll(card,delay,'Chờ tải inbox sau')}else if(retryAfter>0){schedulePoll(card,(retryAfter+1)*1000,'⏳ Giới hạn tốc độ, thử lại sau')}else if(card.dataset.selectedId&&card.dataset.hasBody!=='1'){loadMessage(card,card.dataset.selectedId)}else{schedulePoll(card,POLL_INTERVAL_MS)}})}
document.addEventListener('DOMContentLoaded',setupRealtime);
</script>
</body>
</html>
'''

INBOX_CARD = r'''
<div class="mailbox-card" data-email="{{ inbox.email }}" data-selected-id="{{ inbox.selected_id or '' }}" data-has-body="{{ '1' if inbox.selected_message else '0' }}" data-has-list="{{ '1' if inbox.messages else '0' }}" data-deferred="{{ '1' if inbox.deferred else '0' }}" data-retry-after="{{ inbox.retry_after or 0 }}">
<div class="mailbox-top">
<div class="small">Your temporary email address</div>
<div class="email-line"><div class="email-box">{{ inbox.email }}</div><button onclick="copyText('{{ inbox.email }}', this)">📋 Copy</button></div>
<div class="refresh-line"><span class="small"><span class="live-dot"></span>Tự cập nhật mỗi 22 giây</span><span class="poll-status small"></span><button type="button" onclick="refreshCard(this.closest('.mailbox-card'), false, true)">⟳ Refresh ngay</button></div>
{% if inbox.rate_limited %}<p class="rate-notice">⏳ CatchMail giới hạn tốc độ (1 lượt/20s), tự tải lại sau {{ inbox.retry_after }}s...</p>{% endif %}
{% if inbox.error %}<p class="error">Lỗi: {{ inbox.error }}</p>{% endif %}
</div>
<div class="inbox-wrap">
<div class="inbox-list"><div class="inbox-title">Inbox <span class="small">(<span class="message-count">{{ inbox.count }}</span>)</span></div><div class="message-list-body">
{% if inbox.rate_limited %}<div style="padding:14px" class="rate-notice">⏳ Đang chờ tải lại danh sách mail...</div>{% elif inbox.deferred %}<div style="padding:14px" class="small">⏳ Đang chờ tải inbox...</div>{% elif not inbox.messages %}<div style="padding:14px">❌ Chưa có mail nào.</div>{% endif %}
{% for m in inbox.messages %}<div class="message-item {% if inbox.selected_id == m.id %}active{% endif %}" data-message-id="{{ m.id }}"><div class="subject">{{ m.subject or '(No subject)' }}</div><div class="from">{{ m.from or '' }}</div><div class="snippet">{{ m.date or '' }} · Size: {{ m.size or '' }}</div></div>{% endfor %}
</div></div>
<div class="message-view">
{% if inbox.selected_message %}<div class="message-head"><h3>{{ inbox.selected_message.subject or '(No subject)' }}</h3><p><b>From:</b> {{ inbox.selected_message.from or '' }}</p><p><b>Date:</b> {{ inbox.selected_message.date or '' }}</p>{% if inbox.selected_message._otp %}<p>OTP:</p><p class="otp">{{ inbox.selected_message._otp }}</p><button type="button" data-copy="{{ inbox.selected_message._otp }}" onclick="copyText(this.dataset.copy,this)">Copy OTP</button>{% endif %}{% if inbox.selected_message._action_links %}<div class="action-links-box"><div class="action-links-title">🔗 Nút / Link xác minh phát hiện được</div>{% for l in inbox.selected_message._action_links %}<div class="action-link-row"><a class="action-btn" href="{{ l.url }}" target="_blank" rel="noopener noreferrer">{{ l.label }} ↗</a><button type="button" class="copy-link-btn" data-copy="{{ l.url }}" onclick="copyText(this.dataset.copy,this)">Copy link</button><span class="action-link-url" title="{{ l.url }}">{{ l.url }}</span></div>{% endfor %}</div>{% endif %}</div>{% if inbox.selected_message._body_html %}<div class="body-header"><h4>Nội dung mail mới nhất</h4><div class="body-tabs"><button type="button" class="body-tab-btn active" data-mode="html" onclick="toggleBodyMode(this,'html')">HTML (có nút)</button><button type="button" class="body-tab-btn" data-mode="text" onclick="toggleBodyMode(this,'text')">Text thuần</button></div></div><iframe class="email-frame" sandbox="allow-popups allow-popups-to-escape-sandbox" referrerpolicy="no-referrer" srcdoc="{{ inbox.selected_message._body_html }}"></iframe><div class="body-box" style="display:none">{{ linkify_text(inbox.selected_message._body_text)|safe }}</div>{% else %}<div class="body-header"><h4>Nội dung mail mới nhất</h4></div><div class="body-box">{{ linkify_text(inbox.selected_message._body_text)|safe }}</div>{% endif %}{% elif inbox.pending_message %}<div class="rate-notice">⏳ Đang tải nội dung mail mới nhất...</div>{% elif inbox.rate_limited %}<div class="rate-notice">⏳ CatchMail giới hạn tốc độ, sẽ tự tải lại sau {{ inbox.retry_after }}s...</div>{% else %}<h3>Chưa có mail</h3><p>Email này chưa nhận được mail nào.</p>{% endif %}
</div>
</div>
</div>
'''

def render_inbox_card(inbox):
    return render_template_string(INBOX_CARD, inbox=inbox)
app.jinja_env.globals.update(render_inbox_card=render_inbox_card, linkify_text=linkify_text)

def render(**kwargs):
    generated_emails = session.get('generated_emails')
    generated_inboxes = [build_inbox_data(i['email'], fetch_remote=False) for i in generated_emails] if generated_emails else []
    defaults = dict(domains=load_domains(), generated_emails=generated_emails, generated_inboxes=generated_inboxes, generate_error=None, error=None, admin=session.get('admin', False), inbox_email=None, single_inbox=None)
    defaults.update(kwargs)
    return render_template_string(HTML, **defaults)

@app.route('/')
def home():
    return render()

@app.route('/inbox')
def inbox():
    email = request.args.get('email','').strip().lower()
    if not email or '@' not in email:
        return render(error='Email sai. Phải nhập đủ dạng name@domain.com', inbox_email=email)
    if not is_allowed_domain(email):
        return render(error='Domain này chưa được admin cho phép.', inbox_email=email)
    return render(inbox_email=email, single_inbox=build_inbox_data(email))

@app.route('/generate', methods=['POST'])
def generate():
    if not session.get('admin'):
        return redirect(url_for('home'))
    generated_emails, generate_error = generate_two_cross_domain()
    if generate_error:
        return render(generate_error=generate_error)
    session['generated_emails'] = generated_emails
    return redirect(url_for('home'))

@app.route('/admin-login', methods=['POST'])
def admin_login():
    if request.form.get('password','') == ADMIN_PASSWORD:
        session['admin'] = True
    return redirect(url_for('home'))

@app.route('/logout', methods=['POST'])
def logout():
    session.pop('admin', None)
    return redirect(url_for('home'))

@app.route('/api/mailbox')
def api_mailbox():
    email = request.args.get('email','').strip().lower()
    if not email or '@' not in email:
        return jsonify({'ok': False, 'error': 'Email sai.'}), 400
    if not is_allowed_domain(email):
        return jsonify({'ok': False, 'error': 'Domain chưa được admin cho phép.'}), 403
    force = request.args.get('force') == '1'
    try:
        messages, count = get_mailbox(email, force=force)
        safe = [{'id':m.get('id',''), 'mailbox':m.get('mailbox',''), 'from':m.get('from',''), 'subject':m.get('subject',''), 'date':m.get('date',''), 'size':m.get('size','')} for m in messages]
        return jsonify({'ok': True, 'email': email, 'count': count, 'messages': safe})
    except CatchMailRateLimitError as e:
        return jsonify({'ok': False, 'rate_limited': True, 'retry_after': e.retry_after, 'error': f'CatchMail giới hạn 1 lượt/20s. Tự thử lại sau {e.retry_after}s.'}), 429
    except CatchMailError as e:
        return jsonify({'ok': False, 'error': e.detail}), 502
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

@app.route('/api/message')
def api_message():
    email = request.args.get('email','').strip().lower()
    msg_id = request.args.get('id','').strip()
    if not email or '@' not in email:
        return jsonify({'ok': False, 'error': 'Email sai.'}), 400
    if not msg_id:
        return jsonify({'ok': False, 'error': 'Thiếu message id.'}), 400
    if not is_allowed_domain(email):
        return jsonify({'ok': False, 'error': 'Domain chưa được admin cho phép.'}), 403
    try:
        msg = get_message(email, msg_id)
        return jsonify({'ok': True, 'message': {
            'id': msg.get('id', msg_id),
            'from': msg.get('from', ''),
            'subject': msg.get('subject', ''),
            'date': msg.get('date', ''),
            'body': msg.get('_body_text', ''),
            'body_html': msg.get('_body_html', ''),
            'otp': msg.get('_otp'),
            'links': msg.get('_action_links', []),
        }})
    except CatchMailRateLimitError as e:
        return jsonify({'ok': False, 'rate_limited': True, 'retry_after': e.retry_after, 'error': f'CatchMail giới hạn 1 lượt/20s. Tự tải mail sau {e.retry_after}s.'}), 429
    except CatchMailError as e:
        return jsonify({'ok': False, 'error': e.detail}), 502
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
