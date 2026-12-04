//! Record measured hardware and operating conditions of the execution host (M1, #3).
//!
//! Read-only and unprivileged: runs only query commands (nvidia-smi) and reads /proc, /sys and
//! /etc files, no network, no root, no GPU workload. Anything that cannot be read is recorded
//! as unavailable with the reason, never guessed or silently dropped. Values are measured on
//! the host that runs it; the JSON is diagnostic evidence, not trusted attestation.

use std::collections::BTreeMap;
use std::fmt;
use std::io::{self, Read as _};
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use crate::hardware::{HardwareSpec, OLARES_ONE_NOMINAL};
use crate::json::Json;
use crate::provenance::provenance;
use crate::stats;

/// 3: Rust port; environment is `provenance::provenance` (build identity).
pub const SCHEMA: i64 = 3;
pub const MIB: f64 = (1u64 << 20) as f64;
pub const COMMAND_TIMEOUT: Duration = Duration::from_secs(30);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Text,
    Number,
}

/// (query field, exact csv header nvidia-smi prints for it, kind). The header carries the
/// unit, so checking it verifies units instead of assuming them; a renamed field or unit fails.
pub type Column = (&'static str, &'static str, Kind);

pub const STATIC: [Column; 14] = [
    ("name", "name", Kind::Text),
    ("uuid", "uuid", Kind::Text),
    ("pci.bus_id", "pci.bus_id", Kind::Text),
    ("driver_version", "driver_version", Kind::Text),
    ("vbios_version", "vbios_version", Kind::Text),
    ("memory.total", "memory.total [MiB]", Kind::Number),
    ("memory.used", "memory.used [MiB]", Kind::Number),
    ("memory.free", "memory.free [MiB]", Kind::Number),
    (
        "power.default_limit",
        "power.default_limit [W]",
        Kind::Number,
    ),
    ("power.max_limit", "power.max_limit [W]", Kind::Number),
    ("clocks.max.sm", "clocks.max.sm [MHz]", Kind::Number),
    ("clocks.max.memory", "clocks.max.memory [MHz]", Kind::Number),
    ("compute_mode", "compute_mode", Kind::Text),
    ("persistence_mode", "persistence_mode", Kind::Text),
];
pub const SAMPLE: [Column; 8] = [
    ("temperature.gpu", "temperature.gpu", Kind::Number), // degrees C; nvidia-smi prints no unit
    ("power.draw", "power.draw [W]", Kind::Number),
    ("clocks.sm", "clocks.current.sm [MHz]", Kind::Number),
    ("clocks.mem", "clocks.current.memory [MHz]", Kind::Number),
    ("utilization.gpu", "utilization.gpu [%]", Kind::Number),
    ("memory.used", "memory.used [MiB]", Kind::Number),
    ("pstate", "pstate", Kind::Text),
    (
        "clocks_event_reasons.active",
        "clocks_event_reasons.active",
        Kind::Text,
    ),
];
pub const APPS: [Column; 2] = [
    ("pid", "pid", Kind::Number),
    ("used_memory", "used_gpu_memory [MiB]", Kind::Number),
];
pub const TOOLCHAIN: [&str; 4] = ["nvidia-smi", "nvcc", "vulkaninfo", "ffmpeg"];
pub const RAPL: &str = "/sys/class/powercap/intel-rapl:0/energy_uj";
pub const NOT_AVAILABLE: [&str; 4] = ["[N/A]", "N/A", "[Not Supported]", ""];

/// A query command failed or produced output that cannot be parsed unambiguously.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProbeError(pub String);

impl fmt::Display for ProbeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for ProbeError {}

fn err<T>(message: impl Into<String>) -> Result<T, ProbeError> {
    Err(ProbeError(message.into()))
}

#[derive(Debug, Clone, PartialEq)]
pub enum Cell {
    Text(String),
    Number(f64),
    Missing,
}

impl Cell {
    #[must_use]
    pub fn number(&self) -> Option<f64> {
        match self {
            Self::Number(v) => Some(*v),
            _ => None,
        }
    }

    fn to_json(&self) -> Json {
        match self {
            Self::Text(s) => Json::str(s.clone()),
            Self::Number(v) => Json::Float(*v),
            Self::Missing => Json::Null,
        }
    }
}

