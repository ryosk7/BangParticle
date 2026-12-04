//! Hardware probe: parsers on captured Olares One output, explicit unavailability, no guessing.

use std::collections::HashMap;
use std::io;
use std::time::Duration;

use bangparticle::hardware::OLARES_ONE_NOMINAL;
use bangparticle::json::Json;
use bangparticle::probe::{
    self, APPS, Cell, Column, Kind, ProbeError, RAPL, SAMPLE, STATIC, collect, compare_to_nominal,
    is_unavailable, parse_cpu_model, parse_csv, parse_cuda_driver_version, parse_meminfo,
    parse_os_release, probe_host, run_command, summarize,
};

// Captured on Olares One, 2026-12-04 (driver 595.84), with the exact queries probe issues:
//   nvidia-smi --query-gpu=<STATIC fields> --format=csv,nounits   (likewise SAMPLE, APPS).
const STATIC_OUT: &str = "name, uuid, pci.bus_id, driver_version, vbios_version, memory.total [MiB], \
memory.used [MiB], memory.free [MiB], power.default_limit [W], power.max_limit [W], \
clocks.max.sm [MHz], clocks.max.memory [MHz], compute_mode, persistence_mode\n\
NVIDIA GeForce RTX 5090 Laptop GPU, GPU-00000000-0000-0000-0000-000000000000, \
00000000:02:00.0, 595.84, 98.03.95.00.12, 24463, 23444, 540, 95.00, 175.00, 3090, 14001, \
Default, Disabled\n";
const SAMPLE_HEADER: &str = "temperature.gpu, power.draw [W], clocks.current.sm [MHz], \
clocks.current.memory [MHz], utilization.gpu [%], memory.used [MiB], pstate, \
clocks_event_reasons.active\n";
const SAMPLE_ROW: &str = "42, 8.34, 180, 405, 0, 23444, P8, 0x0000000000000000\n";
const APPS_HEADER: &str = "pid, used_gpu_memory [MiB]\n";
const APPS_ROWS: &str = "36034, 308\n13973, 288\n64679, 330\n";
const BANNER: &str = "+-----------------------------------------------------------------------------------------+\n\
| NVIDIA-SMI 595.84                 Driver Version: 595.84         CUDA Version: 13.2     |\n";
// Values from the same host, trimmed to the lines probe reads (+ one unrelated line it skips).
const MEMINFO: &str = "MemTotal:       98226312 kB\nMemFree:  1 kB\nMemAvailable:   56676732 kB\n";
const CPUINFO: &str = "processor\t: 0\nmodel name\t: Intel(R) Core(TM) Ultra 9 275HX\n\
processor\t: 1\nmodel name\t: Intel(R) Core(TM) Ultra 9 275HX\n";

fn files() -> HashMap<&'static str, &'static str> {
    HashMap::from([
        ("/proc/meminfo", MEMINFO),
        ("/proc/cpuinfo", CPUINFO),
        ("/proc/sys/kernel/osrelease", "6.14.0-37-generic\n"),
        ("/proc/sys/kernel/hostname", "host\n"),
        (
            "/etc/os-release",
            "NAME=\"Ubuntu\"\nPRETTY_NAME=\"Ubuntu 24.04.3 LTS\"\n",
        ),
        (
            "/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq",
            "5400000\n",
        ),
        (RAPL, "123456789\n"),
    ])
}

fn reader(map: HashMap<&'static str, &'static str>) -> impl Fn(&str) -> io::Result<String> {
    move |path| {
        map.get(path)
            .map(|s| (*s).to_owned())
            .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, path.to_owned()))
    }
}

fn fields(columns: &[Column]) -> String {
    columns.iter().map(|c| c.0).collect::<Vec<_>>().join(",")
}

fn fake_run(
    static_out: String,
    sample_out: String,
    apps_out: String,
) -> impl FnMut(&[&str]) -> Result<String, ProbeError> {
    move |command| {
        if command == ["nvidia-smi"] {
            return Ok(BANNER.to_owned());
        }
        assert_eq!(command[2], "--format=csv,nounits");
        let query = command[1];
        if query == format!("--query-gpu={}", fields(&STATIC)) {
            Ok(static_out.clone())
        } else if query == format!("--query-gpu={}", fields(&SAMPLE)) {
            Ok(sample_out.clone())
        } else if query == format!("--query-compute-apps={}", fields(&APPS)) {
            Ok(apps_out.clone())
        } else {
            panic!("unexpected command {command:?}")
        }
    }
}

