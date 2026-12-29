# Preguntas difíciles de entrevista

Para contar el proyecto con sinceridad, también lo que no salió. La base está en la [guía de estudio](guia-de-estudio.md); aquí solo van las preguntas incómodas y cinco trozos de código.

- **Todas las cifras de resultados son de entrenamiento.** La prueba final no se ha ejecutado con ninguna memoria.
- Los números de línea son los del commit `345ea7d` (29 de diciembre de 2026).
- Donde pone **[Vicente: completar]** falta tu voz. No lo digas hasta haberlo escrito tú.

| Palabra | Qué significa aquí |
|---|---|
| **Avería** | Un fallo real, según las etiquetas de la ESA. |
| **Raro** | Algo poco común pero normal, como una maniobra. |
| **Repetición** | Un aviso sobre un tipo de raro que ya se había visto antes. |
| **SMED, GlobalSTD** | Los dos detectores que dan los avisos. Son métodos ya publicados: la memoria va detrás. |
| **Memoria A** | Compara todos los sensores. |
| **Memoria F** | Compara solo los sensores que se salen de lo normal. |
| **TSPulse** | Un modelo de IBM ya entrenado que resume la forma de una señal. |

Salvo que se diga otra cosa, los resultados son con SMED, uniendo avisos separados por 1 h o menos y decidiendo 6 h después.

---

## 1. El proyecto contado

### En 30 segundos

> Los detectores de satélites repiten avisos de cosas raras que son normales. Probamos una memoria que aprende de las respuestas del operador y calla los avisos parecidos. El peligro es que calle una avería, así que medimos las dos cosas. No funcionó como queríamos: en un satélite evitó 5 de 25 repeticiones y perdió 2 averías de 48. Pedíamos evitar la mitad y perder una como mucho. Lo que queda es una medición que se puede comprobar y una herramienta para revisar avisos. El código lo escribieron agentes de IA.

### En 2 minutos

> La ESA publicó telemetría real de satélites con las averías marcadas. Sus operadores piden que un detector avise la primera vez que ve algo raro pero normal, y que luego no lo repita. Su prueba pública no mide eso.
>
> Probamos una memoria que va detrás del detector. Si un aviso nuevo se parece a un caso que el operador marcó como normal, lo aparta. Si se parece más a una avería conocida, lo enseña. Nada se borra: lo apartado se puede revisar.
>
> Antes de medir escribimos el listón: evitar al menos la mitad de las repeticiones, perder como mucho una avería y hacerlo mejor que callar avisos al azar.
>
> No lo cumplió. En el primer satélite evitó 5 de 25 repeticiones y perdió 2 averías de 48. Una segunda versión evitó 11 de 25, pero perdió 4 de 48. En el segundo satélite, la primera memoria evitó solo 2 de 183. También probamos un modelo ya entrenado, TSPulse, para enseñar casos parecidos sin callar nada. Acertó 109 de 160, menos que enseñar los tres casos normales más recientes, que acertó 117.
>
> ¿Qué valor tiene? Tres cosas. Sabemos que estas versiones no llegan, con números que otro programa ha repetido. Sabemos que una regla sencilla puede igualar a un modelo, y por eso hay que compararlos. Y queda una herramienta que enseña los avisos y guarda las respuestas.
>
> También tiene límites. Son datos de entrenamiento, hay pocas averías y el operador es simulado. No demuestra que una memoria no pueda funcionar: demuestra que estas, medidas así, no cumplen.

**De dónde salen:** [Mission1](../resultados/entrenamiento.md), [segunda versión](../resultados/descriptor-v2.md), [Mission2](../resultados/mission2.md) y [TSPulse](../resultados/tspulse-mission2.md).

**Una frase tuya para cerrar** (qué te llevas del proyecto):
> He aprendido que de un proyecto complejo no siempre salen resultados positivos.

---

## 2. Dieciséis preguntas difíciles

### El resultado

#### 1. ¿Por qué no funcionó?

> Sabemos dónde falla, pero no hemos demostrado la causa. En Mission1, la memoria A calló dos averías porque se parecían a raros de otro tipo. Si se le permite callar más, evita más repeticiones, pero pierde más averías. En Mission2 pasó lo contrario: casi no calló nada. Allí una memoria ideal, que conociera el tipo real, habría evitado 173 de 183 sin perder ninguna. Había margen, y nuestra forma de comparar señales no lo aprovechó.

