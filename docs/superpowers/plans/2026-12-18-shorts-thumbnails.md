# Shorts Thumbnails Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Short gets a purpose-made 9:16 horror thumbnail (one scary close-up subject, 2-4 self-explanatory words, one red word, PART badge on series), uploaded with `thumbnails.set` and reused as the video's opening background.

**Architecture:** Gemini returns a new `thumbnail` packaging field. A new `ThumbnailService` gets a background from Cloudflare Workers AI (free) or, failing that, the best stock frame, and asks `RenderService.render_thumbnail` to compose the final JPEG. The pipeline passes the clean background to the render as the opening shot, then sets the thumbnail on YouTube after upload and sends it to Telegram. Every thumbnail step is non-fatal.

**Tech Stack:** Python 3, Pillow, ffmpeg, requests, httpx, google-api-python-client, pytest.

**Spec:** `docs/superpowers/specs/2026-12-18-shorts-thumbnails-design.md`

## Global Constraints

- Work on branch `feat/shorts-thumbnails` (create it from `main` before Task 1). Commit the spec and this plan in the first commit.
- No thumbnail failure may fail or block a pipeline run or an upload: every new public method catches its own exceptions, logs a warning, and returns `None`/`False`.
- No paid API call by default. Gemini image generation (`AI_STILLS_ENABLED`) is untouched.
- Cloudflare endpoint: `POST https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/run/{CLOUDFLARE_IMAGE_MODEL}`, header `Authorization: Bearer {CLOUDFLARE_API_TOKEN}`, body `{"prompt": ..., "steps": 8}`, image is base64 at `response["result"]["image"]`. Default model `@cf/black-forest-labs/flux-1-schnell`.
- Thumbnail file: 1080x1920 JPEG, under 2 MB, at `OUTPUT_DIR/<job_id>_thumb.jpg`; clean background at `OUTPUT_DIR/<job_id>_thumb_bg.jpg`.
- Safe zone (survives a 4:5 crop and clears feed UI): `THUMB_SAFE_ZONE = (90, 285, 990, 1635)` as (x0, y0, x1, y1). All text, the red bar and the badge stay inside it.
- Thumbnail text: 2-4 words, uppercase on the image, no kicker. Accent word in `_BLOOD_RED`.
- PART badge only on series episodes: text `PART {n}`.
- Run before each commit: `pytest tests/test_gemini_story_engine.py tests/test_render_service.py tests/test_render_timeline.py tests/test_pipeline.py tests/test_youtube_service.py tests/test_thumbnail_service.py -q` (the last file exists from Task 3).

## Review Focus

1. Cloudflare answers 200 with `"success": false`, a non-image body, or 429 when the daily free allowance is used up: fall back to the stock frame silently (test in Task 3).
2. Cloudflare returns a square 1024x1024 image: cover-crop to 1080x1920 centered, no stretching (test in Task 2).
3. A long word ("UNDERSTANDABLE") or apostrophes ("DON'T") in the thumbnail text: font shrinks until every line fits inside the safe zone; accent matching ignores punctuation (test in Task 2).
4. YouTube processing never reports finished: the wait is bounded by `wait_seconds`, then `thumbnails.set` is still attempted (test in Task 4).
5. No usable stock frame (every clip fails frame extraction) and no Cloudflare: `build` returns `None` and the pipeline renders exactly as today with no opening still (tests in Tasks 3 and 6).

---

### Task 1: `thumbnail` packaging field from Gemini

**Files:**
- Modify: `app/services/gemini_story_engine.py` (`StoryDraft` ~line 200, `generate()` return dict ~line 274, prompt built in `_call_gemini`: "### Packaging" / JSON shape ~lines 579-595, draft construction ~line 641, cleaners ~line 820)
- Test: `tests/test_gemini_story_engine.py`

