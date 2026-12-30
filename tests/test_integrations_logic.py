"""What the ARN of a Task calls, and how AWS services, operations, members and
errors are named in one. The names marked as measured are what Step Functions
took, or reported, in TestState."""

from collections.abc import Mapping, Sequence

import pytest
from botocore.model import ServiceModel

from sfnx.integrations_logic import (
    Integration,
    Operation,
    action_of,
    arguments,
    arn_service,
    called,
    ids_of,
    integration_of,
    java_error,
    java_exception_name,
    java_pascal,
    java_service_name,
    java_words,
    near,
    no_service,
    operation_names,
    optimized_integration,
    optimized_resource,
    pascal,
    renamed_service,
    required,
    sdk_integration,
    sdk_member,
    sdk_resource,
    sdk_service_name,
    service_id_keys,
    services_by_name,
    shape_type,
    spelled,
)
from sfnx.jsontypes_logic import ARRAY, BOOLEAN, NUMBER, OBJECT, STRING, Type, of
from tests.tables import BOOL, NUM, TEXT


def service(
    service_id: str = "DynamoDB",
    name: str = "dynamodb",
    errors: Sequence[str] = (),
    shapes: Mapping[str, object] | None = None,
) -> ServiceModel:
    """A service model as botocore reads one from its files: DoIt takes In and
    gives Out, GetDBItem takes In and gives nothing, and Bare neither takes nor
    gives anything."""
    exception = {"type": "structure", "members": {}, "exception": True}
    described = {
        "metadata": {"serviceId": service_id},
        "operations": {
            "DoIt": {
                "name": "DoIt",
                "http": {},
                "input": {"shape": "In"},
                "output": {"shape": "Out"},
                "errors": [{"shape": error} for error in errors],
            },
            "GetDBItem": {"name": "GetDBItem", "http": {}, "input": {"shape": "In"}},
            "Bare": {"name": "Bare", "http": {}},
        },
        "shapes": {
            "In": {
                "type": "structure",
                "required": ["DBName", "token"],
                "members": {
                    "DBName": {"shape": "Text"},
                    "BOOL": {"shape": "Flag"},
                    # The SDKs fill it in, and Step Functions does not.
                    "token": {"shape": "Text", "idempotencyToken": True},
                },
            },
            "Out": {"type": "structure", "members": {"ACL": {"shape": "Text"}}},
            "Text": {"type": "string"},
            "Flag": {"type": "boolean"},
            **dict.fromkeys(errors, exception),
            **(shapes or {}),
        },
    }
    return ServiceModel(described, name)


SERVICE = service()
SERVICES = {"kinesis": "kinesis", "dynamodb": "dynamodb"}
NAMES = ["sqs", "emr-containers"]
# A structure, a list, a map and each scalar of botocore's models, and one that
# holds itself, as an attribute of DynamoDB does.
SHAPES = service(
    shapes={
        "Whole": {"type": "integer"},
        "Long": {"type": "long"},
        "Float": {"type": "float"},
        "Double": {"type": "double"},
        "Blob": {"type": "blob"},
        "Time": {"type": "timestamp"},
        "List": {"type": "list", "member": {"shape": "Out"}},
        "Map": {
            "type": "map",
            "key": {"shape": "Text"},
            "value": {"shape": "List"},
        },
        "Self": {"type": "list", "member": {"shape": "Self"}},
    }
)
IN_SDK = Type(
    frozenset({OBJECT}), fields=(("DbName", TEXT), ("Bool", BOOL), ("Token", TEXT))
)
IN_OPTIMIZED = Type(
    frozenset({OBJECT}), fields=(("DBName", TEXT), ("BOOL", BOOL), ("Token", TEXT))
)
OUT_SDK = Type(frozenset({OBJECT}), fields=(("Acl", TEXT),))
OUT_OPTIMIZED = Type(frozenset({OBJECT}), fields=(("ACL", TEXT),))
DO_IT = Integration(
    "sdk",
    "doIt",
    "",
    frozenset({"DbName", "Token"}),
    frozenset({"DbName", "Bool", "Token"}),
    OUT_SDK,
    IN_SDK,
)
WAITING = Integration(
    "sdk",
    "doIt",
    ".waitForTaskToken",
    frozenset({"DbName", "Token"}),
    frozenset({"DbName", "Bool", "Token"}),
    None,
    IN_SDK,
)
DO_IT_OPTIMIZED = Integration(
    "optimized",
    "doIt",
    "",
    frozenset({"DBName", "Token"}),
    frozenset({"DBName", "BOOL", "Token"}),
    OUT_OPTIMIZED,
    IN_OPTIMIZED,
)


