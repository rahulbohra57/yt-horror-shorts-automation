import json

from app.services.gemini_story_engine import GeminiStoryEngine
from app.services.pipeline import Pipeline


class DummyGeminiResponse:
    text = json.dumps({
        "hook": "The old phone rang from inside the wall.",
        "title": "The Phone Inside The Wall",
        "script": "The old phone rang from inside the wall. Mia pulled away the plaster and found it sealed in concrete. The screen showed one message from her own number. It said, stop digging. She called the number anyway. Somewhere behind her, a second phone began to ring.",
    })


class DummyGeminiModel:
    def generate_content(self, *args, **kwargs):
        return DummyGeminiResponse()


class RecordingModel:
    """Records each prompt and answers with DummyGeminiResponse's JSON plus `extra` fields."""

    def __init__(self, extra=None):
        self.prompts = []
        self._text = json.dumps({**json.loads(DummyGeminiResponse.text), **(extra or {})})

    def generate_content(self, prompt, *args, **kwargs):
        self.prompts.append(prompt)
        return type("Response", (), {"text": self._text})()


def test_gemini_uses_niche_cta_pool():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {
        "horror": {
            "ctas": ["Follow for a new horror story every night."],
        }
    }
    engine._model = DummyGeminiModel()

    draft = engine._call_gemini("horror", [])
    hook, script, cta, title_seed = draft.hook, draft.script, draft.cta, draft.title_seed

    assert hook == "The old phone rang from inside the wall."
    assert title_seed == "The Phone Inside The Wall"
    assert cta == "Follow for a new horror story every night."
    assert script.endswith(cta)


def test_gemini_falls_back_to_default_cta_pool_when_niche_has_none():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"unknown": {"ctas": []}}

    assert engine._cta_pool_for("unknown") == GeminiStoryEngine._CTA_POOL


def test_pipeline_appends_cta_before_tts_if_metadata_and_script_drift():
    story = {
        "script": "The story ends on a creepy line.",
        "cta": "Subscribe before midnight.",
    }

    fixed = Pipeline._ensure_cta_in_script(story)

    assert fixed["script"] == "The story ends on a creepy line. Subscribe before midnight."


def test_title_is_complete_and_has_no_broken_genre_hashtag():
    engine = object.__new__(GeminiStoryEngine)

    title = engine._generate_title(
        "psychological",
        "The antique locket I found in the attic had a perfect tiny heartbeat inside it",
        "The Attic Locket Had A Heartbeat",
    )

    assert title == "The Attic Locket Had A Heartbeat #Shorts"
    assert "#Psychological Horror" not in title
    assert len(title) <= 100


def test_script_is_forced_to_start_with_hook():
    engine = object.__new__(GeminiStoryEngine)

    script = engine._ensure_hook_starts_script(
        "Back home, the mirror had already learned my name.",
        "I found my own obituary under the bed.",
    )

    assert script.startswith("I found my own obituary under the bed.")


class DummySeriesGeminiResponse:
    text = json.dumps({
        "hook": "You hear your own voice through the baby monitor.",
        "title": "The Voice In The Monitor",
        "script": "You hear your own voice through the baby monitor. Sarah checked the nursery twice, but it was empty. The voice kept repeating the same six words. She pressed record to prove she was imagining it. When she played it back, a second voice answered hers. It was already inside the house.",
    })


class DummySeriesGeminiModel:
    def generate_content(self, *args, **kwargs):
        return DummySeriesGeminiResponse()


def test_non_final_series_episode_gets_cliffhanger_ending_and_cta():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"horror": {}}
    engine._model = DummySeriesGeminiModel()

    cta = engine._call_gemini(
        "horror",
        [],
        series_context="EP1 TITLE: The Voice\nEP1 SUMMARY: A voice answered back.",
        series_episode_number=2,
        series_name="The Monitor Files",
        is_final_episode=False,
    ).cta

    assert "Part 3" in cta or "part 3" in cta


def test_final_series_episode_keeps_normal_cta_pool():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"horror": {"ctas": ["Follow for the next nightmare."]}}
    engine._model = DummySeriesGeminiModel()

    cta = engine._call_gemini(
        "horror",
        [],
        series_context="EP1 TITLE: The Voice\nEP1 SUMMARY: A voice answered back.",
        series_episode_number=3,
        series_name="The Monitor Files",
        is_final_episode=True,
    ).cta

    assert cta == "Follow for the next nightmare."


def test_standalone_short_defaults_to_final_episode_behavior():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"horror": {"ctas": ["Follow for the next nightmare."]}}
    engine._model = DummySeriesGeminiModel()

    cta = engine._call_gemini("horror", []).cta

    assert cta == "Follow for the next nightmare."


class DummyTitleGeminiResponse:
    text = "The Sleepwood Tapes"


class DummyTitleGeminiModel:
    def generate_content(self, *args, **kwargs):
        return DummyTitleGeminiResponse()


class DummyEmptyTitleGeminiModel:
    def generate_content(self, *args, **kwargs):
        class R:
            text = "   "
        return R()


