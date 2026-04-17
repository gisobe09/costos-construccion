# Datos del proyecto

Los archivos de datos **no están incluidos en el repositorio** por confidencialidad.

## Archivos necesarios

Coloca los siguientes archivos en esta carpeta antes de ejecutar los notebooks:

| Archivo | Descripción | Filas | Columnas |
|:---|:---|:---|:---|
| `historico_equipos.csv` | Dataset principal | 3,530 | Date, Price_X, Price_Y, Price_Z, Price_Equipo1, Price_Equipo2 |
| `X.csv` | Serie extendida X (opcional) | ~9,000 | Date, Price |
| `Y.csv` | Serie extendida Y (opcional) | ~4,300 | Date, Price (separador `;`, decimales con `,`) |
| `Z.csv` | Serie extendida Z (opcional) | ~3,400 | Price, Date (columnas invertidas) |

## Formato esperado

`historico_equipos.csv`:
```csv
Date,Price_X,Price_Y,Price_Z,Price_Equipo1,Price_Equipo2
2010-01-04,83.76,433.4,1121.5,350.68,546.57
...
```

## Nota

Los notebooks buscan los datos con `RUTA = "./"`. Ajustar la ruta si los datos están en otra ubicación, o copiar a la misma carpeta donde están los notebooks.
