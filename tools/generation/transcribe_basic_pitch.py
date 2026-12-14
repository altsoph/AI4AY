"""Local polyphonic transcription; retain model outputs and unedited MIDI."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys
import argparse
import os
import soundfile as sf
import numpy as np
from basic_pitch import ICASSP_2022_MODEL_PATH
from basic_pitch.inference import Model, predict

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'data/revision-02/ace-audio'


def melodic_path(notes, low=58, high=88):
    """Select detected notes along a smooth vocal/woodwind Viterbi contour, resisting harmonic overtone spikes."""
    if not notes:
        return []
    hop = 0.02
    count = int(max(n['start'] + n['duration'] for n in notes) / hop) + 1
    pitches = np.arange(low, high + 1)
    states = len(pitches) + 1
    energy = np.zeros((count, states))
    events = np.full((count, states), -1, dtype=int)
    for i, n in enumerate(notes):
        if not low <= n['pitch'] <= high:
            continue
        a = round(n['start'] / hop)
        b = round((n['start'] + n['duration']) / hop)
        k = n['pitch'] - low
        # Slight preference against isolated extreme top-octave overtones when a fundamental is active
        conf = float(n['confidence']) - (0.06 if n['pitch'] >= high - 4 else 0.0)
        stronger = energy[a:b, k] < conf
        energy[a:b, k][stronger] = conf
        events[a:b, k][stronger] = i
    reward = energy - 0.21
    reward[:, -1] = 0
    transitions = np.zeros((states, states))
    for a in range(states):
        for b in range(states):
            if a == b:
                continue
            transitions[a, b] = 0.34 if states - 1 in (a, b) else 0.24 + 0.11 * max(0, abs(a - b) - 4)
    back = np.zeros((count, states), dtype=int)
    scores = reward[0].copy()
    for t in range(1, count):
        previous = scores[:, None] - transitions
        back[t] = np.argmax(previous, axis=0)
        scores = previous[back[t], np.arange(states)] + reward[t]
    path = np.empty(count, dtype=int)
    path[-1] = np.argmax(scores)
    for t in range(count - 1, 0, -1):
        path[t - 1] = back[t, path[t]]
    selected = []
    i = 0
    while i < count:
        k = path[i]
        event = events[i, k]
        j = i + 1
        while j < count and path[j] == k and events[j, k] == event:
            j += 1
        if event >= 0 and (j - i) * hop >= 0.055:
            selected.append(dict(notes[event], start=i * hop, duration=(j - i) * hop))
        i = j
    return selected


def main():
    from progress import report
    global SOURCE
    parser = argparse.ArgumentParser()
    parser.add_argument('--round', default='02', type=str)
    args = parser.parse_args()
    SOURCE = Path(os.environ.get('AI4AY_DATA', os.environ.get('MUSIC_LAB_DIR', str(ROOT / 'data')))) / ('revision-' + args.round) / 'ace-audio'
    sys.stdout.reconfigure(encoding='utf8')
    model = Model(ICASSP_2022_MODEL_PATH)
    provenance = dict(
        package=importlib.metadata.version('basic-pitch'),
        runtime='ONNX CPU',
        modelSha256=hashlib.sha256(Path(ICASSP_2022_MODEL_PATH).read_bytes()).hexdigest(),
    )
    paths = sorted(SOURCE.glob('ace-*.wav'))
    report(0, len(paths))
    for index, path in enumerate(paths):
        report(index, len(paths), item=path.stem)
        dest = path.with_name(path.stem + '-basic-pitch.json')
        if dest.exists():
            result = json.loads(dest.read_text(encoding='utf8'))
        else:
            output, midi, events = predict(
                path, model,
                onset_threshold=0.38,
                frame_threshold=0.24,
                minimum_note_length=55,
                minimum_frequency=98.0,
                maximum_frequency=1567.98,
                multiple_pitch_bends=False,
            )
            midi.write(str(path.with_name(path.stem + '-basic-pitch.mid')))
            np.savez_compressed(path.with_name(path.stem + '-basic-pitch.npz'), **output)
            notes = [
                dict(start=float(a), duration=float(b - a), pitch=int(p), confidence=float(v), channel=0, velocity=84)
                for a, b, p, v, _ in events
            ]
            result = dict(provenance=provenance, notes=sorted(notes, key=lambda n: n['start']))
            dest.write_text(json.dumps(result, indent=2), encoding='utf8')
        raw = json.loads(path.with_suffix('.json').read_text(encoding='utf8'))
        low, high = raw['prompt'].get('pitchRange', (60, 79) if 'ferry' in path.stem else (60, 86))
        lead = melodic_path(result['notes'], low - 2, high + 2)
        seconds = sf.info(path).duration
        tracked = dict(
            notes=lead,
            seconds=seconds,
            method='Basic Pitch ONNX (55ms 16th-capable) + smooth Viterbi melodic contour',
            provenance=provenance,
            pitchRange=[low, high],
            voicedShare=sum(n['duration'] for n in lead) / max(0.01, seconds),
            medianConfidence=float(np.median([n['confidence'] for n in lead])) if lead else 0.0,
        )
        path.with_name(path.stem + '-lead.json').write_text(json.dumps(tracked, indent=2), encoding='utf8')
        print(path.stem, len(result['notes']), 'polyphonic notes;', len(lead), 'lead notes', flush=True)
        report(index + 1, len(paths))


if __name__ == '__main__':
    main()
