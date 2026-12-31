import asyncio
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

from PIL import Image

from app.services.pexels_service import PexelsService
from app.services.render_service import THUMB_SAFE_ZONE, RenderService
from app.services.tts_service import TTSService


def _renderer(tmp_path):
    return RenderService(output_dir=str(tmp_path))


def test_beats_follow_word_timings(tmp_path):
    timings = [{"word": f"w{i}", "offset": i * 0.5, "duration": 0.4} for i in range(40)]
    scenes = [{"path": "a.mp4", "word_index": 0}, {"path": "b.mp4", "word_index": 20}]
    beats = _renderer(tmp_path)._scene_beats(["a.mp4", "b.mp4"], scenes, timings, 20.0, 40)
    assert beats == [("a.mp4", 0.0, 10.0), ("b.mp4", 10.0, 20.0)]


def test_shots_cover_full_duration_and_quicken_near_the_end(tmp_path):
    renderer = _renderer(tmp_path)
    shots = renderer._build_shot_list([("a.mp4", 0.0, 40.0)], 40.0, 46.0)
    assert abs(sum(s[1] for s in shots) - 46.5) < 0.01
    body = shots[:-1]
    assert body[0][1] > body[-2][1]
    assert shots[-1][2] == "static"
    assert body[-2][2] == "push_in"


def test_camera_never_repeats_a_move_before_the_climax(tmp_path):
    shots = _renderer(tmp_path)._build_shot_list([("a.mp4", 0.0, 40.0)], 40.0, 40.0)
    early, at = [], 0.0
    for _, duration, move in shots:
        if at / 40.0 < 0.7:
            early.append(move)
        at += duration
    assert all(a != b for a, b in zip(early, early[1:]))


def test_source_cursor_avoids_replaying_frames(tmp_path):
    renderer = _renderer(tmp_path)
    cursors, durations = {}, {"a.mp4": 60.0}
    first = renderer._next_source_start("a.mp4", 4.0, cursors, durations)
    second = renderer._next_source_start("a.mp4", 4.0, cursors, durations)
    assert second >= first + 4.0


def test_every_word_gets_its_own_highlight_state(tmp_path):
    renderer = _renderer(tmp_path)
    renderer._get_duration = lambda _: 3.0
    timings = [
        {"word": "Run", "offset": 0.0, "duration": 0.3},
        {"word": "now", "offset": 0.4, "duration": 0.3},
        {"word": "Please", "offset": 1.0, "duration": 0.3},
    ]
    frames = renderer._caption_frames("Run now. Please", "a.mp3", timings)
    assert [(f[2], f[3]) for f in frames] == [
        (["Run", "now."], 0), (["Run", "now."], 1), (["Please"], 0),
    ]
    assert frames[0][1] == 0.4


def test_captions_do_not_run_across_sentences():
    words = [{"word": w, "offset": 0.0, "duration": 0.1} for w in ["Your", "name.", "Your", "own", "name."]]
    chunks = RenderService._group_caption_words(words)
    assert [[w["word"] for w in c] for c in chunks] == [["Your", "name."], ["Your", "own"], ["name."]]


def test_music_cuts_out_during_the_pause(tmp_path):
    expression = _renderer(tmp_path)._music_volume_expression({"story_end": 40.0, "cta_start": 41.1}, 45.0)
    assert "lt(t,41.100),0,0.05" in expression
    assert "lt(t,28.000)" in expression


def test_long_caption_words_are_all_kept(tmp_path):
    from PIL import ImageDraw
    renderer = _renderer(tmp_path)
    draw = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    words = "SOMETHING EXTRAORDINARILY TERRIBLE HAPPENED".split()
    lines = renderer._wrap_to_width(draw, words, renderer._load_font(112), 940)
    assert sorted(i for line in lines for i in line) == [0, 1, 2, 3]


def test_generated_track_is_transparent_outside_text(tmp_path):
    renderer = _renderer(tmp_path)
    path = tmp_path / "card.png"
    renderer._render_hook_card("It Knows Your Name", path)
    image = Image.open(path)
    assert image.size == (1080, 1920)
    assert image.getpixel((5, 1900))[3] == 0


