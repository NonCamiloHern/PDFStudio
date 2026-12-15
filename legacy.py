import sys
from pathlib import Path
import pymupdf as fitz
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QPixmap,QAction
from PySide6.QtWidgets import QApplication,QMainWindow,QFileDialog,QLabel,QScrollArea,QListWidget,QSplitter,QMessageBox,QInputDialog

class Studio(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('PDF Studio'); self.resize(1200,800)
        self.doc=None; self.page=0; self.zoom=1.3
        self.pages=QListWidget(); self.pages.setMaximumWidth(190); self.pages.currentRowChanged.connect(self.select)
        self.view=QLabel(); self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scroll=QScrollArea(); scroll.setWidget(self.view); scroll.setWidgetResizable(True)
        split=QSplitter(); split.addWidget(self.pages); split.addWidget(scroll); split.setStretchFactor(1,1); self.setCentralWidget(split)
        bar=self.addToolBar('Documento'); bar.setMovable(False)
        for name,fn,key in [('Abrir',self.open,'Ctrl+O'),('Guardar copia',self.save,'Ctrl+Shift+S'),('−',lambda:self.scale(.8),None),('+',lambda:self.scale(1.25),None),('Girar',self.rotate,None),('Eliminar página',self.delete,None),('Unir PDF',self.merge,None),('Extraer páginas',self.extract,None)]:
            a=QAction(name,self); a.triggered.connect(fn); bar.addAction(a)
            if key:a.setShortcut(key)
        self.view.setText('Abre un documento PDF para comenzar')
    def error(self,e): QMessageBox.warning(self,'PDF Studio',str(e))
    def open(self):
        p,_=QFileDialog.getOpenFileName(self,'Abrir PDF','','PDF (*.pdf)')
        if not p:return
        try:
            d=fitz.open(p)
            if d.needs_pass: d.close(); raise ValueError('PDF protegido: todavía no compatible')
            if not len(d): d.close(); raise ValueError('Documento vacío')
            if self.doc:self.doc.close()
            self.doc=d; self.refresh(0)
        except Exception as e:self.error(e)
    def refresh(self,i):
        self.pages.blockSignals(True); self.pages.clear(); self.pages.addItems([f'Página {n+1}' for n in range(len(self.doc))]); self.pages.setCurrentRow(i); self.pages.blockSignals(False); self.select(i)
    def select(self,i):
        if self.doc is None or i<0:return
        self.page=i; self.render()
    def render(self):
        try:
            p=self.doc[self.page].get_pixmap(matrix=fitz.Matrix(self.zoom,self.zoom),alpha=False,colorspace=fitz.csRGB)
            im=QImage(p.samples,p.width,p.height,p.stride,QImage.Format.Format_RGB888).copy(); self.view.setPixmap(QPixmap.fromImage(im)); self.view.setMinimumSize(p.width,p.height); self.statusBar().showMessage(f'Página {self.page+1}/{len(self.doc)} | {self.zoom*100:.0f}%')
        except Exception as e:self.error(e)
    def scale(self,f):
        if self.doc is not None:self.zoom=max(.3,min(4,self.zoom*f)); self.render()
    def rotate(self):
        if self.doc is not None:
            p=self.doc[self.page]; p.set_rotation((p.rotation+90)%360); self.render()
    def delete(self):
        if self.doc is None or len(self.doc)<=1:return
        if QMessageBox.question(self,'Eliminar','¿Eliminar la página actual de la copia en memoria?')==QMessageBox.StandardButton.Yes:
            self.doc.delete_page(self.page); self.refresh(min(self.page,len(self.doc)-1))
    def output(self):
        p,_=QFileDialog.getSaveFileName(self,'Guardar copia','','PDF (*.pdf)')
        if not p:return None
        if not p.lower().endswith('.pdf'):p+='.pdf'
        if self.doc.name and Path(p).resolve()==Path(self.doc.name).resolve():self.error('Elige otro nombre para proteger el original'); return None
        return p
    def save(self):
        if self.doc is None:return
        p=self.output()
        if p:
            try:self.doc.save(p,garbage=4,deflate=True)
            except Exception as e:self.error(e)
    def merge(self):
        if self.doc is None:return
        p,_=QFileDialog.getOpenFileName(self,'Añadir PDF','','PDF (*.pdf)')
        if p:
            try:
                with fitz.open(p) as other:self.doc.insert_pdf(other)
                self.refresh(self.page)
            except Exception as e:self.error(e)
    def extract(self):
        if self.doc is None:return
        s,ok=QInputDialog.getText(self,'Extraer páginas','Rango inclusivo, por ejemplo 2-5')
        if not ok:return
        try:
            a,b=map(int,s.split('-')); assert 1<=a<=b<=len(self.doc),'Rango inválido'; p=self.output()
            if p:
                with fitz.open() as out:out.insert_pdf(self.doc,from_page=a-1,to_page=b-1); out.save(p,garbage=4,deflate=True)
        except Exception as e:self.error(e)