@pytest.mark.parametrize(
    ("resource", "expected"),
    [
        (
            "arn:aws:states:::aws-sdk:dynamodb:getItem",
            Operation("sdk", "dynamodb", "getItem", ""),
        ),
        (
            "arn:aws:states:::aws-sdk:ecs:runTask.waitForTaskToken",
            Operation("sdk", "ecs", "runTask", ".waitForTaskToken"),
        ),
        (
            "arn:aws:states:::sqs:sendMessage",
            Operation("optimized", "sqs", "sendMessage", ""),
        ),
        (
            "arn:aws:states:::emr-containers:startJobRun.sync",
            Operation("optimized", "emr-containers", "startJobRun", ".sync"),
        ),
        (
            "arn:aws:states:::states:startExecution.sync:2",
            Operation("optimized", "states", "startExecution", ".sync:2"),
        ),
        (
            "arn:aws:states:::sqs:sendMessage.waitForTaskToken",
            Operation("optimized", "sqs", "sendMessage", ".waitForTaskToken"),
        ),
        # Every partition.
        (
            "arn:aws-cn:states:::sqs:sendMessage",
            Operation("optimized", "sqs", "sendMessage", ""),
        ),
        (
            "arn:aws-us-gov:states:::aws-sdk:s3:getObject",
            Operation("sdk", "s3", "getObject", ""),
        ),
        (
            "arn:aws-iso-b:states:us-isob-east-1:123456789012:activity:review",
            Integration("activity", "review"),
        ),
        (
            "arn:aws:states:us-east-1:123456789012:activity:my-act_1.é+=@!'()",
            Integration("activity", "my-act_1.é+=@!'()"),
        ),
        (
            "arn:aws:lambda:us-east-1:123456789012:function:charge",
            Integration("function", "charge"),
        ),
        (
            "arn:aws:lambda:us-east-1:123456789012:function:my-f_1:live-1",
            Integration("function", "my-f_1"),
        ),
        (
            "arn:aws:lambda:us-east-1:123456789012:function:charge:$LATEST",
            Integration("function", "charge"),
        ),
        (
            "arn:aws:lambda:us-east-1:123456789012:function:charge:$LATEST.PUBLISHED",
            Integration("function", "charge"),
        ),
        # A call of an HTTP API, with the arguments and the result its page lists.
        (
            "arn:aws:states:::http:invoke",
            Integration(
                "http",
                "invoke",
                "",
                frozenset({"ApiEndpoint", "Method"}),
                frozenset(
                    {
                        "ApiEndpoint",
                        "Method",
                        "Authentication",
                        "InvocationConfig",
                        "Headers",
                        "QueryParameters",
                        "RequestBody",
                        "Transform",
                    }
                ),
                Type(
                    frozenset({OBJECT}),
                    fields=(
                        ("Headers", of(OBJECT)),
                        ("ResponseBody", None),
                        ("StatusCode", NUM),
                        ("StatusText", TEXT),
                    ),
                ),
            ),
        ),
        # What the deployment fills in, the whole or a part.
        ("${Arn}", Integration("substituted", "task")),
        (
            "arn:aws:states:::aws-sdk:${Service}:list",
            Integration("substituted", "task"),
        ),
    ],
)
def test_called(resource, expected):
    assert called(resource) == expected


