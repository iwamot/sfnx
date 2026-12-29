"""How AWS services, operations, members and errors are named in a Task, asked
of every one of some services' botocore models."""

import itertools
import json
import re
from collections.abc import Callable

import pytest
from botocore import xform_name
from botocore.model import ServiceModel

from sfnx.integrations import (
    RENAMED,
    Integration,
    Operation,
    ResourceError,
    arguments,
    arn_service,
    called,
    check_service_name,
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
    required,
    sdk_integration,
    sdk_member,
    sdk_resource,
    sdk_service_name,
    shape_type,
)
from sfnx.integrations_service import sdk_service
from sfnx.jsontypes import ARRAY, BOOLEAN, NUMBER, OBJECT, STRING, Type, of

# Services as aws.sdk and aws.optimized spell them, whose names, IDs and
# models differ from one another in every way there is.
SDK = ["dynamodb", "sqs", "sfn", "s3", "rds", "lambda_", "sns", "cloudwatchlogs"]
SDK += ["eventbridge", "elasticloadbalancing", "elasticache", "databasemigration"]
PATTERNS = ["", ".waitForTaskToken", ".sync", ".sync:2"]


def model_of(service: str) -> ServiceModel:
    return sdk_service(service.removesuffix("_"))


def test_a_service_after_a_keyword_drops_only_its_underscore():
    for name in ["lambda", "import", "sqs", "dynamodb"]:
        assert arn_service(name) == name
    assert arn_service("lambda_") == "lambda"
    assert arn_service("import_") == "import"
    for name in ["sqs_", "emr_containers", "lambda__", ""]:
        assert arn_service(name) == name


@pytest.mark.parametrize("service", SDK)
def test_an_sdk_operation_is_the_arn_of_its_action(service):
    said, model = service.removesuffix("_"), model_of(service)
    for action in model.operation_names:
        resource = sdk_resource(said, model, xform_name(action))
        head, _, named = resource.rpartition(":")
        assert head == f"arn:aws:states:::aws-sdk:{said}"
        assert named[0].islower()
        assert named[0].upper() + named[1:] == action


@pytest.mark.parametrize("service", SDK)
def test_an_sdk_action_takes_the_members_of_its_model(service):
    model = model_of(service)
    for action in model.operation_names:
        named = action[0].lower() + action[1:]
        found = sdk_integration(service, model, named, "")
        assert (found.kind, found.name, found.pattern) == ("sdk", named, "")
        shape = model.operation_model(action).input_shape
        members = shape.members if shape else {}
        needed = shape.required_members if shape else []
        # Which letters are capitals is what sdk_member's own test says.
        assert found.allowed is not None
        assert sorted(map(str.lower, found.allowed)) == sorted(map(str.lower, members))
        assert sorted(map(str.lower, found.required)) == sorted(map(str.lower, needed))
        # The token pattern changes only what the Task gives back.
        waiting = sdk_integration(service, model, named, ".waitForTaskToken")
        assert (waiting.required, waiting.allowed) == (found.required, found.allowed)
        assert waiting.result is None


@pytest.mark.parametrize("service", ["dynamodb", "sqs", "sns", "sfn"])
def test_an_optimized_action_takes_the_model_s_own_spelling(service):
    """Measured: an optimized putItem takes BOOL and rejects Bool, which an
    SDK integration takes."""
    model = model_of(service)
    for action in model.operation_names:
        named = action[0].lower() + action[1:]
        found = {p: optimized_integration(model, named, p) for p in PATTERNS}
        assert {f.kind for f in found.values()} == {"optimized"}
        assert [f.pattern for f in found.values()] == PATTERNS
        shape = model.operation_model(action).input_shape
        members = {m[0].upper() + m[1:] for m in shape.members}
        assert found[""].allowed == members
        assert len(found[""].required) == len(shape.required_members)
        assert found[""].required <= members
    # An action the model does not have, or of a service without one, is the
    # integration's own, whose arguments nothing says.
    for known, pattern in itertools.product([model, None], PATTERNS):
        found = optimized_integration(known, "invokeIt", pattern)
        assert found == Integration("optimized", "invokeIt", pattern)


