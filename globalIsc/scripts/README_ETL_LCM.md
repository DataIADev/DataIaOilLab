# Inicialización de LCM

La aplicación usa su configuración normal. Esta carga es manual y no se ejecuta al desplegar.
No requiere Excel ni datos de clientes. El comando de Django prepara seguridad y cuentas.
Los clientes, las máquinas y la configuración técnica se crean mediante HTTP con sesión y CSRF
contra el servidor web del mismo contenedor. No se envían invitaciones.

## Antes de aplicar

- Reservar una ventana sin otros usuarios ni procesos que escriban. Usar una base PostgreSQL
  exclusiva de esta instalación, esquema public, con las migraciones aplicadas y Redis con prefijo exclusivo.
- La simulación muestra el nombre real conectado y el número de usuarios. Confirmar el entorno
  y ese nombre de manera independiente. No deducir el nombre de la propia conexión en un automatismo.
- La ejecución real borra los datos administrados por Django, incluidos usuarios, roles personalizados,
  auditoría e históricos. Conserva esquema y migraciones. Invalida las sesiones y cachés del prefijo.
  No elimina archivos físicos, adjuntos, documentos ni tablas ajenas a Django. Utilizar almacenamiento
  de medios separado y limpio para una demostración.
- Tener una copia externa previa. La carga genera además un respaldo PostgreSQL en formato personalizado
  y verifica su índice antes del vaciado. La carpeta de salida debe ser nueva. Cada carga cambia las diez claves.
  Guardar respaldo y cuentas fuera del repositorio y de las rutas servidas por HTTP.
- La preparación de seguridad es transaccional. Cada petición HTTP posterior se confirma por separado.
  Ante un fallo, impedir accesos, conservar la carpeta de esa ejecución y corregir la causa antes de repetir
  con otra carpeta. Para recuperar datos, restaurar el primer antes.dump en una base vacía con pg_restore
  y comprobarla antes de cambiar la conexión. No sustituir la copia original por el respaldo de una carga parcial.

## Windows 11 con Docker Desktop

Desde la raíz de backend con PowerShell y el servicio web local activo. El nombre estándar es
dataia-local-backend. En el entorno aislado creado para esta prueba es lcm-inicial-web.
La primera instrucción solo simula. La segunda sustituye datos. La tercera solo comprueba el estado inicial.

~~~powershell
$etl = ".\globalIsc\scripts\run_final_lcm_etl.ps1"
& $etl -Container lcm-inicial-web
& $etl -Container lcm-inicial-web -Apply -ResetLocal -ConfirmDb lcm_inicial
& $etl -Container lcm-inicial-web -Verify
~~~

El lanzador comprueba que el contenedor sea el servicio web del proyecto local y copia los archivos
a backups/lcm-<id> en el host. Restringir el acceso a esa carpeta. Si el contenedor está detenido,
iniciar el proyecto correspondiente desde Docker Desktop antes de ejecutar el comando.

## Ubuntu con Docker

Incluir los archivos en la imagen de backend, con el mismo árbol de directorios. Usar el contenedor
web existente de esa versión. Desde el host, reemplazar el nombre del contenedor, el dominio público
autorizado por Django (sin protocolo) y el nombre de base confirmado. El dominio se usa como cabecera
Host y origen HTTPS por las cookies seguras. Las peticiones siguen en localhost dentro del contenedor.
El despliegue HTTPS debe confiar en X-Forwarded-Proto. La simulación no prueba el acceso HTTPS.

~~~bash
web=backend
docker exec "$web" bash scripts/run_final_lcm_etl.sh
~~~

Solo después de verificar el destino y la copia externa, ejecutar en Bash:

~~~bash
set -eu
umask 077
host=laboratorio.example.com
db=NOMBRE_CONFIRMADO
run=$(mktemp -d "$HOME/lcm-XXXXXXXX")
out="/tmp/$(basename "$run")"
status=0
docker exec "$web" bash scripts/run_final_lcm_etl.sh \
  --host-header "$host" --apply --reset --confirm-db "$db" --output "$out" || status=$?
if docker exec "$web" test -d "$out"; then
  docker cp "$web:$out/." "$run/"
  echo "Respaldo y archivos privados en $run"
fi
test "$status" -eq 0
docker exec "$web" bash scripts/run_final_lcm_etl.sh --verify
~~~

No recrear el contenedor hasta recuperar los archivos. La verificación es para el instante
inicial y fallará deliberadamente una vez que se creen muestras.

## Resultado

- Laboratorio LCM interno con admin1 y admin2. Son administradores de aplicación con acceso completo.
- Cuatro empresas externas ficticias, cada una con una máquina, un usuario de carga y otro de consulta.
  Se usan los roles estándar, por lo que el de carga también puede ver informes autorizados.
- Las cuentas usan el dominio de ejemplo lcm.example.com. El archivo privado cuentas.tsv contiene
  correo, contraseña generada, empresa y función. No hay correos reales ni vencimiento especial del piloto.
- Dos lubricantes, dos magnitudes y unidades, dos equipos y métodos, dos gestiones y dos lotes predefinidos.
  Viscosidad a 40 °C por grado ISO VG 46 y 68, agua por tipo de sistema hidráulico o circulación.
  Ambos campos de muestra son opcionales. Para probar los límites seleccionar los valores correspondientes.
  Hay cuatro criterios, tres comentarios por prueba y una escala de turbidez disponible para configurar.
  Los valores son demostrativos y requieren validación del laboratorio antes de un uso real.
- Sin puntos de muestreo precargados, lotes operativos, muestras, resultados ni reportes.
  El árbol básico de las máquinas y los registros de auditoría los crea la propia API.
- resumen.json contiene los conteos comprobados. No distribuir el respaldo ni el archivo de las diez claves
  a usuarios externos. Entregar a cada persona solo sus datos de acceso.
