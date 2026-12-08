# Спек: расписание и рекомендации

Живой спек. Проекция `suggest(journal, content, config, now, tz) → Suggestion`.

```ts
type Suggestion =
  | { kind: 'full'; session: SessionRef; priority: 'due' | 'optional'; reason: ReasonCode }
  | { kind: 'short'; session: SessionRef; reason: ReasonCode }
  | { kind: 'none'; nextAt?: number; reason: ReasonCode }
```

Домен возвращает **коды причин** (`fullDue`, `fullOptional`, `shortBreak`, `restedEnough`,
`dailyLimitReached`, `snoozed`). Фразы и тон — в каталогах сообщений клиента.

## Правила (по порядку)

1. **Отложено.** Если последнее `suggestion.dismissed` моложе `SNOOZE`, ответ — `none` / `snoozed`.
2. **Полная тренировка.** Считаем полные занятия за «сутки» (граница — `DAY_START_LOCAL` в часовом
   поясе человека).
   - Если их меньше `FULL_PER_DAY_MIN` и с последней полной прошло ≥ `FULL_MIN_GAP` → `full` / `due`.
   - Если их меньше `FULL_PER_DAY_MAX` и прошло ≥ `FULL_MIN_GAP` → `full` / `optional`.
3. **Короткая разминка.** Если с конца **любого** занятия прошло ≥ `SHORT_SUGGEST_AFTER` → `short`.
   После `SHORT_ELIGIBLE_AFTER` короткую разминку можно запустить самому, но система её ещё не
   предлагает.
4. Иначе — `none` с `nextAt` (ближайший момент, когда сработает п. 2 или 3).

Засчитанным занятием считается `practice.completed` или `practice.abandoned`, если в нём выполнено
≥ `MIN_COMPLETION_RATIO` шагов по усилию.

**Какая сессия.** Следующая по курсу (прогресс курса — проекция журнала). Без курса — сессии этого
вида по очереди в порядке издателя ([ADR-0005 D5](../adr/0005-content-pipeline.md); новичку — первая)
среди тех, для которых у человека есть всё снаряжение
([ADR-0001 D7](../adr/0001-content-domain-model.md)): снаряжение сессии — объединение снаряжения её
упражнений, у человека — настройка `equipment` (нет настройки — нет снаряжения). Курс человек выбрал
сам, поэтому сессии курса снаряжением не отсеиваются: экран курсов показывает, что курсу нужно. Шов: выбор сессии — отдельная функция `pickSession`. Позже её можно
заменить подбором по направлениям или по уровню, не трогая правила времени.

**Тихие часы.** Шов: интервал, в котором предлагается только `none`. По умолчанию выключен.

## Константы (значения по умолчанию)

| Имя | Значение |
| --- | --- |
| `SHORT_ELIGIBLE_AFTER` | 1 ч |
| `SHORT_SUGGEST_AFTER` | 2 ч |
| `FULL_PER_DAY_MIN` | 1 |
| `FULL_PER_DAY_MAX` | 2 |
| `FULL_MIN_GAP` | 6 ч |
| `DAY_START_LOCAL` | 04:00 |
| `SNOOZE` | 30 мин |
| `MIN_COMPLETION_RATIO` | 0.5 |
| `QUIET_HOURS` | выкл. |

## Когда проверяется

Клиент вызывает `suggest` при загрузке, при возврате вкладки (`visibilitychange`) и по таймеру
`nextAt`. Шов: уведомления (Notifications / Push) — отдельный адаптер, который читает тот же `nextAt`.
