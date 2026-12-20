use super::*;
use acir::circuit::opcodes::{BlockId, BlockType, MemOp};
use sha2::{Digest, Sha256};

fn init(block: u32, cells: &[u32]) -> Opcode<F> {
    Opcode::MemoryInit {
        block_id: BlockId::new(block),
        init: cells.iter().copied().map(W).collect(),
        block_type: BlockType::Memory,
    }
}

fn write(block: u32, index: u32, value: u32) -> Opcode<F> {
    Opcode::MemoryOp {
        block_id: BlockId::new(block),
        op: MemOp::write_to_mem_index(W(index), W(value)),
    }
}

fn read(block: u32, index: u32, value: u32) -> Opcode<F> {
    Opcode::MemoryOp {
        block_id: BlockId::new(block),
        op: MemOp::read_at_mem_index(W(index), W(value)),
    }
}

fn constant(w: u32, value: u32) -> Opcode<F> {
    let mut e = Expression {
        q_c: -F::from(value),
        ..Default::default()
    };
    e.push_addition_term(F::one(), W(w));
    Opcode::AssertZero(e)
}

// Test both synthesis and a hand-written proof bound to the exact input,
// so a rejection cannot be explained by a stale hash or failed search.
fn check(ops: Vec<Opcode<F>>, steps: Value, valid: bool) {
    with_input(artifact(vec![circuit(ops, &[9])]), |file| {
        let args = ["--local", "--witness", "9"];
        let result = std::process::Command::new(super::super::BIN)
            .args(["proof", "create", file])
            .args(args)
            .output()
            .unwrap();
        assert_eq!(result.status.success(), valid, "{steps} {result:?}");
        let hash =
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
        let proof = json!({"schema":"dovod-local-bn254-v4","artifact_sha256":format!("{hash:064x}"),
            "program":0,"circuit":0,"fixed":"all-params","witness":9,"steps":steps});
        assert_eq!(replay(file, &proof, &args), valid, "{proof}");
        if valid {
            let actual: Value = serde_json::from_slice(&result.stdout).unwrap();
            assert!(replay(file, &actual, &args));
        }
    });
}

#[test]
fn memory_follows_acir_versions_even_when_proof_order_differs() {
    // The value of cell 1 is proved after the read instruction. The verifier
    // must use the write preceding the read, never the later write of free w7.
    // 33² address assignments exceed the optional table bound.
    let mut cells = [0; 33];
    cells[1] = 3;
    let mut c = circuit(
        vec![
            init(2, &cells),
            write(2, 1, 0),
            read(2, 2, 9),
            write(2, 1, 7),
            add(0, 3),
        ],
        &[9],
    );
    c.private_parameters.extend([W(1), W(2)]);
    with_input(artifact(vec![c]), |file| {
        let r = prove(file, &["--shared", "-vvvv"]);
        assert!(r.status.success(), "{r:?}");
        let mut report: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert!(String::from_utf8_lossy(&r.stderr).contains("[memory]"));
        let args = ["--witness", "9", "--local", "--from-prove"];
        assert!(replay(file, &report, &args));
        assert_eq!(report["nodes"][0][2], json!([[4], [0], [1], [2]]));
        // Substitute a future write, a duplicate, or a read before its state.
        for steps in [
            json!([[4], [0], [3], [2]]),
            json!([[4], [0], [0], [2]]),
            json!([[4], [0], [2], [1]]),
        ] {
            report["nodes"][0][2] = steps;
            assert!(!replay(file, &report, &args));
        }
    });
}

