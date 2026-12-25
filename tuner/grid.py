"""Table model that shows one map, or the difference between two. GPLv3."""

import math

from PySide6.QtCore import QAbstractTableModel, Qt, Signal
from PySide6.QtGui import QColor, QFont

LOW, MIDDLE, HIGH = QColor("#2f6fb5"), QColor("#f4f1ea"), QColor("#c8452f")


class GridModel(QAbstractTableModel):
    edited = Signal(int, int, float)    # row, column, new value

    def __init__(self, table, other=None, difference=False, other_label="other ROM",
                 editable=False, parent=None):
        """Show `table`; with `other`, mark or show what differs from it."""
        super().__init__(parent)
        self._set(table, other, difference, other_label, editable)

    def update(self, *args):
        """Show new contents of the same shape, keeping the selection."""
        self._set(*args)
        self.dataChanged.emit(self.index(0, 0),
                              self.index(self.rowCount() - 1, self.columnCount() - 1))

    def _set(self, table, other, difference, other_label, editable):
        self.table, self.other, self.difference = table, other, difference
        self.other_label, self.editable = other_label, editable
        self.values = table.rows
        if difference:
            self.values = [[b - a if a != b else 0 for a, b in zip(row, other_row)]
                           for row, other_row in zip(table.rows, other.rows)]
        finite = [v for row in self.values for v in row if math.isfinite(v)]
        self.low, self.high = min(finite, default=0), max(finite, default=0)
        if difference:      # centre the colours on zero
            self.high = max(abs(self.low), abs(self.high))
            self.low = -self.high

    def rowCount(self, parent=None):
        return 0 if parent and parent.isValid() else len(self.values)

    def columnCount(self, parent=None):
        return 0 if parent and parent.isValid() else len(self.values[0])

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        value = self.values[index.row()][index.column()]
        if role in (Qt.DisplayRole, Qt.EditRole):
            return format_value(value, self.table.decimals, self.difference)
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        if role == Qt.BackgroundRole:
            return self._color(value)
        if role == Qt.ForegroundRole:
            color = self._color(value)
            return QColor("#ffffff" if color.lightness() < 130 else "#1c1c1c")
        if role == Qt.FontRole and self.is_changed(index.row(), index.column()):
            font = QFont()
            font.setBold(True)
            font.setUnderline(True)
            return font
        if role == Qt.ToolTipRole and self.other:
            decimals = self.table.decimals
            a = self.table.rows[index.row()][index.column()]
            b = self.other.rows[index.row()][index.column()]
            return f"Now {format_value(a, decimals)}, {self.other_label} {format_value(b, decimals)}"
        return None

    def flags(self, index):
        flags = super().flags(index)
        return flags | Qt.ItemIsEditable if self.editable else flags

    def setData(self, index, text, role=Qt.EditRole):
        # Text that was not touched must not round the stored value.
        if role != Qt.EditRole or text == self.data(index):
            return False
        try:
            value = float(text)
        except ValueError:
            return False
        self.edited.emit(index.row(), index.column(), value)
        return True

    def is_changed(self, row, column):
        return (self.other is not None
                and self.table.rows[row][column] != self.other.rows[row][column])

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        axis = self.table.x_axis if orientation == Qt.Horizontal else self.table.y_axis
        if axis is None or section >= len(axis.values):
            return ""
        value = axis.values[section]
        return value if isinstance(value, str) else format_value(value, axis.decimals)

    def _color(self, value):
        if self.high == self.low or not math.isfinite(value):
            return MIDDLE
        position = (value - self.low) / (self.high - self.low) * 2 - 1
        end, amount = (HIGH, position) if position > 0 else (LOW, -position)
        return QColor.fromRgbF(*(
            m + (e - m) * amount for m, e in zip(MIDDLE.getRgbF()[:3], end.getRgbF()[:3])))


def format_value(value, decimals, signed=False):
    if not math.isfinite(value):
        return "∞"
    if signed:
        return f"{value:+.{decimals}f}" if value else "0"
    return f"{value:.{decimals}f}"
