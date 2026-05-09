"""
Mock implementations of the AI/ML pipeline described in the iGEM proposal.

In production these are replaced by:
- Allele caller — PyTorch CNN trained on 50k+ real electropherograms / CRISPR
  fluorescence traces
- NOC estimator — Bayesian NOCIt-style model
- Likelihood ratio engine — population-stratified hierarchical Bayesian model

For the demo, every output is deterministic given the input case_id, so the
same case always shows the same numbers across page reloads. Outputs match the
shape and ranges of real forensic Y-STR data.
"""
import math
import random
import hashlib
from typing import Dict, List, Tuple


Y_STR_LOCI = [
    "DYS19", "DYS389I", "DYS389II", "DYS390", "DYS391", "DYS392", "DYS393",
    "DYS385a", "DYS385b", "DYS437", "DYS438", "DYS439", "DYS448", "DYS456",
    "DYS458", "DYS635", "DYS576", "DYS481", "DYS549", "DYS533", "DYS570",
    "DYS643", "DYS460", "DYS627",
]

LOCUS_RANGES = {
    "DYS19": (13, 17), "DYS389I": (12, 15), "DYS389II": (28, 33),
    "DYS390": (21, 25), "DYS391": (9, 12), "DYS392": (10, 14),
    "DYS393": (12, 14), "DYS385a": (10, 15), "DYS385b": (12, 18),
    "DYS437": (13, 17), "DYS438": (8, 12), "DYS439": (10, 14),
    "DYS448": (17, 22), "DYS456": (13, 18), "DYS458": (14, 20),
    "DYS635": (20, 25), "DYS576": (14, 21), "DYS481": (20, 30),
    "DYS549": (10, 14), "DYS533": (10, 14), "DYS570": (15, 22),
    "DYS643": (8, 14), "DYS460": (9, 13), "DYS627": (16, 24),
}


def _rng(case_id: str, salt: str = "") -> random.Random:
    seed = int(hashlib.md5((case_id + salt).encode()).hexdigest(), 16)
    return random.Random(seed)


def call_alleles(case_id: str, num_loci: int = 5) -> Tuple[List[Dict], float]:
    """Mock ML allele caller."""
    rng = _rng(case_id, "alleles")
    loci = ["DYS390", "DYS389I", "DYS389II", "DYS19", "DYS391"][:num_loci]
    calls = []
    for locus in loci:
        lo, hi = LOCUS_RANGES.get(locus, (10, 20))
        calls.append({
            "locus": locus,
            "allele": rng.randint(lo, hi),
            "confidence": round(rng.uniform(0.85, 0.99), 3),
            "peak_height_rfu": rng.randint(1500, 8500),
        })
    overall = round(sum(c["confidence"] for c in calls) / len(calls), 3)
    return calls, overall


def estimate_noc(case_id: str) -> Tuple[int, Dict[int, float]]:
    """Mock Bayesian NOC posterior over 1..5."""
    rng = _rng(case_id, "noc")
    weights = [0.10, 0.25, 0.40, 0.18, 0.07]  # most cases 2–3 contributors
    raw = [w * rng.uniform(0.5, 1.5) for w in weights]
    total = sum(raw)
    posterior = {i + 1: round(raw[i] / total, 3) for i in range(5)}
    most_likely = max(posterior, key=posterior.get)
    return most_likely, posterior


def deconvolve_mixture(case_id: str, noc: int, num_loci: int = 5) -> List[Dict]:
    """Mock mixture deconvolution: per-locus per-contributor allele assignment."""
    rng = _rng(case_id, "deconv")
    loci = ["DYS391", "DYS389I", "DYS390", "DYS389II", "DYS439"][:num_loci]
    rows = []
    for locus in loci:
        lo, hi = LOCUS_RANGES.get(locus, (10, 20))
        contributors = []
        for c in range(noc):
            allele = rng.randint(lo, hi)
            base = 0.95 if c == 0 else (0.88 if c == 1 else 0.75)
            prob = round(base + rng.uniform(-0.10, 0.04), 2)
            contributors.append({
                "contributor_id": c + 1,
                "allele": allele,
                "probability": min(0.99, max(0.50, prob)),
            })
        rows.append({"locus": locus, "contributors": contributors})
    return rows


