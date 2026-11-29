# Контракт контента

- [`content.schema.json`](content.schema.json) — JSON Schema (draft 2020-12) опубликованного бандла.
  Решения — [ADR-0001](../../docs/adr/0001-content-domain-model.md), [ADR-0005](../../docs/adr/0005-content-pipeline.md).
- [`examples/minimal-bundle.json`](examples/minimal-bundle.json) — минимальный валидный бандл на четырёх
  языках: разминочное, подводящее с уходом и основное упражнение, полная и короткая сессии, курс.

Схема проверяет форму. Ссылочную целостность (существуют ли упражнения, на которые ссылаются блоки,
варианты, `leadsInto`, медиа) и отсутствие циклов проверяет пайплайн: JSON Schema этого не умеет.
