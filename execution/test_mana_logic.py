import os
import sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from screen_capture import (
    analyze_hp_patch,
    analyze_mana_patch,
    analyze_skill_patch,
    get_region_pixels,
    is_valid_hp_color,
    is_valid_mana_color,
)
from monitor_stats import (
    ManaDecisionEngine,
    ResourceDecisionEngine,
    SkillDecisionEngine,
)


def make_patch(rgb, size=7):
    return np.full((size, size, 3), rgb, dtype=np.uint8)


def make_mixed_patch(rgb_a, rgb_b, ratio_a, size=7):
    total = size * size
    count_a = int(round(total * ratio_a))
    flat = np.empty((total, 3), dtype=np.uint8)
    flat[:count_a] = rgb_a
    flat[count_a:] = rgb_b
    return flat.reshape((size, size, 3))


def test_mana_color_scenarios():
    calibrated = (20, 85, 195)
    assert is_valid_mana_color(calibrated)

    full_cases = [
        ("Azul padrão", (20, 85, 195)),
        ("Redemoinho escuro no mapa", (10, 42, 115)),
        ("Sombra profunda azul", (12, 32, 78)),
        ("Brilho ciano de recuperação ativa do frasco", (75, 185, 242)),
        ("Espuma/reflexo ciano claro no topo", (120, 205, 250)),
        ("Iluminação de mapa alterada (-45 B)", (15, 65, 150)),
    ]
    for name, rgb in full_cases:
        res = analyze_mana_patch(make_patch(rgb), target_rgb=calibrated)
        assert res["state"] == "MANA_OK", f"Falhou em '{name}' {rgb}: {res}"

    low_cases = [
        ("Vidro vazio quase preto", (12, 14, 18)),
        ("Vidro vazio cinza escuro", (28, 30, 34)),
        ("Vidro vazio levemente azulado muito escuro", (18, 24, 38)),
        ("Vidro vazio marrom/cinza do mapa", (38, 34, 30)),
    ]
    for name, rgb in low_cases:
        res = analyze_mana_patch(make_patch(rgb), target_rgb=calibrated)
        assert res["state"] == "MANA_LOW", f"Falhou em '{name}' {rgb}: {res}"

    occluded_cases = [
        ("Tooltip branco", (235, 235, 235)),
        ("Flash de fogo laranja", (245, 130, 30)),
        ("VFX veneno verde", (40, 200, 80)),
        ("Barra de Spirit dourada", (225, 185, 65)),
        ("UI cinza claro", (145, 145, 150)),
    ]
    for name, rgb in occluded_cases:
        res = analyze_mana_patch(make_patch(rgb), target_rgb=calibrated)
        assert res["state"] == "OCCLUDED", f"Falhou em '{name}' {rgb}: {res}"

    assert analyze_mana_patch(make_patch((0, 0, 0)), target_rgb=calibrated)["state"] == "BLACK_SCREEN"
    assert analyze_mana_patch(make_mixed_patch((20, 85, 195), (18, 20, 24), 0.55), calibrated)["state"] == "MANA_OK"
    assert analyze_mana_patch(make_mixed_patch((20, 85, 195), (18, 20, 24), 0.15), calibrated)["state"] == "MANA_LOW"

    dark_calibrated = (12, 30, 68)
    assert analyze_mana_patch(make_patch((20, 25, 42)), target_rgb=dark_calibrated)["state"] == "MANA_LOW"
    print("[OK] Classificação de cor/patch de Mana.")


