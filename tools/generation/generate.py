import os,sys
from pathlib import Path
os.environ.update(USE_TF="0",USE_FLAX="0",HF_HUB_OFFLINE="1")
ROOT=Path(__file__).resolve().parents[2]
RUNTIME=ROOT/"data"
LAB=Path(os.environ.get("AI4AY_DATA",os.environ.get("MUSIC_LAB_DIR",str(RUNTIME))))
VENDOR=RUNTIME/"vendor/midi-model"
sys.path.insert(0,str(VENDOR))
from midi_model import MIDIModel,MIDIModelConfig
import MIDI
