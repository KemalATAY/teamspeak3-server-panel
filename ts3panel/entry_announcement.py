"""Play one prepared entrance clip in the rooms of the connected panel bots."""
import secrets
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

from .audio import AudioClient, AudioError
from .bot_calls import bots
from .entry_banners import AUDIO, active


def song_info(api, bot):
    try:
        return api.call('song', scope=bot) or {}
    except AudioError as error:
        if any(word in str(error).lower() for word in ('nothing on right now', 'not playing', 'nothing is playing')):
            return {}
        raise


def value(result):
    return result.get('Value') if isinstance(result, dict) else result


def snapshot(worker, api, bot):
    uid = worker.store.get('voice_identity:' + bot, {}).get('uid')
    worker._native_room(api, bot, uid)
    song = song_info(api, bot)
    queue = api.call('info', 0, 1, scope=bot) or {}
    repeat = value(api.call('repeat', scope=bot))
    repeat = {0: 'off', 1: 'one', 2: 'all'}.get(repeat, str(repeat).lower())
    entry = dict(entry_announcement=True, origin=None, interrupted=False, had_song=bool(song),
                 index=queue.get('PlaybackIndex', 0), paused=bool(song.get('Paused')), link=song.get('Link'),
                 position=song.get('Position'), length=song.get('Length'), repeat=repeat,
                 volume=value(api.call('volume', scope=bot)),
                 radio=bot in worker.store.get('radio_playback', {}))
    if queue.get('SongCount', 0):
        playlist = 'aka_entry_' + secrets.token_hex(10)
        api.call('list', 'create', playlist, scope=bot)
        entry['playlist'] = playlist
        worker._save(bot, entry)
        api.call('list', 'merge', playlist, '.mix', scope=bot)
    worker._save(bot, entry)
    return entry


def restore_playback(api, bot, entry):
    api.call('stop', scope=bot)
    if entry['had_song']:
        if entry.get('playlist'):
            api.call('list', 'play', entry['playlist'], entry['index'], scope=bot)
        elif entry.get('link'):
            api.call('play', entry['link'], scope=bot)
        remaining = entry.get('length')
        if entry.get('position') and not entry.get('radio') and remaining not in (None, 0, '00:00:00', '0:00:00'):
            try:
                position = entry['position']
                if isinstance(position, (int, float)):
                    seconds = int(position)
                    position = f'{seconds//3600:02}:{(seconds//60)%60:02}:{seconds%60:02}'
                api.call('seek', position, scope=bot)
            except AudioError:
                pass  # Live streams and some media sources have no seek support.
        if entry.get('paused'):
            api.call('pause', scope=bot)
    else:
        api.call('clear', scope=bot)
        if entry.get('playlist'):
            api.call('list', 'merge', '.mix', entry['playlist'], scope=bot)


def play(worker, payload):
    live = active(worker.store)
    if live.get('token') != payload['token'] or time.time() >= payload['until']:
        return 'Karşılama süresi doldu.'
    name = payload.get('audio') or ''
    if not AUDIO.fullmatch(name):
        raise AudioError('Giriş anonsunun ses dosyası geçersiz.')
    source = worker.store.path.parent / 'entry-audio' / name
    if source.is_symlink() or not source.is_file():
        raise AudioError('Hazırlanan giriş sesi bulunamadı.')
    api = AudioClient(worker.engine.config.get('music_secret','/etc/ts3-panel/music.json'))
    available = bots(worker.store.modules())
    if not available:
        raise AudioError('Etkin bir AKA botu bulunamadı.')
    media = worker.folder / (secrets.token_hex(24) + '.mp3')
    url = f"http://127.0.0.1:{worker.engine.config['port']}/internal/speech/{media.name}"
    saved, failed = {}, {}
    finished = 0
    original_returns = worker.store.get('speech_returns', {})
    busy = worker.store.get('speech_busy', {})
    try:
        shutil.copyfile(source, media)
        for bot in available:
            if bot in original_returns:
                failed[bot] = 'Önceki oynatmaya dönüyor.'
                continue
            try:
                saved[bot] = snapshot(worker, api, bot)
            except (OSError, ValueError) as error:
                failed[bot] = str(error)
        if active(worker.store).get('token') != payload['token'] or time.time() >= payload['until']:
            return 'Karşılama süresi doldu.'
        worker.store.put('speech_busy', {**busy, **{bot: time.time()+120 for bot in saved}})
        for bot, entry in saved.items():
            try:
                entry['interrupted'] = True
                worker._save(bot, entry)
                if entry['had_song']:
                    api.call('stop', scope=bot)
                api.call('repeat', 'off', scope=bot)
            except (OSError, ValueError) as error:
                failed[bot] = str(error)

        def speak(bot):
            api.call('volume', 55, scope=bot)
            api.call('play', url, scope=bot)

        running = set()
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {bot: pool.submit(speak, bot) for bot in saved if bot not in failed}
            for bot, future in futures.items():
                try:
                    future.result()
                    running.add(bot)
                except (OSError, ValueError) as error:
                    failed[bot] = str(error)
        deadline = time.monotonic()+90
        while running and time.monotonic()<deadline and not worker.engine.stop.wait(.25):
            current_token = active(worker.store).get('token')
            if current_token and current_token != payload['token']:
                break
            for bot in tuple(running):
                try:
                    if song_info(api, bot).get('Link') == url:
                        continue
                    finished += 1
                except (OSError, ValueError) as error:
                    failed[bot] = str(error)
                running.remove(bot)
        for bot in running:
            failed[bot] = 'Anons yarıda kesildi.'
    finally:
        for bot, entry in saved.items():
            try:
                worker._resume(api, bot, entry)
                worker._save(bot, None)
            except (ValueError, OSError) as error:
                failed[bot] = 'Önceki oynatmaya dönüş bekliyor. ' + str(error)
        worker.store.put('speech_busy', busy)
        media.unlink(missing_ok=True)
    result = f'{finished}/{len(available)} AKA botu giriş anonsunu tamamladı.'
    if failed:
        details = ' '.join(f"{available[bot].get('name', bot)}: {error}" for bot,error in failed.items())
        raise AudioError(result+' '+details)
    return result
