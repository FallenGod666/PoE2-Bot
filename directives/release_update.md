# Directive: Publish Auto-Update Release (GitHub Releases)

## Objective
Distribute new versions of `PoE2-Bot.exe` automatically to all existing users via GitHub Releases with zero external server cost.

## Architecture
- `execution/version.py`: Holds `APP_VERSION` (SemVer, e.g. `2.0.0`) and repository coordinates (`FallenGod666/PoE2-Bot`).
- `execution/updater.py`: Queries GitHub's `/releases/latest` API, compares semantic versions, streams the new `PoE2-Bot.exe` to `%APPDATA%\Poe2-Bot\updates\`, validates its Windows PE header (`MZ`) and size, and launches a self-deleting `.bat` swapper to replace the running executable and restart cleanly.
- `execution/app_gui.py`: Runs a non-blocking update check on startup and displays a top banner (`Nova versão vX.Y.Z disponível` + `Update Now`) with live download progress.

## Publishing Checklist (From Home)
1. **Bump Version**: Edit `APP_VERSION` in `execution/version.py` (e.g. `"2.0.0"` -> `"2.1.0"`).
2. **Run Tests**:
   ```powershell
   .\.venv\Scripts\python.exe execution\test_mana_logic.py
   .\.venv\Scripts\python.exe execution\test_updater.py
   ```
3. **Commit & Push**: Commit code changes and push to `origin main`.
4. **Build Executable**:
   ```powershell
   .\.venv\Scripts\pyinstaller.exe --clean --noconfirm PoE2-Bot.spec
   ```
5. **Create GitHub Release**:
   - Open `https://github.com/FallenGod666/PoE2-Bot/releases/new`.
   - Set **Tag version** to `v2.1.0` (matching `APP_VERSION`).
   - Write short release notes.
   - Attach **`dist\PoE2-Bot.exe`** (must keep filename `PoE2-Bot.exe`).
   - Click **Publish release**.

## Verification & Edge Cases
- **No Release Published Yet (HTTP 404)**: Handled silently; no error shown to users.
- **Offline / No Internet**: Handled silently in background thread; app launches normally with 0ms delay.
- **Corrupted Download**: Validated via file size (`>= 500 KB`) and PE header (`b"MZ"`) before ever replacing the user's `.exe`.
- **Dev Mode (`.py`)**: `apply_update_and_restart` refuses to overwrite `python.exe` and notifies the developer instead.
- **User Settings Safety**: Because all profiles live in `%APPDATA%\Poe2-Bot\config.json`, replacing `PoE2-Bot.exe` preserves 100% of user profiles and hotkeys.
