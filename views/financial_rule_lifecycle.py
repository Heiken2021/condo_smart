from datetime import date

import streamlit as st

from core.authorization import authorize
from services.financial_dynamic_parameter_editor import (
    missing_required_parameters,
    parameter_label,
    render_parameter_inputs,
)
from services.financial_rule_audit import (
    financial_rule_audit_rows,
)
from services.financial_rule_dependencies import (
    dependency_preview_rows,
    preview_rule_dependencies,
)
from services.financial_governance_commands import (
    approve_rule_version,
    submit_rule_version_for_approval,
    close_rule_version,
    create_financial_rule,
    create_rule_version,
    update_rule_version_draft,
)


PRIORITY_LEVELS = (
    "Baja",
    "Normal",
    "Alta",
    "Crítica",
)

PRIORITY_VALUES = {
    "Baja": 100,
    "Normal": 200,
    "Alta": 300,
    "Crítica": 400,
}

PRIORITY_DESCRIPTIONS = {
    "Baja": (
        "Se utiliza para una regla subsidiaria "
        "que sólo debe prevalecer cuando no hay "
        "otra regla equivalente."
    ),
    "Normal": (
        "Nivel recomendado para la mayoría de "
        "las configuraciones ordinarias."
    ),
    "Alta": (
        "Se utiliza cuando una regla debe tener "
        "preferencia sobre otras reglas del "
        "mismo alcance y especificidad."
    ),
    "Crítica": (
        "Se reserva para políticas excepcionales "
        "o de cumplimiento. Su utilización debe "
        "estar especialmente justificada."
    ),
}


HELP = {
    "approval": (
        "Los cambios de esta regla deben ser "
        "revisados y aprobados antes de entrar "
        "en vigor."
    ),
    "exceptions": (
        "Permite autorizar casos especiales "
        "sin modificar la regla general."
    ),
    "inheritance": (
        "Permite que una configuración definida "
        "en un nivel superior sea utilizada por "
        "niveles inferiores de la jerarquía."
    ),
    "override": (
        "Permite sustituir una configuración "
        "heredada por otra específica en un "
        "nivel inferior, conservando trazabilidad."
    ),
    "scope": (
        "Determina dónde aplica la regla: todo "
        "el inmueble, una estructura concreta "
        "o un espacio específico."
    ),
    "priority": (
        "La prioridad sólo resuelve conflictos "
        "entre reglas igualmente aplicables en "
        "el mismo alcance. Primero prevalece el "
        "alcance más específico: Espacio, "
        "Estructura, Inmueble y Core. Después "
        "prevalece un override explícito sobre "
        "una configuración heredada. Normal es "
        "el valor recomendado."
    ),
}


def _help_popover(text):
    with st.popover(
        "ⓘ",
        type="tertiary",
        help="Más información",
    ):
        st.write(text)


def _yes_no(value):
    return "Sí" if value else "No"


def render_governance_attribute(
    label,
    value,
    help_key,
):
    left, info, result = st.columns(
        [3.3, 0.5, 1.2],
        vertical_alignment="center",
    )

    with left:
        st.markdown(
            f"**{label}**"
        )

    with info:
        _help_popover(
            HELP[help_key]
        )

    with result:
        st.markdown(
            f"**{_yes_no(value)}**"
        )


def render_governance_attributes(
    detail,
):
    render_governance_attribute(
        "Requiere aprobación",
        detail["requiere_aprobacion"],
        "approval",
    )

    render_governance_attribute(
        "Admite excepciones",
        detail["admite_excepcion"],
        "exceptions",
    )

    render_governance_attribute(
        "Admite herencia",
        detail["admite_herencia"],
        "inheritance",
    )

    render_governance_attribute(
        "Admite override",
        detail["admite_override"],
        "override",
    )


def _can_manage(
    user,
    property_id,
):
    return authorize(
        user,
        "FINANZAS_REGLA_GESTIONAR",
        property_id,
    ).allowed


def _can_approve(
    user,
    property_id,
):
    return authorize(
        user,
        "FINANZAS_REGLA_APROBAR",
        property_id,
    ).allowed