pub type Row = BTreeMap<&'static str, Cell>;

fn row_json(row: &Row) -> Json {
    Json::object(row.iter().map(|(k, v)| (*k, v.to_json())))
}

/// Command runner: argv in, decoded stdout out.
pub type Runner<'a> = &'a mut dyn FnMut(&[&str]) -> Result<String, ProbeError>;
/// File reader: path in, UTF-8 text out (invalid UTF-8 is an `InvalidData` error).
pub type Reader<'a> = &'a dyn Fn(&str) -> io::Result<String>;

/// Run a query command with a timeout; non-zero exit, timeout or undecodable output fail.
pub fn run_command(command: &[&str]) -> Result<String, ProbeError> {
    run_command_with_timeout(command, COMMAND_TIMEOUT)
}

/// [`run_command`] with an explicit timeout; the child is killed when it expires.
pub fn run_command_with_timeout(command: &[&str], timeout: Duration) -> Result<String, ProbeError> {
    let (program, args) = command
        .split_first()
        .ok_or_else(|| ProbeError("empty command".into()))?;
    let mut child = Command::new(program)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| ProbeError(format!("{program}: {e}")))?;
    let mut stdout = child.stdout.take().expect("piped stdout");
    let mut stderr = child.stderr.take().expect("piped stderr");
    let out_reader = std::thread::spawn(move || {
        let mut buf = Vec::new();
        stdout.read_to_end(&mut buf).map(|_| buf)
    });
    let err_reader = std::thread::spawn(move || {
        let mut buf = Vec::new();
        stderr.read_to_end(&mut buf).map(|_| buf)
    });
    let deadline = Instant::now() + timeout;
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) if Instant::now() >= deadline => {
                let _ = child.kill();
                let _ = child.wait();
                return err(format!("{program}: timed out after {timeout:?}"));
            }
            Ok(None) => std::thread::sleep(Duration::from_millis(5)),
            Err(e) => return err(format!("{program}: {e}")),
        }
    };
    let join = |handle: std::thread::JoinHandle<io::Result<Vec<u8>>>| {
        handle
            .join()
            .map_err(|_| ProbeError(format!("{program}: output reader panicked")))?
            .map_err(|e| ProbeError(format!("{program}: {e}")))
    };
    let stdout = join(out_reader)?;
    let stderr = join(err_reader)?;
    if !status.success() {
        let code = status
            .code()
            .map_or_else(|| "by signal".to_owned(), |c| c.to_string());
        return err(format!(
            "{program} exited {code}: {}",
            String::from_utf8_lossy(&stderr).trim()
        ));
    }
    // Undecodable output fails explicitly, never "replaced".
    String::from_utf8(stdout).map_err(|e| ProbeError(format!("{program}: undecodable output: {e}")))
}

fn parse_cell(raw: &str, kind: Kind, field: &str) -> Result<Cell, ProbeError> {
    let text = raw.trim();
    if NOT_AVAILABLE.contains(&text) {
        return Ok(Cell::Missing);
    }
    match kind {
        // Identity fields (driver, VBIOS) stay verbatim: "550.120" must not lose a 0.
        Kind::Text => Ok(Cell::Text(text.to_owned())),
        Kind::Number => match text.parse::<f64>() {
            Ok(v) if v.is_finite() => Ok(Cell::Number(v)),
            _ => err(format!("{field}: expected a finite number, got {text:?}")),
        },
    }
}

/// Parse `nvidia-smi --format=csv,nounits`: verify the header, then one row per line.
pub fn parse_csv(output: &str, columns: &[Column]) -> Result<Vec<Row>, ProbeError> {
    let lines: Vec<&str> = output.lines().filter(|l| !l.trim().is_empty()).collect();
    let expected: Vec<&str> = columns.iter().map(|c| c.1).collect();
    let header_ok = lines
        .first()
        .is_some_and(|h| h.split(',').map(str::trim).collect::<Vec<_>>() == expected);
    if !header_ok {
        let got = lines.first().copied().unwrap_or("");
        return err(format!(
            "unexpected header {got:?}; expected {:?}",
            expected.join(", ")
        ));
    }
    let mut rows = Vec::new();
    for line in &lines[1..] {
        let cells: Vec<&str> = line.split(',').collect();
        if cells.len() != columns.len() {
            return err(format!(
                "expected {} fields, got {}: {line:?}",
                columns.len(),
                cells.len()
            ));
        }
        let mut row = Row::new();
        for (&(field, _, kind), raw) in columns.iter().zip(cells) {
            row.insert(field, parse_cell(raw, kind, field)?);
        }
        rows.push(row);
    }
    Ok(rows)
}

