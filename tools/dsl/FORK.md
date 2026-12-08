# Происхождение Fizol

Fizol — форк Apache-части [Posecode](https://github.com/posecode-dev/posecode) ([ADR-0009](../../docs/adr/0009-fizol.md)).

- **Точка форка:** `posecode-dev/posecode@953ab3ef79d23d00310c3bb227f6aebd48fe82fe` (2026-12-05),
  спецификация 0.4, `posecode-parser` 0.6.0.
- **Лицензия взятого:** Apache-2.0 (`LICENSE`). Наши изменения и новые файлы в `tools/dsl` — тоже
  Apache-2.0.
- **Не взято:** AGPL-слой (`posecode-render`, `posecode-embed`, `posecode-mcp`, `posecode-eval`,
  playground) — его код не открываем при написании своего; ассеты Adobe Mixamo; имя и логотип
  Posecode (Fizol — изменённая версия под своим именем, не связана с проектом Posecode).

## Что взято

| Откуда (upstream) | Куда | Изменён |
| --- | --- | :---: |
| `packages/posecode-parser/LICENSE` | `LICENSE` | — |
| `packages/posecode-parser/src/*.ts` | `parser/src/` | частично, см. ниже |
| `packages/posecode-parser/test/*.test.ts` | `parser/test/` | частично, см. ниже |
| `packages/posecode-parser/package.json`, `tsconfig.json` | `parser/` | да |
| `spec/SPEC.md`, `spec/llm-authoring.md` | `spec/upstream/posecode-0.4/` | нет (справочно) |
| `spec/examples/*.posecode` (78) | `spec/examples/posecode/` | нет |

## Изменённые файлы

Каждый изменённый файл с кодом начинается с пометки `Modified for Fizol (PowerSpot)` (Apache-2.0 §4b).

| Файл | Что изменено |
| --- | --- |
| `parser/src/parser.ts` | заголовок документа — `fizol` или `posecode`; директива `balance:`; формы `left knee` / `right shin`; предметы `prop <имя> = <тип> <масса>kg`, `carry:` (и в стартовой позе), `release:`, `lockout:` |
| `parser/src/tokenizer.ts` | слово может нести версию реестра (`kettlebell@1`) |
| `parser/src/cli.ts` | проверяет `.fizol` и `.posecode`; команда `fizol`; `fizol ir <file>` |
| `parser/src/types.ts` | тип IR переименован в `FizolIR`; добавлена `FIZOL_VERSION` — версия языка и IR; 0.2: `propInstances`, `startCarries`, `carries`, `releases`, `lockouts` |
| `parser/src/index.ts` | публичные имена Fizol |
| `parser/src/clamp.ts` | тип IR переименован в `FizolIR`; база стартовой позы из реестра; `rigId`, `startPoseBase`, `startContacts`, `balance` в IR; `version` в IR — `FIZOL_VERSION` (контракт `schema/ir.schema.json`); 0.2: предметы из реестра, хваты, `release`, `lockout`, `reach: <предмет> floor` |
| `parser/src/joints.ts` | таблицы суставов, групп, эффекторов, опор и действий читаются из реестра рига |
| `parser/src/rom.ts` | таблица ROM читается из реестра; расширены голеностоп и запястье |
| `parser/src/protocol.ts` | имена ригов и стартовые позы — из реестра |
| `parser/src/schema.ts` | перечисления из реестра; `balance` в шаге; предметы, `carry`, `release`, `lockout` |
| `parser/test/rom.test.ts` | ожидания ROM голеностопа |
| `parser/test/examples.test.ts` | путь к примерам |
| `parser/package.json` | имя `fizol-parser`, TypeScript 7, vitest, без публикации в npm (JSON без комментариев — пометка здесь) |
| `parser/tsconfig.json` | самостоятельный, без `tsconfig.base.json` монорепозитория (пометка здесь) |

## Новые файлы (не из Posecode)

`NOTICE`, `FORK.md`, `THIRD_PARTY.md`, `README.md`, `spec/FIZOL.md`, `spec/llm-authoring-fizol.md`,
`parser/src/rig.ts`, `parser/test/fizol.test.ts`, `parser/test/contract.test.ts`, `parser/test/props.test.ts`, `registry/`, `schema/`,
`golden/`, `solver/`.

## Перенос изменений из Posecode

Изменения Apache-части Posecode после точки форка можно переносить выборочно, с записью в этот
файл. AGPL-часть не используем ни в каком виде.
