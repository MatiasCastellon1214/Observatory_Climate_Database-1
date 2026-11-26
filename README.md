# Observatorio Climático

Plataforma en preparación para centralizar, validar y consultar información meteorológica de distintos organismos y proveedores.

## Tecnologías

- Python 3.12, FastAPI, SQLAlchemy 2.x, Pydantic Settings y Alembic.
- PostgreSQL 16 con PostGIS 3.x.
- Docker Compose para la API y la base de datos.
- pytest y HTTPX para pruebas.

## Requisitos previos

- Docker Desktop con Docker Compose.
- Python 3.12 solo si se desea ejecutar las pruebas o la API fuera de Docker.

## Configuración inicial

Desde la raíz del proyecto, cree `.env` a partir de la plantilla:

```powershell
Copy-Item backend\.env.example .env
```

Edite `.env` y reemplace las contraseñas de ejemplo. Use contraseñas distintas para `POSTGRES_PASSWORD` (usuario de aplicación) y `POSTGRES_ADMIN_PASSWORD` (inicialización de la base). El `.gitignore` excluye `.env`. No es necesario instalar Python en el equipo para iniciar los contenedores.

## Iniciar la aplicación completa con Docker

Desde la raíz del proyecto:

```powershell
docker compose up --build -d
docker compose ps
```

Docker Compose inicia PostgreSQL/PostGIS y, cuando la base de datos está lista, aplica las migraciones y ejecuta FastAPI en un contenedor separado. La API escucha dentro de Docker en `0.0.0.0:8000` y queda publicada solo en localhost.

- API: <http://127.0.0.1:8000>
- Salud: <http://127.0.0.1:8000/health>
- Salud de PostgreSQL/PostGIS: <http://127.0.0.1:8000/health/db>
- Swagger: <http://127.0.0.1:8000/docs>

La API usa `db:5432` para comunicarse con PostgreSQL dentro de la red de Docker; `POSTGRES_PORT` en `.env` solo determina el puerto de PostgreSQL publicado en el equipo.
Si el puerto `8000` ya está ocupado, agregue `API_PORT=8010` a `.env` y use `http://127.0.0.1:8010` en las direcciones anteriores.

Para ver los registros o detener los contenedores:

```powershell
docker compose logs -f api
docker compose down
```

`docker compose down` conserva los datos de PostgreSQL en el volumen. Para borrar también la base de datos y su volumen, use `docker compose down -v`; esto elimina permanentemente los datos.

## Importar un informe PDF de Ledesma

La API acepta informes PDF de Ledesma en:

```text
POST /api/v1/ingestions/ledesma-pdf
```

Desde PowerShell, establezca la ruta al PDF y súbalo:

```powershell
$pdfPath = "C:\ruta\24.05.2026 TEMP.pdf"
curl.exe -F "file=@$pdfPath;type=application/pdf" http://localhost:8000/api/v1/ingestions/ledesma-pdf
```

La respuesta informa la fecha del reporte, las filas procesadas, los valores diarios y mensuales, los faltantes y las filas totalizadas excluidas. La aplicación calcula SHA-256 y rechaza duplicados por fuente incluso si el archivo previo no pudo analizarse; una repetición responde con HTTP 200 y `duplicate: true`. No existe una opción para volver a insertar el mismo PDF.

El PDF original se conserva en `storage/processed/`; los archivos PDF válidos que no puedan analizarse se guardan en `storage/rejected/`. El directorio `storage/` está excluido de Git.

El adaptador procesa temperaturas mínima y máxima (`degC`) y lluvia (`mm`) tanto para el bloque diario como para el bloque `Acum. Mes`. Según los encabezados, en este MVP los valores mensuales se interpretan como extremos/acumulados hasta la fecha del informe. Se distinguen con `period_kind = 'reported_month'`; `observation_date` es la fecha de referencia del informe y `period_label` conserva el mes informado (por ejemplo, `Feb/2026`). No se confunden con observaciones diarias. Los campos vacíos se guardan como SQL `NULL` y `value_status = 'missing'`; el valor `0` se conserva como medición. Los códigos de `Casilla` y los textos de `Finca`, `Sector` y `UE` se conservan como los reporta Ledesma, sin afirmar que sean estaciones globales ni fusionarlos con las de otras fuentes. Las filas `Total` no se convierten en observaciones; el PDF original sí se conserva.

### Cómo interpretar los agregados mensuales

Cada fila en `observations` representa un valor extraído del PDF. Las filas diarias (`Min`, `Max`, `Lluvia`) tienen `period_kind = 'daily'`; las del bloque `Acum. Mes` tienen `period_kind = 'reported_month'`, la fecha del informe como referencia, el mes de referencia en `period_label` y una variable/unidad canónica (`degC` o `mm`). Esta interpretación sigue los nombres impresos en el documento y puede ajustarse si el proveedor especifica otra semántica.

