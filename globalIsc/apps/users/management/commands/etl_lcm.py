"""Inicializa una base de demostración por la API del mismo contenedor."""
import json
import os
import subprocess
from pathlib import Path
from secrets import token_urlsafe

import requests
from django.apps import apps
from django.conf import settings
from django.core.cache import caches
from django.core.management import BaseCommand, CommandError, call_command
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor

from apps.misc.api.models.companies.index import Empresa
from apps.users.api.models.index import SecurityRole, User
from apps.users.api.services import ensure_user_profile, seed_default_permissions
from scripts.lcm_catalogs import COMPANIES, load_catalogs

LAB_EMAIL = "laboratorio@lubricaciondeclasemundial.com"
ADMINS = (
    ("Luisa", "Mangones", "tribologolidermedellin@lubricaciondeclasemundial.com"),
    ("Roxana", "Rodelo", LAB_EMAIL),
)


class Api:
    """Sesión HTTP local, también para despliegues con cookies Secure."""

    def __init__(self, host):
        self.session = requests.Session()
        self.session.trust_env = False
        self.origin = "http://localhost:8000"
        self.secure = bool(host)
        if host:
            self.session.headers.update({"Host": host, "X-Forwarded-Proto": "https"})
            self.origin = "https://" + host
        self.get("users/csrf/")
        if not self.session.cookies.get(settings.CSRF_COOKIE_NAME):
            raise CommandError("La API no entregó la cookie CSRF.")

    def request(self, method, path, data=None):
        headers = {"Referer": self.origin + "/",
                   "X-CSRFToken": self.session.cookies.get(settings.CSRF_COOKIE_NAME, "")}
        if self.secure:
            headers["Cookie"] = "; ".join(f"{c.name}={c.value}" for c in self.session.cookies)
        response = self.session.request(method, "http://localhost:8000/api/" + path, json=data,
                                        headers=headers, allow_redirects=False, timeout=90)
        if not 200 <= response.status_code < 300:
            detail = response.text[:400] if response.status_code == 400 and path != "users/login/" else ""
            raise CommandError(f"{method} {path} HTTP {response.status_code} {detail}")
        if not response.content:
            return None
        result = response.json()
        if isinstance(result, dict) and "results" in result and "count" in result:
            return result["results"]
        return result

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, **data):
        return self.request("POST", path, data)


def backup(directory):
    db = connection.settings_dict
    target = directory / "antes.dump"
    subprocess.run(["pg_dump", "-Fc", "-h", db["HOST"], "-p", str(db["PORT"]), "-U", db["USER"],
                    "-d", db["NAME"], "-f", str(target)], check=True,
                   env={**os.environ, "PGPASSWORD": db["PASSWORD"]})
    subprocess.run(["pg_restore", "--list", str(target)], check=True, stdout=subprocess.DEVNULL)


def account(company, role, name, email, credentials, last_name=""):
    password = token_urlsafe(21)
    user = User.objects.create_user(email=email, password=password, first_name=name, last_name=last_name,
                                    empresa=company, role=role.legacy_role, email_verified=True,
                                    is_active=True, access_status=User.AccessStatus.ACTIVE)
    ensure_user_profile(user, company, role=role, is_company_admin=company.is_internal)
    credentials.write(f"{email}\t{password}\t{company.nombre}\t{user.get_full_name()}\n")
    credentials.flush()
    return email, password


@transaction.atomic
def initialize(credentials):
    call_command("flush", interactive=False, verbosity=0)
    seed_default_permissions()
    lab = Empresa.objects.create(nombre="Laboratorio LCM", is_internal=True, email=LAB_EMAIL)
    role = SecurityRole.objects.get(legacy_role=User.Role.GLOBAL)
    role.name = "Administrador de laboratorio"
    role.save(update_fields=["name"])
    admins = [account(lab, role, first, email, credentials, last_name=last)
              for first, last, email in ADMINS]
    return admins[0]


def customers(api, credentials):
    loader = SecurityRole.objects.get(code="empresa_carga_muestras")
    reader = SecurityRole.objects.get(code="empresa_consulta")
    for n, name in enumerate(COMPANIES, 1):
        row = api.post("companies/", nombre=name, email=f"contacto{n}@lcm.example.com", is_active=True)
        company = Empresa.objects.get(pk=row["id"], nombre=name, is_internal=False)
        with transaction.atomic():
            account(company, loader, "Registro de muestras", f"carga{n}@lcm.example.com", credentials)
            account(company, reader, "Consulta de informes", f"consulta{n}@lcm.example.com", credentials)
        api.post("machines/", empresa=company.pk, nombre=f"Central hidráulica Névix {n}",
                 codigo_equipo=f"CH-{n:02}", activo=True)