NO_ARN = (
    "the resource is not a Task ARN; write one such as"
    ' "arn:aws:states:::aws-sdk:dynamodb:getItem" or "arn:aws:states:::lambda:invoke"'
)


@pytest.mark.parametrize(
    ("resource", "expected"),
    [
        ("", NO_ARN),
        ("charge", NO_ARN),
        ("arn:aws:s3:::bucket", NO_ARN),
        ("arn:aws:states:::lambda", NO_ARN),
        ("arn:aws:states:::lambda:invoke ", NO_ARN),
        ("ARN:aws:states:::lambda:invoke", NO_ARN),
        ("arn:aws-:states:::lambda:invoke", NO_ARN),
        ("arn:awscn:states:::lambda:invoke", NO_ARN),
        ("arn:azure:states:::lambda:invoke", NO_ARN),
        ("arn:aws:lambda:us-east-1:123456789012:function:charge:", NO_ARN),
        ("arn:aws:lambda:us-east-1:123456789012:function:charge:$latest", NO_ARN),
        ("arn:aws:lambda:us-east-1:123456789012:function:charge:$LATEST.", NO_ARN),
        ("arn:aws:lambda:us-east-1:12345678901:function:charge", NO_ARN),
        # CreateActivity takes no space, bracket, wildcard, special or control
        # character in a name.
        ("arn:aws:states:us-east-1:123456789012:activity:", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:a b", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:a<b", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:a*", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:a:b", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:a/b", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:a\x1f", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:a\x9f", NO_ARN),
        ("arn:aws:states:us-east-1:123456789012:activity:\uffff", NO_ARN),
        (
            "arn:aws:states:::aws-sdk:ecs:runTask.sync",
            "SDK integrations support only .waitForTaskToken, not .sync",
        ),
        (
            "arn:aws:states:::ecs:runTask.wait",
            (
                ".wait is not an integration pattern; use .sync, .sync:2 or"
                " .waitForTaskToken"
            ),
        ),
        (
            "arn:aws:states:::aws-sdk:logs:getLogEvents",
            (
                "SDK integrations name the service cloudwatchlogs, not logs:"
                " arn:aws:states:::aws-sdk:cloudwatchlogs:getLogEvents"
            ),
        ),
    ],
)
def test_called_wrong(resource, expected):
    assert str(called(resource)) == expected


@pytest.mark.parametrize(
    ("kind", "action", "pattern", "expected"),
    [
        ("sdk", "doIt", "", DO_IT),
        # With a pattern, the Task gives another result than the call.
        ("sdk", "doIt", ".waitForTaskToken", WAITING),
        ("optimized", "doIt", "", DO_IT_OPTIMIZED),
        ("sdk", "bare", "", Integration("sdk", "bare", allowed=frozenset())),
        ("sdk", "DoIt", "", None),
        ("sdk", "other", "", None),
    ],
)
def test_integration_of(kind, action, pattern, expected):
    assert integration_of(kind, SERVICE, action, pattern) == expected


@pytest.mark.parametrize(
    ("action", "pattern", "expected"),
    [
        ("doIt", "", DO_IT),
        ("doIt", ".waitForTaskToken", WAITING),
    ],
)
def test_sdk_integration(action, pattern, expected):
    assert sdk_integration("dynamodb", SERVICE, action, pattern) == expected


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("doItt", "dynamodb has no API action doItt; did you mean doIt?"),
        ("zzz", "dynamodb has no API action zzz"),
    ],
)
def test_sdk_integration_not_there(action, expected):
    assert str(sdk_integration("dynamodb", SERVICE, action, "")) == expected