Los nombres canónicos mensuales indican que son extremos o acumulados hasta la fecha del informe: `month_to_date_air_temperature_minimum`, `month_to_date_air_temperature_maximum` y `month_to_date_precipitation_accumulation`. La fecha en estas filas es la fecha de referencia del reporte, no significa que el acumulado sea una medición diaria. Un dato faltante conserva `value = NULL` y `value_status = 'missing'`; no se usa el texto `"null"` ni `NaN`. `LIMIT` sin `ORDER BY` no garantiza el orden de las filas y puede intercalar registros diarios y mensuales.

Para ver solo observaciones diarias ya normalizadas, use:

```sql
SELECT
    observation_date,
    source_site_code,
    source_site_name,
    source_variable_name,
    value,
    canonical_unit,
    value_status
FROM observations
WHERE is_current = true
  AND period_kind = 'daily'
  AND normalization_status = 'normalized'
ORDER BY observation_date DESC, source_site_name, source_variable_name
LIMIT 20;
```

Para revisar cuántas filas hay en cada estado:

```sql
SELECT period_kind, normalization_status, count(*) AS filas,
       count(*) FILTER (WHERE value IS NULL) AS faltantes
FROM observations
WHERE is_current = true
GROUP BY period_kind, normalization_status
ORDER BY period_kind, normalization_status;
```

El endpoint de consulta y las descargas conservan por defecto el filtro diario. Para consultar los agregados mensuales, indique `period_kind=reported_month`; la respuesta incluye `period_kind` y `period_label` para identificar su interpretación:

```text
GET /api/v1/observations?source=ledesma&period_kind=reported_month&date=2026-02-01
```

## Consultar y descargar observaciones normalizadas

La consulta `GET /api/v1/observations` devuelve JSON y por defecto incluye datos diarios normalizados. Ordena por fecha de referencia descendente (más reciente primero); los empates se ordenan por fuente, sitio y variable. Permite filtrar por fuente, código informado por el proveedor, variable, período, fecha exacta o rango:

```text
GET /api/v1/observations?source=ledesma&site_code=1101&variable=daily_air_temperature_minimum&period_kind=daily&start_date=2026-05-01&end_date=2026-05-31&limit=100&offset=0
```

`date=2026-05-24` busca un día exacto; se usa en lugar de `start_date`/`end_date`. Los filtros de fecha aceptan ISO `AAAA-MM-DD`. La respuesta paginada incluye `X-Total-Count` con el total que coincide con los filtros, antes de aplicar `limit` y `offset`. El límite por defecto es 1000 y el máximo 10000.

Los tres endpoints de descarga aplican los mismos filtros y descargan todos los resultados coincidentes (sin paginación):

```text
GET /api/v1/observations/export.csv?source=ledesma&start_date=2026-05-01&end_date=2026-05-31
GET /api/v1/observations/export.xlsx?source=ledesma&start_date=2026-05-01&end_date=2026-05-31
GET /api/v1/observations/export.json?source=ledesma&date=2026-05-24
```

Ejemplos desde PowerShell:

```powershell
$query = "source=ledesma&start_date=2026-05-01&end_date=2026-05-31"
curl.exe -L -o observaciones.csv "http://localhost:8000/api/v1/observations/export.csv?$query"
curl.exe -L -o observaciones.xlsx "http://localhost:8000/api/v1/observations/export.xlsx?$query"
curl.exe -L -o observaciones.json "http://localhost:8000/api/v1/observations/export.json?$query"
```

Los endpoints también están documentados en Swagger: <http://localhost:8000/docs>. Los adaptadores futuros —incluidos los que consulten APIs de SMN o INTA— deben entregar sus datos al mismo modelo común, manteniendo sus alias y unidades de origen.

## Ver la base de datos

Abra una consola `psql` dentro del contenedor PostgreSQL:

```powershell
docker compose exec db psql -U postgres -d observatorio_climatico
```

Comandos útiles dentro de `psql`:

```sql
\dt
SELECT code, name FROM data_sources;
SELECT code, name, canonical_unit FROM variables ORDER BY code;
SELECT observation_date, source_site_code, source_variable_name, value, value_status
FROM observations
WHERE is_current = true
ORDER BY observation_date DESC, source_site_code
LIMIT 20;
\q
```

También se puede correr una consulta puntual desde PowerShell:

```powershell
docker compose exec db psql -U postgres -d observatorio_climatico -c "SELECT count(*) FROM observations WHERE is_current = true;"
```

Por ahora no se exponen `PUT` ni `DELETE`: las mediciones tienen historial versionado y borrar o sobrescribir datos perdería trazabilidad. Si llega un PDF distinto con una corrección, las nuevas observaciones pasan a ser la versión vigente y las anteriores se conservan.

## Organización del backend

