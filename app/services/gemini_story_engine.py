import json
import logging
import random
import re
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable

import google.generativeai as genai

from app.core.config import settings
from app.services.premise_bank import describe_premise, legend_details, pick_premise

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).parent.parent / "templates"


class GeminiFailedError(RuntimeError):
    """Raised when Gemini story generation fails. Pipeline should notify the user."""

NICHE_PROMPTS = {
    "horror": {
        "genre": "horror",
        "tone": "terrifying, suspenseful, and deeply unsettling",
        "elements": "ghosts, unexplained messages from the dead, dark secrets, paranormal dread",
        "ending": "a chilling twist or revelation that leaves the viewer disturbed",
    },
    "mystery": {
        "genre": "mystery/thriller",
        "tone": "tense, suspenseful, and intellectually gripping",
        "elements": "hidden clues, red herrings, unexpected betrayals, shocking revelations",
        "ending": "a plot twist that reframes everything the viewer just heard",
    },
    "paranormal": {
        "genre": "paranormal horror",
        "tone": "eerie, atmospheric, and deeply unsettling with a sense of genuine dread",
        "elements": "ghost sightings, EVP recordings, unexplained phenomena, haunted locations, apparitions",
        "ending": "an encounter with a paranormal entity or evidence that something non-human is present",
    },
    "twist_endings": {
        "genre": "psychological thriller with a devastating twist ending",
        "tone": "calm and methodical that slowly builds to a reality-shattering revelation",
        "elements": "hidden truths, fabricated realities, identity deception, unreliable narration",
        "ending": "a single twist reveal in the last 2-3 sentences that completely reframes the entire story",
    },
    "psychological": {
        "genre": "psychological horror",
        "tone": "creeping, claustrophobic, and deeply disturbing — the horror is in the mind",
        "elements": "gaslighting, memory manipulation, reality distortion, isolation, self-doubt",
        "ending": "the protagonist realizing the true nature of what has been done to their mind",
    },
    "supernatural": {
        "genre": "supernatural horror",
        "tone": "ancient, oppressive, and cosmically frightening — something beyond human comprehension",
        "elements": "demonic entities, curses, dark rituals, possessed objects, forces beyond science",
        "ending": "the protagonist confronting or being claimed by the supernatural force",
    },
    "slasher": {
        "genre": "survival slasher horror",
        "tone": "pulse-pounding, claustrophobic, and viscerally tense",
        "elements": "a stalker or hunter, an isolated location, survival decisions, cat-and-mouse tension",
        "ending": "a shocking survival moment or terrifying realization about the hunter",
    },
    "folk_horror": {
        "genre": "folk horror",
        "tone": "deeply unsettling, culturally rooted, and quietly terrifying — the community IS the threat",
        "elements": "isolated village communities, ancient rituals, old traditions with dark purposes, outsiders as sacrificial targets",
        "ending": "the protagonist realizing the true nature of the community's traditions — and their role in them",
    },
}

GENRE_LABELS = {
    "horror": "Horror",
    "mystery": "Mystery",
    "paranormal": "Paranormal",
    "twist_endings": "Twist",
    "psychological": "Psychological Horror",
    "supernatural": "Supernatural",
    "slasher": "Slasher",
    "folk_horror": "Folk Horror",
}

SEO_CONFIGS = {
    "horror": {
        "hashtags": "#shorts #horror #scary #creepy #ghoststory #thriller #haunted #paranormal #horrorshorts",
        "tags": ["shorts", "horror", "scary", "creepy", "ghoststory", "thriller", "haunted", "paranormal", "horrorshorts", "horror shorts", "scary shorts", "horror stories", "ghost stories", "1 minute horror", "horror twist story"],
    },
    "mystery": {
        "hashtags": "#shorts #mystery #thriller #suspense #crimestory #detective #mysterystory #crimethriller #mysteryshorts",
        "tags": ["shorts", "mystery", "thriller", "suspense", "crimestory", "detective", "mysterystory", "crimethriller", "mysteryshorts", "mystery shorts", "thriller shorts", "plot twist shorts", "1 minute mystery"],
    },
    "paranormal": {
        "hashtags": "#shorts #paranormal #ghost #haunted #supernatural #spiritworld #ghoststory #paranormalactivity #horrorshorts",
        "tags": ["shorts", "paranormal", "ghost", "haunted", "supernatural", "spiritworld", "ghoststory", "paranormalactivity", "horrorshorts", "paranormal shorts", "ghost shorts", "haunted stories", "spirit encounters", "1 minute paranormal"],
    },
    "twist_endings": {
        "hashtags": "#shorts #plottwist #twist #mindblown #shockingending #twistending #thriller #story #twiststory",
        "tags": ["shorts", "plottwist", "twist", "mindblown", "shockingending", "twistending", "thriller", "story", "twiststory", "twist ending shorts", "plot twist shorts", "shocking ending stories", "1 minute twist"],
    },
    "psychological": {
        "hashtags": "#shorts #psychologicalhorror #mindbending #gaslighting #thriller #horror #dark #psychologicalthriller #mentalhorror",
        "tags": ["shorts", "psychologicalhorror", "mindbending", "gaslighting", "thriller", "horror", "psychologicalthriller", "mentalhorror", "psychological horror shorts", "mind horror shorts", "reality horror", "1 minute psychological horror"],
    },
    "supernatural": {
        "hashtags": "#shorts #supernatural #demon #curse #horror #occult #darkmagic #supernaturalhorror #horrorshorts",
        "tags": ["shorts", "supernatural", "demon", "curse", "horror", "occult", "darkmagic", "supernaturalhorror", "horrorshorts", "supernatural horror shorts", "demon horror shorts", "cursed object horror", "1 minute supernatural"],
    },
    "slasher": {
        "hashtags": "#shorts #slasher #horror #survivalhorror #stalker #scarystory #horrorshorts #thriller #horrorfan",
        "tags": ["shorts", "slasher", "horror", "survivalhorror", "stalker", "scarystory", "horrorshorts", "thriller", "slasher horror shorts", "survival horror shorts", "stalker horror story", "1 minute slasher"],
    },
    "folk_horror": {
        "hashtags": "#shorts #folkhorror #horror #ritual #darkfolklore #villagehorror #ancientevil #horrorshorts #scarystory",
        "tags": ["shorts", "folkhorror", "horror", "ritual", "darkfolklore", "villagehorror", "ancientevil", "horrorshorts", "folk horror shorts", "village horror story", "ritual horror shorts", "1 minute folk horror"],
    },
}

