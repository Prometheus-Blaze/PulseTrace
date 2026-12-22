# PulseTrace Enterprise — Locked Visual Design Baseline

This document locks the canonical visual system restored from the preferred pre-Track-7 revision (`2b0716f`) while retaining Track 7's reusable component architecture (`DataTable`, `ConfirmDialog`, `ToastProvider`, responsive drawer, and keyboard focus rings).

## 1. Typography

- **UI Sans:** `IBM Plex Sans`
- **Data / Code Mono:** `IBM Plex Mono` (`font-variant-numeric: tabular-nums`)
- **Responsive Root Scale:**
  - `< 1440px` (`1280×720`, `1366×768`, tablet `768×1024`): `16px`
  - `>= 1440px`: `18px`
  - `>= 1720px` (`1920×1080`): `20px`

## 2. Canonical Color Palette

| Token | Light Mode | Dark Mode |
|---|---|---|
| `--pt-bg` | `#f1f4f8` | `#080d14` |
| `--pt-surface` | `#ffffff` | `#0f1722` |
| `--pt-surface-muted` | `#f8fafc` | `#141f2e` |
| `--pt-border` | `#cbd5e1` | `#2a394d` |
| `--pt-text` | `#0b1320` | `#f8fafc` |
| `--pt-text-muted` | `#334155` | `#cbd5e1` |
| `--pt-accent` | `#0f4c81` | `#38bdf8` |
| `--pt-accent-soft` | `#e6eff8` | `#122b44` |
| `--pt-ok` / `--pt-ok-bg` | `#0f766e` / `#e6f4f1` | `#2dd4bf` / `#0f2f2d` |
| `--pt-warn` / `--pt-warn-bg` | `#b45309` / `#fef3c7` | `#fbbf24` / `#362508` |
| `--pt-err` / `--pt-err-bg` | `#b91c1c` / `#fee2e2` | `#f87171` / `#3b1416` |
| `--pt-sidebar` | `#0b111a` | `#05090e` |
| `--pt-sidebar-active` | `#1a2636` | `#152233` |

## 3. Non-Negotiable Layout Rules

- Full viewport-width workspace (`main.w-full`), solid active sidebar highlight pill (no left accent stripe).
- `CommandCentrePage` uses a spacious **4×2 KPI grid** (`grid-cols-2 sm:grid-cols-4`).
- Flat rounded `StatusBadge` pills conveying state via explicit text + color contrast (`ACTIVE` fault = error tone; injector guard = separate `OPERATIONAL` badge).
- Operational tables use `<DataTable>` with normal document-level vertical flow, pagination, `scrollbar-gutter: stable`, and zero nested `overflow-y: auto` / `max-h-*` traps.
- All component classes live inside `@layer components` in `frontend/src/index.css` so Tailwind v4 utilities (`pl-8`, `w-auto`, `w-24`) take proper cascade precedence.