def test_hp_color_and_engine_scenarios():
    calibrated = (185, 22, 22)
    assert is_valid_hp_color(calibrated)
    assert not is_valid_hp_color((20, 85, 195))

    full_cases = [
        ("Vermelho padrão", (185, 22, 22)),
        ("Carmesim escuro no mapa", (95, 15, 18)),
        ("Sombra vermelha profunda", (65, 12, 15)),
        ("Brilho rosado de recuperação ativa do frasco", (240, 95, 95)),
        ("Destaque brilhante vermelho", (235, 50, 45)),
    ]
    for name, rgb in full_cases:
        res = analyze_hp_patch(make_patch(rgb), target_rgb=calibrated)
        assert res["state"] == "HP_OK", f"HP falhou em '{name}' {rgb}: {res}"

    poison_cases = [
        ("Veneno verde clássico", (50, 205, 55)),
        ("Veneno verde-azulado", (35, 165, 115)),
    ]
    for name, rgb in poison_cases:
        res = analyze_hp_patch(make_patch(rgb), target_rgb=calibrated)
        assert res["state"] == "HP_POISONED", f"Veneno falhou em '{name}' {rgb}: {res}"

    low_cases = [
        ("Vidro vazio quase preto", (15, 12, 12)),
        ("Vidro vazio cinza escuro", (30, 28, 28)),
        ("Vidro vazio avermelhado muito escuro", (35, 20, 20)),
    ]
    for name, rgb in low_cases:
        res = analyze_hp_patch(make_patch(rgb), target_rgb=calibrated)
        assert res["state"] == "HP_LOW", f"HP baixo falhou em '{name}' {rgb}: {res}"

    occluded_cases = [
        ("Energy Shield / VFX azul", (60, 150, 240)),
        ("Tooltip branco", (240, 240, 240)),
        ("VFX fogo laranja", (245, 135, 25)),
        ("Dourado UI", (230, 190, 60)),
    ]
    for name, rgb in occluded_cases:
        res = analyze_hp_patch(make_patch(rgb), target_rgb=calibrated)
        assert res["state"] == "OCCLUDED", f"Oclusão HP falhou em '{name}' {rgb}: {res}"

    assert analyze_hp_patch(make_patch((0, 0, 0)), target_rgb=calibrated)["state"] == "BLACK_SCREEN"

    hp_engine = ResourceDecisionEngine(
        cooldown=1.0,
        confirm_frames=2,
        ok_states=("HP_OK", "HP_POISONED"),
        low_state="HP_LOW",
        trigger_action="USE_HP",
    )
    # Veneno não usa poção e zera streak
    assert not hp_engine.evaluate({"state": "HP_LOW"}, now=1.0, is_focused=True)["should_use"]
    dp = hp_engine.evaluate({"state": "HP_POISONED"}, now=1.1, is_focused=True)
    assert not dp["should_use"] and dp["action"] == "POISONED" and hp_engine.low_streak == 0

    # 2 frames baixos -> dispara USE_HP
    assert not hp_engine.evaluate({"state": "HP_LOW"}, now=2.0, is_focused=True)["should_use"]
    dh = hp_engine.evaluate({"state": "HP_LOW"}, now=2.1, is_focused=True)
    assert dh["should_use"] and dh["action"] == "USE_HP"
    print("[OK] Classificação e motor de decisão de Vida (HP).")


def test_mana_decision_engine():
    engine = ManaDecisionEngine(cooldown=2.0, confirm_frames=2)
    low = {"state": "MANA_LOW"}
    ok = {"state": "MANA_OK"}
    occ = {"state": "OCCLUDED"}

    d1 = engine.evaluate(low, now=10.0, is_focused=True)
    assert not d1["should_use"] and d1["action"] == "CONFIRMING"
    d2 = engine.evaluate(ok, now=10.1, is_focused=True)
    assert not d2["should_use"] and d2["action"] == "OK" and engine.low_streak == 0

    assert not engine.evaluate(low, now=11.0, is_focused=True)["should_use"]
    d4 = engine.evaluate(occ, now=11.1, is_focused=True)
    assert not d4["should_use"] and d4["action"] == "OCCLUDED" and engine.low_streak == 0

    assert not engine.evaluate(low, now=12.0, is_focused=True)["should_use"]
    d6 = engine.evaluate(low, now=12.1, is_focused=True)
    assert d6["should_use"] and d6["action"] == "USE_MANA"

    d7 = engine.evaluate(low, now=13.0, is_focused=True)
    assert not d7["should_use"] and d7["action"] == "COOLDOWN" and engine.low_streak == 0

    d8 = engine.evaluate(low, now=14.2, is_focused=True)
    assert not d8["should_use"] and d8["action"] == "CONFIRMING" and d8["streak"] == 1
    d9 = engine.evaluate(low, now=14.3, is_focused=True)
    assert d9["should_use"] and d9["action"] == "USE_MANA"

    d10 = engine.evaluate(low, now=20.0, is_focused=False)
    assert not d10["should_use"] and d10["action"] == "PAUSED_UNFOCUSED" and engine.low_streak == 0
    print("[OK] Motor de decisão de Mana.")


