# FX v2 patch (index.html only)
- Stat boxes: 4 boxes only (removed nested .stat-card inside the button); colors per type; online avatar stack; usage meter; click toggles filter.
- Status colors: Online / Active / Expiring soon / Expired each have their own color + row accent; customizable in Settings > Theme > Visual FX.
- Animated background on the whole app (aurora default, + mesh/stars/grid/orbs/waves) and animated surfaces on cards, tables, sidebar, settings sections, modals.
- Light theme: translucent panels + tinted, stronger background so it is visible.
- Login: uses the selected accent color (card glow, button, inputs, background).
- New theme options: card style (glass/solid/neon), glow slider, border beam, cursor spotlight, status colors.
- One-time migration enables animated background (localStorage xp-fx2).
- Backend untouched. Not browser-tested in this environment (no browser available); JS syntax checked with node --check.
