# DESIGN.md — CrossCheck demo (HyperFrames)

## Style prompt
Dark, technical, "knowledge-graph" motion graphics. Clean data-viz aesthetic with
a branded teal/ember palette. Product-demo pacing (measured, confident), matching
the en-GB-Ryan narration.

## Colors
- Background: `#0a0e17` (near-black navy) — solid, radial glow accents only
- Foreground / text: `#e8eef9`
- Muted text: `#8b96ab`
- Primary accent (graph / trust): `#2dd4bf` (teal)
- Conflict accent: `#fb7185` (ember red) — reserved for CONTRADICTS / CONFLICT
- Supersede accent: `#fbbf24` (amber) — STALE / SUPERSEDES
- Support accent: `#7c9bff` (indigo) — SUPPORTS

## Typography
- Headlines: `Space Grotesk` (700) — techy but warm
- Body / labels: `JetBrains Mono` — data-log feel
- Captions: `Outfit` (900, uppercase) — big, readable

## Motion character
Measured entrance (fade + rise, power2.out), nodes "pop" onto a graph with
elastic back.out, edge lines draw with scaleX from origin. Graph edges animate in
one at a time to tell the relationship story. Subtle ambient glow pulsing behind
the graph (2-3% scale, slow).

## What NOT to do
- No equalizer bars / spectrum / rainbow cycling / generic particle fields.
- No full-screen linear gradient (H.264 banding) — radial glow or solid only.
- No jump cuts between scenes — always a transition.
- No random / Date.now / wall-clock — fully seeded deterministic.
- No repeat:-1 anywhere; compute finite repeat counts.
