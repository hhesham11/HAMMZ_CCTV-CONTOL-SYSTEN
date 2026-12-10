"""Runs where the training tools are installed (requirements-training.txt); skipped elsewhere.

Checks that the X3D model built for training can be saved as TorchScript (the format the backend loads
without pytorchvideo) and that the saved file gives the same outputs. Uses random weights: no download.
"""
import pytest

torch = pytest.importorskip('torch')
pytest.importorskip('pytorchvideo')

from pytorchvideo.layers.swish import Swish
from training.train_incident import build_model, export, FRAMES


def test_silu_is_the_same_function_as_swish():
    x = torch.randn(1000, requires_grad=True)
    y = x.detach().clone().requires_grad_(True)
    a, b = Swish()(x), torch.nn.SiLU()(y)
    assert torch.allclose(a, b, atol=1e-6)
    a.sum().backward(); b.sum().backward()
    assert torch.allclose(x.grad, y.grad, atol=1e-6)


def test_model_exports_and_reloads_with_identical_outputs(tmp_path):
    model = build_model(pretrained=False).eval()
    assert not any(isinstance(m, Swish) for m in model.modules())
    path = tmp_path / 'x3d.pt'
    export(model, path)
    loaded = torch.jit.load(str(path), map_location='cpu').eval()
    for batch in (1, 3):
        x = torch.randn(batch, 3, FRAMES, 160, 160)
        with torch.no_grad():
            out = loaded(x)
            assert out.shape == (batch, 2)
            assert torch.allclose(out, model(x), atol=1e-4, rtol=1e-3)
    assert not (tmp_path / 'x3d.pt.tmp').exists()
