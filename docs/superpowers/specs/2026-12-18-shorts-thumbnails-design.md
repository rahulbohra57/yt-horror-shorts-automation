# Shorts Thumbnails — Design

Date: 2026-12-18
Size: small change (one new service, edits to render, upload and pipeline)

## Why

On the channel's Shorts grid, YouTube picks a mid-video frame as the thumbnail. What
people see is a caption fragment ("A NARROW", "WALKING HOME", "CHILDREN, ONE") over
off-topic stock footage (a smiling baby, milk pouring, a sunny village). The hook card
we draw on the first frame almost never becomes the thumbnail. Thumbnails "don't make
sense and aren't catchy", so the grid gets no clicks.

## Goals

- Every Short gets a purpose-made 9:16 thumbnail in the common horror-Shorts style:
  one scary subject filling the frame (an extreme close-up of the creature, figure or
  terrified victim), darkened, with 2-4 huge words that make sense on their own and one
  word in blood red.
- It is uploaded as the Short's custom thumbnail through the YouTube API.
- Completely free: AI backgrounds come from Cloudflare Workers AI's free daily allowance
  (2 images a day, about 1% of it).
- The thumbnail image is also what viewers see behind the hook card in the first
  seconds, so the thumbnail and the opening match.

## Non-goals

- Fixing off-topic stock footage inside the video (separate follow-up).
- Changing the Gemini AI stills feature (`AI_STILLS_ENABLED`); it stays as is.
- A/B testing thumbnails.

## Anti-goals (a failure even if it works)

- A thumbnail failure, Cloudflare outage or YouTube 403 ever blocks or fails an upload.
- Any paid API call made by default.
- Text that is unreadable at grid size, or another meaningless word fragment.
- Thumbnail words that only make sense with a kicker or the story (like "IT IS TOO FAST").
- A wide, busy scene where nothing reads as the threat at grid size.

## Approaches considered

- A. AI-painted background (Gemini) + API upload. Best image, about $0.039 per image. Rejected: not free.
- B. Stock-frame background + API upload. Free, but backgrounds stay generic.
- C. Pick a frame by hand in the YouTube app daily. Manual, still stock. Rejected.
- **Chosen: Cloudflare Workers AI background (free) with B's stock frame as automatic
  fallback, uploaded through `thumbnails.set`.**

## Design

0. **Story engine: a `thumbnail` packaging field.** Gemini returns
   `"thumbnail": {"text": "", "accent": "", "image_prompt": ""}`:
   - `text`: 2-4 words that name the threat or the rule and make sense with no context
     (NEVER WHISTLE HERE, THE REDCAP IS HUNGRY). Not a fragment, never needs a kicker.
   - `accent`: the one word of `text` shown in red.
   - `image_prompt`: an extreme close-up of one subject (the creature, the figure, or the
     terrified victim's face) centered and filling the frame, no text, no recognizable
     real people. AI-generated faces are fine.
   - Cleaned in code like `hook_card`. If missing or invalid, fall back to `hook_card` /
     `hook_accent` and the `key_visual` prompt.

1. **`app/services/thumbnail_service.py`** (new). `build(story, scene_clips, job_id) -> path | None`:
   - Background, first choice: Cloudflare Workers AI text-to-image with
     `thumbnail.image_prompt` plus a fixed dark-horror close-up style prefix (single
     subject, centered, no text, no real people). Model from `CLOUDFLARE_IMAGE_MODEL`, default `@cf/black-forest-labs/flux-1-schnell`.
   - Background, fallback: a frame from the Pexels clips, preferring the clip under the
     key_visual moment, chosen for sharpness and contrast, not blown out.
   - Compose at 1080x1920: dark grade + vignette, then `thumbnail.text` in huge type with
     the accent word in red and the red bar, reusing the render's hook-card drawing. No
     kicker on the thumbnail.
   - Safe zone: subject and text stay inside the central area that survives a 4:5 crop
     (YouTube crops Shorts thumbnails differently on Home and the channel grid) and clear
     of the bottom feed UI.
   - Series episodes get a "PART N" badge (red box, white text) inside the safe zone, so
     the four parts read as one series on the channel grid.
   - Save as JPEG under 2 MB to `OUTPUT_DIR/<job_id>_thumb.jpg`. Every failure is logged
     and returns `None`.
2. **Render**: when a thumbnail background exists, the hook card's 2.5 s plays over that
   background (slow push-in) instead of the first stock clip; then footage starts as today.
   The video's hook card keeps its kicker; only the uploaded thumbnail drops it.
3. **`YouTubeService.set_thumbnail(video_id, path)`**: wait until YouTube finishes
   processing the upload, then call `thumbnails.set`. A 403 (channel not eligible) or any
   other error is logged and ignored.
4. **Pipeline**: build the thumbnail after footage is fetched, pass it to render, and
   call `set_thumbnail` after upload. Telegram gets the thumbnail image with the upload
   notice, so it can be set by hand if YouTube refused.
5. **Config**: `THUMBNAILS_ENABLED` (default true), `CLOUDFLARE_ACCOUNT_ID`,
   `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_IMAGE_MODEL`. Without Cloudflare credentials the
   stock-frame fallback is used. Add the secrets to `scheduled_uploads.yml`.
6. **Tests**: `thumbnail` field parsing and fallback to hook_card, PART badge on series
   episodes only, text inside the safe zone, composition output size/format, Cloudflare success and failure (mocked),
   fallback path, `set_thumbnail` 403 being non-fatal, pipeline continuing when the
   thumbnail fails. Update CLAUDE.md.

## Basis

Matches common horror-Shorts thumbnail practice: one focal subject (often a face) filling
the frame, 2-4 legible words, high contrast against YouTube's dark UI, and a strong first
frame since the Shorts feed shows the video rather than the thumbnail. These come from
creator-tool guides, not independent data; judge by the channel's own click-through
after a couple of weeks.

## Left to the builder

- Whether the Cloudflare model returns portrait directly or a square to crop; pick the
  free model that gives the best portrait result within the allowance.
- How to wait for YouTube processing (poll `videos.list` processingDetails if the token's
  scopes allow it, otherwise a bounded wait and retry).
- Exact frame-scoring heuristic for the stock fallback.