**La prueba**

| Memoria A | Repeticiones evitadas | Averías perdidas |
|---|---:|---:|
| Mission1, límite de parecido 0,5 (la elegida) | 5/25 | 2/48 |
| Mission1, límite 1 (más permisivo) | 13/25 | 9/48 |
| Mission2, límite 0,5 | 2/183 | 0/13 |
| Ideal que conoce el tipo, Mission1 | 25/25 | 12/48 |
| Ideal que conoce el tipo, Mission2 | 173/183 | 0/13 |

[Límites de parecido](../resultados/entrenamiento-configuraciones.csv) · [resumen de Mission1](../resultados/entrenamiento-resumen.csv) · [resumen de Mission2](../resultados/mission2-resumen.csv)

**Repregunta: ¿y cuál crees que es la causa?**
> Tuvimos una hipótesis: que un evento pequeño se diluye entre 58 sensores. La probamos y no quedó confirmada como explicación general. Prefiero decir que sigue abierta. ([Comprobación](../resultados/descriptor-v2.md))

#### 2. Si ya está todo hecho, ¿por qué no abrís la prueba final?

> Porque solo se puede usar una vez y ninguna memoria cumplió en entrenamiento. Si miro la prueba y luego cambio algo, ya no es una prueba. Además falta trabajo: las reglas finales no están congeladas. El programa que la haría ya está escrito y solo se ha ensayado con datos inventados. Abrirla necesita una autorización aparte.

**La prueba:** [reglas del diseño, sección 7](../superpowers/specs/2026-12-26-esa-adb-audit-design.md), [estado del candado en el README](../../README.md) y [el candado](../../src/esa_audit/protocol.py).

**Repregunta: entonces, ¿nadie ha mirado nada de la prueba?**
> No del todo, y lo decimos. Se conocían cuántos eventos hay y de qué tipo. Y repetimos una cifra oficial de la ESA, que se calcula en ese periodo: 7 de 29 averías, igual que la publicada. De esa solo miramos el total. Ninguna memoria se ha ejecutado ahí.

**Tu postura: ¿la abrirías, y por qué?** **[Vicente: completar]**

#### 3. ¿Cómo sabes que la memoria no mira el futuro?

> Cada decisión usa solo la señal hasta ese instante. La respuesta del operador llega cuando termina el evento, nunca antes. Y hay pruebas que cambian todo lo posterior a un momento y comprueban que las decisiones anteriores no se mueven.