def test_the_words_of_an_optimized_operation_are_joined_in_camel_case():
    words = ["start", "job2", "db", "x"]
    names = {
        "lambda": "lambda",
        "emr_containers": "emr-containers",
        "http": "http",
        "aws_batch_2": "aws-batch-2",
    }
    for size in range(1, 4):
        for picked in itertools.product(words, repeat=size):
            for service, written in names.items():
                resource = optimized_resource(service, "_".join(picked))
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
            optimized_resource("lambda", wrong)
    for wrong in ["Lambda", "emr-containers", "a__b", "", "a:b"]:
        with pytest.raises(ResourceError, match="in lowercase, with _ between words"):
            optimized_resource(wrong, "invoke")


def test_a_service_named_otherwise_says_what_to_write():
    for wrong, right in RENAMED.items():
        for spelling in ["aws.sdk.{}.list_x(...)", "arn:aws:states:::aws-sdk:{}:listX"]:
            with pytest.raises(ResourceError) as raised:
                check_service_name(wrong, spelling)
            said = f"name the service {right}, not {wrong}: {spelling.format(right)}"
            assert str(raised.value) == f"SDK integrations {said}"
            check_service_name(right, spelling)
        # Where it is written says how to write it.
        for rest in ["list_x(...)", "errors.XException"]:
            with pytest.raises(ResourceError) as raised:
                sdk_service_name(wrong, rest)
            assert str(raised.value).endswith(f": aws.sdk.{right}.{rest}")
            assert sdk_service_name(right, rest) == right
        with pytest.raises(ResourceError) as raised:
            called(f"arn:aws:states:::aws-sdk:{wrong}:listX")
        assert str(raised.value).endswith(f": arn:aws:states:::aws-sdk:{right}:listX")
    assert sdk_service_name("lambda_", "invoke(...)") == "lambda"


def misspelled(name: str) -> list[str]:
    """The name without one of its letters, and with one twice."""
    middle = len(name) // 2
    return [name[:middle] + name[middle + 1 :], name[:middle] + name[middle - 1 :]]


def suggested(message: str, start: str) -> list[str]:
    assert message.startswith(start), message
    found = re.fullmatch(r"; did you mean (.*)\?", message.removeprefix(start))
    assert found, message
    return found[1].split(" or ")


NEAR = ["dynamodb", "sqs", "sfn", "lambda", "sns"]


def test_the_names_near_one_are_among_those_that_exist():
    names = ["get_item", "put_item", "query", "scan"]
    for name in names:
        for wrong in misspelled(name):
            found = suggested(near(wrong, names), "")
            assert name in found and set(found) <= set(names)
    assert near("zzz", names) == near("query", []) == ""


@pytest.mark.parametrize("service", NEAR)
def test_a_misspelled_operation_is_refused_with_operations_that_exist(service):
    model = model_of(service)
    names = [xform_name(n) for n in model.operation_names]
    for name in names:
        for wrong in misspelled(name):
            if wrong not in names:
                with pytest.raises(ResourceError) as raised:
                    sdk_resource(service, model, wrong)
                start = f"{service} has no operation {wrong}"
                found = suggested(str(raised.value), start)
                assert name in found and set(found) <= set(names)
    with pytest.raises(ResourceError, match=f"^{service} has no operation zzz$"):
        sdk_resource(service, model, "zzz")


@pytest.mark.parametrize("service", NEAR)
def test_a_misspelled_action_is_refused_with_actions_that_exist(service):
    model = model_of(service)
    names = [n[0].lower() + n[1:] for n in model.operation_names]
    for name in names:
        for wrong in misspelled(name):
            if wrong not in names:
                with pytest.raises(ResourceError) as raised:
                    sdk_integration(service, model, wrong, "")
                start = f"{service} has no API action {wrong}"
                found = suggested(str(raised.value), start)
                assert name in found and set(found) <= set(names)


def test_a_service_that_is_not_there_is_refused_with_near_ones():
    names = ["dynamodb", "kinesis", "secretsmanager"]
    for service in names:
        for wrong in misspelled(service):
            message = str(no_service(wrong, names))
            assert message.startswith(f"no AWS SDK service is named {wrong}; did you")
            assert service in message.partition("?")[0]
    message = str(no_service("zzzzzz", names))
    assert "named zzzzzz (the name is lowercase without hyphens" in message


