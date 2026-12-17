# Directive: Auto-Potion & Skill Combo System

## Objective
Automatically use Life and Mana potions and cast pixel-triggered Skills (with optional paired Combo skills and post-cast pause timers) with high accuracy and strict PoE2 focus safety.

## Global Rules
- **PoE2 Focus Guard (Always On)**: Every automated check and input (HP, Mana, Skills, and pending Combo casts) runs **only** while Path of Exile / Path of Exile 2 is the active foreground window. Losing focus immediately pauses the loop, resets all debounce streaks, and cancels pending combo casts.
- **Persistent Storage (`%APPDATA%\Poe2-Bot`)**: All user profiles, settings (`config.json`), and logs are stored strictly in `AppData\Roaming\Poe2-Bot`, auto-created on first launch so nothing is saved alongside the executable.
- **Protected `Default` Profile**: First launch opens on `Default` with all bot controls hidden behind a welcome screen prompting the user to create a new profile. `Default` cannot be edited, renamed, deleted, or executed.

## Parameters
- **Check Frequency**: `0.1s` (100ms)
- **Life (HP)**: Key (default `1`), Cooldown (default `1.0s`), Confirmation frames (default `2`), `7x7` patch.
- **Mana**: Key (default `2`), Cooldown (default `2.0s`), Confirmation frames (default `2`), `7x7` patch.
- **Skills (S1–S6)**:
  - `key`: Primary skill key (monitored via `5x5` pixel patch captured with `P`).
  - `combo_key`: Optional secondary skill key cast together with `key` (e.g., Frost Bomb + Orb of Storms).
  - `combo_delay`: Non-blocking delay in seconds between `key` and `combo_key` (default `0.3s`).
  - `pause`: Seconds to wait after finishing the cast sequence before checking that skill's pixel again (replaces legacy periodic timers).
  - `trigger_mode`: `"active"` (default — capture while ready, casts when pixel matches) or `"inactive"` (for charge-gated skills like Frenzy — capture while inactive/disabled, casts when icon changes & lights up, ignoring black screens and Esc menu dimming).
  - `confirm_frames`: Consecutive `SKILL_READY` reads before firing (default `2`).
- **Unified Debug Mode**: Optional (`debug_mode`), displaying live HP, Mana, Focus, and Skill states in the GUI and logging transitions to `.tmp/bot_debug.log`.

## Layer 3 Tools
- `execution/app_paths.py`: Resolves and auto-creates `%APPDATA%\Poe2-Bot` paths for `config.json` and logs.
- `execution/screen_capture.py`: Multi-monitor region capture, HSV classifiers for Mana (`7x7`), HP (`7x7` + poison guard), and Skills (`5x5`), plus Windows foreground focus check.
- `execution/monitor_stats.py`: Main loop with `ResourceDecisionEngine` (HP & Mana), `SkillDecisionEngine` (Pixel + Pause + Non-blocking Combo), and unified telemetry.
- `execution/potion_controls.py`: DirectX-friendly keypress execution (`30ms` hold) and mouse button support.
- `execution/app_gui.py`: GUI with presets, validated HP/Mana/Skill capture, standardized 2-frame debounce, "Tempo de aguarde (s)" labels, ESC-to-clear hotkeys, Skill Combo/Pause table, and per-profile Build Link card opening in the user's default browser.
- `execution/test_mana_logic.py` & `execution/test_hp_logic.py`: Deterministic test suites covering HP, Mana, Skills, Combos, and Focus Guard.

## Logic Flow
1. **Focus Check**: If foreground window is not Path of Exile, reset all streaks, cancel pending combos, and sleep.
2. **Life (HP)**: Capture `7x7` patch -> classify `HP_OK` (crimson/red & active recovery glow), `HP_POISONED` (green poison), `OCCLUDED` (tooltips/ES/VFX), `BLACK_SCREEN`, or `HP_LOW` -> pass to `ResourceDecisionEngine` (debounce + cooldown).
3. **Mana**: Capture `7x7` patch -> classify `MANA_OK` (blue swirls & cyan active flask recovery glow), `OCCLUDED`, `BLACK_SCREEN`, or `MANA_LOW` -> pass to `ResourceDecisionEngine` (debounce + cooldown).
4. **Skills (Pixel + Pause + Combo)**:
   - For each enabled skill with a configured `key` and captured pixel:
   - If a combo cast is scheduled (`pending_combo_at`), fire `combo_key` when due without blocking HP/Mana, then start the full `pause` timer.
   - While paused (`now < pause_until`), skip pixel capture completely.
   - Otherwise capture `5x5` patch -> verify RGB + HSV brightness/hue match (`SKILL_READY`) -> after `confirm_frames` consecutive reads, cast `key`, schedule/cast `combo_key` if set, and enter `pause` for X seconds.

## Edge Cases & Learnings
- **Active Flask Recovery Shimmer**: Both Life (rose-red) and Mana (cyan-blue) globes glow brighter while a flask is recovering; HSV classifiers treat recovery shimmers as OK to prevent spam loops.
- **Non-Blocking Combo Delay**: Waiting between Skill 1 and Skill 2 uses timestamp scheduling (`pending_combo_at`) instead of `time.sleep`, ensuring HP and Mana monitoring is never delayed during combat.
- **Calibration Validation**: Capturing `H` (HP) or `M` (Mana) validates the `7x7` median color immediately and warns if it does not look like Life red or Mana blue.
- **DirectX Dropped Inputs**: `use_potion` holds keys for `30ms` instead of instant 0ms pulses.
