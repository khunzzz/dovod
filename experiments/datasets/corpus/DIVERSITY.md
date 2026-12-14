# Чем различаются примеры

## Короткие модели

Из 40 примеров 15 основаны на материалах о Circom, 9 — о Halo2. Ещё по 3 относятся к Cairo и Arkworks (включая R1CS), по 2 — к Bellperson и Risc0. По одному примеру приходится на Custom/Aztec, Gnark, PIL, PIL/zkASM, Plonky3 и zkEVM DSL.

Это распределение по столбцу `original_dsl` в [списке источников](provenance.tsv). Оно показывает, из каких публикаций отбирали примеры, а не как часто встречаются ошибки в каждой среде. Сами модели написаны на Noir.

## Парные модели

В [манифесте](realistic_manifest.tsv) 12 пар `medium`, 6 `large` и 2 `stress`. Это деление по размеру. Ниже те же 20 пар сгруппированы по тому, какое условие влияет на однозначность результата.

| Что проверяют | Число пар | Имена в манифесте |
| --- | ---: | --- |
| Зависимость равенства от флага | 6 | `medium_merkle_airdrop_nullifier`, `medium_rlp_tx_calldata`, `medium_guarded_hash_bypass`, `medium_vm_alu_trace`, `large_passport_disclosure`, `stress_rollup_mega_batch` |
| Связь частного и остатка | 3 | `medium_bigint_modmul`, `medium_division_remainder_bound`, `large_zkevm_transaction` |
| Диапазон старшей части числа или переноса | 3 | `medium_chacha_quarter_round`, `medium_zkemail_header_pack`, `medium_range_high_limb_alias` |
| Выбор одного из двух значений | 2 | `medium_mpt_account_update`, `medium_selector_onehot_transfer` |
| Баланс сумм и комиссий | 3 | `medium_fixed_point_order`, `large_private_rollup_batch`, `large_fee_conservation_alias` |
| Изменение конечного состояния виртуальной машины | 2 | `large_vm_execution_trace`, `stress_vm_mega_trace` |
| Допустимые значения индекса при поиске в таблице | 1 | `large_lookup_index_membership` |

Обе пары `stress` созданы специально для измерений на длинных цепочках. Это не два дополнительных случая из реальных проектов.

Во всех парах `main` возвращает одно значение `Field`. Вариант `fixed` явно связывает результат с контрольным значением. Такая связь может быть строже, чем исправление в исходном проекте. [Пояснения к вариантам](realistic_provenance.tsv) позволяют отличить детали модели от сведений об оригинале.