**Interfaces:**
- Produces: `story["thumbnail"]: dict | None` with keys `text: str`, `accent: str`, `image_prompt: str`.
- Produces: `GeminiStoryEngine._clean_thumbnail(raw, hook_card: str, hook_accent: str, key_visual: dict | None) -> dict | None` (staticmethod).

- [ ] **Step 1: Write the failing tests**

```python
def test_clean_thumbnail_uses_gemini_fields():
    t = GeminiStoryEngine._clean_thumbnail(
        {"text": "Never Whistle Here", "accent": "whistle", "image_prompt": "Extreme close-up of a miner's pale face"},
        "It Hears You", "Hears", {"image_prompt": "wide mine", "word_index": 3},
    )
    assert t == {"text": "Never Whistle Here", "accent": "Whistle", "image_prompt": "Extreme close-up of a miner's pale face"}

def test_clean_thumbnail_falls_back_to_hook_card_and_key_visual():
    t = GeminiStoryEngine._clean_thumbnail({"text": "one two three four five"}, "Don't Open It", "Open", {"image_prompt": "a door", "word_index": 0})
    assert t == {"text": "Don't Open It", "accent": "Open", "image_prompt": "a door"}

def test_clean_thumbnail_none_without_any_text():
    assert GeminiStoryEngine._clean_thumbnail(None, "", "", None) is None

def test_call_gemini_asks_for_and_returns_thumbnail():
    # same setup as test_gemini_uses_niche_cta_pool; the model records the prompt and
    # returns DummyGeminiResponse's JSON plus a "thumbnail" object
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"horror": {"ctas": ["Follow. Another legend tomorrow night."]}}
    engine._model = RecordingModel(extra={"thumbnail": {"text": "It Calls Back", "accent": "calls", "image_prompt": "close-up of a cracked phone"}})
    draft = engine._call_gemini("horror", [])
    prompt = engine._model.prompts[0]
    assert '"thumbnail": {"text": "", "accent": "", "image_prompt": ""}' in prompt
    assert "extreme close-up" in prompt.lower()
    assert draft.thumbnail == {"text": "It Calls Back", "accent": "Calls", "image_prompt": "close-up of a cracked phone"}
```

`RecordingModel` is a small test double next to `DummyGeminiModel`: `generate_content(prompt, ...)` appends `prompt` to `self.prompts` and returns an object whose `.text` is `DummyGeminiResponse.text` merged with `extra`.

- [ ] **Step 2: Run them and confirm they fail**

Run: `pytest tests/test_gemini_story_engine.py -k thumbnail -v`
Expected: FAIL (`_clean_thumbnail` does not exist).

