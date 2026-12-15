from PySide6.QtCore import Qt,QSize,QRectF,QEvent
from PySide6.QtGui import QIcon,QPixmap,QPainter,QPen,QColor,QFont,QImage
from PySide6.QtWidgets import *
import pymupdf as fitz

PATHS={'go-home':'M3 10 L12 3 L21 10 V21 H15 V14 H9 V21 H3 Z','document-open':'M3 7 H10 L12 9 H21 L18 20 H3 Z M3 7 V4 H10 L12 7 H19 V9','document-save':'M4 3 H17 L21 7 V21 H3 V3 Z M7 3 V10 H17 V3 M7 21 V15 H17 V21','edit-undo':'M9 5 L3 11 L9 17 M3 11 H15 Q22 11 20 19','edit-redo':'M15 5 L21 11 L15 17 M21 11 H9 Q2 11 4 19','insert-text':'M4 6 V3 H20 V6 M12 3 V21 M8 21 H16','draw-freehand':'M3 21 L5 14 L17 2 L22 7 L10 19 Z M14 5 L19 10','draw-highlight':'M4 15 L15 3 L21 9 L10 20 H4 Z M3 23 H21','document-sign':'M2 17 Q8 1 10 9 Q11 16 6 19 Q13 10 15 15 T22 14 M2 22 H22','insert-image':'M3 3 H21 V21 H3 Z M3 17 L9 11 L14 16 L17 13 L21 17 M15 7 H17','edit-select-all':'M3 3 L19 12 L12 14 L9 21 Z','zoom-fit-width':'M3 4 V20 M21 4 V20 M5 12 H19 M9 8 L5 12 L9 16 M15 8 L19 12 L15 16','edit-delete':'M4 6 H20 M8 6 V3 H16 V6 M6 6 L7 21 H17 L18 6 M10 10 V17 M14 10 V17','object-rotate-right':'M20 9 A8 8 0 1 0 20 16 M20 3 V9 H14','document-export':'M4 3 H14 L19 8 V21 H4 Z M14 3 V8 H19 M8 15 H23 M19 11 L23 15 L19 19','document-new':'M4 3 H15 L20 8 V21 H4 Z M12 10 V18 M8 14 H16','document-edit':'M3 3 H21 V17 H10 L5 21 V17 H3 Z M7 8 H17 M7 12 H14','edit-find-replace':'M4 7 H20 L16 3 M20 17 H4 L8 21','prev':'M15 5 L8 12 L15 19','next':'M9 5 L16 12 L9 19','minus':'M5 12 H19','plus':'M5 12 H19 M12 5 V19','full':'M3 9 V3 H9 M15 3 H21 V9 M21 15 V21 H15 M9 21 H3 V15','present':'M3 3 H21 V17 H3 Z M12 17 V22 M7 22 H17 M10 7 L16 10 L10 13 Z','sidebar':'M3 3 H21 V21 H3 Z M9 3 V21','file':'M5 2 H14 L20 8 V22 H5 Z M14 2 V8 H20 M8 13 H17 M8 17 H17'}
def icon(name,color='#626975'):
    from PySide6.QtSvg import QSvgRenderer
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS.get(name,PATHS["file"])}" fill="none" stroke="{color}" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    p=QPixmap(48,48); p.fill(Qt.transparent); q=QPainter(p); QSvgRenderer(svg.encode()).render(q); q.end(); return QIcon(p)
def style(dark=False):
    bg,panel,fg,muted,line,hover,canvas=('#202124','#292b30','#e8e9ed','#a7abb4','#393c43','#3b3e45','#18191c') if dark else ('#f4f5f7','#ffffff','#30343b','#68707d','#e0e3e8','#e9edf3','#e1e4e9')
    return f'''QWidget {{font-family: "Noto Sans"; font-size: 13px; color:{fg}; background:{bg};}} QMainWindow::separator,QSplitter::handle {{background:{line};width:2px;}} QToolBar {{border:0;spacing:6px;padding:6px;}} QTabWidget::pane {{border:0;}} QTabWidget::tab-bar {{alignment:center;}} QTabBar::tab {{background:transparent;padding:8px 16px;margin:2px;border-radius:13px;color:{muted};}} QTabBar::tab:selected {{background:{panel};color:{fg};font-weight:600;}} QTabBar::tab:hover {{background:{hover};}} QPushButton,QToolButton {{border:0;border-radius:9px;padding:7px 10px;background:transparent;}} QPushButton:hover,QToolButton:hover {{background:{hover};}} QPushButton#tile {{background:{panel};border:1px solid {line};border-radius:13px;text-align:left;padding:14px;}} QPushButton#tile:hover {{border-color:#8298b5;}} QPushButton#open {{background:#3478c9;color:white;border-radius:16px;padding:12px;}} QListWidget,QTreeWidget {{background:{panel};border:0;border-radius:12px;padding:6px;outline:0;}} QListWidget::item,QTreeWidget::item {{padding:7px;border-radius:7px;}} QListWidget::item:selected,QTreeWidget::item:selected {{background:#477bb5;color:white;}} QHeaderView::section {{background:{panel};color:{muted};border:0;padding:9px;}} QScrollArea {{border:0;background:{canvas};}} QWidget#paperCanvas {{background:{canvas};}} QStatusBar {{border:0;}} QSlider::groove:horizontal {{height:4px;background:{line};border-radius:2px;}} QSlider::handle:horizontal {{background:#8294ac;width:13px;margin:-5px 0;border-radius:6px;}} QScrollBar:vertical {{background:transparent;width:9px;}} QScrollBar::handle:vertical {{background:#9298a3;border-radius:4px;min-height:30px;}} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}'''
class Inline(QLineEdit):
    def __init__(self,parent,text,commit):
        super().__init__(text,parent); self.commit=commit; self.finished=False; self.setStyleSheet('QLineEdit{background:white;color:#202124;border:1px solid #3478dc;border-radius:2px;padding:0px;}'); self.returnPressed.connect(self.apply)
    def apply(self):
        if self.finished:return
        self.finished=True; t=self.text(); self.hide(); self.deleteLater(); self.commit(t)
    def focusOutEvent(self,e):
        super().focusOutEvent(e); self.apply()
    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Escape:self.finished=True; self.hide(); self.deleteLater(); return
        super().keyPressEvent(e)
    def event(self,e):
        if e.type()==QEvent.ShortcutOverride and e.modifiers()&Qt.ControlModifier and e.key() in (Qt.Key_Z,Qt.Key_Y,Qt.Key_C,Qt.Key_A,Qt.Key_X,Qt.Key_V):e.accept(); return True
        return super().event(e)
