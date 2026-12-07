import sys
import os
import re
import secrets
import tempfile

# Formato de patentes argentinas
PATENTE_REGEX_OLD = re.compile(r'^[A-Z]{3}\d{3}$', re.IGNORECASE)
PATENTE_REGEX_NEW = re.compile(r'^[A-Z]{2}\d{3}[A-Z]{2}$', re.IGNORECASE)


def test_license_plates():
    print("Testing license plate regex validations...")
    valid_plates = ["ABC123", "abc123", "AB123CD", "ab123cd"]
    invalid_plates = ["ABCD12", "123ABC", "AB1234CD", "A123BCD", ""]

    for plate in valid_plates:
        is_valid = bool(PATENTE_REGEX_OLD.match(plate) or PATENTE_REGEX_NEW.match(plate))
        print(f"  Plate '{plate}': {'VALID' if is_valid else 'INVALID'} (Expected: VALID)")
        assert is_valid, f"Failed: {plate} should be valid"

    for plate in invalid_plates:
        is_valid = bool(PATENTE_REGEX_OLD.match(plate) or PATENTE_REGEX_NEW.match(plate))
        print(f"  Plate '{plate}': {'VALID' if is_valid else 'INVALID'} (Expected: INVALID)")
        assert not is_valid, f"Failed: {plate} should be invalid"

    print("License plate tests passed successfully!")


def test_production_secret_key_required():
    print("Testing that production refuses startup without SECRET_KEY...")
    from config import Config
    from app import create_app

    prev_env = os.environ.get('FLASK_ENV')
    prev_secret = os.environ.get('SECRET_KEY')

    try:
        os.environ['FLASK_ENV'] = 'production'
        os.environ.pop('SECRET_KEY', None)

        class ProdNoSecretConfig(Config):
            SECRET_KEY = None

        raised = False
        try:
            create_app(ProdNoSecretConfig)
        except RuntimeError as exc:
            raised = True
            print(f"  Blocked startup as expected: {exc}")

        assert raised, "Production must fail to start when SECRET_KEY is missing"
    finally:
        if prev_env is None:
            os.environ.pop('FLASK_ENV', None)
        else:
            os.environ['FLASK_ENV'] = prev_env
        if prev_secret is None:
            os.environ.pop('SECRET_KEY', None)
        else:
            os.environ['SECRET_KEY'] = prev_secret

    print("Production SECRET_KEY enforcement verified!")


