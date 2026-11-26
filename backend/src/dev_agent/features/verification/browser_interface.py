"""Executed interface facts for selector binding; no implementation or observed business values."""
from typing import Annotated,Literal
from pydantic import Field
from dev_agent.features.verification.verification_plan import Strict

Text=Annotated[str,Field(max_length=500)]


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
    errors: list[Text] = Field(max_length=30)
    truncated: bool


def validate(value,source):
    result=Snapshot.model_validate(value).model_dump()
    if result['generation_id']!=str(source['id']) or result['files_sha256']!=source['files_sha256']:
        raise ValueError('Interface snapshot must match the claimed generation and every file hash')
    return result


def model_context(snapshot):
    return {'source':'executed UI interface, not an expected result','schema_version':snapshot['schema_version'],
            **{key:snapshot[key] for key in ('controls','named_regions','truncated')},
            'discovery_errors_present':bool(snapshot['errors'])}
