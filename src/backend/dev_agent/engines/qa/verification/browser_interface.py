"""Executed interface facts for selector binding; no implementation or observed business values."""
from typing import Annotated,Literal
from pydantic import Field
from dev_agent.engines.qa.verification.verification_plan import Strict

Text=Annotated[str,Field(max_length=500)]
RegionRole=Literal['list','listbox','table','grid','dialog']
RegionCount=Annotated[int,Field(strict=True,ge=0,le=1001)]
COLLECTION_ROLES = ('list', 'listbox', 'table', 'grid')
NATIVE_COLLECTION_ROLES = {'ul':'list','ol':'list','menu':'list','table':'table'}


class Control(Strict):
    role: Text
    tag: Text
    input_type: Text
    aria_label: Text
    label: Text
    visible_text: Text


class Region(Strict):
    tag: Text
    aria_label: Text
    declared_role: Text


class Snapshot(Strict):
    schema_version: Literal[1]
    generation_id: str
    files_sha256: dict[str,str]
    controls: list[Control] = Field(max_length=100)
    named_regions: list[Region] = Field(max_length=100)
    region_counts: dict[RegionRole,RegionCount] | None = None
    errors: list[Text] = Field(max_length=30)
    truncated: bool


def validate(value,source):
    result=Snapshot.model_validate(value).model_dump()
    if result['generation_id']!=str(source['id']) or result['files_sha256']!=source['files_sha256']:
        raise ValueError('Interface snapshot must match the claimed generation and every file hash')
    if result['region_counts'] is None:
        result.pop('region_counts')
    return result


def model_context(snapshot):
    return {'source':'executed UI interface, not an expected result','schema_version':snapshot['schema_version'],
            **{key:snapshot[key] for key in ('controls','named_regions','truncated')},
            **({'region_counts':snapshot['region_counts']} if 'region_counts' in snapshot else {}),
            'discovery_errors_present':bool(snapshot['errors'])}


def unique_region(roles, context):
    if not roles or not context or context.get('truncated') or context.get('discovery_errors_present'):
        return None
    counts = context.get('region_counts', {})
    if all(role in counts for role in roles) and sum(counts[role] for role in roles) == 1:
        role = next(role for role in roles if counts[role] == 1)
        return {'by':'role','value':role}
    return None


def observation_roles(roles, context):
    """A business list can be rendered as a list, selection widget, table or grid."""
    if tuple(roles) != COLLECTION_ROLES[:2] or not context:
        return roles
    if context.get('truncated') or context.get('discovery_errors_present'):
        return roles
    counts = context.get('region_counts', {})
    if all(role in counts for role in COLLECTION_ROLES):
        return list(COLLECTION_ROLES)
    return roles


def unique_region_label(scope, context):
    """Recognize an explicit label for the unique role without changing its lookup."""
    names = {
        region['aria_label'] for region in context.get('named_regions', [])
        if region.get('aria_label') and (
            region.get('declared_role') or NATIVE_COLLECTION_ROLES.get(region.get('tag'))
        ) == scope['value']
    }
    if len(names) == 1:
        return next(iter(names))
    return None
