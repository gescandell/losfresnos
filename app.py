import os
import sys
import secrets
from datetime import datetime, date
from flask import Flask, redirect, url_for, flash, current_app
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

from config import Config, is_production
from models import db, Usuario, Lote, IntegranteLote, Comprobante, Visita, Vehiculo, MovimientoVisita, Auditoria

# Initialize Flask extensions
login_manager = LoginManager()
csrf = CSRFProtect()

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    secret_key = (app.config.get('SECRET_KEY') or os.environ.get('SECRET_KEY') or '').strip()
    if not secret_key:
        if is_production():
            raise RuntimeError(
                "Error de configuración: la variable de entorno SECRET_KEY es obligatoria en producción. "
                "Configure SECRET_KEY antes de iniciar la aplicación."
            )
        app.config['SECRET_KEY'] = secrets.token_hex(32)
        print(
            "[ADVERTENCIA] SECRET_KEY no configurada en el entorno ni en .env. "
            "Se generó una clave temporal solo para desarrollo local."
        )
    else:
        app.config['SECRET_KEY'] = secret_key

    # Ensure folders for uploads and databases exist
    os.makedirs(app.config['UPLOAD_COMPROBANTES_FOLDER'], exist_ok=True)
    os.makedirs(app.config['UPLOAD_BACKUPS_FOLDER'], exist_ok=True)
    os.makedirs(app.config['DATABASE_FOLDER'], exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    
    # Flask-Login configuration
    login_manager.login_view = 'routes.login'
    login_manager.login_message = "Debe iniciar sesión para acceder a este recurso."
    login_manager.login_message_category = "danger"

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(Usuario, int(user_id))

    # Register Blueprint routes
    from routes import routes_bp
    app.register_blueprint(routes_bp)
    
    # Global HTTP error handling
    @app.errorhandler(403)
    def forbidden(e):
        flash("Acceso denegado. No tiene permisos suficientes.", "danger")
        return redirect(url_for('routes.dashboard'))

    @app.errorhandler(404)
    def page_not_found(e):
        flash("La página solicitada no existe.", "warning")
        return redirect(url_for('routes.dashboard'))

    @app.cli.command("seed-dev")
    def seed_dev_command():
        """Carga datos de prueba únicamente en entorno de desarrollo."""
        creds = seed_data()
        if creds:
            print("Credenciales temporales generadas para desarrollo:")
            for username, pwd in creds.items():
                print(f"  - {username}: {pwd}")

    # Setup database tables without auto-seeding test users
    with app.app_context():
        db.create_all()

    return app


def seed_data():
    """Seeds the database with test profiles for local development only."""
    if is_production():
        raise RuntimeError("seed_data() no puede ejecutarse en entorno de producción.")

    # Check if database has users. If yes, don't seed again.
    if Usuario.query.first() is not None:
        return {}
        
    print("Database is empty. Seeding development profiles with random temporary passwords...")
    
    # 1. Create Lotes
    lote101 = Lote(numero_lote="101", propietario="Juan Gómez", estado_expensa="Al día")
    lote102 = Lote(numero_lote="102", propietario="María Rodríguez", estado_expensa="Deudor")
    lote103 = Lote(numero_lote="103", propietario="Carlos Pérez", estado_expensa="Al día")
    lote104 = Lote(numero_lote="104", propietario="Ana Martinez", estado_expensa="Al día")
    
    db.session.add_all([lote101, lote102, lote103, lote104])
    db.session.commit()
    
    # 2. Create Integrantes de Lotes
    integ1 = IntegranteLote(lote_id=lote101.id_lote, nombre="Laura", apellido="Gómez", dni="38444555")
    integ2 = IntegranteLote(lote_id=lote101.id_lote, nombre="Mateo", apellido="Gómez", dni="45666777")
    integ3 = IntegranteLote(lote_id=lote102.id_lote, nombre="Sofía", apellido="Rodríguez", dni="39222111")
    
    db.session.add_all([integ1, integ2, integ3])
    
    # 3. Create Users for all roles with unique random passwords
    generated_passwords = {}

    def create_dev_user(username, nombre, apellido, rol, primer_acceso=True, lote_id=None):
        raw_password = secrets.token_urlsafe(12)
        u = Usuario(
            usuario=username,
            nombre=nombre,
            apellido=apellido,
            rol=rol,
            activo=True,
            primer_acceso=primer_acceso,
            lote_id=lote_id
        )
        u.set_password(raw_password)
        generated_passwords[username] = raw_password
        return u

    superadmin = create_dev_user("superadmin", "Lucas", "Castro", "Superadministrador", primer_acceso=False)
    admin = create_dev_user("admin", "Federico", "Méndez", "Administrador", primer_acceso=False)
    encargado = create_dev_user("encargado", "Patricia", "Sosa", "Encargado", primer_acceso=False)
    sereno = create_dev_user("sereno", "Ramón", "Valdez", "Sereno", primer_acceso=False)
    prop1 = create_dev_user("propietario1", "Juan", "Gómez", "Usuario del Lote", primer_acceso=False, lote_id=lote101.id_lote)
    prop2 = create_dev_user("propietario2", "María", "Rodríguez", "Usuario del Lote", primer_acceso=False, lote_id=lote102.id_lote)
    temporal_user = create_dev_user("testnuevo", "Nuevo", "Vecino", "Usuario del Lote", primer_acceso=True, lote_id=lote103.id_lote)
    
    db.session.add_all([superadmin, admin, encargado, sereno, prop1, prop2, temporal_user])
    db.session.commit()
    
    # 4. Create past payment receipt vouchers (Comprobantes)
    # Lote 101: Approved receipt
    comp1 = Comprobante(
        lote_id=lote101.id_lote,
        mes_abonado=4,
        anio_abonado=2026,
        fecha_pago=date(2026, 4, 10),
        importe=15000.0,
        archivo="lote_101_sample.pdf",
        estado="Aprobado",
        fecha_validacion=datetime.now(),
        usuario_validacion="encargado",
        observaciones="Validación de mes de Abril completada"
    )
    # Lote 102: Rejected receipt (which explains why they are debtor!)
    comp2 = Comprobante(
        lote_id=lote102.id_lote,
        mes_abonado=4,
        anio_abonado=2026,
        fecha_pago=date(2026, 4, 15),
        importe=5000.0,
        archivo="lote_102_sample.png",
        estado="Rechazado",
        fecha_validacion=datetime.now(),
        usuario_validacion="encargado",
        observaciones="Importe insuficiente. Expensa mensual es de $15000."
    )
    
    # Create empty dummy files for receipts to prevent server crash if downloaded
    comprobantes_dir = current_app.config['UPLOAD_COMPROBANTES_FOLDER']
    os.makedirs(comprobantes_dir, exist_ok=True)
    for f_name in ["lote_101_sample.pdf", "lote_102_sample.png"]:
        with open(os.path.join(comprobantes_dir, f_name), 'w', encoding='utf-8') as f:
            f.write("CONTENIDO MOCK DE COMPROBANTE - BARRIO LOS FRESNOS")

    db.session.add_all([comp1, comp2])
    
    # 5. Create Visitas
    # Visit 1: Scheduled/Pending
    vis1 = Visita(
        lote_id=lote101.id_lote,
        dni="22333444",
        nombre="José",
        apellido="López",
        fecha_programada=date.today(),
        observaciones="Técnico de internet, fibra óptica.",
        estado="Pendiente"
    )
    # Visit 2: Adentro (Dentro del barrio)
    vis2 = Visita(
        lote_id=lote101.id_lote,
        dni="33222111",
        nombre="Ana",
        apellido="García",
        fecha_programada=date.today(),
        observaciones="Familiar del propietario",
        estado="Dentro del Barrio"
    )
    
    db.session.add_all([vis1, vis2])
    db.session.commit()
    
    # 6. Add vehicle to visit 2
    veh2 = Vehiculo(
        visita_id=vis2.id_visita,
        patente="AB123CD",
        marca="Toyota",
        modelo="Corolla"
    )
    
    # Add movement to visit 2
    mov2 = MovimientoVisita(
        visita_id=vis2.id_visita,
        fecha_hora_ingreso=datetime.now()
    )
    
    db.session.add_all([veh2, mov2])
    db.session.commit()
    
    # 7. Initial system audit logs
    audit_init = Auditoria(
        usuario="sistema",
        rol="Sistema",
        ip="127.0.0.1",
        accion="Inicialización y pre-carga de datos de prueba exitosa.",
        fecha_hora=datetime.now()
    )
    db.session.add(audit_init)
    db.session.commit()
    
    print("Mock data seeded successfully.")
    return generated_passwords


app = create_app()

if __name__ == '__main__':
    if '--seed-dev' in sys.argv:
        with app.app_context():
            creds = seed_data()
            if creds:
                print("Credenciales temporales generadas para desarrollo:")
                for username, pwd in creds.items():
                    print(f"  - {username}: {pwd}")
    else:
        # Binds to 0.0.0.0 so any device on the same local Wi-Fi can access the application
        app.run(host='0.0.0.0', port=5000, debug=not is_production())
