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

## Проверка пары на всей цепи

В [учебном делении](unsafe_division_hint/src/main.nr) при входах
`(числитель, знаменатель) = (0, 1)` возможны два полных набора значений.

| Набор | `w0` | `w1` | `w2`, выход | `w3`, частное | `w4`, обратный элемент |
|---|---|---|---|---|---|
| A | 0 | 1 | 0 | 0 | 1 |
| B | 0 | 1 | 1 | 1 | 1 |

Оба удовлетворяют `w1*w4=1` и `w2=w3`. В [исправленном варианте](verified_division_hint/src/main.nr)
равенство `w0=w1*w3` исключает B. Это заранее заданный контроль для двух
готовых файлов. Пара в отчёте `scan` может относиться только к компоненте
выхода. Здесь [тест](../src/certify.rs) проверяет все ограничения без среза.

```bash
cargo test --release --locked division_hint_examples_check_the_full_pair
```

## Два запуска на Noir

Это два учебных проекта с входами `Prover.toml`, исходным кодом и
отдельным арифметическим эталоном. На примерах можно сравнить запуск
при конкретных значениях с доказательством для всех входов.

| Проект | Что вычисляет программа | Что задаёт эталон | Входы и ответ `nargo execute` |
|---|---|---|---|
| [gram2](certificates/gram2/src/main.nr) | Произведение сумм квадратов минус квадрат скалярного произведения | [Квадрат определителя](certificates/gram2/reference.nr) | [Векторы (1, 2) и (3, 4)](certificates/gram2/Prover.toml) дают `0x04` |
| [zero_mask](certificates/zero_mask/src/main.nr) | Выбрать число и возвести в квадрат | [Выбрать между квадратами](certificates/zero_mask/reference.nr) | [Восемь нулей, x = 3, y = 5](certificates/zero_mask/Prover.toml) дают `0x09` |

Для `gram2` ответ равен $5\cdot25-11^2=(1\cdot4-2\cdot3)^2=4$.
Для `zero_mask` выражение $m=\prod_i(1-b_i)$ равно единице, только когда
все биты нулевые. Тогда результат равен $x^2$. Если хотя бы один бит
равен единице, получаем $y^2$. Например, с первым битом `true` ответ
второго примера изменится с 9 на 25 (`0x19`).

Для запуска с Nargo 1.0.0-rc.4 из корня репозитория выполните

```bash
for name in gram2 zero_mask; do
  (cd "examples/certificates/$name" && nargo execute)
done
```

Для доказательства подходят уже сохранённые [gram2.json](certificates/gram2.json)
и [zero_mask.json](certificates/zero_mask.json). Достаточно release-сборки DOVOD.

```bash
set -eo pipefail
d=./target/release/dovod
for name in gram2 zero_mask; do
  a="examples/certificates/$name.json"
  s="examples/certificates/$name/reference.nr"
  "$d" proof source "$a" "$s" | "$d" proof source "$a" "$s" --verify -
done
```

Ожидается `verified` для обоих проектов. В первом примере достаточно
разреженных многочленов. Во втором проверяющий использует [полиномиальную
диаграмму](../docs/POSITIVE_CERTIFICATES.md#полиномиальные-диаграммы).
Файл `Prover.toml` здесь не читается. Чтобы проверить свою сборку,
вместо сохранённого JSON передайте `examples/certificates/$name/target/$name.json`.

## Сумма кубов не зависит от порядка пары

[Функция Noir](certificates/symmetric_cubes/src/main.nr) принимает два поля.
Подсказка возвращает их в исходном порядке. В ACIR зафиксированы лишь сумма
и произведение. При [входе 3 и 5](certificates/symmetric_cubes/Prover.toml)
допустимы обе перестановки. Равенство `a³+b³=(a+b)³−3ab(a+b)` даёт 152
в каждом случае.

Из корня репозитория можно выполнить пример и проверить
[сохранённый артефакт](certificates/symmetric_cubes.json).

```bash
(cd examples/certificates/symmetric_cubes && nargo execute)
f=examples/certificates/symmetric_cubes.json
./target/release/dovod scan "$f" --fixed all-params --targets returns --no-solve --no-refine --local-proofs --format json > target/symmetric_cubes.scan.json
./target/release/dovod proof verify "$f" target/symmetric_cubes.scan.json --local --from-scan --witness 2
```

Один запуск Nargo возвращает `0x98`. В [локальном сертификате](../docs/POSITIVE_CERTIFICATES.md#восстановление-уравнения-по-нескольким-строкам-v11)
для выхода `w2` провод `w3` обозначает первый элемент пары. Строка 1 выражает
через него второй элемент, строка 2 задаёт квадратное уравнение, строки 3–5
задают квадраты и сумму кубов. При `--targets all` однозначен только выход.

## Два уравнения с общим корнем

В [программе Noir](certificates/common_value/src/main.nr) подсказка
возвращает входное значение. Ограничения требуют одновременно
`(t−x)(t²−1)=0` и `(t−x)(t²−2)=0`. Их разность даёт `t=x`.
Поэтому при каждом фиксированном `x` однозначен и результат подсказки.

```bash
(cd examples/certificates/common_value && nargo execute)
f=examples/certificates/common_value.json
./target/release/dovod scan "$f" --fixed all-params --targets all --no-solve --no-refine --strong-proofs --format json > target/common_value.scan.json
./target/release/dovod proof strong "$f" --verify target/common_value.scan.json --from-scan
```

При [входе 7](certificates/common_value/Prover.toml) Nargo возвращает
`0x07`. Для [сохранённого ACIR](certificates/common_value.json) проверка
[сертификата](../docs/POSITIVE_CERTIFICATES.md#пересечение-уравнений-и-кратные-корни-v12)
даёт `verified` для пяти целей, включая четыре промежуточных значения.
В режиме `--fixed public` вход `x` не закреплён.