def _action_key(
    property_id,
):
    return (
        f"governance_rule_action_"
        f"{property_id}"
    )


def _set_action(
    property_id,
    action,
):
    st.session_state[
        _action_key(property_id)
    ] = action


def _clear_action(
    property_id,
):
    st.session_state.pop(
        _action_key(property_id),
        None,
    )


def _next_version(detail):
    versions = (
        detail.get("versions")
        or []
    )

    if not versions:
        return 1

    return max(
        int(
            version["version_num"]
        )
        for version in versions
    ) + 1


def _render_scope_fields(
    *,
    property_id,
    detail,
):
    scope = st.selectbox(
        "Alcance",
        [
            "GLOBAL",
            "INMUEBLE",
            "ESTRUCTURA",
            "ESPACIO",
        ],
        key=(
            f"rule_new_scope_"
            f"{property_id}"
        ),
        help=HELP["scope"],
    )

    structure_id = None
    space_id = None

    if scope == "ESTRUCTURA":
        structure_id = st.number_input(
            "ID de estructura",
            min_value=1,
            step=1,
            key=(
                f"rule_structure_"
                f"{property_id}"
            ),
            help=(
                "Identificador de la estructura "
                "jerárquica donde aplicará "
                "la regla."
            ),
        )

    if scope == "ESPACIO":
        space_id = st.number_input(
            "ID de espacio",
            min_value=1,
            step=1,
            key=(
                f"rule_space_"
                f"{property_id}"
            ),
            help=(
                "Identificador del espacio "
                "específico donde aplicará "
                "la regla."
            ),
        )

    return (
        scope,
        (
            int(structure_id)
            if structure_id
            else None
        ),
        (
            int(space_id)
            if space_id
            else None
        ),
    )


def _render_create_rule(
    *,
    property_id,
    user,
    detail,
):
    st.markdown("### Nueva regla")

    assignment_from_catalog = bool(
        st.session_state.get(
            f"assignment_from_catalog_{property_id}"
        )
    )

    if assignment_from_catalog:
        st.success(
            "Esta configuración se asignará al inmueble activo. "
            "La definición seguirá disponible en el catálogo para otros inmuebles."
        )

    st.info(
        "Esta operación creará la configuración "
        "de la regla. Después se deberá crear "
        "su primera versión."
    )

    with st.form(
        f"create_rule_{property_id}"
    ):
        code = st.text_input(
            "Código",
            value=(
                detail[
                    "definition_code"
                ]
            ),
        )

        name = st.text_input(
            "Nombre",
            value=(
                detail[
                    "definition_name"
                ]
            ),
        )

        description = st.text_area(
            "Descripción",
            value=(
                detail.get(
                    "definition_description"
                )
                or ""
            ),
        )

        if assignment_from_catalog:
            scope, structure_id, space_id = (
                "INMUEBLE",
                None,
                None,
            )
            applicable_type = ""
            inherits = False
            is_override = False

            st.markdown("**Se asignará a:** Inmueble activo")
            st.caption(
                "La disponibilidad por tipo de inmueble pertenece al catálogo. "
                "Esta operación sólo crea la configuración del inmueble activo."
            )
        else:
            scope, structure_id, space_id = (
                _render_scope_fields(
                    property_id=property_id,
                    detail=detail,
                )
            )

            applicable_type = st.text_input(
                "Tipo aplicable",
                value=(
                    detail.get(
                        "property_type"
                    )
                    or ""
                ),
            )

            inherits = st.toggle(
                "Hereda configuración",
                value=True,
                help=HELP["inheritance"],
            )

            is_override = st.toggle(
                "Es override",
                value=False,
                help=HELP["override"],
            )

        priority_level = st.selectbox(
            "Prioridad de aplicación",
            PRIORITY_LEVELS,
            index=1,
            help=HELP["priority"],
        )

        priority = PRIORITY_VALUES[
            priority_level
        ]

        st.caption(
            PRIORITY_DESCRIPTIONS[
                priority_level
            ]
        )

        st.caption(
            "Orden de resolución: alcance más "
            "específico → override explícito → "
            "prioridad de aplicación."
        )

        col_save, col_cancel = (
            st.columns(2)
        )

        with col_save:
            submitted = (
                st.form_submit_button(
                    "Crear regla",
                    type="primary",
                )
            )

        with col_cancel:
            cancel = (
                st.form_submit_button(
                    "Cancelar"
                )
            )

    if cancel:
        _clear_action(property_id)
        st.session_state.pop(f"assignment_from_catalog_{property_id}", None)
        st.rerun()

    if not submitted:
        return

    try:
        create_financial_rule(
            property_id=property_id,
            definition_id=detail[
                "definition_id"
            ],
            scope_level=(
                "INMUEBLE"
                if assignment_from_catalog
                else scope
            ),
            code=code.strip(),
            name=name.strip(),
            actor_id=user["id"],
            structure_id=structure_id,
            space_id=space_id,
            applicable_type=(
                None
                if assignment_from_catalog
                else (applicable_type.strip() or None)
            ),
            description=(
                description.strip()
                or None
            ),
            inherits=(
                False
                if assignment_from_catalog
                else inherits
            ),
            is_override=is_override,
            priority=priority,
        )

    except Exception as exc:
        st.error(
            "No fue posible crear "
            f"la regla: {exc}"
        )
        return

    _clear_action(property_id)
    st.session_state.pop(f"assignment_from_catalog_{property_id}", None)

    st.success(
        "Regla creada correctamente. "
        "El siguiente paso es crear "
        "su primera versión."
    )

    st.rerun()



