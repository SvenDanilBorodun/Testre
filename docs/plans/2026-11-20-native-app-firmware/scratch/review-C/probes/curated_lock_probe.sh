set -e
pip -q install --no-cache-dir --upgrade pip >/dev/null 2>&1 || true
pip -q install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.7.0 torchvision==0.22.0 >/dev/null
pip -q install --no-cache-dir lerobot==0.5.1 --no-deps
pip -q install --no-cache-dir "datasets>=4,<5" "diffusers>=0.27.2,<0.36" "huggingface-hub==1.23.0" "accelerate>=1.10,<2" "numpy>=2,<2.3" "setuptools<81" "packaging<26" "einops>=0.8,<0.9" "opencv-python-headless>=4.9,<4.14" "av>=15,<16" "jsonlines>=4,<5" "pyserial>=3.5,<4" "draccus==0.10.0" "gymnasium>=1.1.1,<2" "deepdiff>=7.0.1,<9" "imageio>=2.34,<3" "termcolor>=2.4,<4" pyarrow==25.0.0 >/dev/null
python - <<'PY'
import importlib, importlib.util, sys
for blocked in ('wandb','rerun','cmake','imageio_ffmpeg'):
    print(blocked, 'installed' if importlib.util.find_spec(blocked) else 'absent')
mods = ['lerobot.datasets.lerobot_dataset','lerobot.datasets.utils','lerobot.datasets.video_utils','lerobot.datasets.dataset_metadata','lerobot.utils.control_utils']
for m in mods:
    try:
        importlib.import_module(m); print('OK  ', m)
    except Exception as e:
        print('FAIL', m, type(e).__name__, str(e)[:200])
print('loaded heavy:', sorted(k for k in sys.modules if k.split('.')[0] in ('wandb','rerun','pynput','gymnasium','diffusers','accelerate','datasets','torchcodec')))
import numpy; print('numpy', numpy.__version__)
PY
