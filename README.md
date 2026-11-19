# Account Catalog — Stage 1

CLI-утилита для управления каталогом аккаунтов. Хранит метаданные об аккаунтах: способы входа, восстановления, критичность, статус.

> ⚠️ **Важно**: До стадии 2 каталог хранится в открытом виде. Используйте только тестовые данные. Реальные пароли и секреты не должны попадать в записи.

---

## Установка

```bash
# Клонируйте репозиторий
git clone <repo>
cd catalog-scripts

# Установите зависимости
pip install -r requirements.txt
# или
pip install PyYAML
```

## Конфигурация

Путь к каталогу данных задаётся одним из способов (по приоритету):

1. Аргумент `--catalog /path/to/catalog`
2. Переменная окружения `CATALOG_DIR`
3. Файл `.env` рядом с `catalog.py`:
   ```
   CATALOG_DIR=/path/to/catalog
   ```

Файл `.env` — на уровне устройства (пути отличаются на Windows и Android), исключите его из синхронизации. В нём хранится только путь; ключи шифрования стадии 2 туда класть нельзя.

Пример `.env`:
```bash
cp .env.example .env
# Отредактируйте CATALOG_DIR
```

Каталог данных должен существовать — утилита его не создаёт.

---

## Структура каталога данных

```
catalog/
  gmail-m3q9.yaml           # активная запись
  bank-x7k2.yaml
  forum-a1b2.archived.yaml  # архивная запись
  .stignore                 # создан пользователем, содержит: *.tmp
```

Файлы и папки, начинающиеся с точки (`.stfolder`, `.stversions`), и `*.tmp` игнорируются.

---

## Формат записи (YAML)

```yaml
schema_version: 1
id: bank-x7k2
title: Main bank
description: Salary card and savings account
service: examplebank
kind: bank
status: active
criticality: critical
created: "2024-03-01"

auth_methods:
  - type: password
    storage: vault1
    label: pw-a
    rotation_days: 365
    rotated: "2025-06-01"
  - type: totp
    storage: vault1
  - type: sms
    label: phone-main
  - type: code_delivery
    via: tg-p4w1

recovery:
  - type: account_recovery
    via: gmail-m3q9
  - type: recovery_codes
    storage: vault1

notes: ""
ext: {}
```

### Поля записи

| Поле | Описание |
|------|----------|
| `schema_version` | Всегда 1 |
| `id` | Неизменяемый идентификатор: `<slug>-<4 случайных символа>` |
| `title` | Название записи |
| `service` | Название сервиса (используется для генерации slug) |
| `kind` | Тип сервиса (bank, email, social, ...) |
| `status` | `active` или `archived` |
| `criticality` | `critical` → vault1, `useful` → vault2, `trivial` → vault3 |
| `created` | Дата создания (YYYY-MM-DD) |
| `auth_methods` | Способы входа (пароль, TOTP, SMS, SSO, passkey, ...) |
| `recovery` | Способы восстановления (backup email, recovery codes, ...) |
| `archive` | Блок архивирования (только для `archived`: `date`, `reason`) |
| `notes` | Свободный текст |
| `ext` | Произвольные расширения (не валидируются) |

### Типы методов входа (`auth_methods`)

| Тип | Обязательное поле | Роль по умолчанию |
|-----|-------------------|-------------------|
| `password` | `storage` | first |
| `sso` | `via` | first |
| `passkey` | `storage` или `label` | first |
| `totp` | `storage` | second |
| `sms` | `label` (телефон) | second |
| `code_delivery` | `via` | second |
| `hardware_key` | `storage` или `label` | second |
| `other` | `note` | — |

### Типы методов восстановления (`recovery`)

| Тип | Обязательное поле |
|-----|-------------------|
| `account_recovery` | `via` |
| `recovery_codes` | `storage` |
| `other` | `note` |

### Метки (`label`)

Опакованные идентификаторы общих объектов: `pw-a`, `phone-main`. Пара `(type, label)` считается общей.

### Ссылки (`via`)

Ссылка на ID другой записи. Граф вычисляется обратным проходом.

---

## Команды

### `catalog validate [--strict]`
Проверяет весь каталог. Коды выхода: 0 — ок, 1 — есть ошибки (или предупреждения при `--strict`), 2 — неверные параметры.

### `catalog find [фильтры]`
Фильтры комбинируются через AND:
- `--status active|archived`
- `--criticality critical|useful|trivial`
- `--method TYPE` (password, totp, ...)
- `--label LABEL`
- `--via ID`
- `--storage vault1|vault2|vault3`
- `--kind STRING`
- `--service STRING`
- `--text SUBSTRING` (в id, title, service, kind, description, notes, без учёта регистра)

