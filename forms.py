import re
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileRequired, FileAllowed
from wtforms import StringField, PasswordField, SubmitField, SelectField, BooleanField, IntegerField, FloatField, DateField, TextAreaField
from wtforms.validators import DataRequired, Length, EqualTo, Optional, ValidationError, NumberRange

# Regex for Argentinian license plates (patentes)
# Formato viejo: ABC123 (3 letras, 3 números)
# Formato nuevo (Mercosur): AB123CD (2 letras, 3 números, 2 letras)
PATENTE_REGEX_OLD = re.compile(r'^[A-Z]{3}\d{3}$', re.IGNORECASE)
PATENTE_REGEX_NEW = re.compile(r'^[A-Z]{2}\d{3}[A-Z]{2}$', re.IGNORECASE)

class LoginForm(FlaskForm):
    usuario = StringField('Usuario', validators=[DataRequired(message="El usuario es obligatorio"), Length(min=3, max=50)])
    password = PasswordField('Contraseña', validators=[DataRequired(message="La contraseña es obligatoria")])
    submit = SubmitField('Iniciar Sesión')


class PasswordChangeForm(FlaskForm):
    password = PasswordField('Nueva Contraseña', validators=[
        DataRequired(message="La nueva contraseña es obligatoria"),
        Length(min=6, message="La contraseña debe tener al menos 6 caracteres")
    ])
    confirm_password = PasswordField('Confirmar Nueva Contraseña', validators=[
        DataRequired(message="Debe confirmar la contraseña"),
        EqualTo('password', message="Las contraseñas deben coincidir")
    ])
    submit = SubmitField('Cambiar Contraseña')


class LoteForm(FlaskForm):
    numero_lote = StringField('Número de Lote', validators=[DataRequired(message="El número de lote es obligatorio"), Length(max=50)])
    propietario = StringField('Propietario', validators=[DataRequired(message="El nombre del propietario es obligatorio"), Length(max=100)])
    estado_expensa = SelectField('Estado de Expensa', choices=[('Al día', 'Al día'), ('Deudor', 'Deudor')], default='Al día')
    submit = SubmitField('Guardar')


class UsuarioForm(FlaskForm):
    usuario = StringField('Usuario (Username)', validators=[DataRequired(message="El nombre de usuario es obligatorio"), Length(min=3, max=50)])
    nombre = StringField('Nombre', validators=[DataRequired(message="El nombre es obligatorio"), Length(max=50)])
    apellido = StringField('Apellido', validators=[DataRequired(message="El apellido es obligatorio"), Length(max=50)])
    rol = SelectField('Rol', choices=[
        ('Superadministrador', 'Superadministrador'),
        ('Administrador', 'Administrador'),
        ('Encargado', 'Encargado'),
        ('Usuario del Lote', 'Usuario del Lote'),
        ('Sereno', 'Sereno')
    ], validators=[DataRequired(message="El rol es obligatorio")])
    activo = BooleanField('Usuario Activo', default=True)
    lote_id = SelectField('Lote Asociado (Opcional)', coerce=int, validators=[Optional()])
    password = PasswordField('Contraseña (Dejar en blanco para no cambiar)', validators=[Optional(), Length(min=6, message="La contraseña debe tener al menos 6 caracteres")])
    submit = SubmitField('Guardar')


class IntegranteLoteForm(FlaskForm):
    nombre = StringField('Nombre', validators=[DataRequired(message="El nombre es obligatorio"), Length(max=50)])
    apellido = StringField('Apellido', validators=[DataRequired(message="El apellido es obligatorio"), Length(max=50)])
    dni = StringField('DNI', validators=[DataRequired(message="El DNI es obligatorio"), Length(max=20)])
    submit = SubmitField('Guardar')


class ComprobanteForm(FlaskForm):
    mes_abonado = SelectField('Mes Abonado', coerce=int, choices=[
        (1, 'Enero'), (2, 'Febrero'), (3, 'Marzo'), (4, 'Abril'),
        (5, 'Mayo'), (6, 'Junio'), (7, 'Julio'), (8, 'Agosto'),
        (9, 'Septiembre'), (10, 'Octubre'), (11, 'Noviembre'), (12, 'Diciembre')
    ], validators=[DataRequired(message="El mes es obligatorio")])
    anio_abonado = IntegerField('Año Abonado', validators=[
        DataRequired(message="El año es obligatorio"),
        NumberRange(min=2020, max=2035, message="Año inválido (2020-2035)")
    ])
    fecha_pago = DateField('Fecha de Pago', format='%Y-%m-%d', validators=[DataRequired(message="La fecha de pago es obligatoria")])
    importe = FloatField('Importe ($)', validators=[
        DataRequired(message="El importe es obligatorio"),
        NumberRange(min=0.01, message="El importe debe ser mayor a 0")
    ])
    archivo = FileField('Comprobante Adjunto (PDF, PNG, JPG, JPEG)', validators=[
        FileRequired(message="Debe seleccionar un archivo"),
        FileAllowed(['pdf', 'png', 'jpg', 'jpeg'], 'Solo se permiten archivos PDF, PNG o JPG/JPEG')
    ])
    submit = SubmitField('Cargar Comprobante')


class VisitaForm(FlaskForm):
    dni = StringField('DNI', validators=[DataRequired(message="El DNI del visitante es obligatorio"), Length(max=20)])
    nombre = StringField('Nombre', validators=[DataRequired(message="El nombre es obligatorio"), Length(max=50)])
    apellido = StringField('Apellido', validators=[DataRequired(message="El apellido es obligatorio"), Length(max=50)])
    fecha_programada = DateField('Fecha Programada de Ingreso', format='%Y-%m-%d', validators=[DataRequired(message="La fecha programada es obligatoria")])
    observaciones = TextAreaField('Observaciones (Opcional)', validators=[Optional(), Length(max=500)])
    
    # Vehicle details
    posee_vehiculo = BooleanField('¿Posee vehículo?', default=False)
    patente = StringField('Patente (Patente Argentina)', validators=[Optional(), Length(max=20)])
    marca = StringField('Marca', validators=[Optional(), Length(max=50)])
    modelo = StringField('Modelo', validators=[Optional(), Length(max=50)])
    
    submit = SubmitField('Registrar Visita')

    def validate_patente(self, field):
        if self.posee_vehiculo.data:
            val = field.data.strip().upper() if field.data else ''
            if not val:
                raise ValidationError("La patente es obligatoria si posee vehículo")
            
            # Check old format (ABC123) and new format (AB123CD)
            if not (PATENTE_REGEX_OLD.match(val) or PATENTE_REGEX_NEW.match(val)):
                raise ValidationError("Formato de patente argentina inválido. Debe ser ABC123 o AB123CD")
        
    def validate_marca(self, field):
        if self.posee_vehiculo.data and not field.data:
            raise ValidationError("La marca es obligatoria si posee vehículo")

    def validate_modelo(self, field):
        if self.posee_vehiculo.data and not field.data:
            raise ValidationError("El modelo es obligatorio si posee vehículo")
