# RouteDL в PowerShell

[← На главную](../README.md) · [English](cli.en.md) · [Руководство](guide.md) · [Сборка](build.md)

Откройте PowerShell в папке с `RouteDL.exe`. У обеих сборок есть свой Python. Замените примеры адресов своими ссылками.

```powershell
$py = '.\runtime\python\python.exe'
& $py -B -X utf8 routedl_cli.py --help
& $py -B -X utf8 routedl_cli.py --info 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --quality 720 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --audio best 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --audio mp3 --cover 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --route direct 'https://example.org/image.png'
```

Для видео по умолчанию предпочтительно 1080p. Без `--playlist` загружается один ролик. Если ссылка ведёт на список без указания ролика, берётся первый элемент. Для всего списка добавьте `--playlist`.

## Выбор файлов галереи

Сначала запросите сведения через `--info`. Если доступен выбор файлов, возьмите значение `sig` из **последней** строки `[RouteDL-INFO]` для той же ссылки. Подставьте его вместо `SIG`:

```powershell
& $py -B -X utf8 routedl_cli.py --info 'https://example.org/gallery'
& $py -B -X utf8 routedl_cli.py --select '1-3,5' --expect-sig 'SIG' 'https://example.org/gallery'
```

Нумерация начинается с единицы. Если галерея изменилась, заново проверьте список и выбор. [Как RouteDL проверяет список файлов](https://github.com/coven31/RouteDL/blob/main/design_gallery_integrity.md).

## Сеть и папки

- `--refresh` перепроверяет маршрут и план имён галереи.
- `--no-nodes` отключает [резервные узлы](guide.md#соединение-и-данные) в автоматическом режиме, даже если они включены в настройках.
- `ROUTEDL_DATA_DIR` задаёт отдельный каталог данных, `ROUTEDL_DOWNLOADS` — папку загрузок.

## Отчёт

```powershell
.\runtime\python\python.exe -B -X utf8 routedl_cli.py --report --redact
```

`--redact` скрывает домены и время запуска. Перед [отправкой отчёта](https://github.com/coven31/RouteDL/issues/new?template=isp_report.md) проверьте текст. Не публикуйте `report.jsonl`, настройки, историю и очередь.
