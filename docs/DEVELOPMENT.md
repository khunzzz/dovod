# Разработка DOVOD

Начните с одного запроса к решателю. Для этого не нужно компилировать Noir,
читать отчёты НИР или разбираться во всех операциях ACIR.

## Первый запуск

Нужен Rust 1.89 или совместимая более новая версия с `rustfmt` и `clippy`.
Для воспроизведения проверок используйте Rust 1.89 и `Cargo.lock`. Нативные
зависимости требуют C/C++, CMake и заголовков системных библиотек. Быстрый
вариант для Linux x86-64 описан в [инструкции по сборке](../README.md#как-ускорить-первую-сборку).
Переменные `CVC5_LIB_DIR` и `CVC5_INCLUDE_DIR` задавайте для одной и той же сборки.
Не смешивайте пути к кэшу Cargo разных машин.

Из корня репозитория:

```bash
cargo test --release --locked --lib backend::tests::arithmetic::wrap -- --nocapture
cargo run --release --locked -- scan experiments/datasets/fixtures/strong_sum.json --format json
```

Первая команда проверяет `p − 1 + 1 = 0` в трёх конфигурациях. В задаче
запрошено **неравенство** с нулём, поэтому ожидаемый ответ — `Unsat`.
Вторая команда проходит весь путь от готового артефакта до отчёта. Статические
правила могут дать ответ ещё до вызова решателя. Поэтому для проверки адаптера
нужны оба уровня, а не только удачный запуск `scan`.

## Как проследить одно значение

1. [cli.rs](../src/cli.rs) разбирает параметры. `ScanArgs::engine` проверяет
   сочетание решателя и теории. [scan/mod.rs](../src/scan/mod.rs) собирает
   `model_options` и `target_options`. Значения по умолчанию должны совпадать
   в основном процессе и при запуске дочернего процесса.
2. [artifact.rs](../src/artifact.rs) читает программы. [targets.rs](../src/targets.rs)
   выбирает переменные. Например, `Witness(0)` — переменная ACIR, а не константа.
3. [translate/ir.rs](../src/translate/ir.rs) задаёт `signal_for`: `w0 → 1`.
   Сигнал `0` означает единицу. Для общего входа обе копии используют `x1`,
   иначе имена различаются: `x1` и `y1`. Не вычисляйте смещение заново в отчёте.
4. [translate.rs](../src/translate.rs) строит `AcirModel`. [query.rs](../src/translate/query.rs)
   собирает срез. Каждая операция переносится вместе со вспомогательными
   ограничениями. `collect_groups` сохраняет исходный порядок, добавляет общие
   группы и возвращает ограничения на значения констант. Окно всегда неточное.
5. [model.rs](../src/model.rs) определяет `Query` и `Answer`. Адаптер получает
   ограничения во владение, а множества входов и известных сигналов заимствует.
   Модуль и преобразование коэффициентов в `BigUint` находятся в [field.rs](../src/field.rs).
6. [backend/mod.rs](../src/backend/mod.rs) выбирает реализацию `Backend`.
   Основные запросы идут через [Picus](../src/backend/picus.rs). Напрямую cvc5
   вызывается только для [окон FF](../src/backend/cvc5_window.rs).
7. [analysis/target.rs](../src/analysis/target.rs) интерпретирует ответ.
   `Sat` на ослабленной задаче не равнозначен расхождению в полной цепи.
   При чтении [отчёта](../src/report.rs) различайте статус решателя и результат
   [перепроверки](../src/certify.rs). См. [границы выводов](SOUNDNESS.md).

## Где менять код и что проверять

| Изменение | Минимальная проверка |
|---|---|
| Типы или нумерация сигналов | `cargo test --release --locked --test layers` и `cargo test --release --locked --lib translate::tests` |
| Представление чисел | `cargo test --release --locked --lib field::tests` и `cargo test --release --locked --lib backend::tests::arithmetic` |
| Состав среза | `cargo test --release --locked --lib indexed_local_window_matches_the_full_rescan` |
| Общие параметры дочерних процессов | `cargo test --release --locked --lib workers_round_trip_shared_arguments` |
| Выбор конфигурации | `cargo test --release --locked --lib solver_theory_matrix` |

Не импортируйте библиотеку решателя за пределами её адаптера. Не меняйте
сериализованные поля при внутреннем переименовании. `target_signal` в JSON
остаётся `target_signal`. Если меняется публичный формат, отдельно согласуйте
схему и проверьте читателей прежних отчётов.

## Перед передачей изменений

```bash
cargo fmt --check
cargo clippy --release --locked --all-targets -- -D warnings
cargo test --release --locked
cargo build --release --locked
python3 experiments/field_arithmetic/test_runs.py
git diff --check
```

[CI](../.github/workflows/ci.yml) дополнительно запускает регрессию корпуса
с `nargo`. Для воспроизводимости замеров используйте [протокол](../experiments/field_arithmetic/README.md).
Не сравнивайте времена, полученные в разных профилях Cargo или при разных
лимитах. Для проверки результата сначала сравните ответы, потом время.