def _render_inherited_dependency_preview(
    *,
    property_id,
    detail,
):
    rule_code = detail.get(
        "display_code"
    ) or detail.get(
        "rule_code"
    ) or detail.get(
        "definition_code"
    ) or detail.get(
        "codigo"
    )

    if not rule_code:
        return []

    preview = preview_rule_dependencies(
        consumer_rule_code=rule_code,
        property_id=property_id,
    )

    if not preview:
        return []

    st.markdown(
        "#### Criterios heredados"
    )

    st.caption(
        "Estos valores proceden de otras "
        "políticas financieras gobernadas. "
        "Continuidad de servicios los utiliza, "
        "pero no los copia dentro de sus propios "
        "parámetros."
    )

    rows = dependency_preview_rows(
        consumer_rule_code=rule_code,
        property_id=property_id,
    )

    for row in rows:
        with st.container(
            border=True
        ):
            st.markdown(
                f"**{row['Criterio heredado']}**"
            )

            st.write(
                "**Fuente gobernada:** "
                + row["Fuente gobernada"]
            )

            st.write(
                "**Versión fuente:** "
                + row["Versión fuente"]
            )

            st.write(
                "**Estado:** "
                + row["Estado"]
            )

            st.write(
                "**Valor heredado actual:** "
                + row["Valor heredado"]
            )

            if (
                row["Disponibilidad"]
                ==
                "Vista previa; pendiente "
                "de aprobación"
            ):
                st.warning(
                    "Vista previa desde una versión "
                    "en Borrador. Este criterio no "
                    "será efectivo hasta que la "
                    "política fuente sea aprobada."
                )

            elif (
                row["Disponibilidad"]
                ==
                "Fuente aprobada y efectiva"
            ):
                st.success(
                    "Fuente aprobada y efectiva."
                )

            else:
                st.error(
                    "La política fuente todavía no "
                    "dispone de un valor resoluble."
                )

    unresolved_required = [
        item
        for item in preview
        if (
            item["required"]
            and not item["ready_for_approval"]
        )
    ]

    if unresolved_required:
        st.caption(
            "La aprobación de Continuidad de "
            "servicios quedará bloqueada mientras "
            "falte una dependencia requerida "
            "aprobada y efectiva."
        )
    else:
        st.success(
            "Todas las dependencias requeridas "
            "están aprobadas y efectivas."
        )

    return preview


