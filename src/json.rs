//! Minimal JSON value for evidence records: ordered objects, explicit nulls, finite numbers only.

use std::fmt::{self, Write as _};

#[derive(Debug, Clone, PartialEq)]
pub enum Json {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(String),
    Array(Vec<Json>),
    Object(Vec<(String, Json)>),
}

/// A non-finite float cannot be represented in JSON; it is an error, never written as null.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NonFiniteNumber {
    pub path: String,
}

impl fmt::Display for NonFiniteNumber {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "non-finite number at {}", self.path)
    }
}

impl std::error::Error for NonFiniteNumber {}

impl Json {
    #[must_use]
    pub fn object<K: Into<String>>(entries: impl IntoIterator<Item = (K, Json)>) -> Self {
        Self::Object(entries.into_iter().map(|(k, v)| (k.into(), v)).collect())
    }

    #[must_use]
    pub fn str(value: impl Into<String>) -> Self {
        Self::Str(value.into())
    }

    #[must_use]
    pub fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Self::Object(entries) => entries.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    #[must_use]
    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Self::Float(v) => Some(*v),
            Self::Int(v) => Some(*v as f64),
            _ => None,
        }
    }

    #[must_use]
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Self::Str(s) => Some(s),
            _ => None,
        }
    }

    /// Pretty-printed with two-space indentation and a trailing newline.
    pub fn to_pretty(&self) -> Result<String, NonFiniteNumber> {
        let mut out = String::new();
        self.write(&mut out, 0, "$")?;
        out.push('\n');
        Ok(out)
    }

    fn write(&self, out: &mut String, indent: usize, path: &str) -> Result<(), NonFiniteNumber> {
        match self {
            Self::Null => out.push_str("null"),
            Self::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            Self::Int(v) => {
                let _ = write!(out, "{v}");
            }
            Self::Float(v) => {
                if !v.is_finite() {
                    return Err(NonFiniteNumber {
                        path: path.to_owned(),
                    });
                }
                // Debug keeps a decimal point or exponent, so the value stays a float on reread.
                let _ = write!(out, "{v:?}");
            }
            Self::Str(s) => write_string(out, s),
            Self::Array(items) => {
                if items.is_empty() {
                    out.push_str("[]");
                    return Ok(());
                }
                out.push('[');
                for (index, item) in items.iter().enumerate() {
                    out.push_str(if index == 0 { "\n" } else { ",\n" });
                    push_indent(out, indent + 1);
                    item.write(out, indent + 1, &format!("{path}[{index}]"))?;
                }
                out.push('\n');
                push_indent(out, indent);
                out.push(']');
            }
            Self::Object(entries) => {
                if entries.is_empty() {
                    out.push_str("{}");
                    return Ok(());
                }
                out.push('{');
                for (index, (key, value)) in entries.iter().enumerate() {
                    out.push_str(if index == 0 { "\n" } else { ",\n" });
                    push_indent(out, indent + 1);
                    write_string(out, key);
                    out.push_str(": ");
                    value.write(out, indent + 1, &format!("{path}.{key}"))?;
                }
                out.push('\n');
                push_indent(out, indent);
                out.push('}');
            }
        }
        Ok(())
    }
}

fn push_indent(out: &mut String, level: usize) {
    for _ in 0..level {
        out.push_str("  ");
    }
}

fn write_string(out: &mut String, s: &str) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if u32::from(c) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", u32::from(c));
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

#[cfg(test)]
mod tests {
    use super::Json;

    #[test]
    fn pretty_output() {
        let value = Json::object([
            ("a", Json::Int(1)),
            ("b", Json::Float(2.0)),
            ("c", Json::Array(vec![Json::Null, Json::Bool(true)])),
            ("d", Json::str("q\"\\\n\u{1}")),
            ("e", Json::Object(vec![])),
        ]);
        assert_eq!(
            value.to_pretty().unwrap(),
            "{\n  \"a\": 1,\n  \"b\": 2.0,\n  \"c\": [\n    null,\n    true\n  ],\n  \
             \"d\": \"q\\\"\\\\\\n\\u0001\",\n  \"e\": {}\n}\n"
        );
    }

    #[test]
    fn non_finite_is_an_error() {
        let value = Json::object([("x", Json::Array(vec![Json::Float(f64::NAN)]))]);
        assert_eq!(value.to_pretty().unwrap_err().path, "$.x[0]");
    }
}
