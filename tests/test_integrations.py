"""How AWS services, operations, members and errors are named in a Task, asked
of every one of some services' botocore models."""

import itertools
import re

import pytest
from botocore import xform_name
from botocore.model import ServiceModel

from sfnx.integrations import (
    RENAMED,
    ResourceError,
    integration,
    java_exception_name,
    java_service_name,
    operation_resource,
    sdk_error,
    sdk_member,
    sdk_service,
)
from sfnx.jsontypes import Type

# Services as aws.sdk and aws.optimized spell them, whose names, IDs and
# models differ from one another in every way there is.
SDK = ["dynamodb", "sqs", "sfn", "s3", "rds", "lambda_", "sns", "cloudwatchlogs"]
SDK += ["eventbridge", "elasticloadbalancing", "elasticache", "databasemigration"]
PATTERNS = ["", ".waitForTaskToken", ".sync", ".sync:2"]


def model_of(service: str) -> ServiceModel:
    return sdk_service(service.removesuffix("_"), "{}")


@pytest.mark.parametrize("service", SDK)
def test_an_sdk_operation_is_the_arn_of_its_action(service):
    for action in model_of(service).operation_names:
        resource = operation_resource("sdk", service, xform_name(action))
        head, _, named = resource.rpartition(":")
        assert head == f"arn:aws:states:::aws-sdk:{service.removesuffix('_')}"
        assert named[0].islower()
        assert named[0].upper() + named[1:] == action


@pytest.mark.parametrize("service", SDK)
def test_an_sdk_action_takes_the_members_of_its_model(service):
    model = model_of(service)
    for action in model.operation_names:
        named = action[0].lower() + action[1:]
        resource = f"arn:aws:states:::aws-sdk:{service.removesuffix('_')}:{named}"
        found = integration(resource)
        assert (found.kind, found.name, found.pattern) == ("sdk", named, "")
        shape = model.operation_model(action).input_shape
        members = shape.members if shape else {}
        needed = shape.required_members if shape else []
        # Which letters are capitals is what sdk_member's own test says.
        assert found.allowed is not None
        assert sorted(map(str.lower, found.allowed)) == sorted(map(str.lower, members))
        assert sorted(map(str.lower, found.required)) == sorted(map(str.lower, needed))
        # The token pattern changes only what the Task gives back.
        waiting = integration(resource + ".waitForTaskToken")
        assert (waiting.required, waiting.allowed) == (found.required, found.allowed)
        assert waiting.result is None
        for pattern in [".sync", ".sync:2"]:
            with pytest.raises(ResourceError, match="support only .waitForTaskToken"):
                integration(resource + pattern)


@pytest.mark.parametrize(
    "service, name",
    [("dynamodb", "dynamodb"), ("sqs", "sqs"), ("sns", "sns"), ("sfn", "states")],
)
def test_an_optimized_action_takes_the_model_s_own_spelling(service, name):
    """Measured: an optimized putItem takes BOOL and rejects Bool, which an
    SDK integration takes."""
    model = model_of(service)
    for action in model.operation_names:
        resource = f"arn:aws:states:::{name}:{action[0].lower()}{action[1:]}"
        found = {p: integration(resource + p) for p in PATTERNS}
        assert {f.kind for f in found.values()} == {"optimized"}
        assert [f.pattern for f in found.values()] == PATTERNS
        shape = model.operation_model(action).input_shape
        members = {m[0].upper() + m[1:] for m in shape.members}
        assert found[""].allowed == members
        assert len(found[""].required) == len(shape.required_members)
        assert found[""].required <= members
        with pytest.raises(ResourceError, match="is not an integration pattern"):
            integration(resource + ".wait")


