#!/usr/bin/env python3
"""Four-channel TS3 clock. Python 3.9+, standard library only."""

import argparse
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import sys
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


FONT = {
    "0": ["01110", "11011", "11011", "11011", "11011", "11011", "11011", "01110"],
    "1": ["00110", "01110", "00110", "00110", "00110", "00110", "00110", "11111"],
    "2": ["11110", "00011", "00011", "01110", "11000", "11000", "11000", "11111"],
    "3": ["11110", "00011", "00011", "01110", "00011", "00011", "00011", "11110"],
    "4": ["11011", "11011", "11011", "11111", "00011", "00011", "00011", "00011"],
    "5": ["11111", "11000", "11000", "11110", "00011", "00011", "00011", "11110"],
    "6": ["01110", "11000", "11000", "11110", "11011", "11011", "11011", "01110"],
    "7": ["11111", "00011", "00110", "00110", "01100", "01100", "11000", "11000"],
    "8": ["01110", "11011", "11011", "01110", "11011", "11011", "11011", "01110"],
    "9": ["01110", "11011", "11011", "01111", "00011", "00011", "00011", "01110"],
    ":": ["00", "00", "11", "11", "00", "11", "11", "00"],
}
# Use only Block Elements: NBSP is narrower than these glyphs in TS3's UI fonts.
BLOCKS = {"00": "░", "01": "▄", "10": "▀", "11": "█"}
WEEKDAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
ROLES = ["clock1", "clock2", "clock3", "clock4", "date", "online"]
ESCAPES = {"\\": "\\\\", "/": "\\/", " ": "\\s", "|": "\\p", "\n": "\\n", "\r": "\\r",
           "\t": "\\t", "\a": "\\a", "\b": "\\b", "\f": "\\f", "\v": "\\v"}
UNESCAPES = {value[1:]: key for key, value in ESCAPES.items()}


class FatalError(Exception):
    pass


class QueryError(Exception):
    def __init__(self, verb, reply):
        self.code = int(reply.get("id", -1))
        self.permission = reply.get("failed_permid", "")
        detail = f"; izin numarası={self.permission}" if self.permission else ""
        super().__init__(f"{verb}: {self.code} {reply.get('msg', 'Query hatası')}{detail}")


def escape(value):
    return "".join(ESCAPES.get(char, char) for char in str(value))


def unescape(value):
    return re.sub(r"\\(.)", lambda match: UNESCAPES.get(match[1], "\\" + match[1]), value)


def parse_rows(line):
    return [dict((key, unescape(value)) for key, sep, value in
                 (part.partition("=") for part in row.split(" ")) if key and sep)
            for row in line.split("|") if row]


class Query:
    def __init__(self, port=10011, pace=0.4):
        self.socket = socket.create_connection(("127.0.0.1", int(port)), timeout=15)
        self.file = self.socket.makefile("rb")
        self.pace = pace
        self.last_command = 0.0

    def execute(self, verb, *flags, **params):
        time.sleep(max(0, self.pace - (time.monotonic() - self.last_command)))
        command = " ".join([verb] + list(flags) + [f"{key}={escape(value)}" for key, value in params.items()])
        self.socket.sendall((command + "\n").encode("utf-8"))
        self.last_command = time.monotonic()
        rows = []
        while True:
            raw = self.file.readline(1048577)
            if not raw:
                raise ConnectionError("TeamSpeak bağlantısı kapandı.")
            if len(raw) > 1048576:
                raise ConnectionError("Beklenenden büyük Query yanıtı.")
            # TS3 commonly terminates lines with LF+CR, leaving CR at the next read's start.
            line = raw.decode("utf-8").strip("\r\n")
            if not line or line == "TS3" or line.startswith(("Welcome ", "notify")):
                continue
            if line.startswith("error "):
                reply = parse_rows(line[6:])[0]
                if int(reply.get("id", -1)) != 0:
                    raise QueryError(verb, reply)
                return rows
            rows.extend(parse_rows(line))

    def login(self, username, password):
        self.execute("login", client_login_name=username, client_login_password=password)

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


