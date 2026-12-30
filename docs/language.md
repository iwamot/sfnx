# The language

sfnx accepts the part of Python that has a counterpart in ASL and whose meaning JSONata can express. This page lists what that part is and what it compiles to. The reasons behind the decisions, and the Step Functions behavior they rely on, are in [design.md](design.md).

The generated ASL is the contract: sfnx writes what someone would write in ASL for what the source intends, rather than reproducing every detail of Python. A module is still ordinary Python that imports, but calling the machine's function runs it as Python, not as the definition ([At run time](#at-run-time)); where the definition's results would disagree with Python's, [Where results differ from Python](#where-results-differ-from-python) lists what to expect.

## The machine

```python
from sfnx import state_machine


@state_machine(timeout=300)
def pay(input):
    return input["amount"]
```

- The function is the machine and its name the file name (`pay.asl.json`). `timeout` becomes `TimeoutSeconds`; the parentheses are optional.
- The parameter is the execution input. It compiles to `$states.context.Execution.Input` everywhere, because `$states.input` changes after a Task. A machine may take no parameter. Assigning to the parameter is rejected.
- A function that ends without `return` returns `null`, as a `return` without a value does: both are `return None`, so a Task, a Parallel or a Map right before them ends the machine or the branch itself.
- A file may hold several machines; the compiler reads it without importing it.
- The docstring of the function is the `Comment` of the definition.

## Names of states

A state is named after what it does:

- the variable it assigns, `return`, `raise`, `if`, `for`, `while`, `wait`, `map`, `parallel`, the action of a Task on its own line (`getItem`, `invoke`), or `next` for a Pass that only moves a `for` loop on to its next item, whose counter already names the Pass that starts the loop.
- A Lambda `invoke`, a DynamoDB `putItem` and an SNS `publish` on a line of their own add what they call, where the source writes it as a string or as a name assigned one outside the machine: the function, the table or the topic, out of an ARN (`invoke charge`, `putItem orders`, `publish alerts`). One read at run time or filled in at deployment (`${...}`) adds nothing, and nor does one that would make the name longer than the 80 characters Step Functions allows. Two calls of the same target are told apart only by a serial (`invoke return-expense`, `invoke return-expense_2`), not by what they do, and where the serial, with the prefix of a branch or a map, would take the name past 80 characters, the later call is the action alone (`invoke`).
- Repeated names get serials (`amount`, `amount_2`).
- Paths that end the same way, with the same value returned or the same error raised with the same message, share one Succeed or Fail, as a hand-writer ends them at one state, and paths whose last states do the same, such as the same Task call before the same end, share those states too, as a hand-writer runs a clean-up the paths share once. A state that reads the context's `State`, which names the state it is read in, keeps its own.
- States inside a Parallel branch or a Map are prefixed with the function that holds them (`email.return`).

### Naming a state yourself

A comment `# state: Name` at the end of the first line of a statement names the state the statement makes:

```python
if answer["decision"] == "approve":  # state: IsApproved
    return "approved"
aws.optimized.lambda_.invoke(  # state: ReturnRejected
    FunctionName="return-expense", Payload={"reason": "rejected"}
)
```

