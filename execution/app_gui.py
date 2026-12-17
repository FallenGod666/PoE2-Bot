import copy
import customtkinter as ctk
import json
import os
import sys
import multiprocessing
import webbrowser
import pyautogui
import keyboard
import time
import threading
from tkinter import messagebox
import tkinter as tk

try:
    from app_paths import (
        DEFAULT_BUILD_URL,
        DEFAULT_PRESET_NAME,
        get_app_data_dir,
        get_config_path,
    )
    from screen_capture import (
        is_valid_hp_color,
        is_valid_mana_color,
        sample_point_color,
    )
    from updater import (
        apply_update_and_restart,
        check_for_update,
        download_update,
    )
    from version import APP_NAME, APP_VERSION
except ImportError:
    from execution.app_paths import (
        DEFAULT_BUILD_URL,
        DEFAULT_PRESET_NAME,
        get_app_data_dir,
        get_config_path,
    )
    from execution.screen_capture import (
        is_valid_hp_color,
        is_valid_mana_color,
        sample_point_color,
    )
    from execution.updater import (
        apply_update_and_restart,
        check_for_update,
        download_update,
    )
    from execution.version import APP_NAME, APP_VERSION

# Configuração de caminhos para PyInstaller
def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

CONFIG_FILE = get_config_path()

