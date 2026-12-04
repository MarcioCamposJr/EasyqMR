"""User-facing quality information; technical provenance stays in the export."""


def quality_text(analysis) -> str:
    report = analysis.report
    summary = report["summary"]
    counts = summary["status_counts"]
    names = {
        "valid": "Ajustes válidos",
        "excluded": "Fora da região ou abaixo do limiar",
        "invalid_signal": "Sinal ausente, não positivo ou não finito",
        "non_decaying": "Sinal sem decaimento",
        "fit_failed": "Falhas de ajuste",
        "at_bound": "Ajustes no limite de T2",
    }
    lines = ["CONTROLE DE QUALIDADE", "", f"Voxels do volume: {summary['voxel_count']:,}"]
    lines.extend(f"{text}: {counts[name]:,}" for name, text in names.items())
    lines.extend(
        [
            "",
            "MODELO E PARÂMETROS",
            "S(TE) = S₀ × exp(−TE / T2)",
            "TE (ms): " + ", ".join(f"{value:g}" for value in report["echo_times_ms"]),
            f"Limites de T2: {report['options']['min_t2_ms']:g} "
            f"a {report['options']['max_t2_ms']:g} ms",
            f"Limiar do primeiro eco: {report['options']['signal_threshold']:g}",
            "",
            "COMO INTERPRETAR",
            "Ajuste válido indica convergência dentro dos limites definidos.",
            "Confira as curvas e os resíduos: R² alto não garante um resultado exato.",
            "Os valores inválidos são NaN nos mapas; o mapa de status preserva o motivo.",
            "O modelo não corrige piso de ruído, movimento ou ecos estimulados.",
            "",
            "EXPORTAÇÃO",
            "T2 (ms), S₀, R², RMSE, status e relatório de rastreabilidade.",
            "O relatório registra versão, parâmetros, geometria e hashes dos dados.",
            "",
            "Uso em pesquisa. A validação clínica ainda não foi realizada.",
        ]
    )
    return "\n".join(lines)