/// Maximum CUDA version supported by the driver, from the plain `nvidia-smi` banner.
pub fn parse_cuda_driver_version(banner: &str) -> Result<String, ProbeError> {
    const MARKER: &str = "CUDA Version:";
    for line in banner.lines() {
        if let Some((_, rest)) = line.split_once(MARKER) {
            // Empty when the banner ends at the marker.
            if let Some(word) = rest.split_whitespace().next() {
                let digits = word.replace('.', "");
                if !digits.is_empty() && digits.chars().all(|c| c.is_ascii_digit()) {
                    return Ok(word.to_owned());
                }
            }
        }
    }
    err("CUDA Version not found in nvidia-smi banner")
}

/// `MemTotal` / `MemAvailable` in bytes from /proc/meminfo.
pub fn parse_meminfo(text: &str) -> Result<(u64, u64), ProbeError> {
    let (mut total, mut available) = (None, None);
    for line in text.lines() {
        let (key, rest) = line.split_once(':').unwrap_or((line, ""));
        let slot = match key {
            "MemTotal" => &mut total,
            "MemAvailable" => &mut available,
            _ => continue,
        };
        let parts: Vec<&str> = rest.split_whitespace().collect();
        let bytes = match parts.as_slice() {
            [value, "kB"] if value.chars().all(|c| c.is_ascii_digit()) => {
                value.parse::<u64>().ok().and_then(|v| v.checked_mul(1024))
            }
            _ => None,
        };
        match bytes {
            Some(b) => *slot = Some(b),
            None => return err(format!("unparseable /proc/meminfo line {line:?}")),
        }
    }
    match (total, available) {
        (Some(t), Some(a)) => Ok((t, a)),
        _ => err("MemTotal/MemAvailable missing from /proc/meminfo"),
    }
}

pub fn parse_cpu_model(cpuinfo: &str) -> Result<String, ProbeError> {
    for line in cpuinfo.lines() {
        if let Some((key, value)) = line.split_once(':')
            && key.trim() == "model name"
        {
            return Ok(value.trim().to_owned());
        }
    }
    err("model name missing from /proc/cpuinfo")
}

/// Logical CPUs listed in /proc/cpuinfo ("processor" entries).
#[must_use]
pub fn count_processors(cpuinfo: &str) -> usize {
    cpuinfo
        .lines()
        .filter(|l| {
            l.split_once(':')
                .is_some_and(|(k, _)| k.trim() == "processor")
        })
        .count()
}

/// `PRETTY_NAME` from an os-release file, unquoted.
pub fn parse_os_release(text: &str) -> Result<String, ProbeError> {
    for line in text.lines() {
        if let Some(value) = line.strip_prefix("PRETTY_NAME=") {
            let value = value.trim();
            let unquoted = value
                .strip_prefix('"')
                .and_then(|v| v.strip_suffix('"'))
                .or_else(|| value.strip_prefix('\'').and_then(|v| v.strip_suffix('\'')))
                .unwrap_or(value);
            return Ok(unquoted.to_owned());
        }
    }
    err("PRETTY_NAME missing from os-release")
}

