from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QLabel,
    QVBoxLayout,
)

from game.ato.flight import Flight
from game.missiongenerator.dtc.generator import CARTRIDGE_SECTIONS
from game.settings import Settings
from game.settings.settings import DtcCartridgeLoading


class QFlightDtcTab(QFrame):
    """How a flight's DTC cartridge is loaded, and what it carries."""

    def __init__(self, flight: Flight, settings: Settings) -> None:
        super().__init__()
        self.flight = flight
        self.settings = settings

        layout = QVBoxLayout()
        intro = QLabel(
            "The data cartridge this flight's player aircraft get in DCS. "
            "Steerpoints are not part of it: they come from the mission. Changes "
            "apply the next time the mission is generated."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.loading_selector = QComboBox()
        default = settings.dtc_cartridge_loading.value
        self.loading_selector.addItem(f"Campaign setting ({default})", None)
        for choice in DtcCartridgeLoading:
            self.loading_selector.addItem(choice.value, choice)
        self.loading_selector.setCurrentIndex(
            self.loading_selector.findText(flight.dtc_options.loading.value)
            if flight.dtc_options.loading is not None
            else 0
        )
        self.loading_selector.currentIndexChanged.connect(self.on_loading_changed)
        form = QFormLayout()
        form.addRow("Loading:", self.loading_selector)
        layout.addLayout(form)

        self.contents = QGroupBox("Contents")
        contents_layout = QVBoxLayout()
        self.section_boxes: dict[str, QCheckBox] = {}
        dcs_id = flight.unit_type.dcs_unit_type.id
        for section, label in CARTRIDGE_SECTIONS[dcs_id].items():
            box = QCheckBox(label)
            box.setChecked(getattr(flight.dtc_options, section))
            box.toggled.connect(
                lambda checked, name=section: setattr(
                    self.flight.dtc_options, name, checked
                )
            )
            contents_layout.addWidget(box)
            self.section_boxes[section] = box
        self.contents.setLayout(contents_layout)
        layout.addWidget(self.contents)

        layout.addStretch()
        self.setLayout(layout)
        self.update_enabled_state()

    @staticmethod
    def supports(flight: Flight) -> bool:
        """Whether the mission generator can build this flight a cartridge."""
        return (
            flight.blue.is_blue
            and flight.unit_type.dcs_unit_type.id in CARTRIDGE_SECTIONS
        )

    def on_loading_changed(self, index: int) -> None:
        self.flight.dtc_options.loading = self.loading_selector.itemData(index)
        self.update_enabled_state()

    def update_enabled_state(self) -> None:
        self.contents.setEnabled(
            self.flight.dtc_options.resolve_enabled(self.settings.dtc_cartridge_loading)
        )