def test_an_arn_says_the_operation_it_calls():
    kinds = {
        "aws-sdk:": ("sdk", ["", ".waitForTaskToken"]),
        "": ("optimized", PATTERNS),
    }
    for (prefix, (kind, taken)), service, partition, pattern in itertools.product(
        kinds.items(), ["sqs", "emrcontainers"], PARTITIONS, [*PATTERNS, ".wait"]
    ):
        arn = f"arn:{partition}:states:::{prefix}{service}:startIt{pattern}"
        if pattern in taken:
            assert called(arn) == Operation(kind, service, "startIt", pattern)
            continue
        said = "support only .waitFor" if kind == "sdk" else "is not an integration pat"
        with pytest.raises(ResourceError, match=said):
            called(arn)


# The partitions of botocore, each with a region where it has Step Functions.
PARTITIONS = {
    "aws": "us-east-1",
    "aws-cn": "cn-north-1",
    "aws-eusc": "eusc-de-east-1",
    "aws-iso": "us-iso-east-1",
    "aws-iso-b": "us-isob-east-1",
    "aws-iso-e": "eu-isoe-west-1",
    "aws-iso-f": "us-isof-south-1",
    "aws-us-gov": "us-gov-west-1",
}


def test_an_activity_has_any_name_create_activity_takes():
    arn = "arn:aws:states:us-east-1:123456789012:activity:"
    # What the API reference of CreateActivity says that a name does not have.
    refused = {
        *' \t\n\u3000<>{}[]?*"#%\\^|~`$&,;:/\ufffe\uffff\U0010ffff',
        *map(chr, [*range(0x20), *range(0x7F, 0xA0)]),
    }
    taken = {*map(chr, range(128)), "é", "あ", "\ufffd", "\U0001f600"} - refused
    assert taken >= set("azAZ09-_.+=@!'()")
    for character, form in itertools.product(taken, ["{}", "a{}", "{}b", "a{}b"]):
        name = form.format(character)
        assert called(arn + name) == Integration("activity", name)
    for character, form in itertools.product(refused, ["{}", "a{}", "{}b", "a{}b"]):
        with pytest.raises(ResourceError, match="is not a Task ARN"):
            called(arn + form.format(character))


def test_what_is_not_the_arn_of_a_task_is_refused():
    account = "us-east-1:123456789012"
    good = {
        f"arn:aws:states:{account}:activity:my-act_1": ("activity", "my-act_1"),
        f"arn:aws:lambda:{account}:function:charge": ("function", "charge"),
        **{
            f"arn:aws:lambda:{account}:function:charge:{qualifier}": (
                "function",
                "charge",
            )
            for qualifier in ["live", "12", "a-b_c", "$LATEST", "$LATEST.PUBLISHED"]
        },
        "arn:aws:states:::http:invoke": ("http", "invoke"),
        "${Arn}": ("substituted", "task"),
        "arn:aws:states:::aws-sdk:${Service}:list": ("substituted", "task"),
    }
    for arn, (kind, name) in good.items():
        for partition, region in PARTITIONS.items():
            local = arn.replace("arn:aws:", f"arn:{partition}:")
            found = called(local.replace("us-east-1", region))
            assert isinstance(found, Integration)
            assert (found.kind, found.name) == (kind, name)
        if kind != "substituted":
            for wrong in [
                f" {arn}",
                f"{arn} ",
                arn.replace("arn", "ARN"),
                f"{arn}:x:y",
            ]:
                with pytest.raises(ResourceError):
                    called(wrong)
    function = f"arn:aws:lambda:{account}:function:charge"
    for wrong in [
        "",
        "charge",
        "arn:aws:s3:::bucket",
        "arn:aws:states:::lambda",
        "arn:aws-:states:::lambda:invoke",
        "arn:awscn:states:::lambda:invoke",
        "arn:azure:states:::lambda:invoke",
        f"{function}:",
        f"{function}:$latest",
        f"{function}:$LATEST.",
        f"{function}:$",
    ]:
        with pytest.raises(ResourceError, match="is not a Task ARN; write one such"):
            called(wrong)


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


