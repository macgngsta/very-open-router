"""Dynamic form generator for provider configuration.

Generates HTML form fields from provider configuration schemas.
"""

import logging
from typing import Dict, Any, Optional
from html import escape

from app.providers.registry import get_provider_schema, ConfigField

logger = logging.getLogger(__name__)


def generate_provider_form_html(
    provider_type: str,
    current_values: Optional[Dict[str, Any]] = None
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
        return f'<p class="error">Unknown provider type: {escape(provider_type)}</p>'

    if not schema.config_fields:
        return '<p class="info">No configuration required for this provider.</p>'

    # Generate fields
    html_parts = []
    html_parts.append('<div class="provider-config-fields">')

    for field in schema.config_fields:
        html_parts.append(_generate_field_html(field, current_values))

    html_parts.append('</div>')

    return "\n".join(html_parts)


def _generate_field_html(field: ConfigField, current_values: Dict[str, Any]) -> str:
    """Generate HTML for a single configuration field.

    Args:
        field: Field schema
        current_values: Current field values

    Returns:
        HTML string for the field
    """
    current_value = current_values.get(field.name, field.default)

    # Start field wrapper
    parts = [f'<div class="form-group">']

    # Label
    required_marker = ' <span class="required">*</span>' if field.required else ''
    parts.append(
        f'<label for="config-{escape(field.name)}">'
        f'{escape(field.label)}{required_marker}'
        f'</label>'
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
        parts.append('<div class="field-help">')
        if field.description:
            parts.append(f'<small>{escape(field.description)}</small>')
        if field.env_var_name:
            parts.append(
                f'<small class="env-hint">Environment variable: '
                f'<code>{escape(field.env_var_name)}</code></small>'
            )
        parts.append('</div>')

    # Close field wrapper
    parts.append('</div>')

    return "\n".join(parts)


def _generate_text_field(field: ConfigField, current_value: Any) -> str:
    """Generate text input field."""
    value_attr = f'value="{escape(str(current_value))}"' if current_value else ''
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ''
    required_attr = 'required' if field.required else ''

    return (
        f'<input type="text" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f'{value_attr} '
        f'{placeholder_attr} '
        f'{required_attr} '
        f'class="form-control">'
    )


def _generate_password_field(field: ConfigField, current_value: Any) -> str:
    """Generate password input field."""
    value_attr = f'value="{escape(str(current_value))}"' if current_value else ''
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ''
    required_attr = 'required' if field.required else ''

    return (
        f'<input type="password" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f'{value_attr} '
        f'{placeholder_attr} '
        f'{required_attr} '
        f'class="form-control" '
        f'autocomplete="off">'
    )


def _generate_url_field(field: ConfigField, current_value: Any) -> str:
    """Generate URL input field."""
    value_attr = f'value="{escape(str(current_value))}"' if current_value else ''
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ''
    required_attr = 'required' if field.required else ''

    return (
        f'<input type="url" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f'{value_attr} '
        f'{placeholder_attr} '
        f'{required_attr} '
        f'class="form-control">'
    )


def _generate_integer_field(field: ConfigField, current_value: Any) -> str:
    """Generate integer input field."""
    value_attr = f'value="{current_value}"' if current_value is not None else ''
    placeholder_attr = f'placeholder="{escape(field.placeholder)}"' if field.placeholder else ''
    required_attr = 'required' if field.required else ''
    min_attr = f'min="{field.min_value}"' if field.min_value is not None else ''
    max_attr = f'max="{field.max_value}"' if field.max_value is not None else ''

    return (
        f'<input type="number" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f'{value_attr} '
        f'{placeholder_attr} '
        f'{required_attr} '
        f'{min_attr} '
        f'{max_attr} '
        f'class="form-control">'
    )


def _generate_boolean_field(field: ConfigField, current_value: Any) -> str:
    """Generate boolean checkbox field."""
    checked_attr = 'checked' if current_value else ''

    return (
        f'<div class="checkbox-wrapper">'
        f'<input type="checkbox" '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f'{checked_attr} '
        f'value="true">'
        f'<input type="hidden" name="config_{escape(field.name)}_exists" value="1">'
        f'</div>'
    )


def _generate_select_field(field: ConfigField, current_value: Any) -> str:
    """Generate select dropdown field."""
    if not field.options:
        return '<p class="error">Select field must have options</p>'

    required_attr = 'required' if field.required else ''

    parts = [
        f'<select '
        f'id="config-{escape(field.name)}" '
        f'name="config_{escape(field.name)}" '
        f'{required_attr} '
        f'class="form-control">'
    ]

    # Add empty option if not required
    if not field.required:
        parts.append('<option value="">-- Select --</option>')

    # Add options
    for option in field.options:
        selected = 'selected' if option == current_value else ''
        parts.append(f'<option value="{escape(option)}" {selected}>{escape(option)}</option>')

    parts.append('</select>')

    return "\n".join(parts)
