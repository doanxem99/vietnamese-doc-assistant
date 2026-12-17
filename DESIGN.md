# Design System

## Direction

Compact evidence workbench for Vietnamese small-business document Q&A. The interface stays quiet and dense: cool paper-white surfaces, ink-blue text, teal action accent, amber processing state, thin rules, tabular numerals, and no decorative card grids or icon clutter.

## Tokens

Defined in `apps/web/app/globals.css` and exposed through Tailwind `@theme inline`:

- Surfaces: `--bg`, `--surface`, `--surface-muted`
- Text: `--ink`, `--muted`, `--on-accent`
- Lines and focus: `--line`, `--focus`
- Action: `--accent`, `--accent-strong`, `--accent-soft`
- Status: `--warn-bg`, `--warn-ink`, `--danger-bg`, `--danger-ink`

## Components

- `WorkspaceSidebar`: workspace selector/creator, upload control, file rows with status badges, failed-file reason and retry button.
- `ChatPanel`: question form, streamed answer rows, inline numbered citation buttons, citation chips, loading/error/empty states.
- `CitationPanel`: selected citation file name, page, section, and source passage.
- `lib/api.ts`: typed workspace/file/stream API client and SSE parser.

## Responsive behavior

- 375px and 768px: single-column stack (sidebar, chat, citation panel) with wrapping header and truncated file names.
- 1280px and 1440px: three-column workbench with sidebar file list, central conversation, and citation panel scrolling independently.
- All interactive controls use at least 24px targets (primary actions 44px), visible focus rings, and reduced-motion handling.

## Accessibility

- Semantic landmarks: header, main, aside, section, forms with labels.
- Status/error regions use `role="status"` and `role="alert"`.
- Streaming messages use `aria-live="polite"`.
- All text/background token pairs target WCAG AA contrast; color is never the only status cue (text labels accompany badges).
