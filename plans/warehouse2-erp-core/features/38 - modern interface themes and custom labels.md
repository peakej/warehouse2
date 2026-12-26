# Feature 38 — Modern Interface, Themes and Custom Labels

**Status:** IN PROGRESS on branch `feature/modern-ui-and-labels`. Drafted
2026-12-26. Stage 1 is built there. Stage 2 is built on branch
`feature/38-custom-labels`, on top of it. Both await product owner approval.
Stage 3 is not started.

**Depends on:** 02 (frontend shell), 03 (identity, permissions and audit).
Touches the wording and styling of nearly every built screen.

**Goal:** Replace the terminal look with a modern business interface that each
user can set up for themselves, and let a company reword or translate every
on-screen label without a code change.

**Decision records:** ADR-0050 and ADR-0051 (both Proposed).

**Why:** The interface looks dated beside current business software: capitals,
square brackets and one monospaced font throughout. Light, dark and
colour-blind themes and a choice of spacing let more people work comfortably. Companies need
their own terms and, later, other languages. `GAP-ANALYSIS-PLUGINS.md` already
asks for a localisation framework, with text moved out of the code "before the
codebase doubles"; stage 2 is that work.

**Agreed rules this changes:** global constraint 13 and the UI contract in
`REQUIREMENTS.md`, and the non-negotiables in `DESIGN.md` (COBALT and PETROL,
dark by default, square edges, one monospaced font, capitals). It also adds one
user menu, where v1 has no overflow menus. ADR-0050 records why. The measured
COBALT chart colours stay.

**Stages:** each is tested and accepted before the next starts.

| Stage | Delivers | State |
|---|---|---|
| 1. New look and personal settings | Themes, spacing, plain wording, user menu, User profile page | Built on the branch |
| 2. Custom labels | Label store, Labels screen, user language, every screen switched to labels | Built on its branch |
| 3. Translation files | XLIFF export and checked import | Not started |

**Candidate rules (provisional IDs — confirm against canonical model):**
- **UI-01:** Theme and spacing belong to the user, are saved to their account
  and never affect anyone else. New users start on light and comfy.
- **UI-02:** Status is never shown by colour alone. Text contrast is at least
  4.5:1 in every theme.
- **UI-03:** A layout change saves, then reloads the page. It asks first if the
  page may hold unsaved work.
- **UI-04:** Label text is resolved in this order: company text in the user's
  language, built-in text in that language, company English, built-in English.
  Built-in English always exists.
- **UI-05:** Every changed label shows **Reset to default**. It removes the
  company text for that language only.
- **UI-06:** Labels change what people see, never codes, permissions, exports,
  API values or SQL reports.
- **UI-07:** A translation must keep every placeholder in the English text, or
  it is refused.

## Requirements

### Stage 1 — new look and personal settings

- **Themes:** light, dark and a colour-blind version of each, all from one set
  of design tokens. Printed documents and PDFs keep their present layout.
- **Spacing:** comfy and compact, on every screen.
- **Wording:** plain sentence case, with no brackets and no capitals for
  emphasis. API codes do not change; screens translate them for display.
- **User menu:** a profile icon at the top right at every width. It shows the
  user's name and role, **User profile**, **Layout** (comfy or compact) and
  **Sign out**, and works from the keyboard.
- **User profile page:** the four themes with **Reset to default**, and the
  user's own details. Open to every signed-in user.
- **Design rules:** `DESIGN.md` is rewritten, because `AGENTS.md` tells AI
  tools to follow it.

### Stage 2 — custom labels

- **Coverage:** every front-end label, button, heading, hint and tooltip has a
  fixed key. Built-in English lives in the code, and the Labels screen shows
  where each label is used.
- **Company text:** stored as key, language and text. English can be overridden
  and languages can be added without a schema change.
- **Labels screen:** search, filter by language, edit, and **Reset to default**
  on each changed label. Administrators only, through a new permission. Every
  change is audited.
- **User language:** chosen on the User profile page. New users start in
  English.
- **Safety:** labels are plain text; formatting and code in them never run.
- **Changed English:** when built-in English changes, its translations are
  marked for review.