def test_skill_patch_and_combo_engine():
    target_icon = (60, 175, 235)  # Ícone azul gelo (ex: Bomba de Gelo pronta)

    # Pronta (cor exata e leve variação)
    assert analyze_skill_patch(make_patch((60, 175, 235), size=5), target_icon)["is_ready"]
    assert analyze_skill_patch(make_patch((70, 165, 220), size=5), target_icon)["is_ready"]

    # Em cooldown (escurecida) ou tela preta -> NÃO pronta
    assert not analyze_skill_patch(make_patch((20, 55, 75), size=5), target_icon)["is_ready"]
    assert analyze_skill_patch(make_patch((0, 0, 0), size=5), target_icon)["state"] == "BLACK_SCREEN"

    # Cenário exato do usuário: Bomba de Gelo (q) + Orb de Raio (e), delay 0.3s, pausa 8.0s
    combo_eng = SkillDecisionEngine(key="q", combo_key="e", combo_delay=0.3, pause=8.0, confirm_frames=2)
    ready = {"state": "SKILL_READY"}
    not_ready = {"state": "SKILL_NOT_READY"}

    # 1 frame pronto + 1 não pronto -> não casta
    assert combo_eng.evaluate(ready, now=10.0, is_focused=True)["action"] == "CONFIRMING"
    assert combo_eng.evaluate(not_ready, now=10.1, is_focused=True)["action"] == "SKILL_NOT_READY"

    # 2 frames prontos consecutivos -> casta Skill 1 ('q') e agenda combo ('e') para 11.4
    assert combo_eng.evaluate(ready, now=11.0, is_focused=True)["action"] == "CONFIRMING"
    r1 = combo_eng.evaluate(ready, now=11.1, is_focused=True)
    assert r1["cast_keys"] == ["q"] and r1["action"] == "CAST_PRIMARY"
    assert not combo_eng.needs_pixel_check(11.2)

    # Aguardando delay do combo (não bloqueia loop principal)
    r2 = combo_eng.evaluate(None, now=11.2, is_focused=True)
    assert r2["cast_keys"] == [] and r2["action"] == "WAITING_COMBO"

    # Chegou em 11.4 -> dispara Skill 2 ('e') e inicia pausa de 8.0s (até 19.4)
    r3 = combo_eng.evaluate(None, now=11.4, is_focused=True)
    assert r3["cast_keys"] == ["e"] and r3["action"] == "CAST_COMBO"
    assert not combo_eng.needs_pixel_check(15.0)

    # Durante os 8 segundos de pausa -> não casta e não acumula streak
    r4 = combo_eng.evaluate(None, now=15.0, is_focused=True)
    assert r4["cast_keys"] == [] and r4["action"] == "PAUSED" and combo_eng.ready_streak == 0

    # Após 19.4 -> volta a verificar pixel e exige 2 confirmações novas
    assert combo_eng.needs_pixel_check(19.5)
    assert combo_eng.evaluate(ready, now=19.5, is_focused=True)["action"] == "CONFIRMING"
    r5 = combo_eng.evaluate(ready, now=19.6, is_focused=True)
    assert r5["cast_keys"] == ["q"] and r5["action"] == "CAST_PRIMARY"

    # Perda de foco no PoE2 no meio do combo -> cancela combo pendente!
    r6 = combo_eng.evaluate(None, now=19.7, is_focused=False)
    assert r6["action"] == "PAUSED_UNFOCUSED" and combo_eng.pending_combo_at is None

    # Skill com delay=0.0 -> casta ambas de uma vez e entra em pausa
    instant_combo = SkillDecisionEngine(key="q", combo_key="e", combo_delay=0.0, pause=8.0, confirm_frames=1)
    ri = instant_combo.evaluate(ready, now=30.0, is_focused=True)
    assert ri["cast_keys"] == ["q", "e"] and ri["action"] == "CAST_BOTH"
    assert not instant_combo.needs_pixel_check(35.0)
    assert instant_combo.needs_pixel_check(38.1)

    # Skill simples (sem combo) -> casta e aguarda pausa
    single = SkillDecisionEngine(key="r", combo_key="", pause=5.0, confirm_frames=2)
    assert single.evaluate(ready, now=40.0, is_focused=True)["cast_keys"] == []
    rs = single.evaluate(ready, now=40.1, is_focused=True)
    assert rs["cast_keys"] == ["r"] and not single.needs_pixel_check(44.0)
    assert single.needs_pixel_check(45.2)

    # Smoke test real de captura de tela
    patch = get_region_pixels(10, 10, radius=2)
    assert patch.shape == (5, 5, 3)

    # --- Modo INATIVA (skills por carga, ex: Frenzy) ---
    inactive_icon = (45, 50, 52)  # Ícone acinzentado/apagado no Hideout sem Frenzy
    # Continua inativa (exato ou leve oscilação de iluminação no mapa) -> NÃO pronta
    assert not analyze_skill_patch(
        make_patch((45, 50, 52), size=5), inactive_icon, trigger_mode="inactive"
    )["is_ready"]
    assert not analyze_skill_patch(
        make_patch((52, 56, 60), size=5), inactive_icon, trigger_mode="inactive"
    )["is_ready"]

    # Escureceu por menu Esc ou fade -> SKILL_DIMMED (NÃO dispara falso positivo!)
    dimmed = analyze_skill_patch(
        make_patch((16, 18, 20), size=5), inactive_icon, trigger_mode="inactive"
    )
    assert not dimmed["is_ready"] and dimmed["state"] == "SKILL_DIMMED"

    # Tela preta de loading -> BLACK_SCREEN (NÃO dispara!)
    blk = analyze_skill_patch(
        make_patch((0, 0, 0), size=5), inactive_icon, trigger_mode="inactive"
    )
    assert not blk["is_ready"] and blk["state"] == "BLACK_SCREEN"

    # Gerou cargas de Frenzy -> ícone acende com cor/brilho -> SKILL_READY!
    lit_frenzy = analyze_skill_patch(
        make_patch((80, 195, 110), size=5), inactive_icon, trigger_mode="inactive"
    )
    assert lit_frenzy["is_ready"] and lit_frenzy["state"] == "SKILL_READY"

    # Ícone inativo cinza claro que ganha saturação ao ativar -> SKILL_READY!
    lit_sat = analyze_skill_patch(
        make_patch((95, 42, 22), size=5), (90, 90, 90), trigger_mode="inactive"
    )
    assert lit_sat["is_ready"] and lit_sat["state"] == "SKILL_READY"

    print("[OK] Classificação e motor de Skills (Ativa, Inativa/Frenzy, Pausa, Combo e Foco).")


if __name__ == "__main__":
    test_mana_color_scenarios()
    test_hp_color_and_engine_scenarios()
    test_mana_decision_engine()
    test_skill_patch_and_combo_engine()
    print("=== TODOS OS TESTES PASSARAM COM SUCESSO ===")
