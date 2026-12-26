# ADR 0051: Custom Labels and Languages

- **Status:** Proposed (2026-12-26, awaiting the product owner's agreement)
- **Date:** 2026-12-26
- **Deciders:** Product owner
- **Related:** `DESIGN.md`, feature 38 (stages 2 and 3), ADR-0050

## Context

Companies need their own terms on screen, and later other languages.
`GAP-ANALYSIS-PLUGINS.md` asks for a localisation framework before the codebase
doubles. All on-screen text was typed straight into about 250 frontend files.

## Decision

- **Every on-screen text is a label with a fixed key.** English stays beside
  the code that shows it: `t("sales.new-order", "New order")`. `tn` handles
  "1 line / 2 lines", and `tx` places formatted parts inside a sentence.
- **A generated catalogue** lists every key for the server and the Labels
  screen: `backend/app/domains/labels/catalogue.json`, written by
  `npm run labels`. `npm run lint` fails when the catalogue is out of date, when
  one key has two meanings, or when text is typed straight into a screen.
- **Company text is stored by language and key** in `label_text`. Languages are
  rows in `label_language`, so adding one needs no schema change. English is
  always present. `app_user.language` is nullable, and empty means English.
- **The server resolves the text** in the order set by UI-04 and sends only what
  differs from built-in English. The frontend loads it before the first screen
  is drawn. Changing language reloads the page, as changing the layout does.
- **`GET /api/v1/labels/text/{language}` is public**, because the sign-in page
  needs it. It returns on-screen text and nothing else.
- **One new permission,** `labels:manage`, covers rewording, translating and
  adding languages. Every change is audited. It is withheld from the break-glass
  role.
- **Changed English:** each saved text keeps the English it was based on. When
  that English changes, the text is marked for review.
- **Translation files are XLIFF 1.2,** the version most translation tools accept.
  Placeholders go out as locked tags. A returned file is checked entry by entry,
  and a check saves nothing. The import checks everything again, so it does not
  rely on the earlier check. Files with a DOCTYPE, or over 20 MB, are refused.
- **Status codes** such as `PARTIALLY_PAID` are shown through `sentenceCase()`,
  which looks up a `code.*` label. The codes themselves do not change.

## Consequences

- Migration `20261226_0054` adds two tables and one column. Going back deletes
  all company text.
- Roles need the identity seed run again to pick up `labels:manage`.
- Nearly every screen file changes. A branch started earlier can be converted
  with `node scripts/labels.mjs --wrap`, followed by `npm run labels`.
- If the label text cannot be loaded, screens appear in built-in English. The
  first screen waits up to four seconds for it.
- Each imported label gets its own audit event. A full file of 6,600 labels takes
  about 12 seconds to save.
- Rewording a label does not change what an action does. Terms used in approvals
  and accounts need care.
- Text that comes from the server stays in English: error messages, permission
  descriptions, report notes and report section names. So do printed documents,
  except the next-steps wording on the sales order acknowledgement, whose English
  a company can change on the Labels screen (product owner, 2026-12-26).
- Counts have two forms, one and many. Languages with more forms, such as
  Polish, show the "many" form until that is extended.
- Right-to-left languages are not offered, because the screens have not been
  laid out for them.

## Alternatives considered

- **`react-i18next`.** It was suggested in feature 38 because of its fallback
  languages. The server already resolves the fallback, and the remaining work
  (fill in a value, choose singular or plural) is about 60 lines, so the
  dependency was not needed.
- **XLIFF 2.0, spreadsheets or PO files.** Fewer tools read XLIFF 2.0.
  Spreadsheets do not protect placeholders or carry context, and PO files have no
  length limits.
- **English in a separate file, with only keys in the code.** Screens become
  harder to read and review, and a missing key shows as a code.
- **English text as the key.** Rewording the English would lose its
  translations.