def test_isolated_db_seed_and_auth():
    print("Testing isolated DB initialization, production seed guard, and auth/user flows...")
    from config import Config
    from app import create_app, seed_data
    from models import Usuario, Lote

    prev_env = os.environ.get('FLASK_ENV')
    prev_secret = os.environ.get('SECRET_KEY')

    with tempfile.TemporaryDirectory() as tmpdir:
        db_dir = os.path.join(tmpdir, 'database')
        comp_dir = os.path.join(tmpdir, 'comprobantes')
        back_dir = os.path.join(tmpdir, 'backups')
        db_file = os.path.join(db_dir, 'test_los_fresnos.db')

        class TestConfig(Config):
            TESTING = True
            WTF_CSRF_ENABLED = False
            SECRET_KEY = secrets.token_hex(32)
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file}"
            DATABASE_FOLDER = db_dir
            UPLOAD_COMPROBANTES_FOLDER = comp_dir
            UPLOAD_BACKUPS_FOLDER = back_dir

        prod_app = None
        dev_app = None
        try:
            # 1. Production mode must NOT auto-seed and must block seed_data()
            os.environ['FLASK_ENV'] = 'production'
            prod_app = create_app(TestConfig)
            with prod_app.app_context():
                assert Usuario.query.count() == 0, "Production startup must not auto-seed users"
                blocked = False
                try:
                    seed_data()
                except RuntimeError:
                    blocked = True
                assert blocked, "seed_data() must be blocked in production"
            print("  Production auto-seed disabled and seed_data() blocked: OK")

            # 2. Development mode: no auto-seed, explicit seed_data() uses dynamic random passwords
            os.environ['FLASK_ENV'] = 'development'
            dev_app = create_app(TestConfig)
            with dev_app.app_context():
                assert Usuario.query.count() == 0, "create_app() should not auto-seed"
                creds = seed_data()
                assert len(creds) >= 7, "Explicit dev seed should create test users"
                assert len(set(creds.values())) == len(creds), "Each seeded user must get a unique random password"

                users = Usuario.query.all()
                roles = {u.rol for u in users}
                expected_roles = {'Superadministrador', 'Administrador', 'Encargado', 'Usuario del Lote', 'Sereno'}
                assert expected_roles.issubset(roles), "All expected roles should be registered"

                lote_101 = Lote.query.filter_by(numero_lote="101").first()
                lote_102 = Lote.query.filter_by(numero_lote="102").first()
                assert lote_101.estado_expensa == 'Al día'
                assert lote_102.estado_expensa == 'Deudor'

                super_user = Usuario.query.filter_by(usuario="superadmin").first()
                assert super_user.check_password(creds['superadmin']), "Dynamic seeded password check failed"
            print("  Explicit dev seed with dynamic passwords: OK")

            # 3. Verify login and user creation (password required) via test_client
            client = dev_app.test_client()
            resp_login = client.post('/login', data={
                'usuario': 'superadmin',
                'password': creds['superadmin']
            }, follow_redirects=True)
            assert resp_login.status_code == 200
            assert 'Panel Superadministrador' in resp_login.get_data(as_text=True)
            print("  Login flow verified: OK")

            # Blank password must be rejected on user creation
            resp_blank = client.post('/usuarios/crear', data={
                'nombre': 'Test',
                'apellido': 'SinClave',
                'usuario': 'sinclave',
                'password': '',
                'rol': 'Sereno',
                'activo': 'y',
                'lote_id': '0'
            }, follow_redirects=True)
            assert resp_blank.status_code == 200
            with dev_app.app_context():
                assert Usuario.query.filter_by(usuario='sinclave').first() is None, "User without password must not be created"
            print("  User creation without password rejected: OK")

            # User creation with explicit password must succeed and force primer_acceso=True
            new_user_pwd = secrets.token_urlsafe(10)
            resp_create = client.post('/usuarios/crear', data={
                'nombre': 'Prueba',
                'apellido': 'Usuario',
                'usuario': 'usuarioprueba',
                'password': new_user_pwd,
                'rol': 'Sereno',
                'activo': 'y',
                'lote_id': '0'
            }, follow_redirects=True)
            assert resp_create.status_code == 200
            with dev_app.app_context():
                created = Usuario.query.filter_by(usuario='usuarioprueba').first()
                assert created is not None, "User with explicit password should be created"
                assert created.check_password(new_user_pwd), "Created user password mismatch"
                assert created.primer_acceso is True, "Created user must require password change"
            print("  User creation with explicit password verified: OK")
        finally:
            from models import db
            for app_instance in (dev_app, prod_app):
                if app_instance is not None:
                    with app_instance.app_context():
                        db.session.remove()
                        db.engine.dispose()
            if prev_env is None:
                os.environ.pop('FLASK_ENV', None)
            else:
                os.environ['FLASK_ENV'] = prev_env
            if prev_secret is None:
                os.environ.pop('SECRET_KEY', None)
            else:
                os.environ['SECRET_KEY'] = prev_secret


if __name__ == '__main__':
    try:
        test_license_plates()
        print("-" * 50)
        test_production_secret_key_required()
        print("-" * 50)
        test_isolated_db_seed_and_auth()
        print("-" * 50)
        print("ALL TESTS COMPLETED SUCCESSFULLY! The system is solid.")
    except Exception as e:
        print(f"Verification FAILED: {str(e)}")
        sys.exit(1)
