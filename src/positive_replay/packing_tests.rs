use super::*;
#[test]
fn no_answers_in_catalog() {
    let rows: Vec<serde_json::Value> = serde_json::from_str(CATALOG).unwrap();
    assert_eq!(rows.len(), 24);
    for r in rows {
        assert_eq!(r.as_object().unwrap().len(), 3);
        assert!(r.get("coefficients").is_none() && r.get("trace").is_none());
    }
}
#[test]
fn carries_are_not_proofs() {
    let mut r = catalog()
        .unwrap()
        .into_iter()
        .find(|q| q.id == "twice_11_fold")
        .unwrap();
    r.id.clear();
    r.sha.clear();
    let a = make_entry(r, 133).unwrap();
    assert_eq!(a.coefficients[0][1], [0, 1, 22, 0, 1]);
    assert!(verify(&a).is_err());
}
#[test]
fn names_are_not_inputs() {
    for mut r in catalog().unwrap() {
        r.id.clear();
        r.sha.clear();
        let a = make_entry(r, 256).unwrap();
        assert!(verify(&a).is_ok());
    }
}
#[test]
fn record_bases() {
    let records = catalog().unwrap();
    for r in records {
        let mut bits = String::new();
        for b in 2..=256 {
            let result = make_entry(r.clone(), b).and_then(|x| verify(&x));
            bits.push(if result.is_ok() { '1' } else { '0' });
        }
        assert!(bits.ends_with('1'));
        println!("R21,{},{}", r.id, bits);
    }
}