def test_the_words_of_an_optimized_operation_are_joined_in_camel_case():
    words = ["start", "job2", "db", "x"]
    names = {
        "lambda_": "lambda",
        "emr_containers": "emr-containers",
        "http": "http",
        "aws_batch_2": "aws-batch-2",
    }
    for size in range(1, 4):
        for picked in itertools.product(words, repeat=size):
            for service, written in names.items():
                resource = operation_resource("optimized", service, "_".join(picked))
                head, _, action = resource.rpartition(":")
                assert head == f"arn:aws:states:::{written}"
                assert action.lower() == "".join(picked)
                capitals = [i for i, c in enumerate(action) if c.isupper()]
                starts = itertools.accumulate(len(word) for word in picked[:-1])
                assert capitals == list(starts)
    bad = ["Invoke", "startExecution", "start-job", "_start", "start__job", "start_"]
    bad += ["", "開始", "a.b", "a:b", "1st"]
    for wrong in bad:
        with pytest.raises(ResourceError, match="in lowercase, with _ between words"):
            operation_resource("optimized", "lambda_", wrong)
    for wrong in ["Lambda", "emr-containers", "a__b", "", "a:b"]:
        with pytest.raises(ResourceError, match="in lowercase, with _ between words"):
            operation_resource("optimized", wrong, "invoke")


ONE_WAY = [(right, wrong) for wrong, right in RENAMED.items()]


@pytest.mark.parametrize("right, wrong", ONE_WAY)
def test_an_operation_of_a_service_named_otherwise_says_what_to_write(right, wrong):
    with pytest.raises(ResourceError) as raised:
        operation_resource("sdk", wrong, "list_x")
    said = f"name the service {right}, not {wrong}: aws.sdk.{right}.list_x"
    assert said in str(raised.value)


@pytest.mark.parametrize("right, wrong", ONE_WAY)
def test_an_error_of_a_service_named_otherwise_says_what_to_write(right, wrong):
    with pytest.raises(ResourceError) as raised:
        sdk_error(wrong, "XException")
    said = f"name the service {right}, not {wrong}: aws.sdk.{right}.errors.XException"
    assert said in str(raised.value)


@pytest.mark.parametrize("right, wrong", ONE_WAY)
def test_an_arn_of_a_service_named_otherwise_says_what_to_write(right, wrong):
    with pytest.raises(ResourceError) as raised:
        integration(f"arn:aws:states:::aws-sdk:{wrong}:listX")
    arn = f"arn:aws:states:::aws-sdk:{right}:listX"
    assert f"name the service {right}, not {wrong}: {arn}" in str(raised.value)


def misspelled(name: str) -> list[str]:
    """The name without one of its letters, and with one twice."""
    middle = len(name) // 2
    return [name[:middle] + name[middle + 1 :], name[:middle] + name[middle - 1 :]]


def suggested(message: str, start: str) -> list[str]:
    assert message.startswith(start), message
    found = re.fullmatch(r"; did you mean (.*)\?", message.removeprefix(start))
    assert found, message
    return found[1].split(" or ")


NEAR = ["dynamodb", "sqs", "sfn", "lambda_", "sns"]


@pytest.mark.parametrize("service", NEAR)
def test_a_misspelled_operation_is_refused_with_operations_that_exist(service):
    said = service.removesuffix("_")
    names = [xform_name(n) for n in model_of(service).operation_names]
    for name in names:
        for wrong in misspelled(name):
            if wrong not in names:
                with pytest.raises(ResourceError) as raised:
                    operation_resource("sdk", service, wrong)
                near = suggested(str(raised.value), f"{said} has no operation {wrong}")
                assert name in near and set(near) <= set(names)
    with pytest.raises(ResourceError, match=f"^{said} has no operation zzz$"):
        operation_resource("sdk", service, "zzz")


@pytest.mark.parametrize("service", NEAR)
def test_a_misspelled_action_is_refused_with_actions_that_exist(service):
    said = service.removesuffix("_")
    names = [n[0].lower() + n[1:] for n in model_of(service).operation_names]
    for name in names:
        for wrong in misspelled(name):
            if wrong not in names:
                with pytest.raises(ResourceError) as raised:
                    integration(f"arn:aws:states:::aws-sdk:{said}:{wrong}")
                near = suggested(str(raised.value), f"{said} has no API action {wrong}")
                assert name in near and set(near) <= set(names)


def test_a_service_that_is_not_there_is_refused_with_near_ones():
    for service in ["dynamodb", "kinesis", "secretsmanager"]:
        for wrong in misspelled(service):
            with pytest.raises(ResourceError) as raised:
                operation_resource("sdk", wrong, "list_x")
            message = str(raised.value)
            assert message.startswith(f"no AWS SDK service is named {wrong}; did you")
            assert service in message.partition("?")[0]
    with pytest.raises(ResourceError, match=r"named zzzzzz \(the name is lowercase"):
        operation_resource("sdk", "zzzzzz", "list_x")


