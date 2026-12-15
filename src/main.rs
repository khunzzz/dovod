fn main() {
    if let Err(report) = dovod::run() {
        eprintln!("{report:#}");
        std::process::exit(1);
    }
}
