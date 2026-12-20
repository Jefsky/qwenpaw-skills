# Audit rubric and redesign checklist

## Check catalog

`audit_page.py` emits findings sorted by severity (`high` → `medium` → `low`), then by line. Every finding has `severity`, `code`, `line`, `message`, `fix`.

| Code | Severity | What it flags | Fix |
| --- | --- | --- | --- |
| `doc.doctype` | medium | No `<!DOCTYPE html>` | Start the file with it |
| `doc.lang` | medium | `<html>` without `lang` | Add the real language, e.g. `lang="en"` |
| `doc.title_missing` | high | No `<title>` text | Name the page and what it is for |
| `doc.title_length` | low | Title outside 10–65 characters | Make it specific and concise |
| `doc.viewport` | high | No viewport meta | `width=device-width, initial-scale=1` |
| `doc.meta_description` | low | No meta description | One sentence on the page's job |
| `heading.h1_count` | high (0) / medium (>1) | Missing or repeated `<h1>` | Exactly one `<h1>` stating the visitor's outcome |
| `heading.skip` | low | Heading level jump (e.g. h1 → h3) | Go h1 → h2 → h3 in order |
| `landmark.main_missing` | medium | No `<main>` (or `role="main"`) | Wrap the primary content |
| `img.alt_missing` | high | `<img>` with no `alt` attribute | Short alt text, or `alt=""` if decorative |
| `img.no_dimensions` | low | `<img>` without `width`/`height` | Set both to reserve space |
| `control.name_missing` | high | `button`/`a` with no text, `alt`, `aria-label`, `aria-labelledby` or `title` | Give it an accessible name |
| `input.label_missing` | high | Field with no label | `<label for>`, wrap in `<label>`, or `aria-label` (placeholder counts, but is weaker) |
| `link.placeholder_href` | medium | `<a>` with missing, empty or `#` href | Real destination, or a `<button>` |
| `button.no_type` | low | `<button>` in a form without `type` | `type="button"` or `type="submit"` |
| `a.blank_no_rel` | low | `target="_blank"` without `noopener`/`noreferrer` | Add `rel="noopener noreferrer"` |
| `script.head_blocking` | medium | `<script src>` in `<head>` without `defer`/`async`/`module` | Add `defer`, `type="module"`, or move before `</body>` |
| `id.duplicate` | medium | Same `id` used more than once | Make ids unique |
| `style.fixed_width` | medium | Inline or `<style>` `width` over 600 px (`max-width` is fine) | `max-width` + `width: 100%` |
| `style.tiny_font` | medium | `font-size` below 12 px | Body copy 16 px+, 12 px absolute minimum |
| `copy.placeholder` | high / medium / low | Lorem ipsum, `[bracketed]` or "insert … here" (high); tbd, coming soon, under construction (medium); year placeholders like `20XX` (low) | Remove or replace with real content |
| `copy.generic` | medium / low | "welcome to our website", "feature one/two/three", "leading provider", "click here" (medium); "learn more", "get started", "subscribe to our newsletter", "submit" (low, also on controls) | Name the outcome, audience and next step |

Reading the catalog honestly:

- The script is heuristic. It cannot judge whether the layout looks right, whether the copy is persuasive, or whether a flow works — that needs your eyes on the page/screenshot.
- A clean audit is necessary, not sufficient. `audit_html` returning zero findings is covered by the tests; a page can still fail its audience.
- `doc.title_length` and `doc.meta_description` are low: fix them when convenient, do not headline them.
- `placeholder` counts as a label for `input.label_missing`; a placeholder disappears on typing and is not read reliably, so a visible `<label>` is still the better fix.

## Generic to specific copy rewrites

Specific means: what the visitor gets, for whom, what happens next. Do not invent numbers or claims — leave a clearly stated assumption for the owner instead.

| Generic | Why it fails | Rewrite pattern |
| --- | --- | --- |
| "Welcome to our website" | Says nothing about the product or the visitor | "[Product] helps [audience] [outcome] — [one concrete mechanism]." |
| "Fast and reliable." | Unfalsifiable adjective pair | "Saves drafts every 5 seconds so a dropped connection costs nothing." |
| "Easy to use." | Nobody says otherwise | "Three steps: paste a link, pick a date, get a calendar file." |
| "Learn More" | Reader cannot predict the destination | "See the pricing breakdown" / "Read the 2-minute setup guide" |
| "Get Started" | What starts? | "Create a reading goal" / "Upload your first invoice" |
| "Submit" | Names the mechanic, not the result | "Save reading goal" / "Send review request" |
| "Feature one / two / three" | Filler structure | Lead with the outcome, then the proof (screenshot, number, step). |
| "We are a leading provider…" | Unsupported superlative | One concrete, checkable fact (who it serves, what it integrates with). |

Headline test: if you swapped the logo, would the sentence be true of any competitor? If yes, it is still generic.

## Redesign deliverable checklist

- [ ] Brief recorded: audience, primary user task, constraints, stated assumptions.
- [ ] Before/after audit counts captured (run the script, do not guess).
- [ ] `redesign/index.html` is one file: inline CSS, no network requests, opens from `file://`.
- [ ] Single `h1`; heading levels ordered; `<main>`; `<header>`/`<footer>` where they apply.
- [ ] Primary action has one specific label and is reachable without hunting on a 360 px screen.
- [ ] All controls have accessible names; all fields have visible labels; icon-only buttons have `aria-label`.
- [ ] Focus-visible, hover, active, disabled states styled; `prefers-reduced-motion` respected if any motion exists.
- [ ] Rendered at 360 px and 1280 px: no horizontal scroll, no overlapping text, tap targets ≥ 40 px.
- [ ] `redesign/CHANGES.md`: top problems, change table (Finding / Change / Why it helps this audience), copy assumptions, kept vs removed.
- [ ] Report names only checks that actually ran.

## Worked example

`assets/example-before.html` triggers 27 findings (high 5, medium 12, low 10). The high ones are the headline story: no viewport (phones zoom out the 1100 px wrapper), lorem ipsum placeholder copy, hero image without alt, email field with no label, and an icon-only button with no accessible name. The medium list then explains why the page feels templated: "Welcome to our website", "Feature one/two/three", "Learn More" pointing at `#`, fixed 1100 px width, 10 px fine print, blocking script in `<head>`, duplicate `id="cta"`.