def _render_version_form(
    *,
    property_id,
    user,
    detail,
    version_num,
):
    st.markdown(
        f"### Crear versión v{version_num}"
    )

    schema = (
        detail.get(
            "esquema_parametros"
        )
        or {}
    )

    _render_inherited_dependency_preview(
        property_id=property_id,
        detail=detail,
    )

    with st.form(
        f"create_version_"
        f"{property_id}_"
        f"{detail['rule_id']}_"
        f"{version_num}"
    ):
        parameters = (
            render_parameter_inputs(
                schema=schema,
                current_values={},
                key_prefix=(
                    f"new_version_"
                    f"{property_id}_"
                    f"{detail['rule_id']}_"
                    f"{version_num}"
                ),
            )
        )

        effective_from = st.date_input(
            "Vigente desde",
            value=date.today(),
        )

        use_end = st.checkbox(
            "Definir fecha de término",
            value=False,
        )

        effective_to = None

        if use_end:
            effective_to = st.date_input(
                "Vigente hasta",
                value=date.today(),
            )

        reason = st.text_input(
            "Motivo del cambio",
            value=(
                "Configuración inicial "
                "de la regla"
                if version_num == 1
                else
                "Nueva versión de la regla"
            ),
        )

        save, cancel_col = (
            st.columns(2)
        )

        with save:
            submitted = (
                st.form_submit_button(
                    "Crear versión en borrador",
                    type="primary",
                )
            )

        with cancel_col:
            cancel = (
                st.form_submit_button(
                    "Cancelar"
                )
            )

    if cancel:
        _clear_action(property_id)
        st.rerun()

    if not submitted:
        return

    missing = missing_required_parameters(
        schema=schema,
        values=parameters,
    )

    if missing:
        readable = ", ".join(
            parameter_label(code)
            for code in missing
        )

        st.error(
            "Completa los parámetros "
            "obligatorios antes de crear "
            "la versión: "
            + readable
        )
        return

    try:
        create_rule_version(
            property_id=property_id,
            rule_id=detail["rule_id"],
            version_num=version_num,
            effective_from=effective_from,
            parameters=parameters,
            actor_id=user["id"],
            effective_to=effective_to,
            change_reason=(
                reason.strip()
                or None
            ),
        )

    except Exception as exc:
        st.error(
            "No fue posible crear "
            f"la versión: {exc}"
        )
        return

    _clear_action(property_id)

    st.success(
        f"Versión v{version_num} "
        "creada en borrador."
    )

    st.rerun()


def _draft_version(detail):
    for version in (
        detail.get("versions")
        or []
    ):
        if (
            version[
                "estado_codigo"
            ]
            == "BORRADOR"
        ):
            return version

    return None


def _approved_version(detail):
    for version in (
        detail.get("versions")
        or []
    ):
        if (
            version[
                "estado_codigo"
            ]
            == "APROBADO"
        ):
            return version

    return None



def _render_edit_draft(
    *,
    property_id,
    user,
    detail,
):
    draft = _draft_version(detail)

    if not draft:
        st.warning(
            "No existe una versión en borrador "
            "para editar."
        )
        return

    schema = (
        detail.get(
            "esquema_parametros"
        )
        or {}
    )

    current = (
        draft.get("parametros")
        or {}
    )

    st.markdown(
        f"### Editar borrador "
        f"v{draft['version_num']}"
    )

    st.info(
        "Puedes modificar los valores mientras "
        "la versión permanezca en Borrador. "
        "Después de aprobarla, cualquier cambio "
        "deberá realizarse mediante una nueva "
        "versión."
    )

    _render_inherited_dependency_preview(
        property_id=property_id,
        detail=detail,
    )

    with st.form(
        f"edit_rule_draft_{draft['id']}"
    ):
        parameters = (
            render_parameter_inputs(
                schema=schema,
                current_values=current,
                key_prefix=(
                    f"edit_version_"
                    f"{property_id}_"
                    f"{draft['id']}"
                ),
            )
        )

        effective_from = st.date_input(
            "Vigente desde",
            value=draft[
                "vigente_desde"
            ],
        )

        use_end = st.checkbox(
            "Definir fecha de término",
            value=(
                draft["vigente_hasta"]
                is not None
            ),
        )

        effective_to = None

        if use_end:
            effective_to = st.date_input(
                "Vigente hasta",
                value=(
                    draft["vigente_hasta"]
                    or effective_from
                ),
            )

        reason = st.text_input(
            "Motivo de modificación",
            value=(
                draft.get(
                    "motivo_cambio"
                )
                or
                "Ajuste del borrador"
            ),
        )

        save_column, cancel_column = (
            st.columns(2)
        )

        with save_column:
            submitted = (
                st.form_submit_button(
                    "Guardar cambios",
                    type="primary",
                )
            )

        with cancel_column:
            cancel = (
                st.form_submit_button(
                    "Cancelar"
                )
            )

    if cancel:
        _clear_action(property_id)
        st.rerun()

    if not submitted:
        return

    missing = missing_required_parameters(
        schema=schema,
        values=parameters,
    )

    if missing:
        readable = ", ".join(
            parameter_label(code)
            for code in missing
        )

        st.error(
            "Completa los parámetros "
            "obligatorios antes de guardar: "
            + readable
        )
        return

    try:
        update_rule_version_draft(
            property_id=property_id,
            version_id=draft["id"],
            effective_from=effective_from,
            parameters=parameters,
            actor_id=user["id"],
            effective_to=effective_to,
            change_reason=(
                reason.strip()
                or None
            ),
        )

    except Exception as exc:
        st.error(
            "No fue posible actualizar "
            f"el borrador: {exc}"
        )
        return

    _clear_action(property_id)

    st.success(
        "Borrador actualizado correctamente."
    )

    st.rerun()



