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
  → parser (TypeScript 7)      fizol ir           → IR (JSON)
  → solver (Python 3.14)       опоры, равновесие  → ключевые позы, кадры, диагностика
  → render                     stick-2d (APNG), svg-anim (SVG), sheet (контактный лист)
```

| Папка | Что |
| --- | --- |
| [`registry/rigs/`](registry/rigs/) | Риг `humanoid@1`: словарь для парсера, геометрия, массы, опоры, позы — для решателя |
| [`parser/`](parser/) | Парсер и валидатор (форк `posecode-parser`), TypeScript 7 |
| [`solver/`](solver/) | Решатель и отрисовщики (`fizol_solver`), CLI `fizol-build`, Python 3.14 |
| [`spec/`](spec/) | Отличия Fizol, руководство для ИИ-автора, базовая спецификация Posecode 0.4, её 78 примеров |

## Команды

```sh
# парсер
cd tools/dsl/parser && npm ci && npm run build && npm test

# решатель: отдельное окружение на Python 3.14 (Pinocchio и др. пока без колёс под 3.15)
python3.14 -m venv tools/dsl/solver/.venv
tools/dsl/solver/.venv/bin/pip install -e "tools/dsl/solver[test]"
tools/dsl/solver/.venv/bin/pytest tools/dsl/solver

# наши движения → картинки и контактные листы (out/ не в git)
tools/dsl/solver/.venv/bin/fizol-build content/motions --out tools/dsl/out \
  --config content/motions/render.yaml
```

`fizol-build` печатает диагностику по каждому документу (`--json` — для ИИ-автора) и завершается с
кодом 1, если есть ошибки: падающая поза, проход сквозь пол, ошибка разбора.

## Лицензия

`tools/dsl` — Apache-2.0 ([`LICENSE`](LICENSE), [`NOTICE`](NOTICE)); внешние компоненты —
[`THIRD_PARTY.md`](THIRD_PARTY.md).
