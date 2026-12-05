# psc — пайплайн контента PowerSpot

Реализация [ADR-0005](../../docs/adr/0005-content-pipeline.md). Работает с **любым** каталогом контента
(призма SDK, [ADR-0007](../../docs/adr/0007-sdk-lens.md)); наш контент — `../../content`.

## Установка

```sh
python3 -m venv tools/content/.venv
tools/content/.venv/bin/pip install -e "tools/content[test]"
```

Нужен Python ≥ 3.14 (`uuid.uuid7()`).

## Цикл автора

```sh
P=tools/content/.venv/bin/psc
$P new exercises plank          # файл с новым UUIDv7 и пустыми текстами на всех локалях
# …пишем YAML: ссылки на другие элементы — по slug…
$P lock                          # ревизии ведёт инструмент: изменённым элементам +1
$P validate                      # ссылки, циклы вариантов, подмножество Markdown, схема
$P status                        # ✓ одобрено · черновик ~ текст изменился после апрува ✗ нет текста
$P approve --locale uk-UA --by "Имя" all   # апрув — действие человека
$P build --out dist/powerspot    # в бандл попадают только одобренные локали
$P build --drafts --out …        # предпросмотр со всеми текстами; помечен в манифесте
```

Демо-бандл клиента собирается так:

```sh
$P build --drafts --version 2026-11-29.2 --out ../powerspot-fe-002/apps/web/public/bundles/powerspot-demo
```

## Файлы каталога контента

| Файл | Кто пишет |
| --- | --- |
| `bundle.yaml` | автор: id бандла, издатель, лицензия, локали, зависимости; `order` — порядок издателя (ADR-0005 D5) |
| `disciplines/`, `equipment/`, `exercises/`, `sessions/`, `courses/` — по файлу на элемент | автор |
| `media/` | собирает Fizol (`fizol-build … --styles media`, см. [`tools/dsl`](../dsl/README.md)); SVG по умолчанию, анимированный PNG — тоже; в бандле ключ — `sha256/<хеш>.<ext>`. SVG проверяется: без скриптов, обработчиков событий и ссылок наружу |
| `content.lock.yaml` | **только `psc lock`**: ревизии и хеши |
| `approvals.yaml` | **только `psc approve`**: апрув на (элемент, локаль, хеш) |

## Тесты

```sh
tools/content/.venv/bin/pytest tools/content
```

Подмножество Markdown проверяется на общих примерах `contracts/content/examples/markdown-cases.json` —
тех же, что гоняет ядро клиента. Расхождение парсеров ловится с обеих сторон.
