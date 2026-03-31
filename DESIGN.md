# Design System — Very Open Router

## Product Context
- **What this is:** A self-hosted LLM gateway that routes requests across multiple providers with intelligent failover, response caching, and a built-in admin console
- **Who it's for:** Developers and platform teams who self-host to own their AI infrastructure
- **Space/industry:** Developer tools / AI infrastructure (peers: OpenRouter, Portkey, LiteLLM)
- **Project type:** Admin dashboard (Tailwind CSS 4 + DaisyUI 5 + HTMX + Jinja templates)

## Aesthetic Direction
- **Direction:** Industrial/Utilitarian
- **Decoration level:** Minimal — typography, data, and color do the work. No decorative elements.
- **Mood:** A control room, not a consumer app. Calm under load. Respects the user's decision to self-host by showing data clearly and trusting them with complexity.
- **Reference sites:** Vercel dashboard, Railway, Linear, Grafana

## Typography
- **Display/Headings:** Satoshi — geometric, confident, modern but not generic. Stands out from the Geist/Inter crowd.
- **Body/UI:** DM Sans — clean, readable, slightly warmer than the typical dev tool font
- **UI/Labels:** DM Sans (same as body, medium weight)
- **Data/Tables/Code:** JetBrains Mono — best monospace for tabular data, supports tabular-nums
- **Code:** JetBrains Mono
- **Loading:** Satoshi via Fontshare (`https://api.fontshare.com/v2/css?f[]=satoshi@400,500,700,900&display=swap`), DM Sans + JetBrains Mono via Bunny Fonts (`https://fonts.bunny.net/css?family=dm-sans:400,500,600,700|jetbrains-mono:400,500,600,700`)
- **Scale:** 12px (data/mono) / 14px (body) / 16px (body large) / 20px (card title) / 24px (section) / 32px (page title) / 48-56px (hero metric, JetBrains Mono)

## Color
- **Approach:** Restrained — one warm accent + neutral scale. NOT blue.
- **Primary accent:** `#D96A1B` (burnt orange) — routing decisions, active states, CTAs, brand. Every dev tool uses blue; the orange says "this routes traffic, this controls things."
- **Secondary:** `#8FA68E` (sage green) — health/stable states, secondary emphasis
- **Neutrals (dark mode):** Background `#11110F`, Surface `#1A1A17`, Surface-2 `#24231F`, Surface-3 `#2E2D28`, Line `#34322C`, Line-strong `#4A473F`
- **Neutrals (light mode):** Background `#F3F1E8`, Surface `#FDFCF8`, Surface-2 `#EDEAE0`, Surface-3 `#E3E0D6`, Line `#D5D1C7`, Line-strong `#B7B2A6`
- **Text (dark):** Primary `#F3F1E8`, Muted `#B7B2A6`, Faint `#7E786C`
- **Text (light):** Primary `#11110F`, Muted `#5C5850`, Faint `#8A857C`
- **Semantic:** Success `#7FA36B`, Warning `#C88A2A`, Error `#B4493A`, Info `#5B7387`
- **Subtle backgrounds:** Each semantic color has a 12% opacity variant for badge/alert backgrounds
- **Dark mode:** Default. Warm near-black backgrounds, not blue-gray. Reduce accent saturation ~10% in light mode (`#C45E16`).

