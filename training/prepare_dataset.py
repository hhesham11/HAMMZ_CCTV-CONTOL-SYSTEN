"""Validate and split the original RLVS videos (not extracted clips). Run once on a clean destination.

    python -m training.prepare_dataset --source "$HOME/Downloads/RLVS"

Leakage protection:
  * byte-identical duplicates are removed (SHA-256);
  * a file whose identical bytes appear under BOTH labels is a labelling error in the source:
    every copy is excluded (never assigned to either class) and listed in the output;
  * near-duplicates (re-encoded / resized copies of the same footage) are grouped with a
    coarse visual fingerprint, and a whole group always goes to the same split;
  * the split is seeded and recorded in <destination>/split_manifest.json.
Videos that cannot be opened or are too short for one clip are skipped and listed.
"""
import argparse, hashlib, json, random, shutil
from pathlib import Path
import cv2
import numpy as np
from training.clips import VIDEO_SUFFIXES, FRAMES, SPACING_SECONDS, video_info

ALIASES = {'violent': {'violence', 'violent', 'fight', 'fights'},
           'normal': {'nonviolence', 'nonviolent', 'normal', 'nonfight', 'nonfights'}}


def fingerprint(path, samples=8, size=12):
    """Average-hash of evenly spaced frames; None if the video cannot be decoded."""
    info = video_info(path)
    if info is None:
        return None, 0, 0
    cap = cv2.VideoCapture(str(path))
    index = 0
    try:
        while cap.grab():
            index += 1
        total = index
        if total < 1:
            return None, 0, info['fps']
        wanted = set(np.linspace(0, total - 1, samples).round().astype(int).tolist())
    finally:
        cap.release()
    cap = cv2.VideoCapture(str(path)); bits, index = [], 0
    try:
        while index <= max(wanted) and cap.grab():
            if index in wanted:
                ok, frame = cap.retrieve()
                if ok:
                    small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (size, size), interpolation=cv2.INTER_AREA)
                    bits.append((small > small.mean()).ravel())
            index += 1
    finally:
        cap.release()
    return (np.concatenate(bits) if bits else None), total, info['fps']


def group_near_duplicates(prints, max_fraction):
    """Union-find over items whose fingerprints differ in at most max_fraction of bits."""
    parent = list(range(len(prints)))
    if max_fraction <= 0:
        return parent
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i in range(len(prints)):
        for j in range(i + 1, len(prints)):
            a, b = prints[i], prints[j]
            if a is not None and b is not None and a.shape == b.shape and np.mean(a != b) <= max_fraction:
                parent[find(i)] = find(j)
    return [find(i) for i in range(len(prints))]


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def label_of(path, source):
    parts = {''.join(c for c in part.lower() if c.isalnum()) for part in path.relative_to(source).parts[:-1]}
    matches = [k for k, v in ALIASES.items() if parts & v]
    if len(matches) != 1:
        raise ValueError(f'Cannot infer class for {path}; place source files in Violence and NonViolence folders')
    return matches[0]


CONFLICT = 'identical file appears under both labels'


def prepare(source, destination, near_duplicate_fraction=0.08, seed=42):
    if any(p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES for p in destination.rglob('*')):
        raise ValueError('Destination already contains videos; use a new empty directory.')
    files = [(p, label_of(p, source)) for p in sorted(source.rglob('*'))
             if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES]
    print(f'Found {len(files)} video file(s); computing checksums...', flush=True)
    files = [(p, label, sha256(p)) for p, label in files]
    labels = {}
    for _, label, digest in files:
        labels.setdefault(digest, set()).add(label)
    # The same bytes filed under both classes is a labelling error in the source; neither label can be trusted,
    # so every copy is excluded instead of picking one.
    conflicting = {d for d, found in labels.items() if len(found) > 1}
    seen, grouped, skipped = set(), {k: [] for k in ALIASES}, []
    for index, (p, label, digest) in enumerate(files, 1):
        if index % 100 == 0:
            print(f'  checked {index}/{len(files)}', flush=True)
        if digest in conflicting:
            skipped.append({'file': str(p), 'reason': CONFLICT}); continue
        if digest in seen:
            skipped.append({'file': str(p), 'reason': 'exact duplicate'}); continue
        seen.add(digest)
        bits, total, fps = fingerprint(p)
        needed = (FRAMES - 1) * max(1, round(fps * SPACING_SECONDS)) + 1 if fps else 1
        if bits is None or total < min(needed, FRAMES):
            skipped.append({'file': str(p), 'reason': 'unreadable or fewer frames than one clip'}); continue
        grouped[label].append({'path': p, 'digest': digest, 'bits': bits, 'frames': total})
    for label, items in grouped.items():
        if len(items) < 7:
            raise ValueError(f'Insufficient readable {label} videos ({len(items)})')
    rng, manifest = random.Random(seed), {'seed': seed, 'near_duplicate_fraction': near_duplicate_fraction, 'skipped': skipped, 'files': []}
    print('Grouping near-duplicates and copying videos...', flush=True)
    for label in ('violent', 'normal'):
        items = grouped[label]
        roots = group_near_duplicates([i['bits'] for i in items], near_duplicate_fraction)
        groups = {}
        for item, root in zip(items, roots):
            groups.setdefault(root, []).append(item)
        order = list(groups.values()); rng.shuffle(order)
        n = len(items); train_target = int(.7 * n); val_target = train_target + int(.15 * n)
        placed, counts = 0, {'train': 0, 'validation': 0, 'test': 0}
        for group_id, group in enumerate(order):
            split = 'train' if placed < train_target else 'validation' if placed < val_target or not counts['validation'] else 'test'
            placed += len(group); counts[split] += len(group)
            folder = destination / split / label; folder.mkdir(parents=True, exist_ok=True)
            for item in group:
                name = item['digest'][:20] + item['path'].suffix.lower()
                shutil.copy2(item['path'], folder / name)
                manifest['files'].append({'split': split, 'label': label, 'file': name, 'source': str(item['path']),
                                          'sha256': item['digest'], 'group': f'{label}-{group_id}', 'group_size': len(group)})
        for split, count in counts.items():
            print(split, label, count)
        if not all(counts.values()):
            raise ValueError(f'{label}: a split is empty {counts}; add videos or lower --near-duplicate-fraction')
        print(f'{label}: {sum(len(g) > 1 for g in order)} near-duplicate group(s) kept within one split')
    if skipped:
        reasons = {}
        for s in skipped:
            reasons[s['reason']] = reasons.get(s['reason'], 0) + 1
        print(f'Skipped {len(skipped)} file(s): ' + ', '.join(f'{n} {r}' for r, n in sorted(reasons.items())))
        for s in skipped:
            if s['reason'] == CONFLICT:
                print(f'  excluded (labelled both ways): {s["file"]}')
        print('Details are in split_manifest.json')
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'split_manifest.json').write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--destination', type=Path, default=Path('datasets/incidents'))
    p.add_argument('--near-duplicate-fraction', type=float, default=0.08,
                   help='max fraction of differing fingerprint bits for two videos to be grouped (0 disables)')
    a = p.parse_args()
    prepare(a.source, a.destination, a.near_duplicate_fraction)
