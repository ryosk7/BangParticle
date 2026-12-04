//! Nominal target-hardware specification (published figures, not measurements).
//!
//! M1 (#3) must replace these with measured values on the actual Olares One. Every field
//! records where it came from so derived budgets can be traced and invalidated when M1 lands.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Provenance {
    Published,
    Derived,
    Assumed,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Figure {
    pub value: f64,
    pub unit: &'static str,
    pub provenance: Provenance,
    pub source: &'static str,
}

#[derive(Debug, Clone, PartialEq)]
pub struct HardwareSpec {
    pub name: &'static str,
    pub gpu_name: &'static str,
    pub gpu_cuda_cores: Figure,
    pub gpu_sms: Figure,
    pub gpu_boost_clock: Figure,
    pub gpu_fp32_peak: Figure,
    pub gpu_memory: Figure,
    pub gpu_memory_bandwidth: Figure,
    pub gpu_l2_cache: Figure,
    pub gpu_power_max: Figure,
    pub cpu_name: &'static str,
    pub cpu_cores_performance: Figure,
    pub cpu_cores_efficiency: Figure,
    pub cpu_max_clock: Figure,
    pub host_memory: Figure,
    pub host_memory_bandwidth: Figure,
}

impl HardwareSpec {
    #[must_use]
    pub fn figures(&self) -> [&Figure; 13] {
        [
            &self.gpu_cuda_cores,
            &self.gpu_sms,
            &self.gpu_boost_clock,
            &self.gpu_fp32_peak,
            &self.gpu_memory,
            &self.gpu_memory_bandwidth,
            &self.gpu_l2_cache,
            &self.gpu_power_max,
            &self.cpu_cores_performance,
            &self.cpu_cores_efficiency,
            &self.cpu_max_clock,
            &self.host_memory,
            &self.host_memory_bandwidth,
        ]
    }
}

const fn figure(
    value: f64,
    unit: &'static str,
    provenance: Provenance,
    source: &'static str,
) -> Figure {
    Figure {
        value,
        unit,
        provenance,
        source,
    }
}

const GIB: f64 = (1u64 << 30) as f64;
const MIB: f64 = (1u64 << 20) as f64;

pub const OLARES_ONE_NOMINAL: HardwareSpec = HardwareSpec {
    name: "Olares One (nominal)",
    gpu_name: "NVIDIA GeForce RTX 5090 Laptop GPU (Blackwell GB203)",
    gpu_cuda_cores: figure(
        10496.0,
        "cores",
        Provenance::Published,
        "https://www.nvidia.com/en-gb/geforce/laptops/50-series/",
    ),
    gpu_sms: figure(
        82.0,
        "SM",
        Provenance::Derived,
        "10496 cores / 128 FP32 lanes per Blackwell SM",
    ),
    gpu_boost_clock: figure(
        2.16e9,
        "Hz",
        Provenance::Published,
        "https://www.nvidia.com/en-gb/geforce/laptops/50-series/ (upper end of 1597-2160 MHz)",
    ),
    gpu_fp32_peak: figure(
        2.0 * 10496.0 * 2.16e9,
        "FLOP/s",
        Provenance::Derived,
        "2 FLOP (FMA) x cores x max boost clock",
    ),
    gpu_memory: figure(
        24.0 * GIB,
        "B",
        Provenance::Published,
        "https://docs.olares.com/one/spec.html; 24 GB GDDR7",
    ),
    gpu_memory_bandwidth: figure(
        896e9,
        "B/s",
        Provenance::Published,
        "https://www.nvidia.com/en-gb/geforce/laptops/50-series/",
    ),
    gpu_l2_cache: figure(
        64.0 * MIB,
        "B",
        Provenance::Published,
        "https://www.notebookcheck.net/Nvidia-GeForce-RTX-5090-Laptop-Benchmarks-and-Specs.934947.0.html",
    ),
    gpu_power_max: figure(
        175.0,
        "W",
        Provenance::Published,
        "https://game.olares.com/ (max TGP)",
    ),
    cpu_name: "Intel Core Ultra 9 275HX",
    cpu_cores_performance: figure(
        8.0,
        "cores",
        Provenance::Published,
        "https://docs.olares.com/one/spec.html",
    ),
    cpu_cores_efficiency: figure(
        16.0,
        "cores",
        Provenance::Published,
        "https://docs.olares.com/one/spec.html",
    ),
    cpu_max_clock: figure(
        5.4e9,
        "Hz",
        Provenance::Published,
        "https://game.olares.com/",
    ),
    host_memory: figure(
        96.0 * GIB,
        "B",
        Provenance::Published,
        "https://docs.olares.com/one/spec.html; 2 x 48 GB DDR5-5600",
    ),
    host_memory_bandwidth: figure(
        2.0 * 8.0 * 5600e6,
        "B/s",
        Provenance::Derived,
        "2 channels x 8 B x 5600 MT/s (theoretical peak)",
    ),
};
