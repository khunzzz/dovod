use super::*;
use std::{fs, path::Path};

/// Count inputs, not distinct programs. This is not a performance benchmark.
#[test]
fn replay_positive_inputs_with_and_without_composition() {
    let mut files = fs::read_dir(Path::new(A).parent().unwrap())
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|f| f.extension().is_some_and(|e| e == "json"))
        .collect::<Vec<_>>();
    files.sort();
    let mut direct = 0;
    let mut composed = 0;
    for file in &files {
        let f = file.to_str().unwrap();
        let scan = ok(invoke(
            &[
                "scan",
                f,
                "--targets",
                "returns",
                "--fixed",
                "all-params",
                "--no-solve",
                "--no-refine",
                "--format",
                "json",
            ],
            &[],
        ));
        let outputs = scan["programs"][0]["circuits"][0]["return_values"]
            .as_array()
            .unwrap();
        assert_eq!(outputs.len(), 1);
        let w = outputs[0].as_u64().unwrap().to_string();
        let mut args = vec!["proof", "create", f, "--witness", &w];
        let flat = invoke(&args, &[]);
        if flat.status.success() {
            let r = ok(invoke(
                &["proof", "verify", f, "-", "--witness", &w],
                &flat.stdout,
            ));
            assert_eq!(r["status"], "verified");
            direct += 1;
        } else {
            reject(flat, "no certificate");
        }
        args.push("--compose");
        let chain = invoke(&args, &[]);
        assert!(
            chain.status.success(),
            "{}: {}",
            f,
            String::from_utf8_lossy(&chain.stderr)
        );
        let r = ok(invoke(
            &["proof", "verify", f, "-", "--witness", &w, "--compose"],
            &chain.stdout,
        ));
        assert_eq!(r["status"], "verified");
        let attached = ok(invoke(
            &[
                "scan",
                f,
                "--no-solve",
                "--no-refine",
                "--format",
                "json",
                "--targets",
                "returns",
                "--positive-proof",
                &w,
            ],
            &[],
        ));
        assert_eq!(
            attached["positive_proof"],
            serde_json::from_slice::<Value>(&chain.stdout).unwrap()
        );
        assert_eq!(attached["programs"], scan["programs"]);
        composed += 1;
    }
    assert_eq!((files.len(), direct, composed), (72, 33, 72));
}

#[test]
fn replay_limits_and_noncanonical_coefficients_fail_closed() {
    let mut proof = create(A, &[]);
    proof["steps"][0]["h"][0][0] = json!("01");
    reject(verify(A, &proof, &[]), "canonical decimal");
    reject(
        invoke(
            &["proof", "verify", A, "-", "--witness", "3"],
            &vec![b' '; (1 << 20) + 1],
        ),
        "input exceeds",
    );
    for degree in ["0", "5"] {
        reject(
            invoke(
                &["proof", "create", A, "--witness", "3", "--degree", degree],
                &[],
            ),
            "invalid value",
        );
    }
    let p = create(A, &["--profile", "0:0,0,0,0", "--profile", "2:1,1,1,1"]);
    let r = ok(verify(
        A,
        &p,
        &["--profile", "0:0,0,0,0", "--profile", "2:1,1,1,1"],
    ));
    assert_eq!(r["costs"], json!([[2, 0, 2]]));
}
