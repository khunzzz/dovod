# Проверка реальных проектов Noir

Сценарий `run.py` закрывает пункт «Реальные проекты» третьего этапа НИР. Он находит все отслеживаемые Git бинарные пакеты Noir, дважды компилирует каждый пакет и запускает DOVOD на каждом успешно полученном артефакте. Предыдущий опыт в [журнале](../../research_lab/RND.md) ограничивался двумя сборками 75 выбранных пакетов ZKPassport/ProveKit и не запускал DOVOD; отличие этого опыта — полный обход бинарных пакетов, добавление `noir-examples` и непосредственный анализ ACIR:


```text
nargo compile --force (первый и второй запуск)
  → SHA-256 ACIR и канонического ABI
  → dovod scan --fixed all-params --targets all --format json
```

Библиотеки (`type = "lib"`) учитываются в инвентаре, но не считаются цепями: у них нет исполняемой функции `main`. Несколько пакетов с одинаковым именем различаются по пути манифеста и SHA-256 отслеживаемых файлов пакета. Пакеты общего workspace компилируются через `nargo compile --package <name>` из корня workspace.

## Источники

Основной корпус:

- [zkpassport/circuits](https://github.com/zkpassport/circuits) — производственные цепи проверки паспортов, подписей, раскрытия данных и аттестации устройств;
- [worldfnd/provekit](https://github.com/worldfnd/provekit) — примеры Noir, тесты ACIR→R1CS, криптографические и паспортные цепи;
- [noir-lang/noir-examples](https://github.com/noir-lang/noir-examples) — официальные учебные и интеграционные примеры.

На зафиксированных в отчёте ревизиях полный обход содержит 1 288 бинарных пакетов: 1 209 ZKPassport, 70 ProveKit и 9 `noir-examples`; ещё 56 манифестов описывают библиотеки. Для оперативного сквозного эксперимента выделен расширенный корпус из 84 цепей: все 79 пакетов ProveKit/`noir-examples` и пять пакетов ZKPassport — `compare_age`, `disclose_bytes`, `inclusion_check_nationality`, `exclusion_check_nationality`, `bind`. Это отдельная явно заданная выборка, а не утверждение о восстановлении отсутствующего списка 75 пакетов предыдущего опыта.

Кандидаты для следующего независимого набора:

- [noir-lang/noir-starter](https://github.com/noir-lang/noir-starter) — небольшие шаблоны Foundry и Hardhat; полезны для контроля базового пути, но добавляют мало разнообразия к основному корпусу;
- [noir-lang/noir](https://github.com/noir-lang/noir) — собственные тестовые программы компилятора; нужны для сопоставления диагностики Noir и DOVOD на одной ревизии компилятора;
- [AztecProtocol/aztec-packages](https://github.com/AztecProtocol/aztec-packages) — протокольные цепи и контракты в `noir-projects`; требуют отдельной настройки версии и учёта ресурсов;
- [zkemail/zkemail.nr](https://github.com/zkemail/zkemail.nr) — RSA/DKIM, обработка заголовков и частичный SHA-256; перспективен для проверки больших криптографических цепей и операций с памятью, примеры нужно отделять от библиотечных пакетов.

ProveKit сам по себе является доказывающей системой: Noir/ACIR → R1CS → WHIR. DOVOD исследует другое свойство на уровне ACIR — возможность двух допустимых раскладок с разными выходами или промежуточными значениями при одинаковых полных входах. Успешное доказательство выполнения ProveKit не заменяет эту проверку.

## Запуск

Нужны Python 3.11+, Git, `nargo`, собранный `target/release/dovod` и три локальных чистых checkout. В командах `WORK` обозначает каталог с исходниками, а не путь внутри DOVOD.

```bash
WORK=/path/to/checkouts
NARGO=/path/to/nargo
OUT=target/real-projects/full

python3 experiments/real_projects/run.py \
  "zkpassport/circuits=$WORK/circuits" \
  "worldfnd/provekit=$WORK/provekit" \
  "noir-lang/noir-examples=$WORK/noir-examples" \
  --nargo "$NARGO" \
  --adapter ./target/release/dovod \
  --out "$OUT" \
  --jobs 2 \
  --compile-timeout 300 \
  --scan-timeout 120 \
  --target-timeout 5000
```

Версии компилятора и DOVOD нужно записать вместе с результатом. Для снимка текущего исследования используется `nargo 1.0.0-beta.26`: эта ревизия закреплена в Rust-зависимостях ProveKit и успешно компилирует пакеты с требованием `compiler_version >= 1.0.0`. Это не утверждение, что она совпадает с версией Noir JS из `package.json` ZKPassport.

Сборка и чтение артефакта — разные проверки. Основной DOVOD с ACIR `1.0.0-rc.4` загрузил исследованные артефакты `beta.26`, но отклонил `beta.19` (`invalid type: integer, expected a sequence`). Простая смена трёх ACIR-зависимостей на `beta.19` в отдельном worktree непригодна: помимо фиксации `keccak 0.2.0-rc.1`, текущий код требует портирования `MemOp`, идентификаторов Brillig и обработки адресов памяти. Поэтому в основной анализ включаются только артефакты, реально загруженные бинарником; версии и ошибки остальных сохраняются отдельно.

Для пилота можно повторить `--package` с точным именем пакета или путём `Nargo.toml`. Без `--package` выбираются все бинарные пакеты:

```bash
python3 experiments/real_projects/run.py \
  "worldfnd/provekit=$WORK/provekit" \
  --nargo "$NARGO" --out target/real-projects/pilot \
  --package noir-examples/basic/Nargo.toml --skip-scan
```

Прерванную компиляцию продолжает `--resume`: готовые пакеты читаются из `results.json` и инкрементального `builds.jsonl`, остальные компилируются. Если двойная компиляция уже завершена, анализ запускается через `--scan-existing` без повторной компиляции. Ключ повторного использования включает репозиторий, манифест, ревизию и SHA-256 пакета:

```bash
python3 experiments/real_projects/run.py \
  "zkpassport/circuits=$WORK/circuits" \
  "worldfnd/provekit=$WORK/provekit" \
  "noir-lang/noir-examples=$WORK/noir-examples" \
  --nargo "$NARGO" --adapter ./target/release/dovod \
  --out "$OUT" --scan-existing --jobs 2 \
  --scan-timeout 120 --target-timeout 5000
```

## Что сохраняется

Все объёмные данные остаются в игнорируемом `OUT`:

- `pairs.csv` — журнал двух сборок в формате [build_pairs](../build_pairs/pairs.py); `repeated` означает совпадение обеих пар хешей ACIR и ABI, `different` — хотя бы одно различие;
- `builds.jsonl` — инкрементальный журнал завершённых двойных компиляций для `--resume`;
- `results.json` — ревизия, пакет, коды возврата, время, ошибки, хеши и результаты `scan` по каждому пакету;
- `summary.json` — знаменатели, число собранных и проанализированных пакетов, таймауты, ошибки и классификации; `built` означает успешную первую сборку, `failed` — отказ хотя бы одной из двух; там же сохраняются ревизия DOVOD, версия и SHA-256 инструментов;
- `artifacts/` — только `noir_version` и `bytecode` первой успешной сборки, без локальных путей и debug metadata;
- `scan/` — отчёт DOVOD по каждому проанализированному пакету; до `--full-report-max-bytes` (по умолчанию 16 000 000) сохраняются полные цели и причины `unsupported`/`abstracted`, для больших артефактов применяется `--summary-only` со счётчиками без гигантских списков целей;
- `logs/` — объединённый stdout/stderr компилятора и stderr анализатора.

SHA-256 ACIR вычисляется от UTF-8 строки `bytecode`; SHA-256 ABI — от канонического JSON ABI с сортировкой ключей. `unique_acir` считается только среди пакетов с двумя успешными совпадающими сборками. Полные причины операций остаются в `results.json`; в `summary.json` номера опкодов и разрядности `RANGE` обобщены для компактности. Проверка журнала:

```bash
python3 experiments/build_pairs/pairs.py \
  zkpassport/circuits worldfnd/provekit noir-lang/noir-examples \
  < "$OUT/pairs.csv"
```

`--compile-timeout` ограничивает каждую из двух компиляций. `--target-timeout` передаётся DOVOD как лимит на цель; `--scan-timeout` — отдельный внешний wall-clock лимит на весь пакет. Истёкший лимит записывается как `timeout`, а не как `verified` или `unsafe`.

## Границы вывода

- Корпус не имеет независимой разметки детерминизма. По нему оцениваются работоспособность, покрытие, повторяемость сборки, время и классы ответов, а не точность обнаружения уязвимостей.
- `strong_determinism` и другие классификации относятся к конкретному артефакту ACIR и режиму `--fixed all-params`. Их нельзя переносить на весь репозиторий, если часть пакетов не собрана или не проанализирована.
- Однозначность не гарантирует существование решения и соответствие замыслу программы. Подтверждённое расхождение тоже требует разбора спецификации до вывода об уязвимости.
- Результаты разных версий `nargo` не объединяются как одна выборка. Удалённые зависимости и кеш `nargo` должны быть описаны для строгого воспроизведения окружения.
- Массовая компиляция использует `--silence-warnings`. Для отдельного пункта о диагностике Noir нужен запуск без этого флага на одной размеченной выборке; настоящий журнал её не заменяет.

Проверки сценария:

```bash
python3 experiments/real_projects/test_run.py
python3 experiments/build_pairs/test_pairs.py
```

## Сравнение сертификатов покрытия

[Сравнение](compare_coverage.py) принимает пути к собранным артефактам
Noir. Для [замера](../../docs/research/REAL_PROJECTS.md#перепроверка-покрытия-на-исходных-пакетах)
нужны Nargo 1.0.0-rc.4, сборка DOVOD с ревизии `d4584fd` в `BASELINE`
и текущая сборка в `DOVOD`. Переменные `ZKP` и `PROVEKIT` указывают
на корни репозиториев с ревизиями из отчёта. Пути к бинарникам абсолютные.
Команды для Bash выполняются из корня DOVOD.

```bash
for name in compare_age disclose_bytes bind inclusion_check_nationality exclusion_check_nationality; do
  (cd "$ZKP" && "$NARGO" compile --package "$name" --force) || exit 1
done
python3 -B experiments/real_projects/compare_coverage.py --baseline "$BASELINE" --dovod "$DOVOD" \
  "$ZKP"/target/{compare_age,disclose_bytes,bind,inclusion_check_nationality,exclusion_check_nationality}.json
```

Для отдельной серии ProveKit команды ниже оставляют за пределами
сравнения девяти пар пакет `keccak_2048`. На нём ожидается ошибка
`too many local opcodes` в обеих сборках.

```bash
root="$PROVEKIT/noir-examples/csp-benchmarks"
for name in {sha256,keccak}_{128,256,512,1024,2048}; do
  (cd "$root/$name" && "$NARGO" compile --force) || exit 1
done
python3 -B experiments/real_projects/compare_coverage.py --baseline "$BASELINE" --dovod "$DOVOD" \
  "$root"/{sha256_{128,256,512,1024,2048},keccak_{128,256,512,1024}}/target/*.json
```

Каждая строка JSON содержит хеши файла и байткода. Поля `before` и
`after` отражают размер покрытия, `before_outputs` и `after_outputs`
учитывают только выходы. Поля `gained` и `lost` сравнивают множества
номеров. Потеря хотя бы одной цели или ошибка приводят к ненулевому
коду возврата. Полная проверка не требует отправки артефактов в сеть.

## Выборка ZKPassport по семействам

[Сценарий](zkpassport.py) читает корневой workspace, исключает библиотеки
и группирует бинарные пакеты по первому каталогу внутри `src/noir/bin`.
Разные тексты `src/main.nr` могут скомпилироваться в одинаковый ACIR.
На ревизии `ca9d356f87967dd4f8da9f05ef9cb1b398e9879b` отобраны все
пакеты девяти семейств размером до 30, по одному для `address` и
`sig-check`, по два для `attested_id` и `facematch` с Android и iOS.
Все исключения видны в таблице `REPRESENTATIVES`. Флаг `--all-packages`
снимает отбор при перечислении и при проверке артефактов.

Выполните из корня DOVOD с переменной `ZKP`, указывающей на исходники
ZKPassport, и [окружением независимой проверки](../independent/README.md#запуск).
Для инвентаризации и получения списка компиляции достаточно Python 3.11+.

```bash
script=experiments/real_projects/zkpassport.py
out=target/real-projects/zkpassport-83
mkdir -p "$out"
python3 -B "$script" "$ZKP" > "$out/inventory.jsonl"
python3 -B "$script" "$ZKP" --list > "$out/packages.txt"
python3 -B "$script" "$ZKP" --list --all-packages > "$out/all-packages.txt"
```

Собирайте из одного чистого checkout с Nargo 1.0.0-rc.4. Для каждого
имени из списка используется `nargo compile --package ИМЯ --force --silence-warnings`
из корня ZKPassport. Для [замера](../../docs/research/REAL_PROJECTS.md#выборка-по-семействам-zkpassport)
оставляйте в каталоге артефактов только JSON успешных компиляций
текущего запуска. Сценарий не может установить происхождение старого
файла по его имени. По умолчанию читается `$ZKP/target`. Другой каталог
можно указать через `--artifacts`.

```bash
python3 -B "$script" "$ZKP" --dovod "$DOVOD" --jobs 2 --large > "$out/checks.jsonl"
```

Каждая строка содержит имя пакета и результат. Поле `claims` показывает
размер воспроизведённого покрытия Rust. В `proved_by_both` входят цели
с дополнительным выводом из ACIR в Python. Для пакета с выходами `proved`
требует весь заявленный набор и все выходы. Без выходов включается
`--all`, и тогда нужны все цели функции. Учитывайте `scope` при сравнении.
При любом результате кроме `proved` команда вернёт код 1 после всей серии.
Статусы `missing`, `timeout`, `rejected` и `error` сохраняются отдельно.
Флаг `--large` передаётся обеим реализациям. Без него действуют стандартные
лимиты. В отчёте приведены измерения на одной компиляции каждого пакета.
Двойная проверка равенств и двойная компиляция проверяют разные свойства.

При чтении отчёта сверяем типы счётчиков, код возврата и размеры множеств.
Для пакета с выходами `requested` равно размеру объединения заявленных
целей и выходов. В заявленном наборе должно быть ровно
`claims + outputs − requested` выходов. Проверяем, что в эту часть
помещаются все совместно подтверждённые выходы, а в оставшуюся часть
все совместно подтверждённые промежуточные значения. Число целей,
подтверждённых только Python, ограничено
разностью `requested − claims`. Эти проверки выявляют противоречия
между счётчиками. Сами доказательства проверяет `paired.py`.

Для локализации задержек добавьте `--timings`. В `seconds` записано время
по монотонным часам для каждого запущенного процесса. `synthesis` измеряет
создание сертификата, `replay` его перепроверку, `paired` весь отдельный
процесс Python вместе с ещё одним повтором Rust. Компиляция Nargo в эти
времена не входит. Лимиты внешних процессов составляют 60, 60 и 120 секунд
соответственно. При истечении такого лимита заполняются `stage` и
`timeout_seconds`. При ненулевом коде выхода Rust смотрите `exit_code` и
`reason`. В частности, отказ из-за ширины уравнения имеет статус `error`.
При отказе внутри `paired.py` сохраняются `rejected` и диагностика процесса.
Для `inconclusive` оба процесса проверки успели завершиться, но их общих
выводов недостаточно для запрошенного охвата.