CONCEPT_KEYWORDS = {
    "mirror": ["mirror", "reflection", "glass"],
    "phone_call": ["phone call", "voicemail", "unknown number", "ringing phone"],
    "chat_message": ["text", "message", "chat", "notification"],
    "basement": ["basement", "cellar", "underground"],
    "door_lock": ["locked door", "deadbolt", "door chain", "jammed lock", "spare key"],
    "camera_feed": ["camera", "cctv", "security feed", "monitor"],
    "clock_time": ["3:33", "midnight", "2:17 am", "03:00 am", "countdown timer"],
    "dead_contact": ["dead", "funeral", "grave", "obituary"],
    "haunted_object": ["box", "doll", "portrait", "object", "artifact"],
    "memory_manipulation": ["memory", "remember", "forgot", "imagined", "proof"],
    "ritual_curse": ["ritual", "curse", "symbol", "demon", "entity"],
    "home_intrusion": ["footsteps", "hallway", "closet", "attic", "window"],
    "social_media": ["social media", "instagram", "livestream", "followers", "comment section"],
    "photograph_letter": ["photograph", "photo", "polaroid", "handwritten letter", "old note"],
    "power_outage": ["power went out", "power outage", "lights flickered off", "blackout"],
    "static_noise": ["static", "white noise", "radio static", "buzzing on the line"],
    "hospital": ["hospital", "er room", "hospital bed", "nurse station"],
    "car_breakdown": ["car broke down", "engine stalled", "flat tire", "stranded on the road"],
    "hotel_room": ["hotel room", "motel", "hotel hallway", "front desk clerk", "hotel"],
    "webcam_stream": ["webcam", "laptop camera", "video call", "screen recording"],
    "tape_recording": ["tape recording", "cassette", "recorder", "voice memo"],
    "doppelganger": ["doppelganger", "exact copy", "looked exactly like", "impostor"],
    "missing_time": ["missing time", "lost hours", "gap in memory", "hours had passed"],
    "family_secret": ["family secret", "adopted", "biological father", "hidden sibling"],
    "forest_isolation": ["forest", "woods", "hiking trail", "cabin in the woods"],
    "wedding_object": ["wedding ring", "engagement ring", "wedding dress", "bridal"],
}

CTA_BUCKETS = {
    "engagement": [
        "Comment your theory before reading anyone else's.",
        "If this twist hit you, drop a Like and tell me why.",
        "Type the creepiest line in this story in the comments.",
    ],
    "challenge": [
        "Watch this again alone tonight and tell me if it feels different.",
        "If you can watch this with the lights off, prove it in the comments.",
        "Dare accepted? Replay this at 3 AM and tag a brave friend.",
    ],
    "community": [
        "Team ghost or team logic? Pick a side below.",
        "Vote now: coincidence or curse?",
        "Would you stay or run? Answer with one word.",
    ],
}


SERIES_CTA_TEMPLATES = [
    "Part {next} drops tomorrow. Follow so you don't miss it.",
    "Part {next} is tomorrow. Follow to see what happens next.",
    "This is not over. Follow for part {next} tomorrow.",
]

QUALITY_NONE = "none"
QUALITY_STRICT = "strict"
QUALITY_RELAXED = "relaxed"
QUALITY_ERROR_PREFIX = "Story failed quality check"
MODE_STANDALONE = "standalone"
MODE_CLIFFHANGER = "cliffhanger"
MODE_FINALE = "finale"
# The prompt targets 170-190 story words (about a minute narrated); these are the enforced limits.
STRICT_WORD_RANGE = (155, 210)
RELAXED_WORD_RANGE = (140, 230)
MAX_SCENES = 12
# About 11 seconds of narration. A longer gap means one clip loops while viewers leave.
MAX_SCENE_GAP_WORDS = 35
# The hook opening that may not repeat a recent one, in words.
OPENING_WORDS_COMPARED = 3
# YouTube rejects tag lists over 500 characters.
MAX_TAG_CHARS = 450
# The SDK has no default timeout, and a hung call would stall the whole scheduled job.
REQUEST_OPTIONS = {"timeout": 120}
RECENT_HOOK_OPENINGS = 6
DANGLING_LAST_WORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "with", "my", "your", "his", "her",
    "their", "in", "on", "at", "for", "from", "that",
}


@dataclass
class StoryDraft:
    hook: str
    script: str
    cta: str
    title_seed: str
    scene_queries: list = field(default_factory=list)
    scenes: list = field(default_factory=list)
    hook_card: str = ""
    on_screen_text: str = ""
    plan: dict = field(default_factory=dict)
    key_visual: dict | None = None
    hook_accent: str = ""
    hook_kicker: str = ""
    description_teaser: str = ""
    comment_question: str = ""
    search_tags: list = field(default_factory=list)
    thumbnail: dict | None = None


