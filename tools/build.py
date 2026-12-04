#!/usr/bin/env python3
"""Build either distribution without reading the operator's runtime directories."""
import argparse
import ast
import hashlib
import json
import re
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = ('VERSION','RELEASE_NOTES.txt','app.py','install.py','install_audio.py','update_agent.py',
       'ozellik-yetkileri.py','tani.py','requirements.txt','permissions.json','feature_permissions.json',
       'ts3-panel.service','ts3-panel-updater.service','ts3-audio.service','kur.sh','muzik-kur.sh',
       'guncelle.sh','geri-al.sh','onar.sh')
DIRECTORIES = {'ts3panel':{'.py'}, 'templates':{'.html'}, 'static':{'.js','.css'}}
AUDIO = ('audio/requirements.txt','audio/CHANGES.txt','audio/source.zip','audio/LICENSE','audio/LICENSE_COMPLETE')


def release_files(with_audio=True):
    files = list(TOP)
    for directory, extensions in DIRECTORIES.items():
        files.extend(p.relative_to(ROOT).as_posix() for p in (ROOT/directory).rglob('*')
                     if p.suffix in extensions and p.is_file())
    return sorted(files + (list(AUDIO) if with_audio else []))


def translator():
    catalog = json.loads((ROOT/'locales/en.json').read_text(encoding='utf-8'))
    # Keep each replacement within a word boundary where the original begins/ends in a word.
    alternatives = []
    for phrase in sorted(catalog, key=len, reverse=True):
        left = r'(?<!\w)' if phrase[0].isalnum() else ''
        right = r'(?!\w)' if phrase[-1].isalnum() else ''
        alternatives.append(left + re.escape(phrase) + right)
        if '\n' in phrase:
            escaped = phrase.replace('\n', r'\n')
            catalog[escaped] = catalog[phrase].replace('\n', r'\n')
            alternatives.append(re.escape(escaped))
    pattern = re.compile('|'.join(alternatives))
    return lambda source: pattern.sub(lambda match: catalog[match.group()], source)


def build(language, directory, with_audio=True):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError('Choose an empty output directory.')
    translate = translator() if language == 'en' else None
    hashes = {}
    for name in release_files(with_audio):
        data = (ROOT/name).read_bytes()
        if translate and Path(name).suffix in {'.py','.js','.html','.sh','.txt'} and not name.startswith('audio/') and name != 'static/community.js':
            source = data.decode('utf-8')
            # Python joins adjacent string literals before evaluating a module. Translate the
            # full message so markup, command examples and placeholders stay together.
            if name in {'ts3panel/modules/helper.py','ts3panel/modules/welcome.py','ts3panel/music_worker.py'}:
                lines=source.splitlines(keepends=True)
                for item in reversed(ast.parse(source).body):
                    if (isinstance(item,ast.Assign) and isinstance(item.value,ast.Constant)
                            and isinstance(item.value.value,str) and item.end_lineno>item.lineno):
                        label=item.targets[0].id
                        lines[item.lineno-1:item.end_lineno]=[label+' = '+repr(translate(item.value.value))+'\n']
                source=''.join(lines)
            source = translate(source)
            if name.startswith('templates/'):
                source = source.replace('lang="tr"', 'lang="en"')
            if name.startswith('static/'):
                source = source.replace("toLocaleTimeString('tr-TR'", "toLocaleTimeString('en-GB'").replace("toLocaleDateString('tr-TR'", "toLocaleDateString('en-GB'")
            if name == 'ts3panel/modules/speech.py':
                source = source.replace("'choice','tr-TR-EmelNeural'", "'choice','en-US-JennyNeural'")
            if name in ('ts3panel/entry_banners.py','static/entry-banners.js'):
                source = source.replace("DEFAULT_VOICE = 'tr-TR-AhmetNeural'", "DEFAULT_VOICE = 'en-US-GuyNeural'").replace("entry.voice || 'tr-TR-AhmetNeural'", "entry.voice || 'en-US-GuyNeural'")
            if name.endswith('.py'):
                ast.parse(source, filename=name)
            data = source.encode('utf-8')
        dest = directory/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    manifest = {'version':(ROOT/'VERSION').read_text().strip(), 'schema':1, 'language':language, 'files':hashes}
    (directory/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lang',choices=('en','tr'),required=True)
    output=parser.add_mutually_exclusive_group(required=True)
    output.add_argument('--directory',type=Path)
    output.add_argument('--zip',type=Path)
    parser.add_argument('--panel-only',action='store_true')
    args=parser.parse_args()
    if args.directory:
        build(args.lang,args.directory,not args.panel_only)
        return
    with tempfile.TemporaryDirectory() as temp:
        build(args.lang,temp,not args.panel_only)
        with zipfile.ZipFile(args.zip,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(Path(temp).rglob('*')):
                if file.is_file():
                    archive.write(file,file.relative_to(temp))


if __name__=='__main__':
    main()
