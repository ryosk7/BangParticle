//! Embed the code identity of the build so runtime evidence names the exact binary inputs.

use std::process::Command;

fn output(program: &str, args: &[&str]) -> Option<String> {
    let out = Command::new(program).args(args).output().ok()?;
    if !out.status.success() {
        return None;
    }
    String::from_utf8(out.stdout)
        .ok()
        .map(|s| s.trim().to_owned())
}

fn main() {
    // Re-run when tracked inputs or the git index/HEAD change, so commit and dirty stay current.
    for path in [
        "build.rs",
        "Cargo.toml",
        "Cargo.lock",
        "rust-toolchain.toml",
        "src",
        "tests",
        "tools",
        "proofs/BangParticle",
        "proofs/lakefile.toml",
        ".github",
        "AGENTS.md",
        ".git/HEAD",
        ".git/index",
    ] {
        println!("cargo:rerun-if-changed={path}");
    }
    let commit = output("git", &["rev-parse", "HEAD"]).unwrap_or_default();
    let dirty = match output("git", &["status", "--porcelain"]) {
        Some(status) if status.is_empty() => "false",
        Some(_) => "true",
        None => "",
    };
    let rustc = std::env::var("RUSTC").unwrap_or_else(|_| "rustc".to_owned());
    let rustc_version = output(&rustc, &["-V"]).unwrap_or_default();
    let target = std::env::var("TARGET").unwrap_or_default();
    println!("cargo:rustc-env=BP_BUILD_COMMIT={commit}");
    println!("cargo:rustc-env=BP_BUILD_DIRTY={dirty}");
    println!("cargo:rustc-env=BP_BUILD_RUSTC={rustc_version}");
    println!("cargo:rustc-env=BP_BUILD_TARGET={target}");
}