## CSS Variables
```css
:root {
  --bg: #11110F;
  --surface: #1A1A17;
  --surface-2: #24231F;
  --surface-3: #2E2D28;
  --text: #F3F1E8;
  --text-muted: #B7B2A6;
  --text-faint: #7E786C;
  --accent: #D96A1B;
  --accent-hover: #E87D2E;
  --accent-subtle: rgba(217, 106, 27, 0.12);
  --secondary: #8FA68E;
  --secondary-subtle: rgba(143, 166, 142, 0.12);
  --line: #34322C;
  --line-strong: #4A473F;
  --success: #7FA36B;
  --success-subtle: rgba(127, 163, 107, 0.12);
  --warning: #C88A2A;
  --warning-subtle: rgba(200, 138, 42, 0.12);
  --danger: #B4493A;
  --danger-subtle: rgba(180, 73, 58, 0.12);
  --info: #5B7387;
  --info-subtle: rgba(91, 115, 135, 0.12);
}

[data-theme="light"] {
  --bg: #F3F1E8;
  --surface: #FDFCF8;
  --surface-2: #EDEAE0;
  --surface-3: #E3E0D6;
  --text: #11110F;
  --text-muted: #5C5850;
  --text-faint: #8A857C;
  --accent: #C45E16;
  --accent-hover: #D96A1B;
  --accent-subtle: rgba(196, 94, 22, 0.08);
  --secondary: #5A7A59;
  --secondary-subtle: rgba(90, 122, 89, 0.08);
  --line: #D5D1C7;
  --line-strong: #B7B2A6;
  --success: #5A7A4A;
  --success-subtle: rgba(90, 122, 74, 0.08);
  --warning: #A06E1A;
  --warning-subtle: rgba(160, 110, 26, 0.08);
  --danger: #943D30;
  --danger-subtle: rgba(148, 61, 48, 0.08);
  --info: #4A6275;
  --info-subtle: rgba(74, 98, 117, 0.08);
}
```

## Spacing
- **Base unit:** 4px
- **Density:** Comfortable (not cramped like Grafana, not airy like Notion)
- **Scale:** 2xs(2px) xs(4px) sm(8px) md(16px) lg(24px) xl(32px) 2xl(48px) 3xl(64px)

## Layout
- **Approach:** Grid-disciplined — data tables, stat cards, config forms
- **Grid:** Top navbar navigation, centered content container
- **Max content width:** 1200px (7xl)
- **Border radius:** sm: 4px, md: 6px, lg: 10px, full: 9999px — restrained, not bubbly
- **Dashboard composition:** Hero metric leads (large JetBrains Mono number), system status line beneath, stat cards row, then data table. Not a card grid.

## Motion
- **Approach:** Minimal-functional — HTMX swaps should feel instant
- **Easing:** enter(ease-out) exit(ease-in) move(ease-in-out)
- **Duration:** micro(50-100ms) short(150-250ms) medium(250-400ms)
- **Rule:** No fades, no choreography. State changes are instant. Only use transitions for hover states and alert appearances.

## Design Principles
1. **Show complexity, don't hide it.** Model IDs, latency deltas, route decisions, provider names stay visible in mono. This is the "very open" in the name.
2. **Burnt orange, not blue.** The accent color is the single strongest differentiator. Do not add blue.
3. **Data density over decoration.** Tables are the primary UI pattern. Every pixel should convey information.
4. **Monospace is a first-class citizen.** JetBrains Mono is not just for code blocks. Use it for all metrics, data values, status codes, timestamps, and table data.
5. **Calm under load.** The dashboard should feel the same whether 10 or 10,000 requests are flowing. No visual anxiety.

## Anti-Patterns (never use)
- Purple/violet gradients
- 3-column icon grids with colored circles
- Centered everything with uniform spacing
- Uniform bubbly border-radius on all elements
- Generic hero illustrations or decorative blobs
- Blue accent colors
- Inter, Roboto, Arial, Helvetica as primary fonts

## Decisions Log
| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-03-31 | Initial design system created | Created by /design-consultation with competitive research (Vercel, Railway, Linear) + outside voices (Codex, Claude subagent). All three models independently converged on burnt orange accent. |
| 2026-03-31 | Burnt orange accent over blue | Every dev tool and LLM gateway uses blue. Orange suggests routing, control, warmth. Unanimous across 3 independent design proposals. |
| 2026-03-31 | Satoshi over Geist/Inter | Geometric sans with character. Avoids the Vercel-clone aesthetic while staying professional. |
| 2026-03-31 | Warm neutrals over blue-gray | Matches the orange accent. Creates cohesion. Blue-gray would fight the warm accent. |
