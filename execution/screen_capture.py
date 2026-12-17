import ctypes
import numpy as np
import PIL.ImageGrab as ImageGrab


def get_foreground_window_title():
    """Retorna o título da janela atualmente em foco no Windows."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        return buff.value
    except Exception:
        return ""


def is_poe_window_focused(keywords=("path of exile",)):
    """Verifica se a janela ativa corresponde ao Path of Exile / PoE2."""
    title = get_foreground_window_title()
    if not title:
        return False
    title_lower = title.lower()
    return any(kw.lower() in title_lower for kw in keywords)


def get_region_pixels(x, y, radius=3):
    """
    Captura uma região quadrada (2*radius+1 x 2*radius+1) centrada em (x, y).
    Retorna um array numpy (H, W, 3) em uint8 RGB.
    """
    x = int(x)
    y = int(y)
    r = max(0, int(radius))
    bbox = (x - r, y - r, x + r + 1, y + r + 1)

    try:
        img = ImageGrab.grab(bbox=bbox, all_screens=True)
    except TypeError:
        img = ImageGrab.grab(bbox=bbox)
    except Exception as e:
        print(f"Aviso: Falha ao capturar região em ({x}, {y}): {e}")
        size = 2 * r + 1
        return np.zeros((size, size, 3), dtype=np.uint8)

    if img.mode != "RGB":
        img = img.convert("RGB")
    return np.asarray(img, dtype=np.uint8)


def get_pixel_color(x, y):
    """Retorna a cor RGB (r, g, b) de um único pixel."""
    patch = get_region_pixels(x, y, radius=0)
    r, g, b = patch[0, 0]
    return (int(r), int(g), int(b))


def sample_point_color(x, y, radius=3):
    """
    Captura uma área ao redor de (x, y) e retorna a cor mediana (r, g, b)
    junto com o patch completo, reduzindo ruído de animação/reflexo na calibração.
    """
    patch = get_region_pixels(x, y, radius=radius)
    flat = patch.reshape(-1, 3)
    median_rgb = tuple(int(v) for v in np.median(flat, axis=0))
    return median_rgb, patch


def rgb_array_to_hsv(rgb_flat):
    """
    Converte um array numpy (N, 3) uint8 RGB para (h_deg, s, v).
    - h_deg em [0, 360)
    - s em [0, 1]
    - v em [0, 1]
    """
    arr = np.asarray(rgb_flat, dtype=np.float32) / 255.0
    r = arr[:, 0]
    g = arr[:, 1]
    b = arr[:, 2]

    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    delta = maxc - minc

    v = maxc
    s = np.where(maxc > 0.0, delta / np.where(maxc > 0.0, maxc, 1.0), 0.0)

    h = np.zeros_like(maxc)
    nonzero = delta > 1e-6

    r_max = nonzero & (maxc == r)
    g_max = nonzero & (maxc == g) & (~r_max)
    b_max = nonzero & (~r_max) & (~g_max)

    h[r_max] = 60.0 * (((g[r_max] - b[r_max]) / delta[r_max]) % 6.0)
    h[g_max] = 60.0 * (((b[g_max] - r[g_max]) / delta[g_max]) + 2.0)
    h[b_max] = 60.0 * (((r[b_max] - g[b_max]) / delta[b_max]) + 4.0)

    return h, s, v


def rgb_to_hsv(color):
    """Converte uma única cor RGB (r, g, b) para (h_deg, s, v)."""
    h, s, v = rgb_array_to_hsv(np.array([color], dtype=np.uint8))
    return float(h[0]), float(s[0]), float(v[0])


def circular_hue_diff(h1, h2):
    """Distância angular mínima em graus [0, 180] entre dois matizes Hue."""
    diff = abs(float(h1) - float(h2)) % 360.0
    return min(diff, 360.0 - diff)


def is_color_in_range(color, target_rgb, tolerance=30):
    """Verifica se uma cor RGB está dentro de uma tolerância do alvo."""
    return all(abs(int(c) - int(t)) <= tolerance for c, t in zip(color, target_rgb))


def is_green(color):
    """
    Heurística para detectar o verde do veneno no PoE2.
    O veneno no PoE2 transforma a barra de vida em um tom de verde ou verde-azulado.
    """
    r, g, b = color
    return g > r and g >= b and g > 40


# --- CLASSIFICADOR DE MANA ---

def _mana_blue_mask(rgb_flat):
    """
    Máscara booleana dos pixels que correspondem ao líquido azul de Mana do PoE2
    (incluindo redemoinhos, iluminação de mapas e brilho ciano da recuperação ativa do frasco).
    """
    h, s, v = rgb_array_to_hsv(rgb_flat)
    r = rgb_flat[:, 0].astype(np.int16)
    g = rgb_flat[:, 1].astype(np.int16)
    b = rgb_flat[:, 2].astype(np.int16)

    return (
        (h >= 180.0)
        & (h <= 255.0)
        & (s >= 0.25)
        & (v >= 0.20)
        & (b >= 52)
        & ((b - r) >= 20)
        & (b >= g - 25)
    )


def is_valid_mana_color(color):
    """Verifica se uma cor RGB pertence à faixa de azul/ciano-azulado do globo de Mana."""
    arr = np.array([color], dtype=np.uint8)
    return bool(_mana_blue_mask(arr)[0])


def analyze_mana_patch(
    patch_rgb,
    target_rgb=None,
    tolerance=45,
    blue_threshold=0.35,
    occlusion_threshold=0.40,
):
    """
    Analisa uma região (patch) do globo de Mana e classifica seu estado:
      - MANA_OK: Líquido azul de mana (ou brilho ciano de recuperação) presente.
      - MANA_LOW: Área majoritariamente no vidro escuro/vazio do globo.
      - OCCLUDED: Coberta por tooltip, efeito de skill, UI ou cor não-azul clara.
      - BLACK_SCREEN: Região inteira em preto absoluto (tela de loading / minimizado).
    """
    arr = np.asarray(patch_rgb, dtype=np.uint8)
    flat = arr.reshape(-1, 3)

    _, s, v = rgb_array_to_hsv(flat)
    median_rgb = tuple(int(val) for val in np.median(flat, axis=0))
    med_h, med_s, med_v = rgb_to_hsv(median_rgb)

    r = flat[:, 0].astype(np.int16)
    b = flat[:, 2].astype(np.int16)

    hsv_blue = _mana_blue_mask(flat)
    use_blue_model = target_rgb is None or is_valid_mana_color(target_rgb)

    if target_rgb is not None:
        target = np.asarray(target_rgb, dtype=np.int16)
        diff = np.abs(flat.astype(np.int16) - target)
        rgb_near = np.all(diff <= tolerance, axis=1)
        if use_blue_model:
            rgb_near = rgb_near & (b >= 45) & ((b - r) >= 12)
            mana_mask = hsv_blue | rgb_near
        else:
            mana_mask = rgb_near
    else:
        mana_mask = hsv_blue

    empty_mask = (~mana_mask) & (v <= 0.36) & ((s <= 0.45) | (v <= 0.18))
    occluded_mask = ~(mana_mask | empty_mask)

    blue_ratio = float(np.mean(mana_mask))
    empty_ratio = float(np.mean(empty_mask))
    occluded_ratio = float(np.mean(occluded_mask))
    is_black_screen = int(flat.max()) <= 2

    if blue_ratio >= blue_threshold:
        state = "MANA_OK"
    elif is_black_screen:
        state = "BLACK_SCREEN"
    elif occluded_ratio >= occlusion_threshold:
        state = "OCCLUDED"
    else:
        state = "MANA_LOW"

    return {
        "state": state,
        "is_full": state == "MANA_OK",
        "is_low": state == "MANA_LOW",
        "blue_ratio": blue_ratio,
        "present_ratio": blue_ratio,
        "empty_ratio": empty_ratio,
        "occluded_ratio": occluded_ratio,
        "median_rgb": median_rgb,
        "median_hsv": (round(med_h, 1), round(med_s * 100, 1), round(med_v * 100, 1)),
        "used_blue_model": use_blue_model,
    }


def check_mana_status(
    x,
    y,
    target_rgb=None,
    radius=3,
    tolerance=45,
    blue_threshold=0.35,
    occlusion_threshold=0.40,
):
    """Captura o patch em (x, y) e executa a classificação robusta de Mana."""
    patch = get_region_pixels(x, y, radius=radius)
    result = analyze_mana_patch(
        patch,
        target_rgb=target_rgb,
        tolerance=tolerance,
        blue_threshold=blue_threshold,
        occlusion_threshold=occlusion_threshold,
    )
    result["coords"] = (int(x), int(y))
    return result


# --- CLASSIFICADOR DE VIDA (HP) ---

def _hp_red_mask(rgb_flat):
    """
    Máscara booleana dos pixels que correspondem ao líquido vermelho de Vida do PoE2
    (cobrindo vermelho escuro de sombra, carmesim padrão e brilho claro/rosado de recuperação do frasco).
    """
    h, s, v = rgb_array_to_hsv(rgb_flat)
    r = rgb_flat[:, 0].astype(np.int16)
    g = rgb_flat[:, 1].astype(np.int16)
    b = rgb_flat[:, 2].astype(np.int16)

    hue_red = (h <= 22.0) | (h >= 335.0)
    return (
        hue_red
        & (s >= 0.25)
        & (v >= 0.20)
        & (r >= 55)
        & ((r - b) >= 20)
        & ((r - g) >= 15)
    )


def _hp_poison_mask(rgb_flat):
    """
    Máscara booleana para o tom verde/esverdeado de Veneno no globo de Vida do PoE2.
    """
    h, s, v = rgb_array_to_hsv(rgb_flat)
    r = rgb_flat[:, 0].astype(np.int16)
    g = rgb_flat[:, 1].astype(np.int16)
    b = rgb_flat[:, 2].astype(np.int16)

    return (
        (h >= 65.0)
        & (h <= 175.0)
        & (s >= 0.20)
        & (v >= 0.16)
        & (g > r)
        & (g >= b - 10)
        & (g >= 40)
    )


def is_valid_hp_color(color):
    """Verifica se uma cor RGB pertence à faixa de vermelho do globo de Vida."""
    arr = np.array([color], dtype=np.uint8)
    return bool(_hp_red_mask(arr)[0])


def analyze_hp_patch(
    patch_rgb,
    target_rgb=None,
    tolerance=45,
    red_threshold=0.35,
    poison_threshold=0.35,
    occlusion_threshold=0.40,
):
    """
    Analisa uma região (patch) do globo de Vida (HP) com a mesma precisão da Mana:
      - HP_OK: Líquido vermelho de vida (ou brilho de recuperação do frasco) presente.
      - HP_POISONED: Globo esverdeado por veneno (ignorar para não desperdiçar poção).
      - HP_LOW: Vidro escuro/vazio do globo (vida abaixo do nível).
      - OCCLUDED: Tooltip, Energy Shield/VFX brilhante ou UI cobrindo o ponto.
      - BLACK_SCREEN: Tela preta absoluta (loading / minimizado).
    """
    arr = np.asarray(patch_rgb, dtype=np.uint8)
    flat = arr.reshape(-1, 3)

    _, s, v = rgb_array_to_hsv(flat)
    median_rgb = tuple(int(val) for val in np.median(flat, axis=0))
    med_h, med_s, med_v = rgb_to_hsv(median_rgb)

    r = flat[:, 0].astype(np.int16)
    g = flat[:, 1].astype(np.int16)
    b = flat[:, 2].astype(np.int16)

    hsv_red = _hp_red_mask(flat)
    poison_mask = _hp_poison_mask(flat)
    use_red_model = target_rgb is None or is_valid_hp_color(target_rgb)

    if target_rgb is not None:
        target = np.asarray(target_rgb, dtype=np.int16)
        diff = np.abs(flat.astype(np.int16) - target)
        rgb_near = np.all(diff <= tolerance, axis=1)
        if use_red_model:
            rgb_near = rgb_near & (r >= 48) & ((r - b) >= 12) & ((r - g) >= 10)
            hp_mask = hsv_red | rgb_near
        else:
            hp_mask = rgb_near
    else:
        hp_mask = hsv_red

    empty_mask = (~hp_mask) & (~poison_mask) & (v <= 0.36) & ((s <= 0.45) | (v <= 0.18))
    occluded_mask = ~(hp_mask | poison_mask | empty_mask)

    red_ratio = float(np.mean(hp_mask))
    poison_ratio = float(np.mean(poison_mask))
    empty_ratio = float(np.mean(empty_mask))
    occluded_ratio = float(np.mean(occluded_mask))
    is_black_screen = int(flat.max()) <= 2

    if red_ratio >= red_threshold:
        state = "HP_OK"
    elif poison_ratio >= poison_threshold:
        state = "HP_POISONED"
    elif is_black_screen:
        state = "BLACK_SCREEN"
    elif occluded_ratio >= occlusion_threshold:
        state = "OCCLUDED"
    else:
        state = "HP_LOW"

    return {
        "state": state,
        "is_full": state == "HP_OK",
        "is_low": state == "HP_LOW",
        "is_poisoned": state == "HP_POISONED",
        "red_ratio": red_ratio,
        "present_ratio": red_ratio,
        "poison_ratio": poison_ratio,
        "empty_ratio": empty_ratio,
        "occluded_ratio": occluded_ratio,
        "median_rgb": median_rgb,
        "median_hsv": (round(med_h, 1), round(med_s * 100, 1), round(med_v * 100, 1)),
        "used_red_model": use_red_model,
    }


def check_hp_status(
    x,
    y,
    target_rgb=None,
    radius=3,
    tolerance=45,
    red_threshold=0.35,
    poison_threshold=0.35,
    occlusion_threshold=0.40,
):
    """Captura o patch em (x, y) e executa a classificação robusta de Vida (HP)."""
    patch = get_region_pixels(x, y, radius=radius)
    result = analyze_hp_patch(
        patch,
        target_rgb=target_rgb,
        tolerance=tolerance,
        red_threshold=red_threshold,
        poison_threshold=poison_threshold,
        occlusion_threshold=occlusion_threshold,
    )
    result["coords"] = (int(x), int(y))
    return result


# --- CLASSIFICADOR DE SKILL POR PIXEL (PATCH + HSV) ---

def analyze_skill_patch(
    patch_rgb,
    target_rgb,
    tolerance=38,
    max_v_diff=0.20,
    max_h_diff=28.0,
    max_s_diff=0.30,
    trigger_mode="active",
):
    """
    Analisa uma região 5x5 do ícone de uma habilidade na barra de skills do PoE2:
      - trigger_mode == "active" (padrão):
          SKILL_READY quando a cor mediana corresponde ao estado pronto capturado.
      - trigger_mode == "inactive" (skills ativadas por cargas, ex: Frenzy):
          Você captura o pixel com a skill INATIVA/apagada; retorna SKILL_READY
          assim que o ícone muda e acende (ganha brilho/cor), ignorando tela preta
          e escurecimento de menu/Esc.
    """
    arr = np.asarray(patch_rgb, dtype=np.uint8)
    flat = arr.reshape(-1, 3)

    median_rgb = tuple(int(val) for val in np.median(flat, axis=0))
    med_h, med_s, med_v = rgb_to_hsv(median_rgb)
    tgt_h, tgt_s, tgt_v = rgb_to_hsv(target_rgb)

    if int(flat.max()) <= 2:
        return {
            "state": "BLACK_SCREEN",
            "is_ready": False,
            "match_ratio": 0.0,
            "median_rgb": median_rgb,
            "median_hsv": (round(med_h, 1), round(med_s * 100, 1), round(med_v * 100, 1)),
            "trigger_mode": trigger_mode,
        }

    target = np.asarray(target_rgb, dtype=np.int16)
    diff = np.abs(flat.astype(np.int16) - target)
    match_ratio = float(np.mean(np.all(diff <= (tolerance + 12), axis=1)))

    rgb_ok = is_color_in_range(median_rgb, target_rgb, tolerance=tolerance)
    v_ok = abs(med_v - tgt_v) <= max_v_diff

    if tgt_s >= 0.20:
        h_ok = circular_hue_diff(med_h, tgt_h) <= max_h_diff
        s_ok = abs(med_s - tgt_s) <= max_s_diff
        matches_target = rgb_ok and v_ok and h_ok and s_ok
    else:
        matches_target = rgb_ok and v_ok

    mode = str(trigger_mode or "active").strip().lower()
    if mode == "inactive":
        # No modo "Inativa", usa faixa mais justa para reconhecer que continua apagada,
        # permitindo detectar rapidamente quando a skill acende sem perder tolerância a micro-ruído.
        inact_tol = min(tolerance, 22)
        inact_rgb_ok = is_color_in_range(median_rgb, target_rgb, tolerance=inact_tol)
        inact_v_ok = abs(med_v - tgt_v) <= 0.08
        if tgt_s >= 0.20:
            still_inactive = (
                inact_rgb_ok
                and inact_v_ok
                and (circular_hue_diff(med_h, tgt_h) <= 20.0)
                and (abs(med_s - tgt_s) <= 0.15)
            )
        else:
            still_inactive = inact_rgb_ok and inact_v_ok and (abs(med_s - tgt_s) <= 0.15)

        if still_inactive:
            state = "SKILL_NOT_READY"
            is_ready = False
        else:
            # Só considera ativada se ficou mais clara, mais colorida ou claramente iluminada
            # (evita falso disparo quando o menu Esc/fade escurece o ícone inativo)
            brighter = med_v >= (tgt_v + 0.06)
            more_colorful = (med_s >= (tgt_s + 0.12)) and (med_v >= max(0.18, tgt_v - 0.03))
            lit_color_change = (not inact_rgb_ok) and (med_v >= max(0.25, tgt_v - 0.02))
            if brighter or more_colorful or lit_color_change:
                state = "SKILL_READY"
                is_ready = True
            else:
                state = "SKILL_DIMMED"
                is_ready = False
    else:
        is_ready = matches_target
        state = "SKILL_READY" if is_ready else "SKILL_NOT_READY"

    return {
        "state": state,
        "is_ready": is_ready,
        "match_ratio": match_ratio,
        "median_rgb": median_rgb,
        "median_hsv": (round(med_h, 1), round(med_s * 100, 1), round(med_v * 100, 1)),
        "trigger_mode": mode,
    }


def check_skill_status(x, y, target_rgb, radius=2, tolerance=38, trigger_mode="active"):
    """Captura patch 5x5 em (x, y) e verifica se a skill está pronta para uso."""
    patch = get_region_pixels(x, y, radius=radius)
    result = analyze_skill_patch(
        patch,
        target_rgb=target_rgb,
        tolerance=tolerance,
        trigger_mode=trigger_mode,
    )
    result["coords"] = (int(x), int(y))
    return result


def check_threshold(x, y, target_rgb, tolerance=30, radius=1):
    """
    Verifica se a cor mediana ao redor do ponto (x, y) corresponde à cor esperada.
    Mantida para compatibilidade com código legado.
    """
    median_rgb, _ = sample_point_color(x, y, radius=radius)
    is_similar = is_color_in_range(median_rgb, target_rgb, tolerance)
    return is_similar, median_rgb


if __name__ == "__main__":
    pass