**La prueba:** [corte de la señal](../../src/esa_audit/descriptors.py#L28-L33), [entrega de respuestas](../../src/esa_audit/replay.py#L178-L181), [250 casos inventados al azar](../../tests/test_replay.py#L395) y [40 casos de principio a fin](../../tests/test_revision_memoria.py#L333).

**Repregunta: ¿se os coló alguna vez?**
> Sí, más de una. La cuento en la pregunta 11. Las revisiones encontraron varias y se corrigieron. Las pruebas no garantizan que no quede ninguna.

#### 4. ¿Qué pasa si las etiquetas están mal?

> Depende de cuáles. Si se equivoca el operador, lo hemos simulado: con un 10 % de respuestas falsas, A pasa de 2 a 3 averías perdidas en el caso típico y llega a 6 en el peor. Si se equivoca la etiqueta de la ESA, no lo podemos ver: es nuestra verdad. Una avería mal marcada como normal enseñaría a callar, y nuestra cuenta no la daría por perdida.

**La prueba:** averías perdidas de 48, valor central y peor de 20 sorteos, en Mission1.

| Respuestas falsas | A | F |
|---|---:|---:|
| 0 % | 2 | 4 |
| 5 % | 2 (peor: 6) | 5 (peor: 11) |
| 10 % | 3 (peor: 6) | 6,5 (peor: 15) |

[Informe de A](../resultados/entrenamiento.md) · [informe de F](../resultados/descriptor-v2.md) · [cómo se simula](../../src/esa_audit/robustness.py#L16-L29). Estas filas están en los informes, no en un CSV.

**Repregunta: ¿habéis encontrado algún problema en los datos de la ESA?**
> Una diferencia de recuento. En la prueba de Mission2 contamos 6 averías y el artículo dice 9. Intercambiar el día y el mes en las fechas reproduce sus 16 cifras. Es una explicación muy probable, pero los autores no la han confirmado. ([Análisis](../investigacion/mission2-recuentos.md))

#### 5. ¿Por qué comparar con el calendario, con una pausa fija y con el azar?

> Porque un número solo no dice si la memoria aporta algo. El azar responde: ¿saldría igual callando los mismos avisos sin pensar? La pausa fija calla un tiempo tras cada aviso, sin mirar la señal. El calendario enseña los tres casos normales más recientes. Si algo tan simple empata, el modelo no está justificado.

**La prueba**

| Comparación | Resultado |
|---|---|
| A frente al azar, Mission1 | 25/2.000 sorteos la igualan: gana al azar |
| A frente al azar, Mission2 | 1.271/2.000 la igualan: **no** gana al azar |
| Pausa de 1 día, Mission1 | evita 2/25 y pierde 0/48 |
| Pausa de 1 día, Mission2 | evita 36/183 y pierde 3/13 |
| TSPulse frente al calendario, Mission2 | 109/160 frente a 117/160 |

[Mission1](../resultados/entrenamiento-resumen.csv) · [Mission2](../resultados/mission2-resumen.csv) · [TSPulse](../resultados/tspulse-mission2-resumen.csv)

**Repregunta: entonces, ¿por qué no usáis el calendario?**
> Porque junto a una avería también enseña siempre casos normales: 13 de 13. Es justo el consejo peligroso. Sirve para comparar, no para usarlo.

#### 6. ¿Cuántas configuraciones probasteis? ¿No es buscar hasta que salga?

> En Mission1 probamos 128: 64 con la memoria A y 64 con la F. Repetimos las mismas 128 en Mission2. Es un riesgo real, porque cuantas más pruebas haces, más fácil es que una salga bien por suerte. Por eso fijamos antes una comparación principal en cada ronda. Pasaron el listón 3 de 48 comparaciones, ninguna principal, y no las presentamos como éxito.

**La prueba**
- 64 en [A](../resultados/entrenamiento-configuraciones.csv), 64 en [F](../resultados/descriptor-v2-configuraciones.csv) y 128 en [Mission2](../resultados/mission2-configuraciones.csv).
- Las 48 comparaciones son 16 de Mission1 y 32 de Mission2. De ellas, 16/48 no se podían juzgar por tener menos de 10 averías avisadas.
- Las 3 que pasan usan F con GlobalSTD y unen avisos separados por 6 h o menos. Ese detector solo avisa de 21/53, 28/53 y 12/23 averías.
- Después hubo más intentos: [pesos aprendidos](../resultados/pesos.md), [TSPulse](../resultados/tspulse.md), [enseñar casos](../resultados/precedentes.md) y [TSPulse en Mission2](../resultados/tspulse-mission2.md).

**Repregunta: ¿el control al azar no arregla eso?**
> No. Dice si una memoria concreta gana a la suerte, pero no corrige haber elegido entre muchas. Además, elegimos y medimos con los mismos datos, así que las cifras son optimistas. Dejando un periodo fuera al elegir, A baja de 5/25 a 2/25 repeticiones evitadas y pierde 1/48. ([Informe](../resultados/entrenamiento.md))

#### 7. ¿Qué se puede afirmar con 48 averías? ¿Y con 13?

> Con 48 puedo decir que A no cumplió en esos datos: perdió 2 y admitíamos 1. No puedo dar una tasa precisa. Con 13, perder cero no demuestra seguridad: la pérdida real podría llegar al 20,6 %. Y las averías llegan en grupos, así que en realidad hay menos información de la que parece.

**La prueba**

| Averías perdidas | Podría perder hasta (95 %) |
|---|---:|
| 0/13, A en Mission2 | 20,6 % |
| 2/48, A en Mission1 | 12,5 % |

El 20,6 % está [publicado](../resultados/mission2.md). El 12,5 % se calculó para este documento con la misma fórmula, sin medir nada nuevo. Las dos suponen casos independientes, y además la A de Mission1 se eligió con esos mismos datos. Juntando averías de la misma clase que empiezan a 7 días o menos de la anterior, las 48 quedan en 42 grupos y las 13 en 8 ([rachas](../resultados/operador-rachas.csv)).

**Repregunta: ¿de dónde sale el 20,6 %?**
> Busco la tasa más alta que aún haría creíble ver cero pérdidas en 13. Es 1 menos la raíz decimotercera de 0,05. Si la tasa real fuera esa, ver cero pérdidas pasaría 5 veces de cada 100.

#### 8. ¿Qué pasó con TSPulse en el segundo satélite?

> No cumplió ninguna de las dos condiciones. Enseñaba los tres casos más parecidos. Tenía que acertar en 133 de 160 raros y acertó 109; el calendario acertó 117. Lo más grave son las averías: en 11 de 13 enseñó solo casos normales, y el máximo era 1. Un operador podría haberse confiado.

**La prueba**

| Condición | Hacía falta | Salió | ¿Cumple? |
|---|---:|---:|---|
| Raros con un caso útil | al menos 133/160 | 109/160 | No |
| Averías con solo casos normales | como mucho 1/13 | 11/13 | No |

[Condiciones](../resultados/tspulse-mission2-criterios.csv) · [resumen](../resultados/tspulse-mission2-resumen.csv) · [protocolo](../resultados/tspulse-mission2-protocolo.md)

**Repregunta: ¿entonces TSPulse no sirve?**
> No digo eso. Gana al azar, que daría unos 80 de 160, y en un tipo de evento acierta 21 de 27 frente a 8 de 27 del calendario. Pero lo usamos sin adaptarlo, solo para buscar parecidos, y así no basta. ([Por tipo](../resultados/tspulse-mission2-grupos.csv))

### La confianza en los números

#### 9. ¿Cómo sé que las cifras no son un fallo de vuestro programa?

> Hay un segundo programa que no usa el código del proyecto. Parte de las etiquetas, la telemetría y los avisos ya guardados, y llega a los mismos números, con los mismos nombres de averías perdidas. No es una prueba total: al principio no coincidía y hubo que consultar el código para entender por qué.

**La prueba:** el [recuento independiente](../resultados/recuento-principal.md) y su [programa](../resultados/recuento-principal.py).

| Memoria | Evitadas | Perdidas |
|---|---:|---:|
| A, Mission1 | 5/25 | 2/48 |
| F, Mission1 | 11/25 | 4/48 |
| A, Mission2 | 2/183 | 0/13 |
| F elegida en Mission2 | 54/183 | 0/13 |

**Lo que no comprueba**
- Los detectores: parte de sus avisos ya corregidos.
- Cómo se eligieron los parámetros.
- Los 2.000 sorteos al azar.
- La versión antigua, anterior a corregir una alarma. Por eso cuenta 134 avisos y no 135.
- F elegida en Mission2, aviso por aviso. Se comprobó por periodo y por tipo.
- Que las etiquetas sean correctas ni que el resultado valga fuera del entrenamiento.

**Repregunta: ¿por qué no coincidía al principio?**
> Por dos motivos. En Mission1, su primera lectura de las reglas descartaba un ejemplo que sí contaba: daba 7/25 y 1/48 con A. Las reglas no lo dejaban claro. En Mission2 fue un error suyo: guardaba ejemplos sin datos suficientes. No se cambió ningún límite ni etiqueta.

#### 10. ¿Qué hiciste tú y qué hizo la IA?

> Los agentes de IA escribieron el código, las pruebas y los informes. Un modelo coordinaba el trabajo y modelos de otras empresas revisaban las partes delicadas. Yo elegí el enfoque entre tres opciones, aprobé el diseño y autoricé los cambios en las partes protegidas. No escribí el código a mano.

**Lo que consta en el repositorio como decisión tuya**

| Decisión | Dónde |
|---|---|
| Construir la memoria, y no solo auditar o entrenar una red | [Decisión 1](../decisiones/0001-memoria-del-operador.md) |
| Usar un modelo ya entrenado (TSPulse en concreto lo eligió Claude) | [Decisión 2](../decisiones/0002-tspulse.md) |
| Aprobar el diseño y pedir que acabara en algo utilizable | [Diseño](../superpowers/specs/2026-12-26-esa-adb-audit-design.md) |
| Cuatro reglas para la búsqueda final, como probar cinco variantes nuevas como máximo | [Decisiones del usuario](../superpowers/specs/2026-12-27-parecido-aprendido.md#decisiones-del-usuario) |
| Permitir tres arreglos en código protegido | [Revisión de la memoria](../revisiones/memoria-neon.md) |
| Autorizar la última prueba de TSPulse | [Protocolo](../resultados/tspulse-mission2-protocolo.md) |

El reparto del trabajo está en [AGENTS.md](../../AGENTS.md). Ahí pone que **Claude dirige, integra y revisa**. No digas que coordinaste cada paso si no fue así.

**Repregunta: todos los commits llevan tu nombre. ¿Por qué?**
> Porque los agentes trabajaban con mi cuenta. El nombre del commit no dice quién escribió cada línea, y prefiero aclararlo yo.

**Una decisión tuya contada con detalle, y qué partes has estudiado de verdad:**
> La idea de la memoria es mía. También decidí probar un modelo preentrenado de Hugging Face en mi ordenador.

Falta contar por qué lo decidiste y qué partes has estudiado: **[Vicente: completar]**

#### 11. Cuéntame un error real que encontrasteis

> Una alarma sabía algo del futuro. Si la telemetría se cortaba más de una hora, el programa terminaba la alarma en el último dato. Pero en ese momento nadie podía saber que venía un corte. Lo encontró una revisión hecha por otro modelo. Se corrigió, se añadió una prueba y se volvió a medir: afectaba a 1 de 525 tramos y no cambió ninguna conclusión. Publicamos los dos resultados.

**La prueba:** [hallazgo](../revisiones/medicion-neon.md), [antes y después](../resultados/sensibilidad-corte.csv) e [informe, apartado C](../resultados/sensibilidad.md).

| Memoria A, Mission1 | Antes | Después |
|---|---:|---:|
| Avisos | 135 | 134 |
| Repeticiones evitadas | 5/25 | 5/25 |
| Averías perdidas | 2/48 | 2/48 |
| Sorteos iguales o mejores | 25/2.000 | 23/2.000 |

**Repregunta: ¿y un error de razonamiento, no de código?**
> También. El primer informe decía que dos sensores, el 64 y el 65, tapaban a los demás y por eso se perdían averías. Era falso: al quitarlos, cuatro de las cinco distancias casi no cambiaban. Se había contado una explicación sin comprobarla. La corrección está escrita en el propio [informe](../resultados/entrenamiento.md).

#### 12. Si el código lo escribió una IA, ¿cómo sabes que está bien?

> No me fío de que parezca correcto. Hay pruebas automáticas, revisión por modelos de otras empresas y una cifra oficial repetida. También metimos errores a propósito para ver si las pruebas los cazaban. En las partes centrales cazaron 23 de 25. En los programas de las cifras publicadas, solo 36 de 55. Añadimos pruebas para los huecos importantes. Eso reduce el riesgo, no lo elimina.

**La prueba**
- [PR 111](https://github.com/vicennpacheco/esa-adb-audit/pull/111): 23/25 detectados, y pruebas nuevas para los 2 restantes.
- [PR 119](https://github.com/vicennpacheco/esa-adb-audit/pull/119): 36/55 detectados, 17/55 cubiertos después y 2/55 sin prueba, con el motivo escrito.
- [Réplica oficial](../../README.md): 7/29 averías, igual que la publicada.

**Repregunta: ¿y si las dos IA cometen el mismo fallo?**
> Puede pasar. Por eso pesa más lo que viene de fuera, como la cifra oficial. Aun así, esa cifra comprueba la preparación de datos y un detector, no la memoria.

### Las decisiones

#### 13. ¿De dónde sale el listón de «la mitad» y «una avería»?

> Lo propuso el modelo que coordinaba y se aprobó con el diseño, antes de medir. No salió de un operador real ni de calcular costes. Eso es una debilidad: es un punto de partida razonable, no una verdad. Lo que sí tiene valor es que no lo movimos al ver los resultados.

**La prueba:** [diseño, sección 6](../superpowers/specs/2026-12-26-esa-adb-audit-design.md), marcado como propuesta. En el código son [cinco constantes](../../src/esa_audit/verdict.py#L19-L23).

**Repregunta: ¿con otro listón habría pasado?**
> Con uno más blando, claro. Por eso damos los dos números y no solo «no cumple». En Mission1, A evita 2,5 repeticiones por cada avería perdida. Quien opere el satélite tendría que decir si le compensa. ([Tabla](../resultados/operador-punto-equilibrio.csv))

#### 14. ¿Por qué buscar el caso más parecido y no entrenar una red?

> Por dos razones. Hay pocos ejemplos: solo 53 averías en los periodos donde medimos Mission1, y una red podría aprendérselos de memoria. Y con el caso más parecido puedo enseñar por qué se calló un aviso. El precio es que todo depende de cómo resumas la señal. Usamos tres números por sensor, y ahí se pierde información.

**La prueba:** [opciones descartadas](../decisiones/0001-memoria-del-operador.md), [los tres números](../../src/esa_audit/descriptors.py#L35-L47) y [la búsqueda](../../src/esa_audit/memory.py#L102-L121).

**Repregunta: ¿probasteis a aprender algo?**
> Sí, solo tres pesos: cuánto cuenta cada uno de los tres números. Reconocía los mismos 7 de 24 raros y confundía una avería menos, 12 de 48 en vez de 13. Esa mejora desaparecía al quitar un periodo, así que se descartó. ([Informe](../resultados/pesos.md))

#### 15. ¿Lo pondrías en una sala de control?

> No. La memoria no cumple y nunca la ha usado un operador real. El operador del estudio es simulado: contesta casi siempre bien y no responde a los avisos sin etiqueta. Además, el aviso llega tarde: en Mission1, 6,5 horas después de empezar la avería en el caso central, y 6 de ellas son nuestra propia espera. Lo que hay es una herramienta de investigación.

**La prueba**
- Retraso: [latencia.csv](../resultados/latencia.csv). En 30/48 averías, la primera decisión llegó cuando ya había terminado.
- Efecto en el día a día: A baja de 0,40 a 0,35 avisos por semana en Mission1 y de 3,78 a 3,59 en Mission2 ([volumen](../resultados/operador-volumen.csv)).
- Avisos sin etiqueta con SMED: 16/135 en Mission1 y 70/296 en Mission2. No sabemos qué son.

**Repregunta: ¿qué haría falta para usarlo?**
> Primero, un método que cumpla. Después, probarlo con datos que no hayamos visto y con operadores reales que digan cuánto les cuesta un aviso repetido y cuánto una avería perdida.

#### 16. ¿Qué harías distinto?

Elige una o dos que de verdad pienses. Las tres primeras salen de problemas anotados en el repositorio.

- **Usar la misma regla para elegir y para juzgar.** Al elegir se admitía perder hasta un 10 % de las averías; al juzgar, solo una. Con F se eligió un límite que perdía 4/48 cuando otro perdía 0/48. Ojo: ese otro tampoco cumplía, porque evitaba 7/25. ([Lección anotada](../resultados/descriptor-v2.md))
- **Calcular antes las reglas tontas.** El calendario no necesita telemetría ni modelo. En Mission2 sus cifras se sabían antes de medir TSPulse. Compararlo desde la primera ronda habría dado una referencia más exigente.
- **Mirar antes cuántas averías hay.** Con 13, ni un resultado perfecto demuestra que la memoria sea segura.
- **Hablar con un operador antes de fijar el listón.** Esta es una sugerencia de este documento; no consta en el repositorio.

**La prueba de la primera:** con el límite 0,5, F evita 7/25 y pierde 0/48; con 1, evita 11/25 y pierde 4/48 ([configuraciones](../resultados/descriptor-v2-configuraciones.csv)).

**Repregunta: ¿por qué no lo hiciste así desde el principio?** **[Vicente: completar]**

**Tu respuesta a la pregunta 16:** **[Vicente: completar]**

---

## 3. Cinco puntos del código, línea a línea

Abre cada enlace y ve línea a línea. **Todos los ejemplos son inventados.** Se han comprobado ejecutando las funciones reales. Intenta responder antes de abrir la solución.

### 3.1. Resumir una señal en tres números

[`descriptors.py:28-47`](../../src/esa_audit/descriptors.py#L28-L47), función `simple_descriptor`.

| Líneas | Qué hacen |
|---|---|
| 28-31 | Buscan dónde empieza el pasado, dónde empieza lo reciente y dónde está el instante de decidir. |
| 32-33 | Cortan ahí. Lo posterior ni se lee. |
| 36-39 | Quitan los datos que faltan. Si no queda nada, el sensor se queda sin valor. |
| 41-42 | Restan la media del pasado y buscan el cambio más grande, hacia arriba o hacia abajo. |
| 43-44 | Dividen por lo que suele variar ese sensor y comprimen los valores grandes con un logaritmo. |
| 45-46 | Comparan cuánto se mueve la señal ahora y antes. El 1 % añadido evita dividir por cero. |

**Ejemplo inventado.** Un sensor que suele variar 2 unidades. Pasado: 9, 11, 9, 11. Reciente: 12, 14, 16.

1. La media del pasado es 10. Los cambios son +2, +4 y +6.
2. Cambio medio: 4 / 2 = 2, y ln(1 + 2) = **1,10**.
3. Pico: 6 / 2 = 3, y ln(1 + 3) = **1,39**.
4. Dispersión: ln((1,633 + 0,02) / (1 + 0,02)) = **0,48**.

**Pregunta.** Una hora después de decidir llega un 999. ¿Cambian los tres números?

<details><summary>Solución</summary>

No. Queda después de `stop` (línea 29) y no entra en el corte de la línea 32. Al ejecutarlo salen los mismos tres números.
</details>

### 3.2. Decidir si se calla un aviso

[`memory.py:88-94`](../../src/esa_audit/memory.py#L88-L94) y [`memory.py:102-121`](../../src/esa_audit/memory.py#L102-L121), funciones `_distances` y `decide`.

| Líneas | Qué hacen |
|---|---|
| 90-94 | Miden la distancia a cada caso: restan, elevan al cuadrado, hacen la media y sacan la raíz. |
| 104-109 | Si faltan datos o no hay casos guardados, avisan. |
| 110-111 | Solo en F: si ningún sensor se sale de lo normal, avisan. |
| 113-117 | Buscan el normal más cercano. Si está más lejos que el límite, avisan. |
| 118-120 | Si una avería está igual de cerca o más, avisan. |
| 121 | Solo aquí se calla, y se guarda qué caso lo justifica. |

**Ejemplo inventado.** Límite 0,5. Aviso: (1,0; 1,4; 0,5). Normal guardado: (0,7; 1,0; 0,5). Avería guardada: (1,0; 1,2; 0,5).

1. Distancia al normal: raíz de (0,09 + 0,16 + 0) / 3 = **0,289**. Está dentro del límite.
2. Distancia a la avería: raíz de (0 + 0,04 + 0) / 3 = **0,115**. Está más cerca.
3. Resultado: **avisa**. Sin mirar las averías se habría callado.

**Pregunta.** Si la avería guardada fuera (0; 0,4; 0,5), ¿avisaría o callaría?

<details><summary>Solución</summary>

Callaría. La distancia a la avería sería la raíz de (1 + 1 + 0) / 3 = 0,816. El normal, a 0,289, está más cerca y dentro del límite.
</details>

### 3.3. Que la respuesta no llegue antes de tiempo

[`replay.py:175-196`](../../src/esa_audit/replay.py#L175-L196), función `replay`.

| Líneas | Qué hacen |
|---|---|
| 175 | Crean la lista de respuestas pendientes. |
| 178 | Recorren los avisos por orden de hora. |
| 179-181 | Entregan solo las respuestas que llegaron **antes** de esta decisión. |
| 183-185 | Piden la decisión y la apuntan. |
| 187-196 | Si se avisó, preparan la respuesta y su hora. Si se calló, no hay respuesta. |

**Ejemplo inventado.** Un raro termina a las 12:00. Hay tres avisos con la misma señal.

| Aviso | Se decide | Resultado | Por qué |
|---|---|---|---|
| 1 | 10:00 | Avisa | No hay casos guardados. La respuesta llegará a las 12:00. |
| 2 | 12:00 | Avisa | 12:00 no es antes de 12:00. |
| 3 | 12:01 | Calla | Ya aprendió del aviso 1. |

**Pregunta.** ¿Qué cambiaría si la línea 179 usara `<=` en vez de `<`?

<details><summary>Solución</summary>

El aviso 2 se callaría con una respuesta que llega en ese mismo instante. No podemos asegurar que estuviera disponible antes de decidir, así que se elige lo prudente. Una prueba lo vigila: `test_exact_time_tie_ordering_and_strict_feedback_delivery`.
</details>

### 3.4. Abrir un aviso nuevo cada 24 horas

[`episodes.py:145-161`](../../src/esa_audit/episodes.py#L145-L161), función `build_notifications`. Aquí hubo un error real que miraba el futuro.

| Líneas | Qué hacen |
|---|---|
| 146-148 | Toman el final del grupo de alarmas y el inicio de su primer aviso. |
| 151-153 | Apuntan el aviso y su hora de decisión: inicio más espera. |
| 155-157 | Calculan cuándo tocaría otro. Si la alarma ya acabó, terminan. |
| 159 | Saltan los tramos que ya han acabado, incluido el que acaba justo en ese instante. |
| 160-161 | El aviso nuevo empieza ahí, o cuando vuelva la alarma si es más tarde. |

**Ejemplo inventado.** Se unen alarmas separadas por 1 h o menos, la espera es de 6 h y el máximo de 24 h. Las horas se cuentan desde el inicio.

| Alarma | Avisos (empieza → se decide) |
|---|---|
| De 0 a 24 | 0 → 6 |
| De 0 a 24 y de 24,5 a 26 | 0 → 6 y 24,5 → 30,5 |
| De 0 a 26, sin parar | 0 → 6 y 24 → 30 |

**Pregunta.** La línea 159 usaba antes `bisect_left`, que no saltaba un tramo acabado justo en la hora 24. ¿Qué fallaba en la segunda fila?

<details><summary>Solución</summary>

Creaba un aviso a la hora 24, cuando la alarma ya había parado. Solo aparecía porque a las 24,5 iba a empezar otra: el futuro cambiaba el pasado. Con `bisect_right` empieza a las 24,5. Consta en la [revisión](../revisiones/memoria-neon.md).
</details>

### 3.5. Contar una avería perdida

[`evaluation.py:126-130`](../../src/esa_audit/evaluation.py#L126-L130) y [`evaluation.py:160-176`](../../src/esa_audit/evaluation.py#L160-L176), funciones `evaluate` y `compare`.

| Líneas | Qué hacen |
|---|---|
| 126 | Se quedan solo con los avisos que llegaron al operador. |
| 127 | Los convierten en un conjunto de eventos: cada uno cuenta una vez. |
| 129-130 | Separan averías y raros ya conocidos. |
| 162 | Perdida = se avisaba sin memoria y ya no se avisa con ella. |
| 164-169 | Calculan qué parte de las repeticiones se ha evitado. |

**Ejemplo inventado.** La avería A tiene los avisos 1 y 2. La avería B tiene el 3. Un raro conocido tiene el 4. La memoria solo deja pasar el 2.

- A sigue avisada, porque queda el aviso 2. B se pierde: **1/2 averías perdidas**.
- El raro ya no se avisa: **1/1 repeticiones evitadas**.

**Pregunta.** ¿Qué diría esta cuenta si el detector nunca hubiera avisado de B?

<details><summary>Solución</summary>

0/1 averías perdidas. B no estaría entre las avisadas sin memoria, así que no se puede culpar a la memoria. Por eso se dice «2 de 48 avisadas» y no «2 de 53»: SMED no avisó de las otras 5. La cuenta tampoco ve el retraso: que A llegue con el segundo aviso no aparece aquí. Eso se mide [aparte](../resultados/retraso.md).
</details>

Para practicar el veredicto completo, usa el ejercicio 4 de la [guía de estudio](guia-de-estudio.md#4-cinco-ejercicios-cortos-para-comprobar-que-lo-entiendes).

---

## 4. Lo que te falta escribir

- [ ] Una frase para cerrar el discurso de 2 minutos.
- [ ] Pregunta 2: si abrirías la prueba final, y por qué.
- [ ] Pregunta 10: una decisión tuya contada con detalle, y qué partes has estudiado.
- [ ] Pregunta 16: qué harías distinto y por qué no se hizo así.
