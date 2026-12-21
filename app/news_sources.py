"""Read public HTTPS articles without cookies; connect only to validated public IPs."""
from concurrent.futures import ThreadPoolExecutor
import http.client
from html.parser import HTMLParser
import ipaddress
import re
import socket
import ssl
from urllib.parse import urljoin, urlsplit, urldefrag


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphs = []
        self.parts = []
        self.field = None
        self.title = ''
        self.published = ''
        self.publisher = ''
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','nav','footer','aside'):
            self.skip += 1
        if self.skip:
            return
        attrs = dict(attrs)
        if tag == 'meta':
            key = attrs.get('property') or attrs.get('name')
            if key in ('article:published_time','datePublished'):
                self.published = (attrs.get('content') or '')[:40]
            elif key in ('og:site_name','publisher'):
                self.publisher = (attrs.get('content') or '')[:100]
        if tag in ('p','title'):
            self.parts = []
            self.field = tag

    def handle_data(self, data):
        if self.field and not self.skip:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in ('script','style','nav','footer','aside'):
            self.skip = max(0,self.skip-1)
        if tag == self.field:
            value = ''.join(self.parts).strip()
            if tag == 'title':
                self.title = value
            elif value:
                self.paragraphs.append(value)
            self.field = None


def fetch(url):
    for _ in range(4):
        parts = urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.port not in (None,443):
            raise ValueError('只读取公开 HTTPS 文章。')
        host = parts.hostname.encode('idna').decode('ascii')
        addresses = [a[4][0] for a in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)]
        if not addresses or not all(ipaddress.ip_address(ip).is_global and not ipaddress.ip_address(ip).is_multicast for ip in addresses):
            raise ValueError('来源地址不属于公共网络。')
        conn = http.client.HTTPSConnection(host,timeout=6,context=ssl.create_default_context())
        with socket.create_connection((addresses[0],443),timeout=6) as sock:
            conn.sock = conn._context.wrap_socket(sock,server_hostname=host)
            try:
                conn.request('GET',(parts.path or '/')+('?' + parts.query if parts.query else ''),
                             headers={'User-Agent':'ES2-NewsReader/1.0','Accept':'text/html','Accept-Encoding':'identity'})
                res = conn.getresponse()
                if res.status in (301,302,303,307,308) and res.getheader('Location'):
                    url = urljoin(url,res.getheader('Location'))
                    continue
                if res.status != 200 or res.headers.get_content_type() != 'text/html':
                    raise ValueError('没有可读取的 HTML 正文。')
                body = res.read(1_000_001)
                if len(body)>1_000_000:
                    raise ValueError('来源网页超过读取上限。')
                charset = res.headers.get_content_charset()
                if not charset:
                    match = re.search(br'charset\s*=\s*["\']?([\w-]+)',body[:4096],re.I)
                    charset = match[1].decode('ascii') if match else 'utf-8'
                parser = ArticleParser()
                parser.feed(body.decode(charset))
                paragraph = '\n'.join(parser.paragraphs).strip()
                if len(paragraph)<12:
                    raise ValueError('网页没有可核对的正文段落。')
                return dict(title=parser.title or host,excerpt=paragraph[:10000],url=url,
                            published_at=parser.published,publisher=parser.publisher,
                            provenance='public_article',authority=.5)
            finally:
                conn.close()
    raise ValueError('来源重定向次数过多。')


def read_links(links):
    # Interleave providers so one long list cannot crowd out the other models.
    by_model = {}
    for link in links:
        url = link.get('url','')
        if isinstance(url,str) and url.startswith('https://'):
            by_model.setdefault(link.get('model_name',''),[]).append(urldefrag(url).url)
    selected = []
    for i in range(max((len(v) for v in by_model.values()),default=0)):
        for urls in by_model.values():
            if i<len(urls) and urls[i] not in selected:
                selected.append(urls[i])
                if len(selected)==6:
                    break
        if len(selected)==6:
            break
    def read(url):
        try:
            return fetch(url)
        except (OSError,ValueError,LookupError,http.client.HTTPException):
            return None
    with ThreadPoolExecutor(max_workers=3) as pool:
        return [result for result in pool.map(read,selected) if result]
