import json
import os
import time
from datetime import datetime

try:
    from app_paths import DEFAULT_PRESET_NAME, get_config_path, get_debug_log_path
    from screen_capture import (
        check_hp_status,
        check_mana_status,
        check_skill_status,
        get_foreground_window_title,
        is_poe_window_focused,
    )
    from potion_controls import use_potion
except ImportError:
    from execution.app_paths import DEFAULT_PRESET_NAME, get_config_path, get_debug_log_path
    from execution.screen_capture import (
        check_hp_status,
        check_mana_status,
        check_skill_status,
        get_foreground_window_title,
        is_poe_window_focused,
    )
    from execution.potion_controls import use_potion

MAX_DEBUG_LOG_BYTES = 1_000_000


class ResourceDecisionEngine:
    """
    Máquina de decisão determinística para poções (Vida e Mana):
    - Exige N leituras consecutivas confirmadas de recurso baixo (debounce)
    - Respeita cooldown independente (sem acumular streak durante cooldown)
    - Ignora quadros com oclusão (tooltip/VFX/UI), veneno (HP), tela preta ou janela fora de foco
    """

    def __init__(
        self,
        cooldown=2.0,
        confirm_frames=2,
        ok_states=("MANA_OK",),
        low_state="MANA_LOW",
        trigger_action="USE_MANA",
    ):
        self.cooldown = max(0.1, float(cooldown))
        self.confirm_frames = max(1, int(confirm_frames))
        self.ok_states = tuple(ok_states)
        self.low_state = low_state
        self.trigger_action = trigger_action
        self.low_streak = 0
        self.last_use = 0.0
        self.last_trigger_time = None

    def reset(self):
        self.low_streak = 0

    def evaluate(self, analysis, now, is_focused=True):
        cooldown_remaining = (
            max(0.0, self.cooldown - (now - self.last_use))
            if self.last_use > 0.0
            else 0.0
        )

        if not is_focused:
            self.low_streak = 0
            return {
                "should_use": False,
                "action": "PAUSED_UNFOCUSED",
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "cooldown_remaining": cooldown_remaining,
            }

        state = analysis.get("state", self.ok_states[0])

        if state == "HP_POISONED":
            self.low_streak = 0
            return {
                "should_use": False,
                "action": "POISONED",
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "cooldown_remaining": cooldown_remaining,
            }

        if state in self.ok_states:
            self.low_streak = 0
            return {
                "should_use": False,
                "action": "OK",
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "cooldown_remaining": cooldown_remaining,
            }

        if state in ("OCCLUDED", "BLACK_SCREEN"):
            self.low_streak = 0
            return {
                "should_use": False,
                "action": state,
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "cooldown_remaining": cooldown_remaining,
            }

        if state != self.low_state:
            self.low_streak = 0
            return {
                "should_use": False,
                "action": state,
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "cooldown_remaining": cooldown_remaining,
            }

        # Estado de recurso baixo (HP_LOW ou MANA_LOW)
        if self.last_use > 0.0 and cooldown_remaining > 0.0:
            # Não acumula streak durante o cooldown para exigir nova confirmação após o frasco atuar
            self.low_streak = 0
            return {
                "should_use": False,
                "action": "COOLDOWN",
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "cooldown_remaining": cooldown_remaining,
            }

        self.low_streak += 1
        if self.low_streak < self.confirm_frames:
            return {
                "should_use": False,
                "action": "CONFIRMING",
                "streak": self.low_streak,
                "confirm_frames": self.confirm_frames,
                "cooldown_remaining": 0.0,
            }

        self.last_use = now
        self.last_trigger_time = now
        self.low_streak = 0
        return {
            "should_use": True,
            "action": self.trigger_action,
            "streak": self.confirm_frames,
            "confirm_frames": self.confirm_frames,
            "cooldown_remaining": self.cooldown,
        }


