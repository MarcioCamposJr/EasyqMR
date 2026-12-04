"""Workspace layout and controls; callbacks belong to the window coordinator."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from easyqmr.ui.viewers import DecayViewer, ImageViewer


def label(text, name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


def panel(title):
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 18)
    layout.setSpacing(12)
    layout.addWidget(label(title, "section"))
    return frame, layout


class WorkspaceView(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        root = self
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        header = QFrame()
        header.setObjectName("header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 16, 24, 16)
        brand = QVBoxLayout()
        brand.addWidget(label("EasyqMR", "brand"))
        brand.addWidget(label("INBRAIN LAB  /  RESSONÂNCIA MAGNÉTICA QUANTITATIVA", "subtitle"))
        header_layout.addLayout(brand)
        header_layout.addStretch()
        header_layout.addWidget(label("PESQUISA · EM DESENVOLVIMENTO", "badge"))
        self.demo_button = QPushButton("Explorar demonstração")
        self.demo_button.clicked.connect(self.controller.open_demo)
        header_layout.addWidget(self.demo_button)
        root_layout.addWidget(header)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        root_layout.addWidget(body, 1)
        sidebar = QWidget()
        sidebar.setMinimumWidth(315)
        sidebar.setMaximumWidth(385)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(18, 20, 12, 20)
        sidebar_layout.setSpacing(14)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(sidebar)
        scroll.setMinimumWidth(335)
        body.addWidget(scroll)

        import_panel, import_layout = panel("01  AQUISIÇÃO")
        self.nifti_button = QPushButton("Abrir NIfTI multi-eco")
        self.dicom_button = QPushButton("Abrir série DICOM")
        self.nifti_button.clicked.connect(self.controller.open_nifti)
        self.dicom_button.clicked.connect(self.controller.open_dicom)
        import_layout.addWidget(self.nifti_button)
        import_layout.addWidget(self.dicom_button)
        self.source_label = label("Nenhum volume aberto", "muted")
        self.source_label.setWordWrap(True)
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.metadata = label(
            "NIfTI 4D ou uma série DICOM clássica.\nTempos de eco e geometria são obrigatórios.",
            "muted",
        )
        self.metadata.setWordWrap(True)
        import_layout.addWidget(self.source_label)
        import_layout.addWidget(self.metadata)
        sidebar_layout.addWidget(import_panel)

        self.parameter_panel, parameter_layout = panel("02  MODELO E REGIÃO")
        parameter_layout.addWidget(label("T2 · decaimento monoexponencial"))
        parameter_layout.addWidget(label("S(TE) = S₀ × exp(−TE / T2)", "muted"))
        self.confirm_sequence = QCheckBox(
            "Aquisição spin-echo multi-eco\nconfirmada para análise T2"
        )
        self.confirm_sequence.setToolTip(
            "A sequência deve ser conferida no protocolo de aquisição.\n"
            "T2* não é intercambiável com T2."
        )
        self.confirm_sequence.toggled.connect(self.controller._update_controls)
        parameter_layout.addWidget(self.confirm_sequence)
        form = QFormLayout()
        self.min_t2 = self._number(0.001, 1e6, 0.1, " ms", 3)
        self.max_t2 = self._number(0.002, 1e7, 5000, " ms", 1)
        self.threshold = self._number(0, 1e12, 0, "", 4)
        form.addRow("T2 mínimo", self.min_t2)
        form.addRow("T2 máximo", self.max_t2)
        form.addRow("Limiar de sinal\n(primeiro eco)", self.threshold)
        parameter_layout.addLayout(form)
        self.mask_label = label("Região: volume completo", "muted")
        self.mask_label.setWordWrap(True)
        parameter_layout.addWidget(self.mask_label)
        mask_actions = QHBoxLayout()
        self.mask_button = QPushButton("Importar máscara")
        self.clear_mask_button = QPushButton("Limpar")
        self.mask_button.clicked.connect(self.controller.open_mask)
        self.clear_mask_button.clicked.connect(self.controller.clear_mask)
        mask_actions.addWidget(self.mask_button)
        mask_actions.addWidget(self.clear_mask_button)
        parameter_layout.addLayout(mask_actions)
        self.run_button = QPushButton("Gerar mapas T2")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self.controller.run_analysis)
        parameter_layout.addWidget(self.run_button)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        parameter_layout.addWidget(self.progress)
        self.cancel_button = QPushButton("Cancelar processamento")
        self.cancel_button.clicked.connect(self.controller.cancel_task)
        self.cancel_button.hide()
        parameter_layout.addWidget(self.cancel_button)
        sidebar_layout.addWidget(self.parameter_panel)

        export_panel, export_layout = panel("03  RESULTADOS")
        hint = label(
            "Mapas NIfTI com geometria preservada e relatório de parâmetros e qualidade.", "muted"
        )
        hint.setWordWrap(True)
        export_layout.addWidget(hint)
        self.export_button = QPushButton("Exportar análise…")
        self.export_button.clicked.connect(self.controller.export_results)
        export_layout.addWidget(self.export_button)
        sidebar_layout.addWidget(export_panel)
        note = label("Versão de pesquisa. A validação clínica ainda não foi realizada.", "muted")
        note.setWordWrap(True)
        sidebar_layout.addWidget(note)
        sidebar_layout.addStretch()

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(12, 20, 20, 20)
        content_layout.setSpacing(14)
        metrics = QHBoxLayout()
        self.metric_labels = []
        for title, initial in [("AQUISIÇÃO", "—"), ("AJUSTES VÁLIDOS", "—"), ("T2 MEDIANO", "—")]:
            card, layout = panel(title)
            value = label(initial, "metric")
            layout.addWidget(value)
            self.metric_labels.append(value)
            metrics.addWidget(card)
        content_layout.addLayout(metrics)

        view_controls = QHBoxLayout()
        self.slice_label = label("Plano de aquisição")
        view_controls.addWidget(self.slice_label)
        self.slice_slider = QSlider(Qt.Orientation.Horizontal)
        self.slice_slider.setRange(0, 0)
        self.slice_slider.valueChanged.connect(self.controller._slice_changed)
        view_controls.addWidget(self.slice_slider, 1)
        self.echo_combo = QComboBox()
        self.echo_combo.currentIndexChanged.connect(self.controller.render)
        view_controls.addWidget(self.echo_combo)
        self.map_combo = QComboBox()
        self.map_combo.addItems(["T2 (ms)", "Qualidade R²", "Erro RMSE", "Status do ajuste"])
        self.map_combo.currentIndexChanged.connect(self.controller.render)
        view_controls.addWidget(self.map_combo)
        content_layout.addLayout(view_controls)
        views = QSplitter(Qt.Orientation.Horizontal)
        self.source_view = ImageViewer("Sinal de origem")
        self.map_view = ImageViewer("Mapa quantitativo")
        for viewer in [self.source_view, self.map_view]:
            viewer.voxel_clicked.connect(self.controller.select_voxel)
            views.addWidget(viewer)
        content_layout.addWidget(views, 3)

        tabs = QTabWidget()
        self.decay_view = DecayViewer()
        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setPlainText(
            "O relatório será exibido após o processamento.\n\n"
            "Clique em um voxel para conferir o decaimento do sinal."
        )
        tabs.addTab(self.decay_view, "Curva por voxel")
        tabs.addTab(self.report_view, "Controle de qualidade")
        content_layout.addWidget(tabs, 2)
        self.orientation_label = label(
            "Visualização no plano de aquisição · sem reorientação anatômica implícita", "muted"
        )
        content_layout.addWidget(self.orientation_label)
        body.addWidget(content)
        body.setStretchFactor(1, 1)

    def _number(self, minimum, maximum, value, suffix, decimals):
        widget = QDoubleSpinBox()
        widget.setDecimals(decimals)
        widget.setRange(minimum, maximum)
        widget.setValue(value)
        widget.setSuffix(suffix)
        widget.valueChanged.connect(self.controller.invalidate)
        return widget
