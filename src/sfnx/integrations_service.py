"""What a Task resource ARN calls, looked up in the service models that come with
botocore, which are read from its files."""

import re
from functools import cache

import botocore.session
from botocore.model import ServiceModel

from sfnx.integrations import (
    SERVICES,
    Integration,
    arn_service,
    called,
    java_error,
    no_service,
    optimized_integration,
    optimized_resource,
    sdk_integration,
    sdk_resource,
    sdk_service_name,
)


@cache
def integration(resource: str) -> Integration:
    found = called(resource)
    if isinstance(found, Integration):
        return found
    service, action, pattern = found.service, found.action, found.pattern
    if found.kind == "optimized":
        return optimized_integration(service_model(service), action, pattern)
    return sdk_integration(service, sdk_service(service), action, pattern)


def sdk_service(service: str) -> ServiceModel:
    """The model of an SDK integration's service, named as its ARN names it."""
    model = service_model(service)
    if model is None:
        raise no_service(service, services())
    return model


def operation_resource(kind: str, service: str, operation: str) -> str:
    """The resource ARN of aws.sdk.<service>.<operation>(...) or
    aws.optimized.<service>.<operation>(...)."""
    if kind == "optimized":
        return optimized_resource(arn_service(service), operation)
    service = sdk_service_name(service, f"{operation}(...)")
    return sdk_resource(service, sdk_service(service), operation)


def sdk_error(service: str, name: str) -> str:
    """The error name an SDK integration reports for an exception of its
    service, as java_error says."""
    service = sdk_service_name(service, f"errors.{name}")
    return java_error(service, sdk_service(service), name)


@cache
def session() -> botocore.session.Session:
    return botocore.session.get_session()


@cache
def services() -> dict[str, str]:
    names = session().get_available_services()
    index = {name.replace("-", ""): name for name in names}
    return {**index, **SERVICES}


@cache
def service_ids() -> dict[str, str]:
    """Services by their service ID, the name the SDK for Java derives its own
    from. Loading every model is slow, so this is only for names not known
    otherwise."""
    index = {}
    for name in session().get_available_services():
        service_id = session().get_service_model(name).service_id
        key = re.sub(r"[^a-z0-9]", "", service_id.lower())
        index[key] = name
        index[key.removesuffix("service")] = name
    return index


def service_model(service: str) -> ServiceModel | None:
    name = services().get(service) or service_ids().get(service)
    return session().get_service_model(name) if name else None