def build_contributor_profiles(case_id: str, noc: int) -> List[Dict]:
    """Per-contributor summary cards for the deconvolution view."""
    rng = _rng(case_id, "profile")
    profiles = []
    for c in range(noc):
        loci_alleles = []
        for locus in Y_STR_LOCI[:7]:
            lo, hi = LOCUS_RANGES.get(locus, (10, 20))
            loci_alleles.append({"locus": locus, "allele": rng.randint(lo, hi)})
        avg = round(rng.uniform(0.72, 0.98), 2)
        profiles.append({
            "contributor_id": c + 1,
            "alleles": loci_alleles,
            "probability": avg,
            "is_partial": avg < 0.80,
        })
    return profiles


def qc_gates(case_id: str) -> Dict[str, Dict[str, str]]:
    rng = _rng(case_id, "qc")
    return {
        "DNA Quantitation": {"status": "pass", "value": f"{rng.uniform(0.5, 8.0):.2f} ng/μL"},
        "NTC": {"status": "pass", "value": "no signal"},
        "Positive Control": {"status": "pass", "value": "all loci called"},
        "Inhibitor Screen": {"status": rng.choice(["pass", "warn", "pass", "pass"]),
                              "value": f"IPC ΔCt = {rng.uniform(0.1, 2.5):.1f}"},
        "Contamination Screen": {"status": "pass", "value": "no off-ladder peaks"},
    }


def signal_trace(case_id: str, num_points: int = 60) -> List[Dict]:
    """Mock fluorescence trace for the Sample Analysis chart."""
    rng = _rng(case_id, "trace")
    peaks = {
        "DYS390": (rng.randint(15, 25), rng.randint(4500, 7500)),
        "DYS389I": (rng.randint(28, 38), rng.randint(3500, 6500)),
        "DYS19": (rng.randint(40, 50), rng.randint(2500, 5500)),
    }
    trace = []
    for t in range(num_points):
        point = {"t": t}
        for locus, (peak_t, peak_h) in peaks.items():
            sigma = 2.5
            val = peak_h * math.exp(-((t - peak_t) ** 2) / (2 * sigma ** 2))
            val += rng.uniform(-50, 100)
            point[locus] = round(max(0, val), 1)
        trace.append(point)
    return trace


def compute_likelihood_ratio(profile: Dict[str, int],
                              population: str = "All India (National Composite)") -> Dict:
    """Mock population-stratified Bayesian LR engine with SHAP-like attribution."""
    profile_str = ",".join(f"{k}:{v}" for k, v in sorted(profile.items()))
    h = int(hashlib.md5((profile_str + population).encode()).hexdigest(), 16)
    rng = random.Random(h)

    pop_sizes = {
        "All India (National Composite)": 14250,
        "North India": 3150, "South India": 2800, "East India": 1900,
        "West India": 2400, "Central India": 2100, "North-East India": 850,
        "Indo-Aryan speakers": 9200, "Dravidian speakers": 2700,
        "Tibeto-Burman speakers": 600, "Austroasiatic speakers": 350,
    }
    N = pop_sizes.get(population, 14250)

    log_lr = rng.uniform(4.0, 7.0)
    lr = 10 ** log_lr
    ci_low = 10 ** (log_lr - 0.15)
    ci_high = 10 ** (log_lr + 0.15)
    matches = rng.randint(0, 1)
    frequency = f"1 in {int(lr / 30):,} men"

    if log_lr > 6:
        interpretation = "Very strong support for the prosecution hypothesis."
    elif log_lr > 5:
        interpretation = "Strong support for the prosecution hypothesis."
    elif log_lr > 4:
        interpretation = "Moderate support for the prosecution hypothesis."
    else:
        interpretation = "Limited support for the prosecution hypothesis."

    regions = ["North", "South", "East", "West", "Central", "North-East"]
    region_breakdown = {
        r: {
            "sample_count": rng.randint(150, 3500),
            "match_count": rng.randint(0, 3),
            "frequency_per_thousand": round(rng.uniform(0.02, 0.5), 3),
        }
        for r in regions
    }

    loci = list(profile.keys())[:5]
    raw_w = [rng.uniform(0.1, 1.0) for _ in loci]
    total_w = sum(raw_w)
    feature_importance = sorted(
        [{"locus": l, "importance": round(w / total_w, 2)} for l, w in zip(loci, raw_w)],
        key=lambda x: x["importance"], reverse=True,
    )

    return {
        "matches_found": matches,
        "population_size": N,
        "frequency_estimate": frequency,
        "likelihood_ratio": round(lr, 1),
        "lr_ci_low": round(ci_low, 1),
        "lr_ci_high": round(ci_high, 1),
        "interpretation": interpretation,
        "region_breakdown": region_breakdown,
        "feature_importance": feature_importance,
        "population": population,
    }