def _render_rule_audit(
    *,
    property_id,
    detail,
):
    rule_id = detail.get("rule_id")

    if rule_id is None:
        st.info(
            "La definición todavía no tiene una "
            "configuración de regla que auditar."
        )
        return

    st.markdown(
        "### Gobierno y auditoría"
    )

    st.caption(
        "Esta trazabilidad reúne las operaciones "
        "gobernadas de la regla y de sus versiones. "
        "Los eventos se presentan del más reciente "
        "al más antiguo."
    )

    rows = financial_rule_audit_rows(
        property_id=property_id,
        rule_id=rule_id,
    )

    if not rows:
        st.info(
            "Todavía no hay eventos de auditoría "
            "registrados para esta regla."
        )
        return

    st.metric(
        "Eventos registrados",
        len(rows),
    )

    for row in rows:
        with st.container(border=True):
            left, right = st.columns(
                [2.2, 1]
            )

            with left:
                st.markdown(
                    f"#### {row['evento']}"
                )

                st.write(
                    f"**{row['version']}**"
                )

                st.write(
                    "**Actor:** "
                    + row["actor"]
                )

                st.write(
                    "**Cambio de estado:** "
                    + row["transicion"]
                )

                st.write(
                    "**Motivo:** "
                    + row["motivo"]
                )

            with right:
                st.write(
                    "**Fecha:**"
                )
                st.write(
                    row["fecha"].strftime(
                        "%d/%m/%Y %H:%M"
                    )
                    if row["fecha"] is not None
                    else "Sin fecha"
                )

                st.write(
                    "**Identificador de "
                    "trazabilidad:**"
                )
                st.code(
                    row["trace_id"],
                    language=None,
                )

            if row["dependencias"]:
                st.markdown(
                    "**Dependencias utilizadas "
                    "en la aprobación**"
                )

                for dependency in (
                    row["dependencias"]
                ):
                    st.write(
                        "• " + dependency
                    )

