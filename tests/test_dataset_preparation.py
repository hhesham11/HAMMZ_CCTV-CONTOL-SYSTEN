import json
import cv2
import numpy as np
import hashlib
from training.prepare_dataset import prepare, CONFLICT

def write_video(path, seed, size=(64, 48), frames=20):
    rng = np.random.default_rng(seed)
    pattern = rng.integers(0, 255, (6, 8, 3), dtype=np.uint8)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), 10, size)
    for i in range(frames):
        frame = cv2.resize(np.roll(pattern, i // 5, axis=1), size, interpolation=cv2.INTER_NEAREST)
        writer.write(frame)
    writer.release()

def test_split_validates_and_avoids_leakage(tmp_path):
    source, dest = tmp_path / 'source', tmp_path / 'dest'
    for c, label in enumerate(('Violence', 'NonViolence')):
        folder = source / label; folder.mkdir(parents=True)
        for i in range(10): write_video(folder / f'{i}.mp4', seed=100 * c + i)
        write_video(folder / 'near_copy_of_0.mp4', seed=100 * c, size=(96, 72))   # same footage, re-encoded larger
        (folder / 'exact_copy_of_1.mp4').write_bytes((folder / '1.mp4').read_bytes())
        (folder / 'broken.mp4').write_bytes(f'not a video {label}'.encode())
    manifest = prepare(source, dest)
    for label in ('normal', 'violent'):
        counts = [len(list((dest / s / label).glob('*.mp4'))) for s in ('train', 'validation', 'test')]
        assert sum(counts) == 11 and all(counts), counts
    groups = {}
    for f in manifest['files']: groups.setdefault(f['group'], set()).add(f['split'])
    assert all(len(splits) == 1 for splits in groups.values())          # no group spans two splits
    near = [f for f in manifest['files'] if f['source'].endswith('near_copy_of_0.mp4')]
    assert len(near) == 2 and all(f['group_size'] == 2 for f in near)
    reasons = sorted(s['reason'] for s in manifest['skipped'])
    assert reasons.count('exact duplicate') == 2 and len(reasons) == 4
    assert json.loads((dest / 'split_manifest.json').read_text())['seed'] == 42


def test_file_labelled_both_ways_is_excluded_from_both_classes(tmp_path, capsys):
    source, dest = tmp_path / 'source', tmp_path / 'dest'
    for c, label in enumerate(('Violence', 'NonViolence')):
        folder = source / label; folder.mkdir(parents=True)
        for i in range(10): write_video(folder / f'{i}.mp4', seed=100 * c + i)
    write_video(source / 'Violence' / 'clip.mp4', seed=999)
    (source / 'NonViolence' / 'clip_copy.mp4').write_bytes((source / 'Violence' / 'clip.mp4').read_bytes())
    digest = hashlib.sha256((source / 'Violence' / 'clip.mp4').read_bytes()).hexdigest()
    manifest = prepare(source, dest)                                     # must not raise
    assert sorted(s['reason'] for s in manifest['skipped']) == [CONFLICT, CONFLICT]
    assert digest not in {f['sha256'] for f in manifest['files']}
    assert not [p for p in dest.rglob('*.mp4') if p.name.startswith(digest[:20])]
    for label in ('normal', 'violent'):
        assert sum(len(list((dest / s / label).glob('*.mp4'))) for s in ('train', 'validation', 'test')) == 10
    assert 'excluded (labelled both ways)' in capsys.readouterr().out
