//! Identify the exact code and inputs that produced a runtime record.
//!
//! Values are fixed at build time (see `build.rs`), so a record names the binary that made it,
//! not whatever checkout it happens to run in. Unknown values are recorded as null.

use crate::json::Json;
use crate::sha256::hex_digest;

/// Build inputs compiled into the binary, hashed at runtime.
pub const HASHED_INPUTS: [(&str, &[u8]); 3] = [
    ("Cargo.toml", include_bytes!("../Cargo.toml")),
    ("Cargo.lock", include_bytes!("../Cargo.lock")),
    (
        "rust-toolchain.toml",
        include_bytes!("../rust-toolchain.toml"),
    ),
];

fn non_empty(value: &str) -> Json {
    if value.is_empty() {
        Json::Null
    } else {
        Json::str(value)
    }
}

#[must_use]
pub fn provenance() -> Json {
    let dirty = match env!("BP_BUILD_DIRTY") {
        "true" => Json::Bool(true),
        "false" => Json::Bool(false),
        _ => Json::Null,
    };
    Json::object([
        ("commit", non_empty(env!("BP_BUILD_COMMIT"))),
        ("dirty_at_build", dirty),
        ("rustc", non_empty(env!("BP_BUILD_RUSTC"))),
        ("target", non_empty(env!("BP_BUILD_TARGET"))),
        ("package_version", Json::str(env!("CARGO_PKG_VERSION"))),
        (
            "inputs_sha256",
            Json::object(HASHED_INPUTS.map(|(name, bytes)| (name, Json::str(hex_digest(bytes))))),
        ),
    ])
}

#[cfg(test)]
mod tests {
    use super::provenance;

    #[test]
    fn records_build_identity() {
        let record = provenance();
        let inputs = record.get("inputs_sha256").unwrap();
        for name in ["Cargo.toml", "Cargo.lock", "rust-toolchain.toml"] {
            assert_eq!(inputs.get(name).unwrap().as_str().unwrap().len(), 64);
        }
        assert!(
            record
                .get("rustc")
                .unwrap()
                .as_str()
                .unwrap()
                .starts_with("rustc ")
        );
    }
}