def _render_approval(
    *,
    property_id,
    user,
    detail,
):
    draft = _draft_version(detail)

    if not draft:
        st.warning(
            "No existe una versión "
            "en borrador para aprobar."
        )
        return

    st.markdown(
        f"### Aprobar versión "
        f"v{draft['version_num']}"
    )

    dependency_preview = (
        _render_inherited_dependency_preview(
            property_id=property_id,
            detail=detail,
        )
    )

    unresolved_dependencies = [
        item
        for item in dependency_preview
        if (
            item["required"]
            and not item[
                "ready_for_approval"
            ]
        )
    ]

    if unresolved_dependencies:
        st.error(
            "Esta versión no puede aprobarse "
            "todavía. Primero deben aprobarse "
            "y entrar en vigor todas las "
            "políticas fuente requeridas."
        )

    reason = st.text_input(
        "Motivo de aprobación",
        value="Regla revisada y aprobada",
        key=(
            f"approve_rule_reason_"
            f"{property_id}_"
            f"{draft['id']}"
        ),
    )

    approve, cancel = st.columns(2)

    with approve:
        clicked = st.button(
            "Confirmar aprobación",
            type="primary",
            disabled=bool(
                unresolved_dependencies
            ),
            key=(
                f"approve_rule_confirm_"
                f"{draft['id']}"
            ),
        )

    with cancel:
        cancel_clicked = st.button(
            "Cancelar",
            key=(
                f"approve_rule_cancel_"
                f"{draft['id']}"
            ),
        )

    if cancel_clicked:
        _clear_action(property_id)
        st.rerun()

    if not clicked:
        return

    try:
        approve_rule_version(
            property_id=property_id,
            version_id=draft["id"],
            actor_id=user["id"],
            approval_reason=(
                reason.strip()
            ),
        )

    except Exception as exc:
        st.error(
            "No fue posible aprobar "
            f"la versión: {exc}"
        )
        return

    _clear_action(property_id)

    st.success(
        "Versión aprobada correctamente."
    )

    st.rerun()


def _render_submit_for_approval(
    *,
    property_id,
    user,
    detail,
    property_name="",
):
    """
    Popup / panel de confirmacion para enviar un BORRADOR a PENDIENTE_APROBACION.
    - Muestra resumen de negocio de la regla y destinatarios autorizados del inmueble.
    - Ejecuta submit_rule_version_for_approval con auditoria trace_id e idempotencia.
    """
    draft = next(
        (
            v
            for v in (detail.get("versions") or [])
            if v.get("estado_codigo") == "BORRADOR"
        ),
        None,
    )
    if not draft:
        st.info("No hay ninguna versión en estado BORRADOR para enviar a aprobación.")
        return

    from services.property_admins import list_admins

    admins = list_admins(property_id) or []
    notify_emails = [
        a.get("email")
        for a in admins
        if a.get("email") and a.get("activo", True)
    ]

    rule_code = detail.get("codigo") or draft.get("rule_code") or ""
    version_num = draft.get("version_num", "")

    st.markdown(
        f"**➡️ Enviar a aprobación:** `{rule_code}` (v{version_num})"
    )
    st.caption(
        "Se notificará por correo gobernado únicamente a los administradores/revisores autorizados de este inmueble."
    )
    if notify_emails:
        st.write("**Destinatarios:** " + ", ".join(notify_emails))
    else:
        st.warning("No se encontraron correos activos de administradores en este inmueble; el cambio de estado sí quedará registrado.")

    reason = st.text_input(
        "Motivo de envío a aprobación",
        value="Regla lista para revisión y aprobación",
        key=f"submit_rule_reason_{property_id}_{draft['id']}",
    )

    col_send, col_cancel = st.columns(2)
    with col_send:
        clicked = st.button(
            "Confirmar envío a aprobación",
            type="primary",
            key=f"submit_rule_confirm_{draft['id']}",
        )
    with col_cancel:
        cancel_clicked = st.button(
            "Cancelar",
            key=f"submit_rule_cancel_{draft['id']}",
        )

    if cancel_clicked:
        _clear_action(property_id)
        st.rerun()

    if not clicked:
        return

    try:
        res = submit_rule_version_for_approval(
            property_id=property_id,
            version_id=draft["id"],
            actor_id=user["id"],
            submission_reason=reason.strip(),
            notify_emails=notify_emails,
            property_name=property_name,
        )
    except Exception as exc:
        st.error(f"No fue posible enviar la versión a aprobación: {exc}")
        return

    _clear_action(property_id)
    notif = res.get("notifications") or {}
    if res.get("already_pending"):
        st.info("La versión ya se encontraba en estado Pendiente de aprobación.")
    elif notif.get("failed"):
        st.warning(
            f"Versión enviada a aprobación (trace_id: {res.get('trace_id')}), "
            f"pero falló el envío de {len(notif['failed'])} correo(s)."
        )
    else:
        st.success(
            f"Versión enviada a aprobación correctamente. "
            f"Correos enviados: {len(notif.get('sent') or [])} | trace_id: {res.get('trace_id')}"
        )
    st.rerun()


