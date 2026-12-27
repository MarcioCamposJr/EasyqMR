from dataclasses import replace

import nibabel as nib
import numpy as np
import pytest
from qt_helpers import wait_task

from easyqmr.application.acquisitions import parameter_rows
from easyqmr.application.analysis import analyze
from easyqmr.application.project import ObjectKind
from easyqmr.core.acquisition import Acquisition


def set_field(dialog, key, value):
    dialog.fields[key].setText(str(value))
    dialog.fields[key].textEdited.emit(str(value))


def test_large_editor_edits_each_image_and_preserves_values_on_other_tabs(qt_app, series):
    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    acquisition = Acquisition.from_echo_series(series)
    dialog = AcquisitionEditor([acquisition], ["Echo series"])
    assert dialog.width() >= 1000
    assert dialog.image_list.count() == len(series.echo_times_ms)
    assert [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())] == [
        "Relaxometry",
        "Diffusion",
        "Time series",
        "Original metadata",
    ]
    dialog.image_list.setCurrentRow(1)
    set_field(dialog, "EchoTime", "35")
    dialog.tabs.setCurrentIndex(1)
    set_field(dialog, "BValue", "800")
    dialog.image_list.setCurrentRow(0)
    assert float(dialog.fields["EchoTime"].text()) == 10
    dialog.image_list.setCurrentRow(1)
    assert float(dialog.fields["EchoTime"].text()) == 35
    assert float(dialog.fields["BValue"].text()) == 800
    dialog.accept()
    updated = dialog.edited_acquisitions[0]
    np.testing.assert_array_equal(updated.parameters["EchoTime"], [10, 35, 60, 90, 120])
    assert "BValue" not in updated.parameters
    assert parameter_rows(updated)[1]["BValue"] == 800
    np.testing.assert_array_equal(acquisition.parameters["EchoTime"], series.echo_times_ms)
    assert updated.data is acquisition.data
    dialog.close()


def test_import_metadata_table_filters_fields_and_values_for_the_selected_dataset(qt_app, series):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    acquisition = Acquisition(series.data[..., 0], series.affine)
    first = replace(
        acquisition,
        metadata={"SeriesDescription": "Cérebro", "Frames": [{"EchoTime": 10, "Position": [0, 1]}]},
    )
    second = replace(acquisition, metadata={"SeriesDescription": "Reference"})
    dialog = AcquisitionEditor(
        [first, second, acquisition], ["First", "Second", "Empty"], mode="import"
    )
    dialog.tabs.setCurrentWidget(dialog.metadata_page)
    dialog.show()
    qt_app.processEvents()
    search = dialog.metadata_search
    model = dialog.metadata_view.model()
    assert model.rowCount() == 3

    search.setText("frames[0].echotime")
    assert model.rowCount() == 1
    assert model.index(0, 1).data() == "10"
    search.setText("CÉREBRO")
    assert model.rowCount() == 1
    assert model.index(0, 0).data() == "SeriesDescription"
    search.setFocus()
    QTest.keyClick(search, Qt.Key.Key_Return)
    assert dialog.isVisible()

    dialog.image_list.setCurrentRow(1)
    assert model.rowCount() == 0
    search.clear()
    assert model.rowCount() == 1
    assert model.index(0, 1).data() == "Reference"
    dialog.image_list.setCurrentRow(2)
    assert model.rowCount() == 0
    dialog.close()


def test_editor_rejects_invalid_values_and_geometry_until_corrected(qt_app, series):
    from PySide6.QtWidgets import QDialog

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    first = Acquisition.from_echo_series(series)
    moved = first.affine.copy()
    moved[0, 3] += 1
    dialog = AcquisitionEditor(
        [first, replace(first, affine=moved)], ["First", "Moved"], mode="import"
    )
    set_field(dialog, "EchoTime", "NaN")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert "finite" in dialog.error_label.text()
    set_field(dialog, "EchoTime", 10)
    dialog.combine_check.setChecked(True)
    dialog.accept()
    assert "geometry" in dialog.error_label.text()
    assert dialog.edited_acquisitions is None
    dialog.combine_check.setChecked(False)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