def named_in_models() -> set[str]:
    """The IDs of the services and the names of their errors and members."""
    names = {*MEASURED_SERVICES, *SHAPES, *MEASURED_MEMBERS}
    for service in SDK:
        model = model_of(service)
        names |= {str(model.service_id), *(e.name for e in model.error_shapes)}
        for shape in model.shape_names:
            names |= set(getattr(model.shape_for(shape), "members", ()))
    return names


def test_the_words_of_a_name_are_all_of_its_letters_each_cased_as_one():
    for name in named_in_models():
        words = java_words(name)
        assert "".join(words) == re.sub(r"[^A-Za-z0-9]", "", name)
        for word in words:
            # A capital after a lowercase letter starts another word, and so
            # does the last of a run of capitals.
            assert not re.search(r"[a-z][A-Z][a-zA-Z0-9]|[A-Z]{2}[a-z]", word), name


def test_a_name_in_java_has_one_capital_for_each_word():
    for name in named_in_models():
        spelled = java_pascal(name)
        assert spelled.lower() == re.sub(r"[^a-z0-9]", "", name.lower())
        starts = [word[0] for word in java_words(name)]
        assert len(re.findall(r"[A-Z]", spelled)) == sum(map(str.isalpha, starts))
        assert not spelled[0].islower()


def test_a_member_of_an_optimized_integration_differs_in_its_first_letter_only():
    assert pascal("awsvpcConfiguration") == "AwsvpcConfiguration"
    assert pascal("BOOL") == "BOOL"
    for member in named_in_models():
        assert pascal(member)[0] == member[0].upper()
        assert pascal(member)[1:] == member[1:]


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
        model = model_of(service)
        assert java_error(service, model, name) == f"{prefix}.{name}"
        # The name of the shape in the model, or no name of an error at all.
        for wrong in [name.removesuffix("Exception"), name + "s", "Zzz", ""]:
            with pytest.raises(ResourceError, match=f"has no error {wrong}(;|$)"):
                java_error(service, model, wrong)


def depth(declared: Type | None) -> int:
    if declared is None:
        return 0
    inner = [declared.items, declared.values, *dict(declared.fields or ()).values()]
    return 1 + max(map(depth, inner))


def test_a_result_that_holds_itself_is_typed_to_a_bounded_depth():
    """An attribute of DynamoDB is a list or a map of attributes."""
    found = sdk_integration("dynamodb", model_of("dynamodb"), "getItem", "")
    assert found.result is not None
    assert 5 < depth(found.result) < 10
    item = found.result.field("Item")
    assert item is not None and item.values is not None
    assert item.values.field("Bool").kind == "boolean"
    assert item.values.field("S").kind == "string"
    # The bytes of a blob are given as JSONata cannot type them.
    assert item.values.field("B") is None


@pytest.mark.parametrize("service", SDK)
def test_an_operation_is_named_with_its_first_letter_in_lowercase(service):
    model = model_of(service)
    found = operation_names(model)
    assert [*found.values()] == [*model.operation_names]
    for action, name in found.items():
        assert action[0].islower()
        assert (action[0].upper(), action[1:]) == (name[0], name[1:])


def typed(shapes: dict[str, dict[str, object]], shape: str) -> ServiceModel:
    """A service with one operation, which takes the shape and gives it."""
    operation = {"name": "DoIt", "http": {}, "input": {"shape": shape}}
    operation["output"] = {"shape": shape}
    bare = {"name": "Bare", "http": {}}
    described = {"metadata": {}, "operations": {"DoIt": operation, "Bare": bare}}
    return ServiceModel({**described, "shapes": shapes})


# The members of a structure, those it needs among them, and one whose token
# the SDKs fill in where it is left out.
MEMBERS = {
    "ACL": {"shape": "Text"},
    "awsvpcId": {"shape": "Text"},
    "Token": {"shape": "Text", "idempotencyToken": True},
}


