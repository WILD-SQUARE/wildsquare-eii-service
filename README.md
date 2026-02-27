# WildSquare EII Microservice

Microservicio Python que sirve el **Ecosystem Integrity Index (EII)** de [The Landbanking Group](https://ecosystemintegrityindex.org) via Google Earth Engine.

## Despliegue en Render.com

### 1. Crear repositorio GitHub

```bash
cd eii-microservice
git init
git add .
git commit -m "Initial EII microservice"
gh repo create wildsquare-eii-service --public --push --source .
```

### 2. Crear servicio en Render

1. Ve a [render.com](https://render.com) → **New** → **Web Service**
2. Conecta el repositorio `wildsquare-eii-service`
3. Configuración:
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn main:app --host 0.0.0.0 --port $PORT`

### 3. Añadir variables de entorno en Render

En el dashboard de Render → **Environment**:

| Variable | Valor |
|----------|-------|
| `GEE_SERVICE_ACCOUNT_JSON` | Pegar el contenido completo del archivo JSON de credenciales |
| `GEE_PROJECT_ID` | `windy-access-488711-a6` |

### 4. Actualizar la URL en WildSquare

Una vez desplegado, Render te dará una URL como `https://wildsquare-eii.onrender.com`.
Añade esta URL como variable de entorno en el proyecto Next.js:

```
EII_SERVICE_URL=https://wildsquare-eii.onrender.com
```

## Endpoints

- `GET /health` — Health check
- `GET /eii?lat=39.5&lng=-6.0` — EII para un punto (buffer 3km)
- `GET /eii?lat=39.5&lng=-6.0&polygon=<GeoJSON>` — EII para un polígono
- `GET /eii/test` — Test con Extremadura, España

## Respuesta ejemplo

```json
{
  "eii": {
    "mean": 68.5,
    "min": 42.0,
    "max": 91.0,
    "quality": "Alta"
  },
  "components": {
    "functional_integrity": { "mean": 72.1, "label": "Integridad Funcional (NPP)" },
    "structural_integrity": { "mean": 65.3, "label": "Integridad Estructural" },
    "compositional_integrity": { "mean": 68.0, "label": "Integridad Composicional (BII)" }
  },
  "sources": [
    { "name": "Ecosystem Integrity Index (EII) v1", "authors": "Leutner et al. (2026)" }
  ],
  "resolution_m": 300,
  "cached": false
}
```
