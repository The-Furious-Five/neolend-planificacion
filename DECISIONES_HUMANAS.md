# DECISIONES HUMANAS: lo único que una persona tiene que decidir o hacer

> Todo lo demás (arquitectura, stack, contratos, puertos, reglas de negocio, umbrales, reparto, pruebas y cronograma) **ya está decidido**
> en `docs/` y `contracts/`. Los agentes de IA **no** deben decidir nada de esta lista: si llegan a uno de estos puntos, se detienen y avisan.
>
> **Persona delegada para este archivo: Juanjo (P5, integración).** Respaldo: Jhon (P1).
> Marca cada punto con `[x]` y escribe la respuesta debajo cuando esté resuelto.

## Bloqueantes: resolver antes de las 19:10

- [ ] **H1. Permisos de escritura en GitHub (dueño/a de la organización `The-Furious-Five`)**
  Los 5 deben poder hacer `git push` a `The-Furious-Five/neolend-planificacion`.
  Acción: GitHub → organización → *People* → invitar a los 4 y darles rol con permiso **Write** sobre el repo (o *Settings → Collaborators and teams*).
  Prueba: cada persona ejecuta `git push` con un commit de su archivo `docs/estado/<NOMBRE>.md`.
  Respuesta: ______

- [ ] **H2. ¿Quiénes asisten hoy de verdad?** Si alguien **no** está, aplica la tabla de respaldo de `docs/plan/02_ASIGNACION.md` (sección "Si falta alguien"). No hay nada más que decidir: la tabla ya dice quién absorbe qué.
  Respuesta: ______

## Datos que solo ustedes conocen (antes de las 20:45)

- [ ] **H3. Datos de la carátula** (completar **`docs/entregable/informe/datos.tex`**, el único archivo del informe que se edita a mano):
  confirmar el docente, **nombre completo de Juanjo** y **asistencia** de cada uno (`\asisteX{1}` o `{0}`). La carátula usa el mismo diseño UCB del informe anterior.
  Respuesta: ______

## Preguntas para el docente (hacerlas por Teams al inicio; solo si hay duda)

- [ ] **H4. ¿Acepta un monorepo** (un repositorio con una carpeta por microservicio) como "enlaces a repositorios del grupo"?
  - Si dice **sí**: no hacer nada (ADR-002).
  - Si exige **un repo por microservicio**: ejecutar `bash tools/split_repos.sh` (lo crea P5, que tiene la especificación en su archivo personal) **después** del congelamiento de las 20:45.
  Respuesta: ______
- [ ] **H5. ¿Una app web adaptable a móvil vale como "app móvil"?** Lo asumimos así (ADR-011). Si dice que no, se mantiene igual y en el documento se aclara que es un prototipo de la app; no se reescribe nada.
  Respuesta: ______
- [ ] **H6. Formato del entregable.** Decidido: **PDF generado en LaTeX con la misma estructura del informe anterior** (`python tools/generar_informe.py`, ver `docs/entregable/PLANTILLA_DOCUMENTO.md`). Solo hay que confirmar **antes de las 20:30** que alguien tenga `pdflatex` (si no: Overleaf, plan B de esa guía).
  Respuesta: ______

## Acciones que no se pueden automatizar

- [ ] **H7. Tomar las capturas** de `docs/entregable/EVIDENCIAS.md`. Cada persona toma las de su paquete y las guarda en `docs/entregable/capturas/` con el nombre indicado. Hora límite: 21:00.
- [ ] **H8. Revisión final honesta (21:00 a 21:05).** Solo se declara "logrado" un MVP cuyas pruebas E2E pasan **y** que tiene captura. Si un MVP quedó parcial, se declara parcial. Esto lo verifica P5 con `python tools/generar_informe.py --pruebas --e2e` (pone los resultados en el informe), y la decisión de cómo declararlo es humana: se escribe en `\estadoMVPuno` … `\estadoMVPcuatro` de `datos.tex`.
- [ ] **H9. Subir el documento al LMS antes de las 21:10.** Responsable: **Juanjo**; si no puede, **Jhon**. Incluir los enlaces al repo de GitHub.
- [ ] **H10. Lista de asistencia.** Estar conectados a Teams **antes de las 18:30** (el docente llama lista).

## Lo que NO es una decisión humana (para que nadie pierda tiempo)
- Stack, puertos, nombres de eventos, campos, umbrales de score, tasas, políticas de cobranza y reglas de fraude: **decidido** (ver `contracts/` y las SPEC).
- Si un agente de IA propone cambiar un contrato, la respuesta por defecto es **no**: se trabaja con el contrato actual y se anota en `docs/coordinacion/cambios/`.
- Si dos personas discrepan sobre algo técnico, gana lo que dicen el contrato o la SPEC. Si no lo dicen, decide **P5** en menos de 2 minutos.
