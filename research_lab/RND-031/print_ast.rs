//! Print a single monomorphized AST from deterministic bytes. Never execute it.
#![forbid(unsafe_code)]
use arbitrary::Unstructured;
use noir_ast_fuzzer::{
    Config, DisplayAstAsNoir, DisplayAstAsNoirComptime, arb_program, arb_program_comptime,
};
use std::io::{self, Read};
use std::process::ExitCode;

const SIZE: usize = 1 << 20;

fn render() -> Result<(), &'static str> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [mode] = args.as_slice() else {
        return Err("expected one argument: normal or comptime");
    };
    if !matches!(mode.as_str(), "normal" | "comptime") {
        return Err("unknown print mode");
    }
    let mut data = Vec::with_capacity(SIZE + 1);
    io::stdin()
        .lock()
        .take((SIZE + 1) as u64)
        .read_to_end(&mut data)
        .map_err(|_| "input read")?;
    if data.len() != SIZE {
        return Err("expected exactly 1048576 bytes");
    }
    let mut source = Unstructured::new(&data);
    if mode == "normal" {
        let ast = arb_program(&mut source, Config::default()).map_err(|_| "normal generation")?;
        println!("{}", DisplayAstAsNoir(&ast));
    } else {
        let config = Config {
            max_globals: 0,
            ..Default::default()
        };
        let ast = arb_program_comptime(&mut source, config).map_err(|_| "comptime generation")?;
        println!("{}", DisplayAstAsNoirComptime(&ast));
    }
    Ok(())
}

fn main() -> ExitCode {
    match render() {
        Ok(()) => ExitCode::SUCCESS,
        Err(reason) => {
            eprintln!("{reason}");
            ExitCode::from(2)
        }
    }
}