/// Median/min/max per numeric field (null if any sample lacks it); distinct text values.
#[must_use]
pub fn summarize(samples: &[Row]) -> Json {
    let mut out = vec![("n".to_owned(), Json::Int(samples.len() as i64))];
    for &(field, _, kind) in &SAMPLE {
        let values: Vec<&Cell> = samples
            .iter()
            .map(|s| s.get(field).unwrap_or(&Cell::Missing))
            .collect();
        let summary = match kind {
            Kind::Text => {
                let mut distinct: Vec<String> = values
                    .iter()
                    .filter_map(|v| match v {
                        Cell::Text(s) => Some(s.clone()),
                        _ => None,
                    })
                    .collect();
                distinct.sort();
                distinct.dedup();
                let missing = values.iter().filter(|v| **v == &Cell::Missing).count();
                Json::object([
                    (
                        "values",
                        Json::Array(distinct.into_iter().map(Json::Str).collect()),
                    ),
                    ("missing", Json::Int(missing as i64)),
                ])
            }
            Kind::Number => {
                let numbers: Vec<f64> = values.iter().filter_map(|v| v.number()).collect();
                // No statistic from a partial series.
                if numbers.is_empty() || numbers.len() != values.len() {
                    Json::Null
                } else {
                    Json::object([
                        (
                            "median",
                            Json::Float(stats::median(&numbers).unwrap_or(f64::NAN)),
                        ),
                        ("min", Json::Float(stats::min(&numbers).unwrap_or(f64::NAN))),
                        ("max", Json::Float(stats::max(&numbers).unwrap_or(f64::NAN))),
                    ])
                }
            }
        };
        out.push((field.to_owned(), summary));
    }
    Json::Object(out)
}

/// Measured / nominal ratios for like-for-like figures; usable VRAM is memory.free.
pub fn compare_to_nominal(
    gpu: &Row,
    host_mem_total: u64,
    spec: &HardwareSpec,
) -> Result<Json, ProbeError> {
    if spec.gpu_memory.unit != "B" || spec.host_memory.unit != "B" {
        return err("nominal memory figures must be in bytes");
    }
    let number = |field| gpu.get(field).and_then(Cell::number);
    let (Some(total), Some(free)) = (number("memory.total"), number("memory.free")) else {
        return err("memory.total and memory.free must be numeric");
    };
    Ok(Json::object([
        (
            "gpu_memory_total_ratio",
            Json::Float(total * MIB / spec.gpu_memory.value),
        ),
        ("gpu_memory_usable_bytes", Json::Float(free * MIB)),
        (
            "gpu_memory_usable_ratio",
            Json::Float(free * MIB / spec.gpu_memory.value),
        ),
        (
            "host_memory_total_ratio",
            Json::Float(host_mem_total as f64 / spec.host_memory.value),
        ),
        ("nominal", Json::str(spec.name)),
    ]))
}

#[must_use]
pub fn unavailable(reason: impl fmt::Display) -> Json {
    Json::object([
        ("status", Json::str("unavailable")),
        ("reason", Json::str(reason.to_string())),
    ])
}

#[must_use]
pub fn is_unavailable(value: &Json) -> bool {
    value.get("status").and_then(Json::as_str) == Some("unavailable")
}

fn nvidia(run: Runner<'_>, query: &str, columns: &[Column]) -> Result<Vec<Row>, ProbeError> {
    let fields: Vec<&str> = columns.iter().map(|c| c.0).collect();
    let flag = format!("--{query}={}", fields.join(","));
    parse_csv(
        &run(&["nvidia-smi", &flag, "--format=csv,nounits"])?,
        columns,
    )
}

pub fn probe_gpu(run: Runner<'_>, samples: u32, interval: Duration) -> Result<Json, ProbeError> {
    let gpus = nvidia(run, "query-gpu", &STATIC)?;
    let [gpu] = gpus.as_slice() else {
        return err(format!("expected exactly one GPU, found {}", gpus.len()));
    };
    let mut series = Vec::new();
    for i in 0..samples {
        if i > 0 {
            std::thread::sleep(interval);
        }
        let rows = nvidia(run, "query-gpu", &SAMPLE)?;
        // A GPU appearing or vanishing mid-run must not mix devices.
        if rows.len() != 1 {
            return err(format!(
                "sample {i}: expected exactly one GPU, found {}",
                rows.len()
            ));
        }
        series.extend(rows);
    }
    let apps = nvidia(run, "query-compute-apps", &APPS)?;
    let used: Option<Vec<f64>> = apps
        .iter()
        .map(|a| a.get("used_memory").and_then(Cell::number))
        .collect();
    Ok(Json::object([
        ("static", row_json(gpu)),
        (
            "cuda_driver_version",
            Json::Str(parse_cuda_driver_version(&run(&["nvidia-smi"])?)?),
        ),
        ("telemetry", summarize(&series)),
        ("telemetry_interval_s", Json::Float(interval.as_secs_f64())),
        (
            "compute_processes",
            Json::object([
                ("count", Json::Int(apps.len() as i64)),
                // null, not 0, when any process reports [N/A]: no partial sum passed off as total.
                (
                    "used_memory_mib",
                    used.map_or(Json::Null, |u| Json::Float(u.iter().sum())),
                ),
            ]),
        ),
    ]))
}

