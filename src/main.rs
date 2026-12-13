fn main() {
    if let Err(report) = noir_determinism::run() {
        eprintln!("{report:#}");
        std::process::exit(1);
    }
}