def test_generate_series_title_returns_clean_title():
    engine = object.__new__(GeminiStoryEngine)
    engine._model = DummyTitleGeminiModel()

    title = engine.generate_series_title("horror", "You hear your own voice.", "A short story.")

    assert title == "The Sleepwood Tapes"


def test_generate_series_title_raises_on_empty_response():
    engine = object.__new__(GeminiStoryEngine)
    engine._model = DummyEmptyTitleGeminiModel()

    import pytest
    with pytest.raises(ValueError):
        engine.generate_series_title("horror", "You hear your own voice.", "A short story.")


def test_expanded_concept_tags_catch_new_tropes():
    engine = object.__new__(GeminiStoryEngine)

    text = (
        "The old tape recording played back a voice from the hospital hallway, right after "
        "the car broke down outside the hotel and the power went out with a burst of static."
    )
    tags = engine._concept_tags(text)

    assert "tape_recording" in tags
    assert "hospital" in tags
    assert "car_breakdown" in tags
    assert "hotel_room" in tags
    assert "power_outage" in tags
    assert "static_noise" in tags


def test_normalize_for_dedup_strips_punctuation_and_case():
    engine = object.__new__(GeminiStoryEngine)
    assert engine._normalize_for_dedup("The Attic Locket Had A Heartbeat!") == "the attic locket had a heartbeat"


def test_is_near_duplicate_detects_high_token_overlap():
    engine = object.__new__(GeminiStoryEngine)
    a = "You hear knocking from inside your own walls."
    b = "You hear knocking from inside your walls."
    assert engine._is_near_duplicate(a, b) is True


def test_is_near_duplicate_allows_distinct_text():
    engine = object.__new__(GeminiStoryEngine)
    a = "You hear knocking from inside your own walls."
    b = "The babysitter called about kids you never had."
    assert engine._is_near_duplicate(a, b) is False


def test_enforce_title_hook_freshness_raises_on_duplicate_title():
    engine = object.__new__(GeminiStoryEngine)
    import pytest
    with pytest.raises(ValueError):
        engine._enforce_title_hook_freshness(
            hook="A brand new hook line nobody has used before.",
            title="The Attic Locket Had A Heartbeat",
            recent_hooks=[],
            recent_titles=["The Attic Locket Had A Heartbeat"],
        )


def test_enforce_title_hook_freshness_passes_on_distinct_content():
    engine = object.__new__(GeminiStoryEngine)
    engine._enforce_title_hook_freshness(
        hook="A brand new hook line nobody has used before.",
        title="A Completely Different Title",
        recent_hooks=["You hear knocking from inside your own walls."],
        recent_titles=["The Attic Locket Had A Heartbeat"],
    )


def test_call_gemini_retries_are_triggered_by_duplicate_hook():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"horror": {}}
    engine._model = DummySeriesGeminiModel()

    import pytest
    with pytest.raises(ValueError):
        engine._call_gemini(
            "horror",
            [],
            recent_hooks=["You hear your own voice through the baby monitor."],
        )


def test_concept_tags_avoid_generic_false_positives():
    engine = object.__new__(GeminiStoryEngine)

    generic_text = "It was time to open the door with a key and check the phone battery."
    assert "clock_time" not in engine._concept_tags(generic_text)
    assert "door_lock" not in engine._concept_tags(generic_text)
    assert "phone_call" not in engine._concept_tags(generic_text)

    specific_text = (
        "At midnight, the locked door rattled while a voicemail played from an unknown number."
    )
    tags = engine._concept_tags(specific_text)
    assert "clock_time" in tags
    assert "door_lock" in tags
    assert "phone_call" in tags


# --- viral-format packaging: titles, descriptions, tags, thumbnail card ---

from app.services.gemini_story_engine import StoryDraft  # noqa: E402
from app.services.premise_bank import LEGENDS  # noqa: E402


def _seo_draft(**extra):
    return StoryDraft(
        hook="Never answer the third knock.", script="", cta="", title_seed="",
        description_teaser="Every child in the village knows the rule. Tonight, someone forgot it.",
        comment_question="Would you have opened the door",
        search_tags=["japanese urban legend", "slit mouthed woman"], **extra,
    )


def test_title_keeps_one_spoken_line_and_one_shouted_word():
    engine = object.__new__(GeminiStoryEngine)
    assert engine._clean_title('If It Asks “Are You Awake?” Stay SILENT') == 'If It Asks "Are You Awake?" Stay SILENT'
    assert engine._clean_title("SHE KNOCKS ON THE THIRD NIGHT") == "She Knocks On The Third Night"
    assert engine._clean_title('He Said "Run') == "He Said Run"


def test_description_leads_with_a_teaser_not_the_title():
    engine = object.__new__(GeminiStoryEngine)
    legend = LEGENDS[0]
    seo = engine._generate_seo("The Third Knock #Shorts", "horror", _seo_draft(), {"legend": legend["name"]})
    description = seo["description"]
    assert description.startswith("Every child in the village knows the rule.")
    assert "The Third Knock" not in description
    assert f"Legend: {legend['name']} ({legend['origin']} folklore)." in description
    assert "Would you have opened the door?" in description
    assert "@" in description


