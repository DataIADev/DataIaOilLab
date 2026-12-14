"""Create the minimum access baseline required before the Global Oil ETL."""

import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.misc.api.models.companies.index import Empresa
from apps.users.api.models.index import SecurityPermission, SecurityRole, SecurityRolePermission, User, UserCompanyProfile
from apps.users.api.services import ensure_user_profile, seed_default_permissions


GLOBAL_COMPANY = ("DATAIA OIL LAB", "DATAIA-OIL-LAB", True)
MINEROS_COMPANY = ("EMPRESA DE MINAS DE PRUEBA", "MINEROS-ALUVIAL", False)
ACCOUNTS = (
    ("admin@dataia.local", "Administrador", "Data IA", User.Role.GLOBAL, "admin_global", "DATAIA OIL LAB", True, True, True),
    ("laboratorista@dataia.local", "Laboratorista", "Data IA", User.Role.LABORATORISTA, "laboratorista", "DATAIA OIL LAB", False, False, False),
    ("admin@minas-prueba.local", "Administrador", "Minas de prueba", User.Role.ADMIN, "admin_empresa", "EMPRESA DE MINAS DE PRUEBA", True, False, False),
    ("muestras@minas-prueba.local", "Carga de", "Muestras", User.Role.EMPRESA, "empresa_carga_muestras", "EMPRESA DE MINAS DE PRUEBA", False, False, False),
)


class Command(BaseCommand):
    help = (
        "Crea o actualiza las cuentas iniciales de Data IA y la empresa de prueba para la ETL."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--password-env",
            default="ETL_BOOTSTRAP_PASSWORD",
            help="Variable de entorno con la contraseña inicial (nunca se imprime).",
        )
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Actualiza la contraseña de las cuentas existentes con la variable indicada.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get(options["password_env"], "")
        if len(password) < 12:
            raise CommandError(
                f"Defina {options['password_env']} con una contraseña de al menos 12 caracteres."
            )

        seed_default_permissions()
        # Only seed custom roles on creation: an administrator's later matrix
        # edits must survive subsequent ETL runs.
        for code, name in (("ventas_global", "Ventas"), ("conformidad_global", "Conformidad")):
            role, created = SecurityRole.objects.get_or_create(
                code=code,
                defaults={"name": name, "scope": SecurityRole.Scope.INTERNAL,
                          "legacy_role": User.Role.OPERARIO,
                          "data_scope": SecurityRole.DataScope.ALL_COMPANIES,
                          "default_home_path": "/reportes", "editable": True, "active": True},
            )
            if created:
                for permission in SecurityPermission.objects.filter(code__in=("reportes.ver", "reportes.ver_dashboard")):
                    SecurityRolePermission.objects.create(role=role, permission=permission, allowed=True)
        companies = {}
        for name, nit, is_internal in (GLOBAL_COMPANY, MINEROS_COMPANY):
            company, _ = Empresa.objects.update_or_create(
                nombre__iexact=name,
                is_internal=is_internal,
                defaults={
                    "nombre": name,
                    "nit": nit,
                    "email": "contacto@dataia.local" if is_internal else "contacto@minas-prueba.local",
                    "is_active": True,
                    "status": Empresa.Status.ACTIVE,
                },
            )
            companies[name] = company

        for email, first_name, last_name, legacy_role, role_code, company_name, is_company_admin, is_staff, is_superuser in ACCOUNTS:
            company = companies[company_name]
            user, created = User.objects.update_or_create(
                email=email,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "role": legacy_role,
                    "empresa": company,
                    "is_active": True,
                    "email_verified": True,
                    "access_status": User.AccessStatus.ACTIVE,
                    "is_read_only": False,
                    "is_staff": is_staff,
                    "is_superuser": is_superuser,
                    "home_path": "",
                    "data_scope_override": "",
                },
            )
            if created or options["reset_passwords"]:
                user.set_password(password)
                user.save(update_fields=["password"])

            role = SecurityRole.objects.get(code=role_code, active=True)
            ensure_user_profile(
                user,
                company,
                role=role,
                is_company_admin=is_company_admin,
                status=UserCompanyProfile.Status.ACTIVE,
            )
            self.stdout.write(f"{email} [{role.code}]")

        # Historical resets may preserve internal identities while removing
        # their company. Reattach only orphaned active internal accounts; do
        # not move users away from an existing company or overwrite roles.
        global_company = companies[GLOBAL_COMPANY[0]]
        orphaned = User.objects.filter(
            is_active=True, empresa__isnull=True,
            role__in=(User.Role.GLOBAL, User.Role.LABORATORISTA, User.Role.OPERARIO),
        )
        for user in orphaned:
            user.empresa = global_company
            user.save(update_fields=["empresa"])
            if not UserCompanyProfile.objects.filter(user=user, empresa=global_company).exists():
                role = SecurityRole.objects.filter(
                    legacy_role=user.role, active=True, scope__in=(SecurityRole.Scope.GLOBAL, SecurityRole.Scope.INTERNAL),
                ).order_by("id").first()
                if role:
                    ensure_user_profile(user, global_company, role=role, is_company_admin=user.role == User.Role.GLOBAL)

        self.stdout.write(self.style.SUCCESS("Accesos iniciales de Data IA y la empresa de prueba listos."))
