"""Compact Qt workstation shell with dockable acquisition and inspection panels."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTableWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from easyqmr.core.models import MODELS
from easyqmr.ui.icons import tool_icon
from easyqmr.ui.object_browser import ObjectBrowser
from easyqmr.ui.processing_panel import ProcessingPanel
from easyqmr.ui.segmentation_panel import SegmentationPanel
from easyqmr.ui.vtk_chart import DecayViewer, DistributionViewer
from easyqmr.ui.vtk_image import ImageViewer


def label(text, name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


class WorkspaceTabs(QTabBar):
    def tabSizeHint(self, index):
        size = super().tabSizeHint(index)
        size.setWidth(max(1, self.width() // max(self.count(), 1)))
        return size


class WorkspaceView(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("workspace")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.workspace_tabs = WorkspaceTabs()
        self.workspace_tabs.setExpanding(True)
        self.workspace_tabs.setUsesScrollButtons(False)
        for title in ("Image Preparation", "Quantification", "Quantitative Analysis"):
            self.workspace_tabs.addTab(title)
        self.workspace_tabs.currentChanged.connect(
            lambda index: controller.project_actions.switch_stage(index)
        )
        layout.addWidget(self.workspace_tabs)

        tools = QHBoxLayout()
        tools.setContentsMargins(6, 4, 6, 4)
        tools.setSpacing(4)
        self.tool_group = QButtonGroup(self)
        self.tool_buttons = {}
        for name, text, shortcut in [
            ("cursor", "Cursor", "I"),
            ("pan", "Pan", "H"),
            ("zoom", "Zoom", "Z"),
            ("window", "Window / level", "W"),
        ]:
            button = self._image_tool(name, text)
            button.setCheckable(True)
            button.setChecked(name == "cursor")
            button.setShortcut(shortcut)
            button.setToolTip(f"{text} ({shortcut})")
            button.clicked.connect(lambda checked, mode=name: controller.set_interaction_mode(mode))
            self.tool_group.addButton(button)
            self.tool_buttons[name] = button
            tools.addWidget(button)
        self.reset_button = self._image_tool("fit", "Fit view")
        self.reset_button.setShortcut("F")
        self.reset_button.setToolTip("Reset image framing (F)")
        self.reset_button.clicked.connect(controller.reset_views)
        tools.addWidget(self.reset_button)
        self.levels_button = self._image_tool("levels", "Auto levels")
        self.levels_button.setToolTip(
            "Auto levels · restore display levels without changing the data"
        )
        self.levels_button.clicked.connect(controller.reset_levels)
        tools.addWidget(self.levels_button)
        tools.addStretch()
        self.layout_combo = QComboBox()
        self.layout_combo.addItems(["Three slices", "Side by side"])
        self.layout_combo.currentIndexChanged.connect(
            lambda index: controller.project_actions.apply_layout(index)
        )
        tools.addWidget(self.layout_combo)
        self.map_combo = QComboBox()
        self.map_combo.currentIndexChanged.connect(controller.render)
        tools.addWidget(self.map_combo)
        layout.addLayout(tools)

        self.image_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.image_splitter.setObjectName("imageSplitter")
        self.image_splitter.setHandleWidth(2)
        self.source_view = ImageViewer("Source", axis=2)
        self.map_view = ImageViewer("Map", axis=2)
        self.plane_j_view = ImageViewer("Source", axis=1)
        self.plane_i_view = ImageViewer("Source", axis=0)
        self.slice_column = QSplitter(Qt.Orientation.Vertical)
        self.slice_column.setObjectName("sliceColumn")
        self.slice_column.setHandleWidth(2)
        self.slice_column.addWidget(self.plane_j_view)
        self.slice_column.addWidget(self.plane_i_view)
        self.slice_column.addWidget(self.map_view)
        self.image_splitter.addWidget(self.source_view)
        self.image_splitter.addWidget(self.slice_column)
        self.image_splitter.setStretchFactor(0, 1)
        self.image_splitter.setStretchFactor(1, 1)
        for viewer in (self.source_view, self.map_view, self.plane_i_view, self.plane_j_view):
            viewer.voxel_clicked.connect(
                lambda x, y, target=viewer: controller.select_plane_voxel(target.plane_axis, x, y)
            )
            viewer.slice_step.connect(
                lambda step, target=viewer: controller.step_plane(target.plane_axis, step)
            )
            viewer.rectangle_selected.connect(
                lambda *points, target=viewer: controller.project_actions.rectangle(
                    *points, axis=target.plane_axis
                )
            )
            viewer.rectangle_preview.connect(
                lambda *points, target=viewer: controller.project_actions.preview_rectangle(
                    target.plane_axis, points
                )
            )
            viewer.rectangle_finished.connect(
                lambda: controller.project_actions.finish_rectangle_preview()
            )
            viewer.plane_changed.connect(controller.render)
            viewer.maximize_requested.connect(
                lambda target: controller.project_actions.maximize_viewer(target)
            )
        self.source_view.camera_changed.connect(
            lambda state: controller.sync_camera(self.source_view, self.map_view, state)
        )
        self.map_view.camera_changed.connect(
            lambda state: controller.sync_camera(self.map_view, self.source_view, state)
        )
        layout.addWidget(self.image_splitter, 1)
        self.orientation_label = label("Acquisition planes · original geometry", "muted")
        self.orientation_label.setObjectName("imageCoordinates")
        self.orientation_label.setContentsMargins(6, 2, 6, 2)
        layout.addWidget(self.orientation_label)
        self._build_acquisition_dock(controller)
        self._build_inspection_dock(controller)
        self._build_output_dock(controller)

    @staticmethod
    def _image_tool(name, description):
        button = QToolButton()
        button.setObjectName("imageTool")
        button.setIcon(tool_icon(name))
        button.setIconSize(QSize(20, 20))
        button.setFixedSize(32, 32)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setAccessibleName(description)
        button.setToolTip(description)
        return button

    def _build_acquisition_dock(self, controller):
        self.acquisition_dock = QDockWidget("Project", controller)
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
        self.import_panel = QWidget()
        layout.addWidget(self.import_panel)
        self.inputs_heading = label("Inputs", "section")
        layout.addWidget(self.inputs_heading)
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
        self.input_browser.setMinimumHeight(self.input_browser.minimumSizeHint().height())
        self.input_browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.input_browser, 2)
        self.data_tabs = QTabWidget()
        data_tab = QWidget()
        data_layout = QVBoxLayout(data_tab)
        data_layout.setContentsMargins(3, 6, 3, 2)
        self.metadata = label("Load an acquisition to review echoes and geometry.", "muted")
        self.metadata.setWordWrap(True)
        data_layout.addWidget(self.metadata)
        data_layout.addWidget(label("Observation", "section"))
        self.echo_combo = QComboBox()
        self.echo_combo.setMinimumContentsLength(12)
        self.echo_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.echo_combo.currentIndexChanged.connect(controller.select_observation)
        data_layout.addWidget(self.echo_combo)
        self.protocol_button = QPushButton("Acquisition parameters…")
        self.protocol_button.clicked.connect(lambda: controller.project_actions.edit_protocol())
        data_layout.addWidget(self.protocol_button)
        self.combine_button = QPushButton("Create image set…")
        self.combine_button.setToolTip("Select two or more datasets in Inputs with Ctrl or Shift")
        self.combine_button.clicked.connect(lambda: controller.project_actions.combine_selected())
        data_layout.addWidget(self.combine_button)
        self.data_tabs.addTab(data_tab, "Data")
        layout.addWidget(self.data_tabs)

        self.mask_controls = QWidget()
        mask_layout = QVBoxLayout(self.mask_controls)
        mask_layout.setContentsMargins(0, 0, 0, 0)
        self.mask_label = label("Region: full volume", "muted")
        self.mask_label.setWordWrap(True)
        self.mask_label.setTextFormat(Qt.TextFormat.PlainText)
        mask_layout.addWidget(self.mask_label)
        self.clear_mask_button = QPushButton("Use full volume")
        self.clear_mask_button.clicked.connect(controller.clear_mask)
        mask_layout.addWidget(self.clear_mask_button)
        layout.addWidget(self.mask_controls)
        self.analysis_tools = QWidget()
        analysis_layout = QVBoxLayout(self.analysis_tools)
        analysis_layout.setContentsMargins(0, 4, 0, 4)
        note = label(
            "Select maps and regions above. With no ROI selected, "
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
        for button in (self.analyze_button, self.export_statistics_button):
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
        scrollbar_width = scroll.verticalScrollBar().sizeHint().width()
        scroll.setMinimumWidth(content.minimumWidth() + scrollbar_width)
        scroll.setWidget(content)
        self.acquisition_dock.setWidget(scroll)
        controller.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.acquisition_dock)

    def add_import_actions(self, project, dicom, nifti):
        layout = QGridLayout(self.import_panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        for action, row, column, span in ((project, 0, 0, 2), (dicom, 1, 0, 1), (nifti, 1, 1, 1)):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setMinimumHeight(44)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            layout.addWidget(button, row, column, 1, span)

    def _build_model_panel(self, controller):
        self.parameter_panel = QScrollArea()
        self.parameter_panel.setWidgetResizable(True)
        content = QWidget()
        self.parameter_panel.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(4)

        protocol = QHBoxLayout()
        self.model_combo = QComboBox()
        for key, model in MODELS.items():
            self.model_combo.addItem(model.name, key)
        self.model_combo.currentIndexChanged.connect(controller.model_changed)
        protocol.addWidget(self.model_combo)
        self.equation_label = label(MODELS["mono_t2"].equation, "muted")
        self.equation_label.setWordWrap(True)
        protocol.addWidget(self.equation_label, 1)
        self.confirm_sequence = QCheckBox(MODELS["mono_t2"].acquisition_confirmation)
        self.confirm_sequence.setToolTip("Check the acquisition protocol. T2* is not T2.")
        self.confirm_sequence.toggled.connect(controller._update_controls)
        protocol.addWidget(self.confirm_sequence)
        layout.addLayout(protocol)

        options = QHBoxLayout()
        bounds = QFormLayout()
        bounds.setSpacing(6)
        self.min_t2 = self._number(0.001, 1e6, 0.1, " ms", 3)
        self.max_t2 = self._number(0.002, 1e7, 5000, " ms", 1)
        for bound in (self.min_t2, self.max_t2):
            bound.setToolTip(
                "Bounds constrain fitting. They are not normal tissue reference ranges."
            )
        self.threshold = self._number(0, 1e12, 0, "", 3)
        self.initial_time = self._number(0, 1e6, 0, " ms", 2)
        self.initial_time.setSpecialValueText("Automatic")
        bounds.addRow("Minimum time", self.min_t2)
        bounds.addRow("Maximum time", self.max_t2)
        bounds.addRow("Signal threshold", self.threshold)
        bounds.addRow("Initial time", self.initial_time)
        options.addLayout(bounds, 1)

        fitting = QFormLayout()
        fitting.setSpacing(6)
        self.solver_combo = QComboBox()
        for name, loss in [
            ("Nonlinear least squares", "linear"),
            ("Robust soft L1", "soft_l1"),
            ("Robust Huber", "huber"),
        ]:
            self.solver_combo.addItem(name, loss)
        self.solver_combo.currentIndexChanged.connect(controller.invalidate)
        self.max_evaluations = QSpinBox()
        self.max_evaluations.setRange(10, 100000)
        self.max_evaluations.setValue(2000)
        self.max_evaluations.valueChanged.connect(controller.invalidate)
        self.initial_s0 = self._number(0, 1e12, 0, "", 2)
        self.initial_s0.setSpecialValueText("Automatic")
        self.robust_scale = self._number(0.001, 1, 0.05, "", 3)
        self.robust_scale.setToolTip(
            "Robust loss scale as a fraction of each voxel's maximum signal"
        )
        fitting.addRow("Solver", self.solver_combo)
        fitting.addRow("Max. evaluations", self.max_evaluations)
        fitting.addRow("Initial S0", self.initial_s0)
        fitting.addRow("Robust scale", self.robust_scale)
        options.addLayout(fitting, 1)
        layout.addLayout(options)

        actions = QHBoxLayout()
        self.probe_button = QPushButton("Test selected voxel")
        self.roi_probe_button = QPushButton("Test mean ROI signal")
        self.probe_button.clicked.connect(lambda: controller.probe_fit(False))
        self.roi_probe_button.clicked.connect(lambda: controller.probe_fit(True))
        actions.addWidget(self.probe_button)
        actions.addWidget(self.roi_probe_button)
        actions.addStretch()
        self.run_button = QPushButton("Fit T2")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(controller.run_analysis)
        actions.addWidget(self.run_button)
        layout.addLayout(actions)
        layout.addStretch()

    def _build_inspection_dock(self, controller):
        self.inspection_dock = QDockWidget("Quantitative inspection", controller)
        self.inspection_dock.setObjectName("inspectionDock")
        tabs = QTabWidget()
        self.inspection_tabs = tabs
        self._build_model_panel(controller)
        tabs.addTab(self.parameter_panel, "Model")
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
        self.segmentation_panel = SegmentationPanel(controller)
        self.processing_panel = ProcessingPanel(controller)
        self.preparation_tabs = QTabWidget()
        self.preparation_tabs.addTab(self.processing_panel, "Processing")
        self.preparation_tabs.addTab(self.segmentation_panel, "Segmentation")
        self.preparation_tabs.currentChanged.connect(controller.cancel_segmentation_preview)
        self.inspection_stack = QStackedWidget()
        self.inspection_stack.addWidget(self.preparation_tabs)
        self.inspection_stack.addWidget(tabs)
        self.inspection_dock.setWidget(self.inspection_stack)
        controller.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.inspection_dock)
        controller.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        controller.resizeDocks([self.acquisition_dock], [285], Qt.Orientation.Horizontal)
        controller.resizeDocks([self.inspection_dock], [310], Qt.Orientation.Vertical)

    def _build_output_dock(self, controller):
        self.output_dock = QDockWidget("Outputs · Segmentations", controller)
        self.output_dock.setObjectName("outputDock")
        self.output_browser = ObjectBrowser()
        self.output_browser.currentItemChanged.connect(
            lambda *_: controller.project_actions.selected(self.output_browser)
        )
        self.output_browser.itemClicked.connect(
            lambda *_: controller.project_actions.selected(self.output_browser)
        )
        self.output_browser.customContextMenuRequested.connect(
            lambda point: controller.project_actions.context_menu(self.output_browser, point)
        )
        self.output_dock.setWidget(self.output_browser)
        controller.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.output_dock)
        controller.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        controller.resizeDocks([self.output_dock], [340], Qt.Orientation.Horizontal)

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
