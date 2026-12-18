import base64
import io
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from app.services.render_service import RenderService
from app.services.thumbnail_service import ThumbnailService


@pytest.fixture
def story():
    return {
        "thumbnail": {"text": "Never Whistle Here", "accent": "Whistle", "image_prompt": "close-up of a miner's pale face"},
        "key_visual": {"image_prompt": "a dark mine", "word_index": 10},
    }


def _service(tmp_path, account_id="acc", api_token="tok"):
    return ThumbnailService(
        RenderService(output_dir=str(tmp_path)), account_id, api_token,
        "@cf/black-forest-labs/flux-1-schnell", str(tmp_path),
    )


def _png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (1024, 1024), (90, 30, 30)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _response(status=200, payload=None):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload if payload is not None else {}
    return resp


def _cf_ok():
    return _response(200, {"success": True, "result": {"image": _png_b64()}})


def _make_clip(path: Path, source: str) -> Path:
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"{source}:size=360x640:rate=10" if "=" in source else f"{source}=size=360x640:rate=10",
        "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(path),
    ], check=True, capture_output=True)
    return path


def test_cloudflare_background_is_used(tmp_path, story):
    with patch("app.services.thumbnail_service.requests.post", return_value=_cf_ok()) as post:
        r = _service(tmp_path).build(story, [], [], "7")
    assert r.source == "cloudflare"
    assert Path(r.thumbnail).name == "7_thumb.jpg" and Path(r.thumbnail).exists()
    assert Path(r.background).name == "7_thumb_bg.jpg" and Path(r.background).exists()
    url = post.call_args.args[0]
    assert url == "https://api.cloudflare.com/client/v4/accounts/acc/ai/run/@cf/black-forest-labs/flux-1-schnell"
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer tok"
    assert "close-up of a miner's pale face" in post.call_args.kwargs["json"]["prompt"]


@pytest.mark.parametrize("response", [
    _response(429, {"success": False}),
    _response(200, {"success": False, "errors": [{"message": "quota"}]}),
    _response(200, {"success": True, "result": {"image": "not-base64!"}}),
    _response(200, {"success": True, "result": {}}),
])
def test_cloudflare_failure_falls_back_to_stock_frame(tmp_path, story, response):
    clip = _make_clip(tmp_path / "c.mp4", "testsrc")
    with patch("app.services.thumbnail_service.requests.post", return_value=response):
        r = _service(tmp_path).build(story, [str(clip)], [{"path": str(clip), "word_index": 0}], "7")
    assert r.source == "stock"


def test_cloudflare_exception_falls_back_to_stock_frame(tmp_path, story):
    clip = _make_clip(tmp_path / "c.mp4", "testsrc")
    with patch("app.services.thumbnail_service.requests.post", side_effect=TimeoutError("slow")):
        r = _service(tmp_path).build(story, [str(clip)], [], "7")
    assert r.source == "stock"


def test_no_credentials_never_calls_cloudflare(tmp_path, story):
    clip = _make_clip(tmp_path / "c.mp4", "testsrc")
    with patch("app.services.thumbnail_service.requests.post") as post:
        r = _service(tmp_path, account_id="", api_token="").build(story, [str(clip)], [], "7")
    post.assert_not_called()
    assert r.source == "stock"


def test_stock_prefers_sharp_frame_over_black_clip(tmp_path, story):
    black = _make_clip(tmp_path / "b.mp4", "color=c=black")
    sharp = _make_clip(tmp_path / "s.mp4", "testsrc")
    r = _service(tmp_path, account_id="").build(story, [str(black), str(sharp)], [], "7")
    assert Image.open(r.background).convert("L").getextrema()[1] > 100


def test_stock_prefers_the_clip_under_the_key_visual(tmp_path, story):
    first = _make_clip(tmp_path / "first.mp4", "testsrc")
    key = _make_clip(tmp_path / "key.mp4", "testsrc2")
    svc = _service(tmp_path, account_id="")
    with patch.object(svc, "_frame_at", wraps=svc._frame_at) as frame_at:
        svc.build(story, [str(first), str(key)], [
            {"path": str(first), "word_index": 0}, {"path": str(key), "word_index": 8},
        ], "7")
    assert {Path(c.args[0]).name for c in frame_at.call_args_list} == {"key.mp4"}


def test_returns_none_without_text_or_without_any_background(tmp_path, story):
    assert _service(tmp_path).build({**story, "thumbnail": None}, [], [], "7") is None
    assert _service(tmp_path, account_id="").build(story, [str(tmp_path / "missing.mp4")], [], "7") is None


def test_part_is_passed_to_renderer(tmp_path, story):
    svc = _service(tmp_path, account_id="")
    svc.renderer = MagicMock()
    svc._stock_background = MagicMock(return_value=str(tmp_path / "bg.jpg"))
    svc.build(story, ["x.mp4"], [], "7", part=2)
    assert svc.renderer.render_thumbnail.call_args.kwargs["part"] == 2