@pytest.mark.parametrize(
    ("model", "action", "pattern", "expected"),
    [
        (SERVICE, "doIt", "", DO_IT_OPTIMIZED),
        # An action the model does not have, or of a service without one.
        (SERVICE, "invoke", ".sync", Integration("optimized", "invoke", ".sync")),
        (None, "invoke", "", Integration("optimized", "invoke")),
    ],
)
def test_optimized_integration(model, action, pattern, expected):
    assert optimized_integration(model, action, pattern) == expected


@pytest.mark.parametrize(
    ("service_ids", "expected"),
    [
        (
            {"dms": "Database Migration Service", "s3": "S3"},
            {
                "databasemigrationservice": "dms",
                "databasemigration": "dms",
                "s3": "s3",
            },
        ),
        ({}, {}),
    ],
)
def test_ids_of(service_ids, expected):
    assert ids_of(service_ids) == expected


@pytest.mark.parametrize(
    ("name", "names", "expected"),
    [
        ("get_itm", ["get_item", "scan"], "; did you mean get_item?"),
        (
            "get_item",
            ["get_items", "got_item"],
            "; did you mean get_items or got_item?",
        ),
        # Three at most.
        (
            "aaaa",
            ["aaaab", "aaaac", "aaaad", "aaaae"],
            "; did you mean aaaae or aaaad or aaaac?",
        ),
        ("zzz", ["get_item", "scan"], ""),
        ("scan", [], ""),
    ],
)
def test_near(name, names, expected):
    assert near(name, names) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "dynamdb",
            (
                "no AWS SDK service is named dynamdb; did you mean dynamodb? (the name is"
                " lowercase without hyphens, such as dynamodb; a service newer than the"
                " installed botocore needs an update)"
            ),
        ),
        (
            "zzz",
            (
                "no AWS SDK service is named zzz (the name is lowercase without hyphens,"
                " such as dynamodb; a service newer than the installed botocore needs an"
                " update)"
            ),
        ),
    ],
)
def test_no_service(name, expected):
    assert str(no_service(name, SERVICES)) == expected


# Step Functions names a service after the AWS SDK for Java.
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "logs",
            (
                "SDK integrations name the service cloudwatchlogs, not logs:"
                " aws.sdk.cloudwatchlogs.x"
            ),
        ),
        (
            "dsdata",
            (
                "SDK integrations name the service directoryservicedata, not dsdata:"
                " aws.sdk.directoryservicedata.x"
            ),
        ),
        # Step Functions itself, whose optimized integration is states.
        (
            "stepfunctions",
            "SDK integrations name the service sfn, not stepfunctions: aws.sdk.sfn.x",
        ),
        (
            "states",
            "SDK integrations name the service sfn, not states: aws.sdk.sfn.x",
        ),
    ],
)
def test_renamed_service(name, expected):
    assert str(renamed_service(name, "aws.sdk.", ".x")) == expected


@pytest.mark.parametrize("name", ["cloudwatchlogs", "sfn", "dynamodb", ""])
def test_renamed_service_named_right(name):
    assert renamed_service(name, "aws.sdk.", ".x") is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("lambda_", "lambda"),
        ("import_", "import"),
        ("lambda", "lambda"),
        ("sqs", "sqs"),
        ("sqs_", "sqs_"),
        ("lambda__", "lambda__"),
        ("", ""),
    ],
)
def test_arn_service(name, expected):
    assert arn_service(name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("lambda_", "lambda"),
        ("dynamodb", "dynamodb"),
        (
            "logs",
            (
                "SDK integrations name the service cloudwatchlogs, not logs:"
                " aws.sdk.cloudwatchlogs.list(...)"
            ),
        ),
    ],
)
def test_sdk_service_name(name, expected):
    assert str(sdk_service_name(name, "list(...)")) == expected


NOT_LOWERCASE = (
    "an optimized integration is aws.optimized.<service>.<operation> in lowercase, with"
    " _ between words and for a hyphen: aws.optimized.states.start_execution"
)


