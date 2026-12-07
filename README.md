# Sistema de Gestión Barrio Cerrado Los Fresnos

Aplicación web desarrollada en **Python (Flask)** con **Flask-SQLAlchemy**, **SQLite**, **Flask-Login** y **Flask-WTF** para la administración integral de visitas, lotes, expensas y seguridad de acceso del barrio.

## Funcionalidades principales

- **Control de accesos (Sereno):** consola operativa diaria con filtros por lote, DNI, patente, nombre, apellido y estado; registro automático de fecha/hora de ingreso y egreso.
- **Gestión de visitas (Propietario / Usuario del Lote):** carga de visitas programadas (con datos opcionales de vehículo y validación de patentes argentinas `ABC123` / `AB123CD`), cancelación de visitas pendientes y bloqueo automático de nuevas visitas si el lote registra deuda.
- **Gestión de expensas:** carga de comprobantes (`PDF`, `PNG`, `JPG`, `JPEG`) por período, historial por lote y validación (aprobación/rechazo con motivo) por parte del Encargado.
- **Administración:** ABM de usuarios con roles (`Superadministrador`, `Administrador`, `Encargado`, `Usuario del Lote`, `Sereno`), lotes e integrantes del lote.
- **Reportes, auditoría y respaldos:** exportación de reportes en PDF y Excel, registro de auditoría de acciones y respaldos locales en entorno SQLite.

## Requisitos previos

- Python **3.12** o superior
- `pip`

## Instalación y ejecución local

1. **Clonar el repositorio** (o ubicarse en la carpeta del proyecto):
   ```bash
   git clone <URL_DEL_REPOSITORIO_PRIVADO>
   cd "Barrio Los Fresnos"
   ```

2. **Crear y activar un entorno virtual:**

   - En **Windows (PowerShell):**
     ```powershell
     python -m venv venv
     .\venv\Scripts\Activate.ps1
     ```
   - En **Windows (CMD):**
     ```cmd
     python -m venv venv
     venv\Scripts\activate.bat
     ```
   - En **Linux / macOS:**
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```

3. **Instalar las dependencias:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configurar variables de entorno mediante `.env` (recomendado en desarrollo y obligatorio `SECRET_KEY` en producción):**
   Copiar `.env.example` a `.env` y generar una clave secreta segura:
   ```powershell
   Copy-Item .env.example .env
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Pegar el valor generado en la línea `SECRET_KEY=...` dentro de `.env`.
   > - En **desarrollo local**, si no se define `SECRET_KEY`, Flask genera una clave temporal por sesión y muestra una advertencia.
   > - En **producción** (`FLASK_ENV=production` o `RENDER=true`), la aplicación **impide el inicio** si `SECRET_KEY` no está configurada.
   > - Si `DATABASE_URL` no está definida, la aplicación utiliza SQLite local en `database/los_fresnos.db`.

5. **(Opcional, solo en base local vacía de desarrollo) Cargar datos de prueba:**
   La aplicación **no** crea usuarios ni datos ficticios automáticamente al iniciar. Si necesitás poblar una base vacía para pruebas locales, ejecutá explícitamente:
   ```bash
   flask --app app seed-dev
   ```
   *(o `python app.py --seed-dev`)*. Este comando genera contraseñas aleatorias temporales y las muestra por consola una única vez. Está bloqueado en producción.

6. **Ejecutar la aplicación:**
   ```bash
   python app.py
   ```
   La aplicación quedará disponible en `http://127.0.0.1:5000` (y en la red local mediante la IP del equipo en el puerto `5000`).

7. **Ejecutar verificación de pruebas:**
   ```bash
   python verify_app.py
   ```

## Estructura del proyecto

```text
Barrio Los Fresnos/
├── app.py              # Inicialización de Flask, extensiones y seed de desarrollo
├── config.py           # Configuración de aplicación, rutas y límites de carga
├── models.py           # Modelos SQLAlchemy y hashing de contraseñas con bcrypt
├── forms.py            # Formularios Flask-WTF y validadores
├── routes.py           # Rutas, control de roles, reportes PDF/Excel y lógica web
├── verify_app.py       # Script de verificación rápida
├── requirements.txt    # Dependencias Python del proyecto
├── .env.example        # Plantilla de variables de entorno
├── static/             # Hojas de estilo CSS
├── templates/          # Plantillas HTML (Jinja2 + Bootstrap 5)
├── database/           # Base SQLite local (excluida de Git)
├── uploads/            # Comprobantes y respaldos locales (excluida de Git)
└── scratch/            # Reportes temporales generados (excluida de Git)
```

## Notas sobre datos y archivos locales

- Las carpetas `database/`, `uploads/` y `scratch/` están excluidas del control de versiones mediante `.gitignore` para proteger los datos reales, comprobantes y respaldos.
- Al iniciar con una base de datos vacía en entorno local, `seed_data()` en `app.py` crea datos iniciales de prueba para desarrollo. En un entorno productivo se debe deshabilitar el seed automático y gestionar usuarios con contraseñas seguras.
