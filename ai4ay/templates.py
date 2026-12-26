"""User-owned musical templates. Built-in examples are explicitly imported."""
import base64
import copy
import re
import threading
import uuid
from .storage import AppError, atomic_json, read_json


def midi_bytes(value):
    if not isinstance(value, str) or len(value) > 90000:
        raise AppError(400, 'MIDI must be at most 64 KB')
    try:
        data = base64.b64decode(value, validate=True)
    except Exception:
        raise AppError(400, 'Invalid MIDI data')
    if not 14 <= len(data) <= 65536 or data[:4] != b'MThd' or int.from_bytes(data[12:14], 'big') & 0x8000:
        raise AppError(400, 'MIDI must use a musical PPQ timebase (up to 64 KB)')
    return data


def new_style():
    # A neutral, explicitly labelled primer; no narrative/theme assumptions.
    return dict(id='ace-custom', theme='custom', title='New melody', brief='', captions=[''],
                bpm=120, key='C Major', keyscale='C Major', root=60,
                scale=[0, 2, 4, 5, 7, 9, 11], meter=[4, 4], pitchRange=[60, 84],
                phrases=[[0, 2, 4, 2], [1, 3, 5, 3], [3, 5, 4, 2], [4, 2, 1, 0]], targetBars=8)


class Templates:
    def __init__(self, root, data):
        self.path = data / 'templates.json'
        self.examples = root / 'presets/examples.json'
        self.lock = threading.RLock()

    def read(self):
        return read_json(self.path, dict(version=1, revision=0, items=[]))

    def save(self, request, ident=None):
        with self.lock:
            state = self.read()
            if request.get('revision') != state['revision']:
                raise AppError(409, 'Templates changed in another tab. Reload templates before saving.')
            old = next((p for p in state['items'] if p['theme'] == ident), None)
            if ident and not old:
                raise AppError(404, 'Template not found')
            title = request.get('title', '')
            prompt = request.get('prompt', '')
            description = request.get('description', '')
            if not isinstance(title, str) or not 1 <= len(title.strip()) <= 160:
                raise AppError(400, 'Enter a template title (up to 160 characters)')
            if not isinstance(prompt, str) or len(prompt) > 3000 or not isinstance(description, str) or len(description) > 10000:
                raise AppError(400, 'Description is too long')
            item = copy.deepcopy(old) if old else new_style()
            ident = ident or 'user-' + uuid.uuid4().hex[:12]
            item.update(id='ace-' + ident, theme=ident, title=title.strip(), brief=description.strip(), captions=[prompt.strip()])
            bpm = request.get('bpm')
            if bpm is not None:
                if type(bpm) != int or not 60 <= bpm <= 180:
                    raise AppError(400, 'Tempo must be 60–180 BPM')
                item['bpm'] = bpm
            key = request.get('key')
            if key:
                if not isinstance(key, str) or not re.fullmatch(r'(?:[0-9]|1[01]):(?:major|minor)', key):
                    raise AppError(400, 'Invalid musical key')
                pc, mode = key.split(':'); pc = int(pc)
                label = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'][pc] + ' ' + mode.title()
                item.update(root=60+pc, key=label, keyscale=label, scale=[0,2,4,5,7,9,11] if mode=='major' else [0,2,3,5,7,8,10])
            meter = request.get('meter')
            if meter:
                if meter not in ['4/4', '3/4', '6/8', '2/4']:
                    raise AppError(400, 'Unsupported time signature')
                item['meter'] = list(map(int, meter.split('/')))
            inst_prof = request.get('instrumentProfile')
            if inst_prof:
                if inst_prof not in {'auto_diverse','classic_reed_flute','music_box_celesta','baritone_cello_duet','harpsichord_consort','bowed_swell_echo','demoscene_saw_synth','orchestral_journey'}:
                    raise AppError(400, 'Invalid instrument profile')
                item['instrumentProfile'] = inst_prof
            seed_arch = request.get('seedArchetype')
            if seed_arch:
                if seed_arch not in {'auto_diverse','fanfare_leap','lyrical_cantilena','baroque_motor_16th','descending_sequence','syncopated_riff','pendulum_pedal_hook','dorian_folk_turn','anacrusis_hornpipe','compound_jig_6_8','pastoral_siciliana_6_8','courtly_waltz_3_4','from_template'}:
                    raise AppError(400, 'Invalid opening seed style')
                item['seedArchetype'] = seed_arch
            raw_fps = request.get('frameRate')
            if raw_fps not in (None, ''):
                try:
                    fps_val = round(float(raw_fps), 6)
                except (TypeError, ValueError):
                    raise AppError(400, 'Invalid frame rate')
                if not 48.0 <= fps_val <= 60.5:
                    raise AppError(400, 'Invalid frame rate')
                item['frameRate'] = fps_val
            stereo_mode = request.get('stereoMode')
            if stereo_mode:
                if stereo_mode not in {'acb', 'abc', 'mono'}:
                    raise AppError(400, 'Invalid stereo mode')
                item['stereoMode'] = stereo_mode
            if request.get('clearPrimer'):
                item.pop('primerBase64', None); item.pop('primerName', None)
            if request.get('primerBase64'):
                midi_bytes(request['primerBase64'])
                item['primerBase64'] = request['primerBase64']
                item['primerName'] = str(request.get('primerName', 'uploaded.mid'))[:160]
            state['items'] = [item if p['theme'] == ident else p for p in state['items']]
            if not old: state['items'].append(item)
            state['revision'] += 1
            atomic_json(self.path, state)
            return dict(**state, saved=ident)

    def delete(self, ident, revision):
        with self.lock:
            state = self.read()
            if revision != state['revision']:
                raise AppError(409, 'Templates changed in another tab. Reload templates before saving.')
            state['items'] = [p for p in state['items'] if p['theme'] != ident]
            state['revision'] += 1
            atomic_json(self.path, state)
            return state

    def import_examples(self, revision):
        with self.lock:
            state = self.read()
            if revision != state['revision']:
                raise AppError(409, 'Templates changed in another tab. Reload templates before saving.')
            ids = {p['theme'] for p in state['items']}
            state['items'].extend(p for p in read_json(self.examples)['prompts'] if p['theme'] not in ids)
            state['revision'] += 1
            atomic_json(self.path, state)
            return state
