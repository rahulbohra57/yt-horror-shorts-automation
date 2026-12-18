"""Custom Shorts thumbnails: a free AI background (Cloudflare Workers AI) or the best stock frame.

Every failure is logged and returns None, so a thumbnail can never block a video.
"""
import base64
import io
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

import requests
from PIL import Image, ImageFilter, ImageStat

logger = logging.getLogger(__name__)

_CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
_STYLE = (
    "Dark horror film still, extreme close-up, single subject centered and filling the frame, "
    "low-key side light, deep shadows, no text, no watermark, no recognizable real people. "
)
_SAMPLE_POINTS = (0.2, 0.4, 0.6, 0.8)
_MIN_BRIGHTNESS, _MAX_BRIGHTNESS = 15, 170


class ThumbnailResult(NamedTuple):
    background: str   # clean, text-free image for the opening still
    thumbnail: str    # final JPEG to upload
    source: str       # "cloudflare" or "stock"


class ThumbnailService:
    def __init__(self, renderer, account_id: str, api_token: str, model: str, output_dir: str):
        self.renderer = renderer
        self.account_id = account_id
        self.api_token = api_token
        self.model = model
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def build(
        self, story: dict, video_paths: list[str], scene_clips: list[dict], job_id: str, part: int | None = None,
    ) -> ThumbnailResult | None:
        thumb = story.get("thumbnail")
        if not thumb:
            return None
        try:
            bg_path = self.output_dir / f"{job_id}_thumb_bg.jpg"
            source = "cloudflare"
            background = self._cloudflare_background(thumb.get("image_prompt", ""), bg_path)
            if not background:
                source = "stock"
                key_index = (story.get("key_visual") or {}).get("word_index", 0)
                background = self._stock_background(video_paths, scene_clips, key_index, bg_path)
            if not background:
                logger.warning(f"[{job_id}] No thumbnail background available; skipping thumbnail")
                return None
            out = str(self.output_dir / f"{job_id}_thumb.jpg")
            self.renderer.render_thumbnail(background, thumb["text"], thumb.get("accent", ""), out, part=part)
            logger.info(f"[{job_id}] Thumbnail built from {source} background: {out}")
            return ThumbnailResult(background=background, thumbnail=out, source=source)
        except Exception as e:
            logger.warning(f"[{job_id}] Thumbnail failed (non-fatal): {str(e)[:200]}")
            return None

    def _cloudflare_background(self, prompt: str, out: Path) -> str | None:
        if not (self.account_id and self.api_token and prompt.strip()):
            return None
        try:
            resp = requests.post(
                _CLOUDFLARE_URL.format(account=self.account_id, model=self.model),
                headers={"Authorization": f"Bearer {self.api_token}"},
                json={"prompt": _STYLE + prompt.strip(), "steps": 8},
                timeout=90,
            )
            if resp.status_code // 100 != 2:
                logger.warning(f"Cloudflare image request failed with HTTP {resp.status_code}")
                return None
            payload = resp.json()
            image = (payload.get("result") or {}).get("image") if payload.get("success", True) else None
            if not image:
                logger.warning(f"Cloudflare returned no image: {str(payload.get('errors'))[:200]}")
                return None
            Image.open(io.BytesIO(base64.b64decode(image, validate=True))).convert("RGB").save(out, "JPEG", quality=95)
            return str(out)
        except Exception as e:
            logger.warning(f"Cloudflare image generation failed: {type(e).__name__}: {str(e)[:150]}")
            return None

    def _stock_background(
        self, video_paths: list[str], scene_clips: list[dict], key_index: int, out: Path,
    ) -> str | None:
        preferred = None
        for clip in scene_clips or []:
            if int(clip.get("word_index", 0)) <= key_index:
                if preferred is None or clip["word_index"] >= preferred["word_index"]:
                    preferred = clip
        candidates = ([preferred["path"]] if preferred else []) + [p for p in video_paths if not preferred or p != preferred["path"]]

        best_score, best_frame = 0.0, None
        with tempfile.TemporaryDirectory() as tmp:
            for n, path in enumerate(candidates):
                for frame in self._frames(path, Path(tmp), n):
                    score = self._score(frame)
                    if score > best_score:
                        best_score, best_frame = score, frame.copy()
                if preferred and n == 0 and best_frame is not None:
                    break
        if best_frame is None:
            return None
        best_frame.convert("RGB").save(out, "JPEG", quality=95)
        return str(out)

    def _frames(self, path: str, tmp: Path, n: int) -> list:
        if Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            try:
                return [Image.open(path)]
            except Exception:
                return []
        try:
            duration = self.renderer._get_duration(path)
        except Exception:
            return []
        frames = []
        for i, point in enumerate(_SAMPLE_POINTS):
            frame = self._frame_at(path, duration * point, tmp / f"f{n}_{i}.png")
            if frame is not None:
                frames.append(frame)
        return frames

    @staticmethod
    def _frame_at(path: str, seconds: float, out: Path):
        result = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-ss", f"{seconds:.2f}", "-i", path, "-frames:v", "1", "-y", str(out)],
            capture_output=True,
        )
        if result.returncode != 0 or not out.exists():
            return None
        return Image.open(out)

    @staticmethod
    def _score(frame) -> float:
        """Sharp, mid-exposure frames score highest; black or blown-out frames score 0."""
        gray = frame.convert("L")
        if not _MIN_BRIGHTNESS <= ImageStat.Stat(gray).mean[0] <= _MAX_BRIGHTNESS:
            return 0.0
        return ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0]