def test_what_is_not_the_arn_of_a_task_is_refused():
    account = "us-east-1:123456789012"
    good = {
        f"arn:aws:states:{account}:activity:my-act_1": ("activity", "my-act_1"),
        f"arn:aws:lambda:{account}:function:charge": ("function", "charge"),
        f"arn:aws:lambda:{account}:function:charge:live": ("function", "charge"),
        "arn:aws:states:::http:invoke": ("http", "invoke"),
        "arn:aws:states:::apigateway:invoke": ("optimized", "invoke"),
        "arn:aws:states:::emr-containers:startJobRun.sync": (
            "optimized",
            "startJobRun",
        ),
        "${Arn}": ("substituted", "task"),
        "arn:aws:states:::aws-sdk:${Service}:list": ("substituted", "task"),
    }
    for arn, (kind, name) in good.items():
        for partition in ["aws", "aws-cn", "aws-us-gov"]:
            found = integration(arn.replace("arn:aws:", f"arn:{partition}:"))
            assert (found.kind, found.name) == (kind, name)
        if kind != "substituted":
            for wrong in [
                f" {arn}",
                f"{arn} ",
                arn.replace("arn", "ARN"),
                f"{arn}:x:y",
            ]:
                with pytest.raises(ResourceError):
                    integration(wrong)
    for wrong in ["", "charge", "arn:aws:s3:::bucket", "arn:aws:states:::lambda"]:
        with pytest.raises(ResourceError, match="is not a Task ARN; write one such"):
            integration(wrong)


# What Step Functions takes in an SDK integration (TestState; measured).
MEASURED_MEMBERS = {
    "DBInstanceIdentifier": "DbInstanceIdentifier",
    "CACertificateIdentifier": "CaCertificateIdentifier",
    "ACL": "Acl",
    "SSEKMSKeyId": "SsekmsKeyId",
    "SSECustomerKeyMD5": "SseCustomerKeyMD5",
    "BOOL": "Bool",
    "SS": "Ss",
    "S": "S",
    "MultiAZ": "MultiAZ",
    "QueueOwnerAWSAccountId": "QueueOwnerAWSAccountId",
    "S3Bucket": "S3Bucket",
    "awsvpcConfiguration": "AwsvpcConfiguration",
    "restApiId": "RestApiId",
    "TableName": "TableName",
}


def test_a_member_is_spelled_with_one_capital_before_its_first_word_ends():
    members = set(MEASURED_MEMBERS)
    for service in SDK:
        model = model_of(service)
        for name in model.shape_names:
            members |= set(getattr(model.shape_for(name), "members", ()))
    assert len(members) > 1000
    for member in members:
        spelled = sdk_member(member)
        assert spelled == MEASURED_MEMBERS.get(member, spelled)
        # Only the case changes, and only in the capitals it starts with.
        assert spelled.lower() == member.lower()
        assert spelled[0].isupper()
        start = re.match(r"[A-Z]*", member)[0]
        assert spelled[len(start) or 1 :] == member[len(start) or 1 :]
        # A word follows its own capital, and no run of capitals is left.
        assert not re.match(r"[A-Z]{3}|[A-Z]{2}$", spelled)
        assert sdk_member(spelled) == spelled


# The service in an error name Step Functions reported (TestState, measured on
# 2026-09-24), and the names the AWS SDK for Java gives others.
MEASURED_SERVICES = {
    "DynamoDB": "DynamoDb",
    "SQS": "Sqs",
    "SFN": "Sfn",
    "S3": "S3",
    "CloudWatch Logs": "CloudWatchLogs",
    "EventBridge": "EventBridge",
    "RDS": "Rds",
    "EC2": "Ec2",
    "ElastiCache": "ElastiCache",
    "API Gateway": "ApiGateway",
    "Lambda": "Lambda",
    "Database Migration Service": "DatabaseMigration",
    "Elastic Load Balancing v2": "ElasticLoadBalancingV2",
    "Lex Models V2": "LexModelsV2",
    "AWSHealth": "Health",
    "Amazon Q": "Q",
}
SHAPES = {
    "ConditionalCheckFailedException": "ConditionalCheckFailedException",
    "QueueDoesNotExist": "QueueDoesNotExistException",
    "DBInstanceNotFoundFault": "DbInstanceNotFoundException",
    "AWSOrganizationsNotInUseException": "AwsOrganizationsNotInUseException",
    "KMSInvalidStateException": "KmsInvalidStateException",
    # The service's own exception keeps this name.
    "DynamoDbException": "DefaultDynamoDbException",
}


