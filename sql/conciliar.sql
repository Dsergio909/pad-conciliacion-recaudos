-- conciliar.sql: concilia los movimientos del día contra la cartera abierta (datos FICTICIOS).
-- Lo corren el flujo de PAD (Execute SQL statement) y herramientas/probar_sql.ps1, con la MISMA cadena.
-- Motor: Microsoft Access Database Engine (Jet/ACE) sobre archivos de texto, con trabajo\schema.ini.
-- Antes de ejecutar se quitan estos comentarios (Jet no los acepta): regex  --[^\r\n]*  por nada.
-- Marcadores que se reemplazan antes de ejecutar: {TOL_COP} y {TOL_USD_PCT} (de config.txt).
-- Tablas (las tres en la carpeta trabajo\):
--   movimientos.csv      filas aceptadas por Leer_y_validar (una por movimiento bancario)
--   trm.csv              TRM por rango de vigencia (de la API o del caché)
--   cartera_abierta.csv  copia de la cartera abierta
-- Reglas: docs/reglas.md. Todo lo que sale es texto, para que Write to CSV no dependa de la configuración regional.
-- ALIKE usa siempre los comodines ANSI-92 (% y [!...]), sin importar el modo del motor.
-- Un pago en USD sin TRM vigente (ningún registro con desde <= fecha <= hasta) se deja por fuera en los tres
-- lugares donde se leen movimientos: no sale, no suma a su factura y no vuelve DUPLICADO a otro con su id.
-- Esas filas las lista sql/sin_trm.sql y el flujo las rechaza con el motivo «sin_trm»; la corrida sigue.
SELECT
  x.banco,                                                   -- banco ficticio que mandó el extracto
  x.archivo,                                                 -- nombre del extracto
  CStr(x.linea) AS linea,                                    -- fila dentro del extracto (sin contar el encabezado)
  x.fecha_texto AS fecha,                                    -- fecha dd/mm/aaaa tal como la normalizó el flujo
  IIf(Left(x.id_transaccion, 1) IN ('=', '+', '-', '@', Chr(9), Chr(13))      -- id del banco; si empieza como
      AND NOT (x.id_transaccion ALIKE '[-+][0-9]%'                         -- una fórmula y no es un número
               AND NOT Mid(x.id_transaccion, 2) ALIKE '%[!0-9.,]%'),       -- con signo, sale con ' adelante
    '''' & x.id_transaccion, x.id_transaccion) AS id_transaccion,          -- (docs/reglas.md §5)
  IIf(IsNull(x.referencia), '', x.referencia) AS referencia, -- referencia ya normalizada (FAC-000000 o vacía)
  IIf(IsNull(x.descripcion), '',                             -- la misma regla del §5 para la descripción
    IIf(Left(x.descripcion, 1) IN ('=', '+', '-', '@', Chr(9), Chr(13))
        AND NOT (x.descripcion ALIKE '[-+][0-9]%' AND NOT Mid(x.descripcion, 2) ALIKE '%[!0-9.,]%'),
      '''' & x.descripcion, x.descripcion)) AS descripcion,
  IIf(x.estado IN ('EXACTA', 'PARCIAL', 'SOBREPAGO'), x.cliente, '') AS cliente, -- solo si cruzó con una factura
  x.moneda,                                                  -- COP o USD
  x.monto_texto AS monto_original,                           -- monto canónico «entero,dd» en su moneda
  IIf(x.moneda = 'USD', x.trm_texto, '') AS trm,             -- TRM usada (solo USD), con coma decimal
  IIf(x.moneda = 'USD', x.trm_origen, '') AS trm_origen,     -- «API» o «TRM de caché»
  CStr(x.monto_cop) AS monto_cop,                            -- monto en pesos, entero
  IIf(x.estado IN ('EXACTA', 'PARCIAL', 'SOBREPAGO'), CStr(x.saldo), '') AS saldo_factura,
  IIf(x.estado IN ('EXACTA', 'PARCIAL', 'SOBREPAGO'), CStr(x.pagado), '') AS pagado_factura,
  IIf(x.estado IN ('EXACTA', 'PARCIAL', 'SOBREPAGO'), CStr(x.pagado - x.saldo), '') AS diferencia,
  x.estado                                                   -- EXACTA, PARCIAL, SOBREPAGO, SIN_REFERENCIA o DUPLICADO
FROM (
  -- Paso 2: une cada movimiento con su factura y con lo pagado a esa factura, y decide el estado.
  SELECT
    b.*, c.cliente, c.saldo, p.pagado,
    IIf(b.previos > 0, 'DUPLICADO',                          -- el mismo (banco, id) ya salió antes: no suma
      IIf(IsNull(c.factura), 'SIN_REFERENCIA',               -- sin referencia o la factura no existe
        IIf(Abs(p.pagado - c.saldo) <= {TOL_COP} + p.pagado_usd * {TOL_USD_PCT} / 100, 'EXACTA',
          IIf(p.pagado < c.saldo, 'PARCIAL', 'SOBREPAGO')))) AS estado
  FROM (
    (
      -- Paso 1a: cada movimiento con su TRM vigente, su monto en pesos y cuántas veces salió antes.
      SELECT
        m.seq, m.banco, m.archivo, m.linea, m.fecha_texto, m.id_transaccion, m.referencia, m.descripcion,
        m.moneda, m.monto_texto,
        t.valor_texto AS trm_texto, t.origen AS trm_origen,
        Int(m.monto * IIf(m.moneda = 'USD', t.valor, 1) + 0.5) AS monto_cop, -- redondeo a peso: Int(x + 0,5)
        (SELECT Count(*) FROM [movimientos.csv] AS d              -- apariciones anteriores del mismo movimiento
          WHERE d.banco = m.banco AND d.id_transaccion = m.id_transaccion AND d.seq < m.seq
            AND (d.moneda <> 'USD' OR EXISTS (SELECT 1 FROM [trm.csv] AS td -- una fila sin_trm no cuenta
                  WHERE d.fecha >= td.desde AND d.fecha <= td.hasta))) AS previos
      FROM [movimientos.csv] AS m
      LEFT JOIN [trm.csv] AS t ON (m.fecha >= t.desde AND m.fecha <= t.hasta) -- TRM vigente: desde <= fecha <= hasta
      WHERE m.moneda <> 'USD' OR t.valor IS NOT NULL             -- sin TRM vigente: va a sin_trm.sql
    ) AS b
    LEFT JOIN [cartera_abierta.csv] AS c ON b.referencia = c.factura
  )
  LEFT JOIN (
    -- Paso 1b: total pagado por factura, sin duplicados; aparte lo que vino en USD (para la tolerancia).
    SELECT
      a.referencia,
      Sum(Int(a.monto * IIf(a.moneda = 'USD', ta.valor, 1) + 0.5)) AS pagado,
      Sum(IIf(a.moneda = 'USD', Int(a.monto * ta.valor + 0.5), 0)) AS pagado_usd
    FROM [movimientos.csv] AS a
    LEFT JOIN [trm.csv] AS ta ON (a.fecha >= ta.desde AND a.fecha <= ta.hasta)
    WHERE (SELECT Count(*) FROM [movimientos.csv] AS d2
            WHERE d2.banco = a.banco AND d2.id_transaccion = a.id_transaccion AND d2.seq < a.seq
              AND (d2.moneda <> 'USD' OR EXISTS (SELECT 1 FROM [trm.csv] AS td2
                    WHERE d2.fecha >= td2.desde AND d2.fecha <= td2.hasta))) = 0
      AND a.referencia IS NOT NULL
      AND (a.moneda <> 'USD' OR ta.valor IS NOT NULL)            -- un pago sin_trm no suma a su factura
    GROUP BY a.referencia
  ) AS p ON b.referencia = p.referencia
) AS x
ORDER BY x.seq
