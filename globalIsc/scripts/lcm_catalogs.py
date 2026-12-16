"""Datos ficticios para ensayar el flujo. Los límites no son criterios de servicio."""

from django.utils.text import slugify

COMPANIES = ("Taller Nébora", "Logística Brumavia", "Planta Lunérix", "Transportes Veloria")

TESTS = (
    {
        "code": "VIS40", "name": "Viscosidad cinemática a 40 °C",
        "magnitude": "Viscosidad cinemática", "unit": "Milímetro cuadrado por segundo",
        "symbol": "mm²/s", "equipment": "Viscosímetro Lúmora V4", "method": "ASTM D445",
        "catalog": "grado_viscosidad", "label": "Grado de viscosidad",
        "rules": [
            ("vg46", "ISO VG 46", {"operador": "between", "min_aceptable": 41.4, "max_aceptable": 50.6}),
            ("vg68", "ISO VG 68", {"operador": "between", "min_aceptable": 61.2, "max_aceptable": 74.8}),
        ],
    },
    {
        "code": "H2O", "name": "Contenido de agua",
        "magnitude": "Fracción másica", "unit": "Miligramo por kilogramo",
        "symbol": "mg/kg", "equipment": "Titulador Lúmora K2", "method": "ASTM D6304",
        "catalog": "tipo_sistema", "label": "Tipo de sistema",
        "rules": [
            ("hidraulico", "Hidráulico", {"operador": "max", "max_aceptable": 250}),
            ("circulacion", "Circulación", {"operador": "max", "max_aceptable": 400}),
        ],
    },
)


def configure_limits(api, spec, test):
    catalog = api.post("technical-config/catalogs/", nombre=spec["label"], codigo=spec["catalog"],
                       tipo_muestra="aceite", permite_desconocido=True, es_requerido_en_muestra=False)
    field = api.post("technical-config/sample-fields/", nombre_visible=spec["label"],
                     codigo=spec["catalog"], tipo_muestra="aceite", catalogo=catalog["id"],
                     obligatorio=False, permite_desconocido=True, visible_en_ingreso=True,
                     visible_en_asignacion=True, ayuda="Datos de demostración.")
    result = test["resultados"][0]
    division = result["divisiones"][0]
    component = division["componentes"][0]
    key = slugify(f"{result['nombre']} {component['nombre']}").replace("-", "_")
    leaf = {
        "codigo": key, "nombre": spec["name"], "unidad": spec["symbol"],
        "resultado": result["id"], "division": division["id"],
        "componente": division["componentes"][0]["id"], "origen_limite": "catalogo",
        # El intervalo completo pertenece a cada criterio de la matriz.
        "operador": "max", "tipo_comparacion": "numerica",
        "participa": True, "evalua": True,
    }
    criteria = []
    for code, name, rule in spec["rules"]:
        item = api.post("technical-config/catalog-items/", catalogo=catalog["id"],
                        version=catalog["version_actual"], nombre=name, codigo=code)
        criteria.append({
            "nombre": name, "codigo": code, "tipo_criterio": "catalogo_item",
            "catalogo_item": item["id"], "valor": name,
            "valores": {key: {**rule, "usar_amarillo": False}},
            "selecciones_catalogo": [{"catalogo": catalog["id"], "item": item["id"]}],
        })
    source = api.post(
        "technical-config/limit-sources/configure/", prueba=test["id"], fuente="catalogos",
        catalogos=[{"catalogo": catalog["id"], "campo_tecnico_muestra": field["id"]}],
        modo_seleccion="desde_muestra_editable", publicar=True,
        decision={"nombre": "Demostración · " + spec["name"], "campos": []},
        campos=[leaf], criterios=criteria,
    )
    fields = api.get("technical-config/limit-fields/")
    limit, = [row for row in fields if row["fuente_limite"] == source["id"]]
    name = spec["name"]
    api.request("PATCH", f"technical-config/limit-fields/{limit['id']}/", {
        "comentario_normal": f"{name} dentro del intervalo de demostración.",
        "comentario_fuera_limite": f"{name} fuera del intervalo de demostración. Revisar la tendencia.",
        "comentario_no_evaluable": f"{name} sin evaluación. Verificar el dato y el criterio seleccionado.",
    })


def load_catalogs(api):
    for grade in (46, 68):
        api.post("lubricants/", fabricante="Nubérix Demo", referencia=f"Fluido VG {grade}")
    scale = api.post("technical-config/comparison-scales/", nombre="Turbidez visual", codigo="turbidez")
    for order, label in enumerate(("Transparente", "Ligeramente turbio", "Turbio"), 1):
        api.post("technical-config/comparison-scale-items/", escala=scale["id"], etiqueta=label, orden=order)

    details = []
    for spec in TESTS:
        code, name = spec["code"], spec["name"]
        category = api.post("technical-catalogs/unit-categories/", nombre=spec["magnitude"])
        unit = api.post("technical-catalogs/units/", nombre=spec["unit"], simbolo=spec["symbol"],
                        categoria=category["id"])
        equipment = api.post("technical-catalogs/test-equipment/", codigo=code, nombre=spec["equipment"])
        method = api.post("technical-catalogs/equipment-methods/", equipo_prueba=equipment["id"],
                          codigo=spec["method"].replace(" ", ""), nombre=spec["method"],
                          norma_referencia=spec["method"])
        created = api.post("lubrication/tests/", nombre_variable=name, acronimo=code,
                           metodo=method["id"], unidad_catalogo=unit["id"],
                           resultados=[{"nombre": name, "acronimo": code, "orden": 1}])
        test = api.get(f"lubrication/tests/{created['id']}/")
        configure_limits(api, spec, test)
        details.append({"prueba": test["id"], "equipo_prueba": equipment["id"],
                        "metodo_equipo": method["id"], "unidad": spec["symbol"]})
    for name, days, selection in (("Rutina", 5, details), ("Control de viscosidad", 2, details[:1])):
        management = api.post("technical-catalogs/sample-management-types/", nombre=name,
                              dias_habiles=days, aplica_a_todos=True,
                              pruebas_sugeridas=[row["prueba"] for row in selection])
        api.post("technical-catalogs/predefined-test-batches/", nombre=name, tipo_lote="gestion",
                 tipo_gestion=management["id"], es_default=True, detalles=selection)
