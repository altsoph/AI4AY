import ast
import numpy as np
import torch
import torch.nn.functional as F
import tqdm
from types import SimpleNamespace
from functools import partial
from transformers import DynamicCache
from generate import VENDOR

def sampler(model,style):
    source=(VENDOR/'app.py').read_text(encoding='utf8')
    source=source.replace('torch.softmax(logits / temp, dim=-1) * mask','torch.softmax((logits.float() / temp).masked_fill(mask == 0, float("-inf")), dim=-1)')
    source=source.replace('mask[b, mask_ids] = 1','mask_ids = [v for v in mask_ids if i == 0 or param_name not in allowed or v in allowed[param_name]]\n                        mask[b, mask_ids] = 1')
    tokenizer=model.tokenizer;pitch_values=[p for p in range(style['root'],min(95,style['root']+style.get('pitchSpan',24))+1) if (p-style['root'])%12 in style['scale']]
    # time2 uses 16 subdivisions per quarter beat.
    simple=style.get('gridBeats')==.5
    allowed={key:{tokenizer.parameter_ids[key][v] for v in values} for key,values in {'pitch':pitch_values,'time2':[0,8] if simple or style['meter']==[6,8] else [0,4,8,12],'duration':[8,16,24,32] if simple else [4,8,12,16,24,32]}.items()}
    tree=ast.parse(source);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='generate')
    ns=dict(torch=torch,np=np,F=F,DynamicCache=DynamicCache,model=model,tokenizer=tokenizer,allowed=allowed,tqdm=SimpleNamespace(tqdm=partial(tqdm.tqdm,disable=True)))
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(VENDOR/'app.py'),'exec'),ns);return ns['generate']