- [ ] **Step 3: Implement**
- Prompt, in "### Packaging" add: `"thumbnail"`: `"text"` is 2 to 4 words that name the threat or the rule and make sense to a stranger with no context, such as NEVER WHISTLE HERE or THE REDCAP IS HUNGRY, never a fragment that needs the story; `"accent"` is the one word of text to show in red; `"image_prompt"` is one sentence for an extreme close-up of a single subject (the creature, the figure, or the terrified victim's face), centered and filling the frame, dark and lit from one side, no text, no recognizable real people. Add `"thumbnail": {"text": "", "accent": "", "image_prompt": ""}` to the JSON shape.
- `_clean_thumbnail`: text cleaned with the same character filter as `_clean_hook_card` but valid only at 2-4 words. If invalid, use `hook_card` with `hook_accent`. Accent goes through `_clean_hook_accent` against the chosen text. `image_prompt` is the stripped string, else `key_visual["image_prompt"]`, else `""`. Return `None` when there is no text.
- `StoryDraft.thumbnail: dict | None = None`. Set it at draft construction from `parsed.get("thumbnail")`. Return it as `"thumbnail"` from `generate()`.

- [ ] **Step 4: Run tests and confirm they pass**

Run: the Global Constraints test command. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers app/services/gemini_story_engine.py tests/test_gemini_story_engine.py
git commit -m "feat: ask Gemini for standalone thumbnail text and close-up prompt"
```

---

### Task 2: Render: thumbnail composition and opening still

**Files:**
- Modify: `app/services/render_service.py`
- Test: `tests/test_render_timeline.py`

**Interfaces:**
- Produces: `RenderService.render_thumbnail(background_path: str, text: str, accent: str, out_path: str, part: int | None = None) -> str` (returns `out_path`, raises on failure; callers catch).
- Produces: `RenderService.render(..., opening_still: str = "")`, a new keyword argument.
- Produces: module constant `THUMB_SAFE_ZONE = (90, 285, 990, 1635)`.

- [ ] **Step 1: Write the failing tests**

```python
def _bright_bbox(path, threshold=60):
    img = Image.open(path).convert("L")
    return img.point(lambda v: 255 if v > threshold else 0).getbbox()

def test_thumbnail_is_1080x1920_jpeg_under_2mb(tmp_path):
    bg = tmp_path / "bg.png"; Image.new("RGB", (1024, 1024), (40, 40, 40)).save(bg)   # square, as Cloudflare returns
    out = _renderer(tmp_path).render_thumbnail(str(bg), "The Redcap Is Hungry", "hungry", str(tmp_path / "t.jpg"))
    img = Image.open(out)
    assert img.format == "JPEG" and img.size == (1080, 1920)
    assert Path(out).stat().st_size < 2 * 1024 * 1024

def test_thumbnail_text_and_badge_stay_in_safe_zone(tmp_path):
    bg = tmp_path / "bg.png"; Image.new("RGB", (1080, 1920), (0, 0, 0)).save(bg)
    for text in ["Don't Open It", "Understandable Unforgivable Unspeakable Things"]:
        out = _renderer(tmp_path).render_thumbnail(str(bg), text, "open", str(tmp_path / "t.jpg"), part=3)
        x0, y0, x1, y1 = _bright_bbox(out)
        sx0, sy0, sx1, sy1 = THUMB_SAFE_ZONE
        assert x0 >= sx0 and y0 >= sy0 and x1 <= sx1 and y1 <= sy1

def test_thumbnail_accent_word_and_part_badge_are_red(tmp_path):
    bg = tmp_path / "bg.png"; Image.new("RGB", (1080, 1920), (0, 0, 0)).save(bg)
    def red(path): return sum(1 for r, g, b in Image.open(path).convert("RGB").getdata() if r > 180 and g < 90 and b < 90)
    plain = _renderer(tmp_path).render_thumbnail(str(bg), "Don't Open It", "", str(tmp_path / "a.jpg"))
    accent = _renderer(tmp_path).render_thumbnail(str(bg), "Don't Open It", "open", str(tmp_path / "b.jpg"))
    badge = _renderer(tmp_path).render_thumbnail(str(bg), "Don't Open It", "", str(tmp_path / "c.jpg"), part=2)
    assert red(accent) > red(plain) * 2
    assert red(badge) > red(plain) * 1.5

def test_opening_still_replaces_first_seconds_and_keeps_total_length():
    shots = [("a.mp4", 4.0, "push_in"), ("b.mp4", 3.0, "pan_left")]
    out = RenderService._with_opening_still(shots, "bg.jpg", 2.5)
    assert out[0] == ("bg.jpg", 2.5, "push_in")
    assert abs(sum(d for _, d, _ in out) - 7.0) < 1e-6
    assert out[1][0] == "a.mp4" and abs(out[1][1] - 1.5) < 1e-6
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `pytest tests/test_render_timeline.py -k "thumbnail or opening_still" -v`
Expected: FAIL (methods do not exist).

- [ ] **Step 3: Implement**
- `render_thumbnail`:
  1. Cover-scale and center-crop the background to 1080x1920 (no stretching).
  2. Grade: brightness ×0.75, saturation ×0.7, contrast ×1.15, plus a radial vignette darkening the edges.
  3. Badge, if `part`: a `_BLOOD_RED` box with white `PART {part}`, top edge at `THUMB_SAFE_ZONE[1] + 15`.
  4. Text: uppercase, starting below the badge (or at `y0 + 95` without one). Font starts at 150 and drops in steps of 10 until every word fits within 900 px and the text wraps to at most 3 lines. Reuse `_wrap_to_width`, `_text_width` and `_bare_word` for the accent. Stroke 8. Then the red bar, as in `_render_hook_card`.
  5. Save as JPEG quality 90; if the file is 2 MB or more, re-save at 80.
- `_with_opening_still(shots, still, seconds) -> list` (staticmethod): consume `seconds` from the front of `shots`, trimming the shot it lands inside. If that shot's remainder is under 0.5 s, drop it and add the remainder to the still. Prepend `(still, seconds_or_more, "push_in")`.
- `render(..., opening_still="")` passes it to `_merge_and_crop_videos`. When set, that method applies `_with_opening_still(shots, opening_still, _HOOK_CARD_SECONDS)` after `_build_shot_list`. Images already cut through the `_is_image` path.

- [ ] **Step 4: Run tests and confirm they pass**

Run: the Global Constraints test command. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add app/services/render_service.py tests/test_render_timeline.py
git commit -m "feat: compose crop-safe thumbnails and open videos on the thumbnail still"
```

---

### Task 3: `ThumbnailService`: Cloudflare background with stock-frame fallback

**Files:**
- Create: `app/services/thumbnail_service.py`
- Modify: `app/core/config.py` (add `THUMBNAILS_ENABLED: bool = True`, `CLOUDFLARE_ACCOUNT_ID: str = ""`, `CLOUDFLARE_API_TOKEN: str = ""`, `CLOUDFLARE_IMAGE_MODEL: str = "@cf/black-forest-labs/flux-1-schnell"`)
- Test: `tests/test_thumbnail_service.py`

**Interfaces:**
- Consumes: `RenderService.render_thumbnail` (Task 2); `story["thumbnail"]` (Task 1); `story["key_visual"]["word_index"]`.
- Produces:
  ```python
  class ThumbnailResult(NamedTuple):
      background: str   # clean, text-free image for the opening still
      thumbnail: str    # final JPEG to upload
      source: str       # "cloudflare" or "stock"

  class ThumbnailService:
      def __init__(self, renderer: RenderService, account_id: str, api_token: str, model: str, output_dir: str): ...
      def build(self, story: dict, video_paths: list[str], scene_clips: list[dict], job_id: str, part: int | None = None) -> ThumbnailResult | None: ...
  ```

- [ ] **Step 1: Write the failing tests** (mock `requests.post`; make test clips with ffmpeg `lavfi` the way `tests/test_render_service.py::_make_test_video` does)

```python
def test_cloudflare_background_is_used(tmp_path, story):              # story fixture has thumbnail + key_visual
    with patch("app.services.thumbnail_service.requests.post", return_value=_cf_ok(png_bytes)):
        r = _service(tmp_path).build(story, [], [], "7")
    assert r.source == "cloudflare" and Path(r.thumbnail).name == "7_thumb.jpg" and Path(r.background).exists()

@pytest.mark.parametrize("response", [_cf_status(429), _cf_json({"success": False, "errors": [{"message": "quota"}]}), _cf_json({"result": {"image": "not-base64!"}})])
def test_cloudflare_failure_falls_back_to_stock_frame(tmp_path, story, response):
    clip = _make_clip(tmp_path / "c.mp4", "testsrc")
    with patch("app.services.thumbnail_service.requests.post", return_value=response):
        r = _service(tmp_path).build(story, [str(clip)], [{"path": str(clip), "word_index": 0}], "7")
    assert r.source == "stock"

def test_no_credentials_never_calls_cloudflare(tmp_path, story):
    clip = _make_clip(tmp_path / "c.mp4", "testsrc")
    with patch("app.services.thumbnail_service.requests.post") as post:
        r = _service(tmp_path, account_id="", api_token="").build(story, [str(clip)], [], "7")
    post.assert_not_called(); assert r.source == "stock"

def test_stock_prefers_sharp_frame_over_black_clip(tmp_path, story):
    black, sharp = _make_clip(tmp_path / "b.mp4", "color=c=black"), _make_clip(tmp_path / "s.mp4", "testsrc")
    r = _service(tmp_path, account_id="").build(story, [str(black), str(sharp)], [], "7")
    assert Image.open(r.background).convert("L").getextrema()[1] > 100

def test_returns_none_without_text_or_without_any_background(tmp_path, story):
    assert _service(tmp_path).build({**story, "thumbnail": None}, [], [], "7") is None
    assert _service(tmp_path, account_id="").build(story, [str(tmp_path / "missing.mp4")], [], "7") is None

def test_part_is_passed_to_renderer(tmp_path, story):
    svc = _service(tmp_path, account_id="")
    svc.renderer = MagicMock(); svc._stock_background = MagicMock(return_value=str(tmp_path / "bg.jpg"))
    svc.build(story, ["x.mp4"], [], "7", part=2)
    assert svc.renderer.render_thumbnail.call_args.kwargs["part"] == 2
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `pytest tests/test_thumbnail_service.py -v`
Expected: FAIL (module does not exist).

- [ ] **Step 3: Implement `app/services/thumbnail_service.py`**
- `_cloudflare_background(prompt: str, out: Path) -> str | None`:
  - Returns `None` at once when the credentials or prompt are empty.
  - Prompt prefix: `"Dark horror film still, extreme close-up, single subject centered and filling the frame, low-key side light, deep shadows, no text, no watermark, no recognizable real people. "`
  - `timeout=90`. Any non-2xx response, `success` false, missing image, or base64 or Pillow decode error → log a warning and return `None`. Log the HTTP status, never the token.
- `_stock_background(video_paths, scene_clips, key_index, out) -> str | None`:
  - Candidate order: the scene clip whose `word_index` is the largest that is ≤ `key_index`, then every other path. Image paths are taken as they are.
  - For each video, sample frames at 20/40/60/80 % of its duration with `ffmpeg -ss T -i path -frames:v 1`.
  - Score: variance of `ImageFilter.FIND_EDGES` on grayscale. Score is 0 when mean brightness is under 15 or over 170.
  - Keep the best frame. Stop early after the preferred clip if its best score is over 0. Return `None` if nothing scores above 0.
- `build`: return `None` if `story.get("thumbnail")` is falsy. Background = Cloudflare, else stock, saved to `<job_id>_thumb_bg.jpg`. Then call `renderer.render_thumbnail(bg, t["text"], t["accent"], <job_id>_thumb.jpg, part=part)`. Log the source. Wrap everything in a try/except that returns `None`.

- [ ] **Step 4: Run tests and confirm they pass**

Run: the Global Constraints test command. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add app/services/thumbnail_service.py app/core/config.py tests/test_thumbnail_service.py
git commit -m "feat: thumbnail backgrounds from Cloudflare Workers AI with stock-frame fallback"
```

---

### Task 4: `YouTubeService.set_thumbnail`

**Files:**
- Modify: `app/services/youtube_service.py`
- Test: `tests/test_youtube_service.py`

**Interfaces:**
- Produces: `YouTubeService.set_thumbnail(video_id: str, image_path: str, wait_seconds: int = 300) -> bool`: `True` only when `thumbnails.set` succeeded; never raises.

- [ ] **Step 1: Write the failing tests** (patch `app.services.youtube_service.sleep`; build `HttpError(MagicMock(status=403), b"forbidden")`)

```python
def test_set_thumbnail_waits_for_processing_then_sets(yt):
    svc = MagicMock()
    svc.videos.return_value.list.return_value.execute.side_effect = [
        {"items": [{"processingDetails": {"processingStatus": "processing"}}]},
        {"items": [{"processingDetails": {"processingStatus": "succeeded"}}]},
    ]
    with patch.object(yt, "_get_service", return_value=svc), patch("app.services.youtube_service.sleep"), \
         patch("app.services.youtube_service.MediaFileUpload"):
        assert yt.set_thumbnail("abc", "/tmp/t.jpg") is True
    assert svc.thumbnails.return_value.set.call_args.kwargs["videoId"] == "abc"

def test_set_thumbnail_403_returns_false(yt): ...          # thumbnails().set().execute raises 403 → False, no raise

def test_set_thumbnail_wait_is_bounded(yt):                 # list always "processing": total of sleep args <= wait_seconds, set still called
    ...

def test_set_thumbnail_still_tries_when_status_check_fails(yt):  # list raises HttpError 403 (scope) → set still called
    ...
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `pytest tests/test_youtube_service.py -k thumbnail -v`
Expected: FAIL.

- [ ] **Step 3: Implement**
- `_wait_until_processed(service, video_id, wait_seconds) -> None`:
  - Poll `videos().list(part="processingDetails", id=video_id)` every 15 s until `processingStatus` is `"succeeded"`, `"failed"` or `"terminated"`, or the time adds up to `wait_seconds`.
  - If the list call raises, sleep `min(60, wait_seconds)` once and return.
- `set_thumbnail`:
  - Call `_wait_until_processed`, then `thumbnails().set(videoId=..., media_body=MediaFileUpload(path, mimetype="image/jpeg")).execute()`.
  - On 5xx, retry up to 2 more times after 20 s each.
  - On 403, log `"Custom thumbnails not allowed for this channel yet; set it in the YouTube app"` and return `False`.
  - Any other error: log a warning and return `False`.

- [ ] **Step 4: Run tests and confirm they pass**

Run: the Global Constraints test command. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add app/services/youtube_service.py tests/test_youtube_service.py
git commit -m "feat: set custom Shorts thumbnail after YouTube finishes processing"
```

---

### Task 5: Telegram sends the thumbnail with the upload notice

**Files:**
- Modify: `app/services/telegram_service.py`
- Test: `tests/test_telegram_service.py` (create)

**Interfaces:**
- Produces: `TelegramService.send_photo(path: str, caption: str) -> None` (posts multipart to `https://api.telegram.org/bot{token}/sendPhoto`, `parse_mode=HTML`; never raises; falls back to `send(caption)` on error).
- Produces: `notify_uploaded(title, youtube_url, niche, thumbnail_path: str | None = None, thumbnail_set: bool | None = None)`.

- [ ] **Step 1: Write the failing tests** (patch `send` / `send_photo` with `AsyncMock`)
  - `test_notify_uploaded_with_thumbnail_sends_photo_and_status`: `send_photo` called once. Caption contains the title, the URL and `"Thumbnail set on YouTube"` when `thumbnail_set=True`, or `"Thumbnail not set: upload this image in the YouTube app"` when `False`.
  - `test_notify_uploaded_without_thumbnail_sends_text`: only `send` is called, with today's text.
  - `test_send_photo_disabled_without_token`: no HTTP call.
- [ ] **Step 2: Run and confirm they fail.** `pytest tests/test_telegram_service.py -v`
- [ ] **Step 3: Implement** as in the Interfaces block. Use `httpx.AsyncClient(timeout=30)` with `files={"photo": open(path, "rb")}` and `data={"chat_id", "caption", "parse_mode"}`.
- [ ] **Step 4: Run** the Global Constraints test command plus `tests/test_telegram_service.py`. Expected: all pass.
- [ ] **Step 5: Commit**

```bash
git add app/services/telegram_service.py tests/test_telegram_service.py
git commit -m "feat: send the thumbnail to Telegram with the upload notice"
```

---

### Task 6: Pipeline wiring, workflow and docs

**Files:**
- Modify: `app/services/pipeline.py`, `.github/workflows/scheduled_uploads.yml`, `CLAUDE.md`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `ThumbnailService.build` / `ThumbnailResult` (Task 3), `RenderService.render(opening_still=)` (Task 2), `YouTubeService.set_thumbnail` (Task 4), `TelegramService.notify_uploaded(..., thumbnail_path, thumbnail_set)` (Task 5).
- Produces: `Pipeline._build_thumbnail(job_id, story, video_paths, scene_clips, assignment) -> ThumbnailResult | None` and `Pipeline._publish_thumbnail(job_id, youtube_url, thumb) -> bool | None`.

- [ ] **Step 1: Write the failing tests** (construct `Pipeline` with the same patches as `test_run_forwards_allow_new_series_to_series_assignment`)
  - `test_build_thumbnail_passes_part_for_series_only`: with an assignment whose `episode_number=3`, `pipeline.thumbnails.build` is called with `part=3`; with `None`, it is called with `part=None`.
  - `test_build_thumbnail_swallows_errors`: `build` raises → returns `None`.
  - `test_build_thumbnail_none_when_disabled`: `pipeline.thumbnails = None` → `None`.
  - `test_publish_thumbnail_sets_on_youtube`: calls `youtube.set_thumbnail("abc123", thumb.thumbnail)` for URL `https://youtube.com/shorts/abc123` and returns its bool. Returns `None` without a thumb or video id. Returns `False` when `set_thumbnail` raises.
- [ ] **Step 2: Run and confirm they fail.** `pytest tests/test_pipeline.py -k thumbnail -v`
- [ ] **Step 3: Implement**
  1. In `__init__`, set `self.thumbnails = ThumbnailService(self.renderer, settings.CLOUDFLARE_ACCOUNT_ID, settings.CLOUDFLARE_API_TOKEN, settings.CLOUDFLARE_IMAGE_MODEL, settings.OUTPUT_DIR) if settings.THUMBNAILS_ENABLED else None`.
  2. In `run()`, after `_fetch_footage`, call `thumb = self._build_thumbnail(...)`. Pass `opening_still=thumb.background if thumb else ""` to `render`.
  3. After a successful upload, call `thumbnail_set = self._publish_thumbnail(job_id, youtube_url, thumb)` **before** `notify_uploaded`. Pass `thumbnail_path=thumb.thumbnail if thumb else None, thumbnail_set=thumbnail_set` to it.
  4. When `upload` is false, log the thumbnail path.
  5. In the workflow, add `CLOUDFLARE_ACCOUNT_ID: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}`, `CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}` and `THUMBNAILS_ENABLED: ${{ vars.THUMBNAILS_ENABLED || 'true' }}` to the "Run Scheduled Pipeline" env. They are **not** in the required-secrets check.
  6. In `CLAUDE.md`:
     - Functional flow: add a thumbnail step after Pexels.
     - Packaging: add the `thumbnail` field.
     - `render_service.py`: add `render_thumbnail` and the opening still.
     - New `thumbnail_service.py` section: Cloudflare, stock fallback, safe zone, PART badge.
     - `youtube_service.py`: add `set_thumbnail` and that a 403 means the channel isn't eligible.
     - Environment variables: add the four new ones.
     - Quality checklist: "Custom thumbnail set (or sent to Telegram to set by hand)".
- [ ] **Step 4: Run** `pytest -q`. Expected: everything passes, about 56 plus the new tests.
- [ ] **Step 5: Manual check.** Run `python _run_pipeline.py horror false`. Open `/tmp/shorts_output/<id>_thumb.jpg` and confirm:
  - one clear subject
  - 2–4 readable words, one in red
  - text inside the middle area
  - the log line says whether the background came from `cloudflare` or `stock`
  - the first 2.5 s of the MP4 shows that background behind the hook card
- [ ] **Step 6: Commit**

```bash
git add app/services/pipeline.py .github/workflows/scheduled_uploads.yml CLAUDE.md tests/test_pipeline.py
git commit -m "feat: build, render and publish a custom thumbnail for every Short"
```
