# Repaso de entrevista: fase 0

Las respuestas son del usuario, con sus palabras.

## ¿Por qué los datos no van a Git?
> Para que nada se cuele sin que lo veamos en un proyecto con muchos ficheros.

*Se puede añadir:* los datos pesan varios gigas y tienen su propia licencia. Además, lo que entra en el historial de Git es difícil de quitar.

## ¿Qué comprueba el CI y para qué sirve `uv.lock`?
> El CI comprueba que funcione en ambos sistemas, y `uv.lock` fija las mismas versiones, así no tenemos problemas por trabajar en distintos equipos.

## ¿Para qué sirve un PR si trabajas solo? (PR 12)
> Para revisar los cambios y pillar fallos antes de que entren.

*Ejemplo:* en el PR 16, la revisión descubrió que SMED avisaba hasta 25 horas antes de poder saberlo. Las pruebas automáticas pasaban.