def verify():
    expected = {
        "users.User": 10, "users.UserCompanyProfile": 10, "misc.Empresa": 5,
        "activesTree.Maquina": 4, "activesTree.Lubricante": 2,
        "misc.Prueba": 2, "misc.EquipoPrueba": 2, "misc.MetodoEquipo": 2,
        "misc.Unidad": 2, "misc.CategoriaUnidad": 2, "misc.TipoGestionMuestra": 2,
        "misc.CampoTecnicoMuestra": 2, "misc.EscalaComparacion": 1, "misc.EscalaComparacionItem": 3,
        "misc.LotePruebasPredefinido": 2, "misc.LotePruebasPredefinidoDetalle": 3,
        "misc.PruebaFuenteLimite": 2, "misc.PruebaLimiteCampo": 2, "misc.CriterioEvaluacionLimite": 4,
        "muestras.Muestra": 0, "muestras.LoteMuestras": 0, "resultado.Resultado": 0, "reporte.Reporte": 0,
    }
    for label, count in expected.items():
        actual = apps.get_model(label)._base_manager.count()
        if actual != count:
            raise CommandError(f"{label}: se esperaban {count}, se encontraron {actual}.")
    for field in apps.get_model("misc.PruebaLimiteCampo").objects.all():
        if not all((field.comentario_normal, field.comentario_fuera_limite, field.comentario_no_evaluable)):
            raise CommandError("Faltan comentarios técnicos.")
        source = field.fuente_limite
        criteria = list(source.criterios.filter(activo=True))
        if not source.publicada or not source.activo or len(criteria) != 2 or any(
            not row.valores_limite.get(field.codigo) for row in criteria
        ):
            raise CommandError("Los límites no corresponden al campo evaluable.")
    admins = User.objects.filter(role=User.Role.GLOBAL, empresa__is_internal=True)
    if sorted(admins.values_list("first_name", "last_name", "email")) != sorted(ADMINS):
        raise CommandError("Las cuentas administrativas no corresponden a las de LCM.")
    if not Empresa.objects.filter(is_internal=True, nombre="Laboratorio LCM", email=LAB_EMAIL).exists():
        raise CommandError("Revise el correo de Laboratorio LCM.")
    for n, name in enumerate(COMPANIES, 1):
        if not Empresa.objects.filter(is_internal=False, nombre=name, email=f"contacto{n}@lcm.example.com").exists():
            raise CommandError(f"Revise el correo de {name}.")
    for company in Empresa.objects.filter(is_internal=False):
        roles = company.user_set.values_list("company_profiles__role__code", flat=True)
        if sorted(roles) != ["empresa_carga_muestras", "empresa_consulta"]:
            raise CommandError("Perfiles externos incompletos.")
    return expected


class Command(BaseCommand):
    help = "Simula la semilla LCM. Para sustituir todos los datos use --apply --reset --confirm-db NOMBRE."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--reset", action="store_true")
        parser.add_argument("--confirm-db")
        parser.add_argument("--output")
        parser.add_argument("--host-header", default=os.getenv("LCM_API_HOST_HEADER", ""))
        parser.add_argument("--verify", action="store_true")

    def handle(self, **opts):
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database(), current_schema()")
            database, schema = cursor.fetchone()
        self.stdout.write(f"Destino {database} / {schema}. Usuarios actuales {User.objects.count()}.")
        if opts["verify"]:
            if opts["apply"] or opts["reset"]:
                raise CommandError("Use --verify por separado.")
            self.stdout.write(json.dumps(verify()))
            return
        if not opts["apply"] and not opts["reset"]:
            self.stdout.write("Simulación sin cambios. Se reemplazarían todos los datos de la aplicación "
                              "por 2 administradores, 4 empresas, 8 usuarios externos y catálogos sin muestras.")
            return
        if not (opts["apply"] and opts["reset"] and opts["confirm_db"] == database and opts["output"]):
            raise CommandError("Se requieren --apply --reset --confirm-db NOMBRE --output DIRECTORIO_NUEVO.")
        if schema != "public" or database in {"postgres", "template0", "template1"}:
            raise CommandError("Destino incompatible.")
        executor = MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            raise CommandError("Hay migraciones pendientes.")
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(834927152)")
            if not cursor.fetchone()[0]:
                raise CommandError("Ya se está ejecutando una carga.")
        try:
            self.run_load(opts)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(834927152)")

    def run_load(self, opts):
        if settings.SESSION_COOKIE_SECURE and not opts["host_header"]:
            raise CommandError("Indique --host-header con el dominio HTTPS del servicio.")
        api = Api(opts["host_header"])
        directory = Path(opts["output"])
        directory.mkdir(mode=0o700, exist_ok=False)
        backup(directory)
        self.stdout.write(f"Respaldo creado en {directory}/antes.dump")
        for alias in ("sessions", "default"):
            cache = caches[alias]
            if not cache.key_prefix or any(ch in cache.key_prefix for ch in "*?[]") or not hasattr(cache, "delete_pattern"):
                raise CommandError("Se requiere un prefijo de caché exclusivo.")
        for alias in ("sessions", "default"):
            caches[alias].delete_pattern("*")
        with (directory / "cuentas.tsv").open("x", encoding="utf-8") as credentials:
            email, password = initialize(credentials)
            api.post("users/login/", email=email, password=password)
            customers(api, credentials)
        load_catalogs(api)
        api.post("users/logout/")
        summary = verify()
        (directory / "resumen.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        self.stdout.write(f"Carga verificada. Resumen y cuentas en {directory}.")