@pytest.mark.parametrize(
    ("service", "operation", "expected"),
    [
        ("lambda", "invoke", "arn:aws:states:::lambda:invoke"),
        ("states", "start_execution", "arn:aws:states:::states:startExecution"),
        (
            "emr_containers",
            "start_job_run2",
            "arn:aws:states:::emr-containers:startJobRun2",
        ),
        ("lambda", "startExecution", NOT_LOWERCASE),
        ("lambda", "start-job", NOT_LOWERCASE),
        ("lambda", "_start", NOT_LOWERCASE),
        ("lambda", "start__job", NOT_LOWERCASE),
        ("lambda", "start_", NOT_LOWERCASE),
        ("lambda", "1st", NOT_LOWERCASE),
        ("lambda", "開始", NOT_LOWERCASE),
        ("lambda", "", NOT_LOWERCASE),
        ("Lambda", "invoke", NOT_LOWERCASE),
        ("emr-containers", "invoke", NOT_LOWERCASE),
        ("a:b", "invoke", NOT_LOWERCASE),
        ("", "invoke", NOT_LOWERCASE),
    ],
)
def test_optimized_resource(service, operation, expected):
    assert str(optimized_resource(service, operation)) == expected


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        ("do_it", "arn:aws:states:::aws-sdk:dynamodb:doIt"),
        ("get_db_item", "arn:aws:states:::aws-sdk:dynamodb:getDBItem"),
        ("do_itt", "dynamodb has no operation do_itt; did you mean do_it?"),
        ("doIt", "dynamodb has no operation doIt; did you mean do_it?"),
        ("zzz", "dynamodb has no operation zzz"),
    ],
)
def test_sdk_resource(operation, expected):
    assert str(sdk_resource("dynamodb", SERVICE, operation)) == expected


@pytest.mark.parametrize(
    ("model", "name", "expected"),
    [
        # Measured.
        (
            service("DynamoDB", errors=["ConditionalCheckFailedException"]),
            "ConditionalCheckFailedException",
            "DynamoDb.ConditionalCheckFailedException",
        ),
        (
            service("SQS", errors=["QueueDoesNotExist"]),
            "QueueDoesNotExistException",
            "Sqs.QueueDoesNotExistException",
        ),
        (
            service("RDS", errors=["DBInstanceNotFoundFault"]),
            "DbInstanceNotFoundException",
            "Rds.DbInstanceNotFoundException",
        ),
        # An error the model does not list.
        (service("EC2"), "Ec2Exception", "Ec2.Ec2Exception"),
        # One that the SDK for Java renames.
        (
            service(
                "Elastic Load Balancing", "elb", errors=["AccessPointNotFoundException"]
            ),
            "LoadBalancerNotFoundException",
            "ElasticLoadBalancing.LoadBalancerNotFoundException",
        ),
        # The name the model has, and no name of an error at all.
        (
            service("SQS", errors=["QueueDoesNotExist"]),
            "QueueDoesNotExist",
            (
                "sqs has no error QueueDoesNotExist; did you mean"
                " QueueDoesNotExistException?"
            ),
        ),
        (service("SQS"), "Zzz", "sqs has no error Zzz"),
        (service("SQS"), "", "sqs has no error "),
    ],
)
def test_java_error(model, name, expected):
    assert str(java_error("sqs", model, name)) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("sqs", "sqs"),
        # Without its hyphens, and by a name of its own.
        ("emrcontainers", "emr-containers"),
        ("emr-containers", None),
        ("sfn", "stepfunctions"),
        ("states", "stepfunctions"),
        ("cloudwatchlogs", "logs"),
        ("zzz", None),
    ],
)
def test_services_by_name(name, expected):
    assert services_by_name(NAMES).get(name) == expected


