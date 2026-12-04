import collections
import socket
import time
from .legacy_clock import escape, parse_rows, QueryError


class Query:
    """Only the worker thread owns this socket. Notifications are queued, never discarded."""
    def __init__(self, port=10011, pace=0.4):
        self.socket = socket.create_connection(('127.0.0.1', int(port)), timeout=12)
        self.file = self.socket.makefile('rb')
        self.last = 0
        self.pace = pace
        self.events = collections.deque(maxlen=2000)
        self.entry_notifications = collections.deque(maxlen=2000)

    def execute(self, verb, *flags, **params):
        time.sleep(max(0, self.pace - (time.monotonic() - self.last)))
        line = ' '.join([verb] + list(flags) + [f'{k}={escape(v)}' for k, v in params.items()])
        self.socket.sendall((line + '\n').encode('utf-8'))
        self.last = time.monotonic()
        result = []
        while True:
            raw = self.file.readline(1048577)
            if not raw or len(raw) > 1048576:
                raise ConnectionError('Query bağlantısı kesildi veya yanıt sınırı aşıldı.')
            line = raw.decode('utf-8').strip('\r\n')
            if not line or line == 'TS3' or line.startswith('Welcome '):
                continue
            if line.startswith('notify'):
                event, _, payload = line.partition(' ')
                rows = parse_rows(payload)
                self.events.append((event, rows))
                if event in ('notifycliententerview', 'notifyclientleftview') and hasattr(self, 'entry_notifications'):
                    self.entry_notifications.extend((event, row) for row in rows)
            elif line.startswith('error '):
                status = parse_rows(line[6:])[0]
                if status.get('id') != '0':
                    raise QueryError(verb, status)
                return result
            else:
                result.extend(parse_rows(line))

    def login(self, username, password):
        self.execute('login', client_login_name=username, client_login_password=password)

    def close(self):
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.file.close()
        self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
