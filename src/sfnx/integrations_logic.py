"""What a Task resource ARN calls, and what a botocore model of a service says
about it."""

import difflib
import keyword
import re
import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from botocore import xform_name
from botocore.model import (
    ListShape,
    MapShape,
    OperationModel,
    ServiceModel,
    Shape,
    StructureShape,
)

from sfnx.jsontypes_logic import ARRAY, BOOLEAN, NUMBER, OBJECT, STRING, Type, of

# aws, aws-cn, aws-eusc, aws-iso-b, aws-us-gov, ...
PARTITION = r"arn:aws(?:-[a-z]+)*"
SDK = re.compile(PARTITION + r":states:::aws-sdk:([a-z0-9]+):(\w+)(\.\w+(?::\d+)?)?")
OPTIMIZED = re.compile(PARTITION + r":states:::([a-z0-9-]+):(\w+)(\.\w+(?::\d+)?)?")
# What CreateActivity does not take in a name (API reference).
NOT_IN_A_NAME = r"\s<>{}\[\]?*\"#%\\^|~`$&,;:/\x00-\x1f\x7f-\x9f\ufffe\uffff\U0010ffff"
ACTIVITY = re.compile(
    PARTITION + rf":states:[a-z0-9-]+:\d{{12}}:activity:([^{NOT_IN_A_NAME}]+)"
)
HTTP = re.compile(PARTITION + r":states:::http:invoke")
FUNCTION = re.compile(
    PARTITION
    + r":lambda:[a-z0-9-]+:\d{12}:function:([\w-]+)"
    + r"(:(?:[\w-]+|\$LATEST(?:\.PUBLISHED)?))?"
)
PATTERNS = {"", ".sync", ".sync:2", ".waitForTaskToken"}

# Step Functions names SDK services after the AWS SDK for Java. These differ
# from botocore's names by more than hyphens.
SERVICES = {
    "applicationdiscovery": "discovery",
    "cloudwatchlogs": "logs",
    "cognitoidentityprovider": "cognito-idp",
    "costandusagereport": "cur",
    "costexplorer": "ce",
    "databasemigration": "dms",
    "directory": "ds",
    "directoryservicedata": "ds-data",
    "elasticloadbalancing": "elb",
    "elasticloadbalancingv2": "elbv2",
    "elasticsearch": "es",
    "eventbridge": "events",
    "iotjobsdataplane": "iot-jobs-data",
    "lexmodelsv2": "lexv2-models",
    "lexruntimev2": "lexv2-runtime",
    "marketplacemetering": "meteringmarketplace",
    "migrationhub": "mgh",
    "serverlessapplicationrepository": "serverlessrepo",
    "sfn": "stepfunctions",
    # An optimized integration.
    "states": "stepfunctions",
}

# botocore's names, without hyphens, that SDK integrations spell otherwise,
# and the name of the optimized Step Functions integration.
RENAMED = {
    **{
        botocore.replace("-", ""): java
        for java, botocore in SERVICES.items()
        if java != "states"
    },
    "states": "sfn",
}

HTTP_REQUIRED = frozenset({"ApiEndpoint", "Method"})
HTTP_ARGUMENTS = HTTP_REQUIRED | {
    "Authentication",
    "InvocationConfig",
    "Headers",
    "QueryParameters",
    "RequestBody",
    "Transform",
}
HTTP_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"}
HTTP_RESULT = Type(
    frozenset({OBJECT}),
    fields=(
        ("Headers", of(OBJECT)),
        ("ResponseBody", None),
        ("StatusCode", of(NUMBER)),
        ("StatusText", of(STRING)),
    ),
)


class ResourceError(ValueError):
    pass


@dataclass(frozen=True)
class Integration:
    """name is the base of the state name for a task() on a line of its own.
    required and allowed are Arguments keys; allowed is None when the keys
    cannot be checked. arguments is the type of the Arguments, whose fields
    are the keys at each level, and result the type of $states.result."""

    kind: str
    name: str
    pattern: str = ""
    required: frozenset[str] = frozenset()
    allowed: frozenset[str] | None = None
    result: Type | None = None
    arguments: Type | None = None


