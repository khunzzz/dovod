# DOVOD

**Может ли программа Noir при одних и тех же входах вернуть два разных результата?**
DOVOD проверяет ограничения скомпилированной цепи ACIR. Обычный запуск показывает
один результат. Ограничения могут допускать и другой.

[Первый запуск](#первый-запуск) · [Своя программа](#своя-программа) · [Как читать отчёт](#как-читать-отчёт) · [Сертификаты](#сертификаты) · [Карта проекта](#карта-проекта)

## Первый запуск

Нужны Rust 1.89+, Git, Bash, Make, CMake, компиляторы C/C++ и `libclang`.
Для готовых примеров `nargo` не нужен. По умолчанию Cargo собирает cvc5 из исходников.
На Linux x86-64 [первую сборку можно ускорить](#как-ускорить-первую-сборку).

Из корня репозитория:

```bash
cargo build --release --locked
./target/release/dovod prove examples/certificates/cubic.json
```

**Для своей цепи:** `dovod prove target/имя.json`. Команда сама выбирает все выходы
каждой функции и проверяет их однозначность при совпадающих публичных и приватных
входах. Номера переменных и методы указывать не нужно. Это не проверка промежуточных
значений и не генерация ZK-доказательства выполнения программы.

```bash
./target/release/dovod prove examples/certificates/cubic.json -vvv
./target/release/dovod prove examples/certificates/cubic.json -vvv --format json > target/returns.json
```

`-v` показывает загрузку, цепи и итог, `-vv` добавляет методы и результат по выходам,
`-vvv` — время от начала запуска, причины отказа и пропуска, параметры запросов и проверку
сертификатов. **`-vvvv` показывает математику доказательства**: уравнения ACIR,
подстановки и, для полиномиального сертификата, проверенное тождество.
Трасса идёт в stderr, отчёт — в stdout.

```bash
./target/release/dovod prove experiments/positive_quadratic/results/inputs/A_1.json -vvvv
```

В этом примере `[identity]` показывает, как из ограничений `E0`, `E1`, `E2`
получается `w3 - (w0^2)`. Все три равны нулю, значит `w3 = w0^2`.
Однозначность промежуточного `w1` для этого не нужна.

`prove` переиспользует общие локальные шаги между выходами и переносит доказательства
через `Call` (например, `#[fold]`). `dovod prove target/имя.json --shared` выдаёт компактный
JSON с общей таблицей шагов. [Как перепроверить отдельный выход](docs/POSITIVE_CERTIFICATES.md#общие-шаги-и-вызовы-функций).

Для каждого выхода `prove` останавливается на первом доказательстве. Сначала пробует
локальный сертификат, затем квадратичное тождество и полиномиальный поиск степеней
2–4 с промежуточными леммами или без них. Если сертификат не построен, проверяет
однозначность статическими правилами и при необходимости запускает изолированные
запросы cvc5 по конечному полю: локальное окно, срез, компонент. Принимает только `UNSAT`.
В JSON `outputs[].proof` присутствует только для перепроверяемого сертификата,
не для `propagation` или `smt`. Как его проверить — [в описании доказательств](docs/POSITIVE_CERTIFICATES.md#автоматический-режим).

Код `0` означает, что есть выходы и все они доказаны. `2` — остались `unknown`
или нет выходов (`no_outputs`); `1` — ошибка обработки. `unknown` не означает, что выход
неоднозначен. Для отдельного анализа промежуточных переменных и расхождений есть `scan`:

```bash
./target/release/dovod scan examples/artifacts/unsafe_unconstrained.json --targets returns
./target/release/dovod scan examples/artifacts/verified_unconstrained.json --targets returns
```

В обоих примерах подсказка Brillig вычисляет `y = x + 1`. Разница в одной строке Noir:

| Как программа использует подсказку | Ответ для выхода `w1` |
| --- | --- |
| [Возвращает подсказку без проверки](examples/unsafe_unconstrained/src/main.nr) | `unsafe`: при одном `x` допустимы разные `y`. |
| [Проверяет `assert(y == x + 1)`](examples/verified_unconstrained/src/main.nr) | `verified`: при одном `x` значение `y` единственно, если решение существует. |

Во втором примере вы увидите `outputs: deterministic`, но `classification: indeterminate`.
Мы проверили только выход. Повторите команду без `--targets returns`, чтобы проверить
и промежуточную переменную. Для этой цепи получится `strong_determinism`.

## Своя программа

В каталоге пакета Noir выполните `nargo compile`. Нужен **JSON из `target/`**, а не файл `.nr`.
Для совместимости с [версией ACIR](Cargo.toml) используйте `nargo 1.0.0-rc.4`, как в [CI](.github/workflows/ci.yml).

Так можно пройти весь путь из корня DOVOD на [обычном пакете Noir](examples/certificates/cubic/):

```bash
(cd examples/certificates/cubic && nargo compile)
./target/release/dovod scan examples/certificates/cubic/target/dovod_positive_example.json \
  --fixed all-params --targets returns --format json
```

В JSON этого примера `return_values` содержит `[2]`: номер выхода `w2` пригодится для [сертификата](#сертификаты).
Для своего пакета замените путь после `scan` на путь к его `target/<имя_пакета>.json`.

- `--fixed all-params` (по умолчанию) требует совпадения и публичных, и приватных входов в двух решениях. Задавать их значения не нужно. С `--fixed public` приватные входы могут отличаться.
- `--targets returns` проверяет возвраты, `intermediates` — промежуточные значения, `brillig-outputs` — результаты подсказок. По умолчанию `all` охватывает выходы и промежуточные переменные ACIR.

## Как читать отчёт

Сначала посмотрите, сколько целей выбрано. `0 target(s)` означает, что проверять в этой группе нечего.

| Статус цели | Что он означает |
| --- | --- |
| `verified` | В модели нет двух допустимых решений с разными значениями цели при совпадающих входах. |
| `unsafe` | В модели нашлось расхождение. Проверьте статус `certificate` и охват операций ACIR. |
| `unknown` | Ответа нет, например из-за таймаута или отклонённого контрпримера. |
| `unsupported` | Для цели не удалось построить безопасную модель, например из-за чтения неинициализированной памяти. |
| `error` | При проверке произошла ошибка. |

Если `scan` не знает точной связи между входами и выходами операции без побочных эффектов,
он пробует доказать однозначность без этой связи. Например, при `a = x + t` и `b = t`
выход `a - b` однозначен, даже если про `t` ничего не известно.
В JSON поле `unsupported_opcodes` перечисляет пропущенные операции. Само их наличие
не отменяет `verified`. [Почему доказательство сохраняет силу и как проверяются кандидаты](docs/SOUNDNESS.md#если-опкод-не-переведён).

**Однозначность не доказывает правильность.** Если цепь допускает только `31` вместо ожидаемой суммы `10 + 20`,
результат однозначен, но неверен. Проверка также не гарантирует, что решение существует.
[Как читать `classification` и когда контрпример относится ко всей цепи](docs/SOUNDNESS.md).

## Сертификаты

Чтобы доказать однозначность одного арифметического выхода без SMT, укажите его номер в ACIR.
В [примере](examples/certificates/cubic/src/main.nr) это `w2`. Проверяющий заново читает исходный JSON:

```bash
f=examples/certificates/cubic.json
./target/release/dovod proof create "$f" --witness 2 --compose > target/cubic.proof.json
./target/release/dovod proof verify "$f" target/cubic.proof.json --witness 2 --compose
```

Ожидаемый ответ: `"status":"verified"` для `w2`. Сертификат привязан к точным байтам артефакта.
Для JSON, который вы собрали сами, создайте его заново.

- [Построить цепочку лемм и задать ограничения на степень](examples/certificates/README.md) · [Как устроена проверка](docs/POSITIVE_CERTIFICATES.md).
- [Получить `positive_proof` из `scan` или оптимизировать доказательство](docs/RESEARCH_PORT.md). `proof verify --from-scan` проверяет вложенное доказательство, а не весь отчёт.
- [Проверить готовые полиномиальные тождества](examples/weighted/README.md) через `proof-check`. Эта команда принимает отдельный JSON без привязки к ACIR.

## Карта проекта

| Задача | Куда идти |
| --- | --- |
| Сравнить программы и ожидаемые ответы | [Примеры Noir](examples/README.md) · [Корпус и манифесты](experiments/datasets/corpus/README.md) |
| Изменить анализатор | [Архитектура `scan`](docs/ARCHITECTURE.md) · [Разработка и тесты](docs/DEVELOPMENT.md) · [CI](.github/workflows/ci.yml) |
| Разобраться в постановке НИР | [Задача и методика](docs/research/README.md) · [Отчёт](docs/research/ОТЧЁТ.md) |
| Продолжить исследование | [Опровергнутые гипотезы и открытые вопросы](research_lab/README.md) · [Эксперименты RND](research_lab/RND.md) · [Теория и поправки](research_lab/THEORY.md) |
| Узнать, что дошло до CLI | [Команды и ограничения](docs/RESEARCH_PORT.md) · [Реестр «результат → код → тест»](docs/research/ports.tsv) |
| Воспроизвести измерения | [Арифметика поля](experiments/field_arithmetic/README.md) · [Квадратичные доказательства](experiments/positive_quadratic/README.md) |
| Проверить реальные проекты Noir | [Результаты](docs/research/REAL_PROJECTS.md) · [Источники и массовый запуск](experiments/real_projects/README.md) |
| Подключить агента к работе | [Общие правила](AGENTS.md) · [Claude Code](CLAUDE.md) |

## Как ускорить первую сборку

На Linux x86-64 скачайте [статическую сборку cvc5 1.3.1](https://github.com/cvc5/cvc5/releases/download/cvc5-1.3.1/cvc5-Linux-x86_64-static-gpl.zip),
как в [CI](.github/workflows/ci.yml). Распакуйте архив в корне проекта и до `cargo build` выполните в том же терминале:

```bash
export CVC5_LIB_DIR="$PWD/cvc5-Linux-x86_64-static-gpl/lib"
export CVC5_INCLUDE_DIR="$PWD/cvc5-Linux-x86_64-static-gpl/include"
```

Если `bindgen` не находит `stddef.h`, на Linux с GCC добавьте
`export BINDGEN_EXTRA_CLANG_ARGS="-I$(gcc -print-file-name=include)"` и повторите сборку.