# Alias de compatibilidade
ManaDecisionEngine = ResourceDecisionEngine


class SkillDecisionEngine:
    """
    Máquina de decisão para habilidades castadas por pixel com:
    - Debounce de leituras consecutivas (confirm_frames)
    - Combo opcional (Skill 1 + Delay não-bloqueante + Skill 2)
    - Pausa configurável (X segundos) após o cast antes de voltar a verificar o pixel
    - Respeito estrito ao foco na janela do PoE2
    """

    def __init__(
        self,
        key,
        combo_key="",
        combo_delay=0.3,
        pause=5.0,
        confirm_frames=2,
    ):
        self.key = str(key or "").strip()
        self.combo_key = str(combo_key or "").strip()
        self.combo_delay = max(0.0, float(combo_delay))
        self.pause = max(0.0, float(pause))
        self.confirm_frames = max(1, int(confirm_frames))
        self.ready_streak = 0
        self.pause_until = 0.0
        self.pending_combo_at = None

    def reset_for_unfocused(self):
        self.ready_streak = 0
        self.pending_combo_at = None

    def needs_pixel_check(self, now):
        """Retorna False enquanto estiver aguardando combo ou em pausa pós-cast."""
        if self.pending_combo_at is not None:
            return False
        return now >= self.pause_until

    def evaluate(self, analysis, now, is_focused=True):
        if not is_focused:
            self.reset_for_unfocused()
            return {
                "cast_keys": [],
                "action": "PAUSED_UNFOCUSED",
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "pause_remaining": max(0.0, self.pause_until - now),
            }

        # 1. Verifica se há uma skill de combo agendada para disparar agora
        if self.pending_combo_at is not None:
            if now >= self.pending_combo_at:
                self.pending_combo_at = None
                self.pause_until = now + self.pause
                return {
                    "cast_keys": [self.combo_key],
                    "action": "CAST_COMBO",
                    "streak": 0,
                    "confirm_frames": self.confirm_frames,
                    "pause_remaining": self.pause,
                }
            return {
                "cast_keys": [],
                "action": "WAITING_COMBO",
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "pause_remaining": max(0.0, self.pending_combo_at - now),
            }

        # 2. Durante a pausa configurada, não verifica nem acumula streak
        if now < self.pause_until:
            self.ready_streak = 0
            return {
                "cast_keys": [],
                "action": "PAUSED",
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "pause_remaining": self.pause_until - now,
            }

        # 3. Avalia leitura do pixel da skill
        state = (analysis or {}).get("state", "SKILL_NOT_READY")
        if state != "SKILL_READY":
            self.ready_streak = 0
            return {
                "cast_keys": [],
                "action": state,
                "streak": 0,
                "confirm_frames": self.confirm_frames,
                "pause_remaining": 0.0,
            }

        self.ready_streak += 1
        if self.ready_streak < self.confirm_frames:
            return {
                "cast_keys": [],
                "action": "CONFIRMING",
                "streak": self.ready_streak,
                "confirm_frames": self.confirm_frames,
                "pause_remaining": 0.0,
            }

        # Confirmado pronto! Dispara Skill 1 e agenda Skill 2 (se houver combo)
        self.ready_streak = 0
        if self.combo_key:
            if self.combo_delay <= 0.05:
                self.pause_until = now + self.pause
                return {
                    "cast_keys": [self.key, self.combo_key],
                    "action": "CAST_BOTH",
                    "streak": self.confirm_frames,
                    "confirm_frames": self.confirm_frames,
                    "pause_remaining": self.pause,
                }
            self.pending_combo_at = now + self.combo_delay
            return {
                "cast_keys": [self.key],
                "action": "CAST_PRIMARY",
                "streak": self.confirm_frames,
                "confirm_frames": self.confirm_frames,
                "pause_remaining": self.combo_delay,
            }

        self.pause_until = now + self.pause
        return {
            "cast_keys": [self.key],
            "action": "CAST_PRIMARY",
            "streak": self.confirm_frames,
            "confirm_frames": self.confirm_frames,
            "pause_remaining": self.pause,
        }


