# Fizol — язык описания движений

Fizol (от FIZO Language) описывает упражнение как движение тела: фазы, анатомические углы суставов,
опоры, равновесие. Из описания пайплайн собирает иллюстрации — картинка становится артефактом
сборки, а не исходником. Решение и мотивы — [ADR-0009](../../docs/adr/0009-fizol.md), исследование —
[спайк 0001](../../docs/spikes/0001-motion-dsl.md).

Fizol — форк Apache-части [Posecode](https://github.com/posecode-dev/posecode) (см. [`FORK.md`](FORK.md)):
синтаксически совместим с Posecode 0.4, но со своей семантикой — [`spec/FIZOL.md`](spec/FIZOL.md).

## Конвейер

```
content/motions/<slug>.fizol
  → parser (TypeScript 7)      fizol ir           → IR (JSON)            schema/ir.schema.json
  → solver (Python 3.14)       опоры, предметы,   → кадры, диагностика   schema/frames.schema.json, report.schema.json
                               равновесие L0–L2
  → render                     stick-2d (APNG), svg-anim (SVG), sheet (контактный лист)
```

### Контракты этапов

Этапы общаются файлами со схемами ([ADR-0009 D5](../../docs/adr/0009-fizol.md)), поэтому любой из них
можно переписать (парсер на Rust, решатель на Pinocchio, внешний отрисовщик) и проверить отдельно от
соседей.

| Схема | Что | Кто пишет → кто читает |
| --- | --- | --- |
| [`schema/ir.schema.json`](schema/ir.schema.json) | результат разбора `{ir, warnings, errors}`; версия IR — версия языка | `fizol ir` → решатель (проверяет на входе, код `ir.schema`) |
| [`schema/frames.schema.json`](schema/frames.schema.json) | зацикленная анимация: мировые координаты суставов, кистей, головы, центр масс, опора по кадрам | решатель (`--frames`) → отрисовщики; в клиент, если понадобятся движения (D6) |
| [`schema/report.schema.json`](schema/report.schema.json) | отчёт сборки `{version, documents}` и коды диагностики | `fizol-build --json` → ИИ-автор |

Версии языка и каждого контракта, что поднимает патч, минор и мажор и кто их проверяет —
[`spec/FIZOL.md` §0](spec/FIZOL.md#0-версии).

Словари (кости, опоры, позы) в схемах не перечислены: они живут в реестрах (D3), схема проверяет
форму. Новый код диагностики — изменение `report.schema.json` и руководства для ИИ-автора, тест это
сторожит.

**Золотые фикстуры** — [`golden/`](golden/): `<имя>.fizol` → `<имя>.ir.json` (проверяет парсер, точное
совпадение) → `<имя>.frames.json` (проверяет решатель из золотого IR, без Node; допуск 2 мм, 5 кадров/с).
Сейчас это присед с `balance: auto`, наклон с `hinge`, «кошка-корова» с замкнутыми цепями и гиря
(взять с пола, подъём на грудь со сменой хвата и `balance: dynamic`, жим с `lockout`, поставить). Изменил
поведение намеренно — перезапиши и прочитай дифф:

```sh
cd tools/dsl/parser && FIZOL_UPDATE_GOLDEN=1 npx vitest run test/contract.test.ts
FIZOL_UPDATE_GOLDEN=1 tools/dsl/solver/.venv/bin/pytest tools/dsl/solver/tests/test_contract.py
```

| Папка | Что |
| --- | --- |
| [`registry/rigs/`](registry/rigs/) | Риг `humanoid@1`: словарь для парсера, геометрия, массы, опоры, позы — для решателя |
| [`registry/props/`](registry/props/) | Предметы (`kettlebell@1`): геометрия, масса и её диапазон, хваты; новый снаряд — новый файл |
| [`parser/`](parser/) | Парсер и валидатор (форк `posecode-parser`), TypeScript 7 |
| [`solver/`](solver/) | Решатель и отрисовщики (`fizol_solver`), CLI `fizol-build`, Python 3.14 |
| [`spec/`](spec/) | Отличия Fizol, руководство для ИИ-автора, базовая спецификация Posecode 0.4, её 78 примеров |
| [`schema/`](schema/) | JSON Schema контрактов между этапами |
| [`golden/`](golden/) | Золотые фикстуры: документ → IR → кадры |

## Команды

```sh
# парсер
cd tools/dsl/parser && npm ci && npm run build && npm test

# решатель: отдельное окружение на Python 3.14 (Pinocchio и др. пока без колёс под 3.15)
python3.14 -m venv tools/dsl/solver/.venv
tools/dsl/solver/.venv/bin/pip install -e "tools/dsl/solver[test]"
# медиа — WebM: нужен ffmpeg с libvpx (brew install ffmpeg; в CI — apt), иначе FIZOL_FFMPEG
# тесты идут параллельно (pytest-xdist, `-n auto` в pyproject): ~40 с; `-n 0` — в одном процессе
tools/dsl/solver/.venv/bin/pytest tools/dsl/solver

# наши движения → картинки и контактные листы для просмотра (out/ не в git);
# --gallery добавляет out/index.html: все анимации на одной странице — пауза, перемотка,
# замедление, список шагов с переходом к ключевой позе, диагностика, контактные листы
# движения собираются параллельно, по процессу на ядро (`--jobs N` — меньше, `--jobs 1` — по одному)
tools/dsl/solver/.venv/bin/fizol-build content/motions --out tools/dsl/out \
  --config content/motions/render.yaml --gallery

# иллюстрации контента: формат каждого движения — из конфига (`media`), затем psc lock
tools/dsl/solver/.venv/bin/fizol-build content/motions --out content/media \
  --config content/motions/render.yaml --styles media
```

## Конфигурация отрисовки

Представление, а не движение: [`content/motions/render.yaml`](../../content/motions/render.yaml).

| Ключ | Значения |
| --- | --- |
| `camera` | `side`, `front`, `oblique` (три четверти, чуть сверху); `facing: right|left`; `yaw`, `pitch` — углы вручную |
| `focus` | крупный план региона рига: `head`, `upper-body`, `hands`, `feet`; без него — фигура целиком. В крупных планах рук кисть рисуется ладонью с большим пальцем |
| `media` | формат иллюстрации: `svg` (по умолчанию) или `apng`. Анимированный PNG остаётся равноправным: в нём придут обработанные фото (шов) |
| `fps` | кадров в секунду (по умолчанию 10). SVG сам интерполирует между кадрами: медленному длинному движению (турецкий подъём) хватает 5, файл вдвое меньше |

`fizol-build` печатает диагностику по каждому документу (`--json` — для ИИ-автора) и завершается с
кодом 1, если есть ошибки: падающая поза, опрокидывание в движении (ZMP), проход сквозь пол, гиря,
взятая или поставленная не на полу, ошибка разбора.

## Динамика (L2)

`balance: dynamic` — для махов, подъёмов на грудь, рывка, сброса гири. Решатель наклоняет тело в
голеностопах против гири (центр масс тела с гирей над серединой стоп) и проверяет точку нулевого
момента на всём шаге: [`solver/fizol_solver/dynamics.py`](solver/fizol_solver/dynamics.py). Ускорения —
по гладкому сплайну центра масс через ключевые позы, а не по кадрам: кривые сглаживания между
ключами дают скачки скорости, которых у живого движения нет. Модель — точечная масса; симуляция
(L3, MuJoCo) — шов.

## Лицензия

`tools/dsl` — Apache-2.0 ([`LICENSE`](LICENSE), [`NOTICE`](NOTICE)); внешние компоненты —
[`THIRD_PARTY.md`](THIRD_PARTY.md).
