"""Fine-tune X3D-XS on labeled clips (normal vs violent). Run from the project root.

    python -m training.prepare_dataset --source "$HOME/Downloads/RLVS"
    python -m training.train_incident --epochs 1 --limit-per-class 20   # quick smoke run
    python -m training.train_incident --epochs 5 --device auto           # real run

Outputs (only from real training/evaluation):
  weights/x3d_fight.pt                TorchScript checkpoint with the best validation macro F1
  weights/x3d_fight.json              training metadata, validation history and test metrics
  outputs/incident_test_metrics.json  held-out test metrics (accuracy, precision, recall, F1, confusion matrix)
"""
import argparse, copy, json, os, random, time
os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')  # Apple Silicon: CPU fallback for unsupported MPS ops
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np
import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader
from pytorchvideo.models.hub import x3d_xs
from server.services.incident_detection.model import preprocess
from training.clips import read_clip, VIDEO_SUFFIXES, FRAMES, SPACING_SECONDS
from training.metrics import CLASSES, classification_metrics, format_metrics

WEIGHTS = Path('weights/x3d_fight.pt')
METRICS = Path('outputs/incident_test_metrics.json')


class Clips(Dataset):
    def __init__(self, folder, train=False, limit_per_class=None, seed=42):
        self.items = []
        for i, label in enumerate(CLASSES):
            files = sorted(p for p in (folder / label).rglob('*') if p.suffix.lower() in VIDEO_SUFFIXES)
            if limit_per_class:
                files = random.Random(seed).sample(files, min(limit_per_class, len(files)))
            self.items += [(p, i) for p in files]
        if set(i for _, i in self.items) != {0, 1}:
            raise ValueError(f'Both classes required in {folder}')
        self.train = train

    def __len__(self): return len(self.items)

    def counts(self): return {c: sum(1 for _, i in self.items if i == k) for k, c in enumerate(CLASSES)}

    def __getitem__(self, index):
        path, label = self.items[index]
        rng = random.Random() if self.train else None  # random temporal position for training only
        frames = read_clip(path, rng)
        if self.train and rng.random() < 0.5:
            frames = [cv2.flip(f, 1) for f in frames]
        return torch.from_numpy(preprocess(frames)), label


def predictions(model, loader, device):
    actual, predicted = [], []
    model.eval()
    with torch.inference_mode():
        for x, y in loader:
            actual += y.tolist()
            predicted += model(x.to(device)).argmax(1).cpu().tolist()
    return actual, predicted


def replace_swish(model):
    """pytorchvideo's Swish is a custom autograd Function, which TorchScript cannot export.
    nn.SiLU computes the same x * sigmoid(x) with the same gradient, has no weights, and exports cleanly."""
    from pytorchvideo.layers.swish import Swish
    replaced = 0
    for parent in list(model.modules()):
        for name, child in list(parent.named_children()):
            if isinstance(child, Swish):
                setattr(parent, name, nn.SiLU()); replaced += 1
    return replaced


def export(model, path):
    """Trace a CPU copy to TorchScript, reload it and check it matches the model before replacing `path`.
    The file is written atomically, so a failed export never leaves a broken checkpoint behind."""
    path = Path(path); path.parent.mkdir(exist_ok=True)
    cpu_model = copy.deepcopy(model).to('cpu').eval()
    with torch.no_grad():
        traced = torch.jit.trace(cpu_model, torch.zeros(1, 3, FRAMES, 160, 160))
    tmp = path.with_name(path.name + '.tmp')
    traced.save(str(tmp))
    loaded = torch.jit.load(str(tmp), map_location='cpu').eval()
    check = torch.randn(2, 3, FRAMES, 160, 160, generator=torch.Generator().manual_seed(0))
    with torch.no_grad():
        same = torch.allclose(loaded(check), cpu_model(check), atol=1e-4, rtol=1e-3)
    if not same:
        tmp.unlink(missing_ok=True)
        raise RuntimeError('Exported TorchScript model does not match the trained model')
    os.replace(tmp, path)


def build_model(pretrained=True):
    model = x3d_xs(pretrained=pretrained)  # Kinetics-400 weights (downloaded once by PyTorch hub cache)
    head = model.blocks[-1]
    head.proj = nn.Linear(head.proj.in_features, len(CLASSES))
    head.activation = None
    replace_swish(model)
    return model