@pytest.mark.parametrize("mode", ["import", "combine"])
def test_incompatible_geometry_is_visible_before_accepting_and_separate_import_still_works(
    qt_app, series, mode
):
    from PySide6.QtWidgets import QDialog, QDialogButtonBox

    from easyqmr.application.acquisitions import import_acquisitions
    from easyqmr.application.project import Project
    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    first = Acquisition.from_echo_series(series)
    moved = first.affine.copy()
    moved[2, 3] += 20
    second = replace(first, affine=moved)
    dialog = AcquisitionEditor([first, second], ["First", "Moved"], mode=mode)
    assert not dialog.compatibility_label.isHidden()
    assert "First" in dialog.compatibility_label.text()
    assert "Moved" in dialog.compatibility_label.text()
    assert "up to 20 mm" in dialog.compatibility_label.text()
    assert "spacing" in dialog.image_info.text()
    assert not dialog.combine_check.isEnabled()
    save = dialog.buttons.button(QDialogButtonBox.StandardButton.Save)
    assert save.isEnabled() == (mode == "import")
    if mode == "import":
        assert not dialog.combine
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        project = Project()
        nodes = import_acquisitions(
            project, dialog.edited_acquisitions, dialog.labels, combine=dialog.combine
        )
        assert len(nodes) == 2
        np.testing.assert_array_equal(nodes[1].payload.affine, moved)
        assert nodes[0].payload.metadata["ImportGroup"] == nodes[1].payload.metadata["ImportGroup"]
    else:
        dialog.accept()
        assert dialog.edited_acquisitions is None
        assert "geometry" in dialog.error_label.text()
    dialog.close()


def test_image_order_can_be_changed_without_reassigning_its_parameters(qt_app, series):
    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    dialog = AcquisitionEditor([Acquisition.from_echo_series(series)], ["Echoes"], mode="combine")
    dialog.image_list.setCurrentRow(1)
    dialog.up_button.click()
    assert dialog.observation_order[:2] == [(0, 1), (0, 0)]
    assert float(dialog.fields["EchoTime"].text()) == 30
    dialog.accept()
    np.testing.assert_array_equal(
        dialog.edited_acquisitions[0].parameters["EchoTime"], series.echo_times_ms
    )
    dialog.close()


def test_combining_imported_single_images_then_fitting_preserves_the_originals(
    desktop_window, series, monkeypatch
):
    from PySide6.QtCore import QItemSelectionModel, Qt
    from PySide6.QtWidgets import QDialog, QTreeWidgetItemIterator

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    window = desktop_window
    ids = []
    for i in range(3):
        window.set_acquisition(Acquisition(series.data[..., i], series.affine), f"Echo {i + 1}")
        ids.append(window.workspace.dataset_id)
    window.view.workspace_tabs.setCurrentIndex(1)
    browser = window.view.reference_browser
    iterator = QTreeWidgetItemIterator(browser)
    while iterator.value():
        item = iterator.value()
        if item.data(0, Qt.ItemDataRole.UserRole) in ids:
            browser.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.Select)
        iterator += 1
    assert window.view.combine_button.isEnabled()

    def review(dialog):
        assert dialog.mode == "combine"
        for index, rows in enumerate(dialog.drafts):
            rows[0]["EchoTime"] = float(series.echo_times_ms[index])
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AcquisitionEditor, "exec", review)
    window.project_actions.combine_selected(browser=browser)
    wait_task(window)
    acquisition = window.workspace.acquisition
    assert acquisition.observation_count == 3
    assert browser.object_ids() == [window.workspace.dataset_id]
    assert not window.view.combine_button.isEnabled()
    np.testing.assert_array_equal(acquisition.data, series.data[..., :3])
    assert len(window.workspace.project.get(window.workspace.dataset_id).parents) == 3
    assert all(window.workspace.project.get(key).payload.parameters == {} for key in ids)
    window.view.confirm_sequence.setChecked(True)
    window.run_analysis()
    wait_task(window)
    assert window.workspace.analysis.result.summary()["status_counts"]["valid"] == np.prod(
        series.shape
    )


def test_protocol_dialog_creates_a_revision_and_marks_existing_maps_outdated(
    desktop_window, series, monkeypatch
):
    from PySide6.QtWidgets import QDialog

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    window = desktop_window
    window.set_series(series, "Dataset")
    window._analysis_ready(analyze(series))
    run = window.workspace.run_id
    dataset = window.workspace.dataset_id

    def edit(dialog):
        set_field(dialog, "EchoTime", 12)
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AcquisitionEditor, "exec", edit)
    window.view.protocol_button.click()
    assert window.workspace.project.get(dataset).revision == 2
    assert window.workspace.project.is_stale(run)
    assert len(window.workspace.project.items(ObjectKind.FIT)) == 1
    np.testing.assert_array_equal(window.workspace.acquisition.data, series.data)


