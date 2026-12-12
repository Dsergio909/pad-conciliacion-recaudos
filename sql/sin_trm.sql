-- sin_trm.sql: pagos en USD cuya fecha no cubre ningún registro de la TRM (datos FICTICIOS).
-- Lo corren el flujo de PAD (Execute SQL statement, después de conciliar.sql) y herramientas/probar_sql.ps1,
-- con la MISMA conexión. Cada fila que sale se anexa a trabajo\rechazos.csv con el motivo «sin_trm».
-- conciliar.sql deja por fuera exactamente estas filas: se rechaza solo esa fila y la corrida sigue.
-- Antes de ejecutar se quitan estos comentarios (Jet no los acepta): regex  --[^\r\n]*  por nada.
-- La fila ya pasó la validación de Leer_y_validar: va con sus valores normalizados (docs/reglas.md §3).
-- Las columnas son las de trabajo\rechazos.csv, en el mismo orden.
SELECT
  m.banco,                                                   -- banco ficticio que mandó el extracto
  m.archivo,                                                 -- nombre del extracto
  CStr(m.linea) AS linea,                                    -- fila dentro del extracto (sin contar el encabezado)
  m.fecha_texto AS fecha,                                    -- fecha dd/mm/aaaa
  m.monto_texto AS monto,                                    -- monto canónico «entero,dd» en dólares
  m.moneda,                                                  -- siempre USD
  IIf(IsNull(m.referencia), '', m.referencia) AS referencia, -- referencia ya normalizada (FAC-000000 o vacía)
  'sin_trm' AS motivo
FROM [movimientos.csv] AS m
WHERE m.moneda = 'USD'
  AND NOT EXISTS (SELECT 1 FROM [trm.csv] AS t                -- ningún registro con desde <= fecha <= hasta
                  WHERE m.fecha >= t.desde AND m.fecha <= t.hasta)
ORDER BY m.seq