fn default_run() -> impl FnMut(&[&str]) -> Result<String, ProbeError> {
    fake_run(
        STATIC_OUT.to_owned(),
        format!("{SAMPLE_HEADER}{SAMPLE_ROW}"),
        format!("{APPS_HEADER}{APPS_ROWS}"),
    )
}

fn no_gpu(_: &[&str]) -> Result<String, ProbeError> {
    Err(ProbeError("nvidia-smi: No such file or directory".into()))
}

fn record_with(mut run: impl FnMut(&[&str]) -> Result<String, ProbeError>, samples: u32) -> Json {
    collect(samples, Duration::ZERO, &mut run, &reader(files()))
}

fn path<'a>(value: &'a Json, keys: &[&str]) -> &'a Json {
    keys.iter().fold(value, |v, k| {
        v.get(k).unwrap_or_else(|| panic!("missing {k}"))
    })
}

fn reason(value: &Json) -> &str {
    value.get("reason").and_then(Json::as_str).unwrap()
}

#[test]
fn parse_static_csv_from_real_output() {
    let rows = parse_csv(STATIC_OUT, &STATIC).unwrap();
    let gpu = &rows[0];
    assert_eq!(rows.len(), 1);
    assert_eq!(
        gpu["name"],
        Cell::Text("NVIDIA GeForce RTX 5090 Laptop GPU".into())
    );
    assert_eq!(gpu["driver_version"], Cell::Text("595.84".into()));
    assert_eq!(gpu["vbios_version"], Cell::Text("98.03.95.00.12".into()));
    assert_eq!(gpu["memory.total"], Cell::Number(24463.0));
    assert_eq!(gpu["memory.free"], Cell::Number(540.0));
    assert_eq!(gpu["power.max_limit"], Cell::Number(175.0));
    assert_eq!(gpu["clocks.max.sm"], Cell::Number(3090.0));
    assert_eq!(gpu["persistence_mode"], Cell::Text("Disabled".into()));
}

#[test]
fn identity_fields_stay_verbatim() {
    let rows = parse_csv(&STATIC_OUT.replace("595.84", "550.120"), &STATIC).unwrap();
    assert_eq!(rows[0]["driver_version"], Cell::Text("550.120".into()));
}

#[test]
fn parse_csv_checks_header_units_values_and_width() {
    let cols: [Column; 2] = [("a", "a [W]", Kind::Number), ("b", "b", Kind::Text)];
    let rows = parse_csv("a [W], b\n[N/A], [Not Supported]\n", &cols).unwrap();
    assert_eq!(
        (&rows[0]["a"], &rows[0]["b"]),
        (&Cell::Missing, &Cell::Missing)
    );
    // Unit changed: refuse, do not rescale.
    assert!(
        parse_csv("a [mW], b\n1, x\n", &cols)
            .unwrap_err()
            .0
            .contains("header")
    );
    assert!(parse_csv("", &cols).unwrap_err().0.contains("header"));
    assert!(
        parse_csv("a [W], b\nfast, x\n", &cols)
            .unwrap_err()
            .0
            .contains("expected a finite number")
    );
    assert!(
        parse_csv("a [W], b\nnan, x\n", &cols)
            .unwrap_err()
            .0
            .contains("expected a finite number")
    );
    assert!(
        parse_csv("a [W], b\n1\n", &cols)
            .unwrap_err()
            .0
            .contains("expected 2 fields")
    );
    assert!(parse_csv("a [W], b\n", &cols).unwrap().is_empty());
}

#[test]
fn cuda_version_meminfo_cpu_model_and_os_release() {
    assert_eq!(parse_cuda_driver_version(BANNER).unwrap(), "13.2");
    assert!(parse_cuda_driver_version("| CUDA Version: N/A |").is_err());
    for truncated in ["| CUDA Version:", "CUDA Version:   \n"] {
        assert!(
            parse_cuda_driver_version(truncated)
                .unwrap_err()
                .0
                .contains("CUDA Version not found")
        );
    }
    assert_eq!(
        parse_meminfo(MEMINFO).unwrap(),
        (98_226_312 * 1024, 56_676_732 * 1024)
    );
    assert!(
        parse_meminfo("MemTotal: 1 kB\n")
            .unwrap_err()
            .0
            .contains("missing")
    );
    for bad in [
        "MemTotal: 1 MB",
        "MemTotal: 5",
        "MemTotal: x kB",
        "MemTotal: -1 kB",
    ] {
        let text = format!("{bad}\nMemAvailable: 1 kB\n");
        assert!(
            parse_meminfo(&text).unwrap_err().0.contains("unparseable"),
            "{bad}"
        );
    }
    assert_eq!(
        parse_cpu_model(CPUINFO).unwrap(),
        "Intel(R) Core(TM) Ultra 9 275HX"
    );
    assert!(parse_cpu_model("processor: 0\n").is_err());
    assert_eq!(probe::count_processors(CPUINFO), 2);
    assert_eq!(parse_os_release("PRETTY_NAME='X 1'\n").unwrap(), "X 1");
    assert!(parse_os_release("NAME=x\n").is_err());
}

