# Учебные примеры

Начните с двух вариантов одной программы. В обоих подсказка Brillig вычисляет
`y = x + 1`. Разница в том, требует ли цепь, чтобы это равенство выполнялось.

- [Без проверки](unsafe_unconstrained/src/main.nr) программа возвращает
  результат подсказки. Само вычисление не закрепляет значение `y` в цепи.
- [С проверкой](verified_unconstrained/src/main.nr) есть `assert(y == x + 1)`.
  При одном и том же `x` выход уже не может различаться.

## Запуск

Выполните из корня репозитория. Готовые файлы в [artifacts/](artifacts/)
позволяют обойтись без `nargo`.

```bash
cargo run -- scan examples/artifacts/unsafe_unconstrained.json --fixed all-params --targets returns
cargo run -- scan examples/artifacts/verified_unconstrained.json --fixed all-params --targets returns
```

## Что ожидать при проверке возврата

| Пример | Что сравниваем при одинаковых входах | Ожидаемый статус |
|---|---|---|
| `unsafe_unconstrained` | Результат подсказки без проверки | `unsafe` |
| `verified_unconstrained` | Значение `x + 1` | `verified` |
| `unsafe_division_hint` | Частное без связи с числителем | `unsafe` |
| `verified_division_hint` | Частное при ненулевом делителе и проверенном равенстве | `verified` |
| `unsafe_auth_flag` | Флаг, для которого разрешены и `0`, и `1` | `unsafe` |
| `unsafe_private_airdrop_nullifier` | Идентификатор заявки из подсказки | `unsafe` |
| `verified_private_airdrop_nullifier` | Идентификатор, вычисленный из параметров в самой цепи | `verified` |

Это ожидания для выбранного выхода. Общий класс модели зависит также от всех
промежуточных переменных; его даёт `scan --targets all`. Как проверить,
подтвердился ли контрпример, описано в [разборе статусов](../docs/SOUNDNESS.md).
При пересборке примеров используйте версию Noir, совместимую с `acir` из
[Cargo.toml](../Cargo.toml).
