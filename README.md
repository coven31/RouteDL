# RouteDL

[![Последний релиз][release]](https://github.com/coven31/RouteDL/releases/latest) [![Windows 10 и 11, x64][windows]](docs/guide.md) [![Лицензия GPL-3.0][license]](LICENSE) [![Скачивания][downloads]](https://github.com/coven31/RouteDL/releases) &nbsp; [English](README.en.md)&nbsp;·&nbsp;**[Скачать](https://github.com/coven31/RouteDL/releases/latest)**

**Скачивайте видео, аудио и галереи на Windows без VPN.** При блокировке сайта RouteDL автоматически пробует локальный [ByeDPI](https://github.com/hufrea/byedpi). По умолчанию ваш IP не меняется, а сторонние прокси отключены.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/queue-ru.png">
  <img src="docs/demo-ru.gif" alt="Демо RouteDL на тестовых данных: перетаскиваем ссылку, выбираем 1080p, следим за загрузкой через локальный ByeDPI и открываем папку с готовым видео">
</picture>

<p align="center">
  <a href="docs/home-ru.png"><img src="docs/home-ru.png" width="23%" alt="Стартовый экран"></a>
  <a href="docs/gallery-ru.png"><img src="docs/gallery-ru.png" width="23%" alt="Выбор фотографий"></a>
  <a href="docs/queue-ru.png"><img src="docs/queue-ru.png" width="23%" alt="Качество видео и очередь"></a>
  <a href="docs/light-ru.png"><img src="docs/light-ru.png" width="23%" alt="Светлая тема"></a>
</p>

<p align="center">
  <a href="https://github.com/coven31/RouteDL/releases/latest/download/RouteDL-Setup.exe"><img src="docs/download-ru.svg" alt="Скачать для Windows x64 — RouteDL-Setup.exe"></a>
  <a href="https://github.com/coven31/RouteDL/releases/latest/download/RouteDL-Portable.zip"><img src="docs/portable.svg" alt="Скачать без установки — RouteDL-Portable.zip"></a>
</p>

<details>
<summary><strong>Первый запуск.</strong> Сборки не подписаны. Если SmartScreen предупредит о неопознанном приложении, проверьте файл, затем выберите <strong>«Подробнее» → «Выполнить в любом случае»</strong>.</summary>

[Сверьте SHA-256 с релизом](docs/guide.md#smartscreen). Если суммы не совпадают или антивирус сообщает об угрозе, не запускайте файл.

![Предупреждение SmartScreen и расположение кнопок](docs/smartscreen-ru.png)

*Снимок: [Christoph Reiter, MSYS2](https://www.msys2.org/docs/installer/), перевод и новая нумерация — [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).*

</details>

- **Видео.** Выберите ролик с YouTube, Instagram или Pinterest и доступное качество вплоть до 4K.
- **Аудио.** Сохраните исходную дорожку или выберите MP3 либо M4A с обложкой.
- **Галереи.** Отметьте нужные фотографии на миниатюрах или скачайте всю подборку.

**Windows 10 (1809+) и 11, x64.** Всё необходимое уже в комплекте. Для запуска без установки распакуйте весь ZIP в отдельную папку и откройте `RouteDL.exe`.

[Руководство](docs/guide.md) · [Соединение и данные](docs/guide.md#соединение-и-данные) · [Консоль](docs/cli.md) · [Сборка](docs/build.md) · [Сообщить о проблеме](https://github.com/coven31/RouteDL/issues/new?template=isp_report.md)

[GPL-3.0](LICENSE) · [Сторонние компоненты](THIRD_PARTY.md). Скачивайте только те материалы, которые вы вправе сохранять. Соблюдайте условия сайтов и местные законы.

[release]: https://img.shields.io/github/v/release/coven31/RouteDL?label=релиз&color=2459dc
[windows]: https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-2459dc
[license]: https://img.shields.io/github/license/coven31/RouteDL?label=лицензия&color=705bc3
[downloads]: https://img.shields.io/github/downloads/coven31/RouteDL/total?label=скачиваний&color=188452