class PoEBotGUI(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.resizable(True, True)
        self.minsize(560, 360)

        self.bot_thread = None
        self.stop_event = None
        self.pending_update_info = None
        self._updating_now = False
        # Carrega/cria config exclusivamente em AppData\Roaming\Poe2-Bot
        self.config: dict = self.load_config()

        # Configurar fechamento seguro
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        # Main Layout: Row 0 (Update Banner opcional), Row 1 (Top bar), Row 2 (Conteúdo)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # --- BANNER DE ATUALIZAÇÃO AUTOMÁTICA (Oculto até detectar nova versão) ---
        self.frame_update_banner = ctk.CTkFrame(
            self,
            fg_color="#1e3a5f",
            border_width=1,
            border_color="#38bdf8",
        )
        self.frame_update_banner.grid_columnconfigure(0, weight=1)

        self.label_update_msg = ctk.CTkLabel(
            self.frame_update_banner,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#f8fafc",
            anchor="w",
        )
        self.label_update_msg.grid(row=0, column=0, padx=(14, 10), pady=8, sticky="ew")

        self.btn_update_now = ctk.CTkButton(
            self.frame_update_banner,
            text="Update Now",
            width=115,
            height=28,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#d97706",
            hover_color="#b45309",
            command=self._start_update_download,
        )
        self.btn_update_now.grid(row=0, column=1, padx=(0, 12), pady=6)
        
        # --- BARRA SUPERIOR (Presets) ---
        self.frame_top = ctk.CTkFrame(self)
        self.frame_top.grid(row=1, column=0, columnspan=2, padx=20, pady=(16, 0), sticky="ew")
        self.frame_top.grid_columnconfigure(1, weight=1)

        self.label_preset = ctk.CTkLabel(self.frame_top, text="Perfil:", font=ctk.CTkFont(weight="bold"))
        self.label_preset.grid(row=0, column=0, padx=(20, 5), pady=10)

        self.preset_list = list(self.config["presets"].keys())
        self.combo_presets = ctk.CTkComboBox(self.frame_top, values=self.preset_list, command=self.switch_preset, width=150)
        self.combo_presets.set(self.config["active_preset"])
        self.combo_presets.grid(row=0, column=1, padx=5, pady=10, sticky="w")

        self.btn_add_preset = ctk.CTkButton(self.frame_top, text="+ Novo", width=80, command=self.add_preset, fg_color="forestgreen", hover_color="darkgreen")
        self.btn_add_preset.grid(row=0, column=2, padx=5, pady=10)

        self.btn_rename_preset = ctk.CTkButton(self.frame_top, text="Renomear", width=80, command=self.rename_preset)
        self.btn_rename_preset.grid(row=0, column=3, padx=5, pady=10)

        self.btn_delete_preset = ctk.CTkButton(self.frame_top, text="Excluir", width=80, command=self.delete_preset, fg_color="firebrick", hover_color="darkred")
        self.btn_delete_preset.grid(row=0, column=4, padx=(5, 20), pady=10)

        # --- CONTEUDO PRINCIPAL (Row 1) ---
        # --- TELA BLOQUEADA DO PERFIL DEFAULT ---
        self.frame_default_welcome = ctk.CTkFrame(self)
        self.frame_default_welcome.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.frame_default_welcome,
            text="PoE2 Bot",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).pack(pady=(36, 8), padx=30)

        ctk.CTkLabel(
            self.frame_default_welcome,
            text="O perfil 'Default' é apenas o modelo padrão inicial e não pode ser editado.",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#facc15",
            wraplength=460,
        ).pack(pady=(4, 8), padx=30)

        ctk.CTkLabel(
            self.frame_default_welcome,
            text=(
                "Para acessar todas as funcionalidades (Auto Poções de Vida e Mana, "
                "Skills por Pixel/Combo e Link de Build), crie um novo perfil ou "
                "selecione um perfil já criado acima."
            ),
            font=ctk.CTkFont(size=13),
            justify="center",
            wraplength=460,
        ).pack(pady=(0, 22), padx=30)

        self.btn_welcome_create = ctk.CTkButton(
            self.frame_default_welcome,
            text="+ Criar Novo Perfil",
            width=220,
            height=40,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="forestgreen",
            hover_color="darkgreen",
            command=self.add_preset,
        )
        self.btn_welcome_create.pack(pady=(0, 20))

        ctk.CTkLabel(
            self.frame_default_welcome,
            text=f"Perfis salvos em: {get_app_data_dir()}",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        ).pack(pady=(0, 24), padx=20)

        # --- COLUNA ESQUERDA (Configurações Gerais) ---
        self.frame_left = ctk.CTkFrame(self)
        self.frame_left.grid(row=2, column=0, padx=20, pady=20, sticky="nsew")
        self.frame_left.grid_columnconfigure(0, weight=1)

        self.label_title = ctk.CTkLabel(self.frame_left, text="Controles Gerais", font=ctk.CTkFont(size=20, weight="bold"))
        self.label_title.grid(row=0, column=0, padx=20, pady=(16, 4))

        self.label_global_focus = ctk.CTkLabel(
            self.frame_left,
            text="🛡 Regra Global: Só atua com PoE2 focado",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#38bdf8",
        )
        self.label_global_focus.grid(row=1, column=0, padx=20, pady=(0, 8))

        # --- Card VIDA (HP) ---
        self.frame_hp = ctk.CTkFrame(self.frame_left)
        self.frame_hp.grid(row=2, column=0, padx=20, pady=6, sticky="ew")

        row_hp_top = ctk.CTkFrame(self.frame_hp, fg_color="transparent")
        row_hp_top.pack(fill="x", padx=8, pady=(6, 2))
        ctk.CTkLabel(row_hp_top, text="Vida (HP):", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=(2, 6))
        self.entry_hp_key = ctk.CTkEntry(row_hp_top, width=52)
        self.entry_hp_key.pack(side="left", padx=4)
        self.entry_hp_key.configure(state="readonly", cursor="hand2")
        self.entry_hp_key.bind("<Button-1>", lambda e: self.start_hotkey_capture(self.entry_hp_key))
        self.btn_capture_hp = ctk.CTkButton(
            row_hp_top,
            text="Cap. VIDA (H)",
            width=110,
            command=lambda: self.start_capture("hp"),
            fg_color="forestgreen",
            hover_color="darkgreen",
        )
        self.btn_capture_hp.pack(side="right", padx=2)

        row_hp_opts = ctk.CTkFrame(self.frame_hp, fg_color="transparent")
        row_hp_opts.pack(fill="x", padx=8, pady=(2, 6))
        ctk.CTkLabel(row_hp_opts, text="Tempo de aguarde (s):").pack(side="left", padx=(2, 6))
        self.entry_hp_cooldown = ctk.CTkEntry(row_hp_opts, width=65)
        self.entry_hp_cooldown.pack(side="right", padx=2)

        # --- Card MANA ---
        self.frame_mana = ctk.CTkFrame(self.frame_left)
        self.frame_mana.grid(row=3, column=0, padx=20, pady=6, sticky="ew")

        row_mana_top = ctk.CTkFrame(self.frame_mana, fg_color="transparent")
        row_mana_top.pack(fill="x", padx=8, pady=(6, 2))
        ctk.CTkLabel(row_mana_top, text="Mana:     ", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=(2, 6))
        self.entry_mana_key = ctk.CTkEntry(row_mana_top, width=52)
        self.entry_mana_key.pack(side="left", padx=4)
        self.entry_mana_key.configure(state="readonly", cursor="hand2")
        self.entry_mana_key.bind("<Button-1>", lambda e: self.start_hotkey_capture(self.entry_mana_key))
        self.btn_capture_mana = ctk.CTkButton(
            row_mana_top,
            text="Cap. MANA (M)",
            width=110,
            command=lambda: self.start_capture("mana"),
            fg_color="royalblue",
            hover_color="darkblue",
        )
        self.btn_capture_mana.pack(side="right", padx=2)

        row_mana_opts = ctk.CTkFrame(self.frame_mana, fg_color="transparent")
        row_mana_opts.pack(fill="x", padx=8, pady=(2, 6))
        ctk.CTkLabel(row_mana_opts, text="Tempo de aguarde (s):").pack(side="left", padx=(2, 6))
        self.entry_mana_cooldown = ctk.CTkEntry(row_mana_opts, width=65)
        self.entry_mana_cooldown.pack(side="right", padx=2)

        # Botão Salvar
        self.btn_save = ctk.CTkButton(self.frame_left, text="Salvar Todas Configs", command=self.save_config)
        self.btn_save.grid(row=4, column=0, padx=20, pady=(10, 6), sticky="ew")

        # Botão Start/Stop
        self.btn_start = ctk.CTkButton(self.frame_left, text="INICIAR BOT", command=self.toggle_bot, font=ctk.CTkFont(weight="bold"), fg_color="firebrick", hover_color="darkred")
        self.btn_start.grid(row=5, column=0, padx=20, pady=(8, 6), sticky="ew")

        self.status_label = ctk.CTkLabel(self.frame_left, text="Status: Pronto", text_color="gray", wraplength=300)
        self.status_label.grid(row=6, column=0, padx=20, pady=4)

        # Painel Informativo de Teclas
        self.frame_info = ctk.CTkFrame(self.frame_left, fg_color="transparent")
        self.frame_info.grid(row=7, column=0, padx=20, pady=6, sticky="ew")
        
        info_text = (
            "Atalhos:\n"
            "• [H]: Captura VIDA (globo cheio)\n"
            "• [M]: Captura MANA (globo cheio)\n"
            "• [P]: Captura PIXEL Skill (habilidade pronta)\n"
            "• [ESC]: Limpa campo de tecla selecionado\n"
            "• [END]: Ligar/Desligar Bot"
        )
        self.label_info = ctk.CTkLabel(self.frame_info, text=info_text, justify="left", font=ctk.CTkFont(size=12))
        self.label_info.pack(padx=10, pady=4)

        # Registrar Hotkey Global (Apenas uma vez, thread-safe)
        try:
            keyboard.add_hotkey('end', lambda: self.after(0, self.toggle_bot))
        except Exception as e:
            print(f"Erro ao registrar hotkey: {e}")

        # --- COLUNA DIREITA (Magias por Pixel + Pausa + Combo) ---
        self.frame_right = ctk.CTkFrame(self)
        self.frame_right.grid(row=2, column=1, padx=20, pady=20, sticky="nsew")
        self.frame_right.grid_columnconfigure(0, weight=1)

        self.label_skills_title = ctk.CTkLabel(
            self.frame_right,
            text="Magias (Pixel + Pausa + Combo)",
            font=ctk.CTkFont(size=18, weight="bold"),
        )
        self.label_skills_title.grid(row=0, column=0, padx=20, pady=(16, 2))

        self.label_skills_info = ctk.CTkLabel(
            self.frame_right,
            text=(
                "Para habilidades que precisam de cargas para ativar (ex: Frenzy), "
                "marque a opção 'Charge' e capture o pixel com ela inativa."
            ),
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            wraplength=420,
            justify="center",
        )
        self.label_skills_info.grid(row=1, column=0, padx=20, pady=(0, 8))

        self.frame_skills_list = ctk.CTkFrame(self.frame_right)
        self.frame_skills_list.grid(row=2, column=0, padx=20, pady=8, sticky="nsew")
        self.frame_skills_list.grid_columnconfigure(0, weight=1)

        self.skill_entries = []

        # --- LINK DA BUILD (Abaixo das Skills — abre no navegador padrão do usuário) ---
        self.frame_build = ctk.CTkFrame(self.frame_right)
        self.frame_build.grid(row=3, column=0, padx=20, pady=(10, 16), sticky="ew")

        self.label_build_title = ctk.CTkLabel(
            self.frame_build,
            text="Link da Build (por perfil)",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.label_build_title.pack(anchor="w", padx=12, pady=(10, 4))

        self.entry_build_url = ctk.CTkEntry(
            self.frame_build,
            placeholder_text="Cole aqui o link da build (ex: https://poe.ninja/poe2/builds)",
        )
        self.entry_build_url.pack(fill="x", padx=12, pady=(0, 8))

        build_btns = ctk.CTkFrame(self.frame_build, fg_color="transparent")
        build_btns.pack(fill="x", padx=12, pady=(0, 10))

        self.btn_save_build_url = ctk.CTkButton(
            build_btns,
            text="💾 Salvar Link de Build",
            command=self.save_build_url,
            fg_color="forestgreen",
            hover_color="darkgreen",
        )
        self.btn_save_build_url.pack(side="left", expand=True, fill="x", padx=(0, 5))

        self.btn_open_build = ctk.CTkButton(
            build_btns,
            text="🌐 Abrir Build",
            command=self.open_build_url,
            fg_color="royalblue",
            hover_color="darkblue",
        )
        self.btn_open_build.pack(side="right", expand=True, fill="x", padx=(5, 0))
        
        # Registrar cliques fora para desfocar entries
        self.bind_all("<Button-1>", self._on_any_click)

        # Preencher todos os widgets com o perfil ativo
        self.refresh_ui()

        # Verificar atualizações em segundo plano (sem travar a inicialização)
        self.after(1200, self._start_update_check)

    def _on_any_click(self, event):
        """Desfoca o widget atual se o clique for fora de um campo de entrada."""
        # Se o foco atual for um Entry e o clique não for no próprio Entry, desfoca
        curr_focus = self.focus_get()
        if isinstance(curr_focus, (ctk.CTkEntry, tk.Entry)):
            # Se o clique for em algo que não seja o próprio widget em foco
            if event.widget != curr_focus:
                self.focus_set()

    def get_current_preset_data(self):
        """Retorna os dados do preset ativo."""
        active_name = self.config["active_preset"]
        return self.config["presets"].get(active_name, {})

    def start_hotkey_capture(self, widget):
        """Prepara o widget para capturar uma tecla ou clique do mouse."""
        widget.configure(state="normal", border_color="orange", fg_color="#3E3E3E")
        widget.delete(0, "end")
        widget.insert(0, "...")
        widget.focus_set()
        
        # Bind temporário para capturar qualquer tecla ou botão do mouse (ESC limpa)
        def on_key(event):
            key = event.keysym
            if key == "Escape":
                finalize_capture("")
                return "break"
            mapping = {
                "Return": "enter", "space": "space", "BackSpace": "backspace", "Tab": "tab",
                "Control_L": "ctrl", "Control_R": "ctrl", "Shift_L": "shift",
                "Shift_R": "shift", "Alt_L": "alt", "Alt_R": "alt"
            }
            if key in mapping: key = mapping[key]
            else: key = key.lower()

            finalize_capture(key)
            return "break"

        def on_mouse(event):
            # 1: Left, 2: Middle, 3: Right
            mouse_mapping = {1: "left", 2: "middle", 3: "right"}
            key = mouse_mapping.get(event.num, f"mouse{event.num}")
            finalize_capture(key)
            return "break"

        def finalize_capture(captured_key):
            widget.unbind("<Key>")
            widget.unbind("<Button-1>")
            widget.unbind("<Button-2>")
            widget.unbind("<Button-3>")
            widget.unbind("<FocusOut>")
            
            # Re-bind the trigger for future changes
            widget.bind("<Button-1>", lambda e: self.start_hotkey_capture(widget))
            
            widget.delete(0, "end")
            widget.insert(0, captured_key)
            widget.configure(state="readonly", border_color="#3B8ED0", fg_color=["#F9F9FA", "#343638"]) # Volta cores padrão
            self.status_label.focus_set() # Tira o foco para evitar edições acidentais

        widget.bind("<Key>", on_key)
        widget.bind("<Button-1>", on_mouse) # Sobrescreve o bind inicial temporariamente
        widget.bind("<Button-2>", on_mouse)
        widget.bind("<Button-3>", on_mouse)
        widget.bind("<FocusOut>", lambda e: finalize_capture(widget.get() if widget.get() != "..." else ""))

    def _on_mousewheel_scroll(self, event, widget):
        """Altera o valor do ComboBox com o scroll do mouse."""
        values = widget.cget("values")
        if not values: return
        
        current_val = widget.get()
        try:
            current_idx = values.index(current_val)
        except ValueError:
            current_idx = 0
            
        # event.delta > 0 é scroll para cima
        if event.delta > 0:
            new_idx = min(len(values) - 1, current_idx + 1)
        else:
            new_idx = max(0, current_idx - 1)
            
        widget.set(values[new_idx])

    def is_default_preset(self, name=None):
        """Retorna True se o perfil informado (ou o ativo) for o perfil Default protegido."""
        target = self.config.get("active_preset", DEFAULT_PRESET_NAME) if name is None else name
        return str(target).strip().lower() == DEFAULT_PRESET_NAME.lower()

    @staticmethod
    def _make_default_preset_data():
        """Retorna a estrutura limpa padrão de um novo perfil."""
        skills = [
            {
                "key": "",
                "combo_key": "",
                "combo_delay": 0.3,
                "pause": 5.0,
                "trigger_mode": "active",
                "confirm_frames": 2,
                "enabled": False,
                "pixel_coords": [0, 0],
                "pixel_color": [0, 0, 0],
            }
            for _ in range(6)
        ]
        return {
            "hp": {
                "coords": [0, 0],
                "color": [0, 0, 0],
                "key": "1",
                "cooldown": 1.0,
                "confirm_frames": 2,
                "tolerance": 45,
                "sample_radius": 3,
            },
            "mana": {
                "coords": [0, 0],
                "color": [0, 0, 0],
                "key": "2",
                "cooldown": 2.0,
                "confirm_frames": 2,
                "tolerance": 45,
                "sample_radius": 3,
            },
            "interval": 0.1,
            "cooldown": 1.0,
            "debug_mode": False,
            "url": DEFAULT_BUILD_URL,
            "skills": skills,
        }

    def _ordered_preset_names(self):
        """Mantém 'Default' sempre em primeiro lugar na lista de perfis."""
        names = list(self.config["presets"].keys())
        ordered = [DEFAULT_PRESET_NAME] if DEFAULT_PRESET_NAME in names else []
        ordered.extend(n for n in names if n != DEFAULT_PRESET_NAME)
        return ordered

    def _write_config_file(self):
        """Persiste self.config em AppData\\Roaming\\Poe2-Bot\\config.json."""
        config_path = get_config_path()
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=4)

    def load_config(self):
        default_preset_data = self._make_default_preset_data()

        config_root = {
            "active_preset": DEFAULT_PRESET_NAME,
            "presets": {
                DEFAULT_PRESET_NAME: default_preset_data
            }
        }

        config_path = get_config_path()
        file_existed = os.path.exists(config_path)

        if file_existed:
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)

                    if isinstance(loaded, dict):
                        if "presets" not in loaded:
                            # Formato legado sem chave presets: mantém Default limpo
                            pass
                        else:
                            config_root.update(loaded)
                            presets_dict = config_root.get("presets", {})
                            if isinstance(presets_dict, dict):
                                for p_name in presets_dict:
                                    p_val = presets_dict[p_name]
                                    if isinstance(p_val, dict):
                                        self._fix_skill_fields(p_val)
            except Exception as e:
                print(f"Erro ao carregar config: {e}")

        # Garantia final de estrutura e integridade do Default
        if not isinstance(config_root, dict):
            config_root = {}
        if "active_preset" not in config_root:
            config_root["active_preset"] = DEFAULT_PRESET_NAME

        presets = config_root.get("presets")
        if not isinstance(presets, dict):
            presets = {}
            config_root["presets"] = presets

        # O perfil Default é sempre mantido intacto no padrão limpo
        presets[DEFAULT_PRESET_NAME] = self._make_default_preset_data()

        for p_name, p_data in presets.items():
            if isinstance(p_data, dict):
                self._fix_skill_fields(p_data)
                if "url" not in p_data:
                    p_data["url"] = DEFAULT_BUILD_URL

        if config_root["active_preset"] not in presets:
            config_root["active_preset"] = DEFAULT_PRESET_NAME

        # Primeiro uso no PC: cria e salva o arquivo inicial em AppData\Roaming\Poe2-Bot
        if not file_existed:
            try:
                with open(config_path, "w", encoding="utf-8") as f:
                    json.dump(config_root, f, indent=4)
            except Exception as e:
                print(f"Erro ao criar config inicial: {e}")

        return config_root

    def _fix_skill_fields(self, data):
        """Garante que todos os campos necessários existem no dicionário de um preset."""
        if "hp" not in data or not isinstance(data["hp"], dict):
            data["hp"] = {"coords": [0, 0], "color": [0, 0, 0], "key": "1"}
        if "mana" not in data or not isinstance(data["mana"], dict):
            data["mana"] = {"coords": [0, 0], "color": [0, 0, 0], "key": "2"}

        hp = data["hp"]
        if "cooldown" not in hp:
            hp["cooldown"] = float(data.get("cooldown", 1.0))
        if "confirm_frames" not in hp:
            hp["confirm_frames"] = 2
        if "tolerance" not in hp:
            hp["tolerance"] = 45
        if "sample_radius" not in hp:
            hp["sample_radius"] = 3

        mana = data["mana"]
        if "cooldown" not in mana:
            mana["cooldown"] = max(float(data.get("cooldown", 1.0)), 2.0)
        if "confirm_frames" not in mana:
            mana["confirm_frames"] = 2
        if "tolerance" not in mana:
            mana["tolerance"] = 45
        if "sample_radius" not in mana:
            mana["sample_radius"] = 3

        if "debug_mode" not in data:
            data["debug_mode"] = bool(data.get("debug_mana", False))

        if "skills" not in data or not isinstance(data["skills"], list):
            data["skills"] = []
        
        skills = data["skills"]
        while len(skills) < 6:
            skills.append({
                "key": "",
                "combo_key": "",
                "combo_delay": 0.3,
                "pause": 5.0,
                "trigger_mode": "active",
                "confirm_frames": 2,
                "enabled": False,
                "pixel_coords": [0, 0],
                "pixel_color": [0, 0, 0],
            })
        
        for s in skills:
            if "key" not in s: s["key"] = ""
            if "combo_key" not in s: s["combo_key"] = ""
            if "combo_delay" not in s: s["combo_delay"] = 0.3
            if "pause" not in s: s["pause"] = float(s.get("timer", 5.0))
            if "trigger_mode" not in s: s["trigger_mode"] = "active"
            if "confirm_frames" not in s: s["confirm_frames"] = 2
            if "enabled" not in s: s["enabled"] = False
            if "pixel_coords" not in s: s["pixel_coords"] = [0, 0]
            if "pixel_color" not in s: s["pixel_color"] = [0, 0, 0]

    def save_config(self, notify=True):
        try:
            active_name = self.config["active_preset"]

            # Nunca sobrescreve o perfil Default com dados dos widgets
            if self.is_default_preset(active_name):
                self.config["presets"][DEFAULT_PRESET_NAME] = self._make_default_preset_data()
                self._write_config_file()
                return True

            data = self.config["presets"][active_name]
            
            data["hp"]["key"] = self.entry_hp_key.get()
            data["mana"]["key"] = self.entry_mana_key.get()
            
            hp_cd_val = self.entry_hp_cooldown.get().replace(",", ".")
            try:
                hp_cd = max(0.1, float(hp_cd_val))
            except ValueError:
                hp_cd = 1.0
            data["hp"]["cooldown"] = hp_cd
            data["cooldown"] = hp_cd
            data["hp"]["confirm_frames"] = 2

            mana_cd_val = self.entry_mana_cooldown.get().replace(",", ".")
            try:
                data["mana"]["cooldown"] = max(0.1, float(mana_cd_val))
            except ValueError:
                data["mana"]["cooldown"] = 2.0
            data["mana"]["confirm_frames"] = 2

            data["debug_mode"] = False
            
            new_skills = []
            for i, entries in enumerate(self.skill_entries):
                key_val = entries["entry_key"].get().strip()
                combo_key_val = entries["entry_combo_key"].get().strip()

                delay_val = entries["entry_combo_delay"].get().replace(",", ".")
                try:
                    delay_float = max(0.0, float(delay_val))
                except ValueError:
                    delay_float = 0.3

                pause_val = entries["entry_pause"].get().replace(",", ".")
                try:
                    pause_float = max(0.0, float(pause_val))
                except ValueError:
                    pause_float = 5.0
                
                trigger_mode = "inactive" if entries["charge_var"].get() else "active"

                new_skills.append({
                    "key": key_val,
                    "combo_key": combo_key_val,
                    "combo_delay": delay_float,
                    "pause": pause_float,
                    "trigger_mode": trigger_mode,
                    "confirm_frames": 2,
                    "enabled": entries["switch_var"].get() == "on",
                    "pixel_coords": entries["pixel_coords"],
                    "pixel_color": entries["pixel_color"],
                })
            data["skills"] = new_skills
            data["url"] = self._normalize_url(self.entry_build_url.get())

            self._write_config_file()
            
            if notify:
                self.status_label.configure(text=f"Status: Config ({active_name}) salva!", text_color="green")
            return True
        except Exception as e:
            self.status_label.configure(text=f"Status: Erro ao salvar ({e})", text_color="red")
            return False

    def _update_workspace_visibility(self):
        """Exibe apenas a tela inicial quando Default estiver ativo; libera o app em perfis personalizados."""
        if self.is_default_preset():
            self._stop_bot()
            self.frame_left.grid_remove()
            self.frame_right.grid_remove()
            self.frame_default_welcome.grid(row=2, column=0, columnspan=2, padx=20, pady=20, sticky="nsew")
            self.btn_rename_preset.configure(state="disabled")
            self.btn_delete_preset.configure(state="disabled")
        else:
            self.frame_default_welcome.grid_remove()
            self.frame_left.grid(row=2, column=0, padx=20, pady=20, sticky="nsew")
            self.frame_right.grid(row=2, column=1, padx=20, pady=20, sticky="nsew")
            self.btn_rename_preset.configure(state="normal")
            self.btn_delete_preset.configure(state="normal")

        # Auto-ajusta o tamanho da janela quando o conteúdo muda
        self.update_idletasks()
        req_w = self.winfo_reqwidth()
        req_h = self.winfo_reqheight()
        if req_w > 0 and req_h > 0:
            self.geometry(f"{max(req_w, 560)}x{max(req_h, 360)}")

    def refresh_ui(self):
        """Atualiza todos os widgets da UI com os dados do preset ativo."""
        self.preset_list = self._ordered_preset_names()
        self.combo_presets.configure(values=self.preset_list)
        self.combo_presets.set(self.config["active_preset"])

        if self.is_default_preset():
            self._update_workspace_visibility()
            return

        data = self.get_current_preset_data()
        self._fix_skill_fields(data)
        
        hp_cfg = data.get("hp", {})
        mana_cfg = data.get("mana", {})

        # HP/Mana Keys
        self.entry_hp_key.configure(state="normal")
        self.entry_hp_key.delete(0, "end")
        self.entry_hp_key.insert(0, hp_cfg.get("key", "1"))
        self.entry_hp_key.configure(state="readonly")
        
        self.entry_mana_key.configure(state="normal")
        self.entry_mana_key.delete(0, "end")
        self.entry_mana_key.insert(0, mana_cfg.get("key", "2"))
        self.entry_mana_key.configure(state="readonly")
        
        # Tempo de aguarde Vida e Mana (confirmação padronizada em 2 leituras)
        self.entry_hp_cooldown.delete(0, "end")
        self.entry_hp_cooldown.insert(0, str(hp_cfg.get("cooldown", data.get("cooldown", 1.0))))

        self.entry_mana_cooldown.delete(0, "end")
        self.entry_mana_cooldown.insert(0, str(mana_cfg.get("cooldown", max(float(data.get("cooldown", 1.0)), 2.0))))

        # Link da Build do perfil ativo
        self.entry_build_url.delete(0, "end")
        saved_url = data.get("url", "")
        if saved_url:
            self.entry_build_url.insert(0, saved_url)
        
        # Skills (Pixel + Pausa + Combo)
        for child in self.frame_skills_list.winfo_children():
            child.destroy()
            
        self.skill_entries = []
        skills_data = data.get("skills", [])

        # Cabeçalho das colunas de Skills
        header_frame = ctk.CTkFrame(self.frame_skills_list, fg_color="transparent")
        header_frame.grid(row=0, column=0, padx=5, pady=(4, 2), sticky="ew")
        header_font = ctk.CTkFont(size=11, weight="bold")
        ctk.CTkLabel(header_frame, text="Slot", width=30, font=header_font).pack(side="left", padx=2)
        ctk.CTkLabel(header_frame, text="On", width=44, font=header_font).pack(side="left", padx=2)
        ctk.CTkLabel(header_frame, text="Skill 1", width=48, font=header_font).pack(side="left", padx=2)
        ctk.CTkLabel(header_frame, text="+Combo", width=48, font=header_font).pack(side="left", padx=2)
        ctk.CTkLabel(header_frame, text="Delay(s)", width=50, font=header_font).pack(side="left", padx=2)
        ctk.CTkLabel(header_frame, text="Pausa(s)", width=55, font=header_font).pack(side="left", padx=2)
        ctk.CTkLabel(header_frame, text="Charge", width=50, font=header_font).pack(side="left", padx=2)
        ctk.CTkLabel(header_frame, text="Pixel", width=58, font=header_font).pack(side="left", padx=2)

        for i in range(6):
            skill = skills_data[i]
            row_frame = ctk.CTkFrame(self.frame_skills_list)
            row_frame.grid(row=i + 1, column=0, padx=5, pady=2, sticky="ew")
            
            lbl = ctk.CTkLabel(row_frame, text=f"S{i+1}:", width=30)
            lbl.pack(side="left", padx=2)
            
            switch_var = ctk.StringVar(value="on" if skill.get("enabled", False) else "off")
            switch = ctk.CTkSwitch(
                row_frame,
                text="",
                width=42,
                variable=switch_var,
                onvalue="on",
                offvalue="off",
                progress_color="green",
                button_color="red",
                button_hover_color="darkred",
            )
            if skill.get("enabled", False): switch.select()
            switch.pack(side="left", padx=2)
            
            entry_key = ctk.CTkEntry(row_frame, width=48, placeholder_text="S1")
            entry_key.insert(0, skill.get("key", ""))
            entry_key.pack(side="left", padx=2)
            entry_key.configure(state="readonly", cursor="hand2")
            entry_key.bind("<Button-1>", lambda e, w=entry_key: self.start_hotkey_capture(w))

            entry_combo_key = ctk.CTkEntry(row_frame, width=48, placeholder_text="+S2")
            entry_combo_key.insert(0, skill.get("combo_key", ""))
            entry_combo_key.pack(side="left", padx=2)
            entry_combo_key.configure(state="readonly", cursor="hand2")
            entry_combo_key.bind("<Button-1>", lambda e, w=entry_combo_key: self.start_hotkey_capture(w))

            entry_combo_delay = ctk.CTkEntry(row_frame, width=50)
            entry_combo_delay.insert(0, str(skill.get("combo_delay", 0.3)))
            entry_combo_delay.pack(side="left", padx=2)
            
            entry_pause = ctk.CTkEntry(row_frame, width=55)
            entry_pause.insert(0, str(skill.get("pause", skill.get("timer", 5.0))))
            entry_pause.pack(side="left", padx=2)

            is_charge = str(skill.get("trigger_mode", "active")).lower() == "inactive"
            charge_var = ctk.BooleanVar(value=is_charge)
            chk_charge = ctk.CTkCheckBox(
                row_frame,
                text="",
                variable=charge_var,
                width=24,
            )
            chk_charge.pack(side="left", padx=(15, 13))

            p_coords = skill.get("pixel_coords", [0, 0])
            has_pixel = isinstance(p_coords, list) and len(p_coords) == 2 and p_coords != [0, 0]
            btn_pixel = ctk.CTkButton(
                row_frame,
                text="Cap ✓" if has_pixel else "Cap",
                width=58,
                command=lambda idx=i: self.start_skill_pixel_capture(idx),
                fg_color="#0f766e" if has_pixel else "purple",
                hover_color="#115e59" if has_pixel else "indigo",
            )
            btn_pixel.pack(side="left", padx=2)
            
            self.skill_entries.append({
                "switch_var": switch_var,
                "entry_key": entry_key,
                "entry_combo_key": entry_combo_key,
                "entry_combo_delay": entry_combo_delay,
                "entry_pause": entry_pause,
                "charge_var": charge_var,
                "btn_pixel": btn_pixel,
                "confirm_frames": skill.get("confirm_frames", 2),
                "pixel_coords": p_coords,
                "pixel_color": skill.get("pixel_color", [0, 0, 0]),
            })

        self._update_workspace_visibility()

    def switch_preset(self, new_name):
        """Troca o preset ativo e recarrega a UI."""
        if new_name == self.config["active_preset"]:
            return
        if not self.is_default_preset():
            self.save_config(notify=False)
        self._stop_bot()
        self.config["active_preset"] = new_name
        self._write_config_file()
        self.refresh_ui()
        if not self.is_default_preset():
            self.status_label.configure(text=f"Status: Perfil '{new_name}' carregado.", text_color="royalblue")

    def add_preset(self):
        """Cria um novo preset personalizado."""
        dialog = ctk.CTkInputDialog(text="Nome do novo perfil:", title="Novo Perfil")
        raw_name = dialog.get_input()
        if raw_name is None:
            return
        name = raw_name.strip()
        if not name:
            messagebox.showwarning("Aviso", "Informe um nome válido para o perfil.")
            return

        existing_lower = {k.lower() for k in self.config["presets"].keys()}
        if name.lower() == DEFAULT_PRESET_NAME.lower():
            messagebox.showerror("Erro", "O nome 'Default' é reservado ao modelo padrão.")
            return
        if name.lower() in existing_lower:
            messagebox.showerror("Erro", "Já existe um perfil com esse nome.")
            return

        if not self.is_default_preset():
            self.save_config(notify=False)
            new_data = copy.deepcopy(self.get_current_preset_data())
        else:
            new_data = self._make_default_preset_data()

        self._stop_bot()
        self.config["presets"][name] = new_data
        self.config["active_preset"] = name

        self.refresh_ui()
        self.save_config()

    def rename_preset(self):
        """Renomeia o preset ativo (bloqueado no Default)."""
        old_name = self.config["active_preset"]
        if self.is_default_preset(old_name):
            messagebox.showwarning("Aviso", "O perfil 'Default' não pode ser renomeado.")
            return

        dialog = ctk.CTkInputDialog(text=f"Novo nome para '{old_name}':", title="Renomear Perfil")
        raw_name = dialog.get_input()
        if raw_name is None:
            return
        new_name = raw_name.strip()
        if not new_name or new_name == old_name:
            return

        existing_lower = {k.lower() for k in self.config["presets"].keys()}
        if new_name.lower() == DEFAULT_PRESET_NAME.lower():
            messagebox.showerror("Erro", "O nome 'Default' é reservado ao modelo padrão.")
            return
        if new_name.lower() in existing_lower:
            messagebox.showerror("Erro", "Já existe um perfil com esse nome.")
            return

        self.config["presets"][new_name] = self.config["presets"].pop(old_name)
        self.config["active_preset"] = new_name

        self.preset_list = self._ordered_preset_names()
        self.combo_presets.configure(values=self.preset_list)
        self.combo_presets.set(new_name)

        self.save_config()

    def delete_preset(self):
        """Exclui o preset ativo (bloqueado no Default)."""
        name = self.config["active_preset"]
        if self.is_default_preset(name):
            messagebox.showwarning("Aviso", "O perfil 'Default' não pode ser excluído.")
            return

        if messagebox.askyesno("Confirmar", f"Deseja excluir o perfil '{name}'?"):
            self._stop_bot()
            self.config["presets"].pop(name, None)

            remaining_custom = [k for k in self.config["presets"].keys() if k != DEFAULT_PRESET_NAME]
            self.config["active_preset"] = remaining_custom[0] if remaining_custom else DEFAULT_PRESET_NAME

            self._write_config_file()
            self.refresh_ui()

    def start_capture(self, target):
        key = 'h' if target == 'hp' else 'm'
        self.status_label.configure(text=f"Status: Mova mouse e aperte '{key.upper()}'", text_color="orange")
        threading.Thread(target=self._capture_task, args=(target, key), daemon=True).start()

    def start_skill_pixel_capture(self, idx):
        is_charge = self.skill_entries[idx]["charge_var"].get()
        hint = "INATIVA/sem carga" if is_charge else "ATIVA/pronta"
        self.status_label.configure(
            text=f"Status: Mova o mouse no SLOT {idx+1} (skill {hint}) e aperte 'P'",
            text_color="orange",
        )
        threading.Thread(target=self._capture_task, args=("skill", "p", idx), daemon=True).start()

    def _capture_task(self, target, key, idx=None):
        while True:
            if keyboard.is_pressed(key):
                x, y = pyautogui.position()
                radius = 2 if target == "skill" else 3
                try:
                    color, _ = sample_point_color(x, y, radius=radius)
                except Exception:
                    color = (0, 0, 0)
                
                if target == "skill" and idx is not None:
                    entries = self.skill_entries[idx]
                    entries["pixel_coords"] = [x, y]
                    entries["pixel_color"] = list(color)
                    self.after(0, lambda i=idx, x=x, y=y, c=color: self._on_capture_done(f"Skill {i+1}", x, y, c, skill_idx=i))
                else:
                    data = self.get_current_preset_data()
                    data[target]["coords"] = [x, y]
                    data[target]["color"] = list(color)
                    self.after(0, lambda t=target, x=x, y=y, c=color: self._on_capture_done(t, x, y, c))
                break
            time.sleep(0.01)

    def _on_capture_done(self, target, x, y, color, skill_idx=None):
        if skill_idx is not None and 0 <= skill_idx < len(self.skill_entries):
            btn = self.skill_entries[skill_idx].get("btn_pixel")
            if btn is not None:
                btn.configure(text="Cap ✓", fg_color="#0f766e", hover_color="#115e59")

        self.save_config(notify=False)
        if target == "mana":
            if is_valid_mana_color(color):
                self.status_label.configure(
                    text=f"Status: MANA OK em ({x}, {y}) | RGB {color}",
                    text_color="green",
                )
            else:
                self.status_label.configure(
                    text=f"Aviso: Cor {color} em ({x}, {y}) não parece azul de Mana! Recapture com globo cheio.",
                    text_color="orange",
                )
        elif target == "hp":
            if is_valid_hp_color(color):
                self.status_label.configure(
                    text=f"Status: VIDA OK em ({x}, {y}) | RGB {color}",
                    text_color="green",
                )
            else:
                self.status_label.configure(
                    text=f"Aviso: Cor {color} em ({x}, {y}) não parece vermelho de Vida! Recapture com globo cheio.",
                    text_color="orange",
                )
        else:
            self.status_label.configure(
                text=f"Status: {target.upper()} capturada em ({x}, {y}) | RGB {color}",
                text_color="green",
            )

    def toggle_bot(self):
        if self.is_default_preset():
            return
        if self.bot_thread is None or not self.bot_thread.is_alive():
            if self.save_config():
                self.status_label.configure(text="Status: Bot Rodando...", text_color="red")
                self.btn_start.configure(text="PARAR BOT", fg_color="gray")
                
                # Import dinâmico para evitar problemas de recursão se houver
                try:
                    from monitor_stats import run_bot
                except ImportError:
                    from execution.monitor_stats import run_bot
                
                self.stop_event = threading.Event()
                self.bot_thread = threading.Thread(
                    target=run_bot,
                    args=(self.stop_event,),
                    daemon=True,
                )
                self.bot_thread.start()
        else:
            self._stop_bot()

    def _stop_bot(self):
        if self.stop_event:
            self.stop_event.set()
        self.bot_thread = None
        self._on_bot_stop()

    def _on_bot_stop(self):
        self.status_label.configure(text="Status: Bot Parado", text_color="gray")
        self.btn_start.configure(text="INICIAR BOT", fg_color="firebrick")

    def on_closing(self):
        self._stop_bot()
        self.destroy()
        sys.exit()

    # --- AUTO-ATUALIZAÇÃO (GITHUB RELEASES) ---
    def _start_update_check(self):
        """Dispara checagem de nova versão em thread separada sem travar a UI."""
        threading.Thread(target=self._update_check_worker, daemon=True).start()

    def _update_check_worker(self):
        info = check_for_update(current_version=APP_VERSION)
        if info.get("update_available"):
            self.after(0, lambda i=info: self._show_update_banner(i))

    def _show_update_banner(self, info):
        self.pending_update_info = info
        latest = info.get("latest_version", "")
        self.label_update_msg.configure(
            text=f"🚀 Nova versão v{latest} disponível! (Atual: v{APP_VERSION})"
        )
        self.btn_update_now.configure(state="normal", text="Update Now")
        self.frame_update_banner.grid(row=0, column=0, columnspan=2, padx=20, pady=(14, 0), sticky="ew")
        self.update_idletasks()
        req_w = self.winfo_reqwidth()
        req_h = self.winfo_reqheight()
        if req_w > 0 and req_h > 0:
            self.geometry(f"{max(req_w, 560)}x{max(req_h, 360)}")

    def _start_update_download(self):
        if self._updating_now or not self.pending_update_info:
            return
        download_url = self.pending_update_info.get("download_url", "")
        if not download_url:
            return

        self._updating_now = True
        self._stop_bot()
        self.btn_update_now.configure(state="disabled", text="Baixando...")
        latest = self.pending_update_info.get("latest_version", "")
        self.label_update_msg.configure(text=f"⏳ Baixando atualização v{latest}...")

        threading.Thread(
            target=self._update_download_worker,
            args=(download_url, latest),
            daemon=True,
        ).start()

    def _update_download_worker(self, download_url, latest_version):
        last_pct = {"val": -1}

        def on_progress(downloaded, total):
            if total > 0:
                pct = int((downloaded * 100) / total)
                if pct != last_pct["val"]:
                    last_pct["val"] = pct
                    mb_done = downloaded / (1024 * 1024)
                    mb_tot = total / (1024 * 1024)
                    msg = f"⏳ Baixando v{latest_version}... {pct}% ({mb_done:.1f} / {mb_tot:.1f} MB)"
                    self.after(0, lambda m=msg: self.label_update_msg.configure(text=m))
            else:
                mb_done = downloaded / (1024 * 1024)
                msg = f"⏳ Baixando v{latest_version}... {mb_done:.1f} MB"
                self.after(0, lambda m=msg: self.label_update_msg.configure(text=m))

        try:
            new_exe_path = download_update(download_url, progress_callback=on_progress)
            self.after(0, lambda p=new_exe_path, v=latest_version: self._on_update_downloaded(p, v))
        except Exception as e:
            self.after(0, lambda err=str(e): self._on_update_failed(err))

    def _on_update_downloaded(self, new_exe_path, latest_version):
        applied = apply_update_and_restart(new_exe_path)
        if applied:
            self.label_update_msg.configure(
                text=f"✅ v{latest_version} baixada! Aplicando atualização e reiniciando..."
            )
            self.after(400, self._exit_for_update)
        else:
            self._updating_now = False
            self.btn_update_now.configure(state="normal", text="Update Now")
            self.label_update_msg.configure(
                text=f"✅ v{latest_version} baixada (modo dev — .exe salvo em AppData\\updates)"
            )
            messagebox.showinfo(
                "Atualização Baixada (Modo Dev)",
                f"O novo PoE2-Bot.exe (v{latest_version}) foi baixado e validado em:\n{new_exe_path}\n\n"
                "Quando executado pelo PoE2-Bot.exe compilado, a substituição e reinício acontecem automaticamente.",
            )

    def _on_update_failed(self, error_msg):
        self._updating_now = False
        self.btn_update_now.configure(state="normal", text="Tentar Novamente")
        self.label_update_msg.configure(text=f"⚠️ Falha ao atualizar: {error_msg[:60]}")

    def _exit_for_update(self):
        self._stop_bot()
        self.destroy()
        os._exit(0)

    # --- LINK DA BUILD (NAVEGADOR PADRÃO DO USUÁRIO) ---
    @staticmethod
    def _normalize_url(url):
        cleaned = (url or "").strip()
        if not cleaned:
            return ""
        if not cleaned.startswith(("http://", "https://")):
            cleaned = "https://" + cleaned
        return cleaned

    def save_build_url(self):
        """Salva o link da build no perfil ativo."""
        url = self._normalize_url(self.entry_build_url.get())
        self.entry_build_url.delete(0, "end")
        if url:
            self.entry_build_url.insert(0, url)

        if self.save_config(notify=False):
            active_name = self.config["active_preset"]
            if url:
                self.status_label.configure(
                    text=f"Status: Link da build salvo no perfil '{active_name}'!",
                    text_color="green",
                )
            else:
                self.status_label.configure(
                    text=f"Status: Link da build removido do perfil '{active_name}'.",
                    text_color="gray",
                )

    def open_build_url(self):
        """Abre o link da build salvo diretamente no navegador padrão do usuário."""
        raw_url = self.entry_build_url.get().strip()
        if not raw_url:
            raw_url = self.get_current_preset_data().get("url", "").strip()

        url = self._normalize_url(raw_url)
        if not url:
            self.status_label.configure(
                text="Aviso: Cole e salve um link de build primeiro.",
                text_color="orange",
            )
            return

        try:
            webbrowser.open(url, new=2)
            self.status_label.configure(
                text="Status: Build aberta no seu navegador!",
                text_color="royalblue",
            )
        except Exception as e:
            self.status_label.configure(
                text=f"Erro ao abrir navegador: {e}",
                text_color="red",
            )

if __name__ == "__main__":
    multiprocessing.freeze_support()
    app = PoEBotGUI()
    app.mainloop()