def clock_rows(value):
    pixels = ["0".join(FONT[char][row] for char in value) for row in range(8)]
    return ["".join(BLOCKS[pixels[row * 2][col] + pixels[row * 2 + 1][col]]
                    for col in range(len(pixels[0]))) for row in range(4)]


def channel_names(config, now, count):
    titles = clock_rows(now.strftime("%H:%M")) + [
        f"Tarih: {now:%d.%m.%Y} {WEEKDAYS[now.weekday()]}",
        f"Çevrimiçi: {count} kişi",
    ]
    names = [prefix + title for prefix, title in zip(config["prefixes"], titles)]
    if len(names) != 6 or any(len(name.encode("utf-16-le")) // 2 > 40 for name in names):
        raise FatalError("Kanal adı TS3'ün 40 karakter sınırını aşıyor.")
    return names


def human_count(clients, excluded):
    return sum(client.get("client_type") == "0" and client.get("client_unique_identifier") not in excluded
               for client in clients)


def marker(config, role):
    return f"TS3SAATBOT:{config['deployment']}:{role}"


def read_channels(query):
    return {int(row["cid"]): row for row in query.execute("channellist", "-topic", "-flags")}


def verify_channel(config, role, channel):
    if channel is None:
        raise FatalError(f"{role} kanalı bulunamadı. Kurulumu tekrar çalıştırarak onarabilirsin.")
    if (channel.get("channel_topic") != marker(config, role) or channel.get("pid", channel.get("cpid")) != "0"
            or channel.get("channel_flag_permanent") != "1"):
        raise FatalError(f"{role} kanalının sahiplik bilgisi veya konumu değişmiş. Güvenli biçimde durduruldu.")


def save_config(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)


def load_config(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise FatalError("Ayar dosyası okunamadı. Önce kur.sh ile kurulumu tamamla.") from error
    if value.get("schema") != 1:
        raise FatalError("Ayar dosyasının sürümü desteklenmiyor.")
    return value


def select_server(query, config):
    query.execute("use", port=config["voice_port"])
    info = query.execute("serverinfo")[0]
    uid = info["virtualserver_unique_identifier"]
    if config.get("server_uid") and uid != config["server_uid"]:
        raise FatalError("Bağlanılan sunucunun kimliği kurulumdakinden farklı. Hiçbir kanal değiştirilmedi.")
    return info


def choose_prefixes(channels):
    used = set()
    for channel in channels.values():
        match = re.match(r"^\[[clr*]?spacer(\d+)\]", channel.get("channel_name", ""))
        if match:
            used.add(int(match[1]))
    for start in range(100, 994):
        if not any(number in used for number in range(start, start + 6)):
            return [f"[cspacer{number}]" for number in range(start, start + 6)]
    raise FatalError("Saat için boş spacer numarası bulunamadı.")


def provision(query, config, save):
    """Resumeable setup; never edits existing unrelated channels or groups."""
    info = select_server(query, config)
    for permission in ("b_serverinstance_modify_querygroup", "b_client_create_modify_serverquery_login"):
        own_permission = query.execute("permget", permsid=permission)
        if not own_permission or int(own_permission[0].get("permvalue", "0")) < 1:
            raise FatalError("Kurulum hesabı bu işlem için yetkili değil. Gerçek yönetici Query hesabını kullan.")
    config.update(server_uid=info["virtualserver_unique_identifier"],
                  server_name=info["virtualserver_name"], server_id=int(info["virtualserver_id"]))
    channels = read_channels(query)
    if not config.get("prefixes"):
        config["prefixes"] = choose_prefixes(channels)
    config.setdefault("channels", {})
    save(config)

    predecessor = 0
    for index, role in enumerate(ROLES):
        cid = config["channels"].get(role)
        current = channels.get(cid)
        if current is None:
            matches = [row for row in channels.values() if row.get("channel_topic") == marker(config, role)]
            if len(matches) > 1:
                raise FatalError("Aynı bot kimliğini taşıyan birden fazla kanal var; kurulum durdu.")
            if matches:
                current = matches[0]
                cid = int(current["cid"])
                config["channels"][role] = cid
                save(config)
        if current is not None:
            verify_channel(config, role, current)
        else:
            reply = query.execute(
                "channelcreate", channel_name=config["prefixes"][index] + f"Hazırlanıyor {index + 1}",
                channel_topic=marker(config, role),
                channel_description="TS3 Saat Botu bilgi kanalı. Bot bu kanalın yalnızca adını günceller.",
                cpid=0, channel_order=predecessor, channel_flag_permanent=1,
                channel_flag_maxclients_unlimited=0, channel_maxclients=0)
            cid = int(reply[0]["cid"])
            config["channels"][role] = cid
            save(config)
        query.execute("channeladdperm", cid=cid, permsid="i_channel_needed_modify_power", permvalue=1)
        predecessor = cid

    if not config.get("group_id"):
        name = "SaatBot_" + config["deployment"][:8]
        groups = query.execute("servergrouplist")
        found = [row for row in groups if row.get("name") == name and row.get("type") == "2"]
        if found:
            config["group_id"] = int(found[0]["sgid"])
        else:
            config["group_id"] = int(query.execute("servergroupadd", name=name, type=2)[0]["sgid"])
        save(config)

    permissions = {
        "b_group_is_permanent": 1,
        "b_serverquery_login": 1, "b_virtualserver_select": 1,
        "b_virtualserver_info_view": 1, "b_virtualserver_channel_list": 1,
        "b_virtualserver_client_list": 1, "b_channel_info_view": 1,
        "b_channel_modify_name": 1, "i_channel_modify_power": 1,
    }
    for permission, value in permissions.items():
        query.execute("servergroupaddperm", sgid=config["group_id"], permsid=permission,
                      permvalue=value, permnegated=0, permskip=1)

    if not config.get("credentials"):
        query.execute("use", sid=0)
        username = "clock_" + config["deployment"][:8]
        # No mutation is retried after a lost reply: the operator sees the saved journal.
        reply = query.execute("queryloginadd", client_login_name=username)[0]
        if reply.get("sid") != "0":
            raise FatalError("Beklenen bağımsız Query hesabı oluşmadı.")
        config["credentials"] = {"username": reply["client_login_name"],
                                 "password": reply["client_login_password"], "dbid": int(reply["cldbid"])}
        save(config)
        query.execute("use", port=config["voice_port"])

    members = []
    try:
        members = query.execute("servergroupclientlist", sgid=config["group_id"])
    except QueryError as error:
        if error.code != 1281:
            raise
    dbid = config["credentials"]["dbid"]
    if not any(int(row["cldbid"]) == dbid for row in members):
        query.execute("servergroupaddclient", sgid=config["group_id"], cldbid=dbid)


def tick(query, config, now=None):
    channels = read_channels(query)
    for role in ROLES:
        verify_channel(config, role, channels.get(config["channels"][role]))
    clients = query.execute("clientlist", "-uid")
    count = human_count(clients, set(config.get("exclude_uids", [])))
    if now is None:
        now = dt.datetime.now(ZoneInfo("Europe/Istanbul"))
    names = channel_names(config, now, count)
    for role, name in zip(ROLES, names):
        cid = config["channels"][role]
        if channels[cid]["channel_name"] != name:
            query.execute("channeledit", cid=cid, channel_name=name)
    return count


def open_runtime(config):
    credentials = config.get("credentials")
    if not credentials:
        raise FatalError("Bot hesabı hazır değil. Kurulumu tekrar çalıştır.")
    query = Query(config["query_port"])
    try:
        query.login(credentials["username"], credentials["password"])
        select_server(query, config)
        return query
    except Exception:
        query.close()
        raise


def ask_port(label, default):
    value = int(input(f"{label} [{default}]: ").strip() or default)
    if not 1 <= value <= 65535:
        raise FatalError("Port 1 ile 65535 arasında olmalı.")
    return value


def setup(path):
    ZoneInfo("Europe/Istanbul")
    if Path(path).exists():
        config = load_config(path)
        print("Kayıtlı kurulum kontrol ediliyor; aynı kanallar ve bot hesabı kullanılacak.")
    else:
        config = {"schema": 1, "deployment": secrets.token_hex(8), "installed": False,
                  "query_port": ask_port("TeamSpeak Query portu", 10011),
                  "voice_port": ask_port("TeamSpeak ses portu", 9987), "exclude_uids": []}
        print("Müzik botlarını sayaçtan çıkarmak için UID'lerini virgülle yazabilirsin.")
        config["exclude_uids"] = [uid.strip() for uid in input("Hariç tutulacak UID'ler [boş]: ").split(",") if uid.strip()]

    username = input("Kurulum için yönetici Query hesabı [serveradmin]: ").strip() or "serveradmin"
    password = getpass.getpass("Query şifresi (ekranda görünmez, kaydedilmez): ")
    try:
        with Query(config["query_port"]) as admin:
            admin.login(username, password)
            info = select_server(admin, config)
            print(f"Sunucu: {info['virtualserver_name']} | ses portu: {config['voice_port']}")
            print("6 bilgi kanalı ve sınırlı bir Query hesabı hazırlanıyor...")
            provision(admin, config, lambda value: save_config(path, value))
    finally:
        password = None
    with open_runtime(config) as runtime:
        count = tick(runtime, config)
    config["installed"] = True
    save_config(path, config)
    print(f"Hazır. Dört satırlı saat, tarih ve çevrimiçi sayısı ({count}) güncellendi.")
    print("Kanal numaraları: " + ", ".join(f"{role}={config['channels'][role]}" for role in ROLES))


def log(message):
    print(dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)


def run(config):
    if not config.get("installed"):
        raise FatalError("Kurulum tamamlanmadı. kur.sh dosyasını tekrar çalıştır.")
    delay = 10
    while True:
        try:
            with open_runtime(config) as query:
                log("Bağlandı. Europe/Istanbul saati ve çevrimiçi sayısı güncelleniyor.")
                while True:
                    tick(query, config)
                    delay = 10
                    now = dt.datetime.now(ZoneInfo("Europe/Istanbul"))
                    # Poll every 30 s, aligned to the next half minute; rename only when changed.
                    time.sleep(max(0.1, 30 - now.second % 30 - now.microsecond / 1000000))
        except QueryError as error:
            if error.code in (520, 2568, 2569):
                raise FatalError("Bot girişi/yetkileri geçersiz: " + str(error)) from error
            if error.code == 524:
                delay = 610
            log(f"{error}. {delay} saniye sonra yeniden bağlanılacak.")
        except (OSError, ConnectionError, UnicodeError) as error:
            log(f"Bağlantı kurulamadı ({type(error).__name__}). {delay} saniye sonra yeniden denenecek.")
        time.sleep(delay)
        delay = min(300, delay * 2)


def main():
    parser = argparse.ArgumentParser(description="TS3 dört satırlı saat ve çevrimiçi sayacı")
    parser.add_argument("command", choices=["setup", "run", "check", "preview"])
    parser.add_argument("--config", default="/etc/ts3-saat-botu/config.json")
    parser.add_argument("--lock")
    args = parser.parse_args()
    if args.command == "preview":
        example = {"prefixes": [f"[cspacer{number}]" for number in range(100, 106)]}
        now = dt.datetime(2026, 12, 1, 21, 45, tzinfo=ZoneInfo("Europe/Istanbul"))
        print("\n".join(channel_names(example, now, 24)))
        return
    lock_file = None
    if args.lock:
        import fcntl
        lock_file = open(args.lock, "w", encoding="utf-8")
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise FatalError("Bot zaten çalışıyor.") from error
    if args.command == "setup":
        setup(args.config)
    else:
        config = load_config(args.config)
        if args.command == "check":
            with open_runtime(config) as query:
                channels = read_channels(query)
                for role in ROLES:
                    verify_channel(config, role, channels.get(config["channels"][role]))
            print("Bağlantı ve 6 kanalın sahipliği doğrulandı. Bu kontrol kanal adlarını değiştirmedi.")
        else:
            run(config)
    if lock_file:
        lock_file.close()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        main()
    except (FatalError, ValueError, QueryError, ZoneInfoNotFoundError) as error:
        print("HATA:", error, file=sys.stderr)
        sys.exit(2)
    except (OSError, ConnectionError) as error:
        print("HATA: Query bağlantısı kurulamadı. TS3'ün bu makinede çalıştığını ve RAW Query portunu kontrol et."
              f" ({type(error).__name__})", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(0)
