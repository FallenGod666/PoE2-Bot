import time
import keyboard
import pyautogui

MOUSE_BUTTONS = {"left", "middle", "right"}


def use_potion(key, hold_seconds=0.03):
    """
    Simula o pressionamento de uma tecla (ou botão do mouse) para usar poção/skill.
    Usa um breve tempo de retenção (hold_seconds) para que jogos DirectX como PoE2
    registrem o input com consistência.
    """
    if not key or not str(key).strip():
        return False

    normalized = str(key).strip().lower()
    try:
        if normalized in MOUSE_BUTTONS:
            pyautogui.mouseDown(button=normalized)
            time.sleep(hold_seconds)
            pyautogui.mouseUp(button=normalized)
        else:
            keyboard.press(normalized)
            time.sleep(hold_seconds)
            keyboard.release(normalized)
        print(f"Ação enviada: Tecla {normalized}")
        return True
    except Exception as e:
        print(f"Erro ao enviar tecla '{normalized}': {e}")
        return False


if __name__ == "__main__":
    print("Testando uso de poção em 2 segundos...")
    time.sleep(2)
    use_potion("1")
