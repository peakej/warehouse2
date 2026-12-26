# ADR 0050: Modern Look, Ready-Made Themes and Spacing

- **Status:** Proposed (2026-12-26, awaiting the product owner's agreement)
- **Date:** 2026-12-26
- **Deciders:** Product owner
- **Related:** `DESIGN.md`, feature 01 (identity and user preferences)

## Context

The COBALT and PETROL themes give the application a terminal look: square
corners, one monospaced font, labels in capitals and buttons in square
brackets. New users find it dated and harder to read than the products they
know. Users also asked to choose between roomy and tight spacing, and for
colours that work with colour blindness.

## Decision

- **Restyle, do not rebuild.** The stack, the components, the page layouts and
  the behaviour stay. The tokens, the styles and the wording change.
- **Four ready-made themes:** light, dark, and a colour-blind version of each.
  `theme` is `standard` or `colour-blind`, and `theme_mode` is `light` or
  `dark`. The colour-blind themes change only the status colours.
  Every theme keeps the measured COBALT chart sets.
- **Two spacings:** comfy and compact, in a new nullable `density` column on
  `app_user`.
- **New users get light and comfy.** A choice is saved to the user and mirrored
  in cookies, so the sign-in page follows it.
- **Personal settings live with the user:** a profile icon in the top bar opens
  a menu with the layout choice and a User profile page that holds the themes.
  A layout change reloads the page.
- **Plain wording:** sentence case, no brackets and no capitals for emphasis.
  API codes do not change; the screens translate them when they show them.
- `DESIGN.md` is rewritten to match and replaces the terminal rules.

## Consequences

- Migration `20261226_0053` moves every saved COBALT or PETROL choice to
  `standard` and keeps light or dark. Going back sets every saved theme to
  `cobalt`, so an earlier PETROL choice is not restored.
- `PATCH /api/v1/auth/preferences` accepts `density`, and the theme names
  change. Any other client that sends `cobalt` or `petrol` is refused.
- Nearly every screen file changes, because the labels were written in capitals
  in the code. Branches started before this will conflict in the wording;
  `node scripts/plain-wording.mjs` converts their text.
- Printed documents and PDF files keep their present layout.

## Alternatives considered

- **Change the colours only.** Cheaper, but the capitals, brackets and
  monospaced font are what make the application look dated.
- **Replace the component library.** Costly, and it risks the behaviour that the
  end-to-end tests protect.
- **Let users pick any colours.** Contrast could not be guaranteed. It can
  follow later on the same tokens.
