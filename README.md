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

В этом примере `[quadratic-tower]` показывает три строки и один формальный корень.
При `w1² = w1` и `w2 = w0 + w1` получаем `w3 = w2² − 2·w0·w1 − w1 = w0²`.
Значение `w1` при этом может меняться. Ещё один [пример на Noir](examples/certificates/sign_product/src/main.nr)
разбирается в [описании локального доказательства](docs/POSITIVE_CERTIFICATES.md#квадратичные-уравнения-v10).
Если уравнение распределено между строками ACIR, DOVOD может восстановить
его подстановкой. [Пример с суммой кубов](examples/README.md#сумма-кубов-не-зависит-от-порядка-пары)
показывает, как проверить результат при двух допустимых перестановках входов.
В [примере с двумя уравнениями](examples/README.md#два-уравнения-с-общим-корнем)
можно доказать однозначность и выхода, и всех четырёх промежуточных значений.

`prove` переиспользует общие локальные шаги между выходами и переносит доказательства
через `Call` (например, `#[fold]`). `dovod prove target/имя.json --shared` выдаёт компактный
JSON с общей таблицей шагов. [Как перепроверить отдельный выход](docs/POSITIVE_CERTIFICATES.md#общие-шаги-и-вызовы-функций).

Для связанных уравнений `prove` умеет выдавать [проверяемую линейную комбинацию](docs/POSITIVE_CERTIFICATES.md#линейные-комбинации-v4).
Она позволяет доказать выход, даже когда свободные слагаемые сокращаются только в сумме нескольких ограничений.
Для `AND` и `XOR` есть [локальные правила](docs/POSITIVE_CERTIFICATES.md#поразрядные-операции-v4), включая `t XOR t` и `t AND 0` при свободном `t`.
При [делении и приведении типов](docs/POSITIVE_CERTIFICATES.md#деление-и-граница-поля-v4) проверяющий восстанавливает границы частного и остатка из ACIR.
Для [динамических массивов](docs/POSITIVE_CERTIFICATES.md#динамические-массивы-v4) можно доказать равенство блоков после записи или проверить, какие адреса влияют на одно чтение.
Для разреженных систем [доказательство по дереву](docs/POSITIVE_CERTIFICATES.md#остовное-дерево-v5)
хранит только номера уравнений. В [примере из 1 024 строк](experiments/positive_compare/README.md#разреженные-циклы)
локальный сертификат занимает 4 222 байта.
Для более широких систем [проверка ранга](docs/POSITIVE_CERTIFICATES.md#разреженные-системы-v6)
позволяет подтвердить отдельный выход даже при свободных промежуточных значениях.
В [примере из 2 041 строки ACIR](experiments/positive_compare/README.md#ленточные-системы)
сертификат занимает 213 байт. Проверяющий заново выполняет исключение по исходным уравнениям.
При большом числе одновременно активных переменных DOVOD пробует
[переставить уравнения](experiments/positive_compare/README.md#порядок-строк-одного-acir)
перед исключением. Сертификат ссылается на исходные номера операций.
Если вызов возвращает пару `(x + t³, t)`, [совместное доказательство](docs/POSITIVE_CERTIFICATES.md#связанные-выходы-вызова-v4)
позволяет подтвердить результат `u − t³` у вызывающей функции, даже когда каждый компонент пары может меняться.

В статическом режиме `scan --no-solve --format json --local-proofs` можно получить
[проверяемые доказательства выходов](docs/POSITIVE_CERTIFICATES.md#локальные-доказательства-в-scan).
На [подборке из 58 программ](experiments/positive_compare/README.md#статический-scan)
число подтверждённых выходов выросло с 45 до 89 из 89. Восемь программ не имели выходов.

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

Чтобы передать другому человеку проверяемое доказательство для всей функции,
выполните из корня проекта

```bash
d=./target/release/dovod
f=examples/artifacts/verified_unconstrained.json
"$d" proof strong "$f" | "$d" proof strong "$f" --verify -
```

Проверяющий заново определит обе цели по ACIR. В этом примере он вернёт
`status=verified` и `targets=2`. Для нескольких функций есть
[`scan --no-solve --format json --strong-proofs`](docs/POSITIVE_CERTIFICATES.md#сильные-доказательства-в-scan).
Оба режима требуют равенства всех параметров, включая приватные.

Если часть промежуточных значений осталась открытой, выполните
[`proof coverage`](docs/POSITIVE_CERTIFICATES.md#доказательство-для-части-переменных).
На [примере приведения к `u8`](examples/certificates/cast_u8/src/main.nr)
можно отдельно проверить, что список доказанных переменных содержит `w6`.

```bash
d=./target/release/dovod
f=examples/certificates/cast_u8.json
"$d" proof coverage "$f" | "$d" proof coverage "$f" --verify - --witness 6
```

В результате `covered` содержит пять номеров, а `remaining` содержит `5`.
Чтобы приложить такие доказательства к отчёту, используйте
`scan --no-solve --format json --coverage-proofs`.
Если полный отчёт превышает 16 МиБ, добавьте
[`--proof-summary`](docs/POSITIVE_CERTIFICATES.md#компактный-отчёт-с-доказательствами).
Команда сохранит сводку и сертификаты без отдельных записей по каждой цели.

Для [`1 / (x + 1)` при `x: u8`](examples/certificates/offset_inverse/src/main.nr)
команда `prove` подтверждает выход без SMT. [Шаг `pivot`](docs/POSITIVE_CERTIFICATES.md#исключение-нулевого-коэффициента-v7)
исключает нулевой знаменатель по ограничениям ACIR. Чтобы отдельно проверить
и выход, и промежуточную переменную, выполните

```bash
d=./target/release/dovod
f=examples/certificates/offset_inverse.json
"$d" proof strong "$f" | "$d" proof strong "$f" --verify -
```

Для [разложения элемента поля на 254 бита](examples/certificates/canonical_bits/src/main.nr)
можно проверить все 254 выхода и 1 003 промежуточные переменные за два шага
сертификата. [Первый шаг](docs/POSITIVE_CERTIFICATES.md#позиционные-разложения-v8)
исключает значения от модуля поля и выше, второй воспроизводит арифметические
следствия. Обычный `scan` применяет это правило автоматически.

```bash
d=./target/release/dovod
f=examples/certificates/canonical_bits.json
"$d" scan "$f" --no-solve --format json | jq .summary
"$d" proof strong "$f" | "$d" proof strong "$f" --verify -
```

Для [деления с переменным делителем](docs/POSITIVE_CERTIFICATES.md#деление-по-ветвям-v9)
можно проверить отдельно существование и однозначность на учебной программе.

```bash
cargo test --release --locked div_u8_reference
```

Один тест сверяет с полным ACIR эталонные решения для всех 65 280 пар `u8`
с ненулевым делителем. Другой проверяет сертификат сильного детерминизма
того же файла. Вместе они устанавливают равенство выхода целочисленному
частному на этой области. [Опыт с ветвлениями](experiments/positive_compare/README.md#деление-с-переменным-делителем)
показывает, когда подтверждается только выход.

Для [деления `u128`](examples/certificates/div_u128/src/main.nr) есть
[символическая проверка соответствия эталону](docs/POSITIVE_CERTIFICATES.md#соответствие-эталону-беззнакового-деления).
Она охватывает все пары с ненулевым делителем. Один сертификат подтверждает
существование решения и правильность каждого выхода во всех решениях.

```bash
d=./target/release/dovod
f=examples/certificates/div_u128.json
s=examples/certificates/specs/div_u128.json
"$d" proof reference "$f" --spec "$s" |
  "$d" proof reference "$f" --spec "$s" --verify -
```

Спецификацию задаёт проверяющий. Режим поддерживает цепочки делений,
остатки и выбор по булевым входам. В [примере с двумя условиями](examples/certificates/specs/nested_u128.json)
ограничение на ненулевой делитель зависит от ветви.

Чтобы проверить две реализации одной арифметической функции, передайте
сразу два ACIR. В этом примере [одна программа](examples/certificates/choose/src/main.nr)
выбирает между квадратами, [другая](examples/certificates/select_square/src/main.nr)
возводит в квадрат выбранное число.

```bash
d=./target/release/dovod
a=examples/certificates/choose.json
b=examples/certificates/select_square.json
"$d" proof equivalent "$a" "$b" |
  "$d" proof equivalent "$a" "$b" --verify -
```

[`proof equivalent`](docs/POSITIVE_CERTIFICATES.md#прямое-сравнение-двух-арифметических-цепей)
проверяет каждое ограничение и совпадение всех возвратов. По умолчанию
входы и выходы сопоставляются по возрастанию номеров проводов. Для
другого порядка задайте пары через `--input` и `--output`.

Для проверки результата компиляции по тексту можно обойтись одним ACIR.
[Команда `proof source`](docs/POSITIVE_CERTIFICATES.md#сверка-с-исходным-текстом)
читает арифметическое подмножество Noir без запуска компилятора. При
`verified` на каждом входе из сигнатуры существует решение и каждый
допустимый результат совпадает с формулой.

```bash
set -eo pipefail
d=./target/release/dovod
a=examples/certificates/choose.json
s=examples/certificates/choose/src/main.nr
"$d" proof source "$a" "$s" |
  "$d" proof source "$a" "$s" --verify -
```

Сверьте `statement.inputs` и `statement.outputs` с нужным порядком
проводов. Пример также проходит с независимой записью той же функции
из [select_square](examples/certificates/select_square/src/main.nr).

В [двух проектах Noir](examples/README.md#два-запуска-на-noir) есть входы
для `nargo execute`, готовые ACIR и независимые эталоны для `proof source`.
В одном проверяется тождество для двух векторов, в другом восемь битов
управляют выбором между квадратами.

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
| Независимо перепроверить равенства ACIR | [Совместная проверка Rust и Python](experiments/independent/README.md) |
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
