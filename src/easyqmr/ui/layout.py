"""Compact Qt workstation shell with dockable acquisition and inspection panels."""

from PySide6.QtCore import QSize, Qt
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
from easyqmr.ui.segmentation_panel import RefinementPanel, SegmentationPanel
from easyqmr.ui.vtk_chart import DecayViewer, DistributionViewer
from easyqmr.ui.vtk_image import ImageViewer

SIDEBAR_WIDTH = 320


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
            viewer.roi_selected.connect(
                lambda tool, points, target=viewer: controller.project_actions.draw_roi(
                    tool, points, axis=target.plane_axis
                )
            )
            viewer.roi_preview.connect(
                lambda tool, points, target=viewer: controller.project_actions.preview_roi(
                    tool, points, target.plane_axis
                )
            )
            viewer.roi_finished.connect(lambda: controller.project_actions.finish_roi_preview())
            viewer.plane_changed.connect(controller.clear_roi_draft)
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
        prepared_dock, self.prepared_browser = self._object_dock(
            "Prepared images and masks", "preparedDock", "prepared"
        )
        sidebars = (
            (prepared_dock, self.prepared_browser),
            self._object_dock("Parametric maps", "mapsDock", "maps"),
            self._object_dock("Analysis results", "resultsDock", "results"),
        )
        self.side_docks = (self.acquisition_dock, *(dock for dock, _ in sidebars))
        self.side_browsers = (self.project_browser, *(browser for _, browser in sidebars))
        self.set_sidebar_stage(0)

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
        self.acquisition_dock = self._sidebar("Project", "acquisitionDock")
        content = QFrame()
        content.setObjectName("sidebarContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.import_panel = QWidget()
        layout.addWidget(self.import_panel)
        self.inputs_heading = label("Inputs", "section")
        layout.addWidget(self.inputs_heading)
        self.project_browser = self._object_browser("inputs")
        self.project_browser.setMinimumHeight(self.project_browser.minimumSizeHint().height())
        self.project_browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.project_browser, 2)
        self.project_browser.add_pager(layout)
        divider = QFrame()
        divider.setObjectName("projectDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(divider)
        self.acquisition_details = QWidget()
        data_layout = QVBoxLayout(self.acquisition_details)
        data_layout.setContentsMargins(0, 0, 0, 0)
        data_layout.setSpacing(6)
        data_layout.addWidget(label("Acquisition", "section"))
        self.source_label = label("No acquisition loaded")
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.source_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        data_layout.addWidget(self.source_label)
        self.metadata = label("Load an acquisition to review echoes and geometry.", "muted")
        self.metadata.setWordWrap(True)
        data_layout.addWidget(self.metadata)
        observation = label("Observation", "section")
        self.echo_combo = QComboBox()
        observation.setBuddy(self.echo_combo)
        data_layout.addWidget(observation)
        self.echo_combo.setMinimumContentsLength(12)
        self.echo_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.echo_combo.currentIndexChanged.connect(controller.select_observation)
        data_layout.addWidget(self.echo_combo)
        self.protocol_button = QPushButton(tool_icon("levels"), "Acquisition parameters…")
        self.protocol_button.setObjectName("projectAction")
        self.protocol_button.clicked.connect(lambda: controller.project_actions.edit_protocol())
        data_layout.addWidget(self.protocol_button)
        self.combine_button = QPushButton(tool_icon("image set"), "Create image set…")
        self.combine_button.setObjectName("projectAction")
        self.combine_button.setToolTip("Select two or more datasets in Inputs with Ctrl or Shift")
        self.combine_button.clicked.connect(lambda: controller.project_actions.combine_selected())
        data_layout.addWidget(self.combine_button)
        layout.addWidget(self.acquisition_details)
        self.acquisition_dock.setWidget(content)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(120)
        controller.statusBar().addPermanentWidget(self.progress)
        self.cancel_button = QPushButton("Cancel processing")
        self.cancel_button.clicked.connect(controller.cancel_task)
        controller.statusBar().addPermanentWidget(self.cancel_button)
        self.cancel_button.hide()

    def set_source_label(self, text):
        margins = self.acquisition_dock.widget().layout().contentsMargins()
        width = SIDEBAR_WIDTH - margins.left() - margins.right()
        self.source_label.setText(
            self.source_label.fontMetrics().elidedText(
                " ".join(text.split()), Qt.TextElideMode.ElideRight, width
            )
        )
        self.source_label.setToolTip(text)

    def add_import_actions(self, project, dicom, nifti):
        layout = QHBoxLayout(self.import_panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for action, icon, tooltip in (
            (project, "project", "Open a saved EasyqMR project"),
            (dicom, "dicom", "Import a folder of DICOM images"),
            (nifti, "nifti", "Import NIfTI files (.nii or .nii.gz)"),
        ):
            action.setIcon(tool_icon(icon))
            action.setIconVisibleInMenu(False)
            action.setToolTip(tooltip)
            button = QToolButton()
            button.setObjectName("projectImport")
            button.setProperty("opensProject", action is project)
            button.setDefaultAction(action)
            button.setIconSize(QSize(20, 20))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setMinimumHeight(54)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            layout.addWidget(button, 1)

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
        self.mask_label = label("Region: full volume", "muted")
        self.mask_label.setWordWrap(True)
        self.mask_label.setTextFormat(Qt.TextFormat.PlainText)
        self.clear_mask_button = QPushButton("Use full volume")
        self.clear_mask_button.clicked.connect(controller.clear_mask)
        region = QHBoxLayout()
        region.addWidget(self.mask_label, 1)
        region.addWidget(self.clear_mask_button)
        layout.addLayout(region)
        layout.addStretch()

    def _build_inspection_dock(self, controller):
        self.inspection_dock = QDockWidget("Quantitative inspection", controller)
        self.inspection_dock.setObjectName("inspectionDock")
        self.inspection_dock.setAllowedAreas(Qt.DockWidgetArea.BottomDockWidgetArea)
        tabs = QTabWidget()
        self.inspection_tabs = tabs
        self._build_model_panel(controller)
        tabs.addTab(self.parameter_panel, "Model")
        self._build_reference_tab(controller)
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
        self.refinement_panel = RefinementPanel(controller)
        self.processing_panel = ProcessingPanel(controller)
        self.preparation_tabs = QTabWidget()
        self.preparation_tabs.addTab(self.processing_panel, "Processing")
        self.preparation_tabs.addTab(self.segmentation_panel, "Segmentation")
        self.preparation_tabs.addTab(self.refinement_panel, "Refinement")
        self.preparation_tabs.currentChanged.connect(controller.cancel_segmentation_preview)
        self.inspection_stack = QStackedWidget()
        self.inspection_stack.addWidget(self.preparation_tabs)
        self.inspection_stack.addWidget(tabs)
        self.inspection_dock.setWidget(self.inspection_stack)
        controller.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.inspection_dock)
        controller.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        controller.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        controller.resizeDocks([self.inspection_dock], [310], Qt.Orientation.Vertical)

    def _build_reference_tab(self, controller):
        self.reference_tab = QWidget()
        layout = QVBoxLayout(self.reference_tab)
        self.reference_browser = self._object_browser("datasets")
        layout.addWidget(self.reference_browser)
        self.analysis_tools = QWidget()
        tools_layout = QHBoxLayout(self.analysis_tools)
        tools_layout.setContentsMargins(0, 0, 0, 0)
        note = label(
            "Select maps on the left and regions above. With no region selected, "
            "analysis uses the full valid volume.",
            "muted",
        )
        note.setWordWrap(True)
        tools_layout.addWidget(note, 1)
        self.analyze_button = QPushButton("Compute ROI statistics")
        self.analyze_button.clicked.connect(lambda: controller.project_actions.analyze())
        self.export_statistics_button = QPushButton("Export statistics CSV…")
        self.export_statistics_button.clicked.connect(
            lambda: controller.project_actions.export_statistics()
        )
        tools_layout.addWidget(self.analyze_button)
        tools_layout.addWidget(self.export_statistics_button)
        layout.addWidget(self.analysis_tools)
        self.inspection_tabs.addTab(self.reference_tab, "Reference images")

    def _sidebar(self, title, name):
        dock = QDockWidget(title, self.controller)
        dock.setObjectName(name)
        dock.setProperty("workflowSidebar", True)
        dock.setFixedWidth(SIDEBAR_WIDTH)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        return dock

    def _object_browser(self, role):
        browser = ObjectBrowser(role)
        browser.currentItemChanged.connect(
            lambda *_: self.controller.project_actions.selected(browser)
        )
        browser.itemSelectionChanged.connect(self.controller._update_controls)
        browser.customContextMenuRequested.connect(
            lambda point: self.controller.project_actions.context_menu(browser, point)
        )
        return browser

    def _object_dock(self, title, name, role):
        dock = self._sidebar(title, name)
        content = QFrame()
        content.setObjectName("sidebarContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(3, 0, 3, 3)
        browser = self._object_browser(role)
        browser.itemClicked.connect(lambda *_: self.controller.project_actions.selected(browser))
        layout.addWidget(browser, 1)
        browser.add_pager(layout)
        if role == "prepared":
            browser.itemSelectionChanged.connect(self.controller.render)
        dock.setWidget(content)
        return dock, browser

    def set_sidebar_stage(self, index):
        docks = self.side_docks[index : index + 2]
        if getattr(self, "input_dock", None) is docks[0]:
            return
        self.input_dock, self.output_dock = docks
        self.input_browser, self.output_browser = self.side_browsers[index : index + 2]
        for dock in self.side_docks:
            dock.toggleViewAction().setVisible(dock in docks)
            if dock not in docks:
                dock.hide()
        for dock, area in zip(
            docks,
            (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea),
            strict=True,
        ):
            self.controller.addDockWidget(area, dock)
            dock.show()

    @property
    def dataset_browser(self):
        if self.input_browser is self.project_browser:
            return self.project_browser
        return self.reference_browser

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