def test_the_keys_of_the_arguments_are_the_members_as_they_are_spelled():
    spells = {sdk_member: ["Acl", "AwsvpcId", "Token"]}
    spells[pascal] = ["ACL", "AwsvpcId", "Token"]
    spells[str.upper] = ["ACL", "AWSVPCID", "TOKEN"]
    for size in range(4):
        for needed in itertools.combinations(MEMBERS, size):
            shape = {"type": "structure", "members": MEMBERS, "required": [*needed]}
            model = typed({"In": shape, "Text": {"type": "string"}}, "In")
            operation = model.operation_model("DoIt")
            for spell, spelled in spells.items():
                names = dict(zip(MEMBERS, spelled, strict=True))
                assert arguments(operation, spell) == set(spelled)
                assert required(operation, spell) == {names[name] for name in needed}
                # One without an input takes none.
                bare = model.operation_model("Bare")
                assert arguments(bare, spell) == required(bare, spell) == frozenset()


# The scalars of botocore's models, and what each is in JSON. A blob and a
# timestamp are written in more than one way.
SCALARS = {
    "string": of(STRING),
    "integer": of(NUMBER),
    "long": of(NUMBER),
    "float": of(NUMBER),
    "double": of(NUMBER),
    "boolean": of(BOOLEAN),
    "blob": None,
    "timestamp": None,
}
Held = tuple[dict[str, object], Callable[[Type | None], Type]]
HOLDERS: list[Held] = [
    (
        {"type": "list", "member": {"shape": "Inner"}},
        lambda inner: of(ARRAY, items=inner),
    ),
    (
        {"type": "map", "key": {"shape": "Key"}, "value": {"shape": "Inner"}},
        lambda inner: of(OBJECT, values=inner),
    ),
    (
        {
            "type": "structure",
            "members": {"SSId": {"shape": "Inner"}, "b": {"shape": "Key"}},
        },
        lambda inner: Type(
            frozenset({OBJECT}), fields=(("SsId", inner), ("B", of(STRING)))
        ),
    ),
]


def renamed_inner(shape: dict[str, object], inner: str) -> dict[str, object]:
    return json.loads(json.dumps(shape).replace("Inner", inner))


def test_a_shape_is_typed_as_json_writes_it_at_every_level():
    for (scalar, kind), (outer, one), (middle, other) in itertools.product(
        SCALARS.items(), HOLDERS, HOLDERS
    ):
        shapes = {
            "Key": {"type": "string"},
            "Leaf": {"type": scalar},
            "Middle": renamed_inner(middle, "Leaf"),
            "Outer": renamed_inner(outer, "Middle"),
        }
        model = typed(shapes, "Outer")
        expected = {"Leaf": kind, "Middle": other(kind), "Outer": one(other(kind))}
        for name, declared in expected.items():
            assert shape_type(model.shape_for(name), 0, sdk_member) == declared
    assert shape_type(None, 0, sdk_member) is None


def test_a_shape_that_holds_itself_is_typed_to_the_same_depth_from_any_level():
    for holder, _ in HOLDERS:
        shapes = {"Key": {"type": "string"}, "Self": renamed_inner(holder, "Self")}
        shape = typed(shapes, "Self").shape_for("Self")
        depths = [depth(shape_type(shape, level, sdk_member)) for level in range(9)]
        # Each level further in leaves one less, down to nothing known.
        assert depths[0] > 3 and depths[-1] == 0
        for one, other in itertools.pairwise(depths):
            assert other == max(one - 1, 0)


@pytest.mark.parametrize("service", ["dynamodb", "sqs", "sfn"])
def test_an_integration_says_what_its_operation_takes_and_gives(service):
    model = model_of(service)
    for name, kind, pattern in itertools.product(
        model.operation_names, ["sdk", "optimized"], PATTERNS
    ):
        spell = sdk_member if kind == "sdk" else pascal
        operation = model.operation_model(name)
        found = integration_of(kind, model, name, "callIt", pattern)
        assert (found.kind, found.name, found.pattern) == (kind, "callIt", pattern)
        members = operation.input_shape.members
        assert found.allowed == {spell(member) for member in members}
        needed = operation.input_shape.required_members
        assert found.required == {spell(member) for member in needed}
        # The keys at each level are those of its type.
        assert found.arguments is not None and found.arguments.fields is not None
        assert {key for key, _ in found.arguments.fields} == found.allowed
        # Only a call that ends with the operation gives what it does.
        given = operation.output_shape
        if pattern or given is None:
            assert found.result is None
        else:
            assert found.result is not None and found.result.fields is not None
            keys = [spell(member) for member in given.members]
            assert [key for key, _ in found.result.fields] == keys