- A call that makes a Task, a Parallel or a Map names that state, whether it stands on its own line, is assigned or is returned. An `if` or a `while` names its Choice, a `for` the Choice that tests the loop, an assignment its Pass, as `d["k"] = v` and `xs.append(x)` are, a `return` its Succeed, a `raise` its Fail and a `wait()` its Wait. A statement that makes none of its own is rejected: a `while True:`, which tests nothing, has no Choice, and a `raise` that an `except` around it catches goes there with no Fail, so name a statement in the loop or in the `except` clause.
- A statement in a function called directly names the state it writes at each call, with a serial from the second call on (`Notify`, `Notify_2`). The call itself makes no state of its own, so a name on it is rejected.
- **Naming a state keeps it.** The statement makes its state even where it would leave its work to another, and the optimization passes never remove it, merge it into another, copy it or share it with a state that does the same. An `if` that only assigns makes a Choice instead of a conditional expression, an assignment makes a Pass instead of going in the `Assign` of the Task next to it, and a `return` makes a Succeed instead of the Task's `Output`; a named Choice is entered on every way, rather than taken into the Choice before it. Each of these may add a transition on the ways through the state. Other states' assignments may still go in it, and a named Choice may still take in the tests of the unnamed Choices after it. What a named assignment itself assigns stays, even where nothing reads it, so its Pass is never left empty; what other statements add to the Pass goes when nothing reads it, as anywhere.
- **A name can change what a missing key gives.** An `if` that only assigns becomes a Choice when named, and a Choice fails on a test of a missing key where a conditional expression takes the other side ([a missing key](#a-missing-key)): `if input["flag"]:  # state: IsHigh` fails where the same `if` unnamed gives `"low"`.
- A name inside a Parallel branch or a Map takes the prefix of its function (`left.CallLeft`). The same name written twice, a name longer than 80 characters with that prefix, and an empty name are rejected.
- `# state:` on a line where no statement that makes a state starts, such as `try:`, `else:`, `elif ...:`, `pass` or a declaration, or on a line that holds two statements (`if x: return 1`), is rejected, and so is one on a line of its own, or one spelled otherwise (`# State:`, `# states:`), so that a misspelling is not read as an ordinary comment.

## Which states a function makes

A statement does not always make a state of its own. The compiler writes the basic form first, and then merges and drops states where the definition keeps the meaning of the source, as a hand-writer would; [From statements to states](design.md#from-statements-to-states) has the exact conditions. Which states a source makes may change in a minor release ([compatibility.md](compatibility.md#what-a-release-can-change)).

The basic form:

- A Task call, `parallel()`, a map and `wait()` are a state each, and so is a Choice for the test of an `if`, a `while` or a `for`.
- `return` ends in a Succeed and `raise` in a Fail.
- Assignments go in a Pass.

Where the meaning is kept, that form is merged:

- **Assignments share one Pass**, one reading what another assigns reading that assignment's expression in its place. A new state starts for a name assigned again, and for a value that changes on evaluation (the time, a random value, or a `jsonata()` expression that calls one, as [JSONata expressions](#jsonata-expressions) describes) read after it is assigned. A variable assigned its own value (`x = x`) makes no state.
- **A name assigned again shares the state** when the new value always evaluates the old one, as the test of `x = 0 if not isinstance(x, (int, float)) else x` does, and the old value is never undefined: a value written in the source, a variable, or `d.get()`, which gives `None` for a missing key, with no default or a default that is never undefined itself. This decides whether the two share a state, not whether the source is accepted.
- **Assignments go in the state before them**, where only that state leads to them: the `Assign` of a Task, a Parallel or a Map, of a Wait, of the Choice rule that starts an `if` branch or a loop body, or of the Choice's own `Assign` for `else` and for what its `Default` leads to. Where paths join, they are copied into the last state of each path. The assignments that start a machine, a branch or a map's function go in its first state. After a state whose Catch or retrier takes a failing expression, for `Exception` or `QueryEvaluationError`, or inside a `try`, only assignments whose evaluation cannot fail and whose value cannot be undefined go in, unless the Catch takes their failure as the `except` would.
- **`return` and `raise` end where they can.** A `return` right after a Task, a Parallel, a Map or a Wait is that state's `Output`, and the state ends the machine or the branch. A `return` right after assignments can be one Succeed that reads them, and a `raise` a Fail alone.
- **Choices merge.** An `if` whose branches only assign one variable is that variable's conditional expression, with no Choice. A Choice that leads straight to another takes in its tests. A test decided on every way into it by values written in the source, such as a flag an `except` clause sets, goes, and each way leads where the test sends it.

Some values cannot fail and are never undefined: variables, values written in the source, and keys read with `d.get()`, with no default or a default that is such a value itself. So is what is built of such values alone with `isinstance()`, `is None`, `==`, `!=`, `in` of a list or a dict, `not`, `and`, `or`, a conditional expression, `str()` or an f-string without a format spec, or a list or a dict. A path such as `input["k"]` does not fail, but is undefined where the key is missing, and `in` of a string may fail. A value that reads the context's `State`, or an expression whose reads are not known (`$eval`, or text the parser cannot read), keeps its state in most of these places.

Assignments that share one Pass, the second reading the first as its expression:

```python
@state_machine
def quote(input):
    price: float = input["price"]
    total = price * input["quantity"]
    return {"total": total, "tax": total * 0.1}
```

is a Pass that assigns `price` and `total` (`$states.context.Execution.Input.price * $states.context.Execution.Input.quantity`), and a Succeed.

What follows a Task goes in the Task:

```python
@state_machine
def charge(input):
    receipt = aws.optimized.lambda_.invoke(FunctionName="charge", Payload=input)
    paid = receipt["Payload"]
    return {"order": input["id"], "paid": paid}
```

is one Task whose `Output` is `{"order": ..., "paid": "{% $states.result.Payload %}"}` and that ends the machine.

A flag set in an `except` clause and tested right after the `try`:

```python
@state_machine
def book(input):
    failed_at = None
    try:
        aws.optimized.lambda_.invoke(FunctionName="reserve", Payload=input)
        aws.optimized.lambda_.invoke(FunctionName="charge", Payload=input)
    except Declined:
        failed_at = "charge"
    if failed_at == "charge":
        aws.optimized.lambda_.invoke(FunctionName="release", Payload=input)
        return "declined"
    return "booked"
```

is three Tasks and no Choice: the Catch of the first two leads straight to the Task that calls `release`, and the second returns `"booked"` as its `Output`.

## Comments

```python
# Charge the card once the stock is reserved.
receipt = aws.optimized.lambda_.invoke(FunctionName="charge")
```

- The comment lines right above a statement, with no blank line between, are the `Comment` of the first state the statement makes: the Choice of an `if`, `for` or `while`, the Task of a Task call. Several lines are joined with line breaks.
- Assignments that share a Pass share their comments too, one after another. A statement that makes no state of its own, such as `try:` or `while True:`, passes its comment to the first state of its body, and a call of a function called directly to the first state of the function; one that makes none at all, such as `break`, drops it. A docstring or a string on a line of its own passes its comment on to the statement after it, so a function called directly that has a docstring takes the comment of its call as one without.
- When an assignment that nothing reads is removed and its Pass goes with it, its comment goes on to the state after it if every way to that state passes through the assignment. Otherwise, as at the end of a `try` body whose `except` leads to the same state, the comment is dropped, so that it does not describe a way that skips the assignment.
- A Choice's `Default` has no `Comment` of its own, so the comments of what the Choice takes in on its `Default`, such as the assignments of an `else` or an `if` right after an `if` that ends, go in the Choice's `Comment` after its own. The `Comment` of a Choice can therefore describe what some of its rules skip.
- A comment at the end of a line of code stays in the source.
- The docstring of a function run by `parallel()` or a map is the `Comment` of its branch or processor.

## Values and types

Literals are JSON: numbers, strings, `True`, `False`, `None`, lists and dicts with string keys. Tuples, sets and bytes are rejected.

Most operators have one JSONata spelling. A few depend on the type of their operands, and the compiler must know it:

| Needs a type | Why |
|---|---|
| `a + b` | `+` for numbers, `&` for strings, `$append` for lists |
| `len(x)` | `$count` for lists, `$length` for strings, `$count($keys())` for dicts; the length itself for a list or a string written in the source, so a `for` over such a list starts in its body; a string holding a `${Name}` placeholder is measured where it runs |
| `x in c` | `in` for lists, `$exists` for dicts, `$contains` for strings |
| `c[k]` with a variable key | position or `$lookup` |
| `x[a:b]` | `$substring` for strings, `$filter` by position for lists |
| `list(x)`, `sorted(x)`, `reversed(x)` | `$keys` for dicts, `$split` into characters for strings, the list itself |
| `for x in c`, comprehensions, `any(c)`, `all(c)` | elements or keys |

One side is enough (`input["name"] + "!"` is a string join), a literal string key needs no type (`"coupon" in input`), and the key's own type is enough for `c[k]`.

Types come from:

- **Annotations** on assignments and parameters: `float` / `int` (both a JSONata `number`), `str`, `bool`, `list` / `list[X]`, `dict` / `dict[str, X]`, `None`, unions such as `str | None`, and the TypedDict classes of the module. An annotated variable keeps its type when reassigned with a value of unknown type. An annotation without a value, `images: list`, gives its type to each later assignment of the name, those of `a, b = ...` included, which takes no annotation of its own.
- **Literals and results**: `-` gives a number, comparisons a boolean, `len` a number, `str()` a string, `x[0]` of a `list[float]` a number.
- **AWS responses**: the botocore output shape of an SDK or optimized integration. What external code returns is unknown: a Lambda `Payload`, the `Output` of a `.sync:2` child execution, the result of an activity, the `ResponseBody` of an HTTP Task, and every result of `.sync` and `.waitForTaskToken`.

A TypedDict declares the fields of an object once, so the values under its keys need no annotation of their own, and the same class types the module for a type checker:

```python
from typing import NotRequired, TypedDict


class Item(TypedDict):
    sku: str
    quantity: int


class Order(TypedDict):
    id: str
    items: list[Item]
    coupon: NotRequired[str]


@state_machine
def fulfill(input: Order):
    for item in input["items"]:  # item is an Item, item["quantity"] a number
        ...
```

A Lambda `Payload` is typed the same way, `receipt: Receipt = task(...)["Payload"]`, and so is the whole result of a Task whose type is unknown, such as a `.waitForTaskToken` or activity result: `decision: Decision = task(...)`. The class derives from `TypedDict` directly (`typing` or `typing_extensions`) and declares every field on itself, one per line; it may name the classes written above it, in `list[Item]`, `dict[str, Item]` or a union. `NotRequired[T]` and `total=False` say a key may be left out, not that its value may be `None`: read such a key with `"coupon" in input` or `input.get("coupon")`, whose result is `str | None`, and `input["coupon"]` is undefined when the key is missing, as any missing key is (see [a missing key](#a-missing-key)). A key the class does not declare has an unknown type. A recursive TypedDict, one that inherits from another, and the form `TypedDict("Order", {...})` are rejected.

A value that may have several types must be narrowed first. `isinstance(x, str)`, `x is None` and `x is not None` narrow in `if` / `elif` / `else`, in the right operand of `and` / `or`, in conditional expressions, in comprehension conditions and after a branch that returns. `x or default` never gives null, which is falsy, so `xs or []` of an `xs` that may be null is a list. A list is tested by counting it and any other value by `$boolean`, so the truth of a value that may be a list or another type besides None needs it narrowed too (see `if x:` in [Expressions](#expressions)).

Annotations are not checked at run time. A wrong one fails the way hand-written JSONata fails, with `States.QueryEvaluationError`.

## Expressions

| Python | JSONata |
|---|---|
| `a - b`, `a * b`, `a / b` | the same |
| `24 * 60 * 60`, `7 // 2`, `0 < 1`, `not True`, `"a" + "b"`, `[1] + [2]`, `-x` where the operands are integers, booleans, strings or lists written in the source | the value, `86400`, `3`, `true`, `false`, `"ab"`, `[1, 2]`, as a hand-writer writes it; of the comparisons of strings, only `==` and `!=` are, as JSONata orders strings by UTF-16 units; an integer past 2^53, which a double does not hold, stays an expression |
| `a % b` | `$a - $b * $floor($a / $b)` (the sign follows the divisor, as in Python) |
| `a // b`, `a ** b` | `$floor($a / $b)`, `$power($a, $b)` |
| `a / b`, `a // b`, `a % b` by a divisor of 0 | nothing tests the divisor: in Step Functions `/` and `//` give `"Infinity"`, `"-Infinity"` or `"NaN"`, and `%` fails (see [JSONata in Step Functions](design.md#jsonata-in-step-functions)) |
| `a == b`, `a != b`, `a < b` ... | `=`, `!=`, `<` ...; `a < b < c` is `$a < $b and $b < $c`. A missing operand: see [a missing key](#a-missing-key) |
| `x is None`, `x is not None` | `$x = null`, `$x != null`; both are false for a key read with `d["k"]` that is missing (see [a missing key](#a-missing-key)) |
| `x is True`, `x is not False` ... | `$x = true`, `$not($x = false)`: `=` compares a boolean only with a boolean, as `is` does (`0 = false` is false), and a missing `x`, as `d.get("k")` never gives, is not `False` |
| `if x:`, `bool(x)` | the truth of a value, by its type: the value itself where it is a boolean for sure, as a comparison is, and a variable every value assigned it that reaches the test is; `$count($x) > 0` for a list, which is true when it has items, whatever they are; `$x != null and $count($x) > 0` for a list or None; and `$boolean($x)` for any other value, a value of unknown type included. A value that may be a list or another type besides None is rejected: a list is counted and the rest read by `$boolean`, and the type is not tested at run time to choose, so narrow it with `isinstance(x, list)` or compare what the test asks |
| `a and b`, `a or b` in a condition | `$a and $b`, `$a or $b`, each operand read for its truth: JSONata reads it as `$boolean` does, and a list is counted |
| `a or b` as a value | `a` where it is true and `b` otherwise: `$a ? $a : $b`, with `a` read for its truth, so a list is counted |
| `not x` | `$not` of the truth of `x`: `$count($x) = 0` for a list, `$not($x != null and $count($x) > 0)` for a list or None, and `$not($x)` for any other value, which `$not` reads as `$boolean` does |
| `x if c else y` | `$c ? $x : $y`, with `c` read for its truth: JSONata reads it as `$boolean` does, and a list is counted |
| `float(x)`, `int(x)`, `str(x)` | `$number($x)`, `($v := $number($x); $v < 0 ? $ceil($v) : $floor($v))` (towards zero, as Python truncates), `$string($x)` |
| `isinstance(x, (str, float))` | `$type($x) in ['string', 'number']`: a class asks for the JSONata type of the value, not for Python's class hierarchy. `int` and `float` are both `number`, which a type test cannot tell apart, so `isinstance(1.5, int)` is true; `bool` is `boolean`, which is not a number, so `isinstance(True, int)` is false |
| `s.split(sep)`, `s.split()` | `$split($s, $sep)`, `$trim($s) = '' ? [] : $split($trim($s), ' ')` |
| `s.replace(old, new)`, `s.replace(old, new, count)` | `$replace($s, $old, $new)`, `$replace($s, $old, $new, $count)` |
| `s.lower()`, `s.upper()` | `$lowercase($s)`, `$uppercase($s)` |
| `s.strip()` | `$replace($s, /^\s+\|\s+$/, '')` |
| `sep.join(items)` | `$join($items, $sep)`, with a value known to be a string split into its characters first. A value that may be a list, of unknown type or `list[str] \| str`, is joined as it is, and `$join` returns a string as it is; to join a string's characters, narrow it with `isinstance(items, str)` |
| `sorted(xs, key=lambda x: x["k"])` | `$sort($xs, function($a, $b) { $a.k > $b.k })`, with `<` for `reverse=True` |
| `max(xs, key=lambda x: x["k"])`, `min(...)` | the same `$sort(...)`, read at `[-1]` and at `[0]` |
| `list(d)`, `d.keys()` | `[$keys($d)]` |
| `d.values()` | `[$each($d, function($v) { $v })]`, or `$append([], $each(...)[])` when the values may be lists |
| `list(s)` | `$split($s, '')` |
| `d.get("k")`, `d.get(k, default)` | `$exists($d.k) ? $d.k : null`, `($v := $lookup($d, $k); $exists($v) ? $v : $default)`: a value longer than a path is bound first, as it is read twice. Compared with `==`, `is True`, `is False`, `is not True` or `is not False` to a value written in the source other than `None`, `d.get("k")` is `$d.k`, as `=` is false for a missing key as it is for `null` (measured): `d.get("k") == "high"` is `$d.k = 'high'`; with `!=` the test stays, as `!=` is false for a missing key where `None != "high"` is true |
| `abs(x)`, `round(x)`, `round(x, 2)` | `$abs($x)`, `$round($x)`, `$round($x, 2)` |
| `math.floor(x)`, `math.ceil(x)`, `math.sqrt(x)` | `$floor($x)`, `$ceil($x)`, `$sqrt($x)` |
| `sum(xs)`, `max(xs)`, `min(a, b)` | `$sum($xs)`, `$max($xs)`, `$min([$a, $b])` |
| `sum(xs) / len(xs)` | `$average($xs)` |
| `random.random()` | `$random()` |
| `sorted(xs)`, `sorted(xs, reverse=True)` | `$sort($xs)`, `$reverse($sort($xs))` |
| `list(reversed(xs))`, `xs[::-1]`, `s[::-1]` | `$reverse($xs)`, `$reverse($xs)`, `$join($reverse($split($s, '')), '')` |
| `list(range(n))`, `list(range(0, n, 3))` | `[0..$n - 1]`, `[$range(0, $n - 1, 3)]` |
| `s.startswith("arn:")`, `s.endswith(suffix)` | `$substring($s, 0, 4) = 'arn:'`, `$substring($s, $length($s) - $length($suffix), $length($suffix)) = $suffix` |
| `json.loads(s)` | `$parse($s)` |
| `json.dumps(x)`, `json.dumps(x, indent=2)` | `$string($x)`, `$string($x, true)` |
| `str(uuid.uuid4())`, `f"{uuid.uuid4()}"` | `$uuid()` |
| `str(datetime.now())`, `f"{datetime.now()}"` | `$now()` |
| `time.time()`, `datetime.now().timestamp()` | `$millis() / 1000` |
| `datetime.fromisoformat(s).timestamp()` | `$toMillis($s) / 1000` |
| `datetime.fromisoformat(s) < datetime.now() - timedelta(days=7)` | `$toMillis($s) < $millis() - 7 * 24 * 60 * 60 * 1000` |
| `str(datetime.fromtimestamp(x))`, `f"{datetime.fromtimestamp(x)}"` | `$fromMillis($x * 1000)` |
| `str(datetime.now() + timedelta(hours=1))` | `$fromMillis($millis() + 60 * 60 * 1000)` |
| `datetime.now().strftime("%Y-%m-%d")` | `$now('[Y0001]-[M01]-[D01]')` |
| `(datetime.now() - datetime.fromisoformat(s)).total_seconds()` | `($millis() - $toMillis($s)) / 1000` |
| `timedelta(minutes=90).total_seconds()` | `5400` |
| `s.ljust(5, "0")`, `s.rjust(5, "0")` | `$pad($s, 5, '0')`, `$pad($s, -5, '0')` |
| `f"{s:<10}"`, `f"{s:>10}"`, `f"{s:*<8}"` | `$pad($s, 10)`, `$pad($s, -10)`, `$pad($s, 8, '*')` |
| `f"{x:.2f}"`, `f"{x:,.2f}"`, `f"{x:>10.2f}"` | `$formatNumber($x, '0.00')`, `$formatNumber($x, '#,##0.00')`, `$pad($formatNumber($x, '0.00'), -10)` |
| `f"{n:d}"`, `f"{n:05d}"` | `$formatNumber($n, '0')`, `$formatNumber($n, '00000;-0000')` |
| `list(set(xs))` | `$distinct($xs)` |
| `list(zip(a, b))` | `$zip($a, $b)` |
| `list(itertools.batched(xs, n))` | `[$partition($xs, $n)]` |
| `hashlib.sha256(s.encode()).hexdigest()` | `$hash($s, 'SHA-256')` |
| `base64.b64encode(s.encode()).decode()`, `base64.b64decode(s).decode()` | `$base64encode($s)`, `$base64decode($s)` |
| `urllib.parse.unquote(s)`, `urllib.parse.unquote_plus(s)` | `$decodeUrlComponent($replace($s, '+', '%2B'))`, `$decodeUrlComponent($s)`: Step Functions reads `+` as a space, as `unquote_plus` does, so `unquote` escapes it first |
| `x["key"]`, `x[0]`, `s[0]` | `$x.key`, `$x[0]`, `$substring($s, 0, 1)` |
| `s[1:3]`, `s[-3:]`, `s[1:-1]` | `$substring($s, 1, 2)`, `$substring($s, -3, 3)`, `$substring($s, 1, $length($s) - 2)` |
| `xs[1:3]`, `xs[-2:]` | `[$filter($xs, function($v, $i) { $i >= 1 and $i < 3 })]`, `[$filter($xs, function($v, $i) { $i >= $count($xs) - 2 })]` |
| `{**a, "key": v}` | `$merge([$a, {'key': $v}])`, where a later key wins; a value known to be no dict is rejected, and one of unknown type is merged as it is, so a list of dicts is read as the dicts and `{**a}` alone is `$a` |
| `[f(x) for x in xs if c]` | `[$map($filter($xs, function($x) { c }), function($x) { f })]` |
| `any(xs)`, `all(xs)` | `$reduce($xs, function($a, $x) { $a ? true : $boolean($x) }, false)` and `$reduce($xs, function($a, $x) { $a ? $boolean($x) : false }, true)`, each item read for its truth |
| `any(f(x) for x in xs if c)` | the same `$reduce` with the condition and the item in its function: `$a ? true : (c ? f : false)` |
| `{f(x): g(x) for x in xs if c}` | `$merge([$map($xs, function($x) { c ? {f: g} })])`: one pass, whose objects a later key wins in |
| `{k: v for k, v in d.items() if c}` | `$merge([$sift($d, function($v, $k) { c })])`, and `$each` in place of `$sift` where the key or the value is rewritten |
| `f"order {id}"` | `'order ' & $string($id)` |
| `[a, xs, v]` in an expression | `[$a, [$xs], $type($v) = 'array' ? [[$v]] : $v]`: an item known to be a list, or one that may be, stays one item |

- A list comprehension takes one or more `for`, each over a list or the keys of a dict, with conditions of its own: `[r["id"] for lib in libraries for r in lib["rows"]]` flattens a list of lists. A `for` after the first runs for each item the ones before it keep, in order, as `$reduce` appending what it gives. The result is a list for any number of results: `$map` and `$filter` go in brackets when the items are known not to be lists, and in `$append([], $map(...)[])` when they may be, which keeps a single list as one item. Its variable is the parameter of the JSONata function, so it cannot be named after a variable the comprehension reads through another name, such as the list a `for` loop around it iterates.
- A dict comprehension takes one `for`, and `{k: v for k, v in d.items()}` reads a dict entry by entry. Its key is written into a JSON object, so it must be known to be a string: `{x: 1 for x in xs}` needs `xs: list[str]`, and anything else is written `str(x)`, since converting a key of unknown type would write `1` and `"1"` as one entry where Python has two. A key written twice keeps the last value, as in Python. The condition, the key and the value are evaluated once per item, in that order, so an expression that gives another value on every call is read as often as Python reads it.
- A slice bound written with a minus sign (`xs[-2:]`, `xs[-n:]`) counts back from the end; any other bound is a position from the start. A slice takes no step other than `[::-1]`, and one of a list holding lists keeps them as items, as a comprehension does.
- The string and dict methods need no type: of the JSON types only strings have `split`, `replace`, `lower`, `upper`, `join`, `startswith`, `endswith`, `ljust`, `rjust` and `strip`, and only dicts `keys`, `values`, `get` and, in a `for` or a dict comprehension, `items`. `s.split(sep, maxsplit)` is rejected, as `$split` has no counterpart for the rest of the text. Written in the source, the separator of `split` and the pattern of `replace` hold one character or more, the count of `replace` and the width of `ljust` and `rjust` are whole numbers of 0 or more, and the fill of `ljust` and `rjust` is one character.
- `sum`, `max` and `min` take numbers, as their JSONata functions do, so a list known to hold anything else is rejected, as are `sum(xs, start)` and keyword arguments other than the `key=` of `max` and `min`. `sum(xs) / len(xs)` is `$average` when both read the same list.
- `sum`, `max`, `min`, `sorted` and `list` take a generator expression (`sum(x["amount"] for x in items)`) as the list comprehension it would be, since each reads every item. A generator anywhere else is rejected, as it is not a JSON value.
- `any` and `all` take a list, a dict, whose keys they read, or a generator expression with one `for`, and give a boolean: `any(r["failed"] for r in results)` holds where one item is true and `all(r["ok"] for r in results)` where none is false, each item read for its truth as `bool()` reads it. Nothing past the item that decides the result is evaluated: a generator expression's condition and item are evaluated in the function `$reduce` calls, so neither runs for a later item, as neither runs in Python. `any([f(x) for x in xs])` builds the list first, so every item is evaluated, again as in Python. An empty list is `False` for `any` and `True` for `all`, the values `$reduce` starts from.
- `sorted` orders numbers or strings, as `$sort` does without a function, so a list known to hold anything else is rejected. `key=lambda item: ...` orders by what the lambda reads, which is the comparison `$sort` takes, and `max` and `min` take the same `key=`, over a list or over the values written out, and give the first of the items with the largest or the smallest key, as Python does. The key is a lambda of one item, and what it reads is ordered by `>`, so it is a number or a string. `reverse=True` turns the comparison around, which leaves items with the same key in the order they came, as Python does. `range()` outside a `for` is a list; a step, when given, is a nonzero whole number written in the source.
- `set()`, `zip()` and `itertools.batched()` make lists in `list()`, `sorted()` or `reversed()`, and a digest is `hashlib.sha256(s.encode()).hexdigest()`, with `md5`, `sha1`, `sha384` or `sha512` in place of `sha256` for the others. `base64.b64encode(s.encode()).decode()` is the Base64 text of a string and `base64.b64decode(s).decode()` the string back, in UTF-8 either way, and `urllib.parse.unquote(s)` and `unquote_plus(s)` read `%XX` escapes as UTF-8. Bytes are a value nowhere else: `.encode()` and `.decode()` are taken in these spellings only. The size of `itertools.batched`, when written in the source, is a whole number of 1 or more.
- `json.dumps(x)` is the JSON text of a value, and `json.dumps(x, indent=2)` the same text with each member on a line of its own. `$string` gives a string back as it is, without the quotes JSON writes around one, so a value that may be a string is written inside an object and taken out of its text again: `json.dumps(event)` is `$replace($string({'v': $event}), /^\{"v":|\}$/, '')`, and with `event: dict` it is `$string($event)`. `indent=2` takes a value known not to be a string. No other argument is taken.
- Functions of `math`, `random`, `time`, `json`, `uuid`, `datetime`, `hashlib`, `base64`, `urllib.parse` and `itertools` are recognized through the module's imports, such as `import math` or `from datetime import datetime`.
- A datetime is not a JSON value, so it is converted where it is made: `str()` or an f-string gives the timestamp text, `.timestamp()` the seconds since the epoch, and `wait(until=...)` takes one as the timestamp it waits for. `datetime.now()`, `datetime.fromisoformat(text)` and `datetime.fromtimestamp(seconds)` make one, so `str(datetime.fromisoformat(text))` reads a timestamp and writes it back in the form `$now()` returns. A datetime is compared with another by `==`, `!=`, `<`, `<=`, `>` and `>=`, which compare the milliseconds since the epoch of both, and with nothing else. It is not assigned to a variable; `.timestamp()` is the number that is.
- A `timedelta` moves a datetime, and the result is a datetime, converted in those same places: `wait(until=datetime.now() + timedelta(hours=1))` and `str(datetime.fromisoformat(text) - timedelta(days=1))`. Its units are `weeks`, `days`, `hours`, `minutes`, `seconds` and `milliseconds`, given by name. A unit written in the source as a whole number shows as its count times the milliseconds in one, spelled out so the unit reads, `4 * 24 * 60 * 60 * 1000` for `days=4`, and several are added up in parentheses before the datetime moves, once, by their sum: `timedelta(hours=9) - timedelta(days=1)` is `+ (9 * 60 * 60 * 1000 - 24 * 60 * 60 * 1000)`. Where one is a fraction, or a product or a partial sum is past what a double holds exactly, they go in as the one number of milliseconds they add up to. `microseconds`, and a total of the written units that is a fraction of a millisecond, are rejected, as Step Functions keeps time to the millisecond. A unit given any other value is multiplied when it runs: `datetime.now() - timedelta(days=float(EXPIRATION_IN_DAYS))`, with `EXPIRATION_IN_DAYS = "${ExpirationInDays}"` outside the machine, is `$millis() - $number('${ExpirationInDays}') * (24 * 60 * 60 * 1000)`, the milliseconds in the unit worked out first, so the value is multiplied once.
- One datetime taken from another is a timedelta, and its seconds are `(datetime.now() - datetime.fromisoformat(text)).total_seconds()`, a negative number where the second moment is the later one. `total_seconds()` of a timedelta written in the source is the number itself. `.days`, `.seconds` and `.microseconds` are rejected; `total_seconds()` is the one field.
- `strftime()` writes a datetime with the picture string that writes what its format writes: `datetime.now().strftime("%Y-%m-%d")` is `$now('[Y0001]-[M01]-[D01]')`, and `datetime.fromisoformat(text).strftime("%H:%M")` is `$fromMillis($toMillis($text), '[H01]:[m01]')`. The format is a string written in the source, holding `%Y`, `%y`, `%m`, `%d`, `%H`, `%M`, `%S`, `%j` and `%%`; any other text is kept as it is. Every other directive is rejected: `%f` is microseconds where Step Functions keeps time to the millisecond, `%z` and `%Z` are empty in Python for a datetime with no time zone, and the locale names and the week numbers have picture components spelled differently. Reading a format with `strptime` is rejected too; `jsonata()` reaches the picture strings `$fromMillis` and `$toMillis` take.
- `context["State"]["EnteredTime"]` has the form `$now()` returns, so the date or the year a state was entered is a slice of it: `context["State"]["EnteredTime"][:10]` and `int(context["State"]["EnteredTime"][:4])`. The seconds a state has been running are `time.time() - datetime.fromisoformat(context["State"]["EnteredTime"]).timestamp()`.
- `str()` and an f-string write a value known while the file compiles as the text itself, rather than as a call that always gives that text: with `MAX_POLLS = 20` outside the machine, `f"stopped after {MAX_POLLS} polls"` is `'stopped after 20 polls'` and `str(MAX_POLLS)` is `'20'`. A float is left to `$string`, which writes one as JavaScript does rather than as Python does.
- An f-string takes a format spec that is a width, the digits a number is written with, `d` for a whole number, or a width and one of those: `f"{code:>8}"`, `f"{code:0<8}"`, `f"{total:.2f}"`, `f"{total:,.2f}"`, `f"{total:>12,.2f}"`, `f"{n:d}"`, `f"{n:5d}"`, `f"{n:05d}"`. The value is one known to be a string or a number, and the spec is written in the source, not built from a field of its own (`f"{s:>{width}}"`).
- A width fills the text to it, with the character to fill with and `<` or `>` before it, and fills on the left for a number and on the right for a string where neither is written, as Python does.
- The digits after the decimal point, and `d`, write the number with `$formatNumber`. It rounds half to even as Python does, though on the decimal the number is written as rather than on the double it holds, so `f"{2.675:.2f}"` is `2.68` here and `2.67` in Python. `,` groups the thousands and is written with the digits, since a picture with no digits drops the fraction. A `0` before the width fills a whole number to that width with the sign inside, as Python counts it there (`f"{n:05d}"` of `-12` is `-0012`), while an alignment written out fills as it does anywhere else (`f"{n:0>5d}"` of `-12` is `00-12`, again as in Python).
- Every other spec is rejected: `^`, `%`, `e`, `x`, `b`, `#`, `n`, `,` on its own, `,` with `d` (`f"{n:08,d}"`, whose commas Python writes among the zeros), and a `0` before a width without `d` (`f"{x:05.2f}"`, `f"{s:05}"`). Conversions (`!r`, `!s`, `!a`, `{x=}`) are rejected. A spec on a datetime or a `uuid.uuid4()` is rejected too, since Python gives it to the value itself, where a datetime reads it as a `strftime` format.
- A string literal that starts with `{%` or ends with `%}` is written as a JSONata string, so Step Functions does not read it as an expression.

### A missing key

A key read with `d["k"]` is `$d.k`, and one read with `d.get("k")` gives `None` where it is missing: `d.get("k")`, `d.get("k", default)` and `"k" in d` are the spellings that handle a missing key. Nothing tests `d["k"]` for one, as a hand-writer tests none, so a missing key is undefined, and what happens to it is what JSONata does with undefined where the expression lands:

| Where `d["k"]` is missing | In Step Functions |
|---|---|
| `d["k"] == 1`, `d["k"] != 1`, `d["k"] in xs`, `d["k"] is None` | false, in a value or in a Choice's `Condition` (measured), so `if d["k"] == 1:` goes on to the next rule |
| `d["k"] and x`, `d["k"] or x` in a condition | `and` and `or` read it as false, and the result follows from the other operand: `d["k"] or True` is true (measured) |
| `if d["k"]:`, `if not d["k"]:`, `if d["k"] > 1:` | the `Condition` gives nothing, and the state fails with `States.QueryEvaluationError` (measured) |
| `return d["k"]`, `x = d["k"]`, a Task argument | the field that receives it fails with `States.QueryEvaluationError` (measured) |
| `a if d["k"] else b`, `d["k"] or default` | `b` and `default`: JSONata's `? :` takes undefined as false |
| `[v for v in vs if v["k"] > 1]` | the item is left out |

Which of these an `if` meets depends on the state it becomes. An `if` that only assigns is a conditional expression in the state after it, which takes the other side, while one with a Task in it, or one named with `# state:`, is a Choice, which fails:

```python
status = "low"
if input["flag"]:  # with input["flag"] missing
    status = "high"
return status  # "low"; with a Task in the if, or # state: on it, States.QueryEvaluationError
```

To give a missing key a meaning of its own, write `input.get("flag")` or `"flag" in input`.

## Assignments and variables

- `x = value` assigns one name; `a, b = b, a` and `a, b = parallel(f, g)` assign several in one state, with the values from before it. Written as a tuple of values, as the swap is, they share the state of the assignments before them as `x = value` would, each value reading those as their expressions.
- `x: float = value` declares a type along with the value.
- `x += v`, `x -= v` and the others are `x = x + v` and so on, a list's included: `xs += [x]` assigns `xs` again with `$append`.
- `d["k"] = v` assigns `d` again, as `d = {**d, "k": v}`, through every key written as a string (`d["a"]["b"] = v`), and so do `d["k"] += v` and the others; `xs.append(x)` on a line of its own assigns `xs` again, as `xs = xs + [x]`. Both assign only a variable the function itself assigns: a parameter, whose new value would not reach the caller, and a variable around the function, which a branch, a Map's function or a function called directly cannot change, are rejected with what to write instead. A key held in a variable and a position (`xs[0] = v`) cannot be assigned; build the new dict or list as a literal.

Variable names become JSONata variable names, at most 80 characters long. A variable's name in the generated ASL is the name in the Python, so choose the Python name for what you want to read there. A few names are changed on the way, as Step Functions would not take them or they would hide something: a leading `_` is dropped (`_tmp` is `$tmp`, `_` is `$value`), and `states` and the name of a JSONata function the generated code calls (`count`, `string`, `keys`, `merge`, ...) get `_val` appended (`$count_val`). A changed name the module already uses, or gives to another name, is numbered (`$tmp_2`). A variable used after a branch must be assigned on every path to it.

A `parallel` branch or a Map function assigns names of its own, as in Python. Step Functions rejects a branch that assigns a variable its enclosing function assigns, so such a name is numbered in the branch (`total` is `$total_2` there), as are the variables sfnx adds for itself (loop counters, caught errors). A parameter of a `distributed_map` function is the name in `args=`, so it keeps its name, and assigning it again where the enclosing function has a variable of that name is rejected.

## Names outside the machine

```python
TABLE = "stock"
RETRIES = [{"ErrorEquals": [Lambda.ServiceException], "MaxAttempts": 3}]


@state_machine
def pay(input):
    stock = aws.optimized.dynamodb.get_item(
        TableName=TABLE, Key={"id": {"S": input["id"]}}
    )
    return aws.optimized.lambda_.invoke(
        FunctionName="charge", Payload=stock, retry=RETRIES
    )
```

- A name assigned at the top level of the module is read as the value written there: the compiler writes that value in where the name is read, so the name itself reaches neither the definition nor Step Functions, and no state is added for it. ASL repeats a Retry state by state, so a retrier is written once here and named where it is used.
- It holds JSON data, exception classes, and other names assigned the same way. The compiler reads the module without running it, so a value it would have to run (`NOW = time.time()`) is rejected where the name is read.
- It is read where a value is written: in expressions and arguments, and in the places that take a value written out, which are the resource ARN of `task()`, `retry=`, `args=`, `label=` and `@state_machine(timeout=...)`, and where an exception class is named, as in `except` and `raise`.
- A name another statement of the module gives a value after that (`A += 1`, `A["k"] = v`, an assignment in an `if`) is rejected where it is read.
- An annotation declares its type as it does inside the machine (`TOP: list[str] = [...]`), and a name assigned twice holds what the last assignment writes, while a value written before that line keeps what the names it reads held there, whether a name is the whole value or sits inside one.
- A machine that assigns the name itself reads its own variable, as a function does in Python.
- The value is written in at each place it is read, so a large one read in several places is repeated in the definition. To write it once, assign it to a variable inside the machine, which takes one Pass.
- Only the file being compiled is read: a name imported from another module is not read as its value.

## Control flow

**`if` / `elif` / `else`** is one Choice, a rule per test, with `Default` for `else` or for what follows.

**`while test:`** is a Choice named `while` that the body leads back to. `while True:` has no Choice and leads back to its first state.

**`for x in xs:`** counts with a variable of its own (`x_index`) and uses `$xs[$x_index]` for `x`, so an iteration adds no Pass state (unless the body assigns `x`, which then becomes a variable). A dict loops over its keys. `range(stop)`, `range(start, stop)` and `range(start, stop, step)` count with the loop variable itself; the step is a nonzero literal. When the body assigns what the loop iterates again, or changes what it is worked out from, as `xs.append(x)` in `for x in sorted(xs)` does, the loop keeps the value it started with. A list or a dict the loop reads directly is read as the body changes it in place, so `for x in xs` goes on over what `xs.append(x)` or `xs += [x]` adds, as in Python. The loop variable is not available after the loop: a range variable would count past its last value, and an empty loop would keep the value from before it in Python.

**`for i, item in enumerate(items):`** gives the counter the name `i`, counting from 0; the body cannot assign it. **`for a, b in zip(xs, ys):`** counts one index for both lists and stops at the shorter. **`for k, v in d.items():`** counts the keys and reads `v` as `$lookup($d, $k)`. `enumerate(items, start)`, a `zip` of more than two lists, and `enumerate`, `zip` and `items()` anywhere but a `for` are rejected.

**`break`** leaves the loop; **`continue`** moves to the next iteration, through the increment of a `for`. Loops take no `else`.

## Tasks

```python
receipt = aws.optimized.lambda_.invoke(
    FunctionName="charge",
    Payload=input,
    timeout=30,
    retry=[{"ErrorEquals": [Timeout], "MaxAttempts": 3}],
)
stock = aws.sdk.dynamodb.get_item(TableName="stock", Key={"sku": {"S": sku}})
decision = aws.optimized.sqs.send_message(
    QueueUrl=QUEUE,
    MessageBody={"token": context["Task"]["Token"]},
    pattern=".waitForTaskToken",
)
review = activity("arn:aws:states:us-east-1:123456789012:activity:review", input)
done = task("${ResourceArn}", {"Id": input["id"]})
```

- **`aws.sdk.<service>.<operation>(...)`** calls `arn:aws:states:::aws-sdk:<service>:<action>`, and **`aws.optimized.<service>.<operation>(...)`** calls `arn:aws:states:::<service>:<action>` (`from sfnx import aws`). The service is named as its ARN names it, with `lambda_` for `lambda` and `_` for a hyphen (`emr_containers`). The operation is in snake_case: botocore's name for the SDK action (`list_db_instances` is `listDBInstances`), and for an optimized integration, which botocore does not model, its words joined in camelCase (`start_execution` is `startExecution`). `aws.optimized.http.invoke(...)` is an HTTP Task.
- The API parameters are keyword arguments in PascalCase, and are the `Arguments`. They are spelled as Step Functions spells them, at every level of the `Arguments` and in the result: an SDK integration takes the member names of the AWS SDK for Java v2, which write the capitals a name starts with in lowercase after the first, all but the last when a lowercase letter follows (`DBInstanceIdentifier` is `DbInstanceIdentifier`, `ACL` is `Acl`, DynamoDB's `BOOL` is `Bool`, and `MultiAZ` stays `MultiAZ`), and an optimized integration botocore's with the first letter capitalized (`BOOL` stays `BOOL`). A dict unpacked with `**` is merged into them, and one unpacked on its own is the `Arguments` as it is. The Task's settings are lowercase: `timeout=` (`TimeoutSeconds`), `heartbeat=` (`HeartbeatSeconds`), `role=` (`Credentials.RoleArn`), `retry=`, and `pattern=` (`".sync"`, `".sync:2"` or `".waitForTaskToken"`, which ends the ARN; SDK integrations take only `".waitForTaskToken"`).
- **`activity(arn, input, timeout=, heartbeat=, retry=)`** waits for a worker of an activity, whose ARN is written out or is a `${...}` filled in at deploy time. The input is the `Arguments`, written as a dict.
- **`task(resource, arguments, timeout=, heartbeat=, role=, retry=)`** writes the resource ARN out, the pattern included, and the `Arguments` as the second argument. Any Task can be written this way; it is the spelling for a resource that is not an operation of a service, such as a `${...}` or a Lambda function's ARN, and for arguments whose keys are not identifiers. The ARN is a literal string, or a name assigned outside the machine that holds one.
- A statement holds one Task call, as an assignment (`Assign` gets `$states.result`), a `return` (the Task ends the machine) or a line of its own. It cannot sit in an `if` test, in a comprehension, or where it would run only sometimes (`a and task(...)`, `a < b < task(...)`).
- SDK integrations are checked against botocore: the service, the operation, argument names, the keys of the dicts written in them, and the required arguments. A name botocore spells otherwise, such as `DBInstanceIdentifier`, is rejected with the spelling to write. Service names follow the AWS SDK for Java (`sfn`, `eventbridge`, `cloudwatchlogs`); botocore's names that differ (`logs`) are rejected with the name to write. Whether Step Functions supports a service or action that botocore has is not checked, nor are the types of argument values; ValidateStateMachineDefinition rejects a service or action Step Functions does not support, such as `aws.sdk.sts.assume_role`, and checks the types it can, such as a number written as a Lambda `Payload`.
- Optimized integrations are checked for argument names, the keys of the dicts written in them, and required arguments when botocore has the action, and which pattern an action supports is not checked. HTTP Tasks need `ApiEndpoint`, `Method` and a connection. Activity and Lambda function ARNs, and ARNs containing `${...}`, are passed as written.
- Arguments that unpack a dict with `**` are checked only for the argument names written out; the required arguments and what an HTTP Task needs are left to Step Functions when the Task runs.
- A `.waitForTaskToken` Task must pass `context["Task"]["Token"]` in its arguments. A `.sync` or `.sync:2` Task may pass it too, and its arguments are the only other place it can be read: a request-response Task has no token.
- sfnx ships no type stubs for the operations of `aws`, so a type checker takes any operation and any argument; the compiler checks them. An operation's result has the type an annotation on the assignment declares, as `task()`'s does.

## Parallel and maps

```python
order = input["order"]

def email():
    return {"to": order["email"]}

def audit():
    entry = aws.sdk.sns.publish(Message=order["id"])
    return entry["MessageId"]

message, receipt = parallel(email, audit)
```

**`parallel(f, g, retry=)`** compiles each function without parameters as a branch where it is called. A function defined in the machine reads the variables around it; one defined at module level reads none of them. The result is the list of branch results, and `a, b = ...` unpacks it; each name, and each position written as a number (`results[1]`), keeps the type its branch returns. As in Python, a name the function assigns is its own from its first line, not the one around it. A function defined in a branch or a loop can be passed only where every path to that point defines the same one, and a loop cannot define again a function defined before it.

**`inline_map(f, items, max_concurrency=, retry=)`** calls `f(item)` or `f(item, index)` per item. The ItemSelector passes them by parameter name, and the function reads them from `$states.input`; when it calls `task()`, `parallel()` or a map, or assigns a parameter again, its first Pass binds them to variables, since those states replace `$states.input` and the paths that do not assign would read the item. A function that reads them only in its first state, or in the first state of a branch of a `parallel()` that is its first, reads them from `$states.input` there instead, as the item is still the input of those states in every field, the Catch included (measured), and has no such Pass.

**`distributed_map(f, items, ...)`** runs each item as a child execution:

| Keyword | ASL |
|---|---|
| `source=` | `ItemReader` (`Resource`, `ReaderConfig`, `Arguments`), instead of `items` |
| `args=` | the values the function reads besides the item; its parameters are the item and exactly these names |
| `batch=` | `ItemBatcher` (`MaxItemsPerBatch`, `MaxInputBytesPerBatch`); the first parameter becomes the list of items, or of the values of a dict, and `args` the `BatchInput` |
| `result=` | `ResultWriter`: `Resource` and `Arguments` (with `Bucket` and `Prefix`), `WriterConfig`, or all three. With `Resource`, the result is the writer's details; with `WriterConfig` alone, nothing is written and the result is the results as it formats them |
| `max_concurrency=`, `tolerated_failure_count=`, `tolerated_failure_percentage=` | the fields of the same names |
| `label=` | `Label`, at most 40 characters without spaces or special characters, and not used by another map |
| `execution_type=` | `"STANDARD"` (the default) or `"EXPRESS"` |
| `retry=` | `Retry` |

The function reads its parameters from `$states.context.Execution.Input` and nothing from outside; a variable it would need is reported with the `args=` to add.

## Functions called directly

```python
def invoke(function, payload, retry=RETRY):
    return task(LAMBDA, {"FunctionName": function, "Payload": payload}, retry=retry)["Payload"]


@state_machine
def pay(input):
    receipt = invoke("${ChargeFunctionArn}", input)
    return invoke("${NotifyFunctionArn}", receipt)
```

- A function of the module or of the machine can be called on a line of its own, as the value of an assignment or a `return`, and read through subscripts (`f(x)["id"]`). Its body is compiled in place of the call, so each call writes the states the function makes, as copying its body there would.
- A parameter reads the argument written for it. A value is read as the same expression wherever the body reads it, and an ARN or a `retry=` passed on is taken as if written there. An argument that changes on evaluation, such as `str(uuid.uuid4())`, is kept first by a variable named after the parameter. A default is written in the source, and an argument cannot call `task()`, `parallel()`, a map or a function whose body makes states.
- A name the body assigns is the function's own. It keeps its name in the definition unless the calling function uses it too, in which case it is numbered (`ids_2`). A function of the module reads the module's names, so calling one that reads a name the caller assigns is rejected.
- Each `return` gives the statement the value the call would, and the paths join after the call; a function that ends without one gives `None`. A `try` around the call puts its Catch on the states the body makes.
- A function called in several places has its states written once per call. A step that undoes earlier ones, called in each `except` clause, is written once per clause; called once, in an `except` around all the steps, it is written once, and a bare `raise` fails with the error that stopped them. The two forms undo on different failures: the outer `try` also catches what fails between the steps, such as a call no `except` names, which the first form lets through without undoing. Choose by the failures that should undo the steps (see the example after this list).
- A function that calls itself, directly or through another, a function defined inside one called directly, decorators, and parameters other than plain ones with or without defaults are rejected.
- A function whose body, past a docstring, is one `return` of a value is an expression, and is also called inside one: `task(LAMBDA, {"FunctionName": "f", "Payload": traced(input)})` writes the value `traced` returns into the Task's `Arguments`, where it is evaluated, so what it reads of the context is the Task's. Each parameter reads the value written for it, and one that changes on evaluation is bound first in a block, so the body reads the one value Python passes. Such a call can be an argument of a function called directly. A function of the module or the machine hides a built-in of its name, as it does in Python.

Two ways to release held items when a payment fails, where the `receipt` function returns a `status`. The first writes the release loop twice, once per call, and releases only when the charge fails with `TaskFailed` and when the status is not `OK`. The second writes it once, and releases on any failure inside the `try`, a failed `receipt` call included:

```python
from sfnx import TaskFailed, aws, state_machine


class Declined(Exception):
    pass


def release(skus):
    for sku in skus:
        aws.sdk.dynamodb.delete_item(TableName="holds", Key={"sku": {"S": sku}})


@state_machine
def per_clause(input):
    held: list[str] = input["skus"]
    try:
        aws.optimized.lambda_.invoke(FunctionName="charge", Payload=input)
    except TaskFailed:
        release(held)
        raise
    receipt = aws.optimized.lambda_.invoke(FunctionName="receipt", Payload=input)
    if receipt["Payload"]["status"] != "OK":
        release(held)
        raise Declined()
    return receipt["Payload"]


@state_machine
def once(input):
    held: list[str] = input["skus"]
    try:
        aws.optimized.lambda_.invoke(FunctionName="charge", Payload=input)
        receipt = aws.optimized.lambda_.invoke(FunctionName="receipt", Payload=input)
        if receipt["Payload"]["status"] != "OK":
            raise Declined()
    except Exception:
        release(held)
        raise
    return receipt["Payload"]
```

## Errors

```python
class Declined(Exception):
    pass


class Lambda:
    class ServiceException(Exception):
        pass


try:
    receipt = aws.optimized.lambda_.invoke(FunctionName="charge")
except (Declined, Lambda.ServiceException) as e:
    return {"declined": str(e)}
except Exception:
    raise
```

- **Error names** are exception classes. A class derives from `Exception` directly; ASL error names have no hierarchy, so list several with `except (A, B)`. A class nested in another spells a dotted name. A segment that starts with a digit is written with a leading `_`, which is dropped: `States.Http.StatusCode._416` is `States.Http.StatusCode.416`. A `_` before a name that stands on its own stays, as `_Internal` does. An imported class keeps its name from the first capitalized segment (`errors.Lambda.ServiceException` is `Lambda.ServiceException`). A class of the module that assigns `error = "..."` in its body has that name instead, for one a class name cannot spell: `class NotHelloWorld(Exception): error = "Not a Hello World Example"` raises and catches `Not a Hello World Example`. The name is a non-empty string that does not start with `States.`.
- **sfnx exports** the Step Functions errors a Retry or Catch can name: `Timeout`, `TaskFailed`, `Permissions`, `HeartbeatTimeout`, `DataLimitExceeded`, `ExceedToleratedFailureThreshold`, `ItemReaderFailed`, `ResultWriterFailed`, `QueryEvaluationError`, `HttpSocket`. `except Exception` is `States.ALL`, which does not catch `States.Runtime` and, according to the Step Functions documentation, `States.DataLimitExceeded`. `States.BranchFailed` is not among them: a `parallel()` whose branch raises fails with the raised error, which an `except` of that class catches.
- **SDK integrations' errors** are `aws.sdk.<service>.errors.<Exception>` (`from sfnx import aws`): `except aws.sdk.dynamodb.errors.ConditionalCheckFailedException` is `DynamoDb.ConditionalCheckFailedException`, which a Task calling `arn:aws:states:::aws-sdk:dynamodb:...` reports. The service is named as its resource ARN names it (`cloudwatchlogs`, `eventbridge`, `sfn`), with `lambda_` for `lambda`. The exception is the class the AWS SDK for Java gives the error, which is the name Step Functions reports: botocore's shape name ending in `Exception` (`aws.sdk.sqs.errors.QueueDoesNotExistException`), and the service's own class for errors its model does not list (`aws.sdk.dynamodb.errors.DynamoDbException`). The compiler checks the name against the installed botocore; at run time any name is an exception class. Optimized integrations report names of their own, which nested classes spell, apart from `lambda:invoke`'s below.
- **`lambda:invoke`'s errors** are `aws.optimized.lambda_.errors.<Error>`, which is `Lambda.<Error>`, for the names the Step Functions documentation gives a `lambda:invoke` Task ([Handle transient Lambda service exceptions](https://docs.aws.amazon.com/step-functions/latest/dg/sfn-best-practices.html#bp-lambda-serviceexception)): `ClientExecutionTimeoutException`, `ServiceException`, `AWSLambdaException` and `SdkClientException`, the transient service exceptions it retries; `TooManyRequestsException`, for exceeding the invocations; and `Unknown`, as which runtimes historically reported an unhandled error of the function. The compiler accepts these names and no others, which is what the documentation names, not every error such a Task may report. A timeout of the function in a newer runtime is `Sandbox.Timedout`, which is a nested class, as the errors of the other optimized integrations are:

```python
RETRIES = [
    {
        "ErrorEquals": [
            aws.optimized.lambda_.errors.ClientExecutionTimeoutException,
            aws.optimized.lambda_.errors.ServiceException,
            aws.optimized.lambda_.errors.AWSLambdaException,
            aws.optimized.lambda_.errors.SdkClientException,
        ],
        "IntervalSeconds": 2,
        "MaxAttempts": 6,
        "BackoffRate": 2,
    }
]
```

- **`raise Declined("message")`** is a Fail with that `Error` and `Cause`, unless an `except` around it catches it, as below. Assignments right before it have no Pass where those the message reads can neither fail nor be missing and give the same value on every evaluation, as nothing reads them after the Fail; the message reads them as their expressions. A message not known to be a string goes through `$string()`, or is written as its text where the value is known while the file compiles. Python's built-in exceptions and the Step Functions errors cannot be raised, and `from ...` is left out, as a Fail has no chained cause. A Fail always has an `Error`; the Fail without one that ASL allows has no spelling.
- **`try` / `except`** puts a Catch on each Task, Parallel and Map in the body, innermost clauses first. A clause runs with the variables bound before the state that failed. `as e` assigns the error output, `str(e)` and `f"{e}"` read its `Cause`, `type(e).__name__` reads its `Error`, and a bare `raise` fails again with the caught `Error` and `Cause`. `else:` runs after the body without the Catch.
- Pass, Choice and Wait states cannot catch. An expression that fails in a statement of the body without a `task()`, `parallel()` or map call is caught when the statement goes in the `Assign` or the `Output` of the Task before it, as [Which states a function makes](#which-states-a-function-makes) describes, and is not caught otherwise ([The ASL's own semantics](#the-asls-own-semantics)). A `raise` in the body that one of its `except` clauses catches goes to that clause, the innermost `try` first and its clauses in order, as in Python, instead of a Fail: `as e` holds `{"Error": ..., "Cause": ...}` as a Catch assigns it, with the message as its text, and the assignment goes in the Choice rule or the state before the `raise` where it can, as other assignments do. A `try` whose body has no Task, Parallel, Map or such `raise` is rejected, and so is a bare `raise` in a clause that an `except` around it would catch: a Fail ends the execution. `finally` and a bare `except:` are rejected.
- **`retry=`** takes retriers as dicts: `ErrorEquals` (a list of classes), `IntervalSeconds`, `MaxAttempts`, `BackoffRate`, `MaxDelaySeconds`, `JitterStrategy`, each checked against its range. A retrier for `Exception` comes last.

## JSONata expressions

Flow is Python: `if`, `for`, `while` and `try` become states, and the operators and built-ins on this page become expressions. A transform JSONata has and this page does not is written out, with the values it reads passed by name.

```python
from sfnx import aws, jsonata, state_machine


@state_machine
def settle(input):
    charges: list = aws.optimized.lambda_.invoke(FunctionName="load")["Payload"]
    if not charges:
        return {}
    return jsonata(
        "$merge($map($xs, function($c) { {$c.currency: $c.amount} }))", xs=charges
    )
```

- `jsonata(expression, name=value)` writes a JSONata expression as it is, for what has no Python spelling here. `jsonata("$pad($s, -$n, '0')", s=code, n=width)` compiles to `($s := $code; $n := $width; $pad($s, -$n, '0'))`: each value is bound to the variable of its name before the expression, as a Python variable does not always keep its name in the definition.
- The expression is a string written in the source, or a name assigned one outside the machine, so an expression used in several places is written once: with `UNMARSHALL = "..."` at the top of the module, `jsonata(UNMARSHALL, item=item)` writes the expression out where it is called. Its values are given by name. A value named after a JSONata function or `states` would hide it inside the expression, and a value that reads the name of one bound before it would read the new value, so both are rejected. Step Functions checks the expression when it validates the definition. It gives the expression no input to read, so it rejects `$` and a field name such as `foo` where no step of a path gives them an item (at the top of the expression, in a function's body there, or in the first step of a path there), and `$$` anywhere; sfnx rejects them when it compiles: `jsonata("$v.foo", v=value)` reads a field of a value, and `jsonata("$xs[foo > 1]", xs=items)` a field of each item. A function called without the argument its signature takes from the context, as `$string()`, or with arguments that may leave that place to the context, as `$substring(1, 2)` or `$split('b', 2)`, reads undefined there and each item in a filter, so such an expression is never read in place of its variable, and one used as a position is bound before the filter: `xs[jsonata(...)]` is `($v := ...; $xs[$v])`.
- A `$name` the call does not bind is read as the variable the definition writes that way, so an assignment the expression reads gets a state of its own, as one written in Python does. Where a name is changed on the way, the variable is the changed one: `$count_val` reads the variable `count`, and `$count` is the JSONata function.
- What the expression reads and calls is read from its syntax tree, as for an expression sfnx writes. One that calls a function that changes (`$random`, `$shuffle`, `$uuid`, `$now` or `$millis`, under their names or bound to another) is read once wherever the generated JSONata would otherwise write it twice, as `jsonata("$random()") % 2` does: it is bound at the start of a block, a list a `for` iterates is saved before the loop, and its assignment keeps a Pass of its own. Any other is a value like any other: its assignment goes in the state before or after it as a Python expression's would. `$eval`, and text the parser cannot read, may read anything, so their assignments stay where they are.
- The value has no type; declare one where it matters: `padded: str = jsonata(...)`. At run time in Python, `jsonata()` raises `NotImplementedError`.
- A test reads a `jsonata()` call written in it as the expression as written, as a hand-writer writes a JSONata test into a `Condition`: `if jsonata("$contains($s, /^[0-9]+$/)", s=code):` is that expression, `not` is `$not(...)` of it, and in `and` and `or` JSONata casts it, so a regular expression that does not match, which gives nothing, is false there. Nothing is added to read a missing value or Python's truth. Where a Choice's whole `Condition` gives no boolean, Step Functions fails it, and where tests are joined with `and` the expression is cast, so what a regular expression called as a function gives works in one place and not in another: to use an expression as a test wherever it lands, write one that gives a boolean, as `$contains($s, /^[0-9]+$/)` does.

## Wait and the Context Object

`wait(10)` is `Seconds` (0 to 99,999,999) and `wait(until="2026-09-13T01:59:00Z")` is `Timestamp` (RFC 3339 with an uppercase `T` and `Z`, or a text with a `${Name}` placeholder, which is passed as written); either may be an expression. `until=` also takes a datetime, which is written as the timestamp text: `wait(until=datetime.now() + timedelta(hours=1))`.

`context["Execution"]["Id"]` reads `$states.context.Execution.Id`, with types for the documented fields: `Execution` (`Id`, `Input`, `Name`, `RoleArn`, `StartTime`, `RedriveCount`, `RedriveTime`), `State` (`EnteredTime`, `Name`, `RetryCount`), `StateMachine` (`Id`, `Name`) and `Task` (`Token`). Unknown keys are rejected. `Map.Item` is rejected because a map passes the item and index to its function.

## What is rejected

Each of these is rejected with what to write instead:

- **Statements**: `with`, `match`, `global` / `nonlocal`, `del`, `import` and `class` inside a state machine, `async`, `finally`, a bare `except:`, `except*`, `else` on a loop, `print()`, a call on a line of its own that changes a list or a dict in place other than `xs.append(x)` (`xs.extend(ys)`, `d.update(...)`, ...), whose message says to assign the new value instead, and any other value on a line of its own (`s.upper()`).
- **Expressions**: tuples, sets, a slice with a step other than `[::-1]`, methods other than `split`, `replace`, `lower`, `upper`, `join`, `startswith`, `endswith`, `ljust`, `rjust` and `strip` of strings and `keys`, `values`, `get` and (in a `for` or a dict comprehension) `items` of dicts, `lambda` outside `key=`, `:=`, `*` unpacking, also in a comprehension, `**` unpacking in a dict comprehension, t-strings, bitwise operators, unary `+`, conversions in f-strings and every format spec but a width, the digits of a number and `d`, old-style `%` formatting, a generator expression outside `sum`, `max`, `min`, `sorted`, `list`, `any` and `all`, set comprehensions, a dict comprehension whose key is not known to be a string, a dict comprehension or a generator expression in `any` or `all` with more than one `for`, built-in functions other than `len`, `float`, `int`, `str`, `bool`, `list`, `isinstance`, `abs`, `round`, `sum`, `max`, `min`, `sorted`, `reversed`, `range`, `any` and `all`, `set` outside `list()`, `zip` outside `list()` or a `for`, `enumerate` outside a `for`, module functions other than `math.floor`, `math.ceil`, `math.sqrt`, `random.random`, `time.time`, `json.loads`, `json.dumps` (with `indent=2` as its one option), `itertools.batched` in `list()`, the `hashlib` digests, `base64.b64encode` and `base64.b64decode` in `.decode()`, and `urllib.parse.unquote` and `unquote_plus`, and a datetime outside `str()`, an f-string, `.timestamp()`, `.strftime(format)`, `wait(until=...)` or a comparison with another datetime, a `timedelta` outside a datetime it moves and `total_seconds()`, a `strftime` directive other than `%Y`, `%y`, `%m`, `%d`, `%H`, `%M`, `%S`, `%j` and `%%`, `strptime`, or `uuid.uuid4()` outside `str()` or an f-string.
- **Calls**: a function of your own called inside an expression (`f(x) + 1`, `if f(x):`) whose body is anything but one `return` of a value; call it on its own line, assign its result or return it.
- **TypedDicts**: one that names itself or a class written below it, one that inherits from another class, `TypedDict("Name", {...})`, a class argument other than `total=False`, a class of another module, and anything on the class but fields.

## Where results differ from Python

A spelling is translated into ordinary JSONata, not into a reproduction of Python, so for some values the ASL gives another result than CPython. These are the differences a Python reader may not expect, grouped under the reason each one stays. A missing key, a divisor of zero and the truth of a value are described with those spellings ([a missing key](#a-missing-key), [Expressions](#expressions)). The list is not complete.

A difference the optimization passes rely on has a name, which the code that relies on it cites. One named `AD-` is one a pass may bring about where it moves or drops what a state evaluates. One named `UD-` comes of what ASL cannot write; a pass never brings one about where it was not, and takes one away where it can.

### JSON has no such value

Numbers are doubles, and JSON has no infinity, no complex number and no set. What the definition holds is what JSON can hold.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `a ** b` | a negative `a` and a fractional `b` | `States.QueryEvaluationError` | a complex number |
| `a + b`, `a - b`, `a * b`, `a / b` | a result past the range of a double, such as `1e308 * 10` | `"Infinity"` or `"-Infinity"`, a string | `inf` or `-inf` |
| a number from the input, a variable or `json.loads(s)` | an integer past 2^53, such as `10000000000000000000000001` | the nearest double (`1.0E25`) | the exact integer |
| `json.loads(s)` | `"NaN"`, `"Infinity"`, `"1e400"`, `'{"a": 1, "a": 2}'` | `States.QueryEvaluationError` | `nan`, `inf`, `inf`, `{"a": 2}` |
| `list(set(xs))` | `[2, 1, 2]`, `[True, 1]`, `[{"a": 1}, {"a": 1}]` | `[2, 1]` in the order first seen, `[true, 1]`, `[{"a": 1}]` | an order of its own, `[True]`, `TypeError` |
| `round(x, digits)`, `f"{x:.2f}"` | a number whose decimal is not the double it holds, such as `2.675` to 2 digits, or `1e308` | the decimal the number is written as, rounded half to even: `2.68`, and `1e308` as 1 and 308 zeros | the double it holds: `2.67` (from `2.67499...`), and `1e308` as `100000000000000001097...` |
| `float(x)` | `"1e400"` | `States.QueryEvaluationError` | `inf` |

### A value's text is its JSON

`str()` and an f-string write the value as the definition holds it, which is what someone writing ASL means by turning a value into text. `json.dumps()` writes it as Step Functions writes JSON.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `str(x)`, `f"{x}"` | `True`, `None`, `1.0` | `"true"`, `"null"`, `"1"` | `"True"`, `"None"`, `"1.0"` |
| `str(x)`, `f"{x}"` | `[1, 2]`, `{"a": 1}` | `"[1,2]"`, `"{\"a\":1}"` | `"[1, 2]"`, `"{'a': 1}"` |
| `json.dumps(x)` | `[1, 2]`, `{"a": 1}` | `"[1,2]"`, `"{\"a\":1}"` | `"[1, 2]"`, `"{\"a\": 1}"` |
| `json.dumps(x)`, `json.dumps(x, indent=2)` | `1.0`, `1e-07` | `"1"`, `"1e-7"` | `"1.0"`, `"1e-07"` |
| `json.dumps(x)`, `json.dumps(x, indent=2)` | `"é"`, `"\x01"` | `"\"é\""`, the control character itself between quotes | `"\"\\u00e9\""`, `"\"\\u0001\""` |

### Text is read as Step Functions reads it

Positions and lengths count UTF-16 units, not code points, and a regular expression is read [as RE2 reads it](design.md#jsonata-in-step-functions): `\s` is the ASCII whitespace, and the `i` and `m` after one are ignored, so write `/(?i)abc/` for `/abc/i`. An `i` or an `m` there is a compile error, and so is a regular expression Step Functions fails on, such as one that looks ahead (`/a(?=b)/`). `$length` counts code points, so no arithmetic on positions makes the two agree.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `s.strip()` | whitespace at an end that is not ASCII, such as a non-breaking space | kept: Step Functions reads `\s` as the ASCII whitespace | removed |
| `base64.b64decode(s).decode()` | text missing its padding, such as `"YWJ"` | `"ab"` | `binascii.Error` |
| `base64.b64decode(s).decode()` | a character outside the alphabet, such as `"!!"` | `States.QueryEvaluationError` | `""`: Python discards the character |
| `urllib.parse.unquote(s)`, `unquote_plus(s)` | a malformed escape, such as `"%zz"` | `States.QueryEvaluationError` | `"%zz"`, passed through |
| `s[-1]` | a string ending in a character outside the Basic Multilingual Plane | half of that character (Step Functions counts UTF-16 units) | the character |
| `list(s)`, `sep.join(s)` | a string with characters outside the Basic Multilingual Plane | two items for each such character, neither of them the character | one item for each character |
| `s[a:b]`, `s.startswith(p)`, `s.endswith(p)` | a string with characters outside the Basic Multilingual Plane | may hold other characters or half of one, and compare accordingly | the characters between the positions |
| `sorted(xs)` | strings with characters outside the Basic Multilingual Plane | ordered by UTF-16 units (`"😀"` before `"ﬁ"`) | ordered by code points |

### Time is UTC, to the millisecond

Step Functions has no local time zone, and `$now()`, `$millis()` and `$toMillis` work in whole milliseconds.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `str(datetime.now())`, `str(datetime.fromtimestamp(x))`, `str(dt + timedelta(...))`, `dt.strftime(format)` | any time | the time in UTC, such as `"2026-09-15T13:43:06.735Z"` | the local time, such as `"2026-09-15 22:43:06.735213"` |
| `datetime.fromisoformat(s).timestamp()` | an `s` with no UTC offset, such as `"2026-09-15T13:43:06"` | the seconds counted from UTC | the seconds counted from the local time |
| `datetime.fromisoformat(s) < datetime.now()`, `(datetime.fromisoformat(s) - datetime.now()).total_seconds()` | an `s` with a UTC offset, such as `"2026-09-15T13:43:06Z"`, against `datetime.now()` or an `s` without one | the moments, both read in UTC | `TypeError` for an order or a difference, `False` for `==` |
| `datetime.fromisoformat(s).timestamp()`, `(datetime.fromisoformat(s) - dt).total_seconds()` | an `s` with more than three digits after the second, such as `"2026-09-15T13:43:06.735123Z"` | the seconds to the millisecond (`1789479786.735`) | the seconds as written (`1789479786.735123`) |
| `datetime.fromisoformat(s).timestamp()` | an `s` CPython reads that the ISO 8601 of `$toMillis` does not cover, such as `"2026-09-15 13:43:06"` with a space in place of the `T`, `"20260915T134306Z"` without the dashes, or the week date `"2026-W38-2"` | `States.QueryEvaluationError` | the seconds |
| `str(dt + timedelta(milliseconds=x))`, and the other units | an `x` from the input that is a fraction of a millisecond, such as `1.5` | the time with the fraction dropped towards zero, as `$fromMillis` drops it | the time to the microsecond |
| `time.time()` | any time | seconds to the millisecond, such as `1789479402.245` | seconds to a finer digit, such as `1789479402.8365781` |

### The value is only known when it runs

An argument written in the source that Python would refuse is rejected when the file is compiled. One read from the input or a variable cannot be, so JSONata's own reading of it stands.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `s.split(sep)` | a `sep` read at run time that is empty | the characters of `s` | `ValueError` |
| `s.replace(old, new)` | an `old` read at run time that is empty | `States.QueryEvaluationError` | `new` between every character and at both ends |
| `s.replace(old, new, count)` | a `count` read at run time that is not a whole number of 0 or more | `States.QueryEvaluationError` below `0`, `2.5` taken as `2` | every occurrence replaced for a negative `count`, `TypeError` for `2.5` |
| `s.ljust(n, fill)`, `s.rjust(n, fill)` | a `fill` of several characters read at run time | the fill repeated as far as it goes | `TypeError` |
| `s.ljust(n)`, `s.rjust(n)` | an `n` read at run time that is not a whole number, such as `6.5` | taken as `6` | `TypeError` |
| `list(itertools.batched(xs, n))` | an `n` read at run time that is not a whole number of 1 or more, such as `0` or `1.5` | `[]` for `0`, batches of one for `1.5`, `States.QueryEvaluationError` below `0` | `ValueError` or `TypeError` |
| `f"{x:d}"`, `f"{x:05d}"` | an `x` that is not a whole number, such as `1.5` | the number rounded half to even (`2`, `00002`) | `ValueError`: `d` takes an integer |

### The type is only known when it runs

These spellings need a type to pick the JSONata for them. Without one the definition fails where it reads the value, except `in`, which reads a key lookup rather than write the test for a string and a list into every `in` on an undeclared value, and the truth of a value, which is `$boolean` of it. Declaring the type gives Python's meaning in each case.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `a < b` with `a` and `b` of unknown type | `[1]` and `[2]` | `States.QueryEvaluationError` | `True` |
| `max(xs)`, `min(xs)` with items of unknown type | strings | `States.QueryEvaluationError` | the greatest or least string |
| `sorted(xs)` with items of unknown type | booleans or lists | `States.QueryEvaluationError` | a sorted list |
| `"k" in x` with `x` of unknown type | `"key"` or `["k"]` | `false` (`$exists($x.k)`, a key lookup) | `True` |
| `if x:`, `bool(x)`, `not x`, `x or y`, an item of `any()` / `all()`, with `x` of unknown type | a list whose items are all false, such as `[0]`, `[""]` or `[[]]` | false (`$boolean($x)`) | `True` |

### The ASL takes more than Python does

JSONata reads these where Python raises. The intent of the source is met, so nothing is written to refuse them.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `json.loads(s)` | `"{'a': 1}"` | `{"a": 1}` | `JSONDecodeError` |
| `int(x)` | `"1.5"` | `1` | `ValueError` |
| `float(x)` | `"0x10"` | `16` | `ValueError` |

### Written this way on purpose

A minus sign written in the source counts from the end; a negative number that arrives in a variable does not, as the position would otherwise depend on a value the definition cannot see. A minus written before a variable counts that many from the end, so `s[-n:]` is the last `n` characters and an `n` that is 0 when the machine runs is none of them, where Python reads `-0` as the start; a 0 written in the source is the start. A list comprehension is a `$filter` and then a `$map`, the two passes a hand-writer would put in an expression. A caught error is named as Step Functions names it. A function called on a line of its own evaluates the `task()` or other state-making call its `return` holds, and not a value nothing reads.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `xs[a:b]`, or the end of `s[a:b]` | a negative number read from a variable with no minus sign written, such as `i` = -2 | not counted from the end: `xs[i:]` is the whole list, `s[:i]` is `""` | counted from the end |
| `xs[-n:]`, `xs[:-n]`, `s[-n:]`, `s[:-n]` | an `n` of 0 read from a variable | the last 0 items or characters and all but those: `[]` or `""` from `[-n:]`, the whole value from `[:-n]` | `-0` is the start: the whole value from `[-n:]`, `[]` or `""` from `[:-n]` |
| `xs[-n:]`, `xs[:-n]`, `s[-n:]`, `s[:-n]` | a negative number read from a variable with a minus sign written, such as `n` = -2 | `[]` or `""` from `[-n:]`, the whole value from `[:-n]` | counted from the start: `xs[2:]` and `xs[:2]` |
| `type(e).__name__` | `e` caught from a class that assigns `error = "..."` | the name the class declares, which is the error's name in Step Functions | the class name |
| `f(x)` on a line of its own | a function that returns a value that fails, such as `return x["missing"]` | not evaluated, as nothing reads it | `KeyError` |
| `[f(x) for x in xs if c]` | a `c` and an `f` that each give another value on every call, such as `random.random()` | `$filter` tests every item, then `$map` reads a result for each item it kept | the condition and the result of one item before the next item, so a dropped item takes no result |
| `AD-FAILURE-ORDER`: assignments right before a `return` that reads each of them, and a value that binds at its start a long pending one it reads more than once, where more than one may fail | a value for which more than one of them fails | `States.QueryEvaluationError`, whose cause may be of another than the first | the error of the first |
| `AD-TIMING-WITHIN-EFFECT-INTERVAL`: `t = str(datetime.now())`, `time.time()` | any time | read in the state before or after the statement's, between the same calls and waits, so some milliseconds apart | read where the statement is |

### The ASL's own semantics

A Map Run reports what it tolerated instead of raising what its children raised, and only a Task, a Parallel or a Map can catch a failure.

| Source | Value | ASL result | CPython result |
|---|---|---|---|
| `UD-PASS-NOT-CATCHABLE`: a statement in a `try` body without a `task()`, `parallel()` or map call that does not go in the Task before it, such as `data = json.loads(text)` after `text = task(...)["Body"]` where the `except` reads `text` | an expression in it that fails, such as `text` that is not JSON | `States.QueryEvaluationError` ends the execution: the statement is a Pass or a Choice, which cannot catch. Written in the statement of the `task()` call, as `data = json.loads(task(...)["Body"])`, the expression is evaluated by the Task, and its Catch runs the `except`; a `retry=` for `Exception` or `QueryEvaluationError` on that `task()` then calls it again first | the `except` for the error runs |
| `AD-DEFERRED-FAILURE`: an assignment that starts the machine, a branch or a map's function, followed by a `task()` or `wait()` call, such as `order = input["order"]` | an input without the key | `States.QueryEvaluationError` after the Task has run or the wait is over, unless the Task or the Wait reads the value: the assignment is in its `Assign` | `KeyError` before the call or the wait |
| `AD-DEAD-FAILURE`: an assignment nothing reads before the name is assigned again or the machine, the branch or the map's function ends, on every way or on one, such as `order = input["order"]` never read, or read only where an `if` right after it does not assign `order` again, or `xs = input["xs"]` whose expression `[x for x in xs]` reads in its place, which gives `[]` for the missing key | an input without the key | the assignment is not made on that way, so nothing fails there, and the calls on it run | `KeyError` |
| `distributed_map(f, ...)` | `f` raises | within `tolerated_failure_count=` or `tolerated_failure_percentage=`, `{"Status": "FAILED", "Error": ..., "Cause": ...}` in the item's place in the list; otherwise `States.ExceedToleratedFailureThreshold`, which an `except` of the raised class does not catch | the exception `f` raised |

## At run time

Importing the module works, and the names sfnx exports behave as plain Python where they can: `state_machine` returns the function, `wait` returns at once, `parallel` and `inline_map` call their functions in turn, and `distributed_map` calls its function with each item, each value of a dict, or with `batch=` each list of up to `MaxItemsPerBatch` items. The Task calls (`task()`, `activity()` and the operations of `aws`) and `distributed_map(source=...)` raise `NotImplementedError`, and `context` is an empty dict. Functions get the arguments the definition gives them, but `retry=`, `tolerated_failure_count=`, `tolerated_failure_percentage=`, `result=` and `timeout` take effect only in Step Functions.