Вывод: таблица `ID | STATUS | CRITICALITY | TITLE`.

### `catalog children ID`
Показывает записи, ссылающиеся на `ID` через `via`. Вывод: `ID | TITLE | STATUS | SECTION | TYPE`.

### `catalog new [параметры]`
Создаёт запись. Без `--no-input` запускает диалог:
1. Обязательный `service`, опциональные `title`, `criticality`, `kind`, `description`.
2. Цикл методов входа: выбор типа → ввод обязательного поля → опциональные `rotation_days`, `rotated` (ввод `today` подставляет текущую дату).
3. Вопрос «добавить методы восстановления?» → аналогичный цикл.
4. Сводка и подтверждение «Создать запись? [Y/n]».

При `--no-input` все обязательные параметры должны быть заданы через аргументы. Значения `storage` по умолчанию берутся из `criticality`.

Параметры:
- `--service`, `--title`, `--criticality`, `--kind`, `--description`
- `--method "type:key=value,..."` (повторяемый)
- `--recovery "type:key=value,..."` (повторяемый)

### `catalog archive ID [--reason TEXT] [--neutralized]`
Архивирует запись:
1. Отказ, если запись не найдена, уже архивирована или нечитаема.
2. Причина из `--reason` или ввод в диалоге.
3. Вопрос «Пароль заменён на заглушку и секреты перенесены в vault3? [y/N]» или флаг `--neutralized`.
4. Меняет: `status: archived`, `criticality: trivial`, добавляет блок `archive {date, reason}`. Если предыдущая критичность не `trivial`, добавляет `(previous criticality: X)` в reason.
5. Если подтверждено: все `storage → vault3`, у `password` удаляется `label`, `rotated = today`.
6. Записывает `<id>.archived.yaml` атомарно, затем удаляет `<id>.yaml`.
7. Печатает отчёт валидации + блок предупреждений W04–W08 для этой записи.

### `catalog delete ID [--confirm ID]`
Удаляет запись:
1. Отказ, если запись не найдена или в каталоге есть нечитаемые файлы.
2. Отказ, пока запись упоминается в `via` из других записей (любой статус, любая секция). Список ссылок печатается.
3. Информация об общих метках `(type, label)`.
4. Напоминание удалить секреты из хранилищ вручную.
5. Подтверждение: ввод ID вручную или `--confirm ID` при `--no-input`.
6. Удаляет файл, печатает отчёт валидации.

---

## Примеры

```bash
# Создать каталог
mkdir -p ~/my-catalog
echo "CATALOG_DIR=~/my-catalog" > catalog-scripts/.env

# Валидация
python catalog.py validate

# Создать запись через диалог
python catalog.py new

# Создать запись без диалога
python catalog.py new --no-input \
  --service gmail \
  --title "Personal Gmail" \
  --criticality useful \
  --method "password:storage=vault2,label=pw-main,rotation_days=365,rotated=2025-01-01" \
  --method "totp:storage=vault2" \
  --recovery "recovery_codes:storage=vault2"

# Найти все банки с критичностью critical
python catalog.py find --kind bank --criticality critical

# Показать, кто ссылается на gmail-m3q9
python catalog.py children gmail-m3q9

# Архивировать с причиной
python catalog.py archive gmail-m3q9 --reason "no longer used" --neutralized

# Удалить с подтверждением
python catalog.py delete forum-a1b2 --confirm forum-a1b2
```

---

## Синхронизация

Рекомендуемый `.stignore` для Syncthing:
```
*.tmp
```

Это исключает временные файлы атомарной записи (`.<name>.tmp`).

---

## Безопасность (Stage 1)

- Секреты не должны попадать в записи: нет поля для паролей, TOTP-секретов и т.д. Поля `notes` и `note` тоже не для секретов.
- Утилита не выводит содержимое записей, кроме полей, названных в командах.
- Каталог хранится в открытом виде до стадии 2: используйте только тестовые данные.
- Никаких сетевых соединений.

---

## Разработка

### Запуск тестов
```bash
cd catalog-scripts
python -m unittest discover
```

### Проверка синтаксиса
```bash
python -m compileall catalog-scripts
```

### Зависимости
Только стандартная библиотека + `PyYAML` (через `yaml.SafeLoader`, без `libyaml`).

---

## Лицензия

MIT