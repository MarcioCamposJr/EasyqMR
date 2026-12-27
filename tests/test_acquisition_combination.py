from dataclasses import replace

import numpy as np
import pytest

from easyqmr.application.acquisitions import (
    combine_acquisitions,
    combine_datasets,
    edit_parameters,
    import_acquisitions,
    parameter_rows,
    validate_combination,
)
from easyqmr.application.fitting import fit_acquisition
from easyqmr.application.project import ObjectKind, Project
from easyqmr.core.acquisition import Acquisition
from easyqmr.io.project import load_project, save_project


def individual_echoes(series):
    return [
        Acquisition(series.data[..., i], series.affine, {"EchoTime": np.array([te])})
        for i, te in enumerate(series.echo_times_ms)
    ]


def test_individually_imported_echoes_combine_into_the_same_quantitative_maps(series, tmp_path):
    project = Project()
    echoes = individual_echoes(series)
    original = import_acquisitions(project, echoes, [f"Echo {i}" for i in range(len(echoes))])
    combined = combine_datasets(project, [node.id for node in original], "T2 protocol")
    np.testing.assert_array_equal(combined.payload.data, series.data)
    np.testing.assert_array_equal(combined.payload.parameters["EchoTime"], series.echo_times_ms)
    fit = fit_acquisition(combined.payload, "mono_t2")
    assert np.isfinite(fit.result.t2_ms).all()
    assert len(combined.parents) == len(echoes)
    revised = edit_parameters(echoes[0], [{"EchoTime": 12}])
    project.revise(original[0].id, revised, "edit protocol")
    assert project.is_stale(combined.id)
    np.testing.assert_array_equal(combined.payload.parameters["EchoTime"], series.echo_times_ms)
    restored = load_project(save_project(project, tmp_path / "combined.easyqmr"))
    np.testing.assert_array_equal(restored.get(combined.id).payload.data, series.data)
    assert restored.is_stale(combined.id)


def test_batch_combination_keeps_inputs_and_explicit_observation_order(series):
    echoes = individual_echoes(series)
    order = [(i, 0) for i in reversed(range(len(echoes)))]
    project = Project()
    nodes = import_acquisitions(
        project, echoes, [f"Echo {i}" for i in range(len(echoes))], combine=True, order=order
    )
    assert len(nodes) == len(echoes) + 1
    np.testing.assert_array_equal(nodes[-1].payload.data, series.data[..., ::-1])
    np.testing.assert_array_equal(
        nodes[-1].payload.parameters["EchoTime"], series.echo_times_ms[::-1]
    )
    assert nodes[-1].payload.metadata["ObservationSources"][0]["label"] == f"Echo {len(echoes) - 1}"


@pytest.mark.parametrize("model", ["mono_t2", "mono_t2star"])
@pytest.mark.parametrize(
    "key", ["RepetitionTime", "FlipAngle", "BValue", "InversionTime", "TriggerTime", "SpinLockTime"]
)
def test_missing_parameter_does_not_hide_conflicting_known_values(series, model, key):
    echoes = individual_echoes(series)
    for i in (0, 2):
        echoes[i] = replace(echoes[i], parameters={**echoes[i].parameters, key: [10 + i]})
    combined = combine_acquisitions(echoes)
    with pytest.raises(ValueError, match="requires constant"):
        fit_acquisition(combined, model)
    rows = parameter_rows(combined)
    rows[2][key] = 10
    corrected = edit_parameters(combined, rows)
    assert key not in corrected.parameters
    assert np.isfinite(fit_acquisition(corrected, model).result.t2_ms).all()


def test_invalid_observation_rows_cannot_bypass_protocol_validation(series):
    source = Acquisition.from_echo_series(series)
    rows = [{"RepetitionTime": "unknown"}] * source.observation_count
    with pytest.raises(ValueError, match="RepetitionTime"):
        replace(source, metadata={"ObservationParameters": rows}).echo_series()