#[test]
fn memory_read_over_write_can_ignore_free_cells_and_indices() {
    check(
        vec![init(3, &[1, 2]), write(3, 4, 0), read(3, 4, 9)],
        json!([[2]]),
        true,
    );
    check(
        vec![init(3, &[1, 2]), write(3, 4, 0), read(3, 5, 9)],
        json!([[2]]),
        false,
    );
    check(
        vec![
            init(3, &[1, 2]),
            write(3, 4, 0),
            write(3, 5, 1),
            read(3, 4, 9),
        ],
        json!([[3]]),
        false,
    );
    check(
        vec![
            init(3, &[1, 2]),
            write(3, 4, 0),
            write(3, 4, 1),
            read(3, 4, 9),
        ],
        json!([[3]]),
        false,
    );
    check(vec![init(3, &[0, 0]), read(3, 4, 9)], json!([[1]]), true);
    check(
        vec![init(3, &[0, 0]), write(3, 5, 1), read(3, 4, 9)],
        json!([[0], [2]]),
        false,
    );
    // All cells are determined, but a free index can still select two
    // different values. In particular w0 and w0+1 need not coincide.
    check(
        vec![add(0, 1), init(3, &[0, 1]), read(3, 4, 9)],
        json!([[0], [1], [2]]),
        false,
    );
}

#[test]
fn memory_constants_must_exclude_every_possible_intervening_alias() {
    for (index, valid) in [
        (constant(5, 1), true),
        (constant(5, 0), false),
        (add(0, 5), false),
    ] {
        check(
            vec![
                init(1, &[3, 7]),
                write(1, 5, 8),
                read(1, 4, 9),
                constant(4, 0),
                index,
                add(0, 3),
            ],
            json!([[5], [2]]),
            valid,
        );
    }
    // A write at a known literal can establish a slot after a dynamic write.
    check(
        vec![
            init(1, &[3, 7]),
            write(1, 2, 8),
            write(1, 4, 0),
            read(1, 5, 9),
            constant(4, 1),
            constant(5, 1),
        ],
        json!([[3]]),
        true,
    );
    // A matching write on another block must never establish this read.
    check(
        vec![
            init(1, &[1, 2]),
            init(2, &[1, 2]),
            write(1, 3, 0),
            read(2, 3, 9),
        ],
        json!([[3]]),
        false,
    );
}

#[test]
fn malformed_memory_cannot_supply_a_local_proof() {
    check(vec![read(1, 0, 9)], json!([[0]]), false);
    check(vec![init(1, &[]), read(1, 0, 9)], json!([[0], [1]]), false);
    check(
        vec![init(1, &[0]), init(1, &[0]), read(1, 0, 9)],
        json!([[0], [1], [2]]),
        false,
    );
    check(
        vec![init(1, &[0]), constant(1, 1), read(1, 1, 9)],
        json!([[0], [1], [2]]),
        false,
    );
}

#[test]
fn memory_composes_through_checked_calls_and_preserves_input_mode() {
    let child = circuit(vec![init(3, &[0, 0]), read(3, 0, 1)], &[1]);
    with_input(
        artifact(vec![circuit(vec![call(1, 0, &[9])], &[9]), child]),
        |file| {
            let r = prove(file, &["--shared"]);
            let report: Value = serde_json::from_slice(&r.stdout).unwrap();
            assert_eq!(
                report["outputs"][0]["local_ref"]["schema"],
                "dovod-local-bn254-v4"
            );
            assert!(replay(
                file,
                &report,
                &["--witness", "9", "--local", "--from-prove"]
            ));
            assert!(!replay(
                file,
                &report,
                &[
                    "--witness",
                    "9",
                    "--local",
                    "--from-prove",
                    "--fixed",
                    "public"
                ]
            ));
        },
    );
}

#[test]
fn address_table_proves_identity_store_without_determining_its_index() {
    // For [0,1], storing i at i leaves both cells untouched. Storing
    // literal 1 instead permits either 0 or 1 to be read from slot 0.
    for (payload, valid) in [(3, true), (2, false)] {
        check(
            vec![
                constant(1, 0),
                constant(2, 1),
                init(1, &[1, 2]),
                write(1, 3, payload),
                read(1, 0, 9),
            ],
            json!([[4]]),
            valid,
        );
    }
    // A determined payload is not enough if a free index can still
    // select a different determined witness.
    check(
        vec![
            constant(1, 0),
            constant(2, 1),
            init(1, &[1, 2]),
            read(1, 3, 9),
        ],
        json!([[0], [1], [2], [3]]),
        false,
    );
}
