# Fizol — язык описания движений

Fizol (от FIZO Language) описывает упражнение как движение тела: фазы, анатомические углы суставов,
опоры, равновесие. Из описания пайплайн собирает иллюстрации — картинка становится артефактом
сборки, а не исходником. Решение и мотивы — [ADR-0009](../../docs/adr/0009-fizol.md), исследование —
[спайк 0001](../../docs/spikes/0001-motion-dsl.md).

Fizol — форк Apache-части [Posecode](https://github.com/posecode-dev/posecode) (см. [`FORK.md`](FORK.md)):
синтаксически совместим с Posecode 0.4, но со своей семантикой (равновесие, `hinge`, реестры —
[`spec/FIZOL.md`](spec/FIZOL.md)).

## Состав

| Папка | Что | Язык |
| --- | --- | --- |
| [`parser/`](parser/) | Парсер и валидатор: `.fizol` → IR (JSON) | TypeScript 7 |
| [`spec/`](spec/) | Спецификация Fizol, базовая спецификация Posecode 0.4, примеры | — |
| `solver/` | Решатель: IR → кадры, равновесие (этап 0, впереди) | Python |
| `render/` | Отрисовщики: `stick-2d` (APNG), `svg-anim` (SVG), `three-3d` (этап 0 и далее, впереди) | Python, TS |

## Команды

```sh
cd tools/dsl/parser
npm ci
npm test                       # тесты парсера, включая 78 примеров Posecode
npm run typecheck
npm run build && node dist/cli.js validate ../spec/examples   # проверка документов
```

## Лицензия

`tools/dsl` — Apache-2.0 ([`LICENSE`](LICENSE), [`NOTICE`](NOTICE)); внешние компоненты —
[`THIRD_PARTY.md`](THIRD_PARTY.md).
