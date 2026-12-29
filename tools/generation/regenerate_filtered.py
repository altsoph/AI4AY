import ast
import numpy as np
import torch
import torch.nn.functional as F
import tqdm
from types import SimpleNamespace
from functools import partial
from transformers import DynamicCache
from generate import VENDOR


def sampler(model, style):
    source = (VENDOR / 'app.py').read_text(encoding='utf8')
    source = source.replace(
        'torch.softmax(logits / temp, dim=-1) * mask',
        'torch.softmax((logits.float() / temp).masked_fill(mask == 0, float("-inf")), dim=-1)',
    )
    source = source.replace(
        'mask[b, mask_ids] = 1',
        'filtered_ids = [v for v in mask_ids if i == 0 or param_name not in allowed or v in allowed[param_name]]\n                        mask_ids = filtered_ids or mask_ids\n                        mask[b, mask_ids] = 1',
    )
    source = source.replace(
        'len(tokenizer.events[event_names[b]]) == i',
        'len(tokenizer.events[event_names[b]]) <= i',
    )
    tokenizer = model.tokenizer
    expressive = style.get('expressiveSampler', True)
    scale_set = set(style['scale'])
    if expressive and (3 in scale_set):
        # Allow harmonic leading tone (#7) and Dorian sixth (#6) in minor melodies
        scale_set = scale_set | {9, 11}
    low_p = max(52, style['root'] - (5 if expressive else 0))
    high_p = min(92, style['root'] + style.get('pitchSpan', 22 if expressive else 24))
    pitch_values = [p for p in range(low_p, high_p + 1) if (p - style['root']) % 12 in scale_set]

    # time2 uses 16 subdivisions per quarter beat.
    if not expressive and (style.get('gridBeats') == 0.5 or style['meter'] == [6, 8]):
        t2_vals = [0, 8]
        dur_vals = [8, 16, 24, 32]
    elif style.get('featureMode', 'synergy') in ('groove', 'synergy') and style['meter'] != [6, 8]:
        t2_vals = [0, 8, 12]
        dur_vals = [4, 8, 12, 16, 24, 32, 48]
    elif style['meter'] == [6, 8]:
        t2_vals = [0, 8]
        dur_vals = [8, 16, 24, 32, 48]
    else:
        t2_vals = [0, 8]
        dur_vals = [8, 12, 16, 24, 32, 48]

    allowed = {
        key: {tokenizer.parameter_ids[key][v] for v in values if 0 <= v < len(tokenizer.parameter_ids[key])}
        for key, values in {'pitch': pitch_values, 'time2': t2_vals, 'duration': dur_vals}.items()
    }
    tree = ast.parse(source)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'generate')
    ns = dict(
        torch=torch, np=np, F=F, DynamicCache=DynamicCache,
        model=model, tokenizer=tokenizer, allowed=allowed,
        tqdm=SimpleNamespace(tqdm=partial(tqdm.tqdm, disable=True)),
    )
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(VENDOR / 'app.py'), 'exec'), ns)
    return ns['generate']