### Stage 3 — translation files

- **Export:** one XLIFF 1.2 (`.xlf`) file per language, holding every label with
  no translation or whose English has changed since. A second choice exports all
  labels. Each entry carries its key, context, length limit and protected
  placeholders.
- **Import:** the returned file is checked and previewed before anything is
  saved. Entries that are blank, too long, for an unknown label, missing a
  placeholder or based on old English are skipped, with the reason. Text written
  in-house is replaced only if the user chooses to.

## Technical Implementation Steps

**Stage 1 (done on the branch)**

1. Add the nullable `density` column to `app_user` and move COBALT and PETROL to
   `standard` in migration `20261226_0053`; extend
   `PATCH /api/v1/auth/preferences`.
2. Rebuild the tokens and component styles in `frontend/src/styles/globals.css`;
   apply the cookies before first paint in `index.html`.
3. Convert the wording with `frontend/scripts/plain-wording.mjs`; show codes
   through `sentenceCase()` in `src/lib/wording.ts`.
4. Add `src/components/layout/user-menu.tsx`, `src/features/profile/` and the
   `/profile` route; remove the display controls from the top bar.
5. Rewrite `DESIGN.md`, add ADR-0050 and update the browser tests.

**Stage 2 (done on its branch)**

6. Add `t`, `tn` and `tx` in `frontend/src/lib/labels.ts`. No label library was
   needed; ADR-0051 records why.
7. Add `app/domains/labels` with the language and label tables, the user
   language column, the `labels:manage` permission, the endpoints and migration
   `20261226_0054`.
8. Build the Labels screen at `/system/labels` and the language choice on the
   User profile page.
9. Move all screen text into labels with `frontend/scripts/labels.mjs`, which
   also writes the catalogue and fails `npm run lint` on text typed straight into
   a screen.

**Stage 3 (proposed)**

10. Add the XLIFF writer, reader and checks in the backend, and the export,
    preview and import steps on the Labels screen.
11. Try an exported file in a real translation tool before sign-off.

## Acceptance Criteria

**Stage 1**

- [x] Four themes and two spacings work on every screen, and text contrast
  passes in each theme.
- [x] Theme and spacing are saved to the user, and Reset to default restores the
  light theme.
- [x] The user menu works by mouse, touch and keyboard at every width.
- [x] A layout change reloads the page and asks first on a page with edits.
- [x] No screen shows labels in brackets or capitals
  (`plain-wording.mjs --check`).
- [x] The migration upgrades and downgrades cleanly.
- [ ] Someone who is colour blind has tried the colour-blind themes.
- [ ] The product owner approves the look, the new-user default and ADR-0050.

**Stage 2**

- [x] Every front-end label and tooltip comes from the label store, with the
  UI-04 order covered by tests.
- [x] English can be overridden and a new language added without a code change.
- [x] Every changed label shows Reset to default, and it restores the right text.
- [x] Only users with the new permission can change labels, and changes are
  audited.
- [x] Screens cope with labels about 40% longer than English (no fixed page
  scrolls sideways at 1440px or 390px).

**Stage 3**

- [ ] The export holds exactly the untranslated and out-of-date labels, and is
  valid XLIFF 1.2.
- [ ] An import never saves an entry that fails a check, and shows why.
- [ ] A file goes out and comes back through a real translation tool unchanged.

**Every stage**

- [ ] UI matches `DESIGN.md`; backend and frontend quality gates pass, including
  the migration round trip.

## Delivery

Stage 1 changes about 300 files, because labels were typed in capitals and
brackets in nearly every screen. It cannot meet the 500-line guide as one pull
request, so it is offered in slices, in this order: saved preferences and
migration; design rules, tokens and styles; user menu and User profile page; then
wording, one area of the application at a time. Between slices some screens show
the old wording in the new style. One large pull request avoids that, if the
maintainer prefers it.

## Out of scope

Translated server error messages, printed documents in other languages,
translated business data such as product names, dates and currency in other
formats, themes with colours chosen by the user, and changes to workflows or
business rules.
