# Sensibilidad: margen de un paso, escala y un corte de telemetría

Medido el 27 de diciembre de 2026, solo con ENTRENAMIENTO, según el [protocolo](sensibilidad-protocolo.md) y con los números que se fijaron antes de medir. **Ninguna de estas cifras sustituye a las principales.** Las filas `exact` coinciden con las ya publicadas.

## En resumen
- **Con SMED no cambia nada** al dar un paso de margen: ni avisos asociados, ni pérdidas, ni repeticiones evitadas, en las dos misiones y con las memorias A y F.
- **Con GlobalSTD, en Mission1, la regla exacta infravalora algo al detector:** hasta 3 averías más. La memoria pierde y evita lo mismo y ningún veredicto cambia.
- **La escala es estable salvo en cuatro canales de Mission1.**
- Una alarma de SMED estaba cortada con información posterior. Corregirla no cambia ninguna conclusión.

## A. Un paso de margen al asociar avisos

Mission1, GlobalSTD. En las demás combinaciones de misión y detector no cambia ninguna cifra ([tabla completa](sensibilidad-margen.csv)).

| Pausa y espera | Averías avisadas, regla exacta | Con margen de 30 s |
|---|---|---|
| 1 h y 1 h | 32/53 | 35/53 |
| 1 h y 6 h | 35/53 | 38/53 |
| 6 h y 1 h | 21/53 | 22/53 |
| 6 h y 6 h | 28/53 | 30/53 |

Se ganan `id_109`, `id_110` e `id_114`, según la combinación. No aparece ningún solape nuevo entre raros y averías, ni cambia ninguna decisión de la memoria.

**Fila del protocolo que se aplica:** en Mission1 con GlobalSTD, la segunda, «mejora el recall de base pero el veredicto no cambia». Con SMED y en Mission2, la primera, «conclusiones robustas». Se mantiene la regla exacta.

**Comprobación aparte.** Un cero tan exacto en SMED se contrastó con otro código, desde los archivos originales: 18 s y 30 s no añaden ninguna pareja entre alarma y evento. Con 10 minutos y con 1 hora sí aparecen algunas, así que la cuenta es capaz de verlas.

## B. Tapar también la muestra siguiente al calcular la escala

| Misión | Pares canal-ventana | Cambio mediano | Cambio máximo | Por encima del 5 % |
|---|---|---|---|---|
| Mission1 | 232 | < 0,001 % | 21,8 % | 11/232 (4,7 %) |
| Mission2 | 141 | < 0,001 % | 2,5 % | 0/141 |

Los 11 casos son de los canales 73, 74, 75 y 76. Su escala baja, porque una sola muestra anormal tras cada evento la inflaba ([lista](sensibilidad-escala.csv)).

**Fila del protocolo que se aplica:** la segunda, «efecto localizado», porque 4,7 % no llega al 10 % fijado. No se cambia nada ya medido. **Límite:** en esos cuatro canales, la memoria y GlobalSTD ven los cambios algo más pequeños de lo que son. No se ha medido si eso altera algún silencio.

## C. Una alarma de SMED cortada con información posterior

La [revisión independiente](../revisiones/medicion-neon.md) demostró que, ante un corte de telemetría de más de 1 hora, SMED terminaba la alarma en la última muestra. En ese momento nadie podía saber que había un corte. Lo correcto es mantenerla activa 1 hora más.

En los datos guardados le pasa a **1 de 525 tramos**: Mission1, del 1 al 2 de septiembre de 2005. Al alargarlo, dos avisos se juntan en uno cuando la pausa es de 1 hora. SMED, pausa de 1 h y espera de 6 h ([tabla](sensibilidad-corte.csv)):

| Memoria | Tramo | Avisos | Repeticiones evitadas | Averías perdidas | Sorteos iguales o mejores |
|---|---|---|---|---|---|
| A | Publicado | 135 | 5/25 | 2/48 | 25/2.000 |
| A | Corregido | 134 | 5/25 | 2/48 | 23/2.000 |
| F | Publicado | 135 | 11/25 | 4/48 | 0/2.000 |
| F | Corregido | 134 | 11/25 | 4/48 | 0/2.000 |

Aquí se alargó el tramo a mano. Al [volver a ejecutar SMED](tspulse.md) con el código corregido, que también cambia cómo aprende su umbral, salió exactamente la alarma que se había corregido a mano.

### Los demás fallos de esa revisión, en los datos de entrenamiento
- **Eventos cortados por el límite de fechas:** 0 en las dos misiones.
- **Valores vacíos:** 0 en los 58 canales de Mission1 y los 47 de Mission2 que se usan.
- **Instantes futuros en F por falta de historia:** no puede ocurrir. Cada ventana tiene al menos tres meses de historia y hacen falta unos siete días.
