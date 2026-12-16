from django.db import migrations
from django.db.models import Q


def fill_missing_emails(apps, schema_editor):
    companies = apps.get_model("misc", "Empresa").objects.using(schema_editor.connection.alias)
    lab = companies.filter(nombre="Laboratorio LCM", is_internal=True)
    if not lab.exists():
        return
    missing = Q(email__isnull=True) | Q(email="")
    lab.filter(missing).update(email="laboratorio@lubricaciondeclasemundial.com")
    for index, name in enumerate(
        ("Taller Nébora", "Logística Brumavia", "Planta Lunérix", "Transportes Veloria"), 1
    ):
        companies.filter(missing, nombre=name, is_internal=False).update(
            email=f"contacto{index}@lcm.example.com"
        )


class Migration(migrations.Migration):
    dependencies = [("misc", "0049_condicion_magnitud_categoria")]
    operations = [migrations.RunPython(fill_missing_emails, migrations.RunPython.noop)]