@dataclass(frozen=True)
class Operation:
    """An operation of a service, as the ARN of an SDK or an optimized
    integration names it."""

    kind: str
    service: str
    action: str
    pattern: str


def called(resource: str) -> Integration | Operation | ResourceError:
    """What a resource ARN calls: an operation, whose model says the rest, or
    an integration with nothing more to look up."""
    if "${" in resource:
        # A definition substitution, filled in when the machine is deployed.
        return Integration("substituted", "task")
    if match := SDK.fullmatch(resource):
        service, action, pattern = match.group(1), match.group(2), match.group(3) or ""
        if pattern not in {"", ".waitForTaskToken"}:
            return ResourceError(
                f"SDK integrations support only .waitForTaskToken, not {pattern}"
            )
        renamed = renamed_service(service, "arn:aws:states:::aws-sdk:", f":{action}")
        return renamed or Operation("sdk", service, action, pattern)
    if HTTP.fullmatch(resource):
        return Integration(
            "http", "invoke", "", HTTP_REQUIRED, HTTP_ARGUMENTS, HTTP_RESULT
        )
    if match := OPTIMIZED.fullmatch(resource):
        service, action, pattern = match.group(1), match.group(2), match.group(3) or ""
        if pattern not in PATTERNS:
            return ResourceError(
                f"{pattern} is not an integration pattern; use .sync, .sync:2 "
                "or .waitForTaskToken"
            )
        return Operation("optimized", service, action, pattern)
    if match := ACTIVITY.fullmatch(resource):
        return Integration("activity", match.group(1))
    if match := FUNCTION.fullmatch(resource):
        return Integration("function", match.group(1))
    return ResourceError(
        "the resource is not a Task ARN; write one such as "
        '"arn:aws:states:::aws-sdk:dynamodb:getItem" or '
        '"arn:aws:states:::lambda:invoke"'
    )


def integration_of(
    kind: str, model: ServiceModel, action: str, pattern: str
) -> Integration | None:
    """An SDK or an optimized integration with an action of a service, or None
    where the model has no such action."""
    name = operation_names(model).get(action)
    if name is None:
        return None
    operation = model.operation_model(name)
    return Integration(
        kind,
        action,
        pattern,
        required(operation, kind),
        arguments(operation, kind),
        # With a pattern, the Task gives back another result than the call's.
        shape_type(operation.output_shape, 0, kind) if not pattern else None,
        shape_type(operation.input_shape, 0, kind),
    )


def sdk_integration(
    service: str, model: ServiceModel, action: str, pattern: str
) -> Integration | ResourceError:
    """An SDK integration, whose service has the model."""
    return integration_of("sdk", model, action, pattern) or ResourceError(
        f"{service} has no API action {action}{near(action, operation_names(model))}"
    )


def optimized_integration(
    model: ServiceModel | None, action: str, pattern: str
) -> Integration:
    """An optimized integration, whose service has the model, if any."""
    found = integration_of("optimized", model, action, pattern) if model else None
    # Optimized integrations with actions of their own, such as
    # apigateway:invoke, have nothing in botocore to check against.
    return found or Integration("optimized", action, pattern)


def ids_of(service_ids: Mapping[str, str]) -> dict[str, str]:
    """The names of the services by what an ARN may name each as, given the
    service ID of each."""
    return {
        key: name
        for name, service_id in service_ids.items()
        for key in service_id_keys(service_id)
    }


def near(name: str, names: Iterable[str]) -> str:
    """The names a wrong one may stand for, as the end of its message."""
    close = difflib.get_close_matches(name, names, n=3)
    return f"; did you mean {' or '.join(close)}?" if close else ""


def no_service(service: str, names: Iterable[str]) -> ResourceError:
    """The error for a service that is none of names."""
    return ResourceError(
        f"no AWS SDK service is named {service}{near(service, sorted(names))} (the "
        "name is lowercase without hyphens, such as dynamodb; a service newer "
        "than the installed botocore needs an update)"
    )


def renamed_service(service: str, before: str, after: str) -> ResourceError | None:
    """The error for a name of botocore's that SDK integrations spell
    otherwise, or None. before and after are what is written around it."""
    if service not in RENAMED:
        return None
    return ResourceError(
        f"SDK integrations name the service {RENAMED[service]}, not "
        f"{service}: {before}{RENAMED[service]}{after}"
    )