/// Host section and total memory in bytes (for the nominal comparison).
pub fn probe_host(read: Reader<'_>) -> Result<(Json, u64), ProbeError> {
    fn io_err(path: &str) -> impl Fn(io::Error) -> ProbeError + '_ {
        move |e| ProbeError(format!("{path}: {e}"))
    }
    let (total, available) =
        parse_meminfo(&read("/proc/meminfo").map_err(io_err("/proc/meminfo"))?)?;
    let cpuinfo = read("/proc/cpuinfo").map_err(io_err("/proc/cpuinfo"))?;
    let optional = |result: Result<Json, String>| result.unwrap_or_else(unavailable);
    let kernel = optional(
        read("/proc/sys/kernel/osrelease")
            .map(|s| Json::str(s.trim()))
            .map_err(|e| e.to_string()),
    );
    let cpu_max_hz = optional(
        read("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq")
            .map_err(|e| e.to_string())
            .and_then(|s| s.trim().parse::<u64>().map_err(|e| e.to_string()))
            .map(|khz| Json::Float(khz as f64 * 1e3)),
    );
    let os = optional(
        read("/etc/os-release")
            .map_err(|e| e.to_string())
            .and_then(|s| parse_os_release(&s).map_err(|e| e.to_string()))
            .map(Json::Str),
    );
    let energy = optional(
        read(RAPL)
            .map_err(|e| e.to_string())
            .and_then(|s| s.trim().parse::<u64>().map_err(|e| e.to_string()))
            .map(|_| Json::str("readable")),
    );
    let host = Json::object([
        ("cpu_model", Json::Str(parse_cpu_model(&cpuinfo)?)),
        (
            "logical_cpus",
            match count_processors(&cpuinfo) {
                0 => unavailable("no processor entries in /proc/cpuinfo"),
                n => Json::Int(n as i64),
            },
        ),
        ("memory_total_bytes", Json::Int(total as i64)),
        ("memory_available_bytes", Json::Int(available as i64)),
        ("kernel", kernel),
        ("cpu_max_hz", cpu_max_hz),
        ("os", os),
        ("cpu_energy_counter", energy),
    ]);
    Ok((host, total))
}

pub fn read_file(path: &str) -> io::Result<String> {
    std::fs::read_to_string(path)
}

/// Executable named `program` on PATH, like `which`.
#[must_use]
pub fn which(program: &str) -> Option<String> {
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path)
        .map(|dir| dir.join(program))
        .find(|p| is_executable(p))
        .map(|p| p.display().to_string())
}

#[cfg(unix)]
fn is_executable(path: &Path) -> bool {
    use std::os::unix::fs::PermissionsExt as _;
    path.metadata()
        .is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
}

#[cfg(not(unix))]
fn is_executable(path: &Path) -> bool {
    path.is_file()
}

/// RFC 3339 UTC timestamp with second precision, e.g. `2026-12-04T06:24:55+00:00`.
#[must_use]
pub fn format_utc(unix_seconds: u64) -> String {
    let days = (unix_seconds / 86_400) as i64;
    let secs = unix_seconds % 86_400;
    // Civil-from-days (H. Hinnant), proleptic Gregorian calendar.
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = yoe + era * 400 + i64::from(month <= 2);
    format!(
        "{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}+00:00",
        secs / 3600,
        (secs % 3600) / 60,
        secs % 60
    )
}

