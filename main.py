import sys, math
from pathlib import Path
import pymupdf as fitz
from PySide6.QtCore import Qt,QTimer,QSize,QPointF
from PySide6.QtGui import QPainter,QPen,QColor,QPixmap,QImage,QAction,QIcon,QKeySequence
from PySide6.QtWidgets import *
from base import App
from modern import icon as svg_icon,style,Inline
from PySide6.QtGui import QFont

class Sheet(QWidget):
    def __init__(self,app,n):
        super().__init__(); self.app=app; self.n=n; self.pm=None; self.points=[]; self.selected=[]; self.start=None; self.setMouseTracking(True); self.resize_page()
    def resize_page(self):
        r=self.app.doc[self.n].rect; z=self.app.zoom; self.setFixedSize(math.ceil(r.width*z),math.ceil(r.height*z)); self.pm=None; self.update()
    def paintEvent(self,e):
        if self.pm is None:
            p=self.app.doc[self.n].get_pixmap(matrix=fitz.Matrix(self.app.zoom,self.app.zoom),alpha=False); self.pm=QPixmap.fromImage(QImage(p.samples,p.width,p.height,p.stride,QImage.Format_RGB888).copy())
        q=QPainter(self); q.drawPixmap(0,0,self.pm); q.setPen(Qt.NoPen); q.setBrush(QColor(55,125,240,85)); page=self.app.doc[self.n]
        for w in self.selected:
            r=fitz.Rect(w[:4])*page.rotation_matrix; z=self.app.zoom; q.drawRect(int(r.x0*z),int(r.y0*z),int(r.width*z),int(r.height*z))
        q.setPen(QPen(QColor('#d42b42'),2));
        for a,b in zip(self.points,self.points[1:]):q.drawLine(a,b)
    def point(self,pos):return fitz.Point(pos.x()/self.app.zoom,pos.y()/self.app.zoom)*self.app.doc[self.n].derotation_matrix
    def mousePressEvent(self,e):
        if e.button()!=Qt.LeftButton:return
        self.app.page=self.n; self.app.active_sheet=self; self.start=e.position(); self.points=[e.position()]; self.selected=[]; self.update()
    def mouseMoveEvent(self,e):
        if self.start is None:return
        mode=self.app.action_mode
        if mode=='ink':self.points.append(e.position())
        elif mode in (None,'select','highlight','underline','strike'):
            a=self.point(self.start); b=self.point(e.position()); words=self.app.doc[self.n].get_text('words',sort=True)
            if words:
                def nearest(p):return min(range(len(words)),key=lambda i:(max(words[i][0]-p.x,0,p.x-words[i][2]))**2+(max(words[i][1]-p.y,0,p.y-words[i][3]))**2)
                i,j=sorted((nearest(a),nearest(b))); self.selected=words[i:j+1]
        self.update()
    def mouseReleaseEvent(self,e):
        if self.start is None:return
        mode=self.app.action_mode; pt=self.point(e.position()); self.start=None; a=self.app; n=self.n
        pts=[self.point(p) for p in self.points]; rects=[fitz.Rect(w[:4]) for w in self.selected]; start=pts[0] if pts else pt
        self.points=[]; self.update()
        def finish():
            if not a.doc or a.doc is not doc:return
            if mode=='ink' and len(pts)>1:a.change(lambda:a.annotate(n,'ink',[pts]),n)
            elif mode in ('highlight','underline','strike') and rects:a.change(lambda:a.annotate(n,mode,rects),n)
            elif mode in ('line','rectangle','oval','area') and start!=pt:a.change(lambda:a.shape(n,mode,start,pt),n)
            elif mode in ('text','note','image','signature','link','stamp','check','cross','dot','square','field'):a.insert_at(n,pt,mode)
        doc=a.doc; QTimer.singleShot(0,finish)

    def mouseDoubleClickEvent(self,e):
        self.start=None; self.points=[]; 
        if self.app.action_mode in (None,'select','edit'):self.app.edit_at(self.n,self.point(e.position()))

