"""Re-evaluate the saved X3D checkpoint on a dataset split, without retraining.

    python -m training.evaluate_incident --split test
    python -m training.evaluate_incident --split validation --data datasets/incidents

Writes outputs/incident_eval_<split>.json. Uses the same clip sampling and preprocess()
as training, and the same TorchScript file the backend loads for inference.
"""
import argparse, json
from pathlib import Path
import torch
from torch.utils.data import DataLoader
from training.train_incident import Clips, predictions, WEIGHTS
from training.metrics import classification_metrics, format_metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--split', choices=['train', 'validation', 'test'], default='test')
    parser.add_argument('--data', type=Path, default=Path('datasets/incidents'))
    parser.add_argument('--weights', type=Path, default=WEIGHTS)
    parser.add_argument('--batch-size', type=int, default=4)
    args = parser.parse_args()
    if not args.weights.exists():
        raise SystemExit(f'{args.weights} not found: train the model first (python -m training.train_incident)')
    model = torch.jit.load(str(args.weights), map_location='cpu').eval()
    data = Clips(args.data / args.split)
    metrics = classification_metrics(*predictions(model, DataLoader(data, batch_size=args.batch_size), 'cpu'))
    metrics.update(split=args.split, weights=str(args.weights))
    print(f'{args.split}: {data.counts()}\n' + format_metrics(metrics))
    out = Path('outputs') / f'incident_eval_{args.split}.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(metrics, indent=2))
    print('Wrote', out)


if __name__ == '__main__':
    main()