def test_hook_card_paints_only_the_accent_word_red(tmp_path):
    renderer = _renderer(tmp_path)
    plain, accented = tmp_path / "plain.png", tmp_path / "accent.png"
    renderer._render_hook_card("Never Answer Twice", plain)
    renderer._render_hook_card("Never Answer Twice", accented, accent="twice", kicker="If she knocks after midnight")

    def red_pixels(path):
        return sum(1 for r, g, b, a in Image.open(path).getdata() if a > 200 and r > 200 and g < 80 and b < 80)
    # the underline bar is red in both; the accent word adds a lot more red
    assert red_pixels(accented) > red_pixels(plain) * 2
    # the kicker pushes the big words down, so text starts higher than the plain card's first line
    def first_opaque_row(path):
        img = Image.open(path)
        return next(y for y in range(img.height) if any(img.getpixel((x, y))[3] > 200 for x in range(0, 1080, 6)))
    assert first_opaque_row(accented) <= first_opaque_row(plain)


def _tone(path: Path, seconds: float):
    subprocess.run(
        ["ffmpeg", "-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}", "-ac", "1", "-ar", "24000",
         "-c:a", "libmp3lame", "-y", str(path)],
        check=True, capture_output=True,
    )


def test_pause_shifts_cta_timings(tmp_path):
    story, cta = tmp_path / "story.mp3", tmp_path / "cta.mp3"
    _tone(story, 4.0)
    _tone(cta, 2.0)
    tts = TTSService(output_dir=str(tmp_path / "tts"))
    tts.generate = AsyncMock(side_effect=[
        (str(story), [{"word": "end", "offset": 3.5, "duration": 0.4}]),
        (str(cta), [{"word": "follow", "offset": 0.1, "duration": 0.4}]),
    ])

    audio, timings, pacing = asyncio.run(tts.generate_with_pause("story", "cta", pause_seconds=1.0, tail_seconds=0.5))

    assert Path(audio).exists()
    assert abs(pacing["story_end"] - 3.9) < 0.01
    assert abs(timings[1]["offset"] - (pacing["cta_start"] + 0.1)) < 0.001
    assert abs(pacing["total"] - 7.5) < 0.25


def test_partial_timings_are_discarded(tmp_path):
    story, cta = tmp_path / "story.mp3", tmp_path / "cta.mp3"
    _tone(story, 1.0)
    _tone(cta, 1.0)
    tts = TTSService(output_dir=str(tmp_path / "tts"))
    tts.generate = AsyncMock(side_effect=[(str(story), [{"word": "a", "offset": 0, "duration": 0.2}]), (str(cta), [])])
    _, timings, _ = asyncio.run(tts.generate_with_pause("s", "c"))
    assert timings == []


def test_dark_clips_are_preferred(tmp_path, monkeypatch):
    service = PexelsService(api_key="k", cache_dir=str(tmp_path))
    levels = {"bright": 200.0, "dark": 40.0}
    monkeypatch.setattr(service, "_preview_brightness", lambda url: levels[url])
    ordered = service._prefer_dark([{"id": 1, "image": "bright"}, {"id": 2, "image": "dark"}])
    assert [c["id"] for c in ordered] == [2, 1]


def test_unknown_brightness_is_not_penalized(tmp_path, monkeypatch):
    service = PexelsService(api_key="k", cache_dir=str(tmp_path))
    monkeypatch.setattr(service, "_preview_brightness", lambda url: None)
    assert [c["id"] for c in service._prefer_dark([{"id": 1}, {"id": 2}])] == [1, 2]


def test_clips_too_dark_to_see_rank_below_usable_ones(tmp_path, monkeypatch):
    service = PexelsService(api_key="k", cache_dir=str(tmp_path))
    levels = {"black": 4.0, "night": 60.0}
    monkeypatch.setattr(service, "_preview_brightness", lambda url: levels[url])
    ordered = service._prefer_dark([{"id": 1, "image": "black"}, {"id": 2, "image": "night"}])
    assert [c["id"] for c in ordered] == [2, 1]


def test_still_image_cuts_into_a_vertical_shot(tmp_path):
    renderer = _renderer(tmp_path)
    still = tmp_path / "still.png"
    Image.new("RGB", (768, 1344), (40, 40, 60)).save(still)
    out = tmp_path / "shot.mp4"
    renderer._cut_shot(str(still), 0.0, 1.0, "push_in", "eq=saturation=0.6", out)
    assert out.exists()
    assert abs(renderer._get_duration(str(out)) - 1.0) < 0.1


