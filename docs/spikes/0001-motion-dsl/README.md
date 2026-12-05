# Спайк 0001: проверка Posecode на равновесие

Одноразовый прототип проверки L0 к [§5.2 спайка](../0001-motion-dsl.md#52-проверка-posecode-на-физику-2026-12-05).
Не код Fizol: модель двумерная (вид сбоку), грубая, погрешность — несколько сантиметров.

| Файл | Что делает |
| --- | --- |
| `ir.mjs` | Разбирает все `.posecode` в папке парсером Posecode и пишет IR в JSON |
| `balance.py` | Модель: длины сегментов по Winter, массы по de Leva (1996), центр масс против опоры стоп; печатает худшую фазу каждого примера |
| `summary.py` | Сводка по примерам в пределах двумерной модели |
| `need.py` | Сколько наклона корпуса не хватает приседам и утканасане |
| `sanity.py` | Проверка самой модели: стойка и реальный параллельный присед |
| `readme-squat.posecode` | Пример приседа из README Posecode — © Posecode contributors, Apache-2.0 |

## Как воспроизвести

```sh
W=$(mktemp -d)                                   # примеры и парсер — в отдельной папке
mkdir -p $W/examples $W/parser
# примеры: spec/examples/*.posecode из github.com/posecode-dev/posecode → $W/examples
(cd $W/parser && npm init -y >/dev/null && npm install posecode-parser@0.6.0 --ignore-scripts)
cp ir.mjs $W/parser/ && node $W/parser/ir.mjs $W/examples $W/ir.json
mkdir -p $W/own && cp readme-squat.posecode $W/own/ && node $W/parser/ir.mjs $W/own $W/ir_own.json
python3 -I balance.py $W/ir.json $W/ir_own.json
python3 -I summary.py . $W/ir.json $W/ir_own.json
python3 -I need.py . $W/ir.json $W/ir_own.json
python3 -I sanity.py .
```

Результаты на 2026-12-05 (Posecode spec 0.4, парсер 0.6.0) — в §5.2 спайка.