- `app/api/v1/`: validación HTTP y respuestas.
- `app/schemas/`: contratos de entrada/salida de la API.
- `app/services/`: casos de uso, filtros y exportaciones.
- `app/repositories/`: consultas y persistencia SQLAlchemy.
- `app/ingestion/`: parser y flujo particular de cada proveedor/formato.
- `app/models/`: entidades y mapeo relacional.

Cada nuevo proveedor debería sumar un adaptador en `app/ingestion/` y reutilizar el modelo común de fuentes, alias, documentos y observaciones, en lugar de crear una API o tablas duplicadas por organismo.

## Reiniciar los datos del MVP sin cambiar el esquema

Si solo se quiere borrar la información cargada y volver a importar los PDF, no hace falta borrar el volumen ni recrear la base. Primero entre a `psql`:

```powershell
docker compose exec db psql -U postgres -d observatorio_climatico
```

**El siguiente comando borra de forma irreversible todos los proveedores, documentos, lotes, alias, variables y observaciones del MVP.** Haga un respaldo antes si necesita conservarlos:

```sql
BEGIN;
TRUNCATE TABLE observations, ingestion_batches, documents, variable_aliases, variables, data_sources
RESTART IDENTITY CASCADE;
COMMIT;
\q
```

Esto conserva las tablas, las extensiones y el esquema; no migra datos ni requiere reiniciar Docker. Los PDF almacenados en `storage/processed/` y `storage/rejected/` están fuera de PostgreSQL, así que este comando no los borra. Al cargar de nuevo un documento, se calcula su hash y se registra otra vez en la base.

Para volver a levantar los servicios desde la raíz del proyecto:

```powershell
docker compose up --build -d
docker compose ps
```

Confirme que `db` esté healthy y que la API responda en <http://localhost:8000/health/db>. El inicio habitual de este repositorio ejecuta `alembic upgrade head` para asegurar que exista el esquema actual; eso no migra las observaciones ni importa datos.

## Cargar uno o varios PDF

Para cargar un archivo, use el endpoint una vez:

```powershell
$pdfPath = "C:\ruta\24.05.2026 TEMP.pdf"
curl.exe -sS -F "file=@$pdfPath;type=application/pdf" http://localhost:8000/api/v1/ingestions/ledesma-pdf
```

Para cargar todos los PDF de una carpeta:

```powershell
$apiUrl = "http://localhost:8000/api/v1/ingestions/ledesma-pdf"
Get-ChildItem -LiteralPath "C:\ruta\pdfs" -Filter "*.pdf" -File |
    Sort-Object Name |
    ForEach-Object {
        Write-Host "Cargando $($_.Name)"
        curl.exe -sS -F "file=@$($_.FullName);type=application/pdf" $apiUrl
    }
```

Cada archivo se procesa y confirma individualmente. Si uno falla, revise su respuesta y los logs de la API; los siguientes archivos del lote igualmente se intentan cargar. Subir otra vez el mismo contenido se identifica como duplicado aunque el nombre del archivo haya cambiado.

## Iniciar solo PostgreSQL

Si se desea ejecutar FastAPI directamente en el equipo, inicie solamente la base:

```powershell
docker compose up -d db
docker compose ps
docker compose exec db psql -U postgres -d observatorio_climatico -c "SELECT PostGIS_Full_Version();"
```

El script `scripts/init-db/01-enable-postgis.sql` se ejecuta únicamente cuando PostgreSQL inicializa un volumen vacío. Si el volumen ya existía, compruebe y habilite la extensión mediante una operación SQL controlada:

```powershell
docker compose exec db psql -U postgres -d observatorio_climatico -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

Al usar otro nombre en `POSTGRES_DB`, reemplace `observatorio_climatico` en ese comando por el valor configurado.

## Ejecutar FastAPI fuera de Docker

Este modo requiere Python 3.12, un entorno virtual y PostgreSQL iniciado con Docker. Desde la raíz:

```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
Set-Location backend
python -m uvicorn app.main:app --reload
```

- API: <http://127.0.0.1:8000>
- Salud: <http://127.0.0.1:8000/health>
- Salud de PostgreSQL/PostGIS: <http://127.0.0.1:8000/health/db>
- Swagger: <http://127.0.0.1:8000/docs>

## Pruebas

Las pruebas pueden ejecutarse dentro del contenedor de la API:

```powershell
docker compose exec api python -m pytest tests -q
```

O fuera de Docker, desde la raíz y con el entorno virtual activado:

```powershell
Set-Location backend
python -m pytest tests -q
```

Las pruebas unitarias del parser usan tablas simuladas; no requieren credenciales reales ni una base externa.

## Alembic

La API aplica automáticamente las migraciones pendientes al iniciar el contenedor. Para consultar la revisión aplicada:

```powershell
docker compose exec api alembic current
```

No ejecute `docker compose down -v` salvo que realmente quiera borrar los datos de la base.
