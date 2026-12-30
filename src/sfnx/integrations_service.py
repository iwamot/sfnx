"""What a Task resource ARN calls, looked up in the service models that come with
botocore, which are read from its files."""

import os
from functools import cache

from botocore.loaders import Loader, create_loader
from botocore.model import ServiceModel

from sfnx.diagnostics import accepted
from sfnx.integrations_logic import (
    Integration,
    arn_service,
    called,
    ids_of,
    java_error,
    no_service,
    optimized_integration,
    optimized_resource,
    sdk_integration,
    sdk_resource,
    sdk_service_name,
    services_by_name,
)


@cache
def integration(resource: str) -> Integration:
    """The integration a Task's resource ARN names."""
    found = accepted(called(resource))
    if isinstance(found, Integration):
        return found
    service, action, pattern = found.service, found.action, found.pattern
    if found.kind == "optimized":
        return optimized_integration(service_model(service), action, pattern)
    return accepted(sdk_integration(service, sdk_service(service), action, pattern))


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
        return accepted(optimized_resource(arn_service(service), operation))
    service = accepted(sdk_service_name(service, f"{operation}(...)"))
    return accepted(sdk_resource(service, sdk_service(service), operation))


def sdk_error(service: str, name: str) -> str:
    """The error name an SDK integration reports for an exception of its
    service, as java_error says."""
    service = accepted(sdk_service_name(service, f"errors.{name}"))
    return accepted(java_error(service, sdk_service(service), name))


@cache
def loader() -> Loader:
    """The reader of botocore's files. A session has one too, but reads the
    user's AWS configuration for it and fails where that names a profile that
    does not exist."""
    return create_loader(os.environ.get("AWS_DATA_PATH"))


@cache
def services() -> dict[str, str]:
    """The services by the name an ARN gives each, as services_by_name says."""
    return services_by_name(loader().list_available_services("service-2"))


@cache
def service_ids() -> dict[str, str]:
    """Services by their service ID, the name the SDK for Java derives its own
    from. Loading every model is slow, so this is only for names not known
    otherwise."""
    names = loader().list_available_services("service-2")
    return ids_of({name: read_model(name).service_id for name in names})


def service_model(service: str) -> ServiceModel | None:
    """The model of a service, or None where botocore has none by its name."""
    name = services().get(service)
    if name is None:
        name = service_ids().get(service)
    return None if name is None else read_model(name)


def read_model(name: str) -> ServiceModel:
    """The model of a service, by the name botocore gives it."""
    return ServiceModel(loader().load_service_model(name, "service-2"), name)
