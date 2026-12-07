import os
import shutil
from datetime import datetime, date, timedelta
from flask import Blueprint, render_template, redirect, url_for, flash, request, send_from_directory, abort, send_file
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename
from sqlalchemy import and_, or_, func

from models import db, Lote, Usuario, IntegranteLote, Comprobante, Visita, Vehiculo, MovimientoVisita, Auditoria, Backup
from forms import LoginForm, PasswordChangeForm, LoteForm, UsuarioForm, IntegranteLoteForm, ComprobanteForm, VisitaForm
from config import Config

# Create the blueprint
routes_bp = Blueprint('routes', __name__)

# --- HELPERS ---

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in Config.ALLOWED_EXTENSIONS

def log_audit(usuario, rol, accion):
    """Logs actions into the DB for tracking"""
    # Try to grab the user's IP address
    ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr)
    if not ip_addr:
        ip_addr = '127.0.0.1'
    
    audit = Auditoria(
        usuario=usuario,
        rol=rol,
        ip=ip_addr,
        accion=accion,
        fecha_hora=datetime.now()
    )
    db.session.add(audit)
    db.session.commit()

def check_lote_debtor_status(lote_id):
    """
    Checks if there are any unsubmitted/debt issues or helper rule, but the main rule:
    Propietario state is either 'Al día' or 'Deudor' stored directly in Lote.estado_expensa.
    This helper returns the current estado_expensa.
    """
    lote = Lote.query.get(lote_id)
    if lote:
        return lote.estado_expensa
    return 'Al día'


# --- DECORATOR FOR ROLES ---
from functools import wraps