def _render_close(
    *,
    property_id,
    user,
    detail,
):
    approved = _approved_version(
        detail
    )

    if not approved:
        st.warning(
            "No existe una versión "
            "aprobada para finalizar."
        )
        return

    st.markdown(
        f"### Finalizar versión "
        f"v{approved['version_num']}"
    )

    effective_to = st.date_input(
        "Vigente hasta",
        value=date.today(),
        key=(
            f"close_rule_date_"
            f"{approved['id']}"
        ),
    )

    reason = st.text_input(
        "Motivo de finalización",
        value="Fin de vigencia",
        key=(
            f"close_rule_reason_"
            f"{approved['id']}"
        ),
    )

    close_col, cancel_col = (
        st.columns(2)
    )

    with close_col:
        clicked = st.button(
            "Finalizar vigencia",
            type="primary",
            key=(
                f"close_rule_confirm_"
                f"{approved['id']}"
            ),
        )

    with cancel_col:
        cancel = st.button(
            "Cancelar",
            key=(
                f"close_rule_cancel_"
                f"{approved['id']}"
            ),
        )

    if cancel:
        _clear_action(property_id)
        st.rerun()

    if not clicked:
        return

    try:
        close_rule_version(
            property_id=property_id,
            version_id=approved["id"],
            effective_to=effective_to,
            actor_id=user["id"],
            closure_reason=(
                reason.strip()
            ),
        )

    except Exception as exc:
        st.error(
            "No fue posible finalizar "
            f"la versión: {exc}"
        )
        return

    _clear_action(property_id)

    st.success(
        "Vigencia finalizada correctamente."
    )

    st.rerun()


def render_rule_lifecycle_actions(
    *,
    property_id,
    user,
    detail,
):
    can_manage = _can_manage(
        user,
        property_id,
    )

    can_approve = _can_approve(
        user,
        property_id,
    )

    configured = bool(
        detail.get("rule_id")
    )

    draft = _draft_version(detail)
    approved = _approved_version(
        detail
    )

    buttons = st.columns(7)

    with buttons[0]:
        if st.button(
            "Nueva regla",
            disabled=(
                not can_manage
                or configured
            ),
            use_container_width=True,
        ):
            _set_action(
                property_id,
                "CREATE_RULE",
            )

    with buttons[1]:
        if st.button(
            "Editar borrador",
            disabled=(
                not can_manage
                or draft is None
            ),
            help=(
                "Disponible únicamente mientras "
                "exista una versión en Borrador."
            ),
            use_container_width=True,
        ):
            _set_action(
                property_id,
                "EDIT_DRAFT",
            )

    with buttons[2]:
        if st.button(
            "Nueva versión",
            disabled=(
                not can_manage
                or not configured
                or draft is not None
            ),
            use_container_width=True,
        ):
            _set_action(
                property_id,
                "NEW_VERSION",
            )

    with buttons[3]:
        if st.button(
            "Enviar a aprobación",
            disabled=(
                not can_manage
                or draft is None
            ),
            help=(
                "Envía el borrador a revisión y notifica "
                "a los administradores/revisores del inmueble."
            ),
            use_container_width=True,
        ):
            _set_action(
                property_id,
                "SUBMIT_APPROVAL",
            )

    with buttons[4]:
        if st.button(
            "Aprobar",
            disabled=(
                not can_approve
                or draft is None
            ),
            use_container_width=True,
        ):
            _set_action(
                property_id,
                "APPROVE",
            )

    with buttons[5]:
        if st.button(
            "Finalizar vigencia",
            disabled=(
                not can_manage
                or approved is None
            ),
            use_container_width=True,
        ):
            _set_action(
                property_id,
                "CLOSE",
            )

    with buttons[6]:
        if st.button(
            "Auditoría",
            use_container_width=True,
        ):
            _set_action(
                property_id,
                "AUDIT",
            )

    action = st.session_state.get(
        _action_key(property_id)
    )

    if action == "CREATE_RULE":
        _render_create_rule(
            property_id=property_id,
            user=user,
            detail=detail,
        )

    elif action == "EDIT_DRAFT":
        _render_edit_draft(
            property_id=property_id,
            user=user,
            detail=detail,
        )

    elif action == "NEW_VERSION":
        _render_version_form(
            property_id=property_id,
            user=user,
            detail=detail,
            version_num=(
                _next_version(detail)
            ),
        )

    elif action == "SUBMIT_APPROVAL":
        _render_submit_for_approval(
            property_id=property_id,
            user=user,
            detail=detail,
        )

    elif action == "APPROVE":
        _render_approval(
            property_id=property_id,
            user=user,
            detail=detail,
        )

    elif action == "CLOSE":
        _render_close(
            property_id=property_id,
            user=user,
            detail=detail,
        )

    elif action == "AUDIT":
        _render_rule_audit(
            property_id=property_id,
            detail=detail,
        )

