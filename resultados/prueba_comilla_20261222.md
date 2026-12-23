# Prueba de la comilla sin cerrar, dentro de Power Automate (22-dic-2026)

- Corrida: `08865c02-cf80-42ef-b54d-6ec014e166c0`, de 19:29:57 a 19:30:15, Power Automate 11.2612.152.0
- Entrada: la del escenario `limpio`, con un solo cambio en `BANCO_DOS_FICTICIO_20261202.csv`:

```diff
-2026-12-02,2595400.00,COP,FAC-000259,D26-000101,Pago recibido,FICTICIO
+2026-12-02,2595400.00,COP,FAC-000259,D26-000101,"Pago recibido,FICTICIO
```

- `py -3.12 verificar.py --control-filas`:

```
CONTROL DE FILAS: 512 aceptadas, 512 conciliadas, 512 en el CSV de salida, comparadas una por una -> OK
```

- La línea en `conciliacion_20261204.csv`:

```
BANCO_DOS;BANCO_DOS_FICTICIO_20261202.csv;22;02/12/2026;D26-000101;FAC-000259;"""Pago recibido";Tornillería La Brocha Seca Zipaquirá (ficticia);COP;2595400,00;;;2595400;2595400;2595400;0;EXACTA
```

- Contra la corrida `limpio` del mismo día: en `conciliacion_20261204.csv` cambia solo esa línea. `rechazos`, `cuarentena` y `cuadre_trm` salen iguales. En el Excel (8.814 celdas con datos) cambian el id, el inicio, el fin y esa descripción.

Para repetirla: `lanzar.ps1 -Escenario limpio -SinLanzar`, agregar la comilla en ese archivo de `demo\entrada`, correr el flujo desde Power Automate y después `verificar.py --control-filas`.