def role_required(roles_allowed):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for('routes.login'))
            if current_user.rol not in roles_allowed:
                flash("No tiene permisos para acceder a esta sección.", "danger")
                return redirect(url_for('routes.dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


# --- AUTHENTICATION ---

@routes_bp.route('/', methods=['GET', 'POST'])
@routes_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('routes.dashboard'))
    
    form = LoginForm()
    if form.validate_on_submit():
        user = Usuario.query.filter_by(usuario=form.usuario.data, activo=True).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            log_audit(user.usuario, user.rol, "Login exitoso")
            
            # If first access, redirect immediately to change password
            if user.primer_acceso:
                flash("Por razones de seguridad, es obligatorio cambiar su contraseña en su primer acceso.", "info")
                return redirect(url_for('routes.cambiar_password'))
                
            flash(f"Bienvenido de nuevo, {user.nombre}!", "success")
            return redirect(url_for('routes.dashboard'))
        else:
            # Audit failed login attempt
            log_audit(form.usuario.data or 'Desconocido', 'N/A', "Intento de login fallido")
            flash("Usuario o contraseña incorrectos, o cuenta inactiva.", "danger")
            
    return render_template('login.html', form=form)


@routes_bp.route('/logout')
@login_required
def logout():
    log_audit(current_user.usuario, current_user.rol, "Cierre de sesión")
    logout_user()
    flash("Sesión cerrada correctamente.", "info")
    return redirect(url_for('routes.login'))


@routes_bp.route('/cambiar-password', methods=['GET', 'POST'])
@login_required
def cambiar_password():
    form = PasswordChangeForm()
    if form.validate_on_submit():
        current_user.set_password(form.password.data)
        current_user.primer_acceso = False
        db.session.commit()
        log_audit(current_user.usuario, current_user.rol, "Cambio de contraseña obligatorio / manual")
        flash("Su contraseña se ha actualizado correctamente.", "success")
        return redirect(url_for('routes.dashboard'))
    return render_template('cambiar_password.html', form=form)


# --- DASHBOARD GENERAL ---

@routes_bp.route('/dashboard')
@login_required
def dashboard():
    # Force password change first
    if current_user.primer_acceso:
        return redirect(url_for('routes.cambiar_password'))

    rol = current_user.rol
    stats = {}
    
    # Common stats calculation for admins / summaries
    total_lotes = Lote.query.count()
    total_propietarios = Usuario.query.filter_by(rol='Usuario del Lote').count()
    total_usuarios = Usuario.query.count()
    
    # Visitas del día (today scheduled)
    today_start = date.today()
    visitas_del_dia = Visita.query.filter(Visita.fecha_programada == today_start).count()
    
    # Visitas activas (Dentro del barrio)
    visitas_activas = Visita.query.filter_by(estado='Dentro del Barrio').count()
    
    # Vehículos en el barrio
    vehiculos_dentro = Vehiculo.query.join(Visita).filter(Visita.estado == 'Dentro del Barrio').count()
    
    # Comprobantes por estado
    comprobantes_pendientes = Comprobante.query.filter_by(estado='Pendiente de Validación').count()
    comprobantes_aprobados = Comprobante.query.filter_by(estado='Aprobado').count()
    comprobantes_rechazados = Comprobante.query.filter_by(estado='Rechazado').count()
    
    # Lotes deudores vs al dia
    lotes_deudores = Lote.query.filter_by(estado_expensa='Deudor').count()
    lotes_al_dia = Lote.query.filter_by(estado_expensa='Al día').count()

    stats = {
        'total_lotes': total_lotes,
        'total_propietarios': total_propietarios,
        'total_usuarios': total_usuarios,
        'visitas_del_dia': visitas_del_dia,
        'visitas_activas': visitas_activas,
        'vehiculos_dentro': vehiculos_dentro,
        'comprobantes_pendientes': comprobantes_pendientes,
        'comprobantes_aprobados': comprobantes_aprobados,
        'comprobantes_rechazados': comprobantes_rechazados,
        'lotes_deudores': lotes_deudores,
        'lotes_al_dia': lotes_al_dia
    }

    if rol == 'Superadministrador':
        return render_template('dashboards/superadmin.html', stats=stats)
        
    elif rol == 'Administrador':
        return render_template('dashboards/administrador.html', stats=stats)
        
    elif rol == 'Encargado':
        # Encargado dashboard wants total collected amount
        total_recaudado = db.session.query(func.sum(Comprobante.importe)).filter(Comprobante.estado == 'Aprobado').scalar() or 0.0
        stats['total_recaudado'] = total_recaudado
        return render_template('dashboards/encargado.html', stats=stats)
        
    elif rol == 'Usuario del Lote':
        if not current_user.lote_id:
            flash("Este usuario de lote no tiene un lote asociado. Por favor contacte al administrador.", "warning")
            return render_template('dashboards/propietario.html', stats=stats, lote=None)
            
        lote = Lote.query.get(current_user.lote_id)
        
        # Propietario stats
        ultimo_aprobado = Comprobante.query.filter(
            and_(Comprobante.lote_id == lote.id_lote, Comprobante.estado == 'Aprobado')
        ).order_by(Comprobante.anio_abonado.desc(), Comprobante.mes_abonado.desc()).first()
        
        pagos_aprobados = Comprobante.query.filter_by(lote_id=lote.id_lote, estado='Aprobado').count()
        pagos_pendientes = Comprobante.query.filter_by(lote_id=lote.id_lote, estado='Pendiente de Validación').count()
        
        # Calculate next period due (roughly)
        proximo_periodo = "N/A"
        if ultimo_aprobado:
            m = ultimo_aprobado.mes_abonado + 1
            a = ultimo_aprobado.anio_abonado
            if m > 12:
                m = 1
                a += 1
            meses_nombres = {
                1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril',
                5: 'Mayo', 6: 'Junio', 7: 'Julio', 8: 'Agosto',
                9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre'
            }
            proximo_periodo = f"{meses_nombres[m]} {a}"
        else:
            proximo_periodo = "Mes Actual"
            
        return render_template('dashboards/propietario.html', stats={
            'ultimo_aprobado': ultimo_aprobado,
            'proximo_periodo': proximo_periodo,
            'estado_expensa': lote.estado_expensa,
            'pagos_aprobados': pagos_aprobados,
            'pagos_pendientes': pagos_pendientes
        }, lote=lote)
        
    elif rol == 'Sereno':
        # Sereno is redirected to his operational control console
        return redirect(url_for('routes.sereno_console'))

    return redirect(url_for('routes.logout'))


# --- USUARIOS MANAGEMENT (Admin/Superadmin) ---

@routes_bp.route('/usuarios')
@login_required
@role_required(['Superadministrador', 'Administrador'])
def usuarios_index():
    usuarios = Usuario.query.all()
    return render_template('usuarios/index.html', usuarios=usuarios)


@routes_bp.route('/usuarios/crear', methods=['GET', 'POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def usuarios_crear():
    form = UsuarioForm()
    # Populate lotes choice dynamically
    lotes = Lote.query.order_by(Lote.numero_lote).all()
    form.lote_id.choices = [(0, '--- Sin lote ---')] + [(l.id_lote, f"Lote {l.numero_lote} ({l.propietario})") for l in lotes]
    
    if form.validate_on_submit():
        # Check if username exists
        existing = Usuario.query.filter_by(usuario=form.usuario.data).first()
        if existing:
            flash("El nombre de usuario ya existe.", "danger")
            return render_template('usuarios/crear.html', form=form)
            
        new_pass = (form.password.data or '').strip()
        if len(new_pass) < 6:
            form.password.errors.append("La contraseña inicial es obligatoria y debe tener al menos 6 caracteres.")
            flash("Debe ingresar una contraseña inicial válida (mínimo 6 caracteres).", "danger")
            return render_template('usuarios/crear.html', form=form)
            
        user = Usuario(
            usuario=form.usuario.data,
            nombre=form.nombre.data,
            apellido=form.apellido.data,
            rol=form.rol.data,
            activo=form.activo.data,
            primer_acceso=True, # Always force password change on creation/reset
            lote_id=form.lote_id.data if form.lote_id.data != 0 else None
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Alta de usuario: {user.usuario}")
        flash(f"Usuario {user.usuario} creado con éxito. Contraseña inicial establecida.", "success")
        return redirect(url_for('routes.usuarios_index'))
        
    return render_template('usuarios/crear.html', form=form)


@routes_bp.route('/usuarios/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def usuarios_editar(id):
    user = Usuario.query.get_or_404(id)
    form = UsuarioForm(obj=user)
    
    # Populate lotes choices
    lotes = Lote.query.order_by(Lote.numero_lote).all()
    form.lote_id.choices = [(0, '--- Sin lote ---')] + [(l.id_lote, f"Lote {l.numero_lote} ({l.propietario})") for l in lotes]
    
    if request.method == 'GET':
        form.lote_id.data = user.lote_id if user.lote_id else 0

    if form.validate_on_submit():
        # Validate unique username (excluding self)
        existing = Usuario.query.filter(and_(Usuario.usuario == form.usuario.data, Usuario.id_usuario != id)).first()
        if existing:
            flash("El nombre de usuario ya existe.", "danger")
            return render_template('usuarios/editar.html', form=form, user=user)
            
        user.usuario = form.usuario.data
        user.nombre = form.nombre.data
        user.apellido = form.apellido.data
        user.rol = form.rol.data
        user.activo = form.activo.data
        user.lote_id = form.lote_id.data if form.lote_id.data != 0 else None
        
        # If password is provided, reset it and trigger primer_acceso
        if form.password.data:
            user.set_password(form.password.data)
            user.primer_acceso = True
            log_audit(current_user.usuario, current_user.rol, f"Restablecimiento de contraseña de usuario: {user.usuario}")
            flash("Contraseña restablecida y usuario modificado con éxito.", "success")
        else:
            flash("Usuario modificado con éxito.", "success")
            
        db.session.commit()
        log_audit(current_user.usuario, current_user.rol, f"Modificación de usuario: {user.usuario}")
        return redirect(url_for('routes.usuarios_index'))
        
    return render_template('usuarios/editar.html', form=form, user=user)


@routes_bp.route('/usuarios/eliminar/<int:id>', methods=['POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def usuarios_eliminar(id):
    if current_user.id_usuario == id:
        flash("No puedes eliminarte a ti mismo.", "danger")
        return redirect(url_for('routes.usuarios_index'))
        
    user = Usuario.query.get_or_404(id)
    db.session.delete(user)
    db.session.commit()
    
    log_audit(current_user.usuario, current_user.rol, f"Baja de usuario: {user.usuario}")
    flash(f"Usuario {user.usuario} eliminado del sistema.", "success")
    return redirect(url_for('routes.usuarios_index'))


# --- LOTES MANAGEMENT (Admin/Superadmin) ---

@routes_bp.route('/lotes')
@login_required
@role_required(['Superadministrador', 'Administrador'])
def lotes_index():
    lotes = Lote.query.all()
    return render_template('lotes/index.html', lotes=lotes)


@routes_bp.route('/lotes/crear', methods=['GET', 'POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def lotes_crear():
    form = LoteForm()
    if form.validate_on_submit():
        # Validate unique lote number
        existing = Lote.query.filter_by(numero_lote=form.numero_lote.data).first()
        if existing:
            flash("El lote con este número ya existe.", "danger")
            return render_template('lotes/crear.html', form=form)
            
        lote = Lote(
            numero_lote=form.numero_lote.data,
            propietario=form.propietario.data,
            estado_expensa=form.estado_expensa.data
        )
        db.session.add(lote)
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Alta de lote: {lote.numero_lote}")
        flash(f"Lote {lote.numero_lote} creado con éxito.", "success")
        return redirect(url_for('routes.lotes_index'))
        
    return render_template('lotes/crear.html', form=form)


@routes_bp.route('/lotes/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def lotes_editar(id):
    lote = Lote.query.get_or_404(id)
    form = LoteForm(obj=lote)
    
    if form.validate_on_submit():
        # Validate unique (excluding self)
        existing = Lote.query.filter(and_(Lote.numero_lote == form.numero_lote.data, Lote.id_lote != id)).first()
        if existing:
            flash("El lote con este número ya existe.", "danger")
            return render_template('lotes/editar.html', form=form, lote=lote)
            
        estado_anterior = lote.estado_expensa
        lote.numero_lote = form.numero_lote.data
        lote.propietario = form.propietario.data
        lote.estado_expensa = form.estado_expensa.data
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Modificación de lote: {lote.numero_lote}")
        
        # Audit debt state changes
        if estado_anterior != lote.estado_expensa:
            log_audit(
                current_user.usuario,
                current_user.rol,
                f"Cambio estado expensa Lote {lote.numero_lote}: {estado_anterior} -> {lote.estado_expensa}"
            )
            
        flash(f"Lote {lote.numero_lote} modificado con éxito.", "success")
        return redirect(url_for('routes.lotes_index'))
        
    return render_template('lotes/editar.html', form=form, lote=lote)


# --- INTEGRANTES MANAGEMENT (Admin/Superadmin) ---

@routes_bp.route('/lotes/<int:lote_id>/integrantes')
@login_required
@role_required(['Superadministrador', 'Administrador'])
def integrantes_index(lote_id):
    lote = Lote.query.get_or_404(lote_id)
    integrantes = IntegranteLote.query.filter_by(lote_id=lote_id).all()
    return render_template('integrantes/index.html', lote=lote, integrantes=integrantes)


@routes_bp.route('/lotes/<int:lote_id>/integrantes/crear', methods=['GET', 'POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def integrantes_crear(lote_id):
    lote = Lote.query.get_or_404(lote_id)
    form = IntegranteLoteForm()
    if form.validate_on_submit():
        integrante = IntegranteLote(
            lote_id=lote_id,
            nombre=form.nombre.data,
            apellido=form.apellido.data,
            dni=form.dni.data
        )
        db.session.add(integrante)
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Alta integrante en Lote {lote.numero_lote}: {integrante.nombre} {integrante.apellido}")
        flash(f"Integrante {integrante.nombre} {integrante.apellido} agregado con éxito.", "success")
        return redirect(url_for('routes.integrantes_index', lote_id=lote_id))
        
    return render_template('integrantes/crear.html', form=form, lote=lote)


@routes_bp.route('/lotes/integrantes/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def integrantes_editar(id):
    integrante = IntegranteLote.query.get_or_404(id)
    lote = Lote.query.get(integrante.lote_id)
    form = IntegranteLoteForm(obj=integrante)
    
    if form.validate_on_submit():
        integrante.nombre = form.nombre.data
        integrante.apellido = form.apellido.data
        integrante.dni = form.dni.data
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Modificación integrante en Lote {lote.numero_lote}: {integrante.nombre} {integrante.apellido}")
        flash("Integrante modificado con éxito.", "success")
        return redirect(url_for('routes.integrantes_index', lote_id=lote.id_lote))
        
    return render_template('integrantes/editar.html', form=form, lote=lote, integrante=integrante)


@routes_bp.route('/lotes/integrantes/eliminar/<int:id>', methods=['POST'])
@login_required
@role_required(['Superadministrador', 'Administrador'])
def integrantes_eliminar(id):
    integrante = IntegranteLote.query.get_or_404(id)
    lote_id = integrante.lote_id
    lote = Lote.query.get(lote_id)
    
    db.session.delete(integrante)
    db.session.commit()
    
    log_audit(current_user.usuario, current_user.rol, f"Baja integrante en Lote {lote.numero_lote}: {integrante.nombre} {integrante.apellido}")
    flash(f"Integrante {integrante.nombre} {integrante.apellido} eliminado.", "success")
    return redirect(url_for('routes.integrantes_index', lote_id=lote_id))


# --- COMPROBANTES / EXPENSAS MODULE ---

@routes_bp.route('/comprobantes')
@login_required
@role_required(['Usuario del Lote'])
def comprobantes_propietario():
    # Show user lot receipts
    if not current_user.lote_id:
        flash("No tiene un lote asignado para ver comprobantes.", "warning")
        return redirect(url_for('routes.dashboard'))
        
    lote = Lote.query.get(current_user.lote_id)
    comprobantes = Comprobante.query.filter_by(lote_id=lote.id_lote).order_by(Comprobante.anio_abonado.desc(), Comprobante.mes_abonado.desc()).all()
    
    return render_template('comprobantes/propietario_list.html', lote=lote, comprobantes=comprobantes)


@routes_bp.route('/comprobantes/cargar', methods=['GET', 'POST'])
@login_required
@role_required(['Usuario del Lote'])
def comprobantes_cargar():
    if not current_user.lote_id:
        flash("No tiene un lote asignado para cargar comprobantes.", "warning")
        return redirect(url_for('routes.dashboard'))
        
    lote = Lote.query.get(current_user.lote_id)
    form = ComprobanteForm()
    
    if form.validate_on_submit():
        # Avoid duplicate receipts: check if this lot already has a receipt for the same month/year
        duplicate = Comprobante.query.filter_by(
            lote_id=lote.id_lote,
            mes_abonado=form.mes_abonado.data,
            anio_abonado=form.anio_abonado.data
        ).first()
        
        if duplicate:
            flash(f"Ya existe un comprobante registrado para el lote en el período {form.mes_abonado.data}/{form.anio_abonado.data}. No se permiten duplicados.", "danger")
            return render_template('comprobantes/cargar.html', form=form, lote=lote)
            
        # Handle file upload
        file = form.archivo.data
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            unique_filename = f"lote_{lote.numero_lote}_{form.anio_abonado.data}_{form.mes_abonado.data}_{int(datetime.now().timestamp())}_{filename}"
            
            # Save file
            os.makedirs(Config.UPLOAD_COMPROBANTES_FOLDER, exist_ok=True)
            file_path = os.path.join(Config.UPLOAD_COMPROBANTES_FOLDER, unique_filename)
            file.save(file_path)
            
            comprobante = Comprobante(
                lote_id=lote.id_lote,
                mes_abonado=form.mes_abonado.data,
                anio_abonado=form.anio_abonado.data,
                fecha_pago=form.fecha_pago.data,
                importe=form.importe.data,
                archivo=unique_filename,
                estado='Pendiente de Validación'
            )
            db.session.add(comprobante)
            db.session.commit()
            
            log_audit(current_user.usuario, current_user.rol, f"Carga de comprobante Lote {lote.numero_lote} período {comprobante.mes_abonado}/{comprobante.anio_abonado}")
            flash("Comprobante subido con éxito y pendiente de validación.", "success")
            return redirect(url_for('routes.comprobantes_propietario'))
        else:
            flash("Archivo no permitido. Solo se aceptan PDFs, PNG, JPG, JPEG.", "danger")
            
    return render_template('comprobantes/cargar.html', form=form, lote=lote)


# Serving Uploaded Receipts (Secure download)
@routes_bp.route('/comprobantes/ver/<filename>')
@login_required
def ver_comprobante(filename):
    # Authorization checks: Encargado/Admin/Superadmin or owner of the receipt
    comprobante = Comprobante.query.filter_by(archivo=filename).first_or_404()
    
    if current_user.rol not in ['Superadministrador', 'Administrador', 'Encargado']:
        if current_user.lote_id != comprobante.lote_id:
            abort(403) # Unauthorized
            
    return send_from_directory(Config.UPLOAD_COMPROBANTES_FOLDER, filename)


# --- VALIDATION (Encargado) ---

@routes_bp.route('/comprobantes/validar', methods=['GET'])
@login_required
@role_required(['Encargado', 'Superadministrador'])
def validar_comprobantes_index():
    # Filters
    lote_id = request.args.get('lote_id', type=int)
    propietario = request.args.get('propietario', type=str)
    mes = request.args.get('mes', type=int)
    anio = request.args.get('anio', type=int)
    estado = request.args.get('estado', type=str)
    
    query = Comprobante.query.join(Lote)
    
    if lote_id:
        query = query.filter(Comprobante.lote_id == lote_id)
    if propietario:
        query = query.filter(Lote.propietario.ilike(f"%{propietario}%"))
    if mes:
        query = query.filter(Comprobante.mes_abonado == mes)
    if anio:
        query = query.filter(Comprobante.anio_abonado == anio)
    if estado:
        query = query.filter(Comprobante.estado == estado)
        
    comprobantes = query.order_by(Comprobante.fecha_carga.desc()).all()
    lotes = Lote.query.order_by(Lote.numero_lote).all()
    
    return render_template('comprobantes/validar_list.html', comprobantes=comprobantes, lotes=lotes)


@routes_bp.route('/comprobantes/validar/<int:id>/<action>', methods=['POST'])
@login_required
@role_required(['Encargado', 'Superadministrador'])
def validar_comprobante_action(id, action):
    comprobante = Comprobante.query.get_or_404(id)
    observaciones = request.form.get('observaciones', '').strip()
    lote = Lote.query.get(comprobante.lote_id)
    
    estado_anterior_lote = lote.estado_expensa
    
    if action == 'aprobar':
        comprobante.estado = 'Aprobado'
        comprobante.fecha_validacion = datetime.now()
        comprobante.usuario_validacion = current_user.usuario
        comprobante.observaciones = observaciones or "Pago aprobado por el encargado"
        
        # When payment is approved, toggle lote state to "Al día"
        lote.estado_expensa = 'Al día'
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Aprobación de comprobante ID {comprobante.id_comprobante} de Lote {lote.numero_lote}")
        
        if estado_anterior_lote != 'Al día':
            log_audit(
                current_user.usuario,
                current_user.rol,
                f"Cambio estado expensa Lote {lote.numero_lote}: {estado_anterior_lote} -> Al día"
            )
            
        flash(f"Comprobante para Lote {lote.numero_lote} ({comprobante.mes_abonado}/{comprobante.anio_abonado}) APROBADO con éxito.", "success")
        
    elif action == 'rechazar':
        if not observaciones:
            flash("Debe especificar un motivo de rechazo.", "danger")
            return redirect(url_for('routes.validar_comprobantes_index'))
            
        comprobante.estado = 'Rechazado'
        comprobante.fecha_validacion = datetime.now()
        comprobante.usuario_validacion = current_user.usuario
        comprobante.observaciones = observaciones
        
        # Rejection does not automatically change state unless you want it to, but usually if they were debtor, they stay debtor.
        # Let's keep existing state or let administrator change it.
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Rechazo de comprobante ID {comprobante.id_comprobante} de Lote {lote.numero_lote}. Motivo: {observaciones}")
        flash(f"Comprobante para Lote {lote.numero_lote} ({comprobante.mes_abonado}/{comprobante.anio_abonado}) RECHAZADO.", "warning")
        
    return redirect(url_for('routes.validar_comprobantes_index'))


# --- VISITAS MODULE (Propietario & Sereno) ---

@routes_bp.route('/visitas')
@login_required
@role_required(['Usuario del Lote', 'Superadministrador'])
def visitas_propietario_index():
    if current_user.rol == 'Superadministrador':
        visitas = Visita.query.order_by(Visita.fecha_programada.desc()).all()
        return render_template('visitas/propietario_list.html', visitas=visitas)
        
    if not current_user.lote_id:
        flash("No tiene un lote asignado.", "warning")
        return redirect(url_for('routes.dashboard'))
        
    lote = Lote.query.get(current_user.lote_id)
    visitas = Visita.query.filter_by(lote_id=lote.id_lote).order_by(Visita.fecha_programada.desc()).all()
    return render_template('visitas/propietario_list.html', visitas=visitas, lote=lote)


@routes_bp.route('/visitas/nueva', methods=['GET', 'POST'])
@login_required
@role_required(['Usuario del Lote'])
def visitas_nueva():
    if not current_user.lote_id:
        flash("No tiene un lote asignado para registrar visitas.", "warning")
        return redirect(url_for('routes.dashboard'))
        
    lote = Lote.query.get(current_user.lote_id)
    
    # DEBTOR VISITS REGISTRATION LOCK:
    # "Su lote registra deuda de expensas. La carga de nuevas visitas se encuentra deshabilitada hasta regularizar la situación y obtener la validación correspondiente."
    if lote.estado_expensa == 'Deudor':
        flash("Su lote registra deuda de expensas. La carga de nuevas visitas se encuentra deshabilitada hasta regularizar la situación y obtener la validación correspondiente.", "danger")
        return redirect(url_for('routes.visitas_propietario_index'))
        
    form = VisitaForm()
    if form.validate_on_submit():
        visita = Visita(
            lote_id=lote.id_lote,
            dni=form.dni.data.strip(),
            nombre=form.nombre.data.strip(),
            apellido=form.apellido.data.strip(),
            fecha_programada=form.fecha_programada.data,
            observaciones=form.observaciones.data,
            estado='Pendiente'
        )
        db.session.add(visita)
        db.session.flush() # Flush to get visit id for vehicle relationship
        
        if form.posee_vehiculo.data:
            vehiculo = Vehiculo(
                visita_id=visita.id_visita,
                patente=form.patente.data.strip().upper(),
                marca=form.marca.data.strip(),
                modelo=form.modelo.data.strip()
            )
            db.session.add(vehiculo)
            
        db.session.commit()
        log_audit(current_user.usuario, current_user.rol, f"Registro de visita programada para Lote {lote.numero_lote}: {visita.nombre} {visita.apellido} (DNI {visita.dni})")
        flash("Visita registrada con éxito.", "success")
        return redirect(url_for('routes.visitas_propietario_index'))
        
    return render_template('visitas/crear.html', form=form, lote=lote)


@routes_bp.route('/visitas/eliminar/<int:id>', methods=['POST'])
@login_required
@role_required(['Usuario del Lote', 'Superadministrador'])
def visitas_eliminar(id):
    visita = Visita.query.get_or_404(id)
    if current_user.rol != 'Superadministrador' and current_user.lote_id != visita.lote_id:
        abort(403)
        
    if visita.estado != 'Pendiente':
        flash("No se puede eliminar una visita que ya ingresó o finalizó.", "danger")
        return redirect(url_for('routes.visitas_propietario_index'))
        
    lote = Lote.query.get(visita.lote_id)
    db.session.delete(visita)
    db.session.commit()
    
    log_audit(current_user.usuario, current_user.rol, f"Cancelación de visita: {visita.nombre} {visita.apellido} (DNI {visita.dni}) del Lote {lote.numero_lote if lote else 'N/A'}")
    flash("Visita cancelada y eliminada con éxito.", "success")
    return redirect(url_for('routes.visitas_propietario_index'))


# --- SERENO OPERATIONAL CONSOLE (Sereno/Superadmin) ---

@routes_bp.route('/sereno', methods=['GET'])
@login_required
@role_required(['Sereno', 'Superadministrador'])
def sereno_console():
    # Filter variables
    fecha_desde = request.args.get('fecha_desde', type=str)
    fecha_hasta = request.args.get('fecha_hasta', type=str)
    numero_lote = request.args.get('numero_lote', type=str)
    dni = request.args.get('dni', type=str)
    nombre = request.args.get('nombre', type=str)
    apellido = request.args.get('apellido', type=str)
    patente = request.args.get('patente', type=str)
    estado = request.args.get('estado', type=str)
    
    query = Visita.query.join(Lote).outerjoin(Vehiculo)
    
    # Restrict operational console to show visits for today or future by default (no past pending visits)
    if not fecha_desde:
        query = query.filter(or_(Visita.estado != 'Pendiente', Visita.fecha_programada >= date.today()))
    
    # Apply filters
    if fecha_desde:
        query = query.filter(Visita.fecha_programada >= datetime.strptime(fecha_desde, '%Y-%m-%d').date())
    if fecha_hasta:
        query = query.filter(Visita.fecha_programada <= datetime.strptime(fecha_hasta, '%Y-%m-%d').date())
    if numero_lote:
        query = query.filter(Lote.numero_lote == numero_lote)
    if dni:
        query = query.filter(Visita.dni == dni.strip())
    if nombre:
        query = query.filter(Visita.nombre.ilike(f"%{nombre.strip()}%"))
    if apellido:
        query = query.filter(Visita.apellido.ilike(f"%{apellido.strip()}%"))
    if patente:
        query = query.filter(Vehiculo.patente == patente.strip().upper())
    if estado:
        query = query.filter(Visita.estado == estado)
    else:
        # Default operational view: Show pending or currently active (Dentro del Barrio)
        # Finalized visits can be queried using filters, but shouldn't clutter the default console
        query = query.filter(Visita.estado != 'Finalizada')
        
    visitas = query.order_by(Visita.fecha_programada.asc(), Visita.apellido.asc()).all()
    
    return render_template('sereno/console.html', visitas=visitas)


@routes_bp.route('/sereno/ingreso/<int:id>', methods=['POST'])
@login_required
@role_required(['Sereno', 'Superadministrador'])
def sereno_ingreso(id):
    visita = Visita.query.get_or_404(id)
    if visita.estado != 'Pendiente':
        flash("La visita no está en estado Pendiente.", "danger")
        return redirect(url_for('routes.sereno_console'))
        
    visita.estado = 'Dentro del Barrio'
    
    # Register movement entry
    mov = MovimientoVisita(
        visita_id=visita.id_visita,
        fecha_hora_ingreso=datetime.now()
    )
    db.session.add(mov)
    db.session.commit()
    
    log_audit(current_user.usuario, current_user.rol, f"Registro de ingreso visita ID {visita.id_visita} ({visita.nombre} {visita.apellido})")
    flash(f"Ingreso registrado para {visita.nombre} {visita.apellido}.", "success")
    return redirect(url_for('routes.sereno_console'))


@routes_bp.route('/sereno/egreso/<int:id>', methods=['POST'])
@login_required
@role_required(['Sereno', 'Superadministrador'])
def sereno_egreso(id):
    visita = Visita.query.get_or_404(id)
    if visita.estado != 'Dentro del Barrio':
        flash("La visita no está Dentro del Barrio.", "danger")
        return redirect(url_for('routes.sereno_console'))
        
    visita.estado = 'Finalizada'
    
    # Update latest movement exit timestamp
    mov = MovimientoVisita.query.filter_by(visita_id=visita.id_visita, fecha_hora_salida=None).order_by(MovimientoVisita.id_movimiento.desc()).first()
    if mov:
        mov.fecha_hora_salida = datetime.now()
    else:
        # Fallback if no matching entry
        mov = MovimientoVisita(
            visita_id=visita.id_visita,
            fecha_hora_salida=datetime.now()
        )
        db.session.add(mov)
        
    db.session.commit()
    
    log_audit(current_user.usuario, current_user.rol, f"Registro de egreso visita ID {visita.id_visita} ({visita.nombre} {visita.apellido})")
    flash(f"Egreso registrado para {visita.nombre} {visita.apellido}. Visita finalizada.", "success")
    return redirect(url_for('routes.sereno_console'))


# --- AUDITORIA VIEW (Superadmin only) ---

@routes_bp.route('/auditoria')
@login_required
@role_required(['Superadministrador'])
def auditoria_index():
    logs = Auditoria.query.order_by(Auditoria.fecha_hora.desc()).all()
    return render_template('auditoria/index.html', logs=logs)


# --- BACKUPS MANAGEMENT (Superadmin only) ---

@routes_bp.route('/backups')
@login_required
@role_required(['Superadministrador'])
def backups_index():
    backups = Backup.query.order_by(Backup.fecha_generacion.desc()).all()
    return render_template('backups/index.html', backups=backups)


@routes_bp.route('/backups/crear', methods=['POST'])
@login_required
@role_required(['Superadministrador'])
def backups_crear():
    os.makedirs(Config.UPLOAD_BACKUPS_FOLDER, exist_ok=True)
    db_file_path = os.path.join(Config.DATABASE_FOLDER, 'los_fresnos.db')
    
    if not os.path.exists(db_file_path):
        flash("La base de datos original no se encuentra. Imposible crear backup.", "danger")
        return redirect(url_for('routes.backups_index'))
        
    # Generate timestamped filename
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_filename = f"backup_{timestamp}.db"
    backup_file_path = os.path.join(Config.UPLOAD_BACKUPS_FOLDER, backup_filename)
    
    try:
        # Perform file copy (Since it's SQLite, copy the file)
        shutil.copy2(db_file_path, backup_file_path)
        
        # Log to Backups table
        backup_record = Backup(
            fecha_generacion=datetime.now(),
            usuario=current_user.usuario,
            archivo=backup_filename
        )
        db.session.add(backup_record)
        db.session.commit()
        
        log_audit(current_user.usuario, current_user.rol, f"Generación de backup: {backup_filename}")
        flash(f"Backup {backup_filename} generado con éxito.", "success")
    except Exception as e:
        flash(f"Error al generar backup: {str(e)}", "danger")
        
    return redirect(url_for('routes.backups_index'))


@routes_bp.route('/backups/descargar/<int:id>')
@login_required
@role_required(['Superadministrador'])
def backups_descargar(id):
    backup = Backup.query.get_or_404(id)
    return send_from_directory(Config.UPLOAD_BACKUPS_FOLDER, backup.archivo, as_attachment=True)


@routes_bp.route('/backups/restaurar/<int:id>', methods=['POST'])
@login_required
@role_required(['Superadministrador'])
def backups_restaurar(id):
    backup = Backup.query.get_or_404(id)
    backup_file_path = os.path.join(Config.UPLOAD_BACKUPS_FOLDER, backup.archivo)
    db_file_path = os.path.join(Config.DATABASE_FOLDER, 'los_fresnos.db')
    
    if not os.path.exists(backup_file_path):
        flash("El archivo de backup no existe en el disco.", "danger")
        return redirect(url_for('routes.backups_index'))
        
    try:
        # Close SQLAlchemy sessions safely to free database lock
        db.session.remove()
        db.engine.dispose()
        
        # Copy backup file over active database file
        shutil.copy2(backup_file_path, db_file_path)
        
        # Log the restore (we do this manually since we just restored database states, but we still need to record the log)
        log_audit(current_user.usuario, current_user.rol, f"Restauración de base de datos desde backup: {backup.archivo}")
        flash(f"Base de datos restaurada correctamente al estado del backup: {backup.archivo}", "success")
    except Exception as e:
        flash(f"Error al restaurar base de datos: {str(e)}", "danger")
        
    return redirect(url_for('routes.backups_index'))


# --- REPORTES GENERATION (Encargado/Superadmin) ---

@routes_bp.route('/reportes')
@login_required
@role_required(['Encargado', 'Superadministrador'])
def reportes_index():
    lotes = Lote.query.order_by(Lote.numero_lote).all()
    return render_template('reportes/index.html', lotes=lotes)


# PDF and Excel generators imports
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas

# Numbered canvas class for reportlab
class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 9)
        self.setFillColorRGB(0.3, 0.3, 0.3)
        
        # Draw top header line & text
        self.setStrokeColorRGB(0.7, 0.7, 0.7)
        self.setLineWidth(0.5)
        self.line(54, 780, 541, 780)
        self.drawString(54, 785, "BARRIO CERRADO LOS FRESNOS - Reporte Administrativo")
        
        # Draw bottom footer line & text
        self.line(54, 55, 541, 55)
        page_text = f"Página {self._pageNumber} de {page_count}"
        self.drawRightString(541, 40, page_text)
        
        # Date and user info
        fecha_str = datetime.now().strftime("%d/%m/%Y %H:%M")
        self.drawString(54, 40, f"Emisión: {fecha_str}")
        self.restoreState()


@routes_bp.route('/reportes/descargar/<tipo>/<formato>')
@login_required
@role_required(['Encargado', 'Superadministrador'])
def reportes_descargar(tipo, formato):
    # Parse parameters if any
    lote_id = request.args.get('lote_id', type=int)
    fecha_desde = request.args.get('fecha_desde', type=str)
    fecha_hasta = request.args.get('fecha_hasta', type=str)
    
    # 1. Gather report data
    title = ""
    headers = []
    data_rows = []
    
    if tipo == 'visitas_periodo':
        title = "Visitas por Período"
        headers = ["Fecha", "Visitante (DNI)", "Lote", "Vehículo (Patente)", "Estado"]
        q = Visita.query.join(Lote).outerjoin(Vehiculo)
        if fecha_desde:
            q = q.filter(Visita.fecha_programada >= datetime.strptime(fecha_desde, '%Y-%m-%d').date())
        if fecha_hasta:
            q = q.filter(Visita.fecha_programada <= datetime.strptime(fecha_hasta, '%Y-%m-%d').date())
        visitas = q.order_by(Visita.fecha_programada.desc()).all()
        for v in visitas:
            veh_info = f"{v.vehiculo.marca} {v.vehiculo.modelo} ({v.vehiculo.patente})" if v.vehiculo else "No"
            data_rows.append([
                v.fecha_programada.strftime("%d/%m/%Y"),
                f"{v.apellido}, {v.nombre} ({v.dni})",
                f"Lote {v.lote.numero_lote}",
                veh_info,
                v.estado
            ])
            
    elif tipo == 'visitas_lote':
        lote_num = "Todos"
        q = Visita.query.join(Lote).outerjoin(Vehiculo)
        if lote_id:
            l = Lote.query.get(lote_id)
            if l:
                lote_num = l.numero_lote
                q = q.filter(Visita.lote_id == lote_id)
        title = f"Visitas del Lote {lote_num}"
        headers = ["Fecha", "Visitante (DNI)", "Vehículo (Patente)", "Estado"]
        visitas = q.order_by(Visita.fecha_programada.desc()).all()
        for v in visitas:
            veh_info = f"{v.vehiculo.marca} {v.vehiculo.modelo} ({v.vehiculo.patente})" if v.vehiculo else "No"
            data_rows.append([
                v.fecha_programada.strftime("%d/%m/%Y"),
                f"{v.apellido}, {v.nombre} ({v.dni})",
                veh_info,
                v.estado
            ])
            
    elif tipo == 'visitas_activas':
        title = "Visitas Activas (Dentro del Barrio)"
        headers = ["Lote", "Visitante (DNI)", "Fecha Programada", "Vehículo (Patente)"]
        visitas = Visita.query.join(Lote).outerjoin(Vehiculo).filter(Visita.estado == 'Dentro del Barrio').order_by(Visita.fecha_programada.desc()).all()
        for v in visitas:
            veh_info = f"{v.vehiculo.marca} {v.vehiculo.modelo} ({v.vehiculo.patente})" if v.vehiculo else "No"
            data_rows.append([
                f"Lote {v.lote.numero_lote}",
                f"{v.apellido}, {v.nombre} ({v.dni})",
                v.fecha_programada.strftime("%d/%m/%Y"),
                veh_info
            ])
            
    elif tipo == 'vehiculos_ingresados':
        title = "Vehículos Dentro del Barrio"
        headers = ["Patente", "Marca / Modelo", "Lote Visitado", "Visitante", "Fecha Ingreso"]
        # Joining MovimientoVisita and Vehiculo
        visitas = Visita.query.join(Lote).join(Vehiculo).filter(Visita.estado == 'Dentro del Barrio').all()
        for v in visitas:
            data_rows.append([
                v.vehiculo.patente,
                f"{v.vehiculo.marca} {v.vehiculo.modelo}",
                f"Lote {v.lote.numero_lote}",
                f"{v.apellido}, {v.nombre}",
                v.fecha_programada.strftime("%d/%m/%Y")
            ])
            
    elif tipo == 'pagos_periodo':
        title = "Expensas Pagadas por Período"
        headers = ["Período", "Lote", "Propietario", "Fecha Pago", "Importe", "Estado"]
        q = Comprobante.query.join(Lote)
        if fecha_desde:
            q = q.filter(Comprobante.fecha_pago >= datetime.strptime(fecha_desde, '%Y-%m-%d').date())
        if fecha_hasta:
            q = q.filter(Comprobante.fecha_pago <= datetime.strptime(fecha_hasta, '%Y-%m-%d').date())
        comprobantes = q.order_by(Comprobante.fecha_carga.desc()).all()
        for c in comprobantes:
            data_rows.append([
                f"{c.mes_abonado}/{c.anio_abonado}",
                f"Lote {c.lote.numero_lote}",
                c.lote.propietario,
                c.fecha_pago.strftime("%d/%m/%Y"),
                f"$ {c.importe:,.2f}",
                c.estado
            ])
            
    elif tipo == 'lotes_deudores':
        title = "Lotes en Mora (Deudores)"
        headers = ["Lote", "Propietario", "Fecha Alta Lote", "Estado Expensas"]
        lotes = Lote.query.filter_by(estado_expensa='Deudor').order_by(Lote.numero_lote).all()
        for l in lotes:
            data_rows.append([
                f"Lote {l.numero_lote}",
                l.propietario,
                l.fecha_alta.strftime("%d/%m/%Y"),
                l.estado_expensa
            ])
            
    elif tipo == 'lotes_al_dia':
        title = "Lotes al Día"
        headers = ["Lote", "Propietario", "Fecha Alta Lote", "Estado Expensas"]
        lotes = Lote.query.filter_by(estado_expensa='Al día').order_by(Lote.numero_lote).all()
        for l in lotes:
            data_rows.append([
                f"Lote {l.numero_lote}",
                l.propietario,
                l.fecha_alta.strftime("%d/%m/%Y"),
                l.estado_expensa
            ])
            
    else:
        abort(400)
        
    # Log report generation in audit trail
    log_audit(current_user.usuario, current_user.rol, f"Generación de reporte ({formato.upper()}): {title}")
    
    # 2. Render formats
    if formato == 'excel':
        wb = Workbook()
        ws = wb.active
        ws.title = "Reporte"
        
        # Palette: Emerald Green (#0F5132)
        green_fill = PatternFill(start_color="0F5132", end_color="0F5132", fill_type="solid")
        white_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        title_font = Font(name="Calibri", size=16, bold=True, color="0F5132")
        header_font = Font(name="Calibri", size=11, bold=True)
        regular_font = Font(name="Calibri", size=10)
        
        # Borders
        thin_side = Side(style='thin', color='DDDDDD')
        border_all = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
        
        # Write Title block
        ws['A1'] = "BARRIO CERRADO LOS FRESNOS"
        ws['A1'].font = title_font
        ws['A2'] = f"Reporte: {title}"
        ws['A2'].font = Font(name="Calibri", size=12, italic=True)
        ws['A3'] = f"Generado por: {current_user.nombre} {current_user.apellido} ({current_user.usuario}) el {datetime.now().strftime('%d/%m/%Y a las %H:%M')}"
        ws['A3'].font = Font(name="Calibri", size=10, color="666666")
        
        # Write table headers
        row_idx = 5
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=header)
            cell.fill = green_fill
            cell.font = white_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border_all
            
        # Write rows
        row_idx = 6
        for r_data in data_rows:
            for col_idx, val in enumerate(r_data, 1):
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.font = regular_font
                cell.border = border_all
                # Align numbers right, dates center, other left
                if isinstance(val, str) and val.startswith('$'):
                    cell.alignment = Alignment(horizontal="right")
                elif '/' in str(val) and len(str(val)) <= 10:
                    cell.alignment = Alignment(horizontal="center")
                else:
                    cell.alignment = Alignment(horizontal="left")
            row_idx += 1
            
        # Autocit columns
        for col in ws.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                if cell.row < 5: continue # Skip title block
                if cell.value:
                    max_len = max(max_len, len(str(cell.value)))
            ws.column_dimensions[col_letter].width = max(max_len + 3, 12)
            
        # Save temp file
        temp_dir = os.path.join(Config.BASE_DIR, 'scratch')
        os.makedirs(temp_dir, exist_ok=True)
        temp_filename = f"reporte_{tipo}_{int(datetime.now().timestamp())}.xlsx"
        temp_file_path = os.path.join(temp_dir, temp_filename)
        
        wb.save(temp_file_path)
        return send_file(temp_file_path, as_attachment=True, download_name=f"{tipo}_{datetime.now().strftime('%Y%m%d')}.xlsx")
        
    elif formato == 'pdf':
        temp_dir = os.path.join(Config.BASE_DIR, 'scratch')
        os.makedirs(temp_dir, exist_ok=True)
        temp_filename = f"reporte_{tipo}_{int(datetime.now().timestamp())}.pdf"
        temp_file_path = os.path.join(temp_dir, temp_filename)
        
        # Build ReportLab Document
        doc = SimpleDocTemplate(
            temp_file_path,
            pagesize=A4,
            leftMargin=54,
            rightMargin=54,
            topMargin=80,  # leaves space for NumberedCanvas header
            bottomMargin=80
        )
        
        styles = getSampleStyleSheet()
        
        # Custom styles
        title_style = ParagraphStyle(
            'ReportTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=20,
            textColor=colors.HexColor('#0F5132'),
            spaceAfter=15
        )
        
        meta_style = ParagraphStyle(
            'ReportMeta',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=10,
            textColor=colors.HexColor('#555555'),
            spaceAfter=25
        )
        
        cell_style = ParagraphStyle(
            'TableCell',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=9,
            leading=11
        )
        
        cell_header_style = ParagraphStyle(
            'TableHeader',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=9,
            textColor=colors.white,
            leading=11
        )
        
        elements = []
        
        # Title & Meta Info
        elements.append(Paragraph(title, title_style))
        elements.append(Paragraph(
            f"<b>Generado por:</b> {current_user.nombre} {current_user.apellido} ({current_user.rol})<br/>"
            f"<b>Fecha de Emisión:</b> {datetime.now().strftime('%d/%m/%Y a las %H:%M')}",
            meta_style
        ))
        
        # Build Table Data
        table_data = []
        # Header Row
        table_data.append([Paragraph(h, cell_header_style) for h in headers])
        # Data Rows
        for row in data_rows:
            table_data.append([Paragraph(str(val), cell_style) for val in row])
            
        # Define Table Style
        col_width = (541 - 54) / len(headers) # distribute width equally
        t = Table(table_data, colWidths=[col_width]*len(headers))
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0F5132')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('TOPPADDING', (0, 0), (-1, 0), 8),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
            ('TOPPADDING', (0, 1), (-1, -1), 6),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#F9F9F9'), colors.white]),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#DDDDDD')),
        ]))
        
        elements.append(t)
        
        # Build PDF with NumberedCanvas for header/footer page numbers
        doc.build(elements, canvasmaker=NumberedCanvas)
        
        return send_file(temp_file_path, as_attachment=True, download_name=f"{tipo}_{datetime.now().strftime('%Y%m%d')}.pdf")
        
    abort(400)
