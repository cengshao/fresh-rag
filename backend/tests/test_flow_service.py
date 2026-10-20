"""流程 DAG 校验单元测试。"""

from __future__ import annotations

from app.schemas.flow import FlowNodeIn
from app.services.flow_service import validate_nodes


def _node(code: str, deps: list[str] | None = None) -> FlowNodeIn:
    return FlowNodeIn(code=code, name=code, order_no=1, depends_on=deps or [])


def test_linear_flow_is_valid():
    result = validate_nodes([_node("a"), _node("b", ["a"]), _node("c", ["b"])])
    assert result.valid
    assert result.order == ["a", "b", "c"]


def test_diamond_dependencies_are_valid():
    result = validate_nodes(
        [_node("a"), _node("b", ["a"]), _node("c", ["a"]), _node("d", ["b", "c"])]
    )
    assert result.valid
    assert result.order[0] == "a" and result.order[-1] == "d"


def test_self_dependency_rejected():
    result = validate_nodes([_node("a", ["a"])])
    assert not result.valid
    assert any("依赖自身" in e.message for e in result.errors)


def test_missing_dependency_rejected():
    result = validate_nodes([_node("a", ["ghost"])])
    assert not result.valid
    assert any("不存在" in e.message for e in result.errors)


def test_cycle_rejected():
    result = validate_nodes([_node("a", ["c"]), _node("b", ["a"]), _node("c", ["b"])])
    assert not result.valid
    assert any("环路" in e.message for e in result.errors)


def test_duplicated_code_rejected():
    result = validate_nodes([_node("a"), _node("a")])
    assert not result.valid
    assert any("重复" in e.message for e in result.errors)


def test_invalid_code_pattern_rejected():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        FlowNodeIn(code="Bad-Code", name="x", order_no=1)
