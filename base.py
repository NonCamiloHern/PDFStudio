import sys, subprocess, shutil, csv
from pathlib import Path
import pymupdf as fitz
from PySide6.QtCore import Qt,QSettings
from PySide6.QtGui import QIcon,QPixmap,QImage
from PySide6.QtWidgets import *
from legacy import Studio

class App(Studio):
    def __init__(self):
        super().__init__(); self.setWindowTitle('PDF Studio'); self.settings=QSettings('PDFStudio','PDFStudio'); self.dirty=False
        self.editor=self.takeCentralWidget(); self.stack=QStackedWidget(); self.setCentralWidget(self.stack)
        self.home=QWidget(); self.stack.addWidget(self.home); self.stack.addWidget(self.editor)
        self.oldbar=self.findChild(QToolBar); self.oldbar.hide(); self.oldbar.toggleViewAction().setVisible(False)
        self.ribbon=QToolBar(); self.ribbon.setMovable(False); self.addToolBar(self.ribbon)
        self.tabs=QTabWidget(); self.ribbon.addWidget(self.tabs)
        for title,items in [('Inicio',[('Inicio',self.go_home),('Abrir',self.open),('Guardar copia',self.save),('−',lambda:self.scale(.8)),('+',lambda:self.scale(1.25))]),('Editar',[('Insertar texto',lambda:self.mode('text')),('Reemplazar texto',self.replace),('Insertar imagen',lambda:self.mode('image'))]),('Anotar',[('Resaltar texto',self.highlight),('Nota',lambda:self.mode('note')),('Firma (imagen)',lambda:self.mode('image'))]),('Páginas',[('Girar',self.rotate),('Eliminar',self.delete),('Unir',self.merge),('Extraer',self.extract)]),('Convertir',[('Texto',lambda:self.convert('TXT',True)),('PNG',lambda:self.convert('PNG',True)),('Word',lambda:self.convert('DOCX',True))])]:
            panel=QWidget(); l=QHBoxLayout(panel)
            for name,fn in items: b=QPushButton(name); b.clicked.connect(fn); l.addWidget(b)
            l.addStretch(); self.tabs.addTab(panel,title)
        self.view.mousePressEvent=self.page_click; self.action_mode=None
        root=QHBoxLayout(self.home); side=QFrame(); side.setObjectName('side'); side.setFixedWidth(185); sl=QVBoxLayout(side); sl.addStretch(); logo=QLabel('PDF'); logo.setAlignment(Qt.AlignCenter); logo.setStyleSheet('font-size:48px;font-weight:bold;color:#e83e4d'); sl.addWidget(logo); b=QPushButton('Abrir archivo'); b.setObjectName('open'); b.clicked.connect(self.open); sl.addWidget(b); sl.addStretch(); sl.addWidget(QLabel('Versión 0.2')); root.addWidget(side)
        main=QVBoxLayout(); root.addLayout(main,1); categories=QTabWidget(); main.addWidget(categories)
        groups={'Populares':['PDF a Word','Comprimir PDF','Unir PDF','Dividir PDF','PDF a PNG','PDF a TXT'],'Convertir desde PDF':['PDF a Word','PDF a Excel','PDF a PNG','PDF a JPEG','PDF a TXT','PDF a PPT','PDF a XML','PDF a RTF'],'Convertir a PDF':['Word a PDF','Excel a PDF','PPT a PDF','Imagen a PDF','TXT a PDF'],'Unir y dividir':['Unir PDF','Dividir PDF','Comprimir PDF'],'Todas':['PDF a Word','PDF a Excel','PDF a PNG','PDF a JPEG','PDF a TXT','PDF a PPT','PDF a XML','PDF a RTF','Word a PDF','Excel a PDF','PPT a PDF','Imagen a PDF','TXT a PDF','Unir PDF','Dividir PDF','Comprimir PDF']}
        for title,tools in groups.items():
            panel=QWidget(); grid=QGridLayout(panel)
            for i,name in enumerate(tools):
                b=QPushButton('▤   '+name); b.setObjectName('tile'); b.setMinimumHeight(65); b.clicked.connect(lambda checked=False,n=name:self.tool(n)); grid.addWidget(b,i//4,i%4)
            grid.setRowStretch((len(tools)+3)//4,1); categories.addTab(panel,title)
        r=QHBoxLayout(); r.addWidget(QLabel('Recientes')); clear=QPushButton('Limpiar'); clear.clicked.connect(self.clear_recent); r.addWidget(clear); r.addStretch(); main.addLayout(r)
        self.recent=QTreeWidget(); self.recent.setHeaderLabels(['Nombre del archivo','Ubicación','Tamaño']); self.recent.itemDoubleClicked.connect(lambda item,col:self.load(item.data(0,Qt.UserRole))); main.addWidget(self.recent,1); self.refresh_recent(); self.go_home()
    def go_home(self): self.stack.setCurrentWidget(self.home); self.ribbon.hide()
    def refresh_recent(self):
        self.recent.clear()
        for p in self.settings.value('recent',[],type=list):
            f=Path(p)
            if f.is_file():
                item=QTreeWidgetItem([f.name,str(f.parent),f'{f.stat().st_size/1024:.0f} KB']); item.setData(0,Qt.UserRole,p); self.recent.addTopLevelItem(item)
    def clear_recent(self): self.settings.setValue('recent',[]); self.refresh_recent()
    def open(self):
        p,_=QFileDialog.getOpenFileName(self,'Abrir PDF','','PDF (*.pdf)')
        if p:self.load(p)
    def confirm(self):
        return not self.dirty or QMessageBox.question(self,'Cambios sin guardar','¿Descartar los cambios de la sesión?')==QMessageBox.Yes
    def load(self,p):
        if not self.confirm():return
        try:
            d=fitz.open(p)
            if d.needs_pass or not len(d):d.close(); raise ValueError('PDF protegido o vacío')
            if self.doc:self.doc.close()
            self.doc=d; self.dirty=False; self.action_mode=None; self.stack.setCurrentWidget(self.editor); self.ribbon.show(); self.refresh(0); self.setWindowTitle(Path(p).name+' — PDF Studio'); old=self.settings.value('recent',[],type=list); self.settings.setValue('recent',[p]+[x for x in old if x!=p][:19]); self.refresh_recent()
        except Exception as e:self.error(e)
    def closeEvent(self,e): e.accept() if self.confirm() else e.ignore()
    def refresh(self,i):
        super().refresh(i)
        for n in range(len(self.doc)):
            p=self.doc[n].get_pixmap(matrix=fitz.Matrix(.14,.14),alpha=False); im=QImage(p.samples,p.width,p.height,p.stride,QImage.Format_RGB888).copy(); self.pages.item(n).setIcon(QIcon(QPixmap.fromImage(im)))
        from PySide6.QtCore import QSize
        self.pages.setIconSize(QSize(85,110))
    def rotate(self): super().rotate(); self.dirty=True
    def delete(self): super().delete(); self.dirty=True
    def merge(self): super().merge(); self.dirty=True
    def mode(self,m): self.action_mode=m; self.statusBar().showMessage('Haz clic en la página para insertar')
    def page_click(self,event):
        if not self.action_mode or not self.doc:return
        pm=self.view.pixmap(); x=event.position().x()-(self.view.width()-pm.width())/2; y=event.position().y()-(self.view.height()-pm.height())/2
        if not (0<=x<pm.width() and 0<=y<pm.height()):return
        p=self.doc[self.page]; pt=fitz.Point(x/self.zoom,y/self.zoom)*p.derotation_matrix
        try:
            if self.action_mode in ('text','note'):
                t,ok=QInputDialog.getText(self,'Insertar','Texto:')
                if not ok or not t:return
                if self.action_mode=='text':p.insert_text(pt,t,fontsize=12)
                else:p.add_text_annot(pt,t)
            else:
                f,_=QFileDialog.getOpenFileName(self,'Imagen','','Imágenes (*.png *.jpg *.jpeg)')
                if not f:return
                p.insert_image(fitz.Rect(pt.x,pt.y,pt.x+120,pt.y+80),filename=f,keep_proportion=True)
            self.dirty=True; self.render()
        except Exception as e:self.error(e)
        finally:self.action_mode=None
    def highlight(self):
        if not self.doc:return
        t,ok=QInputDialog.getText(self,'Resaltar','Texto exacto en la página:')
        if ok and t:
            for r in self.doc[self.page].search_for(t,quads=True):self.doc[self.page].add_highlight_annot(r); self.dirty=True
            self.render()
    def replace(self):
        if not self.doc:return
        a,ok=QInputDialog.getText(self,'Reemplazar','Texto exacto:')
        if not ok or not a:return
        b,ok=QInputDialog.getText(self,'Reemplazar','Nuevo texto:')
        if not ok:return
        p=self.doc[self.page]; rects=p.search_for(a)
        if not rects:return self.error('Texto no encontrado')
        if QMessageBox.question(self,'Reemplazar','Se eliminará el texto original de las áreas encontradas y se insertará texto nuevo con fuente estándar. ¿Continuar?')!=QMessageBox.Yes:return
        try:
            for r in rects:p.add_redact_annot(r,fill=(1,1,1))
            p.apply_redactions(images=0,graphics=0)
            for r in rects:p.insert_text((r.x0,r.y1-2),b,fontsize=max(5,min(12,r.height*.75)))
            self.dirty=True; self.render()
        except Exception as e:self.error(e)
    def tool(self,n):
        formats={'Word':'DOCX','Excel':'XLSX','PNG':'PNG','JPEG':'JPEG','TXT':'TXT','PPT':'PPTX','XML':'XML','RTF':'RTF'}
        if n.startswith('PDF a '):return self.convert(formats[n[6:]])
        try:
            if n=='Unir PDF':
                fs,_=QFileDialog.getOpenFileNames(self,n,'','PDF (*.pdf)')
                if not fs:return
                with fitz.open() as d:
                    for f in fs:
                        with fitz.open(f) as src:d.insert_pdf(src)
                    self.write_pdf(d,fs)
            elif n in ('Dividir PDF','Comprimir PDF'):
                f,_=QFileDialog.getOpenFileName(self,n,'','PDF (*.pdf)')
                if not f:return
                with fitz.open(f) as d:
                    if n=='Comprimir PDF':self.write_pdf(d,[f])
                    else:
                        s,ok=QInputDialog.getText(self,n,'Rango (ej. 2-5):')
                        if not ok:return
                        a,b=map(int,s.split('-'))
                        if not 1<=a<=b<=len(d):raise ValueError('Rango inválido')
                        with fitz.open() as out:out.insert_pdf(d,from_page=a-1,to_page=b-1); self.write_pdf(out,[f])
            elif n=='Imagen a PDF':
                fs,_=QFileDialog.getOpenFileNames(self,n,'','Imágenes (*.png *.jpg *.jpeg)')
                if not fs:return
                with fitz.open() as d:
                    for f in fs:
                        with fitz.open(f) as im:
                            with fitz.open('pdf',im.convert_to_pdf()) as pdf:d.insert_pdf(pdf)
                    self.write_pdf(d,fs)
            else:
                f,_=QFileDialog.getOpenFileName(self,n)
                if not f:return
                folder=QFileDialog.getExistingDirectory(self,'Carpeta de salida')
                if not folder:return
                if not shutil.which('libreoffice'):raise ValueError('Instala LibreOffice: sudo dnf install libreoffice')
                target=Path(folder)/(Path(f).stem+'.pdf')
                if target.exists():raise ValueError('El archivo de salida ya existe')
                subprocess.run(['libreoffice','--headless','--convert-to','pdf','--outdir',folder,f],check=True,timeout=120)
                if not target.exists():raise ValueError('No se generó el PDF')
                QMessageBox.information(self,'PDF Studio',str(target))
        except Exception as e:self.error(e)
    def write_pdf(self,d,inputs):
        f,_=QFileDialog.getSaveFileName(self,'Guardar','','PDF (*.pdf)')
        if not f:return
        if not f.lower().endswith('.pdf'):f+='.pdf'
        if Path(f).resolve() in [Path(x).resolve() for x in inputs]:raise ValueError('No sobrescribas el original')
        d.save(f,garbage=4,deflate=True); QMessageBox.information(self,'PDF Studio','Archivo guardado')
    def convert(self,fmt,current=False):
        d=None
        try:
            if current:
                if not self.doc:return
                d=self.doc
            else:
                f,_=QFileDialog.getOpenFileName(self,'Seleccionar PDF','','PDF (*.pdf)')
                if not f:return
                d=fitz.open(f)
            if d.needs_pass:raise ValueError('PDF protegido')
            if fmt in ('PNG','JPEG'):
                folder=QFileDialog.getExistingDirectory(self,'Carpeta de salida')
                if not folder:return
                for i,p in enumerate(d):
                    target=Path(folder)/f'{Path(d.name).stem}-{i+1}.{fmt.lower()}'
                    if target.exists():raise ValueError(f'Ya existe {target}')
                    p.get_pixmap(matrix=fitz.Matrix(2,2)).save(str(target))
            else:
                f,_=QFileDialog.getSaveFileName(self,'Exportar','',f'{fmt} (*.{fmt.lower()})')
                if not f:return
                if not f.lower().endswith('.'+fmt.lower()):f+='.'+fmt.lower()
                if fmt=='TXT':Path(f).write_text('\n\n'.join(p.get_text() for p in d),encoding='utf-8')
                elif fmt=='XML':
                    import xml.etree.ElementTree as ET
                    root=ET.Element('document')
                    for i,p in enumerate(d):ET.SubElement(root,'page',number=str(i+1)).text=p.get_text()
                    ET.ElementTree(root).write(f,encoding='utf-8',xml_declaration=True)
                elif fmt=='DOCX':
                    from docx import Document
                    out=Document()
                    for i,p in enumerate(d):
                        if i:out.add_page_break()
                        out.add_paragraph(p.get_text())
                    out.save(f)
                elif fmt=='XLSX':
                    from openpyxl import Workbook
                    w=Workbook(); w.remove(w.active)
                    for i,p in enumerate(d):
                        s=w.create_sheet(str(i+1))
                        for line in p.get_text().splitlines():s.append([line])
                    w.save(f)
                elif fmt=='PPTX':
                    from pptx import Presentation
                    from io import BytesIO
                    r=Presentation()
                    for p in d:
                        s=r.slides.add_slide(r.slide_layouts[6]); pix=p.get_pixmap(matrix=fitz.Matrix(2,2)); ratio=min(r.slide_width/pix.width,r.slide_height/pix.height); w=int(pix.width*ratio); h=int(pix.height*ratio); s.shapes.add_picture(BytesIO(pix.tobytes('png')),(r.slide_width-w)//2,(r.slide_height-h)//2,width=w,height=h)
                    r.save(f)
                elif fmt=='RTF':
                    def esc(t):
                        return ''.join(('\\'+c if c in '\\{}' else '\\par\n' if c=='\n' else c if ord(c)<128 else ''.join('\\u%d?'%(v if v<32768 else v-65536) for v in [int.from_bytes(c.encode('utf-16-le')[i:i+2],'little') for i in range(0,len(c.encode('utf-16-le')),2)])) for c in t)
                    Path(f).write_text('{\\rtf1\\ansi '+esc('\n'.join(p.get_text() for p in d))+'}',encoding='ascii')
            QMessageBox.information(self,'PDF Studio','Exportación terminada')
        except Exception as e:self.error(e)
        finally:
            if d is not None and not current:d.close()

if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyleSheet('QPushButton#tile {padding:12px; border:1px solid palette(mid); border-radius:5px; text-align:left;} QPushButton#tile:hover {border:1px solid #e83e4d;} QPushButton#open {background:#e51d38;color:white;border-radius:15px;padding:9px;} QTabBar::tab {padding:12px;} QTabBar::tab:selected {color:#e83e4d;}'); w=App(); w.show(); sys.exit(app.exec())