@pytest.mark.parametrize(
    ("service_id", "expected"),
    [
        (
            "Database Migration Service",
            ("databasemigrationservice", "databasemigration"),
        ),
        (
            "Elastic Load Balancing v2",
            ("elasticloadbalancingv2", "elasticloadbalancingv2"),
        ),
        ("S3", ("s3", "s3")),
        ("Service", ("service", "")),
        ("", ("", "")),
    ],
)
def test_service_id_keys(service_id, expected):
    assert service_id_keys(service_id) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("DynamoDB", ["Dynamo", "DB"]),
        ("CloudWatch Logs", ["Cloud", "Watch", "Logs"]),
        ("emr-containers", ["emr", "containers"]),
        ("DBInstanceNotFoundFault", ["DB", "Instance", "Not", "Found", "Fault"]),
        ("SSEKMSKeyId", ["SSEKMS", "Key", "Id"]),
        ("MultiAZ", ["Multi", "AZ"]),
        ("S3Bucket", ["S3", "Bucket"]),
        ("EC2", ["EC2"]),
        # A version is a word.
        ("Elastic Load Balancing v2", ["Elastic", "Load", "Balancing", "v2"]),
        ("LexModelsV2", ["Lex", "Models", "V2"]),
        ("IPv4Address", ["IP", "v4", "Address"]),
        ("Route53Domains", ["Route53", "Domains"]),
        ("", []),
        ("-", []),
    ],
)
def test_java_words(name, expected):
    assert java_words(name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("DynamoDB", "DynamoDb"),
        ("CloudWatch Logs", "CloudWatchLogs"),
        ("elastic load balancing v2", "ElasticLoadBalancingV2"),
        ("QueueDoesNotExist", "QueueDoesNotExist"),
        ("", ""),
    ],
)
def test_java_pascal(name, expected):
    assert java_pascal(name) == expected


# Measured, and the names the AWS SDK for Java gives others.
@pytest.mark.parametrize(
    ("service_id", "expected"),
    [
        ("DynamoDB", "DynamoDb"),
        ("SQS", "Sqs"),
        ("SFN", "Sfn"),
        ("S3", "S3"),
        ("CloudWatch Logs", "CloudWatchLogs"),
        ("EventBridge", "EventBridge"),
        ("EC2", "Ec2"),
        ("ElastiCache", "ElastiCache"),
        ("API Gateway", "ApiGateway"),
        ("Lex Models V2", "LexModelsV2"),
        ("Elastic Load Balancing v2", "ElasticLoadBalancingV2"),
        ("Database Migration Service", "DatabaseMigration"),
        # Not of a service: a prefix of each spelling the SDK leaves out.
        ("AWSHealth", "Health"),
        ("Amazon Q", "Q"),
    ],
)
def test_java_service_name(service_id, expected):
    assert java_service_name(service_id) == expected


@pytest.mark.parametrize(
    ("shape", "expected"),
    [
        ("ConditionalCheckFailedException", "ConditionalCheckFailedException"),
        ("QueueDoesNotExist", "QueueDoesNotExistException"),
        ("DBInstanceNotFoundFault", "DbInstanceNotFoundException"),
        ("KMSInvalidStateException", "KmsInvalidStateException"),
        # The service's own exception keeps this name.
        ("DynamoDbException", "DefaultDynamoDbException"),
        ("DynamoDb", "DefaultDynamoDbException"),
    ],
)
def test_java_exception_name(shape, expected):
    assert java_exception_name(shape, "DynamoDb") == expected


@pytest.mark.parametrize(
    "expected", [{"doIt": "DoIt", "getDBItem": "GetDBItem", "bare": "Bare"}]
)
def test_operation_names(expected):
    assert operation_names(SERVICE) == expected


@pytest.mark.parametrize(
    ("operation", "expected"),
    [("PutItem", "putItem"), ("DBQuery", "dBQuery"), ("x", "x"), ("", "")],
)
def test_action_of(operation, expected):
    assert action_of(operation) == expected


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        ("awsvpcConfiguration", "AwsvpcConfiguration"),
        ("BOOL", "BOOL"),
        ("TableName", "TableName"),
        ("", ""),
    ],
)
def test_pascal(member, expected):
    assert pascal(member) == expected