def choose_device(name):
    if name != 'auto':
        return name
    return 'cuda' if torch.cuda.is_available() else 'mps' if torch.backends.mps.is_available() else 'cpu'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--epochs', type=int, default=3)
    parser.add_argument('--data', type=Path, default=Path('datasets/incidents'))
    parser.add_argument('--device', choices=['cpu', 'mps', 'cuda', 'auto'], default='auto')
    parser.add_argument('--batch-size', type=int, default=4)
    parser.add_argument('--lr', type=float, default=1e-4)
    parser.add_argument('--num-workers', type=int, default=0, help='0 is safest on macOS')
    parser.add_argument('--limit-per-class', type=int, default=None, help='use a small subset for a smoke run')
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    random.seed(args.seed); np.random.seed(args.seed); torch.manual_seed(args.seed)
    device = choose_device(args.device)
    print('Training device:', device)

    model = build_model()
    # Fail fast: prove the model can be saved in the format the backend loads before spending time training.
    preflight = WEIGHTS.with_name('x3d_fight.preflight.pt')
    export(model, preflight); preflight.unlink()
    print('Export check passed (TorchScript save and reload)')
    model.to(device)

    sets = {s: Clips(args.data / s, train=(s == 'train'), limit_per_class=args.limit_per_class, seed=args.seed)
            for s in ('train', 'validation', 'test')}
    for split, data in sets.items():
        print(f'{split}: {data.counts()}')
    train = DataLoader(sets['train'], batch_size=args.batch_size, shuffle=True, num_workers=args.num_workers)
    val = DataLoader(sets['validation'], batch_size=args.batch_size, num_workers=args.num_workers)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    loss_fn = nn.CrossEntropyLoss()
    history, best, best_epoch = [], -1.0, None
    WEIGHTS.parent.mkdir(exist_ok=True)

    for epoch in range(1, args.epochs + 1):
        started, losses = time.time(), []
        model.train()
        for x, y in train:
            opt.zero_grad()
            loss = loss_fn(model(x.to(device)), y.to(device))
            loss.backward(); opt.step(); losses.append(float(loss))
        validation = classification_metrics(*predictions(model, val, device))
        history.append({'epoch': epoch, 'train_loss': float(np.mean(losses)), 'validation': validation,
                        'seconds': round(time.time() - started, 1)})
        print(f'Epoch {epoch}: train loss {np.mean(losses):.4f} ({history[-1]["seconds"]:.0f} s)\n'
              + format_metrics(validation))
        if validation['macro_f1'] > best:
            best, best_epoch = validation['macro_f1'], epoch
            export(model, WEIGHTS)
            print(f'  saved best checkpoint (validation macro F1 {best:.3f})')

    # Held-out test set, evaluated once with the saved checkpoint (the file inference will load).
    fitted = torch.jit.load(str(WEIGHTS), map_location='cpu').eval()
    test = DataLoader(sets['test'], batch_size=args.batch_size, num_workers=args.num_workers)
    metrics = classification_metrics(*predictions(fitted, test, 'cpu'))
    metrics['split'] = 'test'
    print('Held-out test:\n' + format_metrics(metrics))
    METRICS.parent.mkdir(exist_ok=True)
    METRICS.write_text(json.dumps(metrics, indent=2))
    WEIGHTS.with_suffix('.json').write_text(json.dumps({
        'model': 'X3D-XS (pytorchvideo, Kinetics-400 pretrained) fine-tuned for normal vs violent',
        'created_at': datetime.now(timezone.utc).isoformat(), 'device': device,
        'input': {'frames': FRAMES, 'spacing_seconds': SPACING_SECONDS, 'size': [160, 160]},
        'class_order': list(CLASSES), 'epochs': args.epochs, 'best_epoch': best_epoch,
        'batch_size': args.batch_size, 'learning_rate': args.lr, 'seed': args.seed,
        'limit_per_class': args.limit_per_class,
        'split_counts': {s: d.counts() for s, d in sets.items()},
        'validation_history': history, 'test_metrics': metrics}, indent=2))
    print(f'Wrote {WEIGHTS}, {WEIGHTS.with_suffix(".json")} and {METRICS}')


if __name__ == '__main__':
    main()