#[test]
fn summarize_reports_median_range_and_refuses_partial_series() {
    let base = parse_csv(&format!("{SAMPLE_HEADER}{SAMPLE_ROW}"), &SAMPLE)
        .unwrap()
        .remove(0);
    let mut rows = vec![base.clone(), base.clone(), base];
    rows[0].insert("temperature.gpu", Cell::Number(41.0));
    rows[1].insert("temperature.gpu", Cell::Number(50.0));
    rows[1].insert("power.draw", Cell::Number(30.0));
    rows[2].insert("temperature.gpu", Cell::Number(45.0));
    rows[2].insert("power.draw", Cell::Missing);
    rows[2].insert("pstate", Cell::Missing);
    let s = summarize(&rows);
    assert_eq!(s.get("n"), Some(&Json::Int(3)));
    assert_eq!(
        s.get("temperature.gpu").unwrap(),
        &Json::object([
            ("median", Json::Float(45.0)),
            ("min", Json::Float(41.0)),
            ("max", Json::Float(50.0))
        ])
    );
    // One sample missing: no statistic from a partial series.
    assert_eq!(s.get("power.draw"), Some(&Json::Null));
    assert_eq!(
        s.get("pstate").unwrap(),
        &Json::object([
            ("values", Json::Array(vec![Json::str("P8")])),
            ("missing", Json::Int(1))
        ])
    );
}

#[test]
fn compare_to_nominal_by_hand() {
    let gpu = parse_csv(STATIC_OUT, &STATIC).unwrap().remove(0);
    let c = compare_to_nominal(&gpu, 98_226_312 * 1024, &OLARES_ONE_NOMINAL).unwrap();
    // Exact: integer-valued operands below 2^53 and power-of-two scaling, so each ratio is the
    // correctly rounded value of the exact fraction.
    assert_eq!(
        c.get("gpu_memory_total_ratio"),
        Some(&Json::Float(24463.0 / 24576.0))
    );
    assert_eq!(
        c.get("gpu_memory_usable_bytes"),
        Some(&Json::Float(540.0 * 1_048_576.0))
    );
    assert_eq!(
        c.get("gpu_memory_usable_ratio"),
        Some(&Json::Float(540.0 / 24576.0))
    );
    assert_eq!(
        c.get("host_memory_total_ratio"),
        Some(&Json::Float(98_226_312.0 / (96.0 * 1_048_576.0)))
    );
    // Max clock and boost clock are not like-for-like.
    assert!(c.get("gpu_max_sm_clock_ratio").is_none());
    let mut missing = gpu.clone();
    missing.insert("memory.free", Cell::Missing);
    assert!(compare_to_nominal(&missing, 1, &OLARES_ONE_NOMINAL).is_err());
    let mut spec = OLARES_ONE_NOMINAL.clone();
    spec.gpu_memory.unit = "GiB";
    assert!(
        compare_to_nominal(&gpu, 1, &spec)
            .unwrap_err()
            .0
            .contains("bytes")
    );
}