def _bright_bbox(path, threshold=60):
    img = Image.open(path).convert("L")
    return img.point(lambda v: 255 if v > threshold else 0).getbbox()


def _red_pixels(path):
    return sum(1 for r, g, b in Image.open(path).convert("RGB").getdata() if r > 180 and g < 90 and b < 90)


def _solid(tmp_path, size, color):
    path = tmp_path / f"bg_{size[0]}x{size[1]}.png"
    Image.new("RGB", size, color).save(path)
    return str(path)


def test_thumbnail_is_1080x1920_jpeg_under_2mb(tmp_path):
    bg = _solid(tmp_path, (1024, 1024), (40, 40, 40))  # square, as Cloudflare returns
    out = _renderer(tmp_path).render_thumbnail(bg, "The Redcap Is Hungry", "hungry", str(tmp_path / "t.jpg"))
    img = Image.open(out)
    assert img.format == "JPEG" and img.size == (1080, 1920)
    assert Path(out).stat().st_size < 2 * 1024 * 1024


def test_thumbnail_text_and_badge_stay_in_safe_zone(tmp_path):
    bg = _solid(tmp_path, (1080, 1920), (0, 0, 0))
    sx0, sy0, sx1, sy1 = THUMB_SAFE_ZONE
    for text in ["Don't Open It", "Understandable Unforgivable Unspeakable Things"]:
        out = _renderer(tmp_path).render_thumbnail(bg, text, "open", str(tmp_path / "t.jpg"), part=3)
        x0, y0, x1, y1 = _bright_bbox(out)
        assert x0 >= sx0 and y0 >= sy0 and x1 <= sx1 and y1 <= sy1, (text, (x0, y0, x1, y1))


def test_thumbnail_accent_word_and_part_badge_are_red(tmp_path):
    bg = _solid(tmp_path, (1080, 1920), (0, 0, 0))
    renderer = _renderer(tmp_path)
    plain = renderer.render_thumbnail(bg, "Don't Open It", "", str(tmp_path / "a.jpg"))
    accent = renderer.render_thumbnail(bg, "Don't Open It", "open", str(tmp_path / "b.jpg"))
    badge = renderer.render_thumbnail(bg, "Don't Open It", "", str(tmp_path / "c.jpg"), part=2)
    assert _red_pixels(accent) > _red_pixels(plain) * 2
    assert _red_pixels(badge) > _red_pixels(plain) * 1.5


def test_opening_still_replaces_first_seconds_and_keeps_total_length():
    shots = [("a.mp4", 4.0, "push_in"), ("b.mp4", 3.0, "pan_left")]
    out = RenderService._with_opening_still(shots, "bg.jpg", 2.5)
    assert out[0] == ("bg.jpg", 2.5, "push_in")
    assert abs(sum(d for _, d, _ in out) - 7.0) < 1e-6
    assert out[1][0] == "a.mp4" and abs(out[1][1] - 1.5) < 1e-6


def test_opening_still_absorbs_a_tiny_remainder():
    shots = [("a.mp4", 2.8, "pan_left"), ("b.mp4", 3.0, "tilt_up")]
    out = RenderService._with_opening_still(shots, "bg.jpg", 2.5)
    assert out[0][0] == "bg.jpg" and abs(out[0][1] - 2.8) < 1e-6
    assert [s[0] for s in out[1:]] == ["b.mp4"]


def _luma(path) -> float:
    with Image.open(path) as img:
        pixels = list(img.convert("L").getdata())
    return sum(pixels) / len(pixels)


def _shot_luma(tmp_path, level: int) -> float:
    source = tmp_path / f"src{level}.png"
    Image.new("RGB", (108, 192), (level, level, level)).save(source)
    out, frame = tmp_path / f"shot{level}.mp4", tmp_path / f"frame{level}.png"
    _renderer(tmp_path)._cut_shot(str(source), 0.0, 0.2, "static", "null", out)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-frames:v", "1", str(frame)], check=True)
    return _luma(frame)


def test_dark_shot_is_lifted_and_bright_shot_is_left_alone(tmp_path):
    assert _shot_luma(tmp_path, 25) > 45
    assert abs(_shot_luma(tmp_path, 120) - 120) < 6


def test_unreadable_brightness_never_blocks_a_shot(tmp_path):
    assert _renderer(tmp_path)._brightness_filter(str(tmp_path / "missing.mp4"), 0.0, 2.0) == ""