def test_a_service_is_named_as_java_cases_its_words():
    ids = {i: java_service_name(i) for i in MEASURED_SERVICES}
    assert ids == MEASURED_SERVICES
    for service in SDK:
        service_id = str(model_of(service).service_id)
        name = java_service_name(service_id)
        # An acronym is a word: one capital, then lowercase.
        assert re.fullmatch(r"([A-Z][a-z0-9]*)+", name)
        assert not re.search(r"[A-Z]{2}[a-z]", name)
        written = re.sub(r"[^a-z0-9]", "", service_id.lower())
        assert written.removesuffix("service").endswith(name.lower())


def test_an_error_is_named_as_java_cases_its_words():
    assert {s: java_exception_name(s, "DynamoDb") for s in SHAPES} == SHAPES
    for service in SDK:
        for shape in model_of(service).error_shapes:
            error = java_exception_name(shape.name, "None of these")
            assert re.fullmatch(r"([A-Z][a-z0-9]*)+Exception", error)
            stem = re.sub(r"(Fault|Exception)$", "", shape.name)
            assert re.sub(r"[^a-z0-9]", "", stem.lower()) in error.lower()
            assert java_exception_name(error, "None of these") == error


# Names Step Functions reported in TestState on 2026-09-24, and others the AWS
# SDK for Java gives.
MEASURED_ERRORS = {
    ("dynamodb", "ConditionalCheckFailedException"): "DynamoDb",
    ("dynamodb", "DynamoDbException"): "DynamoDb",
    ("sqs", "QueueDoesNotExistException"): "Sqs",
    ("sfn", "InvalidArnException"): "Sfn",
    ("s3", "NoSuchBucketException"): "S3",
    ("cloudwatchlogs", "AccessDeniedException"): "CloudWatchLogs",
    ("eventbridge", "AccessDeniedException"): "EventBridge",
    ("rds", "RdsException"): "Rds",
    ("rds", "DbInstanceNotFoundException"): "Rds",
    ("ec2", "Ec2Exception"): "Ec2",
    ("elasticache", "ElastiCacheException"): "ElastiCache",
    ("apigateway", "ApiGatewayException"): "ApiGateway",
    ("lambda_", "LambdaException"): "Lambda",
    ("lambda_", "Ec2AccessDeniedException"): "Lambda",
    ("elasticloadbalancing", "LoadBalancerNotFoundException"): "ElasticLoadBalancing",
}


def test_an_error_is_its_service_and_its_name():
    for (service, name), prefix in MEASURED_ERRORS.items():
        assert sdk_error(service, name) == f"{prefix}.{name}"
        # The name of the shape in the model, or no name of an error at all.
        for wrong in [name.removesuffix("Exception"), name + "s", "Zzz", ""]:
            with pytest.raises(ResourceError, match=f"has no error {wrong}(;|$)"):
                sdk_error(service, wrong)


def depth(declared: Type | None) -> int:
    if declared is None:
        return 0
    inner = [declared.items, declared.values, *dict(declared.fields or ()).values()]
    return 1 + max(map(depth, inner))


def test_a_result_that_holds_itself_is_typed_to_a_bounded_depth():
    """An attribute of DynamoDB is a list or a map of attributes."""
    found = integration("arn:aws:states:::aws-sdk:dynamodb:getItem")
    assert found.result is not None
    assert 5 < depth(found.result) < 10
    item = found.result.field("Item")
    assert item is not None and item.values is not None
    assert item.values.field("Bool").kind == "boolean"
    assert item.values.field("S").kind == "string"
    # The bytes of a blob are given as JSONata cannot type them.
    assert item.values.field("B") is None
