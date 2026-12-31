import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class NotificationServer:
    """Reply to subscription verification immediately; queue actual events."""
    def __init__(self, host='0.0.0.0', port=9090):
        self.events = queue.Queue()
        self.received = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 1024 * 1024:
                        raise ValueError('invalid length')
                    raw = json.loads(self.rfile.read(length))
                    if not isinstance(raw, dict):
                        raise ValueError('invalid notification')
                except (ValueError, UnicodeError):
                    self.send_error(400)
                    return
                outer.received.append((self.path, raw))
                signal = raw.get('m2m:sgn', raw)
                if not isinstance(signal, dict):
                    self.send_error(400)
                    return
                # sud=true announces that the subscribed resource (e.g. an AE) was deleted: a real event.
                if not (signal.get('vrq') or signal.get('m2m:vrq')):
                    outer.events.put((self.path, signal))
                self.send_response(200)
                self.send_header('X-M2M-RSC', '2000')
                self.send_header('X-M2M-RI', self.headers.get('X-M2M-RI', ''))
                self.send_header('Content-Length', '0')
                self.end_headers()

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()


def notification_content(signal):
    event = signal.get('nev', signal.get('m2m:nev', {}))
    rep = event.get('rep', event.get('m2m:rep', {}))
    if isinstance(rep, dict) and 'm2m:cin' in rep:
        return rep
    if isinstance(rep, dict) and 'con' in rep:
        return {'m2m:cin': rep}
    return None
