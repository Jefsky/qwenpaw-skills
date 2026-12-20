---
name: frontend-refinement
description: Review an HTML page or screenshot against its intended audience and page purpose, find generic copy, layout and interaction problems, and deliver a self-contained previewable HTML redesign with an explanation of every change. Use when asked to critique, redesign, refine or modernize a web page, landing page, form or dashboard, when asked why a page feels generic or templated, or when given frontend code or a screenshot and asked to make it fit its users.
license: Apache-2.0
---

# Frontend Refinement

Review a page against the people it is for, then rebuild it as one self-contained HTML file that is visibly tailored to them and explain the changes.

## Workflow

1. Pin the brief before touching code. From the request, the page content and any screenshot, write down:
   - **Audience** — who opens this page and what they already know.
   - **Primary user task** — the one thing most visitors came to do (find a route, compare plans, submit a request).
   - **Constraints** — brand or content that must stay, language, whether the output must remain a single static HTML file.
   If the audience or primary task is genuinely unknowable from the material, state the assumption you are working with; do not stall.
2. Run the static audit on the existing HTML (skip only if you were given a screenshot with no code):
   ```bash
   python scripts/audit_page.py page.html --out report.md
   python scripts/audit_page.py page.html --json
   ```
   The audit checks document basics, semantics, accessible names, labels, placeholder copy, interaction and layout risks. It is a hint list, not a verdict: read the HTML yourself and look at any screenshot for what a parser cannot see (visual hierarchy, whether the primary task is obvious, whether the tone matches the audience).
3. Choose the top 3-5 problems that actually hurt this audience's task. Rank them above the rest of the list; a page fixed for its users matters more than a clean audit score. Typical headline problems: copy that could belong to any product, the primary action buried or repeated ambiguously, a rigid layout that breaks on a phone, controls that do not say what they do, missing states (loading, empty, error, focus).
4. Build the redesign as `redesign/index.html` — one file, inline `<style>`, no network dependencies (system font stack, inline SVG icons, CSS gradients or shapes instead of remote images, no CDN scripts). Keep it working from `file://`.
5. Write `redesign/CHANGES.md`: a short summary of the top problems, then a table with columns **Finding**, **Change**, **Why it helps this audience**. List content assumptions separately (facts you wrote to make copy concrete that the owner must confirm) and anything you deliberately kept.
6. Verify before reporting (see Checks below). Re-run the audit on `redesign/index.html` and open the page at a narrow and a wide viewport.

## Redesign Rules

- Start from the audience's task: the primary action gets one obvious, specific label repeated at most where it naturally belongs; secondary actions stay quieter.
- Replace generic copy with concrete outcome, audience and next step. Keep claims truthful: do not invent prices, statistics, testimonials or dates — write specific but checkable wording and put invented specifics in the assumptions list.
- Semantic HTML first: `header`/`nav`/`main`/`section`/`footer`, one `h1`, ordered heading levels, real `label`s, `button` vs `a` used correctly, `alt` on content images.
- Responsive by default: fluid grids, `max-width` plus `width: 100%`, no fixed pixel widths over 600 px. The page must hold at 360 px and at 1280 px+ without horizontal scrolling.
- Make states visible: `:focus-visible` outlines, hover and active feedback, disabled styling, an empty or error message where the task has one, and `prefers-reduced-motion` respected for any animation.
- Do not drop content or functionality to make the page look cleaner; when something is cut for focus, say so under "kept" / "removed" in CHANGES.md.
- If only a screenshot was provided and no HTML, rebuild semantic HTML from the screenshot and state that the markup is a reconstruction.

## Checks Before Calling It Done

- `python scripts/audit_page.py redesign/index.html` reports no high or medium findings (or each remaining finding is explained in CHANGES.md).
- Opened in a browser (or rendered headless) at 360 px and 1280 px wide: no horizontal scroll, primary action visible without hunting, text readable (body copy 16 px or larger).
- Keyboard pass: Tab reaches every control in order with a visible focus ring; every input has a label; every icon-only button has an accessible name.
- Every claim in CHANGES.md points to something a reader can see in `redesign/index.html`.
- Tests for the audit script itself: `PYTHONUTF8=1 python -m unittest scripts.test_audit_page -v` (13 tests, stdlib only).

## Output Contract

Report back with: the problem summary (audience, primary task, top findings), paths to `redesign/index.html` and `redesign/CHANGES.md`, the audit count before vs after, viewports you actually rendered, and the list of copy assumptions the owner should confirm. Only claim viewports and checks you actually ran.

## Example

`assets/example-before.html` is a generic placeholder landing page (no viewport, `width: 1100px` wrapper, "Welcome to our website", lorem ipsum, unlabeled email field, unnamed icon button, duplicate ids, `© 20XX`). Running the audit on it reports 27 findings (high 5, medium 12, low 10) — a good before-state for practising the full workflow.

## Resources

- `scripts/audit_page.py` — stdlib static auditor: `audit_page.py PAGE [--json] [--out REPORT]`; exit 0 with findings, 2 for unreadable input.
- `scripts/test_audit_page.py` — 13 unit tests (clean page, example page, each check family, CLI).
- `assets/example-before.html` — deliberate before-state page.
- `references/audit-rubric.md` — every check code with meaning and fix, generic-to-specific copy rewrites, and the redesign deliverable checklist.
