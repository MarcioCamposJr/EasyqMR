"""Compact Qt workstation shell with dockable acquisition and inspection panels."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabBar,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from easyqmr.core.models import MODELS
from easyqmr.ui.object_browser import ObjectBrowser
from easyqmr.ui.vtk_chart import DecayViewer, DistributionViewer
from easyqmr.ui.vtk_image import ImageViewer


def label(text, name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


class WorkspaceView(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("workspace")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("header")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(12, 7, 12, 7)
        header_row.addWidget(label("EasyqMR", "brand"))
        header_row.addWidget(label("QUANTITATIVE MRI", "subtitle"))
        header_row.addStretch()
        header_row.addWidget(label("RESEARCH", "badge"))
        self.demo_button = QPushButton("Demo")
        self.demo_button.clicked.connect(controller.open_demo)
        self.run_button = QPushButton("Fit T2")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(controller.run_analysis)
        self.export_button = QPushButton("Export…")
        self.export_button.clicked.connect(controller.export_results)
        for widget in [self.demo_button, self.run_button, self.export_button]:
            header_row.addWidget(widget)
        layout.addWidget(header)
        self.workspace_tabs = QTabBar()
        self.workspace_tabs.setExpanding(False)
        for title in ("Image Preparation", "Quantification", "Quantitative Analysis"):
            self.workspace_tabs.addTab(title)
        self.workspace_tabs.currentChanged.connect(
            lambda index: controller.project_actions.switch_stage(index)
        )
        layout.addWidget(self.workspace_tabs)

        tools = QHBoxLayout()
        tools.setContentsMargins(10, 8, 10, 8)
        self.tool_group = QButtonGroup(self)
        self.tool_buttons = {}
        for name, text, shortcut in [
            ("cursor", "Cursor", "I"),
            ("pan", "Pan", "H"),
            ("zoom", "Zoom", "Z"),
            ("window", "Window / level", "W"),
        ]:
            button = QPushButton(text)
            button.setCheckable(True)
            button.setChecked(name == "cursor")
            button.setShortcut(shortcut)
            button.setToolTip(f"{text} ({shortcut})")
            button.clicked.connect(lambda checked, mode=name: controller.set_interaction_mode(mode))
            self.tool_group.addButton(button)
            self.tool_buttons[name] = button
            tools.addWidget(button)
        self.reset_button = QPushButton("Fit view")
        self.reset_button.setShortcut("F")
        self.reset_button.setToolTip("Reset image framing (F)")
        self.reset_button.clicked.connect(controller.reset_views)
        tools.addWidget(self.reset_button)
        self.levels_button = QPushButton("Auto levels")
        self.levels_button.setToolTip("Restore automatic display levels without changing the data")
        self.levels_button.clicked.connect(controller.reset_levels)
        tools.addWidget(self.levels_button)
        tools.addStretch()
        self.layout_combo = QComboBox()
        self.layout_combo.addItems(
            ["Side by side", "Source only", "Map only", "Three planes + map"]
        )
        self.layout_combo.currentIndexChanged.connect(
            lambda index: controller.project_actions.apply_layout(index)
        )
        tools.addWidget(self.layout_combo)
        self.map_combo = QComboBox()
        self.map_combo.addItems(["T2 (ms)", "Fit quality R²", "Residual RMSE", "Fit status"])
        self.map_combo.currentIndexChanged.connect(controller.render)
        tools.addWidget(self.map_combo)
        layout.addLayout(tools)

        self.image_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.source_view = ImageViewer("Source signal")
        self.map_view = ImageViewer("Quantitative map")
        self.plane_j_view = ImageViewer("Source plane J")
        self.plane_i_view = ImageViewer("Source plane I")
        self.source_column = QSplitter(Qt.Orientation.Vertical)
        self.map_column = QSplitter(Qt.Orientation.Vertical)
        self.source_column.addWidget(self.source_view)
        self.source_column.addWidget(self.plane_j_view)
        self.map_column.addWidget(self.map_view)
        self.map_column.addWidget(self.plane_i_view)
        self.image_splitter.addWidget(self.source_column)
        self.image_splitter.addWidget(self.map_column)
        for viewer in [self.source_view, self.map_view]:
            viewer.voxel_clicked.connect(controller.select_voxel)
            viewer.slice_step.connect(controller.step_slice)
            viewer.rectangle_selected.connect(
                lambda *points: controller.project_actions.rectangle(*points)
            )
        for viewer, axis in [(self.plane_i_view, 0), (self.plane_j_view, 1)]:
            viewer.voxel_clicked.connect(
                lambda x, y, a=axis: controller.select_plane_voxel(a, x, y)
            )
            viewer.slice_step.connect(lambda step, a=axis: controller.step_plane(a, step))
            viewer.rectangle_selected.connect(
                lambda *points, a=axis: controller.project_actions.rectangle(*points, axis=a)
            )
        self.source_view.camera_changed.connect(self.map_view.apply_camera)
        self.map_view.camera_changed.connect(self.source_view.apply_camera)
        for viewer in (self.source_view, self.map_view, self.plane_i_view, self.plane_j_view):
            viewer.maximize_requested.connect(
                lambda target: controller.project_actions.maximize_viewer(target)
            )
        layout.addWidget(self.image_splitter, 1)
        navigation = QHBoxLayout()
        navigation.setContentsMargins(12, 10, 12, 8)
        self.slice_label = label("Slice —", "muted")
        navigation.addWidget(self.slice_label)
        self.slice_slider = QSlider(Qt.Orientation.Horizontal)
        self.slice_slider.setRange(0, 0)
        self.slice_slider.valueChanged.connect(controller._slice_changed)
        navigation.addWidget(self.slice_slider, 1)
        self.echo_combo = QComboBox()
        self.echo_combo.currentIndexChanged.connect(controller.render)
        navigation.addWidget(self.echo_combo)
        layout.addLayout(navigation)
        self.orientation_label = label("Acquisition planes · original geometry", "muted")
        self.orientation_label.setContentsMargins(12, 0, 12, 8)
        layout.addWidget(self.orientation_label)
        self._build_acquisition_dock(controller)
        self._build_inspection_dock(controller)
        self._build_output_dock(controller)

    def _build_acquisition_dock(self, controller):
        self.acquisition_dock = QDockWidget("Inputs", controller)
        self.acquisition_dock.setObjectName("acquisitionDock")
        self.acquisition_dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        content = QWidget()
        content.setObjectName("dockContent")
        content.setMinimumWidth(255)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.nifti_button = QPushButton("Open NIfTI dataset")
        self.dicom_button = QPushButton("Open DICOM series")
        self.nifti_button.clicked.connect(controller.open_nifti)
        self.dicom_button.clicked.connect(controller.open_dicom)
        layout.addWidget(self.nifti_button)
        layout.addWidget(self.dicom_button)
        self.source_label = label("No acquisition loaded", "muted")
        self.source_label.setWordWrap(True)
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.source_label)
        self.input_browser = ObjectBrowser()
        self.input_browser.currentItemChanged.connect(
            lambda *_: controller.project_actions.selected(self.input_browser)
        )
        self.input_browser.itemSelectionChanged.connect(controller._update_controls)
        self.input_browser.customContextMenuRequested.connect(
            lambda point: controller.project_actions.context_menu(self.input_browser, point)
        )
        layout.addWidget(self.input_browser, 2)
        tabs = QTabWidget()
        data_tab = QWidget()
        data_layout = QVBoxLayout(data_tab)
        data_layout.setContentsMargins(3, 12, 3, 10)
        self.metadata = label("Load an acquisition to review echoes and geometry.", "muted")
        self.metadata.setWordWrap(True)
        data_layout.addWidget(self.metadata)
        self.protocol_button = QPushButton("Edit acquisition parameters…")
        self.protocol_button.clicked.connect(lambda: controller.project_actions.edit_protocol())
        data_layout.addWidget(self.protocol_button)
        data_layout.addStretch()
        tabs.addTab(data_tab, "Data")

        self.parameter_panel = QWidget()
        parameter_layout = QVBoxLayout(self.parameter_panel)
        parameter_layout.setContentsMargins(3, 12, 3, 10)
        parameter_layout.addWidget(label("MODEL BUILDER", "section"))
        self.model_combo = QComboBox()
        for key, model in MODELS.items():
            self.model_combo.addItem(model.name, key)
        self.model_combo.currentIndexChanged.connect(controller.model_changed)
        parameter_layout.addWidget(self.model_combo)
        self.equation_label = label(MODELS["mono_t2"].equation, "muted")
        self.equation_label.setWordWrap(True)
        parameter_layout.addWidget(self.equation_label)
        self.confirm_sequence = QCheckBox("Multi-echo spin-echo\nconfirmed for T2")
        self.confirm_sequence.setToolTip("Check the acquisition protocol. T2* is not T2.")
        self.confirm_sequence.toggled.connect(controller._update_controls)
        parameter_layout.addWidget(self.confirm_sequence)
        form = QFormLayout()
        form.setSpacing(10)
        self.min_t2 = self._number(0.001, 1e6, 0.1, " ms", 3)
        self.max_t2 = self._number(0.002, 1e7, 5000, " ms", 1)
        self.threshold = self._number(0, 1e12, 0, "", 3)
        form.addRow("Minimum time", self.min_t2)
        form.addRow("Maximum time", self.max_t2)
        form.addRow("Signal threshold", self.threshold)
        self.solver_combo = QComboBox()
        for name, loss in [
            ("Nonlinear least squares", "linear"),
            ("Robust soft L1", "soft_l1"),
            ("Robust Huber", "huber"),
        ]:
            self.solver_combo.addItem(name, loss)
        self.solver_combo.currentIndexChanged.connect(controller.invalidate)
        form.addRow("Solver", self.solver_combo)
        self.max_evaluations = QSpinBox()
        self.max_evaluations.setRange(10, 100000)
        self.max_evaluations.setValue(2000)
        self.max_evaluations.valueChanged.connect(controller.invalidate)
        form.addRow("Max. evaluations", self.max_evaluations)
        self.initial_time = self._number(0, 1e7, 0, " ms", 2)
        self.initial_time.setSpecialValueText("Automatic")
        self.initial_s0 = self._number(0, 1e12, 0, "", 2)
        self.initial_s0.setSpecialValueText("Automatic")
        self.robust_scale = self._number(0.001, 1, 0.05, "", 3)
        self.robust_scale.setToolTip(
            "Robust loss scale as a fraction of each voxel's maximum signal"
        )
        form.addRow("Initial time", self.initial_time)
        form.addRow("Initial S0", self.initial_s0)
        form.addRow("Robust scale", self.robust_scale)
        parameter_layout.addLayout(form)
        hint = label(
            "Bounds constrain fitting. They are not normal tissue reference ranges.", "muted"
        )
        hint.setWordWrap(True)
        parameter_layout.addWidget(hint)
        self.probe_button = QPushButton("Test selected voxel")
        self.roi_probe_button = QPushButton("Test mean ROI signal")
        self.probe_button.clicked.connect(lambda: controller.probe_fit(False))
        self.roi_probe_button.clicked.connect(lambda: controller.probe_fit(True))
        parameter_layout.addWidget(self.probe_button)
        parameter_layout.addWidget(self.roi_probe_button)
        parameter_layout.addStretch()
        tabs.addTab(self.parameter_panel, "Model")

        region_tab = QWidget()
        region_layout = QVBoxLayout(region_tab)
        region_layout.setContentsMargins(3, 12, 3, 10)
        self.mask_label = label("Region: full volume", "muted")
        self.mask_label.setWordWrap(True)
        region_layout.addWidget(self.mask_label)
        self.mask_button = QPushButton("Import binary mask")
        self.clear_mask_button = QPushButton("Use full volume")
        self.mask_button.clicked.connect(controller.open_mask)
        self.clear_mask_button.clicked.connect(controller.clear_mask)
        region_layout.addWidget(self.mask_button)
        region_layout.addWidget(self.clear_mask_button)
        self.preparation_tools = QWidget()
        prep = QVBoxLayout(self.preparation_tools)
        prep.setContentsMargins(0, 6, 0, 0)
        self.threshold_lower = self._number(-1e12, 1e12, 1, "", 3)
        self.threshold_upper = self._number(-1e12, 1e12, 1000, "", 3)
        # Threshold controls do not change an existing fitting configuration.
        self.threshold_lower.valueChanged.disconnect()
        self.threshold_upper.valueChanged.disconnect()
        bounds = QFormLayout()
        bounds.addRow("Lower signal", self.threshold_lower)
        bounds.addRow("Upper signal", self.threshold_upper)
        prep.addLayout(bounds)
        self.create_threshold_button = QPushButton("Create threshold ROI")
        self.create_threshold_button.clicked.connect(
            lambda: controller.project_actions.create_threshold()
        )
        prep.addWidget(self.create_threshold_button)
        self.region_scope = QComboBox()
        self.region_scope.addItems(["Current slice", "All slices"])
        prep.addWidget(self.region_scope)
        self.rectangle_button = QPushButton("Draw rectangle ROI")
        self.rectangle_button.clicked.connect(lambda: controller.set_interaction_mode("rectangle"))
        prep.addWidget(self.rectangle_button)
        self.mask_edit_buttons = {}
        for operation, text in [
            ("dilate", "Dilate (1 voxel)"),
            ("erode", "Erode (1 voxel)"),
            ("fill holes", "Fill holes"),
            ("undo", "Undo edit"),
            ("redo", "Redo edit"),
        ]:
            button = QPushButton(text)
            button.clicked.connect(
                lambda checked=False, action=operation: controller.project_actions.edit_mask(action)
            )
            prep.addWidget(button)
            self.mask_edit_buttons[operation] = button
        region_layout.addWidget(self.preparation_tools)
        hint = label("The mask must match the acquisition matrix and geometry.", "muted")
        hint.setWordWrap(True)
        region_layout.addWidget(hint)
        region_layout.addStretch()
        tabs.addTab(region_tab, "Region")
        self.acquisition_tabs = tabs
        layout.addWidget(tabs, 1)
        self.analysis_tools = QWidget()
        analysis_layout = QVBoxLayout(self.analysis_tools)
        analysis_layout.setContentsMargins(0, 4, 0, 4)
        note = label(
            "Select maps and regions in Inputs. With no ROI selected, "
            "analysis uses the full valid volume.",
            "muted",
        )
        note.setWordWrap(True)
        analysis_layout.addWidget(note)
        self.analyze_button = QPushButton("Compute ROI statistics")
        self.analyze_button.clicked.connect(lambda: controller.project_actions.analyze())
        self.export_statistics_button = QPushButton("Export statistics CSV…")
        self.export_statistics_button.clicked.connect(
            lambda: controller.project_actions.export_statistics()
        )
        self.import_map_button = QPushButton("Import quantitative map…")
        self.import_map_button.clicked.connect(lambda: controller.project_actions.import_map())
        for button in (self.analyze_button, self.export_statistics_button, self.import_map_button):
            analysis_layout.addWidget(button)
        layout.addWidget(self.analysis_tools)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.cancel_button = QPushButton("Cancel processing")
        self.cancel_button.clicked.connect(controller.cancel_task)
        self.cancel_button.hide()
        layout.addWidget(self.cancel_button)
        note = label("Research software. Clinical validation pending.", "muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        self.acquisition_dock.setWidget(scroll)
        controller.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.acquisition_dock)

    def _build_inspection_dock(self, controller):
        self.inspection_dock = QDockWidget("Quantitative inspection", controller)
        self.inspection_dock.setObjectName("inspectionDock")
        tabs = QTabWidget()
        self.inspection_tabs = tabs
        self.decay_view = DecayViewer()
        self.decay_view.observation_selected.connect(
            lambda index: self.echo_combo.setCurrentIndex(index)
        )
        self.residual_view = DecayViewer(residuals=True)
        self.residual_view.observation_selected.connect(
            lambda index: self.echo_combo.setCurrentIndex(index)
        )
        quality = QWidget()
        quality_layout = QVBoxLayout(quality)
        quality_layout.setContentsMargins(12, 8, 12, 0)
        summary = QHBoxLayout()
        self.metric_labels = []
        for title in ["Acquisition", "Valid fits", "Median time"]:
            summary.addWidget(label(title + ":", "muted"))
            value = label("—")
            self.metric_labels.append(value)
            summary.addWidget(value)
            summary.addSpacing(16)
        summary.addStretch()
        quality_layout.addLayout(summary)
        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        quality_layout.addWidget(self.report_view)
        tabs.addTab(self.decay_view, "Voxel signal")
        tabs.addTab(self.residual_view, "Residuals")
        tabs.addTab(quality, "Quality control")
        self.distribution_view = DistributionViewer()
        tabs.addTab(self.distribution_view, "Distributions")
        self.statistics_page = QWidget()
        statistics_layout = QVBoxLayout(self.statistics_page)
        statistics_layout.setContentsMargins(0, 0, 0, 0)
        self.statistics_table = QTableWidget()
        self.statistics_table.setEditTriggers(self.statistics_table.EditTrigger.NoEditTriggers)
        statistics_layout.addWidget(self.statistics_table)
        tabs.addTab(self.statistics_page, "ROI statistics")
        self.inspection_dock.setWidget(tabs)
        controller.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.inspection_dock)
        controller.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        controller.resizeDocks([self.acquisition_dock], [285], Qt.Orientation.Horizontal)
        controller.resizeDocks([self.inspection_dock], [250], Qt.Orientation.Vertical)

    def _build_output_dock(self, controller):
        self.output_dock = QDockWidget("Outputs · Segmentations", controller)
        self.output_dock.setObjectName("outputDock")
        self.output_browser = ObjectBrowser()
        self.output_browser.currentItemChanged.connect(
            lambda *_: controller.project_actions.selected(self.output_browser)
        )
        self.output_browser.customContextMenuRequested.connect(
            lambda point: controller.project_actions.context_menu(self.output_browser, point)
        )
        self.output_dock.setWidget(self.output_browser)
        controller.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.output_dock)
        controller.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        controller.resizeDocks([self.output_dock], [245], Qt.Orientation.Horizontal)

    def _number(self, minimum, maximum, value, suffix, decimals):
        widget = QDoubleSpinBox()
        widget.setDecimals(decimals)
        widget.setRange(minimum, maximum)
        widget.setValue(value)
        widget.setSuffix(suffix)
        widget.valueChanged.connect(self.controller.invalidate)
        return widget

    def shutdown(self):
        for viewer in [
            self.source_view,
            self.map_view,
            self.plane_i_view,
            self.plane_j_view,
            self.decay_view,
            self.residual_view,
            self.distribution_view,
        ]:
            viewer.shutdown()
