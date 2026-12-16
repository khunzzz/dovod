//! Architectural regression: only the two adapters may name the solver crates.
use std::{fs, path::Path};

fn visit(dir: &Path, violations: &mut Vec<String>) {
    for entry in fs::read_dir(dir).unwrap() {
        let path = entry.unwrap().path();
        if path.is_dir() {
            visit(&path, violations);
        } else if path.extension().is_some_and(|x| x == "rs") {
            let source = fs::read_to_string(&path).unwrap();
            if path.starts_with("src/translate") || path == Path::new("src/translate.rs") {
                for line in source.lines() {
                    let code = line.split("//").next().unwrap();
                    if code.to_ascii_lowercase().contains("picus") {
                        violations.push(format!(
                            "{} has solver-specific naming: {code}",
                            path.display()
                        ));
                    }
                }
            }
            for (dependency, adapter) in [
                ("picus_smt", "src/backend/picus.rs"),
                ("cvc5_ff", "src/backend/cvc5_window.rs"),
            ] {
                if path != Path::new(adapter)
                    && source
                        .split(|c: char| !c.is_alphanumeric() && c != '_')
                        .any(|word| word == dependency)
                {
                    violations.push(format!("{} imports {dependency}", path.display()));
                }
            }
        }
    }
}

#[test]
fn solver_dependencies_are_private_to_adapters() {
    let mut violations = vec![];
    visit(Path::new("src"), &mut violations);
    violations.sort();
    assert!(violations.is_empty(), "{}", violations.join("\n"));
}
