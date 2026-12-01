"""Freeze an exact rating selection as a portable, playable examples bundle."""
from pathlib import Path
import argparse
import hashlib
import html
import json
import os
import sys
import zipfile
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai4ay.exporting import Exporter
from ai4ay.storage import Library, now, read_json


def encoded(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode('utf8')


def listening_page(tracks, feedback, descriptions):
    escape = html.escape
    labels = {'original': ('Original recording', 'Исходная запись'),
              'ayumi': ('AY arrangement', 'AY-аранжировка'),
              'lead': ('Lead melody', 'Ведущая мелодия'),
              'audio': ('YM2149 rendition', 'Версия YM2149')}

    def bilingual(en, ru):
        return f'<span data-en="{escape(en, quote=True)}" data-ru="{escape(ru, quote=True)}">{escape(en)}</span>'

    cards = []
    for track in tracks:
        ident = track['id']
        review = feedback['tracks'][ident]
        description = descriptions.get(ident, {}).get('description', '').strip() or track.get('brief', '')
        players = []
        for mode, (en, ru) in labels.items():
            if mode not in track['files']:
                continue
            path = quote(f'{ident}/media/{ident}-{mode}.mp3')
            players.append(f'<div class="player"><label>{bilingual(en, ru)}</label>'
                           f'<audio controls preload="none" src="{path}"></audio>'
                           f'<a download href="{path}">MP3</a></div>')
        links = [f'<a href="{quote(ident + "/media/" + name)}" download>{escape(role)} · {escape(Path(name).suffix[1:].upper())}</a>'
                 for role, name in track['files'].items()]
        links += [f'<a href="{quote(ident + "/" + name)}">{escape(name)}</a>' for name in
                  ['description.md', 'prompt.txt', 'review.json', 'track.json', 'auto-evaluation.json', 'provenance.json']]
        comment = '<blockquote>' + escape(review['comment']) + '</blockquote>' if review.get('comment') else ''
        cards.append(f'<article id="{escape(ident, quote=True)}"><h2>{escape(track["title"])}</h2>'
                     f'<div class="meta">4 / 5 · {escape(track["model"])} · {escape(ident)}</div>'
                     f'<p class="description">{escape(description)}</p>{comment}'
                     f'<div class="players">{"".join(players)}</div>'
                     f'<details><summary>{bilingual("Files and metadata", "Файлы и метаданные")}</summary>'
                     f'<div class="links">{"".join(links)}</div></details></article>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>AI4AY · Rated 4 examples</title><style>'
            'body{background:#121923;color:#edf1f7;font:16px/1.5 system-ui;margin:0 auto;max-width:1100px;padding:24px}'
            'header{display:flex;justify-content:space-between;align-items:start;gap:16px}h1{margin:0}h2{font-size:20px;margin:0 0 6px}'
            'article{background:#1c2736;border:1px solid #35445a;border-radius:12px;padding:20px;margin:20px 0}'
            'a{color:#9bc6ff}.meta{color:#abbcd1;font-size:13px;overflow-wrap:anywhere}'
            '.description,blockquote{white-space:pre-wrap}blockquote{border-left:3px solid #c6ad72;margin:12px 0;padding:8px 14px;background:#283344}'
            '.players{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));gap:16px}'
            '.player label{display:block;margin:0 0 5px}audio{display:block;width:100%;margin-bottom:5px}'
            'summary{cursor:pointer;margin-top:16px}.links{display:flex;flex-wrap:wrap;gap:12px;margin-top:12px}'
            'select{padding:8px;background:#1c2736;color:inherit;border:1px solid #536781;border-radius:6px}'
            '@media(max-width:500px){body{padding:12px}article{padding:14px}h1{font-size:25px}}'
            '</style><header><div><h1>AI4AY · ' + bilingual('Rated 4 examples', 'Примеры с оценкой 4') + '</h1>'
            '<p>' + bilingual(f'{len(tracks)} tracks · Exact rating 4 · All current batches',
                              f'{len(tracks)} треков · Оценка ровно 4 · Все текущие партии') + '</p></div>'
            '<select id="language" aria-label="Language"><option value="en">English</option><option value="ru">Русский</option></select></header>'
            '<p>' + bilingual('A frozen export: reviews here do not change the working library. Works offline; no server or model required.',
                               'Снимок отбора: отзывы здесь не меняют рабочую библиотеку. Работает без сети, сервера и моделей.') + '</p>'
            + ''.join(cards) + '<script>document.getElementById("language").onchange=e=>{document.documentElement.lang=e.target.value;'
            'document.querySelectorAll("[data-en]").forEach(n=>n.textContent=n.dataset[e.target.value]);};'
            'document.querySelectorAll("audio").forEach(a=>a.addEventListener("play",()=>document.querySelectorAll("audio").forEach(b=>{if(a!==b)b.pause();})));'
            '</script></html>').encode('utf8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rating', type=int, choices=range(1, 6), default=4)
    parser.add_argument('--name', default='ai4ay-rated-4-2026-12-01')
    parser.add_argument('--data', type=Path, default=ROOT/'data')
    parser.add_argument('--selection', type=Path, help='Rebuild a frozen selection, retaining its original reviews')
    args = parser.parse_args()
    if args.rating != 4:
        parser.error('This example page currently targets rating 4.')
    if Path(args.name).name != args.name or args.name in ('.', '..'):
        parser.error('Name must be a single folder name.')
    destination = ROOT / 'examples' / args.name
    archive = destination.with_suffix('.zip')
    if destination.exists() or archive.exists():
        parser.error('Export already exists; choose a different --name to preserve it.')

    library = Library(args.data)
    manifest, feedback = library.manifest(), library.feedback()
    descriptions = read_json(library.data / 'descriptions.json', {})
    frozen=read_json(args.selection) if args.selection else None
    if frozen:
        if frozen['batch']!=manifest['batch']:parser.error('Selection belongs to another library')
        for item in frozen['tracks']:feedback['tracks'][item['id']]=item['review']
    # Freeze all user-authored metadata, including reviews, before a long export.
    library.manifest = lambda: manifest
    library.feedback = lambda: feedback
    library.annotation = lambda ident: descriptions.get(ident, dict(description='', revision=0))
    tracks = [library.track(t['id']) for t in frozen['tracks']] if frozen else [t for t in manifest['tracks'] if feedback['tracks'].get(t['id'], {}).get('rating') == args.rating]
    if any(feedback['tracks'][t['id']].get('rating')!=args.rating for t in tracks):parser.error('Selection does not match rating')
    if not tracks:
        parser.error('No tracks have that exact rating.')
    selection = dict(format='ai4ay-examples', version=1, exportedAt=now(), batch=manifest['batch'],
                     selection=dict(ratingEquals=args.rating, scope='all current batches'),
                     tracks=[dict(id=t['id'], title=t['title'], review=feedback['tracks'][t['id']]) for t in tracks])
    print(f'Exporting {len(tracks)} tracks with exact rating {args.rating}', flush=True)
    source = Exporter(ROOT, library).archive([t['id'] for t in tracks])
    destination.parent.mkdir(exist_ok=True)
    extra = {'index.html': listening_page(tracks, feedback, descriptions),
             'selection.json': encoded(selection),
             'README.txt': ('AI4AY example collection: exact rating 4, all current batches.\n'
                            'Open index.html to listen offline (English / Russian).\n'
                            'Each track folder contains all available media, MP3 renditions, descriptions,\n'
                            'prompts, generation records, reviews and internal evaluations.\n'
                            'reproduce/ contains processing code and dependency/model receipts.\n'
                            'Model weights are not included. Historical tracks may lack newer job logs.\n'
                            'This is a frozen copy; changes do not affect AI4AY/data.\n'
                            'SHA256SUMS.json covers all other files in this archive.\n').encode('utf8')}
    temporary = archive.with_suffix('.tmp')
    hashes = {}
    try:
        with zipfile.ZipFile(source) as src, zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as out:
            for entry in src.infolist():
                if entry.filename == 'SHA256SUMS.json' or entry.filename in extra:
                    continue
                hasher = hashlib.sha256()
                with src.open(entry) as reader, out.open(entry.filename, 'w', force_zip64=True) as writer:
                    while chunk := reader.read(1024 * 1024):
                        writer.write(chunk)
                        hasher.update(chunk)
                hashes[entry.filename] = hasher.hexdigest()
            for name, value in extra.items():
                out.writestr(name, value)
                hashes[name] = hashlib.sha256(value).hexdigest()
            out.writestr('SHA256SUMS.json', encoded(hashes))
        os.replace(temporary, archive)
    finally:
        temporary.unlink(missing_ok=True)

    # Verify both archive integrity and exact membership before extracting.
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist()) == len(set(z.namelist()))
        expected = json.loads(z.read('SHA256SUMS.json'))
        assert set(z.namelist()) == set(expected) | {'SHA256SUMS.json'}
        for name, sha in expected.items():
            hasher = hashlib.sha256()
            with z.open(name) as stream:
                while chunk := stream.read(1024 * 1024):
                    hasher.update(chunk)
            assert hasher.hexdigest() == sha, name
            assert (destination / name).resolve().is_relative_to(destination.resolve()), name
        z.extractall(destination)
    print(json.dumps(dict(tracks=len(tracks), files=len(hashes) + 1, bytes=archive.stat().st_size,
                          archive=str(archive), folder=str(destination), checksums='verified'), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
