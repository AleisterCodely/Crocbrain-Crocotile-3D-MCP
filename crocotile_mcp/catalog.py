"""Derive discovery schemas and runtime validation from the same signatures."""

from inspect import Parameter, signature

from pydantic import ValidationError, create_model

from .types import Inputs
from .workspace import Problem, require

OPS = {}
TOOLS = {}


def register(table, fn):
    fields = {}
    for p in list(signature(fn).parameters.values())[1:]:
        fields[p.name] = (p.annotation, ... if p.default is Parameter.empty else p.default)
    table[fn.__name__] = (fn, create_model(fn.__name__, __base__=Inputs, **fields))
    return fn


def operation(fn):
    return register(OPS, fn)


def tool(fn):
    return register(TOOLS, fn)


def invoke(table, context, name, params):
    require(
        isinstance(name, str) and name in table,
        "Unknown command. Check operation_help or tools/list.",
    )
    fn, schema = table[name]
    try:
        parsed = schema.model_validate(params)
    except ValidationError as e:
        first = e.errors(include_input=False, include_context=False, include_url=False)[0]
        loc = ".".join(str(k)[:50] for k in first["loc"])[:150]
        raise Problem(f"{name}.{loc} {first['msg'][:180]}") from None
    return fn(context, **{k: v for k, v in parsed})


def batch(scene, ops):
    from .native import check_counts

    results = []
    for index, raw in enumerate(ops):
        params = raw.copy()
        name = params.pop("op", None)
        try:
            result = invoke(OPS, scene, name, params)
            check_counts(scene.doc)
            results.append({"op": name, **result})
        except Problem as exc:
            raise Problem(f"Operation {index} failed. {exc}") from None
    scene.flush()
    return results
