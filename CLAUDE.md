# DOVOD для Claude Code

@AGENTS.md

[AGENTS.md](AGENTS.md) — общие правила работы, инварианты и проверки перед передачей.
Если импорт не раскрылся, прочитайте файл перед правками. Обновляйте общие правила там,
а здесь оставляйте короткие сценарии запуска.

## Выбор контекста

- **Вопрос о команде.** Сверьте [примеры](README.md) с `--help` собранного бинарника и [маршрутизацией команд](src/lib.rs). Не загружайте всю НИР для изменения CLI.
- **Неожиданный ответ `scan`.** Сохраните исходный JSON, `--fixed`, `--targets` и лимиты. По [пути запроса](docs/DEVELOPMENT.md) найдите первый слой, где расходятся ожидание и факт. Сверьте [статус цели и общий класс](docs/SOUNDNESS.md).
- **Сертификат.** Сначала определите вход: [ACIR и номер возврата](examples/certificates/README.md), [отчёт `scan`](docs/RESEARCH_PORT.md) или [готовые полиномы](examples/weighted/README.md). Эти форматы не взаимозаменяемы.
- **Исследование.** Начните с [ошибок и открытых вопросов](research_lab/README.md). Откройте только нужный ID и его поправки. Проверьте [статус реализации](docs/research/ports.tsv) до заявления о возможностях CLI.

## Две быстрые проверки

Из корня репозитория после [сборки](README.md#первый-запуск). Обе проверки используют готовые артефакты, `nargo` не нужен.

**Изменился отчёт.** Сравните одну цепь при разном охвате. В первом запуске выход однозначен, но общий класс `indeterminate`. Во втором ожидается `strong_determinism`.

```bash
d="${CARGO_TARGET_DIR:-target}/release/dovod"
f=examples/artifacts/verified_unconstrained.json
"$d" scan "$f" --targets returns
"$d" scan "$f" --targets all
```

**Изменился импорт доказательства.** В Bash передайте отчёт напрямую проверяющему. Ожидается `verified` для `w2`. Проверяется только `positive_proof`, а не остальные поля отчёта.

```bash
set -o pipefail
d="${CARGO_TARGET_DIR:-target}/release/dovod"
f=examples/certificates/cubic.json
"$d" scan "$f" --no-solve --no-refine --format json --positive-proof 2 |
  "$d" proof verify "$f" - --witness 2 --compose --from-scan
```

Для отрицательного контроля поменяйте `--witness 2` на `--witness 3` только в `verify`.
`w3` здесь промежуточная переменная. Убедитесь, что команда отвергла цель, а не завершилась из-за ошибки ввода или сборки.
