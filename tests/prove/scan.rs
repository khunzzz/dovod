use super::*;
use std::process::Command;

fn scan(file: &str, fixed: &str, extra: &[&str]) -> Value {
    let output = Command::new(super::super::BIN)
        .args([
            "scan",
            file,
            "--format",
            "json",
            "--fixed",
            fixed,
            "--no-solve",
            "--targets",
            "returns",
        ])
        .args(extra)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    serde_json::from_slice(&output.stdout).unwrap()
}

const LOCAL: &[&str] = &["--local-proofs"];
const CHECK: &[&str] = &["--local", "--from-scan", "--witness", "1"];

#[test]
fn scan_local_joint_replays_only_the_selected_output() {
    let file = "examples/certificates/joint_call.json";
    let old = scan(file, "all-params", &[]);
    assert_eq!(old["schema_version"], 3);
    assert!(old.get("local_proofs").is_none());
    assert_eq!(old["summary"]["unknown"], 3);
    let mut report = scan(file, "all-params", LOCAL);
    assert_eq!(report["schema_version"], 10);
    assert_eq!(report["summary"]["verified"], 1);
    assert_eq!(report["summary"]["unknown"], 2);
    let root = &report["programs"][0]["circuits"][0];
    assert_eq!(root["variables"]["outputs"]["status"], "deterministic");
    assert_eq!(root["classification"], "indeterminate");
    assert_eq!(root["targets"][0]["decided_by"], "local_proof");
    assert!(root["targets"][0].get("certificate").is_none());
    assert!(replay(file, &report, CHECK));
    assert!(!replay(
        file,
        &report,
        &[CHECK, &["--circuit", "1"]].concat()
    ));
    assert!(!replay(
        file,
        &report,
        &[CHECK, &["--fixed", "public"]].concat()
    ));
    let public = scan(file, "public", LOCAL);
    assert_eq!(public["summary"]["verified"], 0);
    assert_eq!(public["local_proofs"]["outputs"], json!([]));
    report["summary"] = json!({"verified": 99});
    report["programs"] = json!([]);
    assert!(replay(file, &report, CHECK));
    for (path, value) in [
        ("/schema_version", json!(8)),
        ("/local_proofs/artifact_sha256", json!("0")),
        ("/local_proofs/outputs/0/local_ref/end", json!(0)),
        ("/local_proofs/nodes/0/2/0/joint/0/1", json!("2")),
        ("/local_proofs/outputs/0/witness", json!(2)),
    ] {
        let mut bad = report.clone();
        *bad.pointer_mut(path).unwrap() = value;
        assert!(!replay(file, &bad, CHECK), "{path}");
    }
    let item = report["local_proofs"]["outputs"][0].clone();
    report["local_proofs"]["outputs"]
        .as_array_mut()
        .unwrap()
        .push(item);
    assert!(!replay(file, &report, CHECK));
}

#[test]
fn public_root_and_all_parameter_lemma_have_separate_steps() {
    let mut parent = circuit(vec![call(1, 0, &[1, 2])], &[1, 2]);
    parent.public_parameters = PublicInputs(std::mem::take(&mut parent.private_parameters));
    let child = circuit(vec![add(0, 1), add(1, 2)], &[1, 2]);
    with_input(artifact(vec![parent, child]), |file| {
        let mut r = scan(file, "public", LOCAL);
        assert_eq!(r["summary"]["verified"], 2);
        assert_eq!(r["summary"]["unknown"], 2);
        let proofs = &r["local_proofs"];
        assert_eq!(proofs["public_roots"].as_array().unwrap().len(), 1);
        assert_eq!(proofs["nodes"].as_array().unwrap().len(), 1);
        assert_eq!(proofs["outputs"].as_array().unwrap().len(), 2);
        for w in ["1", "2"] {
            let args = [
                "--local",
                "--from-scan",
                "--fixed",
                "public",
                "--witness",
                w,
            ];
            assert!(replay(file, &r, &args));
            assert!(!replay(
                file,
                &r,
                &[&args[..], &["--circuit", "1"]].concat()
            ));
        }
        let args = [CHECK, &["--fixed", "public"]].concat();
        let mut missing = r.clone();
        missing["local_proofs"]["nodes"] = json!([]);
        assert!(!replay(file, &missing, &args));
        r["local_proofs"]["public_roots"] = json!([]);
        assert!(!replay(file, &r, &args));
    });
}

#[test]
fn scan_binds_program_and_input_bytes() {
    let mut function = artifact(vec![circuit(vec![add(0, 1)], &[1])]);
    function["name"] = json!("a");
    let mut other = function.clone();
    other["name"] = json!("b");
    let contract = json!({"name":"Both","functions":[function,other]});
    with_input(contract.clone(), |file| {
        let r = scan(file, "all-params", LOCAL);
        assert_eq!(r["local_proofs"]["outputs"].as_array().unwrap().len(), 2);
        let args = [CHECK, &["--program", "1"]].concat();
        assert!(replay(file, &r, &args));
        let mut changed = contract;
        changed["name"] = json!("Renamed");
        with_input(changed, |f| assert!(!replay(f, &r, &args)));
        let mut bad = r.clone();
        bad["local_proofs"]["nodes"][1][0] = json!(0);
        assert!(!replay(file, &bad, &args));
    });
}

#[test]
fn local_scan_requires_static_json_with_returns() {
    for flags in [
        &["--no-solve"][..],
        &["--format", "json"],
        &["--format", "json", "--no-solve", "--summary-only"],
        &[
            "--format",
            "json",
            "--no-solve",
            "--targets",
            "intermediates",
        ],
        &["--format", "json", "--no-solve", "--quadratic-proof"],
    ] {
        let r = Command::new(super::super::BIN)
            .args([
                "scan",
                "examples/certificates/identity_store.json",
                "--local-proofs",
            ])
            .args(flags)
            .output()
            .unwrap();
        assert!(!r.status.success() && r.stdout.is_empty(), "{flags:?}");
    }
}

#[test]
fn public_memory_certificate_does_not_cover_intermediate_targets() {
    let file = "examples/certificates/identity_store.json";
    let out = Command::new(super::super::BIN)
        .args([
            "scan",
            file,
            "--no-solve",
            "--format",
            "json",
            "--fixed",
            "public",
            "--targets",
            "all",
            "--local-proofs",
        ])
        .output()
        .unwrap();
    assert!(out.status.success());
    let r: Value = serde_json::from_slice(&out.stdout).unwrap();
    let targets = r["programs"][0]["circuits"][0]["targets"]
        .as_array()
        .unwrap();
    assert!(targets.iter().any(|t| t["category"] == "intermediate"));
    assert!(
        targets
            .iter()
            .all(|t| t["decided_by"] != "local_proof" || t["category"] == "output")
    );
    assert!(replay(
        file,
        &r,
        &[
            "--local",
            "--from-scan",
            "--fixed",
            "public",
            "--witness",
            "2"
        ]
    ));
    assert!(!replay(
        file,
        &r,
        &["--local", "--from-scan", "--witness", "2"]
    ));
}

#[test]
fn no_returns_supply_no_scan_evidence() {
    with_input(artifact(vec![circuit(vec![add(0, 1)], &[])]), |file| {
        let r = scan(file, "all-params", LOCAL);
        assert_eq!(r["summary"]["targets"], 0);
        assert_eq!(r["local_proofs"]["outputs"], json!([]));
        assert!(!replay(file, &r, CHECK));
    });
}