DEFINITION_HELP = {
    "Código": (
        "Identificador técnico único de la "
        "definición. Debe permanecer estable "
        "aunque cambie el nombre visible."
    ),
    "Nombre": (
        "Nombre funcional utilizado para "
        "identificar la regla en la consola."
    ),
    "Dominio": (
        "Área de negocio a la que pertenece "
        "la regla, por ejemplo Obligaciones, "
        "Cobranza o Rentas."
    ),
    "Tipo de resultado": (
        "Clase de comportamiento que produce "
        "la regla dentro del motor de negocio."
    ),
    "Aplicabilidad": (
        "Naturaleza o tipo de inmueble para "
        "el que puede utilizarse la regla."
    ),
    "Nivel base": (
        "Nivel desde el que puede originarse "
        "la configuración antes de heredarse "
        "o especializarse."
    ),
    "Herencia": (
        "Indica si una configuración superior "
        "puede utilizarse automáticamente en "
        "niveles inferiores."
    ),
    "Override": (
        "Indica si una configuración heredada "
        "puede sustituirse por otra específica "
        "sin perder trazabilidad."
    ),
}



def business_definition_value(
    field,
    value,
):
    labels = {
        "Dominio": {
            "OBLIGACIONES": "Obligaciones",
            "COBRANZA": "Cobranza",
            "OPERACION": "Operación",
        },
        "Tipo de resultado": {
            "POLICY": "Política de negocio",
        },
        "Aplicabilidad": {
            "TIPO_INMUEBLE:FRACCIONAMIENTO":
                "Fraccionamiento",
        },
        "Nivel base": {
            "CORE": "Base del sistema",
            "INMUEBLE": "Todo el inmueble",
            "ESTRUCTURA": "Estructura",
            "ESPACIO": "Espacio",
        },
        "Herencia": {
            "Hereda": "Permitida",
            "No hereda": "No permitida",
        },
        "Override": {
            "Base": "Configuración base",
            "Override": "Configuración específica",
        },
    }

    return (
        labels.get(field, {}).get(
            value,
            value,
        )
        if value not in (
            None,
            "",
        )
        else "—"
    )


def render_definition_field(
    label,
    value,
):
    label_column, info_column = st.columns(
        [5.4, 0.6],
        vertical_alignment="center",
    )

    with label_column:
        friendly_value = (
            business_definition_value(
                label,
                value,
            )
        )

        st.markdown(
            f"**{label}:** "
            f"{friendly_value}"
        )

    with info_column:
        with st.popover(
            "ⓘ",
            type="tertiary",
            help=(
                f"Información sobre {label}"
            ),
        ):
            st.write(
                DEFINITION_HELP[label]
            )


def render_definition_fields(
    detail,
):
    left, right = st.columns(2)

    with left:
        render_definition_field(
            "Código",
            detail["definition_code"],
        )

        render_definition_field(
            "Nombre",
            detail["definition_name"],
        )

        render_definition_field(
            "Dominio",
            detail["dominio_codigo"],
        )

        render_definition_field(
            "Tipo de resultado",
            detail["tipo_resultado"],
        )

    with right:
        render_definition_field(
            "Aplicabilidad",
            detail["applicability_label"],
        )

        render_definition_field(
            "Nivel base",
            detail["nivel_base_codigo"],
        )

        render_definition_field(
            "Herencia",
            detail["inheritance_label"],
        )

        render_definition_field(
            "Override",
            detail["override_label"],
        )
