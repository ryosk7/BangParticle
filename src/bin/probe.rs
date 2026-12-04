//! Usage: probe [--samples N] [--interval SECONDS] [--require-gpu] [--out PATH]
//! See `bangparticle::probe` for what is recorded.

use bangparticle::probe;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let code = probe::main_with(&args, |samples, interval| {
        probe::collect(
            samples,
            interval,
            &mut probe::run_command,
            &probe::read_file,
        )
    });
    std::process::exit(code);
}