class Signature(QWidget):
    def __init__(self):super().__init__(); self.setMinimumSize(420,180); self.lines=[]; self.current=None
    def paintEvent(self,e):
        q=QPainter(self); q.fillRect(self.rect(),Qt.white); q.setPen(QPen(Qt.black,2)); q.setRenderHint(QPainter.Antialiasing)
        for line in self.lines:
            for a,b in zip(line,line[1:]):q.drawLine(a,b)
    def mousePressEvent(self,e):self.current=[e.position()]; self.lines.append(self.current)
    def mouseMoveEvent(self,e):
        if self.current is not None:self.current.append(e.position()); self.update()
    def mouseReleaseEvent(self,e):self.current=None

class Studio3(App):
    def __init__(self):
        super().__init__(); self.undo_stack=[]; self.redo_stack=[]; self.active_sheet=None; self.sheets=[]; self.signature=None; self.present=False; self.source=''; self.saved=None
        split=self.editor; old=split.widget(1); old.setParent(None); self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setAlignment(Qt.AlignHCenter); split.addWidget(self.scroll); split.setStretchFactor(1,1); self.scroll.verticalScrollBar().valueChanged.connect(self.track)
        self.scroll.viewport().installEventFilter(self); self.tabs.clear(); self.ribbon.setIconSize(QSize(22,22)); self.ribbon.setStyleSheet(''); self.tabs.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        def tool(label,ico,mode):return (label,ico,lambda:self.mode(mode))
        groups=[('Inicio',[('Inicio','go-home',self.go_home),('Abrir','document-open',self.open),('Guardar','document-save',self.save),tool('Seleccionar','edit-select-all','select'),('Imprimir','print',self.print_pdf),('Ajustar','zoom-fit-width',self.fit_width),('Presentar','present',self.presentation),('Buscar','search',self.find_text),('OCR','search',self.ocr)]),
        ('Comentario',[tool('Resaltar','draw-highlight','highlight'),tool('Subrayar','underline','underline'),tool('Tachar','strike','strike'),tool('Área','rectangle','area'),tool('Línea','line','line'),tool('Rectángulo','rectangle','rectangle'),tool('Óvalo','oval','oval'),tool('Dibujar','draw-freehand','ink'),tool('Texto','insert-text','text'),tool('Nota','document-edit','note'),tool('Sello','stamp','stamp'),('Colores','palette',self.colors)]),
        ('Editar',[tool('Editar texto','insert-text','edit'),tool('Añadir texto','insert-text','text'),tool('Imagen','insert-image','image'),tool('Enlace','link','link'),('Marca de agua','stamp',lambda:self.page_text('watermark')),('Numerar','file',lambda:self.page_text('number')),('Encabezado','file',lambda:self.page_text('header')),('Firma','document-sign',self.make_signature),('Reemplazar','edit-find-replace',self.replace)]),
        ('Formulario',[tool('Texto','insert-text','text'),tool('Imagen','insert-image','image'),('Firma','document-sign',self.make_signature),tool('Campo','rectangle','field'),tool('✓','check','check'),tool('×','cross','cross'),tool('●','oval','dot'),tool('■','rectangle','square')]),
        ('Página',[('Nueva página','document-new',self.new_page),('Extraer','document-export',self.extract),('Eliminar','edit-delete',self.delete),('Insertar PDF','document-new',self.merge),('Recortar','rectangle',self.crop),('Girar izquierda','object-rotate-right',lambda:self.rotate_by(-90)),('Girar derecha','object-rotate-right',self.rotate)]),
        ('Herramientas',[('Convertir','document-export',self.convert_menu),('Comprimir','document-save',self.save),('Unir','document-new',self.merge),('Dividir','document-export',lambda:self.tool('Dividir PDF')),('Firma','document-sign',self.make_signature),('Contraseña','lock',self.protect),('Quitar contraseña','lock',self.save)])]
        for name,items in groups:
            p=QWidget(); l=QHBoxLayout(p); l.setContentsMargins(4,2,4,2)
            for text,icon,fn in items:
                b=QToolButton(); b.setText(text); b.setIcon(self.ico(icon)); b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon); b.clicked.connect(lambda checked=False,f=fn:f()); l.addWidget(b)
            l.insertStretch(0); l.addStretch(); self.tabs.addTab(p,name)
        self.footer=QWidget(); l=QHBoxLayout(self.footer); l.setContentsMargins(0,0,0,0); self.counter=QLabel('0 / 0'); l.addWidget(self.counter)
        for text,fn in [('◀',lambda:self.select(self.page-1)),('▶',lambda:self.select(self.page+1))]:b=QPushButton(text); b.clicked.connect(fn); l.addWidget(b)
        l.addStretch(); self.zlabel=QLabel('130%'); self.slider=QSlider(Qt.Horizontal); self.slider.setRange(30,300); self.slider.setValue(130); self.slider.setFixedWidth(120); self.slider.valueChanged.connect(lambda v:self.set_zoom(v/100)); l.addWidget(self.slider); l.addWidget(self.zlabel)
        for text,fn in [('−',lambda:self.scale(.8)),('+',lambda:self.scale(1.25)),('Ajustar',self.fit_width),('Presentar',self.presentation),('Pantalla completa',self.fullscreen)]:b=QPushButton(text); b.clicked.connect(fn); l.addWidget(b)
        self.statusBar().addPermanentWidget(self.footer,1); self.footer.hide()
        for b in self.footer.findChildren(QPushButton):
            name={'◀':'prev','▶':'next','−':'minus','+':'plus','Ajustar':'zoom-fit-width','Presentar':'present','Pantalla completa':'full'}.get(b.text()); b.setToolTip(b.text()); b.setText(''); b.setIcon(self.ico(name)); b.setIconSize(QSize(19,19)); b.setFixedSize(34,32)
        self.pages.setViewMode(QListView.IconMode); self.pages.setFlow(QListView.TopToBottom); self.pages.setWrapping(False); self.pages.setResizeMode(QListView.Adjust); self.pages.setIconSize(QSize(92,125)); self.pages.setGridSize(QSize(145,155)); self.pages.setFixedWidth(170)
        self.ink_color=(.85,.15,.2); self.mark_color=(1,.85,0); self.note_color=(1,.75,0); self.dark=False; self.setWindowIcon(svg_icon('file','#3478c9'))
        theme=QAction('Cambiar tema',self); theme.setShortcut('Ctrl+Shift+D'); theme.triggered.connect(self.toggle_theme); self.addAction(theme)
        self.recent.header().setSectionResizeMode(0,QHeaderView.Stretch); self.recent.header().setSectionResizeMode(1,QHeaderView.Stretch); self.recent.header().setSectionResizeMode(2,QHeaderView.ResizeToContents)
        for b in self.home.findChildren(QPushButton):
            if b.objectName()=='tile':b.setText(b.text().replace('▤   ','')); b.setIcon(svg_icon('document-export','#3478c9')); b.setIconSize(QSize(28,28))
        for label in self.home.findChildren(QLabel):
            if label.text()=='PDF':label.setText(''); label.setPixmap(svg_icon('file','#3478c9').pixmap(76,76))
            elif label.text().startswith('Versión'):label.setText('Versión 0.5')
        self.home.layout().setContentsMargins(18,18,18,18); self.home.layout().setSpacing(20)
        self.home.findChild(QTabWidget).setMaximumHeight(330)
        for key,fn in [('Ctrl+Z',self.undo),('Ctrl+Y',self.redo),('Ctrl+Shift+Z',self.redo),('Ctrl+C',self.copy_text),('Ctrl+S',self.save),('F11',self.fullscreen),('Escape',self.escape)]:a=QAction(self); a.setShortcut(QKeySequence(key)); a.triggered.connect(fn); self.addAction(a)
    def colors(self):
        choices=['Resaltado / subrayado','Nota','Dibujo / figuras']; name,ok=QInputDialog.getItem(self,'Color','Herramienta',choices,0,False)
        if not ok:return
        attr=dict(zip(choices,['mark_color','note_color','ink_color']))[name]; c=QColorDialog.getColor(QColor.fromRgbF(*getattr(self,attr)),self)
        if c.isValid():setattr(self,attr,(c.redF(),c.greenF(),c.blueF()))
    def annotate(self,n,mode,data):
        p=self.doc[n]; fn={'ink':p.add_ink_annot,'highlight':p.add_highlight_annot,'underline':p.add_underline_annot,'strike':p.add_strikeout_annot}[mode]; an=fn(data); an.set_colors(stroke=self.ink_color if mode=='ink' else self.mark_color); an.update()
    def shape(self,n,mode,a,b):
        p=self.doc[n]; r=fitz.Rect(a,b).normalize()
        if r.is_empty and mode!='line':return
        an=p.add_line_annot(a,b) if mode=='line' else p.add_circle_annot(r) if mode=='oval' else p.add_rect_annot(r); an.set_colors(stroke=self.mark_color if mode=='area' else self.ink_color,fill=self.mark_color if mode=='area' else None); an.update(opacity=.25 if mode=='area' else 1)
    def rotate_by(self,d):
        if self.doc:self.change(lambda:self.doc[self.page].set_rotation((self.doc[self.page].rotation+d)%360))
    def new_page(self):
        if self.doc:self.change(lambda:self.doc.new_page(pno=self.page+1))
    def crop(self):
        if not self.doc:return
        v,ok=QInputDialog.getDouble(self,'Recortar','Margen en puntos',20,0,200,1)
        if ok:
            def op():
                p=self.doc[self.page]; r=p.cropbox; p.set_cropbox(fitz.Rect(r.x0+v,r.y0+v,r.x1-v,r.y1-v))
            self.change(op)
    def page_text(self,mode):
        if not self.doc:return
        t,ok=QInputDialog.getText(self,'Texto','Contenido:') if mode!='number' else ('',True)
        if not ok:return
        def op():
            for i,p in enumerate(self.doc):
                r=p.rect; p.insert_text((36,r.height-25 if mode=='number' else r.height/2 if mode=='watermark' else 25),str(i+1) if mode=='number' else t,fontsize=28 if mode=='watermark' else 10,color=(.5,.5,.5),fill_opacity=.35 if mode=='watermark' else 1)
        self.change(op)
    def convert_menu(self):
        f,ok=QInputDialog.getItem(self,'Convertir','Formato',['DOCX','XLSX','PNG','JPEG','TXT','PPTX','XML','RTF'],0,False)
        if ok:self.convert(f,True)
    def find_text(self):
        if not self.doc:return
        t,ok=QInputDialog.getText(self,'Buscar','Texto:')
        if ok and t:
            for n in range(len(self.doc)):
                words=self.doc[n].get_text('words'); rs=self.doc[n].search_for(t)
                if rs:self.select(n); self.sheets[n].selected=[w for w in words if any(fitz.Rect(w[:4]).intersects(r) for r in rs)]; self.active_sheet=self.sheets[n]; self.active_sheet.update(); return
            self.statusBar().showMessage('Sin resultados',3000)
    def ocr(self):
        if not self.doc:return
        try:
            p=self.doc[self.page]; tp=p.get_textpage_ocr(language='spa+eng',dpi=150,full=True); t=p.get_text(textpage=tp); d=QDialog(self); d.setWindowTitle('OCR — texto reconocido'); l=QVBoxLayout(d); e=QPlainTextEdit(t); l.addWidget(e); d.resize(650,450); d.exec()
        except Exception as e:self.error(str(e)+'\nInstala tesseract y los idiomas spa/eng.')
    def print_pdf(self):
        if not self.doc:return
        from PySide6.QtPrintSupport import QPrinter,QPrintDialog
        printer=QPrinter(); d=QPrintDialog(printer,self)
        if d.exec()!=QDialog.Accepted:return
        q=QPainter(printer)
        if not q.isActive():return self.error('No se pudo iniciar impresión')
        try:
            for i,p in enumerate(self.doc):
                if i:printer.newPage()
                pix=p.get_pixmap(matrix=fitz.Matrix(2,2)); im=QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format_RGB888).copy(); r=q.viewport(); im=im.scaled(r.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation); q.drawImage((r.width()-im.width())//2,(r.height()-im.height())//2,im)
        finally:q.end()
    def protect(self):
        if not self.doc:return
        t,ok=QInputDialog.getText(self,'Contraseña','Contraseña de apertura',QLineEdit.Password)
        if not ok or not t:return
        f,_=QFileDialog.getSaveFileName(self,'Guardar protegido','','PDF (*.pdf)')
        if not f:return
        if not f.lower().endswith('.pdf'):f+='.pdf'
        if Path(f).resolve()==Path(self.source).resolve():return self.error('No sobrescribas el original')
        try:self.doc.save(f,encryption=fitz.PDF_ENCRYPT_AES_256,user_pw=t,owner_pw=t,garbage=4)
        except Exception as e:self.error(e)
    def ico(self,name):return svg_icon(name, '#b9bec8' if getattr(self,'dark',False) else '#626975')
    def toggle_theme(self):
        self.dark=not self.dark; QApplication.instance().setStyleSheet(style(self.dark))
    def go_home(self):
        super().go_home()
        if hasattr(self,'footer'):self.footer.hide()
    def load(self,p):
        old=self.doc; super().load(p)
        if self.doc is not old and self.doc:
            self.source=p; self.undo_stack=[]; self.redo_stack=[]; self.saved=self.snapshot(); self.footer.show()
    def snapshot(self):return self.doc.tobytes(garbage=0)
    def change(self,fn,n=None):
        if not self.doc:return
        before=self.snapshot()
        try:fn(); self.undo_stack.append(before); self.undo_stack=self.undo_stack[-12:]; self.redo_stack.clear(); self.dirty=True; self.refresh(self.page if n is None else n) if n is None or len(self.sheets)!=len(self.doc) else self.update_sheet(n)
        except Exception as e:self.restore(before); self.error(e)
    def update_sheet(self,n):
        sheet=self.sheets[n]; sheet.pm=None; sheet.selected=[]; sheet.update(); pix=self.doc[n].get_pixmap(matrix=fitz.Matrix(.15,.15),alpha=False); im=QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format_RGB888).copy(); self.pages.item(n).setIcon(QIcon(QPixmap.fromImage(im)))
    def restore(self,data):
        d=fitz.open('pdf',data); self.doc.close(); self.doc=d; self.dirty=True; self.refresh(min(self.page,len(d)-1))
    def undo(self):
        if self.undo_stack:self.redo_stack.append(self.snapshot()); self.restore(self.undo_stack.pop())
    def redo(self):
        if self.redo_stack:self.undo_stack.append(self.snapshot()); self.restore(self.redo_stack.pop())
    def refresh(self,i):
        if not self.doc:return
        self.page=max(0,min(i,len(self.doc)-1)); self.active_sheet=None; self.pages.blockSignals(True); self.pages.clear(); self.pages.addItems([f'Página {n+1}' for n in range(len(self.doc))]); self.pages.setCurrentRow(self.page); self.pages.blockSignals(False)
        self.sheets=[]; body=QWidget(); body.setObjectName("paperCanvas"); l=QVBoxLayout(body); l.setAlignment(Qt.AlignHCenter|Qt.AlignTop); l.setSpacing(12)
        for n in range(len(self.doc)):
            s=Sheet(self,n); self.sheets.append(s); l.addWidget(s,0,Qt.AlignHCenter)
        for n in range(len(self.doc)):
            pix=self.doc[n].get_pixmap(matrix=fitz.Matrix(.15,.15),alpha=False); im=QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format_RGB888).copy(); self.pages.item(n).setIcon(QIcon(QPixmap.fromImage(im)))
        self.scroll.setWidget(body); self.counter.setText(f'{self.page+1} / {len(self.doc)}'); target=self.page; QTimer.singleShot(0,lambda:self.select(target))
    def select(self,i):
        if not self.doc or not 0<=i<len(self.sheets):return
        self.page=i; self.scroll.verticalScrollBar().setValue(self.sheets[i].y()); self.counter.setText(f'{i+1} / {len(self.doc)}')
    def track(self,v):
        if not self.sheets:return
        y=v+self.scroll.viewport().height()/3; i=min(range(len(self.sheets)),key=lambda n:abs(self.sheets[n].y()+self.sheets[n].height()/2-y)); self.page=i; self.pages.blockSignals(True); self.pages.setCurrentRow(i); self.pages.blockSignals(False); self.counter.setText(f'{i+1} / {len(self.sheets)}')
        for s in self.sheets:
            if abs(s.y()-v)>self.scroll.viewport().height()*3+s.height():s.pm=None
    def render(self):
        if self.sheets:self.sheets[self.page].pm=None; self.sheets[self.page].update()
    def set_zoom(self,z):
        if not self.doc:return
        i=self.page; self.zoom=max(.3,min(3,z)); self.slider.blockSignals(True); self.slider.setValue(round(self.zoom*100)); self.slider.blockSignals(False); self.zlabel.setText(f'{self.zoom:.0%}'); self.refresh(i)
    def scale(self,f):self.set_zoom(self.zoom*f)
    def fit_width(self):
        if self.doc:self.set_zoom((self.scroll.viewport().width()-35)/self.doc[self.page].rect.width)
    def eventFilter(self,o,e):
        from PySide6.QtCore import QEvent
        if e.type()==QEvent.Wheel and e.modifiers()&Qt.ControlModifier:self.scale(1.12 if e.angleDelta().y()>0 else 1/1.12); return True
        return super().eventFilter(o,e)
    def mode(self,m):self.action_mode=m; self.statusBar().showMessage('Herramienta: '+m,2500)
    def copy_text(self):
        if self.active_sheet:QApplication.clipboard().setText(' '.join(w[4] for w in self.active_sheet.selected))
    def edit_at(self,n,pt):
        p=self.doc[n]
        for block in p.get_text('dict')['blocks']:
            for line in block.get('lines',[]):
                for s in line['spans']:
                    r=fitz.Rect(s['bbox'])
                    if pt not in r:continue
                    if p.rotation or abs(line.get('dir',(1,0))[1])>.01:return self.error('Edición integrada disponible para texto horizontal sin rotación.')
                    sheet=self.sheets[n]; z=self.zoom
                    def commit(t):
                        if t==s['text']:return
                        def op():
                            page=self.doc[n]; c=s['color']; color=((c>>16&255)/255,(c>>8&255)/255,(c&255)/255)
                            page.add_redact_annot(r,fill=False); page.apply_redactions(images=0,graphics=0); page.insert_text(s['origin'],t,fontsize=s['size'],color=color,fontname='helv')
                        QTimer.singleShot(0,lambda:self.change(op,n))
                    ed=Inline(sheet,s['text'],commit); font=QFont('Liberation Sans'); font.setPixelSize(max(8,round(s['size']*z))); ed.setFont(font); ed.setGeometry(round(r.x0*z),round(r.y0*z),min(sheet.width()-round(r.x0*z),max(100,round(r.width*z)+20)),max(22,round(r.height*z)+5)); ed.show(); ed.setFocus(); ed.selectAll(); return
    def insert_at(self,n,pt,m):
        if m=='text':
            sheet=self.sheets[n]; z=self.zoom; pos=pt*self.doc[n].rotation_matrix
            def commit(t):
                if t.strip():QTimer.singleShot(0,lambda:self.change(lambda:self.doc[n].insert_text(pt,t,fontsize=12),n))
            ed=Inline(sheet,'',commit); ed.setGeometry(int(pos.x*z),int(pos.y*z)-15,max(80,min(300,sheet.width()-int(pos.x*z))),28); ed.show(); ed.setFocus()
        elif m=='note':
            t,ok=QInputDialog.getMultiLineText(self,'Nota','Comentario:')
            if ok and t:
                def op():
                    an=self.doc[n].add_text_annot(pt,t); an.set_colors(stroke=self.note_color); an.update()
                self.change(op,n)
        elif m in ('link','stamp','field','check','cross','dot','square'):
            def op():
                p=self.doc[n]; r=fitz.Rect(pt.x,pt.y,pt.x+100,pt.y+24)
                if m=='link':
                    t,ok=QInputDialog.getText(self,'Enlace','URL:')
                    if ok and t:p.insert_link({'kind':fitz.LINK_URI,'from':r,'uri':t})
                elif m=='stamp':p.add_stamp_annot(r)
                elif m=='field':
                    w=fitz.Widget(); w.field_name='Campo_'+str(p.xref)+'_'+str(len(list(p.widgets() or []))); w.field_type=fitz.PDF_WIDGET_TYPE_TEXT; w.rect=r; p.add_widget(w)
                elif m in ('dot','square'):
                    r=fitz.Rect(pt.x,pt.y,pt.x+10,pt.y+10); (p.draw_oval if m=='dot' else p.draw_rect)(r,color=(0,0,0),fill=(0,0,0))
                else:
                    p.draw_line(pt,pt+fitz.Point(5,7)); p.draw_line(pt+fitz.Point(5,7),pt+fitz.Point(12,-5)) if m=='check' else p.draw_line(pt+fitz.Point(0,7),pt+fitz.Point(5,0))
            self.change(op,n)
        elif m=='signature' and self.signature:
            lines=self.signature; self.change(lambda:self.doc[n].add_ink_annot([[fitz.Point(pt.x+x,pt.y+y) for x,y in line] for line in lines]),n)
        else:
            f,_=QFileDialog.getOpenFileName(self,'Imagen','','Imágenes (*.png *.jpg *.jpeg)')
            if f:self.change(lambda:self.doc[n].insert_image(fitz.Rect(pt.x,pt.y,pt.x+120,pt.y+80),filename=f),n)
    def make_signature(self):
        d=QDialog(self); d.setWindowTitle('Firma manuscrita'); l=QVBoxLayout(d); pad=Signature(); l.addWidget(pad); clear=QPushButton('Limpiar'); clear.clicked.connect(lambda:(pad.lines.clear(),pad.update())); l.addWidget(clear); b=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel); b.accepted.connect(d.accept); b.rejected.connect(d.reject); l.addWidget(b); imp=QPushButton('Importar imagen'); imp.clicked.connect(lambda:d.done(2)); l.addWidget(imp); result=d.exec()
        if result==2:self.mode('image')
        elif result==QDialog.Accepted and any(len(x)>1 for x in pad.lines):self.signature=[[(p.x()*.4,p.y()*.4) for p in line] for line in pad.lines if len(line)>1]; self.mode('signature')
    def rotate(self):
        if self.doc:self.change(lambda:self.doc[self.page].set_rotation((self.doc[self.page].rotation+90)%360))
    def delete(self):
        if self.doc and len(self.doc)>1 and QMessageBox.question(self,'Eliminar','¿Eliminar página?')==QMessageBox.Yes:self.change(lambda:self.doc.delete_page(self.page))
    def merge(self):
        if not self.doc:return
        f,_=QFileDialog.getOpenFileName(self,'Unir','','PDF (*.pdf)')
        if f:
            def op():
                with fitz.open(f) as d:self.doc.insert_pdf(d)
            self.change(op)
    def replace(self):
        if not self.doc:return
        a,ok=QInputDialog.getText(self,'Reemplazar','Buscar:')
        if not ok or not a:return
        b,ok=QInputDialog.getText(self,'Reemplazar','Nuevo texto:')
        if not ok:return
        def op():
            p=self.doc[self.page]; rs=p.search_for(a)
            for r in rs:p.add_redact_annot(r,fill=False)
            p.apply_redactions(images=0,graphics=0)
            for r in rs:p.insert_text((r.x0,r.y1-2),b,fontsize=r.height*.7)
        self.change(op)
    def save(self):
        if not self.doc:return
        f,_=QFileDialog.getSaveFileName(self,'Guardar copia','','PDF (*.pdf)')
        if not f:return
        if not f.lower().endswith('.pdf'):f+='.pdf'
        if Path(f).resolve()==Path(self.source).resolve():return self.error('Selecciona otro archivo para proteger el original')
        try:self.doc.save(f,garbage=4,deflate=True); self.dirty=False
        except Exception as e:self.error(e)
    def fullscreen(self):
        if self.isFullScreen():self.escape()
        else:self.showFullScreen()
    def presentation(self):
        if not self.doc:return
        self.present=True; self.ribbon.hide(); self.pages.hide(); self.statusBar().hide(); self.showFullScreen(); self.fit_width()
    def escape(self):
        self.action_mode=None
        if self.present:self.present=False; self.pages.show(); self.statusBar().show(); self.ribbon.show()
        if self.isFullScreen():self.showNormal()

if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion'); app.setStyleSheet(style(False))
    w=Studio3(); w.show(); sys.exit(app.exec())
