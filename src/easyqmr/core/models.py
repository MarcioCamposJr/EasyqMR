"""Model descriptions drive configuration; only implemented models are registered."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelDefinition:
    id: str
    name: str
    equation: str
    acquisition_parameter: str
    parameter_unit: str
    estimated_parameter: str
    default_bounds: tuple[float, float]
    acquisition_confirmation: str
    reference: str
    limitations: tuple[str, ...]


MODELS = {
    "mono_t2": ModelDefinition(
        "mono_t2",
        "T2 relaxometry",
        "S(TE) = S₀ × exp(−TE / T2)",
        "EchoTime",
        "ms",
        "T2",
        (0.1, 5000.0),
        "Multi-echo spin-echo confirmed for T2",
        "https://qmrlab.readthedocs.io/en/master/mono_t2_batch.html",
        ("No offset or noise-floor correction.", "No stimulated-echo correction."),
    ),
    "mono_t2star": ModelDefinition(
        "mono_t2star",
        "T2* relaxometry",
        "S(TE) = S₀ × exp(−TE / T2*)",
        "EchoTime",
        "ms",
        "T2*",
        (0.1, 2000.0),
        "Multi-echo gradient-echo confirmed for T2*",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11142522/",
        ("Monoexponential magnitude model only.", "No offset or noise-floor correction."),
    ),
}
