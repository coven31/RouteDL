# Запуск и сборка из исходников

[← На главную](../README.md) · [English](build.en.md) · [Руководство](guide.md) · [Консоль](cli.md)

## Запуск

[Скачайте исходники `main`](https://github.com/coven31/RouteDL/archive/refs/heads/main.zip) и распакуйте их. В Windows x64 запустите `install.bat` из папки проекта, затем откройте `RouteDL.exe`. Скрипт создаёт ярлыки и устанавливает зависимости в папку проекта. Понадобится интернет.

Для установки без ярлыков откройте PowerShell в папке проекта:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_env.ps1 -NoShortcuts
```

## Тесты

```powershell
$py = '.\runtime\python\python.exe'
& $py -B -X utf8 -m unittest discover -s tests -q
& $py -B -X utf8 tools\smoke_media.py
```

Вторая команда проверяет загрузки через интерфейс и консоль на локальном HTTP-сервере.

## Сборка для Windows x64

Для полной сборки нужны интернет и [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_release.ps1
.\runtime\python\python.exe -B -X utf8 tools\verify_release.py
```

Для одного ZIP запустите `build_portable.bat` и добавьте `--portable-only` к команде проверки. Результаты появятся в `release\`. Скрипт сборки проверяет SHA-256 архивов и пакетов из [requirements-windows.lock](../requirements-windows.lock), готовит чистую среду с Python 3.14 и запускает проверку загрузок. Существующая среда разработки с Python 3.12 также поддерживается.

Чтобы проверить установку и удаление, добавьте к `tools\verify_release.py` параметр `--inno "путь\к\ISCC.exe"` или `--nsis "путь\к\makensis.exe"`. Из `build\app` будет собран тестовый установщик без ярлыков и регистрации в Windows. Проверка сравнит файлы с ZIP и убедится, что при удалении программы остаются посторонние файлы.

[GitHub Actions](https://github.com/coven31/RouteDL/actions/workflows/windows.yml?query=branch%3Amain) запускает тесты на Python 3.12 и 3.14. После успешной сборки в `main`, по тегу или при ручном запуске портативная версия и её контрольная сумма доступны в артефактах семь дней.