def test_description_hashtags_are_single_tokens_and_few():
    engine = object.__new__(GeminiStoryEngine)
    seo = engine._generate_seo("T #Shorts", "slasher", _seo_draft(), {"legend": "The Killer in the Backseat"})
    hashtags = seo["description"].split("\n\n")[-1].split()
    assert 3 <= len(hashtags) <= 8
    assert all(tag.startswith("#") and tag[1:].isalnum() and tag == tag.lower() for tag in hashtags)
    assert "#thekillerinthebackseat" in hashtags and "#americanfolklore" in hashtags


def test_tags_put_legend_terms_first_and_fit_youtube_limit():
    engine = object.__new__(GeminiStoryEngine)
    legend = LEGENDS[0]
    seo = engine._generate_seo("T #Shorts", "horror", _seo_draft(), {"legend": legend["name"]})
    assert seo["tags"][: len(legend["tags"])] == legend["tags"]
    assert sum(len(t) + 1 for t in seo["tags"]) <= 450
    assert len(seo["tags"]) == len(set(seo["tags"]))


def test_original_premise_description_still_has_teaser_and_question():
    engine = object.__new__(GeminiStoryEngine)
    seo = engine._generate_seo("T #Shorts", "mystery", StoryDraft(hook="The note was in my handwriting.", script="", cta="", title_seed=""), {})
    assert seo["description"].startswith("The note was in my handwriting.")
    assert "What would you have done?" in seo["description"]


def test_hook_card_packaging_cleaners():
    assert GeminiStoryEngine._clean_hook_accent("twice!", "Never Answer Twice") == "Twice"
    assert GeminiStoryEngine._clean_hook_accent("door", "Never Answer Twice") == ""
    assert GeminiStoryEngine._clean_hook_kicker("If she knocks after midnight") == "If she knocks after midnight"
    assert GeminiStoryEngine._clean_hook_kicker("one two three four five six seven eight nine") == ""
    assert GeminiStoryEngine._clean_comment_question("Would you run") == "Would you run?"
    assert len(GeminiStoryEngine._clean_teaser("A sentence here. " * 40)) <= 320
    tags = GeminiStoryEngine._clean_search_tags(["Kuchisake-onna", "kuchisake onna", "x", "#Scary Story"] + [f"tag {i}" for i in range(20)])
    assert len(tags) <= 12 and "x" not in tags
    assert all(t == t.lower() and "#" not in t for t in tags)


def test_story_ending_in_a_question_never_gets_a_second_question_cta():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"horror": {"ctas": ["Would you have survived it? Tell me below.", "Follow. Another legend tomorrow night."]}}
    for _ in range(30):
        assert engine._choose_cta("horror", "She was never seen again. Would you have looked?") == "Follow. Another legend tomorrow night."


def test_clean_thumbnail_uses_gemini_fields():
    t = GeminiStoryEngine._clean_thumbnail(
        {"text": "Never Whistle Here", "accent": "whistle", "image_prompt": "Extreme close-up of a miner's pale face"},
        "It Hears You", "Hears", {"image_prompt": "wide mine", "word_index": 3},
    )
    assert t == {"text": "Never Whistle Here", "accent": "Whistle", "image_prompt": "Extreme close-up of a miner's pale face"}


def test_clean_thumbnail_falls_back_to_hook_card_and_key_visual():
    t = GeminiStoryEngine._clean_thumbnail(
        {"text": "one two three four five"}, "Don't Open It", "Open", {"image_prompt": "a door", "word_index": 0},
    )
    assert t == {"text": "Don't Open It", "accent": "Open", "image_prompt": "a door"}


def test_clean_thumbnail_none_without_any_text():
    assert GeminiStoryEngine._clean_thumbnail(None, "", "", None) is None


def test_call_gemini_asks_for_and_returns_thumbnail():
    engine = object.__new__(GeminiStoryEngine)
    engine._niches = {"horror": {"ctas": ["Follow. Another legend tomorrow night."]}}
    engine._model = RecordingModel(extra={"thumbnail": {"text": "It Calls Back", "accent": "calls", "image_prompt": "close-up of a cracked phone"}})
    draft = engine._call_gemini("horror", [])
    prompt = engine._model.prompts[0]
    assert '"thumbnail": {"text": "", "accent": "", "image_prompt": ""}' in prompt
    assert "extreme close-up" in prompt.lower()
    assert draft.thumbnail == {"text": "It Calls Back", "accent": "Calls", "image_prompt": "close-up of a cracked phone"}


def test_curly_apostrophes_survive_card_and_thumbnail_cleaning():
    assert GeminiStoryEngine._clean_hook_card("DON\u2019T OPEN IT") == "DON'T OPEN IT"
    assert GeminiStoryEngine._clean_hook_kicker("If it\u2019s knocking") == "If it's knocking"
    t = GeminiStoryEngine._clean_thumbnail({"text": "DON\u2019T OPEN IT", "accent": "don\u2019t"}, "", "", None)
    assert t["text"] == "DON'T OPEN IT" and t["accent"] == "DON'T"