@pytest.mark.parametrize("combine", [False, True])
def test_multi_file_import_can_keep_separate_inputs_or_combine_them(
    desktop_window, series, tmp_path, monkeypatch, combine
):
    from PySide6.QtWidgets import QDialog, QFileDialog

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    paths = []
    for i, extension in enumerate((".nii", ".nii.gz")):
        path = tmp_path / f"echo-{i}{extension}"
        image = nib.Nifti1Image(series.data[..., i], series.affine)
        image.header.set_xyzt_units("mm")
        nib.save(image, path)
        paths.append(str(path))

    def select_files(parent, title, directory, file_filter):
        assert parent is desktop_window
        assert file_filter == "NIfTI (*.nii *.nii.gz)"
        return paths, file_filter

    monkeypatch.setattr(QFileDialog, "getOpenFileNames", select_files)

    def review(dialog):
        assert dialog.mode == "import" and dialog.combine
        assert dialog.observation_order == [(0, 0), (1, 0)]
        assert not dialog.combine_check.isHidden()
        assert dialog.combine_check.isEnabled()
        assert dialog.name_label.text() == "Image set name"
        assert dialog.name_edit.text() == "echo"
        if not combine:
            dialog.combine_check.click()
            assert dialog.name_label.text() == "Import group name"
        for index, echo_time in enumerate(series.echo_times_ms[:2]):
            dialog.image_list.setCurrentRow(index)
            set_field(dialog, "EchoTime", echo_time)
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AcquisitionEditor, "exec", review)
    desktop_window.import_nifti_action.trigger()
    wait_task(desktop_window)
    assert len(desktop_window.workspace.project.items(ObjectKind.DATASET)) == (3 if combine else 2)
    if combine:
        np.testing.assert_array_equal(
            desktop_window.workspace.acquisition.data, series.data[..., :2]
        )
        np.testing.assert_array_equal(
            desktop_window.workspace.acquisition.parameters["EchoTime"], [10, 30]
        )


def test_cancelled_import_leaves_the_project_unchanged(desktop_window, nifti_path, monkeypatch):
    from PySide6.QtWidgets import QDialog, QFileDialog

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    monkeypatch.setattr(
        QFileDialog, "getOpenFileNames", lambda *args, **kwargs: ([str(nifti_path)], "")
    )
    monkeypatch.setattr(AcquisitionEditor, "exec", lambda dialog: QDialog.DialogCode.Rejected)
    desktop_window.import_nifti_action.trigger()
    wait_task(desktop_window)
    assert desktop_window.workspace.project.items(ObjectKind.DATASET) == []
    assert not desktop_window.project_actions.dirty


def test_batch_read_failure_does_not_publish_a_partial_import(
    desktop_window, nifti_path, tmp_path, monkeypatch
):
    from PySide6.QtWidgets import QFileDialog

    bad = tmp_path / "bad.nii.gz"
    bad.write_bytes(b"not a NIfTI file")
    monkeypatch.setattr(
        QFileDialog, "getOpenFileNames", lambda *args, **kwargs: ([str(nifti_path), str(bad)], "")
    )
    errors = []
    monkeypatch.setattr(desktop_window, "_show_error", errors.append)
    desktop_window.import_nifti_action.trigger()
    wait_task(desktop_window)
    assert errors
    assert desktop_window.workspace.project.items(ObjectKind.DATASET) == []


def test_copy_technique_parameters_to_selected_images_keeps_other_techniques(qt_app, series):
    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    dialog = AcquisitionEditor([Acquisition.from_echo_series(series)], ["Echoes"])
    set_field(dialog, "RepetitionTime", 3000)
    dialog.drafts[0][1]["BValue"] = 800
    dialog.image_list.selectAll()
    dialog._copy_values(("RepetitionTime",))
    dialog.accept()
    np.testing.assert_array_equal(
        dialog.edited_acquisitions[0].parameters["RepetitionTime"], [3000] * 5
    )
    assert parameter_rows(dialog.edited_acquisitions[0])[1]["BValue"] == 800
    dialog.close()
