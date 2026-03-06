"""Dynamic form generator for provider configuration.

Generates HTML form fields from provider configuration schemas.
"""

import logging
from html import escape
from typing import Any

from app.providers.registry import ConfigField, get_provider_schema

logger = logging.getLogger(__name__)


def generate_provider_form_html(
    provider_type: str, current_values: dict[str, Any] | None = None
) -> str:
    """Generate HTML form fields for a provider type.

    Args:
        provider_type: The provider type identifier
        current_values: Current field values (for edit mode)

    Returns:
        HTML string with form fields
    """
    if current_values is None:
        current_values = {}

    schema = get_provider_schema(provider_type)
    if schema is None:
        return f'<div class="alert alert-error"><span>Unknown provider type: {escape(provider_type)}</span></div>'

    if not schema.config_fields:
        return '<div class="alert alert-info alert-soft py-2 text-xs"><span>No configuration required for this provider.</span></div>'

    html_parts = []
    html_parts.append('<div class="card card-compact bg-base-100 shadow"><div class="card-body">')
    html_parts.append(
        f'<h3 class="text-sm font-semibold opacity-70 mb-1">'
        f"{escape(schema.display_name or provider_type)}</h3>"
    )
    html_parts.append('<div class="grid grid-cols-1 md:grid-cols-2 gap-3">')

    for field in schema.config_fields:
        html_parts.append(_generate_field_html(field, current_values))

    html_parts.append("</div></div></div>")

    return "\n".join(html_parts)


def _generate_field_html(field: ConfigField, current_values: dict[str, Any]) -> str:
    """Generate HTML for a single configuration field.

    Args:
        field: Field schema
        current_values: Current field values

    Returns:
        HTML string for the field
    """
    current_value = current_values.get(field.name, field.default)

    parts = ['<fieldset class="fieldset">']

    required_marker = ' <span class="text-error">*</span>' if field.required else ""
    parts.append(
        f'<label class="label text-xs py-0" for="config-{escape(field.name)}">'
        f"{escape(field.label)}{required_marker}</label>"
    )

    # Input field based on type
    if field.type == "password":
        parts.append(_generate_password_field(field, current_value))
    elif field.type == "url":
        parts.append(_generate_url_field(field, current_value))
    elif field.type == "integer":
        parts.append(_generate_integer_field(field, current_value))
    elif field.type == "boolean":
        parts.append(_generate_boolean_field(field, current_value))
    elif field.type == "select":
        parts.append(_generate_select_field(field, current_value))
    else:  # "string" or default
        parts.append(_generate_text_field(field, current_value))

    # Description and env var hint
    if field.description or field.env_var_name:
        if field.description:
            parts.append(f'<p class="text-xs opacity-60">{escape(field.description)}</p>')
        if field.env_var_name:
            parts.append(
                f'<p class="text-xs opacity-60">Env: '
                f'<kbd class="kbd kbd-sm">{escape(field.env_var_name)}</kbd></p>'
            )

    # Close field wrapper
    parts.append("</fieldset>")

    return "\n".join(parts)


def _generate_text_field(field: ConfigField, current_value: Any) -> str:
    """Generate text input field."""
    value_attr = f'value="{escape(str(current_value))}"' if current_value else ""
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ""
    required_attr = "required" if field.required else ""

    return (
        f'<input type="text" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f"{value_attr} "
        f"{placeholder_attr} "
        f"{required_attr} "
        f'class="input input-sm w-full">'
    )


def _generate_password_field(field: ConfigField, current_value: Any) -> str:
    """Generate password input field."""
    value_attr = f'value="{escape(str(current_value))}"' if current_value else ""
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ""
    required_attr = "required" if field.required else ""

    return (
        f'<input type="password" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f"{value_attr} "
        f"{placeholder_attr} "
        f"{required_attr} "
        f'class="input input-sm w-full" '
        f'autocomplete="off">'
    )


def _generate_url_field(field: ConfigField, current_value: Any) -> str:
    """Generate URL input field."""
    value_attr = f'value="{escape(str(current_value))}"' if current_value else ""
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ""
    required_attr = "required" if field.required else ""

    return (
        f'<input type="url" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f"{value_attr} "
        f"{placeholder_attr} "
        f"{required_attr} "
        f'class="input input-sm w-full">'
    )


def _generate_integer_field(field: ConfigField, current_value: Any) -> str:
    """Generate integer input field."""
    value_attr = f'value="{current_value}"' if current_value is not None else ""
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ""
    required_attr = "required" if field.required else ""
    min_attr = f'min="{field.min_value}"' if field.min_value is not None else ""
    max_attr = f'max="{field.max_value}"' if field.max_value is not None else ""

    return (
        f'<input type="number" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f"{value_attr} "
        f"{placeholder_attr} "
        f"{required_attr} "
        f"{min_attr} "
        f"{max_attr} "
        f'class="input input-sm w-full">'
    )


def _generate_boolean_field(field: ConfigField, current_value: Any) -> str:
    """Generate boolean checkbox field."""
    checked_attr = "checked" if current_value else ""

    return (
        f'<label class="label cursor-pointer justify-start gap-2">'
        f'<input type="checkbox" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f"{checked_attr} "
        f'value="true" '
        f'class="checkbox checkbox-primary checkbox-sm">'
        f'<input type="hidden" name="config_{escape(field.name)}_exists" value="1">'
        f"</label>"
    )


def _generate_select_field(field: ConfigField, current_value: Any) -> str:
    """Generate select dropdown field."""
    if not field.options:
        return '<div class="alert alert-error"><span>Select field must have options</span></div>'

    required_attr = "required" if field.required else ""

    parts = [
        f"<select "
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f"{required_attr} "
        f'class="select select-sm w-full">'
    ]

    # Add empty option if not required
    if not field.required:
        parts.append('<option value="">-- Select --</option>')

    # Add options
    for option in field.options:
        selected = "selected" if option == current_value else ""
        parts.append(f'<option value="{escape(option)}" {selected}>{escape(option)}</option>')

    parts.append("</select>")

    return "\n".join(parts)