# Measured: an SDK integration takes Bool, and an optimized one BOOL.
@pytest.mark.parametrize(("kind", "expected"), [("sdk", "Bool"), ("optimized", "BOOL")])
def test_spelled(kind, expected):
    assert spelled(kind, "BOOL") == expected


# Measured.
@pytest.mark.parametrize(
    ("member", "expected"),
    [
        ("DBInstanceIdentifier", "DbInstanceIdentifier"),
        ("CACertificateIdentifier", "CaCertificateIdentifier"),
        ("SSEKMSKeyId", "SsekmsKeyId"),
        ("SSECustomerKeyMD5", "SseCustomerKeyMD5"),
        ("ACL", "Acl"),
        ("SS", "Ss"),
        ("S", "S"),
        ("MultiAZ", "MultiAZ"),
        ("QueueOwnerAWSAccountId", "QueueOwnerAWSAccountId"),
        ("S3Bucket", "S3Bucket"),
        ("awsvpcConfiguration", "AwsvpcConfiguration"),
        ("restApiId", "RestApiId"),
        ("TableName", "TableName"),
        ("", ""),
    ],
)
def test_sdk_member(member, expected):
    assert sdk_member(member) == expected


@pytest.mark.parametrize(
    ("operation", "kind", "expected"),
    [
        (SERVICE.operation_model("DoIt"), "sdk", {"DbName", "Token"}),
        (SERVICE.operation_model("DoIt"), "optimized", {"DBName", "Token"}),
        (SERVICE.operation_model("Bare"), "sdk", set()),
    ],
)
def test_required(operation, kind, expected):
    assert required(operation, kind) == expected


@pytest.mark.parametrize(
    ("operation", "kind", "expected"),
    [
        (SERVICE.operation_model("DoIt"), "sdk", {"DbName", "Bool", "Token"}),
        (SERVICE.operation_model("DoIt"), "optimized", {"DBName", "BOOL", "Token"}),
        (SERVICE.operation_model("Bare"), "sdk", set()),
    ],
)
def test_arguments(operation, kind, expected):
    assert arguments(operation, kind) == expected


@pytest.mark.parametrize(
    ("shape", "depth", "kind", "expected"),
    [
        (SHAPES.shape_for("Text"), 0, "sdk", of(STRING)),
        (SHAPES.shape_for("Whole"), 0, "sdk", of(NUMBER)),
        (SHAPES.shape_for("Long"), 0, "sdk", of(NUMBER)),
        (SHAPES.shape_for("Float"), 0, "sdk", of(NUMBER)),
        (SHAPES.shape_for("Double"), 0, "sdk", of(NUMBER)),
        (SHAPES.shape_for("Flag"), 0, "sdk", of(BOOLEAN)),
        # JSON writes these in more than one way.
        (SHAPES.shape_for("Blob"), 0, "sdk", None),
        (SHAPES.shape_for("Time"), 0, "sdk", None),
        (SHAPES.shape_for("In"), 0, "sdk", IN_SDK),
        (SHAPES.shape_for("In"), 0, "optimized", IN_OPTIMIZED),
        (SHAPES.shape_for("List"), 0, "sdk", of(ARRAY, OUT_SDK)),
        (SHAPES.shape_for("Map"), 0, "sdk", of(OBJECT, values=of(ARRAY, OUT_SDK))),
        # One that holds itself stops after seven levels.
        (SHAPES.shape_for("Self"), 5, "sdk", of(ARRAY, of(ARRAY))),
        (SHAPES.shape_for("Self"), 6, "sdk", of(ARRAY)),
        (SHAPES.shape_for("Self"), 7, "sdk", None),
        (None, 0, "sdk", None),
    ],
)
def test_shape_type(shape, depth, kind, expected):
    assert shape_type(shape, depth, kind) == expected
