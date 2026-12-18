# Однозначность выхода: один положительный пример

Из корня репозитория после `cargo build --release --locked`:

```sh
export DOVOD="${CARGO_TARGET_DIR:-$PWD/target}/release/dovod"
export NARGO="$(command -v nargo)"
(cd experiments/positive_compare && python3 -B -m unittest -q)
python3 -B experiments/positive_compare/compare.py --dovod "$DOVOD" --nargo "$NARGO" --budget 5 --repeats 3
```

Для сравнения добавьте `--picus /путь/к/picus --nave /путь/к/nave --cvc5 /путь/к/cvc5`. Для NAVe нужен cvc5 с поддержкой конечных полей. Передавайте только проверенные бинарники. Скрипт не ищет их по PATH, не скачивает и не устанавливает инструменты. Для DOVOD используйте совместимый `nargo 1.0.0-rc.4`. Тест `test_live` использует `DOVOD` и `NARGO`, без них пропускается.

Python 3, stdlib, Linux. Первая строка вывода — новый путь `positive-compare-…/report.json` во временном каталоге. Рядом остаются исходники, R1CS и артефакт Noir. Отчёт содержит аргументы, хеши файлов, потоки вывода, код завершения и длительность процесса в нс. Одинаковый внешний тайм-аут на вызов, одно ядро, лимит виртуального адресного пространства 3 ГиБ на процесс. Запуски последовательные без прогрева. Это не выравнивает внутренние лимиты, форматы и работу компиляторов. `unavailable` означает отсутствие нужного бинарника; `unconfirmed` — нет подтверждённого положительного результата. Нулевой код завершения самого скрипта означает создание отчёта, не доказательство свойства.

## Что сравниваем

В скалярном поле BN254 при равных публичных входах значения `x*x+10` равны: разность равна `(x-y)*(x+y)`. Не проверяются инъективность, существование решений, все внутренние значения или соответствие спецификации.

* DOVOD: `prove target/positive.json --format json` после отдельного `nargo compile`. Требуем один `verified` для `returns`, `all-params` и совпадение SHA-256. Исходники `src/cli.rs`, `src/certificates/auto.rs`.
* Picus Rust `df6b5a37c5ec7bd88ab8211109cb1d196eea43fa`: `check --r1cs positive.r1cs --format json`. Собственная запись R1CS v1: провода `(1,out,x)`, единственное равенство `x*x = out-10`. Требуем `safe` и ожидаемые размеры. См. `crates/picus-cli/src/main.rs:30–77,574–605`, `crates/picus-r1cs/src/parser_tests.rs`. Это не байты ACIR.
* NAVe `c99d06554737a16d5601abb95d99f76c7b3be0d3`: `formal-verify --backend=ff-gb --verbose=quiet`. Отдельная категория `self-composition`: при `assert(x == y)` проверяется `verify_assert(a == b)` для двух вычислений. Это утверждение в специально написанной программе, **не** доказательство однозначности возврата исходного ACIR. Время включает компиляцию. Пустой список утверждений не засчитывается. См. `nave_cli/src/cli/fv_cmd.rs:161–165,429–446`, `acir_checker/src/encoder.rs:465,1162`.