#[test]
fn collect_full_record_with_fakes() {
    let record = record_with(default_run(), 3);
    assert_eq!(record.get("schema"), Some(&Json::Int(probe::SCHEMA)));
    assert_eq!(path(&record, &["hostname"]), &Json::str("host"));
    assert_eq!(
        path(&record, &["gpu", "cuda_driver_version"]),
        &Json::str("13.2")
    );
    assert_eq!(path(&record, &["gpu", "telemetry", "n"]), &Json::Int(3));
    assert_eq!(
        path(&record, &["gpu", "telemetry", "memory.used"]),
        &Json::object([
            ("median", Json::Float(23444.0)),
            ("min", Json::Float(23444.0)),
            ("max", Json::Float(23444.0)),
        ])
    );
    assert_eq!(
        path(&record, &["gpu", "compute_processes"]),
        &Json::object([
            ("count", Json::Int(3)),
            ("used_memory_mib", Json::Float(926.0))
        ])
    );
    let host = path(&record, &["host"]);
    assert_eq!(
        path(host, &["cpu_model"]),
        &Json::str("Intel(R) Core(TM) Ultra 9 275HX")
    );
    assert_eq!(path(host, &["logical_cpus"]), &Json::Int(2));
    assert_eq!(
        path(host, &["memory_total_bytes"]),
        &Json::Int(98_226_312 * 1024)
    );
    assert_eq!(path(host, &["cpu_max_hz"]), &Json::Float(5.4e9));
    assert_eq!(path(host, &["os"]), &Json::str("Ubuntu 24.04.3 LTS"));
    assert_eq!(path(host, &["kernel"]), &Json::str("6.14.0-37-generic"));
    assert_eq!(path(host, &["cpu_energy_counter"]), &Json::str("readable"));
    assert_eq!(
        path(&record, &["vs_nominal", "gpu_memory_usable_bytes"]),
        &Json::Float(540.0 * 1_048_576.0)
    );
    record.to_pretty().unwrap(); // serialisable as evidence
}

#[test]
fn missing_gpu_and_unreadable_files_are_recorded_not_guessed() {
    let record = record_with(no_gpu, 1);
    assert_eq!(
        record.get("gpu").unwrap(),
        &Json::object([
            ("status", Json::str("unavailable")),
            ("reason", Json::str("nvidia-smi: No such file or directory")),
        ])
    );
    assert!(is_unavailable(record.get("vs_nominal").unwrap()));

    let mut run = default_run();
    let missing = reader(HashMap::new());
    let record = collect(1, Duration::ZERO, &mut run, &missing);
    assert!(is_unavailable(record.get("host").unwrap()));
    assert!(is_unavailable(record.get("hostname").unwrap()));
    assert!(is_unavailable(record.get("vs_nominal").unwrap()));
    assert!(record.get("gpu").unwrap().get("telemetry").is_some());
}

#[test]
fn not_available_memory_keeps_record_and_marks_comparison_unavailable() {
    let static_out = STATIC_OUT.replace(", 24463, 23444, 540,", ", [N/A], 23444, 540,");
    let run = fake_run(
        static_out,
        format!("{SAMPLE_HEADER}{SAMPLE_ROW}"),
        format!("{APPS_HEADER}{APPS_ROWS}"),
    );
    let record = record_with(run, 1);
    assert_eq!(
        path(&record, &["gpu", "static", "memory.total"]),
        &Json::Null
    );
    assert_eq!(
        record.get("vs_nominal").unwrap(),
        &Json::object([
            ("status", Json::str("unavailable")),
            (
                "reason",
                Json::str("memory.total and memory.free must be numeric")
            ),
        ])
    );
}

#[test]
fn process_memory_not_available_is_null_not_zero() {
    let sample = format!("{SAMPLE_HEADER}{SAMPLE_ROW}");
    let run = fake_run(
        STATIC_OUT.into(),
        sample.clone(),
        format!("{APPS_HEADER}1, 10\n2, [N/A]\n"),
    );
    let record = record_with(run, 1);
    assert_eq!(
        path(&record, &["gpu", "compute_processes"]),
        &Json::object([("count", Json::Int(2)), ("used_memory_mib", Json::Null)])
    );
    let run = fake_run(STATIC_OUT.into(), sample, format!("{APPS_HEADER}1, lots\n"));
    let record = record_with(run, 1);
    assert!(reason(record.get("gpu").unwrap()).contains("expected a finite number"));
}

#[test]
fn optional_host_fields_degrade_explicitly() {
    let mut map = files();
    map.remove("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq");
    map.remove(RAPL);
    map.remove("/etc/os-release");
    let (host, _) = probe_host(&reader(map)).unwrap();
    for field in ["cpu_max_hz", "cpu_energy_counter", "os"] {
        assert!(is_unavailable(host.get(field).unwrap()), "{field}");
    }
}

