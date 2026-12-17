import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from updater import (
    _select_exe_asset,
    build_updater_script_content,
    check_for_update,
    is_newer_version,
    parse_version,
    validate_downloaded_exe,
)


def test_version_parsing():
    assert parse_version("2.0.0") == (2, 0, 0)
    assert parse_version("v2.1.0") == (2, 1, 0)
    assert parse_version("V2.10") == (2, 10, 0)
    assert is_newer_version("v2.1.0", "2.0.0")
    assert is_newer_version("2.0.1", "2.0.0")
    assert is_newer_version("2.10.0", "2.2.0")
    assert not is_newer_version("2.0.0", "2.0.0")
    assert not is_newer_version("1.9.9", "2.0.0")
    print("[OK] Comparação de versões SemVer.")


def test_asset_selection_and_api_check():
    assets = [
        {"name": "README.txt", "browser_download_url": "https://example.com/readme.txt", "size": 100},
        {"name": "PoE2-Bot.exe", "browser_download_url": "https://example.com/PoE2-Bot.exe", "size": 31_000_000},
    ]
    selected = _select_exe_asset(assets)
    assert selected is not None and selected["name"] == "PoE2-Bot.exe"

    # Mock GitHub Release mais nova
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "tag_name": "v2.1.0",
        "body": "Melhorias no bot",
        "html_url": "https://github.com/FallenGod666/PoE2-Bot/releases/tag/v2.1.0",
        "assets": assets,
    }
    with patch("updater.requests.get", return_value=mock_resp):
        info = check_for_update(current_version="2.0.0")
        assert info["update_available"] is True
        assert info["latest_version"] == "2.1.0"
        assert info["download_url"] == "https://example.com/PoE2-Bot.exe"

    # Mock mesma versão -> sem update
    with patch("updater.requests.get", return_value=mock_resp):
        info_same = check_for_update(current_version="2.1.0")
        assert info_same["update_available"] is False

    # Mock 404 (nenhuma release ainda) -> silencioso sem erro
    mock_404 = MagicMock()
    mock_404.status_code = 404
    with patch("updater.requests.get", return_value=mock_404):
        info_404 = check_for_update(current_version="2.0.0")
        assert info_404["update_available"] is False and info_404["error"] is None

    print("[OK] Seleção de asset e checagem GitHub Releases (mocked).")


def test_exe_validation_and_bat_script():
    with tempfile.TemporaryDirectory() as tmpdir:
        bad_html = os.path.join(tmpdir, "bad.exe")
        with open(bad_html, "wb") as f:
            f.write(b"<html>Error</html>" * 50000)
        ok, _ = validate_downloaded_exe(bad_html, min_bytes=100)
        assert not ok, "HTML não deveria passar na validação PE"

        good_exe = os.path.join(tmpdir, "good.exe")
        with open(good_exe, "wb") as f:
            f.write(b"MZ" + b"\x00" * 1024)
        ok2, _ = validate_downloaded_exe(good_exe, min_bytes=512)
        assert ok2, "Executável PE válido deveria passar"

    bat = build_updater_script_content(r"C:\Apps\PoE2-Bot.exe", r"C:\Temp\new.exe", 12345)
    assert 'set "TARGET=C:\\Apps\\PoE2-Bot.exe"' in bat
    assert 'set "OLDPID=12345"' in bat
    assert 'copy /Y "%NEWEXE%" "%TARGET%"' in bat
    assert 'start "" "%TARGET%"' in bat
    print("[OK] Validação de .exe (MZ) e geração do script de substituição.")


if __name__ == "__main__":
    test_version_parsing()
    test_asset_selection_and_api_check()
    test_exe_validation_and_bat_script()
    print("=== TODOS OS TESTES DO UPDATER PASSARAM ===")
