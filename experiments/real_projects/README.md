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
