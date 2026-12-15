# RND-007 · предупреждения компилятора и ранее доказанный выход

База `89f04d72cfa797fa25bc0e5a8565bbac09edf0a4`. Только собственные положительные учебные программы RND-004, вариант A.

| Срез | Единиц | Обе команды успешны | С предупреждением | Байт-код = | Операции = | Полное совпадение | off ✓ | proof ✓ | Без предупреждений, полное совпадение и обе ✓ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Все · ID | 60 | 60 | 0 | 60 | 60 | 60 | 60 | 60 | 60 |
| Все · уникальные ACIR | 57 | 57 | 0 | 57 | 57 | 57 | 57 | 57 | 57 |
| Основные · ID | 40 | 40 | 0 | 40 | 40 | 40 | 40 | 40 | 40 |
| Основные · уникальные ACIR | 37 | 37 | 0 | 37 | 37 | 37 | 37 | 37 | 37 |
| Отложенные · ID | 20 | 20 | 0 | 20 | 20 | 20 | 20 | 20 | 20 |
| Отложенные · уникальные ACIR | 20 | 20 | 0 | 20 | 20 | 20 | 20 | 20 | 20 |

В обоих срезах встречается 0 одинаковых распакованных байткодов. Группы посчитаны заново внутри каждого среза, не сложением.
Заголовков предупреждений: 0. Неуспешные команды не дают основания утверждать отсутствие предупреждений.

В `static` при фиксированных **всех** параметрах проверялось только возвращаемое значение. `off` и `proof` — архивные ответы без SMT, второй с включённой квадратичной опцией. Методы решения по ответам: linear_propagation.
Это не новое доказательство, не проверка всех внутренних переменных и не доказательство существования решения для каждого входа. Молчание компилятора само по себе ничего из этого не доказывает. Нет отрицательных случаев: точность и полноту выявления ошибок оценивать нельзя. Это не корпус штатного фаззера. Отложенная часть унаследована и не была слепой.

## По программам

Операции — ACIR Opcodes из `info`, было → стало. «=» — точная строка bytecode и распакованные байты после обеих команд. Строки — номера в исходном `raw.jsonl`, с единицы. Полные хеши и методы — `results.json`, исходники — `selection.json` → cases → ID → A → source, ответы — `static.jsonl`, сырые выходы — `attempts/ID.json`. Условия и проверка — `../PROTOCOL.md`.