def load_config():
    config_file = get_config_path()
    if not os.path.exists(config_file):
        return None
    try:
        with open(config_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _append_debug_log(message):
    try:
        debug_log_file = get_debug_log_path()
        if os.path.exists(debug_log_file) and os.path.getsize(debug_log_file) > MAX_DEBUG_LOG_BYTES:
            with open(debug_log_file, "w", encoding="utf-8") as f:
                f.write("--- Log rotacionado automaticamente ---\n")
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        with open(debug_log_file, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {message}\n")
    except Exception:
        pass


def _coords_configured(coords):
    return (
        isinstance(coords, (list, tuple))
        and len(coords) == 2
        and not (int(coords[0]) == 0 and int(coords[1]) == 0)
    )


def run_bot(stop_event=None, status_callback=None):
    config = load_config()
    if not config:
        print("Erro ao carregar config.json")
        return

    active_name = config.get("active_preset", DEFAULT_PRESET_NAME)
    presets = config.get("presets", {})

    if active_name.lower() == DEFAULT_PRESET_NAME.lower():
        print("Perfil Default é bloqueado. Crie ou selecione um perfil personalizado para iniciar o bot.")
        return

    if active_name not in presets:
        print(f"Erro: Perfil '{active_name}' não encontrado.")
        return

    data = presets[active_name]

    try:
        hp_cfg = data["hp"]
        hp_coords = hp_cfg["coords"]
        hp_color = hp_cfg["color"]
        hp_key = hp_cfg["key"]
        hp_cooldown = float(hp_cfg.get("cooldown", data.get("cooldown", 1.0)))
        hp_confirm_frames = int(hp_cfg.get("confirm_frames", 2))
        hp_tolerance = int(hp_cfg.get("tolerance", 45))
        hp_radius = int(hp_cfg.get("sample_radius", 3))

        mana_cfg = data["mana"]
        mana_coords = mana_cfg["coords"]
        mana_color = mana_cfg["color"]
        mana_key = mana_cfg["key"]
        mana_cooldown = float(mana_cfg.get("cooldown", max(float(data.get("cooldown", 1.0)), 2.0)))
        mana_confirm_frames = int(mana_cfg.get("confirm_frames", 2))
        mana_tolerance = int(mana_cfg.get("tolerance", 45))
        mana_radius = int(mana_cfg.get("sample_radius", 3))

        check_interval = float(data.get("interval", 0.1))
        debug_mode = bool(data.get("debug_mode", data.get("debug_mana", False)))
        skills = data.get("skills", [])
    except (KeyError, ValueError, TypeError) as e:
        print(f"Erro na estrutura do perfil '{active_name}': {e}")
        return

    hp_engine = ResourceDecisionEngine(
        cooldown=hp_cooldown,
        confirm_frames=hp_confirm_frames,
        ok_states=("HP_OK", "HP_POISONED"),
        low_state="HP_LOW",
        trigger_action="USE_HP",
    )

    mana_engine = ResourceDecisionEngine(
        cooldown=mana_cooldown,
        confirm_frames=mana_confirm_frames,
        ok_states=("MANA_OK",),
        low_state="MANA_LOW",
        trigger_action="USE_MANA",
    )

    skill_runners = []
    for idx, skill in enumerate(skills):
        pause_val = skill.get("pause", skill.get("timer", 5.0))
        engine = SkillDecisionEngine(
            key=skill.get("key", ""),
            combo_key=skill.get("combo_key", ""),
            combo_delay=skill.get("combo_delay", 0.3),
            pause=pause_val,
            confirm_frames=skill.get("confirm_frames", 2),
        )
        skill_runners.append({
            "slot": idx + 1,
            "enabled": bool(skill.get("enabled", False)),
            "pixel_coords": skill.get("pixel_coords", [0, 0]),
            "pixel_color": skill.get("pixel_color", [0, 0, 0]),
            "trigger_mode": str(skill.get("trigger_mode", "active")).strip().lower(),
            "tolerance": int(skill.get("tolerance", 38)),
            "sample_radius": int(skill.get("sample_radius", 2)),
            "engine": engine,
        })

    print(
        f"=== Bot iniciado no perfil: {active_name} | Regra Global: PoE2 focado | "
        f"HP cd={hp_cooldown}s ({hp_confirm_frames}x) | "
        f"Mana cd={mana_cooldown}s ({mana_confirm_frames}x) ==="
    )
    if debug_mode:
        _append_debug_log(
            f"START preset='{active_name}' hp={hp_coords} mana={mana_coords} "
            f"hp_cd={hp_cooldown}s mana_cd={mana_cooldown}s"
        )

    last_log_signature = None
    last_log_ts = 0.0

    try:
        while stop_event is None or not stop_event.is_set():
            now = time.time()

            # REGRA GLOBAL DO APP: só atua quando Path of Exile / PoE2 estiver em foco
            if not is_poe_window_focused():
                hp_engine.reset()
                mana_engine.reset()
                for sr in skill_runners:
                    sr["engine"].reset_for_unfocused()

                win_title = get_foreground_window_title()
                if status_callback:
                    status_callback({
                        "focused": False,
                        "window_title": win_title,
                        "has_trigger": False,
                        "hp": {"action": "PAUSED_UNFOCUSED", "coords": hp_coords, "target": hp_color},
                        "mana": {"action": "PAUSED_UNFOCUSED", "coords": mana_coords, "target": mana_color},
                        "skills": [],
                    })
                if debug_mode and (last_log_signature != "PAUSED_UNFOCUSED" or now - last_log_ts > 5.0):
                    _append_debug_log(f"PAUSED_UNFOCUSED window='{win_title}'")
                    last_log_signature = "PAUSED_UNFOCUSED"
                    last_log_ts = now
                time.sleep(max(check_interval, 0.15))
                continue

            has_trigger = False
            hp_telemetry = None
            mana_telemetry = None
            skills_telemetry = []

            # --- 1. VIDA (HP: Patch 7x7 + HSV + Veneno + Oclusão + Debounce) ---
            if _coords_configured(hp_coords) and hp_key:
                hp_analysis = check_hp_status(
                    hp_coords[0],
                    hp_coords[1],
                    target_rgb=hp_color,
                    radius=hp_radius,
                    tolerance=hp_tolerance,
                )
                hp_dec = hp_engine.evaluate(hp_analysis, now, is_focused=True)
                if hp_dec["should_use"]:
                    has_trigger = True
                    print(
                        f"HP baixo confirmado ({hp_dec['streak']}/{hp_dec['confirm_frames']})! "
                        f"RGB={hp_analysis['median_rgb']} Verm={hp_analysis['red_ratio']*100:.0f}% "
                        f"-> Usando {hp_key}"
                    )
                    use_potion(hp_key)
                hp_telemetry = {
                    "action": hp_dec["action"],
                    "streak": hp_dec["streak"],
                    "confirm_frames": hp_dec["confirm_frames"],
                    "cooldown_remaining": hp_dec["cooldown_remaining"],
                    "coords": hp_coords,
                    "target": hp_color,
                    "analysis": hp_analysis,
                }

            # --- 2. MANA (Patch 7x7 + HSV + Oclusão + Debounce) ---
            if _coords_configured(mana_coords) and mana_key:
                mana_analysis = check_mana_status(
                    mana_coords[0],
                    mana_coords[1],
                    target_rgb=mana_color,
                    radius=mana_radius,
                    tolerance=mana_tolerance,
                )
                mana_dec = mana_engine.evaluate(mana_analysis, now, is_focused=True)
                if mana_dec["should_use"]:
                    has_trigger = True
                    print(
                        f"Mana baixa confirmada ({mana_dec['streak']}/{mana_dec['confirm_frames']})! "
                        f"RGB={mana_analysis['median_rgb']} Azul={mana_analysis['blue_ratio']*100:.0f}% "
                        f"-> Usando {mana_key}"
                    )
                    use_potion(mana_key)
                mana_telemetry = {
                    "action": mana_dec["action"],
                    "streak": mana_dec["streak"],
                    "confirm_frames": mana_dec["confirm_frames"],
                    "cooldown_remaining": mana_dec["cooldown_remaining"],
                    "coords": mana_coords,
                    "target": mana_color,
                    "analysis": mana_analysis,
                }

            # --- 3. SKILLS (Pixel 5x5 + HSV + Debounce + Combo + Pausa configurável) ---
            for sr in skill_runners:
                if not sr["enabled"]:
                    continue
                eng = sr["engine"]
                if not eng.key or not _coords_configured(sr["pixel_coords"]):
                    continue

                skill_analysis = None
                if eng.needs_pixel_check(now):
                    skill_analysis = check_skill_status(
                        sr["pixel_coords"][0],
                        sr["pixel_coords"][1],
                        target_rgb=sr["pixel_color"],
                        radius=sr["sample_radius"],
                        tolerance=sr["tolerance"],
                        trigger_mode=sr["trigger_mode"],
                    )

                sk_dec = eng.evaluate(skill_analysis, now, is_focused=True)
                if sk_dec["cast_keys"]:
                    has_trigger = True
                    for idx_k, k in enumerate(sk_dec["cast_keys"]):
                        if idx_k > 0:
                            time.sleep(0.05)
                        print(f"Skill S{sr['slot']} ({sk_dec['action']}): {k}")
                        use_potion(k)

                skills_telemetry.append({
                    "slot": sr["slot"],
                    "key": eng.key,
                    "combo_key": eng.combo_key,
                    "action": sk_dec["action"],
                    "pause_remaining": sk_dec["pause_remaining"],
                })

            if status_callback:
                status_callback({
                    "focused": True,
                    "window_title": "Path of Exile 2",
                    "has_trigger": has_trigger,
                    "hp": hp_telemetry,
                    "mana": mana_telemetry,
                    "skills": skills_telemetry,
                })

            if debug_mode:
                sig = (
                    (hp_telemetry["action"] if hp_telemetry else "-"),
                    (mana_telemetry["action"] if mana_telemetry else "-"),
                    tuple((s["slot"], s["action"]) for s in skills_telemetry),
                )
                if has_trigger or sig != last_log_signature or (now - last_log_ts >= 2.0):
                    parts = []
                    if hp_telemetry:
                        ha = hp_telemetry["analysis"]
                        parts.append(
                            f"HP={hp_telemetry['action']}({ha['red_ratio']*100:.0f}%R,{ha['median_rgb']})"
                        )
                    if mana_telemetry:
                        ma = mana_telemetry["analysis"]
                        parts.append(
                            f"MANA={mana_telemetry['action']}({ma['blue_ratio']*100:.0f}%B,{ma['median_rgb']})"
                        )
                    if skills_telemetry:
                        sk_str = ",".join(
                            f"S{s['slot']}:{s['action']}({s['pause_remaining']:.1f}s)"
                            for s in skills_telemetry
                        )
                        parts.append(f"SKILLS=[{sk_str}]")
                    _append_debug_log(" | ".join(parts) if parts else "IDLE")
                    last_log_signature = sig
                    last_log_ts = now

            time.sleep(check_interval)

    except Exception as e:
        print(f"Erro no loop do bot: {e}")
        if debug_mode:
            _append_debug_log(f"ERROR: {e}")


if __name__ == "__main__":
    run_bot()
