use super::*;

fn archive(path: &str) -> Value {
    let path = format!("research_lab/RND-041-045/{path}");
    serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap()
}
fn observe(input: Value) -> Value {
    report(lab(&["observe", "-"], &input))
}

#[test]
fn degree_certificates_match_archive_and_reject_edits() {
    let cases = archive("RND-045/certificates.json");
    for doc in cases.as_array().unwrap() {
        let input = json!({"kind":"power","prime":doc[0],"exponent":doc[1]});
        let result = observe(input.clone());
        assert_eq!(result["certificate"], doc[2]);
        let mut invalid = input;
        invalid["certificate"] = doc[2].clone();
        invalid["certificate"][0][1] = json!(1);
        let err = lab(&["observe", "-"], &invalid);
        assert!(!err.status.success() && err.stdout.is_empty());
    }
    for row in archive("RND-044/results.json")["rows"].as_array().unwrap() {
        let p = row["p"].as_u64().unwrap();
        let k = row["k"].as_u64().unwrap();
        let values = (0..p)
            .map(|x| (0..k).fold(1, |v, _| v * x % p))
            .collect::<Vec<_>>();
        let result = observe(json!({"kind":"shear","prime":p,"values":values}));
        assert_eq!(result["degrees"], row["degrees"]);
        assert_eq!(result["dimensions"], row["dimensions"]);
    }
    assert_eq!(
        observe(json!({"kind":"shear","prime":5,"values":[0,0,0,0,0]}))["degrees"],
        json!([0, 1, 2, 3, 4])
    );
}
#[test]
fn joint_observations_follow_the_archive() {
    let rows = archive("RND-041/results.json");
    let supports = archive("RND-041/support.json");
    for (a, b) in rows["rows"]
        .as_array()
        .unwrap()
        .iter()
        .zip(supports["rows"].as_array().unwrap())
    {
        assert_eq!(a["key"], b["pair"]);
        let x = observe(json!({"kind":"fold","key":a["key"]}));
        assert_eq!(x["table_sha"], a["table_sha"]);
        assert_eq!(x["masks"], b["masks"]);
    }
}
#[test]
fn all_two_bit_relations_including_partial_ones() {
    let mut hist = [0; 3];
    let mut only_sum = Vec::new();
    let mut partial = 0;
    for code in 0..256 {
        let layers: Vec<Vec<_>> = (0..2)
            .map(|x| {
                (0..4)
                    .filter(|i| code & (1 << (4 * x + i)) != 0)
                    .map(|i| [i / 2, i % 2])
                    .collect()
            })
            .collect();
        let value = observe(json!({"kind":"linear","prime":2,"width":2,"layers":layers}));
        hist[value["basis"].as_array().unwrap().len()] += 1;
        if value["basis"] == json!([[1, 1]]) {
            only_sum.push(code);
        }
        if value["partial"] == true {
            partial += 1;
        }
    }
    let doc = archive("RND-042/results.json");
    assert_eq!(doc["only_sum"], json!(only_sum));
    assert_eq!(doc["missing_layer"], partial);
    for (d, v) in hist.iter().enumerate() {
        assert_eq!(doc["dimension"][d.to_string()], *v);
    }
    assert_eq!(
        observe(json!({"kind":"linear","prime":5,"width":2,"layers":[[[1,0],[3,1]]]}))["basis"],
        json!([[2, 1]])
    );
}
#[test]
fn composition_respects_shared_arguments_and_order() {
    for case in archive("RND-043/results.json")["trials"]
        .as_array()
        .unwrap()
    {
        let out = observe(json!({"kind":"chain","prime":case["p"],"steps":case["steps"]}));
        for key in ["summary", "reverse", "shared_split"] {
            assert_eq!(out[key], case[key]);
        }
    }
    for invalid in [
        json!({"kind":"chain","prime":4,"steps":[[1,1,1]]}),
        json!({"kind":"linear","prime":2,"width":1,"layers":[[[1,0]]]}),
        json!({"kind":"shear","prime":3,"values":[1,2]}),
    ] {
        let e = lab(&["observe", "-"], &invalid);
        assert!(!e.status.success() && e.stdout.is_empty());
    }
}
#[test]
fn explicit_null_is_not_a_request_to_generate_a_certificate() {
    let out = lab(
        &["observe", "-"],
        &json!({"kind":"power","prime":5,"exponent":2,"certificate":null}),
    );
    assert!(!out.status.success() && out.stdout.is_empty());
}