class GeminiStoryEngine:
    """Generates unique story scripts via Gemini API. Raises GeminiFailedError on failure."""

    def __init__(self):
        self._niches = self._load_niches()
        self._hooks = self._load_hooks()
        genai.configure(api_key=settings.GEMINI_API_KEY)
        self._model = genai.GenerativeModel(settings.GEMINI_STORY_MODEL)
        self._check_model = genai.GenerativeModel(settings.GEMINI_CHECK_MODEL)
        self._fallback_model = self._check_model

    def _load_niches(self) -> dict:
        try:
            with open(TEMPLATES_DIR / "niches.json") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def _load_hooks(self) -> list:
        try:
            with open(TEMPLATES_DIR / "hooks.json") as f:
                return json.load(f)["hooks"]
        except (FileNotFoundError, KeyError):
            return []

    def pick_premise(self, niche: str, recent_premises: list[dict] | None = None) -> dict:
        return pick_premise(niche, recent_premises)

    def generate(
        self,
        niche: str,
        recent_scripts: Iterable[str] | None = None,
        series_context: str = "",
        series_episode_number: int | None = None,
        series_name: str = "",
        is_final_episode: bool = True,
        recent_titles: Iterable[str] | None = None,
        recent_hooks: Iterable[str] | None = None,
        recent_premises: list[dict] | None = None,
        premise: dict | None = None,
    ) -> dict:
        recent = list(recent_scripts or [])
        niche_data = self._niches.get(niche, {})
        premise = premise or pick_premise(niche, recent_premises)
        pexels_queries = self._build_pexels_queries(niche_data)

        draft = self._generate_with_fallback(
            niche, recent, premise, series_context, series_episode_number, series_name,
            is_final_episode, list(recent_titles or []), list(recent_hooks or []),
        )

        # Prepend story-specific scene queries so the pipeline fetches visually matched footage.
        if draft.scene_queries:
            pexels_queries = list(dict.fromkeys(draft.scene_queries + pexels_queries))
        pexels_query = pexels_queries[0] if pexels_queries else "dark horror scene"

        title = self._generate_title(niche, draft.hook, draft.title_seed)
        return {
            "niche": niche,
            "hook": draft.hook,
            "script": draft.script,
            "cta": draft.cta,
            "title": title,
            "pexels_query": pexels_query,
            "pexels_queries": pexels_queries,
            "scenes": draft.scenes,
            "hook_card": draft.hook_card,
            "hook_accent": draft.hook_accent,
            "hook_kicker": draft.hook_kicker,
            "on_screen_text": draft.on_screen_text,
            "key_visual": draft.key_visual,
            "thumbnail": draft.thumbnail,
            "story_format": premise["format"],
            "premise": {**premise, "plan": draft.plan},
            "seo": self._generate_seo(title, niche, draft, premise),
        }

    def generate_series_title(self, niche: str, hook: str, script: str) -> str:
        prompt = (
            "You are naming a new horror/mystery YouTube Shorts story series based on its "
            "first episode.\n"
            f"Genre: {niche}\n"
            f"Episode 1 hook: {hook}\n"
            f"Episode 1 story: {script}\n\n"
            "Create ONE short, catchy series title (2-5 words) that sounds like a real "
            "streaming show name, grounded in this episode's premise, setting, or central "
            "object/threat. Do NOT use generic words like 'Horror Series' or 'Episode'. "
            "No quotes, no markdown, no trailing punctuation.\n\n"
            "Respond with ONLY the title text, nothing else."
        )
        last_error: Exception | None = None
        for _ in range(3):
            try:
                response = self._generate_story_content(
                    prompt,
                    # Thinking models spend output tokens before writing, so 32 is not enough.
                    genai.types.GenerationConfig(temperature=0.9, max_output_tokens=2048),
                )
                title = (response.text or "").strip()
                title = re.sub(r'["\'`*_]+', "", title)
                title = re.sub(r"\s+", " ", title).strip(" .,:;-")
                if len(title.split()) < 2 or len(title) > 60:
                    raise ValueError(f"Invalid series title generated: '{title}'")
                return title
            except Exception as e:
                last_error = e
        raise ValueError(f"Could not name series: {last_error}")

    def _generate_with_fallback(
        self,
        niche: str,
        recent: list[str],
        premise: dict,
        series_context: str = "",
        series_episode_number: int | None = None,
        series_name: str = "",
        is_final_episode: bool = True,
        recent_titles: list[str] | None = None,
        recent_hooks: list[str] | None = None,
    ) -> StoryDraft:
        last_error: Exception | None = None
        blocked_tags = self._recent_concept_tags(recent[:30])
        common = dict(
            niche=niche,
            recent_scripts=recent,
            premise=premise,
            series_context=series_context,
            series_episode_number=series_episode_number,
            series_name=series_name,
            is_final_episode=is_final_episode,
            recent_titles=recent_titles,
            recent_hooks=recent_hooks,
        )

        # Tier 1: strict novelty and story-quality enforcement.
        for attempt in range(1, 6):
            try:
                return self._call_gemini(
                    **common,
                    blocked_tags_override=blocked_tags,
                    overlap_fail_count=2,
                    quality=QUALITY_STRICT,
                    rejection_note=str(last_error) if self._is_quality_error(last_error) else "",
                )
            except Exception as e:
                last_error = e
                logger.warning(
                    "[GeminiStoryEngine] Attempt %d failed (%s: %s)",
                    attempt, type(e).__name__, str(e)[:180],
                )

        # Tier 2: relaxed retries when the failures were about the story, not the API.
        if self._is_concept_overlap_error(last_error) or self._is_quality_error(last_error):
            relaxed_blocked_tags = self._drop_most_common_blocked_tag(recent[:30], blocked_tags)
            for attempt in range(1, 4):
                try:
                    result = self._call_gemini(
                        **common,
                        blocked_tags_override=relaxed_blocked_tags,
                        overlap_fail_count=3,
                        quality=QUALITY_RELAXED,
                    )
                    logger.warning(
                        "[GeminiStoryEngine] Recovered via relaxed fallback on attempt %d",
                        attempt,
                    )
                    return result
                except Exception as e:
                    last_error = e
                    logger.warning(
                        "[GeminiStoryEngine] Relaxed fallback attempt %d failed (%s: %s)",
                        attempt, type(e).__name__, str(e)[:180],
                    )

        # Tier 3: deterministic local template so schedules can still ship. A template
        # cannot continue an arc, so series episodes fail loudly instead.
        if series_episode_number is None:
            try:
                template_story = self._build_template_story(niche)
                hook = template_story["hook"]
                script = template_story["script"]
                script = self._ensure_hook_starts_script(script, hook)
                cta = self._choose_cta(niche)
                script = self._append_cta(script, cta)
                script = self._close_incomplete_sentence(script)
                title_seed = template_story["title"]
                logger.warning("[GeminiStoryEngine] Using deterministic template fallback for niche=%s", niche)
                return StoryDraft(hook=hook, script=script, cta=cta, title_seed=title_seed)
            except Exception as template_error:
                logger.error(
                    "[GeminiStoryEngine] Deterministic template fallback failed (%s: %s)",
                    type(template_error).__name__, str(template_error)[:200],
                )

        assert last_error is not None
        logger.error(
            "[GeminiStoryEngine] Gemini failed after all fallbacks (%s: %s). Aborting.",
            type(last_error).__name__, str(last_error)[:200],
        )
        raise GeminiFailedError(f"{type(last_error).__name__}: {str(last_error)[:300]}") from last_error

    def _call_gemini(
        self,
        niche: str,
        recent_scripts: list[str],
        premise: dict | None = None,
        series_context: str = "",
        series_episode_number: int | None = None,
        series_name: str = "",
        blocked_tags_override: set[str] | None = None,
        overlap_fail_count: int = 2,
        is_final_episode: bool = True,
        recent_titles: list[str] | None = None,
        recent_hooks: list[str] | None = None,
        quality: str = QUALITY_NONE,
        rejection_note: str = "",
    ) -> StoryDraft:
        premise = premise or pick_premise(niche)
        is_series = series_episode_number is not None
        is_cliffhanger_episode = is_series and not is_final_episode
        mode = MODE_CLIFFHANGER if is_cliffhanger_episode else (MODE_FINALE if is_series else MODE_STANDALONE)

        # Summarize recent story openings so Gemini actively avoids them
        recent_openings = []
        for s in recent_scripts[:15]:
            first_sentence = re.split(r"[.?!]", s)[0].strip()
            if first_sentence:
                recent_openings.append(f"- {first_sentence[:100]}")
        avoid_block = ""
        if recent_openings:
            avoid_block = (
                "\n\nCRITICAL: Do NOT start the story with ANY of these opening lines or anything similar:\n"
                + "\n".join(recent_openings)
            )
        # A series must reuse its own threat and objects, so novelty rules only apply to one-offs.
        # Legends already rotate by name and angle, and words like "midnight" or "grave" belong to
        # them: checking those threw away good drafts until the writing model ran out of quota.
        blocked_tags: set[str] = set()
        if not is_series and not legend_details(premise):
            blocked_tags = blocked_tags_override if blocked_tags_override is not None else self._recent_concept_tags(recent_scripts[:30])
            blocked_tags = blocked_tags - self._concept_tags(f"{premise['setting']} {premise['threat']}")
        if blocked_tags:
            avoid_block += (
                "\n\nCONCEPT FRESHNESS: Avoid these recently used concepts: "
                + ", ".join(sorted(blocked_tags))
                + ". Use a different core mechanism and reveal."
            )
        recent_titles = recent_titles or []
        recent_hooks = recent_hooks or []
        if recent_titles:
            avoid_block += (
                "\n\nTITLE FRESHNESS: Do NOT reuse or closely resemble any of these previously "
                "used titles: " + "; ".join(t[:70] for t in recent_titles[:20])
            )
        if recent_hooks:
            avoid_block += (
                "\n\nHOOK FRESHNESS: Do NOT reuse or closely resemble any of these previously "
                "used hook sentences: " + "; ".join(h[:100] for h in recent_hooks[:20])
            )
        if rejection_note:
            avoid_block += f"\n\nYOUR PREVIOUS ATTEMPT WAS REJECTED. Fix this: {rejection_note[:300]}"

        legend = legend_details(premise)
        if mode == MODE_CLIFFHANGER:
            ending_requirement = (
                "* End on a CLIFFHANGER: this episode reveals something real, then cuts away at "
                "the moment of maximum tension. The last line must be a concrete event that leads "
                "straight into the next episode, never vague dread."
            )
            final_beats = (
                "4. **Cliffhanger cut (last 15%):** Escalate to the most tense moment, then stop. "
                "Do not resolve the series' main question."
            )
            plan_note = (
                '"central_question": what this episode asks, "answer": what this episode reveals, '
                '"protagonist_fate": where the episode leaves them, "planted_clue": the detail that '
                "points at the next episode"
            )
        else:
            ending_requirement = (
                "* The story must be COMPLETE. Answer the central question out loud in the script, "
                "and make the protagonist's fate unmistakable. The viewer must never wonder what "
                "happened. Do not imply a sequel, or that it is only the beginning."
            )
            final_beats = (
                "4. **Payoff (to 90%):** The rule is kept or broken, and we see exactly what it "
                "cost. Answer the central question using the planted clue.\n"
                "5. **Closing line (last 1 or 2 sentences):** Turn to the viewer. Either a warning "
                "they could use tonight that echoes the hook, or one sharp question about what they "
                "would have done. It must close the story, not open a new one."
            )
            plan_note = (
                '"central_question": the one question the story raises, "answer": its specific '
                'answer, "protagonist_fate": exactly what happens to them, "planted_clue": an early '
                "detail that the ending pays off"
            )
        if legend:
            lore_line = (
                "* Within the first 30 words, make clear what this is and where it is told, woven into the "
                "telling (In Japan, they warn children about...), never announced (This is the legend of...). "
                "Then state the rule people pass on."
            )
            lore_beat = (
                "2. **The lore (next 2 or 3 sentences):** What it is, where it is told, and the rule."
            )
        else:
            lore_line = (
                "* Within the first 30 words, state the one rule or strange fact the whole story "
                "hangs on, in plain words."
            )
            lore_beat = "2. **The rule (next 2 or 3 sentences):** The rule or fact, and who it applies to."
        continuity_block = ""
        if is_series:
            continuity_block = (
                "\n\nSERIES MODE (one continuous story across episodes):\n"
                f"- Series name: {series_name or 'Unnamed Series'}\n"
                f"- Current episode: {series_episode_number}\n"
                "- Follow the series plan exactly. Keep the same protagonist, setting and threat.\n"
                "- From episode 2 onward, the hook picks up the instant the previous episode ended, "
                "and the first two sentences briefly restate what just happened so a new viewer "
                "can follow along.\n"
                "- Plant what the next episode needs. Never contradict earlier episodes.\n"
                f"{series_context}\n"
            )

        prompt = f"""You are a master campfire storyteller writing a YouTube Short that people finish, replay and share. Write one {niche.replace('_', ' ')} story for narration.

### Assigned premise (mandatory, do not swap any of these):
{describe_premise(premise, include_ending=mode != MODE_CLIFFHANGER)}

### How the story works (follow all of it):

* Length: **170 to 190 words** (story only, no CTA, no sign-off). Count them.
* Start the script with the exact hook sentence.
* The hook is one or two short sentences a twelve-year-old understands instantly: a rule aimed at the viewer ("If someone knocks three times after midnight, do not open"), a warning ("Do not turn around."), or a paradox ("She spent her last night setting a place for the thing that would kill her."). Never open on scenery, weather, or backstory.
{lore_line}
* One protagonist and at most one other named person. One place. One night, or one short stretch of time.
* Escalate in threes: the same thing happens three times, each time closer or worse.
* Give the characters 2 to 4 short spoken lines, reported without quotation marks, like: She whispers, are you awake? The creature's line is the creepiest moment in the story.
* Short, concrete sentences. Plain words a listener follows on the first hearing. No lists of names, no jargon, no explaining the theme.
{ending_requirement}
* DO NOT include any CTA, subscribe line, or sign-off.
* DO NOT use ellipsis, em dashes, asterisks, quotation marks, or markdown in the script. Keep every apostrophe in possessives and contractions (Rohit's lamp, don't).

### Structure (strict):

1. **Hook (first 2 sentences):** The rule, warning, or paradox.
{lore_beat}
3. **The night (to 70%):** Three escalating beats. The planted clue appears. The rule is tested.
{final_beats}
{avoid_block}
{continuity_block}

### Plan first:
Before writing, fill in "plan" with: {plan_note}, "central_object": the one thing this story is about.

### Titles:
Give 3 distinct title options under 58 characters. A good title names the strange rule or the payoff, so the viewer must watch to see how it happens. Patterns that work:
- The rule as a fact: She Only Knocks On The Third Night
- A paradox: She Set A Place For Her Own Killer
- A spoken line plus an order: If It Asks "Are You Awake?" Stay SILENT
- The person and the turn: The Boy Who Answered The Window
Double quotes only around a spoken line. At most one word in ALL CAPS. No hashtags, emoji, markdown, or ellipsis. Never a flat label like The Motel Incident or The Lighthouse Mystery.

### Packaging:
* "hook_card": the first-frame text and thumbnail, 2 to 4 punchy words: an order or a paradox, such as DON'T OPEN IT or SHE HAS NO FACE.
* "hook_card_accent": the one word of hook_card to show in red.
* "hook_kicker": up to 8 words shown small above the card that set it up, such as If it knocks three times. Empty if the card works alone.
* "description_teaser": 2 or 3 sentences for the YouTube description, under 300 characters. Retell the setup and stop on the unanswered danger. Never reveal the ending.
* "comment_question": one short question that makes viewers comment their own choice, such as Would you have opened the door?
* "search_tags": 8 to 12 lowercase phrases people type to find this story: the legend's name and spellings, its origin, the creature type.
* "on_screen_text": up to 6 words naming the rule, or empty.
* "thumbnail": the custom thumbnail, seen at stamp size on a grid by strangers who know nothing about the story. "text" is 2 to 4 words that name the threat or the rule and make sense with no context, such as NEVER WHISTLE HERE or THE REDCAP IS HUNGRY, never a fragment that needs the story. "accent" is the one word of text to show in red. "image_prompt" is one sentence for an extreme close-up of a single subject (the creature, the figure, or the terrified victim's face), centered and filling the frame, dark and lit from one side, with no text and no recognizable real people.

### Scenes:
Give 9 to 12 "scenes" in story order, each matching the narration at that moment. "first_words" is the exact first four words of the sentence where the shot begins; the first scene begins at the very start. "query" is a 2 to 5 word Pexels stock video search for something common that actually exists on video, dark or at night where it fits (such as "empty train platform night" or "hand on door handle"). Each must be a different shot. Spread them evenly from the first sentence to the last; never bunch them at the start. Never search for impossible objects.

### Key visual:
"key_visual" is the single most striking moment: "first_words" as above and "image_prompt", a one-sentence vertical cinematic description of it with no text and no recognizable real people.

Respond with ONLY valid JSON in exactly this shape:
{{"plan": {{"central_question": "", "answer": "", "protagonist_fate": "", "planted_clue": "", "central_object": ""}}, "hook": "<opening hook sentence only>", "hook_card": "", "hook_card_accent": "", "hook_kicker": "", "on_screen_text": "", "title": "", "title_alt_1": "", "title_alt_2": "", "description_teaser": "", "comment_question": "", "search_tags": [""], "scenes": [{{"first_words": "", "query": ""}}], "key_visual": {{"first_words": "", "image_prompt": ""}}, "thumbnail": {{"text": "", "accent": "", "image_prompt": ""}}, "script": "<story starting with the exact hook>"}}"""

        response = self._generate_story_content(
            prompt,
            genai.types.GenerationConfig(
                temperature=1.0,
                top_p=0.95,
                # Thinking models spend output tokens before the JSON; at 8192 they
                # often ran out mid-reply (finish reason MAX_TOKENS). Only used tokens bill.
                max_output_tokens=24576,
                response_mime_type="application/json",
            ),
        )
        parsed = self._parse_json(response.text)
        hook = parsed["hook"].strip()
        script = parsed["script"].strip()
        script = self._ensure_hook_starts_script(script, hook)
        if quality != QUALITY_NONE:
            self._enforce_concept_freshness(script, blocked_tags, fail_overlap_count=overlap_fail_count)
            if quality == QUALITY_STRICT:
                self._enforce_opening_variety(hook, recent_hooks, is_series)

        script = self._close_incomplete_sentence(script)
        plan = parsed.get("plan") if isinstance(parsed.get("plan"), dict) else {}
        self._enforce_quality(script, plan, mode, quality, series_context)

        story_body = script
        cta = self._series_cta(series_episode_number) if is_cliffhanger_episode else self._choose_cta(niche, script)
        script = self._append_cta(script, cta)

        # Pick the best title from up to 3 variants Gemini returned.
        title_candidates = [
            parsed.get("title", "").strip(),
            parsed.get("title_alt_1", "").strip(),
            parsed.get("title_alt_2", "").strip(),
        ]
        valid_titles = [t for t in title_candidates if t and len(t) <= 58]
        title_seed = random.choice(valid_titles) if valid_titles else (title_candidates[0] or "")

        self._enforce_title_hook_freshness(hook, title_seed, recent_hooks, recent_titles)

        scenes = self._locate_scenes(story_body, parsed.get("scenes"))
        scene_queries = [s["query"] for s in scenes] or [
            q.strip() for q in parsed.get("scene_queries", []) if isinstance(q, str) and q.strip()
        ]
        key_visual = self._locate_key_visual(story_body, parsed.get("key_visual"))
        hook_card = self._clean_hook_card(parsed.get("hook_card", ""))
        hook_accent = self._clean_hook_accent(parsed.get("hook_card_accent", ""), hook_card)

        logger.info(
            "[GeminiStoryEngine] Generated niche=%s words=%d mode=%s cta='%s' hook='%s...' scene_queries=%s",
            niche, len(story_body.split()), mode, cta, hook[:50], scene_queries,
        )
        return StoryDraft(
            hook=hook,
            script=script,
            cta=cta,
            title_seed=title_seed,
            scene_queries=scene_queries,
            scenes=scenes,
            hook_card=hook_card,
            on_screen_text=self._clean_on_screen_text(parsed.get("on_screen_text", "")),
            plan=plan,
            key_visual=key_visual,
            hook_accent=hook_accent,
            thumbnail=self._clean_thumbnail(parsed.get("thumbnail"), hook_card, hook_accent, key_visual),
            hook_kicker=self._clean_hook_kicker(parsed.get("hook_kicker", "")),
            description_teaser=self._clean_teaser(parsed.get("description_teaser", "")),
            comment_question=self._clean_comment_question(parsed.get("comment_question", "")),
            search_tags=self._clean_search_tags(parsed.get("search_tags")),
        )

    def _generate_story_content(self, prompt: str, config):
        """Use the writing model, dropping to the fallback if it is retired or out of quota."""
        try:
            return self._model.generate_content(prompt, generation_config=config, request_options=REQUEST_OPTIONS)
        except Exception as e:
            fallback = getattr(self, "_fallback_model", None)
            if fallback is None or not re.search(r"404|not found|429|quota", str(e), re.IGNORECASE):
                raise
            logger.warning("[GeminiStoryEngine] Story model unavailable (%s), using fallback", str(e)[:120])
            return fallback.generate_content(prompt, generation_config=config, request_options=REQUEST_OPTIONS)

    @staticmethod
    def _parse_json(text: str):
        text = (text or "").strip()
        text = re.sub(r"^```(?:json)?\s*\n?", "", text, flags=re.MULTILINE)
        text = re.sub(r"\n?```\s*$", "", text, flags=re.MULTILINE)
        return json.loads(text.strip())

    def _enforce_opening_variety(self, hook: str, recent_hooks: list[str], is_series: bool) -> None:
        """Reject hooks that open with the same words as one of the last few.

        Rule hooks naturally start "If you" or "Never", so three words are compared."""
        if is_series:
            return
        opening = self._normalize_for_dedup(hook).split()[:OPENING_WORDS_COMPARED]
        for prior in recent_hooks[:RECENT_HOOK_OPENINGS]:
            if opening and opening == self._normalize_for_dedup(prior).split()[:OPENING_WORDS_COMPARED]:
                raise ValueError(f"{QUALITY_ERROR_PREFIX}: hook opens like a recent one ({' '.join(opening)})")

    def _enforce_quality(self, story: str, plan: dict, mode: str, quality: str, series_context: str) -> None:
        if quality == QUALITY_NONE:
            return
        low, high = STRICT_WORD_RANGE if quality == QUALITY_STRICT else RELAXED_WORD_RANGE
        words = len(story.split())
        if not low <= words <= high:
            raise ValueError(f"{QUALITY_ERROR_PREFIX}: story is {words} words, needs {low}-{high}")
        last_word = self._normalize_for_dedup(story).split()[-1]
        if last_word in DANGLING_LAST_WORDS:
            raise ValueError(f"{QUALITY_ERROR_PREFIX}: story ends mid-thought on '{last_word}'")

        passed, reason = self._review_story(story, plan, mode, series_context)
        if passed:
            return
        if quality == QUALITY_STRICT:
            raise ValueError(f"{QUALITY_ERROR_PREFIX}: {reason}")
        logger.warning("[GeminiStoryEngine] Shipping despite review on relaxed pass: %s", reason)

    def _review_story(self, story: str, plan: dict, mode: str, series_context: str) -> tuple[bool, str]:
        """Independent pass/fail read. A broken reviewer must never block publishing."""
        criteria = {
            MODE_STANDALONE: (
                "The central question is answered explicitly in the story. The protagonist's fate "
                "is clear. Nothing important is left dangling. It feels finished and does not "
                "imply a sequel."
            ),
            MODE_CLIFFHANGER: (
                "It continues directly from any earlier episodes and contradicts none of them. It "
                "reveals something new. It ends unresolved on a concrete event that leads into "
                "the next episode in the plan."
            ),
            MODE_FINALE: (
                "It continues directly from the earlier episodes. It answers the series' main "
                "question with the planned final truth. The protagonist's fate is clear and it "
                "feels like a finished ending."
            ),
        }[mode]
        prompt = (
            "You are a strict story editor. Decide whether this short story meets every criterion.\n"
            f"Criteria: {criteria}\n"
            f"Writer's plan: {json.dumps(plan)}\n"
            f"{series_context}\n\n"
            f"Story to judge:\n{story}\n\n"
            'Respond with ONLY JSON: {"passes": true or false, "reason": "one sentence on what to fix"}'
        )
        try:
            model = getattr(self, "_check_model", None) or self._model
            response = model.generate_content(
                prompt,
                generation_config=genai.types.GenerationConfig(
                    temperature=0.1, max_output_tokens=4096, response_mime_type="application/json",
                ),
                request_options=REQUEST_OPTIONS,
            )
            verdict = self._parse_json(response.text)
            return bool(verdict["passes"]), str(verdict.get("reason", ""))[:300]
        except Exception as e:
            logger.warning("[GeminiStoryEngine] Story review unavailable (%s), not blocking", str(e)[:160])
            return True, ""

    @classmethod
    def _word_tokens(cls, text: str) -> list[str]:
        return re.sub(r"[^a-z0-9\s]", "", (text or "").lower()).split()

    @classmethod
    def _find_word_index(cls, tokens: list[str], first_words: str, start: int = 0) -> int | None:
        target = cls._word_tokens(first_words)[:5]
        if not target:
            return None
        for i in range(start, len(tokens) - len(target) + 1):
            if tokens[i:i + len(target)] == target:
                return i
        return None

    @classmethod
    def _locate_scenes(cls, story: str, raw_scenes) -> list[dict]:
        """Anchor each scene to a word position in the narration, in story order."""
        if not isinstance(raw_scenes, list):
            return []
        cleaned = [
            s for s in raw_scenes
            if isinstance(s, dict) and isinstance(s.get("query"), str) and s["query"].strip()
        ][:MAX_SCENES]
        if not cleaned:
            return []
        tokens = cls._word_tokens(story)
        indices: list[int | None] = []
        cursor = 0
        for s in cleaned:
            found = cls._find_word_index(tokens, str(s.get("first_words", "")), cursor)
            indices.append(found)
            if found is not None:
                cursor = found + 1
        indices[0] = 0
        # Unmatched scenes are spread evenly between their matched neighbours.
        i = 0
        while i < len(indices):
            if indices[i] is not None:
                i += 1
                continue
            j = i
            while j < len(indices) and indices[j] is None:
                j += 1
            left = indices[i - 1]
            right = indices[j] if j < len(indices) else len(tokens)
            step = (right - left) / (j - i + 1)
            for k in range(i, j):
                indices[k] = int(left + step * (k - i + 1))
            i = j
        gaps = [b - a for a, b in zip(indices, indices[1:] + [len(tokens)])]
        if max(gaps) > MAX_SCENE_GAP_WORDS:
            logger.warning("[GeminiStoryEngine] Scenes left a %d-word gap; spreading them evenly", max(gaps))
            indices = [len(tokens) * k // len(indices) for k in range(len(indices))]
        scenes, last = [], -1
        for s, index in zip(cleaned, indices):
            if index > last:
                scenes.append({"query": s["query"].strip(), "word_index": index})
                last = index
        return scenes

    @classmethod
    def _locate_key_visual(cls, story: str, raw) -> dict | None:
        if not isinstance(raw, dict) or not str(raw.get("image_prompt", "")).strip():
            return None
        index = cls._find_word_index(cls._word_tokens(story), str(raw.get("first_words", "")))
        if index is None:
            return None
        return {"image_prompt": str(raw["image_prompt"]).strip(), "word_index": index}

    @staticmethod
    def _straight_quotes(text) -> str:
        """Curly apostrophes become straight ones, so DON’T never turns into DONT."""
        return str(text or "").replace("\u2019", "'").replace("\u2018", "'")

    @classmethod
    def _clean_hook_card(cls, text) -> str:
        words = re.sub(r"[^\w\s'?!.-]", "", cls._straight_quotes(text)).split()
        return " ".join(words) if 2 <= len(words) <= 5 else ""

    @classmethod
    def _clean_hook_accent(cls, word, hook_card: str) -> str:
        """The card word to show in red; empty unless it really is one of the card's words."""
        target = re.sub(r"[^\w']", "", cls._straight_quotes(word)).lower()
        for card_word in hook_card.split():
            if target and re.sub(r"[^\w']", "", card_word).lower() == target:
                return card_word
        return ""

    @classmethod
    def _clean_thumbnail(cls, raw, hook_card: str, hook_accent: str, key_visual: dict | None) -> dict | None:
        """Thumbnail words and close-up prompt; falls back to the hook card and key visual."""
        raw = raw if isinstance(raw, dict) else {}
        words = re.sub(r"[^\w\s'?!.-]", "", cls._straight_quotes(raw.get("text"))).split()
        if 2 <= len(words) <= 4:
            text = " ".join(words)
            accent = cls._clean_hook_accent(raw.get("accent", ""), text)
        else:
            text, accent = hook_card, hook_accent
        if not text:
            return None
        prompt = str(raw.get("image_prompt") or "").strip()
        if not prompt and key_visual:
            prompt = str(key_visual.get("image_prompt") or "").strip()
        return {"text": text, "accent": accent, "image_prompt": prompt}

    @classmethod
    def _clean_hook_kicker(cls, text) -> str:
        words = re.sub(r"[^\w\s',?!.-]", "", cls._straight_quotes(text)).split()
        return " ".join(words) if len(words) <= 8 else ""

    @staticmethod
    def _clean_teaser(text) -> str:
        text = re.sub(r"[*_`#]+", "", str(text or "")).replace("...", ".")
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > 320:
            cut = max(text.rfind(".", 0, 320), text.rfind("?", 0, 320), text.rfind("!", 0, 320))
            text = text[: cut + 1] if cut > 80 else text[:320].rsplit(" ", 1)[0]
        return text

    @staticmethod
    def _clean_comment_question(text) -> str:
        text = re.sub(r"[*_`#]+", "", str(text or ""))
        text = re.sub(r"\s+", " ", text).strip()
        if not text or len(text) > 120:
            return ""
        return text if text.endswith("?") else f"{text.rstrip('.!')}?"

    @staticmethod
    def _clean_search_tags(raw) -> list[str]:
        if not isinstance(raw, list):
            return []
        tags: list[str] = []
        for tag in raw:
            tag = re.sub(r"[^a-z0-9\s']", " ", str(tag or "").lower())
            tag = re.sub(r"\s+", " ", tag).strip()
            if 2 <= len(tag) <= 60 and tag not in tags:
                tags.append(tag)
        return tags[:12]

    @staticmethod
    def _clean_on_screen_text(text) -> str:
        words = re.sub(r"[^\w\s':#-]", "", str(text or "")).split()
        return " ".join(words[:6])

    def generate_series_bible(self, niche: str, premise: dict, planned_episodes: int, published_episodes: str = "") -> dict:
        """Plan the whole arc up front so every episode knows the past and the next one."""
        honor = (
            f"\n\nThese episodes are ALREADY PUBLISHED. Keep them exactly and plan around them:\n{published_episodes}\n"
            if published_episodes.strip() else ""
        )
        prompt = f"""Plan a {planned_episodes}-episode YouTube Shorts {niche.replace('_', ' ')} serial with one continuous story. Each episode is about 180 narrated words.

Assigned premise (mandatory):
{describe_premise(premise)}{honor}

Rules:
* One protagonist, one setting, one threat for the whole series.
* Every episode except the last reveals something new and ends on a specific cliffhanger.
* Each episode must begin from the previous episode's exact cliffhanger.
* The last episode answers the central question with the final truth and states the protagonist's fate.

Respond with ONLY JSON in exactly this shape, with one "episodes" entry per episode:
{{"protagonist": "<name and one defining detail>", "central_question": "", "final_truth": "<the answer, decided now>", "rules": "<how the threat works>", "episodes": [{{"number": 1, "events": "<what happens>", "reveal": "<what is learned>", "ending": "<exact cliffhanger, or the resolution for the last episode>"}}]}}"""
        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                response = self._generate_story_content(
                    prompt,
                    genai.types.GenerationConfig(
                        temperature=0.9, max_output_tokens=8192, response_mime_type="application/json",
                    ),
                )
                bible = self._parse_json(response.text)
                episodes = bible.get("episodes")
                if not isinstance(episodes, list) or len(episodes) != planned_episodes:
                    raise ValueError("Series plan has the wrong number of episodes")
                for field in ("protagonist", "central_question", "final_truth"):
                    if not str(bible.get(field, "")).strip():
                        raise ValueError(f"Series plan is missing {field}")
                for number, episode in enumerate(episodes, start=1):
                    episode["number"] = number
                bible["premise"] = premise
                return bible
            except Exception as e:
                last_error = e
                logger.warning("[GeminiStoryEngine] Series plan attempt %d failed: %s", attempt, str(e)[:180])
        raise ValueError(f"Could not plan series: {last_error}")

    @staticmethod
    def format_series_plan(bible: dict, episode_number: int) -> str:
        """The writer's view of the arc: what came before, this episode, and what follows."""
        episodes = {e.get("number"): e for e in bible.get("episodes", [])}

        def describe(number: int) -> str:
            e = episodes.get(number, {})
            return f"events: {e.get('events', '')} | reveal: {e.get('reveal', '')} | ending: {e.get('ending', '')}"

        lines = [
            "SERIES PLAN (private to the writer):",
            f"- Protagonist: {bible.get('protagonist', '')}",
            f"- Central question: {bible.get('central_question', '')}",
            f"- How the threat works: {bible.get('rules', '')}",
            f"- Final truth (only state this outright in the last episode): {bible.get('final_truth', '')}",
        ]
        lines += [f"- Episode {n} (already told): {describe(n)}" for n in sorted(episodes) if n < episode_number]
        lines.append(f"- THIS EPISODE ({episode_number}): {describe(episode_number)}")
        if episode_number + 1 in episodes:
            lines.append(f"- NEXT EPISODE ({episode_number + 1}), set this up: {describe(episode_number + 1)}")
        return "\n".join(lines)

    _CTA_POOL = [
        "If this scared you, smash Like before it finds you.",
        "Subscribe now, or tonight's story becomes yours.",
        "Like this video if your heart skipped a beat.",
        "Dare to watch more? Hit Subscribe.",
        "If you're still watching, you're brave enough to subscribe.",
        "Like now before the lights go out.",
        "Subscribe for daily nightmares in 60 seconds.",
        "If this gave you chills, drop a Like.",
        "Subscribe, the next horror story is already waiting.",
        "Like if you'd never enter that house.",
        "Only the fearless subscribe to Horror Shorts.",
        "Tap Like if you got goosebumps.",
        "Subscribe now, we know you'll come back anyway.",
        "Like this video to survive the next story.",
        "If you love twist endings, subscribe now.",
        "Hit Subscribe before midnight.",
        "Like if that ending shocked you.",
        "Subscribe for horror that ends too late to sleep.",
        "If you heard something behind you, Like now.",
        "Join the fearless. Subscribe to Horror Shorts.",
    ]

    def _cta_pool_for(self, niche: str) -> list[str]:
        niche_ctas = self._niches.get(niche, {}).get("ctas", [])
        clean_ctas = [cta.strip() for cta in niche_ctas if isinstance(cta, str) and cta.strip()]
        return clean_ctas or self._CTA_POOL

    def _choose_cta(self, niche: str, story: str = "") -> str:
        niche_ctas = self._niches.get(niche, {}).get("ctas", [])
        clean_niche_ctas = [cta.strip() for cta in niche_ctas if isinstance(cta, str) and cta.strip()]
        if clean_niche_ctas:
            # A story that already ends by asking the viewer something gets a CTA
            # that does not ask a second question right after it.
            if story.rstrip().endswith("?"):
                statements = [cta for cta in clean_niche_ctas if "?" not in cta]
                clean_niche_ctas = statements or clean_niche_ctas
            return random.choice(clean_niche_ctas)
        pool = self._cta_pool_for(niche)
        bucket = random.choice(list(CTA_BUCKETS.values()))
        return random.choice(pool + bucket)

    @staticmethod
    def _series_cta(episode_number: int) -> str:
        """Point at the actual next episode; only used on cliffhanger episodes."""
        return random.choice(SERIES_CTA_TEMPLATES).format(next=episode_number + 1)

    def _build_pexels_queries(self, niche_data: dict) -> list[str]:
        base_queries = niche_data.get("pexels_queries", ["dark horror scene", "night horror", "scary dark"])
        return list(dict.fromkeys(base_queries))

    def _concept_tags(self, text: str) -> set[str]:
        normalized = re.sub(r"\s+", " ", (text or "").lower())
        tags: set[str] = set()
        for tag, markers in CONCEPT_KEYWORDS.items():
            if any(marker in normalized for marker in markers):
                tags.add(tag)
        return tags

    def _recent_concept_tags(self, recent_scripts: list[str]) -> set[str]:
        tags: set[str] = set()
        for script in recent_scripts:
            tags.update(self._concept_tags(script))
        return tags

    def _enforce_concept_freshness(
        self,
        script: str,
        blocked_tags: set[str],
        fail_overlap_count: int = 2,
    ) -> None:
        if not blocked_tags:
            return
        overlap = self._concept_tags(script) & blocked_tags
        if len(overlap) >= fail_overlap_count:
            raise ValueError(f"Concept overlap too high: {sorted(overlap)}")

    def _normalize_for_dedup(self, text: str) -> str:
        normalized = re.sub(r"[^a-z0-9\s]", "", (text or "").lower())
        return re.sub(r"\s+", " ", normalized).strip()

    def _is_near_duplicate(self, a: str, b: str, threshold: float = 0.9) -> bool:
        tokens_a = set(self._normalize_for_dedup(a).split())
        tokens_b = set(self._normalize_for_dedup(b).split())
        if not tokens_a or not tokens_b:
            return False
        overlap = len(tokens_a & tokens_b) / min(len(tokens_a), len(tokens_b))
        return overlap >= threshold

    def _enforce_title_hook_freshness(
        self, hook: str, title: str, recent_hooks: list[str], recent_titles: list[str]
    ) -> None:
        normalized_hook = self._normalize_for_dedup(hook)
        for prior_hook in recent_hooks:
            if normalized_hook and (
                normalized_hook == self._normalize_for_dedup(prior_hook)
                or self._is_near_duplicate(hook, prior_hook)
            ):
                raise ValueError(f"Hook too similar to a recently used hook: '{prior_hook[:80]}'")

        normalized_title = self._normalize_for_dedup(title)
        for prior_title in recent_titles:
            if normalized_title and (
                normalized_title == self._normalize_for_dedup(prior_title)
                or self._is_near_duplicate(title, prior_title)
            ):
                raise ValueError(f"Title too similar to a recently used title: '{prior_title[:80]}'")

    @staticmethod
    def _is_quality_error(err: Exception | None) -> bool:
        return err is not None and QUALITY_ERROR_PREFIX in str(err)

    def _is_concept_overlap_error(self, err: Exception | None) -> bool:
        if err is None:
            return False
        return "Concept overlap too high" in str(err)

    def _drop_most_common_blocked_tag(self, recent_scripts: list[str], blocked_tags: set[str]) -> set[str]:
        if not blocked_tags:
            return set()
        counts: dict[str, int] = {tag: 0 for tag in blocked_tags}
        for script in recent_scripts:
            tags = self._concept_tags(script)
            for tag in blocked_tags:
                if tag in tags:
                    counts[tag] += 1
        tag_to_drop = max(sorted(counts), key=lambda t: counts[t])
        relaxed = set(blocked_tags)
        relaxed.discard(tag_to_drop)
        logger.warning(
            "[GeminiStoryEngine] Relaxing novelty guard by dropping common tag '%s' (count=%d)",
            tag_to_drop,
            counts.get(tag_to_drop, 0),
        )
        return relaxed

    def _build_template_story(self, niche: str) -> dict:
        niche_data = self._niches.get(niche, {})
        templates = niche_data.get("script_templates") or []
        if not templates:
            raise ValueError(f"No script_templates found for niche '{niche}'")

        # Deterministic selection for stable fallback behavior across retries/runs.
        day_key = datetime.utcnow().strftime("%Y-%m-%d")
        seed = zlib.crc32(f"{niche}:{day_key}".encode("utf-8"))
        rng = random.Random(seed)

        template = templates[seed % len(templates)]
        hook = self._deterministic_hook(seed)
        values = self._template_placeholder_values(niche_data, rng)
        script = self._render_template(template, values)
        title = self._build_fallback_title(hook, niche)
        return {"hook": hook, "script": script, "title": title}

    def _deterministic_hook(self, seed: int) -> str:
        if not self._hooks:
            return "At 3:12 AM, the lock clicked open by itself."
        return self._hooks[seed % len(self._hooks)]

    def _template_placeholder_values(self, niche_data: dict, rng: random.Random) -> dict[str, str]:
        values: dict[str, str] = {}
        for key, raw in niche_data.items():
            if isinstance(raw, list) and raw:
                values[key] = str(rng.choice(raw))

        defaults = {
            "character": "Riya",
            "dead_person": "their best friend",
            "time": "3:12 AM",
            "timeframe": "three days",
            "secret_message": "\"I never left.\"",
            "tense_action": "they froze in place",
            "discovery": "A photo was placed face-down on the bed",
            "discovery_detail": "It was a note written in their handwriting",
            "final_message": "\"Turn around slowly.\"",
            "horror_detail": "No shadow. No sound.",
            "closing_line": "\"I was always here.\"",
            "cta": "Follow for the next story.",
        }
        for key, value in defaults.items():
            values.setdefault(key, value)
        return values

    def _render_template(self, template: str, values: dict[str, str]) -> str:
        def repl(match: re.Match) -> str:
            key = match.group(1)
            return str(values.get(key, f"something {key.replace('_', ' ')}"))

        return re.sub(r"\{([a-zA-Z0-9_]+)\}", repl, template).strip()

    def _build_fallback_title(self, hook: str, niche: str) -> str:
        cleaned = re.sub(r"[\"'`*_]+", "", hook or "").strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if cleaned.endswith("."):
            cleaned = cleaned[:-1].strip()
        if not cleaned:
            base = GENRE_LABELS.get(niche, "Horror")
            return f"{base} Story You Won't Forget"
        return cleaned[:57].rstrip(" ,;:!?")

    def _append_cta(self, script: str, cta: str) -> str:
        script = script.strip()
        cta = cta.strip()
        if not cta:
            return script
        if cta in script:
            return script
        return f"{script} {cta}".strip()

    def _ensure_hook_starts_script(self, script: str, hook: str) -> str:
        script = script.strip()
        hook = hook.strip()
        if not hook:
            return script

        def normalize(text: str) -> str:
            return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

        hook_words = normalize(hook).split()
        script_opening = " ".join(normalize(script).split()[:len(hook_words)])
        if hook_words and script_opening == " ".join(hook_words):
            return script
        return f"{hook} {script}".strip()

    def _close_incomplete_sentence(self, script: str) -> str:
        """Trim or close a mid-sentence tail so the story body ends cleanly."""
        script = script.strip()
        if script and script[-1] not in ".!?":
            last_end = max(script.rfind("."), script.rfind("!"), script.rfind("?"))
            if last_end > len(script) // 2:
                script = script[: last_end + 1].strip()
                logger.warning("[GeminiStoryEngine] Story trimmed to last complete sentence")
            else:
                script = script.rstrip() + "."
        return script

    def _generate_title(self, niche: str, hook: str, title_seed: str = "") -> str:
        title = self._clean_title(title_seed) or self._clean_title(hook)
        if not title:
            title = "This Ending Will Haunt You"

        suffix = " #Shorts"
        max_title_chars = 100 - len(suffix)
        if len(title) > max_title_chars:
            title = title[:max_title_chars].rsplit(" ", 1)[0].rstrip(",;:!?")
        if len(title) > 62:
            title = title[:62].rsplit(" ", 1)[0].rstrip(",;:!?")
        return f"{title}{suffix}"

    def _clean_title(self, title: str) -> str:
        title = re.sub(r"#\w+", "", title or "").replace("’", "'").replace("“", '"').replace("”", '"')
        # Apostrophes inside words stay ("Aarav's"); single quote marks around phrases go.
        title = re.sub(r"(?<![A-Za-z])'|'(?![A-Za-z])", "", title)
        # One quoted spoken line is allowed ("Are You Awake?"); stray or extra quotes are not.
        if title.count('"') != 2:
            title = title.replace('"', "")
        title = re.sub(r"[`*_]+", "", title)
        title = title.replace("...", " ")
        title = title.replace("—", " ").replace("–", " ")
        title = re.sub(r"\s+", " ", title).strip(" .,:;-")
        if not title:
            return ""
        # Title Case. A single ALL-CAPS word stays for emphasis ("Stay SILENT"); a title
        # shouting more than one word gets no emphasis at all.
        word_pattern = r"[A-Za-z]+('[A-Za-z]+)?"
        caps = [m.group(0) for m in re.finditer(word_pattern, title) if len(m.group(0)) >= 3 and m.group(0).isupper()]
        emphasis = caps[0] if len(caps) == 1 else None
        return re.sub(word_pattern, lambda m: m.group(0) if m.group(0) == emphasis else m.group(0).capitalize(), title)

    @staticmethod
    def _compact_hashtag(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", (text or "").lower())

    def _generate_seo(self, title: str, niche: str, draft: "StoryDraft | None" = None, premise: dict | None = None) -> dict:
        """A teaser, the legend's context, a comment question, a few specific hashtags."""
        ch = settings.CHANNEL_NAME
        cfg = SEO_CONFIGS.get(niche, SEO_CONFIGS["horror"])
        legend = legend_details(premise or {})
        draft = draft or StoryDraft(hook="", script="", cta="", title_seed="")

        teaser = draft.description_teaser or self._clean_teaser(draft.hook) or title.replace(" #Shorts", "")
        context = f"Legend: {legend['name']} ({legend['origin']} folklore)." if legend else ""
        question = self._clean_comment_question(draft.comment_question) or "What would you have done?"

        niche_tag = cfg["hashtags"].split()[1]  # the niche's own tag, e.g. #horror
        hashtags = ["#shorts", niche_tag]
        if legend:
            hashtags += [f"#{self._compact_hashtag(legend['name'])}", f"#{self._compact_hashtag(legend['origin'])}folklore"]
        hashtags += [f"#{self._compact_hashtag(t)}" for t in draft.search_tags[:2]]
        hashtags += ["#scarystories", "#horrorshorts"]
        hashtags = [h for h in dict.fromkeys(hashtags) if len(h) > 2][:8]

        description = "\n\n".join(part for part in [
            teaser,
            "\n".join(p for p in [context, question] if p),
            f"A new tale every night: @{ch}",
            " ".join(hashtags),
        ] if part)

        tags: list[str] = []
        used = 0
        candidates = (legend["tags"] if legend else []) + draft.search_tags + cfg["tags"]
        for tag in dict.fromkeys(t.strip() for t in candidates if t and t.strip()):
            if used + len(tag) + 1 > MAX_TAG_CHARS:
                break
            tags.append(tag)
            used += len(tag) + 1
        return {"title": title, "description": description, "tags": tags}