| ID | Отложен | Предупр. | off | proof | Байт-код | Операции | Строки |
|---|---|---:|---|---|---|---|---|
| `II_2_mono_1` | нет | 0 | verified | verified | = | 4 → 4 | 38/39 |
| `II_2_mono_16` | нет | 0 | verified | verified | = | 6 → 6 | 41/42 |
| `II_2_mono_2` | нет | 0 | verified | verified | = | 4 → 4 | 44/45 |
| `II_2_mono_4` | нет | 0 | verified | verified | = | 4 → 4 | 47/48 |
| `II_2_mono_8` | нет | 0 | verified | verified | = | 5 → 5 | 50/51 |
| `II_2_sym_1` | нет | 0 | verified | verified | = | 4 → 4 | 53/54 |
| `II_2_sym_16` | нет | 0 | verified | verified | = | 12 → 12 | 56/57 |
| `II_2_sym_2` | нет | 0 | verified | verified | = | 6 → 6 | 59/60 |
| `II_2_sym_4` | нет | 0 | verified | verified | = | 8 → 8 | 62/63 |
| `II_2_sym_8` | нет | 0 | verified | verified | = | 10 → 10 | 65/66 |
| `II_4_mono_1` | нет | 0 | verified | verified | = | 5 → 5 | 68/69 |
| `II_4_mono_16` | нет | 0 | verified | verified | = | 6 → 6 | 71/72 |
| `II_4_mono_2` | нет | 0 | verified | verified | = | 5 → 5 | 74/75 |
| `II_4_mono_4` | нет | 0 | verified | verified | = | 5 → 5 | 77/78 |
| `II_4_mono_8` | нет | 0 | verified | verified | = | 5 → 5 | 80/81 |
| `II_4_sym_1` | нет | 0 | verified | verified | = | 5 → 5 | 83/84 |
| `II_4_sym_16` | нет | 0 | verified | verified | = | 13 → 13 | 86/87 |
| `II_4_sym_2` | нет | 0 | verified | verified | = | 7 → 7 | 89/90 |
| `II_4_sym_4` | нет | 0 | verified | verified | = | 9 → 9 | 92/93 |
| `II_4_sym_8` | нет | 0 | verified | verified | = | 11 → 11 | 95/96 |
| `II_8_mono_1` | да | 0 | verified | verified | = | 6 → 6 | 98/99 |
| `II_8_mono_16` | да | 0 | verified | verified | = | 6 → 6 | 101/102 |
| `II_8_mono_2` | да | 0 | verified | verified | = | 6 → 6 | 104/105 |
| `II_8_mono_4` | да | 0 | verified | verified | = | 6 → 6 | 107/108 |
| `II_8_mono_8` | да | 0 | verified | verified | = | 6 → 6 | 110/111 |
| `II_8_sym_1` | да | 0 | verified | verified | = | 6 → 6 | 113/114 |
| `II_8_sym_16` | да | 0 | verified | verified | = | 14 → 14 | 116/117 |
| `II_8_sym_2` | да | 0 | verified | verified | = | 8 → 8 | 119/120 |
| `II_8_sym_4` | да | 0 | verified | verified | = | 10 → 10 | 122/123 |
| `II_8_sym_8` | да | 0 | verified | verified | = | 12 → 12 | 125/126 |
| `I_2_mono_1` | нет | 0 | verified | verified | = | 3 → 3 | 128/129 |
| `I_2_mono_16` | нет | 0 | verified | verified | = | 3 → 3 | 131/132 |
| `I_2_mono_2` | нет | 0 | verified | verified | = | 3 → 3 | 134/135 |
| `I_2_mono_4` | нет | 0 | verified | verified | = | 3 → 3 | 137/138 |
| `I_2_mono_8` | нет | 0 | verified | verified | = | 3 → 3 | 140/141 |
| `I_2_sym_1` | нет | 0 | verified | verified | = | 3 → 3 | 143/144 |
| `I_2_sym_16` | нет | 0 | verified | verified | = | 11 → 11 | 146/147 |
| `I_2_sym_2` | нет | 0 | verified | verified | = | 5 → 5 | 149/150 |
| `I_2_sym_4` | нет | 0 | verified | verified | = | 7 → 7 | 152/153 |
| `I_2_sym_8` | нет | 0 | verified | verified | = | 9 → 9 | 155/156 |
| `I_5_mono_1` | нет | 0 | verified | verified | = | 5 → 5 | 158/159 |
| `I_5_mono_16` | нет | 0 | verified | verified | = | 6 → 6 | 161/162 |
| `I_5_mono_2` | нет | 0 | verified | verified | = | 5 → 5 | 164/165 |
| `I_5_mono_4` | нет | 0 | verified | verified | = | 5 → 5 | 167/168 |
| `I_5_mono_8` | нет | 0 | verified | verified | = | 5 → 5 | 170/171 |
| `I_5_sym_1` | нет | 0 | verified | verified | = | 5 → 5 | 173/174 |
| `I_5_sym_16` | нет | 0 | verified | verified | = | 13 → 13 | 176/177 |
| `I_5_sym_2` | нет | 0 | verified | verified | = | 7 → 7 | 179/180 |
| `I_5_sym_4` | нет | 0 | verified | verified | = | 9 → 9 | 182/183 |
| `I_5_sym_8` | нет | 0 | verified | verified | = | 11 → 11 | 185/186 |
| `I_7_mono_1` | да | 0 | verified | verified | = | 6 → 6 | 188/189 |
| `I_7_mono_16` | да | 0 | verified | verified | = | 8 → 8 | 191/192 |
| `I_7_mono_2` | да | 0 | verified | verified | = | 6 → 6 | 194/195 |
| `I_7_mono_4` | да | 0 | verified | verified | = | 6 → 6 | 197/198 |
| `I_7_mono_8` | да | 0 | verified | verified | = | 7 → 7 | 200/201 |
| `I_7_sym_1` | да | 0 | verified | verified | = | 6 → 6 | 203/204 |
| `I_7_sym_16` | да | 0 | verified | verified | = | 14 → 14 | 206/207 |
| `I_7_sym_2` | да | 0 | verified | verified | = | 8 → 8 | 209/210 |
| `I_7_sym_4` | да | 0 | verified | verified | = | 10 → 10 | 212/213 |
| `I_7_sym_8` | да | 0 | verified | verified | = | 12 → 12 | 215/216 |

## Совпадающие байткоды (группы с повторами)

- `71dd04f19568454336d3039c3c270241458177c22d0898193c6e256ba03c15cb`: I_2_mono_1, I_2_mono_16, I_2_mono_4
- `aa11716454339b470c2abbfc95b0187f8ee9c0df64473b0e3ef2e2c947a4f40b`: I_2_mono_2, I_2_mono_8