def arn_service(name: str) -> str:
    """A service as Python spells it after aws.sdk. or aws.optimized.: a _
    after a Python keyword, lambda_ for lambda, is dropped."""
    if keyword.iskeyword(name.removesuffix("_")):
        return name.removesuffix("_")
    return name


def sdk_service_name(name: str, rest: str) -> str | ResourceError:
    """The service of aws.sdk.<name>.<rest>, as its ARN names it."""
    service = arn_service(name)
    return renamed_service(service, "aws.sdk.", f".{rest}") or service


def optimized_resource(service: str, operation: str) -> str | ResourceError:
    """The resource ARN of aws.optimized.<service>.<operation>(...), the
    service as arn_service gives it. There is no model to look the operation up
    in, so its words are joined in camelCase."""
    if not (
        re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", service)
        and re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", operation)
    ):
        return ResourceError(
            "an optimized integration is aws.optimized.<service>.<operation> "
            "in lowercase, with _ between words and for a hyphen: "
            "aws.optimized.states.start_execution"
        )
    head, *rest = operation.split("_")
    action = head + "".join(word.capitalize() for word in rest)
    return f"arn:aws:states:::{service.replace('_', '-')}:{action}"


def sdk_resource(
    service: str, model: ServiceModel, operation: str
) -> str | ResourceError:
    """The resource ARN of aws.sdk.<service>.<operation>(...), the service as
    arn_service gives it and the operation as botocore's snake_case name for
    its action."""
    operations = {xform_name(name): name for name in model.operation_names}
    if operation not in operations:
        return ResourceError(
            f"{service} has no operation {operation}"
            f"{near(operation, sorted(operations))}"
        )
    action = action_of(operations[operation])
    return f"arn:aws:states:::aws-sdk:{service}:{action}"


def java_error(service: str, model: ServiceModel, name: str) -> str | ResourceError:
    """The error name an SDK integration reports for an exception of its
    service, such as DynamoDb.ConditionalCheckFailedException: the class the
    AWS SDK for Java gives it, after the service's name in that SDK. An error
    the model does not list is the service's own, DynamoDb.DynamoDbException."""
    prefix = java_service_name(model.service_id)
    renamed = JAVA_RENAMED_ERRORS.get(model.service_name, {})
    names = {
        java_exception_name(renamed.get(shape.name, shape.name), prefix)
        for shape in model.error_shapes
    } | {prefix + "Exception"}
    if name not in names:
        return ResourceError(
            f"{service} has no error {name}{near(name, sorted(names))}"
        )
    return f"{prefix}.{name}"


# Error shapes the AWS SDK for Java renames, by botocore's service name.
JAVA_RENAMED_ERRORS = {
    "elb": {
        "AccessPointNotFoundException": "LoadBalancerNotFoundException",
        "DuplicateAccessPointNameException": "DuplicateLoadBalancerNameException",
        "InvalidEndPointException": "InvalidInstanceException",
        "TooManyAccessPointsException": "TooManyLoadBalancersException",
    },
    "marketplacecommerceanalytics": {
        "MarketplaceCommerceAnalyticsException": (
            "MarketplaceCommerceAnalyticsServiceException"
        ),
    },
}


def services_by_name(names: Iterable[str]) -> dict[str, str]:
    """The services SDK integrations name, each with its name in botocore,
    given the names of those: an ARN names one without its hyphens, or by a
    name of its own."""
    return {**{name.replace("-", ""): name for name in names}, **SERVICES}


def service_id_keys(service_id: str) -> tuple[str, str]:
    """What an ARN may name a service as, by its service ID, the name the SDK
    for Java derives its own from."""
    key = re.sub(r"[^a-z0-9]", "", service_id.lower())
    return key, key.removesuffix("service")


def java_words(name: str) -> list[str]:
    """The words of a name as the AWS SDK for Java splits them to case it."""
    name = re.sub(r"[^A-Za-z0-9]+", " ", name)
    name = re.sub(r"([^a-z]{2,})v([0-9]+)", r"\1 v\2 ", name)
    name = re.sub(r"([^A-Z]{2,})V([0-9]+)", r"\1 V\2 ", name)
    name = " ".join(re.split(r"(?<=[a-z])(?=[A-Z](?:[a-zA-Z]|[0-9]))", name))
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", name)
    name = re.sub(r"([0-9])([a-zA-Z])", r"\1 \2", name)
    return name.split()


