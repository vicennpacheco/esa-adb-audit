# Plan · Programa de la prueba final, ensayado con datos inventados

> **Plan histórico, ya ejecutado.** Se conserva para que se vea cómo se decidió. El estado actual está en el [README](../../../README.md).

**Preparar no es abrir.** El usuario autorizó el 29 de diciembre de 2026 preparar este programa y ensayarlo con datos inventados. Ejecutarlo sobre el test real necesita otra autorización expresa. Si decide no abrirlo, el programa se queda sin usar.

Ningún paso de este plan lee telemetría ni etiquetas reales, ni crea un protocolo congelado real.

## Qué falta hoy

Un ensayo con señales inventadas mostró que el candado anterior (`authorize_run`) reserva la prueba, pero ningún programa la usa. Se podía reservar y después medir con otros parámetros. SMED tampoco acepta fechas posteriores al corte. Las comprobaciones sueltas del juez y del candado van en otro PR, `fase9/juez-estricto`, que se fusiona antes.

## Qué se mide

Es la opción C de las [opciones para la prueba final](https://github.com/vicennpacheco/esa-adb-audit/pull/102).

| | Mission1 full | Mission2 full |
|---|---|---|
| Papel | **Comparación principal**, con veredicto | Descriptiva, sin veredicto. Solo hay 6 averías |
| Periodo que se puntúa | Desde 2007-01-01 | Desde 2001-10-01 |
| Se aprende con | Todo lo anterior al corte | Todo lo anterior al corte |

- Detector SMED y memoria A tal como se transfirió. Hueco 1 h, espera 6 h, máximo 24 h, ventana 9 h, referencia 7 días, umbral 0,5, con contraste, histórico y aprendizaje. Son los valores de `gap1h-wait6h-ref168h-t0.5-contrast` en `training.configurations()`. Un test comprueba que coinciden.
- Controles sobre los mismos avisos. Avisar siempre, enfriamientos de 1, 3 y 7 días, 2.000 sorteos con semilla 0 y clase perfecta. La clase perfecta se llama `oracle_class` en las tablas, porque usa información que nadie tiene.
- Una sola ventana por misión, desde el corte hasta el final de los datos. El detector no se vuelve a ajustar dentro. En entrenamiento hubo varias ventanas y se dice como diferencia.
- Criterio del [diseño, §6](../specs/2026-12-26-esa-adb-audit-design.md), sin cambios. Se publica cualquier resultado, también «no evaluable».

Lo que el diseño pedía y no se hace (GlobalSTD, Telemanom y TSPulse en el test, memoria vacía y congelada, clase con subclase) se lista en el protocolo como omitido y con su motivo. No se añade a la prueba.

## Un solo programa

`src/esa_audit/final_test.py`, con tres órdenes que comparten el mismo código.

| Orden | Qué hace | Qué no hace |
|---|---|---|
| `rehearse --out DIR` | Clona el repositorio en `DIR`, le quita el remoto, inventa las dos misiones y ejecuta allí `check` y `measure` | No acepta una ruta de datos. Se niega a trabajar dentro del repositorio |
| `check --protocol JSON --data DIR --commit SHA --out DIR` | Comprueba todo lo que puede fallar antes de gastar el intento | No reserva, no ejecuta detectores y no imprime nada de los eventos |
| `measure`, con lo mismo y `--authorized` | Repite las comprobaciones, reserva, ejecuta SMED, mide y publica | No acepta ningún parámetro científico por la línea de órdenes. `--correction` solo registra el motivo de repetir con un error corregido |

Todos los parámetros salen del JSON leído del commit. El programa construye con ellos `Config` y las políticas. No hay valores alternativos en el código.

### El JSON congelado

Lo lee `parse_frozen`. Además de los parámetros de la memoria, lleva el inicio del histórico y final exclusivo por misión, la huella SHA-256 de cada archivo de entrada, el hueco de SMED, los enfriamientos y el indicador `invented`. Si el JSON no es inventado, `parse_frozen` solo acepta los valores elegidos en entrenamiento (`CHOSEN`) y el histórico desde 2000-01-01. En este PR solo se generan JSON inventados.

### Antes de reservar

1. `HEAD` es el commit aprobado que se pasa en `--commit`, está en `origin/main` y no hay cambios sin guardar ni archivos sueltos. La salida va fuera del repositorio. Un protocolo inventado solo se acepta en un clon sin remotos.
2. Las huellas, los canales y la misión coinciden con el JSON.
3. El periodo que se puntúa empieza siempre en `TEST_START`. El JSON no puede cambiarlo.
4. Ningún evento cruza el corte. Si alguno lo cruza, parar y decirlo sin dar su ID. La regla para tratarlo se decide antes de congelar.
5. El final del periodo es la medianoche siguiente al último dato, sea una medida o una etiqueta. **Solo vale uno.** Si se pudiera elegir, un final u otro dejaría eventos fuera o cambiaría las últimas decisiones, y con ellas el veredicto. Un aviso que se decidiría después del final no cuenta, igual que en entrenamiento.
   El número de averías y raros del test coincide con el del JSON, que se copia del [diseño, §3](../specs/2026-12-26-esa-adb-audit-design.md): 55 y 36 en Mission1, 6 y 356 en Mission2. También coincide el de raros que pueden ser una repetición, es decir, de clase ya vista y sin una avería a la vez: 28 y 348, copiados de `test_real_esa_labels_counts`, que es anterior a este programa. Así se nota si faltan eventos de antes del corte. No hay fechas vacías ni eventos que acaben antes de empezar.
6. Cada canal está ordenado, no tiene valores vacíos o infinitos y tiene al menos 851 medidas a cada lado del corte. Antes del corte queda al menos una ventana sin anotaciones, porque de ellas aprende SMED su umbral. Sin eso, SMED se pararía a medias. Si falla un canal real, la regla se decide antes de congelar.
7. Se puede escribir en la salida, hay espacio y el entorno de SMED arranca.

Para los puntos 5 y 6, `check` **lee las medidas y las etiquetas del test**. No ejecuta detectores, no calcula resultados y no enseña ningún evento. Por eso tampoco se lanza con el protocolo real sin permiso del usuario.

### La reserva

**Hay una por estudio, no una por misión ni por detector.** Se reserva después de comprobar y antes de ejecutar SMED, en el directorio común de Git. Estados `started`, `measured` y `published`.

- Un corte entre `started` y `measured` permite continuar solo con el mismo commit, el mismo JSON y las mismas entradas. Cada intento queda apuntado. Las salidas de SMED con huella correcta se reutilizan y ningún archivo parcial se borra.
- Con `measured`, solo se puede terminar de publicar. No se vuelve a calcular.
- Con `published`, se niega. Corregir un error exige commit y salida nuevos, un motivo escrito y conservar el primer resultado. El JSON puede ser el mismo si el error estaba en el código.

El candado evita errores y repeticiones sin registrar. No impide que alguien con acceso a los datos haga trampas. Se escribe así en la documentación.

### SMED

`tools/smed/run_smed.py` sigue rechazando el test por defecto. Solo lo acepta con `--claim RUTA`. Entonces comprueba que la reserva existe en el Git común, que está en `started`, que su commit es `HEAD` y que misión, fechas y canales son los reservados. El rechazo actual conserva sus pruebas.

### Salida

La carpeta aparece completa o no aparece. Contiene resumen con numeradores y denominadores, decisiones, parejas aviso–evento, veredicto de Mission1, tabla descriptiva de Mission2, ID de averías perdidas, retrasos frente a no usar memoria, versiones, huellas, commit, tiempo y memoria usada. Si los datos son inventados, lo dicen todas las tablas, el veredicto y `run.json`. Los raros nuevos y los solapados salen de `matches.csv`.

## Pruebas

- Resultado conocido. Unas señales inventadas cuyo recuento se calcula a mano, una misión que cumple, otra que no y otra no evaluable.
- El futuro no cambia el pasado. Cambiar señales o etiquetas posteriores deja igual cada decisión anterior.
- Nada de lo aprendido usa datos desde el corte. Afecta a escalas, umbral de SMED y ejemplos.
- Rechazos. Otro umbral en el JSON sin guardar, otro commit, un byte distinto en cada tipo de entrada, un canal de más o de menos, carpetas de misión cambiadas, evento sobre el corte, segunda ejecución y ejecución desde otro worktree.
- Cortes. Matar el proceso después de reservar, durante SMED, antes de publicar y a mitad de la publicación. Comprobar qué se puede continuar.
- Errores puestos a propósito en una copia para ver si las pruebas los detectan.
- El ensayo completo, con el SMED real, tarda menos de 2 minutos y se ejecuta en la CI, en el trabajo `smed`.

## Límites

- No se modifican `evaluation.py`, `replay.py`, `episodes.py`, `manifest.py`, particiones, dependencias ni resultados publicados.
- No se llama a `open_claim` ni a `measure` en el repositorio real ni en uno de sus worktrees. Solo en repositorios temporales creados con `git init`.
- Reutilizar `prepare`, `judge`, `perfect_class` y lo que ya existe. Si una función exige `test_start`, se pasa el final autorizado desde un único sitio y se explica.
- Código que el usuario pueda explicar. Objetivo de 400 líneas o menos para el programa. Si hacen falta más, parar y explicar por qué.

## Lo que enseñó el ensayo

- **SMED no puede avisar al principio.** Necesita 850 medidas antes de su primer aviso. En el primer ensayo se le escapó un evento inventado que caía ahí, en las dos misiones. En el test real pasará lo mismo con lo que ocurra justo después del corte. Hay que escribirlo en el protocolo antes de abrir.
- **Una memoria que lo callara todo rompía el programa** después de reservar, al calcular los retrasos. Lo encontró la prueba de la misión que no cumple. Está corregido y también se prueba un detector sin ningún aviso.
- **La fecha final podía estar mal sin que nadie lo notara.** Lo vio una revisión de otro Opus. Con el final adelantado se publicaban 5 averías en vez de 12. Ahora `check` lo rechaza.
- **Si se mata el programa, SMED puede seguir abierto.** Hay que cerrarlo antes de continuar.
- **Si las alarmas de SMED no cuadran con su nota,** por ejemplo tras un corte de luz, el programa se para siempre en el mismo sitio. Es a propósito. Se apuntan el fallo y las huellas, se mueven los dos archivos `smed-…` fuera de la carpeta `.partial` sin borrarlos y se repite la misma orden.
- **La última ventana de SMED no se evalúa.** El código original necesita una medida más para mirarla. El valor de una ventana no depende de esa medida, así que no es información del futuro. En entrenamiento pasaba igual.
- **Un evento que empieza justo en el corte** se puntúa como test, aunque `manifest.py` lo marque como entrenamiento. Es como se contó cada ventana de entrenamiento.
- **Las alarmas se comparan con las que se puntuaron.** Una segunda revisión de Astra cambió un archivo de SMED después de puntuarlo y el programa lo publicaba con una huella que cuadraba. Ahora guarda la huella de lo que leyó y la exige al terminar.
- **Un archivo suelto en el repositorio** paraba SMED después de reservar. Ahora lo encuentra `check`, que no gasta el intento.

Con los eventos inventados a partir del día 4, el resultado es el que se inventó: 12/12 repeticiones evitadas y 0/12 averías perdidas en Mission1, y 10/10 y 0/6 en Mission2. **Son datos inventados y fáciles. No dicen nada de cómo saldrá el test real,** solo que el programa cuenta bien.

## Decisiones que quedan para el usuario antes de abrir

1. Si se abre.
2. Si acepta las omisiones frente al diseño.
3. Qué se hace si un evento cruza el corte.
4. En qué equipo se ejecuta.

## Orden

1. Fusionar `fase9/juez-estricto`.
2. Claude programa y ensaya. Astra revisa, porque esta parte la revisa otro proveedor.
3. Se fusiona el programa sin protocolo real.
4. Solo con autorización expresa, otro PR congela el JSON real. Después se mide una vez.
