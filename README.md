<div align="center">

<img src="assets/VORQELI-logo.png" alt="VORQELI Connect" width="112">

# VORQELI Connect

### Подключение под твоим контролем

**Два движка Flowseal — WinWS (включая 2.0.0) и tg-ws-proxy. Один красивый Windows-интерфейс.**  
Стратегии ALT, диагностика, трей и автозапуск — в одном приложении.

[![Windows CI](https://github.com/Zeihos/VORQELI/actions/workflows/windows-build.yml/badge.svg)](https://github.com/Zeihos/VORQELI/actions/workflows/windows-build.yml)
![Версия](https://img.shields.io/badge/версия-v0.41.0%20RC-8f69ca)
![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011-30313f)
[![MIT](https://img.shields.io/badge/лицензия-MIT-6a5acd)](LICENSE)

[**Скачать тестовую сборку**](https://github.com/Zeihos/VORQELI/actions/workflows/windows-build.yml) ·
[**Быстрый старт**](docs/QUICK_START.md) ·
[**Сообщить об ошибке**](https://github.com/Zeihos/VORQELI/issues)

</div>

![Фирменный баннер VORQELI Connect](assets/brand-banner.jpg)

<div align="center">

[Возможности](#возможности) · [Интерфейс](#интерфейс) · [Установка](#установка-на-windows) · [Разработка](#запуск-из-исходников) · [Состояние](#состояние-проекта) · [Безопасность](#участие-и-безопасность)

</div>

> [!IMPORTANT]
> **v0.41.0 RC (Release Candidate) — тестовая версия, не стабильный релиз.** Автоматические проверки и создание EXE не подтверждают работу на любой сети. Перед стабильным выпуском необходимы реальные испытания Windows 10/11. Установщик может не иметь цифровой подписи издателя.

| DPI / WinWS | Telegram |
| :---: | :---: |
| AUTO и ALT (ALT1–13 в 1.10.4, ALT1–14 в 2.0.0), IPSet, Game Filter | Локальный MTProto через tg-ws-proxy |

## Возможности

| Компонент | Назначение |
| --- | --- |
| **DPI / WinWS** | Flowseal 2.0.0 по умолчанию (`latest`) или закреплённая 1.10.4 на выбор в настройках; AUTO (ALT1–ALT14 в 2.0.0, ALT1–ALT13 в 1.10.4), дополнительные официальные ручные профили, Game Filter, IPSet Filter; автообновление с проверкой SHA-256 по официальному GitHub Release |
| **Telegram MTProto** | Управление локальным прокси для Telegram Desktop |
| **Очистка наследия GeoHide** | Только удаление старых правил GeoHide в HOSTS и восстановление DNS по журналу; новые правила не применяются |
| **Диагностика** | Три сервиса — Discord, YouTube и Telegram Web — плюс проверки WinWS и Telegram MTProto |
| **Безопасное отключение** | Остановка собственных процессов и сохранение пользовательского выбора |
| **Windows** | Трей, автозапуск, восстановление выбранного состояния, установщик |

Интерфейс выполнен в стиле **Aurora Glass**: глубокий тёмно-баклажановый фон, фиолетовые полупрозрачные поверхности, светлая лавандовая основная кнопка, бирюзовый, янтарный и розовый статусы, две карточки модулей, настоящие элементы Tkinter Canvas и управление с клавиатуры. Статус «Модули запущены» и ответ «HTTPS OK» (HEAD-запрос без входа) **не являются** подтверждением обхода ограничений или доступности аккаунта; HTTP 403/429 считается ограничением, а не успехом.

Проект **не является VPN**, не обещает анонимность или шифрование всего интернет-трафика и не является официальным продуктом Flowseal. Новые подключения не меняют системные DNS/DoH и HOSTS; они затрагиваются только инструментами очистки наследия GeoHide по явному подтверждению пользователя.

## Установка на Windows

1. Откройте [**Windows build — GitHub Actions**](https://github.com/Zeihos/VORQELI/actions/workflows/windows-build.yml) и выберите **успешный** запуск ветки `main`.
2. В разделе **Artifacts** скачайте `VORQELI-Connect-v0.41.0-Windows` и распакуйте ZIP.
3. Сверьте SHA-256 файлов с `SHA256SUMS.txt` внутри артефакта, проверьте источник загрузки и при необходимости запустите `VORQELI-Connect-Setup.exe`.
4. При первом запуске выберите WinWS и/или Telegram и нажмите **«Подключить»**. Для WinWS требуются права администратора.
5. После использования нажмите **«Отключить»**. При обновлении со старой версии перед удалением восстановите оставшиеся HOSTS/DNS через настройки.

**Важно:** не устанавливайте неподписанные исполняемые файлы из посторонних источников. SHA-256 служит проверкой целостности относительно опубликованного артефакта, но не заменяет Authenticode-подпись.

Подробные инструкции, Telegram Desktop и миграция старых настроек: **[Быстрый старт](docs/QUICK_START.md)**.

## Интерфейс

Интерфейс строится на Tkinter Canvas и проверяется в Windows CI. Актуальный снимок установленного приложения будет добавлен после ручной Windows-приёмки.


| Раздел | Что доступно |
| --- | --- |
| Главная | Общий статус и подключение / отключение |
| Диагностика | Результаты сервисов и дополнительные проверки |
| История | События, фильтры и экспорт |
| О проекте | Версия, компоненты, проверка обновлений |
| Настройки | Трей, автозапуск, выбор модулей, версия WinWS и автообновление |
| Сеть и стратегии | AUTO / ALT, дополнительные профили, Game Filter и IPSet |

**Принципы:** реальные данные вместо нарисованных статусов, кнопки реагируют на повторное нажатие, отдельный фокус для клавиатуры, прокрутка при компактном окне. HTTP 403/429 не считается подтверждённой доступностью сервиса.

## Запуск из исходников

Требуются Windows 10/11, Python 3.12, Git. В PowerShell:

```powershell
git clone https://github.com/Zeihos/VORQELI.git
cd VORQELI
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m vorqeli_connect --version
.\.venv\Scripts\python.exe -m vorqeli_connect
```

Для использования встроенного Telegram-модуля из Python-исходников дополнительно требуется закреплённая версия зависимого проекта:

```powershell
.\.venv\Scripts\python.exe -m pip install "git+https://github.com/Flowseal/tg-ws-proxy.git@9f71904e1a4a282fd9e5044bbb71d59f4d30576b"
```

Проверка исходников без запуска сетевых компонентов:

```powershell
.\.venv\Scripts\python.exe -m compileall -q src scripts tests
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/check_repo_layout.py
.\.venv\Scripts\python.exe scripts/verify_build_manifest.py
```

Полный EXE и Inno Setup-установщик собираются через **[GitHub Actions](https://github.com/Zeihos/VORQELI/actions)** на Windows.

## Структура репозитория

```text
VORQELI/
├── .github/       # Windows CI, шаблоны Issues и PR
├── assets/        # Логотип, значок и ресурсы приложения
├── docs/          # Руководства, архитектура и история изменений
├── installer/     # Inno Setup
├── scripts/       # Проверки, Windows smoke-тесты
├── src/           # Исходный код VORQELI Connect
├── tests/         # Регрессионные тесты
├── BUILD_MANIFEST.json
├── SHA256SUMS.txt
└── pyproject.toml
```

Манифест сборки проверяет полный перечень значимых файлов и SHA-256 до начала Windows-сборки. Подробности — [документация по релизу](docs/RELEASE_VALIDATION.md).

## Состояние проекта

- **Реализовано и проверяется автоматически:** Python-тесты, проверка манифеста, сборка EXE, Inno Setup и ряд безопасных Windows smoke-тестов.
- **До стабильного релиза:** реальные испытания WinWS и Telegram на разных сетях, очистка старых правил GeoHide HOSTS/DNS, UAC, автозапуск после перезагрузки, масштабирование нового интерфейса и подпись издателя.
- **Поддержка:** Windows 10/11 x64. Поддержка других ОС не заявлена.

План работ: [ROADMAP](docs/ROADMAP.md) · Регламент испытаний: [RELEASE_VALIDATION](docs/RELEASE_VALIDATION.md) · Изменения: [CHANGELOG](CHANGELOG.md).

## Участие и безопасность

Предложения и исправления приветствуются: [**CONTRIBUTING.md**](CONTRIBUTING.md). Сообщать о дефектах можно через [Issues](https://github.com/Zeihos/VORQELI/issues), не публикуя Telegram-secret, содержимое журналов с личными данными или другие конфиденциальные сведения.

Для потенциальных уязвимостей используйте [**SECURITY.md**](SECURITY.md). Сведения о сторонних компонентах и их лицензиях: [NOTICE.md](NOTICE.md) и [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).

**Лицензия исходного кода:** [MIT](LICENSE). Сторонние компоненты распространяются на условиях собственных лицензий.
