# Design

<!-- impeccable:design-schema 1 -->

## World

MUILAP Guard uses an academic publishing and preprint-archive visual world requested by the user: a sober black publisher-style header, white document surfaces, black text, blue research links, thin gray rules, and a restrained red accent. The Wiley screenshot is used only as a layout/color reference; MUILAP Guard never uses Wiley's name, logo, or brand assets.

## Mode

Operate. The primary surface is a validation console where a researcher generates advice, inspects signed artifacts, commits linked orders, runs benchmarks, downloads datasets, and checks audit evidence.

## Tokens

- Ink: `#111418`
- Paper: `#ffffff`
- Page ground: `#f3f6f8`
- Header deep navy/black gradient: `#020b12` to `#004c72`
- Header ink: `#ffffff`
- Muted ink: `#44515c`
- Rule: `#c9d1d6`
- Soft rule: `#e2e8ec`
- Link: `#0645ad`
- Link visited: `#0b0080`
- Accent red: `#b31b1b`
- Allow green: `#137333`
- Hold amber: `#8a5700`
- Freeze red: `#b3261e`
- Pale blue banner: `#dceaf7`
- Serif display: self-hosted Source Serif 4, falling back to Georgia
- Text: self-hosted Source Sans 3, falling back to Segoe UI/Arial
- Data/code: Courier New, monospace
- Depth: soft offset navy shadows on lifted document panels and controls; no hard decorative shadows

## Composition

A full-bleed deep navy publisher header carries the transparent white MUILAP logo, compact provenance/status copy, and a text navigation row. On small screens the navigation becomes an accessible dark dropdown rather than forcing horizontal page overflow. Interior pages use lifted white document panels on a pale research-paper ground, dense instrument tables, restrained serif headings, and soft offset depth. The first viewport demonstrates the mechanism rather than using a marketing hero.

## Signature interaction

The concept page renders the trusted/untrusted architecture as a rotatable three-dimensional canvas diagram. Dragging rotates the signed pipeline; measured real-data benchmark values are attached to the relevant stages.

## Iconography

Inline SVG line icons with one consistent stroke. No emoji or Unicode glyph icons.

## Constraints

- Synthetic/public demonstration data only.
- No clinical claims.
- FAIL-closed copy must be explicit.
- Charts and benchmark numbers must be labeled by source: real-data replay vs injected synthetic fault validation.