pub fn collect(samples: u32, interval: Duration, run: Runner<'_>, read: Reader<'_>) -> Json {
    let measured_at = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or_else(unavailable, |d| Json::Str(format_utc(d.as_secs())));
    let hostname =
        read("/proc/sys/kernel/hostname").map_or_else(unavailable, |s| Json::str(s.trim()));
    let toolchain = Json::object(TOOLCHAIN.map(|t| {
        (
            t,
            which(t).map_or_else(|| unavailable("not on PATH"), Json::Str),
        )
    }));
    let host = probe_host(read);
    let gpu = probe_gpu(run, samples, interval);
    let vs_nominal = match (&host, &gpu) {
        (Ok((_, total)), Ok(gpu)) => {
            let row = static_row(gpu);
            compare_to_nominal(&row, *total, &OLARES_ONE_NOMINAL).unwrap_or_else(unavailable)
        }
        _ => unavailable("host or gpu section unavailable"),
    };
    Json::object([
        ("schema", Json::Int(SCHEMA)),
        ("measured_at", measured_at),
        ("hostname", hostname),
        ("environment", provenance()),
        ("toolchain", toolchain),
        ("host", host.map_or_else(unavailable, |(h, _)| h)),
        ("gpu", gpu.unwrap_or_else(unavailable)),
        ("vs_nominal", vs_nominal),
    ])
}

/// Rebuild the memory cells of the static GPU row from its JSON form.
fn static_row(gpu: &Json) -> Row {
    let mut row = Row::new();
    for field in ["memory.total", "memory.free"] {
        let cell = gpu
            .get("static")
            .and_then(|s| s.get(field))
            .and_then(Json::as_f64)
            .map_or(Cell::Missing, Cell::Number);
        row.insert(field, cell);
    }
    row
}

#[derive(Debug, Clone, PartialEq)]
pub struct Args {
    pub samples: u32,
    pub interval: Duration,
    pub require_gpu: bool,
    pub out: String,
}

pub const USAGE: &str =
    "usage: probe [--samples N] [--interval SECONDS] [--require-gpu] [--out PATH]";

pub fn parse_args(args: &[String]) -> Result<Args, String> {
    let mut parsed = Args {
        samples: 10,
        interval: Duration::from_secs(1),
        require_gpu: false,
        out: ".verification/probe.json".to_owned(),
    };
    let mut iter = args.iter();
    while let Some(arg) = iter.next() {
        let mut value = || iter.next().ok_or_else(|| format!("{arg} needs a value"));
        match arg.as_str() {
            "--samples" => {
                let v = value()?;
                parsed.samples = v.parse().map_err(|_| format!("--samples: invalid {v:?}"))?;
                if parsed.samples < 1 {
                    return Err("--samples must be positive".into());
                }
            }
            "--interval" => {
                let v = value()?;
                let seconds: f64 = v
                    .parse()
                    .map_err(|_| format!("--interval: invalid {v:?}"))?;
                parsed.interval = Duration::try_from_secs_f64(seconds)
                    .map_err(|_| "--interval must be finite and non-negative".to_owned())?;
            }
            "--require-gpu" => parsed.require_gpu = true,
            "--out" => parsed.out.clone_from(value()?),
            other => return Err(format!("unknown argument {other:?}")),
        }
    }
    Ok(parsed)
}

/// CLI entry point: 0 on success, 2 on usage error, or with `--require-gpu` when no GPU probed.
pub fn main_with(args: &[String], collect: impl FnOnce(u32, Duration) -> Json) -> i32 {
    let args = match parse_args(args) {
        Ok(args) => args,
        Err(message) => {
            eprintln!("{USAGE}\nerror: {message}");
            return 2;
        }
    };
    let record = collect(args.samples, args.interval);
    let text = match record.to_pretty() {
        Ok(text) => text,
        Err(e) => {
            eprintln!("error: {e}");
            return 1;
        }
    };
    let out = Path::new(&args.out);
    if let Some(parent) = out.parent().filter(|p| !p.as_os_str().is_empty())
        && let Err(e) = std::fs::create_dir_all(parent)
    {
        eprintln!("error: {}: {e}", parent.display());
        return 1;
    }
    if let Err(e) = std::fs::write(out, &text) {
        eprintln!("error: {}: {e}", out.display());
        return 1;
    }
    print!("{text}");
    if args.require_gpu && record.get("gpu").is_some_and(is_unavailable) {
        return 2;
    }
    0
}

#[cfg(test)]
mod tests {
    use super::format_utc;

    #[test]
    fn utc_formatting() {
        assert_eq!(format_utc(0), "1970-01-01T00:00:00+00:00");
        assert_eq!(format_utc(951_782_400), "2000-02-29T00:00:00+00:00");
        assert_eq!(format_utc(1_796_366_695), "2026-12-04T06:44:55+00:00");
    }
}
