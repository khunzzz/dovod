use super::*;

fn evaluate(input: Value) -> Value {
    report(lab(&["conflict", "-"], &input))
}

#[test]
fn prime_power_window_has_exact_prices_and_full_first_axis() {
    let q = 1u64 << 30;
    let output = evaluate(json!({"kind":"p16","q":q}));
    assert_eq!(output["model"], "finite_field_symbolic");
    assert_eq!(output["field"], json!({"prime":2,"extension":30}));
    assert_eq!(output["window_n"], 1036);
    assert_eq!(output["m"], 4);
    assert_eq!(output["l"], 65);
    assert_eq!(output["a_max"], 1);
    assert_eq!(output["n"], 519);
    assert_eq!(output["box_max"][0], q - 1);
    assert_eq!(output["reference"]["v"], 518);
    assert_eq!(output["reference"]["a"], 1);
    assert_eq!(output["reference"]["other_profiles_passed"], 518);
    assert_eq!(output["levels_lower_bound"], 517);
    assert_eq!(output["schedule"]["nodes_materialized"], false);
    assert!(output.get("verified").is_none());
}

#[test]
fn odd_extension_last_deletion_and_residual_size() {
    let input = json!({"kind":"p16","q":31381059609u64,"reference":9710});
    let out = evaluate(input);
    assert_eq!(out["field"], json!({"prime":3,"extension":22}));
    assert_eq!(out["max_m"], 23);
    assert_eq!(out["n"], 9711);
    let r = &out["reference"];
    assert_eq!((r["v"].as_u64(), r["a"].as_u64()), (Some(5601), Some(5)));
    assert_eq!(r["other_profiles_passed"], 9710);
    let price = |k: &str| {
        r[k].as_str()
            .unwrap()
            .parse::<num_bigint::BigInt>()
            .unwrap()
    };
    assert_eq!(
        price("product_price") - price("price"),
        num_bigint::BigInt::from(5601u64.pow(4))
    );
    let smaller = evaluate(json!({"kind":"p16","q":31381059609u64,"m":4}));
    assert_eq!(smaller["n"], 4202);
    assert_eq!(smaller["schedule"], out["schedule"]);
    assert_eq!(out["schedule"]["total_length"], 376454413);
}

#[test]
fn invalid_field_or_reference_produces_no_partial_report() {
    for (extra, why) in [
        (json!({"q":1073741825}), "prime power"),
        (json!({"q":1024}), "4 <= m"),
        (json!({"q":(1u64<<41)}), "2^40"),
        (json!({"m":5}), "4 <= m"),
        (json!({"reference":519}), "reference"),
        (json!({"m":null}), "invalid type"),
        (json!({"k":2}), "unknown field"),
    ] {
        let mut input = json!({"kind":"p16","q":1073741824});
        input
            .as_object_mut()
            .unwrap()
            .extend(extra.as_object().unwrap().clone());
        let out = lab(&["conflict", "-"], &input);
        let err = String::from_utf8_lossy(&out.stderr);
        assert!(
            !out.status.success() && out.stdout.is_empty() && err.contains(why),
            "{err}"
        );
    }
}