#[test]
fn more_than_one_gpu_is_rejected() {
    let second = STATIC_OUT.lines().nth(1).unwrap();
    let run = fake_run(
        format!("{STATIC_OUT}{second}\n"),
        format!("{SAMPLE_HEADER}{SAMPLE_ROW}"),
        format!("{APPS_HEADER}{APPS_ROWS}"),
    );
    assert!(reason(record_with(run, 1).get("gpu").unwrap()).contains("exactly one GPU"));
}

#[test]
fn gpu_count_change_between_samples_is_rejected() {
    let run = fake_run(
        STATIC_OUT.into(),
        format!("{SAMPLE_HEADER}{SAMPLE_ROW}{SAMPLE_ROW}"),
        format!("{APPS_HEADER}{APPS_ROWS}"),
    );
    let record = record_with(run, 2);
    assert!(
        reason(record.get("gpu").unwrap()).contains("sample 0: expected exactly one GPU, found 2")
    );
}

#[test]
fn undecodable_proc_file_is_recorded() {
    let garbled = |_: &str| -> io::Result<String> {
        Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "stream did not contain valid UTF-8",
        ))
    };
    let mut run = default_run();
    let record = collect(1, Duration::ZERO, &mut run, &garbled);
    assert!(is_unavailable(record.get("host").unwrap()));
}

#[test]
fn interval_and_samples_are_validated() {
    let args = |v: &[&str]| v.iter().map(|s| (*s).to_owned()).collect::<Vec<_>>();
    for interval in ["nan", "inf", "-1", "x"] {
        assert!(
            probe::parse_args(&args(&["--interval", interval])).is_err(),
            "{interval}"
        );
    }
    assert!(probe::parse_args(&args(&["--samples", "0"])).is_err());
    assert!(probe::parse_args(&args(&["--samples"])).is_err());
    assert!(probe::parse_args(&args(&["--bogus"])).is_err());
    let parsed = probe::parse_args(&args(&[
        "--samples",
        "3",
        "--interval",
        "0.5",
        "--require-gpu",
    ]))
    .unwrap();
    assert_eq!(
        (parsed.samples, parsed.interval, parsed.require_gpu),
        (3, Duration::from_millis(500), true)
    );
}

#[test]
fn run_command_reports_failures() {
    assert!(
        run_command(&["sh", "-c", "exit 3"])
            .unwrap_err()
            .0
            .contains("exited 3")
    );
    assert!(run_command(&["/nonexistent/definitely-not-a-binary"]).is_err());
    assert_eq!(run_command(&["sh", "-c", "echo ok"]).unwrap(), "ok\n");
    let undecodable = run_command(&["sh", "-c", "printf '\\377\\376'"]).unwrap_err();
    assert!(undecodable.0.contains("undecodable"), "{undecodable}");
}

#[test]
fn main_require_gpu_exit_code() {
    let dir = std::env::temp_dir().join(format!("bp-probe-test-{}", std::process::id()));
    let out = dir.join("probe.json");
    let out_str = out.to_str().unwrap().to_owned();
    let offline = |samples: u32, interval: Duration| {
        collect(samples, interval, &mut no_gpu, &reader(files()))
    };
    let args = vec![
        "--samples".to_owned(),
        "1".into(),
        "--interval".into(),
        "0".into(),
        "--out".into(),
        out_str.clone(),
    ];
    assert_eq!(probe::main_with(&args, offline), 0);
    let args = vec![
        "--require-gpu".to_owned(),
        "--interval".into(),
        "0".into(),
        "--samples".into(),
        "1".into(),
        "--out".into(),
        out_str,
    ];
    assert_eq!(probe::main_with(&args, offline), 2);
    let text = std::fs::read_to_string(&out).unwrap();
    assert!(text.contains("\"gpu\": {\n    \"status\": \"unavailable\""));
    assert_eq!(
        probe::main_with(&["--samples".to_owned(), "0".into()], offline),
        2
    );
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn command_timeout_kills_and_reports() {
    let start = std::time::Instant::now();
    let e =
        probe::run_command_with_timeout(&["sleep", "5"], Duration::from_millis(200)).unwrap_err();
    assert!(e.0.contains("timed out"), "{e}");
    assert!(
        start.elapsed() < Duration::from_secs(3),
        "child was not killed promptly"
    );
}

#[test]
fn missing_processor_entries_are_unavailable_not_zero() {
    let mut map = files();
    map.insert("/proc/cpuinfo", "model name\t: Some CPU\n");
    let (host, _) = probe_host(&reader(map)).unwrap();
    assert!(is_unavailable(host.get("logical_cpus").unwrap()));
}