def java_pascal(name: str) -> str:
    """PascalCase as the AWS SDK for Java writes it: DynamoDB is DynamoDb."""
    return "".join(word.lower().capitalize() for word in java_words(name))


def java_service_name(service_id: str) -> str:
    name = java_pascal(service_id)
    for prefix in ("amazon", "aws"):
        if name.lower().startswith(prefix):
            name = name[len(prefix) :]
    if name.lower().endswith("service"):
        name = name[: -len("service")]
    return name


def java_exception_name(shape: str, service: str) -> str:
    if shape.endswith("Fault"):
        name = java_pascal(shape.removesuffix("Fault")) + "Exception"
    elif shape.endswith("Exception"):
        name = java_pascal(shape)
    else:
        name = java_pascal(shape) + "Exception"
    # The service's own exception has this name.
    return "Default" + name if name == service + "Exception" else name


def operation_names(model: ServiceModel) -> dict[str, str]:
    return {action_of(name): name for name in model.operation_names}


def action_of(operation: str) -> str:
    """The action of an operation, as an SDK integration's ARN names it."""
    return operation[:1].lower() + operation[1:]


def pascal(member: str) -> str:
    """A member's name in an optimized integration: botocore's, with its first
    letter capitalized (awsvpcConfiguration is AwsvpcConfiguration, and BOOL
    stays BOOL; measured)."""
    return member[:1].upper() + member[1:]


def spelled(kind: str, member: str) -> str:
    """A member's name in an integration of a kind."""
    return sdk_member(member) if kind == "sdk" else pascal(member)


def sdk_member(member: str) -> str:
    """A member's name in an SDK integration, arguments and results alike: the
    AWS SDK for Java v2's, which lowercases the capitals the name starts with,
    all but the last of them when a lowercase letter follows, with its first
    letter capitalized. DBInstanceIdentifier is DbInstanceIdentifier, ACL is
    Acl, BOOL is Bool, and MultiAZ stays MultiAZ (measured)."""
    run = len(member) - len(member.lstrip(string.ascii_uppercase))
    if run == len(member):
        lowered = member.lower()
    elif run > 1 and member[run].islower():
        lowered = member[: run - 1].lower() + member[run - 1 :]
    else:
        lowered = member[:run].lower() + member[run:]
    return lowered[:1].upper() + lowered[1:]


def required(operation: OperationModel, kind: str) -> frozenset[str]:
    """Required Arguments keys, idempotency tokens included: Step Functions
    does not fill them in as the SDKs do."""
    shape = operation.input_shape
    if shape is None:
        return frozenset()
    return frozenset(spelled(kind, name) for name in shape.required_members)


def arguments(operation: OperationModel, kind: str) -> frozenset[str]:
    """Arguments keys, which Step Functions writes in PascalCase."""
    shape = operation.input_shape
    members = shape.members if shape else ()
    return frozenset(spelled(kind, name) for name in members)


def shape_type(shape: Shape | None, depth: int, kind: str) -> Type | None:
    """The JSON type of a botocore shape, its members spelled as an
    integration of a kind spells them. Blobs and timestamps are left unknown, and
    recursive shapes stop after a few levels."""
    if shape is None or depth > 6:
        return None
    if isinstance(shape, StructureShape):
        return Type(
            frozenset({OBJECT}),
            fields=tuple(
                (spelled(kind, name), shape_type(member, depth + 1, kind))
                for name, member in shape.members.items()
            ),
        )
    if isinstance(shape, ListShape):
        return of(ARRAY, items=shape_type(shape.member, depth + 1, kind))
    if isinstance(shape, MapShape):
        return of(OBJECT, values=shape_type(shape.value, depth + 1, kind))
    scalar = {
        "string": STRING,
        "integer": NUMBER,
        "long": NUMBER,
        "float": NUMBER,
        "double": NUMBER,
        "boolean": BOOLEAN,
    }.get(shape.type_name)
    return of(scalar) if scalar else None
