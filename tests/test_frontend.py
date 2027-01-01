"""Frontend contract tests: accessibility + design-system guardrails.

These read the static files only — no browser, no network. They exist so a
future edit cannot silently drop the skip link, live regions, focus style,
reduced-motion support or the contrast-safe button colour.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
HTML = (FRONTEND / "index.html").read_text(encoding="utf-8")
CSS = (FRONTEND / "styles.css").read_text(encoding="utf-8")
JS = (FRONTEND / "app.js").read_text(encoding="utf-8")


def test_semantic_landmarks_and_skip_link():
    assert 'class="skip-link"' in HTML
    assert "<main" in HTML and "<header" in HTML and "<footer" in HTML
    assert 'lang="en"' in HTML


def test_live_regions_and_progressbar():
    assert 'role="alert"' in HTML          # errors announced
    assert 'aria-live="polite"' in HTML    # status + progress announced
    assert 'role="progressbar"' in HTML
    assert 'aria-valuemin="0"' in HTML and 'aria-valuemax="100"' in HTML


def test_form_labels_and_describedby():
    assert 'for="url"' in HTML
    assert 'aria-describedby="urlHint"' in HTML
    assert 'role="radiogroup"' in HTML
    assert 'for="rights"' in HTML


def test_empty_and_loading_states_exist():
    assert "empty-state" in HTML and "Nothing here yet" in HTML
    assert 'id="loading"' in HTML and "skeleton" in CSS
    assert "indeterminate" in CSS and "indeterminate" in JS


def test_focus_visible_and_reduced_motion():
    assert ":focus-visible" in CSS
    assert "prefers-reduced-motion" in CSS
    assert "animation: none" in CSS


def test_design_tokens_present():
    for token in ("--space-4", "--text-base", "--radius-md",
                  "--shadow-md", "--coral-strong", "--focus-ring"):
        assert token in CSS, token


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
              for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(fg: str, bg: str) -> float:
    lo, hi = sorted((_luminance(fg), _luminance(bg)))
    return (hi + 0.05) / (lo + 0.05)


def _token(name: str) -> str:
    match = re.search(rf"{re.escape(name)}:\s*(#[0-9a-fA-F]{{6}})", CSS)
    assert match, name
    return match.group(1)


def test_text_contrast_meets_wcag_aa():
    # White label on the primary (filled coral) button.
    assert _contrast("#ffffff", _token("--coral-strong")) >= 4.5
    # Body + secondary text on card/cream.
    assert _contrast(_token("--ink"), _token("--cream")) >= 4.5
    assert _contrast(_token("--ink-soft"), _token("--card")) >= 4.5
    # Error text on its soft background.
    assert _contrast(_token("--error-ink"), _token("--coral-soft")) >= 4.5
    # Legal note: cream on ink.
    assert _contrast(_token("--cream"), _token("--ink")) >= 4.5


def test_keyboard_radio_navigation_wired():
    for key in ("ArrowRight", "ArrowLeft", "Home", "End"):
        assert key in JS
    assert "tabIndex" in JS  # roving tabindex


def test_no_innerhtml_with_server_data():
    # Titles etc. must go through textContent, never innerHTML.
    assert ".innerHTML" not in JS


def test_responsive_breakpoints_and_no_fixed_overflow():
    assert "@media (max-width: 720px)" in CSS
    assert "@media (max-width: 560px)" in CSS
    assert "min-width: 0" in CSS  # flex input can shrink on phones


def test_honest_legal_note_preserved():
    assert "does not bypass DRM or paywalls" in HTML
    assert "have permission" in HTML
