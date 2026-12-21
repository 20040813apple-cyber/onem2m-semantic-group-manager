"""Small HTTP client for the course OM2M installation (no dependencies)."""
import json
import os
import uuid
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

AE, CNT, CIN, GRP, SUB, SMD = 2, 3, 4, 9, 23, 24


@dataclass
class Response:
    http: int
    rsc: str
    data: object

    def require(self, *codes):
        if self.rsc not in codes or not 200 <= self.http < 300:
            raise RuntimeError(f"HTTP {self.http}, RSC {self.rsc}: {self.data}")
        return self.data


class OM2MClient:
    def __init__(self, base=None, origin=None, timeout=10):
        self.base = (base or os.environ.get('OM2M_BASE', 'http://localhost:8080/~/in-cse/in-name')).rstrip('/')
        self.origin = origin or os.environ.get('OM2M_ORIGIN', 'admin:admin')
        self.timeout = timeout
        self.cse_path = '/' + self.base.split('/~/', 1)[-1].strip('/')

    def member(self, relative):
        return self.cse_path + '/' + relative.strip('/')

    def request(self, method, path='', ty=None, body=None):
        url = self.base + ('/' + path.lstrip('/') if path and not path.startswith('?') else path)
        headers = {'X-M2M-Origin': self.origin, 'X-M2M-RI': uuid.uuid4().hex,
                   'Accept': 'application/json'}
        data = None
        if body is not None:
            headers['Content-Type'] = 'application/json' + (f';ty={ty}' if ty else '')
            data = json.dumps(body, ensure_ascii=False).encode()
        req = Request(url, data=data, headers=headers, method=method)
        try:
            resp = urlopen(req, timeout=self.timeout)
        except HTTPError as exc:
            resp = exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(f'Cannot reach OM2M at {url}: {exc}') from exc
        with resp:
            raw = resp.read().decode('utf-8', errors='replace')
            try:
                parsed = json.loads(raw) if raw else None
            except ValueError:
                parsed = raw
            return Response(resp.code, resp.headers.get('X-M2M-RSC', ''), parsed)

    def create(self, path, ty, body):
        return self.request('POST', path, ty, body)

    def get(self, path=''):
        return self.request('GET', path)

    def update(self, path, body):
        return self.request('PUT', path, body=body)

    def delete(self, path):
        return self.request('DELETE', path)

    def remove_if_present(self, path):
        r = self.delete(path)
        if r.rsc != '4004':
            r.require('2002')

    def latest(self, container):
        return self.get(container + '/la')


def cin(value):
    return {'m2m:cin': {'cnf': 'application/json:0',
                        'con': json.dumps(value, ensure_ascii=False)}}


def content(rep):
    """Decode a contentInstance's JSON string (or JSON object)."""
    data = rep.get('m2m:cin', rep)
    value = data['con']
    return json.loads(value) if isinstance(value, str) else value