def test_partial_parameters_are_preserved_without_guessing_missing_values(series):
    echoes = individual_echoes(series)[:3]
    echoes[1] = replace(echoes[1], parameters={})
    combined = combine_acquisitions(echoes)
    assert "EchoTime" not in combined.parameters
    rows = parameter_rows(combined)
    assert rows == [{"EchoTime": 10}, {}, {"EchoTime": 60}]
    with pytest.raises(ValueError, match="echo times"):
        combined.echo_series()
    rows[1]["EchoTime"] = 30
    updated = edit_parameters(combined, rows)
    np.testing.assert_array_equal(updated.parameters["EchoTime"], [10, 30, 60])
    assert updated.data is combined.data
    assert "EchoTime" not in combined.parameters


def test_geometry_mismatch_rejects_the_whole_batch_without_publishing_partial_inputs(series):
    echoes = individual_echoes(series)[:2]
    moved = echoes[1].affine.copy()
    moved[0, 3] += 2
    echoes[1] = replace(echoes[1], affine=moved)
    project = Project()
    with pytest.raises(ValueError, match="geometry"):
        import_acquisitions(project, echoes, ["A", "B"], combine=True)
    assert project.items(ObjectKind.DATASET) == []
    assert len(import_acquisitions(project, echoes, ["A", "B"])) == 2


@pytest.mark.parametrize("difference", ["shape", "spacing", "translation", "orientation"])
def test_geometry_errors_identify_inputs_and_explain_why_a_shared_roi_is_unsafe(difference):
    reference = Acquisition(np.zeros((4, 5, 6)), np.diag([0.8, 0.8, 2.2, 1]))
    affine = reference.affine.copy()
    data = reference.data
    if difference == "shape":
        data = data[:, :, :3]
    elif difference == "spacing":
        affine[2, 2] = 1.17
    elif difference == "translation":
        affine[0, 3] = 12
    else:
        angle = np.deg2rad(5)
        rotation = np.array(
            [[np.cos(angle), -np.sin(angle), 0], [np.sin(angle), np.cos(angle), 0], [0, 0, 1]]
        )
        affine[:3, :3] = rotation @ affine[:3, :3]
    other = Acquisition(data, affine)
    with pytest.raises(ValueError) as raised:
        validate_combination([reference, other], ["Reference.nii.gz", "Other.nii.gz"])
    message = str(raised.value)
    assert "Reference.nii.gz" in message and "Other.nii.gz" in message
    assert "4 × 5 × 6" in message and "spacing 0.8 × 0.8 × 2.2 mm" in message
    assert "Import them separately" in message and "registration and resampling" in message
    if difference == "shape":
        assert "4 × 5 × 3" in message
        assert "Grid corner displacement" not in message
    elif difference == "translation":
        assert "RAS origin (12, 0, 0) mm" in message
        assert "up to 12 mm" in message
    else:
        assert "Grid corner displacement" in message


def test_geometry_error_uses_source_names_when_labels_are_unavailable(series, tmp_path):
    first, second = individual_echoes(series)[:2]
    moved = second.affine.copy()
    moved[2, 3] += 2
    first = replace(first, sources=(tmp_path / "first.nii.gz",))
    second = replace(second, affine=moved, sources=(tmp_path / "second.nii.gz",))
    with pytest.raises(ValueError, match="second.nii.gz"):
        combine_acquisitions([first, second])


@pytest.mark.parametrize("value", ["not a number", "NaN", "inf", -1])
def test_invalid_parameters_do_not_mutate_originals(series, value):
    acquisition = individual_echoes(series)[0]
    with pytest.raises(ValueError):
        edit_parameters(acquisition, [{"EchoTime": value}])
    np.testing.assert_array_equal(acquisition.parameters["EchoTime"], [10])


def test_combination_cannot_omit_or_duplicate_an_observation(series):
    with pytest.raises(ValueError, match="exactly once"):
        combine_acquisitions(individual_echoes(series)[:2], order=[(0, 0), (0, 0)])


@pytest.mark.parametrize("identity", ["StudyInstanceUID", "FrameOfReferenceUID"])
def test_dicoms_with_different_study_or_frame_identity_are_not_combined(series, identity):
    first, second = individual_echoes(series)[:2]
    first = replace(first, metadata={identity: "first"})
    second = replace(second, metadata={identity: "second"})
    with pytest.raises(ValueError, match=identity):
        combine_acquisitions([first, second])
