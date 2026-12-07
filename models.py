from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
import bcrypt

db = SQLAlchemy()

class Lote(db.Model):
    __tablename__ = 'lotes'
    
    id_lote = db.Column(db.Integer, primary_key=True)
    numero_lote = db.Column(db.String(50), unique=True, nullable=False)
    propietario = db.Column(db.String(100), nullable=False)
    estado_expensa = db.Column(db.String(20), default='Al día')  # 'Al día', 'Deudor'
    fecha_alta = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    usuarios = db.relationship('Usuario', backref='lote', lazy=True)
    integrantes = db.relationship('IntegranteLote', backref='lote', lazy=True, cascade='all, delete-orphan')
    comprobantes = db.relationship('Comprobante', backref='lote', lazy=True, cascade='all, delete-orphan')
    visitas = db.relationship('Visita', backref='lote', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<Lote {self.numero_lote} - {self.propietario}>"


class Usuario(db.Model, UserMixin):
    __tablename__ = 'usuarios'
    
    id_usuario = db.Column(db.Integer, primary_key=True)
    usuario = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    nombre = db.Column(db.String(50), nullable=False)
    apellido = db.Column(db.String(50), nullable=False)
    rol = db.Column(db.String(30), nullable=False)  # 'Superadministrador', 'Administrador', 'Encargado', 'Usuario del Lote', 'Sereno'
    activo = db.Column(db.Boolean, default=True)
    primer_acceso = db.Column(db.Boolean, default=True)
    lote_id = db.Column(db.Integer, db.ForeignKey('lotes.id_lote'), nullable=True)

    # Required for Flask-Login compatibility
    def get_id(self):
        return str(self.id_usuario)

    def set_password(self, password):
        salt = bcrypt.gensalt()
        self.password = bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

    def check_password(self, password):
        try:
            return bcrypt.checkpw(password.encode('utf-8'), self.password.encode('utf-8'))
        except Exception:
            return False

    def __repr__(self):
        return f"<Usuario {self.usuario} ({self.rol})>"


class IntegranteLote(db.Model):
    __tablename__ = 'integrantes_lote'
    
    id_integrante = db.Column(db.Integer, primary_key=True)
    lote_id = db.Column(db.Integer, db.ForeignKey('lotes.id_lote'), nullable=False)
    nombre = db.Column(db.String(50), nullable=False)
    apellido = db.Column(db.String(50), nullable=False)
    dni = db.Column(db.String(20), nullable=False)

    def __repr__(self):
        return f"<Integrante {self.nombre} {self.apellido} - DNI {self.dni}>"


class Comprobante(db.Model):
    __tablename__ = 'comprobantes'
    
    id_comprobante = db.Column(db.Integer, primary_key=True)
    lote_id = db.Column(db.Integer, db.ForeignKey('lotes.id_lote'), nullable=False)
    mes_abonado = db.Column(db.Integer, nullable=False)
    anio_abonado = db.Column(db.Integer, nullable=False)
    fecha_pago = db.Column(db.Date, nullable=False)
    importe = db.Column(db.Float, nullable=False)
    archivo = db.Column(db.String(255), nullable=False)
    fecha_carga = db.Column(db.DateTime, default=datetime.utcnow)
    estado = db.Column(db.String(30), default='Pendiente de Validación')  # 'Pendiente de Validación', 'Aprobado', 'Rechazado'
    fecha_validacion = db.Column(db.DateTime, nullable=True)
    usuario_validacion = db.Column(db.String(50), nullable=True)
    observaciones = db.Column(db.Text, nullable=True)

    def __repr__(self):
        return f"<Comprobante Lote {self.lote_id} - {self.mes_abonado}/{self.anio_abonado} - {self.estado}>"


class Visita(db.Model):
    __tablename__ = 'visitas'
    
    id_visita = db.Column(db.Integer, primary_key=True)
    lote_id = db.Column(db.Integer, db.ForeignKey('lotes.id_lote'), nullable=False)
    dni = db.Column(db.String(20), nullable=False)
    nombre = db.Column(db.String(50), nullable=False)
    apellido = db.Column(db.String(50), nullable=False)
    fecha_programada = db.Column(db.Date, nullable=False)
    observaciones = db.Column(db.Text, nullable=True)
    estado = db.Column(db.String(30), default='Pendiente')  # 'Pendiente', 'Dentro del Barrio', 'Finalizada'

    # Relationships
    vehiculo = db.relationship('Vehiculo', backref='visita', uselist=False, cascade='all, delete-orphan')
    movimientos = db.relationship('MovimientoVisita', backref='visita', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<Visita {self.nombre} {self.apellido} - DNI {self.dni} - Lote {self.lote_id}>"


class Vehiculo(db.Model):
    __tablename__ = 'vehiculos'
    
    id_vehiculo = db.Column(db.Integer, primary_key=True)
    visita_id = db.Column(db.Integer, db.ForeignKey('visitas.id_visita'), nullable=False)
    patente = db.Column(db.String(20), nullable=False)
    marca = db.Column(db.String(50), nullable=False)
    modelo = db.Column(db.String(50), nullable=False)

    def __repr__(self):
        return f"<Vehiculo Patente {self.patente} - {self.marca} {self.modelo}>"


class MovimientoVisita(db.Model):
    __tablename__ = 'movimientos_visita'
    
    id_movimiento = db.Column(db.Integer, primary_key=True)
    visita_id = db.Column(db.Integer, db.ForeignKey('visitas.id_visita'), nullable=False)
    fecha_hora_ingreso = db.Column(db.DateTime, nullable=True)
    fecha_hora_salida = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f"<Movimiento Visita ID {self.visita_id}: Ingreso={self.fecha_hora_ingreso}, Salida={self.fecha_hora_salida}>"


class Auditoria(db.Model):
    __tablename__ = 'auditoria'
    
    id_auditoria = db.Column(db.Integer, primary_key=True)
    usuario = db.Column(db.String(50), nullable=False)
    rol = db.Column(db.String(30), nullable=False)
    ip = db.Column(db.String(45), nullable=False)
    accion = db.Column(db.String(255), nullable=False)
    fecha_hora = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Auditoria {self.usuario} - {self.accion} - {self.fecha_hora}>"


class Backup(db.Model):
    __tablename__ = 'backups'
    
    id_backup = db.Column(db.Integer, primary_key=True)
    fecha_generacion = db.Column(db.DateTime, default=datetime.utcnow)
    usuario = db.Column(db.String(50), nullable=False)
    archivo = db.Column(db.String(255), nullable=False)

    def __repr__(self):
        return f"<Backup {self.archivo} - Generado por {self.usuario}>"
